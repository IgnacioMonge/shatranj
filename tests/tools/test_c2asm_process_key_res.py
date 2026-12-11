#!/usr/bin/env python3
"""Compare process_local_key()'s C and ASM opcodes.

process_local_key() is compiled twice from app.c with the production
resident flags: once as the hand-written ASM (spectrum/app/process_key_asm.inc,
APP_KEY_ASM=1) and once as its C reference (APP_KEY_ASM=0). The ASM build
also yields the session_fact_* entries of transitions.inc, which the ASM
calls and the harness links as real code. Both versions run under one
harness. Every other callee is a stub that logs, in call order, its stub
index, its argument (L, HL or the string at HL) and a snapshot of every
variable either version reads or writes, then returns a scripted L (each
stub has two scripted results, used in turn) with the other registers and
flags scrambled. After the k-th call one variable may flip, so a read or
write moved across a call shows up as a different log. A case passes when
both logs, the result, the final variables, SP, IX and IY match.

The cases cover each branch on both targets: the editor preview stop, key 0,
the About/statistics page with Classic's changelog swap, the game-over
statistics rule and restart BREAK, every confirmation value with the FILE
erase alias and its results, RESUME, the peer and transfer gates, FILE,
help, the menu key, the editor, ENTER, the game-over gate and the cursor
keys. Pass-through results (fileui_process_key, input_submit,
cursor_select_or_move, session_accept_confirm, session_reject_confirm) are
scripted and each has a mutant. Every stub entry records the stack below
the handler's return address; per callee the ASM may not keep more than the
C. A second pass runs the base cases on copies of both bodies with a marker
after each label and conditional branch; every marker of both versions must
be reached. Key 0, which runs on every loop pass, is timed with z88dk-ticks
and may not be slower in ASM. Last, seeded mutants of the ASM must each fail
some case.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_confirm_res import (
    COVER_SIZE,
    helpers,
    instrument,
    marker_lines,
    seen,
)
from test_spectrum_asm_vectors import required_tool

SOURCE = "src/spectrum/app/app.c"
ENTRY = "process_local_key"
REFERENCE = "process_local_key_reference"
FACTS = "session_app_facts"
APP_DEFINES = (
    "-DNETCHESSZX_PORT=5000",
    "-DNETCHESSZX_MQTT_HOST_TOKEN=broker.hivemq.com",
    "-DNETCHESSZX_MQTT_PORT=1883",
    "-DNETCHESSZX_MQTT_CODE_TOKEN=NC0000",
)
# Static callees the ASM names only from #asm: SDCC must still emit them.
STATIC_CALLEES = (
    "input_stop_and_show_cursor",
    "about_restore_game",
    "notify_wait_opponent",
    "notify_wait_opponent_ack",
    "suppress_current_key",
    "fileui_erase_selected",
    "fileui_io_error",
    "fileui_process_key",
    "local_load_game",
    "input_submit",
    "cursor_select_or_move",
    "restore_transfer_pending",
    "restore_cancel_pending_request",
    "disconnect_to_setup",
    "session_game_over_idle",
    "session_accept_confirm",
    "session_reject_confirm",
    "note_store",
    "fileui_save_selected",
)

# Variables, in harness order. chlog_attr mirrors the Classic changelog
# title attribute at 0x588c (the harness copies it there); note_gap is
# the byte of local_input where the bare comment word ends.
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_netchesszx_session_role", 1),
    ("_netchesszx_transport", 1),
    ("_netchesszx_host_color_ready", 1),
    ("_netchesszx_local_color", 1),
    ("_spectrum_editor_active", 1),
    ("_confirm_action", 1),
    ("chlog_attr", 1),
    ("note_gap", 1),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
OFFSET = {}
_at = 0
for _name, _size in VARIABLES:
    OFFSET[_name] = _at
    _at += _size
STATE = OFFSET["_netchesszx_session_state"]
PEER = OFFSET["_netchesszx_session_peer_ready_state"]
ROLE = OFFSET["_netchesszx_session_role"]
EDITOR = OFFSET["_spectrum_editor_active"]
CONFIRM = OFFSET["_confirm_action"]
ATTR = OFFSET["chlog_attr"]
GAP = OFFSET["note_gap"]
NOTE_GAP_ADDR = 8 + int(
    re.search(
        r"^#define NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR (0x[0-9a-fA-F]+)\s*$",
        (Path(__file__).resolve().parents[2] / "src/spectrum/lowram_map.h").read_text(
            encoding="utf-8"
        ),
        re.M,
    ).group(1),
    16,
)
PLY, RESIGN, OVER, CONTROL = STATE + 2, STATE + 9, STATE + 12, STATE + 14

# Stubs: (label, argument, result). Argument: "" none, "L", "HL" or "STR"
# (string at HL). Result: "q" scripted L, "v" scrambled.
STUBS = (
    ("_input_stop_and_show_cursor", "", "v"),
    ("_spectrum_gui_about_visible", "", "q"),
    ("_spectrum_render_chlog", "", "q"),
    ("_about_restore_game", "", "v"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_game_stats_open", "", "v"),
    ("_session_reject_confirm", "", "q"),
    ("_session_accept_confirm", "", "q"),
    ("_netchesszx_confirm_key_alias", "L", "q"),
    ("_local_load_game", "HL", "v"),
    ("_spectrum_recovery_retire", "", "v"),
    ("_fileui_erase_selected", "", "q"),
    ("_fileui_io_error", "", "v"),
    ("_notify_error", "STR", "v"),
    ("_disconnect_to_setup", "", "v"),
    ("_suppress_current_key", "", "v"),
    ("_notify_wait_opponent", "", "v"),
    ("_restore_transfer_pending", "", "q"),
    ("_restore_cancel_pending_request", "", "q"),
    ("_spectrum_gui_fileui_visible", "", "q"),
    ("_fileui_process_key", "L", "q"),
    ("_spectrum_help_active", "", "q"),
    ("_spectrum_help_close", "", "v"),
    ("_spectrum_gui_restore_side_panels", "", "v"),
    ("_spectrum_help_step", "L", "q"),
    ("_spectrum_gui_handle_menu_key", "L", "q"),
    ("_input_submit", "", "q"),
    ("_netchesszx_setup_nav_key_alias", "L", "q"),
    ("_spectrum_editor_append_hot", "L", "q"),
    ("_netchesszx_input_edit_key_overlay", "L", "v"),
    ("_notify_wait_opponent_ack", "", "v"),
    ("_cursor_hide", "", "v"),
    ("_netchesszx_input_edit_begin_overlay", "L", "v"),
    ("_spectrum_gui_hide_menu", "", "v"),
    ("_session_game_over_idle", "", "v"),
    ("_cursor_select_or_move", "L", "q"),
    ("_cursor_move", "L", "v"),
    ("_note_store", "HL", "v"),
    ("_fileui_save_selected", "", "v"),
)
assert len(STUBS) < 64
Q_STUBS = [label for label, _, result in STUBS if result == "q"]
# Case field -> scripted stub.
RESULTS = {
    "about": "_spectrum_gui_about_visible",
    "chlog": "_spectrum_render_chlog",
    "reject": "_session_reject_confirm",
    "accept": "_session_accept_confirm",
    "alias": "_netchesszx_confirm_key_alias",
    "erase": "_fileui_erase_selected",
    "transfer": "_restore_transfer_pending",
    "cancel": "_restore_cancel_pending_request",
    "file": "_spectrum_gui_fileui_visible",
    "filekey": "_fileui_process_key",
    "help": "_spectrum_help_active",
    "step": "_spectrum_help_step",
    "menu": "_spectrum_gui_handle_menu_key",
    "submit": "_input_submit",
    "nav": "_netchesszx_setup_nav_key_alias",
    "hot": "_spectrum_editor_append_hot",
    "select": "_cursor_select_or_move",
}
assert sorted(RESULTS.values()) == sorted(Q_STUBS)

QRES = VARS_SIZE
QCNT = QRES + 2 * len(Q_STUBS)
MUT = QCNT + len(Q_STUBS)
MUT_SIZE = 16
IMAGE_SIZE = MUT + MUT_SIZE
CASE_SIZE = IMAGE_SIZE + 1
BATCH_SIZE = 160
LOG_SIZE = 1024
DEPTH_SIZE = 128

ARGUMENTS = {
    "": "",
    "L": "    ld a,l\n    call log_a\n",
    "HL": "    call log_hl\n",
    "STR": "    call log_str\n",
}


def stubs() -> str:
    parts = []
    for index, (label, argument, result) in enumerate(STUBS, 1):
        parts.append(
            f"{label}:\n    ld (sp_probe),sp\n    push hl\n    ld a,{index}\n"
            "    call stub_enter\n    pop hl\n"
            + ARGUMENTS[argument]
            + "    call log_vars\n    call mutate\n"
        )
        if result == "q":
            parts.append(f"    ld a,{Q_STUBS.index(label)}\n    jp stub_queue\n")
        else:
            parts.append("    jp scramble\n")
    return "".join(parts)


VARIABLE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)


def harness(cover: bool) -> str:
    return f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (case_ptr),hl
    xor a
    ld (case_index),a
    ld (mismatch),a
next_case:
    xor a
    ld (impl_entry),a
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,_{REFERENCE}
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld a,64
    ld (impl_entry),a
    ld hl,_{ENTRY}
    call run_case
    ld hl,(log_ptr)
    ld (log_asm_end),hl
    ld a,(abi_bad)
    or a
    jr nz,case_abi
    ld hl,(log_ref_end)
    ld de,log_ref
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ld hl,(log_asm_end)
    ld de,log_asm
    or a
    sbc hl,de
    or a
    sbc hl,bc
    jr nz,case_bad
    ld hl,log_ref
    ld de,log_asm
compare_loop:
    ld a,(de)
    cp (hl)
    jr nz,case_bad
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,compare_loop
    ld hl,(case_ptr)
    ld de,{CASE_SIZE}
    add hl,de
    ld (case_ptr),hl
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
    jp nz,next_case
    jr finish
case_abi:
    ld a,2
    ld (mismatch),a
    jr finish
case_bad:
    ld a,1
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done

; HL = entry. Seed the image and 0x588c, call with the key in L and the other
; registers scrambled, log the result.
run_case:
    ld (entry_call+1),hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld a,(hl)
    ld (case_key),a
    ld a,(vars+{ATTR})
    ld (0x588c),a
    ld a,(vars+{GAP})
    ld ({NOTE_GAP_ADDR}),a
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld ix,0x1234
    ld iy,0x5c3a
    call scramble
    push af
    ld a,(case_key)
    ld l,a
    pop af
    ld (run_sp),sp
entry_call:
    call 0
    ld a,l
    ld (result),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld hl,(end_sp)
    ld de,(run_sp)
    or a
    sbc hl,de
    jr nz,run_abi_bad
    ld hl,(end_ix)
    ld de,0x1234
    or a
    sbc hl,de
    jr nz,run_abi_bad
    ld hl,(end_iy)
    ld de,0x5c3a
    or a
    sbc hl,de
    jr z,run_log
run_abi_bad:
    ld a,1
    ld (abi_bad),a
run_log:
    ld a,0xca
    call log_a
    ld a,(result)
    call log_a
    jp log_vars

; A = stub index: log it and keep, per implementation and stub, the deepest
; stack below the caller (callee return address included).
stub_enter:
    call log_a
    push bc
    push de
    push hl
    ld e,a
    ld a,(impl_entry)
    add a,e
    ld e,a
    ld d,0
    ld hl,(run_sp)
    ld bc,(sp_probe)
    or a
    sbc hl,bc
    dec hl
    dec hl
    ld a,l
    ld hl,depth
    add hl,de
    cp (hl)
    jr c,stub_enter_kept
    ld (hl),a
stub_enter_kept:
    pop hl
    pop de
    pop bc
    ret

log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop hl
    ret

log_hl:
    ld a,l
    call log_a
    ld a,h
    jr log_a

log_block:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_block
    ret

; Through the NUL, at most 40 bytes; keeps HL.
log_str:
    push hl
    ld b,40
log_str_loop:
    ld a,(hl)
    call log_a
    or a
    jr z,log_str_done
    inc hl
    djnz log_str_loop
log_str_done:
    pop hl
    ret

log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    pop bc
    pop hl
    ret

; Flip bit 0 of the scripted variable after this call, if any.
mutate:
    push hl
    push de
    ld hl,(mut_ptr)
    ld a,(hl)
    inc hl
    ld (mut_ptr),hl
    cp {VARS_SIZE}
    jr nc,mutate_done
    ld e,a
    ld d,0
    ld hl,vars
    add hl,de
    ld a,(hl)
    xor 1
    ld (hl),a
    ld a,(vars+{ATTR})
    ld (0x588c),a
    ld a,(vars+{GAP})
    ld ({NOTE_GAP_ADDR}),a
mutate_done:
    pop de
    pop hl
    ret

; A = scripted stub: return its next scripted result in L (two, in turn).
stub_queue:
    ld e,a
    ld d,0
    ld hl,qcnt
    add hl,de
    ld a,(hl)
    inc (hl)
    and 1
    add a,e
    add a,e
    ld e,a
    ld hl,qres
    add hl,de
    ld a,(hl)
    ld l,a
    push hl
    call scramble
    pop hl
    ld h,b
    ret

; Scramble A, BC, DE, HL and the flags.
scramble:
    ld hl,(junk)
    ld de,0x3b5d
    add hl,de
    ld (junk),hl
    ld b,h
    ld c,l
    ld d,l
    ld e,h
    ld a,h
    xor l
    ret

_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
case_key: DEFB 0
impl_entry: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
mut_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
sp_probe: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
result: DEFB 0
depth: DEFS {DEPTH_SIZE}
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{VARIABLE_DEFS}qres: DEFS {2 * len(Q_STUBS)}
qcnt: DEFS {len(Q_STUBS)}
mut: DEFS {MUT_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


# --- Cases -------------------------------------------------------------------

X, Y, N, S, C_KEY = (ord(c) for c in "xynsc")
BREAK, ENTER, MENU, SPACE = 0x8A, 13, 0x90, 0x20
DEFAULT = dict(
    key=X,
    editor=0,
    confirm=0,
    over=0,
    control=0,
    resign=0,
    ply=0,
    peer=1,
    role=1,
    attr=0x44,
    gap=0x20,
    about=0,
    chlog=1,
    reject=2,
    accept=2,
    alias=Y,
    erase=0,
    transfer=0,
    cancel=1,
    file=0,
    filekey=2,
    help=0,
    step=1,
    menu=X,
    submit=2,
    nav=0x81,
    hot=0,
    select=2,
)
CONFIRMS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 0x80, 0xFF)
# Flip targets: every scripted variable either version reads.
FLIPS = (CONFIRM, EDITOR, OVER, CONTROL, RESIGN, PLY, PLY + 1, PEER, ROLE, ATTR)
FLIP_CALLS = 8


class Background:
    """Deterministic filler for the bytes a case does not choose."""

    def __init__(self) -> None:
        self.state = 0x2F1D

    def byte(self) -> int:
        self.state = (self.state * 0x6255 + 0x3619) & 0xFFFF
        return self.state >> 8


def record(bg: Background, fields: dict, flip=None) -> bytes:
    data = bytearray(bg.byte() for _ in range(IMAGE_SIZE))
    data[PLY : PLY + 2] = fields["ply"].to_bytes(2, "little")
    data[RESIGN] = fields["resign"]
    data[OVER] = fields["over"]
    data[CONTROL] = fields["control"]
    data[PEER] = fields["peer"]
    data[ROLE] = fields["role"]
    data[EDITOR] = fields["editor"]
    data[CONFIRM] = fields["confirm"]
    data[ATTR] = fields["attr"]
    data[GAP] = fields["gap"]
    for field, label in RESULTS.items():
        values = fields[field]
        values = values if isinstance(values, tuple) else (values, values)
        at = QRES + 2 * Q_STUBS.index(label)
        data[at : at + 2] = bytes(values)
    data[QCNT:MUT] = bytes(MUT - QCNT)
    data[MUT : MUT + MUT_SIZE] = bytes([0xFF] * MUT_SIZE)
    if flip is not None:
        data[MUT + flip[0]] = flip[1]
    return bytes(data) + bytes((fields["key"],))


def case(name: str, **fields) -> tuple[str, dict]:
    merged = dict(DEFAULT)
    merged.update(fields)
    return name, merged


def families() -> list[tuple[str, dict]]:
    out = []
    # Preview stop, key 0.
    for editor, confirm, key in product((0, 1, 2, 0x82), (0, 1, 0x80), (0, X)):
        out.append(
            case(
                f"prefix e{editor} c{confirm} k{key}",
                editor=editor,
                confirm=confirm,
                key=key,
            )
        )
    # About/statistics page: Classic's changelog swap, then the close.
    for first, second, key, attr, chlog in product(
        (1, 3), (1, 3, 0), (C_KEY, ord("C"), X), (0x45, 0x44), (0, 1, 0x80)
    ):
        out.append(
            case(
                f"page {first}/{second} k{key} a{attr:02x} r{chlog}",
                about=(first, second),
                key=key,
                attr=attr,
                chlog=chlog,
            )
        )
    for first, confirm, over in product(
        (1, 3, 0x81), (0, 1, 3, 4, 10, 11, 0x80), (0, 1, 0x80)
    ):
        out.append(
            case(
                f"page close {first} c{confirm} o{over}",
                about=(first, 1),
                confirm=confirm,
                over=over,
            )
        )
    for first in (2, 0x80, 0x82):
        out.append(case(f"page off {first}", about=(first, 1)))
    # After the game: S statistics rule, BREAK on a restart prompt.
    for key, confirm, control, role in product(
        (S, BREAK), (0, 1, 2, 3, 4, 5, 10, 11), (0, 1), (0, 1, 0x80)
    ):
        out.append(
            case(
                f"over k{key} c{confirm} p{control} r{role}",
                over=1,
                key=key,
                confirm=confirm,
                control=control,
                role=role,
            )
        )
    for key, confirm in product((ENTER, Y, N, ord("S"), X), (0, 1, 3, 4, 11)):
        out.append(
            case(f"over other k{key} c{confirm}", over=1, key=key, confirm=confirm)
        )
    for over, key, confirm in product((0, 0x80), (S, BREAK), (0, 3, 4)):
        out.append(
            case(f"over {over} k{key} c{confirm}", over=over, key=key, confirm=confirm)
        )
    # Y/N prompts.
    for confirm in (0, 3, 4, 13):
        out.append(case(f"over FILE stats c{confirm}", over=1, key=S,
                        confirm=confirm, file=1, role=1))
    for confirm, key, res in product(CONFIRMS, (Y, N, X, ENTER, BREAK), (0, 1, 0x80)):
        out.append(
            case(
                f"confirm {confirm} k{key} r{res}",
                confirm=confirm,
                key=key,
                accept=res,
                reject=res,
            )
        )
    # The note prompt: the bare comment word (gap 0) or a note after it.
    for key in (Y, ord("Y"), N, ord("N"), X, ENTER, 32, BREAK, S, 0x81):
        out.append(case(f"overwrite k{key}", confirm=13, key=key))
    for key, gap in product((Y, N, X), (0, 1, 0x20, 0x80)):
        out.append(case(f"note k{key} g{gap}", confirm=12, key=key, gap=gap))
    for key, res, alias in product((Y, N, X, ENTER, BREAK), (0, 1, 0x80), (Y, N, X)):
        for erase in (0xFE, 0xFF, 0, 1, 0x80) if alias == Y else (0,):
            out.append(
                case(
                    f"erase k{key} r{res} a{alias} e{erase}",
                    confirm=10,
                    key=key,
                    accept=res,
                    reject=res,
                    alias=alias,
                    erase=erase,
                )
            )
    # Peer and transfer gates.
    for peer, key in product((0, 0x80, 2), (BREAK, X, 0x8B)):
        out.append(case(f"peer {peer} k{key}", peer=peer, key=key))
    for transfer, key, cancel in product((1, 0x80), (BREAK, X), (0, 1, 0x80)):
        out.append(
            case(
                f"transfer {transfer} k{key} c{cancel}",
                transfer=transfer,
                key=key,
                cancel=cancel,
            )
        )
    # FILE, help, menu.
    for file, filekey in product((1, 0x80, 2), (0, 1, 2, 0x80)):
        out.append(case(f"file {file} r{filekey}", file=file, filekey=filekey))
    for active, key, step, editor in product(
        (1, 0x80), (MENU, X, 0x91), (0, 1, 0x80), (0, 1)
    ):
        out.append(
            case(
                f"help {active} k{key} s{step} e{editor}",
                help=active,
                key=key,
                step=step,
                editor=editor,
            )
        )
    for key, editor, menu in product(
        (MENU, X), (0, 1, 2, 0x80), (0, X, ENTER, BREAK, SPACE)
    ):
        out.append(
            case(f"menu k{key} e{editor} m{menu}", key=key, editor=editor, menu=menu)
        )
    # Editor.
    for editor in (1, 2, 0x80):
        for menu in (BREAK, ENTER, X, SPACE, 0x81):
            submits = (0, 1, 2, 0x80) if menu == ENTER else (2,)
            navs = (ord("a"), 0, 0x81) if editor == 2 else (ord("a"),)
            hots = (0, 1, 0x80) if editor != 2 else (0,)
            for submit, nav, hot in product(submits, navs, hots):
                out.append(
                    case(
                        f"editor {editor} m{menu} s{submit} n{nav} h{hot}",
                        editor=editor,
                        menu=menu,
                        submit=submit,
                        nav=nav,
                        hot=hot,
                    )
                )
    # ENTER, the game-over gate, the cursor keys.
    for ply, over in product((0, 0x0100, 0x0001, 0x8000), (0, 1)):
        out.append(case(f"enter ply {ply:04x} o{over}", menu=ENTER, ply=ply, over=over))
    for over, menu, resign, control, role in product(
        (1, 0x80), (BREAK, X, SPACE), (0, 1, 0x80), (0, 1), (0, 1)
    ):
        out.append(
            case(
                f"gate o{over} m{menu} r{resign} p{control} h{role}",
                over=over,
                menu=menu,
                resign=resign,
                control=control,
                role=role,
            )
        )
    for nav in (SPACE, 0x81, 0x82, 0x83, 0x84, 0x80, 0x85, X, 0):
        for select in (0, 1, 2, 0x80) if nav == SPACE else (2,):
            out.append(case(f"nav {nav} s{select}", nav=nav, select=select))
    return out


# One flip after each of the first calls on these paths.
FLIP_PATHS = (
    case("deep arrow"),
    case("deep space", nav=SPACE, select=0),
    case("enter", menu=ENTER),
    case("gate idle", over=1, menu=X),
    case("gate control", over=1, menu=X, control=1),
    case("gate resign", over=1, menu=X, resign=1),
    case("editor preview", editor=2, menu=X, nav=ord("a")),
    case("editor hot", editor=1, menu=X),
    case("help step", help=1, step=0),
    case("help menu", help=1, key=MENU, editor=1),
    case("page chlog", about=(1, 1), key=C_KEY, chlog=0, confirm=3, over=1),
    case("page close", about=(3, 3), over=1),
    case("erase io", confirm=10, key=Y, erase=0xFE),
    case("erase fail", confirm=10, key=Y, erase=0xFF),
    case("resume y", confirm=11, key=Y),
    case("resume n", confirm=11, key=N),
    case("disconnect y", confirm=1, key=Y),
    case("note y", confirm=12, key=Y),
    case("note y bare", confirm=12, key=Y, gap=0),
    case("over stats", over=1, key=S, role=1),
    case("preview stop", editor=2, confirm=1, key=X),
    case("transfer", transfer=1, key=BREAK, cancel=0),
    case("peer", peer=0),
)


def base_cases() -> list[tuple[str, bytes]]:
    bg = Background()
    return [(name, record(bg, fields)) for name, fields in families()]


def flip_cases() -> list[tuple[str, bytes]]:
    bg, out = Background(), []
    for (name, fields), call, target in product(FLIP_PATHS, range(FLIP_CALLS), FLIPS):
        out.append(
            (
                f"{name} flip {target} after call {call}",
                record(bg, fields, (call, target)),
            )
        )
    return out


# --- Mutants -----------------------------------------------------------------

BOTH = ("Classic", "Next")


def drop_result(prefix: str, branch: str, skip: str, callee: str) -> tuple:
    """A pass-through tail call that returns 1 instead of the callee result."""
    return (
        f"{callee} result dropped",
        rf"({prefix})j[pr]\s+{branch},{callee}\b",
        rf"\1jr\t{skip},mut_skip\n\tcall\t{callee}\n\tld\tl,1\n\tret\nmut_skip:",
        BOTH,
    )


# (description, pattern, replacement, targets) on SDCC's text of the ASM;
# each pattern must match once and each mutant must fail some case.
MUTANTS = (
    ("key 0 returns 0", r"(pkey_any:\s+ld\s+a,c\s+or\s+a\s+ld\s+l,)1", r"\g<1>0", BOTH),
    (
        "preview stop on mode 3",
        r"(ld\s+a,\(_spectrum_editor_active\)\s+cp\s+)2(\s+jr\s+nz,pkey_any)",
        r"\g<1>3\2",
        BOTH,
    ),
    ("page tests bit 7", r"rr\s+l(\s+jp\s+c,pkey_page)", r"rl\tl\1", BOTH),
    (
        "statistics for the host",
        r"(call\s+_session_fact_role\s+jr\s+)nz",
        r"\1z",
        BOTH,
    ),
    (
        "statistics ignore control_pending",
        r"call\s+_session_fact_control_pending\s+jr\s+nz,pkey_offer\s+",
        "",
        BOTH,
    ),
    (
        "restart BREAK passes",
        r"(jr\s+nc,pkey_over_stats\s+cp\s+0x8a\s+)jp\s+z,_session_reject_confirm",
        r"\1jp\tz,pkey_offer",
        BOTH,
    ),
    (
        "restart ENTER keeps the prompt",
        r"(sub\s+4\s+jr\s+nz,pkey_confirm\s+)ld\s+\(hl\),a\s+",
        r"\1",
        BOTH,
    ),
    (
        "peer BREAK waits",
        r"(call\s+_session_fact_peer\s+jr\s+nz,pkey_transfer\s+ld\s+a,c\s+cp\s+)0x8a",
        r"\g<1>0x8b",
        BOTH,
    ),
    (
        "transfer cancel failure returns 1",
        r"(call\s+_restore_cancel_pending_request\s+inc\s+l\s+dec\s+l\s+)ret\s+z\s+",
        r"\1",
        BOTH,
    ),
    ("transfer notice id", r"ld\s+hl,0x0221", r"ld\thl,0x0222", BOTH),
    drop_result(r"ld\s+l,c\s+", "nz", "z", "_fileui_process_key"),
    (
        "help step restore inverted",
        r"call\s+z,_spectrum_gui_restore_side_panels",
        r"call\tnz,_spectrum_gui_restore_side_panels",
        BOTH,
    ),
    (
        "help MENU keeps the side panels",
        r"(call\s+_spectrum_help_close\s+)call\s+_spectrum_gui_restore_side_panels\s+",
        r"\1",
        BOTH,
    ),
    (
        "menu stop ignores the editor",
        r"(ld\s+a,\(_spectrum_editor_active\)\s+or\s+a\s+push\s+bc\s+call\s+)nz"
        r"(,_input_stop_and_show_cursor)",
        r"\1z\2",
        BOTH,
    ),
    ("menu key 0 goes on", r"jr\s+z,pkey_one_b\s+(ld\s+c,a)", r"\1", BOTH),
    (
        "editor BREAK as a key",
        r"(pkey_edit:\s+ld\s+a,c\s+cp\s+)0x8a",
        r"\g<1>0x8b",
        BOTH,
    ),
    drop_result("", "z", "nz", "_input_submit"),
    (
        "preview skips the alias",
        r"call\s+_netchesszx_setup_nav_key_alias\s+(xor\s+a)",
        r"\1",
        BOTH,
    ),
    (
        "hot key result ignored",
        r"(call\s+_spectrum_editor_append_hot\s+pop\s+bc\s+)inc\s+l\s+dec\s+l",
        r"\1xor\ta",
        BOTH,
    ),
    (
        "pending ply ignored",
        r"call\s+_session_fact_pending_ply\s+jr\s+nz,pkey_wait_ack\s+",
        "",
        BOTH,
    ),
    (
        "chat begins in mode 0",
        r"(ld\s+l,)1(\s+call\s+_netchesszx_input_edit_begin_overlay)",
        r"\g<1>0\2",
        BOTH,
    ),
    (
        "game-over BREAK enters the gate",
        r"(jr\s+z,pkey_nav\s+ld\s+a,c\s+cp\s+)0x8a",
        r"\g<1>0x8b",
        BOTH,
    ),
    ("resign notice id", r"ld\s+hl,0x023d", r"ld\thl,0x023e", BOTH),
    (
        "gate control inverted",
        r"(call\s+_session_fact_control_pending\s+jr\s+)z(,pkey_over_idle)",
        r"\1nz\2",
        BOTH,
    ),
    ("KEY_RIGHT not moved", r"(sub\s+0x81\s+cp\s+)4", r"\g<1>3", BOTH),
    drop_result("", "z", "nz", "_cursor_select_or_move"),
    ("restart prompt on 5", r"(ld\s+hl,0x0113\s+cp\s+)4", r"\g<1>5", BOTH),
    (
        "restart request as reset",
        r"(ld\s+hl,0x010a\s+jr\s+z,pkey_notify\s+)inc\s+l\s+",
        r"\1",
        BOTH,
    ),
    ("restart wait inverted", r"(ld\s+hl,0x0232\s+jr\s+)z", r"\1nz", BOTH),
    ("overwrite kind", r"(pkey_cfm:\s+cp\s+)13", r"\g<1>14", BOTH),
    ("overwrite YES", r"(cp\s+)0x79(\s+jp\s+nz,pkey_one)", r"\g<1>0x0d\2", BOTH),
    ("overwrite save", r"call\s+_fileui_save_selected", "call _spectrum_recovery_retire", BOTH),
    ("erase alias skipped", r"(pkey_file_alias:\s+cp\s+)10", r"\g<1>9", BOTH),
    (
        "erase IO and fail swapped",
        r"jr\s+c,pkey_erase_fail",
        r"jr\tnc,pkey_erase_fail",
        BOTH,
    ),
    (
        "erase 0xff rejects",
        r"(add\s+a,)2(\s+jp\s+nc,_session_reject_confirm)",
        r"\g<1>1\2",
        BOTH,
    ),
    drop_result(r"dec\s+a\s+", "nz", "z", "_session_accept_confirm"),
    drop_result(r"sub\s+11\s+", "nz", "z", "_session_reject_confirm"),
    (
        "disconnect keeps the prompt",
        r"(jp\s+nz,_session_accept_confirm\s+)ld\s+\(_confirm_action\),a\s+",
        r"\1",
        BOTH,
    ),
    (
        "note Y is no kind of its own",
        r"(cp\s+)12(\s+jr\s+z,pkey_note_yes)",
        r"\g<1>13\2",
        BOTH,
    ),
    (
        "note keeps the prompt",
        r"(xor\s+a\s+)ld\s+\(_confirm_action\),a\s+(ld\s+hl,\s*0x5eb2)",
        r"\1\2",
        BOTH,
    ),
    ("note text base", r"(ld\s+hl,\s*0x5eb2\s*\+\s*)8", r"\g<1>7", BOTH),
    (
        "bare note skips a byte",
        r"(or\s+\(hl\)\s+jr\s+)z(,pkey_note_go)",
        r"\1nz\2",
        BOTH,
    ),
    (
        "note separator kept",
        r"(jr\s+z,pkey_note_go\s+)inc\s+hl\s+",
        r"\1",
        BOTH,
    ),
    (
        "note Y not suppressed",
        r"(call\s+_note_store\s+jp\s+)pkey_suppress",
        r"\1pkey_one",
        BOTH,
    ),
    ("resume N notice id", r"ld\s+hl,0x0204", r"ld\thl,0x0205", BOTH),
    (
        "resume Y names a file",
        r"(ld\s+h,a\s+ld\s+l,)a(\s+call\s+_local_load_game)",
        r"\g<1>1\2",
        BOTH,
    ),
    ("changelog title attribute", r"cp\s+0x45", r"cp\t0x44", ("Classic",)),
    ("changelog case fold", r"(ld\s+a,c\s+)or\s+0x20(\s+xor\s+0x63)", r"\1\2", ("Classic",)),
    (
        "changelog result inverted",
        r"(call\s+_spectrum_render_chlog\s+inc\s+l\s+dec\s+l\s+jr\s+)nz",
        r"\1z",
        ("Classic",),
    ),
)


# --- Runs --------------------------------------------------------------------


def strip_comments(text: str) -> str:
    return re.sub(r";[^\n]*", "", text)


def refs(text: str) -> set[str]:
    body = strip_comments(text)
    return set(re.findall(r"\b(_\w+)", body)) - set(
        re.findall(r"^\s*(\w+):", body, re.M)
    )


def live(text: str) -> str:
    """The lines outside a false IF/ELSE arm."""
    out, active = [], [True]
    for line in text.split("\n"):
        stripped = line.strip()
        word = stripped.split()[0].upper() if stripped else ""
        if word == "IF":
            active.append(stripped.split(None, 1)[1].strip() not in ("0", "0x00"))
        elif word == "ELSE":
            active[-1] = not active[-1]
        elif word == "ENDIF":
            active.pop()
        elif all(active):
            out.append(line)
    return "\n".join(out)


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> tuple:
    """(body, facts) of one build; facts is empty for the C reference."""
    tmp.mkdir()
    flags = defines + APP_DEFINES + (f"-DAPP_KEY_ASM={native}",)
    if not native:
        body = compile_functions(SOURCE, (ENTRY,), flags, tmp)
        assert "pkey_" not in body
        return body.replace(f"_{ENTRY}:", f"_{REFERENCE}:"), ""
    text = compile_functions(SOURCE, (ENTRY, FACTS), flags, tmp)
    body, facts = text.split(f"_{FACTS}:\n", 1)
    assert "pkey_" in body, "SDCC build did not take the ASM path"
    full = (tmp / "app.asm").read_text(encoding="utf-8")
    missing = [
        name for name in STATIC_CALLEES if not re.search(rf"^_{name}:", full, re.M)
    ]
    assert not missing, ("static callees not emitted under APP_KEY_ASM=1", missing)
    return body, f"_{FACTS}:\n" + facts


def run_cases(label: str, vector: Vector, inputs, depth=None, cover=None) -> None:
    for start in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[start : start + BATCH_SIZE]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(record for _, record in batch))

        ram = vector.run(seed, counter=400_000_000)
        index = ram.byte("case_index")
        if ram.byte("mismatch"):
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            raise AssertionError(
                (
                    label,
                    batch[index][0],
                    "abi" if ram.byte("mismatch") == 2 else "log",
                    batch[index][1].hex(),
                    ram.data("log_ref", ref_len).hex(),
                    ram.data("log_asm", asm_len).hex(),
                )
            )
        assert index == len(batch), (label, start, index)
        if depth is not None:
            for i, value in enumerate(ram.data("depth", DEPTH_SIZE)):
                depth[i] = max(depth[i], value)
        if cover is not None:
            for i, value in enumerate(ram.data("cover", COVER_SIZE)):
                cover[i] |= value


def vector_text(cover: bool, native: str, reference: str, facts: str) -> str:
    return (
        harness(cover)
        + stubs()
        + native
        + "process_key_native_end:\n"
        + reference
        + facts
        + helpers()
    )


def names_for(defines: tuple[str, ...]) -> list[str]:
    return [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]


def check_depth(label: str, depth: bytearray) -> str:
    """Per callee, the ASM keeps no more stack than the C."""
    deepest = [0, 0]
    for stub, (stub_label, _, _) in enumerate(STUBS, 1):
        c_depth, asm_depth = depth[stub], depth[64 + stub]
        assert asm_depth <= c_depth, (label, stub_label, c_depth, asm_depth)
        deepest = [max(deepest[0], c_depth), max(deepest[1], asm_depth)]
    return f"{deepest[0]}/{deepest[1]}"


TICKS = f"""
SECTION code_user
measure_ref:
    ld hl,_{REFERENCE}
    jr measure_run
