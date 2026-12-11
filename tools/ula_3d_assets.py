#!/usr/bin/env python3
"""ULA 3D board (Classic and Spectranext): kernel data and reference renderer.

The board is idea A of the 21-nov mockups (mock3d.render_persp), approved for
the Classic on 27-nov: solid light squares and slab, black dark squares, a
checker on the front face, the window from y = 24 so the king of rank 8 is
not cut. tools/gen_ula_3d_floor.py writes its floor records, the square
anchors and the label positions into board3d.json.

Shatranj 2 uses pieces.png with body (255), contrast (0) and alpha. The
isometric set supplies the same six core shapes from its editable SCR sheet.
Black pieces invert the same designs, including the one-pixel ring.
The visible foot on a light or dark square determines the sprite offset.
The knight's design is 17 px wide with its ring. The ring column left of
its muzzle is dropped to stay in 16-bit planes.

The hand-drawn coordinate bitmaps and their highlight masks are aligned to
screen bytes at build time for both board orientations.
This module encodes that art for asm/ula3d/board3d_kernel.asm and renders the
same frame in Python; the Z80 vectors compare the kernel with render().
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets/spectrum/board3d"

VIEW_X0, VIEW_Y0, VIEW_W, VIEW_H = 0, 24, 144, 152
VIEW_COLS = VIEW_W // 8
VIEW_ROWS = VIEW_H // 8
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
KINDS = "PNBRQK"
GROUPS = ("clara", "oscura")        # sprite set by the colour of the square
FLAG_HINT, FLAG_MARK, FLAG_SELECTED = 1, 2, 4
MAX_SPRITE_W = 16                   # sprite planes are 16 bits wide
# Floor patterns by screen line & 3: the slab and light squares are solid,
# the front face a checker tied to the screen (lit where x + y is odd).
FLOOR_PATTERNS = {"solid": (255, 255, 255, 255), "checker": (0x55, 0xAA, 0x55, 0xAA)}
# Hand-drawn 3x5 bitmaps in display order A-H, 1-8.
LABEL_W, LABEL_H = 3, 5
COORDINATE_BITMAPS = (
    (2, 5, 7, 5, 5), (6, 5, 6, 5, 6),
    (3, 4, 4, 4, 3), (6, 5, 5, 5, 6),
    (7, 4, 6, 4, 7), (7, 4, 6, 4, 4),
    (3, 4, 5, 5, 3), (5, 5, 7, 5, 5),
    (2, 6, 2, 2, 7), (6, 1, 2, 4, 7),
    (6, 1, 2, 1, 6), (5, 5, 7, 1, 1),
    (7, 4, 6, 1, 6), (3, 4, 6, 5, 2),
    (7, 1, 2, 2, 4), (2, 5, 2, 5, 2),
)
# Window attribute by board theme index (the Classic themes in
# assets/spectrum/ui_runtime_assets.asm). The view is one colour on black, so
# no paper fills the window; a lit label is an inverted box, black on that colour.
THEME_ATTRS = (
    0x07,                           # 1 black/white: white
    0x06,                           # 2 blue/yellow: yellow
    0x42,                           # 3 red/white: bright red
    0x05,                           # 4 blue/cyan: cyan
    0x44,                           # 5 red/green: bright green
)
LABEL_BOX = 1  # one pixel of highlight padding
PIECE_BASE = 4  # exclusive bottom of the visible foot, from the anchor
NEAR_RANK_DROP = 4
BAND_LINES = 19                     # Spectranext uses eight bands; Classic retains four
MARGIN = 2                          # spare bytes each side of a buffer line
BUFFER_BYTES = (VIEW_COLS + 2 * MARGIN) * BAND_LINES
MAX_RECT_LINES = 40                 # a changed square: floor box plus the sprites over it
# A hint: a ring in its square's floor colour, then a diamond in the other
# colour, drawn over the pieces. (line offset, half width) from its centre.
HINT_RING = ((-2, 1), (-1, 2), (0, 3), (1, 2), (2, 1))
HINT_DIAMOND = ((-1, 1), (0, 2), (1, 1))


def lit(tone: int, x: int, y: int) -> bool:
    return tone > 16 * BAYER[y % 4][x % 4] + 7


def square_group(sq: int) -> str:
    row, col = divmod(sq, 8)
    return GROUPS[(row + col) & 1]


def load_cores(source: Path, entries) -> dict:
    """The six designs as drawn, without their ring: rows of True (body), False
    (contrast) or None (transparent); dx, dy from the anchor to the top left."""
    sheet = Image.open(source / "pieces.png").convert("LA")
    cores = {}
    for d in entries:
        rows = []
        for y in range(d["h"]):
            row = []
            for x in range(d["w"]):
                tone, alpha = sheet.getpixel((d["x"] + x, y))
                assert tone in (0, 255), (d["piece"], x, y, tone)
                row.append((tone == 255) if alpha else None)
            rows.append(row)
        assert d["w"] <= MAX_SPRITE_W, d["piece"]          # with_ring drops ring columns only
        cores[d["piece"]] = dict(dx=d["dx"], dy=d["dy"], w=d["w"], h=d["h"], rows=rows)
    assert sorted(cores) == sorted(KINDS)
    return cores


def with_ring(core) -> dict:
    """The design with its 1-px ring in the body colour (every transparent pixel
    8-adjacent to the design). The ring only shows on a square of the other
    colour. Wider than MAX_SPRITE_W, the edge column with fewer ring pixels goes."""
    h, w = core["h"] + 2, core["w"] + 2
    rows = [[None] * w for _ in range(h)]
    for y, row in enumerate(core["rows"]):
        for x, v in enumerate(row):
            rows[y + 1][x + 1] = v
    ring = [
        (y, x)
        for y in range(h)
        for x in range(w)
        if rows[y][x] is None
        and any(
            0 <= y + j < h and 0 <= x + i < w and rows[y + j][x + i] is not None
            for j in (-1, 0, 1)
            for i in (-1, 0, 1)
        )
    ]
    for y, x in ring:
        rows[y][x] = True
    dx = core["dx"] - 1
    foot = [False, *(tone is not None for tone in core["rows"][-1]), False]
    while w > MAX_SPRITE_W:
        left = sum(r[0] is not None for r in rows)
        right = sum(r[-1] is not None for r in rows)
        if left <= right:
            rows = [r[1:] for r in rows]
            foot = foot[1:]
            dx += 1
        else:
            rows = [r[:-1] for r in rows]
            foot = foot[:-1]
        w -= 1
    # The bottom ring comes only from the painted foot and reaches one pixel
    # past it. Keep that reach on the penultimate row, then trim the bottom.
    for x, supported in enumerate(foot):
        if not supported:
            rows[-2][x] = rows[-1][x]
            rows[-1][x] = None
    return dict(dx=dx, dy=core["dy"] - 1, w=w, h=h, rows=rows)


def visible_base(rows, square_tone):
    """Return the lowest contrasting row and its left and right support pixels."""
    for y in range(len(rows) - 1, -1, -1):
        foot = [x for x, tone in enumerate(rows[y]) if tone not in (None, square_tone)]
        if foot:
            return y, foot[0], foot[-1]
    raise ValueError("a sprite must have a visible base")


def label_bitmap(label, flip):
    index = label["index"]
    if label["kind"] == "file":
        return COORDINATE_BITMAPS[7 - index if flip else index]
    return COORDINATE_BITMAPS[8 + (index if flip else 7 - index)]


def write_meta(source: Path, meta: dict) -> None:
    """board3d.json with one line per floor line, anchor row, label and design."""
    parts = []
    for key, value in meta.items():
        if isinstance(value, list) and value and isinstance(value[0], (list, dict)):
            items = ",\n  ".join(json.dumps(v, separators=(", ", ": ")) for v in value)
            parts.append(f' "{key}": [\n  {items}\n ]')
        else:
            parts.append(f' "{key}": {json.dumps(value)}')
    text = "{\n" + ",\n".join(parts) + "\n}\n"
    assert json.loads(text) == meta
    (source / "board3d.json").write_text(text)


class Art:
    def __init__(self, source: Path = SOURCE, *, cores=None):
        meta = json.loads((source / "board3d.json").read_text())
        assert meta["view"] == [VIEW_X0, VIEW_Y0, VIEW_X0 + VIEW_W, VIEW_Y0 + VIEW_H]
        self.anchors = meta["anchors"]
        self.sprite_anchor_y = [row[0][1] for row in self.anchors]
        self.sprite_anchor_y[-1] += NEAR_RANK_DROP
        self.labels = meta["labels"]
        self.cores = load_cores(source, meta["designs"]) if cores is None else cores
        self.designs = {kind: with_ring(core) for kind, core in self.cores.items()}
        self.sprites = []
        for group, square_tone in zip(GROUPS, (255, 0)):
            for white in (True, False):
                for kind in KINDS:
                    d = self.designs[kind]
                    rows = [
                        [None if v is None else (255 if v == white else 0) for v in row]
                        for row in d["rows"]
                    ]
                    base_y, base_left, base_right = visible_base(rows, square_tone)
                    self.sprites.append(
                        dict(
                            group=group,
                            piece=kind if white else kind.lower(),
                            block=(0 if white else 6) + KINDS.index(kind),
                            dx=-((base_left + base_right + 1) // 2),
                            dy=PIECE_BASE - 1 - base_y,
                            w=d["w"],
                            h=d["h"],
                            rows=rows,
                        )
                    )
        self.by_key = {(s["group"], s["piece"]): s for s in self.sprites}
        assert len(self.by_key) == 24
        self._encode_floor(meta["floor"])
        self._check_layout()

    # --- Floor ------------------------------------------------------------------

    def _encode_floor(self, floor):
        """Records of identical lines: empty, one span, or a board line.

        A board line is bg, slab, inner border, eight squares, inner border,
        slab, bg: [b0, f0) is the left slab, e0..e8 the square edges, [f1, b1)
        the right slab. A border line above or below the squares has all its
        square edges on f0 (no squares)."""
        assert len(floor) == VIEW_H
        self.floor_patterns = list(FLOOR_PATTERNS.values())
        names = list(FLOOR_PATTERNS)
        self.frame_pattern = self.light_pattern = names.index("solid")
        lines = []
        for line in floor:
            if line[0] == "span":
                lines.append(("span", line[1], line[2], names.index(line[3])))
            else:
                lines.append(tuple(line))
        self.floor_lines = lines
        self.row_y = [None] * 9
        self.bounds_by_y = {}
        for y, line in enumerate(lines):
            if line[0] != "board":
                continue
            _, row, b0, f0, *e = line
            e, f1, b1 = e[:9], e[9], e[10]
            assert b0 < f0 <= e[0] <= e[8] <= f1 < b1, (y, line)
            if e[0] == e[8]:
                continue  # border line, no squares
            assert all(e[i] < e[i + 1] for i in range(8)), (y, line)
            if self.row_y[row] is None:
                self.row_y[row] = y + VIEW_Y0
            self.row_y[8] = y + VIEW_Y0 + 1
            self.bounds_by_y[y + VIEW_Y0] = (b0,) + tuple(e) + (b1,)
        assert all(v is not None for v in self.row_y)
        assert self.row_y == sorted(self.row_y)
        for y in range(self.row_y[0], self.row_y[8]):
            assert y in self.bounds_by_y
            row = max(r for r in range(8) if self.row_y[r] <= y)
            assert self.floor_lines[y - VIEW_Y0][1] == row, y
        self.floor_bitmaps = []
        for y in range(VIEW_Y0, VIEW_Y0 + VIEW_H):
            bitmap = bytearray(VIEW_COLS)
            for x0, x1, pattern in self.floor_spans(y):
                ink = self.floor_patterns[pattern][y % 4]
                for x in range(x0, x1):
                    bitmap[x // 8] |= ink & (0x80 >> (x % 8))
            self.floor_bitmaps.append(bytes(bitmap))
        self.floor_edges = [
            self.bounds_by_y[y][1:-1] for y in range(self.row_y[0], self.row_y[8])
        ]

    def floor_spans(self, y: int):
        """(x0, x1, pattern index) visible on screen line y."""
        line = self.floor_lines[y - VIEW_Y0]
        if line[0] == "empty":
            return []
        if line[0] == "span":
            return [(line[1], line[2], line[3])]
        _, row, b0, f0, *e = line
        e, f1, b1 = e[:9], e[9], e[10]
        spans = [(b0, f0, self.frame_pattern)]
        for col in range(8):
            if (row + col) % 2 == 0:
                spans.append((e[col], e[col + 1], self.light_pattern))
        spans.append((f1, b1, self.frame_pattern))
        return spans

    # --- Geometry checks ------------------------------------------------------

    def sprite_for(self, piece: str, sq: int):
        return self.by_key[(square_group(sq), piece)]

    def sprite_box(self, piece: str, sq: int):
        row, col = divmod(sq, 8)
        s = self.sprite_for(piece, sq)
        ax = self.anchors[row][col][0]
        x, y = ax + s["dx"], self.sprite_anchor_y[row] + s["dy"]
        return x, y, x + s["w"], y + s["h"]

    def square_floor_box(self, sq: int):
        row, col = divmod(sq, 8)
        y0, y1 = self.row_y[row], self.row_y[row + 1]
        xs0 = [self.bounds_by_y[y][1 + col] for y in range(y0, y1)]
        xs1 = [self.bounds_by_y[y][2 + col] for y in range(y0, y1)]
        return min(xs0), y0, max(xs1), y1

    def label_boxes(self):
        """Pixel box (x0, y0, x1, y1) of each label with its lit inverted box."""
        m = LABEL_BOX
        return [
            (l["x"] - m, l["y"] - m, l["x"] + LABEL_W + m, l["y"] + LABEL_H + m)
            for l in self.labels
        ]

    def _check_layout(self):
        # c3d_square_box: the floor box of each square, in byte columns. The
        # kernel redraws a changed square over its floor box plus the boxes of
        # the old and new sprites (three byte columns from X >> 3).
        self.square_boxes = []
        for sq in range(64):
            fx0, fy0, fx1, fy1 = self.square_floor_box(sq)
            self.square_boxes.append((fx0 // 8, (fx1 + 7) // 8, fy0, fy1))
            x0, x1, y0, y1 = self.square_boxes[-1]
            for piece in KINDS + KINDS.lower():
                bx0, by0, bx1, by1 = self.sprite_box(piece, sq)
                for lx0, ly0, lx1, ly1 in self.label_boxes():
                    assert bx1 <= lx0 or lx1 <= bx0 or by1 <= ly0 or ly1 <= by0, \
                        f"piece over a label at square {sq}"
                assert VIEW_X0 <= bx0 and bx1 <= VIEW_X0 + VIEW_W
                assert VIEW_Y0 <= by0 and by1 <= VIEW_Y0 + VIEW_H
                col0 = bx0 // 8
                x0, x1 = min(x0, col0), max(x1, min(col0 + 3, VIEW_COLS))
                y0, y1 = min(y0, by0), max(y1, by1)
            assert (x1 - x0 + 2 * MARGIN) * (y1 - y0) <= BUFFER_BYTES, sq
            assert y1 - y0 <= MAX_RECT_LINES, (sq, y1 - y0)
        for sq in range(64):
            row, col = divmod(sq, 8)
            ax, ay = self.anchors[row][col]
            assert ay == self.anchors[row][0][1]
            # The hint diamond and the inset outlines stay inside the floor box.
            fx0, fy0, fx1, fy1 = self.square_floor_box(sq)
            assert fx0 <= ax - 2 and ax + 2 < fx1 and fy0 <= ay - 1 and ay + 1 < fy1
        boxes = self.label_boxes()
        for i, (x0, y0, x1, y1) in enumerate(boxes):
            assert VIEW_X0 <= x0 and x1 <= VIEW_X0 + VIEW_W, self.labels[i]
            assert VIEW_Y0 <= y0 and y1 <= VIEW_Y0 + VIEW_H, self.labels[i]
            for bx0, by0, bx1, by1 in boxes[i + 1:]:
                assert x1 <= bx0 or bx1 <= x0 or y1 <= by0 or by1 <= y0, "labels overlap"
            # The lit box never touches the floor.
            for y in range(y0, y1):
                for x in range(x0, x1):
                    assert not any(a <= x < b for a, b, _ in self.floor_spans(y)), \
                        (self.labels[i], x, y)

    # --- Sprites ----------------------------------------------------------------

    def piece_source(self) -> bytes:
        """White-side sprites as interleaved ULA ink and opacity bytes."""
        packed = bytearray()
        for kind in KINDS:
            sprite = self.by_key[(GROUPS[0], kind)]
            for row in sprite["rows"]:
                planes = bytearray(4)
                for x, pixel in enumerate(row):
                    if pixel is not None:
                        bit = 0x80 >> (x % 8)
                        column = 2 * (x // 8)
                        planes[column + 1] |= bit
                        if pixel == 255:
                            planes[column] |= bit
                packed.extend(planes)
        return bytes(packed)

    def sprite_order(self):
        """The 24 sprite directory entries: square colour, then white/black, PNBRQK."""
        return [
            self.by_key[(group, kind if white else kind.lower())]
            for group in GROUPS
            for white in (True, False)
            for kind in KINDS
        ]

    # --- Assembly ---------------------------------------------------------------

    def colour_plane_bytes(self):
        return 4 * sum(self.designs[k]["h"] for k in KINDS)

    def packed_floor(self):
        """Share adjacent row suffixes without changing the direct-pointer blitter."""
        pending = list(dict.fromkeys(self.floor_bitmaps))
        packed, offsets = b"", {}
        while pending:
            overlap, index = max(
                (n, -i) for i, row in enumerate(pending)
                for n in range(VIEW_COLS + 1) if packed.endswith(row[:n])
            )
            row = pending.pop(-index)
            offsets[row] = len(packed) - overlap
            packed += row[overlap:]
        return packed, offsets

    def asm(self, isometric: Art, escultura: Art) -> str:
        out = [
            "; Generated by tools/ula_3d_assets.py from assets/spectrum/board3d. Do not edit."
        ]

        def defb(values):
            values = list(values)
            for i in range(0, len(values), 16):
                out.append(
                    "    DEFB " + ",".join(str(v & 255) for v in values[i : i + 16])
                )

        out.extend(("IF C3D_ORG = C3D_CLASSIC_ORG", "C3D_BAND_LINES EQU 38", "ELSE",
                    f"C3D_BAND_LINES EQU {BAND_LINES}", "ENDIF"))
        out.append(f"C3D_BUFFER_BYTES EQU {VIEW_COLS + 2 * MARGIN} * C3D_BAND_LINES")
        out.append(f"C3D_MAX_RECT_LINES EQU {MAX_RECT_LINES}")
        out.append(f"C3D_LABEL_ROWS EQU {LABEL_H + 2 * LABEL_BOX}")
        out.append(f"C3D_LABEL_H EQU {LABEL_H}")
        out.append(f"C3D_BOARD_Y0 EQU {self.row_y[0]}")
        out.append("; Window attribute by board theme (THEME_ATTRS)")
        out.append("C3D_THEMES EQU %d" % len(THEME_ATTRS))
        out.append("c3d_theme_attrs:")
        defb(THEME_ATTRS)
        floor, bitmap_rows = self.packed_floor()
        out.append("c3d_floor_bitmaps:")
        defb(floor)
        out.append("; One pointer per window line, sharing identical bitmaps")
        out.append("c3d_floor_lines:")
        out.extend(
            f"    DEFW c3d_floor_bitmaps + {bitmap_rows[row]}"
            for row in self.floor_bitmaps
        )
        edge_rows = {
            row: i * 3 for i, row in enumerate(dict.fromkeys(self.floor_edges))
        }
        assert max(edge_rows.values()) < 256
        out.append("; Nine square edges per unique line, used for marks")
        out.append("c3d_floor_edges:")
        for row in edge_rows:
            defb(row)
        out.append("; Per playing surface line from C3D_BOARD_Y0: edge offset / 3")
        out.append("c3d_edge_index:")
        defb(edge_rows[row] for row in self.floor_edges)
        out.append("c3d_row_y:")
        defb(self.row_y)
        out.append("c3d_anchor_x:")
        defb(self.anchors[r][c][0] for r in range(8) for c in range(8))
        out.append("c3d_anchor_y:")
        defb(self.anchors[r][0][1] for r in range(8))
        out.append("c3d_sprite_anchor_y:")
        defb(self.sprite_anchor_y)
        lines, pads = hint_lines((self, isometric, escultura))
        out.append("; Per display row: top of the lifted hint behind it (255: none)")
        out.append("c3d_hint_pad:")
        defb(pads)
        out.append("; Per display row: hint centre line with a piece on the square in front")
        out.append("c3d_hint_y:")
        defb(lines)
        out.append("; Per square: x0 in low nibble, byte width in high nibble; y from c3d_row_y")
        out.append("c3d_square_box:")
        for x0, x1, _, _ in self.square_boxes:
            assert 0 <= x0 < 16 and 0 < x1 - x0 < 16
            defb([x0 | ((x1 - x0) << 4)])
        out.append("; Per display row: line after any sprite's end, then its earliest top")
        tops, bottoms = [], []
        for row in range(8):
            boxes = [
                art.sprite_box(p, row * 8 + col)
                for art in (self, isometric, escultura)
                for p in KINDS + KINDS.lower()
                for col in range(8)
            ]
            tops.append(min(b[1] for b in boxes))
            bottoms.append(max(b[3] for b in boxes))
        assert tops == sorted(tops), "sprite traversal stops once a rank starts below the rect"
        out.append("c3d_row_bottom:")
        defb(bottoms)
        defb(tops)
        out.append(
            "; Sprite index (0-11, PNBRQK white then black) by piece char - 0x40; 255 = none"
        )
        out.append("c3d_char_sprite:")
        table = [255] * 64
        for i, ch in enumerate(KINDS + KINDS.lower()):
            table[ord(ch) - 0x40] = i
        defb(table)
        out.append(
            "; Per sprite: dx, dy, height, plane address. Index = dark square*12 + black*6 + PNBRQK"
        )
        colour_bytes = max(art.colour_plane_bytes() for art in (self, isometric, escultura))
        for art, suffix in ((self, ""), (isometric, "_iso"), (escultura, "_esc")):
            out.append(f"c3d_sprite_dir{suffix}:")
            for s in art.sprite_order():
                out.append(f"    DEFB {s['dx'] & 255},{s['dy'] & 255},{s['h']}")
                out.append(f"    DEFW c3d_sprite{suffix}_{s['block']}")
            out.append(f"c3d_piece_source{suffix}:")
            defb(art.piece_source())
            out.append(f"c3d_piece_source{suffix}_end:")
            for side, base in enumerate((f"c3d_piece_source{suffix}", "c3d_planes")):
                offset = 0
                for i, kind in enumerate(KINDS):
                    out.append(
                        f"c3d_sprite{suffix}_{side * 6 + i} EQU {base} + {offset}"
                    )
                    offset += 4 * art.designs[kind]["h"]
        out.append(f"C3D_COLOUR_BYTES EQU {colour_bytes}")
        out.append("; Labels: left and top of each box, then the 3x5 glyph rows of")
        out.append("; each label unflipped, one pixel inside its box (bits 6..4)")
        boxes = self.label_boxes()
        for i, (label, (x0, y0, x1, y1)) in enumerate(zip(self.labels, boxes)):
            # the kernel's lit box is five pixels wide (0xf8 shifted)
            assert x1 - x0 == 5 and y1 - y0 == LABEL_H + 2 * LABEL_BOX
            assert (
                label["kind"] == ("file" if i < 8 else "rank")
                and label["index"] == i % 8
            )
            # flipped, the kernel draws label i with the glyph of label i ^ 7
            assert label_bitmap(label, True) == label_bitmap(self.labels[i ^ 7], False)
        out.append("c3d_label_xy:")
        defb(v for x0, y0, x1, y1 in boxes for v in (x0, y0))
        out.append("c3d_glyphs:")
        for label in self.labels:
            glyph = label_bitmap(label, False)
            assert len(glyph) == LABEL_H and all(bits < 1 << LABEL_W for bits in glyph)
            defb(bits << (8 - LABEL_BOX - LABEL_W) for bits in glyph)
        return "\n".join(out) + "\n"

    def data_sizes(self, isometric: Art, escultura: Art) -> dict[str, int]:
        floor = (
            len(self.packed_floor()[0])
            + 2 * VIEW_H
            + len(set(self.floor_edges)) * 9
            + len(self.floor_edges)
        )
        labels = len(self.labels) * (2 + LABEL_H)
        return dict(
            sprites=sum(len(art.piece_source()) + 24 * 5 for art in (self, isometric, escultura))
            + 64,
            sprite_cache=max(art.colour_plane_bytes() for art in (self, isometric, escultura)),
            floor=floor + len(self.row_y),
            anchors=80 + 32,
            square_boxes=64,
            labels=labels,
        )


# --- Reference renderer ------------------------------------------------------------


_default_hint_lines = None


def hint_lines(arts=None):
    """Per display row, the hint's centre line when a piece stands on the square
    in front: lifted to clear the tallest pawn of any set, but kept inside the
    cursor outline. Also per row the top line of the lifted hint behind it (255:
    none), which a changed piece on that row redraws. arts: the three sets."""
    global _default_hint_lines
    if arts is None:
        if _default_hint_lines is None:
            from ula_3d_sheet import escultura_art, isometric_art

            _default_hint_lines = hint_lines((Art(), isometric_art(), escultura_art()))
        return _default_hint_lines
    art = arts[0]
    lines, pads = [], [255] * 8
    for row in range(8):
        ay = art.anchors[row][0][1]
        if row < 7:
            top = min(
                a.sprite_box(p, (row + 1) * 8 + col)[1]
                for a in arts
                for p in "Pp"
                for col in range(8)
            )
            ay = max(art.row_y[row] + 3, min(ay, top - 3))
            if ay < art.anchors[row][0][1]:
                pads[row + 1] = ay - 2
        lines.append(ay)
    for sq in range(64):
        row, col = divmod(sq, 8)
        ax, ay = art.anchors[row][col]
        for y0 in {ay, lines[row]}:
            # The diamond keeps clear of the inset-1 cursor outline; the ring
            # may meet it, since the outline XORs over the floor colour.
            for shape, inset in ((HINT_RING, 1), (HINT_DIAMOND, 2)):
                for dy, half in shape:
                    y = y0 + dy
                    b = art.bounds_by_y[y]
                    assert art.row_y[row] + inset <= y < art.row_y[row + 1] - inset, (sq, y)
                    assert b[1 + col] + inset <= ax - half and ax + half < b[2 + col] - inset, (sq, y)
        if pads[row] == 255:
            continue
        # A piece here redraws the lifted hint behind it: the rect spans that
        # hint's columns and, grown to every sprite, stays within the buffer.
        bax = art.anchors[row - 1][col][0]
        x0, x1, y0, y1 = art.square_boxes[sq]
        assert x0 * 8 <= bax - 3 and bax + 3 < x1 * 8, sq
        y0 = min(y0, pads[row])
        for a in arts:
            for piece in KINDS + KINDS.lower():
                bx0, by0, bx1, by1 = a.sprite_box(piece, sq)
                col0 = bx0 // 8
                x0, x1 = min(x0, col0), max(x1, min(col0 + 3, VIEW_COLS))
                y0, y1 = min(y0, by0), max(y1, by1)
        assert y1 - y0 <= MAX_RECT_LINES, (sq, y1 - y0)
        assert (x1 - x0 + 2 * MARGIN) * (y1 - y0) <= BUFFER_BYTES, sq
    return lines, pads


def normal_piece(ch: str) -> str | None:
    if ch in (" ", ".", "\0"):
        return None
    return ch if ch.upper() in KINDS else None


def render(art: Art, pieces: str, flags=None, flip=False, coord=None, theme=0):
    """Full 3D window for 64 display squares (row 0 far, as the 2D board shows them).

    Returns (bitmap, attrs): bitmap is VIEW_H lines of VIEW_COLS bytes, attrs is
    VIEW_ROWS rows of VIEW_COLS bytes (character rows 3-21, columns 0-17).
    coord is the display square whose file and rank labels are highlighted;
    theme is the board theme index (THEME_ATTRS).
    """
    flags = flags or [0] * 64
    px = [[0] * VIEW_W for _ in range(VIEW_H)]
    for y in range(VIEW_Y0, VIEW_Y0 + VIEW_H):
        for x0, x1, p in art.floor_spans(y):
            pat = art.floor_patterns[p][y % 4]
            for x in range(x0, x1):
                px[y - VIEW_Y0][x] = (pat >> (7 - x % 8)) & 1
    for sq in range(64):
        piece = normal_piece(pieces[sq])
        if piece is None:
            continue
        s = art.sprite_for(piece, sq)
        x0, y0, _, _ = art.sprite_box(piece, sq)
        for dy, line in enumerate(s["rows"]):
            y = y0 + dy
            for dx, tone in enumerate(line):
                if tone is not None:
                    # Dither tied to the sprite, so every copy looks the same.
                    px[y - VIEW_Y0][x0 + dx] = int(lit(tone, dx, dy))

    def xor(x, y):
        px[y - VIEW_Y0][x] ^= 1

    def outline(sq, inset):
        row, col = divmod(sq, 8)
        top, bottom = art.row_y[row] + inset, art.row_y[row + 1] - 1 - inset
        for y in range(top, bottom + 1):
            b = art.bounds_by_y[y]
            left, right = b[1 + col] + inset, b[2 + col] - 1 - inset
            if y in (top, bottom):
                for x in range(left, right + 1):
                    xor(x, y)
            else:
                xor(left, y)
                xor(right, y)

    for sq in range(64):
        f = flags[sq]
        row, col = divmod(sq, 8)
        if f & FLAG_HINT:
            ax, ay = art.anchors[row][col]
            if row < 7 and normal_piece(pieces[sq + 8]) is not None:
                ay = hint_lines()[0][row]
            floor = int((row + col) % 2 == 0)
            for shape, colour in ((HINT_RING, floor), (HINT_DIAMOND, 1 - floor)):
                for dy, half in shape:
                    for x in range(ax - half, ax + half + 1):
                        px[ay + dy - VIEW_Y0][x] = colour
        if f & (FLAG_MARK | FLAG_SELECTED):
            outline(sq, 1)
        if f & FLAG_SELECTED:
            outline(sq, 2)
    for l in art.labels:
        for dy, bits in enumerate(label_bitmap(l, flip)):
            for dx in range(LABEL_W):
                if bits & (1 << (LABEL_W - 1 - dx)):
                    px[l["y"] + dy - VIEW_Y0][l["x"] + dx] = 1
    if coord is not None:
        row, col = divmod(coord, 8)
        for label in (col, 8 + row):
            x0, y0, x1, y1 = art.label_boxes()[label]
            for y in range(y0, y1):
                for x in range(x0, x1):
                    xor(x, y)
    bitmap = bytearray()
    for line in px:
        for c in range(VIEW_COLS):
            bitmap.append(sum(0x80 >> b for b in range(8) if line[c * 8 + b]))
    attrs = bytes([THEME_ATTRS[theme]]) * (VIEW_ROWS * VIEW_COLS)
    return bytes(bitmap), attrs


def bitmap_offset(col: int, y: int) -> int:
    return ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | col


def window_from_screen(screen: bytes):
    bitmap = bytes(screen[bitmap_offset(c, y)] for y in range(VIEW_Y0, VIEW_Y0 + VIEW_H)
                   for c in range(VIEW_COLS))
    attrs = bytes(screen[6144 + (r + VIEW_Y0 // 8) * 32 + c] for r in range(VIEW_ROWS)
                  for c in range(VIEW_COLS))
    return bitmap, attrs


def window_image(bitmap: bytes, attrs: bytes, scale: int = 1) -> Image.Image:
    def rgb(index, bright):
        v = 255 if bright else 192
        return (v * bool(index & 2), v * bool(index & 4), v * bool(index & 1))

    img = Image.new("RGB", (VIEW_W, VIEW_H))
    for y in range(VIEW_H):
        for c in range(VIEW_COLS):
            a = attrs[(y // 8) * VIEW_COLS + c]
            ink, paper = rgb(a & 7, a & 64), rgb((a >> 3) & 7, a & 64)
            byte = bitmap[y * VIEW_COLS + c]
            for b in range(8):
                img.putpixel((c * 8 + b, y), ink if byte & (0x80 >> b) else paper)
    if scale != 1:
        img = img.resize((VIEW_W * scale, VIEW_H * scale), Image.Resampling.NEAREST)
    return img


def fen_squares(fen: str) -> str:
    out = ""
    for ch in fen.split()[0]:
        if ch == "/":
            continue
        out += " " * int(ch) if ch.isdigit() else ch
    assert len(out) == 64
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output", type=Path, required=True, help="generated kernel data .asm"
    )
    parser.add_argument("--layout", type=Path, help="optional JSON size summary")
    args = parser.parse_args()
    from ula_3d_sheet import escultura_art, isometric_art

    art, isometric, escultura = Art(), isometric_art(), escultura_art()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(art.asm(isometric, escultura))
    if args.layout:
        args.layout.write_text(json.dumps(art.data_sizes(isometric, escultura), indent=1) + "\n")


if __name__ == "__main__":
    main()
