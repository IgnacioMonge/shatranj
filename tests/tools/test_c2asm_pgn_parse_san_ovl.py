#!/usr/bin/env python3
"""Run netchesszx_pgn_parse_san (src/common/chess/pgn_san.c, PGN_SAN overlay)
on a Z80 as the hand-written Z80 of Classic and Next and as its C
(PGN_PARSE_SAN_ASM=0, with its four static helpers), each compiled with the
production overlay flags.

Cases cover every piece letter, pawn moves and captures, promotions with and
without '=', both castles spelt with O and 0, file, rank and full
disambiguation, check and mate suffixes, annotation glyphs, over-long and
truncated text, illegal bytes at every position, the neighbours of every
character range, random mutations of valid SAN and every string of up to
four characters over a small alphabet. Texts sit so that a 256-byte page
boundary falls at every index, with hostile bytes (x ! = O +) before them and
after their NUL; out also crosses a page boundary, with guard bytes around it.
Both builds must return the same HL, leave the same out window and text
window, leave their stack arguments untouched and keep SP, IX and IY; the C
must also match a Python model of the C, which records the branch it takes.
The ASM may not reach deeper into the stack than the C, and seeded mutants
of the ASM must fail on the directed cases."""

from __future__ import annotations

import itertools
import random
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from c2asm_vectors import SPXN_TARGETS, Vector, compile_module
from test_c2asm_session_presence_res import helpers
from asm_harness import ROOT, required_tool

SOURCE = ROOT / "src/common/chess/pgn_san.c"
FUNC = "_netchesszx_pgn_parse_san"
WIN = 40  # text window; a page boundary falls at WIN_PAGE
WIN_PAGE = 20
TWIN = 0xF800 - WIN_PAGE
OWIN = 16  # out window; out = OWIN_ADDR + ooff (1..7), guard bytes around
OWIN_PAGE = 8
OWIN_ADDR = 0xF900 - OWIN_PAGE
CASE = WIN + 3 + OWIN
RECORD = 6 + WIN + OWIN + 2 + 6
BATCH = 200
SEED = 0x5A11
STACK_TOP = 0xFEFA  # first byte of the return address of the call
TEXT_NULL, OUT_NULL = 1, 2

HARNESS = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
next_case:
    ld hl,(case_ptr)
    ld de,c_rec
    ld bc,CASE
    ldir
    ld (case_ptr),hl
    ld hl,c_win
    ld de,TWIN
    ld bc,WIN
    ldir
    ld hl,c_owin
    ld de,OWIN_ADDR
    ld bc,OWIN
    ldir
    ld hl,0xfe00
    ld b,STACK_TOP - 0xfe00
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld hl,0
    ld a,(c_flags)
    and OUT_NULL
    jr nz,out_set
    ld a,(c_ooff)
    ld l,a
    ld de,OWIN_ADDR
    add hl,de
out_set:
    push hl
    ld hl,0
    ld a,(c_flags)
    and TEXT_NULL
    jr nz,text_set
    ld a,(c_toff)
    ld l,a
    ld de,TWIN
    add hl,de
text_set:
    push hl
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    ld a,0x99
    call FUNC
    ld (r_hl),hl
    pop hl
    ld (r_text),hl
    pop hl
    ld (r_out),hl
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,0xfe00
    ld b,STACK_TOP - 0xfe00
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (r_low),hl
    ld hl,TWIN
    ld de,r_win
    ld bc,WIN
    ldir
    ld hl,OWIN_ADDR
    ld de,r_owin
    ld bc,OWIN
    ldir
    ld hl,r_rec
    ld de,(result_ptr)
    ld bc,RECORD
    ldir
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jp nz,next_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

; The library helper the C links (z88dk libsrc/l/sdcc), IX build.
____sdcc_ll_copy_src_hlsp_dst_deixm:
    push hl
    push ix
    pop hl
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    add hl,sp
    ld bc,8
    ldir
    ret

