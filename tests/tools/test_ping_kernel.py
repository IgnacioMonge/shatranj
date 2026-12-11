#!/usr/bin/env python3
"""Compare production ping Z80 with its unchanged portable C oracle."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, sdcc_ix_helpers,
    symbol_address,
)


FUNCTIONS = ("reset", "timeout", "sent", "ack")
BOOLEANS = (0, 1, 2, 255)
BOUNDARIES = (0, 1, 2, 3, 4, 254, 255)
TARGETS = (
    ("Classic 50Hz", (), (75,)),
    ("Classic 60Hz", ("NETCHESSZX_SESSION_FRAME_HZ=60",), (90,)),
    ("Next", ("NETCHESSZX_NEXT",), (75, 90)),
    ("SpectraNext", ("NETCHESSZX_SPECTRANEXT",), (150, 180)),
)


def compile_unit(output: Path, defines: tuple[str, ...], oracle: bool) -> None:
    flags = [f"-D{name}" for name in defines]
    if oracle:
        flags += ["-DNETCHESSZX_HOST_TEST", "-DNETCHESSZX_HOST_SESSION_TEST"]
        flags += [f"-Dnetchesszx_session_ping_{name}=ping_oracle_{name}"
                  for name in FUNCTIONS]
    run = subprocess.run([
        required_tool("zcc"), "+z80", "-vn", "-clib=sdcc_iy", "-SO3",
        "-compiler=sdcc", "-Cs--no-reg-params", "--opt-code-size",
        "--fomit-frame-pointer", "-Cs--max-allocs-per-node50000",
        "-DNETCHESSZX_SDCC_IY", f"-I{ROOT / 'src'}",
        f"-custom-copt-rules={ROOT / 'tools/netchesszx_bool_copt'}",
        *flags, "-S", str(ROOT / "src/spectrum/session/ping.c"),
        "-o", str(output),
    ], cwd=output.parent, capture_output=True, text=True, errors="replace")
    assert run.returncode == 0, run.stdout + run.stderr
    prefix = "oracle" if oracle else "production"
    output.write_text(output.read_text() + f"\nSECTION code_compiler\n"
                      f"PUBLIC {prefix}_code_end\n{prefix}_code_end:\n",
                      encoding="ascii")


def descriptors(rates: tuple[int, ...]) -> list[tuple[int, ...]]:
    # Each row sweeps one state byte through all 256 values. All other
    # state bytes cross their branch/overflow boundaries, and booleans use
    # zero plus canonical and noncanonical true values.
    rows = []
    for direct in rates:
        mqtt = 144 if direct in (90, 180) else 120
        for misses in BOUNDARIES:
            for pending in BOUNDARIES:
                for is_mqtt in BOOLEANS:
                    for can_send in BOOLEANS:
                        rows.append((1, 0, 0, misses, pending, is_mqtt,
                                     can_send, direct))
        for misses in BOUNDARIES:
            for can_send in BOOLEANS:
                rows.append((1, 2, direct - 1, misses, 0, 0, can_send, direct))
        for pending in BOUNDARIES:
            for is_mqtt in BOOLEANS:
                for can_send in BOOLEANS:
                    threshold = mqtt if is_mqtt else direct
                    rows.append((1, 1, threshold - 1, 0, pending,
                                 is_mqtt, can_send, direct))
        for is_mqtt in BOOLEANS:
            for boundary in BOUNDARIES:
                rows.append((2, 1, 255, 0, boundary, is_mqtt, 255, direct))
                rows.append((3, 2, 255, boundary, 0, is_mqtt, 255, direct))
        for field in range(3):
            rows.append((0, field, 255, 255, 255, 255, 255, direct))
    return rows


HARNESS = """
SECTION code_user
PUBLIC _net_uart_direct_idle_ticks, _netchesszx_host_session_observe_ping_reset
EXTERN _netchesszx_session_ping_reset, _netchesszx_session_ping_timeout
EXTERN _netchesszx_session_ping_sent, _netchesszx_session_ping_ack
EXTERN _ping_oracle_reset, _ping_oracle_timeout, _ping_oracle_sent, _ping_oracle_ack
test_start:
    ld sp,0xff00
    ld ix,0x369c
    ld iy,0x5c3a
    ld hl,cases
next_case:
    ld (case_pointer),hl
    ld a,(hl)
    ld (operation),a
    inc hl
    ld a,(hl)
    inc hl
    push hl
    ld hl,input
    ld e,a
    ld d,0
    add hl,de
    ld (sweep_pointer),hl
    pop hl
    ld de,input
    ld bc,6
    ldir
    ld a,(input+5)
    ld (_net_uart_direct_idle_ticks),a
    ld hl,(sweep_pointer)
    ld (hl),0
sweep_loop:
    call compare_case
    ld hl,(sweep_pointer)
    inc (hl)
    jr nz,sweep_loop
    ld hl,(case_pointer)
    ld de,8
    add hl,de
    ld de,cases_end
    or a
    sbc hl,de
    add hl,de
    jr nz,next_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

