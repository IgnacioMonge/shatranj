#!/usr/bin/env python3
"""tools/check_cpu_lent_ram.py must see every way into the borrowed RAM."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_cpu_lent_ram as lent  # noqa: E402

ORG = 0x8FF0
COLD = 0x9004  # _cold, inside both borrowed ranges
SOURCES = {"asm/spectrum/hot.asm": "_hot:\n    ret\nhot_table:     ; bytes\n"
                                   "    DEFB 1\n    DEFW _steady\n"}


def line(name: str, address: int, section: str = "code_user") -> str:
    return (f"{name:<31} = ${address:04X} ; addr, public, , m, {section}, "
            f"../asm/spectrum/hot.asm:1\n")


def call(opcode: int, address: int = COLD) -> bytes:
    return bytes((opcode,)) + address.to_bytes(2, "little")


def errors(hot: bytes = b"\xC9", table: bytes = b"\1", *, label="_hot", data=b"\0\0",
           files=SOURCES, overlays=(), target="classic", cold=b"\xC9") -> list[str]:
    """_hot at ORG, hot_table at +8, _cold_first at 0x9000, _cold at 0x9004."""
    code = hot.ljust(8, b"\0") + table.ljust(8, b"\0") + b"\xC9\0\0\0" + cold
    code = code.ljust(0xB700 - ORG, b"\0") + data
    text = (line(label, ORG) + line("l_hot_00101", ORG + 4) + line("hot_table", ORG + 8)
            + line("_cold_first", 0x9000) + line("_cold", COLD)
            + line("_steady", 0xB680) + line("_pointers", 0xB700, "rodata_compiler"))
    return lent.check(lent.Resident(text, code, ORG, target, files), overlays)[0]


class CpuLentRamTests(unittest.TestCase):
    def test_clean_image_passes(self):
        self.assertEqual(errors(call(0xCD, 0xB680)), [])

    def test_calls_jumps_and_pointers_are_reported(self):
        for hot in (call(0xCD), call(0xC3), call(0xCC), call(0xDA),  # call, jp, cc
                    call(0x21), call(0x01), call(0x22), call(0x3A),  # ld rr; (nn)
                    b"\xDD" + call(0x21), b"\xED" + call(0x5B),      # ld ix; ld de,(nn)
                    b"\xFD\x36\x02\x07" + call(0xCD),                # after ld (iy+2),7
                    call(0x21, COLD + 1)):                           # inside a table
            for target in lent.LENT:
                with self.subTest(hot=hot.hex(), target=target):
                    found = errors(hot, target=target)
                    self.assertEqual(len(found), 1, found)
                    self.assertIn("_hot reaches ", found[0])

    def test_range_follows_the_target(self):
        hot = call(0x3A, 0xB100)
        self.assertTrue(errors(hot))
        self.assertEqual(errors(hot, target="spectranext"), [])

    def test_function_tables_are_reported(self):
        self.assertEqual(errors(data=COLD.to_bytes(2, "little")),
                         ["_pointers reaches _cold"])
        files = {"asm/spectrum/menu.asm": "menu:\n    DEFW _steady, _cold ; both\n"}
        self.assertEqual(errors(files=files), ["asm/spectrum/menu.asm reaches _cold"])

    def test_bytes_of_a_table_are_not_code(self):
        self.assertEqual(errors(table=call(0xCD)), [])
        self.assertTrue(errors(table=call(0xCD), files={}))

    def test_inline_asm_header_is_data(self):
        # A version and length after SHCF can look like LD BC,nn.
        overlay = ("CONFIG", line("cv_head", 0x6800) + line("_defaults", 0x6806),
                   b"SHCF\x01\x04\x90" + call(0xCD), 0x6800)
        self.assertEqual(errors(files=lent.sources(ROOT), overlays=[overlay]),
                         ["overlay CONFIG: _defaults reaches _cold"])

    def test_borrowed_code_may_call_itself(self):
        self.assertEqual(errors(cold=call(0xCD, 0x9000)), [])

    def test_an_exception_covers_only_its_targets(self):
        caller, (reach, _) = next(
            item for item in lent.ALLOWED.items() if item[1][0] != lent.ANY)
        self.assertEqual(len(errors(call(0xCD), label=caller)), 1)
        saved = lent.ALLOWED[caller]
        try:
            lent.ALLOWED[caller] = ((*reach, "_cold"), "test")
            self.assertEqual(errors(call(0xCD), label=caller), [])
        finally:
            lent.ALLOWED[caller] = saved

    def test_overlays(self):
        text = line("_entry", 0x6800)
        overlay = lambda name: [(name, text, call(0xCD), 0x6800)]
        self.assertEqual(errors(overlays=overlay("SAVELOAD")),
                         ["overlay SAVELOAD: _entry reaches _cold"])
        self.assertEqual(errors(overlays=overlay("MQTT_TX")), [])

    def test_every_exception_gives_its_reason(self):
        for reach, reason in lent.ALLOWED.values():
            self.assertTrue(reach and reason)
        self.assertTrue(all(lent.COLD_OVERLAYS.values()))

    def test_computer_gate_allows_only_classic_call_to_computer_unmap(self):
        unmap_addr = 0x9004
        unmap_const = f"computer_unmap = ${unmap_addr:04X} ; const, local, , computer_bridge_asm, code_user, cx5.inc:1\n"

        def run_gate(hot: bytes, *, target: str = "classic", extra_map: str = unmap_const) -> list[str]:
            code = hot.ljust(8, b"\0") + b"\x01".ljust(8, b"\0") + b"\xC9\0\0\0\xC9"
            code = code.ljust(0xB700 - ORG, b"\0") + b"\0\0"
            text = (
                line("computer_gate", ORG)
                + line("_cold_first", 0x9000)
                + line("_cold", unmap_addr)
                + line("_other_cold", 0x9008)
                + line("_steady", 0xB680)
                + extra_map
            )
            return lent.check(lent.Resident(text, code, ORG, target, SOURCES), ())[0]

        # Exact Classic CALL computer_unmap passes.
        self.assertEqual(run_gate(call(0xCD, unmap_addr), target="classic"), [])
        # CALL to a different lent address is rejected.
        self.assertEqual(run_gate(call(0xCD, 0x9008), target="classic"),
                         ["computer_gate reaches _other_cold"])
        # Non-CALL opcodes to computer_unmap (JP, LD A,(nn), LD (nn),A) are rejected.
        for op in (0xC3, 0x3A, 0x32):
            with self.subTest(opcode=hex(op)):
                self.assertEqual(run_gate(call(op, unmap_addr), target="classic"),
                                 ["computer_gate reaches _cold"])
        # SpectraNext does not inherit the Classic exemption.
        self.assertEqual(run_gate(call(0xCD, unmap_addr), target="spectranext"),
                         ["computer_gate reaches _cold"])


if __name__ == "__main__":
    unittest.main()
