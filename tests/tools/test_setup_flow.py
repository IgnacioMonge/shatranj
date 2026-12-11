"""Cheap contracts for the single-screen Spectrum setup flow.

These checks intentionally inspect the small, stable ASM contracts.  They run
without z88dk and catch the old split-screen/menu-row layout before an artifact
build is attempted.
"""

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from asm_source import read_asm
import re


ROOT = Path(__file__).resolve().parents[2]
MENU = (ROOT / "asm/overlay/menu_config/entry_menu_config.asm").read_text(
    encoding="utf-8"
)
SETUP = (ROOT / "asm/overlay/setup/entry_setup.asm").read_text(encoding="utf-8")
ROWS = (ROOT / "asm/app/setup_rows_layout.inc").read_text(encoding="utf-8")
GUI = (ROOT / "src/spectrum/ui/gui.c").read_text(encoding="utf-8")
SCREEN_ZX = (ROOT / "asm/spectrum/screen.asm").read_text(encoding="utf-8")
SCREEN_NEXT = (ROOT / "asm/next/screen.asm").read_text(encoding="utf-8")


def _equates(source: str, names: tuple[str, ...]) -> dict[str, int]:
    values = {}
    for name in names:
        match = re.search(rf"^\s*{name}\s+EQU\s+(\d+)\s*$", source, re.MULTILINE)
        assert match, f"missing {name}"
        values[name] = int(match.group(1))
    return values


def test_board_swatch_source_tracks_runtime_asset_layout() -> None:
    def asset_layout(screen: str) -> tuple[int, int]:
        base = re.search(
            r"^NETCHESSZX_ASSET_BASE EQU (0x[0-9a-f]+)$", screen, re.MULTILINE
        )
        offset = re.search(
            r"^board_theme_light_attrs EQU NETCHESSZX_ASSET_BASE \+ (\d+)$",
            screen,
            re.MULTILINE,
        )
        assert base and offset
        return int(base.group(1), 16), int(offset.group(1))

    sources = [
        (int(base, 16), int(offset))
        for base, offset in re.findall(
            r"^menu_config_dat_light_attrs EQU (0x[0-9a-f]+) \+ (\d+)$",
            MENU,
            re.MULTILINE,
        )
    ]
    assert sources == [asset_layout(SCREEN_NEXT), asset_layout(SCREEN_ZX)]


def test_single_screen_uses_approved_eleven_row_order() -> None:
    names = (
        "ROW_GAME",
        "ROW_LINK1",
        "ROW_LINK2",
        "ROW_TIME",
        "ROW_COLOR",
        "ROW_NOTATION",
        "ROW_BOARD",
        "ROW_SET",
        "ROW_HINTS",
        "ROW_ACTION",
    )
    expected = {
        "ROW_GAME": 0,
        "ROW_LINK1": 1,
        "ROW_LINK2": 2,
        "ROW_TIME": 4,
        "ROW_COLOR": 5,
        "ROW_NOTATION": 6,
        "ROW_BOARD": 7,
        "ROW_SET": 8,
        "ROW_HINTS": 9,
        "ROW_ACTION": 10,
    }
    # The row numbers live in one layout shared by SETUP, MENU_CONFIG and the
    # row walk.
    assert 'INCLUDE "asm/app/setup_rows_layout.inc"' in MENU
    assert _equates(ROWS, names) == expected
    # SETUP deliberately shares only the rows it needs for navigation; GAME
    # and endpoint aliases are owned by the renderer.
    for name in (
        "ROW_TIME",
        "ROW_COLOR",
        "ROW_NOTATION",
        "ROW_BOARD",
        "ROW_SET",
        "ROW_HINTS",
        "ROW_ACTION",
    ):
        assert name in SETUP


