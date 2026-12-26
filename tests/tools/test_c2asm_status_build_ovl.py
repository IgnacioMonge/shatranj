#!/usr/bin/env python3
"""Run status_phase_ovl (src/spectrum/overlay/status_ovl.c, MENU_LOGIC) with
the phase line built by the hand-written Z80 of Classic and Next and by its
C (STATUS_ASM_KERNELS=0), over every phase, platform and session identity,
peer names around the reserved engine name, empty fields and addresses long
enough to cut the 53-character line anywhere. Both must make the same calls
(last IP, peer ready, set status) in the same order, return the same value
and leave the same line and guard bytes. The ASM may not reach deeper into
the stack than the C, and seeded mutants of the ASM must fail."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from asm_harness import ROOT

SOURCE = ROOT / "src/spectrum/overlay/status_ovl.c"
GUARD = 3  # bytes logged on each side of the 54-byte line
SPAN = 54 + 2 * GUARD
TAIL = 4 + SPAN  # return, context change, lowest stack address, line
CASES_PER_RUN = 150
STACK_LOW = 0xFE00  # sentinel page under the harness stack

OPS = r"""
op_table:
    DEFW op_case

; DEFB status, transport, role, peer ready; DEFW last IP, host, code, peer, port
op_case:
    call fetch
    ld (ctx), a
    ld (ctx_copy), a
    and 7
    add a, 12
    ld (_netchesszx_cpu_level), a
    call fetch
    ld (_netchesszx_transport), a
    call fetch
    ld (_netchesszx_session_role), a
    call fetch
    ld (ready), a
    call fetch_word
    ld (last_ip), de
    call fetch_word
    ld hl, _netchesszx_direct_host
    call copy_text
    call fetch_word
    ld hl, _netchesszx_mqtt_code
    call copy_text
    call fetch_word
    push de
    ld hl, PLAYER
    call copy_text
    pop de
    ld hl, PEER
    call copy_text
    call fetch_word
    ld (_netchesszx_direct_port), de
    ld hl, LINE_AT - GUARD
    ld b, SPAN
seed_line:
    ld (hl), 0xa5
    inc hl
    djnz seed_line
    ld hl, STACK_LOW
    ld b, 0
seed_stack:
    ld (hl), 0xa5
    inc hl
    djnz seed_stack
    ld hl, ctx
    ld bc, 0x5555
    ld de, 0x6666
    ld a, 0x77
    call _status_phase_ovl
    ld c, l
    ld hl, STACK_LOW
scan_stack:
    ld a, (hl)
    cp 0xa5
    jr nz, scanned
    inc l
    jr nz, scan_stack
scanned:
    ex de, hl
    ld a, 'E'
    call log_a
    ld a, c
    call log_a
    ld a, (ctx)             ; the context must come back unchanged
    ld hl, ctx_copy
    xor (hl)
    call log_a
    ex de, hl
    call log_hl
    ld hl, LINE_AT - GUARD
    ld b, SPAN
    call log_block
    jp next_op

copy_text:
    ld a, (de)
    ld (hl), a
    inc de
    inc hl
    or a
    jr nz, copy_text
    ret

; Stubs: log the call and return with every other register changed.
_spectrum_net_last_ip:
    ld a, 'I'
    call log_a
    ld hl, (last_ip)
    jr trash
_netchesszx_session_peer_ready:
    ld a, 'R'
    call log_a
    ld a, (ready)
    ld l, a
    ld h, 0x77
    jr trash
_spectrum_gui_set_status:
    ld a, 'S'
    call log_a
    call log_hl
    ld hl, 0xdead
trash:
    ld bc, 0xdead
    ld de, 0xbeef
    ld a, 0x5a
    or a
    ret

