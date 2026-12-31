#!/usr/bin/env python3
"""Compare the resident control dispatcher's C and ASM opcodes.

session_control_handle_event() is compiled twice from app.c with the
production resident flags: once as the hand-written ASM and once as its C
reference (SESSION_CONTROL_ASM=0). Both run under one harness. Every callee
is a stub that logs, in call order, its arguments (strings by content, so a
pointer into either version's stack frame compares by what it points at), a
snapshot of every variable the dispatcher reads or writes, and then returns
scripted results with the other registers and flags scrambled. After each
call a scripted variable may flip, so a read moved across a call shows up
as a different log. A case passes when both logs, the result, the final
variables and payload, SP, IX and IY match.

A second pass runs every case again on copies of both bodies with a marker
after each label and each conditional branch (jr turned into jp so the
markers fit); every marker of both versions must be reached on every target.
"""

from __future__ import annotations

import os
import random
import tempfile
from pathlib import Path

from c2asm_calls import (
    APP_DEFINES,
    COMPARE_LOGS,
    COVER_SIZE,
    LOG_BYTES,
    LOG_STR,
    PAIR_ASM_RUN,
    PAIR_START,
    PAIR_STATE,
    PAIR_VERDICT,
    QUEUE_POP,
    SCRAMBLE,
    SOURCE,
    STACK_WORD,
    STUB_QUEUE,
    check_abi,
    check_covered,
    compile_variants,
    cover_hits,
    helpers,
    instrument,
    log_vars,
    mutate_flip,
    names_for,
    offsets,
    run_cases,
    step_case,
)
from c2asm_calls import marker_lines, seen  # noqa: F401  (for proto_parse)
from c2asm_vectors import TARGETS, Vector, compile_functions

ENTRY = "session_control_handle_event"
REFERENCE = "session_control_reference"

# Variables, in harness order: (label, size). Classic alone writes
# disconnect_message (SESSION_APP_BOARD_LOST); the harness keeps it everywhere.
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_confirm_action", 1),
    ("_takeback_snapshot_local", 1),
    ("_takeback_snapshot_ply", 2),
    ("_netchesszx_session_role", 1),
    ("_netchesszx_transport", 1),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_disconnect_message", 2),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
OFFSET = offsets(VARIABLES)
STATE = OFFSET["_netchesszx_session_state"]
PAYLOAD_SIZE = 24
QUEUE_SIZE = 24
MUT_SIZE = 24
MUTABLE = VARS_SIZE + PAYLOAD_SIZE
IMAGE_SIZE = MUTABLE + QUEUE_SIZE + MUT_SIZE
CASE_SIZE = IMAGE_SIZE + 1
BATCH_SIZE = 96
LOG_SIZE = 2048

