#!/usr/bin/env python3
"""Compare Setup timezone changes and notice waits with app.c's C reference."""

from itertools import product
from pathlib import Path

import c2asm_calls as calls
from c2asm_calls import Case, Stub
from c2asm_vectors import ALL_TARGETS, compile_functions

APPLY, WAIT = ENTRIES = ("spectrum_setup_apply_timezone", "wait_notice_frames")
ZONE, FLAGS = "_netchesszx_timezone", "_setup_restart_requested"
BREAK = 0x8A


def stubs(label: str) -> list[Stub]:
    return [
        Stub("spectrum_net_clock_retry_cancel"),
        Stub("netchesszx_setup_time_commit"),
        Stub("spectrum_net_runtime_clock_ready"),
        Stub("spectrum_app_shift_clock", "L"),
        Stub("clock_sync_run" if label == "Classic" else "spectrum_net_sync_time"),
        Stub("spectrum_net_clock_retry_start"),
        Stub("spectrum_frame_wait"),
        Stub("spectrum_net_background_drain_clock"),
        Stub("spectrum_gui_tick"),
        Stub("spectrum_input_poll_event"),
    ]


def with_frame(label: str, module: str, tmp: Path) -> str:
    # Log the actual wait/drain/tick sequence inside the shared helper.
    flags = next(flags for name, _, flags in ALL_TARGETS if name == label)
    return module + compile_functions(
        "src/spectrum/app/net_runtime.c",
        ("spectrum_net_runtime_wait_frame",),
        flags,
        tmp,
    )


def cases(label: str) -> list[Case]:
    out = []
    zones = (-11, 13, 127)
    for old, new, flags in product(zones, zones, (0, 2, 0x85, 0x87)):
        for commit, ready in ((0, 0), (1, 0), (1, 1)):
            out.append(
                Case(
                    APPLY,
                    hl=0x5A00 | (old & 255),
                    ret=0,
                    init={ZONE: bytes([old & 255]), FLAGS: bytes([flags])},
                    calls=[
                        (0, {}),
                        (0xA500 | commit, {ZONE: bytes([new & 255])}),
                        (0xA500 | ready, {}),
                    ],
                )
            )
    # Each cancellable frame calls wait, drain, tick, drain, poll in order.
    out.append(Case(WAIT, hl=1))
    for enabled, frame in ((0, 1), (1, 1), (1, 250)):
        out.append(
            Case(
                WAIT,
                hl=0x5A00 | enabled,
                calls=[(0x5A89, {})] * (5 * frame - 1) + [(BREAK, {})],
            )
        )
    return out


if __name__ == "__main__":
    calls.check(
        "app_wait",
        calls.SOURCE,
        ENTRIES,
        ENTRIES,
        "-DAPP_WAIT_ASM=0",
        stubs=stubs,
        cases=cases,
        prepare_asm=with_frame,
        watch=lambda label: [(ZONE, 1), (FLAGS, 1)],
        extra=f"{ZONE}: DEFB 0\n{FLAGS}: DEFB 0\n",
        defines=("-DATLAS_PGN_TEXT",),
        mutants=(
            (r"call\s+_spectrum_net_clock_retry_cancel", "nop"),
            (r"_spectrum_app_shift_clock", "_spectrum_net_clock_retry_start"),
            (r"call\s+_spectrum_net_runtime_wait_frame", "nop"),
            (r"call\s+_spectrum_input_poll_event", "ld l,0"),
        ),
    )
