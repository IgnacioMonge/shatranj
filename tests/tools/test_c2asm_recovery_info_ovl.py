#!/usr/bin/env python3
"""Run recovery_capture_live_ovl (src/spectrum/overlay/recovery_ovl.c, the
RECOVERY CAPTURE core with the STJ2 INFO start, date and result folded in)
as the hand-written Z80 of Classic and Next and as its C
(RECOVERY_INFO_ASM=0) over INFO starts and skips, both colours and
transports, names of every length, FAT dates with month and day 0, months
13..15, Februaries, year wraps and day deltas both ways, every result notice
(empty, NULL, already set, game not over), and every CAPTURE outcome (encode
failure, SAVE with its name stamp, checkpoint with and without PLAYED). Both
must return the same value, leave the same INFO, context, scratch and six
bytes after the payload, and call the FAT clock,
time snapshot, encoder and WRITE in the same order with the same arguments
(the meta and live position by content, since the frames differ). The ASM
may not reach deeper into the stack than the C, and seeded mutants of the
ASM must fail."""

from __future__ import annotations

import random
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from c2asm_calls import FILL_STACK, LOG_A, RESULT_START, helpers, result_next
from c2asm_vectors import ALL_TARGETS as TARGETS
from c2asm_vectors import Vector, compile_functions

SOURCE = "src/spectrum/overlay/recovery_ovl.c"
ASM_NAMES = (
    "recovery_view_identity",
    "recovery_view_over",
    "recovery_view_ply",
    "recovery_view_host",
    "recovery_capture_live_ovl",
)
C_NAMES = (
    "recovery_info_name",
    "recovery_month_days",
    "recovery_info_date",
    "recovery_b32",
    "recovery_save_stamp",
    "recovery_info_start",
    "recovery_info_result",
    "recovery_capture_live_ovl",
)
# Overlay scratch per target (src/spectrum/lowram_map.h).
SCRATCH = {"Classic": 0x672B, "Next": 0x3C78, "SpectraNext": 0x672B}
LINK_MATCH = 0x5BD7  # read only on SpectraNext, seeded with castle bit 0
BOARD = 0x5F60
CASE = 82
LOG = 96  # D Y T S, B + snapshot pointer + meta + buffer + position, W + ctx
RECORD = 1 + LOG + 32 + 8 + 160 + 6 + 2 + 6
BATCH = 70
POOL = 416
SEED = 0x5EC0

