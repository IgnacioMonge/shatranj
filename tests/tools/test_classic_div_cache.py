#!/usr/bin/env python3
"""C1: the Classic 48K divMMC overlay cache in banks 11-14.

z88dk-ticks has no divMMC, so every `out (0xe3), a` of the production code
calls a model of the port. The window 0x2000-0x3FFF shows the ROM or one RAM
bank (banks alias by RAM size); on a bank switch the model saves the regions
the cache uses (the four slot heads, the signature and the NMI bank shadow)
into the old view's store and loads the new view's. A dropped mapping (an NMI)
leaves the ROM shown, and unwritable divMMC RAM loses its writes on unmap.

Three layers: the slot assignment in tools/gen_overlay_atlas.py, the boot
capsule's preload (asm/spectrum/classic_boot.asm) and the resident copy
(ovl_div_load in asm/esxdos/overlay_loader.asm).
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from asm_harness import ROOT, required_tool, symbol_address
from test_classic_boot import UI_LAYOUT
import gen_overlay_atlas as atlas
from pack_single_tap import OVL_BASE
from package_classic_boot import BOOT_SYMBOLS

REGIONS = [(0x2000, 64), (0x2800, 64), (0x3000, 64), (0x3800, 64),
           (0x3DE0, 2), (0x3DF9, 1)]
STORE_SIZE = sum(length for _address, length in REGIONS)
ROM_VIEW = 16  # store index of the ROM view
CLASSIC_SIZES = {
    "RULES": 1919, "BOARD": 782, "GUI_LOG": 1426, "MQTT_CONNECT": 1472,
    "MQTT_TX": 1770, "DIRECT": 1599, "MENU_CONFIG": 1974, "MENU_LOGIC": 1848,
    "SETUP": 1939, "INPUT_EDIT": 1937, "SAVELOAD": 1963, "RESTORE": 1128,
    "ABOUT": 1935, "FILEUI": 1630, "CONTROL": 1913, "CONFIG": 1823,
    "TIME_CONFIG": 1925, "JOURNAL": 1951, "RECOVERY": 1486, "REVIEW_IO": 1861,
    "REVIEW": 1510, "STUDY": 1839, "REVIEW_PGN": 1397, "PGN_TEXT": 1646,
    "PGN_TAG": 1638, "PGN_SAN": 1144, "REVIEW_FILES": 1677,
}

# Shared model of port 0xE3. Preserves every register, like OUT.
MODEL = r"""
fake_divmmc:
    push af
    push bc
    push de
    push hl
    push ix
    ld b, 0xff
    bit 7, a
    jr z, fd_target
    ld c, a
    ld a, (case_drop)
    or a
    jr nz, fd_target                ; an NMI dropped the mapping: the ROM stays
    ld a, c
    and 0x3f
    ld c, a
    ld a, (case_mask)
    and c
    ld b, a
fd_target:
    ld a, (view)
    cp b
    jr z, fd_done
    push bc
    call view_store
    ex de, hl
    ld a, (case_unwritable)
    or a
    jr z, fd_save
    ld a, (view)
    inc a
    jr nz, fd_skip_save             ; a bank view: its writes are lost
fd_save:
    call regions_out
fd_skip_save:
    pop bc
    ld a, b
    ld (view), a
    call view_store
    call regions_in
fd_done:
    pop ix
    pop hl
    pop de
    pop bc
    pop af
    ret

; A = view (0xff = ROM, else bank): HL = its store. Destroys AF and DE.
view_store:
    cp 0xff
    jr nz, vs_bank
    ld a, 16
vs_bank:
    ld hl, stores
    ld de, {store_size}
    or a
    ret z
vs_loop:
    add hl, de
    dec a
    jr nz, vs_loop
    ret

; Window regions to the store at DE.
regions_out:
    ld ix, regions
ro_loop:
    ld l, (ix+0)
    ld h, (ix+1)
    ld a, h
    or l
    ret z
    ld c, (ix+2)
    ld b, 0
    ldir
    inc ix
    inc ix
    inc ix
    jr ro_loop

; The store at HL to the window regions.
regions_in:
    ld ix, regions
ri_loop:
    ld e, (ix+0)
    ld d, (ix+1)
    ld a, d
    or e
    ret z
    ld c, (ix+2)
    ld b, 0
    ldir
    inc ix
    inc ix
    inc ix
    jr ri_loop

regions:
{regions}
    DW 0
