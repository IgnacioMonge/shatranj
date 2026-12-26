#!/usr/bin/env python3
"""Compare resident board.c functions C vs ASM on Classic and Next.

Covers (BOARD_RES_ASM):
- spectrum_board_cells
- spectrum_board_snapshot_save (both RECOVERY direct copy and non-RECOVERY exec)
- spectrum_board_snapshot_restore
- spectrum_board_cell
- spectrum_board_is_legal_move_coords
- spectrum_board_resolve
- spectrum_board_check_state (with shared board_rules_exec)
- spectrum_board_apply_trusted_move_with_undo
- spectrum_board_undo_restore

Distinguishes _spectrum_overlay_exec vs _spectrum_overlay_exec_cached in the
call log, uses the production _netchesszx_asm_move_parse_coords behind a
logging/scrambling wrapper, checks overlay_context[0..7], boards, snapshot
buffers + guards, stack args, SP/IX/IY, peak stack depth <= C, branch markers,
and seeded ASM mutants.
"""

from __future__ import annotations

import random
import re
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_calls import COVER_SIZE, helpers, instrument, marker_lines, seen
from c2asm_vectors import TARGETS, Vector, compile_functions
from asm_harness import ROOT


def lowram(name: str) -> int:
    text = "".join(
        (ROOT / "src/spectrum" / h).read_text(encoding="utf-8")
        for h in ("lowram_map.h", "game_lowram.h")
    )
    return int(re.search(rf"#define {name} (0x[0-9a-fA-F]+)\b", text).group(1), 16)


CHESS_BOARD = lowram("NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR")
RULES_BOARD = lowram("NETCHESSZX_LOWRAM_RULES_BOARD_ADDR")
CONTEXT = lowram("NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR")

SOURCE = "src/spectrum/board/board.c"
FUNCTIONS = (
    "spectrum_board_cells",
    "spectrum_board_snapshot_save",
    "spectrum_board_snapshot_restore",
    "spectrum_board_cell",
    "spectrum_board_is_legal_move_coords",
    "spectrum_board_resolve",
    "spectrum_board_check_state",
    "spectrum_board_apply_trusted_move_with_undo",
    "spectrum_board_undo_restore",
)
(
    CELLS,
    SNAP_SAVE,
    SNAP_RESTORE,
    CELL,
    LEGAL_COORDS,
    RESOLVE,
    CHECK_STATE,
    APPLY_UNDO,
    UNDO_RESTORE,
) = range(9)

AREA = 0xFA00
AREA_SIZE = 128
LOG_BUF = 0xF000
LOG_MAX = 256
ARGS = 0xFEF0
ARGS_SIZE = 4
STACK_LOW = 0xFE00
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A


def parse_kernel() -> str:
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    body = text[
        text.index("_netchesszx_asm_move_parse_coords:") : text.index(
            "_netchesszx_asm_move_syntax_ok:"
        )
    ]
    return re.sub(
        r"(?<!\w)_netchesszx_asm_move_parse_coords(?!\w)", "k_move_parse", body
    ) + "\n"


def clean(body: str) -> str:
    body = body.split("\n\tSECTION ", 1)[0]
    return (
        "\n".join(
            line
            for line in body.splitlines()
            if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        )
        + "\n"
    )


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    names = FUNCTIONS if native else (*FUNCTIONS, "board_rules_exec")
    body = compile_functions(SOURCE, names, (*defines, f"-DBOARD_RES_ASM={native}"), tmp)
    if native:
        assert "\nboard_rules_exec:" in body and "batm_zero:" in body
    else:
        assert "\nboard_rules_exec:" not in body and "batm_zero:" not in body
    parts = []
    for name in names:
        label = f"_{name}:\n"
        part = label + body.split(label, 1)[1]
        for other in names:
            if other != name and f"_{other}:\n" in part:
                part = part.split(f"_{other}:\n", 1)[0]
        parts.append(clean(part) + f"{name}_end:\n    defb 0\n")
    return "".join(parts)


