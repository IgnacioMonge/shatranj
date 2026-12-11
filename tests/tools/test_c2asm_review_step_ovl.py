#!/usr/bin/env python3
"""Run review_step_ovl, the REVIEW overlay's STJ validation step, on a Z80.

review_ovl.c is compiled for Classic (with and without the RAM cache that
moves note_low), Next and SpectraNext twice: with its ASM review_step_ovl
and with REVIEW_STEP_ASM=0, the C reference. Each case seeds the study
workspace, the review flags, a scripted CRC result and key stream, calls
review_step_ovl once and logs its return, a hash of every external call
with its arguments and the workspace at that call, the workspace hash and
its step fields. The two logs must match byte for byte. strlen, memcmp and
spectrum_streq run real and unlogged: they only compute.

The deepest stack at any callee entry and the deepest byte the step touched
are logged too; neither may be deeper in ASM than in C. A cover build adds
a marker after every label and conditional branch of both step bodies:
every marker must be reached. Seeded mutants of the ASM must each change
the log. Last, the compiled step and module sizes are reported.
"""

from __future__ import annotations

import os
import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_c2asm_session_control_res import instrument
from test_c2asm_study_ui_ovl import TARGETS, helpers
from test_spectrum_asm_vectors import ROOT, required_tool

WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR, the study arena
WS_SIZE = 640  # every spectrum_study_t field and input[255], on every target
COVER = 0xF000  # marker table; the log must end below it
COVER_SIZE = 1024
STEP_FIELDS = (176, 48)  # source_offset .. marked, logged raw
RECORD = 1 + 2 + 1 + 1 + 1 + 2 + STEP_FIELDS[1] + 1 + 1
SCRIPT_BUDGET = 6000
BATCH_MAX = 170

# Workspace offsets shared by every target (study.h; the contracts in the
# sources pin the ones the ASM uses).
SOURCE_OFFSET, COUNT, SEEN, CRC, EXPECTED, DEPTH = 176, 184, 186, 188, 190, 192
TOTAL, CURSOR, REQUEST, OWNER, PHASE, UI_PHASE, RESULT = (
    194,
    196,
    198,
    199,
    200,
    201,
    202,
)
IO_OP, IO_LEN, INPUT_POS, INPUT_LEN, PGN_OP, EOF, ERROR = (
    204,
    205,
    206,
    207,
    209,
    210,
    211,
)
SNAPSHOT, CHECK, KEY_HELD, PATH, IO, INPUT = 212, 214, 219, 224, 267, 347
RECORD_AT, MOVE, CHAT, NOTES, NOTE_PLY = 411, 426, 439, 440, 442
B64, PLY = 67, 127  # source.stj.b64, source.stj.meta.ply


def ram_cache(defines: tuple[str, ...]) -> bool:
    """SPECTRUM_STUDY_RAM_CACHE adds ram_bytes before batch_count."""
    return "-DNETCHESSZX_CLASSIC_BOOT" in defines


def late_offsets(defines: tuple[str, ...]) -> dict[str, int]:
    shift = 2 if ram_cache(defines) else 0
    return {
        "batch": 444 + shift,
        "duration": 445 + shift,
        "note_low": 454 + shift,
        "note_high": 456 + shift,
    }


# --- Harness -----------------------------------------------------------------

