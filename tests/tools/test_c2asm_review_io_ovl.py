#!/usr/bin/env python3
"""Run review_io_ovl (src/spectrum/overlay/review_io_ovl.c, the REVIEW_IO
overlay's dispatcher) on a Z80, as the hand-written ASM of Classic (with the
RAM cache) and Next (without) and as the C (REVIEW_IO_ASM=0).

Each case seeds the study workspace and a script for the callees. Every
callee is a stub: esx_fopen, esx_fcreate, study_open_update, esx_fclose,
esx_fwrite, esx_funlink, study_seek32, study_read, ram_read, ram_store,
study_ram_capacity, and the module's own panel_paint, note_find, note_write
and panel_move (their definitions renamed away, so the stubs are called).
study_record_bytes runs real. A stub logs its id and one argument code (the
path by label identity, the seek pointer, the buffer, the handle, the count,
panel_move's arguments), folds its arguments (the path text, the 32-bit seek
offset, esx_buf, esx_count, esx_handle, the written bytes) and the workspace
hash at the call into a call hash, and returns with AF, BC, DE and HL
changed. Reads fill the buffer with a seeded pattern.

The record of a case is the return, the call ids, the call hash, the whole
workspace raw, the last seek offset and the esx globals; ASM and C must
match, and an independent Python model of the C (call sequence and the
whole final workspace) must match the C. Every I/O call of every success
sequence is made to fail in turn, in every mode; a failed seek or read is
also followed by a failing close. The stack may not be deeper in ASM, every
label and conditional branch of both bodies must be reached, the named
model branches must all occur, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import os
import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_c2asm_review_step_ovl import (
    COVER,
    COVER_SIZE,
    cover_module,
    missed_lines,
    module_sizes,
    seen,
)
from test_c2asm_study_ui_ovl import TARGETS as UI_TARGETS
from test_c2asm_study_ui_ovl import helpers
from test_spectrum_asm_vectors import ROOT, required_tool

SOURCE = ROOT / "src/spectrum/overlay/review_io_ovl.c"
ENTRY = "_review_io_ovl"
TARGETS = tuple((t[0], t[1]) for t in UI_TARGETS if t[0] in ("Classic", "Next"))
WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR
WS_SIZE = 640  # the study context and io/input reads of up to 255 bytes
JUNK = 0xF800  # esx_buf before the call
IDS = 10
BATCH_MAX = 22
# The module's own callees, renamed away so the harness stubs are called.
STATIC_CALLEES = ("_panel_paint", "_note_find", "_note_write", "_panel_move")

# spectrum_study_t offsets (study.h); the ASM module's defc lines are checked.
IO_OFFSET, OWNER, RESULT, IO_OP, IO_LEN, PGN_OP, CACHE_OWNED = (
    180,
    199,
    202,
    204,
    205,
    209,
    213,
)
PATH, IO, INPUT, RECORD_AT, MOVE, CHAT, RAM_BYTES = 224, 267, 347, 411, 426, 439, 444

# Record layout.
R_L, R_IDS = 0, 1
R_COUNT = R_IDS + 2 * IDS
R_HASH = R_COUNT + 1
R_WS = R_HASH + 2
R_SEEK = R_WS + WS_SIZE
R_BUF = R_SEEK + 4
R_CNT = R_BUF + 2
R_RES = R_CNT + 2
R_HANDLE = R_RES + 2
R_DEEP = R_HANDLE + 1
RECORD = R_DEEP + 2

GLOBALS = (
    ("g_handle", 1),
    ("g_seek", 1),
    ("g_read_l", 1),
    ("g_read_res", 2),
    ("g_write_res", 2),
    ("g_unlink", 2),
    ("g_ram_l", 1),
    ("g_cap", 2),
    ("g_paint", 1),
    ("g_find", 1),
    ("g_nwrite", 1),
    ("g_b1", 1),
    ("g_seed", 1),
    ("fail1_at", 1),
    ("fail1_l", 1),
    ("fail1_res", 2),
    ("fail2_at", 1),
    ("fail2_l", 1),
    ("fail2_res", 2),
)
GLOBALS_SIZE = sum(size for _, size in GLOBALS)
OP_CASE, OP_DUMP = 3, 4
CACHE_PATH, NOTES_PATH, WS_PATH = 1, 2, 3

HARNESS = r"""
op_table:
    DEFW op_poke, op_fill, op_case, op_dump

; DEFB seed; pokes DEFW offset | len << 10 and len bytes; DEFW 0; globals.
op_case:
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
case_poke:
    call fetch_word
    ld a, d
    or e
    jr z, case_globals
    ld a, d
    rrca
    rrca
    and 0x3f
    ld b, a
    ld a, d
    and 3
    ld d, a
    ld hl, WS
    add hl, de
case_byte:
    push hl
    call fetch
    pop hl
    ld (hl), a
    inc hl
    djnz case_byte
    jr case_poke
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
    xor a
    ld (call_count), a
    ld (deepest), a
    ld hl, ids
    ld b, IDS * 2
ids_clear:
    ld (hl), a
    inc hl
    djnz ids_clear
    ld hl, 0xa5c3
    ld (_esx_count), hl
    ld (_esx_result), hl
    ld (last_seek), hl
    ld (last_seek + 2), hl
    ld hl, JUNK
    ld (_esx_buf), hl
    ld a, 0x3c
    ld (_esx_handle), a
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 0xff
    ld (hl), 0xa5
    ldir
    ld hl, WS
    ld bc, 0x1111
    ld de, 0x2222
    ld a, 0x33
    call ENTRY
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
    ld (touched), a
    ld a, (step_l)
    call log_a
    ld hl, ids
    ld b, IDS * 2
    call log_block
    ld a, (call_count)
    call log_a
    ld hl, (call_hash)
    call log_hl
    ld hl, WS
    ld b, 0
    call log_block
    ld b, 0
    call log_block
    ld b, WS_SIZE - 512
    call log_block
    ld hl, last_seek
    ld b, 4
    call log_block
    ld hl, (_esx_buf)
    call log_hl
    ld hl, (_esx_count)
    call log_hl
    ld hl, (_esx_result)
    call log_hl
    ld a, (_esx_handle)
    call log_a
    ld a, (deepest)
    call log_a
    ld a, (touched)
    call log_a
    jp next_op

; The marker table, after the batch's cases.
op_dump:
    ld hl, COVER
    ld c, COVER_SIZE / 256
dump_loop:
    ld b, 0
    call log_block
    dec c
    jr nz, dump_loop
    jp next_op

; HL = hash of the workspace.
ws_hash:
    ld hl, WS
    ld bc, WS_SIZE
    ld de, 0
ws_hash_loop:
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
    jr nz, ws_hash_loop
    ex de, hl
    ret

; A = call id: count it, keep it in ids, track the deepest callee entry and
; fold the id and the workspace hash into call_hash. BC, DE, HL survive.
stub_enter:
    ld (sp_probe), sp
    push hl
    push de
    push bc
    ld c, a
    ld hl, call_count
    inc (hl)
    ld a, (hl)
    cp IDS + 1
    jr nc, stub_no_id
    add a, a
    ld e, a
    ld d, 0
    ld hl, ids - 2
    add hl, de
    ld (hl), c
stub_no_id:
    ld a, c
    call hash_a
    ld hl, 0xfefe
    ld de, (sp_probe)
    or a
    sbc hl, de
    ld a, (deepest)
    cp l
    jr nc, stub_deep
    ld a, l
    ld (deepest), a
stub_deep:
    call ws_hash
    call hash_hl
    pop bc
    pop de
    pop hl
    ret

; A = the call's argument code: kept beside its id and folded.
; BC, DE and HL survive.
set_arg:
    push hl
    push de
    push af
    ld a, (call_count)
    cp IDS + 1
    jr nc, arg_skip
    add a, a
    ld e, a
    ld d, 0
    ld hl, ids - 1
    add hl, de
    pop af
    push af
    ld (hl), a
arg_skip:
    pop af
    pop de
    pop hl
    jp hash_a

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

hash_hl:
    ld a, l
    call hash_a
    ld a, h
    jp hash_a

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

; Fold esx_buf, esx_count and esx_handle: the I/O arguments.
fold_io:
    ld hl, (_esx_buf)
    call hash_hl
    ld hl, (_esx_count)
    call hash_hl
    ld a, (_esx_handle)
    jp hash_a

; NZ when this call is scripted to fail: B = its L, DE = its result.
fail_check:
    ld a, (call_count)
    ld hl, fail1_at
    cp (hl)
    jr z, fail_hit
    ld hl, fail2_at
    cp (hl)
    jr z, fail_hit
    xor a
    ret
fail_hit:
    inc hl
    ld b, (hl)
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    or a
    ret

; A callee may change AF, BC, DE and HL: every stub returns them changed.
scramble:
    ld a, 0x5a
ret_l:
    ld l, a
    ld h, 0xc3
    ld bc, 0x9e37
    ld de, 0x79b9
    ld a, 0x96
    scf
    ret

; A = 1 cache path, 2 notes path, 3 the workspace path, else 0xff; HL kept.
path_code:
    push hl
    push de
    ld c, 1
    ld de, _review_io_cache_path
    or a
    sbc hl, de
    jr z, path_done
    add hl, de
    inc c
    ld de, _review_io_notes_path
    or a
    sbc hl, de
    jr z, path_done
    add hl, de
    inc c
    ld de, WS + PATH
    or a
    sbc hl, de
    jr z, path_done
    ld c, 0xff
path_done:
    ld a, c
    pop de
    pop hl
    ret

; A = id, HL = path: log the call, its path code and its text.
stub_path:
    call stub_enter
    push hl
    call path_code
    call set_arg
    pop hl
    push hl
    call hash_str
    pop hl
    ret

