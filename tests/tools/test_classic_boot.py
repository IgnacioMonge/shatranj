#!/usr/bin/env python3
"""Exercise the Classic capsule with banked RAM, esxDOS faults and IM2 IRQs."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from asm_harness import ROOT, required_tool, symbol_address
from gen_overlay_atlas import build_header, write_table
from gen_ui_layout import layout_asm
from gen_assets import MENU_COLD_SLOT
from pack_single_tap import DAT_BASE, OVL_BASE
from package_classic_boot import BOOT_SYMBOLS, BOOT_TABLES

UI_LAYOUT = layout_asm(ROOT / "src/spectrum/ui/layout_zx.h")


# Distinct payloads reach every bank; maximum-size entries end at slot boundaries.
SIZES = [2048 if n in (6, 13) else 100 for n in range(29)]
PAYLOADS = [bytes((n * 17 + i) & 255 for i in range(size))
            for n, size in enumerate(SIZES)]
PORTS = (0x11, 0x13, 0x14, 0x16, 0x17)
# Mode: failing F_SEEK, in order: DAT, OVL header, OVL preload, piece DAT.
SEEK_FAULTS = {15: 1, 16: 2, 5: 3, 9: 4}

# Attached TAP: drive, path, folder given to F_CHDIR, file name then opened.
TAP_CASES = {
    "tap-root": (0x40, b"/SHATRANJ.TAP", b"/", b"SHATRANJ.TAP"),
    "tap-folder": (0x40, b"/games/shatranj.tap", b"/games/", b"shatranj.tap"),
    "tap-renamed-drive": (0x48, b"/A/B.C/CHESS16.TAP", b"/A/B.C/", b"CHESS16.TAP"),
    "tap-short": (0x40, b"/X/A.T", b"/X/", b"A.T"),
    "tap-longest": (0x40, b"/X/ABCDEFGH.TAP", b"/X/", b"ABCDEFGH.TAP"),
    "tap-too-long": (0x40, b"/X/ABCDEFGHI.TAP", b"/X/", b"SHATRANJ.TAP"),
    "tap-drive-error": (0x48, b"/X/SHATRANJ.TAP", b"/X/", b"SHATRANJ.TAP"),
    "tap-chdir-error": (0x40, b"/X/SHATRANJ.TAP", b"/X/", b"SHATRANJ.TAP"),
}

HARNESS = r"""
ORG 0x7000
harness_base:
DEFC asset_load_addr = 0x6001
DEFC asset_load_size = 1273
DEFC asset_piece_offset = 889
DEFC piece_sprite_set_size = 384
DEFC ovl_piece_cache_ready = 0xfa04
DEFC _overlay_scratch_base = 0x6600
DEFC frame_clock_frames = 0x5c78
DEFC frame_clock_vector_page = 0xfe
DEFC frame_clock_vector_pointer = 0xfeff
DEFC _classic_high_zero_end = 0xffb5
DEFC _spectrum_classic_128k = 0xfa00
DEFC ovl_handle = 0xfa01
DEFC _last_frame_count = 0xfa02
DEFC ovl_bank_load_end = 0x7080
DEFC title_msg = 0x6100
DEFC version_banner_msg = 0x6100
DEFC banner_info_top_msg = 0x6100
DEFC badge_pattern = 0x6100
DEFC expand_2x = 0x6100
DEFC current_attr = 0x5f00
DEFC tmp_col = 0x5f01
DEFC tmp_scan = 0x5f02
DEFC piece_char = 0x5f03
DEFC fill_attr_line = noop
DEFC draw_ikkle_text_abs_y = noop
DEFC font_scanline = noop
DEFC compute_pixel_base = noop
DEFC opens = 0x2008
DEFC closes = 0x2009
DEFC reads = 0x200a
DEFC seeks = 0x200b
DEFC c3d_ready = 0xfa05
DEFC ovl_div_ready = 0xfa06

noop:
ovl_close_overlay_file:
    ret
ovl_esx_open_readonly:
    ld hl, opens
    inc (hl)
    ld a, (hl)
    cp 1
    jr z, open_ok
    ld a, (case_mode)
    cp 2
    jr z, open_error
    cp 8
    jr nz, open_ok
    ld a, (opens)
    cp 3
    jr z, open_error
