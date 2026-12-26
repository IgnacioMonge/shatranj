#!/usr/bin/env python3
"""Compare the retry family's C and ASM (src/spectrum/session/transitions.inc).

local_action_ready(), retry_pending_outgoing() and local_retry_pending() are
compiled from app.c with the production resident flags twice: as the
hand-written ASM (SESSION_RETRY_ASM=1) and as their C reference
(SESSION_RETRY_ASM=0). Both run under one harness. Every callee is a stub
that logs, in call order, its arguments (texts and the pending move by
content), a snapshot of every variable the functions read, and returns a
scripted result with the other registers and flags scrambled; after each
call a scripted variable may change, so a read moved across a call shows up.
A case passes when both logs, the result, the final variables, SP, IX and IY
match, and the ASM reaches no deeper into the stack than the C (0xA5
sentinels from just below the entry's return address).

The cases enumerate every pending item alone and combined (RESIGN, the
pending move, START, each control value class, both restore TX bits, the
TAKEBACK ply with and without our own snapshot, the active flag) for all
three entries, then random states with all 256 control values. A second
pass runs every case again with a marker after each label and each
conditional branch of both versions; every marker must be reached. Seeded
mutants of the ASM must fail; harness self-checks must report a deeper stack
and a clobbered IX. The common per-frame paths are timed with z88dk-ticks.
"""

from __future__ import annotations

import itertools
import random
import re
import tempfile
from pathlib import Path

from c2asm_calls import (
    APP_DEFINES,
    CONDITIONAL,
    COVER_SIZE,
    LABEL,
    LAY_SENTINELS,
    LOG_BYTES,
    LOG_STR,
    PAIR_START,
    PAIR_STATE,
    PAIR_VERDICT_DEPTH,
    QUEUE_POP,
    RUN_TABLES,
    SCAN_SENTINELS,
    SCRAMBLE,
    SOURCE,
    STACK_LOW,
    STUB_QUEUE,
    check_abi,
    check_covered,
    compile_variants,
    cover_hits,
    helpers,
    log_vars,
    measure_ticks,
    mutate_xor,
    names_for,
    run_cases,
    step_case,
)
from c2asm_vectors import ALL_TARGETS as TARGETS, Vector, compile_functions
from asm_harness import ROOT

GUARD = "SESSION_RETRY_ASM"
NAMES = ("local_action_ready", "retry_pending_outgoing", "local_retry_pending")
RENAME = re.compile(r"(?<!\w)_(" + "|".join(NAMES) + r")(?!\w)")

# Variables logged at every call: (label, size).
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_takeback_snapshot_local", 1),
    ("_confirm_action", 1),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
STATE = 0
SNAP = 25
CONFIRM = 26
QUEUE_SIZE = 4
MUT_PAIRS = 4
QUEUE = VARS_SIZE
MUT = QUEUE + QUEUE_SIZE
IMAGE_SIZE = MUT + 2 * MUT_PAIRS
CASE_SIZE = IMAGE_SIZE + 1  # + entry kind
BATCH_SIZE = 200
LOG_SIZE = 512

# Stubs: (label, arguments, result). Result "q": scripted L; "v": scrambled.
STUBS = (
    ("_netchesszx_session_send_text", "TEXT", "q"),
    ("_send_move_wire", "MOVE", "q"),
    ("_netchesszx_session_send_start_game", "", "q"),
    ("_restore_send_chunks", "", "q"),
    ("_send_takeback_wire", "WORD", "q"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_notify_wait_opponent_ack", "", "v"),
)

ARGUMENTS = {
    "": "",
    "HL": "    call log_hl\n",
    # Fastcall text: the pointer and the text.
    "TEXT": "    call log_hl\n    call log_str\n",
    # (ply, move), caller-cleared: both words and six bytes of the move.
    "MOVE": """    ld hl,2
    add hl,sp
    ld b,4
    call log_block
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
    ex de,hl
    ld b,6
    call log_block
""",
    # One stack word, caller-cleared.
    "WORD": """    ld hl,2
    add hl,sp
    ld b,2
    call log_block
""",
}

RESULTS = {"q": "    jp stub_queue\n", "v": "    jp scramble\n"}


def stubs() -> str:
    parts = []
    for index, (label, arguments, result) in enumerate(STUBS, 1):
        parts.append(
            f"{label}:\n    push hl\n    ld a,{index}\n    call log_a\n    pop hl\n"
        )
        parts.append(ARGUMENTS[arguments])
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(RESULTS[result])
    return "".join(parts)


VARIABLE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)
TEXTS = """
_NETCHESS_PROTO_ACK_RESIGN:
    DEFM "ACK RESIGN"
    DEFB 0
_NETCHESS_PROTO_NACK_RESET:
    DEFM "NACK RESET"
    DEFB 0
_NETCHESS_PROTO_CANCEL_RESET:
    DEFM "CANCEL RESET"
    DEFB 0
_NETCHESS_PROTO_CANCEL_DRAW:
    DEFM "CANCEL DRAW"
    DEFB 0
_NETCHESS_PROTO_DRAW:
    DEFM "DRAW"
    DEFB 0
_msg_restore_rq:
    DEFM "RQ"
    DEFB 0
"""


