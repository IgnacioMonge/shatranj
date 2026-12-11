#!/usr/bin/env python3
"""Run session_presence_reannounce (src/spectrum/session/transitions.inc,
compiled from app.c) as the hand-written Z80 of Classic and Next and as its C
(SESSION_REANNOUNCE_ASM=0) on every combination of role, transport, game
state, peer state, both waits and both send results. The SETUP stub rewrites
the game state, peer state and transport before it returns, so a read moved
across the call shows up. Both must make the same calls with the same
argument and schedule bytes, leave the same schedule and return the same
value. The ASM may not reach deeper into the stack than the C, and seeded
mutants of the ASM must fail."""

from __future__ import annotations

import itertools
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_presence_res import APP_DEFINES, SOURCE, helpers

ENTRY = "session_presence_reannounce"
LOG = 0xB000
STACK_LOW = 0xFE00
BATCH = 250  # case_count is one byte
RECORD = 18  # calls[8], return, schedule[7], lowest stack address
# One case, in script order: where the harness stores each byte.
FIELDS = (
    "_netchesszx_session_role",
    "_netchesszx_transport",
    "_netchesszx_session_state+11",
    "_netchesszx_session_state+12",
    "_netchesszx_session_peer_ready_state",
    "sched",
    "sched+1",
    "pub_ret",
    "hello_ret",
    "_net_uart_direct_idle_ticks",
    "post_active",
    "post_peer",
    "post_transport",
)

HARNESS = f"""
LOG EQU 0x{LOG:04x}
STACK_LOW EQU 0x{STACK_LOW:04x}
RECORD EQU {RECORD}
SECTION code_user
test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x1234
    ld hl, LOG
    ld (log_ptr), hl
    ld hl, script
    ld (case_ptr), hl
next_case:
    ld hl, case_count
    ld a, (hl)
    or a
    jr z, finished
    dec (hl)
    ld hl, _{ENTRY}
    call run_one
    ld hl, _session_reannounce_reference
    call run_one
    ld hl, (case_ptr)
    ld de, {len(FIELDS)}
    add hl, de
    ld (case_ptr), hl
    jr next_case
finished:
    xor a
    ld (test_result), a
test_done:
    jp test_done
fail:
    ld (test_result), a
    jp test_done

run_one:
    ld (entry), hl
    ld hl, (case_ptr)
{"".join(f"    ld a, (hl){chr(10)}    ld ({field}), a{chr(10)}    inc hl{chr(10)}" for field in FIELDS)}
    ld hl, sched + 2
    ld b, 5
fill_sched:
    ld (hl), 0x77
    inc hl
    djnz fill_sched
    ld hl, record
    ld (ev_ptr), hl
    ld b, RECORD
clear_record:
    ld (hl), 0
    inc hl
    djnz clear_record
    ld hl, STACK_LOW        ; sentinels below the live return address
    ld b, 0xf0
fill_stack:
    ld (hl), 0xa5
    inc hl
    djnz fill_stack
    ld hl, sched
    push hl
    ld bc, 0x5555
    ld de, 0x6666
    ld hl, (entry)
    call jp_hl
    pop af
    ld a, l
    ld (record + 8), a
    ld hl, STACK_LOW
scan_stack:
    ld a, (hl)
    cp 0xa5
    jr nz, scanned
    inc l
    ld a, l
    cp 0xf0
    jr nz, scan_stack
scanned:
    ld (record + 16), hl
    ld hl, 0
    add hl, sp
    ld de, 0xff00 - 2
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
    ld hl, sched
    ld de, record + 9
    ld bc, 7
    ldir
    ld hl, record
    ld de, (log_ptr)
    ld bc, RECORD
    ldir
    ld (log_ptr), de
    ret
jp_hl:
    jp (hl)

; A = call tag: append it with both waits as the callee sees them.
event:
    push hl
    ld hl, (ev_ptr)
    ld (hl), a
    inc hl
    ld a, (sched)
    ld (hl), a
    inc hl
    ld a, (sched + 1)
    ld (hl), a
    inc hl
    ld (ev_ptr), hl
    pop hl
    ret
scramble:
    ld h, 0xa5
    ld bc, 0xdead
    ld de, 0xbeef
    ld a, 0x5a
    cp 0x5b
    ret

_spectrum_net_mqtt_publish_setup:
    ld a, l
    add a, 'P'
    call event
    ld a, (post_active)
    ld (_netchesszx_session_state + 11), a
    ld a, (post_peer)
    ld (_netchesszx_session_peer_ready_state), a
    ld a, (post_transport)
    ld (_netchesszx_transport), a
    ld a, (pub_ret)
    ld l, a
    jr scramble
_netchesszx_session_direct_send_hello:
    ld a, 'H'
    call event
    ld a, (hello_ret)
    ld l, a
    jr scramble
_handle_opponent_disconnected:
    ld a, 'D'
    call event
    ld l, 0x99
    jr scramble

entry: DEFW 0
case_ptr: DEFW 0
log_ptr: DEFW 0
ev_ptr: DEFW 0
test_result: DEFB 255
record: DEFS RECORD + 4
_netchesszx_session_state: DEFS 25
_netchesszx_session_peer_ready_state: DEFB 0
_netchesszx_session_role: DEFB 0
_netchesszx_transport: DEFB 0
_net_uart_direct_idle_ticks: DEFB 0
sched: DEFS 7
pub_ret: DEFB 0
hello_ret: DEFB 0
post_active: DEFB 0
post_peer: DEFB 0
post_transport: DEFB 0
case_count: DEFB 0
script: DEFS {BATCH * len(FIELDS)}
"""

