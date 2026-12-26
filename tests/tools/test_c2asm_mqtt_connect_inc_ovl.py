#!/usr/bin/env python3
"""Compare uart_flush.inc ASM vs C.

Compiles spectrum_uart_flush() with UART_FLUSH_ASM set to 1 and 0 across
Classic (mqtt_connect_ovl.c) and Next (platform.c); SpectraNext has no UART.

Every callee is wrapped to log call order, arguments, watched state, and SP,
then scrambles caller-saved registers/flags. Checks return value L, state and
guard bytes, call logs, SP/IX/IY (0x5c3a), peak stack depth <= C (0xA5
sentinels + call SP), ASM branch/label coverage markers, and seeded mutants.
"""

from __future__ import annotations

import re
import struct
import subprocess
import tempfile
from pathlib import Path

from c2asm_vectors import (
    OVERLAY_FLAGS,
    RESIDENT_FLAGS,
    TARGETS,
    Vector,
)
from test_c2asm_session_control_res import COVER_SIZE, instrument, seen
from test_c2asm_session_presence_res import helpers
from asm_harness import ROOT, required_tool

MQTT_CONNECT_SRC = ROOT / "src/spectrum/overlay/mqtt_connect_ovl.c"
PLATFORM_SRC = ROOT / "src/spectrum/platform/platform.c"

ABI_SP, ABI_IX, ABI_IY = 0xFEF0, 0x1234, 0x5C3A
STACK_LOW = 0xFE00


