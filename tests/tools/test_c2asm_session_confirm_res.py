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
from itertools import product
from pathlib import Path

from c2asm_calls import (
    APP_DEFINES,
    COMPARE_LOGS,
    COVER_SIZE,
    LOG_BYTES,
    LOG_STR,
    PAIR_ASM_RUN,
    PAIR_START,
    PAIR_VERDICT,
    QUEUE_POP,
    SCRAMBLE,
    SOURCE,
    STACK_WORD,
    STUB_DEPTH_TABLE,
    STUB_QUEUE,
    check_abi,
    check_covered,
    compile_variants,
    cover_hits,
    deepest,
    helpers,
    instrument,
    log_vars,
    mutate_flip,
    names_for,
    offsets,
    run_cases,
    run_mutants,
    step_case,
)
from c2asm_vectors import TARGETS, Vector, compile_functions

ENTRIES = ("session_accept_confirm", "session_reject_confirm")
REFERENCES = ("session_accept_reference", "session_reject_reference")

# Variables, in harness order: (label, size). Classic alone writes
# disconnect_message (SESSION_APP_BOARD_LOST); the harness keeps it everywhere.
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_confirm_action", 1),
    ("_takeback_snapshot_ply", 2),
    ("_disconnect_message", 2),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
OFFSET = offsets(VARIABLES)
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
{PAIR_START}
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
{PAIR_ASM_RUN}
{COMPARE_LOGS}
{step_case(CASE_SIZE)}
    jp nz,next_case
{PAIR_VERDICT}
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
{check_abi("run_sp")}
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
{STUB_DEPTH_TABLE}
{STACK_WORD}

; The stub owns its stack argument: overwrite it.
clobber_arg:
    ld hl,4
    add hl,sp
    ld (hl),0xa5
    inc hl
    ld (hl),0x5a
    ret
{LOG_BYTES}
{LOG_STR}
{log_vars(VARS_SIZE)}
{mutate_flip(VARS_SIZE)}
{QUEUE_POP}
{STUB_QUEUE}
{SCRAMBLE}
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


def vector_text(cover: bool, native: str, reference: str) -> str:
    return (
        harness(cover)
        + stubs()
        + native
        + "confirm_native_end:\n"
        + reference
        + helpers()
    )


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
    rams = run_cases(label, vector, cases, BATCH_SIZE)
    depth = deepest(rams, "depth", DEPTH_SIZE)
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
    hit = cover_hits(run_cases(label + " cover", cover_vector, base, BATCH_SIZE))
    check_covered(label, "ASM", hit, native_cover, native_live)
    check_covered(label, "C", hit, reference_cover, reference_live)
    print(
        f"Confirm C/ASM passed ({label}, {len(cases)} cases; ASM accept {accept} B "
        f"with the shared tails, reject {reject} B; stack C/ASM {stack}; "
        f"{len(native_live)} ASM and {len(reference_live)} C branch markers reached)"
    )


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
    outcome = run_cases(label, vector, cases, BATCH_SIZE, strict=False)
    return label, description, isinstance(outcome, str)


def main() -> int:
    base = base_cases()
    cases = base + flip_cases()
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    # app.c takes minutes per compile: build the four variants together.
    with tempfile.TemporaryDirectory(prefix="c2asm_confirm_") as name:
        root = Path(name)
        bodies = compile_variants(compile_variant, targets, root, 4)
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
        run_mutants(run_mutant, mutant_jobs)
    print(
        f"[OK] session confirm: ASM = C on {len(cases)} cases x {len(targets)} targets, "
        f"stack no deeper, {len(MUTANTS)} mutants caught"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
