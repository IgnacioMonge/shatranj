#!/usr/bin/env python3
"""Compare platform.c UART pump and TX wrappers C vs ASM on Classic and Next.

Covers:
- spectrum_uart_background_pump (UART_PUMP_ASM)
  - Classic: setup_restart_requested & 4 guard, no net_uart_rx_error
  - Next: net_uart_rx_error checks before and after net_uart_ready/read, no guard
- spectrum_uart_send_bytes (UART_SEND_ASM; caller-cleanup stack ABI, len 0..255)
- spectrum_uart_send_crlf (UART_SEND_ASM; tails usb_loop with CR, LF; no tx_begin)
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

SOURCE = "src/spectrum/platform/platform.c"
FUNCTIONS = (
    "spectrum_uart_background_pump",
    "spectrum_uart_send_bytes",
    "spectrum_uart_send_crlf",
)
PUMP, SEND_BYTES, SEND_CRLF = range(3)

UART_RING = 0x5B00
AREA = 0xF900
AREA_SIZE = 280
LOG_BUF = 0xF000
LOG_MAX = 600
HW_MAX = 280
ARGS = 0xFEF0
ARGS_SIZE = 4
STACK_LOW = 0xFE00
ABI_SP, ABI_IX, ABI_IY = ARGS, 0x1234, 0x5C3A

RECORD_HEAD = 1 + 1 + 1 + 1 + 256 + 1 + ARGS_SIZE + 8 + 2  # ret, head, tail, err, ring, restart, args, abi+low, log_len
CASE_MAX = 1 + 1 + 1 + 1 + 1 + 1 + 2 + 2 + 2 + 2 + 2 + ARGS_SIZE + 256 + AREA_SIZE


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
    extra = (*defines, f"-DUART_PUMP_ASM={native}", f"-DUART_SEND_ASM={native}")
    body = compile_functions(SOURCE, FUNCTIONS, extra, tmp)
    if native:
        assert "usb_loop:" in body and "usc_crlf:" in body
    else:
        assert "usb_loop:" not in body and "usc_crlf:" not in body
    parts = []
    for name in FUNCTIONS:
        label = f"_{name}:\n"
        part = label + body.split(label, 1)[1]
        for other in FUNCTIONS:
            if other != name and f"_{other}:\n" in part:
                part = part.split(f"_{other}:\n", 1)[0]
        parts.append(clean(part) + f"{name}_end:\n    defb 0\n")
    parts.append(extract_rodata(tmp / "platform.asm"))
    return "".join(parts)


def make_harness(is_next: bool) -> str:
    tx_begin = (
        """
_spectrum_uart_tx_begin:
    ld a,4
    call log_a
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    add a,0x29
    ld (scr),a
    ret
"""
        if is_next
        else ""
    )
    err_sym = "_net_uart_rx_error: defb 0\n" if is_next else ""
    set_err_ready = (
        """
    ld hl,(ready_calls)
    ld de,(err_ready_at)
    or a
    sbc hl,de
    jr nz,nr_noerr
    ld a,4
    ld (_net_uart_rx_error),a
nr_noerr:
"""
        if is_next
        else ""
    )
    set_err_read = (
        """
    ld hl,(read_calls)
    ld de,(err_read_at)
    or a
    sbc hl,de
    jr nz,nrd_noerr
    ld a,4
    ld (_net_uart_rx_error),a
