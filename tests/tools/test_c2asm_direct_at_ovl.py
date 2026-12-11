#!/usr/bin/env python3
"""Run the passive ESP-AT link of direct_ovl.c (DIRECT_AT_ASM) on a Z80.

direct_ovl.c is compiled twice with the production overlay flags: with its
AT link in ASM and with DIRECT_AT_ASM=0, the C reference (the RX kernels
stay ASM in both). One byte-code script drives both builds through the five
overlay entries plus the UART feed, drain and OK wait, against scripted
resident stubs: a UART that releases one scripted segment per frame, a key
tape, and a result tape for every boolean resident call. Each stub scrambles
BC, DE, A and the flags (Z is inverted against L). Stub calls are logged
with their arguments; frames, key polls and line resets fold into an
order-sensitive hash that every record carries. The two logs must match byte
for byte on Classic and on Next.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_spectrum_asm_vectors import ROOT

SOURCE = ROOT / "src/spectrum/overlay/direct_ovl.c"
OUT_SIZE = 50
TIMEOUT = 0xFD
(OP_END, OP_RESET, OP_POKE, OP_FILL, OP_UART, OP_RTAPE, OP_KTAPE, OP_LISTEN,
 OP_CONNECT, OP_WAITPC, OP_READ, OP_SEND, OP_WAITOK, OP_FEED, OP_SNAP,
 OP_DRAIN, OP_MEM) = range(17)

STATE = (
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
COUNTERS = ("frames", "keys", "ready", "read", "hash", "uart")
REGIONS = (("line", 48), ("slot0", 48), ("slot1", 48))
# state, counters, regions, RX cursor and pending, spill and command buffer
# digests, Next recovery byte.
SNAP_BODY = len(STATE) + 2 * len(COUNTERS) + 144 + 2 + 2 + 2 + 1

HARNESS = r"""
op_table:
    DEFW op_reset, op_poke, op_fill, op_uart, op_rtape, op_ktape
    DEFW op_listen, op_connect, op_waitpc, op_read, op_send, op_waitok
    DEFW op_feed, op_snap, op_drain, op_mem

op_reset:
    ld hl, state_vars
    ld b, state_end - state_vars
    xor a
reset_state:
    ld (hl), a
    inc hl
    djnz reset_state
    dec a
    ld (_direct_intruder_link), a
    ld hl, _line_buf
    ld b, 144
    xor a
reset_lines:
    ld (hl), a
    inc hl
    djnz reset_lines
    ld hl, SPILL
    ld b, 211
    ld a, 0xcc
reset_spill:
    ld (hl), a
    inc hl
    djnz reset_spill
    ld hl, CMDBUF
    ld b, 96
reset_cmd:
    ld (hl), a
    inc hl
    djnz reset_cmd
    xor a
    ld (SPILL + 49), a
    ld (SPILL + 50), a
    ld (RECOVERY), a
    ld (rtape_n), a
    ld (ktape_n), a
    ld hl, counters
    ld b, counters_end - counters
reset_counters:
    ld (hl), a
    inc hl
    djnz reset_counters
    ld hl, uart_data
    ld (uart_rd), hl
    ld (uart_wr), hl
    ld (seg_table), hl
    ld hl, seg_table
    ld (seg_cur), hl
    ld (seg_top), hl
    jp next_op

; DEFW address, DEFB n, bytes
op_mem:
    call fetch_word
    call fetch
    or a
    jp z, next_op
    ld b, a
mem_copy:
    call fetch
    ld (de), a
    inc de
    djnz mem_copy
    jp next_op

; DEFB flag (1: extend the last segment), DEFB n, bytes
op_uart:
    call fetch
    or a
    jr nz, uart_extend
    ld hl, (seg_top)
    inc hl
    inc hl
    ld (seg_top), hl
uart_extend:
    call fetch
    ld de, (uart_wr)
    or a
    jr z, uart_copied
    ld b, a
uart_copy:
    call fetch
    ld (de), a
    inc de
    djnz uart_copy
uart_copied:
    ld (uart_wr), de
    ld hl, (seg_top)
    ld (hl), e
    inc hl
    ld (hl), d
    jp next_op

; DEFB n, bytes
op_rtape:
    ld de, rtape_buf
    ld (rtape_ptr), de
    call fetch
    ld (rtape_n), a
    jr tape_copy
op_ktape:
    ld de, ktape_buf
    ld (ktape_ptr), de
    call fetch
    ld (ktape_n), a
tape_copy:
    or a
    jp z, next_op
    ld b, a
tape_loop:
    call fetch
    ld (de), a
    inc de
    djnz tape_loop
    jp next_op

op_listen:
    call _direct_listen_ovl
    jp op_result
op_connect:
    call _direct_connect_ovl
    jp op_result
op_waitpc:
    call _direct_wait_pc_connect_ovl
    jp op_result
op_drain:
    call _direct_drain_uart_ovl
    jp op_result
; DEFW frames
op_waitok:
    call fetch_word
    ex de, hl
    call _direct_wait_for_ok_ovl
    jp op_result
; DEFB n, text bytes (NUL appended)
op_send:
    call fetch
    ld de, text_buf
    or a
    jr z, send_copied
    ld b, a
send_copy:
    call fetch
    ld (de), a
    inc de
    djnz send_copy
