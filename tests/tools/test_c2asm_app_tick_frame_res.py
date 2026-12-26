#!/usr/bin/env python3
"""Run the frame tick as the hand-written Z80 of Classic and Next
(spectrum_time_tick_frame, src/spectrum/app/time.c) and as its C
(spectrum_app_tick_frame, net_runtime.c, SPECTRUM_TIME_TICK_ASM=0) over
the frame, phase, clock and timer edges. Both use the production one-second
kernel from asm/spectrum/shrink_kernels.asm and must return the same dirty
bits and leave the same time state, counters and day delta. The ASM may not
reach deeper into the stack than the C, and seeded mutants must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import ALL_TARGETS as TARGETS, Vector, compile_functions
from asm_harness import ROOT

SOURCE = "src/spectrum/app/net_runtime.c"
BATCH = 600
SEED = 19  # guard, state, guard, frames, phase, clock frames, day, idle ticks
RECORD = SEED + 9  # + return, lowest stack address, SP, IX, IY
ABI = b"\x00\xff\x34\x12\x3a\x5c"

HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
tick_case:
    ld hl,(case_ptr)
    ld de,state_guard_before
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld hl,0xfe00
    ld b,0xf0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    call _spectrum_app_tick_frame
    ld a,l
    ld (returned),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,0xfe00
    ld b,0xf0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (stack_low),hl
    ld hl,state_guard_before
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jr nz,tick_case
    xor a
    ld (test_result),a
test_done:
    jp test_done
state_guard_before: defb 0
_spectrum_time_state: defs 11
state_guard_after: defb 0
_spectrum_time_frames: defb 0
_spectrum_time_move_frame_phase: defb 0
_spectrum_time_clock_frames: defb 0
_spectrum_time_day_delta: defw 0
_net_uart_direct_idle_ticks: defb 0
returned: defb 0
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""

# (pattern, replacement[, the only target that assembles it]) in the ASM body.
MUTANTS = (
    (r"(cp\s+)90", r"\g<1>91", "Next"),
    (r"(ld\s+b,)60", r"\g<1>61", "Next"),
    (r"(ld\s+b,)50", r"\g<1>51", "Next"),
    (r"(ELSE\s+ld\s+b,\s*)50", r"\g<1>51", "Classic"),
    (r"(_spectrum_time_state \+ )3", r"\g<1>4"),
    (r"(cp\s+b\s+jr\s+)c(,app_tick_game)", r"\g<1>nc\2"),
    (r"(cp\s+)60(\s+jr\s+c,app_tick_game\s+ld\s+\(hl\),c)", r"\g<1>59\2"),
    (r"inc(\s+c\b)", r"dec\1"),
    (r"(cp\s+)60(\s+jr\s+c,app_tick_game\s+ld\s+\(hl\),0)", r"\g<1>61\2"),
    (r"(cp\s+)24", r"\g<1>25"),
    (r"inc(\s+hl\s+ld\s+\(_spectrum_time_day_delta\),hl)", r"dec\1"),
    (r"(_spectrum_time_state \+ )4", r"\g<1>3"),
    (r"(jr\s+)c(,app_tick_move)", r"\g<1>nc\2"),
    (r"(ld\s+\(hl\),)0(\s+ld\s+hl,_spectrum_time_state \+ 5)", r"\g<1>1\2"),
    (r"(_spectrum_time_state \+ )5", r"\g<1>8"),
    (r"(jr\s+)nz(,app_tick_done)", r"\g<1>z\2"),
    (r"(_spectrum_time_state \+ )8", r"\g<1>5"),
    (r"(set\s+)1(,c)", r"\g<1>0\2"),
    (r"(ld\s+d,h\s+ld\s+e,l\s+)inc(\s+hl)", r"\g<1>dec\2"),
)


def kernel() -> str:
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    args = text.split("netchesszx_load_stack_args2:\n", 1)[1].split("\n\n", 1)[0]
    tick = text.split("netchesszx_timer_tick_regs:\n", 1)[1].split("\n\n", 1)[0]
    return (
        "netchesszx_load_stack_args2:\n"
        + args
        # The C reference passes the three pointers on the stack.
        + "\n_netchesszx_asm_timer_tick_one_second:\n"
        "    call netchesszx_load_stack_args2\n"
        "    inc hl\n    ld a, (hl)\n    inc hl\n    ld h, (hl)\n    ld l, a\n"
        "netchesszx_timer_tick_regs:\n"
        + tick
        + "\n"
    )


def cases() -> list[bytes]:
    rng = random.Random(0x7C1)
    clocks = (
        (0, 0, 0),
        (23, 59, 59),
        (23, 59, 58),
        (12, 59, 59),
        (23, 58, 59),
        (5, 30, 59),
        (23, 59, 60),
        (255, 255, 255),
    )
    timers = (
        (0, 0, 0),
        (99, 59, 59),
        (99, 59, 58),
        (0, 59, 59),
        (98, 59, 59),
        (99, 58, 59),
        (1, 2, 3),
        (255, 255, 255),
    )
    counts = (0, 1, 48, 49, 50, 58, 59, 60, 254, 255)
    out = []
    for _ in range(6 * BATCH):
        frames = rng.choice(counts)
        phase = rng.choice((0, 49, 59, frames, (frames + 1) & 255, (frames + 1) & 255))
        out.append(
            b"\xc3"
            + bytes(rng.choice(clocks))
            + bytes((rng.choice((0, 1, 1, 0x80)), rng.choice((0, 1, 1, 0x80))))
            + bytes(rng.choice(timers))
            + bytes(rng.choice(timers))
            + b"\x3c"
            + bytes((frames, phase, rng.choice(counts)))
            + rng.choice((0, 1, 0xFF, 0x7FFF, 0xFFFF)).to_bytes(2, "little")
            + bytes((rng.choice((90, 90, 75, 0)),))
        )
    return out


def build(tmp: Path, name: str, function: str) -> Vector:
    # The harness defines the function's external globals and the kernel.
    function = "\n".join(
        line
        for line in function.splitlines()
        if not line.lstrip().upper().startswith("EXTERN ")
    )
    vector = Vector(tmp, name, HARNESS + function + "\n" + kernel(), [])
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=40_000_000)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    for got, want, case in zip(asm, c, batch):
        low = lambda record: int.from_bytes(record[SEED + 1 : SEED + 3], "little")
        assert got[: SEED + 1] == want[: SEED + 1], (
            where,
            case.hex(),
            got.hex(),
            want.hex(),
        )
        assert got[SEED + 3 :] == want[SEED + 3 :] == ABI, (where, case.hex())
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))
        assert want[0] == 0xC3 and want[12] == 0x3C, (where, case.hex())


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_app_tick_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(
                "src/spectrum/app/time.c", ("spectrum_time_tick_frame",), defines, tmp
            ).replace("_spectrum_time_tick_frame:", "_spectrum_app_tick_frame:")
            c = compile_functions(
                SOURCE,
                ("spectrum_app_tick_frame",),
                (*defines, "-DSPECTRUM_TIME_TICK_ASM=0"),
                tmp,
            )
            assert "app_tick_timer:" in asm and "app_tick_timer:" not in c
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
            dirty = [record[SEED] for records in want for record in records]
            assert all(dirty.count(bits) > 50 for bits in range(4)), dirty.count
            caught = 0
            for n, (pattern, repl, *only) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                if only and only[0] != target:
                    continue
                vector = build(tmp, f"mutant{n}_{target}", mutated)
                try:
                    for index, batch in enumerate(batches[:2]):
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {pattern!r} survived")
            size = asm_vector.address(
                "netchesszx_load_stack_args2"
            ) - asm_vector.address("_spectrum_app_tick_frame")
            c_size = c_vector.address("netchesszx_load_stack_args2") - c_vector.address(
                "_spectrum_app_tick_frame"
            )
            print(
                f"[OK] {target} app tick frame: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; ASM {size} B, C {c_size} B"
            )


if __name__ == "__main__":
    main()