HARNESS = f"""
SECTION code_user
{RESULT_START}
next_case:
    ld hl,(case_ptr)
    ld de,c_rec
    ld bc,CASE
    ldir
    ld (case_ptr),hl
    ld hl,(result_ptr)
    ld d,h
    ld e,l
    inc de
    ld (hl),0
    ld bc,RECORD - 1
    ldir
    ld a,(c_board)
    call pool_at
    ld de,BOARD
    ld bc,64
    ldir
    ld a,(c_stj)
    call pool_at
    ld de,_spectrum_stj_info
    ld bc,32
    ldir
    ld a,(c_link)
    ld (_spectrum_stj_info + 20),a
    ld a,(c_sday)
    ld (_spectrum_stj_info + 24),a
    ld a,(c_result)
    ld (_spectrum_stj_info + 21),a
    ld a,(c_time)
    call pool_at
    ld de,time_view
    ld bc,11
    ldir
    ld a,(c_scratch)
    call pool_at
    ld de,SCRATCH
    ld bc,160
    ldir
    ld a,(c_state)
    call pool_at
    ld de,_netchesszx_session_state
    ld bc,25
    ldir
    ld hl,(c_ply)
    ld (_netchesszx_session_state),hl
    ld a,(c_over)
    ld (_netchesszx_session_state + 12),a
    ld a,(c_local)
    ld (_netchesszx_local_color),a
    ld a,(c_transport)
    ld (_netchesszx_transport),a
    ld a,(c_host)
    ld (_netchesszx_host_color),a
    ld a,(c_flipped)
    ld (_spectrum_board_view_flipped),a
    ld a,(c_side)
    ld (_side_to_move),a
    ld a,(c_castle)
    ld (_castle_rights),a
    and 1
    ld (LINK_MATCH),a
    ld a,(c_ep)
    ld (_ep_square),a
    ld hl,c_player
    ld de,PLAYER
    ld bc,11
    ldir
    ld hl,c_peer
    ld de,PEER
    ld bc,11
    ldir
    ld hl,c_text
    ld de,text_guard
    ld bc,24
    ldir
    ld hl,0
    ld a,(c_text_on)
    or a
    jr z,text_set
    ld hl,text_buf
text_set:
    ld (RESULT_PTR),hl
    ld hl,c_ctx
    ld de,ctx_buf
    ld bc,8
    ldir
    ld hl,(result_ptr)
    inc hl
    ld (log_ptr),hl
{FILL_STACK}
    ld hl,ctx_buf
    push hl
    ld a,(c_flags)
    push af
    inc sp
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    call _recovery_capture_live_ovl
    inc sp
    pop de
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld a,l
    ld hl,(result_ptr)
    ld (hl),a
    ld de,(result_ptr)
    ld hl,1 + LOG
    add hl,de
    ex de,hl
    ld hl,_spectrum_stj_info
    ld bc,32
    ldir
    ld hl,ctx_buf
    ld bc,8
    ldir
    ld hl,SCRATCH
    ld bc,160
    ldir
    ld hl,(c_ctx)                   ; OUT + 60: the name stamp of a SAVE
    ld bc,60
    add hl,bc
    ld bc,6
    ldir
    ld hl,0xfe00
    ld b,0xf0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ex de,hl
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ex de,hl
    ld hl,saved_sp
    ld bc,6
    ldir
{result_next("next_case")}
pool_at:
    ld l,a
    ld h,0
    ld bc,pool
    add hl,bc
    ret
{LOG_A}
; Log B bytes from HL.
log_copy:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_copy
    ret

; Stubs: log the call and its arguments, then return with every other
; register changed.
_spectrum_net_runtime_fat_date:
    ld a,0x44
    call log_a
    ld hl,(c_date)
    jr trash
_spectrum_net_runtime_fat_day_delta:
    ld a,0x59
    call log_a
    ld hl,(c_delta)
    jr trash
_spectrum_net_runtime_fat_time:
    ld a,0x54
    call log_a
    ld hl,(c_ftime)
    jr trash
_spectrum_time_snapshot:
    ld a,0x53
    call log_a
    ld hl,time_view
    jr trash
; uint8_t restore_build_b64_ovl(snapshot, meta, b64)
_restore_build_b64_ovl:
    ld a,0x42
    call log_a
    ld hl,2
    add hl,sp
    ld b,2
    call log_copy
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ex de,hl
    ld b,11
    call log_copy
    pop hl
    ld b,2
    call log_copy
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld b,67
    call log_copy
    ld a,(c_restore)
    ld l,a
    ld h,0x5a
    jr trash
_recovery_write_ovl_entry:
    ld a,0x57
    call log_a
    ld hl,ctx_buf
    ld b,8
    call log_copy
    ld a,(c_write)
    ld l,a
    ld h,0xa5
trash:
    ld bc,0xdead
    ld de,0xbeef
    ld a,0x5a
    scf
    ret

; Session storage and game state, apart and out of order.
_ep_square: defb 0
pad1: defs 3, 0x11
_netchesszx_host_color: defb 0
pad2: defs 2, 0x22
_castle_rights: defb 0
_netchesszx_session_state: defs 25
pad3: defb 0x33
_side_to_move: defb 0
pad4: defs 5, 0x44
_netchesszx_local_color: defb 0
_spectrum_board_view_flipped: defb 0
pad5: defs 2, 0x55
_netchesszx_transport: defb 0
_spectrum_stj_info: defs 32
text_guard: defb 0
text_buf: defs 23
time_view: defs 11
ctx_buf: defs 8
log_ptr: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
c_rec:
c_board: defb 0
c_stj: defb 0
c_time: defb 0
c_scratch: defb 0
c_state: defb 0
c_link: defb 0
c_sday: defb 0
c_result: defb 0
c_local: defb 0
c_transport: defb 0
c_host: defb 0
c_flipped: defb 0
c_over: defb 0
c_side: defb 0
c_castle: defb 0
c_ep: defb 0
c_ply: defw 0
c_date: defw 0
c_delta: defw 0
c_ftime: defw 0
c_text_on: defb 0
c_text: defs 24
c_player: defs 11
c_peer: defs 11
c_ctx: defs 8
c_flags: defb 0
c_restore: defb 0
c_write: defb 0
c_end:
"""

TEXTS = (
    b"STALEMATE: DRAW",
    b"DRAW AGREED",
    b"CHECKMATE: YOU WON",
    b"CHECKMATE: YOU LOST",
    b"RESIGNATION: YOU WON",
    b"RESIGNATION: YOU LOST",
    b"",
    b"N",
    b"C",
    b"S",
    b"D",
    b"XN",
    b"CN",
    b"OPPONENT LEFT",
)
LETTERS = b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_"