# Stubs: (label, arguments, result, side effect). Arguments: "" none, "L",
# "HL", "STR" (string at HL), "SW" (stack word), "SSTR" (string at a stack
# word), or a custom body. Result: "q" scripted L, "v" scrambled, "ply" a
# scripted 16-bit HL, "custom" in the argument body.
STUBS = (
    ("_restore_handle_event", "RESTORE", "q", ""),
    ("_game_start_state", "", "v", ""),
    ("_spectrum_gui_notify_msg", "HL", "v", ""),
    ("_reset_auto_start", "", "v", ""),
    ("_accepted_draw_end", "", "v", ""),
    ("_netchess_after_prefix", "PREFIX", "custom", ""),
    ("_netchess_proto_parse_ply_tail", "PLYTAIL", "custom", ""),
    ("_parse_u16", "SSTR", "ply", ""),
    ("_apply_takeback_snapshot", "", "q", ""),
    ("_notify_control_timeout", "L", "v", ""),
    ("_status_refresh_game", "", "v", ""),
    ("_apply_pending_local_move", "SSTR", "v", ""),
    ("_spectrum_streq", "STREQ", "custom", ""),
    ("_pending_local_clear", "", "v", ""),
    ("_notify_move_rejected", "", "v", ""),
    ("_cursor_show", "", "v", ""),
    ("_notify_error", "STR", "v", ""),
    ("_status_show_endpoint", "", "v", ""),
    ("_disconnect_to_setup", "", "v", ""),
    ("_session_cancel_remote_control", "L", "q", ""),
    ("_netchess_proto_takeback_ply", "HL", "ply", ""),
    ("_session_cancel_remote_takeback", "HL", "q", ""),
    ("_session_tcp_reply", "STR", "q", ""),
    ("_accepted_reset_start", "", "v", ""),
    ("_session_confirm_prompt", "HL", "v", ""),
    ("_end_game_over", "SSTR", "v", ""),
    ("_spectrum_gui_notify_persistent", "STR", "v", ""),
    ("_send_draw_reply", "L", "q", ""),
    ("_session_busy", "", "q", ""),
    ("_session_tcp_move_reply", "MOVEREPLY", "custom", ""),
    ("_netchesszx_session_mqtt_can_accept_game_start", "", "q", ""),
    ("_notify_wait_opponent", "", "v", ""),
    ("_restore_transfer_pending", "", "q", ""),
    ("_send_busy_move_reply", "BUSY", "q", ""),
    ("_netchesszx_session_direct_apply_start_side", "HL", "q", ""),
    ("_session_tcp_control_reply", "STR", "q", ""),
    ("_netchesszx_session_peer_mark_ready", "", "v", "ready"),
    ("_session_send_mach", "", "v", ""),
    ("_handle_opponent_disconnected", "", "v", ""),
)

ARGUMENTS = {
    "": "",
    "L": "    ld a,l\n    call log_a\n",
    "HL": "    call log_hl\n",
    "STR": "    call log_str\n",
    "SW": "    call stack_word\n    call log_hl\n",
    "SSTR": "    call stack_word\n    call log_str\n",
    # (event byte, payload word), caller-cleared.
    "RESTORE": """    ld hl,2
    add hl,sp
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_hl
""",
    # (string word, control byte), caller-cleared.
    "BUSY": """    call stack_word
    call log_str
    ld hl,4
    add hl,sp
    ld a,(hl)
    call log_a
""",
    # Callee-cleared (text, prefix): text pointer, prefix text; returns 0
    # or a pointer into the payload.
    "PREFIX": """    call stack_word
    call log_hl
    ld hl,4
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_str
    call log_vars
    call mutate
    call queue_pop
    ld hl,0
    or a
    jr z,prefix_done
    and 7
    ld l,a
    ld de,payload_buf
    add hl,de
prefix_done:
    pop de
    pop bc
    pop bc
    push de
    jp keep_hl
""",
    # (tail, ply, ply_cap, notation, notation_cap), caller-cleared: logs the
    # tail, both caps, the buffers' distance and whether ply sits above the
    # arguments, then fills both buffers to their caps with scripted text.
    "PLYTAIL": """    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ex de,hl
    call log_hl
    ex de,hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (plytail_ply),de
    ld a,(hl)
    inc hl
    ld (plytail_plycap),a
    call log_a
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (plytail_not),de
    ld a,(hl)
    ld (plytail_notcap),a
    call log_a
    ld hl,(plytail_not)
    ld de,(plytail_ply)
    or a
    sbc hl,de
    call log_hl
    ld hl,0
    add hl,sp
    ex de,hl
    ld hl,(plytail_ply)
    or a
    sbc hl,de
    ld de,10
    or a
    sbc hl,de
    sbc a,a
    call log_a
    call log_vars
    call mutate
    call queue_pop
    ld hl,(plytail_ply)
    ld c,0x50
    ld b,a
    ld a,(plytail_plycap)
    call fill_text
    call queue_pop
    ld hl,(plytail_not)
    ld c,0x4e
    or a
    jr nz,plytail_fill_not
    ld c,0
plytail_fill_not:
    ld b,a
    ld a,(plytail_notcap)
    call fill_text
    call queue_pop
    ld l,a
    jp keep_l
""",
    # Callee-cleared (a, b): both texts.
    "STREQ": """    call stack_word
    call log_str
    ld hl,4
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_str
    call log_vars
    call mutate
    pop hl
    pop de
    pop de
    push hl
    jp stub_queue
""",
    # Callee-cleared (ack byte, ply word).
    "MOVEREPLY": """    ld hl,2
    add hl,sp
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_hl
    call log_vars
    call mutate
    pop hl
    inc sp
    pop de
    push hl
    jp stub_queue
""",
}

