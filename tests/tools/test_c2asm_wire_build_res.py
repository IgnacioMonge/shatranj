#!/usr/bin/env python3
"""Compare the session wire/identity string builders' C and ASM.

spectrum_net_mqtt_presence_payload() and spectrum_net_mqtt_setup_payload()
(src/spectrum/session/mqtt_wire.c, MQTT_WIRE_BUILD_ASM) and
netchesszx_session_configure(), netchesszx_session_direct_role_line() and
netchesszx_session_start_text() (src/spectrum/session/identity.c,
SESSION_IDENTITY_ASM) are compiled with the production resident flags of
Classic and Next twice: as the hand-written ASM and as their C reference
(<GUARD>=0). Each version runs under its own harness with the same cases.

Every callee (spectrum_append_u16, spectrum_append_text and
spectrum_net_payload_scratch) is the production kernel, or a scripted
buffer for the scratch, behind a wrapper that logs, in call order, the SP it
was called with and its two argument words, then scrambles AF, BC and DE.
The identity variables, the stack arguments and a low-RAM window that holds
the fixed presence buffer, the output buffers and the prefix are random per
case. A case passes when both versions return the same HL (functions that
return a pointer), leave the same bytes in the window, the stack arguments
and the variables, make the same calls with the same arguments (the module
"HOST" literal compared by identity, not address), keep SP, IX and IY, and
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

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import COVER_SIZE, instrument, marker_lines, seen
from test_c2asm_session_presence_res import helpers
from test_spectrum_asm_vectors import ROOT

SOURCES = (
    (
        "src/spectrum/session/mqtt_wire.c",
        "MQTT_WIRE_BUILD_ASM",
        ("spectrum_net_mqtt_setup_payload", "spectrum_net_mqtt_presence_payload"),
    ),
    (
        "src/spectrum/session/identity.c",
        "SESSION_IDENTITY_ASM",
        (
            "netchesszx_session_configure",
            "netchesszx_session_direct_role_line",
            "netchesszx_session_start_text",
        ),
    ),
)
FUNCTIONS = (
    "spectrum_net_mqtt_presence_payload",
    "spectrum_net_mqtt_setup_payload",
    "netchesszx_session_configure",
    "netchesszx_session_direct_role_line",
    "netchesszx_session_start_text",
)
PRESENCE, SETUP, CONFIGURE, ROLE_LINE, START = range(5)
INNER_ENTRIES = ("spectrum_net_mqtt_presence_payload", "netchesszx_session_start_text")
RETURNS_HL = (PRESENCE, ROLE_LINE, START)

AREA = 0x5F00  # low-RAM window around the fixed presence buffer
AREA_SIZE = 160
PRESENCE_BUF = 0x5F4C  # NETCHESSZX_LOWRAM_MQTT_PRESENCE_ADDR
ARGS = 0xFEF0
ARGS_SIZE = 6
STACK_LOW = 0xFE00
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A
# role, transport, local colour, host colour, host colour ready, session id
VARS = (
    ("_netchesszx_session_role", 1),
    ("_netchesszx_transport", 1),
    ("_netchesszx_local_color", 1),
    ("_netchesszx_host_color", 1),
    ("_netchesszx_host_color_ready", 1),
    ("_netchesszx_mqtt_session_id", 2),
)
VARS_SIZE = sum(size for _, size in VARS)
MAXCALLS = 3
ENTRY_SIZE = 7  # id, SP, two argument words
LOGS = 1 + MAXCALLS * ENTRY_SIZE
CASE = 1 + 1 + 2 + 2 + VARS_SIZE + ARGS_SIZE + AREA_SIZE
RECORD = 2 + AREA_SIZE + ARGS_SIZE + VARS_SIZE + 8 + LOGS
BATCH = 60
HOST_TOKEN = 0xFFFF  # the module "HOST" literal in a call log

GAME_START = b"GAME START"
START_PREFIX = b"GAME START WHITE="
HELLO_GUEST = b"HELLO DIRECT GUEST"


def kernels() -> str:
    """The production callees, renamed behind the logging wrappers."""
    text = (ROOT / "asm/spectrum/text.asm").read_text(encoding="ascii")
    body = text[text.index("; uint8_t spectrum_streq") :]
    body = body.replace("_spectrum_append_text:", "k_append_text:")
    body = body.replace("_spectrum_append_u16:", "k_append_u16:")
    body = body.replace("_spectrum_streq:", "k_streq:")
    shrink = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    # session_reply_copyz (append_text) and netchesszx_load_stack_args2 (ASM).
    body += shrink[
        shrink.index("session_reply_copyz:") : shrink.index("; DIRECT assembles")
    ]
    return body + "\n"


def strings() -> str:
    def defm(label: str, text: bytes) -> str:
        return f'{label}:\n    defm "{text.decode("ascii")}"\n    defb 0\n'

    return (
        defm("_NETCHESS_PROTO_GAME_START", GAME_START)
        + defm("_netchess_direct_start_prefix", START_PREFIX)
        + defm("_netchess_direct_hello_guest", HELLO_GUEST)
    )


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
    ld de,entry_hl
    ldi
    ldi
    ld de,scratch_val
    ldi
    ldi
    ld de,vars
    ld bc,{VARS_SIZE}
    ldir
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
    add a,a
    ld hl,(entry_hl)
entry_call:
    call 0
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld (ret_hl),hl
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
    ld hl,ret_hl
    ldi
    ldi
    ld hl,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld hl,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld hl,vars
    ld bc,{VARS_SIZE}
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

; Wrappers: log the call, run the kernel as if called directly, then
; scramble AF, BC and DE (every callee returns HL).
_spectrum_append_text:
    ld a,1
    ld hl,k_append_text
    jr w_args2
_spectrum_append_u16:
    ld a,2
    ld hl,k_append_u16
w_args2:
    ld (w_kernel),hl
    ld b,4
    jr w_log
_spectrum_net_payload_scratch:
    ld a,3
    ld hl,k_scratch
    ld (w_kernel),hl
    ld b,0
w_log:
    ld c,a
    ld hl,ncalls
    ld a,(hl)
    cp {MAXCALLS}
    ld a,0xe7
    jp nc,fail
    inc (hl)
    ld de,(log_ptr)
    ld a,c
    ld (de),a
    inc de
    ld hl,0
    add hl,sp
    ld a,l
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    inc de
    inc hl
    inc hl
    ld a,b
    or a
    jr z,w_logged
w_copy:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    djnz w_copy
w_logged:
    ld hl,(log_ptr)
    ld bc,{ENTRY_SIZE}
    add hl,bc
    ld (log_ptr),hl
    pop hl
    ld (w_ret),hl
    call w_tramp
    ld (w_hl),hl
    ld hl,(w_ret)
    push hl
    ld hl,(w_hl)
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
k_scratch:
    ld hl,(scratch_val)
    ret

entry_table:
    defw _spectrum_net_mqtt_presence_payload
    defw _spectrum_net_mqtt_setup_payload
    defw _netchesszx_session_configure
    defw _netchesszx_session_direct_role_line
    defw _netchesszx_session_start_text
vars:
_netchesszx_session_role: defb 0
_netchesszx_transport: defb 0
_netchesszx_local_color: defb 0
_netchesszx_host_color: defb 0
_netchesszx_host_color_ready: defb 0
_netchesszx_mqtt_session_id: defw 0
case_ptr: defw 0
result_ptr: defw 0
harness_sp: defw 0
log_ptr: defw 0
entry_hl: defw 0
scratch_val: defw 0
w_kernel: defw 0
w_ret: defw 0
w_hl: defw 0
case_left: defb 0
case_count: defb 0
kind: defb 0
scr: defb 0
ret_hl: defw 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_start:
ncalls: defb 0
log_buf: defs {MAXCALLS * ENTRY_SIZE}
test_result: defb 255
cover: defs {COVER_SIZE}
case_data: defs {BATCH * CASE}
result_data: defs {BATCH * RECORD}
"""


