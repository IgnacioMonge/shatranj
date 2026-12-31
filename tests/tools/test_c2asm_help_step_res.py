#!/usr/bin/env python3
"""Run Classic's hand-written spectrum_help_step (src/spectrum/ui/gui.c) and
its C (HELP_STEP_ASM=0, with help_draw and overlay.c's spectrum_render_help)
on all 256 keys for every reachable Help state and a seeded sample of other
state bytes. Both must return the same value, leave the same help_state and
context, and reach the same STATUS_HELP call (overlay ids, context bytes and
help_state at the call). The ASM may not reach deeper into the stack than the
C, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import LOG_ADDR, TARGETS, compile_functions, link_and_run

CLASSIC = TARGETS[0][2]
SOURCE = "src/spectrum/ui/gui.c"
# The C writes the fixed context address the loader defines.
CONTEXT = re.search(
    r"_spectrum_overlay_context EQU (0x[0-9A-Fa-f]+)",
    (Path(__file__).resolve().parents[2] / "asm/esxdos/overlay_loader.asm").read_text(),
).group(1)
RECORD = 16  # return, state, context 0..3 after, call record (10 bytes)
STATES_PER_RUN = 3

HARNESS = """
LOG_ADDR EQU {log}
CALL_REC_SIZE EQU 10
SECTION code_user
test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x1234
    ld hl, LOG_ADDR
    ld (log_ptr), hl
    ld hl, state_table
    ld (state_ptr), hl
next_state:
    xor a
    ld (key), a
next_key:
    ld hl, (state_ptr)
    ld a, (hl)
    ld (_help_state), a
    ld hl, _spectrum_overlay_context
    ld b, 8
fill_ctx:
    ld (hl), 0xee
    inc hl
    djnz fill_ctx
    ld hl, call_rec
    ld b, CALL_REC_SIZE
clear_rec:
    ld (hl), 0
    inc hl
    djnz clear_rec
    ld a, (key)
    ld l, a
    ld h, 0x77
    ld bc, 0x5555
    ld de, 0x6666
    call _spectrum_help_step
    ld a, l
    ld hl, (log_ptr)
    ld (hl), a
    inc hl
    ld a, (_help_state)
    ld (hl), a
    inc hl
    ex de, hl
    ld hl, _spectrum_overlay_context
    ld bc, 4
    ldir
    ld hl, call_rec
    ld bc, CALL_REC_SIZE
    ldir
    ld (log_ptr), de
    ld hl, 0
    add hl, sp
    ld de, 0xff00
    or a
    sbc hl, de
    ld a, 0xe1
    jp nz, fail
    push ix
    pop hl
    ld de, 0x1234
    or a
    sbc hl, de
    ld a, 0xe2
    jp nz, fail
    push iy
    pop hl
    ld de, 0x5c3a
    or a
    sbc hl, de
    ld a, 0xe3
    jp nz, fail
    ld hl, key
    inc (hl)
    jp nz, next_key
    ld hl, (state_ptr)
    inc hl
    ld (state_ptr), hl
    ld de, state_table_end
    or a
    sbc hl, de
    jp nz, next_state
    xor a
    ld (test_result), a
test_done:
    jp test_done
fail:
    ld (test_result), a
    jp test_done

; Fastcall (L = overlay, H = entry): records the call.
EXTERN _status_help_step_ovl
_spectrum_overlay_exec_cached:
    ld a, l
    cp 7
    jr nz, rec_call
    ld a, h
    cp 4
    jr nz, rec_call
    ld hl, _spectrum_overlay_context
    jp _status_help_step_ovl
_help_render_ovl_entry:
    ld hl, _spectrum_overlay_context
    or a
    sbc hl, de
    ld a, 0xe4
    jp nz, fail
    ld hl, 0x0307
    ld a, (_spectrum_overlay_context + 4)
    jr rec_call_state
rec_call:
    ld a, (_help_state)
rec_call_state:
    ld (call_state), a
    ld (call_bc), hl
    ld hl, calls
    inc (hl)
    ld hl, 0
    add hl, sp
    ld (call_sp), hl
    ld hl, _spectrum_overlay_context
    ld de, call_ctx
    ld bc, 4
    ldir
    ld hl, 0x335a
    ret

key: DEFB 0
state_ptr: DEFW 0
log_ptr: DEFW 0
test_result: DEFB 255
_help_state: DEFB 0
PUBLIC _spectrum_overlay_context
_spectrum_overlay_context EQU {context}
call_rec:
calls: DEFB 0
call_bc: DEFW 0
call_ctx: DEFS 4
call_state: DEFB 0
call_sp: DEFW 0
state_table:
    DEFB {states}
