#!/usr/bin/env python3
"""Compare the session event classifier's C and ASM (src/spectrum/session/event.c,
SESSION_EVENT_ASM).

netchesszx_session_event_ignores_retained() (Classic and Next) and, on
Classic, the head of netchesszx_session_classify_event() are compiled with
the production resident flags twice: as the hand-written ASM and as their C
reference (SESSION_EVENT_ASM=0). Each version runs under its own harness with
the same cases.

The classifier's callees (netchess_text_is, netchess_after_prefix,
netchess_proto_parse_ply_tail, netchesszx_session_classify_game_payload and
netchesszx_session_mqtt_classify) are stubs that log, in call order, their
arguments and the SP they were entered with, return the case's scripted HL
and scramble BC, DE and the flags. The caller-cleaned stubs also overwrite
their argument slots (the callee owns them), and parse_ply_tail checks that
its ply buffer sits in the caller's frame, above its arguments and below the
classifier's return address, then fills its 6 bytes. A case passes when both
versions return the same L, make the same calls with the same arguments,
leave the same stack arguments, keep SP, IX and IY, and the ASM reaches no
deeper into the stack than the C, at every call and over the whole run (0xA5
sentinels).

A second pass runs every case with a marker after each label and conditional
branch of both versions; every marker must be reached. Seeded mutants of the
ASM must fail; a mutant that does not assemble aborts.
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

SOURCE = "src/spectrum/session/event.c"
IGNORES = "netchesszx_session_event_ignores_retained"
CLASSIFY = "netchesszx_session_classify_event"
KIND_CLASSIFY, KIND_IGNORES = 0, 1

ARGS = 0xFEF0  # the stack arguments; the entry return address sits below
ARGS_SIZE = 5
STACK_LOW = 0xFE00
MAXCALLS = 8
LOG_ENTRY = 9  # id, entry SP, six argument bytes
LOGS = 1 + MAXCALLS * LOG_ENTRY
CASE = 2 + ARGS_SIZE + 2 * MAXCALLS
RECORD = 1 + ARGS_SIZE + 8 + LOGS
BATCH = 200
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A
# Fixed token addresses: the stubs log them, nothing reads them.
TOKENS = {
    "_NETCHESS_PROTO_ACK_PING": 0xFC10,
    "_NETCHESS_PROTO_CHAT_PREFIX": 0xFC20,
    "_NETCHESS_PROTO_MOVE_PREFIX": 0xFC30,
    "_NETCHESS_PROTO_ACK_PREFIX": 0xFC40,
}
TOKEN_EQUS = "".join(f"{name} EQU 0x{addr:04x}\n" for name, addr in TOKENS.items())
TEXT_IS, AFTER_PREFIX, PLY_TAIL, GAME_PAYLOAD, MQTT_CLASSIFY = range(1, 6)

HARNESS = f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
ARGS EQU 0x{ARGS:04x}
{TOKEN_EQUS}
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
    ld de,cur
    ld bc,{CASE}
    ldir
    ld (case_ptr),hl
    ld hl,cur_args
    ld de,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld hl,log_start
    ld de,log_start+1
    ld bc,{LOGS - 1}
    ld (hl),0
    ldir
    ld hl,log_buf
    ld (log_ptr),hl
    ld hl,cur_script
    ld (script_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld (harness_sp),sp
    ld sp,ARGS
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld a,(cur_scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    ld a,(cur_kind)
    or a
    ld a,b
    jr nz,run_ignores
    call _{CLASSIFY}
    jr ran
run_ignores:
    call _{IGNORES}
ran:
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
    ld hl,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld hl,end_sp
    ld bc,8
    ldir
    ld hl,log_start
    ld bc,{LOGS}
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

; A = stub id. Log the id and the SP the stub was entered with; return
; HL = its first stack argument, DE = the entry's argument bytes.
st_head:
    ld hl,ncalls
    inc (hl)
    ld c,a
    ld a,(hl)
    cp {MAXCALLS + 1}
    ld a,0xe7
    jp nc,fail
    ld hl,2
    add hl,sp
    ld (st_sp),hl
    ld de,(log_ptr)
    ld a,c
    ld (de),a
    inc de
    ld a,l
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    inc de
    push de
    ld hl,(log_ptr)
    ld bc,{LOG_ENTRY}
    add hl,bc
    ld (log_ptr),hl
    ld hl,(st_sp)
    inc hl
    inc hl
    pop de
    ret

; HL = the next scripted result.
st_result:
    ld hl,(script_ptr)
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (script_ptr),hl
    ex de,hl
    ret

; B = argument bytes the callee owns: overwrite them.
st_clobber:
    ld hl,(st_sp)
    inc hl
    inc hl
    ld a,(scr)
st_clobber_loop:
    ld (hl),a
    inc hl
    djnz st_clobber_loop
    ret

; Keep HL; scramble BC, DE and the flags.
st_scramble:
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,0x4b
    ld (scr),a
    ret

; text_is and after_prefix are __z88dk_callee: they pop (text, token).
_netchess_text_is:
    ld a,{TEXT_IS}
    jr st_callee
_netchess_after_prefix:
    ld a,{AFTER_PREFIX}
st_callee:
    call st_head
    ld bc,4
    ldir
    call st_result
    pop bc
    pop de
    pop de
    push bc
    jp st_scramble

; parse_ply_tail(tail, ply, ply_cap, text, text_cap): ply is checked, not
; logged.
_netchess_proto_parse_ply_tail:
    ld a,{PLY_TAIL}
    call st_head
    ldi
    ldi
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    push bc
    ldi
    ldi
    ldi
    ldi
    pop de
    ld hl,(st_sp)
    ld bc,10
    add hl,bc
    ex de,hl
    or a
    sbc hl,de
    ld a,0xe8
    jp c,fail
    add hl,de
    ld bc,6
    add hl,bc
    ld de,ARGS-1
    or a
    sbc hl,de
    ld a,0xe9
    jp nc,fail
    add hl,de
    ld b,6
st_ply_fill:
    dec hl
    ld (hl),0x5a
    djnz st_ply_fill
    ld b,8
    call st_clobber
    call st_result
    jp st_scramble

_netchesszx_session_classify_game_payload:
    ld a,{GAME_PAYLOAD}
    call st_head
    ldi
    ldi
    ld b,2
    call st_clobber
    call st_result
    jp st_scramble

; mqtt_classify(payload, retained, is_host)
_netchesszx_session_mqtt_classify:
    ld a,{MQTT_CLASSIFY}
    call st_head
    ld bc,4
    ldir
    ld b,4
    call st_clobber
    call st_result
    jp st_scramble

case_ptr: defw 0
result_ptr: defw 0
harness_sp: defw 0
log_ptr: defw 0
script_ptr: defw 0
st_sp: defw 0
case_left: defb 0
case_count: defb 0
scr: defb 0
ret_val: defb 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_start:
ncalls: defb 0
log_buf: defs {MAXCALLS * LOG_ENTRY}
cur:
cur_kind: defb 0
cur_scr: defb 0
cur_args: defs {ARGS_SIZE}
cur_script: defs {2 * MAXCALLS}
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


def names_for(next_target: bool) -> tuple[str, ...]:
    return (IGNORES,) if next_target else (IGNORES, CLASSIFY)


def compile_variant(
    defines: tuple[str, ...], next_target: bool, native: int, tmp: Path
) -> str:
    tmp.mkdir()
    names = names_for(next_target)
    body = compile_functions(
        SOURCE, names, (*defines, f"-DSESSION_EVENT_ASM={native}"), tmp
    )
    assert ("___sdcc_enter_ix" in body) != bool(native), "variant not selected"
    if not next_target:
        assert ("ce_go:" in body) == bool(native), "classifier variant not selected"
    parts = []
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
    if f"_{CLASSIFY}:" not in bodies:  # Next: only ignores_retained runs
        bodies += f"_{CLASSIFY}:\n    ld a,0xea\n    jp fail\n"
    vector = Vector(tmp, name, HARNESS + bodies + helpers(), ["__SDCC_IX"])
    assert 0x8000 + len(vector.original) <= min(TOKENS.values()), "vector overlaps"
    return vector


# --- Cases -------------------------------------------------------------------


def case(rng: random.Random, kind: int, args: bytes, script: list[int]) -> bytes:
    pad = bytes(rng.randrange(256) for _ in range(ARGS_SIZE - len(args)))
    words = [*script, *(rng.randrange(0x10000) for _ in range(MAXCALLS - len(script)))]
    return (
        bytes((kind, rng.randrange(256)))
        + args
        + pad
        + b"".join(struct.pack("<H", w) for w in words)
    )


def ignores_cases(rng: random.Random) -> list[bytes]:
    out = []
    for event in range(256):
        for retained in (0, 1, 0x80, 0xFF, rng.randrange(2, 0x80), rng.randrange(256)):
            out.append(case(rng, KIND_IGNORES, bytes((event, retained)), []))
    return out


def text_miss(rng: random.Random) -> int:
    return rng.choice((0, 0x0100, 0xFF00, rng.randrange(256) << 8))


def text_hit(rng: random.Random) -> int:
    return rng.choice((1, 0x80, 0xFF, rng.randrange(1, 256))) | (
        rng.choice((0, 0, 0xFF, rng.randrange(256))) << 8
    )


def pointer_hit(rng: random.Random) -> int:
    return rng.choice((0x8100, 0x0001, 0x00FF, 0xFF00, rng.randrange(1, 0x10000)))


# Paths of the classifier, by the call that names the event.
PATHS = ("ack_ping", "ping", "chat", "move", "ack", "game", "unknown", "mqtt")


def classify_script(rng: random.Random, path: str) -> tuple[list[int], int]:
    """Scripted results up to the path's last call, and is_mqtt."""
    script = [text_miss(rng), text_miss(rng), 0, 0]
    stop = PATHS.index(path)
    if stop < 4:
        script = script[:stop] + [text_hit(rng) if stop < 2 else pointer_hit(rng)]
        return script, rng.randrange(256)
    script.append(rng.choice((0, pointer_hit(rng))))  # the ACK tail, NULL too
    if path == "ack":
        return script + [text_hit(rng)], rng.randrange(256)
    script.append(text_miss(rng))
    if path == "game":
        return script + [text_hit(rng)], rng.randrange(256)
    script.append(text_miss(rng))
    if path == "unknown":
        return script, 0
    return script + [rng.randrange(0x10000)], rng.choice(
        (1, 0x80, 0xFF, rng.randrange(1, 256))
    )