case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
c_rec:
c_win: defs WIN
c_toff: defb 0
c_flags: defb 0
c_ooff: defb 0
c_owin: defs OWIN
c_end:
r_rec:
r_hl: defw 0
r_text: defw 0
r_out: defw 0
r_win: defs WIN
r_owin: defs OWIN
r_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
r_end:
"""

# One call, timed by z88dk-ticks between measure_call and measure_done.
TICKS_HARNESS = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,t_text
    ld de,TWIN
    ld bc,WIN
    ldir
    ld hl,OWIN_ADDR + 4
    push hl
    ld hl,TWIN + 4
    push hl
measure_call:
    call FUNC
measure_done:
    pop hl
    pop hl
    xor a
    ld (test_result),a
test_done:
    jp test_done
____sdcc_ll_copy_src_hlsp_dst_deixm:
    push hl
    push ix
    pop hl
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    add hl,sp
    ld bc,8
    ldir
    ret
t_text: defs WIN
test_result: defb 255
"""

# --- Python model of the C ---------------------------------------------------


def is_file(c: int) -> bool:
    return 0x61 <= c <= 0x68


def is_rank(c: int) -> bool:
    return 0x31 <= c <= 0x38


def model(mem: bytes) -> tuple[int, bytes | None, set[str]]:
    """The C netchesszx_pgn_parse_san on the bytes at text: (rc, move, path)."""
    seen: set[str] = set()
    n = 0
    while mem[n]:
        if n == 15:
            return -3, None, {"limit"}
        n += 1
    seen.add(f"len{min(n, 9)}" if n < 15 else "len15")
    for i in range(n):
        if mem[i] in b"!?":
            rest = mem[i + 1 :]
            if not (rest[0] == 0 or (rest[0] in b"!?" and rest[1] == 0)):
                return -2, None, seen | {"annotation_bad"}
            seen.add("annotation1" if rest[0] == 0 else "annotation2")
            n = i
            break
    move = bytearray((0x50, 0xFF, 0xFF, 0, 0, 0, 0, 0))
    if n and mem[n - 1] in b"+#":
        n -= 1
        move[7] = 1 if mem[n] == 0x2B else 2
        seen.add("check" if move[7] == 1 else "mate")
    if n in (3, 5):
        i = 0
        while i < n and mem[i] == b"O-O-O"[i]:
            i += 1
        if i == n:
            move[0], move[6], move[3] = 0x4B, 1 if n == 3 else 2, 0xFF
            return 0, bytes(move), seen | {"castle_short" if n == 3 else "castle_long"}
        seen.add("castle_miss")
    if n >= 2 and mem[n - 2] == 0x3D:
        promo = mem[n - 1]
        if promo not in b"QRBN":
            return -2, None, seen | {"promo_bad"}
        move[4] = promo + 0x20
        n -= 2
        seen.add("promo")
    if n < 2:
        return -2, None, seen | {"short"}
    if not is_file(mem[n - 2]):
        return -2, None, seen | {"bad_file"}
    if not is_rank(mem[n - 1]):
        return -2, None, seen | {"bad_rank"}
    move[3] = ((0x38 - mem[n - 1]) << 3) + mem[n - 2] - 0x61
    end, begin = n - 2, 0
    if mem[0] in b"NBRQK":
        move[0], begin = mem[0], 1
        seen.add(f"piece_{chr(mem[0])}")
    else:
        seen.add("pawn")
    if end > begin and mem[end - 1] == 0x78:
        move[5] = 1
        end -= 1
        seen.add("capture")
    if begin < end and is_file(mem[begin]):
        move[1] = mem[begin] - 0x61
        begin += 1
        seen.add("from_file")
    if begin < end and is_rank(mem[begin]):
        move[2] = mem[begin] - 0x31
        begin += 1
        seen.add("from_rank")
    last = mem[n - 1]
    pawn, king = move[0] == 0x50, move[0] == 0x4B
    if begin != end:
        return -2, None, seen | {"extra"}
    if pawn and move[2] != 0xFF:
        return -2, None, seen | {"pawn_from_rank"}
    if pawn and move[5] != (move[1] != 0xFF):
        return -2, None, seen | {"pawn_capture"}
    if pawn and move[4] == 0 and last in b"18":
        return -2, None, seen | {"pawn_last_rank"}
    if king and (move[1] != 0xFF or move[2] != 0xFF):
        return -2, None, seen | {"king_from"}
    if move[4] and not pawn:
        return -2, None, seen | {"promo_piece"}
    if move[4] and last not in b"18":
        return -2, None, seen | {"promo_rank"}
    return 0, bytes(move), seen | {"ok"}


