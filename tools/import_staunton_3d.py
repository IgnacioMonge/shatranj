"""Import the Staunton 3D pieces as the Qt client's MERIDA 3D meshes.

Source: https://github.com/clarkerubber/Staunton-Pieces (MIT, see
licenses/Staunton-Pieces-MIT.txt), folder Source/Staunton: Pawn.STL, Rook.STL,
Knight.STL, Bishop.STL, Queen.STL and King.STL. The STLs carry tens of
thousands of triangles each; quadric edge collapse (Garland and Heckbert)
brings them to a few thousand, which the software renderer in
src/pc/client/board3d.cpp draws at interactive speed.

    python tools/import_staunton_3d.py DIR_WITH_STLS

writes assets/pc-client/piece_sets/merida/3d.json. The STLs are not kept in
the repository; this tool records how the committed meshes were made.
"""

import argparse
import heapq
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "pc-client" / "piece_sets" / "merida" / "3d.json"

# Kind, file, triangles kept.
PIECES = [
    ("P", "Pawn", 900),
    ("N", "Knight", 2600),
    ("B", "Bishop", 1400),
    ("R", "Rook", 1400),
    ("Q", "Queen", 2000),
    ("K", "King", 1600),
]
SCALE = 0.02  # board units per millimetre: the king stands 1.56 squares tall
STL_RECORD = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])


def read_stl(path):
    """Welded vertices and triangles of a binary STL."""
    raw = path.read_bytes()
    count = int(np.frombuffer(raw, "<u4", 1, 80)[0])
    corners = (
        np.frombuffer(raw, STL_RECORD, count, 84)["v"].reshape(-1, 3).astype(float)
    )
    vertices, index = np.unique(np.round(corners, 4), axis=0, return_inverse=True)
    faces = index.reshape(-1, 3)
    faces = faces[
        (faces[:, 0] != faces[:, 1])
        & (faces[:, 1] != faces[:, 2])
        & (faces[:, 0] != faces[:, 2])
    ]
    return vertices, faces


def place(vertices):
    """STL millimetres, y up, to board units, z up, centred on the base, the
    knight's head towards -x like the Next's knights."""
    base = vertices[vertices[:, 1] < vertices[:, 1].min() + 3]
    centre = (base.min(0) + base.max(0)) / 2
    v = vertices - [centre[0], vertices[:, 1].min(), centre[2]]
    # (x, y, z) -> (z, x, y): a rotation, so the windings stay outward.
    return np.stack([v[:, 2], v[:, 0], v[:, 1]], axis=1) * SCALE


def plane_quadrics(vertices, faces):
    a, b, c = (vertices[faces[:, i]] for i in range(3))
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1)
    n = n / np.maximum(area, 1e-12)[:, None]
    p = np.concatenate([n, -np.einsum("ij,ij->i", n, a)[:, None]], axis=1)
    # Weighted by area, so slivers do not steer the collapse.
    return np.einsum("i,ij,ik->ijk", area, p, p)


def simplify(vertices, faces, target):
    """Collapses the cheapest edges until `target` triangles remain."""
    vertices = vertices.copy()
    quadric = np.zeros((len(vertices), 4, 4))
    np.add.at(quadric, faces[:, 0], plane_quadrics(vertices, faces))
    np.add.at(quadric, faces[:, 1], plane_quadrics(vertices, faces))
    np.add.at(quadric, faces[:, 2], plane_quadrics(vertices, faces))
    face_list = [list(f) for f in faces]
    alive = [True] * len(face_list)
    around = [set() for _ in vertices]
    for f, (a, b, c) in enumerate(face_list):
        around[a].add(f)
        around[b].add(f)
        around[c].add(f)
    stamp = [0] * len(vertices)

    def cost(a, b):
        q = quadric[a] + quadric[b]
        m = q.copy()
        m[3] = [0, 0, 0, 1]
        candidates = [vertices[a], vertices[b], (vertices[a] + vertices[b]) / 2]
        if abs(np.linalg.det(m)) > 1e-12:
            candidates.insert(0, np.linalg.solve(m, [0, 0, 0, 1])[:3])
        best = None
        for point in candidates:
            h = np.append(point, 1)
            e = float(h @ q @ h)
            if best is None or e < best[0]:
                best = (e, point)
        return best

    heap = []

    def push(a, b):
        if a > b:
            a, b = b, a
        e, point = cost(a, b)
        heapq.heappush(heap, (e, a, b, stamp[a], stamp[b], tuple(point)))

    edges = set()
    for a, b, c in faces:
        for x, y in ((a, b), (b, c), (c, a)):
            edges.add((min(x, y), max(x, y)))
    for a, b in edges:
        push(a, b)

    def normal(points):
        return np.cross(points[1] - points[0], points[2] - points[0])

    count = len(face_list)
    while count > target and heap:
        _, a, b, sa, sb, point = heapq.heappop(heap)
        if stamp[a] != sa or stamp[b] != sb:
            continue
        point = np.array(point)
        shared = around[a] & around[b]
        if not shared:
            continue
        # Keep the surface a manifold: the two ends share exactly two neighbours.
        ring_a = {v for f in around[a] for v in face_list[f]} - {a}
        ring_b = {v for f in around[b] for v in face_list[f]} - {b}
        if len(ring_a & ring_b) != 2:
            continue
        # Refuse collapses that flip a surviving triangle.
        flips = False
        for f in (around[a] | around[b]) - shared:
            old = [vertices[v] for v in face_list[f]]
            new = [point if v in (a, b) else vertices[v] for v in face_list[f]]
            n0, n1 = normal(old), normal(new)
            if np.dot(n0, n1) <= 0.2 * np.linalg.norm(n0) * np.linalg.norm(n1):
                flips = True
                break
        if flips:
            continue
        for f in shared:
            alive[f] = False
            for v in face_list[f]:
                around[v].discard(f)
            count -= 1
        for f in around[b]:
            face_list[f] = [a if v == b else v for v in face_list[f]]
            around[a].add(f)
        around[b] = set()
        vertices[a] = point
        quadric[a] += quadric[b]
        stamp[a] += 1
        stamp[b] += 1
        for v in {v for f in around[a] for v in face_list[f]} - {a}:
            push(a, v)

    kept = [face_list[f] for f in range(len(face_list)) if alive[f]]
    used = sorted({v for f in kept for v in f})
    remap = {v: i for i, v in enumerate(used)}
    return vertices[used], [[remap[v] for v in f] for f in kept]


def mesh(stl_dir, name, target):
    vertices, faces = read_stl(stl_dir / f"{name}.STL")
    vertices, faces = simplify(place(vertices), faces, target)
    return {
        "vertices": [[round(float(c), 4) for c in v] for v in vertices],
        "faces": faces,
        "dim": [],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stl_dir", type=Path, help="folder with the six Staunton STLs")
    args = parser.parse_args()
    pieces = {}
    for kind, name, target in PIECES:
        pieces[kind] = mesh(args.stl_dir, name, target)
        print(f"{name}: {len(pieces[kind]['faces'])} triangles", file=sys.stderr)
    data = {
        "source": "tools/import_staunton_3d.py from clarkerubber/Staunton-Pieces (MIT)",
        "pieces": pieces,
    }
    OUTPUT.write_text(
        json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
