#!/usr/bin/env python3
"""Compare the resident session loop handlers' C and ASM opcodes.

session_idle_step() and session_move_event() are compiled twice from app.c
with the production resident flags: once as the hand-written ASM
(spectrum/session/loop_asm.inc) and once as their C reference
(SESSION_LOOP_ASM=0). Both run under one
harness. Every callee is a stub that logs, in call order, its arguments and
a snapshot of every variable the handlers read or write, then returns a
scripted result with the other registers and flags scrambled; stack
arguments the caller pops are overwritten after logging. The parse stub
registers the ply, move and notation buffers and the SAN stub the SAN text:
a later pointer argument logs as the buffer it names plus that buffer's
bytes, any other pointer as its address plus its string. After the k-th call
one scripted variable may flip, so a read or write moved across a call shows
up as a different log. A case passes when both logs, the result, the final
variables, SP, IX and IY match, and when at every call the ASM keeps no more
stack below its caller than the C.

The cases are exhaustive over each branch's inputs and scripted results,
plus one flip per call and variable on a representative case of every path.
A second pass runs the base cases on copies of both bodies with a marker
after each label and each conditional branch (jr turned into jp so the
markers fit); every marker of both versions must be reached on both targets.
The idle step is timed with z88dk-ticks on its common and retry paths; the
common path may not be slower than the C. Last, seeded mutants of the ASM
must each fail some case.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import helpers, instrument, marker_lines, seen
from test_spectrum_asm_vectors import required_tool

SOURCE = "src/spectrum/app/app.c"
ENTRIES = ("session_idle_step", "session_move_event")
REFERENCES = ("session_idle_reference", "session_move_reference")
# Production app.c defines outside c2asm_vectors.RESIDENT_FLAGS; the confirm
# handlers stay C here so this vector depends only on its own ASM.
APP_DEFINES = (
    "-DNETCHESSZX_PORT=5000",
    "-DNETCHESSZX_MQTT_HOST_TOKEN=broker.hivemq.com",
    "-DNETCHESSZX_MQTT_PORT=1883",
    "-DNETCHESSZX_MQTT_CODE_TOKEN=NC0000",
)

# Variables the handlers read or write, then the scripted case parameters;
# one case record is this image, copied before each run.
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_confirm_action", 1),
    ("_local_turn", 1),
    ("sched_buf", 7),
    ("ping_buf", 3),
    ("payload_buf", 24),
)
QUEUE_SIZE = 8
MUT_CALLS = 16
PARAMS = (
    ("queue", QUEUE_SIZE),
    ("mut", 2 * MUT_CALLS),
    ("p_kind", 1),
    ("p_event", 1),
    ("p_period", 1),
    ("p_u16", 2),
    ("p_display", 1),
    ("p_clears", 1),
    ("fill_ply", 6),
    ("fill_move", 6),
    ("fill_notation", 8),
    ("fill_san", 12),
)
IMAGE = VARIABLES + PARAMS
OFFSET = {}
_at = 0
for _name, _size in IMAGE:
    OFFSET[_name] = _at
    _at += _size
IMAGE_SIZE = _at
VARS_SIZE = sum(size for _, size in VARIABLES)
CASE_SIZE = IMAGE_SIZE
ST = OFFSET["_netchesszx_session_state"]
CONF = OFFSET["_confirm_action"]
TURN = OFFSET["_local_turn"]
SCHED = OFFSET["sched_buf"]
PAYLOAD = OFFSET["payload_buf"]
BATCH_SIZE = 110
LOG_SIZE = 2048
COVER_SIZE = 1024
DEPTH_CALLS = 32

PROLOGUE = "    ld (sp_probe),sp\n    push hl\n    ld a,{index}\n    call stub_enter\n    pop hl\n"
Q = "    call log_vars\n    call mutate\n    jp stub_queue\n"
V = "    call log_vars\n    call mutate\n    jp scramble\n"
ARG_PLY = "    call args_at\n    call arg_buf\n    ld b,2\n    call clobber\n"

# (label, body after the shared prologue). Q returns the next scripted L,
# V scrambled registers; the rest return their scripted value inline.
STUBS = (
    ("_local_retry_pending", Q),
    ("_session_mqtt_failure_cleanup", V),
    ("_handle_opponent_disconnected", V),
    ("_retry_pending_outgoing", Q),
    ("_tcp_required", "    ld a,l\n    call log_a\n" + Q),
    (
        "_session_presence_reannounce",
        "    call args_at\n    call arg_word\n    ld b,2\n    call clobber\n" + Q,
    ),
    (
        "_netchess_proto_parse_move",
        """    call args_at
    call arg_word
    xor a
    ld c,6
    call arg_reg
    call arg_byte
    ld a,1
    ld c,6
    call arg_reg
    call arg_byte
    ld a,2
    ld c,8
    call arg_reg
    call arg_byte
    ld hl,fill_ply
    ld de,(regs)
    ld bc,6
    ldir
    ld hl,fill_move
    ld de,(regs+2)
    ld bc,6
    ldir
    ld hl,fill_notation
    ld de,(regs+4)
    ld bc,8
    ldir
    ld b,11
    call clobber
