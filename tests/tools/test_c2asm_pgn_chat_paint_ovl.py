#!/usr/bin/env python3
"""Run chat_paint (src/spectrum/overlay/pgn_san_ovl.c, PGN_SAN overlay) as
hand-written Z80 (PGN_CHAT_PAINT_ASM, chat_scan and study_chat_clear folded
in) and as its C reference (-DPGN_CHAT_PAINT_ASM=0, which keeps the ASM
kernels) on the same study arenas, Classic and Next.

Per case: the return value, the whole arena with 16 guard bytes each side,
and every render/clear call (its arguments and CHAT line) must match; the C
must also match a Python model of the C. The stack pointer at every stubbed
call and the 0xA5 low-water mark are no deeper for the ASM; IX, IY and SP
are preserved. Seeded mutants of the ASM must all fail. Linked for real:
chat_read_valid, chat_row, chat_put, panel_move (module) and
spectrum_append_text/u16 (asm/spectrum/text.asm)."""

from __future__ import annotations

import random
import re
import subprocess
import tempfile
from pathlib import Path

from c2asm_vectors import SPXN_TARGETS, compile_module
from asm_harness import (
    ROOT,
    assemble_vector,
    execute_vector,
    required_tool,
    sdcc_ix_helpers,
    symbol_address,
)

SOURCE = ROOT / "src/spectrum/overlay/pgn_san_ovl.c"

GUARD = 16
ARENA = 462  # sizeof(spectrum_study_t): 459, or 461 with the Classic RAM cache
REGION = GUARD + ARENA + GUARD
EV, EV_MAX = 36, 8  # tag, SP, HL, 31 bytes
RES = 4 + EV_MAX * EV + REGION  # L, low-water SP, events, arena
BATCH = 18
RESULTS = 0xB400
LOW_START = 0xFD00
SEED = 0xC4A7

# spectrum_study_t / study_chat_t offsets (the ASM checks them in C).
SRC_END, IO_OFFSET, CURSOR, REQUEST, OWNER = 176, 180, 196, 198, 199
RESULT, IO_OP, IO_LEN, KIND, PGN_OP, SAN_MODE = 202, 204, 205, 208, 209, 215
S, INPUT, CHAT = 267, 347, 439
NOTE_ROW = 458  # after ram_bytes: main() reads the target's offset
ROW, POS, BRK, CMD, STOP, LINE, TEXT = (
    S + 15,
    S + 16,
    S + 17,
    S + 18,
    S + 19,
    S + 20,
    S + 23,
)
FRESH, SHOWN, WRAP = 4, 8, 16

HARNESS = r"""
SECTION code_user
EXTERN _spectrum_append_text, _spectrum_append_u16, ___sdcc_enter_ix

test_start:
    ld sp,0xff00
    ld hl,h_cases
    ld (h_case),hl
    ld hl,RESULTS
    ld (h_res),hl
h_loop:
    ld a,(h_count)
    or a
    jp z,h_end
    dec a
    ld (h_count),a
    ld hl,(h_case)
    ld de,REGION_START
    ld bc,REGION
    ldir
    ld (h_case),hl
    ld hl,(h_res)
    ld de,4
    add hl,de
    ld (h_ev),hl
    xor a
    ld (h_evn),a
    ld hl,LOW_START
    ld de,LOW_START + 1
    ld bc,0xff00 - LOW_START - 1
    ld (hl),0xa5
    ldir
    ld ix,0x1234
    ld iy,0x5c3a
    ld bc,0x3c4d
    ld de,0x5e6f
    ld hl,0x7a8b
    ld a,0x9c
    scf
h_call:
    call _chat_paint
h_back:
    ld a,l
    ld (h_ret),a
    ld (h_sp),sp
    ld hl,(h_sp)
    ld de,0xff00
    or a
    sbc hl,de
    ld a,0xe1
    jp nz,h_fail
    push ix
    pop hl
    ld de,0x1234
    or a
    sbc hl,de
    ld a,0xe2
    jp nz,h_fail
    push iy
    pop hl
    ld de,0x5c3a
    or a
    sbc hl,de
    ld a,0xe3
    jp nz,h_fail
    ld hl,LOW_START
h_low:
    ld a,(hl)
    cp 0xa5
    jr nz,h_low_done
    inc hl
    jr h_low
h_low_done:
    ex de,hl
    ld hl,(h_res)
    ld a,(h_ret)
    ld (hl),a
    inc hl
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld a,(h_evn)
    ld (hl),a
    ld hl,(h_res)
    ld de,4 + EV_MAX * EV
    add hl,de
    ex de,hl
    ld hl,REGION_START
    ld bc,REGION
    ldir
    ld hl,(h_res)
    ld de,RES
    add hl,de
    ld (h_res),hl
    jp h_loop
h_end:
    xor a
h_fail:
    ld (test_result),a
test_done:
    jp test_done

; spectrum_render_ikkle_abs_at(spec) __z88dk_fastcall: log SP, HL, 31 bytes.
_spectrum_render_ikkle_abs_at:
    ld (h_spv),sp
    ld (h_hl),hl
    ld a,1
    call h_event
    ld hl,(h_hl)
    ld bc,31
    ldir
    jr h_clobber
; A = first scanline, B = scanlines: logged as HL.
clear_right_pixel_band_abs:
    ld (h_spv),sp
    ld h,a
    ld l,b
    ld (h_hl),hl
    ld a,2
    call h_event
h_clobber:
    ld bc,0x1f2e
    ld de,0x3d4c
    ld hl,0x5b6a
    ld a,0x79
    or a
    ret
; A = tag: logs tag, SP, HL; DE = the event's payload.
h_event:
    ld c,a
    ld a,(h_evn)
    cp EV_MAX
    ld a,0xe4
    jp nc,h_fail
    ld hl,h_evn
    inc (hl)
    ld hl,(h_ev)
    ld (hl),c
    inc hl
    ld de,(h_spv)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld de,(h_hl)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    push hl
    ld de,EV - 5
    add hl,de
    ld (h_ev),hl
    pop de
    ret
h_trap:
    ld a,0xee
    jp h_fail

h_case: defw 0
h_res: defw 0
h_ev: defw 0
h_evn: defb 0
h_ret: defb 0
h_sp: defw 0
h_spv: defw 0
h_hl: defw 0
test_result: defb 255
h_count: defb 0
"""