BRANCHES = {
    "null_text",
    "null_out",
    "limit",
    *(f"len{i}" for i in range(10)),
    "len15",
    "annotation_bad",
    "annotation1",
    "annotation2",
    "check",
    "mate",
    "castle_short",
    "castle_long",
    "castle_miss",
    "promo_bad",
    "promo",
    "short",
    "bad_file",
    "bad_rank",
    *(f"piece_{p}" for p in "NBRQK"),
    "pawn",
    "capture",
    "from_file",
    "from_rank",
    "extra",
    "pawn_from_rank",
    "pawn_capture",
    "pawn_last_rank",
    "king_from",
    "promo_piece",
    "promo_rank",
    "ok",
}

# --- Cases -------------------------------------------------------------------

HOSTILE = b"x!?=O+#-e4K8\x00"


def neighbour(rng: random.Random) -> int:
    return rng.choice(HOSTILE) if rng.randrange(3) else rng.randrange(256)


def pack(
    rng: random.Random,
    text: bytes,
    flags: int = 0,
    toff: int | None = None,
    ooff: int | None = None,
    before: bytes = b"",
    terminate: bool = True,
) -> bytes:
    """text is placed at TWIN + toff, NUL-terminated unless terminate is
    False; before goes just in front of it."""
    body = text + (b"\0" if terminate else b"")
    assert len(body) <= 18 and len(before) <= 2
    if toff is None:
        toff = rng.randrange(2, WIN - 18)
    assert 2 <= toff <= WIN - 18
    win = bytearray(neighbour(rng) for _ in range(WIN))
    win[toff - len(before) : toff] = before
    win[toff : toff + len(body)] = body
    if ooff is None:
        ooff = rng.randrange(1, 8)
    owin = bytes(rng.randrange(256) for _ in range(OWIN))
    return bytes(win) + bytes((toff, flags, ooff)) + owin


VALID = (
    b"e4",
    b"d5",
    b"a3",
    b"h6",
    b"exd5",
    b"axb6",
    b"hxg3",
    b"Nf3",
    b"Bb5",
    b"Rd1",
    b"Qh5",
    b"Ke2",
    b"Nxe5",
    b"Bxf7+",
    b"Rxa8",
    b"Qxd8#",
    b"Kxf2",
    b"e8=Q",
    b"e8=R",
    b"e8=B",
    b"e8=N",
    b"a1=Q",
    b"exd8=Q+",
    b"bxa1=N#",
    b"O-O",
    b"O-O-O",
    b"O-O+",
    b"O-O-O#",
    b"Nbd7",
    b"N1d2",
    b"Qh4e1",
    b"Qh4xe1",
    b"Rae1+",
    b"R1e2",
    b"Nbxd7",
    b"N5xd7",
    b"Qa1b2",
    b"exd5+",
    b"e4!",
    b"e4?",
    b"e4!!",
    b"e4??",
    b"e4!?",
    b"e4?!",
    b"Nf3+!",
    b"O-O!!",
    b"e8=Q#?!",
    b"Qh4xe1+",
    b"h1=R+",
    b"gxh8=B",
    b"Ra1",
    b"Kh8",
)
INVALID = (
    b"",
    b"e",
    b"4",
    b"x",
    b"+",
    b"#",
    b"!",
    b"?",
    b"!!",
    b"!!!",
    b"e4!!!",
    b"e4a!!!",
    b"Nf3a!!!",
    b"e4!e",
    b"!e4",
    b"e!4",
    b"e4+!e",
    b"e4++",
    b"e4+#",
    b"e4#+",
    b"0-0",
    b"0-0-0",
    b"O-0",
    b"0-O",
    b"o-o",
    b"O-O-O-O",
    b"O-O=Q",
    b"O-",
    b"O",
    b"OO",
    b"O-O-",
    b"OOO",
    b"O--O",
    b"e8",
    b"e1",
    b"exd8",
    b"exd1",
    b"e8Q",
    b"e8=",
    b"=Q",
    b"a=Q",
    b"e8=K",
    b"e8=P",
    b"e8=q",
    b"e8==Q",
    b"e7=Q",
    b"Ne8=Q",
    b"Ke8=Q",
    b"exd7=Q",
    b"Nbbd7",
    b"N11d2",
    b"Qh4h4e1",
    b"K1e2",
    b"Kae2",
    b"Ka1e2",
    b"Kexd5",
    b"e5xd6",
    b"e5d6",
    b"ed6",
    b"xe4",
    b"ee4",
    b"4e4",
    b"Pe4",
    b"xxe4",
    b"Nxxe4",
    b"Nx",
    b"N",
    b"NN",
    b"`4",
    b"i4",
    b"e0",
    b"e9",
    b"N`3",
    b"Ni3",
    b"N0d2",
    b"N9d2",
    b"Nid7",
    b"N`d7",
    b"Ae4",
    b"Ze4",
    b"@4",
    b"h0",
    b"a9",
    b"e4 ",
    b" e4",
    b"e 4",
    b"N1xd2x",
    b"N1xd2",
    b"e1=Q+?",
    b"e7",
    b"exd5x",
    b"xd5",
)


