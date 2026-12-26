"""Classic SETUP redraw proof; optional --before ASM compares a saved renderer.

Executes the production option renderer, row walker and ULA line writer with
the existing deterministic font fixture. Counts full line writes and clears;
compares pixels and visible attributes after each transition. No firmware outputs.
"""
from pathlib import Path
import argparse
import subprocess
import tempfile

import test_spectrum_asm_vectors as V

ROOT = V.ROOT
MENU = ROOT / "asm/overlay/menu_config/entry_menu_config.asm"


def harness(before, after, cursor, force, *, review=False, key=0, focus=0,
            initial_review=False, initial_flags=4, flags=4, initial_cursor=0,
            oracle=False, computer=False, initial_computer=False):
    source = (ROOT / "tests/spectrum/setup_menu_render_vector.asm").read_text()
    source = source.replace("jp test_current_contract", "jp bench_start", 1)
    start = source.index("_spectrum_info_line:\n")
    end = source.index("\n; Execute the production headers", start)
    source = source[:start] + """_spectrum_info_line:
    push hl
    ld hl, line_calls
    inc (hl)
    pop hl
    ld a, (hl)
    inc hl
    ld b, a
    ld c, NETCHESSZX_INFO_TEXT_COL
    ld d, NETCHESSZX_INFO_PANEL_WIDTH_BYTES
    jp draw_text64_line_pixels_fast
""" + source[end:]
    # 64 T of bookkeeping per clear, subtracted from the timed result below.
    source = source.replace("clear_right_text_row:\n", """clear_right_text_row:
    push af
    ld hl, bench_clear_rows
    ld e, a
    ld d, 0
    add hl, de
    inc (hl)
    pop af
""", 1)
    # The writer's ordinary pixel path; retain its actual address calculation.
    text = (ROOT / "asm/ula/text.inc").read_text()
    writer = text[text.index("draw_text64_line_pixels_fast:"):
                  text.index("draw_char64_pixels_at_tmp:")]
    writer = writer[:writer.index("draw_text64_line_fill_attr:")] + writer[
        writer.index("draw_text64_line_pixels_prepared:"):]
    address = text[text.index("screen_at_tmp:"):text.index("draw_ikkle_text_abs_y:")]
    primitives = (ROOT / "asm/ula/panel_primitives.inc").read_text()
    real_font_scanline = primitives[primitives.index("font_scanline:"):
                                    primitives.index("clear_text_row:")]
    source = source.replace("font_scanline:\n    cp 33\n    ret nc\n    xor a\n    ret\n",
                            real_font_scanline, 1)
    assets = (ROOT / "assets/spectrum/ui_runtime_assets.asm").read_text()
    font_lut = assets[assets.index("font_lut:"):assets.index("chat_icon_white:")]
    font_packed = assets[assets.index("font_packed:"):assets.index("badge_pattern:")]
    source += "\n" + writer + address + '\nINCLUDE "asm/ula/address.inc"\n'
    source += "\n" + font_lut + "\n" + font_packed + "\n"
    for label in ("text_ptr", "sprite_ptr"):
        source += f"{label}: DEFW 0\n"
    for label in ("tmp_row", "tmp_col", "tmp_char", "piece_scan", "tmp_attr"):
        source += f"{label}: DEFB 0\n"
    mode = "call _menu_config_paint_attrs_ovl_entry" if key else """
    ld de, bench_mode
    call test_render_ctx
    ld de, render_edit_all
    call _input_edit_setup_line_ovl
    call bench_time
"""
    if oracle:
        mode = "nop"
        before, initial_review, initial_flags = after, review, flags
        initial_computer = computer
    source += f"""
bench_start:
    ld sp, 0xff00
    ld hl, 0x5800
    ld de, 0x5801
    ld bc, 767
    ld (hl), 7
    ldir
    ld a, {cursor if oracle else initial_cursor}
    ld (_setup_cursor), a
    ld a, {focus if oracle else 0}
    ld (_setup_action_focus), a
    ld a, {initial_flags}
    ld (_netchesszx_review_flags), a
    ld hl, {before}
    ld (_setup_visible_mask), hl
    ld hl, {before | (0x3000 if initial_review else 0) | (0xc000 if initial_computer else 0)}
    ld (_setup_defined_mask), hl
    ld hl, {before}
    ld (_spectrum_overlay_context), hl
    ld de, bench_initial
    call test_render_ctx
    ld de, render_edit_all
    call _input_edit_setup_line_ovl
    call bench_time
    ld hl, {after}
    ld (_setup_visible_mask), hl
    ld hl, {after | (0x3000 if review else 0) | (0xc000 if computer else 0)}
    ld (_setup_defined_mask), hl
    ld a, {cursor}
    ld (_setup_cursor), a
    ld a, {focus}
    ld (_setup_action_focus), a
    ld a, {flags}
    ld (_netchesszx_review_flags), a
    ld a, {key}
    ld (0x5fe0), a
    ld hl, {force}
    ld (_spectrum_overlay_context), hl
    ld (0x5fe1), hl
    ld a, 253
    ld (_spectrum_overlay_context + 3), a
    xor a
    ld (line_calls), a
bench_call:
    {mode}
bench_end:
    xor a
    ld (test_result), a
    jp test_done
bench_initial: DEFB 0,0,1,255
bench_mode: DEFB 0,0,0,253
bench_clear_rows: DEFS 24, 0
; TIME_CONFIG replaces REVIEW's NOTES/INFO when normal TIME remains shown.
; Its fixed test value models that separately owned writer's complete row.
bench_time:
    ld a, (_setup_defined_mask + 1)
    bit 4, a
    ret nz
    ld a, (_setup_visible_mask)
    and 16
    ret z
    ld hl, 0x5800 + NETCHESSZX_SETUP_SCREEN_ROW_TIME * 32 + NETCHESSZX_INFO_PANEL_COL
    ld b, NETCHESSZX_INFO_PANEL_WIDTH_BYTES
bench_time_attrs:
    ld (hl), 7
    inc hl
    djnz bench_time_attrs
    ld hl, bench_time_line
    jp _spectrum_info_line
bench_time_line: DEFB NETCHESSZX_SETUP_SCREEN_ROW_TIME, "TIME  MANUAL UTC+00         ", 0
"""
    return source