open_ok:
    ld hl, 0x5555                       ; the TAP starts with the program
    ld (file_pos), hl
    ld a, (opens)
    add a, 6
    or a
    ret
open_error:
    scf
    ret
ovl_close:
    ld hl, closes
    inc (hl)
    or a
    ret
assets_fail_close:
    call ovl_close
assets_fail:
    pop iy
    pop ix
    ld hl, 0
    ret
assets_success:
    pop iy
    pop ix
    ld hl, 1
    ret
_spectrum_uart_background_pump:
    ret
ovl_filename:
asset_filename: DEFM "SHATRANJ.TAP", 0
_asset_tap_known: DEFB 0
case_mode: DEFB 0
case_seek: DEFB 0                       ; the F_SEEK call that fails
case_tap_error: DEFB 0
case_tap_drive: DEFB 0                  ; 0: no TAP attached
case_tap_path: DEFS 64
tap_calls: DEFB 0
tap_drive_set: DEFB 0
tap_chdir_drive: DEFB 0
tap_folder: DEFS 64
case_lock: DEFB 0
case_signature: DEFW 0
file_pos: DEFW 0
trap_handle: DEFB 0

; The real reader and capsule bracket this hostile esxDOS IY clobber.
rst8_handler:
    ld (trap_handle), a
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    cp 0x8b
    jp z, fake_tapein
    cp 0x89
    jp z, fake_drive
    cp 0xa9
    jp z, fake_chdir
    cp 0x9f
    jp z, fake_seek
    cp 0x9d
    jp nz, io_error
    ld a, (trap_handle)
    cp 7
    jr z, read_dat
    cp 9
    jr z, read_piece_dat
    ld hl, reads
    inc (hl)
    ld a, (case_mode)
    cp 3
    jp z, io_error
    cp 4
    jr z, short_read
    ld a, (reads)
    cp 3
    jr nz, read_ovl
    ld a, (case_mode)
    cp 7
    jp z, io_error
    cp 6
    jr nz, read_ovl
short_read:
    dec bc
read_ovl:
    ld hl, (file_pos)
    ld de, file_image
    add hl, de
read_ovl_copy:
    push bc
    push ix
    pop de
    ldir
    pop bc
    ld hl, (file_pos)
    add hl, bc
    ld (file_pos), hl
    or a
    jp io_done
read_dat:
    ld a, (case_mode)
    cp 1
    jp z, io_error
    ld hl, (file_pos)
    ld a, h
    or l
    jp nz, io_error
    push bc
    push ix
    pop hl
zero_dat:
    ld (hl), 0
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, zero_dat
    ld a, (case_mode)
    cp 14
    jr z, read_dat_done
    push ix
    pop hl
    ld de, 677
    add hl, de
    ex de, hl
    ld hl, dat_fp
    ld bc, 4
    ldir
read_dat_done:
    pop bc
    jr io_done
read_piece_dat:
    ld hl, 0x2016
    inc (hl)
    ld a, (hl)
    cp 4
    ld hl, 384
    ld a, (case_mode)
    jr nz, check_piece_size
    ld hl, {cold_size}
    sub 2                               ; modes 12/13 fail the last read
check_piece_size:
    or a
    sbc hl, bc
    jp nz, io_error
    cp 10
    jp z, io_error
    cp 11
    jr nz, piece_dat_ok
    dec bc
piece_dat_ok:
    ld hl, (file_pos)                   ; one set per read, from offset 889
    ld de, piece_dat - 889
    add hl, de
    jr read_ovl_copy
fake_seek:
    ld hl, seeks
    inc (hl)
    ld a, (case_seek)
    cp (hl)
    jr z, io_error
    ld a, b
    or a
    jr nz, io_error
    ld a, (trap_handle)                 ; DAT (7), OVL (8) and piece DAT (9)
    cp 8
    jr z, seek_ovl
    cp 7
    jr z, seek_dat
    cp 9
    jr nz, io_error
seek_dat:
    ld a, c
    or a
    jr nz, io_error
    ld hl, -{dat_base}
    add hl, de
    jr nc, io_error
    ex de, hl
    jr seek_ok