; A = 1 when esx_buf is io, 2 when input, else 0xff.
buf_code:
    ld hl, (_esx_buf)
    ld de, WS + IO
    or a
    sbc hl, de
    ld a, 1
    ret z
    ld hl, (_esx_buf)
    ld de, WS + INPUT
    or a
    sbc hl, de
    ld a, 2
    ret z
    ld a, 0xff
    ret

; HL = buffer, A = count: the seeded pattern, then g_b1 at HL + 1.
pattern:
    push hl
    ld b, a
    ld a, (call_count)
    ld c, a
    ld a, (g_seed)
    add a, c
    inc b
    jr pattern_next
pattern_loop:
    add a, 0x3b
    ld (hl), a
    inc hl
pattern_next:
    djnz pattern_loop
    pop hl
    inc hl
    ld a, (g_b1)
    ld (hl), a
    ret

_esx_fopen:
    ld a, 0x4f
    jr stub_open
_esx_fcreate:
    ld a, 0x46
    jr stub_open
_study_open_update:
    ld a, 0x55
stub_open:
    call stub_path
    call fail_check
    ld a, (g_handle)
    jr z, open_set
    ld a, b
open_set:
    ld (_esx_handle), a
    jp scramble

_esx_funlink:
    ld a, 0x44
    call stub_path
    call fail_check
    ld hl, (g_unlink)
    jr z, unlink_set
    ex de, hl
unlink_set:
    ld (_esx_result), hl
    jp scramble

_study_seek32:
    ld a, 0x53
    call stub_enter
    push hl
    ld de, WS + IO_OFFSET
    or a
    sbc hl, de
    ld a, 1
    jr z, seek_ptr
    ld a, 0xff
seek_ptr:
    call set_arg
    pop hl
    ld de, last_seek
    ld b, 4
seek_copy:
    ld a, (hl)
    ld (de), a
    call hash_a
    inc hl
    inc de
    djnz seek_copy
    call fail_check
    ld a, (g_seek)
    jp z, ret_l
    ld a, b
    jp ret_l

_study_read:
    ld a, 0x52
    call stub_enter
    call buf_code
    call set_arg
    call fold_io
    ld hl, (_esx_buf)
    ld a, (_esx_count)
    call pattern
    call fail_check
    jr nz, read_fail
    ld hl, (g_read_res)
    ld (_esx_result), hl
    ld a, (g_read_l)
    jp ret_l
read_fail:
    ld (_esx_result), de
    ld a, b
    jp ret_l

_esx_fwrite:
    ld a, 0x57
    call stub_enter
    call buf_code
    call set_arg
    call fold_io
    ld hl, (_esx_buf)
    ld a, (_esx_count)
    ld b, a
    inc b
    jr write_next
write_fold:
    ld a, (hl)
    call hash_a
    inc hl
write_next:
    djnz write_fold
    call fail_check
    ld hl, (g_write_res)
    jr z, write_set
    ex de, hl
write_set:
    ld (_esx_result), hl
    jp scramble

_esx_fclose:
    ld a, 0x43
    call stub_enter
    ld a, (_esx_handle)
    call set_arg
    call fail_check
    ld a, 0
    jp z, ret_l
    ld a, b
    jp ret_l

; Fastcall L = count. A hit reads count bytes into io, as the real one.
_ram_read:
    ld a, 0x72
    call stub_enter
    ld a, l
    call set_arg
    push hl
    call fail_check
    pop hl
    ld a, (g_ram_l)
    jr z, ram_l_set
    ld a, b
ram_l_set:
    or a
    jp z, ret_l
    push af
    ld h, 0
    ld (_esx_count), hl
    ld (_esx_result), hl
    ld a, l
    ld hl, WS + IO
    ld (_esx_buf), hl
    call pattern
    pop af
    jp ret_l

_ram_store:
    ld a, 0x73
    call stub_enter
    xor a
    call set_arg
    jp scramble

_study_ram_capacity:
    ld a, 0x6b
    call stub_enter
    xor a
    call set_arg
    call fail_check
    ld hl, (g_cap)
    jr z, cap_set
    ex de, hl
cap_set:
    ld bc, 0x9e37
    ld de, 0x79b9
    ld a, 0x96
    scf
    ret

_panel_paint:
    ld a, 0x50
    ld de, g_paint
    jr stub_l
_note_find:
    ld a, 0x4e
    ld de, g_find
    jr stub_l
_note_write:
    ld a, 0x77
    ld de, g_nwrite
stub_l:
    push de
    call stub_path
    call fail_check
    pop hl
    ld a, (hl)
    jp z, ret_l
    ld a, b
    jp ret_l

; Stack arguments q, r and the byte san: the code is san when q is move and
; r is io, else 0xee. Then "mv" and the call count are written at q.
_panel_move:
    ld a, 0x4d
    call stub_enter
    ld hl, 2
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    ld a, (hl)
    ld (pm_san), a
    ld (pm_q), de
    ld h, b
    ld l, c
    call hash_hl
    ex de, hl
    call hash_hl
    ld a, (pm_san)
    call hash_a
    ld de, WS + IO
    ld h, b
    ld l, c
    or a
    sbc hl, de
    jr nz, pm_bad
    ld hl, (pm_q)
    ld de, WS + MOVE
    or a
    sbc hl, de
    jr nz, pm_bad
    ld a, (pm_san)
    jr pm_arg
pm_bad:
    ld a, 0xee
pm_arg:
    call set_arg
    ld hl, (pm_q)
    ld (hl), 0x6d
    inc hl
    ld (hl), 0x76
    inc hl
    ld a, (call_count)
    ld (hl), a
    jp scramble

