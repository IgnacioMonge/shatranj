#!/usr/bin/env python3
"""Verify asm/update/update_manifest_z80.asm in Z80 emulator via genuine SDCC calls."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "tests/tools"),
    str(ROOT / "tools"),
    str(ROOT / "build" / "pychess"),
]

import z80  # noqa: E402
from asm_harness import required_tool  # noqa: E402
from gen_overlay_defs import parse_map  # noqa: E402

CALLER_C = """
#include "common/update/update_manifest.h"

extern const char *test_p0;
extern const char *test_p1;
extern uint16_t test_u16;
extern uint8_t test_u8;

uint8_t wrap_ver_parse(void)
{
    return shatranj_version_parse(test_p0, (shatranj_version_t *)test_p1);
}

uint8_t wrap_ver_newer(void)
{
    return shatranj_version_is_newer(test_p0, test_p1);
}

uint8_t wrap_man_parse(void)
{
    return shatranj_update_manifest_parse(
        test_p0, test_u16, test_u8, (shatranj_update_manifest_t *)test_p1);
}
"""

HARNESS_ASM = """
SECTION code_user
PUBLIC test_start, test_done
PUBLIC _test_p0, _test_p1, _test_u16, _test_u8
PUBLIC test_op, test_rc, test_ver, test_man, test_buf0, test_buf1
EXTERN _wrap_ver_parse, _wrap_ver_newer, _wrap_man_parse

test_start:
    ld ix, 0x4321
    ld iy, 0x5c3a
    ld a, (test_op)
    or a
    jr nz, t_not0
    call _wrap_ver_parse
    jr t_done
t_not0:
    dec a
    jr nz, t_not1
    call _wrap_ver_newer
    jr t_done
t_not1:
    call _wrap_man_parse
t_done:
    ld a, l
    ld (test_rc), a
test_done:
    nop

