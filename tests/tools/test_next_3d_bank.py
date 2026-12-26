#!/usr/bin/env python3
"""Run the actual banked renderer kernels under z88dk-ticks' Next MMU model.

No firmware build or external emulator is required; generated assets are reused.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gen_next_3d_runtime import generate, theme_palettes
from gen_overlay_defs import parse_map
from make_next_3d_assets import PIECE_SETS, frame_image, encode_frame
from next_3d_art import Screen

ASSETS = ROOT / "build/nex/board3d/assets"


class BankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembler = shutil.which("z88dk-z80asm")
        cls.ticks = shutil.which("z88dk-ticks")
        if not cls.assembler or not cls.ticks:
            raise unittest.SkipTest("z88dk-z80asm and z88dk-ticks are required")
        if not (ASSETS / "next_3d.bin").exists():
            raise unittest.SkipTest(f"generated 3D assets are required: {ASSETS}")
        cls.temporary = tempfile.TemporaryDirectory(prefix="next_3d_bank_")
        cls.work = Path(cls.temporary.name)
        generate(ASSETS, cls.work)
        cls.layout = json.loads((ASSETS / "next_3d_layout.json").read_text())
        cls.resources = (ASSETS / "next_3d.bin").read_bytes()
        cls.kernel = (ROOT / "asm/next/board3d_bank.asm").read_text()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "temporary"):
            cls.temporary.cleanup()

    def native_cycles(self, vectors):
        """Time independent vectors in parallel; assembling takes most of each."""

        def cycles(vector):
            worker = copy.copy(self)
            with tempfile.TemporaryDirectory(dir=self.work) as folder:
                worker.run_asm(
                    *vector, count=0, timed=("timed", "timed_done"), folder=Path(folder)
                )
            return worker.last_cycles, worker.last_symbols

        with ThreadPoolExecutor(os.cpu_count()) as pool:
            return list(pool.map(cycles, vectors))

    def run_asm(
        self, body, data=b"", count=1, cycles=4000000, timed=None, folder=None
    ):
        folder = folder or self.work
        (folder / "payload.bin").write_bytes(data)
        source = folder / "vector.asm"
        source.write_text(
            "ORG 0x4000\n"
            + self.kernel
            + """
    ; z80asm's $ is section-relative; test code must stay above borrowed MMUs.
    DEFS 0x6000-$
test_start:
    di
    ld sp, 0xff00
"""
            + body
            + """
    ; ticks dumps a contiguous allocation from slot0, so restore its flat RAM.
    DEFB 0xed,0x91,0x50,255
test_done:
    jr test_done
payload:
    BINARY "payload.bin"
"""
        )
        binary = folder / "vector.bin"
        assembled = subprocess.run(
            [
                self.assembler,
                "-b",
                "-m",
                f"-I={ROOT}",
                f"-I={self.work}",
                f"-o={binary}",
                str(source),
            ],
            cwd=folder,
            capture_output=True,
            text=True,
        )
        self.assertEqual(assembled.returncode, 0, assembled.stdout + assembled.stderr)
        symbols = parse_map(binary.with_suffix(".map"))
        self.assertEqual(symbols["B3_SCRATCH"], symbols["b3_end"])
        self.assertLessEqual(symbols["b3_end"] + 1024, symbols["b3_snapshots"])
        self.assertLessEqual(symbols["payload"] + len(data), 0xF000)
        output = folder / "vector.ram"
        command = [
            self.ticks,
            "-mz80n",
            "-b",
            "zxn",
            "-l",
            "0x4000",
            "-pc",
            f"{symbols['test_start']:04x}",
            "-end",
            f"{symbols[timed[1] if timed else 'test_done']:04x}",
            "-counter",
            str(cycles),
            "-output",
            str(output),
            str(binary),
        ]
        if timed:
            command.extend(("-start", f"{symbols[timed[0]]:04x}"))
        run = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        ram = output.read_bytes()
        # ticks appends registers to its 64 KiB memory image, including PC.
        self.last_cycles = int(run.stdout.strip().splitlines()[-1])
        self.last_symbols = symbols
        self.assertLess(
            self.last_cycles, cycles, "kernel exceeded the bounded vector budget"
        )
        self.assertEqual(
            int.from_bytes(ram[0x10006:0x10008], "little"),
            symbols[timed[1] if timed else "test_done"],
        )
        return ram[0xF000 : 0xF000 + count]

    def test_window_registers_and_native_ui_removal(self):
        for register in (0x68, 0x14, 0x15, 0x60, 0x61, 0x62):
            self.assertNotIn(f"0xed, 0x91, 0x{register:02x},", self.kernel)
        self.assertNotIn("b3_banner", self.kernel)
        self.assertIn("0xed, 0x91, 0x70, 0x20", self.kernel)
        for value in (16, 87, 64, 207):
            self.assertIn(f"0xed, 0x91, 0x18, {value}", self.kernel)
        self.assertEqual(self.layout["sections"]["background"]["bytes"], 144 * 144)

    def test_present_tracks_display_cursor_from_c(self):
        self.assertEqual(
            self.run_asm(
                """
    xor a
    ld (b3_phase), a
    ld (b3_style), a
    ld (b3_dirty), a
    ld (b3_coord), a
    ld b, 0
    ld c, 64
    ld a, B3_PRESENT
    call b3_entry
    ld (0xf000), a
    ld a, (b3_coord_file)
    ld (0xf001), a
    ld a, (b3_coord_rank)
    ld (0xf002), a
""",
                count=3,
            ),
            bytes((1, 7, 15)),
        )

    def test_cache_marks_and_snapshot_are_independent(self):
        actual = self.run_asm(
            """
    ; A second RESET must invalidate dirty snapshots and their flags.
    ld hl, b3_snapshots
    ld de, b3_snapshots+1
    ld bc, 0x6000-b3_snapshots-1
    ld (hl), 0xa5
    ldir
    xor a
    ld c, 0
    call b3_entry
    ld a, B3_CELL
    ld b, 17
    ld c, 'Q'
    call b3_entry
    ld a, B3_MARK
    ld b, 17
    ld c, 5
    call b3_entry
    ld a, B3_PRESENT
    ld bc, 0
    call b3_entry
    ld a, B3_CELL
    ld b, 17
    ld c, 'n'
    call b3_entry
    ld a, (B3_BOARD+17)
    ld (0xf000), a
    ld a, (B3_MARKS+17)
    ld (0xf001), a
    ld a, (B3_SNAPSHOT+17)
    ld (0xf002), a
    ld a, (B3_SNAPSHOT+64+17)
    ld (0xf003), a
    ld a, (b3_dirty)
    ld (0xf004), a
    ld a, (b3_phase)
    ld (0xf005), a
