#!/usr/bin/env python3
"""Execute production piece-set loads through real 128K banks and IM2 IRQs."""

import re
import subprocess
import tempfile
from pathlib import Path

from test_classic_boot import assemble
from asm_harness import ROOT, required_tool, symbol_address
from pack_single_tap import DAT_BASE


HARNESS = r"""
ORG 0x8000
DEFC NETCHESSZX_CLASSIC_BOOT = 1
DEFC _spectrum_classic_128k = 0xfa00
DEFC ovl_piece_cache_ready = 0xfa01
DEFC ovl_handle = 0xfa03
DEFC asset_load_addr = 0x6001
DEFC asset_piece_offset = 889
DEFC piece_sprite_set_size = 384
DEFC piece_set_extra_offset = 1273
DEFC ovl_atlas_count = {count}
DEFC classic_dat_base = {dat_base}
INCLUDE "asm/esxdos/classic_bank_layout.inc"

test_start:
    di
    ld sp, 0xfd00
    ld hl, piece_data
    ld ix, set_banks
seed_tail:
    ld bc, 0x7ffd
    ld a, (ix+0)
    out (c), a
    ld de, 0xf800
    ld bc, 384
    ldir
    push hl
    call install_im2
    pop hl
    ld a, 0xa5
    ld (0xf7ff), a
    ld (0xf980), a
    inc ix
    ld a, ixl
    cp set_banks_end & 0xff
    jr nz, seed_tail
    ld bc, 0x7ffd
    ld a, 0x10
    out (c), a
    call install_im2
    ld a, {flag}
    ld (_spectrum_classic_128k), a
    ld a, {ready}
    ld (ovl_piece_cache_ready), a
    ld a, 0xc3
    ld (8), a
    ld hl, rst8_handler
    ld (9), hl
    ld a, 0xfe
    ld i, a
    im 2
    ld ix, 0x1357
    ld iy, 0x5c3a
    ei
{calls}
    di
    ld ix, set_banks
dump_tail:
    ld bc, 0x7ffd
    ld a, (ix+0)
    out (c), a
    ld hl, 0xf800
    ld de, 384
    call emit_block
    inc ix
    ld a, ixl
    cp set_banks_end & 0xff
    jr nz, dump_tail
    ld a, (0xf7ff)
    ld hl, 0xf980
    and (hl)
    ld (hl), a
    ld de, 1
    call emit_block
    ld bc, 0x7ffd
    ld a, 0x10
    out (c), a
    ld hl, metadata
    ld de, 20
    call emit_block
    ld a, 10
    call emit_char
test_done:
    jp test_done

install_im2:
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 256
    ld (hl), 0xfd
    ldir
    ld a, 0xc3
    ld (0xfdfd), a
    ld hl, isr
    ld (0xfdfe), hl
    ret
isr:
    push hl
    ld hl, (metadata + 10)
    inc hl
    ld (metadata + 10), hl
    pop hl
    ei
    reti
ovl_close_overlay_file:
    ld a, 0xee
    ld hl, metadata
    inc (hl)
    ret
ovl_esx_open_readonly:
    ld hl, metadata + 1
    inc (hl)
    ld a, 7
    or a
    ret
ovl_close:
    ld hl, metadata + 2
    inc (hl)
    ret
ovl_read_chunked:
    push iy
    rst 8
    defb 0x9d
    pop iy
    ret
rst8_handler:
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    cp 0x9f
    jr z, seek
    ld hl, metadata + 4
    inc (hl)
    ld hl, (file_pos)
    ld de, piece_data - asset_piece_offset
    add hl, de
    push ix
    pop de
    ldir
    jr io_done
seek:
    ld hl, -classic_dat_base            ; DAT offset, or garbage past 64K
    add hl, de
    add hl, bc
    ld (file_pos), hl
    ld hl, metadata + 3
    inc (hl)
io_done:
    ld iy, 0xdead
    or a
    ret
asset_filename: DEFM "SHATRANJ.TAP", 0
set_banks: DEFB 0x13, 0x14, 0x16
set_banks_end:
file_pos: DEFW 0
metadata: DEFB 0, 0, 0, 0, 0, 0x52, 0x73, 0x94, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
DEFC _spectrum_overlay_loaded_id = metadata + 5
DEFC ovl_cache_ready = metadata + 6
DEFC ovl_call_active = metadata + 7

capture:
    ld (metadata + 16), hl
    ld a, i
    ld (metadata + 8), a
    push af
    pop bc
    ld a, c
    and 4
    ld (metadata + 9), a
    push ix
    pop hl
    ld (metadata + 12), hl
    push iy
    pop hl
    ld (metadata + 14), hl
    ld hl, 2
    add hl, sp
    ld de, 0xfd00
    or a
    sbc hl, de
    ld (metadata + 18), hl
    ld hl, asset_load_addr + asset_piece_offset
    ld de, 384
    jp emit_block
emit_block:
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    call emit_nibble
    ld a, (hl)
    call emit_nibble
    inc hl
    dec de
    ld a, d
    or e
    jr nz, emit_block
    ret
emit_nibble:
    and 15
    add a, '0'
    cp '9' + 1
    jr c, emit_char
    add a, 7
emit_char:
    push bc
    ld bc, 255
    out (c), a
    pop bc
    ret
"""


