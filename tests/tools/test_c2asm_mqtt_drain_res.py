#!/usr/bin/env python3
"""Run the resident MQTT UART pump (net.c) on a Z80 against a C model.

The production net.c and platform.c are compiled with zcc; the pump and the
real UART ring wrappers are extracted from that output and driven by stubbed
_net_uart_ready/_net_uart_read backends on Classic and Next. SpectraNext
drains a socket instead: its ASM and its C body run with the same scripted
spxn_poll/spxn_recv, and every register those stubs return is scrambled.
"""

from __future__ import annotations

import random
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from c2asm_calls import helpers
from c2asm_vectors import ALL_TARGETS, TARGETS, Vector, compile_functions

HW_MAX = 768
UART_RING = 0x5B00  # NETCHESSZX_LOWRAM_UART_RING_ADDR: page-aligned


# HW FIFO with 16-bit indices; error latch injected on the Nth backend call.
# Every stub trashes A/BC/DE/H like any C callee may.
UART_STUBS = r"""
_net_uart_ready:
    ld hl,(ready_calls)
    inc hl
    ld (ready_calls),hl
    ld de,(err_ready_at)
    or a
    sbc hl,de
    jr nz,uart_stub_ready_ok
    ld a,4
    ld (_net_uart_rx_error),a
uart_stub_ready_ok:
    ld hl,(hw_pos)
    ld de,(hw_avail)
    or a
    sbc hl,de
    ld l,0
    jr z,uart_stub_trash
    ld l,1
    jr uart_stub_trash
_net_uart_read:
    ld hl,(read_calls)
    inc hl
    ld (read_calls),hl
    ld de,(err_read_at)
    or a
    sbc hl,de
    jr nz,uart_stub_read_ok
    ld a,4
    ld (_net_uart_rx_error),a
uart_stub_read_ok:
    ld hl,(hw_pos)
    ld de,(hw_avail)
    or a
    sbc hl,de
    ld l,0
    jr z,uart_stub_trash
    ld hl,(hw_pos)
    ld de,hw_data
    add hl,de
    ld a,(hl)
    ld hl,(hw_pos)
    inc hl
    ld (hw_pos),hl
    ld l,a
uart_stub_trash:
    ld bc,0xdead
    ld de,0xbeef
    ld h,0x5a
    ld a,0x77
    ret
_net_wait_frame:
    ld hl,(wait_calls)
    inc hl
    ld (wait_calls),hl
    ld de,(inject_at)
    or a
    sbc hl,de
    jr nz,uart_stub_trash
    ld hl,(inject_avail)
    ld (hw_avail),hl
    jr uart_stub_trash
"""

# Raw platform: no ring and no latch masking, so a latch can coincide with a
# returned byte (reaches the Next post-newline check in read_line).
RAW_PLATFORM = r"""
_spectrum_uart_ready:
    jp _net_uart_ready
_spectrum_uart_read:
    jp _net_uart_read
"""

UART_DATA = f"""
defc _uart_ring = {UART_RING}
test_result: DEFB 255
arg: DEFW 0
return_value: DEFB 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
_uart_ring_head: DEFB 0
_uart_ring_tail: DEFB 0
_net_uart_rx_error: DEFB 0
hw_pos: DEFW 0
hw_avail: DEFW 0
err_ready_at: DEFW 0
err_read_at: DEFW 0
ready_calls: DEFW 0
read_calls: DEFW 0
wait_calls: DEFW 0
inject_at: DEFW 0
inject_avail: DEFW 0
uart_ring_seed: DEFS 256
hw_data: DEFS {HW_MAX}
"""


def harness(call: str) -> str:
    return (
        f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,uart_ring_seed
    ld de,_uart_ring
    ld bc,256
    ldir
    ld ix,0x1234
    ld iy,0x5c3a
    ld bc,0x5555
    ld de,0x6666
    ld hl,(arg)
    call {call}
    ld a,l
    ld (return_value),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""
        + UART_STUBS
    )