""",
            count=6,
        )
        self.assertEqual(actual, b"n\0Q\5\1\1")

    def test_theme_palettes_preserve_piece_detail_and_selection(self):
        base = (ASSETS / "next_3d_palette.bin").read_bytes()
        palettes = theme_palettes(base)
        self.assertEqual(len(palettes), 5)
        self.assertEqual(len(set(palettes)), 5)
        self.assertEqual({palette[26:28] for palette in palettes}, {b"\xe0\x00"})
        for palette in palettes:
            self.assertEqual(len(palette), 32)
            for index in range(16):
                if index not in (4, 7, 8, 10, 12, 13, 14):
                    self.assertEqual(
                        palette[index * 2 : index * 2 + 2],
                        base[index * 2 : index * 2 + 2],
                        index,
                    )
            self.assertTrue(all(v in (0, 1) for v in palette[1::2]))
            self.assertNotEqual(palette[16:18], palette[20:22])
            self.assertNotIn(palette[26:28], (palette[16:18], palette[20:22]))
            self.assertNotIn(palette[28:30], (b"\0\0", palette[20:22]))
        # Black pieces: neutral dark shade, light shade tinted towards the board.
        self.assertEqual(
            [palette[8:10] for palette in palettes],
            [b"\x49\x00", b"\x49\x01", b"\x4d\x00", b"\x69\x00", b"\x68\x01"],
        )
        self.assertEqual(palettes[0][8:10], base[8:10])
        self.assertEqual(palettes[0][16:18], b"\0\0")
        self.assertEqual(palettes[0][20:22], b"\xff\x01")
        self.assertEqual(palettes[0][24:26], b"\xff\x01")
        body = ""
        choices = (0, 1, 2, 3, 4, 5, 255)
        for i, theme in enumerate(choices):
            body += f"""    ld d, {theme}
    call b3_palette_for_theme
    ld de, {0xF000 + i * 32}
    ld bc, 32
    ldir
"""
        self.assertEqual(
            self.run_asm(body, count=len(choices) * 32),
            b"".join(palettes[i if i < 5 else 0] for i in choices),
        )

    def test_pair_columns_select_all_eight_pages_and_boundary(self):
        body = "    ld a, 18\n    ld (b3_back), a\n"
        expected = bytearray()
        for i, column in enumerate((0, 31, 32, 63, 64, 127, 128, 175, 255)):
            body += f"""    ld a, {column}
    call b3_column_address
    ld a, (b3_dest_page)
    ld (0xf000+{i * 2}), a
    ld a, d
    ld (0xf001+{i * 2}), a
"""
            expected.extend((18 + (column >> 5), 0x20 | (column & 31)))
        body += """    ld a, 31
    call b3_column_address
    call b3_next_column
    ld a, (b3_dest_page)
    ld (0xf012), a
    ld a, d
    ld (0xf013), a
"""
        expected.extend((19, 0x20))
        self.assertEqual(self.run_asm(body, count=len(expected)), expected)

    def test_background_chunk_crosses_source_and_destination_pages(self):
        # Local column 56 starts at byte 8064 and crosses the 8192-byte source page.
        offset = 56 * 144
        data = self.resources[offset : offset + 8 * 144]
        split = 8192 - offset
        body = f"""
    ld a, 70
    DEFB 0xed,0x92,0x53
    ld hl, payload
    ld de, {0x6000 + offset}
    ld bc, {split}
    ldir
    ld a, 71
    DEFB 0xed,0x92,0x53
    ld de, 0x6000
    ld bc, {len(data) - split}
    ldir
    ld a, 18
    ld (b3_back), a
    ld a, 70
    ld (b3_source_page), a
    ld hl, {offset}
    ld (b3_pointer), hl
    ld a, 56
    ld (b3_index), a
    call b3_background
    ld hl, 0xf000
    ld b, 8
    ld a, 88
    call b3_column_address
copy_column:
    ld e, 64
    ld c, 144
copy_row:
    ld a, (de)
    ld (hl), a
    inc hl
    inc e
    dec c
    jr nz, copy_row
    call b3_next_column
    djnz copy_column
"""
        self.assertEqual(self.run_asm(body, data, count=len(data)), data)

    def test_background_fast_copy_handles_exact_boundary_and_one_byte_split(self):
        for offset in (8192 - 144, 8191):
            with self.subTest(offset=offset):
                data = bytes((i * 37 + 13) & 255 for i in range(1152))
                split = 8192 - offset
                body = f"""
    DEFB 0xed,0x91,0x53,70
    ld hl, payload
    ld de, {0x6000 + offset}
    ld bc, {split}
    ldir
    DEFB 0xed,0x91,0x53,71
    ld de, 0x6000
    ld bc, {1152 - split}
    ldir
    ld a, 18
    ld (b3_back), a
    ld a, 70
    ld (b3_source_page), a
    ld hl, {offset}
    ld (b3_pointer), hl
    xor a
    ld (b3_index), a
    call b3_background
    ld hl, (b3_pointer)
    ld (0xf000+1152), hl
    ld a, (b3_source_page)
    ld (0xf002+1152), a
    ld a, (b3_index)
    ld (0xf003+1152), a
    ld a, 32
    call b3_column_address
    ld hl, 0xf000
    ld b, 8
copy_boundary_column:
    ld e, 64
    ld c, 144
copy_boundary_row:
    ld a, (de)
    ld (hl), a
    inc hl
    inc e
    dec c
    jr nz, copy_boundary_row
    call b3_next_column
    djnz copy_boundary_column
"""
                expected = (
                    data + (offset + 1152 - 8192).to_bytes(2, "little") + bytes((71, 8))
                )
                self.assertEqual(
                    self.run_asm(body, data, count=len(expected)), expected
                )

    def test_rectangle_background_uses_real_source_offset_across_page_boundary(self):
        start, end, top, bottom = 87, 93, 65, 207
        offset = (start - 32) * 144
        data = self.resources[offset : (end - 32) * 144]
        page, address = 70 + offset // 8192, offset % 8192
        split = 8192 - address
        body = f"""
    DEFB 0xed,0x91,0x53,{page}
    ld hl, payload
    ld de, {0x6000 + address}
    ld bc, {split}
    ldir
    DEFB 0xed,0x91,0x53,{page + 1}
    ld de, 0x6000
    ld bc, {len(data) - split}
    ldir
    ld a, 18
    ld (b3_back), a
    ld a, 1
    ld (b3_partial), a
    ld a, {start}
    ld (b3_index), a
    ld (b3_clip_left), a
    ld a, {end}
    ld (b3_clip_right), a
    ld a, {top}
    ld (b3_clip_top), a
    ld a, {bottom}
    ld (b3_clip_bottom), a
    ld b, {end - start}
restore_rectangle:
    push bc
    call b3_background
    pop bc
    djnz restore_rectangle
    ld a, {start}
    call b3_column_address
    ld hl, 0xf000
    ld b, {end - start}
copy_rectangle_column:
    ld e, {top}
    ld c, {bottom - top}
copy_rectangle_row:
    ld a, (de)
    ld (hl), a
    inc hl
    inc e
    dec c
    jr nz, copy_rectangle_row
    call b3_next_column
    djnz copy_rectangle_column
"""
        expected = b"".join(
            data[col * 144 + top - 64 : col * 144 + bottom - 64]
            for col in range(end - start)
        )
        self.assertEqual(self.run_asm(body, data, count=len(expected)), expected)

    def test_sync_only_dirties_changed_cache_and_reset_preserves_front(self):
        data = bytes(range(128))
        actual = self.run_asm(
            """
    ld a, 18
    ld (b3_front), a
    xor a
    ld c, 0
    call b3_entry
    ld a, (b3_front)
    ld (0xf000), a
    ld a, B3_SYNC
    ld hl, payload
    call b3_entry
    ld a, (B3_BOARD+63)
    ld (0xf001), a
    ld a, (B3_MARKS+63)
    ld (0xf002), a
    xor a
    ld (b3_dirty), a
    ld a, B3_SYNC
    ld hl, payload
    call b3_entry
    ld a, (b3_dirty)
    ld (0xf003), a
    ld a, 201
    ld (payload+64), a
    ld a, B3_SYNC
    ld hl, payload
    call b3_entry
    ld a, (b3_dirty)
    ld (0xf004), a
    ld a, (B3_MARKS)
    ld (0xf005), a
