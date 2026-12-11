#!/usr/bin/env python3
"""Run the review GOTO prompt of source_impl.h on a Z80.

The REVIEW overlay owns the prompt that PLAY > GOTO requests for both STJ
and PGN. It is compiled with the ASM goto_prompt and with STUDY_ASM_KERNELS=0,
the C reference. Both read the same scripted keys; the
input rows they draw, the workspace fields they leave and the keys they
consume must match byte for byte and the Python model.
"""

from __future__ import annotations

import random
import tempfile
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_spectrum_asm_vectors import ROOT

SOURCE = ROOT / "src/spectrum/overlay/review_ovl.c"
WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR, the study arena
FIELDS = {
    "TOTAL": 194,
    "CURSOR": 196,
    "REQUEST": 198,
    "UI_PHASE": 201,
    "RESULT": 202,
    "KEY_HELD": 219,
    "TARGET": 436,
    "JUMP": 438,
}
STUDY_UI, STUDY_RESET, STUDY_RESTORE = 1, 4, 10
ENTER, DELETE, ESC, BREAK, MENU = 13, 8, 27, 0x8A, 0x90
END = 0xFF

OPS = r"""
op_table:
    DEFW op_poke, op_fill, op_prompt

; DEFW cursor, total; DEFB key_held, keys..., 0xff: goto_prompt() reading
; those keys; log full rows (ending in 0xfe) and cells (0xfd, column, glyph,
; cursor mode), then L, cursor, target, jump,
; request, ui_phase, result, key_held and the next unread key.
op_prompt:
    call fetch_word
    ld (WS + CURSOR), de
    call fetch_word
    ld (WS + TOTAL), de
    call fetch
    ld (WS + KEY_HELD), a
    ld hl, (script_ptr)
    ld (key_ptr), hl
prompt_skip:
    call fetch
    cp 0xff
    jr nz, prompt_skip
    ld hl, 0x5555
    ld (WS + TARGET), hl
    xor a
    ld (WS + JUMP), a
    ld a, 0x55
    ld (WS + REQUEST), a
    ld (WS + UI_PHASE), a
    ld (WS + RESULT), a
    call _goto_prompt
    ld a, l
    call log_a
    call check_ixiy
    ld hl, (WS + CURSOR)
    call log_hl
    ld hl, (WS + TARGET)
    call log_hl
    ld a, (WS + JUMP)
    call log_a
    ld a, (WS + REQUEST)
    call log_a
    ld a, (WS + UI_PHASE)
    call log_a
    ld a, (WS + RESULT)
    call log_a
    ld a, (WS + KEY_HELD)
    call log_a
    ld hl, (key_ptr)
    ld a, (hl)
    call log_a
    jp next_op

_spectrum_frame_wait:
    ret

_spectrum_key_poll:
    ld hl, (key_ptr)
    ld a, (hl)
    cp 0xff
    jr z, keys_over
    inc hl
    ld (key_ptr), hl
    ld l, a
    ret
keys_over:
    ld a, 0xe4
    jp fail

_spectrum_render_input:
    ld a, (hl)
    or a
    jr z, input_end
    call log_a
    inc hl
    jr _spectrum_render_input
input_end:
    ld a, 0xfe
    jp log_a

_spectrum_render_input_cell:
    ld a, 0xfd
    call log_a
    ld b, 3
    jp log_block

key_ptr: DEFW 0
"""

OP_PROMPT = 3


def script(typed: bytes, rng: random.Random | None = None) -> list[int]:
    """ENTER still down from the menu, then each typed key and its release;
    some stay down for a poll (ignored). ESC after the final ENTER lets
    the script finish if the number is out of range."""
    keys = [ENTER, ENTER, 0]
    for key in typed[:-1]:
        keys += [key, key, 0] if rng is not None and rng.random() < 0.3 else [key, 0]
    keys.append(typed[-1])
    if typed[-1] == ENTER:
        keys.append(ESC)  # cancel if ENTER leaves an invalid number open
    return keys


