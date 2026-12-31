#!/usr/bin/env python3
"""Run spectrum_net_mqtt_read_payload with mqtt_read_stream_packet and
mqtt_puback_id (src/spectrum/transport/net.c) as the hand-written Z80 of
Classic and Next and as their C (MQTT_READ_ASM=0, with mqtt_fill_stream and
mqtt_broker_keepalive_timeout) over queued payloads, stream packets, fill
waits, UART errors and the broker keepalive. Scripted stubs stand for the
packet taker, the UART pump, the PUBLISH parser, the keepalive counter and the
raw sender. Both must return the same value, leave the same payload, flags and
queue state, and make the same calls with the same arguments in the same
order. The ASM may not reach deeper into the stack than the C, and seeded
mutants must fail."""

from __future__ import annotations

import random
import re
import subprocess
import tempfile
from pathlib import Path

from c2asm_calls import (
    FILL_STACK,
    LOG_A,
    RESULT_START,
    SAVE_REGS_SCAN,
    helpers,
    result_next,
)
from c2asm_vectors import ALL_TARGETS as TARGETS, Vector, compile_functions

SOURCE = "src/spectrum/transport/net.c"
ASM_NAMES = (
    "spectrum_net_mqtt_read_payload",
    "mqtt_read_stream_packet",
    "mqtt_puback_id",
)
C_NAMES = ASM_NAMES + ("mqtt_fill_stream", "mqtt_broker_keepalive_timeout")
BATCH = 100
SEED = 24
PAYLOAD = 52
LOG = 64
RECORD = 5 + PAYLOAD + 1 + LOG + 8
ABI = b"\x00\xff\x34\x12\x3a\x5c"

