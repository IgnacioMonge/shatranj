#!/usr/bin/env python3
"""Compare production reset/clear Z80 with the retained portable C oracle."""

import random
import re
import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)


def c_oracle(temp, source):
    portable = re.search(
        r"#else\n(void spectrum_board_reset\(void\).*?)\n#endif", source, re.S,
    )
    assert portable, "missing portable reset/clear oracle"
    fixture = temp / "oracle.c"
    fixture.write_text('''#include <stdio.h>
#include "common/chess/rules_compact.h"
#define NO_EP NETCHESSZX_RULE_NO_SQUARE
static char chess_board[64];
static int8_t rules_board[64];
static uint8_t side_to_move, castle_rights;
static int8_t ep_square;
''' + portable[1] + '''
int main(void) {
    unsigned op, i;
    for (op = 0; op < 2; ++op) {
        if (op) spectrum_board_reset(); else spectrum_board_clear();
        for (i = 0; i < 64; ++i) printf("%02x", (unsigned char)chess_board[i]);
        for (i = 0; i < 64; ++i) printf("%02x", (unsigned char)rules_board[i]);
        printf("%02x%02x%02x\\n", side_to_move, castle_rights, (uint8_t)ep_square);
    }
    return 0;
}
''', encoding="ascii")
    executable = temp / "oracle.exe"
    subprocess.run([required_tool("gcc"), "-std=c99", "-Wall", "-Wextra", "-Werror",
                    f"-I{ROOT / 'src'}", str(fixture), "-o", str(executable)],
                   check=True, capture_output=True)
    output = subprocess.check_output([str(executable)], text=True)
    return [bytes.fromhex(line) for line in output.splitlines()]


def check_layout(defines):
    run = subprocess.run(
        [required_tool("gcc"), "-E", "-P", "-x", "c",
         f"-I{ROOT / 'src'}", "-include", "spectrum/lowram_map.h",
         *(f"-D{name}" for name in defines), "-"],
        input="NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR\nNETCHESSZX_LOWRAM_RULES_BOARD_ADDR\n",
        capture_output=True, text=True, check=True,
    )
    assert [int(value, 0) for value in run.stdout.split()] == [0x5f60, 0x5fa0]


def check_vectors(temp, source, expected, defines):
    bodies = []
    for name in ("reset", "clear"):
        match = re.search(
            rf"void spectrum_board_{name}\(void\) __naked\s*\{{\s*#asm\n(.*?)#endasm",
            source, re.S,
        )
        assert match, f"missing production {name} ASM"
        bodies.append(f"_spectrum_board_{name}:\n" + match[1])
    harness = temp / "board.asm"
    harness.write_text('''SECTION code_user
NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR EQU 0x5f60
NETCHESSZX_LOWRAM_RULES_BOARD_ADDR EQU 0x5fa0
test_start:
    ld sp,0xff00
    ld ix,(ix_seed)
    ld iy,(iy_seed)
    ld hl,seed
    ld de,0x5f40
    ld bc,192
    ldir
    ld hl,stack_seed
    ld de,0xfee0
    ld bc,64
    ldir
    ld a,(operation)
    or a
    jr z,clear
    call _spectrum_board_reset
    jr finished
clear:
    call _spectrum_board_clear
finished:
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done
test_result: defb 255
operation: defb 0
ix_seed: defw 0
iy_seed: defw 0
saved_ix: defw 0
saved_iy: defw 0
saved_sp: defw 0
seed: defs 192
stack_seed: defs 64,0xa5
side_guard: defb 0xa5
_side_to_move: defb 0xa5
castle_guard: defb 0xa5
_castle_rights: defb 0xa5
ep_guard: defb 0xa5
_ep_square: defb 0xa5
state_guard: defb 0xa5
''' + "\n".join(bodies), encoding="ascii")
    binary = temp / "board.bin"
    symbols = assemble_vector(required_tool("z80asm"), harness, [], binary, defines)
    addr = lambda name: symbol_address(symbols, name)
    original = binary.read_bytes()
    rng = random.Random(0x5f60)
    seeds = [bytes([value]) * 192 for value in (0, 0xff, 0x2e, 0xa5)]
    seeds += [rng.randbytes(192) for _ in range(4)]
    count = 0
    for op in (0, 1):
        for index, seed in enumerate(seeds):
            image = bytearray(original)
            ix, iy = (0x1234, 0x5c3a) if index % 2 else (0xabcd, 0x9876)
            for name, value in (("seed", seed), ("operation", bytes([op])),
                                ("ix_seed", ix.to_bytes(2, "little")),
                                ("iy_seed", iy.to_bytes(2, "little"))):
                offset = addr(name) - 0x8000
                image[offset:offset + len(value)] = value
            binary.write_bytes(image)
            result, _, pc, _, _ = execute_vector(
                required_tool("z88dk-ticks"), binary, symbols, counter=20000,
            )
            case = (defines, op, index)
            assert result == 0 and pc == addr("test_done"), case
            ram = binary.with_suffix(".ram").read_bytes()
            state = ram[0x5f60:0x5fe0] + bytes(
                ram[addr(name)] for name in ("_side_to_move", "_castle_rights", "_ep_square")
            )
            assert state == expected[op], case
            assert ram[0x5f40:0x5f60] == seed[:32], case
            assert ram[0x5fe0:0x6000] == seed[-32:], case
            for name in ("side_guard", "castle_guard", "ep_guard", "state_guard"):
                assert ram[addr(name)] == 0xa5, (case, name)
            for name, value in (("saved_ix", ix), ("saved_iy", iy), ("saved_sp", 0xff00)):
                assert int.from_bytes(ram[addr(name):addr(name) + 2], "little") == value, (case, name)
            assert ram[0xfee0:0xfefc] == bytes([0xa5]) * 28, case
            assert ram[0xff00:0xff20] == bytes([0xa5]) * 32, case
            count += 1
    return count


def main():
    source = (ROOT / "src/spectrum/board/board.c").read_text()
    with tempfile.TemporaryDirectory(prefix="board-reset-z80-") as directory:
        temp = Path(directory)
        expected = c_oracle(temp, source)
        total = 0
        for defines in ([], ["NETCHESSZX_NEXT_BANKING"], ["NETCHESSZX_SPECTRANEXT"]):
            check_layout(defines)
            total += check_vectors(temp, source, expected, defines)
    print(f"BOARD reset/clear: {total} ASM/C differential vectors; cells, metadata, guards, SP, IX/IY")


if __name__ == "__main__":
    main()
