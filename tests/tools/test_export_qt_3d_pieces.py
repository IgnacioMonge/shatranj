#!/usr/bin/env python3
"""The desktop 3D piece meshes in assets/pc-client/piece_sets/<set>/3d.json
match the Next models and qt_3d_piece_sets.py, every desktop set has one, and
all of them, imported ones included, are well formed.
"""

from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import export_qt_3d_pieces as E  # noqa: E402


class ExportQt3dPiecesTest(unittest.TestCase):
    def test_exports_are_current(self):
        for name in E.SETS:
            path = E.SETS_DIR / name / "3d.json"
            self.assertEqual(path.read_text(encoding="utf-8"), E.render(name), path)

    def test_every_desktop_set_has_meshes(self):
        sets = sorted(p.name for p in E.SETS_DIR.iterdir() if p.is_dir())
        self.assertEqual(sorted([*E.SETS, *E.IMPORTED]), sets)

    def test_meshes_are_well_formed(self):
        for name in [*E.SETS, *E.IMPORTED]:
            data = json.loads((E.SETS_DIR / name / "3d.json").read_text(encoding="utf-8"))
            for kind in "PNBRQK":
                mesh = data["pieces"][kind]
                count = len(mesh["vertices"])
                self.assertTrue(mesh["faces"], (name, kind))
                for face in mesh["faces"]:
                    self.assertGreaterEqual(len(face), 3, (name, kind))
                    self.assertTrue(all(0 <= i < count for i in face), (name, kind))
                for face, scale in mesh["dim"]:
                    self.assertTrue(0 <= face < len(mesh["faces"]) and 0 < scale < 1)
                # Pieces stand on the floor, within their square.
                self.assertAlmostEqual(min(v[2] for v in mesh["vertices"]), 0, places=3)
                self.assertLess(max(v[2] for v in mesh["vertices"]), 1.6, (name, kind))
                self.assertLess(max(abs(v[0]) for v in mesh["vertices"]), 0.5, (name, kind))


if __name__ == "__main__":
    unittest.main()
