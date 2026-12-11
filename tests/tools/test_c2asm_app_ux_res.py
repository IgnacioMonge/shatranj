#!/usr/bin/env python3
"""Compare the chess UX ports of src/spectrum/app/game_ux.inc, C and ASM.

app.c is compiled with the production resident flags twice: with the
hand-written Z80 (APP_UX_ASM=1, plus the session_fact_* entries of
transitions.inc it reads the local colour through, linked as real code) and
with its C reference (APP_UX_ASM=0), which also holds is_local_piece() and
cursor_try_square(), folded into the ASM. Both run under one harness.
spectrum_board_cell() is a stub that reads a 64-byte board from the case.
Every other callee is a stub that logs, in call order, its index, its
arguments (texts by content, a move buffer also by whether it lies in the
caller frame), the variables and the first bytes of local_input, and returns
a scripted result with the other registers and flags scrambled; after each
call a scripted variable may change. spectrum_append_text() is the real
helper and is not logged: the ASM writes the notice text itself, the text
notify_info() gets is what both must agree on. A case passes when both logs,
the result, the final state, SP, IX and IY match, no logged callee sees a
deeper stack under the ASM (per call), and the ASM reaches no deeper overall
(0xA5 sentinels).

A second pass marks every label and conditional branch of both versions;
every marker must be reached. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run. The harness core below is shared with
test_c2asm_app_move_text_res.py.
"""

from __future__ import annotations

import random
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_control_res import COVER_SIZE, instrument, marker_lines, seen
from test_c2asm_session_presence_res import APP_DEFINES, SOURCE, helpers
from test_spectrum_asm_vectors import ROOT

STACK_LOW = 0xFE00
FACTS = "session_app_facts"
# Session storage the session_fact_* entries name: present, never logged.
FACT_STORAGE = (
    "_netchesszx_session_peer_ready_state: DEFS 1\n"
    "_netchesszx_session_role: DEFS 1\n"
    "_netchesszx_transport: DEFS 1\n"
    "_netchesszx_host_color_ready: DEFS 1\n"
)


