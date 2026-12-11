#!/usr/bin/env python3
"""Run the resident AT line reader (esp_at.c read_line) on a Z80 against a C
model, with the real UART ring wrappers and stubbed UART/frame backends."""

from __future__ import annotations

import random
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_mqtt_drain_res import RAW_PLATFORM, UART_DATA, Uart, harness


LINE_MAX = 48
LINE_SEED = bytes(0x40 + i for i in range(LINE_MAX + 1))
LINE_DATA = f"""
_line_pos: DEFB 0
_line_buf: DEFS {LINE_MAX}
line_guard: DEFB 0
"""


@dataclass
class LineCase:
    name: str
    frames: int = 0
    pos: int = 0
    buf: bytes = LINE_SEED
    uart: dict = field(default_factory=dict)
    raw: bool = False


def read_line_model(case: LineCase, uart: Uart, next_target: bool):
    """esp_at.c read_line plus reset_line_buf."""
    buf = bytearray(case.buf)
    state = {"pos": case.pos}
    frames = case.frames

    def reset() -> None:
        state["pos"] = 0
        buf[0:6] = bytes(6)

    def done(value: int):
        return value, state["pos"], bytes(buf)

    while True:
        budget = 255
        while budget != 0:
            budget -= 1
            if not uart.ready():
                break
            c = uart.read()
            pos = state["pos"]
            if c == 13:
                continue
            if c == 10:
                if pos == LINE_MAX:
                    reset()
                    continue
                if pos != 0:
                    buf[pos] = 0
                    state["pos"] = 0
                    return done(int(uart.err == 0) if next_target else 1)
                continue
            if pos < LINE_MAX - 1:
                buf[pos] = c
                state["pos"] = pos + 1
            else:
                state["pos"] = LINE_MAX
        if next_target and uart.err:
            reset()
            return done(0)
        if frames == 0:
            return done(0)
        frames -= 1
        uart.wait_frame()
        if frames == 0:
            return done(0)


LINE_CASES = (
    LineCase("cr-ignored", uart={"hw": b"AB\r\nX"}),
    LineCase("empty-lines", uart={"hw": b"\n\r\nOK\n"}),
    LineCase("len-47", uart={"hw": b"A" * 47 + b"\n"}),
    LineCase("len-48-dropped", uart={"hw": b"B" * 48 + b"\nC\n"}),
    LineCase("saturated-start", pos=48, uart={"hw": b"xyz\nQ\n"}),
    LineCase("pos-47-overflow", pos=47, uart={"hw": b"q\nR\n"}),
    LineCase("partial", uart={"hw": b"PART"}),
    LineCase("frames-0-idle"),
    LineCase("frames-1-inject", frames=1, uart={"inject": b"L1\n", "inject_at": 1}),
    LineCase("frames-2-inject", frames=2, uart={"inject": b"L1\n", "inject_at": 1}),
    LineCase("frames-3-inject-2", frames=3, uart={"inject": b"L2\n", "inject_at": 2}),
    LineCase("frames-5-idle", frames=5),
    LineCase("frames-16bit-idle", frames=0x0101),
    LineCase("budget-255", uart={"hw": b"\r" * 255 + b"OK\n"}),
    LineCase("budget-255-next-frame", frames=2, uart={"hw": b"\r" * 255 + b"OK\n"}),
    LineCase("ring-line", uart={"ring": b"R1\n", "head": 0xFF}),
    LineCase("ring-hw-mix", uart={"ring": b"AB", "hw": b"C\n"}),
    LineCase("resume-mid-line", pos=3, uart={"hw": b"d\n"}),
    LineCase("nul-byte", uart={"hw": b"A\0B\n"}),
    LineCase("latched", frames=2, uart={"hw": b"AB\n", "err": 4}),
    LineCase("error-on-ready", frames=2, uart={"hw": b"AB\n", "err_ready_at": 2}),
    LineCase("error-on-read", frames=2, uart={"hw": b"AB\n", "err_read_at": 2}),
    LineCase("error-idle", frames=3, uart={"err_ready_at": 2}),
    LineCase("raw-newline-ok", raw=True, uart={"hw": b"AB\n"}),
    LineCase("raw-newline-error", raw=True, uart={"hw": b"AB\n", "err_read_at": 3}),
)


