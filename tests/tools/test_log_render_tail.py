#!/usr/bin/env python3
"""Differential Z80 regression for the real chat icon/text renderer."""

from __future__ import annotations

import random
import tempfile
from pathlib import Path

from asm_harness import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)


ORIGINAL_TAIL = """    ld hl, (move_ptr)
    inc hl
    ld a, (tmp_scan)
    ld b, a
    ld c, NETCHESSZX_CHAT_TIME_COL
    jp draw_ikkle_text_abs_y
"""


def run_log_render_tail_vector() -> None:
    assembler = required_tool("z80asm")
    emulator = required_tool("z88dk-ticks")
    source = (ROOT / "asm/ula/log_view.inc").read_text()
    renderer = source[source.index("render_chat_current_line:"):
                      source.index("_spectrum_render_input:")]
    assert "ld (current_attr), a\nrc_draw_ikkle_line:" in renderer
    original = renderer.replace("rc_draw_ikkle_line:\n",
                                ORIGINAL_TAIL + "rc_draw_ikkle_line:\n", 1)
    text = (ROOT / "asm/ula/text.inc").read_text()
    text = text[text.index("pixel_at_tmpcol:"):]
    primitives = (ROOT / "asm/ula/panel_primitives.inc").read_text()
    down = primitives[primitives.index("pixel_down_hl:"):
                      primitives.index("clear_right_text_row:")]
    rng = random.Random(0xC4A7)
    screen = bytes(rng.randrange(256) for _ in range(6912))
    glyphs = bytes(rng.randrange(256) for _ in range(128))
    icons = bytes((0x18, 0x3C, 0x3C, 0x18, 0x7E, 0x24, 0x5A, 0x5A, 0x24, 0x7E))
    variables = (
        "move_ptr", "text_ptr", "sprite_ptr", "tmp_scan", "tmp_col", "tmp_char",
        "current_attr", "tmp_attr", "piece_row", "piece_col", "piece_scan",
        "render_skip_clear", "ikkle_tall", "tmp_row",
    )
    addresses = {name: 0x6000 + 2 * i for i, name in enumerate(variables)}
    addresses["piece_col"] = addresses["piece_row"] + 1
    constants = "".join(f"DEFC {name} = {addr}\n" for name, addr in addresses.items())
    constants += ("DEFC chat_icon_white = 0x6200\nDEFC chat_icon_black = 0x6205\n"
                  "DEFC timer_ikkle_packed = 0x6300\n")

    def data(values: bytes) -> str:
        return " DEFB " + ",".join(map(str, values)) + "\n"

    harness = """SECTION code_user
INCLUDE "ui_layout.inc"
test_start:
    ld sp,0xff00
    ld hl,screen_seed
    ld de,0x4000
    ld bc,6912
    ldir
    ld hl,icon_seed
    ld de,0x6200
    ld bc,10
    ldir
    ld hl,font_seed
    ld de,0x6300
    ld bc,128
    ldir
    ld hl,input_seed
    ld de,0x6400
    ld bc,80
    ldir
    ld hl,0x6400
    ld (move_ptr),hl
    ld a,(input_y)
    ld (tmp_scan),a
    ld a,(input_skip)
    ld (render_skip_clear),a
    ld bc,0x1234
    ld de,0x5678
    ld ix,0x9876
    ld iy,0x5c3a
    call render_chat_current_line
    ld (exit_sp),sp
    push af
    push bc
    push de
    push hl
    push ix
    push iy
    ld hl,0
    add hl,sp
    ld de,exit_regs
    ld bc,12
    ldir
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        (tmp / "screen.bin").write_bytes(screen)
        for defines in ([], ["NETCHESSZX_NEXT"]):
            builds = []
            for name, code in (("original", original), ("shared", renderer)):
                asm = tmp / f"{name}.asm"
                asm.write_text(harness + constants + code + text + down
                               + 'INCLUDE "asm/ula/address.inc"\n'
                               + "exit_sp: DEFW 0\nexit_regs: DEFS 12\n"
                               + "test_result: DEFB 255\ninput_y: DEFB 0\n"
                               + "input_skip: DEFB 0\ninput_seed: DEFS 80\n"
                               + "icon_seed:\n" + data(icons) + "font_seed:\n"
                               + data(glyphs) + 'screen_seed: BINARY "screen.bin"\n')
                binary = asm.with_suffix(".bin")
                symbols = assemble_vector(assembler, asm, [], binary, defines)
                builds.append((binary, symbols, binary.read_bytes()))
            assert len(builds[0][2]) - len(builds[1][2]) == 13
            for marker in (ord("B"), ord("W"), ord("?"), 0xC2, 0xD7, 0xBF):
                for y, skip, payload in ((112, 0, b"12:34 Ab z!"),
                                         (117, 1, b""),
                                         (123, 0, b"long text 09: " * 5)):
                    outputs = []
                    for binary, symbols, image in builds:
                        patched = bytearray(image)
                        for symbol, values in (
                            ("input_y", bytes([y])), ("input_skip", bytes([skip])),
                            ("input_seed", bytes([marker]) + payload + b"\0"),
                        ):
                            offset = symbol_address(symbols, symbol) - 0x8000
                            patched[offset:offset + len(values)] = values
                        binary.write_bytes(patched)
                        result, _, pc, _, _ = execute_vector(
                            emulator, binary, symbols, counter=1_000_000)
                        assert result == 0 and pc == symbol_address(symbols, "test_done")
                        ram = binary.with_suffix(".ram").read_bytes()
                        at = symbol_address(symbols, "exit_sp")
                        assert ram[at:at + 2] == b"\0\xff", "stack unbalanced"
                        assert ram[at + 2:at + 4] == b":\\", "IY changed"
                        outputs.append((ram[0x4000:0x5B00], ram[0x6000:0x601C],
                                        ram[0x6400:0x6450], ram[at:at + 14]))
                    assert outputs[0] == outputs[1], (defines, marker, y, skip)
                    assert outputs[1][0] != screen or not payload
    print("chat render tail: PASS (36 original/shared Z80 pairs; 13 bytes removed)")


ORIGINAL_INPUT_HEAD = """_spectrum_render_input:
    ld (notice_ptr), hl
    ld a, NETCHESSZX_INPUT_ROW
    ld c, ATTR_TEXT
    call clear_text_row