def clean(part: str) -> str:
    """Drop linker directives and the module variables SDCC emits after the
    last body; the harness owns the variables."""
    out, skip = [], False
    for line in part.splitlines():
        words = line.split()
        head = words[0].upper() if words else ""
        if head == "SECTION":
            skip = words[1] in ("data_compiler", "bss_compiler")
            continue
        if skip or head in ("EXTERN", "GLOBAL", "PUBLIC"):
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    parts = []
    for source, guard, names in SOURCES:
        body = compile_functions(source, names, (*defines, f"-D{guard}={native}"), tmp)
        module = (tmp / (Path(source).stem + ".asm")).read_text(encoding="utf-8")
        if native:
            assert "mw_side:" in body or "il_line:" in body, "no ASM path"
        else:
            assert "mw_side:" not in body and "il_line:" not in body
        buffer = re.search(r"^defc\s+_mqtt_presence_buf\s*=\s*(\w+)", module, re.M)
        if native and "mqtt_wire" in source:
            assert buffer and int(buffer.group(1), 0) == PRESENCE_BUF, buffer
            parts.append(f"defc _mqtt_presence_buf = {buffer.group(1)}\n")
        # The ASM enters presence_payload and start_text inside the naked
        # body before them; every other function is a part of its own.
        top = [n for n in names if not (native and n in INNER_ENTRIES)]
        for index, name in enumerate(top):
            part = f"_{name}:\n" + body.split(f"_{name}:\n", 1)[1]
            if index + 1 < len(top):
                part = part.split(f"_{top[index + 1]}:\n", 1)[0]
            # DEFB keeps instrument() from marking the end label.
            parts.append(clean(part) + f"{name}_end:\n    defb 0\n")
    return "".join(parts)