""",
            data,
            count=6,
        )
        self.assertEqual(actual, bytes((18, 63, 127, 0, 1, 201)))

    def test_clear_writes_exactly_one_2048_byte_chunk(self):
        actual = self.run_asm(
            """
    DEFB 0xed,0x91,0x51,18
    ld hl, 0x2000
    ld de, 0x2001
    ld bc, 8191
    ld (hl), 0xa5
    ldir
    ld a, 18
    ld (b3_back), a
    ld a, 1
    ld (b3_index), a
    call b3_clear
    ld a, (0x2000)
    ld (0xf000), a
    ld a, (0x27ff)
    ld (0xf001), a
    ld a, (0x2800)
    ld (0xf002), a
    ld a, (0x2fff)
    ld (0xf003), a
    ld a, (0x3000)
    ld (0xf004), a
    ld a, (0x3fff)
    ld (0xf005), a
    ld a, (b3_index)
    ld (0xf006), a
""",
            count=7,
        )
        self.assertEqual(actual, bytes((0xA5, 0xA5, 0, 0, 0xA5, 0xA5, 2)))

    def test_each_buffer_is_cleared_once_and_reset_preserves_initialization(self):
        body = """
    xor a
    ld (b3_initialized), a
"""
        expected = bytearray()
        for number, front in enumerate((82, 18, 82, 18)):
            body += f"""
    ld a, {front}
    ld (b3_front), a
    xor a
    ld c, a
    call b3_entry
    ld a, (b3_initialized)
    ld (0xf000+{number * 7}), a
    ld a, B3_PRESENT
    ld bc, 0
    call b3_entry
    ld a, (b3_phase)
    ld (0xf001+{number * 7}), a
    ld a, (b3_index)
    ld (0xf002+{number * 7}), a
"""
            if number < 2:
                body += (
                    """
    ld b, 23
finish_cold_"""
                    + str(number)
                    + """:
    push bc
    ld a, B3_PRESENT
    ld bc, 0
    call b3_entry
    pop bc
    djnz finish_cold_"""
                    + str(number)
                    + "\n"
                )
            body += f"""
    ld a, (b3_initialized)
    ld (0xf003+{number * 7}), a
    ld a, (b3_source_page)
    ld (0xf004+{number * 7}), a
    ld hl, (b3_pointer)
    ld (0xf005+{number * 7}), hl
"""
            expected.extend(
                (
                    (0, 2, 3, 3)[number],
                    1 if number < 2 else 2,
                    1 if number < 2 else 8,
                    2 if number == 0 else 3,
                    70,
                )
            )
            expected.extend((0 if number < 2 else 1152).to_bytes(2, "little"))
        self.assertEqual(self.run_asm(body, count=len(expected)), expected)

    def test_all_board_raster_stays_inside_restored_background_crop(self):
        geometry = Screen()
        for row in range(8):
            for col in range(8):
                _, cy = geometry.point(*geometry.project(col + 0.5, row + 0.5))
                self.assertLessEqual(cy + 1, 207)
                for x, y in (
                    (col, row),
                    (col + 1, row),
                    (col + 1, row + 1),
                    (col, row + 1),
                    (col + 0.5, row + 0.5),
                ):
                    px, py = geometry.point(*geometry.project(x, y))
                    self.assertTrue(64 <= px <= 351 and 64 <= py <= 207)
        for frame in self.layout["frames"]:
            for col in range(8):
                cx, cy = geometry.point(
                    *geometry.project(col + 0.5, frame["rank"] + 0.5)
                )
                left, top = cx // 2 + frame["x_offset_pair"], cy + frame["y_offset"]
                self.assertTrue(32 <= left and left + frame["columns"] <= 176)
                self.assertTrue(64 <= top and top + frame["height"] <= 208)
                self.assertEqual(frame["height"] % 4, 0)
        offset = self.layout["sections"]["coordinates"]["offset"]
        for count in self.layout["coordinate_counts"]:
            self.assertEqual(
                int.from_bytes(self.resources[offset : offset + 2], "little"), count
            )
            offset += 2
            for _ in range(count):
                x = int.from_bytes(self.resources[offset : offset + 2], "little") & 1023
                y = self.resources[offset + 2]
                self.assertTrue(64 <= x <= 351 and 64 <= y <= 207)
                offset += 3

    def test_background_crop_restores_pixels_from_old_piece_and_marks(self):
        frame = next(
            f
            for f in self.layout["frames"]
            if f["rank"] == 7 and f["kind"] == "P" and f["white"]
        )
        offset = self.layout["sections"]["frames"]["offset"] + frame["offset"]
        packed = self.resources[offset : offset + frame["packed_bytes"]]
        page, address = 70 + offset // 8192, offset % 8192
        cx, _ = Screen().point(*Screen().project(3.5, 7.5))
        column = cx // 2 // 8 * 8
        bg_offset = (column - 32) * 144
        background = self.resources[bg_offset : bg_offset + 1152]
        bg_page, bg_address = 70 + bg_offset // 8192, bg_offset % 8192
        first = min(len(background), 8192 - bg_address)
        spill = ""
        if first < len(background):
            spill = f"""
    DEFB 0xed,0x91,0x53,{bg_page + 1}
    ld de, 0x6000
    ld bc, {len(background) - first}
    ldir
"""
        for operation in ("b3_marks", "b3_piece"):
            with self.subTest(operation=operation):
                body = f"""
    DEFB 0xed,0x91,0x53,{page}
    ld hl, payload
    ld de, {0x6000 + address}
    ld bc, {len(packed)}
    ldir
    DEFB 0xed,0x91,0x53,{bg_page}
    ld de, {0x6000 + bg_address}
    ld bc, {first}
    ldir
{spill}
    ld a, 18
    ld (b3_back), a
    ld a, 59
    ld (b3_index), a
    ld a, 'P'
    ld (B3_SNAPSHOT+59), a
    ld a, 7
    ld (B3_SNAPSHOT+64+59), a
    call {operation}
    ld a, {column}
    call b3_column_address
    ld hl, 0xf000
    call copy_crop
    ld a, {bg_page}
    ld (b3_source_page), a
    ld hl, {bg_address}
    ld (b3_pointer), hl
    ld a, {column - 32}
    ld (b3_index), a
    call b3_background
    ld a, {column}
    call b3_column_address
    ld hl, 0xf000+1152
    call copy_crop
    jp crop_done
copy_crop:
    ld b, 8
copy_crop_column:
    ld e, 64
    ld c, 144
copy_crop_row:
    ld a, (de)
    ld (hl), a
    inc hl
    inc e
    dec c
    jr nz, copy_crop_row
    call b3_next_column
    djnz copy_crop_column
    ret