def compile_src(
    source: Path, flags: tuple[str, ...], defines: tuple[str, ...], tmp: Path, name: str
) -> str:
    out = tmp / name
    run = subprocess.run(
        [required_tool("zcc"), *flags, *defines, "-S", str(source), "-o", str(out)],
        cwd=tmp,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return out.read_text(encoding="utf-8")


def extract_func(asm: str, name: str) -> str:
    label = f"_{name}:\n"
    assert asm.count(label) == 1, f"missing {name}"
    body = asm.split(label, 1)[1]
    for end in (
        "\n;\t---------------------------------",
        "\n\tSECTION ",
        "\nSECTION ",
    ):
        body = body.split(end, 1)[0]
    lines = [
        line
        for line in body.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
    ]
    return label + "\n".join(lines) + f"\n{name}_end:\n    defb 0\n"


def instrument_func(code: str, start_id: int = 0) -> tuple[str, list[int]]:
    cut = len(code)
    end_m = re.search(r"^\w+_end:\n", code[:cut], re.MULTILINE)
    if end_m:
        cut = end_m.start()
    inst, live, _ = instrument(code[:cut], start_id)
    return inst + code[cut:], live


def run_mutant_check(
    label: str,
    asm_code: str,
    mutants: tuple[tuple[str, str], ...],
    build_fn,
    run_fn,
    want: list[tuple],
    tmp: Path,
) -> int:
    caught = 0
    for idx, (pat, repl) in enumerate(mutants):
        assert len(re.findall(pat, asm_code, re.S)) == 1, (label, "mutant not unique", pat)
        mut = re.sub(pat, repl, asm_code, count=1, flags=re.S)
        vec = build_fn(tmp, f"mut_{label}_{idx}", mut)
        try:
            got = run_fn(vec)
        except AssertionError:
            caught += 1
            continue
        if got != want:
            caught += 1
            continue
        raise AssertionError(f"{label}: mutant {pat!r} -> {repl!r} survived")
    return caught


# --- spectrum_uart_flush -----------------------------------------------------

UF_HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xfff0
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld (harness_sp),sp
    ld sp,0x{ABI_SP:04x}
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld bc,0x5555
    ld de,0x6666
    ld a,0x99
    ld hl,(arg_frames)
    call _spectrum_uart_flush
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld hl,STACK_LOW
uf_scan:
    ld a,(hl)
    cp 0xa5
    jr nz,uf_scanned
    inc hl
    ld a,l
    cp 0xf0
    jr nz,uf_scan
uf_scanned:
    ld (low_sp),hl
    xor a
    ld (test_result),a
test_done:
    jp test_done

_net_uart_ready:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(ready_calls)
    inc hl
    ld (ready_calls),hl
    ld hl,(avail_now)
    ld a,h
    or l
    jr z,uf_r0
    ld a,(ready_ret)
    ld l,a
    jr uf_scramble
uf_r0:
    ld l,0
    jr uf_scramble

_net_uart_read:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(read_calls)
    inc hl
    ld (read_calls),hl
    ld hl,(avail_now)
    ld a,h
    or l
    jr z,uf_scramble
    dec hl
    ld (avail_now),hl
    jr uf_scramble

_spectrum_frame_wait:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(wait_calls)
    inc hl
    ld (wait_calls),hl
    ld a,(pump_tail)
    ld b,a
    ld a,(_uart_ring_tail)
    add a,b
    ld (_uart_ring_tail),a
    ld hl,(wait_calls)
    ld de,(inject_at)
    or a
    sbc hl,de
    jr nz,uf_scramble
    ld hl,(avail_now)
    ld de,(inject_bytes)
    add hl,de
    ld (avail_now),hl

uf_scramble:
    ld a,0xa7
    ld h,0x77
    ld bc,0xdead
    ld de,0xbeef
    or 1
    ret

check_min_sp:
    push hl
    push de
    ld hl,(tmp_sp)
    ld de,(min_call_sp)
    or a
    sbc hl,de
    jr nc,cms_keep
    ld hl,(tmp_sp)
    ld (min_call_sp),hl
cms_keep:
    pop de
    pop hl
    ret

STACK_LOW EQU 0x{STACK_LOW:04x}
arg_frames: defw 0
avail_now: defw 0
ready_ret: defb 1
pump_tail: defb 0
inject_at: defw 0
inject_bytes: defw 0
_uart_ring_head: defb 0
_uart_ring_tail: defb 0
_net_uart_rx_error: defb 0
ready_calls: defw 0
read_calls: defw 0
wait_calls: defw 0
min_call_sp: defw 0x{ABI_SP:04x}
tmp_sp: defw 0
low_sp: defw 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
harness_sp: defw 0
cover: defs {COVER_SIZE}
test_result: defb 255
"""

UF_CASES = (
    # (frames, avail, ready_ret, head, tail, err, pump_tail, inject_at, inject_bytes)
    (0, 5, 1, 1, 7, 4, 2, 0, 0),
    (1, 0, 1, 2, 9, 4, 3, 0, 0),
    (1, 3, 1, 0, 0, 4, 1, 1, 2),
    (1, 4, 0x85, 5, 2, 3, 0, 1, 1),
    (1, 2048, 1, 0, 4, 4, 2, 1, 5),
    (1, 2050, 1, 0, 4, 4, 0, 0, 0),
    (2, 2048, 1, 3, 8, 4, 1, 0, 0),
    (2, 1000, 1, 3, 8, 4, 2, 1, 1050),
    (3, 1, 1, 9, 9, 2, 3, 2, 2),
    (0x0100, 0, 1, 1, 4, 4, 0, 0, 0),
    (2, 0, 1, 1, 1, 0, 0, 2, 2050),
)

UF_MUTANTS_COMMON = (
    (r"(^_spectrum_uart_flush:\s+)ld\s+a,\(_uart_ring_tail\)\s+ld\s+\(_uart_ring_head\),a", r"\1nop"),
    (r"(uf_done:\s+)ld\s+a,\(_uart_ring_tail\)\s+ld\s+\(_uart_ring_head\),a", r"\1nop"),
    (r"(ld\s+a,h\s+or\s+l\s+)ret\s+z", r"\1nop"),
    (r"(ld\s+de,)2048", r"\g<1>2047"),
    (r"(uf_outer:\s+ld\s+a,h\s+or\s+l\s+jr\s+)z(,uf_drain)", r"\1z,uf_done"),
    (r"(uf_outer:.*?ld\s+a,d\s+or\s+e\s+jr\s+)z(,uf_done)", r"\1nz\2"),
    (r"(uf_drain:\s+ld\s+a,d\s+or\s+e\s+jr\s+)z(,uf_drain_end)", r"\1nz\2"),
    (r"(uf_drain:.*?pop\s+hl\s+)dec\s+de(\s+jr\s+uf_drain)", r"\1nop\2"),
    (r"(uf_drain:.*?)ld\s+a,l\s+or\s+a\s+jr\s+z,uf_drain_stop", r"\1or a\n    jr z,uf_drain_stop"),
    (r"(uf_drain_end:\s+ld\s+a,h\s+or\s+l\s+jr\s+)z(,uf_done)", r"\1nz\2"),
)
UF_MUTANTS_NEXT = (
    (r"ld\s+\(_net_uart_rx_error\),a", "nop"),
)


def test_uart_flush(label: str, is_next: bool, defines: tuple[str, ...], tmp: Path) -> str:
    if is_next:
        src, flags = PLATFORM_SRC, RESIDENT_FLAGS
    else:
        src, flags = MQTT_CONNECT_SRC, OVERLAY_FLAGS
    asm_full = compile_src(
        src, flags, (*defines, "-DUART_FLUSH_ASM=1"), tmp, f"uf_asm_{label}.asm"
    )
    c_full = compile_src(
        src, flags, (*defines, "-DUART_FLUSH_ASM=0"), tmp, f"uf_c_{label}.asm"
    )
    asm_code = extract_func(asm_full, "spectrum_uart_flush")
    c_code = extract_func(c_full, "spectrum_uart_flush")
    assert "uf_drain:" in asm_code and "uf_drain:" not in c_code

    def build_uf(d: Path, name: str, body: str) -> Vector:
        return Vector(d, name, UF_HARNESS + body + helpers(), ["__SDCC_IX"])

    def run_all(vec: Vector) -> list[tuple]:
        out = []
        for frames, avail, rret, head, tail, err, pump, inj_at, inj_n in UF_CASES:
            def seed(patch) -> None:
                patch("arg_frames", struct.pack("<H", frames))
                patch("avail_now", struct.pack("<H", avail))
                patch("ready_ret", bytes((rret,)))
                patch("_uart_ring_head", bytes((head,)))
                patch("_uart_ring_tail", bytes((tail,)))
                patch("_net_uart_rx_error", bytes((err,)))
                patch("pump_tail", bytes((pump,)))
                patch("inject_at", struct.pack("<H", inj_at))
                patch("inject_bytes", struct.pack("<H", inj_n))
            ram = vec.run(seed, counter=40_000_000)
            assert (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")) == (
                ABI_SP,
                ABI_IX,
                ABI_IY,
            )
            out.append(
                (
                    ram.byte("_uart_ring_head"),
                    ram.byte("_uart_ring_tail"),
                    ram.byte("_net_uart_rx_error"),
                    ram.word("ready_calls"),
                    ram.word("read_calls"),
                    ram.word("wait_calls"),
                    ram.word("low_sp"),
                    ram.word("min_call_sp"),
                )
            )
        return out

    asm_vec = build_uf(tmp, f"uf_asm_{label}", asm_code)
    c_vec = build_uf(tmp, f"uf_c_{label}", c_code)
    want = run_all(c_vec)
    got = run_all(asm_vec)
    for case, g, w in zip(UF_CASES, got, want):
        assert g[:6] == w[:6], (label, case, g[:6], w[:6])
        assert g[6] >= w[6], (label, case, "stack deeper", g[6], w[6])
        assert g[7] >= w[7], (label, case, "call deeper", g[7], w[7])

    # Next-specific sanity: frames=0 keeps error; frames>0 clears error.
    if is_next:
        assert got[0][2] == 4 and got[1][2] == 0
    else:
        assert all(g[2] == c[5] for g, c in zip(got, UF_CASES))

    # Coverage
    cov_code, live = instrument_func(asm_code)
    cov_vec = build_uf(tmp, f"uf_cov_{label}", cov_code)
    hit = bytearray(COVER_SIZE)
    for frames, avail, rret, head, tail, err, pump, inj_at, inj_n in UF_CASES:
        def seed(patch) -> None:
            patch("arg_frames", struct.pack("<H", frames))
            patch("avail_now", struct.pack("<H", avail))
            patch("ready_ret", bytes((rret,)))
            patch("_uart_ring_head", bytes((head,)))
            patch("_uart_ring_tail", bytes((tail,)))
            patch("_net_uart_rx_error", bytes((err,)))
            patch("pump_tail", bytes((pump,)))
            patch("inject_at", struct.pack("<H", inj_at))
            patch("inject_bytes", struct.pack("<H", inj_n))
        ram = cov_vec.run(seed, counter=40_000_000)
        for i, b in enumerate(ram.data("cover", COVER_SIZE)):
            hit[i] |= b
    missed = [i for i in live if not seen(hit, i)]
    assert not missed, (label, "uart_flush missed markers", missed)

    mutants = UF_MUTANTS_COMMON + (UF_MUTANTS_NEXT if is_next else ())
    want_behav = [w[:6] for w in want]
    def run_behav(v: Vector):
        return [r[:6] for r in run_all(v)]
    caught = run_mutant_check(
        f"uf_{label}", asm_code, mutants, build_uf, run_behav, want_behav, tmp
    )
    a_sz = asm_vec.address("spectrum_uart_flush_end") - asm_vec.address(
        "_spectrum_uart_flush"
    )
    c_sz = c_vec.address("spectrum_uart_flush_end") - c_vec.address(
        "_spectrum_uart_flush"
    )
    max_a = ABI_SP - min(g[6] for g in got)
    max_c = ABI_SP - min(w[6] for w in want)
    return (
        f"uart_flush {len(UF_CASES)} cases, stack {max_a}<={max_c} B, "
        f"{len(live)} markers, {caught} mutants, ASM {a_sz} B vs C {c_sz} B"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_mc_inc_") as name:
        root = Path(name)
        for idx, (label, is_next, defines) in enumerate(TARGETS):
            tmp = root / str(idx)
            tmp.mkdir()
            print(f"[OK] {label}: " + test_uart_flush(label, is_next, defines, tmp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
