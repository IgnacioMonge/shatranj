#!/usr/bin/env python3
"""Run the board cursor cluster of src/spectrum/ui/board_interaction.c
(cursor_hide, cursor_show, cursor_move, spectrum_ux_board_activate and the
cursor_redraw_square they share) as the hand-written Z80 of Classic and Next
and as its C (BOARD_CURSOR_ASM=0). Every callee is a stub that logs its id,
its arguments and selected_position, may rewrite selected_position by script
(spectrum_ux_move_intent re-enters cursor_hide in production), and returns a
scripted value with the other registers scrambled. Both must return the same
value, make the same calls in the same order and leave the same selection.
The ASM may not reach deeper into the stack than the C, and seeded mutants
must fail. test_ux_interaction.c checks the C moves on every cell."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import ALL_TARGETS as TARGETS, Vector, compile_functions
from test_c2asm_session_presence_res import helpers
from asm_harness import required_tool, z88dk_sources

SOURCE = "src/spectrum/ui/board_interaction.c"
ENTRIES = ("cursor_hide", "cursor_show", "cursor_move", "spectrum_ux_board_activate")
SHARED = ("cursor_request_hints", "redraw_cell")  # C in both builds
BATCH = 160
BOOLS, POKES, LOG_N = 6, 16, 16
# entry, key, selection, poke pool (2 cells), cursor, bools, pending, intent, pokes
SEED = 1 + 1 + 2 + 4 + 2 + BOOLS + 2 + 1 + POKES
LOG = 7 * LOG_N  # id, two argument words, selected_position at entry
# return, selection, calls, cursor, log, low SP, SP IX IY
RECORD = 1 + 2 + 1 + 2 + LOG + 2 + 6
ABI = b"\x00\xff\x34\x12\x3a\x5c"
NONE = 0xFFFF

# Callee ids in the log.
FLIPPED, NAVIGATE, TURN, PENDING, SELECTABLE, NOTICE, INTENT = range(1, 8)
CLEAR, SHOW, REDRAW, MARK, COORDS = range(8, 13)

HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
cursor_case:
    ld hl,(case_ptr)
    ld de,seed_entry
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld hl,(seed_sel)
    ld (_selected_position),hl
    ld hl,(seed_cursor)
    ld (_cell_cursor),hl
    ld hl,q_bool
    ld (p_bool),hl
    ld hl,q_poke
    ld (p_poke),hl
    ld hl,rec_log
    ld (log_ptr),hl
    ld hl,rec_count
    ld b,{LOG + 3}
clear_log:
    ld (hl),0
    inc hl
    djnz clear_log
    ld hl,0x1d2b
    ld (junk),hl
    ld hl,0xfe00
    ld b,0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld ix,0x1234
    ld iy,0x5c3a
    ld bc,0x5555
    ld de,0x6666
    ld a,(seed_key)
    ld l,a
    ld h,0x99
    ld a,(seed_entry)
    or a
    jr nz,not_hide
    call _cursor_hide
    jr called
not_hide:
    dec a
    jr nz,not_show
    call _cursor_show
    jr called
not_show:
    dec a
    jr nz,not_move
    call _cursor_move
    jr called
not_move:
    call _spectrum_ux_board_activate
called:
    ld a,l
    ld (rec_ret),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,(_selected_position)
    ld (rec_sel),hl
    ld hl,(_cell_cursor)
    ld (rec_cursor),hl
    ld hl,0xfe00
    ld b,0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (stack_low),hl
    ld hl,rec_ret
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jp nz,cursor_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

_spectrum_gui_is_board_flipped:
    ld a,{FLIPPED}
    jr stub_bool
_spectrum_ux_can_navigate:
    ld a,{NAVIGATE}
    jr stub_bool
_spectrum_ux_local_turn:
    ld a,{TURN}
stub_bool:
    call log_none
    call pop_bool
    jp ret_l
_spectrum_ux_move_pending:
    ld a,{PENDING}
    call log_none
    ld hl,(q_pend)
    jp ret_hl
_spectrum_ux_selectable:
    ex de,hl
    ld bc,0
    ld a,{SELECTABLE}
    call log_entry
    call pop_bool
    jp ret_l
_spectrum_ux_selection_notice:
    ld a,{NOTICE}
    jr stub_hl
_spectrum_ux_move_intent:
    call stack_word
    ld hl,4
    add hl,sp
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld a,{INTENT}
    call log_entry
    ld a,(q_intent)
    ld l,a
    jp ret_l
_movement_hints_clear:
    ld a,{CLEAR}
    jr stub_void
_movement_hints_show:
    ld a,{SHOW}
stub_hl:
    ex de,hl
    ld bc,0
    call log_entry
    jp scramble
_spectrum_gui_redraw_square:
    call stack_word
    ld bc,0
    ld a,{REDRAW}
    call log_entry
    jp scramble
_spectrum_gui_mark_cursor:
    call stack_word
    ld hl,4
    add hl,sp
    ld c,(hl)
    ld b,0
    ld a,{MARK}
    call log_entry
    pop hl                              ; callee: drop row, col, selected
    inc sp
    inc sp
    inc sp
    push hl
    jp scramble
_spectrum_gui_clear_cursor_coords:
    ld a,{COORDS}
stub_void:
    call log_none
    jp scramble

; DE = the stack word over the stub return address.
stack_word:
    ld hl,4
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ret

log_none:
    ld de,0
    ld b,d
    ld c,d
; A = id, DE and BC = arguments. Logs them with selected_position, then
; applies the scripted poke: 1 none, 2 and 3 the pool cells.
log_entry:
    push hl
    push af
    ld hl,rec_count
    ld a,(hl)
    cp {LOG_N}
    jr c,log_room
    ld (hl),0xff
    pop af
    jr log_poke
log_room:
    inc (hl)
    pop af
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl
    ld a,(_selected_position)
    ld (hl),a
    inc hl
    ld a,(_selected_position + 1)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
log_poke:
    ld hl,(p_poke)
    ld a,(hl)
    inc hl
    ld (p_poke),hl
    or a
    jr z,log_done
    ld hl,0xffff
    dec a
    jr z,log_set
    ld hl,(seed_pool)
    dec a
    jr z,log_set
    ld hl,(seed_pool + 2)
log_set:
    ld (_selected_position),hl
log_done:
    pop hl
    ret

pop_bool:
    ld hl,(p_bool)
    ld a,(hl)
    inc hl
    ld (p_bool),hl
    ld l,a
    ret

ret_l:
    ld a,l
    ld (stub_tmp),a
    call scramble
    ld a,(stub_tmp)
    ld l,a
    ld a,b
    ret
ret_hl:
    ld (stub_tmp),hl
    call scramble
    ld hl,(stub_tmp)
    ret

; Scramble A, BC, DE, HL and the flags.
scramble:
    ld hl,(junk)
    ld de,0x3b5d
    add hl,de
    ld (junk),hl
    ld b,h
    ld c,l
    ld d,l
    ld e,h
    ld a,h
    xor l
    ret

_selected_position: defw 0
_cell_cursor: defw 0
seed_entry: defb 0
seed_key: defb 0
seed_sel: defw 0
seed_pool: defs 4
seed_cursor: defw 0
q_bool: defs {BOOLS}
q_pend: defw 0
q_intent: defb 0
q_poke: defs {POKES}
poke_spill: defs 32
stale_sel: defw 0
rec_ret: defb 0
rec_sel: defw 0
rec_count: defb 0
rec_cursor: defw 0
rec_log: defs {LOG}
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
p_bool: defw 0
p_poke: defw 0
log_ptr: defw 0
stub_tmp: defw 0
junk: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""

# (pattern, replacement), or a tuple of them, in the ASM text. Every pattern
# must match exactly once. Mutants change one branch, constant or read.
MUTANTS = (
    # cursor_hide
    (r"(and\s+l\s+inc\s+a\s+jr\s+)z(,bcur_hide_cell)", r"\g<1>nz\2"),
    (r"(sbc\s+hl,de\s+jr\s+)nz(,bcur_hide_cell)", r"\g<1>z\2"),
    (r"(jr\s+nz,bcur_hide_cell\s+)inc\s+a", r"\g<1>nop"),
    (r"(call\s+)z(,_redraw_cell)", r"\g<1>nz\2"),
    (r"(ld\s+hl,)0xffff", r"\g<1>0xfeff"),
    (r"(clear_cursor_coords\s+ld\s+hl,)\(_selected_position\)", r"\g<1>(seed_sel)"),
    (r"(pop\s+de\s+push\s+de\s+ld\s+hl,)\(_selected_position\)", r"\g<1>(seed_sel)"),
    # cursor_move
    (r"(or\s+a\s+pop\s+hl\s+ret\s+)z", r"\g<1>nz"),
    (r"(sub\s+)0x81", r"\g<1>0x80"),
    (r"(jr\s+)z(,bcur_direction)", r"\g<1>nz\2"),
    (r"(xor\s+)1(\s+bcur_direction:)", r"\g<1>2\2"),
    (r"(bit\s+)0(,a)", r"\g<1>1\2"),
    (r"(jr\s+)z(,bcur_axis)", r"\g<1>nz\2"),
    (r"(jr\s+)c(,bcur_step)", r"\g<1>nc\2"),
    (r"(bit\s+)3(,a)", r"\g<1>2\2"),
    (r"(ret\s+nz\s+)ld\s+\(hl\),a", r"\g<1>nop"),
    (r"(push\s+hl\s+)ex\s+de,hl(\s+call\s+bcur_redraw_square)", r"\g<1>nop\2"),
    (
        r"(call\s+bcur_redraw_square\s+)call\s+_cursor_request_hints(\s+call\s+_spectrum_ux_move_pending)",
        r"\g<1>nop\2",
    ),
    (r"(pop\s+de\s+ld\s+a,)h(\s+or\s+l\s+ret\s+nz)", r"\g<1>l\2"),
    (r"(or\s+l\s+ret\s+)nz", r"\g<1>z"),
    (r"jr\s+z(,bcur_mark_sel\s+jr\s+bcur_show_cell)", r"jr nz\1"),
    # cursor_show
    (
        r"(_cursor_show:\s+call\s+_spectrum_ux_can_navigate\s+ld\s+a,l\s+or\s+a\s+ret\s+)z",
        r"\g<1>nz",
    ),
    (r"(or\s+a\s+sbc\s+hl,de\s+jr\s+)z(,bcur_mark_sel)", r"\g<1>nz\2"),
    (
        r"(add\s+hl,de\s+ld\s+a,h\s+and\s+l\s+inc\s+a\s+jr\s+)z(,bcur_show_cell)",
        r"\g<1>nz\2",
    ),
    (r"(ex\s+de,hl\s+call\s+)bcur_mark_sel(\s+pop\s+de)", r"\g<1>bcur_mark\2"),
    # Same calls and state, two bytes deeper: only the stack check sees it.
    (
        r"(push\s+de\s+ex\s+de,hl\s+call\s+bcur_mark_sel\s+pop\s+de)",
        r"push bc\n\1\n pop bc",
    ),
    (r"(bcur_show_cell:\s+)xor\s+a", r"\g<1>ld a,1"),
    # cursor_redraw_square and the mark tail
    (
        r"(bcur_redraw_square:(?:\s*;[^\n]*)?\s+push\s+hl\s+call\s+)_redraw_cell",
        r"\g<1>_movement_hints_clear",
    ),
    (r"(_spectrum_ux_local_turn\s+pop\s+de\s+ld\s+a,l\s+or\s+a\s+ret\s+)z", r"\g<1>nz"),
    (r"(sbc\s+hl,de\s+ret\s+)nz(\s+bcur_mark_sel:)", r"\g<1>z\2"),
    (r"(bcur_mark_sel:(?:\s*;[^\n]*)?\s+ld\s+a,)1", r"\g<1>2"),
    (r"push\s+af\s+inc\s+sp\s+push\s+de", r"push de\n push af\n inc sp"),
    # spectrum_ux_board_activate
    (r"(inc\s+a\s+jr\s+)nz(,bact_selected)", r"\g<1>z\2"),
    (r"(jr\s+)z(,bact_notice)", r"\g<1>nz\2"),
    (r"(bact_select:\s+)ld\s+\(_selected_position\),de", r"\g<1>nop"),
    (
        r"(bact_select:\s+ld\s+\(_selected_position\),de\s+push\s+de\s+)call\s+_cursor_request_hints",
        r"\g<1>nop",
    ),
    (r"(bact_one:\s+ld\s+l,)1", r"\g<1>2"),
    (r"(sbc\s+hl,de\s+jr\s+)z(,bact_deselect)", r"\g<1>nz\2"),
    (r"(jr\s+)z(,bact_send)", r"\g<1>nz\2"),
    (
        r"(push\s+de\s+call\s+_movement_hints_clear\s+)ld\s+hl,\(_selected_position\)",
        r"\g<1>ex de,hl",
    ),
    (r"(_movement_hints_clear\s+)call\s+bcur_none(\s+pop\s+hl)", r"\g<1>nop\2"),
    (
        r"(bact_send:\s+ld\s+hl,\(_selected_position\)\s+)push\s+de\s+push\s+hl",
        r"\g<1>push hl\n push de",
    ),
    (r"(cp\s+)3", r"\g<1>2"),
    (r"(or\s+a\s+ret\s+)z(\s+dec\s+a)", r"\g<1>nz\2"),
    (r"(ld\s+hl,\(_selected_position\)\s+jr\s+)nz(,bact_accept)", r"\g<1>z\2"),
    (
        r"(call\s+bcur_redraw_square\s+)call\s+_cursor_request_hints(\s+jr\s+bact_show)",
        r"\g<1>nop\2",
    ),
    (r"(bact_accept:\s+call\s+_redraw_cell\s+)call\s+bcur_none", r"\g<1>nop"),
    # The re-entry hazard: keep the selection from before the move intent.
    (
        (
            r"call\s+_spectrum_ux_move_intent\s+pop\s+af\s+pop\s+af",
            r"call _spectrum_ux_move_intent\n ld a,l\n pop hl\n ld (stale_sel),hl\n"
            r" pop hl\n ld l,a",
        ),
        (r"(dec\s+a\s+)ld\s+hl,\(_selected_position\)", r"\g<1>ld hl,(stale_sel)"),
    ),
)


def cases() -> list[bytes]:
    rng = random.Random(0xB0C5)

    def cell() -> int:
        return rng.randrange(8) | rng.randrange(8) << 8

    out = []
    for index in range(24 * BATCH):
        entry = (0, 1, 2, 3, 3)[index % 5]
        c1 = cell()
        c2 = rng.choice((cell(), c1 ^ 0x0100, c1 ^ 0x0001, c1 ^ 0x0700, NONE, 0, c1))
        sel = rng.choice(
            (
                NONE,
                NONE,
                c1,
                c1,
                c2,
                0xFF00 | (c1 & 0xFF),
                0x00FF | (c1 & 0xFF00),
                0xFFFE,
                0xFEFF,
            )
        )
        cursor = rng.choice((c1, c1, c2, sel))
        if entry == 2:
            cursor = c1
            if rng.random() < 0.4:  # perhaps the square the cursor moves to
                axis = rng.choice((1, 0x100))
                sel = (c1 + rng.choice((axis, -axis))) & NONE
        bools = [rng.choice((0, 1, 1, 1, 0x80, 0xFF, 2)) for _ in range(BOOLS)]
        if entry == 3 and index % 10 == 4:  # a move: selected, another cell, not ours
            sel, cursor, bools[0] = c1, c2 if c2 != c1 else c1 ^ 0x0101, 0
        pokes = [
            rng.choice((1, 2, 3)) if rng.random() < 0.1 else 0 for _ in range(POKES)
        ]
        out.append(
            bytes((entry, 0x81 + rng.randrange(4)))
            + sel.to_bytes(2, "little")
            + c1.to_bytes(2, "little")
            + c2.to_bytes(2, "little")
            + cursor.to_bytes(2, "little")
            + bytes(bools)
            + rng.choice((0, 0, 0, 1, 0x100, NONE)).to_bytes(2, "little")
            + bytes((rng.choice((0, 1, 2, 3, 1, 2, 3, 4, 0xFF, 0x80)),))
            + bytes(pokes)
        )
        assert len(out[-1]) == SEED
    return out


def build(tmp: Path, name: str, functions: str) -> Vector:
    functions = "\n".join(
        line
        for line in functions.splitlines()
        if not line.lstrip().upper().startswith("EXTERN ")
    )
    (copy,) = z88dk_sources(
        required_tool("z80asm"), "l/sdcc", ("____sdcc_2_copy_src_mhl_dst_deix.asm",)
    )
    text = HARNESS + functions + helpers() + copy.read_text(encoding="ascii")
    vector = Vector(tmp, name, text, ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    data = vector.run(seed, counter=80_000_000).data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    low = lambda record: int.from_bytes(record[RECORD - 8 : RECORD - 6], "little")
    for got, want, case in zip(asm, c, batch):
        returns = case[0] == 3  # only spectrum_ux_board_activate returns a value
        assert want[3] <= LOG_N, (where, case.hex())
        assert got[1 : RECORD - 8] == want[1 : RECORD - 8], (
            where,
            case.hex(),
            got.hex(),
            want.hex(),
        )
        assert not returns or got[0] == want[0], (where, case.hex(), got[0], want[0])
        assert got[RECORD - 6 :] == want[RECORD - 6 :] == ABI, (where, case.hex())
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))


def calls(record: bytes) -> list[tuple[int, int, int, int]]:
    """(id, first argument word, second argument word, selection) per call."""
    log = record[6 : 6 + 7 * record[3]]
    word = lambda at: int.from_bytes(log[at : at + 2], "little")
    return [
        (log[i], word(i + 1), word(i + 3), word(i + 5)) for i in range(0, len(log), 7)
    ]


def coverage(records: list[bytes], script: list[bytes]) -> dict[str, int]:
    seen: dict[str, int] = {}

    def hit(name: str) -> None:
        seen[name] = seen.get(name, 0) + 1

    for record, case in zip(records, script):
        log = calls(record)
        ids = [call[0] for call in log]
        bools = iter(case[10 : 10 + BOOLS])
        returned = {}
        for at, call in enumerate(log):
            if call[0] in (NAVIGATE, FLIPPED, TURN, SELECTABLE):
                returned[at] = next(bools, None)
        if any(case[SEED - POKES : SEED - POKES + len(log)]):
            hit("selection rewritten by a callee")
        entry = case[0]
        redraws = [call for call in log if call[0] == REDRAW]
        marks = [call for call in log if call[0] == MARK]
        if entry == 0:
            if len(redraws) == 2:
                hit("hide: selection and cell")
            elif redraws[0][3] == NONE:
                hit("hide: nothing selected")
            else:
                hit("hide: selection is the cell")
        elif entry == 1:
            if ids == [NAVIGATE]:
                hit("show: cannot navigate")
            elif [m[2] for m in marks] == [1] and len(log) == 2:
                hit("show: selection is the cell")
            elif [m[2] for m in marks] == [0]:
                hit("show: nothing selected")
            elif [m[2] for m in marks] == [1, 0]:
                hit("show: selection and cell")
        elif entry == 2:
            if ids == [NAVIGATE]:
                hit("move: cannot navigate")
            elif ids == [NAVIGATE, FLIPPED]:
                hit("move: cursor stayed")
            else:
                pending = ids.index(PENDING)
                turn = ids.index(TURN)
                if not returned[turn]:
                    hit("move: old square, not our turn")
                elif MARK in ids[:pending]:
                    hit("move: old square marked selected")
                else:
                    hit("move: old square is not the selection")
                if SHOW in ids:
                    hit("move: hints requested")
                tail = log[pending + 1 :]
                if not tail:
                    hit("move: move pending")
                else:
                    hit(f"move: next square marked {tail[0][2]}")
        else:
            if ids == [SELECTABLE, NOTICE]:
                hit("activate: nothing selected, not selectable")
            elif ids[0] == CLEAR:
                hit("activate: deselect")
            elif ids[:2] == [SELECTABLE, CLEAR]:
                hit("activate: reselect")
            elif INTENT in ids:
                rc = case[SEED - POKES - 1]
                after = ids[ids.index(INTENT) + 1 :]
                if rc == 3:
                    hit("activate: move editing")
                    assert not after and record[0] == 1, ids
                elif rc == 0:
                    hit("activate: move failed")
                    assert not after and record[0] == 0, ids
                elif rc == 1:
                    hit("activate: move rejected")
                    assert after[:2] == [REDRAW, TURN], ids
                else:
                    hit(
                        "activate: move accepted (2)"
                        if rc == 2
                        else "activate: move other"
                    )
                    assert after[:2] == [REDRAW, NAVIGATE], ids
            else:
                hit("activate: select")
    return seen


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_board_cursor_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(SOURCE, (*ENTRIES, *SHARED), defines, tmp)
            c = compile_functions(
                SOURCE,
                ("cursor_redraw_square", *ENTRIES, *SHARED),
                (*defines, "-DBOARD_CURSOR_ASM=0"),
                tmp,
            )
            assert "bcur_redraw_square:" in asm and "bcur_redraw_square:" not in c
            asm_vector = build(tmp, f"asm_{target}", asm)
            c_vector = build(tmp, f"c_{target}", c)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(
                    run(asm_vector, batch),
                    want[index],
                    batch,
                    f"{target} batch {index}",
                )
            seen = coverage([r for chunk in want for r in chunk], script)
            expected = (
                "selection rewritten by a callee",
                "hide: selection and cell",
                "hide: nothing selected",
                "hide: selection is the cell",
                "show: cannot navigate",
                "show: selection is the cell",
                "show: nothing selected",
                "show: selection and cell",
                "move: cannot navigate",
                "move: cursor stayed",
                "move: old square, not our turn",
                "move: old square marked selected",
                "move: old square is not the selection",
                "move: hints requested",
                "move: move pending",
                "move: next square marked 0",
                "move: next square marked 1",
                "activate: nothing selected, not selectable",
                "activate: select",
                "activate: deselect",
                "activate: reselect",
                "activate: move editing",
                "activate: move failed",
                "activate: move rejected",
                "activate: move accepted (2)",
                "activate: move other",
            )
            thin = {
                name: seen.get(name, 0) for name in expected if seen.get(name, 0) < 10
            }
            assert not thin, (target, thin, seen)
            caught = 0
            for n, mutant in enumerate(MUTANTS):
                mutated = asm
                for pattern, repl in (
                    mutant if isinstance(mutant[0], tuple) else (mutant,)
                ):
                    assert len(re.findall(pattern, mutated)) == 1, (
                        "mutant pattern",
                        pattern,
                    )
                    mutated = re.sub(pattern, repl, mutated, count=1)
                vector = build(tmp, f"mutant{n}_{target}", mutated)
                try:
                    for index, batch in enumerate(batches[:6]):
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {n} {mutant!r} survived")
            size = asm_vector.address("_cursor_request_hints") - asm_vector.address(
                "_cursor_hide"
            )
            c_size = c_vector.address("_cursor_request_hints") - c_vector.address(
                "_cursor_redraw_square"
            )
            print(
                f"[OK] {target} board cursor: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; ASM {size} B, C {c_size} B"
            )
            asm_parts = (
                "_cursor_hide",
                "_cursor_move",
                "_cursor_show",
                "bcur_redraw_square",
                "_spectrum_ux_board_activate",
                "_cursor_request_hints",
            )
            c_parts = (
                "_cursor_redraw_square",
                "_cursor_hide",
                "_cursor_show",
                "_cursor_move",
                "_spectrum_ux_board_activate",
                "_cursor_request_hints",
            )
            span = lambda vector, parts: {
                parts[i]: vector.address(parts[i + 1]) - vector.address(parts[i])
                for i in range(len(parts) - 1)
            }
            print(
                f"     ASM {span(asm_vector, asm_parts)}; C {span(c_vector, c_parts)}"
            )


if __name__ == "__main__":
    main()