view: DEFB 0xff
case_mask: DEFB {mask}
case_drop: DEFB {drop}
case_unwritable: DEFB {unwritable}
mapped_rst8: DEFB 0
stores:
    BINARY "stores.bin"
"""


def model_text(mask: int, drop: int = 0, unwritable: int = 0) -> str:
    regions = "\n".join(f"    DW {address:#06x}\n    DB {length}"
                        for address, length in REGIONS)
    return MODEL.format(store_size=STORE_SIZE, regions=regions, mask=mask,
                        drop=drop, unwritable=unwritable)


def initial_stores() -> list[bytearray]:
    """Bank 0-15 and ROM stores: a pattern, then each cache bank's signature
    and NMI shadow as the capsule writes them, so resident cases start warm."""
    stores = [bytearray((view * 37 + n * 11 + 5) & 255 for n in range(STORE_SIZE))
              for view in range(17)]
    return stores


def region_offset(index: int) -> int:
    return sum(length for _address, length in REGIONS[:index])


def seed_signature(store: bytearray, bank: int, tag: int = ord("Z")) -> None:
    sig = region_offset(4)
    store[sig:sig + 2] = bytes((0x80 | bank, tag))
    store[region_offset(5)] = bank


def assemble(command: list[str], work: Path) -> None:
    result = subprocess.run(command, cwd=work, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


# -- the generator --------------------------------------------------------

def check_assignment() -> int:
    names = list(CLASSIC_SIZES)
    sizes = [CLASSIC_SIZES[name] for name in names]
    slots = atlas.div_slots(names, sizes)
    used = [slot for slot in slots if slot]
    assert len(used) == 16 and len(set(used)) == 16, slots
    for name, size, slot in zip(names, sizes, slots):
        if not slot:
            continue
        bank, window = slot & 7, slot & 0xF8
        assert bank < atlas.DIV_BANKS, (name, hex(slot))
        assert window in (0x20, 0x28, 0x30, 0x38), (name, hex(slot))
        if window == 0x38:
            assert size <= atlas.DIV_TAIL_LIMIT, (name, size)
            assert 0x3800 + size <= 0x3DE0, (name, size)
    assert atlas.DIV_TAIL_LIMIT == 0x3DE0 - 0x3800
    cached = {name for name, slot in zip(names, slots) if slot}
    assert cached == set(atlas.DIV_PRIORITY), sorted(cached ^ set(atlas.DIV_PRIORITY))
    # A grown overlay leaves the tail for a full slot, never past 0x3DE0.
    grown = list(sizes)
    grown[names.index("BOARD")] = atlas.DIV_TAIL_LIMIT + 1
    slot = atlas.div_slots(names, grown)[names.index("BOARD")]
    assert slot & 0xF8 != 0x38, hex(slot)
    # The build stops when a hot overlay finds no slot: STUDY once outgrew
    # its tail slot by 5 bytes and MENU_LOGIC silently went back to the SD.
    assert atlas.div_lost(names, sizes) == []
    crowded = [atlas.DIV_TAIL_LIMIT + 1 if size else 0 for size in sizes]
    assert atlas.div_lost(names, crowded) == atlas.DIV_PRIORITY[12:]
    # Missing or empty overlays are skipped; no names means SD only.
    assert atlas.div_slots(["SETUP"], [100]) == [0]
    assert atlas.div_slots(["DIRECT"], [0]) == [0]
    assert atlas.div_slots(None, [100, 200]) == [0, 0]
    with tempfile.TemporaryDirectory() as directory:
        table = Path(directory) / "overlay_atlas_table.asm"
        entries, offset = [], atlas.HEADER_LEN
        for size in sizes:
            entries.append((offset, size))
            offset += size
        atlas.write_table(table, entries, b"div", names)
        text = table.read_text()
        body = text.split("ovl_div_slots:\n", 1)[1].split("ENDIF", 1)[0].splitlines()
        assert [int(line.split()[1].split(";")[0], 16) for line in body] == slots
        assert "ovl_div_sig_addr EQU 0x3de0" in text
    return 6


# -- the resident copy ----------------------------------------------------

RES_SIZES = [40, 50, 60, 30]
RES_SLOTS = [0x20, 0x39, 0x00, 0x33]  # bank 11 slot 0, bank 12 tail, SD, bank 14 slot 2

RES_HARNESS = """
SECTION code_user
SECTION code_home
SECTION code_user
    ld sp, 0xFD00
    ld a, 0xC3
    ld (0x0008), a
    ld hl, div_rst8
    ld (0x0009), hl
    ld hl, stores + 16 * {store_size}
    call regions_in                 ; the ROM view
    ld hl, 0x6800
    ld de, 0x6801
    ld bc, 2048
    ld (hl), 0xA5
    ldir
    xor a
    ld (ovl_cache_ready), a
    ld (ovl_file_open), a
    ld (_spectrum_classic_128k), a
    ld a, 0x55
    ld (_spectrum_overlay_loaded_id), a
    ld a, {ready}
    ld (ovl_div_ready), a
    ld a, {ovl_id}
    ld (ovl_id), a
    ld iy, 0x5C3A
    call ovl_ensure_loaded
    ld a, 0
    rla
    ld (div_carry), a
    push iy
    pop hl
    ld (div_iy), hl
    jp 0
