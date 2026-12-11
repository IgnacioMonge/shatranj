#!/usr/bin/env python3
"""Run mqtt_time_payload_ovl (src/spectrum/overlay/mqtt_tx_ovl.c), the SNTP
answer parser of MQTT_TX, as the hand-written Z80 of Classic and Next and as
its C (MQTT_TIME_ASM=0) over valid answers, every month, the day, year and
hour edges, truncated lines and mutated text. Both use the production
netchess_after_prefix and must return the same value and call the clock and FAT date setters with the same arguments. The
ASM may not reach deeper into the stack than the C, and seeded mutants of
the ASM must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_presence_res import helpers
from test_spectrum_asm_vectors import ROOT

SOURCE = "src/spectrum/overlay/mqtt_tx_ovl.c"
BATCH = 320
TEXT = 48  # text and its NUL
SEED = TEXT + 1  # + offset of the pointer passed
RECORD = 18
ABI = b"\x00\xff\x34\x12\x3a\x5c"

HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
time_case:
    ld hl,(case_ptr)
    ld de,text_buf
    ld bc,{SEED}
    ldir
    ld (case_ptr),hl
    ld hl,record
    ld de,record + 1
    ld bc,{RECORD - 1}
    ld (hl),0
    ldir
    ld hl,0xfe00
    ld b,0xf0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld a,(text_offset)
    ld e,a
    ld d,0
    ld hl,text_buf
    add hl,de
    ld bc,0x5555
    ld de,0x6666
    call _mqtt_time_payload_ovl
    ld a,l
    ld (returned),a
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,0xfe00
    ld b,0xf0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (stack_low),hl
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
    jr nz,time_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

; void spectrum_net_runtime_set_clock(hour, minute, second)
_spectrum_net_runtime_set_clock:
    ld hl,clock_calls
    inc (hl)
    ld hl,2
    add hl,sp
    ld de,clock_args
    ld bc,3
    ldir
    ld bc,0x9999
    ld de,0x8888
    ld hl,0x7777
    ret
; void spectrum_net_runtime_set_fat_stamp(date, time)
_spectrum_net_runtime_set_fat_stamp:
    ld hl,stamp_calls
    inc (hl)
    ld hl,2
    add hl,sp
    ld de,stamp_args
    ld bc,4
    ldir
    ld bc,0x9999
    ld de,0x8888
    ld hl,0x7777
    ret
_mqtt_epoch: defm " 1970"
    defb 0
guard_before: defs 16, 0x3a
text_buf: defs {TEXT}
text_offset: defb 0
record:
returned: defb 0
clock_calls: defb 0
clock_args: defs 3
stamp_calls: defb 0
stamp_args: defs 4
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
case_data: defs {BATCH * SEED}
result_data: defs {BATCH * RECORD}
"""

