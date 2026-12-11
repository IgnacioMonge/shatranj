#!/usr/bin/env python3
"""RESTORE wire pack/unpack ASM against the C bodies compiled on the host.

Compiles src/spectrum/overlay/restore_ovl.c twice: on the host with
NETCHESSZX_HOST_TEST (the C reference) and with zcc for the Z80 (the ASM
kernels), for Classic and Next, full and RECOVERY's BUILD_ONLY. Every case
pre-fills the output buffers, so partial writes on rejection must match too.
"""

from __future__ import annotations

import base64
import random
import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT,
    assemble_vector,
    execute_vector,
    required_tool,
    sdcc_ix_helpers,
    symbol_address,
)

PIECES = ".PNBRQK?pnbrqk"
REC = 139  # decode: b64 60|snap 67|meta 11|rc ; build: snap 67|meta 11|b64 60|rc
BATCH = 150
TARGETS = (
    ("Classic", ()),
    ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
)

ORACLE = r"""
#include "spectrum/overlay/restore_ovl.c"
#include <stdio.h>

static void get_meta(netchesszx_save_meta_t *m, const unsigned char *b)
{
    m->ply = (uint16_t)(b[0] | (b[1] << 8));
    m->flags = b[2];
    m->host_color = b[3];
    m->view_flags = b[4];
    memcpy(m->timers, b + 5, 6u);
}

static void put_meta(unsigned char *b, const netchesszx_save_meta_t *m)
{
    b[0] = (unsigned char)m->ply;
    b[1] = (unsigned char)(m->ply >> 8);
    b[2] = m->flags;
    b[3] = m->host_color;
    b[4] = m->view_flags;
    memcpy(b + 5, m->timers, 6u);
}

int main(int argc, char **argv)
{
    FILE *in = fopen(argv[1], "rb");
    FILE *out = fopen(argv[2], "wb");
    unsigned char rec[139];
    spectrum_board_snapshot_t snap;
    netchesszx_save_meta_t meta;
    int op;

    (void)argc;
    while ((op = fgetc(in)) != EOF && fread(rec, 1u, 139u, in) == 139u) {
        if (op == 'D') {
            memcpy(&snap, rec + 60, 67u);
            get_meta(&meta, rec + 127);
            rec[138] = spectrum_restore_decode((const char *)rec, &snap, &meta);
            memcpy(rec + 60, &snap, 67u);
            put_meta(rec + 127, &meta);
        } else {
            memcpy(&snap, rec, 67u);
            get_meta(&meta, rec + 67);
            rec[138] = spectrum_restore_build_b64(&snap, &meta, (char *)rec + 78);
        }
        fwrite(rec, 1u, 139u, out);
    }
    fclose(out);
    fclose(in);
    return 0;
}
"""

HARNESS = r"""
SECTION code_user
EXTERN ENTRY
PUBLIC _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_ld_hl_ix6, _netchesszx_asm_ld_hl_ixm2, _netchesszx_asm_ld_hl_ixm4, _netchesszx_asm_ld_hl_ixm8, _netchesszx_asm_ld_bc_ix4, _netchesszx_asm_ld_de_ix6, _netchesszx_asm_ld_de_sp2, _netchesszx_asm_ld_hl_ix_d, _netchesszx_asm_leave_ix
PUBLIC _netchesszx_asm_enter_ix_hl

test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x7531
    ld hl, cases
    ld (cursor), hl
case_loop:
    ld hl, (remaining)
    ld a, h
    or l
    jr z, cases_done
    dec hl
    ld (remaining), hl
    ld hl, (cursor)
CALL_CASE
    ld a, l
    ld hl, (cursor)
    ld de, 138
    add hl, de
    ld (hl), a
    inc hl
    ld (cursor), hl
    push ix                                 ; IX, IY and SP survive each call
    pop de
    ld hl, 0x7531
    or a
    sbc hl, de
    jr nz, case_bad
    push iy
    pop de
    ld hl, 0x5c3a
    or a
    sbc hl, de
    jr nz, case_bad
    ld hl, 0
    add hl, sp
    ld de, 0xff00
    or a
    sbc hl, de
    jr z, case_loop
case_bad:
    ld a, 1
    ld (test_result), a
    jp test_done
cases_done:
    xor a
    ld (test_result), a
test_done:
    jp test_done

test_result: DEFB 255
remaining: DEFW COUNT
cursor: DEFW 0
ctx: DEFS 8
cases: BINARY "cases.bin"
"""