div_rst8:
    ld (rst_a), a
    ld a, (view)
    inc a
    jr z, dr_rom
    ld (mapped_rst8), a
dr_rom:
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    cp 0x9d
    jr z, dr_read
    ld hl, sd_other
    inc (hl)
    ld a, 0x42
    or a
    ret
dr_read:
    ld hl, sd_reads
    inc (hl)
    push bc
    push ix
    pop hl
dr_fill:
    ld a, b
    or c
    jr z, dr_filled
    ld (hl), 0x5D
    inc hl
    dec bc
    jr dr_fill
dr_filled:
    pop bc
    or a
    ret
_spectrum_uart_background_pump:
    ld hl, pump_calls
    inc (hl)
    ret
_spectrum_classic_128k: defb 0
div_carry: defb 0xFF
div_iy: defw 0
rst_a: defb 0
sd_reads: defb 0
sd_other: defb 0
pump_calls: defb 0
"""

RES_CASES = [
    # name, id, ready, drop, store tweak (bank, tag byte or port), hits the cache
    ("hit-full-slot", 0, 1, 0, None, True),
    ("hit-tail-slot", 1, 1, 0, None, True),
    ("hit-bank-14", 3, 1, 0, None, True),
    ("sd-only-id", 2, 1, 0, None, False),
    ("cache-not-ready", 0, 0, 0, None, False),
    ("mapping-dropped", 0, 1, 1, None, False),
    ("other-bank-port", 1, 1, 0, (12, "port", 0x8B), False),
    ("wrong-tag", 3, 1, 0, (14, "tag", ord("Y")), False),
    ("id-past-atlas", 4, 1, 0, None, None),
]


def check_resident(work: Path) -> int:
    source = (ROOT / "asm/esxdos/overlay_loader.asm").read_text()
    port = "out (ovl_div_port), a"
    assert source.count(port) == 2, "ovl_div_load's port writes moved"
    loader = "\n".join(line for line in source.splitlines()
                       if not line.startswith("EXTERN"))
    loader = loader.replace(port, "call fake_divmmc")
    offsets = [atlas.HEADER_LEN]
    for size in RES_SIZES:
        offsets.append(offsets[-1] + size)
    (work / "overlay_atlas_table.asm").write_text(
        f"ovl_atlas_count EQU {len(RES_SIZES)}\novl_atlas_table:\n"
        f"    DW {', '.join(map(str, offsets))}\n"
        "ovl_div_sig_addr EQU 0x3de0\novl_div_slots:\n"
        f"    DB {', '.join(map(str, RES_SLOTS))}\n")
    for name, ovl_id, ready, drop, tweak, hit in RES_CASES:
        stores = initial_stores()
        for bank in range(11, 15):
            seed_signature(stores[bank], bank)
        if tweak:
            bank, field, value = tweak
            sig = region_offset(4)
            stores[bank][sig + (0 if field == "port" else 1)] = value
        (work / "stores.bin").write_bytes(b"".join(stores))
        (work / "div.asm").write_text(
            RES_HARNESS.format(store_size=STORE_SIZE, ready=ready, ovl_id=ovl_id)
            + model_text(15, drop) + loader)
        assemble([required_tool("z88dk-z80asm"), "-DNETCHESSZX_CLASSIC_BOOT", "-b",
                  "-m", "-r0x8000", "-I.", f"-I={ROOT}", "-O=.", "-o=div.bin",
                  "div.asm"], work)
        assemble([required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc",
                  "8000", "-end", "0", "-counter", "3000000", "-output",
                  "div.ram", "div.bin"], work)
        ram = (work / "div.ram").read_bytes()
        symbols = (work / "div.map").read_text()

        def byte(label: str) -> int:
            return ram[symbol_address(symbols, label)]

        iy = int.from_bytes(ram[symbol_address(symbols, "div_iy"):][:2], "little")
        assert iy == 0x5C3A, (name, hex(iy))
        assert byte("view") == 0xFF, (name, "window left on a bank")
        assert byte("mapped_rst8") == 0, (name, "esxDOS ran with a bank shown")
        if hit is None:
            assert byte("div_carry") == 1, name
            assert byte("_spectrum_overlay_loaded_id") == 0xFF, name
            assert ram[0x6800:0x7001] == b"\xA5" * 2049, name
            continue
        size = RES_SIZES[ovl_id]
        assert byte("div_carry") == 0, name
        assert byte("_spectrum_overlay_loaded_id") == ovl_id, name
        assert byte("ovl_cache_ready") == 1, name
        assert byte("pump_calls") == 1, (name, byte("pump_calls"))
        assert ram[0x6800 + size] == 0xA5, (name, "copied past the size")
        if hit:
            slot = RES_SLOTS[ovl_id]
            bank = 11 + (slot & 7)
            start = region_offset(((slot & 0xF8) - 0x20) // 8)
            assert ram[0x6800:0x6800 + size] == stores[bank][start:start + size], name
            assert (byte("sd_reads"), byte("sd_other")) == (0, 0), name
        else:
            assert ram[0x6800:0x6800 + size] == b"\x5D" * size, name
            assert (byte("sd_reads"), byte("sd_other")) == (1, 2), (
                name, byte("sd_reads"), byte("sd_other"))
    return len(RES_CASES)


# -- the boot capsule's preload -------------------------------------------

BOOT_NAMES = [*atlas.DIV_PRIORITY[:9], "SETUP", *atlas.DIV_PRIORITY[9:]]
BOOT_SIZES = [20 + (n * 7) % 41 for n in range(len(BOOT_NAMES))]  # 20..60

BOOT_HARNESS = r"""
ORG 0x7000
DEFC noop_target = noop
{dummies}
noop:
    ret