def harness(cover: bool) -> str:
    return f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
{PAIR_START}
{RUN_TABLES}
{step_case(CASE_SIZE)}
    jr nz,next_case
{PAIR_VERDICT_DEPTH}
; HL = entry table. Seed the image, lay sentinels under the return address,
; call the case's entry, then log the outcome.
run_case:
    push hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld a,(hl)
    pop hl
    add a,a
    ld e,a
    ld d,0
    add hl,de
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
{LAY_SENTINELS}
    ld (pre_sp),sp
entry_call:
    call 0
    ld a,l
    ld (result),a
{SCAN_SENTINELS}
{check_abi("pre_sp")}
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
{LOG_BYTES}
{LOG_STR}
{log_vars(VARS_SIZE)}
{mutate_xor(VARS_SIZE)}
{QUEUE_POP}
{STUB_QUEUE}
{SCRAMBLE}
ref_entries:
    DEFW _ref_local_action_ready, _ref_retry_pending_outgoing, _ref_local_retry_pending
asm_entries:
    DEFW _local_action_ready, _retry_pending_outgoing, _local_retry_pending
{TEXTS}
{PAIR_STATE}
queue_ptr: DEFW 0
mut_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
pre_sp: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
run_low: DEFW 0
ref_low: DEFW 0
result: DEFB 0
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{VARIABLE_DEFS}queue: DEFS {QUEUE_SIZE}
mut: DEFS {2 * MUT_PAIRS}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


# --- Cases -------------------------------------------------------------------

CONTROLS = (0, 1, 2, 3, 4, 6, 0x81, 0x82, 0x83, 0x84)
MASKS = (0x00, 0x40, 0x80, 0xC0, 0x10, 0x20)
MUT_TARGETS = (
    STATE + 2,
    STATE + 4,
    STATE + 9,
    STATE + 10,
    STATE + 13,
    STATE + 14,
    SNAP,
)
MUT_VALUES = (0x01, 0x40, 0x80, 0xFF)


def nonzero_word(rng: random.Random) -> int:
    return rng.choice((1, 0x100, 0xFFFF, rng.randrange(1, 65536)))


def nonzero_byte(rng: random.Random) -> int:
    return rng.choice((1, 1, 0x80, 0xFF, rng.randrange(1, 256)))