"""
        + Q,
    ),
    (
        "_parse_u16",
        ARG_PLY
        + "    call log_vars\n    call mutate\n    call scramble\n    ld hl,(p_u16)\n    ret\n",
    ),
    ("_netchesszx_session_ping_reset", "    call log_hl\n" + V),
    ("_notify_move_rejected", V),
    ("_netchesszx_session_send_ack_move", ARG_PLY + Q),
    ("_netchesszx_session_send_nack_move", ARG_PLY + Q),
    ("_spectrum_gui_notify_msg", "    call log_hl\n" + V),
    (
        "_spectrum_streq",
        """    call args_at
    call arg_buf
    call arg_buf
    call log_vars
    call mutate
    pop hl
    pop de
    pop de
    push hl
    jp stub_queue
""",
    ),
    (
        "_apply_pending_local_move",
        """    call args_at
    call arg_word
    ld b,2
    call clobber
    call log_vars
    ld a,(p_clears)
    or a
    jr z,apply_pending_kept
    ld hl,0
    ld (_netchesszx_session_state+2),hl
apply_pending_kept:
    call mutate
    jp scramble
""",
    ),
    ("_notify_wait_opponent_ack", V),
    (
        "_send_busy_move_reply",
        "    call args_at\n    call arg_buf\n    call arg_byte\n    ld b,3\n    call clobber\n"
        + Q,
    ),
    (
        "_netchesszx_asm_mqtt_strlen8",
        """    push hl
    call log_buf
    call log_vars
    call mutate
    pop hl
    ld e,0
strlen_loop:
    ld a,(hl)
    or a
    jr z,strlen_done
    inc hl
    inc e
    jr strlen_loop
strlen_done:
    push de
    call scramble
    pop de
    ld l,e
    ld h,b
    ret
""",
    ),
    ("_session_tcp_reply", "    call log_buf\n" + Q),
    ("_spectrum_board_is_legal_move", "    call log_buf\n" + Q),
    (
        "_move_san_prepare",
        """    call args_at
    call arg_buf
    ld a,3
    ld c,12
    call arg_reg
    ld hl,fill_san
    ld de,(regs+6)
    ld bc,12
    ldir
    ld b,4
    call clobber
"""
        + Q,
    ),
    (
        "_move_display_text",
        """    call args_at
    call arg_word_hl
    ld (display_a),hl
    call log_buf
    call arg_word_hl
    ld (display_b),hl
    call log_buf
    ld b,4
    call clobber
    call log_vars
    call mutate
    call scramble
    ld a,(p_display)
    ld hl,(display_a)
    or a
    ret z
    ld hl,(display_b)
    dec a
    ret z
    ld hl,display_static
    ret
""",
    ),
    ("_spectrum_gui_prepare_move", "    call log_buf\n" + V),
    (
        "_spectrum_board_apply_trusted_move_with_undo",
        "    call args_at\n    call arg_buf\n    call arg_word\n    ld b,4\n    call clobber\n"
        + Q,
    ),
    (
        "_takeback_snapshot_save",
        "    call args_at\n    call arg_word\n    call arg_byte\n    ld b,3\n    call clobber\n"
        + V,
    ),
    (
        "_finish_applied_move",
        """    call args_at
    call arg_buf
    call arg_buf
    call arg_buf
    call arg_byte
    call arg_buf
    call arg_byte
    ld b,10
    call clobber
