#!/usr/bin/env python3
"""Compare the RESTORE handlers' C and ASM (src/spectrum/session/transitions.inc).

restore_handle_event() and restore_send_chunks() are compiled from app.c with
the production resident flags twice: as the hand-written ASM and as their C
reference (SESSION_RESTORE_ASM=0, with restore_dispatch_reply(), which the
ASM folds in). Both run under one harness, each version calling its own
restore_send_chunks(). Every other callee is a stub that logs, in call order,
its arguments (texts and the RESTORE meta by content), a snapshot of every
variable the handlers read or write, and returns a scripted result with the
other registers and flags scrambled; after each call a scripted variable may
change, so a read moved across a call shows up. A case passes when both logs,
the result, the final variables, the RESTORE frame in local_input, SP, IX and
IY match, and the ASM reaches no deeper into the stack than the C (0xA5
sentinels from just below the entry's return address).

A second pass runs every case again with a marker after each label and each
conditional branch of both versions; every marker must be reached. Seeded
mutants of the ASM must fail.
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

NATIVE = ("restore_handle_event", "restore_send_chunks")
REFERENCE = ("restore_handle_event", "restore_dispatch_reply", "restore_send_chunks")
RENAME = re.compile(
    r"(?<!\w)_(restore_(?:handle_event|dispatch_reply|send_chunks))(?!\w)"
)


def lowram(name: str) -> int:
    text = (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8")
    return int(
        re.search(rf"^#define {name} (0x[0-9a-fA-F]+)\s*$", text, re.M).group(1), 16
    )


LI_ADDR = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR")
LI_SIZE = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE")
STACK_LOW = 0xFE00

# Variables logged at every call: (label, size).
VARIABLES = (
    ("_netchesszx_session_state", 25),
    ("_confirm_action", 1),
    ("_netchesszx_session_peer_ready_state", 1),
    ("_disconnect_message", 2),
)
VARS_SIZE = sum(size for _, size in VARIABLES)
STATE = 0
CONFIRM = 25
PEER = 26
WORKSPACE_SIZE = 64
PAYLOAD_SIZE = 8
META_SIZE = 11
QUEUE_SIZE = 16
MUT_PAIRS = 12
# Image: variables, workspace, payload, meta seed, queue, mutations, frame seed.
WORKSPACE = VARS_SIZE
META = WORKSPACE + WORKSPACE_SIZE + PAYLOAD_SIZE
QUEUE = META + META_SIZE
MUT = QUEUE + QUEUE_SIZE
FRAME = MUT + 2 * MUT_PAIRS
IMAGE_SIZE = FRAME + LI_SIZE
CASE_SIZE = IMAGE_SIZE + 2  # + entry kind, event
BATCH_SIZE = 100
LOG_SIZE = 1024

# Stubs: (label, arguments, result). Result "q": scripted L; "v": scrambled.
STUBS = (
    ("_session_busy", "", "q"),
    ("_session_tcp_send", "STR", "q"),
    ("_session_confirm_prompt", "HL", "v"),
    ("_handle_opponent_disconnected", "", "v"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_restore_transfer_pending", "", "q"),
    ("_restore_decode_session", "DECODE", "q"),
    ("_saveload_apply_snapshot", "APPLY", "q"),
    ("_spectrum_gui_is_board_flipped", "", "q"),
    ("_spectrum_restore_build_b64", "BUILD", "q"),
    ("_netchesszx_asm_restore_chunk_step", "CHUNK", "q"),
    ("_netchesszx_session_send_text", "SEND", "q"),
    ("_session_mqtt_failure_cleanup", "", "v"),
)

ARGUMENTS = {
    "": "",
    "HL": "    call log_hl\n",
    "STR": "    call log_str\n",
    # Fastcall &meta: log whether the 11 bytes sit above this call and below
    # the entry's return address, keep the pointer, fill the meta.
    "DECODE": f"""    ld (meta_ptr),hl
    ex de,hl
    ld hl,2
    add hl,sp
    ex de,hl
    or a
    sbc hl,de
    ld a,0
    jr c,decode_logged
    ld hl,(meta_ptr)
    ld de,{META_SIZE + 2}
    add hl,de
    ex de,hl
    ld hl,(pre_sp)
    or a
    sbc hl,de
    ld a,0
    jr c,decode_logged
    inc a
