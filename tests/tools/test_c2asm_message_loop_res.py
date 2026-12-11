#!/usr/bin/env python3
"""Compare game_message_loop()'s C and ASM opcodes.

game_message_loop() is compiled twice from app.c with the production
resident flags: once as the hand-written ASM (spectrum/app/message_loop_asm.inc,
APP_LOOP_ASM=1) with the session_fact_* entries it reads session state
through, and once as its C reference (APP_LOOP_ASM=0). Both run under one
harness. The fact entries are the real code; every other callee is a stub
that logs, in call order, its arguments and a snapshot of every variable the
loop reads or writes, then returns a scripted result with the other
registers and flags scrambled; stack arguments the caller pops are
overwritten after logging. Scripted results come from one queue padded with
zeros, so every case ends: a pass past the script reads key result 0 and
leaves through handle_opponent_disconnected().

The schedule, ping and poll result are frame locals at different addresses
in the two versions. The stub that first sees one registers it and logs
whether it lies in the frame under test; a later pointer logs as the buffer
it names, and every snapshot after registration carries the buffers' bytes.
The deadline and idle stubs perturb the schedule and the ping stubs refill
the ping, so a skipped or moved local write shows up in the next snapshot.
After the k-th call a scripted variable may flip, so a read or write moved
across a call shows up as a different log. A case passes when both logs,
the final variables, the queue use, SP, IX and IY match, and when at every
call the ASM keeps no more stack below its caller than the C.

The cases cover every branch of both versions on both targets, multi-pass
scripts that end at each exit, and one flip per call and variable on
representative paths. A second pass runs the base cases on copies of both
bodies with a marker after each label and each conditional branch; every
marker must be reached. One idle pass is timed with z88dk-ticks as the
difference between runs of two and one passes, less the timing stubs' own
instructions (call and return stay in): the ASM may not be slower than the
C. Last, seeded mutants of the ASM must each fail some case.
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
ENTRY = "game_message_loop"
FACTS = "session_app_facts"
REFERENCE = "message_loop_reference"
# Production app.c defines outside c2asm_vectors.RESIDENT_FLAGS; the key
# handler stays C so this vector depends only on its own ASM.
APP_DEFINES = (
    "-DNETCHESSZX_PORT=5000",
    "-DNETCHESSZX_MQTT_HOST_TOKEN=broker.hivemq.com",
    "-DNETCHESSZX_MQTT_PORT=1883",
    "-DNETCHESSZX_MQTT_CODE_TOKEN=NC0000",
)

# Variables the loop or its fact entries read or write, then the scripted
# case parameters; one case record is this image, copied before each run.
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_netchesszx_transport", 1),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_netchesszx_host_color_ready", 1),
    ("_netchesszx_local_color", 1),
    ("_netchesszx_session_role", 1),
    ("_setup_restart_requested", 1),
    ("_net_uart_direct_idle_ticks", 1),
)
QUEUE_SIZE = 64
QUEUE_PAD = 8
MUT_ENTRIES = 4
PARAMS = (("queue", QUEUE_SIZE), ("mut", 3 * MUT_ENTRIES))
IMAGE = VARIABLES + PARAMS
OFFSET = {}
_at = 0
for _name, _size in IMAGE:
    OFFSET[_name] = _at
    _at += _size
IMAGE_SIZE = _at
VARS_SIZE = sum(size for _, size in VARIABLES)
ST = OFFSET["_netchesszx_session_state"]
TRANSPORT = OFFSET["_netchesszx_transport"]
PEER = OFFSET["_netchesszx_session_peer_ready_state"]
READY = OFFSET["_netchesszx_host_color_ready"]
COLOR = OFFSET["_netchesszx_local_color"]
RESTART = OFFSET["_setup_restart_requested"]
IDLE_TICKS = OFFSET["_net_uart_direct_idle_ticks"]
BATCH_SIZE = 50
LOG_SIZE = 6144
COVER_SIZE = 1024
MAX_CALLS = 120
PAYLOAD_SIZE = 49

PROLOGUE = "    ld (sp_probe),sp\n    push hl\n    ld a,{index}\n    call stub_enter\n    pop hl\n"
Q = "    call log_vars\n    call mutate\n    jp stub_queue\n"
V = "    call log_vars\n    call mutate\n    jp scramble\n"
LOG_L = "    ld a,l\n    call log_a\n"

# (label, body after the shared prologue). Q returns the next queued L, V
# scrambled registers; the rest return their scripted value inline. Buffer
# kinds for reg_buf: 0 schedule, 1 ping, 2 poll result.
STUBS = (
    (
        "_spectrum_net_payload_scratch",
        "    call log_vars\n    call mutate\n    call scramble\n"
        "    ld hl,payload_buf\n    ret\n",
    ),
    ("_spectrum_gui_side_panels_visible", Q),
    ("_spectrum_gui_restore_side_panels", V),
    ("_reset_board_moves_chat", V),
    ("_clear_disconnected_session_state", V),
    ("_spectrum_gui_set_board_view", LOG_L + V),
    ("_spectrum_gui_set_connected", LOG_L + V),
    ("_status_show_endpoint", V),
    ("_spectrum_gui_notify_msg", "    call log_hl\n" + V),
    ("_local_controls_reset", LOG_L + V),
    (
        "_netchesszx_session_ping_reset",
        "    ld a,1\n    call reg_buf\n    call fill_ping\n" + V,
    ),
    ("_session_begin_link", Q),
    ("_spectrum_gui_tick", V),
    ("_spectrum_journal_notify", V),
    ("_recovery_notify", V),
    (
        "_session_deadline_step",
        "    xor a\n    call reg_buf\n    call log_vars\n    call bump_sched\n"
        "    call mutate\n    jp stub_queue\n",
    ),
    ("_session_expire_decision", LOG_L + Q),
    (
        "_spectrum_input_poll_event",
        "    call log_vars\n    call mutate\n    call scramble\n"
        "    ld hl,key_seq\n    inc (hl)\n    ld l,(hl)\n    ret\n",
    ),
    (
        "_process_local_key",
        """    ld a,l
    call log_a
    call log_vars
    call queue_next
    ld (key_result),a
    call queue_next
    or a
    jr z,key_restart_kept
    ld (_setup_restart_requested),a
