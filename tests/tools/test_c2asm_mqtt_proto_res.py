#!/usr/bin/env python3
"""Compare mqtt_session_protocol.c and takeback_ply C vs ASM on Classic and Next.

Covers:
- netchess_mqtt_session_color_value (MQTT_SESSION_PROTO_ASM)
- netchess_mqtt_session_parse_sid_end (MQTT_SESSION_PROTO_ASM)
- netchess_mqtt_session_parse_host (MQTT_SESSION_PROTO_ASM)
- netchess_proto_takeback_ply (PROTO_EXTRA_PARSE_ASM, game_protocol_extra.c)

Production kernels (_netchess_after_prefix, _netchess_mqtt_session_parse_u16_token)
run behind logging wrappers that record call id, decoded arguments (and for
&ply, both the pointer value and the address inside the caller frame), SP at
call, and scramble all non-return registers and flags. Checks return value,
memory/guard bytes, stack args, call order/args, SP/IX/IY preservation, peak
stack depth <= C (0xA5 sentinels and per-call SP), ASM/C branch coverage, and
seeded ASM mutants.
"""

from __future__ import annotations

import random
import re
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_calls import COVER_SIZE, helpers, instrument, marker_lines, seen
from c2asm_vectors import TARGETS, Vector, compile_functions
from asm_harness import ROOT

SOURCES = (
    (
        "src/common/protocol/mqtt_session_protocol.c",
        "MQTT_SESSION_PROTO_ASM",
        (
            "netchess_mqtt_session_color_value",
            "netchess_mqtt_session_parse_sid_end",
            "netchess_mqtt_session_parse_host",
        ),
    ),
    (
        "src/common/protocol/game_protocol_extra.c",
        "PROTO_EXTRA_PARSE_ASM",
        ("netchess_proto_takeback_ply",),
    ),
)
FUNCTIONS = (
    "netchess_mqtt_session_color_value",
    "netchess_mqtt_session_parse_sid_end",
    "netchess_mqtt_session_parse_host",
    "netchess_proto_takeback_ply",
)
COLOR, SID, HOST, TAKEBACK = range(4)

AREA = 0xFD00
AREA_SIZE = 64
STR_MAX = 40
COLOR_OFF, SID_OFF = 48, 52
ARGS = 0xFEF0
ARGS_SIZE = 8
ENTRY = ARGS - 2
STACK_LOW = 0xFE00
MAXCALLS = 4
LOGS = 1 + MAXCALLS * 5 + MAXCALLS * 4
CASE = 2 + ARGS_SIZE + AREA_SIZE
RECORD = 2 + AREA_SIZE + ARGS_SIZE + 8 + LOGS
BATCH = 90
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A


def kernels() -> str:
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    u16 = text[
        text.index("_netchess_mqtt_session_parse_u16_token:") : text.index(
            "; The label stays on SpectraNext"
        )
    ]
    ap = text[
        text.index("_netchess_after_prefix:") : text.index("_netchesszx_asm_net_copy:")
    ]
    body = u16 + "\n" + ap
    body = re.sub(r"(?<!\w)_netchess_mqtt_session_parse_u16_token(?!\w)", "k_parse_u16", body)
    body = re.sub(r"(?<!\w)_netchess_after_prefix(?!\w)", "k_after_prefix", body)
    return body + "\n"


