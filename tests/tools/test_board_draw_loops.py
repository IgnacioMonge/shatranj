#!/usr/bin/env python3
"""Z80 vectors for three resident screen loops against a Python model.

draw_board walks the 64 squares, draw_piece_sprite_16x16 blits one piece and
clear_right_pixel_band_abs blanks scanlines of the side panel.
"""

from __future__ import annotations

import random
import tempfile
from pathlib import Path

from asm_harness import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)

HARNESS = """SECTION code_user
INCLUDE "ui_layout.inc"
DEFC board_ptr = 0x6000
DEFC board_row = 0x6002
DEFC board_col = 0x6003
test_start:
    ld sp,0xff00
    ld hl,screen_seed
    ld de,0x4000
    ld bc,6912
    ldir
    ld hl,board_seed
    ld (board_ptr),hl
    ld hl,(param_board)
    ld (board_row),hl
    ld bc,(param_bc)
    ld a,(param_op)
    or a
    jr z,op_board
    dec a
    ld a,(param_a)
    jr z,op_piece
    call clear_right_pixel_band_abs
    jr op_done
op_piece:
    call draw_piece_sprite_16x16
    jr op_done
op_board:
    call draw_board
op_done:
    ld (exit_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done

; Logs row, column and piece, then leaves no register as it found it.
draw_board_square_view:
    ld hl,(log_ptr)
    ld de,(board_row)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    ld hl,0xffff
    ld d,h
    ld e,l
    ld b,h
    ld c,l
    xor a
    ret

; The real one reads the square the board loop set, and changes D.
square_parity:
    ld a,(board_row)
    ld d,a
    ld a,(board_col)
    add a,d
    and 1
    ret

panel: DEFB NETCHESSZX_INFO_PANEL_COL, NETCHESSZX_INFO_PANEL_WIDTH_BYTES
param_op: DEFB 0
param_a: DEFB 0
param_bc: DEFW 0
param_board: DEFW 0
exit_sp: DEFW 0
test_result: DEFB 255
log_ptr: DEFW log
log: DEFS 200
psfc_piece_chars: DEFM "KQRBNP"
board_seed: BINARY "board.bin"
piece_sprites_16x16: BINARY "sprites.bin"
screen_seed: BINARY "screen.bin"
"""


def span(path: str, start: str, end: str) -> str:
    text = (ROOT / path).read_text()
    return text[text.index(start):text.index(end)]


def char_row_address(row: int, scan: int, col: int) -> int:
    return 0x4000 + ((row & 0x18) << 8) + (scan << 8) + ((row & 7) << 5) + col


def run_board_draw_loops_vector() -> None:
    assembler = required_tool("z80asm")
    emulator = required_tool("z88dk-ticks")
    pieces = (ROOT / "asm/spectrum/piece_draw.inc").read_text()
    code = (span("asm/ula/board_2d.inc", "draw_board:", "INCLUDE")
            + pieces
            + span("asm/ula/panel_primitives.inc", "clear_right_pixel_band_abs:",
                   "clear_right_text_row:")
            + 'INCLUDE "asm/ula/address.inc"\n')
    order = "KQRBNP"                # the asset string, psfc_piece_chars
    rng = random.Random(0xB0A2D)
    screen = bytes(rng.randrange(256) for _ in range(6912))
    sprites = bytes(rng.randrange(256) for _ in range(12 * 32))
    board = bytes(rng.randrange(256) for _ in range(64))
    cases = [(0, 0, 0, 0)]
    cases += [(1, ord(piece), row, col)
              for piece, row, col in (("K", 0, 0), ("q", 6, 30), ("r", 7, 13),
                                      ("B", 15, 2), ("n", 22, 9), ("P", 3, 3),
                                      ("p", 16, 28), ("x", 5, 5), (" ", 9, 9))]
    cases += [(2, y, lines, 0) for y, lines in
              ((0, 1), (7, 4), (60, 8), (52, 76), (110, 58), (124, 4), (63, 43),
               (191, 1), (0, 192))]
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        (tmp / "screen.bin").write_bytes(screen)
        (tmp / "sprites.bin").write_bytes(sprites)
        (tmp / "board.bin").write_bytes(board)
        asm = tmp / "loops.asm"
        asm.write_text(HARNESS + code)
        binary = asm.with_suffix(".bin")
        symbols = assemble_vector(assembler, asm, [], binary)
        image = binary.read_bytes()

        def at(name: str) -> int:
            return symbol_address(symbols, name)

        panel_col, panel_width = image[at("panel") - 0x8000:][:2]
        for op, a, b, c in cases:
            patched = bytearray(image)
            square = (rng.randrange(8), rng.randrange(8))
            offset = at("param_op") - 0x8000
            patched[offset:offset + 6] = bytes((op, a, c, b, *square))
            binary.write_bytes(patched)
            result, _, pc, _, _ = execute_vector(emulator, binary, symbols,
                                                 counter=4_000_000)
            assert result == 0 and pc == at("test_done"), (op, a, b, c)
            ram = binary.with_suffix(".ram").read_bytes()
            assert ram[at("exit_sp"):][:2] == b"\0\xff", "stack unbalanced"
            expected = bytearray(screen)
            log = b""
            if op == 0:
                log = b"".join(bytes((row, col, board[8 * row + col]))
                               for row in range(8) for col in range(8))
            elif op == 1 and chr(a).upper() in order:
                index = 2 * order.index(chr(a).upper()) + (chr(a).islower() ^ (sum(square) & 1))
                for line in range(16):
                    address = char_row_address(b + line // 8, line % 8, c) - 0x4000
                    expected[address:address + 2] = sprites[32 * index + 2 * line:][:2]
            elif op == 2:
                for y in range(a, a + b):
                    address = (((y & 0xC0) << 5) + ((y & 7) << 8) + ((y & 0x38) << 2)
                               + panel_col)
                    expected[address:address + panel_width] = bytes(panel_width)
            assert ram[0x4000:0x5B00] == expected, (op, a, b, c)
            assert ram[at("log"):][:200] == log.ljust(200, b"\0"), (op, a, b, c)
    print(f"board draw loops: PASS ({len(cases)} cases against the model)")


if __name__ == "__main__":
    run_board_draw_loops_vector()
