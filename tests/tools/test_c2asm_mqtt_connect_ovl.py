#!/usr/bin/env python3
"""Compare the MQTT_CONNECT overlay ASM (MQTT_CONNECT_ASM=1) with its C.

Both builds of src/spectrum/overlay/mqtt_connect_ovl.c run the same cases
under one harness: preflight, connect/activate, the seat probe and the
broker-reply wait. Stubs stand in for resident code and log a hash of every
call and argument (strings by content, since the C keeps topic and payload
buffers on its stack); after each entry the harness logs the result, the
reply streams consumed, the hash and the low-RAM state. SpectraNext keeps
its own C transport, so there it runs the wait and the session actions.
SpectraNext needs its driver headers: set SPXN_DIR, or it is skipped.
"""

from __future__ import annotations

import os
import random
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from asm_harness import ROOT

SOURCE = ROOT / "src/spectrum/overlay/mqtt_connect_ovl.c"
CANCEL = 0x8A
PREFLIGHT, START, ACTIVATE, PROBE, WAIT = range(5)
ENTRIES = ("_net_preflight_ovl", "_mqtt_connect_start_ovl",
           "_mqtt_activate_side_ovl", "_mqtt_probe_seat_ovl",
           "_mqtt_wait_packet_ovl")
STATE = ("_last_ip", "_last_ip+17", "_mqtt_next_id", "_mqtt_next_id+1",
         "_mqtt_stream_len", "_mqtt_stream_active", "_mqtt_payload_count",
         "_mqtt_payload_head", "_spectrum_input_pending_event",
         "_netchesszx_session_role", "_netchesszx_host_color_ready",
         "CTX", "CTX+1", "CTX+2")
RECORD = 1 + 5 + 8 + len(STATE) + 4
SCRIPT_BUDGET = 3800


@dataclass(frozen=True)
class Target:
    label: str
    defines: tuple[str, ...]
    pkt: int
    stream: int
    esp: bool
    next_ui: bool


def esp_targets() -> list[Target]:
    return [
        Target("Classic", ("-DNETCHESSZX_HIGH_SCRATCH", "-DNETCHESSZX_CLASSIC_BOOT"),
               0x672B, 0x64FA, True, False),
        Target("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"),
               0x3C78, 0x39F9, True, True),
    ]


# --- Harness -----------------------------------------------------------------

