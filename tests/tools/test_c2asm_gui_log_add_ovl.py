#!/usr/bin/env python3
"""Run gui_log_add_move_ovl (src/spectrum/overlay/gui_log_ovl.c) as the
hand-written Z80 of Classic and Next and as its C (GUI_LOG_ADD_ASM=0) over
the three modes of the render byte: add a move, reserve the next row and
mark the last move. Both use the overlay's own kernels from
asm/overlay/gui_log/entry_gui_log.asm and must return the same value, leave
the same move log, row count, last ply and context, and make the same render
calls in the same order. The ASM may not reach deeper into the stack than the
C, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    SPXN_TARGETS,
    compile_module,
    link_and_run,
)
from asm_harness import ROOT

SOURCE = ROOT / "src/spectrum/overlay/gui_log_ovl.c"
ENTRY = ROOT / "asm/overlay/gui_log/entry_gui_log.asm"
ROWS = 7 * 32
TAIL = 6 + ROWS + 5  # return, count, last ply, stack mark, rows, context
CASES_PER_RUN = 72
STACK_LOW = 0xFE00  # sentinel page under the harness stack
# The C names the move log by its low-RAM address; the kernels get the same.
LOG_BASE = re.search(
    r"#define NETCHESSZX_LOWRAM_MOVE_LOG_ADDR (0x[0-9a-fA-F]+)",
    (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8"),
).group(1)

OPS = r"""
op_table:
    DEFW op_case

; DEFB seed, count, DEFW last ply, DEFB ctx[0..4]
op_case:
    ld hl, move_lines
    ld c, 'a'
    ld d, 7
seed_row:
    ld b, 32
seed_byte:
    ld (hl), c
    inc hl
    djnz seed_byte
    inc c
    dec d
    jr nz, seed_row
    call fetch
    or a
    jr z, seeded
    ld c, a                 ; 1: move columns, 2: with blank tails
    ld hl, move_lines + 2
    ld b, 14
seed_colon:
    ld (hl), ':'
    dec c
    jr z, seed_next
    push hl
    ld de, 7
    add hl, de
    ld a, ' '
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    pop hl
seed_next:
    inc c
    ld de, 18
    bit 0, b
    jr z, seed_step
    ld de, 14
seed_step:
    add hl, de
    djnz seed_colon
seeded:
    call fetch
    ld (_move_line_count), a
    call fetch_word
    ld (_last_ply_seen), de
    ld de, ctx
    ld b, 5
seed_ctx:
    call fetch
    ld (de), a
    inc de
    djnz seed_ctx
    ld hl, ctx
    ld de, ctx_copy
    ld bc, 5
    ldir
    ld hl, STACK_LOW
    ld b, 0
seed_stack:
    ld (hl), 0xa5
    inc hl
    djnz seed_stack
    ld hl, ctx
    ld bc, 0x5555
    ld de, 0x6666
    call _gui_log_add_move_ovl
    ld c, l
    ld hl, STACK_LOW
scan_stack:
    ld a, (hl)
    cp 0xa5
    jr nz, scanned
    inc l
    jr nz, scan_stack
scanned:
    ex de, hl
    ld a, 'E'
    call log_a
    ld a, c
    call log_a
    ld a, (_move_line_count)
    call log_a
    ld hl, (_last_ply_seen)
    call log_hl
    ex de, hl
    call log_hl
    ld hl, move_lines
    ld b, ROWS
    call log_block
    ld hl, ctx              ; the context must come back unchanged
    ld de, ctx_copy
    ld b, 5
diff_ctx:
    ld a, (de)
    xor (hl)
    call log_a
    inc hl
    inc de
    djnz diff_ctx
    jp next_op

; Renderer stubs: log the call (the row as an offset into the log) and
; return with every register changed.
_spectrum_render_move_at:
    ld a, 'M'
    call log_a
    ld de, move_lines
    or a
    sbc hl, de
    call log_hl
    jr render_trash
