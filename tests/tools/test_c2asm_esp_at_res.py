#!/usr/bin/env python3
"""Compare resident esp_at.c functions C vs ASM on Classic and Next.

Covers (ESP_AT_ASM; read_line untouched):
- reset_line_buf
- capture_ip_from_line
- wait_for_ok
- spectrum_net_at_cmd (__z88dk_callee)
- spectrum_net_guard_wait
- drop_rx_available
- flush_all_rx_buffers
- wait_drain
- escape_transparent_mode
- hard_at_cmd
- spectrum_net_ensure_command_mode

Uses production _netchess_after_prefix and _netchesszx_asm_line_has behind
logging/scrambling wrappers, stubs external UART/frame/read_line callees,
extracts C reference rodata strings, and verifies return values, line_buf,
line_pos, last_ip, stack args, call order/args, SP/IX/IY, peak stack depth
<= C, ASM/C coverage markers, and seeded ASM mutants.
"""

from __future__ import annotations

import random
import re
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_calls import COVER_SIZE, helpers, instrument, marker_lines, seen
from c2asm_vectors import TARGETS, Vector, compile_functions
from asm_harness import ROOT

SOURCE = "src/spectrum/transport/esp_at.c"
FUNCTIONS = (
    "reset_line_buf",
    "capture_ip_from_line",
    "wait_for_ok",
    "spectrum_net_at_cmd",
    "spectrum_net_guard_wait",
    "drop_rx_available",
    "flush_all_rx_buffers",
    "wait_drain",
    "escape_transparent_mode",
    "hard_at_cmd",
    "spectrum_net_ensure_command_mode",
)
(
    RESET_LB,
    CAP_IP,
    WAIT_OK,
    AT_CMD,
    GUARD_WAIT,
    DROP_RX,
    FLUSH_ALL,
    WAIT_DRAIN,
    ESCAPE,
    HARD_AT,
    ENSURE_CMD,
) = range(11)

LOG_BUF = 0xD000
LOG_MAX = 0x2000
AREA = 0xF400
AREA_SIZE = 64
LINE_BUF = 0xF500
LAST_IP = 0xF600
SCRIPT_BUF = 0xF700
SCRIPT_SIZE = 128
ARGS = 0xFEF0
ARGS_SIZE = 4
STACK_LOW = 0xFE00
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A


def kernels() -> str:
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    ap = text[
        text.index("_netchess_after_prefix:") : text.index("_netchesszx_asm_net_copy:")
    ]
    lh = text[
        text.index("_netchesszx_asm_line_has:") : text.index("_netchesszx_asm_mqtt_strlen8:")
    ]
    lh = lh.replace("IFNDEF NETCHESSZX_SPECTRANEXT", "").replace("ENDIF", "")
    body = ap + "\n" + lh
    body = re.sub(r"(?<!\w)_netchess_after_prefix(?!\w)", "k_after_prefix", body)
    body = re.sub(r"(?<!\w)_netchesszx_asm_line_has(?!\w)", "k_line_has", body)
    return body + "\n"


def clean(body: str) -> str:
    body = body.split("\n\tSECTION ", 1)[0]
    return (
        "\n".join(
            line
            for line in body.splitlines()
            if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        )
        + "\n"
    )


def extract_rodata(source_asm: Path) -> str:
    text = source_asm.read_text(encoding="utf-8")
    out = []
    for sec in re.findall(r"(\tSECTION\s+rodata_compiler[\s\S]*?)(?=\n\tSECTION\s+|\Z)", text):
        lines = [
            line
            for line in sec.splitlines()[1:]
            if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        ]
        out.append("\n".join(lines))
    return "\n".join(out) + ("\n" if out else "")


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(SOURCE, FUNCTIONS, (*defines, f"-DESP_AT_ASM={native}"), tmp)
    if native:
        assert "ecip_copy:" in body and "ewfo_check:" in body and "eecm_at_180:" in body
    else:
        assert "ecip_copy:" not in body and "ewfo_check:" not in body and "eecm_at_180:" not in body
    parts = []
    for name in FUNCTIONS:
        label = f"_{name}:\n"
        part = label + body.split(label, 1)[1]
        for other in FUNCTIONS:
            if other != name and f"_{other}:\n" in part:
                part = part.split(f"_{other}:\n", 1)[0]
        parts.append(clean(part) + f"{name}_end:\n    defb 0\n")
    parts.append(extract_rodata(tmp / "esp_at.asm"))
    return "".join(parts)


