#!/usr/bin/env python3
"""Compare the resident network receive dispatch of
src/spectrum/transport/net.c as hand-written Z80 and as its C reference.

NET_RX_ASM: spectrum_net_read_payload() with direct_read_payload() folded in,
reading the transport through net_rx_is_mqtt(). NET_RX_ASM=0:
spectrum_net_read_payload() calling direct_read_payload(). Both are compiled
with the production resident flags of Classic and Next and run under one
harness with the same cases.

Scripted stubs stand for spectrum_net_mqtt_read_payload, the DIRECT queue pop
(netchesszx_asm_direct_pop), the overlay read (spectrum_overlay_exec_cached,
a callee that pops its arguments), and on Next spectrum_uart_error and
direct_rx_resync. Each stub logs, in call order, its id, the overlay context
bytes 0-2 and payload[0] as they are at the call, and its arguments; records
the SP it was called with; may write payload[0]; returns a scripted L or HL;
and scrambles every other register and the flags. A case passes when both
versions return the same HL, leave the same payload, context, payload flags,
DIRECT queue state and stack arguments, make the same calls, keep SP, IX and
IY, and the ASM reaches no deeper into the stack than the C at every call and
over the whole run (0xA5 sentinels).

A second pass runs every case with a marker after each label and each
conditional branch of both versions; every marker must be reached. Seeded
mutants of the ASM must fail; a mutant that does not assemble aborts. The
T-states of the MQTT hand-off, the idle overlay read and a queued line are
printed for both versions, with stubs that return at once.
"""

from __future__ import annotations

import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import COVER_SIZE, instrument, marker_lines, seen
from test_c2asm_session_presence_res import helpers
from test_spectrum_asm_vectors import ROOT, required_tool