def long_texts(rng: random.Random) -> list[tuple[bytes, bool]]:
    """(text, terminate): 13 to 20 characters, read at most 16 bytes."""
    out = []
    base = b"Qh4xe1Nbd7exd5O-O-O"
    for length in (13, 14, 15, 16, 17):
        out.append((base[:length], length <= 17))
        out.append((b"!" * length if length <= 17 else b"!" * 17, True))
        out.append((b"e4" + b"a" * (length - 4) + b"!!", True))
        out.append((b"!!!" + b"e" * (length - 3), True))
    for _ in range(12):
        length = rng.randrange(15, 19)
        out.append((bytes(rng.randrange(1, 256) for _ in range(length)), length < 18))
    out.append((b"N" * 18, False))
    out.append((b"e4" + b"!" * 16, False))
    return out


BAD_BYTES = (
    0x01,
    0x1F,
    0x20,
    0x2F,
    0x30,
    0x39,
    0x40,
    0x5B,
    0x60,
    0x69,
    0x77,
    0x79,
    0x7F,
    0x80,
    0xA1,
    0xFF,
    0x50,
    0x6F,
    0x4F,
    0x2D,
    0x3D,
    0x78,
    0x2B,
    0x23,
    0x21,
    0x3F,
)


def directed(rng: random.Random) -> list[bytes]:
    cases = []
    page = 0
    for text in VALID + INVALID:
        for _ in range(2):
            cases.append(pack(rng, text, toff=2 + page % (WIN - 19)))
            page += 1
    # Every page offset for a few shapes, out sliding across its page.
    for toff in range(2, WIN - 17):
        for text in (b"Qh4xe1+!?", b"O-O-O#", b"exd8=Q+", b"Nf3", b"e4"):
            cases.append(pack(rng, text, toff=toff, ooff=1 + toff % 7))
    # Hostile bytes right before the text: x before a bare target square.
    for text in (b"e4", b"d5+", b"a1", b"Nf3", b"4", b"4=Q", b"=Q", b"8"):
        for before in (b"x", b"ex", b"e", b"Nx", b"=", b"O-"):
            cases.append(pack(rng, text, before=before))
    # NULL pointers, with valid, invalid and over-long texts.
    for flags in (TEXT_NULL, OUT_NULL, TEXT_NULL | OUT_NULL):
        for text in (b"e4", b"", b"O-O", b"!e4", b"N" * 16):
            cases.append(pack(rng, text, flags=flags))
    for text, terminate in long_texts(rng):
        cases.append(
            pack(rng, text, terminate=terminate, toff=rng.randrange(2, WIN - 18))
        )
    # Illegal bytes at every position of valid SAN.
    for text in (b"Qh4xe1+", b"exd8=Q#", b"O-O-O!", b"Rae1", b"e4!!"):
        for index in range(len(text)):
            for bad in BAD_BYTES:
                if text[index] == bad:
                    continue
                cases.append(
                    pack(rng, text[:index] + bytes((bad,)) + text[index + 1 :])
                )
    return cases


MUTATE = b"abdeh1458xX=QRBNKPO0o-+#!?\x01\x7f\x80\xff "


def mutated(rng: random.Random) -> bytes:
    text = bytearray(rng.choice(VALID))
    for _ in range(rng.randrange(1, 4)):
        roll = rng.randrange(4)
        index = rng.randrange(len(text) + 1)
        if roll == 0:
            text.insert(index, rng.choice(MUTATE))
        elif roll == 1 and text:
            del text[min(index, len(text) - 1)]
        elif roll == 2 and text:
            text[min(index, len(text) - 1)] = rng.choice(MUTATE)
        elif len(text) > 1:
            i = min(index, len(text) - 2)
            text[i], text[i + 1] = text[i + 1], text[i]
    return bytes(text[:17])