def make_harness(is_next: bool) -> str:
    next_stubs = (
        """
_spectrum_uart_flush:
    ld a,8
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    jp trash_ret

_spectrum_uart_hard_reset:
    ld a,9
    call log_a
    jp trash_ret
"""
        if is_next
        else ""
    )
    return f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
ARGS EQU 0x{ARGS:04x}
AREA EQU 0x{AREA:04x}
LOG_BUF EQU 0x{LOG_BUF:04x}
_line_buf EQU 0x{LINE_BUF:04x}
_last_ip EQU 0x{LAST_IP:04x}
SCRIPT_BUF EQU 0x{SCRIPT_BUF:04x}

SECTION code_user
test_start:
    ld sp,0xfff0
    ld hl,case_line
    ld de,_line_buf
    ld bc,48
    ldir
    ld a,(case_lpos)
    ld (_line_pos),a
    ld hl,case_ip
    ld de,_last_ip
    ld bc,18
    ldir
    ld hl,case_area
    ld de,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld hl,case_args
    ld de,ARGS
    ld bc,{ARGS_SIZE}
    ldir
    ld hl,case_script
    ld de,SCRIPT_BUF
    ld bc,{SCRIPT_SIZE}
    ldir
    ld hl,0
    ld (rl_idx),hl
    ld (rdy_cnt),hl
    ld (ss_cnt),hl
    ld (crlf_cnt),hl
    ld hl,LOG_BUF
    ld (log_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld a,(case_kind)
    add a,a
    ld e,a
    ld d,0
    ld hl,entry_table
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld (harness_sp),sp
    ld sp,ARGS
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld hl,(case_hl)
    ld a,(case_scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,a
entry_call:
    call 0
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld a,l
    ld (ret_val),a
    ld a,(_line_pos)
    ld (out_lpos),a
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
    ld hl,(log_ptr)
    ld de,LOG_BUF
    or a
    sbc hl,de
    ld (log_len),hl
    xor a
    ld (test_result),a
test_done:
    jp test_done
fail:
    ld (test_result),a
    jp test_done

log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    ld a,h
    cp 0x{(LOG_BUF + LOG_MAX) >> 8:02x}
    ld a,0xe4
    jp nc,fail
    pop hl
    ret

log_str:
    push hl
ls_loop:
    ld a,(hl)
    call log_a
    ld a,(hl)
    or a
    jr z,ls_done
    inc hl
    jr ls_loop
ls_done:
    pop hl
    ret

trash_ret:
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    add a,0x3d
    ld (scr),a
    ret

trash_l_ret:
    ld a,(scr)
    ld l,a
    jp trash_ret

_net_wait_frame:
    ld a,1
    call log_a
    jp trash_l_ret

_spectrum_uart_init:
    ld a,2
    call log_a
    jp trash_l_ret

_spectrum_uart_ready:
    ld a,3
    call log_a
    ld hl,(rdy_cnt)
    ld de,(rdy_limit)
    inc hl
    ld (rdy_cnt),hl
    or a
    sbc hl,de
    ld l,0
    jp nc,trash_ret
    ld l,1
    jp trash_ret

_spectrum_uart_read:
    ld a,4
    call log_a
    ld a,(rdy_cnt)
    ld l,a
    jp trash_ret

_spectrum_uart_send_string:
    ld a,5
    call log_a
    call log_str
    ld hl,(ss_cnt)
    inc hl
    ld (ss_cnt),hl
    ld de,(fail_ss_at)
    or a
    sbc hl,de
    ld l,1
    jp nz,trash_ret
    ld l,0
    jp trash_ret

_spectrum_uart_send_crlf:
    ld a,6
    call log_a
    ld hl,(crlf_cnt)
    inc hl
    ld (crlf_cnt),hl
    ld de,(fail_crlf_at)
    or a
    sbc hl,de
    ld l,1
    jp nz,trash_ret
    ld l,0
    jp trash_ret

; Scripted _read_line: each line entry is SCRIPT_BUF offsets fed from rl_lines table.
_read_line:
    ld a,7
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld hl,(rl_idx)
    ld de,(rl_count)
    or a
    sbc hl,de
    ld l,0
    jp nc,trash_ret
    ld hl,(rl_idx)
    inc hl
    ld (rl_idx),hl
    dec hl
    ld a,l
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl   ; *16
    ld de,SCRIPT_BUF
    add hl,de
    ld a,(hl)
    or a
    jr nz,rl_copy
    ld l,0
    jp trash_ret
rl_copy:
    ld de,_line_buf
    ld bc,16
    ldir
    ld l,1
    jp trash_ret

{next_stubs}

; Production string kernels behind logging/scrambling wrappers
_netchess_after_prefix:
    pop bc
    pop de          ; text
    pop hl          ; prefix
    push bc
    push hl
    push de
    ld a,10
    call log_a
    ex de,hl
    call log_str
    ex de,hl
    call log_str
    pop de
    pop hl
    push hl
    push de
    call k_after_prefix
    ld (w_hl),hl
    call trash_ret
    ld hl,(w_hl)
    ret

_netchesszx_asm_line_has:
    ld a,11
    call log_a
    call log_str
    call k_line_has
    ld a,l
    ld (w_hl),a
    call trash_ret
    ld a,(w_hl)
    ld l,a
    ret

entry_table:
    defw _reset_line_buf
    defw _capture_ip_from_line
    defw _wait_for_ok
    defw _spectrum_net_at_cmd
    defw _spectrum_net_guard_wait
    defw _drop_rx_available
    defw _flush_all_rx_buffers
    defw _wait_drain
    defw _escape_transparent_mode
    defw _hard_at_cmd
    defw _spectrum_net_ensure_command_mode

_line_pos: defb 0
harness_sp: defw 0
log_ptr: defw 0
w_hl: defw 0
rl_idx: defw 0
rdy_cnt: defw 0
ss_cnt: defw 0
crlf_cnt: defw 0
scr: defb 0

case_kind: defb 0
case_scr: defb 0
case_hl: defw 0
case_lpos: defb 0
rdy_limit: defw 0
fail_ss_at: defw 0
fail_crlf_at: defw 0
rl_count: defw 0
case_args: defs {ARGS_SIZE}
case_line: defs 48
case_ip: defs 18
case_area: defs {AREA_SIZE}
case_script: defs {SCRIPT_SIZE}

ret_val: defb 0
out_lpos: defb 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_len: defw 0
test_result: defb 255
cover: defs {COVER_SIZE}
"""


def build(tmp: Path, name: str, is_next: bool, bodies: str) -> Vector:
    vector = Vector(tmp, name, make_harness(is_next) + kernels() + bodies + helpers(), ["__SDCC_IX"])
    assert 0x8000 + len(vector.original) <= LOG_BUF, hex(0x8000 + len(vector.original))
    return vector


def pack_script(lines: list[bytes]) -> bytes:
    buf = bytearray(SCRIPT_SIZE)
    for i, line in enumerate(lines[:8]):
        off = i * 16
        clipped = line[:15]
        buf[off : off + len(clipped)] = clipped
    return bytes(buf)


def cases_for(is_next: bool) -> list[dict]:
    rng = random.Random(0xE59A7)
    out = []

    def mk(
        kind, hl=0, args=b"", line=b"", lpos=0, ip=None, area=b"",
        rdy_lim=0, fail_ss=0, fail_crlf=0, rl_lines=(), budget=0,
    ):
        line_b = bytearray(rng.randrange(1, 256) for _ in range(48))
        line_b[: len(line)] = line
        ip_b = bytearray(rng.randrange(1, 256) for _ in range(18))
        if ip is not None:
            ip_b[: len(ip)] = ip
        ip_b[17] = budget
        area_b = bytearray(rng.randrange(1, 256) for _ in range(AREA_SIZE))
        area_b[: len(area)] = area
        out.append({
            "kind": kind, "scr": rng.randrange(256), "hl": hl, "lpos": lpos,
            "args": args.ljust(ARGS_SIZE, b"\xaa"),
            "line": bytes(line_b), "ip": bytes(ip_b), "area": bytes(area_b),
            "rdy_lim": rdy_lim, "fail_ss": fail_ss, "fail_crlf": fail_crlf,
            "rl_count": len(rl_lines), "script": pack_script(list(rl_lines)),
        })

    # reset_line_buf
    mk(RESET_LB, lpos=19, line=b"ABCDEFGH")

    # capture_ip_from_line
    for line in (
        b"OK\0",
        b"+CIFSR:STAIP,\"192.168.1.42\"\0",
        b"+CIFSR:STAIP,\"0.0.0.0\"\0",
        b"+CIFSR:STAIP,\"0.0.0.0x\"\0",
        b"+CIFSR:STAIP,\"1234567890123456789\"\0",
        b"+CIFSR:STAIP,\"123456789012345\"\0",
        b"+CIFSR:STAIP,\"\"\0",
        b"+CIFSR:STAIP,\"10.0.0.1\0",
    ):
        mk(CAP_IP, line=line)

    # wait_for_ok
    mk(WAIT_OK, hl=0)
    mk(WAIT_OK, hl=2, rl_lines=(b"", b"OK\0"))
    mk(WAIT_OK, hl=2, rl_lines=(b"ready\0",))
    mk(WAIT_OK, hl=2, rl_lines=(b"ERROR\0",))
    mk(WAIT_OK, hl=2, rl_lines=(b"FAIL\0",))
    mk(WAIT_OK, hl=2, rl_lines=(b"CLOSED\0",))
    mk(WAIT_OK, hl=3, rl_lines=(b"+CIFSR:STAIP,\"1.2.3.4\"\0", b"NOISE\0", b"OK\0"))
    mk(WAIT_OK, hl=2, rl_lines=(b"NOISE\0", b"OTHER\0"))

    # spectrum_net_at_cmd (__z88dk_callee)
    mk(AT_CMD, args=struct.pack("<HH", AREA, 2), area=b"AT\0", rl_lines=(b"OK\0",))
    mk(AT_CMD, args=struct.pack("<HH", AREA, 2), area=b"AT\0", fail_ss=1)
    mk(AT_CMD, args=struct.pack("<HH", AREA, 2), area=b"AT\0", fail_crlf=1)
    mk(AT_CMD, args=struct.pack("<HH", AREA, 2), area=b"AT\0", rl_lines=(b"ERROR\0",))

    # guard_wait
    mk(GUARD_WAIT, hl=0)
    mk(GUARD_WAIT, hl=3)

    # drop_rx_available / flush_all_rx_buffers / wait_drain
    mk(DROP_RX, hl=0, rdy_lim=5, lpos=4)
    mk(DROP_RX, hl=4, rdy_lim=2, lpos=4)
    mk(DROP_RX, hl=3, rdy_lim=10, lpos=4)
    mk(FLUSH_ALL, rdy_lim=2)
    mk(FLUSH_ALL, rdy_lim=300)
    mk(WAIT_DRAIN, hl=0)
    mk(WAIT_DRAIN, hl=2, rdy_lim=1)
    mk(WAIT_DRAIN, hl=1, rdy_lim=260)

    # escape_transparent_mode
    mk(ESCAPE, rdy_lim=0)

    # hard_at_cmd
    mk(HARD_AT, hl=AREA, area=b"ATE0\0", rl_lines=(b"OK\0",), lpos=7)

    # ensure_command_mode
    mk(ENSURE_CMD, rl_lines=(b"OK\0",), budget=1)  # immediate AT OK
    mk(ENSURE_CMD, rl_lines=(), budget=0)  # all 8 initial AT polls + full escape + 180 final polls
    mk(ENSURE_CMD, fail_ss=1, rl_lines=(), budget=0)  # escape path, final AT fail, budget 0
    if is_next:
        mk(ENSURE_CMD, fail_ss=1, rl_lines=(), budget=1)  # escape path + hard reset path
        # escape path -> AT 180 returns OK (avoid hard reset)
        mk(ENSURE_CMD, fail_crlf=1, budget=1)
        # First AT + 5 hard_at_cmds fail, soft escape AT(180) succeeds
        mk(ENSURE_CMD, rl_lines=(b"ERROR\0",) * 6 + (b"OK\0",), budget=1)
    else:
        mk(ENSURE_CMD, rl_lines=(b"ERROR\0", b"OK\0"), budget=0)
    return out


def run_all(vector: Vector, inputs: list[dict], want=None, strict: bool = True):
    byte_ret = {WAIT_OK, AT_CMD, ENSURE_CMD}
    records, cover = [], bytearray(COVER_SIZE)
    for idx, case in enumerate(inputs):
        want_sp = ABI_SP + (4 if case["kind"] == AT_CMD else 0)

        def seed(patch) -> None:
            patch("case_kind", bytes((case["kind"],)))
            patch("case_scr", bytes((case["scr"],)))
            patch("scr", bytes((case["scr"],)))
            patch("case_hl", struct.pack("<H", case["hl"]))
            patch("case_lpos", bytes((case["lpos"],)))
            patch("rdy_limit", struct.pack("<H", case["rdy_lim"]))
            patch("fail_ss_at", struct.pack("<H", case["fail_ss"]))
            patch("fail_crlf_at", struct.pack("<H", case["fail_crlf"]))
            patch("rl_count", struct.pack("<H", case["rl_count"]))
            patch("case_args", case["args"])
            patch("case_line", case["line"])
            patch("case_ip", case["ip"])
            patch("case_area", case["area"])
            patch("case_script", case["script"])

        try:
            ram = vector.run(seed, counter=40_000_000)
        except AssertionError:
            if strict:
                raise
            return None
        log_len = ram.word("log_len")
        rec = {
            "ret": ram.byte("ret_val") if case["kind"] in byte_ret else 0,
            "line": ram.data("_line_buf", 48),
            "lpos": ram.byte("out_lpos"),
            "ip": ram.data("_last_ip", 18),
            "area": ram.data("AREA", AREA_SIZE),
            "args": ram.data("ARGS", ARGS_SIZE),
            "abi": (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")),
            "low": ram.word("low"),
            "log": ram.ram[LOG_BUF : LOG_BUF + log_len],
        }
        if want is not None:
            exp = want[idx]
            keys = ("ret", "line", "lpos", "ip", "area", "log") if case["kind"] == AT_CMD else ("ret", "line", "lpos", "ip", "area", "args", "log")
            for key in keys:
                if rec[key] != exp[key]:
                    if strict:
                        raise AssertionError((case["kind"], key, idx, rec[key][:64], exp[key][:64]))
                    return None
            if rec["abi"] != (want_sp, ABI_IX, ABI_IY) or exp["abi"] != (want_sp, ABI_IX, ABI_IY):
                if strict:
                    raise AssertionError(("abi", case["kind"], rec["abi"], exp["abi"], want_sp))
                return None
            if rec["low"] < exp["low"]:
                if strict:
                    raise AssertionError(("stack deeper", case["kind"], hex(rec["low"]), hex(exp["low"])))
                return None
        records.append(rec)
        for i, v in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= v
    return records, cover


def mutants_for(is_next: bool) -> list[tuple[str, str]]:
    muts = [
        (r"(ld\s+b,)6(\s+erlb_zero:)", r"\g<1>5\2"),
        (r"(cp\s+)0x22(\s+jr\s+z,ecip_term)", r"\g<1>0x27\2"),
        (r"(ld\s+b,)15(\s+ecip_copy:)", r"\g<1>14\2"),
        (r"(ld\s+hl,ecip_zero_ip\s+push\s+hl\s+ld\s+hl,_last_ip\s+push\s+hl\s+call\s+_netchess_after_prefix\s+ld\s+a,h\s+or\s+l\s+)ret\s+z", r"\1nop"),
        (r"(ld\s+hl,ewfo_ok\s+call\s+ewfo_check\s+jr\s+)nz(,ewfo_ret1)", r"\1z\2"),
        (r"(ld\s+hl,ewfo_ready\s+call\s+ewfo_check\s+jr\s+)nz(,ewfo_ret1)", r"\1z\2"),
        (r"(ld\s+hl,ewfo_error\s+call\s+ewfo_check\s+jr\s+)nz(,ewfo_ret0)", r"\1z\2"),
        (r"(ld\s+hl,ewfo_fail\s+call\s+ewfo_check\s+jr\s+)nz(,ewfo_ret0)", r"\1z\2"),
        (r"(ld\s+hl,ewfo_closed\s+call\s+ewfo_check\s+jr\s+)nz(,ewfo_ret0)", r"\1z\2"),
        (r"(ewfo_ret1:\s+pop\s+hl\s+ld\s+l,)1", r"\g<1>0"),
        (r"(call\s+_spectrum_uart_send_string\s+ld\s+a,l\s+or\s+a\s+jr\s+)z(,eatc_fail)", r"\1nz\2"),
        (r"(call\s+_spectrum_uart_send_crlf\s+ld\s+a,l\s+or\s+a\s+jr\s+)z(,eatc_fail)", r"\1nz\2"),
        (r"(ld\s+hl,)510(\s+jp\s+_drop_rx_available)", r"\g<1>255\2"),
        (r"(ld\s+hl,)255(\s+call\s+_drop_rx_available)", r"\g<1>254\2"),
        (r"(ld\s+de,)30(\s+push\s+de\s+push\s+hl\s+call\s+_spectrum_net_at_cmd)", r"\g<1>29\2"),
        (r"(ld\s+hl,)10(\s+call\s+_spectrum_net_guard_wait)", r"\g<1>9\2"),
        (r"(ld\s+hl,)8(\s+push\s+hl\s+ld\s+hl,eecm_at)", r"\g<1>7\2"),
        (r"(ld\s+hl,)180(\s+push\s+hl\s+ld\s+hl,eecm_at)", r"\g<1>179\2"),
        (r"(defm\s+\"AT\+CIPMUX=)0(\")", r"\g<1>1\2"),
    ]
    if is_next:
        muts.append((r"(ld\s+l,)66(\s+call\s+_wait_drain\s+ld\s+hl,eesc_plus)", r"\g<1>55\2"))
        muts.append((r"(ld\s+hl,_last_ip\s*\+\s*)17", r"\g<1>16"))
    else:
        muts.append((r"(ld\s+l,)55(\s+call\s+_wait_drain\s+ld\s+hl,eesc_plus)", r"\g<1>66\2"))
    return muts


def sizes(vector: Vector) -> list[int]:
    return [
        vector.address(f"{name}_end") - vector.address(f"_{name}") for name in FUNCTIONS
    ]


def run_target(label: str, is_next: bool, defines: tuple[str, ...], tmp: Path) -> str:
    inputs = cases_for(is_next)
    native = compile_variant(defines, 1, tmp / "asm")
    reference = compile_variant(defines, 0, tmp / "c")
    asm_vec = build(tmp, f"asm_{label}", is_next, native)
    c_vec = build(tmp, f"c_{label}", is_next, reference)
    want, _ = run_all(c_vec, inputs)
    got, _ = run_all(asm_vec, inputs, want)

    native_cov, native_live, _ = instrument(native, 0)
    ref_cov, ref_live, _ = instrument(reference, 0)
    _, hit_n = run_all(build(tmp, f"asm_cov_{label}", is_next, native_cov), inputs)
    _, hit_r = run_all(build(tmp, f"c_cov_{label}", is_next, ref_cov), inputs)
    missed = [i for i in native_live if not seen(hit_n, i)]
    assert not missed, (label, "ASM markers missed", marker_lines(native_cov, missed))
    missed_c = [i for i in ref_live if not seen(hit_r, i)]
    assert not missed_c, (label, "C markers missed", marker_lines(ref_cov, missed_c))

    caught = 0
    for n, (pattern, repl) in enumerate(mutants_for(is_next)):
        hits = re.findall(pattern, native)
        assert len(hits) == 1, (label, "mutant pattern not unique", pattern, len(hits))
        mutated = re.sub(pattern, repl, native, count=1)
        mvec = build(tmp, f"mut{n}_{label}", is_next, mutated)
        assert run_all(mvec, inputs, want, strict=False) is None, (
            label, "mutant survived", pattern,
        )
        caught += 1

    asm_sz, c_sz = sizes(asm_vec), sizes(c_vec)
    max_d = max(ARGS - r["low"] for r in got)
    c_d = max(ARGS - r["low"] for r in want)
    return (
        f"[OK] {label} esp_at: {len(inputs)} cases, "
        f"{len(native_live)} ASM + {len(ref_live)} C markers, {caught} mutants, "
        f"total ASM {sum(asm_sz)}B / C {sum(c_sz)}B (peak stk {max_d}/{c_d}B)"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_esp_at_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=len(TARGETS)) as pool:
            jobs = []
            for idx, (label, is_next, defines) in enumerate(TARGETS):
                tmp = root / str(idx)
                tmp.mkdir()
                jobs.append(pool.submit(run_target, label, is_next, defines, tmp))
            for job in jobs:
                print(job.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