key_restart_kept:
    call mutate
    call scramble
    ld a,(key_result)
    ld l,a
    ld h,b
    ret
""",
    ),
    (
        "_netchesszx_session_poll",
        """    call args_at
    call arg_word_hl
    ld a,1
    call reg_buf
    call arg_word
    call arg_byte
    call arg_word_hl
    ld (poll_at),hl
    ld a,2
    call reg_buf
    ld b,7
    call clobber
    call queue_next
    ld (poll_status),a
    ld hl,(poll_at)
    call queue_next
    ld (hl),a
    inc hl
    call queue_next
    ld (hl),a
    call log_vars
    call mutate
    call scramble
    ld a,(poll_status)
    ld l,a
    ld h,b
    ret
""",
    ),
    ("_handle_opponent_disconnected", V),
    (
        "_session_idle_step",
        """    call args_at
    call arg_word_hl
    xor a
    call reg_buf
    call arg_byte
    ld b,3
    call clobber
    call log_vars
    call bump_sched
    call mutate
    jp stub_queue
""",
    ),
    ("_session_begin_event", LOG_L + V),
    (
        "_session_presence_handle_event",
        "    call args_at\n    call arg_byte\n    call arg_word\n    call arg_byte\n"
        "    ld b,4\n    call clobber\n" + Q,
    ),
    (
        "_session_presence_reset_ping",
        "    call args_at\n    call arg_byte\n    call arg_word_hl\n    ld a,1\n"
        "    call reg_buf\n    ld b,3\n    call clobber\n    call fill_ping\n" + V,
    ),
    (
        "_session_control_handle_event",
        "    call args_at\n    call arg_byte\n    call arg_word\n    ld b,3\n    call clobber\n"
        + Q,
    ),
    (
        "_session_move_event",
        "    call args_at\n    call arg_byte\n    call arg_word\n    call arg_word_hl\n"
        "    ld a,1\n    call reg_buf\n    ld b,5\n    call clobber\n" + Q,
    ),
    (
        "_netchess_proto_parse_chat",
        "    call args_at\n    call arg_word\n    call arg_word\n    call arg_byte\n"
        "    ld b,5\n    call clobber\n" + Q,
    ),
    (
        "_spectrum_gui_add_chat",
        "    call args_at\n    call arg_byte\n    call arg_word\n    ld b,3\n    call clobber\n"
        + V,
    ),
    (
        "_session_text_event",
        "    call args_at\n    call arg_byte\n    call arg_word\n    ld b,3\n    call clobber\n"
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
    ld de,{IMAGE_SIZE}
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
    add a,4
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

; A = 0 C reference, 1 ASM. Seed the image, call the loop with scrambled
; registers and log the outcome.
run_case:
    ld (impl),a
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,regs
    ld b,6
    xor a
run_clear:
    ld (hl),a
    inc hl
    djnz run_clear
    ld (call_k),a
    ld a,0x40
    ld (fill_seq),a
    ld a,0x10
    ld (key_seq),a
    ld hl,0x1d2b
    ld (junk),hl
    ld a,(impl)
    or a
    ld hl,depth_ref
    ld de,_{REFERENCE}
    jr z,run_set
    ld hl,depth_asm
    ld de,_{ENTRY}
run_set:
    ld (depth_base),hl
    ld (entry_call+1),de
    ld (base_sp),sp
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

; More than {MAX_CALLS} stub calls: unwind to run_case and flag the case.
run_abort:
    ld sp,(base_sp)
    ld a,2
    ld (abi_bad),a
    ret

; A = stub index: log it; keep the stack below the caller (callee return
; address included) per call and the deepest per implementation.
stub_enter:
    call log_a
    push bc
    push de
    push hl
    ld hl,(run_sp)
    ld de,(sp_probe)
    or a
    sbc hl,de
    ld b,l
    ld hl,call_k
    ld a,(hl)
    cp {MAX_CALLS}
    jp nc,run_abort
    inc (hl)
    ld e,a
    ld d,0
    ld hl,(depth_base)
    add hl,de
    ld (hl),b
    ld a,(impl)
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

; The stub owns the first B argument bytes: overwrite them.
clobber:
    ld hl,(argbase)
clobber_loop:
    ld (hl),0xa5
    inc hl
    djnz clobber_loop
    ret

; HL = pointer to buffer A (0 schedule, 1 ping, 2 poll result). The first
; one seen is registered, logging 1 when it lies in the frame under test
; (above the stub arguments, below the loop return address), else 0. Then
; log which buffer HL names. Keeps HL.
reg_buf:
    push hl
    push de
    push bc
    ex de,hl
    add a,a
    ld c,a
    ld b,0
    ld hl,regs
    add hl,bc
    ld a,(hl)
    inc hl
    or (hl)
    jr nz,reg_buf_known
    ld (hl),d
    dec hl
    ld (hl),e
    ld hl,(sp_probe)
    inc hl
    inc hl
    ex de,hl
    push hl
    or a
    sbc hl,de
    pop de
    ld a,0
    jr c,reg_buf_log
    ld hl,(run_sp)
    dec hl
    dec hl
    or a
    sbc hl,de
    ld a,0
    jr c,reg_buf_log
    jr z,reg_buf_log
    inc a
reg_buf_log:
    call log_a
reg_buf_known:
    pop bc
    pop de
    pop hl
    jp log_named

; HL = pointer: a registered buffer logs its number (1 schedule, 2 ping,
; 3 poll result), any other pointer 0 and its address. Keeps HL.
log_named:
    push bc
    push de
    ex de,hl
    ld hl,regs
    ld b,3
    ld c,1
log_named_find:
    ld a,(hl)
    inc hl
    cp e
    jr nz,log_named_next
    ld a,(hl)
    cp d
    jr z,log_named_known
log_named_next:
    inc hl
    inc c
    djnz log_named_find
    xor a
    call log_a
    ex de,hl
    call log_hl
    jr log_named_done
log_named_known:
    ld a,c
    call log_a
    ex de,hl
log_named_done:
    pop de
    pop bc
    ret

; A ping reset or reply writes fresh bytes into the registered ping.
fill_ping:
    ld hl,(regs+2)
    ld a,(fill_seq)
    ld (hl),a
    inc hl
    xor 0x5a
    ld (hl),a
    inc hl
    add a,0x33
    ld (hl),a
    ld hl,fill_seq
    inc (hl)
    ret

; The deadline and idle steps move every schedule byte by a nonzero amount.
bump_sched:
    push bc
    ld hl,(regs)
    ld b,7
    ld c,0x35
bump_sched_loop:
    ld a,(hl)
    add a,c
    ld (hl),a
    inc hl
    ld a,c
    add a,0x23
    ld c,a
    djnz bump_sched_loop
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

; The variables, then the bytes of each registered buffer.
log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    ld hl,regs
    ld b,7
    call log_reg
    ld hl,regs+2
    ld b,3
    call log_reg
    ld hl,regs+4
    ld b,2
    call log_reg
    pop bc
    pop hl
    ret

log_reg:
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    or h
    ret z
    jp log_block

; XOR each scripted variable byte due after this call.
mutate:
    push hl
    push de
    push bc
    ld a,(call_k)
    dec a
    ld c,a
    ld hl,mut
    ld b,{MUT_ENTRIES}
mutate_loop:
    ld a,(hl)
    inc hl
    cp c
    jr nz,mutate_skip
    ld e,(hl)
    inc hl
    ld a,(hl)
    dec hl
    push hl
    ld d,0
    ld hl,vars
    add hl,de
    xor (hl)
    ld (hl),a
    pop hl
mutate_skip:
    inc hl
    inc hl
    djnz mutate_loop
    pop bc
    pop de
    pop hl
    ret

queue_next:
    push hl
    ld hl,(queue_ptr)
    ld a,(hl)
    inc hl
    ld (queue_ptr),hl
    pop hl
    ret

stub_queue:
    call queue_next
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

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
impl: DEFB 0
call_k: DEFB 0
fill_seq: DEFB 0
key_seq: DEFB 0
key_result: DEFB 0
poll_status: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
queue_ptr: DEFW 0
depth_base: DEFW 0
argp: DEFW 0
argbase: DEFW 0
poll_at: DEFW 0
junk: DEFW 0
base_sp: DEFW 0
run_sp: DEFW 0
sp_probe: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
regs: DEFS 6
depth_ref: DEFS {MAX_CALLS}
depth_asm: DEFS {MAX_CALLS}
depth_kind: DEFS 2
payload_buf: DEFS {PAYLOAD_SIZE}
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{IMAGE_DEFS}script: DEFS {IMAGE_SIZE * BATCH_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
"""


