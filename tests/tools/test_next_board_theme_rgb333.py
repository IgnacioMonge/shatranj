#!/usr/bin/env python3
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from asm_source import read_asm
from gen_overlay_defs import parse_map


ROOT = Path(__file__).resolve().parents[2]
SCREEN = ROOT / "asm" / "spectrum" / "screen.asm"
LOADER = ROOT / "asm" / "next" / "overlay_loader_next.asm"
GRAPHICS_BANK = ROOT / "asm" / "next" / "graphics_bank_next.asm"
GRAPHICS_LAYOUT = ROOT / "asm" / "next" / "extension_bank_layout.asm"
UI_THEME = ROOT / "assets/next/ui_theme.asm"
BUILD_SPRITES = ROOT / "tools" / "build_next_piece_sprites.py"
SPRITE_PALETTE_BIN = ROOT / "assets" / "next" / "lichess_sprite_palette.bin"
SPRITE_BIN = ROOT / "assets" / "next" / "lichess_piece_sprites.bin"
MENU_CONFIG = ROOT / "asm" / "overlay" / "menu_config" / "entry_menu_config.asm"
SETUP = ROOT / "asm" / "overlay" / "setup" / "entry_setup.asm"
APP = ROOT / "src" / "spectrum" / "app" / "app.c"


def block(text: str, start: str, end: str) -> str:
    return text[text.rindex(start) : text.index(end, text.rindex(start))]