ovl_esx_open_readonly:
    ld a, (case_mode)
    cp 1
    jr z, fail_carry
    ld hl, opens
    inc (hl)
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
ovl_div_ready: DEFB 0
case_mode: DEFB {mode}              ; 1 open, 2 2nd overlay seek, 3 2nd read error,
                                    ; 4 short 2nd read, 5 seek on open
opens: DEFB 0
closes: DEFB 0
reads: DEFB 0
seeks: DEFB 0
staging_visible: DEFB 0
file_pos: DEFW 0
iy_after: DEFW 0
view_after: DEFB 0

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
    jr z, fake_read
    scf
    ret
fake_seek:
    ld hl, seeks
    inc (hl)
    ld a, b                         ; every OVL offset is past 64K
    or a
    jr nz, fail_carry
    ld a, c
    cp {ovl_segment}
    jr nz, fail_carry
    ld a, (case_mode)
    cp 5
    jr z, fail_carry
    cp 2
    jr nz, seek_go
    ld a, (hl)
    cp 3
    jr z, fail_carry
seek_go:
    ld hl, -{ovl_offset}
    add hl, de
    jr nc, fail_carry
    ld (file_pos), hl
    or a
    ret
fake_read:
    ld hl, reads
    inc (hl)
    push bc
    ld hl, 0x5800
    ld b, 0
attr_scan:
    ld a, (hl)
    or a
    jr z, attr_next
    ld (staging_visible), a
attr_next:
    inc hl
    djnz attr_scan
    pop bc
    ld a, (case_mode)
    cp 3
    jr nz, read_go
    ld a, (reads)
    cp 2
    jr nz, read_go
    ld bc, 0
    scf
    ret
read_go:
    push bc
    ld hl, (file_pos)
    ld de, file_image
    add hl, de
    push ix
    pop de
    ldir
    pop bc
    ld hl, (file_pos)
    add hl, bc
    ld (file_pos), hl
    ld a, (case_mode)
    cp 4
    jr nz, read_done
    ld a, (reads)
    cp 2
    jr nz, read_done
    dec bc
read_done:
    or a
    ret