def build(tmp: Path, name: str, bodies: str) -> Vector:
    vector = Vector(
        tmp,
        name,
        HARNESS + strings() + kernels() + bodies + helpers(),
        ["__SDCC_IX"],
    )
    assert 0x8000 + len(vector.original) <= STACK_LOW, "vector overlaps its stack"
    return vector


# --- Cases -----------------------------------------------------------------

ODD = (0, 1, 2, 3, 0x7F, 0x80, 0xFE, 0xFF)
SIDS = (0, 1, 9, 10, 99, 100, 999, 1000, 9999, 10000, 32767, 32768, 65535)


def odd_or_random(rng: random.Random) -> int:
    return rng.choice(ODD) if rng.random() < 0.7 else rng.randrange(256)


def sid(rng: random.Random) -> int:
    return rng.choice(SIDS) if rng.random() < 0.6 else rng.randrange(65536)


def variables(
    rng: random.Random,
    role: int | None = None,
    transport: int | None = None,
    local: int | None = None,
    session: int | None = None,
) -> bytes:
    values = [
        odd_or_random(rng) if role is None else role,
        odd_or_random(rng) if transport is None else transport,
        odd_or_random(rng) if local is None else local,
        odd_or_random(rng),
        odd_or_random(rng),
    ]
    return bytes(values) + struct.pack("<H", sid(rng) if session is None else session)


def case(
    kind: int,
    rng: random.Random,
    hl: int,
    scratch: int,
    vars_bytes: bytes,
    args: bytes = b"",
    area: bytes = b"",
    at: int = 0,
) -> bytes:
    window = bytearray(rng.randrange(256) for _ in range(AREA_SIZE))
    window[at : at + len(area)] = area
    pad = bytes(rng.randrange(256) for _ in range(ARGS_SIZE - len(args)))
    return (
        bytes((kind, rng.randrange(256)))
        + struct.pack("<HH", hl, scratch)
        + vars_bytes
        + args
        + pad
        + bytes(window)
    )


def presence_cases(rng: random.Random) -> list[bytes]:
    out = []
    for route in range(256):  # every route, H random
        hl = rng.randrange(256) << 8 | route
        out.append(case(PRESENCE, rng, hl, rng.randrange(65536), variables(rng)))
    for route in (0, 1, 2, 4, 5, 6, 0x45, 0x85, 0xFF):
        for local in (0, 1, 2, 0x80, 0xFF):
            for session in SIDS:
                hl = rng.randrange(256) << 8 | route
                out.append(
                    case(
                        PRESENCE,
                        rng,
                        hl,
                        rng.randrange(65536),
                        variables(rng, local=local, session=session),
                    )
                )
    while len(out) < 1200:
        route = rng.choice((0, 2, 5, rng.randrange(256)))
        out.append(
            case(
                PRESENCE,
                rng,
                rng.randrange(256) << 8 | route,
                rng.randrange(65536),
                variables(rng),
            )
        )
    return out


def setup_cases(rng: random.Random) -> list[bytes]:
    out = []
    edges = (0, 1, AREA_SIZE - 10, PRESENCE_BUF - AREA, PRESENCE_BUF - AREA + 2)
    for role in (0, 1, 2, 0x80, 0xFF):
        for local in (0, 1, 2, 0x80, 0xFF):
            for session in SIDS:
                at = (
                    rng.choice(edges)
                    if rng.random() < 0.5
                    else rng.randrange(AREA_SIZE - 9)
                )
                out.append(
                    case(
                        SETUP,
                        rng,
                        AREA + at,
                        rng.randrange(65536),
                        variables(rng, role=role, local=local, session=session),
                    )
                )
    while len(out) < 1200:
        at = rng.randrange(AREA_SIZE - 9)
        out.append(case(SETUP, rng, AREA + at, rng.randrange(65536), variables(rng)))
    return out


