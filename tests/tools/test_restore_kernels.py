#!/usr/bin/env python3
"""Execute local RESTORE/RECOVERY codec kernels against their original C."""

from __future__ import annotations

import base64
import re
import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, sdcc_ix_helpers,
    symbol_address,
)


SOURCE = ROOT / "src/spectrum/overlay/restore_ovl.c"
CODEC = ROOT / "src/spectrum/overlay/restore_codec.inc"
WIRE = bytes(range(45))
TEXT = base64.urlsafe_b64encode(WIRE)
CRC_DATA = [b"123456789" + bytes(247)] + [
    bytes((i * 37 + seed) & 255 for i in range(256)) for seed in (0, 128, 255)
]


def crc8(data: bytes) -> int:
    remainder = 0
    for value in data:
        remainder ^= value
        for _ in range(8):
            remainder *= 2
            if remainder & 256:
                remainder ^= 0x107
    return remainder


def compile_unit(output: Path, build_only: bool, oracle: bool) -> None:
    defines = []
    if build_only:
        defines.append("-DNETCHESSZX_RESTORE_BUILD_ONLY")
    if oracle:
        names = sorted(set(re.findall(r"\brestore_\w+",
                                       SOURCE.read_text() + CODEC.read_text())))
        defines += [f"-D{name}=oracle_{name.removeprefix('restore_')}" for name in names]
    else:
        defines.append("-DNETCHESSZX_SDCC_IY")
    run = subprocess.run([
        required_tool("zcc"), "+z80", "-vn", "-clib=sdcc_iy", "-SO3",
        "-compiler=sdcc", "-Cs--no-reg-params", "--opt-code-size",
        "--fomit-frame-pointer", "-Cs--max-allocs-per-node50000",
        f"-I{ROOT / 'src'}",
        f"-custom-copt-rules={ROOT / 'tools/netchesszx_overlay_copt'}",
        *defines, "-S", str(SOURCE), "-o", str(output),
    ], cwd=output.parent, capture_output=True, text=True, errors="replace")
    assert run.returncode == 0, run.stdout + run.stderr
    prefix = "oracle" if oracle else "restore"
    names = ["wire", "crc8", "b64_encode", "find_piece"]
    if not build_only:
        names.append("b64_decode")
    # Expose private labels only in this synthetic vector, and put a guard
    # after each original 45-byte wire buffer without adding product state.
    text = output.read_text()
    text += "\n" + "\n".join(f"PUBLIC _{prefix}_{name}" for name in names)
    text += f"\nSECTION code_compiler\nPUBLIC {prefix}_code_end\n{prefix}_code_end:\n"
    text += (f"SECTION bss_compiler\nPUBLIC {prefix}_wire_tail\n"
             f"{prefix}_wire_tail: DEFS 1\n")
    output.write_text(text, encoding="ascii")


def byte_lines(data: bytes) -> str:
    return "\n".join("    DEFB " + ",".join(map(str, data[i:i + 16]))
                     for i in range(0, len(data), 16)) + "\n"


