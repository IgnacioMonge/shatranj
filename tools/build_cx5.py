"""Rebuild and verify CX5, the Z80 chess engine of GAME: CPU, with z88dk-z80asm.

Run without arguments to verify the reference image in a temporary directory.
`--target` writes the bank images one Spectrum firmware carries. Without it the
output is the reference image and its symbol map, outside the checkout.
"""

import argparse
import functools
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile

from gen_overlay_atlas import (
    COMPUTER_PAGES,
    FINGERPRINT_OFFSET,
    HEADER_LEN,
    PAGE_LEN_OFFSET,
    PAGE_SIZE,
)
from gen_overlay_defs import parse_map
from write_build_config import replace_if_changed

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "asm/chess/cx5"
EXPECTED = "943ee7de8350406d8cc8d396e90edd568d7b1d6721f8c5f3ed90e61d776a4a66"
LOW = 0x1DC0  # reference image: bytes for 0x2000, then the ones for 0x9000
HIGH = 5888
NEXT_HIGH = 7424  # 0x1D00: XBASE 0x9000..0xACFF in pages 90..91 below ARENA at 0xAD00
CLASSIC_HIGH = 6656  # 0x1A00: XBASE 0x9000..0xA9FF (+768 B)
SPXN_HIGH = 6912  # 0x1B00: XBASE 0x9000..0xAAFF (+1024 B)
SPXN_VECTORS = 0xAB  # IM2 table at 0xAB00..0xAC00 inside Page 3 RAM
SPXN_EVAL = 0xAC01  # EVAL at 0xAC01..0xAFFF (1023 B)
# Every vector reaches cpu_isr at 0x2121. The image has no table: each platform
# places this one or keeps its own interrupt page.
IM2 = b"\x21" * 257
REFERENCE = {"WORK": 0x3800, "ARENA": 0x6800, "EXT": 0x3000}
THINK_VARS_SIZE = 38  # vector, two SPs, saved registers and a 12-byte stack
CLASSIC_WORKSPACE = 0xE680  # EV_W (384 B) + XRAM (768 B) + TT (4096 B)
CLASSIC_WORK_END = 0xFB00
CLASSIC_THINK_VARS = 0xB5D8
CLASSIC_RELAC_AT = 0x3412
CLASSIC_RELAC_SIZE = 2388
CLASSIC_RELAC_MAX = 868
CLASSIC = {
    "DIVMMC_GAME_SP": CLASSIC_THINK_VARS + 2,
    "XBASE_END": 0x9000 + CLASSIC_HIGH,
    "WORK": 0x3800,
    "ARENA": 0xAA00,
    "EXT": 0x3000,
    "RMARK": 0x5B00,
    "MARK": 0x3E00,  # the bank is free above the esxDOS NMI bytes at 0x3DF0..0x3DFF
    "TT": 0xEB00,
    "EV_W": CLASSIC_WORKSPACE,
    "EV_B1": 0x6500,
    "EV_B2": 0x3F00,
    "XRAM": 0xE800,
    "RELAC_BANK13": CLASSIC_RELAC_AT,
    "er_mg": 0x3412,
    "er_eg": 0x3776,
    "er_fin": 0x3A6E,
    "RELAC_MAX": CLASSIC_RELAC_MAX,
    "P_EVA2": 1,
    "P_QCAP": 1,
    "P_FTRY": 1,
    "P_FGEN": 1,
    "P_FQCAP": 1,
    "P_FNODE": 1,
    "P_FTRY2": 1,
    "P_FRAISE": 1,
}
CLASSIC_THINK_AT = 0xB200   # think_classic_page code + think_ring (1024 B)
CLASSIC_WINDOW_END = 0xB600
# Cartridge windows end at 0x2fff: scratch, lists and extension share page A.
# Overlap RAM shrinks to 0x9000..0xacff (2 pages); TT, EV_* and XRAM live above RAM_END.
SPXN_WORKSPACE = 0xE300  # RMARK (256 B) + MARK (256 B) + TT (4096 B) + EV/XRAM/THINK_VARS
SPXN_RELAC_SIZE = CLASSIC_RELAC_SIZE
SPXN_RELAC_AT = 0x2000 - SPXN_RELAC_SIZE  # 0x16AC..0x1FFF in OVL relac page
SPXN_THINK_VARS = 0xFB00
SPXN_WIN_A = SPXN_THINK_VARS + THINK_VARS_SIZE
SPXN_WORK_END = SPXN_WIN_A + 1
SPECTRANEXT = {
    "XBASE_END": 0x9000 + SPXN_HIGH,
    "WORK": 0x1000,
    "ARENA": 0x1400,
    "EXT": 0x1B80,
    "RMARK": SPXN_WORKSPACE,
    "MARK": 0xE400,
    "EVAL": SPXN_EVAL,
    "ROWS": 0x6820,
    "TT": 0xE500,
    "EV_W": 0xF500,
    "EV_B1": 0xF680,
    "EV_B2": 0xF740,
    "XRAM": 0xF800,
    "P_EVA2": 1,
    "P_QCAP": 1,
    "P_FTRY": 1,
    "P_FGEN": 1,
    "P_FQCAP": 1,
    "P_FNODE": 1,
    "P_FTRY2": 1,
    "P_FRAISE": 1,
    "RELAC_SPXN": 1,
    "er_mg": SPXN_RELAC_AT,
    "er_eg": SPXN_RELAC_AT + 868,
    "er_fin": SPXN_RELAC_AT + 868 + 760,
    "SPXN_WIN_A": SPXN_WIN_A,
}
SPXN_DAT_ENGINE = 0x2A00  # First 256-byte boundary after the cartridge assets.
SPXN_THINK_AT = 16384  # Page 4 of 5 borrowed cartridge pages
# The other targets keep EV_B1 in borrowed RAM; page 89 has room for it, root-only
# EVAL/ROWS, the engine stack and IM2, leaving 0x3480..0x3DFF in 0-wait page 14
# for cxext.asm + moves.inc alongside core + EXT + WORK. The Next build requires
# 2 MB (NNUE banks 48..55), so the transposition table uses pages 128..191
# (512 KiB), one at a time in MMU0; the two extra plies fit in the RAM the
# table leaves in page 91.
NEXT = REFERENCE | {
    "XBASE_END": 0x9000 + NEXT_HIGH,
    "EV_B1": 0x63C0,
    "RMARK": 0x6800,
    "MARK": 0x6900,
    "XRAM": 0x6A00,
    "WORK": 0x3E00,
    "STACK_TOP": 0x7E00,
    "EVAL": 0x7000,
    "ROWS": 0x7300,
    "FAST_SEARCH": 0x3480,
    "ARENA": 0xAD00,
    "MOVES_LIMIT": 0xBF80,
    "TT": 0,
    "TT_PAGE": 128,
    "TT_PAGES": 64,
    "TT_N": 65536,
    "TT_KEEP": 1,
    "TT_GEN": 1,
    "TT_FAST_WIPE": 1,
    "KPK_PAGE": 92,
    "P_DEEP": 13,
    "MAX_PLY": 17,
    "P_EVA2": 1,
    "P_QCAP": 1,
    "P_FTRY": 1,
    "P_FGEN": 1,
    "P_FQCAP": 1,
    "P_FNODE": 1,
    "P_FP14": 1,
    "P_FTRY2": 1,
    "P_FRAISE": 1,
    "P_NN32": 1,
}
THINK_AT = 0x4000  # page 90, at 0x8000: asm/next/think_page.asm, its interrupt first
CLASSIC_SIZE, NEXT_SIZE, SPECTRANEXT_SIZE = 8192 + CLASSIC_HIGH, 32768, 21504


