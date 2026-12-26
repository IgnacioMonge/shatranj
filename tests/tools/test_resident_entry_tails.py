#!/usr/bin/env python3
"""Execute the inline Z80 entries that host builds replace with C fallbacks."""

import re
import tempfile
from pathlib import Path
from asm_harness import (
    ROOT,
    assemble_vector,
    execute_vector,
    required_tool,
    symbol_address,
)

RECORD_INDICES = (0, 1, 2, 15, 954, 955, 0x7FFF, 0x8000, 0xFFFF)

HARNESS = r"""
SECTION code_user
_spectrum_overlay_context EQU 0x5fe0
test_start:
    ld sp, 0xff00
    ld ix, 0x1234
    ld iy, 0x5c3a
    ld hl, log
    ld (log_ptr), hl

    ld hl, 0x1111
    call _netchesszx_session_send_text
    call log_hl
    ld hl, 0x2222
    call _netchesszx_session_send_control_text
    call log_hl
    ld hl, 0x3333
    call _netchesszx_session_send_ack_text
    call log_hl
    call send_ping
    call log_hl
    call _netchesszx_session_send_ack_ping
    call log_hl
    call _netchesszx_session_send_start_game
    call log_hl

    call _spectrum_net_mqtt_in_suffix
    call _spectrum_net_mqtt_out_ack_suffix
    call _spectrum_net_mqtt_in_ack_suffix
    call _spectrum_net_mqtt_presence_suffix
    call _spectrum_net_mqtt_peer_presence_suffix

    ld hl, 0x3456
    push hl
    ld hl, 0x2345
    push hl
    ld hl, 0x1234
    push hl
    call restore_decode
    call log_restore
    ld hl, 0x6789
    push hl
    ld hl, 0x5678
    push hl
    ld hl, 0x4567
    push hl
    call _spectrum_restore_build_b64
    call log_restore

    ld hl, record_indices
    ld b, RECORD_INDEX_COUNT
record_loop:
    push bc
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    ex de, hl
    call record_bytes
    call log_hl
    ex de, hl
    call log_hl
    pop hl
    pop bc
    djnz record_loop

    ld hl, row_esp
    call preflight_wait
    ld hl, row_esp
    call preflight_ok
    ld hl, row_esp
    call preflight_fail
    call _preflight_line_ovl
    ld hl, row_ip
    call preflight_ok

    ld (saved_sp), sp
    ld (saved_ix), ix
    ld (saved_iy), iy
    xor a
    ld (test_result), a
test_done:
    jp test_done

; HL -> log; HL and BC survive.
log_hl:
    push de
    ex de, hl
    ld hl, (log_ptr)
    ld (hl), e
    inc hl
    ld (hl), d
    inc hl
    ld (log_ptr), hl
    ex de, hl
    pop de
    ret

_spectrum_net_send_text:
    call log_hl
    ld a, (0x5fe2)
    ld l, a
    ld h, 0
    call log_hl
    ld hl, 0x005a
    ld bc, 0xabcd
    ret

_netchesszx_session_start_text:
    ld hl, start_text
    ret

_spectrum_net_mqtt_side_suffix:
    ld h, 0
    jp log_hl

_spectrum_overlay_exec_cached:
    call log_hl
    ld hl, 0x005a
    ret

log_restore:
    call log_hl
    ld hl, (0x5fe0)
    call log_hl
    ld hl, (0x5fe2)
    call log_hl
    ld hl, (0x5fe4)
    call log_hl
    pop de
    pop hl
    pop hl
    pop hl
    push de
    ret

_preflight_line_ovl:
    ld de, (log_ptr)
    ld bc, 10
    ldir
    ld (log_ptr), de
    ret

mca_copyz:
    ld a, (hl)
    or a
    ret z
    ldi
    jr mca_copyz

test_result: DEFB 255
_NETCHESS_PROTO_ACK_PING: DEFM "ACK PING", 0
start_text: DEFM "GAME START", 0
row_esp: DEFB 7
    DEFM "ESP ", 0
row_ip: DEFB 9
    DEFM "IP ", 0
MQTT_ASM_PKT: DEFS 16
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
log_ptr: DEFW 0
record_indices:
"""


