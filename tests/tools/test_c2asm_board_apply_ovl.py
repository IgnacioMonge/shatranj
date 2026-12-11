#!/usr/bin/env python3
"""BOARD apply/undo/snapshot ASM against the C bodies compiled on the host.

Compiles src/spectrum/overlay/board_apply_ovl.c with zcc (the ASM kernels in
board_apply_impl.h) for Classic and Next, links asm/overlay/board/helpers.asm,
and runs the real fastcall entries. The host oracle compiles the C bodies of
board_apply_impl.h with the same helpers. Every case compares both boards,
side/rights/ep and the undo record, after the apply and after its undo.
"""

from __future__ import annotations

import random
import subprocess
import tempfile
from pathlib import Path

from test_recovery_capture import compile_unit
from test_spectrum_asm_vectors import (
    ROOT,
    assemble_vector,
    execute_vector,
    required_tool,
    sdcc_ix_helpers,
    symbol_address,
)

# cells 0|rules 64|state 128|move 131|rows/cols 137|undo 141|mode 146|rc 147|
# after apply: boards 148, state 276 | after undo: boards 279, state 407.
# Snapshot mode reads its 67-byte snapshot from 279.
REC = 410
BATCH = 60
MODE_UNDO_PTR, MODE_RUN_UNDO, MODE_UNDO_ONLY, MODE_SNAPSHOT = 1, 2, 4, 8
TARGETS = (
    ("Classic", ()),
    ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
)
PIECES = "PNBRQKpnbrqk"

ORACLE = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "common/chess/rules_compact.h"
#include "spectrum/board/board.h"

static char chess_board[64];
static int8_t rules_board[64];
static uint8_t side_to_move;
static uint8_t castle_rights;
static int8_t ep_square;

/* asm/overlay/board/helpers.asm */
static uint8_t abs_delta(uint8_t a, uint8_t b)
{
    return a > b ? (uint8_t)(a - b) : (uint8_t)(b - a);
}

static uint8_t piece_side(char piece)
{
    return (uint8_t)(piece >= 'a' && piece <= 'z');
}

static int8_t rules_piece_from_char(char piece)
{
    static const char pieces[] = "PNBRQKpnbrqk";
    uint8_t i;

    for (i = 0u; i < 12u; ++i) {
        if (piece == pieces[i]) {
            return i < 6u ? (int8_t)(i + 1u) : (int8_t)(-(int8_t)(i - 5u));
        }
    }
    return 0;
}

static char promotion_piece(char pawn, char promo)
{
    if (promo == '\0') {
        promo = 'q';
    }
    if (pawn >= 'A' && pawn <= 'Z') {
        if (promo >= 'a' && promo <= 'z') {
            promo = (char)(promo - 'a' + 'A');
        }
    } else if (promo >= 'A' && promo <= 'Z') {
        promo = (char)(promo - 'A' + 'a');
    }
    return promo;
}

#include "spectrum/board/board_apply_impl.h"

static void save(unsigned char *out)
{
    memcpy(out, chess_board, 64u);
    memcpy(out + 64, rules_board, 64u);
    out[128] = side_to_move;
    out[129] = castle_rights;
    out[130] = (unsigned char)ep_square;
}

/* board_apply_ovl.c entries, unchanged C around the kernels. */
static uint8_t trusted(const unsigned char *r, spectrum_board_undo_t *undo)
{
    netchesszx_action_t action;
    char promo = (char)r[135];

    if (promo != '\0') {
        if (r[136] != 0u) {
            return 0u;
        }
        promo = (char)(promo | 0x20u);
    }
    action.from = (uint8_t)((r[137] << 3) + r[138]);
    action.to = (uint8_t)((r[139] << 3) + r[140]);
    action.promo = promo;
    return board_apply_action(&action, undo);
}