def classify_cases(rng: random.Random) -> list[bytes]:
    out = []
    for path in PATHS:
        for _ in range(150):
            script, is_mqtt = classify_script(rng, path)
            payload = rng.choice((0x0000, 0xFFFF, 0x8000, rng.randrange(0x10000)))
            args = struct.pack(
                "<HBBB",
                payload,
                is_mqtt,
                rng.choice((0, 1, 0x80, rng.randrange(256))),
                rng.choice((0, 1, 0x80, rng.randrange(256))),
            )
            out.append(case(rng, KIND_CLASSIFY, args, script))
    for _ in range(300):  # unbiased scripts: mostly misses with noise
        script = [
            rng.choice((0, 0, 0, rng.randrange(256) << 8, rng.randrange(0x10000)))
            for _ in range(MAXCALLS)
        ]
        args = bytes(rng.randrange(256) for _ in range(ARGS_SIZE))
        out.append(case(rng, KIND_CLASSIFY, args, script))
    return out


def cases(next_target: bool) -> list[bytes]:
    rng = random.Random(0xE7E5)
    out = ignores_cases(rng) + ([] if next_target else classify_cases(rng))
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
    at = 1 + ARGS_SIZE
    words = struct.unpack_from("<HHHH", record, at)
    ncalls = record[at + 8]
    log = record[at + 9 :]
    calls = [log[LOG_ENTRY * i : LOG_ENTRY * (i + 1)] for i in range(ncalls)]
    return {
        "ret": record[0],
        "args": record[1:at],
        "abi": words[:3],
        "low": words[3],
        "ncalls": ncalls,
        "calls": [(c[0], c[3:]) for c in calls],
        "sp": [struct.unpack_from("<H", c, 1)[0] for c in calls],
    }


