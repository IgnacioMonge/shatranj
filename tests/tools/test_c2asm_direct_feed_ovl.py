#!/usr/bin/env python3
"""Run the DIRECT receive kernels of direct_ovl.c on a Z80.

The overlay source is compiled twice with the production SDCC flags: once
with its ASM kernels and once with DIRECT_ASM_KERNELS=0, the C reference.
One byte-code script drives both builds through the real entry points (the
UART byte feed, the +IPD header parser, the dequeue path and, on
SpectraNext, the scratch drain). The two logs must match byte for byte, and
the ASM log must also meet the expectations of tests/spectrum/test_direct_ipd.c.
SpectraNext needs its driver headers: set SPXN_DIR, or the layout is skipped.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_spectrum_asm_vectors import ROOT

SOURCE = ROOT / "src/spectrum/overlay/direct_ovl.c"
TIMEOUT = 0xFD  # (uint8_t)SPECTRUM_NET_READ_TIMEOUT
OUT_SIZE = 50
OP_END, OP_FEED, OP_DEQ, OP_SNAP, OP_POKE, OP_LINE, OP_RESET = range(7)
OP_FEEDP, OP_SLOTS, OP_FILL, OP_SCR, OP_DRAIN = range(7, 12)

# Classic and Next share the AT/+IPD branch; only the spill moves.
CLASSIC_STATE = (
    "_direct_rx_link",
    "_direct_rx_link2",
    "_active_link",
    "_line_pos",
    "_direct_rx_count",
    "_direct_rx_head",
    "_direct_rx_payload_len",
    "_direct_ipd_remaining",
    "_direct_ipd_remaining_hi",
    "_direct_ipd_accept",
    "_direct_ipd_link",
    "_direct_link_closed",
    "_direct_peer_valid",
    "_direct_intruder_link",
)
SPXN_STATE = (
    "_active_link",
    "_direct_rx_count",
    "_direct_rx_head",
    "_direct_rx_payload_len",
    "_direct_rx_discard",
    "_direct_link_closed",
)

DEQ_OP = r"""
; DEFB cap: dequeue into out_buf and log link + OUT_SIZE bytes.
op_deq:
    call fetch
    ld (deq_ctx + 2), a
    ld hl, out_buf
    ld (deq_ctx), hl
    ld b, OUT_SIZE
deq_fill:
    ld (hl), 0xa5
    inc hl
    djnz deq_fill
    ld hl, deq_ctx
    call _direct_read_payload_ovl
    ld a, l
    call log_a
    call check_ixiy
    ld hl, out_buf
    ld b, OUT_SIZE
    call log_block
    jp next_op

_spectrum_overlay_context:
deq_ctx: DEFS 3
out_buf: DEFS OUT_SIZE
"""

CLASSIC_OPS = r"""
op_table:
    DEFW op_feed, op_deq, op_snap, op_poke, op_line, op_reset
    DEFW op_feedp, op_slots, op_fill

; DEFB n, bytes: each byte through direct_feed_uart_byte_ovl, rc logged.
op_feed:
    call fetch
    ld b, a
feed_loop:
    push bc
    call fetch
    ld l, a
    push af
    inc sp
    call _direct_feed_uart_byte_ovl
    inc sp
    ld a, l
    call log_a
    call check_ixiy
    pop bc
    djnz feed_loop
    jp next_op

; DEFB byte: direct_feed_payload_byte_ovl (L and stack carry the byte).
op_feedp:
    call fetch
    ld l, a
    push af
    inc sp
    call _direct_feed_payload_byte_ovl
    inc sp
    ld a, l
    call log_a
    call check_ixiy
    jp next_op

; DEFB n, bytes: copy to line_buf + NUL, parse the +IPD header, log rc.
op_line:
    call fetch
    ld b, a
    ld de, _line_buf
line_copy:
    call fetch
    ld (de), a
    inc de
    djnz line_copy
    xor a
    ld (de), a
    call _direct_parse_ipd_header_ovl
    ld a, l
    call log_a
    call check_ixiy
    jp next_op

op_slots:
    call _direct_tail_slot_ovl
    ld a, l
    call log_a
    call _direct_tail_payload_ovl
    call log_hl
    ld l, 0
    call _direct_payload_slot_ovl
    call log_hl
    ld l, 1
    call _direct_payload_slot_ovl
    call log_hl
    ld l, 2
    call _direct_payload_slot_ovl
    call log_hl
    call check_ixiy
    jp next_op