crop_done:
"""
                actual = self.run_asm(body, packed + background, count=2304)
                self.assertNotEqual(actual[:1152], background)
                self.assertEqual(actual[1152:], background)

    def test_coordinates_bound_chunk_and_support_full_640_pixel_width(self):
        # Final two pixels must be deferred to the second call.
        points = [(62, 9), (63, 9), (64, 10), (511, 12), (512, 13), (639, 14)] * 10
        points += [(62, 9)] * 4 + [(630, 20), (631, 20)]
        data = len(points).to_bytes(2, "little") + b"".join(
            (x | ((8 if x == 62 else 0 if x == 63 else 1) << 10)).to_bytes(2, "little")
            + bytes((y,))
            for x, y in points
        )
        coordinate_offset = self.layout["sections"]["coordinates"]["offset"]
        page, address = 70 + coordinate_offset // 8192, coordinate_offset % 8192
        body = f"""
    ld a, {page}
    DEFB 0xed,0x92,0x53
    ld hl, payload
    ld de, {0x6000 + address}
    ld bc, {len(data)}
    ldir
    ld a, 18
clear_coordinate_page:
    DEFB 0xed,0x92,0x51
    ld hl, 0x2000
    ld de, 0x2001
    ld bc, 8191
    ld (hl), 0x53
    ldir
    inc a
    cp 28
    jr nz, clear_coordinate_page
    xor a
    ld (b3_index), a
    ld (b3_style), a
    ld (b3_coord_file), a
    ld a, 8
    ld (b3_coord_rank), a
    ld a, 18
    ld (b3_back), a
    call b3_coordinates
    ld a, (b3_remaining)
    ld (0xf000), a
