#!/usr/bin/env python3
"""Shared core of the C-to-ASM equivalence vectors (tests/tools/test_c2asm_*.py).

Overlay vectors (`*_ovl.py`) compile one production overlay source twice
with the production SDCC flags, with its ASM kernels and with the C
reference (`<NAME>_ASM_KERNELS=0`), link each build under a byte-code
harness built on INTERPRETER, and compare the two logs byte for byte:
compile_module() and link_and_run().

Resident vectors (`*_res.py`) compile a production resident .c, cut the
named functions out of the SDCC output (compile_functions()) and run them
under a harness assembled once per target of TARGETS (Vector, Ram).

Both need zcc, z80asm and z88dk-ticks in PATH; `make c2asm-test` runs every
vector and `make full-check` includes it.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from asm_harness import (
    ROOT,
    assemble_vector,
    execute_vector,
    required_tool,
    sdcc_ix_helpers,
    symbol_address,
)

# --- Overlay vectors ---------------------------------------------------------

LOG_ADDR = 0xB000
# Production overlay flags (tools/build_overlays.py) without a target define.
OVERLAY_FLAGS = (
    "+zx",
    "-vn",
    "-clib=sdcc_iy",
    "-SO3",
    "-compiler=sdcc",
    "-Cs--no-reg-params",
    "--opt-code-size",
    "--fomit-frame-pointer",
    "-DNETCHESSZX_SDCC_IY",
    "-DNETCHESSZX_FIXED_LOW_RAM",
    f"-I{ROOT / 'src'}",
    f"-custom-copt-rules={ROOT / 'tools/netchesszx_copt'}",
)

# Byte-code interpreter: ops fetch their operands from `script`, log through
# log_a/log_hl/log_block and return to next_op, which checks SP, IX and IY
# after every op. The harness prepends `LOG_ADDR EQU ...` and appends its
# `op_table`, ops and `script`.
INTERPRETER = r"""
SECTION code_user

test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x1234
    ld hl, script
    ld (script_ptr), hl
    ld hl, LOG_ADDR
    ld (log_ptr), hl
next_op:
    ld (sp_probe), sp
    ld hl, (sp_probe)
    ld de, 0xff00
    or a
    sbc hl, de
    ld a, 0xe1
    jp nz, fail
    call check_ixiy
    call fetch
    or a
    jr z, script_end
    ld hl, op_table - 2
    add a, a
    ld e, a
    ld d, 0
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    jp (hl)
script_end:
    xor a
    ld (test_result), a
test_done:
    jp test_done

fail:
    ld (test_result), a
    jp test_done

check_ixiy:
    push ix
    pop hl
    ld de, 0x1234
    or a
    sbc hl, de
    ld a, 0xe2
    jp nz, fail
    push iy
    pop hl
    ld de, 0x5c3a
    or a
    sbc hl, de
    ld a, 0xe3
    jp nz, fail
    ret

fetch:
    ld hl, (script_ptr)
    ld a, (hl)
    inc hl
    ld (script_ptr), hl
    ret

fetch_word:
    call fetch
    ld e, a
    call fetch
    ld d, a
    ret

log_a:
    push hl
    ld hl, (log_ptr)
    ld (hl), a
    inc hl
    ld (log_ptr), hl
    pop hl
    ret

log_hl:
    ld a, l
    call log_a
    ld a, h
    jr log_a

; Log B bytes from HL (B = 0 logs 256).
log_block:
    ld a, (hl)
    call log_a
    inc hl
    djnz log_block
    ret

; DEFW address, DEFB value
op_poke:
    call fetch_word
    call fetch
    ld (de), a
    jp next_op

; DEFW address, DEFB count, DEFB value
op_fill:
    call fetch_word
    call fetch
    ld b, a
    call fetch
fill_loop:
    ld (de), a
    inc de
    djnz fill_loop
    jp next_op