# --- Cases -------------------------------------------------------------------


class Background:
    """Deterministic filler for the bytes a case does not choose."""

    def __init__(self, state: int) -> None:
        self.state = state

    def byte(self) -> int:
        self.state = (self.state * 0x6255 + 0x3619) & 0xFFFF
        return self.state >> 8


def record(
    bg: Background,
    script,
    flips=(),
    *,
    transport: int = 1,
    peer: int = 0,
    ready: int = 1,
    color: int = 0,
    restart: int = 0,
    ticks: int = 90,
) -> bytes:
    data = bytearray(bg.byte() for _ in range(IMAGE_SIZE))
    for at, value in (
        (TRANSPORT, transport),
        (PEER, peer),
        (READY, ready),
        (COLOR, color),
        (RESTART, restart),
        (IDLE_TICKS, ticks),
    ):
        data[at] = value
    assert len(script) <= QUEUE_SIZE - QUEUE_PAD, len(script)
    queue = OFFSET["queue"]
    data[queue : queue + QUEUE_SIZE] = bytes(script) + bytes(QUEUE_SIZE - len(script))
    assert len(flips) <= MUT_ENTRIES
    entries = list(flips) + [(0xFE, 0, 0)] * (MUT_ENTRIES - len(flips))
    for call, at, _mask in entries:
        assert call == 0xFE or (call < MAX_CALLS and at < VARS_SIZE)
    mut = OFFSET["mut"]
    data[mut : mut + 3 * MUT_ENTRIES] = bytes(x for entry in entries for x in entry)
    return bytes(data)