def _option_rows() -> list[tuple[str, str, int, int, int, int, list[str]]]:
    """The ordinary game options on a Classic 3D build: (logical row,
    screen row, label char, marker char, value cells, value count, list)."""
    table = MENU[MENU.index("menu_config_option_rows:") : MENU.index("mc_list_game:")]
    table = re.sub(r"IFDEF NETCHESSZX_BOARD_3D\s*|ENDIF\s*", "", table)
    chars: dict[str, str] = {}
    for symbol, expr in re.findall(r"^(MC_\w+_LABEL_CHAR) EQU ([^;\n]+)$", MENU, re.MULTILINE):
        for known, value in chars.items():
            expr = expr.replace(known, value)
        chars[symbol] = str(eval(expr))
    assert set(chars) == {"MC_LINK_LABEL_CHAR", "MC_RIGHT_LABEL_CHAR", "MC_SOUND_LABEL_CHAR"}, chars
    rows = []
    for match in re.finditer(
        r"DEFB (ROW_\w+), NETCHESSZX_SETUP_SCREEN_ROW_(\w+), ([^,]+), ([^,]+), ([^,]+), (\d+), (\d+)\s*"
        r"DEFW (mc_list_\w+)",
        table,
    ):
        row, screen, choice, label, mark, cells, count, name = match.groups()
        if choice.startswith("MC_REVIEW_ONLY"):
            continue  # The REVIEW layout has its own Z80 render vector.
        for symbol, value in chars.items():
            label = label.replace(symbol, value)
            mark = mark.replace(symbol, value)
        label_col = eval(label)
        mark_col = eval(mark)
        # The first DEFB after the label: Spectranext's LINK, Classic's SET.
        body = re.search(
            rf"^{name}:(?:\s*;[^\n]*)?\s*(?:(?:IFDEF|INCLUDE|ELSE)[^\n]*\s*)*DEFB ([^\n]+)",
            MENU,
            re.MULTILINE,
        )
        texts = re.findall(r'"([^"]*)"', body.group(1))
        rows.append((row, screen, label_col, mark_col, int(cells), int(count), texts))
    return rows


def test_option_rows_show_their_label_and_one_value() -> None:
    # Setup reveals one value per option row, like the taboption: the label
    # at char 0 and the value after its focus marker.  GAME keeps the value
    # at char 6, aligned with CODE/TIME/NAME; COLOR, NOTAT and SET use char 7.
    # LINK continues GAME's screen row at char 14, its value at char 20.
    # HINT continues SET's at char 17 with the value at char 23 (under
    # BOARD's last swatch). COLOR continues NOTAT's line and SOUND VIEW's,
    # the line below, at LINK's char 14 with the value at char 21: NOTAT's
    # columns 14 chars over, the marker on an even char as GAME SETUP's
    # markers are. JOIN hides COLOR and leaves NOTAT whole.
    rows = _option_rows()
    assert [row[0] for row in rows] == [
        "ROW_GAME", "ROW_LINK1", "ROW_NOTATION", "ROW_COLOR", "ROW_VIEW",
        "ROW_AUDIO", "ROW_SET", "ROW_HINTS",
    ]
    marks = {row[0]: (row[2], row[3]) for row in rows}
    assert marks["ROW_GAME"] == (0, 5)
    assert marks["ROW_LINK1"] == (14, 19)
    for name in ("ROW_NOTATION", "ROW_VIEW", "ROW_SET"):
        assert marks[name] == (0, 6), name
    assert marks["ROW_HINTS"] == (17, 22)
    assert marks["ROW_COLOR"] == marks["ROW_AUDIO"] == (14, 20)
    assert rows[1][1] == rows[0][1] == "GAME"
    assert rows[3][1] == rows[2][1] == "COLOR"
    assert rows[5][1] == rows[4][1] == "VIEW"
    assert rows[7][1] == rows[6][1] == "SET"
    assert re.search(r'^mc_list_game:\s*DEFB "GAME", 0, "CREATE", 0, "JOIN", 0, "REVIEW", 0$', MENU, re.MULTILINE)
    assert re.search(
        r'^mc_list_link:\s*IFDEF NETCHESSZX_SPECTRANEXT\s*'
        r'DEFB "LINK", 0, "MQTT", 0, "DIRECT", 0, "MATCH", 0\s*ELSE\s*'
        r'(?:;[^\n]*\s*)?DEFB "LINK", 0, "DIRECT", 0, "MQTT", 0\s*ENDIF',
        MENU,
        re.MULTILINE,
    ), "mc_list_link"
    assert re.search(r'^mc_list_notation:\s*DEFB "NOTAT", 0, "COORD", 0, "SAN", 0$', MENU, re.MULTILINE)
    assert re.search(r'^mc_list_view:\s*DEFB "VIEW", 0, "2D", 0, "3D", 0$', MENU, re.MULTILINE)
    assert re.search(r'^mc_list_audio:[^\n]*\s*DEFB "SOUND", 0, "ON", 0, "OFF", 0$', MENU, re.MULTILINE)
    next_sets = (ROOT / "assets/next/piece_set_menu.asm").read_text(encoding="utf-8")
    assert 'DEFB "SET", 0, "CALIF", 0, "MPCHESS", 0, "TOTOY", 0' in next_sets
    assert re.search(r'^\s*DEFB "SET", 0, "BERRY", 0, "SPICY", 0, "PIXEL", 0$', MENU, re.MULTILINE)
    assert re.search(r'^mc_list_set_3d:\s*DEFB "SET", 0, "CLASSIC", 0, "ISOMET", 0, "SCULPT", 0$', MENU, re.MULTILINE)
    assert re.search(r'^mc_list_hints:\s*DEFB "HINT", 0, "OFF", 0, "ON", 0$', MENU, re.MULTILINE)
    # The old multi-value lines and their painters are gone.
    for old in (
        "menu_config_line_game", "menu_config_line_link", "menu_config_line_notation",
        "menu_config_paint_binary", "menu_config_setup_screen_row",
        "_menu_config_piece_set_options_asm", "menu_config_game_create_mqtt",
    ):
        assert old not in MENU, old