def assemble(addresses=REFERENCE, assembler="z88dk-z80asm", *, candidate=False):
    """Keep the layout checks active even when testing a new digest."""
    options = {
        "P_EVA": 1,
        "P_TT": 1,
        "TT_N": 512,
        "P_REP": 1,
        "P_FUT": 4,
        "P_FUTDROP": 1,
        "P_PASO": 0,
    } | addresses
    entry = "ORG 0x2000\n" + "".join(f"{name} EQU {value}\n" for name, value in options.items())
    with tempfile.TemporaryDirectory(prefix="cx5_") as tmp:
        folder = Path(tmp)
        (folder / "engine.asm").write_text(
            entry + 'INCLUDE "cx.asm"\n', encoding="ascii"
        )
        subprocess.run(
            [assembler, "-b", "-m", f"-I={SOURCE}", "engine.asm"],
            cwd=folder,
            check=True,
        )
        image = (folder / "engine.bin").read_bytes()
        symbols = (folder / "engine.map").read_bytes()
    if addresses is REFERENCE:
        digest = hashlib.sha256(image).hexdigest()
        if len(image) != LOW + HIGH:
            raise ValueError(f"CX5 reference layout changed: {len(image)} bytes")
        if not candidate and digest != EXPECTED:
            raise ValueError(
                f"CX5 image mismatch, got SHA-256 {digest}. Run make engine-check "
                "SPXN_DIR=... first, then update EXPECTED in tools/build_cx5.py."
            )
    return image, symbols


