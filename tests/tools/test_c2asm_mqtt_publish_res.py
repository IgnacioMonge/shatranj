#!/usr/bin/env python3
"""Compare the complete resident PUBLISH parser's C and ASM opcodes.

Both production target configurations use the real SDCC stack ABI and MQTT
byte helpers. Compare the entire caller arena, including writes before errors,
overlapping buffers, argument bytes, caller cleanup, IX and IY.
"""

from __future__ import annotations

import random
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_spectrum_asm_vectors import ROOT, required_tool, sdcc_ix_helpers


ARENA_SIZE = 768
PACKET = 16
PAYLOAD = 288
PACKET_ID = 560
FLAGS = 564
BATCH_SIZE = 16

HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (script_ptr),hl
    ld a,(case_count)
    ld (cases_left),a
    xor a
    ld (case_index),a
next_case:
    ld hl,(script_ptr)
    ld de,arg_packet
    ld bc,10
    ldir
    ld de,arena_seed
    ld bc,{ARENA_SIZE}
    ldir
    ld (script_ptr),hl
    xor a
    ld (pass),a
    ld hl,_mqtt_parse_publish_reference
    ld (entry_call+1),hl
next_pass:
    ld hl,arena_seed
    ld de,arena
    ld bc,{ARENA_SIZE}
    ldir
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,(arg_flags)
    push hl
    ld hl,(arg_packet_id)
    push hl
    ld a,(arg_cap)
    push af
    inc sp
    ld hl,(arg_payload)
    push hl
    ld a,(arg_len)
    push af
    inc sp
    ld hl,(arg_packet)
    push hl
entry_call:
    call 0
    ld (return_value),hl
    ld (callee_sp),sp
    ld hl,0
    add hl,sp
    ld de,args_after
    ld bc,10
    ldir
    ld hl,10
    add hl,sp
    ld sp,hl
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    call check_abi
    ld a,(mismatch)
    or a
    jp nz,finish
    ld a,(pass)
    or a
    jr nz,compare_output
    ld hl,(return_value)
    ld (reference_return),hl
    ld hl,arena
    ld de,reference_arena
    ld bc,{ARENA_SIZE}
    ldir
    ld a,1
    ld (pass),a
    ld hl,_spectrum_mqtt_parse_publish
    ld (entry_call+1),hl
    jp next_pass
compare_output:
    ld hl,(return_value)
    ld de,(reference_return)
    or a
    sbc hl,de
    jr nz,output_bad
    ld hl,arena
    ld de,reference_arena
    ld bc,{ARENA_SIZE}
    call compare_bytes
    jr nz,output_bad
    ld hl,case_index
    inc (hl)
    ld hl,cases_left
    dec (hl)
    jp nz,next_case
    jr finish
output_bad:
    ld a,1
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done
check_abi:
    ld hl,(saved_sp)
    ld de,0xff00
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(callee_sp)
    ld de,0xfef6
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(saved_ix)
    ld de,0x1234
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(saved_iy)
    ld de,0x5c3a
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,arg_packet
    ld de,args_after
    ld bc,10
    call compare_bytes
    ret z
abi_bad:
    ld a,2
    ld (mismatch),a
    ret
compare_bytes:
    ld a,(de)
    cp (hl)
    ret nz
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,compare_bytes
    ret
