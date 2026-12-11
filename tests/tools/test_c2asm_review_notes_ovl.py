#!/usr/bin/env python3
"""Run review_notes_ovl (src/spectrum/overlay/review_notes_ovl.c, the BOARD
overlay's STJ note import and end-of-review step, with its note_file) on a
Z80, as the hand-written ASM of Classic and Next and as the C
(REVIEW_NOTES_ASM=0). Both builds keep the real ASM review_end_step.

Each case seeds the study workspace, the review flags and a script for the
file callees: the handle, seek, read and close results, the read data and
up to two failing calls. Every callee is a stub that logs its id, its
arguments (the path by label identity and text, the seek offset, esx_buf,
esx_count, esx_handle and the written record) and the workspace hash at the
call, and returns with AF, BC, DE and HL changed. The record of a case is
the return, the call ids, the call and workspace hashes, the touched fields
raw, the last seek offset and the esx globals; ASM and C must match, and an
independent model of the call sequence and outcome must match the C.

Every I/O call of every success sequence is made to fail in turn, in every
mode, and a failed seek or read is also followed by a failing close. A
sweep checks the 32-bit record offset of every index 0..0xFFFE against a
running sum, on both builds. The stack may not be deeper in ASM, every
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
from test_spectrum_asm_vectors import ROOT, required_tool

SOURCE = ROOT / "src/spectrum/overlay/review_notes_ovl.c"
ENTRY = "_review_notes_ovl"
TARGETS = tuple((t[0], t[1]) for t in UI_TARGETS if t[0] in ("Classic", "Next"))
WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR
WS_SIZE = 640  # the study context and input[255] + 1
JUNK = 0xF800  # esx_buf before the call: harmless if a stub writes there
IDS = 12
SCRIPT_BUDGET = 5000
BATCH_MAX = 110

# spectrum_study_t offsets (study.h); the ASM module's defc lines are checked
# against them.
SOURCE_OFFSET, IO_OFFSET, COUNT, SEEN, DEPTH, TOTAL, CURSOR = (
    176,
    180,
    184,
    186,
    192,
    194,
    196,
)
REQUEST, OWNER, PHASE, UI_PHASE, RESULT, IO_OP, IO_LEN = (
    198,
    199,
    200,
    201,
    202,
    204,
    205,
)
INPUT_POS, KIND, ERROR, CACHE_OWNED, CHECK = 206, 208, 211, 213, 214
IO, INPUT, CHAT, NOTES = 267, 347, 439, 440
PGN_RESULT = 153  # source.pgn.parser.result
STEP_AT, STEP_SIZE = 176, 48

# Record layout.
R_L, R_IDS = 0, 1
R_HASH = R_IDS + IDS
R_COUNT = R_HASH + 2
R_WS = R_COUNT + 1
R_STEP = R_WS + 2
R_IO = R_STEP + STEP_SIZE
R_CHAT = R_IO + 15
R_LOW = R_CHAT + 3
R_SEEK = R_LOW + 4
R_BUF = R_SEEK + 4
R_CNT = R_BUF + 2
R_RES = R_CNT + 2
R_HANDLE = R_RES + 2
R_DEEP = R_HANDLE + 1
RECORD = R_DEEP + 2

GLOBALS = """\
_netchesszx_review_flags: DEFB 0
ok_handle: DEFB 0
ok_seek: DEFB 0
ok_read: DEFB 0
read_seed: DEFB 0
read_ply: DEFW 0
fail1_at: DEFB 0
fail1_l: DEFB 0
fail1_res: DEFW 0
fail2_at: DEFB 0
fail2_l: DEFB 0
fail2_res: DEFW 0
"""
GLOBALS_SIZE = 15
OP_CASE, OP_DUMP, OP_SWEEP = 3, 4, 5

HARNESS = r"""
op_table:
    DEFW op_poke, op_fill, op_case, op_dump, op_sweep

; DEFB seed; pokes DEFW offset | len << 10 and len bytes; DEFW 0; GLOBALS.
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
    ld b, IDS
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
    ld b, IDS
    call log_block
    ld hl, (call_hash)
    call log_hl
    ld a, (call_count)
    call log_a
    call ws_hash
    call log_hl
    ld hl, WS + STEP_AT
    ld b, STEP_SIZE
    call log_block
    ld hl, WS + IO
    ld b, 15
    call log_block
    ld hl, WS + CHAT
    ld b, 3
    call log_block
    ld hl, WS + NOTE_LOW
    ld b, 4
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

; Every notes index through the read path: notes = 1..0xFFFF reads record
; notes - 1. The seek stub compares the offset with a running sum of 15 and
; fails, so each call closes and ends in an I/O error.
op_sweep:
    ld a, 1
    ld (sweep), a
    ld hl, 0
    ld (sweep_bad), hl
    ld (sweep_seeks), hl
    ld (sweep_expect), hl
    ld (sweep_expect + 2), hl
    inc hl
sweep_loop:
    ld (WS + NOTES), hl
    push hl
    ld hl, WS
    call ENTRY
    pop hl
    inc hl
    ld a, h
    or l
    jr nz, sweep_loop
    ld (sweep), a
    ld hl, (sweep_bad)
    call log_hl
    ld hl, (sweep_seeks)
    call log_hl
    ld hl, sweep_expect
    ld b, 4
    call log_block
    jp next_op

sweep_seek:
    ld de, sweep_expect
    ld bc, 0x0400
sweep_cmp:
    ld a, (de)
    xor (hl)
    or c
    ld c, a
    inc hl
    inc de
    djnz sweep_cmp
    or a
    jr z, sweep_add
    ld hl, (sweep_bad)
    inc hl
    ld (sweep_bad), hl
sweep_add:
    ld hl, (sweep_seeks)
    inc hl
    ld (sweep_seeks), hl
    ld hl, (sweep_expect)
    ld de, 15
    add hl, de
    ld (sweep_expect), hl
    jr nc, sweep_fail
    ld hl, (sweep_expect + 2)
    inc hl
    ld (sweep_expect + 2), hl
sweep_fail:
    ld l, 0
    ret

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
    ld e, a
    ld d, 0
    ld hl, ids - 1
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

; NZ when this call is scripted to fail: B = its L, DE = its esx_result.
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

_esx_fopen:
    ld a, (sweep)
    or a
    jr nz, sweep_open
    ld a, 0x4f
    jr stub_open
