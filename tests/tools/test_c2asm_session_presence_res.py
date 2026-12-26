#!/usr/bin/env python3
"""Compare the resident presence dispatcher's C and ASM opcodes.

session_presence_handle_event() is compiled twice from app.c with the
production resident flags: once as the hand-written ASM and once as its C
reference (SESSION_PRESENCE_ASM=0, with the two C helpers only it calls).
Both run under one harness. Every callee is a stub that logs, in call order,
its arguments (strings by content), a snapshot of every variable the
dispatcher reads or writes, and then returns scripted results with the other
registers and flags scrambled. After each call a scripted variable may flip,
so a read moved across a call shows up as a different log. A case passes
when both logs, the result, the final variables and payload, SP, IX and IY
match.
"""

from __future__ import annotations

import os
import random
import tempfile
from pathlib import Path

from c2asm_calls import (
    APP_DEFINES,
    COMPARE_LOGS,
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
    compile_variants,
    helpers,
    log_vars,
    mutate_flip,
    names_for,
    offsets,
    run_cases,
    step_case,
)
from c2asm_vectors import TARGETS, Vector, compile_functions

ENTRY = "session_presence_handle_event"
C_HELPERS = ("session_has_live_peer", "session_show_ready")

# Variables, in harness order: (label, size).
VARIABLES = (
    ("_netchesszx_session_state", 23),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_netchesszx_session_role", 1),
    ("_netchesszx_local_color", 1),
    ("_netchesszx_mqtt_session_id", 2),
    ("_netchesszx_transport", 1),
    ("_local_turn", 1),
    ("_confirm_action", 1),
    ("_netchesszx_host_color_ready", 1),
    ("_status_phase_current", 1),
    ("_setup_restart_requested", 1),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
OFFSET = offsets(VARIABLES)
PAYLOAD_SIZE = 24
QUEUE_SIZE = 16
MUT_SIZE = 24
MUTABLE = VARS_SIZE + PAYLOAD_SIZE
IMAGE_SIZE = MUTABLE + QUEUE_SIZE + MUT_SIZE
CASE_SIZE = IMAGE_SIZE + 2
BATCH_SIZE = 96
LOG_SIZE = 2048

# Stubs: (label, arguments, result, side effect). Arguments: "" none, "L",
# "HL", "STR" (string at HL), "S1"/"SW" (stack byte/word), "SSTR" (string at
# a stack word), or a custom body. Result: "q" scripted L, "v" scrambled.
STUBS = (
    ("_spectrum_append_text", "APPEND", "q", ""),
    ("_spectrum_gui_moves_header", "", "v", ""),
    ("_status_show_phase", "L", "v", ""),
    ("_spectrum_gui_notify_msg", "HL", "v", ""),
    ("_netchesszx_session_direct_apply_hello", "HL", "q", ""),
    ("_notify_error", "STR", "v", ""),
    ("_notify_info", "STR", "v", ""),
    ("_netchesszx_session_send_text", "STR", "q", ""),
    ("_handle_opponent_disconnected", "", "v", ""),
    ("_handle_opponent_disconnected_with", "SSTR", "v", ""),
    ("_spectrum_net_direct_peer_mark_valid", "", "v", ""),
    ("_netchesszx_session_peer_mark_ready", "", "v", "ready"),
    ("_netchesszx_session_peer_reset", "", "v", "reset"),
    ("_netchesszx_session_direct_send_hello", "", "q", ""),
    ("_tcp_required", "L", "q", ""),
    ("_session_send_mach", "", "v", ""),
    ("_status_show_endpoint", "", "v", ""),
    ("_board_view_local", "", "v", ""),
    ("_spectrum_gui_redraw_board_view", "", "v", ""),
    ("_spectrum_gui_set_connected", "L", "v", ""),
    ("_ready_notice", "L", "v", ""),
    ("_cursor_show", "", "v", ""),
    ("_cursor_hide", "", "v", ""),
    ("_mqtt_peer_disconnected_wait", "", "v", ""),
    ("_netchesszx_session_mqtt_publish_presence", "", "q", ""),
    ("_netchesszx_session_mqtt_host_flags", "FLAGS", "custom", ""),
    ("_restore_transfer_pending", "", "q", ""),
    ("_netchesszx_session_mqtt_activate_side", "", "q", ""),
    ("_netchess_mqtt_session_parse_host", "PARSE", "custom", ""),
    ("_netchesszx_session_mqtt_probe_seat", "", "q", ""),
    ("_spectrum_net_mqtt_publish_setup", "L", "q", ""),
    ("_netchesszx_session_mqtt_publish_offline", "L", "q", ""),
    ("_wait_after_notice", "", "v", ""),
    ("_spectrum_recovery_retire", "", "v", "retire"),
    ("_spectrum_net_close_direct", "L", "v", ""),
)

ARGUMENTS = {
    "": "",
    "L": "    ld a,l\n    call log_a\n",
    "HL": "    call log_hl\n",
    "STR": "    call log_str\n",
    "S1": "    ld hl,2\n    add hl,sp\n    ld a,(hl)\n    call log_a\n",
    "SW": "    call stack_word\n    call log_hl\n",
    "SSTR": "    call stack_word\n    call log_str\n",
    # Callee-cleared (dst, src): log dst, src and the source text.
    "APPEND": """    call stack_word
    call log_hl
    ld hl,4
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_hl
    call log_str
""",
    # (payload, game_active, retained, &bad_color): bad_color, then flags.
    "FLAGS": """    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ex de,hl
    call log_hl
    ex de,hl
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    call log_vars
    call mutate
    call queue_pop
    ld (de),a
    call queue_pop
    ld l,a
    jp keep_l
""",
    # (payload, &color, &session): color, session low/high, then result.
    "PARSE": """    ld hl,2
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
    ld c,(hl)
    inc hl
    ld b,(hl)
    call log_vars
    call mutate
    call queue_pop
    ld (de),a
    call queue_pop
    ld (bc),a
    inc bc
    call queue_pop
    ld (bc),a
    call queue_pop
    ld l,a
    jp keep_l
""",
}

EFFECTS = {
    "": "",
    "ready": "    ld a,1\n    ld (_netchesszx_session_peer_ready_state),a\n",
    "reset": "    xor a\n    ld (_netchesszx_session_peer_ready_state),a\n",
    # A scripted byte with bit 7 set rewrites payload[0]: the C reads it again.
    "retire": """    call queue_pop
    bit 7,a
    jr z,retire_kept
    and 0x7f
    ld (payload_buf),a
retire_kept:
""",
}


def stubs() -> str:
    parts = []
    for index, (label, arguments, result, effect) in enumerate(STUBS, 1):
        parts.append(f"{label}:\n    push hl\n    ld a,{index}\n    call log_a\n    pop hl\n")
        parts.append(ARGUMENTS[arguments])
        if result == "custom":
            continue
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(EFFECTS[effect])
        if label == "_spectrum_append_text":
            # Callee convention: drop dst and src under the return address.
            parts.append(
                "    pop hl\n    pop de\n    pop de\n    push hl\n"
            )
        parts.append("    jp stub_queue\n" if result == "q" else "    jp scramble\n")
    return "".join(parts)


VARIABLE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)

