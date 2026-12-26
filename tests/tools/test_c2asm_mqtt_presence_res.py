#!/usr/bin/env python3
"""Run Classic's hand-written MQTT presence Z80 (src/spectrum/session/event.c:
the MQTT tail of netchesszx_session_classify_event and
netchesszx_session_mqtt_host_flags) and its C (MQTT_PRESENCE_ASM=0, with
mqtt_presence_ovl.c's classifier and mqtt_session_protocol.c's parse_side
and parse_join) under one harness, on handcrafted payloads and a seeded sample.

The real parse_sid_end, parse_host, color_value and parse_u16_token run behind
shims that log, in call order, their index and text argument, keep the
deepest stack seen at their entry, and return with the registers other than
L scrambled. configure is a stub that logs its arguments and every variable,
scrambles its argument slots and then writes scripted local_color,
host_color_ready and peer_ready_state, so a read moved across the call shows.
A case passes when both logs, the result, bad_color (with its guard bytes),
the session id, local_color, host_color_ready and peer_ready_state match, and
SP, IX, IY and the payload are kept. Per entry point the ASM may not reach
deeper into the stack than the C, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import LOG_ADDR, TARGETS, compile_functions, link_and_run
from asm_harness import ROOT

CLASSIC = TARGETS[0][2]
REFERENCE = (*CLASSIC, "-DMQTT_PRESENCE_ASM=0")
EVENT = "src/spectrum/session/event.c"
PROTOCOL = "src/common/protocol/mqtt_session_protocol.c"
CLASSIFY, HOST_FLAGS = 0, 1
PAYLOAD_SIZE = 16
CASE_SIZE = 13 + PAYLOAD_SIZE
REC_SIZE = 10
DEPTH_SIZE = 32
CASES_PER_RUN = 220
# Shim and stub indices (the depth table keeps 16 per entry point).
SHIMS = (
    "sid_end",
    "parse_host",
    "color_value",
    "u16_token",
    "configure",
    "text_is",
    "after_prefix",
    "ply_tail",
    "game_payload",
)


def shim(label: str, index: int, real: str) -> str:
    """Log the first argument as a payload offset, run the real function in
    place (its return address swapped, so the stack is not deeper) and
    return its L with the other registers scrambled."""
    return f"""{label}:
    ld a, {index}
    call stub_enter
    ld hl, 2
    add hl, sp
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld de, payload_buf
    or a
    sbc hl, de
    call log_hl
    pop hl
    ld ({real}_ret), hl
    ld hl, {real}_back
    push hl
    jp {real}
{real}_back:
    ld a, l
    ld hl, ({real}_ret)
    push hl
    ld l, a
    jp scramble
{real}_ret:
    DEFW 0
"""


HARNESS = """
LOG_ADDR EQU {log}
CASE_SIZE EQU {case_size}
PAYLOAD_SIZE EQU {payload_size}
REC_SIZE EQU {rec_size}
DEPTH_SIZE EQU {depth_size}
SECTION code_user
test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x1234
    ld hl, LOG_ADDR
    ld (log_ptr), hl
    ld hl, cases
    ld (case_ptr), hl
next_case:
    ld hl, (case_ptr)
    ld de, cases_end
    or a
    sbc hl, de
    jp z, all_done
    add hl, de
    ld de, cur
    ld bc, CASE_SIZE
    ldir
    ld (case_ptr), hl
    ld hl, cur_vars
    ld de, vars
    ld bc, 5
    ldir
    ld hl, cur_payload
    ld de, payload_buf
    ld bc, PAYLOAD_SIZE
    ldir
    ld hl, bad_cells
    ld (hl), 0xee
    inc hl
    ld (hl), 0xee
    inc hl
    ld (hl), 0xee
    ld hl, (log_ptr)
    ld (rec_ptr), hl
    ld de, REC_SIZE
    add hl, de
    ld (log_ptr), hl
    ld (run_sp), sp
    ld a, (cur_kind)
    or a
    jr nz, run_flags
    ld a, (cur_a3)
    push af
    inc sp
    ld a, (cur_a2)
    ld b, a
    ld a, (cur_a1)
    ld c, a
    push bc
    ld hl, payload_buf
    push hl
    ld bc, 0x5555
    ld de, 0x6666
    ld hl, 0x7777
    call _netchesszx_session_classify_event
    pop af
    pop af
    inc sp
    jr ran