_esx_handle: DEFB 0
_esx_buf: DEFW 0
_esx_count: DEFW 0
_esx_result: DEFW 0
call_hash: DEFW 0
call_count: DEFB 0
deepest: DEFB 0
touched: DEFB 0
step_l: DEFB 0
pm_san: DEFB 0
pm_q: DEFW 0
ids: DEFS IDS * 2
last_seek: DEFS 4
"""


def harness() -> str:
    equates = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nWS EQU 0x{WS:04x}\nWS_SIZE EQU {WS_SIZE}\n"
        f"COVER EQU 0x{COVER:04x}\nCOVER_SIZE EQU {COVER_SIZE}\nJUNK EQU 0x{JUNK:04x}\n"
        f"IDS EQU {IDS}\nIO_OFFSET EQU {IO_OFFSET}\nPATH EQU {PATH}\nIO EQU {IO}\n"
        f"INPUT EQU {INPUT}\nMOVE EQU {MOVE}\n"
        f"GLOBALS_SIZE EQU {GLOBALS_SIZE}\nENTRY EQU {ENTRY}\n"
    )
    globals_text = "globals:\n" + "".join(
        f"{name}: {'DEFB' if size == 1 else 'DEFW'} 0\n" for name, size in GLOBALS
    )
    return equates + INTERPRETER + HARNESS + globals_text


# --- Cases and the model -----------------------------------------------------


def defaults(rng: random.Random) -> dict:
    return {
        "seed": rng.randrange(1, 256),
        "io_op": 0,
        "io_len": rng.choice((15, 30, 64)),
        "io_offset": rng.randrange(1 << 32),
        "cache_owned": rng.choice((0, 1, 2, 3, 0x80, 0xFF)),
        "chat": rng.choice((0, 2, 0xFD, 0xFF)),
        "note_off": rng.randrange(1 << 24),
        "ram_bytes": rng.randrange(0x10000),
        "handle": rng.choice((1, 0x80, 0xFF)),
        "seek": rng.choice((1, 2, 0xFF)),
        "read_l": rng.choice((1, 2, 0x80)),
        "read_res": None,  # io_len
        "write_res": None,  # io_len
        "unlink": rng.choice((1, 0x100, 0xFFFF)),
        "ram_l": rng.choice((0, 1, 0x80)),
        "cap": rng.choice((0x3800, 1, 0x100)),
        "paint": rng.choice((0, 1, 2, 0x80)),
        "find": rng.choice((0, 1, 2)),
        "nwrite": rng.choice((0, 1, 0xFF)),
        "b1": rng.randrange(256),
        "read_seed": rng.randrange(256),
        "fails": [],
    }


def resolved(p: dict) -> dict:
    p = dict(p)
    for key in ("read_res", "write_res"):
        if p[key] is None:
            p[key] = p["io_len"]
    return p


class Case:
    def __init__(self, p: dict, ram: bool):
        self.p = p = resolved(p)
        pokes = [
            (IO_OP, p["io_op"], 1),
            (IO_LEN, p["io_len"], 1),
            (IO_OFFSET, p["io_offset"], 4),
            (CACHE_OWNED, p["cache_owned"], 1),
            (CHAT, p["chat"], 1),
            (IO + 4, p["note_off"], 3),
        ]
        if ram:
            pokes.append((RAM_BYTES, p["ram_bytes"], 2))
        self.pokes = pokes
        out = bytearray((OP_CASE, p["seed"]))
        for offset, value, size in pokes:
            data = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
            out += (offset | len(data) << 10).to_bytes(2, "little") + data
        out += b"\0\0"
        values = {
            "g_handle": p["handle"],
            "g_seek": p["seek"],
            "g_read_l": p["read_l"],
            "g_read_res": p["read_res"],
            "g_write_res": p["write_res"],
            "g_unlink": p["unlink"],
            "g_ram_l": p["ram_l"],
            "g_cap": p["cap"],
            "g_paint": p["paint"],
            "g_find": p["find"],
            "g_nwrite": p["nwrite"],
            "g_b1": p["b1"],
            "g_seed": p["read_seed"],
        }
        fails = list(p["fails"]) + [(0, 0, 0)] * (2 - len(p["fails"]))
        for n, (at, l_value, res) in enumerate(fails, 1):
            values[f"fail{n}_at"] = at
            values[f"fail{n}_l"] = l_value
            values[f"fail{n}_res"] = res
        for name, size in GLOBALS:
            out += (values[name] & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
        self.script = bytes(out)


def initial_ws(p: dict, pokes) -> bytearray:
    ws = bytearray(WS_SIZE)
    e = p["seed"]
    for i in range(WS_SIZE):
        ws[i] = e
        e = (e * 5 + 0x35) & 0xFF
    for offset, value, size in pokes:
        ws[offset : offset + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(
            size, "little"
        )
    return ws


def model(case: Case, ram: bool) -> dict:
    """The C's calls (id, argument code), named branches, the final workspace
    and esx globals."""
    p = case.p
    ws = initial_ws(p, case.pokes)
    esx = {"buf": JUNK, "count": 0xA5C3, "result": 0xA5C3, "handle": 0x3C}
    calls: list[tuple[int, int]] = []
    br: set[str] = set()
    fails = {at: (l_value, res) for at, l_value, res in p["fails"]}
    st = {"seek": bytes((0xC3, 0xA5, 0xC3, 0xA5))}

    def call(kind: str, arg: int):
        calls.append((ord(kind), arg))
        return fails.get(len(calls))

    def get(offset: int, size: int = 1) -> int:
        return int.from_bytes(ws[offset : offset + size], "little")

    def put(offset: int, value: int, size: int = 1) -> None:
        ws[offset : offset + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(
            size, "little"
        )

    def fill(offset: int, count: int) -> None:
        a = (p["read_seed"] + len(calls)) & 0xFF
        for i in range(count):
            a = (a + 0x3B) & 0xFF
            ws[offset + i] = a
        ws[offset + 1] = p["b1"]

    def finish(name: str) -> dict:
        br.add(name)
        return {"calls": calls, "br": br, "ws": ws, "esx": esx, "seek": st["seek"]}

    io_op = get(IO_OP)
    put(RESULT, 0)
    if io_op > 8:
        br.add("io_op beyond the enum")
    if ram and io_op in (3, 4):
        put(RAM_BYTES, 0xFFFF, 2)
    path = WS_PATH if io_op in (0, 5) else CACHE_PATH
    if io_op == 6:
        fail = call("P", CACHE_PATH)
        put(RESULT, fail[0] if fail else p["paint"])
        return finish("paint")
    if io_op == 7:
        put(OWNER, 12)
        put(PGN_OP, 4)
        put(IO_LEN, 0)
        put(RESULT, 1)
        if not get(CHAT) & 2:
            return finish("chat off")
        fail = call("N", NOTES_PATH)
        found = fail[0] if fail else p["find"]
        put(RESULT, found)
        if found != 2:
            return finish(f"chat find {found if found < 2 else 'other'}")
        br.add("chat note")
        put(RESULT, 0)
        ws[IO_OFFSET : IO_OFFSET + 3] = ws[IO + 4 : IO + 7]
        put(IO_OP, 0)
        put(IO_LEN, 64)
        io_op, path = 0, WS_PATH
    if io_op == 8:
        fail = call("w", NOTES_PATH)
        put(RESULT, fail[0] if fail else p["nwrite"])
        return finish("note write")
    if io_op == 4:
        fail = call("D", CACHE_PATH)
        esx["result"] = fail[1] if fail else p["unlink"]
        br.add(
            "unlink zero"
            if not esx["result"]
            else "unlink high byte"
            if not esx["result"] & 0xFF
            else "unlink nonzero"
        )
        put(RESULT, int(esx["result"] != 0))
        if get(CACHE_OWNED) & 2:
            fail = call("D", NOTES_PATH)
            esx["result"] = fail[1] if fail else p["unlink"]
            br.add("delete notes")
        else:
            br.add("delete keeps notes")
        return finish("delete")
    if io_op in (1, 2):
        put(IO_OFFSET, get(IO_OFFSET, 2) * 15, 4)
        br.add("index")
    transferred = ok = 0
    hit = False
    if ram and io_op == 2:
        count = get(IO_LEN)
        fail = call("r", count)
        l_value = fail[0] if fail else p["ram_l"]
        if l_value:
            esx.update(buf=WS + IO, count=count, result=count)
            fill(IO, count)
            transferred, ok, hit = get(IO_LEN), 1, True
            br.add("ram hit")
        else:
            br.add("ram miss")
    if not hit:
        kind = "F" if io_op == 3 else "U" if io_op == 1 else "O"
        if kind == "O":
            br.add("fopen path" if path == WS_PATH else "fopen cache")
        fail = call(kind, path)
        esx["handle"] = fail[0] if fail else p["handle"]
        if not esx["handle"]:
            return finish(f"open fail {kind}")
        if io_op == 3:
            if get(CACHE_OWNED) != 1:
                br.add("create resets owned")
            put(CACHE_OWNED, 1)
            ok = 1
        else:
            fail = call("S", 1)
            st["seek"] = bytes(ws[IO_OFFSET : IO_OFFSET + 4])
            if fail[0] if fail else p["seek"]:
                buf = INPUT if io_op == 0 else IO
                esx.update(buf=WS + buf, count=get(IO_LEN))
                code = 2 if buf == INPUT else 1
                if io_op == 1:
                    fail = call("W", code)
                    esx["result"] = fail[1] if fail else p["write_res"]
                    transferred = esx["result"]
                    ok = int(transferred == get(IO_LEN))
                    br.add(
                        "write full"
                        if ok
                        else "write high byte"
                        if transferred & 0xFF == get(IO_LEN)
                        else "write short"
                    )
                else:
                    fail = call("R", code)
                    fill(buf, esx["count"])
                    esx["result"] = fail[1] if fail else p["read_res"]
                    ok = fail[0] if fail else p["read_l"]
                    transferred = esx["result"]
                    br.add("read input" if code == 2 else "read io")
                    if not ok:
                        br.add("read fail L")
            else:
                br.add("seek fail")
        fail = call("C", esx["handle"])
        if fail and fail[0]:
            ok = 0
            br.add("close fail")
        if ram:
            if io_op == 3 and ok:
                fail = call("k", 0)
                cap = fail[1] if fail else p["cap"]
                put(RAM_BYTES, 0 if cap else 0xFFFF, 2)
                br.add(
                    "no capacity"
                    if not cap
                    else "capacity low byte 0"
                    if not cap & 0xFF
                    else "capacity"
                )
            elif io_op == 1:
                if ok:
                    call("s", 0)
                    br.add("ram store")
                else:
                    put(RAM_BYTES, 0xFFFF, 2)
                    br.add("ram write disable")
    put(IO_LEN, transferred & 0xFF)
    put(RESULT, ok)
    if io_op == 2:
        if transferred != 15:
            br.add(
                "record skip high byte" if transferred & 0xFF == 15 else "record skip"
            )
        else:
            ws[RECORD_AT : RECORD_AT + 15] = ws[IO : IO + 15]
            ws[MOVE : MOVE + 6] = bytes(6)
            b1 = ws[IO + 1]
            if not ok:
                br.add("record after failure")
            if b1 & 0x80:
                br.add("record bit 7")
            elif (b1 >> 4) & 7 > 4:
                br.add("record piece > 4")
            else:
                call("M", 0)
                ws[MOVE : MOVE + 3] = bytes((0x6D, 0x76, len(calls)))
                br.add("record move")
    return finish("transfer")


FAIL_MODES = {
    "O": [(0, 0)],
    "F": [(0, 0)],
    "U": [(0, 0)],
    "S": [(0, 0)],
    "R": [(0, 15), (0, 0), (1, 14), (0x80, 0x010F)],
    "W": [(0, 0), (0, 14), (0, 0x010F)],
    "C": [(1, 0), (0x80, 0), (0xFF, 0)],
    "D": [(0, 0)],
    "r": [(0, 0)],
    "k": [(0, 0)],
    "P": [(0, 0), (2, 0)],
    "N": [(0, 0), (2, 0)],
    "w": [(0, 0), (2, 0)],
    "s": [],
    "M": [],
}


def cases(rng: random.Random, ram: bool) -> list[Case]:
    out: list[Case] = []

    def add(**kw) -> None:
        p = defaults(rng)
        p.update(kw)
        out.append(Case(p, ram))

    # Every io_op, the enum and beyond it.
    for op in (*range(10), 0x80, 0xFF):
        for _ in range(4):
            add(io_op=op)
    # PAINT_WINDOW and WRITE_NOTE return the callee's raw L.
    for value in (0, 1, 2, 0x80, 0xFF):
        add(io_op=6, paint=value)
        add(io_op=8, nwrite=value)
    # PAINT_CHAT: the NOTES bit, and note_find's three answers and others.
    for chat in (0, 1, 2, 3, 0xFD, 0xFF):
        for find in (0, 1, 2, 3, 0x82):
            add(io_op=7, chat=chat, find=find)
    for note_off in (0, 0xFFFFFF, 0x123456, 0x00FF00):
        for offset in (0, 0xFFFFFFFF, 0xA5000000):
            add(io_op=7, chat=2, find=2, note_off=note_off, io_offset=offset)
    # DELETE_CACHE: NOTES_OWNED and the 16-bit unlink result.
    for owned in (0, 1, 2, 3, 0xFD, 0xFF):
        for unlink in (0, 1, 0x100, 0xFFFF, 0x00FF):
            add(io_op=4, cache_owned=owned, unlink=unlink)
    # The record index of WRITE_CACHE and READ_CACHE; others keep io_offset.
    for offset in (0, 1, 0x1111, 0x7FFF, 0x8000, 0xFFFF, 0x1234FFFF, 0xFFFF0001):
        for op in (1, 2, 0, 5, 9):
            add(io_op=op, io_offset=offset, ram_l=0)
    # Writes: full, short, long and a high byte.
    for io_len in (0, 1, 15, 64, 255):
        for res in (io_len, io_len - 1, io_len + 1, 0x100 | io_len, 0):
            add(io_op=1, io_len=io_len, write_res=res & 0xFFFF)
    # Reads: full, short and high-byte transfers, and read L values.
    for op in (0, 2, 5, 9):
        for io_len in (0, 1, 15, 64, 255):
            for res in (io_len, io_len - 1, 0x100 | io_len):
                add(io_op=op, io_len=io_len, read_res=res & 0xFFFF, ram_l=0)
        for read_l in (0, 1, 2, 0x80):
            add(io_op=op, io_len=15, read_l=read_l, ram_l=0)
    # READ_CACHE of one record: both malformed conditions and well formed.
    for b1 in (0x00, 0x0F, 0x40, 0x4F, 0x50, 0x5F, 0x70, 0x7F, 0x80, 0xC0, 0xCF, 0xFF):
        add(io_op=2, io_len=15, b1=b1, ram_l=0, read_res=15)
        add(io_op=2, io_len=15, b1=b1, ram_l=1)
    for io_len, res in ((15, 15), (15, 0x010F), (16, 15), (14, 15), (15, 14), (0, 15)):
        for ram_l in (0, 1):
            add(io_op=2, io_len=io_len, read_res=res, ram_l=ram_l, b1=0x10)
    # RAM cache hit and miss on every READ_CACHE length class.
    for io_len in (0, 1, 15, 30, 80, 255):
        for ram_l in (0, 1, 2, 0x80):
            add(io_op=2, io_len=io_len, ram_l=ram_l)
    # CREATE_CACHE: owned bits and the 16-bit capacity.
    for cap in (0, 1, 0x100, 0xFF00, 0x3800):
        for owned in (0, 1, 2, 0xFF):
            add(io_op=3, cap=cap, cache_owned=owned)
    # Random mixes.
    for _ in range(80):
        add(
            io_op=rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, rng.randrange(256))),
            io_len=rng.choice((0, 15, 64, rng.randrange(256))),
            chat=rng.randrange(256),
            find=rng.choice((0, 1, 2, rng.randrange(256))),
            b1=rng.choice((0x10, 0x50, 0x80, rng.randrange(256))),
            read_res=rng.choice((None, 15, rng.randrange(0x10000))),
            write_res=rng.choice((None, 0, rng.randrange(0x10000))),
            cap=rng.choice((0, rng.randrange(0x10000))),
        )
    # Failure injection: every call of every success sequence, every mode.
    bases = [
        dict(io_op=0, io_len=64),  # O S R C
        dict(io_op=5, io_len=255),  # O S R C
        dict(io_op=9, io_len=15),  # O S R C
        dict(io_op=0xFF, io_len=15),  # O S R C
        dict(io_op=2, io_len=15, ram_l=0, b1=0x10),  # [r] O S R C M
        dict(io_op=2, io_len=15, ram_l=1, b1=0x10),  # Classic: r M
        dict(io_op=2, io_len=30, ram_l=1),  # Classic: r
        dict(io_op=1, io_len=15),  # U S W C [s]
        dict(io_op=3, cap=0x3800),  # F C [k]
        dict(io_op=4, cache_owned=2, unlink=1),  # D D
        dict(io_op=7, chat=2, find=2),  # N O S R C
        dict(io_op=6, paint=1),  # P
        dict(io_op=8, nwrite=1),  # w
    ]
    for base in bases:
        base = {
            "handle": 1,
            "seek": 1,
            "read_l": 1,
            "read_res": None,
            "write_res": None,
            **base,
        }
        probe = Case({**defaults(rng), **base}, ram)
        sequence = [chr(c) for c, _ in model(probe, ram)["calls"]]
        for k, kind in enumerate(sequence, 1):
            for l_value, res in FAIL_MODES[kind]:
                add(**base, fails=[(k, l_value, res)])
                if kind in "SR":
                    add(**base, fails=[(k, l_value, res), (k + 1, 0xFF, 0)])
    return out


REQUIRED = {
    "io_op beyond the enum",
    "paint",
    "note write",
    "chat off",
    "chat find 0",
    "chat find 1",
    "chat find other",
    "chat note",
    "delete",
    "delete notes",
    "delete keeps notes",
    "unlink zero",
    "unlink nonzero",
    "unlink high byte",
    "index",
    "fopen path",
    "fopen cache",
    "open fail O",
    "open fail F",
    "open fail U",
    "create resets owned",
    "seek fail",
    "read io",
    "read input",
    "read fail L",
    "write full",
    "write short",
    "write high byte",
    "close fail",
    "transfer",
    "record skip",
    "record skip high byte",
    "record after failure",
    "record bit 7",
    "record piece > 4",
    "record move",
}
REQUIRED_RAM = {
    "ram hit",
    "ram miss",
    "capacity",
    "no capacity",
    "capacity low byte 0",
    "ram store",
    "ram write disable",
}


def batches(items: list[Case]) -> list[list[Case]]:
    return [items[i : i + BATCH_MAX] for i in range(0, len(items), BATCH_MAX)]


def script_text(data: bytes) -> str:
    lines = ["script:"]
    for at in range(0, len(data), 32):
        lines.append("    DEFB " + ", ".join(str(b) for b in data[at : at + 32]))
    return "\n".join(lines) + "\n    DEFB 0\n"


# --- Runs --------------------------------------------------------------------


def stubbed(
    module: str,
    callees: tuple[str, ...] = STATIC_CALLEES,
    export: str | None = None,
) -> str:
    """Rename the module's own callees away; the harness stubs replace them."""
    for name in callees:
        module, hits = re.subn(rf"^{name}:$", f"{name}_real:", module, flags=re.M)
        assert hits == 1, name
    extra = f"\n\tPUBLIC\t{export}" if export else ""
    return module + extra + "".join(f"\n\tEXTERN\t{name}" for name in callees) + "\n"