"""
        expected = bytearray((2,))
        for i, (x, y) in enumerate(points[:6] + points[-2:-1]):
            pair = x // 2
            body += f"""    DEFB 0xed,0x91,0x51,{18 + pair // 32}
    ld a, ({0x2000 + (pair % 32) * 256 + y})
    ld (0xf000+{i + 1}), a
"""
            expected.append((0xAA, 0xAA, 0xE3, 0x5E, 0xE3, 0x5E, 0x53)[i])
        body += """    call b3_coordinates
    DEFB 0xed,0x91,0x51,27
    ld a, (0x3b14)
    ld (0xf008), a
    ld a, (b3_remaining)
    ld (0xf009), a
"""
        expected += bytes((0xEE, 0))
        self.assertEqual(self.run_asm(body, data, count=len(expected)), expected)

    def test_marks_follow_square_edges_and_selected_wins_cursor(self):
        for square in range(64):
            with self.subTest(square=square):
                self.assert_mark_outline(square, 7, 0xBB)
        self.assert_mark_outline(27, 3, 0xFF)

    def assert_mark_outline(self, square, marks, ink):
        geometry = Screen()
        row, col = divmod(square, 8)
        points = [
            geometry.point(*geometry.project(x, y))
            for x, y in ((col, row), (col + 1, row), (col + 1, row + 1), (col, row + 1))
        ]
        points = [(x // 2, y) for x, y in points]
        left, right = min(x for x, _ in points), max(x for x, _ in points)
        top, bottom = min(y for _, y in points), max(y for _, y in points)
        pixels = {
            (x, y): 0x53 for x in range(left, right + 1) for y in range(top, bottom + 1)
        }
        cx, cy = geometry.point(*geometry.project(col + 0.5, row + 0.5))
        for dx, rows in ((-1, range(-4, -2)), (0, range(-5, -1)), (1, range(-4, -2))):
            for dy in rows:
                pixels[cx // 2 + dx, cy + dy] = 0xDD
        for start, end in zip(points, points[1:] + points[:1]):
            x, y = start
            ex, ey = end
            dx, dy = abs(ex - x), abs(ey - y)
            sx, sy = 1 if x < ex else -1, 1 if y < ey else -1
            error = dx - dy
            while True:
                pixels[x, y] = ink
                if (x, y) == end:
                    break
                twice = error * 2
                if twice > -dy:
                    error -= dy
                    x += sx
                if twice < dx:
                    error += dx
                    y += sy
        expected = bytes(
            pixels[x, y] for x in range(left, right + 1) for y in range(top, bottom + 1)
        )
        body = f"""
    ld a, 18
clear_mark_page:
    DEFB 0xed,0x92,0x51
    ld hl, 0x2000
    ld de, 0x2001
    ld bc, 8191
    ld (hl), 0x53
    ldir
    inc a
    cp 28
    jr nz, clear_mark_page
    ld a, 18
    ld (b3_back), a
    ld a, {square}
    ld (b3_index), a
    ld a, {marks}
    ld (B3_SNAPSHOT+64+{square}), a
    call b3_marks
    ld a, {square}
    ld (b3_index), a
    ld a, 6
    ld (b3_phase), a
    ld a, B3_PRESENT
    call b3_entry
    ld a, {left}
    call b3_column_address
    ld hl, 0xf000
    ld b, {right - left + 1}
copy_mark_column:
    ld e, {top}
    ld c, {bottom - top + 1}
copy_mark_row:
    ld a, (de)
    ld (hl), a
    inc hl
    inc e
    dec c
    jr nz, copy_mark_row
    call b3_next_column
    djnz copy_mark_column
"""
        self.assertEqual(self.run_asm(body, count=len(expected)), expected)

    def test_short_reader_bounds_and_registers(self):
        import z80

        self.run_asm("    nop\n")
        symbols = self.last_symbols
        kernel = (self.work / "vector.bin").read_bytes()
        dest = symbols["B3_SCRATCH"]
        dictionary = (ASSETS / "next_3d_dictionary.bin").read_bytes()
        self.assertEqual(symbols["b3_dictionary"] + len(dictionary), dest)
        self.assertEqual(kernel[dest - 0x4000 - len(dictionary):dest - 0x4000], dictionary)
        frames = {f["offset"]: f for f in self.layout["frames"]}
        self.assertEqual(len(frames), 240)
        for offset, frame in frames.items():
            pos = self.layout["sections"]["frames"]["offset"] + offset
            src = pos % 8192
            data = self.resources[pos:pos + frame["packed_bytes"]]
            image, _, _ = frame_image(
                frame["source_rank"], frame["kind"], frame["white"], frame["piece_set"]
            )
            expected = encode_frame(image)
            cpu = z80.Z80Machine()
            cpu.memory[:] = b"\xa5" * 65536
            cpu.set_memory_block(0x4000, kernel[:dest - 0x4000])
            cpu.set_memory_block(src, data)
            cpu.pc, cpu.sp = symbols["b3_dzx0_standard"], 0xff00
            cpu.hl, cpu.de, cpu.ix, cpu.iy = src, dest, 0x1234, 0x5c3a
            cpu.set_memory_block(cpu.sp, b"\x00\x60")
            cpu.set_breakpoint(0x6000)
            guard = bytearray(cpu.memory)
            guard[dest:dest + len(expected)] = expected
            cpu.ticks_to_stop = 90000
            cpu.run()
            self.assertEqual((cpu.pc, cpu.sp, cpu.ix, cpu.iy), (0x6000, 0xff02, 0x1234, 0x5c3a))
            self.assertFalse(cpu.iff1 or cpu.iff2 or cpu.f & 1)
            self.assertEqual((cpu.hl, cpu.de), (src + len(data), dest + len(expected)))
            guard[0xfefc:0xff00] = cpu.memory[0xfefc:0xff00]  # offset and one CALL
            self.assertTrue(cpu.memory == guard, f"frame {offset} changed memory outside its output")

    def test_every_compact_frame_and_nibble_mask_on_real_banked_asm(self):
        for frame in self.layout["frames"]:
            piece_set = frame["piece_set"]
            with self.subTest(
                piece_set=piece_set, rank=frame["rank"], kind=frame["kind"], white=frame["white"]
            ):
                offset = self.layout["sections"]["frames"]["offset"] + frame["offset"]
                source_page, address = 70 + offset // 8192, offset % 8192
                data = self.resources[offset : offset + frame["packed_bytes"]]
                # Column 3 places large frames across a framebuffer-page edge.
                square = frame["rank"] * 8 + 3
                char = frame["kind"] if frame["white"] else frame["kind"].lower()
                body = f"""
    ld a, {source_page}
    DEFB 0xed,0x92,0x53
    ld hl, payload
    ld de, {0x6000 + address}
    ld bc, {len(data)}
    ldir
    ld a, 18
clear_page:
    DEFB 0xed,0x92,0x51
    ld hl, 0x2000
    ld de, 0x2001
    ld bc, 8191
    ld (hl), 0x53
    ldir
    inc a
    cp 28
    jr nz, clear_page
    ld a, 18
    ld (b3_back), a
    ld a, {2 * PIECE_SETS.index(piece_set)}
    ld (b3_style), a
    ld a, 4
    ld (b3_phase), a
    ld a, {square}
    ld (b3_index), a
    ld a, '{char}'
    ld (B3_SNAPSHOT+{square}), a
    call b3_piece
    ld a, (b3_left)
    call b3_column_address
    ld hl, 0xf000
    ld b, {frame["columns"]}
copy_piece_column:
    ld a, (b3_top)
    ld e, a
    ld c, {frame["height"]}
copy_piece_row:
    ld a, (de)
    ld (hl), a
    inc hl
    inc e
    dec c
    jr nz, copy_piece_row
    call b3_next_column
    djnz copy_piece_column
"""
                image, _, _ = frame_image(
                    frame["source_rank"], frame["kind"], frame["white"], piece_set
                )
                packed = encode_frame(image)
                expected = bytearray()
                for i in range(0, len(packed), 5):
                    mask = packed[i]
                    for color in packed[i + 1 : i + 5]:
                        bits = mask & 3
                        expected.append(
                            (
                                0x53
                                & (0x0F if bits == 2 else 0xF0 if bits == 1 else 0xFF)
                            )
                            | color
                            if bits != 3
                            else color
                        )
                        mask >>= 2
                self.assertEqual(
                    self.run_asm(body, data, count=len(expected)), expected
                )
                cx, cy = Screen().point(*Screen().project(3.5, frame["rank"] + 0.5))
                left, top = cx // 2 + frame["x_offset_pair"], cy + frame["y_offset"]
                clipped_body = body.replace(
                    "    call b3_piece",
                    f"""
    ld a, 1
    ld (b3_partial), a
    ld a, {left + 1}
    ld (b3_clip_left), a
    ld a, {left + frame["columns"] - 1}
    ld (b3_clip_right), a
    ld a, {top + 1}
    ld (b3_clip_top), a
    ld a, {top + frame["height"] - 1}
    ld (b3_clip_bottom), a
    call b3_piece""",
                )
                clipped = bytes(
                    value
                    if 0 < col < frame["columns"] - 1 and 0 < row < frame["height"] - 1
                    else 0x53
                    for col in range(frame["columns"])
                    for row, value in enumerate(
                        expected[col * frame["height"] : (col + 1) * frame["height"]]
                    )
                )
                self.assertEqual(
                    self.run_asm(clipped_body, data, count=len(clipped)), clipped
                )
                band_row = frame["height"] // 2 + 1
                band_body = clipped_body.replace(
                    f"ld a, {top + 1}\n    ld (b3_clip_top)",
                    f"ld a, {top + band_row}\n    ld (b3_clip_top)",
                ).replace(
                    f"ld a, {top + frame['height'] - 1}\n    ld (b3_clip_bottom)",
                    f"ld a, {top + band_row + 1}\n    ld (b3_clip_bottom)",
                )
                band = bytes(
                    value if row == band_row else 0x53
                    for col in range(frame["columns"])
                    for row, value in enumerate(
                        clipped[col * frame["height"] : (col + 1) * frame["height"]]
                    )
                )
                self.assertEqual(self.run_asm(band_body, data, count=len(band)), band)

    def scene_resources(self, scene, changes=None, style=0):
        """Use the real codec/coordinates with a constant, independently known crop."""
        chunks = []
        for square, char in sorted(scene.items() | (changes or {}).items()):
            if char == " ":
                continue
            frame = next(
                f
                for f in self.layout["frames"]
                if f["rank"] == square // 8
                and f["kind"] == char.upper()
                and f["white"] == char.isupper()
                and f["piece_set"] == PIECE_SETS[style // 2]
            )
            offset = self.layout["sections"]["frames"]["offset"] + frame["offset"]
            chunks.append(
                (offset, self.resources[offset : offset + frame["packed_bytes"]])
            )
        section = self.layout["sections"]["coordinates"]
        chunks.append(
            (
                section["offset"],
                self.resources[
                    section["offset"] : section["offset"] + section["bytes"]
                ],
            )
        )
        body = """
    ld a, 70
seed_background_page:
    DEFB 0xed,0x92,0x53
    ld hl, 0x6000
    ld de, 0x6001
    ld bc, 8191
    ld (hl), 0x53
    ldir
    inc a
    cp 74
    jr nz, seed_background_page
"""
        data = bytearray()
        for offset, chunk in chunks:
            while chunk:
                page, address = 70 + offset // 8192, offset % 8192
                size = min(len(chunk), 8192 - address)
                body += f"""
    DEFB 0xed,0x91,0x53,{page}
    ld hl, payload+{len(data)}
    ld de, {0x6000 + address}
    ld bc, {size}
    ldir
"""
                data.extend(chunk[:size])
                offset += size
                chunk = chunk[size:]
        body += """
    xor a
    call b3_entry
    ld a, 3
    ld (b3_initialized), a
"""
        for square, char in scene.items():
            body += f"    ld a, '{char}'\n    ld (B3_BOARD+{square}), a\n"
        return body, data

    def test_alternating_buffers_match_full_render_and_preserve_outside_rectangle(self):
        # Adjacent tall pieces overlap several squares and shared outline edges.
        scene = {r * 8 + 3: "K" if r & 1 else "q" for r in range(8)}
        scene.update({28: "N", 44: "r", 60: "Q"})
        body, data = self.scene_resources(scene)
        changes = (
            {27: 6, 19: 1, 35: 1},
            {28: 2, 27: 4, 36: 1},
            {35: 6, 27: 1, 43: 1},
            {28: 2, 27: 4, 36: 1},
            {0: 2, 63: 5},
            {7: 2, 56: 1},
            {},
            {7: 2, 56: 1},
        )
        for number, marks in enumerate(changes):
            body += f"""
    call save_old_back
    ld hl, B3_MARKS
    ld de, B3_MARKS+1
    ld bc, 63
    ld (hl), 0
    ldir
"""
            for square, mark in marks.items():
                body += f"    ld a, {mark}\n    ld (B3_MARKS+{square}), a\n"
            body += f"""
    ld a, 1
    ld (b3_dirty), a
    call render_frame
    ld a, (b3_partial)
    ld (0xf000+{number * 4}), a
    ld a, (b3_front)
    ld (0xf001+{number * 4}), a
    call compare_outside
    ld a, (test_failure)
    ld (0xf002+{number * 4}), a
    ld a, 140
    ld (b3_back), a
    xor a
    ld (b3_partial), a
    ld (b3_index), a
    ld a, 2
    ld (b3_phase), a
    call b3_background_start
    call finish_frame
    call compare_full
    ld a, (test_failure)
    ld (0xf003+{number * 4}), a
    xor a
    ld (b3_phase), a
"""
        body += """
    jp scene_done
render_frame:
    call finish_frame
    ld d, 0
    ld a, B3_COMMIT
    jp b3_entry
finish_frame:
    ld bc, 0
    ld a, B3_PRESENT
    call b3_entry
    cp 2
    jr nz, finish_frame
    ret
save_old_back:
    ld a, (b3_front)
    cp B3_BUFFER_A_PAGE
    ld a, B3_BUFFER_A_PAGE
    jr nz, old_back_selected
    ld a, B3_BUFFER_B_PAGE
old_back_selected:
    ld b, 10
save_old_page:
    push bc
    push af
    DEFB 0xed,0x92,0x50
    ld a, 130
    sub b
    DEFB 0xed,0x92,0x51
    ld hl, 0
    ld de, 0x2000
    ld bc, 8192
    ldir
    pop af
    pop bc
    inc a
    djnz save_old_page
    ret
compare_full:
    ld a, 140
    ld (reference_page), a
    xor a
    ld (outside_only), a
    jr compare_buffers
compare_outside:
    xor a
    ld (test_failure), a
    ld a, (b3_partial)
    or a
    ret z
    ld (outside_only), a
    ld a, 120
    ld (reference_page), a
compare_buffers:
    xor a
    ld (test_failure), a
    ld (page_index), a
    ld a, (b3_front)
    ld b, 10
compare_page:
    push bc
    push af
    DEFB 0xed,0x92,0x50
    ld a, (reference_page)
    DEFB 0xed,0x92,0x51
    inc a
    ld (reference_page), a
    ld hl, 0
    ld de, 0x2000
compare_pixel:
    ld a, (de)
    cp (hl)
    jr z, compare_pixel_done
    ld a, (outside_only)
    or a
    jr z, compare_failed
    ld a, (page_index)
    cp 8
    jr nc, compare_failed
    rrca
    rrca
    rrca
    add a, h
    ld c, a
    ld a, (b3_clip_left)
    cp c
    jr z, compare_check_right
    jr nc, compare_failed
compare_check_right:
    ld a, (b3_clip_right)
    cp c
    jr c, compare_failed
    jr z, compare_failed
    ld a, (b3_clip_top)
    cp l
    jr z, compare_check_bottom
    jr nc, compare_failed
compare_check_bottom:
    ld a, (b3_clip_bottom)
    cp l
    jr c, compare_failed
    jr nz, compare_pixel_done
compare_failed:
    ld a, 1
    ld (test_failure), a
compare_pixel_done:
    inc hl
    inc de
    bit 5, h
    jr z, compare_pixel
    ld hl, page_index
    inc (hl)
    pop af
    pop bc
    inc a
    djnz compare_page
    ret
reference_page: DEFB 0
page_index: DEFB 0
outside_only: DEFB 0
test_failure: DEFB 0
scene_done:
"""
        actual = self.run_asm(body, data, count=len(changes) * 4, cycles=200000000)
        self.assertEqual(actual[0::4], bytes((0, 0, 1, 0, 1, 1, 1, 0)))
        self.assertEqual(actual[1::4], bytes((18, 82) * 4))
        self.assertEqual(
            actual[2::4], bytes(len(changes)), "writes escaped dirty rectangle"
        )
        self.assertEqual(
            actual[3::4], bytes(len(changes)), "partial image differs from full painter"
        )

    def test_piece_style_and_reset_force_full_and_commit_owns_saved_state(self):
        body = """
    xor a
    call b3_entry
    ld a, 3
    ld (b3_initialized), a
    ld hl, B3_BOARD
    ld de, b3_snapshots
    ld bc, 128
    ldir
    ld hl, B3_BOARD
    ld de, b3_snapshots+128
    ld bc, 128
    ldir
    ld a, 1
    ld (b3_valid), a
    ld (b3_valid+1), a
    xor a
    ld (b3_saved_style), a
    ld (b3_saved_style+1), a
    ld a, 2
    ld (B3_MARKS+27), a
    ld a, B3_PRESENT
    ld bc, 0
    call b3_entry
    ld a, (b3_partial)
    ld (0xf000), a
    ld a, (b3_snapshots+128+64+27)
    ld (0xf001), a
    ld a, 7
    ld (b3_phase), a
    ld a, B3_COMMIT
    ld d, 0
    call b3_entry
    ld a, (b3_snapshots+128+64+27)
    ld (0xf002), a
    ld a, B3_PRESENT
    ld bc, 0x0100
    call b3_entry
    ld a, (b3_partial)
    ld (0xf003), a
    ld a, (b3_index)
    ld (0xf004), a
    xor a
    call b3_entry
    ld a, (b3_valid)
    ld (0xf005), a
    ld a, (b3_valid+1)
    ld (0xf006), a
    ld a, (b3_initialized)
    ld (0xf007), a
    ld a, B3_PRESENT
    ld bc, 0
    call b3_entry
    ld a, (b3_partial)
    ld (0xf008), a
    ld a, (b3_index)
    ld (0xf009), a
"""
        for flags in ("0x0100", "0x0200", "0x0400"):
            with self.subTest(flags=flags):
                self.assertEqual(
                    self.run_asm(body.replace("0x0100", flags), count=10),
                    bytes((1, 0, 2, 0, 8, 0, 0, 3, 0, 8)),
                )

    def test_worst_native_call_stays_within_uart_service_budget(self):
        kinds, vectors = [], []
        geometry = Screen()
        for frame in self.layout["frames"]:
            offset = self.layout["sections"]["frames"]["offset"] + frame["offset"]
            page, address = 70 + offset // 8192, offset % 8192
            data = self.resources[offset : offset + frame["packed_bytes"]]
            square = frame["rank"] * 8 + 3
            char = frame["kind"] if frame["white"] else frame["kind"].lower()
            cx, cy = geometry.point(*geometry.project(3.5, frame["rank"] + 0.5))
            left, top = cx // 2 + frame["x_offset_pair"], cy + frame["y_offset"]
            for partial, cut_top, cut_bottom in (
                (0, 0, 0),
                (1, 0, 0),
                (1, 0, 1),
                (1, 1, 0),
                (1, 1, 1),
                (1, frame["height"] // 2, frame["height"] // 2 - 1),
            ):
                body = f"""
    DEFB 0xed,0x91,0x53,{page}
    ld hl, payload
    ld de, {0x6000 + address}
    ld bc, {len(data)}
    ldir
    ld a, 18
    ld (b3_back), a
    ld a, {2 * PIECE_SETS.index(frame["piece_set"])}
    ld (b3_style), a
    ld a, 4
    ld (b3_phase), a
    ld a, {square}
    ld (b3_index), a
    ld a, '{char}'
    ld (B3_SNAPSHOT+{square}), a
    ld a, {partial}
    ld (b3_partial), a
    ld a, {left}
    ld (b3_clip_left), a
    ld a, {left + frame["columns"]}
    ld (b3_clip_right), a
    ld a, {top + cut_top}
    ld (b3_clip_top), a
    ld a, {top + frame["height"] - cut_bottom}
    ld (b3_clip_bottom), a
timed:
    ld a, B3_PRESENT
    call b3_entry
timed_done:
"""
                kinds.append("piece_clipped" if partial else "piece_full")
                vectors.append((body, data))
        for square in range(64):
            body = f"""
    ld a, 18
    ld (b3_back), a
    ld a, {square}
    ld (b3_index), a
    ld a, 7
    ld (B3_SNAPSHOT+64+{square}), a
    ld a, 1
    ld (b3_partial), a
    ld a, 32
    ld (b3_clip_left), a
    ld a, 176
    ld (b3_clip_right), a
    ld a, 64
    ld (b3_clip_top), a
    ld a, 208
    ld (b3_clip_bottom), a
timed:
    ld a, 3
    ld (b3_phase), a
    ld a, B3_PRESENT
    call b3_entry
timed_done:
"""
            kinds.append("marks")
            vectors.append((body,))
        results = self.native_cycles(vectors)
        maxima = {}
        for kind, (cycles, symbols) in zip(kinds, results):
            maxima[kind] = max(maxima.get(kind, 0), cycles)
        print(
            "\nNext 3D worst native call T:",
            maxima,
            "kernel bytes:",
            symbols["b3_end"] - 0x4000,
        )
        self.assertLessEqual(
            max(maxima.values()), 145600, "UART service gap exceeds 5.2 ms at 28 MHz"
        )

    def test_other_native_phases_stay_within_uart_service_budget(self):
        timings = {}
        cases = {
            "begin_all_marks": """
    xor a
    call b3_entry
    ld a, 3
    ld (b3_initialized), a
    ld hl, B3_BOARD
    ld de, b3_snapshots+128
    ld bc, 64
    ldir
    ld a, 1
    ld (b3_valid+1), a
    xor a
    ld (b3_saved_style+1), a
    ld hl, B3_MARKS
    ld de, B3_MARKS+1
    ld bc, 63
    ld (hl), 7
    ldir
    ld bc, 0
""",
            "clear": """
    ld a, 18
    ld (b3_back), a
    ld a, 1
    ld (b3_phase), a
""",
            "clear_last": """
    ld a, 18
    ld (b3_back), a
    ld a, 23
    ld (b3_index), a
    ld a, 1
    ld (b3_phase), a
""",
            "background_rectangle": """
    ld a, 18
    ld (b3_back), a
    ld a, 2
    ld (b3_phase), a
    ld a, 1
    ld (b3_partial), a
    ld a, 175
    ld (b3_index), a
    ld a, 176
    ld (b3_clip_right), a
    ld a, 64
    ld (b3_clip_top), a
    ld a, 208
    ld (b3_clip_bottom), a
""",
            "hints": """
    ld hl, B3_SNAPSHOT+64
    ld de, B3_SNAPSHOT+65
    ld bc, 63
    ld (hl), 1
    ldir
    ld a, 18
    ld (b3_back), a
    ld a, 1
    ld (b3_partial), a
    ld a, 32
    ld (b3_clip_left), a
    ld a, 176
    ld (b3_clip_right), a
    ld a, 64
    ld (b3_clip_top), a
    ld a, 208
    ld (b3_clip_bottom), a
    ld a, 6
    ld (b3_phase), a
""",
            "commit": """
    ld a, 18
    ld (b3_back), a
    ld a, 7
    ld (b3_phase), a
    ld d, 0
""",
        }
        cases["begin_all_marks_and_four_pieces"] = (
            cases["begin_all_marks"]
            + """
    ld a, 'K'
    ld (B3_BOARD+0), a
    ld (B3_BOARD+27), a
    ld a, 'q'
    ld (B3_BOARD+36), a
    ld (B3_BOARD+63), a
"""
        )
        for column in range(0, 144, 8):
            offset = column * 144
            cases[f"background_{column}"] = f"""
    ld a, 18
    ld (b3_back), a
    ld a, 2
    ld (b3_phase), a
    ld a, {column}
    ld (b3_index), a
    ld a, {70 + offset // 8192}
    ld (b3_source_page), a
    ld hl, {offset % 8192}
    ld (b3_pointer), hl
"""
        coordinate_setup, data = self.scene_resources({})
        cases["coordinates"] = (
            coordinate_setup
            + """
    ld a, 18
    ld (b3_back), a
    ld a, 5
    ld (b3_phase), a
"""
        )
        cases["coordinates_filtered"] = (
            coordinate_setup
            + """
    ld a, 18
    ld (b3_back), a
    ld a, 1
    ld (b3_partial), a
    ld (b3_coord_filter), a
    ld a, 4
    ld (b3_coord_file), a
    ld a, 12
    ld (b3_coord_rank), a
    ld a, 3
    ld (b3_old_file), a
    ld a, 11
    ld (b3_old_rank), a
    ld a, 5
    ld (b3_phase), a
"""
        )
        for name, setup in cases.items():
            command = "B3_COMMIT" if name == "commit" else "B3_PRESENT"
            self.run_asm(
                setup
                + f"""
timed:
    ld a, {command}
    call b3_entry
timed_done:
""",
                data if name.startswith("coordinates") else b"",
                count=0,
                timed=("timed", "timed_done"),
            )
            timings[name] = self.last_cycles
        self.assertLessEqual(max(timings.values()), 145600)
        print(
            "\nNext 3D other native calls T:",
            {
                name: value
                for name, value in timings.items()
                if not name.startswith("background_")
            },
            "background max:",
            max(v for k, v in timings.items() if k.startswith("background_")),
        )

    def test_recommit_restores_front_without_rebuild_and_reports_unbuilt(self):
        unbuilt = self.run_asm(
            """
    xor a
    call b3_entry
    xor a
    ld (b3_dirty), a
    ld d, 3
    ld a, B3_RECOMMIT
    call b3_entry
    ld (0xf000), a
    ld a, (b3_dirty)
    ld (0xf001), a
""",
            count=2,
        )
        self.assertEqual(unbuilt, bytes((1, 1)))

        body, data = self.scene_resources({59: "Q", 60: "K", 4: "k", 3: "q"})
        body += """
finish_initial:
    ld bc, 0
    ld a, B3_PRESENT
    call b3_entry
    cp 2
    jr nz, finish_initial
    ld d, 0
    ld a, B3_COMMIT
    call b3_entry
    ld a, (b3_front)
    DEFB 0xed, 0x92, 0x50
    ld a, (0x0050)
    ld (0xf000), a
    ld bc, 0x123b
    xor a
    out (c), a
    DEFB 0xed, 0x91, 0x6b, 0x00
timed:
    ld d, 3
    ld a, B3_RECOMMIT
    call b3_entry
timed_done:
    ld (0xf001), a
    ld a, (b3_dirty)
    ld (0xf002), a
    ld a, (b3_front)
    ld (0xf003), a
    DEFB 0xed, 0x92, 0x50
    ld a, (0x0050)
    ld (0xf004), a
"""
        self.run_asm(
            body, data, count=0, cycles=200000000, timed=("timed", "timed_done")
        )
        self.assertLess(self.last_cycles, 5000)
        actual = self.run_asm(body, data, count=5, cycles=200000000)
        self.assertEqual(actual[1:4], bytes((0, 0, 18)))
        self.assertEqual(actual[4], actual[0])

    def test_queen_selection_and_cursor_moves_match_full_render_within_fluid_budget(self):
        scene = {r: "p" for r in range(8, 16)}
        scene.update({r: "P" for r in range(48, 56)})
        scene.update({3: "q", 4: "k", 59: "Q", 60: "K"})
        queen_hints = (51, 43, 35, 27, 19, 11, 58, 57, 56, 60, 50, 41, 32, 52, 45, 38)
        a5_hints = (
            0, 8, 16, 32, 40, 48, 56, 25, 26, 27, 28, 29, 30, 31, 17, 10, 3, 33, 42, 51
        )
        frame = 560000  # kernel T-states in one 50 Hz frame at 28 MHz
        scenarios = (
            (
                "queen_select",
                scene,
                {59: 2},
                60,
                {59: 6, **{sq: 1 for sq in queen_hints}},
                60,
                frame,
            ),
            (
                "adjacent_cursor",
                scene,
                {52: 2},
                53,
                {44: 2},
                45,
                frame,
            ),
            (
                "wrap_cursor",
                scene,
                {24: 2},
                25,
                {31: 2},
                32,
                frame,
            ),
            (
                "queen_deselect",
                {24: "Q", 60: "K", 7: "k"},
                {24: 6, **{sq: 1 for sq in a5_hints}},
                25,
                {24: 2},
                25,
                2 * frame,
            ),
        )
        for label, position, marks0, coord0, marks1, coord1, max_total in scenarios:
            with self.subTest(scenario=label):
                self.assert_repaint_matches_full(
                    position, marks0, coord0, marks1, coord1, max_total
                )

    def test_board_moves_match_full_render(self):
        opening = dict(enumerate("rnbqkbnrpppppppp" + " " * 32 + "PPPPPPPPRNBQKBNR"))
        cases = (
            ("pawn", opening, {52: " ", 36: "P"}, 0, 1, 480000),
            (
                "two_plies_behind",
                opening,
                {1: " ", 16: "n", 62: " ", 47: "N"},
                0,
                1,
                2250000,
            ),
            (
                "promotion_capture",
                {7: "k", 9: "P", 0: "r", 60: "K"},
                {9: " ", 0: "Q"},
                3,
                1,
                650000,
            ),
            (
                "castle",
                {4: "k", 60: "K", 63: "R", 53: "P", 54: "P"},
                {60: " ", 63: " ", 62: "K", 61: "R"},
                4,
                1,
                750000,
            ),
            (
                "en_passant_undo",
                {26: "P", 3: "k", 60: "K"},
                {26: " ", 34: "P", 35: "p"},
                1,
                1,
                650000,
            ),
            ("replace_position", opening, {sq: " " for sq in range(8)}, 0, 0, 2200000),
        )
        for label, position, changes, style, partial, budget in cases:
            with self.subTest(scenario=label):
                self.assert_repaint_matches_full(
                    position,
                    {52: 2, 44: 1},
                    53,
                    {36: 2},
                    37,
                    budget,
                    changes=changes,
                    style=style,
                    partial=partial,
                )

    def assert_repaint_matches_full(
        self,
        position,
        marks0,
        coord0,
        marks1,
        coord1,
        max_total,
        *,
        changes=None,
        style=0,
        partial=1,
    ):
        body, data = self.scene_resources(position, changes, style)
        for sq, mark in marks0.items():
            body += f"    ld a, {mark}\n    ld (B3_MARKS+{sq}), a\n"
        body += f"""
build_buf_b:
    ld bc, {style * 256 + coord0}
    ld a, B3_PRESENT
    call b3_entry
    cp 2
    jr nz, build_buf_b
    ld d, 0
    ld a, B3_COMMIT
    call b3_entry
    ld a, 1
    ld (b3_dirty), a
build_buf_a:
    ld bc, {style * 256 + coord0}
    ld a, B3_PRESENT
    call b3_entry
    cp 2
    jr nz, build_buf_a
    ld d, 0
    ld a, B3_COMMIT
    call b3_entry
    ld hl, B3_MARKS
    ld de, B3_MARKS+1
    ld bc, 63
    ld (hl), 0
    ldir
"""
        for sq, mark in marks1.items():
            body += f"    ld a, {mark}\n    ld (B3_MARKS+{sq}), a\n"
        for sq, piece in (changes or {}).items():
            body += f"    ld a, '{piece}'\n    ld (B3_BOARD+{sq}), a\n"
        body += f"""
; ticks restarts its count at every pass through -start: keep it off the loop.
timed:
    ld a, 1
    ld (b3_dirty), a
step_loop:
    ld bc, {style * 256 + coord1}
    ld a, B3_PRESENT
    call b3_entry
    cp 2
    jr nz, step_loop
timed_done:
    ld a, (b3_partial)
    ld (0xf001), a
    ld d, 0
    ld a, B3_COMMIT
    call b3_entry
    ld a, 140
    ld (b3_back), a
    xor a
    ld (b3_partial), a
    ld (b3_index), a
    ld (b3_coord_filter), a
    ld a, 2
    ld (b3_phase), a
    call b3_background_start
ref_loop:
    ld bc, {style * 256 + coord1}
    ld a, B3_PRESENT
    call b3_entry
    cp 2
    jr nz, ref_loop
    xor a
    ld (test_failure), a
    ld hl, 140
    ld a, l
    ld (reference_page), a
    ld a, (b3_front)
    ld b, 10
cmp_page:
    push bc
    push af
    DEFB 0xed, 0x92, 0x50
    ld a, (reference_page)
    DEFB 0xed, 0x92, 0x51
    inc a
    ld (reference_page), a
    ld hl, 0
    ld de, 0x2000
cmp_byte:
    ld a, (de)
    cp (hl)
    jr z, cmp_ok
    ld a, 1
    ld (test_failure), a
cmp_ok:
    inc hl
    inc de
    bit 5, h
    jr z, cmp_byte
    pop af
    pop bc
    inc a
    djnz cmp_page
    ld a, (test_failure)
    ld (0xf000), a
    jr scene_end
reference_page: DEFB 0
test_failure: DEFB 0
scene_end:
"""
        self.run_asm(
            body, data, count=0, cycles=200000000, timed=("timed", "timed_done")
        )
        self.assertLessEqual(self.last_cycles, max_total)
        actual = self.run_asm(body, data, count=2, cycles=200000000)
        self.assertEqual(actual, bytes((0, partial)), "frame or repaint path differed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--assets", type=Path, default=ASSETS)
    options, remaining = parser.parse_known_args()
    ASSETS = options.assets.resolve()
    unittest.main(argv=[sys.argv[0], *remaining])
