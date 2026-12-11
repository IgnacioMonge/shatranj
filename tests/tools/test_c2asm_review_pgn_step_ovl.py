#!/usr/bin/env python3
"""Run review_pgn_step_ovl, the REVIEW_PGN overlay's PGN validation step, on a Z80.

review_pgn_ovl.c is compiled for Classic (with and without the RAM cache that
moves batch_count), Next and SpectraNext twice: with its ASM
review_pgn_step_ovl and with REVIEW_PGN_STEP_ASM=0, the C reference. The
harness and checks are test_c2asm_review_step_ovl.py's: each case seeds the
workspace and the review flags, calls the step once and logs its return,
every external call hashed with its arguments and the workspace at that
call, the workspace hash and the step fields; both logs must match byte for
byte. info_tag, info_keep and the source_impl.h helpers are the module's own
C and run real in both builds. Markers, stack depth, seeded mutants and the
compiled sizes are checked as there.
"""

from __future__ import annotations

import random

from test_c2asm_review_step_ovl import (
    CHAT,
    CHECK,
    DEPTH,
    EOF,
    INPUT_LEN,
    INPUT_POS,
    IO,
    IO_LEN,
    NOTE_PLY,
    NOTES,
    PATH,
    PGN_OP,
    PHASE,
    RECORD_AT,
    RESULT,
    ROOT,
    SNAPSHOT,
    SOURCE_OFFSET,
    TARGETS,
    Case,
    check_target,
    harness,
    late_offsets,
    report,
)

SOURCE = ROOT / "src/spectrum/overlay/review_pgn_ovl.c"
ENTRY = "_review_pgn_step_ovl"
KEYS_SIZE = 1
GLOBALS = """\
_netchesszx_review_flags: DEFB 0
keys: DEFS 1
"""
GLOBALS_SIZE = 2

# spectrum_pgn_state_t at the arena's start (spectrum/study/pgn.h over
# common/chess/pgn.h); the source's contract pins the ones the ASM uses.
P_OFFSET, P_TEXT, P_TAG, P_STATE, P_TAG_ACTIVE = 0, 4, 132, 150, 161
SAN_PROMO, SAN_SUFFIX, ACTION_TO, STATUS = 167, 170, 173, 175
PGN_LINE = 3


def step(rng: random.Random, phase: int, result: int = 1, flags: int = 0) -> Case:
    case = Case(rng.randrange(256), bytes((flags, 0)))
    return case.poke(PHASE, phase).poke(RESULT, result)


def phase0_cases(rng: random.Random) -> list[Case]:
    out = []
    paths = [
        b"/SYS/CONFIG/GAME.PGN\0",
        b"/CFG/game.pgn\0",
        b"G.PgN\0",
        b".pgn\0",
        b"pgn\0",
        b"\0",
        b"A.PGM\0",
        b"A.PGNX\0",
        b"A,PGN\0",
        b"A\x0ePGN\0",
        b"A.0GN\0",
        b"A.PG\x0e\0",
        b"A.P\x07N\0",
        b"A.\x50\x47\x4e\0",
        b"A.STJ\0",
        b"Z" * 38 + b".PGN\0",  # 42 bytes: the longest name
        b"Z" * 39 + b".PGN\0",  # runs into io
    ]
    for path in paths:
        for flags in (0, 0x10, 0xEF, 0xFF):
            case = step(rng, 0, rng.choice((0, 1)), flags)
            out.append(case.poke(PATH, path).poke(CHAT, rng.randrange(256)))
    # No NUL for 256 bytes and more: the C's uint8_t n wraps to the start.
    for path in (b".pgn" + b"Z" * 256 + b"\0", b"Zpgn" + b"Z" * 256 + b"\0"):
        out.append(step(rng, 0, flags=0x10).poke(PATH, path))
    out.append(step(rng, 0).poke(PATH, b"Z" * 43 + b".PGN\0"))
    return out


def phase7_cases(rng: random.Random, batch: int) -> list[Case]:
    out = []
    for count in (0, 1, 2, 3, 4, 5, 16, 17, 18, 20):
        for depth in (0, 1, 953, 954, 955, 956, 0xFFFF, rng.randrange(0x10000)):
            case = step(rng, 7, rng.choice((0, 1, 1, 0x40)))
            out.append(case.poke(batch, count).poke(DEPTH, depth, 2))
    for count in (0, 3):
        out.append(step(rng, 7, 0).poke(batch, count))
    return out


def phase20_cases(rng: random.Random) -> list[Case]:
    out = []
    for pos, length in ((0, 0), (64, 64), (3, 64), (63, 64), (0, 1)):
        for eof in (0, 1, 0x80):
            for tag_active in (0, 1, 0x80):
                case = step(rng, 20, rng.choice((0, 1)))
                case.poke(INPUT_POS, pos).poke(INPUT_LEN, length).poke(EOF, eof)
                case.poke(P_TAG_ACTIVE, tag_active)
                out.append(case.poke(SOURCE_OFFSET, rng.randrange(1 << 32), 4))
    return out