MUTANTS = (
    (r"(ld\s+e,\s*)3\b", r"\g<1>2"),
    (r"(ld\s+e,\s*)6\b", r"\g<1>7"),
    (r"(cp\s+)0x3a", r"\g<1>0x3b"),
    (r"(jr\s+)nz(,\s*mqtt_time_fail)", r"\g<1>z\2"),
    (r"(cp\s+)24\b", r"\g<1>25"),
    (r"(jr\s+)nc(,\s*mqtt_time_fail)", r"\g<1>c\2"),
    (r"(push\s+af\s+inc\s+sp\s+)push(\s+bc)", r"\g<1>push de\n push\2"),
    (r"(ld\s+de,\s*)11\b", r"\g<1>12"),
    (r"(ld\s+de,\s*)11\b", r"\g<1>10"),
    (r"(pop\s+hl\s+ret\s+c\s+dec\s+hl\s+ld\s+a,\s*\(hl\)\s+cp\s+)0x20", r"\g<1>0x21"),
    (r"(sub\s+0x30\s+cp\s+)10(\s+ret\s+nc\s+ld\s+b)", r"\g<1>9\2"),
    (r"(ld\s+b,\s*a\s+dec\s+hl\s+ld\s+a,\s*\(hl\)\s+cp\s+)0x20", r"\g<1>0x2d"),
    (r"(sub\s+0x30\s+cp\s+)10(\s+ret\s+nc\s+ld\s+c)", r"\g<1>3\2"),
    (r"(ld\s+c,\s*a\s+add\s+a,\s*a\s+)add\s+a,\s*a", r"\g<1>nop"),
    (r"(mqtt_time_day:\s+(?:;[^\n]*\s+)?dec\s+hl\s+ld\s+a,\s*\(hl\)\s+cp\s+)0x20", r"\g<1>0x21"),
    (r"(dec\s+hl\s+dec\s+hl\s+)dec\s+hl(\s+push\s+hl)", r"\g<1>nop\2"),
    (r"(or\s+a\s+ret\s+)z(\s+ld\s+c,\s*a)", r"\g<1>nz\2"),
    (r"(ld\s+de,\s*)15\b", r"\g<1>14"),
    (r"(add\s+hl,\s*de\s+ld\s+a,\s*\(hl\)\s+cp\s+)0x20", r"\g<1>0x21"),
    (r"(cp\s+)0x32", r"\g<1>0x31"),
    (r"(cp\s+)0x30(\s+ret\s+nz)", r"\g<1>0x31\2"),
    (r"(sub\s+)20\b", r"\g<1>21"),
    (r"(cp\s+)32\b", r"\g<1>33"),
    (r"(cp\s+)32\b", r"\g<1>31"),
    (r"(add\s+a,\s*)40\b", r"\g<1>41"),
    (r"(dec\s+a\s+cp\s+)31\b", r"\g<1>32"),
    (r"(dec\s+a\s+cp\s+)31\b", r"\g<1>30"),
    (r"(ld\s+a,\s*b\s+)dec\s+a(\s+cp\s+31)", r"\g<1>nop\2"),
    (r"(cp\s+)8(\s+ccf)", r"\g<1>9\2"),
    (r"(cp\s+8\s+)ccf", r"\g<1>nop"),
    (r"(and\s+)0xe0", r"\g<1>0xc0"),
    (r"(ld\s+de,\s*)0(\s+push\s+de\s+push\s+hl)", r"\g<1>1\2"),
    (r"(call\s+mqtt_time_date\s+ld\s+l,\s*)1", r"\g<1>0"),
    (r"(mqtt_time_none:\s+pop\s+hl\s+ld\s+l,\s*)0", r"\g<1>1"),
    (r"(cp\s+e\s+)ccf", r"\g<1>scf"),
    (r"(add\s+a,\s*d\s+)add\s+a,\s*a(\s+ld\s+d,\s*a)", r"\g<1>nop\2"),
    (r"(sub\s+0x30\s+cp\s+)10(\s+ccf)", r"\g<1>9\2"),
    (r"(bit\s+7,\s*a\s+jr\s+)z", r"\g<1>nz"),
    (r"(and\s+)0x7f", r"\g<1>0xff"),
    (r"(cp\s+e\s+ld\s+a,\s*\(hl\)\s+ret\s+)z", r"\g<1>nz"),
    (r"(or\s+a\s+ret\s+nz\s+jr\s+)mqtt_time_month_skip", r"\g<1>mqtt_time_month_next"),
    (r"(defb\s+0x41,\s*)0x70,\s*4,\s*8", r"\g<1>0x71, 4, 8"),
    (r"(defb\s+0x41,\s*0x70,\s*)4,\s*8", r"\g<1>8, 4"),
    (r"(defb\s+)0x44(,\s*0,\s*12)", r"\g<1>0x45\2"),
    (r"(defb\s+0x46,\s*0,\s*)2,\s*2", r"\g<1>3, 3"),
    (r"(defb\s+0x4a,\s*)0x61(,\s*1)", r"\g<1>0x62\2"),
    (r"(defb\s+0x4a,\s*0x61,\s*1,\s*)0", r"\g<1>7"),
    (r"(defb\s+0x4a,\s*)0xee", r"\g<1>0x6e"),
    (r"(defb\s+0x4a,\s*0xee,\s*)6,\s*7", r"\g<1>7, 6"),
    (r"(defb\s+0x4d,\s*)0xf2", r"\g<1>0x72"),
    (r"(defb\s+0x4d,\s*0xf2,\s*)3,\s*5", r"\g<1>5, 3"),
    (r"(defb\s+0x4e,\s*0,\s*)11,\s*11", r"\g<1>10, 10"),
    (r"(defb\s+0x4f,\s*0,\s*)10,\s*10", r"\g<1>11, 11"),
    (r"(defb\s+)0x53(,\s*0,\s*9)", r"\g<1>0x54\2"),
)

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
ODD_MONTHS = "Axx Aug Apx Dxx Fxx Jax Jxn Jxx Mxr Mxx Nxx Oxx Sxx Xan jan J\0n".split(" ")
DAYS = ("04", " 4", "x4", "00", "01", "31", "32", "39", "99", "4 ", "1x", "  ", "10")
YEARS = ("2016", "2020", "2021", "2051", "2052", "2019", "2099", "1970", "20x1", "201x", "2 20",
         "3020", "2120")
TIMES = ("14:48:05", "00:00:00", "23:59:59", "24:00:00", "29:59:59", "30:00:00", "12:60:00",
         "12:59:60", "19:5:300", "12-34:56", "12:34;56", "1a:00:00", "12:3a:00", "12:34:5a",
         "09:09:09")
NOISE = " :0123456789AaDFJMNOSpnrx\0"