"""


def run_render_input_vector() -> None:
    """The input row is the same with and without clearing it first."""
    assembler = required_tool("z80asm")
    emulator = required_tool("z88dk-ticks")
    source = (ROOT / "asm/ula/log_view.inc").read_text()
    renderer = source[source.index("_spectrum_render_input:"):
                      source.index("_spectrum_render_input_cell:")]
    assert "clear_text_row" not in renderer and renderer.count("push hl") == 1
    original = renderer.replace("_spectrum_render_input:\n    push hl\n",
                                ORIGINAL_INPUT_HEAD, 1)
    original = original.replace("    pop hl\n", "    ld hl, (notice_ptr)\n", 1)
    assert "push hl" not in original and "pop hl" not in original
    text = (ROOT / "asm/ula/text.inc").read_text()
    primitives = (ROOT / "asm/ula/panel_primitives.inc").read_text()
    clear = (primitives[primitives.index("pixel_down_hl:"):
                        primitives.index("clear_right_text_row:")]
             + primitives[primitives.index("font_scanline:"):])
    entries = (ROOT / "asm/ula/panel_entries.inc").read_text()
    at = entries.index("attr_cell_for_tmpcol:")
    clear += entries[at:entries.index("\n\n", at) + 1]
    rng = random.Random(0x1267)
    font = bytes(rng.randrange(256) for _ in range(512))
    variables = ("text_ptr", "notice_ptr", "tmp_row", "tmp_col", "tmp_char",
                 "tmp_scan", "current_attr", "tmp_attr", "piece_scan", "sprite_ptr",
                 "piece_row", "piece_col", "ikkle_tall", "render_skip_clear")
    constants = "".join(f"DEFC {name} = {0x6000 + 2 * i}\n"
                        for i, name in enumerate(variables))
    harness = """SECTION code_user
INCLUDE "ui_layout.inc"
test_start:
    ld sp,0xff00
    ld hl,screen_seed
    ld de,0x4000
    ld bc,6912
    ldir
    ld hl,input_seed
    ld iy,0x5c3a
    call _spectrum_render_input
    ld (exit_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done
input_prompt_msg: DEFM "> "
    DEFB 0
"""
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        builds = []
        for name, code in (("original", original), ("direct", renderer)):
            asm = tmp / f"{name}.asm"
            asm.write_text(harness + constants + code + text + clear
                           + 'INCLUDE "asm/ula/address.inc"\n'
                           + "exit_sp: DEFW 0\ntest_result: DEFB 255\n"
                           + "input_seed: DEFS 80\nfont_packed:\nfont_lut:\n"
                           + "timer_ikkle_packed:\n DEFB "
                           + ",".join(map(str, font)) + "\n"
                           + 'screen_seed: BINARY "screen.bin"\n')
            (tmp / "screen.bin").write_bytes(
                bytes(rng.randrange(256) for _ in range(6912)) if not builds
                else (tmp / "screen.bin").read_bytes())
            binary = asm.with_suffix(".bin")
            symbols = assemble_vector(assembler, asm, [], binary)
            builds.append((binary, symbols, binary.read_bytes()))
        assert len(builds[0][2]) - len(builds[1][2]) == 11
        for length in (0, 1, 2, 61, 62, 63, 79):
            payload = bytes(rng.randrange(33, 127) for _ in range(length)) + b"\0"
            outputs = []
            for binary, symbols, image in builds:
                patched = bytearray(image)
                offset = symbol_address(symbols, "input_seed") - 0x8000
                patched[offset:offset + len(payload)] = payload
                binary.write_bytes(patched)
                result, _, pc, _, _ = execute_vector(
                    emulator, binary, symbols, counter=1_000_000)
                assert result == 0 and pc == symbol_address(symbols, "test_done")
                ram = binary.with_suffix(".ram").read_bytes()
                at = symbol_address(symbols, "exit_sp")
                assert ram[at:at + 2] == b"\0\xff", "stack unbalanced"
                outputs.append(ram[0x4000:0x5B00])
            assert outputs[0] == outputs[1], length
            assert outputs[1][0x1800 + 23 * 32:] == bytes([7]) * 32
    print("input row: PASS (7 clear/direct Z80 pairs; 11 bytes removed)")


if __name__ == "__main__":
    run_log_render_tail_vector()
    run_render_input_vector()