# (pattern, replacement) in the ASM functions: each mutant must change some
# record of the probe cases.
MUTANTS = (
    (r"(ld\s+a,\(_spectrum_stj_info \+ )20\)", r"\g<1>21)"),
    (r"(ld\s+a,\(_spectrum_stj_info \+ )24\)", r"\g<1>28)"),
    (r"(jr\s+)nz(,rcl_result\n)", r"\g<1>z\2"),
    (r"(jr\s+)z(,rcl_names)", r"\g<1>nz\2"),
    (r"(ELSE\n\s+ld\s+a,)1(\n\s+jr\s+nz,rcl_link)", r"\g<1>2\2", "Classic", "Next"),
    (r"(ld\s+a,)2(\n\s+jr\s+z,rcl_link)", r"\g<1>1\2", "SpectraNext"),
    (r"(_recovery_link_match\)\n\s+)or(\s+a)", r"\g<1>cp\2", "SpectraNext"),
    (r"(ld\s+a,)3(\n\s+jr\s+nz,rcl_link)", r"\g<1>2\2", "SpectraNext"),
    (r"(ld\s+a,)1(\n\s*ELSE)", r"\g<1>0\2", "SpectraNext"),
    (r"(ld\s+a,c\n\s+)dec(\s+a\n\s*IF)", r"\g<1>inc\2"),
    (r"(and\s+)0x1f", r"\g<1>0x0f"),
    (r"xor(\s+l\n\s+srl)", r"and\1"),
    (r"srl\s+h(\n\s+rr\s+a)", r"nop\1"),
    (r"rr\s+a\n", r"rra\n"),
    (r"(ld\s+c,a\n\s+jr\s+)z(,rcl_date_zero)", r"\g<1>c\2"),
    (r"(bit\s+7,d\n\s+jr\s+)nz", r"\g<1>z"),
    (r"(cp\s+c\n\s+jr\s+)nc", r"\g<1>c"),
    (r"(inc\s+b\n\s+ld\s+a,b\n\s+cp\s+)13", r"\g<1>12"),
    (r"(ld\s+b,c\n\s+)inc(\s+h)", r"\g<1>dec\2"),
    (r"(ld\s+b,)12", r"\g<1>11"),
    (r"(ld\s+b,12\n\s+)dec(\s+h)", r"\g<1>inc\2"),
    (r"(dec\s+c\n\s+jr\s+)nz", r"\g<1>z"),
    (r"(rcl_date_last:\n\s+call\s+rcl_month_days\n\s+ld\s+c,)a", r"\g<1>b"),
    (r"(ld\s+c,a\n\s+)ld\s+h,a(\nrcl_date_done)", r"\g<1>nop\2"),
    (r"(rcl_date_up:\n\s+inc\s+de\n\s+jr\s+)rcl_date_loop", r"\g<1>rcl_date_done"),
    (r"(rcl_date_done:\n\s+ld\s+a,b\n\s+rrca\n\s+rrca\n\s+rrca\n\s+)rrca", r"\g<1>nop"),
    (r"(add\s+hl,hl\n\s+ld\s+a,l\n\s+)or(\s+c)", r"\g<1>and\2"),
    (r"(call\s+)nz(,_spectrum_net_runtime_fat_time)", r"\g<1>z\2"),
    (r"(ld\s+\(_spectrum_stj_info \+ )24(\),hl)", r"\g<1>23\2"),
    (r"(ld\s+\(_spectrum_stj_info \+ )26(\),hl)", r"\g<1>27\2"),
    (r"(ld\s+a,b\n\s+cp\s+)2\n", r"\g<1>3\n"),
    (r"(cp\s+)8(\n\s+sbc)", r"\g<1>9\2"),
    (r"(sbc\s+a,)0xff", r"\g<1>0"),
    (r"(add\s+a,)30", r"\g<1>31"),
    (r"(ld\s+a,h\n\s+and\s+)3", r"\g<1>7"),
    (r"(ld\s+a,28\n\s+ret\s+)nz", r"\g<1>z"),
    (r"(ld\s+b,)10(\nrcl_name_loop)", r"\g<1>9\2"),
    (r"(or\s+a\n\s+jr\s+)z(,rcl_name_pad)", r"\g<1>nz\2"),
    (r"(ld\s+hl,_spectrum_stj_info \+ )21", r"\g<1>22"),
    (r"(ld\s+a,l\n\s+or\s+a\n\s+jr\s+)z(,rcl_capture)", r"\g<1>nz\2"),
    (r"(ld\s+a,d\n\s+or\s+e\n\s+jr\s+)z(,rcl_capture)", r"\g<1>c\2"),
    (r"(cp\s+)0x53", r"\g<1>0x54"),
    (r"(cp\s+)0x44", r"\g<1>0x45"),
    (r"(cp\s+)0x43", r"\g<1>0x42"),
    (r"(ld\s+\(hl\),)3(\n\s+cp)", r"\g<1>4\2"),
    (r"(ld\s+\(hl\),)1(\n\s+cp)", r"\g<1>2\2"),
    (r"(ld\s+b,)3(\n\s+ld\s+\(hl\))", r"\g<1>2\2"),
    (r"(jr\s+)z(,rcl_result_end)", r"\g<1>nz\2"),
    (r"(dec\s+de\n\s+)dec(\s+de\n)", r"\g<1>inc\2"),
    (r"(sub\s+)0x4e", r"\g<1>0x4f"),
    (r"(sub\s+0x4e\n\s+ld\s+b,)1", r"\g<1>2"),
    (r"(ld\s+a,\(hl\)\n\s+or\s+a\n\s+jr\s+)nz(,rcl_capture)", r"\g<1>z\2"),
    (r"(ld\s+a,c\n\s+or\s+a\n\s+jr\s+)z(,rcl_result_set)", r"\g<1>nz\2"),
    (r"(xor\s+)3", r"\g<1>1"),
    (r"(ld\s+bc,)64", r"\g<1>63"),
    (r"(ld\s+a,\()_side_to_move", r"\g<1>_castle_rights"),
    (r"(ld\s+a,\()_ep_square", r"\g<1>_castle_rights"),
    (r"(ld\s+de,)10(\n\s+add)", r"\g<1>9\2"),
    (r"(ld\s+b,)3(\nrcl_timers)", r"\g<1>2\2"),
    (r"(_spectrum_board_view_flipped\)\n\s+cp\s+)1", r"\g<1>2"),
    (r"(ld\s+d,)l", r"\g<1>h"),
    (r"(ld\s+hl,)10(\n\s+add\s+hl,sp)", r"\g<1>11\2"),
    (r"(jr\s+)nz(,rcl_out)", r"\g<1>z\2"),
    (r"(ld\s+hl,)6(\n\s+add\s+hl,sp)", r"\g<1>4\2"),
    (r"(or\s+a\n\s+jr\s+)nz(,rcl_built)", r"\g<1>z\2"),
    (r"inc(\s+a\n\s+jr\s+rcl_status)", r"dec\1"),
    (r"(jr\s+)z(,rcl_write)", r"\g<1>nz\2"),
    (r"(ld\s+bc,)4(\n\s+add)", r"\g<1>5\2"),
    (r"(xor\s+)1(\n\s+ld\s+l,a)", r"\g<1>3\2"),
    (r"(cpl\n\s+and\s+)2", r"\g<1>1"),
    (r"cpl(\n\s+and\s+2)", r"nop\1"),
    (r"(jr\s+)z(,rcl_played)", r"\g<1>nz\2"),
    (
        r"(rcl_played:\n\s+ld\s+de,)_recovery_record_snapshot",
        r"\g<1>_recovery_live_snapshot",
    ),
    (r"(rcl_out:\n)", r"ld de,_recovery_live_snapshot\n\1"),
    (
        r"(ld\s+hl,)_recovery_live_snapshot(\n\s+push\s+hl\n\s+call)",
        r"\g<1>_recovery_record_snapshot\2",
    ),
    (r"(ld\s+\(hl\),d\n\s+inc\s+hl\n\s+inc\s+hl\n\s+)inc(\s+hl)", r"\g<1>nop\n dec\2"),
    (r"(ld\s+hl,)60", r"\g<1>59"),
    (r"(sub\s+)80", r"\g<1>82"),
    (r"(cp\s+)64", r"\g<1>66"),
    (r"(jr\s+)c(,rcl_stamp_time)", r"\g<1>nc\2"),
    (r"(ld\s+hl,)0x5000", r"\g<1>0x5200"),
    (r"(push\s+hl\n\s+ld\s+h,)l", r"\g<1>h"),
    (r"(sub\s+)40", r"\g<1>41"),
    (r"(and\s+)15", r"\g<1>7"),
    (r"(ld\s+a,l\n\s+rrca\n\s+rrca\n\s+)rrca", r"\g<1>nop"),
    (r"(and\s+)31", r"\g<1>15"),
    (r"(and\s+)63", r"\g<1>31"),
    (r"(ld\s+b,)0x2f", r"\g<1>0x30"),
    (r"(sub\s+)10", r"\g<1>9"),
    (r"(add\s+a,)0x3a", r"\g<1>0x39"),
    (r"(ld\s+\(hl\),)b([^\n]*\n\s+inc\s+hl\n\s+ld\s+\(hl\),a\n\s+ret)", r"\g<1>a\2"),
    (r"(rcl_b32:\n\s+cp\s+)10", r"\g<1>11"),
    (r"(add\s+a,)7", r"\g<1>6"),
)


