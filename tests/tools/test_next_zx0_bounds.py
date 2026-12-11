#!/usr/bin/env python3
"""Run the production Next ZX0 decoder on valid and overlong streams."""
from pathlib import Path
import tempfile

from test_spectrum_asm_vectors import ROOT, assemble_vector, execute_vector, required_tool


def main():
    source_text = (ROOT / "asm/next/overlay_loader_next.asm").read_text()
    assert "call next_dzx0_standard\n    jr c, next_expand_bad" in source_text
    decoder = source_text.split("next_dzx0_standard:", 1)[1]
    harness = r"""
SECTION code_user
PUBLIC test_start, test_done, test_result
test_start:
    ld sp, 0xff00
    ld ix, 0x1234
    ld iy, 0x5678
    ld a, 0xa5
    ld (0x6000), a
    ld hl, valid_stream
    ld de, 0x4000
    call next_dzx0_standard
    jp c, test_fail
    ld a, d
    cp 0x60
    jp nz, test_fail
    ld a, e
    or a
    jp nz, test_fail
    ld a, (0x4000)
    inc a
    jp nz, test_fail
    ld a, (0x5fff)
    inc a
    jp nz, test_fail
    ld a, (0x6000)
    cp 0xa5
    jp nz, test_fail

    ; Valid stream with an overlong match must stop before touching 0x6000.
    ld hl, overflow_stream
    ld de, 0x4000
    call next_dzx0_standard
    jp nc, test_fail
    ld a, (0x6000)
    cp 0xa5
    jp nz, test_fail

    ; A longer corrupt stream must not reach the resident mirror at 0x7000.
    ld a, 0xa5
    ld (0x7000), a
    ld hl, mirror_stream
    ld de, 0x4000
    call next_dzx0_standard
    jp nc, test_fail
    ld a, (0x7000)
    cp 0xa5
    jp nz, test_fail

    ; Two literal bytes cannot be written into a one-byte remaining window.
    ld a, 0xa5
    ld (0x5fff), a
    ld hl, literal_stream
    ld de, 0x5fff
    call next_dzx0_standard
    jp nc, test_fail
    ld a, (0x5fff)
    cp 0xa5
    jp nz, test_fail
    ld a, (0x6000)
    cp 0xa5
    jp nz, test_fail
    ; BC=0 means a 64 KiB LDIR and is never a valid chunk.
    ld de, 0x4000
    ld bc, 0
    call next_dzx0_check_room
    jp nc, test_fail
    ; An exact one-byte remainder is allowed.
    ld de, 0x5fff
    ld bc, 1
    call next_dzx0_check_room
    jp c, test_fail
    push ix
    pop hl
    ld de, 0x1234
    or a
    sbc hl, de
    jp nz, test_fail
    push iy
    pop hl
    ld de, 0x5678
    or a
    sbc hl, de
    jp nz, test_fail
    xor a
    ld (test_result), a
test_done:
    jp test_done
test_fail:
    ld a, 1
    ld (test_result), a
    jp test_done
test_result: DEFB 255
; Streams produced by z88dk-zx0 from FF*8192, FF*8193, and 12 34.
valid_stream: DEFB 0x95,0xff,0x55,0x55,0x70,0x00,0x08
overflow_stream: DEFB 0x80,0xff,0x00,0x00,0x0c,0x00,0x02
literal_stream: DEFB 0x30,0x12,0x34,0x00,0x08
mirror_stream: DEFB 0x90,0x58,0x00,0x00,0x0c,0x00,0x02
next_dzx0_standard:
""" + decoder
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        source = temp / "next_zx0_bounds.asm"
        source.write_text(harness, encoding="ascii")
        binary = temp / "next_zx0_bounds.bin"
        symbols = assemble_vector(required_tool("z80asm"), source, [], binary)
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"), binary, symbols, counter=1_000_000
        )
        assert result == 0, f"Next ZX0 bounds: result={result} pc={pc:04x} {output}"
    print("Next ZX0 bounds vector passed")


if __name__ == "__main__":
    main()
