#!/usr/bin/env python3
"""Run study_step_ovl, the STUDY key wait and phase dispatch, on a Z80.

study_ovl.c is compiled for Classic (with and without the 3D board), Next
and Spectranext twice: with its ASM study_step_ovl and with STUDY_STEP_ASM=0,
the C reference; the redraw, window and walk kernels stay ASM in both. Each
case seeds the study workspace, the review settings and a scripted key
stream, calls study_step_ovl once and logs its return, a hash of every GUI
call with its arguments, the frame and key-poll counts, the workspace and
menu-label hashes and the step fields. The two logs must match byte for
byte; the stack depth each case reached is logged too and reported, not
compared.
"""

from __future__ import annotations

import os
import random
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_spectrum_asm_vectors import ROOT, required_tool

SOURCE = ROOT / "src/spectrum/overlay/study_ovl.c"
WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR, the study arena
WS_SIZE = 480  # every spectrum_study_t field, on every target
STEP_FIELDS = 194  # total .. marked, logged whole: 30 bytes
LABELS_SIZE = 22
# Workspace fields each case writes after the seeded fill, in record order.
FIELDS = (
    ("total", 194, 2),
    ("cursor", 196, 2),
    ("ui_phase", 201, 1),
    ("result", 202, 1),
    ("key", 203, 1),
    ("io_len", 205, 1),
    ("input_pos", 206, 1),
    ("error", 211, 1),
    ("cache_owned", 213, 1),
    ("san_mode", 215, 1),
    ("view_valid", 216, 1),
    ("playing", 217, 1),
    ("menu_open", 218, 1),
    ("key_held", 219, 1),
    ("view_row", 220, 2),
    ("marked", 222, 2),
    ("io1", 268, 1),  # io[1]: bit 7 or a piece above 4 skips panel_move
    ("move0", 426, 1),
    ("neg_rows", 432, 2),
    ("neg_half", 434, 2),
    ("target", 436, 2),
    ("jump", 438, 1),
    ("chat", 439, 1),
    ("batch", 444, 1),  # Next batch_count
)
# Harness variables after the fields, in the order `globals` lays them out.
GLOBALS = (
    ("flags", 1),  # netchesszx_review_flags
    ("every_x", 1),  # netchesszx_review_every_x: seconds XOR 3
    ("theme", 1),  # netchesszx_board_theme_index
    ("ticks", 1),  # net_uart_direct_idle_ticks (Next, Spectranext)
    ("menu_key", 1),  # what the menu stub stores in key
    ("pre_count", 2),  # polls answering pre_key before the_key
    ("pre_key", 1),
    ("the_key", 1),  # then 0x20 and 0x21 in turn
)
RECORD = 1 + 4 * 2 + 3 * 2 + 30 + 1
BATCH = 120
# (label, defines, 3D board, 60 Hz idle ticks or None)
TARGETS = (
    (
        "Classic",
        (
            "-DATLAS_JOURNAL",
            "-DNETCHESSZX_RECOVERY",
            "-DNETCHESSZX_JOURNAL_HOOK",
            "-DNETCHESSZX_CLASSIC_BOOT",
            "-DNETCHESSZX_HIGH_SCRATCH",
        ),
        True,
        None,
    ),
    ("Classic 2D", ("-DNETCHESSZX_HIGH_SCRATCH",), False, None),
    (
        "Next",
        (
            "-DATLAS_JOURNAL",
            "-DNETCHESSZX_RECOVERY",
            "-DNETCHESSZX_JOURNAL_HOOK",
            "-DSTJ_SAVELOAD",
            "-DNETCHESSZX_NEXT",
            "-DNETCHESSZX_NEXT_BANKING",
        ),
        True,
        0x5A,
    ),
    (
        "Spectranext",
        (
            "-DATLAS_JOURNAL",
            "-DNETCHESSZX_RECOVERY",
            "-DNETCHESSZX_JOURNAL_HOOK",
            "-DNETCHESSZX_SPECTRANEXT",
            "-DNETCHESSZX_FS_XFS",
            "-DNETCHESSZX_TZ=0",
        ),
        True,
        0xB4,
    ),
)