def pack(case: dict) -> bytes:
    text = case["text"]
    assert len(text) <= 22
    text_field = bytes((case["guard"],)) + text + bytes(23 - len(text))
    return struct.pack(
        "<16BHHhH B24s11s11s8s3B",
        case["board"],
        case["stj"],
        case["time"],
        case["scratch"],
        case["state"],
        case["link"],
        case["sday"],
        case["result"],
        case["local"],
        case["transport"],
        case["host"],
        case["flipped"],
        case["over"],
        case["side"],
        case["castle"],
        case["ep"],
        case["ply"],
        case["date"],
        case["delta"],
        case["ftime"],
        case["text_on"],
        text_field,
        case["player"],
        case["peer"],
        case["ctx"],
        case["flags"],
        case["restore"],
        case["write"],
    )


def name(rng: random.Random, length: int | None = None) -> bytes:
    """11 name bytes: the name, its NUL and junk, or 11 letters (no NUL)."""
    if length is None:
        length = rng.choice((0, 1, 3, 5, 9, 10, 11, rng.randrange(12)))
    body = bytes(rng.choice(LETTERS) for _ in range(length))
    if length >= 11:
        return body[:11]
    tail = bytes(rng.randrange(1, 256) for _ in range(10 - length))
    return body + b"\0" + tail


