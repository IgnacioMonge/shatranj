#!/usr/bin/env python3
"""The ULA 3D floor, anchors and labels in board3d.json follow the camera of
tools/gen_ula_3d_floor.py (idea A of the 21-nov mockups), and the kernel's
floor records paint exactly that floor.
"""

from pathlib import Path
import hashlib
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import gen_ula_3d_floor as G  # noqa: E402
import ula_3d_assets as U  # noqa: E402

# Original playing surface up to and including the near edge of the slab,
# before the 29-nov shift of SHIFT_X pixels.
PLAYING_SURFACE_SHA1 = "ecc9fb228163f6a2caf107460e3a1c9da2268843"


def floor_from_records(art):
    px = [[0] * U.VIEW_W for _ in range(U.VIEW_H)]
    for y in range(U.VIEW_Y0, U.VIEW_Y0 + U.VIEW_H):
        for x0, x1, p in art.floor_spans(y):
            pat = art.floor_patterns[p][y % 4]
            for x in range(x0, x1):
                px[y - U.VIEW_Y0][x] = (pat >> (7 - x % 8)) & 1
    return px


def digest(px):
    return hashlib.sha1(bytes(v for row in px for v in row)).hexdigest()


class FloorLayoutTests(unittest.TestCase):
    def test_committed_layout_matches_camera(self):
        meta = json.loads((U.SOURCE / "board3d.json").read_text())
        want = G.layout(G.Camera())
        for key in ("view", "floor", "anchors", "labels"):
            self.assertEqual(meta[key], want[key], key)

    def test_front_is_thinner_without_changing_the_playing_surface(self):
        board = G.Board(G.Camera(shift=0))
        edge = max(board.outer)
        self.assertEqual(
            digest(board.pixels()[: edge - U.VIEW_Y0 + 1]), PLAYING_SURFACE_SHA1
        )
        self.assertEqual(max(board.front) - edge, 2)

    def test_shift_translates_the_approved_board(self):
        # Floor, anchors and labels move SHIFT_X whole pixels; only the
        # checker of the front face, tied to the screen, changes phase.
        self.assertEqual(G.SHIFT_X, -3)
        old, new = G.Board(G.Camera(shift=0)), G.Board(G.Camera())
        edge = max(old.outer)
        before, after = old.pixels(), new.pixels()
        for y in range(edge - U.VIEW_Y0 + 1):
            self.assertEqual(after[y][: U.VIEW_W + G.SHIFT_X], before[y][-G.SHIFT_X:], y)
            self.assertEqual(after[y][U.VIEW_W + G.SHIFT_X:], [0] * -G.SHIFT_X, y)
        for spans_old, spans_new in ((old.front, new.front), (old.outer, new.outer)):
            self.assertEqual(
                spans_new,
                {y: (a + G.SHIFT_X, b + G.SHIFT_X) for y, (a, b) in spans_old.items()},
            )
        want, got = G.layout(G.Camera(shift=0)), G.layout(G.Camera())
        for a, b in zip(want["anchors"], got["anchors"]):
            self.assertEqual(b, [[x + G.SHIFT_X, y] for x, y in a])
        self.assertEqual(
            got["labels"], [dict(l, x=l["x"] + G.SHIFT_X) for l in want["labels"]]
        )
        # The rank-1 box reaches the left edge of the window: x = 0-3 are used.
        self.assertEqual(min(x0 for x0, _, _, _ in U.Art().label_boxes()), U.VIEW_X0)

    def test_records_paint_the_camera_floor(self):
        self.assertEqual(floor_from_records(U.Art()), G.Board(G.Camera()).pixels())

    def test_fill_spans_like_pillow(self):
        # Pillow's rounding: left edges round half up, right edges half down,
        # a horizontal edge is filled whole.
        self.assertEqual(
            G.fill_spans([(0, 0), (4, 0), (4, 2), (0, 2)]),
            {0: (0, 5), 1: (0, 5), 2: (0, 5)},
        )
        self.assertEqual(
            G.fill_spans([(2, 0), (4, 4), (0, 4)]),
            {0: (2, 3), 1: (2, 3), 2: (1, 4), 3: (1, 4), 4: (0, 5)},
        )

    def test_anchors_are_centred_and_mirrored(self):
        # The designs are symmetric about the edge between columns ax - 1 and
        # ax: files a and h, b and g... mirror each other about x = 73.
        art = U.Art()
        for row in art.anchors:
            self.assertEqual(len({y for _, y in row}), 1)
            for c in range(8):
                self.assertEqual(row[c][0] + row[7 - c][0], 146)
        self.assertEqual(art.anchors[0][:2], [[25, 50], [39, 50]])
        self.assertEqual(art.anchors[7][:2], [[18, 151], [34, 151]])

    def test_labels_follow_the_board(self):
        # File letters clear the front. The numbers track the left edge and
        # retain the same height and width on every row.
        art = U.Art()
        board = G.Board(G.Camera())
        files = [l for l in art.labels if l["kind"] == "file"]
        ranks = [l for l in art.labels if l["kind"] == "rank"]
        self.assertEqual([l["x"] for l in files], [15, 31, 47, 63, 78, 94, 110, 126])
        self.assertEqual({l["y"] for l in files}, {167})
        self.assertGreater(files[0]["y"] - U.LABEL_BOX, max(board.front) + 1)
        self.assertEqual([l["y"] for l in ranks], [48, 61, 74, 88, 102, 117, 132, 149])
        boxes = art.label_boxes()
        self.assertEqual(
            [l["x"] for l in ranks], sorted({l["x"] for l in ranks}, reverse=True)
        )
        for _, top, right, bottom in boxes[8:]:
            self.assertEqual(
                min(board.outer[y][0] for y in range(top, bottom)) - right, 2
            )
        self.assertEqual({(x1 - x0, y1 - y0) for x0, y0, x1, y1 in boxes}, {(5, 7)})

    def test_visible_feet_are_centred_for_both_colours(self):
        art = U.Art()
        for sq in range(64):
            row, col = divmod(sq, 8)
            ax, ay = art.anchors[row][col]
            base_y = ay + (7 if row == 7 else 3)
            for piece in U.KINDS + U.KINDS.lower():
                sprite = art.sprite_for(piece, sq)
                x0, y0, _, _ = art.sprite_box(piece, sq)
                for y, values in reversed(list(enumerate(sprite["rows"], y0))):
                    floor = art.floor_spans(y)
                    foot = [
                        x for x, tone in enumerate(values, x0)
                        if tone is not None and bool(tone) != any(
                            left <= x < right and art.floor_patterns[pat][y % 4] & (0x80 >> (x % 8))
                            for left, right, pat in floor
                        )
                    ]
                    if foot:
                        break
                self.assertTrue(foot, (sq, piece))
                self.assertEqual(y, base_y, (sq, piece))
                self.assertEqual(foot[0] + foot[-1] + 1, 2 * ax, (sq, piece))

    def test_window_rows(self):
        # Character row 3 (under the menu bar) to row 21 (above the status bar).
        self.assertEqual((U.VIEW_Y0, U.VIEW_Y0 + U.VIEW_H), (24, 176))
        self.assertEqual(U.VIEW_H % U.BAND_LINES, 0)


if __name__ == "__main__":
    unittest.main()
