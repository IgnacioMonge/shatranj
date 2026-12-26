#!/usr/bin/env python3
"""Run the SNTP clock code of MQTT_TX (src/spectrum/overlay/mqtt_tx_ovl.c) as
the hand-written Z80 of Classic and Next and as its C (MQTT_CLOCK_ASM=0).

Each case calls one entry: mqtt_tx_clock_retry_start_ovl,
mqtt_tx_clock_retry_poll_ovl, mqtt_wait_time_ovl or mqtt_format_sntp_cfg_ovl,
with a seeded retry state, timezone and scripted results for every callee:
the UART senders, read_line with the line it leaves in line_buf, the SNTP
payload parser and the clock-ready flag. netchess_after_prefix is the
production kernel; spectrum_append_text and spectrum_append_u16 do their
work. Every callee logs its arguments and scrambles the registers it may
change. Both builds must return the same value, leave the same state and
packet text and make the same calls in the same order. IX and IY must
survive, the ASM may not reach deeper into the stack than the C, and seeded
mutants of the ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_calls import FILL_STACK, RESULT_START, SAVE_REGS_SCAN, helpers
from c2asm_vectors import TARGETS, Vector, compile_functions
from asm_harness import ROOT

SOURCE = "src/spectrum/overlay/mqtt_tx_ovl.c"
ASM_NAMES = (
    "mqtt_format_sntp_cfg_ovl",
    "mqtt_send_at_ovl",
    "mqtt_wait_time_ovl",
    "mqtt_tx_clock_retry_start_ovl",
    "mqtt_tx_clock_retry_poll_ovl",
)
C_NAMES = ASM_NAMES + (
    "mqtt_capture_time_ovl",
    "mqtt_clock_retry_state_ovl",
    "mqtt_clock_retry_query_ovl",
)
ENTRIES = (
    "_mqtt_tx_clock_retry_start_ovl",
    "_mqtt_tx_clock_retry_poll_ovl",
    "_mqtt_wait_time_ovl",
    "_mqtt_format_sntp_cfg_ovl",
)
BATCH = 200
SCRIPT = 8  # results per scripted callee
LINES = (
    b"OK",
    b"+CIPSNTPTIME:Thu Dec 20 14:48:05 2026",
    b"ERROR",
    b"xOK",
    b"+CIPSNTPTIME",
    b"OKAY",
    b"+CIPSNTPTIME:",
    b"",
)
LINE_SIZE = 40  # the stub multiplies by 32 + 8
LINES_ASM = "".join(
    "    DEFB " + ", ".join(str(b) for b in line.ljust(LINE_SIZE, bytes(1))) + "\n"
    for line in LINES
)
# entry, timezone, frames (2), state (4), then the scripts: send_string,
# send_crlf, read_line, read_line's line index, payload parser, clock ready.
CASE = 1 + 1 + 2 + 4 + 5 * SCRIPT + 1
LOG = 64
PACKET = 24
RECORD = 2 + 4 + 1 + LOG + PACKET + 2 + 6
CTX = 0x5FE0
STATE = 0x5FD0


def packet_address(defines: tuple[str, ...]) -> int:
    return 0x3C78 if "-DNETCHESSZX_NEXT" in defines else 0x672B


HARNESS = f"""
SECTION code_user
{RESULT_START}
clock_case:
    ld hl,(case_ptr)
    ld de,case_buf
    ld bc,{CASE}
    ldir
    ld (case_ptr),hl
    ld hl,record
    ld de,record + 1
    ld bc,{RECORD - 1}
    ld (hl),0
    ldir
    ld hl,log_buf
    ld (log_ptr),hl
    ld hl,PACKET_ADDR
    ld de,PACKET_ADDR + 1
    ld bc,{PACKET - 1}
    ld (hl),0x2a
    ldir
    ld hl,case_state
    ld de,{STATE}
    ld bc,4
    ldir
    ld hl,{STATE}
    ld ({CTX}),hl
    ld a,(case_zone)
    ld (_netchesszx_timezone),a
    xor a
    ld (n_send),a
    ld (n_crlf),a
    ld (n_read),a
    ld (n_payload),a
{FILL_STACK}
    ld a,(case_entry)
    add a,a
    ld e,a
    ld d,0
    ld hl,entry_table
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_jump + 1),hl
    ld a,(case_zone)
    ld l,a
    ld h,0x77
    ld a,(case_entry)
    cp 2
    jr nz,entry_call
    ld hl,(case_frames)