def module_text(defines: tuple[str, ...], tmp: Path, name: str) -> str:
    """The compiled module as one assembler block (the harness supplies the
    externals)."""
    text = compile_module(SOURCE, tmp / f"{name}.asm", defines)
    keep = []
    for line in text.splitlines():
        word = line.strip().split(None, 1)[0] if line.strip() else ""
        if word in (
            "SECTION",
            "EXTERN",
            "GLOBAL",
            "PUBLIC",
        ) or line.lstrip().startswith(";"):
            continue
        keep.append(line)
    return "\n".join(keep) + "\n"


def frame_helpers() -> str:
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    return kernels[
        kernels.index("_netchesszx_asm_ld_hl_ix4:") : kernels.index(
            "; Fixed RESTORE RS state kernel."
        )
    ]


class Paint:
    """One assembled harness around a compiled module."""

    def __init__(self, tmp: Path, name: str, module: str, defines: list[str]):
        ws = int(
            re.search(r"defc\s+_spectrum_study_ws\s*=\s*(0x[0-9a-f]+)", module).group(
                1
            ),
            16,
        )
        self.ws = ws
        equ = (
            f"REGION_START EQU 0x{ws - GUARD:04x}\nREGION EQU {REGION}\n"
            f"EV EQU {EV}\nEV_MAX EQU {EV_MAX}\nRES EQU {RES}\n"
            f"RESULTS EQU 0x{RESULTS:04x}\nLOW_START EQU 0x{LOW_START:04x}\n"
        )
        body = (
            equ
            + HARNESS
            + "h_mod:\n"
            + module
            + "h_mod_end:\n"
            + frame_helpers()
            + f"h_cases: defs {BATCH * REGION}\n"
        )
        assembler = required_tool("z80asm")
        traps: list[str] = []
        self.binary = tmp / f"{name}.bin"
        harness = tmp / f"{name}_harness.asm"
        for _ in range(4):
            harness.write_text(
                body
                + "".join(f"{t}:\n" for t in traps)
                + "    jp h_trap\n" * bool(traps),
                encoding="ascii",
            )
            try:
                self.map = assemble_vector(
                    assembler,
                    harness,
                    [
                        ROOT / "asm/spectrum/text.asm",
                        ROOT / "tests/spectrum/session_reply_copyz_stub.asm",
                        *sdcc_ix_helpers(assembler),
                    ],
                    self.binary,
                    [*defines, "__SDCC_IX"],
                )
                break
            except AssertionError as error:
                missing = sorted(
                    set(re.findall(r"undefined symbol:? (\w+)", str(error)))
                )
                assert missing and not set(missing) & set(traps), str(error)
                traps += missing
        else:
            raise AssertionError("unresolved symbols persist")
        self.image = self.binary.read_bytes()
        assert 0x8000 + len(self.image) <= RESULTS
        assert RESULTS + BATCH * RES <= LOW_START

    def address(self, label: str) -> int:
        return symbol_address(self.map, label)

    def run(self, batch: list[bytes]) -> list[bytes]:
        image = bytearray(self.image)
        count = self.address("h_count") - 0x8000
        cases = self.address("h_cases") - 0x8000
        image[count] = len(batch)
        image[cases : cases + len(batch) * REGION] = b"".join(batch)
        self.binary.write_bytes(image)
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"), self.binary, self.map, counter=200_000_000
        )
        assert result == 0 and pc == self.address("test_done"), (hex(result), output)
        ram = self.binary.with_suffix(".ram").read_bytes()
        return [
            ram[RESULTS + i * RES : RESULTS + (i + 1) * RES] for i in range(len(batch))
        ]


# --- Model of the C (with the production chat_put/chat_scan kernels) ------------


