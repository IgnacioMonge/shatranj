#!/usr/bin/env python3
"""Compare netchesszx_session_poll()'s C and ASM opcodes.

The poll is compiled twice from poll.c with the production resident flags:
once as the hand-written ASM and once as its C reference
(SESSION_POLL_ASM=0). Both run under one harness, on Classic, Next and
SpectraNext. Every callee is a stub that logs, in call order, its arguments
(the payload too, for the read), a snapshot of every variable the poll reads
or writes (the ping and result records included), and then returns a
scripted result with the other registers, the flags and its own argument
slots scrambled. After each call a scripted variable may flip, so a read
moved across a call shows up as a different log. A case passes when both
logs, the result, the final variables and payload, SP, IX and IY match.

The stubs also keep, per version, the deepest stack seen at each callee's
entry. A second pass reruns every case on copies of both bodies with a
marker after each label and each conditional branch: every marker of both
versions must be reached. Last, the idle path (the read times out) is timed
in T-states for both versions.
"""

from __future__ import annotations

import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import helpers, instrument, marker_lines, seen
from test_spectrum_asm_vectors import required_tool

SOURCE = "src/spectrum/session/poll.c"
ENTRY = "netchesszx_session_poll"
REFERENCE = "session_poll_reference"
# poll.c includes no SpectraNext driver header, so that layout always runs.
SPECTRANEXT = (
    "SpectraNext",
    ("-DNETCHESSZX_SPECTRANEXT", "-DNETCHESSZX_FS_XFS", "-DNETCHESSZX_TZ=0"),
)

# The image each case seeds, in harness order: (label, size). The poll's
# variables come first; a stub may flip any of them but out_buf, which no
# callee can reach in production (app.c passes a local).
VARIABLES = (
    ("_netchesszx_transport", 1),
    ("_netchesszx_session_role", 1),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_netchesszx_session_state", 16),
    ("ping_buf", 3),
    ("out_buf", 2),
)
MUT_SIZE = 10
SCRIPT = (
    ("read_result", 2),
    ("res_timeout", 1),
    ("res_send_ping", 1),
    ("res_send_ack", 1),
    ("res_flags", 1),
    ("res_event", 1),
    ("res_ignores", 1),
    ("res_ping_ack", 1),
    ("offline_q", 2),
    ("mut", MUT_SIZE),
    ("arg_cap", 1),
    ("pattern", 1),
)
OFFSET = {}
_at = 0
for _name, _size in VARIABLES + SCRIPT:
    OFFSET[_name] = _at
    _at += _size
IMAGE_SIZE = _at
VARS_SIZE = OFFSET["read_result"]
MUTABLE = OFFSET["out_buf"]
CONTROL_PENDING = OFFSET["_netchesszx_session_state"] + 14
MISSES = OFFSET["ping_buf"] + 1
HOT = (0, 1, 2, CONTROL_PENDING, MISSES)
BATCH_SIZE = 96
LOG_SIZE = 1024
COVER_SIZE = 1024

# Stubs: (label, arguments, result). Arguments: "" none, "L", "HL", or "S<n>":
# n stack bytes, logged and then complemented (the callee owns its argument
# slots). Result: "v" scrambled, "read" the scripted HL, "offline" the next
# of two scripted L, else the scripted L at that label.
STUBS = (
    ("_spectrum_net_read_payload", "S3", "read"),
    ("_netchesszx_session_ping_timeout", "S4", "res_timeout"),
    ("_netchesszx_session_ping_sent", "S3", "v"),
    ("_netchesszx_session_ping_reset", "HL", "v"),
    ("_netchesszx_session_ping_ack", "S3", "res_ping_ack"),
    ("_netchesszx_session_mqtt_publish_offline", "L", "offline"),
    ("_netchesszx_session_send_ping", "", "res_send_ping"),
    ("_netchesszx_session_send_ack_ping", "", "res_send_ack"),
    ("_spectrum_net_background_drain_clock", "", "v"),
    ("_spectrum_net_payload_flags", "", "res_flags"),
    ("_netchesszx_session_classify_event", "S5", "res_event"),
    ("_netchesszx_session_event_ignores_retained", "S2", "res_ignores"),
)