def test_option_values_fit_after_their_focus_markers() -> None:
    # Char i of a Setup line sits at half-column 37 + i, in attribute cell
    # (i + 1) // 2 of the panel.  The marker shares the value's first cell on
    # GAME/LINK and has its own cell elsewhere; the label stays left of it.
    # LINK's DIRECT ends at char 25 (half-column 62), in the panel's last cell.
    rows = _option_rows()
    for row, _screen, label_col, mark_col, cells, count, texts in rows:
        label, values = texts[0], texts[1:]
        if row == "ROW_LINK1":
            # Spectranext's list (read here) adds MATCH; mc_load counts it.
            assert count == 2 and len(values) == 3, row
        elif row == "ROW_SET":
            assert count == len(values) == 3, row
        else:
            assert count == len(values), row
        first = mark_col // 2 + 1
        assert (label_col + len(label)) // 2 < (mark_col + 1) // 2, row
        for value in values:
            last = mark_col + len(value)
            assert last <= 2 * (first + cells - 1), (row, value)
            assert last <= 26, (row, value)
    # GAME's, NOTAT's and SET's value spans end before the label that
    # continues their line, for every set name (2D, 3D and Next).
    game, link = rows[0], rows[1]
    assert 2 * (game[3] // 2 + game[4]) < link[2]
    # LINK's last value cell (first mark // 2 + 1) is the panel's 14th, 13.
    assert link[3] // 2 + link[4] == 13
    notat, color, view, sound, set_row, hint = rows[2:8]
    assert 2 * (notat[3] // 2 + notat[4]) < color[2]
    assert 2 * (view[3] // 2 + view[4]) < sound[2]
    # COLOR's last value cell is the panel's last, as LINK's.
    assert color[3] // 2 + color[4] == 13
    assert 2 * (set_row[3] // 2 + set_row[4]) < hint[2]
    names = re.findall(r'"([^"]*)"', MENU[MENU.index("mc_list_set_3d:"):MENU.index("mc_list_hints:")])[1:]
    next_sets = (ROOT / "assets/next/piece_set_menu.asm").read_text(encoding="utf-8")
    names += re.findall(r'"([^"]*)"', next_sets)[1:]
    for name in set_row[6][1:] + names:
        assert set_row[3] + len(name) <= 2 * (set_row[3] // 2 + set_row[4]), name
    # Spectranext's third LINK value follows the firmware.
    load = MENU[MENU.index("mc_load:") : MENU.index("mc_values:")]
    assert "LINK_MATCH_OK" in load


def test_shared_lines_repaint_together_and_clear_below() -> None:
    # GAME and LINK share a line as SET and HINT and NOTAT and COLOR do:
    # either mask bit repaints both, through the one mc_pair the text and
    # attribute passes call. VIEW and SOUND hold NOTAT's bit.
    pair = MENU[MENU.index("; HL = a mask's high byte:") : MENU.index("; DE = line: screen row")]
    assert "MC_PAIR_BITS EQU (1 << (ROW_SET - 8)) | (1 << (ROW_HINTS - 8))" in pair
    assert "ASSERT MC_PAIR_BITS == ((1 << ROW_GAME) | (1 << ROW_LINK1))" in pair
    assert ("call mc_pair_byte\n    dec hl\n"
            "    ld c, (1 << ROW_COLOR) | (1 << ROW_NOTATION)\n"
            "    call mc_pair_c\nmc_pair_byte:") in pair
    # Clearing from LINK (row 1) starts below GAME's line; from the endpoint
    # (row 2) at its own line; PORT (3) and TIME (4) at TIME's line. The
    # clear tail adds the info panel's line base, as the resident
    # _spectrum_info_clear_tail does, so its callers pass the line minus one.
    layout = (ROOT / "src/spectrum/ui/layout_zx.h").read_text(encoding="utf-8")
    values = {
        name: int(value, 0)
        for name, value in re.findall(r"#define (NETCHESSZX_SETUP_\w+) (\w+)u", layout)
    }
    base = int(re.search(r"#define NETCHESSZX_INFO_SETUP_LINE_BASE_ROW (\d+)u", layout)[1])
    assert base == values["NETCHESSZX_SETUP_CLEAR_TAIL_ROW_OFFSET"] + 1
    clear_tail = MENU[MENU.index("menu_config_clear_tail:") : MENU.index("menu_config_clear_row:")]
    assert "add a, NETCHESSZX_INFO_SETUP_LINE_BASE_ROW" in clear_tail
    assert "DEFC menu_config_clear_tail = _spectrum_info_clear_tail" in MENU
    clear = MENU[MENU.index("menu_config_render_clear_normal:") : MENU.index("menu_config_render_clear:")]
    assert "cp ROW_TIME + 1" in clear and "add a, 1\n    rra" in clear
    assert "add a, NETCHESSZX_SETUP_GAME_ROW_OFFSET - 1" in clear
    assert "ld a, NETCHESSZX_SETUP_CLEAR_ACTION_FROM - 1" in MENU
    screen = {row: (row + 1) // 2 + base for row in range(5)}
    assert screen == {
        0: values["NETCHESSZX_SETUP_SCREEN_ROW_GAME"],
        1: values["NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT"],
        2: values["NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT"],
        3: values["NETCHESSZX_SETUP_SCREEN_ROW_TIME"],
        4: values["NETCHESSZX_SETUP_SCREEN_ROW_TIME"],
    }
    offset = values["NETCHESSZX_SETUP_GAME_ROW_OFFSET"]
    assert 5 + offset - 1 + base == values["NETCHESSZX_SETUP_SCREEN_ROW_COLOR"]
    assert 8 + offset - 1 + base == values["NETCHESSZX_SETUP_SCREEN_ROW_SET"]
    assert (values["NETCHESSZX_SETUP_CLEAR_ACTION_FROM"] - 1 + base
            == values["NETCHESSZX_SETUP_SCREEN_ROW_ACTION"])
    # INPUT_EDIT: the endpoint (rows 2-3) on its row, CODE lines too.
    edit = (ROOT / "asm/overlay/input_edit/setup_edit_line.asm").read_text(encoding="utf-8")
    assert 2 + values["NETCHESSZX_SETUP_SCREEN_ROW_BASE"] == values["NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT"]
    assert edit.count("DEFB NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, \"CODE  ") == 2
    assert "SCREEN_ROW_LINK" not in edit + MENU


def test_game_is_preserved_when_incrementally_painting_non_game_rows() -> None:
    assert "menu_config_render_apply:" in MENU
    assert "_menu_config_render_ovl_entry" in MENU
    incremental = MENU[
        MENU.index("menu_config_render_incremental:") : MENU.index(
            "menu_config_render_force:"
        )
    ]
    assert "_spectrum_info_show_setup" not in incremental
    assert "menu_config_render_dirty" in incremental
    assert "menu_config_draw_game_keep" not in MENU


def test_persistence_dirty_mask_excludes_per_game_choices() -> None:
    # Setup may dirty connection rows, but game-only choices must carry a zero
    # force mask.  Keep this as a source contract until a target harness exists.
    app = (ROOT / "src/spectrum/ui/setup.h").read_text(encoding="utf-8")
    assert "SETUP_CHOICE_COLOR 2u" in app
    assert "SETUP_CHOICE_NOTATION 3u" in app
    assert "SETUP_CHOICE_TIME 6u" in app
    assert "config_dirty" in app


def test_time_and_action_repaints_are_independently_routed() -> None:
    app = (ROOT / "src/spectrum/ui/setup.c").read_text(encoding="utf-8")
    edit = app[
        app.index("if (flags & NETCHESSZX_SETUP_FLAG_EDIT)") : app.index(
            "session_setup_sync_board_view();"
        )
    ]
    time = (ROOT / "asm/overlay/time_config/entry_time_config.asm").read_text(
        encoding="utf-8"
    )
    assert "NETCHESSZX_SETUP_FLAG_TIME_UI |" in edit
    assert "NETCHESSZX_SETUP_FLAG_ACTION_UI" in edit
    assert edit.count("netchesszx_setup_time_ui();") == 1
    assert "FLAG_TIME_UI    EQU 0x10" in time
    assert "FLAG_ACTION_UI  EQU 0x20" in time
    ui = time[time.index("_time_config_ui_ovl_entry:") : time.index("tc_ui_time:")]
    assert "bit 4, a" in ui
    assert "bit 5, a" in ui


def test_piece_preview_does_not_wait_between_pairs() -> None:
    assert "reveal_board_piece_pairs(1u);" in GUI
    start = GUI.index("static void reveal_board_piece_pairs(")
    body = GUI[start : GUI.index("\n}\n", start)]
    # Only the per-pair step waits; nothing waits between the two passes.
    assert body.count("wait_frames(") == 2
    assert body.count("wait_frames(step);") == 2


def test_piece_set_switch_redraws_every_square() -> None:
    # A game or review holds pieces off the home ranks the reveal paints.
    ovl = (ROOT / "src/spectrum/overlay/gui_log_ovl.c").read_text(encoding="utf-8")
    for source, head in ((GUI, "void spectrum_gui_morph_board_pieces(void)"),
                         (ovl, "uint8_t gui_log_morph_board_ovl(")):
        start = source.index(head)
        body = source[start : source.index("\n}\n", start)]
        assert "spectrum_gui_redraw_board_squares();" in body
        assert "reveal" not in body


def test_rtc_is_probed_by_default_with_utc_available() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    load = app.index("config_state = netchesszx_config_load_overlay();")
    setup = app.index("connection_setup:", load)
    assert "netchesszx_timezone = NETCHESSZX_TIME_RTC;" in app[load:setup]

    time = (ROOT / "asm/overlay/time_config/entry_time_config.asm").read_text(
        encoding="utf-8"
    )
    assert 'DEFB NETCHESSZX_SETUP_SCREEN_ROW_TIME, "TIME  RTC       UTC "' in time
    select = time[time.index("tc_time_select:") : time.index("tc_begin_edit:")]
    assert select.count("tc_begin_edit") == 2
    assert "tc_parse_timezone" not in select


def test_rtc_probe_does_not_patch_its_own_code() -> None:
    time = (ROOT / "asm/overlay/time_config/entry_time_config.asm").read_text(
        encoding="utf-8"
    )
    assert "ld (tc_rtc_rx_mask + 1), a" not in time
    assert "ld (CTX_FLAGS), a" in time
    assert "and d" in time


def test_time_change_uses_local_shift_or_resyncs_the_selected_source() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    time = (ROOT / "asm/overlay/time_config/entry_time_config.asm").read_text(
        encoding="utf-8"
    )
    define = time[time.index("tc_define_time:") : time.index("tc_action_key:")]
    handler = app[
        app.index("void spectrum_setup_apply_timezone(") :
        app.index("static uint8_t session_setup_run(")
    ]
    assert "IFDEF NETCHESSZX_NEXT" not in define
    assert "ld (CTX_ACTION), a" in define
    # NAME follows TIME on screen; it is valid for both CREATE and JOIN.
    assert "ld a, ROW_NAME" in define
    assert "spectrum_link_clock_retry_cancel();" in handler
    assert "netchesszx_setup_time_commit()" in handler
    assert "spectrum_app_shift_clock(" in handler
    assert "(void)clock_sync_run();" in handler
    assert "spectrum_link_clock_retry_start();" in handler
    assert "else if (!(setup_restart_requested & SETUP_LINK_OFFLINE_BIT)) {\n                spectrum_link_clock_retry_start();\n            }" in handler
    assert "preflight_clock_run" not in handler

    setup_call = app.rindex(
        "config_state = session_setup_run(config_state, (uint8_t)!link_offline);")
    before_setup = app[app.rindex("while (!connection_preflight_run", 0,
                                   setup_call) : setup_call]
    after_setup = app[setup_call : app.rindex("if (netchesszx_session_identity_host_color_ready())")]
    assert "netchesszx_timezone != warm_restart" not in after_setup
    assert "preflight_clock_run" not in after_setup
    assert "spectrum_link_clock_retry_start();" in before_setup
    assert "spectrum_link_clock_retry_cancel();" in after_setup

    setup_loop = app[
        app.index("static uint8_t session_setup_run") :
        app.index("static uint8_t input_has_text")
    ]
    assert "spectrum_net_runtime_wait_frame();" in setup_loop

    lobby_wanted = app[
        app.index("static uint8_t setup_lobby_wanted(") :
        app.index("static uint8_t session_setup_run(")
    ]
    assert "spectrum_setup_view.visible_mask & (1u << SETUP_ROW_LINK_SECOND)" in lobby_wanted
    # A code dropped by a controller failure must repaint when the next
    # registration reports one.
    sync_at = app.index("static void setup_lobby_sync(")
    lobby_sync = app[sync_at : app.index("static void setup_lobby_finish(", sync_at)]
    no_code = lobby_sync[
        lobby_sync.index("if (netchesszx_match_code[0] == '\\0') {") :
        lobby_sync.index("} else if (!setup_lobby_shown) {")
    ]
    assert "setup_lobby_shown = 0u;" in no_code
    review_open = app[
        app.index("uint8_t spectrum_setup_review(") :
        app.index("static uint8_t review_reason_shown;")
    ]
    assert "setup_lobby_finish(0u);" in review_open


def test_clock_preflight_messages_are_classic_and_next_only() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    clock_ui_start = app.index(
        "#ifndef NETCHESSZX_SPECTRANEXT\nstatic void preflight_clock_line"
    )
    clock_ui = app[clock_ui_start : app.index("#endif", clock_ui_start)]
    assert clock_ui.index("CLOCK WAIT") < clock_ui.index("clock_sync_run()")
    assert clock_ui.index("clock_sync_run()") < clock_ui.index("CLOCK OK")
    assert "CLOCK FAIL" in clock_ui

    connection = app[
        app.index("static uint8_t connection_preflight_run") :
        app.index("static void status_show_phase")
    ]
    assert "#ifdef NETCHESSZX_SPECTRANEXT" in connection
    assert "preflight_clock_run();" in connection


def test_board_preview_skips_only_the_unchanged_theme() -> None:
    app = (ROOT / "src/spectrum/ui/setup.c").read_text(encoding="utf-8")
    handler = app[
        app.index("if (force_dirty & SETUP_MASK_BOARD)") :
        app.index("if (action == NETCHESSZX_SETUP_ACTION_SET)")
    ]
    assert "volatile uint8_t board_theme = setup_focus_board_theme;" in handler
    assert "netchesszx_board_theme_index != board_theme" in handler
    assert "spectrum_presentation_apply_theme(board_theme);" in handler
    assert "NETCHESSZX_NEXT" not in handler


def test_classic_theme_switch_repaints_only_attributes() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    screen = read_asm(ROOT / "asm/spectrum/screen.asm")
    handler_start = app.index("static void menu_visual_refresh(")
    handler = app[
        handler_start : app.index("static uint8_t process_local_key(", handler_start)
    ]
    draw_square = screen[
        screen.index("draw_one_board_square:") :
        screen.index("clear_square_pixels_2x2:")
    ]
    theme_start = screen.index("_netchesszx_board_theme_apply:")
    classic_apply = (ROOT / "asm/spectrum/board_theme.inc").read_text()

    assert handler.index("movement_hints_clear();") < handler.index(
        "spectrum_presentation_apply_theme("
    )
    assert handler.index("spectrum_presentation_apply_theme(") < handler.index(
        "cursor_sync_hints_and_show();"
    )
    hints_start = app.index("static void cursor_sync_hints_and_show(")
    hints = app[hints_start:app.index("static void input_stop_and_show_cursor(", hints_start)]
    assert hints.index("cursor_request_hints();") < hints.index("cursor_show();")
    policy = (ROOT / "src/spectrum/ui/presentation_zx.h").read_text()
    assert "#define spectrum_presentation_apply_theme(theme) netchesszx_board_theme_apply(theme)" in policy
    assert "call z, clear_square_pixels_2x2" not in draw_square
    assert draw_square.index("call set_square_attr_2x2") < draw_square.index(
        "cp RENDER_ATTRS_ONLY"
    )
    assert draw_square.index("jp nz, draw_piece_sprite_16x16") < draw_square.index(
        "jp clear_square_pixels_2x2"
    )
    assert "ld a, RENDER_ATTRS_ONLY" in classic_apply
    assert "call draw_board" in classic_apply
    assert "jp restore_board_frame_attrs" in classic_apply
    assert "draw_board_frame" not in classic_apply


def test_mirrorshift_loader_cache_guard_precedes_io() -> None:
    for relative in (
        "asm/esxdos/overlay_loader.asm",
        "asm/next/overlay_loader_next.asm",
    ):
        source = (ROOT / relative).read_text(encoding="utf-8")
        guard = source.index("ovl_ensure_loaded:")
        load = source.index("ovl_load:", guard)
        prefix = source[guard:load]
        assert "_spectrum_overlay_loaded_id" in prefix
        assert "jr nz, ovl_load" in prefix
        assert "ret" in prefix
        assert "ovl_read" in source[load:] or "next_copy_bundle_ei" in source[load:]


def test_file_erase_requires_confirmation_and_refreshes_browser() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    pick = app[
        app.index("static uint8_t fileui_process_key") :
        app.index('#include "spectrum/app/game_move.inc"')
    ]
    key_handler = app.index("static uint8_t process_local_key")
    confirm_start = app.index("if (confirm_action != CONFIRM_NONE)", key_handler)
    confirm = app[
        confirm_start : app.index("SESSION_PEER_GATE(",
                                  confirm_start)
    ]

    assert "confirm_action = CONFIRM_FILE_ERASE;" in pick
    assert "spectrum_saveload_erase" not in pick
    assert "confirm_action == CONFIRM_FILE_ERASE" in confirm
    normalize = confirm.index("if (confirm_action == CONFIRM_FILE_ERASE)")
    accept = confirm.index("if (key == 'y')")
    reject = confirm.index("else if (key == 'n')")
    assert normalize < accept < reject
    assert "key = netchesszx_confirm_key_alias(key);" in confirm[normalize:accept]
    host_alias = app[
        app.index("static uint8_t netchesszx_confirm_key_alias") :
        app.index("#else", app.index("static uint8_t netchesszx_confirm_key_alias"))
    ]
    assert "key == 13u || key == ' '" in host_alias
    assert "key == 0x8au" in host_alias
    erase = confirm[
        confirm.index("if (confirm_action == CONFIRM_FILE_ERASE)", accept) :
        confirm.index("if (confirm_action == CONFIRM_DISCONNECT)", accept)
    ]
    assert "fileui_erase_selected()" in erase
    helper = app.split("static uint8_t fileui_erase_selected(void)", 1)[1].split("static void fileui_io_error", 1)[0]
    assert helper.index("spectrum_saveload_erase(") < helper.index("spectrum_fileui_erase_completed(") < helper.index("spectrum_fileui_rerender(")
    assert "goto reject_confirm;" in erase
    assert "if (erased == SPECTRUM_FILEUI_ACT_FAIL)" in erase
    assert "about_restore_game();" in erase
    assert "notify_error(spectrum_app_overlay_load_error);" in erase


def test_file_refresh_errors_leave_the_browser() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    review = app[app.index("static void setup_review_key"):app.index("static uint8_t session_setup_run")]
    game = app[app.index("static uint8_t fileui_process_key"):app.index('#include "spectrum/app/game_move.inc"')]
    save = app[app.index("static void fileui_save_selected(void)"):app.index("static void fileui_overwrite_prompt(void)")]
    assert "action = fileui_erase_selected();" in review
    assert "if (action == SPECTRUM_FILEUI_ACT_FAIL)" in review
    assert "setup_review_close();" in review
    assert "notify_error(spectrum_app_overlay_load_error);" in review
    assert "fileui_save_selected();" in game
    assert "if (!spectrum_fileui_rerender())" in save
    assert "about_restore_game();" in save
    assert "notify_error(spectrum_app_overlay_load_error);" in save


def test_file_browser_allows_notice_row_rendering() -> None:
    gui = (ROOT / "src/spectrum/ui/gui.c").read_text(encoding="utf-8")
    notify = gui[
        gui.index("void notify_internal") :
        gui.index("void spectrum_gui_notify(")
    ]
    tick = gui[
        gui.index("void spectrum_gui_present_tick") :
        gui.index("void spectrum_gui_reset_moves")
    ]

    assert "if (about_visible == 1u)" in notify
    assert "if (about_visible != 0u)" not in notify
    assert "if (about_visible != 1u)" in tick
    assert "if (about_visible == 0u)" not in tick
    assert gui.count("about_visible == 1u") == 1
    # The second use keeps the turn label off the About band (row 3).
    assert gui.count("about_visible != 1u") == 2


def test_direct_wait_failure_relistens_outside_spectranext() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    main = app[app.index("int main(void)"):]
    block = main[main.index("wait_rc = spectrum_link_wait_pc_connect();"):
                 main.index("if (wait_rc) {")]
    failed = block.index("if (wait_rc == SPECTRUM_LINK_FAILED) {")
    assert failed < block.index("#ifdef NETCHESSZX_SPECTRANEXT")
    tail = block[failed:]
    assert tail.index("retry_after_error(msg_connect_failed)") < tail.index("#ifdef NETCHESSZX_SPECTRANEXT")
    assert "continue;" in tail[tail.index("#ifdef NETCHESSZX_SPECTRANEXT"):tail.index("#else")]
    assert "break;" in tail[tail.index("#else"):tail.index("#endif")]


def test_preflight_break_enters_setup_offline() -> None:
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    main = app[app.index("int main(void)"):]
    loop_at = main.index("while (!connection_preflight_run(warm_restart)) {")
    setup_at = main.index(
        "config_state = session_setup_run(config_state, (uint8_t)!link_offline);")
    assert main.index("if (!link_offline) {") < loop_at
    loop = main[loop_at:setup_at]
    assert "if (retry_after_error(preflight_retry_msg)) {" in loop
    assert loop.index("link_offline = 1u;") < loop.index("break;")
    assert "if (!link_offline && !spectrum_net_runtime_clock_ready()) {" in loop
    after = main[setup_at:main.index("if (netchesszx_session_identity_host_color_ready())")]
    retry = after.index("if (link_offline && !connection_preflight_run(0u)) {")
    assert after.index("spectrum_link_clock_retry_cancel();") < retry
    assert retry < after.index("goto cancel_to_setup;") < after.index("link_offline = 0u;")


def test_room_broker_letters_agree_across_targets() -> None:
    """Room letters C, D, E name the same brokers on Spectrum and Qt."""
    qt = (ROOT / "src/pc/client/desktop_transport_codec.cpp").read_text(encoding="utf-8")
    connect = (ROOT / "src/spectrum/overlay/mqtt_connect_ovl.c").read_text(encoding="utf-8")
    edit = (ROOT / "asm/overlay/input_edit/setup_edit_line.asm").read_text(encoding="utf-8")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    table = re.search(r"kMqttBrokerHosts\[\] = \{([^}]*)\}", qt)
    assert table, "Qt broker table"
    hosts = re.findall(r'"([^"]+)"', table.group(1))
    assert len(hosts) == 3
    # C is the build's MQTT_HOST, HiveMQ by default.
    assert re.search(rf"^MQTT_HOST \?= {re.escape(hosts[0])}$", makefile, re.MULTILINE)
    for letter, host in zip("de", hosts[1:]):
        assert f'mqtt_broker_{letter}[] = "{host}";' in connect, host
        assert re.search(rf'mca_str_broker_{letter}:\s*DEFM "{re.escape(host)}"', connect), host
    names = re.search(r"setup_edit_brokers:\s*DEFB ([^\n]*)", edit)
    assert names and names.group(1).count('", 0') == len(hosts)