nrd_noerr:
"""
        if is_next
        else ""
    )
    load_err = "ld a,(_net_uart_rx_error)" if is_next else "xor a"
    seed_err = "ld a,(case_err)\n    ld (_net_uart_rx_error),a" if is_next else "nop"
    return f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
ARGS EQU 0x{ARGS:04x}
AREA EQU 0x{AREA:04x}
LOG_BUF EQU 0x{LOG_BUF:04x}
_uart_ring EQU 0x{UART_RING:04x}

SECTION code_user
test_start:
    ld sp,0xfff0
    ld hl,ARGS
    ex de,hl
    ld hl,case_args
    ld bc,{ARGS_SIZE}
    ldir
    ld hl,AREA
    ex de,hl
    ld hl,case_area
    ld bc,{AREA_SIZE}
    ldir
    ld hl,case_ring
    ld de,_uart_ring
    ld bc,256
    ldir
    ld a,(case_head)
    ld (_uart_ring_head),a
    ld a,(case_tail)
    ld (_uart_ring_tail),a
    ld a,(case_restart)
    ld (_setup_restart_requested),a
    {seed_err}
    ld hl,0
    ld (ready_calls),hl
    ld (read_calls),hl
    ld (send_calls),hl
    ld (hw_pos),hl
    ld hl,LOG_BUF
    ld (log_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld (harness_sp),sp
    ld sp,ARGS
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld a,(case_kind)
    cp {PUMP}
    jr z,do_pump
    cp {SEND_BYTES}
    jr z,do_bytes
    ld a,(case_scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    add a,a
    call _spectrum_uart_send_crlf
    jr done_call
do_pump:
    ld a,(case_scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    add a,a
    call _spectrum_uart_background_pump
    xor a
    ld l,a
    jr done_call
do_bytes:
    ld a,(case_scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    ld l,a
    add a,a
    call _spectrum_uart_send_bytes
done_call:
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(harness_sp)
    ld a,l
    ld (ret_val),a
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
    ld a,(_uart_ring_head)
    ld (out_head),a
    ld a,(_uart_ring_tail)
    ld (out_tail),a
    {load_err}
    ld (out_err),a
    ld a,(_setup_restart_requested)
    ld (out_restart),a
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
    cp 0x{((LOG_BUF + LOG_MAX) >> 8) + 1:02x}
    ld a,0xe4
    jp nc,fail
    pop hl
    ret

; Stub 1: _net_uart_ready -> L
_net_uart_ready:
    ld a,1
    call log_a
    ld hl,(ready_calls)
    inc hl
    ld (ready_calls),hl
{set_err_ready}
    ld hl,(hw_pos)
    ld de,(hw_avail)
    or a
    sbc hl,de
    ld l,0
    jr z,nr_trash
    ld l,1
nr_trash:
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    add a,0x41
    ld (scr),a
    ret

; Stub 2: _net_uart_read -> L
_net_uart_read:
    ld a,2
    call log_a
    ld hl,(read_calls)
    inc hl
    ld (read_calls),hl
{set_err_read}
    ld hl,(hw_pos)
    ld de,(hw_avail)
    or a
    sbc hl,de
    ld l,0
    jr z,nr_trash
    ld hl,(hw_pos)
    ld de,hw_data
    add hl,de
    ld a,(hl)
    ld hl,(hw_pos)
    inc hl
    ld (hw_pos),hl
    ld l,a
    jr nr_trash

; Stub 3: _net_uart_send(L) -> L (0 ok, nonzero fail)
_net_uart_send:
    ld a,3
    call log_a
    ld a,l
    call log_a
    ld hl,(send_calls)
    inc hl
    ld (send_calls),hl
    ld de,(fail_send_at)
    or a
    sbc hl,de
    ld l,0
    jr nz,ns_ok
    ld a,(fail_send_val)
    ld l,a
ns_ok:
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld h,a
    add a,0x57
    ld (scr),a
    ret

{tx_begin}

_uart_ring_head: defb 0
_uart_ring_tail: defb 0
_setup_restart_requested: defb 0
{err_sym}
harness_sp: defw 0
log_ptr: defw 0
ready_calls: defw 0
read_calls: defw 0
send_calls: defw 0
hw_pos: defw 0

case_kind: defb 0
case_scr: defb 0
scr: defb 0
case_head: defb 0
case_tail: defb 0
case_err: defb 0
case_restart: defb 0
hw_avail: defw 0
err_ready_at: defw 0
err_read_at: defw 0
fail_send_at: defw 0
fail_send_val: defb 0
case_args: defs {ARGS_SIZE}
case_ring: defs 256
case_area: defs {AREA_SIZE}
hw_data: defs {HW_MAX}

ret_val: defb 0
out_head: defb 0
out_tail: defb 0
out_err: defb 0
out_restart: defb 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
log_len: defw 0
test_result: defb 255
cover: defs {COVER_SIZE}
"""


def build(tmp: Path, name: str, is_next: bool, bodies: str) -> Vector:
    vector = Vector(tmp, name, make_harness(is_next) + bodies + helpers(), ["__SDCC_IX"])
    assert 0x8000 + len(vector.original) <= LOG_BUF, f"overlap {hex(0x8000 + len(vector.original))}"
    return vector