def model(
    region: bytes, ws: int
) -> tuple[bytes, list[tuple[int, int, bytes]], set[str]]:
    mem = bytearray(region) + bytes(1024)  # RAM past the arena stays zero
    events: list[tuple[int, int, bytes]] = []
    seen: set[str] = set()

    def g(o: int) -> int:
        return mem[GUARD + o]

    def s(o: int, v: int) -> None:
        mem[GUARD + o] = v & 0xFF

    def chat_row() -> None:
        s(LINE, g(ROW) * 6 + 110)
        events.append((1, ws + LINE, bytes(mem[GUARD + LINE : GUARD + LINE + 31])))
        s(ROW, g(ROW) + 1)

    def chat_put(char: int) -> None:
        pos = g(POS)
        if char == 32:
            if g(LINE + 2 + pos) == 32:
                seen.add("put_double_blank")
                return
            s(BRK, pos)
            if pos == 27:
                seen.add("put_blank_at_end")
                return
        elif pos == 27:
            brk = g(BRK)
            s(TEXT + brk, 0)
            chat_row()
            pos = 0
            if brk < 26:
                seen.add("wrap_carry")
                for i in range(26 - brk):
                    mem[GUARD + TEXT + i] = mem[GUARD + TEXT + brk + 1 + i]
                pos = 26 - brk
            else:
                seen.add("wrap_cut")
            s(BRK, 27)
        s(TEXT + pos, char)
        s(POS, pos + 1)

    def scan(src: int, left: int) -> int:
        n = left & 0xFF
        if not n:
            seen.add("scan_none")
        for _ in range(n):
            c = mem[GUARD + src]
            src += 1
            if not g(KIND):
                a = c & 0x7F
                if c & 0x80:
                    seen.add("stj2_bit7")
            else:
                stop = g(STOP)
                if stop == c:
                    seen.add("scan_stop")
                    return 1
                if stop == 10 and c == 13:
                    seen.add("scan_cr")
                    return 1
                if g(CMD):
                    seen.add("cmd_close" if c == 0x5D else "cmd_skip")
                    if c == 0x5D:
                        s(CMD, 0)
                    continue
                if c == 0x5B:
                    seen.add("cmd_open")
                    s(CMD, 1)
                    continue
                a = c
            if a >= 127:
                seen.add("scan_high")
                continue
            if a < 33:
                if not g(POS):
                    seen.add("scan_lead_blank")
                    continue
                seen.add("scan_blank")
                a = 32
            if a in (33, 126):
                seen.add(f"emit_{a}")
            chat_put(a)
            if g(ROW) == 9:
                seen.add("scan_full")
                return 2
        seen.add("scan_all")
        return 0

    def append(at: int, text: bytes) -> int:
        mem[GUARD + at : GUARD + at + len(text) + 1] = text + b"\0"
        return at + len(text)

    def panel_move(at: int, san: int) -> None:
        if san and g(S + 7):
            seen.add("san_text")
            r = S + 7
            while g(r):
                s(at, g(r))
                at += 1
                r += 1
            return
        seen.add("san_coords")
        lo, hi = g(S), g(S + 1)
        for sq in (lo & 63, ((lo >> 6) | (hi << 2)) & 63):
            s(at, 97 + (sq & 7))
            s(at + 1, 56 - (sq >> 3))
            at += 2
        promo = (hi >> 4) & 7
        if 1 <= promo <= 4:
            seen.add("san_promo")
            s(at, b"qrbn"[promo - 1])

    def body() -> str:
        got = g(IO_LEN)
        left, src = got, INPUT
        if not g(RESULT):
            seen.add("result0")
            s(RESULT, 0)
            return "done"
        end = int.from_bytes(mem[GUARD + SRC_END : GUARD + SRC_END + 4], "little")
        offset = int.from_bytes(
            mem[GUARD + IO_OFFSET : GUARD + IO_OFFSET + 4], "little"
        )
        if g(IO_OP):
            seen.add("valid_op")
        elif got >= 64:
            seen.add("valid_full")
        elif (end - offset) & 0xFFFFFFFF == got:
            seen.add("valid_eof")
        else:
            seen.add("invalid_read")
            s(RESULT, 0)
            return "done"
        if g(CHAT) & FRESH:
            seen.add("fresh")
            s(PGN_OP, 2)
            s(REQUEST, 12)
            return "ret"
        if not g(KIND) and got:
            left = g(INPUT)
            if g(INPUT + 1) != 0x81:
                seen.add("stj2_bad_magic")
            elif left > 32:
                seen.add("stj2_bad_left")
            elif got < 2 + ((left + 1) & 0xFE):
                seen.add("stj2_bad_got")
            else:
                seen.add("stj2_header")
                src += 2
                left = left
            if "stj2_header" not in seen:
                s(RESULT, 0)
                return "done"
        if not g(CHAT) & WRAP:
            seen.add("first")
            s(ROW, g(NOTE_ROW))
            if g(CHAT) & SHOWN:
                seen.add("clear")
                y = (g(ROW) * 6 + 110) & 0xFF
                events.append((2, (y << 8) | ((168 - y) & 0xFF), bytes(31)))
            s(CHAT, g(CHAT) & ~SHOWN)
            if not got:
                seen.add("got0")
                return "done"
            s(CHAT, g(CHAT) | WRAP | SHOWN)
            s(LINE + 1, 37)
            s(LINE + 2, 7)
            s(BRK, 27)
            s(CMD, 0)
            seen.add("stop_eol" if g(S + 3) & 0x80 else "stop_brace")
            s(STOP, 10 if g(S + 3) & 0x80 else 0x7D)
            mem[GUARD + TEXT : GUARD + TEXT + 27] = bytes(27)
            append(TEXT, b"COMMENT")
            cursor = g(CURSOR) | g(CURSOR + 1) << 8
            if cursor:
                seen.add("cursor_odd" if cursor & 1 else "cursor_even")
                if cursor == 0xFFFF:
                    seen.add("cursor_wrap")
                s(TEXT + 7, 32)
                san = g(SAN_MODE)
                at = append(TEXT + 8, str(((cursor + 1) & 0xFFFF) >> 1).encode())
                at = append(at, b". " if cursor & 1 else b"... ")
                panel_move(at, san)
            else:
                seen.add("cursor0")
            chat_row()
            s(POS, 0)
        else:
            seen.add("continue")
        c = scan(src, left)
        if c == 1:
            return "end"
        if c == 2:
            return "done"
        if g(KIND):
            if got == 64:
                seen.add("more")
                total = offset + 64
                carries = 0
                if (offset & 0xFF) + 64 > 0xFF:
                    carries = 1
                    while carries < 4 and (offset >> 8 * carries) & 0xFF == 0xFF:
                        carries += 1
                seen.add(f"carry{carries}")
                mem[GUARD + IO_OFFSET : GUARD + IO_OFFSET + 4] = (
                    total & 0xFFFFFFFF
                ).to_bytes(4, "little")
                s(IO_OP, 0)
                s(REQUEST, 3)
                return "ret"
            seen.add("result_eol" if g(STOP) == 10 else "result_other")
            s(RESULT, int(g(STOP) == 10))
        else:
            seen.add("stj2_end")
        return "end"

    exit_ = body()
    if exit_ == "end":
        s(TEXT + g(POS), 0)
        chat_row()
    if exit_ in ("end", "done"):
        s(CHAT, g(CHAT) & ~WRAP)
        s(OWNER, 1)
        s(REQUEST, 1)
    return bytes(mem[:REGION]), events, seen


