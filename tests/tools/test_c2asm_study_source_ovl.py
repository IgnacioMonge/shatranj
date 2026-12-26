#!/usr/bin/env python3
"""Compare source_impl.h helpers (STUDY_ASM_KERNELS=1 vs 0) across targets.

Tests request_packed, panel_rows, failure, move_text, io (callee), and pgn
compiled from review_ovl.c and review_pgn_ovl.c with OVERLAY_FLAGS across
Classic, Next, and SpectraNext (when SPXN_DIR has spxn.h).
"""

from __future__ import annotations

import re
import struct
import subprocess
import tempfile
from pathlib import Path

from c2asm_vectors import ALL_TARGETS, OVERLAY_FLAGS, Vector
from test_c2asm_mqtt_connect_inc_ovl import instrument_func, run_mutant_check
from test_c2asm_session_control_res import COVER_SIZE, seen
from test_c2asm_session_presence_res import helpers
from asm_harness import ROOT, required_tool

REVIEW_STJ = ROOT / "src/spectrum/overlay/review_ovl.c"
REVIEW_PGN = ROOT / "src/spectrum/overlay/review_pgn_ovl.c"

ABI_SP, ABI_IX, ABI_IY = 0xFEF0, 0x1234, 0x5C3A
STACK_LOW = 0xFE80
WS_SIZE = 460


def sdcc_helpers() -> str:
    directory = Path(required_tool("zcc")).parent.parent / "libsrc/l/sdcc"
    parts = [helpers()]
    for name in ("____sdcc_2_copy_src_mhl_dst_deix", "____sdcc_4_ldi_nosave_bc"):
        parts.append((directory / f"{name}.asm").read_text(encoding="ascii"))
    return "\n".join(parts)


def compile_ovl(source: Path, defines: tuple[str, ...], tmp: Path, name: str) -> str:
    out = tmp / name
    run = subprocess.run(
        [required_tool("zcc"), *OVERLAY_FLAGS, *defines, "-S", str(source), "-o", str(out)],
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
        matches = list(re.finditer(rf"^_{re.escape(name)}:\r?\n", asm, re.M))
        assert len(matches) == 1, f"missing {name} ({len(matches)})"
        body = asm[matches[0].end() :]
        for end in ("\n;\t---------------------------------", "\n\tSECTION IGNORE"):
            body = body.split(end, 1)[0]
        parts.append(f"_{name}:\n" + body + "\n")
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
            lbl = chunks[i][:-1]
            if lbl in needed:
                parts.append(f"{lbl}:\n{chunks[i + 1]}\n")
        joined = "".join(parts)
    return "\n".join(
        line
        for line in joined.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        and not line.lstrip().startswith("defc _spectrum_study_ws")
    )


def build_harness(has_pgn: bool) -> str:
    pgn_op = (
        """op_pgn:
    ld hl,(arg_16)
    push hl
    call _pgn
    pop bc
    ld a,l
    ld (ret_val),a
    jr finish
"""
        if has_pgn
        else ""
    )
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
    ld hl,_spectrum_study_ws
    ld de,_spectrum_study_ws + 1
    ld bc,{WS_SIZE - 1}
    ld (hl),0xaa
    ldir
    ld a,0xaa
    ld (ret_val),a
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}

    ld a,(op_kind)
    or a
    jr z,op_req
    dec a
    jr z,op_fail
    dec a
    jr z,op_panel
    dec a
    jr z,op_move
    dec a
    jr z,op_io
{("    jr op_pgn" if has_pgn else "    jp fail_bad")}

op_req:
    ld hl,(arg_16)
    call _request_packed
    ld a,l
    ld (ret_val),a
    jr finish

op_fail:
    ld a,(arg_8)
    ld l,a
    call _failure
    ld a,l
    ld (ret_val),a
    jr finish

op_panel:
    call _panel_rows
    jr finish

op_move:
    ld hl,(arg_16)
    push hl
    call _move_text
    pop bc
    jr finish

op_io:
    ; Put a 0x5a sentinel word on stack right above the pushed args.
    ld hl,0x5a5a
    push hl
    ld a,(arg_phase)
    push af
    inc sp
    ld hl,(arg_off_hi)
    push hl
    ld hl,(arg_off_lo)
    push hl
    ld hl,(arg_op_len)
    push hl
    call _io
    ld a,l
    ld (ret_val),a
    ; Callee popped 7 arg bytes; top of stack must be 0x5a5a.
    pop hl
    ld de,0x5a5a
    or a
    sbc hl,de
    jr nz,fail_bad
    jr finish