def build(menu, source, directory):
    directory.mkdir()
    driver = directory / "driver.asm"
    driver.write_text(source, encoding="ascii")
    rows = directory / "rows.asm"
    rows.write_text("""SECTION code_user
EXTERN _setup_cursor, _setup_choice, _setup_visible_mask, _setup_defined_mask
PUBLIC setup_row_step, setup_row_order_step, setup_row_shown
PUBLIC setup_row_mask_has_bc, setup_row_bit_bc
INCLUDE "asm/app/board3d_caps.inc"
INCLUDE "asm/app/setup_rows_layout.inc"
INCLUDE "asm/app/setup_rows.inc"
PUBLIC _spectrum_next_3d_start_view
_spectrum_next_3d_start_view: DEFB 0
PUBLIC _netchesszx_audio_mute, _netchesszx_cpu_level
_netchesszx_audio_mute: DEFB 0
_netchesszx_cpu_level: DEFB 0
""", encoding="ascii")
    binary = directory / "vector.bin"
    symbols = V.assemble_vector(V.required_tool("z80asm"), driver,
        [menu, ROOT / "asm/overlay/input_edit/setup_edit_line.asm", rows,
         ROOT / "asm/spectrum/text.asm",
         ROOT / "tests/spectrum/session_reply_copyz_stub.asm"], binary,
        defines=["NETCHESSZX_CLASSIC_BOOT"])
    V.serve_menu_cold(binary, symbols)
    memory = binary.with_suffix(".ram")
    run = subprocess.run([V.required_tool("z88dk-ticks"), "-l", "0x8000", "-pc",
        f"{V.symbol_address(symbols, 'test_start'):x}", "-start",
        f"{V.symbol_address(symbols, 'bench_call'):x}", "-end",
        f"{V.symbol_address(symbols, 'bench_end'):x}", "-counter", "4000000",
        "-output", str(memory), str(binary)], capture_output=True, text=True,
        check=True)
    ram = memory.read_bytes()
    assert int.from_bytes(ram[0x10006:0x10008], "little") == V.symbol_address(symbols, "bench_end")
    # Every _spectrum_info_line writes exactly 8 x 14 pixel bytes. Markers,
    # attribute spans and clears remain real instructions outside this count.
    lines = ram[V.symbol_address(symbols, "line_calls")]
    clear_start = V.symbol_address(symbols, "bench_clear_rows")
    clears = list(ram[clear_start:clear_start + 24])
    module_size = V.symbol_address(symbols, "setup_edit_line_buf") - V.symbol_address(symbols, "_menu_config_render_ovl_entry")
    cycles = int(run.stdout.strip().splitlines()[-1]) - 64 * sum(clears) - 42 * lines
    return ram[0x4000:0x5b00], cycles, lines, clears, module_size


