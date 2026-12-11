#!/usr/bin/env python3
"""Run mqtt_take_stream_packet (src/spectrum/transport/net.c) as the
hand-written Z80 of Classic and Next and as its C (MQTT_TAKE_ASM=0) over
garbage prefixes, one- and two-byte lengths, oversized packets and partial
streams. Both must return the same value, leave the same stream, length and
discard count, and make the same consume, abort and keepalive calls. The ASM
may not reach deeper into the stack than the C, and seeded mutants must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions

SOURCE = "src/spectrum/transport/net.c"
NAME = "mqtt_take_stream_packet"
BATCH = 400
SEED = 12  # length, discard, fill byte, first eight stream bytes
RECORD = 31
ABI = b"\x00\xff\x34\x12\x3a\x5c"

HARNESS = f"""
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
take_case:
    ld hl,(case_ptr)
    ld de,seed_len
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld hl,_mqtt_stream
    ld a,(seed_fill)
    ld b,223
fill_stream:
    ld (hl),a
    inc hl
    djnz fill_stream
    ld hl,seed_prefix
    ld de,_mqtt_stream
    ld bc,8
    ldir
    ld a,(seed_len)
    ld (_mqtt_stream_len),a
    ld hl,(seed_discard)
    ld (_mqtt_discard_remaining),hl
    ld a,1
    ld (_mqtt_stream_active),a
    ld hl,abort_calls
    ld b,7
zero_calls:
    ld (hl),0
    inc hl
    djnz zero_calls
    ld hl,0xfe00
    ld b,0xf0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld bc,0x5555
    ld de,0x6666
    ld hl,0x7777
    call _{NAME}
    ld (rec_ret),hl
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,0xfe00
    ld b,0xf0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (stack_low),hl
    ld a,(_mqtt_stream_len)
    ld (rec_len),a
    ld hl,(_mqtt_discard_remaining)
    ld (rec_discard),hl
    ld a,(_mqtt_stream_active)
    ld (rec_active),a
    ld hl,_mqtt_stream
    ld de,rec_prefix
    ld bc,8
    ldir
    ld hl,_mqtt_stream
    ld de,0
    ld b,223
sum_stream:
    ld a,(hl)
    add a,e
    ld e,a
    jr nc,sum_next
    inc d
sum_next:
    rlc d                           ; position-sensitive digest
    inc hl
    djnz sum_stream
    ld (rec_sum),de
    ld hl,rec_ret
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jp nz,take_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

; mqtt_consume_stream_packet: L = bytes to drop from the front.
_mqtt_consume_stream_packet:
    ld a,(consume_calls)
    or a
    jr nz,consume_again
    ld a,l
    ld (consume_first),a
consume_again:
    ld a,l
    ld (consume_last),a
    ld hl,consume_calls
    inc (hl)
    ld c,a
    ld b,0
    ld a,(_mqtt_stream_len)
    sub c
    ld (_mqtt_stream_len),a
    jr z,stub_trash
    ld hl,_mqtt_stream
    add hl,bc
    ld de,_mqtt_stream
    ld c,a
    ldir
    jr stub_trash
_mqtt_abort_stream_mode:
    xor a
    ld (_mqtt_stream_active),a
    ld (_mqtt_stream_len),a
    ld h,a
    ld l,a
    ld (_mqtt_discard_remaining),hl
    ld hl,abort_calls
    inc (hl)
    jr stub_trash
_spectrum_mqtt_broker_keepalive_reset:
    ld (reset_arg),hl
    ld hl,reset_calls
    inc (hl)
stub_trash:
    ld bc,0xdead
    ld de,0xbeef
    ld hl,0x5a5a
    xor a
    ret

seed_len: defb 0
seed_discard: defw 0
seed_fill: defb 0
seed_prefix: defs 8
rec_ret: defw 0
rec_len: defb 0
rec_discard: defw 0
rec_active: defb 0
rec_prefix: defs 8
rec_sum: defw 0
abort_calls: defb 0
reset_calls: defb 0
reset_arg: defw 0
consume_calls: defb 0
consume_first: defb 0
consume_last: defb 0
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
_mqtt_stream_active: defb 0
_mqtt_stream_len: defb 0
_mqtt_discard_remaining: defw 0
_mqtt_broker_keepalive: defs 2
_mqtt_stream: defs 223
stream_slack: defs 300
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""