def blocks(path: str, anchor: str) -> list[str]:
    """Return the #asm bodies that follow the first occurrence of anchor."""
    text = (ROOT / path).read_text()
    bodies = re.findall(r"#asm\n(.*?)#endasm", text[text.index(anchor) :], re.S)
    return [re.sub(r"(?m)^\s*EXTERN .*\n", "", body) for body in bodies]


def main() -> None:
    wait, ok, fail = blocks(
        "src/spectrum/overlay/mqtt_connect_ovl.c",
        "static void preflight_wait_ovl(const char *row) __z88dk_fastcall",
    )[:3]
    code = "\n".join(
        (
            "send_ping:",
            blocks("src/spectrum/session/outgoing.c", "#asm")[0],
            "_setup_restart_requested: DEFB 0",
            "_spectrum_net_mqtt_send_routed:",
            blocks("src/spectrum/transport/mqtt_publish.c", "#asm")[0],
            "_spectrum_net_mqtt_in_suffix:",
            blocks("src/spectrum/session/mqtt_wire.c", "#asm")[0],
            "restore_decode:",
            blocks("src/spectrum/restore/restore.c", "#asm")[0],
            "record_bytes:",
            blocks(
                "src/spectrum/overlay/review_io_ovl.c",
                "study_record_bytes(uint16_t index)",
            )[0],
            "preflight_wait:",
            wait,
            "preflight_ok:",
            ok,
            "preflight_fail:",
            fail,
        )
    )
    table = "".join(f"    DEFW {value}\n" for value in RECORD_INDICES)
    source = (
        f"RECORD_INDEX_COUNT EQU {len(RECORD_INDICES)}\n"
        + HARNESS
        + table
        + code
        + "\nlog: DEFS 256\n"
    )
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        harness = temp / "entry_tails.asm"
        harness.write_text(source, encoding="ascii")
        binary = temp / "entry_tails.bin"
        symbols = assemble_vector(required_tool("z80asm"), harness, [], binary)
        address = lambda label: symbol_address(symbols, label)
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"), binary, symbols, counter=100000
        )
        assert result == 0 and pc == address("test_done"), output
        ram = binary.with_suffix(".ram").read_bytes()

    word = lambda at: int.from_bytes(ram[at : at + 2], "little")
    for label, want in (
        ("saved_sp", 0xFF00),
        ("saved_ix", 0x1234),
        ("saved_iy", 0x5C3A),
    ):
        assert word(address(label)) == want, (label, hex(word(address(label))))

    at = address("log")

    def take(count: int) -> list[int]:
        nonlocal at
        values = [word(at + 2 * i) for i in range(count)]
        at += 2 * count
        return values

    ack_ping = address("_NETCHESS_PROTO_ACK_PING")
    # text pointer, publish route, value returned by the link send.
    for name, text, route in (
        ("text", 0x1111, 3),
        ("control", 0x2222, 1),
        ("ack", 0x3333, 4),
        ("ping", ack_ping + 4, 3),
        ("ack ping", ack_ping, 4),
        ("start", address("start_text"), 1),
    ):
        assert take(3) == [text, route, 0x5A], name
    # Five suffix entries select their pair index (MQTT_TX picks OUT, 0).
    assert take(5) == [1, 2, 3, 4, 5]
    # Packed overlay id (11) and entry, return value, then the context words in
    # snap, meta, b64 order for both stack layouts.
    assert take(5) == [(1 << 8) | 11, 0x5A, 0x1234, 0x2345, 0x3456]
    assert take(5) == [(0 << 8) | 11, 0x5A, 0x4567, 0x5678, 0x6789]
    for index in RECORD_INDICES:
        low, high = take(2)
        assert (high << 16) | low == index * 15, index
    for want in (
        b"\x07ESP WAIT\0",
        b"\x07ESP OK  \0",
        b"\x07ESP FAIL\0",
        b"\x09IP OK  \0\0",
    ):
        assert ram[at : at + 10] == want, ram[at : at + 10]
        at += 10
    print("resident entry tails ok")


if __name__ == "__main__":
    main()