CASES = {
    "GAME to LINK focus": (0x0bff, 0x0bff, 1, 3, dict(key=0x82)),
    "NOTAT to BOARD focus": (0x0bff, 0x0bff, 7, 0xc0, dict(key=0x82, initial_cursor=6)),
    "REVIEW option focus": (0x05f3, 0x05f3, 4, 0x10,
        dict(key=0x82, focus=2, review=True, initial_review=True, initial_cursor=4)),
    "REVIEW NOTES value roll": (0x05f3, 0x05f3, 4, 0x10,
        dict(key=13, focus=2, review=True, initial_review=True, flags=20, initial_cursor=4)),
    "REVIEW LIST value roll": (0x05f3, 0x05f3, 1, 2,
        dict(key=13, review=True, initial_review=True, flags=5, initial_cursor=1)),
    "complete to REVIEW": (0x0bff, 0x05f3, 0, 0x0e0d, dict(review=True)),
    "unfinished to REVIEW": (3, 0x05f3, 0, 0x05f1, dict(review=True)),
    "REVIEW to complete": (0x05f3, 0x0bff, 0, 0x0e0d, dict(initial_review=True)),
    "REVIEW to unfinished": (0x05f3, 3, 0, 0x05f1, dict(initial_review=True)),
    "complete to COMPUTER": (0x0bff, 0x0ff1, 0, 0x040e, dict(computer=True)),
    "REVIEW to COMPUTER": (0x05f3, 0x0ff1, 0, 0x0a02, dict(initial_review=True, computer=True)),
    "COMPUTER to complete": (0x0ff1, 0x0bff, 0, 0x040e, dict(initial_computer=True)),
}
EXPECTED_CLEARS = {
    "complete to REVIEW": [9],
    "unfinished to REVIEW": [],
    "REVIEW to complete": [19],
    "REVIEW to unfinished": [7, 8, 11, 12, 13, 14, 15, 16, 19],
    "complete to COMPUTER": [7],
    "REVIEW to COMPUTER": [7],
    "COMPUTER to complete": [19],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="setup_redraw_") as name:
        temp = Path(name)
        for index, (case, (before, after, cursor, force, options)) in enumerate(CASES.items()):
            code = harness(before, after, cursor, force, **options)
            screen, cycles, lines, clears, size = build(MENU, code, temp / f"new{index}")
            destination, *_ = build(MENU,
                harness(before, after, cursor, force, **options, oracle=True),
                temp / f"destination{index}")
            assert visible_screen(destination) == visible_screen(screen), (case,
                "destination repaint mismatch", [hex(0x4000+i) for i,(a,b) in enumerate(zip(destination,screen)) if a!=b][:15])
            if options.get("key"):
                assert lines == 0, (case, lines)
            cleared = [row for row, count in enumerate(clears) if count]
            assert cleared == EXPECTED_CLEARS.get(case, []), (case, cleared)
            writes = 112 * (lines + sum(clears))
            report = f"{case}: {cycles} T; {lines} full lines, clear {cleared}; {writes} bulk pixel writes"
            if args.before:
                old, old_cycles, old_lines, old_clears, old_size = build(args.before, code, temp / f"old{index}")
                assert visible_screen(old) == visible_screen(screen), (case,
                    "screen mismatch", [hex(0x4000+i) for i,(a,b) in enumerate(zip(old,screen)) if a!=b][:15])
                report += f"; before {old_cycles} T, {old_lines} lines, clear {[row for row, count in enumerate(old_clears) if count]}, {112 * (old_lines + sum(old_clears))} bulk pixel writes; module delta {size-old_size:+d} B; screen equal"
            print(report)


def visible_screen(screen):
    """Ink on an entirely black cell cannot change its displayed pixels."""
    result = bytearray(screen)
    for row in range(24):
        for col in range(32):
            base = ((row & 0x18) << 8) | ((row & 7) << 5) | col
            attr_at = 6144 + row * 32 + col
            attr = screen[attr_at]
            if not attr & 0x80 and not any(screen[base + scan * 256] for scan in range(8)):
                # Empty cells still display PAPER, including the focus background.
                paper = attr & 0x38
                result[attr_at] = (attr & 0x78) if paper else 0
    return result


if __name__ == "__main__":
    main()
