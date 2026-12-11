"""Export the 3D piece meshes of the Qt client's 3D board.

The Next renders CALIF, MPCHESS and TOTOY from meshes defined in
next_3d_art.py and next_3d_piece_sets.py; qt_3d_piece_sets.py models gioco
and kiwen-suwi with the same helpers. This writes each set's geometry to
assets/pc-client/piece_sets/<set>/3d.json, which src/pc/client/board3d.cpp
renders. merida's 3d.json comes from tools/import_staunton_3d.py instead.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import next_3d_art  # noqa: E402
import next_3d_piece_sets  # noqa: E402
import qt_3d_piece_sets  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SETS_DIR = ROOT / "assets" / "pc-client" / "piece_sets"

# Sets whose 3d.json another tool writes from outside sources.
IMPORTED = {"merida": "tools/import_staunton_3d.py"}

SETS = {
    "california": lambda kind: next_3d_art.MESHES[kind],
    "mpchess": next_3d_piece_sets.mpchess,
    "totoy": next_3d_piece_sets.totoy,
    "gioco": qt_3d_piece_sets.gioco,
    "kiwen-suwi": qt_3d_piece_sets.kiwen_suwi,
}


def mesh_json(faces):
    """Indexed mesh: shared vertices, faces as vertex indices, and the
    [face, light scale] of faces drawn darker (the knights' eyes)."""
    vertices = []
    index = {}
    out = []
    dim = []
    for item in faces:
        face, scale = item if isinstance(item, tuple) else (item, 1)
        ids = []
        for point in face:
            key = tuple(round(c, 4) for c in point)
            if key not in index:
                index[key] = len(vertices)
                vertices.append(list(key))
            ids.append(index[key])
        if scale != 1:
            dim.append([len(out), round(scale, 4)])
        out.append(ids)
    return {"vertices": vertices, "faces": out, "dim": dim}


def render(name):
    data = {
        "source": "tools/export_qt_3d_pieces.py",
        "pieces": {kind: mesh_json(SETS[name](kind)) for kind in "PNBRQK"},
    }
    return json.dumps(data, separators=(",", ":")) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if a committed export differs instead of writing it",
    )
    args = parser.parse_args()
    stale = []
    for name in SETS:
        path = SETS_DIR / name / "3d.json"
        text = render(name)
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    if stale:
        print("stale Qt 3D piece exports:", *stale, sep="\n  ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
