#!/usr/bin/env python3
"""Exercise the production game/Study piece-set selector with real Z80 code."""

from itertools import product
from pathlib import Path
import tempfile

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_functions, link_and_run
from asm_harness import ROOT, assemble_vector, execute_vector, required_tool


HARNESS = r"""
op_table: DEFW op_case
op_case:
    call fetch
    ld (_spectrum_next_3d_start_view), a
    call fetch
    ld (_netchesszx_piece_set_index), a
    ld (loaded_set), a
    call fetch
    ld (requested), a
    call fetch
    ld (load_ok), a
    call fetch
    ld (visible), a
    call fetch
    ld (cycle), a
    xor a
    ld (loads), a
    ld (morphs), a
    ld (errors), a
    ld a, (cycle)
    or a
    jr z, preview
    call _spectrum_setup_next_piece_set
    jr report
preview:
    ld a, (requested)
    ld l, a
    call _spectrum_setup_preview_piece_set
report:
    ld a, (_netchesszx_piece_set_index)
    call log_a
    ld a, (loaded_set)
    call log_a
    ld a, (loads)
    call log_a
    ld a, (morphs)
    call log_a
    ld a, (errors)
    call log_a
    jp next_op
_netchesszx_piece_set_load:
    ld a, l
    ld (load_request), a
    ld hl, loads
    inc (hl)
    ld a, (load_ok)
    or a
    ld l, 0
    ret z
    ld a, (load_request)
    ld (loaded_set), a
    inc l
    ret
_spectrum_gui_are_board_pieces_visible:
    ld a, (visible)
    ld l, a
    ret
_spectrum_gui_morph_board_pieces:
    ld hl, morphs
    inc (hl)
    ret
_notify_error_msg:
    ld hl, errors
    inc (hl)
    ret
_spectrum_next_3d_start_view: DEFB 0
_netchesszx_piece_set_index: DEFB 0
loaded_set: DEFB 0
requested: DEFB 0
load_ok: DEFB 0
visible: DEFB 0
cycle: DEFB 0
loads: DEFB 0
morphs: DEFB 0
errors: DEFB 0
load_request: DEFB 0
"""


def test_piece_selector() -> None:
    cases = list(product((0, 1), (0, 1, 2, 3, 255), (0, 1, 2, 3, 255),
                         (0, 1), (0, 1), (0, 1)))
    for target, macros in (
        ("Classic", ("NETCHESSZX_CLASSIC_BOOT",)),
        ("Next", ("NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING")),
        ("Spectranext", ("NETCHESSZX_SPECTRANEXT",)),
    ):
        with tempfile.TemporaryDirectory(prefix="piece_selector_") as directory:
            tmp = Path(directory)
            functions = ("spectrum_setup_preview_piece_set", "spectrum_setup_next_piece_set")
            app = (ROOT / "src/spectrum/app/app.c").read_text()
            selector = tmp / "selector.c"
            selector.write_text(
                '#include "spectrum/config/session.h"\n'
                '#include "spectrum/ui/render.h"\n'
                '#include "spectrum/ui/board_view.h"\n'
                '#include "common/ui_messages.h"\n'
                'void notify_error_msg(uint8_t id) NETCHESSZX_FASTCALL;\n'
                + app[app.index("void spectrum_setup_preview_piece_set("):
                      app.index("static void status_show_endpoint(",
                                app.index("void spectrum_setup_preview_piece_set("))]
            )
            module = compile_functions(
                str(selector), functions,
                tuple(f"-D{macro}" for macro in macros), tmp,
            )
            # A split module exports the same entry points as the full app.
            module = "SECTION code_user\n" + module
            module += "".join(f"PUBLIC _{name}\n" for name in functions)
            module += "".join(f"EXTERN {name}\n" for name in (
                "_spectrum_next_3d_start_view", "_netchesszx_piece_set_index",
                "_netchesszx_piece_set_load", "_notify_error_msg",
                "_spectrum_gui_are_board_pieces_visible", "_spectrum_gui_morph_board_pieces",
            ))
            harness = f"LOG_ADDR EQU {LOG_ADDR}\n" + INTERPRETER + HARNESS
            harness += "\nscript:\n" + "\n".join(
                "DEFB 1," + ",".join(map(str, case)) for case in cases
            ) + "\nDEFB 0\n"
            log = link_and_run(tmp, "selector", module, harness, (),
                               imports=tuple(f"_{name}" for name in functions))
        for index, (view, before, requested, load_ok, visible, cycle) in enumerate(cases):
            chosen = (before + 1 if before + 1 < 3 else 0) if cycle else requested
            rejected = chosen >= 3
            loads = chosen != before and not rejected
            after = chosen if loads and load_ok else before
            expected = bytes((after, after, loads, loads and load_ok and visible,
                              loads and not load_ok))
            actual = log[index * 5 : (index + 1) * 5]
            assert actual == expected, (target, cases[index], actual.hex(), expected.hex())
        print(f"Piece selector {target}: {len(cases)} load/cycle/redraw cases passed")