# Stubs: id byte, then arguments, into the call hash. reply_a..reply_e read
# five scripted streams (A: plain results, B: what AT+CIFSR leaves in
# last_ip[0], C: stream reader events, D: PUBLISH parse results, E: the
# stream state after a PUBACK); past its scripted bytes a stream draws from
# the case PRNG.
COMMON_OPS = r"""
op_table: DEFW op_poke, op_fill, op_copy, op_case, op_raw

op_copy:
    call fetch_word
    call fetch
    ld b, a
copy_loop:
    call fetch
    ld (de), a
    inc de
    djnz copy_loop
    jp next_op

op_raw:
    call fetch
    ld (trace_raw), a
    jp next_op

op_case:
    call fetch
    add a, a
    ld e, a
    ld d, 0
    ld hl, entry_table
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld (entry_call + 1), hl
    call fetch
    ld (case_arg), a
    ld hl, state_table
    ld b, STATE_COUNT
state_in:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    call fetch
    pop hl
    ld (de), a
    djnz state_in
    call fetch_word
    ld (seed), de
    call fetch
    ld (mask_a), a
    ld hl, stream_ptrs
    ld b, 5
streams_in:
    push bc
    push hl
    call fetch
    ld c, a
    ld b, 0
    ld de, (script_ptr)
    pop hl
    ld (hl), e
    inc hl
    ld (hl), d
    inc hl
    ex de, hl
    push hl
    add hl, bc
    ld (script_ptr), hl
    ex de, hl
    ld (hl), e
    inc hl
    ld (hl), d
    inc hl
    pop de
    pop bc
    djnz streams_in
    ld hl, stream_ptrs
    ld de, stream_starts
    ld bc, 20
    ldir
    ld hl, 0
    ld (hash), hl
    ld (count), hl
    ld (read_calls), hl
    ld (frame_calls), hl
    ld (timeout_left), hl
    ld (last_sub_id), hl
    ld a, (case_arg)
    ld l, a
    ld h, 0xc3
    ld bc, 0x1357
    ld de, 0x2468
    ld a, 0x99
entry_call:
    call 0
    ld a, l
    call log_a
    ld hl, stream_ptrs
    ld de, stream_starts
    ld b, 5
consumed_out:
    ld a, (de)
    ld c, a
    ld a, (hl)
    sub c
    call log_a
    inc hl
    inc hl
    inc hl
    inc hl
    inc de
    inc de
    inc de
    inc de
    djnz consumed_out
    ld hl, (hash)
    call log_hl
    ld hl, (count)
    call log_hl
    ld hl, (read_calls)
    call log_hl
    ld hl, (frame_calls)
    call log_hl
    ld hl, state_table
    ld b, STATE_COUNT
state_out:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (de)
    call log_a
    djnz state_out
    ld hl, PKT
    ld b, 96
    call sum_block
    ld hl, slots
    ld b, 150
    call sum_block
    jp next_op

; Log a 16-bit hash of B bytes at HL.
sum_block:
    ld de, 0
sum_loop:
    ex de, hl
    add hl, hl
    ld a, h
    adc a, 0
    ld h, a
    ex de, hl
    ld a, (hl)
    xor e
    ld e, a
    inc hl
    djnz sum_loop
    ex de, hl
    jp log_hl

; hash = hash * 33 ^ A; every register kept.
trace_a:
    push hl
    push de
    push af
    ld a, (trace_raw)
    or a
    jr z, trace_hash
    pop af
    push af
    call log_a
trace_hash:
    ld hl, (hash)
    ld d, h
    ld e, l
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    pop af
    push af
    xor l
    ld l, a
    ld (hash), hl
    ld hl, (count)
    inc hl
    ld (count), hl
    pop af
    pop de
    pop hl
    ret

trace_hl:
    ld a, l
    call trace_a
    ld a, h
    jp trace_a

; The string at HL with its NUL, at most 64 bytes; HL ends past it.
trace_str:
    push bc
    ld b, 64
trace_str_loop:
    ld a, (hl)
    call trace_a
    inc hl
    or a
    jr z, trace_str_done
    djnz trace_str_loop
trace_str_done:
    pop bc
    ret

; B > 0 bytes at HL.
trace_block:
    ld a, (hl)
    call trace_a
    inc hl
    djnz trace_block
    ret

; 16-bit xorshift; A = H of the new state.
prng:
    ld hl, (seed)
    ld a, h
    rra
    ld a, l
    rra
    xor h
    ld h, a
    ld a, l
    rra
    ld a, h
    rra
    xor l
    ld l, a
    xor h
    ld h, a
    ld (seed), hl
    ret

; A = next byte of stream (HL = its pointer pair), carry set past its end.
stream_next:
    push de
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ex de, hl
    or a
    sbc hl, de
    add hl, de
    jr nc, stream_past
    ld a, (hl)
    inc hl
    ex de, hl
    pop hl
    dec hl
    ld (hl), d
    dec hl
    ld (hl), e
    pop de
    or a
    ret
stream_past:
    pop hl
    pop de
    scf
    ret

reply_a:
    push hl
    ld hl, stream_ptrs
    call stream_next
    jr nc, reply_done
    push bc
    call prng
    ld a, (mask_a)
    and l
    jr z, reply_a_zero
    ld a, h
    rlca
    rlca
    and 3
    ld c, a
    ld b, 0
    ld hl, reply_a_table
    add hl, bc
    ld a, (hl)
reply_a_zero:
    pop bc
reply_done:
    pop hl
    ret
reply_a_table: DEFB 1, 1, 2, 9

reply_b:
    push hl
    ld hl, stream_ptrs + 4
    call stream_next
    jr nc, reply_done
    call prng
    and 1
    jr z, reply_done
    ld a, 0x31
    jr reply_done

; Carry set past the script.
reply_c:
    push hl
    ld hl, stream_ptrs + 8
    call stream_next
    pop hl
    ret

reply_d:
    push hl
    ld hl, stream_ptrs + 12
    call stream_next
    jr nc, reply_done
    call prng
    jr reply_done

reply_e:
    push hl
    ld hl, stream_ptrs + 16
    call stream_next
    jr nc, reply_done
    call prng
    and 7
    jr z, reply_done
    ld a, 1
    jr reply_done

ret_reply_a:
    call reply_a
    ld l, a
scramble:
    ld h, 0x77
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ld a, 0x5a
    ret

; Arguments: HL = SP + 2 at entry, minus the caller of this helper.
arg_ptr:
    ld hl, 4
    add hl, sp
    ret

_spectrum_net_at_cmd:
    ld a, 0x01
    call trace_a
    call arg_ptr
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    ex de, hl
    push hl
    call trace_str
    ld h, b
    ld l, c
    call trace_hl
    pop hl
    inc hl
    inc hl
    inc hl
    ld a, (hl)
    cp 'C'
    jr nz, at_cmd_done
    inc hl
    ld a, (hl)
    cp 'I'
    jr nz, at_cmd_done
    inc hl
    ld a, (hl)
    cp 'F'
    jr nz, at_cmd_done
    call reply_b
    cp 0xff
    jr z, at_cmd_done
    ld (_last_ip), a
at_cmd_done:
    pop de                       ; callee: drop command and frames
    pop bc
    pop bc
    push de
    jp ret_reply_a

_spectrum_uart_flush:
    ld a, 0x02
    call trace_a
    call trace_hl
    jp scramble

_spectrum_net_guard_wait:
    ld a, 0x03
    call trace_a
    call trace_hl
    jp scramble

_spectrum_info_line:
    ld a, 0x04
    call trace_a
    call trace_str
    jp scramble

_spectrum_frame_wait:
    ld a, 0x05
    call trace_a
    jp scramble

_spectrum_gui_tick:
    ld a, 0x06
    call trace_a
    jp scramble

_spectrum_info_show_preflight:
    ld a, 0x07
    call trace_a
    jp scramble

_spectrum_net_start_uart:
    ld a, 0x08
    call trace_a
    jp scramble

_spectrum_gui_set_connected:
    ld a, 0x09
    call trace_a
    ld a, l
    call trace_a
    jp scramble

_mqtt_enter_stream_mode:
    ld a, 0x0d
    call trace_a
    call reply_a
    ld (_mqtt_stream_active), a
    ld l, a
    jp scramble

_mqtt_abort_stream_mode:
    ld a, 0x0e
    call trace_a
    xor a
    ld (_mqtt_stream_active), a
    jp scramble

; CONNECT bytes 0x10, 0x11, ...: the length comes from stream A.
_mqtt_connect_packet_ovl:
    ld a, 0x0f
    call trace_a
    call reply_a
    push af
    ld hl, PKT
    ld b, a
    ld c, 0x10
    or a
    jr z, connect_done
connect_fill:
    ld (hl), c
    inc hl
    inc c
    djnz connect_fill
connect_done:
    pop af
    ld l, a
    ld h, 0xa5
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ret

_mqtt_send_raw_packet:
    ld a, 0x10
    call trace_a
    call arg_ptr
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld b, (hl)
    ex de, hl
    call trace_hl
    ld a, b
    call trace_a
    or a
    call nz, trace_block
    jp ret_reply_a

; Writes its scripted length of packet bytes over out, after reading the
; topic (and payload) as a builder copies them first.
packet_out:
    call reply_a
    push af
    ld b, a
    or a
    jr z, packet_out_done
    ld c, 0x80
packet_out_fill:
    ld (hl), c
    inc hl
    inc c
    djnz packet_out_fill
packet_out_done:
    pop af
    ld l, a
    jp scramble

; (out, cap, id, topic)
_spectrum_mqtt_subscribe:
    ld a, 0x11
    call trace_a
    call arg_ptr
    call trace_word_at
    ld a, (hl)
    call trace_a
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld (last_sub_id), de
    ex de, hl
    call trace_hl
    ex de, hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    call trace_str
    call arg_ptr
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    jr packet_out

; (out, cap, id, topic, payload, retain)
_spectrum_mqtt_publish:
    ld a, 0x12
    call trace_a
    call arg_ptr
    call trace_word_at
    ld a, (hl)
    call trace_a
    inc hl
    call trace_word_at
    push hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    call trace_str
    pop hl
    inc hl
    inc hl
    push hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    call trace_str
    pop hl
    inc hl
    inc hl
    ld a, (hl)
    call trace_a
    call arg_ptr
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    jr packet_out

; Trace the word at HL; HL ends past it.
trace_word_at:
    ld a, (hl)
    call trace_a
    inc hl
    ld a, (hl)
    call trace_a
    inc hl
    ret

; Events from stream C: 0 lo hi = that many timeouts, 1 n bytes = a packet,
; 2 lo hi = that result, 3 v = set the pending key and read on,
; 4 q = the SUBACK of the last SUBSCRIBE, 5 rc = an accepted CONNACK frame.
_mqtt_read_stream_packet:
    ld hl, (read_calls)
    inc hl
    ld (read_calls), hl
    ld hl, (timeout_left)
    ld a, h
    or l
    jr z, read_event
    dec hl
    ld (timeout_left), hl
    ld hl, 0xfffc
    jp read_done
read_event:
    call reply_c
    jp c, read_failed
    cp 1
    jp z, read_packet
    cp 2
    jr z, read_result
    cp 3
    jr z, read_pending
    cp 4
    jr z, read_suback
    cp 5
    jr z, read_connack
    cp 6
    jr z, read_unsuback
    call reply_c
    ld l, a
    call reply_c
    ld h, a
    dec hl
    ld (timeout_left), hl
    ld hl, 0xfffc
    jr read_done
read_pending:
    call reply_c
    ld (_spectrum_input_pending_event), a
    jr read_event
read_result:
    call reply_c
    ld l, a
    call reply_c
    ld h, a
    jr read_done
read_suback:
    ld hl, STREAM
    ld (hl), 0x90
    inc hl
    ld (hl), 3
    inc hl
    ld de, (last_sub_id)
    ld (hl), d
    inc hl
    ld (hl), e
    inc hl
    call reply_c
    ld (hl), a
    ld hl, 5
    jr read_done
read_connack:
    ld hl, STREAM
    ld (hl), 0x20
    inc hl
    ld (hl), 2
    inc hl
    ld (hl), 0
    inc hl
    call reply_c
    ld (hl), a
    ld hl, 4
    jr read_done
read_unsuback:
    ld hl, STREAM
    ld (hl), 0xb0
    inc hl
    ld (hl), 2
    inc hl
    ld de, (last_sub_id)
    ld (hl), d
    inc hl
    ld (hl), e
    ld hl, 4
    jr read_done
; Past its script the reader fails, so a wait ends.
read_failed:
    ld hl, 0xfffe
    jr read_done
read_packet:
    call reply_c
    ld b, a
    ld c, a
    ld de, STREAM
read_copy:
    call reply_c
    ld (de), a
    inc de
    djnz read_copy
    ld l, c
    ld h, 0
read_done:
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ret

_net_wait_frame:
    ld hl, (frame_calls)
    inc hl
    ld (frame_calls), hl
    jp scramble

_mqtt_consume_stream_packet:
    ld a, 0x13
    call trace_a
    ld a, l
    call trace_a
    jp scramble

_mqtt_payload_slot:
    ld a, 0x14
    call trace_a
    ld a, l
    call trace_a
    ld h, 0
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, de
    add hl, hl
    ld de, slots
    add hl, de
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ret

; (packet, len, payload, cap, id_ptr, flags_ptr) <- stream D:
; result lo, hi, id lo, hi, flags. A result >= 0 keeps its low 5 bits
; and writes that many payload bytes.
_spectrum_mqtt_parse_publish:
    ld a, 0x15
    call trace_a
    call arg_ptr
    call trace_word_at
    ld a, (hl)
    call trace_a
    inc hl
    call trace_word_at
    ld a, (hl)
    call trace_a
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    call reply_d
    ld c, a
    call reply_d
    ld b, a
    call reply_d
    ld (de), a
    inc de
    call reply_d
    ld (de), a
    pop hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    call reply_d
    ld (de), a
    bit 7, b
    jr nz, parse_done
    ld a, c
    and 0x1f
    ld c, a
    ld b, 0
    jr z, parse_done
    call arg_ptr
    inc hl
    inc hl
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld h, c
    ld l, 0x61
parse_fill:
    ld a, l
    ld (de), a
    inc de
    inc l
    dec h
    jr nz, parse_fill
parse_done:
    ld h, b
    ld l, c
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ret

_mqtt_puback_id:
    ld a, 0x16
    call trace_a
    call trace_hl
    call reply_e
    ld (_mqtt_stream_active), a
    jp scramble

_spectrum_net_mqtt_side_suffix:
    ld a, 0x15
    call trace_a
    ld a, l
    call trace_a
    ld hl, suffix_out_str
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ret
_spectrum_net_mqtt_out_ack_suffix:
    ld a, 0x1e
    ld hl, suffix_out_ack
    jr suffix_out
_spectrum_net_mqtt_in_suffix:
    ld a, 0x17
    ld hl, suffix_in
    jr suffix_out
_spectrum_net_mqtt_in_ack_suffix:
    ld a, 0x18
    ld hl, suffix_in_ack
    jr suffix_out
_spectrum_net_mqtt_peer_presence_suffix:
    ld a, 0x19
    ld hl, suffix_peer
    jr suffix_out
_spectrum_net_mqtt_presence_suffix:
    ld a, 0x1a
    ld hl, suffix_presence
suffix_out:
    call trace_a
    ld de, 0xa5a5
    ld bc, 0x3c3c
    ret

_spectrum_net_mqtt_presence_payload:
    ld a, 0x1b
    call trace_a
    ld a, l
    call trace_a
    ld hl, presence_text
    jr suffix_out

_spectrum_net_mqtt_setup_payload:
    ld a, 0x1c
    call trace_a
    ex de, hl
    ld hl, setup_text
setup_copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, setup_copy
    jp scramble

; The C wait classifies with the resident mqtt_min.c helper (the ASM
; inlines it): packet at SP+2, length at SP+4, 0 for an empty packet.
_spectrum_mqtt_type:
    ld hl, 4
    add hl, sp
    ld a, (hl)
    or a
    jr z, type_done
    dec hl
    ld a, (hl)
    dec hl
    ld l, (hl)
    ld h, a
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    and 0x0f
type_done:
    ld l, a
    jp scramble

; The C wait copies with it; plain forward copy of disjoint buffers.
_netchesszx_asm_net_copy:
    ld hl, 2
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    push bc
    ld b, h
    ld c, l
    pop hl
    ld a, b
    or c
    ret z
    ldir
    ret

state_table:
    DEFW _last_ip, _last_ip + 17, _mqtt_next_id, _mqtt_next_id + 1
    DEFW _mqtt_stream_len, _mqtt_stream_active, _mqtt_payload_count
    DEFW _mqtt_payload_head, _spectrum_input_pending_event
    DEFW _netchesszx_session_role, _netchesszx_host_color_ready
    DEFW CTX, CTX + 1, CTX + 2
STATE_COUNT EQU 14

entry_table:
    DEFW _net_preflight_ovl, _mqtt_connect_start_ovl, _mqtt_activate_side_ovl
    DEFW _mqtt_probe_seat_ovl, _mqtt_wait_packet_ovl

case_arg: DEFB 0
mask_a: DEFB 0
trace_raw: DEFB 0
seed: DEFW 1
hash: DEFW 0
count: DEFW 0
read_calls: DEFW 0
frame_calls: DEFW 0
timeout_left: DEFW 0
last_sub_id: DEFW 0
stream_ptrs: DEFS 20
stream_starts: DEFS 20
slots: DEFS 150

_last_ip: DEFS 18
_mqtt_next_id: DEFW 0
_mqtt_stream_len: DEFB 0
_mqtt_stream_active: DEFB 0
_mqtt_payload_count: DEFB 0
_mqtt_payload_head: DEFB 0
_spectrum_input_pending_event: DEFB 0
_netchesszx_session_role: DEFB 0
_netchesszx_host_color_ready: DEFB 0
_netchesszx_mqtt_port: DEFW 1883
_netchesszx_mqtt_code: DEFS 17
_netchesszx_mqtt_host: DEFS 40
presence_text: DEFS 10
setup_text: DEFS 10
_mqtt_will_topic_prefix:
    DEFM "netchesszx/v1/"
    DEFB 0
suffix_out_str:
    DEFM "out"
    DEFB 0
suffix_out_ack:
    DEFM "out/ack"
    DEFB 0
suffix_in:
    DEFM "in"
    DEFB 0
suffix_in_ack:
    DEFM "in/ack"
    DEFB 0
suffix_peer:
    DEFM "peer"
    DEFB 0
suffix_presence:
    DEFM "presence"
    DEFB 0
"""