CALLS = {
    # Fastcall context: SNAP 0/1, META 2/3, TEXT 4/5 (overlay_context.h).
    "decode": (
        "_restore_decode_ovl",
        """
    ld (ctx+4), hl
    ld de, 60
    add hl, de
    ld (ctx+0), hl
    ld de, 67
    add hl, de
    ld (ctx+2), hl
    ld hl, ctx
    call _restore_decode_ovl
""",
    ),
    "frame": (
        "_restore_build_frame_ovl",
        """
    ld (ctx+0), hl
    ld de, 67
    add hl, de
    ld (ctx+2), hl
    ld de, 11
    add hl, de
    ld (ctx+4), hl
    ld hl, ctx
    call _restore_build_frame_ovl
""",
    ),
    # RECOVERY's BUILD_ONLY copy: restore_build_b64_ovl(snap, meta, b64).
    "b64": (
        "_restore_build_b64_ovl",
        """
    ld de, 78
    add hl, de
    push hl
    ld de, -11
    add hl, de
    push hl
    ld de, -67
    add hl, de
    push hl
    call _restore_build_b64_ovl
    pop af
    pop af
    pop af
""",
    ),
}


def crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 7) & 255 if crc & 128 else (crc << 1) & 255
    return crc


def wire(
    cells: str,
    side=0,
    host=0,
    castle=15,
    view=0,
    ep=255,
    ply=None,
    flags=1,
    timers=(0, 0, 0, 0, 0, 0),
    version=1,
) -> bytearray:
    out = bytearray(
        PIECES.index(cells[i]) << 4 | PIECES.index(cells[i + 1])
        for i in range(0, 64, 2)
    )
    ply = side if ply is None else ply
    out += bytes(
        (
            side & 1 | (host & 1) << 1 | (castle & 15) << 2 | (view & 1) << 6,
            ep,
            ply & 255,
            ply >> 8,
            flags,
            *timers,
            version,
        )
    )
    out.append(crc8(out))
    return out


def recrc(data: bytearray) -> bytearray:
    data[44] = crc8(data[:44])
    return data


def b64(data: bytes) -> bytes:
    return base64.urlsafe_b64encode(bytes(data))


def board(placed: dict[int, str]) -> str:
    cells = ["."] * 64
    for square, piece in placed.items():
        cells[square] = piece
    return "".join(cells)


SAMPLE = "rnbqkbnrpppp.ppp............p.......P...........PPPP.PPPRNBQKBNR"
START = "rnbqkbnrpppppppp" + "." * 32 + "PPPPPPPPRNBQKBNR"
GOLDEN = b"uazam4iIiIgAAAAAAAAAAAAAAAAAAAAAEREREUI1YyR8_wAAAQEAAAAAOwGm"
FOOL = "rnb.kbnrpppp.ppp............p.........Pq.....P..PPPPP..PRNBQKBNR"


