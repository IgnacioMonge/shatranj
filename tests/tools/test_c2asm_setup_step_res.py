#!/usr/bin/env python3
"""Run the Setup step cluster of src/spectrum/ui/setup.c (spectrum_setup_step
with session_setup_save, session_setup_apply_set, session_setup_notice and
session_setup_render folded in; spectrum_setup_open and spectrum_setup_redraw
share its full render tail) as the hand-written Z80 of Classic and Next and as
its C (SETUP_STEP_ASM=0). session_setup_sync_board_view stays C in both
builds. Every other callee is a stub that logs its
id, its arguments, overlay context bytes 0-2 and the visible mask, may rewrite
the context, the Setup view or the globals by script, and returns a scripted
value with the other registers scrambled. DISPATCH writes the whole context
and a new visible mask, defined mask and timezone. Both builds must return the
same value, make the same calls in the same order and leave the same state.
The ASM may not reach deeper into the stack than the C, and seeded mutants
must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_calls import SCRAMBLE, helpers, result_next
from c2asm_vectors import ALL_TARGETS as TARGETS, Vector, compile_functions
from asm_harness import ROOT

SOURCE = "src/spectrum/ui/setup.c"
# The size runs from spectrum_setup_step to session_setup_sync_board_view.
SHARED = (
    "spectrum_setup_open",
    "spectrum_setup_redraw",
    "session_setup_sync_board_view",
)
ASM_NAMES = ("spectrum_setup_step", *SHARED)
C_NAMES = (
    "spectrum_setup_step",
    "session_setup_notice",
    "session_setup_render",
    "session_setup_apply_set",
    "session_setup_save",
    *SHARED,
)
CTX = int(
    re.search(
        r"#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR (0x[0-9a-fA-F]+)\b",
        (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8"),
    ).group(1),
    16,
)
BATCH = 80
STEP_BATCHES, OPEN_BATCHES = 40, 2
POKES, LOG_N = 20, 20
# entry, key, H, ctx, dispatch ctx, view 9..22, dispatch visible, defined,
# timezone, timezone, theme index, set index, byte returns, word returns, pokes
SEED = 1 + 1 + 1 + 7 + 7 + 14 + 2 + 2 + 1 + 1 + 1 + 1 + 8 + 6 + 2 * POKES
LOG = 10 * LOG_N  # id, four argument bytes, ctx 0..2, visible mask
# return, calls, log, ctx, view 9..22, globals, low SP, SP IX IY
RECORD = 1 + 1 + LOG + 7 + 14 + 3 + 2 + 6
ABI = b"\x00\xff\x34\x12\x3a\x5c"
V = 9  # first view byte seeded and recorded

# (label, argument kind, return kind, effect)
STUBS = (
    ("_spectrum_help_active", "none", "byte", ""),
    ("_spectrum_help_step", "l", "byte", ""),
    ("_spectrum_input_suppress_until_release", "l", "void", ""),
    ("_netchesszx_setup_dispatch_overlay", "l", "byte", "dispatch"),
    ("_spectrum_gui_notify", "stack_wb", "void", ""),
    ("_spectrum_setup_start", "l", "byte", ""),
    ("_spectrum_setup_review", "l", "byte", ""),
    ("_spectrum_setup_help", "none", "void", ""),
    ("_spectrum_setup_info", "l", "void", ""),
    ("_spectrum_setup_apply_timezone", "l", "void", ""),
    ("_netchesszx_setup_compute_visible", "hl", "word", ""),
    ("_netchesszx_board_theme_apply", "stack_b", "void", ""),
    ("_spectrum_gui_restore_board_area", "none", "void", ""),
    ("_netchesszx_setup_paint_attrs", "none", "void", ""),
    ("_spectrum_next_3d_apply_setup_view", "none", "void", ""),
    ("_spectrum_setup_set_visible", "hl", "void", "store"),
    ("_netchesszx_setup_render_overlay", "stack_ww", "void", ""),
    ("_netchesszx_setup_render_edit_line", "hl", "void", ""),
    ("_netchesszx_setup_time_ui", "none", "void", ""),
    ("_spectrum_gui_set_board_view", "l", "void", ""),
    ("_spectrum_gui_notify_msg", "hl", "void", ""),
    ("_spectrum_setup_preview_piece_set", "l", "void", ""),
    ("_spectrum_setup_accept_set", "none", "void", ""),
    ("_spectrum_setup_sync_visuals", "none", "void", ""),
    ("_netchesszx_setup_time_commit", "none", "byte", ""),
    ("_spectrum_setup_save_config", "none", "byte", ""),
    ("_netchesszx_setup_time_init", "l", "byte", ""),
    ("_spectrum_help_close", "none", "void", ""),
)
ID = {label[1:]: index for index, (label, *_rest) in enumerate(STUBS, 1)}

# Poke targets 1..18: context 0..6, then view and global bytes.
POKE_TARGETS = (
    *(f"CTX + {i}" for i in range(7)),
    "_spectrum_setup_view + 9",
    "_spectrum_setup_view + 12",
    "_spectrum_setup_view + 14",
    "_spectrum_setup_view + 15",
    "_spectrum_setup_view + 16",
    "_spectrum_setup_view + 17",
    "_spectrum_setup_view + 18",
    "_spectrum_setup_view + 21",
    "_netchesszx_timezone",
    "_netchesszx_board_theme_index",
    "_netchesszx_piece_set_index",
)

ARGS = {
    "none": "    call log_none\n",
    "l": "    ld e,l\n    ld d,0\n    ld b,d\n    ld c,d\n    call log_entry\n",
    "hl": "    ld (stub_hl),hl\n    ex de,hl\n    ld bc,0\n    call log_entry\n",
    "stack_b": "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    ld d,0\n    ld b,d\n"
    "    ld c,d\n    call log_entry\n",
    "stack_wb": "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
    "    inc hl\n    ld c,(hl)\n    ld b,0\n    call log_entry\n",
    "stack_ww": "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
    "    inc hl\n    ld c,(hl)\n    inc hl\n    ld b,(hl)\n    call log_entry\n",
}
EFFECTS = {
    "": "",
    "store": "    ld hl,(stub_hl)\n    ld (_spectrum_setup_view + 17),hl\n",
    "dispatch": "    ld hl,seed_dctx\n    ld de,CTX\n    ld bc,7\n    ldir\n"
    "    ld hl,(seed_dvis)\n    ld (_spectrum_setup_view + 17),hl\n"
    "    ld hl,(seed_ddef)\n    ld (_spectrum_setup_view + 15),hl\n"
    "    ld a,(seed_dtz)\n    ld (_netchesszx_timezone),a\n",
}
RETURNS = {
    "void": "    jp scramble\n",
    "byte": "    jp ret_byte\n",
    "word": "    jp ret_word\n",
}


def stubs() -> str:
    return "".join(
        f"{label}:\n    ld a,{ID[label[1:]]}\n"
        + ARGS[kind]
        + EFFECTS[effect]
        + RETURNS[ret]
        for label, kind, ret, effect in STUBS
    )


HARNESS = f"""
SECTION code_user
CTX EQU {CTX}
test_start:
    ld sp,0xff00
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
setup_case:
    ld hl,(case_ptr)
    ld de,seed_entry
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld hl,seed_ctx
    ld de,CTX
    ld bc,7
    ldir
    ld hl,seed_view
    ld de,_spectrum_setup_view + {V}
    ld bc,14
    ldir
    ld a,(seed_tz)
    ld (_netchesszx_timezone),a
    ld a,(seed_theme)
    ld (_netchesszx_board_theme_index),a
    ld a,(seed_set)
    ld (_netchesszx_piece_set_index),a
    ld hl,seed_bytes
    ld (p_byte),hl
    ld hl,seed_words
    ld (p_word),hl
    ld hl,seed_pokes
    ld (p_poke),hl
    ld hl,rec_log
    ld (log_ptr),hl
    ld hl,rec_count
    ld b,{LOG + 1}