decode_logged:
    call log_a
    ld de,(meta_ptr)
    ld hl,meta_seed
    ld bc,{META_SIZE}
    ldir
""",
    # (meta word, flipped byte), caller-cleared.
    "APPLY": """    ld hl,4
    add hl,sp
    ld a,(hl)
    call log_a
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
    ex de,hl
    call log_meta
""",
    # (snapshot, meta, b64), caller-cleared.
    "BUILD": """    ld hl,2
    add hl,sp
    ld b,2
    call log_block
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ex de,hl
    call log_meta
    pop hl
    ld b,2
    call log_block
""",
    # (mask, cache, frame), caller-cleared.
    "CHUNK": """    ld hl,2
    add hl,sp
    ld b,6
    call log_block
""",
    # Fastcall text: the pointer and the whole local_input region.
    "SEND": f"""    call log_hl
    ld hl,0x{LI_ADDR:04x}
    ld b,{LI_SIZE}
    call log_block
""",
}

RESULTS = {"q": "    jp stub_queue\n", "v": "    jp scramble\n"}


def stubs() -> str:
    parts = []
    for index, (label, arguments, result) in enumerate(STUBS, 1):
        parts.append(
            f"{label}:\n    push hl\n    ld a,{index}\n    call log_a\n    pop hl\n"
        )
        parts.append(ARGUMENTS[arguments])
        parts.append("    call log_vars\n    call mutate\n")
        parts.append(RESULTS[result])
    return "".join(parts)


VARIABLE_DEFS = "".join(f"{label}: DEFS {size}\n" for label, size in VARIABLES)


def harness(cover: bool) -> str:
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
    ld hl,ref_entries
    call run_case
    ld hl,(log_ptr)
    ld (log_ref_end),hl
    ld hl,(run_low)
    ld (ref_low),hl
    ld hl,log_asm
    ld (log_ptr),hl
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
    ld hl,(case_ptr)
    ld de,{CASE_SIZE}
    add hl,de
    ld (case_ptr),hl
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
    jr nz,next_case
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

; HL = entry table. Seed the image, push the arguments of the case's entry,
; lay sentinels under the return address, call, then log the outcome.
run_case:
    push hl
    ld hl,(case_ptr)
    ld de,vars
    ld bc,{IMAGE_SIZE}
    ldir
    ld a,(hl)
    ld (arg_kind),a
    inc hl
    ld a,(hl)
    ld (arg_event),a
    ld hl,frame_seed
    ld de,0x{LI_ADDR:04x}
    ld bc,{LI_SIZE}
    ldir
    pop hl
    ld a,(arg_kind)
    or a
    jr z,run_entry
    inc hl
    inc hl
run_entry:
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (entry_call+1),hl
    ld hl,queue
    ld (queue_ptr),hl
    ld hl,mut
    ld (mut_ptr),hl
    ld hl,0x1d2b
    ld (junk),hl
    ld hl,0
    ld (meta_ptr),hl
    ld (run_sp),sp
    ld a,(arg_kind)
    or a
    jr nz,run_fill
    ld hl,payload_buf
    push hl
    ld a,(arg_event)
    push af
    inc sp
run_fill:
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
    ld (pre_sp),sp
entry_call:
    call 0
    ld a,l
    ld (result),a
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
    ld a,(result)
    call log_a
    ld hl,vars
    ld b,{VARS_SIZE + WORKSPACE_SIZE}
    call log_block
    ld hl,0x{LI_ADDR:04x}
    ld b,{LI_SIZE}
    call log_block
    ld hl,(queue_ptr)
    ld de,queue
    or a
    sbc hl,de
    ld a,l
    jp log_a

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

; HL = meta: its distance from the decoded meta, then its 11 bytes.
log_meta:
    push hl
    ld de,(meta_ptr)
    or a
    sbc hl,de
    call log_hl
    pop hl
    ld b,{META_SIZE}
    jr log_block

log_vars:
    push hl
    push bc
    ld hl,vars
    ld b,{VARS_SIZE}
    call log_block
    pop bc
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
    cp {VARS_SIZE}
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
    DEFW _ref_restore_handle_event, _ref_restore_send_chunks
asm_entries:
    DEFW _restore_handle_event, _restore_send_chunks

_msg_restore_ry:
    DEFM "RY"
    DEFB 0
_msg_restore_rn:
    DEFM "RN"
    DEFB 0
_msg_restore_ra:
    DEFM "RA"
    DEFB 0
_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0

test_result: DEFB 255
mismatch: DEFB 0
abi_bad: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
case_ptr: DEFW 0
log_ptr: DEFW 0
log_ref_end: DEFW 0
log_asm_end: DEFW 0
queue_ptr: DEFW 0
mut_ptr: DEFW 0
meta_ptr: DEFW 0
junk: DEFW 0
run_sp: DEFW 0
pre_sp: DEFW 0
end_sp: DEFW 0
end_ix: DEFW 0
end_iy: DEFW 0
run_low: DEFW 0
ref_low: DEFW 0
result: DEFB 0
arg_kind: DEFB 0
arg_event: DEFB 0
{"cover: DEFS " + str(COVER_SIZE) if cover else "; no cover table"}
vars:
{VARIABLE_DEFS}_app_workspace: DEFS {WORKSPACE_SIZE}
payload_buf: DEFS {PAYLOAD_SIZE}
meta_seed: DEFS {META_SIZE}
queue: DEFS {QUEUE_SIZE}
mut: DEFS {2 * MUT_PAIRS}
frame_seed: DEFS {LI_SIZE}
log_ref: DEFS {LOG_SIZE}
log_asm: DEFS {LOG_SIZE}
script: DEFS {CASE_SIZE * BATCH_SIZE}
"""