BRANCHES = {
    "result0",
    "valid_op",
    "valid_full",
    "valid_eof",
    "invalid_read",
    "fresh",
    "stj2_bad_magic",
    "stj2_bad_left",
    "stj2_bad_got",
    "stj2_header",
    "first",
    "continue",
    "clear",
    "got0",
    "stop_eol",
    "stop_brace",
    "cursor0",
    "cursor_odd",
    "cursor_even",
    "cursor_wrap",
    "san_text",
    "san_coords",
    "san_promo",
    "scan_none",
    "scan_stop",
    "scan_cr",
    "cmd_open",
    "cmd_close",
    "cmd_skip",
    "scan_high",
    "scan_lead_blank",
    "scan_blank",
    "scan_full",
    "scan_all",
    "stj2_bit7",
    "put_double_blank",
    "put_blank_at_end",
    "wrap_carry",
    "wrap_cut",
    "more",
    "carry0",
    "carry1",
    "carry2",
    "carry3",
    "carry4",
    "result_eol",
    "result_other",
    "stj2_end",
    "emit_33",
    "emit_126",
}


# --- Cases ------------------------------------------------------------------------

WORDS = (
    b"Nice",
    b"move",
    b"the",
    b"knight",
    b"e4!",
    b"+=",
    b"(0.35)",
    b"Black",
    b"resigns",
    b"zugzwang,",
    b"a",
    b"bb",
    b"ccc",
    b"longwordwithoutanyspace",
    b"exd5",
    b"O-O",
)


def note_text(rng: random.Random, size: int, kind: int) -> bytes:
    out = bytearray()
    while len(out) < size:
        pick = rng.random()
        if pick < 0.55:
            out += rng.choice(WORDS)
        elif pick < 0.75:
            out += b" " * rng.randint(1, 3)
        elif pick < 0.82:
            out += rng.choice((b"\t", b"\r\n", b"\n", b"\x01", b" \x1f"))
        elif pick < 0.88 and kind:
            out += b"[%clk 0:01:02]" if rng.random() < 0.7 else b"[%eval"
        elif pick < 0.92:
            out += bytes((rng.randrange(127, 256),))
        elif pick < 0.95 and kind:
            out += rng.choice((b"}", b"\r", b"]", b"["))
        else:
            out += bytes((rng.randrange(256),))
    return bytes(out[:size])


