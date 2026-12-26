#!/usr/bin/env python3
"""Pack Shatranj overlays as a variable-length atlas."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import tempfile
from pathlib import Path

MAGIC = b"NZOA"
VERSION = 1
PAGED_VERSION = 2
HEADER_LEN = 128  # Includes the offline review/import entries and fingerprint.
FINGERPRINT_LEN = 4
FINGERPRINT_OFFSET = HEADER_LEN - FINGERPRINT_LEN
# Spectranext logical pages: overlays share 4 KB cartridge SRAM pages at
# PAGE_BASE. The cap leaves pages for the firmware and other programs: FuseX
# grants 20 developer pages, and boot fails closed if RESERVEPAGE runs out.
PAGE_BASE = 0x2000
PAGE_SIZE = 4096
MAX_PAGES = 18
# Game data pages share that budget: overlay pages + EXTRA_PAGES <= MAX_PAGES.
# A consumer still reserves its own pages with RESERVEPAGE and rolls back.
EXTRA_PAGES = 0
# Tail pages: full 4 KB images after the overlay pages (the ULA 3D kernel).
# The preload reserves and fills them like overlay pages; the resident finds
# them at ovl_atlas_tail_page in its page table.
# GAME: CPU borrows the first pages for its engine and refills them from
# SHATRANJ.DAT when it ends (asm/spectrum/computer_spxn.inc). Only overlays
# that game never runs may live there. PGN_TEXT also owns SAVE overwrite.
COMPUTER_PAGES = 5
COMPUTER_IDLE = frozenset((
    "MQTT_CONNECT", "MQTT_TX", "DIRECT", "CONTROL", "TIME", "LINK", "REVIEW_IO",
    "REVIEW", "STUDY", "REVIEW_PGN", "PGN_TAG", "PGN_SAN",
))
PAGE_LEN_OFFSET = 9  # v2 header: page count at 8, then one length word per page.
PAGE_TABLE_MAX = 32  # _spxn_overlay_page_table 0x6800..0x681F
_OVERLAY_BLOCK_SIZE = os.environ.get("OVERLAY_BLOCK_SIZE", "2048").strip()
if _OVERLAY_BLOCK_SIZE not in {"2048", "4096", "8192"}:
    raise SystemExit("OVERLAY_BLOCK_SIZE must be 2048, 4096 or 8192")
BLOCK_SIZE = int(_OVERLAY_BLOCK_SIZE)
ORDER = [
    "RULES",
    "BOARD",
    "GUI_LOG",
    "MQTT_CONNECT",
    "MQTT_TX",
    "DIRECT",
    "MENU_CONFIG",
    "MENU_LOGIC",
    "SETUP",
    "INPUT_EDIT",
    "SAVELOAD",
    "RESTORE",
    "ABOUT",
    "FILEUI",
    "CONTROL",
    "CONFIG",
    "TIME_CONFIG",
]

SOURCE_SUFFIXES = {".asm", ".c", ".h", ".inc", ".json", ".py"}

# Classic 48K divMMC overlay cache (C1): banks 11-14 through the CONMEM window
# at 0x2000, three 2048-byte slots at 0x2000/0x2800/0x3000 and a tail slot at
# 0x3800 that ends below the bank signature at 0x3DE0 (esxDOS 0.8.9 reserves
# 0x3DF0-0x3DFF for its NMI). Bank 15 holds the ULA 3D kernel. Hot overlays
# first: the per-ply game set from the 2026-10-29 load traces, then REVIEW.
# GAME: CPU takes banks 12-14 (asm/spectrum/computer_bridge.asm), so the
# overlays it runs on every move lead and get bank 11.
DIV_BANKS = 4
DIV_FULL_SLOTS = 3
DIV_WINDOW_HI = 0x20
DIV_TAIL_HI = 0x38
DIV_SIG_ADDR = 0x3DE0
DIV_TAIL_LIMIT = DIV_SIG_ADDR - DIV_TAIL_HI * 256
DIV_PRIORITY = [
    "BOARD", "RULES", "GUI_LOG", "INPUT_EDIT", "DIRECT", "SAVELOAD",
    "RECOVERY", "MQTT_TX", "CONTROL", "REVIEW_PGN", "PGN_SAN", "REVIEW_IO",
    "STUDY", "PGN_TEXT", "REVIEW", "MENU_LOGIC",
]


def div_slots(names: list[str] | None, sizes: list[int]) -> list[int]:
    """Slot byte per overlay id: window high byte | bank index (0-3 for banks
    11-14), 0 when the id stays on the SD. A hot overlay takes a free tail
    slot when it fits there, else a free full slot."""
    slots = [0] * len(sizes)
    if names is None:
        return slots
    full = [
        (DIV_WINDOW_HI + 8 * slot) | bank
        for bank in range(DIV_BANKS)
        for slot in range(DIV_FULL_SLOTS)
    ]
    tail = [DIV_TAIL_HI | bank for bank in range(DIV_BANKS)]
    for name in DIV_PRIORITY:
        if name not in names:
            continue
        index = names.index(name)
        size = sizes[index]
        if not 0 < size <= 2048:
            continue
        if size <= DIV_TAIL_LIMIT and tail:
            slots[index] = tail.pop(0)
        elif full:
            slots[index] = full.pop(0)
    return slots


def div_lost(names: list[str], sizes: list[int]) -> list[str]:
    """Hot overlays left on the SD because no cache slot was free."""
    slots = div_slots(names, sizes)
    return [
        name for name in DIV_PRIORITY
        if name in names and 0 < sizes[names.index(name)] <= 2048
        and not slots[names.index(name)]
    ]


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def replace_if_changed(path: Path, data: bytes) -> bool:
    if path.exists() and path.read_bytes() == data:
        return False
    atomic_write(path, data)
    return True


def binding_digest(paths: list[Path], values: list[str], excluded: tuple[Path, ...] | list[Path] = ()) -> bytes:
    digest = hashlib.sha256()
    excluded = [path.resolve() for path in excluded]

    for index, root in enumerate(paths):
        if root.is_file():
            files = [(Path(root.name), root)]
        elif root.is_dir():
            files = [
                (candidate.relative_to(root), candidate)
                for candidate in root.rglob("*")
                if candidate.is_file()
                and candidate.suffix.lower() in SOURCE_SUFFIXES
                and not candidate.name.endswith(".c.asm")
            ]
        else:
            raise SystemExit(f"atlas binding path not found: {root}")
        for relative, candidate in sorted(files, key=lambda item: item[0].as_posix()):
            if any(candidate.resolve().is_relative_to(path) for path in excluded):
                continue
            data = candidate.read_bytes()
            digest.update(struct.pack("<H", index))
            digest.update(relative.as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(struct.pack("<I", len(data)))
            digest.update(data)

    for value in values:
        digest.update(b"V\0")
        digest.update(value.encode("utf-8"))
        digest.update(b"\0")
    return digest.digest()


def atlas_fingerprint(entries: list[tuple[int, int]], binding: bytes = b"") -> int:
    digest = hashlib.sha256()

    digest.update(MAGIC)
    digest.update(bytes((VERSION, len(entries))))
    digest.update(struct.pack("<H", HEADER_LEN))
    for offset, size in entries:
        digest.update(struct.pack("<HH", offset, size))
    digest.update(binding)
    return int.from_bytes(digest.digest()[:FINGERPRINT_LEN], "little")


def build_header(entries: list[tuple[int, int]], binding: bytes = b"") -> bytes:
    if FINGERPRINT_OFFSET < 8 + 4 * len(entries):
        raise SystemExit("atlas header too small")

    header = bytearray()
    header += MAGIC
    header += bytes((VERSION, len(entries)))
    header += struct.pack("<H", HEADER_LEN)
    for offset, size in entries:
        header += struct.pack("<HH", offset, size)
    header += bytes(HEADER_LEN - len(header))
    header[FINGERPRINT_OFFSET:HEADER_LEN] = atlas_fingerprint(
        entries, binding
    ).to_bytes(FINGERPRINT_LEN, "little")
    return bytes(header)


def write_table(
    path: Path, entries: list[tuple[int, int]], binding: bytes = b"",
    names: list[str] | None = None,
) -> bool:
    boundaries = [offset for offset, _size in entries]
    if entries:
        boundaries.append(entries[-1][0] + entries[-1][1])
    fingerprint = atlas_fingerprint(entries, binding).to_bytes(
        FINGERPRINT_LEN, "little"
    )
    lines = [
        "; Generated by tools/gen_overlay_atlas.py",
        f"ovl_atlas_count EQU {len(entries)}",
        *[
            f"ovl_atlas_fingerprint_{index} EQU {value}"
            for index, value in enumerate(fingerprint)
        ],
        f"ovl_div_sig_addr EQU {DIV_SIG_ADDR:#06x}",
        "; The Classic boot capsule reads the resident copy in the home bank.",
        "IFNDEF ovl_atlas_table",
        "ovl_atlas_table:",
    ]
    lines += [f"    DW {boundary}" for boundary in boundaries]
    slots = div_slots(names, [size for _offset, size in entries])
    lines += [
        "; Classic 48K divMMC cache slot per id: window high byte | bank - 11,",
        "; 0 = SD only (tools/gen_overlay_atlas.py div_slots).",
        "ovl_div_slots:",
        *[f"    DB {slot:#04x}" + (f" ; {names[i]}" if names and slot else "")
          for i, slot in enumerate(slots)],
        "ENDIF",
    ]
    text = "\n".join(lines) + "\n"
    return replace_if_changed(path, text.encode("ascii"))


def write_paged_table(
    path: Path, sizes: list[int], binding: bytes = b""
) -> bool:
    entries = list(enumerate(sizes))
    fingerprint = atlas_fingerprint(entries, binding).to_bytes(
        FINGERPRINT_LEN, "little"
    )
    lines = [
        "; Generated by tools/gen_overlay_atlas.py (Next paged layout)",
        f"ovl_atlas_count EQU {len(sizes)}",
        *[
            f"ovl_atlas_fingerprint_{index} EQU {value}"
            for index, value in enumerate(fingerprint)
        ],
        "ovl_atlas_table:",
        *[f"    DW {size}" for size in sizes],
    ]
    return replace_if_changed(path, ("\n".join(lines) + "\n").encode("ascii"))


def pack_pages(
    sizes: list[int], page_size: int = PAGE_SIZE, idle: frozenset[int] = frozenset()
) -> list[tuple[int, int]]:
    """First-fit decreasing (ties by overlay id): (page, offset) per overlay.
    The first COMPUTER_PAGES pages take only idle overlays, when there are any."""
    first = COMPUTER_PAGES if idle else 0
    fill = [0] * first
    placement = [(0, 0)] * len(sizes)
    order = sorted(range(len(sizes)), key=lambda i: (-sizes[i], i))

    def place(index: int, pages: range) -> bool:
        size = sizes[index]
        if size > page_size:
            raise SystemExit(f"overlay {index} too large for a page: {size} bytes")
        page = next((p for p in pages if fill[p] + size <= page_size), None)
        if page is None:
            return False
        placement[index] = (page, fill[page])
        fill[page] += size
        return True

    left = [i for i in order if i in idle and not place(i, range(first))]
    if not all(fill):
        raise SystemExit(f"GAME: CPU needs {first} pages of overlays it never runs")
    for index in [i for i in order if i not in idle] + left:
        if not place(index, range(first, len(fill))):
            fill.append(0)
            place(index, range(len(fill) - 1, len(fill)))
    return placement


def place_overlays(names: list[str], sizes: list[int]) -> list[tuple[int, int]]:
    return pack_pages(sizes, idle=frozenset(
        i for i, name in enumerate(names) if name in COMPUTER_IDLE))


def page_lengths(placement: list[tuple[int, int]], sizes: list[int]) -> list[int]:
    lengths = [0] * (max((page for page, _offset in placement), default=-1) + 1)
    for (page, offset), size in zip(placement, sizes):
        lengths[page] = max(lengths[page], offset + size)
    return lengths


def paged_overlay_path(build_dir: Path, zx_name: str, name: str) -> Path:
    """Overlay relinked at its page offset; SHATRANJ_<NAME>.OVL stays at PAGE_BASE."""
    return build_dir / "ovl" / name / f"{zx_name}_{name}_PAGED.OVL"


def paged_fingerprint(
    placement: list[tuple[int, int]], lengths: list[int], binding: bytes = b""
) -> int:
    digest = hashlib.sha256()
    digest.update(MAGIC)
    digest.update(bytes((PAGED_VERSION, len(placement), len(lengths))))
    digest.update(struct.pack("<H", HEADER_LEN))
    for page, offset in placement:
        digest.update(struct.pack("<BH", page, offset))
    for length in lengths:
        digest.update(struct.pack("<H", length))
    digest.update(binding)
    return int.from_bytes(digest.digest()[:FINGERPRINT_LEN], "little")


def check_paged_layout(
    placement: list[tuple[int, int]], lengths: list[int], extra_pages: int = EXTRA_PAGES
) -> None:
    if extra_pages < 0 or len(lengths) + extra_pages > MAX_PAGES:
        raise SystemExit(f"overlays need {len(lengths)} cartridge pages plus "
                         f"{extra_pages} extra (max {MAX_PAGES})")
    if MAX_PAGES > PAGE_TABLE_MAX or PAGE_LEN_OFFSET + 2 * MAX_PAGES > FINGERPRINT_OFFSET:
        raise SystemExit("page cap exceeds the page table or atlas header")


def with_tail(lengths: list[int], tail_pages: int) -> list[int]:
    if tail_pages < 0:
        raise SystemExit("tail pages must not be negative")
    return lengths + [PAGE_SIZE] * tail_pages


def build_paged_header(
    placement: list[tuple[int, int]],
    lengths: list[int],
    binding: bytes = b"",
    *,
    omit_borrowed: bool = False,
) -> bytes:
    check_paged_layout(placement, lengths)
    header = bytearray(MAGIC)
    header += bytes((PAGED_VERSION, len(placement)))
    header += struct.pack("<H", HEADER_LEN)
    header += bytes((len(lengths),))
    stored_lengths = (
        [0] * COMPUTER_PAGES + lengths[COMPUTER_PAGES:] if omit_borrowed else lengths
    )
    header += b"".join(struct.pack("<H", length) for length in stored_lengths)
    header += bytes(HEADER_LEN - len(header))
    header[FINGERPRINT_OFFSET:HEADER_LEN] = paged_fingerprint(
        placement, lengths, binding
    ).to_bytes(FINGERPRINT_LEN, "little")
    return bytes(header)


def select_relac_page(lengths: list[int], tail_pages: int, relac_reserve: int) -> int | None:
    if relac_reserve <= 0:
        return None
    if relac_reserve > PAGE_SIZE:
        raise SystemExit(f"[ERR] relac reserve {relac_reserve} exceeds page size {PAGE_SIZE}")
    ovl_pages = len(lengths) - tail_pages
    for page in reversed(range(COMPUTER_PAGES, ovl_pages)):
        if PAGE_SIZE - lengths[page] >= relac_reserve:
            return page
    raise SystemExit(
        f"[ERR] no non-borrowed overlay page has {relac_reserve} free tail bytes for CX5 relac"
    )


def write_spxn_table(
    path: Path,
    placement: list[tuple[int, int]],
    lengths: list[int],
    binding: bytes = b"",
    extra_pages: int = EXTRA_PAGES,
    tail_pages: int = 0,
    relac_page: int | None = None,
) -> bool:
    """lengths include the tail pages."""
    check_paged_layout(placement, lengths, extra_pages)
    fingerprint = paged_fingerprint(placement, lengths, binding).to_bytes(
        FINGERPRINT_LEN, "little"
    )
    lines = [
        "; Generated by tools/gen_overlay_atlas.py (Spectranext logical pages)",
        f"ovl_atlas_count EQU {len(placement)}",
        f"ovl_atlas_page_count EQU {len(lengths)}",
        f"ovl_atlas_page_budget EQU {MAX_PAGES}",
        f"ovl_atlas_extra_pages EQU {extra_pages}",
        "ovl_atlas_page_headroom EQU ovl_atlas_page_budget - ovl_atlas_page_count"
        " - ovl_atlas_extra_pages",
        "ASSERT ovl_atlas_page_headroom >= 0",
        f"ovl_atlas_page_len_offset EQU {PAGE_LEN_OFFSET}",
        f"ovl_atlas_tail_page EQU {len(lengths) - tail_pages}",
        f"ovl_atlas_tail_pages EQU {tail_pages}",
        *([f"ovl_atlas_relac_page EQU {relac_page}"] if relac_page is not None else []),
        *[
            f"ovl_atlas_fingerprint_{index} EQU {value}"
            for index, value in enumerate(fingerprint)
        ],
        "; Overlay base in Page B; byte 0 there is its entry count.",
        "ovl_atlas_table:",
        *[f"    DW {PAGE_BASE + offset:#06x}" for _page, offset in placement],
        "; Logical page of each overlay: an index into _spxn_overlay_page_table.",
        "ovl_atlas_page_of:",
        *[f"    DB {page}" for page, _offset in placement],
    ]
    return replace_if_changed(path, ("\n".join(lines) + "\n").encode("ascii"))


def _assemble_paged_image(
    build_dir: Path,
    zx_name: str,
    names: list[str],
    flat: list[bytes],
    binding: bytes,
    tail: bytes = b"",
    *,
    omit_borrowed: bool = False,
) -> tuple[bytes, list[bytearray], list[tuple[int, int]], list[int]]:
    """Build the Spectranext header and page buffers; validate relinked overlays."""
    if len(tail) % PAGE_SIZE:
        raise SystemExit(f"tail image is {len(tail)} bytes, not whole {PAGE_SIZE}-byte pages")
    sizes = [len(data) for data in flat]
    placement = place_overlays(names, sizes)
    lengths = page_lengths(placement, sizes)
    pages = [bytearray(length) for length in lengths]
    for start in range(0, len(tail), PAGE_SIZE):
        lengths.append(PAGE_SIZE)
        pages.append(bytearray(tail[start:start + PAGE_SIZE]))
    for name, data, (page, offset) in zip(names, flat, placement):
        if not data:
            raise SystemExit(f"{name} overlay is empty")
        path = paged_overlay_path(build_dir, zx_name, name)
        paged = path.read_bytes()
        if len(paged) != len(data) or paged[0] != data[0]:
            raise SystemExit(f"{path} does not match its pass-1 overlay")
        origin = PAGE_BASE + offset
        for entry in range(data[0]):
            at = 1 + 2 * entry
            flat_target = int.from_bytes(data[at:at + 2], "little")
            target = int.from_bytes(paged[at:at + 2], "little")
            if target != flat_target + offset or not origin <= target < origin + len(data):
                raise SystemExit(f"{name} entry {entry} at {target:#06x} is outside its overlay")
        pages[page][offset:offset + len(paged)] = paged
    header = build_paged_header(
        placement, lengths, binding, omit_borrowed=omit_borrowed
    )
    return header, pages, placement, lengths


def paged_image(
    build_dir: Path,
    zx_name: str,
    names: list[str],
    flat: list[bytes],
    binding: bytes,
    tail: bytes = b"",
) -> tuple[bytes, list[tuple[int, int]], list[int]]:
    """Header plus page images; validates every relinked overlay against pass 1.
    tail: whole pages appended after the overlay pages."""
    header, pages, placement, lengths = _assemble_paged_image(
        build_dir, zx_name, names, flat, binding, tail
    )
    return header + b"".join(pages), placement, lengths


def last_entries(
    path: Path | None, order: list[str], size_limit: int
) -> list[tuple[int, int]] | None:
    """Layout of the previous pack: same sizes converge in one resident link."""
    try:
        sizes = json.loads(path.read_text(encoding="utf-8"))
        known = [sizes[name] for name in order]
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return None
    if not all(type(size) is int and 0 <= size <= size_limit for size in known):
        return None
    entries = []
    offset = HEADER_LEN
    for size in known:
        entries.append((offset, size))
        offset += size
    return entries


def seed_entries(
    path: Path, profile: str, order: list[str], size_limit: int
) -> list[tuple[int, int]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    try:
        sizes = document[profile]
    except (KeyError, TypeError) as exc:
        raise SystemExit(f"atlas seed profile not found: {profile}") from exc
    if not isinstance(sizes, dict):
        raise SystemExit(f"atlas seed profile is not an object: {profile}")

    unexpected = set(sizes) - set(order)
    missing = set(order) - set(sizes)
    if unexpected or missing:
        raise SystemExit(
            f"invalid atlas seed {profile}: missing={sorted(missing)}, "
            f"unexpected={sorted(unexpected)}"
        )

    offset = HEADER_LEN
    entries = []
    for name in order:
        size = sizes[name]
        if isinstance(size, bool) or not isinstance(size, int) or not 0 <= size <= size_limit:
            raise SystemExit(f"invalid atlas seed size for {profile}/{name}: {size!r}")
        entries.append((offset, size))
        offset += size
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--asm-out", type=Path)
    parser.add_argument("--changed-stamp", type=Path)
    parser.add_argument("--sizes-out", type=Path)
    parser.add_argument("--last-sizes", type=Path)
    parser.add_argument("--bootstrap-asm", action="store_true")
    parser.add_argument("--seed-json", type=Path)
    parser.add_argument("--seed-profile")
    parser.add_argument("--extra", action="append", default=[])
    parser.add_argument("--binding-path", action="append", type=Path, default=[])
    parser.add_argument("--binding-exclude", action="append", type=Path, default=[])
    parser.add_argument("--binding-value", action="append", default=[])
    parser.add_argument("--block-size", type=int, default=BLOCK_SIZE)
    parser.add_argument("--size-limit", type=int)
    parser.add_argument("--tail-pages", type=int, default=0,
                        help="Spectranext: whole pages after the overlay pages")
    parser.add_argument("--tail-image", type=Path,
                        help="their content (final pack); the bootstrap needs only the count")
    parser.add_argument("--relac-reserve", type=int, default=0,
                        help="Spectranext: require this many free tail bytes on a non-borrowed OVL page")
    parser.add_argument("--borrowed-out", type=Path,
                        help="Spectranext: omit borrowed pages 0..4 from the OVL pack and write them here")
    args = parser.parse_args()
    if (args.tail_pages or args.relac_reserve or args.borrowed_out is not None) and args.block_size != PAGE_SIZE:
        raise SystemExit("tail pages / relac reserve / borrowed-out need the Spectranext page layout")
    if args.block_size not in (2048, 4096, 8192):
        raise SystemExit("block size must be 2048, 4096 or 8192")
    size_limit = args.block_size if args.size_limit is None else args.size_limit
    if size_limit <= 0 or size_limit > args.block_size:
        raise SystemExit("size limit must be positive and no larger than block size")

    if len(args.extra) != len(set(args.extra)):
        raise SystemExit("duplicate atlas extra")
    if set(args.extra) & set(ORDER):
        raise SystemExit("atlas extra duplicates a base overlay")
    if any(not name or not name.replace("_", "").isalnum() for name in args.extra):
        raise SystemExit("atlas extra names must be alphanumeric/underscore")
    order = ORDER + args.extra
    binding = binding_digest(args.binding_path, args.binding_value, args.binding_exclude)

    if args.bootstrap_asm:
        if args.asm_out is None:
            raise SystemExit("--bootstrap-asm requires --asm-out")
        entries = last_entries(args.last_sizes, order, size_limit)
        if entries is not None:
            pass
        elif args.seed_json is not None:
            if not args.seed_profile:
                raise SystemExit("--seed-json requires --seed-profile")
            entries = seed_entries(args.seed_json, args.seed_profile, order, size_limit)
        else:
            entries = [
                (HEADER_LEN + i * size_limit, size_limit)
                for i in range(len(order))
            ]
        if args.block_size == 8192:
            write_paged_table(args.asm_out, [size for _offset, size in entries], binding)
        elif args.block_size == PAGE_SIZE:
            sizes = [size for _offset, size in entries]
            placement = place_overlays(order, sizes)
            lengths = with_tail(page_lengths(placement, sizes), args.tail_pages)
            relac_page = select_relac_page(lengths, args.tail_pages, args.relac_reserve)
            write_spxn_table(
                args.asm_out,
                placement,
                lengths,
                binding,
                tail_pages=args.tail_pages,
                relac_page=relac_page,
            )
        else:
            write_table(args.asm_out, entries, binding, order)
        return 0

    entries: list[tuple[str, bytes]] = []
    for name in order:
        path = args.build_dir / f"{args.name}_{name}.OVL"
        data = path.read_bytes()
        if len(data) > size_limit:
            raise SystemExit(f"{path} too large: {len(data)} bytes (max {size_limit})")
        entries.append((name, data))

    offset = HEADER_LEN
    payload = bytearray()
    sizes: dict[str, int] = {}
    asm_entries: list[tuple[int, int]] = []
    for name, data in entries:
        payload += data
        sizes[name] = len(data)
        asm_entries.append((offset, len(data)))
        offset += len(data)

    if args.block_size == 8192:
        paged = bytearray(len(entries) * args.block_size)
        for index, (_name, data) in enumerate(entries):
            start = index * args.block_size
            paged[start : start + len(data)] = data
        replace_if_changed(args.out, bytes(paged))
    elif args.block_size == PAGE_SIZE:
        tail = args.tail_image.read_bytes() if args.tail_image is not None else b""
        if len(tail) != args.tail_pages * PAGE_SIZE:
            raise SystemExit(f"--tail-image must hold {args.tail_pages} pages, "
                             f"got {len(tail)} bytes")
        if args.borrowed_out is not None:
            header, pages, placement, lengths = _assemble_paged_image(
                args.build_dir,
                args.name,
                order,
                [data for _name, data in entries],
                binding,
                tail,
                omit_borrowed=True,
            )
            if len(pages) < COMPUTER_PAGES:
                raise SystemExit("Spectranext atlas has fewer pages than borrowed slots")
            replace_if_changed(args.out, header + b"".join(pages[COMPUTER_PAGES:]))
            borrowed = b"".join(
                bytes(page).ljust(PAGE_SIZE, b"\0") for page in pages[:COMPUTER_PAGES]
            )
            replace_if_changed(args.borrowed_out, borrowed)
        else:
            image, placement, lengths = paged_image(
                args.build_dir,
                args.name,
                order,
                [data for _name, data in entries],
                binding,
                tail,
            )
            replace_if_changed(args.out, image)
        if args.sizes_out is not None:  # stdout otherwise carries the sizes JSON
            fill = sum(lengths)
            print(f"[OK] Spectranext logical pages: {len(lengths)}/{MAX_PAGES}, "
                  f"{fill} bytes ({fill * 100 // (len(lengths) * PAGE_SIZE)}% full)")
    else:
        header = build_header(asm_entries, binding)
        replace_if_changed(args.out, header + bytes(payload))
    if args.asm_out is not None:
        if args.block_size == 8192:
            changed = write_paged_table(
                args.asm_out, [len(data) for _name, data in entries], binding
            )
        elif args.block_size == PAGE_SIZE:
            relac_page = select_relac_page(lengths, args.tail_pages, args.relac_reserve)
            changed = write_spxn_table(
                args.asm_out,
                placement,
                lengths,
                binding,
                tail_pages=args.tail_pages,
                relac_page=relac_page,
            )
        else:
            lost = div_lost(order, [size for _offset, size in asm_entries])
            if lost:
                raise SystemExit(
                    f"no 48K divMMC cache slot left for {', '.join(lost)}: only "
                    f"{DIV_BANKS * DIV_FULL_SLOTS} hot overlays may exceed "
                    f"{DIV_TAIL_LIMIT} bytes (shrink one or edit DIV_PRIORITY)")
            changed = write_table(args.asm_out, asm_entries, binding, order)
        if args.changed_stamp is not None:
            replace_if_changed(args.changed_stamp, b"1\n" if changed else b"0\n")
    sizes["HINTS"] = 0
    sizes["STATUS"] = 0
    sizes["total"] = args.out.stat().st_size
    sizes_json = (json.dumps(sizes, separators=(",", ":")) + "\n").encode("ascii")
    if args.sizes_out is not None:
        replace_if_changed(args.sizes_out, sizes_json)
    else:
        print(sizes_json.decode("ascii"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
