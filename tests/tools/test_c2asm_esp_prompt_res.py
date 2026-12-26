#!/usr/bin/env python3
"""Compare wait_for_prompt() ASM vs C (src/spectrum/transport/esp_prompt.inc)."""

from __future__ import annotations

import struct
import tempfile
from pathlib import Path

from asm_harness import ROOT
from c2asm_vectors import ALL_TARGETS, OVERLAY_FLAGS, RESIDENT_FLAGS, Vector
from test_c2asm_mqtt_connect_inc_ovl import (
    ABI_IY,
    ABI_IX,
    ABI_SP,
    COVER_SIZE,
    MQTT_CONNECT_SRC,
    compile_src,
    extract_func,
    instrument_func,
    run_mutant_check,
)
from test_c2asm_session_control_res import seen
from test_c2asm_session_presence_res import helpers

ESP_AT_SRC = ROOT / "src/spectrum/transport/esp_at.c"

HARNESS = f"""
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
    call _wait_for_prompt
    ld a,l
    ld (ret_val),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld hl,STACK_LOW
wfp_scan:
    ld a,(hl)
    cp 0xa5
    jr nz,wfp_scanned
    inc hl
    ld a,l
    cp 0xf0
    jr nz,wfp_scan
wfp_scanned:
    ld (low_sp),hl
    xor a
    ld (test_result),a
test_done:
    jp test_done

_spectrum_uart_ready:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(ready_calls)
    inc hl
    ld (ready_calls),hl
    ld hl,(ready_left)
    ld a,h
    or l
    ld l,0
    jr z,wfp_scramble
    dec hl
    ld (ready_left),hl
    ld l,1
    jr wfp_scramble

_spectrum_uart_read:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(read_calls)
    inc hl
    ld (read_calls),hl
    ld hl,(rx_ptr)
    ld a,(hl)
    inc hl
    ld (rx_ptr),hl
    ld l,a
    jr wfp_scramble

_spectrum_uart_error:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(err_calls)
    inc hl
    ld (err_calls),hl
    ld a,(uart_err)
    ld l,a
    jr wfp_scramble

_net_wait_frame:
    ld (tmp_sp),sp
    call check_min_sp
    ld hl,(wait_calls)
    inc hl
    ld (wait_calls),hl
    ld hl,(inj_at)
    ld de,(wait_calls)
    or a
    sbc hl,de
    jr nz,wfp_scramble
    ld hl,(inj_ready)
    ld (ready_left),hl

wfp_scramble:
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

STACK_LOW EQU 0xfe00
arg_frames: defw 0
ready_left: defw 0
inj_at: defw 0
inj_ready: defw 0
uart_err: defb 0
ret_val: defb 0
ready_calls: defw 0
read_calls: defw 0
wait_calls: defw 0
err_calls: defw 0
min_call_sp: defw 0x{ABI_SP:04x}
tmp_sp: defw 0
low_sp: defw 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
harness_sp: defw 0
rx_ptr: defw rx_buf
rx_buf: defs 560
cover: defs {COVER_SIZE}
test_result: defb 255
"""

CASES = (
    # (frames, ready_left, inj_at, inj_ready, err, rx)
    (0, 5, 0, 0, 0, b">"),
    (1, 5, 0, 0, 0, b">"),
    (1, 5, 0, 0, 1, b">"),
    (1, 255, 0, 0, 0, b"a" * 254 + b">"),
    (1, 260, 0, 0, 0, b"a" * 255 + b">"),
    (2, 260, 0, 0, 0, b"b" * 255 + b">"),
    (3, 0, 2, 3, 0, b"xy>"),
    (2, 0, 0, 0, 0, b""),
    (2, 0, 0, 0, 1, b""),
    (0x0100, 0, 1, 2, 0, b"x>"),
)

MUTANTS_COMMON = (
    (r"(ld\s+a,h\s+or\s+l\s+)ret\s+z", r"\1nop"),
    (r"dec\s+hl(\s+push\s+hl\s+ld\s+b,255)", r"nop\1"),
    (r"ld\s+b,255", "ld b,254"),
    (r"cp\s+0x3e", "cp 0x3f"),
    (r"djnz\s+wfp_rx", "jr wfp_end_frame"),
)
MUTANTS_NEXT = (
    (r"(wfp_end_frame:.*?call\s+_spectrum_uart_error\s+ld\s+a,l\s+or\s+a\s+)jr\s+z,wfp_wait", r"\1jr nz,wfp_wait"),
    (r"(cp\s+0x3e.*?call\s+_spectrum_uart_error\s+ld\s+a,l\s+)sub\s+1", r"\1sub 2"),
)