ESP_STUBS = r"""
_spectrum_net_ensure_command_mode:
    ld a, 0x0a
    call trace_a
    jp ret_reply_a

_spectrum_net_at_cipserver_0:
    DEFM "AT+CIPSERVER=0"
    DEFB 0
_spectrum_net_at_cipclose:
    DEFM "AT+CIPCLOSE"
    DEFB 0
_spectrum_net_at_cipmux_0:
    DEFM "AT+CIPMUX=0"
    DEFB 0
_spectrum_net_at_cipmode_0:
    DEFM "AT+CIPMODE=0"
    DEFB 0
"""

NEXT_STUBS = r"""
_spectrum_next_ensure_command_mode:
    ld a, 0x0b
    call trace_a
    jp ret_reply_a

_spectrum_next_preflight_command_mode:
    ld a, 0x0c
    call trace_a
    jp ret_reply_a
"""

SPXN_STUBS = r"""
_mqtt_connect_transport_start_ovl:
    ld a, 0x1d
    call trace_a
    jp ret_reply_a
"""

# Module definitions the harness replaces: unchanged C next to the code under
# test, whose own callees are hardware.
REPLACED = {
    "esp": ("_mqtt_enter_stream_mode", "_spectrum_mqtt_subscribe",
            "_spectrum_mqtt_publish", "_spectrum_uart_flush",
            "_spectrum_net_start_uart"),
    "next": ("_spectrum_next_ensure_command_mode",
             "_spectrum_next_preflight_command_mode"),
    "spxn": ("_mqtt_connect_transport_start_ovl", "_spectrum_mqtt_subscribe",
             "_spectrum_mqtt_publish", "_mqtt_enter_stream_mode"),
}