int main(int argc, char **argv)
{
    FILE *in = fopen(argv[1], "rb");
    FILE *out = fopen(argv[2], "wb");
    unsigned char r[410];
    spectrum_board_undo_t undo;
    uint8_t i;

    (void)argc;
    while (fread(r, 1u, sizeof r, in) == sizeof r) {
        memcpy(chess_board, r, 64u);
        memcpy(rules_board, r + 64, 64u);
        side_to_move = r[128];
        castle_rights = r[129];
        ep_square = (int8_t)r[130];
        memcpy(&undo, r + 141, 5u);
        if (r[146] & 8u) {
            for (i = 0u; i < 64u; ++i) {
                board_apply_set_cell(i, (char)r[279 + i]);
            }
            side_to_move = r[343];
            castle_rights = r[344];
            ep_square = (int8_t)r[345];
            r[147] = 1u;
            save(r + 148);
        } else {
            if (!(r[146] & 4u)) {
                r[147] = trusted(r, (r[146] & 1u) ? &undo : 0);
                memcpy(r + 141, &undo, 5u);
                save(r + 148);
            }
            if ((r[146] & 4u) || (r[147] == 1u && (r[146] & 3u) == 3u)) {
                board_apply_undo_restore(&undo);
                save(r + 279);
            }
        }
        fwrite(r, 1u, sizeof r, out);
    }
    fclose(out);
    fclose(in);
    return 0;
}
"""

HARNESS = r"""
SECTION code_user
EXTERN _board_apply_trusted_ovl, _board_undo_restore_ovl, _board_snapshot_restore_ovl
PUBLIC _side_to_move, _castle_rights, _ep_square
PUBLIC _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_ld_hl_ix6, _netchesszx_asm_ld_hl_ixm2, _netchesszx_asm_ld_hl_ixm4, _netchesszx_asm_ld_hl_ixm8, _netchesszx_asm_ld_bc_ix4, _netchesszx_asm_ld_de_ix6, _netchesszx_asm_ld_de_sp2, _netchesszx_asm_ld_hl_ix_d, _netchesszx_asm_leave_ix
PUBLIC _netchesszx_asm_enter_ix_hl

BOARDS EQU 0x5f60                           ; chess board, rules board follows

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
    jp z, cases_done
    dec hl
    ld (remaining), hl
    ld hl, (cursor)
    ld de, BOARDS
    ld bc, 128
    ldir
    ld a, (hl)
    ld (_side_to_move), a
    inc hl
    ld a, (hl)
    ld (_castle_rights), a
    inc hl
    ld a, (hl)
    ld (_ep_square), a
    ld de, 146 - 130
    add hl, de
    ld a, (hl)
    ld (mode), a
    bit 3, a
    jr nz, run_snapshot
    bit 2, a
    jr nz, run_undo
    ld hl, (cursor)
    ld de, 131
    add hl, de
    ld (ctx), hl                            ; borrowed move text
    ld de, 6
    add hl, de
    ld de, ctx + 2
    ld bc, 4
    ldir                                    ; rows/cols; HL = undo
    ld a, (mode)
    rrca
    jr c, have_undo
    ld hl, 0
have_undo:
    ld (ctx + 6), hl
    ld hl, ctx
    call _board_apply_trusted_ovl
    ld a, l
    ld (rc), a
    call check_regs
    ld de, 147
    call store_rc
    ld de, 148
    call save_state
    ld a, (rc)
    dec a
    jr nz, case_next
    ld a, (mode)
    and 3
    cp 3
    jr nz, case_next
run_undo:
    ld hl, (cursor)
    ld de, 141
    add hl, de
    ld (ctx), hl
    ld hl, ctx
    call _board_undo_restore_ovl
    call check_regs
    ld de, 279
    call save_state
    jr case_next
run_snapshot:
    ld hl, (cursor)
    ld de, 279
    add hl, de
    ld (ctx), hl
    ld hl, ctx
    call _board_snapshot_restore_ovl
    ld a, l
    ld (rc), a
    call check_regs
    ld de, 147
    call store_rc
    ld de, 148
    call save_state
case_next:
    ld hl, (cursor)
    ld de, 410
    add hl, de
    ld (cursor), hl
    jp case_loop
cases_done:
    xor a
    ld (test_result), a
test_done:
    jp test_done

store_rc:                                   ; record[DE] = rc
    ld hl, (cursor)
    add hl, de
    ld a, (rc)
    ld (hl), a
    ret

save_state:                                 ; record[DE..] = boards, state
    ld hl, (cursor)
    add hl, de
    ex de, hl
    ld hl, BOARDS
    ld bc, 128
    ldir
    ex de, hl
    ld a, (_side_to_move)
    ld (hl), a
    inc hl
    ld a, (_castle_rights)
    ld (hl), a
    inc hl
    ld a, (_ep_square)
    ld (hl), a
    ret