def arena(rng: random.Random, **f) -> bytes:
    """A random arena (guards included) with the given fields set."""
    m = bytearray(rng.randbytes(REGION))

    def s(o: int, v: int) -> None:
        m[GUARD + o] = v & 0xFF

    def put(o: int, data: bytes) -> None:
        m[GUARD + o : GUARD + o + len(data)] = data

    kind = f.get("kind", rng.choice((0, 1, 1, 0x40)))
    got = f.get("got", rng.choice((0, 1, 5, 17, 33, 63, 64, 64, rng.randrange(65))))
    s(RESULT, f.get("result", rng.choice((1, 1, 1, 0x80, 0))))
    s(IO_OP, f.get("io_op", 0 if rng.random() < 0.9 else rng.randrange(1, 256)))
    s(IO_LEN, got)
    s(KIND, kind)
    offset = f.get(
        "offset",
        rng.choice(
            (
                0,
                0x3F,
                0xC0,
                0xFFC0,
                0xFFFFC0,
                0xFFFFFFC0,
                0x12FF34C1,
                rng.randrange(1 << 32),
            )
        ),
    )
    put(IO_OFFSET, offset.to_bytes(4, "little"))
    end = (
        offset
        + got
        + f.get(
            "end_delta", 0 if rng.random() < 0.9 else rng.choice((1, -1, 256, 1 << 16))
        )
    )
    put(SRC_END, (end & 0xFFFFFFFF).to_bytes(4, "little"))
    chat = f.get(
        "chat",
        rng.randrange(256) & ~FRESH if rng.random() < 0.95 else rng.randrange(256),
    )
    s(CHAT, chat)
    s(NOTE_ROW, f.get("note_row", rng.choice((0, 4, 5, 5, 6, 7, 8, rng.randrange(12)))))
    put(
        CURSOR,
        f.get(
            "cursor",
            rng.choice((0, 1, 2, 9, 10, 99, 0xFFFF, 0xFFFE, rng.randrange(1 << 16))),
        ).to_bytes(2, "little"),
    )
    s(SAN_MODE, f.get("san_mode", rng.choice((0, 1, 0x80))))
    entry = bytearray(rng.randbytes(15))
    san = f.get(
        "san", rng.choice((b"", b"e4", b"Nf3", b"exd5", b"e8=Q#", b"Rae1+", None))
    )
    if san is not None:
        entry[7:15] = (san + bytes(8))[:8]
    else:
        entry[7:15] = bytes(rng.randrange(33, 127) for _ in range(8))
    if "eol" in f:
        entry[3] = (entry[3] & 0x7F) | (0x80 if f["eol"] else 0)
    put(S, bytes(entry))
    # The note wrapper's state, used when WRAP is set.
    s(ROW, f.get("row", rng.choice((0, 3, 5, 7, 8, 8, rng.randrange(12)))))
    pos = f.get(
        "pos", rng.choice((0, 1, 10, 26, 27, 27, rng.randrange(28), rng.randrange(41)))
    )
    s(POS, pos)
    s(
        BRK,
        f.get(
            "brk",
            rng.choice((27, 27, 0, 5, 25, 26, rng.randrange(28), rng.randrange(41))),
        ),
    )
    s(CMD, f.get("cmd", rng.choice((0, 0, 1))))
    s(STOP, f.get("stop", rng.choice((10, 0x7D, 0x7D, rng.randrange(256)))))
    line = bytearray(note_text(rng, 31, 1))
    for i in range(27):
        if line[3 + i] < 32 or line[3 + i] > 126:
            line[3 + i] = 32
    if rng.random() < 0.3:
        line[2] = 32
    put(LINE, bytes(line))
    data = bytearray(f.get("input", note_text(rng, 64, kind)))
    data += rng.randbytes(max(0, 64 - len(data)))
    if not kind and "left" in f:
        data[0] = f["left"]
        data[1] = f.get("magic", 0x81)
    elif not kind and rng.random() < 0.8:
        left = (
            rng.choice((0, 1, 2, 30, 31, 32, 33, rng.randrange(256)))
            if rng.random() < 0.3
            else min(32, max(0, got - 2))
        )
        data[0] = left
        data[1] = 0x81 if rng.random() < 0.9 else rng.randrange(256)
    put(INPUT, bytes(data[:64]))
    return bytes(m)


def cases() -> tuple[list[bytes], int]:
    """Directed cases first (the mutant probe), then random arenas."""
    rng = random.Random(SEED)
    plain = dict(io_op=0, end_delta=0, result=1)
    first = dict(plain, chat=0)
    cont = dict(plain, chat=WRAP | SHOWN)
    msg = b"A long comment that wraps over the panel width, twice or more } tail"
    directed = [
        arena(rng, **dict(plain, result=0)),
        arena(rng, **dict(plain, got=10, end_delta=1)),
        arena(rng, **dict(plain, got=10, end_delta=1, io_op=3, kind=1, chat=WRAP)),
        arena(rng, **dict(plain, got=64, end_delta=5, kind=1, chat=0)),
        arena(rng, **dict(plain, chat=FRESH | SHOWN)),
        arena(rng, **dict(first, kind=0, got=20, left=10, magic=0x80)),
        arena(rng, **dict(first, kind=0, got=40, left=33)),
        arena(rng, **dict(first, kind=0, got=11, left=10)),
        arena(rng, **dict(first, kind=0, got=12, left=10, input=b"..Short STJ2 note")),
        arena(rng, **dict(first, kind=0, got=13, left=11, input=b"..Odd \x8elength!")),
        arena(rng, **dict(first, kind=0, got=2, left=0)),
        arena(rng, **dict(first, kind=0, got=34, left=32, input=b".." + b"x" * 32)),
        arena(rng, **dict(first, kind=1, got=0, chat=SHOWN)),
        arena(rng, **dict(first, kind=0, got=0)),
        arena(rng, **dict(cont, kind=0, got=0)),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=40,
                chat=SHOWN,
                cursor=0,
                eol=False,
                note_row=4,
                input=b"Plain note } rest",
            ),
        ),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=40,
                cursor=1,
                san_mode=1,
                san=b"e4",
                eol=True,
                note_row=5,
                input=b"line comment\r\nnext",
            ),
        ),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=40,
                cursor=2,
                san_mode=0,
                eol=True,
                input=b"line comment\nnext",
            ),
        ),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=40,
                cursor=0xFFFF,
                san_mode=1,
                san=b"",
                input=b"[%clk 1:00:00] after [x] ok }",
            ),
        ),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=50,
                cursor=77,
                san_mode=1,
                san=b"Rae1+",
                note_row=0,
                input=msg,
            ),
        ),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=64,
                cursor=6,
                note_row=8,
                eol=False,
                input=msg + b" and more words to fill",
            ),
        ),
        arena(
            rng,
            **dict(
                first,
                kind=1,
                got=64,
                offset=0x10,
                eol=False,
                note_row=0,
                input=b"word " * 13,
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=64,
                offset=0xF0,
                stop=0x7D,
                row=2,
                pos=3,
                brk=27,
                cmd=0,
                input=b"abc " * 16,
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=64,
                offset=0xFFF0,
                stop=0x7D,
                row=2,
                pos=0,
                cmd=1,
                input=b"]" + b"Xy " * 21,
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=64,
                offset=0xFFFFF0,
                stop=10,
                row=2,
                pos=26,
                brk=10,
                cmd=0,
                input=b"  " + b"q" * 62,
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=64,
                offset=0xFFFFFFF0,
                stop=10,
                row=2,
                pos=27,
                brk=27,
                cmd=0,
                input=b"z" * 64,
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=30,
                stop=10,
                row=1,
                pos=5,
                cmd=0,
                input=b"ends at EOF without a stop char",
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=30,
                stop=0x7D,
                row=1,
                pos=5,
                cmd=0,
                input=b"ends at EOF without a stop char",
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=30,
                stop=0x7D,
                row=8,
                pos=27,
                brk=12,
                cmd=0,
                input=b"overflowing the last row here",
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=30,
                stop=0x7D,
                row=3,
                pos=27,
                brk=27,
                cmd=0,
                input=b" x  y\x7f\xff z~!",
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=0,
                got=30,
                left=28,
                row=3,
                pos=0,
                input=b"..\x80\xc1STJ2 high bits \x8d set \xfe\xa1",
            ),
        ),
        arena(
            rng,
            **dict(
                cont,
                kind=1,
                got=10,
                stop=0x7D,
                row=3,
                pos=10,
                brk=27,
                cmd=0,
                input=b"a  b   c}",
            ),
        ),
    ]
    script = list(directed)
    for _ in range(1300):
        script.append(arena(rng))
    for _ in range(200):  # mostly valid, unfinished notes
        script.append(
            arena(
                rng,
                **dict(
                    plain,
                    kind=rng.choice((0, 1)),
                    chat=rng.choice((0, SHOWN, WRAP | SHOWN)),
                ),
            )
        )
    return script, len(directed)


