#!/usr/bin/env python3
"""Verify asm/update/sha256_z80.asm in the Z80 emulator against hashlib.sha256."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/tools"), str(ROOT / "tools"), str(ROOT / "build" / "pychess")]

import z80  # noqa: E402
from asm_harness import required_tool, symbol_address  # noqa: E402

HARNESS = """
SECTION code_user
PUBLIC test_start, test_done, test_state, test_out, test_buf
EXTERN _sha256_z80_init, _sha256_z80_update, _sha256_z80_final

test_start:
    ld iy, 0x5c3a
    ld ix, 0x4321
    ld hl, test_state
    call _sha256_z80_init
    ld a, (test_chunk_count)
    or a
    jr z, run_final
    ld hl, test_chunks
    ld b, a
run_chunk:
    push bc
    ld e, (hl)
    inc hl
    ld d, (hl)                          ; ptr
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)                          ; len
    inc hl
    push hl
    push bc                             ; len
    push de                             ; data
    ld hl, test_state
    push hl                             ; state
    call _sha256_z80_update
    pop hl
    pop bc
    djnz run_chunk
run_final:
    ld hl, test_out
    push hl
    ld hl, test_state
    push hl
    call _sha256_z80_final
test_done:
    nop

PUBLIC test_chunk_count, test_chunks
test_chunk_count: DEFB 0
test_chunks: DEFS 64
test_state: DEFS 204
test_out: DEFS 32
test_buf: DEFS 4200
"""


def assemble(src: str, extra_flags: tuple[str, ...] = ()) -> tuple[bytes, dict[str, int]]:
    assembler = required_tool("z88dk-z80asm")
    with tempfile.TemporaryDirectory(prefix="sha256_z80_") as tmp:
        work = Path(tmp)
        harness = work / "harness.asm"
        harness.write_text(HARNESS, encoding="ascii")
        bin_path = work / "harness.bin"
        res = subprocess.run(
            [
                assembler,
                "-b",
                "-m",
                "-r=32768",
                *extra_flags,
                f"-I={ROOT}",
                "-O=.",
                f"-o={bin_path.name}",
                str(harness),
                str(ROOT / src),
            ],
            cwd=work,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        map_text = bin_path.with_suffix(".map").read_text(encoding="utf-8")
        syms = {
            name: symbol_address(map_text, name)
            for name in (
                "test_start",
                "test_done",
                "test_chunk_count",
                "test_chunks",
                "test_state",
                "test_out",
                "test_buf",
            )
        }
        return bin_path.read_bytes(), syms


def run_case(
    image: bytes,
    syms: dict[str, int],
    chunks: list[bytes],
    *,
    emulate_mmu1: bool = False,
    page82: bytearray | None = None,
    emulate_divmmc: bool = False,
    bank14: bytearray | None = None,
) -> tuple[bytes, int]:
    cpu = z80.Z80Machine()
    cpu.set_memory_block(0x8000, image)
    mem = cpu.memory

    mmu1_page = 32
    cur_e3 = 0
    sentinel_p32 = bytes([0xA5] * 8192)
    div_sig_sentinel = bytes([0x3C] * 0x220)
    if emulate_mmu1:
        assert page82 is not None
        mem[0x2000:0x4000] = sentinel_p32
        i = 0x8000
        end = 0x8000 + len(image) - 3
        while i < end:
            if mem[i] == 0xED and mem[i + 1] == 0x91 and mem[i + 2] == 0x51:
                cpu.set_breakpoint(i)
            i += 1
    elif emulate_divmmc:
        assert bank14 is not None
        bank14[0x1DE0:] = div_sig_sentinel
        mem[0x2000:0x4000] = sentinel_p32

        def on_output(port: int, val: int) -> None:
            nonlocal cur_e3
            if (port & 0xFF) == 0xE3:
                if cur_e3 == 0x8E:
                    bank14[:] = mem[0x2000:0x4000]
                else:
                    assert bytes(mem[0x2000:0x4000]) == sentinel_p32, "0x2000..0x3FFF clobbered while E3=0"
                assert val in (0x00, 0x8E), f"unexpected DivMMC 0xE3 value 0x{val:02x}"
                mem[0x2000:0x4000] = bank14 if val == 0x8E else sentinel_p32
                cur_e3 = val

        cpu.set_output_callback(on_output)

    state = syms["test_state"]
    out = syms["test_out"]
    buf = syms["test_buf"]
    mem[syms["test_chunk_count"]] = len(chunks)
    pos = buf
    chunk_tab = syms["test_chunks"]
    for idx, chunk in enumerate(chunks):
        mem[pos : pos + len(chunk)] = chunk
        entry = chunk_tab + idx * 4
        mem[entry : entry + 2] = pos.to_bytes(2, "little")
        mem[entry + 2 : entry + 4] = len(chunk).to_bytes(2, "little")
        pos += len(chunk)

    cpu.pc = syms["test_start"]
    cpu.sp = 0x7FF0
    cpu.set_breakpoint(syms["test_done"])
    total_ticks = 0
    done = syms["test_done"]
    while cpu.pc != done and total_ticks < 50_000_000:
        if emulate_mmu1 and mem[cpu.pc] == 0xED and mem[cpu.pc + 1] == 0x91 and mem[cpu.pc + 2] == 0x51:
            new_page = mem[cpu.pc + 3]
            assert new_page in (32, 82), f"unexpected MMU1 page {new_page}"
            if mmu1_page == 82:
                page82[:] = mem[0x2000:0x4000]
            else:
                assert bytes(mem[0x2000:0x4000]) == sentinel_p32, "MMU1 sentinel clobbered while page 32 active"
            mem[0x2000:0x4000] = page82 if new_page == 82 else sentinel_p32
            mmu1_page = new_page
            cpu.pc = (cpu.pc + 4) & 0xFFFF
            continue
        cpu.ticks_to_stop = 60000
        reason = cpu.run()
        step_ticks = 60000 - cpu.ticks_to_stop
        if step_ticks <= 0:
            step_ticks = 1
        total_ticks += step_ticks
        if reason not in (cpu._END_OF_FRAME, cpu._TICKS_LIMIT_HIT, cpu._BREAKPOINT_HIT):
            break
    assert cpu.pc == done, f"halted early at {cpu.pc:#06x} after {total_ticks} ticks (reason={reason})"
    assert cpu.iy == 0x5C3A, f"IY clobbered: {cpu.iy:#06x}"
    assert cpu.ix == 0x4321, f"IX clobbered: {cpu.ix:#06x}"
    assert cpu.sp == 0x7FF0, f"SP unbalanced: {cpu.sp:#06x}"
    if emulate_mmu1:
        assert mmu1_page == 32, f"MMU1 left mapped to page {mmu1_page}"
        assert bytes(mem[0x2000:0x4000]) == sentinel_p32
    if emulate_divmmc:
        assert cur_e3 == 0, f"DivMMC E3 left mapped: 0x{cur_e3:02x}"
        assert bytes(mem[0x2000:0x4000]) == sentinel_p32
        assert bytes(bank14[0x1DE0:]) == div_sig_sentinel, "0x3DE0..0x3FFF NMI/sig clobbered"
    return bytes(mem[out : out + 32]), total_ticks


def run_suite(
    label: str,
    src: str,
    *,
    extra_flags: tuple[str, ...] = (),
    emulate_mmu1: bool = False,
    emulate_divmmc: bool = False,
) -> int:
    image, syms = assemble(src, extra_flags)
    code_bytes = syms["test_chunk_count"] - 0x8000
    print(f"[INFO] {label} + harness code: {code_bytes} B (total {len(image)} B)")

    cases: list[list[bytes]] = [
        [],
        [b""],
        [b"abc"],
        [b"a", b"b", b"c"],
        [b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"],
        [b"abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmno"
         b"ijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu"],
    ]
    boundary = bytes((i * 37 + 11) & 0xFF for i in range(130))
    for n in (55, 56, 63, 64, 65, 127, 128, 129):
        cases.append([boundary[:n]])
        cases.append([boundary[:1], boundary[1:4], boundary[4:64], boundary[64:n]] if n > 64 else [boundary[:1], boundary[1:n]])

    big = bytes(((i * 73) ^ (i >> 2)) & 0xFF for i in range(4096))
    cases.append([big])
    cases.append([big[:1], big[1:4], big[4:64], big[64:320], big[320:832], big[832:4096]])

    last_ticks = 0
    page82 = bytearray(8192)
    bank14 = bytearray(8192)
    for idx, chunks in enumerate(cases):
        payload = b"".join(chunks)
        expected = hashlib.sha256(payload).digest()
        actual, ticks = run_case(
            image,
            syms,
            chunks,
            emulate_mmu1=emulate_mmu1,
            page82=page82,
            emulate_divmmc=emulate_divmmc,
            bank14=bank14,
        )
        last_ticks = ticks
        assert actual == expected, (
            f"{label} case {idx} (len={len(payload)}): got {actual.hex()}, expected {expected.hex()}"
        )

    per_blk = last_ticks / 65.0
    next_sec = (393728 / 64.0) * per_blk / 28_000_000.0
    print(
        f"[OK] {label} passed {len(cases)} vectors "
        f"(4 KiB multi-chunk: {last_ticks} T, {per_blk:.0f} T/64B, ~{next_sec:.1f}s @ 28 MHz 393728 B)"
    )
    return last_ticks


def main() -> int:
    run_suite("sha256_z80", "asm/update/sha256_z80.asm")
    fast_next = run_suite(
        "sha256_next_fast",
        "asm/update/sha256_next_fast.asm",
        extra_flags=("-DNETCHESSZX_NEXT_BANKING",),
        emulate_mmu1=True,
    )
    assert fast_next / 65.0 <= 180_000, f"sha256_next_fast too slow: {fast_next/65.0:.0f} T/64B"
    fast_classic = run_suite(
        "sha256_classic_fast",
        "asm/update/sha256_next_fast.asm",
        extra_flags=("-DNETCHESSZX_CLASSIC_BOOT",),
        emulate_divmmc=True,
    )
    assert fast_classic / 65.0 <= 180_000, f"sha256_classic_fast too slow: {fast_classic/65.0:.0f} T/64B"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