_esx_fcreate:
    ld a, 0x46
    jr stub_open
_study_open_update:
    ld a, 0x55
stub_open:
    call stub_enter
    push hl
    ld c, 1
    ld de, _review_notes_notes_path
    or a
    sbc hl, de
    jr z, open_id
    pop hl
    push hl
    inc c
    ld de, _review_notes_cache_path
    or a
    sbc hl, de
    jr z, open_id
    inc c
open_id:
    ld a, c
    call hash_a
    pop hl
    call hash_str
    call fail_check
    ld a, (ok_handle)
    jr z, open_set
    ld a, b
open_set:
    ld (_esx_handle), a
    jp scramble
sweep_open:
    ld a, 1
    ld (_esx_handle), a
    jp scramble

_study_seek32:
    ld a, (sweep)
    or a
    jp nz, sweep_seek
    ld a, 0x53
    call stub_enter
    call hash_hl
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
    ld a, (ok_seek)
    jp z, ret_l
    ld a, b
    jp ret_l

_study_read:
    ld a, 0x52
    call stub_enter
    call fold_io
    ld a, (call_count)
    ld c, a
    ld a, (read_seed)
    add a, c
    ld hl, (_esx_buf)
    ld b, 15
read_fill:
    add a, 0x3b
    ld (hl), a
    inc hl
    djnz read_fill
    ld hl, (_esx_buf)
    inc hl
    inc hl
    ld de, (read_ply)
    ld (hl), e
    inc hl
    ld (hl), d
    call fail_check
    jr nz, read_fail
    ld hl, 15
    ld (_esx_result), hl
    ld a, (ok_read)
    jp ret_l
read_fail:
    ld (_esx_result), de
    ld a, b
    jp ret_l

_esx_fwrite:
    ld a, 0x57
    call stub_enter
    call fold_io
    ld hl, (_esx_buf)
    ld b, 15
write_fold:
    ld a, (hl)
    call hash_a
    inc hl
    djnz write_fold
    call fail_check
    ld hl, 15
    jr z, write_set
    ex de, hl
write_set:
    ld (_esx_result), hl
    jp scramble

_esx_fclose:
    ld a, (sweep)
    or a
    jr nz, sweep_close
    ld a, 0x43
    call stub_enter
    ld a, (_esx_handle)
    call hash_a
    call fail_check
    ld a, 0
    jp z, ret_l
    ld a, b
    jp ret_l
sweep_close:
    xor a
    jp ret_l

_esx_handle: DEFB 0
_esx_buf: DEFW 0
_esx_count: DEFW 0
_esx_result: DEFW 0
call_hash: DEFW 0
call_count: DEFB 0
deepest: DEFB 0
touched: DEFB 0
step_l: DEFB 0
ids: DEFS IDS
last_seek: DEFS 4
sweep: DEFB 0
sweep_bad: DEFW 0
sweep_seeks: DEFW 0
sweep_expect: DEFS 4
"""


def harness(note_low: int) -> str:
    equates = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nWS EQU 0x{WS:04x}\nWS_SIZE EQU {WS_SIZE}\n"
        f"COVER EQU 0x{COVER:04x}\nCOVER_SIZE EQU {COVER_SIZE}\nJUNK EQU 0x{JUNK:04x}\n"
        f"IDS EQU {IDS}\nSTEP_AT EQU {STEP_AT}\nSTEP_SIZE EQU {STEP_SIZE}\n"
        f"IO EQU {IO}\nCHAT EQU {CHAT}\nNOTES EQU {NOTES}\nNOTE_LOW EQU {note_low}\n"
        f"GLOBALS_SIZE EQU {GLOBALS_SIZE}\nENTRY EQU {ENTRY}\n"
    )
    return equates + INTERPRETER + HARNESS + "globals:\n" + GLOBALS


def runtime() -> tuple[str, ...]:
    """The C reference's 16x16->32 multiply, as the BOARD overlay links it."""
    lib = Path(required_tool("zcc")).parent.parent / "libsrc"
    callee = (lib / "l/sdcc/___muluint2ulong_callee.asm").read_text(encoding="ascii")
    small = (lib / "math/integer/small/l_small_mul_32_16x16.asm").read_text(
        encoding="ascii"
    )
    small += "\nPUBLIC l_mulu_32_16x16\ndefc l_mulu_32_16x16 = l_small_mul_32_16x16\n"
    return callee, small


# --- Cases and the model -----------------------------------------------------

NOTES_PATH, CACHE_PATH = 1, 2


def defaults(rng: random.Random) -> dict:
    return {
        "seed": rng.randrange(1, 256),
        "phase": rng.choice((0, 3, 4, 9, 16)),
        "input_pos": rng.choice((2, 3, 10, 64, 66, 200, 255)),
        "rec": 0x8000,
        "error": rng.choice((0, 1, 3, 4, 6, 0xFF)),
        "so": rng.choice((0x6C, 0x0001006C, 0xFFFFFF6C, 0x00FFFF6C)),
        "depth": rng.choice((1, 2, 7, 0x1112, 0x8000, 0xFFFF)),
        "notes": 0,
        "seen": rng.randrange(0x10000),
        "count": rng.randrange(0x10000),
        "cache_owned": rng.choice((0, 1, 2, 3, 0x80)),
        "flags": rng.choice((0x10, 0x1F, 0xFF)),
        "read_ply": rng.randrange(0x10000),
        "ok_handle": rng.choice((1, 0x80, 0xFF)),
        "ok_seek": rng.choice((1, 2, 0xFF)),
        "ok_read": rng.choice((1, 2, 0x80)),
        "read_seed": rng.randrange(256),
        "fails": [],
        "end_step": None,
        "extra": [],
    }


