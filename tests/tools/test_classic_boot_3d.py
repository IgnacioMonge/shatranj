#!/usr/bin/env python3
"""Exercise the Classic capsule's VIEW 3D kernel loader on a modelled divMMC.

z88dk-ticks has no divMMC, so the capsule's `out (0xe3), a` calls a model of
the port: CONMEM shows the selected RAM bank at 0x2000-0x3FFF, banks alias by
RAM size, and esxDOS (rst 8) refuses to run while a bank is shown.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from asm_harness import ROOT, required_tool, symbol_address
from test_classic_boot import UI_LAYOUT
from gen_overlay_atlas import write_table
from pack_single_tap import DAT_BASE
from package_classic_boot import BOOT_SYMBOLS, unpack_defs
from gen_ula_3d_kernel import classic_slot

KEY = 0x3F9E
IMAGE_SIZE = 8192
DAT_OFFSET = 5376
STORED = 3840


def image(key: int = KEY) -> bytes:
    data = bytearray((o & 255) + 3 * (o >> 8) & 255 for o in range(IMAGE_SIZE))
    data[0:2] = b"\x33\x44"
    data[5:7] = key.to_bytes(2, "little")
    return bytes(data)


# Views of 0x2000-0x3FFF: 0xff = no CONMEM (ROM and the harness observations),
# else the effective bank. Banks 3 and 7 keep only their probe byte: the
# loader touches nothing else there. Bank 15 keeps the whole page.
HARNESS = r"""
ORG 0x7000
DEFC noop_target = noop
{dummies}
DEFC c3d_resident_key = {key}
DEFC store_15 = 0x9000
DEFC store_rom = 0xb000

noop:
    ret
ovl_esx_open_readonly:
    ld a, (case_mode)
    cp 1
    jr z, fail_carry
    ld hl, opens                ; only a granted handle must be closed
    inc (hl)
    ld hl, 0x1000               ; the TAP starts with the program
    ld (file_pos), hl
    ld a, 9
    or a
    ret
fail_carry:
    scf
    ret
ovl_close:
    ld hl, closes
    inc (hl)
    or a
    ret
asset_filename: DEFM "SHATRANJ.TAP", 0
ovl_handle: DEFB 0
c3d_ready: DEFB 0
case_mode: DEFB 0               ; 1 open, 2 seek, 3 read error, 4 short read
case_mask: DEFB 15              ; divMMC banks - 1
          DEFW 0                ; reserved in the 16-byte test report
view: DEFB 0xff
opens: DEFB 0
closes: DEFB 0
reads: DEFB 0
mapped_rst8: DEFB 0
bad_bank: DEFB 0
file_pos: DEFW 0
store_3: DEFB 0x5a
store_7: DEFB 0xc3
staging_visible: DEFB 0

; A = port 0xe3 value. Preserves every register, like OUT.
fake_divmmc:
    push af
    push bc
    push de
    push hl
    ld b, 0xff
    bit 7, a
    jr z, fd_target
    and 0x3f
    ld c, a
    ld a, (case_mask)
    and c
    ld b, a
fd_target:
    ld a, (view)
    cp b
    jr z, fd_done
    ; Save the current view.
    ld hl, 0x2000
    cp 0xff
    ld de, store_rom
    jr z, fd_save_page
    cp 15
    ld de, store_15
    jr z, fd_save_page
    ld c, (hl)
    cp 3
    jr nz, fd_save_7
    ld a, c
    ld (store_3), a
    jr fd_load
fd_save_7:
    ld a, c
    ld (store_7), a
    jr fd_load
fd_save_page:
    push bc
    ld bc, 8192
    ldir
    pop bc
fd_load:
    ld a, b
    ld (view), a
    ld de, 0x2000
    cp 0xff
    ld hl, store_rom
    jr z, fd_load_page
    cp 15
    ld hl, store_15
    jr z, fd_load_page
    cp 3
    ld hl, store_3
    jr z, fd_load_byte
    cp 7
    ld hl, store_7
    jr z, fd_load_byte
    ld (bad_bank), a
    jr fd_done