def directed_wires() -> list[tuple[str, bytes, bool | None]]:
    """(name, b64, expected accept or None) mirroring test_savegame_wire.c."""
    sample = wire(
        SAMPLE,
        side=1,
        host=1,
        castle=15,
        view=1,
        ply=3,
        flags=5,
        timers=(1, 2, 3, 0, 4, 5),
    )
    rows: list[tuple[str, bytes, bool | None]] = [
        ("sample", b64(sample), True),
        ("golden", GOLDEN, True),
    ]
    negatives = (  # (name, offset, and, or)
        ("game hour 100", 37, 0, 100),
        ("game minute 60", 38, 0, 60),
        ("move second 60", 42, 0, 60),
        ("missing black king", 2, 0x0F, 0),
        ("missing white king", 30, 0x0F, 0),
        ("duplicate black king", 8, 0x0F, 0xD0),
        ("duplicate white king", 8, 0x0F, 0x60),
        ("white pawn on rank 8", 0, 0x0F, 0x10),
        ("black pawn on rank 1", 31, 0xF0, 0x08),
        ("idle king in check", 26, 0x0F, 0xC0),
    )
    for name, offset, mask, value in negatives:
        bad = sample.copy()
        bad[offset] = bad[offset] & mask | value
        rows.append((name, b64(recrc(bad)), False))
    bad = sample.copy()
    bad[0] ^= 1
    rows.append(("bad crc", b64(bad), False))
    bad = sample.copy()
    bad[0] = 0x70
    rows.append(("reserved nibble", b64(recrc(bad)), False))
    for nibble in (14, 15):
        bad = sample.copy()
        bad[5] = bad[5] & 0xF0 | nibble
        rows.append((f"nibble {nibble}", b64(recrc(bad)), False))
    text = bytearray(b64(sample))
    text[3] = ord("=")
    rows.append(("bad b64", bytes(text), False))
    for name, side, ply, ep, ok in (
        ("black ep rank5", 1, 3, 44, True),
        ("black ep rank2", 1, 3, 20, False),
        ("white ep rank2", 0, 2, 20, True),
        ("white ep rank5", 0, 2, 44, False),
        ("ep 64", 0, 2, 64, False),
        ("ep 0xfe", 0, 2, 254, False),
    ):
        rows.append((name, b64(wire(SAMPLE, side=side, ply=ply, ep=ep)), ok))
    attacks = (
        ("knight check", {4: "k", 21: "N", 60: "K"}, 0, False),
        ("white pawn check", {28: "k", 35: "P", 60: "K"}, 0, False),
        ("black pawn check", {4: "k", 27: "p", 36: "K"}, 1, False),
        ("far rook check", {7: "k", 4: "r", 60: "K"}, 1, False),
        ("far bishop check", {7: "k", 24: "b", 60: "K"}, 1, False),
        ("blocked rook", {7: "k", 4: "r", 36: "N", 60: "K"}, 1, True),
        ("white pawn behind", {28: "k", 19: "P", 60: "K"}, 0, True),
        ("black pawn behind", {4: "k", 43: "p", 36: "K"}, 1, True),
        ("adjacent kings", {27: "k", 36: "K"}, 0, False),
        ("idle side without moves", {0: "k", 10: "Q", 17: "K"}, 0, True),
    )
    for name, placed, side, ok in attacks:
        rows.append(
            (name, b64(wire(board(placed), side=side, castle=0, ply=side + 2)), ok)
        )
    queen = list(SAMPLE)
    queen[52] = "q"
    rows.append(("idle king attacked", b64(wire("".join(queen), side=1, ply=3)), False))
    rows.append(("mover in check", b64(wire(FOOL, side=0, ply=4)), True))
    rows.append(("version 2", b64(wire(SAMPLE, side=1, ply=3, version=2)), False))
    rows.append(("flags 8", b64(wire(SAMPLE, side=1, ply=3, flags=8)), False))
    rows.append(("ply parity", b64(wire(SAMPLE, side=1, ply=4)), False))
    bad = wire(SAMPLE, side=1, ply=3)
    bad[32] |= 0x80
    rows.append(("byte 32 bit 7", b64(recrc(bad)), False))
    for index, limit in enumerate((99, 59, 59, 99, 59, 59)):
        for value, ok in ((limit, True), (limit + 1, False)):
            timers = [0] * 6
            timers[index] = value
            rows.append(
                (
                    f"timer {index}={value}",
                    b64(wire(SAMPLE, side=1, ply=3, timers=timers)),
                    ok,
                )
            )
    return rows


