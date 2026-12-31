#!/usr/bin/env python3
"""Execute the production Next dispatcher/setters and reject unsafe NEX maps."""

import contextlib
import io
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import gen_next_nex as nex


def block(source, start, end):
    return source[source.index(start):source.index(end, source.index(start))]


def check_dispatch(work):
    source = (ROOT / "asm/next/overlay_loader_next.asm").read_text()
    production = block(source, "SECTION bss_user", "SECTION next_boot")
    production += block(source, "ovl_ensure_loaded:", "next_graphics_bank_call:")
    for name in ("nextreg_write", "next_map_slot0", "next_map_slot1", "next_map_slot2", "next_map_slot3"):
        production += re.search(rf"(?ms)^{name}:.*?(?=^\w+:)", source)[0]
    prefix = source[:source.index("SECTION bss_user")]
    prefix = re.sub(r"(?m)^(?:SECTION|PUBLIC|EXTERN)\b[^\n]*", "", prefix)
    (work / "overlay_atlas_table.asm").write_text("ovl_atlas_count EQU 2\novl_atlas_table: DW 11,11\n")
    harness = r"""
SECTION code_user
start:
    ld sp, 0xFF00
    ld a, 254
    ld (0xF800), a
    ld ix, 0x1234
    ld iy, 0x5C3A
    ld a, next_overlay_page_base
    DEFB 0xed, 0x92, next_mmu_slot3
    ld hl, entry_table
    ld de, 0x6000
    ld bc, 11
    ldir
    ld a, next_overlay_page_base + 1
    DEFB 0xed, 0x92, next_mmu_slot3
    ld hl, entry_table
    ld de, 0x6000
    ld bc, 11
    ldir
    ld hl, 0
    call _spectrum_overlay_exec
    ld de, 0x1234
    or a
    sbc hl, de
    jp nz, fail
    ld hl, 0x0200
    call _spectrum_overlay_exec_cached
    ld a, h
    or l
    jp nz, fail
    ld hl, 2
    call _spectrum_overlay_exec
    ld a, h
    or l
    jp nz, fail
    push ix
    pop hl
    ld de, 0x1234
    or a
    sbc hl, de
    jp nz, fail
    push iy
    pop hl
    ld de, 0x5C3A
    or a
    sbc hl, de
    jp nz, fail
    ld hl, 0
    add hl, sp
    ld de, 0xFF00
    or a
    sbc hl, de
    jp nz, fail
    jp setters
entry_table:
    defb 2
    defw 0x6005, 0x6008
    jp outer_entry
    jp fail
outer_entry:
    ld bc, _spectrum_overlay_context
    or a
    sbc hl, bc
    jp nz, fail
    ex de, hl
    or a
    sbc hl, bc
    jp nz, fail
    ld hl, 0x0101
    call _spectrum_overlay_exec_cached
    ld a, h
    or l
    jp nz, fail
    ld hl, 0x0101
    call _spectrum_overlay_exec
    ld a, h
    or l
    jp nz, fail
    ld a, (ovl_id)
    or a
    jp nz, fail
    ld a, (ovl_entry_id)
    or a
    jp nz, fail
    ld a, i
    jp pe, fail
    ld hl, 0x1234
    ret
fail:
    ld a, 255
done:
    ld (0xF800), a
    ; ticks -output dumps 64K from the slot-0 host page; unmap it so the dump is flat RAM.
    DEFB 0xed, 0x91, next_mmu_slot0, 0xff
    jp 0
setters:
"""
    for enabled in (False, True):
        for slot in range(4):
            harness += f"""
    {'ei' if enabled else 'di'}
    ld bc, 0x2345
    ld de, 0x6789
    ld hl, 0xABCD
    xor a
    scf
    ld a, 0x35
    call next_map_slot{slot}
    jp nz, fail
    jp nc, fail
    cp 0x35
    jp nz, fail
    ld a, i
    jp {'po' if enabled else 'pe'}, fail
    ld a, b
    cp 0x23
    jp nz, fail
    ld a, c
    cp 0x45
    jp nz, fail
    ld a, d
    cp 0x67
    jp nz, fail
    ld a, e
    cp 0x89
    jp nz, fail
    ld de, 0xABCD
    or a
    sbc hl, de
    jp nz, fail
"""
    harness += "xor a\njp done\n"
    (work / "vector.asm").write_text(harness + prefix + production)
    for cmd in (
        [shutil.which("z88dk-z80asm"), "-b", "-m", "-r0x8000", "-I.", f"-I{ROOT}",
         "-O=.", "-o=vector.bin", "vector.asm"],
        [shutil.which("z88dk-ticks"), "-mz80n", "-l", "0x8000", "-pc", "8000", "-end", "0",
         "-counter", "1000000", "-output", "vector.ram", "vector.bin"],
    ):
        assert cmd[0], "z88dk tools required"
        run = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr
    ram = (work / "vector.ram").read_bytes()
    assert len(ram) >= 0x10008, (
        f"z88dk-ticks dump truncated ({len(ram)} bytes); MMU slot 0 left mapped or vector timed out"
    )
    assert ram[0xF800] == 0 and int.from_bytes(ram[0x10006:0x10008], "little") == 0, (
        f"Next dispatcher/register/IFF vector failed: {ram[0xF800]}"
    )
    symbols = nex.parse_map(work / "vector.map")
    binary = (work / "vector.bin").read_bytes()
    for slot in range(4):
        at = symbols[f"next_map_slot{slot}"] - 0x8000
        assert binary[at:at + 4] == bytes((0xED, 0x92, 0x50 + slot, 0xC9))


