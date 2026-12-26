#!/usr/bin/env python3
"""Run the FILE browser directory entry filters of fileui_ovl.c on a Z80:
fileui_entry_stj (FILEUI) and fileui_entry_review (REVIEW_FILES,
-DFILEUI_REVIEW), as their hand-written Z80 and as their C
(FILEUI_ENTRY_ASM=0), each sliced from the production overlay compile of
each target. SpectraNext's review filter also rejects names XFS cannot open.

Cases cover directory entries, names cut short by a NUL at every position,
every extension byte, every size byte, every slot prefix that passes or
fails, PGN and STJ extensions in both cases, base names of every length
(with dots inside), names whose strlen wraps past 255, and every LIST flag.
Both builds must return the same value, leave the same out buffer (with
guard bytes on both sides), leave the directory entry and their stack
arguments untouched, and keep SP, IX and IY. The ASM may not reach deeper
into the stack than the C, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import random
import re
import struct
import tempfile
from pathlib import Path

from c2asm_calls import RESULT_START, helpers, result_next
from c2asm_vectors import SPXN_TARGETS, Vector, compile_module
from asm_harness import ROOT

SOURCE = ROOT / "src/spectrum/overlay/fileui_ovl.c"
ENT = 32  # directory entry buffer; a tail of TAIL bytes follows it
TAIL = 260
OUT = 16  # out buffer; the function gets out_buf + 2
CASE = ENT + OUT + 3
RECORD = 1 + 4 + OUT + ENT + 2 + 6
BATCH = 200
SEED = 0xF11E
STACK_TOP = 0xFEFA  # first byte of the return address of the call

HARNESS = f"""
SECTION code_user
{RESULT_START}
next_case:
    ld hl,(case_ptr)
    ld de,c_rec
    ld bc,CASE
    ldir
    ld (case_ptr),hl
    ld hl,c_ent
    ld de,ent_buf
    ld bc,ENT
    ldir
    ld de,out_buf
    ld bc,OUT
    ldir
    ld a,(c_tail_len)
    ld b,a
    ld a,(c_tail_byte)
    ld hl,tail_buf
    inc b
    jr tail_check
tail_fill:
    ld (hl),a
    inc hl
tail_check:
    djnz tail_fill
    ld (hl),0
    ld a,(c_flags)
    ld (_netchesszx_review_flags),a
    ld hl,0xfe00
    ld b,STACK_TOP - 0xfe00
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld hl,out_buf + 2
    push hl
    ld hl,ent_buf
    push hl
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    ld a,0x99
    call FUNC
    pop de
    pop bc
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld a,l
    ld hl,(result_ptr)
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
    ex de,hl
    ld hl,out_buf
    ld bc,OUT
    ldir
    ld hl,ent_buf
    ld bc,ENT
    ldir
    ld hl,0xfe00
    ld b,STACK_TOP - 0xfe00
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
; The library strlen the C links (string/z80/asm_strlen.asm).
_strlen_fastcall:
    xor a
    ld c,a
    ld b,a
    cpir
    ld hl,0xffff
    sbc hl,bc
    ret