# Queue bytes, in the order the stubs read them: panels visible and link
# result once, then per pass the deadline kind (+ expire result), the key
# result and restart request, the poll status, event and retained flag,
# then the idle result or the presence, control, move and chat results.
OPEN = [1, 1]


def step(
    kind=0, expire=1, key=1, restart=0, poll=0, event=0x40, retained=0x0D, tail=(1,)
) -> list[int]:
    out = [kind, expire] if kind else [0]
    if kind and not expire:
        return out
    out += [key, restart]
    if not key or restart:
        return out
    out += [poll, event, retained]
    if poll == 2:
        return out
    return out + list(tail)


def event(
    event=0x40, retained=0x0D, presence=0, control=None, move=None, chat=None, **kw
):
    tail = [x for x in (presence, control, move, chat) if x is not None]
    return step(poll=1, event=event, retained=retained, tail=tail, **kw)


CONTINUES = (
    ("idle", step()),
    ("expired", step(kind=3)),
    ("chat sent", step(key=2)),
    ("present", event(event=0x11, retained=1, presence=1)),
    ("control", event(event=0x12, control=1)),
    ("retry", event(event=0x13, control=4)),
    ("live", event(event=0x14, control=3)),
    ("moved", event(event=0x19, control=0, move=1)),
    ("chat", event(event=0x1B, retained=2, control=0, move=0, chat=1)),
    ("text", event(event=0x1D, control=5, move=0x80)),
)
EXITS = (
    ("expire fail", step(kind=1, expire=0)),
    ("key lost", step(key=0)),
    ("restart", step(restart=1)),
    ("chat sent restart", step(key=2, restart=1)),
    ("poll lost", step(poll=2)),
    ("idle stop", step(tail=(0,))),
    ("presence exit", event(presence=2)),
    ("control exit", event(control=2)),
    ("move exit", event(control=0, move=2)),
)


