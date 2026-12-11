#!/usr/bin/env python3
"""Compare input_submit() and end_game_over() C and ASM (src/spectrum/app/app.c).

Both functions are compiled from app.c with the production resident flags
twice: as the hand-written ASM (APP_SUBMIT_ASM=1, with the app_submit_*
session views and end-game C helpers it calls, and the session_fact_*
entries of transitions.inc, all linked as real code) and as their C
reference (APP_SUBMIT_ASM=0), which includes send_local_chat(), folded into
the ASM. Both run under one harness. Every other callee
is a stub that logs, in call order, its index, its arguments (texts by
content; the move buffer by content and by whether it lies in the caller
frame), a snapshot of every variable either version reads or writes, and
returns a scripted result with the other registers and flags scrambled.
After each call a scripted variable may change, so a read or write moved
across a call shows up. A case passes when both logs, the result, the final
variables and local_input, SP, IX and IY match, no callee sees a deeper
stack under the ASM than under the C (per call), and the ASM reaches no
deeper into the stack overall (0xA5 sentinels below the entry's return
address).

A second pass runs every case again with a marker after each label and each
conditional branch of both versions; every marker must be reached (except the
one dead C branch named in run_target), and the ASM ones are reported by name. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run.
"""

from __future__ import annotations

import random
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import COVER_SIZE, instrument, marker_lines, seen
from test_c2asm_session_presence_res import APP_DEFINES, SOURCE, helpers
from test_spectrum_asm_vectors import ROOT

ENTRIES = ("input_submit", "end_game_over")
FOLDED = ("send_local_chat",)  # C only when APP_SUBMIT_ASM=0
VIEWS = ("app_submit_game_active", "app_submit_takeback_ply", "app_submit_game_ply")
END_HELPERS = ("app_submit_end_other", "app_submit_end_state")
FACTS = "session_app_facts"
NATIVE = ENTRIES + VIEWS + END_HELPERS + (FACTS,)
RENAME = re.compile(r"(?<!\w)_(input_submit|end_game_over)(?!\w)")
# Static callees that only the ASM names under APP_SUBMIT_ASM=1.
STATIC_CALLEES = (
    (
        "input_has_text",
        "note_store",
        "local_action_ready",
        "game_start_local",
        "send_local_move",
        "notify_wait_opponent_ack",
        "input_stop_and_show_cursor",
        "edit_stop_clear",
        "notify_error",
        "game_stats_refresh",
        "recovery_checkpoint",
        "pending_takeback_clear",
        "status_show_endpoint",
    )
    + VIEWS
    + END_HELPERS
)


