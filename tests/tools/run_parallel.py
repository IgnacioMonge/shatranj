#!/usr/bin/env python3
"""Run test scripts concurrently, one worker per logical CPU, and skip those
whose inputs have not changed since they last passed.

Each argument is a script, or a quoted script with its arguments. Every script
owns its temporary directory, and its output is printed only if it fails.

trace_inputs/sitecustomize.py logs what each run read. A pass stores the
content hash of those inputs in build/test-passes of the main checkout, which
its worktrees share; delete that directory to run everything. A script that
writes outside its temporary directory, starts a program whose inputs are
unknown, or skips a unittest, always runs.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEPT = 8  # Passes remembered per script, so that branches do not evict each other.
TRACE = Path(__file__).resolve().parent / "trace_inputs"
BEGAN = time.time()
ZCCCFG = os.environ.get("ZCCCFG")
# What the scripts read without opening a file: their switches, and whether the
# SpectraNext driver they look for is there. C:/z88dk is a junction, so one
# z88dk has two names.
SETTINGS = [
    sys.version,
    os.environ.get("SPXN_DIR"),
    ZCCCFG and os.path.normcase(os.path.realpath(ZCCCFG)),
    os.environ.get("C2ASM_MUTANTS_ON"),
    Path(os.environ.get("SPXN_DIR") or "C:/dev/SpectraNext/driver", "spxn.h").is_file(),
]


def main_checkout() -> Path:
    """In a worktree, .git is a file that names <main>/.git/worktrees/<name>."""
    link = ROOT / ".git"
    if link.is_file():
        gitdir = (ROOT / link.read_text(encoding="utf-8").partition(":")[2].strip()).resolve()
        if gitdir.parent.name == "worktrees":
            return gitdir.parents[2]
    return ROOT


STAMPS = main_checkout() / "build/test-passes"


@functools.cache
def digest(kind: str, name: str) -> str | None:
    """Content hash of an input; None if it does not exist."""
    path = shutil.which(name) if kind == "tool" else ROOT / name
    try:
        if kind == "dir":
            data = "\n".join(sorted(set(os.listdir(path)) - {"__pycache__"})).encode()
        else:
            data = Path(path).read_bytes()
    except (OSError, TypeError):
        return None
    return hashlib.sha256(data).hexdigest()


def stamp_path(command: str) -> Path:
    return STAMPS / (re.sub(r"\W+", "_", command) + ".json")


def load(command: str) -> list[dict]:
    """The stamps of the last passes, newest first."""
    try:
        stamps = json.loads(stamp_path(command).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return stamps if isinstance(stamps, list) else []


def fresh(stamp: dict) -> bool:
    return stamp.get("settings") == SETTINGS and all(
        digest(kind, name) == known for kind, name, known in stamp["inputs"]
    )


def store(command: str, log: Path, seconds: float) -> None:
    inputs = []
    for line in sorted(set(log.read_text(encoding="utf-8").splitlines())):
        kind, name = line.split("\t", 1)
        if kind == "deny":
            return
        if kind != "tool":
            path = Path(name)
            # Edited since: the script may have read another text.
            if kind == "file" and path.exists() and path.stat().st_mtime > BEGAN:
                return
            if path.is_relative_to(ROOT):  # Stamps stay valid in another worktree.
                name = path.relative_to(ROOT).as_posix()
        inputs.append((kind, name, digest(kind, name)))
    stamp = {"settings": SETTINGS, "seconds": seconds, "inputs": inputs}
    path = stamp_path(command)
    new = path.with_suffix(f".{os.getpid()}")
    # Another worktree may be using the file: a lost stamp only costs a rerun.
    with contextlib.suppress(OSError):
        STAMPS.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps([stamp, *load(command)][:KEPT]), encoding="utf-8")
        new.replace(path)
    new.unlink(missing_ok=True)


def run(command: str) -> tuple[str, subprocess.CompletedProcess[str], float]:
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="inputs_") as directory:
        log = Path(directory) / "log"
        log.touch()
        search = [str(TRACE), os.environ.get("PYTHONPATH")]
        result = subprocess.run(
            [sys.executable, *shlex.split(command)],
            cwd=ROOT,
            env={
                **os.environ,
                "TEST_INPUT_LOG": str(log),
                "PYTHONPATH": os.pathsep.join(filter(None, search)),
            },
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        seconds = time.time() - started
        # A skip may depend on something untraced, such as a tool missing in PATH.
        if result.returncode == 0 and "skipped=" not in result.stdout + result.stderr:
            store(command, log, seconds)
    return command, result, seconds


def main(commands: list[str]) -> int:
    stamps = {command: load(command) for command in commands}
    stale = [command for command in commands if not any(map(fresh, stamps[command]))]
    # The slowest first, so none is left running alone at the end.
    stale.sort(key=lambda command: -stamps[command][0]["seconds"] if stamps[command] else -1e9)
    failed = 0
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for done in as_completed([pool.submit(run, command) for command in stale]):
            command, result, seconds = done.result()
            verdict = "OK" if result.returncode == 0 else "FAIL"
            print(f"[{verdict}] {command} ({seconds:.0f} s)", flush=True)
            if result.returncode != 0:
                failed += 1
                print(result.stdout + result.stderr, flush=True)
    if len(stale) < len(commands):
        print(
            f"[OK] {len(commands) - len(stale)} of {len(commands)} scripts "
            "already passed with these inputs"
        )
    if failed:
        print(f"[ERR] {failed} of {len(commands)} scripts failed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