clear_log:
    ld (hl),0
    inc hl
    djnz clear_log
    ld hl,0x1d2b
    ld (junk),hl
    ld hl,0xfe00
    ld b,0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld ix,0x1234
    ld iy,0x5c3a
    ld bc,0x5555
    ld de,0x6666
    ld a,(seed_key)
    ld l,a
    ld a,(seed_h)
    ld h,a
    ld a,(seed_entry)
    or a
    jr nz,not_step
    call _spectrum_setup_step
    jr called
not_step:
    dec a
    jr nz,not_open
    call _spectrum_setup_open
    jr called
not_open:
    call _spectrum_setup_redraw
called:
    ld a,l
    ld (rec_ret),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,CTX
    ld de,rec_ctx
    ld bc,7
    ldir
    ld hl,_spectrum_setup_view + {V}
    ld de,rec_view
    ld bc,14
    ldir
    ld a,(_netchesszx_timezone)
    ld (rec_glob),a
    ld a,(_netchesszx_board_theme_index)
    ld (rec_glob + 1),a
    ld a,(_netchesszx_piece_set_index)
    ld (rec_glob + 2),a
    ld hl,0xfe00
    ld b,0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (stack_low),hl
    ld hl,rec_ret
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
{result_next("setup_case")}
{stubs()}
log_none:
    ld de,0
    ld b,d
    ld c,d