def model(cursor: int, total: int, held: int, keys: list[int]) -> bytes:
    log = bytearray(b"GOTO MOVE: \xfe")
    digits = b""
    pos = 0
    while True:
        while True:
            key = keys[pos]
            pos += 1
            if key != held:
                held = key
                if key:
                    break
        if key == ENTER:
            if digits and int(digits) > (total + 1) // 2:
                continue
            break
        if key == DELETE:
            if digits:
                digits = digits[:-1]
                log += bytes((0xFD, 11 + len(digits), ord(" "), 0))
        elif key in (ESC, BREAK, MENU):
            digits = b""
            break
        elif 0x30 <= key <= 0x39 and len(digits) < 3:
            log += bytes((0xFD, 11 + len(digits), key, 0))
            digits += bytes((key,))
    assert keys[pos:] in ([], [ESC]), (keys, pos)
    log += b"\xfe"
    target, jump, request, ui_phase, result = 0x5555, 0, STUDY_UI, 2, 0x55
    if digits:
        n = int(digits)
        ply = 2 * n - 1 if n else 0
        target = ply
        if ply != cursor:
            jump, ui_phase = 1, 7
            if 2 * ply < cursor:
                cursor, request = 0, STUDY_RESET
            elif 2 * ply - cursor > total:
                cursor, request = total, STUDY_RESTORE
            else:
                result = 1
    return (
        bytes(log)
        + bytes((1,))
        + cursor.to_bytes(2, "little")
        + bytes(
            (
                target & 0xFF,
                target >> 8,
                jump,
                request,
                ui_phase,
                result,
                held,
                keys[pos] if pos < len(keys) else END,
            )
        )
    )


TYPED = [
    b"\r",
    b"0\r",
    b"1\r",
    b"3\r",
    b"20\r",
    b"21\r",
    b"14\r",
    b"999\r",
    b"1234\r",
    b"12\x085\r",
    b"\x08\x081\r",
    b"007\r",
    b"x\x819\r",
    b"5\x1b",
    b"5\x8a",
    b"5\x90",
    b"\x08\r",
]
POSITIONS = [
    (0, 0),
    (3, 6),
    (2, 5),
    (0, 42),
    (29, 42),
    (42, 42),
    (1000, 3000),
    (0xFFFF, 0xFFFF),
]


def cases() -> list[tuple[int, int, int, list[int]]]:
    out = []
    for cursor, total in POSITIONS:
        for typed in TYPED:
            out.append((cursor, total, ENTER, script(typed)))
    # The fourth numbered move is absent whether Black finished move 3 or not.
    # ENTER must leave the digits editable. Correct to 3, or cancel in place.
    for total in (5, 6):
        for typed in (b"4\r\x083\r", b"4\r\x90", b"4\r\r\x1b"):
            out.append((2, total, ENTER, script(typed)))
    rng = random.Random(0x60)
    alphabet = b"0123456789" * 3 + b"\x08\x08x \x81\x84"
    for _ in range(100):
        total = rng.choice((0, 1, 2, 7, 42, 255, 256, 1997, 4000, 0xFFFF))
        cursor = rng.randint(0, total)
        typed = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 6)))
        typed += bytes((rng.choice((ENTER, ENTER, ENTER, ESC, BREAK, MENU)),))
        out.append((cursor, total, ENTER, script(typed, rng)))
    return out


def main() -> None:
    vectors = cases()
    lines = []
    expected = b""
    for cursor, total, held, keys in vectors:
        body = ", ".join(str(k) for k in (held, *keys, END))
        lines.append(
            f"    DEFB {OP_PROMPT}\n    DEFW {cursor}, {total}\n    DEFB {body}"
        )
        expected += model(cursor, total, held, keys)
    harness = (
        f"WS EQU 0x{WS:04x}\n"
        + "".join(f"{name} EQU {offset}\n" for name, offset in FIELDS.items())
        + f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\n"
        + INTERPRETER
        + OPS
        + "script:\n"
        + "\n".join(lines)
        + "\n    DEFB 0\n"
    )
    for target, defines in (
        ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",)),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    ):
        logs = {}
        with tempfile.TemporaryDirectory(prefix="c2asm_goto_") as name:
            tmp = Path(name)
            for kind, extra in (("asm", ()), ("c", ("-DSTUDY_ASM_KERNELS=0",))):
                module = compile_module(
                    SOURCE, tmp / f"{SOURCE.stem}_{kind}.asm", defines + extra
                )
                assert ("gp_parse" in module) == (kind == "asm")
                assert f"defc _spectrum_study_ws\t=\t0x{WS:04x}" in module
                logs[kind] = link_and_run(
                    tmp, kind, module, harness, ("_goto_prompt",)
                )
        assert logs["asm"] == logs["c"], f"{target} {SOURCE.name}: ASM and C differ"
        assert logs["asm"] == expected, (
            f"{target} {SOURCE.name}: log differs from the model"
        )
        print(
            f"GOTO prompt ASM vector passed: {target} {SOURCE.name} ({len(vectors)} prompts)"
        )


if __name__ == "__main__":
    main()