ctx: DEFB 0
ctx_copy: DEFB 0
ready: DEFB 0
last_ip: DEFW 0
_netchesszx_cpu_level: DEFB 0
_netchesszx_transport: DEFB 0
_netchesszx_session_role: DEFB 0
_netchesszx_direct_port: DEFW 0
_netchesszx_direct_host: DEFS 64
_netchesszx_mqtt_code: DEFS 64
s_empty: DEFB 0
s_ip: DEFM "192.168.1.7", 0
s_host: DEFM "10.0.0.2", 0
s_room: DEFM "ROOM1", 0
s_code16: DEFM "ABCDEFGHIJKLMNOP", 0
s_code18: DEFM "ABCDEFGHIJKLMNOPQR", 0
s_long: DEFM "abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWX"
s_long_end: DEFB 0
s_bot: DEFM "STOCKFISH", 0
s_bot2: DEFM "STOCKFISH2", 0
s_bot8: DEFM "STOCKFIS", 0
"""

PEERS = ("s_bot", "s_bot2", "s_bot8", "s_empty")
IDS = (0, 1, 2, 0xFF)  # transport and role: only MQTT 1 and host 0 count
SPCX = 6

# (pattern, replacement) inside the code of status_build_phase: each mutant
# must change some record.
MUTANTS = (
    (r"(and\s+)7(\s+ld\s+de,spb_connection)", r"\g<1>15\2"),
    (r"(jr\s+)z(,spb_or_dash\s+ld\s+de,spb_game)", r"\g<1>nz\2"),
    (r"(ld\s+de,spb_game\s+)dec(\s+a)", r"\g<1>inc\2"),
    (r"(jr\s+)z(,spb_or_dash\s+cp)", r"\g<1>nz\2"),
    (r"(cp\s+)4(\s+ret)", r"\g<1>5\2"),
    (r"(ret\s+)nc(\s+ld\s+b,a)", r"\g<1>c\2"),
    (r"(ld\s+\(hl\),)0(\s+ld\s+a,c)", r"\g<1>32\2"),
    (r"(bit\s+7,c\s+jr\s+)z", r"\g<1>nz"),
    (r"(ld\s+de,_netchesszx_)mqtt_code", r"\g<1>direct_host"),
    (r"(bit\s+6,c\s+jr\s+)z(,spb_host)", r"\g<1>nz\2"),
    (r"(_status_line_ovl \+ )49", r"\g<1>50"),
    (r"(0xff\)\s+jr\s+)nc(,spb_role)", r"\g<1>c\2"),
    (r"(bit\s+6,c\s+jr\s+)nz", r"\g<1>z"),
    (r"djnz(\s+spb_connected)", r"jr\1"),
    (r"(and\s+)0xc0", r"\g<1>0x80"),
    (r"(cp\s+)0x40", r"\g<1>0xc0"),
    (r"(jr\s+)nz(,spb_append\s+ld\s+de,spb_dash)", r"\g<1>z\2"),
    (r"(_status_line_ovl \+ )53", r"\g<1>52"),
    (r"ld\s+a,0(\s+jr\s+nc,spb_put)", r"ld a,(de)\1"),
    (r"(jr\s+)nc(,spb_put)", r"\g<1>c\2"),
    (r"djnz(\s+spb_vs)", r"jr\1"),
    (r"(or\s+a\s+jr\s+)z(,spb_append\s+spb_vs:)", r"\g<1>nz\2"),
    (r"(rrca\s+)rrca\s+(rrca)", r"\1\2"),
    (r"(and\s+)7(\s+inc\s+a)", r"\g<1>3\2"),
    (r"(ld\s+de,spb_codes)", r"\1 + 1"),
    (r"(jr\s+)nz(,spb_skip)", r"\g<1>z\2"),
    (r"(spb_bot \+ )2", r"\g<1>1"),
    (r"(ret\s+)z(\s+ld\s+de,spb_bot)", r"\g<1>nz\2"),
)


def case(
    status,
    transport=1,
    role=1,
    ready=1,
    ip="s_ip",
    host="s_host",
    code="s_room",
    peer="s_empty",
    port=4000,
) -> str:
    return (
        f"    DEFB 1, {status}, {transport}, {role}, {ready}\n"
        f"    DEFW {ip}, {host}, {code}, {peer}, {port}"
    )


def cases() -> tuple[list[str], list[str]]:
    """Every case, and the sample the mutants run on."""
    ident, lengths, rooms, platforms = [], [], [], []
    n = 0
    for phase in range(8):
        for high in (0, 0x40, 0x80, 0xC0):
            for transport in IDS:
                for role in IDS:
                    ident.append(
                        case(
                            high | (n % 8) << 3 | phase,
                            transport,
                            role,
                            (0, 1, 0x80)[n % 3],
                            "s_empty" if n % 5 == 0 else "s_ip",
                            "s_empty" if n % 7 == 0 else "s_host",
                            "s_empty" if n % 6 == 0 else "s_room",
                            PEERS[n % 4],
                            (4000, 0, 65535, 9)[n // 2 % 4],
                        )
                    )
                    n += 1
    # Host (last IP) and guest (typed host) addresses of every length: the
    # port fits, just fits or is dropped, and the line is cut anywhere.
    for size in range(51):
        for phase in (2, 4):
            for role in (0, 1):
                text = f"s_long_end - {size}"
                lengths.append(
                    case(
                        SPCX << 3 | phase,
                        0,
                        role,
                        1,
                        text,
                        text,
                        peer="s_bot",
                        port=65535 if size % 2 else 7,
                    )
                )
    for size in range(46):
        rooms.append(case(SPCX << 3 | 4, code=f"s_long_end - {size}", peer="s_bot"))
    # 53 characters exactly, then 55 cut to 53.
    rooms.append(case(SPCX << 3 | 4, code="s_code16", peer="s_bot"))
    rooms.append(case(SPCX << 3 | 4, code="s_code18", peer="s_bot"))
    for platform in range(8):
        for peer in PEERS:
            platforms.append(case(platform << 3 | 4, 1, 0, peer=peer))
    probe = (
        ident[::3]
        + [
            c
            for i, c in enumerate(lengths)
            if i // 4 in (0, 38, 39, 40, 41, 45, 46, 50)
        ]
        + rooms[16:19]
        + rooms[-2:]
        + platforms
    )
    return ident + lengths + rooms + platforms, probe


def records(log: bytes) -> list[tuple[bytes, bytes, int]]:
    """Per case: calls, state after the call, lowest stack address."""
    out, pos = [], 0
    while pos < len(log):
        start = pos
        while log[pos] != ord("E"):
            assert log[pos] in b"IRS", (pos, log[pos])
            pos += 3 if log[pos] == ord("S") else 1
        tail = log[pos + 1 : pos + 1 + TAIL]
        assert len(tail) == TAIL, pos
        out.append(
            (log[start:pos], tail[:2] + tail[4:], int.from_bytes(tail[2:4], "little"))
        )
        pos += 1 + TAIL
    return out


def run(tmp: Path, name: str, module: str, where: dict[str, int], chunk: list[str]):
    harness = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nLINE_AT EQU 0x{where['line']:04x}\n"
        f"PLAYER EQU 0x{where['player']:04x}\n"
        f"PEER EQU 0x{where['peer']:04x}\nGUARD EQU {GUARD}\nSPAN EQU {SPAN}\n"
        f"STACK_LOW EQU 0x{STACK_LOW:04x}\n"
        + INTERPRETER
        + OPS
        + "script:\n"
        + "\n".join(chunk)
        + "\n    DEFB 0\n"
    )
    recs = records(link_and_run(tmp, name, module, harness, (), ("_status_phase_ovl",)))
    assert len(recs) == len(chunk), (name, len(recs), len(chunk))
    return recs


def compare(asm: list, c: list, where: str) -> None:
    assert len(asm) == len(c), (where, len(asm), len(c))
    for index, (got, want) in enumerate(zip(asm, c)):
        assert got[:2] == want[:2], (
            where,
            index,
            got[0],
            want[0],
            got[1].hex(),
            want[1].hex(),
        )
        assert got[2] >= want[2], (where, index, hex(got[2]), hex(want[2]))
        assert want[1][:2] == b"\x01\x00", (where, index)


def check_reach(recs: list, label: str) -> None:
    """The cases reach every tail, both kinds of cut and both calls."""
    engine = b"CX+1.0" if label == "Next" else b"CX1.0"
    lines = [state[2 + GUARD :].split(b"\0")[0] for _, state, _ in recs]
    for text in (
        b"CONNECTION SETUP",
        b"GAME SETUP",
        b"SHATRANJ (" + engine + b" LEVEL 1) VS STOCKFISH",
        b" - LISTENING",
        b" - CONNECTING",
        b" - WAITING",
        b" VS ?",
        b" VS SPCX",
        b"SPCX: STOCKFISH",
        b"MQTT ROOM -",
        b"DIRECT -:",
        b":65535 (",
        b":0 (",
    ):
        assert any(text in line for line in lines), text
    assert b"" in lines and max(map(len, lines)) == 53
    assert any(len(line) == 53 and b":" == line[-1:] for line in lines)
    calls = b"".join(events for events, _, _ in recs)
    assert calls.count(b"I") > 50 and calls.count(b"R") > 50, calls


def run_target(label: str, defines: tuple[str, ...]) -> None:
    script, probe = cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_status_build_") as name:
        tmp = Path(name)
        asm = compile_module(SOURCE, tmp / "asm.asm", defines)
        c = compile_module(SOURCE, tmp / "c.asm", (*defines, "-DSTATUS_ASM_KERNELS=0"))
        assert "spb_append:" in asm and "_status_append:" not in asm
        assert "spb_append:" not in c and "_status_append:" in c
        where = {
            key: int(
                re.search(rf"defc {symbol}\s*=\s*(0x[0-9a-fA-F]+)", asm).group(1), 16
            )
            for key, symbol in (
                ("line", "_status_line_ovl"),
                ("peer", "_smh_peer_name"),
                ("player", "_smh_player_name"),
            )
        }
        want_all = []
        for start in range(0, len(script), CASES_PER_RUN):
            chunk = script[start : start + CASES_PER_RUN]
            got = run(tmp, f"asm{start}", asm, where, chunk)
            want = run(tmp, f"c{start}", c, where, chunk)
            compare(got, want, f"{label} cases {start}+")
            want_all += want
        check_reach(want_all, label)
        head, body = asm.split("_status_build_phase:", 1)
        code, data = body.split("spb_connection:", 1)
        want = [
            run(tmp, f"c_probe{start}", c, where, probe[start : start + CASES_PER_RUN])
            for start in range(0, len(probe), CASES_PER_RUN)
        ]
        for n, (pattern, repl) in enumerate(MUTANTS):
            assert len(re.findall(pattern, code)) == 1, ("mutant pattern", pattern)
            mutated = re.sub(pattern, repl, code)
            module = head + "_status_build_phase:" + mutated + "spb_connection:" + data
            try:
                for index, start in enumerate(range(0, len(probe), CASES_PER_RUN)):
                    # Only a changed record kills a mutant: one that fails to
                    # assemble or traps fails the vector.
                    got = run(
                        tmp,
                        f"mutant{n}_{start}",
                        module,
                        where,
                        probe[start : start + CASES_PER_RUN],
                    )
                    compare(got, want[index], "mutant")
            except AssertionError as error:
                if error.args and error.args[0][:1] == ("mutant",):
                    continue
                raise
            raise AssertionError(f"{label}: mutant {pattern!r} survived")
    print(
        f"[OK] {label} STATUS phase line: ASM = C on {len(script)} cases, "
        f"stack no deeper, {len(MUTANTS)} mutants caught"
    )


def main() -> None:
    run_target("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",))
    run_target("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"))


if __name__ == "__main__":
    main()