def fat_date(year: int, month: int, day: int) -> int:
    return (year << 9 | month << 5 | day) & 0xFFFF


def base(rng: random.Random, record: int) -> dict:
    # OUT stays in the screen or the scratch: SAVE writes the stamp after it.
    out = rng.choice((0, 0, rng.randrange(0x4000, 0x5700), record, 0x4100))
    ctx = bytes((out & 0xFF, out >> 8)) + bytes(rng.randrange(256) for _ in range(6))
    return {
        "board": rng.randrange(256),
        "stj": rng.randrange(256),
        "time": rng.randrange(256),
        "scratch": rng.randrange(256),
        "state": rng.randrange(256),
        "link": rng.choice((0, 0, 1, 2, 3, 0x80)),
        # SAVE leaves a started CPU game with LINK 0 and its date.
        "sday": rng.choice((0, 0, 0, 0x7E)),
        "result": rng.choice((0, 0, 0, 1, 3)),
        "local": rng.choice((0, 0, 1, 1, 2, 0x80)),
        "transport": rng.choice((0, 1, 1, 2, 0xFF)),
        "host": rng.randrange(256),
        "flipped": rng.choice((0, 0, 1, 0x80)),
        "over": rng.choice((0, 1, 1, 0x80)),
        "side": rng.randrange(256),
        "castle": rng.randrange(256),
        "ep": rng.randrange(256),
        "ply": rng.choice((0, 1, 17, 0x100, 0xFFFF, rng.randrange(0x10000))),
        "date": fat_date(rng.randrange(128), rng.randrange(16), rng.randrange(32)),
        "delta": rng.choice(
            (0, 1, -1, rng.randrange(-40, 41), rng.randrange(-400, 401))
        ),
        "ftime": rng.randrange(0x10000),
        "text_on": rng.choice((1, 1, 1, 0)),
        "guard": rng.randrange(256),
        "text": rng.choice(TEXTS),
        "player": name(rng),
        "peer": name(rng),
        "ctx": ctx,
        "flags": rng.choice((0, 1, 2, 3, 5, 7, rng.randrange(256))),
        "restore": rng.choice((0, 1, 1, 1, 0x80, 0xFF)),
        "write": rng.randrange(256),
    }