@dataclass
class Uart:
    """C model of spectrum_uart_ready/read over the stubbed backend."""

    next_target: bool
    raw: bool = False
    ring: bytes = b""
    head: int = 0
    hw: bytes = b""
    inject: bytes = b""
    inject_at: int = 0
    err_ready_at: int = 0
    err_read_at: int = 0
    err: int = 0
    pending: bytearray = field(init=False)
    pos: int = field(init=False, default=0)
    avail: int = field(init=False)
    ready_calls: int = field(init=False, default=0)
    read_calls: int = field(init=False, default=0)
    wait_calls: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        self.pending = bytearray(self.ring)
        self.avail = len(self.hw)
        self.data = self.hw + self.inject
        assert len(self.data) <= HW_MAX and len(self.ring) < 256

    def net_ready(self) -> int:
        self.ready_calls += 1
        if self.ready_calls == self.err_ready_at:
            self.err = 4
        return int(self.pos != self.avail)

    def net_read(self) -> int:
        self.read_calls += 1
        if self.read_calls == self.err_read_at:
            self.err = 4
        if self.pos == self.avail:
            return 0
        self.pos += 1
        return self.data[self.pos - 1]

    def ready(self) -> int:
        if self.raw:
            return self.net_ready()
        if self.next_target and self.err:
            return 0
        if self.pending:
            return 1
        ready = self.net_ready()
        return 0 if self.next_target and self.err else ready

    def read(self) -> int:
        if self.raw:
            return self.net_read()
        if self.next_target and self.err:
            return 0
        if self.pending:
            self.head = (self.head + 1) & 0xFF
            return self.pending.pop(0)
        value = self.net_read()
        return 0 if self.next_target and self.err else value

    def wait_frame(self) -> None:
        self.wait_calls += 1
        if self.wait_calls == self.inject_at:
            self.avail = len(self.data)

    def seed(self, patch) -> None:
        ring = bytearray([0xEE]) * 256
        for i, value in enumerate(self.ring):
            ring[(self.head + i) & 0xFF] = value
        patch("uart_ring_seed", bytes(ring))
        patch("_uart_ring_head", bytes((self.head,)))
        patch("_uart_ring_tail", bytes(((self.head + len(self.ring)) & 0xFF,)))
        patch("_net_uart_rx_error", bytes((self.err,)))
        patch("hw_data", self.data.ljust(HW_MAX, b"\0"))
        for label, value in (
            ("hw_avail", len(self.hw)),
            ("inject_avail", len(self.data)),
            ("inject_at", self.inject_at),
            ("err_ready_at", self.err_ready_at),
            ("err_read_at", self.err_read_at),
        ):
            patch(label, value.to_bytes(2, "little"))

    def observed(self) -> dict:
        return {
            "head": self.head,
            "err": self.err,
            "hw_pos": self.pos,
            "ready_calls": self.ready_calls,
            "read_calls": self.read_calls,
            "wait_calls": self.wait_calls,
        }


STREAM_MAX = 223
STREAM_SEED = bytes((0xC3 ^ i) & 0xFF for i in range(STREAM_MAX + 1))


@dataclass
class DrainCase:
    name: str
    budget: int = 64
    active: int = 1
    discard: int = 0
    length: int = 0
    uart: dict = field(default_factory=dict)


def drain_model(case: DrainCase, uart: Uart) -> tuple[int, int, int, bytes]:
    """net.c mqtt_drain_uart_budget, UART branch."""
    stream = bytearray(STREAM_SEED)
    length, discard, budget, any_byte = case.length, case.discard, case.budget, 0
    if not case.active:
        return 0, length, discard, bytes(stream)
    while budget != 0:
        budget -= 1
        if not uart.ready():
            break
        if discard != 0:
            uart.read()
            discard -= 1
            any_byte = 1
            continue
        if length >= STREAM_MAX:
            return 2, length, discard, bytes(stream)
        stream[length] = uart.read()
        length += 1
        any_byte = 1
    return any_byte, length, discard, bytes(stream)


DRAIN_CASES = (
    DrainCase("inactive", active=0, uart={"hw": b"AB"}),
    DrainCase("budget-zero", budget=0, uart={"hw": b"AB"}),
    DrainCase("empty"),
    DrainCase("budget-exhausted", budget=3, uart={"hw": b"ABCDE"}),
    DrainCase("hw-append", length=5, uart={"hw": b"HELLO"}),
    DrainCase("ring-then-hw", uart={"ring": b"AB", "hw": b"CD"}),
    DrainCase("ring-wrap", uart={"ring": b"XYZ", "head": 0xFE}),
    DrainCase("discard-then-store", discard=2, uart={"hw": b"xyAB"}),
    DrainCase("discard-budget", budget=3, discard=5, uart={"hw": b"12345"}),
    DrainCase("discard-16bit", discard=0x0102, uart={"hw": bytes(70)}),
    DrainCase("discard-then-full", discard=1, length=223, uart={"hw": b"QZ"}),
    DrainCase("full-pending", length=223, uart={"hw": b"A"}),
    DrainCase("full-pending-ring", length=223, uart={"ring": b"A"}),
    DrainCase("full-idle", length=223),
    DrainCase("fills-then-pending", length=222, uart={"ring": b"AB"}),
    DrainCase("fills-then-idle", length=222, uart={"hw": b"A"}),
    DrainCase("fills-from-empty", budget=255, uart={"hw": bytes(range(230))}),
    DrainCase("budget-255", budget=255, uart={"hw": bytes(200)}),
    DrainCase("latched", uart={"hw": b"AB", "err": 4}),
    DrainCase("error-on-ready", uart={"hw": b"ABC", "err_ready_at": 2}),
    DrainCase("error-on-read", uart={"hw": b"ABC", "err_read_at": 2}),
)


