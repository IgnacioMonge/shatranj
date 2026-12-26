#!/usr/bin/env python3
"""Run netchesszx_pgn_tag_feed (src/common/chess/pgn_tags.c, PGN_TAG overlay)
as the hand-written Z80 (tag_end folded in) and as its C
(PGN_TAG_FEED_ASM=0), on Classic and Next, compiled with the production
overlay flags and linked as the whole module.

Each case seeds a parser (fresh after '[', mid-tag, sticky error, finished,
inactive, unknown state, 32-bit offset carries, header results) with guard
bytes on both sides, then feeds a whole byte stream: real PGN headers,
escapes, every whitespace, control and high bytes, over-long names and
values, FEN/SetUp/Variant/Result tags and malformed tags. Between tags the
harness plays the lexer: '[' re-arms the tag as pgn.c does and whitespace is
skipped. After every byte both builds must return the same L, leave the same
guarded parser bytes and make the same spectrum_streq calls (a by address,
b by content, since the literals move) in the same order; the ASM may not
reach deeper into the stack than the C, at each streq call or overall. The
C log must also match a Python model of the C, which names the branches,
and seeded mutants of the ASM must fail."""

from __future__ import annotations

import random
import tempfile
from pathlib import Path

from c2asm_calls import measure_ticks
from c2asm_vectors import Vector, compile_module
from test_c2asm_pgn_lex_ovl import (
    FEED_START,
    FEED_STEP,
    GUARD,
    OFF,
    OVERLAY_TARGETS,
    REGION,
    SPACE,
    WORDS,
    ParserModel,
    code_lines,
    deepest_feed,
    link,
    random_offset,
    run_both,
)
from asm_harness import ROOT

SOURCE = ROOT / "src/common/chess/pgn_tags.c"
FUNCTION = "netchesszx_pgn_tag_feed"
SEED = 0x7A6F
SYNTAX, LIMIT, UNSUPPORTED, RESULT = 0xFE, 0xFD, 0xFC, 0xFB

HARNESS = f"""{FEED_START}
    jr nz,feed
    ld a,c
    cp 0x5b
    jr z,rearm
    cp 32
    jr z,skip
    cp 9
    jr z,skip
    cp 10
    jr z,skip
    cp 13
    jr nz,feed
skip:
    ld a,0xfb
    call log_a
    jp step_done
rearm:
    ld a,0xfc
    call log_a
    xor a
    ld (PARSER + 149),a
    ld a,5
    ld (PARSER + 150),a
    ld a,1
    ld (PARSER + 161),a
    jp log_diff
{FEED_STEP}"""

# One call, timed by z88dk-ticks between measure_call and measure_done.
TICKS_HARNESS = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,t_state
    ld de,region
    ld bc,REGION
    ldir
    ld a,(t_byte)
    push af
    inc sp
    ld hl,PARSER
    push hl
measure_call:
    call FUNC
measure_done:
    pop hl
    inc sp
    xor a
    ld (test_result),a
test_done:
    jp test_done
_spectrum_streq:
    jp real_streq