seek_ovl:
    ld a, c
    cp {ovl_segment}
    jr nz, io_error
    ld hl, -{ovl_offset}
    add hl, de
    jr nc, io_error
    ex de, hl
seek_ok:
    ld (file_pos), de                   ; relative to the DAT or the OVL
    or a
    jr io_done
io_error:
    scf
io_done:
    ld iy, 0xdead
    ret
fake_tapein:
    ld a, b
    cp 2
    jp nz, io_error
    ld a, (trap_handle)
    or a
    jp nz, io_error
    ld a, (case_tap_error)
    cp 1
    jp z, io_error
    ld a, (case_tap_drive)
    or a
    jp z, io_done                       ; as esxDOS: NC, A = 0, no path
    push ix
    pop de
    ld hl, case_tap_path
    ld bc, 64
    ldir
    ld hl, tap_calls
    set 0, (hl)
    jp io_done
fake_drive:
    ld a, (trap_handle)
    ld (tap_drive_set), a
    ld hl, tap_calls
    set 1, (hl)
    ld a, (case_tap_error)
    cp 2
    jp z, io_error
    or a
    jp io_done
fake_chdir:
    ld a, (trap_handle)
    ld (tap_chdir_drive), a
    push ix
    pop hl
    ld de, tap_folder
    ld bc, 64
    ldir
    ld hl, tap_calls
    set 2, (hl)
    ld a, (case_tap_error)
    cp 3
    jp z, io_error
    ld a, (opens)
    or a
    jp nz, io_error                     ; too late: a file is already open
    jp io_done

test_start:
    di
    ld sp, 0xfd00
    ld bc, 0x7ffd
    ld a, 0x10
    out (c), a
    ld a, 0xc3
    ld (8), a
    ld hl, rst8_handler
    ld (9), hl
    ld hl, (case_signature)
    ld (0x3881), hl
    ld hl, 0x2000
    ld de, 0x2001
    ld bc, 255
    ld (hl), 0
    ldir
    ld a, 255
    ld (0x2000), a
    ld a, (case_lock)
    or a
    jr z, seed_banks
    ld bc, 0x7ffd
    ld a, 0x30
    out (c), a
seed_banks:
    ld ix, bank_ports
seed_bank:
    ld a, (ix+0)
    or a
    jr z, seeded
    ld bc, 0x7ffd
    out (c), a
    ld a, 0xa5
    ld (0xf800), a
    inc ix
    jr seed_bank
seeded:
    ld bc, 0x7ffd
    ld a, 0x10
    out (c), a
    ld a, 0x3f
    ld i, a
    ld hl, 0x1234
    ld (frame_clock_frames), hl
    ld ix, 0x1357
    ld iy, 0x5c3a
    call 0x6800
    ld (0x2000), hl
    ld a, h
    or l
    jr z, capture
    halt                                ; a real periodic IRQ, not a patched NOP
capture:
    ld a, i
    ld (0x2004), a
    push af
    pop bc
    ld a, c
    and 4
    ld (0x2005), a
    di
    ld hl, 0
    add hl, sp
    ld (0x2002), hl
    push ix
    pop hl
    ld (0x2006), hl
    push iy
    pop hl
    ld (0x200c), hl
    ld a, (_spectrum_classic_128k)
    ld (0x200e), a
    ld a, (ovl_piece_cache_ready)
    ld (0x200f), a
    ld a, (0x200e)
    or a
    jr z, no_cache
    ld ix, bank_ports
    ld de, 0x2040
dump_im2:
    ld a, (ix+0)
    or a
    jr z, dumped_im2
    ld bc, 0x7ffd
    out (c), a
    ld hl, 0xfdfd
    ld bc, 16
    ldir
    ld hl, 0xff00
    ld c, 13
    ldir
    ld a, (0xf800)
    ld (de), a
    inc de
    inc de
    inc de
    inc ix
    jr dump_im2
dumped_im2:
    ld ix, dump_table
    ld de, 0x2100
dump_overlay:
    ld a, (ix+0)
    or a
    jr z, no_cache
    ld bc, 0x7ffd
    out (c), a
    ld l, (ix+1)
    ld h, (ix+2)
    ld c, (ix+3)
    ld b, (ix+4)
    ldir
    ld bc, 5
    add ix, bc
    jr dump_overlay
