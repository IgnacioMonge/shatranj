"""Run the linked REVIEW_IO move formatter and GUI_LOG undo on Classic or Next."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import required_tool, symbol_address


LOG = 0x0800
BATCH = 2048
SLOT = 10  # both guards plus room for a seven-character SAN
CANARY = 0xA5
STACK = 0xFF00


class LinkedVector:
    def __init__(self, tmp, build, overlay, body, imports):
        resident = (build / "SHATRANJ.map").read_text()
        mapping = (build / f"ovl/{overlay}/SHATRANJ_{overlay}.map").read_text()
        self.temp = tmp
        self.ram = bytearray(65536)
        for path, address in (
            ("SHATRANJ_CODE.bin", symbol_address(resident, "__CODE_head")),
            (f"SHATRANJ_{overlay}.OVL", symbol_address(resident, "_overlay_code_slot")),
        ):
            data = (build / path).read_bytes()
            self.ram[address : address + len(data)] = data
        self.imports = {name: symbol_address(mapping, name) for name in imports}
        source = tmp / "vector.asm"
        source.write_text(
            "".join(f"{name} EQU {address}\n" for name, address in self.imports.items())
            + f"""SECTION code_user
start:
    ld sp,{STACK}
    ld ix,0x1234
    ld iy,0x5c3a
    call run
    ld (registers),sp
    ld (registers+2),ix
    ld (registers+4),iy
done: halt
registers: defs 6
"""
            + body,
            encoding="ascii",
        )
        result = subprocess.run(
            [
                required_tool("z80asm"),
                "-b",
                "-m",
                "-r=256",
                "-O=.",
                "-o=vector.bin",
                str(source),
            ],
            cwd=tmp,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        harness = (tmp / "vector.bin").read_bytes()
        assert 0x100 + len(harness) < LOG
        self.ram[0x100 : 0x100 + len(harness)] = harness
        self.symbols = (tmp / "vector.map").read_text()
        self.ticks = required_tool("z88dk-ticks")

    def at(self, name):
        return symbol_address(self.symbols, name)

    def run(self, memory):
        initial = self.temp / "input.bin"
        output = self.temp / "output.ram"
        initial.write_bytes(memory)
        done = self.at("done")
        subprocess.run(
            [
                self.ticks,
                "-mz80",
                "-l",
                "0",
                "-pc",
                "100",
                "-end",
                f"{done:x}",
                "-counter",
                "5000000",
                "-output",
                str(output),
                str(initial),
            ],
            check=True,
            capture_output=True,
        )
        ram = output.read_bytes()
        assert int.from_bytes(ram[0x10006:0x10008], "little") == done, (
            "vector timed out"
        )
        reg = self.at("registers")
        assert ram[reg : reg + 6] == bytes.fromhex("00 ff 34 12 3a 5c"), "SP/IX/IY"
        return ram


def move_coordinates(packed):
    def square(value):
        return bytes((ord("a") + (value & 7), ord("8") - ((value >> 3) & 7)))

    promotion = (packed >> 12) & 7
    suffix = b"qrbn"[promotion - 1 : promotion] if 1 <= promotion <= 4 else b""
    return square(packed) + square(packed >> 6) + suffix


def check_review(tmp, build):
    vector = LinkedVector(
        tmp,
        build,
        "REVIEW_IO",
        f"""
run:
    ld hl,{LOG + 1}
    ld (output_ptr),hl
next_move:
    ld a,(want_san)
    push af
    inc sp
    ld hl,record
    push hl
    ld hl,(output_ptr)
    push hl
    call _panel_move
    pop bc
    pop de
    inc sp
    ld hl,(output_ptr)
    ld de,{SLOT}
    add hl,de
    ld (output_ptr),hl
    ld hl,(record)
    inc hl
    ld (record),hl
    ld hl,(cases)
    dec hl
    ld (cases),hl
    ld a,h
    or l
    jr nz,next_move
    ret
