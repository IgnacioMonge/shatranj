#!/usr/bin/env python3
"""Run the resident overlay wrappers of src/spectrum/overlay/overlay.c as
hand-written Z80 and as their C (OVERLAY_CALLS_ASM=0) on the three targets.

Each case calls one public wrapper with seeded arguments and scripted results
of the overlay call, the side-panel view and the turn label. Both builds must
make the same calls with the same overlay, entry and context, return the same
value and leave the same context, with SP and IX kept. Seeded mutants of the
ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import (
    LOG_ADDR,
    SPXN_DIR,
    SPXN_TARGETS,
    TARGETS,
    compile_functions,
    link_and_run,
)

SOURCE = "src/spectrum/overlay/overlay.c"
CONTEXT = re.search(
    r"_spectrum_overlay_context EQU (0x[0-9A-Fa-f]+)",
    (Path(__file__).resolve().parents[2] / "asm/esxdos/overlay_loader.asm").read_text(),
).group(1)
RECORD = 64
ROUNDS = 12

# (wrapper, targets, returned bytes, context bytes the ASM may leave dirty).
# HL carries the first argument word too, so one harness serves both ABIs.
ALL, PAGED, SPXN, NOT_NEXT = range(4)
WRAPPERS = (
    ("netchesszx_session_classify_game_payload", ALL, 1, ()),
    ("netchesszx_session_direct_apply_start_side", ALL, 1, ()),
    ("netchesszx_session_direct_apply_hello", ALL, 1, ()),
    ("spectrum_gui_animate_board_pieces", ALL, 0, ()),
    ("spectrum_gui_morph_board_pieces", ALL, 0, ()),
    ("spectrum_gui_restore_side_panels", ALL, 0, ()),
    ("spectrum_gui_moves_header", ALL, 0, ()),
    ("spectrum_gui_status_phase", ALL, 1, ()),
    ("spectrum_render_help", ALL, 1, ()),
    ("spectrum_gui_add_move", ALL, 0, ()),
    ("spectrum_gui_prepare_move_row", ALL, 0, ()),
    ("spectrum_gui_mark_last_move", ALL, 0, ()),
    ("spectrum_gui_add_chat", ALL, 0, (3,)),
    ("spectrum_gui_remove_last_move", ALL, 0, ()),
    ("spectrum_gui_notify_msg", ALL, 0, ()),
    ("netchesszx_input_edit_render_overlay", ALL, 0, ()),
    ("netchesszx_input_edit_stop_clear_overlay", ALL, 0, ()),
    ("netchesszx_input_edit_begin_overlay", ALL, 0, ()),
    ("netchesszx_input_edit_history_add_overlay", ALL, 0, ()),
    ("netchesszx_input_edit_key_overlay", ALL, 0, ()),
    ("spectrum_render_help_step", ALL, 2, ()),
    ("netchesszx_session_mqtt_classify", PAGED, 1, ()),
    ("netchesszx_session_mqtt_host_flags", PAGED, 1, ()),
    ("netchesszx_session_format_busy", SPXN, 1, ()),
    ("spectrum_gui_apply_move", NOT_NEXT, 0, ()),
)
# C-only static helpers of those wrappers.
HELPERS = (
    "direct_handshake",
    "gui_log_exec_private",
    "gui_log_exec_rendered",
    "gui_log_add_move_flag",
    "input_edit_exec",
)

HARNESS = """
LOG_ADDR EQU {log}
RECORD EQU {record}
CASE_SIZE EQU 11
PUBLIC _spectrum_overlay_context
_spectrum_overlay_context EQU {context}
SECTION code_user
test_start:
    ld sp,0xff00
    ld iy,0x5c3a
    ld hl,LOG_ADDR
    ld (log_ptr),hl
    ld hl,cases
    ld (case_ptr),hl
next_case:
    ; Zero the record and seed the context.
    ld hl,(log_ptr)
    ld b,RECORD
clear_record:
    ld (hl),0
    inc hl
    djnz clear_record
    ld hl,(log_ptr)
    ld (out_ptr),hl
    ld hl,_spectrum_overlay_context
    ld b,8
seed_context:
    ld (hl),0xee
    inc hl
    djnz seed_context
    ; Case: wrapper, three words, seeds (exec L, context 4, panels).
    ld hl,(case_ptr)
    ld de,current
    ld bc,CASE_SIZE
    ldir
    ld (case_ptr),hl
    ld hl,bad_color
    ld (hl),0xbb
    push hl
    ld hl,(current+6)
    push hl
    ld hl,(current+4)
    push hl
    ld hl,(current+2)
    push hl
    ld (saved_sp),sp
    ld ix,0x1234
    ld hl,case_done
    push hl
    ld hl,(current)
    push hl
    ld hl,(current+2)
    ret
case_done:
    ; Last ten bytes: HL, bad_color, context 0..4, SP and IX verdicts.
    ex de,hl
    ld hl,(log_ptr)
    ld bc,RECORD-10
    add hl,bc
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld a,(bad_color)
    ld (hl),a
    inc hl
    ex de,hl
    ld hl,_spectrum_overlay_context
    ld bc,5
    ldir
    ld hl,(saved_sp)
    or a
    sbc hl,sp
    ld a,0xe1
    jp nz,fail
    push ix
    pop hl
    ld bc,0x1234
    or a
    sbc hl,bc
    ld a,0xe2
    jp nz,fail
    ld hl,8
    add hl,sp
    ld sp,hl
    ld hl,(log_ptr)
    ld bc,RECORD
    add hl,bc
    ld (log_ptr),hl
    ld hl,(case_ptr)
    ld de,cases_end
    or a
    sbc hl,de
    jp nz,next_case
    xor a
fail:
    ld (test_result),a
test_done:
    jp test_done

