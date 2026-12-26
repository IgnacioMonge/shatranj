#!/usr/bin/env python3
"""Compare the wire-protocol parsers' C and ASM (src/common/protocol/).

netchess_proto_parse_move() and netchess_proto_parse_chat() (game_protocol.c,
PROTO_PARSE_ASM) and netchess_proto_parse_ply_tail() (game_protocol_extra.c,
PROTO_EXTRA_PARSE_ASM) are compiled with the production resident flags of
Classic and Next twice: as the hand-written ASM and as their C reference
(<GUARD>=0). Each version runs under its own harness with the same cases.

Every callee (netchess_after_prefix, netchess_proto_copy_digits, the copy
token, move syntax and copy rest kernels) is the production kernel of
asm/spectrum/shrink_kernels.asm behind a wrapper that logs, in call order,
its arguments (the pointer behind &p rather than &p), the SP it was called
with and &p, then scrambles every register the kernel does not return and
the flags. A case passes when both versions return the same L, leave the
same bytes in the input, output and guard area and in the stack arguments,
make the same calls with the same arguments, keep SP, IX and IY, pass &p
inside their own frame (parse_ply_tail: the argument slot, as the C), and
the ASM reaches no deeper into the stack than the C, at every call and over
the whole run (0xA5 sentinels).

A second pass runs every case on both versions with a marker after each
label and each conditional branch; every marker must be reached. Seeded
mutants of the ASM must fail; a mutant that does not assemble aborts.
"""

from __future__ import annotations

import random
import re
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import ALL_TARGETS as TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import COVER_SIZE, instrument, marker_lines, seen
from test_c2asm_session_presence_res import helpers
from asm_harness import ROOT

SOURCES = (
    (
        "src/common/protocol/game_protocol.c",
        "PROTO_PARSE_ASM",
        ("netchess_proto_parse_move", "netchess_proto_parse_chat"),
    ),
    (
        "src/common/protocol/game_protocol_extra.c",
        "PROTO_EXTRA_PARSE_ASM",
        ("netchess_proto_parse_ply_tail",),
    ),
)
FUNCTIONS = (
    "netchess_proto_parse_move",
    "netchess_proto_parse_chat",
    "netchess_proto_parse_ply_tail",
)
MOVE, CHAT, TAIL = range(3)

AREA = 0xFD00
AREA_SIZE = 96
RX_SIZE = 48
PLY_OFF, MOVE_OFF, NOTE_OFF = 48, 64, 80
ARGS = 0xFEF0
ARGS_SIZE = 13
ENTRY = ARGS - 2  # the return address of the parser
STACK_LOW = 0xFE00
MAXCALLS = 6
LOGS = 1 + MAXCALLS * 6 + MAXCALLS * 4
CASE = 2 + ARGS_SIZE + AREA_SIZE
RECORD = 1 + AREA_SIZE + ARGS_SIZE + 8 + LOGS
BATCH = 90
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A

# (wrapper label, id, kernel label, argument bytes, first argument is &p,
#  kept result: 2 = HL, 1 = L, 0 = none)
WRAPPERS = (
    ("_netchess_after_prefix", 1, "k_after_prefix", 4, 0, 2),
    ("_netchess_proto_copy_digits", 2, "k_copy_digits", 5, 1, 1),
    ("_netchesszx_asm_proto_copy_token", 3, "k_copy_token", 5, 1, 1),
    ("_netchesszx_asm_move_syntax_ok", 4, "k_move_syntax_ok", 3, 0, 1),
    ("_netchess_proto_copy_rest", 5, "k_copy_rest", 5, 0, 0),
)
RENAMES = {
    "_netchess_after_prefix": "k_after_prefix",
    "_netchess_text_is": "k_text_is",
    "_netchess_proto_copy_digits": "k_copy_digits",
    "_netchesszx_asm_proto_copy_token": "k_copy_token",
    "_netchesszx_asm_move_syntax_ok": "k_move_syntax_ok",
    "_netchess_proto_copy_rest": "k_copy_rest",
}


def kernels() -> str:
    """The production callees, renamed behind the logging wrappers."""
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")

    def cut(start: str, end: str) -> str:
        return text[text.index(start) : text.index(end)]

    streq = (ROOT / "asm/spectrum/text.asm").read_text(encoding="ascii")
    streq = streq[
        streq.index("_netchess_text_is:") : streq.index("; char *spectrum_append_text")
    ]
    parts = (
        cut("netchesszx_load_stack_args2:", "_netchesszx_asm_proto_copy_token:"),
        cut("_netchesszx_asm_proto_copy_token:", "; __z88dk_fastcall: HL=move"),
        cut(
            "_netchesszx_asm_move_syntax_ok:",
            "netchesszx_put_timer_digit_de_b:",
        ),
        cut("_netchess_after_prefix:", "_netchesszx_asm_net_copy:"),
        streq,
    )
    body = "\n".join(parts)
    for old, new in RENAMES.items():
        body = re.sub(rf"(?<!\w){old}(?!\w)", new, body)
    return body + "\n"