; A = id, DE and BC = argument bytes. Logs them with context bytes 0-2 and
; the visible mask, then applies the scripted poke (target, value).
log_entry:
    push hl
    push af
    ld hl,rec_count
    ld a,(hl)
    cp {LOG_N}
    jr c,log_room
    ld (hl),0xff
    pop af
    jr log_poke
log_room:
    inc (hl)
    pop af
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl
    ld a,(CTX)
    ld (hl),a
    inc hl
    ld a,(CTX + 1)
    ld (hl),a
    inc hl
    ld a,(CTX + 2)
    ld (hl),a
    inc hl
    ld a,(_spectrum_setup_view + 17)
    ld (hl),a
    inc hl
    ld a,(_spectrum_setup_view + 18)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
log_poke:
    ld hl,(p_poke)
    ld a,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld (p_poke),hl
    or a
    jr z,log_done
    add a,a
    ld l,a
    ld h,0
    push de
    ld de,poke_table - 2
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld a,c
    ld (de),a
    pop de
log_done:
    pop hl
    ret

ret_byte:
    ld hl,(p_byte)
    ld a,(hl)
    inc hl
    ld (p_byte),hl
    ld (stub_tmp),a
    call scramble
    ld a,(stub_tmp)
    ld l,a
    ld a,b
    ret
ret_word:
    ld hl,(p_word)
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (p_word),hl
    ld (stub_tmp),de
    call scramble
    ld hl,(stub_tmp)
    ret

; Scramble A, BC, DE, HL and the flags.
{SCRAMBLE}
poke_table:
{"".join(f"    defw {target}" + chr(10) for target in POKE_TARGETS)}
_spectrum_app_overlay_load_error: defb 0
_spectrum_setup_view: defs 56
_netchesszx_timezone: defb 0
_netchesszx_board_theme_index: defb 0
_netchesszx_piece_set_index: defb 0
seed_entry: defb 0
seed_key: defb 0
seed_h: defb 0
seed_ctx: defs 7
seed_dctx: defs 7
seed_view: defs 14
seed_dvis: defw 0
seed_ddef: defw 0
seed_dtz: defb 0
seed_tz: defb 0
seed_theme: defb 0
seed_set: defb 0
seed_bytes: defs 8
seed_words: defs 6
seed_pokes: defs {2 * POKES}
poke_spill: defs 64
rec_ret: defb 0
rec_count: defb 0
rec_log: defs {LOG}
rec_ctx: defs 7
rec_view: defs 14
rec_glob: defs 3
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
p_byte: defw 0
p_word: defw 0
p_poke: defw 0
log_ptr: defw 0
stub_hl: defw 0
stub_tmp: defw 0
junk: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""

