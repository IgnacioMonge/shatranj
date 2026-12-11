#!/usr/bin/env python3
"""Execute resident editor append/preview routines and verify linked bytes."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)


HARNESS = r"""
SECTION code_user

test_start:
    ld sp, 0xff00
    ld hl, input_seed
    ld de, editor_input
    ld bc, 43
    ldir
    ld a, (len_seed)
    ld (_local_input_len), a
    ld a, (cursor_seed)
    ld (_local_input_cursor), a
    ld a, (mode_seed)
    ld (_local_input_mode), a
    ld a, (frame_seed)
    ld (0x5c78), a
    ld a, 3
    ld (_input_history_count), a
    ld a, (history_seed)
    ld (_input_history_pos), a
    xor a
    ld (render_count), a
    ld hl, render_records
    ld (hl), a
    ld de, render_records + 1
    ld bc, 23
    ldir
    ld hl, _spectrum_overlay_context
    ld (hl), a
    ld de, _spectrum_overlay_context + 1
    ld bc, 7
    ldir
    ld ix, 0x1234
    ld iy, 0x5c3a
    ld a, (key_seed)
    ld l, a
measure_call:
    ld a, (preview_seed)
    or a
    jr nz, preview_call
    call _spectrum_editor_append_hot
    jr measure_done
preview_call:
    dec a
    jr nz, floor_call
    call _spectrum_editor_preview_tick
    jr measure_done
floor_call:
    dec a
    jr nz, max_len_call
    call _spectrum_editor_floor
    jr measure_done
max_len_call:
    call _spectrum_editor_max_len
measure_done:
    ld a, l
    ld (return_value), a
    ld (saved_sp), sp
    ld (saved_ix), ix
    ld (saved_iy), iy
    xor a
    ld (test_result), a
test_done:
    jp test_done

; Records the first eight 3-byte specs; later calls overwrite the eighth.
_spectrum_render_input_cell:
_spectrum_render_square:
_spectrum_render_square_mark:
    push hl
    ld a, (render_count)
    cp 7
    jr c, render_slot
    ld a, 7
render_slot:
    ld l, a
    add a, a
    add a, l
    ld l, a
    ld h, 0
    ld de, render_records
    add hl, de
    ex de, hl
    pop hl
    ld bc, 3
    ldir
    ld hl, render_count
    inc (hl)
    ret