# (pattern, replacement) on the ASM: each mutant must change some record.
MUTANTS = (
    (r"(sub\s+)1(\s+sbc\s+a,a)", r"\g<1>2\2"),
    (r"(sbc\s+a,a\s+)neg", r"\g<1>nop"),
    (r"(dec\s+a\s+or\s+c\s+jr\s+)nz(,session_rn_mqtt_rest)", r"\g<1>z\2"),
    (r"(cp\s+b\s+jr\s+)z(,session_rn_mqtt_rest)", r"\g<1>nz\2"),
    (r"(jr\s+)z(,session_rn_mqtt_due)", r"\g<1>nz\2"),
    (r"(ld\s+\(de\),a\s+jr\s+)nz(,session_rn_direct\s)", r"\g<1>z\2"),
    (r"(ld\s+l,)b", r"\g<1>c"),
    (r"(ld\s+a,)200(\s+jr\s+session_rn_mqtt_set)", r"\g<1>199\2"),
    (r"(or\s+c\s+ld\s+a,)200", r"\g<1>201"),
    (r"(jr\s+)z(,session_rn_mqtt_set\s+xor)", r"\g<1>nz\2"),
    (r"inc\s+de(\s+ld\s+a,\(_netchesszx_transport\))", r"nop\1"),
    (r"(dec\s+a\s+jr\s+)z(,session_rn_direct_rest)", r"\g<1>nz\2"),
    (r"(or\s+\(hl\)\s+jr\s+)nz(,session_rn_direct_rest)", r"\g<1>z\2"),
    (r"(jr\s+)z(,session_rn_direct_due)", r"\g<1>nz\2"),
    (r"(jr\s+)nz(,session_rn_done)", r"\g<1>z\2"),
    (r"(session_rn_done:\s+ld\s+l,)1", r"\g<1>0"),
    (r"(call\s+_handle_opponent_disconnected\s+ld\s+l,)0", r"\g<1>1"),
    (
        r"ld\s+a,\(_netchesszx_session_state\+11\)"
        r"(\s+ld\s+hl,_netchesszx_session_peer_ready_state)",
        r"xor\ta\1",
    ),
    (r"inc\s+hl(\s+or\s+\(hl\)\s+ld\s+c,a)", r"nop\1"),
    (r"(jr\s+session_rn_direct_set\s+session_rn_direct_rest:\s+)xor\s+a", r"\g<1>nop"),
)