class Case:
    def __init__(self, p: dict, end_fields: dict[str, int]):
        self.p = p
        pokes = [
            (PHASE, p["phase"], 1),
            (INPUT_POS, p["input_pos"], 1),
            (ERROR, p["error"], 1),
            (SOURCE_OFFSET, p["so"], 4),
            (COUNT, p["count"], 2),
            (SEEN, p["seen"], 2),
            (DEPTH, p["depth"], 2),
            (CACHE_OWNED, p["cache_owned"], 1),
            (NOTES, p["notes"], 2),
            (INPUT + ((p["input_pos"] - 2) & 0xFF), p["rec"], 2),
        ]
        for name, value in p["extra"]:
            pokes.append((end_fields[name][0], value, end_fields[name][1]))
        out = bytearray((OP_CASE, p["seed"]))
        for offset, value, size in pokes:
            data = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
            out += (offset | len(data) << 10).to_bytes(2, "little") + data
        out += b"\0\0"
        fails = list(p["fails"]) + [(0, 0, 0)] * (2 - len(p["fails"]))
        out += bytes(
            (p["flags"], p["ok_handle"], p["ok_seek"], p["ok_read"], p["read_seed"])
        )
        out += p["read_ply"].to_bytes(2, "little")
        for at, l_value, res in fails:
            out += bytes((at, l_value)) + res.to_bytes(2, "little")
        assert len(out) == 2 + sum(2 + s for _, _, s in pokes) + 2 + GLOBALS_SIZE
        self.script = bytes(out)


def model(p: dict) -> tuple[str, set[str], dict]:
    """The call ids, branch names and expected fields of one case."""
    ids: list[str] = []
    br: set[str] = set()
    fails = {at: (l_value, res) for at, l_value, res in p["fails"]}
    st = {"notes": p["notes"], "seen": p["seen"], "note_low": None, "seek": None}

    def call(kind: str):
        ids.append(kind)
        return fails.get(len(ids))

    def note_file(path: int, index: int, write: bool) -> bool:
        if write:
            kind = "U" if st["notes"] else "F"
            br.add("write update" if st["notes"] else "write create")
        else:
            kind = "O"
            br.add("read notes" if path == NOTES_PATH else "read cache")
        fail = call(kind)
        if not (fail[0] if fail else p["ok_handle"]):
            br.add(f"fail open {kind}")
            return False
        st["seek"] = index * 15
        fail = call("S")
        ok = False
        if fail:
            br.add("fail seek")
        else:
            if write:
                fail = call("W")
                ok = (fail[1] if fail else 15) == 15
                if fail:
                    br.add(f"fail write {fail[1]:#x}")
            else:
                fail = call("R")
                l_value, res = fail if fail else (p["ok_read"], 15)
                ok = l_value != 0 and res == 15
                if fail:
                    br.add(
                        "fail read L" if not l_value else f"fail read result {res:#x}"
                    )
        fail = call("C")
        if fail and fail[0]:
            br.add("fail close" if ok else "fail close after failure")
            return False
        return ok

    def finish(outcome: str, **fields) -> tuple[str, set[str], dict]:
        br.add(outcome)
        fields.setdefault("notes", st["notes"])
        if st["note_low"] is not None:
            fields.setdefault("note_low", st["note_low"])
        if st["seek"] is not None:
            fields["seek"] = st["seek"]
        return "".join(ids), br, fields

    def io_error():
        return finish("io error", error=1, ui_phase=8, request=1)

    def malformed(name: str):
        br.add(name)
        return finish("malformed", error=3, ui_phase=8, request=1)

    def next_word(name: str):
        br.add(name)
        return finish("next", seen=(st["seen"] + 1) & 0xFFFF, phase=4, request=2)

    if p["phase"] >= 17:
        step = p["end_step"]
        br.add(f"end step {step}")
        if step == 1:
            return finish("end io", request=3)
        if step == 2:
            return io_error()
        add = (p["count"] << 1) & 0xFFFF
        if p["count"] >= 0x8000:
            br.add("end count high bit")
        if (p["so"] & 0xFFFF) + add > 0xFFFF:
            br.add("end offset carry")
        owned = p["cache_owned"] != 0
        br.add("end notes" if p["notes"] else "end no notes")
        return finish(
            "end reset" if owned else "end ui",
            so=(p["so"] + add) & 0xFFFFFFFF,
            note_low=0,
            note_high=0,
            total=p["depth"],
            cursor=0,
            chat_notes=p["notes"] != 0,
            ui_phase=1 if owned else 2,
            owner=1,
            request=4 if owned else 1,
        )
    if p["input_pos"] < 2:
        br.add("input index wraps")
    rec, hi = p["rec"], p["rec"] >> 8
    length = 0
    if p["error"] == 5:
        if hi == 0x80 and rec != 0x8000:
            return malformed("error 5 reserved")
        return next_word("error 5 undo" if rec == 0x8000 else "error 5 next")
    if rec != 0x8000:
        if p["so"] & 0xFF != 108:
            if hi == 0x80:
                return malformed("header mismatch reserved")
            return next_word("header mismatch next")
        if hi != 0x81:
            return malformed("note start invalid")
        if rec & 0xFF > 32:
            return malformed("note too long")
        length = rec & 0xFF
        st["note_low"] = (length + 1) >> 1
        br.add("note start" if length else "note start empty")
    elif not p["depth"]:
        return malformed("undo depth 0")
    if st["notes"]:
        if not note_file(NOTES_PATH, st["notes"] - 1, False):
            return io_error()
        if p["read_ply"] == p["depth"]:
            st["notes"] -= 1
            br.add("ply match")
        else:
            br.add("ply mismatch")
    else:
        br.add("notes 0")
    if rec == 0x8000:
        return finish(
            "undo request",
            phase=9,
            request=3,
            io_op=2,
            io_len=15,
            io_offset=(p["depth"] - 1) & 0xFFFF,
        )
    if not length:
        return next_word("note empty next")
    if not p["flags"] & 0x10:
        return next_word("flag off")
    if p["depth"]:
        if not note_file(CACHE_PATH, p["depth"] - 1, False):
            return io_error()
    else:
        br.add("depth 0 blank")
    if p["seen"] >= 0x8000:
        br.add("seen high bit")
    if not note_file(NOTES_PATH, st["notes"], True):
        return io_error()
    st["notes"] = (st["notes"] + 1) & 0xFFFF
    return next_word("note written")


FAIL_MODES = {
    "O": [(0, 0)],
    "F": [(0, 0)],
    "U": [(0, 0)],
    "S": [(0, 0)],
    "R": [(0, 15), (1, 14), (0x80, 0x010F), (2, 0)],
    "W": [(0, 0), (0, 14), (0, 0x010F)],
    "C": [(1, 0), (0xFF, 0), (0x80, 0)],
}


def end_case(rng: random.Random, step: int, **kw) -> dict:
    p = defaults(rng)
    p.update(kw)
    p["end_step"] = step
    return p