RESTORE_EVENTS = (0x14, 0x15, 0x16, 0x17, 0x18)
UNHANDLED = (0x00, 0x01, 0x04, 0x13, 0x19, 0x1A, 0x25, 0x7F, 0x80, 0xFF)
MASKS = (
    0x00,
    0x00,
    0x01,
    0x03,
    0x10,
    0x20,
    0x30,
    0x40,
    0x41,
    0x50,
    0x60,
    0x80,
    0x90,
    0xA0,
    0xC0,
    0xD0,
    0xF3,
)
MUT_TARGETS = (
    STATE + 10,
    STATE + 10,
    STATE + 10,
    STATE + 22,
    CONFIRM,
    CONFIRM,
    PEER,
    STATE + 14,
    STATE + 2,
    STATE + 4,
)
MUT_VALUES = (0x01, 0x09, 0x10, 0x20, 0x40, 0x80, 0xFF)


def image(rng: random.Random, kind: int, event: int) -> bytes:
    data = bytearray(rng.randrange(256) for _ in range(IMAGE_SIZE))
    data[STATE + 10] = rng.choice(MASKS + (rng.randrange(256),))
    data[STATE + 22] = rng.choice((0, 0, 0, 1, 5))
    data[CONFIRM] = rng.choice((0, 0, 9, 9, 3, 8))
    data[PEER] = rng.choice((0, 1, 1, 1, 2))
    script = []
    if kind == 0 and event == 0x17:
        script.append(rng.choice((0, 1, 2, 2, 2, 2, 3, 4, 0xFF)))
    script += [
        rng.choice((0, 0, 1, 1, 1, 2, 0x80)) for _ in range(QUEUE_SIZE - len(script))
    ]
    data[QUEUE : QUEUE + QUEUE_SIZE] = bytes(script)
    mut = bytearray([0xFF] * (2 * MUT_PAIRS))
    if rng.random() < 0.5:
        for pair in range(MUT_PAIRS):
            if rng.random() < 0.5:
                mut[2 * pair] = rng.choice(MUT_TARGETS + (rng.randrange(VARS_SIZE),))
                mut[2 * pair + 1] = rng.choice(MUT_VALUES + (rng.randrange(1, 256),))
    data[MUT : MUT + 2 * MUT_PAIRS] = mut
    return bytes(data) + bytes((kind, event))


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = []
    for event in RESTORE_EVENTS:
        count = 600 if event == 0x17 else 300
        for n in range(count):
            result.append((f"event-{event:02x}-{n}", image(rng, 0, event)))
    for event in UNHANDLED:
        for n in range(12):
            result.append((f"unhandled-{event:02x}-{n}", image(rng, 0, event)))
    for n in range(300):
        result.append((f"chunks-{n}", image(rng, 1, 0)))
    rng.shuffle(result)
    return result