class NextBoardThemeRgb333Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.screen = read_asm(ROOT / "asm/next/screen.asm")
        self.classic = read_asm(SCREEN)
        self.loader = LOADER.read_text(encoding="utf-8")
        self.graphics_bank = GRAPHICS_BANK.read_text(encoding="utf-8")
        self.graphics_layout = GRAPHICS_LAYOUT.read_text(encoding="utf-8")
        self.ui_theme = UI_THEME.read_text(encoding="ascii")
        self.build_sprites = BUILD_SPRITES.read_text(encoding="utf-8")
        self.sprite_palette_bin = SPRITE_PALETTE_BIN.read_bytes()
        self.sprite_bin = SPRITE_BIN.read_bytes()
        self.menu_config = MENU_CONFIG.read_text(encoding="utf-8")
        self.setup = SETUP.read_text(encoding="utf-8")
        self.app = APP.read_text(encoding="utf-8")

    def test_exact_rgb333_pairs_and_private_attributes(self) -> None:
        self.assertIn("NEXT_BOARD_COORD_LINE_ATTR EQU 0x81", self.screen)
        self.assertIn("NEXT_BOARD_COORD_SELECTED_ATTR EQU 0x8a", self.screen)
        table = block(
            self.screen,
            "next_board_coord_rgb333:",
            "next_board_coord_rgb333_end:",
        )
        values = [int(value, 16) for value in re.findall(r"0x([0-9a-fA-F]{2})", table)]
        self.assertEqual(
            values,
            [
                0xBB,
                0x00,
                0x4E,
                0x01,
                0xFF,
                0x00,
                0x95,
                0x01,
                0xFA,
                0x01,
                0xB1,
                0x01,
                0xD1,
                0x00,
                0x88,
                0x01,
            ],
        )

        frame = block(
            self.screen,
            "restore_board_frame_attrs:",
            "draw_one_board_square:",
        )
        self.assertIn("call board_light_line_attr", frame)
        self.assertIn("ld a, NEXT_BOARD_COORD_LINE_ATTR", frame)

    def test_next_hint_dots_drop_bright_without_changing_ink(self) -> None:
        hint = block(
            self.screen,
            "render_square_hint_loaded:",
            "_spectrum_render_square_mark:",
        )
        self.assertIn("and 0x38", hint)
        self.assertIn("ld a, (mark_mode)", hint)
        self.assertIn("HINT_RGB = (204, 186, 48)", self.build_sprites)
        self.assertIn('MARKER_HINT_KEY = "hint-dark-1"', self.build_sprites)

    def test_marker_refresh_does_not_overwrite_piece_patterns(self) -> None:
        self.assertIn(
            "SOURCE_MARKER_PATTERN_BASE = (\n"
            "    PIECE_SETS * PIECES_PER_SET + BOARD_THEMES * BOARD_TILES_PER_THEME\n"
            ")",
            self.build_sprites,
        )
        self.assertIn(
            "offset = SOURCE_MARKER_PATTERN_BASE * SPRITE_SIZE * SPRITE_SIZE",
            self.build_sprites,
        )
        for piece_index, marker_index in zip(range(22, 26), range(46, 50)):
            with self.subTest(piece_index=piece_index):
                self.assertNotEqual(
                    self.sprite_bin[piece_index * 256 : (piece_index + 1) * 256],
                    self.sprite_bin[marker_index * 256 : (marker_index + 1) * 256],
                )

    def test_palette_is_live_before_private_attributes_are_painted(self) -> None:
        initial = block(
            self.screen,
            "_spectrum_render_board:",
            "_spectrum_render_board_area:",
        )
        # The initial paint syncs the palette, then jumps to the shared tail
        # that paints the coordinates.
        self.assertLess(
            initial.index("call next_board_coord_palette_sync"),
            initial.index("jr render_board_area_tail"),
        )
        tail = block(self.screen, "render_board_area_tail:", "jp draw_board_frame")
        self.assertIn("call draw_board_coords", tail)
        apply_theme = block(
            self.screen,
            "_netchesszx_board_theme_apply:",
            "compute_screen_base:",
        )
        self.assertLess(
            apply_theme.index("call next_board_coord_palette_sync"),
            apply_theme.index("call restore_board_frame_attrs"),
        )
        self.assertNotIn("NEXTREG_ULA_CONTROL", apply_theme)

    def test_clean_classic_canvas_skips_redundant_square_clears(self) -> None:
        initial = block(
            self.classic,
            "_spectrum_render_board:",
            "_spectrum_render_board_area:",
        )
        restore = block(
            self.classic,
            "_spectrum_restore_game_center:",
            "restore_game_center_canvas:",
        )
        clean = block(self.classic, "draw_board_clean:", "draw_board:")

        # The initial paint shares the restore path's clean tail.
        self.assertIn("jr render_board_clean_tail", initial)
        self.assertLess(
            restore.index("render_board_clean_tail:"),
            restore.index("call draw_board_clean"),
        )
        self.assertIn("inc (hl)", clean)
        self.assertIn("call draw_board", clean)
        self.assertIn("dec (hl)", clean)

    def test_sent_cursor_move_does_not_clear_hints_twice(self) -> None:
        transitions = (ROOT / "src/spectrum/session/transitions.inc").read_text(
            encoding="utf-8"
        )
        ports = (ROOT / "src/spectrum/app/session_ports.h").read_text(
            encoding="utf-8"
        )
        send = block(
            transitions,
            "static uint8_t send_local_move(const char *move)",
            "\n}\n",
        )
        cursor = block(
            (ROOT / "src/spectrum/ui/board_interaction.c").read_text(encoding="utf-8"),
            "uint8_t spectrum_ux_board_activate(void)",
            "\n}\n",
        )
        sent = cursor[cursor.index("move_rc = spectrum_ux_move_intent(") :]

        self.assertEqual(send.count("SESSION_APP_CLEAR_MOVE_HINTS();"), 1)
        self.assertIn(
            "#define SESSION_APP_CLEAR_MOVE_HINTS() movement_hints_clear()", ports
        )
        self.assertNotIn("movement_hints_clear();", sent)

    def test_standard_ula_groups_and_menu_tables_stay_on_main_contract(self) -> None:
        self.assertIn(
            "    DEFB 0x78, 0x6f, 0x66, 0x77, 0x37",
            self.ui_theme,
        )
        self.assertIn(
            "    DEFB 0x07, 0x4d, 0x20, 0x56, 0x52",
            self.ui_theme,
        )
        table = block(
            self.build_sprites,
            "STANDARD_ULA_PALETTE = bytes(",
            "PIPELINE_VERSION",
        )
        values = [int(value, 16) for value in re.findall(r"0x([0-9a-fA-F]{2})", table)]
        self.assertEqual(
            values,
            [
                0x00,
                0x00,
                0x02,
                0x01,
                0xA0,
                0x00,
                0xA2,
                0x01,
                0x14,
                0x00,
                0x16,
                0x01,
                0xB4,
                0x00,
                0xB6,
                0x01,
                0x00,
                0x00,
                0x02,
                0x01,
                0xA0,
                0x00,
                0xA2,
                0x01,
                0x14,
                0x00,
                0x16,
                0x01,
                0xB4,
                0x00,
                0xB6,
                0x01,
                0x00,
                0x00,
                0x03,
                0x01,
                0xE0,
                0x00,
                0xE3,
                0x01,
                0x1C,
                0x00,
                0x1F,
                0x01,
                0xFC,
                0x00,
                0xFF,
                0x01,
                0x00,
                0x00,
                0x03,
                0x01,
                0xE0,
                0x00,
                0xE3,
                0x01,
                0x1C,
                0x00,
                0x1F,
                0x01,
                0xFC,
                0x00,
                0xFF,
                0x01,
                *([0x00, 0x00] * 16),
                0xD1,
                0x00,
                0x88,
                0x01,
                *([0x00, 0x00] * 6),
                0xD1,
                0x00,
                0x88,
                0x01,
            ],
        )
        self.assertEqual(len(self.sprite_palette_bin), 160 * 2 + len(values))
        self.assertEqual(self.sprite_palette_bin[-len(values) :], bytes(values))
        self.assertIn(
            "DEFB 0xed, 0x91, nextreg_palette_index, 192",
            self.graphics_bank,
        )
        init = block(
            self.graphics_bank,
            "ngb_sprite_system_init:",
            "ngb_palette_upload_pairs:",
        )
        self.assertLess(
            init.index("call ngb_palette_upload_pairs"),
            init.index("ld a, nextreg_ula_control"),
        )
        self.assertIn("or 0x08", init)
        self.assertRegex(
            self.graphics_layout,
            r"(?m)^nextreg_ula_control\s+EQU 0x68$",
        )
        self.assertRegex(
            self.graphics_layout,
            r"(?m)^next_ula_standard_palette_size\s+EQU 116$",
        )
        self.assertIn("PUBLIC nextreg_read", self.loader)
        self.assertIn("PUBLIC nextreg_write", self.loader)

    def test_next_menu_swatches_preserve_ula_palette_groups(self) -> None:
        swatch = block(
            self.menu_config,
            "menu_config_board_swatch:",
            "menu_config_board_swatch_store:",
        )
        self.assertRegex(
            swatch,
            r"IFDEF NETCHESSZX_NEXT\s+;[^\n]*\s+ELSE\s+or NETCHESSZX_SETUP_BOARD_SWATCH_FOCUS_BIT\s+ENDIF",
        )
        self.assertIn(
            "cp NEXT_BOARD_WOOD_ATTR\n    jr nz, menu_config_board_swatch_attr_ready\n    ld a, NEXT_BOARD_WOOD_SWATCH_ATTR",
            self.menu_config,
        )
        self.assertIn("NEXT_BOARD_WOOD_ATTR EQU 0x37", self.screen)
        self.assertIn("NEXT_BOARD_WOOD_SWATCH_ATTR EQU 0xc1", self.screen)
        paint = block(
            self.menu_config,
            "_menu_config_paint_attrs_ovl_entry:",
            "_menu_config_edit_line_ovl_entry:",
        )
        self.assertNotIn("ld a, 0x68", paint)
        self.assertIn(
            'DEFB NETCHESSZX_SETUP_SCREEN_ROW_BOARD, "BOARD  ", 127, "   ", 127, "   ", 127, "   ", '
            '127, "   ", 127, 0',
            self.menu_config,
        )

    def test_board_focus_previews_without_reapplying_selection(self) -> None:
        # LEFT/RIGHT move between BOARD's swatches, previewing each theme.
        focus = block(self.setup, "su_focus_board:", "su_focus_paint:")
        self.assertIn("call su_cycle_choice", focus)
        self.assertIn("ld a, FLAG_SUPPRESS", focus)
        self.assertNotIn("IFDEF NETCHESSZX_NEXT", focus)

        select = block(self.setup, "su_select_board:", "su_select_set:")
        self.assertIn("ld (_setup_game_focus), a", select)
        self.assertIn("jp su_list_stored", select)

        apply_action = block(
            (ROOT / "src/spectrum/ui/setup.c").read_text(encoding="utf-8"),
            "if (force_dirty & SETUP_MASK_BOARD)",
            "if (action == NETCHESSZX_SETUP_ACTION_SET)",
        )
        self.assertIn(
            "volatile uint8_t board_theme = setup_focus_board_theme;",
            apply_action,
        )
        self.assertIn(
            "netchesszx_board_theme_index != board_theme",
            apply_action,
        )
        self.assertIn(
            "spectrum_presentation_apply_theme(board_theme);",
            apply_action,
        )
        policy = (ROOT / "src/spectrum/ui/presentation_next.h").read_text()
        self.assertIn("netchesszx_board_theme_apply(theme);", policy)
        self.assertIn("spectrum_gui_restore_board_area();", policy)
        self.assertNotIn("spectrum_gui_redraw_board_squares();", apply_action)

    def test_next3d_suspend_and_move_flash_and_hint_isolation(self) -> None:
        resident = (ROOT / "asm" / "next" / "board3d_resident.asm").read_text(
            encoding="utf-8"
        )
        suspend = block(resident, "next3d_suspend:", "next3d_refresh:")
        self.assertIn("0xed, 0x91, 0x6b, 0xe1", suspend)

        render_attr = block(
            self.screen,
            "_spectrum_render_square_attr:",
            "PUBLIC board_theme_hint_inks",
        )
        self.assertIn("next3d_mode", render_attr)
        self.assertIn("jp nz, _spectrum_render_square_mark", render_attr)

        render_hint = block(
            self.screen,
            "rsh_next_marker_done:",
            "render_square_hint_loaded:",
        )
        self.assertIn("next3d_mode", render_hint)
        self.assertIn("ret nz", render_hint)

    def test_notation_and_view_options_render_focus_chevrons_in_z80(self) -> None:
        assembler = shutil.which("z88dk-z80asm")
        ticks = shutil.which("z88dk-ticks")
        if not assembler or not ticks:
            self.skipTest("z88dk-z80asm and z88dk-ticks are required")

        with tempfile.TemporaryDirectory(prefix="menu_notation_view_") as tmp:
            work = Path(tmp)
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools/gen_ui_layout.py"),
                    str(ROOT / "src/spectrum/ui/layout_next.h"),
                    str(work / "ui_layout.inc"),
                ],
                check=True,
            )
            harness = work / "harness.asm"
            harness.write_text(
                """SECTION code_user
    ORG 0x8000
    jp test_start
PUBLIC _spectrum_info_line, _spectrum_info_show_game_setup, _spectrum_info_show_setup
PUBLIC _spectrum_overlay_context, _setup_choice, _setup_focus_choice
PUBLIC _setup_focus_board_theme, _setup_game_focus, _setup_visible_mask
PUBLIC _setup_defined_mask, _setup_cursor, _setup_config_dirty
PUBLIC _setup_action_focus, _setup_room_editing, _setup_edit_row
PUBLIC _netchesszx_review_flags, _setup_edit_backup
PUBLIC _netchesszx_direct_host, _last_ip
PUBLIC _spectrum_next_3d_start_view, _netchesszx_audio_mute, _netchesszx_cpu_level
PUBLIC _input_edit_setup_line_ovl, _spectrum_gui_edit_show
PUBLIC _setup_port_text, _setup_timezone_text, _setup_time_focus, _netchesszx_mqtt_code
PUBLIC _edit_max
PUBLIC _spectrum_frame_wait, _spectrum_uart_background_pump
PUBLIC _spectrum_append_u16, _netchesszx_review_every_x
PUBLIC font_packed, font_lut
EXTERN _menu_config_paint_attrs_ovl_entry

_spectrum_info_line:
_spectrum_info_show_game_setup:
_spectrum_info_show_setup:
_input_edit_setup_line_ovl:
_spectrum_gui_edit_show:
_spectrum_frame_wait:
_spectrum_uart_background_pump:
_spectrum_append_u16:
    ret
_netchesszx_review_every_x: DEFB 0
font_lut: DEFS 16
font_packed: DEFS 288
_spectrum_overlay_context: DEFS 8
_setup_choice: DEFS 12
_setup_focus_choice: DEFS 12
_setup_focus_board_theme: DEFB 0
_setup_game_focus: DEFB 0
_setup_visible_mask: DEFW 0x0040
_setup_defined_mask: DEFW 0x0040
_setup_cursor: DEFB 0
_setup_config_dirty: DEFB 0
_netchesszx_review_flags: DEFB 0
_setup_edit_backup: DEFS 17
_setup_action_focus: DEFB 0
_setup_room_editing: DEFB 0
_setup_edit_row: DEFB 0
_setup_time_focus: DEFB 0
_setup_port_text: DEFS 8
_setup_timezone_text: DEFS 8
_netchesszx_mqtt_code: DEFS 8
_netchesszx_direct_host: DEFB 0
_last_ip: DEFB 0
_spectrum_next_3d_start_view: DEFB 0
_netchesszx_audio_mute: DEFB 0
_netchesszx_cpu_level: DEFB 0
_edit_max: DEFB 0

PUBLIC test_start, test_done
test_start:
    di
    ld sp, 0xff00
    ; NOTAT (screen row 13) sits above VIEW (screen row 14) in the same
    ; columns: both chevrons are char 6 on scanline 2 (0x4ab5 and 0x4ad5,
    ; low nibble), and both values start in cell 4 (0x59b6 and 0x59d6).
    ; 1) NOTAT focused on its committed COORD (cursor=6, focus[3]=0)
    ld a, 6
    ld (_setup_cursor), a
    xor a
    ld (_setup_focus_choice + 3), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x4ab5)
    ld (0xf000), a
    ld a, (0x4ad5)
    ld (0xf001), a
    ld a, (0x59b6)
    ld (0xf002), a
    ld a, (0x59b7)
    ld (0xf003), a
    ld a, (0x59b8)
    ld (0xf00d), a
    ; 2) Candidate SAN (focus[3]=1): same chevron, candidate ink
    ld a, 1
    ld (_setup_focus_choice + 3), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x4ab5)
    ld (0xf004), a
    ld a, (0x59b6)
    ld (0xf005), a
    ld a, (0x59b7)
    ld (0xf006), a
    ld a, (0x59b8)
    ld (0xf00e), a
    ; 3) VIEW focused on its committed 2D (cursor=14, start_view=0)
    ld a, 14
    ld (_setup_cursor), a
    xor a
    ld (_spectrum_next_3d_start_view), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x4ab5)
    ld (0xf007), a
    ld a, (0x4ad5)
    ld (0xf008), a
    ld a, (0x59d6)
    ld (0xf009), a
    ld a, (0x59b6)
    ld (0xf00a), a
    ; 4) VIEW has no candidate: ENTER switches the view, so 3D shows
    ;    committed (start_view=1)
    ld a, 1
    ld (_spectrum_next_3d_start_view), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x4ad5)
    ld (0xf00b), a
    ld a, (0x59d6)
    ld (0xf00c), a
test_done:
    jr test_done
""",
                encoding="utf-8",
            )
            binary = work / "menu.bin"
            res = subprocess.run(
                [
                    assembler,
                    "-b",
                    "-m",
                    "-DNETCHESSZX_NEXT",
                    "-DNETCHESSZX_NEXT_BANKING",
                    "-r=0x8000",
                    "-O=.",
                    f"-I={work}",
                    f"-I={ROOT}",
                    "-o=menu.bin",
                    str(harness),
                    str(MENU_CONFIG),
                ],
                cwd=work,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            syms = parse_map(binary.with_suffix(".map"))
            code_bin = binary.with_name("menu_code_user.bin")
            if not code_bin.exists() or code_bin.stat().st_size == 0:
                code_bin = binary
            out = work / "menu.ram"
            run = subprocess.run(
                [
                    ticks,
                    "-mz80n",
                    "-b",
                    "zxn",
                    "-l",
                    "0x8000",
                    "-pc",
                    f"{syms['test_start']:04x}",
                    "-end",
                    f"{syms['test_done']:04x}",
                    "-counter",
                    "2000000",
                    "-output",
                    str(out),
                    str(code_bin),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            ram = out.read_bytes()[0xF000 : 0xF00F]
            focus, selected = 0x47, 0x05
            self.assertEqual(ram[0], 0x04)  # NOTAT chevron on
            self.assertEqual(ram[1], 0x00)  # VIEW chevron off
            # COORD's three value cells, then SAN's in the same span.
            self.assertEqual(ram[2:4] + ram[13:14], bytes([focus - 1] * 3))
            self.assertEqual(ram[4], 0x04)  # the chevron stays on the candidate
            self.assertEqual(ram[5:7] + ram[14:15], bytes([focus] * 3))
            self.assertEqual(ram[7], 0x00)  # NOTAT chevron cleared
            self.assertEqual(ram[8], 0x04)  # VIEW chevron on
            self.assertEqual(ram[9], focus - 1)  # committed 2D
            self.assertEqual(ram[10], selected)  # NOTAT shows its committed value
            self.assertEqual(ram[11], 0x04)  # VIEW chevron stays
            self.assertEqual(ram[12], focus - 1)  # committed 3D

    def test_apply_setup_view_calls_restore_after_hl_clobber_and_inits_once(self) -> None:
        assembler = shutil.which("z88dk-z80asm")
        ticks = shutil.which("z88dk-ticks")
        if not assembler or not ticks:
            self.skipTest("z88dk-z80asm and z88dk-ticks are required")

        with tempfile.TemporaryDirectory(prefix="apply_setup_view_") as tmp:
            work = Path(tmp)
            harness = work / "harness.asm"
            harness.write_text(
                """SECTION code_user
    ORG 0xa000
    INCLUDE "asm/next/board3d_contract.inc"
    jp test_start
SECTION bss_user
    ORG 0xf100
SECTION code_user
PUBLIC nextreg_read, next_extension_restore, _spectrum_uart_background_pump
PUBLIC _spectrum_gui_board_flipped, _netchesszx_board_theme_index
PUBLIC _netchesszx_piece_set_index, _spectrum_next_sprites_hide_all
PUBLIC _spectrum_gui_notify_persistent, _spectrum_gui_restore_board_area
EXTERN _spectrum_next_3d_apply_setup_view, _spectrum_next_3d_start_view
EXTERN next3d_mode, next3d_cache, next3d_cache_dirty, next3d_present
EXTERN next3d_suspend, next3d_refresh

; Like the product routine: BC ends on the data port and CF survives.
nextreg_read:
    ld bc, 0x253b
    push hl
    push af
    call nr_value
    pop af
    ld a, l
    pop hl
    ret
nr_value:
    cp 1
    ld l, 0x30
    ret z
    cp 0x0e
    ld hl, (stub_core_sub)
    ret z
    cp 0x1e
    jr z, nr_line_high
    cp 0x1f
    jr z, nr_line_low
    cp 0x50
    ld l, 90
    ret z
    cp 0x51
    ld l, 32
    ret z
    cp 0x52
    ld l, 10
    ret z
    cp 0x54
    ld l, 4
    ret z
    ld l, 0
    ret
; raster_auto lines pass before each sample.
nr_line_high:
    ld hl, (raster)
    ld a, (raster_auto)
    add a, l
    ld l, a
    jr nc, nr_line_store
    inc h
nr_line_store:
    ld (raster), hl
    ld l, h
    ret
; With raster_carry set, line 255 turns into 256 between the two reads.
nr_line_low:
    ld hl, (raster)
    ld a, (raster_carry)
    or a
    ret z
    ld a, l
    inc a
    ret nz
    inc hl
    ld (raster), hl
    ret
next_extension_restore:
    ret
; The raster leaves 28..175 once raster_hold pumps have run.
_spectrum_uart_background_pump:
    ld hl, raster_hold
    ld a, (hl)
    or a
    ret z
    dec (hl)
    ret nz
    ld hl, 200
    ld (raster), hl
    ret
_spectrum_next_sprites_hide_all:
    ; Clobber HL deliberately to prove _spectrum_next_3d_apply_setup_view
    ; does not dereference HL after _spectrum_next_3d_toggle.
    ld hl, 0x5555
    ret
_spectrum_gui_restore_board_area:
    ld hl, restore_calls
    inc (hl)
    ret
_spectrum_gui_notify_persistent:
    ld hl, notify_calls
    inc (hl)
    ret
_spectrum_gui_board_flipped: DEFB 0
_netchesszx_board_theme_index: DEFB 0
_netchesszx_piece_set_index: DEFB 0
stub_core_sub: DEFB 6
raster: DEFW 300                ; active video line
raster_auto: DEFB 0
raster_carry: DEFB 0
raster_hold: DEFB 0
busy_steps: DEFB 0
busy_lines: DEFW 50             ; raster lines one busy step takes
restore_calls: DEFB 0
notify_calls: DEFB 0

mock_kernel:
    or a
    jr z, mk_reset
    cp 5
    jr z, mk_sync
    cp 3
    jr z, mk_present
    cp 4
    jr z, mk_commit
    xor a
    ret
mk_commit:
    ld a, (raster)
    ld (0x5e02), a
    xor a
    ret
mk_reset:
    ld hl, 0x5e00
    inc (hl)
    xor a
    ret
mk_sync:
    ld hl, 0x5e01
    inc (hl)
    xor a
    ret
; Each busy step takes busy_lines of a 312-line frame.
mk_present:
    ld hl, busy_steps
    ld a, (hl)
    or a
    ld a, 2
    ret z
    dec (hl)
    ld hl, (raster)
    ld de, (busy_lines)
    add hl, de
    ld de, 312
    or a
    sbc hl, de
    jr nc, mk_line
    add hl, de
mk_line:
    ld (raster), hl
    ld a, 1
    ret
mock_kernel_end:

PUBLIC test_start, test_done
test_start:
    di
    ld sp, 0xff00
    DEFB 0xed, 0x91, 0x50, 90
    ld hl, 0xc9fb
    ld (0x0038), hl
    DEFB 0xed, 0x91, 0x51, 32
    DEFB 0xed, 0x91, 0x52, B3_KERNEL_PAGE
    ld hl, mock_kernel
    ld de, 0x4000
    ld bc, mock_kernel_end - mock_kernel
    ldir
    xor a
    ld (0x5e00), a
    ld (0x5e01), a
    DEFB 0xed, 0x91, 0x52, 10

    ; 1) 2D -> 3D in Setup must invoke restore_board_area despite clobbered HL
    xor a
    ld (next3d_mode), a
    inc a
    ld (_spectrum_next_3d_start_view), a
    call _spectrum_next_3d_apply_setup_view
    ld a, (restore_calls)
    ld (0xf000), a
    ld a, (next3d_mode)
    ld (0xf001), a

    ; 2) First next3d_present sends B3_RESET once, then suspend+refresh preserves B3F_INITED
    ld a, 1
    ld (next3d_cache_dirty), a
    call next3d_present
    call next3d_suspend
    call next3d_refresh
    ld a, 1
    ld (next3d_cache_dirty), a
    call next3d_present
    DEFB 0xed, 0x91, 0x52, B3_KERNEL_PAGE
    ld a, (0x5e00)
    ld (0xf002), a
    ld a, (0x5e01)
    ld (0xf003), a
    DEFB 0xed, 0x91, 0x52, 10

    ; 3) Old core declining 3D leaves mode=0 and must NOT call restore_board_area
    xor a
    ld (stub_core_sub), a
    ld (next3d_mode), a
    inc a
    ld (_spectrum_next_3d_start_view), a
    call _spectrum_next_3d_apply_setup_view
    ld a, (restore_calls)
    ld (0xf004), a
    ld a, (notify_calls)
    ld (0xf005), a

    ; 4) COMMIT waits until the raster leaves 28..175 although nextreg_read reloads BC
    xor a
    ld (0x5c78), a
    ld hl, 100
    ld (raster), hl
    ld a, 5
    ld (raster_hold), a
    ld a, 1
    ld (next3d_mode), a
    call next3d_refresh
    call next3d_present
    DEFB 0xed, 0x91, 0x52, B3_KERNEL_PAGE
    ld a, (0x5e02)
    ld (0xf006), a
    DEFB 0xed, 0x91, 0x52, 10

    ; 5) A redraw four frames long adds the ticks the masked IM1 could not
    ld hl, 250
    ld (raster), hl
    ld hl, 0x00fe
    ld (0x5c78), hl
    ld a, 25
    ld (busy_steps), a
    call next3d_refresh
    call next3d_present
    ld hl, (0x5c78)
    ld (0xf007), hl

    ; 6) A redraw ending 8 lines before the frame edge waits for it and counts it
    ld hl, 250
    ld (raster), hl
    ld hl, 149
    ld (busy_lines), hl
    ld a, 2
    ld (raster_auto), a
    ld (busy_steps), a
    ld a, 0x10
    ld (0x5c78), a
    call next3d_refresh
    call next3d_present
    ld a, (0x5c78)
    ld (0xf009), a

    ; 7) Bit 8 read on line 255 and the low byte on line 256 are not a new frame
    ld hl, 251
    ld (raster), hl
    ld hl, 2
    ld (busy_lines), hl
    ld a, 1
    ld (raster_auto), a
    ld (raster_carry), a
    ld (busy_steps), a
    ld a, 0x20
    ld (0x5c78), a
    call next3d_refresh
    call next3d_present
    ld a, (0x5c78)
    ld (0xf00a), a
    DEFB 0xed, 0x91, 0x50, 255
test_done:
    jr test_done
""",
                encoding="utf-8",
            )
            binary = work / "resident.bin"
            res = subprocess.run(
                [
                    assembler,
                    "-b",
                    "-m",
                    "-O=.",
                    f"-I={ROOT}",
                    "-o=resident.bin",
                    str(harness),
                    str(ROOT / "asm/next/board3d_resident.asm"),
                ],
                cwd=work,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            syms = parse_map(binary.with_suffix(".map"))
            code_bin = binary.with_name("resident_code_user.bin")
            if not code_bin.exists() or code_bin.stat().st_size == 0:
                code_bin = binary
            out = work / "resident.ram"
            run = subprocess.run(
                [
                    ticks,
                    "-mz80n",
                    "-b",
                    "zxn",
                    "-l",
                    "0xa000",
                    "-pc",
                    f"{syms['test_start']:04x}",
                    "-end",
                    f"{syms['test_done']:04x}",
                    "-counter",
                    "2000000",
                    "-output",
                    str(out),
                    str(code_bin),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            raw = out.read_bytes()
            final_pc = int.from_bytes(raw[0x10006:0x10008], "little")
            self.assertEqual(
                final_pc,
                syms["test_done"],
                f"stopped at 0x{final_pc:04x} (expected 0x{syms['test_done']:04x}), stdout={run.stdout!r}",
            )
            ram = raw[0xF000 : 0xF00B]
            self.assertEqual(
                ram, bytes((1, 1, 1, 2, 1, 1, 200, 0x02, 0x01, 0x11, 0x20))
            )


if __name__ == "__main__":
    unittest.main()
