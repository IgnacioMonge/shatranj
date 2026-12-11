#!/usr/bin/env python3
"""Compare the resident Y/N confirmation handlers' C and ASM opcodes.

session_accept_confirm() and session_reject_confirm() are compiled twice
from app.c with the production resident flags: once as the hand-written ASM
(spectrum/session/confirm_asm.inc) and once as their C reference
(SESSION_CONFIRM_ASM=0). Both run under one
harness. Every callee is a stub that logs, in call order, its arguments
(strings by content), a snapshot of every variable the handlers read or
write, and then returns a scripted result with the other registers and flags
scrambled; stack arguments the caller pops are overwritten after logging.
After the k-th call one scripted variable may flip, so a read or write moved
across a call shows up as a different log. A case passes when both logs, the
result, the final variables, SP, IX and IY match.

The cases are exhaustive over each confirmation value, control_pending,
game_over and the scripted results, plus one flip per case on every path.
Every stub entry records the stack the handler keeps below its own return
address; per callee the ASM may not keep more than the C. A second pass runs
the base cases on copies of both bodies with a marker after each label and
each conditional branch (jr turned into jp so the markers fit); every marker
of both versions must be reached on both targets. Last, seeded mutants of the
ASM must each fail some case.
"""

from __future__ import annotations

import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_spectrum_asm_vectors import required_tool, sdcc_ix_helpers

SOURCE = "src/spectrum/app/app.c"
ENTRIES = ("session_accept_confirm", "session_reject_confirm")
REFERENCES = ("session_accept_reference", "session_reject_reference")
# Production app.c defines outside c2asm_vectors.RESIDENT_FLAGS; the session
# loop stays C here so this vector depends only on its own ASM.
APP_DEFINES = (
    "-DNETCHESSZX_PORT=5000",
    "-DNETCHESSZX_MQTT_HOST_TOKEN=broker.hivemq.com",
    "-DNETCHESSZX_MQTT_PORT=1883",
    "-DNETCHESSZX_MQTT_CODE_TOKEN=NC0000",
)

# Variables, in harness order: (label, size). Classic alone writes
# disconnect_message (SESSION_APP_BOARD_LOST); the harness keeps it everywhere.
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_confirm_action", 1),
    ("_takeback_snapshot_ply", 2),
    ("_disconnect_message", 2),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
OFFSET = {}
_at = 0
for _name, _size in VARIABLES:
    OFFSET[_name] = _at
    _at += _size
STATE = OFFSET["_netchesszx_session_state"]
CONFIRM = OFFSET["_confirm_action"]
SNAPSHOT = OFFSET["_takeback_snapshot_ply"]
DISCONNECT = OFFSET["_disconnect_message"]
QUEUE_SIZE = 8
MUT_SIZE = 8
IMAGE_SIZE = VARS_SIZE + QUEUE_SIZE + MUT_SIZE
CASE_SIZE = IMAGE_SIZE + 1
BATCH_SIZE = 240
LOG_SIZE = 1024
COVER_SIZE = 1024
DEPTH_SIZE = 128

