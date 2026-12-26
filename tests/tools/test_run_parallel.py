#!/usr/bin/env python3
"""Check that run_parallel.py reruns a script when an input changes, only then,
and that the worktrees of a checkout share what passed."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROBE = """
import subprocess, sys, tempfile
assert open("data.txt").read() == "good"
with tempfile.TemporaryDirectory() as directory:
    subprocess.run(["gcc", "-fsyntax-only", "-Isrc", "probe.c"], check=True)
"""
SKIPS = """
import unittest
class Probe(unittest.TestCase):
    @unittest.skip("no tool")
    def test(self): pass
unittest.main()
"""


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="run-parallel-") as directory:
        root = Path(directory) / "main"
        tools = root / "tests/tools"
        shutil.copytree(HERE / "trace_inputs", tools / "trace_inputs")
        shutil.copy(HERE / "run_parallel.py", tools)
        for folder in ("src", "temp"):
            (root / folder).mkdir()
        files = {
            "probe.py": PROBE,
            "skips.py": SKIPS,
            "data.txt": "good",
            "other.txt": "",
            "probe.c": '#include "outer.h"\n',
            "src/outer.h": '#include "inner.h"\n',
            "src/inner.h": "",
        }
        for name, text in files.items():
            (root / name).write_text(text)
        # Inputs in the temporary directory are not tracked: give it another one.
        env = {**os.environ, "TEMP": str(root / "temp"), "TMP": str(root / "temp"),
               "TMPDIR": str(root / "temp"), "ZCCCFG": str(root / "src")}

        def verdict(root: Path = root, script: str = "probe.py", **extra: str) -> str:
            result = subprocess.run(
                [sys.executable, str(root / "tests/tools/run_parallel.py"), script],
                env=env | extra, capture_output=True, text=True, check=False,
            )
            assert (result.returncode != 0) == ("[FAIL]" in result.stdout), result
            return next(word for word in ("[FAIL]", "already", "[OK]")
                        if word in result.stdout)

        assert verdict() == "[OK]"
        assert verdict() == "already"
        for name in ("probe.py", "data.txt", "probe.c", "src/outer.h", "src/inner.h"):
            path = root / name
            kept = path.read_text()
            path.write_text("#error changed\n1/0\n")
            assert verdict() == "[FAIL]", f"{name}: change not noticed"
            assert verdict() == "[FAIL]", f"{name}: failure remembered as a pass"
            path.write_text(kept)
            assert verdict() == "already", f"{name}: earlier pass forgotten"
        (root / "other.txt").write_text("changed")
        assert verdict() == "already"
        (root / "inner.h").write_text("#error shadows src/inner.h\n")
        assert verdict() == "[OK]", "a file the search path now finds went unnoticed"

        assert verdict(script="skips.py") == "[OK]"
        assert verdict(script="skips.py") == "[OK]", "a skipped test counted as passed"

        assert verdict(ZCCCFG=str(root / "temp/../src")) == "already", "same directory"
        assert verdict(ZCCCFG=str(root / "temp")) == "[OK]", "another z88dk"

        worktree = Path(directory) / "worktree"
        shutil.copytree(root, worktree, ignore=shutil.ignore_patterns("build", "temp"))
        (worktree / ".git").write_text(f"gitdir: {root / '.git/worktrees/worktree'}\n")
        assert verdict(worktree) == "already", "the worktree repeats what main passed"
        (worktree / "data.txt").write_text("bad")
        assert verdict(worktree) == "[FAIL]", "main's pass hides a change in the worktree"
        assert verdict() == "already", "the worktree's failure reached main"
        (worktree / "data.txt").write_text("good")
        (worktree / "src/inner.h").write_text("int added;\n")
        assert verdict(worktree) == "[OK]"
        assert verdict() == "already", "the worktree's pass evicted main's"
        assert not (worktree / "build").exists()
    print("[OK] run_parallel: reruns on each changed input, skips otherwise, shares passes")


if __name__ == "__main__":
    main()