entry_call:
    ld bc,0x5555
    ld de,0x6666
    call entry_jump
    ld (returned),hl
{SAVE_REGS_SCAN}
    ld hl,{STATE}
    ld de,state_after
    ld bc,4
    ldir
    ld a,(log_ptr)
    sub log_buf % 256
    ld (log_len),a
    ld hl,PACKET_ADDR
    ld de,packet_after
    ld bc,{PACKET}
    ldir
    ld hl,record
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jp nz,clock_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

entry_jump:
    jp 0

entry_table:
    DEFW {", ".join(ENTRIES)}

; A = byte to log; keeps BC, DE, HL.
log_a:
    push hl
    ld hl,(log_ptr)
    push af
    ld a,l
    sub log_buf % 256
    cp {LOG}
    jr nc,log_full
    pop af
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop hl
    ret
log_full:
    pop af
    pop hl
    ret

log_hl:
    ld a,l
    call log_a
    ld a,h
    jp log_a

; Log the string at HL as its length and a rotating hash; keeps HL, DE.
log_str:
    push hl
    ld bc,0
log_str_loop:
    ld a,(hl)
    or a
    jr z,log_str_end
    xor c
    rlca
    ld c,a
    inc b
    inc hl
    jr log_str_loop
log_str_end:
    ld a,b
    call log_a
    ld a,c
    call log_a
    pop hl
    ret

; A = index into the script at HL, counter at DE: A = scripted result.
script_next:
    ex de,hl
    ld a,(hl)
    inc (hl)
    ex de,hl
    cp {SCRIPT}
    jr c,script_in
    xor a
    ret
script_in:
    ld e,a
    ld d,0
    add hl,de
    ld a,(hl)
    ret

; Scramble every register a callee may change; result in L.
ret_l:
    ld h,0x5a
    ld bc,0x9999
    ld de,0x8888
    or a
    scf
    ret

_reset_line_buf:
    ld a,0x01
    call log_a
    ld hl,_line_buf
    ld b,6
reset_loop:
    ld (hl),0
    inc hl
    djnz reset_loop
    ld l,0x11
    jp ret_l

_spectrum_uart_send_string:
    ld a,0x02
    call log_a
    call log_str
    ld hl,case_send
    ld de,n_send
    call script_next
    ld l,a
    jp ret_l

_spectrum_uart_send_crlf:
    ld a,0x03
    call log_a
    ld hl,case_crlf
    ld de,n_crlf
    call script_next
    ld l,a
    jp ret_l

; read_line(frames): log the frames, copy the scripted line to line_buf.
_read_line:
    ld a,0x04
    call log_a
    call log_hl
    ld a,(n_read)
    ld e,a
    ld d,0
    ld hl,case_line
    add hl,de
    ld a,(hl)
    and 7
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    ld d,h
    ld e,l
    add hl,hl
    add hl,hl
    add hl,de
    ld de,lines
    add hl,de
    ld de,_line_buf
    ld bc,{LINE_SIZE}
    ldir
    ld hl,case_read
    ld de,n_read
    call script_next
    ld l,a
    jp ret_l

_mqtt_time_payload_ovl:
    ld a,0x05
    call log_a
    ld de,_line_buf
    or a
    sbc hl,de
    call log_hl
    ld hl,case_payload
    ld de,n_payload
    call script_next
    ld l,a
    jp ret_l