def image(
    rng: random.Random,
    entry: int,
    resign: int,
    ply: int,
    start: int,
    control: int,
    mask: int,
    takeback: int,
    snapshot: int,
    active: int,
) -> bytes:
    data = bytearray(rng.randrange(256) for _ in range(IMAGE_SIZE))
    data[STATE + 2 : STATE + 4] = ply.to_bytes(2, "little")
    data[STATE + 4 : STATE + 6] = takeback.to_bytes(2, "little")
    data[STATE + 9] = resign
    data[STATE + 10] = mask
    data[STATE + 11] = active
    data[STATE + 13] = start
    data[STATE + 14] = control
    data[STATE + 16 : STATE + 22] = rng.choice(
        (
            b"e2e4\0\0",
            b"e7e8q\0",
            b"a1h8\0x",
            bytes(rng.randrange(256) for _ in range(6)),
        )
    )
    data[SNAP] = snapshot
    data[QUEUE : QUEUE + QUEUE_SIZE] = bytes(
        rng.choice((0, 1, 1, 2, 0x80, 0xFF)) for _ in range(QUEUE_SIZE)
    )
    mut = bytearray([0xFF] * (2 * MUT_PAIRS))
    if rng.random() < 0.3:
        for pair in range(MUT_PAIRS):
            mut[2 * pair] = rng.choice(MUT_TARGETS + (rng.randrange(VARS_SIZE),))
            mut[2 * pair + 1] = rng.choice(MUT_VALUES + (rng.randrange(1, 256),))
    data[MUT : MUT + 2 * MUT_PAIRS] = mut
    return bytes(data) + bytes((entry,))


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = []
    for flags in itertools.product((0, 1), repeat=5):
        resign, ply, start, takeback, snapshot = flags
        for control in CONTROLS:
            for mask in MASKS:
                for entry in range(3):
                    result.append(
                        (
                            f"grid-{entry}-{flags}-{control:02x}-{mask:02x}",
                            image(
                                rng,
                                entry,
                                nonzero_byte(rng) if resign else 0,
                                nonzero_word(rng) if ply else 0,
                                nonzero_byte(rng) if start else 0,
                                control,
                                mask,
                                nonzero_word(rng) if takeback else 0,
                                nonzero_byte(rng) if snapshot else 0,
                                rng.choice((0, 1, 1, nonzero_byte(rng))),
                            ),
                        )
                    )
    for n in range(1536):

        def maybe(value: int) -> int:
            return value if rng.random() < 0.3 else 0

        result.append(
            (
                f"random-{n}",
                image(
                    rng,
                    n % 3,
                    maybe(nonzero_byte(rng)),
                    maybe(nonzero_word(rng)),
                    maybe(nonzero_byte(rng)),
                    n % 256 if n < 768 else rng.randrange(256),
                    rng.choice(MASKS + (rng.randrange(256),)),
                    maybe(nonzero_word(rng)),
                    rng.choice((0, 1, nonzero_byte(rng))),
                    rng.choice((0, 1, nonzero_byte(rng))),
                ),
            )
        )
    rng.shuffle(result)
    return result


# --- Build, coverage, mutants ------------------------------------------------


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(
        SOURCE, NAMES, defines + APP_DEFINES + (f"-D{GUARD}={native}",), tmp
    )
    if native:
        assert "rpo_scan" in body and "lar_notify" in body, "no ASM path"
        return body
    assert "rpo_" not in body and "lar_" not in body
    return RENAME.sub(r"_ref_\1", body)


def typedef_contract() -> int:
    """Every session-state offset the ASM loads is pinned by a typedef check."""
    source = (ROOT / "src/spectrum/session/transitions.inc").read_text(encoding="ascii")
    used, checked = set(), set()
    for block in re.findall(r"#if SESSION_RETRY_ASM\n(.*?)\n#else\n", source, re.S):
        checked |= {
            int(n)
            for n in re.findall(
                r"offsetof\(netchesszx_session_state_t, \w+\) == (\d+)u", block
            )
        }
        for body in re.findall(r"#asm\n(.*?)#endasm", block, re.S):
            used |= {
                int(n) for n in re.findall(r"_netchesszx_session_state\+(\d+)", body)
            }
    assert used and used <= checked, (
        "offsets without a typedef check",
        sorted(used - checked),
    )
    return len(used)


def instrument(body: str, first: int) -> tuple[str, list[int], int]:
    """A marker after each code label and each conditional branch. Every jr
    becomes jp and every djnz becomes dec b / jp nz so the markers fit (the
    targets of djnz read no flags). A marker stores SP (never zero here)."""
    out, live = [], []
    index = first
    for line in body.split("\n"):
        stripped = line.strip()
        line = re.sub(r"^(\s*)jr(\s)", r"\1jp\2", line, flags=re.IGNORECASE)
        djnz = re.match(r"^(\s*)djnz\s+(\w+)\s*$", line, re.IGNORECASE)
        if djnz:
            out.append(f"{djnz.group(1)}dec b")
            line = f"{djnz.group(1)}jp nz,{djnz.group(2)}"
            stripped = line.strip()
        out.append(line)
        if LABEL.match(stripped) or CONDITIONAL.match(stripped):
            out.append(f"    ld (cover+{2 * index}),sp")
            live.append(index)
            index += 1
    assert 2 * index <= COVER_SIZE
    return "\n".join(out), live, index


