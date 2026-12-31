#!/usr/bin/env python3
"""Assemble the ULA 3D board kernel image (asm/ula3d/board3d_kernel.asm).

The kernel reads resident variables directly, so it is assembled after
the resident link with their addresses taken from the linker map (or given
explicitly for tests). Output: a C3D_SIZE-byte image for C3D_ORG.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from gen_assets import classic_checksum, compress_zx0  # noqa: E402
from gen_overlay_defs import parse_map  # noqa: E402
import ula_3d_assets  # noqa: E402
from ula_3d_sheet import escultura_art, isometric_art  # noqa: E402

RESIDENT_SYMBOLS = {
    "C3D_RES_SET": "_netchesszx_piece_set_index",
    "C3D_RES_THEME": "_netchesszx_board_theme_index",
    "C3D_RES_FLIP": "_spectrum_gui_board_flipped",
    "C3D_RES_HINTS_ON": "_netchesszx_movement_hints",
    "C3D_RES_HINTED_ROWS": "_netchesszx_hinted_rows",
}
C3D_SIZE = 8192
CLASSIC_DAT = (ROOT / "asm/esxdos/classic_dat.inc").read_text()
CLASSIC_DAT_OFFSET, CLASSIC_STORED, CLASSIC_DAT_FP_OFFSET = (
    int(re.search(rf"^{name}\s+EQU\s+([0-9]+)", CLASSIC_DAT, re.M).group(1))
    for name in ("C3D_CLASSIC_DAT_OFFSET", "C3D_CLASSIC_STORED", "classic_dat_fp_offset"))
BANK_LAYOUT = (ROOT / "asm/esxdos/classic_bank_layout.inc").read_text()
MENU_COLD_DAT_OFFSET, MENU_COLD_SLOT = (
    int(re.search(rf"^{name}\s+EQU\s+([0-9]+)", BANK_LAYOUT, re.M).group(1))
    for name in ("classic_menu_cold_dat", "classic_menu_cold_slot"))
ULA3D_CONTRACT = (ROOT / "asm/ula3d/board3d_ula_contract.inc").read_text()
C3D_CLASSIC_BANK = int(re.search(r"^C3D_CLASSIC_BANK\s+EQU\s+([0-9]+)", ULA3D_CONTRACT, re.M).group(1))
CLASSIC_NMI_OFFSET = 0x1DF0
CLASSIC_NMI_BANK_OFFSET = 0x1DF9


def resident_key(addresses: dict[str, int]) -> int:
    """Word the image carries and the loader checks: the kernel reads these
    resident addresses directly, so an image from another build must not run."""
    return sum(addresses[key] for key in RESIDENT_SYMBOLS) & 0xFFFF


def resident_addresses(map_path: Path) -> dict[str, int]:
    symbols = parse_map(map_path)
    missing = [name for name in RESIDENT_SYMBOLS.values() if name not in symbols]
    if missing:
        raise SystemExit(f"{map_path}: missing {', '.join(missing)}")
    return {key: symbols[name] for key, name in RESIDENT_SYMBOLS.items()}


def assemble(org: int, addresses: dict[str, int], output: Path,
             assembler: str = "z88dk-z80asm") -> dict[str, int]:
    """Writes the image to output and returns the kernel's symbols."""
    tool = shutil.which(assembler) or assembler
    with tempfile.TemporaryDirectory(prefix="ula3d_") as tmp:
        work = Path(tmp)
        (work / "ula3d_data.asm").write_text(ula_3d_assets.Art().asm(isometric_art(), escultura_art()))
        lines = [f"ORG 0x{org:04x}", f"C3D_ORG EQU 0x{org:04x}"]
        lines += [f"{k} EQU 0x{v:04x}" for k, v in sorted(addresses.items())]
        lines.append(f"C3D_RES_KEY EQU 0x{resident_key(addresses):04x}")
        lines.append('INCLUDE "asm/ula3d/board3d_kernel.asm"')
        (work / "c3d_image.asm").write_text("\n".join(lines) + "\n")
        binary = work / "c3d_image.bin"
        run = subprocess.run(
            [tool, "-b", "-m", f"-I={ROOT}", f"-I={work}", f"-o={binary}",
             str(work / "c3d_image.asm")],
            cwd=work, capture_output=True, text=True,
        )
        if run.returncode:
            raise SystemExit(run.stdout + run.stderr)
        image = binary.read_bytes()
        symbols = parse_map(binary.with_suffix(".map"))
        state_limit = org + (CLASSIC_NMI_OFFSET if org == 0x2000 else 0x1E00)
        if symbols["c3d_state_end"] > state_limit or len(image) > state_limit - org:
            reason = ("the Classic divMMC NMI area 0x3DF0..0x3DFF"
                      if org == 0x2000 else "the shown-state arrays")
            raise SystemExit(f"kernel code, data and state reach {reason}")
        padded = bytearray(image) + bytes(C3D_SIZE - len(image))
        if org == 0x2000:
            padded[CLASSIC_NMI_BANK_OFFSET] = C3D_CLASSIC_BANK
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(bytes(padded))
    if org == 0x2000 and symbols["c3d_code_end"] > 0x3D00:
        raise SystemExit("Classic kernel code reaches the divMMC automap page 0x3D00")
    return symbols