send_copied:
    xor a
    ld (de), a
    ld hl, text_buf
    ld (_spectrum_overlay_context), hl
    ld hl, _spectrum_overlay_context
    call _direct_send_text_ovl
op_result:
    push hl
    ld a, 'R'
    call log_rec
    pop hl
    ld a, l
    call log_a
    jp next_op

; DEFB cap
op_read:
    call fetch
    ld (_spectrum_overlay_context + 2), a
    ld hl, out_buf
    ld (_spectrum_overlay_context), hl
    ld b, OUT_SIZE
read_fill:
    ld (hl), 0xa5
    inc hl
    djnz read_fill
    ld hl, _spectrum_overlay_context
    call _direct_read_payload_ovl
    push hl
    ld a, 'Q'
    call log_rec
    pop hl
    ld a, l
    call log_a
    ld hl, out_buf
    ld b, OUT_SIZE
    call log_block
    jp next_op

; DEFB n, bytes: each through direct_feed_uart_byte_ovl, rc logged.
op_feed:
    call fetch
    ld b, a
feed_loop:
    push bc
    call fetch
    ld l, a
    call _direct_feed_uart_byte_ovl
    ld a, 'F'
    call log_a
    ld a, l
    call log_a
    call check_ixiy
    pop bc
    djnz feed_loop
    jp next_op

op_snap:
    ld a, 'Z'
    call log_rec
    ld hl, state_vars
    ld b, state_end - state_vars
    call log_block
    ld hl, counters
    ld b, counters_end - counters
    call log_block
    ld hl, (uart_rd)
    ld de, uart_data
    or a
    sbc hl, de
    call log_hl
    ld hl, _line_buf
    ld b, 144
    call log_block
    ld hl, SPILL + 49
    ld b, 2
    call log_block
    ld hl, SPILL
    ld b, 211
    call log_digest
    ld hl, CMDBUF
    ld b, 96
    call log_digest
    ld a, (RECOVERY)
    call log_a
    jp next_op

; --- logging and stub plumbing ---------------------------------------------

; A = record id: log it with the event hash.
log_rec:
    call log_a
    push hl
    ld hl, (ev_hash)
    call log_hl
    pop hl
    ret

; Log HL's NUL-terminated string, NUL included (at most 120 bytes).
log_str:
    ld b, 120
log_str_loop:
    ld a, (hl)
    call log_a
    or a
    ret z
    inc hl
    djnz log_str_loop
    ret

; Log h = h * 33 + byte over B bytes from HL.
log_digest:
    ld de, 0
digest_loop:
    push hl
    ld h, d
    ld l, e
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    ex de, hl
    pop hl
    ld a, (hl)
    add a, e
    ld e, a
    jr nc, digest_carry
    inc d
digest_carry:
    inc hl
    djnz digest_loop
    ex de, hl
    jp log_hl

; hash = hash * 33 + A
ev_hash_a:
    ld hl, (ev_hash)
    ld d, h
    ld e, l
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    ld e, a
    ld d, 0
    add hl, de
    ld (ev_hash), hl
    ret

; L = next result-tape byte, 1 once the tape is empty.
rtape_pop:
    ld a, (rtape_n)
    or a
    ld l, 1
    ret z
    dec a
    ld (rtape_n), a
    ld hl, (rtape_ptr)
    ld a, (hl)
    inc hl
    ld (rtape_ptr), hl
    ld l, a
    ret

stub_void:
    ld l, 0x3c
; L = result. Scramble the rest; Z is set exactly when L is nonzero.
stub_ret:
    ld a, l
    sub 1
    sbc a, a
    or a
    ld a, 0xa5
    ld bc, 0xb00c
    ld de, 0xd00e
    ld h, 0x4a
    ret

; --- resident stubs ----------------------------------------------------------

_net_wait_frame:
    ld hl, (cnt_frames)
    inc hl
    ld (cnt_frames), hl
    ld hl, (seg_cur)
    ld de, (seg_top)
    or a
    sbc hl, de
    jr z, wait_frame_last
    add hl, de
    inc hl
    inc hl
    ld (seg_cur), hl
wait_frame_last:
    ld a, 'W'
    call ev_hash_a
    jp stub_void

_spectrum_uart_ready:
    ld hl, (cnt_ready)
    inc hl
    ld (cnt_ready), hl
    ld hl, (seg_cur)
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld hl, (uart_rd)
    or a
    sbc hl, de
    ld l, 0
    jp nc, stub_ret
    inc l
    jp stub_ret

_spectrum_uart_read:
    ld hl, (cnt_read)
    inc hl
    ld (cnt_read), hl
    ld hl, (uart_rd)
    ld a, (hl)
    inc hl
    ld (uart_rd), hl
    ld l, a
    jp stub_ret

_spectrum_key_poll:
    ld hl, (cnt_keys)
    inc hl
    ld (cnt_keys), hl
    ld a, 'K'
    call ev_hash_a
    ld a, (ktape_n)
    or a
    ld l, 0
    jp z, stub_ret
    dec a
    ld (ktape_n), a
    ld hl, (ktape_ptr)
    ld a, (hl)
    inc hl
    ld (ktape_ptr), hl
    ld l, a
    jp stub_ret

; esp_at.c: line_pos = 0; memset(line_buf, 0, 6).
_reset_line_buf:
    xor a
    ld (_line_pos), a
    ld hl, _line_buf
    ld b, 6