def lowram(name: str) -> int:
    text = (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8")
    return int(
        re.search(rf"^#define {name} (0x[0-9a-fA-F]+)\s*$", text, re.M).group(1), 16
    )


LI_ADDR = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR")


# --- Shared harness ------------------------------------------------------------


class Layout:
    """Case record: kind, HL, the stack arguments, the variables, the first
    li bytes of local_input, data (a board, texts), the result queue and the
    (variable, XOR) mutation pairs applied after each logged call."""

    def __init__(self, variables, args, li, data, queue, mut_pairs):
        self.variables = variables
        self.vars_size = sum(size for _, size in variables)
        self.offset, at = {}, 0
        for label, size in variables:
            self.offset[label] = at
            at += size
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


def stub_text(stubs, arguments, results) -> str:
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


def harness(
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
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (case_ptr),hl
    xor a
    ld (case_index),a
    ld (mismatch),a
next_case:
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
    call run_case
    ld hl,(log_ptr)
    ld (log_asm_end),hl
    ld a,(abi_bad)
    or a
    jr nz,case_abi
    ld hl,(run_low)
    ld de,(ref_low)
    or a
    sbc hl,de
    jr c,case_deeper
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
    ld hl,(case_ptr)
    ld de,{lay.size}
    add hl,de
    ld (case_ptr),hl
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
    jp nz,next_case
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
    ld hl,(case_buf+1)
    ld (pre_sp),sp
entry_call:
    call 0
    ld (result),hl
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
    ld hl,(end_sp)
    ld de,(pre_sp)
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

; A = stub index: log it and record the stack the callee sees.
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

log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop hl
    ret

log_hl:
    ld a,l
    call log_a
    ld a,h
    jr log_a

; B bytes from HL; HL ends past them.
log_block:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_block
    ret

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

; HL = a buffer: log 1 when its {frame_size} bytes lie above the stub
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
    ld hl,{frame_size}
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

; HL = a pointer: 1 when it lies in the caller frame, else 0 and the
; pointer itself; keeps HL.
log_where:
    call log_frame
    or a
    ret nz
    jp log_hl

; The variables, then the first local_input bytes; keeps HL and BC.
log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{lay.vars_size}
    call log_block
{li_log}    pop bc
    pop hl
    ret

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
    cp {lay.vars_size}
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

queue_pop:
    push hl
    ld hl,(queue_ptr)
    ld a,(hl)
    inc hl
    ld (queue_ptr),hl
    pop hl
    ret

stub_queue:
    call queue_pop
    ld l,a
    push hl
    call scramble
    pop hl
    ld h,b
    ret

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

ref_entries:
    DEFW {", ".join(ref for ref, _ in entries)}
asm_entries:
    DEFW {", ".join(native for _, native in entries)}
returns:
    DEFB {", ".join(str(int(r)) for r in returns)}
{extra}
test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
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


def run_cases(label, vector: Vector, inputs, batch, cover=False, strict=True):
    """Run every case; on a mismatch raise (strict) or return None."""
    covers = []
    for start in range(0, len(inputs), batch):
        part = inputs[start : start + batch]

        def seed(patch) -> None:
            patch("case_count", bytes((len(part),)))
            patch("script", b"".join(record for _, record in part))

        if strict:
            ram = vector.run(seed, counter=400_000_000)
        else:
            try:
                ram = vector.run(seed, counter=400_000_000)
            except AssertionError:
                return None  # runaway or failed harness check: the mutant differs
        index = ram.byte("case_index")
        if ram.byte("mismatch"):
            if not strict:
                return None
            ref_len = ram.word("log_ref_end") - vector.address("log_ref")
            asm_len = ram.word("log_asm_end") - vector.address("log_asm")
            raise AssertionError(
                (
                    label,
                    part[index][0],
                    {1: "log", 2: "abi", 3: "stack"}[ram.byte("mismatch")],
                    part[index][1].hex(),
                    ram.data("log_ref", ref_len).hex(),
                    ram.data("log_asm", asm_len).hex(),
                )
            )
        assert index == len(part), (label, start, index)
        if cover:
            covers.append(ram.data("cover", COVER_SIZE))
    return covers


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
    return strip_asm(native), rename.sub(r"_ref_\1", strip_asm(reference))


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
        names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
        vector = Vector(work, "mutant", self.text(mutated, reference), names)
        caught = run_cases(label, vector, probe, self.batch, strict=False) is None
        return label, description, caught

    def run_target(self, label, defines, native, reference, inputs, tmp: Path):
        names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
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
        hit = bytearray(COVER_SIZE)
        for cover in run_cases(
            label + " cover", cover_vector, inputs, self.batch, True
        ):
            for i, value in enumerate(cover):
                hit[i] |= value
        named = marker_names(native_cover, native_live)
        missed_native = [named[i] for i in native_live if not seen(hit, i)]
        missed_reference = [i for i in reference_live if not seen(hit, i)]
        assert not missed_native, (label, "ASM branches missed", missed_native)
        assert not missed_reference, (
            label,
            "C markers missed",
            marker_lines(reference_cover, missed_reference),
        )
        return (len(named), len(reference_live), asm_size, c_size)

    def main(self, inputs) -> int:
        targets = [(label, defines) for label, _next, defines in TARGETS]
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
            with ThreadPoolExecutor(max_workers=4) as pool:
                outcomes = list(pool.map(self.run_mutant, mutant_jobs))
        survivors = [(label, what) for label, what, caught in outcomes if not caught]
        assert not survivors, ("mutants survived", survivors)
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


# --- The UX family -------------------------------------------------------------

ENTRIES = (
    "spectrum_ux_selectable",
    "spectrum_ux_selection_notice",
    "spectrum_ux_move_intent",
    "cursor_reset_default_square",
)
RETURNS = (True, False, True, False)
REFERENCE = (
    "is_local_piece",
    "spectrum_ux_selectable",
    "spectrum_ux_selection_notice",
    "spectrum_ux_move_intent",
    "cursor_try_square",
    "cursor_reset_default_square",
)
LAYOUT = Layout(
    variables=(("_netchesszx_local_color", 1), ("_spectrum_editor_active", 1)),
    args=4,
    li=8,
    data=64,
    queue=8,
    mut_pairs=8,
)
COLOR, EDITOR = 0, 1  # variable offsets
BATCH = 100

STUBS = (
    ("_spectrum_board_cell", "CELL", "cell"),
    ("_notify_info", "TEXT", "v"),
    ("_notify_error", "PTEXT", "v"),
    ("_spectrum_board_is_legal_move", "FTEXT", "q"),
    ("_notify_local_move_rejected", "", "v"),
    ("_cursor_hide", "", "v"),
    ("_cursor_show", "", "v"),
    ("_cursor_home", "HL", "v"),
    ("_netchesszx_input_edit_key_overlay", "L", "editor"),
    ("_send_local_move", "SMOVE", "q"),
)
ARGUMENTS = {
    "": "",
    "HL": "    call log_hl\n",
    "L": "    ld a,l\n    call log_a\n",
    "TEXT": "    call log_str\n",
    "PTEXT": "    call log_hl\n    call log_str\n",
    # HL = a move text: whether it lies in the caller frame, then its text.
    "FTEXT": "    call log_frame\n    call log_str\n",
    # (move), caller-cleared: the same from the stack.
    "SMOVE": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_frame
    call log_str
""",
    # (row, col) as one stack word: both, kept in E and D.
    "CELL": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld b,2
    call log_block
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
""",
}
RESULTS = {
    "v": "    jp scramble\n",
    "q": "    jp stub_queue\n",
    # The board byte at row E, column D, or '.' off the board.
    "cell": f"""    ld a,e
    cp 8
    jr nc,cell_off
    ld a,d
    cp 8
    jr nc,cell_off
    ld a,e
    add a,a
    add a,a
    add a,a
    add a,d
    ld e,a
    ld d,0
    ld hl,case_buf+{LAYOUT.k_data}
    add hl,de
    ld a,(hl)
    jr cell_done
cell_off:
    ld a,0x2e
cell_done:
    push af
    call scramble
    pop af
    ld l,a
    ret
""",
    # The edit overlay sets the editor mode: the next queue byte.
    "editor": """    call queue_pop
    ld (_spectrum_editor_active),a
    jp scramble
""",
}
EXTRA = (
    FACT_STORAGE
    + """_netchesszx_session_state: DEFS 25
_spectrum_app_overlay_load_error:
    DEFM "Overlay load error"
    DEFB 0
; The real helper (asm/spectrum/text.asm), unlogged.
_spectrum_append_text:
    pop af
    pop de
    pop bc
    push af
append_copy:
    ld a,(bc)
    inc bc
    ld (de),a
    inc de
    or a
    jr nz,append_copy
    dec de
    ex de,hl
    ret
"""
)


def ux_harness(cover: bool, entries) -> str:
    return harness(
        LAYOUT,
        cover,
        entries,
        RETURNS,
        BATCH,
        log_size=1400,
        depth_size=96,
        frame_size=6,
        extra=EXTRA,
    )


# --- Cases -------------------------------------------------------------------

PIECES = b"PNBRQKpnbrqk"
ODD = bytes(
    (0x00, 0x20, 0x40, 0x41, 0x5A, 0x5B, 0x60, 0x61, 0x7A, 0x7B, 0x80, 0xC1, 0xE1, 0xFF)
)
COLORS = (0, 1)
MUT_VALUES = (0x01, 0x80, 0xFF, 0x02)


def cell(row: int, col: int) -> int:
    return row | (col << 8)


def own(color: int) -> bytes:
    return PIECES[:6] if color == 0 else PIECES[6:]


def enemy(color: int) -> bytes:
    return PIECES[6:] if color == 0 else PIECES[:6]


def board(rng: random.Random, fill: float = 0.4) -> bytearray:
    return bytearray(
        rng.choice(PIECES) if rng.random() < fill else 0x2E for _ in range(64)
    )


def mutations(rng: random.Random) -> list[tuple[int, int, int]]:
    if rng.random() < 0.5:
        return []
    return [
        (call, rng.choice((COLOR, EDITOR, COLOR, 7)), rng.choice(MUT_VALUES))
        for call in range(LAYOUT.mut_pairs)
        if rng.random() < 0.3
    ]


def case(
    rng,
    kind,
    hl=0,
    args=b"\0\0\0\0",
    color=None,
    editor=None,
    data=None,
    queue=None,
    mut=None,
) -> bytes:
    li = bytes(rng.randrange(256) for _ in range(LAYOUT.li))
    return LAYOUT.record(
        kind,
        hl,
        args,
        {
            "_netchesszx_local_color": rng.choice((0, 0, 1, 1, 0x80, 2))
            if color is None
            else color,
            "_spectrum_editor_active": rng.choice((0, 1, 2, 3, 0x82))
            if editor is None
            else editor,
        },
        li,
        bytes(board(rng) if data is None else data),
        bytes(rng.choice((0, 1, 2, 3, 0x80, 0xFF)) for _ in range(LAYOUT.queue))
        if queue is None
        else bytes(queue) + bytes(LAYOUT.queue - len(queue)),
        mutations(rng) if mut is None else mut,
    )


def move_args(from_cell: int, to_cell: int) -> bytes:
    return from_cell.to_bytes(2, "little") + to_cell.to_bytes(2, "little")


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    out = []
    # Selectable and notice: every square with empty, own and enemy pieces,
    # and every piece kind and boundary byte on a few squares.
    for kind in (0, 1):
        for color in COLORS + (0x80,):
            for square in range(64):
                row, col = divmod(square, 8)
                pieces = b"." + bytes(
                    (rng.choice(own(color)), rng.choice(enemy(color)))
                )
                if color in COLORS:
                    pieces += bytes((rng.choice(ODD),))
                for piece in pieces:
                    data = board(rng)
                    data[square] = piece
                    out.append(
                        (
                            f"k{kind} c{color} sq{square} {piece:02x}",
                            case(
                                rng,
                                kind,
                                cell(row, col),
                                color=color,
                                data=data,
                                mut=[],
                            ),
                        )
                    )
            for piece in PIECES + ODD + b".":
                for square in (0, 7, 36, 63):
                    row, col = divmod(square, 8)
                    data = board(rng)
                    data[square] = piece
                    out.append(
                        (
                            f"k{kind} c{color} piece {piece:02x}",
                            case(rng, kind, cell(row, col), color=color, data=data),
                        )
                    )
    # Move intent: every source square; promotions both ways, legal or not,
    # with and without the editor preview; near misses send.
    for color in COLORS:
        for square in range(64):
            row, col = divmod(square, 8)
            target = rng.randrange(64)
            out.append(
                (
                    f"move from {square}",
                    case(
                        rng,
                        2,
                        args=move_args(cell(row, col), cell(*divmod(target, 8))),
                        color=color,
                    ),
                )
            )
    for piece, from_row, to_row in ((0x50, 1, 0), (0x70, 6, 7)):
        for col in range(8):
            for to_col in {col, max(col - 1, 0), min(col + 1, 7)}:
                for legal in (0, 1, 0x80):
                    for editor in (0, 1, 2, 3, 0x82):
                        data = board(rng)
                        data[from_row * 8 + col] = piece
                        out.append(
                            (
                                f"promote {piece:02x} c{col}>{to_col} l{legal} e{editor}",
                                case(
                                    rng,
                                    2,
                                    args=move_args(
                                        cell(from_row, col), cell(to_row, to_col)
                                    ),
                                    data=data,
                                    queue=[legal, editor],
                                ),
                            )
                        )
    for piece in (0x50, 0x70, 0x51, 0x71, 0x30, 0x10, 0x2E, 0x4B, 0x6B, 0xD0, 0xF0):
        for to_row in range(8):
            for sent in (0, 1, 2, 3, 0x80, 0xFF):
                col = rng.randrange(8)
                from_row = rng.randrange(8)
                data = board(rng)
                data[from_row * 8 + col] = piece
                out.append(
                    (
                        f"move {piece:02x} to row {to_row} sent {sent}",
                        case(
                            rng,
                            2,
                            args=move_args(
                                cell(from_row, col), cell(to_row, rng.randrange(8))
                            ),
                            data=data,
                            queue=[sent, 2],
                        ),
                    )
                )
    # Default square: the first, the second, one scanned square, none.
    for color in COLORS + (0x80, 2):
        side = 0 if color == 0 else 1
        first, second = (6, 4) if side == 0 else (1, 3)
        for which in ("first", "second", "both", "none"):
            data = bytearray(rng.choice(enemy(side) + b"..") for _ in range(64))
            if which in ("first", "both"):
                data[first * 8 + 4] = rng.choice(own(side))
            if which in ("second", "both"):
                data[second * 8 + 4] = rng.choice(own(side))
            if which == "none" and rng.random() < 0.5:
                data = bytearray(b"." * 64)
            out.append(
                (
                    f"default {which} c{color}",
                    case(rng, 3, color=color, data=data, mut=[]),
                )
            )
        for square in range(64):
            data = bytearray(rng.choice(enemy(side) + b"...") for _ in range(64))
            data[square] = rng.choice(own(side))
            if rng.random() < 0.3:
                later = rng.randrange(square, 64)
                data[later] = rng.choice(own(side))
            out.append(
                (
                    f"default scan {square} c{color}",
                    case(rng, 3, color=color, data=data, mut=[]),
                )
            )
    # The colour changes after a board read.
    for call in range(4):
        for kind in (0, 1, 3):
            data = board(rng, 0.6)
            out.append(
                (
                    f"colour flip after call {call} k{kind}",
                    case(
                        rng,
                        kind,
                        cell(rng.randrange(8), rng.randrange(8)),
                        data=data,
                        mut=[(call, COLOR, 1)],
                    ),
                )
            )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(2000):
        kind = rng.randrange(4)
        hl = cell(rng.randrange(8), rng.randrange(8))
        args = move_args(
            cell(rng.randrange(8), rng.randrange(8)),
            cell(rng.randrange(8), rng.randrange(8)),
        )
        result.append(
            (f"random-{n}", case(rng, kind, hl, args, data=board(rng, rng.random())))
        )
    # Mixed order: the mutant probe (the first batches) then covers every kind.
    rng.shuffle(result)
    return result


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    # spectrum_ux_selectable and its shared helpers
    (
        "cell argument",
        r"(_spectrum_ux_selectable:\s+push\s+hl\s+call\s+_spectrum_board_cell\s+pop\s+af\s+)ld\s+h,l",
        r"\1ld h,a",
    ),
    ("white side inverted", r"jr\s+z,ux_local_white", "jr nz,ux_local_white"),
    ("black base", r"sub\s+0x20", "sub 0x1f"),
    ("white base", r"sub\s+0x41", "sub 0x40"),
    ("letter range", r"cp\s+26", "cp 27"),
    ("boolean result", r"(sbc\s+a,a\s+)and\s+1", r"\1and 3"),
    ("rank character", r"ld\s+a,0x38", "ld a,0x39"),
    ("file character", r"add\s+a,0x61", "add a,0x60"),
    ("rank from the column", r"(ld\s+a,0x38\s+)sub\s+l", r"\1sub h"),
    # spectrum_ux_selection_notice
    ("empty piece", r"cp\s+0x2e", "cp 0x2f"),
    (
        "empty branch",
        r"(cp\s+0x2e\s+)jr\s+z,ux_notice_square",
        r"\1jr nz,ux_notice_square",
    ),
    ("own piece prefix", r"ld\s+bc,ux_text_sel", "ld bc,ux_text_empty"),
    ("own piece branch", r"(ld\s+bc,ux_text_sel\s+)jr\s+nz", r"\1jr z"),
    ("side line inverted", r"jp\s+z,_notify_info", "jp nz,_notify_info"),
    ("black line", r"ld\s+hl,ux_text_black", "ld hl,ux_text_white"),
    ("notice name", r"(ld\s+\(hl\),)e", r"\1d"),
    ("notice copy", r"(ld\s+\(hl\),a\s+)inc\s+hl(\s+inc\s+bc)", r"\1nop\2"),
    ("notice NUL", r"(ld\s+\(hl\),d\s+inc\s+hl\s+)ld\s+\(hl\),a", r"\1ld (hl),b"),
    ("notice frame", r"ld\s+hl,10(\s+add\s+hl,sp)", r"ld hl,8\1"),
    ("Empty text", r'DEFM\s+"Empty "', 'DEFM "Empty:"'),
    ("Sel text", r'DEFM\s+"Sel "', 'DEFM "Sel:"'),
    ("WHITE text", r'DEFM\s+"You play WHITE"', 'DEFM "You play WHITF"'),
    ("BLACK text", r'DEFM\s+"You play BLACK"', 'DEFM "You play BLACL"'),
    # spectrum_ux_move_intent
    (
        "intent source cell",
        r"(push\s+de\s+push\s+hl\s+call\s+_spectrum_board_cell\s+pop\s+)de(\s+ld\s+a,l\s+pop\s+)hl",
        r"\1hl\2de",
    ),
    ("white pawn", r"xor\s+0x50", "xor 0x51"),
    ("white pawn branch", r"jr\s+z,ux_intent_row", "jr nz,ux_intent_row"),
    ("black pawn", r"cp\s+0x20", "cp 0x21"),
    ("black pawn row", r"ld\s+a,7", "ld a,6"),
    ("target row", r"cp\s+l(\s+jr\s+nz,ux_intent_text)", r"cp h\1"),
    (
        "promotion row branch",
        r"(cp\s+l\s+)jr\s+nz,ux_intent_text",
        r"\1jr z,ux_intent_text",
    ),
    ("promotion piece", r"ld\s+c,0x71", "ld c,0x72"),
    ("move target", r"(push\s+bc\s+call\s+ux_name\s+push\s+hl\s+)ex\s+de,hl", r"\1"),
    ("promotion test", r"jr\s+nz,ux_intent_promote", "jr z,ux_intent_promote"),
    (
        "send frame",
        r"(call\s+_send_local_move\s+pop\s+af\s+ux_intent_ret:\s+pop\s+bc\s+pop\s+bc\s+)pop\s+bc",
        r"\1",
    ),
    ("illegal promotion", r"jr\s+nz,ux_intent_legal", "jr z,ux_intent_legal"),
    ("rejected result", r"ld\s+l,1(\s+jr\s+ux_intent_ret)", r"ld l,2\1"),
    ("cursor hidden", r"call\s+_cursor_hide", "nop"),
    ("local_input copy", r"\+2\s*\),hl", "+3),hl"),
    ("promotion command", r"ld\s+l,0x90", "ld l,0x91"),
    ("preview mode", r"cp\s+2(\s+jr\s+z,ux_intent_editing)", r"cp 3\1"),
    ("preview branch", r"jr\s+z,ux_intent_editing", "jr nz,ux_intent_editing"),
    (
        "overlay error text",
        r"ld\s+hl,_spectrum_app_overlay_load_error",
        "ld hl,_spectrum_app_overlay_load_error+1",
    ),
    ("cursor shown", r"call\s+_cursor_show", "nop"),
    ("editing result", r"ld\s+l,3", "ld l,2"),
    # cursor_reset_default_square
    (
        "white first square",
        r"ld\s+hl,0x0406(\s+jr\s+z,ux_default_first)",
        r"ld hl,0x0405\1",
    ),
    ("side inverted", r"jr\s+z,ux_default_first", "jr nz,ux_default_first"),
    ("black first row", r"ld\s+l,1(\s+ux_default_first:)", r"ld l,2\1"),
    ("second square", r"xor\s+2", "xor 3"),
    (
        "second square skipped",
        r"(ld\s+l,a\s+)call\s+ux_default_try(\s+ld\s+hl,0)",
        r"\1nop\2",
    ),
    ("scan start", r"ld\s+hl,0(\s+ux_default_scan:)", r"ld hl,1\1"),
    ("columns", r"bit\s+3,h", "bit 2,h"),
    ("rows", r"bit\s+3,l", "bit 2,l"),
    ("column reset", r"ld\s+h,0(\s+inc\s+l)", r"ld h,1\1"),
    ("home square", r"ld\s+hl,0x0406(\s+jp\s+_cursor_home)", r"ld hl,0x0407\1"),
    ("try result", r"(or\s+a\s+)ret\s+z(\s+pop\s+af)", r"\1ret nz\2"),
    ("try keeps the square", r"(ld\s+a,l\s+)pop\s+hl(\s+or\s+a\s+ret)", r"\1pop de\2"),
    ("search not ended", r"pop\s+af(\s+jp\s+_cursor_home)", r"nop\1"),
)

FAMILY = Family(
    "ux",
    "APP_UX_ASM",
    ENTRIES,
    RETURNS,
    ENTRIES,
    REFERENCE,
    ux_harness,
    stub_text(STUBS, ARGUMENTS, RESULTS),
    MUTANTS,
    BATCH,
    probe_batches=12,
)


def main() -> int:
    return FAMILY.main(cases(random.Random(0x5A17)))


if __name__ == "__main__":
    raise SystemExit(main())
