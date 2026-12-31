"""Build CX from the pinned submodule and package Shatranj THINK and cartridge data."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import struct
import sys

from gen_overlay_atlas import (
    COMPUTER_PAGES,
    FINGERPRINT_OFFSET,
    HEADER_LEN,
    PAGE_LEN_OFFSET,
    PAGE_SIZE,
)
from write_build_config import replace_if_changed

ROOT = Path(__file__).resolve().parents[1]
CX_TOOLS = ROOT / "asm/vendor/cx-engine/tools"
if not (CX_TOOLS / "build_engine.py").is_file():
    raise SystemExit("Initialize cx-engine: git submodule update --init --recursive")
sys.path.insert(0, str(CX_TOOLS))

from build_engine import (
    CLASSIC, CLASSIC_HIGH, CLASSIC_RELAC_AT, CLASSIC_RELAC_MAX, CLASSIC_RELAC_SIZE,
    CLASSIC_SIZE, CLASSIC_THINK_AT, CLASSIC_THINK_VARS, CLASSIC_WINDOW_END,
    CLASSIC_WORK_END, CLASSIC_WORKSPACE, EXPECTED_REF_SHA256 as EXPECTED,
    HIGH, IM2, LOW, NEXT, NEXT_HIGH, NEXT_SIZE, REFERENCE, SPECTRANEXT,
    SPECTRANEXT_SIZE, SPXN_EVAL, SPXN_HIGH, SPXN_NET_WORK_END, SPXN_RELAC_AT,
    SPXN_RELAC_SIZE, SPXN_THINK_VARS, SPXN_VECTORS, SPXN_WIN_A, SPXN_WORK_END,
    SPXN_WORKSPACE, THINK_AT, THINK_VARS_SIZE, assemble_shatranj as assemble,
    classic_relac, map_symbols, memory_map, parse_map, relac_blob,
    shatranj_classic_net, shatranj_next as next_pages, shatranj_spectranext_net,
    spxn_relac, target_include as _target_include,
)

SPXN_DAT_ENGINE = 0x2A00
SPXN_THINK_AT = 16384
SPXN_ROWS_SIZE = 1024
SPXN_CPU_IO_AT = 0x6B56 - 0x6820
SPXN_CPU_IO_MAX = SPXN_ROWS_SIZE - 4 - SPXN_CPU_IO_AT


def classic():
    image, _, symbols = shatranj_classic_net()
    return image, symbols


def spectranext():
    image, _, symbols = shatranj_spectranext_net()
    return image, symbols


def target_include(symbols, target):
    names = {
        "classic": "shatranj-classic-net",
        "spectranext": "shatranj-spectranext-net",
    }
    return _target_include(symbols, names.get(target, f"shatranj-{target}"))


def next_think(pages, think):
    """Add the code that runs THINK and send it the engine's frame interrupt."""
    if len(think) > 0x1000:
        raise ValueError(f"THINK takes {len(think)} of 4096 bytes")
    pages = bytearray(pages)
    pages[THINK_AT : THINK_AT + len(think)] = think
    pages[0x121:0x124] = b"\xc3\x00\x80"
    return bytes(pages)


def spectranext_think(pages, think):
    """Place THINK's Page A image into the freed 5th borrowed cartridge page
    and route CX5's frame interrupt to spxn_think_isr at 0x6E09."""
    if len(think) > PAGE_SIZE:
        raise ValueError(f"SpectraNext THINK takes {len(think)} of {PAGE_SIZE} bytes")
    pages = bytearray(pages)
    pages[SPXN_THINK_AT : SPXN_THINK_AT + len(think)] = think
    pages[0x121:0x124] = b"\xc3\x09\x6e"
    return bytes(pages)