script_ptr: DEFW 0
log_ptr: DEFW 0
sp_probe: DEFW 0
test_result: DEFB 255
"""


def compile_module(source: Path, output: Path, defines: tuple[str, ...]) -> str:
    run = subprocess.run(
        [required_tool("zcc"), *OVERLAY_FLAGS, *defines, "-S", str(source), "-o", str(output)],
        cwd=output.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return output.read_text(encoding="utf-8")


def link_and_run(
    tmp: Path,
    name: str,
    module: str,
    harness: str,
    publics: tuple[str, ...],
    imports: tuple[str, ...] = (),
    extra: tuple[str, ...] = (),
) -> bytes:
    """Link compiled modules under a harness and return its log.

    publics: static module labels the harness calls; imports: public ones;
    extra: further compiled modules linked beside the first one.
    Unresolved externs become stubs that fail the vector if called."""
    module_asm = tmp / f"{name}_module.asm"
    module_asm.write_text(
        module + "\n" + "".join(f"PUBLIC {p}\n" for p in publics), encoding="ascii"
    )
    extra_asm = []
    for index, text in enumerate(extra):
        extra_asm.append(tmp / f"{name}_extra{index}.asm")
        extra_asm[-1].write_text(text, encoding="ascii")
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    frame_helpers = (
        kernels[
            kernels.index("_netchesszx_asm_ld_hl_ix4:") : kernels.index(
                "; Fixed RESTORE RS state kernel."
            )
        ]
        + kernels[
            kernels.index("_netchesszx_asm_line_has:") : kernels.index(
                "_netchesszx_asm_mqtt_strlen8:"
            )
        ]
    )
    if "SPILL EQU" in harness:
        frame_helpers += (
            "\ndirect_rx_spill EQU SPILL\n"
            + kernels[
                kernels.index("_netchesszx_asm_direct_pop:") : kernels.index(
                    "netchesszx_asm_direct_pop_end:"
                )
            ]
        )
    assembler = required_tool("z80asm")
    traps: list[str] = []
    for _ in range(4):
        stubs = "".join(f"{t}:\n" for t in traps) + (
            "    ld a, 0xee\n    jp fail\n" if traps else ""
        )
        text = harness + frame_helpers + stubs
        # The module links against the harness labels, so export them.
        # Traps too: a resident ASM symbol has no underscore.
        exports = sorted({*re.findall(r"^(_\w+):", text, re.MULTILINE), *traps})
        harness_asm = tmp / f"{name}_harness.asm"
        harness_asm.write_text(
            "".join(f"PUBLIC {e}\n" for e in exports)
            + "".join(f"EXTERN {i}\n" for i in (*publics, *imports))
            + text,
            encoding="ascii",
        )
        binary = tmp / f"{name}.bin"
        try:
            symbols = assemble_vector(
                assembler,
                harness_asm,
                [
                    module_asm,
                    *extra_asm,
                    ROOT / "asm/spectrum/text.asm",
                    ROOT / "tests/spectrum/session_reply_copyz_stub.asm",
                    *sdcc_ix_helpers(assembler),
                ],
                binary,
                ["__SDCC_IX"],
            )
            break
        except AssertionError as error:
            missing = sorted(set(re.findall(r"undefined symbol:? (\w+)", str(error))))
            assert missing and not set(missing) & set(traps), str(error)
            traps += missing
    else:
        raise AssertionError("unresolved symbols persist")
    assert binary.stat().st_size + 0x8000 < LOG_ADDR, "vector overlaps its log"
    result, output, pc, _, _ = execute_vector(
        required_tool("z88dk-ticks"), binary, symbols, counter=400_000_000
    )
    assert pc == symbol_address(symbols, "test_done"), (name, hex(pc), output)
    assert result == 0, (name, hex(result))
    ram = binary.with_suffix(".ram").read_bytes()
    log_end = int.from_bytes(ram[symbol_address(symbols, "log_ptr") :][:2], "little")
    assert LOG_ADDR <= log_end < 0xFE00, hex(log_end)
    return bytes(ram[LOG_ADDR:log_end])


# --- Resident vectors --------------------------------------------------------

# Production resident flags (Makefile) without a target define.
RESIDENT_FLAGS = (
    "+zx",
    "-vn",
    "-clib=sdcc_iy",
    "-SO3",
    "-compiler=sdcc",
    "-Cs--no-reg-params",
    "--opt-code-size",
    "--fomit-frame-pointer",
    "-Cs--max-allocs-per-node50000",
    "-DNETCHESSZX_SDCC_IY",
    "-DNETCHESSZX_FIXED_LOW_RAM",
    "-DNETCHESSZX_RECOVERY",
    "-DATLAS_JOURNAL",
    "-DNETCHESSZX_JOURNAL_HOOK",
    f"-I{ROOT / 'src'}",
    f"-custom-copt-rules={ROOT / 'tools/netchesszx_copt'}",
)
# (label, Next semantics, production target defines)
TARGETS = (
    ("Classic", False, ("-DNETCHESSZX_HIGH_SCRATCH", "-DNETCHESSZX_CLASSIC_BOOT")),
    ("Next", True, ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
)
# SpectraNext compiles against its driver headers: without them it is skipped.
SPXN_DIR = Path(os.environ.get("SPXN_DIR", "C:/dev/SpectraNext/driver"))
SPXN_TARGETS = (
    (
        "SpectraNext",
        False,
        ("-DNETCHESSZX_SPECTRANEXT", "-DNETCHESSZX_FS_XFS", f"-I{SPXN_DIR}"),
    ),
)
if not (SPXN_DIR / "spxn.h").is_file():
    print(f"SpectraNext skipped: no driver headers in SPXN_DIR={SPXN_DIR}")
    SPXN_TARGETS = ()
ALL_TARGETS = TARGETS + SPXN_TARGETS


def compile_functions(
    source: str, names: tuple[str, ...], defines: tuple[str, ...], tmp: Path
) -> str:
    """Compile one production .c and return the named functions' ASM."""
    out = tmp / (Path(source).stem + ".asm")
    run = subprocess.run(
        [
            required_tool("zcc"),
            *RESIDENT_FLAGS,
            *defines,
            "-S",
            str(ROOT / source),
            "-o",
            str(out),
        ],
        cwd=tmp,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    asm = out.read_text(encoding="utf-8")
    parts = []
    for name in names:
        label = f"_{name}:\n"
        assert asm.count(label) == 1, f"SDCC did not emit {name}"
        if any(label in part for part in parts):
            continue  # extra entry inside an earlier naked body
        body = asm.split(label, 1)[1]
        for end in (
            "\n;\t---------------------------------",
            "\n\tSECTION data_compiler",
            "\n\tSECTION bss_compiler",
            "\n\tSECTION IGNORE",
        ):
            body = body.split(end, 1)[0]
        parts.append(label + body + "\n")
    joined = "".join(parts)
    needed = set(re.findall(r"\b(___str_\d+)\b", joined)) - set(
        re.findall(r"^(___str_\d+):", joined, re.M)
    )
    if needed:
        rodata = "\n".join(
            re.findall(
                r"\tSECTION\s+rodata_compiler\n([\s\S]*?)(?=\n\tSECTION\s+|\Z)",
                asm,
            )
        )
        chunks = re.split(r"(?m)^([A-Za-z_.$?][A-Za-z0-9_.$?]*:)[ \t]*\n", rodata)
        for i in range(1, len(chunks), 2):
            label = chunks[i][:-1]
            if label in needed:
                parts.append(f"{label}:\n{chunks[i + 1]}\n")
        return "".join(parts)
    return joined


class Vector:
    """One assembled harness; run() patches per-case state and executes."""

    def __init__(self, tmp: Path, name: str, text: str, defines: list[str]):
        self.binary = tmp / f"{name}.bin"
        source = tmp / f"{name}.asm"
        source.write_text(text, encoding="ascii")
        self.symbols = assemble_vector(
            required_tool("z80asm"), source, [], self.binary, defines
        )
        self.original = self.binary.read_bytes()

    def address(self, label: str) -> int:
        return symbol_address(self.symbols, label)

    def run(self, seed, counter: int, timeout: float | None = None) -> "Ram":
        image = bytearray(self.original)

        def patch(label: str, value: bytes) -> None:
            offset = self.address(label) - 0x8000
            image[offset : offset + len(value)] = value

        seed(patch)
        self.binary.write_bytes(image)
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"),
            self.binary,
            self.symbols,
            counter=counter,
            timeout=timeout,
        )
        assert result == 0 and pc == self.address("test_done"), output
        return Ram(self, self.binary.with_suffix(".ram").read_bytes())


class Ram:
    def __init__(self, vector: Vector, ram: bytes):
        self.vector, self.ram = vector, ram

    def byte(self, label: str) -> int:
        return self.ram[self.vector.address(label)]

    def word(self, label: str) -> int:
        start = self.vector.address(label)
        return int.from_bytes(self.ram[start : start + 2], "little")

    def data(self, label: str, size: int) -> bytes:
        start = self.vector.address(label)
        return bytes(self.ram[start : start + size])

    def uart(self) -> dict:
        return {
            "head": self.byte("_uart_ring_head"),
            "err": self.byte("_net_uart_rx_error"),
            "hw_pos": self.word("hw_pos"),
            "ready_calls": self.word("ready_calls"),
            "read_calls": self.word("read_calls"),
            "wait_calls": self.word("wait_calls"),
        }

    def abi(self) -> tuple[int, int, int]:
        return self.word("saved_sp"), self.word("saved_ix"), self.word("saved_iy")
