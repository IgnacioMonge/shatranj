#!/usr/bin/env python3
"""Exercise GUI_LOG's real index helper and unchanged entry directory."""

import re
import tempfile
from pathlib import Path

from asm_harness import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)


def run_gui_log_index_vector() -> None:
    source = ROOT / "asm/overlay/gui_log/entry_gui_log.asm"
    lowram = (ROOT / "src/spectrum/lowram_map.h").read_text()
    base = int(re.search(r"#define NETCHESSZX_LOWRAM_MOVE_LOG_ADDR (0x\w+)",
                         lowram).group(1), 16)
    entries = [f"_gui_log_{name}_ovl_entry" for name in (
        "animate_board", "morph_board", "restore_side_panels", "apply_move")]
    stubs = ["_gui_log_add_move_ovl", "_gui_log_remove_last_move_ovl",
             "_gui_log_animate_board_ovl", "_gui_log_morph_board_ovl",
             "_gui_log_restore_side_panels_ovl",
             "_spectrum_gui_notify_persistent",
             "_notify_internal", "clear_right_pixel_band_abs",
             "render_current_log_line", "compute_pixel_base", "pixel_down_hl"]
    seed = bytes(range(224))
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        for target, defines in (
            ("classic", ["NETCHESSZX_CLASSIC_BOOT"]), ("next", ["NETCHESSZX_NEXT_BANKING"]),
            ("spectranext", ["NETCHESSZX_SPECTRANEXT"]),
        ):
            lines = ["SECTION code_user",
                     "EXTERN _move_line_at, _scroll_move_lines, _clear_move_line",
                     "EXTERN " + ",".join(entries),
                     "EXTERN _gui_log_notify_msg_ovl_entry",
                     "PUBLIC _spectrum_gui_notify",
                     "test_start:", " ld sp,0xff00",
                     " ld iy,0x5c3a"]
            for index in range(7):
                lines += [f" ld hl,{0xab00 + index}", " call _move_line_at",
                          f" ld (row_{index}),hl"]
            for index, entry in enumerate(entries):
                lines += [f" call {entry}", f" ld (entry_{index}),hl"]
            # Last two shared notices close the catalog: 66 is out of it.
            for index in range(3):
                lines += [f" ld hl,notice_{index}", " ld (notice_out),hl",
                          f" ld hl,{64 + index}", " ld (0x5fe0),hl",
                          " ld hl,0x5fe0", " ld d,h", " ld e,l",
                          " call _gui_log_notify_msg_ovl_entry"]
            lines += [f" ld hl,seed", f" ld de,{base}", " ld bc,224", " ldir",
                      " ld a,165", f" ld ({base - 1}),a", " ld a,90",
                      f" ld ({base + 224}),a", f" ld hl,{base}",
                      " call _scroll_move_lines", " ld l,6", " call _move_line_at",
                      " call _clear_move_line", " ld (exit_sp),sp",
                      " ld (exit_iy),iy", " xor a", " ld (test_result),a",
                      "test_done: jp test_done", "test_result: DEFB 255",
                      "exit_sp: DEFW 0", "exit_iy: DEFW 0",
                      "_spectrum_gui_notify: ld hl,2", " add hl,sp",
                      " ld a,(hl)", " inc hl", " ld h,(hl)", " ld l,a",
                      " ld de,(notice_out)",
                      "notice_copy: ld a,(hl)", " ld (de),a", " inc hl",
                      " inc de", " or a", " jr nz,notice_copy",
                      " ld hl,1", " ret", "notice_out: DEFW 0",
                      *(f"notice_{i}: DEFS 32" for i in range(3))]
            lines += [f"row_{i}: DEFW 0" for i in range(7)]
            lines += [f"entry_{i}: DEFW 0" for i in range(4)]
            lines += ["seed: DEFB " + ",".join(map(str, seed))]
            functions = stubs + (["_spectrum_render_chat_scroll"] if
                                 target == "next" else [])
            functions += ["_spectrum_audio_cue"]
            variables = ["_chat_line_count", "tmp_scan", "piece_scan",
                         "move_ptr", "render_skip_clear", "_netchesszx_local_color", "_setup_restart_requested"]
            if target == "spectranext":
                functions += ["_gui_log_apply_move_ovl"]
            elif target == "classic":
                functions += [
                    "_netchesszx_asm_move_parse_coords",
                    "_spectrum_gui_redraw_square",
                    "_spectrum_gui_flash_square",
                ]
                variables += ["_spectrum_gui_about_visible_state"]
            for name in functions:
                lines += [f"PUBLIC {name}", f"{name}: ld hl,1", " ret"]
            for name in variables:
                lines += [f"PUBLIC {name}", f"{name}: DEFB 0"]
            harness = tmp / f"{target}.asm"
            harness.write_text("\n".join(lines) + "\n", encoding="ascii")
            binary = harness.with_suffix(".bin")
            symbols = assemble_vector(required_tool("z80asm"), harness,
                                      [source], binary, defines)
            result, _, pc, _, _ = execute_vector(
                required_tool("z88dk-ticks"), binary, symbols, counter=100000)
            assert result == 0 and pc == symbol_address(symbols, "test_done")
            ram = binary.with_suffix(".ram").read_bytes()

            def word(name):
                address = symbol_address(symbols, name)
                return int.from_bytes(ram[address:address + 2], "little")

            assert [word(f"row_{i}") for i in range(7)] == [base + i * 32 for i in range(7)]
            assert [word(f"entry_{i}") for i in range(4)] == [1] * 4
            notices = [ram[symbol_address(symbols, f"notice_{i}"):].split(b"\0")[0]
                       for i in range(3)]
            assert notices == [b"Save note? Y/N", b"Leave game? Y/N", b""], (target, notices)
            assert (word("exit_sp"), word("exit_iy")) == (0xff00, 0x5c3a)
            assert ram[base:base + 224] == seed[32:] + b" " * 32
            assert (ram[base - 1], ram[base + 224]) == (165, 90)
            addresses = [symbol_address(symbols, entry) for entry in entries]
            directory_start = addresses[3] - 17
            assert ram[directory_start] == 8
            assert [int.from_bytes(ram[directory_start + 9 + i * 2:
                                       directory_start + 11 + i * 2], "little")
                    for i in range(4)] == addresses
            assert len(set(addresses)) == 4
            assert addresses[:3] == [
                symbol_address(symbols, entry.removesuffix("_entry"))
                for entry in entries[:3]
            ]
            if target == "spectranext":
                assert ram[addresses[3]] == 0xc3
                assert int.from_bytes(
                    ram[addresses[3] + 1:addresses[3] + 3], "little"
                ) == symbol_address(symbols, "_gui_log_apply_move_ovl")
            elif target == "classic":
                assert ram[addresses[3]] == 0x3a  # ld a, (_spectrum_gui_about_visible_state)
            else:
                assert ram[addresses[3]:addresses[3] + 4] == b"\x21\x01\x00\xc9"
    print("GUI_LOG index, scroll, entries, stack and IY: all targets passed")


if __name__ == "__main__":
    run_gui_log_index_vector()
