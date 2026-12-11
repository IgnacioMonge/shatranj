#!/usr/bin/env python3
"""Run the STUDY step redraw, panel window and GOTO walk of study_ovl.c on a Z80.

study_ovl.c is compiled with its ASM board_redraw_move, panel_follow and
Classic goto_step and with STUDY_ASM_KERNELS=0, the C reference. Both run the same
steps, windows and Classic walk passes; the logged redraws and workspace fields
must match byte for byte and the Python model. Every step runs as an apply
(ui_phase 6) and as an undo (5): the vacated square pops before the one the
piece lands on, which the Next's 32 piece sprite slots need, and each step
redraws at least the squares that spectrum_gui_apply_move repaints for the
same move.
Next's batched C GOTO is covered by the host flow and linked STUDY vectors.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    compile_module,
    link_and_run,
)
from test_spectrum_asm_vectors import ROOT

SOURCE = ROOT / "src/spectrum/overlay/study_ovl.c"
WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR, the study arena
UNDO, TOTAL, CURSOR, UI_PHASE, IO_OP, VIEW_VALID, VIEW_ROW, MARKED = (
    413,
    194,
    196,
    201,
    204,
    216,
    220,
    222,
)
IO_OFFSET, REQUEST, OWNER, IO_LEN, MENU_OPEN, TARGET, JUMP = (
    180,
    198,
    199,
    205,
    218,
    436,
    438,
)
STUDY_UI, STUDY_IO, STUDY_READ_CACHE, RECORD_SIZE = 1, 3, 2, 15
NEG_ROWS, NEG_HALF = 432, 434
# The whole panel, and the game's moves area kept above CHAT: totals and
# cursors around each size's window edges.
WINDOWS = (
    (19, (0, 1, 2, 19, 38, 39, 40, 41, 100, 0xFFFF),
     (0, 1, 2, 19, 20, 37, 38, 39, 40, 41)),
    (7, (0, 1, 8, 15, 41, 0xFFFF), (0, 1, 7, 8, 14, 15)),
)

OPS = r"""
op_table:
    DEFW op_poke, op_fill, op_redraw, op_follow, op_walk, op_rows

; DEFB from, to, ui_phase: board_redraw_move() on that undo in that
; phase (6 apply, 5 undo), then an end marker.
op_redraw:
    call fetch
    ld (WS + UNDO), a
    call fetch
    ld (WS + UNDO + 1), a
    call fetch
    ld (WS + UI_PHASE), a
    call _board_redraw_move
    call check_ixiy
    ld a, 0xfd
    call log_a
    jp next_op

; DEFW -rows, -(rows / 2): the panel size for the following windows.
op_rows:
    call fetch_word
    ld (WS + NEG_ROWS), de
    call fetch_word
    ld (WS + NEG_HALF), de
    jp next_op

; DEFW cursor, total, view_row; DEFB view_valid: log L, view_row, marked,
; io_op after panel_follow().
op_follow:
    call fetch_word
    ld (WS + CURSOR), de
    call fetch_word
    ld (WS + TOTAL), de
    call fetch_word
    ld (WS + VIEW_ROW), de
    call fetch
    ld (WS + VIEW_VALID), a
    ld hl, 0x1234
    ld (WS + MARKED), hl
    ld a, 0x55
    ld (WS + IO_OP), a
    call _panel_follow
    ld a, l
    call log_a
    call check_ixiy
    ld hl, (WS + VIEW_ROW)
    call log_hl
    ld hl, (WS + MARKED)
    call log_hl
    ld a, (WS + IO_OP)
    call log_a
    jp next_op