"""
        + V,
    ),
)


def stubs() -> str:
    return "".join(
        f"{label}:\n" + PROLOGUE.format(index=index) + body
        for index, (label, body) in enumerate(STUBS, 1)
    )


IMAGE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in IMAGE)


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
    ld hl,log_ref
    ld (log_ptr),hl
    xor a
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld a,1
    call run_case
    ld hl,(log_ptr)
    ld (log_asm_end),hl
    ld a,(abi_bad)
    or a
    jp nz,case_abi
    ld hl,(log_ref_end)
    ld de,log_ref+{LOG_SIZE}
    or a
    sbc hl,de
    jp nc,case_overflow
    ld hl,(log_asm_end)
    ld de,log_asm+{LOG_SIZE}
    or a
    sbc hl,de
    jp nc,case_overflow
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
    jp nz,case_bad
    ld hl,log_ref
    ld de,log_asm
compare_loop:
    ld a,(de)
    cp (hl)
    jp nz,case_bad
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,compare_loop
; Equal logs: the same calls. At each one the ASM may not be deeper.
    ld a,(call_k)
    or a
    jr z,depth_done
    ld b,a
    ld hl,depth_ref
    ld de,depth_asm
depth_loop:
    ld a,(de)
    cp (hl)
    jr z,depth_same
    jp nc,case_deep
depth_same:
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
case_deep:
    ld a,3
    jr case_stop
case_overflow:
    ld a,4
    jr case_stop
case_abi:
    ld a,2
    jr case_stop
case_bad:
    ld a,1
case_stop:
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done

; A = 0 C reference, 1 ASM. Seed the image, push the arguments of the case
; entry, call it with scrambled registers and log the outcome.
run_case:
    ld (impl),a
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,regs
    ld b,8
    xor a
run_clear:
    ld (hl),a
    inc hl
    djnz run_clear
    ld (call_k),a
    ld hl,0x1d2b
    ld (junk),hl
    ld a,(impl)
    or a
    ld hl,depth_ref
    jr z,run_depth
    ld hl,depth_asm
run_depth:
    ld (depth_ptr),hl
    ld a,(impl)
    add a,a
    ld e,a
    ld a,(p_kind)
    add a,e
    add a,a
    ld e,a
    ld d,0
    ld hl,entries
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld (base_sp),sp
    ld a,(p_kind)
    or a
    jr nz,run_move
    ld a,(p_period)
    push af
    inc sp
    ld hl,sched_buf
    push hl
    jr run_go
run_move:
    ld hl,ping_buf
    push hl
    ld hl,payload_buf
    push hl
    ld a,(p_event)
    push af
    inc sp
run_go:
    ld ix,0x1234
    ld iy,0x5c3a
    call scramble
    ld (run_sp),sp
entry_call:
    call 0
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(base_sp)
    ld a,l
    ld (result),a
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
    jr nz,run_abi_bad
    ld a,(call_k)
    cp {DEPTH_CALLS + 1}
    jr c,run_log
run_abi_bad:
    ld a,1
    ld (abi_bad),a
run_log:
    ld a,0xca
    call log_a
    ld a,(result)
    call log_a
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    ld hl,(queue_ptr)
    ld de,queue
    or a
    sbc hl,de
    ld a,l
    call log_a
    ld a,(call_k)
    jp log_a

; A = stub index: log it; keep the stack below the caller (callee return
; address included) per call, per implementation and stub, and per
; implementation and entry.
stub_enter:
    call log_a
    push bc
    push de
    push hl
    ld c,a
    ld hl,(run_sp)
    ld de,(sp_probe)
    or a
    sbc hl,de
    ld b,l
    ld hl,call_k
    ld a,(hl)
    inc (hl)
    cp {DEPTH_CALLS}
    jr nc,stub_enter_max
    ld hl,(depth_ptr)
    ld (hl),b
    inc hl
    ld (depth_ptr),hl
stub_enter_max:
    ld a,(impl)
    rrca
    rrca
    rrca
    add a,c
    ld e,a
    ld d,0
    ld hl,depth_max
    add hl,de
    ld a,b
    cp (hl)
    jr c,stub_enter_kind
    ld (hl),a
stub_enter_kind:
    ld a,(impl)
    add a,a
    ld e,a
    ld a,(p_kind)
    add a,e
    ld e,a
    ld hl,depth_kind
    add hl,de
    ld a,b
    cp (hl)
    jr c,stub_enter_kept
    ld (hl),a
stub_enter_kept:
    pop hl
    pop de
    pop bc
    ret

; Point the argument cursor at the stub first stack argument.
args_at:
    ld hl,4
    add hl,sp
    ld (argp),hl
    ld (argbase),hl
    ret

; HL = next stack word.
arg_word_hl:
    push de
    ld hl,(argp)
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (argp),hl
    ex de,hl
    pop de
    ret

arg_word:
    call arg_word_hl
    jp log_hl

arg_byte:
    ld hl,(argp)
    ld a,(hl)
    inc hl
    ld (argp),hl
    jp log_a

arg_buf:
    call arg_word_hl
    jp log_buf

; The next stack word is buffer A (0 ply, 1 move, 2 notation, 3 SAN) of C
; bytes: keep it and log whether it lies in the frame under test.
arg_reg:
    push af
    call arg_word_hl
    pop af
    push hl
    add a,a
    ld e,a
    ld d,0
    ld hl,regs
    add hl,de
    pop de
    ld (hl),e
    inc hl
    ld (hl),d
    ld hl,(sp_probe)
    inc hl
    inc hl
    ex de,hl
    or a
    sbc hl,de
    ld a,0
    jr c,arg_reg_log
    add hl,de
    ld b,0
    add hl,bc
    ex de,hl
    ld hl,(run_sp)
    dec hl
    dec hl
    or a
    sbc hl,de
    ld a,0
    jr c,arg_reg_log
    inc a
arg_reg_log:
    jp log_a

; The stub owns the first B argument bytes: overwrite them.
clobber:
    ld hl,(argbase)
clobber_loop:
    ld (hl),0xa5
    inc hl
    djnz clobber_loop
    ret

; HL = pointer: a registered buffer logs its number and bytes, any other
; pointer 0, its address and its string.
log_buf:
    push de
    push bc
    ex de,hl
    ld hl,regs
    ld b,4
    ld c,1
log_buf_find:
    ld a,(hl)
    inc hl
    cp e
    jr nz,log_buf_next
    ld a,(hl)
    cp d
    jr z,log_buf_known
log_buf_next:
    inc hl
    inc c
    djnz log_buf_find
    xor a
    call log_a
    ex de,hl
    call log_hl
    call log_str
    jr log_buf_done
log_buf_known:
    ld a,c
    call log_a
    ld b,0
    ld hl,caps-1
    add hl,bc
    ld b,(hl)
    ex de,hl
    call log_block
log_buf_done:
    pop bc
    pop de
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

; XOR the scripted variable byte after this call, if any.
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
    ld e,a
    ld a,d
    ld d,0
    ld hl,vars
    add hl,de
    xor (hl)
    ld (hl),a
mutate_done:
    pop de
    pop hl
    ret

stub_queue:
    push hl
    ld hl,(queue_ptr)
    ld a,(hl)
    inc hl
    ld (queue_ptr),hl
    pop hl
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

____sdcc_4_ldi_nosave_bc:
    ldi
    ldi
    ldi
    ld a,(hl)
    ld (de),a
    ret

_NETCHESS_PROTO_NACK_PREFIX:
    DEFM "NACK "
    DEFB 0
display_static:
    DEFM "STATIC"
    DEFB 0
caps:
    DEFB 6,6,8,12
entries:
    DEFW _{REFERENCES[0]},_{REFERENCES[1]},_{ENTRIES[0]},_{ENTRIES[1]}

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
impl: DEFB 0
call_k: DEFB 0
result: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
queue_ptr: DEFW 0
mut_ptr: DEFW 0
depth_ptr: DEFW 0
argp: DEFW 0
argbase: DEFW 0
display_a: DEFW 0
display_b: DEFW 0
junk: DEFW 0
base_sp: DEFW 0
run_sp: DEFW 0
sp_probe: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
_spectrum_stats_undo: DEFS 4
regs: DEFS 8
depth_ref: DEFS {DEPTH_CALLS}
depth_asm: DEFS {DEPTH_CALLS}
depth_max: DEFS 64
depth_kind: DEFS 4
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{IMAGE_DEFS}log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


# --- Cases -------------------------------------------------------------------


class Background:
    """Deterministic filler for the bytes a case does not choose."""

    def __init__(self, state: int) -> None:
        self.state = state

    def byte(self) -> int:
        self.state = (self.state * 0x6255 + 0x3619) & 0xFFFF
        return self.state >> 8


def fill(base: int, length: int, cap: int) -> bytes:
    text = bytes(base + i for i in range(length)) + b"\0"
    return text + bytes(0xE0 + i for i in range(cap - len(text)))


def record(
    bg: Background,
    kind: int,
    fields,
    results,
    flip=None,
    *,
    event: int = 0x19,
    period: int = 0x3F,
    incoming: int = 0,
    display: int = 0,
    clears: int = 0,
    lengths=(3, 4, 5, 6),
) -> bytes:
    data = bytearray(bg.byte() for _ in range(IMAGE_SIZE))
    for at, value, size in fields:
        data[at : at + size] = value.to_bytes(size, "little")
    queue = OFFSET["queue"]
    assert len(results) <= QUEUE_SIZE
    data[queue : queue + QUEUE_SIZE] = bytes(results) + bytes(
        [0x5A] * (QUEUE_SIZE - len(results))
    )
    mut = OFFSET["mut"]
    data[mut : mut + 2 * MUT_CALLS] = bytes([0xFF] * (2 * MUT_CALLS))
    if flip is not None:
        call, at, mask = flip
        data[mut + 2 * call] = at
        data[mut + 2 * call + 1] = mask
    data[OFFSET["p_kind"]] = kind
    data[OFFSET["p_event"]] = event
    data[OFFSET["p_period"]] = period
    data[OFFSET["p_u16"] : OFFSET["p_u16"] + 2] = incoming.to_bytes(2, "little")
    data[OFFSET["p_display"]] = display
    data[OFFSET["p_clears"]] = clears
    ply, move_len, notation, san = lengths
    for label, text in (
        ("fill_ply", fill(0x31, ply, 6)),
        ("fill_move", fill(0x61, move_len, 6)),
        ("fill_notation", fill(0x41, notation, 8)),
        ("fill_san", fill(0x4B, san, 12)),
    ):
        data[OFFSET[label] : OFFSET[label] + len(text)] = text
    return bytes(data)


def b(at: int, value: int):
    return (at, value, 1)


def w(at: int, value: int):
    return (at, value, 2)


def idle(polls=None, wait=None, count=None, kind=None, control=None, pending=None):
    fields = []
    for at, value, make in (
        (ST + 22, polls, b),
        (SCHED + 2, wait, b),
        (SCHED + 3, count, b),
        (SCHED + 6, kind, b),
        (ST + 14, control, b),
        (ST + 2, pending, w),
    ):
        if value is not None:
            fields.append(make(at, value))
    return fields


def move(game=5, control=0, takeback=0, confirm=0, over=0, active=1, pending=0, turn=0):
    return [
        w(ST, game),
        w(ST + 2, pending),
        w(ST + 4, takeback),
        b(ST + 11, active),
        b(ST + 12, over),
        b(ST + 14, control),
        b(CONF, confirm),
        b(TURN, turn),
    ]


# (name, kind, fields, results, keyword arguments) of one case per path.
def idle_specs():
    out = []
    for polls, period, presence in product((0, 1, 0x80), (0x3F, 0, 0xFF), (0, 1, 0x80)):
        out.append(
            (
                f"idle reset p{polls} w{period} r{presence}",
                0,
                idle(polls=polls),
                (0, presence),
                {"period": period},
            )
        )
    for retry, wait, presence in product((1, 0x80), (2, 0xFF), (0, 1)):
        out.append(
            (
                f"idle wait {wait} r{retry} {presence}",
                0,
                idle(wait=wait),
                (retry, presence),
                {},
            )
        )
    for retry, wait, count, kind in product(
        (1, 0x80), (0, 1), (5, 6, 0xFF), (0, 1, 2, 3, 0x80, 0xFF)
    ):
        out.append(
            (
                f"idle give-up w{wait} c{count} k{kind} r{retry}",
                0,
                idle(wait=wait, count=count, kind=kind),
                (retry, (count + kind) & 1),
                {"period": 0xFF if kind & 1 else 0x3F},
            )
        )
    for wait, count, (sent, link), control, pending in product(
        (0, 1),
        (0, 4),
        ((0, 1), (0x80, 0), (0x80, 0x80)),
        (0, 0x7F, 0x80, 0xFF),
        (0, 1, 0x100),
    ):
        out.append(
            (
                f"idle send w{wait} c{count} s{sent} t{link} cp{control} pl{pending}",
                0,
                idle(wait=wait, count=count, control=control, pending=pending),
                (1, sent, link, 1),
                {"period": 0x3F if control & 1 else 0xC0},
            )
        )
    return out


def move_specs():
    out = []
    for event in (0x18, 0x1A, 0x00, 0x99, 0x59, 0xFF):
        out.append((f"move event {event:02x}", 1, move(), (1, 1), {"event": event}))
    for game in (5, 0):
        out.append(
            (f"move unparsed g{game}", 1, move(game=game), (0, 1), {"incoming": 6})
        )
    for parse, nack, link in product((1, 0x80), (0, 1), (0, 1, 0x80)):
        out.append(
            (
                f"move ply 0 p{parse} n{nack} t{link}",
                1,
                move(),
                (parse, nack, link),
                {"incoming": 0},
            )
        )
    for (game, incoming), ack, link in product(
        (
            (5, 1),
            (5, 4),
            (5, 5),
            (0x100, 0xFF),
            (0x1FF, 0x100),
            (0xFFFF, 0xFFFF),
            (0xFFFF, 1),
        ),
        (0, 1),
        (0, 1, 0x80),
    ):
        out.append(
            (
                f"move old g{game} i{incoming} a{ack} t{link}",
                1,
                move(game=game),
                (1, ack, link),
                {"incoming": incoming},
            )
        )
    for control, takeback, confirm, reply in product(
        (0, 1, 0x7F, 0x80, 0x83, 0xFF), (0, 1, 0x100), (0, 1, 0x80), (0, 1)
    ):
        out.append(
            (
                f"move busy cp{control} tb{takeback} cf{confirm} r{reply}",
                1,
                move(control=control, takeback=takeback, confirm=confirm, over=1),
                (1, reply, reply),
                {"incoming": 6},
            )
        )
    for over, active, (nack, link) in product(
        (0, 1, 0x80), (0, 1, 0x80), ((1, 1), (0, 1), (1, 0))
    ):
        out.append(
            (
                f"move over {over} active {active} n{nack} t{link}",
                1,
                move(over=over, active=active, turn=1),
                (1, nack, link),
                {"incoming": 6},
            )
        )
    for pending, same, clears, turn in product(
        (6, 5, 9, 0xFFFF, 0x0106), (0, 1), (0, 1), (0, 1)
    ):
        out.append(
            (
                f"move pending {pending} s{same} c{clears} t{turn}",
                1,
                move(pending=pending, turn=turn),
                (1, same, 1, 1, 1, 1, 1, 1),
                {"incoming": 6, "clears": clears},
            )
        )
    for pending, same in product((0x100, 0xFF), (0, 1)):
        out.append(
            (
                f"move pending {pending} at 0xff s{same}",
                1,
                move(game=0xFF, pending=pending),
                (1, same, 0, 1, 0x80, 1, 1, 1),
                {"incoming": 0x100, "clears": 1},
            )
        )
    for turn, (nack, link) in product((1, 0x80), ((1, 1), (0, 0))):
        out.append(
            (
                f"move turn {turn} n{nack} t{link}",
                1,
                move(turn=turn),
                (1, nack, link),
                {"incoming": 6},
            )
        )
    for (game, incoming), ply, reply in product(
        ((5, 7), (5, 0x105), (5, 0xFFFF), (0xFF, 0x101), (0, 2)),
        (0, 1, 3, 5),
        (0, 1, 0x80),
    ):
        out.append(
            (
                f"move sync g{game} i{incoming} l{ply} r{reply}",
                1,
                move(game=game),
                (1, reply),
                {"incoming": incoming, "lengths": (ply, 4, 5, 6)},
            )
        )
    for (game, incoming), (nack, link) in product(
        ((5, 6), (0xFF, 0x100), (0xFFFE, 0xFFFF), (0, 1)),
        ((1, 1), (0, 1), (1, 0), (0, 0)),
    ):
        out.append(
            (
                f"move illegal g{game} n{nack} t{link}",
                1,
                move(game=game),
                (1, 0, nack, link),
                {"incoming": incoming},
            )
        )
    index = 0
    for (game, incoming), (ready, display), applied in product(
        ((5, 6), (0xFF, 0x100), (0xFFFE, 0xFFFF), (0, 1)),
        ((0, 0), (0, 1), (0, 2), (1, 0), (0x80, 0)),
        (1, 0x80, 0),
    ):
        tails = ((1, 1), (0, 1), (1, 0)) if applied else ((1, 1), (0, 0))
        for ack, link in tails:
            index += 1
            legal = 1 if index & 1 else 0x80
            out.append(
                (
                    f"move apply g{game} r{ready} d{display} a{applied} {ack}/{link}",
                    1,
                    move(game=game),
                    (1, legal, ready, applied, ack, link),
                    {
                        "incoming": incoming,
                        "display": display,
                        "lengths": (index % 6, 5, index % 8, (0, 5, 11)[index % 3]),
                    },
                )
            )
    return out


# One case per path, then a flip after each call of every variable below.
FLIP_PATHS = (
    ("idle reset", 0, idle(polls=1), (0, 1), {}),
    ("idle wait", 0, idle(wait=2), (1, 1), {}),
    ("idle send", 0, idle(wait=1, count=0, control=0x80, pending=0), (1, 1, 1, 1), {}),
    ("idle give-up", 0, idle(wait=1, count=5, kind=0), (1, 1), {}),
    ("idle give-up reset", 0, idle(wait=0, count=5, kind=1), (1, 1), {}),
    ("move ack", 1, move(), (1, 1, 1), {"incoming": 5}),
    ("move ply 0", 1, move(), (1, 1, 1), {"incoming": 0}),
    ("move busy control", 1, move(control=1), (1, 1), {"incoming": 6}),
    ("move busy confirm", 1, move(confirm=1), (1, 1), {"incoming": 6}),
    ("move over", 1, move(over=1), (1, 1, 1), {"incoming": 6}),
    ("move idle game", 1, move(active=0), (1, 1, 1), {"incoming": 6}),
    ("move pending busy", 1, move(pending=6), (1, 1, 1), {"incoming": 6}),
    ("move pending wait", 1, move(pending=6), (1, 0, 1, 1), {"incoming": 6}),
    (
        "move pending applied",
        1,
        move(pending=5),
        (1, 1, 1, 1, 1, 1, 1),
        {"incoming": 6, "clears": 1},
    ),
    ("move turn", 1, move(turn=1), (1, 1, 1), {"incoming": 6}),
    ("move sync", 1, move(), (1, 1), {"incoming": 7}),
    ("move illegal", 1, move(), (1, 0, 1, 1), {"incoming": 6}),
    ("move ready", 1, move(), (1, 1, 1, 1, 1, 1), {"incoming": 6}),
    ("move display", 1, move(), (1, 1, 0, 1, 1, 1), {"incoming": 6, "display": 1}),
    ("move apply failed", 1, move(), (1, 1, 1, 0, 1, 1), {"incoming": 6}),
)
FLIPS = (
    (ST, 1),
    (ST + 1, 1),
    (ST + 2, 1),
    (ST + 3, 1),
    (ST + 4, 1),
    (ST + 11, 1),
    (ST + 12, 1),
    (ST + 14, 0x80),
    (ST + 14, 1),
    (ST + 16, 1),
    (ST + 22, 1),
    (CONF, 1),
    (TURN, 1),
    (SCHED + 2, 1),
    (SCHED + 3, 1),
    (SCHED + 6, 1),
    (PAYLOAD, 1),
    (PAYLOAD + 9, 1),
)
FLIP_CALLS = {0: 4, 1: 14}


def base_cases() -> list[tuple[str, bytes]]:
    bg = Background(0x2F1D)
    return [
        (name, record(bg, kind, fields, results, **kw))
        for name, kind, fields, results, kw in idle_specs() + move_specs()
    ]


def flip_cases() -> list[tuple[str, bytes]]:
    bg, out = Background(0x51C7), []
    for name, kind, fields, results, kw in FLIP_PATHS:
        for call, (at, mask) in product(range(FLIP_CALLS[kind]), FLIPS):
            out.append(
                (
                    f"{name} flip {at}^{mask:02x} after call {call}",
                    record(bg, kind, fields, results, (call, at, mask), **kw),
                )
            )
    return out


# --- Mutants -----------------------------------------------------------------

# (description, pattern, replacement) on SDCC's tab-separated text of the
# ASM; each pattern must match once and each mutant must fail some case.
MUTANTS = (
    ("replay decay skipped", r"(jr\s+z,session_lp_decayed\s+)dec\s+\(hl\)", r"\1nop"),
    ("retry limit 4", r"(cp\s+)5(\s+jr\s+c,session_lp_send)", r"\g<1>4\2"),
    ("retry count kept", r"(jr\s+nz,session_lp_retry\s+)ld\s+\(hl\),a", r"\1nop"),
    (
        "draw wait as 7",
        r"(add\s+a,)2(\s+ld\s+\(_netchesszx_session_state\+14\),a)",
        r"\g<1>3\2",
    ),
    (
        "give-up returns 1",
        r"(call\s+_handle_opponent_disconnected\s+ld\s+l,)0",
        r"\g<1>1",
    ),
    ("cancel always counts", r"(rlca\s+)jr\s+nc,(session_lp_count)", r"\1jr\t\2"),
    (
        "failed send continues",
        r"(or\s+a\s+)ret\s+z(\s+ld\s+a,\(_netchesszx_session_state\+14\))",
        r"\1nop\2",
    ),
    ("MOVE as 0x1a", r"(sub\s+)0x19\b", r"\g<1>0x1a"),
    ("ack branch flipped", r"jp\s+nc,(session_mv_ack)", r"jp\tc,\1"),
    (
        "confirmation ignored",
        r"(ld\s+a,\(_confirm_action\)\s+or\s+a\s+)jr\s+nz,session_mv_busy_quiet",
        r"\1nop",
    ),
    ("not started as opponent turn", r"(ld\s+hl,)0x0107\b", r"\g<1>0x0106"),
    (
        "pending successor always applies",
        r"(sbc\s+hl,de\s+)jr\s+nz,(session_mv_pending)",
        r"\1nop",
    ),
    (
        "streq result ignored",
        r"(call\s+_spectrum_streq\s+ld\s+a,l\s+or\s+a\s+)jr\s+nz,session_mv_busy",
        r"\1nop",
    ),
    ("SYNC one byte early", r"(ldir\s+)inc\s+de\s+(inc\s+de)", r"\1\2"),
    (
        "EXIT as UNHANDLED",
        r"(ld\s+a,1\s+jr\s+nz,session_mv_free\s+)inc\s+a",
        r"\1dec\ta",
    ),
    (
        "busy reply control 1",
        r"(session_mv_busy_quiet:\s+)xor\s+a(\s+push\s+af)",
        r"\1ld\ta,1\2",
    ),
    (
        "ready flag set without SAN",
        r"(call\s+_move_display_text\s+pop\s+af\s+pop\s+af\s+)xor\s+a",
        r"\1ld\ta,1",
    ),
    ("ply not committed", r"ld\s+\(_netchesszx_session_state\),hl\s+", ""),
    ("next turn flag 0", r"(ld\s+h,)1(\s+ld\s+l,d)", r"\g<1>0\2"),
    # Same behaviour, 6 bytes deeper: only the per-call stack check fails.
    (
        "SYNC notice 6 bytes deeper",
        r"(session_mv_sync:\s+)(call\s+_notify_move_rejected)",
        r"\1push\tix\n\tpush\tix\n\tpush\tix\n\t\2\n\tpop\tix\n\tpop\tix\n\tpop\tix",
    ),
    ("frame freed short", r"(session_mv_free:\s+ld\s+hl,)34\b", r"\g<1>32"),
)


# --- Runs --------------------------------------------------------------------


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    """The two entries' ASM; the C reference keeps its string literals."""
    tmp.mkdir()
    body = compile_functions(
        SOURCE,
        ENTRIES,
        defines + APP_DEFINES + (f"-DSESSION_LOOP_ASM={native}",),
        tmp,
    )
    if native:
        assert "session_lp_" in body and "session_mv_" in body, "no ASM path"
        return body
    assert "session_lp_" not in body and "session_mv_" not in body
    for entry, reference in zip(ENTRIES, REFERENCES):
        body = body.replace(f"_{entry}:", f"_{reference}:")
    return body


