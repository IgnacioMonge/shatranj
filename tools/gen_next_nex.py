#!/usr/bin/env python3
"""Build a ZX Spectrum Next .nex from Shatranj resident code plus OVL/DAT bundle."""

from __future__ import annotations

import argparse
import struct
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from build_cx5 import NEXT, next_think
from gen_overlay_defs import parse_map
from next_bundle_codec import BANK_SIZE, PAGE_SIZE, pack_pages, unpack_pages

NEX_HEADER_SIZE = 512
MAIN_BASE = 0x4000
MAIN_SIZE = 0xC000
MAIN_BANKS = ((5, 0x4000), (2, 0x8000), (0, 0xC000))
LOADER_COMPRESSED_BANK_BASE = 12
LOADER_MAX_BUNDLE_BANKS = 4
LOADER_RAW_BANK_BASE = 16
LOADER_RAW_BANK_COUNT = 20
OVERLAY_PAGE_COUNT = 26
# board3d_contract.inc owns the matching hardware page numbers.
BOARD3D_RESOURCE_BANK = 35
UPDATE_BANKS = (39, 40)
BOARD3D_FRAMEBUFFER_BANKS = {*range(9, 12), *range(41, 44)}
# asm/spectrum/computer_next.inc owns the matching page numbers.
COMPUTER_BANK = 44
COMPUTER_KPK_BANK = 46
COMPUTER_NN32_BANK = 48
COMPUTER_NN32_BANKS = 8  # Legacy 1-net raw blob (8 contiguous banks: 48..55)
NEX_BANK_ORDER = (5, 2, 0, 1, 3, 4, *range(6, 112))
TT_BANKS = frozenset(range(NEXT["TT_PAGE"] // 2, (NEXT["TT_PAGE"] + NEXT["TT_PAGES"]) // 2))
HEADER_BUNDLE_OFFSET = 34304  # After the About palette, before the About bitmap.
HEADER_MAP_OFFSET = 0x0600
HEADER_PALETTE_OFFSET = 0x07E0
HEADER_SIZE = 0x0800
# Compressed boot bundle pages (reclaimed after mirror installation).
# CX+1.0's 512 KiB transposition table uses pages 128..191 on the required 2 MB Next.
NEXT_EXTRA_PAGES = tuple(range(
    LOADER_COMPRESSED_BANK_BASE * 2,
    (LOADER_COMPRESSED_BANK_BASE + LOADER_MAX_BUNDLE_BANKS) * 2,
))
assert NEXT["TT_PAGE"] == 128 and NEXT["TT_PAGES"] == 64
assert NEXT["TT_PAGE"] >= (COMPUTER_NN32_BANK + COMPUTER_NN32_BANKS) * 2
NEXTZXOS_PAGE_END = 24
OVERLAY_EXEC_SIZE = 0x1000
BOOT_ORG = 0x6800  # After the tilemap header in the original slot-3 page.
RESIDENT_MIRROR_BASE = 0x7000
RESIDENT_MIRROR_END = RESIDENT_MIRROR_BASE + OVERLAY_EXEC_SIZE
EXTENSION_TABLE_SIZE = 180
# next_ext_call patches only the low byte of a jump into this table.
assert EXTENSION_TABLE_SIZE <= 256
BOOT_SYMBOLS = (
    "_spectrum_assets_load",
    "_spectrum_assets_fatal",
    "next_expand_bundle",
    "next_install_overlay_mirrors",
    "next_map_slot1",
    "next_map_slot2",
)
RESIDENT_LOADER_SYMBOLS = (
    "next_map_slot0",
    "next_map_slot3",
    "nextreg_read",
    "nextreg_write",
)


def symbol(symbols: dict[str, int], *names: str) -> int:
    for name in names:
        if name in symbols:
            return symbols[name]
    raise SystemExit("missing map symbol: " + " or ".join(names))


def resident_length(symbols: dict[str, int], origin: int) -> int:
    return symbol(symbols, "__DATA_END_tail") - origin


def ranges_overlap(a0: int, a1: int, b0: int, b1: int) -> bool:
    return a0 < b1 and b0 < a1


@dataclass(frozen=True)
class BundleRegion:
    label: str
    offset: int
    data: bytes

    @property
    def end(self) -> int:
        return self.offset + len(self.data)

    def overlaps(self, other: "BundleRegion") -> bool:
        return ranges_overlap(self.offset, self.end, other.offset, other.end)


def append_bundle_region(
    regions: list[BundleRegion], region: BundleRegion, overlap_message: str
) -> None:
    if any(region.overlaps(used) for used in regions):
        raise SystemExit(overlap_message)
    regions.append(region)


def render_bundle(regions: list[BundleRegion], size: int) -> bytes:
    bundle = bytearray(size)
    for region in regions:
        bundle[region.offset : region.end] = region.data
    return bytes(bundle)


def render_overlay_pages(atlas: bytes, resident_mirror: bytes) -> bytes:
    expected = OVERLAY_PAGE_COUNT * PAGE_SIZE
    if len(atlas) != expected:
        raise SystemExit(
            f"Next requires {OVERLAY_PAGE_COUNT} 8K overlay pages, got {len(atlas)} bytes"
        )
    if len(resident_mirror) != OVERLAY_EXEC_SIZE:
        raise SystemExit(
            f"Next resident mirror must be {OVERLAY_EXEC_SIZE} bytes"
        )

    pages = bytearray(expected)
    for index in range(OVERLAY_PAGE_COUNT):
        start = index * PAGE_SIZE
        split = start + OVERLAY_EXEC_SIZE
        end = start + PAGE_SIZE
        if any(atlas[split:end]):
            raise SystemExit(f"Next overlay page {index} uses its resident mirror half")
        pages[start:split] = atlas[start:split]
        pages[split:end] = resident_mirror
    return bytes(pages)


def validate_resident_mirror(symbols: dict[str, int]) -> None:
    for section in ("data_compiler", "data_user", "bss_compiler", "bss_user"):
        start = symbol(symbols, f"__{section}_head")
        end = symbol(symbols, f"__{section}_tail")
        if start != end and ranges_overlap(
            start, end, RESIDENT_MIRROR_BASE, RESIDENT_MIRROR_END
        ):
            raise SystemExit(f"writable section {section} overlaps resident mirror")


def validate_boot(symbols: dict[str, int], boot: bytes) -> None:
    start = symbol(symbols, "__next_boot_head")
    end = symbol(symbols, "__next_boot_tail")
    if (
        start != BOOT_ORG
        or not start < end <= RESIDENT_MIRROR_BASE
        or len(boot) != end - start
    ):
        raise SystemExit(
            "Next boot image must match the linked section in 0x6800..0x6fff"
        )
    for name in BOOT_SYMBOLS:
        if not start <= symbol(symbols, name) < end:
            raise SystemExit(f"Next boot symbol {name} outside the boot section")
    for name in RESIDENT_LOADER_SYMBOLS:
        if (
            not RESIDENT_MIRROR_END
            <= symbol(symbols, name)
            < symbol(symbols, "__DATA_END_tail")
        ):
            raise SystemExit(f"Next loader symbol {name} outside fixed resident code")


def validate_graphics_bank(
    blob: bytes, offset: int, origin: int, used: list[tuple[int, int]]
) -> int:
    if len(blob) < EXTENSION_TABLE_SIZE:
        raise SystemExit("extension bank is missing its jump table")
    end = offset + len(blob)
    if offset % PAGE_SIZE != origin % PAGE_SIZE:
        raise SystemExit("graphics bank origin does not match its bundle page offset")
    if offset // PAGE_SIZE != (end - 1) // PAGE_SIZE:
        raise SystemExit("graphics bank crosses its 8K MMU page")
    for start, used_end in used:
        if ranges_overlap(offset, end, start, used_end):
            raise SystemExit("graphics bank overlaps another bundle area")
    for entry in range(EXTENSION_TABLE_SIZE // 3):
        table = entry * 3
        if blob[table] != 0xC3:
            raise SystemExit("extension bank entry table contains a non-jump")
        target = int.from_bytes(blob[table + 1 : table + 3], "little")
        if not origin + EXTENSION_TABLE_SIZE <= target < origin + len(blob):
            raise SystemExit("graphics bank jump target is outside the linked blob")
    return end


def validate_extra_pages(
    regions: list[BundleRegion], compressed_banks: range, raw_bank_base: int, raw_banks: int
) -> None:
    raw_first = raw_bank_base * 2
    for page in NEXT_EXTRA_PAGES:
        if page < NEXTZXOS_PAGE_END:
            raise SystemExit(f"Next extra page {page} belongs to NextZXOS or Layer 2")
        if compressed_banks.start * 2 <= page < compressed_banks.stop * 2:
            continue
        if not raw_first <= page < raw_first + raw_banks * 2:
            raise SystemExit(f"Next extra page {page} is outside the NEX bundle")
        start = (page - raw_first) * PAGE_SIZE
        if any(ranges_overlap(start, start + PAGE_SIZE, region.offset, region.end)
               for region in regions):
            raise SystemExit(f"Next extra page {page} holds bundle data")


def parse_nn32_banks(blob: bytes) -> dict[int, bytes]:
    """Decode --computer-nn32 into {bank_no: 16384 B}.

    Accepts either an NP32 ordered page-table container (CX+2.0 3xH128: 62 pages
    across banks 48..63 and 96..110, skipping TT banks 64..95) or the legacy
    contiguous 8-bank raw blob (131,072 B, banks 48..55).
    """
    if blob.startswith(b"NP32"):
        if len(blob) < 6:
            raise SystemExit("NN32 NP32 container is truncated")
        _, count = struct.unpack_from("<4sH", blob, 0)
        expected = 6 + count * (1 + PAGE_SIZE)
        if count == 0 or len(blob) != expected:
            raise SystemExit(
                f"NN32 NP32 container length mismatch: got {len(blob)} B for {count} pages (expected {expected} B)"
            )
        pages: dict[int, bytes] = {}
        pos = 6
        for _ in range(count):
            page = blob[pos]
            pos += 1
            if not 0 <= page < 224:
                raise SystemExit(f"NN32 NP32 page {page} out of NEX V1.1 2 MB range (0..223)")
            if page in pages:
                raise SystemExit(f"NN32 NP32 duplicate page {page}")
            bank = page // 2
            if bank in TT_BANKS:
                raise SystemExit(f"NN32 NP32 page {page} (bank {bank}) collides with TT banks")
            pages[page] = blob[pos : pos + PAGE_SIZE]
            pos += PAGE_SIZE
        bank_map: dict[int, bytes] = {}
        for bank in sorted({p // 2 for p in pages}):
            lo = pages.get(bank * 2, bytes(PAGE_SIZE))
            hi = pages.get(bank * 2 + 1, bytes(PAGE_SIZE))
            bank_map[bank] = lo + hi
        return bank_map
    if len(blob) == COMPUTER_NN32_BANKS * BANK_SIZE:
        return {
            COMPUTER_NN32_BANK + i: blob[i * BANK_SIZE : (i + 1) * BANK_SIZE]
            for i in range(COMPUTER_NN32_BANKS)
        }
    raise SystemExit(
        f"NN32 runtime must be an NP32 container or {COMPUTER_NN32_BANKS * BANK_SIZE} B raw blob, "
        f"got {len(blob)} bytes"
    )


def build_header(load_banks: list[int], pc: int, sp: int) -> bytearray:
    header = bytearray(NEX_HEADER_SIZE)
    header[0:4] = b"Next"
    header[4:8] = b"V1.1"
    header[8] = 1 if any(bank >= 48 for bank in load_banks) else 0
    header[9] = len(load_banks)
    header[11] = 0
    header[12:14] = sp.to_bytes(2, "little")
    header[14:16] = pc.to_bytes(2, "little")
    for bank in load_banks:
        if not 0 <= bank < 112:
            raise SystemExit(f"bank out of NEX range: {bank}")
        header[18 + bank] = 1
    return header


def header_data(logo_path: Path, badge_path: Path) -> bytes:
    from PIL import Image

    grays = {(c, c, c, 255) for c in (146, 182, 219, 255)}
    clear = (0, 0, 0, 0)
    with Image.open(logo_path) as logo:
        if (
            logo.size != (128, 16)
            or logo.mode != "RGBA"
            or {rgba for _, rgba in logo.getcolors(5) or []} != {clear, *grays}
            or logo.getbbox()[1::2] != (1, 15)
        ):
            raise SystemExit(
                "Next logo must be 128x16 with four RGB333 grays on transparent rows 1–14"
            )
        image = Image.new("RGB", (512, 16))
        image.paste(logo, (0, 0), logo)
    with Image.open(badge_path) as original:
        if original.size != (44, 16):
            raise SystemExit("Next badge must be 44x16")
        badge = original.convert("RGB")
    black = (0, 0, 0)
    badge_colors = {rgb for _, rgb in badge.getcolors(9) or []} - {black}
    levels = tuple(round(value * 255 / 7) for value in range(8))
    if len(badge_colors) != 8 or any(
        c not in levels for rgb in badge_colors for c in rgb
    ):
        raise SystemExit("Next badge must have black and eight RGB333 colors")
    image.paste(badge, (468, 0))
    colors = [black, *sorted(badge_colors), *sorted(rgb[:3] for rgb in grays)]
    palette = bytearray()
    for rgb in colors:
        r, g, b = (levels.index(c) for c in rgb)
        palette.extend(((r << 5) | (g << 2) | (b >> 1), b & 1))
    indices = {color: index for index, color in enumerate(colors)}
    pixels = image.load()
    data = bytearray(HEADER_SIZE)
    data[HEADER_PALETTE_OFFSET : HEADER_PALETTE_OFFSET + len(palette)] = palette
    tile = 1  # Index zero is the transparent tile spanning the ULA text and gaps.
    for top in (0, 8):
        for col in (*range(16), *range(58, 64)):
            data[HEADER_MAP_OFFSET + (4 + top // 8) * 80 + 8 + col] = tile
            left = col * 8
            offset = tile * 32
            for y in range(top, top + 8):
                for x in range(left, left + 8, 2):
                    data[offset] = (indices[pixels[x, y]] << 4) | indices[
                        pixels[x + 1, y]
                    ]
                    offset += 1
            tile += 1
    return bytes(data)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--code-bin", type=Path, required=True)
    parser.add_argument("--boot-bin", type=Path, required=True)
    parser.add_argument("--ovl", type=Path, required=True)
    parser.add_argument(
        "--overlay-offset", type=lambda value: int(value, 0), default=98304
    )
    parser.add_argument("--dat", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--org", type=lambda value: int(value, 0), default=RESIDENT_MIRROR_BASE
    )
    parser.add_argument("--bundle-bank-base", type=int, default=LOADER_COMPRESSED_BANK_BASE)
    parser.add_argument("--raw-bank-base", type=int, default=LOADER_RAW_BANK_BASE)
    parser.add_argument("--max-bundle-banks", type=int, default=LOADER_MAX_BUNDLE_BANKS)
    parser.add_argument("--zx0", default="z88dk-zx0")
    parser.add_argument("--dat-offset", type=lambda value: int(value, 0), default=8192)
    parser.add_argument("--sprite-patterns", type=Path)
    parser.add_argument(
        "--sprite-offset", type=lambda value: int(value, 0), default=16384
    )
    parser.add_argument("--sprite-pal", type=Path)
    parser.add_argument("--badge", type=Path)
    parser.add_argument("--logo", type=Path)
    parser.add_argument(
        "--sprite-pal-offset", type=lambda value: int(value, 0), default=32768
    )
    parser.add_argument("--about-nxi", type=Path)
    parser.add_argument(
        "--about-pal-offset", type=lambda value: int(value, 0), default=33792
    )
    parser.add_argument(
        "--about-pixels-offset", type=lambda value: int(value, 0), default=49152
    )
    parser.add_argument("--computer-image", type=Path)
    parser.add_argument("--computer-think", type=Path)
    parser.add_argument("--computer-kpk", type=Path)
    parser.add_argument("--computer-nn32", type=Path)
    parser.add_argument("--graphics-bank", type=Path)
    parser.add_argument("--board3d-assets", type=Path)
    parser.add_argument("--board3d-kernel", type=Path)
    parser.add_argument("--update-fetch-bin", type=Path)
    parser.add_argument("--update-check-bin", type=Path)
    parser.add_argument("--update-verify-bin", type=Path)
    parser.add_argument(
        "--graphics-bank-offset", type=lambda value: int(value, 0), default=0
    )
    parser.add_argument(
        "--graphics-bank-org", type=lambda value: int(value, 0), default=0x2000
    )
    args = parser.parse_args(argv)

    if args.bundle_bank_base != LOADER_COMPRESSED_BANK_BASE:
        raise SystemExit(
            f"loader requires compressed bundle bank {LOADER_COMPRESSED_BANK_BASE}"
        )
    if args.raw_bank_base != LOADER_RAW_BANK_BASE:
        raise SystemExit(f"loader requires raw bundle bank {LOADER_RAW_BANK_BASE}")
    if args.max_bundle_banks != LOADER_MAX_BUNDLE_BANKS:
        raise SystemExit(
            f"loader requires a {LOADER_MAX_BUNDLE_BANKS}-bank compressed window"
        )

    if args.about_nxi and args.about_pixels_offset % BANK_SIZE != 0:
        raise SystemExit(
            "about pixels offset must be 16K-bank aligned (Layer 2 shows them in place)"
        )

    if args.dat_offset % 8192 != 0:
        raise SystemExit("DAT offset must be 8K-page aligned")
    if args.overlay_offset % PAGE_SIZE != 0:
        raise SystemExit("overlay offset must be 8K-page aligned")

    symbols = parse_map(args.map)
    pc = symbol(symbols, "__crt_org_code")
    sp = symbol(symbols, "__register_sp", "TAR__register_sp")
    gap = sp - symbol(symbols, "__BSS_END_tail", "__BSS_tail")
    if gap < 3072:
        raise SystemExit(f"SP_GAP {gap} bytes is below Next hard floor 3072 bytes")
    if args.org != RESIDENT_MIRROR_BASE or pc != args.org:
        raise SystemExit("Next resident image must start at 0x7000")
    validate_resident_mirror(symbols)
    boot = args.boot_bin.read_bytes()
    validate_boot(symbols, boot)
    resident_len = resident_length(symbols, args.org)
    if resident_len <= 0:
        raise SystemExit(f"invalid resident length: {resident_len}")

    code = args.code_bin.read_bytes()
    if resident_len > len(code):
        raise SystemExit(f"resident length {resident_len} exceeds code bin {len(code)}")
    if args.org + resident_len > 0x10000:
        raise SystemExit("resident image must fit in 0x7000..0xffff")

    main_mem = bytearray(MAIN_SIZE)
    boot_offset = BOOT_ORG - MAIN_BASE
    main_mem[boot_offset : boot_offset + len(boot)] = boot
    main_offset = args.org - MAIN_BASE
    main_mem[main_offset : main_offset + resident_len] = code[:resident_len]
    mirror_offset = RESIDENT_MIRROR_BASE - MAIN_BASE
    resident_mirror = bytes(
        main_mem[mirror_offset : mirror_offset + OVERLAY_EXEC_SIZE]
    )

    main_present: list[int] = []
    resident_start = args.org
    resident_end = args.org + resident_len
    for bank, addr in MAIN_BANKS:
        if ranges_overlap(resident_start, resident_end, addr, addr + BANK_SIZE):
            main_present.append(bank)

    ovl_atlas = args.ovl.read_bytes()
    # Validate the complete runtime shape. The NEX stores the mirror once in
    # bank 5; boot copies it into each expanded overlay page.
    render_overlay_pages(ovl_atlas, resident_mirror)
    ovl = ovl_atlas
    dat = args.dat.read_bytes()
    sprite_patterns = args.sprite_patterns.read_bytes() if args.sprite_patterns else b""
    graphics_bank = args.graphics_bank.read_bytes() if args.graphics_bank else b""
    regions = [
        BundleRegion("OVL", args.overlay_offset, ovl),
        BundleRegion("DAT", args.dat_offset, dat),
    ]
    if sprite_patterns:
        sprite_region = BundleRegion(
            "sprite patterns", args.sprite_offset, sprite_patterns
        )
        if sprite_region.overlaps(regions[0]):
            raise SystemExit("sprite patterns overlap OVL bundle area")
        if sprite_region.overlaps(regions[1]):
            raise SystemExit("sprite patterns overlap DAT bundle area")
        regions.append(sprite_region)
    sprite_pal = args.sprite_pal.read_bytes() if args.sprite_pal else b""
    if sprite_pal:
        append_bundle_region(
            regions,
            BundleRegion("sprite palette", args.sprite_pal_offset, sprite_pal),
            "sprite palette overlaps another bundle area",
        )
    if bool(args.logo) != bool(args.badge):
        parser.error("--logo and --badge must be supplied together")
    if args.logo:
        append_bundle_region(
            regions,
            BundleRegion(
                "Next header", HEADER_BUNDLE_OFFSET, header_data(args.logo, args.badge)
            ),
            "Next header overlaps another bundle area",
        )
    if args.about_nxi:
        about = args.about_nxi.read_bytes()
        if len(about) != 512 + 49152:
            raise SystemExit(
                f"{args.about_nxi}: expected 49664-byte .nxi (512 palette + 48K pixels)"
            )
        about_pal, about_pixels = about[:512], about[512:]
        about_pal_region = BundleRegion(
            "about palette", args.about_pal_offset, about_pal
        )
        about_pixels_region = BundleRegion(
            "about pixels", args.about_pixels_offset, about_pixels
        )
        if any(
            about_pixels_region.overlaps(region)
            for region in regions + [about_pal_region]
        ):
            raise SystemExit("about pixels overlap another bundle area")
        append_bundle_region(
            regions,
            about_pal_region,
            "about palette overlaps another bundle area",
        )
        regions.append(about_pixels_region)
    if graphics_bank:
        validate_graphics_bank(
            graphics_bank,
            args.graphics_bank_offset,
            args.graphics_bank_org,
            [(region.offset, region.end) for region in regions],
        )
        regions.append(
            BundleRegion("graphics bank", args.graphics_bank_offset, graphics_bank)
        )
    board3d = {}
    if bool(args.board3d_assets) != bool(args.board3d_kernel):
        raise SystemExit("3D resources and kernel must be supplied together")
    if args.board3d_assets:
        assets = args.board3d_assets.read_bytes()
        kernel = args.board3d_kernel.read_bytes()
        if not 0 < len(assets) <= 4 * BANK_SIZE:
            raise SystemExit("3D resources exceed four 16K banks")
        if not 0 < len(kernel) <= 0x1900:
            raise SystemExit("3D kernel and 1K scratch overlap snapshots at 0x5d00")
        for name in ("next3d_regs", "next3d_call", "next3d_mmu"):
            if symbol(symbols, name) < 0xA000:
                raise SystemExit(f"{name} overlaps the reserved area below 0xa000")
        cache_addr = symbol(symbols, "next3d_cache")
        if not 0x2000 <= cache_addr <= 0x4000 - 128:
            raise SystemExit("next3d_cache must fit inside the permanent MMU1 page")
        # Expand the complete kernel page, including its initial zero state.
        if symbol(symbols, "next_bundle_page_count") != LOADER_RAW_BANK_COUNT * 2:
            raise SystemExit("linked loader has the wrong expanded page count")
        kernel_page = symbol(symbols, "B3_KERNEL_PAGE")
        kernel_offset = (kernel_page - args.raw_bank_base * 2) * PAGE_SIZE
        if kernel_offset < 0:
            raise SystemExit("3D kernel page precedes the expanded bundle")
        append_bundle_region(
            regions,
            BundleRegion("3D kernel", kernel_offset, kernel.ljust(PAGE_SIZE, b"\0")),
            "3D kernel page overlaps another bundle area",
        )
        # The first resource bank follows the overlays. The rest load directly.
        append_bundle_region(
            regions,
            BundleRegion("3D background", (BOARD3D_RESOURCE_BANK - args.raw_bank_base) * BANK_SIZE,
                         assets[:BANK_SIZE].ljust(BANK_SIZE, b"\0")),
            "3D background overlaps another bundle area",
        )
        for offset in range(BANK_SIZE, len(assets), BANK_SIZE):
            bank = BOARD3D_RESOURCE_BANK + offset // BANK_SIZE
            board3d[bank] = assets[offset : offset + BANK_SIZE].ljust(BANK_SIZE, b"\0")

    bundle_size = LOADER_RAW_BANK_COUNT * BANK_SIZE
    if any(region.end > bundle_size for region in regions):
        raise SystemExit(f"bundle exceeds the loader's {LOADER_RAW_BANK_COUNT} raw banks")
    bundle = render_bundle(regions, bundle_size)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="next_bundle_zx0_", dir=args.out.parent
    ) as temp_name:
        packed = pack_pages(
            bundle, args.zx0, Path(temp_name), args.raw_bank_base
        )
    restored, raw_bank_base = unpack_pages(packed)
    if restored != bundle or raw_bank_base != args.raw_bank_base:
        raise SystemExit("compressed bundle failed byte-for-byte host reconstruction")

    packed_size = ((len(packed) + BANK_SIZE - 1) // BANK_SIZE) * BANK_SIZE
    packed_banks = packed_size // BANK_SIZE
    if packed_banks > args.max_bundle_banks:
        raise SystemExit(
            f"compressed bundle needs {packed_banks} banks, "
            f"limit is {args.max_bundle_banks}"
        )
    raw_banks = bundle_size // BANK_SIZE
    compressed_end = args.bundle_bank_base + packed_banks
    raw_end = args.raw_bank_base + raw_banks
    if ranges_overlap(
        args.bundle_bank_base, compressed_end, args.raw_bank_base, raw_end
    ):
        raise SystemExit("compressed and expanded bundle banks overlap")
    validate_extra_pages(
        regions,
        range(args.bundle_bank_base, args.bundle_bank_base + args.max_bundle_banks),
        args.raw_bank_base,
        raw_banks,
    )
    for bank in main_present:
        if args.bundle_bank_base <= bank < compressed_end:
            raise SystemExit("compressed bundle overlaps main RAM bank")
        if args.raw_bank_base <= bank < raw_end:
            raise SystemExit("expanded bundle overlaps main RAM bank")

    packed_bundle = packed + bytes(packed_size - len(packed))
    bundle_banks = list(range(args.bundle_bank_base, compressed_end))
    upd_bins = (args.update_fetch_bin, args.update_check_bin, args.update_verify_bin)
    if any(upd_bins) and not all(upd_bins):
        raise SystemExit(
            "--update-fetch-bin, --update-check-bin, and --update-verify-bin must be supplied together"
        )
    update_bank_bytes = b""
    update_banks: list[int] = []
    if all(upd_bins):
        upd_fetch = args.update_fetch_bin.read_bytes()
        upd_check = args.update_check_bin.read_bytes()
        upd_verify = args.update_verify_bin.read_bytes()
        for label, blob in (("fetch", upd_fetch), ("check", upd_check), ("verify", upd_verify)):
            if len(blob) > OVERLAY_EXEC_SIZE:
                raise SystemExit(
                    f"Next update {label} binary exceeds {OVERLAY_EXEC_SIZE} B ({len(blob)} B)"
                )
        update_bank_bytes = (
            upd_fetch.ljust(OVERLAY_EXEC_SIZE, b"\0")
            + resident_mirror
            + upd_check.ljust(OVERLAY_EXEC_SIZE, b"\0")
            + resident_mirror
            + upd_verify.ljust(OVERLAY_EXEC_SIZE, b"\0")
            + resident_mirror
            + bytes(OVERLAY_EXEC_SIZE)
            + resident_mirror
        )
        update_banks = list(UPDATE_BANKS)
    computer = args.computer_image.read_bytes() if args.computer_image else b""
    if computer and len(computer) != 2 * BANK_SIZE:
        raise SystemExit("the CPU engine must fill two 16K banks")
    if args.computer_think:
        computer = next_think(computer, args.computer_think.read_bytes())
    computer_banks = [COMPUTER_BANK, COMPUTER_BANK + 1] if computer else []
    kpk = b""
    kpk_banks: list[int] = []
    if args.computer_kpk:
        raw_kpk = args.computer_kpk.read_bytes()
        if len(raw_kpk) != 3 * PAGE_SIZE:
            raise SystemExit(
                f"KPK bitbase must be {3 * PAGE_SIZE} bytes, got {len(raw_kpk)}"
            )
        kpk = raw_kpk.ljust(2 * BANK_SIZE, b"\0")
        kpk_banks = [COMPUTER_KPK_BANK, COMPUTER_KPK_BANK + 1]
    nn32_bank_map: dict[int, bytes] = {}
    nn32_banks: list[int] = []
    if args.computer_nn32:
        nn32_bank_map = parse_nn32_banks(args.computer_nn32.read_bytes())
        nn32_banks = sorted(nn32_bank_map)
    nn32_set = set(nn32_banks)
    if nn32_set & TT_BANKS:
        raise SystemExit(f"NN32 banks {sorted(nn32_set & TT_BANKS)} overlap TT banks")
    non_nn32_claimed = (
        set(main_present + bundle_banks + sorted(board3d) + update_banks + computer_banks + kpk_banks)
        | set(range(args.raw_bank_base, raw_end))
        | (BOARD3D_FRAMEBUFFER_BANKS if args.board3d_assets else set())
    )
    if nn32_set & non_nn32_claimed:
        raise SystemExit(
            f"NN32 banks {sorted(nn32_set & non_nn32_claimed)} overlap existing NEX banks"
        )
    if args.board3d_assets:
        reserved = BOARD3D_FRAMEBUFFER_BANKS
        claimed = set(main_present + bundle_banks + computer_banks + kpk_banks + nn32_banks) | set(
            range(args.raw_bank_base, raw_end)
        )
        if claimed & (board3d.keys() | reserved) or reserved & board3d.keys():
            raise SystemExit("3D pages overlap live loader or bundle banks")
    if update_banks:
        upd_claimed = set(
            main_present + bundle_banks + sorted(board3d) + computer_banks + kpk_banks + nn32_banks
        ) | BOARD3D_FRAMEBUFFER_BANKS | set(range(args.raw_bank_base, raw_end))
        if set(UPDATE_BANKS) & upd_claimed:
            raise SystemExit(f"updater banks {UPDATE_BANKS} overlap existing NEX banks")
    load_banks = (
        main_present
        + bundle_banks
        + sorted(board3d)
        + update_banks
        + computer_banks
        + kpk_banks
        + nn32_banks
    )
    expected_order = [bank for bank in NEX_BANK_ORDER if bank in set(load_banks)]
    if len(load_banks) != len(expected_order) or load_banks != expected_order:
        raise SystemExit(f"NEX bank order mismatch: {load_banks} != {expected_order}")
    header = build_header(load_banks, pc, sp)

    with args.out.open("wb") as handle:
        handle.write(header)
        for bank, addr in MAIN_BANKS:
            if bank in main_present:
                offset = addr - MAIN_BASE
                handle.write(main_mem[offset : offset + BANK_SIZE])
        for index, _bank in enumerate(bundle_banks):
            offset = index * BANK_SIZE
            handle.write(packed_bundle[offset : offset + BANK_SIZE])
        for bank in sorted(board3d):
            handle.write(board3d[bank])
        handle.write(update_bank_bytes)
        handle.write(computer)
        handle.write(kpk)
        for bank in nn32_banks:
            handle.write(nn32_bank_map[bank])

    banks = ",".join(str(bank) for bank in load_banks)
    sprite_msg = f"; sprites {len(sprite_patterns)}" if sprite_patterns else ""
    graphics_msg = f"; graphics {len(graphics_bank)}" if graphics_bank else ""
    print(
        f"[OK] {args.out}: NEX banks {banks}; resident {resident_len}; "
        f"OVL {len(ovl_atlas)} ({OVERLAY_PAGE_COUNT} boot-mirrored pages); "
        f"DAT {len(dat)}{sprite_msg}{graphics_msg}; "
        f"bundle {bundle_size}->{len(packed)} bytes ({packed_banks} banks)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
