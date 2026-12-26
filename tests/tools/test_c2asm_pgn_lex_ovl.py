#!/usr/bin/env python3
"""Run netchesszx_pgn_lex (src/common/chess/pgn.c, PGN_TEXT overlay) as the
hand-written Z80 and as its C (PGN_LEX_ASM=0), on Classic and Next,
compiled with the production overlay flags (-DNETCHESSZX_PGN_LEX_ONLY) and
linked as the whole module.

Each case seeds a parser (fresh from init, garbage where the C may read,
mid-token, inside comments, NAGs and variations, sticky error, finished,
unknown states, 32-bit offset carries, header results) with guard bytes on
both sides, then feeds a whole byte stream: real PGN movetext with tags,
{} and ; comments, [%...] commands, nested variations, NAGs, move numbers,
every result word, % escapes, CR/LF mixes, high bytes, NUL and random soup.
While tag_active is set the harness plays the tag feed (bytes up to ']' are
skipped, ']' closes the tag as tag_end does). After every byte both builds
must return the same L, leave the same guarded parser bytes and make the
same spectrum_streq calls (a by address, b by content) in the same order;
the ASM may not reach deeper into the stack than the C, at each streq call
or overall. The C log must also match a Python model of the C, which names
the branches, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_calls import LOG_A, helpers, measure_ticks
from c2asm_vectors import SPXN_TARGETS, Vector, compile_module
from asm_harness import ROOT

SOURCE = ROOT / "src/common/chess/pgn.c"
FUNCTION = "netchesszx_pgn_lex"
LEX_ONLY = "-DNETCHESSZX_PGN_LEX_ONLY"
GUARD = 8
SIZE = 163  # sizeof(netchesszx_pgn_parser_t) on the Z80
REGION = GUARD + SIZE + GUARD
OFF = {
    "text": 4,
    "tag": 132,
    "len": 148,
    "tag_len": 149,
    "state": 150,
    "rav": 151,
    "line": 152,
    "result": 153,
    "header": 154,
    "nag_value": 155,
    "nag_digits": 156,
    "has_move": 157,
    "movetext": 158,
    "number": 159,
    "finished": 160,
    "active": 161,
    "error": 162,
}
STACK_TOP = 0xFEFB  # first byte of the return address of the call
WINDOW = 0xFE80  # sentinel window WINDOW..STACK_TOP-1
CASE_CAP = 8192
LOG_CAP = 19000
SEED = 0x1E4A
SPACE = (32, 9, 10, 13)
DELIMS = b" \t\r\n{};()[]$*."
WORDS = (b"1-0", b"0-1", b"1/2-1/2", b"*")
SYNTAX, LIMIT, RESULT, MULTIPLE, TRAILING, FINISHED = (
    0xFE,
    0xFD,
    0xFB,
    0xFA,
    0xF9,
    0xF8,
)
MOVE, RES, NOTE = 1, 2, 4

# The harness around the bytes it plays itself, which end at step_done or
# log_diff: the parts the tag feed vector also uses.
FEED_START = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (log_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
next_case:
    ld hl,(case_ptr)
    ld de,region
    ld bc,REGION
    ldir
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (case_ptr),hl
    ld (stream_left),de
    ld hl,region
    ld de,shadow
    ld bc,REGION
    ldir
next_byte:
    ld hl,(case_ptr)
    ld a,(hl)
    inc hl
    ld (case_ptr),hl
    ld (cur_byte),a
    ld c,a
    ld a,(PARSER + 162)
    or a
    jr nz,feed
    ld a,(PARSER + 161)
    or a
"""
FEED_STEP = f"""
feed:
    ld hl,WINDOW
    ld b,STACK_TOP - WINDOW
    ld a,0xa5
fill_stack:
    ld (hl),a
    inc hl
    djnz fill_stack
    ld a,(cur_byte)
    push af
    inc sp
    ld hl,PARSER
    push hl
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    ld a,0x99
    call FUNC
    ld a,l
    ld (ret_l),a
    pop de
    dec sp
    pop af
    ld hl,cur_byte
    cp (hl)
    ld a,0xe5
    jp nz,fail
    ld hl,PARSER
    or a
    sbc hl,de
    ld a,0xe4
    jp nz,fail
    ld (sp_probe),sp
    ld hl,(sp_probe)
    ld de,0xff00
    or a
    sbc hl,de
    ld a,0xe1
    jp nz,fail
    push ix
    pop hl
    ld de,0x1234
    or a
    sbc hl,de
    ld a,0xe2
    jp nz,fail
    push iy
    pop hl
    ld de,0x5c3a
    or a
    sbc hl,de
    ld a,0xe3
    jp nz,fail
    ld a,0xfd
    call log_a
    ld a,(ret_l)
    call log_a
    ld hl,WINDOW
    ld b,STACK_TOP - WINDOW
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld a,l
    call log_a
log_diff:
    ld hl,region
    ld de,shadow
    ld bc,REGION * 256
diff_loop:
    ld a,(de)
    cp (hl)
    jr z,diff_same
    ld a,c
    call log_a
    ld a,(hl)
    ld (de),a
    call log_a
diff_same:
    inc hl
    inc de
    inc c
    djnz diff_loop
    ld a,0xff
    call log_a
step_done:
    ld hl,(stream_left)
    dec hl
    ld (stream_left),hl
    ld a,h
    or l
    jp nz,next_byte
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

fail:
    ld (test_result),a
    jp test_done
{LOG_A}
; Logs 0xFE, SP, a and the text of b, then runs the real compare. Keeps BC
; as the real one does (result_token counts in B across it).
_spectrum_streq:
    ld (streq_sp),sp
    push bc
    ld hl,(log_ptr)
    ld (hl),0xfe
    inc hl
    ld de,(streq_sp)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ex de,hl
    inc hl
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ex de,hl
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl
copy_b:
    ld a,(de)
    ld (hl),a
    inc hl
    inc de
    or a
    jr nz,copy_b
    ld (log_ptr),hl
    pop bc
    jp real_streq

region: defs REGION
shadow: defs REGION
cur_byte: defb 0
ret_l: defb 0
stream_left: defw 0
case_ptr: defw 0
case_left: defw 0
case_count: defw 0
log_ptr: defw 0
sp_probe: defw 0
streq_sp: defw 0
test_result: defb 255
"""
HARNESS = f"""{FEED_START}
    jr z,feed
    ld a,c
    cp 0x5d
    jr z,tag_close
    ld a,0xfb
    call log_a
    jp step_done
tag_close:
    ld a,0xfc
    call log_a
    xor a
    ld (PARSER + 148),a
    ld (PARSER + 150),a
    ld (PARSER + 161),a
    jp log_diff
{FEED_STEP}"""

# Calls t_func once per byte of t_corpus, timed by z88dk-ticks between
# measure_call and measure_done; t_stub measures the loop itself.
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
measure_call:
    nop
t_loop:
    ld hl,(t_ptr)
    ld a,(hl)
    inc hl
    ld (t_ptr),hl
    push af
    inc sp
    ld hl,PARSER
    push hl
    ld hl,(t_func)
    call t_jp
    pop hl
    inc sp
    ld hl,(t_left)
    dec hl
    ld (t_left),hl
    ld a,h
    or l
    jr nz,t_loop
measure_done:
    xor a
    ld (test_result),a
test_done:
    jp test_done
t_jp:
    jp (hl)
t_stub:
    ld l,0
    ret
_spectrum_streq:
    jp real_streq
