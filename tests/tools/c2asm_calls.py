#!/usr/bin/env python3
"""Call-log equivalence for resident functions that mostly call others.

A vector compiles the hand-written functions and their C reference, runs the
same cases on both and compares the logs: each case calls one function with
seeded arguments and variables, every external call is a stub that logs its
arguments and the watched variables and then returns the scripted value and
writes the scripted bytes, and the case ends with the returned value and the
watched variables. SP, IX and IY are checked after every case. Seeded mutants
of the ASM must fail.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from c2asm_vectors import (
    ALL_TARGETS,
    LOG_ADDR,
    SPXN_DIR,
    SPXN_TARGETS,
    TARGETS,
    Vector,
    compile_functions,
    link_and_run,
)
from asm_harness import ROOT, required_tool, sdcc_ix_helpers

STACK_BYTES = 8
CASE_MARK = 0xC5


@dataclass(frozen=True)
class Stub:
    """args: registers to log, in order, out of "LHED". stack: argument bytes
    to log. callee: argument bytes the stub pops. body: raw ASM run after the
    log, before the scripted writes."""

    name: str
    args: str = ""
    stack: int = 0
    callee: int = 0
    body: str = ""


@dataclass
class Case:
    """init and the calls' writes map an address expression to bytes. ret is
    the number of returned bytes to compare; callee, the argument bytes the
    function itself pops."""

    function: str
    hl: int | str = 0
    stack: bytes = b""
    init: dict[str, bytes] = field(default_factory=dict)
    calls: list[tuple[int, dict[str, bytes]]] = field(default_factory=list)
    ret: int = 1
    callee: int = 0


HARNESS = """
SECTION code_user
test_start:
    ld hl,{log}
    ld (log_ptr),hl
    ld hl,cases
    ld (script_ptr),hl
next_case:
    ld sp,0xff00
    ld a,{mark}
    call log_a
    call fill_watched
    call apply_writes
    ld hl,(script_ptr)
    ld de,current
    ld bc,6
    ldir
    ex de,hl
    ld hl,-{stack_bytes}
    add hl,sp
    ld sp,hl
    ex de,hl
    ld bc,{stack_bytes}
    ldir
    ld (script_ptr),hl
    ld (saved_sp),sp
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,case_done
    push hl
    ld hl,(current)
    push hl
    ld hl,(current+2)
    ld bc,0xb1c1
    ld de,0xd1e1
    ld a,0xa1
    ret
case_done:
    ld (a_hl),hl
    ld hl,(current+4)
    ld h,0
    ld de,(saved_sp)
    add hl,de
    or a
    sbc hl,sp
    ld a,0xe1
    jp nz,fail
    push ix
    pop hl
    ld bc,0x1234
    or a
    sbc hl,bc
    ld a,0xe2
    jp nz,fail
    push iy
    pop hl
    ld bc,0x5c3a
    or a
    sbc hl,bc
    ld a,0xe3
    jp nz,fail
    ld a,(current+5)
    or a
    jr z,returned
    ld b,a
    ld hl,a_hl
    call log_block
returned:
    call log_watched
    ; Skip the calls the function did not make.
    ld hl,(script_ptr)
skip_calls:
    ld a,(hl)
    inc hl
    or a
    jr z,case_end
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    or a
    jr z,skip_calls
    ld b,a
skip_writes:
    inc hl
    inc hl
    inc hl
    djnz skip_writes
    jr skip_calls
case_end:
    ld (script_ptr),hl
    ld de,cases_end
    or a
    sbc hl,de
    jp nz,next_case
    xor a
fail:
    ld (test_result),a
test_done:
    jp test_done

log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    ld a,h
    cp 0xfc
    ld a,0xe4
    jp nc,fail
    pop hl
    ret
log_block:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_block
    ret
fill_watched:
{fill}
    ret
fill_block:
    ld (hl),0xee
    inc hl
    djnz fill_block
    ret
log_watched:
{watch}
    ret
; The script at (script_ptr): count, then address and byte of each write.
apply_writes:
    ld hl,(script_ptr)
    ld b,(hl)
    inc hl
    inc b
apply_next:
    dec b
    jr z,apply_done
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld (de),a
    jr apply_next
apply_done:
    ld (script_ptr),hl
    ret
; Consumes one scripted call: returned word and writes. Past the end: zero.
script_call:
    ld hl,0
    ld (r_hl),hl
    ld hl,(script_ptr)
    ld a,(hl)
    or a
    ret z
    inc hl
    ld de,r_hl
    ldi
    ldi
    ld (script_ptr),hl
    jr apply_writes
leave:
    ld bc,0xbeef
    ld de,0xdead
    ld hl,(r_hl)
    ld a,0xcc
    or a
    ret