def random_drain_cases(count: int) -> list[DrainCase]:
    rng = random.Random(0xC2A5)
    cases = []
    for i in range(count):
        ring = bytes(rng.randrange(256) for _ in range(rng.choice((0, 0, 3, 40))))
        hw = bytes(rng.randrange(256) for _ in range(rng.choice((0, 5, 64, 300))))
        cases.append(
            DrainCase(
                f"random-{i}",
                budget=rng.choice((0, 1, 2, 63, 64, 65, 255)),
                active=rng.choice((0, 1, 1, 1)),
                discard=rng.choice((0, 0, 0, 1, 3, 70, 0x100)),
                length=rng.choice((0, 0, 100, 200, 221, 222, 223)),
                uart={
                    "ring": ring,
                    "head": rng.randrange(256),
                    "hw": hw,
                    "err_ready_at": rng.choice((0, 0, 0, 1, 2, 9)),
                    "err_read_at": rng.choice((0, 0, 0, 1, 2, 9)),
                    "err": rng.choice((0, 0, 0, 0, 4)),
                },
            )
        )
    return cases


DRAIN_DATA = f"""
_mqtt_stream_active: DEFB 0
_mqtt_stream_len: DEFB 0
_mqtt_discard_remaining: DEFW 0
_mqtt_stream: DEFS {STREAM_MAX}
stream_guard: DEFB 0
"""


def run_target(label: str, next_target: bool, defines: tuple[str, ...]) -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_drain_") as name:
        tmp = Path(name)
        drain = compile_functions(
            "src/spectrum/transport/net.c",
            ("mqtt_drain_uart_budget",),
            defines,
            tmp,
        )
        assert "_spectrum_uart_ready" in drain and "(ix" not in drain, drain
        platform = compile_functions(
            "src/spectrum/platform/platform.c",
            ("spectrum_uart_ready", "spectrum_uart_read"),
            defines,
            tmp,
        )
        vector = Vector(
            tmp,
            "mqtt_drain",
            harness("_mqtt_drain_uart_budget")
            + drain
            + platform
            + UART_DATA
            + DRAIN_DATA,
            [d[2:] for d in defines],
        )
        cases = list(DRAIN_CASES) + random_drain_cases(40)
        for case in cases:
            uart = Uart(next_target, **case.uart)

            def seed(patch) -> None:
                uart.seed(patch)
                patch("arg", case.budget.to_bytes(2, "little"))
                patch("_mqtt_stream_active", bytes((case.active,)))
                patch("_mqtt_stream_len", bytes((case.length,)))
                patch("_mqtt_discard_remaining", case.discard.to_bytes(2, "little"))
                patch("_mqtt_stream", STREAM_SEED)

            ram = vector.run(seed, counter=400_000)
            model = Uart(next_target, **case.uart)
            want = drain_model(case, model)
            got = (
                ram.byte("return_value"),
                ram.byte("_mqtt_stream_len"),
                ram.word("_mqtt_discard_remaining"),
                ram.data("_mqtt_stream", STREAM_MAX + 1),
            )
            where = f"MQTT drain {label} {case.name}"
            assert got[:3] == want[:3], (where, got[:3], want[:3])
            assert got[3] == want[3], where
            assert ram.uart() == model.observed(), (where, ram.uart(), model.observed())
            assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (where, ram.abi())
        return len(cases) + run_wrappers(label, next_target, platform, tmp, defines)


WRAPPER_STATES = (
    {}, {"hw": b"A"}, {"ring": b"R", "hw": b"A"}, {"ring": b"R", "head": 0xFF},
    {"ring": b"R", "err": 4}, {"hw": b"A", "err": 4},
    {"hw": b"A", "err_ready_at": 1}, {"hw": b"A", "err_read_at": 1},
    {"err_ready_at": 1}, {"err_read_at": 1},
)


