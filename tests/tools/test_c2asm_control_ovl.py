#!/usr/bin/env python3
"""Compare control_classify_ovl() (CONTROL_CLASSIFY_ASM) with its C reference.

Compiles both versions with the production overlay flags for each target in
c2asm_vectors.ALL_TARGETS and links them with the production
_netchess_after_prefix, _netchess_proto_name_tail and takeback parser.

Every case checks: return value L, payload/ctx/guard memory, preserved
SP/IX/IY (0x5c3a) and peak stack depth <= C (0xA5 sentinels). A second pass
checks every ASM branch/label marker is hit; a third pass verifies every
seeded ASM mutant assembles cleanly and fails equivalence.
"""

from __future__ import annotations

import random
import re
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import ALL_TARGETS as TARGETS, OVERLAY_FLAGS, Vector
from test_c2asm_session_control_res import COVER_SIZE, instrument, seen
from test_c2asm_session_presence_res import helpers
from asm_harness import ROOT, required_tool

import subprocess

MACH_SRC = ROOT / "src/common/protocol/game_protocol_mach.c"
CTRL_SRC = ROOT / "src/spectrum/overlay/control_ovl.c"
EXTRA_SRC = ROOT / "src/common/protocol/game_protocol_extra.c"

AREA = 0xFB00
AREA_SIZE = 128
RX_OFF = 0
CTX_OFF = 96
RX_MAX = 92
STACK_TOP = 0xFEF0
STACK_LOW = 0xFE00
CASE_MAX = 2 + AREA_SIZE  # scr, transport, area
RECORD = 1 + AREA_SIZE + 8
BATCH = 48
ABI_SP, ABI_IX, ABI_IY = STACK_TOP, 0x1234, 0x5C3A