_spectrum_render_moves_scroll:
    ld a, 'S'
    call log_a
render_trash:
    ld hl, 0xdead
    ld d, h
    ld e, l
    ld b, h
    ld c, l
    xor a
    ret

_move_line_count: DEFB 0
_last_ply_seen: DEFW 0
ctx: DEFS 5
ctx_copy: DEFS 5
chat_clock_line_src: DEFB CLOCK
    DEFM "2:34 "
ply_none: DEFB 0
ply_1: DEFM "1", 0
ply_2: DEFM "2", 0
ply_text: DEFM "x9", 0
ply_40: DEFM "40 e4", 0
ply_41: DEFM "41", 0
move_short: DEFM "e4", 0
move_long: DEFM "Nbxd7+xyz", 0
"""

PLIES = ("ply_none", "ply_1", "ply_2", "ply_text", "ply_40", "ply_41")
MOVES = ("move_short", "move_long", "0")

# (pattern, replacement) inside gui_log_add_move_ovl's body: each mutant must
# change some record.
MUTANTS = (
    (r"(glam_reserve:\s+ld\s+a,c\s+and\s+)1", r"\g<1>2"),
    (r"(ld\s+hl,_move_line_count\s+)dec", r"\g<1>inc"),
    (r"inc(\s+hl\s+glam_ply:)", r"dec\1"),
    (r"(bit\s+)0(,l\s+jr\s+z,glam_black)", r"\g<1>1\2"),
    (r"(cp\s+)7(\s+jr\s+nc,glam_copy)", r"\g<1>6\2"),
    (r"(ld\s+\(hl\),)0", r"\g<1>1"),
    (r"(ld\s+de,)18", r"\g<1>17"),
    (r"(glam_render:\s+ld\s+a,c\s+)or", r"\g<1>xor"),
    (r"(ld\s+a,)6(\s+glam_line:)", r"\g<1>5\2"),
    (r"(glam_new_line:\s+cp\s+)7", r"\g<1>8"),
    (r"(call\s+)nz(,_spectrum_render_moves_scroll)", r"\g<1>z\2"),
    (r"(jr\s+)nc(,glam_add)", r"\g<1>c\2"),
    (r"(glam_black:\s+or\s+a\s+jr\s+)nz", r"\g<1>z"),
    (r"(ld\s+a,\(_move_line_count\)\s+cp\s+7\s+jr\s+)c(,glam_done)", r"\g<1>nc\2"),
)


def kernels() -> str:
    text = ENTRY.read_text(encoding="ascii")
    start = text.index("_gui_log_copy_move:")
    return text[start : text.index('INCLUDE "ui_layout.inc"', start)]


def cases() -> tuple[list[str], list[str]]:
    """Every case, and the sample the mutants run on."""
    add, reserve, mark = [], [], []
    for render in (0, 1, 0x3E):
        for count in (0, 1, 6, 7):
            for last in (0, 5, 6, 0xFFFF):
                for ply in PLIES:
                    for move in MOVES if render < 2 else MOVES[:1]:
                        add.append(
                            f"    DEFB 1, 0, {count}\n    DEFW {last}, {ply}, {move}\n"
                            f"    DEFB {render}"
                        )
    for render in (0x80, 0x81, 0xBE, 0xC1):
        for count in (0, 6, 7):
            reserve.append(
                f"    DEFB 1, 0, {count}\n    DEFW 5, ply_1, move_short\n    DEFB {render}"
            )
    for render in (0x40, 0x41):
        for seed in (0, 1, 2):
            for count in (0, 1, 7):
                for last in (0, 5, 6):
                    for suffix in (0, ord("+"), ord("#")):
                        mark.append(
                            f"    DEFB 1, {seed}, {count}\n    DEFW {last}\n"
                            f"    DEFB {suffix}, 0, 0, 0, {render}"
                        )
    return add + reserve + mark, add[::5] + reserve + mark[::5]


def records(log: bytes) -> list[tuple[bytes, bytes, int]]:
    """Per case: render calls, state after the call, lowest stack address."""
    out, pos = [], 0
    while pos < len(log):
        start = pos
        while log[pos] != ord("E"):
            pos += 3 if log[pos] == ord("M") else 1
        tail = log[pos + 1 : pos + 1 + TAIL]
        assert len(tail) == TAIL, pos
        out.append(
            (log[start:pos], tail[:4] + tail[6:], int.from_bytes(tail[4:6], "little"))
        )
        pos += 1 + TAIL
    return out


def run(tmp: Path, name: str, module: str, clock: int, chunk: list[str]):
    harness = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nROWS EQU {ROWS}\nmove_lines EQU {LOG_BASE}\n"
        f"STACK_LOW EQU 0x{STACK_LOW:04x}\nCLOCK EQU {clock}\n"
        + INTERPRETER
        + OPS
        + kernels()
        + "script:\n"
        + "\n".join(chunk)
        + "\n    DEFB 0\n"
    )
    log = link_and_run(tmp, name, module, harness, (), ("_gui_log_add_move_ovl",))
    return records(log)


def compare(asm: list, c: list, where: str) -> None:
    assert len(asm) == len(c), (where, len(asm), len(c))
    for index, (got, want) in enumerate(zip(asm, c)):
        assert got[:2] == want[:2], (
            where,
            index,
            got[0],
            want[0],
            got[1].hex(),
            want[1].hex(),
        )
        assert got[2] >= want[2], (where, index, hex(got[2]), hex(want[2]))
        assert want[1][0] == 1, (where, index)


def run_target(label: str, defines: tuple[str, ...]) -> None:
    script, probe = cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_gui_log_add_") as name:
        tmp = Path(name)
        asm = compile_module(SOURCE, tmp / "asm.asm", defines)
        c = compile_module(SOURCE, tmp / "c.asm", (*defines, "-DGUI_LOG_ADD_ASM=0"))
        assert "glam_new_line:" in asm and "_new_move_line:" not in asm
        assert "glam_new_line:" not in c and "_new_move_line:" in c
        events = b""
        for clock in (0, ord("1")):
            for start in range(0, len(script), CASES_PER_RUN):
                chunk = script[start : start + CASES_PER_RUN]
                got = run(tmp, f"asm{clock}_{start}", asm, clock, chunk)
                want = run(tmp, f"c{clock}_{start}", c, clock, chunk)
                compare(got, want, f"{label} clock {clock} cases {start}+")
                events += b"".join(record[0] for record in want)
        assert events.count(b"S") > 20 and events.count(b"M") > 200, events
        head, body = asm.split("_gui_log_add_move_ovl:", 1)
        want = [
            run(tmp, f"c_probe{start}", c, 0, probe[start : start + CASES_PER_RUN])
            for start in range(0, len(probe), CASES_PER_RUN)
        ]
        for n, (pattern, repl) in enumerate(MUTANTS):
            mutated, count = re.subn(pattern, repl, body, count=1)
            assert count == 1, ("mutant pattern missing", pattern)
            try:
                for index, start in enumerate(range(0, len(probe), CASES_PER_RUN)):
                    got = run(
                        tmp,
                        f"mutant{n}_{start}",
                        head + "_gui_log_add_move_ovl:" + mutated,
                        0,
                        probe[start : start + CASES_PER_RUN],
                    )
                    compare(got, want[index], "mutant")
            except AssertionError:
                continue
            raise AssertionError(f"{label}: mutant {pattern!r} survived")
    print(
        f"[OK] {label} GUI_LOG add move: ASM = C on {2 * len(script)} cases, "
        f"stack no deeper, {len(MUTANTS)} mutants caught"
    )


def main() -> None:
    run_target("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",))
    run_target("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"))
    for label, _, defines in SPXN_TARGETS:
        run_target(label, defines)


if __name__ == "__main__":
    main()