def harness_text(target: Target) -> str:
    stubs = COMMON_OPS
    if target.esp:
        stubs += ESP_STUBS
        if target.next_ui:
            stubs += NEXT_STUBS
    else:
        stubs += SPXN_STUBS
    return (
        f"LOG_ADDR EQU {LOG_ADDR}\nPKT EQU {target.pkt}\nSTREAM EQU {target.stream}\n"
        "CTX EQU 0x5fe0\n" + INTERPRETER + stubs
    )


def prepare_module(module: str, target: Target) -> str:
    names = REPLACED["esp"] + REPLACED["next"] if target.esp else REPLACED["spxn"]
    externs = []
    for name in names:
        if f"\n{name}:" not in module:
            continue
        module = module.replace(f"\n{name}:", f"\n{name}_module:")
        if f"GLOBAL {name}\n" not in module and f"GLOBAL\t{name}\n" not in module:
            externs.append(name)
    return module + "".join(f"EXTERN {name}\n" for name in externs)


# --- Cases -------------------------------------------------------------------

def timeouts(n: int) -> bytes:
    return bytes((0, n & 255, n >> 8))


def packet(data: bytes) -> bytes:
    assert 1 <= len(data) <= 160
    return bytes((1, len(data))) + data


def result(value: int) -> bytes:
    value &= 0xFFFF
    return bytes((2, value & 255, value >> 8))