OPS = r"""
op_table:
    DEFW op_poke, op_fill, op_menus, op_case

; Keep the module menu strings; each case starts from them.
op_menus:
    ld hl, _menu_labels
    ld de, menu_save
    ld bc, LABELS_SIZE
    ldir
    ld hl, _menu_groups
    ld bc, GROUPS_SIZE
    ldir
    jp next_op

; DEFB seed, the FIELDS bytes, the GLOBALS bytes: one study_step_ovl().
op_case:
    ld hl, menu_save
    ld de, _menu_labels
    ld bc, LABELS_SIZE
    ldir
    ld de, _menu_groups
    ld bc, GROUPS_SIZE
    ldir
    call fetch
    ld e, a
    ld hl, WS
    ld bc, WS_SIZE
case_fill:
    ld (hl), e
    ld a, e
    add a, a
    add a, a
    add a, e
    add a, 0x35
    ld e, a
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, case_fill
    ld hl, field_table
case_field:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, d
    inc a
    jr z, case_globals
    ld b, (hl)
    inc hl
    push hl
    ld hl, WS
    add hl, de
case_bytes:
    push hl
    call fetch
    pop hl
    ld (hl), a
    inc hl
    djnz case_bytes
    pop hl
    jr case_field
case_globals:
    ld hl, globals
    ld b, GLOBALS_SIZE
case_global:
    push hl
    call fetch
    pop hl
    ld (hl), a
    inc hl
    djnz case_global
    ld hl, 0
    ld (call_hash), hl
    ld (call_count), hl
    ld (frames), hl
    ld (polls), hl
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 0xff
    ld (hl), 0xa5
    ldir
    ld hl, WS
    call _study_step_ovl
    ld a, l
    ld (step_l), a
    ld hl, 0xfe00
case_depth:
    ld a, (hl)
    cp 0xa5
    jr nz, case_log
    inc l
    jr nz, case_depth
case_log:
    xor a
    sub l
    ld (depth), a
    ld a, (step_l)
    call log_a
    ld hl, (call_hash)
    call log_hl
    ld hl, (call_count)
    call log_hl
    ld hl, (frames)
    call log_hl
    ld hl, (polls)
    call log_hl
    ld hl, WS
    ld bc, WS_SIZE
    call hash_block
    call log_hl
    ld hl, _menu_labels
    ld bc, LABELS_SIZE
    call hash_block
    call log_hl
    ld hl, _menu_groups
    ld bc, GROUPS_SIZE
    call hash_block
    call log_hl
    ld hl, WS + STEP_FIELDS
    ld b, 30
    call log_block
    ld a, (depth)
    call log_a
    jp next_op

; HL = start, BC = count: HL = the bytes hashed (h * 33 + byte).
hash_block:
    ld de, 0
hash_block_loop:
    ld a, (hl)
    push hl
    ex de, hl
    ld d, h
    ld e, l
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    ld e, a
    ld d, 0
    add hl, de
    ex de, hl
    pop hl
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, hash_block_loop
    ex de, hl
    ret

; A = call id: count the call and fold the id into call_hash.
stub_enter:
    push hl
    ld hl, (call_count)
    inc hl
    ld (call_count), hl
    pop hl
; Fold A into call_hash; BC, DE and HL survive.
hash_a:
    push de
    push hl
    ld hl, (call_hash)
    ld d, h
    ld e, l
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    ld e, a
    ld d, 0
    add hl, de
    ld (call_hash), hl
    pop hl
    pop de
    ret

; Fold the text at HL with its NUL (64 bytes at most).
hash_str:
    ld b, 64
hash_str_loop:
    ld a, (hl)
    call hash_a
    or a
    ret z
    inc hl
    djnz hash_str_loop
    ret

; A callee may change AF, BC, DE and HL: every stub returns them changed.
scramble:
    ld a, 0x5a
; Return A in L.
ret_l:
    ld l, a
    ld h, 0xc3
    ld bc, 0x9e37
    ld de, 0x79b9
    xor a
    ld a, 0x96
    scf
    ret

stub_void:
    call stub_enter
    jp scramble

_spectrum_gui_set_status:
    ld a, 1
    jr stub_text
_spectrum_render_input:
    ld a, 2
    jr stub_text
_spectrum_gui_notify_persistent:
    ld a, 3
stub_text:
    call stub_enter
    call hash_str
    jp scramble

; (text, is_error) from the zsdcc stack frame.
_spectrum_gui_notify:
    ld a, 4
    call stub_enter
    ld hl, 4
    add hl, sp
    ld a, (hl)
    call hash_a
    dec hl
    ld a, (hl)
    dec hl
    ld l, (hl)
    ld h, a
    call hash_str
    jp scramble

; The panel marker spec: row, column, attribute, glyph, NUL.
_spectrum_render_ikkle_abs_at:
    ld a, 5
    call stub_enter
    ld b, 5
ikkle_loop:
    ld a, (hl)
    call hash_a
    inc hl
    djnz ikkle_loop
    jp scramble

_spectrum_frame_wait:
    ld hl, (frames)
    inc hl
    ld (frames), hl
    jp scramble

_spectrum_key_poll:
    ld hl, (polls)
    inc hl
    ld (polls), hl
    ld hl, (pre_count)
    ld a, h
    or l
    jr z, key_poll_key
    dec hl
    ld (pre_count), hl
    ld a, (pre_key)
    jp ret_l
key_poll_key:
    ld hl, the_key
    ld a, (hl)
    ld c, 0x21
    cp 0x20
    jr z, key_poll_next
    dec c
key_poll_next:
    ld (hl), c
    jp ret_l

; A menu pick runs a callback that stores its key, as study_file does.
_spectrum_gui_handle_menu_key:
    ld a, 8
    call stub_enter
    ld a, l
    call hash_a
    ld a, (menu_key)
    ld (WS + 203), a
    jp scramble

_spectrum_gui_hide_menu:
    ld a, 9
    jp stub_void

_taboption_set_menu:
    ld a, 10
    call stub_enter
    ld de, _taboption_menu
    or a
    sbc hl, de
    ld a, 1
    jr z, set_menu_id
    add hl, de
    ld de, _spectrum_study_menu
    or a
    sbc hl, de
    ld a, 2
    jr z, set_menu_id
    ld a, 3
set_menu_id:
    call hash_a
    jp scramble

_spectrum_gui_toggle_board_view:
    ld a, 11
    jp stub_void

_netchesszx_board_theme_apply:
    ld a, 12
    call stub_enter
    ld hl, 2
    add hl, sp
    ld a, (hl)
    call hash_a
    jp scramble

_spectrum_gui_restore_board_area:
    ld a, 13
    jp stub_void

_spectrum_next_3d_toggle:
    ld a, 14
    jp stub_void

_spectrum_gui_redraw_board_squares:
    ld a, 15
    jp stub_void

; (row, col) from the zsdcc stack frame.
_spectrum_gui_redraw_square:
    ld a, 16
    call stub_enter
    ld hl, 2
    add hl, sp
    ld a, (hl)
    call hash_a
    inc hl
    ld a, (hl)
    call hash_a
    jp scramble

_taboption_menu:
    DEFB 0
globals:
_netchesszx_review_flags:
    DEFB 0
_netchesszx_review_every_x:
    DEFB 0
_netchesszx_board_theme_index:
    DEFB 0
_net_uart_direct_idle_ticks:
    DEFB 0
menu_key:
    DEFB 0
pre_count:
    DEFW 0
pre_key:
    DEFB 0
the_key:
    DEFB 0
call_hash:
    DEFW 0
call_count:
    DEFW 0
frames:
    DEFW 0
polls:
    DEFW 0
step_l:
    DEFB 0
depth:
    DEFB 0
menu_save:
    DEFS 64
"""