SMALL = b"ehx18=QNK+O-!"


def exhaustive(rng: random.Random) -> list[bytes]:
    cases = []
    for length in range(5):
        for chars in itertools.product(SMALL, repeat=length):
            cases.append(pack(rng, bytes(chars)))
    return cases


def cases() -> tuple[list[bytes], int]:
    rng = random.Random(SEED)
    out = directed(rng)
    probe = len(out)
    out += [pack(rng, mutated(rng)) for _ in range(3000)]
    out += exhaustive(rng)
    while len(out) % BATCH:
        out.append(pack(rng, mutated(rng)))
    return out, probe


# --- Build and run -------------------------------------------------------------


def module_text(defines: tuple[str, ...], tmp: Path, tag: str) -> str:
    """The module's code and data as the production overlay compile emits
    them, SECTION and linkage lines dropped, with fn_func..fn_func_end around
    the function itself (the C keeps its helpers and string outside it)."""
    asm = compile_module(SOURCE, tmp / f"pgn_san_{tag}.asm", defines)
    body = asm.split("\tSECTION code_compiler\n", 1)[1]
    lines = [
        line
        for line in body.splitlines()
        if not line.lstrip()
        .upper()
        .startswith((";", "EXTERN ", "GLOBAL ", "PUBLIC ", "SECTION "))
    ]
    text = "\n".join(lines) + "\n"
    assert text.count(f"{FUNC}:\n") == 1, tag
    text = text.replace(f"{FUNC}:\n", f"fn_func:\n{FUNC}:\n")
    if "___str_0:\n" in text:
        text = text.replace("___str_0:\n", "fn_func_end:\n___str_0:\n")
    else:
        text += "fn_func_end:\n"
    return text


def equates() -> str:
    return (
        f"CASE EQU {CASE}\nRECORD EQU {RECORD}\nWIN EQU {WIN}\nTWIN EQU 0x{TWIN:04x}\n"
        f"OWIN EQU {OWIN}\nOWIN_ADDR EQU 0x{OWIN_ADDR:04x}\nSTACK_TOP EQU 0x{STACK_TOP:04x}\n"
        f"TEXT_NULL EQU {TEXT_NULL}\nOUT_NULL EQU {OUT_NULL}\nFUNC EQU {FUNC}\n"
    )


def build(tmp: Path, name: str, text: str) -> Vector:
    source = (
        equates()
        + HARNESS
        + "fn_start:\n"
        + text
        + "fn_end:\n"
        + helpers()
        + f"\ncase_data: defs {BATCH * CASE}\nresult_data: defs {BATCH * RECORD}\n"
    )
    vector = Vector(tmp, name, source, ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD <= TWIN
    assert vector.address("c_end") - vector.address("c_rec") == CASE
    assert vector.address("r_end") - vector.address("r_rec") == RECORD
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=400_000_000)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


ABI = struct.pack("<HHH", 0xFF00, 0x1234, 0x5C3A)
LOW = RECORD - 8


def low(record: bytes) -> int:
    return int.from_bytes(record[LOW : LOW + 2], "little")


def compare(asm: list[bytes], c: list[bytes], where: str) -> None:
    for index, (got, want) in enumerate(zip(asm, c)):
        assert got[:LOW] == want[:LOW], (where, index, got.hex(), want.hex())
        assert got[LOW + 2 :] == want[LOW + 2 :] == ABI, (where, index)
        assert 0xFE00 < low(want) <= low(got), (
            where,
            index,
            hex(low(got)),
            hex(low(want)),
        )


def check_model(case: bytes, record: bytes) -> set[str]:
    """The C record against the Python model of the C."""
    win, (toff, flags, ooff), owin = case[:WIN], case[WIN : WIN + 3], case[WIN + 3 :]
    text = 0 if flags & TEXT_NULL else TWIN + toff
    out = 0 if flags & OUT_NULL else OWIN_ADDR + ooff
    rc, move, seen = -1, None, set()
    if flags & TEXT_NULL:
        seen = {"null_text"}
    elif flags & OUT_NULL:
        seen = {"null_out"}
    else:
        rc, move, seen = model(win[toff:] + bytes(16))
    want_owin = bytearray(owin)
    if move is not None:
        want_owin[ooff : ooff + 8] = move
    hl, arg_text, arg_out = struct.unpack("<HHH", record[:6])
    assert hl == rc & 0xFFFF, (case.hex(), record.hex(), rc)
    assert (arg_text, arg_out) == (text, out), case.hex()
    assert record[6 : 6 + WIN] == win, case.hex()
    assert record[6 + WIN : 6 + WIN + OWIN] == want_owin, (case.hex(), record.hex())
    return seen


