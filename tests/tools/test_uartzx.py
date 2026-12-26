#!/usr/bin/env python3
"""Run the shipped UART adapters and UartZX cores against their port contracts."""
from __future__ import annotations

from collections import deque
from pathlib import Path
import subprocess
import tempfile
import sys
import unittest

sys.path.append(str(Path(__file__).resolve().parents[2] / "build" / "pychess"))
import z80

from asm_harness import ROOT, assemble_vector, required_tool, symbol_address


class Ports:
    def __init__(self, next_target):
        self.next = next_target
        self.register = 0
        self.nextreg = 0
        self.timing = 0
        self.hz60 = False
        self.board = 0
        self.selected = 0
        self.frames = [0x18, 0x18]
        self.divisors = [0, 0]
        self.prescaler_writes = 0
        self.select_writes = []
        self.control_accesses = []
        self.rx = deque()
        self.tx = bytearray()
        self.busy = False
        self.errors = 0
        self.tag = 0
        self.polls = 0
        self.pumps = 0
        self.pump_hook = None
        self.status_hook = None
        self.tx_hook = None
        self.rx_reads = 0
        self.io_stack = []

    @property
    def divisor(self):
        return self.divisors[0]

    def control_access(self, port):
        if port in (0x243B, 0x253B, 0x153B, 0x163B):
            self.control_accesses.append((port, self.cpu.iff1))

    def inp(self, port):
        self.io_stack.append(0xFF00 - self.cpu.sp)
        self.adapter.stack_peak = max(self.adapter.stack_peak, self.io_stack[-1])
        if self.next:
            self.control_access(port)
            if port == 0x243B:
                return self.nextreg
            if port == 0x253B:
                if self.nextreg == 0x0F:
                    return self.board
                return self.timing if self.nextreg == 0x11 else 4 * self.hz60
            if port == 0x153B:
                return self.selected * 0x40
            if port == 0x163B:
                return self.frames[self.selected]
            if port == 0x133B:
                self.polls += 1
                if self.status_hook:
                    self.status_hook()
                status = bool(self.rx) | (2 * self.busy) | self.errors | self.tag
                self.errors = 0
                return status
            assert port == 0x143B, hex(port)
        else:
            assert port == 0xFD3B, hex(port)
            if self.register == 0xC7:
                self.polls += 1
                if self.status_hook:
                    self.status_hook()
                return (0x80 * bool(self.rx)) | (0x40 * self.busy)
            assert self.register == 0xC6
        assert self.rx, "read from empty receiver"
        self.rx_reads += 1
        return self.rx.popleft()

    def out(self, port, value):
        self.io_stack.append(0xFF00 - self.cpu.sp)
        self.adapter.stack_peak = max(self.adapter.stack_peak, self.io_stack[-1])
        if port == 0xFEFE:
            self.pumps += 1
            if self.pump_hook:
                self.pump_hook()
            return
        if self.next:
            self.control_access(port)
            if port == 0x243B:
                self.nextreg = value
                return
            if port == 0x153B:
                self.selected = (value >> 6) & 1
                self.prescaler_writes += bool(value & 0x10)
                self.select_writes.append(value)
                return
            if port == 0x163B:
                self.frames[self.selected] = value
                if value & 0x80:
                    self.rx.clear()
                return
            if port == 0x143B:
                divisor = self.divisors[self.selected]
                if value & 0x80:
                    divisor = (divisor & 0x7F) | ((value & 0x7F) << 7)
                else:
                    divisor = (divisor & 0x3F80) | value
                self.divisors[self.selected] = divisor
                return
            assert port == 0x133B, hex(port)
        else:
            if port == 0xFC3B:
                self.register = value
                return
            assert port == 0xFD3B and self.register == 0xC6
        assert not self.busy, "write to busy/full transmitter"
        self.tx.append(value)
        if self.tx_hook:
            self.tx_hook()