reset_line_loop:
    ld (hl), a
    inc hl
    djnz reset_line_loop
    ld a, 'L'
    call ev_hash_a
    jp stub_void

; Stack: command at SP+2, frames at SP+4.
_spectrum_net_at_cmd:
    ld a, 'A'
    call log_rec
    ld hl, 4
    add hl, sp
    ld a, (hl)
    call log_a
    inc hl
    ld a, (hl)
    call log_a
    ld hl, 2
    add hl, sp
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    call log_str
    pop de                       ; callee: drop command and frames
    pop bc
    pop bc
    push de
    jp stub_result

_spectrum_net_ensure_command_mode:
    ld a, 'E'
    jp stub_logged_result

_spectrum_uart_send_crlf:
    ld a, 'C'
    jp stub_logged_result

_net_uart_flow_supported:
    ld a, 'U'
stub_logged_result:
    call log_rec
stub_result:
    call rtape_pop
    jp stub_ret

_net_uart_flow_enable:
    ld a, 'N'
    jp stub_logged_void
_net_uart_flow_disable:
    ld a, 'D'
stub_logged_void:
    call log_rec
    jp stub_void

_spectrum_uart_send_string:
    push hl
    ld a, 'S'
    call log_rec
    pop hl
    call log_str
    jp stub_result

; Stack: data at SP+2, length byte at SP+4.
_spectrum_uart_send_bytes:
    ld a, 'B'
    call log_rec
    ld hl, 4
    add hl, sp
    ld a, (hl)
    call log_a
    or a
    jp z, stub_result
    ld b, a
    ld hl, 2
    add hl, sp
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    call log_block
    jp stub_result

_spectrum_net_guard_wait:
    push hl
    ld a, 'G'
    call log_rec
    pop hl
    call log_hl
    jp stub_void

; --- data ----------------------------------------------------------------------

_spectrum_net_at_cipserver_0: DEFM "AT+CIPSERVER=0", 0
_spectrum_net_at_cipclose: DEFM "AT+CIPCLOSE", 0
_spectrum_net_at_cipmux_0: DEFM "AT+CIPMUX=0", 0
_netchesszx_direct_host: DEFM "192.168.1.20", 0, 0, 0, 0
_netchesszx_direct_port: DEFW 5000
_spectrum_overlay_context: DEFS 3
out_buf: DEFS OUT_SIZE
text_buf: DEFS 80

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

counters:
cnt_frames: DEFW 0
cnt_keys: DEFW 0
cnt_ready: DEFW 0
cnt_read: DEFW 0
ev_hash: DEFW 0
counters_end:

rtape_n: DEFB 0
rtape_ptr: DEFW 0
rtape_buf: DEFS 24
ktape_n: DEFB 0
ktape_ptr: DEFW 0
ktape_buf: DEFS 8
uart_rd: DEFW 0
uart_wr: DEFW 0
seg_cur: DEFW 0
seg_top: DEFW 0
seg_table: DEFS 32
uart_data: DEFS 400
"""
RTAPE_MAX, KTAPE_MAX, SEGMENTS_MAX, UART_MAX = 24, 8, 15, 400


class Script:
    """Byte-code ops for one run."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.cases = 0
        self.size = 0
        self.segments = 0
        self.uart_bytes = 0

    def _emit(self, *values: int) -> None:
        self.size += len(values)
        for start in range(0, len(values), 32):
            chunk = values[start : start + 32]
            self.lines.append("    DEFB " + ", ".join(str(v) for v in chunk))

    def reset(self) -> None:
        self._emit(OP_RESET)
        self.segments = 0
        self.uart_bytes = 0

    def poke(self, symbol: str, value: int) -> None:
        self.lines.append(f"    DEFB {OP_POKE}\n    DEFW {symbol}\n    DEFB {value}")
        self.size += 4

    def pokew(self, symbol: str, value: int) -> None:
        self.poke(symbol, value & 0xFF)
        self.poke(f"{symbol}+1", value >> 8)

    def fill(self, symbol: str, count: int, value: int) -> None:
        self.lines.append(f"    DEFB {OP_FILL}\n    DEFW {symbol}\n    DEFB {count}, {value}")
        self.size += 5

    def mem(self, symbol: str, data: bytes | str) -> None:
        data = data.encode("latin-1") if isinstance(data, str) else data
        self.lines.append(f"    DEFB {OP_MEM}\n    DEFW {symbol}")
        self.size += 2
        self._emit(len(data), *data)

    def uart(self, data: bytes | str = b"", now: bool = False) -> None:
        """A segment released by the next frame, or (now) appended to the
        last one; segment 0 is readable from the start."""
        data = data.encode("latin-1") if isinstance(data, str) else data
        self.segments += not now
        self.uart_bytes += len(data)
        assert self.segments <= SEGMENTS_MAX and self.uart_bytes <= UART_MAX
        assert len(data) < 256
        self._emit(OP_UART, int(now), len(data), *data)

    def rtape(self, *values: int) -> None:
        assert len(values) <= RTAPE_MAX
        self._emit(OP_RTAPE, len(values), *values)

    def ktape(self, *values: int) -> None:
        assert len(values) <= KTAPE_MAX
        self._emit(OP_KTAPE, len(values), *values)

    def _case(self, *op: int) -> None:
        self._emit(*op)
        self.cases += 1

    def listen(self) -> None:
        self._case(OP_LISTEN)

    def connect(self) -> None:
        self._case(OP_CONNECT)

    def waitpc(self) -> None:
        self._case(OP_WAITPC)

    def drain(self) -> None:
        self._case(OP_DRAIN)

    def waitok(self, frames: int) -> None:
        self._case(OP_WAITOK, frames & 0xFF, frames >> 8)

    def read(self, cap: int = 48) -> None:
        self._case(OP_READ, cap)

    def send(self, text: str) -> None:
        data = text.encode("latin-1")
        assert len(data) < 80
        self._case(OP_SEND, len(data), *data)

    def feed(self, data: bytes | str) -> None:
        data = data.encode("latin-1") if isinstance(data, str) else data
        for start in range(0, len(data), 200):
            chunk = data[start : start + 200]
            self._case(OP_FEED, len(chunk), *chunk)

    def snap(self) -> None:
        self._emit(OP_SNAP)

    def source(self) -> str:
        return "script:\n" + "\n".join(self.lines) + f"\n    DEFB {OP_END}\n"