output_ptr: defw 0
cases: defw 0
want_san: defb 0
record: defs 15
""",
        ("_panel_move",),
    )

    def batch(start, count, mode, san):
        ram = vector.ram.copy()
        record = vector.at("record")
        seed = start.to_bytes(2, "little") + b"\x91" * 5 + san.ljust(8, b"\0")
        ram[record : record + 15] = seed
        ram[vector.at("want_san")] = mode
        index = vector.at("cases")
        ram[index : index + 2] = count.to_bytes(2, "little")
        expected = bytearray([CANARY]) * (count * SLOT)
        ram[LOG : LOG + len(expected)] = expected
        for i in range(count):
            text = san if mode and san else move_coordinates(start + i)
            first = i * SLOT + 1
            expected[first : first + len(text)] = text
        result = vector.run(ram)
        actual = result[LOG : LOG + len(expected)]
        if actual != expected:
            row = (
                next(
                    i
                    for i, pair in enumerate(zip(actual, expected))
                    if pair[0] != pair[1]
                )
                // SLOT
            )
            slot = slice(row * SLOT, (row + 1) * SLOT)
            raise AssertionError(
                (hex(start + row), mode, san, actual[slot], expected[slot])
            )
        assert (
            result[record : record + 15]
            == ((start + count) & 65535).to_bytes(2, "little") + seed[2:]
        ), "move record was modified"

    for start in range(0, 65536, BATCH):
        batch(start, BATCH, 0, b"Ignored")
    for length in range(8):
        batch(0x1FF, 16, 0x80, b"O-O-O+#"[:length])
    return 65536 + 8 * 16


def check_undo(tmp, build):
    vector = LinkedVector(
        tmp,
        build,
        "GUI_LOG",
        """
run:
    ld hl,context
    call _gui_log_remove_last_move_ovl
    ld a,l
    ld (result),a
    ret
render:
    ld (row_pointer),hl
    ld de,row_at_render
    ld bc,32
    ldir
    ld hl,render_calls
    inc (hl)
    ld a,(_move_line_count)
    ld (count_at_render),a
    ld hl,(_last_ply_seen)
    ld (ply_at_render),hl
    ret
context: defs 8
result: defb 0
render_calls: defb 0
row_pointer: defw 0
count_at_render: defb 0
ply_at_render: defw 0
row_at_render: defs 32
""",
        (
            "_gui_log_remove_last_move_ovl",
            "_spectrum_render_move_at",
            "_move_line_count",
            "_last_ply_seen",
            "move_lines",
        ),
    )
    at = vector.at
    addresses = vector.imports
    render = addresses["_spectrum_render_move_at"]
    vector.ram[render : render + 3] = b"\xc3" + at("render").to_bytes(2, "little")
    rows, count, last = (
        addresses[n] for n in ("move_lines", "_move_line_count", "_last_ply_seen")
    )
    context = at("context")
    cases = 0
    for ply in (0, 1, 2, 255, 256, 65535):
        for used in range(8):
            for repaint in (0, 1, 0x80):
                ram = vector.ram.copy()
                data = bytes(range(226))  # bookend the seven 32-byte rows
                ram[rows - 1 : rows + 225] = data
                args = ply.to_bytes(2, "little") + bytes((33, 44, repaint, 66, 77, 88))
                ram[context : context + 8] = args
                ram[count] = used
                ram[last : last + 2] = b"\xcd\xab"
                expected = bytearray(data)
                position = (used - 1) * 32
                valid = bool(ply and used)
                if valid and ply & 1:
                    expected[1 + position : 33 + position] = b" " * 32
                elif valid:
                    expected[19 + position : 33 + position] = b" " * 13 + b"\0"
                result = vector.run(ram)
                case = (ply, used, repaint)
                assert result[rows - 1 : rows + 225] == expected, case
                assert (
                    result[context : context + 8] == args and result[at("result")] == 1
                ), case
                assert result[count] == used - (valid and (ply & 1)), case
                assert result[last : last + 2] == (
                    ply - 1 if valid else 0xABCD
                ).to_bytes(2, "little"), case
                assert result[at("render_calls")] == int(valid and bool(repaint)), case
                if valid and repaint:
                    assert (
                        int.from_bytes(
                            result[at("row_pointer") : at("row_pointer") + 2], "little"
                        )
                        == rows + position
                    ), case
                    assert (
                        result[at("row_at_render") : at("row_at_render") + 32]
                        == expected[1 + position : 33 + position]
                    ), case
                    assert result[at("count_at_render")] == result[count], case
                    assert (
                        result[at("ply_at_render") : at("ply_at_render") + 2]
                        == result[last : last + 2]
                    ), case
                cases += 1
    return cases


def check_mark(tmp, build):
    vector = LinkedVector(
        tmp,
        build,
        "GUI_LOG",
        """
