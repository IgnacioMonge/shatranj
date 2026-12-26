#!/usr/bin/env python3
"""Production cartridge loader against ROM models; adapted from MirrorShift."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from asm_harness import required_tool, z88dk_sources

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gen_overlay_atlas import (COMPUTER_IDLE, COMPUTER_PAGES, FINGERPRINT_OFFSET, HEADER_LEN, ORDER, PAGE_SIZE,
                               build_paged_header, pack_pages, place_overlays, select_relac_page, with_tail, write_spxn_table)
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
        # bootstrap table and in the packed header.
        sizes = [2900] * 15
        placement = pack_pages(sizes)
        lengths = with_tail([2900] * 15, 2)
        lengths[14] = 1530
        relac_page = select_relac_page(lengths, 2, 2388)
        assert relac_page == 14, relac_page
        write_spxn_table(table, placement, lengths, tail_pages=2, relac_page=relac_page)
        subprocess.run([assembler, "-b", "-m", table.name], cwd=work, check=True)
        equ = dict(re.findall(r"(?m)^(ovl_atlas_\w+) EQU (\d+)$", table.read_text()))
        assert (equ["ovl_atlas_page_count"], equ["ovl_atlas_tail_page"],
                equ["ovl_atlas_tail_pages"], equ["ovl_atlas_relac_page"]) == ("17", "15", "2", "14")
        header = build_paged_header(placement, lengths)
        assert header[9 + 2 * 14:9 + 2 * 17] == (1530).to_bytes(2, "little") + b"\x00\x10" * 2
        assert bytes(int(equ[f"ovl_atlas_fingerprint_{i}"]) for i in range(4)) == \
            header[FINGERPRINT_OFFSET:HEADER_LEN]
        try:
            select_relac_page(with_tail([2900] * 15, 2), 2, 2388)
        except SystemExit as exc:
            assert "2388 free tail bytes" in str(exc)
        else:
            raise AssertionError("Relac reserve accepted full non-borrowed page")

        # GAME: CPU borrows the first pages, so nothing it runs lives there.
        names = ORDER + sorted(COMPUTER_IDLE.difference(ORDER))
        placement = place_overlays(names, [1500 + 60 * i for i in range(len(names))])
        assert {page for name, (page, _offset) in zip(names, placement)
                if name in COMPUTER_IDLE}.issuperset(range(COMPUTER_PAGES))
        assert all(name in COMPUTER_IDLE for name, (page, _offset) in zip(names, placement)
                   if page < COMPUTER_PAGES)
        try:
            place_overlays(["RULES", "DIRECT"], [100, 100])
        except SystemExit as exc:
            assert "GAME: CPU needs 5 pages" in str(exc)
        else:
            raise AssertionError("Borrowed pages without idle overlays")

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
    # The load ends by having STUDY install the CX5 bridge, which the atlas here
    # lacks: the vector checks that request.
    install = "    jp _spectrum_overlay_exec_cached\nassets_fail_close:\n"
    assert source.count(install) == 1
    source = source.replace(install, "    jp mock_computer_install\nassets_fail_close:\n")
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
    lengths = [4096] + [8] * 16 + [4096]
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
         "-end", "0", "-int", "10000", "-counter", "10000000",
         "-output", "vector.ram", "vector.bin"],
    ):
        run = subprocess.run(cmd, cwd=work, text=True, capture_output=True)
        assert run.returncode == 0, run.stdout + run.stderr
    ram = (work / "vector.ram").read_bytes()
    assert len(ram) >= 65536, "SpectraNext paging vector did not finish"
    if real_seam:
        failed = [i for i, v in enumerate(ram[0x7300:0x7300 + 14]) if v]
        assert not failed and ram[0x7000] == 0, (
            "SpectraNext DAT retention scenarios failed: "
            + ", ".join(f"{i}: log {bytes(ram[0x7400 + 16 * i:0x7410 + 16 * i])!r}" for i in failed))
    else:
        assert ram[0x7000] == 0, "SpectraNext paging vector failed"


def check_boot_space_retry():
    import z80

    work = ROOT / "build" / "spectranext-dat-retain-vector"
    image = (work / "vector.bin").read_bytes()
    sym = parse_map(work / "vector.map")

    def run_case(fault_read: int, hold_space: bool):
        cpu = z80.Z80Machine()
        cpu.set_memory_block(0, bytes(65536))
        cpu.set_memory_block(0x8000, image)
        cpu.pc = 0x8000
        cpu.set_breakpoint(sym["real_scenarios"])
        cpu.ticks_to_stop = 1_000_000
        cpu.run()
        assert cpu.pc == sym["real_scenarios"], hex(cpu.pc)
        cpu.clear_breakpoint(sym["real_scenarios"])

        # Prepare fresh mount state matching sc_startup(0, LAUNCH_MOUNT).
        cpu.set_memory_block(sym["log_ptr"], (0x7200).to_bytes(2, "little"))
        cpu.set_memory_block(sym["fds_open"], b"\x01")
        cpu.set_memory_block(sym["rom_mount"], b"\x02")
        cpu.set_memory_block(sym["files_mount"], b"\x02")
        cpu.set_memory_block(0xFF00, b"\x00\x00")
        cpu.sp = 0xFF00
        cpu.pc = sym["_spectrum_assets_load"]
        cpu.set_breakpoint(0x0000)
        cpu.set_breakpoint(sym["test_fail"])
        cpu.set_breakpoint(sym["rom_read"])
        cpu.set_breakpoint(sym["ovl_spxn_wait_space_up"])

        reads = 0
        injected = False
        space_reads_left = 0
        waits = 0

        def on_in(port):
            nonlocal space_reads_left
            if port == 0x7FFE and space_reads_left > 0:
                space_reads_left -= 1
                return 0xFE
            return 0xFF

        def step_past(addr: int) -> None:
            cpu.clear_breakpoint(addr)
            cpu.ticks = 0
            cpu.ticks_to_stop = 1
            cpu.run()
            cpu.set_breakpoint(addr)
            cpu.ticks = 0
            cpu.ticks_to_stop = 10_000_000

        cpu.set_input_callback(on_in)
        cpu.ticks = 0
        cpu.ticks_to_stop = 10_000_000
        for _ in range(2000):
            cpu.run()
            if cpu.pc == 0x0000:
                break
            if cpu.pc == sym["test_fail"]:
                raise AssertionError(f"hit test_fail in boot SPACE retry case (fault_read={fault_read}, hold_space={hold_space}, reads={reads})")
            if cpu.pc == sym["rom_read"]:
                reads += 1
                if reads == fault_read and not injected:
                    injected = True
                    if hold_space:
                        space_reads_left = 1
                    ret = int.from_bytes(cpu.memory[cpu.sp : cpu.sp + 2], "little")
                    cpu.sp = (cpu.sp + 2) & 0xFFFF
                    cpu.l = 1
                    cpu.set_memory_block(sym["_esx_result"], b"\x00\x00")
                    cpu.pc = ret
                else:
                    step_past(sym["rom_read"])
                continue
            if cpu.pc == sym["ovl_spxn_wait_space_up"]:
                waits += 1
                step_past(sym["ovl_spxn_wait_space_up"])
                continue
        else:
            raise AssertionError("boot SPACE retry case did not return")
        assert fault_read == 0 or injected, (fault_read, reads)
        reserves = cpu.memory[sym["test_reserves"]]
        dat_id = cpu.memory[sym["_spxn_dat_id"]]
        return cpu.hl, reserves, dat_id, waits

    base = run_case(0, False)
    assert base[0] == 1 and base[1] == 18 and base[2] == 2, base
    # (a) Initial DAT read aborted by SPACE recovers and completes startup.
    dat_ok = run_case(1, True)
    assert dat_ok[0] == 1 and dat_ok[1] == 18 and dat_ok[2] == 2 and dat_ok[3] >= base[3] + 2, (base, dat_ok)
    # (b) Preload page copy aborted by SPACE frees, waits, retries, and succeeds.
    pre_ok = run_case(3, True)
    assert pre_ok[0] == 1 and pre_ok[1] == 18 and pre_ok[2] == 2 and pre_ok[3] > base[3], (base, pre_ok)
    # (c) Real (non-SPACE) errors on either read still fail closed with nothing retained.
    dat_fail = run_case(1, False)
    assert dat_fail[0] == 0 and dat_fail[1] == 0 and dat_fail[2] == 0, dat_fail
    pre_fail = run_case(3, False)
    assert pre_fail[0] == 0 and pre_fail[2] == 0, pre_fail


def main():
    check_page_budget()
    print("[OK] SpectraNext atlas page budget: 14/18, 18/18, 14+4 extra, 15+2 tail, CPU pages; "
          "19 and 15+4 rejected; EQUs add no bytes")
    build_and_run(False)
    print("[OK] SpectraNext page preload/rollback, bad page length, co-located Page B dispatch, entry bounds, nested/frame, VIEW 3D present, IY/IFF, close retry")
    build_and_run(True)
    print("[OK] SpectraNext retained DAT: firmware 1.0 probe, launch mount, slot-0 fallback, borrow/detach, release, fd $FF")
    check_boot_space_retry()
    print("[OK] SpectraNext boot SPACE retry: initial DAT read and preload recover; non-SPACE errors fail closed")


if __name__ == "__main__":
    main()