run_flags:
    ld hl, bad_cells + 1
    push hl
    ld a, (cur_a2)
    ld b, a
    ld a, (cur_a1)
    ld c, a
    push bc
    ld hl, payload_buf
    push hl
    ld bc, 0x5555
    ld de, 0x6666
    ld hl, 0x7777
    call _netchesszx_session_mqtt_host_flags
    pop af
    pop af
    pop af
ran:
    ld a, l
    ld (result), a
    ld hl, 0
    add hl, sp
    ld de, 0xff00
    or a
    sbc hl, de
    ld a, 0xe1
    jp nz, fail
    push ix
    pop hl
    ld de, 0x1234
    or a
    sbc hl, de
    ld a, 0xe2
    jp nz, fail
    push iy
    pop hl
    ld de, 0x5c3a
    or a
    sbc hl, de
    ld a, 0xe3
    jp nz, fail
    ld hl, payload_buf
    ld de, cur_payload
    ld b, PAYLOAD_SIZE
keep_payload:
    ld a, (de)
    cp (hl)
    ld a, 0xe4
    jp nz, fail
    inc hl
    inc de
    djnz keep_payload
    ld hl, (log_ptr)
    ld de, (rec_ptr)
    or a
    sbc hl, de
    ld a, h
    or a
    ld a, 0xe5
    jp nz, fail
    ld a, l
    ld (de), a
    inc de
    ld a, (result)
    ld (de), a
    inc de
    ld hl, bad_cells
    ld bc, 3
    ldir
    ld hl, vars
    ld bc, 5
    ldir
    jp next_case
all_done:
    ld hl, depth
    ld b, DEPTH_SIZE
    call log_block
{log_marks}    xor a
    ld (test_result), a
test_done:
    jp test_done
fail:
    ld (test_result), a
    jp test_done

log_a:
    push hl
    ld hl, (log_ptr)
    ld (hl), a
    inc hl
    ld (log_ptr), hl
    pop hl
    ret

log_hl:
    ld a, l
    call log_a
    ld a, h
    jr log_a

; Log B bytes from HL.
log_block:
    ld a, (hl)
    call log_a
    inc hl
    djnz log_block
    ret

log_vars:
    ld hl, vars
    ld b, 5
    jr log_block

; A = stub index: log it and keep, per entry point, the deepest stack seen
; at this stub entry (2 bytes above this helper).
stub_enter:
    ld (sp_probe), sp
    call log_a
    ld e, a
    ld a, (cur_kind)
    add a, a
    add a, a
    add a, a
    add a, a
    add a, e
    ld e, a
    ld d, 0
    ld hl, (run_sp)
    ld bc, (sp_probe)
    or a
    sbc hl, bc
    ld a, l
    sub 2
    ld c, a
    ld hl, depth
    add hl, de
    ld a, (hl)
    cp c
    ret nc
    ld (hl), c
    ret

; Keep L; scramble the other registers and the flags.
scramble:
    ld bc, 0x6b6b
    ld de, 0x9494
    ld h, 0x3c
    ld a, 0x80
    add a, a
    ld a, 0x5a
    ret

{shims}
_netchess_mqtt_session_color_value:
    ld a, 3
    call stub_enter
    jp real_color_value
_netchess_mqtt_session_parse_u16_token:
    ld a, 4
    call stub_enter
    jp real_u16

; configure(role, transport, host_color): log them and every variable, then
; scramble the argument slots (the callee owns them) and write the script.
_netchesszx_session_configure:
    ld a, 5
    call stub_enter
    ld hl, 2
    add hl, sp
    ld b, 3
    call log_block
    call log_vars
    ld hl, 2
    add hl, sp
    ld (hl), 0xa5
    inc hl
    ld (hl), 0xa5
    inc hl
    ld (hl), 0xa5
    ld a, (cur_cfg_local)
    ld (_netchesszx_local_color), a
    ld a, (cur_cfg_hcr)
    ld (_netchesszx_host_color_ready), a
    ld a, (cur_cfg_prs)
    ld (_netchesszx_session_peer_ready_state), a
    ld l, 0xc3
    jp scramble