# (pattern, replacement) on the ASM text; each must change a log, the ABI or
# the stack depth. Constants and branches of every block.
MUTANTS = (
    (
        r"(ld\s+a,\(_netchesszx_session_state\+)9(\)\s+or\s+a\s+ld\s+hl,0x023d)",
        r"\g<1>8\2",
    ),
    (r"ld\s+hl,0x023d", "ld hl,0x023c"),
    (r"jr\s+nz,lar_notify", "jr z,lar_notify"),
    (r"(_netchesszx_session_state\+)11", r"\g<1>12"),
    (r"ld\s+hl,0x0107", "ld hl,0x0106"),
    (r"jr\s+z,lar_notify", "jr nz,lar_notify"),
    (
        r"(ld\s+hl,\(_netchesszx_session_state\+)4(\)\s+ld\s+a,\(_netchesszx_session_state\+14\))",
        r"\g<1>6\2",
    ),
    (r"(ld\s+a,\(_netchesszx_session_state\+)14(\)\s+or\s+h)", r"\g<1>15\2"),
    (r"or\s+h(\s+or\s+l\s+ld\s+l,1)", r"nop\1"),
    (r"(or\s+h\s+)or\s+l(\s+ld\s+l,1)", r"\1nop\2"),
    (r"ld\s+l,1(\s+ret\s+z\s+call\s+_notify_wait_opponent_ack)", r"ld l,2\1"),
    (r"ret\s+z(\s+call\s+_notify_wait_opponent_ack)", r"ret nz\1"),
    (r"call\s+_notify_wait_opponent_ack", "nop"),
    (r"jr\s+lar_zero", "jr lar_notify"),
    (r"(lar_zero:\s+ld\s+l,)0", r"\g<1>1"),
    (r"(ld\s+b,)1(\s+jr\s+rpo_scan)", r"\g<1>0\2"),
    (r"(ld\s+de,_netchesszx_session_state\+)16", r"\g<1>17"),
    (r"push\s+de(\s+push\s+hl\s+call\s+_send_move_wire)", r"push hl\1"),
    (r"(call\s+_send_move_wire\s+pop\s+af\s+)pop\s+af", r"\1nop"),
    (r"(rpo_start:\s+)djnz\s+rpo_one", r"\1nop\n    nop"),
    (r"jp\s+_netchesszx_session_send_start_game", "jp _restore_send_chunks"),
    (r"(rpo_chunks:\s+)djnz\s+rpo_one", r"\1nop\n    nop"),
    (r"jp\s+_restore_send_chunks", "jp _netchesszx_session_send_start_game"),
    (r"ld\s+hl,_msg_restore_rq", "ld hl,_msg_restore_rq+1"),
    (r"(_NETCHESS_PROTO_ACK_RESIGN\+)4", r"\g<1>5"),
    (r"(rpo_text:\s+)djnz\s+rpo_one", r"\1nop\n    nop"),
    (r"jp\s+_netchesszx_session_send_text", "jp _restore_send_chunks"),
    (r"ld\s+a,\(_takeback_snapshot_local\)", "ld a,1\n    nop"),
    (
        r"(rpo_takeback_local:\s+ld\s+a,\(_takeback_snapshot_local\)\s+or\s+a\s+ld\s+l,a\s+)ret\s+z",
        r"\1nop",
    ),
    (r"(rpo_one:\s+ld\s+l,)1", r"\g<1>2"),
    (r"(_local_retry_pending:\s+ld\s+hl,\(_netchesszx_session_state\+)2", r"\g<1>4"),
    (r"jr\s+nz,rpo_one", "jr z,rpo_one"),
    (r"ld\s+b,a", "ld b,1"),
    (r"(rpo_scan:\s+ld\s+a,\(_netchesszx_session_state\+)9", r"\g<1>8"),
    (r"jr\s+nz,rpo_resign", "jr z,rpo_resign"),
    (r"(jr\s+nz,rpo_resign\s+ld\s+hl,\(_netchesszx_session_state\+)2", r"\g<1>4"),
    (r"jr\s+nz,rpo_move", "jr z,rpo_move"),
    (r"(_netchesszx_session_state\+)13", r"\g<1>12"),
    (r"jr\s+nz,rpo_start", "jr z,rpo_start"),
    (
        r"(ld\s+a,\(_netchesszx_session_state\+)14(\)\s+or\s+a\s+jr\s+z,rpo_restore)",
        r"\g<1>15\2",
    ),
    (r"jr\s+z,rpo_restore", "jr nz,rpo_restore"),
    (r"(_NETCHESS_PROTO_NACK_RESET\+)5", r"\g<1>4"),
    (r"(ld\s+hl,_NETCHESS_PROTO_NACK_RESET\+5\s+)dec\s+a", r"\1nop"),
    (r"(cp\s+)3(\s+jr\s+z,rpo_text)", r"\g<1>2\2"),
    (r"ld\s+hl,_NETCHESS_PROTO_DRAW\b", "ld hl,_NETCHESS_PROTO_CANCEL_DRAW"),
    (r"(ld\s+hl,_NETCHESS_PROTO_DRAW\s+)dec\s+a", r"\1nop"),
    (r"(cp\s+)4(\s+jr\s+z,rpo_text)", r"\g<1>5\2"),
    (r"ld\s+hl,_NETCHESS_PROTO_CANCEL_RESET", "ld hl,_NETCHESS_PROTO_NACK_RESET+5"),
    (r"(cp\s+)0x7f", r"\g<1>0x7e"),
    (r"ld\s+hl,_NETCHESS_PROTO_CANCEL_DRAW", "ld hl,_NETCHESS_PROTO_DRAW"),
    (r"(cp\s+)0x80", r"\g<1>0x81"),
    (r"(rpo_restore:\s+ld\s+a,\(_netchesszx_session_state\+)10", r"\g<1>11"),
    (r"jr\s+c,rpo_rq", "jr nc,rpo_rq"),
    (r"jp\s+m,rpo_chunks", "jp p,rpo_chunks"),
    (r"(jp\s+m,rpo_chunks\s+ld\s+hl,\(_netchesszx_session_state\+)4", r"\g<1>6"),
    (r"jr\s+z,rpo_none", "jr nz,rpo_none"),
    (r"djnz\s+rpo_takeback_local", "nop\n    nop"),
    (r"push\s+hl(\s+call\s+_send_takeback_wire)", r"push de\1"),
    (r"(call\s+_send_takeback_wire\s+)pop\s+af", r"\1nop"),
    (r"ld\s+l,b", "ld l,1"),
)
# Harness self-checks: (pattern, replacement, the mismatch it must report).
SELF_CHECKS = (
    (r"(_local_retry_pending:)", r"\1\n    push af\n    pop af", "stack"),
    (r"(rpo_none:)", r"\1\n    ld ix,0", "abi"),
)