def random_line_cases(count: int) -> list[LineCase]:
    rng = random.Random(0xA7E5)
    alphabet = b"ab\r\n\n\0" + bytes(range(0x20, 0x7F))
    cases = []
    for i in range(count):

        def text(n: int) -> bytes:
            return bytes(rng.choice(alphabet) for _ in range(n))

        hw_len = rng.choice((0, 3, 30, 60, 300))
        cases.append(
            LineCase(
                f"random-{i}",
                frames=rng.choice((0, 1, 2, 3)),
                pos=rng.choice((0, 0, 5, 46, 47, 48)),
                uart={
                    "ring": text(rng.choice((0, 0, 4, 50))),
                    "head": rng.randrange(256),
                    "hw": text(hw_len),
                    "inject": text(rng.choice((0, 5, 60))),
                    "inject_at": rng.choice((0, 1, 2)),
                    "err_ready_at": rng.choice((0, 0, 0, 1, 3, 40)),
                    "err_read_at": rng.choice((0, 0, 0, 1, 3, 40)),
                    "err": rng.choice((0, 0, 0, 0, 4)),
                },
            )
        )
    return cases


def run_target(label: str, next_target: bool, defines: tuple[str, ...]) -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_read_line_") as name:
        tmp = Path(name)
        reader = compile_functions(
            "src/spectrum/transport/esp_at.c",
            ("read_line", "reset_line_buf"),
            defines,
            tmp,
        )
        assert "_spectrum_uart_ready" in reader and "(ix" not in reader, reader
        names = ("spectrum_uart_ready", "spectrum_uart_read")
        error = ("spectrum_uart_error",) if next_target else ()
        platform = compile_functions(
            "src/spectrum/platform/platform.c",
            names + error,
            defines,
            tmp,
        )
        raw_error = (
            compile_functions(
                "src/spectrum/platform/platform.c",
                error,
                defines,
                tmp,
            )
            if error
            else ""
        )
        asm_defines = [d[2:] for d in defines]
        common = harness("_read_line") + reader + UART_DATA + LINE_DATA
        vectors = {
            False: Vector(tmp, "read_line", common + platform, asm_defines),
            True: Vector(
                tmp, "read_line_raw", common + RAW_PLATFORM + raw_error, asm_defines
            ),
        }
        cases = list(LINE_CASES) + random_line_cases(40)
        for case in cases:
            uart = Uart(next_target, raw=case.raw, **case.uart)

            def seed(patch) -> None:
                uart.seed(patch)
                patch("arg", case.frames.to_bytes(2, "little"))
                patch("_line_pos", bytes((case.pos,)))
                patch("_line_buf", case.buf)

            ram = vectors[case.raw].run(seed, counter=8_000_000)
            model = Uart(next_target, raw=case.raw, **case.uart)
            want = read_line_model(case, model, next_target)
            got = (
                ram.byte("return_value"),
                ram.byte("_line_pos"),
                ram.data("_line_buf", LINE_MAX + 1),
            )
            where = f"read_line {label} {case.name}"
            assert got[:2] == want[:2], (where, got[:2], want[:2])
            assert got[2] == want[2], (where, got[2], want[2])
            assert ram.uart() == model.observed(), (where, ram.uart(), model.observed())
            assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (where, ram.abi())
        return len(cases)


def main() -> int:
    for label, next_target, defines in TARGETS:
        count = run_target(label, next_target, defines)
        print(f"Resident AT read_line ASM vector passed ({label}, {count} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