def directed(rng: random.Random, record: int) -> list[dict]:
    """Every branch, most of them several times."""
    cases = []

    def add(**fields) -> None:
        case = base(rng, record)
        case["sday"] = 0
        case.update(fields)
        cases.append(case)

    # INFO start: colour, transport and names.
    for local in (0, 1, 2, 0x80):
        for transport in (0, 1, 2, 0xFF):
            add(
                link=0,
                local=local,
                transport=transport,
                player=name(rng, rng.randrange(12)),
                peer=name(rng, rng.randrange(12)),
            )
    for length in range(12):
        add(link=0, player=name(rng, length), peer=name(rng, 11 - length))
    for sday in (1, 0x1F, 0xE0, 0xFF):
        for local in (0, 1):
            add(link=0, sday=sday, local=local)
    # Dates: zero day or month, months 13..15, every month both ways.
    for date in (
        fat_date(46, 0, 5),
        fat_date(46, 3, 0),
        fat_date(0, 0, 0),
        fat_date(127, 0, 31),
    ):
        add(link=0, date=date, delta=rng.choice((0, 5, -5)))
    for month in range(1, 16):
        for delta in (0, 1, -1, 31, -31, 400, -400):
            add(
                link=0,
                date=fat_date(rng.randrange(128), month, rng.randrange(1, 32)),
                delta=delta,
            )
    for year in (0, 1, 2, 3, 4, 63, 64, 100, 126, 127):
        for month, day, delta in (
            (2, 28, 1),
            (2, 29, 1),
            (3, 1, -1),
            (12, 31, 1),
            (1, 1, -1),
            (2, 27, 3),
            (3, 2, -3),
        ):
            add(link=0, date=fat_date(year, month, day), delta=delta)
    add(link=0, date=fat_date(127, 12, 31), delta=1)
    add(link=0, date=fat_date(0, 1, 1), delta=-1)
    add(link=0, date=fat_date(127, 12, 20), delta=1500)
    add(link=0, date=fat_date(0, 1, 9), delta=-1500)
    add(link=0, date=fat_date(46, 11, 30), delta=32767)
    add(link=0, date=fat_date(46, 11, 30), delta=-32768)
    # The name stamp of a SAVE: every month, day, hour and tens of minutes,
    # both ends of 2020..2051, and no clock.
    for year in (0, 39, 40, 41, 46, 70, 71, 72, 127):
        for month, day in ((1, 1), (12, 31), (0, 5), (7, 0)):
            add(ctx=bytes((0, 0x50)) + bytes(6), restore=1, delta=0,
                date=fat_date(year, month, day))
    for month in range(1, 13):
        for day in (9, 10, 11, month + 19):
            add(ctx=bytes((0, 0x51)) + bytes(6), restore=1, delta=0,
                date=fat_date(46, month, day),
                ftime=((month * 2 + day) % 24) << 11 | (day * 5 + month) % 60 << 5)
    for hour, minute in ((0, 0), (9, 9), (10, 10), (23, 59), (12, 40), (18, 30)):
        add(ctx=bytes((0, 0x52)) + bytes(6), restore=1, delta=1,
            date=fat_date(46, 11, 30), ftime=hour << 11 | minute << 5 | 29)
    # Result: every notice, colour and skip.
    for text in TEXTS:
        for local in (0, 1, 0x80):
            add(
                link=1,
                over=1,
                result=0,
                text_on=1,
                text=text,
                local=local,
                guard=rng.choice((0x4E, 0x41, 0)),
            )
    for over, result, text_on in (
        (0, 0, 1),
        (1, 1, 1),
        (1, 3, 1),
        (1, 0, 0),
        (0x80, 0, 1),
    ):
        add(link=rng.choice((0, 1)), over=over, result=result, text_on=text_on)
    # CAPTURE: encoder failure, SAVE, checkpoint with every PLAYED input.
    for restore in (0, 1, 0x80, 0xFF):
        for out in (0, 0x4234, record):
            for ply in (0, 1, 0x100, 0xFFFF):
                for flags in (0, 1, 2, 3, 0xFD, 0xFF):
                    ctx = bytes((out & 0xFF, out >> 8)) + bytes(
                        rng.randrange(256) for _ in range(6)
                    )
                    add(
                        restore=restore,
                        ctx=ctx,
                        ply=ply,
                        flags=flags,
                        link=rng.choice((1, 2)),
                        flipped=rng.choice((0, 1, 0x80)),
                    )
    return cases


def cases(record: int) -> tuple[list[dict], int]:
    rng = random.Random(SEED)
    out = directed(rng, record)
    probe = len(out)
    while len(out) % BATCH or len(out) < 1200:
        out.append(base(rng, record))
    return out, probe


def date_model(date: int, days: int) -> tuple[int, set[str]]:
    """The C recovery_info_date, recording the branches it takes."""
    year, month, day = date >> 9, (date >> 5) & 15, date & 31
    seen: set[str] = set()
    if month == 0:
        return 0, {"date_zero_month"}
    if day == 0:
        return 0, {"date_zero_day"}
    seen.add("delta_zero" if days == 0 else "delta_on" if days > 0 else "delta_back")
    if month > 12 and days:
        seen.add("month_13_15")

    def month_days(y: int, m: int) -> int:
        if m == 2:
            seen.add("feb_leap" if y & 3 == 0 else "feb_common")
            return 28 + (y & 3 == 0)
        return 30 + ((m + (m > 7)) & 1)

    while days > 0:
        day = (day + 1) & 0xFF
        if day > month_days(year, month):
            day = 1
            month = (month + 1) & 0xFF
            if month > 12:
                month = 1
                year = (year + 1) & 0xFF
                seen.add("year_on")
        days -= 1
    while days < 0:
        day = (day - 1) & 0xFF
        if day == 0:
            month = (month - 1) & 0xFF
            if month == 0:
                month = 12
                year = (year - 1) & 0xFF
                seen.add("year_back")
            day = month_days(year, month)
        days += 1
    if year > 127:
        seen.add("year_wrap")
    return (year << 9 | month << 5 | day) & 0xFFFF, seen