_net_wait_frame:
    ld a,0x06
    call log_a
    ld l,0x22
    jp ret_l

_spectrum_net_runtime_clock_ready:
    ld a,0x07
    call log_a
    ld a,(case_ready)
    ld l,a
    jp ret_l

; char *spectrum_append_text(char *dst, const char *src), callee.
_spectrum_append_text:
    pop bc
    pop de
    pop hl
    push bc
    ld a,0x08
    call log_a
    ex de,hl
    call log_hl
    ex de,hl
    call log_str
append_loop:
    ld a,(hl)
    ld (de),a
    or a
    jr z,append_end
    inc hl
    inc de
    jr append_loop
append_end:
    ex de,hl
    ld bc,0x9999
    ld de,0x8888
    ret

; char *spectrum_append_u16(char *dst, uint16_t value), callee: decimal.
_spectrum_append_u16:
    pop bc
    pop hl
    pop de
    push bc
    ld a,0x09
    call log_a
    call log_hl
    ex de,hl
    call log_hl
    ex de,hl
    ld a,e
    ld b,0
    cp 10
    jr c,u16_units
u16_tens:
    sub 10
    inc b
    cp 10
    jr nc,u16_tens
    ld c,a
    ld a,b
    add a,0x30
    ld (hl),a
    inc hl
    ld a,c
u16_units:
    add a,0x30
    ld (hl),a
    inc hl
    ld (hl),0
    ld bc,0x9999
    ld de,0x8888
    ret