HARNESS = r"""
op_table:
    DEFW op_poke, op_fill, op_case, op_dump

; DEFB seed; pokes DEFW offset | len << 10 and len bytes; DEFW 0; the
; GLOBALS bytes: one step call.
op_case:
    call fetch
    ld e, a
    ld hl, WS
    ld bc, WS_SIZE
case_fill:
    ld (hl), e
    ld a, e
    add a, a
    add a, a
    add a, e
    add a, 0x35
    ld e, a
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, case_fill
case_poke:
    call fetch_word
    ld a, d
    or e
    jr z, case_globals
    ld a, d
    rrca
    rrca
    and 0x3f
    ld b, a
    ld a, d
    and 3
    ld d, a
    ld hl, WS
    add hl, de
case_byte:
    push hl
    call fetch
    pop hl
    ld (hl), a
    inc hl
    djnz case_byte
    jr case_poke
case_globals:
    ld hl, globals
    ld b, GLOBALS_SIZE
case_global:
    push hl
    call fetch
    pop hl
    ld (hl), a
    inc hl
    djnz case_global
    ld hl, 0
    ld (call_hash), hl
    xor a
    ld (call_count), a
    ld (frames), a
    ld (polls), a
    ld (deepest), a
    ld (key_index), a
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 0xff
    ld (hl), 0xa5
    ldir
    ld hl, WS
    call ENTRY
    ld a, l
    ld (step_l), a
    ld hl, 0xfe00
case_depth:
    ld a, (hl)
    cp 0xa5
    jr nz, case_log
    inc l
    jr nz, case_depth
case_log:
    xor a
    sub l
    ld (touched), a
    ld a, (step_l)
    call log_a
    ld hl, (call_hash)
    call log_hl
    ld a, (call_count)
    call log_a
    ld a, (frames)
    call log_a
    ld a, (polls)
    call log_a
    call ws_hash
    call log_hl
    ld hl, WS + STEP_AT
    ld b, STEP_SIZE
    call log_block
    ld a, (deepest)
    call log_a
    ld a, (touched)
    call log_a
    jp next_op

; The marker table, after the batch's cases.
op_dump:
    ld hl, COVER
    ld c, COVER_SIZE / 256
dump_loop:
    ld b, 0
    call log_block
    dec c
    jr nz, dump_loop
    jp next_op

; HL = hash of the workspace.
ws_hash:
    ld hl, WS
    ld bc, WS_SIZE
; HL = start, BC = count: HL = the bytes hashed (h * 33 + byte).
hash_block:
    ld de, 0
hash_block_loop:
    ld a, (hl)
    push hl
    ex de, hl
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
    ex de, hl
    pop hl
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, hash_block_loop
    ex de, hl
    ret

; A = call id. Count the call, keep the deepest callee entry (two above
; this helper's SP) and fold the id and the workspace hash into call_hash.
; BC, DE and HL survive.
stub_enter:
    ld (sp_probe), sp
    push hl
    push de
    push bc
    ld hl, call_count
    inc (hl)
    call hash_a
    ld hl, 0xfefe
    ld de, (sp_probe)
    or a
    sbc hl, de
    ld a, (deepest)
    cp l
    jr nc, stub_deep
    ld a, l
    ld (deepest), a
stub_deep:
    call ws_hash
    ld a, l
    call hash_a
    ld a, h
    call hash_a
    pop bc
    pop de
    pop hl
    ret

; Fold A into call_hash; BC, DE and HL survive.
hash_a:
    push de
    push hl
    ld hl, (call_hash)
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
    ld (call_hash), hl
    pop hl
    pop de
    ret

; Fold the text at HL with its NUL (64 bytes at most).
hash_str:
    ld b, 64
hash_str_loop:
    ld a, (hl)
    call hash_a
    or a
    ret z
    inc hl
    djnz hash_str_loop
    ret

; Fold B stack bytes from SP + 4 (above the stub's return) and complement
; them: the callee owns its argument slots.
hash_args:
    ld hl, 4
    add hl, sp
hash_args_loop:
    ld a, (hl)
    call hash_a
    cpl
    ld (hl), a
    inc hl
    djnz hash_args_loop
    ret

; A callee may change AF, BC, DE and HL: every stub returns them changed.
scramble:
    ld a, 0x5a
; Return A in L.
ret_l:
    ld l, a
    ld h, 0xc3
keep_hl:
    ld bc, 0x9e37
    ld de, 0x79b9
    ld a, 0x96
    scf
    ret

_spectrum_render_status:
    ld a, 0x21
    jr stub_text
_spectrum_render_input:
    ld a, 0x22
stub_text:
    call stub_enter
    call hash_str
    jp scramble

_spectrum_render_input_cell:
    ld a, 0x23
    call stub_enter
    ld b, 3
cell_loop:
    ld a, (hl)
    call hash_a
    inc hl
    djnz cell_loop
    jp scramble

_spectrum_frame_wait:
    ld a, 0x24
    call stub_enter
    ld hl, frames
    inc (hl)
    jp scramble

; Scripted keys, then 0 and ESC in turn so a prompt always ends.
_spectrum_key_poll:
    ld a, 0x25
    call stub_enter
    ld hl, polls
    inc (hl)
    ld a, (hl)
    cp 60
    ld a, 0xe5
    jp nc, fail
    ld hl, key_index
    ld a, (hl)
    inc (hl)
    cp KEYS_SIZE
    jr nc, key_tail
    ld e, a
    ld d, 0
    ld hl, keys
    add hl, de
    ld a, (hl)
    jp ret_l
key_tail:
    rra
    sbc a, a
    and 27
    jp ret_l

; Pure helpers of the C build: real, unlogged, registers scrambled.
_strlen_fastcall:
    ld d, h
    ld e, l
    xor a
    ld b, a
    ld c, a
    cpir
    dec hl
    or a
    sbc hl, de
    jp keep_hl

_memcmp_callee:
    pop af
    pop hl
    pop de
    pop bc
    push af
memcmp_loop:
    ld a, b
    or c
    jr z, memcmp_same
    ld a, (de)
    cp (hl)
    jr nz, memcmp_differ
    inc hl
    inc de
    dec bc
    jr memcmp_loop
memcmp_same:
    ld hl, 0
    jp keep_hl
memcmp_differ:
    ld hl, 1
    jr c, memcmp_sign
    dec hl
    dec hl
memcmp_sign:
    jp keep_hl

call_hash: DEFW 0
call_count: DEFB 0
frames: DEFB 0
polls: DEFB 0
deepest: DEFB 0
touched: DEFB 0
key_index: DEFB 0
step_l: DEFB 0
"""


