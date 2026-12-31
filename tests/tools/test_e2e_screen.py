#!/usr/bin/env python3
"""VRAM text decoder of the e2e bench (tools/e2e/screen.py)."""

from __future__ import annotations

import base64
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from asm_data import parse_defb_with_offsets  # noqa: E402
from e2e import screen  # noqa: E402

# Pixel lines 33-80 and 168-175 of a Classic 48K Setup screen the firmware
# drew in ZEsarUX: JOIN DIRECT just after "300.1.2.3" was refused, with the
# IP editor's cursor blinking over the last "1".
SETUP_33_81 = (
    "eNqVkr9q3EAQxke69Ulei5WcKmAcySFFSJUigYQUp4AJZgmC61z6Fe4NtnARgos8whKuCCIcLlNu"
    "cUUwwc8whblCGKHyumT3lMvJu4ov2WGkRT9938z+AQ8GMBCr1OELsIavv/mwShMCotvr60LVFbbc"
    "aM137WCeAsLy6zmXP7js0Rv/sPyi+VOOa76u78OqflTN5oWsC6eT3uH9tIYl82yBiO/87pkOAIbK"
    "g3Zm6w8uTXdUtj0eXNo8bYb5AHYzs4+BShu3/k7mw4vTGH3YQcd/EiNNhjmfGp+4idHi4xjDhJ3x"
    "6Ztv9CxuoszW7+F+wvDJyctTKtOG2ny8hw8+MUwSwx+5XNc/TAx//YrKQ+NPOA4LhLCW0e0CPd13"
    "pnvI0mY3G+i3oDPhTyWEXFL+Idc8wEDFqN8q0E8RzlTLkfLvubv/rP6tV/S91qeNidFytGxngpaC"
    "dvwdTkokhQRWyaha9PhvO3+Lt/d+E4IpIAUhBrLj3CN5oLopiIToM6WGh6X0wtXubNJw8rjlF8/6"
    "uPY/Zmx19wucuFwAOb+6UoZ/lPtOfSaA3cznhl/c5EcPn6dNN631HSVJ2nRzK2cV0gXk6/1x+ysE"
    "PSFyzR09KVSXZ+Fo2c1Wz/DvnN/xNyffDUEqZO9I/q/n+9+ccWTyHm7u//1c/emul9eCbPQTl5ci"
    "3PC3Pbzb32TL+sZb+C8psinb"
)
SETUP_168_176 = "eNpj/I8GGhioB94d8MMr/2qBF175dQsI6H/gQakTATrjF/A="


def put_lines(scr: bytearray, first: int, packed: str) -> None:
    raw = zlib.decompress(base64.b64decode(packed))
    for index in range(len(raw) // 32):
        y = first + index
        address = ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2)
        scr[address : address + 32] = raw[index * 32 : (index + 1) * 32]