check_regs:                                 ; IX, IY and SP survive each call
    push ix
    pop de
    ld hl, 0x7531
    or a
    sbc hl, de
    jr nz, regs_bad
    push iy
    pop de
    ld hl, 0x5c3a
    or a
    sbc hl, de
    jr nz, regs_bad
    ld hl, 2
    add hl, sp
    ld de, 0xff00
    or a
    sbc hl, de
    ret z
regs_bad:
    ld a, 1
    ld (test_result), a
    jp test_done

test_result: DEFB 255
remaining: DEFW COUNT
cursor: DEFW 0
mode: DEFB 0
rc: DEFB 0
ctx: DEFS 8
_side_to_move: DEFB 0
_castle_rights: DEFB 0
_ep_square: DEFB 0
cases: BINARY "cases.bin"
"""


def rules(cells: bytes) -> bytes:
    return bytes(
        0
        if chr(c) not in PIECES
        else (
            PIECES.index(chr(c)) + 1
            if chr(c).isupper()
            else -(PIECES.index(chr(c)) - 5)
        )
        & 255
        for c in cells
    )


def fen_cells(fen: str) -> bytes:
    return "".join(
        "." * int(c) if c.isdigit() else c for c in fen.replace("/", "")
    ).encode()


def record(
    cells: bytes,
    side: int,
    castle: int,
    ep: int,
    move: bytes,
    frm: int,
    to: int,
    mode: int,
    undo: bytes = b"\xa5" * 5,
    board_rules: bytes | None = None,
    tail: bytes = b"",
) -> bytes:
    move = (move + b"\0" * 6)[:6]
    data = (
        cells
        + (rules(cells) if board_rules is None else board_rules)
        + bytes((side, castle, ep & 255))
        + move
        + bytes((frm >> 3, frm & 7, to >> 3, to & 7))
        + undo
        + bytes((mode, 0))
    )
    data += b"\0" * (279 - len(data)) + tail
    return data + b"\0" * (REC - len(data))


def square(name: str) -> int:
    return (8 - int(name[1])) * 8 + ord(name[0]) - ord("a")


def mv(
    cells: bytes,
    side: int,
    castle: int,
    ep: int,
    text: str,
    mode: int = 3,
    suffix: bytes = b"",
) -> bytes:
    return record(
        cells,
        side,
        castle,
        ep,
        text.encode() + suffix,
        square(text[:2]),
        square(text[2:4]),
        mode,
    )


def directed() -> list[bytes]:
    start = fen_cells("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR")
    castles = fen_cells("r3k2r/8/8/8/8/8/8/R3K2R")
    rows = [mv(start, 0, 15, -1, t) for t in ("e2e4", "g1f3", "e2e3", "b1c3")]
    rows += [mv(start, 1, 15, -1, t) for t in ("d7d5", "g8f6", "a7a6")]
    rows += [
        mv(castles, s, c, -1, t)
        for s, t in ((0, "e1g1"), (0, "e1c1"), (1, "e8g8"), (1, "e8c8"))
        for c in (15, 0, 5, 10)
    ]
    rows += [
        mv(castles, s, 15, -1, t)
        for s, t in (
            (0, "a1a5"),
            (0, "h1h5"),
            (1, "a8a5"),
            (1, "h8h5"),
            (0, "a1a8"),
            (0, "h1h8"),
            (1, "a8a1"),
            (1, "h8h1"),
            (0, "e1e2"),
            (1, "e8d8"),
            (0, "e1f1"),
            (1, "e8f7"),
        )
    ]
    rows += [
        mv(fen_cells("4k3/8/8/3pP3/8/8/8/4K3"), 0, 0, 19, "e5d6"),
        mv(fen_cells("4k3/8/8/3pP3/8/8/8/4K3"), 0, 0, -1, "e5d6"),
        mv(fen_cells("4k3/8/8/8/3pP3/8/8/4K3"), 1, 0, 44, "d4e3"),
        mv(fen_cells("4k3/8/8/8/3pP3/8/8/4K3"), 1, 0, 43, "d4d3"),
        mv(fen_cells("4k2r/8/8/8/8/8/1B6/4K3"), 0, 15, -1, "b2h8"),
        mv(fen_cells("r3k3/8/8/8/8/8/6b1/R3K2R"), 1, 15, -1, "g2h1"),
        mv(fen_cells("r3k3/8/8/8/8/8/8/R3K2R"), 1, 15, -1, "a8a1"),
    ]
    promo_white = fen_cells("1n2k3/P7/8/8/8/8/8/4K3")
    promo_black = fen_cells("4k3/8/8/8/8/8/p7/1N2K3")
    for suffix in range(256):
        rows.append(mv(promo_white, 0, 15, -1, "a7a8", suffix=bytes((suffix,))))
    for piece in b"qrbnQRBNkpx\0":
        rows += [
            mv(promo_white, 0, 15, -1, "a7b8", suffix=bytes((piece,))),
            mv(promo_black, 1, 15, -1, "a2a1", suffix=bytes((piece,))),
            mv(promo_black, 1, 15, -1, "a2b1", suffix=bytes((piece,))),
        ]
    rows += [
        mv(promo_white, 0, 15, -1, "a7a8", suffix=b"qq"),
        mv(start, 0, 15, -1, "e2e4", suffix=b"q"),
        mv(start, 0, 15, -1, "e3e4"),
        mv(start, 0, 15, -1, "e7e6"),
        mv(start, 1, 15, -1, "e2e4"),
        mv(start, 0, 15, -1, "a1a2"),
        mv(start, 0, 15, -1, "e2e4", mode=0),
        mv(start, 0, 15, -1, "e2e4", mode=1),
    ]
    return rows


def random_cells(rng: random.Random, density: float) -> bytearray:
    return bytearray(
        rng.choice(PIECES.encode()) if rng.random() < density else ord(".")
        for _ in range(64)
    )


def random_move(rng: random.Random) -> bytes:
    cells = random_cells(rng, rng.choice((0.2, 0.4, 0.7)))
    side = rng.randrange(2)
    own = [
        i
        for i, c in enumerate(cells)
        if c != ord(".") and (chr(c).islower() == bool(side))
    ]
    frm = rng.choice(own) if own and rng.random() < 0.9 else rng.randrange(64)
    if rng.random() < 0.3:
        cells[frm] = ord("Pp"[side] if rng.random() < 0.7 else "Kk"[side])
    if cells[frm] in b"Pp" and rng.random() < 0.6:
        step = -8 if cells[frm] == ord("P") else 8
        to = (frm + step * rng.choice((1, 1, 2)) + rng.choice((0, 0, -1, 1))) % 64
    elif cells[frm] in b"Kk" and rng.random() < 0.5:
        frm = 60 if side == 0 else 4
        cells[frm] = ord("Kk"[side])
        to = frm + rng.choice((2, -2))
        cells[frm + (3 if to > frm else -4)] = ord("Rr"[side])
    else:
        to = rng.randrange(64)
    ep = -1 if rng.random() < 0.5 else (to if rng.random() < 0.5 else rng.randrange(64))
    promo = rng.choice(
        (
            0,
            0,
            0,
            ord("q"),
            ord("r"),
            ord("b"),
            ord("n"),
            ord("Q"),
            ord("N"),
            ord("x"),
            rng.randrange(256),
        )
    )
    trailing = 0 if rng.random() < 0.95 else rng.randrange(1, 256)
    board_rules = (
        rules(bytes(cells))
        if rng.random() < 0.8
        else bytes(rng.randrange(256) for _ in range(64))
    )
    mode = rng.choice((3, 3, 3, 1, 0, 2))
    return record(
        bytes(cells),
        side,
        rng.randrange(16) if rng.random() < 0.9 else rng.randrange(256),
        ep,
        b"zz00" + bytes((promo, trailing)),
        frm,
        to,
        mode,
        bytes(rng.randrange(256) for _ in range(5)),
        board_rules,
    )


def random_undo(rng: random.Random) -> bytes:
    cells = random_cells(rng, 0.4)
    undo = bytes(
        (
            rng.randrange(256),
            rng.randrange(64),
            rng.choice(b".PNBRQKpnbrqk"),
            rng.randrange(256),
            rng.randrange(256),
        )
    )
    if rng.random() < 0.3:
        to = undo[1]
        cells[to] = rng.choice(b"PpKk")
    return record(
        bytes(cells),
        rng.randrange(2),
        rng.randrange(16),
        -1,
        b"",
        0,
        0,
        MODE_UNDO_ONLY,
        undo,
    )


def random_snapshot(rng: random.Random) -> bytes:
    cells = random_cells(rng, 0.5)
    snap = bytes(rng.choice(b".PNBRQKpnbrqk?x") for _ in range(64)) + bytes(
        rng.randrange(256) for _ in range(3)
    )
    return record(bytes(cells), 0, 15, -1, b"", 0, 0, MODE_SNAPSHOT, tail=snap)


def run_oracle(oracle: Path, records: list[bytes], tmp: Path) -> list[bytes]:
    (tmp / "oracle.in").write_bytes(b"".join(records))
    subprocess.run(
        [str(oracle), str(tmp / "oracle.in"), str(tmp / "oracle.out")], check=True
    )
    data = (tmp / "oracle.out").read_bytes()
    assert len(data) == REC * len(records)
    return [data[i : i + REC] for i in range(0, len(data), REC)]


def run_z80(
    module: Path, records: list[bytes], tmp: Path, defines: tuple[str, ...]
) -> list[bytes]:
    assembler = required_tool("z80asm")
    emulator = required_tool("z88dk-ticks")
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    frame_helpers = kernels[
        kernels.index("_netchesszx_asm_ld_hl_ix4:") : kernels.index(
            "; Fixed RESTORE RS state kernel."
        )
    ]
    results = []
    for start in range(0, len(records), BATCH):
        batch = records[start : start + BATCH]
        (tmp / "cases.bin").write_bytes(b"".join(batch))
        harness = tmp / "board_apply_vector.asm"
        harness.write_text(
            HARNESS.replace("COUNT", str(len(batch))) + "\n" + frame_helpers,
            encoding="ascii",
        )
        binary = tmp / "board_apply_vector.bin"
        symbols = assemble_vector(
            assembler,
            harness,
            [
                module,
                ROOT / "asm/overlay/board/helpers.asm",
                *sdcc_ix_helpers(assembler),
            ],
            binary,
            ["__SDCC_IX", *(d[2:] for d in defines)],
        )
        result, output, pc, _, _ = execute_vector(
            emulator, binary, symbols, counter=400_000_000
        )
        assert result == 0 and pc == symbol_address(symbols, "test_done"), (
            start,
            result,
            output,
        )
        ram = binary.with_suffix(".ram").read_bytes()
        base = symbol_address(symbols, "cases")
        results += [
            ram[base + i * REC : base + (i + 1) * REC] for i in range(len(batch))
        ]
    return results


def main() -> int:
    rng = random.Random(0xB0A4D11)
    records = directed()
    consistent = len(records)
    records += [random_move(rng) for _ in range(1500)]
    records += [random_undo(rng) for _ in range(300)]
    records += [random_snapshot(rng) for _ in range(60)]
    with tempfile.TemporaryDirectory(prefix="c2asm_board_apply_") as name:
        tmp = Path(name)
        (tmp / "oracle.c").write_text(ORACLE, encoding="ascii")
        oracle = tmp / "oracle.exe"
        subprocess.run(
            [
                "cc",
                "-std=c99",
                "-D__z88dk_fastcall=",
                f"-I{ROOT / 'src'}",
                str(tmp / "oracle.c"),
                "-o",
                str(oracle),
            ],
            check=True,
        )
        want = run_oracle(oracle, records, tmp)
        applied = sum(1 for w in want if w[146] & 12 == 0 and w[147] == 1)
        undone = sum(
            1 for w in want if w[146] & 12 == 0 and w[147] == 1 and w[146] & 3 == 3
        )
        # Anchors: on the consistent directed positions an undo returns to the start.
        for w in want[:consistent]:
            if w[146] & 12 == 0 and w[147] == 1 and w[146] & 3 == 3:
                assert w[279:410] == w[0:131], "undo must return to the start"
        assert applied > 300 and undone > 200, (applied, undone)
        source = ROOT / "src/spectrum/overlay/board_apply_ovl.c"
        for label, defines in TARGETS:
            module = tmp / f"board_apply_{label}.asm"
            compile_unit(required_tool("zcc"), source, module, *defines)
            got = run_z80(module, records, tmp, defines)
            for index, (rec, expected, actual) in enumerate(zip(records, want, got)):
                assert expected == actual, (
                    label,
                    index,
                    rec[:147].hex(),
                    expected[141:].hex(),
                    actual[141:].hex(),
                )
            print(
                f"BOARD apply ASM {label}: {len(records)} cases ({applied} applied, "
                f"{undone} undone) match the host C"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