fd_load_byte:
    ld a, (hl)
    ld (de), a
    jr fd_done
fd_load_page:
    ld bc, 8192
    ldir
fd_done:
    pop hl
    pop de
    pop bc
    pop af
    ret

rst8_handler:
    push af
    ld a, (view)
    inc a
    jr z, rst8_rom
    ld hl, mapped_rst8
    inc (hl)
rst8_rom:
    pop af
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    cp 0x9f
    jr z, fake_seek
    cp 0x9d
    jr nz, io_error
    ld hl, reads
    inc (hl)
    call check_staging_attrs
    ld a, (case_mode)
    cp 3
    jr z, io_error
    push bc
    push ix
    pop de
    ld hl, (file_pos)
    ld bc, 0xd000                   ; the trial's DAT slot
    add hl, bc
    pop bc
    push bc
    ldir
    ld bc, -0xd000
    add hl, bc
    ld (file_pos), hl
    pop bc
    ld a, (case_mode)
    cp 4
    jr nz, io_ok
    dec bc
io_ok:
    or a
    jr io_done
fake_seek:
    ld a, (case_mode)
    cp 2
    jr z, io_error
    ld a, b
    or c
    jr nz, io_error
    ld hl, -{dat_offset}
    add hl, de
    ld (file_pos), hl            ; image-relative
    or a
    jr io_done
io_error:
    scf
io_done:
    ld iy, 0xdead
    ret

check_staging_attrs:
    ; Inspect the attributes before the read can put bytes on screen.
    push bc
    ld hl, 0x5800
    ld bc, 512
check_attrs:
    ld a, (hl)
    or a
    jr nz, staging_is_visible
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, check_attrs
    jr attrs_checked
staging_is_visible:
    ld a, 1
    ld (staging_visible), a
attrs_checked:
    pop bc
    ret

test_start:
    di
    ld sp, 0xfd00
    ld a, 0xc3
    ld (8), a
    ld hl, rst8_handler
    ld (9), hl
    ld hl, 0x2000
    ld de, 0x2001
    ld bc, 8191
    ld (hl), 0x11                   ; the ROM view
    ldir
    ld hl, store_15
    ld de, store_15 + 1
    ld bc, 8191
    ld (hl), 0xee                   ; stale bank 15
    ldir
    ld hl, 0x5800
    ld de, 0x5801
    ld bc, 767
    ld (hl), 0x38                   ; loader screen: black ink on white paper
    ldir
    ld iy, 0x5c3a
    call {loader}
    push iy
    pop hl
    ld (iy_after), hl
    ld a, 'S'
    call emit_char
    ld hl, c3d_ready
    ld de, 16
    call emit_block
    ld hl, iy_after
    ld de, 2
    call emit_block
    ld hl, 0x2000
    ld de, 16
    call emit_block
    ld hl, 0x5800
    ld de, 768
    call emit_block
    ld hl, store_15
    ld de, 8192
    call emit_block
    ld a, 10
    call emit_char
test_done:
    jp test_done