def run_wrappers(label: str, next_target: bool, platform: str, tmp: Path,
                 defines: tuple[str, ...]) -> int:
    """spectrum_uart_ready/read called directly, without the other first."""
    count = 0
    for entry in ("ready", "read"):
        vector = Vector(
            tmp, f"uart_{entry}",
            harness(f"_spectrum_uart_{entry}") + platform + UART_DATA,
            [d[2:] for d in defines],
        )
        for state in WRAPPER_STATES:
            uart = Uart(next_target, **state)
            ram = vector.run(uart.seed, counter=10_000)
            model = Uart(next_target, **state)
            want = model.ready() if entry == "ready" else model.read()
            where = f"UART {entry} {label} {state}"
            assert ram.byte("return_value") == want, (where, ram.byte("return_value"))
            assert ram.uart() == model.observed(), (where, ram.uart(), model.observed())
            assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (where, ram.abi())
            count += 1
    return count


def run_background_pump() -> int:
    """Compare the Next producer with its compiled C body, including a full ring."""
    defines = TARGETS[1][2]
    cases = [
        {"head": head, "ring": bytes(range(length)), "hw": bytes(range(256)) * 2}
        for head in (0, 127, 255) for length in (0, 1, 254, 255)
    ]
    cases += [
        {"head": 255, "hw": b"\0AB", **fault}
        for fault in ({}, {"err": 4}, {"err_ready_at": 1},
                      {"err_ready_at": 3}, {"err_read_at": 1}, {"err_read_at": 3})
    ]
    cases.append({})
    with tempfile.TemporaryDirectory(prefix="uart_pump_") as directory:
        tmp = Path(directory)
        vectors = []
        for native in (0, 1):
            body = compile_functions(
                "src/spectrum/platform/platform.c", ("spectrum_uart_background_pump",),
                defines + (f"-DUART_PUMP_ASM={native}",), tmp,
            )
            vectors.append(Vector(
                tmp, f"uart_pump_{native}",
                harness("_spectrum_uart_background_pump") + body + UART_DATA,
                [d[2:] for d in defines],
            ))
        for case in cases:
            results = []
            for vector in vectors:
                ram = vector.run(Uart(True, **case).seed, counter=200_000)
                assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (case, ram.abi())
                results.append((ram.uart(), ram.byte("_uart_ring_tail"),
                                ram.data("_uart_ring", 256)))
            assert results[0] == results[1], (case, results)
    return len(cases)


SOCKET_HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,(arg)
    call _mqtt_drain_uart_budget
    ld a,l
    ld (return_value),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    xor a
    ld (test_result),a
test_done:
    jp test_done
_spxn_poll:
    ld a,'P'
    call log_call
    ld hl,(poll_result)
scramble:
    ld a,0xa7
    ld bc,0xdead
    ld de,0xbeef
    or a
    scf
    ret
; Callee: int16_t spxn_recv(void *buffer, uint16_t length).
_spxn_recv:
    ld a,'R'
    call log_call
    pop hl
    pop de
    pop bc
    push hl
    ld (recv_buffer),de
    ld (recv_length),bc
    ld bc,(recv_result)
    bit 7,b
    jr nz,recv_return
    ld a,b
    or c
    jr z,recv_return
    ld hl,recv_data
    ldir
recv_return:
    ld hl,(recv_result)
    jr scramble
_mqtt_abort_stream_mode:
    ld a,'A'
    call log_call
    xor a
    ld (_mqtt_stream_active),a
    ld hl,0x5a5a
    jr scramble
log_call:
    ld hl,(calls_end)
    ld (hl),a
    inc hl
    ld (calls_end),hl
    ret