log_a:
    push hl
    ld hl,(out_ptr)
    ld (hl),a
    inc hl
    ld (out_ptr),hl
    pop hl
    ret

_spectrum_overlay_exec_cached:
    ld a,'X'
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld hl,_spectrum_overlay_context
    ld b,8
log_context:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_context
    ld a,(current+9)
    ld (_spectrum_overlay_context+4),a
    ld a,(current+8)
    ld l,a
    jr scramble

_spectrum_gui_side_panels_visible:
    ld a,'V'
    call log_a
    ld a,(current+10)
    ld l,a
    jr scramble

_spectrum_gui_set_turn_label:
    ld a,'T'
    call log_a
    ld a,l
    call log_a
    ld l,0x77
scramble:
    ld h,0x99
    ld de,0xdead
    ld bc,0xbeef
    ld a,0xcc
    ret

test_result: DEFB 255
log_ptr: DEFW 0
out_ptr: DEFW 0
case_ptr: DEFW 0
saved_sp: DEFW 0
bad_color: DEFB 0
current: DEFS CASE_SIZE
cases:
{cases}
cases_end:
"""

MUTANTS = (
    (r"(ld\s+hl,0x0)3(07)", r"\g<1>2\2"),
    (r"(overlay_ctx_args2:\s+ld\s+hl,)4", r"\g<1>2"),
    (r"(ld\s+de,0x00)0e", r"\g<1>0f"),
    (r"(ld\s+a,)1(\s+defb\s+0x01)", r"\g<1>2\2"),
    (r"(restore_side_panels:\s+ld\s+h,)6", r"\g<1>5"),
    (r"(ld\s+h,)2(\s+defb\s+0x11\s+_spectrum_gui_animate)", r"\g<1>3\2"),
    (r"(ld\s+hl,0x00)80", r"\g<1>40"),
    (r"(pop\s+hl\s+)or\s+l", r"\1nop"),
    (r"(ld\s+l,)9", r"\g<1>8"),
    (r"(ld\s+l,)5\b", r"\g<1>4"),
    (r"(ld\s+hl,)0x0300", r"\g<1>0x0200"),
)


def compare(got: bytes, want: bytes, names: list[str], where: str) -> None:
    info = {name: (returned, dirty) for name, _, returned, dirty in WRAPPERS}
    assert len(got) == len(want) == RECORD * len(names), (where, len(got), len(want))
    for i, name in enumerate(names):
        returned, dirty = info[name]
        pair = []
        for log in (got, want):
            record = bytearray(log[i * RECORD : (i + 1) * RECORD])
            for byte in range(returned, 2):
                record[RECORD - 10 + byte] = 0
            for byte in dirty:
                # One overlay call after the one-byte panel record.
                record[1 + 3 + byte] = record[RECORD - 7 + byte] = 0
            pair.append(bytes(record))
        assert pair[0] == pair[1], (where, name, pair[0].hex(), pair[1].hex())


def main() -> None:
    rng = random.Random(0x0CA1)
    targets = [(*t, level) for t, level in zip(TARGETS, (ALL, PAGED))]
    if SPXN_DIR.is_dir():
        targets += [(*t, SPXN) for t in SPXN_TARGETS]
    mutants = 0
    with tempfile.TemporaryDirectory(prefix="c2asm_overlay_calls_") as name:
        tmp = Path(name)
        for label, _, defines, level in targets:
            chosen = [
                w[0]
                for w in WRAPPERS
                if (w[1] <= level if w[1] != NOT_NEXT else level != PAGED)
            ]
            names = [w for w in chosen for _ in range(ROUNDS)]
            rows = []
            for wrapper in names:
                words = [rng.randrange(0x10000) for _ in range(3)]
                if wrapper.endswith("host_flags"):
                    words[2] = "bad_color"
                seeds = rng.randrange(256), rng.randrange(256), rng.randrange(2)
                rows.append(
                    f"    DEFW _{wrapper}, {', '.join(map(str, words))}\n"
                    f"    DEFB {', '.join(map(str, seeds))}"
                )
            harness = HARNESS.format(
                log=LOG_ADDR, record=RECORD, context=CONTEXT, cases="\n".join(rows)
            )
            publics = tuple(f"_{w}" for w in chosen)
            bodies = ("overlay_calls_asm",) + (
                ("overlay_calls_paged_asm",) if level else ()
            )
            asm = compile_functions(SOURCE, bodies, defines, tmp)
            c = compile_functions(
                SOURCE, (*chosen, *HELPERS), (*defines, "-DOVERLAY_CALLS_ASM=0"), tmp
            )
            assert "ovc_exec" in asm and "ovc_exec" not in c, label

            def run(stem: str, module: str, exported: tuple[str, ...]) -> bytes:
                module = (
                    "EXTERN _spectrum_overlay_context\n"
                    "EXTERN _spectrum_overlay_exec_cached\n"
                    "EXTERN _spectrum_gui_side_panels_visible\n"
                    "EXTERN _spectrum_gui_set_turn_label\n"
                    "EXTERN ___sdcc_enter_ix\n" + module
                )
                return link_and_run(
                    tmp, f"{label}_{stem}", module, harness, exported, imports=publics
                )

            want = run("c", c, publics)
            compare(run("asm", asm, ()), want, names, label)
            if label != "Classic":
                continue
            for n, (pattern, repl) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                try:
                    compare(run(f"mutant{n}", mutated, ()), want, names, label)
                except AssertionError:
                    mutants += 1
                    continue
                raise AssertionError(f"mutant {pattern!r} survived")
    print(
        f"[OK] overlay wrappers: ASM = C on {len(targets)} targets, "
        f"{ROUNDS} cases each, {mutants} mutants caught"
    )


if __name__ == "__main__":
    main()