def random_wire(rng: random.Random) -> bytes:
    squares = rng.sample(range(64), 2 + rng.randrange(12))
    placed = {squares[0]: "K", squares[1]: "k"}
    for square in squares[2:]:
        piece = rng.choice("PNBRQpnbrq")
        if piece in "Pp" and (square < 8 or square >= 56) and rng.random() < 0.9:
            piece = rng.choice("NBRQnbrq")
        placed[square] = piece
    side = rng.randrange(2)
    if rng.random() < 0.5:
        ep = 255
    elif rng.random() < 0.7:
        ep = (40 if side else 16) + rng.randrange(8)
    else:
        ep = rng.randrange(256)
    timers = [
        rng.randrange(m + 1) if rng.random() < 0.95 else rng.randrange(256)
        for m in (99, 59, 59, 99, 59, 59)
    ]
    ply = rng.randrange(65536) & ~1 | side
    data = wire(
        board(placed),
        side=side,
        host=rng.randrange(2),
        castle=rng.randrange(16),
        view=rng.randrange(2),
        ep=ep,
        ply=ply if rng.random() < 0.95 else rng.randrange(65536),
        flags=rng.randrange(8) if rng.random() < 0.95 else rng.randrange(256),
        timers=timers,
        version=1 if rng.random() < 0.98 else rng.randrange(256),
    )
    if rng.random() < 0.05:
        data[rng.randrange(32)] = rng.randrange(256)
        recrc(data)
    if rng.random() < 0.03:
        data[rng.randrange(44)] ^= 1 << rng.randrange(8)
    return b64(data)


def random_snapshot(rng: random.Random) -> bytes:
    cells = bytearray(rng.choice(b"....PNBRQKpnbrqk") for _ in range(64))
    if rng.random() < 0.15:
        cells[rng.randrange(64)] = rng.choice((ord("?"), rng.randrange(256)))
    return bytes(cells) + bytes(rng.randrange(256) for _ in range(3))


def decode_record(text: bytes, rng: random.Random) -> bytes:
    assert len(text) == 60
    return b"D" + text + bytes(rng.randrange(256) for _ in range(78)) + b"\0"


def build_record(snap: bytes, meta: bytes) -> bytes:
    assert len(snap) == 67 and len(meta) == 11
    return b"B" + snap + meta + b"#" * 60 + b"\0"


def run_oracle(oracle: Path, records: list[bytes], tmp: Path) -> list[bytes]:
    (tmp / "oracle.in").write_bytes(b"".join(records))
    subprocess.run(
        [str(oracle), str(tmp / "oracle.in"), str(tmp / "oracle.out")], check=True
    )
    data = (tmp / "oracle.out").read_bytes()
    assert len(data) == REC * len(records)
    return [data[i : i + REC] for i in range(0, len(data), REC)]


def run_z80(
    module: Path, mode: str, records: list[bytes], tmp: Path, defines: tuple[str, ...]
) -> list[bytes]:
    assembler = required_tool("z80asm")
    emulator = required_tool("z88dk-ticks")
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    frame_helpers = kernels[
        kernels.index("_netchesszx_asm_ld_hl_ix4:") : kernels.index(
            "; Fixed RESTORE RS state kernel."
        )
    ]
    entry, call = CALLS[mode]
    results = []
    for start in range(0, len(records), BATCH):
        batch = records[start : start + BATCH]
        (tmp / "cases.bin").write_bytes(b"".join(r[1:] for r in batch))
        harness = tmp / "restore_wire_vector.asm"
        harness.write_text(
            HARNESS.replace("ENTRY", entry)
            .replace("CALL_CASE", call)
            .replace("COUNT", str(len(batch)))
            + "\n"
            + frame_helpers,
            encoding="ascii",
        )
        binary = tmp / "restore_wire_vector.bin"
        symbols = assemble_vector(
            assembler,
            harness,
            [module, *sdcc_ix_helpers(assembler)],
            binary,
            ["__SDCC_IX", *(d[2:] for d in defines)],
        )
        result, output, pc, _, _ = execute_vector(
            emulator, binary, symbols, counter=400_000_000
        )
        assert result == 0 and pc == symbol_address(symbols, "test_done"), (
            mode,
            start,
            result,
            output,
        )
        ram = binary.with_suffix(".ram").read_bytes()
        base = symbol_address(symbols, "cases")
        results += [
            ram[base + i * REC : base + (i + 1) * REC]
            for i in range(len(batch))
        ]
    return results