# A synthetic 4x6 font for the Next roll, which decodes font_packed itself:
# three bytes per glyph from '!' (row nibbles, even rows high), then a
# 16-entry pattern table.
NEXT_FONT_LUT = bytes((i * 0x11) & 0xFF for i in range(16))
NEXT_FONT_PACKED = bytes(
    (((idx + j) & 15) << 4) | ((idx + 2 * j + 5) & 15)
    for idx in range(96)
    for j in range(3)
)


def next_font_row(char: str, row: int) -> int:
    idx = ord(char) - 32
    if idx <= 0:
        return 0
    byte = NEXT_FONT_PACKED[idx * 3 + row // 2]
    return NEXT_FONT_LUT[byte >> 4 if row % 2 == 0 else byte & 15]


def test_next_set_painter() -> None:
    """Next's SET row: one value with the shared colours, Next's set names,
    and the value roll through Next's own font decoder."""
    fixture = (ROOT / "tests/spectrum/setup_menu_render_vector.asm").read_text()
    fixture = fixture.replace("jp test_current_contract", "jp test_next_set_only", 1)
    # MPCHESS rolled in after CALIF: chars 7-14 in cells 4-7, scanlines 1-6.
    rows = []
    for row in range(6):
        cells = [
            (next_font_row(left, row) & 0xF0) | (next_font_row(right, row) & 0x0F)
            for left, right in (("M", "P"), ("C", "H"), ("E", "S"), ("S", " "))
        ]
        rows.append("    DEFB " + ", ".join(f"0x{value:02x}" for value in cells))
    fixture += r"""
test_next_set_only:
    ld sp, 0xff00
    ld hl, 0x0100
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    ld a, 8
    ld (_setup_cursor), a
    xor a
    ld (_setup_choice + 5), a
    ld (_setup_focus_choice + 5), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_SET_ATTR + 4
    ld a, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_next_set_span
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_SET
    ld de, test_next_set_calif
    call test_last_line
    jp nz, test_bad_set
    ; ENTER rolls MPCHESS in without printing; until it loads it shows as a
    ; candidate.
    ld a, 1
    ld (_setup_focus_choice + 5), a
    ld a, 13
    ld hl, 0x5116
    ld de, test_next_roll_mpchess
    call test_roll
    jp nz, test_bad_set
    ld hl, NETCHESSZX_SETUP_SET_ATTR + 4
    ld a, NETCHESSZX_ATTR_SETUP_FOCUS
    call test_next_set_span
    ld a, 2
    ld (_setup_choice + 5), a
    ld (_setup_focus_choice + 5), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_SET_ATTR + 4
    ld a, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_next_set_span
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_SET
    ld de, test_next_set_totoy
    call test_last_line
    jp nz, test_bad_set
    ld a, 9
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_SET_ATTR + 4
    ld a, NETCHESSZX_ATTR_SETUP_SELECTED
    call test_next_set_span
    xor a
    ld (test_result), a
    jp test_done
; A = the attribute of SET's four value cells from HL.
test_next_set_span:
    ld b, 4
test_next_set_span_cell:
    cp (hl)
    jp nz, test_bad_set
    inc hl
    djnz test_next_set_span_cell
    ret
test_next_set_calif: DEFB "SET   ", 1, "CALIF               ", 0
test_next_set_totoy: DEFB "SET   ", 1, "TOTOY               ", 0
test_next_roll_mpchess:
    DEFB 4
""" + "\n".join(rows) + r"""
PUBLIC font_packed, font_lut
font_lut:
""" + "    DEFB " + ", ".join(f"0x{value:02x}" for value in NEXT_FONT_LUT) + r"""
font_packed:
""" + "\n".join(
        "    DEFB " + ", ".join(f"0x{value:02x}" for value in NEXT_FONT_PACKED[i : i + 24])
        for i in range(0, len(NEXT_FONT_PACKED), 24)
    ) + "\n"
    with tempfile.TemporaryDirectory(prefix="next_set_painter_") as directory:
        tmp = Path(directory)
        harness = tmp / "harness.asm"
        harness.write_text(fixture)
        views = tmp / "views.asm"
        views.write_text(
            "SECTION code_user\n"
            "PUBLIC _spectrum_next_3d_start_view\n"
            "_spectrum_next_3d_start_view: DEFB 0\n"
            "PUBLIC _netchesszx_audio_mute, _netchesszx_cpu_level\n"
            "_netchesszx_audio_mute: DEFB 0\n"
            "_netchesszx_cpu_level: DEFB 0\n"
        )
        binary = tmp / "next_set.bin"
        mapping = assemble_vector(required_tool("z80asm"), harness, [
            ROOT / "asm/overlay/menu_config/entry_menu_config.asm",
            ROOT / "asm/overlay/input_edit/setup_edit_line.asm", views,
            ROOT / "asm/spectrum/text.asm",
            ROOT / "tests/spectrum/session_reply_copyz_stub.asm",
        ], binary, ["NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING"])
        result, *_ = execute_vector(required_tool("z88dk-ticks"), binary, mapping,
                                    counter=400_000)
        assert result == 0, result
    print("Next SET painter: one value, colours, names and roll passed")


if __name__ == "__main__":
    test_piece_selector()
    test_next_set_painter()