iy_after: DEFW 0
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
ASSERT $ <= 0x9000
"""

# Names the capsule needs that the loader never reaches.
UNUSED = [name for name in BOOT_SYMBOLS
          if name not in ("ovl_esx_open_readonly", "ovl_handle", "ovl_close",
                          "asset_filename", "c3d_ready", "_spectrum_classic_128k",
                          "piece_sprite_set_size", "_overlay_scratch_base",
                          "ovl_bank_load_end", "_classic_high_zero_end")]
# The capsule asserts where these live; the loader does not use them.
PLACED = """
DEFC _spectrum_classic_128k = 0xfa00
DEFC piece_sprite_set_size = 384
DEFC _overlay_scratch_base = 0x6600
DEFC ovl_bank_load_end = 0x7080
"""


def assemble(source: Path, output: Path, include: Path) -> str:
    result = subprocess.run(
        [required_tool("z80asm"), "-b", "-m", f"-O={output.parent}",
         f"-o={output.name}", f"-I={include}", str(source)],
        cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return output.with_suffix(".map").read_text()


def build(work: Path, loader: int, key: int) -> tuple[str, Path]:
    dummies = "\n".join(f"DEFC {name} = noop_target" for name in UNUSED) + PLACED
    dummies += ("\nDEFC frame_clock_vector_pointer = 0xfeff\nDEFC frame_clock_vector_page = 0xfe"
                "\nDEFC _classic_high_zero_end = 0xffb5")
    dummies += "".join(f"\nDEFC {name} = noop_target" for name in (
        "title_msg", "version_banner_msg", "banner_info_top_msg", "badge_pattern",
        "expand_2x"))
    source = work / "harness3d.asm"
    source.write_text(
        "PUBLIC " + ", ".join([*BOOT_SYMBOLS, "title_msg", "version_banner_msg",
                               "banner_info_top_msg", "badge_pattern", "expand_2x",
                               "frame_clock_vector_pointer", "frame_clock_vector_page",
                               "c3d_resident_key", "fake_divmmc"]) + "\n"
        + HARNESS.format(dummies=dummies, key=key, loader=loader,
                         dat_offset=DAT_BASE + DAT_OFFSET))
    binary = work / "harness3d.bin"
    return assemble(source, binary, work), binary


def main() -> None:
    boot_source = (ROOT / "asm/spectrum/classic_boot.asm").read_text()
    port = "out (C3D_DIVMMC_PORT), a"
    loader_text = boot_source.split("classic_boot_load_3d:", 1)[1].split(
        "; Paint the banner", 1)[0]
    assert loader_text.count(port) == 3, "the loader's port writes moved"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "ui_layout.inc").write_text(UI_LAYOUT)
        write_table(work / "overlay_atlas_table.asm", [(128, 100)], b"3d")
        # First pass: harness addresses for the capsule's defs.
        map_text, _ = build(work, 0, KEY)
        names = [*BOOT_SYMBOLS, "title_msg", "version_banner_msg", "banner_info_top_msg",
                 "badge_pattern", "expand_2x", "frame_clock_vector_pointer",
                 "frame_clock_vector_page", "c3d_resident_key", "fake_divmmc"]
        (work / "classic_boot_defs.asm").write_text("\n".join(
            f"DEFC {name} = {symbol_address(map_text, name)}" for name in names) + "\n"
            + unpack_defs(b"x", b"x", 1))  # Include the animation hooks in the shared decoder.
        (work / "boot.asm").write_text(
            boot_source.replace(port, "call fake_divmmc"))
        boot_map = assemble(work / "boot.asm", work / "boot.bin", work)
        section = work / "boot_code_boot.bin"
        boot = section.read_bytes() if section.exists() else (work / "boot.bin").read_bytes()
        loader = symbol_address(boot_map, "classic_boot_load_3d")
        map_text, binary = build(work, loader, KEY)
        layout = {name: symbol_address(map_text, name) - 0x6800
                  for name in ("case_mode", "case_mask")}
        base = bytearray(boot + bytes(0x800 - len(boot)) + binary.read_bytes())
        slot = classic_slot(image())
        size = int.from_bytes(slot[:2], "little")
        assert 0 < size <= STORED - 4
        wrong_sum = bytearray(slot)
        wrong_sum[2] ^= 1
        # Two high bits at even spacing used to cancel in both running sums.
        repeated = bytearray(image())
        repeated[64] ^= 0x80
        repeated[66] ^= 0x80
        damaged = bytearray(classic_slot(bytes(repeated)))
        damaged[2:4] = slot[2:4]
        cases = [
            # name, divMMC banks, mode, slot in the file, loads
            ("128k", 16, 0, slot, True),
            ("512k", 64, 0, slot, True),
            ("open-error", 16, 1, slot, False),
            ("seek-error", 16, 2, slot, False),
            ("read-error", 16, 3, slot, False),
            ("short-read", 16, 4, slot, False),
            ("other-build", 16, 0, classic_slot(image(KEY ^ 0x0100)), False),
            ("bad-magic", 16, 0, classic_slot(b"XX" + image()[2:]), False),
            ("checksum", 16, 0, wrong_sum, False),
            ("repeated-bit", 16, 0, damaged, False),
            ("too-long", 16, 0, b"\xff\xff" + slot[2:], False),
            ("empty", 16, 0, bytes(STORED), False),
            ("bad-elias", 16, 0, slot[:4] + bytes(STORED - 4), False),
            ("truncated", 16, 0, (size - 1).to_bytes(2, "little") + slot[2:4] + b"\0" + slot[4:-1], False),
            ("trailing", 16, 0, (size + 1).to_bytes(2, "little") + slot[2:4] + slot[5:] + b"x", False),
        ]
        for name, banks, mode, payload, loads in cases:
            assert len(payload) == STORED
            trial = base.ljust(0xd000 - 0x6800, b"\0") + payload
            trial[layout["case_mode"]] = mode
            trial[layout["case_mask"]] = banks - 1
            (work / "image.bin").write_bytes(trial)
            result = subprocess.run(
                [required_tool("z88dk-ticks"), "-mz80", "-b", "standard",
                 "-l", "0x6800", "-pc", f'{symbol_address(map_text, "test_start"):x}',
                 "-end", f'{symbol_address(map_text, "test_done"):x}',
                 "-counter", "20000000", "-iochar", "255", "image.bin"],
                cwd=work, text=True, capture_output=True)
            assert result.returncode == 0, (name, result.stdout, result.stderr)
            record = re.search(r"^S([0-9A-F]+)$", result.stdout, re.M)
            assert record, (name, result.stdout[-400:])
            snap = bytes.fromhex(record[1])
            (ready, _mode, _mask, _key_lo, _key_hi, _view, opens, closes, _reads,
             mapped_rst8, bad_bank) = snap[:11]
            store_3, store_7 = snap[13], snap[14]
            staging_visible = snap[15]
            iy = int.from_bytes(snap[16:18], "little")
            rom_view = snap[18:34]
            attrs = snap[34:34 + 768]
            bank15 = snap[34 + 768:34 + 768 + IMAGE_SIZE]
            assert staging_visible == 0, (name, "bitmap visible during F_READ")
            assert attrs == (bytes(512) if _reads else b"\x38" * 512) + b"\x38" * 256, (
                name, "changed attributes outside the staging area or without reading")
            assert len(bank15) == IMAGE_SIZE, (name, len(snap))
            assert iy == 0x5c3a, (name, "IY", hex(iy))
            assert (store_3, store_7) == (0x5A, 0xC3), (name, "wrote banks 3/7",
                                                         store_3, store_7)
            assert ready == (1 if loads else 0), (name, snap[:16].hex())
            assert _view == 0xFF and mapped_rst8 == 0 and bad_bank == 0, (name, "esxDOS ran on the kernel bank")
            assert rom_view == b"\x11" * 16, (name, "ROM view not restored", rom_view.hex())
            assert opens == closes, (name, "DAT left open", opens, closes)
            assert opens == (0 if mode == 1 else 1), (name, opens)
            if loads:
                assert _reads == 1 and int.from_bytes(snap[11:13], "little") == STORED
                assert bank15 == image(KEY), (name, "bank 15 differs")
        print(f"[OK] Classic boot VIEW 3D loader: {len(cases)} divMMC cases")


if __name__ == "__main__":
    main()