HARNESS = f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
ARGS EQU 0x{ARGS:04x}
AREA EQU 0x{AREA:04x}
LOG_BUF EQU 0x{LOG_BUF:04x}
CHESS EQU 0x{CHESS_BOARD:04x}
RULES EQU 0x{RULES_BOARD:04x}
CTX EQU 0x{CONTEXT:04x}

SECTION code_user
test_start:
    ld sp,0xfff0
    ld hl,case_chess
    ld de,CHESS
    ld bc,64
    ldir
    ld hl,case_rules
    ld de,RULES
    ld bc,64
    ldir
    ld hl,case_ctx
    ld de,CTX
    ld bc,8
    ldir
    ld hl,case_area
    ld de,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld hl,case_args
    ld de,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld a,(case_side)
    ld (_side_to_move),a
    ld a,(case_castle)
    ld (_castle_rights),a
    ld a,(case_ep)
    ld (_ep_square),a
    ld hl,LOG_BUF
    ld (log_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld a,(case_kind)
    add a,a
    ld e,a
    ld d,0
    ld hl,entry_table
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld (harness_sp),sp
    ld sp,ARGS
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld hl,(case_hl)
    ld a,(case_scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,a
entry_call:
    call 0
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld (ret_val),hl
    ld hl,STACK_LOW
scan:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    ld a,l
    cp 0xf0
    jr nz,scan
scanned:
    ld (low),hl
    ld hl,(log_ptr)
    ld de,LOG_BUF
    or a
    sbc hl,de
    ld (log_len),hl
    xor a
    ld (test_result),a
test_done:
    jp test_done
fail:
    ld (test_result),a
    jp test_done

log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    ld a,h
    cp 0x{((LOG_BUF + LOG_MAX) >> 8) + 1:02x}
    ld a,0xe4
    jp nc,fail
    pop hl
    ret

log_exec:
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld hl,CTX
    ld b,8
le_ctx:
    ld a,(hl)
    call log_a
    inc hl
    djnz le_ctx
    ld a,(exec_ret)
    ld l,a
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    add a,0x33
    ld (scr),a
    ret

_spectrum_overlay_exec:
    ld a,1
    jr log_exec
_spectrum_overlay_exec_cached:
    ld a,2
    jr log_exec

_netchesszx_asm_move_parse_coords:
    ld a,3
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    call k_move_parse
    ld a,(scr)
    ld b,a
    ld c,a
    add a,0x49
    ld (scr),a
    ret

entry_table:
    defw _spectrum_board_cells
    defw _spectrum_board_snapshot_save
    defw _spectrum_board_snapshot_restore
    defw _spectrum_board_cell
    defw _spectrum_board_is_legal_move_coords
    defw _spectrum_board_resolve
    defw _spectrum_board_check_state
    defw _spectrum_board_apply_trusted_move_with_undo
    defw _spectrum_board_undo_restore

_side_to_move: defb 0
_castle_rights: defb 0
_ep_square: defb 0
harness_sp: defw 0
log_ptr: defw 0
scr: defb 0
case_kind: defb 0
case_scr: defb 0
case_hl: defw 0
case_side: defb 0
case_castle: defb 0
case_ep: defb 0
exec_ret: defb 0
case_args: defs {ARGS_SIZE}
case_chess: defs 64
case_rules: defs 64
case_ctx: defs 8
case_area: defs {AREA_SIZE}

ret_val: defw 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_len: defw 0
test_result: defb 255
cover: defs {COVER_SIZE}
"""


def build(tmp: Path, name: str, bodies: str) -> Vector:
    vector = Vector(tmp, name, HARNESS + parse_kernel() + bodies + helpers(), ["__SDCC_IX"])
    assert 0x8000 + len(vector.original) <= LOG_BUF, hex(0x8000 + len(vector.original))
    return vector


def cases() -> list[dict]:
    rng = random.Random(0xB0A4D)
    out = []

    def mk(kind, hl=0, args=b"", area=b"", side=0, castle=15, ep=255, exec_ret=0x77):
        area_b = bytearray(rng.randrange(1, 256) for _ in range(AREA_SIZE))
        area_b[: len(area)] = area
        args_b = args.ljust(ARGS_SIZE, b"\xaa")
        out.append({
            "kind": kind, "scr": rng.randrange(256), "hl": hl,
            "args": bytes(args_b), "area": bytes(area_b),
            "chess": bytes(rng.choice(b"PNBRQKpnbrqk.") for _ in range(64)),
            "rules": bytes(rng.randrange(256) for _ in range(64)),
            "ctx": bytes(rng.randrange(256) for _ in range(8)),
            "side": side, "castle": castle, "ep": ep, "exec_ret": exec_ret,
        })

    mk(CELLS)
    mk(SNAP_SAVE, hl=AREA + 8, side=0, castle=0x0F, ep=0xFF)
    mk(SNAP_SAVE, hl=AREA + 16, side=1, castle=0x05, ep=20, exec_ret=0x55)
    mk(SNAP_RESTORE, hl=AREA + 8, exec_ret=0)
    mk(SNAP_RESTORE, hl=AREA + 12, exec_ret=1)

    for r, c in ((0, 0), (0, 7), (7, 0), (7, 7), (3, 4), (8, 0), (0, 8), (8, 8), (255, 255)):
        mk(CELL, args=bytes((r, c)))

    for f, t in ((0, 0), (0, 63), (63, 0), (12, 28), (64, 0), (0, 64), (64, 64), (255, 1)):
        mk(LEGAL_COORDS, args=bytes((f, t)), side=rng.randrange(2), castle=rng.randrange(16), ep=rng.choice((255, 16, 40)), exec_ret=rng.choice((0, 1)))

    for req in (b"\xff\x1c\x02", b"\x04\x06\x86", b"\x2f\x3e\x81", b"\x00\x3f\x05"):
        mk(RESOLVE, hl=AREA + 4, area=b"\x00\x00\x00\x00" + req, side=rng.randrange(2), castle=rng.randrange(16), ep=rng.choice((255, 24)), exec_ret=rng.choice((0, 0x8C)))

    for side, castle, ep, er in ((0, 15, 255, 0), (1, 3, 21, 1), (0, 0, 44, 2), (1, 12, 255, 3)):
        mk(CHECK_STATE, side=side, castle=castle, ep=ep, exec_ret=er)

    for mv, undo in (
        (b"e2e4\0", AREA + 32),
        (b"a8h1\0", AREA + 48),
        (b"h1a8q\0", 0),
        (b"e2e2\0", AREA + 32),
        (b"z1a2\0", AREA + 32),
        (b"e9a2\0", AREA + 32),
    ):
        mk(APPLY_UNDO, args=struct.pack("<HH", AREA, undo), area=mv, exec_ret=rng.choice((0, 1, 0x77)))

    mk(UNDO_RESTORE, hl=AREA + 24, exec_ret=0)
    mk(UNDO_RESTORE, hl=AREA + 40, exec_ret=1)
    return out


def run_all(vector: Vector, inputs: list[dict], want=None, strict: bool = True, byte_ret_kinds=(SNAP_RESTORE, CELL, LEGAL_COORDS, RESOLVE, CHECK_STATE, APPLY_UNDO, UNDO_RESTORE)):
    records, cover = [], bytearray(COVER_SIZE)
    for idx, case in enumerate(inputs):
        def seed(patch) -> None:
            patch("case_kind", bytes((case["kind"],)))
            patch("case_scr", bytes((case["scr"],)))
            patch("scr", bytes((case["scr"],)))
            patch("case_hl", struct.pack("<H", case["hl"]))
            patch("case_side", bytes((case["side"],)))
            patch("case_castle", bytes((case["castle"],)))
            patch("case_ep", bytes((case["ep"],)))
            patch("exec_ret", bytes((case["exec_ret"],)))
            patch("case_args", case["args"])
            patch("case_chess", case["chess"])
            patch("case_rules", case["rules"])
            patch("case_ctx", case["ctx"])
            patch("case_area", case["area"])

        try:
            ram = vector.run(seed, counter=5_000_000)
        except AssertionError:
            if strict:
                raise
            return None
        log_len = ram.word("log_len")
        ret = ram.word("ret_val")
        if case["kind"] in byte_ret_kinds:
            ret &= 0xFF
        elif case["kind"] == SNAP_SAVE:
            ret = 0
        rec = {
            "ret": ret,
            "chess": ram.data("CHESS", 64),
            "rules": ram.data("RULES", 64),
            "ctx": ram.data("CTX", 8),
            "area": ram.data("AREA", AREA_SIZE),
            "args": ram.data("ARGS", ARGS_SIZE),
            "abi": (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")),
            "low": ram.word("low"),
            "log": ram.ram[LOG_BUF : LOG_BUF + log_len],
        }
        if want is not None:
            exp = want[idx]
            for key in ("ret", "chess", "rules", "ctx", "area", "args", "log"):
                if rec[key] != exp[key]:
                    if strict:
                        raise AssertionError((case["kind"], key, rec[key], exp[key]))
                    return None
            if rec["abi"] != (ABI_SP, ABI_IX, ABI_IY) or exp["abi"] != (ABI_SP, ABI_IX, ABI_IY):
                if strict:
                    raise AssertionError(("abi", rec["abi"], exp["abi"]))
                return None
            if rec["low"] < exp["low"]:
                if strict:
                    raise AssertionError(("stack deeper", case["kind"], hex(rec["low"]), hex(exp["low"])))
                return None
        records.append(rec)
        for i, v in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= v
    return records, cover


def mutants_for(non_recovery: bool) -> list[tuple[str, str]]:
    muts = [
        (r"(ld\s+hl,0x0201\s+jp\s+)_spectrum_overlay_exec_cached", r"\1_spectrum_overlay_exec"),
        (r"(ld\s+hl,)0x0201", r"\g<1>0x0101"),
        (r"(cp\s+8\s+jr\s+)nc(,bcell_dot\s+inc\s+hl)", r"\1c\2"),
        (r"(ld\s+a,c\s+cp\s+8\s+jr\s+)nc(,bcell_dot)", r"\1c\2"),
        (r"(bcell_dot:\s+ld\s+l,)'.'", r"\g<1>'?'"),
        (r"(and\s+)0xc0(\s+jr\s+nz,bilm_no)", r"\g<1>0x80\2"),
        (r"(ld\s+b,)0(\s+jp\s+board_rules_exec)", r"\g<1>1\2"),
        (r"(bilm_no:\s+ld\s+l,)0", r"\g<1>1"),
        (r"(ld\s+b,)4(\s+jp\s+board_rules_exec)", r"\g<1>0\2"),
        (r"(ld\s+b,)1(\s+board_rules_exec:)", r"\g<1>0\2"),
        (r"(ld\s+hl,0x5fe0\s+ld\s+hl,0x5fe2|ld\s+a,\(_castle_rights\)\s+ld\s+\(hl\),a\s+inc\s+hl)", r"ld a,(_side_to_move)\n    ld (hl),a\n    inc hl"),
        (r"(and\s+l\s+inc\s+a\s+jr\s+)z(,batm_zero)", r"\1nz\2"),
        (r"(ld\s+hl,)0x0001(\s+jp\s+_spectrum_overlay_exec)", r"\g<1>0x0101\2"),
        (r"(ld\s+hl,0x0001\s+jp\s+)_spectrum_overlay_exec\b", r"\1_spectrum_overlay_exec_cached"),
        (r"(batm_zero:\s+ld\s+l,)0", r"\g<1>1"),
        (r"(ld\s+hl,)0x0301", r"\g<1>0x0201"),
        (r"(ld\s+hl,0x0301\s+jp\s+)_spectrum_overlay_exec\b", r"\1_spectrum_overlay_exec_cached"),
    ]
    if non_recovery:
        muts.append((r"(ld\s+hl,)0x0101(\s+jp\s+_spectrum_overlay_exec_cached)", r"\g<1>0x0201\2"))
    else:
        muts.append((r"(ld\s+bc,)64(\s+ldir)", r"\g<1>63\2"))
    return muts


def sizes(vector: Vector, names=FUNCTIONS) -> list[int]:
    return [
        vector.address(f"{name}_end") - vector.address(f"_{name}") for name in names
    ]


def run_target(label: str, defines: tuple[str, ...], tmp: Path, non_recovery: bool = False) -> str:
    if non_recovery:
        defines = tuple(d for d in defines if d != "-DNETCHESSZX_RECOVERY") + ("-UNETCHESSZX_RECOVERY",)
    inputs = cases()
    native = compile_variant(defines, 1, tmp / "asm")
    reference = compile_variant(defines, 0, tmp / "c")
    asm_vec = build(tmp, f"asm_{label}", native)
    c_vec = build(tmp, f"c_{label}", reference)
    want, _ = run_all(c_vec, inputs)
    got, _ = run_all(asm_vec, inputs, want)

    native_cov, native_live, _ = instrument(native, 0)
    ref_cov, ref_live, _ = instrument(reference, 0)
    _, hit_n = run_all(build(tmp, f"asm_cov_{label}", native_cov), inputs)
    _, hit_r = run_all(build(tmp, f"c_cov_{label}", ref_cov), inputs)
    missed = [i for i in native_live if not seen(hit_n, i)]
    assert not missed, (label, "ASM markers missed", marker_lines(native_cov, missed))
    missed_c = [i for i in ref_live if not seen(hit_r, i)]
    assert not missed_c, (label, "C markers missed", marker_lines(ref_cov, missed_c))

    caught = 0
    for n, (pattern, repl) in enumerate(mutants_for(non_recovery)):
        hits = re.findall(pattern, native)
        assert len(hits) == 1, (label, "mutant pattern not unique", pattern, len(hits))
        mutated = re.sub(pattern, repl, native, count=1)
        mvec = build(tmp, f"mut{n}_{label}", mutated)
        assert run_all(mvec, inputs, want, strict=False) is None, (
            label, "mutant survived", pattern,
        )
        caught += 1

    asm_sz, c_sz = sizes(asm_vec), sizes(c_vec, (*FUNCTIONS, "board_rules_exec"))
    max_d = max(ARGS - r["low"] for r in got)
    c_d = max(ARGS - r["low"] for r in want)
    tag = f"{label}-noRCV" if non_recovery else label
    return (
        f"[OK] {tag} board_res: {len(inputs)} cases, "
        f"{len(native_live)} ASM + {len(ref_live)} C markers, {caught} mutants, "
        f"total ASM {sum(asm_sz)}B / C {sum(c_sz)}B (peak stk {max_d}/{c_d}B)"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_board_res_") as name:
        root = Path(name)
        jobs_spec = [(label, defines, False) for label, _nxt, defines in TARGETS]
        # Also verify the !NETCHESSZX_RECOVERY snapshot_save overlay-exec path on Classic.
        jobs_spec.append(("Classic", TARGETS[0][2], True))
        with ThreadPoolExecutor(max_workers=len(jobs_spec)) as pool:
            jobs = []
            for idx, (label, defines, non_rcv) in enumerate(jobs_spec):
                tmp = root / str(idx)
                tmp.mkdir()
                jobs.append(pool.submit(run_target, label, defines, tmp, non_rcv))
            for job in jobs:
                print(job.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