def cartridge_dat(assets, engine, atlas, think=b"", borrowed=b"", cpu_io=b""):
    """SHATRANJ.DAT for asm/spectrum/computer_spxn.inc: the engine and the
    overlay pages it displaces, tied to their atlas by its fingerprint."""
    if think:
        engine = spectranext_think(engine, think)
    if len(assets) > SPXN_DAT_ENGINE or len(engine) != SPECTRANEXT_SIZE:
        raise ValueError("The cartridge assets or engine do not fit")
    output = bytearray(assets.ljust(SPXN_DAT_ENGINE, b"\0") + engine)
    if cpu_io:
        if len(cpu_io) > SPXN_CPU_IO_MAX:
            raise ValueError(
                f"SpectraNext CPU IO takes {len(cpu_io)} of {SPXN_CPU_IO_MAX} bytes"
            )
        io_off = len(output) - SPXN_ROWS_SIZE + SPXN_CPU_IO_AT
        if any(output[io_off : io_off + len(cpu_io)]):
            raise ValueError("CX5 ROWS overlaps SpectraNext CPU IO tail (0x6B56..0x6C1B)")
        output[io_off : io_off + len(cpu_io)] = cpu_io
    output[-4:] = atlas[FINGERPRINT_OFFSET:HEADER_LEN]
    if borrowed:
        if len(borrowed) != COMPUTER_PAGES * PAGE_SIZE:
            raise ValueError(
                f"Expected {COMPUTER_PAGES * PAGE_SIZE} borrowed bytes, got {len(borrowed)}"
            )
        output += borrowed
    else:
        at = HEADER_LEN
        for size in struct.unpack_from(f"<{COMPUTER_PAGES}H", atlas, PAGE_LEN_OFFSET):
            if not size:
                raise ValueError("SHATRANJ.OVL omits borrowed pages; pass --borrowed")
            output += atlas[at : at + size].ljust(PAGE_SIZE, b"\0")
            at += size
    return bytes(output)


def target_image(target, reference=None):
    packed, _ = {"classic": classic, "next": next_pages, "spectranext": spectranext}[target]()
    return packed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--target", choices=("classic", "next", "spectranext"))
    parser.add_argument("--include", type=Path, help="write the target bridge constants")
    parser.add_argument("--relac", type=Path, help="write Classic divMMC bank 13 relac.inc binary")
    parser.add_argument("--net", type=Path, help="write SHATRANJ.NET, the CX1.2 neural nets")
    parser.add_argument("--candidate", action="store_true", help="test a new CX5 digest")
    parser.add_argument(
        "--cartridge-dat",
        nargs="+",
        type=Path,
        metavar="PATH",
        help="compose the Spectranext SHATRANJ.DAT in the output path (ASSETS ENGINE OVL [THINK])",
    )
    parser.add_argument(
        "--borrowed",
        type=Path,
        help="padded borrowed overlay pages 0..4 when omitted from SHATRANJ.OVL",
    )
    parser.add_argument(
        "--cpu-io",
        type=Path,
        help="SpectraNext CX1.2 unpaged XFS IO staged in ROWS zero tail (0x6B56..0x6C1B)",
    )
    args = parser.parse_args()
    if args.cartridge_dat:
        if len(args.cartridge_dat) not in (3, 4):
            parser.error("--cartridge-dat takes 3 or 4 paths: ASSETS ENGINE OVL [THINK]")
        if not args.output:
            parser.error("--cartridge-dat needs an output path")
        blobs = [path.read_bytes() for path in args.cartridge_dat]
        borrowed = args.borrowed.read_bytes() if args.borrowed else b""
        cpu_io = args.cpu_io.read_bytes() if args.cpu_io else b""
        args.output.write_bytes(cartridge_dat(*blobs, borrowed=borrowed, cpu_io=cpu_io))
        return
    if args.include and not args.target:
        parser.error("--include requires --target")
    image, symbols = assemble(candidate=args.candidate)
    if args.target:
        if not args.output:
            parser.error("--target needs an output path")
        nets = None
        if args.target == "classic":
            packed, nets, target_symbols = shatranj_classic_net()
        elif args.target == "spectranext":
            packed, nets, target_symbols = shatranj_spectranext_net()
        else:
            packed, target_symbols = next_pages()
        memory_map(packed)
        if args.include:
            replace_if_changed(
                args.include,
                target_include(map_symbols(target_symbols), args.target),
            )
        if args.target == "classic" and args.relac:
            replace_if_changed(args.relac, classic_relac()[0])
        if nets is not None and args.net:
            replace_if_changed(args.net, nets)
        replace_if_changed(args.output, packed)
        print(f"CX5 {args.target}, {len(packed)} bytes in {args.output}")
        return
    if args.output and args.output.resolve().is_relative_to(ROOT):
        parser.error("Choose an output path outside the checkout")
    if args.output:
        with args.output.open("xb") as target:
            target.write(image)
        with args.output.with_suffix(".map").open("xb") as target:
            target.write(symbols)
    print(f"CX5 reference, {len(image)} bytes, SHA-256 {hashlib.sha256(image).hexdigest()}")


if __name__ == "__main__":
    main()