def run_cases(label: str, vector: Vector, inputs, depth=None, cover=None) -> None:
    for start in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[start : start + BATCH_SIZE]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(record for _, record in batch))

        ram = vector.run(seed, counter=600_000_000)
        index = ram.byte("case_index")
        mismatch = ram.byte("mismatch")
        if mismatch:
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            raise AssertionError(
                (
                    label,
                    batch[index][0],
                    {1: "log", 2: "abi", 3: "deeper stack", 4: "log overflow"}[
                        mismatch
                    ],
                    ram.data("depth_ref", DEPTH_CALLS).hex(),
                    ram.data("depth_asm", DEPTH_CALLS).hex(),
                    ram.data("log_ref", min(ref_len, LOG_SIZE)).hex(),
                    ram.data("log_asm", min(asm_len, LOG_SIZE)).hex(),
                )
            )
        assert index == len(batch), (label, start, index)
        if depth is not None:
            for i, value in enumerate(ram.data("depth_kind", 4)):
                depth[i] = max(depth[i], value)
        if cover is not None:
            for i, value in enumerate(ram.data("cover", COVER_SIZE)):
                cover[i] |= value


def vector_text(cover: bool, native: str, reference: str) -> str:
    return (
        harness(cover) + stubs() + native + "loop_native_end:\n" + reference + helpers()
    )