def pending(value: int) -> bytes:
    return bytes((3, value))


def suback(qos: int = 0) -> bytes:
    return bytes((4, qos))


def connack(rc: int = 0) -> bytes:
    return bytes((5, rc))


def unsuback() -> bytes:
    return bytes((6,))


@dataclass
class Case:
    entry: int
    arg: int = 0
    state: dict = field(default_factory=dict)
    seed: int = 1
    mask: int = 7
    a: bytes = b""
    b: bytes = b""
    c: bytes = b""
    d: bytes = b""
    e: bytes = b""
    expect: int | None = None
    name: str = ""

    def encode(self) -> bytes:
        base = {
            "_last_ip": 0x31, "_last_ip+17": 0x77, "_mqtt_next_id": 0x34,
            "_mqtt_next_id+1": 0x12, "_mqtt_stream_len": 0x21,
            "_mqtt_stream_active": 1, "_mqtt_payload_count": 0,
            "_mqtt_payload_head": 0, "_spectrum_input_pending_event": 0,
            "_netchesszx_session_role": 0, "_netchesszx_host_color_ready": 0,
            "CTX": 0x55, "CTX+1": 0x66, "CTX+2": 0,
        }
        base.update(self.state)
        out = bytearray((4, self.entry, self.arg))
        out += bytes(base[name] & 255 for name in STATE)
        seed = self.seed & 0xFFFF or 1
        out += bytes((seed & 255, seed >> 8, self.mask))
        for stream in (self.a, self.b, self.c, self.d, self.e):
            assert len(stream) <= 255, self.name
            out += bytes((len(stream),)) + stream
        return bytes(out)


def ids(next_id: int, n: int) -> list[int]:
    out = []
    for _ in range(n):
        out.append(next_id)
        next_id = (next_id + 1) & 0xFFFF or 1
    return out


def preflight_cases(rng: random.Random, next_ui: bool) -> list[Case]:
    cases = []
    for quiet in (0, 1, 0xFF):
        for esp in (0, 1, 2):
            for cw in ((1,) if quiet else (0, 1)):  # quiet skips the Wi-Fi step
                for found in list(range(1, 9)) + [None]:
                    a = bytearray((esp,))
                    if esp and not quiet:
                        a += bytes((rng.choice((0, 1)), cw))
                        if not cw:
                            a.append(rng.choice((0, 1)))
                        a += bytes(rng.choice((0, 1, 3)) for _ in range(6 + next_ui))
                    b = bytes([0] * ((found or 9) - 1) + ([0x31] if found else []))
                    a += bytes(rng.choice((0, 1)) for _ in range(9))
                    expect = 1
                    cases.append(Case(PREFLIGHT, state={"CTX+2": quiet,
                                                        "_last_ip": rng.choice((0, 0x31))},
                                      a=bytes(a), b=b, expect=expect,
                                      name=f"preflight q{quiet} esp{esp} cw{cw} ip{found}"))
    for n in range(40):
        cases.append(Case(PREFLIGHT, state={"CTX+2": rng.choice((0, 0, 1)),
                                            "_last_ip": rng.choice((0, 0x31))},
                          seed=rng.getrandbits(16), mask=rng.choice((3, 7, 15)),
                          expect=1, name=f"preflight random {n}"))
    return cases


def session_path(rng: random.Random, fail_at: int | None, first_id: int,
                 subscribes: int, publishes: int) -> tuple[bytes, bytes]:
    """Stream A and C for subscribes and publishes that all succeed, except the
    reply step fail_at (0-based over the 3 steps of each SUBSCRIBE and the 2 of
    each PUBLISH)."""
    a = bytearray()
    c = bytearray()
    step = 0
    for _ in range(subscribes):
        for kind in ("len", "send", "reply"):
            bad = step == fail_at
            step += 1
            if kind == "len":
                a.append(0 if bad else rng.choice((5, 9, 55)))
                if bad:
                    return bytes(a), bytes(c)
            elif kind == "send":
                a.append(0 if bad else rng.choice((1, 1, 2)))
                if bad:
                    return bytes(a), bytes(c)
            else:
                c += timeouts(rng.choice((1, 3))) if rng.random() < 0.3 else b""
                if bad:
                    c += rng.choice((suback(3), suback(0x80), result(-2),
                                     packet(b"\x90\x02\x00\x01"), packet(b"\xb0\x02")))
                    return bytes(a), bytes(c)
                c += suback(rng.choice((0, 1, 2)))
    for _ in range(publishes):
        for kind in ("len", "send"):
            bad = step == fail_at
            step += 1
            a.append(0 if bad else (rng.choice((7, 30)) if kind == "len" else 1))
    return bytes(a), bytes(c)