def harness(
    entry: str, extra_stubs: str, globals_text: str, globals_size: int, keys_size: int
) -> str:
    equates = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nWS EQU 0x{WS:04x}\nWS_SIZE EQU {WS_SIZE}\n"
        f"COVER EQU 0x{COVER:04x}\nCOVER_SIZE EQU {COVER_SIZE}\n"
        f"STEP_AT EQU {STEP_FIELDS[0]}\nSTEP_SIZE EQU {STEP_FIELDS[1]}\n"
        f"GLOBALS_SIZE EQU {globals_size}\nKEYS_SIZE EQU {keys_size}\n"
        f"ENTRY EQU {entry}\n"
    )
    return equates + INTERPRETER + HARNESS + extra_stubs + "globals:\n" + globals_text


OP_CASE, OP_DUMP = 3, 4


class Case:
    """One step call: the workspace fill seed, pokes and harness globals."""

    def __init__(self, seed: int, globals_bytes: bytes):
        self.seed = seed & 0xFF or 0x6B
        self.pokes: list[tuple[int, bytes]] = []
        self.globals = globals_bytes

    def poke(self, offset: int, value, size: int = 1) -> "Case":
        if isinstance(value, (bytes, bytearray)):
            data = bytes(value)
        else:
            data = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")
        for at in range(0, len(data), 63):
            chunk = data[at : at + 63]
            self.pokes.append((offset + at, chunk))
        return self

    def script(self) -> bytes:
        out = bytearray((OP_CASE, self.seed))
        for offset, data in self.pokes:
            assert 0 <= offset < 1024 and 0 < len(data) < 64, (offset, len(data))
            out += (offset | len(data) << 10).to_bytes(2, "little") + data
        out += b"\0\0" + self.globals
        return bytes(out)


def batches(cases: list[Case]) -> list[list[Case]]:
    out, current, size = [], [], 0
    for case in cases:
        length = len(case.script())
        if current and (size + length > SCRIPT_BUDGET or len(current) >= BATCH_MAX):
            out.append(current)
            current, size = [], 0
        current.append(case)
        size += length
    if current:
        out.append(current)
    return out


def script_text(batch: list[Case], dump: bool) -> str:
    data = b"".join(case.script() for case in batch)
    if dump:
        data += bytes((OP_DUMP,))
    lines = ["script:"]
    for at in range(0, len(data), 32):
        lines.append("    DEFB " + ", ".join(str(b) for b in data[at : at + 32]))
    return "\n".join(lines) + "\n    DEFB 0\n"


# --- Module surgery ----------------------------------------------------------


def function_bounds(module: str, name: str) -> tuple[int, int]:
    """The function's text: from its label to the next function or IGNORE."""
    start = module.index(f"\n{name}:\n") + 1
    ends = [
        module.find(marker, start + 1)
        for marker in ("\n;\t---------------------------------", "\n\tSECTION IGNORE")
    ]
    end = min(e for e in ends if e != -1)
    return start, end


def cover_module(module: str, name: str, first: int) -> tuple[str, list[int], int]:
    """Instrument the function: markers store SP into the fixed COVER table."""
    start, end = function_bounds(module, name)
    body, live, free = instrument(module[start:end], first)
    body = body.replace("(cover+", f"(0x{COVER:04x}+")
    return module[:start] + body + module[end:], live, free