def branches(case: dict, want: bytes, match: bool) -> set[str]:
    """Branches of the C reference this case takes (checked on its record)."""
    seen = set()
    stj = want[1 + LOG : 1 + LOG + 32]
    if case["link"]:
        seen.add("start_skip")
    elif case["sday"]:
        seen.add("start_skip_cpu")
        assert stj[20] == 0 and stj[24] == case["sday"], (case, stj.hex())
    else:
        seen.add("start_white" if case["local"] == 0 else "start_black")
        link = 2 if case["transport"] == 1 else 3 if match and case["castle"] & 1 else 1
        assert stj[20] == link, (case, stj.hex())
        seen.add({1: "link_direct", 2: "link_mqtt", 3: "link_match"}[link])
        for key in ("player", "peer"):
            seen.add("name_full" if 0 not in case[key][:10] else "name_short")
        date, more = date_model(case["date"], case["delta"])
        seen |= more
        assert stj[24:26] == date.to_bytes(2, "little"), (case, stj.hex())
        seen.add("time_called" if date else "time_skipped")
    text = case["text"]
    if not case["over"]:
        seen.add("result_not_over")
    elif case["result"]:
        seen.add("result_set")
    elif not case["text_on"]:
        seen.add("result_null")
    else:
        first = text[:1]
        kind = {b"S": "stalemate", b"D": "draw_agreed", b"C": "checkmate"}.get(
            first, "resignation"
        )
        seen.add("notice_" + kind)
        if not text:
            seen.add("notice_empty")
        if kind in ("checkmate", "resignation"):
            last = (text[-1:] or bytes((case["guard"],)))[0]
            won = last == 0x4E
            seen.add(
                ("won" if won else "lost")
                + ("_white" if case["local"] == 0 else "_black")
            )
    out = case["ctx"][0] | case["ctx"][1] << 8
    seen.add("flipped" if case["flipped"] else "not_flipped")
    if not case["restore"]:
        seen.add("encode_failed")
    elif out:
        seen.add("save")
        date, _ = date_model(case["date"], case["delta"])
        valid = 40 <= date >> 9 < 72
        seen.add("stamp" if valid else "stamp_none")
        date, time = (date, case["ftime"]) if valid else (40 << 9, 0)
        digits = "0123456789ABCDEFGHIJKLMNOPQRSTUV"
        stamp = "".join(digits[v] for v in (
            (date >> 9) - 40, date >> 5 & 15, date & 31, time >> 11))
        stamp += f"{time >> 5 & 63:02d}"
        assert want[-14:-8] == stamp.encode(), (case, want[-14:-8], stamp)
    elif case["ply"] and not case["flags"] & 2:
        seen.add("write_played")
    elif case["ply"]:
        seen.add("write_over")
    else:
        seen.add("write_no_ply")
    return seen


BRANCHES = {
    "start_skip",
    "start_skip_cpu",
    "start_white",
    "start_black",
    "link_mqtt",
    "link_direct",
    "name_full",
    "name_short",
    "date_zero_month",
    "date_zero_day",
    "delta_zero",
    "delta_on",
    "delta_back",
    "month_13_15",
    "feb_leap",
    "feb_common",
    "year_on",
    "year_back",
    "year_wrap",
    "time_called",
    "time_skipped",
    "result_not_over",
    "result_set",
    "result_null",
    "notice_stalemate",
    "notice_draw_agreed",
    "notice_checkmate",
    "notice_resignation",
    "notice_empty",
    "won_white",
    "won_black",
    "lost_white",
    "lost_black",
    "flipped",
    "not_flipped",
    "encode_failed",
    "save",
    "stamp",
    "stamp_none",
    "write_played",
    "write_over",
    "write_no_ply",
}


def functions_text(
    names: tuple[str, ...], defines: tuple[str, ...], tmp: Path
) -> tuple[str, dict]:
    text = compile_functions(SOURCE, names, defines, tmp)
    module = (tmp / "recovery_ovl.asm").read_text(encoding="utf-8")
    aliases = dict(re.findall(r"defc\s+(_recovery_\w+)\s*=\s*(0x[0-9a-fA-F]+)", module))
    text = "\n".join(
        line
        for line in text.splitlines()
        if not line.lstrip()
        .upper()
        .startswith((";", "EXTERN ", "GLOBAL ", "PUBLIC ", "SECTION "))
    )
    return text, {key: int(value, 16) for key, value in aliases.items()}


def build(
    tmp: Path, name: str, functions: str, where: dict, aliases: dict, pool: bytes
) -> Vector:
    equ = "".join(f"{key} EQU 0x{value:04x}\n" for key, value in where.items())
    equ += f"CASE EQU {CASE}\nRECORD EQU {RECORD}\nLOG EQU {LOG}\n"
    equ += "".join(f"defc {key} = 0x{value:04x}\n" for key, value in aliases.items())
    data = "pool:\n" + "".join(
        "    defb " + ",".join(str(b) for b in pool[i : i + 32]) + "\n"
        for i in range(0, len(pool), 32)
    )
    text = (
        equ
        + HARNESS
        + data
        + "group_start:\n"
        + functions
        + "\ngroup_end:\n"
        + helpers()
        + f"\ncase_data: defs {BATCH * CASE}\nresult_data: defs {BATCH * RECORD}\n"
    )
    vector = Vector(tmp, name, text, ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    assert vector.address("c_end") - vector.address("c_rec") == CASE
    return vector


def run(vector: Vector, batch: list[bytes], timeout=None) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=2_000_000_000, timeout=timeout)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


ABI = struct.pack("<HHH", 0xFF00, 0x1234, 0x5C3A)