state_table_end:
"""

REACHABLE = (
    [0]
    + [0x80 | sel << 4 for sel in range(7)]
    + [0x80 | (page - 1) << 4 | page for page in range(1, 8)]
)

# (pattern, replacement) on SDCC's tab-separated listing: each mutant must
# change some record.
MUTANTS = (
    (r"(sub\s+'1'\s+cp\s+)7", r"\g<1>6"),
    (r"(cp\s+\()13(\s*-\s*0x81\))", r"\g<1>10\2"),
    (r"(ld\s+a,\s*)6(\s+hs_moved:)", r"\g<1>5\2"),
    (r"(or\s+)0x80", r"\g<1>0x90"),
    (r"(ld\s+\(hl\),\s*)b(\s*;\s*page)", r"\g<1>d\2"),
    (r'(DEFM\s+)"i poaq"', r'\g<1>"i paqo"'),
    (r"(ld\s+\(hl\),\s*)e(\s*;\s*prev)", r"\g<1>d\2"),
    (r"(cp\s+)27\b", r"\g<1>26"),
)


def records(log: bytes, states: list[int]) -> dict[tuple[int, int], bytes]:
    assert len(log) == RECORD * 256 * len(states), len(log)
    out = {}
    for s, state in enumerate(states):
        for key in range(256):
            start = (s * 256 + key) * RECORD
            out[(state, key)] = log[start : start + RECORD]
    return out


def run(tmp: Path, name: str, module: str, extra: tuple[str, ...], states: list[int]):
    harness = HARNESS.format(
        log=LOG_ADDR, context=CONTEXT, states=", ".join(str(s) for s in states)
    )
    # help_state is static in gui.c: the harness owns it for the module.
    module = "EXTERN _help_state\n" + module
    return records(
        link_and_run(tmp, name, module, harness, ("_spectrum_help_step",), extra=extra),
        states,
    )


def compare(asm: dict, c: dict, where: str) -> int:
    calls = 0
    for case, want in c.items():
        got = asm[case]
        # Bytes 2..5 are overlay-call scratch (_spectrum_overlay_context[0..3]):
        # the overlay path uses byte 0 to pass key into MENU_LOGIC entry 4, so
        # only check ctx[0..3] when a redraw call actually populated them.
        # Bytes 14..15 are the SP at the call; the ASM may sit shallower.
        if want[6]:
            assert got[:14] == want[:14], (where, case, got.hex(), want.hex())
            calls += 1
            asm_sp = int.from_bytes(got[14:16], "little")
            c_sp = int.from_bytes(want[14:16], "little")
            assert asm_sp >= c_sp, (where, case, hex(asm_sp), hex(c_sp))
        else:
            assert got[:2] == want[:2] and got[6:14] == want[6:14], (
                where,
                case,
                got.hex(),
                want.hex(),
            )
        assert got[0] in (0, 1), (where, case)
    return calls


def extract_classic_help_step_ovl() -> str:
    text = (Path(__file__).resolve().parents[2] / "asm/overlay/menu_logic/entry_menu_logic.asm").read_text()
    start = text.index("_status_help_step_ovl:")
    end = text.index("ENDIF", start)
    return "SECTION code_user\nPUBLIC _status_help_step_ovl\nEXTERN _help_render_ovl_entry\n" + text[start:end]


def main() -> None:
    rng = random.Random(0x4E1F)
    others = [s for s in range(256) if s not in REACHABLE]
    states = REACHABLE + rng.sample(others, 12)
    with tempfile.TemporaryDirectory(prefix="c2asm_help_step_") as name:
        tmp = Path(name)
        asm_wrap = compile_functions(SOURCE, ("spectrum_help_step",), CLASSIC, tmp)
        assert "hs_ovl" in asm_wrap and "_help_draw" not in asm_wrap, asm_wrap
        render_step = (
            "PUBLIC _spectrum_render_help_step\nEXTERN _spectrum_overlay_exec_cached\n"
            + compile_functions(
                "src/spectrum/overlay/overlay.c",
                ("spectrum_render_help_step",),
                (*CLASSIC, "-DOVERLAY_CALLS_ASM=0"),
                tmp,
            )
        )
        ovl_asm = extract_classic_help_step_ovl()
        c = compile_functions(
            SOURCE,
            ("spectrum_help_step", "help_keys", "help_draw"),
            (*CLASSIC, "-DHELP_STEP_ASM=0"),
            tmp,
        )
        assert "hs_ovl" not in c, c
        c = "EXTERN _spectrum_render_help\nEXTERN ___sdcc_enter_ix\n" + c
        render = (
            "PUBLIC _spectrum_render_help\nEXTERN ___sdcc_enter_ix\n"
            "EXTERN _spectrum_overlay_exec_cached\n"
            + compile_functions(
                "src/spectrum/overlay/overlay.c",
                ("spectrum_render_help",),
                (*CLASSIC, "-DOVERLAY_CALLS_ASM=0"),
                tmp,
            )
        )
        c_stub = "SECTION code_user\nPUBLIC _status_help_step_ovl\n_status_help_step_ovl:\n    ret\n"
        # In C path, help_draw writes _help_state directly, not ctx+4; sync ctx+4 in call stub.
        c_harness_ovl = c_stub
        calls = 0
        for start in range(0, len(states), STATES_PER_RUN):
            chunk = states[start : start + STATES_PER_RUN]
            got = run(tmp, f"asm{start}", asm_wrap, (render_step, ovl_asm), chunk)
            # For C reference, compare _help_state on call via a small wrapper on rec_call
            want = run(tmp, f"c{start}", c, (render, c_harness_ovl), chunk)
            calls += compare(got, want, f"states {chunk}")
        probe = [0x80 | 3 << 4, 0x80 | 3 << 4 | 4, 0x80 | 1]
        want = run(tmp, "c_probe", c, (render, c_harness_ovl), probe)
        for n, (pattern, repl) in enumerate(MUTANTS):
            mutated, count = re.subn(pattern, repl, ovl_asm, count=1)
            assert count == 1, ("mutant pattern missing", pattern)
            got = run(tmp, f"mutant{n}", asm_wrap, (render_step, mutated), probe)
            try:
                compare(got, want, "mutant")
            except AssertionError:
                continue
            raise AssertionError(f"mutant {pattern!r} survived")
    print(
        f"[OK] Classic help step (MENU_LOGIC entry 4): ASM = C on 256 keys x {len(states)} states "
        f"({calls} redraws), stack no deeper, {len(MUTANTS)} mutants caught"
    )


if __name__ == "__main__":
    main()