# --- Comparison -------------------------------------------------------------------


def low(record: bytes) -> int:
    return record[1] | record[2] << 8


def masked(record: bytes) -> bytes:
    out = bytearray(record)
    out[1:3] = b"\0\0"
    for i in range(record[3]):
        out[4 + i * EV + 1 : 4 + i * EV + 3] = b"\0\0"
    return bytes(out)


def compare(asm: list[bytes], c: list[bytes], where: str) -> None:
    for index, (got, want) in enumerate(zip(asm, c)):
        assert masked(got) == masked(want), (where, index)
        assert LOW_START < low(want) <= low(got), (
            where,
            index,
            hex(low(got)),
            hex(low(want)),
        )
        for i in range(want[3]):
            sp = lambda r: r[4 + i * EV + 1] | r[4 + i * EV + 2] << 8
            assert sp(want) <= sp(got), (where, index, i, hex(sp(got)), hex(sp(want)))


def check_model(case: bytes, record: bytes, ws: int) -> set[str]:
    region, events, seen = model(case, ws)
    assert record[0] == 1, case.hex()
    assert record[3] == len(events), (case.hex(), record[3], len(events))
    for i, (tag, hl, payload) in enumerate(events):
        got = record[4 + i * EV : 4 + (i + 1) * EV]
        assert got[0] == tag and got[3] | got[4] << 8 == hl and got[5:] == payload, (
            case.hex(),
            i,
            got.hex(),
            tag,
            hex(hl),
            payload.hex(),
        )
    tail = record[4 + EV_MAX * EV :]
    assert tail == region, (
        case.hex(),
        [hex(i - GUARD) for i in range(REGION) if tail[i] != region[i]],
    )
    return seen


# --- Mutants ----------------------------------------------------------------------