_setup_restart_requested:
_netchesszx_review_flags: defb 0
ent_buf: defs ENT
tail_buf: defs TAIL
out_buf: defs OUT
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
c_rec:
c_ent: defs ENT
c_out: defs OUT
c_flags: defb 0
c_tail_len: defb 0
c_tail_byte: defb 0
c_end:
"""

STAMP = b"0123456789ABCDEFGHIJKLMNOPQRSTUV"
SLOT_OK = tuple(b"0%d" % i for i in range(1, 10)) + (b"10",)
SLOT_BAD = (b"00", b"0:", b"0/", b"11", b"1/", b"1:", b"20", b"/0", b":0", b"O1", b"1O")
BASE_CHARS = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcxyz0123456789.-_!~\x01\x7f\x80\x90\xff"

# (pattern, replacement): each mutant must change some record of the probe
# cases.
MUTANTS = {
    "fileui_entry_stj": (
        (r"bit(\s+)4", r"bit\g<1>3"),
        (r"(bit\s+4,\(hl\)\n\s+jr\s+)nz", r"\g<1>z"),
        (r"(ld\s+b,)8", r"\g<1>7"),
        (r"(or\s+a\n\s+jr\s+)z(,fes_fail)", r"\g<1>nz\2"),
        (r"ld\s+\(de\),a(\n\s+inc\s+hl\n\s+inc\s+de)", r"nop\1"),
        (r"xor\s+a(\n\s+ld\s+\(de\),a)", r"ld a,1\1"),
        (r"(ld\s+b,)5", r"\g<1>4"),
        (r"(cp\s+\(hl\)\n\s+jr\s+)nz", r"\g<1>z"),
        (r'DEFM(\s+)"\.STJ"', r'DEFM\1".STK"'),
        (r"(ld\s+c,)4", r"\g<1>3"),
        (r"or\s+\(hl\)(\n\s+jr\s+z,fes_fail)", r"nop\1"),
        (r"(or\s+\(hl\)\n\s+jr\s+)z", r"\g<1>c"),
        (r"(cp\s+)0x41", r"\g<1>0x42"),
        (r"(ld\s+h,)0x30", r"\g<1>0x31"),
        (r"(ld\s+de,)0xcfd0", r"\g<1>0xcfd1"),
        (r"(jr\s+)nz(,fes_ten)", r"\g<1>z\2"),
        (r"(cp\s+)10", r"\g<1>11"),
        (r"ret(\s+)c", r"ret\1nc"),
        (r"(dec\s+a\n\s+)or(\s+l)", r"\g<1>and\2"),
        (r"(ld\s+l,)10", r"\g<1>11"),
        (r"(ld\s+l,10\n\s+ret\s+)z", r"\g<1>nz"),
        (r"(ld\s+l,)0", r"\g<1>1"),
    ),
    "fileui_entry_review": (
        (r"bit(\s+)4", r"bit\g<1>3"),
        (r"(bit\s+4,\(hl\)\n\s+jr\s+)nz", r"\g<1>z"),
        (r"(ld\s+a,)0xfb", r"\g<1>0xfa"),
        (r"(dec\s+a\n\s+cp\s+)8", r"\g<1>9"),
        (r"(cp\s+)0x2e(\n\s+jr\s+nz,fev_fail)", r"\g<1>0x2f\2"),
        (r"(ld\s+de,)9", r"\g<1>10"),
        (r"or\s+\(hl\)(\n\s+pop\s+hl)", r"nop\1"),
        (r"(pop\s+hl\n\s+jr\s+)z", r"\g<1>c"),
        (r"(xor\s+)0x70", r"\g<1>0x71"),
        (r"(xor\s+)0x67", r"\g<1>0x66"),
        (r"(xor\s+)0x6e", r"\g<1>0x6f"),
        (r"(xor\s+0x67\n\s+)or(\s+h)", r"\g<1>and\2"),
        (r"(and\s+)0xdf", r"\g<1>0xff"),
        (r"(and\s+0xdf\n\s+jr\s+)nz", r"\g<1>z"),
        (r"(and\s+)2", r"\g<1>1"),
        (r"(ld\s+a,)0x50", r"\g<1>0x51"),
        (r"(jr\s+)z(,fev_take)", r"\g<1>nz\2"),
        (r"(ld\s+hl,)0xacac", r"\g<1>0xacab"),
        (r"(ld\s+hl,)0xb5f8", r"\g<1>0xb5f9"),
        (r"or\s+l(\n\s+ld\s+hl,0xb5f8)", r"nop\1"),
        (r"(add\s+hl,bc\n\s+)or(\s+h)", r"\g<1>and\2"),
        (r"(add\s+hl,bc\n\s+or\s+h\n\s+)or\s+l", r"\g<1>nop"),
        (r"(cp\s+)26", r"\g<1>25"),
        (r"(sub\s+)0x41", r"\g<1>0x40"),
        (r"(ld\s+a,)0x30", r"\g<1>0x31"),
        (r"(ld\s+de,)0xcfcf", r"\g<1>0xcfce"),
        (r"(ld\s+a,h\n\s+or\s+a\n\s+jr\s+)nz", r"\g<1>z"),
        (r"(inc\s+a\n\s+cp\s+)10", r"\g<1>9"),
        (r"(and\s+)1", r"\g<1>3"),
        (r"ld\s+\(hl\),b", r"ld (hl),a"),
        (r"(ld\s+c,)8(\n\s+add)", r"\g<1>7\2"),
        (r"ld\s+\(hl\),a(\n\s+ld\s+l,1)", r"ld (hl),b\1"),
        (r"(ld\s+l,)1", r"\g<1>2"),
        (r"(ld\s+l,)0", r"\g<1>1"),
    ),
}
XFS_MUTANTS = (
    (r"(cp\s+)0x20", r"\g<1>0x21"),
    (r"(cp\s+)0x20", r"\g<1>0x1f"),
    (r"(cp\s+)0x7f", r"\g<1>0x7e"),
    (r"(cp\s+)0x2f", r"\g<1>0x2d"),
    (r"(cp\s+)0x5c", r"\g<1>0x5d"),
    (r"(cp\s+)0x3a", r"\g<1>0x3b"),
    (r"(jr\s+)nz(,fev_name_next)", r"\g<1>z\2"),
    (r"(cp\s+e\n\s+jr\s+)z", r"\g<1>nz"),
    (r"ld\s+e,a", r"ld e,b"),
    (r"(djnz\s+fev_name\n\s+cp\s+)0x2e", r"\g<1>0x2d"),
    (r"(jr\s+z,fev_fail\n\s+ld\s+a,)d", r"\g<1>e"),
)


def pack(
    ent: bytes, out: bytes, flags: int = 0, tail_len: int = 0, tail_byte: int = 0x58
) -> bytes:
    assert len(ent) == ENT and len(out) == OUT
    return ent + out + bytes((flags, tail_len, tail_byte))


def memory(case: bytes) -> bytes:
    """ent_buf and its tail as the harness leaves them."""
    ent, tail_len, tail_byte = case[:ENT], case[ENT + OUT + 1], case[ENT + OUT + 2]
    return ent + bytes((tail_byte,)) * tail_len + b"\0"


def model_stj(case: bytes) -> tuple[int, bytes, set[str]]:
    """The C fileui_entry_stj, recording the branch it takes."""
    mem, out = memory(case), bytearray(case[ENT : ENT + OUT])
    if mem[0] & 0x10:
        return 0, bytes(out), {"dir"}
    p = mem[1:]
    for n in range(8):
        if not p[n]:
            return 0, bytes(out), {"nul_first" if n == 0 else "nul_cut"}
        out[2 + n] = p[n]
    out[10] = 0
    for index, want in enumerate(b".STJ\0"):
        if p[8 + index] != want:
            return 0, bytes(out), {f"ext{index}"}
    if not p[17] | p[18] | p[19] | p[20]:
        return 0, bytes(out), {"size_zero"}
    seen = {f"size{max(i for i in range(4) if p[17 + i])}"}
    first, second = out[2], out[3]
    if case[ENT + OUT] & 4:
        slot = b"123456789A".find(second) + 1 if first == ord("C") else 0
        return slot, bytes(out), seen | {"cpu_slot" if slot else "cpu_other"}
    if first == 0x30 and 0x31 <= second <= 0x39:
        return second - 0x30, bytes(out), seen | {"slot_units"}
    if first == 0x31 and second == 0x30:
        return 10, bytes(out), seen | {"slot_ten"}
    return 0, bytes(out), seen | {"slot_other"}


def model_review(case: bytes, xfs: bool = False) -> tuple[int, bytes, set[str]]:
    """The C fileui_entry_review, recording the branch it takes."""
    mem, out = memory(case), bytearray(case[ENT : ENT + OUT])
    flags = case[ENT + OUT]
    if mem[0] & 0x10:
        return 0, bytes(out), {"dir"}
    length = mem[1:].index(0)
    n = (length - 4) & 0xFF
    seen = {"strlen_wrap"} if length > 255 else set()
    if (n - 1) & 0xFF >= 8:
        return 0, bytes(out), seen | {"len_short" if length < 5 else "len_long"}
    q = 1 + n
    if mem[q] != 0x2E:
        return 0, bytes(out), seen | {"no_dot"}
    if not mem[q + 9] | mem[q + 10] | mem[q + 11] | mem[q + 12]:
        return 0, bytes(out), seen | {"size_zero"}
    ext = mem[q + 1 : q + 4]
    if bytes(c | 0x20 for c in ext) == b"pgn" and not flags & 2:
        kind = 0x50
        seen.add("pgn_full" if n == 8 else "pgn")
    elif bytes(c | 0x20 for c in ext) == b"pgn":
        return 0, bytes(out), seen | {"pgn_hidden"}
    elif ext != b"STJ":
        return 0, bytes(out), seen | {"other_ext"}
    elif n != 8:
        return 0, bytes(out), seen | {"stj_short"}
    elif mem[1:3] not in SLOT_OK and not (mem[1] == 67 and mem[2] in b"123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        return 0, bytes(out), seen | {"stj_bad_slot"}
    elif flags & 1:
        return 0, bytes(out), seen | {"stj_hidden"}
    else:
        kind = 0
        seen.add("stj_ten" if mem[1:3] == b"10" else "stj_units")
    if xfs:
        name = mem[1 : 1 + n]
        if any(c < 0x20 or c in b"\x7f/\\:" for c in name):
            return 0, bytes(out), seen | {"xfs_char"}
        if b".." in name:
            return 0, bytes(out), seen | {"xfs_dots"}
        if name.endswith(b"."):
            return 0, bytes(out), seen | {"xfs_final_dot"}
    out[2 : 2 + n] = mem[1 : 1 + n]
    out[2 + n] = 0
    out[10] = kind
    return 1, bytes(out), seen


BRANCHES = {
    "fileui_entry_stj": {
        "dir",
        "nul_first",
        "nul_cut",
        *(f"ext{i}" for i in range(5)),
        "size_zero",
        *(f"size{i}" for i in range(4)),
        "cpu_slot", "cpu_other",
        "slot_units",
        "slot_ten",
        "slot_other",
    },
    "fileui_entry_review": {
        "dir",
        "len_short",
        "len_long",
        "strlen_wrap",
        "no_dot",
        "size_zero",
        "pgn",
        "pgn_full",
        "pgn_hidden",
        "other_ext",
        "stj_short",
        "stj_bad_slot",
        "stj_hidden",
        "stj_units",
        "stj_ten",
    },
}
MODELS = {"fileui_entry_stj": model_stj, "fileui_entry_review": model_review}


def noise(rng: random.Random, size: int) -> bytearray:
    return bytearray(rng.randrange(256) for _ in range(size))


def attr(rng: random.Random) -> int:
    return rng.choice((0, 0x20, 0x01, 0x08, 0xEF, rng.randrange(256) & 0xEF))


def size_bytes(rng: random.Random) -> bytes:
    size = noise(rng, 4)
    if not any(size):
        size[rng.randrange(4)] = rng.randrange(1, 256)
    return bytes(size)


def stj_case(
    rng: random.Random,
    slot: bytes | None = None,
    ext: bytes = b".STJ\0",
    size: bytes | None = None,
    attr_byte: int | None = None,
    nul: int | None = None,
) -> bytes:
    ent = noise(rng, ENT)
    ent[0] = attr(rng) if attr_byte is None else attr_byte
    slot = rng.choice(SLOT_OK) if slot is None else slot
    ent[1:9] = slot + bytes(rng.choice(STAMP) for _ in range(6))
    if nul is not None:
        ent[1 + nul] = 0
    ent[9:14] = ext
    ent[18:22] = size_bytes(rng) if size is None else size
    return pack(bytes(ent), bytes(noise(rng, OUT)), rng.randrange(256))


def stj_directed(rng: random.Random) -> list[bytes]:
    cases = []
    for attr_byte in (0x10, 0x30, 0xFF, 0x08, 0x00, 0xEF):
        cases.append(stj_case(rng, attr_byte=attr_byte))
    for nul in range(8):
        for _ in range(2):
            cases.append(stj_case(rng, nul=nul))
    for index, want in enumerate(b".STJ\0"):
        for bad in (want ^ 0x20, want + 1, want - 1, rng.randrange(256)):
            if bad & 0xFF == want:
                continue
            ext = bytearray(b".STJ\0")
            ext[index] = bad & 0xFF
            cases.append(stj_case(rng, ext=bytes(ext)))
    for _ in range(3):
        cases.append(stj_case(rng, size=bytes(4)))
    for index in range(4):
        for value in (1, 0x80, rng.randrange(1, 256)):
            size = bytearray(4)
            size[index] = value
            case = bytearray(stj_case(rng, size=bytes(size)))
            case[17] = 0  # p[16], read by a size window shifted down
            cases.append(bytes(case))
    for slot in SLOT_OK + SLOT_BAD + (b"C1", b"C9", b"CA", b"CB", b"C0", b"C:"):
        for mode in (0, 4):
            case = bytearray(stj_case(rng, slot=slot))
            case[ENT + OUT] = mode
            cases.append(bytes(case))
    return cases


def stj_random(rng: random.Random) -> bytes:
    roll = rng.randrange(8)
    if roll == 0:
        return pack(bytes(noise(rng, ENT)), bytes(noise(rng, OUT)))
    slot = rng.choice(SLOT_OK + SLOT_BAD + (bytes(noise(rng, 2)),))
    nul = rng.randrange(8) if roll == 1 else None
    ext = bytearray(b".STJ\0")
    if roll == 2:
        ext[rng.randrange(5)] = rng.randrange(256)
    size = bytes(4) if roll == 3 else None
    return stj_case(rng, slot=slot, ext=bytes(ext), size=size, nul=nul)


def review_case(
    rng: random.Random,
    name: bytes,
    size: bytes | None = None,
    flags: int | None = None,
    attr_byte: int | None = None,
    after: bytes | None = None,
) -> bytes:
    """name is the ASCIIZ text after the attribute byte, without its NUL."""
    assert len(name) <= 20
    ent = noise(rng, ENT)
    ent[0] = attr(rng) if attr_byte is None else attr_byte
    ent[1 : 1 + len(name)] = name
    end = 1 + len(name)
    ent[end] = 0
    ent[end + 5 : end + 9] = size_bytes(rng) if size is None else size
    if after is not None:
        ent[end + 9 : end + 9 + len(after)] = after
    if flags is None:
        flags = rng.choice((0, 0, 1, 2, 3, 0xFC, 0xFF, rng.randrange(256)))
    return pack(bytes(ent), bytes(noise(rng, OUT)), flags)


def base(rng: random.Random, length: int) -> bytes:
    return bytes(rng.choice(BASE_CHARS) for _ in range(length))


def save_name(rng: random.Random, slot: bytes | None = None) -> bytes:
    slot = rng.choice(SLOT_OK) if slot is None else slot
    return slot + bytes(rng.choice(STAMP) for _ in range(6))


PGN_EXTS = (b"PGN", b"pgn", b"PgN", b"pGn")
OTHER_EXTS = (
    b"PGM",
    b"PHN",
    b"OGN",
    b"QGN",
    b"PGO",
    b"stj",
    b"sTJ",
    b"STj",
    b"STK",
    b"SUJ",
    b"RTJ",
    b"TXT",
)


def review_directed(rng: random.Random) -> list[bytes]:
    cases = []
    for attr_byte in (0x10, 0x30, 0xFF, 0x08, 0x00):
        cases.append(
            review_case(rng, save_name(rng) + b".STJ", attr_byte=attr_byte, flags=0)
        )
        cases.append(review_case(rng, b"GAME.PGN", attr_byte=attr_byte, flags=0))
    # strlen 0..4 (n wraps) and 13 and up.
    for name in (b"", b"A", b"PG", b"PGN", b".PGN", b"XPGN"):
        cases.append(review_case(rng, name, flags=0))
    for length in (9, 10, 12, 16):
        cases.append(review_case(rng, base(rng, length) + b".PGN", flags=0))
    # Every base length with every PGN spelling and the LIST flags.
    for length in range(1, 9):
        for ext in PGN_EXTS:
            for flags in (0, 1, 2, 3):
                cases.append(
                    review_case(rng, base(rng, length) + b"." + ext, flags=flags)
                )
    for name in (b"A.B.PGN", b"..PGN", b"A..PGN", b"12345678.pgn", b"\x90!'~1.PGN"):
        cases.append(review_case(rng, name, flags=0))
    # Characters a path cannot hold, with their neighbours, and dots.
    for char in b"\x01\x1f\x20\x21\x7e\x7f\x80-/0;:9[\\]":
        for name in (b"%c", b"%cAB", b"A%cB", b"AB%c"):
            cases.append(review_case(rng, name % char + b".PGN", flags=0))
    for name in (b"A..B.PGN", b"A.B.C.PGN", b"AB..PGN", b".A.PGN", b"01:.....STJ"):
        cases.append(review_case(rng, name, flags=0))
    for stamp in (b"AAAAA:", b"AAAAA.", b"A..AAA", b"/AAAAA"):
        cases.append(review_case(rng, b"01" + stamp + b".STJ", flags=0))
    # No dot before the extension.
    for name in (b"GAMEXPGN", b"ABPGN.", b"A/PGN", save_name(rng) + b"XSTJ"):
        cases.append(review_case(rng, name, flags=0))
    # Size: zero, or one nonzero byte with zeros after it.
    for name in (b"GAME.PGN", save_name(rng) + b".STJ"):
        cases.append(review_case(rng, name, size=bytes(4), flags=0))
        for index in range(4):
            for value in (1, 0x80):
                size = bytearray(4)
                size[index] = value
                cases.append(
                    review_case(rng, name, size=bytes(size), flags=0, after=bytes(4))
                )
    # Extensions that are neither.
    for ext in OTHER_EXTS:
        cases.append(review_case(rng, save_name(rng) + b"." + ext, flags=0))
        for length in range(1, 8):
            cases.append(review_case(rng, base(rng, length) + b"." + ext, flags=0))
            # A slot prefix, so only the extension and n reject it.
            cases.append(
                review_case(rng, save_name(rng)[:length] + b"." + ext, flags=0)
            )
    # STJ: base lengths, slots and flags.
    for length in (1, 2, 7):
        cases.append(review_case(rng, save_name(rng)[:length] + b".STJ", flags=0))
    for slot in SLOT_OK + SLOT_BAD + (b"C0", b"C1", b"C9", b"C:", b"CA", b"CZ", b"C["):
        for flags in (0, 1, 2, 3):
            cases.append(review_case(rng, save_name(rng, slot) + b".STJ", flags=flags))
    # strlen 256 and up: no NUL in the entry, the tail ends the name.
    for n in range(1, 9):
        for ext, slot in (
            (b"PGN", None),
            (b"STJ", b"01"),
            (b"STJ", b"10"),
            (b"pgn", None),
        ):
            ent = bytearray(rng.randrange(1, 256) for _ in range(ENT))
            ent[0] = attr(rng)
            if slot is not None:
                ent[1:3] = slot
            ent[1 + n] = 0x2E
            ent[2 + n : 5 + n] = ext
            tail_len = (n + 4 - (ENT - 1)) % 256  # strlen = 256 + n + 4
            for flags in (0, 2):
                cases.append(
                    pack(
                        bytes(ent),
                        bytes(noise(rng, OUT)),
                        flags,
                        tail_len,
                        rng.randrange(1, 256),
                    )
                )
    return cases


def review_random(rng: random.Random) -> bytes:
    roll = rng.randrange(6)
    if roll == 0:
        ent = noise(rng, ENT)
        return pack(bytes(ent), bytes(noise(rng, OUT)), rng.randrange(256))
    if roll in (1, 2):
        name = save_name(rng, rng.choice(SLOT_OK + SLOT_BAD)) + b".STJ"
    elif roll == 3:
        name = (
            base(rng, rng.randrange(0, 11)) + b"." + rng.choice(PGN_EXTS + OTHER_EXTS)
        )
    else:
        name = base(rng, rng.randrange(0, 13)) + b"." + rng.choice(PGN_EXTS)
    size = bytes(4) if rng.randrange(8) == 0 else None
    return review_case(rng, name[:20], size=size)


GENERATORS = {
    "fileui_entry_stj": (stj_directed, stj_random),
    "fileui_entry_review": (review_directed, review_random),
}


def cases(function: str) -> tuple[list[bytes], int]:
    rng = random.Random(SEED ^ len(function))
    directed, extra = GENERATORS[function]
    out = directed(rng)
    probe = len(out)
    while len(out) % BATCH or len(out) < 1200:
        out.append(extra(rng))
    return out, probe


def function_text(function: str, defines: tuple[str, ...], tmp: Path, tag: str) -> str:
    """The function as the production overlay compile emits it, with the
    lines its assembly-time conditions drop on this target removed."""
    module = compile_module(SOURCE, tmp / f"fileui_{tag}.asm", defines)
    label = f"_{function}:\n"
    assert module.count(label) == 1, f"SDCC did not emit {function}"
    body = module.split(label, 1)[1]
    for end in ("\n;\t---------------------------------", "\n\tSECTION IGNORE"):
        body = body.split(end, 1)[0]
    xfs = "-DNETCHESSZX_SPECTRANEXT" in defines
    body = re.sub(
        r"(?ms)^IF\s+[01]\s*$\n(.*?)^ENDIF\s*$\n", r"\1" if xfs else "", body
    )
    return "\n".join(
        line
        for line in (label + body).splitlines()
        if not line.lstrip()
        .upper()
        .startswith((";", "EXTERN ", "GLOBAL ", "PUBLIC ", "SECTION "))
    )


def build(tmp: Path, name: str, function: str, text: str) -> Vector:
    equ = (
        f"CASE EQU {CASE}\nENT EQU {ENT}\nOUT EQU {OUT}\nTAIL EQU {TAIL}\n"
        f"STACK_TOP EQU 0x{STACK_TOP:04x}\nFUNC EQU _{function}\n"
    )
    source = (
        equ
        + HARNESS
        + "fn_start:\n"
        + text
        + "\nfn_end:\n"
        + helpers()
        + f"\ncase_data: defs {BATCH * CASE}\nresult_data: defs {BATCH * RECORD}\n"
    )
    vector = Vector(tmp, name, source, ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    assert vector.address("c_end") - vector.address("c_rec") == CASE
    assert vector.address("tail_buf") == vector.address("ent_buf") + ENT
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=400_000_000)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


ABI = struct.pack("<HHH", 0xFF00, 0x1234, 0x5C3A)
STACK = RECORD - 8


def low(record: bytes) -> int:
    return int.from_bytes(record[STACK : STACK + 2], "little")


def compare(asm: list[bytes], c: list[bytes], where: str) -> None:
    for index, (got, want) in enumerate(zip(asm, c)):
        assert got[:STACK] == want[:STACK], (where, index, got.hex(), want.hex())
        assert got[STACK + 2 :] == want[STACK + 2 :] == ABI, (where, index)
        assert 0xFE00 < low(want) <= low(got), (
            where,
            index,
            hex(low(got)),
            hex(low(want)),
        )


def check_model(function: str, case: bytes, record: bytes, xfs: bool) -> set[str]:
    """The C record against the Python model of the C."""
    result, out, seen = MODELS[function](case, *((True,) if xfs else ()))
    assert record[0] == result, (function, case.hex(), record.hex(), result)
    assert record[5 : 5 + OUT] == out, (function, case.hex(), record.hex(), out.hex())
    assert record[5 + OUT : 5 + OUT + ENT] == case[:ENT], (function, case.hex())
    return seen


# Overlay target defines (as test_c2asm_fileui_row_ovl.py), with the
# Makefile's SDCC allocation budget (MAX_ALLOCS_PER_NODE), which
# OVERLAY_FLAGS leaves out, so the C sizes are the linked ones.
BUDGET = "-Cs--max-allocs-per-node50000"
OVERLAY_TARGETS = (
    ("Classic", (BUDGET, "-DNETCHESSZX_HIGH_SCRATCH")),
    ("Next", (BUDGET, "-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    *((label, (BUDGET, *defines)) for label, _, defines in SPXN_TARGETS),
)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_fileui_entry_") as directory:
        tmp = Path(directory)
        for target, target_defines in OVERLAY_TARGETS:
            for function, overlay, mode in (
                ("fileui_entry_stj", "FILEUI", ()),
                ("fileui_entry_review", "REVIEW_FILES", ("-DFILEUI_REVIEW",)),
            ):
                flags = (*target_defines, *mode)
                tag = f"{target}_{overlay}"
                xfs = target == "SpectraNext" and function == "fileui_entry_review"
                branches = BRANCHES[function] | (
                    {"xfs_char", "xfs_dots", "xfs_final_dot"} if xfs else set()
                )
                asm = function_text(function, flags, tmp, f"asm_{tag}")
                c = function_text(
                    function, (*flags, "-DFILEUI_ENTRY_ASM=0"), tmp, f"c_{tag}"
                )
                prefix = "fes_" if function == "fileui_entry_stj" else "fev_"
                assert f"{prefix}zero:" in asm and "___sdcc_enter_ix" not in asm
                assert "fes_" not in c and "fev_" not in c and "___sdcc_enter_ix" in c
                script, probe = cases(function)
                batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
                asm_vector = build(tmp, f"asm_{tag}", function, asm)
                c_vector = build(tmp, f"c_{tag}", function, c)
                want = [run(c_vector, batch) for batch in batches]
                got = [run(asm_vector, batch) for batch in batches]
                for index in range(len(batches)):
                    compare(got[index], want[index], f"{tag} batch {index}")
                records = [record for chunk in want for record in chunk]
                seen: set[str] = set()
                for case, record in zip(script, records):
                    seen |= check_model(function, case, record, xfs)
                    entry, out = struct.unpack("<HH", record[1:5])
                    assert entry == c_vector.address("ent_buf"), (tag, hex(entry))
                    assert out == c_vector.address("out_buf") + 2, (tag, hex(out))
                assert seen == branches, (tag, branches - seen, seen - branches)
                probe_batches = (probe + BATCH - 1) // BATCH
                caught = 0
                mutants = MUTANTS[function] + (XFS_MUTANTS if xfs else ())
                for n, (pattern, repl) in enumerate(mutants):
                    assert len(re.findall(pattern, asm)) == 1, (
                        tag,
                        "mutant pattern",
                        pattern,
                    )
                    mutated = re.sub(pattern, repl, asm)
                    # Built outside the try: a mutant that does not assemble aborts.
                    vector = build(tmp, f"mutant{n}_{tag}", function, mutated)
                    try:
                        for index in range(probe_batches):
                            compare(run(vector, batches[index]), want[index], "mutant")
                    except AssertionError:
                        caught += 1
                        continue
                    raise AssertionError(f"{tag}: mutant {pattern!r} survived")
                asm_size = asm_vector.address("fn_end") - asm_vector.address("fn_start")
                c_size = c_vector.address("fn_end") - c_vector.address("fn_start")
                assert asm_size + 15 <= c_size, (tag, asm_size, c_size)
                c_low = min(low(record) for record in records)
                asm_low = min(low(record) for chunk in got for record in chunk)
                print(
                    f"[OK] {target} {overlay} {function}: ASM = C on {len(script)} cases, "
                    f"{len(branches)} branches, stack no deeper (ASM "
                    f"{STACK_TOP - asm_low} B, C {STACK_TOP - c_low} B), {caught} "
                    f"mutants caught; ASM {asm_size} B, C {c_size} B"
                )


if __name__ == "__main__":
    main()