OP_MENUS, OP_CASE = 3, 4

DEFAULT = {
    "seed": 0,
    "total": 10,
    "cursor": 4,
    "ui_phase": 2,
    "result": 1,
    "key": 0,
    "io_len": 15,
    "input_pos": 0,
    "error": 0,
    "cache_owned": 1,
    "san_mode": 0,
    "view_valid": 1,
    "playing": 0,
    "menu_open": 0,
    "key_held": 0,
    "view_row": 0,
    "marked": 4,
    "io1": 0x80,
    "move0": 1,
    "neg_rows": -19 & 0xFFFF,
    "neg_half": -9 & 0xFFFF,
    "target": 0,
    "jump": 0,
    "chat": 0,
    "batch": 0,
    "flags": 0,
    "every_x": 2,
    "theme": 0,
    "ticks": 0,
    "menu_key": 0,
    "pre_count": 0,
    "pre_key": 0,
    "the_key": 0x20,
}

SPECIAL_KEYS = (0x97, 0x8B, 0x8F, 0x98, 0x95, 0x9A, 0x99, 0x9B)
NAV_KEYS = (0x81, 0x82, 0x83, 0x84) + tuple(map(ord, "qQaAoOpP"))
EXIT_KEYS = (27, 0x8A, 0x91)
OTHER_KEYS = (0x20, 0x7F, 0x80, 0x85, 0x90, 0x96, 0x9C, 0xFF, 1)


