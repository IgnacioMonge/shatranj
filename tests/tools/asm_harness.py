"""Assemble Z80 vectors and run them in z88dk's emulator, for the test scripts.

Most scripts read this file, so an edit here makes all of them run again. Keep
vectors and fixtures in the script that uses them.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))


@functools.cache  # shutil.which walks PATH: 9 ms per emulator run against its 20 ms.
def required_tool(name: str) -> str:
    path = shutil.which(name)
    assert path is not None, f"{name} is required"
    return path


def symbol_address(map_text: str, symbol: str) -> int:
    match = re.search(
        rf"^{re.escape(symbol)}\s*=\s*\$([0-9A-Fa-f]+)\b",
        map_text,
        re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"missing {symbol} in z80asm map")
    return int(match.group(1), 16)


def assemble_vector(
    assembler: str,
    harness: Path,
    sources: list[Path],
    binary: Path,
    defines: list[str] | None = None,
) -> str:
    from gen_ui_layout import layout_asm
    from roller_z80asm import adapt

    (binary.parent / "roller_z80.inc").write_text(
        adapt((ROOT / "asm/vendor/roller/roller.inc").read_text()), encoding="ascii"
    )
    family = "next" if "NETCHESSZX_NEXT" in (defines or []) else "zx"
    (binary.parent / "ui_layout.inc").write_text(
        layout_asm(ROOT / f"src/spectrum/ui/layout_{family}.h"), encoding="ascii"
    )
    result = subprocess.run(
        [
            assembler,
            *(f"-D{name}" for name in (defines or [])),
            "-b",
            "-m",
            "-r=32768",
            f"-I={ROOT}",
            "-O=.",
            f"-o={binary.name}",
            str(harness),
            *(str(source) for source in sources),
        ],
        cwd=binary.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return binary.with_suffix(".map").read_text(encoding="utf-8")


def z88dk_sources(assembler: str, directory: str, names: tuple[str, ...]) -> list[Path]:
    """z88dk library sources: the installed libsrc/<directory>, else the copies
    kept in tests/spectrum/z88dk for installs without libsrc (the CI image)."""
    installed = Path(assembler).resolve().parents[1] / "libsrc" / directory
    if all((installed / name).is_file() for name in names):
        return [installed / name for name in names]
    return [ROOT / "tests/spectrum/z88dk" / name for name in names]


def sdcc_ix_helpers(assembler: str) -> list[Path]:
    """z88dk's IX frame helpers, with their real ABI."""
    return z88dk_sources(
        assembler, "l/sdcc", ("___sdcc_enter_ix.asm", "____sdcc_4_push_hlix.asm")
    )


def execute_vector(
    emulator: str,
    binary: Path,
    map_text: str,
    counter: int = 2000,
    cpu: str = "z80",
    timeout: float | None = None,
) -> tuple[int, str, int, int, bytes]:
    start = symbol_address(map_text, "test_start")
    done = symbol_address(map_text, "test_done")
    result_addr = symbol_address(map_text, "test_result")
    image = binary.read_bytes()
    assert image[result_addr - 0x8000] == 0xFF, (
        "test_result is not initialized at its mapped binary address"
    )
    memory = binary.with_suffix(".ram")
    run = subprocess.run(
        [
            emulator,
            f"-m{cpu}",
            "-l",
            "0x8000",
            "-pc",
            f"{start:04x}",
            "-end",
            f"{done:04x}",
            "-counter",
            str(counter),
            "-output",
            str(memory),
            str(binary),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
        timeout=timeout,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    ram = memory.read_bytes()
    assert len(ram) >= 65536, (
        "z88dk-ticks did not emit a full RAM image: "
        f"{len(ram)} bytes\n{run.stdout}{run.stderr}"
    )
    final_pc = int.from_bytes(ram[0x10006:0x10008], "little")
    return (
        ram[result_addr],
        run.stdout.strip(),
        final_pc,
        ram[0x10001],
        ram[result_addr - 4 : result_addr + 5],
    )