class Adapter:
    def __init__(self, image, symbols, next_target):
        self.ports = Ports(next_target)
        self.symbols = symbols
        self.cpu = z80.Z80Machine()
        self.ports.cpu = self.cpu
        self.ports.adapter = self
        self.cpu.set_memory_block(0x8000, image)
        self.cpu.set_input_callback(self.ports.inp)
        self.cpu.set_output_callback(self.ports.out)
        self.cpu.set_breakpoint(0)
        self.cpu.ix = 0x1234
        self.cpu.iy = 0x5C3A
        self.stack_peak = 0
        self.stack_probes = set()
        if next_target:
            latch = symbol_address(symbols, "uart_latch_rx_error")
            assert bytes(self.cpu.memory[latch:latch + 2]) == b"\xf5\xe5"  # PUSH AF/HL
            self.stack_probes.add(latch + 2)
            self.cpu.set_breakpoint(latch + 2)

    def byte(self, name):
        return self.cpu.memory[symbol_address(self.symbols, name)]

    def budget(self, value=None):
        address = symbol_address(self.symbols, "_net_uart_tx_budget")
        if value is not None:
            self.cpu.memory[address:address + 2] = value.to_bytes(2, "little")
        return int.from_bytes(self.cpu.memory[address:address + 2], "little")

    def try_write(self, byte):
        self.call("uart_try_write", byte, accumulator=byte)
        return self.cpu.f & 1

    def call(self, name, byte=0, accumulator=None):
        self.cpu.hl = byte
        if accumulator is not None:
            self.cpu.a = accumulator
        self.cpu.sp = 0xFF00
        self.cpu.memory[0xFF00:0xFF02] = b"\0\0"
        self.cpu.pc = symbol_address(self.symbols, name)
        self.stack_peak = 0
        self.ports.io_stack.clear()
        for _ in range(20):
            self.cpu.ticks_to_stop = 100_000
            self.cpu.run()
            if self.cpu.pc == 0:
                break
            if self.cpu.pc in self.stack_probes:
                self.stack_peak = max(self.stack_peak, 0xFF00 - self.cpu.sp)
                self.cpu.step_over_breakpoint()
        assert self.cpu.pc == 0, f"{name} did not return"
        assert (self.cpu.sp, self.cpu.ix, self.cpu.iy) == (0xFF02, 0x1234, 0x5C3A)
        return self.cpu.l


class UartZXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="netchess_uartzx_")
        cls.addClassCleanup(cls.temp.cleanup)
        tmp = Path(cls.temp.name)
        harness = tmp / "adapter.asm"
        harness.write_text("""SECTION code_user
PUBLIC _spectrum_uart_background_pump
_spectrum_uart_background_pump:
    ld bc, 0xFEFE
    out (c), a
    ld hl, 0xBEEF
    ld de, 0xDEAD
    xor a
    ret
""", encoding="ascii")
        cls.images = {}
        for backend in ("divmmc", "next"):
            binary = tmp / f"{backend}.bin"
            symbols = assemble_vector(
                required_tool("z80asm"), harness,
                [ROOT / f"asm/uart/{backend}_uart.asm"], binary,
            )
            cls.images[backend] = (binary.read_bytes(), symbols)
        binary = tmp / "next_flow.bin"
        symbols = assemble_vector(
            required_tool("z80asm"), harness,
            [ROOT / "asm/uart/next_uart.asm", ROOT / "asm/uart/next_flow.asm"], binary,
        )
        cls.flow_image = (binary.read_bytes(), symbols)
        from c2asm_vectors import compile_functions
        pump = compile_functions(
            "src/spectrum/platform/platform.c", ("spectrum_uart_background_pump",),
            ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"), tmp,
        )
        harness.write_text("""SECTION code_user
PUBLIC _spectrum_uart_background_pump
EXTERN _net_uart_ready, _net_uart_read, _net_uart_rx_error
""" + pump + """
_uart_ring EQU 0x5B00
SECTION bss_user
_uart_ring_head: DEFB 0
_uart_ring_tail: DEFB 0
""", encoding="ascii")
        binary = tmp / "next_real_pump.bin"
        symbols = assemble_vector(
            required_tool("z80asm"), harness, [ROOT / "asm/uart/next_uart.asm"], binary,
        )
        cls.real_pump_image = (binary.read_bytes(), symbols)
        classic_pump = compile_functions(
            "src/spectrum/platform/platform.c",
            ("spectrum_uart_background_pump", "spectrum_uart_ready", "spectrum_uart_read"),
            (), tmp,
        )
        harness.write_text("""SECTION code_user
PUBLIC _spectrum_uart_background_pump
EXTERN _net_uart_ready, _net_uart_read
""" + classic_pump + """
_uart_ring EQU 0x5B00
SECTION bss_user
_uart_ring_head: DEFB 0
_uart_ring_tail: DEFB 0
""", encoding="ascii")
        binary = tmp / "divmmc_real_pump.bin"
        symbols = assemble_vector(
            required_tool("z80asm"), harness, [ROOT / "asm/uart/divmmc_uart.asm"], binary,
        )
        cls.classic_pump_image = (binary.read_bytes(), symbols)
        harness.write_text("""SECTION code_user
INCLUDE "asm/vendor/uartzx/src/next_core.inc"
_test_legacy_uart_send:
    ld a, l
    call uart_write
    ld l, 0
    ret nc
    inc l
    ret
SECTION bss_user
INCLUDE "asm/vendor/uartzx/src/next_vars.inc"
""", encoding="ascii")
        binary = tmp / "next_legacy_tx.bin"
        symbols = assemble_vector(required_tool("z80asm"), harness, [], binary)
        cls.legacy_tx_image = (binary.read_bytes(), symbols)

    def adapter(self, backend):
        if backend == "next_flow":
            return Adapter(*self.flow_image, True)
        return Adapter(*self.images[backend], backend == "next")

    def test_submodule_sources_are_pinned(self):
        vendor = ROOT / "asm/vendor/uartzx"
        self.assertTrue((vendor / "LICENSE").is_file())
        if (ROOT / ".git").exists() and (vendor / ".git").exists():
            entry = subprocess.check_output(
                ["git", "ls-files", "--stage", "--", "asm/vendor/uartzx"],
                cwd=ROOT, text=True).split()
            self.assertEqual(entry[0], "160000")
            revision = subprocess.check_output(
                ["git", "-C", str(vendor), "rev-parse", "HEAD"], text=True).strip()
            self.assertEqual(revision, entry[1])
            self.assertEqual(subprocess.check_output(
                ["git", "-C", str(vendor), "status", "--porcelain"], text=True), "")
            self.assertEqual((vendor / "LICENSE").read_bytes(), subprocess.check_output(
                ["git", "-C", str(vendor), "show", "HEAD:LICENSE"]))
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("$(ZX_TAP): $(UART_INCLUDE_DEPS)", makefile)
        self.assertRegex(makefile, r"asm/uart/next_uart\.asm[^\n]*\$\(UART_INCLUDE_DEPS\)")
        self.assertIn("asm/vendor/uartzx/LICENSE", (ROOT / "THIRD_PARTY_NOTICES.md").read_text())

    def test_ready_does_not_consume_and_zero_is_data(self):
        for backend in self.images:
            with self.subTest(backend=backend):
                driver = self.adapter(backend)
                driver.call("_net_uart_init")
                driver.ports.rx.extend((0, 0xFF))
                self.assertEqual(driver.call("_net_uart_ready"), 1)
                self.assertEqual(driver.call("_net_uart_ready_fast"), 1)
                self.assertEqual(len(driver.ports.rx), 2)
                self.assertEqual(driver.call("_net_uart_read"), 0)
                self.assertEqual(driver.call("_net_uart_read"), 0xFF)
                self.assertEqual(driver.call("_net_uart_read"), 0)
                self.assertEqual(driver.call("_net_uart_ready"), 0)

    def test_tx_timeout_latches_until_init(self):
        for backend in self.images:
            with self.subTest(backend=backend):
                driver = self.adapter(backend)
                driver.call("_net_uart_init")
                driver.ports.busy = True
                driver.ports.polls = 0
                self.assertEqual(driver.call("_net_uart_send", ord("A")), 1)
                self.assertEqual(driver.ports.polls, 256 if backend == "divmmc" else 4096)
                polls = driver.ports.polls
                driver.ports.busy = False
                self.assertEqual(driver.call("_net_uart_send", ord("B")), 1)
                self.assertEqual(driver.ports.polls, polls)
                self.assertEqual(driver.ports.tx, b"")
                driver.call("_net_uart_init")
                self.assertEqual(driver.call("_net_uart_send", ord("C")), 0)
                self.assertEqual(driver.ports.tx, b"C")

    def test_classic_binary_mqtt_duplex_during_busy_tx(self):
        driver = Adapter(*self.classic_pump_image, False)
        driver.call("_net_uart_init")
        # Valid MQTT PUBLISH packets, including binary zero and high-bit data.
        incoming = b"\x30\x18\x00\x06rx/pos\x00\xff\x80\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d"
        outgoing = b"\x30\x10\x00\x06tx/pos\x00\xff\x80\x7f\x10\x20\x30\x40"
        self.assertEqual(incoming[1], len(incoming) - 2)
        self.assertEqual(outgoing[1], len(outgoing) - 2)
        wire = deque(incoming)
        accepted = []
        release_at = driver.ports.polls + 12
        driver.ports.busy = True

        def schedule():
            # Classic has one RX holding register. CTS holds the remaining
            # wire bytes until the data register is read; status never drains.
            self.assertLessEqual(len(driver.ports.rx), 1)
            if wire and not driver.ports.rx and driver.ports.polls % 3 == 0:
                driver.ports.rx.append(wire.popleft())
            if driver.ports.polls >= release_at:
                driver.ports.busy = False

        def accept():
            nonlocal release_at
            accepted.append(driver.ports.rx_reads)
            release_at = driver.ports.polls + 12
            driver.ports.busy = True  # transmitting this byte takes time

        driver.ports.status_hook = schedule
        driver.ports.tx_hook = accept
        for value in outgoing:
            self.assertEqual(driver.call("_net_uart_send", value), 0)
        self.assertEqual(driver.ports.tx, outgoing)
        self.assertGreater(accepted[0], 0, "RX must progress before TX accepts its first byte")
        self.assertTrue(any(a < b for a, b in zip(accepted, accepted[1:])),
                        "RX must continue while the outbound packet progresses")
        received = bytearray()
        while driver.call("_spectrum_uart_ready"):
            received.append(driver.call("_spectrum_uart_read"))
        self.assertEqual(received, incoming)
        self.assertEqual((wire, driver.ports.rx), (deque(), deque()))

    def test_classic_full_ring_retains_hardware_byte_during_tx(self):
        driver = Adapter(*self.classic_pump_image, False)
        driver.call("_net_uart_init")
        ring = bytes(range(255))
        driver.cpu.memory[0x5B00:0x5BFF] = ring
        tail = symbol_address(driver.symbols, "_uart_ring_tail")
        driver.cpu.memory[tail] = 255
        driver.ports.rx.append(0xFF)
        driver.ports.busy = True
        release_at = driver.ports.polls + 8

        def schedule():
            if driver.ports.polls >= release_at:
                driver.ports.busy = False

        driver.ports.status_hook = schedule
        self.assertEqual(driver.call("_net_uart_send", 0xA5), 0)
        self.assertEqual(driver.ports.tx, b"\xa5")
        self.assertEqual(driver.ports.rx_reads, 0)
        self.assertEqual(driver.ports.rx, deque((0xFF,)))
        self.assertEqual(driver.cpu.memory[tail], 255)
        self.assertEqual(bytes(driver.cpu.memory[0x5B00:0x5BFF]), ring)
        self.assertEqual(bytes(driver.call("_spectrum_uart_read") for _ in range(256)),
                         ring + b"\xff")
        self.assertEqual(driver.call("_spectrum_uart_ready"), 0)

    def test_classic_packet_timeout_is_per_byte_and_never_replays_prefix(self):
        driver = self.adapter("divmmc")
        driver.call("_net_uart_init")
        # Every successful byte gets its own 256-attempt budget. A shared
        # packet budget would reject byte two after these 255 busy samples.
        packet = b"\x30\x06\x00\x01t\x00\xff\x80"
        for value in packet[:3]:
            driver.ports.busy = True
            start = driver.ports.polls

            def schedule():
                if driver.ports.polls - start == 256:
                    driver.ports.busy = False

            driver.ports.status_hook = schedule
            self.assertEqual(driver.call("_net_uart_send", value), 0)
            self.assertEqual(driver.ports.polls - start, 256)
        self.assertEqual(driver.ports.tx, packet[:3])
        driver.ports.status_hook = None
        driver.ports.busy = True
        start = driver.ports.polls
        self.assertEqual(driver.call("_net_uart_send", packet[3]), 1)
        self.assertEqual(driver.ports.polls - start, 256)
        self.assertEqual(driver.ports.tx, packet[:3])
        driver.ports.busy = False
        for value in packet:
            self.assertEqual(driver.call("_net_uart_send", value), 1)
        self.assertEqual(driver.ports.polls - start, 256)
        self.assertEqual(driver.ports.tx, packet[:3])
        driver.call("_net_uart_init")
        self.assertEqual(driver.call("_net_uart_send", 0xC0), 0)
        self.assertEqual(driver.ports.tx, packet[:3] + b"\xc0")

    def test_next_rx_fault_during_tx_does_not_truncate(self):
        driver = self.adapter("next")
        driver.call("_net_uart_init")
        for fault in (0x04, 0x40):
            driver.ports.errors = fault
            self.assertEqual(driver.call("_net_uart_send", ord("A")), 0)
            self.assertEqual(driver.call("_net_uart_send", ord("B")), 0)
        self.assertEqual(driver.ports.tx, b"ABAB")
        self.assertEqual(driver.byte("_net_uart_rx_error"), 0x44)

    def test_next_try_send_busy_services_rx_errors_without_latching_tx(self):
        for enabled in (False, True):
            driver = self.adapter("next")
            driver.call("_net_uart_init")
            driver.cpu.iff1 = driver.cpu.iff2 = enabled
            driver.ports.busy = True
            driver.ports.rx.extend(b"Q")
            for fault in (0x04, 0x40):
                driver.ports.errors = fault
                polls = driver.ports.polls
                self.assertEqual(driver.try_write(ord("A")), 1)
                self.assertEqual(driver.ports.polls, polls + 1)
                self.assertEqual(driver.byte("_net_uart_tx_failed"), 0)
                self.assertEqual((driver.cpu.iff1, driver.cpu.iff2), (enabled, enabled))
                self.assertEqual(driver.ports.rx, deque(b"Q"))
            self.assertEqual(driver.byte("_net_uart_rx_error"), 0x44)
            self.assertEqual(driver.ports.tx, b"")
            driver.ports.busy = False
            self.assertEqual(driver.try_write(ord("B")), 0)
            self.assertEqual(driver.ports.tx, b"B")
            self.assertEqual(driver.call("_net_uart_read"), ord("Q"))
            self.assertEqual(driver.byte("_net_uart_rx_error"), 0x44)

    def test_next_try_send_obeys_both_timeout_and_consumer_fail_stop(self):
        for consumer_latch in (False, True):
            driver = self.adapter("next")
            driver.call("_net_uart_init")
            if consumer_latch:
                driver.cpu.memory[symbol_address(driver.symbols, "_net_uart_tx_failed")] = 1
            else:
                driver.ports.busy = True
                self.assertEqual(driver.call("_net_uart_send", ord("A")), 1)
                driver.ports.busy = False
            polls = driver.ports.polls
            self.assertEqual(driver.try_write(ord("B")), 1)
            self.assertEqual(driver.byte("_net_uart_tx_failed"), 1)
            self.assertEqual(driver.call("_net_uart_send", ord("C")), 1)
            self.assertEqual(driver.ports.polls, polls)
            self.assertEqual(driver.ports.tx, b"")
            driver.call("_net_uart_init")
            self.assertEqual(driver.try_write(ord("D")), 0)
            self.assertEqual(driver.ports.tx, b"D")

    def test_next_send_shares_budget_across_bytes_and_pumps_before_each_attempt(self):
        driver = self.adapter("next")
        driver.call("_net_uart_init")
        self.assertEqual(driver.budget(), 4096)
        driver.budget(3)
        driver.ports.busy = True
        driver.ports.errors = 0x44
        driver.ports.rx.extend(b"RX")
        consumed = bytearray()

        def pump():
            if driver.ports.rx:
                consumed.append(driver.ports.rx.popleft())
            if driver.ports.pumps == 2:
                driver.ports.busy = False

        driver.ports.pump_hook = pump
        self.assertEqual(driver.call("_net_uart_send", ord("A")), 0)
        self.assertEqual((driver.budget(), driver.ports.pumps, consumed), (1, 2, b"RX"))
        self.assertEqual(driver.byte("_net_uart_rx_error"), 0x44)
        self.assertEqual(driver.call("_net_uart_send", ord("B")), 0)
        self.assertEqual((driver.budget(), driver.ports.pumps, driver.ports.tx), (0, 3, b"AB"))
        self.assertEqual(driver.call("_net_uart_send", ord("C")), 1)
        self.assertEqual(driver.byte("_net_uart_tx_failed"), 1)
        polls = driver.ports.polls
        driver.budget(10)
        self.assertEqual(driver.call("_net_uart_send", ord("D")), 1)
        self.assertEqual((driver.ports.pumps, driver.ports.polls), (3, polls))
        self.assertEqual(driver.budget(), 10)
        driver.call("_net_uart_init")
        self.assertEqual(driver.budget(), 4096)
        self.assertEqual(driver.call("_net_uart_send", ord("E")), 0)
        self.assertEqual(driver.ports.tx, b"ABE")

    def test_next_send_preserves_iff_during_success_and_budget_exhaustion(self):
        for enabled in (False, True):
            driver = self.adapter("next")
            driver.call("_net_uart_init")
            driver.budget(1)
            driver.cpu.iff1 = driver.cpu.iff2 = enabled
            self.assertEqual(driver.call("_net_uart_send", ord("A")), 0)
            self.assertEqual((driver.cpu.iff1, driver.cpu.iff2), (enabled, enabled))
            self.assertEqual(driver.call("_net_uart_send", ord("B")), 1)
            self.assertEqual((driver.cpu.iff1, driver.cpu.iff2), (enabled, enabled))

    def test_next_real_background_pump_during_cooperative_tx(self):
        for case in ("rx_during_busy", "full_ring", "rx_fault", "late_overflow", "late_framing"):
            with self.subTest(case=case):
                driver = Adapter(*self.real_pump_image, True)
                driver.call("_net_uart_init")
                driver.budget(6)
                driver.ports.busy = True
                head = symbol_address(driver.symbols, "_uart_ring_head")
                tail = symbol_address(driver.symbols, "_uart_ring_tail")
                driver.cpu.memory[0x5B00:0x5C00] = bytes([0xA5]) * 256
                if case == "full_ring":
                    driver.cpu.memory[tail] = 255
                injected = False

                def schedule():
                    nonlocal injected
                    if not injected:
                        driver.ports.rx.extend((0, 0xFF))
                        if case == "rx_fault":
                            driver.ports.errors = 0x44
                        injected = True
                    if driver.ports.polls == 4 and case.startswith("late_"):
                        driver.ports.errors = 0x04 if case == "late_overflow" else 0x40
                    if driver.ports.polls >= 8:
                        driver.ports.busy = False

                driver.ports.status_hook = schedule
                self.assertEqual(driver.call("_net_uart_send", ord("A")), 0)
                if case.startswith("late_"):
                    # uart_read_raw now jumps to the RX error latch.
                    self.assertEqual((max(driver.ports.io_stack), driver.stack_peak), (12, 16))
                elif case == "rx_during_busy":
                    self.assertEqual((max(driver.ports.io_stack), driver.stack_peak), (12, 12))
                else:
                    self.assertEqual(max(driver.ports.io_stack), 6)
                remaining = driver.budget()
                self.assertLess(remaining, 6)
                self.assertEqual(driver.call("_net_uart_send", ord("B")), 0)
                self.assertEqual(driver.budget(), remaining - 1)
                self.assertEqual(driver.ports.tx, b"AB")
                self.assertEqual(driver.cpu.memory[head], 0)
                if case == "rx_during_busy":
                    self.assertEqual(driver.cpu.memory[tail], 2)
                    self.assertEqual(bytes(driver.cpu.memory[0x5B00:0x5B02]), b"\0\xff")
                    self.assertEqual(driver.ports.rx, deque())
                elif case.startswith("late_"):
                    self.assertEqual(driver.cpu.memory[tail], 2)
                    self.assertEqual(driver.cpu.memory[0x5B00], 0)
                    self.assertEqual(driver.ports.rx, deque((0xFF,)))
                    self.assertEqual(driver.byte("_net_uart_rx_error"),
                                     0x04 if case == "late_overflow" else 0x40)
                else:
                    self.assertEqual(driver.cpu.memory[tail], 255 if case == "full_ring" else 0)
                    self.assertEqual(bytes(driver.cpu.memory[0x5B00:0x5C00]), bytes([0xA5]) * 256)
                    self.assertEqual(driver.ports.rx, deque((0, 0xFF)))
                    self.assertEqual(driver.byte("_net_uart_rx_error"), 0x44 if case == "rx_fault" else 0)
        # Reproduce the prior adapter entry over the unchanged upstream writer.
        for busy, fault, expected in ((False, 0, (6, 6)), (True, 0x44, (8, 14))):
            driver = Adapter(*self.legacy_tx_image, True)
            driver.ports.busy = busy
            def legacy_schedule():
                if driver.ports.polls == 2:
                    driver.ports.errors = fault
            driver.ports.status_hook = legacy_schedule
            driver.call("_test_legacy_uart_send", ord("A"))
            self.assertEqual((max(driver.ports.io_stack), driver.stack_peak), expected)

    def test_next_flow_changes_only_esp_frame_bit_and_preserves_abi(self):
        driver = self.adapter("next_flow")
        for enabled in (False, True):
            for selected in (0, 1):
                for frame in range(128):
                    driver.ports.selected = selected
                    driver.ports.frames = [frame, 0x5A]
                    driver.ports.divisors = [243, 117]
                    driver.ports.rx = deque(b"RX")
                    driver.ports.tx = bytearray(b"TX")
                    driver.ports.errors = 0x44
                    driver.cpu.memory[symbol_address(driver.symbols, "_net_uart_rx_error")] = 0x40
                    driver.cpu.memory[symbol_address(driver.symbols, "_net_uart_tx_failed")] = 1
                    polls = driver.ports.polls
                    prescalers = driver.ports.prescaler_writes
                    for entry, expected in (("enable", frame | 0x20),
                                            ("enable", frame | 0x20),
                                            ("disable", frame & 0x5F),
                                            ("disable", frame & 0x5F)):
                        driver.cpu.iff1 = driver.cpu.iff2 = enabled
                        driver.ports.control_accesses.clear()
                        driver.call(f"_net_uart_flow_{entry}", 0xABCD)
                        self.assertEqual(driver.cpu.hl, 0xABCD)
                        self.assertEqual((driver.cpu.iff1, driver.cpu.iff2), (False, False))
                        self.assertTrue(driver.ports.control_accesses)
                        self.assertTrue(all(not iff for _, iff in driver.ports.control_accesses))
                        self.assertEqual(driver.ports.frames, [expected, 0x5A])
                        self.assertEqual(driver.ports.selected, selected)
                        self.assertEqual(driver.ports.divisors, [243, 117])
                        self.assertEqual(driver.ports.prescaler_writes, prescalers)
                        self.assertEqual((driver.ports.rx, driver.ports.tx),
                                         (deque(b"RX"), b"TX"))
                        self.assertEqual((driver.ports.errors, driver.ports.polls), (0x44, polls))
                        self.assertEqual(driver.byte("_net_uart_rx_error"), 0x40)
                        self.assertEqual(driver.byte("_net_uart_tx_failed"), 1)
        driver.call("_net_uart_init")
        self.assertEqual(driver.ports.frames[0], 0x18)

    def test_next_flow_capability_requires_exact_issue4_id(self):
        driver = self.adapter("next_flow")
        for enabled in (False, True):
            for board in range(256):
                driver.ports.board = board
                driver.ports.nextreg = 0x07
                driver.cpu.iff1 = driver.cpu.iff2 = enabled
                driver.ports.control_accesses.clear()
                self.assertEqual(driver.call("_net_uart_flow_supported"), int(board == 2))
                self.assertEqual(driver.ports.nextreg, 0x07)
                self.assertEqual((driver.cpu.iff1, driver.cpu.iff2), (False, False))
                self.assertTrue(all(not iff for _, iff in driver.ports.control_accesses))

    def test_next_raw_discard_remains_available_after_fault(self):
        driver = self.adapter("next")
        driver.call("_net_uart_init")
        driver.ports.rx.extend(b"Q")
        driver.ports.errors = 0x40
        self.assertEqual(driver.call("_net_uart_ready"), 1)
        self.assertEqual(driver.byte("_net_uart_rx_error"), 0x40)
        self.assertEqual(driver.call("_net_uart_read"), ord("Q"))
        self.assertEqual(driver.byte("_net_uart_rx_error"), 0x40)
        driver.call("_net_uart_init")
        driver.ports.tag = 0x20
        driver.call("_net_uart_ready")
        self.assertEqual(driver.byte("_net_uart_rx_error"), 0)

    def test_next_bauds_and_refresh_rates(self):
        divisors = (243, 248, 256, 260, 269, 278, 286, 234)
        for timing, divisor in enumerate(divisors):
            for hz60 in (False, True):
                with self.subTest(timing=timing, hz60=hz60):
                    driver = self.adapter("next")
                    driver.ports.timing = timing
                    driver.ports.hz60 = hz60
                    driver.call("_net_uart_init")
                    self.assertEqual(driver.ports.divisor, divisor)
                    self.assertEqual(driver.byte("_net_uart_direct_idle_ticks"), 90 if hz60 else 75)
                    driver.ports.selected = 1
                    driver.ports.divisors[1] = 0x123
                    driver.ports.select_writes.clear()
                    driver.ports.control_accesses.clear()
                    driver.ports.timing = (timing + 1) & 7
                    driver.call("_net_uart_set_baud_230400")
                    self.assertEqual(driver.ports.control_accesses, [(0x153B, True)])
                    self.assertEqual(driver.ports.selected, 0)
                    self.assertEqual(driver.ports.select_writes, [0x30])
                    self.assertEqual(driver.ports.divisors, [(divisor + 1) // 2, 0x123])
                    driver.call("_net_uart_init")
                    self.assertEqual(driver.ports.divisor, divisors[driver.ports.timing])
                    self.assertTrue(driver.cpu.iff1 and driver.cpu.iff2)

    def test_next_hard_reset_uses_atomic_nextreg_writes(self):
        driver = self.adapter("next")
        start = symbol_address(driver.symbols, "_net_uart_hard_reset")
        # This Z80 model has no NEXTREG. Check the actual Z80N sequence, including
        # IM 1 and both EI/HALT loops (25 frames asserted, 180 after release).
        expected = bytes.fromhex(
            "f3 ed56 ed91 02 80 fb 0619 76 10fd "
            "f3 ed91 02 00 fb 06b4 76 10fd c9"
        )
        self.assertEqual(bytes(driver.cpu.memory[start:start + len(expected)]), expected)

    def test_classic_try_write_fast_flags_and_busy_pump(self):
        driver = self.adapter("divmmc")
        driver.call("_net_uart_init")

        driver.call("uart_try_write_fast", ord("A"))
        self.assertFalse(driver.cpu.f & 0x01)
        self.assertEqual(driver.ports.tx, b"A")

        driver.ports.busy = True
        driver.call("uart_try_write_fast", ord("B"))
        self.assertEqual((bool(driver.cpu.f & 0x01), bool(driver.cpu.f & 0x40), bool(driver.cpu.f & 0x80)),
                         (True, False, False))

        driver.ports.rx.append(ord("R"))
        driver.call("uart_try_write_fast", ord("C"))
        self.assertEqual((bool(driver.cpu.f & 0x01), bool(driver.cpu.f & 0x40), bool(driver.cpu.f & 0x80)),
                         (True, False, True))
        self.assertEqual(driver.ports.rx, deque(b"R"))

        driver.ports.rx.clear()
        driver.ports.pumps = 0
        driver.ports.polls = 0
        self.assertEqual(driver.call("_net_uart_send", ord("X")), 1)
        self.assertEqual((driver.ports.polls, driver.ports.pumps), (256, 256))

        driver.ports.busy = False
        polls = driver.ports.polls
        driver.call("uart_try_write_fast", ord("D"))
        self.assertEqual((bool(driver.cpu.f & 0x01), bool(driver.cpu.f & 0x40)), (True, True))
        self.assertEqual((driver.ports.polls, driver.ports.tx), (polls, b"A"))

        driver.call("_net_uart_init")
        driver.ports.pumps = 0
        driver.ports.busy = True
        driver.ports.rx.append(ord("Y"))

        def drain_and_release():
            driver.ports.rx.popleft()
            driver.ports.busy = False

        driver.ports.pump_hook = drain_and_release
        self.assertEqual(driver.call("_net_uart_send", ord("Z")), 0)
        self.assertEqual(driver.ports.pumps, 1)
        self.assertEqual((driver.ports.rx, driver.ports.tx), (deque(), b"AZ"))


if __name__ == "__main__":
    unittest.main()