# Stubs: (label, arguments, result). Arguments: "" none, "L", "HL", "STR"
# (string at HL), "SSTRX"/"SWX" (string/word in a caller-popped stack slot,
# then overwritten) or "MOVEREPLY" (callee-popped ack byte and ply word).
# Result: "q" scripted L, "v" scrambled, "custom" in the argument body.
STUBS = (
    ("_netchesszx_session_send_text", "STR", "q"),
    ("_session_mqtt_failure_cleanup", "", "v"),
    ("_notify_wait_opponent_ack", "", "v"),
    ("_send_draw_reply", "L", "q"),
    ("_accepted_draw_end", "", "v"),
    ("_session_tcp_reply", "STR", "q"),
    ("_accepted_reset_start", "", "v"),
    ("_session_tcp_send", "STR", "q"),
    ("_end_game_over", "SSTRX", "v"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_send_takeback_wire", "SWX", "q"),
    ("_tcp_required", "L", "q"),
    ("_apply_takeback_snapshot", "", "q"),
    ("_session_tcp_move_reply", "MOVEREPLY", "custom"),
    ("_suppress_current_key", "", "v"),
    ("_note_answer_replay", "L", "v"),
    ("_status_refresh_game", "", "v"),
    ("_disconnect_to_setup", "", "v"),
    ("_notify_info", "STR", "v"),
)

ARGUMENTS = {
    "": "",
    "L": "    ld a,l\n    call log_a\n",
    "HL": "    call log_hl\n",
    "STR": "    call log_str\n",
    "SSTRX": "    call stack_word\n    call log_str\n    call clobber_arg\n",
    "SWX": "    call stack_word\n    call log_hl\n    call clobber_arg\n",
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

RESULTS = {"q": "    jp stub_queue\n", "v": "    jp scramble\n"}


def stubs() -> str:
    parts = []
    for index, (label, arguments, result) in enumerate(STUBS, 1):
        parts.append(
            f"{label}:\n    ld (sp_probe),sp\n    push hl\n    ld a,{index}\n"
            "    call stub_enter\n    pop hl\n"
        )
        parts.append(ARGUMENTS[arguments])
        if result == "custom":
            continue
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(RESULTS[result])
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
    ld hl,(case_ptr)
    ld de,{IMAGE_SIZE}
    add hl,de
    ld a,(hl)
    rrca
    rrca
    rrca
    ld (entry_slot),a
    ld (impl_entry),a
    ld hl,log_ref
    ld (log_ptr),hl
    or a
    ld hl,_{REFERENCES[0]}
    jr z,reference_go
    ld hl,_{REFERENCES[1]}
reference_go:
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld a,(entry_slot)
    or 64
    ld (impl_entry),a
    and 32
    ld hl,_{ENTRIES[0]}
    jr z,native_go
    ld hl,_{ENTRIES[1]}
native_go:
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

; HL = entry. Seed the image, call with scrambled registers, log the result.
run_case:
    ld (entry_call+1),hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld ix,0x1234
    ld iy,0x5c3a
    call scramble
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
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    ld hl,(queue_ptr)
    ld de,queue
    or a
    sbc hl,de
    ld a,l
    jp log_a

; A = stub index: log it and keep, per implementation, entry and stub, the
; deepest stack below the caller (callee return address included).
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

stack_word:
    ld hl,4
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ret

; The stub owns its stack argument: overwrite it.
clobber_arg:
    ld hl,4
    add hl,sp
    ld (hl),0xa5
    inc hl
    ld (hl),0x5a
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

_NETCHESS_PROTO_NACK_RESET:
    DEFM "NACK RESET"
    DEFB 0
_NETCHESS_PROTO_ACK_RESIGN:
    DEFM "ACK RESIGN"
    DEFB 0
_NETCHESS_PROTO_DRAW:
    DEFM "DRAW"
    DEFB 0
_msg_restore_ry:
    DEFM "RY"
    DEFB 0
_msg_restore_rn:
    DEFM "RN"
    DEFB 0
_msg_resignation_lost:
    DEFM "RESIGNATION: YOU LOST"
    DEFB 0
_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
entry_slot: DEFB 0
impl_entry: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
queue_ptr: DEFW 0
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
{VARIABLE_DEFS}queue: DEFS {QUEUE_SIZE}
mut: DEFS {MUT_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


def helpers() -> str:
    return "\n".join(
        path.read_text(encoding="ascii")
        for path in sdcc_ix_helpers(required_tool("z80asm"))
    )


CONDITIONAL = re.compile(
    r"^\s*(jr|jp|call|ret)\s+(z|nz|c|nc|po|pe|p|m)\b", re.IGNORECASE
)
LABEL = re.compile(r"^(\w+):\s*$")


def instrument(body: str, first: int) -> tuple[str, list[int], int]:
    """A marker after each code label and each conditional branch; every jr
    becomes jp so the markers fit. A marker stores SP (never zero here) and
    keeps every register and flag. Returns the text, the markers outside a
    false IF/ELSE arm and the next free marker."""
    out, live, active = [], [], [True]
    index = first
    lines = body.split("\n")

    def mark() -> None:
        nonlocal index
        out.append(f"    ld (cover+{2 * index}),sp")
        if all(active):
            live.append(index)
        index += 1

    for at, line in enumerate(lines):
        stripped = line.strip()
        word = stripped.split()[0].upper() if stripped else ""
        if word == "IF":
            active.append(stripped.split(None, 1)[1].strip() not in ("0", "0x00"))
        elif word == "ELSE":
            active[-1] = not active[-1]
        elif word == "ENDIF":
            active.pop()
        line = re.sub(r"^(\s*)jr(\s)", r"\1jp\2", line, flags=re.IGNORECASE)
        out.append(line)
        if LABEL.match(stripped):
            following = next(
                (x.strip().split()[0].upper() for x in lines[at + 1 :] if x.strip()), ""
            )
            if following not in ("DEFM", "DEFB", "DEFS", "DEFW", "SECTION"):
                mark()
        elif CONDITIONAL.match(stripped):
            mark()
    assert 2 * index <= COVER_SIZE
    return "\n".join(out), live, index


# --- Cases -------------------------------------------------------------------

CONFIRMS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 0x83, 0xFF)
SCRIPTED = (0, 1, 0x80)
# Flip targets: confirm_action, the snapshot ply, takeback_pending_ply,
# game_over, control_pending, the written fields and disconnect_message.
FLIPS = (
    CONFIRM,
    SNAPSHOT,
    STATE + 4,
    STATE + 12,
    STATE + 14,
    STATE + 8,
    STATE + 9,
    STATE + 10,
    STATE + 6,
    DISCONNECT,
)
FLIP_CALLS = 6


class Background:
    """Deterministic filler for the bytes a case does not choose."""

    def __init__(self) -> None:
        self.state = 0x2F1D

    def byte(self) -> int:
        self.state = (self.state * 0x6255 + 0x3619) & 0xFFFF
        return self.state >> 8

    def word(self) -> int:
        return self.byte() | (self.byte() | 1) << 8


def record(bg: Background, entry, confirm, control, over, results, flip=None) -> bytes:
    data = bytearray(bg.byte() for _ in range(IMAGE_SIZE))

    def word(at: int, value: int) -> None:
        data[at : at + 2] = value.to_bytes(2, "little")

    word(STATE + 4, bg.word())
    word(SNAPSHOT, bg.word())
    data[STATE + 9] |= 0x40
    data[STATE + 12] = over
    data[STATE + 14] = control
    data[CONFIRM] = confirm
    queue = VARS_SIZE
    data[queue : queue + QUEUE_SIZE] = bytes(results) + bytes(
        [0x5A] * (QUEUE_SIZE - len(results))
    )
    mut = queue + QUEUE_SIZE
    data[mut : mut + MUT_SIZE] = bytes([0xFF] * MUT_SIZE)
    if flip is not None:
        data[mut + flip[0]] = flip[1]
    return bytes(data) + bytes((entry,))


def base_cases() -> list[tuple[str, bytes]]:
    """Every confirmation value x control_pending x game_over x the first two
    scripted results, on both entry points."""
    bg, out = Background(), []
    for entry in (0, 1):
        for confirm in CONFIRMS:
            controls = (3, 0, 2, 0x83) if confirm == 3 else (3, 0)
            overs = (0, 1, 0x80) if (entry, confirm) == (1, 3) else (0, 1)
            for control, over, results in product(
                controls, overs, product(SCRIPTED, repeat=2)
            ):
                name = f"{ENTRIES[entry]} c{confirm:02x} p{control:02x} o{over:02x} r{results}"
                out.append((name, record(bg, entry, confirm, control, over, results)))
    return out


def flip_cases() -> list[tuple[str, bytes]]:
    """One variable flip after each of the first calls, on every path."""
    bg, out = Background(), []
    for entry in (0, 1):
        for confirm in range(2, 10):
            for control, over, results in product(
                (3, 0), (0, 1) if entry else (0,), ((1, 1), (1, 0))
            ):
                for call, target in product(range(FLIP_CALLS), FLIPS):
                    name = (
                        f"{ENTRIES[entry]} c{confirm:02x} p{control:02x} o{over:02x} "
                        f"r{results} flip {target} after call {call}"
                    )
                    out.append(
                        (
                            name,
                            record(
                                bg,
                                entry,
                                confirm,
                                control,
                                over,
                                results,
                                (call, target),
                            ),
                        )
                    )
    return out


# --- Mutants -----------------------------------------------------------------

# (description, pattern, replacement, targets) on SDCC's tab-separated text of
# the ASM; each pattern must match once and each mutant must fail some case.
BOTH = ("Classic", "Next")
MUTANTS = (
    (
        "RESET_SEND sets DRAW_SENT",
        r"(ld\s+a,)1(\s+session_cfm_wait_ack:)",
        r"\g<1>2\2",
        BOTH,
    ),
    ("failure returns 1", r"(session_cfm_zero:\s+ld\s+l,)0", r"\g<1>1", BOTH),
    ("need returns 0", r"(ret\s+nz\s+)inc\s+l\s+(pop\s+af)", r"\1\2", BOTH),
    ("no wait notice", r"call\s+_notify_wait_opponent_ack\s+", "", BOTH),
    ("RQ replay as RESET", r"(ld\s+l,)0x14\b", r"\g<1>0x0e", BOTH),
    ("RESTORE_RX_APPLIED", r"(ld\s+a,)0x10\b", r"\g<1>0x20", BOTH),
    (
        "takeback store at +4",
        r"(\(_netchesszx_session_state\+)6(\),hl)",
        r"\g<1>4\2",
        BOTH,
    ),
    ("TAKEBACK_DONE as SENT", r"(ld\s+hl,)0x0018\b", r"\g<1>0x0217", BOTH),
    ("nack branch flipped", r"jr\s+nz,(session_cfm_rj_nack)", r"jr\tz,\1", BOTH),
    (
        "reject 9 as 8",
        r"(sub\s+)4(\s+jr\s+z,session_cfm_rj_takeback)",
        r"\g<1>5\2",
        BOTH,
    ),
    (
        "resign latch before end_game_over",
        r"(push\s+hl\s+)(call\s+_end_game_over\s+pop\s+af\s+)(ld\s+a,1\s+"
        r"ld\s+\(_netchesszx_session_state\+9\),a\s+)",
        r"\1\3\2",
        BOTH,
    ),
    (
        "accepted ply re-read",
        r"(ld\s+\(_netchesszx_session_state\+6\),hl)",
        r"ld\thl,(_netchesszx_session_state+4)\n\t\1",
        BOTH,
    ),
    (
        "second clear after setup dropped",
        r"(call\s+_disconnect_to_setup\s+)",
        r"\1\tjr\tsession_cfm_suppress\n",
        BOTH,
    ),
    (
        "snapshot ply not re-read",
        r"(push\s+hl\s+)(call\s+_send_takeback_wire\s+pop\s+af\s+call\s+_tcp_required\s+)"
        r"(call\s+session_cfm_need\s+)ld\s+hl,\(_takeback_snapshot_ply\)",
        r"\1push\thl\n\t\2pop\tde\n\t\3ex\tde,hl",
        BOTH,
    ),
    (
        "board loss keeps the old notice",
        r"ld\s+\(_disconnect_message\),hl\s+",
        "",
        ("Classic",),
    ),
    (
        "reply ply re-read after the apply",
        r"(ELSE\s+pop\s+hl\s+)(push\s+hl\s+ENDIF)",
        r"\1push\thl\n\tld\thl,(_netchesszx_session_state+4)\n\tENDIF",
        ("Next",),
    ),
)


# --- Runs --------------------------------------------------------------------


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(
        SOURCE,
        ENTRIES,
        defines + APP_DEFINES + (f"-DSESSION_CONFIRM_ASM={native}",),
        tmp,
    )
    if native:
        assert "session_cfm_" in body, "SDCC build did not take the ASM path"
        return body
    assert "session_cfm_" not in body
    for entry, reference in zip(ENTRIES, REFERENCES):
        body = body.replace(f"_{entry}:", f"_{reference}:")
    return body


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


def vector_text(cover: bool, native: str, reference: str) -> str:
    return (
        harness(cover)
        + stubs()
        + native
        + "confirm_native_end:\n"
        + reference
        + helpers()
    )


def names_for(defines: tuple[str, ...]) -> list[str]:
    return [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]


def check_depth(label: str, depth: bytearray) -> str:
    """Per entry and callee, the ASM keeps no more stack than the C."""
    report = []
    for entry, name in enumerate(ENTRIES):
        deepest = [0, 0]
        for stub, (stub_label, _, _) in enumerate(STUBS, 1):
            c_depth = depth[entry * 32 + stub]
            asm_depth = depth[64 + entry * 32 + stub]
            assert asm_depth <= c_depth, (label, name, stub_label, c_depth, asm_depth)
            deepest = [max(deepest[0], c_depth), max(deepest[1], asm_depth)]
        report.append(f"{name.split('_')[1]} {deepest[0]}/{deepest[1]}")
    return ", ".join(report)


def run_target(label, defines, native, reference, cases, base, tmp: Path) -> None:
    names = names_for(defines)
    vector = Vector(tmp, "confirm", vector_text(False, native, reference), names)
    assert len(vector.original) < 0x7000, "vector overlaps the stack"
    depth = bytearray(DEPTH_SIZE)
    run_cases(label, vector, cases, depth=depth)
    stack = check_depth(label, depth)
    accept = vector.address(f"_{ENTRIES[1]}") - vector.address(f"_{ENTRIES[0]}")
    reject = vector.address("confirm_native_end") - vector.address(f"_{ENTRIES[1]}")

    native_cover, native_live, free = instrument(native, 0)
    reference_cover, reference_live, _ = instrument(reference, free)
    cover_vector = Vector(
        tmp,
        "confirm_cover",
        vector_text(True, native_cover, reference_cover),
        names,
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
    print(
        f"Confirm C/ASM passed ({label}, {len(cases)} cases; ASM accept {accept} B "
        f"with the shared tails, reject {reject} B; stack C/ASM {stack}; "
        f"{len(native_live)} ASM and {len(reference_live)} C branch markers reached)"
    )


def seen(hit: bytearray, index: int) -> bool:
    return hit[2 * index] != 0 or hit[2 * index + 1] != 0


def marker_lines(text: str, missed: list[int]) -> list[str]:
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines):
        match = re.search(r"cover\+(\d+)", line)
        if match and int(match.group(1)) // 2 in missed:
            found.append(lines[i - 1].strip())
    return found


def run_mutant(job) -> tuple[str, str, bool]:
    label, defines, native, reference, cases, tmp, index = job
    description, pattern, replacement, _ = MUTANTS[index]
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
    with tempfile.TemporaryDirectory(prefix="c2asm_confirm_") as name:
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
            run_target(
                label, defines, bodies[label, 1], bodies[label, 0], cases, base, work
            )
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
        f"[OK] session confirm: ASM = C on {len(cases)} cases x {len(targets)} targets, "
        f"stack no deeper, {len(MUTANTS)} mutants caught"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