def cases() -> list[bytes]:
    out = []
    for (
        role,
        transport,
        active,
        over,
        peer,
        w_mqtt,
        w_direct,
        pub,
        hello,
    ) in itertools.product(
        (0, 1, 2),
        (0, 1, 2),
        (0, 1),
        (0, 1),
        (0, 1, 2),
        (0, 1, 2, 200),
        (0, 1, 2),
        (0, 1),
        (0, 1),
    ):
        base = (role, transport, active, over, peer, w_mqtt, w_direct, pub, hello, 90)
        out.append(bytes(base + (active, peer, transport)))
        # SETUP leaves DIRECT with no game and no peer: the HELLO block runs.
        out.append(bytes(base + (active ^ 1, peer ^ 1, transport ^ 1)))
    return out


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(
        SOURCE,
        (ENTRY,),
        defines + APP_DEFINES + (f"-DSESSION_REANNOUNCE_ASM={native}",),
        tmp,
    )
    if native:
        assert "session_rn_lost" in body, "SDCC build did not take the ASM path"
        return body
    assert "session_rn_lost" not in body
    return body.replace(f"_{ENTRY}:", "_session_reannounce_reference:")


def run(tmp: Path, name: str, defines, native: str, reference: str, inputs):
    """Per case: (ASM record, C record)."""
    vector = Vector(
        tmp,
        name,
        HARNESS + native + reference + helpers(),
        [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"],
    )
    assert len(vector.original) + 0x8000 < LOG, "vector overlaps its log"
    out = []
    for start in range(0, len(inputs), BATCH):
        batch = inputs[start : start + BATCH]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(batch))

        ram = vector.run(seed, counter=400_000_000).ram
        for index in range(len(batch)):
            at = LOG + index * 2 * RECORD
            out.append((ram[at : at + RECORD], ram[at + RECORD : at + 2 * RECORD]))
    return vector, out


def differs(pairs) -> int | None:
    for index, (got, want) in enumerate(pairs):
        if got[:16] != want[:16]:
            return index
        if int.from_bytes(got[16:], "little") < int.from_bytes(want[16:], "little"):
            return index
    return None


def run_target(label: str, defines, native: str, reference: str, inputs) -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_reannounce_") as name:
        tmp = Path(name)
        vector, pairs = run(tmp, "reannounce", defines, native, reference, inputs)
        bad = differs(pairs)
        assert bad is None, (
            label,
            inputs[bad].hex(),
            pairs[bad][0].hex(),
            pairs[bad][1].hex(),
        )
        calls = b"".join(want[:8] for _, want in pairs)
        counts = [calls.count(tag) for tag in (b"P", b"Q", b"H", b"D")]
        assert min(counts) > 50, (label, counts)
        size = vector.address("_session_reannounce_reference") - vector.address(
            f"_{ENTRY}"
        )
        probe = inputs[::3]
        for n, (pattern, repl) in enumerate(MUTANTS):
            mutated, count = re.subn(pattern, repl, native, count=1)
            assert count == 1, ("mutant pattern missing", pattern)
            _, got = run(tmp, f"mutant{n}", defines, mutated, reference, probe)
            assert differs(got) is not None, f"{label}: mutant {pattern!r} survived"
    print(
        f"[OK] {label} presence re-announce: ASM = C on {len(inputs)} cases, "
        f"stack no deeper, {len(MUTANTS)} mutants caught; ASM {size} B"
    )


def main() -> None:
    targets = [(label, defines) for label, _next, defines in TARGETS]
    inputs = cases()
    # app.c takes minutes per compile: build every target and variant at once.
    with tempfile.TemporaryDirectory(prefix="c2asm_reannounce_cc_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=2 * len(targets)) as pool:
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


if __name__ == "__main__":
    main()