; DEFW cursor, target: goto_step() while jumping; log L, cursor, jump,
; request, owner, ui_phase, io_op, io_len, io_offset and menu_open, after
; the markers the menu and board stubs log.
op_walk:
IF CLASSIC_WALKS
    call fetch_word
    ld (WS + CURSOR), de
    call fetch_word
    ld (WS + TARGET), de
    ld a, 1
    ld (WS + JUMP), a
    ld hl, 0x5555
    ld (WS + IO_OFFSET), hl
    ld (WS + IO_OFFSET + 2), hl
    ld a, 0x55
    ld (WS + REQUEST), a
    ld (WS + OWNER), a
    ld (WS + UI_PHASE), a
    ld (WS + IO_OP), a
    ld (WS + IO_LEN), a
    ld (WS + MENU_OPEN), a
    call _goto_step
    ld a, l
    call log_a
    call check_ixiy
    ld hl, (WS + CURSOR)
    call log_hl
    ld a, (WS + JUMP)
    call log_a
    ld hl, WS + REQUEST
    ld b, 2
    call log_block
    ld a, (WS + UI_PHASE)
    call log_a
    ld hl, WS + IO_OP
    ld b, 2
    call log_block
    ld hl, WS + IO_OFFSET
    ld b, 4
    call log_block
    ld a, (WS + MENU_OPEN)
    call log_a
    jp next_op
ELSE
    jp fail
ENDIF

_spectrum_gui_redraw_board_squares:
    ld a, 0xfc
    jp log_a

_spectrum_gui_hide_menu:
    ld a, 0xfb
    jp log_a

_taboption_set_menu:
    ld de, _taboption_menu
    or a
    sbc hl, de
    ld a, 0xfa
    jr z, set_menu_log
    ld a, 0xf9
set_menu_log:
    jp log_a

_taboption_menu:
    DEFB 0

; (row, col) from the zsdcc stack frame.
_spectrum_gui_redraw_square:
    ld hl, 2
    add hl, sp
    ld a, (hl)
    call log_a
    inc hl
    ld a, (hl)
    jp log_a
"""

OP_REDRAW, OP_FOLLOW, OP_WALK, OP_ROWS = 3, 4, 5, 6

# The C reference copies its 16-bit locals with these zsdcc runtime helpers,
# z88dk libsrc/l/sdcc/____sdcc_2_copy_src_mhl_dst_{bc,de}ix.asm (IX
# variant), kept here because tests/spectrum/z88dk does not vendor them.
COPY_HELPER = r"""
SECTION code_l_sdcc
PUBLIC ____sdcc_2_copy_src_mhl_dst_bcix
____sdcc_2_copy_src_mhl_dst_bcix:
    push de
    ld e, c
    ld d, b
    call ____sdcc_2_copy_src_mhl_dst_deix
    pop de
    ret
PUBLIC ____sdcc_2_copy_src_mhl_dst_deix
____sdcc_2_copy_src_mhl_dst_deix:
    push ix
    ex (sp), hl
    add hl, de
    ex de, hl
    pop hl
    ldi
    ld a, (hl)
    ld (de), a
    inc bc
    ret