def stubs() -> str:
    parts = []
    for index, (label, arguments, result) in enumerate(STUBS, 1):
        parts.append(
            f"{label}:\n    push hl\n    ld a,{index}\n    call stub_enter\n    pop hl\n"
        )
        count = int(arguments[1:]) if arguments.startswith("S") else 0
        if arguments == "L":
            parts.append("    ld a,l\n    call log_a\n")
        elif arguments == "HL":
            parts.append("    call log_hl\n")
        elif count:
            parts.append(
                f"    ld hl,2\n    add hl,sp\n    ld b,{count}\n    call log_block\n"
            )
        if label == "_spectrum_net_read_payload":
            parts.append("    call stack_word\n    ld b,0\n    call log_block\n")
        parts.append("    call log_vars\n")
        if count:
            parts.append(
                f"    ld hl,2\n    add hl,sp\n    ld b,{count}\n    call clobber\n"
            )
        parts.append("    call mutate\n")
        if result == "v":
            parts.append("    jp scramble\n")
        elif result == "read":
            parts.append("    ld hl,(read_result)\n    jp keep_hl\n")
        elif result == "offline":
            parts.append("    call offline_pop\n    ld l,a\n    jp keep_l\n")
        else:
            parts.append(f"    ld a,({result})\n    ld l,a\n    jp keep_l\n")
    return "".join(parts)


IMAGE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES + SCRIPT)


def harness(cover: bool) -> str:
    return f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (case_ptr),hl
    xor a
    ld (case_index),a
    ld (mismatch),a
next_case:
    xor a
    ld (running_asm),a
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,_{REFERENCE}
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld a,1
    ld (running_asm),a
    ld hl,log_asm
    ld (log_ptr),hl
    ld hl,_{ENTRY}
    call run_case
    ld hl,(log_ptr)
    ld (log_asm_end),hl
    ld a,(abi_bad)
    or a
    jr nz,case_abi
    ld hl,(log_ref_end)
    ld de,log_ref
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ld hl,(log_asm_end)
    ld de,log_asm
    or a
    sbc hl,de
    or a
    sbc hl,bc
    jr nz,case_bad
    ld hl,log_ref
    ld de,log_asm
compare_loop:
    ld a,(de)
    cp (hl)
    jr nz,case_bad
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,compare_loop
    ld hl,(case_ptr)
    ld de,{IMAGE_SIZE}
    add hl,de
    ld (case_ptr),hl
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
    jr nz,next_case
    jr finish
case_abi:
    ld a,2
    ld (mismatch),a
    jr finish
case_bad:
    ld a,1
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done

; HL = entry. Seed the image and the payload, push (ping, payload, cap,
; out), call, log the result, the variables and the payload.
run_case:
    ld (entry_call+1),hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld hl,payload_buf
    ld a,(pattern)
    ld b,0