def configure_cases(rng: random.Random) -> list[bytes]:
    out = []
    values = (0, 1, 2, 0x7F, 0x80, 0xFF)
    for role in values:
        for transport in values:
            for host in values:
                args = bytes((role, transport, host))
                out.append(
                    case(
                        CONFIGURE,
                        rng,
                        rng.randrange(65536),
                        rng.randrange(65536),
                        variables(rng),
                        args,
                    )
                )
    while len(out) < 1200:
        args = bytes(odd_or_random(rng) for _ in range(3))
        out.append(
            case(
                CONFIGURE,
                rng,
                rng.randrange(65536),
                rng.randrange(65536),
                variables(rng),
                args,
            )
        )
    return out


PREFIX_BASE = 96  # prefixes live at AREA+96.., output buffers below them


def prefix(rng: random.Random, size: int) -> bytes:
    return bytes(rng.randrange(1, 256) for _ in range(size))


def role_case(rng: random.Random, text: bytes, flag: int) -> bytes:
    at = PREFIX_BASE + rng.randrange(0, AREA_SIZE - PREFIX_BASE - len(text))
    room = PREFIX_BASE - (len(text) + 6)  # buffer + "GUEST" + NUL below
    buf = rng.choice((0, room, rng.randrange(room + 1)))
    args = struct.pack("<HB", AREA + at, flag)
    return case(
        ROLE_LINE,
        rng,
        rng.randrange(65536),
        AREA + buf,
        variables(rng),
        args,
        text + b"\0",
        at,
    )


def role_cases(rng: random.Random) -> list[bytes]:
    out = []
    sizes = (0, 1, 2, 16, 17, 24, 40, 63)
    for size in sizes:
        for flag in (0, 1, 2, 0x80, 0xFF):
            for _ in range(4):
                text = prefix(rng, size)
                if size == 17:
                    text = START_PREFIX
                out.append(role_case(rng, text, flag))
    while len(out) < 1200:
        size = rng.randrange(64)
        out.append(role_case(rng, prefix(rng, size), odd_or_random(rng)))
    return out


def start_cases(rng: random.Random) -> list[bytes]:
    out = []
    for transport in (0, 1, 2, 0x80, 0xFF):
        for local in (0, 1, 2, 0x80, 0xFF):
            for _ in range(12):
                buf = rng.randrange(AREA_SIZE - len(START_PREFIX) - 6)
                out.append(
                    case(
                        START,
                        rng,
                        rng.randrange(65536),
                        AREA + buf,
                        variables(rng, transport=transport, local=local),
                    )
                )
    while len(out) < 1200:
        buf = rng.randrange(AREA_SIZE - len(START_PREFIX) - 6)
        out.append(case(START, rng, rng.randrange(65536), AREA + buf, variables(rng)))
    return out


def cases() -> list[bytes]:
    rng = random.Random(0x5E55)
    out = (
        presence_cases(rng)
        + setup_cases(rng)
        + configure_cases(rng)
        + role_cases(rng)
        + start_cases(rng)
    )
    rng.shuffle(out)
    return out


# --- Runs --------------------------------------------------------------------


def literal(vector: Vector) -> int:
    """Address of the module "HOST" literal (C: ___str_0, ASM: il_host)."""
    for label in ("il_host", "___str_0"):
        try:
            return vector.address(label)
        except (AssertionError, KeyError, ValueError):
            continue
    raise AssertionError("no HOST literal")


def fields(record: bytes, host: int) -> dict:
    at = 2 + AREA_SIZE + ARGS_SIZE + VARS_SIZE
    words = struct.unpack_from("<HHHH", record, at)
    ncalls = record[at + 8]
    calls = []
    for i in range(ncalls):
        cid, sp, w1, w2 = struct.unpack_from("<BHHH", record, at + 9 + ENTRY_SIZE * i)
        calls.append(
            (
                cid,
                sp,
                HOST_TOKEN if w1 == host else w1,
                HOST_TOKEN if w2 == host else w2,
            )
        )
    return {
        "ret": struct.unpack_from("<H", record, 0)[0],
        "area": record[2 : 2 + AREA_SIZE],
        "args": record[2 + AREA_SIZE : 2 + AREA_SIZE + ARGS_SIZE],
        "vars": record[2 + AREA_SIZE + ARGS_SIZE : at],
        "abi": words[:3],
        "low": words[3],
        "calls": calls,
    }