measure_asm:
    ld hl,_{ENTRY}
measure_run:
    ld (measure_call+1),hl
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,0
measure_call:
    call 0
measure_done:
    jp measure_done
_spectrum_app_overlay_load_error:
    DEFB 0
{VARIABLE_DEFS}"""
# Key 0: (label, spectrum_editor_active, confirm_action).
TIMINGS = (("no preview", 0, 0), ("preview", 2, 0), ("preview prompt", 2, 1))


def ticks_text(native: str, reference: str, facts: str, names: list[str]) -> str:
    """Both bodies with every callee a bare RET."""
    body = TICKS + native + reference + facts + helpers()
    missing = sorted(refs(body) - set(names))
    return body + "".join(f"{name}:\n" for name in missing) + "    ret\n"


def key0_ticks(vector: Vector, entry: str, editor: int, confirm: int) -> int:
    image = bytearray(vector.original)
    image[vector.address("_spectrum_editor_active") - 0x8000] = editor
    image[vector.address("_confirm_action") - 0x8000] = confirm
    binary = vector.binary.with_name("ticks.bin")
    binary.write_bytes(image)
    ram = binary.with_suffix(".ram")
    run = subprocess.run(
        [
            required_tool("z88dk-ticks"),
            "-mz80",
            "-l",
            "0x8000",
            "-pc",
            f"{vector.address(entry):04x}",
            "-start",
            f"{vector.address('measure_call'):04x}",
            "-end",
            f"{vector.address('measure_done'):04x}",
            "-counter",
            "100000",
            "-output",
            str(ram),
            str(binary),
        ],
        cwd=binary.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    match = re.search(r"(?:Ticks:\s*)?(\d+)\s*$", run.stdout + run.stderr)
    assert match is not None, f"missing T-state count: {run.stdout}{run.stderr}"
    return int(match.group(1))


def run_target(
    label, defines, native, reference, facts, cases, base, tmp: Path
) -> None:
    extra = refs(live(native)) - refs(reference)
    assert all(name.startswith("_session_fact_") for name in extra), (label, extra)
    names = names_for(defines)
    vector = Vector(tmp, "key", vector_text(False, native, reference, facts), names)
    assert len(vector.original) < 0x7000, "vector overlaps the stack"
    depth = bytearray(DEPTH_SIZE)
    run_cases(label, vector, cases, depth=depth)
    stack = check_depth(label, depth)
    size = vector.address("process_key_native_end") - vector.address(f"_{ENTRY}")
    c_size = vector.address(f"_{FACTS}") - vector.address(f"_{REFERENCE}")

    native_cover, native_live, free = instrument(native, 0)
    reference_cover, reference_live, _ = instrument(reference, free)
    cover_vector = Vector(
        tmp, "key_cover", vector_text(True, native_cover, reference_cover, facts), names
    )
    hit = bytearray(COVER_SIZE)
    run_cases(label + " cover", cover_vector, base, cover=hit)
    missed_native = [i for i in native_live if not seen(hit, i)]
    missed_reference = [i for i in reference_live if not seen(hit, i)]
    assert not missed_native, (
        label,
        "ASM markers missed",
        marker_lines(native_cover, missed_native),
    )
    assert not missed_reference, (
        label,
        "C markers missed",
        marker_lines(reference_cover, missed_reference),
    )

    timer = Vector(tmp, "key_ticks", ticks_text(native, reference, facts, names), names)
    ticks = []
    for name, editor, confirm in TIMINGS:
        c_ticks = key0_ticks(timer, "measure_ref", editor, confirm)
        asm_ticks = key0_ticks(timer, "measure_asm", editor, confirm)
        assert asm_ticks <= c_ticks, (label, name, c_ticks, asm_ticks)
        ticks.append(f"{name} {c_ticks}/{asm_ticks}")
    print(
        f"Process key C/ASM passed ({label}, {len(cases)} cases; C {c_size} B, ASM "
        f"{size} B; facts {', '.join(sorted(extra))}; deepest stack C/ASM {stack}; "
        f"key 0 T C/ASM {', '.join(ticks)}; {len(native_live)} ASM and "
        f"{len(reference_live)} C branch markers reached)"
    )


def run_mutant(job) -> tuple[str, str, bool]:
    label, defines, native, reference, facts, cases, tmp, index = job
    description, pattern, replacement, _ = MUTANTS[index]
    mutated, count = re.subn(pattern, replacement, native)
    assert count == 1, ("mutant pattern must match once", description, label, count)
    work = tmp / f"mutant{index}"
    work.mkdir()
    # A mutant that does not assemble is an error here, not a catch.
    vector = Vector(
        work,
        "mutant",
        vector_text(False, mutated, reference, facts),
        names_for(defines),
    )
    try:
        run_cases(label, vector, cases)
    except AssertionError:
        return label, description, True
    return label, description, False


def main() -> int:
    base = base_cases()
    cases = base + flip_cases()
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    # app.c takes minutes per compile: build the four variants together.
    with tempfile.TemporaryDirectory(prefix="c2asm_key_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {
                (label, native): pool.submit(
                    compile_variant, defines, native, root / f"{index}-{native}"
                )
                for index, (label, defines) in enumerate(targets)
                for native in (1, 0)
            }
            bodies = {key: job.result() for key, job in jobs.items()}
        for index, (label, defines) in enumerate(targets):
            work = root / f"run{index}"
            work.mkdir()
            native, facts = bodies[label, 1]
            reference = bodies[label, 0][0]
            run_target(label, defines, native, reference, facts, cases, base, work)
        mutant_jobs = [
            (
                label,
                defines,
                bodies[label, 1][0],
                bodies[label, 0][0],
                bodies[label, 1][1],
                cases,
                root / f"m{t}",
                index,
            )
            for t, (label, defines) in enumerate(targets)
            for index, mutant in enumerate(MUTANTS)
            if label in mutant[3]
        ]
        for t in range(len(targets)):
            (root / f"m{t}").mkdir()
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(run_mutant, mutant_jobs))
    survivors = [
        (label, description) for label, description, caught in outcomes if not caught
    ]
    assert not survivors, ("mutants survived", survivors)
    print(
        f"[OK] process key: ASM = C on {len(cases)} cases x {len(targets)} targets, "
        f"stack no deeper, {len(MUTANTS)} mutants caught"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