# --- Mutants ---------------------------------------------------------------------

# (pattern, replacement): each must match the ASM once and fail on the
# directed cases.
MUTANTS = (
    (r"(or\s+l\n\s+jr\s+)z(,psan_null)", r"\1nz\2"),
    (r"(or\s+e\n\s+jr\s+)z(,psan_null)", r"\1nz\2"),
    (r"(ld\s+bc,)0x1000", r"\g<1>0x0f00"),
    (r"(cp\s+)0x21", r"\g<1>0x22"),
    (r"(cp\s+)0x3f", r"\g<1>0x3e"),
    (r"(jr\s+)nz(,psan_plain)", r"\1z\2"),
    (r"(psan_mark:\n\s+)inc\s+c", r"\1nop"),
    (r"(ld\s+a,)2(\n\s+cp\s+c)", r"\g<1>3\2"),
    (r"(ld\s+b,0\n\s+jr\s+)c(,psan_trimmed)", r"\1nc\2"),
    (r"(ld\s+b,0\n\s+)jr\s+c,psan_trimmed", r"\1nop"),
    (r"(ld\s+b,)0(\n\s+jr\s+c,psan_trimmed)", r"\g<1>1\2"),
    (r"sbc\s+hl,bc", r"nop"),
    (r"(cp\s+)0x2b", r"\g<1>0x2c"),
    (r"(cp\s+)0x23", r"\g<1>0x24"),
    (r"inc\s+b(\n\s+cp\s+0x23)", r"nop\1"),
    (r"ld\s+b,c(\n\s+inc\s+hl)", r"nop\1"),
    (r"(ld\s+b,c\n\s+)inc\s+hl", r"\1nop"),
    (r"(cp\s+)3(\n\s+jr\s+z,psan_castle)", r"\g<1>4\2"),
    (r"(cp\s+)5(\n\s+jr\s+nz,psan_promo)", r"\g<1>6\2"),
    (r"rra", r"nop"),
    (r"(ld\s+a,)0x4f", r"\g<1>0x50"),
    (r"(xor\s+)0x62", r"\g<1>0x63"),
    (r"(cp\s+\(hl\)\n\s+jr\s+)nz(,psan_castle_no)", r"\1z\2"),
    (r"(ld\s+l,)0x4b", r"\g<1>0x4c"),
    (r"ld\s+l,c(\n\s+push\s+hl)", r"nop\1"),
    (r"(cp\s+2\n\s+jr\s+)c(,psan_syn1)", r"\1nc\2"),
    (r"(cp\s+)0x3d", r"\g<1>0x3e"),
    (r"(ld\s+bc,)4", r"\g<1>5"),
    (r"(ld\s+bc,)4", r"\g<1>3"),
    (r"(cpir\n\s+pop\s+hl\n\s+jr\s+)nz", r"\1z"),
    (r"(add\s+a,)0x20", r"\g<1>0x21"),
    (r"(rla\n\s+jr\s+)c", r"\1nc"),
    (r"(dec\s+hl\n\s+sub\s+)0x31", r"\g<1>0x32"),
    (r"(sub\s+0x31\n\s+cp\s+)8(\n\s+jr\s+nc,psan_syn1)", r"\g<1>9\2"),
    (r"(xor\s+)7", r"\g<1>6"),
    (r"(xor\s+7\n\s+add\s+a,a\n\s+add\s+a,a\n\s+)add\s+a,a", r"\1nop"),
    (r"(ld\s+a,\(hl\)\n\s+sub\s+)0x61", r"\g<1>0x60"),
    (r"(ld\s+a,\(hl\)\n\s+sub\s+0x61\n\s+cp\s+)8", r"\g<1>9"),
    (r"or\s+b(\n\s+ld\s+b,a\n\s+push)", r"nop\1"),
    (r"(cp\s+)0x78(\n\s+jr\s+z,psan_take)", r"\g<1>0x79\2"),
    (r"(jr\s+z,psan_take\n\s+)inc\s+hl", r"\1nop"),
    (r"(sub\s+e\n\s+)jr\s+z,psan_take", r"\1nop"),
    (r"(ld\s+bc,)5", r"\g<1>4"),
    (r"(ld\s+l,)0x50", r"\g<1>0x51"),
    (r"(ld\s+l,0x50\n\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+l,a\n\s+)inc\s+de", r"\1nop"),
    (r"(inc\s+de\n\s+)dec\s+h(\npsan_from)", r"\1nop\2"),
    (r"(ld\s+bc,)0xffff", r"\g<1>0xfffe"),
    (r"(ld\s+a,h\n\s+or\s+a\n\s+jr\s+)z", r"\1nz"),
    (r"(ld\s+a,\(de\)\n\s+sub\s+)0x61", r"\g<1>0x60"),
    (r"(sub\s+0x61\n\s+cp\s+)8(\n\s+jr\s+nc,psan_rank)", r"\g<1>9\2"),
    (r"(jr\s+)nc(,psan_rank)", r"\1c\2"),
    (r"(dec\s+h\n\s+jr\s+)z(,psan_check)", r"\1nz\2"),
    (r"(psan_rank:\n\s+dec\s+h\n\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+a,\(de\)\n\s+sub\s+)0x31", r"\g<1>0x30"),
    (r"(sub\s+0x31\n\s+cp\s+)8(\n\s+jr\s+nc,psan_syn2)", r"\g<1>9\2"),
    (r"(ld\s+c,)a(\n\s+inc\s+de)", r"\1b\2"),
    (r"(ld\s+c,a\n\s+)inc\s+de", r"\1nop"),
    (r"(psan_check:\n\s+ld\s+a,\(de\)\n\s+cp\s+)0x78", r"\g<1>0x79"),
    (r"(sbc\s+a,a\n\s+)inc\s+a(\n\s+ld\s+h,a)", r"\1nop\2"),
    (r"(cp\s+)0x50(\n\s+jr\s+nz,psan_piece)", r"\g<1>0x51\2"),
    (r"(ld\s+a,c\n\s+inc\s+a\n\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+a,b\n\s+add\s+a,)1", r"\g<1>0"),
    (r"(cp\s+h\n\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+a,d\n\s+add\s+a,)8", r"\g<1>0"),
    (r"(and\s+)0x30", r"\g<1>0x20"),
    (r"(and\s+0x30\n\s+jr\s+)nz", r"\1z"),
    (r"(or\s+e\n\s+jr\s+)nz(,psan_build)", r"\1z\2"),
    (r"(psan_piece:\n\s+ld\s+a,e\n\s+or\s+a\n\s+jr\s+)nz", r"\1z"),
    (r"(cp\s+)0x4b(\n\s+jr\s+nz,psan_build)", r"\g<1>0x4c\2"),
    (r"and\s+c(\n\s+inc\s+a)", r"or c\1"),
    (r"(and\s+c\n\s+inc\s+a\n\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+b,)d(\n\s+ld\s+d,h)", r"\1e\2"),
    (r"(ld\s+d,)h(\n\s+ld\s+h,a)", r"\1l\2"),
    (r"(ld\s+hl,)12", r"\g<1>10"),
    (r"(ld\s+hl,)0xfffe", r"\g<1>0xfffd"),
    (r"(ld\s+hl,)0xfffd", r"\g<1>0xfffe"),
    (r"(ld\s+hl,)0xffff", r"\g<1>0xfffe"),
    (r'DEFM(\s+)"NBRQK"', r'DEFM\1"NBRQB"'),
    (r'DEFM(\s+)"NBRQK"', r'DEFM\1"NBRKQ"'),
)