def lowram(name: str) -> int:
    text = (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8")
    return int(
        re.search(rf"^#define {name} (0x[0-9a-fA-F]+)\s*$", text, re.M).group(1), 16
    )


LI_ADDR = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR")
LI_SIZE = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE")
STACK_LOW = 0xFE00

# Variables logged at every call: (label, size).
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_netchesszx_session_role", 1),
    ("_netchesszx_transport", 1),
    ("_netchesszx_host_color_ready", 1),
    ("_netchesszx_local_color", 1),
    ("_spectrum_editor_active", 1),
    ("_confirm_action", 1),
    ("_local_turn", 1),
    ("_game_check_state", 1),
    ("_takeback_snapshot_ply", 2),
    ("_takeback_snapshot_local", 1),
    ("_spectrum_game_stats", 28),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
OFFSET = {}
_at = 0
for _name, _size in VARIABLES:
    OFFSET[_name] = _at
    _at += _size
STATE = OFFSET["_netchesszx_session_state"]
GAME_PLY, PENDING_PLY, TAKEBACK_PLY = STATE, STATE + 2, STATE + 4
RESTORE_MASK, ACTIVE, OVER, CONTROL = STATE + 10, STATE + 11, STATE + 12, STATE + 14
COLOR = OFFSET["_netchesszx_local_color"]
EDITOR = OFFSET["_spectrum_editor_active"]
CONFIRM = OFFSET["_confirm_action"]
TURN = OFFSET["_local_turn"]
CHECK = OFFSET["_game_check_state"]
SNAP_PLY = OFFSET["_takeback_snapshot_ply"]
SNAP_LOCAL = OFFSET["_takeback_snapshot_local"]
STATS = OFFSET["_spectrum_game_stats"]

MOVE_SIZE = 6
PAYLOAD_SIZE = 64  # SPECTRUM_LINK_PAYLOAD_MAX 48, and room for p past its end
QUEUE_SIZE = 16
MUT_PAIRS = 12
# Image: variables, local_input seed, move seed, queue, mutations.
LI_SEED = VARS_SIZE
MOVE_SEED = LI_SEED + LI_SIZE
QUEUE = MOVE_SEED + MOVE_SIZE
MUT = QUEUE + QUEUE_SIZE
IMAGE_SIZE = MUT + 2 * MUT_PAIRS
CASE_SIZE = IMAGE_SIZE + 2  # + entry kind, message index
BATCH_SIZE = 100
LOG_SIZE = 1600
DEPTH_SIZE = 64

# Messages end_game_over() may get: the four it tests, the two checkmates,
# pointers one page or one byte off them, and NULL.
MESSAGES = (
    "_msg_opponent_resign",
    "_msg_resignation_lost",
    "_msg_draw_agreed",
    "_msg_stalemate",
    "_msg_checkmate_won",
    "_msg_checkmate_lost",
    "_msg_opponent_resign+0x100",
    "_msg_resignation_lost-0x100",
    "_msg_draw_agreed+1",
    "_msg_stalemate+0x100",
    "0",
)

# Stubs: (label, arguments, result). Result "q": scripted L; "v": scrambled;
# "qc": scripted L, callee pops two words; "pay": the payload buffer, refilled;
# "append": copies (dst, src) like the real one, returns dst + scripted 0..63
# (the end of the prefix, at or past the bound) and pops both words.
STUBS = (
    ("_input_has_text", "HL", "q"),
    ("_note_store", "STR", "v"),
    ("_spectrum_input_parse_move", "PARSE", "q"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_notify_wait_opponent_ack", "", "v"),
    ("_game_start_local", "BYTE", "q"),
    ("_netchesszx_input_edit_history_add_overlay", "STR", "v"),
    ("_send_local_move", "MOVE", "q"),
    ("_cursor_show", "", "v"),
    ("_edit_stop_clear", "", "v"),
    ("_spectrum_streq", "STREQ", "qc"),
    ("_local_action_ready", "", "q"),
    ("_spectrum_net_payload_scratch", "", "pay"),
    ("_spectrum_append_text", "STREQ", "append"),
    ("_netchesszx_session_send_text", "PAYLOAD", "q"),
    ("_input_stop_and_show_cursor", "", "v"),
    ("_spectrum_gui_mark_last_move", "L", "v"),
    ("_spectrum_gui_add_chat", "CHAT", "v"),
    ("_cursor_hide", "", "v"),
    ("_pending_takeback_clear", "", "v"),
    ("_spectrum_app_game_timer_stop", "", "v"),
    ("_status_show_endpoint", "", "v"),
    ("_notify_error", "STR", "v"),
    ("_recovery_checkpoint", "", "v"),
    ("_game_stats_refresh", "", "v"),
    ("_spectrum_audio_cue", "L", "v"),
)

ARGUMENTS = {
    "": "",
    "HL": "    call log_hl\n",
    "L": "    ld a,l\n    call log_a\n",
    "STR": "    call log_hl\n    call log_str\n",
    # (text, move), caller-cleared: the text pointer, whether the move buffer
    # lies in the caller frame, then the scripted move goes into it.
    "PARSE": f"""    ld hl,(sp_probe)
    inc hl
    inc hl
    ld b,2
    call log_block
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_frame
    ex de,hl
    ld hl,move_seed
    ld bc,{MOVE_SIZE}
    ldir
""",
    # (move), caller-cleared: in the frame, then its bytes.
    "MOVE": f"""    ld hl,(sp_probe)
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_frame
    ld b,{MOVE_SIZE}
    call log_block
""",
    # One stack byte, caller-cleared.
    "BYTE": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld a,(hl)
    call log_a
""",
    # (a, b), callee-cleared.
    "STREQ": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld b,4
    call log_block
""",
    # (payload) in HL: the pointer, then the whole buffer.
    "PAYLOAD": f"""    call log_hl
    push hl
    ld hl,payload_buf
    ld b,{PAYLOAD_SIZE}
    call log_block
    pop hl
""",
    # (who byte, text), caller-cleared: both, then the text.
    "CHAT": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld b,3
    call log_block
    dec hl
    ld a,(hl)
    dec hl
    ld l,(hl)
    ld h,a
    call log_str
""",
}

RESULTS = {
    "q": "    jp stub_queue\n",
    "v": "    jp scramble\n",
    "qc": """    call stub_queue
    pop de
    pop bc
    pop bc
    push de
    ret
""",
    "pay": f"""    ld hl,payload_buf
    ld de,payload_buf+1
    ld bc,{PAYLOAD_SIZE - 1}
    ld (hl),0x5a
    ldir
    call scramble
    ld hl,payload_buf
    ret
""",
    "append": f"""    call queue_pop
    and {PAYLOAD_SIZE - 1}
    push af
    ld hl,4
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push de
append_copy:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    or a
    jr nz,append_copy
    pop hl
    pop af
    ld e,a
    ld d,0
    add hl,de
    push hl
    call scramble
    pop hl
    pop de
    pop bc
    pop bc
    push de
    ret
""",
}


def stubs() -> str:
    parts = []
    for index, (label, arguments, result) in enumerate(STUBS, 1):
        parts.append(
            f"{label}:\n    ld (sp_probe),sp\n    push hl\n    ld a,{index}\n"
            "    call stub_enter\n    pop hl\n"
        )
        parts.append(ARGUMENTS[arguments])
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(RESULTS[result])
    return "".join(parts)


VARIABLE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)


def harness(cover: bool, asm_entries: tuple[str, str]) -> str:
    return f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (case_ptr),hl
    xor a
    ld (case_index),a
    ld (mismatch),a
next_case:
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,depth_ref
    ld (depth_ptr),hl
    ld hl,ref_entries
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,(run_low)
    ld (ref_low),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld hl,depth_asm
    ld (depth_ptr),hl
    ld hl,asm_entries
    call run_case
    ld hl,(log_ptr)
    ld (log_asm_end),hl
    ld a,(abi_bad)
    or a
    jr nz,case_abi
    ld hl,(run_low)
    ld de,(ref_low)
    or a
    sbc hl,de
    jr c,case_deeper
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
    ; Same calls in the same order: per call, the ASM stack is no deeper.
    ld hl,(depth_ptr)
    ld de,depth_asm
    or a
    sbc hl,de
    ld a,l
    or a
    jr z,depth_done
    ld b,a
    ld hl,depth_ref
    ld de,depth_asm
depth_loop:
    ld a,(de)
    cp (hl)
    jr z,depth_next
    jr nc,case_deeper
depth_next:
    inc hl
    inc de
    djnz depth_loop
depth_done:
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
case_deeper:
    ld a,3
    jr case_flag
case_abi:
    ld a,2
    jr case_flag
case_bad:
    ld a,1
case_flag:
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done

; HL = entry table. Seed the image and local_input, push the message for
; end_game_over, lay sentinels under the return address, call, then log.
run_case:
    push hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld a,(hl)
    ld (arg_kind),a
    inc hl
    ld a,(hl)
    ld (arg_msg),a
    ld hl,li_seed
    ld de,0x{LI_ADDR:04x}
    ld bc,{LI_SIZE}
    ldir
    pop hl
    ld a,(arg_kind)
    or a
    jr z,run_entry
    inc hl
    inc hl
run_entry:
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld (run_sp),sp
    ld a,(arg_kind)
    or a
    jr z,run_fill
    ld a,(arg_msg)
    add a,a
    ld e,a
    ld d,0
    ld hl,msg_table
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push hl
run_fill:
    ld hl,0
    add hl,sp
    ld de,STACK_LOW+2
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ld hl,STACK_LOW
fill_loop:
    ld (hl),0xa5
    inc hl
    dec bc
    ld a,b
    or c
    jr nz,fill_loop
    ld ix,0x1234
    ld iy,0x5c3a
    call scramble
    ld (pre_sp),sp
entry_call:
    call 0
    ld a,l
    ld (result),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(run_sp)
    ld de,(pre_sp)
    dec de
    dec de
    ld hl,STACK_LOW
scan_loop:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    ld a,l
    cp e
    jr nz,scan_loop
    ld a,h
    cp d
    jr nz,scan_loop
scanned:
    ld (run_low),hl
    ld hl,(end_sp)
    ld de,(pre_sp)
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
    ld a,(arg_kind)
    or a
    jr nz,run_log_state
    ld a,(result)
    call log_a
run_log_state:
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    ld hl,0x{LI_ADDR:04x}
    ld b,{LI_SIZE}
    call log_block
    ld hl,(queue_ptr)
    ld de,queue
    or a
    sbc hl,de
    ld a,l
    jp log_a

; A = stub index: log it and record the stack the callee sees, from the
; entry's argument area down to the callee return address.
stub_enter:
    call log_a
    push hl
    push de
    ld hl,(pre_sp)
    ld de,(sp_probe)
    or a
    sbc hl,de
    ld a,l
    ld hl,(depth_ptr)
    ld (hl),a
    inc hl
    ld (depth_ptr),hl
    pop de
    pop hl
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

; B bytes from HL; HL ends past them.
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

; HL = move buffer: log 1 when its {MOVE_SIZE} bytes lie above the stub
; return address and below the entry return address; keeps HL.
log_frame:
    push hl
    push de
    ex de,hl
    ld hl,(sp_probe)
    or a
    sbc hl,de
    ld a,0
    jr nc,log_frame_done
    ld hl,{MOVE_SIZE}
    add hl,de
    ex de,hl
    ld hl,(pre_sp)
    dec hl
    dec hl
    or a
    sbc hl,de
    ld a,0
    jr c,log_frame_done
    inc a
log_frame_done:
    pop de
    pop hl
    jp log_a

log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    pop bc
    pop hl
    ret

; XOR the scripted value into the scripted variable after this call.
mutate:
    push hl
    push de
    ld hl,(mut_ptr)
    ld a,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (mut_ptr),hl
    cp {VARS_SIZE}
    jr nc,mutate_done
    ld l,a
    ld h,0
    ld a,d
    ld de,vars
    add hl,de
    xor (hl)
    ld (hl),a
mutate_done:
    pop de
    pop hl
    ret

queue_pop:
    push hl
    ld hl,(queue_ptr)
    ld a,(hl)
    inc hl
    ld (queue_ptr),hl
    pop hl
    ret

stub_queue:
    call queue_pop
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

ref_entries:
    DEFW _ref_input_submit, _ref_end_game_over
asm_entries:
    DEFW {asm_entries[0]}, {asm_entries[1]}
msg_table:
    DEFW {", ".join(MESSAGES)}

_command_resign:
    DEFM "/resign"
    DEFB 0
_command_draw:
    DEFM "/draw"
    DEFB 0
_command_takeback:
    DEFM "/takeback"
    DEFB 0
_command_comment:
    DEFM "/comment"
    DEFB 0
_NETCHESS_PROTO_CHAT_PREFIX:
    DEFM "CHAT "
    DEFB 0
payload_buf:
    DEFS {PAYLOAD_SIZE}
; Fixed text around the messages: the +/-0x100 pointers read it, not logs.
    DEFS 0x100, 0x2e
_msg_draw_agreed:
    DEFM "Draw agreed"
    DEFB 0
_msg_resignation_lost:
    DEFM "You resigned"
    DEFB 0
_msg_opponent_resign:
    DEFM "Opponent resigned"
    DEFB 0
_msg_checkmate_won:
    DEFM "Checkmate: you win"
    DEFB 0
_msg_checkmate_lost:
    DEFM "Checkmate: you lose"
    DEFB 0
_msg_stalemate:
    DEFM "Stalemate"
    DEFB 0
    DEFS 0x100, 0x2e
    DEFB 0

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
depth_ptr: DEFW 0
queue_ptr: DEFW 0
mut_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
pre_sp: DEFW 0
sp_probe: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
run_low: DEFW 0
ref_low: DEFW 0
result: DEFB 0
arg_kind: DEFB 0
arg_msg: DEFB 0
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{VARIABLE_DEFS}li_seed: DEFS {LI_SIZE}
move_seed: DEFS {MOVE_SIZE}
queue: DEFS {QUEUE_SIZE}
mut: DEFS {2 * MUT_PAIRS}
depth_ref: DEFS {DEPTH_SIZE}
depth_asm: DEFS {DEPTH_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


# --- Cases -------------------------------------------------------------------

TEXTS = (
    b"",
    b" ",
    b"   ",
    b"e2e4",
    b"/comment",
    b"/comment ",
    b"/comment good move",
    b"/comment  x",
    b"/commentx",
    b"/comment\tx",
    b"/comm",
    b"/c",
    b"/COMMENT x",
    b"/resign",
    b"/draw",
    b"/takeback",
    b"hello there",
)
EDITORS = (0, 0, 0, 0, 3, 3, 1, 2, 0x83)
RESULT_VALUES = (0, 0, 1, 1, 1, 2, 0x80, 0xFF)
CONTROLS = (0, 0, 0, 1, 2, 6, 0x80, 0x81, 0x82, 0x86, 0xFF)
MUT_TARGETS = (
    ACTIVE,
    ACTIVE,
    ACTIVE,
    OVER,
    CONTROL,
    TURN,
    PENDING_PLY,
    PENDING_PLY + 1,
    TAKEBACK_PLY,
    TAKEBACK_PLY + 1,
    GAME_PLY,
    GAME_PLY + 1,
    SNAP_PLY,
    SNAP_LOCAL,
    COLOR,
    CONFIRM,
    EDITOR,
    CHECK,
    RESTORE_MASK,
    STATS + 19,
)
MUT_VALUES = (0x01, 0x80, 0xFF, 0x02)


def ply(rng: random.Random) -> int:
    return rng.choice((0, 0, 0, 1, 0x100, 0x8000, rng.randrange(1, 0x10000)))


def image(rng: random.Random, kind: int, message: int = 0, **fixed) -> bytes:
    data = bytearray(rng.randrange(256) for _ in range(IMAGE_SIZE))

    def put(at: int, value: int, size: int = 1) -> None:
        data[at : at + size] = value.to_bytes(size, "little")

    put(EDITOR, rng.choice(EDITORS))
    put(OVER, rng.choice((0, 0, 0, 1, 0x80)))
    put(CONTROL, rng.choice(CONTROLS))
    put(ACTIVE, rng.choice((0, 1, 1, 1, 0x80)))
    put(TURN, rng.choice((0, 1, 1, 0x80)))
    put(PENDING_PLY, rng.choice((0, 0, 0, 1, 0x100)), 2)
    put(TAKEBACK_PLY, rng.choice((0, 0, 0, 1, 0x100, 0x8000)), 2)
    game = ply(rng)
    put(GAME_PLY, game, 2)
    put(SNAP_LOCAL, rng.choice((0, 1, 1, 0x80)))
    put(
        SNAP_PLY,
        rng.choice((game, game, game, game ^ 1, game ^ 0x100, ply(rng))),
        2,
    )
    put(COLOR, rng.choice((0, 0, 1, 0x80)))
    text = (
        rng.choice(TEXTS)
        if rng.random() < 0.9
        else bytes(rng.randrange(1, 256) for _ in range(rng.randrange(1, 12)))
    )
    seed = bytearray(rng.randrange(256) for _ in range(LI_SIZE))
    seed[: len(text) + 1] = text + b"\0"
    data[LI_SEED : LI_SEED + LI_SIZE] = seed
    queue = [rng.choice(RESULT_VALUES) for _ in range(QUEUE_SIZE)]
    data[QUEUE : QUEUE + QUEUE_SIZE] = bytes(queue)
    mut = bytearray([0xFF] * (2 * MUT_PAIRS))
    if rng.random() < 0.5:
        for pair in range(MUT_PAIRS):
            if rng.random() < 0.3:
                mut[2 * pair] = rng.choice(MUT_TARGETS + (rng.randrange(VARS_SIZE),))
                mut[2 * pair + 1] = rng.choice(MUT_VALUES + (rng.randrange(1, 256),))
    data[MUT : MUT + 2 * MUT_PAIRS] = mut
    for key, value in fixed.items():
        if key == "queue":
            data[QUEUE : QUEUE + len(value)] = bytes(value)
        elif key == "text":
            data[LI_SEED : LI_SEED + len(value) + 1] = value + b"\0"
        elif key == "flip":
            data[MUT : MUT + 2 * MUT_PAIRS] = bytes([0xFF] * (2 * MUT_PAIRS))
            call, target, xor = value
            data[MUT + 2 * call : MUT + 2 * call + 2] = bytes((target, xor))
        else:
            at, size = {
                "editor": (EDITOR, 1),
                "over": (OVER, 1),
                "control": (CONTROL, 1),
                "active": (ACTIVE, 1),
                "turn": (TURN, 1),
                "pending": (PENDING_PLY, 2),
                "takeback": (TAKEBACK_PLY, 2),
                "game_ply": (GAME_PLY, 2),
                "snap_local": (SNAP_LOCAL, 1),
                "snap_ply": (SNAP_PLY, 2),
                "color": (COLOR, 1),
            }[key]
            put(at, value, size)
    return bytes(data) + bytes((kind, message))


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    """Every arm on purpose; the random cases then vary the rest."""
    out = []
    ok = dict(over=0, control=0, takeback=0, active=1, turn=1, pending=0)
    # NOTE prompt: blank and not.
    for text_result in (0, 1, 2, 0x80):
        out.append(("note prompt", image(rng, 0, editor=3, queue=[text_result])))
    # Blank line, comment forms, parse.
    for text in TEXTS:
        for has, parse in ((0, 0), (1, 0), (1, 1), (0x80, 0x80)):
            out.append(
                (
                    f"line {text!r}",
                    image(rng, 0, editor=0, text=text, queue=[has, parse, 0, 0, 0]),
                )
            )
    # Move gates, each alone, then the send results.
    gates = (
        dict(over=1),
        dict(over=0x80),
        dict(control=1),
        dict(control=0x81, takeback=0),
        dict(control=0x81, takeback=1),
        dict(control=0x80, takeback=0x100),
        dict(takeback=0x8000),
        dict(active=0),
        dict(active=0x80),
        dict(turn=0),
        dict(turn=0x80),
        dict(pending=1),
        dict(pending=0x100),
    )
    for gate in gates:
        fields = dict(ok)
        fields.update(gate)
        for start in (0, 1, 0x80):
            out.append(
                (
                    f"move gate {gate} start {start}",
                    image(
                        rng,
                        0,
                        editor=0,
                        text=b"e2e4",
                        queue=[1, 1, start, 1, 1],
                        **fields,
                    ),
                )
            )
    for start in (0, 1, 0x80):
        for after in (0, 1):
            fields = dict(ok)
            fields["active"] = 0
            out.append(
                (
                    f"move start {start} then active {after}",
                    image(
                        rng,
                        0,
                        editor=0,
                        text=b"e2e4",
                        queue=[1, 1, start, 0, 0],
                        flip=(2, ACTIVE, after),
                        **fields,
                    ),
                )
            )
    for sent in (0, 1, 2, 0x80, 0xFF):
        out.append(
            (
                f"move sent {sent}",
                image(rng, 0, editor=0, text=b"e2e4", queue=[1, 1, sent, 0], **ok),
            )
        )
    # Commands: which streq matches, readiness, pending, takeback snapshot.
    for which in range(4):
        for ready in (0, 1, 0x80):
            for pending in (0, 1, 0x100):
                for k, (snap_local, snap_delta) in enumerate(
                    (
                        (0, 0),
                        (1, 0),
                        (1, 1),
                        (1, 0x100),
                        (0x80, 0),
                    )
                ):
                    streq = [0, 0, 0]
                    if which < 3:
                        streq[which] = rng.choice((1, 0x80, 0xFF))
                    queue = [1, 0, *streq[: which + 1], ready, 0, 0]
                    if which == 3:
                        queue = [1, 0, 0, 0, 0, (0, 1, 2, 0x80, 0)[k]]
                    game = ply(rng)
                    out.append(
                        (
                            f"command {which} r{ready} p{pending} s{snap_local}/{snap_delta}",
                            image(
                                rng,
                                0,
                                editor=0,
                                text=b"/x",
                                queue=queue,
                                pending=pending,
                                snap_local=snap_local,
                                game_ply=game,
                                snap_ply=game ^ snap_delta,
                            ),
                        )
                    )
    # Chat, send_local_chat folded in: the blank re-check, where the prefix
    # ends against the bound (47), the send result, both colours.
    chat_texts = (b"hello there", b"e", b"x" * 42)
    for color in (0, 1):
        out.append(
            (
                f"chat blank k{color}",
                image(
                    rng,
                    0,
                    editor=0,
                    text=b"hi",
                    queue=[1, 0, 0, 0, 0, 0],
                    pending=0,
                    color=color,
                ),
            )
        )
        for has in (1, 0x80):
            for off in (5, 0, 4, 45, 46, 47, 48, 63):
                for sent in (0, 1, 0x80):
                    text = chat_texts[(off + sent) % 3]
                    out.append(
                        (
                            f"chat {text[:5]!r} h{has} o{off} s{sent} k{color}",
                            image(
                                rng,
                                0,
                                editor=0,
                                text=text,
                                queue=[1, 0, 0, 0, 0, has, off, sent],
                                pending=0,
                                color=color,
                            ),
                        )
                    )
    # end_game_over: every message, draw controls, both colours.
    for message in range(len(MESSAGES)):
        for control in CONTROLS:
            for color in (0, 1, 0x80):
                out.append(
                    (
                        f"end {MESSAGES[message]} c{control:02x} k{color}",
                        image(rng, 1, message, control=control, color=color),
                    )
                )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(2600):
        result.append((f"submit-{n}", image(rng, 0)))
    for n in range(700):
        result.append((f"end-{n}", image(rng, 1, rng.randrange(len(MESSAGES)))))
    # Directed cases first: the mutant probe runs the head of this list.
    return result


# --- Builds and runs ---------------------------------------------------------


def strip_comments(text: str) -> str:
    return re.sub(r";[^\n]*", "", text)


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    flags = defines + APP_DEFINES + (f"-DAPP_SUBMIT_ASM={native}",)
    if native:
        body = compile_functions(SOURCE, NATIVE, flags, tmp)
        assert "isub_ret" in body and "ego_tail" in body, "no ASM path"
        full = (tmp / "app.asm").read_text(encoding="utf-8")
        missing = [
            name for name in STATIC_CALLEES if not re.search(rf"^_{name}:", full, re.M)
        ]
        assert not missing, (
            "static callees not emitted under APP_SUBMIT_ASM=1",
            missing,
        )
        folded = [name for name in FOLDED if re.search(rf"^_{name}:", full, re.M)]
        assert not folded, ("folded C still emitted under APP_SUBMIT_ASM=1", folded)
        return strip_comments(body)
    body = compile_functions(SOURCE, ENTRIES + FOLDED, flags, tmp)
    assert "isub_" not in body and "ego_" not in body
    assert "_app_submit_" not in body
    return RENAME.sub(r"_ref_\1", strip_comments(body))


def run_cases(
    label: str, vector: Vector, inputs, cover: bool = False, strict: bool = True
):
    """Run every case; on a mismatch raise (strict) or return None."""
    covers = []
    for start in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[start : start + BATCH_SIZE]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(record for _, record in batch))

        if strict:
            ram = vector.run(seed, counter=400_000_000)
        else:
            try:
                ram = vector.run(seed, counter=400_000_000)
            except AssertionError:
                return None  # runaway or failed harness check: the mutant differs
        index = ram.byte("case_index")
        if ram.byte("mismatch"):
            if not strict:
                return None
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            raise AssertionError(
                (
                    label,
                    batch[index][0],
                    {1: "log", 2: "abi", 3: "stack"}[ram.byte("mismatch")],
                    batch[index][1].hex(),
                    ram.data("log_ref", ref_len).hex(),
                    ram.data("log_asm", asm_len).hex(),
                )
            )
        assert index == len(batch), (label, start, index)
        if cover:
            covers.append(ram.data("cover", COVER_SIZE))
    return covers


def resolve_if(text: str) -> str:
    """Keep the live arm of each IF 0/1 ... ELSE ... ENDIF (instrument has no
    ELSE, so it would mark the dead arm)."""
    out, stack = [], [(True, True)]
    for line in text.split("\n"):
        word = line.strip().split()[0].upper() if line.strip() else ""
        if word == "IF":
            cond = line.split(None, 1)[1].strip() not in ("0", "0x00")
            stack.append((stack[-1][0] and stack[-1][1], cond))
        elif word == "ELSE":
            stack[-1] = (stack[-1][0], not stack[-1][1])
        elif word == "ENDIF":
            stack.pop()
        elif stack[-1][0] and stack[-1][1]:
            out.append(line)
    assert len(stack) == 1, "unbalanced IF"
    return "\n".join(out)


def marker_names(text: str, markers: list[int]) -> dict[int, str]:
    """Name each marker after the label it follows or the branch it ends."""
    names, label, lines = {}, "entry", text.split("\n")
    for at, line in enumerate(lines):
        match = re.match(r"^(\w+):", line.strip())
        if match:
            label = match.group(1)
        found = re.search(r"cover\+(\d+)", line)
        if found and int(found.group(1)) // 2 in markers:
            names[int(found.group(1)) // 2] = f"{label}: {lines[at - 1].strip()}"
    return names


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    # input_submit
    ("NOTE editor value", r"(ld\s+a,\(_spectrum_editor_active\)\s+cp\s+)3", r"\g<1>2"),
    (
        "NOTE text checked at the prompt",
        r"(jr\s+nz,isub_line\s+ld\s+hl,\s*0x5eb2\s*\+)9",
        r"\g<1>0",
    ),
    (
        "NOTE asks for a blank note",
        r"(\+\s*9\s+call\s+_input_has_text\s+inc\s+l\s+dec\s+l\s+jr\s+)z(,isub_cursor_ok)",
        r"\1nz\2",
    ),
    ("NOTE prompt kind", r"ld\s+a,12", "ld a,11"),
    ("NOTE prompt message", r"ld\s+hl,0x0140", "ld hl,0x0139"),
    ("NOTE prompt without the cursor", r"call\s+_cursor_show\s+(ld\s+a,12)", r"\1"),
    (
        "NOTE prompt skips the shared tail",
        r"(ld\s+hl,0x0140\s+jp\s+)isub_confirm",
        r"\1isub_ok",
    ),
    (
        "blank line goes on",
        r"(dec\s+l\s+IF\s+1\s+jr\s+)z(,isub_cursor_ok)",
        r"\1nz\2",
    ),
    ("comment prefix not compared", r"(cp\s+\(hl\)\s+)jr\s+nz,isub_parse", r"\1nop"),
    ("comment word start", r"ld\s+de,_command_comment", "ld de,_command_comment+1"),
    (
        "comment end ignored",
        r"or\s+\(hl\)\s+jr\s+z,isub_note",
        "or (hl)\n jr nz,isub_note",
    ),
    ("comment separator", r"cp\s+0x20", "cp 0x21"),
    (
        "longer word asks as a note",
        r"(cp\s+0x20\s+jr\s+z,isub_note\s+jr\s+)isub_parse",
        r"\1isub_note",
    ),
    (
        "move parse inverted",
        r"(pop\s+af\s+pop\s+af\s+inc\s+l\s+dec\s+l\s+jr\s+)z(,isub_resign)",
        r"\1nz\2",
    ),
    (
        "parse text",
        r"(ld\s+hl,\s*0x5eb2)(\s+push\s+hl\s+call\s+_spectrum_input_parse_move)",
        r"\1+1\2",
    ),
    ("game over notice", r"ld\s+hl,0x0107", "ld hl,0x0108"),
    (
        "game over ignored",
        r"(call\s+_session_fact_game_over\s+ld\s+hl,0x0107\s+jr\s+)nz",
        r"\1z",
    ),
    ("control cancel bit", r"rlca(\s+jr\s+nc,isub_wait_cursor)", r"rrca\1"),
    (
        "control zero waits",
        r"(call\s+_session_fact_control_pending\s+jr\s+)z(,isub_takeback_busy)",
        r"\1nz\2",
    ),
    (
        "takeback ply high byte",
        r"(call\s+_app_submit_takeback_ply\s+)ld\s+a,h\s+or\s+l",
        r"\1ld a,l\n or l",
    ),
    (
        "inactive game skips the start",
        r"(call\s+_app_submit_game_active\s+inc\s+l\s+dec\s+l\s+jr\s+)nz(,isub_turn)",
        r"\1z\2",
    ),
    (
        "start key",
        r"xor\s+a(\s+push\s+af\s+inc\s+sp\s+call\s+_game_start_local)",
        r"ld a,1\1",
    ),
    (
        "failed start shows the cursor",
        r"(call\s+_game_start_local\s+inc\s+sp\s+inc\s+l\s+dec\s+l\s+jr\s+z,)isub_ok",
        r"\1isub_cursor_ok",
    ),
    (
        "started game not read again",
        r"(jr\s+z,isub_ok\s+)call\s+_app_submit_game_active\s+inc\s+l\s+dec\s+l\s+"
        r"jr\s+z,isub_cursor_ok",
        r"\1",
    ),
    ("opponent turn notice", r"ld\s+hl,0x0106", "ld hl,0x0107"),
    ("local turn inverted", r"(ld\s+hl,0x0106\s+jr\s+)z", r"\1nz"),
    (
        "move ignores the pending ply",
        r"call\s+_session_fact_pending_ply\s+jr\s+nz,isub_wait_cursor(\s+ld\s+hl,\s*0x5eb2)",
        r"\1",
    ),
    (
        "move history text",
        r"(jr\s+nz,isub_wait_cursor\s+ld\s+hl,\s*0x5eb2)",
        r"\1+1",
    ),
    (
        "move buffer pointer",
        r"ld\s+hl,0(\s+add\s+hl,sp\s+push\s+hl\s+call\s+_send_local_move)",
        r"ld hl,1\1",
    ),
    ("rejected move", r"dec\s+l(\s+call\s+z,_cursor_show)", r"inc l\1"),
    (
        "sent move keeps the editor",
        r"call\s+nz,_edit_stop_clear",
        "call z,_edit_stop_clear",
    ),
    ("move result", r"sub\s+1(\s+sbc\s+a,a)", r"sub 2\1"),
    ("resign confirm", r"ld\s+a,5", "ld a,4"),
    ("resign notice", r"ld\s+hl,0x0112", "ld hl,0x0111"),
    (
        "resign not ready shows the cursor",
        r"(jr\s+z,isub_draw\s+call\s+_local_action_ready\s+inc\s+l\s+dec\s+l\s+jr\s+z,)isub_ok_jp",
        r"\1isub_cursor_jp",
    ),
    ("resign command", r"ld\s+hl,_command_resign", "ld hl,_command_draw"),
    (
        "draw ignores the pending ply",
        r"(jr\s+z,isub_takeback\s+)call\s+_session_fact_pending_ply\s+jr\s+nz,isub_wait_ok\s+",
        r"\1",
    ),
    (
        "draw wait shows the cursor",
        r"(isub_wait_ok:\s+call\s+_notify_wait_opponent_ack\s+jr\s+)isub_ok_jp",
        r"\1isub_cursor_jp",
    ),
    ("draw confirm", r"ld\s+a,6", "ld a,5"),
    ("draw notice", r"ld\s+hl,0x0110", "ld hl,0x0111"),
    (
        "draw not ready shows the cursor",
        r"(jr\s+nz,isub_wait_ok\s+call\s+_local_action_ready\s+inc\s+l\s+dec\s+l\s+jr\s+z,)isub_ok_jp",
        r"\1isub_cursor_jp",
    ),
    (
        "takeback not ready keeps the editor",
        r"(jr\s+z,isub_chat\s+call\s+_local_action_ready\s+inc\s+l\s+dec\s+l\s+jr\s+z,)"
        r"isub_cursor_jp",
        r"\1isub_ok_jp",
    ),
    (
        "takeback wait keeps the editor",
        r"(jr\s+z,isub_cursor_jp\s+call\s+_session_fact_pending_ply\s+jr\s+nz,)isub_wait_cursor",
        r"\1isub_wait_ok",
    ),
    (
        "takeback snapshot side ignored",
        r"ld\s+a,\(_takeback_snapshot_local\)\s+or\s+a\s+jr\s+z,isub_no_takeback\s+",
        "",
    ),
    ("takeback ply inverted", r"(sbc\s+hl,de\s+jr\s+)nz(,isub_no_takeback)", r"\1z\2"),
    ("takeback ply borrow", r"(ld\s+hl,\(_takeback_snapshot_ply\)\s+)or\s+a", r"\1scf"),
    ("takeback confirm", r"ld\s+a,7", "ld a,6"),
    ("takeback notice", r"ld\s+hl,0x0115", "ld hl,0x0114"),
    ("no takeback notice", r"ld\s+hl,0x011a", "ld hl,0x011b"),
    (
        "confirm keeps the editor",
        r"(ld\s+\(_confirm_action\),a\s+)push\s+hl\s+call\s+_edit_stop_clear\s+pop\s+hl",
        r"\1",
    ),
    (
        "chat ignores the pending ply",
        r"(isub_chat:\s+call\s+_session_fact_pending_ply\s+jr\s+)nz",
        r"\1z",
    ),
    (
        "chat failure returns 1",
        r"(call\s+_netchesszx_session_send_text\s+pop\s+bc\s+inc\s+l\s+dec\s+l\s+jr\s+z,)"
        r"isub_ret_jp",
        r"\1isub_ok_jp",
    ),
    ("chat sent result", r"ld\s+l,2", "ld l,1"),
    (
        "chat history skipped",
        r"(isub_chat_sent:\s+)ld\s+hl,\s*0x5eb2\s+call\s+_netchesszx_input_edit_history_add_overlay",
        r"\1",
    ),
    # send_local_chat, folded
    (
        "chat scratch skipped",
        r"call\s+_spectrum_net_payload_scratch",
        "ld hl,payload_buf",
    ),
    (
        "chat blank not checked again",
        r"(push\s+hl\s+ld\s+hl,\s*0x5eb2\s+)call\s+_input_has_text(\s+pop\s+bc)",
        r"\1ld l,1\2",
    ),
    ("chat blank fails", r"jr\s+z,isub_chat_sent", "jr z,isub_ret_jp"),
    (
        "chat prefix",
        r"ld\s+hl,_NETCHESS_PROTO_CHAT_PREFIX",
        "ld hl,_NETCHESS_PROTO_CHAT_PREFIX+1",
    ),
    (
        "chat append arguments swapped",
        r"(ld\s+hl,_NETCHESS_PROTO_CHAT_PREFIX\s+)push\s+hl\s+push\s+bc",
        r"\1push bc\n push hl",
    ),
    ("chat bound", r"ld\s+bc,47", "ld bc,48"),
    ("chat bound inclusive", r"(sbc\s+a,h\s+jr\s+)nc(,isub_chat_end)", r"\1c\2"),
    ("chat bound high byte", r"(sub\s+l\s+ld\s+a,d\s+)sbc\s+a,h", r"\1or a"),
    (
        "chat copy past the text end",
        r"(ld\s+a,\(bc\)\s+)or\s+a\s+jr\s+z,isub_chat_end",
        r"\1",
    ),
    ("chat text start", r"ld\s+bc,\s*0x5eb2", "ld bc,0x5eb3"),
    ("chat end not written", r"(isub_chat_end:\s+xor\s+a\s+)ld\s+\(de\),a", r"\1"),
    (
        "chat sends the wrong pointer",
        r"(pop\s+hl\s+push\s+hl\s+)(call\s+_netchesszx_session_send_text)",
        r"\1inc hl\n \2",
    ),
    ("chat shown text", r"ld\s+hl,5", "ld hl,4"),
    ("chat side inverted", r"(ld\s+a,0x57\s+jr\s+)z", r"\1nz"),
    ("chat side W", r"ld\s+a,0x57", "ld a,0xd7"),
    ("chat side B", r"ld\s+a,0x42", "ld a,0xc2"),
    ("cursor trampoline", r"(isub_cursor_jp:\s+jp\s+)isub_cursor_ok", r"\1isub_ok"),
    ("ok trampoline", r"(isub_ok_jp:\s+jp\s+)isub_ok", r"\1isub_cursor_ok"),
    ("ret trampoline", r"(isub_ret_jp:\s+jp\s+)isub_ret", r"\1isub_ok"),
    ("streq text", r"(isub_streq:\s+push\s+hl\s+ld\s+hl,\s*0x5eb2)", r"\1+1"),
    (
        "streq result inverted",
        r"(call\s+_spectrum_streq\s+inc\s+l\s+dec\s+l\s+)ret",
        r"\1xor 1\n ret",
    ),
    ("handled result", r"(isub_ok:\s+ld\s+l,)1", r"\g<1>2"),
    (
        "cursor exit",
        r"isub_cursor_ok:\s+call\s+_input_stop_and_show_cursor",
        "isub_cursor_ok:",
    ),
    # end_game_over
    ("resign event", r"ld\s+bc,0x0024", "ld bc,0x0124"),
    ("resign suffix", r"(ld\s+bc,0x00)24", r"\g<1>25"),
    (
        "opponent resign message",
        r"ld\s+de,_msg_opponent_resign",
        "ld de,_msg_stalemate",
    ),
    ("resignation event", r"(jr\s+z,ego_mark\s+)inc\s+b", r"\1nop"),
    ("message compare borrow", r"(ld\s+de,_msg_resignation_lost\s+)or\s+a", r"\1scf"),
    ("draw message", r"jr\s+z,ego_draw", "jr nz,ego_draw"),
    ("draw suffix", r"ld\s+c,0x3d", "ld c,0x3e"),
    ("draw wait value", r"cp\s+6", "cp 7"),
    ("draw cancel mask", r"and\s+0x7f", "and 0xff"),
    ("draw sent value", r"cp\s+2(\s+jr\s+z,ego_mark)", r"cp 3\1"),
    ("draw by the peer", r"(jr\s+z,ego_mark\s+)dec\s+b", r"\1nop"),
    ("other results unmarked", r"call\s+_app_submit_end_other", "nop"),
    (
        "mark suffix register",
        r"ld\s+l,c(\s+call\s+_spectrum_gui_mark_last_move)",
        r"ld l,b\1",
    ),
    (
        "local colour inverted",
        r"(call\s+_session_fact_local_color\s+ld\s+a,b\s+jr\s+)nz",
        r"\1z",
    ),
    ("white side flip", r"xor\s+1", "xor 0"),
    ("White event char", r"ld\s+a,0xd7", "ld a,0x57"),
    ("Black event char", r"ld\s+a,0xc2", "ld a,0xc3"),
    ("chat text", r"push\s+de(\s+push\s+af)", r"push bc\1"),
    ("result slot", r"_spectrum_game_stats\+19", "_spectrum_game_stats+18"),
    (
        "notice text",
        r"(ld\s+\(_spectrum_game_stats\+19\),hl\s+)call\s+_notify_error",
        r"\1inc hl\n call _notify_error",
    ),
    ("checkpoint skipped", r"call\s+_recovery_checkpoint", "nop"),
    ("statistics not refreshed", r"call\s+_game_stats_refresh", "nop"),
    ("end cue", r"(ld\s+l,)3(\s+jp\s+_spectrum_audio_cue)", r"\g<1>4\2"),
)


def vector_text(cover: bool, native: str, reference: str, entries=None) -> str:
    entries = entries or ("_input_submit", "_end_game_over")
    return (
        harness(cover, entries)
        + stubs()
        + "native_start:\n"
        + native
        + "native_end:\n"
        + reference
        + "reference_end:\n"
        + helpers()
    )


def run_mutant(job) -> tuple[str, str, bool]:
    label, defines, native, reference, probe, tmp, index = job
    description, pattern, replacement = MUTANTS[index]
    mutated, count = re.subn(pattern, replacement, native)
    assert count == 1, ("mutant pattern must match once", label, description, count)
    work = tmp / f"mutant{index}"
    work.mkdir()
    # Built outside the check: a mutant that does not assemble aborts.
    names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
    vector = Vector(work, "mutant", vector_text(False, mutated, reference), names)
    return label, description, run_cases(label, vector, probe, strict=False) is None


def run_target(
    label: str, defines: tuple[str, ...], native: str, reference: str, inputs, tmp: Path
) -> list[str]:
    names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
    # Harness self-check: the C against itself.
    self_vector = Vector(
        tmp,
        "submit_self",
        vector_text(
            False, native, reference, ("_ref_input_submit", "_ref_end_game_over")
        ),
        names,
    )
    run_cases(label + " C/C", self_vector, inputs[: 3 * BATCH_SIZE])

    vector = Vector(tmp, "submit", vector_text(False, native, reference), names)
    assert vector.address("script") + CASE_SIZE * BATCH_SIZE < STACK_LOW, "overlap"
    run_cases(label, vector, inputs)
    address = vector.address
    asm_submit = address("_end_game_over") - address("_input_submit")
    asm_end = address(f"_{VIEWS[0]}") - address("_end_game_over")
    asm_views = address(f"_{END_HELPERS[0]}") - address(f"_{VIEWS[0]}")
    asm_end_c = address(f"_{FACTS}") - address(f"_{END_HELPERS[0]}")
    c_submit = address("_ref_end_game_over") - address("_ref_input_submit")
    c_end = address(f"_{FOLDED[0]}") - address("_ref_end_game_over")
    c_chat = address("reference_end") - address(f"_{FOLDED[0]}")

    # The shared session facts have their own vectors: only the port is marked.
    split = native.index(f"_{FACTS}:")
    native_cover, native_live, free = instrument(resolve_if(native[:split]), 0)
    reference_cover, reference_live, _ = instrument(reference, free)
    cover_vector = Vector(
        tmp,
        "submit_cover",
        vector_text(True, native_cover + native[split:], reference_cover),
        names,
    )
    hit = bytearray(COVER_SIZE)
    for cover in run_cases(label + " cover", cover_vector, inputs, True):
        for i, value in enumerate(cover):
            hit[i] |= value
    named = marker_names(native_cover, native_live)
    missed_native = [named[i] for i in native_live if not seen(hit, i)]
    # send_local_chat gets local_input and copies at most 47 bytes of it, so
    # its text pointer never carries into the high byte: that marker is dead.
    assert (LI_ADDR & 0xFF) + 47 < 0x100
    lines = reference_cover.split("\n")
    carry = {
        int(found.group(1)) // 2
        for at, line in enumerate(lines)
        if (found := re.search(r"cover\+(\d+)", line))
        and re.match(r"\s*jp\s+NZ,l_send_local_chat_\d+", lines[at - 1])
        and re.match(r"\s*inc\s+\(ix-2\)", lines[at - 2])
    }
    assert len(carry) == 1, (label, "text pointer carry marker", carry)
    missed_reference = [
        i for i in reference_live if not seen(hit, i) and i not in carry
    ]
    assert not missed_native, (label, "ASM branches missed", missed_native)
    assert not missed_reference, (
        label,
        "C markers missed",
        marker_lines(reference_cover, missed_reference),
    )
    return [
        f"{label}: ASM = C on {len(inputs)} cases (C/C self-check passed), stack "
        f"no deeper per call and overall, {len(named)} named ASM branches and "
        f"{len(reference_live) - len(carry)} C markers reached (+1 dead carry)",
        f"{label}: input_submit ASM {asm_submit} + views {asm_views} = "
        f"{asm_submit + asm_views} B, C {c_submit} + send_local_chat {c_chat} = "
        f"{c_submit + c_chat} B; end_game_over ASM {asm_end} + C helpers "
        f"{asm_end_c} = {asm_end + asm_end_c} B, C {c_end} B; total ASM "
        f"{asm_submit + asm_views + asm_end + asm_end_c} B, C "
        f"{c_submit + c_chat + c_end} B",
    ]


def main() -> int:
    targets = [(label, defines) for label, _next, defines in TARGETS]
    inputs = cases(random.Random(0x5B17))
    probe = inputs[: 12 * BATCH_SIZE]  # every directed case and some random
    # app.c takes minutes per compile: build every target and variant at once.
    with tempfile.TemporaryDirectory(prefix="c2asm_submit_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=2 * len(targets)) as pool:
            jobs = {
                (label, native): pool.submit(
                    compile_variant, defines, native, root / f"{index}-{native}"
                )
                for index, (label, defines) in enumerate(targets)
                for native in (1, 0)
            }
            bodies = {key: job.result() for key, job in jobs.items()}
        reports = {}
        for index, (label, defines) in enumerate(targets):
            work = root / f"run{index}"
            work.mkdir()
            reports[label] = run_target(
                label, defines, bodies[label, 1], bodies[label, 0], inputs, work
            )
        mutant_jobs = []
        for t, (label, defines) in enumerate(targets):
            (root / f"m{t}").mkdir()
            mutant_jobs += [
                (
                    label,
                    defines,
                    bodies[label, 1],
                    bodies[label, 0],
                    probe,
                    root / f"m{t}",
                    i,
                )
                for i in range(len(MUTANTS))
            ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(run_mutant, mutant_jobs))
    survivors = [(label, what) for label, what, caught in outcomes if not caught]
    assert not survivors, ("mutants survived", survivors)
    for label, _ in targets:
        caught = sum(1 for who, _, ok in outcomes if who == label and ok)
        print(f"[OK] {reports[label][0]}, {caught} mutants caught")
        print(f"     {reports[label][1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