def cases_for(is_next: bool) -> list[dict]:
    rng = random.Random(0x55415254)
    out = []

    def add_pump(head, tail, hw_len, err=0, err_rdy=0, err_rd=0, restart=0):
        hw = bytes(rng.randrange(256) for _ in range(hw_len))
        out.append({
            "kind": PUMP, "head": head, "tail": tail, "err": err,
            "err_ready_at": err_rdy, "err_read_at": err_rd, "restart": restart,
            "hw": hw, "ring": bytes(rng.randrange(256) for _ in range(256)),
            "area": bytes(rng.randrange(256) for _ in range(AREA_SIZE)),
            "args": bytes(ARGS_SIZE), "fail_send_at": 0, "fail_send_val": 0,
            "scr": rng.randrange(256),
        })

    # Pump cases
    add_pump(0, 0, 0)
    add_pump(0, 0, 1)
    add_pump(0, 0, 5)
    add_pump(10, 9, 5)       # already full
    add_pump(10, 8, 5)       # room for 1
    add_pump(0, 255, 5)      # already full wrap
    add_pump(0, 254, 5)      # wrap across 255->0
    add_pump(2, 254, 10)     # fill through wrap and stop
    if not is_next:
        add_pump(0, 0, 5, restart=0x04)
        add_pump(0, 0, 5, restart=0x07)
        add_pump(0, 0, 5, restart=0xFB)
    else:
        add_pump(0, 0, 5, err=4)
        add_pump(0, 0, 5, err_rdy=1)
        add_pump(0, 0, 5, err_rdy=3)
        add_pump(0, 0, 5, err_rd=1)
        add_pump(0, 0, 5, err_rd=3)

    # send_bytes cases (including len=0, 1, 2, 17, 255)
    for length, fail_at, fail_val in (
        (0, 0, 0),
        (0, 1, 1),
        (1, 0, 0),
        (1, 1, 1),
        (2, 0, 0),
        (2, 1, 3),
        (2, 2, 1),
        (17, 0, 0),
        (17, 9, 0x80),
        (255, 0, 0),
        (255, 128, 1),
        (255, 255, 1),
    ):
        area = bytes(rng.randrange(256) for _ in range(AREA_SIZE))
        args = struct.pack("<HB", AREA, length) + bytes((rng.randrange(256),))
        out.append({
            "kind": SEND_BYTES, "head": 0, "tail": 0, "err": 0,
            "err_ready_at": 0, "err_read_at": 0, "restart": 0,
            "hw": b"", "ring": bytes(256), "area": area,
            "args": args, "fail_send_at": fail_at, "fail_send_val": fail_val,
            "scr": rng.randrange(256),
        })

    # send_crlf cases
    for fail_at, fail_val in ((0, 0), (1, 1), (1, 0xFF), (2, 1), (2, 0x7F)):
        out.append({
            "kind": SEND_CRLF, "head": 0, "tail": 0, "err": 0,
            "err_ready_at": 0, "err_read_at": 0, "restart": 0,
            "hw": b"", "ring": bytes(256), "area": bytes(AREA_SIZE),
            "args": bytes(ARGS_SIZE), "fail_send_at": fail_at, "fail_send_val": fail_val,
            "scr": rng.randrange(256),
        })

    return out


def run_case(vector: Vector, case: dict, is_next: bool, strict: bool = True) -> tuple[dict, bytearray] | None:
    def seed(patch) -> None:
        patch("case_kind", bytes((case["kind"],)))
        patch("case_scr", bytes((case["scr"],)))
        patch("scr", bytes((case["scr"],)))
        patch("case_head", bytes((case["head"],)))
        patch("case_tail", bytes((case["tail"],)))
        patch("case_err", bytes((case["err"],)))
        patch("case_restart", bytes((case["restart"],)))
        patch("hw_avail", struct.pack("<H", len(case["hw"])))
        patch("err_ready_at", struct.pack("<H", case["err_ready_at"]))
        patch("err_read_at", struct.pack("<H", case["err_read_at"]))
        patch("fail_send_at", struct.pack("<H", case["fail_send_at"]))
        patch("fail_send_val", bytes((case["fail_send_val"],)))
        patch("case_args", case["args"])
        patch("case_ring", case["ring"])
        patch("case_area", case["area"])
        patch("hw_data", case["hw"].ljust(HW_MAX, b"\x00"))

    try:
        ram = vector.run(seed, counter=5_000_000)
    except AssertionError:
        if strict:
            raise
        return None
    log_len = ram.word("log_len")
    rec = {
        "ret": ram.byte("ret_val"),
        "head": ram.byte("out_head"),
        "tail": ram.byte("out_tail"),
        "err": ram.byte("out_err"),
        "restart": ram.byte("out_restart"),
        "ring": ram.data("_uart_ring", 256),
        "area": ram.data("AREA", AREA_SIZE),
        "args": ram.data("ARGS", ARGS_SIZE),
        "abi": (ram.word("end_sp"), ram.word("end_ix"), ram.word("end_iy")),
        "low": ram.word("low"),
        "log": ram.ram[LOG_BUF : LOG_BUF + log_len],
    }
    cov = bytearray(ram.data("cover", COVER_SIZE))
    return rec, cov