# --- Timing ------------------------------------------------------------------

TICKS = f"""
SECTION code_user
measure_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
measure_call:
    call 0
measure_done:
    jp measure_done
_netchesszx_session_send_text:
_send_move_wire:
_netchesszx_session_send_start_game:
_restore_send_chunks:
_send_takeback_wire:
_spectrum_gui_notify_msg:
_notify_wait_opponent_ack:
    ld l,1
    ret
test_result: DEFB 255
{VARIABLE_DEFS}{TEXTS}"""
# (entry, label, pending_local_ply, game_status_active): the per-frame query
# (asserted no slower), the retry and the command gate on an active game.
TIMINGS = (
    ("local_retry_pending", "nothing pending", 0, 1),
    ("local_retry_pending", "one pending move", 5, 1),
    ("retry_pending_outgoing", "nothing pending", 0, 1),
    ("retry_pending_outgoing", "one pending move", 5, 1),
    ("local_action_ready", "ready", 0, 1),
)


def ticks(vector: Vector, entry: str, ply: int, active: int) -> int:
    image_bytes = bytearray(vector.original)
    state = vector.address("_netchesszx_session_state") - 0x8000
    image_bytes[state : state + 25] = bytes(25)
    image_bytes[state + 2 : state + 4] = ply.to_bytes(2, "little")
    image_bytes[state + 11] = active
    image_bytes[state + 16 : state + 21] = b"e2e4\0"
    call = vector.address("measure_call") - 0x8000
    image_bytes[call + 1 : call + 3] = vector.address(entry).to_bytes(2, "little")
    return measure_ticks(vector, image_bytes, "measure_start", 100_000)[0]