# (pattern, replacement[, only target]) in the ASM text. Every pattern must
# match exactly once. Mutants change one branch, constant, read or write.
MUTANTS = (
    # Entry state and HELP
    (
        r"(ld\s+l,)\(ix-1\)(\s+call\s+_spectrum_setup_apply_timezone)",
        r"ld a,(_netchesszx_timezone)\n ld l,a\2",
    ),
    (r"call\s+_netchesszx_asm_ld_hl_ixm4", r"ld hl,(_spectrum_setup_view + 17)"),
    (r"(jr\s+)z(,sstep_dispatch)", r"\g<1>nz\2"),
    (r"(call\s+)z(,_spectrum_setup_redraw)", r"\g<1>nz\2"),
    (r"(jr\s+)nz(,sstep_loaded)", r"\g<1>z\2"),
    (r"(jr\s+nz,sstep_loaded\s+)inc\s+a", r"\g<1>nop"),
    (r"(call\s+z,_spectrum_setup_redraw\s+jp\s+)sstep_suppress", r"\g<1>sstep_zero"),
    # DISPATCH context and actions
    (r"(ld\s+hl,)(\s*0x5fe0\s*\+\s*1)", r"\g<1>\2 + 1"),
    (
        r"ld\s+e,\(hl\)(\s+inc\s+hl\s+)ld\s+d,\(hl\)(\s+inc\s+hl\s+ld\s+c,\(hl\))",
        r"ld d,(hl)\1ld e,(hl)\2",
    ),
    (
        r"ld\s+c,\(hl\)(\s+inc\s+hl\s+)ld\s+b,\(hl\)(\s+inc\s+hl\s+ld\s+a,\(hl\))",
        r"ld b,(hl)\1ld c,(hl)\2",
    ),
    (r"(push\s+hl\s+)push\s+bc(\s+push\s+de\s+ld\s+a,b)", r"\1push de\2"),
    (r"(cp\s+)3(\s+jr\s+nz,sstep_not_start)", r"\g<1>2\2"),
    (
        r"(call\s+_spectrum_setup_start\s+jp\s+)_netchesszx_asm_leave_ix",
        r"\1sstep_zero",
    ),
    (r"(cp\s+)6(\s+jr\s+nz,sstep_not_review)", r"\g<1>1\2"),
    (
        r"(call\s+_spectrum_setup_review\s+jp\s+)_netchesszx_asm_leave_ix",
        r"\1sstep_zero",
    ),
    (r"(cp\s+)7(\s+jr\s+nz,sstep_not_help)", r"\g<1>8\2"),
    (r"call\s+_spectrum_setup_help", "nop"),
    (r"(call\s+_spectrum_setup_help\s+jp\s+)sstep_suppress", r"\1sstep_zero"),
    (r"(cp\s+)8(\s+jr\s+nz,sstep_not_info)", r"\g<1>9\2"),
    (r"ld\s+l,\(ix-6\)(\s+call\s+_spectrum_setup_info)", r"ld l,(ix-5)\1"),
    (r"call\s+_spectrum_setup_info", "nop"),
    (r"(call\s+_spectrum_setup_info\s+jp\s+)sstep_suppress", r"\1sstep_zero"),
    (r"(cp\s+)4(\s+jp\s+z,sstep_save)", r"\g<1>1\2"),
    (r"(cp\s+)5(\s+jr\s+nz,sstep_visible)", r"\g<1>8\2"),
    # The visible mask and context writes for PAINT
    (r"(bit\s+)0(,\(ix-5\)\s+jr\s+z,sstep_theme)", r"\g<1>4\2"),
    (r"(cp\s+)2(\s+jr\s+z,sstep_theme)", r"\g<1>5\2"),
    (
        r"(jr\s+z,sstep_theme\s+ld\s+hl,\(_spectrum_setup_view\s*\+\s*)15(\))",
        r"\g<1>17\2",
    ),
    (r"ld\s+a,\(ix-2\)(\s+ld\s+\(hl\),a)", r"ld a,(ix-1)\1"),
    (r"ld\s+a,\(ix-10\)(\s+ld\s+\(hl\),a)", r"ld a,(ix-9)\1"),
    # BOARD theme
    (r"(bit\s+)7(,\(ix-10\))", r"\g<1>6\2"),
    (
        r"(ld\s+a,\(_spectrum_setup_view\s*\+\s*)14(\)\s+ld\s+hl,_netchesszx_board_theme_index)",
        r"\g<1>13\2",
    ),
    (r"(cp\s+\(hl\)\s+jr\s+)z(,sstep_paint)", r"\g<1>nz\2"),
    (
        r"(jr\s+z,sstep_paint\s+push\s+af\s+)inc\s+sp(\s+call\s+_netchesszx_board_theme_apply)",
        r"\1nop\2",
    ),
    (r"call\s+_spectrum_gui_restore_board_area", r"nop", "Next"),
    # PAINT, VIEW and SET
    (r"(bit\s+)1(,\(ix-5\))", r"\g<1>2\2"),
    (r"(bit\s+)6(,\(ix-5\))", r"\g<1>5\2"),
    (r"(cp\s+2\s+jp\s+)z(,sstep_set)", r"\g<1>nz\2"),
    # RENDER
    (r"(bit\s+0,\(ix-5\)\s+jr\s+)z(,sstep_edit)", r"\g<1>nz\2"),
    (r"(ld\s+e,\(ix-)10(\))", r"\g<1>6\2"),
    (r"(ld\s+b,\(ix-)8(\))", r"\g<1>7\2"),
    (r"(ld\s+b,\(ix-8\)\s+ld\s+c,)0", r"\g<1>1"),
    # EDIT and TIME
    (r"(bit\s+)2(,\(ix-5\))", r"\g<1>3\2"),
    (r"(ld\s+a,l\s+cp\s+)4", r"\g<1>5"),
    (r"ld\s+h,0(\s+call\s+_netchesszx_setup_render_edit_line)", r"nop\1"),
    (r"(jr\s+)c(,sstep_sync)", r"\g<1>nc\2"),
    (r"(and\s+)0x18", r"\g<1>0x08"),
    # Board view, notice and SUPPRESS
    (r"call\s+_session_setup_sync_board_view", r"nop"),
    (r"(ld\s+a,\(ix-6\)\s+cp\s+)7", r"\g<1>8"),
    (r"(jr\s+)nc(,sstep_flag)", r"\g<1>c\2"),
    (r"(defw\s+0,\s*)0x0033", r"\g<1>0x0034"),
    (r"0x0129", r"0x0139"),
    (r"0x012a", r"0x012c"),
    (r"(or\s+h\s+call\s+)nz,(_spectrum_gui_notify_msg)", r"\1\2"),
    (r"(bit\s+)3(,\(ix-5\))", r"\g<1>4\2"),
    (r"(sstep_zero:\s+ld\s+l,)0", r"\g<1>1"),
    # SET
    (r"(ld\s+hl,\(_spectrum_setup_view\s*\+\s*)12(\))", r"\g<1>9\2"),
    (r"(ld\s+hl,_spectrum_setup_view\s*\+\s*)12", r"\g<1>14"),
    (r"(jr\s+)nz(,sstep_set_other)", r"\g<1>z\2"),
    (r"(ld\s+de,)0x0100", r"\g<1>0x0180"),
    (r"(ld\s+bc,)0xff00", r"\g<1>0xfe00"),
    (r"(call\s+srender\s+jr\s+)sstep_suppress", r"\1sstep_zero"),
    # SAVE
    (
        r"ld\s+hl,\(_spectrum_setup_view\s*\+\s*17\)(\s+push\s+hl\s+ld\s+hl,\(_spectrum_setup_view)",
        r"ld l,(ix-4)\n ld h,(ix-3)\1",
    ),
    (
        r"(call\s+_netchesszx_setup_time_commit\s+ld\s+a,l\s+or\s+a\s+jr\s+)z",
        r"\g<1>nz",
    ),
    (r"(ld\s+\(\s*0x5fe0\s*\+\s*)1(\),de)", r"\g<1>2\2"),
    (r"(or\s+)2\b", r"\g<1>3"),
    (r"(bit\s+)4(,d)", r"\g<1>3\2"),
    (r"(or\s+)4\b", r"\g<1>8"),
    (r"(bit\s+)4(,h)", r"\g<1>3\2"),
    (r"(pop\s+af\s+or\s+a\s+jr\s+)nz(,sstep_suppress)", r"\g<1>z\2"),
    (r"(ld\s+hl,)0x011d", r"\g<1>0x001d"),
    (r"(call\s+_spectrum_gui_notify_msg\s+jr\s+)sstep_suppress", r"\1sstep_zero"),
    # session_setup_render
    (r"(ld\s+a,b\s+dec\s+a\s+jr\s+)nz(,srender_dirty)", r"\g<1>z\2"),
    (r"(and\s+)2\b", r"\g<1>4"),
    (r"inc\s+b(\s+srender_dirty:)", r"nop\1"),
    # The C as written: the force bit-1 clear that SDCC drops.
    (r"(inc\s+b)(\s+srender_dirty:)", r"\1\n res 1,e\2"),
    (r"(xor\s+l\s+)or\s+e", r"\1and e"),
    (r"(_spectrum_setup_view\s*\+\s*)18(\))", r"\g<1>16\2"),
    (
        r"push\s+bc(\s+)push\s+de(\s+call\s+_spectrum_setup_set_visible)",
        r"push de\1push bc\2",
    ),
    (r"(ld\s+hl,)0x00ff", r"\g<1>0x00fe"),
    # spectrum_setup_open
    (r"(push\s+hl\s+call\s+_spectrum_help_close\s+)pop\s+hl", r"\1pop de"),
    (
        r"push\s+hl\s+call\s+_spectrum_help_close\s+pop\s+hl(\s+)"
        r"call\s+_netchesszx_setup_time_init",
        r"call _netchesszx_setup_time_init\1push hl\n call _spectrum_help_close\n pop hl",
    ),
    (r"(ld\s+a,\(_spectrum_setup_view\s*\+\s*)14(\)\s+push\s+af)", r"\g<1>13\2"),
    (
        r"(\+\s*14\)\s+push\s+af\s+)inc\s+sp(\s+call\s+_netchesszx_board_theme_apply\s+)"
        r"inc\s+sp",
        r"\1nop\2pop af",
    ),
    (r"(inc\s+sp\s+ld\s+hl,\(_spectrum_setup_view\s*\+\s*)15(\))", r"\g<1>17\2"),
    (r"(ld\s+de,)0\b", r"\g<1>1"),
    (r"(jr\s+ssetup_full)", r"\1 + 3"),
    # spectrum_setup_redraw
    (
        r"ld\s+hl,\(_spectrum_setup_view\s*\+\s*15\)(\s+call\s+_netchesszx_setup_compute_visible"
        r"\s+push\s+hl\s+)call\s+_spectrum_setup_sync_visuals",
        r"call _spectrum_setup_sync_visuals\n ld hl,(_spectrum_setup_view + 15)\1nop",
    ),
    (
        r"(call\s+_spectrum_setup_sync_visuals\s+)(ld\s+a,0x30\s+ld\s+\([^)]*\),a\s+)",
        r"\2\1",
    ),
    (r"(ld\s+a,)0x30", r"\g<1>0x20"),
    (r"(ld\s+\(\s*0x5fe0\s*\+\s*)6(\),a)", r"\g<1>5\2"),
    (r"(\),a\s+)pop\s+hl(\s+ld\s+de,0x0fff)", r"\1pop de\2"),
    (r"(ld\s+de,)0x0fff", r"\g<1>0x07ff"),
    # The shared full render tail
    (r"(ld\s+bc,)0xff01", r"\g<1>0xff00"),
    (r"(ld\s+bc,)0xff01", r"\g<1>0xfe01"),
    (r"(call\s+srender\s+)jp\s+_session_setup_sync_board_view", r"\1ret"),
)