def check_note_write(
    tmp: Path, label: str, defines: tuple[str, ...], asm_raw: str
) -> None:
    """Verify ASM vs C _note_write, including BC clobbering across esx_fwrite."""
    notes_match = re.search(r"defc _note_count\t=\t0x([0-9a-f]+)", asm_raw)
    assert notes_match, f"{label}: _note_count not found"
    notes_off = int(notes_match.group(1), 16) - WS
    assert 0 <= notes_off + 2 <= WS_SIZE, (label, notes_off)
    c_raw = compile_module(
        SOURCE, tmp / "note_c.asm", defines + ("-DSTUDY_ASM_KERNELS=0", "-DREVIEW_IO_ASM=0")
    )
    callees = ("_panel_paint", "_note_find", "_panel_move")
    asm_mod = stubbed(asm_raw, callees, "_note_write")
    c_mod = stubbed(c_raw, callees, "_note_write")
    nw_text = (
        harness()
        .replace("ENTRY EQU _review_io_ovl", "ENTRY EQU _note_write")
        .replace("_note_write:", "_note_write_stub:")
        .replace(
            "    ld hl, WS\n    ld bc, 0x1111",
            "    ld hl, _review_io_notes_path\n    ld bc, 0x1111",
            1,
        )
    )
    cases_nw = [
        (0, 0x10, 1, 1, 15, [], 1),
        (5, 0x10, 1, 1, 15, [], 1),
        (0, 0x00, 0, 1, 15, [], 0),
        (5, 0x00, 0, 1, 15, [], 0),
        (5, 0x00, 1, 0, 15, [], 0),
        (5, 0x00, 1, 1, 14, [], 0),
        (5, 0x00, 1, 1, 0, [], 0),
        (5, 0x00, 1, 1, 0x010F, [], 0),
        (5, 0x00, 1, 1, 15, [(4, 1, 0)], 0),
        (5, 0x00, 1, 1, 14, [(4, 1, 0)], 0),
    ]
    script = bytearray()
    for idx, (notes, owned, handle, seek, write_res, fails, _) in enumerate(cases_nw):
        p = defaults(random.Random(f"note-write-{label}-{idx}"))
        p["handle"], p["seek"], p["write_res"], p["fails"] = handle, seek, write_res, fails
        script.extend((OP_CASE, p["seed"]))
        for off, val, sz in ((notes_off, notes, 2), (CACHE_OWNED, owned, 1)):
            script.extend((off | (sz << 10)).to_bytes(2, "little"))
            script.extend(val.to_bytes(sz, "little"))
        script.extend(b"\0\0")
        fail_list = list(fails) + [(0, 0, 0)] * (2 - len(fails))
        vals = {
            "g_handle": handle,
            "g_seek": seek,
            "g_read_l": p["read_l"],
            "g_read_res": 15,
            "g_write_res": write_res,
            "g_unlink": p["unlink"],
            "g_ram_l": p["ram_l"],
            "g_cap": p["cap"],
            "g_paint": p["paint"],
            "g_find": p["find"],
            "g_nwrite": p["nwrite"],
            "g_b1": p["b1"],
            "g_seed": p["read_seed"],
            "fail1_at": fail_list[0][0],
            "fail1_l": fail_list[0][1],
            "fail1_res": fail_list[0][2],
            "fail2_at": fail_list[1][0],
            "fail2_l": fail_list[1][1],
            "fail2_res": fail_list[1][2],
        }
        for name, size in GLOBALS:
            script.extend((vals[name] & ((1 << (8 * size)) - 1)).to_bytes(size, "little"))
    logs = {}
    for kind, mod in (("asm", asm_mod), ("c", c_mod)):
        own = tmp / f"nw_{kind}"
        own.mkdir()
        log = link_and_run(
            own,
            f"nw_{kind}",
            mod,
            nw_text + script_text(bytes(script)),
            ("_review_io_cache_path", "_review_io_notes_path"),
            ("_note_write",),
            (helpers(),),
        )
        assert len(log) == RECORD * len(cases_nw), (label, kind, len(log))
        logs[kind] = [log[i * RECORD : (i + 1) * RECORD] for i in range(len(cases_nw))]
    for idx, ((_, _, _, _, write_res, fails, want), a, c) in enumerate(
        zip(cases_nw, logs["asm"], logs["c"])
    ):
        assert a[:R_DEEP] == c[:R_DEEP], (
            f"{label}: _note_write ASM/C differ case {idx} (write_res={write_res}, fails={fails}): "
            f"L asm={a[R_L]} c={c[R_L]}"
        )
        assert a[R_L] == want, (label, idx, a[R_L], want)
        assert a[R_DEEP] <= c[R_DEEP] and a[R_DEEP + 1] <= c[R_DEEP + 1], (
            label,
            idx,
            a[R_DEEP:],
            c[R_DEEP:],
        )