# (name, script, variables) of one case per path.
def base_specs():
    out = []
    for panels, ready, color in product((0, 1, 0x80), (0, 1, 0x80), (0, 1, 0x80, 0xFF)):
        out.append(
            (
                f"open panels {panels} ready {ready} colour {color}",
                [panels, 1] + step(),
                {"ready": ready, "color": color},
            )
        )
    for transport, ticks, link in product(
        (0, 1, 2, 0xFF), (90, 89, 91, 0, 0xFF), (0, 1, 0x80)
    ):
        script = [1, link] + (step() + step(tail=(0,)) if link else [])
        out.append(
            (
                f"link {link} transport {transport} ticks {ticks}",
                script,
                {"transport": transport, "ticks": ticks},
            )
        )
    for kind, expire, ticks in product((1, 2, 0x80, 0xFF), (0, 1, 0x80), (90, 0)):
        script = OPEN + step(kind=kind, expire=expire)
        if expire:
            script += step() + step(kind=kind ^ 3, expire=expire) + step(tail=(0,))
        out.append(
            (f"pending {kind} expire {expire} ticks {ticks}", script, {"ticks": ticks})
        )
    for key, restart in product((0, 1, 2, 3, 0x80, 0xFF), (0, 1, 0x80)):
        script = OPEN + step(key=key, restart=restart) + step(key=2) + step(key=key ^ 1)
        out.append((f"key {key} restart {restart}", script, {}))
    for key in (1, 2):
        out.append(
            (f"key {key} restart at entry", OPEN + step(key=key), {"restart": 1})
        )
    for poll, idle in product((0, 2, 3, 0x80, 0xFF), (0, 1, 0x80, 0xFF)):
        script = OPEN + step(poll=poll, tail=(idle,))
        if poll != 2 and idle:
            script += step(poll=poll ^ 0x10 if poll else 0, tail=(idle,)) + step(
                tail=(0,)
            )
        out.append((f"poll {poll} idle {idle}", script, {}))
    for presence, transport, peer in product(
        (0, 1, 2, 3, 4, 0x80, 0xFF), (0, 1, 2, 0xFF), (0, 1, 0x80)
    ):
        gate = transport == 1 or peer != 0
        control = 1 if gate and presence not in (1, 2) else None
        script = (
            OPEN
            + event(
                event=0x31, retained=presence ^ 0x5A, presence=presence, control=control
            )
            + step()
        )
        out.append(
            (
                f"presence {presence} transport {transport} peer {peer}",
                script,
                {"transport": transport, "peer": peer},
            )
        )
    for control, (transport, peer), retained in product(
        (0, 1, 2, 3, 4, 5, 0x80, 0xFF), ((1, 0), (0, 1), (2, 0x80)), (0, 0x13)
    ):
        move = None if control in (1, 2, 3, 4) else 1
        script = (
            OPEN
            + event(event=0x22, retained=retained, control=control, move=move)
            + step(kind=2)
            + step()
        )
        out.append(
            (
                f"control {control} transport {transport} retained {retained}",
                script,
                {"transport": transport, "peer": peer},
            )
        )
    for move, code in product((0, 1, 2, 3, 0x80), (0x1B, 0x1A, 0x1C, 0x9B, 0x00)):
        if move in (1, 2) or code != 0x1B:
            script = OPEN + event(event=code, control=0, move=move) + step()
            out.append((f"move {move} event {code:02x}", script, {}))
            continue
        for parse, color in product((0, 1, 0x80), (0, 1, 0x80)):
            script = OPEN + event(event=code, control=0, move=move, chat=parse) + step()
            out.append(
                (
                    f"chat move {move} parse {parse} colour {color}",
                    script,
                    {"color": color},
                )
            )
    for (exit_name, exit_step), shift in product(EXITS, range(len(CONTINUES))):
        names, script = [], list(OPEN)
        for i in (shift, shift + 3, shift + 7):
            name, part = CONTINUES[i % len(CONTINUES)]
            names.append(name)
            script += part
        out.append(
            (
                f"{', '.join(names)} then {exit_name}",
                script + exit_step,
                {"color": shift & 1},
            )
        )
    return out


def base_cases() -> list[tuple[str, bytes]]:
    bg = Background(0x2F1D)
    return [(name, record(bg, script, **kw)) for name, script, kw in base_specs()]


# Representative paths through every read of a flipped variable; each gets
# a flip of each variable below after each of its calls.
FLIP_PATHS = (
    (
        "white MQTT",
        OPEN
        + step(key=2)
        + event(presence=1)
        + event(event=0x1B, control=0, move=0, chat=1)
        + event(control=4)
        + event(control=3)
        + step(tail=(0,)),
        {"ready": 1, "color": 1},
    ),
    (
        "black direct",
        OPEN
        + step(kind=2)
        + event(control=1)
        + event(control=0, move=1)
        + event(event=0x1B, control=0, move=0, chat=1)
        + step()
        + event(presence=2),
        {"transport": 0, "peer": 1, "ready": 0x80, "color": 0},
    ),
    (
        "gate closed",
        OPEN + event(presence=0) + step() + step(key=0),
        {"transport": 2, "peer": 0, "ticks": 89},
    ),
)
FLIPS = (
    (ST, 1),
    (ST + 1, 0x80),
    (TRANSPORT, 1),
    (TRANSPORT, 0x80),
    (PEER, 1),
    (READY, 1),
    (COLOR, 1),
    (RESTART, 1),
    (IDLE_TICKS, 1),
)


def calls_on(vector: Vector, image: bytes) -> int:
    def seed(patch) -> None:
        patch("case_count", b"\x01")
        patch("script", image)

    ram = vector.run(seed, counter=50_000_000)
    assert ram.byte("mismatch") == 0 and ram.byte("case_index") == 1
    return ram.byte("call_k")