WRAPPERS = f"""
; Wrapper 1: _netchess_mqtt_session_parse_u16_token(p, out) __z88dk_callee
_netchess_mqtt_session_parse_u16_token:
    ld (w_ret),hl
    ld hl,0
    add hl,sp
    ld (w_sp),hl
    pop bc
    pop de          ; p
    pop hl          ; out
    push bc
    push hl
    push de
    ld (w_arg1),de
    ld (w_arg2),hl
    ld a,1
    ld (w_id),a
    call w_log
    pop de
    pop hl
    push hl
    push de
    call k_parse_u16
    ld (w_hl),hl
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,0x37
    ld (scr),a
    ld hl,(w_hl)
    ret

; Wrapper 2: _netchess_after_prefix(text, prefix) __z88dk_callee
_netchess_after_prefix:
    ld hl,0
    add hl,sp
    ld (w_sp),hl
    pop bc
    pop de          ; text
    pop hl          ; prefix
    push bc
    push hl
    push de
    ld (w_arg1),de
    ld (w_arg2),hl
    ld a,2
    ld (w_id),a
    call w_log
    pop de
    pop hl
    push hl
    push de
    call k_after_prefix
    ld (w_hl),hl
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,0x53
    ld (scr),a
    ld hl,(w_hl)
    ret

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
    ld hl,w_arg2
    ldi
    ldi
    ld (side_ptr),de
    ld de,(log_ptr)
    ld a,(w_id)
    ld (de),a
    inc de
    ld hl,w_arg1
    ldi
    ldi
    ld a,(w_id)
    cp 2
    jr z,w_log_ptr2
    ld hl,0
    ld a,l
    ld (de),a
    inc de
    ld (de),a
    inc de
    jr w_log_done
w_log_ptr2:
    ld hl,w_arg2
    ldi
    ldi
w_log_done:
    ld (log_ptr),de
    ret
"""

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
    ld (harness_sp),sp
    ld sp,ARGS
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld a,(kind)
    cp {TAKEBACK}
    jr nz,call_stack_fn
    ld hl,(ARGS)
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,a
    call _netchess_proto_takeback_ply
    jr call_done
call_stack_fn:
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
    ld h,0
call_done:
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld (ret_val),hl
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

entry_table:
    defw _netchess_mqtt_session_color_value
    defw _netchess_mqtt_session_parse_sid_end
    defw _netchess_mqtt_session_parse_host
_NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX:
    defm "CANCEL TAKEBACK ", 0
defc _NETCHESS_PROTO_TAKEBACK_PREFIX = _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX + 7

