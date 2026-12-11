#!/usr/bin/env python3
"""Run production PUBLISH/SUBSCRIBE opcodes against their portable C oracles.

SUBSCRIBE is compiled from MQTT_CONNECT with the overlay flags. Compare
the entire arena and verify caller cleanup, arguments, IX and IY on every call.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions, compile_module
from test_c2asm_mqtt_publish_res import helpers
from test_spectrum_asm_vectors import ROOT


ARENA_SIZE = 768
OUT, TOPIC, PAYLOAD = 32, 256, 512
BATCH_SIZE = 16

HARNESS = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (script_ptr),hl
next_case:
    ld hl,(script_ptr)
    ld de,arguments
    ld bc,{argc}
    ldir
    ld de,arena_seed
    ld bc,768
    ldir
    ld (script_ptr),hl
    xor a
    ld (pass),a
    ld hl,_builder_reference
    ld (entry_call+1),hl
next_pass:
    ld hl,arena_seed
    ld de,arena
    ld bc,768
    ldir
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,-{argc}
    add hl,sp
    ld sp,hl
    ex de,hl
    ld hl,arguments
    ld bc,{argc}
    ldir
entry_call:
    call 0
    ld a,l
    ld (return_value),a
    ld (callee_sp),sp
    ld hl,0
    add hl,sp
    ld de,args_after
    ld bc,{argc}
    ldir
    ld hl,{argc}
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
    ld a,(return_value)
    ld (reference_return),a
    ld hl,arena
    ld de,reference_arena
    ld bc,768
    ldir
    ld a,1
    ld (pass),a
    ld hl,_spectrum_mqtt_{kind}
    ld (entry_call+1),hl
    jr next_pass
compare_output:
    ld a,(return_value)
    ld hl,reference_return
    cp (hl)
    jr nz,output_bad
    ld hl,arena
    ld de,reference_arena
    ld bc,768
    call compare_bytes
    jr nz,output_bad
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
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
    ld de,0xff00-{argc}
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
    ld hl,arguments
    ld de,args_after
    ld bc,{argc}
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
case_index: DEFB 0
pass: DEFB 0
script_ptr: DEFW 0
reference_return: DEFB 0
return_value: DEFB 0
callee_sp: DEFW 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
arguments: DEFS {argc}
args_after: DEFS {argc}
arena: DEFS 768
arena_seed: DEFS 768
reference_arena: DEFS 768
script: DEFS {script_size}
"""


@dataclass
class Case:
    name: str
    topic: bytes = b"/w2b"
    payload: bytes = b"MOVE 1 e2e4 e4"
    cap: int = 255
    packet_id: int = 0xA15C
    retain: int = 0
    out: int = OUT
    topic_at: int = TOPIC
    payload_at: int = PAYLOAD


def cases(kind: str) -> list[Case]:
    result = []
    for topic_len in (0, 1, 47, 48, 49, 96, 255):
        for payload_len in ((0, 1, 75, 76, 95, 96, 97, 255) if kind == "publish" else (0,)):
            remaining = 4 + topic_len + payload_len
            size = remaining + (2 if remaining < 128 else 3) if kind == "publish" else topic_len + 7
            for cap in sorted({0, 1, (size - 1) & 255, size & 255, 255}):
                result.append(Case(f"lengths-{topic_len}-{payload_len}-cap-{cap}", b"t" * topic_len,
                                   b"p" * payload_len, cap=cap))
    for packet_id in (0, 1, 0xFF, 0x100, 0x1234, 0xFFFF):
        for retain in (0, 1, 2, 0x80, 255):
            result.append(Case(f"id-{packet_id}-retain-{retain}", packet_id=packet_id, retain=retain))
    # Hit the one/two-byte Remaining Length transition with accepted lengths.
    if kind == "publish":
        for payload_len in (75, 76):
            result.append(Case(f"remaining-{52 + payload_len}", b"t" * 48, b"p" * payload_len))
    # Headers may overwrite sources before either forward copy starts. Include
    # both overlap directions, equality and cross-aliases between the sources.
    base = Case("alias", topic=b"topic-12", payload=b"payload-3456", out=320)
    for offset in (-12, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 20, 30):
        result.append(replace(base, name=f"alias-topic-{offset}", topic_at=320 + offset))
        if kind == "publish":
            result.append(replace(base, name=f"alias-payload-{offset}", payload_at=320 + offset))
    for cap in (0, 1, 255):
        result.append(replace(base, name=f"source-alias-cap-{cap}", topic_at=360, payload_at=362, cap=cap))
        result.append(replace(base, name=f"alias-invalid-id-{cap}", topic_at=320, packet_id=0, cap=cap))
    return result