MUTANTS = (
    (r"(ld\s+a,\(_spectrum_study_ws \+ 202\)\n\s+or\s+a\n\s+jr\s+)z", r"\1nz"),
    (r"(call\s+_chat_read_valid\n\s+)dec\s+l", r"\1nop"),
    (r"bit\s+2,\(hl\)", r"bit 1,(hl)"),
    (r"(ld\s+a,)2(\n\s+ld\s+\(_spectrum_study_ws \+ 209\))", r"\g<1>3\2"),
    (r"(ld\s+a,)12", r"\g<1>13"),
    (r"(jr\s+)nz(,pp_header\n\s+or\s+b)", r"\1z\2"),
    (r"(or\s+b\n\s+jr\s+)z(,pp_header)", r"\1nz\2"),
    (r"(cp\s+)0x81", r"\g<1>0x80"),
    (r"(ld\s+a,c\n\s+cp\s+)33", r"\g<1>34"),
    (r"(and\s+)0xfe", r"\g<1>0xff"),
    (r"(cp\s+b\n\s+jr\s+)c(,pp_header)", r"\1nc\2"),
    (r"(ld\s+a,\(hl\)\n\s+)inc\s+hl(\n\s+cp\s+0x81)", r"\1nop\2"),
    (r"bit\s+4,\(hl\)", r"bit 5,(hl)"),
    (r"bit\s+3,\(hl\)", r"bit 4,(hl)"),
    (r"(add\s+a,)110", r"\g<1>111"),
    (r"(ld\s+a,)168", r"\g<1>167"),
    (r"(ld\s+hl,)3(\n\s+add\s+hl,sp)", r"\g<1>2\2"),
    (r"res\s+3,\(hl\)", r"res 2,(hl)"),
    (r"(or\s+)0x18", r"\g<1>0x10"),
    (r"(ld\s+\(hl\),)27", r"\g<1>26"),
    (r"(ld\s+a,)10(\n\s+jr\s+c,pp_stop)", r"\g<1>13\2"),
    (r"(ld\s+a,)0x7d", r"\g<1>0x7e"),
    (r"(ld\s+\(hl\),)37", r"\g<1>36"),
    (r"(ld\s+\(hl\),)7(\n\s+inc\s+hl\n\s+ld\s+b,27)", r"\g<1>6\2"),
    (r"(ld\s+b,)27(\n\s+xor\s+a)", r"\g<1>26\2"),
    (r"(ld\s+\(_chat_put_line \+ )10(\),a)", r"\g<1>11\2"),
    (r"(bit\s+0,l\n\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+de,pp_dots \+ )2", r"\g<1>1"),
    (r"inc\s+hl(\n\s+srl\s+h)", r"nop\1"),
    (r"srl\s+h(\n\s+rr\s+l)", r"srl l\1"),
    (r"(ld\s+hl,_chat_put_line \+ )11", r"\g<1>12"),
    (r"(ld\s+de,_spectrum_study_ws \+ )267(\n\s+push\s+de)", r"\g<1>268\2"),
    (r"xor\s+a(\n\s+ld\s+\(_chat_put_pos\),a\npp_scan:)", r"ld a,1\1"),
    (r"(pp_scan:\n\s+pop\s+de\n\s+pop\s+bc\n\s+push\s+bc\n\s+ld\s+a,)c", r"\1b"),
    (r"(and\s+)0x7f", r"\g<1>0xff"),
    (r"(cp\s+c\n\s+jr\s+)z(,pp_end_pop)", r"\1nz\2"),
    (r"(cp\s+10\n\s+jr\s+)nz(,pp_not_cr)", r"\1z\2"),
    (r"(cp\s+)13", r"\g<1>12"),
    (r"(cp\s+)0x5d", r"\g<1>0x5c"),
    (r"(cp\s+)0x5b", r"\g<1>0x5a"),
    (r"(ld\s+\(hl\),)1(\n\s+jr\s+pp_next)", r"\g<1>2\2"),
    (r"(cp\s+)127", r"\g<1>126"),
    (r"(cp\s+)33(\n\s+jr\s+nc,pp_put)", r"\g<1>32\2"),
    (r"(ld\s+a,\(_chat_put_pos\)\n\s+or\s+a\n\s+jr\s+)z(,pp_next)", r"\1nz\2"),
    (r"(ld\s+a,)32(\npp_put:)", r"\g<1>33\2"),
    (r"(cp\s+)9", r"\g<1>8"),
    (r"(jr\s+z,)pp_full_pop", r"\1pp_end_pop"),
    (
        r"(pp_scanned:\n\s+pop\s+bc\n\s+ld\s+a,\(_chat_scan_kind\)\n\s+or\s+a\n\s+jr\s+)z",
        r"\1nz",
    ),
    (r"(cp\s+)64", r"\g<1>63"),
    (r"(add\s+a,)64", r"\g<1>63"),
    (r"(ld\s+b,)3(\npp_carry:)", r"\g<1>2\2"),
    (r"(inc\s+\(hl\)\n\s+jr\s+)nz(,pp_more)", r"\1z\2"),
    (
        r"(ld\s+a,)3(\n\s+ld\s+\(_spectrum_study_ws \+ 198\),a\n\s+ld\s+l,1)",
        r"\g<1>4\2",
    ),
    (r"(sub\s+)10(\n\s+sub\s+1)", r"\g<1>13\2"),
    (r"(and\s+)1(\n\s+ld\s+\(_spectrum_study_ws \+ 202\),a)", r"\g<1>3\2"),
    (r"(ld\s+h,)0(\n\s+ld\s+de,_chat_put_line \+ 3)", r"\g<1>1\2"),
    (r"(call\s+_chat_row\n\s+)jr\s+pp_done", r"\1nop"),
    (r"res\s+4,\(hl\)", r"res 3,(hl)"),
    (r"(ld\s+\(_spectrum_study_ws \+ )199", r"\g<1>200"),
    (r'(defm\s+")COMMENT"', r'\1COMMENS"'),
    (r'(defm\s+")\.\.\. "', r'\1.. ."'),
    (r"(pp_full_pop:\n\s+)pop\s+af", r"\1nop"),
)


BUDGET = "-Cs--max-allocs-per-node50000"
OVERLAY_TARGETS = (
    # The default Classic build (esp_at, esxdos, divmmc) adds CLASSIC_BOOT,
    # whose RAM cache field moves note_row; other Classic backends do not.
    ("Classic", (BUDGET, "-DNETCHESSZX_HIGH_SCRATCH", "-DNETCHESSZX_CLASSIC_BOOT"), []),
    ("Classic-noboot", (BUDGET, "-DNETCHESSZX_HIGH_SCRATCH"), []),
    (
        "Next",
        (BUDGET, "-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"),
        ["NETCHESSZX_NEXT"],
    ),
    *((label, (BUDGET, *flags), []) for label, _, flags in SPXN_TARGETS),
)