def phase21_cases(rng: random.Random) -> list[Case]:
    out = []
    tags = [
        (b"White\0", b"Carlsen, Magnus\0"),
        (b"Black\0", b"?\0"),
        (b"Event\0", b"-\0"),
        (b"Date\0", b"2024.01.02\0"),
        (b"Round\0", b"-x\0"),
        (b"Duration\0", b"1:02:03\0"),
        (b"Site\0", b"Oslo\0"),
    ]
    for status in (-1, -128, 0, 1, 2, 3, 4, 5, 127):
        for chat in (0, 1, 2, 3, 0xFC):
            for pgn_op in (0, 3):
                for tag_active in (0, 1):
                    tag, text = rng.choice(tags)
                    case = step(rng, 21, rng.choice((0, 1)))
                    case.poke(STATUS, status).poke(CHAT, chat).poke(PGN_OP, pgn_op)
                    case.poke(P_TAG_ACTIVE, tag_active).poke(P_TAG, tag)
                    case.poke(P_TEXT, text).poke(P_STATE, rng.choice((0, 3)))
                    case.poke(P_OFFSET, rng.randrange(1 << 24), 4)
                    depth = rng.randrange(0x8000)
                    case.poke(DEPTH, depth, 2).poke(NOTE_PLY, depth, 2)
                    out.append(case)
    # Notes: the ply order, the offset's top byte, the line flag and the
    # 24-bit offset - 1 (with its borrows).
    for ply_delta in (-1, 0, 1, 0x8000):
        for top in (0, 1, 0x80):
            for state in (PGN_LINE, 0, 2, 4):
                for low in (0, 1, 0x100, 0x10000, 0xFFFFFF, 0x12345):
                    depth = rng.choice((0, 5, 0x7FFE, 0xFFFF))
                    case = step(rng, 21)
                    case.poke(STATUS, 4).poke(CHAT, rng.choice((2, 3, 0x82)))
                    case.poke(PGN_OP, 3).poke(P_TAG_ACTIVE, 0).poke(P_STATE, state)
                    case.poke(P_OFFSET, low | top << 24, 4).poke(DEPTH, depth, 2)
                    case.poke(NOTE_PLY, (depth + ply_delta) & 0xFFFF, 2)
                    out.append(case)
    return out


def phase23_cases(rng: random.Random) -> list[Case]:
    out = []
    for result in (0, 1, 63, 64, 0x80, 0xFF):
        for depth in (0, 32766, 32767, 32768):
            for promo in (0, ord("q"), ord("r"), ord("b"), ord("n"), ord("Q"), 0x80):
                case = step(rng, 23, result)
                case.poke(DEPTH, depth, 2).poke(SAN_PROMO, promo)
                out.append(case.poke(ACTION_TO, rng.choice((0, 3, 63, 0xFF))))
    return out


def phase25_cases(rng: random.Random) -> list[Case]:
    out = []
    for result in (0, 1, 2, 3, 4, 5, 0xFF):
        for suffix in (0, 1, 2, 3, 0xFF):
            for depth in (0, 4, 7, 8, 12, 0x100, 0xFFF8, 0xFFFF):
                case = step(rng, 25, result)
                out.append(case.poke(SAN_SUFFIX, suffix).poke(DEPTH, depth, 2))
    return out


def phase26_cases(rng: random.Random, batch: int) -> list[Case]:
    out = []
    for status in (3, 1, 4, -1):
        for chat in (0, 1, 2, 3, 0xFF):
            for notes in (0, 1, 0x100):
                for count in (0, 1, 4, 18):
                    depth = rng.choice((0, 0, 3, 40, 0xFFFF))
                    case = step(rng, 26, rng.choice((0, 1)))
                    case.poke(STATUS, status).poke(CHAT, chat).poke(NOTES, notes, 2)
                    out.append(case.poke(batch, count).poke(DEPTH, depth, 2))
    return out


def phase28_cases(rng: random.Random) -> list[Case]:
    out = []
    offsets = (
        0,
        0xFFFF,
        0x1FFC0,
        0x7FFFFF7F,
        0x7FFFFFBF,
        0x7FFFFFC0,
        0x7FFFFFFF,
        0x80000000,
        0xFFFFFFBF,
        0xFFFFFFC0,
        0xFFFFFFFF,
    )
    for offset in offsets:
        for io_len in (0, 1, 63, 64, 0xFF):
            for result in (0, 1):
                case = step(rng, 28, result).poke(SOURCE_OFFSET, offset, 4)
                out.append(case.poke(IO_LEN, io_len))
    return out