def main():
    source = (ROOT / "asm/esxdos/overlay_loader.asm").read_text()
    piece = source.split("_netchesszx_piece_set_load:", 1)[1].split(
        "IFNDEF NETCHESSZX_CLASSIC_BOOT\nIFDEF NETCHESSZX_SPECTRANEXT\n"
        "SECTION spxn_boot\nENDIF\n_spectrum_assets_fatal:", 1)[0]
    results = source.split("assets_success:", 1)[1].split(
        "IFNDEF NETCHESSZX_SPECTRANEXT\nassets_fail_close:", 1)[0]
    failure = source.split("assets_fail:\n", 1)[1].split(
        "_netchesszx_piece_set_load:", 1)[0]
    copy = source.split("ovl_bank_copy:", 1)[1].split("ovl_bank_ports:", 1)[0]
    data = bytes((n * 13 + n // 384) & 255 for n in range(1152))
    indices = (0, 1, 2, 3, 255)
    calls = "\n".join(f"    ld hl, {index}\n"
                      "    call _netchesszx_piece_set_load\n"
                      "    call capture" for index in indices)
    cases = [(count, flag, ready) for count in (27, 28, 35)
             for flag in (0, 1, 2) for ready in (0, 1) if flag or not ready]
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "pieces.dat").write_bytes(data)
        for count, flag, ready in cases:
            path = work / "vector.asm"
            path.write_text(HARNESS.format(count=count, flag=flag, ready=ready,
                                          calls=calls, dat_base=DAT_BASE)
                            + "\nassets_success:" + results
                            + "\nassets_fail:" + failure
                            + "\n_netchesszx_piece_set_load:" + piece
                            + "\novl_bank_copy:" + copy
                            + '\npiece_data: BINARY "pieces.dat"\nASSERT $ < 0xc000\n')
            binary = work / "vector.bin"
            symbols = assemble(path, binary, work)
            result = subprocess.run(
                [required_tool("z88dk-ticks"), "-mz80", "-b",
                 "zx128" if flag else "standard", "-int",
                 "1000" if flag == 1 else "70908", "-l", "0x8000",
                 "-pc", "8000", "-end", f"{symbol_address(symbols, 'test_done'):x}",
                 "-counter", "6000000", "-iochar", "255", "vector.bin"],
                cwd=work, text=True, capture_output=True)
            assert result.returncode == 0, result.stdout + result.stderr
            match = re.search(r"^([0-9A-F]+)$", result.stdout, re.M)
            assert match, result.stdout + result.stderr
            snapshot = bytes.fromhex(match[1])
            for n, index in enumerate(indices):
                actual = index if index < 3 else 0
                assert snapshot[n * 384:(n + 1) * 384] == data[actual * 384:(actual + 1) * 384], (count, flag, ready, index)
            # 48K has no banks: the three tails alias one, last seeded with set 2.
            tails = data if flag else data[768:] * 3
            assert snapshot[1920:3072] == tails and snapshot[3072] == 0xa5, (count, flag, ready)
            meta = snapshot[3073:]
            cached = ready
            assert meta[:5] == bytes([5, *([0] * 4 if cached else [5] * 4)]), (count, flag, ready, meta)
            assert meta[5:10] == bytes([0x52, 0x73, 0x94, 0xfe, 4]), (count, flag, ready, meta)
            assert meta[12:] == bytes.fromhex("57133A5C01000000"), (count, flag, ready, meta)
            assert int.from_bytes(meta[10:12], "little") > 0

        # Direct ovl_bank_copy under DI on 128K/+2 (flag=2) must re-enable
        # interrupts before HALT (recovering from a prior divMMC NMI RET) and
        # return with I=0xFE and IFF1=1.
        di_calls = (
            "    di\n"
            "    ld a, 0x14\n"
            "    ld hl, 0xf800\n"
            "    ld de, asset_load_addr + asset_piece_offset\n"
            "    ld bc, 384\n"
            "    call ovl_bank_copy\n"
            "    call capture"
        )
        path = work / "vector_di.asm"
        path.write_text(HARNESS.format(count=27, flag=2, ready=1, calls=di_calls,
                                       dat_base=DAT_BASE)
                        + "\nassets_success:" + results
                        + "\nassets_fail:" + failure
                        + "\n_netchesszx_piece_set_load:" + piece
                        + "\novl_bank_copy:" + copy
                        + '\npiece_data: BINARY "pieces.dat"\nASSERT $ < 0xc000\n')
        binary = work / "vector_di.bin"
        symbols = assemble(path, binary, work)
        result = subprocess.run(
            [required_tool("z88dk-ticks"), "-mz80", "-b", "zx128", "-int",
             "70908", "-l", "0x8000", "-pc", "8000", "-end",
             f"{symbol_address(symbols, 'test_done'):x}", "-counter", "6000000",
             "-iochar", "255", "vector_di.bin"],
            cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
        match = re.search(r"^([0-9A-F]+)$", result.stdout, re.M)
        assert match, result.stdout + result.stderr
        snapshot = bytes.fromhex(match[1])
        assert snapshot[:384] == data[384:768], "direct DI ovl_bank_copy data mismatch"
        assert snapshot[384:1536] == data and snapshot[1536] == 0xa5
        meta = snapshot[1537:]
        assert meta[8:10] == bytes([0xfe, 4]), ("I/IFF1 not restored", meta)
        assert meta[12:16] == bytes.fromhex("57133A5C"), meta
        assert int.from_bytes(meta[10:12], "little") > 0
    print(f"[OK] Classic piece cache: {len(cases)} banked vectors + DI ovl_bank_copy NMI-recovery check")


if __name__ == "__main__":
    main()
