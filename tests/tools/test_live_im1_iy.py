#!/usr/bin/env python3
"""Guard Classic/Next overlay code that runs with interrupts enabled."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import ROOT, required_tool


OBJECTS = (
    Path("ovl/DIRECT/direct_ovl_0.o"),
    Path("ovl/FILEUI/fileui_ovl_0.o"),
    Path("ovl/GUI_LOG/gui_log_ovl_0.o"),
    Path("ovl/REVIEW_FILES/fileui_ovl_0.o"),
    Path("ovl/STUDY/study_ovl_0.o"),
    Path("ovl/MQTT_CONNECT/mqtt_connect_ovl_0.o"),
    Path("ovl/RECOVERY/recovery_ovl_0.o"),
)
ENTRY_SOURCES = (
    Path("asm/overlay/direct/entry_direct.asm"),
    Path("asm/overlay/gui_log/entry_gui_log.asm"),
)
PRESERVE_ONLY_SOURCES = (
    Path("asm/esxdos/esx_fileio_spectalk.asm"),
    Path("asm/overlay/about/entry_about.asm"),
    Path("asm/esxdos/esx_fseek_set.asm"),
    Path("asm/esxdos/esx_fsync.asm"),
    Path("asm/overlay/review_io/file_ports.asm"),
)


def run(command: list[str]) -> str:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def object_code(path: Path) -> bytes:
    output = run([required_tool("z88dk-z80nm"), "-a", str(path)])
    match = re.search(
        r'^  Section code_compiler: (\d+) bytes\n((?:    C \$[^\n]+\n)+)',
        output,
        re.M,
    )
    assert match, f"{path}: missing code_compiler section"
    data = bytearray(
        int(value, 16)
        for line in match.group(2).splitlines()
        for value in re.findall(r"\b[0-9A-F]{2}\b", line.partition(":")[2])
    )
    assert len(data) == int(match.group(1)), (path, len(data), match.group(1))
    # This peephole emits CALL followed by one signed IX displacement. The
    # callee advances the return address over that byte, including 0xfd (-3).
    for address in re.findall(
        r"^    E W \$([0-9A-F]+) \$[0-9A-F]+ 3: "
        r"_netchesszx_asm_ld_hl_ix_d \(section code_compiler\)",
        output, re.M,
    ):
        call = int(address, 16)
        assert data[call] == 0xCD and call + 3 < len(data), (path, address)
        data[call + 3] = 0  # NOP keeps the disassembly aligned.
    return bytes(data)


def check_object(path: Path) -> None:
    data = object_code(path)
    with tempfile.TemporaryDirectory() as directory:
        binary = Path(directory) / "code.bin"
        binary.write_bytes(data)
        output = run([
            required_tool("z88dk-dis"),
            "-mz80",
            "-o", "0",
            "-s", "0",
            "-e", str(len(data)),
            str(binary),
        ])
    assert re.search(r"\biy\b", output, re.I) is None, (
        f"{path}: SDCC emitted IY use into a live-interrupt overlay\n{output}"
    )


def check_entry_sources() -> None:
    for relative in ENTRY_SOURCES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        code = "\n".join(line.split(";", 1)[0] for line in source.splitlines())
        assert re.search(r"\biy\b", code, re.I) is None, (
            f"{relative}: handwritten live-interrupt entry code uses IY"
        )

    for relative in PRESERVE_ONLY_SOURCES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        for number, source_line in enumerate(source.splitlines(), 1):
            line = source_line.split(";", 1)[0].strip().lower()
            if re.search(r"\biy\b", line) and line not in ("push iy", "pop iy"):
                raise AssertionError(
                    f"{relative}:{number}: live-interrupt closure modifies IY: {line}"
                )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("build_dir", nargs="+", type=Path)
    args = parser.parse_args()

    check_entry_sources()
    for build_dir in args.build_dir:
        for relative in OBJECTS:
            check_object(build_dir / relative)
        print(f"{build_dir}: live-interrupt overlay objects preserve IY")


if __name__ == "__main__":
    main()