def compile_variant(defines: tuple[str, ...], native: int, tmp: Path) -> str:
    tmp.mkdir()
    body = compile_functions(
        SOURCE,
        NATIVE if native else REFERENCE,
        defines + APP_DEFINES + (f"-DSESSION_RESTORE_ASM={native}",),
        tmp,
    )
    if native:
        assert "rhe_handled" in body and "restore_tx_chunk" in body, "no ASM path"
        return body
    assert "rhe_" not in body and "restore_tx_" not in body
    return RENAME.sub(r"_ref_\1", body)


def run_cases(
    label: str, vector: Vector, inputs, cover: bool = False, strict: bool = True
):
    """Run every case; on a mismatch raise (strict) or return None."""
    covers = []
    for start in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[start : start + BATCH_SIZE]

        def seed(patch) -> None:
            patch("case_count", bytes((len(batch),)))
            patch("script", b"".join(record for _, record in batch))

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
                    batch[index][0],
                    {1: "log", 2: "abi", 3: "stack"}[ram.byte("mismatch")],
                    batch[index][1].hex(),
                    ram.data("log_ref", ref_len).hex(),
                    ram.data("log_asm", asm_len).hex(),
                )
            )
        assert index == len(batch), (label, start, index)
        if cover:
            covers.append(ram.data("cover", COVER_SIZE))
    return covers


