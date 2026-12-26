#!/usr/bin/env python3
"""Build the Staunton interchange sheet for the Classic/SpectraNext ULA board."""

import argparse
from collections import defaultdict
from pathlib import Path

from PIL import Image

from next_3d_art import normal, unit
from ula_3d_engraving import sprite
from ula_3d_staunton import staunton


ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "assets/spectrum/board3d_sets/staunton.png"
KINDS = "PNBRQK"


def native_sheet():
    # ula_3d_sheet PNG interchange. The foot anchor in each 42×48 cell is
    # (20,36); the lowest moulding extends towards the viewer from the anchor.
    sheet = Image.new("RGBA", (256, 192))
    for col, kind in enumerate(KINDS):
        for row in range(4):
            near = row >= 2
            tile = sprite(kind, near, white=row % 2 == 0)
            w, h = tile.size
            if not (0 < w <= 16 and 0 < h <= (25 if near else 22)):
                raise ValueError(f"{kind} at row {row}: sprite is {w}×{h}")
            x = 2 + col * 42 + 20 - w // 2
            y = row * 48 + 36 + (4 if near else 3) - h + 1
            sheet.paste(tile, (x, y))
    return sheet


def mesh_faces(kind):
    """Indexed OBJ corners with smooth turning and sharp carved edges."""
    faces, adjacent = [], defaultdict(list)
    for item in staunton(kind):
        face, finish = item if isinstance(item, tuple) else (item, 1)
        vertices = list(dict.fromkeys(tuple(round(x, 6) for x in pt) for pt in face))
        if len(vertices) < 3:
            continue
        n = normal(vertices)
        if n == (0, 0, 0):
            continue
        for pt in vertices:
            adjacent[pt].append(n)
        faces.append((vertices, n, finish))
    for vertices, n, finish in faces:
        corners = []
        for pt in vertices:
            smooth = [a for a in adjacent[pt] if sum(x*y for x, y in zip(n, a)) > .88]
            shade = unit(tuple(map(sum, zip(*smooth))))
            corners.append((pt, tuple(round(x, 6) for x in shade)))
        yield corners, finish


def write_obj(path):
    vertices, normals, objects = {}, {}, []
    for col, kind in enumerate(KINDS):
        objects.append(f"o Staunton_{kind}")
        material = None
        for corners, finish in mesh_faces(kind):
            name = "carving" if finish < .5 else "boxwood"
            if material != name:
                objects.append(f"usemtl {name}")
                material = name
            indices = []
            for (x, y, z), n in corners:
                v = vertices.setdefault((x + col, y, z), len(vertices) + 1)
                vn = normals.setdefault(n, len(normals) + 1)
                indices.append(f"{v}//{vn}")
            objects.append("f " + " ".join(indices))
    path.parent.mkdir(parents=True, exist_ok=True)
    mtl = path.with_suffix(".mtl")
    mtl.write_text("newmtl boxwood\nKd 0.73 0.54 0.32\nKs 0.23 0.22 0.19\nNs 48\n\n"
                   "newmtl carving\nKd 0.17 0.10 0.055\nKs 0.09 0.08 0.06\nNs 32\n",
                   encoding="ascii")
    lines = ["# Shatranj Staunton. Z up; each foot rests on z=0.", f"mtllib {mtl.name}"]
    lines.extend("v %.6f %.6f %.6f" % p for p in vertices)
    lines.extend("vn %.6f %.6f %.6f" % n for n in normals)
    path.write_text("\n".join(lines + objects) + "\n", encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sheet", type=Path, default=SHEET)
    parser.add_argument("--obj", type=Path, help="also write the six editable meshes and their materials")
    args = parser.parse_args()
    args.sheet.parent.mkdir(parents=True, exist_ok=True)
    native_sheet().save(args.sheet, optimize=True)
    if args.obj:
        write_obj(args.obj)


if __name__ == "__main__":
    main()