def parse(log: bytes) -> list[tuple]:
    """Split a log into (id, digest, fields...) records."""
    out: list[tuple] = []
    pos = 0

    def take(n: int) -> bytes:
        nonlocal pos
        chunk = log[pos : pos + n]
        assert len(chunk) == n, "truncated log"
        pos += n
        return chunk

    def string() -> bytes:
        nonlocal pos
        end = log.index(0, pos)
        text = log[pos:end]
        pos = end + 1
        return text

    while pos < len(log):
        kind = chr(take(1)[0])
        if kind == "F":
            out.append(("F", take(1)[0]))
            continue
        digest = int.from_bytes(take(2), "little")
        if kind == "A":
            frames = int.from_bytes(take(2), "little")
            out.append(("A", digest, frames, string()))
        elif kind == "S":
            out.append(("S", digest, string()))
        elif kind == "B":
            out.append(("B", digest, take(take(1)[0])))
        elif kind == "G":
            out.append(("G", digest, int.from_bytes(take(2), "little")))
        elif kind in "ECUND":
            out.append((kind, digest))
        elif kind == "R":
            out.append(("R", digest, take(1)[0]))
        elif kind == "Q":
            rc = take(1)[0]
            buf = take(OUT_SIZE)
            out.append(("Q", digest, rc, buf[: buf.index(0)] if 0 in buf else buf))
        elif kind == "Z":
            raw = take(SNAP_BODY)
            state: dict[str, object] = dict(zip(STATE, raw))
            at = len(STATE)
            for name in COUNTERS:
                state[name] = int.from_bytes(raw[at : at + 2], "little")
                at += 2
            for name, size in REGIONS:
                state[name] = raw[at : at + size]
                at += size
            state["rx_cursor"], state["rx_pending"] = raw[at], raw[at + 1]
            state["spill_digest"] = int.from_bytes(raw[at + 2 : at + 4], "little")
            state["cmd_digest"] = int.from_bytes(raw[at + 4 : at + 6], "little")
            state["recovery"] = raw[at + 6]
            out.append(("Z", digest, state))
        else:
            raise AssertionError(f"bad record {kind!r} at {pos - 3}")
    return out


# --- scripts -------------------------------------------------------------------


def feed_script(next_ui: bool) -> Script:
    """direct_feed_uart_byte_ovl, its +IPD notice and the CL/UN checks."""
    s = Script()
    # Staged recv bytes: the new cursor meets direct_ipd_remaining (16-bit).
    for remaining, cursor, data in ((3, 0, "abc>"), (0x103, 0, "abc"),
                                    (2, 5, "xyz"), (1, 0, "\n>"), (0, 0xFF, "ab"),
                                    (0x100, 0xFF, "ab")):
        s.reset()
        s.poke("_direct_ipd_accept", 0x0B)
        s.pokew("_direct_ipd_remaining", remaining)
        s.poke("SPILL+49", cursor)
        s.feed(data)
        s.snap()
    # Prompt, CR, a leading space, inner spaces, empty and overlong lines.
    s.reset()
    s.feed("> \r OK X\r\n\n \nA\r\n:,")
    s.snap()
    for pos in (45, 46, 47, 48):
        s.reset()
        s.fill("_line_buf", 48, 0x41)
        s.poke("_line_pos", pos)
        s.feed("xy")
        s.snap()
        s.feed("\n")
        s.snap()
    s.reset()
    s.feed("Q" * 60 + "\r\nOK\r\n")
    s.snap()
    # Link closure lines per active link.
    for active, line in ((0xFF, "CLOSED"), (0xFF, "UNLINK"), (0xFF, "CX"),
                         (0xFF, "UX"), (0xFF, "UN"), (0xFF, "CL"),
                         (0xFF, "0,CLOSED"), (0xFF, "C"), (2, "2,CLOSED"),
                         (2, "2,CONNECT"), (2, "1,CLOSED"), (2, "2;CLOSED"),
                         (2, "CLOSED"), (2, "2,C"), (4, "4,CLOSED"),
                         (5, "5,CLOSED"), (0, "0,CL"), (0, "0,cl"), (0, "UNLINK"),
                         (0xFE, "CLOSED"), (0x3E, "n,CLOSED")):
        s.reset()
        s.poke("_active_link", active)
        s.feed(line + "\r\n")
        s.snap()
    # +IPD notices: link forms, intruders, malformed counts, stale bytes.
    for active, stale, line in ((0xFF, 0, "+IPD,12"), (1, 0, "+IPD,1,12"),
                                (2, 0, "+IPD,1,12"), (0xFF, 0, "+IPD,4,1"),
                                (0xFF, 0, "+IPD,5,3"), (0, 0, "+IPD,x"),
                                (0, 0, "+IPD,12x"), (0, 0, "+IPD,3,"),
                                (0, 0x2C, "+IPD,"), (0, 0x33, "+IPD,"),
                                (0, 0, "+IPD,07"), (0, 0, "+IPD"),
                                (0, 0, "+IPD,0,7"), (3, 0, "+IPD,9"),
                                (0xFF, 0, "+IPD,2,0123456789"),
                                (0, 0, "+IPD,0,"), (0, 0, "+IPE,0,7"),
                                (0, 0, "+IPD,/,7"), (0, 0, "+IPD,:")):
        s.reset()
        if stale:
            s.fill("_line_buf", 48, stale)
        s.poke("_active_link", active)
        s.feed(line + "\r\n")
        s.snap()
    # Receive headers start on ':' or ',' only while a recv is requested.
    for accept in (0x04, 0x05, 0x00, 0x03):
        for header in ("+CIPRECVDATA,5:", "+CIPRECVDATA:5,", "+CIPRECVDATA,999:"):
            s.reset()
            s.poke("_direct_ipd_accept", accept)
            s.feed(header + "HI\nX")
            s.snap()
    return s


