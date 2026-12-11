#!/usr/bin/env python3
"""Run the resident spectrum_board_is_legal_move (board.c) on a Z80 against a
C model, with the production move parser and a recording coords stub; also
check the board_apply_trusted overlay context handoff."""

from __future__ import annotations

import os
import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_spectrum_asm_vectors import ROOT, required_tool, sdcc_ix_helpers


def lowram(name: str) -> int:
    text = "".join((ROOT / "src/spectrum" / header).read_text(encoding="utf-8")
                   for header in ("lowram_map.h", "game_lowram.h"))
    return int(re.search(rf"#define {name} (0x[0-9a-fA-F]+)\b", text).group(1), 16)


BOARD = lowram("NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR")
CONTEXT = lowram("NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR")


def kernel(name: str, end: str) -> str:
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    return text[text.index(f"{name}:") : text.index(f"{end}:")]


HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,board_seed
    ld de,{BOARD}
    ld bc,64
    ldir
    ld ix,0x1234
    ld iy,0x5c3a
    ld bc,0x5555
    ld de,0x6666
    ld hl,move_buf
    call _spectrum_board_is_legal_move
    ld a,l
    ld (return_value),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,undo_buf
    push hl
    ld hl,move_buf
    push hl
    call _spectrum_board_apply_trusted_move_with_undo
    pop af
    pop af
    ld a,l
    ld (apply_value),a
    xor a
    ld (test_result),a
test_done:
    jp test_done

_spectrum_board_is_legal_move_coords:
    ld hl,2
    add hl,sp
    ld de,coords_args
    ldi
    ldi
    ld hl,coords_calls
    inc (hl)
    ld a,(coords_result)
    ld l,a
    ld bc,0xdead
    ld de,0xbeef
    ld h,0x5a
    ret

_spectrum_overlay_exec:
    ld hl,{CONTEXT}
    ld de,exec_context
    ld bc,8
    ldir
    pop hl
    pop de
    push hl
    ld (exec_args),de
    ld hl,exec_calls
    inc (hl)
    ld l,0x77
    ret