no_cache:
    ld a, (0x200f)
    or a
    jr z, no_piece_cache
    ld ix, bank_ports + 1
    ld de, 0x5000
dump_piece_tail:
    ld bc, 0x7ffd
    ld a, (ix+0)
    out (c), a
    ld hl, 0xf800
    cp 0x17
    ld bc, 384
    jr nz, dump_tail_size_ready
    ld bc, {cold_size}
dump_tail_size_ready:
    ldir
    inc ix
    cp 0x17
    jr nz, dump_piece_tail
no_piece_cache:
    ld bc, 0x7ffd
    ld a, 0x10
    out (c), a
    ld hl, (frame_clock_frames)
    ld (0x2012), hl
    ld hl, (_last_frame_count)
    ld (0x2014), hl
    ld a, 'S'
    call emit_char
    call emit_observations
    ld a, (0x200e)
    or a
    jr z, reported
    ld hl, 0x2040
    ld de, 160
    call emit_block
    ld hl, 0x2100
    ld de, {payload_size}
    call emit_block
    ld a, (0x200f)
    or a
    jr z, reported
    ld hl, 0x5000
    ld de, {cache_size}
    call emit_block
reported:
    ld a, 10
    call emit_char
    ld a, 'T'
    call emit_char
    call emit_tap
    ld a, 10
    call emit_char
test_done:
    jp test_done
fatal_report:
    ld a, 'F'
    call emit_char
    call emit_observations
    ld hl, 0x4000
    ld de, 4
    call emit_block
    ld a, 10
    jp emit_char
emit_tap:
    ld hl, tap_calls
    ld de, 3 + 64
    call emit_block
    ld hl, asset_filename
    ld de, 14
    jr emit_block
emit_observations:
    ld hl, 0x2000
    ld de, 32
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
bank_ports:
    DEFB 0x11, 0x13, 0x14, 0x16, 0x17, 0