"""


def sq(name: str) -> int:
    """a8-first index, as the board undo stores it."""
    return (8 - int(name[1])) * 8 + (ord(name[0]) - ord("a"))


# (from, to, piece moved, extra flag bits on from/to).
STEPS = [
    ("e2", "e4", "P", 0, 0),
    ("e7", "e5", "p", 0, 0),
    ("g1", "f3", "N", 0, 0),
    ("e5", "d6", "P", 0, 0),
    ("d4", "e3", "p", 0, 0),
    ("e4", "d5", "P", 0, 0),
    ("e1", "g1", "K", 0, 0),
    ("e1", "c1", "K", 0, 0),
    ("e8", "g8", "k", 0, 0),
    ("e8", "c8", "k", 0, 0),
    ("e1", "f1", "K", 0, 0),
    ("e1", "d2", "K", 0, 0),
    ("e1", "g2", "K", 0, 0),
    ("e4", "g4", "R", 0, 0),
    ("e4", "c4", "Q", 0, 0),
    ("a7", "a8", "P", 0x80, 0),
    ("b7", "a8", "P", 0x80, 0x40),
    ("h2", "h1", "p", 0xC0, 0xC0),
    ("a1", "h8", "B", 0, 0),
    ("h8", "a1", "B", 0, 0),
]


def model_redraw(frm: int, to: int, apply: bool) -> list[int]:
    """Redraw order: the vacated square before the one a piece lands on."""
    frm &= 0x3F
    to &= 0x3F
    rank, to_col = frm & 0x38, to & 7
    squares = [to, frm] if apply else [frm, to]
    if frm & 7 != to_col:
        squares.append(rank | to_col)
        if frm & 7 == 4 and to & 0x38 == rank and to_col in (6, 2):
            rooks = [rank | (7 if to_col == 6 else 0), rank | ((to_col + 4) >> 1)]
            squares += rooks[::-1] if apply else rooks
    squares = squares[::-1]
    last = {sq: i for i, sq in enumerate(squares)}
    vacated, landed = (frm, to) if apply else (to, frm)
    assert last[vacated] < last[landed], (frm, to, apply)
    return squares


def apply_move_squares(frm: int, to: int, piece: str) -> set[int]:
    frm &= 0x3F
    to &= 0x3F
    out = {frm, to}
    if piece in "Pp" and frm & 7 != to & 7:
        out.add((frm & 0x38) | (to & 7))
    if piece in "Kk" and frm >> 3 == to >> 3 and frm & 7 == 4:
        if to & 7 == 6:
            out |= {(frm & 0x38) | 7, (frm & 0x38) | 5}
        elif to & 7 == 2:
            out |= {(frm & 0x38) | 0, (frm & 0x38) | 3}
    return out


def model_follow(
    cursor: int, total: int, view_row: int, valid: int, rows: int
) -> bytes:
    """The window rule as first written: the game's last window, recentred
    when the row falls in its first half."""
    half = rows // 2
    row = (cursor - 1 if cursor else 0) >> 1
    if valid and (not total or (row - view_row) & 0xFFFF < rows):
        return bytes((0,)) + view_row.to_bytes(2, "little") + b"\x34\x12\x55"
    top = ((total + 1) & 0xFFFF) >> 1
    top = top - rows if top > rows else 0
    if row < top + half:
        top = row - half if row > half else 0
    return bytes((1,)) + top.to_bytes(2, "little") + b"\xff\xff\x06"


def follow_cases() -> list[tuple[int, int, int, int, int]]:
    cases = []
    for rows, totals, edges in WINDOWS:
        for total in totals:
            cursors = set(edges) | {total, max(total - 1, 0)}
            for cursor in sorted(c for c in cursors if c <= total):
                row = (cursor - 1 if cursor else 0) >> 1
                views = {0, row, max(row - rows + 1, 0), max(row - rows, 0), 0xFFF0}
                for view_row in sorted(views):
                    for valid in (0, 1):
                        cases.append((cursor, total, view_row, valid, rows))
    return cases


def model_walk(cursor: int, target: int) -> bytes:
    """One goto_step(): arrive (redraw the board, back to the key wait), or
    read the record to undo (phase 3) or apply (4) toward target."""
    sentinel = b"\x55\x55"
    if cursor == target:
        return (
            b"\xfc\x01" + cursor.to_bytes(2, "little") + b"\x00"
            + bytes((STUDY_UI, STUDY_UI, 2)) + sentinel + b"\x55" * 4 + b"\x55"
        )
    index, phase = (cursor - 1, 3) if cursor > target else (cursor, 4)
    return (
        b"\xfb\xfa\x01" + cursor.to_bytes(2, "little") + b"\x01"
        + bytes((STUDY_IO, STUDY_UI, phase, STUDY_READ_CACHE, RECORD_SIZE))
        + index.to_bytes(4, "little") + b"\x00"
    )


WALKS = [
    (0, 0),
    (5, 5),
    (0, 1),
    (1, 0),
    (10, 3),
    (3, 10),
    (255, 256),
    (256, 255),
    (0x1234, 5),
    (0xFFFE, 0xFFFF),
    (0xFFFF, 0xFFFE),
    (0xFFFF, 0xFFFF),
]


def main() -> None:
    follow = follow_cases()
    lines = []
    for frm, to, _, fflag, tflag in STEPS:
        for phase in (6, 5):
            lines.append(
                f"    DEFB {OP_REDRAW}, {sq(frm) | fflag}, {sq(to) | tflag}, {phase}"
            )
    size = None
    for cursor, total, view_row, valid, rows in follow:
        if rows != size:
            size = rows
            lines.append(
                f"    DEFB {OP_ROWS}\n    DEFW {-rows & 0xFFFF}, {-(rows // 2) & 0xFFFF}"
            )
        lines.append(
            f"    DEFB {OP_FOLLOW}\n    DEFW {cursor}, {total}, {view_row}\n    DEFB {valid}"
        )
    header = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nWS EQU 0x{WS:04x}\nUNDO EQU {UNDO}\n"
        f"TOTAL EQU {TOTAL}\nCURSOR EQU {CURSOR}\nUI_PHASE EQU {UI_PHASE}\n"
        f"IO_OP EQU {IO_OP}\n"
        f"VIEW_VALID EQU {VIEW_VALID}\nVIEW_ROW EQU {VIEW_ROW}\nMARKED EQU {MARKED}\n"
        f"IO_OFFSET EQU {IO_OFFSET}\nREQUEST EQU {REQUEST}\nOWNER EQU {OWNER}\n"
        f"IO_LEN EQU {IO_LEN}\nMENU_OPEN EQU {MENU_OPEN}\nTARGET EQU {TARGET}\n"
        f"JUMP EQU {JUMP}\n"
        f"NEG_ROWS EQU {NEG_ROWS}\nNEG_HALF EQU {NEG_HALF}\n"
    )
    expected = b""
    for frm, to, piece, fflag, tflag in STEPS:
        for phase in (6, 5):
            squares = model_redraw(sq(frm) | fflag, sq(to) | tflag, phase == 6)
            assert apply_move_squares(sq(frm), sq(to), piece) <= set(squares), (frm, to)
            expected += b"".join(bytes((s >> 3, s & 7)) for s in squares) + b"\xfd"
    for case in follow:
        expected += model_follow(*case)
    helpers = (COPY_HELPER,)
    for target, defines in (
        ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",)),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    ):
        walks = WALKS if target == "Classic" else ()
        script = "script:\n" + "\n".join(lines + [
            f"    DEFB {OP_WALK}\n    DEFW {cursor}, {destination}"
            for cursor, destination in walks
        ]) + "\n    DEFB 0\n"
        harness = header + f"CLASSIC_WALKS EQU {int(bool(walks))}\n" + INTERPRETER + OPS + script
        target_expected = expected + b"".join(model_walk(*walk) for walk in walks)
        publics = ("_board_redraw_move", "_panel_follow") + (("_goto_step",) if walks else ())
        logs = {}
        with tempfile.TemporaryDirectory(prefix="c2asm_study_") as name:
            tmp = Path(name)
            for kind, extra in (("asm", ()), ("c", ("-DSTUDY_ASM_KERNELS=0",))):
                module = compile_module(
                    SOURCE, tmp / f"study_{kind}.asm", defines + extra
                )
                assert ("brm_castle" in module) == (kind == "asm")
                assert f"defc _spectrum_study_ws\t=\t0x{WS:04x}" in module
                logs[kind] = link_and_run(
                    tmp,
                    kind,
                    module,
                    harness,
                    publics,
                    (),
                    helpers,
                )
        assert logs["asm"] == logs["c"], f"{target}: ASM and C reference logs differ"
        assert logs["asm"] == target_expected, f"{target}: log differs from the model"
        print(
            f"STUDY step ASM vector passed: {target} "
            f"({len(STEPS)} steps x apply/undo, {len(follow)} windows, "
            f"{len(walks)} Classic walk passes)"
        )


if __name__ == "__main__":
    main()