op_reset:
    ld hl, state_vars
    ld b, state_end - state_vars
reset_loop:
    ld (hl), 0
    inc hl
    djnz reset_loop
    ld a, 0xff
    ld (_direct_intruder_link), a
    call _reset_line_buf
    jp next_op

op_snap:
    ld hl, state_vars
    ld b, state_end - state_vars
    call log_block
    ld hl, _direct_rx_payload
    ld b, 48
    call log_block
    ld hl, _direct_rx_payload2
    ld b, 48
    call log_block
    ld hl, SPILL
    ld b, 49
    call log_block
    ld hl, _line_buf
    ld b, 48
    call log_block
    jp next_op

; esp_at.c: line_pos = 0; memset(line_buf, 0, 6).
_reset_line_buf:
    xor a
    ld (_line_pos), a
    ld hl, _line_buf
    ld b, 6
rlb_loop:
    ld (hl), a
    inc hl
    djnz rlb_loop
    ret

_spectrum_uart_ready:
_spectrum_key_poll:
    ld l, 0
_net_wait_frame:
    ret

state_vars:
_direct_rx_link: DEFB 0
_direct_rx_link2: DEFB 0
_active_link: DEFB 0
_line_pos: DEFB 0
_direct_rx_count: DEFB 0
_direct_rx_head: DEFB 0
_direct_rx_payload_len: DEFB 0
_direct_ipd_remaining: DEFW 0
_direct_ipd_accept: DEFB 0
_direct_ipd_link: DEFB 0
_direct_link_closed: DEFB 0
_direct_peer_valid: DEFB 0
_direct_intruder_link: DEFB 0
state_end:
_line_buf: DEFS 48
_direct_rx_payload: DEFS 48
_direct_rx_payload2: DEFS 48
"""

SPXN_OPS = r"""
op_table:
    DEFW 0, op_deq, op_snap, op_poke, 0, op_reset
    DEFW 0, op_slots, op_fill, op_scr, op_drain

; DEFB n, bytes: copy to the pending recv scratch.
op_scr:
    call fetch
    ld b, a
    ld de, 0x652d
scr_copy:
    call fetch
    ld (de), a
    inc de
    djnz scr_copy
    jp next_op

; DEFB cursor, length: spxn_direct_drain_scratch_ovl.
op_drain:
    call fetch
    ld c, a
    call fetch
    ld b, a
    push bc
    call _spxn_direct_drain_scratch_ovl
    pop af
    call check_ixiy
    jp next_op

op_slots:
    ld c, 0
slots_loop:
    ld l, c
    ld a, c
    push bc
    push af
    inc sp
    call _spxn_direct_slot_ovl
    inc sp
    call log_hl
    pop bc
    inc c
    ld a, c
    cp 3
    jr nz, slots_loop
    call check_ixiy
    jp next_op

op_reset:
    ld hl, state_vars
    ld b, state_end - state_vars
reset_loop:
    ld (hl), 0
    inc hl
    djnz reset_loop
    ld hl, 0
    ld (0x652b), hl
    jp next_op

op_snap:
    ld hl, state_vars
    ld b, state_end - state_vars
    call log_block
    ld hl, 0x652b
    ld b, 2
    call log_block
    ld hl, _direct_rx_payload
    ld b, 48
    call log_block
    ld hl, _direct_rx_payload2
    ld b, 48
    call log_block
    ld hl, SPILL
    ld b, 49
    call log_block
    jp next_op

_spxn_poll:
    ld hl, 0
_net_wait_frame:
    ret