def wait_script(next_ui: bool) -> Script:
    """direct_drain_uart_ovl and direct_wait_for_ok_ovl."""
    s = Script()
    s.reset()
    s.waitok(0)
    s.waitok(5)
    s.snap()
    for stale, reply in ((0, "OK"), (0, "SEND OK"), (0, "SEXXXO"), (0, "ERROR"),
                         (0, "FAIL"), (0, "SEND FAIL"), (0, "OX"), (0, "busy p..."),
                         (0, "S"), (0, "E"), (0, "F"), (0, "O"), (0, "SE"),
                         (0x4F, "SE"), (0, "+IPD,3"), (0, "0,CONNECT")):
        s.reset()
        if stale:
            s.fill("_line_buf", 48, stale)
        s.uart(reply + "\r\n", now=True)
        s.uart("OK\r\n")
        s.waitok(500)
        s.snap()
    for active, early, late in ((0xFF, ">", "CLOSED\r\n"), (1, "", "1,CLOSED\r\nOK\r\n"),
                                (1, "> >\r\n", "UNLINK\r\nFAIL\r\n")):
        s.reset()
        s.poke("_active_link", active)
        s.uart(early, now=True)
        s.uart("")
        s.uart("")
        s.uart(late)
        s.waitok(150)
        s.snap()
    # The cancel key is polled only above 0x2ff frames.
    for frames, keys, reply in ((0x300, (0, 0, 0x8A), None), (2000, (0x12, 0x8A), None),
                                (0x2FF, (0x8A,), "ERROR"), (0x300, (0x8B, 0x0A), "ERRATA"),
                                (0x300, (), "OK"), (0xFFFF, (0x8A,), None),
                                (1, (), "OK"), (0x2FF, (0x8A,), None),
                                (0x300, (0, 0x8A), "OK")):
        s.reset()
        s.ktape(*keys)
        if reply:
            s.uart(reply + "\r\n")
        s.waitok(frames)
        s.snap()
    # A drain stops at a reply or after 255 bytes.
    s.reset()
    s.uart("x" * 200, now=True)
    s.uart("y" * 100, now=True)
    s.drain()
    s.snap()
    s.drain()
    s.drain()
    s.snap()
    s.reset()
    s.uart("z" * 254 + "\n", now=True)
    s.uart("OK\r\n", now=True)
    s.drain()
    s.drain()
    s.snap()
    s.reset()
    s.uart("OK\r\nmore\r\n>", now=True)
    s.drain()
    s.drain()
    s.drain()
    s.drain()
    s.snap()
    return s