def run_group(
    tmp: Path, tag: str, module: str, text: str, batch: list[Case], dump: bool
) -> bytes:
    own = tmp / tag
    own.mkdir()
    data = b"".join(case.script for case in batch) + (
        bytes((OP_DUMP,)) if dump else b""
    )
    log = link_and_run(
        own,
        tag,
        module,
        text + script_text(data),
        ("_review_io_cache_path", "_review_io_notes_path"),
        (ENTRY,),
        (helpers(),),
    )
    assert LOG_ADDR + len(log) <= COVER, "log reaches the cover table"
    assert len(log) == RECORD * len(batch) + (COVER_SIZE if dump else 0), (
        tag,
        len(log),
    )
    return log


def run_all(tmp: Path, tag: str, module: str, text: str, groups, dump=False):
    def one(index: int) -> bytes:
        return run_group(tmp, f"{tag}{index}", module, text, groups[index], dump)

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        logs = list(pool.map(one, range(len(groups))))
    records, hit = [], bytearray(COVER_SIZE)
    for group, log in zip(groups, logs):
        body = log[: RECORD * len(group)]
        records += [body[i : i + RECORD] for i in range(0, len(body), RECORD)]
        for i, value in enumerate(log[len(body) :]):
            hit[i] |= value
    return records, hit


def word(record: bytes, at: int, size: int = 2) -> int:
    return int.from_bytes(record[at : at + size], "little")


def check_model(where: str, case: Case, ram: bool, record: bytes) -> set[str]:
    want = model(case, ram)
    calls = want["calls"]
    got_ids = [tuple(record[R_IDS + 2 * i : R_IDS + 2 * i + 2]) for i in range(IDS)]
    expect_ids = (calls + [(0, 0)] * IDS)[:IDS]
    assert record[R_L] == 1, (where, case.p, record[R_L])
    assert got_ids == expect_ids and record[R_COUNT] == len(calls), (
        where,
        case.p,
        got_ids,
        calls,
    )
    ws = record[R_WS : R_WS + WS_SIZE]
    diff = [hex(i) for i in range(WS_SIZE) if ws[i] != want["ws"][i]]
    assert not diff, (where, case.p, "workspace", diff[:16])
    assert record[R_SEEK : R_SEEK + 4] == want["seek"], (where, case.p, "seek")
    esx = want["esx"]
    got = (
        word(record, R_BUF),
        word(record, R_CNT),
        word(record, R_RES),
        record[R_HANDLE],
    )
    assert got == (esx["buf"], esx["count"], esx["result"], esx["handle"]), (
        where,
        case.p,
        got,
        esx,
    )
    return want["br"]