def map_symbols(text):
    with tempfile.TemporaryDirectory(prefix="cx5_map_") as tmp:
        path = Path(tmp) / "engine.map"
        path.write_bytes(text)
        return parse_map(path)


def target_include(symbols, target):
    values = {
        "computer_depth": symbols["P_DEEP"],
        "computer_until": symbols["cpu_until"],
        "computer_noise": symbols["cpu_noise"],
        "computer_keys": symbols["cpu_keys"],
        "computer_pv1": symbols["cx_pv1"],
        "computer_ring": symbols["cx_ring"],
        "COMPUTER_RING_LEN": symbols["cx_ring_end"] - symbols["cx_ring"],
    }
    if target == "classic":
        values["computer_unmap"] = symbols["cpu_unmap"]
        values["computer_game_sp"] = symbols["DIVMMC_GAME_SP"]
        values["computer_cx_start"] = symbols["cpu_start"]
        values["computer_cx_isr"] = symbols["cpu_isr"]
        values["classic_workspace_base"] = CLASSIC_WORKSPACE
        values["classic_think_at"] = CLASSIC_THINK_AT
        values["classic_window_end"] = CLASSIC_WINDOW_END
        values["classic_think_vars"] = CLASSIC_THINK_VARS
        values["classic_high_len"] = CLASSIC_HIGH
        values["classic_image_size"] = CLASSIC_SIZE
        values["classic_relac_at"] = CLASSIC_RELAC_AT
        values["classic_relac_size"] = CLASSIC_RELAC_SIZE
    elif target == "spectranext":
        values["computer_cx_start"] = symbols["cpu_start"]
        values["computer_cx_isr"] = symbols["cpu_isr"]
        values["spxn_workspace_base"] = SPXN_WORKSPACE
        values["spxn_think_vars"] = SPXN_THINK_VARS
        values["spxn_win_a"] = SPXN_WIN_A
        values["spxn_work_end"] = SPXN_WORK_END
        values["spxn_vectors"] = SPXN_VECTORS
        values["spxn_relac_page"] = symbols["ev_rel_page_op"] + 1
        values["spxn_relac_p1"] = symbols["ev_rel_p1_op"] + 1
        values["spxn_relac_at"] = SPXN_RELAC_AT
        values["spxn_relac_size"] = SPXN_RELAC_SIZE
    return "".join(f"{name} EQU {value:#x}\n" for name, value in values.items()).encode("ascii")


def relac_blob(origin, assembler="z88dk-z80asm"):
    """Assemble relac.inc at ORIGIN and return (bytes, symbols)."""
    with tempfile.TemporaryDirectory(prefix="cx5_relac_") as tmp:
        folder = Path(tmp)
        (folder / "relac.asm").write_text(
            f'ORG {origin:#x}\nINCLUDE "relac.inc"\ner_end:\n',
            encoding="ascii",
        )
        subprocess.run(
            [assembler, "-b", "-m", f"-I={SOURCE}", "relac.asm"],
            cwd=folder,
            check=True,
        )
        blob = (folder / "relac.bin").read_bytes()
        symbols = parse_map(folder / "relac.map")
    return blob, symbols


@functools.lru_cache(maxsize=2)
def classic_relac(assembler="z88dk-z80asm"):
    """Assemble relac.inc for Classic divMMC bank 13 at 0x3412..0x3D65."""
    blob, symbols = relac_blob(CLASSIC_RELAC_AT, assembler)
    mg, eg, fin, end = symbols["er_mg"], symbols["er_eg"], symbols["er_fin"], symbols["er_end"]
    if (
        len(blob) != CLASSIC_RELAC_SIZE
        or mg != CLASSIC["er_mg"]
        or eg != CLASSIC["er_eg"]
        or fin != CLASSIC["er_fin"]
        or end != CLASSIC_RELAC_AT + CLASSIC_RELAC_SIZE
        or end > 0x3DE0
        or max(eg - mg, fin - eg, end - fin) > CLASSIC_RELAC_MAX
    ):
        raise ValueError(f"CX5 Classic relac.inc layout changed: {len(blob)} B, {mg:#x}/{eg:#x}/{fin:#x}/{end:#x}")
    return blob, symbols


