#!/usr/bin/env python3
"""Offline asset contract: no compiler, emulator, font or design workspace."""

import argparse
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import make_next_3d_assets as assets
import gen_next_3d_runtime as runtime
from next_bundle_codec import decompress_classic_zx0

TRAMAZX = str(ROOT / "build/nex/board3d/tramazx.exe")


class Next3DAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.output = Path(cls.temp.name) / "first"
        cls.budget_error = None
        try:
            assets.generate(cls.output, TRAMAZX)
        except ValueError as error:
            if "artwork preserved" not in str(error):
                raise
            cls.budget_error = str(error)
        cls.layout = json.loads((cls.output / "next_3d_layout.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_deterministic_generation(self):
        second = Path(self.temp.name) / "second"
        try:
            assets.generate(second, TRAMAZX)
        except ValueError as error:
            self.assertEqual(str(error), self.budget_error)
        self.assertEqual(
            sorted(p.name for p in self.output.iterdir()),
            sorted(p.name for p in second.iterdir()),
        )
        for path in self.output.iterdir():
            self.assertEqual(
                path.read_bytes(), (second / path.name).read_bytes(), path.name
            )

    def test_palette_and_native_preview(self):
        palette = (self.output / "next_3d_palette.bin").read_bytes()
        self.assertEqual(len(palette), 32)
        self.assertEqual(len(set(assets.PALETTE16)), 16)
        for i, rgb in enumerate(assets.PALETTE16):
            first, second = palette[i * 2 : i * 2 + 2]
            decoded = (
                assets.LEVELS[first >> 5],
                assets.LEVELS[(first >> 2) & 7],
                assets.LEVELS[((first & 3) << 1) | second],
            )
            self.assertEqual(decoded, rgb)
            self.assertIn(second, (0, 1))
        with Image.open(self.output / "next_3d_preview.png") as preview:
            self.assertEqual(preview.size, (640, 256))
            self.assertEqual(preview.mode, "P")
            self.assertLessEqual(len(set(preview.getdata())), 16)

    def test_background_only_board_rim_and_column_major(self):
        data = (self.output / "next_3d_background.bin").read_bytes()
        self.assertEqual(len(data), 144 * 144)
        board = assets.board_image()
        self.assertEqual(set(board.getdata()), {0, 7, 8, 10, 12})
        self.assertIn(12, set(board.getdata()))
        restored = Image.new("P", (288, 144))
        for column in range(144):
            for row in range(144):
                packed = data[column * 144 + row]
                restored.putpixel((column * 2, row), packed >> 4)
                restored.putpixel((column * 2 + 1, row), packed & 15)
        self.assertEqual(restored.tobytes(), board.crop((64, 64, 352, 208)).tobytes())
        self.assertIsNone(board.crop((352, 0, 640, 256)).getbbox())
        self.assertIsNone(board.crop((0, 0, 640, 64)).getbbox())
        self.assertIsNone(board.crop((0, 0, 64, 256)).getbbox())
        self.assertIsNone(board.crop((0, 208, 640, 256)).getbbox())
        first_file_label = min(y for _, y in assets.coordinate_pixels(False) if y >= 195)
        self.assertEqual(first_file_label - board.getbbox()[3], 2)

    def test_square_centres_use_the_flat_board_palette(self):
        board = assets.board_image()
        geometry = assets.Screen()
        for row in range(8):
            for col in range(8):
                x, y = geometry.point(*geometry.project(col + 0.5, row + 0.5))
                self.assertEqual(
                    board.getpixel((x, y)), 10 if (row + col) % 2 == 0 else 8
                )
        self.assertEqual(self.layout["coordinate_color"], 14)

    def test_rejects_corrupt_dictionary_before_compressing(self):
        folder = Path(self.temp.name)
        (folder / "max1632.dict").write_bytes(bytes(assets.DICT_BYTES))
        with patch.object(assets, "SOURCE", folder):
            with self.assertRaisesRegex(assets.CodecError, "invalid TramaZX Max dictionary"):
                assets.generate(folder / "bad", TRAMAZX)

    def test_all_frames_roundtrip_and_table(self):
        frames = self.layout["frames"]
        self.assertEqual(len(frames), 3 * 96)
        streams = {frame["offset"]: frame["packed_bytes"] for frame in frames}
        self.assertEqual(len(streams), 240)
        self.assertEqual(sum(streams.values()), 38167)
        self.assertEqual(self.layout["total_bytes"], 61804)
        end = 0
        for offset, size in sorted(streams.items()):
            self.assertGreaterEqual(offset, end)
            end = offset + size
        self.assertEqual(tuple(self.layout["piece_sets"]), assets.PIECE_SETS)
        table = (self.output / "next_3d_table.bin").read_bytes()
        atlas = (self.output / "next_3d_frames.bin").read_bytes()
        dictionary = (self.output / "next_3d_dictionary.bin").read_bytes()
        self.assertEqual(len(dictionary), assets.DICT_BYTES)
        self.assertEqual(self.layout["frame_end"], assets.FRAME_END)
        self.assertEqual(len(table), len(frames) * 7)
        opaque_black = False
        for i, frame in enumerate(frames):
            piece_set = assets.PIECE_SETS[i // 96]
            rank, white, kind = assets.FRAME_KEYS[i % 96]
            self.assertEqual(
                (frame["piece_set"], frame["rank"], frame["white"], frame["kind"]),
                (piece_set, rank, white, kind),
            )
            aliases = {} if piece_set == "cali" else assets.SHARED_RANKS
            self.assertEqual(frame["source_rank"], aliases.get(rank, rank))
            entry = table[i * 7 : (i + 1) * 7]
            offset = int.from_bytes(entry[:3], "little")
            columns, height, dx, dy = struct.unpack("<BBbb", entry[3:])
            self.assertEqual(
                (offset, columns, height, dx, dy),
                (
                    frame["offset"],
                    frame["columns"],
                    frame["height"],
                    frame["x_offset_pair"],
                    frame["y_offset"],
                ),
            )
            self.assertEqual(height % 4, 0)
            size = columns * height // 4 * 5
            self.assertEqual(size, frame["raw_bytes"])
            self.assertLessEqual(size, 1024)
            packed_size = frame["packed_bytes"]
            frames_offset = self.layout["sections"]["frames"]["offset"]
            self.assertLessEqual((frames_offset + offset) % 8192 + packed_size, 8192)
            data, end = decompress_classic_zx0(
                atlas, offset, offset + packed_size, max_output=size,
                prefix=dictionary, short_end=assets.FRAME_END,
            )
            self.assertEqual(end, offset + packed_size)
            self.assertEqual(len(data), size)
            restored = assets.decode_frame(data, columns, height)
            original, _, _ = assets.frame_image(
                frame["source_rank"], frame["kind"], frame["white"], frame["piece_set"]
            )
            self.assertEqual(restored.tobytes(), original.tobytes(), i)
            opaque_black |= (0, 0, 0, 255) in set(restored.getdata())
            for block in range(0, size, 5):
                mask = data[block]
                for row, color in enumerate(data[block + 1 : block + 5]):
                    if not mask & (2 << (row * 2)):
                        self.assertEqual(color >> 4, 0)
                    if not mask & (1 << (row * 2)):
                        self.assertEqual(color & 15, 0)
        self.assertTrue(opaque_black)

    def test_pair_aligned_runtime_translation_stays_in_crop(self):
        labels = set(assets.coordinate_pixels(False)) | set(
            assets.coordinate_pixels(True)
        )
        for frame in self.layout["frames"]:
            screen = assets.Screen()
            image, _, _ = assets.frame_image(
                frame["source_rank"], frame["kind"], frame["white"], frame["piece_set"]
            )
            opaque = [
                (x, y)
                for y in range(image.height)
                for x in range(image.width)
                if image.getpixel((x, y))[3]
            ]
            for col in range(8):
                x, y = screen.point(*screen.project(col + 0.5, frame["rank"] + 0.5))
                left = (x // 2 + frame["x_offset_pair"]) * 2
                top = y + frame["y_offset"]
                self.assertEqual(left % 2, 0)
                self.assertGreaterEqual(left, 64)
                self.assertLessEqual(left + frame["columns"] * 2, 352)
                self.assertGreaterEqual(top, 64)
                self.assertLessEqual(top + frame["height"], 208)
                self.assertFalse(
                    labels.intersection((left + x, top + y) for x, y in opaque)
                )

    def test_both_frozen_coordinate_orientations(self):
        data = (self.output / "next_3d_coordinates.bin").read_bytes()
        offset, orientations = 0, []
        for flipped in (False, True):
            count = int.from_bytes(data[offset : offset + 2], "little")
            offset += 2
            encoded = [
                struct.unpack_from("<HB", data, offset + i * 3) for i in range(count)
            ]
            pixels = [(x & 1023, y) for x, y in encoded]
            glyphs = [x >> 10 for x, y in encoded]
            offset += count * 3
            self.assertEqual(pixels, assets.coordinate_pixels(flipped))
            self.assertEqual(len(pixels), len(set(pixels)))
            self.assertTrue(all(64 <= x < 352 and 64 <= y < 208 for x, y in pixels))
            self.assertGreater(count, 400)
            self.assertEqual(set(glyphs), set(range(16)))
            geometry = assets.Screen()
            for (x, y), glyph in zip(pixels, glyphs):
                self.assertEqual(glyph, assets.coordinate_glyph(x, y, geometry))
                self.assertEqual(glyph < 8, y >= 195)
            self.assertEqual(
                min(y for (_, y), glyph in zip(pixels, glyphs) if glyph < 8), 195
            )
            orientations.append(pixels)
        self.assertNotEqual(*orientations)
        self.assertEqual(offset, len(data))
        self.assertEqual(
            [len(p) for p in orientations], self.layout["coordinate_counts"]
        )

    def test_combined_resource_sections_and_budget_guard(self):
        combined = (self.output / "next_3d.bin").read_bytes()
        self.assertEqual(len(combined), self.layout["total_bytes"])
        self.assertEqual(
            list(self.layout["sections"]), ["background", "coordinates", "frames"]
        )
        offset = 0
        for name, section in self.layout["sections"].items():
            self.assertEqual(section["offset"], offset)
            data = (self.output / f"next_3d_{name}.bin").read_bytes()
            self.assertEqual(combined[offset : offset + section["bytes"]], data)
            offset += section["bytes"]
        self.assertEqual(offset, len(combined))
        self.assertLessEqual(len(combined), assets.BUDGET_BYTES)
        self.assertIsNone(self.budget_error)
        with patch.object(assets, "BUDGET_BYTES", len(combined) - 1):
            with self.assertRaisesRegex(ValueError, "artwork preserved"):
                assets.generate(Path(self.temp.name) / "over-budget", TRAMAZX)

    def test_runtime_tables_and_no_banner(self):
        inputs = Path(self.temp.name) / "runtime-inputs"
        inputs.mkdir()
        for name in ("next_3d.bin", "next_3d_layout.json", "next_3d_dictionary.bin"):
            (inputs / name).write_bytes((self.output / name).read_bytes())
        output = Path(self.temp.name) / "runtime"
        runtime.generate(inputs, output)
        self.assertEqual(
            [p.name for p in output.iterdir()], ["next_3d_runtime_defs.inc"]
        )
        tables = (output / "next_3d_runtime_defs.inc").read_text()
        self.assertNotIn("banner", tables)
        for name in (
            "b3_frames:",
            "b3_geometry:",
            "b3_dictionary:",
            "b3_centers:",
            "b3_grid_x:",
            "b3_grid_y:",
            "b3_quad_boxes:",
            "b3_palettes:",
        ):
            self.assertIn(name, tables)
        for name in assets.PIECE_SETS:
            self.assertIn(f"b3_frames_{name}:", tables)
        offset = self.layout["sections"]["coordinates"]["offset"]
        self.assertIn(f"b3_coordinates_normal_page EQU {70 + offset // 8192}", tables)
        self.assertIn(f"b3_coordinates_normal_address EQU {offset % 8192}", tables)

    def test_independent_rim_and_highlight_palettes(self):
        base = (self.output / "next_3d_palette.bin").read_bytes()
        palettes = runtime.theme_palettes(base)
        self.assertEqual(len(palettes), 5)
        self.assertEqual(palettes[0][24:26], b"\xff\x01")
        self.assertEqual(palettes[0][20:22], b"\xff\x01")
        for palette in palettes:
            self.assertNotEqual(palette[24:26], palette[14:16])
            light = palette[20:22]
            highlight = palette[28:30]

            def channels(pair):
                return pair[0] >> 5, (pair[0] >> 2) & 7, ((pair[0] & 3) << 1) | pair[1]

            self.assertGreater(sum(channels(light)), sum(channels(highlight)))
            self.assertGreater(sum(channels(highlight)), 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--tramazx", default=TRAMAZX)
    args, unittest_args = parser.parse_known_args()
    TRAMAZX = args.tramazx
    unittest.main(argv=[sys.argv[0], *unittest_args])