def cases_for(label: str, defines: tuple[str, ...]) -> list[Case]:
    rng = random.Random(f"review-pgn-step-{label}")
    batch = late_offsets(defines)["batch"]
    out = phase0_cases(rng) + phase7_cases(rng, batch) + phase20_cases(rng)
    out += phase21_cases(rng) + phase23_cases(rng) + phase25_cases(rng)
    out += phase26_cases(rng, batch) + phase28_cases(rng)
    for phase in list(range(0, 34)) + [0x80, 0xE2, 0xFF]:
        for result in (0, 1, 0xFF):
            case = step(rng, phase, result).poke(batch, rng.choice((0, 2)))
            out.append(case.poke(CHECK, rng.randrange(256)))
    for phase in (8, 27, 29, 30, 3):
        for result in (0, 1, 2):
            for value in (0, 1, 0xFFFF, 0x7FFF):
                case = step(rng, phase, result).poke(NOTES, value, 2)
                case.poke(DEPTH, value ^ 0x5A5A, 2).poke(SNAPSHOT, 1)
                out.append(case.poke(batch, rng.randrange(5)))
    phases = (0, 3, 7, 8, 19, 20, 21, 22, 23, 25, 26, 27, 28, 29, 30, 31)
    for _ in range(300):
        case = step(
            rng, rng.choice(phases), rng.choice((0, 1, 2, 3, rng.randrange(256)))
        )
        case.poke(batch, rng.randrange(5)).poke(STATUS, rng.randrange(-3, 6))
        case.poke(CHAT, rng.randrange(256)).poke(DEPTH, rng.randrange(0x10000), 2)
        case.poke(INPUT_POS, rng.randrange(4)).poke(INPUT_LEN, rng.randrange(4))
        case.poke(IO_LEN, rng.randrange(256)).poke(PATH, b"/CFG/X.pgn\0")
        case.poke(RECORD_AT, bytes(rng.randrange(256) for _ in range(15)))
        case.poke(IO, bytes(rng.randrange(256) for _ in range(80)))
        out.append(case)
    return out


# Each replaces the first match in the ASM module; every one must diverge.
MUTANTS: tuple[tuple[str, str, str], ...] = (
    ("phase chain", "\tsub\t11\n", "\tsub\t12\n"),
    ("reset phase", "\tld\thl,0x1304", "\tld\thl,0x1305"),
    ("batch of four", "\tcp\t4\n\tjr\tz,rp_flush", "\tcp\t3\n\tjr\tz,rp_flush"),
    ("955th ply", "\tld\tde,955", "\tld\tde,956"),
    (
        "record slot",
        "\tsbc\thl,de\n\tld\tde,_spectrum_study_ws + 267",
        "\tnop\n\tld\tde,_spectrum_study_ws + 267",
    ),
    ("flush length", "\tadd\ta,a\n\tsub\tb", "\tadd\ta,a\n\tadd\ta,b"),
    ("note line flag", "\tset\t7,h", "\tset\t6,h"),
    ("offset borrow", "\tadc\ta,e", "\tadc\ta,0"),
    ("note ply order", "\tjr\tc,rp_source", "\tjr\tz,rp_source"),
    ("eof flag", "\tcp\t1\n\tsbc\ta,a", "\tcp\t2\n\tsbc\ta,a"),
    ("offset limit", "\tld\tbc,0x40", "\tld\tbc,0x41"),
    ("promotion rook", "\tcp\t0x72", "\tcp\t0x73"),
    ("result bits", "\tand\t63", "\tand\t127"),
    ("stalemate suffix", "\tcp\t3\n\tjp\tz,rp_fail4", "\tcp\t4\n\tjp\tz,rp_fail4"),
    (
        "progress cadence",
        "\tand\t7\n\tjp\tnz,rp_source",
        "\tand\t3\n\tjp\tnz,rp_source",
    ),
    ("feed op", "\tld\thl,0x1500", "\tld\thl,0x1503"),
    ("extension", '\tDEFM\t"pgn"', '\tDEFM\t"pgm"'),
    ("name bound", "\tcp\t39", "\tcp\t40"),
    ("notes flag", "\tset\t1,(hl)", "\tset\t2,(hl)"),
    ("info tag call", "\tcall\tz,_info_tag", "\tcall\tnz,_info_tag"),
    ("notes clear", "\tres\t1,(hl)", "\tres\t0,(hl)"),
    (
        "check result",
        "\tld\ta,(_spectrum_study_ws + 214)",
        "\tld\ta,(_spectrum_study_ws + 213)",
    ),
)


def main() -> None:
    for label, defines, _board_3d, _hz60 in TARGETS:
        result = check_target(
            label,
            SOURCE,
            ENTRY,
            "REVIEW_PGN_STEP_ASM",
            "rp_dispatch",
            defines,
            harness(ENTRY, "", GLOBALS, GLOBALS_SIZE, KEYS_SIZE),
            (),
            cases_for(label, defines),
            MUTANTS if label == "Classic" else (),
        )
        report("REVIEW_PGN step", label, result)


if __name__ == "__main__":
    main()