def start_cases(rng: random.Random, next_ui: bool) -> list[Case]:
    cases = []

    def warm(ok_until: int, last_ip: int, found: int | None) -> tuple[bytes, bytes]:
        # ensure, CIPRECVMODE, CWMODE(, CWMODE_DEF), CWAUTOCONN, CIFSR x3
        a = bytearray()
        if ok_until == 0:
            return bytes((0,)), b""
        a.append(1)
        if ok_until == 1:
            return bytes(a + b"\x00"), b""
        a.append(1)
        cw = rng.choice((0, 1))
        a.append(cw)
        if not cw:
            a.append(rng.choice((0, 1)))
        a.append(rng.choice((0, 1)))
        b = b""
        if not last_ip:
            n = found or 3
            a += bytes(rng.choice((0, 1)) for _ in range(n))
            b = bytes([0] * (n - 1) + ([0x31] if found else [0]))
        return bytes(a), b

    def open_session(fail: str | None) -> tuple[bytes, bytes]:
        steps = ("cipstart", "enter", "len", "send", "wait", "type", "rc")
        a = bytearray()
        c = bytearray()
        for s in steps:
            bad = s == fail
            if s == "cipstart":
                a.append(0 if bad else 1)
            elif s == "enter":
                a.append(0 if bad else 1)
            elif s == "len":
                a.append(0 if bad else rng.choice((4, 12)))
            elif s == "send":
                a.append(0 if bad else 1)
            elif s == "wait":
                if bad:
                    c += rng.choice((result(-2), timeouts(2000), packet(b"\xe0\x00")))
                    return bytes(a), bytes(c)
            elif s == "type":
                if bad:
                    c += packet(b"\x20\x03\x00\x00")
                    return bytes(a), bytes(c)
            elif s == "rc":
                c += connack(rng.choice((1, 5)) if bad else 0)
            if bad:
                return bytes(a), bytes(c)
        return bytes(a), bytes(c)

    opens = (None, "cipstart", "enter", "len", "send", "wait", "type", "rc")
    # Warm-up branches.
    for ok_until in (0, 1):
        a, b = warm(ok_until, 0x31, None)
        cases.append(Case(START, a=a, b=b, expect=0, name=f"start warm{ok_until}"))
    for found in (1, 2, 3, None):
        a, b = warm(9, 0, found)
        a2, c2 = open_session(None)
        sa, sc = session_path(rng, None, 1, 1, 0)
        cases.append(Case(START, state={"_last_ip": 0, "_netchesszx_session_role": 1},
                          a=a + (a2 + sa if found else b""), b=b,
                          c=(c2 + sc) if found else b"",
                          expect=1 if found else 0, name=f"start cifsr{found}"))
    # First open fails, then retry.
    for first in opens[1:]:
        for key in (CANCEL, 0, 0x8B):
            for ensure in (0, 1):
                for second in (None, "cipstart", "rc"):
                    a, b = warm(9, 0x31, None)
                    a1, c1 = open_session(first)
                    a += a1
                    c = c1
                    if key != CANCEL:
                        a += bytes((ensure,))
                        if ensure:
                            a += bytes(rng.choice((0, 1)) for _ in range(4))
                            a2, c2 = open_session(second)
                            a += a2
                            c += c2
                            if second is None:
                                sa, sc = session_path(rng, None, 1, 1, 0)
                                a += sa
                                c += sc
                    ok = key != CANCEL and ensure and second is None
                    cases.append(Case(START, state={"_netchesszx_session_role": 1,
                                                    "_spectrum_input_pending_event": key},
                                      a=a, b=b, c=c, expect=int(bool(ok)),
                                      name=f"start retry {first} key{key} ens{ensure} {second}"))
                    if key == CANCEL or not ensure:
                        break
    # Meta subscribe failures, then the session decision.
    for fail_at in (0, 1, 2):
        a, b = warm(9, 0x31, None)
        a2, c2 = open_session(None)
        sa, sc = session_path(rng, fail_at, 1, 1, 0)
        cases.append(Case(START, state={"_netchesszx_session_role": 1}, a=a + a2 + sa,
                          b=b, c=c2 + sc, expect=0, name=f"start meta fail {fail_at}"))
    for role, ready in ((0, 0), (1, 0), (1, 1), (2, 1), (2, 0)):
        for fail_at in (None, 0, 2, 4, 8, 9, 11, 12, 13, 14):
            a, b = warm(9, 0x31, None)
            a2, c2 = open_session(None)
            sa, sc = session_path(rng, None, 1, 1, 0)
            activates = role == 0 or ready
            if activates:
                ta, tc = session_path(rng, fail_at, 2, 4, 3)
            else:
                ta, tc = b"", b""
            cases.append(Case(START, state={"_netchesszx_session_role": role,
                                            "_netchesszx_host_color_ready": ready},
                              a=a + a2 + sa + ta, b=b, c=c2 + sc + tc,
                              seed=rng.getrandbits(16), name=f"start role{role} ready{ready} {fail_at}"))
            if not activates:
                break
    for n in range(60):
        cases.append(Case(START, state={"_netchesszx_session_role": rng.choice((0, 1, 2)),
                                        "_netchesszx_host_color_ready": rng.choice((0, 1)),
                                        "_last_ip": rng.choice((0, 0x31)),
                                        "_spectrum_input_pending_event": rng.choice((0, 0, CANCEL))},
                          c=random_reads(rng, 12, wanted_mix=True),
                          seed=rng.getrandbits(16), mask=rng.choice((15, 31, 63)),
                          name=f"start random {n}"))
    return cases


def activate_cases(rng: random.Random, entry: int = ACTIVATE) -> list[Case]:
    cases = []
    for next_id in (1, 0x1234, 0xFFFD, 0xFFFF, 0):
        for role in (0, 1, 2):
            for fail_at in [None] + list(range(18)):
                a, c = session_path(rng, fail_at, next_id, 4, 3)
                # A failed meta PUBLISH (steps 14, 15) is followed by the
                # offline presence: let it succeed or fail.
                if fail_at in (14, 15):
                    a += bytes((rng.choice((0, 7)), rng.choice((0, 1))))
                cases.append(Case(entry, state={"_mqtt_next_id": next_id & 255,
                                                "_mqtt_next_id+1": next_id >> 8,
                                                "_netchesszx_session_role": role},
                                  a=a, c=c, seed=rng.getrandbits(16),
                                  name=f"activate id{next_id:x} role{role} {fail_at}"))
    # M7: side re-activation (_mqtt_stream_active bit 1 set) unsubscribes old
    # OUT and OUT_ACK before subscribing the new side.
    switch_rng = random.Random(777)
    for role in (0, 1):
        for fail_unsub in (None, 0, 1, 2, 3, 4, 5):
            a = bytearray()
            c = bytearray()
            failed = False
            for u in range(2):
                for idx, kind in enumerate(("len", "send", "reply")):
                    step = u * 3 + idx
                    bad = step == fail_unsub
                    if kind == "len":
                        a.append(0 if bad else 9)
                    elif kind == "send":
                        a.append(0 if bad else 1)
                    else:
                        if bad:
                            c += switch_rng.choice((result(-2), packet(b"\xb0\x03\x00\x01\x00"),
                                                    packet(b"\xb0\x02\x99\x99")))
                        else:
                            c += unsuback()
                    if bad:
                        failed = True
                        break
                if failed:
                    break
            if not failed:
                sa, sc = session_path(switch_rng, None, 3, 4, 3)
                a += sa
                c += sc
            cases.append(Case(entry, state={"_mqtt_stream_active": 3,
                                            "_netchesszx_session_role": role},
                              a=bytes(a), c=bytes(c), seed=switch_rng.getrandbits(16),
                              expect=int(not failed),
                              name=f"activate switch role{role} fail{fail_unsub}"))
    return cases