def cases() -> list[bytes]:
    rng = random.Random(0x5E7B)

    def byte() -> int:
        return rng.choice((0, 1, 2, 0x80, 0xFF))

    def word() -> int:
        return rng.randrange(0x10000)

    out = []
    for index in range(STEP_BATCHES * BATCH):
        entry = rng.choice((0,) * 18 + (1, 2))
        scenario = rng.choice(("help",) * 3 + ("fail",) + ("step",) * 16)
        view = [rng.randrange(256) for _ in range(14)]
        view[12 - V] = rng.randrange(4)  # SET focus
        view[14 - V] = rng.randrange(6)  # BOARD focus
        view[21 - V] = rng.choice((4, 4, 0, 1, 2, 5, 11, 0xFF))  # edit row
        visible = word()
        view[17 - V], view[18 - V] = visible & 0xFF, visible >> 8
        action = rng.choice((0, 1, 2, 2, 2, 3, 4, 4, 4, 4, 5, 5, 6, 7, 8, 0x82, 0xFF))
        force = word()
        clear = rng.choice((0, 1, 1, 1, 2, 3, 0xFF, rng.randrange(256)))
        notice = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 0x80, 0xFF))
        dctx = [
            rng.randrange(256),
            force & 0xFF,
            force >> 8,
            clear,
            action,
            notice,
            rng.randrange(256),
        ]
        dvis = rng.choice((visible, visible ^ 2, word()))
        tz = rng.randrange(256)
        theme = rng.choice((view[14 - V], rng.randrange(6)))
        piece = rng.choice((view[12 - V], rng.randrange(4)))
        returns = [byte() for _ in range(8)]
        if scenario == "help":
            returns[0] = rng.choice((1, 2, 0x80, 0xFF))
            returns[1] = rng.choice((0, 0, 1, 0x80))
        else:
            returns[0] = 0
            returns[1] = 0 if scenario == "fail" else rng.choice((1, 2, 0x80, 0xFF))
        pokes = []
        for _ in range(POKES):
            if rng.random() < 0.08:
                pokes += [rng.randrange(1, len(POKE_TARGETS) + 1), rng.randrange(256)]
            else:
                pokes += [0, 0]
        out.append(
            bytes((entry, rng.randrange(256), rng.randrange(256)))
            + bytes(rng.randrange(256) for _ in range(7))
            + bytes(dctx)
            + bytes(view)
            + dvis.to_bytes(2, "little")
            + word().to_bytes(2, "little")
            + bytes((rng.randrange(256), tz, theme, piece))
            + bytes(returns)
            + b"".join(word().to_bytes(2, "little") for _ in range(3))
            + bytes(pokes)
        )
        assert len(out[-1]) == SEED
    # Open and redraw: every flags class, then one scripted poke per call for
    # each byte they read or write (poke target ids as in POKE_TARGETS).
    scripted = [
        *((1, t, i) for t in (8, 10, 11, 12, 13, 14) for i in range(9)),
        *((2, t, i) for t in (8, 11, 12, 13, 14) for i in range(7)),
        *((2, 7, i) for i in range(7) for _ in range(8)),
    ]
    flag_cycle = (0, 0xFF, 1, 2, 4, 7, 0, 0xFF, 3, 5, 6, 0x80)
    opens = 0
    for index in range(OPEN_BATCHES * BATCH):
        entry, target, call = (
            scripted[index] if index < len(scripted) else (1 + index % 2, 0, 0)
        )
        flags = rng.randrange(256)
        if entry == 1:
            flags, opens = flag_cycle[opens % len(flag_cycle)], opens + 1
        ctx = [rng.randrange(256) for _ in range(7)]
        ctx[6] = rng.choice((0x30, 0, 0xFF, ctx[6]))
        view = [rng.randrange(256) for _ in range(14)]
        visible = word()
        view[17 - V], view[18 - V] = visible & 0xFF, visible >> 8
        pokes = [0] * (2 * POKES)
        if target:
            pokes[2 * call : 2 * call + 2] = (target, rng.randrange(256))
        else:
            for slot in range(9):
                if rng.random() < 0.15:
                    pokes[2 * slot : 2 * slot + 2] = (
                        rng.randrange(1, len(POKE_TARGETS) + 1),
                        rng.randrange(256),
                    )
        words = (rng.choice((visible, word())), word(), word())
        out.append(
            bytes((entry, flags, rng.randrange(256)))
            + bytes(ctx)
            + bytes(rng.randrange(256) for _ in range(7))
            + bytes(view)
            + bytes(rng.randrange(256) for _ in range(8))
            + bytes(byte() for _ in range(8))
            + b"".join(w.to_bytes(2, "little") for w in words)
            + bytes(pokes)
        )
        assert len(out[-1]) == SEED
    return out