def module_sizes(module: str, name: str, tmp: Path) -> tuple[int, int]:
    """(step code bytes, module code + rodata bytes) from the object."""
    asm = tmp / "size_probe.asm"
    asm.write_text(module, encoding="ascii")
    obj = tmp / "size_probe.o"
    run = subprocess.run(
        [required_tool("z80asm"), f"-o={obj}", str(asm)],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    nm = subprocess.run(
        [required_tool("z88dk-z80nm"), "-a", str(obj)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    sections = {m[0]: int(m[1]) for m in re.findall(r"Section (\w+): (\d+) bytes", nm)}
    code = {
        m[1]: int(m[0], 16)
        for m in re.findall(r"[LG] A \$([0-9A-F]+): (\w+) \(section code_compiler", nm)
    }
    start = code[name]
    after = [a for n, a in code.items() if n.startswith("_") and a > start]
    end = min(after) if after else sections["code_compiler"]
    total = sum(
        v
        for k, v in sections.items()
        if k in ("code_compiler", "rodata_compiler", "data_compiler")
    )
    return end - start, total


# --- Runs --------------------------------------------------------------------


def run_batches(
    tmp: Path,
    tag: str,
    module: str,
    text: str,
    public: tuple[str, ...],
    cases: list[Case],
    dump: bool,
) -> tuple[list[bytes], bytearray]:
    """Run every case; return per-case records and the OR of the cover dumps."""
    groups = batches(cases)
    extra = (helpers(),)
    entry = (re.search(r"^ENTRY EQU (\w+)$", text, re.MULTILINE).group(1),)

    def run(index: int) -> bytes:
        own = tmp / f"{tag}.{index}"
        own.mkdir()
        log = link_and_run(
            own,
            tag,
            module,
            text + script_text(groups[index], dump),
            public,
            entry,
            extra,
        )
        assert LOG_ADDR + len(log) <= COVER, "log reaches the cover table"
        return log

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        logs = list(pool.map(run, range(len(groups))))
    records, hit = [], bytearray(COVER_SIZE)
    for group, log in zip(groups, logs):
        body = log[: RECORD * len(group)]
        assert len(log) == RECORD * len(group) + (COVER_SIZE if dump else 0), (
            tag,
            len(log),
        )
        records += [body[i : i + RECORD] for i in range(0, len(body), RECORD)]
        if dump:
            for i, value in enumerate(log[len(body) :]):
                hit[i] |= value
    return records, hit


def compare(label: str, cases: list[Case], asm: list[bytes], ref: list[bytes]) -> None:
    for index, (case, a, c) in enumerate(zip(cases, asm, ref)):
        assert a[:-2] == c[:-2], (
            f"{label}: ASM and C differ in case {index} (seed {case.seed}, pokes "
            f"{[(o, d.hex()) for o, d in case.pokes]}, globals {case.globals.hex()})\n"
            f" asm {a.hex()}\n   c {c.hex()}"
        )


def depths(records: list[bytes]) -> tuple[int, int]:
    """(deepest callee entry, deepest byte touched) over the records."""
    return max(r[-2] for r in records), max(r[-1] or 256 for r in records)


def seen(hit: bytearray, index: int) -> bool:
    return hit[2 * index] != 0 or hit[2 * index + 1] != 0


def missed_lines(text: str, missed: list[int]) -> list[str]:
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines):
        match = re.search(rf"0x{COVER:04x}\+(\d+)", line)
        if match and int(match.group(1)) // 2 in missed:
            found.append(lines[i - 1].strip())
    return found


def check_target(
    label: str,
    source: Path,
    entry: str,
    guard: str,
    asm_marker: str,
    defines: tuple[str, ...],
    text: str,
    public: tuple[str, ...],
    cases: list[Case],
    mutants: tuple[tuple[str, str, str], ...] = (),
) -> dict:
    """Compile both builds, compare logs, check markers, depths and mutants."""
    with tempfile.TemporaryDirectory(prefix="c2asm_step_") as name:
        tmp = Path(name)
        modules = {}
        for kind, flags in (("asm", ()), ("c", (f"-D{guard}=0",))):
            modules[kind] = compile_module(source, tmp / f"{kind}.asm", defines + flags)
            assert f"defc _spectrum_study_ws\t=\t0x{WS:04x}" in modules[kind]
            assert (asm_marker in modules[kind]) == (kind == "asm"), (label, kind)
        sizes = {kind: module_sizes(modules[kind], entry, tmp) for kind in modules}
        records = {}
        for kind in modules:
            records[kind], _ = run_batches(
                tmp, kind, modules[kind], text, public, cases, False
            )
        compare(label, cases, records["asm"], records["c"])
        asm_cover, asm_live, free = cover_module(modules["asm"], entry, 0)
        c_cover, c_live, _ = cover_module(modules["c"], entry, free)
        hit = bytearray(COVER_SIZE)
        covered = {}
        for kind, cover in (("asm", asm_cover), ("c", c_cover)):
            covered[kind], part = run_batches(
                tmp, f"cover_{kind}", cover, text, public, cases, True
            )
            for i, value in enumerate(part):
                hit[i] |= value
        compare(label + " cover", cases, covered["asm"], covered["c"])
        for kind, live, cover in (("ASM", asm_live, asm_cover), ("C", c_live, c_cover)):
            missed = [i for i in live if not seen(hit, i)]
            assert not missed, (
                label,
                f"{kind} markers missed",
                missed_lines(cover, missed),
            )
        killed = []
        for name_, pattern, replacement in mutants:
            assert modules["asm"].count(pattern) >= 1, (label, name_, "pattern missing")
            broken = modules["asm"].replace(pattern, replacement, 1)
            got, _ = run_batches(
                tmp, f"mutant_{len(killed)}", broken, text, public, cases, False
            )
            assert any(a[:-2] != c[:-2] for a, c in zip(got, records["c"])), (
                label,
                f"mutant {name_} survived",
            )
            killed.append(name_)
    asm_depth, c_depth = depths(records["asm"]), depths(records["c"])
    assert asm_depth[0] <= c_depth[0] and asm_depth[1] <= c_depth[1], (
        label,
        "ASM stack deeper",
        asm_depth,
        c_depth,
    )
    assert sizes["asm"][0] < sizes["c"][0], (label, "ASM step not smaller", sizes)
    return {
        "cases": len(cases),
        "markers": (len(asm_live), len(c_live)),
        "depth": (asm_depth, c_depth),
        "sizes": sizes,
        "mutants": len(killed),
    }


def report(name: str, label: str, result: dict) -> None:
    (asm_fn, asm_mod), (c_fn, c_mod) = result["sizes"]["asm"], result["sizes"]["c"]
    (asm_entry, asm_touch), (c_entry, c_touch) = result["depth"]
    print(
        f"{name} ASM vector passed: {label} ({result['cases']} cases; "
        f"step C {c_fn} B -> ASM {asm_fn} B, module C {c_mod} B -> ASM {asm_mod} B; "
        f"{result['markers'][0]} ASM and {result['markers'][1]} C markers reached; "
        f"stack at callee entry C {c_entry} / ASM {asm_entry} B, touched "
        f"C {c_touch} / ASM {asm_touch} B; {result['mutants']} mutants killed)"
    )


# --- review_step_ovl cases ---------------------------------------------------

SOURCE = ROOT / "src/spectrum/overlay/review_ovl.c"
ENTRY = "_review_step_ovl"
KEYS_SIZE = 8

STUBS = r"""
; crc16(crc, data, len): caller pops. Fold the arguments and the two bytes
; at data, then return the scripted CRC.
_netchesszx_crc16_ccitt:
    ld a, 0x11
    call stub_enter
    ld hl, 4
    add hl, sp
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld a, (hl)
    call hash_a
    inc hl
    ld a, (hl)
    call hash_a
    ld b, 6
    call hash_args
    ld hl, (crc_ret)
    jp keep_hl
"""
GLOBALS = """\
_netchesszx_review_flags: DEFB 0
crc_ret: DEFW 0
keys: DEFS 8
"""
GLOBALS_SIZE = 1 + 2 + KEYS_SIZE


def make_case(
    rng: random.Random, flags: int = 0, crc_ret: int | None = None, keys: bytes = b""
) -> Case:
    crc = rng.randrange(0x10000) if crc_ret is None else crc_ret
    data = bytes((flags,)) + crc.to_bytes(2, "little") + keys.ljust(KEYS_SIZE, b"\0")
    return Case(rng.randrange(256), data)


def step(rng: random.Random, phase: int, result: int = 1, owner: int = 2, **kw) -> Case:
    case = make_case(
        rng, kw.pop("flags", 0), kw.pop("crc_ret", None), kw.pop("keys", b"")
    )
    case.poke(OWNER, owner).poke(PHASE, phase).poke(RESULT, result)
    return case


def stj_header(
    version: int,
    flags: int,
    size: int | None = None,
    count: int = 3,
    zero: int = 0,
    crc: int = 0x4242,
    expected: int = 0x1357,
) -> bytes:
    magic = b"STJ2\x02" if version == 2 else b"STJ1\x01"
    size = (108 if version == 2 else 76) if size is None else size
    head = bytearray(magic + bytes((flags,)))
    head += size.to_bytes(2, "little") + count.to_bytes(2, "little")
    head += expected.to_bytes(2, "little") + zero.to_bytes(2, "little")
    head += crc.to_bytes(2, "little")
    head += bytes((0x41 + i % 26 for i in range(92)))
    return bytes(head[:108])


def phase0_cases(rng: random.Random) -> list[Case]:
    out = []
    paths = [
        b"/SYS/CONFIG/GAME.STJ\0",
        b".STJ\0",
        b"STJ\0",
        b"\0",
        b"A.STJ\0",
        b"/SYS/CONFIG/GAME.stj\0",
        b"GAME.STJX\0",
        b"GAME.STK\0",
        b"GAME.PGN\0",
        b"X.STJ\0",
        b"ab\0",
        b"abc\0",
        b"abcd\0",
        b"\x00.STJ\0",
    ]
    for path in paths:
        for flags in (0, 0x10, 0x20, 0x30, 0xFF):
            out.append(step(rng, 0, rng.choice((0, 1)), flags=flags).poke(PATH, path))
    # No NUL in path: strlen runs into io, as the C reads it.
    long_path = b"Z" * 43 + b"QQQQQQ.STJ\0"
    out.append(step(rng, 0).poke(PATH, long_path))
    out.append(step(rng, 0).poke(PATH, b"Z" * 43 + b"QQ.STX\0"))
    out.append(step(rng, 0).poke(PATH, b"Z" * 43 + b"\0"))
    return out


def phase1_cases(rng: random.Random) -> list[Case]:
    out = []
    for result in (0, 1, 2, 0x80):
        for io_len in (0, 59, 60, 61, 75, 76, 77, 107, 108, 109, 255):
            out.append(step(rng, 1, result).poke(IO_LEN, io_len))
    variants = []
    for version in (1, 2):
        for flags in (0, 1, 2, 3, 0x80):
            variants.append(dict(version=version, flags=flags))
    variants += [
        dict(version=2, flags=1, size=76),
        dict(version=1, flags=1, size=108),
        dict(version=2, flags=1, zero=1),
        dict(version=2, flags=1, zero=0x100),
        dict(version=2, flags=1, count=32767),
        dict(version=2, flags=1, count=32768),
        dict(version=1, flags=0, count=0xFFFF),
        dict(version=2, flags=1, size=0x16C),
    ]
    for variant in variants:
        head = stj_header(**variant)
        crc = int.from_bytes(head[14:16], "little")
        for io_len in (76, 107, 108, 120):
            for good_crc in (True, False):
                case = step(rng, 1, crc_ret=crc if good_crc else crc ^ 1)
                case.poke(IO_LEN, io_len).poke(IO, head)
                out.append(case)
    for magic in (b"STJ2\x01", b"STJ1\x02", b"STJ3\x02", b"stj2\x02", b"STJ2\x02"):
        head = bytearray(stj_header(2, 1))
        head[:5] = magic
        out.append(step(rng, 1, crc_ret=0x4242).poke(IO_LEN, 108).poke(IO, bytes(head)))
    return out


def phase4_cases(rng: random.Random, note_low: int) -> list[Case]:
    out = []

    def p4(**kw) -> Case:
        case = step(rng, 4, rng.choice((0, 1)), crc_ret=kw.pop("crc_ret", None))
        pos = kw.pop("pos", 0)
        case.poke(INPUT_POS, pos).poke(INPUT_LEN, kw.pop("length", pos + 2))
        for name, offset, size in (
            ("eof", EOF, 1),
            ("seen", SEEN, 2),
            ("count", COUNT, 2),
            ("note_low", note_low, 2),
            ("crc", CRC, 2),
            ("expected", EXPECTED, 2),
            ("error", ERROR, 1),
            ("depth", DEPTH, 2),
            ("ply", PLY, 2),
            ("source", SOURCE_OFFSET, 4),
        ):
            if name in kw:
                case.poke(offset, kw.pop(name), size)
        if "record" in kw:
            case.poke(INPUT + pos, kw.pop("record"), 2)
        assert not kw, kw
        return case

    # Empty buffer: the next 64-byte block, its offset in 32 bits.
    for source in (0, 108, 0xFFFE, 0x1FFFF, 0xFFFFFFF0, 0x12345678):
        for seen_ in (0, 1, 7, 0x7FFF, 0x8000, 0xFFFF):
            out.append(
                p4(pos=9, length=9, eof=0, seen=seen_, count=seen_ ^ 1, source=source)
            )
    # End of records: remaining bytes, notes, CRC, sentinel and ply checks.
    for left in (0, 1, 2):
        for eof in (0, 1):
            if not left and not eof:
                continue
            for nl in (0, 1, 0x100):
                for crc_ok in (True, False):
                    for error in (5, 0, 2):
                        for ply_ok in (True, False):
                            depth = rng.randrange(0x10000)
                            out.append(
                                p4(
                                    pos=200,
                                    length=200 + left,
                                    eof=eof,
                                    seen=40,
                                    count=40,
                                    note_low=nl,
                                    crc=0x1111,
                                    expected=0x1111 if crc_ok else 0x1112,
                                    error=error,
                                    depth=depth,
                                    ply=depth if ply_ok else depth ^ 0x100,
                                )
                            )
    # One record: progress every eighth, short tails, notes and moves.
    records = [
        0x0000,
        0x0C34,
        0x1C34,
        0x4FFF,
        0x5000,
        0x6123,
        0x7FFF,
        0x8000,
        0x8100,
        0x8101,
        0xA020,
        0xA07E,
        0xA07F,
        0xA01F,
        0x9F41,
        0xFE41,
        0xFF41,
        0xBF7E,
        0xC000,
        0x7F7F,
        0x2020,
        0x00FF,
    ]
    for record in records:
        for nl in (0, 1, 0x8000):
            for error in (0, 5):
                for seen_ in (8, 9):
                    pos = rng.choice((0, 2, 62, 250))
                    out.append(
                        p4(
                            pos=pos,
                            length=pos + 2 + 2 * rng.randrange(3),
                            eof=rng.choice((0, 1)),
                            seen=seen_,
                            count=1000,
                            note_low=nl,
                            error=error,
                            record=record,
                        )
                    )
    for left in (1, 0):
        for eof in (1, 0) if left else (1,):
            for seen_ in (0, 3, 16):
                out.append(
                    p4(pos=30, length=30 + left, eof=eof, seen=seen_, count=seen_ + 5)
                )
    # input_pos near the end: the record address crosses a page.
    for pos in (244, 252, 253, 254):
        out.append(
            p4(
                pos=pos,
                length=(pos + 2) & 0xFF,
                eof=0,
                seen=3,
                count=9,
                note_low=0,
                error=0,
                record=0x0C34,
            )
        )
    return out


def cases_for(label: str, defines: tuple[str, ...]) -> list[Case]:
    rng = random.Random(f"review-step-{label}")
    note_low = late_offsets(defines)["note_low"]
    out = phase0_cases(rng) + phase1_cases(rng) + phase4_cases(rng, note_low)
    for phase in range(0, 16):
        for result in (0, 1, 0xFF):
            for error in (0, 2, 5):
                out.append(step(rng, phase, result).poke(ERROR, error))
    for phase in (0x80, 0xFF, 0x10, 0x11):
        out.append(step(rng, phase, 1))
    for owner in (0, 1, 2, 3, 0xFF):
        for phase in (0, 4, 13):
            out.append(
                step(rng, phase, owner=owner, keys=b"\x1b").poke(PATH, b"X.STJ\0")
            )
    goto_keys = (b"\x1b", b"1\0\r", b"2\0\r", b"9\x0d", b"\x90", b"5\0\x08\0\r")
    for keys in goto_keys:
        for total, cursor in ((0, 0), (6, 3), (40, 7), (40, 40)):
            case = step(rng, rng.randrange(16), owner=1, keys=keys)
            out.append(
                case.poke(TOTAL, total, 2).poke(CURSOR, cursor, 2).poke(KEY_HELD, 13)
            )
    for io_len in (0, 14, 15, 16, 255):
        for result in (0, 1):
            out.append(step(rng, 9, result).poke(IO_LEN, io_len))
    for io_len in (0, 1, 63, 64, 65, 255):
        out.append(step(rng, 14, 1).poke(IO_LEN, io_len))
    final = bytes(rng.randrange(256) for _ in range(67))
    for diff in (None, 0, 33, 66):
        io = bytearray(final)
        if diff is not None:
            io[diff] ^= 0x40
        for result in (0, 1):
            out.append(step(rng, 12, result).poke(0, final).poke(IO, bytes(io)))
    for phase in (7, 8, 10):
        for depth in (0, 1, 0xFF, 0x100, 0xFFFF):
            out.append(
                step(rng, phase, 1).poke(DEPTH, depth, 2).poke(SEEN, depth ^ 0xFF, 2)
            )
    for _ in range(300):
        phase = rng.choice(
            (0, 1, 2, 3, 4, 4, 4, 6, 7, 8, 9, 10, 12, 13, 14, 5, 11, 0x20)
        )
        case = step(
            rng, phase, rng.choice((0, 1, 1, 7)), owner=rng.choice((2, 2, 2, 0, 3))
        )
        case.poke(ERROR, rng.choice((0, 0, 5, 2, 1)))
        case.poke(EOF, rng.choice((0, 1)))
        pos = rng.randrange(256)
        case.poke(INPUT_POS, pos).poke(
            INPUT_LEN, (pos + rng.choice((0, 1, 2, 4, 64))) & 0xFF
        )
        case.poke(note_low, rng.choice((0, 0, 1, 2)), 2)
        if rng.random() < 0.5:
            case.poke(COUNT, rng.randrange(20), 2)
            case.poke(SEEN, rng.randrange(20), 2)
        out.append(case)
    return out


# Each replaces the first match in the ASM module; every one must diverge.
MUTANTS: tuple[tuple[str, str, str], ...] = (
    ("goto owner", "\tdec\ta\n\tjp\tz,_goto_prompt", "\tsub\t2\n\tjp\tz,_goto_prompt"),
    ("phase bound", "\tcp\t15\n\tjp\tnc,rs_fail3", "\tcp\t14\n\tjp\tnc,rs_fail3"),
    ("zero-result codes", "\tDEFB\t0, 1, 2, 1, 0, 3", "\tDEFB\t0, 1, 1, 1, 0, 3"),
    ("handler table", "\tDEFW\trs_p8, rs_p9, rs_p10", "\tDEFW\trs_p10, rs_p9, rs_p8"),
    ("progress cadence", "\tand\t7\n\tjr\tnz,rs_quiet", "\tand\t3\n\tjr\tnz,rs_quiet"),
    ("eof phase", "\tld\ta,11\n", "\tld\ta,12\n"),
    (
        "crc expected",
        "\tld\tde,(_spectrum_study_ws + 190)",
        "\tld\tde,(_spectrum_study_ws + 188)",
    ),
    ("legacy error", "\tld\thl,0x0501", "\tld\thl,0x0401"),
    ("note text low", "\tsub\t0x20\n\tcp\t0x5f", "\tsub\t0x21\n\tcp\t0x5f"),
    ("promotion bound", "\tcp\t0x50", "\tcp\t0x60"),
    ("record advance", "\tinc\t(hl)\n\tinc\t(hl)", "\tinc\t(hl)\n\tnop"),
    ("short block eof", "\tcp\t64\n", "\tcp\t63\n"),
    ("snapshot length", "\tld\tb,67", "\tld\tb,66"),
    (
        "read offset",
        "\tadd\thl,hl\n\tld\tde,(_spectrum_study_ws + 176)",
        "\tnop\n\tld\tde,(_spectrum_study_ws + 176)",
    ),
    ("stj name", '\tDEFM\t".STJ"', '\tDEFM\t".STK"'),
    (
        "record word",
        "\tpop\thl\n\tld\te,(hl)\n\tinc\thl\n\tld\td,(hl)",
        "\tpop\thl\n\tinc\thl\n\tld\te,(hl)\n\tld\td,(hl)",
    ),
)


def main() -> None:
    for label, defines, _board_3d, _hz60 in TARGETS:
        result = check_target(
            label,
            SOURCE,
            ENTRY,
            "REVIEW_STEP_ASM",
            "rs_dispatch",
            defines,
            harness(ENTRY, STUBS, GLOBALS, GLOBALS_SIZE, KEYS_SIZE),
            (),
            cases_for(label, defines),
            MUTANTS if label == "Classic" else (),
        )
        report("REVIEW step", label, result)


if __name__ == "__main__":
    main()
