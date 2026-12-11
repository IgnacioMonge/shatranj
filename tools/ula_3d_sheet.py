#!/usr/bin/env python3
"""Authoring tool: the six ULA 3D piece designs as an editable sheet.

    export SHEET.scr|SHEET.png [--zoom GUIDE.png]   write the sheet (and a x8 guide)
    import SHEET [--bits]                           read an edited sheet (.scr, or a
                                                    PNG/BMP/GIF image) back into
                                                    assets/spectrum/board3d

One design per piece type, cloned on every square; the black piece is the
white one inverted (ula_3d_assets). The sheet shows each design as the white
piece: ink (black) is the contrast line, paper enclosed by it is the body,
paper connected to the edge of the piece's zone is transparent. The 1-px ring
in the body colour is not drawn: the kernel data adds it (with_ring).

Layout (256x192, the same in a .scr and in an image): a 64x80 zone per piece,
three per row from (32, 16), P N B R Q K; zones are whole character cells and
no cell is shared. The square's anchor is at (32, 56) in every zone, as on the
board: a design spans the same columns and rows around it here and on its
square. Every attribute is 0x78 (black ink on white paper).

A .scr is read by the colour each pixel shows (editors swap ink and paper per
cell); --bits reads the ink bit and ignores the attributes instead. An image
is read as dark where every channel is under 128, over white where it is
transparent; an exact multiple of 256x192 (the x8 guide) is read by the
majority of each block.

Importing keeps a design as it is when its zone is unchanged; pieces.png and
the designs of board3d.json are rewritten and the kernel layout checks run on
the result.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import ula_3d_assets as u

SHEET_W, SHEET_H = 256, 192
ZONE_W, ZONE_H, ZONE_X0, ZONE_Y0, PER_ROW = 64, 80, 32, 16, 3
ANCHOR_X, ANCHOR_Y = 32, 56            # inside a zone
SCR_BYTES, ATTR = 6912, 0x78           # bright, white paper, black ink
NAMES = dict(zip(u.KINDS, ("peón", "caballo", "alfil", "torre", "dama", "rey")))
IMAGE_MAGIC = (b"\x89PNG", b"BM", b"GIF8")


def zone_origin(kind: str) -> tuple[int, int]:
    i = u.KINDS.index(kind)
    return ZONE_X0 + (i % PER_ROW) * ZONE_W, ZONE_Y0 + (i // PER_ROW) * ZONE_H


def draw(cores: dict) -> list[list[bool]]:
    """The sheet: True where a contrast pixel (ink) is."""
    dark = [[False] * SHEET_W for _ in range(SHEET_H)]
    for kind, c in cores.items():
        zx, zy = zone_origin(kind)
        x0, y0 = zx + ANCHOR_X + c["dx"], zy + ANCHOR_Y + c["dy"]
        assert zx < x0 and x0 + c["w"] < zx + ZONE_W, kind
        assert zy < y0 and y0 + c["h"] < zy + ZONE_H, kind
        for y, row in enumerate(c["rows"]):
            for x, v in enumerate(row):
                if v is False:
                    dark[y0 + y][x0 + x] = True
    return dark


# --- .scr -------------------------------------------------------------------------

def scr_addr(x: int, y: int) -> int:
    return ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | (x >> 3)


def to_scr(dark) -> bytes:
    scr = bytearray(SCR_BYTES)
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            if dark[y][x]:
                scr[scr_addr(x, y)] |= 0x80 >> (x & 7)
    scr[6144:] = bytes([ATTR]) * 768
    return bytes(scr)


def read_scr(data: bytes, bits: bool = False) -> tuple[list[list[bool]], list[str]]:
    if data[:8] == b"PLUS3DOS" and len(data) == SCR_BYTES + 128:
        data = data[128:]
    if len(data) != SCR_BYTES:
        raise SystemExit(f"{len(data)} bytes, expected a {SCR_BYTES}-byte screen")
    notes = []
    odd = sum(a != ATTR for a in data[6144:])
    if odd:
        notes.append(f"{odd} cells with another attribute "
                     + ("ignored (--bits)" if bits else "read by the colour they show"))
    dark = [[False] * SHEET_W for _ in range(SHEET_H)]
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            ink = bool(data[scr_addr(x, y)] & (0x80 >> (x & 7)))
            if bits:
                dark[y][x] = ink
            else:
                a = data[6144 + (y // 8) * 32 + x // 8]
                colour = a & 7 if ink else (a >> 3) & 7
                dark[y][x] = colour < 4          # black, blue, red, magenta
    return dark, notes


def read_image(path: Path) -> tuple[list[list[bool]], list[str]]:
    img = Image.open(path).convert("RGBA")
    flat = Image.new("RGBA", img.size, (255, 255, 255, 255))
    flat.alpha_composite(img)
    rgb = flat.convert("RGB")
    w, h = rgb.size
    k = w // SHEET_W
    if k < 1 or (w, h) != (SHEET_W * k, SHEET_H * k):
        raise SystemExit(f"{path}: {w}x{h}, expected {SHEET_W}x{SHEET_H} or an exact multiple")
    px = rgb.load()
    dark, unsure = [], 0
    for y in range(SHEET_H):
        row = []
        for x in range(SHEET_W):
            n = sum(max(px[x * k + i, y * k + j]) < 128 for j in range(k) for i in range(k))
            unsure += k > 1 and k * k // 4 < n < 3 * k * k // 4
            row.append(2 * n >= k * k)
        dark.append(row)
    notes = [f"read at x{k}, {unsure} blocks neither dark nor light"] if k > 1 else []
    return dark, notes


def read_sheet(path: Path, bits: bool = False):
    data = path.read_bytes()
    if data.startswith(IMAGE_MAGIC):
        return read_image(path)
    return read_scr(data, bits)


# --- import -----------------------------------------------------------------------

def outside(free) -> set[tuple[int, int]]:
    """Free pixels 4-connected to the edge of the zone."""
    h, w = len(free), len(free[0])
    seen = set()
    stack = [(y, x) for y in range(h) for x in (0, w - 1)] + [(y, x) for x in range(w) for y in (0, h - 1)]
    while stack:
        y, x = stack.pop()
        if not (0 <= y < h and 0 <= x < w) or (y, x) in seen or not free[y][x]:
            continue
        seen.add((y, x))
        stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
    return seen


def core_from_zone(kind: str, dark) -> dict:
    zx, zy = zone_origin(kind)
    t = [row[zx:zx + ZONE_W] for row in dark[zy:zy + ZONE_H]]
    if not any(any(r) for r in t):
        raise SystemExit(f"{kind}: empty zone")
    if any(t[0]) or any(t[-1]) or any(r[0] or r[-1] for r in t):
        raise SystemExit(f"{kind}: the drawing touches the edge of its zone")
    out = outside([[not v for v in r] for r in t])
    g = [[False if t[y][x] else (None if (y, x) in out else True) for x in range(ZONE_W)]
         for y in range(ZONE_H)]
    ys = [y for y in range(ZONE_H) if any(v is not None for v in g[y])]
    xs = [x for x in range(ZONE_W) if any(g[y][x] is not None for y in range(ZONE_H))]
    y0, y1, x0, x1 = ys[0], ys[-1] + 1, xs[0], xs[-1] + 1
    if x1 - x0 > u.MAX_SPRITE_W:
        raise SystemExit(f"{kind}: {x1 - x0} px wide, at most {u.MAX_SPRITE_W}")
    return dict(dx=x0 - ANCHOR_X, dy=y0 - ANCHOR_Y, w=x1 - x0, h=y1 - y0,
                rows=[r[x0:x1] for r in g[y0:y1]])


def isometric_art():
    """Load the six ULA designs directly from the editable isometric Spectrum screen."""
    dark, _ = read_sheet(u.SOURCE / "isometrico-v2.scr")
    return u.Art(cores={kind: core_from_zone(kind, dark) for kind in u.KINDS})


def escultura_art():
    """Load the approved Escultura designs without modifying their source screen."""
    dark, _ = read_sheet(u.SOURCE / "escultura-v2.scr")
    return u.Art(cores={kind: core_from_zone(kind, dark) for kind in u.KINDS})


def write_cores(cores: dict, source: Path) -> None:
    kinds = list(u.KINDS)
    width = sum(cores[k]["w"] for k in kinds) + len(kinds) - 1
    sheet = Image.new("LA", (width, max(cores[k]["h"] for k in kinds)), (0, 0))
    entries, x = [], 0
    for k in kinds:
        c = cores[k]
        for yy, row in enumerate(c["rows"]):
            for xx, v in enumerate(row):
                if v is not None:
                    sheet.putpixel((x + xx, yy), (255 if v else 0, 255))
        entries.append(dict(piece=k, x=x, w=c["w"], h=c["h"], dx=c["dx"], dy=c["dy"]))
        x += c["w"] + 1
    sheet.save(source / "pieces.png", optimize=True)
    meta = json.loads((source / "board3d.json").read_text())
    meta["designs"] = entries
    u.write_meta(source, meta)


def import_sheet(path: Path, source: Path = u.SOURCE, bits: bool = False) -> list[str]:
    art = u.Art(source)
    dark, notes = read_sheet(path, bits)
    inside = set()
    for kind in u.KINDS:
        zx, zy = zone_origin(kind)
        inside |= {(y, x) for y in range(zy, zy + ZONE_H) for x in range(zx, zx + ZONE_W)}
    stray = sum(dark[y][x] for y in range(SHEET_H) for x in range(SHEET_W) if (y, x) not in inside)
    if stray:
        notes.append(f"{stray} dark pixels outside the zones (ignored)")
    cores, changed = {}, False
    for kind in u.KINDS:
        old = art.cores[kind]
        new = core_from_zone(kind, dark)
        if all(new[k] == old[k] for k in ("dx", "dy", "w", "h", "rows")):
            cores[kind] = old
            continue
        changed = True
        body = lambda c: sum(v is True for r in c["rows"] for v in r)
        notes.append(f"{kind}: changed, {old['w']}x{old['h']} -> {new['w']}x{new['h']}, "
                     f"body {body(old)} -> {body(new)} px, data {12 * (new['h'] - old['h']):+d} B")
        if 2 * body(new) < body(old):
            notes.append(f"{kind}: the body shrank by half; is the contour open?")
        cores[kind] = new
    if changed:
        write_cores(cores, source)
        u.Art(source)                       # the kernel layout checks
    return notes


# --- guide ------------------------------------------------------------------------

def _font(size: int):
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def guide(dark, cores: dict, zoom: int = 8) -> Image.Image:
    """Enlarged sheet for reference: pixel grid, zones, anchor and support line."""
    img = Image.new("RGB", (SHEET_W, SHEET_H), (255, 255, 255))
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            if dark[y][x]:
                img.putpixel((x, y), (0, 0, 0))
    big = img.resize((SHEET_W * zoom, SHEET_H * zoom), Image.Resampling.NEAREST)
    d = ImageDraw.Draw(big)
    for x in range(0, SHEET_W * zoom, zoom):
        d.line([(x, 0), (x, SHEET_H * zoom)], fill=(200, 200, 200))
    for y in range(0, SHEET_H * zoom, zoom):
        d.line([(0, y), (SHEET_W * zoom, y)], fill=(200, 200, 200))
    font = _font(3 * zoom)
    for kind in u.KINDS:
        zx, zy = zone_origin(kind)
        d.rectangle([zx * zoom, zy * zoom, (zx + ZONE_W) * zoom - 1, (zy + ZONE_H) * zoom - 1],
                    outline=(230, 40, 40), width=3)
        d.text((zx * zoom + 8, zy * zoom + 6), NAMES[kind], fill=(230, 40, 40), font=font)
        c = cores[kind]
        base = (zy + ANCHOR_Y + c["dy"] + c["h"]) * zoom      # under the lowest row
        d.line([(zx * zoom, base), ((zx + ZONE_W) * zoom - 1, base)], fill=(60, 140, 255), width=3)
        ax, ay = (zx + ANCHOR_X) * zoom, (zy + ANCHOR_Y) * zoom + zoom // 2
        d.line([(ax, ay - 3 * zoom), (ax, ay + 3 * zoom)], fill=(60, 140, 255), width=3)
    return big


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("sheet", type=Path)
    e.add_argument("--zoom", type=Path, help="also write an enlarged guide")
    i = sub.add_parser("import")
    i.add_argument("sheet", type=Path)
    i.add_argument("--bits", action="store_true", help=".scr: read the ink bit, not the colour")
    p.add_argument("--source", type=Path, default=u.SOURCE)
    args = p.parse_args()
    if args.cmd == "export":
        cores = u.Art(args.source).cores
        dark = draw(cores)
        if args.sheet.suffix.lower() == ".scr":
            args.sheet.write_bytes(to_scr(dark))
        else:
            Image.frombytes("1", (SHEET_W, SHEET_H), bytes(
                sum(0x80 >> b for b in range(8) if not dark[y][x + b])
                for y in range(SHEET_H) for x in range(0, SHEET_W, 8))).save(args.sheet)
        if args.zoom:
            guide(dark, cores).save(args.zoom)
    else:
        for line in import_sheet(args.sheet, args.source, args.bits):
            print(line)


if __name__ == "__main__":
    main()