def window_view(cursor: int, rows: int = 19) -> int:
    """A view_row that keeps the cursor's row in the window."""
    row = (cursor - 1 if cursor else 0) >> 1
    return max(row - rows // 2, 0)


def case(**fields: int) -> dict[str, int]:
    out = dict(DEFAULT)
    if "cursor" in fields and "marked" not in fields:
        out["marked"] = fields["cursor"]
    if "cursor" in fields and "view_row" not in fields:
        out["view_row"] = window_view(fields["cursor"])
    out.update(fields)
    return out


def phase_cases() -> list[dict[str, int]]:
    """Every phase but 2: the result, record, board, error and exit rules."""
    out = []
    for phase in (*range(16), 0x80, 0xFF):
        if phase == 2:
            continue
        for result in (0, 1, 0x80):
            out.append(case(ui_phase=phase, result=result))
    for phase in (3, 4):
        for result in (0, 1):
            for io_len in (15, 14, 0, 30, 0xFF):
                for move0 in (0, 1, 0xC0):
                    out.append(
                        case(ui_phase=phase, result=result, io_len=io_len, move0=move0)
                    )
    for phase in (5, 6, 7):
        for result in (0, 1):
            for jump in (0, 1, 0x40):
                for cursor, target, batch in (
                    (4, 4, 0),
                    (4, 9, 0),
                    (4, 1, 0),
                    (0, 0, 0),
                    (0xFFFF, 0, 0),
                    (1, 0, 0),
                    (0, 1, 0),
                    (6, 2, 3),
                    (2, 6, 2),
                    (300, 2, 0),
                ):
                    out.append(
                        case(
                            ui_phase=phase,
                            result=result,
                            jump=jump,
                            cursor=cursor,
                            target=target,
                            batch=batch,
                            io1=0x80,
                        )
                    )
    for error in (0, 1, 2, 3, 4, 5, 6, 0xFF):
        for owned in (0, 1, 2):
            out.append(
                case(ui_phase=8, error=error, cache_owned=owned, playing=1, menu_open=1)
            )
            out.append(
                case(
                    ui_phase=10, error=error, cache_owned=owned, playing=4, menu_open=0
                )
            )
    for result in (0, 1):
        for error in (0, 1, 5):
            for owned in (0, 1):
                out.append(
                    case(ui_phase=9, result=result, error=error, cache_owned=owned)
                )
    for result in (0, 1):
        for batch in (0, 1, 2, 4, 17, 18, 255):
            for io_len in (0, 15, 30, 60, 255, 14, 45):
                for cursor, target in ((8, 3), (3, 8)):
                    out.append(
                        case(
                            ui_phase=13,
                            result=result,
                            batch=batch,
                            io_len=io_len,
                            cursor=cursor,
                            target=target,
                            io1=0x80 if io_len % 2 else 0x20,
                        )
                    )
    return out


def prologue_cases() -> list[dict[str, int]]:
    """Phase 2 up to the key wait: first paint, window, marker and notice."""
    out = []
    for flags in (0, 4, 0xFF, 0xFB):
        for cursor, total in ((0, 0), (3, 5), (5, 5), (0, 9), (0xFFFF, 0xFFFF)):
            out.append(
                case(view_valid=0, flags=flags, cursor=cursor, total=total, playing=1)
            )
    for rows, half in ((19, 9), (7, 3)):
        for cursor, total in (
            (0, 0),
            (1, 1),
            (2, 40),
            (39, 40),
            (40, 40),
            (21, 99),
            (0x1234, 0xFFFF),
            (0xFFFF, 0xFFFF),
        ):
            row = (cursor - 1 if cursor else 0) >> 1
            for view_row in {
                0,
                row,
                max(row - rows + 1, 0),
                max(row - rows, 0),
                row + 1,
                0xFFF0,
            }:
                for marked in (cursor, 0, 0xFFFF, (cursor + 1) & 0xFFFF):
                    out.append(
                        case(
                            cursor=cursor,
                            total=total,
                            view_row=view_row,
                            marked=marked,
                            neg_rows=-rows & 0xFFFF,
                            neg_half=-half & 0xFFFF,
                            cache_owned=marked & 1,
                            playing=(cursor ^ marked) & 1,
                            the_key=0x20,
                        )
                    )
    for playing in (0, 1, 4):
        for owned in (0, 1):
            for chat in (0, 1, 2, 4, 6, 8, 0xF9):
                for key in (0, 0x99, 0x98):
                    out.append(
                        case(
                            cursor=7,
                            total=12,
                            marked=6,
                            playing=playing,
                            cache_owned=owned,
                            chat=chat,
                            key=key,
                        )
                    )
                    out.append(
                        case(
                            cursor=7,
                            total=12,
                            marked=7,
                            playing=playing,
                            cache_owned=owned,
                            chat=chat,
                            key=key,
                        )
                    )
    return out


def wait_cases(hz60: int | None) -> list[dict[str, int]]:
    """The key wait: held keys, releases and EVERY's countdown at 50/60 Hz."""
    out = []
    ticks = (0, 0x5A, 0xB4, 0x2D)
    for every_x in (2, 1, 0, 7, 0x60):
        for tick in ticks if hz60 else (0,):
            out.append(
                case(
                    playing=1,
                    every_x=every_x,
                    ticks=tick,
                    pre_count=0xFFFF,
                    the_key=0x81,
                )
            )
    out.append(case(playing=1, every_x=3, ticks=hz60 or 0, pre_count=0xFFFF))
    out.append(
        case(playing=4, every_x=2, pre_count=0xFFFF, pre_key=0x55, key_held=0x55)
    )
    out.append(case(playing=1, menu_open=1, every_x=2, pre_count=200, the_key=27))
    out.append(case(playing=1, menu_open=0, every_x=0x62, pre_count=40, the_key=0x84))
    for held in (0, 0x83, 0x20):
        for pre_key in (0, held, 0x84):
            for pre_count in (0, 1, 3):
                for the_key in (held, 0x83, 0x20, 0):
                    out.append(
                        case(
                            key_held=held,
                            pre_key=pre_key,
                            pre_count=pre_count,
                            the_key=the_key,
                            cursor=5,
                            total=9,
                        )
                    )
    return out


def key_cases(board_3d: bool) -> list[dict[str, int]]:
    """One key per case: TAB and the menu, exits, steps and the actions."""
    out = []
    keys = SPECIAL_KEYS + NAV_KEYS + EXIT_KEYS + OTHER_KEYS
    for cursor, total in (
        (0, 0),
        (0, 6),
        (3, 6),
        (6, 6),
        (0xFFFF, 0xFFFF),
        (0xFFFE, 0xFFFF),
        (9, 3),
    ):
        for key in keys:
            for playing in (0, 1):
                out.append(
                    case(
                        cursor=cursor,
                        total=total,
                        the_key=key,
                        playing=playing,
                        cache_owned=key & 1,
                        theme=key,
                        san_mode=(key >> 1) & 1,
                        batch=cursor & 0xFF,
                    )
                )
    for menu_open in (0, 1, 2):
        for playing in (0, 1):
            for san_mode in (0, 1):
                for menu_key in (
                    0,
                    0x99,
                    0x97,
                    0x91,
                    27,
                    0x8A,
                    0x81,
                    0x8B,
                    0x61,
                    0x9A,
                    0x95,
                ):
                    out.append(
                        case(
                            the_key=0x90,
                            menu_open=menu_open,
                            playing=playing,
                            san_mode=san_mode,
                            menu_key=menu_key,
                            cursor=2,
                            total=8,
                        )
                    )
    for menu_open in (1, 3):
        for key in (27, 0x8A, 0x91, 0x99, 0x84, 0x20, 0x90 ^ 0x20):
            for menu_key in (0, 0x99, 0x91, 0x84, 27, 0x8F):
                out.append(
                    case(
                        the_key=key,
                        menu_open=menu_open,
                        menu_key=menu_key,
                        playing=key & 1,
                        cursor=1,
                        total=4,
                    )
                )
    for theme in (0, 1, 7, 0xFE, 0xFF):
        out.append(case(the_key=0x8F, theme=theme))
    for playing in (0, 1, 4, 0x80):
        for cursor, total in ((0, 0), (2, 5), (5, 5), (6, 5)):
            out.append(case(the_key=0x99, playing=playing, cursor=cursor, total=total))
    if board_3d:
        out.append(case(the_key=0x98, menu_open=1, menu_key=0x98))
    return out


def random_cases(
    rng: random.Random, count: int, hz60: int | None
) -> list[dict[str, int]]:
    """Mixed fields: any phase, window, marker, menu state and key."""
    keys = SPECIAL_KEYS + NAV_KEYS + EXIT_KEYS + OTHER_KEYS + (0,)
    words = (0, 1, 2, 3, 15, 16, 39, 40, 41, 255, 256, 0x7FFF, 0xFFFE, 0xFFFF)
    out = []
    for _ in range(count):
        cursor, total = rng.choice(words), rng.choice(words)
        if rng.random() < 0.5:
            cursor = rng.randrange(total + 1)
        rows = rng.choice((19, 7, 1, 0))
        playing = rng.choice((0, 0, 1, 4))
        menu_open = rng.choice((0, 0, 0, 1))
        c = case(
            seed=rng.randrange(256),
            ui_phase=rng.choice((2, 2, 2, 2, 2, 2) + tuple(range(14))),
            result=rng.choice((0, 1, 1)),
            cursor=cursor,
            total=total,
            key=rng.choice((0, 0, 0x99, 0x20)),
            io_len=rng.choice((15, 15, 0, 30, 45, 60)),
            error=rng.choice((0, 0, 1, 2, 4, 5, 9)),
            cache_owned=rng.choice((0, 1)),
            san_mode=rng.choice((0, 1)),
            view_valid=rng.choice((0, 1, 1, 1)),
            playing=playing,
            menu_open=menu_open,
            key_held=rng.choice((0, 0, 0x20, 0x81)),
            view_row=rng.choice(
                (0, window_view(cursor, max(rows, 1)), 0xFFFF, rng.randrange(0x10000))
            ),
            marked=rng.choice((cursor, cursor, 0, 0xFFFF, rng.randrange(0x10000))),
            move0=rng.choice((0, 1)),
            neg_rows=-rows & 0xFFFF,
            neg_half=-(rows // 2) & 0xFFFF,
            target=rng.choice((cursor, 0, total, rng.randrange(0x10000))),
            jump=rng.choice((0, 0, 1)),
            chat=rng.choice((0, 0, 2, 4, 6, 1)),
            batch=rng.choice((0, 1, 2, 3, 4)),
            io1=0x80,
            flags=rng.choice((0, 4, 0xFF)),
            every_x=rng.choice((1, 2, 2, 0x62)),
            theme=rng.randrange(256),
            ticks=rng.choice((0, 0x5A, 0xB4)) if hz60 else 0,
            menu_key=rng.choice(keys),
            pre_count=rng.choice((0, 0, 1, 2, 5, 30)),
            pre_key=rng.choice((0, 0x20, 0x81)),
            the_key=rng.choice(keys),
        )
        if playing and not menu_open and rng.random() < 0.3:
            c["pre_count"] = 0xFFFF  # EVERY's countdown ends the wait
            c["every_x"] = rng.choice((1, 2))
        out.append(c)
    return out


def script(cases: list[dict[str, int]]) -> str:
    lines = ["script:", f"    DEFB {OP_MENUS}"]
    for c in cases:
        data = [OP_CASE, c["seed"] & 0xFF]
        for name, _, size in FIELDS:
            data += list(c[name].to_bytes(size, "little"))
        for name, size in GLOBALS:
            data += list(c[name].to_bytes(size, "little"))
        lines.append("    DEFB " + ", ".join(str(b) for b in data))
    return "\n".join(lines) + "\n    DEFB 0\n"


def helpers() -> str:
    """zsdcc runtime helpers the C reference and Next's C walk copy with."""
    directory = Path(required_tool("zcc")).parent.parent / "libsrc/l/sdcc"
    return "\n".join(
        (directory / f"{name}.asm").read_text(encoding="ascii")
        for name in ("____sdcc_2_copy_src_mhl_dst_deix", "____sdcc_4_ldi_nosave_bc")
    )


def header(board_3d: bool) -> tuple[str, str]:
    table = "".join(
        f"    DEFW {offset}\n    DEFB {size}\n" for _, offset, size in FIELDS
    )
    return (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nWS EQU 0x{WS:04x}\nWS_SIZE EQU {WS_SIZE}\n"
        f"STEP_FIELDS EQU {STEP_FIELDS}\nLABELS_SIZE EQU {LABELS_SIZE}\n"
        f"GROUPS_SIZE EQU {36 if board_3d else 31}\n"
        f"GLOBALS_SIZE EQU {sum(size for _, size in GLOBALS)}\n"
    ), "field_table:\n" + table + "    DEFW 0xffff\n"


def cases_for(target: str, board_3d: bool, hz60: int | None) -> list[dict[str, int]]:
    rng = random.Random(f"study-ui-{target}")
    cases = (
        phase_cases()
        + prologue_cases()
        + wait_cases(hz60)
        + key_cases(board_3d)
        + random_cases(rng, 600, hz60)
    )
    for index, c in enumerate(cases):
        if not c["seed"]:
            c["seed"] = index * 37 + 11
    return cases


def run_target(
    label: str, defines: tuple[str, ...], board_3d: bool, hz60: int | None
) -> tuple[int, int, int, int]:
    cases = cases_for(label, board_3d, hz60)
    batches = [cases[i : i + BATCH] for i in range(0, len(cases), BATCH)]
    equates, table = header(board_3d)
    extra = (helpers(),)
    publics = ("_menu_labels", "_menu_groups")
    imports = ("_study_step_ovl", "_spectrum_study_menu")
    with tempfile.TemporaryDirectory(prefix="c2asm_study_ui_") as name:
        tmp = Path(name)
        modules = {}
        for kind, flags in (("asm", ()), ("c", ("-DSTUDY_STEP_ASM=0",))):
            modules[kind] = compile_module(
                SOURCE, tmp / f"ui_{kind}.asm", defines + flags
            )
            assert f"defc _spectrum_study_ws\t=\t0x{WS:04x}" in modules[kind]
            assert ("ss_panel_mark" in modules[kind]) == (kind == "asm"), kind
            assert "brm_castle" in modules[kind], kind

        def run(job: tuple[str, int]) -> bytes:
            kind, index = job
            harness = equates + INTERPRETER + OPS + table + script(batches[index])
            # z80asm writes each library object under its own directory.
            own = tmp / f"{kind}{index}"
            own.mkdir()
            return link_and_run(
                own, kind, modules[kind], harness, publics, imports, extra
            )

        jobs = [(kind, i) for kind in ("asm", "c") for i in range(len(batches))]
        workers = min(4, os.cpu_count() or 1)
        with ThreadPoolExecutor(workers) as pool:
            logs = dict(zip(jobs, pool.map(run, jobs)))
    depth = {"asm": [], "c": []}
    outcomes = set()
    timeouts = 0
    for index, batch in enumerate(batches):
        records = {}
        for kind in ("asm", "c"):
            log = logs[(kind, index)]
            assert len(log) == RECORD * len(batch), (label, kind, index, len(log))
            records[kind] = [log[i : i + RECORD] for i in range(0, len(log), RECORD)]
        for c, asm, ref in zip(batch, records["asm"], records["c"]):
            assert asm[:-1] == ref[:-1], (
                f"{label}: ASM and C differ for {c}\n asm {asm.hex()}\n   c {ref.hex()}"
            )
            depth["asm"].append(asm[-1] or 256)
            depth["c"].append(ref[-1] or 256)
            fields = ref[1 + 7 * 2 : -1]
            request, phase = fields[198 - STEP_FIELDS], fields[201 - STEP_FIELDS]
            frames = int.from_bytes(ref[5:7], "little")
            outcomes.add((request, phase if request else -1))
            timeouts += c["pre_count"] == 0xFFFF and frames > 0
    expected = {
        (1, 2),
        (2, 2),
        (17, 2),
        (13, 12),
        (4, 7),
        (10, 7),
        (3, 3),
        (3, 4),
        (7, 5),
        (6, 6),
        (1, 8),
        (3, 9),
        (3, 11),
        (0, -1),
    }
    missing = expected - outcomes
    assert not missing, f"{label}: cases never reached {sorted(missing)}"
    assert timeouts >= 5, (label, timeouts)
    worst = max(a - c for a, c in zip(depth["asm"], depth["c"]))
    print(
        f"STUDY UI step ASM vector passed: {label} ({len(cases)} cases, "
        f"{timeouts} countdowns; stack peak ASM {max(depth['asm'])} B, "
        f"C {max(depth['c'])} B, worst case ASM - C {worst:+d} B)"
    )
    return len(cases), max(depth["asm"]), max(depth["c"]), worst


def main() -> None:
    for label, defines, board_3d, hz60 in TARGETS:
        run_target(label, defines, board_3d, hz60)


if __name__ == "__main__":
    main()