state_vars:
_active_link: DEFB 0
_direct_rx_count: DEFB 0
_direct_rx_head: DEFB 0
_direct_rx_payload_len: DEFB 0
_direct_rx_discard: DEFB 0
_direct_link_closed: DEFB 0
state_end:
_direct_rx_payload: DEFS 48
_direct_rx_payload2: DEFS 48
"""


class Script:
    """Byte-code ops plus the shape of the log each op appends."""

    def __init__(self, state: tuple[str, ...], snap_extra: tuple[tuple[str, int], ...]):
        self.lines: list[str] = []
        self.shape: list[tuple[str, str | None, int]] = []
        self.state = state
        self.snap_extra = snap_extra

    def _emit(self, *values: int | str) -> None:
        self.lines.append("    DEFB " + ", ".join(str(v) for v in values))

    def _record(self, kind: str, tag: str | None, size: int) -> None:
        self.shape.append((kind, tag, size))

    def reset(self) -> None:
        self._emit(OP_RESET)

    def poke(self, symbol: str, value: int) -> None:
        self.lines.append(f"    DEFB {OP_POKE}\n    DEFW {symbol}\n    DEFB {value}")

    def fill(self, symbol: str, count: int, value: int) -> None:
        self.lines.append(
            f"    DEFB {OP_FILL}\n    DEFW {symbol}\n    DEFB {count}, {value}"
        )

    def feed(self, data: bytes | str, tag: str | None = None) -> None:
        data = data.encode("latin-1") if isinstance(data, str) else data
        for start in range(0, len(data), 200):
            chunk = data[start : start + 200]
            self._emit(OP_FEED, len(chunk), *chunk)
            self._record("feed", tag, len(chunk))

    def feedp(self, byte: int, tag: str | None = None) -> None:
        self._emit(OP_FEEDP, byte)
        self._record("rc", tag, 1)

    def line(self, text: str, tag: str | None = None) -> None:
        self._emit(OP_LINE, len(text), *text.encode("latin-1"))
        self._record("rc", tag, 1)

    def deq(self, tag: str | None = None, cap: int = 48) -> None:
        self._emit(OP_DEQ, cap)
        self._record("deq", tag, 1 + OUT_SIZE)

    def slots(self, tag: str | None = None, size: int = 9) -> None:
        self._emit(OP_SLOTS)
        self._record("slots", tag, size)

    def snap(self, tag: str | None = None) -> None:
        self._emit(OP_SNAP)
        size = len(self.state) + sum(n for _, n in self.snap_extra)
        self._record("snap", tag, size)

    def scratch(self, data: bytes | str) -> None:
        data = data.encode("latin-1") if isinstance(data, str) else data
        self._emit(OP_SCR, len(data), *data)

    def drain(self, cursor: int, length: int) -> None:
        self._emit(OP_DRAIN, cursor, length)

    def source(self) -> str:
        return "script:\n" + "\n".join(self.lines) + f"\n    DEFB {OP_END}\n"

    def parse(self, log: bytes) -> dict[str, list]:
        records: dict[str, list] = {}
        pos = 0
        for kind, tag, size in self.shape:
            chunk = log[pos : pos + size]
            pos += size
            if tag is None:
                continue
            if kind == "snap":
                state = dict(zip(self.state, chunk))
                at = len(self.state)
                for name, n in self.snap_extra:
                    state[name] = bytes(chunk[at : at + n])
                    at += n
                value: object = state
            elif kind == "deq":
                out = bytes(chunk[1:])
                value = (chunk[0], out[: out.index(0)] if 0 in out else out)
            elif kind in ("rc",):
                value = chunk[0]
            else:
                value = bytes(chunk)
            records.setdefault(tag, []).append(value)
        assert pos == len(log), (pos, len(log))
        return records


def classic_script() -> Script:
    s = Script(
        CLASSIC_STATE,
        (("slot0", 48), ("slot1", 48), ("spill", 49), ("line", 48)),
    )
    l1 = "RS00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    l2 = "RS01 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"
    s.reset()
    s.feed(f"+IPD,0,72:{l1}\n{l2}\n", "coalesced_rc")
    s.snap("coalesced")
    for _ in range(3):
        s.deq("coalesced_deq")

    s.reset()
    s.feed("+IPD,0,14:ONE\nTWO\nTHREE\n")
    for _ in range(3):
        s.deq("three_deq")

    for head in range(3):
        s.reset()
        s.poke("_direct_rx_head", head)
        s.feed("+IPD,0,19:HELLO DIRECT GUEST\n")
        s.feed("+IPD,0,7:HELLO D")
        s.feed("+IPD,0,12:IRECT GUEST\n", f"dup_rc{head}")
        s.snap(f"dup_one{head}")
        s.feed("+IPD,0,40:HELLO DIRECT GUEST\nMACH NXT\nMNAME NEXTY\n")
        s.snap(f"dup_three{head}")
        s.slots(f"dup_slots{head}")
        for _ in range(4):
            s.deq(f"dup_deq{head}")

    s.reset()
    s.feed("+IPD,0,29:HELLO DIRECT HOST WHITE=HOST\n")
    s.feed("+IPD,0,30:HELLO DIRECT HOST WHITE=GUEST\n")
    s.snap("distinct")
    s.deq("distinct_deq")
    s.deq("distinct_deq")
    s.reset()
    s.feed("+IPD,0,19:HELLO DIRECT GUEST\n")
    s.feed("+IPD,0,5:PING\n")
    s.feed("+IPD,0,19:HELLO DIRECT GUEST\n")
    s.snap("distinct_nonadjacent")

    s.reset()
    s.poke("_active_link", 4)
    s.fill("SPILL", 49, 0xA5)
    s.feed("+IPD,4,2:A\n")
    s.feed("+IPD,4,2:B\n")
    s.feed("+IPD,4,48:" + "X" * 47 + "\n")
    s.snap("spill")
    for _ in range(3):
        s.deq("spill_deq")

    s.reset()
    s.feed("+IPD,0,20:RS00 AAAAAAAAAAAAAAA", "split_rc")
    s.snap("split_partial")
    s.feed("+IPD,0,16:AAAAAAAAAAAAAAA\n")
    s.snap("split_done")
    s.deq("split_deq")

    s.reset()
    s.poke("_active_link", 0xFF)
    s.feed("+IPD,0,13:HELLO DIRECT ")
    s.snap("xlink_partial")
    s.feed("+IPD,1,6:GUEST\n")
    s.snap("xlink_done")
    s.deq("xlink_deq")
    s.reset()
    s.feed("+IPD,0,5:PART1")
    s.feed("+IPD,1,6:GUEST\n")
    s.feed("+IPD,0,1:\n")
    s.snap("intruder_split")
    s.poke("_direct_intruder_link", 0xFF)
    s.deq("intruder_split_deq")

    s.reset()
    s.feed(b"+IPD,0,10:PING\0JUNK\n")
    s.snap("nul_ping")
    s.feed("+IPD,0,5:PONG\n")
    s.deq("nul_ping_deq")
    s.reset()
    s.feed("+IPD,0,41:RS00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
    s.feed(b"\0XXXX\n")
    s.snap("nul_restore")

    s.reset()
    s.feed(b"+IPD,0,4:BAD\0")
    s.snap("nul_block_end")
    s.feed("+IPD,0,8:DROP\nOK\n")
    s.snap("nul_cross")
    s.deq("nul_cross_deq")
    s.reset()
    s.feed("+IPD,0,48:" + "X" * 48)
    s.feed("+IPD,0,5:Y\nOK\n")
    s.snap("overflow_cross")
    s.deq("overflow_cross_deq")

    headers = (
        "+IPD,0,0:",
        "+IPD,0,2048:",
        "+IPD,7:",
        "+IPD,04,7:",
        "+IPD,4,7,1:",
        "+IPD,4,:",
        "+IPD,5,3:",
        "+IPD,260,7:",
        "+IPD,256,7:",
        "+IPD,0,2049:",
        "+IPD,0,65537:",
        "+IPD,0,65536:",
        "+IPD,:",
        "+IPD,0,7",
        "+IPD,a",
        "+IPD,0,1;",
        "+IPD,1,1:",
    )
    for text in headers:
        s.reset()
        s.line(text, "hdr_rc")
        s.snap("hdr")
    # Header state paths: intruder, link change with a partial or a
    # discarded line, and the rejected-block link keep.
    for active, link0, accept, length, text in (
        (0, 0, 0, 0, "+IPD,2,5:"),
        (0xFF, 1, 1, 3, "+IPD,2,5:"),
        (0xFF, 1, 3, 0, "+IPD,2,5:"),
        (0xFF, 2, 3, 0, "+IPD,2,5:"),
        (0, 1, 2, 0, "+IPD,3,5:"),
        (0, 1, 0, 0, "+IPD,3,5:"),
        (0, 1, 0, 4, "+IPD,3,5:"),
        (1, 1, 2, 4, "+IPD,1,5:"),
    ):
        s.reset()
        s.poke("_active_link", active)
        s.poke("_direct_ipd_link", link0)
        s.poke("_direct_ipd_accept", accept)
        s.poke("_direct_rx_payload_len", length)
        s.line(text, "state_rc")
        s.snap("state")

    s.reset()
    s.feed("+IPD,0,9:LINE1\nPAR")
    s.snap("partial_one")
    s.deq("partial_deq")
    s.feed("+IPD,0,3:T1\n")
    s.deq("partial_deq")

    s.reset()
    s.feed("+IPD,0,8:A\nB\nC\nD\n")
    s.snap("full")
    s.feed("+IPD,0,2:E\n")
    s.snap("full_after")
    for _ in range(3):
        s.deq("full_deq")
    s.feed("+IPD,0,2:F\n")
    s.deq("full_deq")

    s.reset()
    s.feed("+IPD,0,6:AB\r\nC", "cr_rc")
    s.snap("cr")
    s.reset()
    s.feed("+IPD,0,3:AB\r")
    s.snap("cr_end")
    s.feed("+IPD,0,1:\n")
    s.deq("cr_end_deq")

    s.reset()
    s.feed("+IPD,2,5:EVIL\n")
    s.snap("intruder")
    s.feed("+IPD,0,5:GOOD\n")
    s.poke("_direct_intruder_link", 0xFF)
    s.deq("intruder_deq")

    s.reset()
    s.poke("_direct_link_closed", 1)
    s.feed("+IPD,0,3:Z\n\n", "closed_rc")
    s.snap("closed")
    s.deq("closed_deq")

    s.reset()
    s.feed("+IPD,0,2:Q\n", "queued_rc")
    s.feed("+IPD,0,1:\n", "empty_rc")
    s.snap("empty")

    s.reset()
    s.poke("_direct_ipd_remaining", 2)
    s.feedp(ord("x"), "feedp_rc")
    s.snap("feedp_reject")
    s.feedp(ord("y"), "feedp_rc")
    s.snap("feedp_end")
    s.reset()
    s.poke("_direct_ipd_remaining", 1)
    s.poke("_direct_ipd_accept", 2)
    s.poke("_line_pos", 9)
    s.feedp(10, "feedp_rc")
    s.snap("feedp_discard_end")
    s.reset()
    s.poke("_direct_ipd_remaining", 3)
    s.poke("_direct_ipd_accept", 3)
    s.poke("_direct_rx_payload_len", 5)
    s.feedp(10, "feedp_rc")
    s.snap("feedp_discard_lf")

    for head, count in ((0, 0), (1, 1), (2, 2), (2, 1), (1, 2), (0, 3), (1, 0)):
        s.reset()
        s.poke("_direct_rx_head", head)
        s.poke("_direct_rx_count", count)
        s.slots("slots")
    return s


def spxn_script() -> Script:
    s = Script(
        SPXN_STATE, (("pending", 2), ("slot0", 48), ("slot1", 48), ("spill", 49))
    )
    s.reset()
    s.scratch("POLLIN\n")
    s.drain(0, 7)
    s.snap("pollin")
    s.deq("pollin_deq")

    s.reset()
    s.scratch("FRAG")
    s.drain(0, 4)
    s.snap("frag")
    s.scratch("MENT\n")
    s.drain(0, 5)
    s.deq("frag_deq")

    s.reset()
    s.scratch("ONE\nTWO\nTHREE\nFOUR\n")
    s.drain(0, 19)
    s.snap("fifo")
    for _ in range(5):
        s.deq("fifo_deq")
    s.snap("fifo_after")

    s.reset()
    s.scratch(b"A\r\nB\n")
    s.drain(0, 5)
    s.deq("cr_deq")
    s.deq("cr_deq")

    s.reset()
    s.scratch(b"AB\0CD\nEF\n")
    s.drain(0, 9)
    s.snap("nul")
    s.deq("nul_deq")

    s.reset()
    s.scratch("X" * 47 + "Y\nOK\n")
    s.drain(0, 52)
    s.snap("overflow")
    s.deq("overflow_deq")
    s.reset()
    s.poke("_direct_rx_head", 2)
    s.scratch("X" * 47 + "\n")
    s.drain(0, 48)
    s.snap("max")
    s.deq("max_deq")

    s.reset()
    s.scratch("\n\nA\n")
    s.drain(0, 4)
    s.snap("empty")

    s.reset()
    s.scratch("xxHI\n")
    s.drain(2, 3)
    s.snap("cursor")
    s.reset()
    s.drain(5, 0)
    s.snap("zero")
    s.reset()
    s.poke("_direct_rx_count", 3)
    s.drain(7, 9)
    s.snap("full")
    s.reset()
    s.poke("_direct_rx_discard", 1)
    s.poke("_direct_rx_payload_len", 6)
    s.scratch("JUNK\nOK\n")
    s.drain(0, 8)
    s.snap("discard")

    for head in range(3):
        s.reset()
        s.poke("_direct_rx_head", head)
        s.scratch("L1\nL2\nL3\nL4\n")
        s.drain(0, 12)
        s.snap(f"rotate{head}")
    s.slots("slots", 6)
    return s


def run_layout(
    label: str,
    defines: tuple[str, ...],
    spill: int,
    script: Script,
    ops: str,
    publics: tuple[str, ...],
) -> dict[str, list]:
    harness = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nOUT_SIZE EQU {OUT_SIZE}\nSPILL EQU 0x{spill:04x}\n"
        + INTERPRETER
        + ops
        + DEQ_OP
        + script.source()
    )
    logs = {}
    with tempfile.TemporaryDirectory(prefix="c2asm_direct_") as name:
        tmp = Path(name)
        for kind, extra in (("asm", ()), ("c", ("-DDIRECT_ASM_KERNELS=0",))):
            module = compile_module(SOURCE, tmp / f"direct_{kind}.asm", defines + extra)
            if kind == "asm":
                assert "_direct_queue_payload_ovl:" in module or "SPECTRANEXT" in label
            logs[kind] = link_and_run(
                tmp, kind, module, harness, publics, ("_direct_read_payload_ovl",)
            )
    assert logs["asm"] == logs["c"], f"{label}: ASM and C reference logs differ"
    return script.parse(logs["asm"])


def check_classic(r: dict[str, list], spill: int) -> None:
    def deqs(tag: str) -> list[tuple[int, bytes]]:
        return r[tag]

    l1 = b"RS00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    l2 = b"RS01 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"
    assert r["coalesced"][0]["_direct_rx_count"] == 2
    assert deqs("coalesced_deq") == [(0, l1), (0, l2), (TIMEOUT, b"\xa5" * OUT_SIZE)]
    assert [p for _, p in deqs("three_deq")] == [b"ONE", b"TWO", b"THREE"]
    for head in range(3):
        assert r[f"dup_one{head}"][0]["_direct_rx_count"] == 1
        assert r[f"dup_rc{head}"][0][-1] == 2, "duplicate HELLO still reports rc 2"
        assert r[f"dup_three{head}"][0]["_direct_rx_count"] == 3
        assert [p for _, p in deqs(f"dup_deq{head}")[:3]] == [
            b"HELLO DIRECT GUEST",
            b"MACH NXT",
            b"MNAME NEXTY",
        ]
        assert deqs(f"dup_deq{head}")[3][0] == TIMEOUT
    assert r["distinct"][0]["_direct_rx_count"] == 2
    assert [p for _, p in deqs("distinct_deq")] == [
        b"HELLO DIRECT HOST WHITE=HOST",
        b"HELLO DIRECT HOST WHITE=GUEST",
    ]
    assert r["distinct_nonadjacent"][0]["_direct_rx_count"] == 3
    snap = r["spill"][0]
    assert snap["spill"][47] == 0 and snap["spill"][48] == 4
    assert deqs("spill_deq") == [(4, b"A"), (4, b"B"), (4, b"X" * 47)]
    assert r["split_rc"][0][-1] == 0 and r["split_partial"][0]["_direct_rx_count"] == 0
    assert r["split_done"][0]["_direct_rx_count"] == 1
    assert deqs("split_deq") == [(0, l1)]
    assert r["xlink_partial"][0]["_direct_rx_count"] == 0
    assert r["xlink_done"][0]["_direct_rx_count"] == 1
    assert deqs("xlink_deq") == [(1, b"GUEST")]
    snap = r["intruder_split"][0]
    assert snap["_direct_rx_count"] == 1 and snap["_direct_intruder_link"] == 1
    assert deqs("intruder_split_deq") == [(0, b"PART1")]
    snap = r["nul_ping"][0]
    assert snap["_direct_rx_count"] == 0 and snap["_direct_rx_payload_len"] == 0
    assert deqs("nul_ping_deq") == [(0, b"PONG")]
    snap = r["nul_restore"][0]
    assert snap["_direct_rx_count"] == 0 and snap["_direct_rx_payload_len"] == 0
    snap = r["nul_block_end"][0]
    assert snap["_direct_ipd_accept"] == 2 and snap["_direct_ipd_remaining"] == 0
    assert r["nul_cross"][0]["_direct_rx_count"] == 1
    assert deqs("nul_cross_deq") == [(0, b"OK")]
    assert r["overflow_cross"][0]["_direct_rx_count"] == 1
    assert deqs("overflow_cross_deq") == [(0, b"OK")]
    hdr = list(zip(r["hdr_rc"], r["hdr"]))
    expect = (
        (0, None, None),
        (1, 0, 2048),
        (1, 0, 7),
        (1, 4, 7),
        (0, None, None),
        (0, None, None),
        (0, None, None),
        (1, 4, 7),
        (1, 0, 7),
        (0, None, None),
        (1, 0, 1),
        (0, None, None),
        (0, None, None),
        (0, None, None),
        (0, None, None),
        (0, None, None),
        (1, 1, 1),
    )
    for (rc, snap), (want_rc, link, length) in zip(hdr, expect):
        remaining = (
            snap["_direct_ipd_remaining"] | snap["_direct_ipd_remaining_hi"] << 8
        )
        assert rc == want_rc, (rc, want_rc)
        if rc:
            assert (snap["_direct_ipd_link"], remaining) == (link, length)
            # active_link is 0 after reset: any other link is an intruder.
            intruder = link != 0
            assert snap["_direct_ipd_accept"] == (0 if intruder else 1)
            assert snap["_direct_intruder_link"] == (link if intruder else 0xFF)
        else:
            assert remaining == 0 and snap["_direct_ipd_accept"] == 0
    states = [
        (
            s["_direct_ipd_accept"],
            s["_direct_ipd_link"],
            s["_direct_rx_payload_len"],
            s["_direct_intruder_link"],
        )
        for s in r["state"]
    ]
    assert all(rc == 1 for rc in r["state_rc"])
    assert states == [
        (0, 2, 0, 2),  # intruder: ACCEPT cleared, idle link follows
        (1, 2, 0, 0xFF),  # new link drops the partial line
        (1, 2, 0, 0xFF),  # new link ends the discarded line
        (3, 2, 0, 0xFF),  # same link keeps DISCARD_LINE
        (2, 1, 0, 3),  # rejected block while discarding keeps the link
        (0, 3, 0, 3),  # rejected block, idle: link follows
        (0, 1, 4, 3),  # rejected block with a partial keeps the link
        (3, 1, 4, 0xFF),  # active link, same id: state kept
    ], states
    assert r["partial_one"][0]["_direct_rx_count"] == 1
    assert deqs("partial_deq") == [(0, b"LINE1"), (0, b"PART1")]
    assert r["full"][0]["_direct_rx_count"] == 3
    assert r["full"][0]["_direct_ipd_accept"] == 0
    assert r["full_after"][0]["_direct_rx_count"] == 3
    assert deqs("full_deq") == [(0, b"A"), (0, b"B"), (0, b"C"), (0, b"F")]
    snap = r["cr"][0]
    assert r["cr_rc"][0][-1] == 0 and snap["_direct_rx_count"] == 1
    assert snap["_direct_rx_payload_len"] == 1
    snap = r["cr_end"][0]
    assert snap["_direct_ipd_accept"] == 0 and snap["_direct_rx_payload_len"] == 2
    assert deqs("cr_end_deq") == [(0, b"AB")]
    snap = r["intruder"][0]
    assert snap["_direct_intruder_link"] == 2 and snap["_direct_rx_count"] == 0
    assert deqs("intruder_deq") == [(0, b"GOOD")]
    assert set(r["closed_rc"][0][-3:]) == {3}
    assert deqs("closed_deq") == [(0, b"Z")]
    assert r["queued_rc"][0][-1] == 2 and r["empty_rc"][0][-1] == 2
    assert r["empty"][0]["_direct_rx_count"] == 1
    assert r["feedp_rc"] == [0, 0, 0, 0]
    assert r["feedp_reject"][0]["_direct_ipd_remaining"] == 1
    assert r["feedp_end"][0]["_direct_ipd_remaining"] == 0
    snap = r["feedp_discard_end"][0]
    assert snap["_direct_ipd_accept"] == 2 and snap["_line_pos"] == 0
    snap = r["feedp_discard_lf"][0]
    assert snap["_direct_ipd_accept"] == 1 and snap["_direct_rx_payload_len"] == 0
    for raw in r["slots"]:
        tail = raw[0]
        pointers = [int.from_bytes(raw[i : i + 2], "little") for i in (1, 3, 5, 7)]
        assert pointers[0] == pointers[1 + tail] and pointers[3] == spill
    assert [raw[0] for raw in r["slots"]] == [0, 2, 1, 0, 0, 0, 1]


def check_spxn(r: dict[str, list]) -> None:
    assert r["pollin_deq"] == [(0, b"POLLIN")]
    assert r["frag"][0]["_direct_rx_payload_len"] == 4
    assert r["frag_deq"] == [(0, b"FRAGMENT")]
    assert r["fifo"][0]["pending"] == bytes((14, 5))
    assert [p for _, p in r["fifo_deq"][:4]] == [b"ONE", b"TWO", b"THREE", b"FOUR"]
    assert r["fifo_deq"][4][0] == TIMEOUT
    assert r["fifo_after"][0]["pending"] == b"\0\0"
    assert [p for _, p in r["cr_deq"]] == [b"A", b"B"]
    assert r["nul"][0]["_direct_rx_count"] == 1 and r["nul_deq"] == [(0, b"EF")]
    assert r["overflow"][0]["_direct_rx_count"] == 1 and r["overflow_deq"] == [
        (0, b"OK")
    ]
    assert r["max"][0]["spill"][:48] == b"X" * 47 + b"\0"
    assert r["max_deq"] == [(0, b"X" * 47)]
    assert r["empty"][0]["_direct_rx_count"] == 1
    assert r["cursor"][0]["pending"] == b"\0\0"
    assert r["zero"][0]["pending"] == b"\0\0"
    assert r["full"][0]["pending"] == bytes((7, 9))
    snap = r["discard"][0]
    assert snap["_direct_rx_count"] == 1 and snap["_direct_rx_discard"] == 0
    for head in range(3):
        snap = r[f"rotate{head}"][0]
        assert snap["_direct_rx_count"] == 3 and snap["pending"] == bytes((9, 3))
        slots = (snap["slot0"], snap["slot1"], snap["spill"])
        assert [slots[(head + i) % 3][:3] for i in range(3)] == [
            b"L1\0",
            b"L2\0",
            b"L3\0",
        ]


def main() -> None:
    classic_publics = (
        "_direct_feed_uart_byte_ovl",
        "_direct_feed_payload_byte_ovl",
        "_direct_parse_ipd_header_ovl",
        "_direct_tail_slot_ovl",
        "_direct_tail_payload_ovl",
        "_direct_payload_slot_ovl",
    )
    layouts = [
        ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",), 0x64FA),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"), 0x39F9),
    ]
    for label, defines, spill in layouts:
        script = classic_script()
        records = run_layout(
            label, defines + ("-DDIRECT_PASSIVE_RX=0",), spill, script,
            CLASSIC_OPS, classic_publics
        )
        check_classic(records, spill)
        print(f"DIRECT RX ASM vector passed: {label} ({len(script.shape)} logged ops)")

    spxn_dir = os.environ.get("SPXN_DIR") or str(ROOT.parent / "SpectraNext/driver")
    if not (Path(spxn_dir) / "spxn.h").is_file():
        print("DIRECT RX ASM vector: SpectraNext skipped (set SPXN_DIR)")
        return
    script = spxn_script()
    records = run_layout(
        "SPECTRANEXT",
        (
            "-DNETCHESSZX_SPECTRANEXT",
            "-DNETCHESSZX_FS_XFS",
            "-DNETCHESSZX_TZ=0",
            f"-I{spxn_dir}",
        ),
        0x64FA,
        script,
        SPXN_OPS,
        ("_spxn_direct_drain_scratch_ovl", "_spxn_direct_slot_ovl"),
    )
    check_spxn(records)
    print(f"DIRECT RX ASM vector passed: SpectraNext ({len(script.shape)} logged ops)")


if __name__ == "__main__":
    main()