def link_script(next_ui: bool) -> Script:
    """direct_listen_ovl and direct_connect_ovl (and the Next flow setup)."""
    s = Script()
    ok = (1, 0) if next_ui else (1,)  # ensure_command_mode; Next: no flow control
    base = (*ok, 1, 1)                # + DINFO, RECVMODE
    # listen: prepare, CIPSERVER=0 and CIPCLOSE=5 (ignored), CIPMUX=1, send, CRLF.
    for tape in ((0,), (*ok, 0), (*ok, 1, 0), (*base, 0, 0, 0), (*base, 1, 1, 1, 0),
                 (*base, 1, 1, 1, 1, 0), (*base, 1, 0, 1, 1, 0), (*base, 1, 1, 1, 1, 1)):
        s.reset()
        s.poke("SPILL+49", 7)
        s.poke("SPILL+50", 3)
        s.poke("_direct_link_closed", 1)
        s.poke("_line_pos", 9)
        s.poke("_active_link", 3)
        s.rtape(*tape)
        s.uart("")
        s.uart("")
        s.uart("OK\r\n")
        s.listen()
        s.snap()
    for port, reply in ((0, None), (9, "ERROR"), (65535, "SEND OK")):
        s.reset()
        s.rtape(*ok)
        s.pokew("_netchesszx_direct_port", port)
        if reply:
            s.uart(reply + "\r\n")
        s.listen()
        s.snap()
    s.pokew("_netchesszx_direct_port", 5000)
    if next_ui:
        # Flow control: acknowledged; lost after enabling; refused then
        # restored; a reply other than OK; restore lost.
        for tape, line in (((1, 1, 1, 1), "OK"), ((1, 1, 1, 0, 0), "OK"),
                           ((1, 1, 0, 1, 1), "OK"), ((1, 1, 1, 1), "NO"),
                           ((1, 1, 0, 1, 0), "OK"), ((1, 1, 0, 0), "OK")):
            s.reset()
            s.mem("_line_buf", line + "\0")
            s.rtape(*tape)
            s.uart("OK\r\n")
            s.listen()
            s.snap()
    # connect: prepare, CIPCLOSE (ignored), CIPMUX=0, send, CRLF, wait.
    for tape in ((0,), (*ok, 0), (*base, 1, 1, 0, 0), (*base, 0, 0, 1, 1, 0),
                 (*base, 1, 1, 1, 1, 1, 0), (*base, 1, 1, 0, 1, 1, 1),
                 (*base, 0, 0, 0)):
        s.reset()
        s.rtape(*tape)
        s.uart("OK\r\n")
        s.connect()
        s.snap()
    for host, port, reply, keys in (("", 0, "ERROR", ()),
                                    ("abcdefghijklmno", 65535, "SEND OK", ()),
                                    ("10.0.0.1", 1, None, (0, 0, 0x8A)),
                                    ("10.0.0.1", 1, "FAIL", (0x8A,)),
                                    ("h", 80, "CLOSED", ())):
        s.reset()
        s.mem("_netchesszx_direct_host", host + "\0")
        s.pokew("_netchesszx_direct_port", port)
        s.rtape(*ok)
        s.ktape(*keys)
        if reply:
            s.uart(reply + "\r\n")
        s.connect()
        s.snap()
    return s


def accept_script(next_ui: bool) -> Script:
    """direct_wait_pc_connect_ovl."""
    s = Script()
    s.reset()
    s.poke("SPILL+50", 2)
    s.poke("_direct_ipd_link", 3)
    s.waitpc()
    s.snap()
    s.reset()
    s.ktape(0, 0, 0x8A)
    s.waitpc()
    s.snap()
    for lines in (("0,CONNECT",), ("4,CONNECT",), ("5,CONNECT", "ready"),
                  ("rx", "re"), ("CLOSED",), ("+IPD,12",), ("+IPD,3,4", "2,CONNECT"),
                  ("1;CONNECT", "1,CLOSED", "1,COX"), (">", "/,CONNECT", "3,CO"),
                  ("2,CX", "2,XO", "UNLINK"), ("+IPD,x", "R", "4,CONNECT")):
        s.reset()
        s.poke("_active_link", 7)
        s.uart("\r\n".join(lines) + "\r\n")
        s.waitpc()
        s.snap()
    s.reset()
    s.uart("CLOSED\r\n")
    s.ktape(0, 0x8A)
    s.waitpc()
    s.snap()
    return s


def accept_timeout_script(next_ui: bool) -> Script:
    """direct_wait_pc_connect_ovl runs out of frames."""
    s = Script()
    s.reset()
    s.waitpc()
    s.snap()
    s.reset()
    s.uart("ERROR\r\nOK\r\n:,CONNECT\r\nr\r\n")
    s.ktape(0, 0, 0, 0x7F)
    s.waitpc()
    s.snap()
    s.reset()
    s.ktape(0x8A)
    s.waitok(0x300)
    s.snap()
    return s


def recv_reply(data: bytes) -> str:
    return f"+CIPRECVDATA,{len(data)}:" + data.decode("latin-1")


