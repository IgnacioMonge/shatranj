#!/usr/bin/env python3
"""Run test scripts concurrently, one worker per logical CPU.

`make test` and `make c2asm-test` use it. Every script owns its temporary
directory, and a script's output is printed only if it fails.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor


def run(script: str) -> tuple[str, subprocess.CompletedProcess[str], float]:
    start = time.perf_counter()
    result = subprocess.run(
        [sys.executable, script],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    return script, result, time.perf_counter() - start


def main(scripts: list[str]) -> int:
    failed = 0
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for script, result, seconds in pool.map(run, scripts):
            verdict = "OK" if result.returncode == 0 else "FAIL"
            print(f"[{verdict}] {script} ({seconds:.0f} s)", flush=True)
            if result.returncode != 0:
                failed += 1
                print(result.stdout + result.stderr, flush=True)
    if failed:
        print(f"[ERR] {failed} of {len(scripts)} scripts failed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