def cases(rng: random.Random) -> list[dict]:
    out: list[dict] = []

    def add(**kw) -> dict:
        p = defaults(rng)
        p.update(kw)
        out.append(p)
        return p

    # Phases 17 and later: review_end_step's three answers.
    for count, so in (
        (0, 0x6C),
        (1, 0xFFFF),
        (0x8000, 0x1234FFFE),
        (0xFFFF, 0xFFFFFFFF),
        (0x7FFF, 0x0000FF00),
        (0x4000, 0x00018000),
    ):
        for notes in (0, 1, 0x8000):
            out.append(
                end_case(
                    rng, 0, phase=17, cache_owned=0, count=count, so=so, notes=notes
                )
            )
            out.append(
                end_case(
                    rng,
                    0,
                    phase=rng.choice((19, 20, 255)),
                    cache_owned=rng.choice((1, 2, 0x80)),
                    count=count,
                    so=so,
                    notes=notes,
                    extra=[("result", rng.choice((1, 0x80)))],
                )
            )
    for depth in (1, 5, 0xFFFF):
        out.append(
            end_case(
                rng,
                1,
                phase=17,
                cache_owned=1,
                depth=depth,
                extra=[("kind", 1), ("pgn_result", 3), ("check", 0)],
            )
        )
    out.append(end_case(rng, 2, phase=19, extra=[("result", 0)]))
    out.append(end_case(rng, 2, phase=255, extra=[("result", 0)]))
    out.append(end_case(rng, 2, phase=18, extra=[("result", 0)]))
    # Error 5: only reserved words other than UNDO_ONE are malformed.
    for rec in (0x8000, 0x8001, 0x80FF, 0x8100, 0x7FFF, 0x0080, 0x0000, 0xFFFF):
        add(error=5, rec=rec, notes=rng.choice((0, 3)))
    # The record word at every wrapped byte index.
    for pos in (0, 1, 2, 3, 255):
        add(input_pos=pos, rec=0x8000, notes=0)
        add(input_pos=pos, rec=0x8105, so=0x6C, notes=0, flags=0)
    # UNDO_ONE.
    add(rec=0x8000, depth=0, notes=3)
    for depth in (1, 2, 0x8000, 0xFFFF):
        add(rec=0x8000, depth=depth, notes=0)
    for depth, notes, ply in (
        (5, 3, 5),
        (5, 3, 6),
        (5, 1, 5),
        (0x105, 2, 0x8105),
        (0x105, 2, 0x0005),
        (0x105, 2, 0x0105),
    ):
        add(rec=0x8000, depth=depth, notes=notes, read_ply=ply)
    # Not at the header end: reserved words are malformed, others move on.
    for so in (0x6D, 0x0100006B, 0x6C00, 0xFFFFFF00):
        for rec in (0x8001, 0x8100, 0x8120, 0x1234, 0x0000):
            add(so=so, rec=rec)
    # At the header end: note starts only.
    for so in (0x6C, 0x0001006C, 0xFFFFFF6C):
        for rec in (0x8001, 0x80FF, 0x8200, 0x01FF, 0xC105, 0x0000, 0x8121, 0x81FF):
            add(so=so, rec=rec, notes=rng.choice((0, 2)))
    for rec in (0x8100, 0x8101, 0x811F, 0x8120):
        for flags in (0, 0xEF, 0x10):
            add(
                rec=rec, flags=flags, notes=rng.choice((0, 4)), depth=rng.choice((0, 9))
            )
    # Writes: create, update, the truncating create after a ply match, and
    # the record offsets 0, 1, 0x1111, 0x7FFF, 0x8000, 0xFFFE and 0xFFFF.
    for depth, notes, ply in (
        (0, 0, 0),
        (0, 5, 3),
        (0, 1, 0),
        (9, 0, 9),
        (9, 1, 9),
        (9, 2, 8),
        (0x1112, 0x1112, 1),
        (0x8000, 0x8000, 7),
        (0x8001, 0x8001, 0),
        (2, 2, 0),
        (0, 0xFFFF, 1),
        (0xFFFF, 0xFFFF, 0),
        (0, 0x1112, 0x1111),
    ):
        for seen, so in ((0, 0x6C), (0xFFFF, 0x00FFFF6C), (0x8000, 0xFFFFFF6C)):
            add(
                rec=0x8100 | rng.choice((1, 2, 31, 32)),
                so=so,
                depth=depth,
                notes=notes,
                read_ply=ply,
                flags=0x10,
                seen=seen,
            )
    # Random mixes.
    for _ in range(40):
        add(
            rec=rng.choice(
                (0x8000, 0x8100 | rng.randrange(40), 0x80FF, rng.randrange(0x10000))
            ),
            so=rng.choice((0x6C, 0x6D, rng.randrange(1 << 32))),
            notes=rng.choice((0, 1, 2, rng.randrange(0x10000))),
            depth=rng.choice((0, 1, rng.randrange(0x10000))),
            flags=rng.choice((0, 0x10, 0xFF)),
        )
    # Failure injection: every call of every success sequence, every mode.
    bases = [
        dict(rec=0x8000, depth=4, notes=2, read_ply=3),  # O S R C (UNDO)
        dict(rec=0x8105, depth=0, notes=3, read_ply=1),  # O S R C U S W C
        dict(rec=0x8105, depth=6, notes=3, read_ply=1),  # O S R C O S R C U S W C
        dict(rec=0x8105, depth=6, notes=0),  # O S R C F S W C
        dict(rec=0x8105, depth=0, notes=0),  # F S W C
        dict(rec=0x8105, depth=0, notes=1, read_ply=0),  # O S R C F S W C (match)
        dict(rec=0x8105, depth=6, notes=1, read_ply=6, flags=0),  # O S R C (flag off)
    ]
    for base in bases:
        base = {"so": 0x6C, "flags": 0x10, **base}
        probe = defaults(rng)
        probe.update(base)
        sequence, _, _ = model(probe)
        assert sequence and "C" in sequence, (base, sequence)
        for k, kind in enumerate(sequence, 1):
            for l_value, res in FAIL_MODES[kind]:
                add(**base, fails=[(k, l_value, res)])
                if kind in "SR":
                    add(**base, fails=[(k, l_value, res), (k + 1, 0xFF, 0)])
    return out