region: defs REGION
t_state: defs REGION
t_byte: defb 0
test_result: defb 255
"""


def module_text(defines: tuple[str, ...], tmp: Path, tag: str) -> str:
    """The module from its first function to its end, sections dropped, so
    the rodata strings stay in the measured range."""
    module = compile_module(SOURCE, tmp / f"pgn_tags_{tag}.asm", defines)
    return code_lines(module)


def function_text(module: str) -> str:
    body = module.split(f"_{FUNCTION}:\n", 1)[1]
    return body.split("\n_netchesszx_pgn_init:", 1)[0]


def build(tmp: Path, name: str, module: str, harness: str = HARNESS) -> Vector:
    return link(tmp, name, FUNCTION, module, harness)


# --- The C, as a Python model ----------------------------------------------


def alnum(byte: int) -> bool:
    return (
        0x41 <= byte <= 0x5A or 0x61 <= byte <= 0x7A or 0x30 <= byte <= 0x39
    ) or byte == 0x5F


class Model(ParserModel):
    """netchesszx_pgn_tag_feed on the guarded region; parser is the Z80
    address of the parser (for the streq a pointers)."""

    def append(self, byte: int) -> int:
        n = self.get("len")
        if n == 127:
            self.seen.add("append_limit")
            return self.fail(LIMIT)
        self.mem[self.at("text") + n] = byte
        self.put("len", n + 1)
        self.mem[self.at("text") + n + 1] = 0
        return 0

    def open_value(self) -> int:
        self.put("len", 0)
        self.mem[self.at("text")] = 0
        self.put("state", 7)
        return 0

    def tag_end(self) -> int:
        if self.same("tag", b"FEN"):
            self.seen.add("fen")
            return self.fail(UNSUPPORTED)
        if self.same("tag", b"SetUp"):
            if not self.same("text", b"0"):
                self.seen.add("setup_bad")
                return self.fail(UNSUPPORTED)
            self.seen.add("setup_ok")
        if self.same("tag", b"Variant"):
            if self.same("text", b"Standard"):
                self.seen.add("variant_standard")
            elif self.same("text", b"Chess"):
                self.seen.add("variant_chess")
            else:
                self.seen.add("variant_bad")
                return self.fail(UNSUPPORTED)
        if self.same("tag", b"Result"):
            value = 0
            for index, word in enumerate(WORDS):
                if self.same("text", word):
                    value = index + 1
                    break
            header = self.get("header")
            if value == 0:
                self.seen.add("result_bad")
                return self.fail(RESULT)
            if header and header != value:
                self.seen.add("result_conflict")
                return self.fail(RESULT)
            self.seen.add(f"result_w{value}")
            self.seen.add("result_same" if header else "result_set")
            self.put("header", value)
        self.seen.add("tag_done")
        self.put("len", 0)
        self.put("state", 0)
        self.put("active", 0)
        return 0

    def feed(self, byte: int) -> tuple[int, list, set[str]]:
        self.calls, self.seen = [], set()
        return self._feed(byte) & 0xFF, self.calls, self.seen

    def _feed(self, byte: int) -> int:
        if self.get("error"):
            self.seen.add("sticky")
            return self.get("error")
        if not self.get("active"):
            self.seen.add("inactive")
            return self.fail(SYNTAX)
        if self.get("finished"):
            self.seen.add("finished")
            return self.fail(SYNTAX)
        wrapped = 0
        while wrapped < 4:
            self.mem[GUARD + wrapped] = (self.mem[GUARD + wrapped] + 1) & 0xFF
            if self.mem[GUARD + wrapped]:
                break
            wrapped += 1
        self.seen.add(f"carry{wrapped}")
        self.put("line", byte in (10, 13))
        if byte in (10, 13):
            self.seen.add("eol")
        if byte == 0 or (byte < 32 and byte not in SPACE) or byte == 127:
            self.seen.add("control")
            return self.fail(SYNTAX)
        state = self.get("state")
        if state == 5:
            tag_len = self.get("tag_len")
            if alnum(byte):
                if tag_len == 15:
                    self.seen.add("name_trunc")
                    return 0
                self.seen.add("name_char")
                self.mem[self.at("tag") + tag_len] = byte
                self.put("tag_len", tag_len + 1)
                self.mem[self.at("tag") + tag_len + 1] = 0
            elif byte == 0x22 and tag_len:
                self.seen.add("name_open")
                self.open_value()
            elif byte in SPACE:
                self.seen.add("name_space" if tag_len else "name_lead_space")
                if tag_len:
                    self.put("state", 6)
            else:
                self.seen.add("name_quote_empty" if byte == 0x22 else "name_bad")
                return self.fail(SYNTAX)
            return 0
        if state == 6:
            if byte == 0x22:
                self.seen.add("space_open")
                return self.open_value()
            if byte not in SPACE:
                self.seen.add("space_bad")
                return self.fail(SYNTAX)
            self.seen.add("space_skip")
            return 0
        if state == 8:
            if byte not in (0x22, 0x5C):
                self.seen.add("escape_bad")
                return self.fail(SYNTAX)
            self.seen.add("escape_quote" if byte == 0x22 else "escape_backslash")
            self.put("state", 7)
            return self.append(byte)
        if state == 7:
            if byte in (9, 10, 13):
                self.seen.add("value_ctl")
                return self.fail(SYNTAX)
            if byte == 0x5C:
                self.seen.add("value_escape")
                self.put("state", 8)
            elif byte == 0x22:
                self.seen.add("value_close")
                self.put("state", 9)
            else:
                self.seen.add("value_char" if byte < 0x80 else "value_high")
                return self.append(byte)
            return 0
        if state == 9:
            if byte == 0x5D:
                return self.tag_end()
            if byte in SPACE:
                self.seen.add("end_space")
                return 0
            self.seen.add("end_bad")
            return self.fail(SYNTAX)
        self.seen.add("state_other")
        return self.fail(SYNTAX)


BRANCHES = {
    "sticky",
    "inactive",
    "finished",
    *(f"carry{i}" for i in range(5)),
    "eol",
    "control",
    "name_char",
    "name_trunc",
    "name_open",
    "name_space",
    "name_lead_space",
    "name_quote_empty",
    "name_bad",
    "space_open",
    "space_skip",
    "space_bad",
    "escape_bad",
    "escape_quote",
    "escape_backslash",
    "append_limit",
    "value_ctl",
    "value_escape",
    "value_close",
    "value_char",
    "value_high",
    "end_space",
    "end_bad",
    "state_other",
    "fen",
    "setup_bad",
    "setup_ok",
    "variant_standard",
    "variant_chess",
    "variant_bad",
    "result_bad",
    "result_conflict",
    *(f"result_w{i}" for i in range(1, 5)),
    "result_set",
    "result_same",
    "tag_done",
    "rearm",
    "skip",
}


# --- Cases -------------------------------------------------------------------

FISCHER = (
    b'Event "F/S Return Match"]\n[Site "Belgrade, Serbia JUG"]\n'
    b'[Date "1992.11.04"]\n[Round "29"]\n[White "Fischer, Robert J."]\n'
    b'[Black "Spassky, Boris V."]\n[Result "1/2-1/2"]\n'
)
LICHESS = (
    b'Event "Rated Blitz game"]\r\n[Site "https://lichess.org/AbCd1234"]\r\n'
    b'[Date "2024.01.01"]\r\n[White "player_1"]\r\n[Black "Player2"]\r\n'
    b'[Result "0-1"]\r\n[UTCDate "2024.01.01"]\r\n[UTCTime "12:34:56"]\r\n'
    b'[WhiteElo "1500"]\r\n[BlackElo "1600"]\r\n[WhiteRatingDiff "-5"]\r\n'
    b'[Variant "Standard"]\r\n[TimeControl "300+0"]\r\n[ECO "C20"]\r\n'
    b'[Opening "King\'s Pawn Game"]\r\n[Termination "Normal"]\r\n'
)
HEADERS = (
    FISCHER,
    LICHESS,
    b'Event "x"]\n[SetUp "0"]\n[Variant "Chess"]\n[Result "*"]\n',
    b'Result "1-0"]\n[Result "1-0"]\n[Event "again"]\n',
    b'Result "1-0"] [Result "0-1"]',
    b'Annotator "He said \\"hi\\" \\\\o/"]\n[Event "\\\\"]',
    b'Event\t"tabs"\t]\t[Site   "spaces"   ]',
    b'Event\r\n"x"\r\n]\r\n',
    b'Event "\x80\xa0\xff high"]\n',
    b'FEN "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"]',
    b'SetUp "1"]\n[FEN "8/8/8/8/8/8/8/8 w - - 0 1"]',
    b'Variant "Chess960"]',
    b'Variant "standard"]',
    b'Variant ""]',
    b'Result "2-0"]',
    b'Result ""]',
    b'Result "1-0 "]',
    b'Result "1/2"]',
    b'FENX "x"]\n[SetUpX "1"]\n[XResult "?"]\n[Variants "x"]',
    b'Fen "x"]\n[setup "1"]\n[result "x"]\n[variant "x"]',
)
MALFORMED = (
    b' Event "x"]',
    b'""]',
    b'Ev-ent "x"]',
    b"Event x]",
    b'Event "x"y]',
    b'Event "x" "y"]',
    b'Event "a\\x"]',
    b'Event "a\nb"]',
    b'Event "a\rb"]',
    b'Event "a\tb"]',
    b'Event "a\x01"]',
    b'Event "a\x7f"]',
    b'Event "a\x00"]',
    b"Ev\x1fent",
    b'Event "x"]garbage',
    b'Event "x"]] [',
    b"Ev\xc1nt",
    b"Event[",
    b"Event]",
    b'Event "x"\x0b]',
    b'ABCDEFGHIJKLMNO "fifteen"]',
    b'ABCDEFGHIJKLMNOP "sixteen"]',
    b'a_1Z9z "x"]',
    b'Event "' + b"v" * 126 + b'"]',
    b'Event "' + b"v" * 127 + b'"]',
    b'Event "' + b"v" * 128 + b'"]',
    b'Event "' + b"v" * 126 + b'\\""]',
    b'Event "' + b"v" * 127 + b'\\""]',
    b"@`[{/:",
)
ALPHABET = (
    b'AZaz09_ "\\[]\t\r\n\x00\x01\x08\x0b\x0c\x0e\x1f!#-./:;<>?@`{|}~\x7f'
    b"\x80\xc1\xdb\xe1\xfa\xff"
)
TAGS = (
    b"FEN",
    b"SetUp",
    b"Variant",
    b"Result",
    b"Event",
    b"White",
    b"Fe",
    b"Se",
    b"Var",
    b"Resul",
    b"Results",
)
VALUES = (
    b"0",
    b"1",
    b"",
    b"Standard",
    b"Chess",
    b"Chess960",
    b"1-0",
    b"0-1",
    b"1/2-1/2",
    b"*",
    b"**",
    b"1-",
    b"x",
)


def fresh(rng: random.Random) -> bytearray:
    """A parser just after '[' (pgn.c), with garbage where the C may read."""
    mem = bytearray(rng.randrange(256) for _ in range(REGION))
    p = GUARD
    offset = random_offset(rng)
    mem[p : p + 4] = offset.to_bytes(4, "little")
    residue = rng.choice(TAGS) + b"\0"
    mem[p + OFF["tag"] : p + OFF["tag"] + len(residue)] = residue
    mem[p + OFF["len"]] = rng.randrange(128)
    mem[p + OFF["tag_len"]] = 0
    mem[p + OFF["state"]] = 5
    mem[p + OFF["line"]] = rng.randrange(2)
    mem[p + OFF["header"]] = rng.choice((0, 0, 0, 1, 2, 3, 4))
    for field in range(OFF["header"] + 1, OFF["finished"]):
        mem[p + field] = rng.choice((0, 1, rng.randrange(256)))
    mem[p + OFF["finished"]] = 0
    mem[p + OFF["active"]] = 1
    mem[p + OFF["error"]] = 0
    return mem


def put(mem: bytearray, field: str, value: bytes | int) -> None:
    start = GUARD + OFF[field]
    if isinstance(value, int):
        mem[start] = value
    else:
        mem[start : start + len(value)] = value


def mid(rng: random.Random, state: int, tag: bytes, text: bytes) -> bytearray:
    """A parser inside a tag: name, value so far, state."""
    mem = fresh(rng)
    put(mem, "tag", tag + b"\0")
    put(mem, "tag_len", len(tag))
    put(mem, "text", text + b"\0")
    put(mem, "len", len(text))
    put(mem, "state", state)
    return mem


def random_stream(rng: random.Random) -> bytes:
    roll = rng.randrange(4)
    if roll == 0:
        return bytes(rng.choice(ALPHABET) for _ in range(rng.randrange(1, 40)))
    tag = rng.choice(TAGS)
    value = rng.choice(VALUES)
    if roll == 1:
        value = bytes(rng.choice(b'ab\\"\x80 ') for _ in range(rng.randrange(8)))
    gap = rng.choice((b" ", b"", b"\t", b"\r\n", b"  "))
    tail = rng.choice((b"]", b" ]", b"]\n[", b"]x", b'] [Result "*"]'))
    stream = tag + gap + b'"' + value + b'"' + tail
    if roll == 3:
        cut = bytearray(stream)
        cut[rng.randrange(len(cut))] = rng.choice(ALPHABET)
        stream = bytes(cut)
    return stream


def directed(rng: random.Random) -> list[tuple[bytes, bytes]]:
    cases: list[tuple[bytes, bytes]] = []

    def add(mem: bytearray, stream: bytes) -> None:
        cases.append((bytes(mem), stream))

    for header in HEADERS + MALFORMED:
        for _ in range(2):
            add(fresh(rng), header)
    # Sticky errors, finished, inactive, unknown states.
    for error in (0x01, 0x7F, 0x80, 0xFB, 0xFE, 0xFF):
        mem = fresh(rng)
        put(mem, "error", error)
        add(mem, b'Event "x"]\n[')
    for finished in (1, 0x80, 0xFF):
        mem = fresh(rng)
        put(mem, "finished", finished)
        add(mem, b"E[")
    for active in (0,):
        mem = fresh(rng)
        put(mem, "active", active)
        add(mem, b'x \t\r\n[Event "x"]Z')
    for state in (0, 1, 2, 3, 4, 10, 0x80, 0xFF):
        mem = fresh(rng)
        put(mem, "state", state)
        add(mem, b"E ")
    # Offset carries through every byte.
    for offset in (0xFF, 0xFFFF, 0xFFFFFF, 0xFFFFFFFF, 0xFFFFFFFE, 0x12FFFFFF):
        mem = fresh(rng)
        put(mem, "text", b"")
        mem[GUARD : GUARD + 4] = offset.to_bytes(4, "little")
        add(mem, b"Ev")
    # Every byte in every tag state.
    for byte in range(256):
        add(fresh(rng), bytes((byte,)))
        add(mid(rng, 5, b"Event", b""), bytes((byte,)))
        add(mid(rng, 6, b"Event", b""), bytes((byte,)))
        add(mid(rng, 7, b"Event", b"ab"), bytes((byte,)))
        add(mid(rng, 8, b"Event", b"ab"), bytes((byte,)))
        add(mid(rng, 9, b"Event", b"ab"), bytes((byte,)))
    # Name and value limits from the edge.
    for tag_len in (13, 14, 15):
        add(mid(rng, 5, b"N" * tag_len, b""), b'ab "x"]')
    for length in (125, 126, 127):
        add(mid(rng, 7, b"Event", b"w" * length), b'xy"]')
        add(mid(rng, 8, b"Event", b"w" * length), b'"\\"]')
    # Every special tag against every value and header result.
    for tag in TAGS:
        for value in VALUES:
            for header in (0, 1, 2, 3, 4):
                mem = mid(rng, 9, tag, value)
                put(mem, "header", header)
                add(mem, b" ]")
    return cases


def all_cases() -> tuple[list[tuple[bytes, bytes]], int]:
    rng = random.Random(SEED)
    cases = directed(rng)
    probe = len(cases)
    while len(cases) < probe + 1200:
        roll = rng.randrange(5)
        if roll == 0:
            mem = mid(
                rng,
                rng.choice((5, 6, 7, 8, 9)),
                rng.choice(TAGS),
                rng.choice(VALUES),
            )
        else:
            mem = fresh(rng)
            if roll == 1:
                put(mem, "header", rng.randrange(256))
        stream = b"".join(random_stream(rng) for _ in range(rng.randrange(1, 4)))
        cases.append((bytes(mem), stream))
    assert all(0 < len(stream) < 0x10000 for _, stream in cases)
    return cases, probe


# --- Running and comparing ---------------------------------------------------


def expect(case: tuple[bytes, bytes], parser: int) -> list[tuple]:
    """The steps the C must log, from the model: (kind, calls, ret, diffs)."""
    mem = bytearray(case[0])
    model = Model(mem, parser)
    steps = []
    for byte in case[1]:
        before = bytes(mem)
        if (
            not model.get("error")
            and not model.get("active")
            and (byte == 0x5B or byte in SPACE)
        ):
            if byte in SPACE:
                steps.append(("skip", [], None, [], {"skip"}))
                continue
            model.put("tag_len", 0)
            model.put("state", 5)
            model.put("active", 1)
            kind, calls, ret, seen = "played", [], None, {"rearm"}
        else:
            ret, calls, seen = model.feed(byte)
            kind = "feed"
        diffs = [(i, mem[i]) for i in range(REGION) if mem[i] != before[i]]
        steps.append((kind, calls, ret, diffs, seen))
    return steps


# --- Mutants -----------------------------------------------------------------

MUTANTS = (
    (r"(ld\s+hl,)162(\n\s+add\s+hl,de\n\s+ld\s+a,\(hl\))", r"\g<1>161\2"),
    (r"(or\s+a\n\s+jr\s+)nz(,tf_ret)", r"\g<1>z\2"),
    (r"(or\s+\(hl\)\n\s+jr\s+)z", r"\g<1>nz"),
    (r"(ld\s+a,\(hl\)\n\s+or\s+a\n\s+jr\s+)nz(,tf_syntax\n\s+ld\s+l,e)", r"\g<1>z\2"),
    (r"call\s+_advance", r"nop"),
    (r"(ld\s+hl,)152", r"\g<1>151"),
    (r"ld\s+\(hl\),0(\n\s+ld\s+a,c\n\s+cp\s+127)", r"ld (hl),1\1"),
    (r"(cp\s+)127", r"\g<1>126"),
    (r"(cp\s+)32(\n\s+jr\s+nc,tf_byte_ok)", r"\g<1>31\2"),
    (r"(cp\s+)9(\n\s+jr\s+z,tf_byte_ok)", r"\g<1>8\2"),
    (r"(cp\s+)10(\n\s+jr\s+z,tf_eol)", r"\g<1>11\2"),
    (r"(cp\s+)13(\n\s+jr\s+nz,tf_syntax)", r"\g<1>12\2"),
    (r"inc\s+\(hl\)(\ntf_byte_ok:)", r"nop\1"),
    (r"(cp\s+)7(\n\s+jr\s+z,tf_value)", r"\g<1>4\2"),
    (r"(cp\s+)5(\n\s+jr\s+z,tf_name)", r"\g<1>4\2"),
    (r"(cp\s+)6(\n\s+jr\s+z,tf_space)", r"\g<1>4\2"),
    (r"(cp\s+)8(\n\s+jr\s+z,tf_escape)", r"\g<1>4\2"),
    (r"(cp\s+)9(\n\s+jr\s+nz,tf_syntax)", r"\g<1>4\2"),
    (r"(cp\s+)0x5d", r"\g<1>0x5c"),
    (r"(cp\s+)33(\n\s+jr\s+c,tf_none)", r"\g<1>32\2"),
    (r"(ld\s+a,)0xfe", r"\g<1>0xfd"),
    (r"(ld\s+hl,)162(\n\s+add\s+hl,de\n\s+ld\s+\(hl\),a)", r"\g<1>161\2"),
    (r"ld\s+l,a(\n\s+ret\ntf_none:)", r"ld l,0\1"),
    (r"(tf_none:\n\s+ld\s+l,)0", r"\g<1>1"),
    (r"(cp\s+0x22\n\s+jr\s+)nz(,tf_skip)", r"\g<1>z\2"),
    (r"(ld\s+\(hl\),)7", r"\g<1>8"),
    (r"(ld\s+\(hl\),7\n\s+dec\s+hl\n\s+dec\s+hl\n\s+ld\s+\(hl\),)0", r"\g<1>1"),
    (r"(ld\s+hl,)4(\n\s+add\s+hl,de\n\s+ld\s+\(hl\),0)", r"\g<1>5\2"),
    (r"(cp\s+32\n\s+jr\s+)c(,tf_syntax)", r"\g<1>z\2"),
    (r"(cp\s+)0x5c(\n\s+jr\s+z,tf_value_mark)", r"\g<1>0x5b\2"),
    (r"(cp\s+)0x22(\n\s+jr\s+nz,tf_append)", r"\g<1>0x23\2"),
    (r"inc\s+\(hl\)(\ntf_value_mark:)", r"nop\1"),
    (r"(cp\s+)0x22(\n\s+jr\s+z,tf_escaped)", r"\g<1>0x23\2"),
    (r"(cp\s+)0x5c(\n\s+jr\s+nz,tf_syntax)", r"\g<1>0x5b\2"),
    (r"dec\s+\(hl\)", r"inc (hl)"),
    (r"(ld\s+h,)127", r"\g<1>126"),
    (r"(cp\s+)0x5f", r"\g<1>0x5e"),
    (r"(sub\s+)0x30", r"\g<1>0x31"),
    (r"(cp\s+)10(\n\s+jr\s+c,tf_name_char)", r"\g<1>9\2"),
    (r"(and\s+)0xdf", r"\g<1>0xff"),
    (r"(sub\s+)0x41", r"\g<1>0x42"),
    (r"(cp\s+)26", r"\g<1>25"),
    (r"(cp\s+)15", r"\g<1>14"),
    (r"inc\s+\(hl\)(\n\s+add\s+a,132)", r"nop\1"),
    (r"(add\s+a,)132", r"\g<1>133"),
    (r"(ld\s+\(hl\),c\n\s+inc\s+hl\n\s+ld\s+\(hl\),)0", r"\g<1>1"),
    (r"(or\s+a\n\s+ld\s+a,c\n\s+jr\s+)z", r"\g<1>nz"),
    (r"(cp\s+)0x22(\n\s+jr\s+z,tf_open)", r"\g<1>0x23\2"),
    (r"(cp\s+)33(\n\s+jr\s+nc,tf_syntax)", r"\g<1>32\2"),
    (r"(ld\s+\(hl\),)6", r"\g<1>5"),
    (r'(DEFM\s+)"FEN"', r'\1"FEM"'),
    (r"(jr\s+)nz(,tf_unsupported)", r"\g<1>z\2"),
    (r'(DEFM\s+)"SetUp"', r'\1"Setup"'),
    (r"(jr\s+)z(,tf_variant)", r"\g<1>nz\2"),
    (r'(DEFM\s+)"0"', r'\1"1"'),
    (r'(DEFM\s+"0"\n\s+DEFB\s+0\n\s+jr\s+)z', r"\g<1>nz"),
    (r'(DEFM\s+)"Variant"', r'\1"Varian"'),
    (r"(jr\s+)z(,tf_result)", r"\g<1>nz\2"),
    (r'(DEFM\s+)"Standard"', r'\1"Standart"'),
    (r"(jr\s+)nz(,tf_result)", r"\g<1>z\2"),
    (r'(DEFM\s+)"Chess"', r'\1"Chest"'),
    (r'(DEFM\s+"Chess"\n\s+DEFB\s+0\n\s+jr\s+)z', r"\g<1>nz"),
    (r'(DEFM\s+)"Result"', r'\1"Resulx"'),
    (r"(jr\s+)z(,tf_tag_done)", r"\g<1>nz\2"),
    (r"(ld\s+hl,)4(\n\s+add\s+hl,de\n\s+push\s+de)", r"\g<1>5\2"),
    (r"(ld\s+a,l\n\s+or\s+a\n\s+jr\s+)z(,tf_bad_result)", r"\g<1>nz\2"),
    (r"(ld\s+hl,)154", r"\g<1>155"),
    (r"(or\s+a\n\s+jr\s+)z(,tf_header)", r"\g<1>nz\2"),
    (r"(cp\s+c\n\s+jr\s+)nz", r"\g<1>z"),
    (r"ld\s+\(hl\),c(\ntf_tag_done:)", r"nop\1"),
    (r"(ld\s+hl,)148", r"\g<1>147"),
    (r"(inc\s+hl\n\s+inc\s+hl\n\s+ld\s+\(hl\),)a(\n\s+ld\s+hl,161)", r"\g<1>9\2"),
    (r"(ld\s+hl,)161", r"\g<1>160"),
    (r"(ld\s+hl,161\n\s+add\s+hl,de\n\s+ld\s+\(hl\),a\n\s+ld\s+l,)a", r"\g<1>1"),
    (r"(ld\s+a,)0xfb", r"\g<1>0xfa"),
    (r"(ld\s+a,)0xfc", r"\g<1>0xfb"),
    (r"(ld\s+a,)4(\n\s+jr\s+tf_same)", r"\g<1>5\2"),
    (r"(ld\s+a,)132", r"\g<1>133"),
    (r"(ld\s+h,)0(\n\s+add\s+hl,de\n\s+push\s+hl)", r"\g<1>1\2"),
    (r"or\s+b(\n\s+jp\s+\(hl\))", r"and b\1"),
)


# --- T-states ----------------------------------------------------------------


def ticks(vector: Vector, mem: bytes, byte: int) -> int:
    image = bytearray(vector.original)
    offset = vector.address("t_state") - 0x8000
    image[offset : offset + REGION] = mem
    image[vector.address("t_byte") - 0x8000] = byte
    return measure_ticks(vector, image, "test_start")[0]


def timing_paths(rng: random.Random) -> list[tuple[str, bytes, int]]:
    paths = [
        ("name char", mid(rng, 5, b"Eve", b""), 0x6E),
        ("value char", mid(rng, 7, b"Event", b"Belgrade"), 0x61),
        ("TAG_SPACE space", mid(rng, 6, b"Event", b""), 0x20),
        ("TAG_SPACE quote", mid(rng, 6, b"Event", b""), 0x22),
        ("TAG_END space", mid(rng, 9, b"Event", b"x"), 0x20),
        ("] Event", mid(rng, 9, b"Event", b"x"), 0x5D),
        ("] Result", mid(rng, 9, b"Result", b"1-0"), 0x5D),
    ]
    for _, mem, _ in paths:
        mem[GUARD : GUARD + 4] = bytes(4)  # no carry
        put(mem, "header", 0)
    return [(name, bytes(mem), byte) for name, mem, byte in paths]


def main() -> None:
    cases, probe = all_cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_pgn_tag_feed_") as directory:
        tmp = Path(directory)
        for target, defines in OVERLAY_TARGETS:
            asm_module = module_text(defines, tmp, f"asm_{target}")
            c_module = module_text(
                (*defines, "-DPGN_TAG_FEED_ASM=0"), tmp, f"c_{target}"
            )
            asm_fn = function_text(asm_module)
            assert "tf_same_skip:" in asm_fn and "___sdcc_enter_ix" not in asm_fn
            assert "_netchesszx_asm_" not in asm_fn, "peephole rewrote the ASM"
            assert "tf_" not in c_module and "\n_tag_end:" in c_module
            asm_vector = build(tmp, f"asm_{target}", asm_module)
            c_vector = build(tmp, f"c_{target}", c_module)
            parser = c_vector.address("region") + GUARD
            assert asm_vector.address("region") + GUARD == parser
            plans = [expect(case, parser) for case in cases]
            got, want, steps, caught = run_both(
                tmp,
                target,
                cases,
                probe,
                plans,
                BRANCHES,
                MUTANTS,
                (asm_vector, c_vector),
                (asm_module, asm_fn),
                build,
            )
            asm_size = asm_vector.address("_netchesszx_pgn_init") - asm_vector.address(
                f"_{FUNCTION}"
            )
            c_size = c_vector.address("_netchesszx_pgn_init") - c_vector.address(
                "_tag_end"
            )
            c_feed = c_vector.address("_netchesszx_pgn_init") - c_vector.address(
                f"_{FUNCTION}"
            )
            modules = [
                v.address("module_end") - v.address("module_start")
                for v in (asm_vector, c_vector)
            ]
            assert asm_size + 15 <= c_size and modules[0] + 15 <= modules[1]
            asm_depth, c_depth = deepest_feed(got), deepest_feed(want)
            print(
                f"[OK] {target} PGN_TAG {FUNCTION}: ASM = C on {len(cases)} streams, "
                f"{steps} bytes, {len(BRANCHES)} branches, stack no deeper (ASM "
                f"{asm_depth} B, C {c_depth} B), {caught} mutants caught; "
                f"ASM {asm_size} B, C {c_size} B (tag_end + strings + "
                f"{c_feed} B feed); module ASM {modules[0]} B, C {modules[1]} B"
            )
            asm_ticks = build(tmp, f"ticks_asm_{target}", asm_module, TICKS_HARNESS)
            c_ticks = build(tmp, f"ticks_c_{target}", c_module, TICKS_HARNESS)
            rng = random.Random(SEED ^ 0x55)
            print(
                "  T-states per byte, ASM/C: "
                + ", ".join(
                    f"{name} {ticks(asm_ticks, mem, byte)}/{ticks(c_ticks, mem, byte)}"
                    for name, mem, byte in timing_paths(rng)
                )
            )


if __name__ == "__main__":
    main()