fill_payload:
    ld (hl),a
    add a,0x4b
    inc hl
    djnz fill_payload
    ld hl,offline_q
    ld (offline_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld (run_sp),sp
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,out_buf
    push hl
    ld a,(arg_cap)
    push af
    inc sp
    ld hl,payload_buf
    push hl
    ld hl,ping_buf
    push hl
    call scramble
entry_call:
    call 0
    pop bc
    pop bc
    inc sp
    pop bc
    ld a,l
    ld (result),a
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld hl,(end_sp)
    ld de,(run_sp)
    or a
    sbc hl,de
    jr nz,run_abi_bad
    ld hl,(end_ix)
    ld de,0x1234
    or a
    sbc hl,de
    jr nz,run_abi_bad
    ld hl,(end_iy)
    ld de,0x5c3a
    or a
    sbc hl,de
    jr z,run_log
run_abi_bad:
    ld a,1
    ld (abi_bad),a
run_log:
    ld a,0xca
    call log_a
    ld a,(result)
    call log_a
    call log_vars
    ld hl,payload_buf
    ld b,0
    jp log_block

; A = stub index: log it and keep, per version, the deepest stack seen at
; this stub's entry. That entry SP is 4 above this helper's.
stub_enter:
    ld (sp_probe),sp
    call log_a
    ld e,a
    ld d,0
    ld hl,(run_sp)
    ld bc,(sp_probe)
    or a
    sbc hl,bc
    ld a,l
    sub 4
    ld c,a
    ld hl,depth_ref
    ld a,(running_asm)
    or a
    jr z,stub_depth
    ld hl,depth_asm
stub_depth:
    add hl,de
    ld a,(hl)
    cp c
    ret nc
    ld (hl),c
    ret

stack_word:
    ld hl,4
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ret

log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop hl
    ret

log_hl:
    ld a,l
    call log_a
    ld a,h
    jr log_a

; Log B bytes from HL (B = 0 logs 256).
log_block:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_block
    ret

log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    pop bc
    pop hl
    ret

; Complement B bytes from HL.
clobber:
    ld a,(hl)
    cpl
    ld (hl),a
    inc hl
    djnz clobber
    ret

; Flip bit 0 of the scripted variable after this call, if any.
mutate:
    push hl
    push de
    ld hl,(mut_ptr)
    ld a,(hl)
    inc hl
    ld (mut_ptr),hl
    cp {MUTABLE}
    jr nc,mutate_done
    ld e,a
    ld d,0
    ld hl,vars
    add hl,de
    ld a,(hl)
    xor 1
    ld (hl),a
mutate_done:
    pop de
    pop hl
    ret

offline_pop:
    ld hl,(offline_ptr)
    ld a,(hl)
    inc hl
    ld (offline_ptr),hl
    ret

keep_l:
    push hl
    call scramble
    pop hl
    ld h,b
    ret

keep_hl:
    push hl
    call scramble
    pop hl
    ret

; Scramble A, BC, DE, HL and the flags.
scramble:
    ld hl,(junk)
    ld de,0x3b5d
    add hl,de
    ld (junk),hl
    ld b,h
    ld c,l
    ld d,l
    ld e,h
    ld a,h
    xor l
    ret

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
running_asm: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
mut_ptr: DEFW 0
offline_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
sp_probe: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
result: DEFB 0
depth_ref: DEFS 16
depth_asm: DEFS 16
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{IMAGE_DEFS}payload_buf: DEFS 256
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {IMAGE_SIZE * BATCH_SIZE}
"""


# Idle-path timing: the read times out with production's 48-byte cap and the
# keepalive has nothing due. Any other callee ends the run as a trap.
TIMED = ("_spectrum_net_read_payload", "_netchesszx_session_ping_timeout")
TRAPS = "".join(f"{label}:\n" for label, _, _ in STUBS if label not in TIMED)
TIMED_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)
TICKS = f"""
SECTION code_user
measure_ref:
    ld hl,_{REFERENCE}
    jr measure_run
measure_asm:
    ld hl,_{ENTRY}
measure_run:
    ld (measure_call+1),hl
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,out_buf
    push hl
    ld a,48
    push af
    inc sp
    ld hl,payload_buf
    push hl
    ld hl,ping_buf
    push hl
measure_call:
    call 0
measure_done:
    jp measure_done

_spectrum_net_read_payload:
    ld hl,read_hits
    inc (hl)
    ld hl,0xfffd
    ret
_netchesszx_session_ping_timeout:
    ld hl,timeout_hits
    inc (hl)
    ld l,0
    ret
{TRAPS}    ld a,1
    ld (trapped),a
    jp measure_done

read_hits: DEFB 0
timeout_hits: DEFB 0
trapped: DEFB 0
{TIMED_DEFS}payload_buf: DEFS 256
"""
# (label, transport, role, peer ready, ping_timeout calls)
IDLE = (
    ("MQTT peer not ready", 1, 0, 0, 0),
    ("MQTT peer ready", 1, 0, 1, 1),
    ("DIRECT host", 0, 0, 0, 1),
    ("DIRECT guest", 0, 1, 0, 1),
)


def idle_ticks(
    vector: Vector, entry: str, transport: int, role: int, ready: int, calls: int
) -> int:
    image = bytearray(vector.original)
    for label, value in (
        ("_netchesszx_transport", transport),
        ("_netchesszx_session_role", role),
        ("_netchesszx_session_peer_ready_state", ready),
        ("out_buf", 0xA5),
    ):
        image[vector.address(label) - 0x8000] = value
    binary = vector.binary.with_name("ticks.bin")
    binary.write_bytes(image)
    ram = binary.with_suffix(".ram")
    run = subprocess.run(
        [
            required_tool("z88dk-ticks"),
            "-mz80",
            "-l",
            "0x8000",
            "-pc",
            f"{vector.address(entry):04x}",
            "-start",
            f"{vector.address('measure_call'):04x}",
            "-end",
            f"{vector.address('measure_done'):04x}",
            "-counter",
            "1000000",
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
    memory = ram.read_bytes()

    def byte(label: str) -> int:
        return memory[vector.address(label)]

    path = (byte("read_hits"), byte("timeout_hits"), byte("trapped"), byte("out_buf"))
    assert path == (1, calls, 0, 0), (entry, transport, role, ready, path)
    return int(match.group(1))


LINKS = (
    0xFFFD,
    0xFFFD,
    0xFFFD,
    0xFFFD,
    0xFFFE,
    0xFFFE,
    0xFFFF,
    0xFFFC,
    0xFF00,
    0xFFFB,
    0x8000,
    0x80FD,
    0xFEFD,
    0xFDFD,
    0xFEFE,
    0x00FD,
    0x00FE,
    0x00FF,
    0x0000,
    0x0000,
    0x0001,
    0x0004,
    0x0030,
    0x0100,
    0x7FFD,
    0x7FFF,
)
DATA = tuple(link for link in LINKS if link < 0x8000)
VERDICTS = (0x00, 0x01, 0x02, 0x03, 0x80, 0xFF)
EVENTS = (*range(0x27), 0x3F, 0x41, 0x7F, 0x80, 0x9C, 0xFF)
CAPS = (0, 1, 2, 3, 34, 35, 36, 37, 47, 48, 48, 48, 49, 64, 127, 128, 200, 255)
CONTROL = (0, 1, 2, 3, 4, 5, 6, 0x80, 0x81, 0x82, 0x83, 0x84, 0x85, 0xC1, 0xFF)


def image(
    rng: random.Random,
    link: int | None = None,
    verdict: int | None = None,
    event: int | None = None,
    cap: int | None = None,
) -> bytes:
    data = bytearray(rng.randrange(256) for _ in range(IMAGE_SIZE))

    def put(label: str, *values: int) -> None:
        data[OFFSET[label] : OFFSET[label] + len(values)] = bytes(values)

    put("_netchesszx_transport", rng.choice((0, 1, 1, 1, 2, 0xFF)))
    put("_netchesszx_session_role", rng.choice((0, 0, 1, 1, 2, 0x80)))
    put(
        "_netchesszx_session_peer_ready_state",
        rng.choice((0, 0, 1, 1, 1, 2, 3, 0x80, 0x81)),
    )
    data[CONTROL_PENDING] = rng.choice(CONTROL)
    data[MISSES] = rng.choice((0, 0, 1, 2, 0x80, 0xFF))
    link = rng.choice(LINKS) if link is None else link
    put("read_result", link & 0xFF, link >> 8)
    put("res_timeout", rng.choice(VERDICTS) if verdict is None else verdict)
    put("res_send_ping", rng.choice((0, 1, 1, 0x80)))
    put("res_send_ack", rng.choice((0, 1, 1, 0x80)))
    put("res_flags", rng.choice((0, 1, 2, 3, 3, rng.randrange(256))))
    put("res_event", rng.choice(EVENTS) if event is None else event)
    put("res_ignores", rng.choice((0, 0, 0, 1, 0x80)))
    put("offline_q", rng.choice((0, 1, 0x80)), rng.choice((0, 1, 0x80)))
    for i in range(MUT_SIZE):
        pick = rng.random()
        data[OFFSET["mut"] + i] = (
            rng.choice(HOT)
            if pick < 0.3
            else rng.randrange(MUTABLE)
            if pick < 0.4
            else 0xFF
        )
    put("arg_cap", rng.choice(CAPS) if cap is None else cap)
    return bytes(data)


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = [(f"random-{n}", image(rng)) for n in range(600)]
    for event in EVENTS:
        count = 160 if event in (0x02, 0x03, 0x05, 0x19) else 48
        result += [
            (f"event-{event:02x}-{n}", image(rng, link=rng.choice(DATA), event=event))
            for n in range(count)
        ]
    for verdict in VERDICTS:
        result += [
            (f"timeout-{verdict:02x}-{n}", image(rng, link=0xFFFD, verdict=verdict))
            for n in range(96)
        ]
    for cap in sorted(set(CAPS)):
        result += [(f"cap-{cap}-{n}", image(rng, cap=cap)) for n in range(8)]
    return result


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(
        SOURCE, (ENTRY,), defines + (f"-DSESSION_POLL_ASM={native}",), tmp
    )
    if native:
        assert "session_pl_" in body, "SDCC build did not take the ASM path"
        return body
    assert "session_pl_" not in body
    return body.replace(f"_{ENTRY}:", f"_{REFERENCE}:")


def run_cases(label: str, vector: Vector, inputs, cover: bool = False):
    covers, depth = [], {"depth_ref": bytearray(16), "depth_asm": bytearray(16)}
    for start in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[start : start + BATCH_SIZE]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(record for _, record in batch))

        ram = vector.run(seed, counter=400_000_000)
        index = ram.byte("case_index")
        if ram.byte("mismatch"):
            case_name = batch[index][0]
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            raise AssertionError(
                (
                    label,
                    case_name,
                    "abi" if ram.byte("mismatch") == 2 else "log",
                    batch[index][1].hex(),
                    ram.data("log_ref", ref_len).hex(),
                    ram.data("log_asm", asm_len).hex(),
                )
            )
        assert index == len(batch), (label, start, index)
        for table, deepest in depth.items():
            for i, value in enumerate(ram.data(table, 16)):
                deepest[i] = max(deepest[i], value)
        if cover:
            covers.append(ram.data("cover", COVER_SIZE))
    return covers, depth


def run_target(
    label: str, defines: tuple[str, ...], native: str, reference: str, inputs
) -> None:
    names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
    bodies = native + "native_end:\n" + reference + "reference_end:\n"
    with tempfile.TemporaryDirectory(prefix="c2asm_poll_") as name:
        tmp = Path(name)
        vector = Vector(
            tmp, "poll", harness(False) + stubs() + bodies + helpers(), names
        )
        assert len(vector.original) < 0x7000, "vector overlaps the stack"
        _, depth = run_cases(label, vector, inputs)
        asm_size = vector.address("native_end") - vector.address(f"_{ENTRY}")
        c_size = vector.address("reference_end") - vector.address(f"_{REFERENCE}")
        native_cover, native_live, free = instrument(native, 0)
        reference_cover, reference_live, _ = instrument(reference, free)
        cover_vector = Vector(
            tmp,
            "poll_cover",
            harness(True) + stubs() + native_cover + reference_cover + helpers(),
            names,
        )
        hit = bytearray(COVER_SIZE)
        for cover in run_cases(label + " cover", cover_vector, inputs, True)[0]:
            for i, value in enumerate(cover):
                hit[i] |= value
        missed_native = [i for i in native_live if not seen(hit, i)]
        missed_reference = [i for i in reference_live if not seen(hit, i)]
        assert not missed_native, (
            label,
            "ASM markers missed",
            missed_native,
            marker_lines(native_cover, missed_native),
        )
        assert not missed_reference, (
            label,
            "C markers missed",
            missed_reference,
            marker_lines(reference_cover, missed_reference),
        )
        timer = Vector(tmp, "poll_ticks", TICKS + bodies + helpers(), names)
        idle = [
            (
                case,
                idle_ticks(timer, "measure_ref", *state),
                idle_ticks(timer, "measure_asm", *state),
            )
            for case, *state in IDLE
        ]
    print(
        f"Poll C/ASM passed ({label}, {len(inputs)} cases; ASM {asm_size} B, C {c_size} B; "
        f"{len(native_live)} ASM and {len(reference_live)} C branch markers reached)"
    )
    per_callee = ", ".join(
        f"{stub[0][1:]} {depth['depth_ref'][i]}/{depth['depth_asm'][i]}"
        for i, stub in enumerate(STUBS, 1)
    )
    print(
        f"  stack bytes at callee entry, C/ASM: deepest {max(depth['depth_ref'])}/"
        f"{max(depth['depth_asm'])}; {per_callee}"
    )
    print(
        "  idle T-states, C/ASM, minimal stubs: "
        + "; ".join(f"{case} {c}/{asm}" for case, c, asm in idle)
    )
    slower = [(case, c, asm) for case, c, asm in idle if asm > c]
    assert not slower, (label, "ASM idle path slower than C", slower)
    # Real callees add their own stack to these entry depths. The ASM enters
    # ping_reset deeper than the C, but that leaf pushes nothing.
    assert max(depth["depth_asm"]) <= max(depth["depth_ref"]), (
        label,
        "ASM stack deeper",
    )


def main() -> int:
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    targets.append(SPECTRANEXT)
    inputs = cases(random.Random(0x9011))
    with tempfile.TemporaryDirectory(prefix="c2asm_poll_cc_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {
                (label, native): pool.submit(
                    compile_variant, defines, native, root / f"{index}-{native}"
                )
                for index, (label, defines) in enumerate(targets)
                for native in (1, 0)
            }
            bodies = {key: job.result() for key, job in jobs.items()}
    for label, defines in targets:
        run_target(label, defines, bodies[label, 1], bodies[label, 0], inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