REQUIRED = {
    "end step 0",
    "end step 1",
    "end step 2",
    "end ui",
    "end reset",
    "end notes",
    "end no notes",
    "end offset carry",
    "end count high bit",
    "io error",
    "malformed",
    "next",
    "error 5 reserved",
    "error 5 undo",
    "error 5 next",
    "input index wraps",
    "undo depth 0",
    "undo request",
    "header mismatch reserved",
    "header mismatch next",
    "note start invalid",
    "note too long",
    "note start",
    "note start empty",
    "note empty next",
    "flag off",
    "notes 0",
    "read notes",
    "read cache",
    "ply match",
    "ply mismatch",
    "depth 0 blank",
    "seen high bit",
    "write create",
    "write update",
    "note written",
    "fail open O",
    "fail open F",
    "fail open U",
    "fail seek",
    "fail read L",
    "fail read result 0xe",
    "fail read result 0x10f",
    "fail read result 0x0",
    "fail write 0x0",
    "fail write 0xe",
    "fail write 0x10f",
    "fail close",
    "fail close after failure",
}


def batches(items: list[Case]) -> list[list[Case]]:
    out, current, size = [], [], 0
    for case in items:
        if current and (
            size + len(case.script) > SCRIPT_BUDGET or len(current) >= BATCH_MAX
        ):
            out.append(current)
            current, size = [], 0
        current.append(case)
        size += len(case.script)
    if current:
        out.append(current)
    return out


def script_text(data: bytes) -> str:
    lines = ["script:"]
    for at in range(0, len(data), 32):
        lines.append("    DEFB " + ", ".join(str(b) for b in data[at : at + 32]))
    return "\n".join(lines) + "\n    DEFB 0\n"


# --- Runs --------------------------------------------------------------------


def run_group(
    tmp: Path, tag: str, module: str, text: str, extra, batch: list[Case], dump: bool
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
        ("_review_notes_notes_path", "_review_notes_cache_path"),
        (ENTRY,),
        extra,
    )
    assert LOG_ADDR + len(log) <= COVER, "log reaches the cover table"
    assert len(log) == RECORD * len(batch) + (COVER_SIZE if dump else 0), (
        tag,
        len(log),
    )
    return log


def run_all(tmp: Path, tag: str, module: str, text: str, extra, groups, dump=False):
    def one(index: int) -> bytes:
        return run_group(tmp, f"{tag}{index}", module, text, extra, groups[index], dump)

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


def check_model(where: str, p: dict, record: bytes) -> set[str]:
    ids, br, want = model(p)
    got_ids = record[R_IDS : R_IDS + IDS].rstrip(b"\0").decode("ascii")
    assert record[R_L] == 1, (where, p, record.hex())
    assert got_ids == ids[:IDS] and record[R_COUNT] == len(ids), (
        where,
        p,
        got_ids,
        ids,
    )

    def field(offset: int, size: int = 1) -> int:
        return word(record, R_STEP + offset - STEP_AT, size)

    names = {
        "error": (ERROR, 1),
        "ui_phase": (UI_PHASE, 1),
        "request": (REQUEST, 1),
        "phase": (PHASE, 1),
        "seen": (SEEN, 2),
        "so": (SOURCE_OFFSET, 4),
        "total": (TOTAL, 2),
        "cursor": (CURSOR, 2),
        "owner": (OWNER, 1),
        "io_op": (IO_OP, 1),
        "io_len": (IO_LEN, 1),
        "io_offset": (IO_OFFSET, 4),
    }
    for key, value in want.items():
        if key in names:
            got = field(*names[key])
        elif key == "notes":
            got = word(record, R_CHAT + 1)
        elif key == "chat_notes":
            # Without notes the seeded chat byte stays as it was (ASM == C).
            got, value = record[R_CHAT] & 2, 2 if value else record[R_CHAT] & 2
        elif key == "note_low":
            got = word(record, R_LOW)
        elif key == "note_high":
            got = word(record, R_LOW + 2)
        elif key == "seek":
            got = word(record, R_SEEK, 4)
        else:
            raise AssertionError(key)
        assert got == value, (where, key, hex(got), hex(value), p)
    return br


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


def fn_size(module: str, name: str, tmp: Path) -> int:
    return module_sizes(module, name, tmp)[0]