def read_script(next_ui: bool) -> Script:
    """direct_read_payload_ovl and the passive receive."""
    s = Script()
    # Nothing queued: two drains, then a timeout or EOF.
    s.reset()
    s.read()
    s.snap()
    s.reset()
    s.poke("_direct_link_closed", 1)
    s.poke("SPILL+50", 2)
    s.read()
    s.snap()
    s.reset()
    s.uart("OK\r\n", now=True)
    s.read()
    s.snap()
    # A queued frame pops at once (link per slot, capacities).
    for head, cap in ((0, 48), (1, 3), (2, 0), (0, 1)):
        s.reset()
        s.poke("_direct_rx_count", 2)
        s.poke("_direct_rx_head", head)
        s.poke("_direct_rx_link", 2)
        s.poke("_direct_rx_link2", 3)
        s.poke("SPILL+48", 4)
        s.mem("_direct_rx_payload", "HELLO\0")
        s.mem("_direct_rx_payload2", "WORLD\0")
        s.mem("SPILL", "SPILL\0")
        s.read(cap)
        s.snap()
    # Staged bytes left from an earlier recv are fed before any drain, and
    # feeding pauses while the queue is full.
    s.reset()
    s.poke("_direct_ipd_accept", 1)
    s.pokew("_direct_ipd_remaining", 12)
    s.mem("SPILL+51", "AB\nCD\nEF\nGH\n")
    s.poke("SPILL+50", 2)
    s.poke("_direct_link_closed", 1)
    s.read()
    s.snap()
    for _ in range(4):
        s.read()
    s.snap()
    s.reset()
    s.poke("_direct_ipd_accept", 1)
    s.poke("_direct_rx_count", 3)
    s.poke("_direct_rx_head", 1)
    s.pokew("_direct_ipd_remaining", 3)
    s.mem("SPILL+51", "Z\nY")
    s.read()
    s.read()
    s.snap()
    # One notice, one recv: payloads, empty buffers and invalid replies.
    for active, pending, tape, reply in (
        (0xFF, 2, (), recv_reply(b"PING\n") + "\r\nOK\r\n"),
        (2, 2, (), recv_reply(b"A\nBB\nCCC\nDDDD\n") + "\r\nOK\r\n"),
        (0, 1, (), "\r\nOK\r\n"),
        (0, 2, (), "\r\nOK\r\n"),
        (0, 1, (), "\r\nERROR\r\n"),
        (0, 2, (), "\r\nERROR\r\n"),
        (0, 2, (), "+CIPRECVDATA,999:\r\nOK\r\n"),
        (0, 2, (), "+CIPRECVDATA,999:\r\nERROR\r\n"),
        (0, 2, (), "+CIPRECVDATA,0:\r\nERROR\r\n"),
        (0, 2, (), "+CIPRECVDATA,0:\r\nOK\r\n"),
        (0, 2, (), recv_reply(b"XY\n") + "\r\nERROR\r\n"),
        (0, 2, (), "+CIPRECVDATA,20:abc\r\nOK\r\n"),
        (1, 2, (), "+CIPRECVDATA:3,QQ\n\r\nOK\r\n"),
        (0, 2, (0,), "OK\r\n"),
        (0, 2, (1, 0), "OK\r\n"),
        (0, 2, (), "\r\nBUSY\r\nSEND OK\r\n"),
        (4, 2, (), "+IPD,4,9\r\n" + recv_reply(b"N\n") + "\r\nOK\r\n"),
    ):
        s.reset()
        s.poke("_active_link", active)
        s.poke("SPILL+50", pending)
        # Link 2 starts inside a discarded line: its first payload is dropped.
        s.poke("_direct_ipd_accept", 3 if active == 2 else 1)
        s.rtape(*tape)
        s.uart("")
        s.uart("")
        s.uart("")
        s.uart(reply)
        s.read()
        s.snap()
        s.read()
        s.snap()
    return s


def reject_script(next_ui: bool) -> Script:
    """The intruder path of direct_read_payload_ovl."""
    s = Script()
    for valid, remaining, closed, replies in (
        (1, 0, 0, ("OK\r\n> ", "SEND OK\r\n", "OK\r\n")),
        (0, 0, 0, ("OK\r\n",)),
        (1, 5, 0, ()),
        (1, 0, 0, ("ERROR\r\n", "OK\r\n")),
        (1, 0, 1, ("", "", "OK\r\n")),
        (0, 0, 0, ("ERROR\r\n",)),
    ):
        s.reset()
        s.poke("_active_link", 0)
        s.poke("_direct_intruder_link", 3)
        s.poke("_direct_peer_valid", valid)
        s.poke("_direct_link_closed", closed)
        s.pokew("_direct_ipd_remaining", remaining)
        s.poke("_direct_ipd_accept", 1)
        s.mem("SPILL+51", "MOVE\n")
        for reply in replies:
            s.uart(reply)
        s.read()
        s.snap()
    return s


def send_script(next_ui: bool) -> Script:
    """direct_send_text_ovl and direct_send_payload_ovl."""
    s = Script()
    long_text = "".join(chr(0x30 + i % 40) for i in range(70))
    for active, text, tape, replies in (
        (0xFF, "PING", (), ("OK\r\n> ", "SEND OK\r\n")),
        (1, long_text, (), ("> ", "SEND OK\r\n")),
        (1, long_text[:62], (), ("> ", "SEND OK\r\n")),
        (1, long_text[:61], (), ("> ", "SEND OK\r\n")),
        (0, "", (), (">", "SEND OK\r\n")),
        (0, "X", (0,), ("> ",)),
        (0, "X", (1, 0), ("> ",)),
        (0, "X", (1, 1, 0), ("> ", "SEND OK\r\n")),
        (0, "X", (1, 1, 1, 0), ("> ", "SEND OK\r\n")),
        (0, "X", (), ()),
        (0, "X", (), ("0,CLOSED\r\n",)),
        (0xFF, "X", (), ("CLOSED\r\n",)),
        (0, "X", (), ("> ", "ERROR\r\n")),
        (0, "X", (), ("> ", "0,CLOSED\r\n")),
        (0, "X", (), ("> ", "+IPD,0,5\r\n0,CLOSED\r\n")),
        (0, "X", (), ("> ", "0,CLOSED\r\nOK\r\n")),
        (0, "X", (), ("> ", "+IPD,0,5\r\nERROR\r\n", recv_reply(b"HI\nY\n") + "\r\nOK\r\n")),
        (0, "X", (), ("> ",)),
        (2, "MOVE e2e4", (), ("busy s...\r\n", "> ", "OK\r\n")),
    ):
        for count in (0, 1):
            s.reset()
            s.poke("_active_link", active)
            s.poke("_direct_rx_count", count)
            s.poke("_direct_rx_head", 1)
            s.rtape(*tape)
            for reply in replies:
                s.uart(reply)
            s.send(text)
            s.snap()
    return s