test_result: DEFB 255
return_value: DEFB 0
apply_value: DEFB 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
coords_calls: DEFB 0
coords_args: DEFW 0
coords_result: DEFB 0
exec_calls: DEFB 0
exec_args: DEFW 0
exec_context: DEFS 8
undo_buf: DEFS 2
board_seed: DEFS 64
move_buf: DEFS 8
"""

START = b"rnbqkbnrpppppppp................................PPPPPPPPRNBQKBNR"
PROMO = b"....k...P..............................................p....K..."

# Pawns one rank short of promotion: the last-rank boundaries.
NEAR = (
    b"....k..." b"........" b"P......." b"........"
    b"........" b".......p" b"........" b"....K..."
)


def parse(move: bytes) -> tuple[int, int] | None:
    """shrink_kernels.asm netchesszx_asm_move_parse_coords."""
    index = []
    for i in (0, 2):
        col = (move[i] - ord("a")) & 0xFF
        row = (ord("8") - move[i + 1]) & 0xFF
        if col >= 8 or row >= 8:
            return None
        index.append(row * 8 + col)
    return None if index[0] == index[1] else (index[0], index[1])


def legal_model(move: bytes, board: bytes) -> tuple[int, int] | None:
    """board.c spectrum_board_is_legal_move up to the coords call."""
    coords = parse(move)
    if coords is None:
        return None
    promo = move[4]
    if ord("A") <= promo <= ord("Z"):
        promo += 32
    if promo != 0 and (move[5] != 0 or promo not in b"qrbn"):
        return None
    frm, to = coords
    to_row = to >> 3
    piece = board[frm]
    if promo != 0 and piece not in b"Pp":
        return None
    if (
        (piece == ord("P") and to_row == 0) or (piece == ord("p") and to_row == 7)
    ) and promo == 0:
        return None
    if (
        (piece == ord("P") and to_row != 0) or (piece == ord("p") and to_row != 7)
    ) and promo != 0:
        return None
    return coords


CASES = (
    [
        (START, b"e2e4", 1),
        (START, b"g1f3", 1),
        (START, b"e2e4", 0),
        (START, b"g1f3q", 1),
        (START, b"e2e4q", 1),
        (START, b"e7e5", 1),
        (START, b"e2e2", 1),
        (START, b"z2e4", 1),
        (START, b"e9e4", 1),
        (START, b"e2", 1),
        (START, b"e3e4", 1),
        (START, b"e3e4q", 1),
    ]
    + [(PROMO, b"a7a8" + bytes((p,)), 1) for p in b"qrbnQRBNkKpxPZ@[ \x80\xd1\xf1"]
    + [(PROMO, b"h2h1" + bytes((p,)), 1) for p in b"qrbnQRBNk"]
    + [
        (PROMO, b"a7a8", 1),
        (PROMO, b"h2h1", 1),
        (PROMO, b"a7a8qq", 1),
        (PROMO, b"a7a8q\x01", 1),
        (PROMO, b"a7b8q", 1),
        (PROMO, b"a7a6q", 1),
        (PROMO, b"h2h3", 1),
        (PROMO, b"h2g1N", 0),
        (PROMO, b"e1e2", 1),
        (PROMO, b"e1d1q", 1),
    (NEAR, b"a6a7", 1), (NEAR, b"a6a7q", 1), (NEAR, b"h3h2", 1),
    (NEAR, b"h3h2q", 1),
        (PROMO, b"e8f8", 1),
    ]
)


def random_cases(count: int) -> list[tuple[bytes, bytes, int]]:
    rng = random.Random(0xB0A7)
    files, ranks = b"abcdefghz", b"123456789"
    cells = b"PPPPpppp....KkQqRrBbNn"
    cases = []
    for _ in range(count):
        board = bytes(rng.choice(cells) for _ in range(64))
        move = bytes(
            (rng.choice(files), rng.choice(ranks), rng.choice(files), rng.choice(ranks))
        )
        move += bytes(rng.choice((b"", b"q", b"N", b"x", b"qq", b"r\x00z")))
        cases.append((board, move, rng.choice((0, 1))))
    return cases


def run_target(label: str, defines: tuple[str, ...]) -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_board_legal_") as name:
        tmp = Path(name)
        board_c = compile_functions(
            "src/spectrum/board/board.c",
            (
                "spectrum_board_is_legal_move",
                "board_apply_trusted",
                "spectrum_board_apply_trusted_move_with_undo",
            ),
            defines,
            tmp,
        )
        assert "(ix" not in board_c.split("_board_apply_trusted:")[0], board_c
        parser = kernel(
            "_netchesszx_asm_move_parse_coords", "_netchesszx_asm_move_syntax_ok"
        )
        # Custom COPT frame loads call the shrink_kernels.asm helpers.
        parser += "PUBLIC _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_ld_hl_ix6, _netchesszx_asm_ld_hl_ixm2, _netchesszx_asm_ld_hl_ixm4, _netchesszx_asm_ld_hl_ixm8, _netchesszx_asm_ld_bc_ix4, _netchesszx_asm_ld_de_ix6, _netchesszx_asm_ld_de_sp2, _netchesszx_asm_ld_hl_ix_d\n" + kernel(
            "_netchesszx_asm_ld_hl_ix4", "_netchesszx_asm_leave_ix")
        vector = Vector(
            tmp,
            "board_legal",
            HARNESS + board_c + parser + "".join(
                path.read_text(encoding="ascii")
                for path in sdcc_ix_helpers(required_tool("z80asm"))
            ),
            [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"],
        )
        cases = CASES + random_cases(60)
        for i, (board, move, result) in enumerate(cases):

            def seed(patch) -> None:
                patch("board_seed", board)
                patch("move_buf", (move + b"\0").ljust(8, b"\xaa"))
                patch("coords_result", bytes((result,)))

            ram = vector.run(seed, counter=100_000)
            want = legal_model((move + b"\0").ljust(8, b"\xaa"), board)
            where = f"is_legal_move {label} {board[:8]!r} {move!r}"
            got_call = ram.byte("coords_calls")
            assert got_call == (want is not None), (where, got_call)
            if want is not None:
                assert tuple(ram.data("coords_args", 2)) == want, (
                    where,
                    ram.data("coords_args", 2),
                )
            assert ram.byte("return_value") == (result if want else 0), where
            assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (where, ram.abi())
            # board_apply_trusted: parsed squares between the two pointers.
            coords = parse((move + b"\0").ljust(8, b"\xaa"))
            assert ram.byte("exec_calls") == (coords is not None), where
            if coords is not None:
                frm, to = coords
                want_ctx = (
                    vector.address("move_buf").to_bytes(2, "little")
                    + bytes((frm >> 3, frm & 7, to >> 3, to & 7))
                    + vector.address("undo_buf").to_bytes(2, "little")
                )
                assert ram.data("exec_context", 8) == want_ctx, (
                    where,
                    ram.data("exec_context", 8),
                )
                assert ram.word("exec_args") == 0x0001, (
                    where,
                    hex(ram.word("exec_args")),
                )
                assert ram.byte("apply_value") == 0x77, where
            else:
                assert ram.byte("apply_value") == 0, where
        return len(cases)


def main() -> int:
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    spxn = Path(os.environ.get("SPXN_DIR", "C:/dev/SpectraNext/driver"))
    if spxn.is_dir():
        targets.append(("SpectraNext", ("-DNETCHESSZX_SPECTRANEXT",
                                        "-DNETCHESSZX_FS_XFS", f"-I{spxn}")))
    else:
        print(f"SpectraNext layout skipped: no SPXN_DIR at {spxn}")
    for label, defines in targets:
        count = run_target(label, defines)
        print(f"Resident board legal-move ASM vector passed ({label}, {count} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
