from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
GUI_SOURCE = ROOT / "src/spectrum/ui/gui.c"
APP_SOURCE = ROOT / "src/spectrum/app/app.c"
EMPTY = "."
SLOT_LIMIT = 32


def redraw(before, board, order, before_flipped=False, flipped=False):
    slots = {
        63 - index if before_flipped else index
        for index, piece in enumerate(before)
        if piece != EMPTY
    }
    missing = set()
    for logical in order:
        screen = 63 - logical if flipped else logical
        if board[logical] == EMPTY:
            slots.discard(screen)
        elif screen not in slots:
            if len(slots) == SLOT_LIMIT:
                missing.add(logical)
            else:
                slots.add(screen)
    return missing


def main():
    board = list("rnbqkbnrpppppppp................................PPPPPPPPRNBQKBNR")
    board[6 * 8 + 4] = EMPTY
    board[4 * 8 + 4] = "P"
    empty_first = sorted(range(64), key=lambda index: board[index] != EMPTY)

    assert redraw(board, board, range(64), flipped=True) == {1 * 8 + 3}
    assert redraw(board, board, empty_first, flipped=True) == set()

    before = board.copy()  # Undo a7a5 after e2e4: clear a5 before restoring a7.
    before[8] = EMPTY
    before[24] = "p"
    for flipped in (False, True):
        assert redraw(before, board, range(64), flipped, flipped) == {8}
        assert redraw(before, board, empty_first, flipped, flipped) == set()

    source = GUI_SOURCE.read_text(encoding="utf-8")
    start = source.index("static void spectrum_gui_redraw_board_flip_squares")
    end = source.index("\n}", start)
    implementation = source[start:end]
    assert "for (pass = 0u; pass < 2u; ++pass)" in implementation
    assert "!= '.') == pass" in implementation
    redraw_body = source.split("void spectrum_gui_redraw_board_squares(void)", 1)[
        1
    ].split("\n}", 1)[0]
    next_body = redraw_body.split("#ifdef NETCHESSZX_NEXT_BANKING", 1)[1].split(
        "#else", 1
    )[0]
    assert "spectrum_gui_redraw_board_flip_squares();" in next_body

    app = APP_SOURCE.read_text(encoding="utf-8")
    takeback = app.split(
        "static BOARD_APPLY_RESULT apply_takeback_snapshot(void)\n{", 1
    )[1]
    takeback = takeback.split("\n}", 1)[0]
    assert "spectrum_gui_redraw_board_squares();" in takeback
    print("Next FLIP/TAKEBACK sprite-slot model and redraw routing ok")


if __name__ == "__main__":
    main()