SCRIPTS = (feed_script, wait_script, link_script, accept_script,
           accept_timeout_script, read_script, reject_script, send_script)


def harness_text(spill: int, cmd: int, script: Script) -> str:
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    # The recv header parser calls the real resident decimal parser.
    helpers = kernels[
        kernels.index("netchesszx_load_stack_args2:"):
        kernels.index("; DIRECT assembles the role-owner parser")
    ] + kernels[
        kernels.index("_netchess_mqtt_session_parse_u16_token:"):
        kernels.index("_netchesszx_asm_line_has:")
    ]
    return (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nOUT_SIZE EQU {OUT_SIZE}\n"
        f"SPILL EQU 0x{spill:04x}\nCMDBUF EQU 0x{cmd:04x}\nRECOVERY EQU 0x5f4b\n"
        + INTERPRETER
        + HARNESS
        + helpers
        + script.source()
    )


def check_semantics(name: str, records: list[tuple]) -> None:
    """Spot checks on the shared log."""
    results = [r[2] for r in records if r[0] in "RQ"]
    commands = [r[2] for r in records if r[0] == "S"]
    snaps = [r[2] for r in records if r[0] == "Z"]
    if name == "link_script":
        assert b"AT+CIPSERVER=1,5000" in commands, commands
        assert b'AT+CIPSTART="TCP","192.168.1.20",5000,60' in commands, commands
        assert b"AT+CIPSERVER=1,65535" in commands, commands
        assert any(r[0] == "A" and r[3] == b"AT+CIPRECVMODE=1" and r[2] == 500
                   for r in records)
        assert {0, 1, 2} <= set(results), results
    elif name == "send_script":
        assert b"AT+CIPSEND=5" in commands and b"AT+CIPSEND=1,63" in commands, commands
        assert b"AT+CIPSEND=0,1" in commands and b"AT+CIPSEND=1,62" in commands, commands
        sent = [r[2] for r in records if r[0] == "B"]
        assert b"PING" in sent and b"\n" in sent, sent
        assert {0, 1} <= set(results), results
    elif name == "read_script":
        payloads = [r[3] for r in records if r[0] == "Q"]
        assert b"PING" in payloads and b"BB" in payloads, payloads
        assert b"AT+CIPRECVDATA=160" in commands, commands
        assert b"AT+CIPRECVDATA=2,160" in commands, commands
        assert {TIMEOUT, 0xFE} <= set(results), results
    elif name == "reject_script":
        assert b"AT+CIPSEND=3,5" in commands and b"AT+CIPCLOSE=3" in commands, commands
    elif name == "accept_script":
        assert {0, 1, 2, 4} <= set(results), results
    elif name == "accept_timeout_script":
        assert snaps[0]["keys"] == 2000 and snaps[0]["frames"] == 4000, snaps[0]
        assert results == [0, 0, 2], results
    elif name == "wait_script":
        assert {0, 1, 2} <= set(results), results


def run_target(label: str, defines: tuple[str, ...], spill: int, cmd: int,
               only: set[str]) -> int:
    next_ui = "-DNETCHESSZX_NEXT" in defines
    publics = ("_direct_feed_uart_byte_ovl", "_direct_drain_uart_ovl",
               "_direct_wait_for_ok_ovl")
    imports = ("_direct_listen_ovl", "_direct_connect_ovl",
               "_direct_wait_pc_connect_ovl", "_direct_read_payload_ovl",
               "_direct_send_text_ovl")
    cases = 0
    with tempfile.TemporaryDirectory(prefix="c2asm_direct_at_") as name:
        tmp = Path(name)
        modules = {}
        for kind, extra in (("asm", ()), ("c", ("-DDIRECT_AT_ASM=0",))):
            modules[kind] = compile_module(SOURCE, tmp / f"direct_at_{kind}.asm",
                                           defines + extra)
        assert "dz_link_cmd" in modules["asm"] and "dz_link_cmd" not in modules["c"]
        for build in SCRIPTS:
            if only and build.__name__ not in only:
                continue
            script = build(next_ui)
            harness = harness_text(spill, cmd, script)
            logs = {kind: link_and_run(tmp, f"{kind}_{build.__name__}", module,
                                       harness, publics, imports)
                    for kind, module in modules.items()}
            if logs["asm"] != logs["c"]:
                for kind, log in logs.items():
                    (Path.cwd() / f"direct_at_{label}_{build.__name__}_{kind}.log").write_bytes(log)
                at = next((i for i, (a, c) in enumerate(zip(logs["asm"], logs["c"])) if a != c),
                          min(len(logs["asm"]), len(logs["c"])))
                raise AssertionError(f"{label} {build.__name__}: ASM and C logs differ at {at}")
            check_semantics(build.__name__, parse(logs["asm"]))
            cases += script.cases
            print(f"  {label} {build.__name__}: {script.cases} cases, log {len(logs['asm'])} B")
    print(f"DIRECT AT ASM vector passed: {label} ({cases} cases)")
    return cases


def main() -> None:
    only = set(sys.argv[1:])
    run_target("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",), 0x64FA, 0x6656, only)
    run_target("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"), 0x39F9, 0x3B18, only)


if __name__ == "__main__":
    main()