{pgn_op}
fail_bad:
    ld a,0xee
    ld (test_result),a
    ld sp,(harness_sp)
    ret

finish:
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

STACK_LOW EQU 0x{STACK_LOW:04x}
op_kind: defb 0
arg_8: defb 0
arg_phase: defb 0
arg_16: defw 0
arg_op_len: defw 0
arg_off_lo: defw 0
arg_off_hi: defw 0
_netchesszx_review_flags: defb 0
_spectrum_study_ws: defs {WS_SIZE}
ret_val: defb 0
low_sp: defw 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
harness_sp: defw 0
cover: defs {COVER_SIZE}
test_result: defb 255
"""


def cases_for(has_pgn: bool) -> list[dict]:
    cases = [
        # op 0: request_packed(action_phase)
        dict(op=0, arg16=0x0000),
        dict(op=0, arg16=0x0502),
        dict(op=0, arg16=0xFF0C),
        # op 1: failure(error)
        dict(op=1, arg8=0x00),
        dict(op=1, arg8=0x01),
        dict(op=1, arg8=0xFE),
        # op 2: panel_rows() across flag bits (0x10=NOTES, 0x20=INFO)
        dict(op=2, flags=0x00),
        dict(op=2, flags=0x0F),
        dict(op=2, flags=0x10),
        dict(op=2, flags=0x20),
        dict(op=2, flags=0x30),
        dict(op=2, flags=0xFF),
        # op 3: move_text(packed): from(0..63), to(0..63), promo(0..4), ctrl(bit15)
        dict(op=3, arg16=0 | (63 << 6) | (0 << 12)),
        dict(op=3, arg16=63 | (0 << 6) | (0 << 12)),
        dict(op=3, arg16=7 | (56 << 6) | (1 << 12)),
        dict(op=3, arg16=52 | (36 << 6) | (2 << 12)),
        dict(op=3, arg16=6 | (21 << 6) | (3 << 12) | 0x8000),
        dict(op=3, arg16=12 | (28 << 6) | (4 << 12) | 0x8000),
        # op 4: io(op, len, offset, phase) callee
        dict(op=4, op_len=0x0000, off=0x00000000, phase=0x00),
        dict(op=4, op_len=0x5002, off=0x12345678, phase=0x07),
        dict(op=4, op_len=0xFF08, off=0xDEADBEEF, phase=0xFF),
    ]
    if has_pgn:
        cases.extend(
            [
                dict(op=5, arg16=0x0000),
                dict(op=5, arg16=0x0502),
                dict(op=5, arg16=0xAAFF),
            ]
        )
    return cases


MUTANTS_COMMON = (
    (r"(_request_packed:\s+ld\s+de,_spectrum_study_ws \+ 198\s+ld\s+a,l\s+ld\s+\(de\),a\s+inc\s+de\s+ld\s+a,)2", r"\g<1>3"),
    (r"(_panel_rows:[\s\S]*?and\s+)0x30", r"\g<1>0x10"),
    (r"(_panel_rows:[\s\S]*?bit\s+5,c\s+ret\s+)z", r"\1nz"),
    (r"(_failure:[\s\S]*?ld\s+a,)8(\s+ld\s+\(_spectrum_study_ws \+ 201\),a)", r"\g<1>7\2"),
    (r"(_move_text:[\s\S]*?ld\s+hl,mt_promos - )1", r"\g<1>0"),
    (r"(mt_sq:[\s\S]*?ld\s+a,)0x38(\s+sub\s+c)", r"\g<1>0x39\2"),
    (r"(_io:[\s\S]*?ld\s+h,e\s+ld\s+l,)3", r"\g<1>4"),
    (r"(_io:[\s\S]*?pop\s+de\s+)dec\s+sp", r"\1nop"),
)

MUTANTS_PGN = MUTANTS_COMMON + (
    (r"(_pgn:[\s\S]*?ld\s+l,)12(\s+jp\s+_request_packed)", r"\g<1>11\2"),
)


def run_pair(
    source: Path, has_pgn: bool, label: str, defines: tuple[str, ...], tmp: Path
) -> str:
    funcs = ("request_packed", "panel_rows", "failure", "move_text", "io")
    if has_pgn:
        funcs = funcs + ("pgn",)
    asm_full = compile_ovl(source, (*defines, "-DSTUDY_ASM_KERNELS=1"), tmp, f"asm_{label}.asm")
    c_full = compile_ovl(source, (*defines, "-DSTUDY_ASM_KERNELS=0"), tmp, f"c_{label}.asm")
    asm_code = extract_funcs(asm_full, funcs)
    c_code = extract_funcs(c_full, funcs)
    assert "mt_sq:" in asm_code and "mt_sq:" not in c_code

    harness = build_harness(has_pgn)
    helper_asm = sdcc_helpers()

    def build(d: Path, name: str, body: str) -> Vector:
        return Vector(
            d,
            name,
            harness + "\nfn_start:\n" + body + "\nfn_end:\n" + helper_asm,
            ["__SDCC_IX"],
        )

    cases = cases_for(has_pgn)

    def run_all(vec: Vector) -> list[tuple]:
        out = []
        for c in cases:
            def seed(patch) -> None:
                patch("op_kind", bytes((c["op"],)))
                patch("arg_8", bytes((c.get("arg8", 0),)))
                patch("arg_16", struct.pack("<H", c.get("arg16", 0)))
                patch("arg_op_len", struct.pack("<H", c.get("op_len", 0)))
                off = c.get("off", 0)
                patch("arg_off_lo", struct.pack("<H", off & 0xFFFF))
                patch("arg_off_hi", struct.pack("<H", off >> 16))
                patch("arg_phase", bytes((c.get("phase", 0),)))
                patch("_netchesszx_review_flags", bytes((c.get("flags", 0),)))
            ram = vec.run(seed, counter=1_000_000)
            assert ram.byte("test_result") == 0, (label, source.name, c, ram.byte("test_result"))
            assert (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")) == (
                ABI_SP,
                ABI_IX,
                ABI_IY,
            )
            ws = ram.data("_spectrum_study_ws", WS_SIZE)
            ret = ram.byte("ret_val") if c["op"] in (0, 1, 4, 5) else 0xAA
            out.append((ret, ws, ram.word("low_sp")))
        return out

    asm_vec = build(tmp, f"asm_{label}", asm_code)
    c_vec = build(tmp, f"c_{label}", c_code)
    want = run_all(c_vec)
    got = run_all(asm_vec)
    for idx, (g, w) in enumerate(zip(got, want)):
        assert g[:2] == w[:2], (label, source.name, idx, cases[idx], g[0], w[0])
        assert g[2] >= w[2], (label, source.name, idx, "stack deeper", hex(g[2]), hex(w[2]))

    cov_code, live = instrument_func(asm_code)
    cov_vec = build(tmp, f"cov_{label}", cov_code)
    hit = bytearray(COVER_SIZE)
    for c in cases:
        def seed(patch) -> None:
            patch("op_kind", bytes((c["op"],)))
            patch("arg_8", bytes((c.get("arg8", 0),)))
            patch("arg_16", struct.pack("<H", c.get("arg16", 0)))
            patch("arg_op_len", struct.pack("<H", c.get("op_len", 0)))
            off = c.get("off", 0)
            patch("arg_off_lo", struct.pack("<H", off & 0xFFFF))
            patch("arg_off_hi", struct.pack("<H", off >> 16))
            patch("arg_phase", bytes((c.get("phase", 0),)))
            patch("_netchesszx_review_flags", bytes((c.get("flags", 0),)))
        ram = cov_vec.run(seed, counter=1_000_000)
        for i, b in enumerate(ram.data("cover", COVER_SIZE)):
            hit[i] |= b
    missed = [i for i in live if not seen(hit, i)]
    assert not missed, (label, source.name, "missed markers", missed)

    mutants = MUTANTS_PGN if has_pgn else MUTANTS_COMMON
    want_behav = [w[:2] for w in want]
    def run_behav(v: Vector):
        return [r[:2] for r in run_all(v)]
    caught = run_mutant_check(
        f"ss_{source.stem}_{label}", asm_code, mutants, build, run_behav, want_behav, tmp
    )
    a_sz = asm_vec.address("fn_end") - asm_vec.address("fn_start")
    c_sz = c_vec.address("fn_end") - c_vec.address("fn_start")
    assert a_sz < c_sz, (label, source.name, a_sz, c_sz)
    max_a = ABI_SP - min(g[2] for g in got)
    max_c = ABI_SP - min(w[2] for w in want)
    return (
        f"{source.stem} {label}: {len(cases)} cases, stack {max_a}<={max_c} B, "
        f"{len(live)} markers, {caught} mutants, ASM {a_sz} B vs C {c_sz} B"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_study_src_") as name:
        root = Path(name)
        for src, has_pgn in ((REVIEW_STJ, False), (REVIEW_PGN, True)):
            for idx, (label, _, defines) in enumerate(ALL_TARGETS):
                tmp = root / f"{src.stem}_{idx}"
                tmp.mkdir()
                print("[OK] " + run_pair(src, has_pgn, label, defines, tmp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
