#!/usr/bin/env python3
"""Run the PGN_TEXT and PGN_TAG pumps and their token helpers on a Z80.

pgn_text_ovl.c, pgn.c (lexer only), pgn_tag_ovl.c and pgn_tags.c are linked
together twice: with their ASM kernels (the pumps and the pgn_tokens.inc
helpers) and with PGN_ASM_KERNELS=0, the C reference. The same chunks go
through the TEXT/TAG pump loop of test_pgn_z80.py; every call logs its
return, ctx[5..7] and the parser state, and the two logs must match byte
for byte. The known results of test_pgn_z80.py are checked as well.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    compile_module,
    link_and_run,
)
from test_spectrum_asm_vectors import ROOT

STATE = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR, the study arena
CTX, INPUT = 0x5DE0, 0x5E00
BYTE, STATUS, TAG_ACTIVE, RESULT = 171, 175, 161, 153
RECORD = 42  # marker, L, ctx[5..7], offset + text[16], len..error, byte, status

SOURCES = (
    ("src/spectrum/overlay/pgn_text_ovl.c", ()),
    ("src/common/chess/pgn.c", ("-DNETCHESSZX_PGN_LEX_ONLY",)),
    ("src/spectrum/overlay/pgn_tag_ovl.c", ()),
    ("src/common/chess/pgn_tags.c", ()),
)

OPS = r"""
op_table:
    DEFW op_poke, op_fill, op_init, op_chunk, op_one, op_finish

op_init:
    ld hl, CTX
    call _pgn_init_ovl
    jp next_op

; DEFB len, bytes: pump the chunk as test_pgn_z80.py does, TAG while
; tag_active is set, else TEXT; a negative status ends the chunk.
op_chunk:
    call fetch
    ld b, a
    ld (CTX + 7), a
    ld de, INPUT
    ld (CTX + 5), de
chunk_copy:
    call fetch
    ld (de), a
    inc de
    djnz chunk_copy
chunk_pump:
    ld a, (CTX + 7)
    or a
    jr z, chunk_end
    ld a, (STATE + TAG_ACTIVE)
    call pump
    ld a, (STATE + STATUS)
    bit 7, a
    jr z, chunk_pump
chunk_end:
    ld a, 0xfd
    call log_a
    jp next_op

; DEFB tag: one pump call with the current ctx.
op_one:
    call fetch
    call pump
    jp next_op

op_finish:
    ld hl, CTX
    call _pgn_finish_ovl
    ld a, 0x46
    call log_a
    ld a, (STATE + STATUS)
    call log_a
    ld a, (STATE + RESULT)
    call log_a
    jp next_op

; A = 0 for PGN_TEXT, else PGN_TAG. Logs one RECORD.
pump:
    ld hl, CTX
    or a
    jr nz, pump_tag
    ld a, 0x54
    call log_a
    call _pgn_feed_ovl
    jr pump_log
pump_tag:
    ld a, 0x47
    call log_a
    call _pgn_tag_ovl
pump_log:
    ld a, l
    call log_a
    call check_ixiy
    ld hl, CTX + 5
    ld b, 3
    call log_block
    ld hl, STATE
    ld b, 20
    call log_block
    ld hl, STATE + 148
    ld b, 15
    call log_block
    ld a, (STATE + BYTE)
    call log_a
    ld a, (STATE + STATUS)
    jp log_a