test_start:
    di
    ld sp, 0xfd00
    ld a, 0xc3
    ld (0x0008), a
    ld hl, rst8_handler
    ld (0x0009), hl
    ld hl, stores + 16 * {store_size}
    call regions_in                 ; the ROM view
    ld hl, 0x5800
    ld de, 0x5801
    ld bc, 767
    ld (hl), 0x38                   ; loader screen: black ink on white paper
    ldir
    ld a, {flag}
    ld (_spectrum_classic_128k), a
    ld iy, 0x5c3a
    call {preload}
    push iy
    pop hl
    ld (iy_after), hl
    ld a, (view)
    ld (view_after), a
    ld a, 0
    call fake_divmmc                ; a shown bank keeps its writes
    jp 0
file_image:
    BINARY "file.ovl"
"""

BOOT_CASES = [
    # name, divMMC banks, 128K flag, mode, unwritable, fills the cache
    ("128k-divmmc", 16, 0, 0, 0, True),
    ("512k-divmmc", 64, 0, 0, 0, True),
    ("128k-paging", 16, 1, 0, 0, None),
    ("open-error", 16, 0, 1, 0, False),
    ("seek-error", 16, 0, 2, 0, False),
    ("open-seek-error", 16, 0, 5, 0, False),
    ("read-error", 16, 0, 3, 0, False),
    ("short-read", 16, 0, 4, 0, False),
    ("unwritable-ram", 16, 0, 0, 1, False),
]
KEEP = ("ovl_esx_open_readonly", "ovl_handle", "ovl_close", "asset_filename",
        "ovl_div_ready")
# The capsule asserts where these live (as in test_classic_boot_3d.py).
PLACED = {
    "_spectrum_classic_128k": 0xFA00,
    "piece_sprite_set_size": 384,
    "_overlay_scratch_base": 0x6600,
    "ovl_bank_load_end": 0x7080,
    "frame_clock_vector_pointer": 0xFEFF,
    "frame_clock_vector_page": 0xFE,
    "_classic_high_zero_end": 0xFFB5,
}


def check_boot(work: Path) -> int:
    boot_source = (ROOT / "asm/spectrum/classic_boot.asm").read_text()
    ports = ("out (ovl_div_port), a", "out (C3D_DIVMMC_PORT), a")
    preload_text = boot_source.split("classic_boot_div_preload:", 1)[1].split(
        "; Paint the banner", 1)[0]
    assert preload_text.count(ports[0]) == 6, "the preload's port writes moved"
    for text in ports:
        boot_source = boot_source.replace(text, "call fake_divmmc")
    offsets = [atlas.HEADER_LEN]
    for size in BOOT_SIZES:
        offsets.append(offsets[-1] + size)
    entries = list(zip(offsets, BOOT_SIZES))
    payloads = [bytes((n * 29 + i * 3 + 1) & 255 for i in range(size))
                for n, size in enumerate(BOOT_SIZES)]
    (work / "file.ovl").write_bytes(
        atlas.build_header(entries, b"div") + b"".join(payloads))
    (work / "ui_layout.inc").write_text(UI_LAYOUT)
    atlas.write_table(work / "overlay_atlas_table.asm", entries, b"div", BOOT_NAMES)
    slots = atlas.div_slots(BOOT_NAMES, BOOT_SIZES)
    assert sum(1 for slot in slots if slot) == 16
    names = [*BOOT_SYMBOLS, "title_msg", "version_banner_msg", "banner_info_top_msg",
             "badge_pattern", "expand_2x", "frame_clock_vector_pointer",
             "frame_clock_vector_page", "c3d_resident_key", "fake_divmmc"]
    unused = [name for name in names
              if name not in KEEP and name not in PLACED and name != "fake_divmmc"]

    def build(preload: int, flag: int, mode: int, mask: int, unwritable: int) -> str:
        dummies = "\n".join(f"DEFC {name} = noop_target" for name in unused)
        dummies += "".join(f"\nDEFC {name} = {value:#06x}"
                           for name, value in PLACED.items())
        (work / "harness.asm").write_text(
            "PUBLIC " + ", ".join(names) + "\n"
            + BOOT_HARNESS.format(dummies=dummies, flag=flag, mode=mode,
                                  store_size=STORE_SIZE, preload=preload,
                                  ovl_segment=OVL_BASE >> 16,
                                  ovl_offset=OVL_BASE & 0xFFFF)
            + model_text(mask, 0, unwritable))
        assemble([required_tool("z80asm"), "-b", "-m", f"-O={work}", "-o=harness.bin",
                  f"-I={work}", str(work / "harness.asm")], ROOT)
        return (work / "harness.map").read_text()

    (work / "stores.bin").write_bytes(b"".join(initial_stores()))
    map_text = build(0, 0, 0, 15, 0)
    (work / "classic_boot_defs.asm").write_text("\n".join(
        f"DEFC {name} = {symbol_address(map_text, name)}" for name in names) + "\n")
    (work / "boot.asm").write_text(boot_source)
    assemble([required_tool("z80asm"), "-b", "-m", f"-O={work}", "-o=boot.bin",
              f"-I={work}", str(work / "boot.asm")], ROOT)
    boot_map = (work / "boot.map").read_text()
    section = work / "boot_code_boot.bin"
    boot = section.read_bytes() if section.exists() else (work / "boot.bin").read_bytes()
    assert len(boot) <= 2048, len(boot)
    preload = symbol_address(boot_map, "classic_boot_div_preload")
    for name, banks, flag, mode, unwritable, fills in BOOT_CASES:
        stores = initial_stores()
        (work / "stores.bin").write_bytes(b"".join(stores))
        harness_map = build(preload, flag, mode, banks - 1, unwritable)
        image = bytearray(boot + bytes(0x800 - len(boot))
                          + (work / "harness.bin").read_bytes())
        (work / "image.bin").write_bytes(image)
        assemble([required_tool("z88dk-ticks"), "-mz80", "-l", "0x6800", "-pc",
                  f'{symbol_address(harness_map, "test_start"):x}', "-end", "0",
                  "-counter", "20000000", "-output", "image.ram", "image.bin"], work)
        ram = (work / "image.ram").read_bytes()

        def byte(label: str) -> int:
            return ram[symbol_address(harness_map, label)]

        iy = int.from_bytes(ram[symbol_address(harness_map, "iy_after"):][:2], "little")
        assert iy == 0x5C3A, (name, hex(iy))
        assert byte("view_after") == 0xFF, (name, "window left on a bank")
        assert byte("mapped_rst8") == 0, (name, "esxDOS ran with a bank shown")
        assert byte("staging_visible") == 0, (name, "bitmap visible during F_READ")
        assert byte("opens") == byte("closes"), (name, "OVL left open")
        base = symbol_address(harness_map, "stores")
        after = [ram[base + view * STORE_SIZE:base + (view + 1) * STORE_SIZE]
                 for view in range(17)]
        attrs = ram[0x5800:0x5B00]
        if fills is None:
            assert byte("ovl_div_ready") == 0 and byte("opens") == 0, name
            assert attrs == b"\x38" * 768, (name, "touched the screen")
            assert after == [bytes(store) for store in stores], (name, "touched a bank")
            continue
        assert attrs == bytes(256) + b"\x38" * 512, (name, "attributes")
        assert byte("ovl_div_ready") == (1 if fills else 0), name
        for view in (*range(11), 15, ROM_VIEW):
            assert after[view] == bytes(stores[view]), (name, "bank", view)
        if unwritable:
            for bank in range(11, 15):
                assert after[bank] == bytes(stores[bank]), (name, "kept a write", bank)
            continue
        for bank in range(11, 15):
            store = after[bank]
            sig = region_offset(4)
            assert store[sig:sig + 2] == bytes((0x80 | bank, ord("Z"))), (name, bank)
            assert store[region_offset(5)] == bank, (name, bank, "NMI shadow")
        if not fills:
            continue
        assert (byte("reads"), byte("seeks")) == (16, 17), name
        for ovl_id, slot in enumerate(slots):
            if not slot:
                continue
            store = after[11 + (slot & 7)]
            start = region_offset(((slot & 0xF8) - 0x20) // 8)
            size = BOOT_SIZES[ovl_id]
            assert store[start:start + size] == payloads[ovl_id], (name, ovl_id)
            assert store[start + size:start + 64] == bytes(
                stores[11 + (slot & 7)][start + size:start + 64]), (name, ovl_id, "overrun")
    return len(BOOT_CASES)


def main() -> None:
    generator = check_assignment()
    with tempfile.TemporaryDirectory() as directory:
        resident = check_resident(Path(directory))
    with tempfile.TemporaryDirectory() as directory:
        boot = check_boot(Path(directory))
    print(f"[OK] Classic divMMC cache: {generator} slot-assignment checks, "
          f"{resident} resident copy cases, {boot} boot preload cases")


if __name__ == "__main__":
    main()