compare_case:
    ld hl,input
    ld de,production_state
    ld bc,3
    ldir
    ld hl,input
    ld de,oracle_state
    ld bc,3
    ldir
    ld hl,(input+3)
    push hl
    ld hl,oracle_state
    push hl
    call dispatch_oracle
    pop de
    pop de
    ld a,l
    ld (oracle_return),a
    call check_registers
    ld hl,(input+3)
    push hl
    ld hl,production_state
    push hl
    call dispatch_production
    pop de
    pop de
    ld a,l
    ld (production_return),a
    call check_registers
    ld hl,production_guard
    ld de,oracle_guard
    ld b,5
compare_state:
    ld a,(de)
    cp (hl)
    jp nz,failed
    inc hl
    inc de
    djnz compare_state
    ld a,(operation)
    and 1
    ret z
    ld a,(oracle_return)
    ld hl,production_return
    cp (hl)
    jp nz,failed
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

dispatch_oracle:
    ld a,(operation)
    or a
    jp z,_ping_oracle_reset
    dec a
    jp z,_ping_oracle_timeout
    dec a
    jp z,_ping_oracle_sent
    jp _ping_oracle_ack
dispatch_production:
    ld a,(operation)
    or a
    jp z,_netchesszx_session_ping_reset
    dec a
    jp z,_netchesszx_session_ping_timeout
    dec a
    jp z,_netchesszx_session_ping_sent
    jp _netchesszx_session_ping_ack

_netchesszx_host_session_observe_ping_reset:
    ld hl,(observed_resets)
    inc hl
    ld (observed_resets),hl
    ret

test_result: DEFB 255
case_pointer: DEFW 0
sweep_pointer: DEFW 0
operation: DEFB 0
input: DEFS 6
production_return: DEFB 0
oracle_return: DEFB 0
production_guard: DEFB 165
production_state: DEFS 3
production_tail: DEFB 90
oracle_guard: DEFB 165
oracle_state: DEFS 3
oracle_tail: DEFB 90
observed_resets: DEFW 0
_net_uart_direct_idle_ticks: DEFB 0
cases:
"""


def run_target(label: str, defines: tuple[str, ...], rates: tuple[int, ...]) -> None:
    assembler = required_tool("z80asm")
    rows = descriptors(rates)
    with tempfile.TemporaryDirectory(prefix="ping_kernel_z80_") as directory:
        tmp = Path(directory)
        production = tmp / "production.asm"
        oracle = tmp / "oracle.asm"
        compile_unit(production, defines, False)
        compile_unit(oracle, defines, True)
        # Custom COPT frame loads call the shrink_kernels.asm helpers.
        kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
        frame = tmp / "frame_helpers.asm"
        frame.write_text("SECTION code_user\nPUBLIC _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_ld_hl_ix6, _netchesszx_asm_ld_hl_ixm2, _netchesszx_asm_ld_hl_ixm4, _netchesszx_asm_ld_hl_ixm8, _netchesszx_asm_ld_bc_ix4, _netchesszx_asm_ld_de_ix6, _netchesszx_asm_ld_de_sp2, _netchesszx_asm_ld_hl_ix_d\n" + kernels[
            kernels.index("_netchesszx_asm_ld_hl_ix4:"):
            kernels.index("_netchesszx_asm_leave_ix:")], encoding="ascii")
        harness = tmp / "ping_vector.asm"
        harness.write_text(HARNESS + "\n".join(
            "    DEFB " + ",".join(map(str, row)) for row in rows
        ) + "\ncases_end:\n", encoding="ascii")
        binary = tmp / "ping_vector.bin"
        symbols = assemble_vector(assembler, harness,
                                  [production, oracle, frame, *sdcc_ix_helpers(assembler)],
                                  binary, ["__SDCC_IX"])
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"), binary, symbols, counter=2_000_000_000)
        ram = binary.with_suffix(".ram").read_bytes()

        def data(name: str, count: int) -> bytes:
            start = symbol_address(symbols, name)
            return bytes(ram[start:start + count])

        assert result == 0 and pc == symbol_address(symbols, "test_done"), (
            label, output, data("case_pointer", 2).hex(),
            data("input", 6).hex(), data("production_state", 3).hex(),
            data("oracle_state", 3).hex(), data("production_return", 2).hex())
        assert data("production_guard", 1) == data("oracle_guard", 1) == b"\xa5"
        assert data("production_tail", 1) == data("oracle_tail", 1) == b"Z"
        resets = int.from_bytes(data("observed_resets", 2), "little")
        assert resets == len(rates) * 3 * 256, resets
        production_size = symbol_address(symbols, "production_code_end") - symbol_address(
            symbols, "_netchesszx_session_ping_reset")
        oracle_size = symbol_address(symbols, "oracle_code_end") - symbol_address(
            symbols, "_ping_oracle_reset")
        print(f"{label}: {len(rows) * 256} ping cases PASS; IX/IY/SP, canaries, "
              f"host reset observer; code {production_size} B "
              f"(C oracle {oracle_size} B including observer call)")


if __name__ == "__main__":
    for target in TARGETS:
        run_target(*target)