def names_for(defines: tuple[str, ...]) -> list[str]:
    return [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]


def split_idle(body: str, second: str) -> str:
    return body.split(f"_{second}:\n", 1)[0]


TIMED_DEFS = (
    "_netchesszx_session_state: DEFS 25\nsched_buf: DEFS 7\n"
    "t_retry: DEFB 0\ntrapped: DEFB 0\n"
)
TICKS = f"""
SECTION code_user
measure_ref:
    ld hl,_{REFERENCES[0]}
    jr measure_run
measure_asm:
    ld hl,_{ENTRIES[0]}
measure_run:
    ld (measure_call+1),hl
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld a,0x3f
    push af
    inc sp
    ld hl,sched_buf
    push hl
measure_call:
    call 0
measure_done:
    jp measure_done

_local_retry_pending:
    ld a,(t_retry)
    ld l,a
    ret
_retry_pending_outgoing:
    ld l,1
    ret
_tcp_required:
    ret
_session_presence_reannounce:
    ld l,1
    ret
_session_mqtt_failure_cleanup:
_handle_opponent_disconnected:
    ld a,1
    ld (trapped),a
    jp measure_done
{TIMED_DEFS}"""
# (label, answer_replay_polls, local_retry_pending, wait, count)
TIMINGS = (
    ("common", 0, 0, 9, 2),
    ("common with replay decay", 2, 0, 9, 2),
    ("retry wait", 0, 1, 3, 0),
    ("retry resend", 0, 1, 1, 0),
)