region: defs REGION
t_state: defs REGION
t_func: defw FUNC
t_left: defw 1
t_ptr: defw t_corpus
test_result: defb 255
t_corpus: defs 2048
"""


def streq_text() -> str:
    text = (ROOT / "asm/spectrum/text.asm").read_text(encoding="ascii")
    body = text[
        text.index("_spectrum_streq:") : text.index("; char *spectrum_append_text")
    ]
    return body.replace("_spectrum_streq:", "real_streq:", 1)


def code_lines(module: str) -> str:
    """From the first function to the end, sections dropped."""
    start = module.index("\n_annotation:\n") + 1
    skip = re.compile(r"\s*(;|(EXTERN|GLOBAL|PUBLIC|SECTION)\b)", re.IGNORECASE)
    return "\n".join(
        line for line in module[start:].splitlines() if not skip.match(line)
    )


def module_text(defines: tuple[str, ...], tmp: Path, tag: str) -> str:
    """The module from its first function to its end, sections dropped."""
    module = compile_module(SOURCE, tmp / f"pgn_{tag}.asm", (*defines, LEX_ONLY))
    return code_lines(module)


def function_text(module: str) -> str:
    return module.split(f"_{FUNCTION}:\n", 1)[1]


def link(tmp: Path, name: str, function: str, module: str, harness: str) -> Vector:
    feeds = "case_data" in harness  # the timing harness has no cases
    equ = (
        f"REGION EQU {REGION}\nPARSER EQU region + {GUARD}\n"
        f"WINDOW EQU 0x{WINDOW:04x}\nSTACK_TOP EQU 0x{STACK_TOP:04x}\n"
        f"FUNC EQU _{function}\n"
    )
    tail = (
        f"\ncase_data: defs {CASE_CAP}\nresult_data: defs {LOG_CAP}\n" if feeds else ""
    )
    source = (
        equ
        + harness
        + streq_text()
        + "\nmodule_start:\n"
        + module
        + "\nmodule_end:\n"
        + helpers()
        + tail
    )
    vector = Vector(tmp, name, source, ["__SDCC_IX"])
    if feeds:
        assert vector.address("result_data") + LOG_CAP < WINDOW
    return vector


def build(tmp: Path, name: str, module: str, harness: str = HARNESS) -> Vector:
    return link(tmp, name, FUNCTION, module, harness)


# --- The C, as a Python model ----------------------------------------------


def digit(byte: int) -> bool:
    return 0x30 <= byte <= 0x39


class ParserModel:
    """The guarded parser bytes and the logged compares."""

    def __init__(self, mem: bytearray, parser: int):
        self.mem, self.parser = mem, parser

    def at(self, field: str) -> int:
        return GUARD + OFF[field]

    def get(self, field: str) -> int:
        return self.mem[self.at(field)]

    def put(self, field: str, value: int) -> None:
        self.mem[self.at(field)] = value & 0xFF

    def fail(self, error: int) -> int:
        self.put("error", error)
        return error

    def same(self, field: str, literal: bytes) -> bool:
        self.calls.append((self.parser + OFF[field], literal + b"\0"))
        a, b = self.at(field), literal + b"\0"
        for i in range(len(b)):
            if self.mem[a + i] != b[i]:
                return False
            if not b[i]:
                return True
        raise AssertionError("unreachable")


class Model(ParserModel):
    """netchesszx_pgn_lex (with token_end, result_token, annotation and
    append) on the guarded region; parser is the Z80 address of the parser
    (for the streq a pointers)."""

    def append(self, byte: int) -> int:
        n = self.get("len")
        if n == 15:
            self.seen.add("tok_limit")
            return self.fail(LIMIT)
        self.mem[self.at("text") + n] = byte
        self.put("len", n + 1)
        self.mem[self.at("text") + n + 1] = 0
        return 0

    def annotation(self, at: int) -> bool:
        s = self.mem
        return s[at] in b"!?" and (
            s[at + 1] == 0 or (s[at + 1] in b"!?" and s[at + 2] == 0)
        )

    def token_end(self) -> int:
        result = 0
        for index, word in enumerate(WORDS):
            if self.same("text", word):
                result = index + 1
                break
        self.put("state", 0)
        self.put("len", 0)
        if result:
            header = self.get("header")
            if self.get("number") or (header and result != header):
                self.seen.add("te_result_bad")
                return self.fail(RESULT)
            self.seen.add(f"te_result_w{result}")
            self.put("result", result)
            return RES
        at = self.at("text")
        if digit(self.mem[at]):
            nonzero = False
            while digit(self.mem[at]):
                nonzero |= self.mem[at] != 0x30
                at += 1
            if not nonzero or self.mem[at]:
                self.seen.add("te_number_bad")
                return self.fail(SYNTAX)
            self.seen.add("te_number")
            self.put("number", 1)
        self.put("movetext", 1)
        if not self.mem[at]:
            self.seen.add("te_empty")
            return 0
        if self.annotation(at):
            if self.get("has_move") and not self.get("number"):
                self.seen.add("te_annotation")
                return 0
            self.seen.add("te_annotation_bad")
            return self.fail(SYNTAX)
        self.seen.add("te_move")
        self.put("number", 0)
        self.put("has_move", 1)
        return MOVE

    def feed(self, byte: int) -> tuple[int, list, set[str]]:
        self.calls, self.seen = [], set()
        return self._feed(byte) & 0xFF, self.calls, self.seen

    def _feed(self, byte: int) -> int:
        if self.get("error"):
            self.seen.add("sticky")
            return self.get("error")
        if self.get("finished"):
            self.seen.add("finished")
            return self.fail(FINISHED)
        wrapped = 0
        while wrapped < 4:
            self.mem[GUARD + wrapped] = (self.mem[GUARD + wrapped] + 1) & 0xFF
            if self.mem[GUARD + wrapped]:
                break
            wrapped += 1
        self.seen.add(f"carry{wrapped}")
        line_start = self.get("line")
        self.put("line", byte in (10, 13))
        if byte in (10, 13):
            self.seen.add("eol")
        if byte == 0 or (byte < 32 and byte not in SPACE) or byte == 127:
            self.seen.add("control")
            return self.fail(SYNTAX)
        state = self.get("state")
        if state == 10:
            if byte != 0xBB:
                self.seen.add("bom1_bad")
                return self.fail(SYNTAX)
            self.seen.add("bom1_ok")
            self.put("state", 11)
            return 0
        if state == 11:
            if byte != 0xBF:
                self.seen.add("bom2_bad")
                return self.fail(SYNTAX)
            self.seen.add("bom2_ok")
            self.put("state", 0)
            self.put("line", 1)
            return 0
        if state in (2, 3):
            if byte == 0x7D if state == 2 else byte in (10, 13):
                self.seen.add("close_brace" if state == 2 else "close_line")
                self.put("state", 0)
                return 0
            nd = self.get("nag_digits")
            if nd == 1:
                self.seen.add("cmd_end" if byte == 0x5D else "cmd_byte")
                if byte == 0x5D:
                    self.put("nag_digits", 0)
            elif nd == 0:
                if byte == 0x5B:
                    self.seen.add("cmd_open")
                    self.put("nag_digits", 1)
                elif byte not in SPACE:
                    self.seen.add("note")
                    self.put("nag_digits", 2)
                    return NOTE
                else:
                    self.seen.add("note_space")
            else:
                self.seen.add("quiet")
            return 0
        if state == 4:
            if digit(byte):
                value = self.get("nag_value") * 10 + byte - 0x30
                self.put("nag_digits", self.get("nag_digits") + 1)
                if self.get("nag_digits") > 3:
                    self.seen.add("nag_count_limit")
                    return self.fail(LIMIT)
                if value > 255:
                    self.seen.add("nag_value_limit")
                    return self.fail(LIMIT)
                self.seen.add("nag_digit")
                self.put("nag_value", value)
                return 0
            if self.get("nag_digits") == 0:
                self.seen.add("nag_empty")
                return self.fail(SYNTAX)
            self.seen.add("nag_end")
            self.put("state", 0)
        elif state > 4:
            self.seen.add("state_other")
        event = 0
        if self.get("state") == 1:
            if byte not in DELIMS:
                self.seen.add("tok_append")
                return self.append(byte)
            event = self.token_end()
            if event >= 0x80:
                return event
        if (
            self.get("state") == 0
            and byte == 0xEF
            and self.mem[GUARD : GUARD + 4] == b"\x01\x00\x00\x00"
        ):
            self.seen.add("bom_open")
            self.put("state", 10)
            return 0
        if byte in SPACE:
            self.seen.add("space")
            return event
        if byte in (0x7B, 0x3B) or (byte == 0x25 and line_start):
            self.put("state", 2 if byte == 0x7B else 3)
            quiet = byte == 0x25 or self.get("rav")
            self.put("nag_digits", 2 if quiet else 0)
            self.seen.add({0x7B: "open_brace", 0x3B: "open_line"}.get(byte, "open_pct"))
            if quiet and byte != 0x25:
                self.seen.add("open_rav")
            return event
        if (
            byte == 0x28
            and self.get("has_move")
            and not self.get("number")
            and not self.get("result")
        ):
            if self.get("rav") == 16:
                self.seen.add("rav_limit")
                return self.fail(LIMIT)
            self.seen.add("rav_open")
            self.put("rav", self.get("rav") + 1)
            return event
        if byte == 0x29 and self.get("rav"):
            self.seen.add("rav_close")
            self.put("rav", self.get("rav") - 1)
            return event
        if byte in (0x7D, 0x29, 0x28, 0x5D):
            self.seen.add(f"stray_{byte:02x}")
            return self.fail(SYNTAX)
        if self.get("rav"):
            self.seen.add("rav_skip")
            return event
        if self.get("result"):
            self.seen.add("multiple" if byte == 0x5B else "trailing")
            return self.fail(MULTIPLE if byte == 0x5B else TRAILING)
        if byte == 0x2E:
            self.seen.add("dot" if self.get("number") else "dot_bad")
            return event if self.get("number") else self.fail(SYNTAX)
        if byte == 0x2A:
            header = self.get("header")
            if self.get("number") or (header and header != 4):
                self.seen.add("star_bad")
                return self.fail(RESULT)
            self.put("result", 4)
            self.seen.add("star_move" if event == MOVE else "star")
            return event if event == MOVE else RES
        if byte == 0x5B:
            if self.get("movetext"):
                self.seen.add("tag_bad")
                return self.fail(SYNTAX)
            self.seen.add("tag")
            self.put("tag_len", 0)
            self.put("state", 5)
            self.put("active", 1)
            return event
        if byte == 0x24:
            if not self.get("has_move") or self.get("number"):
                self.seen.add("nag_bad")
                return self.fail(SYNTAX)
            self.seen.add("nag")
            self.put("nag_digits", 0)
            self.put("nag_value", 0)
            self.put("state", 4)
            return event
        self.seen.add("token")
        self.put("len", 0)
        self.put("state", 1)
        assert self.append(byte) == 0
        return event


BRANCHES = {
    "sticky",
    "finished",
    *(f"carry{i}" for i in range(5)),
    "eol",
    "control",
    "bom_open",
    "bom1_ok",
    "bom1_bad",
    "bom2_ok",
    "bom2_bad",
    "close_brace",
    "close_line",
    "cmd_end",
    "cmd_byte",
    "cmd_open",
    "note",
    "note_space",
    "quiet",
    "nag_digit",
    "nag_count_limit",
    "nag_value_limit",
    "nag_empty",
    "nag_end",
    "state_other",
    "tok_append",
    "tok_limit",
    "te_result_bad",
    *(f"te_result_w{i}" for i in range(1, 5)),
    "te_number",
    "te_number_bad",
    "te_empty",
    "te_annotation",
    "te_annotation_bad",
    "te_move",
    "space",
    "open_brace",
    "open_line",
    "open_pct",
    "open_rav",
    "rav_limit",
    "rav_open",
    "rav_close",
    *(f"stray_{b:02x}" for b in (0x7D, 0x29, 0x28, 0x5D)),
    "rav_skip",
    "multiple",
    "trailing",
    "dot",
    "dot_bad",
    "star_bad",
    "star_move",
    "star",
    "tag_bad",
    "tag",
    "nag_bad",
    "nag",
    "token",
    "tag_skip",
    "tag_close",
}


# --- Cases -------------------------------------------------------------------

FISCHER = (
    b'[Event "F/S Return Match"]\n[Site "Belgrade, Serbia JUG"]\n'
    b'[Date "1992.11.04"]\n[Round "29"]\n[White "Fischer, Robert J."]\n'
    b'[Black "Spassky, Boris V."]\n[Result "1/2-1/2"]\n\n'
    b"1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 {This opening is called the Ruy Lopez.}\n"
    b"4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7\n"
    b"11. c4 c6 12. cxb5 axb5 13. Nc3 Bb7 14. Bg5 b4 15. Nb1 h6 16. Bh4 c5 17. dxe5\n"
    b"Nxe4 18. Bxe7 Qxe7 19. exd6 Qf6 20. Nbd2 Nxd6 21. Nc4 Nxc4 22. Bxc4 Nb6\n"
    b"23. Ne5 Rae8 24. Bxf7+ Rxf7 25. Nxf7 Rxe1+ 26. Qxe1 Kxf7 27. Qe3 Qg5 28. Qxg5\n"
    b"hxg5 29. b3 Ke6 30. a3 Kd6 31. axb4 cxb4 32. Ra5 Nd5 33. f3 Bc8 34. Kf2 Bf5\n"
    b"35. Ra7 g6 36. Ra6+ Kc5 37. Ke1 Nf4 38. g3 Nxh3 39. Kd2 Kb5 40. Rd6 Kc5 41. Ra6\n"
    b"Nf2 42. g4 Bd3 43. Re6 1/2-1/2\n"
)
LICHESS = (
    b'[Event "Rated Blitz game"]\r\n[Site "https://lichess.org/AbCd1234"]\r\n'
    b'[Result "0-1"]\r\n[Opening "Sicilian Defense"]\r\n\r\n'
    b"1. e4 { [%eval 0.2] [%clk 0:05:00] } 1... c5 { [%clk 0:05:00] } "
    b"2. Nf3 $1 { B50 Sicilian Defense } 2... d6?! 3. d4 cxd4 4. Nxd4 Nf6 "
    b"5. Nc3 a6 6. Be3 e5 7. Nb3 Be6 8. f3 h5!? 9. Qd2 Nbd7 10. O-O-O b5 "
    b"11. Kb1 Rc8 12. g3?? { (0.30 -> -2.10) Blunder. [%clk 0:01:02] } "
    b"(12. Nd5 Bxd5 13. exd5) 12... b4 13. Nd5 Nxd5 14. exd5 Bf5 15. Bd3 Bxd3 "
    b"16. Qxd3 Qc7 17. Rc1 Qxc2# 0-1\r\n"
)
NIMZO = (
    b"% escape line ignored ( { ;\n"
    b"1.d4 Nf6 2.c4 e6 3.Nc3 Bb4 ; Nimzo-Indian [%x] here\n"
    b"4.e3 (4.Qc2 O-O (4...d5 5.a3 $6) 5.a3 Bxc3+ 6.Qxc3 $14) 4...O-O 5.Bd3 d5 $2 "
    b"6.Nf3 c5 7.O-O {main line} (7.a3 {side} ; tail\n"
    b"% inside\n Bxc3+ (7...Ba5!) 8.bxc3) 7...Nc6 8.a3 Bxc3 9.bxc3 dxc4 "
    b"10.Bxc4 Qc7 e8=Q+ exd8=N# *\n"
)
CLASSIC = (
    b"1.e4\te5\r2.Nf3\tNc6\r{caf\xe9 \x80\xff comment}\r3.Bc4 Bc5 $10 $255 "
    b"4.b4!! Bxb4? 5.c3 Ba5 6.d4 exd4 7.O-O d3 8.Qb3 Qf6 9.e5 Qg6 10.Re1 "
    b"Nge7 11.Ba3 b5 12.Qxb5 Rb8 13.Qa4 Bb6 14.Nbd2 Bb7 15.Ne4 Qf5 16.Bxd3 "
    b"Qh5 17.Nf6+ gxf6 18.exf6 Rg8 19.Rad1 Qxf3 20.Rxe7+ Nxe7 21.Qxd7+ "
    b"Kxd7 22.Bf5+ Ke8 23.Bd7+ Kf8 24.Bxe7# 1-0"
)
GAMES = (FISCHER, LICHESS, NIMZO, CLASSIC)
# From init: errors and edges, each pinned by the model.
EDGES = (
    b"1.e4 e5 2.Nf3 abcdefghijklmnop",
    b"1.e4 abcdefghijklmno *",
    b"1.e4 " + b"(" * 16 + b")" * 16 + b" e5 *",
    b"1.e4 " + b"(" * 17,
    b"1.e4 $256",
    b"1.e4 $1234",
    b"1.e4 $255 $0 $09 *",
    b"1.e4 $ ",
    b"1.e4 $x",
    b"$1",
    b"1.e4 1-0 [",
    b"1.e4 1-0 e5",
    b"1.e4 e5 0-1 *",
    b"1. . e4 *",
    b"e4 .",
    b"1.*",
    b"1.e4*",
    b"1.e4 *x",
    b"1.e4 e5 [Event",
    b"}",
    b")",
    b"]",
    b"(",
    b"1.e4 e5)",
    b"1.e4 e5}",
    b"1.e4 e5]",
    b"1.(",
    b"1.e4 1-0(",
    b"0.e4",
    b"00 e4",
    b"12a e4",
    b"! e4",
    b"1.e4 !? e5 ?? 2.Nf3 ! Nc6 !! *",
    b"1.e4 !?! e5",
    b"1.e4 (1...!",
    b"1.e4 e5 1/2-1/2 1-0",
    b"1-0\n[Event",
    b"\x01",
    b"\x7f",
    b"\x00",
    b"1.e4\x1fe5",
    b"1.e4\x0b",
    b"%x\n1.e4 *",
    b"1.e4 %x\n*",
    b"1.e4\n%x\n*",
    b"1.e4\r%x( {\n*",
    b"1.e4 {a}{b} ;c\n;\r;\n*",
    b"1.e4 {[%clk 0:01]} {[x] y} {[x]} { [x] z ] } *",
    b"1.e4 (e5 {in rav} ;rav\n%esc\n) *",
    b"1.e4 e5 $1 $2 (2.d4) 2.Nf3 *",
    b"1.e4 1.e4 1... e5 12...Nf6 *",
    b'[Event "x"]\n[Result "*"]\n1.e4 *',
    b'[Event "x"][Site "y"] [Date "z"]\r\n\r\n1.d4 0-1',
    b"\xc1\xff\x80 e4 \x80",
)


def random_offset(rng: random.Random) -> int:
    """A parser offset, often about to carry."""
    return rng.choice(
        (
            rng.randrange(1 << 32),
            rng.randrange(1 << 32) | 0xFF,
            rng.randrange(1 << 32) | 0xFFFF,
            rng.randrange(1 << 32) | 0xFFFFFF,
            0xFFFFFFFF,
            0,
        )
    )


def fresh(rng: random.Random) -> bytearray:
    """A parser with garbage where the C may read; text holds a short
    token, len <= 15, and no sticky error, finished or active tag."""
    mem = bytearray(rng.randrange(256) for _ in range(REGION))
    p = GUARD
    offset = random_offset(rng)
    mem[p : p + 4] = offset.to_bytes(4, "little")
    token = rng.choice(
        (
            b"",
            b"e4",
            b"Nf3",
            b"1-0",
            b"0-1",
            b"1/2-1/2",
            b"*",
            b"12",
            b"0",
            b"!?",
            b"?",
            b"!!!",
            b"e8=Q+",
            b"x" * 15,
            b"10a",
            b"1-",
        )
    )
    mem[p + OFF["text"] : p + OFF["text"] + len(token) + 1] = token + b"\0"
    mem[p + OFF["len"]] = rng.choice((len(token), rng.randrange(16)))
    mem[p + OFF["state"]] = rng.choice((0, 0, 0, 1, 1, 2, 3, 4, 5, 9, 0x80, 0xFF))
    mem[p + OFF["rav"]] = rng.choice((0, 0, 0, 1, 15, 16, 17, 0xFF))
    mem[p + OFF["line"]] = rng.choice((0, 1, rng.randrange(256)))
    mem[p + OFF["result"]] = rng.choice((0, 0, 0, 1, 4, rng.randrange(256)))
    mem[p + OFF["header"]] = rng.choice((0, 0, 1, 2, 3, 4, rng.randrange(256)))
    mem[p + OFF["nag_value"]] = rng.choice((0, 25, 26, rng.randrange(256)))
    mem[p + OFF["nag_digits"]] = rng.choice((0, 1, 2, 3, 0xFF, rng.randrange(256)))
    for field in ("has_move", "movetext", "number"):
        mem[p + OFF[field]] = rng.choice((0, 1, rng.randrange(256)))
    mem[p + OFF["finished"]] = 0
    mem[p + OFF["active"]] = 0
    mem[p + OFF["error"]] = 0
    return mem


def init(rng: random.Random) -> bytearray:
    """netchesszx_pgn_init, guards and the zeroed tail around it random."""
    mem = bytearray(rng.randrange(256) for _ in range(REGION))
    mem[GUARD : GUARD + SIZE] = bytes(SIZE)
    mem[GUARD + OFF["line"]] = 1
    return mem


def put(mem: bytearray, field: str, value: bytes | int) -> None:
    start = GUARD + OFF[field]
    if isinstance(value, int):
        mem[start] = value
    else:
        mem[start : start + len(value)] = value


def scan(rng: random.Random, **fields: int) -> bytearray:
    """Main line after a move: SCAN, has_move, nothing pending."""
    mem = init(rng)
    put(mem, "line", 0)
    put(mem, "has_move", 1)
    put(mem, "movetext", 1)
    for field, value in fields.items():
        put(mem, field, value)
    return mem


def token(rng: random.Random, text: bytes, **fields: int) -> bytearray:
    mem = scan(rng, **fields)
    put(mem, "text", text + b"\0")
    put(mem, "len", len(text))
    put(mem, "state", 1)
    return mem


ALPHABET = (
    b" \t\r\n{};()[]$*.%!?0123456789-/=+#abcdeghNBRQKOx"
    b"\x00\x01\x08\x0b\x1f\x7f\x80\xc1\xff"
)


def random_stream(rng: random.Random) -> bytes:
    roll = rng.randrange(3)
    if roll == 0:
        return bytes(rng.choice(ALPHABET) for _ in range(rng.randrange(1, 30)))
    game = rng.choice(GAMES)
    start = rng.randrange(len(game))
    piece = bytearray(game[start : start + rng.randrange(1, 60)])
    if roll == 2 and piece:
        piece[rng.randrange(len(piece))] = rng.choice(ALPHABET)
    return bytes(piece)


def directed(rng: random.Random) -> list[tuple[bytes, bytes]]:
    cases: list[tuple[bytes, bytes]] = []

    def add(mem: bytearray, stream: bytes) -> None:
        cases.append((bytes(mem), stream))

    for edge in EDGES:
        add(init(rng), edge)
    for game in GAMES:
        add(init(rng), game)
    # Header results against '*' and result words.
    for header in (0, 1, 2, 3, 4, 0x80):
        for stream in (b"1.e4 *", b"1.e4 1-0 ", b"e4 0-1\n", b"e4 1/2-1/2 ", b"e4 * "):
            mem = init(rng)
            put(mem, "header", header)
            add(mem, stream)
    # Sticky errors and finished.
    for error in (0x01, 0x7F, 0x80, 0xF8, 0xFE, 0xFF):
        mem = fresh(rng)
        put(mem, "error", error)
        add(mem, b"e4 \x00")
        put(mem, "finished", 1)
        add(mem, b"e")
    for finished in (1, 0x80, 0xFF):
        mem = fresh(rng)
        put(mem, "finished", finished)
        add(mem, b"e4")
    # Offset carries through every byte.
    for offset in (0xFF, 0xFFFF, 0xFFFFFF, 0xFFFFFFFF, 0xFFFFFFFE, 0x12FFFFFF):
        mem = init(rng)
        mem[GUARD : GUARD + 4] = offset.to_bytes(4, "little")
        add(mem, b"e4")
    # Resume mid-token, at and near the limit.
    for text in (
        b"e",
        b"Nbd",
        b"x" * 13,
        b"x" * 14,
        b"x" * 15,
        b"1-",
        b"1/2-1/",
        b"12",
        b"0",
        b"!",
        b"?!",
        b"",
        b"*",
    ):
        for stream in (b"7 ", b"ab", b"*", b".", b"(", b"$", b"{", b"\n"):
            add(token(rng, text), stream)
    # Comments: every nag_digits mode against command brackets.
    for state in (2, 3):
        for nd in (0, 1, 2, 3, 0xFF):
            add(scan(rng, state=state, nag_digits=nd), b" [%c 1] x}\r\n y")
    # NAG states: counts, values and their limits.
    for nd in (0, 1, 2, 3, 0xFF):
        for value in (0, 9, 25, 26, 0xFF):
            for stream in (b"5", b"6", b"0 ", b" ", b"x"):
                add(scan(rng, state=4, nag_digits=nd, nag_value=value), stream)
    # Variations: depth edges, gates and skipped bytes.
    for rav in (0, 1, 15, 16, 17, 0xFF):
        for gate in (
            {},
            {"has_move": 0},
            {"number": 1},
            {"result": 1},
            {"has_move": 0x80},
        ):
            add(scan(rng, rav=rav, **gate), b"(")
        add(scan(rng, rav=rav), b")e4.*[$%{")
    # A NAG ends on a percent byte at line start: line_start crosses it.
    for line in (0, 1, 0x80):
        add(scan(rng, state=4, nag_digits=1, line=line), b"%x")
    # A tag opens over a stale tag_len.
    for tag_len in (0, 7, 0xFF):
        add(scan(rng, movetext=0, tag_len=tag_len), b"[")
    # UTF-8 BOM at offset 0 (valid, after BOM %, rav=1, non-zero upper offset bytes, bad bytes).
    add(init(rng), b"\xef\xbb\xbf%bom line\n1.e4 *")
    add(init(rng), b"\xef\xbb\xbf1.e4 *")
    add(scan(rng, state=0, rav=1), b"\xef")
    for offset in (0, 1, 0x100, 0x10000, 0x1000000):
        mem = init(rng)
        mem[GUARD : GUARD + 4] = offset.to_bytes(4, "little")
        add(mem, b"\xef")
    for bad in (0x00, 0xBA, 0xBC, 0xBF):
        add(scan(rng, state=10), bytes((bad,)))
    for bad in (0xBB, 0xBE, 0xC0):
        add(scan(rng, state=11), bytes((bad,)))
    mem = scan(rng, state=5)
    mem[GUARD : GUARD + 4] = bytes(4)
    add(mem, b"\xef")
    # Every byte in the states that branch on it.
    for byte in range(256):
        one = bytes((byte,))
        add(scan(rng), one)
        add(scan(rng, line=1, rav=1), one)
        add(scan(rng, line=1, result=2, movetext=0), one)
        add(scan(rng, has_move=0, number=1, movetext=0), one)
        add(token(rng, b"e4"), one)
        add(token(rng, b"x" * 15), one)
        add(scan(rng, state=2, nag_digits=rng.choice((0, 1))), one)
        add(scan(rng, state=3, nag_digits=rng.choice((0, 1))), one)
        add(scan(rng, state=4, nag_digits=1, nag_value=25), one)
        add(scan(rng, state=rng.choice((5, 9, 0x80, 0xFF))), one)
    return cases


def all_cases() -> tuple[list[tuple[bytes, bytes]], int]:
    rng = random.Random(SEED)
    cases = directed(rng)
    probe = len(cases)
    while len(cases) < probe + 1500:
        mem = fresh(rng) if rng.randrange(3) else init(rng)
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
        if not model.get("error") and model.get("active"):
            if byte != 0x5D:
                steps.append(("skip", [], None, [], {"tag_skip"}))
                continue
            model.put("len", 0)
            model.put("state", 0)
            model.put("active", 0)
            kind, calls, ret, seen = "played", [], None, {"tag_close"}
        else:
            ret, calls, seen = model.feed(byte)
            kind = "feed"
        diffs = [(i, mem[i]) for i in range(REGION) if mem[i] != before[i]]
        steps.append((kind, calls, ret, diffs, seen))
    return steps


def log_size(steps: list[tuple]) -> int:
    size = 0
    for kind, calls, _, diffs, _ in steps:
        if kind == "skip":
            size += 1
            continue
        size += 2 + 2 * len(diffs)
        if kind == "feed":
            size += 2 + sum(5 + len(b) for _, b in calls)
    return size


def batches(cases: list, steps: list) -> list[list[int]]:
    out: list[list[int]] = [[]]
    used_case = used_log = 0
    for index, (case, plan) in enumerate(zip(cases, steps)):
        need_case, need_log = REGION + 2 + len(case[1]), log_size(plan)
        assert need_case <= CASE_CAP and need_log <= LOG_CAP
        if used_case + need_case > CASE_CAP or used_log + need_log > LOG_CAP:
            out.append([])
            used_case = used_log = 0
        out[-1].append(index)
        used_case += need_case
        used_log += need_log
    return out


def parse(log: bytes, cases: list) -> list[list[tuple]]:
    """Per case, per byte: (kind, calls[(sp, a, b)], ret, depth, diffs)."""
    pos, out = 0, []
    for _, stream in cases:
        steps = []
        for _ in stream:
            if log[pos] == 0xFB:
                steps.append(("skip", [], None, None, []))
                pos += 1
                continue
            calls = []
            if log[pos] == 0xFC:
                kind, ret, depth = "played", None, None
                pos += 1
            else:
                while log[pos] == 0xFE:
                    sp = int.from_bytes(log[pos + 1 : pos + 3], "little")
                    a = int.from_bytes(log[pos + 3 : pos + 5], "little")
                    end = log.index(0, pos + 5) + 1
                    calls.append((sp, a, bytes(log[pos + 5 : end])))
                    pos = end
                assert log[pos] == 0xFD, (pos, log[pos])
                kind, ret = "feed", log[pos + 1]
                depth = STACK_TOP - (0xFE00 | log[pos + 2])
                pos += 3
            diffs = []
            while log[pos] != 0xFF:
                diffs.append((log[pos], log[pos + 1]))
                pos += 2
            pos += 1
            steps.append((kind, calls, ret, depth, diffs))
        out.append(steps)
    assert pos == len(log), (pos, len(log))
    return out


def run(vector: Vector, cases: list, indices: list[int]) -> list[list[tuple]]:
    chosen = [cases[i] for i in indices]

    def seed(patch):
        patch("case_count", len(chosen).to_bytes(2, "little"))
        patch(
            "case_data",
            b"".join(
                mem + len(stream).to_bytes(2, "little") + stream
                for mem, stream in chosen
            ),
        )

    ram = vector.run(seed, counter=2_000_000_000)
    start = vector.address("result_data")
    end = ram.word("log_ptr")
    assert start <= end <= start + LOG_CAP, hex(end)
    return parse(ram.ram[start:end], chosen)


def compare(got: list, want: list, where: str) -> None:
    """ASM against C: equal but for SP and depth, which may only be higher /
    smaller in the ASM."""
    for case, (asm_steps, c_steps) in enumerate(zip(got, want)):
        for step, (a, c) in enumerate(zip(asm_steps, c_steps)):
            label = (where, case, step)
            assert a[0] == c[0] and a[2] == c[2] and a[4] == c[4], (label, a, c)
            assert [x[1:] for x in a[1]] == [x[1:] for x in c[1]], (label, a, c)
            for (asm_sp, *_), (c_sp, *_) in zip(a[1], c[1]):
                assert asm_sp >= c_sp, (label, hex(asm_sp), hex(c_sp))
            if a[3] is not None:
                assert a[3] <= c[3] < STACK_TOP - WINDOW, (label, a[3], c[3])


def check_model(case: tuple, steps: list, plan: list) -> set[str]:
    seen: set[str] = set()
    for step, (got, (kind, calls, ret, diffs, branch)) in enumerate(zip(steps, plan)):
        assert got[0] == kind and got[2] == ret and got[4] == diffs, (
            case[1],
            step,
            got,
            (kind, calls, ret, diffs),
        )
        assert [x[1:] for x in got[1]] == calls, (case[1], step, got[1], calls)
        seen |= branch
    return seen


def run_both(
    tmp, target, cases, probe, plans, branches, mutants, vectors, module, build
):
    """Compare every case, check the C against the model and every branch
    seen, then run the mutants of the function on the first probe cases.
    module: the ASM module and the function in it."""
    asm_vector, c_vector = vectors
    asm_module, asm_fn = module
    groups = batches(cases, plans)
    probe_groups = [g for g in groups if g[0] < probe]
    want = [run(c_vector, cases, g) for g in groups]
    got = [run(asm_vector, cases, g) for g in groups]
    seen: set[str] = set()
    steps = 0
    for group, w, g in zip(groups, want, got):
        compare(g, w, f"{target} batch {group[0]}")
        for index, c_steps in zip(group, w):
            seen |= check_model(cases[index], c_steps, plans[index])
            steps += len(c_steps)
    assert seen == branches, (target, branches - seen, seen - branches)
    caught = 0
    for n, (pattern, repl) in enumerate(mutants):
        assert len(re.findall(pattern, asm_fn)) == 1, (target, pattern)
        mutated = asm_module.replace(asm_fn, re.sub(pattern, repl, asm_fn))
        assert mutated != asm_module, (target, pattern)
        # Built outside the try: a mutant that does not assemble aborts.
        vector = build(tmp, f"mutant{n}_{target}", mutated)
        try:
            for index, group in enumerate(probe_groups):
                compare(run(vector, cases, group), want[index], "mutant")
        except AssertionError:
            caught += 1
            continue
        raise AssertionError(f"{target}: mutant {pattern!r} survived")
    return got, want, steps, caught


def deepest_feed(chunks: list) -> int:
    return max(
        s[3] for chunk in chunks for case in chunk for s in case if s[3] is not None
    )


# --- Mutants -----------------------------------------------------------------

# One per branch and constant of the ASM; each must change the log.
MUTANTS = (
    (r"(ld\s+hl,)162(\s+add\s+hl,de\s+ld\s+a,\(hl\))", r"\g<1>161\2"),
    (r"(or\s+a\s+jr\s+)nz(,lx_ret\b)", r"\g<1>z\2"),
    (r"dec\s+hl(\s+or\s+\(hl\))", r"nop\1"),
    (r"(ld\s+a,)0xf8", r"\g<1>0xf7"),
    (r"(jr\s+)nz(,lx_fail)", r"\g<1>z\2"),
    (r"call\s+_advance", r"nop"),
    (r"(ld\s+hl,)152", r"\g<1>151"),
    (r"ld\s+b,\(hl\)", r"ld b,0"),
    (r"ld\s+\(hl\),0(\s+ld\s+a,c\s+cp\s+127)", r"ld (hl),1\1"),
    (r"(cp\s+)127", r"\g<1>126"),
    (r"(cp\s+)32(\s+jr\s+nc,lx_byte_ok)", r"\g<1>31\2"),
    (r"(cp\s+)9(\s+jr\s+z,lx_byte_ok)", r"\g<1>8\2"),
    (r"(cp\s+)10(\s+jr\s+z,lx_eol)", r"\g<1>11\2"),
    (r"(cp\s+)13(\s+jr\s+z,lx_eol)", r"\g<1>12\2"),
    (r"inc\s+\(hl\)(\s+lx_byte_ok:)", r"nop\1"),
    (r"(lx_syntax:\s+ld\s+a,)0xfe", r"\g<1>0xfd"),
    (r"(lx_limit:\s+ld\s+a,)0xfd", r"\g<1>0xfe"),
    (r"(lx_fail:\s+ld\s+hl,)162", r"\g<1>161"),
    (r"ld\s+l,a(\s+ret\s+lx_eol:)", r"ld l,0\1"),
    (r"(lx_byte_ok:\s+dec\s+hl\s+)dec\s+hl", r"\1nop"),
    (r"(jp\s+)z(,lx_token)", r"\g<1>nz\2"),
    (r"(jp\s+)z(,lx_brace)", r"\g<1>nz\2"),
    (r"(jp\s+)z(,lx_line)", r"\g<1>nz\2"),
    (r"(jr\s+)z(,lx_nag\b)", r"\g<1>nz\2"),
    (r"(cp\s+)0x25(\s+ld\s+a,b)", r"\g<1>0x26\2"),
    (r"(ld\s+a,b\s+ld\s+b,)0", r"\g<1>1"),
    (r"(jr\s+)nz(,lx_scan_event\s+or\s+a)", r"\g<1>z\2"),
    (r"(or\s+a\s+jr\s+)nz(,lx_open_line)", r"\g<1>z\2"),
    (r"(cp\s+)33(\s+jr\s+c,lx_ret_event)", r"\g<1>32\2"),
    (r"(cp\s+)0x7b", r"\g<1>0x7c"),
    (r"(cp\s+)0x3b", r"\g<1>0x3c"),
    (r"(ld\s+hl,)151(\s+add\s+hl,de\s+cp\s+0x28)", r"\g<1>152\2"),
    (r"(cp\s+)0x28", r"\g<1>0x27"),
    (r"(cp\s+)0x29", r"\g<1>0x2a"),
    (r"(or\s+a\s+jr\s+)z(,lx_syntax\s+dec\s+\(hl\))", r"\g<1>nz\2"),
    (r"dec\s+\(hl\)(\s+ld\s+l,b)", r"inc (hl)\1"),
    (r"(cp\s+)0x7d(\s+jr\s+z,lx_syntax)", r"\g<1>0x7e\2"),
    (r"(cp\s+)0x5d(\s+jr\s+z,lx_syntax)", r"\g<1>0x5e\2"),
    (r"(cp\s+0x5d\s+jr\s+z,lx_syntax\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)nz", r"\g<1>z"),
    (r"(inc\s+hl\s+)inc\s+hl(\s+or\s+\(hl\))", r"\1nop\2"),
    (r"(or\s+\(hl\)\s+jp\s+)z(,lx_no_result)", r"\g<1>nz\2"),
    (r"(cp\s+0x5b\s+ld\s+a,)0xfa", r"\g<1>0xf9"),
    (r"(ld\s+a,0xfa\s+jr\s+)z", r"\g<1>nz"),
    (r"dec\s+a(\s+jr\s+lx_fail)", r"inc a\1"),
    (r"(lx_lparen:\s+inc\s+hl\s+)inc\s+hl", r"\1nop"),
    (
        r"(lx_lparen:\s+inc\s+hl\s+inc\s+hl\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)nz",
        r"\g<1>z",
    ),
    (r"(ld\s+hl,)151(\s+add\s+hl,de\s+ld\s+a,\(hl\)\s+cp\s+16)", r"\g<1>150\2"),
    (r"(cp\s+)16", r"\g<1>15"),
    (r"(cp\s+16\s+jr\s+)z", r"\g<1>nz"),
    (r"inc\s+\(hl\)(\s+ld\s+l,b\s+ret\s+lx_open_brace:)", r"dec (hl)\1"),
    (r"(lx_open_brace:\s+ld\s+a,)2", r"\g<1>3"),
    (r"(lx_open_line:\s+ld\s+a,)3", r"\g<1>2"),
    (r"(lx_open:\s+ld\s+hl,)150", r"\g<1>149"),
    (r"(lx_open:\s+ld\s+hl,150\s+add\s+hl,de\s+ld\s+\(hl\),a\s+)inc\s+hl", r"\1nop"),
    (r"(cp\s+)0x25(\s+jr\s+z,lx_open_quiet)", r"\g<1>0x26\2"),
    (r"(ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)z(,lx_open_digits)", r"\g<1>nz\2"),
    (r"(lx_open_quiet:\s+ld\s+a,)2", r"\g<1>1"),
    (r"(lx_open_digits:\s+ld\s+hl,)156", r"\g<1>155"),
    (r"(lx_ret_event:\s+ld\s+l,)b", r"\g<1>c"),
    (r"(lx_nag:\s+ld\s+hl,)156", r"\g<1>155"),
    (r"(sub\s+)0x30", r"\g<1>0x31"),
    (r"(sub\s+0x30\s+cp\s+)10", r"\g<1>9"),
    (r"inc\s+\(hl\)(\s+ld\s+a,\(hl\)\s+cp\s+4)", r"nop\1"),
    (r"(cp\s+)4(\s+jp\s+nc,lx_limit)", r"\g<1>5\2"),
    (r"(cp\s+)26", r"\g<1>27"),
    (r"(cp\s+26\s+jp\s+)nc", r"\g<1>c"),
    (r"add\s+a,\(hl\)", r"add a,a"),
    (r"add\s+a,b", r"add a,c"),
    (r"(add\s+a,b\s+jp\s+)c", r"\g<1>nc"),
    (r"ld\s+\(hl\),a(\s+ld\s+l,0)", r"nop\1"),
    (r"(lx_nag_end:\s+ld\s+a,\(hl\)\s+or\s+a\s+jp\s+)z", r"\g<1>nz"),
    (r"(jp\s+z,lx_syntax\s+ld\s+hl,)150", r"\g<1>149"),
    (r"ld\s+\(hl\),0(\s+jp\s+lx_scan\b)", r"ld (hl),1\1"),
    (r"(cp\s+)0x7d(\s+jr\s+lx_end_test)", r"\g<1>0x7c\2"),
    (r"(lx_line:\s+inc\s+hl\s+)inc\s+hl", r"\1nop"),
    (r"(lx_end_test:\s+jr\s+)nz", r"\g<1>z"),
    (r"ld\s+\(hl\),0(\s+jr\s+lx_none)", r"ld (hl),1\1"),
    (r"(lx_body:\s+ld\s+hl,)156", r"\g<1>155"),
    (r"(dec\s+a\s+jr\s+)z(,lx_cmd\b)", r"\g<1>nz\2"),
    (r"(inc\s+a\s+jr\s+)nz(,lx_none)", r"\g<1>z\2"),
    (r"(cp\s+)0x5b(\s+jr\s+z,lx_cmd_open)", r"\g<1>0x5c\2"),
    (r"(cp\s+)33(\s+jr\s+c,lx_none)", r"\g<1>32\2"),
    (r"(ld\s+\(hl\),)2(\s+ld\s+l,4)", r"\g<1>3\2"),
    (r"(ld\s+l,)4", r"\g<1>0"),
    (r"inc\s+\(hl\)(\s+jr\s+lx_none)", r"nop\1"),
    (r"(cp\s+)0x5d(\s+jr\s+nz,lx_none)", r"\g<1>0x5c\2"),
    (r"dec\s+\(hl\)(\s+lx_none:)", r"nop\1"),
    (r"(lx_none:\s+ld\s+l,)0", r"\g<1>1"),
    (r"(ld\s+bc,)14", r"\g<1>13"),
    (r"(cpir\s+ld\s+c,a\s+jr\s+)z", r"\g<1>nz"),
    (r"(ld\s+h,)15", r"\g<1>14"),
    (r"ld\s+l,c(\s+push\s+hl)", r"ld l,b\1"),
    (r"ld\s+b,l(\s+bit)", r"ld b,0\1"),
    (r"(bit\s+)7(,l)", r"\g<1>0\2"),
    (r"(bit\s+7,l\s+ret\s+)nz", r"\g<1>z"),
    (r"(cp\s+)0x2e", r"\g<1>0x2f"),
    (r"(cp\s+)0x2a", r"\g<1>0x2b"),
    (r"(cp\s+)0x5b(\s+jr\s+z,lx_tag)", r"\g<1>0x5c\2"),
    (r"(cp\s+)0x24", r"\g<1>0x25"),
    (r"(ld\s+hl,)148", r"\g<1>147"),
    (
        r"ld\s+\(hl\),0(\s+inc\s+hl\s+inc\s+hl\s+ld\s+\(hl\),1\s+jr\s+lx_append)",
        r"ld (hl),2\1",
    ),
    (r"(ld\s+\(hl\),)1(\s+jr\s+lx_append)", r"\g<1>2\2"),
    (r"(lx_dot:\s+ld\s+hl,)159", r"\g<1>158"),
    (
        r"(lx_dot:\s+ld\s+hl,159\s+add\s+hl,de\s+ld\s+a,\(hl\)\s+or\s+a\s+jp\s+)z",
        r"\g<1>nz",
    ),
    (r"(lx_star:\s+ld\s+hl,)159", r"\g<1>158"),
    (
        r"(lx_star:\s+ld\s+hl,159\s+add\s+hl,de\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)nz",
        r"\g<1>z",
    ),
    (r"(ld\s+hl,)154", r"\g<1>155"),
    (r"(and\s+)0xfb", r"\g<1>0xff"),
    (r"(and\s+0xfb\s+jr\s+)nz", r"\g<1>z"),
    (r"(dec\s+hl\s+ld\s+\(hl\),)4(\s+ld\s+l,2)", r"\g<1>3\2"),
    (r"(ld\s+l,)2", r"\g<1>3"),
    (r"dec\s+b(\s+ret\s+nz)", r"inc b\1"),
    (r"dec\s+l(\s+ret\s+lx_bad_result:)", r"nop\1"),
    (r"(lx_bad_result:\s+ld\s+a,)0xfb", r"\g<1>0xfa"),
    (r"(lx_tag:\s+ld\s+hl,)158", r"\g<1>157"),
    (
        r"(lx_tag:\s+ld\s+hl,158\s+add\s+hl,de\s+ld\s+a,\(hl\)\s+or\s+a\s+jp\s+)nz",
        r"\g<1>z",
    ),
    (r"(ld\s+hl,)149", r"\g<1>148"),
    (r"ld\s+\(hl\),a(\s+inc\s+hl\s+ld\s+\(hl\),5)", r"nop\1"),
    (r"(ld\s+\(hl\),)5", r"\g<1>6"),
    (r"(ld\s+hl,)161", r"\g<1>160"),
    (r"(ld\s+hl,161\s+add\s+hl,de\s+ld\s+\(hl\),)1", r"\g<1>2"),
    (r"(lx_nag_open:\s+call\s+lx_moved\s+dec\s+hl\s+dec\s+hl\s+)dec\s+hl", r"\1nop"),
    (r"ld\s+\(hl\),a(\s+dec\s+hl\s+ld\s+\(hl\),a)", r"nop\1"),
    (r"(ld\s+\(hl\),a\s+dec\s+hl\s+)ld\s+\(hl\),a", r"\1nop"),
    (r"(ld\s+hl,150\s+add\s+hl,de\s+ld\s+\(hl\),)4", r"\g<1>3"),
    (r"(lx_moved:\s+ld\s+hl,)157", r"\g<1>156"),
    (r"(jr\s+)z(,lx_not_moved)", r"\g<1>nz\2"),
    (r"(lx_not_moved\s+inc\s+hl\s+)inc\s+hl", r"\1nop"),
    (r"(or\s+a\s+ret\s+)z", r"\g<1>nz"),
    (r'(DEFM\s+)"\{\};\(\)\[\]\$\*\."', r'\1"{};()[]$*,"'),
    (r'(DEFM\s+)" "', r'\1"!"'),
    (r"(DEFB\s+9,\s*13,\s*)10", r"\g<1>11"),
    (r"(lx_bom_dispatch:\s+ld\s+a,\(hl\)\s+cp\s+)10", r"\g<1>12"),
    (r"(cp\s+10\s+jr\s+)z(,lx_bom1)", r"\g<1>nz\2"),
    (r"(cp\s+)11(\s+jr\s+z,lx_bom2)", r"\g<1>12\2"),
    (r"(cp\s+11\s+jr\s+)z(,lx_bom2)", r"\g<1>nz\2"),
    (r"(cp\s+11\s+jr\s+z,lx_bom2\s+or\s+a\s+jp\s+)nz", r"\g<1>z"),
    (r"(ld\s+a,c\s+cp\s+)0xef", r"\g<1>0xee"),
    (r"(cp\s+0xef\s+jp\s+)nz", r"\g<1>z"),
    (r"(ld\s+a,\(de\)\s+)dec\s+a", r"\1nop"),
    (r"(or\s+\(hl\)\s+jp\s+)nz(,lx_scan_real)", r"\g<1>z\2"),
    (r"(lx_bom1:\s+ld\s+a,c\s+cp\s+)0xbb", r"\g<1>0xbc"),
    (r"(cp\s+0xbb\s+jp\s+)nz(,lx_syntax)", r"\g<1>z\2"),
    (r"(lx_bom2:\s+ld\s+a,c\s+cp\s+)0xbf", r"\g<1>0xbe"),
    (r"(cp\s+0xbf\s+jp\s+)nz(,lx_syntax)", r"\g<1>z\2"),
    (
        r"ld\s+\(hl\),0(\s+inc\s+hl\s+inc\s+hl\s+ld\s+\(hl\),1\s+ld\s+l,0)",
        r"ld (hl),1\1",
    ),
    (r"(inc\s+hl\s+inc\s+hl\s+ld\s+\(hl\),)1(\s+ld\s+l,0)", r"\g<1>0\2"),
    (r"(ld\s+hl,150\s+add\s+hl,de\s+ld\s+\(hl\),)10", r"\g<1>11"),
)


# --- T-states ----------------------------------------------------------------


def ticks(vector: Vector, mem: bytes, stream: bytes, stub: bool = False) -> int:
    image = bytearray(vector.original)

    def patch(label: str, value: bytes) -> None:
        offset = vector.address(label) - 0x8000
        image[offset : offset + len(value)] = value

    patch("t_state", mem)
    patch("t_corpus", stream)
    patch("t_left", len(stream).to_bytes(2, "little"))
    if stub:
        patch("t_func", vector.address("t_stub").to_bytes(2, "little"))
    return measure_ticks(vector, image, "test_start", 100_000_000)[0]


# Movetext only (the timing loop plays no tag feed), one result at the end.
TIMING_CORPUS = (
    FISCHER.split(b"\n\n", 1)[1].replace(b"1/2-1/2\n", b"\n")
    + LICHESS.split(b"\r\n\r\n", 1)[1]
)


def timing_paths(rng: random.Random) -> list[tuple[str, bytes, bytes]]:
    paths = [
        ("scan space", scan(rng), b" "),
        ("token byte", token(rng, b"Nb"), b"d"),
        ("token start", scan(rng), b"e"),
        ("move end", token(rng, b"Nbd7"), b" "),
        ("number end", token(rng, b"12"), b"."),
        ("comment byte", scan(rng, state=2, nag_digits=2), b"x"),
        ("NAG digit", scan(rng, state=4, nag_digits=1, nag_value=1), b"4"),
    ]
    return [(name, bytes(mem), stream) for name, mem, stream in paths]


# Overlay target defines with the Makefile's SDCC allocation budget
# (MAX_ALLOCS_PER_NODE), which OVERLAY_FLAGS leaves out, so the C sizes are
# the linked ones.
BUDGET = "-Cs--max-allocs-per-node50000"
OVERLAY_TARGETS = (
    ("Classic", (BUDGET, "-DNETCHESSZX_HIGH_SCRATCH")),
    ("Next", (BUDGET, "-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    *((label, (BUDGET, *defines)) for label, _, defines in SPXN_TARGETS),
)


def per_byte(vector: Vector) -> tuple[int, list[str]]:
    """T-states per byte over TIMING_CORPUS from init, and per path."""
    rng = random.Random(SEED ^ 0x55)
    mem = bytes(init(rng))
    corpus = (
        ticks(vector, mem, TIMING_CORPUS) - ticks(vector, mem, TIMING_CORPUS, True)
    ) // len(TIMING_CORPUS)
    paths = [
        f"{name} {ticks(vector, state, stream) - ticks(vector, state, stream, True)}"
        for name, state, stream in timing_paths(rng)
    ]
    return corpus, paths


def main() -> None:
    cases, probe = all_cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_pgn_lex_") as directory:
        tmp = Path(directory)
        for target, defines in OVERLAY_TARGETS:
            asm_module = module_text(defines, tmp, f"asm_{target}")
            c_module = module_text((*defines, "-DPGN_LEX_ASM=0"), tmp, f"c_{target}")
            asm_fn = function_text(asm_module)
            assert "lx_delims:" in asm_fn and "___sdcc_enter_ix" not in asm_fn
            assert "_netchesszx_asm_" not in asm_fn, "peephole rewrote the ASM"
            assert "lx_" not in c_module and "\n_pgn_token_delim:" in c_module
            assert "\n_pgn_token_delim:" not in asm_module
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
            asm_size = asm_vector.address("module_end") - asm_vector.address(
                f"_{FUNCTION}"
            )
            c_size = c_vector.address("module_end") - c_vector.address(
                "_pgn_token_delim"
            )
            c_lex = c_vector.address("module_end") - c_vector.address(f"_{FUNCTION}")
            modules = [
                v.address("module_end") - v.address("module_start")
                for v in (asm_vector, c_vector)
            ]
            assert asm_size + 150 <= c_size and modules[0] + 150 <= modules[1]
            asm_depth, c_depth = deepest_feed(got), deepest_feed(want)
            print(
                f"[OK] {target} PGN_TEXT {FUNCTION}: ASM = C on {len(cases)} streams, "
                f"{steps} bytes, {len(BRANCHES)} branches, stack no deeper (ASM "
                f"{asm_depth} B, C {c_depth} B), {caught} mutants caught; "
                f"ASM {asm_size} B, C {c_size} B (lex {c_lex} B + token_delim); "
                f"module ASM {modules[0]} B, C {modules[1]} B"
            )
            asm_ticks = build(tmp, f"ticks_asm_{target}", asm_module, TICKS_HARNESS)
            c_ticks = build(tmp, f"ticks_c_{target}", c_module, TICKS_HARNESS)
            asm_corpus, asm_paths = per_byte(asm_ticks)
            c_corpus, c_paths = per_byte(c_ticks)
            print(
                f"  T-states per byte, ASM/C: corpus ({len(TIMING_CORPUS)} B) "
                f"{asm_corpus}/{c_corpus}; "
                + ", ".join(
                    f"{a.rsplit(' ', 1)[0]} {a.rsplit(' ', 1)[1]}/{c.rsplit(' ', 1)[1]}"
                    for a, c in zip(asm_paths, c_paths)
                )
            )


if __name__ == "__main__":
    main()