"""

OP_POKE, OP_FILL, OP_INIT, OP_CHUNK, OP_ONE, OP_FINISH = range(1, 7)

VALID = b'[ Event"x" ]1.e4 e5 2.Nf3 (2.Bc4 {ignored )}) Nc6*'
KNOWN_ERRORS = (
    (b'[FEN"x"]*', -4),
    (b"e4", -5),
    (b"e4 (d4 *", -2),
    (b"e4* e5", -7),
)
# ASM == C only: annotations, separators, every result word, header results.
EXTRA = (
    b'[Result "1-0"]\r\n1. e4!? e5?? 2. Nf3! Nc6!! 3. Bb5? a6?! 1-0',
    b"1.d4\td5\r2.c4 $1 e6\n0-1",
    b"1.e4 e5 1/2-1/2",
    b'[Result "0-1"] 1.e4 *',
    b'[Result "1/2-1/2"][Result "*"] 1.e4 e5 *',
    b'[Result "1-1"] 1.e4 *',
    b"1.e4 e5 2-0",
    b"1.e4!!! e5",
    b"1.e4?x e5 *",
    b"1.e4 e5 ** ",
    b"1.e4 !? e5 ?? 2.Nf3 ! Nc6 !! 3.Bb5 ?! a6 ? *",
    b"1.e4 !?! e5 *",
    b"1.e4 ?x e5 *",
    b'[Result "*"] 1.e4 *',
    # append() limits: a 16-byte token and a 128-byte tag value hit LIMIT.
    b"1.e4 abcdefghijklmnop *",
    b'[Event "' + b"v" * 128 + b'"] 1.e4 *',
)
OFFSETS = (0xFF, 0xFFFF, 0xFFFFFF, 0xFFFFFFFF)


def poke(lines: list[str], target: str, value: int) -> None:
    lines.append(f"    DEFB {OP_POKE}\n    DEFW {target}\n    DEFB {value}")


def build_plan() -> list[tuple]:
    plan: list[tuple] = [("game", VALID, chunk) for chunk in (1, 2, 7, 64)]
    plan += [("game", data, 64) for data, _ in KNOWN_ERRORS]
    plan += [("game", data, chunk) for data in EXTRA for chunk in (1, 5, 64)]
    # The 32-bit offset carries through every byte; no input is consumed.
    plan += [("offset", tag, offset) for tag in (0, 1) for offset in OFFSETS]
    return plan


def log_bound(entry: tuple) -> int:
    """Most log bytes an entry can write: each pump call consumes a byte."""
    if entry[0] == "offset":
        return RECORD
    _, data, chunk = entry
    return len(data) * RECORD + -(-len(data) // chunk) + 3


def split_plan(plan: list[tuple]) -> list[list[tuple]]:
    """Runs whose logs fit between LOG_ADDR and the stack."""
    parts: list[list[tuple]] = [[]]
    used = 0
    for entry in plan:
        if used + log_bound(entry) > 0xFE00 - LOG_ADDR:
            parts.append([])
            used = 0
        parts[-1].append(entry)
        used += log_bound(entry)
    return parts


def build_script(plan: list[tuple]) -> str:
    lines: list[str] = []
    for entry in plan:
        if entry[0] == "game":
            _, data, chunk = entry
            lines.append(f"    DEFB {OP_INIT}")
            for start in range(0, len(data), chunk):
                block = data[start : start + chunk]
                lines.append(
                    f"    DEFB {OP_CHUNK}, {len(block)}, " + ", ".join(map(str, block))
                )
            lines.append(f"    DEFB {OP_FINISH}")
            continue
        _, tag, offset = entry
        lines.append(f"    DEFB {OP_INIT}")
        for i, b in enumerate(offset.to_bytes(4, "little")):
            poke(lines, f"STATE + {i}", b)
        poke(lines, "STATE + BYTE", 32)
        # tag_feed advances only inside a tag.
        poke(lines, "STATE + TAG_ACTIVE", tag)
        poke(lines, "CTX + 5", 0x34)
        poke(lines, "CTX + 6", 0x12)
        poke(lines, "CTX + 7", 0)
        lines.append(f"    DEFB {OP_ONE}, {tag}")
    return "script:\n" + "\n".join(lines) + "\n    DEFB 0\n"


def signed(value: int) -> int:
    return value - 256 if value >= 128 else value


def parse_record(log: bytes, pos: int) -> dict:
    r = log[pos : pos + RECORD]
    assert len(r) == RECORD and r[0] in b"TG", (pos, r[:2])
    return {
        "tag": r[0] == ord("G"),
        "ret": r[1],
        "ptr": int.from_bytes(r[2:4], "little"),
        "left": r[4],
        "offset": int.from_bytes(r[5:9], "little"),
        "text": bytes(r[9:25]).split(b"\0")[0],
        "status": signed(r[RECORD - 1]),
    }


def check_log(label: str, log: bytes, plan: list[tuple]) -> None:
    pos = 0
    for entry in plan:
        if entry[0] == "offset":
            _, tag, offset = entry
            rec = parse_record(log, pos)
            pos += RECORD
            assert rec["tag"] == bool(tag) and rec["ret"] == 1, (label, entry)
            assert rec["ptr"] == 0x1234 and rec["left"] == 0, (label, entry, rec)
            assert rec["offset"] == (offset + 1) & 0xFFFFFFFF, (label, entry, rec)
            continue
        _, data, chunk = entry
        tokens, rc = [], None
        for start in range(0, len(data), chunk):
            block = data[start : start + chunk]
            left = len(block)
            while log[pos] != 0xFD:
                rec = parse_record(log, pos)
                pos += RECORD
                assert rec["ret"] == 1, (label, entry)
                assert rec["left"] < left, (label, entry, "pump must consume input")
                left = rec["left"]
                assert rec["ptr"] == INPUT + len(block) - left, (label, entry, rec)
                if rec["status"] == 1:
                    tokens.append(rec["text"])
                if rec["status"] < 0 and rc is None:
                    rc = rec["status"]
            pos += 1
        assert log[pos] == 0x46, (label, entry, pos)
        status, result = signed(log[pos + 1]), log[pos + 2]
        pos += 3
        rc = status if rc is None else rc
        if data == VALID:
            assert (rc, tokens) == (3, [b"e4", b"e5", b"Nf3", b"Nc6"]), (
                label,
                chunk,
                rc,
                tokens,
            )
            assert result == 4, (label, chunk, result)
        for known, expected in KNOWN_ERRORS:
            if data == known:
                assert rc == expected, (label, data, rc)
    assert pos == len(log), (label, pos, len(log))


def main() -> None:
    plan = build_plan()
    header = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nSTATE EQU 0x{STATE:04x}\n"
        f"CTX EQU 0x{CTX:04x}\nINPUT EQU 0x{INPUT:04x}\n"
        f"BYTE EQU {BYTE}\nSTATUS EQU {STATUS}\nTAG_ACTIVE EQU {TAG_ACTIVE}\n"
        f"RESULT EQU {RESULT}\n" + INTERPRETER + OPS
    )
    harnesses = [header + build_script(part) for part in split_plan(plan)]
    for target, defines in (
        ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",)),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    ):
        logs = {}
        with tempfile.TemporaryDirectory(prefix="c2asm_pgn_") as name:
            tmp = Path(name)
            for kind, extra in (("asm", ()), ("c", ("-DPGN_ASM_KERNELS=0",))):
                modules = [
                    compile_module(
                        ROOT / source,
                        tmp / f"pgn{index}_{kind}.asm",
                        defines + flags + extra,
                    )
                    for index, (source, flags) in enumerate(SOURCES)
                ]
                asm = kind == "asm"
                assert ("pf_take" in modules[0]) == asm and (
                    "pf_take" in modules[2]
                ) == asm
                assert ("ann_mark" in modules[1]) == asm and (
                    "rt_words" in modules[3]
                ) == asm
                logs[kind] = b"".join(
                    link_and_run(
                        tmp,
                        f"{kind}{part}",
                        modules[0],
                        harness,
                        (),
                        (
                            "_pgn_feed_ovl",
                            "_pgn_tag_ovl",
                            "_pgn_init_ovl",
                            "_pgn_finish_ovl",
                        ),
                        tuple(modules[1:]),
                    )
                    for part, harness in enumerate(harnesses)
                )
        assert logs["asm"] == logs["c"], f"{target}: ASM and C reference logs differ"
        check_log(target, logs["asm"], plan)
        print(
            f"PGN pump ASM vector passed: {target} "
            f"({len(plan)} runs, {len(harnesses)} links, {len(logs['asm'])} log bytes)"
        )


if __name__ == "__main__":
    main()