def compare(asm: list[bytes], c: list[bytes], where: str) -> None:
    for index, (got, want) in enumerate(zip(asm, c)):
        stack = RECORD - 8
        assert got[:stack] == want[:stack], (where, index, got.hex(), want.hex())
        assert got[stack + 2 :] == want[stack + 2 :] == ABI, (where, index)
        low = lambda record: int.from_bytes(record[stack : stack + 2], "little")
        assert 0xFE00 < low(want) <= low(got), (
            where,
            index,
            hex(low(got)),
            hex(low(want)),
        )


def sizes(vector: Vector, labels: tuple[str, ...]) -> list[int]:
    at = [vector.address(label) for label in labels]
    return [b - a for a, b in zip(at, at[1:])]


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_recovery_info_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            scratch = SCRATCH[target]
            asm, aliases = functions_text(ASM_NAMES, defines, tmp)
            c, _ = functions_text(C_NAMES, (*defines, "-DRECOVERY_INFO_ASM=0"), tmp)
            assert "rcl_name:" in asm and "_recovery_info_name:" not in asm
            assert "rcl_name:" not in c and "_recovery_view_identity:" not in c
            assert aliases["_recovery_record_snapshot"] == scratch + 6, aliases
            assert aliases["_recovery_live_snapshot"] == scratch + 73, aliases
            for label in (
                "_recovery_player_name",
                "_recovery_peer_name",
                "_recovery_result_text",
                "_recovery_live_snapshot",
            ):
                assert f"0x{aliases[label]:04x}" in c, (target, label)
            where = {
                "BOARD": BOARD,
                "SCRATCH": scratch,
                "LINK_MATCH": LINK_MATCH,
                "PLAYER": aliases["_recovery_player_name"],
                "PEER": aliases["_recovery_peer_name"],
                "RESULT_PTR": aliases["_recovery_result_text"],
            }
            rng = random.Random(SEED ^ 0xA5)
            pool = bytes(rng.randrange(256) for _ in range(POOL))
            script, probe = cases(scratch + 6)
            packed = [pack(case) for case in script]
            batches = [packed[i : i + BATCH] for i in range(0, len(packed), BATCH)]
            asm_vector = build(tmp, f"asm_{target}", asm, where, aliases, pool)
            c_vector = build(tmp, f"c_{target}", c, where, aliases, pool)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(run(asm_vector, batch), want[index], f"{target} batch {index}")
            records = [record for chunk in want for record in chunk]
            seen: set[str] = set()
            for case, record in zip(script, records):
                seen |= branches(case, record, target == "SpectraNext")
            expected = BRANCHES | ({"link_match"} if target == "SpectraNext" else set())
            assert seen == expected, (expected - seen, seen - expected)
            probe_batches = (probe + BATCH - 1) // BATCH
            caught = 0
            for n, (pattern, repl, *only) in enumerate(MUTANTS):
                if only and target not in only:
                    continue
                assert len(re.findall(pattern, asm)) == 1, ("mutant pattern", pattern)
                mutated = re.sub(pattern, repl, asm)
                # Built outside the try: a mutant that does not assemble aborts.
                vector = build(
                    tmp, f"mutant{n}_{target}", mutated, where, aliases, pool
                )
                try:
                    for index in range(probe_batches):
                        compare(run(vector, batches[index], 20), want[index],
                                "mutant")
                # A mutant that unbalances the stack may run away for ever.
                except (AssertionError, subprocess.TimeoutExpired):
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {pattern!r} survived")
            asm_size = asm_vector.address("group_end") - asm_vector.address(
                "group_start"
            )
            c_size = c_vector.address("group_end") - c_vector.address("group_start")
            asm_parts = sizes(
                asm_vector,
                (
                    "_recovery_view_identity",
                    "_recovery_view_over",
                    "_recovery_view_ply",
                    "_recovery_view_host",
                    "_recovery_capture_live_ovl",
                    "rcl_result",
                    "rcl_capture",
                    "rcl_name",
                    "rcl_month_days",
                    "group_end",
                ),
            )
            c_parts = sizes(c_vector, tuple(f"_{n}" for n in C_NAMES) + ("group_end",))
            print(
                f"[OK] {target} RECOVERY CAPTURE + INFO: ASM = C on {len(script)} cases, "
                f"{len(BRANCHES)} branches, stack no deeper, {caught} mutants caught; "
                f"ASM {asm_size} B, C {c_size} B"
            )
            print(
                f"     {target} C: name {c_parts[0]}, month days {c_parts[1]}, "
                f"date {c_parts[2]}, start {c_parts[3]}, result {c_parts[4]}, "
                f"capture {c_parts[5]}; ASM: views {sum(asm_parts[:4])}, "
                f"start+date {asm_parts[4]}, result {asm_parts[5]}, capture "
                f"{asm_parts[6]}, name {asm_parts[7]}, month days {asm_parts[8]}"
            )


if __name__ == "__main__":
    main()
