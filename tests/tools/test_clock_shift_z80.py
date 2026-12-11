#!/usr/bin/env python3
"""Execute the production clock-hour shift across its complete input domain."""

import tempfile
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions


BATCH = 256
RECORD = 23
GUARD_BEFORE = b"\xc3"
GUARD_AFTER = b"\x3c"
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
shift_case:
    ld hl,(case_ptr)
    ld de,state_guard_before
    ld bc,15
    ldir
    ld a,(hl)
    inc hl
    ld (case_ptr),hl
    ld l,a
    xor a
    ld (notify_count),a
    ld a,0xee
    ld (notify_arg),a
    call _spectrum_app_shift_clock
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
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
    jr nz,shift_case
    xor a
    ld (test_result),a
test_done:
    jp test_done
_spectrum_gui_time_changed:
    ld a,l
    ld (notify_arg),a
    ld hl,notify_count
    inc (hl)
    ret
state_guard_before: defb 0
_spectrum_time_state: defs 11
state_guard_after: defb 0
_spectrum_time_day_delta: defw 0
notify_count: defb 0
notify_arg: defb 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * 16}
result_data: defs {BATCH * RECORD}
"""


def state_bytes(hour, valid):
    return bytes((hour, 37, 58, valid, 0xa5, 0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc))


def seed_case(hour, delta, valid, day):
    return (GUARD_BEFORE + state_bytes(hour, valid) + GUARD_AFTER
            + day.to_bytes(2, "little", signed=True) + bytes((delta & 0xff,)))


def expected_case(hour, delta, valid, day):
    state = bytearray(state_bytes(hour, valid))
    notified = int(bool(valid and delta))
    if notified:
        days, state[0] = divmod(hour + delta, 24)
        day += days
    return (GUARD_BEFORE + bytes(state) + GUARD_AFTER
            + day.to_bytes(2, "little", signed=True)
            + bytes((notified, 1 if notified else 0xee)) + ABI)


def main():
    cases = [(hour, delta, valid, day)
             for valid in (0, 1) for day in (-100, 0, 100)
             for hour in range(24) for delta in range(-24, 25)]
    with tempfile.TemporaryDirectory(prefix="clock-shift-") as directory:
        temp = Path(directory)
        for target, _, defines in TARGETS:
            function = compile_functions(
                "src/spectrum/app/net_runtime.c",
                ("spectrum_app_shift_clock",), defines, temp,
            )
            function += compile_functions(
                "src/spectrum/app/time.c",
                ("spectrum_time_shift_clock",), defines, temp,
            )
            # The harness defines the production function's external globals/callee.
            function = "\n".join(line for line in function.splitlines()
                                 if not line.lstrip().upper().startswith("EXTERN "))
            vector = Vector(temp, f"clock_shift_{target}", HARNESS + function, [])
            assert vector.address("result_data") + BATCH * RECORD < 0xff00
            for start in range(0, len(cases), BATCH):
                batch = cases[start:start + BATCH]

                def seed(patch):
                    patch("case_count", len(batch).to_bytes(2, "little"))
                    patch("case_data", b"".join(seed_case(*case) for case in batch))

                ram = vector.run(seed, counter=4_000_000)
                results = ram.data("result_data", len(batch) * RECORD)
                for index, case in enumerate(batch):
                    got = results[index * RECORD:(index + 1) * RECORD]
                    expected = expected_case(*case)
                    assert got == expected, (target, case, got.hex(), expected.hex())
            print(f"{target} clock shift: {len(cases)} cases, state/day/notify/ABI passed")


if __name__ == "__main__":
    main()