def check(asm: dict, c: dict, kind: int) -> str | None:
    """None when the ASM record is acceptable against the C one."""
    if kind in RETURNS_HL and asm["ret"] != c["ret"]:
        return "ret"
    for key in ("area", "args", "vars"):
        if asm[key] != c[key]:
            return key
    if asm["abi"] != (ABI_SP, ABI_IX, ABI_IY) or c["abi"] != (ABI_SP, ABI_IX, ABI_IY):
        return "abi"
    if len(asm["calls"]) != len(c["calls"]):
        return "call count"
    for i, (a, r) in enumerate(zip(asm["calls"], c["calls"])):
        if (a[0], a[2], a[3]) != (r[0], r[2], r[3]):
            return f"call {i}"
        if a[1] < r[1]:
            return f"call {i} deeper"
    if asm["low"] < c["low"]:
        return "stack deeper"
    return None


def run_batches(vector: Vector, inputs: list[bytes], want=None, strict: bool = True):
    """Every decoded record and the OR of the cover buffer. Against want (the
    C records), a mismatch raises (strict) or returns None at once."""
    host = literal(vector)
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
        got = [
            fields(data[i * RECORD : (i + 1) * RECORD], host) for i in range(len(batch))
        ]
        if want is not None:
            for record, expected, case_bytes in zip(got, want[start:], batch):
                problem = check(record, expected, case_bytes[0])
                if problem is not None:
                    if strict:
                        raise AssertionError(
                            (problem, case_bytes.hex(), record, expected)
                        )
                    return None
        records += got
        for i, value in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= value
    return records, cover


