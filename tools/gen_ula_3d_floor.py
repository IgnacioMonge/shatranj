#!/usr/bin/env python3
"""Authoring tool: floor, anchors and labels of the ULA 3D board from its camera.

Writes the "view", "floor", "anchors" and "labels" entries of board3d.json;
the piece designs are left alone. The board is idea A of the 21-nov mockups
(mock3d.render_persp), approved for the Classic on 27-nov with the window
starting at y = 24 so the king of rank 8 is not cut.

Camera: board square (x, y) with y = 0 the far edge maps to
    s = y / 8, den = 1 - 0.15 s
    px = 102 + (x - 4) * 13.5 / den - 26.5
    py = 44 + 115 * 0.85 * s / den - z * 15.6 / den
and the whole picture then moves SHIFT_X whole pixels (29-nov): the rank
numbers start at x = 1, as in 2D, instead of leaving x = 0-3 empty. The
shift is added after rounding, so floor, anchors and labels are the approved
ones translated (only the screen-tied checker of the front face changes phase).
The floor polygons have their corners rounded to whole pixels and are filled
like Pillow's polygon fill (fill_spans, line by line here, so the output does
not depend on the Pillow version). Back to front: the front face (a checker
tied to the screen), the slab (solid), the inner border (black) and the
squares (light solid, dark black; a later square overwrites the shared edge).

Piece anchors use the camera before rounding: tx = floor(centre x + 1)
and ty = round(centre y). The sprite data centres each piece by its base.
The coordinates share one bitmap design. Letters sit below the front face
and numbers follow the left edge of the slab with room for the highlight.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import ula_3d_assets as u

LEFT, FAR, NEAR = 12, 44, 159       # mock3d.Persp defaults
SHIFT_X = -3                        # the rank-1 label box then starts at x = 0
MARGIN, BORDER, FACE_Z = 0.18, 0.06, -0.12
FILE_LABEL_Y = 167
RANK_GAP = 2


class Camera:
    def __init__(self, left=LEFT, far=FAR, near=NEAR, shift=SHIFT_X):
        self.dx = left - 38.5
        self.far, self.near = far, near
        self.shift = shift

    def _project(self, x, y, z):
        s = y / 8
        den = 1 - 0.15 * s
        depth = 0.85 * s / den
        px = 102 + (x - 4) * 13.5 / den + self.dx
        py = self.far + (self.near - self.far) * depth - z * 15.6 / den
        return px, py

    def exact(self, x, y, z=0.0):
        px, py = self._project(x, y, z)
        return px + self.shift, py

    def point(self, x, y, z=0.0):
        px, py = self._project(x, y, z)
        return round(px) + self.shift, round(py)


def _round_up(f: float) -> int:
    return int(math.floor(f + 0.5)) if f >= 0 else -int(math.floor(abs(f) + 0.5))


def _round_down(f: float) -> int:
    return int(math.ceil(f - 0.5)) if f >= 0 else -int(math.ceil(abs(f) - 0.5))


def fill_spans(points) -> dict[int, tuple[int, int]]:
    """Filled convex polygon: {screen line: (x0, x1 exclusive)}, as Pillow fills it."""
    out: dict[int, list[tuple[int, int]]] = {}
    edges = []
    n = len(points)
    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        if y0 == y1:
            out.setdefault(y0, []).append((min(x0, x1), max(x0, x1)))
            continue
        if y0 > y1:
            x0, y0, x1, y1 = x1, y1, x0, y0
        edges.append((x0, y0, y1, (x1 - x0) / (y1 - y0)))
    ymax = max(e[2] for e in edges)
    for y in range(min(e[1] for e in edges), ymax + 1):
        xx = []
        for x0, y0, y1, dx in edges:
            if y0 <= y <= y1:
                xx.append((y - y0) * dx + x0)
                if y == y1 and y < ymax:
                    xx.append(xx[-1])
        xx.sort()
        for i in range(1, len(xx), 2):
            a, b = _round_up(xx[i - 1]), _round_down(xx[i])
            if b >= a:
                out.setdefault(y, []).append((a, b))
    spans = {}
    for y, ss in out.items():
        a, b = min(s[0] for s in ss), max(s[1] for s in ss)
        assert all(s0 <= b and s1 >= a for s0, s1 in ss)          # convex: one span
        spans[y] = (a, b + 1)
    return spans


class Board:
    """Screen geometry of the floor of idea A."""

    def __init__(self, cam: Camera):
        self.cam = cam
        p, m, b = cam.point, MARGIN, BORDER
        self.front = fill_spans([p(-m, 8 + m), p(8 + m, 8 + m),
                                 p(8 + m, 8 + m, FACE_Z), p(-m, 8 + m, FACE_Z)])
        self.outer = fill_spans([p(-m, -m), p(8 + m, -m), p(8 + m, 8 + m), p(-m, 8 + m)])
        self.inner = fill_spans([p(-b, -b), p(8 + b, -b), p(8 + b, 8 + b), p(-b, 8 + b)])
        self.squares = [[fill_spans([p(c, r), p(c + 1, r), p(c + 1, r + 1), p(c, r + 1)])
                         for c in range(8)] for r in range(8)]

    def pixels(self) -> list[list[int]]:
        """The window as mock3d paints it: 1 = paper (the theme colour), 0 = black."""
        px = [[0] * u.VIEW_W for _ in range(u.VIEW_H)]

        def put(spans, value):
            for y, (x0, x1) in spans.items():
                if u.VIEW_Y0 <= y < u.VIEW_Y0 + u.VIEW_H:
                    for x in range(max(x0, u.VIEW_X0), min(x1, u.VIEW_X0 + u.VIEW_W)):
                        px[y - u.VIEW_Y0][x - u.VIEW_X0] = value(x, y)

        put(self.front, lambda x, y: (x + y) & 1)
        put(self.outer, lambda x, y: 1)
        put(self.inner, lambda x, y: 0)
        for r in range(8):
            for c in range(8):
                light = (r + c) % 2 == 0
                put(self.squares[r][c], lambda x, y, v=int(light): v)
        return px

    def line(self, y: int) -> list:
        """The floor record of screen line y (see ula_3d_assets.Art)."""
        rows = [r for r in range(8) if all(y in self.squares[r][c] for c in range(8))]
        if y in self.inner:
            ol, orr = self.outer[y]
            il, ir = self.inner[y]
            if rows:
                r = rows[-1]                 # the later rank overwrites the shared line
                e = [self.squares[r][c][y][0] for c in range(8)] + [self.squares[r][7][y][1]]
            else:
                r, e = 0, [il] * 9
            return ["board", r, ol, il] + e + [ir, orr]
        if y in self.outer:
            return ["span", *self.outer[y], "solid"]
        if y in self.front:
            return ["span", *self.front[y], "checker"]
        return ["empty"]


def layout(cam: Camera) -> dict:
    b = Board(cam)
    floor = [b.line(y) for y in range(u.VIEW_Y0, u.VIEW_Y0 + u.VIEW_H)]
    anchors = []
    for r in range(8):
        row = []
        for c in range(8):
            cx, cy = cam.exact(c + 0.5, r + 0.5)
            row.append([math.floor(cx + 1), round(cy)])
        anchors.append(row)
    labels = []
    w, h = u.LABEL_W, u.LABEL_H
    for col in range(8):
        cx, _ = cam.point(col + 0.5, 8)
        labels.append(dict(kind="file", index=col, x=cx - (w + 1) // 2, y=FILE_LABEL_Y))
    for rank in range(8):
        cy = anchors[rank][0][1]
        y = cy - h // 2
        top, bottom = y - u.LABEL_BOX, y + h + u.LABEL_BOX
        edge = min(b.outer[line][0] for line in range(top, bottom))
        x = edge - RANK_GAP - w - u.LABEL_BOX
        labels.append(dict(kind="rank", index=rank, x=x, y=y))
    return dict(
        view=[u.VIEW_X0, u.VIEW_Y0, u.VIEW_X0 + u.VIEW_W, u.VIEW_Y0 + u.VIEW_H],
        floor=floor,
        anchors=anchors,
        labels=labels,
    )


def write(cam: Camera, source: Path = u.SOURCE) -> None:
    meta = json.loads((source / "board3d.json").read_text())
    meta.update(layout(cam))
    u.write_meta(source, meta)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=u.SOURCE)
    args = parser.parse_args()
    write(Camera(), args.source)
    u.Art(args.source)              # the layout checks of the kernel data


if __name__ == "__main__":
    main()