HARNESS = """
SECTION code_user
EXTERN _restore_wire, _oracle_wire, restore_wire_tail, oracle_wire_tail
EXTERN _restore_crc8, _oracle_crc8, _restore_b64_encode, _oracle_b64_encode
PUBLIC _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_ld_hl_ix6, _netchesszx_asm_ld_hl_ixm2, _netchesszx_asm_ld_hl_ixm4, _netchesszx_asm_ld_hl_ixm8, _netchesszx_asm_ld_bc_ix4, _netchesszx_asm_ld_de_ix6, _netchesszx_asm_ld_de_sp2, _netchesszx_asm_ld_hl_ix_d, _netchesszx_asm_leave_ix
PUBLIC _netchesszx_asm_enter_ix_hl
test_start:
    ld sp,0xff00
    ld ix,0x369c
    ld iy,0x5c3a
    ld a,90
    ld (restore_wire_tail),a
    ld (oracle_wire_tail),a
    ld a,1
    ld (phase),a
    ld hl,crc_data
    ld (crc_pointer),hl
    ld hl,crc_expected
    ld (crc_expected_pointer),hl
crc_pattern:
    xor a
    ld (value),a
crc_length:
    call compare_crc
    ld hl,value
    inc (hl)
    jr nz,crc_length
    ld hl,(crc_expected_pointer)
    ld de,256
    add hl,de
    ld (crc_expected_pointer),hl
    ld hl,(crc_pointer)
    add hl,de
    ld (crc_pointer),hl
    ld de,crc_data_end
    or a
    sbc hl,de
    jr nz,crc_pattern
    ld a,2
    ld (phase),a
    xor a
    ld (position),a
encode_position:
    xor a
    ld (value),a
encode_value:
    call compare_encode
    ld hl,value
    inc (hl)
    jr nz,encode_value
    ld hl,position
    inc (hl)
    ld a,(hl)
    cp 45
    jr nz,encode_position
DECODE_MAIN
    xor a
    ld (test_result),a
test_done:
    jp test_done

compare_crc:
    ld a,(value)
    push af
    inc sp
    ld hl,(crc_pointer)
    push hl
    call _oracle_crc8
    pop de
    inc sp
    ld a,l
    ld (oracle_return),a
    call check_registers
    ld hl,(crc_expected_pointer)
    ld a,(value)
    ld e,a
    ld d,0
    add hl,de
    ld a,(oracle_return)
    cp (hl)
    jp nz,failed
    ld a,(value)
    or a
    ret z                       ; the production ABI takes lengths 1..255
    ; Production ABI: HL = data, B = length; A = CRC, HL past the data,
    ; DE preserved.
    ld b,a
    ld hl,(crc_pointer)
    ld de,0xd1e5
    call _restore_crc8
    ld (production_return),a
    ld a,e
    cp 0xe5
    jp nz,failed
    ld a,d
    cp 0xd1
    jp nz,failed
    ld de,(crc_pointer)
    or a
    sbc hl,de
    ld a,h
    or a
    jp nz,failed
    ld a,(value)
    cp l
    jp nz,failed
    ld a,(production_return)
    ld hl,oracle_return
    cp (hl)
    jp nz,failed
    call check_registers
    ret

compare_encode:
    ld hl,wire_seed
    ld de,_restore_wire
    ld bc,45
    ldir
    ld hl,wire_seed
    ld de,_oracle_wire
    ld bc,45
    ldir
    ld a,(position)
    ld e,a
    ld d,0
    ld hl,_restore_wire
    add hl,de
    ld a,(value)
    ld (hl),a
    ld hl,_oracle_wire
    add hl,de
    ld (hl),a
    ld hl,production_text
    call _restore_b64_encode
    call check_registers
    ld hl,oracle_text
    call _oracle_b64_encode
    call check_registers
    ld hl,production_text_guard
    ld de,oracle_text_guard
    ld b,62
    call compare_bytes
    ld a,(production_text_guard)
    cp 165
    jp nz,failed
    ld a,(production_text+60)
    cp 90
    jp nz,failed
    ld hl,_restore_wire
    ld de,_oracle_wire
    ld b,46
    call compare_bytes
    ld a,(position)
    ld hl,value
    or (hl)
    ret nz
    ld hl,production_text
    ld de,text_seed
    ld b,60
    jp compare_bytes

DECODE_COMPARE

compare_bytes:
    ld a,(de)
    cp (hl)
    jp nz,failed
    inc hl
    inc de
    djnz compare_bytes
    ret

check_registers:
    ld hl,0
    add hl,sp
    ld de,0xfefc
    or a
    sbc hl,de
    jp nz,failed
    push ix
    pop hl
    ld de,0x369c
    or a
    sbc hl,de
    jp nz,failed
    push iy
    pop hl
    ld de,0x5c3a
    or a
    sbc hl,de
    jp nz,failed
    ret

failed:
    ld a,1
    ld (test_result),a
    jp test_done

test_result: DEFB 255
phase: DEFB 0
position: DEFB 0
value: DEFB 0
crc_pointer: DEFW 0
crc_expected_pointer: DEFW 0
production_return: DEFB 0
oracle_return: DEFB 0
production_text_guard: DEFB 165
production_text: DEFS 60,165
    DEFB 90
oracle_text_guard: DEFB 165
oracle_text: DEFS 60,165
    DEFB 90
decode_text: DEFS 60
blank_wire: DEFS 45,165
"""