# --- T-states --------------------------------------------------------------------

TIMED = (b"e4", b"Nf3", b"exd5", b"O-O", b"Rae1+", b"e8=Q#")


def ticks(vector: Vector, text: bytes) -> int:
    image = bytearray(vector.original)
    offset = vector.address("t_text") - 0x8000
    image[offset + 4 : offset + 5 + len(text)] = text + b"\0"
    binary = vector.binary.with_name(vector.binary.stem + "_ticks.bin")
    binary.write_bytes(image)
    run = subprocess.run(
        [
            required_tool("z88dk-ticks"),
            "-mz80",
            "-l",
            "0x8000",
            "-pc",
            f"{vector.address('test_start'):04x}",
            "-start",
            f"{vector.address('measure_call'):04x}",
            "-end",
            f"{vector.address('measure_done'):04x}",
            "-counter",
            "1000000",
            "-output",
            str(binary.with_suffix(".ram")),
            str(binary),
        ],
        cwd=binary.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    match = re.search(r"(?:Ticks:\s*)?(\d+)\s*$", run.stdout + run.stderr)
    assert match is not None, f"missing T-state count: {run.stdout}{run.stderr}"
    return int(match.group(1))


def ticks_vector(tmp: Path, name: str, text: str) -> Vector:
    source = equates() + TICKS_HARNESS + text + helpers()
    return Vector(tmp, name, source, ["__SDCC_IX"])


# Overlay target defines, with the Makefile's SDCC allocation budget
# (MAX_ALLOCS_PER_NODE), which OVERLAY_FLAGS leaves out, so the C sizes are
# the linked ones.
BUDGET = "-Cs--max-allocs-per-node50000"
OVERLAY_TARGETS = (
    ("Classic", (BUDGET, "-DNETCHESSZX_HIGH_SCRATCH")),
    ("Next", (BUDGET, "-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    *((label, (BUDGET, *defines)) for label, _, defines in SPXN_TARGETS),
)


def main() -> None:
    script, probe = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    probe_batches = (probe + BATCH - 1) // BATCH
    with tempfile.TemporaryDirectory(prefix="c2asm_pgn_san_") as directory:
        tmp = Path(directory)
        for target, flags in OVERLAY_TARGETS:
            asm = module_text(flags, tmp, f"asm_{target}")
            c = module_text((*flags, "-DPGN_PARSE_SAN_ASM=0"), tmp, f"c_{target}")
            assert "psan_finish:" in asm and "___sdcc_enter_ix" not in asm
            assert "psan_" not in c and "___sdcc_enter_ix" in c and "_annotation:" in c
            asm_vector = build(tmp, f"asm_{target}", asm)
            c_vector = build(tmp, f"c_{target}", c)
            want = [run(c_vector, batch) for batch in batches]
            got = [run(asm_vector, batch) for batch in batches]
            for index in range(len(batches)):
                compare(got[index], want[index], f"{target} batch {index}")
            records = [record for chunk in want for record in chunk]
            seen: set[str] = set()
            for case, record in zip(script, records):
                seen |= check_model(case, record)
            assert seen == BRANCHES, (target, BRANCHES - seen, seen - BRANCHES)
            caught = 0
            for n, (pattern, repl) in enumerate(MUTANTS):
                assert len(re.findall(pattern, asm)) == 1, (
                    target,
                    "mutant pattern",
                    pattern,
                )
                mutated_text = re.sub(pattern, repl, asm)
                # Built outside the try: a mutant that does not assemble aborts.
                vector = build(tmp, f"mutant{n}_{target}", mutated_text)
                try:
                    for index in range(probe_batches):
                        compare(run(vector, batches[index]), want[index], "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(
                    f"{target}: mutant {pattern!r} -> {repl!r} survived"
                )
            asm_size = asm_vector.address("fn_end") - asm_vector.address("fn_start")
            c_size = c_vector.address("fn_end") - c_vector.address("fn_start")
            c_func = c_vector.address("fn_func_end") - c_vector.address("fn_func")
            assert asm_size + 15 <= c_size, (target, asm_size, c_size)
            c_low = min(low(record) for record in records)
            asm_low = min(low(record) for chunk in got for record in chunk)
            print(
                f"[OK] {target} PGN_SAN netchesszx_pgn_parse_san: ASM = C on "
                f"{len(script)} cases, {len(BRANCHES)} branches, stack no deeper "
                f"(ASM {STACK_TOP - asm_low} B, C {STACK_TOP - c_low} B), {caught} "
                f"mutants caught; ASM {asm_size} B, C {c_size} B (function {c_func} B "
                f"+ helpers and string)"
            )
            asm_ticks = ticks_vector(tmp, f"ticks_asm_{target}", asm)
            c_ticks = ticks_vector(tmp, f"ticks_c_{target}", c)
            print(
                "  T-states, ASM/C: "
                + ", ".join(
                    f"{text.decode()} {ticks(asm_ticks, text)}/{ticks(c_ticks, text)}"
                    for text in TIMED
                )
            )


if __name__ == "__main__":
    main()