def ticks(vector: Paint, case: bytes) -> int:
    """T-states of one chat_paint call on case, stubbed renders included."""
    image = bytearray(vector.image)
    image[vector.address("h_count") - 0x8000] = 1
    start = vector.address("h_cases") - 0x8000
    image[start:start + REGION] = case
    binary = vector.binary.with_name(vector.binary.stem + "_ticks.bin")
    binary.write_bytes(image)
    run = subprocess.run(
        [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000",
         "-pc", f"{vector.address('test_start'):04x}",
         "-start", f"{vector.address('h_call'):04x}",
         "-end", f"{vector.address('h_back'):04x}",
         "-counter", "10000000", "-output", str(binary.with_suffix(".ram")), str(binary)],
        cwd=binary.parent, capture_output=True, text=True, errors="replace", check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    match = re.search(r"(?:Ticks:\s*)?(\d+)\s*$", run.stdout + run.stderr)
    assert match is not None, f"missing T-state count: {run.stdout}{run.stderr}"
    return int(match.group(1))


def timed() -> list[tuple[str, bytes]]:
    rng = random.Random(SEED + 1)
    base = dict(io_op=0, end_delta=0, result=1, kind=1)
    return [
        ("first paint, 1. e4 + 20-byte note", arena(rng, **dict(
            base, chat=SHOWN, got=40, cursor=1, san_mode=1, san=b"e4", eol=False,
            note_row=4, input=b"A quiet opening move} rest"))),
        ("64-byte note chunk", arena(rng, **dict(
            base, chat=WRAP | SHOWN, got=64, stop=0x7D, row=1, pos=0, brk=27, cmd=0,
            input=b"word " * 13))),
        ("STJ2 30-byte note", arena(rng, **dict(
            base, kind=0, chat=0, got=32, left=30, cursor=8, note_row=5,
            input=b"..Kingside attack with h4-h5 now"))),
    ]


def spans(vector: Paint, module: str) -> dict[str, int]:
    """Bytes from each module function label to the next module label."""
    labels = re.findall(r"^(_\w+):", module, re.M) + ["h_mod_end"]
    where = sorted((vector.address(name), name) for name in labels)
    return {name: nxt - at for (at, name), (nxt, _) in zip(where, where[1:])}


def main() -> None:
    global NOTE_ROW
    with tempfile.TemporaryDirectory(prefix="c2asm_chat_paint_") as directory:
        tmp = Path(directory)
        for target, flags, defines in OVERLAY_TARGETS:
            asm = module_text(flags, tmp, f"asm_{target}")
            c = module_text((*flags, "-DPGN_CHAT_PAINT_ASM=0"), tmp, f"c_{target}")
            symbol = r"defc\s+_(\w+)\s*=\s*(0x[0-9a-f]+)"
            defc = {name: int(value, 16) for name, value in re.findall(symbol, asm)}
            NOTE_ROW = defc["chat_note_row"] - defc["spectrum_study_ws"]
            # The C reads note_row there too.
            assert f"(_spectrum_study_ws+{NOTE_ROW})" in c.replace(" ", ""), target
            script, probe = cases()
            batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
            probe_batches = (probe + BATCH - 1) // BATCH
            assert "pp_scan:" in asm and "_chat_scan:" not in asm
            assert "_study_chat_clear:" not in asm
            assert "pp_" not in c and "_chat_scan:" in c and "_study_chat_clear:" in c
            asm_vector = Paint(tmp, f"asm_{target}", asm, defines)
            c_vector = Paint(tmp, f"c_{target}", c, defines)
            want = [c_vector.run(batch) for batch in batches]
            got = [asm_vector.run(batch) for batch in batches]
            for index in range(len(batches)):
                compare(got[index], want[index], f"{target} batch {index}")
            records = [record for chunk in want for record in chunk]
            seen: set[str] = set()
            for case, record in zip(script, records):
                seen |= check_model(case, record, c_vector.ws)
            assert seen == BRANCHES, (target, BRANCHES - seen, seen - BRANCHES)
            caught = 0
            # Mutants change chat_paint's ASM only.
            head, rest = asm.split("_chat_paint:\n")
            func, tail = rest.split("_pgn_parse_san_ovl:\n")
            for n, (pattern, repl) in enumerate(MUTANTS):
                assert len(re.findall(pattern, func)) == 1, (
                    target,
                    "mutant pattern",
                    pattern,
                )
                mutated = (
                    head
                    + "_chat_paint:\n"
                    + re.sub(pattern, repl, func)
                    + "_pgn_parse_san_ovl:\n"
                    + tail
                )
                # Built outside the try: a mutant that does not assemble aborts.
                vector = Paint(tmp, f"mutant{n}_{target}", mutated, defines)
                try:
                    for index in range(probe_batches):
                        compare(vector.run(batches[index]), want[index], "mutant")
                    for index in range(probe_batches, len(batches)):
                        compare(vector.run(batches[index]), want[index], "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(
                    f"{target}: mutant {pattern!r} -> {repl!r} survived"
                )
            a, cs = spans(asm_vector, asm), spans(c_vector, c)
            asm_module = asm_vector.address("h_mod_end") - asm_vector.address("h_mod")
            c_module = c_vector.address("h_mod_end") - c_vector.address("h_mod")
            assert asm_module + 15 <= c_module, (target, asm_module, c_module)
            c_low = min(low(record) for record in records)
            asm_low = min(low(record) for chunk in got for record in chunk)
            print(
                f"[OK] {target} PGN_SAN chat_paint: ASM = C = model on {len(script)} cases, "
                f"{len(BRANCHES)} branches, stack no deeper (ASM {0xFF00 - asm_low} B, "
                f"C {0xFF00 - c_low} B), {caught} mutants caught; ASM {a['_chat_paint']} B "
                f"(chat_scan, study_chat_clear and strings folded in), C {cs['_chat_paint']} B "
                f"+ strings {sum(v for k, v in cs.items() if k.startswith('___str_'))} B "
                f"+ chat_scan {cs['_chat_scan']} B + study_chat_clear "
                f"{cs['_study_chat_clear']} B; module {asm_module} B vs {c_module} B"
            )
            print("  T-states, ASM/C: " + ", ".join(
                f"{name} {ticks(asm_vector, case)}/{ticks(c_vector, case)}"
                for name, case in timed()))


if __name__ == "__main__":
    main()