# (pattern, replacement, targets) on the ASM text; each must change a log.
MUTANTS = (
    (r"and\s+0xc0", "and 0x80", None),
    (r"(ld\s+a,)0x30(\s+call\s+restore_tx_chunk)", r"\g<1>0x31\2", None),
    (r"_app_workspace\+30", "_app_workspace+29", None),
    (r"\bscf\b", "nop", None),
    (
        r"call\s+c,_session_mqtt_failure_cleanup",
        "call nc,_session_mqtt_failure_cleanup",
        None,
    ),
    (r"(ld\s+a,)0x40", r"\g<1>0xc0", None),
    (r"ld\s+hl,0x020d", "ld hl,0x020c", None),
    (r"(ld\s+\(hl\),)0x53", r"\g<1>0x54", None),
    (r"(ld\s+bc,)30", r"\g<1>29", None),
    (r"xor\s+a(\s+ld\s+\(de\),a)", r"ld a,1\1", None),
    (r"(restore_tx_failed:\s+ld\s+a,)0", r"\g<1>1", None),
    (r"(ld\s+l,)1(\s+ret\s+restore_tx_failed:)", r"\g<1>2\2", None),
    (r"sub\s+0x14", "sub 0x15", None),
    (r"(cp\s+)5", r"\g<1>4", None),
    (r"ld\s+l,0(\s+ret\s+nc)", r"ld l,1\1", None),
    (r"(dec\s+a\s+jr\s+z,)rhe_rn", r"\1rhe_ry", None),
    (r"(_netchesszx_session_peer_ready_state\)\s+or\s+a\s+ret\s+)z", r"\g<1>nz", None),
    (r"ld\s+hl,_msg_restore_ry", "ld hl,_msg_restore_rn", None),
    (r"(ld\s+hl,)_msg_restore_rn(\s+jr\s+nz,rhe_reply)", r"\1_msg_restore_ra\2", None),
    (r"ret\s+nz(\s+rhe_exit:)", r"ret z\1", None),
    (r"(rhe_exit:\s+pop\s+hl\s+ld\s+l,)2", r"\g<1>3", None),
    (r"(rhe_handled:\s+ld\s+l,)1", r"\g<1>0", None),
    (r"(ld\s+hl,13\s+add\s+hl,sp\s+ld\s+sp,hl\s+ld\s+l,)2", r"\g<1>1", None),
    (r"(ld\s+hl,)-11", r"\g<1>-10", None),
    (r"jr\s+nz,rhe_retry", "jr z,rhe_retry", None),
    (r"call\s+_handle_opponent_disconnected(\s+jr\s+rhe_exit)", r"nop\1", None),
    (r"(ld\s+hl,0x011e\s+jr\s+)z(,rhe_ra_notice)", r"\g<1>nz\2", None),
    (r"bit\s+5,\(hl\)", "bit 4,(hl)", None),
    (r"(ld\s+\(hl\),)0(\s+rhe_rq_kept:)", r"\g<1>0x10\2", None),
    (r"(_confirm_action\)\s+cp\s+)9(\s+ret\s+z)", r"\g<1>8\2", None),
    (r"bit\s+4,\(hl\)", "bit 3,(hl)", None),
    (r"or\s+l(\s+ld\s+hl,_netchesszx_session_state\+22)", r"nop\1", None),
    (r"_netchesszx_session_state\+22", "_netchesszx_session_state+23", None),
    (r"ld\s+hl,0x2009", "ld hl,0x2008", None),
    (r"(add\s+a,a\s+ret\s+)nc", r"\g<1>c", None),
    (r"(ld\s+l,)4", r"\g<1>3", None),
    (r"jr\s+nz,rhe_rn_clear", "jr z,rhe_rn_clear", None),
    (r"(_confirm_action\)\s+cp\s+)9(\s+jr\s+z,rhe_rn_clear)", r"\g<1>8\2", None),
    (r"and\s+0x10", "and 0x20", None),
    (r"ld\s+hl,0x0123", "ld hl,0x0122", None),
    (r"bit\s+6,\(hl\)", "bit 7,(hl)", None),
    (r"(ld\s+hl,)4(\s+add\s+hl,sp\s+ld\s+a,\(hl\))", r"\g<1>5\2", None),
    (
        r"(rhe_ra_notice:\s+call\s+_spectrum_gui_notify_msg\s+)xor\s+a",
        r"\1ld a,1",
        None,
    ),
    (r"push\s+de(\s+ld\s+hl,_app_workspace)", r"push hl\1", None),
    (r"(cp\s+)3(\s+jr\s+z,rhe_reply)", r"\g<1>1\2", None),
    (r"(cp\s+2\s+ret\s+)nz", r"\g<1>z", None),
    (r"(or\s+l\s+jr\s+)z(,rhe_unframe_exit)", r"\g<1>nz\2", None),
    (r"ld\s+hl,0x011e(\s+jr\s+rhe_unframe_notice)", r"ld hl,0x001c\1", None),
    (
        r"ld\s+de,_app_workspace(\s+push\s+de\s+push\s+hl)",
        r"ld de,_app_workspace+1\1",
        None,
    ),
    (r"(ld\s+a,)0x20", r"\g<1>0x10", None),
    (r"ld\s+hl,_msg_restore_ra(\s+call)", r"ld hl,_msg_restore_rn\1", None),
    (r"ld\s+hl,0x001c(\s+rhe_unframe_notice:)", r"ld hl,0x011e\1", None),
    (r"(ld\s+hl,)13", r"\g<1>11", None),
    (r"ld\s+\(_disconnect_message\),hl", "nop", "Classic"),
    (r"(rhe_rs_apply:[^:]*?jr\s+)z(,rhe_lost)", r"\g<1>nz\2", "Classic"),
    (r"(jp\s+)z(,rhe_lost)", r"\g<1>nz\2", "Classic"),
)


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