def compile_overlay_unit(
    source: Path, defines: tuple[str, ...], tmp: Path, out_name: str
) -> str:
    out = tmp / out_name
    run = subprocess.run(
        [
            required_tool("zcc"),
            *OVERLAY_FLAGS,
            *defines,
            "-S",
            str(source),
            "-o",
            str(out),
        ],
        cwd=tmp,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return out.read_text(encoding="utf-8")


def strip_directives(text: str) -> str:
    """Keep code sections and drop linker/rodata trailer."""
    lines = []
    for line in text.splitlines():
        s = line.lstrip().upper()
        if s.startswith(("EXTERN ", "GLOBAL ", "PUBLIC ")):
            continue
        if s.startswith("SECTION ") and "CODE_USER" not in s:
            break
        lines.append(line)
    return "\n".join(lines) + "\n"


def extract_rodata_and_code(text: str) -> str:
    """Keep code_user and rodata_compiler/rodata_user while dropping EXTERN/GLOBAL/PUBLIC."""
    lines = []
    in_ignore = False
    for line in text.splitlines():
        s = line.lstrip().upper()
        if s.startswith(("EXTERN ", "GLOBAL ", "PUBLIC ")):
            continue
        if s.startswith("SECTION "):
            if re.search(r"\b(?:IGNORE|DATA_|BSS_)", s):
                in_ignore = True
                continue
            in_ignore = False
            continue
        if not in_ignore:
            lines.append(line)
    return "\n".join(lines) + "\n"


def extract_func(asm: str, name: str) -> str:
    label = f"_{name}:\n"
    assert asm.count(label) == 1, f"missing function {name}"
    body = asm.split(label, 1)[1]
    for end in (
        "\n;\t---------------------------------",
        "\n\tSECTION ",
        "\nSECTION ",
    ):
        body = body.split(end, 1)[0]
    return label + body + "\n"


def load_kernels() -> str:
    shrink = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    after = shrink[
        shrink.index("_netchess_after_prefix:") : shrink.index(
            "_netchesszx_asm_net_copy:"
        )
    ]
    u16 = shrink[
        shrink.index("_netchess_mqtt_session_parse_u16_token:") : shrink.index(
            "; The label stays on SpectraNext"
        )
    ]
    entry_ctrl = (ROOT / "asm/overlay/control/entry_control.asm").read_text(
        encoding="ascii"
    )
    name_tail = entry_ctrl[
        entry_ctrl.index("_netchess_proto_name_tail:") : entry_ctrl.index(
            "_control_format_busy_ovl_entry:"
        )
    ]
    is_mqtt = entry_ctrl[
        entry_ctrl.index("_control_link_is_mqtt:") : entry_ctrl.index(
            "; Game recovery probe/stage"
        )
    ]
    return "\n".join((after, u16, name_tail, is_mqtt)) + "\n"


def compile_takeback_real(defines: tuple[str, ...], tmp: Path) -> str:
    asm = compile_overlay_unit(EXTRA_SRC, defines, tmp, "extra.asm")
    return strip_directives(extract_func(asm, "netchess_proto_takeback_ply")) + "\n"


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir(exist_ok=True)
    ctrl_asm = compile_overlay_unit(
        CTRL_SRC, (*defines, f"-DCONTROL_CLASSIFY_ASM={native}"), tmp, "ctrl.asm"
    )
    assert ("cc_walk:" in ctrl_asm) == bool(native), "wrong CONTROL_CLASSIFY_ASM"
    if native:
        code = strip_directives(extract_func(ctrl_asm, "control_classify_ovl"))
    else:
        code = extract_rodata_and_code(ctrl_asm).split("_control_format_busy_ovl:", 1)[0]
        mach = extract_rodata_and_code(
            compile_overlay_unit(MACH_SRC, defines, tmp, "mach.asm")
        )
        # Both units number their string labels from zero.
        code += re.sub(r"\b(___str_\d+)\b", r"mach_\1", mach)
    return code + "control_classify_ovl_end:\n    defb 0\n"


HARNESS = f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
AREA EQU 0x{AREA:04x}
SECTION code_user
test_start:
    ld sp,0xfff0
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld a,(case_count)
    ld (case_left),a
case_loop:
    ld hl,(case_ptr)
    ld a,(hl)
    ld (scr),a
    inc hl
    ld a,(hl)
    ld (_netchesszx_transport),a
    inc hl
    ld de,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld (case_ptr),hl
    ld hl,STACK_LOW
    ld de,STACK_LOW+1
    ld bc,0xef
    ld (hl),0xa5
    ldir
    ld (harness_sp),sp
    ld sp,0x{STACK_TOP:04x}
    ld ix,0x{ABI_IX:04x}
    ld iy,0x{ABI_IY:04x}
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    ld hl,AREA+{CTX_OFF}
    add a,a
    call _control_classify_ovl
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
    ld de,(result_ptr)
    ld hl,ret_val
    ldi
    ld hl,AREA
    ld bc,{AREA_SIZE}
    ldir
    ld hl,end_sp
    ld bc,8
    ldir
    ld (result_ptr),de
    ld hl,case_left
    dec (hl)
    jp nz,case_loop
    xor a
    ld (test_result),a
test_done:
    jp test_done

_NETCHESS_PROTO_ACK_PREFIX: defm "ACK ",0
_NETCHESS_PROTO_NACK_PREFIX: defm "NACK ",0
_NETCHESS_PROTO_MOVE_PREFIX: defm "MOVE ",0
_NETCHESS_PROTO_CHAT_PREFIX: defm "CHAT ",0
_NETCHESS_PROTO_DRAW: defm "DRAW",0
_NETCHESS_PROTO_CANCEL_DRAW: defm "CANCEL DRAW",0
_NETCHESS_PROTO_CANCEL_RESET: defm "CANCEL RESET",0
_NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX: defm "CANCEL TAKEBACK ",0
_NETCHESS_PROTO_TAKEBACK_PREFIX: defm "TAKEBACK ",0
_NETCHESS_PROTO_ACK_RESIGN: defm "ACK RESIGN",0
_NETCHESS_PROTO_NACK_RESET: defm "NACK RESET",0
_NETCHESS_PROTO_GAME_START: defm "GAME START",0
_NETCHESS_PROTO_BYE: defm "BYE",0
_netchesszx_transport: defb 0

case_ptr: defw 0
result_ptr: defw 0
harness_sp: defw 0
case_left: defb 0
case_count: defb 0
scr: defb 0
ret_val: defb 0
end_sp: defw 0
end_ix: defw 0
end_iy: defw 0
low: defw 0
test_result: defb 255
cover: defs {COVER_SIZE}
case_data: defs {BATCH * CASE_MAX}
result_data: defs {BATCH * RECORD}
"""


def build(tmp: Path, name: str, ctrl_code: str, takeback: str) -> Vector:
    vector = Vector(
        tmp, name, HARNESS + load_kernels() + takeback + ctrl_code + helpers(),
        ["__SDCC_IX"],
    )
    assert 0x8000 + len(vector.original) <= AREA, (
        f"vector overlaps buffers: 0x{0x8000 + len(vector.original):04x} > 0x{AREA:04x}"
    )
    return vector


def instrument_code(code: str) -> tuple[str, list[int]]:
    """Instrument the code and leave the tables behind cc_table untouched."""
    at = code.index("cc_table:")
    inst, live, _next = instrument(code[:at], 0)
    return inst + code[at:], live


def make_area(rng: random.Random, rx: bytes, ctx_ptr: int = AREA + RX_OFF) -> bytes:
    buf = bytearray(rng.randrange(1, 256) for _ in range(AREA_SIZE))
    buf[: len(rx)] = rx[: RX_MAX - 1]
    if len(rx) < RX_MAX:
        buf[len(rx)] = 0
    struct.pack_into("<H", buf, CTX_OFF, ctx_ptr)
    return bytes(buf)


def classify_case(rng: random.Random, rx: bytes, transport: int) -> bytes:
    return bytes((rng.randrange(256), transport)) + make_area(rng, rx)


def build_cases() -> list[bytes]:
    rng = random.Random(0xC027)
    out: list[bytes] = []

    mach_inputs = [
        b"MACH ZX",
        b"MACH NXT",
        b"MACH MAC",
        b"MACH LNX",
        b"MACH PC",
        b"MACH SPCX",
        b"MACH ",
        b"MACH",
        b"MACH Z",
        b"MACH ZX ",
        b"MACH ZXX",
        b"MACH N",
        b"MACH NX",
        b"MACH NXQ",
        b"MACH NXT ",
        b"MACH M",
        b"MACH MA",
        b"MACH MAZ",
        b"MACH MAC!",
        b"MACH L",
        b"MACH LN",
        b"MACH LNZ",
        b"MACH LNX0",
        b"MACH P",
        b"MACH PQ",
        b"MACH PCX",
        b"MACH PC ",
        b"MACH S",
        b"MACH SP",
        b"MACH SPC",
        b"MACH SPCQ",
        b"MACH SPCXX",
        b"MACH SPCX ",
        b"MACH zx",
        b"mach ZX",
        b" MACH ZX",
        b"MACH\x00ZX",
        b"MACH \xff",
        b"MACH \x80",
        b"",
        b"MOVE 1 e2e4",
    ]
    rs_body = b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123"
    assert len(rs_body) == 30
    ctrl_inputs = mach_inputs + [
        b"HELLO DIRECT ",
        b"HELLO DIRECT foo",
        b"HELLO DIRECT",
        b"HELLO ",
        b"MOVE ",
        b"MOVE 1 e2e4",
        b"MOVE",
        b"CHAT ",
        b"CHAT hello world",
        b"CHAT",
        b"CANCEL RESET",
        b"CANCEL RESET ",
        b"CANCEL RESET x",
        b"CANCEL RESE",
        b"CANCEL DRAW",
        b"CANCEL DRAW ",
        b"CANCEL DRAW x",
        b"CANCEL ",
        b"BYE",
        b"BYE ",
        b"BYE x",
        b"BUSY",
        b"BUSY ",
        b"BUSY x",
        b"TAKEBACK 1",
        b"TAKEBACK 65535",
        b"TAKEBACK 0",
        b"TAKEBACK 1 x",
        b"TAKEBACK ",
        b"TAKEBACK",
        b"CANCEL TAKEBACK 1",
        b"CANCEL TAKEBACK 42",
        b"CANCEL TAKEBACK 0",
        b"CANCEL TAKEBACK 1 x",
        b"CANCEL TAKEBACK",
        b"MACH XX",
        b"MACH ZX ",
        b"MACH ",
        b"MNAME A",
        b"MNAME 0123456789",
        b"MNAME A_Z-0",
        b"MNAME ",
        b"MNAME 01234567890",
        b"MNAME abc",
        b"MNAME A!",
        b"ACK GAME START",
        b"ACK GAME START x",
        b"ACK GAME START ",
        b"ACK GAME STARTx",
        b"ACK RESET",
        b"ACK RESET x",
        b"ACK RESETx",
        b"ACK DRAW",
        b"ACK DRAW x",
        b"ACK DRAWx",
        b"ACK RESIGN",
        b"ACK RESIGN x",
        b"ACK RESIGNx",
        b"ACK 0",
        b"ACK 1",
        b"ACK 12",
        b"ACK 12345",
        b"ACK 123456",
        b"ACK 12345 x",
        b"ACK 12345x",
        b"ACK 9 e4",
        b"ACK ",
        b"ACK",
        b"ACK x",
        b"ACK 1x",
        b"ACK 1:",
        b"NACK 12/",
        b"ACK RQ",
        b"ACK RS00 " + rs_body,
        b"NACK GAME START",
        b"NACK GAME START busy",
        b"NACK GAME STARTx",
        b"NACK RESET",
        b"NACK RESET reason",
        b"NACK RESETx",
        b"NACK DRAW",
        b"NACK DRAW no",
        b"NACK DRAWx",
        b"NACK RESIGN",
        b"NACK RESIGN why",
        b"NACK RESIGNx",
        b"NACK 0",
        b"NACK 1",
        b"NACK 12345",
        b"NACK 123456",
        b"NACK 12345 reason",
        b"NACK 12345x",
        b"NACK ",
        b"NACK",
        b"NACK RQ",
        b"NACK /",
        b"NACK :",
        b"GAME START",
        b"GAME START 123",
        b"GAME START ",
        b"GAME STARTx",
        b"RESET",
        b"RESET ",
        b"RESET x",
        b"DRAW",
        b"DRAW ",
        b"DRAW x",
        b"RESIGN",
        b"RESIGN ",
        b"RESIGN x",
        b"1",
        b"12345",
        b"12 x",
        b"RQ",
        b"RY",
        b"RN",
        b"RA",
        b"RZ",
        b"R",
        b"RQ ",
        b"RQx",
        b"RYx",
        b"RNx",
        b"RAx",
        b"RX",
        b"RS",
        b"RS0",
        b"RS00",
        b"RS00x" + rs_body,
        b"RS02 " + rs_body,
        b"RS10 " + rs_body,
        b"RX00 " + rs_body,
        b"RS00 " + rs_body,
        b"RS01 " + rs_body,
        b"RS00 " + rs_body[:29],
        b"RS00 " + rs_body + b"X",
        b"RS01 " + rs_body[:15] + b"\x00" + rs_body[16:],
        b"RS00 " + rs_body[:29] + b"\x00",
        b"RS00 " + b"\x00" + rs_body[1:],
        b"",
        b"UNKNOWN",
        b"\xff\x80\x01",
    ]
    for s in ctrl_inputs:
        for mqtt in (0, 1):
            out.append(classify_case(rng, s, mqtt))
    # Also probe non-1 truthy transport byte
    out.append(classify_case(rng, b"HELLO DIRECT x", 2))
    out.append(classify_case(rng, b"HELLO DIRECT x", 0xFF))
    # Exact null-in-RS00 at every offset 5..34
    for pos in range(30):
        b = bytearray(b"RS00 " + rs_body)
        b[5 + pos] = 0
        out.append(classify_case(rng, bytes(b), 1))
    # Fuzz/truncated/mutated classify payloads
    for _ in range(400):
        base = bytearray(rng.choice(ctrl_inputs))
        if base and rng.random() < 0.8:
            op = rng.randrange(3)
            if op == 0:
                base[rng.randrange(len(base))] = rng.choice(
                    b" AGMRNDSTCEBYULOPQ0123456789:-_\x00\x7f\x80\xff"
                )
            elif op == 1:
                base = base[: rng.randrange(len(base) + 1)]
            else:
                base.insert(rng.randrange(len(base) + 1), rng.choice(b" 09ARZ\xff"))
        out.append(classify_case(rng, bytes(base), rng.choice((0, 1))))

    rng.shuffle(out)
    return out


def check(asm: bytes, ref: bytes) -> str | None:
    if asm[0] != ref[0]:
        return f"event asm={asm[0]} c={ref[0]}"
    if asm[1 : 1 + AREA_SIZE] != ref[1 : 1 + AREA_SIZE]:
        return "memory"
    *abi, low = struct.unpack_from("<HHHH", asm, 1 + AREA_SIZE)
    *abi_c, low_c = struct.unpack_from("<HHHH", ref, 1 + AREA_SIZE)
    if abi != [ABI_SP, ABI_IX, ABI_IY] or abi_c != abi:
        return f"abi asm={abi} c={abi_c}"
    if low < low_c:
        return f"stack deeper asm={low:04x} c={low_c:04x}"
    return None


def depth(records: list[bytes]) -> int:
    return max(ABI_SP - struct.unpack_from("<H", r, RECORD - 2)[0] for r in records)


def run_batches(vector: Vector, inputs: list[bytes], want=None, strict: bool = True):
    records, cover = [], bytearray(COVER_SIZE)
    for start in range(0, len(inputs), BATCH):
        batch = inputs[start : start + BATCH]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("case_data", b"".join(batch))

        try:
            ram = vector.run(seed, counter=120_000_000)
        except AssertionError:
            if strict:
                raise
            return None
        data = ram.data("result_data", len(batch) * RECORD)
        got = [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]
        if want is not None:
            for rec, exp, cb in zip(got, want[start:], batch):
                problem = check(rec, exp)
                if problem is not None:
                    if strict:
                        raise AssertionError((problem, cb[1], cb[2:].split(b"\0")[0]))
                    return None
        records += got
        for i, value in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= value
    return records, cover


MUTANTS = (
    (r"(cp\s+'C'\s+ld\s+l,)37", r"\g<1>26"),
    (r"(ld\s+l,)26", r"\g<1>37"),
    (r"(ld\s+l,)0x47", r"\g<1>0x46"),
    (r"(call\s+_control_link_is_mqtt\s+jr\s+)nz", r"\1z"),
    (r"(ld\s+hl,cc_table\+)3", r"\g<1>0"),
    (r"(ld\s+a,\(de\)\s+or\s+a\s+jr\s+z,cc_matched\s+cp\s+\(hl\)\s+inc\s+hl\s+inc\s+de\s+jr\s+)z", r"\1nz"),
    (r"bit\s+7,\(hl\)", "bit 6,(hl)"),
    (r"bit\s+5,\(hl\)", "bit 4,(hl)"),
    (r"(cp\s+)0x20(\s+jr\s+nz,cc_next)", r"\g<1>0x21\2"),
    (r"(and\s+)0x5f", r"\g<1>0x7f"),
    (r"(ld\s+b,)30", r"\g<1>29"),
    (r"(ld\s+l,)23", r"\g<1>24"),
    (r"(cc_none:\s+ld\s+l,)0", r"\g<1>1"),
    (r"(inc\s+a\s+jr\s+)z(,cc_ply)", r"\1nz\2"),
    (r"(sub\s+)0x30(\s+cp\s+10\s+jr\s+nc,cc_tokens)", r"\g<1>0x31\2"),
    (r"(cp\s+)10(\s+jr\s+nc,cc_tokens)", r"\g<1>9\2"),
    (r"(ld\s+b,)5(\s+cc_digit:)", r"\g<1>4\2"),
    (r"(and\s+)0xdf", r"\g<1>0xff"),
    (r"(cp\s+)10(\s+jr\s+nc,cc_none)", r"\g<1>11\2"),
    (r"defb\s+0x80\+25", "defb 25"),
    (r"defb\s+0x20\+19", "defb 19"),
    (r"defb\s+0x20\+10", "defb 10"),
    (r"(cc_ack_table:\s+defb\s+)4", r"\g<1>9"),
    (r"defb\s+0x46", "defb 0x45"),
    (r'defm\s+"BUSY",0', 'defm "BUSX",0'),
    (r'defm\s+"RS01 ",0', 'defm "RS02 ",0'),
)


def marker_names(text: str, markers: list[int]) -> dict[int, str]:
    names, label, lines = {}, "entry", text.split("\n")
    for at, line in enumerate(lines):
        match = re.match(r"^(\w+):", line.strip())
        if match:
            label = match.group(1)
        found = re.search(r"cover\+(\d+)", line)
        if found and int(found.group(1)) // 2 in markers:
            names[int(found.group(1)) // 2] = f"{label}: {lines[at - 1].strip()}"
    return names


def run_target(label: str, defines: tuple[str, ...], inputs: list[bytes], tmp: Path) -> str:
    takeback = compile_takeback_real(defines, tmp)
    ctrl_a = compile_variant(defines, 1, tmp / "asm")
    ctrl_c = compile_variant(defines, 0, tmp / "c")
    asm_vec = build(tmp, f"asm_{label}", ctrl_a, takeback)
    want, _ = run_batches(build(tmp, f"c_{label}", ctrl_c, takeback), inputs)
    got, _ = run_batches(asm_vec, inputs, want)

    cov, live = instrument_code(ctrl_a)
    _, hit = run_batches(build(tmp, f"cov_{label}", cov, takeback), inputs)
    named = marker_names(cov, live)
    missed = [named[i] for i in live if not seen(hit, i)]
    assert not missed, (label, "ASM branches missed", missed)

    for n, (pat, repl) in enumerate(MUTANTS):
        assert len(re.findall(pat, ctrl_a)) == 1, ("mutant not unique", pat)
        vec = build(tmp, f"mut{n}_{label}", re.sub(pat, repl, ctrl_a), takeback)
        assert run_batches(vec, inputs, want, strict=False) is None, (
            f"{label}: mutant {pat!r} survived"
        )

    size = asm_vec.address("control_classify_ovl_end") - asm_vec.address(
        "_control_classify_ovl"
    )
    return (
        f"[OK] {label} control_classify_ovl: ASM = C on {len(inputs)} cases, "
        f"stack {depth(got)} B <= C {depth(want)} B, {len(live)} markers hit, "
        f"{len(MUTANTS)} mutants caught; {size} B"
    )


def main() -> int:
    inputs = build_cases()
    with tempfile.TemporaryDirectory(prefix="c2asm_control_ovl_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=len(TARGETS)) as pool:
            jobs = []
            for idx, (label, _is_next, defines) in enumerate(TARGETS):
                tmp = root / str(idx)
                tmp.mkdir()
                jobs.append(pool.submit(run_target, label, defines, inputs, tmp))
            for job in jobs:
                print(job.result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