SECTION bss_user
_test_p0: DEFS 2
_test_p1: DEFS 2
_test_u16: DEFS 2
_test_u8: DEFS 1
test_op: DEFS 1
test_rc: DEFS 1
test_ver: DEFS 7
test_man: DEFS 164
test_buf0: DEFS 600
test_buf1: DEFS 64
"""

HASH_A = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
HASH_B = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"
HASH_C = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


def build_image() -> tuple[bytes, dict[str, int]]:
    zcc = required_tool("zcc")
    z80asm = required_tool("z80asm")
    with tempfile.TemporaryDirectory(prefix="c2asm_um_") as tmp:
        work = Path(tmp)
        caller_c = work / "caller.c"
        caller_c.write_text(CALLER_C, encoding="ascii")
        harness_asm = work / "harness.asm"
        harness_asm.write_text(HARNESS_ASM, encoding="ascii")

        caller_o = work / "caller.o"
        rc = subprocess.run(
            [
                zcc,
                "+z80",
                "-vn",
                "-clib=sdcc_iy",
                "-SO3",
                "-compiler=sdcc",
                "-Cs--no-reg-params",
                "--opt-code-size",
                "--fomit-frame-pointer",
                f"-I{(ROOT / 'src').as_posix()}",
                "-c",
                caller_c.as_posix(),
                "-o",
                caller_o.as_posix(),
            ],
            cwd=work,
            capture_output=True,
            text=True,
            check=False,
        )
        assert rc.returncode == 0, rc.stdout + rc.stderr

        um_o = work / "update_manifest_z80.o"
        hr_o = work / "harness.o"
        for src, obj in (
            (ROOT / "asm/update/update_manifest_z80.asm", um_o),
            (harness_asm, hr_o),
        ):
            r = subprocess.run(
                [z80asm, "-DNETCHESSZX_SDCC_IY", f"-I={ROOT.as_posix()}", f"-o={obj.as_posix()}", str(src)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            assert r.returncode == 0, r.stdout + r.stderr

        out_bin = work / "um_test.bin"
        lres = subprocess.run(
            [
                zcc,
                "+zx",
                "-vn",
                "-clib=sdcc_iy",
                "--no-crt",
                "-m",
                "-Cl-r0x8000",
                str(hr_o),
                str(caller_o),
                str(um_o),
                "-o",
                out_bin.as_posix(),
            ],
            cwd=work,
            capture_output=True,
            text=True,
            check=False,
        )
        assert lres.returncode == 0, lres.stdout + lres.stderr
        syms = parse_map(work / "um_test.map")
        return out_bin.read_bytes(), syms


def run_call(
    image: bytes,
    syms: dict[str, int],
    *,
    op: int,
    p0: int,
    p1: int,
    u16: int = 0,
    u8: int = 0,
    buf0: bytes = b"",
    buf1: bytes = b"",
    pre_ver: bytes = b"\xa5" * 7,
    pre_man: bytes = b"\xa5" * 164,
) -> tuple[int, bytes, bytes]:
    cpu = z80.Z80Machine()
    cpu.set_memory_block(0x8000, image)
    mem = cpu.memory
    mem[syms["test_op"]] = op
    mem[syms["test_rc"]] = 0xFF
    mem[syms["_test_p0"] : syms["_test_p0"] + 2] = p0.to_bytes(2, "little")
    mem[syms["_test_p1"] : syms["_test_p1"] + 2] = p1.to_bytes(2, "little")
    mem[syms["_test_u16"] : syms["_test_u16"] + 2] = u16.to_bytes(2, "little")
    mem[syms["_test_u8"]] = u8 & 0xFF
    mem[syms["test_buf0"] : syms["test_buf0"] + len(buf0)] = buf0
    mem[syms["test_buf1"] : syms["test_buf1"] + len(buf1)] = buf1
    mem[syms["test_ver"] : syms["test_ver"] + 7] = pre_ver
    mem[syms["test_man"] : syms["test_man"] + 164] = pre_man

    done = syms["test_done"]
    cpu.set_breakpoint(done)
    cpu.pc = syms["test_start"]
    cpu.sp = 0xFF40
    steps = 0
    while cpu.pc != done and steps < 2000:
        cpu.ticks_to_stop = 20000
        reason = cpu.run()
        steps += 1
        assert (reason & (cpu._BREAKPOINT_HIT | cpu._TICKS_LIMIT_HIT)) != 0

    assert cpu.pc == done, f"op={op} did not finish at test_done"
    assert cpu.sp == 0xFF40, f"op={op} leaked SP=0x{cpu.sp:04x}"
    assert cpu.ix == 0x4321, f"op={op} clobbered IX=0x{cpu.ix:04x}"
    assert cpu.iy == 0x5C3A, f"op={op} clobbered IY=0x{cpu.iy:04x}"
    return (
        mem[syms["test_rc"]],
        bytes(mem[syms["test_ver"] : syms["test_ver"] + 7]),
        bytes(mem[syms["test_man"] : syms["test_man"] + 164]),
    )


def pack_file_entry(name: str, size: int, hex_sha: str) -> bytes:
    raw_name = name.encode("ascii") + b"\x00"
    raw_name = raw_name.ljust(13, b"\x00")
    return raw_name + size.to_bytes(4, "little") + bytes.fromhex(hex_sha)


def main() -> int:
    image, syms = build_image()
    ver_addr = syms["test_ver"]
    man_addr = syms["test_man"]
    buf0_addr = syms["test_buf0"]
    buf1_addr = syms["test_buf1"]

    # 1. shatranj_version_parse: valid & invalid
    valid_vers = [
        ("0.0", (0, 0, 0, 0)),
        ("0.0.0", (0, 0, 0, 0)),
        ("1.6", (1, 6, 0, 0)),
        ("1.6.1", (1, 6, 1, 0)),
        ("65535.65535.65535", (65535, 65535, 65535, 0)),
        ("1.6.2-dev001", (1, 6, 2, 1)),
        ("1.6-devESP", (1, 6, 0, 1)),
        ("1.6.0-devAZaz09", (1, 6, 0, 1)),
    ]
    for text, (maj, min_, pat, dev) in valid_vers:
        rc, vbytes, _ = run_call(
            image, syms, op=0, p0=buf0_addr, p1=ver_addr,
            buf0=text.encode("ascii") + b"\x00",
        )
        want = maj.to_bytes(2, "little") + min_.to_bytes(2, "little") + pat.to_bytes(2, "little") + bytes((dev,))
        assert rc == 1 and vbytes == want, (text, rc, vbytes)

    invalid_vers = [
        (0, ver_addr, b""),
        (buf0_addr, 0, b"1.6.2\x00"),
        (buf0_addr, ver_addr, b"\x00"),
        (buf0_addr, ver_addr, b"v1.6.2\x00"),
        (buf0_addr, ver_addr, b"01.6.2\x00"),
        (buf0_addr, ver_addr, b"1.00.2\x00"),
        (buf0_addr, ver_addr, b"1.6.2.3\x00"),
        (buf0_addr, ver_addr, b"1.6.2-dev\x00"),
        (buf0_addr, ver_addr, b"1.6.2-beta\x00"),
        (buf0_addr, ver_addr, b"1.6.65536\x00"),
        (buf0_addr, ver_addr, b"65536.0\x00"),
        (buf0_addr, ver_addr, b"1.6.0-dev_\x00"),
        (buf0_addr, ver_addr, b"1.6.0-dev@\x00"),
        (buf0_addr, ver_addr, b"1.6.0-dev[\x00"),
    ]
    sentinel = b"\xa5" * 7
    for p0, p1, raw in invalid_vers:
        rc, vbytes, _ = run_call(
            image, syms, op=0, p0=p0, p1=p1, buf0=raw, pre_ver=sentinel,
        )
        assert rc == 0 and vbytes == sentinel, (raw, rc, vbytes)

    # 2. shatranj_version_is_newer
    newer_cases = [
        ("1.6.1", "1.6.2", 1),
        ("1.6", "1.6.2", 1),
        ("1.6.2-dev001", "1.6.2", 1),
        ("1.6-devESP", "1.6.0", 1),
        ("1.6.1", "1.7", 1),
        ("1.9.9", "2.0", 1),
        ("0.0.1", "0.0.2", 1),
        ("65534.0", "65535.0", 1),
        ("1.6.2-dev1", "1.6.2", 1),
        ("1.6.2", "1.6.2", 0),
        ("1.6.0", "1.6", 0),
        ("1.6.2", "1.6.1", 0),
        ("1.6.1", "1.6.2-dev001", 0),
        ("1.6.2-dev1", "1.6.2-dev2", 0),
        ("1.6.2", "1.6.2-dev1", 0),
        ("1.6.1", "v1.6.2", 0),
    ]
    for cur_v, rem_v, expect in newer_cases:
        rc, _, _ = run_call(
            image, syms, op=1, p0=buf0_addr, p1=buf1_addr,
            buf0=cur_v.encode("ascii") + b"\x00",
            buf1=rem_v.encode("ascii") + b"\x00",
        )
        assert rc == expect, (cur_v, rem_v, rc, expect)

    # 3. shatranj_update_manifest_parse: valid Classic (single SHATRANJ.tap) & Next
    for size in (1, 327701, 524288):
        classic_ok = (
            f"SHATRANJ-UPD 1\nV 1.6.2\n"
            f"F SHATRANJ.tap {size} {HASH_C}\n"
        ).encode("ascii")
        rc, _, man = run_call(
            image, syms, op=2, p0=buf0_addr, p1=man_addr,
            u16=len(classic_ok), u8=0, buf0=classic_ok,
        )
        want_classic = (
            b"1.6.2".ljust(16, b"\x00")
            + b"\x01"
            + pack_file_entry("SHATRANJ.tap", size, HASH_C)
            + b"\x00" * 98
        )
        assert rc == 1 and man == want_classic, (size, rc, man.hex())

    # CRLF + no-EOL + 15-char version on Classic
    classic_crlf = (
        f"SHATRANJ-UPD 1\r\nV 1234.5678.65535\r\n"
        f"F SHATRANJ.tap 327701 {HASH_C}"
    ).encode("ascii")
    rc, _, man = run_call(
        image, syms, op=2, p0=buf0_addr, p1=man_addr,
        u16=len(classic_crlf), u8=0, buf0=classic_crlf,
    )
    assert rc == 1 and man[:17] == b"1234.5678.65535\x00\x01"

    # Next CRLF, no-EOL, min 512, max 1048576, 96-char line rejected vs valid
    for size in (512, 360960, 1048576):
        raw_next = f"SHATRANJ-UPD 1\r\nV 1.6.2\r\nF SHATRANJ.nex {size} {HASH_A}".encode("ascii")
        rc, _, man = run_call(
            image, syms, op=2, p0=buf0_addr, p1=man_addr,
            u16=len(raw_next), u8=1, buf0=raw_next,
        )
        want_next = (
            b"1.6.2".ljust(16, b"\x00")
            + b"\x01"
            + pack_file_entry("SHATRANJ.nex", size, HASH_A)
            + b"\x00" * 98
        )
        assert rc == 1 and man == want_next, (size, rc)

    # Rejections (must return 0 AND leave out zeroed when out != 0)
    zeros = b"\x00" * 164
    rc, _, man = run_call(
        image, syms, op=2, p0=buf0_addr, p1=0, u16=len(classic_ok), u8=0, buf0=classic_ok,
    )
    assert rc == 0

    bad_manifests = [
        (0, 10, 1, b""),
        (buf0_addr, 0, 1, classic_ok),
        (buf0_addr, 513, 1, (b"A" * 513)),
        (buf0_addr, len(classic_ok), 9, classic_ok),
        (buf0_addr, len(classic_ok), 1, classic_ok),  # classic manifest with next target
        (buf0_addr, None, 0, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 2\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2-dev001\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 12345.6789.65535\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),  # 16-char ver
        (buf0_addr, None, 0, (
            f"SHATRANJ-UPD 1\nV 1.6.2\n"
            f"F SHATRANJ.tap 100 {HASH_A}\nF SHATRANJ.tap 100 {HASH_B}\n"
        ).encode()),
        (buf0_addr, None, 0, (
            f"SHATRANJ-UPD 1\nV 1.6.2\n"
            f"F SHATRANJ.OVL 100 {HASH_B}\n"
        ).encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF ../evil.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 0512 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 10000000 {HASH_A}\n".encode()),
        (buf0_addr, None, 0, (
            f"SHATRANJ-UPD 1\nV 1.6.2\n"
            f"F SHATRANJ.tap 524289 {HASH_A}\n"
        ).encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 511 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 1048577 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, (
            "SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 "
            "0123456789ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef\n"
        ).encode()),
        (buf0_addr, None, 1, b"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 0123\n"),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}a\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A} \n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}\nX extra\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}\n\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\rV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\n\nV 1.6.2\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, f"SHATRANJ-UPD 1\nV 1.6.2\x00\nF SHATRANJ.nex 360960 {HASH_A}\n".encode()),
        (buf0_addr, None, 1, ("S" * 97).encode("ascii")),
    ]
    for p0, explicit_len, tgt, raw in bad_manifests:
        ulen = explicit_len if explicit_len is not None else len(raw)
        rc, _, man = run_call(
            image, syms, op=2, p0=p0, p1=man_addr,
            u16=ulen, u8=tgt, buf0=raw, pre_man=b"\xa5" * 164,
        )
        assert rc == 0 and man == zeros, (tgt, ulen, raw, rc)

    print("[OK] Z80 ASM update_manifest passed all C-ABI & boundary tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