def build(tmp: Path, name: str, functions: str) -> Vector:
    functions = "\n".join(
        line
        for line in functions.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "SECTION "))
    )
    vector = Vector(tmp, name, HARNESS + functions + "\n" + helpers(), ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    data = vector.run(seed, counter=120_000_000).data(
        "result_data", len(batch) * RECORD
    )
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    low = lambda record: int.from_bytes(record[RECORD - 8 : RECORD - 6], "little")
    for got, want, case in zip(asm, c, batch):
        assert want[1] <= LOG_N, (where, case.hex())
        assert got[1 : RECORD - 8] == want[1 : RECORD - 8], (
            where,
            case.hex(),
            got.hex(),
            want.hex(),
        )
        assert case[0] or got[0] == want[0], (where, case.hex(), got[0], want[0])
        assert got[RECORD - 6 :] == want[RECORD - 6 :] == ABI, (where, case.hex())
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))


def calls(record: bytes) -> list[tuple[int, ...]]:
    """(id, four argument bytes, ctx 0..2, visible mask) per call."""
    log = record[2 : 2 + 10 * record[1]]
    return [
        (*log[i : i + 8], int.from_bytes(log[i + 8 : i + 10], "little"))
        for i in range(0, len(log), 10)
    ]


def coverage(records: list[bytes], script: list[bytes]) -> dict[str, int]:
    seen: dict[str, int] = {}

    def hit(name: str) -> None:
        seen[name] = seen.get(name, 0) + 1

    for record, case in zip(records, script):
        log = calls(record)
        ids = [call[0] for call in log]
        returns = case[SEED - 2 * POKES - 14 : SEED - 2 * POKES - 6]
        if any(case[SEED - 2 * POKES : SEED - 2 * POKES + 2 * len(log) : 2]):
            hit("state rewritten by a callee")
        if case[0] == 2:
            hit("redraw")
            pokes = case[SEED - 2 * POKES :]
            if pokes[2] == 7:  # call 1 is spectrum_setup_sync_visuals
                hit("redraw: flags byte rewritten by sync_visuals")
            if 7 in pokes[4:14:2]:
                hit("redraw: flags byte rewritten after the store")
            continue
        if case[0]:
            hit("open")
            flags = case[1]
            if flags in (0, 0xFF):
                hit("open: RTC probe" if flags else "open: no flags")
            for bit, name in ((1, "clean"), (2, "complete"), (4, "restore")):
                if flags & bit and flags != 0xFF:
                    hit(f"open: {name}")
            render = ids.index(ID["netchesszx_setup_render_overlay"])
            dirty = log[render][1] | log[render][2] << 8
            hit("open: rows dirty" if dirty else "open: nothing dirty")
            continue
        if returns[0]:
            hit("help: redraw" if not returns[1] else "help: stays")
            assert (ID["spectrum_setup_sync_visuals"] in ids) == (not returns[1]), ids
            continue
        if not returns[1]:
            hit("dispatch failed")
            assert ids[-1] == ID["spectrum_gui_notify"] and log[-1][3] == 1, ids
            continue
        dctx = case[10:17]
        force, clear, action, notice, flags = (
            dctx[1] | dctx[2] << 8,
            dctx[3],
            dctx[4],
            dctx[5],
            dctx[6],
        )
        if action in (3, 6, 7, 8):
            hit({3: "START", 6: "REVIEW", 7: "HELP", 8: "INFO"}[action])
            continue
        if action == 4:
            if not returns[2]:
                hit("SAVE: commit refused")
                continue
            hit("SAVE: saved" if returns[3] else "SAVE: save failed")
            hit(
                "SAVE: defined bit 12"
                if ID["netchesszx_setup_compute_visible"] in ids
                else "SAVE: defined bit 12 clear"
            )
            continue
        if action == 5:
            hit("TIMEZONE")
        if force & 0x80:
            hit(
                "theme applied"
                if ID["netchesszx_board_theme_apply"] in ids
                else "theme unchanged"
            )
        if ID["netchesszx_setup_paint_attrs"] in ids:
            hit("PAINT")
        if ID["spectrum_next_3d_apply_setup_view"] in ids:
            hit("VIEW")
        if action == 2:
            hit(
                "SET: loaded"
                if ID["spectrum_setup_accept_set"] in ids
                else "SET: did not load"
            )
            continue
        renders = [
            call for call in log if call[0] == ID["netchesszx_setup_render_overlay"]
        ]
        if flags & 1:
            hit("RENDER")
            mode_clear, dirty = renders[0][4], renders[0][1] | renders[0][2] << 8
            if clear == 1 and mode_clear == 2:
                hit("render: LINK_FIRST shown, clear from LINK_SECOND")
                if force & 2:
                    hit("render: LINK row kept dirty (SDCC)")
                    assert dirty & 2, log
            elif clear == 1:
                hit("render: LINK_FIRST kept")
        edits = ids.count(ID["netchesszx_setup_render_edit_line"]) - len(renders)
        if flags & 4:
            hit("EDIT: row drawn" if edits else "EDIT: TIME row skipped")
        if flags & 0x30:
            hit(
                "TIME/ACTION: RENDER drew them"
                if flags & 1
                else "TIME/ACTION: own call"
            )
        if notice in (1, 3, 4, 5, 6):
            hit("notice shown")
        elif notice in (0, 2):
            hit("notice empty")
        else:
            hit("notice out of range")
        if flags & 8:
            hit("SUPPRESS")
    return seen