{stubs}
{extra}
test_result: DEFB 255
log_ptr: DEFW 0
script_ptr: DEFW 0
saved_sp: DEFW 0
a_hl: DEFW 0
a_de: DEFW 0
r_hl: DEFW 0
t_hl: DEFW 0
current: DEFS 6
cases:
{cases}
cases_end:
"""


def stub_text(number: int, stub: Stub) -> str:
    out = [f"_{stub.name}:", "    ld (a_hl),hl", "    ld (a_de),de"]
    out += [f"    ld a,{number}", "    call log_a"]
    cells = {"L": "a_hl", "H": "a_hl+1", "E": "a_de", "D": "a_de+1"}
    for register in stub.args:
        out += [f"    ld a,({cells[register]})", "    call log_a"]
    if stub.stack:
        out += ["    ld hl,2", "    add hl,sp", f"    ld b,{stub.stack}"]
        out += ["    call log_block"]
    out += ["    call log_watched", stub.body, "    call script_call"]
    if stub.callee:
        out += ["    pop hl", "    ld (t_hl),hl", f"    ld hl,{stub.callee}"]
        out += ["    add hl,sp", "    ld sp,hl", "    ld hl,(t_hl)", "    push hl"]
    return "\n".join([*out, "    jp leave"])


def writes_text(writes: dict[str, bytes]) -> str:
    cells = [(f"{a}+{i}", v) for a, data in writes.items() for i, v in enumerate(data)]
    assert len(cells) < 256
    lines = [f"    DEFB {len(cells)}"]
    return "\n".join(lines + [f"    DEFW {a}\n    DEFB {v}" for a, v in cells])


def case_text(case: Case) -> str:
    stack = case.stack.ljust(STACK_BYTES, b"\x5a")
    assert len(stack) == STACK_BYTES
    lines = [
        writes_text(case.init),
        f"    DEFW _{case.function}, {case.hl}",
        f"    DEFB {case.callee}, {case.ret}, " + ",".join(map(str, stack)),
    ]
    for returned, writes in case.calls:
        lines += [f"    DEFB 1\n    DEFW {returned}", writes_text(writes)]
    return "\n".join([*lines, "    DEFB 0"])


def sized(watch: list[tuple[str, int]], routine: str) -> str:
    return "\n".join(
        f"    ld hl,{address}\n    ld b,{size}\n    call {routine}"
        for address, size in watch
    )


def check(
    name: str,
    source: str,
    asm_functions: tuple[str, ...],
    c_functions: tuple[str, ...],
    reference: str,
    stubs,
    watch,
    cases,
    mutants: tuple[tuple[str, str], ...],
    extra: str = "",
    defines: tuple[str, ...] = (),
    batch: int = 40,
    prepare_asm=None,
) -> None:
    """reference: the -D that selects the C. stubs, watch and cases take the
    target label; watch lists (address expression, bytes). extra: harness ASM
    with the variables' storage. defines: more compiler flags. prepare_asm
    combines the resident ASM with any code exercised before it."""
    targets = list(TARGETS)
    if SPXN_DIR.is_dir():
        targets += SPXN_TARGETS
    caught = total = 0
    sizes = []
    with tempfile.TemporaryDirectory(prefix=f"c2asm_{name}_") as directory:
        tmp = Path(directory)
        for label, _, selected in targets:
            flags = (*selected, *defines)
            listed = cases(label)
            functions = tuple(dict.fromkeys(c.function for c in listed))
            chosen = stubs(label)
            modules = {
                "asm": compile_functions(source, asm_functions, flags, tmp),
                "c": compile_functions(source, c_functions, (*flags, reference), tmp),
            }
            assert modules["asm"] != modules["c"], "the reference define does nothing"
            if prepare_asm:
                modules["asm"] = prepare_asm(label, modules["asm"], tmp)
            watched = watch(label)
            symbols = {re.match(r"\w+", address)[0] for address, _ in watched}
            externs = {f"_{s.name}" for s in chosen} | {
                s for s in symbols if s.startswith("_")
            }
            externs |= set(re.findall(r"^(_\w+):", extra, re.M)) | {
                "___sdcc_enter_ix",
                "____sdcc_4_push_hlix",
                "_spectrum_append_text",  # asm/spectrum/text.asm, always linked
                "_spectrum_append_u16",
            }

            def run(stem: str, module: str, part: list[Case]) -> bytes:
                defined = set(re.findall(r"^(_\w+):", module, re.M))
                module = (
                    "".join(f"EXTERN {e}\n" for e in sorted(externs - defined)) + module
                )
                harness = HARNESS.format(
                    log=LOG_ADDR,
                    mark=CASE_MARK,
                    stack_bytes=STACK_BYTES,
                    fill=sized(watched, "fill_block"),
                    watch=sized(watched, "log_block"),
                    stubs="\n".join(stub_text(i + 1, s) for i, s in enumerate(chosen)),
                    extra=extra,
                    cases="\n".join(map(case_text, part)),
                )
                public = set(re.findall(r"^\s*PUBLIC\s+(_\w+)", module, re.M))
                imports = tuple(f"_{f}" for f in functions)
                return link_and_run(
                    tmp,
                    f"{label}_{stem}",
                    module,
                    harness,
                    tuple(i for i in imports if i not in public),
                    imports=imports,
                )

            parts = [listed[i : i + batch] for i in range(0, len(listed), batch)]
            wanted = []
            for number, part in enumerate(parts):
                want = run("c", modules["c"], part)
                got = run("asm", modules["asm"], part)
                if got != want:
                    at = next(
                        (i for i, (a, b) in enumerate(zip(got, want)) if a != b),
                        min(len(got), len(want)),
                    )
                    raise AssertionError(
                        (label, "batch", number, "byte", at,
                         "ASM", got[max(0, at - 40) : at + 24].hex(" "),
                         "C", want[max(0, at - 40) : at + 24].hex(" "))
                    )
                wanted.append(want)
            total += len(listed)
            sizes.append(f"{label} {len(listed)} cases")
            if label != os.environ.get("C2ASM_MUTANTS_ON", "Classic"):
                continue
            for number, (pattern, repl) in enumerate(mutants):
                mutated, count = re.subn(pattern, repl, modules["asm"], count=1)
                assert count == 1, ("mutant pattern missing", pattern)
                for part, want in zip(parts, wanted):
                    try:
                        survived = run(f"mutant{number}", mutated, part) == want
                    except AssertionError as error:
                        assert "undefined symbol" not in str(error), pattern
                        survived = False
                    if not survived:
                        break
                assert not survived, f"mutant {pattern!r} survived"
                caught += 1
    print(f"[OK] {name}: ASM = C, {', '.join(sizes)}, {caught} mutants caught")


# --- Builds, runs, markers and timing of a Vector ------------------------------

SOURCE = "src/spectrum/app/app.c"
# Production app.c defines outside c2asm_vectors.RESIDENT_FLAGS.
APP_DEFINES = (
    "-DNETCHESSZX_PORT=5000",
    "-DNETCHESSZX_MQTT_HOST_TOKEN=broker.hivemq.com",
    "-DNETCHESSZX_MQTT_PORT=1883",
    "-DNETCHESSZX_MQTT_CODE_TOKEN=NC0000",
)
COVER_SIZE = 1024


def lowram(name: str) -> int:
    text = (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8")
    return int(
        re.search(rf"^#define {name} (0x[0-9a-fA-F]+)\s*$", text, re.M).group(1), 16
    )


def helpers() -> str:
    """The ix frame helpers SDCC code calls."""
    text = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    parts = [
        text[
            text.index("_netchesszx_asm_ld_hl_ix4:") : text.index(
                "; Fixed RESTORE RS state kernel."
            )
        ]
    ]
    parts.extend(
        path.read_text(encoding="ascii")
        for path in sdcc_ix_helpers(required_tool("z80asm"))
    )
    return "\n".join(parts)


def names_for(defines: tuple[str, ...]) -> list[str]:
    """Compiler flags as the assembler's define names."""
    return [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]


def offsets(variables) -> dict[str, int]:
    """The offset of each (label, size) laid out in order."""
    out, at = {}, 0
    for label, size in variables:
        out[label] = at
        at += size
    return out


def compile_variants(compile_variant, targets, root: Path, workers: int) -> dict:
    """compile_variant(defines, native, folder) of each (label, defines) for the
    ASM (1) and the C (0), keyed (label, native). app.c takes minutes per
    compile, so they run together."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {
            (label, native): pool.submit(
                compile_variant, defines, native, root / f"{index}-{native}"
            )
            for index, (label, defines) in enumerate(targets)
            for native in (1, 0)
        }
        return {key: job.result() for key, job in jobs.items()}


def run_mutants(run_mutant, jobs) -> list[tuple[str, str, bool]]:
    """run_mutant(job) gives (target, description, caught); all must be caught."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(run_mutant, jobs))
    survivors = [(label, what) for label, what, caught in outcomes if not caught]
    assert not survivors, ("mutants survived", survivors)
    return outcomes