EFFECTS = {
    "": "",
    "ready": "    ld a,1\n    ld (_netchesszx_session_peer_ready_state),a\n",
}

RESULTS = {"q": "    jp stub_queue\n", "v": "    jp scramble\n", "ply": "    jp stub_ply\n"}


def stubs() -> str:
    parts = []
    for index, (label, arguments, result, effect) in enumerate(STUBS, 1):
        parts.append(f"{label}:\n    push hl\n    ld a,{index}\n    call log_a\n    pop hl\n")
        parts.append(ARGUMENTS[arguments])
        if result == "custom":
            continue
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(EFFECTS[effect])
        parts.append(RESULTS[result])
    return "".join(parts)


VARIABLE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)


def harness(cover: bool) -> str:
    return f"""
{PAIR_START}
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,_{REFERENCE}
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld hl,_{ENTRY}
{PAIR_ASM_RUN}
{COMPARE_LOGS}
{step_case(CASE_SIZE)}
    jr nz,next_case
{PAIR_VERDICT}
; HL = entry. Seed the image, push (event, payload), call, log.
run_case:
    ld (entry_call+1),hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld a,(hl)
    ld (arg_event),a
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld (run_sp),sp
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,payload_buf
    push hl
    ld a,(arg_event)
    push af
    inc sp
    call scramble
entry_call:
    call 0
    inc sp
    pop bc
    ld a,l
    ld (result),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
{check_abi("run_sp")}
    ld a,(result)
    call log_a
    ld hl,vars
    ld b,{MUTABLE}
    call log_block
    ld hl,(queue_ptr)
    ld de,queue
    or a
    sbc hl,de
    ld a,l
    jp log_a
{STACK_WORD}
{LOG_BYTES}
{LOG_STR}
{log_vars(VARS_SIZE)}
{mutate_flip(MUTABLE)}
{QUEUE_POP}

; HL = buffer, A = cap (>= 3), B = scripted byte, C = tag: "<C><B'>",
; then 0xa5 up to the cap.
fill_text:
    ld (hl),c
    inc hl
    ld e,a
    ld a,b
    and 0x3f
    or 0x40
    ld (hl),a
    inc hl
    ld (hl),0
    inc hl
    ld b,e
    dec b
    dec b
    dec b
    ret z
fill_pad:
    ld (hl),0xa5
    inc hl
    djnz fill_pad
    ret
{STUB_QUEUE}
; A scripted pick of the plies the dispatcher compares with, or 0/0xffff.
stub_ply:
    call queue_pop
    and 7
    add a,a
    ld e,a
    ld d,0
    ld hl,ply_sources
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
keep_hl:
    push hl
    call scramble
    pop hl
    ret
{SCRAMBLE}
ply_sources:
    DEFW _netchesszx_session_state+4, _netchesszx_session_state+2
    DEFW _netchesszx_session_state+6, _netchesszx_session_state
    DEFW _takeback_snapshot_ply, word_zero
    DEFW word_ffff, _netchesszx_session_state+4
word_zero: DEFW 0
word_ffff: DEFW 0xffff

_NETCHESS_PROTO_ACK_PREFIX:
    DEFM "ACK "
    DEFB 0
_NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX:
    DEFM " TK"
    DEFB 0
_NETCHESS_PROTO_NACK_PREFIX:
    DEFM "NACK "
    DEFB 0
_NETCHESS_PROTO_NACK_RESET:
    DEFM "NACK RESET"
    DEFB 0
_NETCHESS_PROTO_ACK_RESIGN:
    DEFM "ACK RESIGN"
    DEFB 0
_NETCHESS_PROTO_TAKEBACK_PREFIX:
    DEFM "TAKEBACK "
    DEFB 0
_NETCHESS_PROTO_GAME_START:
    DEFM "GAME START"
    DEFB 0
_msg_nack_reset_busy:
    DEFM "NACK RESET BUSY"
    DEFB 0
_msg_ack_game_start:
    DEFM "ACK GAME START"
    DEFB 0
_msg_opponent_resign:
    DEFM "RESIGNATION: YOU WON"
    DEFB 0
_msg_resignation_lost:
    DEFM "RESIGNATION: YOU LOST"
    DEFB 0
_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0
{PAIR_STATE}
queue_ptr: DEFW 0
mut_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
plytail_ply: DEFW 0
plytail_not: DEFW 0
plytail_plycap: DEFB 0
plytail_notcap: DEFB 0
result: DEFB 0
arg_event: DEFB 0
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{VARIABLE_DEFS}payload_buf: DEFS {PAYLOAD_SIZE}
queue: DEFS {QUEUE_SIZE}
mut: DEFS {MUT_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


HANDLED = (*range(0x04, 0x0D), *range(0x0E, 0x19), 0x1A, 0x25)
UNHANDLED = (0x00, 0x01, 0x02, 0x03, 0x0D, 0x19, 0x1B, 0x1C, 0x24, 0x26, 0x3F,
             0x47, 0x80, 0xFF)
CONTROL = (0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 6, 6, 0x81, 0x81, 0x82, 0x82, 0x83,
           0x83, 5, 7, 0x80, 0x84, 0x86, 0xC1)


def image(rng: random.Random, event: int) -> bytes:
    data = bytearray(rng.randrange(256) for _ in range(IMAGE_SIZE))
    base = rng.choice((0, 1, 2, 7, 0x100, 0xFFFF, rng.randrange(65536)))

    def word(at: int, value: int) -> None:
        data[at : at + 2] = (value & 0xFFFF).to_bytes(2, "little")

    plies = [rng.choice((0, 0, base, base, base, base + 1, rng.randrange(65536)))
             for _ in range(4)]
    for field, value in enumerate(plies):
        word(STATE + 2 * field, value)
    data[STATE + 8] = rng.choice((0, 1, 2, 2, 3, 3, 4))
    data[STATE + 9] = rng.choice((0, 0, 1, 0x80))
    for field in (11, 12, 13):
        data[STATE + field] = rng.choice((0, 0, 1, 1, 2, 0x80))
    data[STATE + 14] = rng.choice(CONTROL)
    data[STATE + 22] = rng.choice((0, 0, 0, 1, 5))
    data[STATE + 24] = rng.choice((0, 0, 1, 2))
    for label, choices in (
        ("_confirm_action", (0, 0, 0, 3, 3, 4, 8, 8, 9, 2, 5, 0x83)),
        ("_takeback_snapshot_local", (0, 0, 1, 2)),
        ("_netchesszx_session_role", (0, 0, 1, 1, 2)),
        ("_netchesszx_transport", (0, 1, 1, 2)),
        ("_netchesszx_session_peer_ready_state", (0, 0, 1, 2)),
    ):
        data[OFFSET[label]] = rng.choice(choices)
    word(OFFSET["_takeback_snapshot_ply"],
         rng.choice((0, base, base, plies[0], rng.randrange(65536))))
    text = rng.choice((b"", b"ACK 12", b"NACK 3 BUSY", b"TAKEBACK 7",
                       bytes(rng.randrange(1, 256) for _ in range(PAYLOAD_SIZE - 1))))
    data[VARS_SIZE : VARS_SIZE + len(text) + 1] = text[: PAYLOAD_SIZE - 1] + b"\0"
    queue = VARS_SIZE + PAYLOAD_SIZE
    for i in range(QUEUE_SIZE):
        data[queue + i] = rng.choice((0, 0, 1, 1, 1, 2, 3, 4, 5, 6, 7, 0x80, 0x81, 0xFF))
    mut = queue + QUEUE_SIZE
    if rng.random() < 0.5:
        data[mut : mut + MUT_SIZE] = bytes([0xFF] * MUT_SIZE)
    else:
        for i in range(MUT_SIZE):
            data[mut + i] = rng.randrange(MUTABLE) if rng.random() < 0.5 else 0xFF
        data[mut + MUT_SIZE - 1] = 0xFF
    return bytes(data)


def directed(rng: random.Random, event: int) -> bytes:
    """A random image steered toward the deep accept paths: the queue starts
    with the stub results those paths need, most of the time."""
    data = bytearray(image(rng, event))

    def word(at: int, value: int) -> None:
        data[at : at + 2] = (value & 0xFFFF).to_bytes(2, "little")

    queue = VARS_SIZE + PAYLOAD_SIZE
    script = []
    if event == 0x13:
        data[OFFSET["_netchesszx_session_role"]] = rng.choice((1, 1, 2, 0x80))
        transport = rng.choice((0, 1, 1, 2))
        data[OFFSET["_netchesszx_transport"]] = transport
        data[OFFSET["_netchesszx_session_peer_ready_state"]] = rng.choice((0, 1))
        data[STATE + 13] = rng.choice((0, 0, 0, 0, 1))
        data[STATE + 9] = rng.choice((0, 0, 0, 0, 0x80))
        data[STATE + 11] = rng.choice((0, 1, 1, 2))
        data[STATE + 12] = rng.choice((0, 0, 1, 0x80))
        if transport == 1:
            script.append(rng.choice((0, 1, 1, 1)))
        script += [rng.choice((0, 0, 0, 1)), rng.choice((0, 0, 0, 2)),
                   rng.choice((0, 1, 1, 0x80)), rng.choice((0, 1, 1, 1))]
    elif event == 0x1A:
        base = rng.choice((1, 2, 0x100, 0xFFFF, rng.randrange(1, 65536)))
        word(STATE, base)
        word(STATE + 2, rng.choice((0, base, rng.randrange(65536))))
        word(STATE + 4, rng.choice((0, 0, base, base + 1)))
        word(STATE + 6, rng.choice((0, base, base - 1, rng.randrange(65536))))
        word(OFFSET["_takeback_snapshot_ply"], rng.choice((base, base, base, base + 1)))
        data[STATE + 11] = rng.choice((0, 1, 1, 1, 2))
        data[STATE + 12] = rng.choice((0, 0, 0, 1))
        data[STATE + 22] = rng.choice((0, 0, 0, 1))
        data[OFFSET["_takeback_snapshot_local"]] = rng.choice((0, 0, 0, 1))
        data[OFFSET["_confirm_action"]] = rng.choice((0, 3, 8, 8))
        script += [rng.choice((0, 1, 2, 3, 7)), rng.choice((3, 3, 3, 4, 2, 0, 5)),
                   rng.choice((0, 0, 0, 1)), rng.choice((0, 1, 1))]
    elif event == 0x0E:
        word(STATE, rng.choice((0, 1, 5, 0x100)))
        word(STATE + 2, rng.choice((0, 0, 0, 5)))
        word(STATE + 4, rng.choice((0, 0, 0, 0x700)))
        data[STATE + 11] = rng.choice((0, 1, 1, 2))
        data[STATE + 12] = rng.choice((0, 0, 1))
        data[STATE + 14] = rng.choice((0, 0, 1, 2, 3, 4, 6, 0x81, 0x82, 0x83, 0x84))
        data[STATE + 22] = rng.choice((0, 0, 0, 1))
        data[STATE + 24] = rng.choice((0, 1))
        data[OFFSET["_confirm_action"]] = rng.choice((0, 0, 2, 3, 4, 8))
    else:
        for field in (9, 11, 12, 13):
            data[STATE + field] = rng.choice((0, 0, 1))
    script += [rng.choice((0, 1)) for _ in range(QUEUE_SIZE - len(script))]
    data[queue : queue + QUEUE_SIZE] = bytes(script)
    return bytes(data)


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = []
    # Match ply 1 against each local operation. Script the parser's notation
    # and the exact-TK comparison independently of the random mutations.
    for takeback in (0, 1):
        for detail, present, tagged in (("bare", 0, 0), ("uci", 1, 0), ("TK", 1, 1)):
            data = bytearray(IMAGE_SIZE)
            data[STATE + (4 if takeback else 2)] = 1
            data[OFFSET["_takeback_snapshot_local"]] = takeback
            queue = VARS_SIZE + PAYLOAD_SIZE
            # Prefix, ply, notation, parse success, streq, ply source, apply.
            data[queue:queue + 7] = bytes((4, 1, present, 1, tagged, 1 - takeback, 1))
            data[-MUT_SIZE:] = b"\xff" * MUT_SIZE
            result.append((f"ack-takeback{takeback}-{detail}", bytes(data) + b"\x04"))
    for event in HANDLED:
        count = 400 if event in (0x04, 0x09, 0x0E, 0x0F, 0x13, 0x1A) else 120
        for n in range(count):
            result.append((f"event-{event:02x}-{n}", image(rng, event) + bytes((event,))))
        count = 240 if event in (0x0E, 0x13, 0x1A) else 40
        for n in range(count):
            result.append((f"directed-{event:02x}-{n}", directed(rng, event) + bytes((event,))))
    for event in UNHANDLED:
        for n in range(8):
            result.append((f"unhandled-{event:02x}-{n}", image(rng, event) + bytes((event,))))
    return result


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(
        SOURCE, (ENTRY,), defines + APP_DEFINES + (f"-DSESSION_CONTROL_ASM={native}",), tmp
    )
    if native:
        assert "session_ctl_" in body, "SDCC build did not take the ASM path"
        return body
    assert "session_ctl_" not in body
    return body.replace(f"_{ENTRY}:", f"_{REFERENCE}:")


def run_target(label: str, defines: tuple[str, ...], native: str, reference: str,
               inputs) -> None:
    names = names_for(defines)
    with tempfile.TemporaryDirectory(prefix="c2asm_control_") as name:
        tmp = Path(name)
        vector = Vector(tmp, "control", harness(False) + stubs() + native + reference
                        + helpers(), names)
        assert len(vector.original) < 0x7000, "vector overlaps the stack"
        run_cases(label, vector, inputs, BATCH_SIZE)
        size = (
            vector.address("session_ctl_str_nack") + len("NACK GAME START BAD") + 1
            - vector.address(f"_{ENTRY}")
        )
        native_cover, native_live, free = instrument(native, 0)
        reference_cover, reference_live, _ = instrument(reference, free)
        cover_vector = Vector(tmp, "control_cover", harness(True) + stubs() + native_cover
                              + reference_cover + helpers(), names)
        hit = cover_hits(run_cases(label + " cover", cover_vector, inputs, BATCH_SIZE))
        check_covered(label, "ASM", hit, native_cover, native_live)
        check_covered(label, "C", hit, reference_cover, reference_live)
        print(f"Control dispatcher C/ASM passed ({label}, {len(inputs)} cases; "
              f"ASM {size} B; {len(native_live)} ASM and {len(reference_live)} C "
              "branch markers reached)")


def main() -> int:
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    spxn = Path(os.environ.get("SPXN_DIR", "C:/dev/SpectraNext/driver"))
    if spxn.is_dir():
        targets.append(("SpectraNext", ("-DNETCHESSZX_SPECTRANEXT", "-DNETCHESSZX_FS_XFS",
                                        "-DNETCHESSZX_TZ=0", f"-I{spxn}")))
    else:
        print(f"SpectraNext layout skipped: no SPXN_DIR at {spxn}")
    inputs = cases(random.Random(0xC7A1))
    # app.c takes minutes per compile: build the variants three at a time.
    with tempfile.TemporaryDirectory(prefix="c2asm_control_cc_") as name:
        bodies = compile_variants(compile_variant, targets, Path(name), 3)
    for label, defines in targets:
        run_target(label, defines, bodies[label, 1], bodies[label, 0], inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