def compile_z80(source: Path, output: Path, *extra: str) -> None:
    command = [
        required_tool("zcc"),
        "+z80",
        "-vn",
        "-clib=sdcc_iy",
        "-SO3",
        "-compiler=sdcc",
        "-Cs--no-reg-params",
        "--opt-code-size",
        "--fomit-frame-pointer",
        "-DNETCHESSZX_SDCC_IY",
        "-DNETCHESSZX_RECOVERY",
        "-DNETCHESSZX_FIXED_LOW_RAM",
        f"-I{ROOT / 'src'}",
        f"-custom-copt-rules={ROOT / 'tools/netchesszx_overlay_copt'}",
        *extra,
        "-S",
        str(source),
        "-o",
        str(output),
    ]
    run = subprocess.run(
        command,
        cwd=output.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr


def compare(
    label: str, mode: str, records: list[bytes], want: list[bytes], got: list[bytes]
) -> None:
    for index, (record, expected, actual) in enumerate(zip(records, want, got)):
        assert expected == actual, (
            label,
            mode,
            index,
            record[1:].hex(),
            expected.hex(),
            actual.hex(),
        )


def main() -> int:
    rng = random.Random(0x5EED10)
    directed = directed_wires()
    decodes = [decode_record(text, rng) for _, text, _ in directed]
    decodes += [decode_record(random_wire(rng), rng) for _ in range(900)]
    decodes += [
        decode_record(bytes(rng.choice(b"AZaz09-_=+/ ") for _ in range(60)), rng)
        for _ in range(20)
    ]
    golden_meta = bytes((0, 0, 1, 0, 1, 1, 0, 0, 0, 0, 59))
    builds = [build_record(START.encode() + bytes((0, 15, 255)), golden_meta)]
    builds += [
        build_record(random_snapshot(rng), bytes(rng.randrange(256) for _ in range(11)))
        for _ in range(600)
    ]
    with tempfile.TemporaryDirectory(prefix="c2asm_restore_wire_") as name:
        tmp = Path(name)
        driver = tmp / "oracle.c"
        driver.write_text(ORACLE, encoding="ascii")
        oracle = tmp / "oracle.exe"
        subprocess.run(
            [
                "cc",
                "-std=c99",
                "-DNETCHESSZX_HOST_TEST",
                "-D__z88dk_fastcall=",
                f"-I{ROOT / 'src'}",
                str(driver),
                "-o",
                str(oracle),
            ],
            check=True,
        )
        want_decode = run_oracle(oracle, decodes, tmp)
        for (name_, _, accept), out in zip(directed, want_decode):
            assert accept is None or out[-1] == accept, (name_, out[-1])
        want_build = run_oracle(oracle, builds, tmp)
        assert want_build[0][78:138] == GOLDEN, want_build[0][78:138]
        # Accepted decodes re-encode to their own text.
        roundtrip = [
            build_record(out[60:127], out[127:138])
            for out in want_decode
            if out[-1] == 1
        ]
        accepted = len(roundtrip)
        want_roundtrip = run_oracle(oracle, roundtrip, tmp)
        assert all(o[-1] == 1 for o in want_roundtrip)
        source = ROOT / "src/spectrum/overlay/restore_ovl.c"
        for label, defines in TARGETS:
            full = tmp / f"restore_{label}.asm"
            compile_z80(source, full, *defines)
            compare(
                label,
                "decode",
                decodes,
                want_decode,
                run_z80(full, "decode", decodes, tmp, defines),
            )
            compare(
                label,
                "frame",
                builds,
                want_build,
                run_z80(full, "frame", builds, tmp, defines),
            )
            got = run_z80(full, "frame", roundtrip, tmp, defines)
            compare(label, "roundtrip", roundtrip, want_roundtrip, got)
            texts = [r[1:61] for r, o in zip(decodes, want_decode) if o[-1] == 1]
            assert [g[78:138] for g in got] == texts, (label, "re-encode")
            only = tmp / f"restore_build_{label}.asm"
            compile_z80(source, only, "-DNETCHESSZX_RESTORE_BUILD_ONLY", *defines)
            compare(
                label,
                "b64",
                builds,
                want_build,
                run_z80(only, "b64", builds, tmp, defines),
            )
            print(
                f"RESTORE wire ASM {label}: {len(decodes)} decodes ({accepted} accepted), "
                f"{len(builds)} builds, {accepted} re-encodes match the host C"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
