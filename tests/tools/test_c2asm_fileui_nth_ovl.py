#!/usr/bin/env python3
"""Compare fileui_close_dir() and fileui_nth_name() in fileui_ovl.c ASM vs C.

Compiles fileui_ovl.c with OVERLAY_FLAGS and FILEUI_ASM_KERNELS=1 vs 0 across
Classic (FILEUI & REVIEW_FILES), Next (FILEUI & REVIEW_FILES), and SpectraNext
(unified runtime mode when SPXN_DIR has spxn.h).

Every callee is wrapped to verify exact arguments/pointer identities, log call
sequences, scramble caller-saved registers, track minimum call SP, scan stack
sentinels, check SP/IX/IY preservation, hit every ASM branch marker, and catch
seeded mutants.
"""

from __future__ import annotations

import re
import struct
import tempfile
from pathlib import Path

from c2asm_vectors import (
    OVERLAY_FLAGS,
    SPXN_TARGETS,
    Vector,
    compile_functions,
)
from test_c2asm_mqtt_connect_inc_ovl import instrument_func, run_mutant_check
from test_c2asm_session_control_res import COVER_SIZE, seen
from test_c2asm_session_presence_res import helpers
from asm_harness import ROOT, required_tool
import subprocess

FILEUI_SRC = ROOT / "src/spectrum/overlay/fileui_ovl.c"

ABI_SP, ABI_IX, ABI_IY = 0xFEF0, 0x1234, 0x5C3A
STACK_LOW = 0xFE00
MAX_ENTRIES = 26
OUT_SIZE = 16