def classic_slot(image: bytes, zx0: str = "z88dk-zx0") -> bytes:
    """Right-align ZX0 so the capsule can check the input end by page."""
    if len(image) != C3D_SIZE:
        raise SystemExit("Classic 3D image must be 8192 bytes")
    with tempfile.TemporaryDirectory() as work:
        stream, _ = compress_zx0(image, zx0, Path(work), "ula3d")
    padding = CLASSIC_STORED - 4 - len(stream)
    if padding < 0:
        raise SystemExit(f"Classic 3D stream needs {len(stream) + 4} bytes in a {CLASSIC_STORED}-byte slot")
    return (len(stream).to_bytes(2, "little") + classic_checksum(image).to_bytes(2, "little")
            + bytes(padding) + stream)


def append_to_dat(
    dat_in: Path,
    image: bytes,
    offset: int,
    dat_out: Path,
    help_pack: bytes = b"",
    menu_cold: bytes | None = None,
    zx0: str = "z88dk-zx0",
    fingerprint: bytes | None = None,
) -> None:
    """The release DAT: the assets, zero padding, then the kernel (and help pack) at offset.

    menu_cold, MENU_CONFIG's linked cold block, fills the zero slot
    gen_assets.py leaves for it. fingerprint, when provided (4 bytes from the
    paired SHATRANJ.OVL header), binds the DAT to that exact build."""
    assets = dat_in.read_bytes()
    if fingerprint is not None:
        if len(fingerprint) != 4:
            raise SystemExit(f"DAT fingerprint must be 4 bytes, got {len(fingerprint)}")
        fp_end = CLASSIC_DAT_FP_OFFSET + 4
        if len(assets) < fp_end or any(assets[CLASSIC_DAT_FP_OFFSET:fp_end]):
            raise SystemExit(f"{dat_in}: no zero fingerprint slot at {CLASSIC_DAT_FP_OFFSET}")
        assets = assets[:CLASSIC_DAT_FP_OFFSET] + fingerprint + assets[fp_end:]
    if menu_cold is not None:
        start, end = MENU_COLD_DAT_OFFSET, MENU_COLD_DAT_OFFSET + MENU_COLD_SLOT
        if not 0 < len(menu_cold) <= MENU_COLD_SLOT:
            raise SystemExit(f"MENU_CONFIG cold block is {len(menu_cold)} bytes (slot {MENU_COLD_SLOT})")
        if len(assets) < end or any(assets[start:end]):
            raise SystemExit(f"{dat_in}: no zero MENU_CONFIG slot at {start}")
        assets = assets[:start] + menu_cold + assets[start + len(menu_cold):]
    if len(assets) > offset:
        raise SystemExit(f"{dat_in}: {len(assets)} bytes reach the 3D kernel at {offset}")
    dat_out.parent.mkdir(parents=True, exist_ok=True)
    dat_out.write_bytes(assets + bytes(offset - len(assets)) + classic_slot(image, zx0) + help_pack)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--org", type=lambda v: int(v, 0), required=True)
    parser.add_argument("--map", type=Path, required=True, help="resident linker map")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--assembler", default="z88dk-z80asm")
    parser.add_argument("--zx0", default="z88dk-zx0")
    parser.add_argument("--dat-in", type=Path, help="asset DAT to append the image to")
    parser.add_argument("--dat-out", type=Path, help="release DAT (assets + image)")
    parser.add_argument("--dat-offset", type=lambda v: int(v, 0), default=CLASSIC_DAT_OFFSET)
    parser.add_argument("--help-pack", type=Path, help="3072-byte help pack to append after 3D kernel")
    parser.add_argument("--menu-cold", type=Path, help="MENU_CONFIG cold block for its DAT slot")
    parser.add_argument("--ovl", type=Path, help="paired SHATRANJ.OVL to copy the 4-byte atlas fingerprint from")
    args = parser.parse_args()
    symbols = assemble(args.org, resident_addresses(args.map), args.output, args.assembler)
    code = symbols["c3d_code_end"] - args.org
    data = symbols["c3d_data_end"] - symbols["c3d_code_end"]
    print(f"[ULA3D] kernel code {code} B, data {data} B, image {C3D_SIZE} B at 0x{args.org:04x}")
    if args.dat_in and args.dat_out:
        help_pack = b""
        if args.help_pack:
            help_pack = args.help_pack.read_bytes()
            if len(help_pack) != 3072:
                raise SystemExit(f"{args.help_pack}: got {len(help_pack)} bytes, expected 3072")
        menu_cold = args.menu_cold.read_bytes() if args.menu_cold else None
        fingerprint = None
        if args.ovl:
            ovl_bytes = args.ovl.read_bytes()
            if len(ovl_bytes) < 128:
                raise SystemExit(f"{args.ovl}: shorter than 128-byte atlas header")
            fingerprint = ovl_bytes[124:128]
        append_to_dat(args.dat_in, args.output.read_bytes(), args.dat_offset, args.dat_out,
                      help_pack, menu_cold, args.zx0, fingerprint=fingerprint)
        print(f"[ULA3D] {args.dat_out}: kernel at offset {args.dat_offset}")


if __name__ == "__main__":
    main()