def run_cases(label, vector: Vector, inputs, batch: int, strict=True):
    """Run every (name, record) case of a pair harness and return the RAM of
    each batch. On a mismatch raise (strict) or return its kind."""
    rams = []
    for start in range(0, len(inputs), batch):
        part = inputs[start : start + batch]

        def seed(patch) -> None:
            patch("case_count", bytes((len(part),)))
            patch("script", b"".join(record for _, record in part))

        try:
            ram = vector.run(seed, counter=400_000_000)
        except AssertionError:
            if strict:
                raise
            return "runaway"  # or a failed harness check: the mutant differs
        index = ram.byte("case_index")
        if ram.byte("mismatch"):
            kind = {1: "log", 2: "abi", 3: "stack"}[ram.byte("mismatch")]
            if not strict:
                return kind
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            raise AssertionError(
                (
                    label,
                    part[index][0],
                    kind,
                    part[index][1].hex(),
                    ram.data("log_ref", ref_len).hex(),
                    ram.data("log_asm", asm_len).hex(),
                )
            )
        assert index == len(part), (label, start, index)
        rams.append(ram)
    return rams


def deepest(rams, table: str, size: int) -> bytearray:
    """The largest value of each byte of a table over the batches."""
    return bytearray(map(max, *(ram.data(table, size) for ram in rams), bytes(size)))


CONDITIONAL = re.compile(
    r"^\s*(jr|jp|call|ret)\s+(z|nz|c|nc|po|pe|p|m)\b", re.IGNORECASE
)
LABEL = re.compile(r"^(\w+):\s*$")


def instrument(body: str, first: int) -> tuple[str, list[int], int]:
    """A marker after each code label and each conditional branch; every jr
    becomes jp so the markers fit. A marker stores SP (never zero here) and
    keeps every register and flag. Returns the text, the markers outside a
    false IF/ELSE arm and the next free marker."""
    out, live, active = [], [], [True]
    index = first
    lines = body.split("\n")

    def mark() -> None:
        nonlocal index
        out.append(f"    ld (cover+{2 * index}),sp")
        if all(active):
            live.append(index)
        index += 1

    for at, line in enumerate(lines):
        stripped = line.strip()
        word = stripped.split()[0].upper() if stripped else ""
        if word == "IF":
            active.append(stripped.split(None, 1)[1].strip() not in ("0", "0x00"))
        elif word == "ELSE":
            active[-1] = not active[-1]
        elif word == "ENDIF":
            active.pop()
        line = re.sub(r"^(\s*)jr(\s)", r"\1jp\2", line, flags=re.IGNORECASE)
        out.append(line)
        if LABEL.match(stripped):
            following = next(
                (x.strip().split()[0].upper() for x in lines[at + 1 :] if x.strip()), ""
            )
            if following not in ("DEFM", "DEFB", "DEFS", "DEFW", "SECTION"):
                mark()
        elif CONDITIONAL.match(stripped):
            mark()
    assert 2 * index <= COVER_SIZE
    return "\n".join(out), live, index


def resolve_if(text: str) -> str:
    """Keep the live arm of each IF 0/1 ... ELSE ... ENDIF."""
    out, stack = [], [(True, True)]
    for line in text.split("\n"):
        word = line.strip().split()[0].upper() if line.strip() else ""
        if word == "IF":
            cond = line.split(None, 1)[1].strip() not in ("0", "0x00")
            stack.append((stack[-1][0] and stack[-1][1], cond))
        elif word == "ELSE":
            stack[-1] = (stack[-1][0], not stack[-1][1])
        elif word == "ENDIF":
            stack.pop()
        elif stack[-1][0] and stack[-1][1]:
            out.append(line)
    assert len(stack) == 1, "unbalanced IF"
    return "\n".join(out)


def cover_hits(rams) -> bytearray:
    """The marker table of every batch, merged."""
    hit = bytearray(COVER_SIZE)
    for ram in rams:
        for i, value in enumerate(ram.data("cover", COVER_SIZE)):
            hit[i] |= value
    return hit


def seen(hit: bytearray, index: int) -> bool:
    return hit[2 * index] != 0 or hit[2 * index + 1] != 0


def marker_lines(text: str, missed: list[int]) -> list[str]:
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines):
        match = re.search(r"cover\+(\d+)", line)
        if match and int(match.group(1)) // 2 in missed:
            found.append(lines[i - 1].strip())
    return found