def wrappers() -> str:
    out = []
    for label, kid, kernel, nargs, pp, keep in WRAPPERS:
        out.append(
            f"""{label}:
    ld a,{kid}
    ld (w_id),a
    ld a,{nargs}
    ld (w_nargs),a
    ld a,{pp}
    ld (w_pp),a
    ld a,{keep}
    ld (w_keep),a
    ld hl,{kernel}
    ld (w_kernel),hl
    jp w_body
"""
        )
    return "".join(out)


HARNESS = f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
ARGS EQU 0x{ARGS:04x}
AREA EQU 0x{AREA:04x}
SECTION code_user
test_start:
    ld sp,0xfff0
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld a,(case_count)
    ld (case_left),a
case_loop:
    ld hl,(case_ptr)
    ld a,(hl)
    ld (kind),a
    inc hl
    ld a,(hl)
    ld (scr),a
    inc hl
    ld de,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld de,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld (case_ptr),hl
    ld hl,log_start
    ld de,log_start+1
    ld bc,{LOGS - 1}
    ld (hl),0
    ldir
    ld hl,log_buf
    ld (log_ptr),hl
    ld hl,side_buf
    ld (side_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld a,(kind)
    add a,a
    ld e,a
    ld d,0
    ld hl,entry_table
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld (harness_sp),sp
    ld sp,ARGS
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    add a,a
entry_call:
    call 0
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld a,l
    ld (ret_val),a
    ld hl,STACK_LOW
scan:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    ld a,l
    cp 0xf0
    jr nz,scan
scanned:
    ld (low),hl
    ld de,(result_ptr)
    ld hl,ret_val
    ldi
    ld hl,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld hl,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld hl,end_sp
    ld bc,{8 + LOGS}
    ldir
    ld (result_ptr),de
    ld hl,case_left
    dec (hl)
    jp nz,case_loop
    xor a
    ld (test_result),a
test_done:
    jp test_done
fail:
    ld (test_result),a
    jp test_done

; Wrapper body: log the call, run the kernel as if called directly, then
; scramble what the kernel does not return.
w_body:
    ld hl,0
    add hl,sp
    ld (w_sp),hl
    call w_log
    pop hl
    ld (w_ret),hl
    call w_tramp
    ld (w_hl),hl
    ld hl,(w_ret)
    push hl
    ld hl,(w_hl)
    ld a,(w_keep)
    cp 2
    jr z,w_kept
    ld a,(scr)
    ld h,a
    ld a,(w_keep)
    or a
    jr nz,w_kept
    ld a,(scr)
    ld l,a
w_kept:
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,0x4b
    ld (scr),a
    ret
w_tramp:
    ld hl,(w_kernel)
    jp (hl)

w_log:
    ld hl,ncalls
    ld a,(hl)
    cp {MAXCALLS}
    ld a,0xe7
    jp nc,fail
    inc (hl)
    ld de,(side_ptr)
    ld hl,w_sp
    ldi
    ldi
    ld hl,(w_sp)
    inc hl
    inc hl
    ld a,(w_pp)
    or a
    jr z,w_side_zero
    ld a,(hl)
    ld (de),a
    inc de
    inc hl
    ld a,(hl)
    ld (de),a
    inc de
    dec hl
    jr w_side_done
w_side_zero:
    inc de
    inc de
w_side_done:
    ld (side_ptr),de
    ld de,(log_ptr)
    ld a,(w_id)
    ld (de),a
    inc de
    ld a,(w_pp)
    or a
    ld a,(w_nargs)
    jr z,w_log_args
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld a,(bc)
    ld (de),a
    inc de
    inc bc
    ld a,(bc)
    ld (de),a
    inc de
    ld a,(w_nargs)
    sub 2
w_log_args:
    ld c,a
    ld b,0
    ldir
    ld hl,(log_ptr)
    ld bc,6
    add hl,bc
    ld (log_ptr),hl
    ret

entry_table:
    defw _netchess_proto_parse_move
    defw _netchess_proto_parse_chat
    defw _netchess_proto_parse_ply_tail
_NETCHESS_PROTO_MOVE_PREFIX:
    defm "MOVE "
    defb 0
_NETCHESS_PROTO_CHAT_PREFIX:
    defm "CHAT "
    defb 0
case_ptr: defw 0
result_ptr: defw 0
harness_sp: defw 0
log_ptr: defw 0
side_ptr: defw 0
w_kernel: defw 0
w_sp: defw 0
w_ret: defw 0
w_hl: defw 0
w_id: defb 0
w_nargs: defb 0
w_pp: defb 0
w_keep: defb 0
case_left: defb 0
case_count: defb 0
kind: defb 0
scr: defb 0
ret_val: defb 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_start:
ncalls: defb 0
log_buf: defs {MAXCALLS * 6}
side_buf: defs {MAXCALLS * 4}
test_result: defb 255
cover: defs {COVER_SIZE}
case_data: defs {BATCH * CASE}
result_data: defs {BATCH * RECORD}
"""


def clean(body: str) -> str:
    """Drop linker directives and the rodata SDCC emits after the last body."""
    body = body.split("\n\tSECTION ", 1)[0]
    return (
        "\n".join(
            line
            for line in body.splitlines()
            if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        )
        + "\n"
    )


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    parts = []
    for source, guard, names in SOURCES:
        body = compile_functions(source, names, (*defines, f"-D{guard}={native}"), tmp)
        if native:
            assert "pm_copy:" in body or "pt_more:" in body, "no ASM path"
        else:
            assert "pm_copy:" not in body and "pt_more:" not in body
        for name in names:
            label = f"_{name}:\n"
            part = label + body.split(label, 1)[1]
            for other in names:
                if other != name and f"_{other}:\n" in part:
                    part = part.split(f"_{other}:\n", 1)[0]
            # DEFB keeps instrument() from marking the end label.
            parts.append(clean(part) + f"{name}_end:\n    defb 0\n")
    return "".join(parts)


def build(tmp: Path, name: str, bodies: str) -> Vector:
    vector = Vector(
        tmp, name, HARNESS + wrappers() + kernels() + bodies + helpers(), ["__SDCC_IX"]
    )
    assert 0x8000 + len(vector.original) <= AREA, "vector overlaps its buffers"
    return vector


# --- Cases -----------------------------------------------------------------

FILES = "abcdefgh"
RANKS = "12345678"
PROMO = "qrbn"
NOTATIONS = (
    "Nf3",
    "e4",
    "exd5",
    "O-O",
    "O-O-O",
    "e8=Q+",
    "Qxh7#",
    "1.",
    "12",
    "0",
    "9x",
    "Rae1",
    "a",
    "-",
    "N",
    "Kxe2",
    "bxa1=N",
    "/",
    ":",
)
ODD = " \x00/09:`ahi18qrbnpsQMx\x7f\x80\xff-=+.#"


def area(rng: random.Random, rx: bytes) -> bytes:
    data = bytearray(rng.randrange(1, 256) for _ in range(AREA_SIZE))
    rx = rx.split(b"\0")[0][: RX_SIZE - 1]
    data[: len(rx)] = rx
    data[len(rx)] = 0
    return bytes(data)


def case(kind: int, rng: random.Random, args: bytes, rx: bytes) -> bytes:
    pad = bytes(rng.randrange(256) for _ in range(ARGS_SIZE - len(args)))
    return bytes((kind, rng.randrange(256))) + args + pad + area(rng, rx)


def valid_move(rng: random.Random) -> str:
    move = rng.choice(FILES) + rng.choice(RANKS) + rng.choice(FILES) + rng.choice(RANKS)
    if rng.random() < 0.35:
        move += rng.choice(PROMO)
    return move


def ply_text(rng: random.Random) -> str:
    text = str(rng.randrange(1, 10 ** rng.randint(1, 5)))
    if rng.random() < 0.1:
        text = "0" * rng.randint(1, 3) + text
    return text


def move_frame(rng: random.Random) -> tuple[str, str, str, str]:
    ply, move = ply_text(rng), valid_move(rng)
    notation = ""
    frame = f"MOVE {ply} {move}"
    roll = rng.random()
    if roll < 0.55:
        notation = (
            rng.choice(NOTATIONS)
            if rng.random() < 0.7
            else "".join(
                rng.choice("NBRQKabcdefgh12345678x=+#O-")
                for _ in range(rng.randint(1, 18))
            )
        )
        frame += " " + notation
        if rng.random() < 0.3:
            frame += " " + rng.choice(("x", "tail", "1", "  ", "a b c", "", "zz"))
    elif roll < 0.62:
        frame += " " * rng.randint(1, 3)
    return frame, ply, move, notation


def move_caps(
    rng: random.Random, ply: str, move: str, notation: str
) -> tuple[int, int, int]:
    roll = rng.random()
    if roll < 0.35:
        return 6, 6, 8  # the Spectrum caller
    if roll < 0.7:
        return (
            rng.choice((len(ply), len(ply) + 1, len(ply) + 1, 2, 16)),
            rng.choice((len(move), len(move) + 1, len(move) + 1, 5, 6, 16)),
            rng.choice((0, 1, 2, len(notation), len(notation) + 1, 8, 16)),
        )
    return (
        rng.choice((0, 1, 2, 3, 4, 5, 6, 8, 12, 16)),
        rng.choice((0, 1, 3, 4, 5, 6, 7, 16)),
        rng.choice((0, 1, 2, 3, 4, 8, 12, 16)),
    )


def move_case(rng: random.Random, frame: str, caps) -> bytes:
    ply_cap, move_cap, note_cap = (min(16, max(0, c)) for c in caps)
    ply, mv, note = AREA + PLY_OFF, AREA + MOVE_OFF, AREA + NOTE_OFF
    if rng.random() < 0.05:  # outputs inside the received line
        which = rng.randrange(3)
        spot = AREA + rng.randrange(0, 30)
        ply, mv, note = [
            spot if i == which else p for i, p in enumerate((ply, mv, note))
        ]
    args = struct.pack("<HHBHBHB", AREA, ply, ply_cap, mv, move_cap, note, note_cap)
    return case(MOVE, rng, args, frame.encode("latin-1"))


def mutate(rng: random.Random, frame: str) -> str:
    chars = list(frame)
    roll = rng.random()
    if roll < 0.3 and chars:
        chars[rng.randrange(len(chars))] = rng.choice(ODD)
    elif roll < 0.5 and chars:
        del chars[rng.randrange(len(chars))]
    elif roll < 0.7:
        chars.insert(rng.randrange(len(chars) + 1), rng.choice(ODD))
    elif roll < 0.85:
        chars = chars[: rng.randrange(len(chars) + 1)]
    else:
        for _ in range(rng.randint(2, 4)):
            if chars:
                chars[rng.randrange(len(chars))] = rng.choice(ODD)
    return "".join(chars)


BASE_MOVES = (
    "MOVE 12 e2e4 Nf3",
    "MOVE 1 a7a8q e8=Q+",
    "MOVE 345 h1h8",
    "MOVE 9 b2b1n 7 x",
    "MOVE 40 g7g8r Rxg8+ tail",
)


def move_cases(rng: random.Random) -> list[bytes]:
    out = []
    for base in BASE_MOVES:
        for cut in range(len(base) + 1):  # truncated at every length
            out.append(move_case(rng, base[:cut], (6, 6, 8)))
        for at in range(len(base)):  # an illegal character at every position
            for char in rng.sample(ODD, 6):
                out.append(
                    move_case(
                        rng,
                        base[:at] + char + base[at + 1 :],
                        move_caps(rng, "12", "e2e4", "Nf3"),
                    )
                )
    for file in FILES + "`i":  # every square character at its limits
        for rank in RANKS + "09":
            for slot in range(2):
                move = ("e2" + file + rank) if slot else (file + rank + "e4")
                out.append(move_case(rng, f"MOVE 3 {move}", (6, 6, 8)))
    for promo in "qrbnkpsacoQ":
        out.append(move_case(rng, f"MOVE 7 e7e8{promo} x", (6, 6, 8)))
        out.append(move_case(rng, f"MOVE 7 e7e8{promo}", (6, 7, 8)))
    for size in range(1, 12):  # field sizes against every cap
        digits = "1234567890123"[:size]
        for cap in (0, 1, size, size + 1, 16):
            out.append(move_case(rng, f"MOVE {digits} a1h8 Ke2", (cap, 6, 8)))
            out.append(move_case(rng, f"MOVE 5 a1h8 {'Q' * size}", (6, 6, cap)))
            out.append(
                move_case(
                    rng,
                    f"MOVE 5 {'a1h8q'[:size] + 'x' * max(0, size - 5)}",
                    (6, cap, 8),
                )
            )
    out.append(move_case(rng, "MOVE " + "9" * 42, (16, 6, 8)))  # over-long input
    out.append(move_case(rng, "MOVE 1 a1a2 " + "N" * 40, (6, 6, 16)))
    out.append(move_case(rng, "MOVE 1 a1a2 x " + "y" * 34, (6, 6, 16)))
    while len(out) < 2200:
        frame, ply, move, notation = move_frame(rng)
        if rng.random() < 0.45:
            frame = mutate(rng, frame)
        if rng.random() < 0.04:
            frame = rng.choice(
                (
                    "MOVE",
                    "MOVE ",
                    "MOVEe",
                    "move 1 a1a2",
                    " MOVE 1 a1a2",
                    "MOV",
                    "",
                    "CHAT hi",
                    "MOVE  1 a1a2",
                )
            )
        out.append(move_case(rng, frame, move_caps(rng, ply, move, notation)))
    return out


def chat_case(
    rng: random.Random, frame: str, cap: int, alias: int | None = None
) -> bytes:
    text = AREA + PLY_OFF if alias is None else AREA + alias
    args = struct.pack("<HHB", AREA, text, cap)
    return case(CHAT, rng, args, frame.encode("latin-1"))


def chat_cases(rng: random.Random) -> list[bytes]:
    out = []
    for base in ("CHAT hello there", "CHAT x", "CHAT ", "CHAT  two  spaces "):
        for cut in range(len(base) + 1):
            out.append(chat_case(rng, base[:cut], 48))
            out.append(chat_case(rng, base[:cut], 48, 0))  # the Spectrum caller
        for at in range(len(base)):  # an illegal character at every position
            for char in rng.sample(ODD, 6):
                out.append(
                    chat_case(
                        rng,
                        base[:at] + char + base[at + 1 :],
                        rng.choice((16, 48, 2)),
                        rng.choice((None, 0)),
                    )
                )
    for cap in range(0, 49):  # every cap against texts around it
        for size in (0, 1, max(0, cap - 2), cap - 1, cap, cap + 1, 42):
            text = "".join(rng.choice("abc XYZ019!?") for _ in range(max(0, size)))
            out.append(chat_case(rng, "CHAT " + text, cap, rng.choice((None, None, 0))))
    while len(out) < 1300:
        text = "".join(
            rng.choice("abcdefgh ABC 0123456789.,!?") for _ in range(rng.randint(0, 44))
        )
        frame = "CHAT " + text
        if rng.random() < 0.35:
            frame = mutate(rng, frame)
        alias = rng.choice(
            (None, None, None, 0, rng.randrange(1, 12), rng.randrange(1, 30))
        )
        cap = rng.choice((0, 1, 2, 48, 48, rng.randrange(49)))
        if alias is not None:
            cap = min(cap, AREA_SIZE - alias)
        out.append(chat_case(rng, frame, cap, alias))
    return out


def tail_case(
    rng: random.Random, frame: str, at: int | None, ply_cap: int, tail_cap: int
) -> bytes:
    p = 0 if at is None else AREA + at
    args = struct.pack("<HHBHB", p, AREA + PLY_OFF, ply_cap, AREA + MOVE_OFF, tail_cap)
    return case(TAIL, rng, args, frame.encode("latin-1"))


def tail_cases(rng: random.Random) -> list[bytes]:
    out = []
    for base, at in (
        ("ACK 12 e4", 4),
        ("NACK 7 illegal move", 5),
        ("ACK 3", 4),
        ("NACK 31 ", 5),
        ("ACK 9  two", 4),
    ):
        for cut in range(at, len(base) + 1):
            out.append(tail_case(rng, base[:cut], at, 8, 24))
        for pos in range(at, len(base)):
            for char in rng.sample(ODD, 6):
                out.append(
                    tail_case(
                        rng,
                        base[:pos] + char + base[pos + 1 :],
                        at,
                        rng.choice((8, 3, 16)),
                        rng.choice((24, 0, 1, 5)),
                    )
                )
    for size in range(1, 10):
        digits = "987654321"[:size]
        for ply_cap in (0, 1, size, size + 1, 16):
            for tail_cap in (0, 1, 2, 32):
                out.append(tail_case(rng, f"ACK {digits} Nf3 x", 4, ply_cap, tail_cap))
                out.append(tail_case(rng, f"ACK {digits}", 4, ply_cap, tail_cap))
    for _ in range(40):
        out.append(
            tail_case(rng, "ACK 1 x", None, rng.randrange(17), rng.randrange(33))
        )
    while len(out) < 1300:
        frame = f"{rng.choice(('ACK ', 'NACK '))}{ply_text(rng)}"
        if rng.random() < 0.7:
            frame += " " + "".join(
                rng.choice("abcdefgh Nx+#=QO-0123456789")
                for _ in range(rng.randint(0, 36))
            )
        if rng.random() < 0.4:
            frame = mutate(rng, frame)
        at = rng.choice((None, 0, 3, 4, 4, 4, 5, 5, 5, 6, rng.randrange(RX_SIZE)))
        out.append(
            tail_case(
                rng,
                frame,
                at,
                rng.choice((0, 1, 2, 8, 8, rng.randrange(17))),
                rng.choice((0, 1, 24, 24, rng.randrange(33))),
            )
        )
    return out


def cases() -> list[bytes]:
    rng = random.Random(0x9A25)
    out = move_cases(rng) + chat_cases(rng) + tail_cases(rng)
    rng.shuffle(out)
    return out


# --- Runs --------------------------------------------------------------------


def run_batches(vector: Vector, inputs: list[bytes], want=None, strict: bool = True):
    """Every record and the OR of the cover buffer. Against want (the C
    records), a mismatch raises (strict) or returns None at once."""
    records, cover = [], bytearray(COVER_SIZE)
    for start in range(0, len(inputs), BATCH):
        batch = inputs[start : start + BATCH]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("case_data", b"".join(batch))

        try:
            ram = vector.run(seed, counter=80_000_000)
        except AssertionError:
            if strict:
                raise
            return None  # runaway or failed harness check: the mutant differs
        data = ram.data("result_data", len(batch) * RECORD)
        got = [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]
        if want is not None:
            for record, expected, case_bytes in zip(got, want[start:], batch):
                problem = check(record, expected, case_bytes)
                if problem is not None:
                    if strict:
                        raise AssertionError(
                            (problem, case_bytes.hex(), record.hex(), expected.hex())
                        )
                    return None
        records += got
        for i, value in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= value
    return records, cover


def fields(record: bytes) -> dict:
    at = 1 + AREA_SIZE + ARGS_SIZE
    words = struct.unpack_from("<HHHH", record, at)
    ncalls = record[at + 8]
    log = record[at + 9 : at + 9 + MAXCALLS * 6]
    side = record[at + 9 + MAXCALLS * 6 :]
    return {
        "ret": record[0],
        "area": record[1 : 1 + AREA_SIZE],
        "args": record[1 + AREA_SIZE : at],
        "abi": words[:3],
        "low": words[3],
        "ncalls": ncalls,
        "log": log,
        "calls": [struct.unpack_from("<HH", side, 4 * i) for i in range(ncalls)],
    }


def check(asm: bytes, c: bytes, case_bytes: bytes) -> str | None:
    """None when the ASM record is acceptable against the C one."""
    a, r = fields(asm), fields(c)
    kind = case_bytes[0]
    for key in ("ret", "area", "args", "ncalls", "log"):
        if a[key] != r[key]:
            return key
    if a["abi"] != (ABI_SP, ABI_IX, ABI_IY) or r["abi"] != (ABI_SP, ABI_IX, ABI_IY):
        return "abi"
    if kind != TAIL and r["args"] != case_bytes[2 : 2 + ARGS_SIZE]:
        return "C changed its arguments"
    if a["low"] < r["low"]:
        return "stack deeper"
    log = a["log"]
    for i, ((sp_a, pp_a), (sp_c, pp_c)) in enumerate(zip(a["calls"], r["calls"])):
        if sp_a < sp_c:
            return f"call {i} deeper"
        if log[6 * i] in (2, 3):  # &p: in the caller frame, or the C argument slot
            for sp, pp in ((sp_a, pp_a), (sp_c, pp_c)):
                if kind == TAIL:
                    if pp != ARGS:
                        return f"call {i} &p {pp:04x}"
                elif not sp + 7 <= pp <= ENTRY - 2:
                    return f"call {i} &p {pp:04x}"
    return None


# (pattern, replacement) on the ASM text; each must match once and fail.
MUTANTS = (
    (r"ld\s+hl,_NETCHESS_PROTO_MOVE_PREFIX", "ld hl,_NETCHESS_PROTO_CHAT_PREFIX"),
    (r"(or\s+l\s+)ret\s+z(\s+push\s+hl\s+ld\s+l,10)", r"\1nop\2"),
    (r"(ld\s+l,)10(\s+call\s+pm_digits)", r"\g<1>11\2"),
    (r"(call\s+pm_digits\s+pop\s+de\s+ld\s+a,l\s+or\s+a\s+)ret\s+z", r"\1nop"),
    (r"(cp\s+)0x20(\s+jr\s+nz,pm_ret0\b)", r"\g<1>0x21\2"),
    (r"jr\s+nz,pm_ret0\b", "jr z,pm_ret0"),
    (r"inc\s+de(\s+push\s+de\s+ld\s+l,13)", r"nop\1"),
    (r"(ld\s+l,)13(\s+call\s+pm_token)", r"\g<1>12\2"),
    (r"jr\s+z,pm_move_end", "jr nz,pm_move_end"),
    (r"(cp\s+)0x20(\s+jr\s+nz,pm_ret0_pop)", r"\g<1>0x21\2"),
    (r"jr\s+nz,pm_ret0_pop", "jr z,pm_ret0_pop"),
    (r"(pm_move_end:\s+ld\s+a,)l", r"\1h"),
    (r"(ld\s+hl,)10(\s+add\s+hl,sp\s+ld\s+a,\(hl\)\s+inc\s+hl)", r"\g<1>9\2"),
    (r"(inc\s+sp\s+ld\s+a,l\s+or\s+a\s+jr\s+)z(,pm_ret0_pop)", r"\1nz\2"),
    (r"(ld\s+hl,)14(\s+add\s+hl,sp)", r"\g<1>13\2"),
    (r"(ld\s+a,c\s+or\s+a\s+jr\s+)z(,pm_no_clear)", r"\1nz\2"),
    (r"xor\s+a(\s+ld\s+\(de\),a\s+pm_no_clear:)", r"ld a,0x41\1"),
    (r"(pm_no_clear:\s+pop\s+hl\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)z", r"\1nz"),
    (r"(inc\s+hl\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+z,)pm_ret0\b", r"\1pm_ret1"),
    (r"(ld\s+a,c\s+or\s+a\s+jr\s+)z(,pm_scan)", r"\1nz\2"),
    (r"(ld\s+l,)18(\s+call\s+pm_token)", r"\g<1>17\2"),
    (r"pop\s+hl(\s+pop\s+de\s+ld\s+a,\(de\)\s+sub)", r"pop de\1"),
    (r"(sub\s+)0x30", r"\g<1>0x31"),
    (r"(cp\s+)10(\s+jr\s+nc,pm_scan)", r"\g<1>9\2"),
    (r"jr\s+nc,pm_scan", "jr c,pm_scan"),
    (r"xor\s+a(\s+ld\s+\(de\),a\s+pm_scan:)", r"ld a,0x41\1"),
    (r"(pm_scan:\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+z,)pm_ret1", r"\1pm_ret0"),
    (r"(cp\s+0x20\s+jr\s+)z(,pm_ret0\b)", r"\1nz\2"),
    (r"(pm_ret1:\s+ld\s+l,)1", r"\g<1>2"),
    (r"(pm_ret0_pop:\s+)pop\s+de", r"\1nop"),
    (r"(pm_ret0:\s+ld\s+l,)0", r"\g<1>1"),
    (r"ld\s+bc,_netchess_proto_copy_digits", "ld bc,_netchesszx_asm_proto_copy_token"),
    (r"(pm_copy:\s+ld\s+h,)0", r"\g<1>1"),
    (r"(ld\s+e,\(hl\)\s+ld\s+hl,)2(\s+add\s+hl,sp)", r"\g<1>4\2"),
    (
        r"(ld\s+a,\(hl\)\s+dec\s+hl\s+ld\s+d,\(hl\)\s+)dec\s+hl(\s+ld\s+e,\(hl\)\s+ld\s+hl,2)",
        r"\1nop\2",
    ),
    # parse_chat
    (r"ld\s+hl,_NETCHESS_PROTO_CHAT_PREFIX", "ld hl,_NETCHESS_PROTO_MOVE_PREFIX"),
    (
        r"(ld\s+hl,)6(\s+add\s+hl,sp\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+z,pc_rla)",
        r"\g<1>5\2",
    ),
    (r"jr\s+z,pc_rla", "jr nz,pc_rla"),
    (r"(pop\s+de\s+ld\s+a,h\s+or\s+l\s+)ret\s+z", r"\1nop"),
    (r"(ex\s+de,hl\s+ld\s+a,\(hl\)\s+)dec\s+hl", r"\1nop"),
    (r"(ld\s+c,\(hl\)\s+push\s+bc\s+push\s+af\s+inc\s+sp\s+push\s+)bc", r"\1hl"),
    (r"(inc\s+sp\s+)pop\s+hl(\s+xor\s+a\s+cp)", r"\1pop de\2"),
    (r"(xor\s+a\s+)cp\s+\(hl\)", r"\1or (hl)"),
    (r"(pc_rla:\s+)rla", r"\1rra"),
    # parse_ply_tail
    (r"(or\s+l\s+)ret\s+z(\s+ld\s+hl,6)", r"\1nop\2"),
    (r"(ld\s+hl,)6(\s+add\s+hl,sp\s+ld\s+a,\(hl\)\s+dec\s+hl\s+ld\s+d)", r"\g<1>5\2"),
    (r"(dec\s+hl\s+)dec\s+hl(\s+push\s+hl\s+push\s+af)", r"\1nop\2"),
    (r"(ld\s+a,l\s+or\s+a\s+pop\s+de\s+)ret\s+z", r"\1nop"),
    (r"(inc\s+hl\s+inc\s+hl\s+inc\s+hl\s+)inc\s+hl(\s+ld\s+c,\(hl\))", r"\1nop\2"),
    (r"jr\s+nz,pt_more", "jr z,pt_more"),
    (r"(or\s+h\s+jr\s+)z(,pt_ret1)", r"\1nz\2"),
    (r"xor\s+a(\s+ld\s+\(bc\),a)", r"ld a,0x41\1"),
    (r"(pt_ret1:\s+ld\s+l,)1", r"\g<1>0"),
    (r"(cp\s+)0x20(\s+ld\s+l,0\s+ret\s+nz)", r"\g<1>0x21\2"),
    (r"(ld\s+l,0\s+ret\s+)nz", r"\1z"),
    (r"inc\s+de(\s+ld\s+a,h\s+push\s+af)", r"nop\1"),
    (r"(inc\s+de\s+ld\s+a,)h", r"\1l"),
    (r"(ld\s+b,\(hl\)\s+inc\s+hl\s+ld\s+)h(,\(hl\))", r"\1l\2"),
)


def marker_names(text: str, markers: list[int]) -> dict[int, str]:
    """Name each marker after the label it follows or the branch it ends."""
    names, label, lines = {}, "entry", text.split("\n")
    for at, line in enumerate(lines):
        match = re.match(r"^(\w+):", line.strip())
        if match:
            label = match.group(1)
        found = re.search(r"cover\+(\d+)", line)
        if found and int(found.group(1)) // 2 in markers:
            names[int(found.group(1)) // 2] = f"{label}: {lines[at - 1].strip()}"
    return names


def sizes(vector: Vector) -> list[int]:
    return [
        vector.address(f"{name}_end") - vector.address(f"_{name}") for name in FUNCTIONS
    ]


def run_target(
    label: str, defines: tuple[str, ...], inputs: list[bytes], tmp: Path
) -> str:
    native = compile_variant(defines, 1, tmp / "asm")
    reference = compile_variant(defines, 0, tmp / "c")
    asm_vector = build(tmp, f"asm_{label}", native)
    c_vector = build(tmp, f"c_{label}", reference)
    want, _ = run_batches(c_vector, inputs)
    run_batches(asm_vector, inputs, want)

    # Every return and call count is reached, and every ASM and C branch.
    kinds = {
        (case_bytes[0], fields(r)["ret"], fields(r)["ncalls"])
        for case_bytes, r in zip(inputs, want)
    }
    native_cover, native_live, _ = instrument(native, 0)
    reference_cover, reference_live, _ = instrument(reference, 0)
    _, hit_native = run_batches(build(tmp, f"asm_cover_{label}", native_cover), inputs)
    _, hit_reference = run_batches(
        build(tmp, f"c_cover_{label}", reference_cover), inputs
    )
    named = marker_names(native_cover, native_live)
    missed = [named[i] for i in native_live if not seen(hit_native, i)]
    assert not missed, (label, "ASM branches missed", missed)
    missed_c = [i for i in reference_live if not seen(hit_reference, i)]
    assert not missed_c, (
        label,
        "C markers missed",
        marker_lines(reference_cover, missed_c),
    )

    caught = 0
    for n, (pattern, repl) in enumerate(MUTANTS):
        assert len(re.findall(pattern, native)) == 1, (
            "mutant pattern not unique",
            pattern,
        )
        mutated = re.sub(pattern, repl, native, count=1)
        # An assembly error raises here: it aborts, it is never "caught".
        mutant = build(tmp, f"mutant{n}_{label}", mutated)
        result = run_batches(mutant, inputs, want, strict=False)
        assert result is None, f"{label}: mutant {pattern!r} survived"
        caught += 1

    asm_sizes, c_sizes = sizes(asm_vector), sizes(c_vector)
    counts = [sum(1 for c in inputs if c[0] == kind) for kind in (MOVE, CHAT, TAIL)]
    parts = ", ".join(
        f"{name[len('netchess_proto_') :]} {count} cases ASM {a} B, C {c} B"
        for name, count, a, c in zip(FUNCTIONS, counts, asm_sizes, c_sizes)
    )
    return (
        f"[OK] {label} protocol parsers: ASM = C on {len(inputs)} cases "
        f"({len(kinds)} return/call-count outcomes), stack no deeper, "
        f"{len(named)} named ASM branches and {len(reference_live)} C markers "
        f"reached, {caught} mutants caught; {parts}"
    )


def main() -> int:
    inputs = cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_proto_parse_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=len(TARGETS)) as pool:
            jobs = []
            for index, (label, _next, defines) in enumerate(TARGETS):
                tmp = root / str(index)
                tmp.mkdir()
                jobs.append(pool.submit(run_target, label, defines, inputs, tmp))
            for job in jobs:
                print(job.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
