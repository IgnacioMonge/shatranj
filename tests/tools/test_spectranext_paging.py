#!/usr/bin/env python3
"""Production cartridge loader against ROM models; adapted from MirrorShift."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import required_tool, z88dk_sources

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gen_overlay_atlas import (FINGERPRINT_OFFSET, HEADER_LEN, PAGE_SIZE, build_paged_header,
                               pack_pages, with_tail, write_spxn_table)
from gen_overlay_defs import parse_map
from gen_size_report import spectranext_pages

COLOCATED_BASE = 0x2FA0


def check_page_budget():
    assert spectranext_pages({"ovl_atlas_page_count": 14}) is None
    assembler = required_tool("z88dk-z80asm")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        table = work / "atlas.asm"
        for count, extra, headroom in ((14, 0, 4), (18, 0, 0), (14, 4, 0)):
            lengths = [PAGE_SIZE] * count
            write_spxn_table(table, pack_pages(lengths), lengths, extra_pages=extra)
            subprocess.run([assembler, "-b", "-m", table.name], cwd=work, check=True)
            assert (work / "atlas.bin").read_bytes() == b"\x00\x20" * count + bytes(range(count))
            assert spectranext_pages(parse_map(work / "atlas.map")) == {
                "overlay_pages": count,
                "page_budget": 18,
                "extra_pages": extra,
                "unreserved_headroom_pages": headroom,
            }

        # The VIEW 3D kernel's two tail pages: same fingerprint in the
        # bootstrap table and in the packed header, found at the last pages.
        sizes = [3000] * 15
        placement = pack_pages(sizes)
        lengths = with_tail([3000] * 15, 2)
        write_spxn_table(table, placement, lengths, tail_pages=2)
        subprocess.run([assembler, "-b", "-m", table.name], cwd=work, check=True)
        equ = dict(re.findall(r"(?m)^(ovl_atlas_\w+) EQU (\d+)$", table.read_text()))
        assert (equ["ovl_atlas_page_count"], equ["ovl_atlas_tail_page"],
                equ["ovl_atlas_tail_pages"]) == ("17", "15", "2")
        header = build_paged_header(placement, lengths)
        assert header[9 + 2 * 15:9 + 2 * 17] == b"\x00\x10" * 2
        assert bytes(int(equ[f"ovl_atlas_fingerprint_{i}"]) for i in range(4)) == \
            header[FINGERPRINT_OFFSET:HEADER_LEN]

        for count, extra in ((19, 0), (15, 4)):
            lengths = [PAGE_SIZE] * count
            try:
                write_spxn_table(table, pack_pages(lengths), lengths, extra_pages=extra)
            except SystemExit as exc:
                assert f"{count} cartridge pages plus {extra} extra (max 18)" in str(exc)
            else:
                raise AssertionError("Spectranext atlas exceeded the cartridge page budget")


def build_and_run(real_seam):
    """Assemble and execute the vector; REAL_SEAM links the production XFS seam."""
    name = "spectranext-dat-retain-vector" if real_seam else "spectranext-paging-vector"
    work = ROOT / "build" / name
    work.mkdir(parents=True, exist_ok=True)
    source = (ROOT / "asm/esxdos/overlay_loader.asm").read_text()
    start = source.index("SECTION spxn_overlay_backend")
    end = source.index("SECTION code_user", start)
    backend = source[start:end]
    source = source[:start] + source[end:] + "\nIFDEF NETCHESSZX_SPECTRANEXT\n" + backend + "\nENDIF\n"
    # Keep production instructions and physical BSS addresses. Only link
    # sections change for ticks' flat image; ROM vectors use real addresses.
    source = source.replace("SECTION bss_user", "PHASE 0x5B00", 1)
    at = source.index("SECTION code_user", source.index("PHASE 0x5B00"))
    source = source[:at] + "DEPHASE\n" + source[at:]
    source = re.sub(r"(?m)^(?:SECTION|ORG|EXTERN|PUBLIC)\b[^\n]*", "", source)
    (work / "loader.asm").write_text(source)
    xfs = (ROOT / "asm/esxdos/xfs_loader_spectranext.asm").read_text()
    (work / "xfs.asm").write_text(re.sub(r"(?m)^(?:SECTION|EXTERN|PUBLIC)\b[^\n]*", "", xfs))
    # Page 0 holds overlay 0 and, at a nonzero offset, the last overlay;
    # overlays 1..16 each fill an 8-byte page.
    page_of = [0] + list(range(1, 17)) + [0]
    lengths = [4096] + [8] * 16
    bases = [0x2000] * 17 + [COLOCATED_BASE]
    header = bytearray(HEADER_LEN)
    header[0:9] = b"NZOA" + bytes((2, len(page_of))) + HEADER_LEN.to_bytes(2, "little") + bytes((len(lengths),))
    lens_at = 9
    header[lens_at:lens_at + 2 * len(lengths)] = b"".join(n.to_bytes(2, "little") for n in lengths)
    header[FINGERPRINT_OFFSET:] = bytes((11, 22, 33, 44))
    (work / "overlay_atlas_table.asm").write_text(
        f"ovl_atlas_count EQU {len(page_of)}\n"
        f"ovl_atlas_page_count EQU {len(lengths)}\n"
        f"ovl_atlas_page_len_offset EQU {lens_at}\n"
        f"ovl_atlas_tail_page EQU {len(lengths) - 2}\n"
        "ovl_atlas_tail_pages EQU 2\n"
        f"test_colocated_base EQU {COLOCATED_BASE}\n"
        + "\n".join(f"ovl_atlas_fingerprint_{i} EQU {v}" for i, v in enumerate((11, 22, 33, 44)))
        + "\novl_atlas_table:\n" + "\n".join(f"DW {v}" for v in bases)
        + "\novl_atlas_page_of:\n" + "\n".join(f"DB {v}" for v in page_of)
        + "\ntest_header:\n" + "\n".join(f"DEFB {v}" for v in header) + "\n"
    )
    (work / "config_private.inc").write_text(
        "defc __CPU_RABBIT__=0\ndefc __CPU_8085__=0\ndefc __Z80=1\ndefc __Z80_NMOS=1\n"
    )
    assembler = required_tool("z88dk-z80asm")
    helpers = z88dk_sources(
        assembler, "arch/z80/z80", ("asm_z80_push_di.asm", "asm_z80_pop_ei.asm")
    )
    (work / "vector.asm").write_text(
        (ROOT / "tests/spectrum/spectranext_paging_vector.asm").read_text()
        + '\nEXTERN asm_z80_push_di, asm_z80_pop_ei\nINCLUDE "loader.asm"\n'
        + ('INCLUDE "xfs.asm"\n' if real_seam else "")
    )
    defines = ["-DNETCHESSZX_SPECTRANEXT"]
    if real_seam:
        defines += ["-DREAL_SEAM", "-DSPXN_XFS_STATE_BASE=0x5B50", "-DSPXN_XFS_DIR_SCRATCH=0x662B"]
    for cmd in (
        [assembler, "-b", "-m", "-r0x8000", *defines, "-I.", f"-I={ROOT}", "-O=.",
         "-o=vector.bin", "vector.asm", *(str(path) for path in helpers)],
        [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc", "8000",
         "-end", "0", "-int", "10000", "-counter", "6000000",
         "-output", "vector.ram", "vector.bin"],
    ):
        run = subprocess.run(cmd, cwd=work, text=True, capture_output=True)
        assert run.returncode == 0, run.stdout + run.stderr
    ram = (work / "vector.ram").read_bytes()
    assert len(ram) >= 65536, "SpectraNext paging vector did not finish"
    if real_seam:
        failed = [i for i, v in enumerate(ram[0x7300:0x7300 + 11]) if v]
        assert not failed and ram[0x7000] == 0, (
            "SpectraNext DAT retention scenarios failed: "
            + ", ".join(f"{i}: log {bytes(ram[0x7400 + 16 * i:0x7410 + 16 * i])!r}" for i in failed))
    else:
        assert ram[0x7000] == 0, "SpectraNext paging vector failed"


def main():
    check_page_budget()
    print("[OK] SpectraNext atlas page budget: 14/18, 18/18, 14+4 extra, 15+2 tail; "
          "19 and 15+4 rejected; EQUs add no bytes")
    build_and_run(False)
    print("[OK] SpectraNext page preload/rollback, bad page length, co-located Page B dispatch, entry bounds, nested/frame, VIEW 3D present, IY/IFF, close retry")
    build_and_run(True)
    print("[OK] SpectraNext retained DAT: firmware 1.0 probe, launch mount, slot-0 fallback, borrow/detach, release, fd $FF")


if __name__ == "__main__":
    main()