def marker_names(text: str, markers: list[int]) -> dict[int, str]:
    """Name each marker after the label it follows or the branch it ends."""
    names, label, lines = {}, "entry", text.split("\n")
    for at, line in enumerate(lines):
        match = re.match(r"^(\w+):", line.strip())
        if match:
            label = match.group(1)
        found = re.search(r"cover\+(\d+)", line)
        if found and int(found.group(1)) // 2 in markers:
            names[int(found.group(1)) // 2] = f"{label}: {lines[at - 1].strip()}"
    return names


def check_covered(label, what: str, hit: bytearray, text: str, live: list[int]) -> None:
    """Every live marker of an instrumented text must have been reached."""
    missed = [i for i in live if not seen(hit, i)]
    names = marker_names(text, missed)
    assert not missed, (label, f"{what} markers missed", [names[i] for i in missed])


def measure_ticks(
    vector: Vector, image: bytes, entry: str, counter: int = 1_000_000
) -> tuple[int, bytes]:
    """T-states from measure_call to measure_done after a start at entry, and
    the final RAM."""
    binary = vector.binary.with_name(vector.binary.stem + "_ticks.bin")
    binary.write_bytes(image)
    ram = binary.with_suffix(".ram")
    run = subprocess.run(
        [
            required_tool("z88dk-ticks"),
            "-mz80",
            "-l",
            "0x8000",
            "-pc",
            f"{vector.address(entry):04x}",
            "-start",
            f"{vector.address('measure_call'):04x}",
            "-end",
            f"{vector.address('measure_done'):04x}",
            "-counter",
            str(counter),
            "-output",
            str(ram),
            str(binary),
        ],
        cwd=binary.parent,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    match = re.search(r"(?:Ticks:\s*)?(\d+)\s*$", run.stdout + run.stderr)
    assert match is not None, f"missing T-state count: {run.stdout}{run.stderr}"
    return int(match.group(1)), ram.read_bytes()


# --- Pair harness --------------------------------------------------------------
#
# One image holds the C reference and the ASM. Each case record is copied to
# the variables before either runs, the stubs log to log_ref or log_asm, and
# the two logs are compared in Z80. case_index and mismatch (1 log, 2 ABI,
# 3 stack) tell run_cases() where it stopped. The blocks below are the parts
# every such harness shares.

STACK_LOW = 0xFE00
LI_ADDR = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR")

PAIR_START = """
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (case_ptr),hl
    xor a
    ld (case_index),a
    ld (mismatch),a
next_case:
"""
# After the ASM run was started: HL = its entry.
PAIR_ASM_RUN = """
    call run_case
    ld hl,(log_ptr)
    ld (log_asm_end),hl
    ld a,(abi_bad)
    or a
    jr nz,case_abi
"""
COMPARE_LOGS = """
    ld hl,(log_ref_end)
    ld de,log_ref
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ld hl,(log_asm_end)
    ld de,log_asm
    or a
    sbc hl,de
    or a
    sbc hl,bc
    jr nz,case_bad
    ld hl,log_ref
    ld de,log_asm
compare_loop:
    ld a,(de)
    cp (hl)
    jr nz,case_bad
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,compare_loop
"""
# run_case takes an entry table; the ASM may not reach a deeper stack overall.
RUN_TABLES = f"""
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,ref_entries
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,(run_low)
    ld (ref_low),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld hl,asm_entries
{PAIR_ASM_RUN}
    ld hl,(run_low)
    ld de,(ref_low)
    or a
    sbc hl,de
    jr c,case_deeper
{COMPARE_LOGS}
"""
# The same, and no deeper at each logged call (STUB_DEPTH).
RUN_TABLES_DEPTH = f"""
    ld hl,log_ref
    ld (log_ptr),hl
    ld hl,depth_ref
    ld (depth_ptr),hl
    ld hl,ref_entries
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,(run_low)
    ld (ref_low),hl
    ld hl,log_asm
    ld (log_ptr),hl
    ld hl,depth_asm
    ld (depth_ptr),hl
    ld hl,asm_entries
{PAIR_ASM_RUN}
    ld hl,(run_low)
    ld de,(ref_low)
    or a
    sbc hl,de
    jr c,case_deeper
{COMPARE_LOGS}
    ; Same calls in the same order: per call, the ASM stack is no deeper.
    ld hl,(depth_ptr)
    ld de,depth_asm
    or a
    sbc hl,de
    ld a,l
    or a
    jr z,depth_done
    ld b,a
    ld hl,depth_ref
    ld de,depth_asm
depth_loop:
    ld a,(de)
    cp (hl)
    jr z,depth_next
    jr nc,case_deeper
depth_next:
    inc hl
    inc de
    djnz depth_loop
depth_done:
"""


def step_case(size: int) -> str:
    """Z clear while cases are left."""
    return f"""
    ld hl,(case_ptr)
    ld de,{size}
    add hl,de
    ld (case_ptr),hl
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
"""


PAIR_VERDICT = """
    jr finish
case_abi:
    ld a,2
    ld (mismatch),a
    jr finish
case_bad:
    ld a,1
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""
PAIR_VERDICT_DEPTH = """
    jr finish
case_deeper:
    ld a,3
    jr case_flag
case_abi:
    ld a,2
    jr case_flag
case_bad:
    ld a,1
case_flag:
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""
# 0xa5 from STACK_LOW up to the stack pointer, then registers to keep and to
# lose.
LAY_SENTINELS = """
    ld hl,0
    add hl,sp
    ld de,STACK_LOW+2
    or a
    sbc hl,de
    ld b,h
    ld c,l
    ld hl,STACK_LOW
fill_loop:
    ld (hl),0xa5
    inc hl
    dec bc
    ld a,b
    or c
    jr nz,fill_loop
    ld ix,0x1234
    ld iy,0x5c3a
    call scramble
"""
# After the call: run_low = the lowest byte it overwrote.
SCAN_SENTINELS = """
    ld (end_sp),sp
    ld (end_ix),ix
    ld (end_iy),iy
    ld sp,(run_sp)
    ld de,(pre_sp)
    dec de
    dec de
    ld hl,STACK_LOW
scan_loop:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    ld a,l
    cp e
    jr nz,scan_loop
    ld a,h
    cp d
    jr nz,scan_loop
scanned:
    ld (run_low),hl
"""


def check_abi(before: str) -> str:
    """SP as it was in `before`, IX and IY kept; then the end-of-case tag."""
    return f"""
    ld hl,(end_sp)
    ld de,({before})
    or a
    sbc hl,de
    jr nz,run_abi_bad
    ld hl,(end_ix)
    ld de,0x1234
    or a
    sbc hl,de
    jr nz,run_abi_bad
    ld hl,(end_iy)
    ld de,0x5c3a
    or a
    sbc hl,de
    jr z,run_log
run_abi_bad:
    ld a,1
    ld (abi_bad),a
run_log:
    ld a,0xca
    call log_a
"""


# A = stub index: log it and record the stack the callee sees, from pre_sp
# down to the callee return address.
STUB_DEPTH = """
stub_enter:
    call log_a
    push hl
    push de
    ld hl,(pre_sp)
    ld de,(sp_probe)
    or a
    sbc hl,de
    ld a,l
    ld hl,(depth_ptr)
    ld (hl),a
    inc hl
    ld (depth_ptr),hl
    pop de
    pop hl
    ret
"""
# The same, but keeping the deepest stack in depth, indexed by impl_entry (the
# implementation and entry) + stub: pairs that make different calls.
STUB_DEPTH_TABLE = """
; A = stub index: log it and keep the deepest stack below the caller (callee
; return address included).
stub_enter:
    call log_a
    push bc
    push de
    push hl
    ld e,a
    ld a,(impl_entry)
    add a,e
    ld e,a
    ld d,0
    ld hl,(run_sp)
    ld bc,(sp_probe)
    or a
    sbc hl,bc
    dec hl
    dec hl
    ld a,l
    ld hl,depth
    add hl,de
    cp (hl)
    jr c,stub_enter_kept
    ld (hl),a
stub_enter_kept:
    pop hl
    pop de
    pop bc
    ret
"""
# HL = the callee's first stack argument.
STACK_WORD = """
stack_word:
    ld hl,4
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ret
"""
LOG_A = """
log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop hl
    ret
"""
LOG_BYTES = f"""{LOG_A}
log_hl:
    ld a,l
    call log_a
    ld a,h
    jr log_a

; B bytes from HL (B = 0 logs 256); HL ends past them.
log_block:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_block
    ret
"""
LOG_STR = """
; Through the NUL, at most 40 bytes; keeps HL.
log_str:
    push hl
    ld b,40
log_str_loop:
    ld a,(hl)
    call log_a
    or a
    jr z,log_str_done
    inc hl
    djnz log_str_loop
log_str_done:
    pop hl
    ret
"""


def log_frame(size: int) -> str:
    return f"""
; HL = a buffer: log 1 when its {size} bytes lie above the stub
; return address and below the entry return address; keeps HL.
log_frame:
    push hl
    push de
    ex de,hl
    ld hl,(sp_probe)
    or a
    sbc hl,de
    ld a,0
    jr nc,log_frame_done
    ld hl,{size}
    add hl,de
    ex de,hl
    ld hl,(pre_sp)
    dec hl
    dec hl
    or a
    sbc hl,de
    ld a,0
    jr c,log_frame_done
    inc a
log_frame_done:
    pop de
    pop hl
    jp log_a
"""


def log_vars(size: int, more: str = "") -> str:
    return f"""
; The variables; keeps HL and BC.
log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{size}
    call log_block
{more}    pop bc
    pop hl
    ret
"""


def mutate_xor(size: int) -> str:
    return f"""
; XOR the scripted value into the scripted variable after this call.
mutate:
    push hl
    push de
    ld hl,(mut_ptr)
    ld a,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (mut_ptr),hl
    cp {size}
    jr nc,mutate_done
    ld l,a
    ld h,0
    ld a,d
    ld de,vars
    add hl,de
    xor (hl)
    ld (hl),a
mutate_done:
    pop de
    pop hl
    ret
"""


def mutate_flip(size: int) -> str:
    return f"""
; Flip bit 0 of the scripted variable after this call, if any.
mutate:
    push hl
    push de
    ld hl,(mut_ptr)
    ld a,(hl)
    inc hl
    ld (mut_ptr),hl
    cp {size}
    jr nc,mutate_done
    ld e,a
    ld d,0
    ld hl,vars
    add hl,de
    ld a,(hl)
    xor 1
    ld (hl),a
mutate_done:
    pop de
    pop hl
    ret
"""


QUEUE_POP = """
queue_pop:
    push hl
    ld hl,(queue_ptr)
    ld a,(hl)
    inc hl
    ld (queue_ptr),hl
    pop hl
    ret
"""
STUB_QUEUE = """
stub_queue:
    call queue_pop
    ld l,a
keep_l:
    push hl
    call scramble
    pop hl
    ld h,b
    ret
"""
SCRAMBLE = """
; Scramble A, BC, DE, HL and the flags.
scramble:
    ld hl,(junk)
    ld de,0x3b5d
    add hl,de
    ld (junk),hl
    ld b,h
    ld c,l
    ld d,l
    ld e,h
    ld a,h
    xor l
    ret
"""
PAIR_STATE = """
test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
"""


FACTS = "session_app_facts"
# Session storage the session_fact_* entries name: present, never logged.
FACT_STORAGE = (
    "_netchesszx_session_peer_ready_state: DEFS 1\n"
    "_netchesszx_session_role: DEFS 1\n"
    "_netchesszx_transport: DEFS 1\n"
    "_netchesszx_host_color_ready: DEFS 1\n"
)


class Layout:
    """Case record: kind, HL, the stack arguments, the variables, the first
    li bytes of local_input, data (a board, texts), the result queue and the
    (variable, XOR) mutation pairs applied after each logged call."""

    def __init__(self, variables, args, li, data, queue, mut_pairs):
        self.variables = variables
        self.vars_size = sum(size for _, size in variables)
        self.offset = offsets(variables)
        self.args, self.li, self.data = args, li, data
        self.queue, self.mut_pairs = queue, mut_pairs
        self.k_args = 3
        self.k_vars = self.k_args + args
        self.k_li = self.k_vars + self.vars_size
        self.k_data = self.k_li + li
        self.k_queue = self.k_data + data
        self.k_mut = self.k_queue + queue
        self.size = self.k_mut + 2 * mut_pairs

    def record(
        self, kind, hl=0, args=b"", values=None, li=b"", data=b"", queue=b"", mut=()
    ) -> bytes:
        out = bytearray(self.size)
        out[0] = kind
        out[1:3] = (hl & 0xFFFF).to_bytes(2, "little")
        out[self.k_args : self.k_args + len(args)] = args
        for label, value in (values or {}).items():
            size = dict(self.variables)[label]
            at = self.k_vars + self.offset[label]
            out[at : at + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(
                size, "little"
            )
        out[self.k_li : self.k_li + len(li)] = li
        out[self.k_data : self.k_data + len(data)] = data
        out[self.k_queue : self.k_queue + len(queue)] = queue
        pairs = bytearray([0xFF] * (2 * self.mut_pairs))
        for index, (call, target, xor) in enumerate(mut):
            pairs[2 * call : 2 * call + 2] = bytes((target, xor))
        out[self.k_mut :] = pairs
        return bytes(out)


def pair_stub_text(stubs, arguments, results) -> str:
    parts = []
    for index, (label, argument, result) in enumerate(stubs, 1):
        parts.append(
            f"{label}:\n    ld (sp_probe),sp\n    push hl\n    ld a,{index}\n"
            "    call stub_enter\n    pop hl\n"
        )
        parts.append(arguments[argument])
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(results[result])
    return "".join(parts)


def pair_harness(
    lay: Layout,
    cover: bool,
    entries,
    returns,
    batch: int,
    log_size: int,
    depth_size: int,
    frame_size: int,
    extra: str,
    data_addr: int | None = None,
) -> str:
    """entries: (reference, ASM) label pairs by kind; returns: by kind, 0 for
    no value, 1 for L, 2 for HL. data_addr: where the data block is copied
    before each run (texts that the stack arguments point at)."""
    data_seed = (
        f"""    ld hl,case_buf+{lay.k_data}
    ld de,0x{data_addr:04x}
    ld bc,{lay.data}
    ldir
"""
        if data_addr is not None
        else ""
    )
    li_seed = (
        f"""    ld hl,case_buf+{lay.k_li}
    ld de,0x{LI_ADDR:04x}
    ld bc,{lay.li}
    ldir
"""
        if lay.li
        else ""
    )
    li_log = (
        f"    ld hl,0x{LI_ADDR:04x}\n    ld b,{lay.li}\n    call log_block\n"
        if lay.li
        else ""
    )
    return f"""
STACK_LOW EQU 0x{STACK_LOW:04x}
{PAIR_START}
{RUN_TABLES_DEPTH}
{step_case(lay.size)}
    jp nz,next_case
{PAIR_VERDICT_DEPTH}
; HL = entry table. Seed the variables and local_input, push the stack
; arguments, lay sentinels under them, call with HL, then log.
run_case:
    push hl
    ld hl,(case_ptr)
    ld de,case_buf
    ld bc,{lay.size}
    ldir
    ld hl,case_buf+{lay.k_vars}
    ld de,vars
    ld bc,{lay.vars_size}
    ldir
{li_seed}{data_seed}    pop hl
    ld a,(case_buf)
    add a,a
    ld e,a
    ld d,0
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld hl,case_buf+{lay.k_queue}
    ld (queue_ptr),hl
    ld hl,case_buf+{lay.k_mut}
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld (run_sp),sp
    ld hl,-{lay.args}
    add hl,sp
    ld sp,hl
    ex de,hl
    ld hl,case_buf+{lay.k_args}
    ld bc,{lay.args}
    ldir
{LAY_SENTINELS}
    ld hl,(case_buf+1)
    ld (pre_sp),sp
entry_call:
    call 0
    ld (result),hl
{SCAN_SENTINELS}
{check_abi("pre_sp")}
    ld a,(case_buf)
    ld e,a
    ld d,0
    ld hl,returns
    add hl,de
    ld a,(hl)
    or a
    jr z,run_log_state
    dec a
    ld a,(result)
    jr z,run_log_l
    push af
    ld a,(result+1)
    call log_a
    pop af
run_log_l:
    call log_a
run_log_state:
    call log_vars
    ld hl,(queue_ptr)
    ld de,case_buf+{lay.k_queue}
    or a
    sbc hl,de
    ld a,l
    jp log_a
{STUB_DEPTH}
{LOG_BYTES}
{LOG_STR}
{log_frame(frame_size)}
; HL = a pointer: 1 when it lies in the caller frame, else 0 and the
; pointer itself; keeps HL.
log_where:
    call log_frame
    or a
    ret nz
    jp log_hl
{log_vars(lay.vars_size, li_log)}
{mutate_xor(lay.vars_size)}
{QUEUE_POP}
{STUB_QUEUE}
{SCRAMBLE}
ref_entries:
    DEFW {", ".join(ref for ref, _ in entries)}
asm_entries:
    DEFW {", ".join(native for _, native in entries)}
returns:
    DEFB {", ".join(str(int(r)) for r in returns)}
{extra}
{PAIR_STATE}
depth_ptr: DEFW 0
queue_ptr: DEFW 0
mut_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
pre_sp: DEFW 0
sp_probe: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
run_low: DEFW 0
ref_low: DEFW 0
result: DEFW 0
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{"".join(f"{label}: DEFS {size}" + chr(10) for label, size in lay.variables)}case_buf: DEFS {lay.size}
depth_ref: DEFS {depth_size}
depth_asm: DEFS {depth_size}
log_ref: DEFS {log_size}
log_asm: DEFS {log_size}
script: DEFS {lay.size * batch}
"""


def strip_asm(text: str) -> str:
    """Comments and SECTION lines out: the reference string literals then sit
    inside its functions and count in its size, as the ASM ones do."""
    text = re.sub(r";[^\n]*", "", text)
    return re.sub(r"^\s*SECTION\s+\w+\s*$", "", text, flags=re.M)


def compile_pair(guard, native_names, reference_names, defines, tmp: Path, facts=True):
    """The ASM functions (with the session facts when they read them) and the
    renamed C reference."""
    rename = re.compile(r"(?<!\w)_(" + "|".join(reference_names) + r")(?!\w)")
    tmp.mkdir()
    (tmp / "asm").mkdir()
    (tmp / "c").mkdir()
    flags = defines + APP_DEFINES
    native = compile_functions(
        SOURCE,
        native_names + ((FACTS,) if facts else ()),
        flags + (f"-D{guard}=1",),
        tmp / "asm",
    )
    reference = compile_functions(
        SOURCE, reference_names, flags + (f"-D{guard}=0",), tmp / "c"
    )
    reference = rename.sub(r"_ref_\1", strip_asm(reference))
    # SDCC numbers the string literals of each build: both may use one number.
    return strip_asm(native), re.sub(r"__str_(?=\d)", "__ref_str_", reference)


def vector_text(
    make_harness, stubs: str, native: str, reference: str, cover: bool, entries
) -> str:
    return (
        make_harness(cover, entries)
        + stubs
        + "native_start:\n"
        + native
        + "native_end:\n"
        + reference
        + "reference_end:\n"
        + helpers()
    )


class Family:
    """One port family: how to build, run, cover and mutate it."""

    def __init__(
        self,
        name,
        guard,
        entries,
        returns,
        native_names,
        reference_names,
        make_harness,
        stubs,
        mutants,
        batch,
        probe_batches,
        facts=True,
    ):
        self.facts = facts
        self.name, self.guard = name, guard
        self.entries, self.returns = entries, returns
        self.native_names, self.reference_names = native_names, reference_names
        self.make_harness, self.stubs = make_harness, stubs
        self.mutants, self.batch = mutants, batch
        self.probe_batches = probe_batches

    def text(self, native, reference, cover=False, self_check=False):
        entries = [
            (f"_ref_{n}", f"_ref_{n}" if self_check else f"_{n}") for n in self.entries
        ]
        return vector_text(
            self.make_harness, self.stubs, native, reference, cover, entries
        )

    def run_mutant(self, job):
        label, defines, native, reference, probe, tmp, index = job
        description, pattern, replacement = self.mutants[index][:3]
        mutated, count = re.subn(pattern, replacement, native)
        assert count == 1, ("mutant pattern must match once", label, description, count)
        work = tmp / f"mutant{index}"
        work.mkdir()
        # Built outside the check: a mutant that does not assemble aborts.
        names = names_for(defines)
        vector = Vector(work, "mutant", self.text(mutated, reference), names)
        outcome = run_cases(label, vector, probe, self.batch, strict=False)
        return label, description, isinstance(outcome, str)

    def run_target(self, label, defines, native, reference, inputs, tmp: Path):
        names = names_for(defines)
        self_vector = Vector(
            tmp,
            f"{self.name}_self",
            self.text(native, reference, self_check=True),
            names,
        )
        run_cases(label + " C/C", self_vector, inputs[: 3 * self.batch], self.batch)

        vector = Vector(tmp, self.name, self.text(native, reference), names)
        # The image loads at 0x8000: it must end under the sentinel area.
        assert 0x8000 + len(vector.original) <= STACK_LOW, "image overlaps the stack"
        run_cases(label, vector, inputs, self.batch)
        address = vector.address
        native_last = f"_{FACTS}" if self.facts else "native_end"
        asm_size = address(native_last) - address("native_start")
        c_size = address("reference_end") - address(f"_ref_{self.reference_names[0]}")
        assert address(f"_ref_{self.reference_names[0]}") == address("native_end")

        split = native.index(f"_{FACTS}:") if self.facts else len(native)
        native_cover, native_live, free = instrument(resolve_if(native[:split]), 0)
        reference_cover, reference_live, _ = instrument(reference, free)
        cover_vector = Vector(
            tmp,
            f"{self.name}_cover",
            self.text(native_cover + native[split:], reference_cover, cover=True),
            names,
        )
        hit = cover_hits(run_cases(label + " cover", cover_vector, inputs, self.batch))
        check_covered(label, "ASM", hit, native_cover, native_live)
        check_covered(label, "C", hit, reference_cover, reference_live)
        return (len(native_live), len(reference_live), asm_size, c_size)

    def main(self, inputs) -> int:
        targets = [(label, defines) for label, _next, defines in ALL_TARGETS]
        probe = inputs[: self.probe_batches * self.batch]
        with tempfile.TemporaryDirectory(prefix=f"c2asm_{self.name}_") as name:
            root = Path(name)
            # app.c takes minutes per compile: build every target and variant at once.
            with ThreadPoolExecutor(max_workers=len(targets)) as pool:
                jobs = {
                    label: pool.submit(
                        compile_pair,
                        self.guard,
                        self.native_names,
                        self.reference_names,
                        defines,
                        root / f"build{index}",
                        self.facts,
                    )
                    for index, (label, defines) in enumerate(targets)
                }
                bodies = {label: job.result() for label, job in jobs.items()}
            reports = {}
            for index, (label, defines) in enumerate(targets):
                work = root / f"run{index}"
                work.mkdir()
                native, reference = bodies[label]
                reports[label] = self.run_target(
                    label, defines, native, reference, inputs, work
                )
            mutant_jobs = []
            for t, (label, defines) in enumerate(targets):
                (root / f"m{t}").mkdir()
                native, reference = bodies[label]
                mutant_jobs += [
                    (label, defines, native, reference, probe, root / f"m{t}", i)
                    for i in range(len(self.mutants))
                ]
            outcomes = run_mutants(self.run_mutant, mutant_jobs)
        for label, _ in targets:
            branches, markers, asm_size, c_size = reports[label]
            caught = sum(1 for who, _, ok in outcomes if who == label and ok)
            print(
                f"[OK] {label}: ASM = C on {len(inputs)} cases (C/C self-check "
                f"passed), stack no deeper per call and overall, {branches} named "
                f"ASM branches and {markers} C markers reached, {caught} mutants "
                f"caught; ASM {asm_size} B, C {c_size} B (code and literals)"
            )
        return 0


# --- Record harness -------------------------------------------------------------
#
# Each version is an image of its own that runs a batch of cases and leaves
# one record per case; run_records() compares the records of the two.

# HL = low = the lowest byte below the arguments the call overwrote.
SCAN_LOW = """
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
"""
RECORD_DONE = """
    ld (result_ptr),de
    ld hl,case_left
    dec (hl)
    jp nz,case_loop
    xor a
    ld (test_result),a
test_done:
    jp test_done
fail:
    ld (test_result),a
    jp test_done
"""
SCRAMBLE_SCR = """
    ld a,(scr)
    ld b,a
    ld c,a
    ld d,a
    ld e,a
    add a,0x4b
    ld (scr),a
    ret
"""

# The same with word counters, a fixed sentinel count and the registers saved
# for the host to check.
RESULT_START = """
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
"""
FILL_STACK = """
    ld hl,0xfe00
    ld b,0xf0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
"""
SAVE_REGS_SCAN = """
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
"""


def result_next(label: str) -> str:
    """DE = the end of this record: run the next case at label, or end."""
    return f"""
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jp nz,{label}
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""


# Two passes over one seed, the reference and then the ASM, at entry_call:
# after the call, the ABI checks and the compare loop.
PASS_RAN = """
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    call check_abi
    ld a,(mismatch)
    or a
    jp nz,finish
    ld a,(pass)
    or a
    jr nz,compare_output
"""
PASS_END = """
output_bad:
    ld a,1
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""


def pass_abi(callee_sp: str) -> str:
    """check_abi up to its argument check; callee_sp: SP at the return."""
    return f"""
check_abi:
    ld hl,(saved_sp)
    ld de,0xff00
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(callee_sp)
    ld de,{callee_sp}
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(saved_ix)
    ld de,0x1234
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(saved_iy)
    ld de,0x5c3a
    or a
    sbc hl,de
    jr nz,abi_bad
"""


PASS_COMPARE = """
abi_bad:
    ld a,2
    ld (mismatch),a
    ret
compare_bytes:
    ld a,(de)
    cp (hl)
    ret nz
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,compare_bytes
    ret
"""


def code_only(body: str) -> str:
    """Drop linker directives and the rodata SDCC emits after the last body."""
    body = body.split("\n\tSECTION ", 1)[0]
    return (
        "\n".join(
            line
            for line in body.splitlines()
            if not line.lstrip().upper().startswith(("EXTERN ", "GLOBAL ", "PUBLIC "))
        )
        + "\n"
    )


def run_records(vector, inputs, batch: int, size: int, check, want=None, strict=True):
    """Every record and the OR of the cover buffer. Against want (the C
    records), a problem check(record, expected, case) names raises (strict) or
    returns None at once."""
    records, cover = [], bytearray(COVER_SIZE)
    for start in range(0, len(inputs), batch):
        part = inputs[start : start + batch]

        def seed(patch) -> None:
            patch("case_count", bytes((len(part),)))
            patch("case_data", b"".join(part))

        try:
            ram = vector.run(seed, counter=80_000_000)
        except AssertionError:
            if strict:
                raise
            return None  # runaway or failed harness check: the mutant differs
        data = ram.data("result_data", len(part) * size)
        got = [data[i * size : (i + 1) * size] for i in range(len(part))]
        if want is not None:
            for record, expected, case_bytes in zip(got, want[start:], part):
                problem = check(record, expected, case_bytes)
                if problem is not None:
                    if strict:
                        raise AssertionError(
                            (problem, case_bytes.hex(), record.hex(), expected.hex())
                        )
                    return None
        records += got
        for i, value in enumerate(ram.data("cover", COVER_SIZE)):
            cover[i] |= value
    return records, cover


# --- Case interpreter harness ---------------------------------------------------
#
# Blocks for a vector on c2asm_vectors.INTERPRETER whose op_case runs one case
# on a seeded workspace (WS, WS_SIZE): the callees fold their arguments and
# the workspace into call_hash, and op_dump logs the marker table.

OP_DUMP = 4  # its index in op_table
COVER = 0xF000  # marker table of COVER_SIZE bytes; the log must end below it
# DEFB seed: fill the workspace.
CASE_FILL = """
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
"""
# Pokes DEFW offset | len << 10 and len bytes; DEFW 0.
CASE_POKES = """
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
"""
CASE_GLOBALS = """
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
"""
CASE_SENTINELS = """
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 0xff
    ld (hl), 0xa5
    ldir
"""
# step_l = the L returned, A = the stack bytes touched below 0xff00.
CASE_TOUCHED = """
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
"""
DUMP_COVER = """
op_dump:
    ld hl, COVER
    ld c, COVER_SIZE / 256
dump_loop:
    ld b, 0
    call log_block
    dec c
    jr nz, dump_loop
    jp next_op
"""
# HL = start, BC = count: HL = the bytes hashed (h * 33 + byte).
HASH_BLOCK = """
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
"""
WS_HASH = f"""
; HL = hash of the workspace.
ws_hash:
    ld hl, WS
    ld bc, WS_SIZE
{HASH_BLOCK}"""
# Keep the deepest callee entry (two above the helper's SP), then hash the
# workspace into HL.
ENTRY_DEPTH = """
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
"""
# Fold A into call_hash; BC, DE and HL survive.
HASH_A = """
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
"""
# Fold the text at HL with its NUL (64 bytes at most).
HASH_STR = """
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
"""
# A callee may change AF, BC, DE and HL: every stub returns them changed;
# ret_l returns A in L.
CHANGE_REGS = """
scramble:
    ld a, 0x5a
ret_l:
    ld l, a
    ld h, 0xc3
keep_hl:
    ld bc, 0x9e37
    ld de, 0x79b9
    ld a, 0x96
    scf
    ret
"""
# The file variables before a case, and in its record.
FILE_RESET = """
    ld hl, 0xa5c3
    ld (_esx_count), hl
    ld (_esx_result), hl
    ld (last_seek), hl
    ld (last_seek + 2), hl
    ld hl, JUNK
    ld (_esx_buf), hl
    ld a, 0x3c
    ld (_esx_handle), a
"""
FILE_LOG = """
    ld hl, last_seek
    ld b, 4
    call log_block
    ld hl, (_esx_buf)
    call log_hl
    ld hl, (_esx_count)
    call log_hl
    ld hl, (_esx_result)
    call log_hl
    ld a, (_esx_handle)
    call log_a
"""
# fold_io folds the I/O arguments; fail_check returns NZ when this call is
# scripted to fail, with B = its L and DE = its esx_result.
FILE_FAULTS = """
fold_io:
    ld hl, (_esx_buf)
    call hash_hl
    ld hl, (_esx_count)
    call hash_hl
    ld a, (_esx_handle)
    jp hash_a

fail_check:
    ld a, (call_count)
    ld hl, fail1_at
    cp (hl)
    jr z, fail_hit
    ld hl, fail2_at
    cp (hl)
    jr z, fail_hit
    xor a
    ret
fail_hit:
    inc hl
    ld b, (hl)
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    or a
    ret
"""


def script_batches(scripts, budget: int, limit: int) -> list[list[bytes]]:
    """The case scripts in runs of at most budget bytes and limit cases."""
    out, current, size = [], [], 0
    for script in scripts:
        if current and (size + len(script) > budget or len(current) >= limit):
            out.append(current)
            current, size = [], 0
        current.append(script)
        size += len(script)
    if current:
        out.append(current)
    return out


def script_text(data: bytes) -> str:
    lines = ["script:"]
    for at in range(0, len(data), 32):
        lines.append("    DEFB " + ", ".join(str(b) for b in data[at : at + 32]))
    return "\n".join(lines) + "\n    DEFB 0\n"


def run_script(
    tmp: Path, tag: str, module: str, text: str, link: tuple, scripts, size: int, dump
) -> bytes:
    """The log of one image: size bytes per case, then the marker table. link:
    the publics, imports and extra modules of link_and_run()."""
    own = tmp / tag
    own.mkdir()
    data = b"".join(scripts) + (bytes((OP_DUMP,)) if dump else b"")
    log = link_and_run(own, tag, module, text + script_text(data), *link)
    assert LOG_ADDR + len(log) <= COVER, "log reaches the cover table"
    assert len(log) == size * len(scripts) + (COVER_SIZE if dump else 0), (
        tag,
        len(log),
    )
    return log


def run_scripts(
    tmp: Path, tag: str, module: str, text: str, link: tuple, groups, size: int, dump
) -> tuple[list[bytes], bytearray]:
    """Run every group; the record of each case and the OR of the tables."""

    def one(index: int) -> bytes:
        return run_script(
            tmp, f"{tag}_{index}", module, text, link, groups[index], size, dump
        )

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        logs = list(pool.map(one, range(len(groups))))
    records, hit = [], bytearray(COVER_SIZE)
    for group, log in zip(groups, logs):
        body = log[: size * len(group)]
        records += [body[i : i + size] for i in range(0, len(body), size)]
        for i, value in enumerate(log[len(body) :]):
            hit[i] |= value
    return records, hit


def same_records(label: str, cases, asm, c) -> list[int]:
    """Each record ends in the deepest callee entry and the bytes touched: the
    rest must be equal, the ASM no deeper. Returns the maxima, ASM then C."""
    deep = [0, 0, 0, 0]
    for index, (case, a, r) in enumerate(zip(cases, asm, c)):
        assert a[:-2] == r[:-2], (
            f"{label}: ASM and C differ in case {index}: {case.p}\n"
            f" asm {a.hex()}\n   c {r.hex()}\n"
            f" at {[i for i in range(len(a)) if a[i] != r[i]]}"
        )
        assert a[-2] <= r[-2] and a[-1] <= r[-1], (
            label,
            "ASM stack deeper",
            index,
            a[-2:],
            r[-2:],
        )
        deep = [max(pair) for pair in zip(deep, a[-2:] + r[-2:])]
    return deep


def missed_lines(text: str, missed: list[int]) -> list[str]:
    lines = text.split("\n")
    found = []
    for i, line in enumerate(lines):
        match = re.search(rf"0x{COVER:04x}\+(\d+)", line)
        if match and int(match.group(1)) // 2 in missed:
            found.append(lines[i - 1].strip())
    return found


def check_markers(label: str, what: str, hit: bytearray, text: str, live) -> None:
    missed = [i for i in live if not seen(hit, i)]
    assert not missed, (label, f"{what} markers missed", missed_lines(text, missed))


def assemble_object(tmp: Path, name: str, module: str) -> Path:
    source = tmp / f"{name}.asm"
    source.write_text(module, encoding="ascii")
    output = tmp / f"{name}.o"
    run = subprocess.run(
        [required_tool("z80asm"), f"-o={output}", str(source)],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, (name, run.stdout + run.stderr)
    return output


def object_symbols(output: Path) -> str:
    return subprocess.run(
        [required_tool("z88dk-z80nm"), "-a", str(output)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def kill_mutants(
    tmp: Path, label: str, module: str, mutants, unchanged: str, groups, want, run
) -> list[str]:
    """mutants: (name, text, replacement) on the module; each must assemble
    and then change a record of want. unchanged: a text of the module that a
    mutant replaces by itself, which must survive. run(tag, module, scripts)
    returns a log."""
    size = len(want[0])
    probe = sorted(range(len(groups)), key=lambda i: -len(groups[i]))

    def kill(entry: tuple[int, tuple[str, str, str]]) -> str:
        n, (mutant, pattern, replacement) = entry
        assert module.count(pattern) == 1, (label, mutant, "pattern")
        broken = module.replace(pattern, replacement, 1)
        # Outside the try: a mutant that does not assemble aborts.
        assemble_object(tmp, f"mutant{n}", broken)
        for index in probe:
            try:
                log = run(f"m{n}_{index}", broken, groups[index])
            except AssertionError:
                return mutant
            start = sum(len(groups[i]) for i in range(index))
            for at in range(len(groups[index])):
                if log[at * size : (at + 1) * size - 2] != want[start + at][:-2]:
                    return mutant
        raise AssertionError(f"{label}: mutant {mutant!r} survived")

    # The unchanged ASM must survive, or a broken harness would kill all.
    try:
        kill((len(mutants), ("identity", unchanged, unchanged)))
    except AssertionError as error:
        assert "survived" in str(error), error
    else:
        raise AssertionError(f"{label}: the unchanged ASM was killed")
    with ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
        return list(pool.map(kill, enumerate(mutants)))