DECODE_MAIN = """
    ld a,3
    ld (phase),a
    xor a
    ld (position),a
decode_position:
    xor a
    ld (value),a
decode_value:
    call compare_decode
    ld hl,value
    inc (hl)
    jr nz,decode_value
    ld hl,position
    inc (hl)
    ld a,(hl)
    cp 60
    jr nz,decode_position
"""

DECODE_COMPARE = """
compare_decode:
    ld hl,blank_wire
    ld de,_restore_wire
    ld bc,45
    ldir
    ld hl,blank_wire
    ld de,_oracle_wire
    ld bc,45
    ldir
    ld hl,text_seed
    ld de,decode_text
    ld bc,60
    ldir
    ld a,(position)
    ld e,a
    ld d,0
    ld hl,decode_text
    add hl,de
    ld a,(value)
    ld (hl),a
    ld hl,decode_text
    push hl
    call _restore_b64_decode
    pop de
    ld a,l
    ld (production_return),a
    call check_registers
    ld hl,decode_text
    push hl
    call _oracle_b64_decode
    pop de
    ld a,(production_return)
    cp l
    jp nz,failed
    call check_registers
    ld hl,_restore_wire
    ld de,_oracle_wire
    ld b,46
    call compare_bytes
    ld a,(restore_wire_tail)
    cp 90
    jp nz,failed
    ret
"""


def run_target(build_only: bool) -> None:
    label = "RECOVERY BUILD_ONLY" if build_only else "RESTORE"
    assembler = required_tool("z80asm")
    with tempfile.TemporaryDirectory(prefix="restore_kernels_z80_") as directory:
        tmp = Path(directory)
        production = tmp / "production.asm"
        oracle = tmp / "oracle.asm"
        compile_unit(production, build_only, False)
        compile_unit(oracle, build_only, True)
        harness = tmp / "restore_vector.asm"
        code = HARNESS.replace("DECODE_MAIN", "" if build_only else DECODE_MAIN)
        code = code.replace("DECODE_COMPARE", "" if build_only else DECODE_COMPARE)
        if not build_only:
            code += "\nEXTERN _restore_b64_decode, _oracle_b64_decode\n"
        kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text()
        code += kernels[kernels.index("_netchesszx_asm_ld_hl_ix4:"):
                        kernels.index("; Fixed RESTORE RS state kernel.")]
        code += "\nwire_seed:\n" + byte_lines(WIRE)
        code += "text_seed:\n" + byte_lines(TEXT)
        code += "crc_data:\n" + byte_lines(b"".join(CRC_DATA)) + "crc_data_end:\n"
        expected = bytes(crc8(data[:length]) for data in CRC_DATA for length in range(256))
        assert expected[9] == 0xF4
        code += "crc_expected:\n" + byte_lines(expected)
        harness.write_text(code, encoding="ascii")
        binary = tmp / "restore_vector.bin"
        symbols = assemble_vector(assembler, harness,
                                  [production, oracle, *sdcc_ix_helpers(assembler)],
                                  binary, ["__SDCC_IX"])
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"), binary, symbols, counter=2_000_000_000)
        ram = binary.with_suffix(".ram").read_bytes()

        def data(name: str, count: int) -> bytes:
            start = symbol_address(symbols, name)
            return bytes(ram[start:start + count])

        assert result == 0 and pc == symbol_address(symbols, "test_done"), (
            label, output, "phase/position/value=" + data("phase", 3).hex(),
            data("production_return", 1).hex(), data("_restore_wire", 46).hex(),
            data("_oracle_wire", 46).hex())
        assert data("crc_data", 1024) == b"".join(CRC_DATA)
        sizes = []
        for prefix in ("restore", "oracle"):
            assert symbol_address(symbols, f"{prefix}_wire_tail") - symbol_address(
                symbols, f"_{prefix}_wire") == 45
            assert data(f"{prefix}_wire_tail", 1) == b"Z"
            sizes.append(symbol_address(symbols, f"{prefix}_code_end") - symbol_address(
                symbols, f"_{prefix}_find_piece"))
        cases = 1024 + 45 * 256 + (0 if build_only else 60 * 256)
        print(f"{label}: {cases} codec cases PASS; CRC lengths0..255, all bytes "
              f"at each wire/text position, partial output, IX/IY/SP and bounds; "
              f"module code {sizes[0]} B vs C {sizes[1]} B, wire45 B unchanged")


if __name__ == "__main__":
    run_target(False)
    run_target(True)