@functools.lru_cache(maxsize=2)
def spxn_relac(assembler="z88dk-z80asm"):
    """Assemble relac.inc for SpectraNext OVL page tail at 0x16AC..0x1FFF."""
    blob, symbols = relac_blob(SPXN_RELAC_AT, assembler)
    mg, eg, fin, end = symbols["er_mg"], symbols["er_eg"], symbols["er_fin"], symbols["er_end"]
    if (
        len(blob) != SPXN_RELAC_SIZE
        or len(blob) > 0xB80
        or mg != SPECTRANEXT["er_mg"]
        or eg != SPECTRANEXT["er_eg"]
        or fin != SPECTRANEXT["er_fin"]
        or end != 0x2000
        or eg - mg != 4 * 217
        or fin - eg != 4 * 190
        or end - fin != 4 * 190
    ):
        raise ValueError(f"CX5 SpectraNext relac.inc layout changed: {len(blob)} B, {mg:#x}/{eg:#x}/{fin:#x}/{end:#x}")
    return blob, symbols


def classic():
    """divMMC bank 14 (0x2000..0x3fff) and CX5 HIGH (0x9000..0xa9ff)."""
    classic_relac()
    image, text = assemble(CLASSIC)
    if len(image) != LOW + CLASSIC_HIGH:
        raise ValueError("CX5 Classic layout changed")
    low = bytearray(image[:LOW].ljust(8192, b"\0"))
    # esxDOS NMI shadow. The bank has no overlay cache signature, so the overlays
    # it held load from the SD (asm/esxdos/classic_div_layout.inc).
    low[0x1DF9] = 14
    return bytes(low) + image[LOW:], text


def next_pages():
    """8K pages for MMU1 (copied to 0-wait page 14), MMU3 (page 89), MMU4 and MMU5."""
    image, text = assemble(NEXT)
    symbols = map_symbols(text)
    evaluation = symbols["ce_eval_end"] - NEXT["EVAL"]
    rows = symbols["ce_rows_end"] - NEXT["ROWS"]
    fast = symbols["ce_fast_end"] - NEXT["FAST_SEARCH"]
    high = symbols["cx_end"] - 0x9000
    if len(image) != 5248 + evaluation + rows + fast + NEXT_HIGH:
        raise ValueError("CX5 Next layout changed")
    if symbols["ce_eval_end"] > NEXT["ROWS"] or symbols["ce_rows_end"] > 0x7800:
        raise ValueError("CX5 Next page 89 EVAL/ROWS overflow")
    if symbols["ce_fast_end"] > NEXT["WORK"] or high > NEXT_HIGH:
        raise ValueError("CX5 Next page 14 or page 90/91 overflow")
    pos = 5248
    eval_bin = image[pos : pos + evaluation]
    pos += evaluation
    rows_bin = image[pos : pos + rows]
    pos += rows
    fast_bin = image[pos : pos + fast]
    high_bin = image[-NEXT_HIGH:]
    page88 = bytearray(8192)
    page88[:5248] = image[:5248]
    page88[NEXT["FAST_SEARCH"] - 0x2000 : NEXT["FAST_SEARCH"] - 0x2000 + fast] = fast_bin
    page89 = bytearray(8192)
    page89[NEXT["EVAL"] - 0x6000 : NEXT["EVAL"] - 0x6000 + evaluation] = eval_bin
    page89[NEXT["ROWS"] - 0x6000 : NEXT["ROWS"] - 0x6000 + rows] = rows_bin
    page89[0x1E00:0x1F01] = IM2
    return bytes(page88) + bytes(page89) + bytes(4096) + high_bin.ljust(12288, b"\0"), text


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