def flip_cases(vector: Vector) -> list[tuple[str, bytes]]:
    bg, out = Background(0x51C7), []
    for name, script, kw in FLIP_PATHS:
        calls = calls_on(vector, record(Background(1), script, **kw))
        for call, (at, mask) in product(range(calls), FLIPS):
            out.append(
                (
                    f"{name} flip {at}^{mask:02x} after call {call}",
                    record(bg, script, ((call, at, mask),), **kw),
                )
            )
    return out


# --- Mutants -----------------------------------------------------------------

# (description, pattern, replacement) on SDCC's tab-separated text of the
# ASM loop; each pattern must match once and each mutant must fail some case.
MUTANTS = (
    (
        "panels restored when visible",
        r"call\s+z,(_spectrum_gui_restore_side_panels)",
        r"call\tnz,\1",
    ),
    (
        "host colour gate skipped",
        r"(call\s+_session_fact_host_color_ready\s+)jr\s+z,app_ml_view_done",
        r"\1nop",
    ),
    ("board view flag 2", r"(jr\s+z,app_ml_view\s+ld\s+l,)1", r"\g<1>2"),
    (
        "connected code swapped",
        r"(dec\s+a\s+ld\s+l,)1(\s+jr\s+z,app_ml_link)",
        r"\g<1>2\2",
    ),
    ("waiting message wrong", r"ld\s+hl,0x0203", "ld\thl,0x0202"),
    (
        "controls reset with 1",
        r"(ld\s+l,)0(\s+call\s+_local_controls_reset)",
        r"\g<1>1\2",
    ),
    ("game ply not reset", r"ld\s+\(_netchesszx_session_state\),\s*hl", "nop"),
    (
        "link failure ignored",
        r"(call\s+_session_begin_link\s+)call\s+app_ml_tail",
        r"\1nop",
    ),
    (
        "schedule pointer off",
        r"(ld\s+hl,)7(\+\s*[01]\s+add\s+hl,sp\s+call\s+_session_deadline_step)",
        r"\g<1>6\2",
    ),
    (
        "kind expires unasked",
        r"(call\s+_session_deadline_step\s+inc\s+l\s+dec\s+l\s+)jr\s+z,app_ml_key",
        r"\1nop",
    ),
    (
        "expire failure continues",
        r"(call\s+_session_expire_decision\s+inc\s+l\s+dec\s+l\s+)jr\s+z,app_ml_stop",
        r"\1nop",
    ),
    (
        "decision kind kept",
        r"(inc\s+hl\s+inc\s+hl\s+inc\s+hl\s+)ld\s+\(hl\),a(\s+app_ml_key:)",
        r"\1nop\2",
    ),
    ("retry count kept", r"(inc\s+hl\s+xor\s+a\s+)ld\s+\(hl\),a(\s+ret)", r"\1nop\2"),
    ("chat-sent ping kept", r"(cp\s+2\s+)jr\s+nz,(app_ml_restart)", r"\1jr\t\2"),
    (
        "restart ignored",
        r"(ld\s+a,\(_setup_restart_requested\)\s+or\s+a\s+)jr\s+nz,app_ml_stop",
        r"\1nop",
    ),
    (
        "poll limit 47",
        r"(ld\s+a,)48(\s+push\s+af\s+inc\s+sp\s+push\s+ix\s+inc\s+hl)",
        r"\g<1>47\2",
    ),
    ("disconnect taken as idle", r"(dec\s+a\s+)jr\s+z,app_ml_lost", r"\1nop"),
    (
        "idle stop continues",
        r"(app_ml_tail:\s+inc\s+l\s+dec\s+l\s+)ret\s+nz",
        r"\1ret\tz",
    ),
    ("event replaced by retained", r"(pop\s+bc\s+)ld\s+b,c(\s+ld\s+a,l)", r"\1nop\2"),
    ("presence ping wrong", r"(app_ml_present:\s+ld\s+hl,)4", r"\g<1>2"),
    ("peer gate skipped", r"(call\s+_session_fact_peer\s+)ret\s+z", r"\1nop"),
    ("LIVE sent to move", r"(dec\s+a\s+)jr\s+z,app_ml_live", r"\1nop"),
    ("move ping wrong", r"(push\s+bc\s+ld\s+hl,)6(\s+add\s+hl,sp)", r"\g<1>4\2"),
    ("CHAT as 0x1c", r"(cp\s+)0x1b", r"\g<1>0x1c"),
    ("remote side inverted", r"ld\s+a,0x42", "ld\ta,0x57"),
    ("frame freed short", r"(app_ml_stop:\s+ld\s+hl,)14\+", r"\g<1>12+"),
    # Same behaviour, 2 bytes deeper: only the per-call stack check fails.
    (
        "begin_event 2 bytes deeper",
        r"(call\s+_session_begin_event)",
        r"push\tix\n\t\1\n\tpop\tix",
    ),
)