"""


def assemble(source: Path, output: Path, include: Path | None = None) -> str:
    command = [required_tool("z80asm"), "-b", "-m", f"-O={output.parent}",
               f"-o={output.name}"]
    if include is not None:
        command.append(f"-I={include}")
    result = subprocess.run(command + [str(source)], cwd=ROOT,
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return output.with_suffix(".map").read_text()


def instructions(text: str, start: str, end: str) -> list[str]:
    body = text.split(start, 1)[1].split(end, 1)[0]
    return [code for line in body.splitlines()
            if (code := line.split(";", 1)[0].strip().lower())]


def check_count(count: int) -> int:
    sizes = SIZES[:count]
    payloads = PAYLOADS[:count]
    boot_source = (ROOT / "asm/spectrum/classic_boot.asm").read_text()
    clock = (ROOT / "asm/spectrum/frame_clock.asm").read_text()
    isr = instructions(clock, "frame_clock_isr:", "ENDIF")
    assert instructions(boot_source, "classic_boot_bank_isr:",
                        "classic_boot_bank_isr_end:") == isr
    loader = (ROOT / "asm/esxdos/overlay_loader.asm").read_text()
    reader = loader.split("ovl_read_chunked:", 1)[1].split(
        "IFNDEF NETCHESSZX_SPECTRANEXT\novl_load_fail_close:", 1)[0]
    offsets = [128]
    for size in sizes:
        offsets.append(offsets[-1] + size)
    entries = list(zip(offsets, sizes))
    header = build_header(entries, b"classic-boot-regression")

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "ui_layout.inc").write_text(UI_LAYOUT)
        write_table(work / "overlay_atlas_table.asm", entries,
                    b"classic-boot-regression")
        (work / "file.ovl").write_bytes(header + b"".join(payloads))
        piece_dat = bytes((n * 13 + n // 384) & 255 for n in range(3 * 384 + MENU_COLD_SLOT))
        (work / "piece.dat").write_bytes(piece_dat)
        dump_table = "\n".join(
            f"    DEFB {PORTS[n // 7]}\n"
            f"    DEFW {0xc000 + n % 7 * 2048}, {size}"
            for n, size in enumerate(sizes))
        constants = (*BOOT_SYMBOLS, *BOOT_TABLES, "title_msg", "version_banner_msg",
                     "banner_info_top_msg", "badge_pattern", "expand_2x",
                     "frame_clock_vector_pointer", "frame_clock_vector_page")
        source = work / "harness.asm"
        source.write_text(
            "PUBLIC " + ", ".join(constants) + "\n"
            + HARNESS.format(payload_size=sum(sizes), cold_size=MENU_COLD_SLOT,
                             cache_size=len(piece_dat), dat_base=DAT_BASE,
                             ovl_segment=OVL_BASE >> 16,
                             ovl_offset=OVL_BASE & 0xFFFF)
            + "\nclassic_boot_frame_clock_isr:\n    "
            + "\n    ".join(isr) + "\novl_read_chunked:" + reader
            + "\ndump_table:\n" + dump_table + "\n    DEFB 0\n"
            + "\ndat_fp:\n    DEFB ovl_atlas_fingerprint_0, ovl_atlas_fingerprint_1, ovl_atlas_fingerprint_2, ovl_atlas_fingerprint_3\n"
            + '\nfile_image:\n    BINARY "file.ovl"\n'
            + '\npiece_dat:\n    BINARY "piece.dat"\n'
            + "ASSERT $ < 0xc000\n"
            # The capsule must read the tables only with the home bank mapped.
            + "DEFS 0x7000 - ($ - harness_base)\n"
            + 'INCLUDE "overlay_atlas_table.asm"\n')
        harness = work / "harness.bin"
        symbols = assemble(source, harness, work)
        # ticks has no divMMC: the 3D loader's alias probe sees bank 15 as
        # bank 3 and leaves (tests/tools/test_classic_boot_3d.py covers it).
        (work / "classic_boot_defs.asm").write_text("\n".join(
            f"DEFC {name} = {symbol_address(symbols, name)}"
            for name in constants) + "\nDEFC c3d_resident_key = 0\n")
        capsule = work / "boot.bin"
        # Observe the terminal fatal path without replacing HALT, IRQs or paging.
        # This harness has no divMMC banks. test_classic_boot_3d and
        # test_classic_div_cache model these calls.
        hot_calls = "    call classic_boot_load_3d\n    call classic_boot_div_preload\n"
        assert boot_source.count(hot_calls) == 1
        (work / "boot.asm").write_text(
            boot_source.replace(hot_calls, "")
                       .replace("assets_fatal_halt:\n",
                                "    call fatal_report\nassets_fatal_halt:\n"))
        with (work / "classic_boot_defs.asm").open("a") as defs:
            defs.write(f"DEFC fatal_report = {symbol_address(symbols, 'fatal_report')}\n")
        boot_map = assemble(work / "boot.asm", capsule, work)
        section = work / "boot_code_boot.bin"
        boot = section.read_bytes() if section.exists() else capsule.read_bytes()
        assert 0 < len(boot) <= 2048
        for name, address in (("_spectrum_assets_load", 0x6800),
                              ("_spectrum_frame_clock_init", 0x6833),
                              ("_spectrum_app_tick_init", 0x6842),
                              ("_spectrum_assets_fatal", 0x6849)):
            assert symbol_address(boot_map, name) == address, name
        bank_isr = symbol_address(boot_map, "classic_boot_bank_isr") - 0x6800
        bank_isr_end = symbol_address(boot_map, "classic_boot_bank_isr_end") - 0x6800
        image = bytearray(boot + bytes(0x800 - len(boot)) + harness.read_bytes())
        cases = [
            ("48k", "standard", 0, 0, 0, None, 0),
            ("locked-128k", "zx128", 0, 1, 0, None, 0),
            ("128k", "zx128", 0, 0, 0, None, 2),
            ("plus3-signature", "zx128", 0, 0, 0x3a7f, None, 1),
            ("unknown-rom", "zx128", 0, 0, 0x397f, None, 2),
            ("dat-read-error", "standard", 1, 0, 0, None, 0),
            ("dat-fingerprint-mismatch", "standard", 14, 0, 0, None, 0),
            ("dat-seek-error", "standard", 15, 0, 0, None, 0),
            ("seek-fallback", "zx128", 5, 0, 0, None, 0),
            ("short-preload-fallback", "zx128", 6, 0, 0, None, 0),
            ("read-preload-fallback", "zx128", 7, 0, 0, None, 0),
        ]
        cases += [(f"piece-fault-{mode}", "zx128", mode, 0, 0, None, 2)
                  for mode in (8, 9, 10, 11, 12, 13)]
        for model in ("standard", "zx128"):
            for mode in (2, 3, 4, 16):
                cases.append((f"header-{mode}-{model}", model, mode,
                              0, 0, None, None))
            for byte in range(4):
                cases.append((f"fingerprint-{byte}-{model}", model, 0,
                              0, 0, byte, None))
        cases += [(name, "standard", 0, 0, 0, None, 0)
                  for name in (*TAP_CASES, "tap-query-error")]
        for name, model, mode, locked, signature, bad_byte, flag in cases:
            trial = bytearray(image)
            drive, path, folder, opened = TAP_CASES.get(
                name, (0, b"", b"", b"SHATRANJ.TAP"))
            tap_error = {"tap-query-error": 1, "tap-drive-error": 2, "tap-chdir-error": 3}.get(name, 0)
            for label, data in (("case_tap_error", bytes([tap_error])),
                                ("case_tap_drive", bytes([drive])),
                                ("case_tap_path", path),
                                ("case_mode", bytes([mode])),
                                ("case_seek", bytes([SEEK_FAULTS.get(mode, 0)])),
                                ("case_lock", bytes([locked])),
                                ("case_signature", signature.to_bytes(2, "little"))):
                address = symbol_address(symbols, label) - 0x6800
                trial[address:address + len(data)] = data
            if bad_byte is not None:
                trial[symbol_address(symbols, "file_image") - 0x6800
                      + 124 + bad_byte] ^= 1
            binary = work / "image.bin"
            binary.write_bytes(trial)
            end = symbol_address(boot_map, "assets_fatal_halt") if flag is None \
                else symbol_address(symbols, "test_done")
            result = subprocess.run(
                [required_tool("z88dk-ticks"), "-mz80", "-b", model,
                 "-int", "70908", "-l", "0x6800", "-pc",
                 f'{symbol_address(symbols, "test_start"):x}', "-end", f"{end:x}",
                 "-counter", "6000000", "-iochar", "255", "image.bin"],
                cwd=work, text=True, capture_output=True)
            assert result.returncode == 0, (name, result.stdout, result.stderr)
            # The banked ticks RAM dump is not a mapped 64K image. Emit an
            # ASCII snapshot through its existing test-console port instead.
            record = re.search(r"^([SF])([0-9A-F]+)$", result.stdout, re.M)
            assert record, (name, result.stdout, result.stderr)
            assert record[1] == ("F" if flag is None else "S"), (name, record[1])
            snapshot = bytes.fromhex(record[2])
            observed = snapshot[:32]
            if flag is None:
                assert snapshot[32:] == b"\x7c\x82\x80\x7c", (name, "OVL?")
                assert observed[8] == 2, (name, observed)
                assert observed[9] == (1 if mode == 2 else 2), (name, observed)
                assert observed[10] == (0 if mode in (2, 16) else 1), (name, observed)
                assert observed[11] == (1 if mode == 2 else 2), (name, "preloaded invalid bundle")
                continue
            tap = bytes.fromhex(re.search(r"^T([0-9A-F]+)$", result.stdout, re.M)[1])
            assert tap[:3] == (bytes((7, drive, drive)) if drive else bytes(3)), (name, tap)
            assert tap[3:67].split(b"\0")[0] == folder, (name, tap)
            assert tap[67:80].split(b"\0")[0] == opened, (name, tap)
            assert tap[80] == bool(drive and not tap_error and name != "tap-too-long"), (name, tap)
            word = lambda offset: int.from_bytes(observed[offset:offset + 2], "little")
            assert word(0) == (0 if mode in (1, 14, 15) else 1), (name, observed)
            assert word(2) == 0xfd00 and word(6) == 0x1357, (name, observed)
            assert word(12) == 0x5c3a and observed[14] == flag, (name, observed)
            if mode in (1, 14, 15):
                assert observed[8] == observed[9] == observed[11] == 1, (name, observed)
                assert observed[4] == 0x3f and observed[5] == 0, (name, observed)
                continue
            assert observed[4] == 0xfe and observed[5] == 4, (name, observed)
            assert word(18) > word(20) >= 0x1234, (name, "IM2 clock", observed)
            piece_attempt = bool(flag)
            piece_ready = piece_attempt and mode not in (8, 9, 10, 11, 12, 13)
            assert observed[15] == piece_ready, (name, count, observed)
            assert observed[8] == 2 + piece_attempt, (name, count, observed)
            assert observed[9] == 2 + (piece_attempt and mode != 8), (name, observed)
            preload = model == "zx128" and not locked
            assert observed[11] == 2 + preload + (piece_attempt and mode != 8), (name, observed)
            piece_reads = (0 if not piece_attempt or mode in (8, 9) else
                           1 if mode in (10, 11) else 4)
            assert observed[22] == piece_reads, (name, observed)
            if flag:
                assert observed[10] == count + 1, (name, observed)
                assert snapshot[192:192 + sum(sizes)] == b"".join(payloads), name
                assert snapshot[192 + sum(sizes):] == (piece_dat if piece_ready else b""), name
                for bank in range(5):
                    block = snapshot[32 + 32 * bank:64 + 32 * bank]
                    assert block[:3] == b"\xc3\x01\xff", (name, bank, block)
                    assert block[6:16] == b"\xfd" * 10, (name, bank, block)
                    assert block[16] == 0xfd, (name, bank, block)
                    assert block[17:29] == boot[bank_isr:bank_isr_end], (name, bank)
                    # A short read writes the first byte even though the cache
                    # stays disabled. A failed last read leaves all three sets.
                    written = 4 if piece_ready or mode == 13 else (
                        3 if mode == 12 else 1 if mode == 11 else 0)
                    tail = piece_dat[(bank - 1) * 384] if 1 <= bank <= written else 0xa5
                    assert block[29] == tail, (name, bank, "slot overrun")
            elif mode == 0:
                assert observed[10] == 1, (name, observed)
            else:
                assert observed[10] == (1 if mode == 5 else 3), (name, observed)
    return len(cases)


def check_theme_one_badge() -> None:
    # Theme 1 on the ZX uses four bars on rows 4..13. Seed the whole ULA
    # display so clearing outside the badge fails, including its left edge.
    expected = bytearray([0xa5] * 6912)
    bars = (0, 0, 0, 0, 15, 15, 30, 30, 60, 60, 120, 120, 240, 240, 0, 0)
    for y, pixels in enumerate(bars):
        offset = (y & 7) * 256 + (y // 8) * 32 + 28
        expected[offset:offset + 4] = bytes([pixels]) * 4
    for offset in (6144 + 28, 6144 + 60):
        expected[offset:offset + 4] = bytes((0x42, 0x46, 0x44, 0x41))
    assets = (ROOT / "assets/spectrum/ui_runtime_assets.asm").read_text()
    pattern = assets.split("badge_pattern:", 1)[1].split("conn_pattern:", 1)[0]
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        source = work / "badge.asm"
        source.write_text('ORG 0x8000\n' + UI_LAYOUT +
                          'start: call draw_badge\ndone: halt\n'
                          'INCLUDE "asm/ula/badge.inc"\nbadge_pattern:' + pattern)
        binary = work / "badge.bin"
        symbols = assemble(source, binary)
        ram = bytearray(65536)
        ram[0x4000:0x5b00] = bytes([0xa5]) * 6912
        code = binary.read_bytes()
        ram[0x8000:0x8000 + len(code)] = code
        (work / "image.bin").write_bytes(ram)
        end = symbol_address(symbols, "done")
        subprocess.run([required_tool("z88dk-ticks"), "-mz80", "-l", "0",
                        "-pc", "8000", "-end", f"{end:x}", "-counter", "10000",
                        "-output", "result.ram", "image.bin"], cwd=work, check=True,
                       capture_output=True)
        assert (work / "result.ram").read_bytes()[0x4000:0x5b00] == expected


def main() -> None:
    check_theme_one_badge()
    cases = sum(check_count(count) for count in (27, 28, 29))
    print(f"[OK] Classic boot: {cases} cases; atlas 27/28/29, optional DAT faults, "
          "48K, paging lock, attached TAP path, both 128K "
          "copy modes, five real banks, IM2, IY/SP and OVL fingerprint/faults")


if __name__ == "__main__":
    main()
