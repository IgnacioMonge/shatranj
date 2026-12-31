#!/usr/bin/env python3
"""Build CX1.0 / CX+1.0 Z80 chess engine images with z88dk-z80asm.

Self-contained: requires only Python stdlib and z88dk-z80asm.
Supports Shatranj targets (bit-exact with legacy NetChessZX builds) and the
platform-agnostic relocatable generic-flat target (Mailbox ABI v1).
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_REF_SHA256 = "943ee7de8350406d8cc8d396e90edd568d7b1d6721f8c5f3ed90e61d776a4a66"

LOW = 0x1DC0
HIGH = 5888
NEXT_HIGH = 8192
CLASSIC_HIGH = 6656
SPXN_HIGH = 6912
SPXN_VECTORS = 0xAB
SPXN_EVAL = 0xAC01
IM2 = b"\x21" * 257

REFERENCE = {"WORK": 0x3800, "ARENA": 0x6800, "EXT": 0x3000}
THINK_VARS_SIZE = 38
CLASSIC_WORKSPACE = 0xE680
CLASSIC_WORK_END = 0xFB00
CLASSIC_THINK_VARS = 0xB5D8
CLASSIC_RELAC_AT = 0x343A  # 40 B for the host before it: its own code cannot run at 0x3D00..0x3DFF
CLASSIC_RELAC_SIZE = 2388
CLASSIC_RELAC_MAX = 868
CLASSIC = {
    "DIVMMC_GAME_SP": CLASSIC_THINK_VARS + 2,
    "XBASE_END": 0x9000 + CLASSIC_HIGH,
    "WORK": 0x3800,
    "ARENA": 0xAA00,
    "EXT": 0x3000,
    "RMARK": 0x5B00,
    "MARK": 0x3E00,
    "TT": 0xEB00,
    "EV_W": CLASSIC_WORKSPACE,
    "EV_B1": 0x6500,
    "EV_B2": 0x3F00,
    "XRAM": 0xE800,
    "RELAC_BANK13": CLASSIC_RELAC_AT,
    "er_mg": CLASSIC_RELAC_AT,
    "er_eg": CLASSIC_RELAC_AT + 868,
    "er_fin": CLASSIC_RELAC_AT + 868 + 760,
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
CLASSIC_THINK_AT = 0xB200
CLASSIC_WINDOW_END = 0xB600

SPXN_WORKSPACE = 0xE300
SPXN_RELAC_SIZE = CLASSIC_RELAC_SIZE
SPXN_RELAC_AT = 0x2000 - SPXN_RELAC_SIZE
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
SPXN_PAGE_SIZE = 4096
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
    "ARENA": 0xB000,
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
    "P_NN32_CACHE": 1,
    "P_NN32_MARGIN": 50,
    "P_VP": 46,
    "P_VN": 140,
    "P_VB": 145,
    "P_VR": 203,
    "P_VQ": 247,
    "P_RAZOR": 15,
    "P_FUT2": 27,
    "P_LMRRATE": 121,
    "P_LMRDMAX": 12,
    "P_LMR2M": 13,
    "P_LMR2D": 4,
    "P_ASP": 7,
    "P_NULL": 4,
    "P_NULLR": 3,
    "P_STAT_CAP": 4,
}
THINK_AT = 0x4000
CLASSIC_SIZE, NEXT_SIZE, SPECTRANEXT_SIZE = 8192 + CLASSIC_HIGH, 32768, 21504


def parse_map(path: Path) -> dict[str, int]:
    """Parse z88dk-z80asm symbol map entries."""
    symbols: dict[str, int] = {}
    pattern = re.compile(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)\s+;")
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = pattern.match(line)
            if match:
                symbols[match.group(1)] = int(match.group(2), 16)
    return symbols


def map_symbols(text: bytes) -> dict[str, int]:
    with tempfile.TemporaryDirectory(prefix="cx_map_") as tmp:
        path = Path(tmp) / "engine.map"
        path.write_bytes(text)
        return parse_map(path)


def replace_if_changed(path: Path, data: bytes) -> bool:
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    return True


def _run_z80asm(
    entry_src: str, assembler: str = "z88dk-z80asm", *, book_data: bytes | None = None
) -> tuple[bytes, bytes]:
    with tempfile.TemporaryDirectory(prefix="cx_") as tmp:
        folder = Path(tmp)
        (folder / "engine.asm").write_text(entry_src, encoding="ascii")
        if book_data is not None:
            (folder / "book.bin").write_bytes(book_data)
        subprocess.run(
            [assembler, "-b", "-m", f"-I={ROOT}", f"-I={folder}", "engine.asm"],
            cwd=folder,
            check=True,
        )
        return (folder / "engine.bin").read_bytes(), (folder / "engine.map").read_bytes()


def assemble_shatranj(
    addresses: dict[str, int] = REFERENCE,
    assembler: str = "z88dk-z80asm",
    *,
    candidate: bool = False,
    extra_asm: str = "",
) -> tuple[bytes, bytes]:
    options = {
        "P_EVA": 1,
        "P_TT": 1,
        "TT_N": 512,
        "P_REP": 1,
        "P_FUT": 4,
        "P_FUTDROP": 1,
        "P_PASO": 0,
    } | addresses
    entry = (
        "ORG 0x2000\n"
        + "".join(f"{name} EQU {value}\n" for name, value in options.items())
        + extra_asm
        + 'INCLUDE "targets/shatranj/layout.asm"\n'
    )
    image, symbols = _run_z80asm(entry, assembler)
    if addresses is REFERENCE:
        digest = hashlib.sha256(image).hexdigest()
        if len(image) != LOW + HIGH:
            raise ValueError(f"CX reference layout changed: {len(image)} bytes")
        if not candidate and digest != EXPECTED_REF_SHA256:
            raise ValueError(
                f"CX reference SHA-256 mismatch: got {digest}, expected {EXPECTED_REF_SHA256}"
            )
    return image, symbols


def relac_blob(origin: int, assembler: str = "z88dk-z80asm") -> tuple[bytes, dict[str, int]]:
    with tempfile.TemporaryDirectory(prefix="cx_relac_") as tmp:
        folder = Path(tmp)
        (folder / "relac.asm").write_text(
            f'ORG {origin:#x}\nINCLUDE "src/eval/tables_relac.inc"\ner_end:\n',
            encoding="ascii",
        )
        subprocess.run(
            [assembler, "-b", "-m", f"-I={ROOT}", "relac.asm"],
            cwd=folder,
            check=True,
        )
        return (folder / "relac.bin").read_bytes(), parse_map(folder / "relac.map")


@functools.lru_cache(maxsize=2)
def classic_relac(assembler: str = "z88dk-z80asm") -> tuple[bytes, dict[str, int]]:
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
        raise ValueError(
            f"CX Classic relac layout changed: {len(blob)} B, {mg:#x}/{eg:#x}/{fin:#x}/{end:#x}"
        )
    return blob, symbols


@functools.lru_cache(maxsize=2)
def spxn_relac(assembler: str = "z88dk-z80asm") -> tuple[bytes, dict[str, int]]:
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
        raise ValueError(
            f"CX SpectraNext relac layout changed: {len(blob)} B, {mg:#x}/{eg:#x}/{fin:#x}/{end:#x}"
        )
    return blob, symbols


def shatranj_classic(assembler: str = "z88dk-z80asm") -> tuple[bytes, bytes]:
    classic_relac(assembler)
    image, text = assemble_shatranj(CLASSIC, assembler)
    return pack_classic(image), text


# Classic with a net: divMMC banks 5..8 hold the net that the host picks for the root, and 9..10 its scores (src/accel/classic_nnc).
CLASSIC_NET = CLASSIC | {
    "P_NNC": 1,
    "NNC_NETS": 1,
    "NNC_WIDE": 4,
    # Tuned with the nets by lab/rivals/spsan.py; the engine's defaults are Classic's own.
    "P_FRAMES": 511,
    "P_RAZOR": 17,
    "P_STAT1": 6,
    "P_STAT2": 18,
    "P_LMRFROM": 9,
    "P_LMRRATE": 126,
    "P_LMP1": 16,
    "P_LMP2": 18,
    "P_LMPRATE": 159,
    "P_ASP": 6,
    "P_VP": 32,
    "P_VN": 96,
    "P_VB": 117,
    "P_VR": 151,
    "P_VQ": 241,
    "P_NNC_HI": 55,
    "P_NNC_LO": 57,
    "P_FUT1": 38,
    "P_FUT2": 32,
    "P_FUT3": 9,
}
CLASSIC_NET_CODE = ((0x38B0, 0x50), (0x3990, 0x70), (0x3A90, 0x70), (0x3B80, 0x78), (0x3E80, 0x80), (0x3F80, 0x80))  # nnc_bank.inc, in each bank; never 0x3D00..0x3DFF, where a fetch maps the divMMC
CLASSIC_NET_BANK, CLASSIC_NET_BANKS, CLASSIC_NET_SETS = 5, 4, 6
CLASSIC_NET_VALID_SETS = (6, 7, 8)
CLASSIC_NET_LAYOUTS = ("auto", "6", "7-lt8", "7-split", "8")
CLASSIC_NET_FILE = ROOT / "src/accel/classic_nnc/nets.bin"
CLASSIC_NET_MARK = b"NNC8"  # at NNC_INFO; nets.bin has another, because it lacks the code. New mark, here and in the hosts, if nnc_bank.inc or its layout changes
# Canonical CX1.2 host profile (0 B engine delta, 6 QAT nets intact): 7-slot phase clock
# (0..5 = nets 0..5, 6 = <8 pieces without net) + P_STREAK=4, P_DROP=9 + SPSA per-phase search/NNC margins.
CLASSIC_NET_CX12_PLAN = (400, 510, 750, 735, 640, 490, 325)
CLASSIC_NET_CX12_PARAMS = {
    "P_STREAK": 4,
    "P_DROP": 9,
    "P_RAZOR@0": 20, "P_LMP1@0": 17, "P_LMPRATE@0": 162, "P_NNC_HI@0": 46, "P_NNC_LO@0": 64, "FUT1@0": 37,
    "P_STAT1@0": 6, "P_STAT2@0": 18, "FUT3@0": 9, "P_LMRFROM@0": 8, "P_LMP2@0": 17, "P_ASP@0": 5,
    "P_RAZOR@1": 14, "P_LMRRATE@1": 129, "P_LMP1@1": 14, "P_LMPRATE@1": 156, "FUT1@1": 35, "FUT2@1": 30,
    "P_NNC_HI@1": 53, "P_NNC_LO@1": 69, "P_STAT1@1": 5, "P_STAT2@1": 17, "FUT3@1": 9, "P_LMRFROM@1": 8, "P_LMP2@1": 17, "P_ASP@1": 5,
    "P_RAZOR@2": 18, "P_LMRRATE@2": 119, "P_LMP1@2": 18, "P_LMPRATE@2": 157, "P_NNC_HI@2": 56, "P_NNC_LO@2": 67, "FUT1@2": 42, "FUT2@2": 31,
    "P_STAT1@2": 6, "P_STAT2@2": 18, "FUT3@2": 9, "P_LMRFROM@2": 8, "P_LMP2@2": 17, "P_ASP@2": 5,
    "P_LMRRATE@3": 121, "P_LMP1@3": 15, "P_NNC_HI@3": 48, "P_NNC_LO@3": 49,
    "P_STAT1@3": 5, "P_STAT2@3": 17, "FUT3@3": 9, "P_LMRFROM@3": 8, "P_LMP2@3": 17, "P_ASP@3": 5,
    "P_RAZOR@4": 15, "P_LMRRATE@4": 123, "P_LMP1@4": 17, "P_LMPRATE@4": 160, "P_NNC_HI@4": 53, "P_NNC_LO@4": 62, "FUT1@4": 36, "FUT2@4": 29,
    "P_STAT1@4": 6, "P_STAT2@4": 13, "FUT3@4": 10, "P_LMRFROM@4": 11, "P_LMP2@4": 15, "P_ASP@4": 6,
    "P_RAZOR@5": 16, "P_LMRRATE@5": 127, "P_LMP1@5": 18, "P_LMPRATE@5": 155, "P_NNC_HI@5": 66, "P_NNC_LO@5": 57, "FUT1@5": 31, "FUT2@5": 25,
    "P_STAT1@5": 6, "P_STAT2@5": 13, "FUT3@5": 10, "P_LMRFROM@5": 11, "P_LMP2@5": 15, "P_ASP@5": 6,
    "P_STAT1@6": 7, "P_STAT2@6": 19, "FUT3@6": 8, "P_LMRFROM@6": 8, "P_LMP2@6": 19, "P_ASP@6": 5,
}
SPXN_NET_BASE = 0x10  # Option S1: Page A (0x1000..0x1FFF) + Page B (0x2000..0x2FFF)
SPXN_NET_RAM = 0xAF00  # Spectranext EVAL tail (0xAF00..0xAFFF) for NNC_RAM/nnc_hit/NNC_STACK
SPXN_NET_HIT_BASE = 0xAF20  # Leaves 210 B of NNC_STACK headroom (0xAF2E..0xB000) for SETPAGEA/B + IM2 ISR
SPXN_NET_MARK = b"NNS8"  # at NNC_INFO (0x2890..0x2893); bytes +2..+3 = b"S8" (0x3853)
SPXN_NET_MARK_WORD = struct.unpack("<H", SPXN_NET_MARK[2:4])[0]
SPXN_IM2_NET = b"\x6e" * 257  # main-RAM IM2 trampoline at 0x6E6E (outside Page B net/cache window)
SPXN_WIN_B = SPXN_WIN_A + 1  # 0xFB27
SPXN_NET_CUR = SPXN_WIN_B + 1  # 0xFB28
SPXN_ENG_P0 = SPXN_NET_CUR + 1  # 0xFB29
SPXN_ENG_P1 = SPXN_ENG_P0 + 1  # 0xFB2A
SPXN_NET_PAGES = SPXN_ENG_P1 + 1  # 0xFB2B..0xFB33 (8 net pages + 1 4 KiB cache Page B)
SPXN_NET_WORK_END = SPXN_NET_PAGES + 9  # 0xFB34

SPECTRANEXT_NET = SPECTRANEXT | {
    "SPXN_NET_HAL": 1,
    "SPXN_VECTORS": SPXN_VECTORS,
    "SPXN_WIN_B": SPXN_WIN_B,
    "SPXN_NET_CUR": SPXN_NET_CUR,
    "SPXN_ENG_P0": SPXN_ENG_P0,
    "SPXN_ENG_P1": SPXN_ENG_P1,
    "SPXN_NET_PAGES": SPXN_NET_PAGES,
    "P_NNC": 1,
    "NNC_NETS": 1,
    "NNC_WIDE": 4,
    "NNC_CACHE": 1,
    "NNC_CACHE_4K": 1,
    "NNC_BASE": SPXN_NET_BASE,
    "NNC_AVOID_TRAP": 0,
    "NNC_BANK": 1,
    "NNC_SLOT_BASE": 1,
    "NNC_CACHE_FIRST": 5,
    "NNC_MARK": SPXN_NET_MARK_WORD,
    "NNC_RAM": SPXN_NET_RAM,
    "NNC_HIT_BASE": SPXN_NET_HIT_BASE,
    "NNC_STACK": 0xB000,
    "NNC_STAGE": SPECTRANEXT["TT"],
    # Same tuned search defaults as CLASSIC_NET (row 7 fallback).
    "P_FRAMES": 511,
    "P_RAZOR": 17,
    "P_STAT1": 6,
    "P_STAT2": 18,
    "P_LMRFROM": 9,
    "P_LMRRATE": 126,
    "P_LMP1": 16,
    "P_LMP2": 18,
    "P_LMPRATE": 159,
    "P_ASP": 6,
    "P_VP": 32,
    "P_VN": 96,
    "P_VB": 117,
    "P_VR": 151,
    "P_VQ": 241,
    "P_NNC_HI": 55,
    "P_NNC_LO": 57,
    "P_FUT1": 38,
    "P_FUT2": 32,
    "P_FUT3": 9,
}


def shatranj_classic_net(assembler: str = "z88dk-z80asm") -> tuple[bytes, bytes, bytes]:
    """The image, the banks of the six nets one after the other, and the symbols."""
    classic_relac(assembler)
    image, text = assemble_shatranj(CLASSIC_NET, assembler)
    size = sum(length for _, length in CLASSIC_NET_CODE)
    return pack_classic(image[:-size]), net_banks(CLASSIC_NET_FILE.read_bytes(), image[-size:]), text


def resolve_net_layout(n_sets: int, net_layout: str | None = "auto") -> str:
    """Validate and resolve Classic net layout name for `n_sets` nets."""
    layout = "auto" if not net_layout else net_layout
    if layout == "auto":
        if n_sets in (1, 3, 4, 6):
            return str(n_sets)
        if n_sets == 8:
            return "8"
        if n_sets == 7:
            raise ValueError(
                "Ambiguous 7-net payload (224 KiB): specify net_layout='7-lt8' or '7-split'"
            )
        raise ValueError(f"Unsupported Classic net count: {n_sets}")
    expected = {"1": 1, "3": 3, "4": 4, "6": 6, "7-lt8": 7, "7-split": 7, "8": 8}.get(layout)
    if expected is None:
        raise ValueError(f"Unknown net_layout {layout!r}; expected one of {CLASSIC_NET_LAYOUTS}")
    if n_sets != expected:
        raise ValueError(f"net_layout={layout!r} requires {expected} nets, got {n_sets}")
    return layout


def position_phase_info(position: bytes) -> tuple[int, bool, bool]:
    """Return (total_pieces, has_queen, bare_king) from a 67-byte CX snapshot."""
    text = bytes(position[:64])
    w_pcs = sum(map(text.count, b"PNBRQK"))
    b_pcs = sum(map(text.count, b"pnbrqk"))
    return w_pcs + b_pcs, (b"Q" in text or b"q" in text), (w_pcs <= 1 or b_pcs <= 1)


def select_net(position: bytes, n_sets: int, net_layout: str | None = "auto") -> int:
    """Return 0-based net index in `nets.bin` / `net_sets` for `position`.

    Layouts:
      - "6":       0=8..16+Q, 1=8..16noQ, 2=17..24+Q, 3=17..24noQ, 4=25..28, 5=29..32
      - "7-lt8":   0..5 as "6", 6=<8 (4..7 2-sided; bare-king guarded OFF by host)
      - "7-split": 0=8..16+Q, 1=12..16noQ, 2=17..24+Q, 3=17..24noQ, 4=25..28, 5=29..32, 6=8..11noQ
      - "8":       0=8..16+Q, 1=12..16noQ, 2=17..24+Q, 3=17..24noQ, 4=25..28, 5=29..32, 6=<8, 7=8..11noQ
    """
    layout = resolve_net_layout(n_sets, net_layout)
    if layout == "1":
        return 0
    count, has_q, _ = position_phase_info(position)
    if layout in ("3", "4"):
        return (count > 16) + (count > 24) + (layout == "4" and count > 28)
    if layout == "6":
        if count <= 24:
            return 2 * (count > 16) + (not has_q)
        return 4 + (count > 28)
    if layout == "7-lt8":
        if count < 8:
            return 6
        if count <= 24:
            return 2 * (count > 16) + (not has_q)
        return 4 + (count > 28)
    if layout == "7-split":
        if count <= 16:
            if has_q:
                return 0
            return 6 if 8 <= count <= 11 else 1
        if count <= 24:
            return 2 + (not has_q)
        return 4 + (count > 28)
    # layout == "8"
    if count < 8:
        return 6
    if count <= 16:
        if has_q:
            return 0
        return 7 if count <= 11 else 1
    if count <= 24:
        return 2 + (not has_q)
    return 4 + (count > 28)


def select_host_slot(position: bytes, n_slots: int) -> int:
    """Return canonical 0-based host slot index for `plan` / `PARAM@K` overlays.

    Canonical slots (invariant across 6, 7-lt8, 7-split, and 8 net payloads):
      - n_slots == 6: 0=<=16+Q, 1=<=16noQ, 2=17..24+Q, 3=17..24noQ, 4=25..28, 5=29..32
      - n_slots == 7: 0..5 as above, 6=<8
      - n_slots == 8: 0=8..16+Q, 1=12..16noQ, 2=17..24+Q, 3=17..24noQ, 4=25..28, 5=29..32, 6=<8, 7=8..11noQ
    """
    count, has_q, _ = position_phase_info(position)
    if n_slots <= 1:
        return 0
    if n_slots in (3, 4):
        return (count > 16) + (count > 24) + (n_slots == 4 and count > 28)
    if n_slots == 6:
        if count <= 24:
            return 2 * (count > 16) + (not has_q)
        return 4 + (count > 28)
    if n_slots == 7:
        if count < 8:
            return 6
        if count <= 24:
            return 2 * (count > 16) + (not has_q)
        return 4 + (count > 28)
    if n_slots == 8:
        if count < 8:
            return 6
        if count <= 16:
            if has_q:
                return 0
            return 7 if count <= 11 else 1
        if count <= 24:
            return 2 + (not has_q)
        return 4 + (count > 28)
    raise ValueError(f"Unsupported host slot count: {n_slots}")


def _normalize_net_mark(mark: bytes) -> bytes:
    if len(mark) == 2:
        mark = b"NN" + mark
    if len(mark) != 4:
        raise ValueError(f"CX net mark must be 2 or 4 bytes, got {mark!r}")
    return mark


def net_banks(nets: bytes, code: bytes) -> bytes:
    """Turn the weights of nets.bin (6, 7 or 8 nets) into the banks of the engine: put in the inner loops and the mark it looks for."""
    return _pack_net_banks(nets, code, base_page=0x20, mark=CLASSIC_NET_MARK)


def net_banks_spxn(
    nets: bytes,
    code: bytes,
    *,
    base_page: int = SPXN_NET_BASE,
    mark: bytes | None = None,
) -> bytes:
    """Relocate nets.bin (6, 7 or 8 nets) to Spectranext Option S1 (NNC_BASE=0x10, 0x1000..0x2FFF).

    Each 32 KiB net (4 logical 8 KiB banks) splits cleanly into 8 contiguous 4 KiB cartridge SRAM pages
    mapped in pairs (Page A = 0x1000..0x1FFF, Page B = 0x2000..0x2FFF). Weight-page tables at
    NNC_LOW+256/+512 (24 bytes/bank) are relocated by (base_page - 0x20) and `code` (assembled with
    NNC_BASE=base_page, NNC_AVOID_TRAP=0) is injected at the matching bank offsets.
    Defaults to mark=b"NNS8" ("S8" at 0x2892) for Spectranext (base_page!=0x20) and b"NNC8" for 0x20.
    """
    resolved_mark = (
        (CLASSIC_NET_MARK if base_page == 0x20 else SPXN_NET_MARK)
        if mark is None
        else _normalize_net_mark(mark)
    )
    return _pack_net_banks(nets, code, base_page=base_page, mark=resolved_mark)


def spxn_net_pages(banks: bytes, *, mark: bytes | None = None) -> list[bytes]:
    """Split relocated Spectranext net banks into contiguous 4 KiB cartridge SRAM pages (8 pages/net)."""
    if len(banks) % SPXN_PAGE_SIZE:
        raise ValueError(f"Spectranext net banks must be a multiple of {SPXN_PAGE_SIZE} B, got {len(banks)}")
    if mark is not None:
        expected = _normalize_net_mark(mark)
        if len(banks) % 8192:
            raise ValueError(f"Spectranext net banks must be a multiple of 8192 B to verify mark, got {len(banks)}")
        for at in range(0, len(banks), 8192):
            got = banks[at + 0x1890 : at + 0x1894]
            if got != expected:
                raise ValueError(f"Spectranext net bank at {at:#x}: expected mark {expected!r}, got {got!r}")
    return [banks[at : at + SPXN_PAGE_SIZE] for at in range(0, len(banks), SPXN_PAGE_SIZE)]


def assemble_nnc_bank_code(
    *,
    base_page: int = SPXN_NET_BASE,
    avoid_trap: int = 0,
    nnc_ram: int = SPXN_NET_RAM,
    nnc_cache: int = 1,
    assembler: str = "z88dk-z80asm",
) -> tuple[bytes, dict[str, int]]:
    """Assemble the 680 B inner-loop payload (nnc_bank.inc) for a given window base and NNC_RAM."""
    nnc_pt = base_page + 0x18
    nnc_acc = nnc_pt + 4
    nnc_low = nnc_pt * 256 + 0x80
    nnc_info = nnc_low + 16
    nnc_bias = nnc_info + 4
    nnc_pars = 19
    nnc_mirror = nnc_bias + 8 + nnc_pars
    nnc_crc = base_page * 256 + 0x1DFA
    nnc_par = nnc_ram + (4 if nnc_cache == 1 else 3)
    src = (
        f"NNC_BASE EQU {base_page:#x}\n"
        f"NNC_AVOID_TRAP EQU {int(bool(avoid_trap))}\n"
        f"NNC_CACHE EQU {nnc_cache}\n"
        f"NNC_PT EQU {nnc_pt:#x}\n"
        f"NNC_ACC EQU {nnc_acc:#x}\n"
        f"NNC_LOW EQU {nnc_low:#x}\n"
        f"NNC_BIAS EQU {nnc_bias:#x}\n"
        f"NNC_PARS EQU {nnc_pars}\n"
        f"NNC_MIRROR EQU {nnc_mirror:#x}\n"
        f"NNC_CRC EQU {nnc_crc:#x}\n"
        f"nnc_ok EQU {nnc_ram:#x}\n"
        f"nnc_par EQU {nnc_par:#x}\n"
        "S_COLOR EQU 0\n"
        "S_KING EQU 1\n"
        "S_THEIR EQU 2\n"
        'INCLUDE "src/accel/classic_nnc/nnc_bank.inc"\n'
    )
    code, sym_bytes = _run_z80asm(src, assembler)
    expected = sum(size for _, size in CLASSIC_NET_CODE)
    if len(code) != expected:
        raise ValueError(f"nnc_bank.inc size mismatch: got {len(code)} B, expected {expected} B")
    return code, map_symbols(sym_bytes)


def _pack_net_banks(
    nets: bytes,
    code: bytes,
    *,
    base_page: int,
    mark: bytes = CLASSIC_NET_MARK,
) -> bytes:
    mark = _normalize_net_mark(mark)
    if not (0 <= base_page <= 0x20) or (base_page & 0x0F):
        raise ValueError(f"CX Classic net: unsupported base_page {base_page:#x}")
    expected_code = sum(size for _, size in CLASSIC_NET_CODE)
    if len(code) != expected_code:
        raise ValueError(f"CX Classic net: code size {len(code)} != {expected_code}")
    net_bytes = 8192 * CLASSIC_NET_BANKS
    if len(nets) % net_bytes or (len(nets) // net_bytes) not in CLASSIC_NET_VALID_SETS:
        raise ValueError(f"CX Classic net: {len(nets)} bytes")
    delta = base_page - 0x20
    banks = bytearray(nets)
    for at in range(0, len(banks), 8192):
        number = CLASSIC_NET_BANK + at // 8192 % CLASSIC_NET_BANKS
        if banks[at + 0x1890 : at + 0x1894] != b"NNCW" or banks[at + 0x1DF9] != number:
            raise ValueError(f"CX Classic net: bad bank {number}")
        banks[at + 0x1890 : at + 0x1894] = mark
        if delta:
            for i in range(0x1982, 0x198E):
                v = banks[at + i]
                if v not in (0x20, 0x28):
                    raise ValueError(f"CX Classic net: bad owner weight page {v:#x} at {at + i:#x}")
                banks[at + i] = v + delta
            for i in range(0x1A82, 0x1A8E):
                v = banks[at + i]
                if v not in (0x28, 0x30):
                    raise ValueError(f"CX Classic net: bad rival weight page {v:#x} at {at + i:#x}")
                banks[at + i] = v + delta
        done = 0
        for address, size in CLASSIC_NET_CODE:
            banks[at + address - 0x2000 : at + address - 0x2000 + size] = code[done : done + size]
            done += size
    n_sets = len(banks) // net_bytes
    seen_stamps: dict[int, bytes] = {}
    for k in range(n_sets):
        chunk = bytes(banks[k * net_bytes : (k + 1) * net_bytes])
        crc = struct.unpack_from("<H", chunk, (CLASSIC_NET_BANKS - 1) * 8192 + 0x1DFA)[0]
        for m in (0x7000, 0x7007, 0x7700, 0x7707):
            stamp = (crc + m) & 0xFFFF
            prev = seen_stamps.get(stamp)
            if prev is not None and prev != chunk:
                raise ValueError(f"CX Classic net {k}: cache stamp collision ({stamp:#06x})")
            seen_stamps[stamp] = chunk
    return bytes(banks)


def net_sets(nets: bytes) -> bytes:
    """The nets as the emulators take them: six banks each, 5..10, those of the cache empty."""
    banks = [nets[at : at + 8192] for at in range(0, len(nets), 8192)]
    first = [i for i, bank in enumerate(banks) if bank[0x1DF9] == CLASSIC_NET_BANK]
    if not first:
        return bytes(49152)
    size = first[1] if len(first) > 1 else len(banks)
    if len(banks) != len(first) * size or any(first[k] != k * size for k in range(len(first))):
        raise ValueError(f"CX Classic net_sets: irregular bank layout (total={len(banks)}, first={first})")
    return b"".join(b"".join(banks[i : i + size]).ljust(49152, b"\0") for i in range(0, len(banks), size))


def pack_classic(image: bytes) -> bytes:
    if len(image) != LOW + CLASSIC_HIGH:
        raise ValueError("CX Classic layout changed")
    low = bytearray(image[:LOW].ljust(8192, b"\0"))
    low[0x1DF9] = 14
    return bytes(low) + image[LOW:]


def shatranj_next(assembler: str = "z88dk-z80asm") -> tuple[bytes, bytes]:
    image, text = assemble_shatranj(NEXT, assembler)
    return pack_next(image, map_symbols(text)), text


def pack_next(image: bytes, symbols: dict[str, int]) -> bytes:
    evaluation = symbols["ce_eval_end"] - symbols["EVAL"]
    rows = symbols["ce_rows_end"] - symbols["ROWS"]
    fast = symbols["ce_fast_end"] - symbols["FAST_SEARCH"]
    high = symbols["cx_end"] - 0x9000
    if len(image) != 5248 + evaluation + rows + fast + NEXT_HIGH:
        raise ValueError("CX Next layout changed")
    if symbols["ce_eval_end"] > symbols["ROWS"] or symbols["ce_rows_end"] > 0x7800:
        raise ValueError("CX Next page 89 EVAL/ROWS overflow")
    if symbols["ce_fast_end"] > symbols["WORK"] or high > NEXT_HIGH:
        raise ValueError("CX Next page 14 or page 90/91 overflow")
    pos = 5248
    eval_bin = image[pos : pos + evaluation]
    pos += evaluation
    rows_bin = image[pos : pos + rows]
    pos += rows
    fast_bin = image[pos : pos + fast]
    high_bin = image[-NEXT_HIGH:]
    page88 = bytearray(8192)
    page88[:5248] = image[:5248]
    page88[symbols["FAST_SEARCH"] - 0x2000 : symbols["FAST_SEARCH"] - 0x2000 + fast] = fast_bin
    page89 = bytearray(8192)
    page89[symbols["EVAL"] - 0x6000 : symbols["EVAL"] - 0x6000 + evaluation] = eval_bin
    page89[symbols["ROWS"] - 0x6000 : symbols["ROWS"] - 0x6000 + rows] = rows_bin
    page89[0x1E00:0x1F01] = IM2
    return bytes(page88) + bytes(page89) + bytes(4096) + high_bin.ljust(12288, b"\0")


def shatranj_spectranext(assembler: str = "z88dk-z80asm") -> tuple[bytes, bytes]:
    relac_bin, _ = spxn_relac(assembler)
    image, text = assemble_shatranj(SPECTRANEXT, assembler)
    symbols = map_symbols(text)
    evaluation = symbols["ce_eval_end"] - SPECTRANEXT["EVAL"]
    rows = symbols["ce_rows_end"] - SPECTRANEXT["ROWS"]
    if len(image) != 5248 + evaluation + rows + SPXN_HIGH:
        raise ValueError("CX SpectraNext layout changed")
    if symbols["ce_eval_end"] > 0xB000 or rows > 1020:
        raise ValueError("CX SpectraNext data does not fit")
    core, extension = image[:4096], image[4096:5248]
    code, data = image[5248:][:evaluation], image[5248 + evaluation :][:rows]
    top = bytearray(8192)
    top[:SPXN_HIGH] = image[-SPXN_HIGH:]
    for name in ("ev_rel_page_op", "ev_rel_p1_op"):
        addr = symbols[name] + 1
        if not (0x9001 <= addr < 0x9000 + SPXN_HIGH):
            raise ValueError(f"{name} at {addr:#x} is outside CX XBASE")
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
        + bytes(SPXN_PAGE_SIZE)
        + data.ljust(1024, b"\0")
    ), text


def _spxn_net_patch_sites(symbols: dict[str, int]) -> dict[str, int]:
    """Return all 20 CX1.2 SPSA patch-site immediate addresses for shatranj-spectranext-net."""
    return {
        "spxn_patch_streak": symbols["cx_clk_unc"] + 5,
        "spxn_patch_drop": symbols["cx_clk_drop"] + 1,
        "spxn_patch_lmrrate_lo": symbols["cx_lmr_rate"] + 1,
        "spxn_patch_lmrrate_hi": symbols["cx_lmr_rate_v"] + 1,
        "spxn_patch_lmp1_a": symbols["cx_lmp1_a"] + 1,
        "spxn_patch_lmp1_b": symbols["cx_lmp1_b"] + 1,
        "spxn_patch_lmprate": symbols["cx_lmprate"] + 1,
        "spxn_patch_razor": symbols["cx_razor_v"] + 1,
        "spxn_patch_fut1": symbols["cx_futk"] + 1,
        "spxn_patch_fut2": symbols["cx_futk"] + 2,
        "spxn_patch_fut3": symbols["cx_futk"] + 3,
        "spxn_patch_nnc_hi": symbols["nnc_skip"] - 3,
        "spxn_patch_nnc_lo": symbols["nnc_eval"] - 3,
        "spxn_patch_stat1": symbols["cx_stat1"] + 1,
        "spxn_patch_stat2": symbols["cx_stat2"] + 1,
        "spxn_patch_lmrfrom_lo": symbols["cx_lmr_from"] + 1,
        "spxn_patch_lmrfrom_hi": symbols["cx_lmr_from_v"] + 1,
        "spxn_patch_lmp2": symbols["cx_lmp2"] + 1,
        "spxn_patch_asp_lo": symbols["cx_asp_lo"] + 1,
        "spxn_patch_asp_hi": symbols["cx_asp_hi"] + 1,
    }


def shatranj_spectranext_net(assembler: str = "z88dk-z80asm") -> tuple[bytes, bytes, bytes]:
    """The 21,504 B Spectranext-Net image (4 KiB Page-B cache, IM2->0x6E6E), the 6 relocated S8 nets, and symbols."""
    relac_bin, _ = spxn_relac(assembler)
    image, text = assemble_shatranj(SPECTRANEXT_NET, assembler)
    symbols = map_symbols(text)
    code_size = sum(length for _, length in CLASSIC_NET_CODE)
    body, bank_code = image[:-code_size], image[-code_size:]
    evaluation = symbols["ce_eval_end"] - SPECTRANEXT_NET["EVAL"]
    rows = symbols["ce_rows_end"] - SPECTRANEXT_NET["ROWS"]
    if len(body) != 5248 + evaluation + rows + SPXN_HIGH:
        raise ValueError("CX SpectraNext-Net layout changed")
    if symbols["ce_eval_end"] > SPXN_NET_RAM or rows > 1020:
        raise ValueError("CX SpectraNext-Net EVAL/ROWS does not fit")
    core, extension = body[:4096], body[4096:5248]
    if core[0x0892:0x0894] in (b"C8", b"S8"):
        raise ValueError(f"Engine Page 0 at 0x2892 collides with net mark: {core[0x0892:0x0894]!r}")
    code, data = body[5248:][:evaluation], body[5248 + evaluation :][:rows]
    top = bytearray(8192)
    top[:SPXN_HIGH] = body[-SPXN_HIGH:]
    for name in ("ev_rel_page_op", "ev_rel_p1_op"):
        addr = symbols[name] + 1
        if not (0x9001 <= addr < 0x9000 + SPXN_HIGH):
            raise ValueError(f"{name} at {addr:#x} is outside CX XBASE")
        if top[addr - 0x9000 - 1] != 0x3E:
            raise ValueError(f"{name} at {addr:#x} does not follow LD A,n")
    # Verify every exported CX1.2 SPSA patch site matches its expected opcode and row-7 default byte.
    sites = _spxn_net_patch_sites(symbols)
    checks = (
        ("spxn_patch_streak", 0xFE, 5),
        ("spxn_patch_drop", 0x11, 11),
        ("spxn_patch_lmrrate_lo", 0xFE, SPECTRANEXT_NET["P_LMRRATE"]),
        ("spxn_patch_lmrrate_hi", 0xFE, SPECTRANEXT_NET["P_LMRRATE"]),
        ("spxn_patch_lmp1_a", 0xFE, SPECTRANEXT_NET["P_LMP1"]),
        ("spxn_patch_lmp1_b", 0xFE, SPECTRANEXT_NET["P_LMP1"]),
        ("spxn_patch_lmprate", 0xFE, SPECTRANEXT_NET["P_LMPRATE"]),
        ("spxn_patch_razor", 0x11, SPECTRANEXT_NET["P_RAZOR"]),
        ("spxn_patch_fut1", None, SPECTRANEXT_NET["P_FUT1"]),
        ("spxn_patch_fut2", None, SPECTRANEXT_NET["P_FUT2"]),
        ("spxn_patch_fut3", None, SPECTRANEXT_NET["P_FUT3"]),
        ("spxn_patch_nnc_hi", 0xFE, SPECTRANEXT_NET["P_NNC_HI"]),
        ("spxn_patch_nnc_lo", 0xFE, (256 - SPECTRANEXT_NET["P_NNC_LO"]) & 0xFF),
        ("spxn_patch_stat1", 0x3E, SPECTRANEXT_NET["P_STAT1"]),
        ("spxn_patch_stat2", 0x3E, SPECTRANEXT_NET["P_STAT2"]),
        ("spxn_patch_lmrfrom_lo", 0xFE, SPECTRANEXT_NET["P_LMRFROM"]),
        ("spxn_patch_lmrfrom_hi", 0xFE, SPECTRANEXT_NET["P_LMRFROM"] - 1),
        ("spxn_patch_lmp2", 0x3E, SPECTRANEXT_NET["P_LMP2"] - 1),
        ("spxn_patch_asp_lo", 0x11, (-SPECTRANEXT_NET["P_ASP"]) & 0xFF),
        ("spxn_patch_asp_hi", 0x11, (2 * SPECTRANEXT_NET["P_ASP"]) & 0xFF),
    )
    def _peek(addr: int) -> int:
        if 0x2000 <= addr < 0x3000:
            return core[addr - 0x2000]
        if 0x1B80 <= addr < 0x2000:
            return extension[addr - 0x1B80]
        if 0x9000 <= addr < 0x9000 + SPXN_HIGH:
            return top[addr - 0x9000]
        raise ValueError(f"Patch site {addr:#x} outside expected Spectranext-Net regions")
    for name, opcode, expected in checks:
        addr = sites[name]
        if opcode is not None and _peek(addr - 1) != opcode:
            raise ValueError(f"{name} at {addr:#x}: expected opcode {opcode:#x}, got {_peek(addr - 1):#x}")
        if _peek(addr) != expected:
            raise ValueError(f"{name} at {addr:#x}: expected default {expected:#x}, got {_peek(addr):#x}")
    if _peek(symbols["cx_futk"]) != 0 or _peek(symbols["cx_futk"] + 4) != 0:
        raise ValueError("cx_futk sentinel bytes changed")
    if _peek(sites["spxn_patch_asp_lo"] + 1) != (((-SPECTRANEXT_NET["P_ASP"]) >> 8) & 0xFF):
        raise ValueError("spxn_patch_asp_lo high byte mismatch")
    if _peek(sites["spxn_patch_asp_hi"] + 1) != (((2 * SPECTRANEXT_NET["P_ASP"]) >> 8) & 0xFF):
        raise ValueError("spxn_patch_asp_hi high byte mismatch")
    im2_off = (SPXN_VECTORS << 8) - 0x9000
    eval_off = SPXN_EVAL - 0x9000
    top[im2_off : im2_off + 257] = SPXN_IM2_NET
    top[eval_off : eval_off + evaluation] = code
    packed = (
        core
        + relac_bin.ljust(0xB80, b"\0")
        + extension
        + bytes(top)
        + bytes(SPXN_PAGE_SIZE)
        + data.ljust(1024, b"\0")
    )
    banks = net_banks_spxn(CLASSIC_NET_FILE.read_bytes(), bank_code, mark=SPXN_NET_MARK)
    return packed, banks, text


def target_include(symbols: dict[str, int], target: str) -> bytes:
    values = {
        "computer_depth": symbols["P_DEEP"],
        "computer_until": symbols["cpu_until"],
        "computer_noise": symbols["cpu_noise"],
        "computer_keys": symbols["cpu_keys"],
        "computer_pv1": symbols["cx_pv1"],
        "computer_ring": symbols["cx_ring"],
        "COMPUTER_RING_LEN": symbols["cx_ring_end"] - symbols["cx_ring"],
    }
    if target == "shatranj-classic-net":
        values.update({"classic_net_bank": CLASSIC_NET_BANK, "classic_net_banks": CLASSIC_NET_BANKS, "classic_net_sets": CLASSIC_NET_SETS})
    if target in ("shatranj-classic", "shatranj-classic-net"):
        values.update({
            "computer_unmap": symbols["cpu_unmap"],
            "computer_game_sp": symbols["DIVMMC_GAME_SP"],
            "computer_cx_start": symbols["cpu_start"],
            "computer_cx_isr": symbols["cpu_isr"],
            "classic_workspace_base": CLASSIC_WORKSPACE,
            "classic_think_at": CLASSIC_THINK_AT,
            "classic_window_end": CLASSIC_WINDOW_END,
            "classic_think_vars": CLASSIC_THINK_VARS,
            "classic_high_len": CLASSIC_HIGH,
            "classic_image_size": CLASSIC_SIZE,
            "classic_relac_at": CLASSIC_RELAC_AT,
            "classic_relac_size": CLASSIC_RELAC_SIZE,
        })
    elif target in ("shatranj-spectranext", "shatranj-spectranext-net"):
        values.update({
            "computer_cx_start": symbols["cpu_start"],
            "computer_cx_isr": symbols["cpu_isr"],
            "spxn_workspace_base": SPXN_WORKSPACE,
            "spxn_think_vars": SPXN_THINK_VARS,
            "spxn_win_a": SPXN_WIN_A,
            "spxn_work_end": SPXN_NET_WORK_END if target == "shatranj-spectranext-net" else SPXN_WORK_END,
            "spxn_vectors": SPXN_VECTORS,
            "spxn_relac_page": symbols["ev_rel_page_op"] + 1,
            "spxn_relac_p1": symbols["ev_rel_p1_op"] + 1,
            "spxn_relac_at": SPXN_RELAC_AT,
            "spxn_relac_size": SPXN_RELAC_SIZE,
        })
        if target == "shatranj-spectranext-net":
            values.update({
                "spxn_rows_end": symbols["ce_rows_end"],
                "spxn_win_b": SPXN_WIN_B,
                "spxn_net_cur": SPXN_NET_CUR,
                "spxn_eng_p0": SPXN_ENG_P0,
                "spxn_eng_p1": SPXN_ENG_P1,
                "spxn_net_pages": SPXN_NET_PAGES,
                "spxn_net_mark": SPXN_NET_MARK_WORD,
                "spxn_net_banks": CLASSIC_NET_BANKS,
                "spxn_net_sets": CLASSIC_NET_SETS,
            })
            values.update(_spxn_net_patch_sites(symbols))
    return "".join(f"{name} EQU {value:#x}\n" for name, value in values.items()).encode("ascii")


def generic_flat(
    *,
    org: int = 0x4000,
    scratch_base: int | None = None,
    tt_n: int = 512,
    fast_opt: bool = False,
    vectors: bool = False,
    no_di: bool = False,
    book: bool = False,
    book_data: bytes | None = None,
    perft: bool = False,
    clock_addr: int | None = None,
    assembler: str = "z88dk-z80asm",
) -> tuple[bytes, bytes]:
    if not 0 <= org < 0x10000 or (scratch_base is not None and not 0 <= scratch_base < 0x10000):
        raise ValueError("Code and scratch addresses must fit in 64 KiB")
    if clock_addr is not None and not 0 <= clock_addr <= 0xFFFE:
        raise ValueError("CX_CLOCK_ADDR must leave room for a 16-bit counter")
    if org & 255:
        raise ValueError(f"CX_ORG must be 256-byte aligned, got {org:#x}")
    if scratch_base is not None and (scratch_base & 255):
        raise ValueError(f"CX_SCRATCH_BASE must be 256-byte aligned, got {scratch_base:#x}")
    if tt_n != 512:
        raise ValueError(
            f"Non-paged TT currently supports TT_N=512 (4096 B), got {tt_n}"
        )
    if book:
        import pack_opening_book
        if book_data is None:
            rows = pack_opening_book.read_tsv(ROOT / "src" / "book" / "opening_book.tsv")
            book_data, _ = pack_opening_book.pack_rows(rows)
        elif len(book_data) != pack_opening_book.BOOK_SIZE:
            raise ValueError(f"CX opening book must be exactly {pack_opening_book.BOOK_SIZE} bytes")
    opts = {
        "CX_ORG": org,
        "CX_ABI_V1": 1,
        "P_EVA": 1,
        "P_TT": 1,
        "TT_N": tt_n,
        "P_REP": 1,
        "P_FUT": 4,
        "P_FUTDROP": 1,
        "P_PASO": 0,
        "P_PERFT": 1 if perft else 0,
        "P_BOOK": 1 if book else 0,
        "CX_HAL_VECTORS": 1 if vectors else 0,
        "CX_HAL_NO_DI": 1 if no_di else 0,
        "CX_FAST_OPT": 1 if fast_opt else 0,
    }
    if fast_opt:
        opts.update({
            "P_EVA2": 1,
            "P_QCAP": 1,
            "P_FTRY": 1,
            "P_FGEN": 1,
            "P_FQCAP": 1,
            "P_FNODE": 1,
            "P_FTRY2": 1,
            "P_FRAISE": 1,
        })
    if clock_addr is not None:
        opts["CX_CLOCK_ADDR"] = clock_addr

    def assemble(base: int) -> tuple[bytes, bytes]:
        opts["CX_SCRATCH_BASE"] = base
        header = "".join(f"{name} EQU {value}\n" for name, value in opts.items())
        return _run_z80asm(
            header + 'INCLUDE "targets/generic_flat/layout.asm"\n',
            assembler, book_data=book_data if book else None,
        )

    # The sizing pass can overlap scratch. Only the final layout runs on hardware.
    image, symbols = assemble(0xC000 if scratch_base is None else scratch_base)
    code_end = org + len(image)
    base = (code_end + 255) & ~255 if scratch_base is None else scratch_base
    layout = map_symbols(symbols)
    scratch_end = base + layout["CX_SCRATCH_SIZE"]
    if max(code_end, scratch_end) > 0x10000:
        raise ValueError("CX code or scratch exceeds the 64 KiB address space")
    if org < scratch_end and base < code_end:
        raise ValueError("CX code and scratch overlap")
    if clock_addr is not None and clock_addr != layout["cx_clock_val"]:
        if any(lo < clock_addr + 2 and clock_addr < hi for lo, hi in ((org, code_end), (base, scratch_end))):
            raise ValueError("External clock overlaps CX code or scratch")
    if scratch_base is None and base != 0xC000:
        return assemble(base)
    return image, symbols


def memory_map(image: bytes) -> list[tuple[int, bytes]]:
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
        raise ValueError(f"Not a Shatranj CX image: {len(image)} bytes")
    if image[3:6] != b"CE\x02":
        raise ValueError("Bad CE02 interface header")
    return [(address, image[at : at + size]) for address, at, size in spans]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument(
        "--target",
        choices=(
            "shatranj-ref",
            "shatranj-classic",
            "shatranj-classic-net",
            "shatranj-spectranext",
            "shatranj-spectranext-net",
            "shatranj-next",
            "generic-flat",
        ),
        default="shatranj-ref",
    )
    parser.add_argument("--include", type=Path, help="write Shatranj bridge constants")
    parser.add_argument("--relac", type=Path, help="write relac.inc binary (classic/spectranext)")
    parser.add_argument("--net", type=Path, help="write the relocated banks of the six nets (classic-net / spectranext-net)")
    parser.add_argument("--map", type=Path, dest="map_out", help="write symbol map file")
    parser.add_argument("--candidate", action="store_true", help="skip EXPECTED_REF_SHA256 check")
    parser.add_argument("--org", type=lambda s: int(s, 0), default=0x4000)
    parser.add_argument("--scratch", type=lambda s: int(s, 0), default=None)
    parser.add_argument("--tt-n", type=int, default=512)
    parser.add_argument("--fast-opt", action="store_true")
    parser.add_argument("--vectors", action="store_true")
    parser.add_argument("--no-di", action="store_true")
    parser.add_argument("--book", action="store_true")
    parser.add_argument("--perft", action="store_true")
    args = parser.parse_args()

    if args.target == "shatranj-ref":
        image, sym_bytes = assemble_shatranj(candidate=args.candidate)
    elif args.target == "shatranj-classic":
        image, sym_bytes = shatranj_classic()
    elif args.target == "shatranj-classic-net":
        image, banks, sym_bytes = shatranj_classic_net()
    elif args.target == "shatranj-spectranext":
        image, sym_bytes = shatranj_spectranext()
    elif args.target == "shatranj-spectranext-net":
        image, banks, sym_bytes = shatranj_spectranext_net()
    elif args.target == "shatranj-next":
        image, sym_bytes = shatranj_next()
    else:
        image, sym_bytes = generic_flat(
            org=args.org,
            scratch_base=args.scratch,
            tt_n=args.tt_n,
            fast_opt=args.fast_opt,
            vectors=args.vectors,
            no_di=args.no_di,
            book=args.book,
            perft=args.perft,
        )

    if args.output:
        replace_if_changed(args.output, image)
    if args.map_out:
        replace_if_changed(args.map_out, sym_bytes)
    if args.include:
        if args.target not in ("shatranj-classic", "shatranj-classic-net", "shatranj-spectranext", "shatranj-spectranext-net", "shatranj-next"):
            parser.error("--include applies only to shatranj-classic, shatranj-classic-net, shatranj-spectranext, shatranj-spectranext-net, or shatranj-next")
        replace_if_changed(args.include, target_include(map_symbols(sym_bytes), args.target))
    if args.net:
        if args.target not in ("shatranj-classic-net", "shatranj-spectranext-net"):
            parser.error("--net applies only to shatranj-classic-net or shatranj-spectranext-net")
        replace_if_changed(args.net, banks)
    if args.relac:
        if args.target in ("shatranj-classic", "shatranj-classic-net"):
            replace_if_changed(args.relac, classic_relac()[0])
        elif args.target in ("shatranj-spectranext", "shatranj-spectranext-net"):
            replace_if_changed(args.relac, spxn_relac()[0])
        else:
            parser.error("--relac applies only to shatranj-classic, shatranj-classic-net, shatranj-spectranext, or shatranj-spectranext-net")

    print(
        f"{args.target}: {len(image)} bytes, SHA-256 {hashlib.sha256(image).hexdigest()}"
        + (f" -> {args.output}" if args.output else "")
    )


if __name__ == "__main__":
    main()