# --- Runs --------------------------------------------------------------------


def compile_variant(
    defines: tuple[str, ...], native: int, tmp: Path
) -> tuple[str, str]:
    """(loop, facts) of the ASM build, or (reference, "") of the C one."""
    tmp.mkdir()
    names = (ENTRY, FACTS) if native else (ENTRY,)
    body = compile_functions(
        SOURCE, names, defines + APP_DEFINES + (f"-DAPP_LOOP_ASM={native}",), tmp
    )
    if native:
        loop, facts = body.split(f"_{FACTS}:\n", 1)
        assert "app_ml_" in loop, "SDCC build did not take the ASM path"
        assert "_netchesszx_asm_" not in loop, "COPT helper call in the ASM loop"
        return loop, f"_{FACTS}:\n" + facts
    assert "app_ml_" not in body
    return body.replace(f"_{ENTRY}:", f"_{REFERENCE}:"), ""


def first_difference(a: bytes, b: bytes) -> int:
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return min(len(a), len(b))


def run_cases(label: str, vector: Vector, inputs, depth=None, cover=None) -> None:
    for start in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[start : start + BATCH_SIZE]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(image for _, image in batch))

        ram = vector.run(seed, counter=900_000_000)
        index = ram.byte("case_index")
        mismatch = ram.byte("mismatch")
        if mismatch:
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            want = ram.data("log_ref", min(ref_len, LOG_SIZE))
            got = ram.data("log_asm", min(asm_len, LOG_SIZE))
            at = first_difference(want, got)
            raise AssertionError(
                (
                    label,
                    batch[index][0],
                    {
                        1: "log",
                        3: "deeper stack",
                        4: "log overflow",
                        5: "abi",
                        6: "runaway",
                    }[mismatch],
                    f"first difference at log byte {at} of {len(want)}/{len(got)}",
                    want[max(at - 48, 0) : at + 16].hex(),
                    got[max(at - 48, 0) : at + 16].hex(),
                    ram.data("depth_ref", MAX_CALLS).hex(),
                    ram.data("depth_asm", MAX_CALLS).hex(),
                )
            )
        assert index == len(batch), (label, start, index)
        if depth is not None:
            for i, value in enumerate(ram.data("depth_kind", 2)):
                depth[i] = max(depth[i], value)
        if cover is not None:
            for i, value in enumerate(ram.data("cover", COVER_SIZE)):
                cover[i] |= value


def vector_text(cover: bool, loop: str, facts: str, reference: str) -> str:
    return (
        harness(cover)
        + stubs()
        + loop
        + "loop_native_end:\n"
        + facts
        + "facts_end:\n"
        + reference
        + "reference_end:\n"
        + helpers()
    )


def names_for(defines: tuple[str, ...]) -> list[str]:
    return [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]


# One idle pass: no pending kind, a plain key, poll status 0 and the idle
# step continuing. Callees the pass must not reach trap.
TIMED = f"""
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
measure_call:
    call 0
measure_done:
    jp measure_done

_spectrum_net_payload_scratch:
    ld hl,payload_buf
    ret
_spectrum_gui_side_panels_visible:
_session_begin_link:
_process_local_key:
    ld l,1
    ret
_session_deadline_step:
_netchesszx_session_poll:
    ld l,0
    ret
_session_idle_step:
    ld hl,t_passes
    dec (hl)
    ld l,(hl)
    ret
_reset_board_moves_chat:
_clear_disconnected_session_state:
_spectrum_gui_set_board_view:
_spectrum_gui_set_connected:
_status_show_endpoint:
_spectrum_gui_notify_msg:
_local_controls_reset:
_netchesszx_session_ping_reset:
_spectrum_gui_tick:
_spectrum_journal_notify:
_recovery_notify:
_spectrum_input_poll_event:
    ret
_spectrum_gui_restore_side_panels:
_session_expire_decision:
_handle_opponent_disconnected:
_session_begin_event:
_session_presence_handle_event:
_session_presence_reset_ping:
_session_control_handle_event:
_session_move_event:
_netchess_proto_parse_chat:
_spectrum_gui_add_chat:
_session_text_event:
    ld a,1
    ld (trapped),a
    jp measure_done
"""
TIMED_DEFS = (
    "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)
    + f"payload_buf: DEFS {PAYLOAD_SIZE}\nt_passes: DEFB 0\ntrapped: DEFB 0\n"
)
# The timing stubs' own instructions in one idle pass, their RET left in as
# call overhead: deadline, key and poll LD L,n (7 each); idle step LD HL,nn
# (10), DEC (HL) (11), LD L,(HL) (7).
STUB_BODY_T = 7 + 7 + 7 + 10 + 11 + 7