test_result: DEFB 255
arg: DEFW 0
return_value: DEFB 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
poll_result: DEFW 0
recv_result: DEFW 0
recv_buffer: DEFW 0
recv_length: DEFW 0
calls_end: DEFW calls
calls: DEFS 8
_mqtt_stream_active: DEFB 0
_mqtt_stream_len: DEFB 0
_mqtt_discard_remaining: DEFW 0
recv_data: DEFS 256
_mqtt_stream: DEFS {STREAM_MAX}
stream_guard: DEFB 0
"""
SOCKET_STATE = (
    "return_value", "saved_sp", "saved_ix", "saved_iy", "recv_buffer",
    "recv_length", "calls", "_mqtt_stream_active", "_mqtt_stream_len",
    "_mqtt_discard_remaining",
)
# (pattern, replacement): each must match once in the ASM and fail.
SOCKET_MUTANTS = (
    (r"bit\s+7,h", "bit 7,l"),
    (r"and\s+0x86", "and 0x84"),
    (r"and\s+0x86", "and 0x06"),
    (r"bit\s+2,a", "bit 1,a"),
    (r"cp\s+223", "cp 224"),
    (r"sub\s+32", "sub 31"),
    (r"jr\s+nc,mqtt_drain_recv", "jr c,mqtt_drain_recv"),
    (r"(ld\s+\(_mqtt_discard_remaining\)),hl", r"\1,bc"),
    (r"(sbc\s+hl,bc\s+ld\s+\(_mqtt_discard)", r"add hl,bc\n ld (_mqtt_discard"),
    (r"inc\s+c", "nop"),
    (r"add\s+a,c", "add a,b"),
    (r"call\s+_mqtt_abort_stream_mode", "nop"),
)


def socket_cases() -> list[dict]:
    """Returned lengths follow spxn_recv's contract: at most the asked room."""
    rng = random.Random(0x5350)
    cases = []
    for flags in (4, 4, 4, 0x86, -1, 0, 0x79, 2, 0x80, -257):
        for length in (0, 160, 222, 223):
            for discard in (0, 1, 64, 0x100) if flags & 4 else (0,):
                budget = rng.choice((1, 63, 64, 64, 64, 255))
                room = min(budget, discard or STREAM_MAX - length)
                cases.append({
                    "arg": budget, "poll_result": flags & 0xFFFF,
                    "recv_result": rng.choice(
                        (room, room, 1, rng.randint(1, max(room, 1)), 0, -1 & 0xFFFF)
                    ) if room else 0,
                    "_mqtt_stream_active": 1,
                    "_mqtt_stream_len": length,
                    "_mqtt_discard_remaining": discard,
                })
    return cases + [{**cases[0], "_mqtt_stream_active": 0}]


def run_socket(defines: tuple[str, ...]) -> str:
    data = bytes((i * 7 + 1) & 0xFF for i in range(256))
    cases = socket_cases()

    def run(vector: Vector, case: dict) -> tuple:
        def seed(patch) -> None:
            for label, value in case.items():
                size = 1 if label in ("_mqtt_stream_active", "_mqtt_stream_len") else 2
                patch(label, value.to_bytes(size, "little"))
            patch("recv_data", data)
            patch("_mqtt_stream", STREAM_SEED)

        ram = vector.run(seed, counter=100_000)
        assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (case, ram.abi())
        return tuple(ram.data(label, 8 if label == "calls" else 2)
                     if label not in ("return_value", "_mqtt_stream_active",
                                      "_mqtt_stream_len") else ram.byte(label)
                     for label in SOCKET_STATE) + (ram.data("_mqtt_stream", STREAM_MAX + 1),)

    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_socket_") as directory:
        tmp = Path(directory)
        bodies = [
            compile_functions(
                "src/spectrum/transport/net.c", ("mqtt_drain_uart_budget",),
                defines + (f"-DMQTT_DRAIN_ASM={native}",), tmp,
            ).split("\n\tSECTION ", 1)[0]
            for native in (0, 1)
        ]
        assert "mqtt_drain_readable:" not in bodies[0] and "mqtt_drain_readable:" in bodies[1]
        c_vector, asm_vector = (
            Vector(tmp, f"socket_{i}", SOCKET_HARNESS + body + helpers(), ["__SDCC_IX"])
            for i, body in enumerate(bodies)
        )
        want = [run(c_vector, case) for case in cases]
        for case, expected in zip(cases, want):
            got = run(asm_vector, case)
            assert got == expected, (case, got, expected)
        calls = {w[SOCKET_STATE.index("calls")].rstrip(b"\0") for w in want}
        assert calls == {b"", b"P", b"PA", b"PR", b"PRA"}, calls
        for n, (pattern, replacement) in enumerate(SOCKET_MUTANTS):
            mutated, count = re.subn(pattern, replacement, bodies[1])
            assert count == 1, (pattern, count)
            mutant = Vector(
                tmp, f"socket_mutant_{n}", SOCKET_HARNESS + mutated + helpers(), ["__SDCC_IX"]
            )
            for case, expected in zip(cases, want):
                try:
                    if run(mutant, case) != expected:
                        break
                except AssertionError:
                    break
            else:
                raise AssertionError(f"mutant {pattern!r} -> {replacement!r} survived")
    return f"{len(cases)} cases, {len(SOCKET_MUTANTS)} mutants caught"


def main() -> int:
    for _label, _next, defines in ALL_TARGETS[len(TARGETS):]:
        print(f"SpectraNext MQTT socket drain: ASM = C ({run_socket(defines)})")
    for label, next_target, defines in TARGETS:
        count = run_target(label, next_target, defines)
        print(f"Resident MQTT UART pump ASM vector passed ({label}, {count} cases)")
    print(f"Next background UART pump C/ASM passed ({run_background_pump()} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