def check(asm: bytes, c: bytes, case_bytes: bytes) -> str | None:
    """None when the ASM record is acceptable against the C one."""
    a, r = fields(asm), fields(c)
    for key in ("ret", "args", "ncalls", "calls"):
        if a[key] != r[key]:
            return key
    if a["abi"] != (ABI_SP, ABI_IX, ABI_IY) or r["abi"] != (ABI_SP, ABI_IX, ABI_IY):
        return "abi"
    if r["args"] != case_bytes[2 : 2 + ARGS_SIZE]:
        return "C changed its arguments"
    if a["low"] < r["low"]:
        return "stack deeper"
    for i, (sp_a, sp_c) in enumerate(zip(a["sp"], r["sp"])):
        if sp_a < sp_c:
            return f"call {i} deeper"
    return None


# (function, pattern, replacement) on the ASM text; each must match once and
# fail. The patterns see SDCC's listing: tabs, no trailing comments.
MUTANTS = (
    (IGNORES, r"(pop\s+de\s+push\s+de\s+push\s+bc\s+ld\s+a,)d", r"\1e"),
    (IGNORES, r"(ld\s+a,d\s+or\s+a\s+ld\s+l,a\s+ret\s+)z", r"\1nz"),
    (IGNORES, r"(ld\s+l,)1\b", r"\g<1>2"),
    (IGNORES, r"(sub\s+)2(\s+cp\s+0x1b)", r"\g<1>3\2"),
    (IGNORES, r"(cp\s+)0x1b\b", r"\g<1>0x1a"),
    (IGNORES, r"(sub\s+)0x1c\b", r"\g<1>0x1d"),
    (IGNORES, r"(sub\s+0x1c\s+cp\s+)2", r"\g<1>1"),
    (IGNORES, r"(sub\s+)6(\s+cp\s+2)", r"\g<1>5\2"),
    (IGNORES, r"(sub\s+6\s+cp\s+)2", r"\g<1>3"),
    (IGNORES, r"(sub\s+)0x23\b", r"\g<1>0x22"),
    (IGNORES, r"dec\s+l\b", "nop"),
    (CLASSIFY, r"(ld\s+de,_NETCHESS_PROTO_ACK_PING)(?!\+)", r"\1+1"),
    (CLASSIFY, r"(ld\s+de,_NETCHESS_PROTO_ACK_PING\+)4", r"\g<1>5"),
    (
        CLASSIFY,
        r"(ld\s+de,)_NETCHESS_PROTO_CHAT_PREFIX",
        r"\1_NETCHESS_PROTO_MOVE_PREFIX",
    ),
    (
        CLASSIFY,
        r"(ld\s+de,)_NETCHESS_PROTO_MOVE_PREFIX",
        r"\1_NETCHESS_PROTO_ACK_PREFIX",
    ),
    (
        CLASSIFY,
        r"(ld\s+de,)_NETCHESS_PROTO_ACK_PREFIX",
        r"\1_NETCHESS_PROTO_CHAT_PREFIX",
    ),
    (CLASSIFY, r"(ld\s+a,)l(\s+or\s+a\s+ld\s+l,3\b)", r"\1h\2"),
    (CLASSIFY, r"(ld\s+a,)l(\s+or\s+a\s+ld\s+l,2\b)", r"\1h\2"),
    (CLASSIFY, r"(ld\s+a,)h(\s+or\s+l\s+ld\s+l,0x1b)", r"\1l\2"),
    (CLASSIFY, r"(ld\s+a,h\s+)or\s+l(\s+ld\s+l,0x19)", r"\1or h\2"),
    (CLASSIFY, r"(ld\s+l,)3\b", r"\g<1>2"),
    (CLASSIFY, r"(ld\s+l,)2\b", r"\g<1>3"),
    (CLASSIFY, r"(ld\s+l,)0x1b\b", r"\g<1>0x1a"),
    (CLASSIFY, r"(ld\s+l,)0x19\b", r"\g<1>0x18"),
    (CLASSIFY, r"(ld\s+l,)4\b", r"\g<1>5"),
    (CLASSIFY, r"ex\s+de,hl(\s+ld\s+hl,0)", r"nop\1"),
    (CLASSIFY, r"(ld\s+l,)6\b", r"\g<1>5"),
    (CLASSIFY, r"(push\s+hl\s+push\s+hl\s+)push\s+hl(\s+ld\s+l,6)", r"\1push de\2"),
    (CLASSIFY, r"(ld\s+hl,)4(\s+add\s+hl,sp)", r"\g<1>2\2"),
    (CLASSIFY, r"(push\s+)de(\s+call\s+_netchess_proto_parse_ply_tail)", r"\1hl\2"),
    (CLASSIFY, r"(ld\s+a,)l(\s+ld\s+hl,14)", r"\1h\2"),
    (CLASSIFY, r"(ld\s+hl,)14(\s+add\s+hl,sp)", r"\g<1>12\2"),
    (CLASSIFY, r"(or\s+a\s+ld\s+l,4\s+ret\s+)nz", r"\1z"),
    (
        CLASSIFY,
        r"(push\s+bc\s+)push\s+hl(\s+call\s+_netchesszx_session_classify_game)",
        r"\1push bc\2",
    ),
    (CLASSIFY, r"(classify_game_payload\s+pop\s+bc\s+ld\s+a,)l", r"\1h"),
    (
        CLASSIFY,
        r"(classify_game_payload\s+pop\s+bc\s+ld\s+a,l\s+or\s+a\s+ret\s+)nz",
        r"\1z",
    ),
    # The COPT folds "ld hl,2 ... ld d,(hl)" into this call and a comment.
    (CLASSIFY, r"(_netchesszx_asm_ld_de_sp2(?:\s+;[^\n]*)?\s+)inc\s+hl", r"\1nop"),
    (CLASSIFY, r"(ld\s+c,\(hl\)\s+)inc\s+hl(\s+ld\s+b,\(hl\))", r"\1nop\2"),
    (CLASSIFY, r"(ld\s+b,\(hl\)\s+or\s+a\s+)ld\s+l,a", r"\1ld l,1"),
    (CLASSIFY, r"(ld\s+b,\(hl\)\s+or\s+a\s+ld\s+l,a\s+ret\s+)z", r"\1nz"),
    (
        CLASSIFY,
        r"push\s+bc(\s+)push\s+de(\s+call\s+_netchesszx_session_mqtt_classify)",
        r"push de\1push bc\2",
    ),
    (CLASSIFY, r"ld\s+bc,_netchess_text_is", "ld bc,_netchess_after_prefix"),
    (CLASSIFY, r"(ld\s+hl,)6(\s+add\s+hl,sp)", r"\g<1>8\2"),
    (CLASSIFY, r"(ce_go:\s+pop\s+hl\s+push\s+)de", r"\1bc"),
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


def sizes(vector: Vector, names: tuple[str, ...]) -> list[int]:
    return [
        vector.address(f"{name}_end") - vector.address(f"_{name}") for name in names
    ]


def run_target(
    label: str, next_target: bool, defines: tuple[str, ...], tmp: Path
) -> str:
    names = names_for(next_target)
    inputs = cases(next_target)
    native = compile_variant(defines, next_target, 1, tmp / "asm")
    reference = compile_variant(defines, next_target, 0, tmp / "c")
    asm_vector = build(tmp, f"asm_{label}", native)
    c_vector = build(tmp, f"c_{label}", reference)
    want, _ = run_batches(c_vector, inputs)
    run_batches(asm_vector, inputs, want)

    # Every outcome of both functions is reached.
    outcomes = {
        (case_bytes[0], fields(r)["ret"], fields(r)["ncalls"])
        for case_bytes, r in zip(inputs, want)
    }
    expected = {(KIND_IGNORES, 0, 0), (KIND_IGNORES, 1, 0)}
    if not next_target:
        expected |= {
            (KIND_CLASSIFY, 3, 1),
            (KIND_CLASSIFY, 2, 2),
            (KIND_CLASSIFY, 0x1B, 3),
            (KIND_CLASSIFY, 0x19, 4),
            (KIND_CLASSIFY, 4, 6),
            (KIND_CLASSIFY, 0, 7),
        }
        assert any(k == KIND_CLASSIFY and n == 8 for k, _, n in outcomes), (
            "no MQTT tail"
        )
        assert any(k == KIND_CLASSIFY and n == 7 and ret for k, ret, n in outcomes), (
            "no game-payload hit"
        )
    assert expected <= outcomes, (label, sorted(expected - outcomes))

    # Every ASM and C branch.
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
    for n, (function, pattern, repl) in enumerate(MUTANTS):
        if function not in names:
            continue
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

    asm_sizes, c_sizes = sizes(asm_vector, names), sizes(c_vector, names)
    counts = {
        IGNORES: sum(1 for c in inputs if c[0] == KIND_IGNORES),
        CLASSIFY: sum(1 for c in inputs if c[0] == KIND_CLASSIFY),
    }
    parts = ", ".join(
        f"{name[len('netchesszx_session_') :]} {counts[name]} cases ASM {a} B, C {c} B"
        for name, a, c in zip(names, asm_sizes, c_sizes)
    )
    return (
        f"[OK] {label} session event: ASM = C on {len(inputs)} cases "
        f"({len(outcomes)} return/call-count outcomes), stack no deeper, "
        f"{len(named)} named ASM branches and {len(reference_live)} C markers "
        f"reached, {caught} mutants caught; {parts}"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_session_event_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=len(TARGETS)) as pool:
            jobs = []
            for index, (label, next_target, defines) in enumerate(TARGETS):
                tmp = root / str(index)
                tmp.mkdir()
                jobs.append(pool.submit(run_target, label, next_target, defines, tmp))
            for job in jobs:
                print(job.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
