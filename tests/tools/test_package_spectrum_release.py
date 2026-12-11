#!/usr/bin/env python3
"""Check Spectrum release contents and preservation of earlier packages on failure."""

import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from package_spectrum_release import package_release  # noqa: E402


NOTICES = {
    "LICENSE", "THIRD_PARTY_NOTICES.md", "licenses/CC-BY-4.0.txt",
    "licenses/CC-BY-NC-SA-4.0.txt", "licenses/GPL-3.0.txt",
    "licenses/Qt-LGPL-3.0.txt", "licenses/LICENSE.lichess-AGPL-3.0.txt",
    "licenses/UartZX-MIT.txt",
}
TARGET_FILES = {
    "classic": {"SHATRANJ.tap", "SHATRANJ.OVL", "SHATRANJ.DAT"},
    "next": {"SHATRANJ.nex"},
    "spectranext": {"SHATRANJ.tap", "SHATRANJ.OVL", "SHATRANJ.DAT"},
}


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "project files"
        self.artifacts = self.root / "release"
        self.output = self.root / "packages" / "Shatranj-1.4-test.zip"
        self.sources = {}
        for name in NOTICES:
            relative = ("assets/lichess/" + Path(name).name
                        if name.endswith("LICENSE.lichess-AGPL-3.0.txt") else name)
            if name == "licenses/UartZX-MIT.txt":
                relative = "asm/vendor/uartzx/LICENSE"
            self.sources[name] = self.root / relative
        self.sources.update({name: self.artifacts / name
                             for name in TARGET_FILES["classic"] | TARGET_FILES["next"]})
        self.sources["licenses/extra.txt"] = self.root / "licenses" / "extra.txt"
        for name, path in self.sources.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"original bytes: {name}\r\n".encode("ascii"))

    def test_target_contents_and_notices_are_unmodified(self):
        for target, artifacts in TARGET_FILES.items():
            with self.subTest(target=target):
                package_release(target, self.artifacts, self.output, self.root)
                with zipfile.ZipFile(self.output) as archive:
                    expected = artifacts | NOTICES | {"licenses/extra.txt"}
                    self.assertEqual(set(archive.namelist()), expected)
                    self.assertEqual(len(archive.namelist()), len(expected))
                    self.assertIsNone(archive.testzip())
                    for name in expected:
                        self.assertEqual(archive.read(name), self.sources[name].read_bytes())
                self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_missing_required_input_preserves_previous_package(self):
        self.output.parent.mkdir()
        self.output.write_bytes(b"previous package")
        for target, inputs in TARGET_FILES.items():
            for name in inputs | NOTICES:
                with self.subTest(target=target, missing=name):
                    path = self.sources[name]
                    original = path.read_bytes()
                    path.unlink()
                    try:
                        with self.assertRaises(FileNotFoundError):
                            package_release(target, self.artifacts, self.output, self.root)
                        self.assertEqual(self.output.read_bytes(), b"previous package")
                        self.assertEqual(list(self.output.parent.iterdir()), [self.output])
                    finally:
                        path.write_bytes(original)

    def test_write_failure_leaves_no_partial_package(self):
        self.output.parent.mkdir()
        for existing in (False, True):
            with self.subTest(existing=existing):
                if existing:
                    self.output.write_bytes(b"previous package")
                with patch.object(zipfile.ZipFile, "write", side_effect=OSError("disk full")):
                    with self.assertRaisesRegex(OSError, "disk full"):
                        package_release("next", self.artifacts, self.output, self.root)
                self.assertEqual(list(self.output.parent.iterdir()),
                                 [self.output] if existing else [])
                if existing:
                    self.assertEqual(self.output.read_bytes(), b"previous package")

    def test_cli_packages_existing_artifacts(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools/package_spectrum_release.py"),
             "--target", "next", "--artifacts-dir", str(self.artifacts),
             "--output", str(self.output)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        with zipfile.ZipFile(self.output) as archive:
            self.assertTrue(NOTICES | TARGET_FILES["next"] <= set(archive.namelist()))


if __name__ == "__main__":
    unittest.main()