HARNESS = f"""
SECTION code_user
{RESULT_START}
read_case:
    ld hl,(case_ptr)
    ld de,seed_count
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld a,(seed_count)
    ld (_mqtt_payload_count),a
    ld a,(seed_head)
    ld (_mqtt_payload_head),a
    ld a,(seed_active)
    ld (_mqtt_stream_active),a
    ld a,0x99
    ld (_net_payload_flags),a
    ld hl,(seed_slot0)
    ld (slots),hl
    ld hl,(seed_slot1)
    ld (slots + 50),hl
    ld hl,(seed_slot2)
    ld (slots + 100),hl
    ld hl,rec_payload
    ld b,{PAYLOAD + 1 + LOG}
clear_record:
    ld (hl),0xee
    inc hl
    djnz clear_record
    ld hl,rec_log
    ld (log_ptr),hl
    xor a
    ld (take_calls),a
    ld (drain_calls),a
    ld (error_calls),a
{FILL_STACK}
    ld a,(seed_cap)
    push af
    inc sp
    ld hl,rec_payload
    push hl
    ld bc,0x5555
    ld de,0x6666
    call _spectrum_net_mqtt_read_payload
    pop af
    inc sp
    ld (rec_ret),hl
{SAVE_REGS_SCAN}
    ld a,(_net_payload_flags)
    ld (rec_flags),a
    ld a,(_mqtt_payload_count)
    ld (rec_count),a
    ld a,(_mqtt_payload_head)
    ld (rec_head),a
    ld hl,(log_ptr)
    ld de,rec_log
    or a
    sbc hl,de
    ld a,l
    ld (rec_loglen),a
    ld hl,rec_ret
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
{result_next("read_case")}
{LOG_A}
_mqtt_take_stream_packet:
    ld a,'T'
    call log_a
    ld hl,take_calls
    ld a,(hl)
    inc (hl)
    or a
    ld hl,(seed_take0)
    jr z,stub_ret
    ld hl,(seed_take1)
    jr stub_ret
_mqtt_drain_uart_budget:
    ld a,'D'
    call log_a
    ld a,l
    call log_a
    ld hl,drain_calls
    ld a,(hl)
    inc (hl)
    or a
    ld a,(seed_drain0)
    jr z,drain_ret
    ld a,(seed_drain1)
drain_ret:
    cp 3
    jr nz,drain_ok
    xor a
    ld (_mqtt_stream_active),a
    ld a,2
drain_ok:
    ld l,a
    ld h,0x5a
    jr stub_ret
_spectrum_net_runtime_wait_frame_plain:
    ld a,'W'
    call log_a
    ld hl,0x5a5a
    jr stub_ret
_spectrum_uart_error:
    ld a,'E'
    call log_a
    ld hl,error_calls
    inc (hl)
    ld a,(seed_error_at)
    cp (hl)
    ld hl,0x5a00
    jr nz,stub_ret
    ld l,4
    jr stub_ret
_mqtt_payload_slot:
    ld a,'S'
    call log_a
    ld a,l
    call log_a
    ld hl,slots
    dec a
    jr z,slot_one
    dec a
    jr nz,stub_ret
    ld hl,slots + 100
    jr stub_ret
slot_one:
    ld hl,slots + 50
    jr stub_ret
_spectrum_mqtt_broker_keepalive_timeout:
    ld a,'K'
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld a,(seed_event)
    ld l,a
    ld h,0x5a
stub_ret:
    ld bc,0xdead
    ld de,0xbeef
    ld a,0x77
    ret
_mqtt_consume_stream_packet:
    ld a,'C'
    call log_a
    ld a,l
    call log_a
    ld hl,0x5a5a
    jr stub_ret
; Stack: packet, len.
_mqtt_send_raw_packet:
    ld a,'R'
    call log_a
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld b,(hl)
    ld a,b
    call log_a
send_log:
    ld a,(de)
    call log_a
    inc de
    djnz send_log
    ld a,(seed_send)
    ld l,a
    ld h,0x5a
    jr stub_ret
; Stack: packet, len, payload, cap, &id, &flags.
_spectrum_mqtt_parse_publish:
    ld a,'P'
    call log_a
    ld hl,2
    add hl,sp
    ld b,6
parse_log:
    ld a,(hl)
    call log_a
    inc hl
    djnz parse_log
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(seed_id)
    ld (de),a
    inc de
    ld a,(seed_id + 1)
    ld (de),a
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld a,(seed_pflags)
    ld (de),a
    ld hl,(seed_got)
    jr stub_ret
; Stack: dst, src, len.
_netchesszx_asm_net_copy:
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push hl
    ld h,b
    ld l,c
    pop bc
    ld a,b
    or c
    jr z,stub_ret
    ldir
    jr stub_ret

seed_count: defb 0
seed_head: defb 0
seed_cap: defb 0
seed_slot0: defw 0
seed_slot1: defw 0
seed_slot2: defw 0
seed_take0: defw 0
seed_take1: defw 0
seed_drain0: defb 0
seed_drain1: defb 0
seed_error_at: defb 0
seed_active: defb 0
seed_event: defb 0
seed_send: defb 0
seed_got: defw 0
seed_id: defw 0
seed_pflags: defb 0
rec_ret: defw 0
rec_flags: defb 0
rec_count: defb 0
rec_head: defb 0
rec_payload: defs {PAYLOAD}
rec_loglen: defb 0
rec_log: defs {LOG}
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
log_slack: defs 64
take_calls: defb 0
drain_calls: defb 0
error_calls: defb 0
log_ptr: defw 0
_mqtt_stream_active: defb 0
_mqtt_payload_count: defb 0
_mqtt_payload_head: defb 0
_net_payload_flags: defb 0
_mqtt_broker_keepalive: defs 2
_mqtt_stream: defs 8
slots:
    defs 2
    defm "zero slot text 0123456789 abcdefghijklmnopqrstuv"
    defs 2
    defm "ONE SLOT TEXT 9876543210 ABCDEFGHIJKLMNOPQRSTUVW!"
    defs 2
    defm "two-slot-text-0246813579-zyxwvutsrqponmlkjihgfed"
slots_slack: defs 64
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""

# (pattern, replacement[, the only target that assembles it]) in the ASM.
MUTANTS = (
    (r"(_spectrum_net_mqtt_read_payload:\s+)xor(\s+a)", r"\g<1>or\2"),
    (
        r"(ld\s+c,\(hl\)\s+ld\s+hl,_mqtt_payload_count\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)z",
        r"\g<1>nz",
    ),
    (r"dec(\s+\(hl\)\s+ld\s+hl,_mqtt_payload_head)", r"inc\1"),
    (r"(cp\s+)3(\s+jr\s+nz,mqtt_read_head)", r"\g<1>2\2"),
    (r"(jr\s+)nz(,mqtt_read_head)", r"\g<1>nc\2"),
    (r"(ld\s+\(hl\),a\s+ld\s+l,)b", r"\g<1>a"),
    (r"(cp\s+c\s+jr\s+)nc(,mqtt_read_idle)", r"\g<1>c\2"),
    (r"(ld\s+b,0\s+)inc(\s+bc)", r"\g<1>dec\2"),
    (r"(inc\s+hl\s+ld\s+a,\(hl\)\s+)inc(\s+hl\s+ldir)", r"\g<1>dec\2"),
    (r"(ldir\s+ld\s+\(_net_payload_flags\),a\s+ld\s+hl,)0", r"\g<1>1"),
    (r"(cp\s+)0xfb", r"\g<1>0xfd"),
    (r"(jr\s+)z(,mqtt_read_packet)", r"\g<1>nz\2"),
    (r"(jr\s+)z(,mqtt_read_idle_args)", r"\g<1>nz\2"),
    (r"(dec\s+a\s+jr\s+)nz(,mqtt_read_lost_args)", r"\g<1>z\2"),
    (r"(ld\s+hl,)0x00c0", r"\g<1>0x01c0"),
    (r"(add\s+hl,sp\s+ld\s+a,)2", r"\g<1>1"),
    (r"(or\s+a\s+jr\s+)z(,mqtt_read_lost_args)", r"\g<1>nz\2"),
    (r"(ld\s+hl,)-3", r"\g<1>-4"),
    (r"(mqtt_read_lost:\s+ld\s+hl,)-2", r"\g<1>-3"),
    (r"(mqtt_read_packet:\s+)inc(\s+l)", r"\g<1>dec\2"),
    (r"(ld\s+a,)c(\s+push\s+af\s+inc\s+sp\s+push\s+de)", r"\g<1>b\2"),
    (r"(ld\s+hl,_mqtt_stream)(\s+push\s+hl)", r"\g<1> + 1\2"),
    (r"(bit\s+7,d\s+jr\s+)nz(,mqtt_read_rejected)", r"\g<1>z\2"),
    (r"(push\s+de\s+ld\s+l,)h(\s+call\s+_mqtt_consume_stream_packet)", r"\g<1>l\2"),
    (r"(call\s+_mqtt_puback_id[^\n]*\s+pop\s+de\s+bit\s+7,d\s+jr\s+)nz", r"\g<1>z"),
    (
        r"(_mqtt_read_stream_packet:(?:[^\n]*\n){1,7}?\s+call\s+_mqtt_take_stream_packet\s+ld\s+a,h\s+or\s+l\s+ret\s+)nz",
        r"\g<1>z",
    ),
    (r"(ld\s+a,\(_mqtt_stream_active\)\s+or\s+a\s+jr\s+z,)mqtt_stream_lost", r"\1mqtt_stream_timeout"),
    (r"(ld\s+a,\(_mqtt_stream_active\)\s+or\s+a\s+jr\s+)z(,mqtt_stream_lost)", r"\g<1>nz\2"),
    (r"(ld\s+b,)2(\s)", r"\g<1>3\2"),
    (r"(ld\s+l,)64", r"\g<1>63"),
    (r"(jr\s+)nz(,mqtt_stream_drained)", r"\g<1>z\2"),
    (r"(sub\s+)2", r"\g<1>1"),
    (r"(or\s+a\s+jr\s+)z(,mqtt_stream_empty)", r"\g<1>nz\2"),
    (r"(mqtt_stream_timeout:\s+ld\s+hl,)-4", r"\g<1>-3"),
    (r"(mqtt_stream_empty:\s+ld\s+a,\(_mqtt_stream_active\)\s+or\s+a\s+jr\s+)nz", r"\g<1>z"),
    (r"(mqtt_stream_lost:\s+ld\s+hl,)-2", r"\g<1>-4"),
    (r"(dec\s+l\s+jr\s+)nz(,mqtt_stream_lost)", r"\g<1>z\2", "Next"),
    (r"(_mqtt_puback_id:(?:[^\n]*\n){0,3}?\s+ld\s+a,h\s+or\s+l\s+ret\s+)z", r"\g<1>nz"),
    (r"(ld\s+a,h\s+ld\s+h,l\s+ld\s+l,)a", r"\g<1>h"),
    (r"(ld\s+hl,)0x0240", r"\g<1>0x0340"),
    (r"(add\s+hl,sp\s+ld\s+a,)4", r"\g<1>3"),
)


def cases() -> list[bytes]:
    rng = random.Random(0x51AD)
    word = lambda value: (value & 0xFFFF).to_bytes(2, "little")
    out = []
    for _ in range(40 * BATCH):
        slots = b"".join(
            bytes((rng.choice((0, 4, 19, 20, 47, 48, 49, 60)), rng.randrange(256)))
            for _ in range(3)
        )
        out.append(
            bytes(
                (
                    rng.choice((0, 0, 0, 1, 2, 3)),
                    rng.choice((0, 1, 2, 2, 5)),
                    rng.choice((0, 1, 5, 20, 21, 49, 50)),
                )
            )
            + slots
            + word(rng.choice((0, 0, 0, 1, 5, 160, -2, -4, -4)))
            + word(rng.choice((0, 7, 100, -2)))
            + bytes(
                (
                    rng.choice((0, 0, 1, 2)),
                    rng.choice((0, 1, 2)),
                    rng.choice((0, 0, 0, 1, 2, 3)),
                    rng.choice((0, 1, 1)),
                    rng.choice((0, 1, 1, 2)),
                    rng.choice((0, 1)),
                )
            )
            + word(rng.choice((0, 5, 48, -1, -3)))
            + word(rng.choice((0, 0, 1, 0x1234, 0xFF00)))
            + bytes((rng.choice((0, 1, 2, 3)),))
        )
    abort_rng = random.Random(0x51AE)
    for _ in range(BATCH):
        slots = b"".join(
            bytes(
                (
                    abort_rng.choice((0, 4, 19, 20, 47, 48, 49, 60)),
                    abort_rng.randrange(256),
                )
            )
            for _ in range(3)
        )
        out.append(
            bytes(
                (
                    abort_rng.choice((0, 0, 0, 0, 1)),
                    abort_rng.choice((0, 1, 2)),
                    abort_rng.choice((0, 1, 5, 20, 49, 50)),
                )
            )
            + slots
            + word(abort_rng.choice((0, 0, 0, 0, 1, 5, -2, -4)))
            + word(abort_rng.choice((0, 7, 100, -2)))
            + bytes(
                (
                    abort_rng.choice((0, 1, 2, 3, 3)),
                    abort_rng.choice((0, 1, 2, 3, 3)),
                    abort_rng.choice((0, 0, 0, 1, 2, 3)),
                    abort_rng.choice((0, 1, 1, 1)),
                    abort_rng.choice((0, 1, 2)),
                    abort_rng.choice((0, 1)),
                )
            )
            + word(abort_rng.choice((0, 5, 48, -1, -3)))
            + word(abort_rng.choice((0, 1, 0x1234)))
            + bytes((abort_rng.choice((0, 1, 2, 3)),))
        )
    assert all(len(case) == SEED for case in out)
    return out


def build(tmp: Path, name: str, functions: str) -> Vector:
    functions = "\n".join(
        line
        for line in functions.splitlines()
        if not line.lstrip().upper().startswith("EXTERN ")
    )
    vector = Vector(tmp, name, HARNESS + functions + "\nread_end:\n" + helpers(), ["__SDCC_IX"])
    assert vector.address("read_end") < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes], timeout: float | None = None) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=60_000_000, timeout=timeout)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


STATE = RECORD - 8


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    low = lambda record: int.from_bytes(record[STATE : STATE + 2], "little")
    for got, want, case in zip(asm, c, batch):
        assert got[:STATE] == want[:STATE], (
            where,
            case.hex(),
            got[:5].hex(),
            want[:5].hex(),
            got[5 + PAYLOAD : STATE],
            want[5 + PAYLOAD : STATE],
        )
        assert got[STATE + 2 :] == want[STATE + 2 :] == ABI, (where, case.hex())
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))
        assert want[5 + PAYLOAD] < LOG, (where, case.hex())


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_read_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(SOURCE, ASM_NAMES, defines, tmp)
            c = compile_functions(SOURCE, C_NAMES, (*defines, "-DMQTT_READ_ASM=0"), tmp)
            assert "mqtt_read_packet:" in asm and "mqtt_read_packet:" not in c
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
            logs = b"".join(
                r[6 + PAYLOAD : 6 + PAYLOAD + r[5 + PAYLOAD]]
                for chunk in want
                for r in chunk
            )
            for tag in b"TDWSKRPC" + (b"E" if target == "Next" else b""):
                assert logs.count(bytes((tag,))) > 100, chr(tag)
            returns = [int.from_bytes(r[:2], "little") for chunk in want for r in chunk]
            assert all(returns.count(v) > 200 for v in (0, 0xFFFD, 0xFFFE)), returns
            caught = 0
            for n, (pattern, repl, *only) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                if only and only[0] != target:
                    continue
                try:
                    vector = build(tmp, f"mutant{n}_{target}", mutated)
                    for index in (*range(12), len(batches) - 1):
                        batch = batches[index]
                        compare(
                            run(vector, batch, timeout=10),
                            want[index],
                            batch,
                            "mutant",
                        )
                except (AssertionError, subprocess.TimeoutExpired):
                    caught += 1
                    continue
                raise AssertionError(
                    f"{target}: mutant {pattern!r} -> {repl!r} survived"
                )
            sizes = [
                v.address("read_end") - v.address("_spectrum_net_mqtt_read_payload")
                for v in (asm_vector, c_vector)
            ]
            print(
                f"[OK] {target} MQTT read payload: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; "
                f"ASM {sizes[0]} B, C {sizes[1]} B"
            )


if __name__ == "__main__":
    main()