def text(rng: random.Random) -> bytes:
    kind = rng.randrange(8)
    month = rng.choice(MONTHS) if rng.randrange(4) else rng.choice(ODD_MONTHS)
    day = rng.choice(DAYS) if rng.randrange(3) == 0 else f"{rng.randrange(1, 32):02d}"
    year = rng.choice(YEARS) if rng.randrange(3) == 0 else f"20{rng.randrange(18, 54):02d}"
    time = rng.choice(TIMES) if rng.randrange(3) == 0 else (
        f"{rng.randrange(26):02d}:{rng.randrange(60):02d}:{rng.randrange(60):02d}")
    line = f"{rng.choice(('Thu ', 'Mon ', '', 'x', '12:3 '))}{month} {day} {time} {year}"
    if kind == 0:
        line = line[: rng.randrange(len(line) + 1)]
    elif kind == 1:
        line = line[rng.randrange(12):]
    elif kind == 2:
        chars = list(line)
        for _ in range(rng.randint(1, 2)):
            chars[rng.randrange(len(chars))] = rng.choice(NOISE)
        line = "".join(chars)
    elif kind == 3:
        line = f"{time}{rng.choice((' 1970', ' 197', '', ' 2024', ' 19700'))}"
    elif kind == 4:
        line = f"{rng.choice(MONTHS)} {day} {time} 1970"
    data = line.encode("latin-1").split(b"\0")[0][: TEXT - 1]
    return data + bytes(TEXT - len(data))


def cases() -> list[bytes]:
    rng = random.Random(0x5A7)
    out = []
    for month in MONTHS + ODD_MONTHS:
        for day, year in (("04", "2016"), ("31", "2051"), (" 1", "2020")):
            line = f"Thu {month} {day} 14:48:05 {year}".encode("latin-1").split(b"\0")[0]
            out.append(line + bytes(TEXT - len(line)) + b"\0")
    while len(out) % BATCH or len(out) < 12 * BATCH:
        # Mostly from the start; sometimes the pointer enters inside the line.
        out.append(text(rng) + bytes((rng.choice((0, 0, 0, 1, 4, 9, 12)),)))
    return out


def build(tmp: Path, name: str, functions: str) -> Vector:
    functions = "\n".join(
        line
        for line in functions.splitlines()
        if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
    )
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    prefix = kernels.split("_netchess_after_prefix:\n", 1)[1].split("\n\n", 1)[0]
    vector = Vector(
        tmp,
        name,
        HARNESS + functions + "\ntime_end:\n_netchess_after_prefix:\n" + prefix + "\n" + helpers(),
        ["__SDCC_IX"],
    )
    assert vector.address("result_data") + BATCH * RECORD < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=60_000_000)
    assert ram.data("guard_before", 16) == b"\x3a" * 16
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    for got, want, case in zip(asm, c, batch):
        low = lambda record: int.from_bytes(record[10:12], "little")
        assert got[:10] == want[:10], (where, case, got.hex(), want.hex())
        assert got[12:] == want[12:] == ABI, (where, case)
        assert low(got) >= low(want), (where, case, hex(low(got)), hex(low(want)))


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_mqtt_time_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = compile_functions(SOURCE, ("mqtt_time_payload_ovl",), defines, tmp)
            c = compile_functions(
                SOURCE,
                ("mqtt_time_payload_ovl", "mqtt_set_fat_stamp_ovl",
                 "mqtt_parse_2digits_ovl", "mqtt_month_ovl"),
                (*defines, "-DMQTT_TIME_ASM=0"),
                tmp,
            )
            assert "mqtt_time_field:" in asm and "mqtt_time_field:" not in c
            asm_vector = build(tmp, f"asm_{target}", asm)
            c_vector = build(tmp, f"c_{target}", c)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(run(asm_vector, batch), want[index], batch, f"{target} batch {index}")
            records = [record for records in want for record in records]
            # return, clock calls, FAT date calls: every outcome is exercised.
            seen = {(r[0], r[1], r[5]) for r in records}
            assert seen == {(0, 0, 0), (1, 1, 0), (1, 1, 1)}, seen
            assert sum(r[5] for r in records) > 200, "few FAT dates"
            assert len({bytes(r[6:8]) for r in records if r[5]}) > 100
            caught = 0
            for n, (pattern, repl) in enumerate(MUTANTS):
                mutated, count = re.subn(pattern, repl, asm, count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                try:
                    vector = build(tmp, f"mutant{n}_{target}", mutated)
                    for index, batch in enumerate(batches):
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {pattern!r} survived")
            size = asm_vector.address("time_end") - asm_vector.address("_mqtt_time_payload_ovl")
            c_size = c_vector.address("time_end") - c_vector.address("_mqtt_time_payload_ovl")
            print(
                f"[OK] {target} MQTT SNTP time: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; "
                f"ASM {size} B, C {c_size} B"
            )


if __name__ == "__main__":
    main()