def check_stack_floor(work):
    symbols = {"__crt_org_code": 0x7000, "__register_sp": 0xFF58, "__DATA_END_tail": 0x9000}
    for section in ("data_compiler", "data_user", "bss_compiler", "bss_user"):
        symbols[f"__{section}_head"] = symbols[f"__{section}_tail"] = 0x9000
    symbols.update({name: 0x8000 for name in nex.RESIDENT_LOADER_SYMBOLS})
    boot = b"boot"
    symbols.update({name: 0x6800 for name in nex.BOOT_SYMBOLS})
    symbols.update(__next_boot_head=0x6800, __next_boot_tail=0x6800 + len(boot))
    (work / "boot.bin").write_bytes(boot)
    (work / "code.bin").write_bytes(bytes(8192))
    (work / "atlas.ovl").write_bytes(bytes(nex.OVERLAY_PAGE_COUNT * nex.PAGE_SIZE))
    (work / "assets.dat").write_bytes(b"")
    args = ["--map", str(work / "input.map"), "--code-bin", str(work / "code.bin"),
            "--boot-bin", str(work / "boot.bin"),
            "--ovl", str(work / "atlas.ovl"), "--dat", str(work / "assets.dat"),
            "--out", str(work / "output.nex"), "--org", "0x7000"]
    for gap in (3071, 3072):
        symbols["__BSS_END_tail"] = symbols["__register_sp"] - gap
        (work / "input.map").write_text("\n".join(f"{name} = ${value:04X} ; const" for name, value in symbols.items()))
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                nex.main(args)
            except SystemExit as exc:
                assert gap == 3071 and "SP_GAP" in str(exc), str(exc)
            else:
                assert gap == 3072, "NEX generator accepted an unsafe stack gap"


    # The small test image uses two main banks. Pack a kernel with a zero
    # tail, the first 3D resource bank and three direct banks.
    kernel = b"kernel"
    art = b"A" * (4 * nex.BANK_SIZE - 3) + b"end"
    (work / "kernel.bin").write_bytes(kernel)
    (work / "art.bin").write_bytes(art)
    args += ["--board3d-kernel", str(work / "kernel.bin"),
             "--board3d-assets", str(work / "art.bin")]
    symbols.update(next3d_regs=0xA000, next3d_call=0xA010, next3d_mmu=0xA020,
                   next3d_cache=0x3F00, next_bundle_page_count=40)
    for page in (44, 37):
        symbols["B3_KERNEL_PAGE"] = page
        (work / "input.map").write_text("\n".join(
            f"{name} = ${value:04X} ; const" for name, value in symbols.items()))
        try:
            nex.main(args)
        except SystemExit as exc:
            assert page == 44 and "kernel page overlaps" in str(exc), exc
        else:
            assert page == 37, "kernel overwritten by an overlay"
    data = (work / "output.nex").read_bytes()
    banks = {i for i in range(112) if data[18 + i]}
    assert {5, 36, 37, 38} <= banks and not {35, 39, 40} & banks
    at = nex.NEX_HEADER_SIZE + 0x6800 - nex.MAIN_BASE
    assert data[at:at + len(boot)] == boot
    assert len(data) == nex.NEX_HEADER_SIZE + data[9] * nex.BANK_SIZE
    raw, base = nex.unpack_pages(data[nex.NEX_HEADER_SIZE + 2 * nex.BANK_SIZE:-3 * nex.BANK_SIZE])
    assert base == 16 and len(raw) == 40 * nex.PAGE_SIZE
    assert raw[5 * nex.PAGE_SIZE:6 * nex.PAGE_SIZE] == kernel.ljust(nex.PAGE_SIZE, b"\0")
    assert raw[-nex.BANK_SIZE:] + data[-3 * nex.BANK_SIZE:] == art
    # Verify optional KPK bitbase occupies banks 46-47 (< 48, so ram_req stays 0).
    kpk = bytes(range(256)) * (3 * nex.PAGE_SIZE // 256)
    (work / "kpk.bin").write_bytes(kpk)
    args_kpk = [*args, "--computer-kpk", str(work / "kpk.bin")]
    with contextlib.redirect_stdout(io.StringIO()):
        nex.main(args_kpk)
    kpk_data = (work / "output.nex").read_bytes()
    assert kpk_data[8] == 0, f"expected ram_req=0 for 1 MB compatibility, got {kpk_data[8]}"
    kpk_banks = {i for i in range(112) if kpk_data[18 + i]}
    assert {46, 47} <= kpk_banks and all(b < 48 for b in kpk_banks), kpk_banks
    assert kpk_data[-2 * nex.BANK_SIZE :] == kpk.ljust(2 * nex.BANK_SIZE, b"\0")
    # Verify legacy 8-bank NN32 runtime occupies banks 48-55 (>= 48, so ram_req becomes 1).
    nn32 = bytes((i & 255) for i in range(nex.COMPUTER_NN32_BANKS * nex.BANK_SIZE))
    (work / "nn32.bin").write_bytes(nn32)
    args_nn32 = [*args_kpk, "--computer-nn32", str(work / "nn32.bin")]
    with contextlib.redirect_stdout(io.StringIO()):
        nex.main(args_nn32)
    nn32_data = (work / "output.nex").read_bytes()
    assert nn32_data[8] == 1, f"expected ram_req=1 for 2 MB NN32 banks, got {nn32_data[8]}"
    nn32_banks = {i for i in range(112) if nn32_data[18 + i]}
    assert set(range(48, 48 + nex.COMPUTER_NN32_BANKS)) <= nn32_banks, nn32_banks
    assert nn32_data[-nex.COMPUTER_NN32_BANKS * nex.BANK_SIZE :] == nn32
    # Verify CX+2.0 NP32 62-page (31-bank) container skips TT banks 64..95 and lands in 48..63 + 96..110.
    cx2_pages = [*range(96, 128), *range(192, 222)]
    np32 = bytearray(struct.pack("<4sH", b"NP32", len(cx2_pages)))
    expected_cx2_banks = bytearray()
    for p in cx2_pages:
        pg = bytes(((p + i) & 255) for i in range(nex.PAGE_SIZE))
        np32.append(p)
        np32.extend(pg)
        expected_cx2_banks.extend(pg)
    (work / "nn32_cx2.bin").write_bytes(bytes(np32))
    args_cx2 = [*args_kpk, "--computer-nn32", str(work / "nn32_cx2.bin")]
    with contextlib.redirect_stdout(io.StringIO()):
        nex.main(args_cx2)
    cx2_data = (work / "output.nex").read_bytes()
    assert cx2_data[8] == 1, cx2_data[8]
    cx2_banks = {i for i in range(112) if cx2_data[18 + i]}
    want_cx2 = set(range(48, 64)) | set(range(96, 111))
    assert want_cx2 <= cx2_banks and not (cx2_banks & nex.TT_BANKS) and 111 not in cx2_banks, cx2_banks
    assert len(cx2_data) == nex.NEX_HEADER_SIZE + cx2_data[9] * nex.BANK_SIZE
    assert cx2_data[-len(want_cx2) * nex.BANK_SIZE :] == bytes(expected_cx2_banks)
    # Reject NP32 containers colliding with TT (page 128), updater/3D (page 72), or out-of-range (>=224).
    for bad_page, msg in ((128, "TT"), (72, "overlap"), (224, "range")):
        bad_np32 = struct.pack("<4sH", b"NP32", 1) + bytes([bad_page]) + bytes(nex.PAGE_SIZE)
        (work / "bad_np32.bin").write_bytes(bad_np32)
        try:
            nex.main([*args_kpk, "--computer-nn32", str(work / "bad_np32.bin")])
        except SystemExit as exc:
            assert msg in str(exc), (bad_page, exc)
        else:
            raise AssertionError(f"accepted illegal NP32 page {bad_page}")
    for filename, oversized, message in (
        ("kernel.bin", bytes(0x1901), "snapshots"),
        ("art.bin", art + b"!", "four 16K"),
    ):
        (work / filename).write_bytes(oversized)
        try:
            nex.main(args)
        except SystemExit as exc:
            assert message in str(exc), exc
        else:
            raise AssertionError(f"accepted oversized {filename}")
        (work / "kernel.bin").write_bytes(kernel)


def main():
    with tempfile.TemporaryDirectory(prefix="next-paging-") as temp:
        work = Path(temp)
        check_dispatch(work)
        check_stack_floor(work)
    print("[OK] Next dispatch, nested rejection, MMU opcodes/registers/IFF, NEX stack floor")


if __name__ == "__main__":
    main()