def idle_ticks(
    vector: Vector, entry: str, polls: int, retry: int, wait: int, count: int
) -> int:
    image = bytearray(vector.original)
    state = vector.address("_netchesszx_session_state") - 0x8000
    image[state : state + 25] = bytes(25)
    image[state + 22] = polls
    sched = vector.address("sched_buf") - 0x8000
    image[sched : sched + 7] = bytes((0, 0, wait, count, 0, 0, 0))
    image[vector.address("t_retry") - 0x8000] = retry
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
            "1000000",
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
    memory = ram.read_bytes()
    assert memory[vector.address("trapped")] == 0, (entry, polls, retry, wait, count)
    assert memory[vector.address("_netchesszx_session_state") + 22] == max(polls - 1, 0)
    return int(match.group(1))


def run_target(label, defines, native, reference, cases, base, tmp: Path) -> dict:
    names = names_for(defines)
    vector = Vector(tmp, "loop", vector_text(False, native, reference), names)
    assert len(vector.original) < 0x7000, "vector overlaps the stack"
    depth = bytearray(4)
    run_cases(label, vector, cases, depth=depth)
    idle_size = vector.address(f"_{ENTRIES[1]}") - vector.address(f"_{ENTRIES[0]}")
    move_size = vector.address("loop_native_end") - vector.address(f"_{ENTRIES[1]}")

    native_cover, native_live, free = instrument(native, 0)
    reference_cover, reference_live, _ = instrument(reference, free)
    cover_vector = Vector(
        tmp, "loop_cover", vector_text(True, native_cover, reference_cover), names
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

    timer = Vector(
        tmp,
        "loop_ticks",
        TICKS
        + split_idle(native, ENTRIES[1])
        + split_idle(reference, REFERENCES[1])
        + helpers(),
        names,
    )
    ticks = {
        name: (
            idle_ticks(timer, "measure_ref", *setup),
            idle_ticks(timer, "measure_asm", *setup),
        )
        for name, *setup in TIMINGS
    }
    for name in ("common", "common with replay decay"):
        c_ticks, asm_ticks = ticks[name]
        assert asm_ticks <= c_ticks, (label, name, c_ticks, asm_ticks)
    print(
        f"Session loop C/ASM passed ({label}, {len(cases)} cases; ASM idle {idle_size} B, "
        f"move {move_size} B; deepest stack C/ASM idle {depth[0]}/{depth[2]}, "
        f"move {depth[1]}/{depth[3]}; idle T C/ASM "
        + ", ".join(f"{name} {c}/{a}" for name, (c, a) in ticks.items())
        + f"; {len(native_live)} ASM and {len(reference_live)} C branch markers reached)"
    )
    return ticks


def run_mutant(job) -> tuple[str, str, bool]:
    label, defines, native, reference, cases, tmp, index = job
    description, pattern, replacement = MUTANTS[index]
    mutated, count = re.subn(pattern, replacement, native)
    assert count == 1, ("mutant pattern must match once", description, label, count)
    work = tmp / f"mutant{index}"
    work.mkdir()
    # A mutant that does not assemble is an error here, not a catch.
    vector = Vector(
        work, "mutant", vector_text(False, mutated, reference), names_for(defines)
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
    with tempfile.TemporaryDirectory(prefix="c2asm_loop_") as name:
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
        common = []
        for index, (label, defines) in enumerate(targets):
            work = root / f"run{index}"
            work.mkdir()
            ticks = run_target(
                label, defines, bodies[label, 1], bodies[label, 0], cases, base, work
            )
            common.append(ticks["common"])
        mutant_jobs = [
            (
                label,
                defines,
                bodies[label, 1],
                bodies[label, 0],
                cases,
                root / f"m{t}",
                index,
            )
            for t, (label, defines) in enumerate(targets)
            for index in range(len(MUTANTS))
        ]
        for t in range(len(targets)):
            (root / f"m{t}").mkdir()
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(run_mutant, mutant_jobs))
    survivors = [
        (label, description) for label, description, caught in outcomes if not caught
    ]
    assert not survivors, ("mutants survived", survivors)
    timing = "/".join(f"{c}/{a}" for c, a in sorted(set(common)))
    print(
        f"[OK] session loop: ASM = C on {len(cases)} cases x {len(targets)} targets, "
        f"stack no deeper, idle T {timing}, {len(MUTANTS)} mutants caught"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