; The classifier head: no prefix matches, CONTROL answers the script.
_stub_text_is:
    ld a, 6
    jr callee_two
_netchess_after_prefix:
    ld a, 7
callee_two:
    call stub_enter
    pop bc
    pop de
    pop de
    push bc
    ld hl, 0
    ret
_netchess_proto_parse_ply_tail:
    ld a, 8
    call stub_enter
    ld l, 0
    ret
_netchesszx_session_classify_game_payload:
    ld a, 9
    call stub_enter
    ld a, (cur_gp)
    ld l, a
    ret

{u16}
log_ptr: DEFW 0
rec_ptr: DEFW 0
case_ptr: DEFW 0
run_sp: DEFW 0
sp_probe: DEFW 0
result: DEFB 0
test_result: DEFB 255
vars:
_netchesszx_mqtt_session_id: DEFW 0
_netchesszx_local_color: DEFB 0
_netchesszx_host_color_ready: DEFB 0
_netchesszx_session_peer_ready_state: DEFB 0
bad_cells: DEFS 3
payload_buf: DEFS PAYLOAD_SIZE
_NETCHESS_PROTO_ACK_PING: DEFS 8
_NETCHESS_PROTO_CHAT_PREFIX: DEFB 0
_NETCHESS_PROTO_MOVE_PREFIX: DEFB 0
_NETCHESS_PROTO_ACK_PREFIX: DEFB 0
depth: DEFS DEPTH_SIZE
cur:
cur_kind: DEFB 0
cur_a1: DEFB 0
cur_a2: DEFB 0
cur_a3: DEFB 0
cur_vars: DEFS 5
cur_cfg_local: DEFB 0
cur_cfg_hcr: DEFB 0
cur_cfg_prs: DEFB 0
cur_gp: DEFB 0
cur_payload: DEFS PAYLOAD_SIZE
{marks}cases:
{cases}
cases_end:
"""

# (pattern, replacement) on SDCC's tab-separated listing of the ASM: each
# mutant must change some case.
MUTANTS = (
    (r"(cp\s+)6\b", r"\g<1>2"),  # F: REMOTE | CURRENT
    (r"(cp\s+)5\b", r"\g<1>1"),  # O: LOCAL | CURRENT
    (r"(ld\s+l,\s*)0x1d\b", r"\g<1>0x24"),  # MQTT_EMPTY
    (r"(or\s+)d\b", r"\g<1>e"),  # J: host test
    (r"(xor\s+)c\b", r"\g<1>b"),  # local side
    (r"push\s+bc\s+call\s+mq_sid\s+pop\s+bc", "call\tmq_sid"),
    (r"(sub\s+)1(\s+ret\s+c)", r"\g<1>2\2"),  # session id check
    (r"(ld\s+b,\s*)0x22\b", r"\g<1>0x20"),  # new live session
    (r"(set\s+)0(,\s*b)", r"\g<1>2\2"),  # COLOR_CHANGED
    (r"(set\s+)1(,\s*b\s+ld\s+a,\s*\(hl\))", r"\g<1>0\2"),  # F5: ACTIVATE_SIDE on color change
    (r"(or\s+)0x10\b", r"\g<1>0x00"),  # PUBLISH_SETUP
    (r"(ld\s+hl,\s*)5\b", r"\g<1>4"),  # retained argument
    (r"(bit\s+)5(,\s*b)", r"\g<1>4\2"),  # peer reset
)


def module_text(parts: list[str]) -> str:
    """The parts as one module, with every symbol it does not define EXTERN."""
    text = "".join(parts)
    code = re.sub(r";[^\n]*", "", text)
    defined = set(re.findall(r"^(\w+):", code, re.MULTILINE))
    used = set(re.findall(r"\b(_\w+)", code)) - defined
    return "".join(f"EXTERN {s}\n" for s in sorted(used)) + text


def build_modules(tmp: Path) -> tuple[str, str, str, tuple[str, ...]]:
    shared = compile_functions(
        PROTOCOL,
        (
            "netchess_mqtt_session_parse_sid_end",
            "netchess_mqtt_session_parse_host",
            "netchess_mqtt_session_color_value",
        ),
        CLASSIC,
        tmp,
    )
    for name, real in (
        ("parse_sid_end", "real_sid_end"),
        ("parse_host", "real_parse_host"),
        ("color_value", "real_color_value"),
    ):
        shared, count = re.subn(
            rf"^_netchess_mqtt_session_{name}:", f"{real}:", shared, flags=re.MULTILINE
        )
        assert count == 1, name
    asm = compile_functions(
        EVENT,
        (
            "netchesszx_session_classify_event",
            "netchesszx_session_mqtt_classify",
            "netchesszx_session_mqtt_host_flags",
        ),
        CLASSIC,
        tmp,
    )
    assert "mq_rel" in asm and "_netchesszx_session_mqtt_side_relation" not in asm, asm
    c = (
        compile_functions(
            EVENT,
            ("netchesszx_session_classify_event",),
            REFERENCE,
            tmp,
        )
        + compile_functions(
            "src/spectrum/session/mqtt.c",
            (
                "mqtt_presence_side_relation",
                "mqtt_presence_classify",
                "mqtt_presence_host_flags",
            ),
            REFERENCE,
            tmp,
        )
        # Enter the shared body directly: mqtt.c's wrappers only add stack.
        .replace("_mqtt_presence_classify", "_netchesszx_session_mqtt_classify")
        .replace("_mqtt_presence_host_flags", "_netchesszx_session_mqtt_host_flags")
        + compile_functions(
            PROTOCOL,
            ("netchess_mqtt_session_parse_join", "netchess_mqtt_session_parse_side"),
            REFERENCE,
            tmp,
        )
    )
    assert "mq_rel" not in c, c
    # text.asm, always linked, holds the real one.
    asm, c = (t.replace("_netchess_text_is", "_stub_text_is") for t in (asm, c))
    publics = (
        "_netchesszx_session_classify_event",
        "_netchesszx_session_mqtt_host_flags",
        "real_sid_end",
        "real_parse_host",
        "real_color_value",
    )
    return asm, c, shared, publics


def harness(cases: list[bytes], marks: int = 0) -> str:
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    u16 = kernels[
        kernels.index("_netchess_mqtt_session_parse_u16_token:") : kernels.index(
            "_netchesszx_asm_line_has:"
        )
    ].replace("_netchess_mqtt_session_parse_u16_token:", "real_u16:")
    shims = shim("_netchess_mqtt_session_parse_sid_end", 1, "real_sid_end") + shim(
        "_netchess_mqtt_session_parse_host", 2, "real_parse_host"
    )
    rows = "".join(
        "    DEFB " + ", ".join(str(b) for b in case) + "\n" for case in cases
    )
    return HARNESS.format(
        log=LOG_ADDR,
        case_size=CASE_SIZE,
        payload_size=PAYLOAD_SIZE,
        rec_size=REC_SIZE,
        depth_size=DEPTH_SIZE,
        shims=shims,
        u16=u16,
        cases=rows,
        log_marks=(
            f"    ld hl, marks\n    ld b, {marks}\n    call log_block\n"
            if marks
            else ""
        ),
        marks="".join(
            f"_mark_{n}:\n    push af\n    ld a, 1\n    ld (marks + {n}), a\n"
            "    pop af\n    ret\n"
            for n in range(marks)
        )
        + (f"marks: DEFS {marks}\n" if marks else ""),
    )


# --- Cases -------------------------------------------------------------------

PAD = b"W 77 B1 "


def payload_field(text: bytes) -> bytes:
    assert len(text) < PAYLOAD_SIZE, text
    rest = PAYLOAD_SIZE - len(text) - 1
    return text + b"\0" + (PAD * 4)[:rest]


def case(kind, a1, a2, a3, sid, local, hcr, prs, cfg, gp, text) -> bytes:
    data = bytes(
        (kind, a1, a2, a3, sid & 0xFF, sid >> 8, local, hcr, prs, *cfg, gp)
    ) + payload_field(text)
    assert len(data) == CASE_SIZE
    return data


SIDE_TAILS = (
    b"",
    b" ",
    b"X",
    b" 77",
    b" 78",
    b" 0",
    b" 77x",
    b"  77",
    b" 65535",
    b" 65536",
    b" 00077",
    b" 7 ",
    b"77",
    b" 7a",
)
CLASSIFY_PAYLOADS = (
    [b"", b"M", b"M W 77", b"X", b"Z 1", b"f W 77", b"PING", b"W", b"0"]
    + [
        verb + sep + side + tail
        for verb in (b"F", b"O")
        for sep, side in (
            (b" ", b"W"),
            (b" ", b"B"),
            (b" ", b"X"),
            (b"", b"W"),
            (b"  ", b"W"),
            (b"", b""),
        )
        for tail in SIDE_TAILS[: (14 if side in (b"W", b"B") and sep == b" " else 2)]
    ]
    + [
        b"H",
        b"H ",
        b"HX",
        b"H W",
        b"H W 77",
        b"H B 77",
        b"H B 78",
        b"H X 77",
        b"H W 0",
        b"H W 77 x",
        b"H W77",
        b"H  W 77",
        b"H B 65535",
        b"H B 65536",
        b"H W 77x",
    ]
    + [
        b"J",
        b"J ",
        b"JX",
        b"J 77",
        b"J 78",
        b"J 0",
        b"J 77 X",
        b"J77",
        b"J  77",
        b"J 65535",
        b"J 65536",
        b"J 7a",
        b"J 1",
    ]
)
HOST_PAYLOADS = (
    b"H W 77",
    b"H B 77",
    b"H W 78",
    b"H B 1",
    b"H X 77",
    b"H W 0",
    b"H W",
    b"J 77",
    b"",
    b"H W 77 x",
    b"H  W 77",
    b"H B 65535",
    b"H B 65536",
    b"HW 77",
)


# (is_mqtt, retained, is_host, session id, local color)
CLASSIFY_COMBOS = [
    (m, r, h, sid, local)
    for m, r, h in ((1, 0, 0), (1, 0, 1), (1, 1, 0), (1, 1, 1), (2, 0x40, 0x80))
    for sid in (0, 77, 78)
    for local in (0, 0x80)
]
# One per path: remote current F, local current O, current J, foreign H.
PROBE_COMBOS = [(1, 0, 1, 77, 1), (1, 1, 0, 77, 0), (1, 0, 0, 78, 0)]


def classify_cases(combos=CLASSIFY_COMBOS) -> list[bytes]:
    out = []
    for text in CLASSIFY_PAYLOADS:
        for m, r, h, sid, local in combos:
            out.append(
                case(CLASSIFY, m, r, h, sid, local, 0x33, 0x44, (0, 0, 0), 0, text)
            )
    # The C head: not MQTT, and CONTROL classifying it first.
    for text in (b"", b"F W 77", b"J 77", b"X"):
        out.append(case(CLASSIFY, 0, 0, 1, 77, 0, 1, 1, (0, 0, 0), 0, text))
        out.append(case(CLASSIFY, 1, 0, 1, 77, 0, 1, 1, (0, 0, 0), 0x0E, text))
    return out


def host_flag_cases() -> list[bytes]:
    out = []
    for text in HOST_PAYLOADS:
        for ga, r in ((0, 0), (1, 0), (0x80, 1), (0, 1), (0, 0x40)):
            out.append(case(HOST_FLAGS, ga, r, 0, 77, 0, 1, 1, (1, 1, 1), 0, text))
    for text in (b"H W 77", b"H B 77"):
        for sid in (0, 77, 78):
            for local in (0, 1):
                for hcr in (0, 1, 0x80):
                    for prs in (0, 1):
                        for cfg_local in (local, local ^ 1, 0x80):
                            for cfg_prs in (0, 1, 0x80):
                                cfg_hcr = (hcr + cfg_prs + 1) % 3
                                out.append(
                                    case(
                                        HOST_FLAGS,
                                        0,
                                        0,
                                        0,
                                        sid,
                                        local,
                                        hcr,
                                        prs,
                                        (cfg_local, cfg_hcr, cfg_prs),
                                        0,
                                        text,
                                    )
                                )
    return out


def random_cases(rng: random.Random, count: int) -> list[bytes]:
    out = []
    sids = (0, 1, 77, 78, 255, 256, 65535)
    for _ in range(count):
        verb = rng.choice(b"FHJMOX\0 ")
        parts = [bytes((verb,))] if verb else []
        for _ in range(rng.randrange(4)):
            parts.append(
                rng.choice(
                    (
                        b" ",
                        b"  ",
                        b"W",
                        b"B",
                        b"X",
                        b"",
                        str(rng.choice(sids)).encode(),
                        b"x",
                    )
                )
            )
        text = b"".join(parts)[: PAYLOAD_SIZE - 1].split(b"\0")[0]
        flags = (rng.choice((0, 1, 2, 0x80)) for _ in range(3))
        a1, a2, a3 = flags
        kind = rng.randrange(2)
        if kind == HOST_FLAGS and rng.randrange(3):
            text = (
                b"H " + rng.choice((b"W", b"B")) + b" " + str(rng.choice(sids)).encode()
            )
            a1 = 0 if rng.randrange(4) else a1
        out.append(
            case(
                kind,
                a1 if kind == HOST_FLAGS or rng.randrange(8) else 0,
                a2,
                a3,
                rng.choice(sids),
                rng.choice((0, 1, 0x80)),
                rng.choice((0, 1, 0x80)),
                rng.choice((0, 1, 0x80)),
                tuple(rng.choice((0, 1, 0x80)) for _ in range(3)),
                0,
                text,
            )
        )
    return out


# --- Runs --------------------------------------------------------------------


def records(log: bytes, count: int) -> tuple[list[bytes], bytes]:
    body, depth = log[:-DEPTH_SIZE], log[-DEPTH_SIZE:]
    out, pos = [], 0
    for _ in range(count):
        size = body[pos]
        assert size >= REC_SIZE, (pos, size)
        out.append(body[pos : pos + size])
        pos += size
    assert pos == len(body), (pos, len(body))
    return out, depth


def run(tmp: Path, name: str, module: str, shared: str, publics, cases: list[bytes]):
    # One directory per run: the assembler writes shared include files there.
    work = tmp / name
    work.mkdir()
    log = link_and_run(
        work,
        name,
        module_text([module, shared]),
        harness(cases),
        publics,
    )
    return records(log, len(cases))


def instrument(asm: str) -> tuple[str, int]:
    """The ASM with a marker call after each of its labels and conditional
    branches (jr made jp, so the markers cannot push a branch out of range)."""
    start = asm.index("_netchesszx_session_mqtt_classify:")
    out, n = [], 0
    for line in asm[start:].splitlines():
        line = re.sub(r"^(\s+)jr(\s)", r"\1jp\2", line)
        out.append(line)
        if re.match(r"^\w+:$", line) or re.match(r"^\s+(jp|ret)\s+(n?z|n?c)\b", line):
            out.append(f"\tcall\t_mark_{n}")
            n += 1
    return asm[:start] + "\n".join(out) + "\n", n


def reached(
    tmp: Path,
    name: str,
    module: str,
    marks: int,
    shared: str,
    publics,
    cases: list[bytes],
) -> bytes:
    work = tmp / name
    work.mkdir()
    log = link_and_run(
        work, name, module_text([module, shared]), harness(cases, marks), publics
    )
    return log[-marks:]


def first_diff(asm: list[bytes], c: list[bytes], cases: list[bytes]):
    for index, (got, want) in enumerate(zip(asm, c)):
        if got != want:
            return index, cases[index].hex(), got.hex(), want.hex()
    return None


def main() -> None:
    rng = random.Random(0x5E55)
    handcrafted = classify_cases() + host_flag_cases()
    cases = handcrafted + random_cases(rng, 1200)
    chunks = [cases[i : i + CASES_PER_RUN] for i in range(0, len(cases), CASES_PER_RUN)]
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_presence_") as name:
        tmp = Path(name)
        asm, c, shared, publics = build_modules(tmp)

        def both(index: int):
            chunk = chunks[index]
            got = run(tmp, f"asm{index}", asm, shared, publics, chunk)
            want = run(tmp, f"c{index}", c, shared, publics, chunk)
            return chunk, got, want

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(both, range(len(chunks))))
        depth = {"asm": bytearray(DEPTH_SIZE), "c": bytearray(DEPTH_SIZE)}
        outcomes = {CLASSIFY: set(), HOST_FLAGS: set()}
        for chunk, (got, got_depth), (want, want_depth) in results:
            diff = first_diff(got, want, chunk)
            assert diff is None, ("ASM != C", diff)
            for table, seen in ((depth["asm"], got_depth), (depth["c"], want_depth)):
                for i, value in enumerate(seen):
                    table[i] = max(table[i], value)
            for data, rec in zip(chunk, want):
                outcomes[data[0]].add((rec[1], rec[3]))
        classify_events = {result for result, _ in outcomes[CLASSIFY]}
        assert classify_events >= {
            0,
            0x0E,
            0x1D,
            0x1E,
            0x1F,
            0x20,
            0x21,
            0x22,
            0x23,
            0x24,
        }, sorted(classify_events)
        host_exits = outcomes[HOST_FLAGS]
        assert host_exits >= {
            (0, 0),
            (0, 1),
            (4, 0),
            (0x2B, 0),
            (0x2A, 0),
            (0x0B, 0),
            (0x0A, 0),
            (0x18, 0),
            (0x02, 0),
        }, sorted(host_exits)
        assert (0x19, 0) not in host_exits, "F5: color change without ACTIVATE_SIDE"
        for kind, label in ((CLASSIFY, "classify"), (HOST_FLAGS, "host_flags")):
            span = slice(kind * 16, kind * 16 + 16)
            deepest_asm, deepest_c = max(depth["asm"][span]), max(depth["c"][span])
            per_callee = ", ".join(
                f"{stub} {depth['c'][kind * 16 + i]}/{depth['asm'][kind * 16 + i]}"
                for i, stub in enumerate(SHIMS, 1)
                if depth["c"][kind * 16 + i] or depth["asm"][kind * 16 + i]
            )
            print(
                f"  {label} stack bytes at callee entry, C/ASM: deepest "
                f"{deepest_c}/{deepest_asm}; {per_callee}"
            )
            # Real callees add the same stack to their entry depth in both.
            assert deepest_asm <= deepest_c, (label, "ASM stack deeper")

        # Every label and both ways of every conditional branch of the ASM.
        marked, marks = instrument(asm)
        handmade = chunks[: -(-len(handcrafted) // CASES_PER_RUN)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            seen = list(
                pool.map(
                    lambda n: reached(
                        tmp, f"cover{n}", marked, marks, shared, publics, handmade[n]
                    ),
                    range(len(handmade)),
                )
            )
        missed = [n for n in range(marks) if not any(s[n] for s in seen)]
        assert not missed, ("ASM markers never reached", missed)

        # Mutants run on a smaller handcrafted set, host flags first.
        flags = host_flag_cases()
        probe_cases = flags[:70] + flags[70::5] + classify_cases(PROBE_COMBOS)
        probe = [
            probe_cases[i : i + CASES_PER_RUN]
            for i in range(0, len(probe_cases), CASES_PER_RUN)
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            wants = list(
                pool.map(
                    lambda n: run(tmp, f"probe{n}", c, shared, publics, probe[n])[0],
                    range(len(probe)),
                )
            )

        def mutant(index: int) -> bool:
            if index < 0:
                mutated = asm  # control: the probe must pass unmutated
            else:
                pattern, repl = MUTANTS[index]
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
            for n, (chunk, want) in enumerate(zip(probe, wants)):
                try:
                    got, _ = run(
                        tmp, f"mutant{index}_{n}", mutated, shared, publics, chunk
                    )
                except AssertionError:
                    return True  # it broke the harness: caught
                if first_diff(got, want, chunk) is not None:
                    return True
            return False

        with ThreadPoolExecutor(max_workers=4) as pool:
            control, *caught = pool.map(mutant, range(-1, len(MUTANTS)))
        assert not control, "the unmutated ASM fails the probe"
        survivors = [MUTANTS[i][0] for i, ok in enumerate(caught) if not ok]
        assert not survivors, ("mutants survived", survivors)
    print(
        f"[OK] Classic MQTT presence: ASM = C on {len(cases)} cases "
        f"({len(handcrafted)} handcrafted), {marks} ASM branch markers reached, "
        f"stack no deeper, {len(MUTANTS)} mutants caught"
    )


if __name__ == "__main__":
    main()