# (name, compiled-ASM text, replacement): each must change some record.
MUTANTS = (
    ("phase 17", "\tcp\t17\n\tjp\tnc,rno_end", "\tcp\t18\n\tjp\tnc,rno_end"),
    (
        "STUDY_SOURCE",
        "\tld\ta,2\n\tld\t(_rn_request),a",
        "\tld\ta,3\n\tld\t(_rn_request),a",
    ),
    ("index - 2", "\tsub\t2\n", "\tsub\t1\n"),
    ("index wrap", "\tld\th,0\n\tld\tde,_rnv_input", "\tld\th,1\n\tld\tde,_rnv_input"),
    (
        "word order",
        "\tld\te,(hl)\n\tinc\thl\n\tld\td,(hl)",
        "\tld\td,(hl)\n\tinc\thl\n\tld\te,(hl)",
    ),
    ("error 5", "\tcp\t5\n", "\tcp\t4\n"),
    ("error 5 branch", "\tjr\tz,rno_reserved", "\tjr\tnz,rno_reserved"),
    ("undo word", "\txor\t0x80\n\tor\te\n", "\txor\t0x81\n\tor\te\n"),
    ("undo branch", "\tjr\tz,rno_undo", "\tjr\tnz,rno_undo"),
    ("header 108", "\tcp\t108", "\tcp\t109"),
    ("header branch", "\tjr\tnz,rno_reserved", "\tjr\tz,rno_reserved"),
    ("note start", "\tcp\t0x81", "\tcp\t0x82"),
    ("note max", "\tcp\t33", "\tcp\t32"),
    ("note words", "\tinc\ta\n\tsrl\ta", "\tsrl\ta\n\tnop"),
    ("note_low store", "\tld\t(_rnv_note_low),hl\nrno_undo:", "\tnop\nrno_undo:"),
    (
        "undo depth test",
        "rno_undo:\n\tbit\t0,d\n\tjr\tnz,",
        "rno_undo:\n\tbit\t0,d\n\tjr\tz,",
    ),
    (
        "undo depth 0",
        "\tjr\tz,rno_malformed\nrno_notes:",
        "\tjr\tnz,rno_malformed\nrno_notes:",
    ),
    (
        "notes 0",
        "\tjr\tz,rno_notes_done\n\tpush\tde",
        "\tjr\tnz,rno_notes_done\n\tpush\tde",
    ),
    (
        "notes - 1",
        "\tdec\thl\n\tex\tde,hl\n\tld\thl,_review_notes_notes_path",
        "\tnop\n\tex\tde,hl\n\tld\thl,_review_notes_notes_path",
    ),
    (
        "notes read path",
        "\tld\thl,_review_notes_notes_path\n\tcall\trno_file\n\tpop\tde",
        "\tld\thl,_review_notes_cache_path\n\tcall\trno_file\n\tpop\tde",
    ),
    (
        "notes read error",
        "\tpop\tde\n\tjr\tz,rno_io_error",
        "\tpop\tde\n\tjr\tnz,rno_io_error",
    ),
    ("ply offset", "\tld\thl,(_rnv_io + 2)\n", "\tld\thl,(_rnv_io + 3)\n"),
    ("ply match", "\tjr\tnz,rno_notes_done\n", "\tjr\tz,rno_notes_done\n"),
    (
        "notes decrement",
        "\tdec\thl\n\tld\t(_rnv_notes),hl",
        "\tinc\thl\n\tld\t(_rnv_notes),hl",
    ),
    ("undo tail", "\tjr\tnz,rno_note\n", "\tjr\tz,rno_note\n"),
    ("phase 9", "\tld\ta,9\n", "\tld\ta,8\n"),
    ("READ_CACHE", "\tld\tl,2\n\tjp\trn_io", "\tld\tl,1\n\tjp\trn_io"),
    (
        "reserved high",
        "\txor\t0x80\n\tjr\tnz,rno_next",
        "\txor\t0x81\n\tjr\tnz,rno_next",
    ),
    (
        "reserved undo",
        "\tor\te\n\tjr\tnz,rno_malformed",
        "\tor\te\n\tjr\tz,rno_malformed",
    ),
    (
        "seen increment",
        "rno_next:\n\tld\thl,(_rnv_seen)\n\tinc\thl",
        "rno_next:\n\tld\thl,(_rnv_seen)\n\tdec\thl",
    ),
    ("phase 4", "\tld\ta,4\n\tld\t(_rn_phase),a", "\tld\ta,5\n\tld\t(_rn_phase),a"),
    ("io error 1", "rno_io_error:\n\tld\ta,1", "rno_io_error:\n\tld\ta,3"),
    ("malformed 3", "rno_malformed:\n\tld\ta,3", "rno_malformed:\n\tld\ta,1"),
    ("ui_phase 8", "\tld\ta,8\n", "\tld\ta,9\n"),
    (
        "failed STUDY_UI",
        "\tld\ta,1\n\tld\t(_rn_request),a\n\tld\tl,a",
        "\tld\ta,2\n\tld\t(_rn_request),a\n\tld\tl,a",
    ),
    (
        "len 0",
        "\tld\ta,e\n\tor\ta\n\tjr\tz,rno_next",
        "\tld\ta,e\n\tor\ta\n\tjr\tnz,rno_next",
    ),
    ("review flag", "\tand\t0x10", "\tand\t0x08"),
    ("depth 0 blank", "\tjr\tz,rno_blank", "\tjr\tnz,rno_blank"),
    (
        "cache path",
        "\tld\thl,_review_notes_cache_path",
        "\tld\thl,_review_notes_notes_path",
    ),
    (
        "depth - 1",
        "\tdec\thl\n\tex\tde,hl\n\tld\thl,_review_notes_cache_path",
        "\tnop\n\tex\tde,hl\n\tld\thl,_review_notes_cache_path",
    ),
    (
        "cache read error",
        "\tjr\tz,rno_io_error\n\tjr\trno_ply",
        "\tjr\tnz,rno_io_error\n\tjr\trno_ply",
    ),
    ("blank size", "\tld\tb,15\n", "\tld\tb,14\n"),
    ("ply store", "\tld\t(_rnv_io + 2),hl", "\tld\t(_rnv_io + 1),hl"),
    (
        "seen * 2",
        "\tadd\thl,hl\n\tld\ta,(_rnv_source_offset + 2)",
        "\tnop\n\tld\ta,(_rnv_source_offset + 2)",
    ),
    (
        "seen bit 16",
        "\tadc\ta,0\n\tld\tde,(_rnv_source_offset)",
        "\tadd\ta,0\n\tld\tde,(_rnv_source_offset)",
    ),
    ("offset carry", "\tadd\thl,de\n\tadc\ta,0\n", "\tadd\thl,de\n\tadd\ta,0\n"),
    ("offset byte 3", "\tld\t(_rnv_io + 6),a", "\tld\t(_rnv_io + 7),a"),
    ("write flag", "\tscf\n", "\tor\ta\n"),
    (
        "seek before open",
        "rno_fopen:\n\tcall\t_esx_fopen\n",
        "rno_fopen:\n\tpush\thl\n\tld\thl,_rn_io_offset\n\tcall\t_study_seek32\n"
        "\tpop\thl\n\tcall\t_esx_fopen\n",
    ),
    (
        "write error",
        "\tscf\n\tcall\trno_file\n\tjr\tz,",
        "\tscf\n\tcall\trno_file\n\tjr\tnz,",
    ),
    (
        "notes increment",
        "\tinc\thl\n\tld\t(_rnv_notes),hl\n\tjp\trno_next",
        "\tnop\n\tld\t(_rnv_notes),hl\n\tjp\trno_next",
    ),
    ("end step 1", "\tdec\ta\n\tret\tz\n", "\tdec\ta\n\tret\tnz\n"),
    ("end step 2", "\tinc\ta\n\tjr\tnz,rno_io_error", "\tinc\ta\n\tjr\tz,rno_io_error"),
    (
        "count * 2",
        "\tld\thl,(_rnv_count)\n\tadd\thl,hl",
        "\tld\thl,(_rnv_count)\n\tnop",
    ),
    ("end carry", "\tjr\tnc,rno_end_carry", "\tjr\tc,rno_end_carry"),
    ("chat bit", "\tset\t1,(hl)", "\tset\t2,(hl)"),
    ("chat test", "\tjr\tz,rno_end_chat", "\tjr\tnz,rno_end_chat"),
    ("total", "\tld\t(_rnv_total),hl", "\tld\t(_rnv_cursor),hl"),
    ("note_high", "\tld\t(_rnv_note_high),hl", "\tld\t(_rnv_note_low),hl"),
    ("owner", "\tld\thl,0x0101", "\tld\thl,0x0201"),
    ("STUDY_RESET", "\tld\tl,4\n", "\tld\tl,3\n"),
    ("owned test", "\tjr\tz,rno_end_ui", "\tjr\tnz,rno_end_ui"),
    ("ui_phase 1", "\tld\tl,4\n\tdec\ta", "\tld\tl,4\n\tnop"),
    ("open kind", "\tjr\tnc,rno_fopen", "\tjr\tc,rno_fopen"),
    ("create test", "\tor\te\n\tjr\tnz,rno_update", "\tor\te\n\tjr\tz,rno_update"),
    ("NOTES_OWNED", "\tor\t2\n", "\tor\t1\n"),
    (
        "owned before create",
        "\tld\t(_rn_cache_owned),a\n\tcall\t_esx_fcreate\n",
        "\tcall\t_esx_fcreate\n\tld\t(_rn_cache_owned),a\n",
    ),
    (
        "update callee",
        "rno_update:\n\tcall\t_study_open_update",
        "rno_update:\n\tcall\t_esx_fcreate",
    ),
    (
        "read callee",
        "rno_fopen:\n\tcall\t_esx_fopen",
        "rno_fopen:\n\tcall\t_study_open_update",
    ),
    (
        "open fail closes",
        "\tor\ta\n\tret\tz\n\tpush\tbc",
        "\tor\ta\n\tjp\tz,rno_close\n\tpush\tbc",
    ),
    (
        "open fail ignored",
        "\tor\ta\n\tret\tz\n\tpush\tbc",
        "\tor\ta\n\tnop\n\tpush\tbc",
    ),
    ("multiply borrow", "\tsbc\thl,bc\n\tsbc\ta,0", "\tsbc\thl,bc\n\tnop"),
    (
        "multiply * 8",
        "\tadd\thl,hl\n\tadc\ta,a\n\tadd\thl,hl\n\tadc\ta,a\n\tsbc",
        "\tadd\thl,hl\n\tadc\ta,a\n\tsbc",
    ),
    (
        "offset high",
        "\tld\th,0\n\tld\t(_rn_io_offset + 2),hl",
        "\tld\th,1\n\tld\t(_rn_io_offset + 2),hl",
    ),
    (
        "seek fail no close",
        "\tjr\tz,rno_close\n\tld\thl,_rnv_io",
        "\tret\tz\n\tld\thl,_rnv_io",
    ),
    (
        "seek ignored",
        "\tjr\tz,rno_close\n\tld\thl,_rnv_io",
        "\tnop\n\tnop\n\tld\thl,_rnv_io",
    ),
    (
        "buffer before seek",
        "\tld\thl,_rn_io_offset\n\tcall\t_study_seek32\n",
        "\tld\thl,_rnv_io\n\tld\t(_esx_buf),hl\n\tld\thl,_rn_io_offset\n\tcall\t_study_seek32\n",
    ),
    (
        "esx_count",
        "\tld\thl,15\n\tld\t(_esx_count),hl",
        "\tld\thl,16\n\tld\t(_esx_count),hl",
    ),
    ("transfer kind", "\tbit\t0,c\n", "\tbit\t1,c\n"),
    ("read or write", "\tjr\tz,rno_read", "\tjr\tnz,rno_read"),
    (
        "read fail no close",
        "\tor\ta\n\tjr\tz,rno_close\nrno_check:",
        "\tor\ta\n\tret\tz\nrno_check:",
    ),
    (
        "read L ignored",
        "\tor\ta\n\tjr\tz,rno_close\nrno_check:",
        "\tor\ta\n\tnop\n\tnop\nrno_check:",
    ),
    (
        "close before read",
        "rno_read:\n\tcall\t_study_read\n",
        "rno_read:\n\tcall\t_esx_fclose\n\tcall\t_study_read\n",
    ),
    ("result size", "\txor\t15", "\txor\t14"),
    ("result high", "\tor\th\n\tsub\t1", "\tnop\n\tsub\t1"),
    ("close ignored", "\tsbc\ta,a\n\tand\tb\n", "\tld\ta,b\n\tor\ta\n"),
    (
        "close inverted",
        "\tld\ta,l\n\tsub\t1\n\tsbc\ta,a\n\tand\tb",
        "\tld\ta,l\n\tsub\t1\n\tccf\n\tsbc\ta,a\n\tand\tb",
    ),
    ("next returns 1", "\tld\ta,4\n\tld\t(_rn_phase),a\n\tld\tl,1\n\tret", "\tld\ta,4\n\tld\t(_rn_phase),a\n\tld\tl,2\n\tret"),
    ("end returns 1", "\tld\t(_rnv_ui_phase),a\n\tld\tl,1\n\tret", "\tld\t(_rnv_ui_phase),a\n\tld\tl,0\n\tret"),
    ("ui_phase 2", "\tld\ta,2\n\tjr\tz,rno_end_ui", "\tld\ta,3\n\tjr\tz,rno_end_ui"),
    ("request STUDY_UI", "\tld\thl,0x0101", "\tld\thl,0x0102"),
    ("cursor clear", "\tld\t(_rnv_cursor),hl\n", "\tnop\n"),
    ("end note_low clear", "\tld\t(_rnv_cursor),hl\n\tld\t(_rnv_note_low),hl", "\tld\t(_rnv_cursor),hl\n\tnop"),
    ("NOTE_OFFSET", "\tld\t(_rnv_io + 4),hl", "\tld\t(_rnv_io + 3),hl"),
    ("esx_buf", "\tld\thl,_rnv_io\n\tld\t(_esx_buf),hl", "\tld\thl,_rnv_io + 1\n\tld\t(_esx_buf),hl"),
    ("seek argument", "\tld\thl,_rn_io_offset\n\tcall\t_study_seek32\n\tpop\tbc", "\tld\thl,_rn_io_offset + 1\n\tcall\t_study_seek32\n\tpop\tbc"),
    ("write index", "\tld\tde,(_rnv_notes)\n", "\tld\tde,(_rnv_notes)\n\tinc\tde\n"),
    ("close before write", "\tcall\t_esx_fwrite\n", "\tcall\t_esx_fclose\n\tcall\t_esx_fwrite\n"),
)