SOURCE = "src/spectrum/transport/net.c"
ASM_NAMES = ("net_rx_is_mqtt", "spectrum_net_read_payload")
C_NAMES = ("spectrum_net_read_payload", "direct_read_payload")
CTX = int(
    re.search(
        r"#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR (0x[0-9a-fA-F]+)\b",
        (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8"),
    ).group(1),
    16,
)
PAYLOAD = 4
MAXCALLS = 6
ENTRY = 8  # id, context 0-2, payload[0], three argument bytes
SEED = 20 + PAYLOAD
LOGS = 1 + MAXCALLS * ENTRY + MAXCALLS * 2
RECORD = 26 + LOGS
BATCH = 150
ABI = (0xFF00, 0x1234, 0x5C3A)

HARNESS = f"""
CTX EQU 0x{CTX:04x}
STACK_LOW EQU 0xfe00
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld a,(case_count)
    ld (case_left),a
case_loop:
    ld hl,(case_ptr)
    ld de,seed
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld a,(seed_transport)
    ld (_netchesszx_transport),a
    ld a,(seed_flags)
    ld (_net_payload_flags),a
    ld a,(seed_count)
    ld (_direct_rx_count),a
    ld a,(seed_intruder)
    ld (_direct_intruder_link),a
    ld hl,(seed_ipd)
    ld (_direct_ipd_remaining),hl
    ld hl,seed_payload
    ld de,payload_buf
    ld bc,{PAYLOAD}
    ldir
    ld hl,seed_ctx
    ld de,CTX
    ld bc,3
    ldir
    ld a,(seed_scr)
    ld (scr),a
    ld hl,log_start
    ld de,log_start+1
    ld bc,{LOGS}
    ld (hl),0
    ldir
    ld hl,log_buf
    ld (log_ptr),hl
    ld hl,sp_buf
    ld (sp_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld a,(seed_cap)
    push af
    inc sp
    ld hl,payload_buf
    push hl
    ld ix,0x{ABI[1]:04x}
    ld iy,0x{ABI[2]:04x}
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    add a,a
    call _spectrum_net_read_payload
    ld (rec_ret),hl
    ld (end_ix),ix
    ld (end_iy),iy
    pop hl
    ld (rec_argp),hl
    dec sp
    pop af
    ld (rec_argc),a
    ld (end_sp),sp
    ld sp,0xff00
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
    ld hl,payload_buf
    ld de,rec_payload
    ld bc,{PAYLOAD}
    ldir
    ld hl,CTX
    ld de,rec_ctx
    ld bc,3
    ldir
    ld a,(_net_payload_flags)
    ld (rec_flags),a
    ld a,(_direct_rx_count)
    ld (rec_count),a
    ld a,(_direct_intruder_link)
    ld (rec_intruder),a
    ld hl,(_direct_ipd_remaining)
    ld (rec_ipd),hl
    ld a,(_netchesszx_transport)
    ld (rec_transport),a
    ld hl,record
    ld de,(result_ptr)
    ld bc,{RECORD}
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

; A = id. Records the stub SP, logs id, context 0-2 and payload[0]; returns
; HL = the three argument bytes of the entry.
stub_log:
    push af
    ld hl,ncalls
    ld a,(hl)
    cp {MAXCALLS}
    ld a,0xe7
    jp nc,fail
    inc (hl)
    ld hl,(sp_ptr)
    ld de,(stub_sp)
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (sp_ptr),hl
    pop af
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld a,(CTX)
    ld (hl),a
    inc hl
    ld a,(CTX+1)
    ld (hl),a
    inc hl
    ld a,(CTX+2)
    ld (hl),a
    inc hl
    ld a,(payload_buf)
    ld (hl),a
    inc hl
    push hl
    ld de,3
    add hl,de
    ld (log_ptr),hl
    pop hl
    ret

; Stack: payload, payload_cap. Returns the scripted HL.
_spectrum_net_mqtt_read_payload:
    ld (stub_sp),sp
    ld a,'M'
    call stub_log
    ex de,hl
    ld hl,(stub_sp)
    inc hl
    inc hl
    ldi
    ldi
    ldi
    ld hl,(seed_mqtt)
    jr stub_scramble

_netchesszx_asm_direct_pop:
    ld (stub_sp),sp
    ld a,'P'
    call stub_log
    ld a,(seed_pop_wf)
    or a
    jr z,pop_kept
    ld a,(seed_pop_w)
    ld (payload_buf),a
pop_kept:
    ld a,(seed_pop)
    jr stub_ret_l

; Callee: logs and pops its two argument bytes.
_spectrum_overlay_exec_cached:
    ld (stub_sp),sp
    ld a,'X'
    call stub_log
    ex de,hl
    ld hl,(stub_sp)
    inc hl
    inc hl
    ldi
    ldi
    ld a,(seed_exec_wf)
    or a
    jr z,exec_kept
    ld a,(seed_exec_w)
    ld (payload_buf),a
exec_kept:
    pop hl
    pop de
    push hl
    ld a,(seed_exec)
    jr stub_ret_l

; Call n (from 1) reports an error when bit n-1 of seed_err is set.
_spectrum_uart_error:
    ld (stub_sp),sp
    ld a,'E'
    call stub_log
    ld hl,err_calls
    inc (hl)
    ld b,(hl)
    ld a,(seed_err)
err_bit:
    rrca
    djnz err_bit
    ld a,0
    jr nc,stub_ret_l
    ld a,4
    jr stub_ret_l

; As the real one, it clears the +IPD length the dispatch reads next.
_direct_rx_resync:
    ld (stub_sp),sp
    ld a,'R'
    call stub_log
    ld hl,0
    ld (_direct_ipd_remaining),hl
    ld a,(scr)
    ld h,a
    ld l,a
    jr stub_scramble

stub_ret_l:
    ld l,a
    ld a,(scr)
    ld h,a
stub_scramble:
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,0x4b
    ld (scr),a
    ret

seed:
seed_transport: defb 0
seed_cap: defb 0
seed_flags: defb 0
seed_count: defb 0
seed_intruder: defb 0
seed_ipd: defw 0
seed_mqtt: defw 0
seed_pop: defb 0
seed_pop_w: defb 0
seed_pop_wf: defb 0
seed_exec: defb 0
seed_exec_w: defb 0
seed_exec_wf: defb 0
seed_err: defb 0
seed_scr: defb 0
seed_ctx: defs 3
seed_payload: defs {PAYLOAD}
record:
rec_ret: defw 0
rec_payload: defs {PAYLOAD}
rec_ctx: defs 3
rec_flags: defb 0
rec_count: defb 0
rec_intruder: defb 0
rec_ipd: defw 0
rec_transport: defb 0
rec_argp: defw 0
rec_argc: defb 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_start:
ncalls: defb 0
log_buf: defs {MAXCALLS * ENTRY}
sp_buf: defs {MAXCALLS * 2}
err_calls: defb 0
case_ptr: defw 0
result_ptr: defw 0
log_ptr: defw 0
sp_ptr: defw 0
stub_sp: defw 0
scr: defb 0
case_left: defb 0
case_count: defb 0
_netchesszx_transport: defb 0
_net_payload_flags: defb 0
_direct_rx_count: defb 0
_direct_intruder_link: defb 0
_direct_ipd_remaining: defw 0
payload_buf: defs {PAYLOAD}
test_result: defb 255
cover: defs {COVER_SIZE}
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""


def clean(body: str) -> str:
    return (
        "\n".join(
            line
            for line in body.split("\n\tSECTION ", 1)[0].splitlines()
            if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        )
        + "\n"
    )


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    names = ASM_NAMES if native else C_NAMES
    body = compile_functions(SOURCE, names, (*defines, f"-DNET_RX_ASM={native}"), tmp)
    assert ("net_rx_overlay:" in body) == bool(native), "wrong variant"
    # DEFB keeps instrument() from marking the end label.
    return clean(body) + "net_rx_end:\n    defb 0\n"


def build(tmp: Path, name: str, bodies: str) -> Vector:
    vector = Vector(tmp, name, HARNESS + bodies + helpers(), ["__SDCC_IX"])
    assert 0x8000 + len(vector.original) <= 0xFE00, "vector overlaps its stack"
    return vector


# --- Cases -------------------------------------------------------------------


def cases() -> list[bytes]:
    rng = random.Random(0x4E52)
    word = lambda value: (value & 0xFFFF).to_bytes(2, "little")
    out = []
    for _ in range(16 * BATCH):
        payload = bytes(
            (rng.choice((0, 0, 0x41, 0x80, 0xFF)),)
            + tuple(rng.randrange(256) for _ in range(PAYLOAD - 1))
        )
        out.append(
            bytes(
                (
                    rng.choice((0, 0, 0, 0, 1, 2)),
                    rng.choice((0, 0, 1, 2, 48, 255)),
                    rng.choice((0, 0x99, 0x80)),
                    rng.choice((0, 0, 1, 2, 3, 0xFF)),
                    rng.choice((0xFF, 0xFF, 0, 1, 4, 0xFE)),
                )
            )
            + word(rng.choice((0, 0, 1, 0x100, 0xFFFF)))
            + word(rng.choice((0, -2, -3, -4, 5, 0x1234)))
            + bytes(
                (
                    rng.choice((0, 0, 1, 4, 0x7F, 0x80, 0xFD, 0xFE, 0xFF)),
                    rng.choice((0, 0, 0x41, 0x80)),
                    rng.choice((0, 1)),
                    rng.choice((0, 0, 0, 1, 2, 4, 0x7F, 0x80, 0xFD, 0xFE, 0xFF)),
                    rng.choice((0, 0, 0x41, 0x80)),
                    rng.choice((0, 1)),
                    rng.choice((0, 0, 0, 1, 2, 3)),
                    rng.randrange(256),
                    rng.randrange(256),
                    rng.randrange(256),
                    rng.randrange(256),
                )
            )
            + payload
        )
    assert all(len(case) == SEED for case in out)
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
                problem = check(record, expected, case_bytes, vector)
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


def word(record: bytes, at: int) -> int:
    return int.from_bytes(record[at : at + 2], "little")


def fields(record: bytes) -> dict:
    ncalls = record[26]
    sps = record[27 + MAXCALLS * ENTRY :]
    return {
        "state": record[:18],
        "ret": word(record, 0),
        "argp": word(record, 15),
        "argc": record[17],
        "abi": (word(record, 18), word(record, 20), word(record, 22)),
        "low": word(record, 24),
        "ncalls": ncalls,
        "log": record[27 : 27 + MAXCALLS * ENTRY],
        "sps": [word(sps, 2 * i) for i in range(ncalls)],
    }


def check(asm: bytes, c: bytes, case_bytes: bytes, vector: Vector) -> str | None:
    """None when the ASM record is acceptable against the C one."""
    a, r = fields(asm), fields(c)
    for key in ("state", "ncalls", "log"):
        if a[key] != r[key]:
            return key
    if a["abi"] != ABI or r["abi"] != ABI:
        return "abi"
    if (r["argp"], r["argc"]) != (vector.address("payload_buf"), case_bytes[1]):
        return "C changed its arguments"
    if a["low"] < r["low"]:
        return "stack deeper"
    for i, (sp_a, sp_c) in enumerate(zip(a["sps"], r["sps"])):
        if sp_a < sp_c:
            return f"call {i} deeper"
    return None


# (pattern, replacement[, the only target that assembles it]) on the ASM text;
# each must match once and fail.
MUTANTS = (
    (r"(_spectrum_net_read_payload:\s+)xor\s+a", r"\1ld a,0x41"),
    (r"ld\s+\(_net_payload_flags\),a", "nop"),
    (r"(call\s+_net_rx_is_mqtt\s+)dec\s+l", r"\1inc l"),
    (
        r"jp\s+z,_spectrum_net_mqtt_read_payload",
        "jp nz,_spectrum_net_mqtt_read_payload",
    ),
    (r"(pop\s+hl\s+)pop\s+de(\s+)pop\s+bc", r"\1pop bc\2pop de"),
    (r"(ld\s+a,c\s+or\s+a\s+jr\s+)z(,net_rx_context)", r"\1nz\2"),
    (r"xor\s+a(\s+ld\s+\(de\),a\s+net_rx_context:)", r"ld a,0x41\1"),
    (r"(ld\s+\(\s*0x[0-9a-fA-F]+\s*)\),de", r"\1+ 1),de"),
    (r"ld\s+a,c(\s+ld\s+\(\s*0x[0-9a-fA-F]+\s*\+\s*2\),a)", r"ld a,b\1"),
    (r"(0x[0-9a-fA-F]+\s*\+\s*)2\),a", r"\g<1>1),a"),
    (r"(push\s+bc\s+)push\s+de(\s+IF)", r"\1push hl\2"),
    (r"call\s+nz,_direct_rx_resync", "call z,_direct_rx_resync", "Next"),
    (r"(ld\s+a,\(_direct_rx_count\)\s+or\s+a\s+jr\s+)z", r"\1nz"),
    (r"ld\s+a,\(_direct_intruder_link\)", "ld a,(_direct_rx_count)"),
    (r"inc\s+a(\s+jr\s+z,net_rx_pop)", r"dec a\1"),
    (r"(inc\s+a\s+jr\s+)z(,net_rx_pop)", r"\1nz\2"),
    (r"(ld\s+a,h\s+or\s+l\s+jr\s+)z(,net_rx_overlay)", r"\1nz\2"),
    (r"jr\s+net_rx_done", "nop"),
    (r"ld\s+hl,0x0305", "ld hl,0x0405"),
    (r"ld\s+hl,0x0305", "ld hl,0x0302"),
    (r"(pop\s+hl\s+or\s+a\s+jr\s+)nz(,net_rx_lost)", r"\1z\2", "Next"),
    (r"(call\s+_spectrum_uart_error\s+ld\s+a,)l(\s+pop\s+hl)", r"\1h\2", "Next"),
    (
        r"(net_rx_done:[^\n]*\n(?:\s*;[^\n]*\n)?\s+)pop\s+de(\s+)pop\s+bc",
        r"\1pop bc\2pop de",
    ),
    (r"(ld\s+a,l\s+)rlca", r"\1rrca"),
    (r"sbc\s+a,a(\s+ld\s+h,a)", r"xor a\1"),
    (r"(ld\s+h,a\s+ld\s+a,l\s+or\s+a\s+ret\s+)nz", r"\1z"),
    (r"(or\s+c\s+ret\s+)z", r"\1nz"),
    (r"(ld\s+a,\(de\)\s+or\s+a\s+ret\s+)nz", r"\1z"),
    (r"(net_rx_timeout:\s+ld\s+hl,)-3", r"\g<1>-2"),
    (r"(net_rx_lost:\s+call\s+_direct_rx_resync\s+)xor\s+a", r"\1ld a,1", "Next"),
    (r"ld\s+\(_direct_rx_count\),a", "nop", "Next"),
    (r"(or\s+c\s+jr\s+)z(,net_rx_timeout)", r"\1nz\2", "Next"),
    (r"xor\s+a(\s+ld\s+\(de\),a\s+jr\s+net_rx_timeout)", r"ld a,0x41\1", "Next"),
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


def size(vector: Vector, first: str) -> int:
    return vector.address("net_rx_end") - vector.address(f"_{first}")


# --- T-states ------------------------------------------------------------------

TICKS = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld a,48
    push af
    inc sp
    ld hl,payload_buf
    push hl
measure_call:
    call _spectrum_net_read_payload
measure_done:
    xor a
    ld (test_result),a
test_done:
    jp test_done
_spectrum_net_mqtt_read_payload:
    ld hl,hits
    inc (hl)
    ld hl,0
    ret
_netchesszx_asm_direct_pop:
    ld hl,hits + 1
    inc (hl)
    ld l,1
    ret
_spectrum_overlay_exec_cached:
    ld hl,hits + 2
    inc (hl)
    pop hl
    pop de
    push hl
    ld l,0
    ret
_spectrum_uart_error:
    ld l,0
    ret
_direct_rx_resync:
    ret
hits: defs 3
_netchesszx_transport: defb 0
_net_payload_flags: defb 0
_direct_rx_count: defb 0
_direct_intruder_link: defb 0xff
_direct_ipd_remaining: defw 0
payload_buf: defs 4
test_result: defb 255
"""
# (path, transport, queued lines, calls of the MQTT read, the pop, the overlay)
PATHS = (
    ("MQTT hand-off", 1, 0, b"\x01\x00\x00"),
    ("DIRECT idle overlay read", 0, 0, b"\x00\x00\x01"),
    ("DIRECT queued line", 0, 1, b"\x00\x01\x00"),
)


def ticks(vector: Vector, transport: int, count: int) -> tuple[int, bytes]:
    image = bytearray(vector.original)
    image[vector.address("_netchesszx_transport") - 0x8000] = transport
    image[vector.address("_direct_rx_count") - 0x8000] = count
    binary = vector.binary.with_name(vector.binary.stem + "_t.bin")
    binary.write_bytes(image)
    ram = binary.with_suffix(".ram")
    run = subprocess.run(
        [
            required_tool("z88dk-ticks"),
            "-mz80",
            "-l",
            "0x8000",
            "-pc",
            f"{vector.address('test_start'):04x}",
            "-start",
            f"{vector.address('measure_call'):04x}",
            "-end",
            f"{vector.address('measure_done'):04x}",
            "-counter",
            "100000",
            "-output",
            str(ram),
            str(binary),
        ],
        cwd=binary.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    match = re.search(r"(?:Ticks:\s*)?(\d+)\s*$", run.stdout + run.stderr)
    assert match is not None, f"missing T-state count: {run.stdout}{run.stderr}"
    at = vector.address("hits")
    return int(match.group(1)), ram.read_bytes()[at : at + 3]


# --- Target ----------------------------------------------------------------------


def run_target(
    label: str, defines: tuple[str, ...], inputs: list[bytes], tmp: Path
) -> str:
    native = compile_variant(defines, 1, tmp / "asm")
    reference = compile_variant(defines, 0, tmp / "c")
    asm_vector = build(tmp, f"asm_{label}", native)
    c_vector = build(tmp, f"c_{label}", reference)
    want, _ = run_batches(c_vector, inputs)
    run_batches(asm_vector, inputs, want)

    # The scripted outcomes the C reached: returns, call ids, stack arguments.
    logs = b"".join(
        bytes(fields(r)["log"][ENTRY * i] for i in range(fields(r)["ncalls"]))
        for r in want
    )
    ids = b"MPXER" if label == "Next" else b"MPX"
    for tag in ids:
        assert logs.count(bytes((tag,))) > 100, (label, chr(tag))
    assert not set(logs) - set(ids), (label, set(logs))
    returns = [fields(r)["ret"] for r in want]
    for value in (0, 1, 4, 0x7F, 0xFFFD, 0xFFFE, 0xFFFF, 0xFF80, 0x1234):
        assert returns.count(value) > 10, (label, hex(value))
    outcomes = {(fields(r)["ret"], bytes(fields(r)["log"][::ENTRY])) for r in want}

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
    for n, (pattern, repl, *only) in enumerate(MUTANTS):
        assert len(re.findall(pattern, native)) == 1, (
            "mutant pattern not unique",
            pattern,
        )
        if only and only[0] != label:
            continue
        mutated = re.sub(pattern, repl, native, count=1)
        # An assembly error raises here: it aborts, it is never "caught".
        mutant = build(tmp, f"mutant{n}_{label}", mutated)
        assert run_batches(mutant, inputs, want, strict=False) is None, (
            f"{label}: mutant {pattern!r} -> {repl!r} survived"
        )
        caught += 1

    timer_asm = Vector(
        tmp, f"ticks_asm_{label}", TICKS + native + helpers(), ["__SDCC_IX"]
    )
    timer_c = Vector(
        tmp, f"ticks_c_{label}", TICKS + reference + helpers(), ["__SDCC_IX"]
    )
    timing = []
    for path, transport, count, expected in PATHS:
        (t_asm, r_asm), (t_c, r_c) = (
            ticks(v, transport, count) for v in (timer_asm, timer_c)
        )
        assert r_asm == r_c == expected, (label, path, r_asm, r_c)
        timing.append(f"{path} {t_asm}/{t_c} T")

    return (
        f"[OK] {label} net receive dispatch: ASM = C on {len(inputs)} cases "
        f"({len(outcomes)} return/call outcomes), stack no deeper, "
        f"{len(named)} named ASM branches and {len(reference_live)} C markers "
        f"reached, {caught} mutants caught; ASM {size(asm_vector, ASM_NAMES[0])} B "
        f"(net_rx_is_mqtt + spectrum_net_read_payload), C {size(c_vector, C_NAMES[0])} B "
        f"(spectrum_net_read_payload + direct_read_payload); ASM/C " + ", ".join(timing)
    )


def main() -> int:
    inputs = cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_net_rx_") as name:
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