def compile_ovl_src(defines: tuple[str, ...], tmp: Path, name: str) -> str:
    out = tmp / name
    run = subprocess.run(
        [
            required_tool("zcc"),
            *OVERLAY_FLAGS,
            *defines,
            "-S",
            str(FILEUI_SRC),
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
    return out.read_text(encoding="utf-8")


def extract_funcs(asm: str, names: tuple[str, ...]) -> str:
    parts = []
    for name in names:
        label = f"_{name}:\n"
        assert asm.count(label) == 1, f"missing {name}"
        body = asm.split(label, 1)[1]
        for end in ("\n;\t---------------------------------", "\n\tSECTION IGNORE"):
            body = body.split(end, 1)[0]
        parts.append(label + body + "\n")
    joined = "".join(parts)
    return "\n".join(
        line
        for line in joined.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
    )


def build_harness(has_review: bool) -> str:
    push_pages = (
        "    ld hl,(arg_pages)\n    push hl\n"
        if has_review
        else ""
    )
    pop_pages = "    pop bc\n" if has_review else ""
    return f"""
SECTION code_user

test_start:
    di
    ld (harness_sp),sp
    ld sp,0x{ABI_SP:04x}
    ld hl,STACK_LOW
    ld de,STACK_LOW + 1
    ld bc,0x{ABI_SP - STACK_LOW - 1:04x}
    ld (hl),0xa5
    ldir
    ld hl,0x{ABI_SP:04x}
    ld (min_call_sp),hl
    ld hl,log_buf
    ld (log_ptr),hl
    ld hl,out_buf
    ld b,{OUT_SIZE}
    ld a,0x5a
init_out:
    ld (hl),a
    inc hl
    djnz init_out
    xor a
    ld (dir_idx),a
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}

    ld a,(call_close_only)
    or a
    jr z,do_nth
    call _fileui_close_dir
    jr record_ret

do_nth:
{push_pages}    ld hl,out_buf + 1
    push hl
    ld a,(arg_index)
    push af
    inc sp
    call _fileui_nth_name
    pop af
    inc sp
{pop_pages}
record_ret:
    ld a,l
    ld (ret_val),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld hl,STACK_LOW
    ld bc,0x{ABI_SP - STACK_LOW:04x}
    ld a,0xa5
scan_stack:
    cpi
    jr nz,stack_used
    jp pe,scan_stack
stack_used:
    dec hl
    ld (low_sp),hl
    ld hl,(log_ptr)
    ld de,log_buf
    or a
    sbc hl,de
    ld (log_len),hl
    xor a
    ld (test_result),a
test_done:
    ld sp,(harness_sp)
    ret

abi_fail:
    ld a,0xee
    ld (test_result),a
    jr test_done

_fileui_open_dir:
    call track_sp
    ld a,0x02
    call log_a
    ld a,(open_handle)
    ld (_esx_handle),a
    ld hl,(open_result)
    ld (_esx_result),hl
    xor a
    ld (dir_idx),a
    jp scramble_all

_fileui_next_entry:
    call track_sp
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (last_ent),de
    ld a,(dir_idx)
    ld hl,dir_count
    cp (hl)
    jr nc,ne_eof
    push af
    ld a,0x03
    call log_a
    pop af
    push af
    call log_a
    pop af
    inc a
    ld (dir_idx),a
    dec a
    ld l,a
    ld h,0
    ; offset = i * 24 = i * 3 * 8
    ld c,l
    ld b,h
    add hl,hl
    add hl,bc
    add hl,hl
    add hl,hl
    add hl,hl
    ld bc,dir_entries
    add hl,bc
    ld bc,24
    ldir
    ld l,1
    jp scramble_keep_l
ne_eof:
    ld a,0x03
    call log_a
    ld a,0xff
    call log_a
    ld l,0
    jp scramble_keep_l

_fileui_entry_stj:
    call track_sp
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,(last_ent)
    or a
    sbc hl,de
    jp nz,abi_fail
    ld hl,4
    add hl,sp
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld (last_name),bc
    ; log 0x04 and first 3 chars of ent+1
    ld a,0x04
    call log_a
    ld h,d
    ld l,e
    inc hl
    push hl
    push bc
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    pop de
    pop hl
    ld bc,8
    ldir
    xor a
    ld (de),a
    ld a,(dir_idx)
    dec a
    ld c,a
    ld b,0
    ld hl,entry_slots
    add hl,bc
    ld l,(hl)
    jp scramble_keep_l

_fileui_entry_review:
    call track_sp
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,(last_ent)
    or a
    sbc hl,de
    jp nz,abi_fail
    ld a,0x05
    call log_a
    ld h,d
    ld l,e
    inc hl
    ld a,(hl)
    call log_a
    ld a,(dir_idx)
    dec a
    ld c,a
    ld b,0
    ld hl,entry_rev_ok
    add hl,bc
    ld l,(hl)
    jp scramble_keep_l

_fileui_keep_newest:
    call track_sp
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,out_buf + 1
    or a
    sbc hl,de
    jp nz,abi_fail
    ld hl,4
    add hl,sp
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld hl,(last_name)
    or a
    sbc hl,bc
    jp nz,abi_fail
    ld a,0x06
    call log_a
    push de
    push bc
    ld h,b
    ld l,c
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    ld a,(de)
    call log_a
    pop bc
    pop de
    ld a,(de)
    or a
    jr z,kn_take
    ; compare stamp byte 2 to exercise keep-vs-overwrite
    ld h,b
    ld l,c
    inc hl
    inc hl
    inc de
    inc de
    ld a,(de)
    dec de
    dec de
    cp (hl)
    jr nc,kn_skip
kn_take:
    ld h,b
    ld l,c
    ld bc,9
    ldir
    ld l,1
    jp scramble_keep_l
kn_skip:
    ld l,0
    jp scramble_keep_l

; char *spectrum_append_text(char *dst, const char *src) __z88dk_callee
_spectrum_append_text:
    call track_sp
    pop bc
    pop de
    pop hl
    push bc
    push hl
    push de
    push hl
    ld hl,out_buf + 1
    or a
    sbc hl,de
    jp nz,abi_fail
    pop hl
    ld de,(last_ent)
    inc de
    or a
    sbc hl,de
    jp nz,abi_fail
    ld a,0x07
    call log_a
    pop de
    pop hl
    push hl
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    pop hl
sat_copy:
    ld a,(hl)
    ld (de),a
    or a
    jr z,sat_done
    inc hl
    inc de
    jr sat_copy
sat_done:
    ex de,hl
    jp scramble_keep_hl

_esx_fclose:
    call track_sp
    ld a,0x01
    call log_a
    ld hl,(close_post_result)
    ld (_esx_result),hl
    ld a,(close_ret)
    ld l,a
    jp scramble_keep_l

log_a:
    push hl
    push de
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop de
    pop hl
    ret

scramble_all:
    ld l,0x73
scramble_keep_l:
    ld h,0xa5
scramble_keep_hl:
    ld a,0x91
    ld bc,0x3141
    ld de,0x5926
    or a
    ret

track_sp:
    ld (tmp_sp),sp
    push hl
    push de
    ld hl,(tmp_sp)
    inc hl
    inc hl
    ld de,(min_call_sp)
    or a
    sbc hl,de
    jr nc,tsp_keep
    ld hl,(tmp_sp)
    inc hl
    inc hl
    ld (min_call_sp),hl
tsp_keep:
    pop de
    pop hl
    ret

STACK_LOW EQU 0x{STACK_LOW:04x}
call_close_only: defb 0
arg_index: defb 0
arg_pages: defw 0
_spectrum_fileui_used_mask: defw 0
_spectrum_fileui_review: defb 0
_esx_handle: defb 0
_esx_result: defw 0
open_handle: defb 0
open_result: defw 0
close_ret: defb 0
close_post_result: defw 0
dir_count: defb 0
dir_idx: defb 0
last_ent: defw 0
last_name: defw 0
entry_slots: defs {MAX_ENTRIES}
entry_rev_ok: defs {MAX_ENTRIES}
dir_entries: defs {MAX_ENTRIES * 24}
out_buf: defs {OUT_SIZE}
ret_val: defb 0
log_ptr: defw log_buf
log_len: defw 0
log_buf: defs 256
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


def make_entry(name_z: bytes, attr: int = 0) -> bytes:
    assert len(name_z) <= 13
    ent = bytearray(24)
    ent[0] = attr
    ent[1 : 1 + len(name_z)] = name_z
    ent[20] = 0x10
    return bytes(ent)


NEXT_HARNESS = f"""
SECTION code_user

test_start:
    di
    ld (harness_sp),sp
    ld sp,0x{ABI_SP:04x}
    ld hl,STACK_LOW
    ld de,STACK_LOW + 1
    ld bc,0x{ABI_SP - STACK_LOW - 1:04x}
    ld (hl),0xa5
    ldir
    ld hl,0x{ABI_SP:04x}
    ld (min_call_sp),hl
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    xor a
    ld (read_calls),a
    ld hl,0x1234
    ld (_esx_buf),hl
    ld hl,ent_buf
    push hl
    call _fileui_next_entry
    pop bc
    ld a,l
    ld (ret_val),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld hl,STACK_LOW
    ld bc,0x{ABI_SP - STACK_LOW:04x}
    ld a,0xa5
scan_stack:
    cpi
    jr nz,stack_used
    jp pe,scan_stack
stack_used:
    dec hl
    ld (low_sp),hl
    xor a
    ld (test_result),a
test_done:
    ld sp,(harness_sp)
    ret

_fileui_read_dir:
    ld (tmp_sp),sp
    push hl
    push de
    ld hl,(tmp_sp)
    inc hl
    inc hl
    ld de,(min_call_sp)
    or a
    sbc hl,de
    jr nc,frd_sp_ok
    ld hl,(tmp_sp)
    inc hl
    inc hl
    ld (min_call_sp),hl
frd_sp_ok:
    pop de
    pop hl
    ld hl,read_calls
    inc (hl)
    ld hl,(post_res)
    ld (_esx_result),hl
    ld hl,0xa55a
    ld a,0x91
    ld bc,0x3141
    ld de,0x5926
    or a
    ret

STACK_LOW EQU 0x{STACK_LOW:04x}
_esx_buf: defw 0
_esx_result: defw 0
post_res: defw 0
read_calls: defb 0
ent_buf: defs 24
ret_val: defb 0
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

NEXT_CASES = (0x0000, 0x0001, 0x00FF, 0xFF00, 0xFFFF)

NEXT_MUTANTS = (
    (r"(_fileui_next_entry:[\s\S]*?ld\s+a,h\s+or\s+l\s+)ret\s+z", r"\1nop"),
    (r"(_fileui_next_entry:[\s\S]*?inc\s+hl\s+ld\s+a,h\s+)or\s+l", r"\1and l"),
    (r"(_fileui_next_entry:[\s\S]*?inc\s+hl\s+ld\s+a,h\s+or\s+l\s+ld\s+l,0\s+)ret\s+z", r"\1nop"),
)


def run_next_entry(label: str, asm_full: str, c_full: str, tmp: Path) -> str:
    asm_code = extract_funcs(asm_full, ("fileui_next_entry",))
    c_code = extract_funcs(c_full, ("fileui_next_entry",))
    assert "inc\tl" in asm_code or "inc l" in asm_code
    helper_asm = helpers()

    def build(d: Path, name: str, body: str) -> Vector:
        return Vector(
            d, name, NEXT_HARNESS + "\nfn_start:\n" + body + "\nfn_end:\n" + helper_asm, ["__SDCC_IX"]
        )

    def run_all(vec: Vector) -> list[tuple]:
        want_buf = vec.address("ent_buf")
        out = []
        for res in NEXT_CASES:
            ram = vec.run(lambda patch: patch("post_res", struct.pack("<H", res)), counter=1_000_000)
            assert ram.byte("test_result") == 0
            assert (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")) == (
                ABI_SP, ABI_IX, ABI_IY
            )
            assert ram.word("_esx_buf") == want_buf
            out.append((ram.byte("ret_val"), ram.byte("read_calls"), ram.word("low_sp"), ram.word("min_call_sp")))
        return out

    asm_vec = build(tmp, f"fne_asm_{label}", asm_code)
    c_vec = build(tmp, f"fne_c_{label}", c_code)
    want = run_all(c_vec)
    got = run_all(asm_vec)
    for res, g, w in zip(NEXT_CASES, got, want):
        assert g[:2] == w[:2], (label, hex(res), g[:2], w[:2])
        assert g[2] >= w[2] and g[3] >= w[3], (label, hex(res), g, w)

    cov_code, live = instrument_func(asm_code)
    cov_vec = build(tmp, f"fne_cov_{label}", cov_code)
    hit = bytearray(COVER_SIZE)
    for res in NEXT_CASES:
        ram = cov_vec.run(lambda patch: patch("post_res", struct.pack("<H", res)), counter=1_000_000)
        for i, b in enumerate(ram.data("cover", COVER_SIZE)):
            hit[i] |= b
    missed = [i for i in live if not seen(hit, i)]
    assert not missed, (label, "next_entry missed markers", missed)

    want_b = [w[:2] for w in want]
    caught = run_mutant_check(
        f"fne_{label}", asm_code, NEXT_MUTANTS, build, lambda v: [r[:2] for r in run_all(v)], want_b, tmp
    )
    a_sz = asm_vec.address("fn_end") - asm_vec.address("fn_start")
    c_sz = c_vec.address("fn_end") - c_vec.address("fn_start")
    assert a_sz < c_sz, (label, a_sz, c_sz)
    return f"next_entry ASM {a_sz} B vs C {c_sz} B ({caught} mutants)"


CLOSE_CASES = (
    # (esx_result, close_ret, post_result)
    (0x0000, 0x00, 0x0000),
    (0x00FF, 0x00, 0xFFFF),
    (0xFF00, 0x00, 0x0000),
    (0xFFFF, 0x00, 0x0000),
    (0xFFFF, 0x01, 0x0000),
    (0xFFFF, 0x02, 0x0000),
    (0x0001, 0x01, 0x0000),
    (0x0001, 0xFF, 0x0000),
)


def game_cases():
    e_s1_old = (make_entry(b"01100000.STJ\0"), 1)
    e_s1_new = (make_entry(b"01900000.STJ\0"), 1)
    e_s1_mid = (make_entry(b"01500000.STJ\0"), 1)
    e_skip = (make_entry(b"README.PGN\0"), 0)
    e_s3 = (make_entry(b"03220000.STJ\0"), 3)
    e_s10 = (make_entry(b"10770000.STJ\0"), 10)
    return [
        # Out-of-range index on used_mask -> early return 0 without open_dir
        dict(review=0, mask=0x0000, index=0, pages=0, open_h=1, open_r=1, close_r=0, post_r=0, entries=[]),
        dict(review=0, mask=0x0400, index=0, pages=0, open_h=1, open_r=1, close_r=0, post_r=0, entries=[]),
        dict(review=0, mask=0x0001, index=1, pages=0, open_h=1, open_r=1, close_r=0, post_r=0, entries=[]),
        dict(review=0, mask=0x03FF, index=10, pages=0, open_h=1, open_r=1, close_r=0, post_r=0, entries=[]),
        # Open errors: handle==0 with result=0 vs 0xffff
        dict(review=0, mask=0x0001, index=0, pages=0, open_h=0, open_r=0x0000, close_r=0, post_r=0, entries=[]),
        dict(review=0, mask=0x0001, index=0, pages=0, open_h=0, open_r=0xFFFF, close_r=0, post_r=0, entries=[]),
        # Slot 1 found on 1st match; skip non-STJ; ignore older duplicate, overwrite newer duplicate
        dict(review=0, mask=0x0001, index=0, pages=0, open_h=1, open_r=1, close_r=0, post_r=0,
             entries=[e_skip, e_s3, e_s1_old, e_s1_new, e_s1_mid]),
        # Sparse mask slots 1 & 10 -> index=1 picks slot 10; mask 0x03FF index=9 picks slot 10
        dict(review=0, mask=0x0201, index=1, pages=0, open_h=2, open_r=1, close_r=0, post_r=0,
             entries=[e_s1_old, e_s3, e_s10]),
        dict(review=0, mask=0x03FF, index=9, pages=0, open_h=2, open_r=1, close_r=0, post_r=0,
             entries=[e_s10]),
        # Mask matches slot 3, missing in directory -> return 0
        dict(review=0, mask=0x0004, index=0, pages=0, open_h=1, open_r=1, close_r=0, post_r=0,
             entries=[e_s1_old, e_skip]),
        # Close error or walk result=0xffff at EOF -> return 0xff
        dict(review=0, mask=0x0001, index=0, pages=0, open_h=1, open_r=0xFFFF, close_r=0, post_r=0,
             entries=[e_s1_old]),
        dict(review=0, mask=0x0001, index=0, pages=0, open_h=1, open_r=1, close_r=1, post_r=0,
             entries=[e_s1_old]),
    ]


def review_cases():
    valid = [(make_entry(f"G{i:02d}.PGN\0".encode()), 1) for i in range(23)]
    noise = (make_entry(b"BAD.TXT\0"), 0)
    return [
        # Open errors
        dict(review=1, mask=0, index=0, pages=0, open_h=0, open_r=0, close_r=0, post_r=0, entries=[]),
        dict(review=1, mask=0, index=0, pages=0, open_h=0, open_r=0xFFFF, close_r=0, post_r=0, entries=[]),
        # pages=0, index=0 (skip noise, pick first)
        dict(review=1, mask=0, index=0, pages=0, open_h=1, open_r=1, close_r=0, post_r=0,
             entries=[noise, valid[0], valid[1]]),
        # pages=0, index=2 past end -> returns 0
        dict(review=1, mask=0, index=2, pages=0, open_h=1, open_r=1, close_r=0, post_r=0,
             entries=[valid[0], valid[1]]),
        # pages=2 -> skip 20 valid entries + noise, pick index=1 (valid[21])
        dict(review=1, mask=0, index=1, pages=2, open_h=1, open_r=1, close_r=0, post_r=0,
             entries=[noise] + valid),
        # 16-bit pages=0x0100 (low byte zero, high byte 1) checks high byte != 0
        dict(review=1, mask=0, index=0, pages=0x0100, open_h=1, open_r=1, close_r=0, post_r=0,
             entries=valid[:12]),
        # Close failure even after picking entry -> returns 0xff
        dict(review=1, mask=0, index=0, pages=0, open_h=1, open_r=1, close_r=1, post_r=0,
             entries=[valid[0]]),
        # Walk failure (esx_result=0xffff at EOF) -> returns 0xff
        dict(review=1, mask=0, index=5, pages=0, open_h=1, open_r=0xFFFF, close_r=0, post_r=0,
             entries=[valid[0]]),
    ]


def build_targets() -> list[tuple[str, bool, bool, tuple[str, ...]]]:
    targets = [
        (
            "Classic_FILEUI",
            True,
            False,
            ("-DNETCHESSZX_HIGH_SCRATCH", "-DNETCHESSZX_CLASSIC_BOOT"),
        ),
        (
            "Classic_REVIEW",
            False,
            True,
            ("-DNETCHESSZX_HIGH_SCRATCH", "-DNETCHESSZX_CLASSIC_BOOT", "-DFILEUI_REVIEW"),
        ),
        (
            "Next_FILEUI",
            True,
            False,
            ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"),
        ),
        (
            "Next_REVIEW",
            False,
            True,
            ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING", "-DFILEUI_REVIEW"),
        ),
    ]
    for label, _, defs in SPXN_TARGETS:
        targets.append((label, True, True, defs))
    return targets


def run_target(
    label: str, has_game: bool, has_review: bool, defines: tuple[str, ...], tmp: Path
) -> str:
    asm_full = compile_ovl_src((*defines, "-DFILEUI_ASM_KERNELS=1"), tmp, f"asm_{label}.asm")
    c_full = compile_ovl_src((*defines, "-DFILEUI_ASM_KERNELS=0"), tmp, f"c_{label}.asm")
    asm_code = extract_funcs(asm_full, ("fileui_close_dir", "fileui_nth_name"))
    c_code = extract_funcs(c_full, ("fileui_close_dir", "fileui_nth_name"))
    assert "fcd_not_ff:" in asm_code and "fnn_loop:" in asm_code
    assert "fnn_loop:" not in c_code

    harness = build_harness(has_review)
    helper_asm = helpers()

    def build(d: Path, name: str, body: str) -> Vector:
        return Vector(
            d,
            name,
            harness + "\nfn_start:\n" + body + "\nfn_end:\n" + helper_asm,
            ["__SDCC_IX"],
        )

    cases: list[tuple[str, dict]] = [("close", {"res": r, "cret": cr, "post": pr}) for r, cr, pr in CLOSE_CASES]
    if has_game and has_review:
        for c in game_cases():
            cases.append(("nth", c))
        for c in review_cases():
            cases.append(("nth", c))
    elif has_game:
        for c in game_cases():
            cases.append(("nth", c))
    else:
        for c in review_cases():
            cases.append(("nth", c))

    def run_all(vec: Vector) -> list[tuple]:
        out = []
        for kind, c in cases:
            if kind == "close":
                def seed(patch) -> None:
                    patch("call_close_only", b"\x01")
                    patch("_esx_result", struct.pack("<H", c["res"]))
                    patch("close_ret", bytes((c["cret"],)))
                    patch("close_post_result", struct.pack("<H", c["post"]))
            else:
                entries = c["entries"]
                assert len(entries) <= MAX_ENTRIES
                raw_ents = b"".join(e for e, _ in entries)
                flags_arr = bytes(v for _, v in entries)
                def seed(patch) -> None:
                    patch("call_close_only", b"\x00")
                    patch("_spectrum_fileui_review", bytes((c["review"],)))
                    patch("_spectrum_fileui_used_mask", struct.pack("<H", c["mask"]))
                    patch("arg_index", bytes((c["index"],)))
                    if has_review:
                        patch("arg_pages", struct.pack("<H", c["pages"]))
                    patch("open_handle", bytes((c["open_h"],)))
                    patch("open_result", struct.pack("<H", c["open_r"]))
                    patch("close_ret", bytes((c["close_r"],)))
                    patch("close_post_result", struct.pack("<H", c["post_r"]))
                    patch("dir_count", bytes((len(entries),)))
                    if raw_ents:
                        patch("dir_entries", raw_ents)
                    if flags_arr:
                        if c["review"]:
                            patch("entry_rev_ok", flags_arr)
                        else:
                            patch("entry_slots", flags_arr)
            ram = vec.run(seed, counter=40_000_000)
            assert ram.byte("test_result") == 0, (label, kind, c, ram.byte("test_result"))
            assert (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")) == (
                ABI_SP,
                ABI_IX,
                ABI_IY,
            )
            obuf = ram.data("out_buf", OUT_SIZE)
            # Guard byte at offset 0 stays untouched (0x5a).
            assert obuf[0] == 0x5A, (label, obuf.hex())
            llen = ram.word("log_len")
            lbuf = ram.data("log_buf", llen)
            out.append(
                (
                    ram.byte("ret_val"),
                    obuf,
                    lbuf,
                    ram.word("low_sp"),
                    ram.word("min_call_sp"),
                )
            )
        return out

    asm_vec = build(tmp, f"asm_{label}", asm_code)
    c_vec = build(tmp, f"c_{label}", c_code)
    want = run_all(c_vec)
    got = run_all(asm_vec)
    for idx, (g, w) in enumerate(zip(got, want)):
        assert g[:3] == w[:3], (label, idx, cases[idx], g[:3], w[:3])
        assert g[3] >= w[3], (label, idx, "stack deeper", hex(g[3]), hex(w[3]))
        assert g[4] >= w[4], (label, idx, "call sp deeper", hex(g[4]), hex(w[4]))

    # Coverage markers on ASM
    cov_code, live = instrument_func(asm_code)
    cov_vec = build(tmp, f"cov_{label}", cov_code)
    hit = bytearray(COVER_SIZE)
    for idx, (kind, c) in enumerate(cases):
        if kind == "close":
            def seed(patch) -> None:
                patch("call_close_only", b"\x01")
                patch("_esx_result", struct.pack("<H", c["res"]))
                patch("close_ret", bytes((c["cret"],)))
                patch("close_post_result", struct.pack("<H", c["post"]))
        else:
            entries = c["entries"]
            raw_ents = b"".join(e for e, _ in entries)
            flags_arr = bytes(v for _, v in entries)
            def seed(patch) -> None:
                patch("call_close_only", b"\x00")
                patch("_spectrum_fileui_review", bytes((c["review"],)))
                patch("_spectrum_fileui_used_mask", struct.pack("<H", c["mask"]))
                patch("arg_index", bytes((c["index"],)))
                if has_review:
                    patch("arg_pages", struct.pack("<H", c["pages"]))
                patch("open_handle", bytes((c["open_h"],)))
                patch("open_result", struct.pack("<H", c["open_r"]))
                patch("close_ret", bytes((c["close_r"],)))
                patch("close_post_result", struct.pack("<H", c["post_r"]))
                patch("dir_count", bytes((len(entries),)))
                if raw_ents:
                    patch("dir_entries", raw_ents)
                if flags_arr:
                    if c["review"]:
                        patch("entry_rev_ok", flags_arr)
                    else:
                        patch("entry_slots", flags_arr)
        ram = cov_vec.run(seed, counter=40_000_000)
        for i, b in enumerate(ram.data("cover", COVER_SIZE)):
            hit[i] |= b
    missed = [i for i in live if not seen(hit, i)]
    assert not missed, (label, "missed markers", missed)

    mutants: list[tuple[str, str]] = [
        (r"(_fileui_close_dir:\s+ld\s+hl,\(_esx_result\)\s+inc\s+hl\s+ld\s+a,h\s+)or\s+l", r"\1and l"),
        (r"(fcd_not_ff:\s+push\s+af\s+call\s+_esx_fclose\s+pop\s+af\s+)or\s+l", r"\1xor l"),
        (r"(\bld\s+\(hl\),)0\b", r"\g<1>1"),
        (r"(ld\s+a,\(_esx_handle\)\s+or\s+a\s+jr\s+)nz(,fnn_loop)", r"\1z\2"),
        (r"(call\s+_fileui_next_entry\s+pop\s+bc\s+ld\s+a,l\s+or\s+a\s+jr\s+)z(,fnn_done)", r"\1nz\2"),
        (r"(fnn_done:\s+call\s+_fileui_close_dir\s+ld\s+a,l\s+or\s+a\s+ld\s+l,0xff\s+jr\s+)nz(,fnn_ret)", r"\1z\2"),
    ]
    if has_game:
        mutants.extend([
            (r"(fnn_slot_next:\s+inc\s+b\s+ld\s+a,b\s+cp\s+)11", r"\g<1>10"),
            (r"(srl\s+h\s+rr\s+l\s+jr\s+)nc(,fnn_slot_next)", r"\1c\2"),
            (r"(fnn_game:[\s\S]*?cp\s+\(ix-34\)\s+jr\s+)nz(,fnn_loop)", r"\1z\2"),
        ])
    if has_review:
        mutants.extend([
            (r"(fnn_rev_pick:\s+ld\s+a,\(ix\+4\)\s+)dec\s+\(ix\+4\)", r"\1inc (ix+4)"),
            (r"(dec\s+\(ix-35\)\s+jr\s+)nz(,fnn_loop)", r"\1z\2"),
            (r"(dec\s+hl\s+ld\s+\(ix\+7\),l\s+ld\s+\(ix\+8\),h\s+ld\s+\(ix-35\),)10", r"\g<1>9"),
        ])

    want_behav = [w[:3] for w in want]
    def run_behav(v: Vector):
        return [r[:3] for r in run_all(v)]
    caught = run_mutant_check(
        f"fnn_{label}", asm_code, mutants, build, run_behav, want_behav, tmp
    )
    a_sz = asm_vec.address("fn_end") - asm_vec.address("fn_start")
    c_sz = c_vec.address("fn_end") - c_vec.address("fn_start")
    assert a_sz < c_sz, (label, a_sz, c_sz)
    max_a = ABI_SP - min(g[3] for g in got)
    max_c = ABI_SP - min(w[3] for w in want)
    ne_msg = run_next_entry(label, asm_full, c_full, tmp)
    return (
        f"{len(cases)} cases, stack {max_a}<={max_c} B, "
        f"{len(live)} markers, {caught} mutants, ASM {a_sz} B vs C {c_sz} B; {ne_msg}"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_fileui_nth_") as name:
        root = Path(name)
        for idx, (label, has_game, has_review, defs) in enumerate(build_targets()):
            tmp = root / str(idx)
            tmp.mkdir()
            print(f"[OK] {label}: " + run_target(label, has_game, has_review, defs, tmp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