HARNESS = f"""
{PAIR_START}
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,_session_presence_reference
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
; HL = entry. Seed the image, push (event, payload, retained), call, log.
run_case:
    ld (entry_call+1),hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld a,(hl)
    ld (arg_event),a
    inc hl
    ld a,(hl)
    ld (arg_retained),a
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld (run_sp),sp
    ld ix,0x1234
    ld iy,0x5c3a
    ld a,(arg_retained)
    push af
    inc sp
    ld hl,payload_buf
    push hl
    ld a,(arg_event)
    push af
    inc sp
    call scramble
entry_call:
    call 0
    pop bc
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
{STUB_QUEUE}
{SCRAMBLE}

_msg_host_busy:
    DEFM "Host busy"
    DEFB 0
_msg_load_cancelled:
    DEFM "Load cancelled"
    DEFB 0
_NETCHESS_PROTO_BYE:
    DEFM "BYE"
    DEFB 0
{PAIR_STATE}
queue_ptr: DEFW 0
mut_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
result: DEFB 0
arg_event: DEFB 0
arg_retained: DEFB 0
vars:
{VARIABLE_DEFS}payload_buf: DEFS {PAYLOAD_SIZE}
queue: DEFS {QUEUE_SIZE}
mut: DEFS {MUT_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


HANDLED = (0x01, 0x0D, *range(0x1C, 0x24), *range(0x40, 0x48))
UNHANDLED = (0x00, 0x02, 0x0C, 0x0E, 0x1B, 0x24, 0x3F, 0x48, 0x80, 0xFF)


def image(rng: random.Random, event: int, flags: int | None = None,
          bad: int | None = None) -> bytes:
    data = bytearray(rng.randrange(256) for _ in range(IMAGE_SIZE))
    state = OFFSET["_netchesszx_session_state"]
    for field in range(10, 16):
        data[state + field] = rng.choice((0, 0, 1, 1, 2, 0x80))
    for label, choices in (
        ("_netchesszx_session_peer_ready_state", (0, 0, 1, 1, 2)),
        ("_netchesszx_session_role", (0, 0, 1, 1, 2)),
        ("_netchesszx_local_color", (0, 1, 2)),
        ("_netchesszx_transport", (0, 1, 1, 2)),
        ("_local_turn", (0, 1)),
        ("_confirm_action", (0, 3, 8, 9, 9, 10)),
        ("_netchesszx_host_color_ready", (0, 0, 1)),
        ("_setup_restart_requested", (0, 0x55)),
    ):
        data[OFFSET[label]] = rng.choice(choices)
    session = OFFSET["_netchesszx_mqtt_session_id"]
    data[session : session + 2] = rng.choice((0, 0, 1, 0x100, 0x1234)).to_bytes(2, "little")
    text = rng.choice((b"", b"", b"MNAME Ana", b"MNAME ", b"H 1 4660", b"BYE x",
                       bytes(rng.randrange(1, 256) for _ in range(PAYLOAD_SIZE - 1))))
    data[VARS_SIZE : VARS_SIZE + len(text) + 1] = text[: PAYLOAD_SIZE - 1] + b"\0"
    queue = VARS_SIZE + PAYLOAD_SIZE
    for i in range(QUEUE_SIZE):
        data[queue + i] = rng.choice((0, 1, 1, 1, 2, 0x80, 0x81, 0xFF))
    if event == 0x20:
        data[queue] = rng.choice((0, 0, 0, 0, 1, 2)) if bad is None else bad
        data[queue + 1] = rng.randrange(64) if flags is None else flags
    mut = queue + QUEUE_SIZE
    if rng.random() < 0.5:
        data[mut : mut + MUT_SIZE] = bytes([0xFF] * MUT_SIZE)
    else:
        for i in range(MUT_SIZE):
            data[mut + i] = rng.randrange(MUTABLE) if rng.random() < 0.6 else 0xFF
        data[mut + MUT_SIZE - 1] = 0xFF
    return bytes(data)


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = []
    for event in HANDLED:
        count = 240 if event in (0x01, 0x0D, 0x20, 0x21) else 80
        for n in range(count):
            result.append((f"event-{event:02x}-{n}",
                           image(rng, event) + bytes((event, rng.randrange(2)))))
    for event in UNHANDLED:
        for n in range(8):
            result.append((f"unhandled-{event:02x}-{n}",
                           image(rng, event) + bytes((event, rng.randrange(2)))))
    # Every MQTT host flag set, with and without a bad color.
    for flags in range(64):
        for bad in (0, 1):
            for n in range(4):
                result.append((f"host-{flags:02x}-{bad}-{n}",
                               image(rng, 0x20, flags, bad) + bytes((0x20, n & 1))))
    return result


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    names = (ENTRY,) if native else (ENTRY, *C_HELPERS)
    body = compile_functions(
        SOURCE, names, defines + APP_DEFINES + (f"-DSESSION_PRESENCE_ASM={native}",), tmp
    )
    if native:
        assert "session_pres_" in body, "SDCC build did not take the ASM path"
        return body
    assert "session_pres_" not in body
    return body.replace(f"_{ENTRY}:", "_session_presence_reference:")


def run_target(label: str, defines: tuple[str, ...], native: str, reference: str,
               inputs) -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_presence_") as name:
        tmp = Path(name)
        vector = Vector(
            tmp,
            "presence",
            HARNESS + stubs() + native + reference + helpers(),
            names_for(defines),
        )
        assert len(vector.original) < 0x7000, "vector overlaps the stack"
        run_cases(label, vector, inputs, BATCH_SIZE)
        size = (
            vector.address("session_pres_str_active")
            + len("Game already active") + 1
            - vector.address(f"_{ENTRY}")
        )
        print(f"Presence dispatcher C/ASM passed ({label}, {len(inputs)} cases; ASM {size} B)")


def main() -> int:
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    spxn = Path(os.environ.get("SPXN_DIR", "C:/dev/SpectraNext/driver"))
    if spxn.is_dir():
        targets.append(("SpectraNext", ("-DNETCHESSZX_SPECTRANEXT", "-DNETCHESSZX_FS_XFS",
                                        "-DNETCHESSZX_TZ=0", f"-I{spxn}")))
    else:
        print(f"SpectraNext layout skipped: no SPXN_DIR at {spxn}")
    inputs = cases(random.Random(0x5E55))
    # app.c takes minutes per compile: build every target and variant at once.
    with tempfile.TemporaryDirectory(prefix="c2asm_presence_cc_") as name:
        bodies = compile_variants(compile_variant, targets, Path(name), 2 * len(targets))
    for label, defines in targets:
        run_target(label, defines, bodies[label, 1], bodies[label, 0], inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