def check_target(label: str, is_next: bool, defines: tuple[str, ...], tmp: Path) -> str:
    if label == "SpectraNext":
        src, flags = ESP_AT_SRC, RESIDENT_FLAGS
    else:
        src, flags = MQTT_CONNECT_SRC, OVERLAY_FLAGS
    asm_code = extract_func(
        compile_src(src, flags, (*defines, "-DESP_PROMPT_ASM=1"), tmp, f"wfp_asm_{label}.asm"),
        "wait_for_prompt",
    )
    c_code = extract_func(
        compile_src(src, flags, (*defines, "-DESP_PROMPT_ASM=0"), tmp, f"wfp_c_{label}.asm"),
        "wait_for_prompt",
    )
    assert "wfp_rx:" in asm_code and "wfp_rx:" not in c_code

    def build(d: Path, name: str, body: str) -> Vector:
        return Vector(d, name, HARNESS + body + helpers(), ["__SDCC_IX"])

    def run_all(vec: Vector) -> list[tuple]:
        out = []
        for frames, rleft, iat, irdy, err, rx in CASES:
            def seed(patch) -> None:
                patch("arg_frames", struct.pack("<H", frames))
                patch("ready_left", struct.pack("<H", rleft))
                patch("inj_at", struct.pack("<H", iat))
                patch("inj_ready", struct.pack("<H", irdy))
                patch("uart_err", bytes((err,)))
                patch("rx_buf", rx.ljust(560, b"\0")[:560])
            ram = vec.run(seed, counter=40_000_000)
            assert (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")) == (
                ABI_SP, ABI_IX, ABI_IY,
            )
            out.append(
                (
                    ram.byte("ret_val"),
                    ram.word("ready_calls"),
                    ram.word("read_calls"),
                    ram.word("wait_calls"),
                    ram.word("err_calls"),
                    ram.word("low_sp"),
                    ram.word("min_call_sp"),
                )
            )
        return out

    asm_vec = build(tmp, f"wfp_asm_{label}", asm_code)
    c_vec = build(tmp, f"wfp_c_{label}", c_code)
    want = run_all(c_vec)
    got = run_all(asm_vec)
    for case, g, w in zip(CASES, got, want):
        assert g[:5] == w[:5], (label, case, g[:5], w[:5])
        assert g[5] >= w[5], (label, case, "stack deeper", g[5], w[5])
        assert g[6] >= w[6], (label, case, "call deeper", g[6], w[6])

    cov_code, live = instrument_func(asm_code)
    cov_vec = build(tmp, f"wfp_cov_{label}", cov_code)
    hit = bytearray(COVER_SIZE)
    for frames, rleft, iat, irdy, err, rx in CASES:
        def seed(patch) -> None:
            patch("arg_frames", struct.pack("<H", frames))
            patch("ready_left", struct.pack("<H", rleft))
            patch("inj_at", struct.pack("<H", iat))
            patch("inj_ready", struct.pack("<H", irdy))
            patch("uart_err", bytes((err,)))
            patch("rx_buf", rx.ljust(560, b"\0")[:560])
        ram = cov_vec.run(seed, counter=40_000_000)
        for i, b in enumerate(ram.data("cover", COVER_SIZE)):
            hit[i] |= b
    missed = [i for i in live if not seen(hit, i)]
    assert not missed, (label, "wait_for_prompt missed markers", missed)

    mutants = MUTANTS_COMMON + (MUTANTS_NEXT if is_next else ())
    want_behav = [w[:5] for w in want]
    caught = run_mutant_check(
        f"wfp_{label}", asm_code, mutants, build, lambda v: [r[:5] for r in run_all(v)], want_behav, tmp
    )
    a_sz = asm_vec.address("wait_for_prompt_end") - asm_vec.address("_wait_for_prompt")
    c_sz = c_vec.address("wait_for_prompt_end") - c_vec.address("_wait_for_prompt")
    return f"wait_for_prompt {len(CASES)} cases, {len(live)} markers, {caught} mutants, ASM {a_sz} B vs C {c_sz} B"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_esp_prompt_") as name:
        root = Path(name)
        for idx, (label, is_next, defines) in enumerate(ALL_TARGETS):
            tmp = root / str(idx)
            tmp.mkdir()
            print(f"[OK] {label}: " + check_target(label, is_next, defines, tmp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