test_result: DEFB 255
mismatch: DEFB 0
case_count: DEFB 0
cases_left: DEFB 0
case_index: DEFB 0
pass: DEFB 0
script_ptr: DEFW 0
reference_return: DEFW 0
return_value: DEFW 0
callee_sp: DEFW 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
arg_packet: DEFW 0
arg_len: DEFB 0
arg_payload: DEFW 0
arg_cap: DEFB 0
arg_packet_id: DEFW 0
arg_flags: DEFW 0
args_after: DEFS 10
arena: DEFS {ARENA_SIZE}
arena_seed: DEFS {ARENA_SIZE}
reference_arena: DEFS {ARENA_SIZE}
script: DEFS {(ARENA_SIZE + 10) * BATCH_SIZE}
"""


@dataclass
class Case:
    name: str
    packet: bytes
    length: int | None = None
    cap: int = 160
    payload: int = PAYLOAD
    packet_id: int = PACKET_ID
    flags: int = FLAGS


def publish(
    topic=b"/w2b",
    payload=b"MOVE 1 e2e4 e4",
    header=0x32,
    packet_id=0xA15C,
    two_bytes=False,
) -> bytes:
    body = bytes((0, len(topic))) + topic
    if (header >> 1) & 3:
        body += packet_id.to_bytes(2, "big")
    body += payload
    remaining = len(body)
    varint = (
        bytes(((remaining & 127) | 128, remaining >> 7))
        if remaining >= 128 or two_bytes
        else bytes((remaining,))
    )
    return bytes((header,)) + varint + body


def cases() -> list[Case]:
    result = []
    # Header semantics, each recognized suffix and lookalikes, binary topic.
    for header in range(0x30, 0x40):
        for topic in (
            b"",
            b"x",
            b"/w2b",
            b"/b2w",
            b"a\0/w2b",
            b"/w2w",
            b"/b2b",
            b"/W2b",
            b"/w3b",
            b"w2b",
            b"/x2m",
        ):
            result.append(
                Case(f"header-{header:02x}-{topic!r}", publish(topic, header=header))
            )
    for header in (0, 0x10, 0x20, 0x40, 0x90, 0xD0, 0xFF):
        result.append(Case(f"type-{header}", publish(header=header)))
    # Every read-length boundary on a valid QoS1 retained route packet.
    packet = publish(header=0x33)
    for length in range(len(packet) + 3):
        result.append(Case(f"truncated-{length}", packet, length=length))
    for size in (0, 1, 2, 35, 96, 124, 125, 126, 152, 153, 154, 155, 156):
        for qos in (0, 1):
            packet = publish(b"t", b"P" * size, 0x31 | (qos << 1))
            for cap in sorted({0, 1, size, size + 1, 255}):
                result.append(
                    Case(f"payload-{size}-qos-{qos}-cap-{cap}", packet, cap=cap)
                )
    for packet_id in (0, 1, 0xFF, 0x100, 0x1234, 0xFFFF):
        result.append(Case(f"id-{packet_id}", publish(packet_id=packet_id)))
    for index in (0, 1, 13):
        data = bytearray(b"MOVE 1 e2e4 e4")
        data[index] = 0
        result.append(Case(f"embedded-nul-{index}", publish(payload=data)))
    # Every Remaining Length low byte, including non-minimal two-byte forms;
    # deterministic tail keeps every possible topic field read inside the arena.
    for first in range(256):
        second = (0, 1, 2, 0x7F, 0x80, 0x81, 0xFF)[first % 7]
        packet = bytes((0x33, first, second)) + bytes(253)
        result.append(Case(f"varint-{first}-{second}", packet, length=255))
    for second in range(256):
        result.append(
            Case(
                f"varint-second-{second}", bytes((0x31, 0x80, second, 0, 0)), length=255
            )
        )
    for topic_len in (0, 1, 2, 3, 4, 48, 127, 154, 155, 156, 157, 158, 255):
        packet = bytearray(publish(b"t", b"PAYLOAD"))
        packet[3] = topic_len
        result.append(Case(f"topic-length-{topic_len}", bytes(packet)))
    for high in (1, 0x7F, 0x80, 0xFF):
        packet = bytearray(publish())
        packet[2] = high
        result.append(Case(f"topic-high-{high}", bytes(packet)))
    # Route flags must survive failure before packet ID, and ID before cap/NUL.
    for qos in (0, 1):
        for extra in (b"", b"\xa1", b"\xa1\x5c", b"\xa1\x5c\0X"):
            body = b"\0\4/w2b" + extra
            packet = bytes((0x31 | (qos << 1), len(body))) + body
            result.append(Case(f"partial-id-{qos}-{extra!r}", packet, cap=1))
    # No restrict contract: support packet/output and output/output aliases.
    base = Case("alias", publish(header=0x33))
    for payload in (
        PACKET,
        PACKET + 4,
        PACKET + 8,
        PACKET + 10,
        PACKET + 11,
        PACKET_ID,
        FLAGS,
        PAYLOAD,
    ):
        result.append(replace(base, name=f"alias-payload-{payload}", payload=payload))
    for out in (
        PACKET,
        PACKET + 1,
        PACKET + 2,
        PACKET + 5,
        PACKET + 6,
        PACKET + 8,
        PACKET + 9,
        PACKET + 10,
        PAYLOAD,
        PACKET_ID,
        FLAGS,
    ):
        result.append(replace(base, name=f"alias-id-{out}", packet_id=out))
        result.append(replace(base, name=f"alias-flags-{out}", flags=out))
    rng = random.Random(0xA117)
    for i in range(80):
        topic = rng.choice((b"", b"/w2b", b"/b2w", b"meta", b"\0/w2b"))
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(100)))
        packet = bytearray(
            publish(
                topic,
                data,
                rng.randrange(0x30, 0x40),
                rng.randrange(65536),
                bool(i % 2),
            )
        )
        if i % 3 == 0:
            packet[rng.randrange(len(packet))] = rng.randrange(256)
        result.append(
            Case(
                f"random-{i}",
                bytes(packet),
                length=rng.choice((len(packet), rng.randrange(256))),
                cap=rng.randrange(256),
            )
        )
    return result


def helpers() -> str:
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    parts = []
    for start, end in (
        ("_netchesszx_asm_ld_hl_ix4:", "; Fixed RESTORE RS state kernel."),
        ("netchesszx_load_stack_args2:", "; DIRECT assembles the role-owner parser"),
        ("_netchesszx_asm_mqtt_strlen8:", "; uint8_t netchess_text_is"),
    ):
        parts.append(text[text.index(start) : text.index(end)])
    # The C reference builders copy through mqtt_copy, which the firmware
    # links only on SpectraNext, whose C builders are its sole callers.
    parts[-1] = parts[-1].replace("IFDEF NETCHESSZX_SPECTRANEXT\n", "").replace("ENDIF\n", "")
    parts.extend(
        path.read_text(encoding="ascii")
        for path in sdcc_ix_helpers(required_tool("z80asm"))
    )
    return "\n".join(parts)


def run_target(label: str, defines: tuple[str, ...], inputs: list[Case]) -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_publish_") as name:
        tmp = Path(name)
        bodies = []
        for native in (0, 1):
            body = compile_functions(
                "src/spectrum/transport/mqtt_min.c",
                ("spectrum_mqtt_parse_publish",),
                defines + (f"-DMQTT_PARSE_PUBLISH_ASM={native}",),
                tmp,
            )
            if not native:
                body = body.replace(
                    "_spectrum_mqtt_parse_publish:", "_mqtt_parse_publish_reference:"
                )
            bodies.append(body)
        vector = Vector(
            tmp,
            "publish",
            HARNESS + "".join(bodies) + helpers(),
            [d[2:] for d in defines] + ["__SDCC_IX"],
        )
        assert len(vector.original) < 0x7000, "batch overlaps caller stack"
        for start in range(0, len(inputs), BATCH_SIZE):
            batch = inputs[start : start + BATCH_SIZE]
            script = bytearray()
            for case in batch:
                arena = bytearray((0xC3 ^ i) & 255 for i in range(ARENA_SIZE))
                arena[PACKET : PACKET + 256] = case.packet.ljust(256, b"\xa9")
                length = len(case.packet) if case.length is None else case.length
                assert 0 <= length <= 255 and len(case.packet) <= 256, case.name
                addr = vector.address("arena")
                arguments = (
                    (addr + PACKET).to_bytes(2, "little")
                    + bytes((length,))
                    + (addr + case.payload).to_bytes(2, "little")
                    + bytes((case.cap,))
                    + (addr + case.packet_id).to_bytes(2, "little")
                    + (addr + case.flags).to_bytes(2, "little")
                )

                script.extend(arguments + arena)

            def seed(patch) -> None:
                patch("case_count", bytes((len(batch),)))
                patch("script", bytes(script))

            ram = vector.run(seed, counter=10_000_000)
            index = ram.byte("case_index")
            if ram.byte("mismatch"):
                case = batch[index]
                want, got = (
                    ram.data(name, ARENA_SIZE) for name in ("reference_arena", "arena")
                )
                raise AssertionError(
                    (
                        label,
                        case.name,
                        ram.byte("mismatch"),
                        ram.byte("pass"),
                        ram.abi(),
                        ram.word("callee_sp"),
                        ram.word("reference_return"),
                        ram.word("return_value"),
                        [
                            (i, a, b)
                            for i, (a, b) in enumerate(zip(want, got))
                            if a != b
                        ][:12],
                    )
                )
            assert index == len(batch), (label, start, index)
        size = (
            vector.address("mqtt_publish_done")
            + 3
            - vector.address("_spectrum_mqtt_parse_publish")
        )
        print(
            f"PUBLISH parser C/ASM passed ({label}, {len(inputs)} cases; ASM {size} B)"
        )


def main() -> int:
    inputs = cases()
    for label, _next_target, defines in TARGETS:
        run_target(label, defines, inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
