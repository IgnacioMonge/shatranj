"""Text on a Spectrum screen: decode the firmware's 4-pixel fonts from VRAM.

64-column text is 4x8 cells: scan 0 and 7 blank, scans 1-6 from
`font_packed` (3 bytes per character 32-127, one nibble per scan) through
`font_lut` (asm/ula/panel_primitives.inc font_scanline). Headers and footers
use the 4x4 "ikkle" font `timer_ikkle_packed` (2 bytes per character 32-95,
raw nibbles). Text may start on any pixel line (the MATCH picker draws at
Y53), so every line is tried, and a cell counts only with blank pixel lines
directly above and below its glyph.
"""

from __future__ import annotations

import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets" / "spectrum" / "ui_runtime_assets.asm"


@lru_cache(maxsize=1)
def fonts() -> tuple[dict[tuple[int, ...], str], dict[tuple[int, ...], str]]:
    """(6-scan font, 4-scan ikkle font): scan nibbles -> character."""
    sys.path.insert(0, str(ROOT / "tools"))
    from asm_data import parse_defb_with_offsets

    data, at = parse_defb_with_offsets(ASSETS.read_text(encoding="ascii"))
    lut = data[at["font_lut"] : at["font_lut"] + 10]

    def nibble(packed: int, scan: int) -> int:
        return (packed >> (0 if scan & 1 else 4)) & 15

    big: dict[tuple[int, ...], str] = {}
    for code in range(33, 127):
        base = at["font_packed"] + (code - 32) * 3
        key = tuple(lut[nibble(data[base + s // 2], s)] >> 4 for s in range(6))
        big.setdefault(key, chr(code))  # first wins on twins
    small: dict[tuple[int, ...], str] = {}
    # Letters first: the ikkle O and 0 (and similar twins) share a glyph.
    for code in [*range(65, 96), *range(33, 65)]:
        base = at["timer_ikkle_packed"] + (code - 32) * 2
        key = tuple(nibble(data[base + s // 2], s) for s in range(4))
        if any(key):
            small.setdefault(key, chr(code))
    return big, small


def pixel_line(screen: bytes, y: int) -> bytes:
    address = ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2)
    return screen[address : address + 32]


def _nibbles(screen: bytes) -> list[list[int]]:
    rows = []
    for y in range(192):
        line = pixel_line(screen, y)
        rows.append(
            [line[c // 2] >> 4 if c % 2 == 0 else line[c // 2] & 15 for c in range(64)]
        )
    return rows


def _decode_shifted6(nibbles: list[list[int]], y: int, table: dict) -> list[str]:
    chars = []
    for col in range(63):
        if (
            nibbles[y - 1][col]
            or nibbles[y + 6][col]
            or nibbles[y - 1][col + 1]
            or nibbles[y + 6][col + 1]
        ):
            chars.append("\0")
            continue
        key = tuple(
            ((nibbles[y + scan][col] & 3) << 2) | (nibbles[y + scan][col + 1] >> 2)
            for scan in range(6)
        )
        chars.append(" " if not any(key) else table.get(key, "\0"))
    chars.append("\0")
    return chars


def _merge_shifted6(
    chars: list[str], nibbles: list[list[int]], y: int, table: dict
) -> None:
    shifted = _decode_shifted6(nibbles, y, table)
    col = 0
    while col < 63:
        if shifted[col] == "\0":
            col += 1
            continue
        end = col
        while end < 63 and shifted[end] != "\0":
            end += 1
        span = "".join(shifted[col:end])
        if re.search(r"[A-Za-z0-9]{2}", span) and not re.search(
            r"[A-Za-z0-9]{2}", "".join(chars[col:end])
        ):
            chars[col:end] = shifted[col:end]
        col = end


def _decode(nibbles: list[list[int]], y: int, height: int, table: dict) -> str:
    chars = []
    for col in range(64):
        if nibbles[y - 1][col] or nibbles[y + height][col]:
            chars.append("\0")
            continue
        key = tuple(nibbles[y + scan][col] for scan in range(height))
        chars.append(" " if not any(key) else table.get(key, "\0"))
    if height == 6 and "\0" in chars:
        _merge_shifted6(chars, nibbles, y, table)
    # Keep the runs between undecodable cells that read as words.
    words = [run.strip() for run in "".join(chars).split("\0")]
    return "  ".join(w for w in words if re.search(r"[A-Za-z0-9]{2}", w))


def lines(screen: bytes) -> list[tuple[int, str]]:
    """(pixel Y, text) for every pixel line where text starts, top to bottom."""
    big, small = fonts()
    nibbles = _nibbles(screen)
    found = []
    for y in range(1, 188):
        for height, table in ((6, big), (4, small)):
            if y + height < 192:
                text = _decode(nibbles, y, height, table)
                if text:
                    found.append((y, text))
    return found


def text(screen: bytes) -> str:
    """Every decoded line, one per line."""
    return "\n".join(line for _, line in lines(screen))


def has(screen_text: str, needle: str) -> bool:
    """`needle` on screen, reading the ikkle O/0 twin either way."""
    return needle.upper().replace("O", "0") in screen_text.upper().replace("O", "0")