EXPECTED = (
    "state rewritten by a callee",
    "open",
    "open: no flags",
    "open: RTC probe",
    "open: clean",
    "open: complete",
    "open: restore",
    "open: rows dirty",
    "open: nothing dirty",
    "redraw",
    "redraw: flags byte rewritten by sync_visuals",
    "redraw: flags byte rewritten after the store",
    "help: redraw",
    "help: stays",
    "dispatch failed",
    "START",
    "REVIEW",
    "HELP",
    "INFO",
    "SAVE: commit refused",
    "SAVE: saved",
    "SAVE: save failed",
    "SAVE: defined bit 12",
    "SAVE: defined bit 12 clear",
    "TIMEZONE",
    "theme applied",
    "theme unchanged",
    "PAINT",
    "VIEW",
    "SET: loaded",
    "SET: did not load",
    "RENDER",
    "render: LINK_FIRST shown, clear from LINK_SECOND",
    "render: LINK row kept dirty (SDCC)",
    "render: LINK_FIRST kept",
    "EDIT: row drawn",
    "EDIT: TIME row skipped",
    "TIME/ACTION: RENDER drew them",
    "TIME/ACTION: own call",
    "notice shown",
    "notice empty",
    "notice out of range",
    "SUPPRESS",
)


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_setup_step_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(SOURCE, ASM_NAMES, defines, tmp)
            c = compile_functions(
                SOURCE, C_NAMES, (*defines, "-DSETUP_STEP_ASM=0"), tmp
            )
            assert "srender:" in asm and "srender:" not in c
            asm_vector = build(tmp, f"asm_{target}", asm)
            c_vector = build(tmp, f"c_{target}", c)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(
                    run(asm_vector, batch),
                    want[index],
                    batch,
                    f"{target} batch {index}",
                )
            seen = coverage([r for chunk in want for r in chunk], script)
            thin = {
                name: seen.get(name, 0) for name in EXPECTED if seen.get(name, 0) < 8
            }
            assert not thin, (target, thin, seen)
            caught = 0
            for n, (pattern, repl, *only) in enumerate(MUTANTS):
                if only and only[0] != target:
                    continue
                assert len(re.findall(pattern, asm)) == 1, ("mutant pattern", pattern)
                mutated = re.sub(pattern, repl, asm, count=1)
                vector = build(tmp, f"mutant{n}_{target}", mutated)
                try:
                    for index in (*range(6), *range(STEP_BATCHES, len(batches))):
                        batch = batches[index]
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {n} {pattern!r} survived")
            end = "_session_setup_sync_board_view"
            size = asm_vector.address(end) - asm_vector.address("_spectrum_setup_step")
            c_size = c_vector.address(end) - c_vector.address("_spectrum_setup_step")
            print(
                f"[OK] {target} setup step: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; ASM {size} B, C {c_size} B"
            )


if __name__ == "__main__":
    main()