def run_ticks(vector: Vector, entry: str, passes: int) -> int:
    image = bytearray(vector.original)
    image[vector.address("t_passes") - 0x8000] = passes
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
    assert memory[vector.address("trapped")] == 0, (entry, passes)
    assert memory[vector.address("t_passes")] == 0, (entry, passes)
    return int(match.group(1))


def idle_pass_ticks(vector: Vector, entry: str) -> int:
    return run_ticks(vector, entry, 2) - run_ticks(vector, entry, 1) - STUB_BODY_T


def run_target(label, defines, loop, facts, reference, base, tmp: Path):
    names = names_for(defines)
    vector = Vector(tmp, "loop", vector_text(False, loop, facts, reference), names)
    assert len(vector.original) < 0x6000, "vector too close to the stack"
    cases = base + flip_cases(vector)
    depth = bytearray(2)
    run_cases(label, vector, cases, depth=depth)
    loop_size = vector.address("loop_native_end") - vector.address(f"_{ENTRY}")
    facts_size = vector.address("facts_end") - vector.address(f"_{FACTS}")
    reference_size = vector.address("reference_end") - vector.address(f"_{REFERENCE}")

    loop_cover, loop_live, free = instrument(loop, 0)
    reference_cover, reference_live, _ = instrument(reference, free)
    cover_vector = Vector(
        tmp, "loop_cover", vector_text(True, loop_cover, facts, reference_cover), names
    )
    hit = bytearray(COVER_SIZE)
    run_cases(label + " cover", cover_vector, base, cover=hit)
    missed_loop = [i for i in loop_live if not seen(hit, i)]
    missed_reference = [i for i in reference_live if not seen(hit, i)]
    assert not missed_loop, (
        label,
        "ASM markers missed",
        marker_lines(loop_cover, missed_loop),
    )
    assert not missed_reference, (
        label,
        "C markers missed",
        marker_lines(reference_cover, missed_reference),
    )

    timer = Vector(
        tmp,
        "loop_ticks",
        TIMED + loop + facts + reference + helpers() + TIMED_DEFS,
        names,
    )
    ticks = (
        idle_pass_ticks(timer, "measure_ref"),
        idle_pass_ticks(timer, "measure_asm"),
    )
    assert ticks[1] <= ticks[0], (label, "ASM idle pass slower", ticks)
    print(
        f"Message loop C/ASM passed ({label}, {len(cases)} cases; C {reference_size} B, "
        f"ASM {loop_size} B + facts {facts_size} B; deepest callee entry C/ASM "
        f"{depth[0]}/{depth[1]} B; idle pass T C/ASM {ticks[0]}/{ticks[1]}; "
        f"{len(loop_live)} ASM and {len(reference_live)} C branch markers reached)"
    )
    return cases, ticks


def run_mutant(job) -> tuple[str, str, bool]:
    label, defines, loop, facts, reference, cases, tmp, index = job
    description, pattern, replacement = MUTANTS[index]
    mutated, count = re.subn(pattern, replacement, loop)
    assert count == 1, ("mutant pattern must match once", description, label, count)
    work = tmp / f"mutant{index}"
    work.mkdir()
    # A mutant that does not assemble is an error here, not a catch.
    vector = Vector(
        work,
        "mutant",
        vector_text(False, mutated, facts, reference),
        names_for(defines),
    )
    try:
        run_cases(label, vector, cases)
    except AssertionError:
        return label, description, True
    return label, description, False


def main() -> int:
    base = base_cases()
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    # app.c takes minutes per compile: build the four variants together.
    with tempfile.TemporaryDirectory(prefix="c2asm_message_loop_") as name:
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
        runs = {}
        for index, (label, defines) in enumerate(targets):
            work = root / f"run{index}"
            work.mkdir()
            loop, facts = bodies[label, 1]
            reference, _ = bodies[label, 0]
            runs[label] = run_target(label, defines, loop, facts, reference, base, work)
        mutant_jobs = []
        for t, (label, defines) in enumerate(targets):
            (root / f"m{t}").mkdir()
            loop, facts = bodies[label, 1]
            reference, _ = bodies[label, 0]
            for index in range(len(MUTANTS)):
                mutant_jobs.append(
                    (
                        label,
                        defines,
                        loop,
                        facts,
                        reference,
                        runs[label][0],
                        root / f"m{t}",
                        index,
                    )
                )
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(run_mutant, mutant_jobs))
    survivors = [
        (label, description) for label, description, caught in outcomes if not caught
    ]
    assert not survivors, ("mutants survived", survivors)
    counts = sorted({len(cases) for cases, _ in runs.values()})
    timing = ", ".join(f"{c}/{a} {label}" for label, (_, (c, a)) in runs.items())
    print(
        f"[OK] message loop: ASM = C on {'/'.join(map(str, counts))} cases x {len(targets)} "
        f"targets, stack no deeper, idle pass T {timing}, {len(MUTANTS)} mutants caught"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