def probe_cases(rng: random.Random) -> list[Case]:
    cases = []
    for next_id in (1, 0xFFFF, 0x8000):
        for fail_at in (None, 0, 1, 2):
            a, c = session_path(rng, fail_at, next_id, 1, 0)
            cases.append(Case(PROBE, state={"_mqtt_next_id": next_id & 255,
                                            "_mqtt_next_id+1": next_id >> 8},
                              a=a, c=c, expect=int(fail_at is None),
                              name=f"probe id{next_id:x} {fail_at}"))
    for qos in (0, 1, 2, 3, 0x80, 0xFF):
        cases.append(Case(PROBE, a=bytes((9, 1)), c=suback(qos), expect=int(qos <= 2),
                          name=f"probe qos{qos}"))
    for bad in (b"\x90\x02\x12\x34\x00", b"\x90\x03\x13\x34\x00", b"\x90\x03\x12\x35\x00",
                b"\x90\x03\x12\x34\x00\x00", b"\x91\x03\x12\x34\x01"):
        cases.append(Case(PROBE, a=bytes((9, 1)), c=packet(bad),
                          expect=int(bad[1] == 3 and bad[2:4] == b"\x12\x34"),
                          name=f"probe suback {bad.hex()}"))
    return cases


def random_packet(rng: random.Random, kind: int | None = None, longest: int = 160) -> bytes:
    kind = rng.randrange(16) if kind is None else kind
    length = min(longest, rng.choice((2, 2, 3, 4, 4, 5, 9, 48, 160)))
    body = bytes(rng.getrandbits(8) for _ in range(length - 1))
    return packet(bytes(((kind << 4) | rng.randrange(16),)) + body)


def short_packet(rng: random.Random, kind: int) -> bytes:
    return packet(bytes(((kind << 4) | rng.randrange(16), 2, rng.getrandbits(8), 0)))


def random_reads(rng: random.Random, events: int, wanted_mix: bool = False) -> bytes:
    out = bytearray()
    for _ in range(events):
        if len(out) > 80:
            break
        pick = rng.random()
        if pick < 0.2:
            out += timeouts(rng.choice((1, 2, 5, 40)))
        elif pick < 0.4:
            out += random_packet(rng, 4)
        elif pick < 0.5:
            out += random_packet(rng, 13)
        elif pick < 0.65:
            out += random_packet(rng, 3)
        elif pick < 0.75 and wanted_mix:
            out += rng.choice((suback(rng.choice((0, 1, 3))), connack(rng.choice((0, 0, 1)))))
        elif pick < 0.8:
            out += random_packet(rng)
        elif pick < 0.85:
            out += result(rng.choice((-2, -1, 0, -3, -5, -32768)))
        elif pick < 0.9:
            out += pending(rng.choice((CANCEL, 0, 0x8B)))
        else:
            out += random_packet(rng, rng.choice((2, 9)))
    return bytes(out)


def wait_cases(rng: random.Random) -> list[Case]:
    cases = []
    wanted_values = (2, 9, 3, 4, 13, 0, 15)
    # Frame budget: 1999 or 2000 timeouts, other packets spending frames.
    for wanted in (2, 9):
        for c, ok in ((timeouts(1999) + random_packet(rng, wanted), 1),
                      (timeouts(2000) + random_packet(rng, wanted), 0),
                      (timeouts(1998) + random_packet(rng, 4) + random_packet(rng, wanted), 1),
                      (timeouts(1998) + random_packet(rng, 4) + timeouts(1) + random_packet(rng, wanted), 0),
                      (timeouts(500) + packet(b"\xd0\x00") + random_packet(rng, wanted), 1)):
            cases.append(Case(WAIT, arg=wanted, c=c, expect=ok, name=f"wait budget {wanted}"))
    # Every type against every wanted value, at the edge lengths.
    for wanted in wanted_values:
        for kind in range(16):
            for length in (2, 3, 160) if wanted in (2, 9) else (2, 3):
                body = bytes(((kind << 4) | 0x0B,)) + bytes(rng.getrandbits(8) for _ in range(length - 1))
                for active in (0, 1):
                    cases.append(Case(WAIT, arg=wanted, state={"_mqtt_stream_active": active},
                                      c=packet(body) + short_packet(rng, wanted),
                                      name=f"wait type{kind} len{length} w{wanted} a{active}"))
    # Failures and the pending key, before and between reads.
    for value in (-1, -2, -3, -5, 0, -32768, -260, -32516):
        cases.append(Case(WAIT, arg=9, c=timeouts(3) + result(value), expect=0,
                          name=f"wait result {value}"))
    for key in (CANCEL, 0x8B, 0):
        cases.append(Case(WAIT, arg=2, state={"_spectrum_input_pending_event": key},
                          c=random_packet(rng, 2), name=f"wait key{key}"))
        cases.append(Case(WAIT, arg=2, c=timeouts(4) + pending(key) + timeouts(2) + random_packet(rng, 2),
                          name=f"wait key{key} later"))
        cases.append(Case(WAIT, arg=9, c=random_packet(rng, 4) + pending(key) + random_packet(rng, 9),
                          name=f"wait key{key} after puback"))
    # PUBLISH queueing: queue states, parse results, PUBACK dropping the stream.
    parse_results = ((0xFFFF, 0x1234, 0x01), (0, 0, 0), (5, 1, 0x80), (31, 0xFFFF, 0x55),
                     (0x8000, 7, 2), (48, 0x4242, 0xFF))
    for head in (0, 1, 2):
        for count in (0, 1, 2, 3):
            for ret, pid, flags in parse_results:
                for active in (1, 0):
                    d = bytes((ret & 255, ret >> 8, pid & 255, pid >> 8, flags))
                    cases.append(Case(WAIT, arg=9, state={"_mqtt_payload_head": head,
                                                          "_mqtt_payload_count": count},
                                      c=random_packet(rng, 3) + short_packet(rng, 9),
                                      d=d, e=bytes((active,)),
                                      name=f"wait publish h{head} c{count} r{ret:x} a{active}"))
    # Several queued PUBLISH packets in one wait.
    for n in range(30):
        c = b"".join(random_packet(rng, 3, 48) for _ in range(rng.randrange(1, 5))) + short_packet(rng, 2)
        cases.append(Case(WAIT, arg=2, state={"_mqtt_payload_head": rng.randrange(3),
                                              "_mqtt_payload_count": rng.randrange(3)},
                          c=c, seed=rng.getrandbits(16), name=f"wait queue {n}"))
    for n in range(150):
        cases.append(Case(WAIT, arg=rng.choice(wanted_values),
                          state={"_mqtt_payload_head": rng.randrange(3),
                                 "_mqtt_payload_count": rng.randrange(4),
                                 "_mqtt_stream_active": rng.choice((0, 1, 1, 1)),
                                 "_spectrum_input_pending_event": rng.choice((0, 0, 0, CANCEL))},
                          c=random_reads(rng, rng.randrange(1, 10)),
                          seed=rng.getrandbits(16), name=f"wait random {n}"))
    return cases


