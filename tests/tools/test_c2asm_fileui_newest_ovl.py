#!/usr/bin/env python3
"""Run fileui_keep_newest of fileui_ovl.c (FILEUI) on a Z80 as its
hand-written Z80 and as its C with fileui_newer (FILEUI_ASM_KERNELS=0).

Each case gives a candidate slot (empty or holding a save name) and a new
save name; stamp bytes 2..7 differ at every position or not at all, in both
directions, with bytes above 0x7f so that signed and unsigned compares part.
spectrum_append_text is the library copy. Both builds must return the same
value and leave the same candidate (with guard bytes on both sides) and name,
keep SP, IX and IY, and the ASM may not reach deeper into the stack than the
C. Seeded mutants of the ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_calls import FILL_STACK, RESULT_START, SAVE_REGS_SCAN, helpers
from c2asm_vectors import TARGETS, Vector, compile_functions

SOURCE = "src/spectrum/overlay/fileui_ovl.c"
SLOT = 12  # candidate buffer; the function gets slot_buf + 1
NAME = 10
CASE = SLOT + NAME
RECORD = 1 + SLOT + NAME + 8
BATCH = 200

HARNESS = f"""
SECTION code_user
{RESULT_START}
next_case:
    ld hl,(case_ptr)
    ld de,slot_buf
    ld bc,{CASE}
    ldir
    ld (case_ptr),hl
{FILL_STACK}
    ld hl,name_buf
    push hl
    ld hl,slot_buf + 1
    push hl
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    call _fileui_keep_newest
    pop bc
    pop bc
    ld a,l
    ld (returned),a
{SAVE_REGS_SCAN}
    ld hl,record
    ld de,(result_ptr)
    ld bc,{RECORD}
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

; char *spectrum_append_text(char *dst, const char *src), callee.
_spectrum_append_text:
    pop bc
    pop de
    pop hl
    push bc
append_loop:
    ld a,(hl)
    ld (de),a
    or a
    jr z,append_end
    inc hl
    inc de
    jr append_loop
append_end:
    ex de,hl
    ld bc,0x9999
    ld de,0x8888
    ret

record:
returned: defb 0
slot_buf: defs {SLOT}
name_buf: defs {NAME}
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
"""

MUTANTS = (
    (r"(or\s+a\s+jr\s+)z(,\s*fkn_take)", r"\g<1>nz\2"),
    (r"(ld\s+b,\s*)6", r"\g<1>5"),
    (r"(push\s+hl\s+)inc\s+de", r"\g<1>nop"),
    (r"(inc\s+de\s+inc\s+de\s+inc\s+hl\s+)inc\s+hl", r"\g<1>nop"),
    (r"(cp\s+\(hl\)\s+jr\s+)nz", r"\g<1>z"),
    (r"(pop\s+de\s+jr\s+)c", r"\g<1>nc"),
    (r"(ld\s+l,\s*)0", r"\g<1>1"),
    (r"(ld\s+l,\s*)1", r"\g<1>2"),
    (r"(fkn_take:\s+push\s+)hl(\s+push\s+)de", r"\g<1>de\2hl"),
    (r"(inc\s+de\s+inc\s+hl\s+)djnz", r"\g<1>dec hl\n    djnz"),
)


def name(rng: random.Random) -> bytearray:
    out = bytearray(rng.choice(b"0123456789ABCDEFGHIJKLMNOPQRSTUV\x80\xc1\xff") for _ in range(8))
    return out


def cases() -> list[bytes]:
    rng = random.Random(0xF11E)
    out = []
    while len(out) % BATCH or len(out) < 8 * BATCH:
        current = name(rng)
        new = bytearray(current)
        roll = rng.randrange(8)
        if roll < 6:
            i = rng.randrange(2, 8)
            new[i] = rng.choice((current[i] ^ 0x80, (current[i] + 1) & 0xFF,
                                 (current[i] - 1) & 0xFF, rng.randrange(1, 256)))
            if new[i] == 0:
                new[i] = 1
            for j in range(i + 1, 8):
                if rng.randrange(2):
                    new[j] = rng.randrange(1, 256)
        elif roll == 6:
            new[rng.randrange(2)] = rng.randrange(1, 256)
        slot = bytearray(rng.randrange(256) for _ in range(SLOT))
        if rng.randrange(5) == 0:
            slot[1] = 0
        else:
            slot[1:9] = current
            slot[9] = 0
        if rng.randrange(10) == 0:
            new[rng.randrange(8)] = 0
        out.append(bytes(slot) + bytes(new) + b"\0" + bytes((rng.randrange(256),)))
    return out


def build(tmp: Path, name_: str, text: str) -> Vector:
    text = "\n".join(
        line
        for line in text.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
    )
    vector = Vector(
        tmp, name_, HARNESS + "fn_start:\n" + text + "\nfn_end:\n" + helpers()
        + f"\ncase_data: defs {BATCH * CASE}\nresult_data: defs {BATCH * RECORD}\n",
        ["__SDCC_IX"],
    )
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    data = vector.run(seed, counter=40_000_000).data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


STACK = RECORD - 8


def low(record: bytes) -> int:
    return int.from_bytes(record[STACK : STACK + 2], "little")


def compare(asm: list[bytes], c: list[bytes], where: str) -> None:
    for got, want in zip(asm, c):
        assert got[:STACK] == want[:STACK], (where, got.hex(), want.hex())
        assert got[STACK + 2 :] == want[STACK + 2 :], (where, "SP/IX/IY")
        assert low(got) >= low(want), (where, hex(low(got)), hex(low(want)))


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_fileui_newest_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(SOURCE, ("fileui_keep_newest",), defines, tmp)
            c = compile_functions(
                SOURCE, ("fileui_keep_newest", "fileui_newer"),
                (*defines, "-DFILEUI_ASM_KERNELS=0"), tmp,
            )
            assert "fkn_take:" in asm and "fkn_take:" not in c
            asm_vector = build(tmp, f"asm_{target}", asm)
            c_vector = build(tmp, f"c_{target}", c)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(run(asm_vector, batch), want[index], f"{target} batch {index}")
            results = {record[0] for chunk in want for record in chunk}
            assert results == {0, 1}, results
            caught = 0
            for n, (pattern, repl) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                vector = build(tmp, f"mutant{n}_{target}", mutated)
                try:
                    for index, batch in enumerate(batches):
                        compare(run(vector, batch), want[index], "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {pattern!r} survived")
            size = asm_vector.address("fn_end") - asm_vector.address("fn_start")
            c_size = c_vector.address("fn_end") - c_vector.address("fn_start")
            assert size < c_size, (target, size, c_size)
            print(
                f"[OK] {target} fileui_keep_newest: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; ASM {size} B, C {c_size} B"
            )


if __name__ == "__main__":
    main()