def run_all(vector: Vector, cases: list[dict], is_next: bool, want=None, strict: bool = True):
    records, cover = [], bytearray(COVER_SIZE)
    c_bytes_low = (
        min(w["low"] for w, c in zip(want, cases) if c["kind"] == SEND_BYTES)
        if want is not None
        else None
    )
    for idx, case in enumerate(cases):
        res = run_case(vector, case, is_next, strict=strict)
        if res is None:
            return None
        rec, cov = res
        if want is not None:
            exp = want[idx]
            for key in ("ret", "head", "tail", "err", "restart", "ring", "area", "args", "log"):
                if rec[key] != exp[key]:
                    if strict:
                        raise AssertionError((case["kind"], key, rec[key], exp[key]))
                    return None
            if rec["abi"] != (ABI_SP, ABI_IX, ABI_IY) or exp["abi"] != (ABI_SP, ABI_IX, ABI_IY):
                if strict:
                    raise AssertionError(("abi", rec["abi"], exp["abi"]))
                return None
            # Tail-sharing usb_loop uses 4 B local stack vs C send_bytes's 6 B,
            # so peak stack across platform.c does not grow.
            min_low = c_bytes_low if (not is_next and case["kind"] == SEND_CRLF) else exp["low"]
            if rec["low"] < min_low:
                if strict:
                    raise AssertionError(("stack deeper", hex(rec["low"]), hex(min_low)))
                return None
        records.append(rec)
        for i, v in enumerate(cov):
            cover[i] |= v
    return records, cover


def mutants_for(is_next: bool) -> list[tuple[str, str]]:
    muts = [
        (r"(call\s+_net_uart_ready\s+ld\s+a,l\s+or\s+a\s+)ret\s+z", r"\1nop"),
        (r"(ld\s+a,\(_uart_ring_head\)\s+cp\s+c\s+)ret\s+z", r"\1nop"),
        (r"(ld\s+hl,_uart_ring_tail\s+ld\s+a,\(hl\)\s+)inc\s+a", r"\1dec a"),
        (r"(ld\s+a,c\s+ld\s+\(_uart_ring_tail\),a)", r"nop"),
        (r"(ld\s+b,\(hl\)\s+)inc\s+b(\s+jr\s+usb_next)", r"\1nop\2"),
        (r"(call\s+_net_uart_send\s+pop\s+de\s+pop\s+bc\s+ld\s+a,l\s+or\s+a\s+jr\s+)nz(,usb_fail)", r"\1z\2"),
        (r"(usb_fail:\s+ld\s+l,)0", r"\g<1>1"),
        (r"(ld\s+b,)2(\s+jr\s+usb_loop)", r"\g<1>1\2"),
        (r"(defb\s+)13,10", r"\g<1>10,10"),
        (r"(defb\s+13,)10", r"\g<1>13"),
    ]
    if is_next:
        muts.append((r"(ld\s+a,\(_net_uart_rx_error\)\s+or\s+a\s+)ret\s+nz", r"\1nop"))
    else:
        muts.append((r"(ld\s+a,\(_setup_restart_requested\)\s+and\s+4\s+)ret\s+nz", r"\1nop"))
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
    want, _ = run_all(c_vec, inputs, is_next)
    got, _ = run_all(asm_vec, inputs, is_next, want)

    head, sep, tail = native.partition("usc_crlf:")
    head_cov, native_live, _ = instrument(head, 0)
    native_cov = head_cov + sep + tail
    ref_cov, ref_live, _ = instrument(reference, 0)
    _, hit_n = run_all(build(tmp, f"asm_cov_{label}", is_next, native_cov), inputs, is_next)
    _, hit_r = run_all(build(tmp, f"c_cov_{label}", is_next, ref_cov), inputs, is_next)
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
        assert run_all(mvec, inputs, is_next, want, strict=False) is None, (
            label, "mutant survived", pattern,
        )
        caught += 1

    asm_sz, c_sz = sizes(asm_vec), sizes(c_vec)
    max_d = [max(ARGS - r["low"] for r, c in zip(got, inputs) if c["kind"] == k) for k in range(3)]
    c_d = [max(ARGS - r["low"] for r, c in zip(want, inputs) if c["kind"] == k) for k in range(3)]
    short = ("pump", "send_bytes", "send_crlf")
    parts = ", ".join(
        f"{s} ASM {a}B/C {c}B (stk {d}/{cd}B)"
        for s, a, c, d, cd in zip(short, asm_sz, c_sz, max_d, c_d)
    )
    return (
        f"[OK] {label} platform_uart: {len(inputs)} cases, "
        f"{len(native_live)} ASM + {len(ref_live)} C markers, {caught} mutants; {parts}"
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="c2asm_platform_uart_") as name:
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
