#!/usr/bin/env python3
"""tools/ula_3d_sheet.py: an unedited sheet imports to the same art, an edited
zone becomes exactly the painted design while the others stay, and the ring
the kernel data adds keeps every sprite within 16 px."""

from pathlib import Path
import hashlib
import shutil
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ula_3d_assets as U  # noqa: E402
import ula_3d_sheet as S  # noqa: E402


def same_files(test, a: Path, b: Path):
    for name in ("pieces.png", "board3d.json"):
        test.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)


class SheetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "board3d"
        shutil.copytree(U.SOURCE, self.src)
        self.art = U.Art(self.src)
        self.dark = S.draw(self.art.cores)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def save_scr(self, dark, name="s.scr"):
        path = self.tmp / name
        path.write_bytes(S.to_scr(dark))
        return path

    def test_scr_round_trip(self):
        path = self.save_scr(self.dark)
        self.assertEqual(len(path.read_bytes()), 6912)
        self.assertEqual(S.import_sheet(path, self.src), [])
        same_files(self, self.src, U.SOURCE)

    def test_image_round_trip_and_guide(self):
        img = Image.new("RGB", (256, 192), (255, 255, 255))
        for y in range(192):
            for x in range(256):
                if self.dark[y][x]:
                    img.putpixel((x, y), (0, 0, 0))
        img.save(self.tmp / "s.png")
        self.assertEqual(S.import_sheet(self.tmp / "s.png", self.src), [])
        S.guide(self.dark, self.art.cores).save(self.tmp / "g.png")
        notes = S.import_sheet(self.tmp / "g.png", self.src)
        self.assertTrue(all(n.startswith("read at x8") for n in notes), notes)
        same_files(self, self.src, U.SOURCE)

    def test_swapped_ink_paper_reads_the_colour_shown(self):
        scr = bytearray(S.to_scr(self.dark))
        zx, zy = S.zone_origin("R")
        cell = 6144 + (zy // 8 + 5) * 32 + zx // 8 + 4         # a cell over the rook
        x0, y0 = (zx // 8 + 4) * 8, (zy // 8 + 5) * 8
        for y in range(y0, y0 + 8):
            scr[S.scr_addr(x0, y)] ^= 0xFF
        scr[cell] = 0x47                                        # white ink on black paper
        (self.tmp / "s.scr").write_bytes(bytes(scr))
        self.assertEqual(S.import_sheet(self.tmp / "s.scr", self.src),
                         ["1 cells with another attribute read by the colour they show"])
        same_files(self, self.src, U.SOURCE)

    def test_edited_zone(self):
        # One contrast pixel more on top of the bishop: one row taller, the
        # rest of its design and the other pieces unchanged.
        b = self.art.cores["B"]
        zx, zy = S.zone_origin("B")
        top = zy + S.ANCHOR_Y + b["dy"]
        col = next(x for x, v in enumerate(b["rows"][0]) if v is False)
        dark = [row[:] for row in self.dark]
        dark[top - 1][zx + S.ANCHOR_X + b["dx"] + col] = True
        notes = S.import_sheet(self.save_scr(dark), self.src)
        width, height = b["w"], b["h"]
        body = sum(v is True for row in b["rows"] for v in row)
        self.assertEqual(notes, [
            f"B: changed, {width}x{height} -> {width}x{height + 1}, "
            f"body {body} -> {body} px, data +12 B"
        ])
        art = U.Art(self.src)
        t = art.cores["B"]
        self.assertEqual((t["dy"], t["h"]), (b["dy"] - 1, b["h"] + 1))
        self.assertEqual(t["rows"][1:], b["rows"])
        self.assertEqual([i for i, v in enumerate(t["rows"][0]) if v is not None], [col])
        for kind in U.KINDS:
            if kind != "B":
                self.assertEqual(art.cores[kind], self.art.cores[kind], kind)

    def test_open_contour_and_too_wide(self):
        dark = [row[:] for row in self.dark]
        zx, zy = S.zone_origin("P")
        for x in range(zx + 1, zx + S.ZONE_W - 1):
            dark[zy + 20][x] = True                              # 62 px wide
        with self.assertRaises(SystemExit):
            S.import_sheet(self.save_scr(dark), self.src)
        same_files(self, self.src, U.SOURCE)

    def test_ring_and_inversion(self):
        # The sprites are the design with a 1-px ring of body colour; the black
        # piece inverts it; on a square of the other colour it stands 1 px higher.
        core = self.art.cores["K"]
        k = self.art.designs["K"]
        self.assertEqual((k["w"], k["h"]), (core["w"] + 2, core["h"] + 2))
        n = self.art.designs["N"]
        self.assertEqual((n["w"], n["dx"]), (16, self.art.cores["N"]["dx"]))   # ring column cut
        for kind in U.KINDS:
            light_w = self.art.by_key[("clara", kind)]
            dark_w = self.art.by_key[("oscura", kind)]
            dark_b = self.art.by_key[("oscura", kind.lower())]
            self.assertEqual(light_w["rows"], dark_w["rows"])
            self.assertEqual(dark_w["dy"], light_w["dy"] - 1)
            self.assertEqual(dark_b["dy"], light_w["dy"])
            for rw, rb in zip(light_w["rows"], dark_b["rows"]):
                self.assertEqual([None if v is None else 255 - v for v in rw], rb)

    def test_penultimate_row_joins_both_ends_of_the_centred_foot(self):
        for name, art in (("TRAD", self.art), ("ISOM", S.isometric_art()),
                          ("FORM", S.escultura_art())):
            for kind, core in art.cores.items():
                for group, piece, paper in (
                    ("oscura", kind, 0),
                    ("clara", kind.lower(), 255),
                ):
                    with self.subTest(piece=piece, group=group, piece_set=name):
                        sprite = art.by_key[group, piece]
                        # Express the painted foot in sprite coordinates, including the ring crop.
                        offset = core["dx"] - art.designs[kind]["dx"]
                        support = [
                            x + offset
                            for x, pixel in enumerate(core["rows"][-1])
                            if pixel is not None
                        ]
                        sides, bottom = [
                            [x for x, tone in enumerate(row) if tone not in (None, paper)]
                            for row in sprite["rows"][-2:]
                        ]
                        self.assertEqual(bottom, support)
                        self.assertEqual(sides, [support[0] - 1, support[-1] + 1])
                        # Odd-width feet centre within half a pixel on integer anchors.
                        self.assertIn(2 * sprite["dx"] + bottom[0] + bottom[-1] + 1, (0, 1))
                        self.assertEqual(sprite["dy"] + sprite["h"], U.PIECE_BASE)

    def test_escultura_uses_the_exact_approved_sheet(self):
        source = U.SOURCE / "escultura-v2.scr"
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),
                         "eeae1945baa2192cfd2d0ec22ab67afe86b32050afe44f2e3bafbdb83e17888c")
        dark, _ = S.read_sheet(source)
        art = S.escultura_art()
        for kind in U.KINDS:
            self.assertEqual(art.cores[kind], S.core_from_zone(kind, dark))
        self.assertNotEqual(art.piece_source(), self.art.piece_source())
        self.assertNotEqual(art.piece_source(), S.isometric_art().piece_source())

    def test_packed_floor_preserves_every_line(self):
        packed, offsets = self.art.packed_floor()
        self.assertLess(len(packed), len(set(self.art.floor_bitmaps)) * U.VIEW_COLS)
        for row in self.art.floor_bitmaps:
            start = offsets[row]
            self.assertEqual(packed[start:start + U.VIEW_COLS], row)


if __name__ == "__main__":
    unittest.main()