def spectranext():
    """Page B, page A (relac.inc stowed in dead WORK/ARENA zeros), two XBASE/EVAL pages, THINK, rows."""
    relac_bin, _ = spxn_relac()
    image, text = assemble(SPECTRANEXT)
    symbols = map_symbols(text)
    evaluation = symbols["ce_eval_end"] - SPECTRANEXT["EVAL"]
    rows = symbols["ce_rows_end"] - SPECTRANEXT["ROWS"]
    if len(image) != 5248 + evaluation + rows + SPXN_HIGH:
        raise ValueError("CX5 cartridge layout changed")
    if symbols["ce_eval_end"] > 0xB000 or rows > 1020:
        raise ValueError("CX5 cartridge data does not fit")
    core, extension = image[:4096], image[4096:5248]
    code, data = image[5248:][:evaluation], image[5248 + evaluation :][:rows]
    top = bytearray(8192)
    top[:SPXN_HIGH] = image[-SPXN_HIGH:]
    for name in ("ev_rel_page_op", "ev_rel_p1_op"):
        addr = symbols[name] + 1
        if not (0x9001 <= addr < 0x9000 + SPXN_HIGH):
            raise ValueError(f"{name} at {addr:#x} is outside CX5 XBASE")
        if top[addr - 0x9000 - 1] != 0x3E:
            raise ValueError(f"{name} at {addr:#x} does not follow LD A,n")
    im2_off = (SPXN_VECTORS << 8) - 0x9000
    eval_off = SPXN_EVAL - 0x9000
    top[im2_off : im2_off + 257] = IM2
    top[eval_off : eval_off + evaluation] = code
    return (
        core
        + relac_bin.ljust(0xB80, b"\0")
        + extension
        + bytes(top)
        + bytes(PAGE_SIZE)
        + data.ljust(1024, b"\0")
    ), text


def cartridge_dat(assets, engine, atlas, think=b"", borrowed=b""):
    """SHATRANJ.DAT for asm/spectrum/computer_spxn.inc: the engine and the
    overlay pages it displaces, tied to their atlas by its fingerprint."""
    if think:
        engine = spectranext_think(engine, think)
    if len(assets) > SPXN_DAT_ENGINE or len(engine) != SPECTRANEXT_SIZE:
        raise ValueError("The cartridge assets or engine do not fit")
    output = bytearray(assets.ljust(SPXN_DAT_ENGINE, b"\0") + engine)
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


def memory_map(image):
    """Addresses the engine runs at for a firmware image or the reference."""
    if len(image) == LOW + HIGH:
        spans = ((0x2000, 0, LOW), (0x9000, LOW, HIGH))
    elif len(image) == CLASSIC_SIZE:
        spans = ((0x2000, 0, LOW), (0x9000, 8192, CLASSIC_HIGH))
    elif len(image) == NEXT_SIZE:
        spans = ((0x2000, 0, 8192), (0x6000, 8192, 8192), (0x8000, THINK_AT, 16384))
    elif len(image) == SPECTRANEXT_SIZE:
        spans = (
            (0x2000, 0, 4096),
            (0x1000, 4096, 4096),
            (0x9000, 8192, 8192),
            (0x6820, 20480, 1024),
        )
    else:
        raise ValueError(f"Not a CX5 image: {len(image)} bytes")
    if image[3:6] != b"CE\x02":
        raise ValueError("Bad CX5 interface")
    return [(address, image[at : at + size]) for address, at, size in spans]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--target", choices=("classic", "next", "spectranext"))
    parser.add_argument("--include", type=Path, help="write the target bridge constants")
    parser.add_argument("--relac", type=Path, help="write Classic divMMC bank 13 relac.inc binary")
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
    args = parser.parse_args()
    if args.cartridge_dat:
        if len(args.cartridge_dat) not in (3, 4):
            parser.error("--cartridge-dat takes 3 or 4 paths: ASSETS ENGINE OVL [THINK]")
        if not args.output:
            parser.error("--cartridge-dat needs an output path")
        blobs = [path.read_bytes() for path in args.cartridge_dat]
        borrowed = args.borrowed.read_bytes() if args.borrowed else b""
        args.output.write_bytes(cartridge_dat(*blobs, borrowed=borrowed))
        return
    if args.include and not args.target:
        parser.error("--include requires --target")
    image, symbols = assemble(candidate=args.candidate)
    if args.target:
        if not args.output:
            parser.error("--target needs an output path")
        packed, target_symbols = {
            "classic": classic,
            "next": next_pages,
            "spectranext": spectranext,
        }[args.target]()
        memory_map(packed)
        if args.include:
            replace_if_changed(
                args.include,
                target_include(map_symbols(target_symbols), args.target),
            )
        if args.target == "classic" and args.relac:
            replace_if_changed(args.relac, classic_relac()[0])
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