TEXTS = (
    (b"AB12", b"broker.example", b"O1", b"S1"),
    (b"", b"10.0.0.2", b"OH12345", b"SW1234567"),
    (b"NETCHESS-1234567", b"mqtt.local", b"O", b""),
    # Room letters D and E name the public fallback brokers.
    (b"ND0A1B", b"broker.example", b"O1", b"S1"),
    (b"NE0A1B", b"mqtt.local", b"O", b"S"),
)


def text_records(texts: tuple[bytes, bytes, bytes, bytes]) -> list[tuple[str, bytes]]:
    names = ("_netchesszx_mqtt_code", "_netchesszx_mqtt_host", "presence_text", "setup_text")
    return [(name, value + b"\0") for name, value in zip(names, texts)]


def batches(cases: list[Case]) -> list[list[Case]]:
    out, current, size = [], [], 0
    for case in cases:
        blob = len(case.encode())
        if current and size + blob > SCRIPT_BUDGET:
            out.append(current)
            current, size = [], 0
        current.append(case)
        size += blob
    if current:
        out.append(current)
    return out


def script_for(batch: list[Case], texts) -> str:
    lines = ["script:"]
    for name, value in text_records(texts):
        lines.append(f"    DEFB 3\n    DEFW {name}\n    DEFB {len(value)}," + ",".join(map(str, value)))
    for case in batch:
        lines.append("    DEFB " + ",".join(map(str, case.encode())))
    lines.append("    DEFB 0")
    return "\n".join(lines) + "\n"


def run_batch(job) -> tuple[bytes, bytes]:
    target, modules, batch, texts, index = job
    logs = []
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_connect_") as name:
        tmp = Path(name)
        harness = harness_text(target) + script_for(batch, texts)
        for kind, module in zip(("asm", "c"), modules):
            logs.append(link_and_run(
                tmp, f"{kind}{index}", module, harness, ("_mqtt_wait_packet_ovl",),
                imports=ENTRIES[:4]))
    return logs[0], logs[1]


def run_target(target: Target, cases: list[Case]) -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_connect_cc_") as name:
        tmp = Path(name)
        modules = []
        for native in (1, 0):
            module = compile_module(SOURCE, tmp / f"mqtt_connect_{native}.asm",
                                    target.defines + (f"-DMQTT_CONNECT_ASM={native}",))
            assert ("mca_open_session:" in module) == (native and target.esp), target.label
            assert ("mqw_publish:" in module) == bool(native), target.label
            modules.append(prepare_module(module, target))
    jobs = []
    groups = batches(cases)
    for index, batch in enumerate(groups):
        jobs.append((target, modules, batch, TEXTS[index % len(TEXTS)], index))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(run_batch, jobs))
    for (target_, _, batch, _, index), (asm_log, c_log) in zip(jobs, results):
        assert len(asm_log) == len(c_log) == RECORD * len(batch), (target.label, index, len(asm_log))
        for number, case in enumerate(batch):
            got = asm_log[number * RECORD:(number + 1) * RECORD]
            want = c_log[number * RECORD:(number + 1) * RECORD]
            assert got == want, (target.label, case.name, got.hex(), want.hex())
            if case.expect is not None:
                assert got[0] == case.expect, (target.label, case.name, got[0])
    return len(cases)


def main() -> None:
    rng = random.Random(0x3C3)
    jobs = []
    for target in esp_targets():
        cases = (preflight_cases(rng, target.next_ui) + start_cases(rng, target.next_ui)
                 + activate_cases(rng) + probe_cases(rng) + wait_cases(rng))
        jobs.append((target, cases))
    spxn_dir = os.environ.get("SPXN_DIR") or "C:/dev/SpectraNext/driver"
    if (Path(spxn_dir) / "spxn.h").is_file():
        target = Target("SpectraNext", ("-DNETCHESSZX_SPECTRANEXT", "-DNETCHESSZX_FS_XFS",
                                        "-DNETCHESSZX_TZ=0", f"-I{spxn_dir}"),
                        0x672B, 0x64FA, False, False)
        cases = []
        for role, ready in ((0, 0), (1, 0), (1, 1), (2, 0)):
            for started in (0, 1, 2):
                a, c = session_path(rng, None, 1, 4, 3)
                cases.append(Case(START, state={"_netchesszx_session_role": role,
                                                "_netchesszx_host_color_ready": ready},
                                  a=bytes((started,)) + a, c=c,
                                  name=f"spxn start {started} role{role} ready{ready}"))
        cases += activate_cases(rng) + probe_cases(rng) + wait_cases(rng)
        jobs.append((target, cases))
    else:
        print("MQTT_CONNECT ASM vector: SpectraNext skipped (set SPXN_DIR)")
    for target, cases in jobs:
        count = run_target(target, cases)
        print(f"MQTT_CONNECT ASM vector passed: {target.label}, {count} cases")


if __name__ == "__main__":
    sys.exit(main())