def run_target(
    label: str, defines: tuple[str, ...], native: str, reference: str, inputs
):
    names = names_for(defines)
    with tempfile.TemporaryDirectory(prefix="c2asm_retry_") as name:
        tmp = Path(name)

        def build(tag: str, native_text: str, reference_text: str, cover: bool = False):
            return Vector(
                tmp,
                tag,
                harness(cover)
                + stubs()
                + native_text
                + "native_end:\n"
                + reference_text
                + "reference_end:\n"
                + helpers(),
                names,
            )

        vector = build("retry", native, reference)
        assert 0x8000 + len(vector.original) < STACK_LOW, "vector overlaps the stack"
        run_cases(label, vector, inputs, BATCH_SIZE)
        address = vector.address
        sizes = {
            "local_action_ready": (
                address("_retry_pending_outgoing") - address("_local_action_ready"),
                address("_ref_retry_pending_outgoing")
                - address("_ref_local_action_ready"),
            ),
            "retry_pending_outgoing": (
                address("_local_retry_pending") - address("_retry_pending_outgoing"),
                address("_ref_local_retry_pending")
                - address("_ref_retry_pending_outgoing"),
            ),
            "local_retry_pending": (
                address("native_end") - address("_local_retry_pending"),
                address("reference_end") - address("_ref_local_retry_pending"),
            ),
        }

        native_cover, native_live, free = instrument(native, 0)
        reference_cover, reference_live, _ = instrument(reference, free)
        cover_vector = build("retry_cover", native_cover, reference_cover, True)
        hit = cover_hits(run_cases(label + " cover", cover_vector, inputs, BATCH_SIZE))
        check_covered(label, "ASM", hit, native_cover, native_live)
        check_covered(label, "C", hit, reference_cover, reference_live)

        probe = inputs[: 3 * BATCH_SIZE]
        for n, (pattern, repl, expected) in enumerate(SELF_CHECKS):
            broken, count = re.subn(pattern, repl, native, count=1)
            assert count == 1, ("self-check pattern missing", pattern)
            vector = build(f"self{n}", broken, reference)
            outcome = run_cases(label, vector, probe, BATCH_SIZE, strict=False)
            assert outcome == expected, (label, "harness self-check", pattern, outcome)
        caught = {}
        for n, (pattern, repl) in enumerate(MUTANTS):
            mutated, count = re.subn(pattern, repl, native, count=1)
            assert count == 1, ("mutant pattern missing", pattern)
            # An assembly error raises here: it aborts, it is never "caught".
            mutant = build(f"mutant{n}", mutated, reference)
            outcome = run_cases(label, mutant, probe, BATCH_SIZE, strict=False)
            if not isinstance(outcome, str):
                outcome = run_cases(label, mutant, inputs, BATCH_SIZE, strict=False)
            assert isinstance(outcome, str), f"{label}: mutant {pattern!r} survived"
            caught[outcome] = caught.get(outcome, 0) + 1

        timer = Vector(
            tmp, "retry_ticks", TICKS + native + reference + helpers(), names
        )
        timing = {
            (entry, case): (
                ticks(timer, f"_ref_{entry}", ply, active),
                ticks(timer, f"_{entry}", ply, active),
            )
            for entry, case, ply, active in TIMINGS
        }
    for (entry, case), (c_ticks, asm_ticks) in timing.items():
        if entry == "local_retry_pending":
            assert asm_ticks <= c_ticks, (label, case, c_ticks, asm_ticks)
    print(
        f"[OK] {label} retry family: ASM = C on {len(inputs)} cases, stack no deeper, "
        f"{len(native_live)} named ASM branches and {len(reference_live)} C markers reached, "
        f"{len(MUTANTS)} mutants caught ("
        + ", ".join(f"{n} {kind}" for kind, n in sorted(caught.items()))
        + f"), {len(SELF_CHECKS)} harness self-checks; "
        + "; ".join(f"{fn} ASM {a} B, C {c} B" for fn, (a, c) in sizes.items())
        + f"; total ASM {sum(a for a, _ in sizes.values())} B, C {sum(c for _, c in sizes.values())} B"
    )
    print(
        f"[OK] {label} T-states C/ASM (call to return): "
        + "; ".join(f"{fn} {case} {c}/{a}" for (fn, case), (c, a) in timing.items())
    )


def main() -> int:
    offsets = typedef_contract()
    print(f"[OK] typedef contract: {offsets} session-state offsets pinned")
    targets = [(label, defines) for label, _next, defines in TARGETS]
    inputs = cases(random.Random(0x5E7A))
    # app.c compiles: build every target and variant at once.
    with tempfile.TemporaryDirectory(prefix="c2asm_retry_cc_") as name:
        bodies = compile_variants(
            compile_variant, targets, Path(name), 2 * len(targets)
        )
    for label, defines in targets:
        run_target(label, defines, bodies[label, 1], bodies[label, 0], inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