# (pattern, replacement) on the ASM text; each must match once and fail.
MUTANTS = (
    # setup_payload
    (r"(ld\s+a,\(_netchesszx_session_role\)\s+)ld\s+c,a", r"\1ld c,0x15"),
    (r"(ld\s+c,a\s+)or\s+a(\s+ld\s+a,'J')", r"\1and 0x7f\2"),
    (r"ld\s+a,'J'", "ld a,'K'"),
    (r"jr\s+nz,mw_join", "jr z,mw_join"),
    (r"ld\s+a,'H'", "ld a,'G'"),
    (r"(ld\s+a,'H'\s+)jr\s+mw_side", r"\1jr mw_join"),
    # presence_payload
    (r"(ld\s+a,l\s+ld\s+hl,)_mqtt_presence_buf", r"\1_mqtt_presence_buf+1"),
    (r"(ld\s+hl,_mqtt_presence_buf\s+)ld\s+c,0", r"\1ld c,1"),
    (r"(ld\s+c,0\s+)cp\s+5", r"\1cp 4"),
    (r"jr\s+nz,mw_route", "jr z,mw_route"),
    (r"ld\s+c,0x15", "ld c,0x14"),
    (r"(mw_route:\s+)or\s+a", r"\1and 0x7f"),
    (r"ld\s+a,'O'", "ld a,'P'"),
    (r"jr\s+z,mw_side", "jr nz,mw_side"),
    (r"ld\s+a,'F'", "ld a,'G'"),
    # shared tail
    (r"(mw_side:\s+ld\s+\(hl\),a\s+inc\s+hl\s+ld\s+\(hl\),)' '", r"\1'!'"),
    (r"(mw_side:\s+ld\s+\(hl\),a\s+)inc\s+hl", r"\1nop"),
    (
        r"(ld\s+\(hl\),' '\s+)inc\s+hl(\s+ld\s+a,\(_netchesszx_local_color\))",
        r"\1nop\2",
    ),
    (r"(ld\s+a,\(_netchesszx_local_color\)\s+)or\s+a(\s+ld\s+a,'W')", r"\1and 0x7f\2"),
    (r"ld\s+a,'W'", "ld a,'V'"),
    (r"jr\s+z,mw_white", "jr nz,mw_white"),
    (r"ld\s+a,'B'", "ld a,'C'"),
    (r"(mw_white:\s+)xor\s+c", r"\1or c"),
    (r"(mw_join:\s+ld\s+\(hl\),a\s+)inc\s+hl", r"\1nop"),
    (r"(mw_join:\s+ld\s+\(hl\),a\s+inc\s+hl\s+ld\s+\(hl\),)' '", r"\1'!'"),
    (r"(ld\s+\(hl\),' '\s+)inc\s+hl(\s+ld\s+de,)", r"\1nop\2"),
    (
        r"ld\s+de,\(_netchesszx_mqtt_session_id\)",
        "ld de,(_netchesszx_mqtt_session_id+1)",
    ),
    (r"push\s+de(\s+push\s+hl\s+call\s+_spectrum_append_u16)", r"push hl\1"),
    (
        r"(call\s+_spectrum_append_u16\s+ld\s+hl,)_mqtt_presence_buf",
        r"\1_mqtt_presence_buf+1",
    ),
    # session_configure
    (r"ld\s+hl,2(\s+add\s+hl,sp)", r"ld hl,3\1"),
    (r"(add\s+hl,sp\s+ld\s+a,\(hl\)\s+)dec\s+a", r"\1nop"),
    (r"jr\s+z,sc_role", "jr nz,sc_role"),
    (r"(jr\s+z,sc_role\s+ld\s+\(hl\),)0", r"\g<1>2"),
    (r"(sc_role:\s+ld\s+a,\(hl\)\s+)ld\s+\(_netchesszx_session_role\),a", r"\1nop"),
    (r"(ld\s+\(_netchesszx_session_role\),a\s+)ld\s+c,a", r"\1ld c,0"),
    (r"(ld\s+c,a\s+inc\s+hl\s+ld\s+a,\(hl\)\s+)or\s+a", r"\1and 0x7f"),
    (r"jr\s+z,sc_transport", "jr nz,sc_transport"),
    (r"(jr\s+z,sc_transport\s+ld\s+\(hl\),)1", r"\g<1>2"),
    (r"(sc_transport:\s+ld\s+a,\(hl\)\s+)ld\s+\(_netchesszx_transport\),a", r"\1nop"),
    (r"(ld\s+\(_netchesszx_transport\),a\s+)inc\s+hl", r"\1nop"),
    (
        r"(ld\s+\(_netchesszx_transport\),a\s+inc\s+hl\s+ld\s+a,\(hl\)\s+)dec\s+a",
        r"\1nop",
    ),
    (r"jr\s+z,sc_host", "jr nz,sc_host"),
    (r"(jr\s+z,sc_host\s+ld\s+\(hl\),)0", r"\g<1>1"),
    (r"(sc_host:\s+ld\s+a,\(hl\)\s+)ld\s+\(_netchesszx_host_color\),a", r"\1nop"),
    (r"(ld\s+\(_netchesszx_host_color\),a\s+)xor\s+c", r"\1or c"),
    (r"ld\s+\(_netchesszx_local_color\),a", "nop"),
    (r"(ld\s+a,)1(\s+ld\s+\(_netchesszx_host_color_ready\),a)", r"\g<1>2\2"),
    # direct_role_line and start_text
    (r"ld\s+a,c(\s+sub\s+1)", r"ld a,b\1"),
    (r"(ld\s+a,c\s+)sub\s+1", r"\1sub 2"),
    (r"(sub\s+1\s+)sbc\s+a,a", r"\1and a"),
    (r"jr\s+il_line", "nop"),
    (r"(ld\s+a,\(_netchesszx_transport\)\s+)dec\s+a", r"\1and 1"),
    (r"ld\s+hl,_NETCHESS_PROTO_GAME_START", "ld hl,_NETCHESS_PROTO_GAME_START+1"),
    (r"ret\s+z", "ret nz"),
    (r"ld\s+de,_netchess_direct_start_prefix", "ld de,_netchess_direct_start_prefix+1"),
    (r"(ld\s+a,\(_netchesszx_local_color\)\s+)or\s+a(\s+il_line:)", r"\1cp 1\2"),
    (r"ld\s+bc,il_host", "ld bc,il_host+1"),
    (r"jr\s+z,il_owner", "jr nz,il_owner"),
    (
        r"ld\s+bc,_netchess_direct_hello_guest\+13",
        "ld bc,_netchess_direct_hello_guest+12",
    ),
    (r"(il_owner:\s+push\s+bc\s+)push\s+de", r"\1push hl"),
    (r"(call\s+_spectrum_net_payload_scratch\s+)pop\s+de", r"\1pop bc"),
    # Stack-balanced flag mutants: a dropped push/pop sends ret into data.
    (r"push\s+af(\s+push\s+de\s+call)", r"push bc\1"),
    (r"(pop\s+de\s+)pop\s+af", r"\1pop bc"),
    (r"(pop\s+af\s+)push\s+hl(\s+ld\s+bc,il_host)", r"\1push de\2"),
    (r"(push\s+bc\s+push\s+de\s+)push\s+hl", r"\1push de"),
    (r"(call\s+_spectrum_append_text\s+)push\s+hl", r"\1inc hl\n    push hl"),
    (r"(push\s+hl\s+call\s+_spectrum_append_text\s+)pop\s+hl", r"\1pop de"),
    (r'defm\s+"HOST"', 'defm "HOSU"'),
    (r'(defm\s+"HOST"\s+defb\s+)0', r"\g<1>0x20"),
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


def span(vector: Vector, start: str, end: str) -> int:
    return vector.address(end) - vector.address(start)


def size_report(asm: Vector, c: Vector) -> str:
    wire_asm = span(
        asm, "_spectrum_net_mqtt_setup_payload", "spectrum_net_mqtt_setup_payload_end"
    )
    wire_c = [
        span(c, f"_{n}", f"{n}_end")
        for n in (
            "spectrum_net_mqtt_presence_payload",
            "spectrum_net_mqtt_setup_payload",
        )
    ]
    conf_asm = span(
        asm, "_netchesszx_session_configure", "netchesszx_session_configure_end"
    )
    conf_c = span(
        c, "_netchesszx_session_configure", "netchesszx_session_configure_end"
    )
    role_asm = span(
        asm,
        "_netchesszx_session_direct_role_line",
        "netchesszx_session_direct_role_line_end",
    )
    role_c = [
        span(c, f"_{n}", f"{n}_end")
        for n in (
            "netchesszx_session_direct_role_line",
            "netchesszx_session_start_text",
        )
    ]
    return (
        f"presence+setup ASM {wire_asm} B (setup entry "
        f"{span(asm, '_spectrum_net_mqtt_setup_payload', '_spectrum_net_mqtt_presence_payload')},"
        f" presence entry {span(asm, '_spectrum_net_mqtt_presence_payload', 'mw_side')},"
        f" shared {span(asm, 'mw_side', 'spectrum_net_mqtt_setup_payload_end')}),"
        f" C {sum(wire_c)} B (presence {wire_c[0]}, setup {wire_c[1]}); "
        f"configure ASM {conf_asm} B, C {conf_c} B; "
        f"role_line+start_text ASM {role_asm} B (role_line entry "
        f"{span(asm, '_netchesszx_session_direct_role_line', '_netchesszx_session_start_text')},"
        f" start_text entry {span(asm, '_netchesszx_session_start_text', 'il_line')},"
        f" shared with HOST {span(asm, 'il_line', 'netchesszx_session_direct_role_line_end')}),"
        f" C {sum(role_c)} B (role_line with HOST {role_c[0]}, start_text {role_c[1]})"
    )


def run_target(
    label: str, defines: tuple[str, ...], inputs: list[bytes], tmp: Path
) -> str:
    native = compile_variant(defines, 1, tmp / "asm")
    reference = compile_variant(defines, 0, tmp / "c")
    asm_vector = build(tmp, f"asm_{label}", native)
    c_vector = build(tmp, f"c_{label}", reference)
    want, _ = run_batches(c_vector, inputs)
    run_batches(asm_vector, inputs, want)

    # Every return/call-count outcome, and every ASM and C branch.
    kinds = {(case_bytes[0], len(r["calls"])) for case_bytes, r in zip(inputs, want)}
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

    counts = [sum(1 for c in inputs if c[0] == kind) for kind in range(len(FUNCTIONS))]
    per = ", ".join(
        f"{name} {count}"
        for name, count in zip(
            ("presence", "setup", "configure", "role_line", "start_text"), counts
        )
    )
    return (
        f"[OK] {label} wire/identity builders: ASM = C on {len(inputs)} cases "
        f"({per}; {len(kinds)} kind/call-count outcomes), stack no deeper, "
        f"{len(named)} named ASM branches and {len(reference_live)} C markers "
        f"reached, {caught} mutants caught; {size_report(asm_vector, c_vector)}"
    )


def main() -> int:
    inputs = cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_wire_build_") as name:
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