def check_target(label: str, defines: tuple[str, ...], items: list[Case]) -> str:
    late = 2 if "-DNETCHESSZX_CLASSIC_BOOT" in defines else 0
    note_low = 454 + late
    text = harness(note_low)
    extra = runtime()
    with tempfile.TemporaryDirectory(prefix="c2asm_notes_") as name:
        tmp = Path(name)
        modules = {}
        for kind, flags in (("asm", ()), ("c", ("-DREVIEW_NOTES_ASM=0",))):
            modules[kind] = compile_module(SOURCE, tmp / f"{kind}.asm", defines + flags)
            assert f"defc _spectrum_study_ws\t=\t0x{WS:04x}" in modules[kind]
            assert ("rno_file:" in modules[kind]) == (kind == "asm"), (label, kind)
            assert modules[kind].count("_review_notes_notes_path:") == 1
            assert modules[kind].count("_review_notes_cache_path:") == 1
        for field, offset in (
            ("source_offset", SOURCE_OFFSET),
            ("count", COUNT),
            ("seen", SEEN),
            ("total", TOTAL),
            ("cursor", CURSOR),
            ("ui_phase", UI_PHASE),
            ("input_pos", INPUT_POS),
            ("error", ERROR),
            ("io", IO),
            ("input", INPUT),
            ("chat", CHAT),
            ("notes", NOTES),
            ("note_low", note_low),
            ("note_high", note_low + 2),
        ):
            assert f"defc _rnv_{field}\t=\t0x{WS + offset:04x}" in modules["asm"], field
        for field, offset in (
            ("result", RESULT),
            ("kind", KIND),
            ("check", CHECK),
            ("pgn_result", PGN_RESULT),
            ("depth", DEPTH),
        ):
            assert f"defc _rn_{field}\t=\t0x{WS + offset:04x}" in modules["c"], field
        asm_size = fn_size(modules["asm"], ENTRY, tmp)
        c_size = sum(
            fn_size(modules["c"], n, tmp) for n in (ENTRY, "_note_file", "_word")
        )
        groups = batches(items)
        records = {}
        for kind in modules:
            records[kind], _ = run_all(tmp, kind, modules[kind], text, extra, groups)
        branches: set[str] = set()
        deep = [0, 0, 0, 0]
        for index, (case, a, c) in enumerate(zip(items, records["asm"], records["c"])):
            assert a[:R_DEEP] == c[:R_DEEP], (
                f"{label}: ASM and C differ in case {index}: {case.p}\n asm {a.hex()}\n   c {c.hex()}"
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
            branches |= check_model(f"{label} case {index}", case.p, c)
        missing = REQUIRED - branches
        assert not missing, (label, "named branches missed", sorted(missing))
        # Markers after every label and conditional branch of both bodies.
        asm_cover, asm_live, free = cover_module(modules["asm"], ENTRY, 0)
        c_cover, c_live, free = cover_module(modules["c"], ENTRY, free)
        c_cover, note_live, _ = cover_module(c_cover, "_note_file", free)
        hit = bytearray(COVER_SIZE)
        for kind, cover in (("casm", asm_cover), ("cc", c_cover)):
            got, part = run_all(tmp, kind, cover, text, extra, groups, True)
            assert [r[:R_DEEP] for r in got] == [r[:R_DEEP] for r in records["c"]], (
                label,
                kind,
            )
            for i, value in enumerate(part):
                hit[i] |= value
        for kind, live, cover in (
            ("ASM", asm_live, asm_cover),
            ("C", c_live + note_live, c_cover),
        ):
            missed = [i for i in live if not seen(hit, i)]
            assert not missed, (
                label,
                f"{kind} markers missed",
                missed_lines(cover, missed),
            )
        # The record offset of every index 0..0xFFFE on both builds.
        sweep = [
            Case(
                dict(
                    defaults(random.Random(1)),
                    phase=4,
                    error=0,
                    input_pos=2,
                    rec=0x8000,
                    depth=1,
                    notes=1,
                ),
                {},
            ).script
            + bytes((OP_SWEEP,))
        ]
        for kind in modules:
            own = tmp / f"sweep_{kind}"
            own.mkdir()
            log = link_and_run(
                own,
                "sweep",
                modules[kind],
                text + script_text(sweep[0]),
                ("_review_notes_notes_path", "_review_notes_cache_path"),
                (ENTRY,),
                extra,
            )
            log = log[RECORD:]
            assert word(log, 0) == 0 and word(log, 2) == 0xFFFF, (
                label,
                kind,
                log.hex(),
            )
            assert word(log, 4, 4) == 0xFFFF * 15, (label, kind, log.hex())
        # Mutants: each must assemble (outside the try) and then fail.
        probe = sorted(range(len(groups)), key=lambda i: -len(groups[i]))

        def kill(entry: tuple[int, tuple[str, str, str]]) -> str:
            n, (mutant, pattern, replacement) = entry
            assert modules["asm"].count(pattern) == 1, (label, mutant, "pattern")
            broken = modules["asm"].replace(pattern, replacement, 1)
            assemble_alone(tmp, f"mutant{n}", broken)
            for index in probe:
                try:
                    log = run_group(
                        tmp, f"m{n}_{index}", broken, text, extra, groups[index], False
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
            kill((len(MUTANTS), ("identity", "rno_file:", "rno_file:")))
        except AssertionError as error:
            assert "survived" in str(error), error
        else:
            raise AssertionError(f"{label}: the unchanged ASM was killed")
        with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
            killed = list(pool.map(kill, enumerate(MUTANTS)))
    return (
        f"[OK] REVIEW notes ASM vector: {label} ({len(items)} cases, {len(groups)} batches, "
        f"{len(branches)} named branches, {len(asm_live)} ASM and {len(c_live) + len(note_live)} "
        f"C markers reached, offsets 0..0xFFFE swept, stack ASM {deep[0]}/{deep[1]} <= "
        f"C {deep[2]}/{deep[3]} B, {len(killed)} mutants caught; ASM {asm_size} B, C {c_size} B)"
    )


def main() -> None:
    items = cases(random.Random(0x4E07E5))
    for label, defines in TARGETS:
        offsets = {
            "result": (RESULT, 1),
            "kind": (KIND, 1),
            "check": (CHECK, 1),
            "pgn_result": (PGN_RESULT, 1),
        }
        built = [Case(p, offsets) for p in items]
        print(check_target(label, defines, built), flush=True)


if __name__ == "__main__":
    main()