lines:
{LINES_ASM}
_line_buf: defs {LINE_SIZE + 8}
_netchesszx_timezone: defb 0
log_ptr: defw 0
n_send: defb 0
n_crlf: defb 0
n_read: defb 0
n_payload: defb 0
case_buf:
case_entry: defb 0
case_zone: defb 0
case_frames: defw 0
case_state: defs 4
case_send: defs {SCRIPT}
case_crlf: defs {SCRIPT}
case_read: defs {SCRIPT}
case_line: defs {SCRIPT}
case_payload: defs {SCRIPT}
case_ready: defb 0
record:
returned: defw 0
state_after: defs 4
log_len: defb 0
log_buf: defs {LOG}
packet_after: defs {PACKET}
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * CASE}
result_data: defs {BATCH * RECORD}
"""

MUTANTS = (
    # format
    (r"(add\s+a,\s*)11\b", r"\g<1>12"),
    (r"(cp\s+)25\b", r"\g<1>24"),
    (r"(ld\s+\(hl\),\s*)0x2d", r"\g<1>0x2b"),
    (r"(jp\s+)p(,\s*mfs_digits)", r"\g<1>m\2"),
    # send_at
    (r"(call\s+_spectrum_uart_send_string\s+ld\s+a,\s*l\s+or\s+a\s+ret\s+)z", r"\g<1>nz"),
    (r"(call\s+_spectrum_uart_send_crlf\s+ld\s+a,\s*l\s+or\s+a\s+ret\s+z\s+ld\s+l,\s*)1", r"\g<1>2"),
    # wait_time
    (r"(ld\s+hl,\s*)1(\s+call\s+_read_line)", r"\g<1>2\2"),
    (r"(call\s+)nz(,\s*mqtt_capture_time)", r"\g<1>z\2"),
    (r"(pop\s+hl\s+jr\s+z,\s*mwt_frame\s+ld\s+l,\s*)1", r"\g<1>3"),
    (r"(jp\s+)z(,\s*_spectrum_net_runtime_clock_ready)", r"\g<1>nz\2"),
    (r'(DEFM\s+")\+CIPSNTPTIME:', r"\g<1>+CIPSNTPTIMF:"),
    (r"(jp\s+)nz(,\s*_mqtt_time_payload_ovl)", r"\g<1>z\2"),
    # start
    (r"(ld\s+\(hl\),\s*)150(\s+inc\s+hl\s+ld\s+\(hl\),\s*0\s+inc\s+hl\s+ld\s+\(hl\),\s*a)", r"\g<1>151\2"),
    (r"(ld\s+\(hl\),\s*a\s+inc\s+hl\s+ld\s+\(hl\),\s*)0", r"\g<1>1"),
    (r"(ld\s+hl,\s*\(\s*0x5fe0\s*\)\s+push\s+hl\s+inc\s+hl\s+inc\s+hl\s+ld\s+\(hl\),\s*)0", r"\g<1>9"),
    # poll
    (r"(cp\s+)2(\s+jr\s+nz,\s*mcr_read)", r"\g<1>3\2"),
    (r"(inc\s+hl\s+inc\s+\(hl\)\s+dec\s+hl\s+ld\s+\(hl\),\s*)3", r"\g<1>2"),
    (r"(ld\s+de,\s*)150", r"\g<1>149"),
    (r"(ld\s+de,\s*)100", r"\g<1>101"),
    (r"(ld\s+de,\s*)50\b", r"\g<1>51"),
    (r"(ld\s+hl,\s*)0(\s+call\s+_read_line)", r"\g<1>1\2"),
    (r"(ld\s+a,\s*\(hl\)\s+dec\s+a\s+jr\s+)nz(,\s*mcr_capture)", r"\g<1>z\2"),
    (r"(cp\s+)3(\s+jr\s+z,\s*mcr_idle)", r"\g<1>2\2"),
    (r"(mcr_delay:\s+inc\s+hl\s+inc\s+hl\s+ld\s+\(hl\),\s*)2", r"\g<1>3"),
    (r"(mcr_one:\s+ld\s+l,\s*)1", r"\g<1>2"),
    (r"(mcr_tick:\s+ld\s+e,\s*\(hl\)\s+inc\s+hl\s+ld\s+d,\s*\(hl\)\s+)dec\s+de", r"\g<1>nop"),
    (r'(DEFM\s+")OK"', r'\g<1>OL"'),
    (r"(mcr_capture:\s+call\s+mqtt_capture_time\s+ld\s+a,\s*l\s+or\s+a\s+jr\s+)z", r"\g<1>nz"),
    (r"(ld\s+a,\s*\(hl\)\s+dec\s+hl\s+cp\s+3\s+jr\s+z,\s*mcr_idle\s+)dec\s+hl", r"\g<1>nop"),
)


def make_case(rng: random.Random, entry: int) -> bytes:
    zone = rng.choice((0, 1, -1, -11, -12, 13, 14, 127, -128, 5, -5, 9, -9, 10, -10, 12))
    frames = rng.choice((0, 1, 2, 3, 5))
    ticks = rng.choice((0, 1, 2, 3, 0x100, 0xFFFF, 150))
    phase = rng.choice((0, 1, 2, 3, 3, 1, 2, 4, 0xFF))
    queries = rng.choice((0, 1, 2, 3, 4))
    state = ticks.to_bytes(2, "little") + bytes((phase, queries))

    def script(choices) -> bytes:
        return bytes(rng.choice(choices) for _ in range(SCRIPT))

    send = script((1, 1, 1, 0, 2))
    crlf = script((1, 1, 1, 0, 0x80))
    read = script((0, 1, 1, 0, 3))
    line = script(range(len(LINES)))
    payload = script((0, 1, 1, 2))
    ready = rng.choice((0, 1, 0x40))
    return (
        bytes((entry, zone & 0xFF))
        + frames.to_bytes(2, "little")
        + state
        + send
        + crlf
        + read
        + line
        + payload
        + bytes((ready,))
    )


def cases() -> list[bytes]:
    rng = random.Random(0xC10C)
    out = []
    # Every timezone through the formatter and the retry start.
    for zone in range(-128, 128):
        out.append(make_case(rng, 3)[:1] + bytes((zone & 0xFF,)) + make_case(rng, 3)[2:])
    for zone in (-12, -11, -1, 0, 1, 13, 14, 127):
        base = bytearray(make_case(rng, 0))
        base[1] = zone & 0xFF
        out.append(bytes(base))
    while len(out) % BATCH or len(out) < 16 * BATCH:
        out.append(make_case(rng, rng.choice((0, 1, 1, 1, 2, 2))))
    return out


def build(tmp: Path, name: str, functions: str, packet: int) -> Vector:
    functions = "\n".join(
        line
        for line in functions.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
    )
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    prefix = kernels.split("_netchess_after_prefix:\n", 1)[1].split("\n\n", 1)[0]
    extra = ""
    for label, text in (
        ("_mqtt_sntp_cfg", "AT+CIPSNTPCFG=1,"),
        ("_mqtt_sntp_query", "AT+CIPSNTPTIME?"),
    ):
        if f"{label}:" not in functions:
            extra += f'{label}:\n    DEFM "{text}"\n    DEFB 0\n'
    text = (
        f"PACKET_ADDR EQU 0x{packet:04x}\n"
        + HARNESS
        + "clock_start:\n"
        + functions
        + "\nclock_end:\n"
        + extra
        + "_netchess_after_prefix:\n"
        + prefix
        + "\n"
        + helpers()
    )
    vector = Vector(tmp, name, text, ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=80_000_000)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


STACK_LOW = RECORD - 8


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    for got, want, case in zip(asm, c, batch):
        entry = case[0]
        # Only format returns a pointer; the others return L.
        width = 2 if entry == 3 else 1
        assert got[:width] == want[:width], (where, case.hex(), got.hex(), want.hex())
        assert got[2:STACK_LOW] == want[2:STACK_LOW], (where, case.hex(), got.hex(), want.hex())
        low = lambda record: int.from_bytes(record[STACK_LOW : STACK_LOW + 2], "little")
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))
        assert got[STACK_LOW + 2 :] == want[STACK_LOW + 2 :], (where, "SP/IX/IY", case.hex())
        assert got[STACK_LOW + 4 : STACK_LOW + 8] == bytes((0x34, 0x12, 0x3A, 0x5C)), (
            where,
            "IX/IY",
        )


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_clock_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            packet = packet_address(defines)
            asm = compile_functions(SOURCE, ASM_NAMES, defines, tmp)
            c = compile_functions(SOURCE, C_NAMES, (*defines, "-DMQTT_CLOCK_ASM=0"), tmp)
            assert "mcr_tick:" in asm and "mcr_tick:" not in c
            asm_vector = build(tmp, f"asm_{target}", asm, packet)
            c_vector = build(tmp, f"c_{target}", c, packet)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(run(asm_vector, batch), want[index], batch, f"{target} batch {index}")
            records = [record for records in want for record in records]
            # Every return and every state outcome of the retry is exercised.
            polls = [(r, c_) for r, c_ in zip(records, script) if c_[0] == 1]
            assert {r[0] for r, _ in polls} == {0, 1}
            assert {r[4] for r, _ in polls} >= {0, 1, 2, 3}, "poll phases"
            assert {r[0] for r, c_ in zip(records, script) if c_[0] == 2} == {0, 1, 0x40}
            caught = 0
            for n, (pattern, repl) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                vector = build(tmp, f"mutant{n}_{target}", mutated, packet)
                try:
                    for index, batch in enumerate(batches):
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {pattern!r} survived")
            size = asm_vector.address("clock_end") - asm_vector.address("clock_start")
            c_size = c_vector.address("clock_end") - c_vector.address("clock_start")
            assert size < c_size, (target, size, c_size)
            print(
                f"[OK] {target} MQTT clock: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; ASM {size} B, C {c_size} B"
            )


if __name__ == "__main__":
    main()