run:
    ld hl,context
    call _gui_log_add_move_ovl_entry
    ld a,l
    ld (result),a
    ret
render:
    ld (row_pointer),hl
    ld hl,render_calls
    inc (hl)
    ret
context: defs 8
result: defb 0
render_calls: defb 0
row_pointer: defw 0
""",
        (
            "_gui_log_add_move_ovl_entry",
            "_spectrum_render_move_at",
            "_move_line_count",
            "_last_ply_seen",
            "move_lines",
        ),
    )
    at = vector.at
    addresses = vector.imports
    render = addresses["_spectrum_render_move_at"]
    vector.ram[render : render + 3] = b"\xc3" + at("render").to_bytes(2, "little")
    rows, count, last = (
        addresses[n] for n in ("move_lines", "_move_line_count", "_last_ply_seen")
    )
    context = at("context")
    cases = 0

    def run_case(ply, used, row_bytes, suffix, render_flag, expected_bytes, expect_render):
        nonlocal cases
        ram = vector.ram.copy()
        guard = bytes(range(226))
        ram[rows - 1 : rows + 225] = guard
        row_at = max(0, used - 1) * 32
        if row_bytes is not None:
            ram[rows + row_at : rows + row_at + 32] = row_bytes
        ram[count] = used
        ram[last : last + 2] = ply.to_bytes(2, "little")
        ram[context : context + 8] = bytes((ord(suffix) if suffix else 0, 0, 0, 0, 0x40 | render_flag, 0, 0, 0))
        result = vector.run(ram)
        assert result[at("result")] == 1
        assert result[at("render_calls")] == int(expect_render), (ply, used, suffix, render_flag)
        if expect_render:
            assert int.from_bytes(result[at("row_pointer") : at("row_pointer") + 2], "little") == rows + row_at
        if expected_bytes is not None:
            assert result[rows + row_at : rows + row_at + 32] == expected_bytes, (ply, suffix, result[rows + row_at : rows + row_at + 32])
        assert result[rows - 1] == guard[0] and result[rows + 224] == guard[-1]
        cases += 1

    # White slot: draw '=', repaint 0 and 1.
    white_in = b"--:-- e2e4   \0" + b" " * 18
    white_eq = b"--:-- e2e4=  \0" + b" " * 18
    for r in (0, 1):
        run_case(1, 1, white_in, "=", r, white_eq, r == 1)
    # Black slot after early scroll / reserve: move_line_count=6, even ply=14.
    black_in = b"12:34 Nf3    \0    12:34 g8f6   \0"
    black_res = b"12:34 Nf3    \0    12:34 g8f6$  \0"
    run_case(14, 6, black_in, "$", 1, black_res, True)
    # 7-char move replaces 7th col without corrupting NUL at +13.
    full7_in = b"12:34 Nf3    \0    12:34 exd8=Q+\0"
    full7_res = b"12:34 Nf3    \0    12:34 exd8=Q$\0"
    run_case(8, 2, full7_in, "$", 1, full7_res, True)
    # Empty log, ply 0, zero suffix, RESTORED slot, already '#' or '=' or '$': no-ops.
    run_case(1, 0, None, "=", 1, None, False)
    run_case(0, 1, white_in, "=", 1, white_in, False)
    run_case(1, 1, white_in, None, 1, white_in, False)
    restored = b"RESTORED\0" + b" " * 23
    run_case(1, 1, restored, "$", 1, restored, False)
    mate = b"12:34 Qxh7#  \0" + b" " * 18
    run_case(3, 2, mate, "$", 1, mate, False)
    run_case(1, 1, white_eq, "$", 1, white_eq, False)
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("builds", nargs="+", type=Path)
    for build in parser.parse_args().builds:
        with tempfile.TemporaryDirectory(prefix="move-display-z80-") as directory:
            tmp = Path(directory)
            review = check_review(tmp, build)
            undo = check_undo(tmp, build)
            mark = check_mark(tmp, build)
        print(
            f"Linked move display ({build}): {review} REVIEW_IO moves, {undo} GUI_LOG undos, {mark} GUI_LOG marks passed"
        )
