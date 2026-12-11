#!/usr/bin/env python3
"""Run netchesszx_crc16_ccitt of journal.c (REVIEW) on a Z80.

journal.c is compiled as the overlays link it (-DNETCHESSZX_JOURNAL_CRC_ONLY)
with its ASM body and with JOURNAL_ASM_KERNELS=0, the C reference. Both must
return the same CRC-16/CCITT-FALSE as Python for lengths across the 256-byte
block boundaries. The ASM body embeds a copy of stj_crc; the copy must match
asm/overlay/journal/stj_codec.asm instruction for instruction.
"""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    compile_module,
    link_and_run,
)
from test_spectrum_asm_vectors import ROOT

SOURCE = ROOT / "src/common/savegame/journal.c"
CODEC = ROOT / "asm/overlay/journal/stj_codec.asm"
CHECK = b"123456789"
SIZE = 700

OPS = r"""
op_table:
    DEFW op_crc

; DEFW crc, data, len: log netchesszx_crc16_ccitt(crc, data, len).
op_crc:
    call fetch_word
    ld (crc_arg), de
    call fetch_word
    ld (data_arg), de
    call fetch_word
    push de
    ld hl, (data_arg)
    push hl
    ld hl, (crc_arg)
    push hl
    call _netchesszx_crc16_ccitt
    pop af
    pop af
    pop af
    call log_hl
    call check_ixiy
    jp next_op

crc_arg: DEFW 0
data_arg: DEFW 0
"""

# (initial CRC, data offset, length): empty, 1 byte, the check string, the
# 76-byte header, and lengths around the 256-byte blocks.
CASES = (
    (0xFFFF, 0, 9),
    (0xFFFF, 0, 0),
    (0x1D0F, 0, 0),
    (0xFFFF, 0, 1),
    (0x0000, 4, 1),
    (0xFFFF, 9, 76),
    (0x0000, 9, 76),
    (0xFFFF, 0, 255),
    (0xFFFF, 0, 256),
    (0xFFFF, 1, 257),
    (0xB001, 3, 511),
    (0xFFFF, 0, 512),
    (0x1234, 5, 600),
)


def crc16(crc: int, data: bytes) -> int:
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def routine(text: str) -> list[str]:
    start = text.index("stj_crc:")
    end = text.index("    ret\n", start) + len("    ret\n")
    lines = [line.split(";")[0].strip() for line in text[start:end].splitlines()]
    return [re.sub(r"\s+", " ", line) for line in lines if line]


def main() -> None:
    copy = routine(SOURCE.read_text(encoding="utf-8"))
    assert copy == routine(CODEC.read_text(encoding="ascii")), "stj_crc copy drifted"
    assert crc16(0xFFFF, CHECK) == 0x29B1

    rng = random.Random(0x5C3A)
    data = CHECK + bytes(rng.randrange(256) for _ in range(SIZE - len(CHECK)))
    script = "script:\n" + "".join(
        f"    DEFB 1\n    DEFW 0x{crc:04x}, crc_data + {start}, {length}\n"
        for crc, start, length in CASES
    )
    script += "    DEFB 0\ncrc_data:\n" + "".join(
        "    DEFB " + ", ".join(str(b) for b in data[i : i + 16]) + "\n"
        for i in range(0, len(data), 16)
    )
    harness = f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\n" + INTERPRETER + OPS + script
    expected = b"".join(
        crc16(crc, data[start : start + length]).to_bytes(2, "little")
        for crc, start, length in CASES
    )
    for target, defines in (
        ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",)),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    ):
        logs = {}
        with tempfile.TemporaryDirectory(prefix="c2asm_crc_") as name:
            tmp = Path(name)
            for kind, extra in (("asm", ()), ("c", ("-DJOURNAL_ASM_KERNELS=0",))):
                module = compile_module(
                    SOURCE,
                    tmp / f"journal_{kind}.asm",
                    (*defines, "-DNETCHESSZX_JOURNAL_CRC_ONLY", *extra),
                )
                assert ("stj_crc_bit" in module) == (kind == "asm")
                logs[kind] = link_and_run(
                    tmp, kind, module, harness, (), ("_netchesszx_crc16_ccitt",)
                )
        assert logs["asm"] == logs["c"], f"{target}: ASM and C reference CRCs differ"
        assert logs["asm"] == expected, (target, logs["asm"].hex(), expected.hex())
        print(f"journal CRC ASM vector passed: {target} ({len(CASES)} cases)")


if __name__ == "__main__":
    main()