test_result: DEFB 255
mode_seed: DEFB 1
frame_seed: DEFB 0
preview_seed: DEFB 0
key_seed: DEFB 0
len_seed: DEFB 0
cursor_seed: DEFB 0
history_seed: DEFB 0
input_seed: DEFS 43
return_value: DEFB 0
render_count: DEFB 0
render_records: DEFS 24
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
_spectrum_overlay_context: DEFS 8
"""


def check_behavior() -> None:
    product = (ROOT / "asm/spectrum/editor_state.asm").read_text(encoding="ascii")
    for symbol in ("_spectrum_render_input_cell", "_spectrum_overlay_context",
                   "_spectrum_render_square", "_spectrum_render_square_mark"):
        declaration = f"EXTERN {symbol}\n"
        assert declaration in product
        product = product.replace(declaration, "", 1)
    prompt = b"COMMENT: "
    note_cases = (
        # Note length after the key decides the "nn" digits in cells 57-58.
        ("note-append", ord("c"), prompt + b"ab", 11, 11, "append", 3, b" 3"),
        ("note-tens", ord("z"), prompt + b"x" * 9, 18, 18, "append", 3, b"10"),
        ("note-last-slot", ord("z"), prompt + b"x" * 31, 40, 40, "append", 3, b"32"),
        ("note-full", ord("z"), prompt + b"x" * 32, 41, 41, "consume", 3, b""),
        ("note-mid-line", ord("z"), prompt + b"ab", 11, 9, "cold", 3, b""),
        ("note-control", 8, prompt, 9, 9, "cold", 3, b""),
    )
    cases = tuple(case + (1, b"") for case in (
        ("ordinary", ord("c"), b"ab", 2, 2, "append"),
        ("space", 32, b"a", 1, 1, "append"),
        ("ascii-high", 126, b"", 0, 0, "append"),
        ("last-slot", ord("z"), b"x" * 41, 41, 41, "append"),
        ("control", 31, b"ab", 2, 2, "cold"),
        ("non-ascii", 127, b"ab", 2, 2, "cold"),
        ("full", ord("z"), b"x" * 42, 42, 42, "consume"),
        ("full-mid-line", ord("z"), b"x" * 42, 42, 10, "consume"),
        ("mid-line", ord("z"), b"abc", 3, 1, "cold"),
    )) + note_cases
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        harness = temp / "editor_append.asm"
        harness.write_text(HARNESS + "\n" + product, encoding="ascii")
        binary = temp / "editor_append.bin"
        symbols = assemble_vector(required_tool("z80asm"), harness, [], binary)
        address = lambda name: symbol_address(symbols, name)
        original = binary.read_bytes()

        for name, key, text, length, cursor, outcome, mode, digits in cases:
            image = bytearray(original)

            def patch(label: str, value: bytes) -> None:
                offset = address(label) - 0x8000
                image[offset:offset + len(value)] = value

            seed = bytearray(43)
            seed[:len(text)] = text
            patch("key_seed", bytes((key,)))
            patch("len_seed", bytes((length,)))
            patch("cursor_seed", bytes((cursor,)))
            patch("history_seed", b"\x04")
            patch("mode_seed", bytes((mode,)))
            patch("input_seed", seed)
            binary.write_bytes(image)
            result, _, pc, _, _ = execute_vector(
                required_tool("z88dk-ticks"), binary, symbols, counter=100000
            )
            ram = binary.with_suffix(".ram").read_bytes()
            label = f"editor append {name}"
            assert result == 0 and pc == address("test_done"), label
            handled = outcome != "cold"
            assert ram[address("return_value")] == handled, label
            expected = bytearray(seed)
            expected_len = length
            expected_cursor = cursor
            expected_history = 4
            expected_render = b""
            if outcome == "append":
                expected[length] = key
                expected[length + 1] = 0
                expected_len += 1
                expected_cursor += 1
                expected_history = 0xff
                expected_render = bytes((cursor, key, 0, cursor + 1, 32, 1))
                if digits:
                    expected_render += bytes((
                        59, ord("/"), 0, 60, ord("3"), 0, 61, ord("2"), 0,
                        57, digits[0], 0, 58, digits[1], 0))
            assert ram[0x5eb2:0x5edd] == expected, label
            assert ram[address("_local_input_len")] == expected_len, label
            assert ram[address("_local_input_cursor")] == expected_cursor, label
            assert ram[address("_local_input_mode")] == mode, label
            assert ram[address("_input_history_count")] == 3, label
            assert ram[address("_input_history_pos")] == expected_history, label
            assert ram[address("render_count")] == len(expected_render) // 3, label
            assert ram[address("render_records"):address("render_records") + 24] == (
                expected_render.ljust(24, b"\0")
            ), label
            if outcome == "append":
                assert ram[address("_spectrum_overlay_context"):
                           address("_spectrum_overlay_context") + 3] == expected_render[-3:], label
            for saved, expected_value in (
                ("saved_sp", 0xff00),
                ("saved_ix", 0x1234),
                ("saved_iy", 0x5c3a),
            ):
                got = int.from_bytes(
                    ram[address(saved):address(saved) + 2], "little"
                )
                assert got == expected_value, (label, saved, got)
        preview_cases = (
            (0, 0, 255, 0), (1, 0, 255, 0),
            (2, 0, 255, 2), (2, 15, 0, 0), (2, 16, 0, 1),
            (2, 31, 16, 0), (2, 32, 16, 2), (2, 0, 16, 2),
        )
        for mode, frame, previous, draws in preview_cases:
            image = bytearray(original)
            seed = bytearray(43)
            seed[:6] = b"d7e8n\0"
            seed[6:10] = bytes((0, 4, ord('N'), previous))
            patch("input_seed", seed)
            patch("mode_seed", bytes((mode,)))
            patch("frame_seed", bytes((frame,)))
            patch("preview_seed", b"\x01")
            binary.write_bytes(image)
            result, _, pc, _, _ = execute_vector(
                required_tool("z88dk-ticks"), binary, symbols, counter=100000)
            ram = binary.with_suffix(".ram").read_bytes()
            label = ("preview", mode, frame, previous)
            assert result == 0 and pc == address("test_done"), label
            assert ram[address("render_count")] == draws, label
            if draws:
                seed[9] = frame & 16
                expected = bytes((0, 4, ord('N')))
                expected += bytes((0, 4, 1)) if draws == 2 else b"\0" * 3
                assert ram[address("render_records"):address("render_records") + 6] == expected, label
            assert ram[0x5eb2:0x5edd] == seed, label
            for saved, value in (("saved_sp", 0xff00), ("saved_ix", 0x1234), ("saved_iy", 0x5c3a)):
                assert int.from_bytes(ram[address(saved):address(saved) + 2], "little") == value, label
        # Mode helpers shared by the hot path and INPUT_EDIT: L per mode.
        helper_cases = (
            (2, 1, 0), (2, 2, 0), (2, 3, 9),
            (3, 1, 42), (3, 2, 42), (3, 3, 41),
        )
        for routine, mode, value in helper_cases:
            image = bytearray(original)
            patch("mode_seed", bytes((mode,)))
            patch("preview_seed", bytes((routine,)))
            binary.write_bytes(image)
            result, _, pc, _, _ = execute_vector(
                required_tool("z88dk-ticks"), binary, symbols, counter=100000)
            ram = binary.with_suffix(".ram").read_bytes()
            label = ("mode helper", routine, mode)
            assert result == 0 and pc == address("test_done"), label
            assert ram[address("return_value")] == value, label
            assert ram[address("render_count")] == 0, label
    print(f"Resident editor ASM vectors passed ({len(cases)} append, "
          f"{len(preview_cases)} preview, {len(helper_cases)} mode helper)")


def check_linked_bytes(build_dir: Path, preview: bool = False) -> None:
    product = (ROOT / "asm/spectrum/editor_state.asm").read_text(encoding="ascii")
    map_path = build_dir / "SHATRANJ.map"
    code_path = build_dir / "SHATRANJ_CODE.bin"
    symbols = map_path.read_text(encoding="utf-8")
    name = "preview_tick" if preview else "append_hot"
    end_name = "editor_preview_tick_end" if preview else "editor_append_hot_end"
    start = symbol_address(symbols, f"_spectrum_editor_{name}")
    end = symbol_address(symbols, end_name)
    origin = symbol_address(symbols, "__CODE_head")
    routine = product[product.index(f"_spectrum_editor_{name}:"):
                      product.index(f"{end_name}:")]
    definitions = "SECTION code_user\n" + "".join(
        line + "\n" for line in product.splitlines()
        if line.startswith("editor_") and " EQU " in line
    )
    for symbol in (
        "_local_input_len",
        "_local_input_cursor",
        "_local_input_mode",
        "_input_history_pos",
        "_spectrum_render_input_cell",
        "_spectrum_overlay_context",
        "_spectrum_render_square",
        "_spectrum_render_square_mark",
    ):
        definitions += f"DEFC {symbol} = 0x{symbol_address(symbols, symbol):04x}\n"

    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        source = temp / "linked_editor_append.asm"
        binary = temp / "linked_editor_append.bin"
        source.write_text(definitions + routine, encoding="ascii")
        result = subprocess.run(
            [
                required_tool("z80asm"),
                "-b",
                f"-r=0x{start:04x}",
                "-O=.",
                f"-o={binary.name}",
                source.name,
            ],
            cwd=temp,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        expected = binary.read_bytes()
    linked = code_path.read_bytes()[start - origin:end - origin]
    assert len(expected) == end - start, (build_dir, len(expected), end - start)
    assert linked == expected, f"{build_dir}: linked editor {name} differs from source"
    print(f"{build_dir}: linked editor {name} bytes match ({len(linked)} bytes)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--linked-build", action="append", type=Path, default=[])
    parser.add_argument("--linked-only", action="store_true")
    args = parser.parse_args()

    if not args.linked_only:
        check_behavior()
    for build_dir in args.linked_build:
        check_linked_bytes(build_dir)
        check_linked_bytes(build_dir, preview=True)


if __name__ == "__main__":
    main()