class Encoder:
    """The firmware's drawing rules, written forwards from the asset source
    (font_scanline and draw_text64_line; timer_ikkle_packed raw nibbles)."""

    def __init__(self) -> None:
        text = (ROOT / "assets/spectrum/ui_runtime_assets.asm").read_text(
            encoding="ascii"
        )
        self.data, self.at = parse_defb_with_offsets(text)
        self.scr = bytearray(6144)

    def plot(self, y: int, col: int, nibble: int) -> None:
        address = ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | (col // 2)
        if col % 2:
            self.scr[address] = (self.scr[address] & 0xF0) | nibble
        else:
            self.scr[address] = (self.scr[address] & 0x0F) | (nibble << 4)

    def text64(self, y: int, col: int, text: str) -> None:
        """Six glyph scans at y+1..y+6, blank scans y and y+7."""
        for index, char in enumerate(text):
            for scan in range(8):
                nibble = 0
                if 1 <= scan <= 6 and char != " ":
                    packed = self.data[
                        self.at["font_packed"] + (ord(char) - 32) * 3 + (scan - 1) // 2
                    ]
                    half = packed & 15 if (scan - 1) & 1 else packed >> 4
                    nibble = self.data[self.at["font_lut"] + half] >> 4
                self.plot(y + scan, col + index, nibble)

    def ikkle(self, y: int, col: int, text: str) -> None:
        for index, char in enumerate(text):
            for scan in range(4):
                packed = self.data[
                    self.at["timer_ikkle_packed"] + (ord(char) - 32) * 2 + scan // 2
                ]
                self.plot(
                    y + scan, col + index, packed & 15 if scan & 1 else packed >> 4
                )


class ScreenTest(unittest.TestCase):
    def test_firmware_setup_capture(self) -> None:
        scr = bytearray(6144)
        put_lines(scr, 33, SETUP_33_81)
        put_lines(scr, 168, SETUP_168_176)
        lines = dict(screen.lines(bytes(scr)))
        self.assertEqual(lines[34], "CONNECTION SETUP")
        self.assertEqual(lines[49], "GAME  JOIN    LINK  DIRECT")
        self.assertEqual(lines[57], "IP    127.0.0.       :5200")
        self.assertEqual(lines[65], "TIME  UTC +0")
        self.assertEqual(lines[73], "NAME  ZX")
        self.assertEqual(lines[170], "BAD IP")
        text = screen.text(bytes(scr))
        self.assertTrue(screen.has(text, "CONNECTION SETUP"))
        self.assertFalse(screen.has(text, "127.0.0.1"))  # the blinking 1 is off

    def test_odd_column_unaligned_row_and_question_mark(self) -> None:
        enc = Encoder()
        enc.text64(53, 37, "RESTART? Y/N")  # Y53 as the MATCH picker draws
        enc.text64(100, 2, "a-z_0O|,.")
        enc.ikkle(140, 5, "HOST 10:05")
        lines = dict(screen.lines(bytes(enc.scr)))
        self.assertEqual(lines[54], "RESTART? Y/N")
        self.assertEqual(lines[101], "a-z_0O|,.")
        self.assertEqual(lines[140], "HOST 1O:O5")  # ikkle 0 and O share a glyph
        self.assertTrue(screen.has(screen.text(bytes(enc.scr)), "HOST 10:05"))

    def test_glyph_tables_cover_the_fonts(self) -> None:
        big, small = screen.fonts()
        self.assertGreaterEqual(len(big), 90)
        self.assertGreaterEqual(len(small), 50)
        self.assertEqual(small[next(k for k, v in small.items() if v == "O")], "O")

    def test_row19_shifted_start(self) -> None:
        enc = Encoder()
        enc.text64(152, 37, "HELP  EDIT  START")
        for scan in range(1, 7):
            addr = ((152 + scan) & 0xC0) << 5 | ((152 + scan) & 7) << 8 | ((152 + scan) & 0x38) << 2 | 24
            val = (enc.scr[addr] << 16) | (enc.scr[addr + 1] << 8) | enc.scr[addr + 2]
            val = (val << 2) & 0xFFFFFF
            enc.scr[addr] = (val >> 16) & 0xFF
            enc.scr[addr + 1] = (val >> 8) & 0xFF
            enc.scr[addr + 2] = val & 0xFF
        lines = dict(screen.lines(bytes(enc.scr)))
        self.assertEqual(lines[153], "HELP  EDIT START")
        self.assertTrue(screen.has(screen.text(bytes(enc.scr)), "START"))

        enc2 = Encoder()
        enc2.text64(152, 37, "UPDATE  HELP  EDIT  START")
        for scan in range(1, 7):
            addr = ((152 + scan) & 0xC0) << 5 | ((152 + scan) & 7) << 8 | ((152 + scan) & 0x38) << 2 | 28
            val = (enc2.scr[addr] << 16) | (enc2.scr[addr + 1] << 8) | enc2.scr[addr + 2]
            val = (val << 2) & 0xFFFFFF
            enc2.scr[addr] = (val >> 16) & 0xFF
            enc2.scr[addr + 1] = (val >> 8) & 0xFF
            enc2.scr[addr + 2] = val & 0xFF
        lines2 = dict(screen.lines(bytes(enc2.scr)))
        self.assertEqual(lines2[153], "UPDATE  HELP  EDIT START")
        self.assertTrue(screen.has(screen.text(bytes(enc2.scr)), "UPDATE"))
        self.assertTrue(screen.has(screen.text(bytes(enc2.scr)), "START"))

    def test_noise_is_dropped(self) -> None:
        scr = bytearray(6144)
        scr[100:132] = bytes(range(32))
        self.assertEqual(screen.text(bytes(scr)), "")


if __name__ == "__main__":
    unittest.main()