MUTANTS = (
    (r"(or\s+l\s+jr\s+)nz(,mqtt_take_none)", r"\g<1>z\2"),
    (r"(ld\s+hl,_mqtt_stream\s+ld\s+b,)0", r"\g<1>1"),
    (r"(inc\s+a\s+cp\s+c\s+jr\s+)nc", r"\g<1>c"),
    (r"(cp\s+)0x20(\s+jr\s+z)", r"\g<1>0x21\2"),
    (r"(cp\s+)0x40", r"\g<1>0x41"),
    (r"(cp\s+)0x90", r"\g<1>0x91"),
    (r"(cp\s+)0xd0", r"\g<1>0xd1"),
    (r"(cp\s+)0x30(\s+jr\s+z,mqtt_take_scanned)", r"\g<1>0x31\2"),
    (r"inc(\s+b\s+jr\s+mqtt_take_scan)", r"dec\1"),
    (r"(call\s+)nz(,_mqtt_consume_stream_packet)", r"\g<1>z\2"),
    (r"(cp\s+)2(\s+jr\s+c,mqtt_take_none)", r"\g<1>3\2"),
    (r"(and\s+)0x7f", r"\g<1>0x3f"),
    (r"(add\s+a,)2", r"\g<1>1"),
    (r"(jr\s+)z(,mqtt_take_sized)", r"\g<1>nz\2"),
    (r"(cp\s+)3(\s+jr\s+c,mqtt_take_none)", r"\g<1>4\2"),
    (r"(bit\s+7,\(hl\)\s+jr\s+)nz(,mqtt_take_abort)", r"\g<1>z\2"),
    (r"rr(\s+l\b)", r"rl\1"),
    (r"inc(\s+hl\s+add\s+hl,de)", r"dec\1"),
    (r"(ld\s+hl,)160", r"\g<1>161"),
    (r"(ld\s+hl,)160", r"\g<1>159"),
    (r"(jr\s+)nc(,mqtt_take_fits)", r"\g<1>c\2"),
    (r"(cp\s+)0x30(\s+jr\s+nz,mqtt_take_abort)", r"\g<1>0x20\2"),
    (r"(jr\s+)c(,mqtt_take_skip)", r"\g<1>nc\2"),
    (r"(jr\s+)z(,mqtt_take_skip)", r"\g<1>nz\2"),
    (r"xor(\s+)a(\s+ld\s+\(_mqtt_stream_len\),a)", r"ld\1a,1\2"),
    (r"(add\s+hl,)bc", r"\g<1>de"),
    (r"(cp\s+e\s+jr\s+)c(,mqtt_take_none)", r"\g<1>nc\2"),
    (r"(ld\s+hl,_mqtt_broker_keepalive)\b", r"\g<1> + 1"),
    (r"(ld\s+hl,)-2", r"\g<1>-1"),
    (r"(mqtt_take_none:\s+ld\s+hl,)0", r"\g<1>1"),
)


def cases() -> list[bytes]:
    rng = random.Random(0x3C7A)
    lengths = (
        0,
        1,
        2,
        3,
        4,
        5,
        9,
        60,
        129,
        130,
        131,
        159,
        160,
        161,
        162,
        200,
        222,
        223,
    )
    heads = (0x30, 0x3D, 0x31, 0x20, 0x40, 0x90, 0xD0, 0x55, 0x00, 0xF0, 0x21, 0x50)
    out = []
    for _ in range(12 * BATCH):
        length = rng.choice(lengths)
        junk = rng.choice((0, 0, 0, 1, 2, 5, 7))
        first = rng.choice(
            (
                0,
                1,
                5,
                0x7D,
                0x7F,
                0x80,
                0x9C,
                0x9D,
                0x9E,
                0x9F,
                0xDC,
                0xDD,
                0xFF,
                (length - 2 - junk) & 0x7F,
                (length - 1 - junk) & 0x7F,
                ((length - 3 - junk) & 0x7F) | 0x80,
                ((length - 131 - junk) & 0x7F) | 0x80,
                ((length - 130 - junk) & 0x7F) | 0x80,
            )
        )
        prefix = bytes(rng.choice((0x55, 0x00, 0xF1, 0x2F)) for _ in range(junk))
        prefix += bytes(
            (rng.choice(heads), first, rng.choice((0, 1, 1, 1, 2, 0x7F, 0x80, 0xFF)))
        )
        prefix += bytes(rng.randrange(256) for _ in range(8))
        out.append(
            bytes((length,))
            + rng.choice((0, 0, 0, 0, 1, 0x100)).to_bytes(2, "little")
            + bytes((rng.choice((0x55, 0x55, 0x30, 0x00, 0x20, 0x81)),))
            + prefix[:8]
        )
    return out


def build(tmp: Path, name: str, function: str) -> Vector:
    function = "\n".join(
        line
        for line in function.splitlines()
        if not line.lstrip().upper().startswith("EXTERN ")
    )
    vector = Vector(tmp, name, HARNESS + function + "\ntake_end:\n", [])
    assert vector.address("take_end") < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=60_000_000)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    low = lambda record: int.from_bytes(record[23:25], "little")
    for got, want, case in zip(asm, c, batch):
        assert got[:23] == want[:23], (where, case.hex(), got.hex(), want.hex())
        assert got[25:] == want[25:] == ABI, (where, case.hex())
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_take_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(SOURCE, (NAME,), defines, tmp)
            c = compile_functions(SOURCE, (NAME,), (*defines, "-DMQTT_TAKE_ASM=0"), tmp)
            assert "mqtt_take_scan:" in asm and "mqtt_take_scan:" not in c
            asm_vector = build(tmp, f"asm_{target}", asm)
            c_vector = build(tmp, f"c_{target}", c)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(
                    run(asm_vector, batch),
                    want[index],
                    batch,
                    f"{target} batch {index}",
                )
            records = [record for chunk in want for record in chunk]
            returns = [int.from_bytes(r[:2], "little") for r in records]
            assert returns.count(0) > 300 and returns.count(0xFFFE) > 100, returns
            assert sum(0 < value < 0x100 for value in returns) > 150, returns
            assert sum(r[20] > 0 for r in records) > 300  # consume calls
            assert sum(r[3:5] != b"\0\0" and r[2] == 0 for r in records) > 60  # skips
            for n, (pattern, repl) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                try:
                    vector = build(tmp, f"mutant{n}_{target}", mutated)
                    for index, batch in enumerate(batches[:4]):
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    continue
                raise AssertionError(
                    f"{target}: mutant {pattern!r} -> {repl!r} survived"
                )
            sizes = [
                v.address("take_end") - v.address(f"_{NAME}")
                for v in (asm_vector, c_vector)
            ]
            print(
                f"[OK] {target} MQTT take packet: ASM = C on {len(script)} cases, "
                f"stack no deeper, {len(MUTANTS)} mutants caught; "
                f"ASM {sizes[0]} B, C {sizes[1]} B"
            )


if __name__ == "__main__":
    main()