case_ptr: defw 0
result_ptr: defw 0
harness_sp: defw 0
log_ptr: defw 0
side_ptr: defw 0
w_ret: defw 0
w_sp: defw 0
w_hl: defw 0
w_arg1: defw 0
w_arg2: defw 0
w_id: defb 0
case_left: defb 0
case_count: defb 0
kind: defb 0
scr: defb 0
ret_val: defw 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_start:
ncalls: defb 0
log_buf: defs {MAXCALLS * 5}
side_buf: defs {MAXCALLS * 4}
test_result: defb 255
cover: defs {COVER_SIZE}
case_data: defs {BATCH * CASE}
result_data: defs {BATCH * RECORD}
"""


def clean(body: str) -> str:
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
            assert "mspc_store:" in body or "tbp_call:" in body, "missing ASM path"
        else:
            assert "mspc_store:" not in body and "tbp_call:" not in body
        for name in names:
            label = f"_{name}:\n"
            part = label + body.split(label, 1)[1]
            for other in names:
                if other != name and f"_{other}:\n" in part:
                    part = part.split(f"_{other}:\n", 1)[0]
            parts.append(clean(part) + f"{name}_end:\n    defb 0\n")
    return "".join(parts)


def build(tmp: Path, name: str, bodies: str) -> Vector:
    vector = Vector(
        tmp, name, HARNESS + WRAPPERS + kernels() + bodies + helpers(), ["__SDCC_IX"]
    )
    assert 0x8000 + len(vector.original) <= AREA, "vector overlaps its buffers"
    return vector


def make_area(rng: random.Random, payload: bytes) -> bytes:
    data = bytearray(rng.randrange(1, 256) for _ in range(AREA_SIZE))
    clipped = payload[:STR_MAX]
    data[: len(clipped)] = clipped
    return bytes(data)


def make_case(kind: int, rng: random.Random, args: bytes, payload: bytes = b"") -> bytes:
    pad = bytes(rng.randrange(256) for _ in range(ARGS_SIZE - len(args)))
    return bytes((kind, rng.randrange(256))) + args + pad + make_area(rng, payload)


def cases() -> list[bytes]:
    rng = random.Random(0x4D515454)
    out: list[bytes] = []

    # color_value: all key chars + boundary chars
    for ch in b"WBVXYACbw \x00\xff":
        args = struct.pack("<BH", ch, AREA + COLOR_OFF)
        out.append(make_case(COLOR, rng, args))

    # parse_sid_end
    for text in (
        b"1\0",
        b"0\0",
        b"00\0",
        b"01\0",
        b"65535\0",
        b"65536\0",
        b"99999\0",
        b"12 \0",
        b"12x\0",
        b"0x\0",
        b"\0",
        b"abc\0",
        b"12345\0",
        b"256\0",
        b"255\0",
        b"65530\0",
        b"65534\0",
    ):
        args = struct.pack("<HH", AREA, AREA + SID_OFF)
        out.append(make_case(SID, rng, args, text))

    # parse_host
    for text in (
        b"H W 1\0",
        b"H B 65535\0",
        b"H W 0\0",
        b"H B 000\0",
        b"H W 12 x\0",
        b"H W 12 \0",
        b"H W 65536\0",
        b"H W \0",
        b"H W  1\0",
        b"H Wx1\0",
        b"H X 1\0",
        b"H w 1\0",
        b"H b 1\0",
        b"HW 1\0",
        b"H\0",
        b"J W 1\0",
        b"\0",
        b"H  W 1\0",
        b"H B 42\0",
        b"H B 00042\0",
        b"H B 256\0",
        b"H B 512\0",
    ):
        args = struct.pack("<HHH", AREA, AREA + COLOR_OFF, AREA + SID_OFF)
        out.append(make_case(HOST, rng, args, text))

    # Overlap host_color with payload[3]
    out.append(make_case(HOST, rng, struct.pack("<HHH", AREA, AREA + 3, AREA + SID_OFF), b"H W 7\0"))
    out.append(make_case(HOST, rng, struct.pack("<HHH", AREA, AREA + 3, AREA + SID_OFF), b"H B 7\0"))

    # takeback_ply
    out.append(make_case(TAKEBACK, rng, struct.pack("<H", 0)))
    for text in (
        b"TAKEBACK 1\0",
        b"TAKEBACK 0\0",
        b"TAKEBACK 65535\0",
        b"TAKEBACK 65536\0",
        b"TAKEBACK 12 \0",
        b"TAKEBACK 12x\0",
        b"TAKEBACK \0",
        b"TAKEBACK\0",
        b"TAKEBACK x\0",
        b"CANCEL TAKEBACK 1\0",
        b"CANCEL TAKEBACK 0\0",
        b"CANCEL TAKEBACK 65535\0",
        b"CANCEL TAKEBACK 65536\0",
        b"CANCEL TAKEBACK 9 x\0",
        b"CANCEL TAKEBACK \0",
        b"CANCEL DRAW\0",
        b"CHAT 1\0",
        b"MOVE 1 e2e4\0",
        b"\0",
        b"C\0",
        b"T\0",
        b"TAKEBACK 0007\0",
        b"CANCEL TAKEBACK 256\0",
    ):
        out.append(make_case(TAKEBACK, rng, struct.pack("<H", AREA), text))

    # Random cases across all four functions
    for _ in range(180):
        roll = rng.randrange(4)
        if roll == COLOR:
            ch = rng.choice(b"WBwbHh012 \0\x7f\xff")
            out.append(make_case(COLOR, rng, struct.pack("<BH", ch, AREA + COLOR_OFF)))
        elif roll == SID:
            s = str(rng.choice((0, 1, 255, 256, 65534, 65535, 65536, rng.randrange(70000)))).encode()
            s += rng.choice((b"\0", b"\0", b" \0", b"x\0"))
            out.append(make_case(SID, rng, struct.pack("<HH", AREA, AREA + SID_OFF), s))
        elif roll == HOST:
            p = rng.choice((b"H ", b"H ", b"J ", b"Hx"))
            p += rng.choice((b"W", b"B", b"X", b"w"))
            p += rng.choice((b" ", b" ", b"x"))
            p += str(rng.choice((0, 1, 256, 65535, 65536, rng.randrange(1, 5000)))).encode()
            p += rng.choice((b"\0", b"\0", b" x\0"))
            out.append(make_case(HOST, rng, struct.pack("<HHH", AREA, AREA + COLOR_OFF, AREA + SID_OFF), p))
        else:
            p = rng.choice((b"TAKEBACK ", b"CANCEL TAKEBACK ", b"CANCEL ", b"OTHER "))
            p += str(rng.choice((0, 1, 255, 256, 65535, 65536, rng.randrange(1, 2000)))).encode()
            p += rng.choice((b"\0", b"\0", b" \0", b"z\0"))
            out.append(make_case(TAKEBACK, rng, struct.pack("<H", AREA), p))

    rng.shuffle(out)
    return out


def fields(record: bytes) -> dict:
    at = 2 + AREA_SIZE + ARGS_SIZE
    words = struct.unpack_from("<HHHH", record, at)
    ncalls = record[at + 8]
    log = record[at + 9 : at + 9 + MAXCALLS * 5]
    side = record[at + 9 + MAXCALLS * 5 :]
    return {
        "ret": struct.unpack_from("<H", record, 0)[0],
        "area": record[2 : 2 + AREA_SIZE],
        "args": record[2 + AREA_SIZE : at],
        "abi": words[:3],
        "low": words[3],
        "ncalls": ncalls,
        "log": log,
        "calls": [struct.unpack_from("<HH", side, 4 * i) for i in range(ncalls)],
    }


def check(asm: bytes, c: bytes, case_bytes: bytes) -> str | None:
    a, r = fields(asm), fields(c)
    kind = case_bytes[0]
    for key in ("ret", "area", "args", "ncalls", "log"):
        if a[key] != r[key]:
            return f"{key}: asm={a[key]!r} c={r[key]!r}"
    if a["abi"] != (ABI_SP, ABI_IX, ABI_IY) or r["abi"] != (ABI_SP, ABI_IX, ABI_IY):
        return f"abi: {a['abi']} vs {r['abi']}"
    if a["low"] < r["low"]:
        return f"stack deeper: asm={a['low']:#x} c={r['low']:#x}"
    for i, ((sp_a, p2_a), (sp_c, p2_c)) in enumerate(zip(a["calls"], r["calls"])):
        if sp_a < sp_c:
            return f"call {i} deeper"
        if kind == TAKEBACK and a["log"][5 * i] == 1:
            if not (STACK_LOW <= p2_a <= ENTRY - 2):
                return f"call {i} &ply out of frame: {p2_a:#x}"
            if not (STACK_LOW <= p2_c <= ENTRY - 2):
                return f"C call {i} &ply out of frame: {p2_c:#x}"
    return None


def run_batches(vector: Vector, inputs: list[bytes], want=None, strict: bool = True):
    records, cover = [], bytearray(COVER_SIZE)
    for start in range(0, len(inputs), BATCH):
        batch = inputs[start : start + BATCH]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("case_data", b"".join(batch))

        try:
            ram = vector.run(seed, counter=40_000_000)
        except AssertionError:
            if strict:
                raise
            return None
        data = ram.data("result_data", len(batch) * RECORD)
        got = [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]
        if want is not None:
            for record, expected, case_bytes in zip(got, want[start:], batch):
                problem = check(record, expected, case_bytes)
                if problem is not None:
                    if strict:
                        raise AssertionError(
                            (problem, case_bytes[0], case_bytes[2:10].hex(), record[:8].hex(), expected[:8].hex())
                        )
                    return None
        records += got
        for i, value in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= value
    return records, cover


MUTANTS = (
    # color_value
    (r"(cp\s+)'W'", r"\1'w'"),
    (r"(jr\s+z,mspc_store)", r"jr nz,mspc_store"),
    (r"(cp\s+)'B'", r"\1'b'"),
    (r"(ld\s+l,c\s+ret\s+)nz", r"\1z"),
    (r"inc\s+c(\s+mspc_store:)", r"nop\1"),
    (r"(mspc_store:\s+ld\s+a,c\s+ld\s+\(de\),a\s+ld\s+l,)1", r"\g<1>0"),
    # parse_sid_end
    (r"(call\s+_netchess_mqtt_session_parse_u16_token\s+pop\s+de\s+ld\s+a,h\s+or\s+l\s+)ret\s+z(\s+ld\s+a,\(de\))", r"\1nop\2"),
    (r"(or\s+c\s+jr\s+)z(,msps_zero)", r"\1nz\2"),
    (r"(ld\s+a,\(hl\)\s+or\s+a\s+ld\s+l,1\s+ret\s+)z", r"\1nz"),
    (r"(msps_zero:\s+ld\s+l,)0", r"\g<1>1"),
    # parse_host
    (r"(cp\s+)'H'", r"\1'J'"),
    (r"(inc\s+de\s+ld\s+a,\(de\)\s+cp\s+)' '(\s+jr\s+nz,msph_ret0\s+inc\s+de\s+ld\s+a,\(de\)\s+inc\s+hl)", r"\1'.'\2"),
    (r"(call\s+_netchess_mqtt_session_color_value\s+pop\s+af\s+inc\s+sp\s+pop\s+de\s+ld\s+a,l\s+or\s+a\s+)ret\s+z", r"\1nop"),
    (r"(ld\s+hl,)6(\s+add\s+hl,sp\s+ld\s+c,\(hl\))", r"\g<1>4\2"),
    (r"(msph_ret0:\s+ld\s+l,)0", r"\g<1>1"),
    # takeback_ply
    (r"(ld\s+a,h\s+or\s+l\s+ret\s+z\s+ld\s+a,\(hl\)\s+ld\s+de,_NETCHESS_PROTO_TAKEBACK_PREFIX\s+cp\s+)'C'", r"\1'X'"),
    (r"(jr\s+nz,tbp_call)", r"jr z,tbp_call"),
    (r"(call\s+_netchess_after_prefix\s+ld\s+a,h\s+or\s+l\s+)ret\s+z", r"\1nop"),
    (r"(call\s+_netchess_mqtt_session_parse_u16_token\s+pop\s+de\s+ld\s+a,h\s+or\s+l\s+)ret\s+z(\s+ld\s+a,\(hl\))", r"\1nop\2"),
    (r"(ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)nz(,tbp_zero)", r"\1z\2"),
    (r"(tbp_zero:\s+ld\s+hl,)0", r"\g<1>1"),
)


def marker_names(text: str, markers: list[int]) -> dict[int, str]:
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


def run_target(label: str, defines: tuple[str, ...], inputs: list[bytes], tmp: Path) -> str:
    native = compile_variant(defines, 1, tmp / "asm")
    reference = compile_variant(defines, 0, tmp / "c")
    asm_vector = build(tmp, f"asm_{label}", native)
    c_vector = build(tmp, f"c_{label}", reference)
    want, _ = run_batches(c_vector, inputs)
    got, _ = run_batches(asm_vector, inputs, want)

    native_cover, native_live, _ = instrument(native, 0)
    ref_cover, ref_live, _ = instrument(reference, 0)
    _, hit_native = run_batches(build(tmp, f"asm_cov_{label}", native_cover), inputs)
    _, hit_ref = run_batches(build(tmp, f"c_cov_{label}", ref_cover), inputs)
    named = marker_names(native_cover, native_live)
    missed = [named[i] for i in native_live if not seen(hit_native, i)]
    assert not missed, (label, "ASM markers missed", missed)
    missed_c = [i for i in ref_live if not seen(hit_ref, i)]
    assert not missed_c, (label, "C markers missed", marker_lines(ref_cover, missed_c))

    caught = 0
    for n, (pattern, repl) in enumerate(MUTANTS):
        hits = re.findall(pattern, native)
        assert len(hits) == 1, (label, "mutant pattern not unique", pattern, len(hits))
        mutated = re.sub(pattern, repl, native, count=1)
        mutant = build(tmp, f"mut{n}_{label}", mutated)
        assert run_batches(mutant, inputs, want, strict=False) is None, (
            label,
            "mutant survived",
            pattern,
        )
        caught += 1

    asm_sz, c_sz = sizes(asm_vector), sizes(c_vector)
    max_depth = [
        max(ARGS - fields(r)["low"] for r, cb in zip(got, inputs) if cb[0] == k)
        for k in range(4)
    ]
    c_depth = [
        max(ARGS - fields(r)["low"] for r, cb in zip(want, inputs) if cb[0] == k)
        for k in range(4)
    ]
    parts = ", ".join(
        f"{name.split('_')[-1]} ASM {a}B/C {c}B (stk {d}/{cd}B)"
        for name, a, c, d, cd in zip(FUNCTIONS, asm_sz, c_sz, max_depth, c_depth)
    )
    return (
        f"[OK] {label} mqtt_proto+takeback_ply: {len(inputs)} cases, "
        f"{len(named)} ASM + {len(ref_live)} C markers, {caught} mutants; {parts}"
    )


def main() -> int:
    inputs = cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_proto_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=len(TARGETS)) as pool:
            jobs = []
            for idx, (label, _nxt, defines) in enumerate(TARGETS):
                tmp = root / str(idx)
                tmp.mkdir()
                jobs.append(pool.submit(run_target, label, defines, inputs, tmp))
            for job in jobs:
                print(job.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