def compile_builder(kind: str, defines: tuple[str, ...], native: int, tmp: Path) -> str:
    symbol = f"_spectrum_mqtt_{kind}:\n"
    options = defines + (f"-DMQTT_{kind.upper()}_ASM={native}",)
    if kind == "subscribe":
        asm = compile_module(ROOT / "src/spectrum/overlay/mqtt_connect_ovl.c",
                             tmp / f"subscribe_{native}.asm", options)
        body = asm.split(symbol, 1)[1]
        for end in ("\n;\t---------------------------------", "\n\tSECTION IGNORE"):
            body = body.split(end, 1)[0]
        body = symbol + body + "\n"
    else:
        body = compile_functions("src/spectrum/transport/mqtt_min.c",
                                 (f"spectrum_mqtt_{kind}",), options, tmp)
    return body if native else body.replace(symbol, "_builder_reference:\n")


def run_target(label: str, defines: tuple[str, ...], kind: str) -> None:
    inputs = cases(kind)
    argc = 10 if kind == "publish" else 7
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_builders_") as name:
        tmp = Path(name)
        bodies = "".join(compile_builder(kind, defines, native, tmp) for native in (0, 1))
        harness = HARNESS.format(argc=argc, kind=kind, script_size=(ARENA_SIZE + argc) * BATCH_SIZE)
        vector = Vector(tmp, kind, harness + bodies + helpers(), [d[2:] for d in defines] + ["__SDCC_IX"])
        assert len(vector.original) < 0x7000, "batch overlaps caller stack"
        for start in range(0, len(inputs), BATCH_SIZE):
            batch = inputs[start:start + BATCH_SIZE]
            script = bytearray()
            for case in batch:
                arena = bytearray((0xC3 ^ i) & 255 for i in range(ARENA_SIZE))
                arena[case.topic_at:case.topic_at + len(case.topic) + 1] = case.topic + b"\0"
                if kind == "publish":
                    arena[case.payload_at:case.payload_at + len(case.payload) + 1] = case.payload + b"\0"
                addr = vector.address("arena")
                arguments = ((addr + case.out).to_bytes(2, "little") + bytes((case.cap,))
                             + case.packet_id.to_bytes(2, "little")
                             + (addr + case.topic_at).to_bytes(2, "little"))
                if kind == "publish":
                    arguments += (addr + case.payload_at).to_bytes(2, "little") + bytes((case.retain,))
                script.extend(arguments + arena)

            def seed(patch) -> None:
                patch("case_count", bytes((len(batch),)))
                patch("script", bytes(script))

            ram = vector.run(seed, counter=15_000_000)
            index = ram.byte("case_index")
            if ram.byte("mismatch"):
                expected, actual = (ram.data(n, ARENA_SIZE) for n in ("reference_arena", "arena"))
                raise AssertionError((label, kind, batch[index].name, ram.byte("mismatch"), ram.abi(),
                                      ram.byte("reference_return"), ram.byte("return_value"),
                                      [(i, a, b) for i, (a, b) in enumerate(zip(expected, actual)) if a != b][:12]))
            assert index == len(batch), (label, kind, start, index)
        size = vector.address(f"mqtt_build_{kind}_bad") + 5 - vector.address(f"_spectrum_mqtt_{kind}")
        print(f"MQTT {kind.upper()} C/ASM passed ({label}, {len(inputs)} cases; ASM {size} B)")


def main() -> None:
    for label, _, defines in TARGETS:
        for kind in ("publish", "subscribe"):
            run_target(label, defines, kind)


if __name__ == "__main__":
    main()