def assemble_alone(tmp: Path, name: str, module: str) -> None:
    source = tmp / f"{name}.asm"
    source.write_text(module, encoding="ascii")
    run = subprocess.run(
        [required_tool("z80asm"), f"-o={tmp / (name + '.o')}", str(source)],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, (name, run.stdout + run.stderr)


# (name, compiled-ASM text, replacement, RAM cache only): each must change
# some record.
MUTANTS: tuple[tuple[str, str, str, bool], ...] = (
    # Entry and the RAM cache disable of CREATE and DELETE.
    (
        "result clear",
        "\txor\ta\n\tld\t(_rio_result),a\n\tld\ta,(_rio_io_op)",
        "\tld\ta,(_rio_io_op)",
        False,
    ),
    ("ram disable range", "\tsub\t3\n\tcp\t2\n", "\tsub\t3\n\tcp\t1\n", True),
    ("ram disable base", "\tsub\t3\n\tcp\t2\n", "\tsub\t2\n\tcp\t2\n", True),
    ("ram disable branch", "\tjr\tnc,rio_ram_kept", "\tjr\tc,rio_ram_kept", True),
    (
        "ram disable value",
        "\tld\thl,0xffff\n\tld\t(_study_ram_bytes),hl\nrio_ram_kept:",
        "\tld\thl,0xfffe\n\tld\t(_study_ram_bytes),hl\nrio_ram_kept:",
        True,
    ),
    # Dispatch.
    (
        "DELETE_CACHE",
        "\tcp\t4\n\tjr\tz,rio_delete",
        "\tcp\t3\n\tjr\tz,rio_delete",
        False,
    ),
    ("delete branch", "\tjr\tz,rio_delete", "\tjr\tnz,rio_delete", False),
    ("PAINT_WINDOW", "\tcp\t6\n\tjr\tz,rio_paint", "\tcp\t5\n\tjr\tz,rio_paint", False),
    ("paint branch", "\tjr\tz,rio_paint", "\tjr\tnz,rio_paint", False),
    (
        "cache path",
        "\tld\thl,_review_io_cache_path\n\tcp\t4",
        "\tld\thl,_review_io_notes_path\n\tcp\t4",
        False,
    ),
    (
        "notes path",
        "\tld\thl,_review_io_notes_path\n\tcp\t7",
        "\tld\thl,_review_io_cache_path\n\tcp\t7",
        False,
    ),
    ("PAINT_CHAT", "\tcp\t7\n\tjr\tz,rio_chat", "\tcp\t9\n\tjr\tz,rio_chat", False),
    ("chat branch", "\tjr\tz,rio_chat", "\tjr\tnz,rio_chat", False),
    (
        "WRITE_NOTE",
        "\tcp\t8\n\tjr\tnz,rio_generic",
        "\tcp\t9\n\tjr\tnz,rio_generic",
        False,
    ),
    ("note write branch", "\tjr\tnz,rio_generic", "\tjr\tz,rio_generic", False),
    (
        "note write callee",
        "\tcall\t_note_write\n\tjr\trio_result_l",
        "\tcall\t_panel_paint\n\tjr\trio_result_l",
        False,
    ),
    (
        "paint callee",
        "rio_paint:\n\tcall\t_panel_paint",
        "rio_paint:\n\tcall\t_note_write",
        False,
    ),
    ("result from L", "rio_result_l:\n\tld\ta,l", "rio_result_l:\n\tld\ta,h", False),
    ("returns 1", "rio_ret1:\n\tld\tl,1", "rio_ret1:\n\tld\tl,0", False),
    # DELETE_CACHE.
    (
        "first unlink dropped",
        "rio_delete:\n\tcall\t_esx_funlink",
        "rio_delete:\n\tnop",
        False,
    ),
    (
        "unlink result 16 bits",
        "\tld\ta,h\n\tor\tl\n\tjr\tz,rio_unlinked",
        "\tld\ta,l\n\tor\tl\n\tjr\tz,rio_unlinked",
        False,
    ),
    ("unlink result test", "\tjr\tz,rio_unlinked", "\tjr\tnz,rio_unlinked", False),
    (
        "unlink result value",
        "\tld\ta,1\nrio_unlinked:",
        "\tld\ta,2\nrio_unlinked:",
        False,
    ),
    (
        "result after unlink",
        "rio_unlinked:\n\tld\t(_rio_result),a",
        "rio_unlinked:\n\tnop",
        False,
    ),
    (
        "NOTES_OWNED",
        "\tand\t2\n\tjr\tz,rio_ret1\n\tld\thl,_review_io_notes_path",
        "\tand\t1\n\tjr\tz,rio_ret1\n\tld\thl,_review_io_notes_path",
        False,
    ),
    (
        "notes owned branch",
        "\tjr\tz,rio_ret1\n\tld\thl,_review_io_notes_path",
        "\tjr\tnz,rio_ret1\n\tld\thl,_review_io_notes_path",
        False,
    ),
    (
        "notes unlink always",
        "\tand\t2\n\tjr\tz,rio_ret1\n\tld\thl,_review_io_notes_path",
        "\tand\t2\n\tld\thl,_review_io_notes_path",
        False,
    ),
    (
        "notes unlink path",
        "\tld\thl,_review_io_notes_path\n\tcall\t_esx_funlink",
        "\tld\thl,_review_io_cache_path\n\tcall\t_esx_funlink",
        False,
    ),
    (
        "notes unlink dropped",
        "\tld\thl,_review_io_notes_path\n\tcall\t_esx_funlink\n",
        "\tld\thl,_review_io_notes_path\n",
        False,
    ),
    # PAINT_CHAT.
    ("STUDY_PGN", "\tld\ta,12\n", "\tld\ta,13\n", False),
    (
        "PARSE_SAN",
        "\tld\ta,4\n\tld\t(_rio_pgn_op),a",
        "\tld\ta,5\n\tld\t(_rio_pgn_op),a",
        False,
    ),
    (
        "chat io_len",
        "\txor\ta\n\tld\t(_rio_io_len),a\n\tinc\ta",
        "\txor\ta\n\tinc\ta",
        False,
    ),
    (
        "chat result 1",
        "\tinc\ta\n\tld\t(_rio_result),a\n\tld\ta,(_rio_chat)",
        "\tinc\ta\n\tinc\ta\n\tld\t(_rio_result),a\n\tld\ta,(_rio_chat)",
        False,
    ),
    (
        "chat stores after find",
        "\tld\ta,(_rio_chat)\n\tand\t2\n\tjr\tz,rio_ret1\n\tcall\t_note_find\n",
        "\tld\ta,(_rio_chat)\n\tand\t2\n\tjr\tz,rio_ret1\n\tpush\thl\n"
        "\tld\ta,0x55\n\tld\t(_rio_owner),a\n\tpop\thl\n\tcall\t_note_find\n"
        "\tld\ta,12\n\tld\t(_rio_owner),a\n",
        False,
    ),
    (
        "CHAT_NOTES",
        "\tld\ta,(_rio_chat)\n\tand\t2",
        "\tld\ta,(_rio_chat)\n\tand\t1",
        False,
    ),
    (
        "chat notes branch",
        "\tand\t2\n\tjr\tz,rio_ret1\n\tcall\t_note_find",
        "\tand\t2\n\tjr\tnz,rio_ret1\n\tcall\t_note_find",
        False,
    ),
    (
        "find path",
        "\tjr\tz,rio_ret1\n\tcall\t_note_find",
        "\tjr\tz,rio_ret1\n\tld\thl,_review_io_cache_path\n\tcall\t_note_find",
        False,
    ),
    (
        "find result",
        "\tcall\t_note_find\n\tld\ta,l\n\tld\t(_rio_result),a",
        "\tcall\t_note_find\n\tld\ta,l\n\tnop\n\tnop\n\tnop",
        False,
    ),
    ("found 2", "\tsub\t2\n\tjr\tnz,rio_ret1", "\tsub\t1\n\tjr\tnz,rio_ret1", False),
    (
        "found branch",
        "\tsub\t2\n\tjr\tnz,rio_ret1",
        "\tsub\t2\n\tjr\tz,rio_ret1",
        False,
    ),
    (
        "found result clear",
        "\tjr\tnz,rio_ret1\n\tld\t(_rio_result),a\n\tld\thl,_note_entry + 4",
        "\tjr\tnz,rio_ret1\n\tld\thl,_note_entry + 4",
        False,
    ),
    ("NOTE_OFFSET", "\tld\thl,_note_entry + 4", "\tld\thl,_note_entry + 3", False),
    ("offset 3 bytes, top kept", "\tld\tbc,3\n\tldir", "\tld\tbc,4\n\tldir", False),
    ("offset 3 bytes", "\tld\tbc,3\n\tldir", "\tld\tbc,2\n\tldir", False),
    ("offset copied", "\tld\tbc,3\n\tldir", "\tld\tbc,3\n\tnop\n\tnop", False),
    ("READ_SOURCE length", "\tld\thl,0x4000", "\tld\thl,0x3f00", False),
    ("READ_SOURCE op", "\tld\thl,0x4000", "\tld\thl,0x4005", False),
    # The record index.
    (
        "index range",
        "\tdec\ta\n\tcp\t2\n\tjr\tnc,rio_offset_set",
        "\tdec\ta\n\tcp\t3\n\tjr\tnc,rio_offset_set",
        False,
    ),
    ("index base", "rio_generic:\n\tdec\ta", "rio_generic:\n\tnop", False),
    ("index branch", "\tjr\tnc,rio_offset_set", "\tjr\tc,rio_offset_set", False),
    (
        "index argument",
        "\tld\thl,(_note_offset)\n\tcall\t_study_record_bytes",
        "\tld\thl,(_note_offset + 1)\n\tcall\t_study_record_bytes",
        False,
    ),
    (
        "index low word",
        "\tld\thl,(_note_offset)\n\tcall\t_study_record_bytes\n\tld\t(_note_offset),hl",
        "\tld\thl,(_note_offset)\n\tcall\t_study_record_bytes\n\tnop\n\tnop\n\tnop",
        False,
    ),
    (
        "index high word",
        "\tld\t(_note_offset + 2),de\nrio_offset_set:",
        "\tnop\n\tnop\n\tnop\n\tnop\nrio_offset_set:",
        False,
    ),
    # RAM cache read.
    (
        "ram READ_CACHE",
        "\tcp\t2\n\tjr\tnz,rio_open",
        "\tcp\t1\n\tjr\tnz,rio_open",
        True,
    ),
    (
        "ram read branch",
        "\tjr\tnz,rio_open\n\tld\thl,(_rio_io_len)",
        "\tjr\tz,rio_open\n\tld\thl,(_rio_io_len)",
        True,
    ),
    (
        "ram read count",
        "\tld\thl,(_rio_io_len)\n\tcall\t_ram_read",
        "\tld\thl,(_rio_io_op)\n\tcall\t_ram_read",
        True,
    ),
    (
        "ram hit test",
        "\tor\ta\n\tjr\tz,rio_open",
        "\tor\ta\n\tjr\tnz,rio_open",
        True,
    ),
    (
        "ram hit length",
        "\tld\ta,(_rio_io_len)\n\tld\te,a\n\tld\td,0",
        "\tld\ta,(_rio_io_len)\n\tld\te,0\n\tld\td,0",
        True,
    ),
    (
        "ram hit high byte",
        "\tld\te,a\n\tld\td,0\n\tld\tb,1",
        "\tld\te,a\n\tld\td,1\n\tld\tb,1",
        True,
    ),
    ("ram hit ok", "\tld\td,0\n\tld\tb,1\n", "\tld\td,0\n\tld\tb,2\n", True),
    # Opening.
    (
        "open cache path",
        "rio_open:\n\tld\thl,_review_io_cache_path",
        "rio_open:\n\tld\thl,_review_io_notes_path",
        False,
    ),
    (
        "CREATE_CACHE",
        "\tcp\t3\n\tjr\tnz,rio_not_create",
        "\tcp\t2\n\tjr\tnz,rio_not_create",
        False,
    ),
    ("create branch", "\tjr\tnz,rio_not_create", "\tjr\tz,rio_not_create", False),
    (
        "create callee",
        "\tcall\t_esx_fcreate\n\tld\ta,(_esx_handle)",
        "\tcall\t_esx_fopen\n\tld\ta,(_esx_handle)",
        False,
    ),
    (
        "create open failure ignored",
        "\tld\tl,1\n\tret\tz\n\tld\ta,1\n",
        "\tld\tl,1\n\tnop\n\tld\ta,1\n",
        False,
    ),
    (
        "create open failure closes",
        "\tld\tl,1\n\tret\tz\n\tld\ta,1\n",
        "\tld\tl,1\n\tjr\tz,rio_close_0\n\tld\ta,1\n",
        False,
    ),
    (
        "create open failure return",
        "\tld\tl,1\n\tret\tz\n\tld\ta,1\n",
        "\tld\tl,0\n\tret\tz\n\tld\ta,1\n",
        False,
    ),
    (
        "create owned assigned",
        "\tld\ta,1\n\tld\t(_note_cache_owned),a\n\tld\tb,a",
        "\tld\thl,_note_cache_owned\n\tset\t0,(hl)\n\tld\tb,1",
        False,
    ),
    (
        "create ok",
        "\tld\t(_note_cache_owned),a\n\tld\tb,a",
        "\tld\t(_note_cache_owned),a\n\tld\tb,2",
        False,
    ),
    (
        "WRITE_CACHE open",
        "rio_not_create:\n\tdec\ta",
        "rio_not_create:\n\tsub\t2",
        False,
    ),
    ("update branch", "\tjr\tnz,rio_read_open", "\tjr\tz,rio_read_open", False),
    (
        "update callee",
        "\tcall\t_study_open_update\n\tjr\trio_opened",
        "\tcall\t_esx_fopen\n\tjr\trio_opened",
        False,
    ),
    (
        "READ_SOURCE path",
        "rio_read_open:\n\tinc\ta\n\tjr\tz,rio_own_path",
        "rio_read_open:\n\tinc\ta\n\tjr\tnz,rio_own_path",
        False,
    ),
    ("READ_HEADER", "\tcp\t5\n", "\tcp\t6\n", False),
    ("header branch", "\tjr\tnz,rio_path_set", "\tjr\tz,rio_path_set", False),
    ("own path", "\tld\thl,_rio_path\n", "\tld\thl,_rio_path + 1\n", False),
    (
        "fopen callee",
        "rio_path_set:\n\tcall\t_esx_fopen",
        "rio_path_set:\n\tcall\t_study_open_update",
        False,
    ),
    (
        "open failure ignored",
        "\tor\ta\n\tld\tl,1\n\tret\tz\n\tld\thl,_note_offset",
        "\tor\ta\n\tld\tl,1\n\tnop\n\tld\thl,_note_offset",
        False,
    ),
    (
        "open failure closes",
        "\tor\ta\n\tld\tl,1\n\tret\tz\n\tld\thl,_note_offset",
        "\tor\ta\n\tld\tl,1\n\tld\tb,0\n\tjr\tz,rio_close_0\n\tld\thl,_note_offset",
        False,
    ),
    (
        "open failure return",
        "\tor\ta\n\tld\tl,1\n\tret\tz\n\tld\thl,_note_offset",
        "\tor\ta\n\tld\tl,0\n\tret\tz\n\tld\thl,_note_offset",
        False,
    ),
    # Seek and transfer.
    (
        "seek pointer",
        "\tld\thl,_note_offset\n\tcall\t_study_seek32",
        "\tld\thl,_note_offset + 1\n\tcall\t_study_seek32",
        False,
    ),
    (
        "seek before open",
        "rio_path_set:\n\tcall\t_esx_fopen",
        "rio_path_set:\n\tpush\thl\n\tld\thl,_note_offset\n\tcall\t_study_seek32\n"
        "\tpop\thl\n\tcall\t_esx_fopen",
        False,
    ),
    (
        "seek test",
        "\tld\tb,a\n\tjr\tz,rio_close_0",
        "\tld\tb,a\n\tjr\tnz,rio_close_0",
        False,
    ),
    (
        "seek failure no close",
        "\tld\tb,a\n\tjr\tz,rio_close_0",
        "\tld\tb,a\n\tret\tz",
        False,
    ),
    (
        "seek failure ignored",
        "\tld\tb,a\n\tjr\tz,rio_close_0",
        "\tld\tb,a\n\tnop\n\tnop",
        False,
    ),
    (
        "seek failure ok",
        "\tor\ta\n\tld\tb,a\n\tjr\tz,rio_close_0",
        "\tor\ta\n\tld\tb,1\n\tjr\tz,rio_close_0",
        False,
    ),
    (
        "count high byte",
        "\tld\thl,(_rio_io_len)\n\tld\th,0\n",
        "\tld\thl,(_rio_io_len)\n\tld\th,1\n",
        False,
    ),
    (
        "count source",
        "\tld\thl,(_rio_io_len)\n\tld\th,0\n",
        "\tld\thl,(_rio_io_op)\n\tld\th,0\n",
        False,
    ),
    (
        "buffer io",
        "\tld\thl,_note_entry\n\tld\ta,(_rio_io_op)",
        "\tld\thl,_note_entry + 1\n\tld\ta,(_rio_io_op)",
        False,
    ),
    ("buffer test", "\tjr\tnz,rio_buffer", "\tjr\tz,rio_buffer", False),
    ("buffer input", "\tld\thl,_rio_input\n", "\tld\thl,_rio_input + 1\n", False),
    (
        "buffer after count",
        "\tld\thl,_rio_input\nrio_buffer:\n\tld\t(_esx_buf),hl\n",
        "\tld\thl,_rio_input\nrio_buffer:\n\tnop\n\tnop\n\tnop\n",
        False,
    ),
    ("write test", "\tjr\tz,rio_write", "\tjr\tnz,rio_write", False),
    (
        "WRITE_CACHE transfer",
        "rio_buffer:\n\tld\t(_esx_buf),hl\n\tdec\ta",
        "rio_buffer:\n\tld\t(_esx_buf),hl\n\tsub\t2",
        False,
    ),
    (
        "read callee",
        "\tcall\t_study_read\n\tld\tb,l",
        "\tcall\t_esx_fwrite\n\tld\tb,l",
        False,
    ),
    (
        "read ok raw L",
        "\tcall\t_study_read\n\tld\tb,l",
        "\tcall\t_study_read\n\tld\tb,1",
        False,
    ),
    (
        "read failure no close",
        "\tcall\t_study_read\n\tld\tb,l\n",
        "\tcall\t_study_read\n\tld\tb,l\n\tld\ta,l\n\tor\ta\n\tld\tl,1\n\tret\tz\n",
        False,
    ),
    (
        "write callee",
        "rio_write:\n\tcall\t_esx_fwrite",
        "rio_write:\n\tcall\t_study_read",
        False,
    ),
    (
        "write length",
        "\tld\ta,(_rio_io_len)\n\txor\tl",
        "\tld\ta,(_rio_io_op)\n\txor\tl",
        False,
    ),
    ("write high byte", "\txor\tl\n\tor\th\n", "\txor\tl\n\tnop\n", False),
    (
        "write ok branch",
        "\tjr\tnz,rio_transferred\n\tinc\tb",
        "\tjr\tz,rio_transferred\n\tinc\tb",
        False,
    ),
    (
        "write failure no close",
        "\tjr\tnz,rio_transferred\n\tinc\tb",
        "\tld\tl,1\n\tret\tnz\n\tinc\tb",
        False,
    ),
    (
        "write ok value",
        "\tinc\tb\nrio_transferred:",
        "\tinc\tb\n\tinc\tb\nrio_transferred:",
        False,
    ),
    (
        "transferred",
        "rio_transferred:\n\tld\tde,(_esx_result)",
        "rio_transferred:\n\tld\tde,(_esx_count)",
        False,
    ),
    (
        "nothing transferred",
        "rio_close_0:\n\tld\tde,0",
        "rio_close_0:\n\tld\tde,15",
        False,
    ),
    (
        "unlink on close",
        "rio_close_0:\n\tld\tde,0",
        "rio_close_0:\n\tpush\tbc\n\tld\thl,_review_io_cache_path\n"
        "\tcall\t_esx_funlink\n\tpop\tbc\n\tld\tde,0",
        False,
    ),
    # Close.
    (
        "close before read",
        "\tcall\t_study_read\n\tld\tb,l",
        "\tcall\t_esx_fclose\n\tcall\t_study_read\n\tld\tb,l",
        False,
    ),
    (
        "close before write",
        "rio_write:\n\tcall\t_esx_fwrite",
        "rio_write:\n\tcall\t_esx_fclose\n\tcall\t_esx_fwrite",
        False,
    ),
    (
        "close dropped",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_esx_fclose\n",
        "\tpush\tbc\n\tpush\tde\n",
        False,
    ),
    (
        "close twice",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_esx_fclose\n",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_esx_fclose\n\tcall\t_esx_fclose\n",
        False,
    ),
    (
        "close registers",
        "\tcall\t_esx_fclose\n\tpop\tde\n\tpop\tbc",
        "\tcall\t_esx_fclose\n\tpop\tbc\n\tpop\tde",
        False,
    ),
    (
        "close L ignored",
        "\tld\ta,l\n\tor\ta\n\tjr\tz,rio_closed",
        "\txor\ta\n\tor\ta\n\tjr\tz,rio_closed",
        False,
    ),
    (
        "close test",
        "\tor\ta\n\tjr\tz,rio_closed",
        "\tor\ta\n\tjr\tnz,rio_closed",
        False,
    ),
    (
        "close failure ok",
        "\tjr\tz,rio_closed\n\tld\tb,0",
        "\tjr\tz,rio_closed\n\tld\tb,1",
        False,
    ),
    # RAM cache after the close.
    (
        "ram WRITE_CACHE",
        "\tdec\ta\n\tjr\tz,rio_ram_write",
        "\tsub\t2\n\tjr\tz,rio_ram_write",
        True,
    ),
    ("ram write branch", "\tjr\tz,rio_ram_write", "\tjr\tnz,rio_ram_write", True),
    (
        "ram CREATE_CACHE",
        "\tsub\t2\n\tjr\tnz,rio_done",
        "\tsub\t1\n\tjr\tnz,rio_done",
        True,
    ),
    (
        "ram create branch",
        "\tsub\t2\n\tjr\tnz,rio_done",
        "\tsub\t2\n\tjr\tz,rio_done",
        True,
    ),
    ("ram create ok", "\tor\tb\n\tjr\tz,rio_done", "\tor\tb\n\tjr\tnz,rio_done", True),
    (
        "capacity dropped",
        "\tcall\t_study_ram_capacity\n",
        "\tld\thl,1\n",
        True,
    ),
    (
        "capacity before close",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_esx_fclose\n",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_study_ram_capacity\n\tcall\t_esx_fclose\n",
        True,
    ),
    (
        "capacity high byte",
        "\tld\ta,h\n\tor\tl\n\tsub\t1",
        "\tld\ta,l\n\tor\tl\n\tsub\t1",
        True,
    ),
    (
        "capacity low byte",
        "\tld\ta,h\n\tor\tl\n\tsub\t1",
        "\tld\ta,h\n\tor\th\n\tsub\t1",
        True,
    ),
    ("capacity test", "\tsub\t1\n\tsbc\ta,a", "\tsub\t1\n\tccf\n\tsbc\ta,a", True),
    (
        "capacity value",
        "\tsbc\ta,a\n\tld\tl,a\n\tld\th,a",
        "\tsbc\ta,a\n\tld\tl,a\n\tld\th,0",
        True,
    ),
    (
        "ram store ok test",
        "\tor\tb\n\tld\thl,0xffff\n\tjr\tz,rio_ram_off",
        "\tor\tb\n\tld\thl,0xffff\n\tjr\tnz,rio_ram_off",
        True,
    ),
    ("ram store dropped", "\tcall\t_ram_store\n", "\tnop\n", True),
    (
        "ram store before close",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_esx_fclose\n",
        "\tpush\tbc\n\tpush\tde\n\tcall\t_ram_store\n\tcall\t_esx_fclose\n",
        True,
    ),
    (
        "ram write disable value",
        "\tld\thl,0xffff\n\tjr\tz,rio_ram_off",
        "\tld\thl,0xfffe\n\tjr\tz,rio_ram_off",
        True,
    ),
    (
        "ram write disable dropped",
        "rio_ram_off:\n\tld\t(_study_ram_bytes),hl",
        "rio_ram_off:\n\tnop\n\tnop\n\tnop",
        True,
    ),
    (
        "ram restore",
        "rio_restore:\n\tpop\tde\n\tpop\tbc",
        "rio_restore:\n\tpop\tbc\n\tpop\tde",
        True,
    ),
    # Results and the record.
    ("io_len transferred", "rio_done:\n\tld\ta,e", "rio_done:\n\tld\ta,d", False),
    (
        "result ok",
        "\tld\ta,b\n\tld\t(_rio_result),a\n\tld\tl,1",
        "\tld\ta,c\n\tld\t(_rio_result),a\n\tld\tl,1",
        False,
    ),
    (
        "done returns 1",
        "\tld\t(_rio_result),a\n\tld\tl,1\n\tld\ta,(_rio_io_op)",
        "\tld\t(_rio_result),a\n\tld\tl,2\n\tld\ta,(_rio_io_op)",
        False,
    ),
    ("record READ_CACHE", "\tcp\t2\n\tret\tnz", "\tcp\t1\n\tret\tnz", False),
    ("record op branch", "\tcp\t2\n\tret\tnz", "\tcp\t2\n\tret\tz", False),
    ("RECORD_SIZE", "\txor\t15", "\txor\t14", False),
    ("record high byte", "\txor\t15\n\tor\td", "\txor\t15\n\tnop", False),
    ("record test", "\tor\td\n\tret\tnz", "\tor\td\n\tret\tz", False),
    (
        "record source",
        "\tld\thl,_note_entry\n\tld\tde,_note_record",
        "\tld\thl,_note_entry + 1\n\tld\tde,_note_record",
        False,
    ),
    ("record size", "\tld\tbc,15\n\tldir", "\tld\tbc,14\n\tldir", False),
    ("move size", "\tld\tb,6\n", "\tld\tb,5\n", False),
    ("move clear", "rio_clear:\n\tld\t(de),a", "rio_clear:\n\tld\t(de),b", False),
    ("malformed bound", "\tcp\t0x50", "\tcp\t0x40", False),
    ("malformed bound + 1", "\tcp\t0x50", "\tcp\t0x51", False),
    ("malformed branch", "\tjr\tnc,rio_moved", "\tjr\tc,rio_moved", False),
    ("malformed byte", "\tld\ta,(_note_entry + 1)", "\tld\ta,(_note_entry + 2)", False),
    (
        "panel_move san",
        "\tjr\tnc,rio_moved\n\tpush\tbc",
        "\tjr\tnc,rio_moved\n\tpush\taf",
        False,
    ),
    (
        "panel_move record",
        "\tld\thl,_note_entry\n\tpush\thl",
        "\tld\thl,_note_record\n\tpush\thl",
        False,
    ),
    ("panel_move text", "\tld\thl,_rio_move\n", "\tld\thl,_rio_move + 1\n", False),
    (
        "panel_move dropped",
        "\tld\thl,_rio_move\n\tpush\thl\n\tcall\t_panel_move\n",
        "\tld\thl,_rio_move\n\tpush\thl\n\tnop\n",
        False,
    ),
    (
        "panel_move before clear",
        "\tld\tb,6\nrio_clear:",
        "\tld\tb,6\n\tpush\tbc\n\tpush\tde\n\tld\tc,0\n\tpush\tbc\n"
        "\tld\thl,_note_entry\n\tpush\thl\n\tld\thl,_rio_move\n\tpush\thl\n"
        "\tcall\t_panel_move\n\tpop\taf\n\tpop\taf\n\tpop\taf\n\tpop\tde\n\tpop\tbc\n"
        "\txor\ta\nrio_clear:",
        False,
    ),
    (
        "panel_move cleanup",
        "\tpop\taf\n\tpop\taf\n\tpop\taf\nrio_moved:",
        "\tpop\taf\n\tpop\taf\nrio_moved:",
        False,
    ),
    ("moved returns 1", "rio_moved:\n\tld\tl,1", "rio_moved:\n\tld\tl,0", False),
)


def check_target(label: str, defines: tuple[str, ...]) -> str:
    ram = "-DNETCHESSZX_CLASSIC_BOOT" in defines
    items = cases(random.Random(f"review-io-{label}"), ram)
    text = harness()
    with tempfile.TemporaryDirectory(prefix="c2asm_review_io_") as name:
        tmp = Path(name)
        raw, modules = {}, {}
        for kind, flags in (("asm", ()), ("c", ("-DREVIEW_IO_ASM=0",))):
            raw[kind] = compile_module(SOURCE, tmp / f"{kind}.asm", defines + flags)
            assert f"defc _spectrum_study_ws\t=\t0x{WS:04x}" in raw[kind]
            assert ("rio_generic:" in raw[kind]) == (kind == "asm"), (label, kind)
            assert ("_study_ram_bytes" in raw[kind]) == ram, (label, kind)
            modules[kind] = stubbed(raw[kind])
        for field, offset in (
            ("rio_owner", OWNER),
            ("rio_result", RESULT),
            ("rio_io_op", IO_OP),
            ("rio_io_len", IO_LEN),
            ("rio_pgn_op", PGN_OP),
            ("rio_path", PATH),
            ("rio_input", INPUT),
            ("rio_move", MOVE),
            ("rio_chat", CHAT),
            ("note_offset", IO_OFFSET),
            ("note_entry", IO),
            ("note_record", RECORD_AT),
            ("note_cache_owned", CACHE_OWNED),
            *((("study_ram_bytes", RAM_BYTES),) if ram else ()),
        ):
            assert f"defc _{field}\t=\t0x{WS + offset:04x}" in raw["asm"], field
        asm_size, asm_total = module_sizes(raw["asm"], ENTRY, tmp)
        c_size, c_total = module_sizes(raw["c"], ENTRY, tmp)
        groups = batches(items)
        records = {}
        for kind in modules:
            records[kind], _ = run_all(tmp, kind, modules[kind], text, groups)
        branches: set[str] = set()
        deep = [0, 0, 0, 0]
        for index, (case, a, c) in enumerate(zip(items, records["asm"], records["c"])):
            assert a[:R_DEEP] == c[:R_DEEP], (
                f"{label}: ASM and C differ in case {index}: {case.p}\n"
                f" asm {a[:R_WS].hex()} {a[R_SEEK:].hex()}\n"
                f"   c {c[:R_WS].hex()} {c[R_SEEK:].hex()}\n"
                f" ws {[hex(i) for i in range(WS_SIZE) if a[R_WS + i] != c[R_WS + i]]}"
            )
            assert a[R_DEEP] <= c[R_DEEP] and a[R_DEEP + 1] <= c[R_DEEP + 1], (
                label,
                "ASM stack deeper",
                index,
                a[R_DEEP:],
                c[R_DEEP:],
            )
            deep = [
                max(deep[0], a[R_DEEP]),
                max(deep[1], a[R_DEEP + 1]),
                max(deep[2], c[R_DEEP]),
                max(deep[3], c[R_DEEP + 1]),
            ]
            branches |= check_model(f"{label} case {index}", case, ram, c)
        required = REQUIRED | (REQUIRED_RAM if ram else set())
        missing = required - branches
        assert not missing, (label, "named branches missed", sorted(missing))
        # Markers after every label and conditional branch of both bodies.
        asm_cover, asm_live, free = cover_module(modules["asm"], ENTRY, 0)
        c_cover, c_live, _ = cover_module(modules["c"], ENTRY, free)
        hit = bytearray(COVER_SIZE)
        for kind, cover in (("casm", asm_cover), ("cc", c_cover)):
            got, part = run_all(tmp, kind, cover, text, groups, True)
            assert [r[:R_DEEP] for r in got] == [r[:R_DEEP] for r in records["c"]], (
                label,
                kind,
            )
            for i, value in enumerate(part):
                hit[i] |= value
        for kind, live, cover in (("ASM", asm_live, asm_cover), ("C", c_live, c_cover)):
            missed = [i for i in live if not seen(hit, i)]
            assert not missed, (
                label,
                f"{kind} markers missed",
                missed_lines(cover, missed),
            )
        # Mutants: each must assemble (outside the try) and then fail.
        probe = sorted(range(len(groups)), key=lambda i: -len(groups[i]))
        mutants = [m for m in MUTANTS if ram or not m[3]]

        def kill(entry: tuple[int, tuple[str, str, str, bool]]) -> str:
            n, (mutant, pattern, replacement, _) = entry
            assert modules["asm"].count(pattern) == 1, (label, mutant, "pattern")
            broken = modules["asm"].replace(pattern, replacement, 1)
            assemble_alone(tmp, f"mutant{n}", broken)
            for index in probe:
                try:
                    log = run_group(
                        tmp, f"m{n}_{index}", broken, text, groups[index], False
                    )
                except AssertionError:
                    return mutant
                start = sum(len(groups[i]) for i in range(index))
                for at in range(len(groups[index])):
                    if (
                        log[at * RECORD : at * RECORD + R_DEEP]
                        != records["c"][start + at][:R_DEEP]
                    ):
                        return mutant
            raise AssertionError(f"{label}: mutant {mutant!r} survived")

        # The unchanged ASM must survive, or a broken harness would kill all.
        try:
            kill((len(MUTANTS), ("identity", "rio_generic:", "rio_generic:", False)))
        except AssertionError as error:
            assert "survived" in str(error), error
        else:
            raise AssertionError(f"{label}: the unchanged ASM was killed")
        with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
            killed = list(pool.map(kill, enumerate(mutants)))
        check_note_write(tmp, label, defines, raw["asm"])
    return (
        f"[OK] REVIEW_IO dispatcher ASM vector: {label} "
        f"({'RAM cache' if ram else 'no RAM cache'}; {len(items)} cases, "
        f"{len(groups)} batches, {len(branches)} named branches, {len(asm_live)} ASM "
        f"and {len(c_live)} C markers reached, stack ASM {deep[0]}/{deep[1]} <= "
        f"C {deep[2]}/{deep[3]} B, {len(killed)} mutants caught; ASM {asm_size} B, "
        f"C {c_size} B; module {asm_total} B vs {c_total} B)"
    )


def main() -> None:
    for label, defines in TARGETS:
        print(check_target(label, defines), flush=True)


if __name__ == "__main__":
    main()
