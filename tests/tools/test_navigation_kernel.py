#!/usr/bin/env python3
"""Compare native board navigation with the retained C on the Z80."""

import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, sdcc_ix_helpers,
    symbol_address,
)


def main():
    assembler = required_tool("z80asm")
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        sources = []
        for oracle in (False, True):
            output = temp / ("oracle.asm" if oracle else "native.asm")
            flags = (["-DNETCHESSZX_HOST_TEST",
                      "-Dspectrum_space_neighbor=navigation_oracle"] if oracle else [])
            run = subprocess.run([
                required_tool("zcc"), "+z80", "-vn", "-clib=sdcc_iy", "-SO3",
                "-compiler=sdcc", "-Cs--no-reg-params", "--opt-code-size",
                "--fomit-frame-pointer", "-Cs--max-allocs-per-node50000",
                "-DNETCHESSZX_SDCC_IY", f"-I{ROOT / 'src'}", *flags,
                "-S", str(ROOT / "src/spectrum/ui/chess_navigation.c"), "-o", str(output),
            ], cwd=temp, capture_output=True, text=True)
            assert run.returncode == 0, run.stdout + run.stderr
            sources.append(output)
        positions = [row | (col << 8) for row in range(8) for col in range(8)]
        positions += [0x0008, 0x0800, 0x0808, 0xff00, 0x00ff, 0xffff, 0xff07, 0x07ff]
        harness = temp / "navigation.asm"
        harness.write_text('''SECTION code_user
PUBLIC _spectrum_gui_is_board_flipped
EXTERN _spectrum_space_neighbor, _navigation_oracle
test_start:
    ld sp,0xff00
    ld ix,0x369c
    ld iy,0x5c3a
    ld hl,positions
position_loop:
    ld (position_pointer),hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (position),de
    ld hl,flips
flip_loop:
    ld (flip_pointer),hl
    ld a,(hl)
    ld (flipped),a
    xor a
    ld (key),a
key_loop:
    call compare_case
    ld hl,key
    inc (hl)
    jr nz,key_loop
    ld hl,(flip_pointer)
    inc hl
    ld de,flips_end
    or a
    sbc hl,de
    add hl,de
    jr nz,flip_loop
    ld hl,(position_pointer)
    inc hl
    inc hl
    ld de,positions_end
    or a
    sbc hl,de
    add hl,de
    jr nz,position_loop
    xor a
    ld (test_result),a
test_done: jp test_done
compare_case:
    ld hl,(key)
    push hl
    ld hl,(position)
    push hl
    call _navigation_oracle
    pop de
    pop de
    ld (expected),hl
    call check_registers
    ld hl,(key)
    push hl
    ld hl,(position)
    push hl
    call _spectrum_space_neighbor
    pop de
    pop de
    ld (actual),hl
    call check_registers
    ld hl,(expected)
    ld de,(actual)
    or a
    sbc hl,de
    ret z
failed:
    ld a,1
    ld (test_result),a
    jp test_done
check_registers:
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    ld hl,0
    add hl,sp
    ld de,0xfefc
    or a
    sbc hl,de
    jr nz,failed
    push ix
    pop hl
    ld de,0x369c
    or a
    sbc hl,de
    jr nz,failed
    push iy
    pop hl
    ld de,0x5c3a
    or a
    sbc hl,de
    jr nz,failed
    ret
_spectrum_gui_is_board_flipped:
    ld a,(flipped)
    ld l,a
    ld h,0xab
    ld bc,0x9876
    ld de,0x5432
    ret
test_result: defb 255
position_pointer: defw 0
flip_pointer: defw 0
position: defw 0
key: defb 0,165
flipped: defb 0
expected: defw 0
actual: defw 0
saved_ix: defw 0
saved_iy: defw 0
saved_sp: defw 0
flips: defb 0,1,2,255
flips_end:
positions: defw ''' + ",".join(map(str, positions)) + "\npositions_end:\n", encoding="ascii")
        binary = temp / "navigation.bin"
        symbols = assemble_vector(assembler, harness, sources + sdcc_ix_helpers(assembler),
                                  binary, ["__SDCC_IX"])
        result, _, pc, _, _ = execute_vector(required_tool("z88dk-ticks"), binary,
                                              symbols, counter=250000000)
        ram = binary.with_suffix(".ram").read_bytes()
        detail = {name: int.from_bytes(ram[symbol_address(symbols, name):
                                          symbol_address(symbols, name) + size], "little")
                  for name, size in (("position", 2), ("key", 1), ("flipped", 1),
                                     ("expected", 2), ("actual", 2),
                                     ("saved_ix", 2), ("saved_iy", 2), ("saved_sp", 2))}
        detail.update(result=result, pc=pc, done=symbol_address(symbols, "test_done"))
        assert result == 0 and pc == symbol_address(symbols, "test_done"), detail
        print(f"Navigation native/C: {len(positions) * 256 * 4} key/position/flip and ABI cases passed")


if __name__ == "__main__":
    main()