def run_target(
    label: str, defines: tuple[str, ...], native: str, reference: str, inputs
) -> None:
    names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
    with tempfile.TemporaryDirectory(prefix="c2asm_restore_") as name:
        tmp = Path(name)
        vector = Vector(
            tmp,
            "restore",
            harness(False)
            + stubs()
            + native
            + "native_end:\n"
            + reference
            + "reference_end:\n"
            + helpers(),
            names,
        )
        assert 0x8000 + len(vector.original) < STACK_LOW, "vector overlaps the stack"
        run_cases(label, vector, inputs)
        address = vector.address
        asm_event = address("_restore_send_chunks") - address("_restore_handle_event")
        asm_chunks = address("native_end") - address("_restore_send_chunks")
        c_event = address("_ref_restore_dispatch_reply") - address(
            "_ref_restore_handle_event"
        )
        c_reply = address("_ref_restore_send_chunks") - address(
            "_ref_restore_dispatch_reply"
        )
        c_chunks = address("reference_end") - address("_ref_restore_send_chunks")

        native_cover, native_live, free = instrument(native, 0)
        reference_cover, reference_live, _ = instrument(reference, free)
        cover_vector = Vector(
            tmp,
            "restore_cover",
            harness(True) + stubs() + native_cover + reference_cover + helpers(),
            names,
        )
        hit = bytearray(COVER_SIZE)
        for cover in run_cases(label + " cover", cover_vector, inputs, True):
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

        probe = inputs[: 4 * BATCH_SIZE]
        mutants = [m for m in MUTANTS if m[2] in (None, label)]
        for n, (pattern, repl, _target) in enumerate(mutants):
            mutated, count = re.subn(pattern, repl, native, count=1)
            assert count == 1, ("mutant pattern missing", pattern)
            # An assembly error raises here: it aborts, it is never "caught".
            mutant = Vector(
                tmp,
                f"mutant{n}",
                harness(False) + stubs() + mutated + reference + helpers(),
                names,
            )
            assert run_cases(label, mutant, probe, strict=False) is None, (
                f"{label}: mutant {pattern!r} survived"
            )
    print(
        f"[OK] {label} RESTORE handlers: ASM = C on {len(inputs)} cases, stack no "
        f"deeper, {len(named)} named ASM branches and {len(reference_live)} C "
        f"markers reached, {len(mutants)} mutants caught; restore_handle_event ASM "
        f"{asm_event} B, C {c_event} + restore_dispatch_reply {c_reply} = "
        f"{c_event + c_reply} B; restore_send_chunks ASM {asm_chunks} B, C {c_chunks} B"
    )


def main() -> int:
    targets = [(label, defines) for label, _next, defines in TARGETS]
    inputs = cases(random.Random(0x5E57))
    # app.c takes minutes per compile: build every target and variant at once.
    with tempfile.TemporaryDirectory(prefix="c2asm_restore_cc_") as name:
        root = Path(name)
        with ThreadPoolExecutor(max_workers=2 * len(targets)) as pool:
            jobs = {
                (label, native): pool.submit(
                    compile_variant, defines, native, root / f"{index}-{native}"
                )
                for index, (label, defines) in enumerate(targets)
                for native in (1, 0)
            }
            bodies = {key: job.result() for key, job in jobs.items()}
    for label, defines in targets:
        run_target(label, defines, bodies[label, 1], bodies[label, 0], inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
