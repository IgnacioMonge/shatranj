#!/usr/bin/env python3
"""Link the resident FILEUI dispatcher and compare its C and ASM behavior.

Use the real nav aliases, fileui_exec and page-turn helper. Only the overlay
and attribute painter are replaced, recording their arguments and the current
selection so writes and repaint ordering are observable. Check the public
stack ABI, including the original argument, IX and IY, after every call.
"""

from __future__ import annotations
import os

import tempfile
from dataclasses import dataclass
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_spectrum_asm_vectors import ROOT, required_tool, sdcc_ix_helpers


BATCH = 64
STATE_SIZE = 41
OUTPUT_SIZE = STATE_SIZE + 32
CONTEXT = 0x5FE0

HARNESS = f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,script
    ld (script_ptr),hl
next_case:
    ld hl,(script_ptr)
    ld de,seed
    ld bc,10
    ldir
    ld (script_ptr),hl
    xor a
    ld (pass),a
    ld hl,_fileui_keys_reference
    ld (entry_call+1),hl
next_pass:
    ld hl,seed
    ld de,state
    ld bc,7
    ldir
    xor a
    ld hl,events
    ld b,34
clear_events:
    ld (hl),a
    inc hl
    djnz clear_events
    ld hl,{CONTEXT}
    ld b,32
clear_context:
    ld (hl),0xa5
    inc hl
    djnz clear_context
    ld hl,events
    ld (event_ptr),hl
    ld ix,0x1234
    ld iy,0x5c3a
    ld a,(seed+7)
    push af
    inc sp
entry_call:
    call 0
    ld a,l
    ld (return_value),a
    ld (callee_sp),sp
    ld hl,0
    add hl,sp
    ld a,(hl)
    ld (argument_after),a
    inc sp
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
    ld hl,state
    ld de,reference
    ld bc,{STATE_SIZE}
    ldir
    ld hl,{CONTEXT}
    ld bc,32
    ldir
    ld a,1
    ld (pass),a
    ld hl,_spectrum_fileui_send_key
    ld (entry_call+1),hl
    jp next_pass
compare_output:
    ld hl,state
    ld de,reference
    ld bc,{STATE_SIZE}
    call compare_bytes
    jr nz,output_bad
    ld hl,{CONTEXT}
    ld bc,32
    call compare_bytes
    jr nz,output_bad
    ld hl,case_index
    inc (hl)
    ld a,(case_count)
    cp (hl)
    jp nz,next_case
    jr finish
output_bad:
    ld a,1
    ld (mismatch),a
finish:
    xor a
    ld (test_result),a
test_done:
    jp test_done
check_abi:
    ld hl,(saved_sp)
    ld de,0xff00
    or a
    sbc hl,de
    jr nz,abi_bad
    ld hl,(callee_sp)
    ld de,0xfeff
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
    ld a,(argument_after)
    ld hl,seed+7
    cp (hl)
    ret z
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
log_a:
    push hl
    ld hl,(event_ptr)
    ld (hl),a
    inc hl
    ld (event_ptr),hl
    ld hl,event_length
    inc (hl)
    pop hl
    ret
_spectrum_render_fileui_select:
    ld a,0x80
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld a,(_fileui_sel)
    call log_a
    jr clobber
_spectrum_saveload_run:
    ; No interrupted-overwrite fixture in this parity vector.
    jp test_done
_spectrum_overlay_exec_cached:
    pop de
    pop hl
    push de
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld hl,{CONTEXT}
    ld b,8
log_context:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_context
    ld a,(seed+9)
    ld ({CONTEXT}+3),a
clobber:
    ld bc,0xbcbc
    ld de,0xdede
    ld hl,0xabab
    ld a,(seed+8)
    ld l,a
    ret
test_result: DEFB 255
mismatch: DEFB 0
case_count: DEFB 0
case_index: DEFB 0
pass: DEFB 0
script_ptr: DEFW 0
event_ptr: DEFW 0
callee_sp: DEFW 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
argument_after: DEFB 0
seed: DEFS 10
state:
_spectrum_fileui_review: DEFB 0
_fileui_sel: DEFB 0
_fileui_page: DEFW 0
_spectrum_fileui_count: DEFB 0
_spectrum_fileui_used_mask: DEFW 0
events: DEFS 32
event_length: DEFB 0
return_value: DEFB 0
reference: DEFS {OUTPUT_SIZE}
script: DEFS {BATCH * 10}
"""


@dataclass(frozen=True)
class Case:
    key: int
    review: int = 0
    sel: int = 0
    page: int = 0
    count: int = 10
    used: int = 1
    ok: int = 1
    action: int = 1

    def bytes(self) -> bytes:
        return (
            bytes((self.review, self.sel))
            + self.page.to_bytes(2, "little")
            + bytes((self.count,))
            + self.used.to_bytes(2, "little")
            + bytes((self.key, self.ok, self.action))
        )


def cases() -> list[Case]:
    result = []
    # Every byte detects accidental key folding, including ENTER/space being
    # tested after OR 0x20, and the numeric / QAOP nav aliases.
    for review in (0, 1):
        for sel, count in ((0, 0), (0, 1), (4, 3), (4, 10), (9, 10)):
            result.extend(Case(k, review, sel, 0, count) for k in range(256))
    # Page boundaries, both halves of the used mask, empty/partial/full review
    # pages and failure versus arbitrary raw RENDER/PICK actions.
    for page in (0, 1, 255, 256, 0xFF00, 0xFFFE, 0xFFFF):
        for used in (0, 1, 0x100, 0xFFFF):
            for count in (0, 1, 5, 10):
                for sel in sorted({0, max(0, count - 1), 9}):
                    for key in (0x81, 0x82):
                        for ok, action in ((0, 1), (1, 0), (1, 1), (1, 255)):
                            result.append(Case(key, 1, sel, page, count, used, ok, action))
    for review in (0, 1):
        for key in (13, 32, ord("e"), ord("E"), ord("s"), ord("S"), ord("f"), ord("F")):
            for sel, count in ((0, 0), (0, 1), (9, 9), (9, 10)):
                for ok in (0, 1):
                    result.extend(
                        Case(key, review, sel, 256, count, 1, ok, action)
                        for action in (0, 1, 2, 3, 127, 255)
                    )
    # Preserve the portable uint8_t arithmetic even outside the UI invariant.
    for sel in (10, 127, 254, 255):
        for review in (0, 1):
            for count in (0, 1, 10, 255):
                for key in (0x81, 0x82):
                    result.append(Case(key, review, sel, 255, count))
    return list(dict.fromkeys(result))


def helpers() -> str:
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    aliases = (ROOT / "asm/app/screen_dispatch.inc").read_text(encoding="ascii")
    return (
        kernels[kernels.index("_netchesszx_asm_ld_hl_ix4:"):
                kernels.index("; Fixed RESTORE RS state kernel.")]
        + aliases[aliases.index("_netchesszx_setup_nav_key_alias:"):
                  aliases.index("_netchesszx_setup_render_edit_line:")]
        + "\n".join(p.read_text(encoding="ascii") for p in sdcc_ix_helpers(required_tool("z80asm")))
    )


def run_target(label: str, defines: tuple[str, ...], inputs: list[Case]) -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_fileui_keys_") as directory:
        tmp = Path(directory)
        reference = compile_functions(
            "src/spectrum/fileui/fileui.c", ("spectrum_fileui_send_key",),
            defines + ("-DFILEUI_KEYS_ASM=0",), tmp,
        ).replace("_spectrum_fileui_send_key:", "_fileui_keys_reference:")
        native = compile_functions(
            "src/spectrum/fileui/fileui.c",
            ("spectrum_fileui_send_key", "fileui_exec", "fileui_turn_page", "fileui_toggle_favourite"), defines, tmp,
        )
        vector = Vector(tmp, "fileui_keys", HARNESS + reference + native + helpers(),
                        [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"])
        assert len(vector.original) < 0x7000, "vector overlaps caller stack"
        for start in range(0, len(inputs), BATCH):
            batch = inputs[start:start + BATCH]

            def seed(patch) -> None:
                patch("case_count", bytes((len(batch),)))
                patch("script", b"".join(case.bytes() for case in batch))

            ram = vector.run(seed, counter=10_000_000)
            index = ram.byte("case_index")
            assert not ram.byte("mismatch"), (
                label, batch[index], ram.byte("mismatch"), ram.abi(),
                ram.data("reference", OUTPUT_SIZE), ram.data("state", STATE_SIZE),
                ram.ram[CONTEXT:CONTEXT + 32],
            )
            assert index == len(batch), (label, start, index)
        size = vector.address("fileui_key_none") + 3 - vector.address("_spectrum_fileui_send_key")
        print(f"FILEUI keys C/ASM passed ({label}, {len(inputs)} cases; ASM {size} B)")


def main() -> int:
    inputs = cases()
    targets = [(label, defines) for label, _next, defines in TARGETS]
    spxn = Path(os.environ.get("SPXN_DIR", "C:/dev/SpectraNext/driver"))
    if spxn.is_dir():
        targets.append(("SpectraNext", ("-DNETCHESSZX_SPECTRANEXT",
                                        "-DNETCHESSZX_FS_XFS", f"-I{spxn}")))
    else:
        print(f"SpectraNext layout skipped: no SPXN_DIR at {spxn}")
    for label, defines in targets:
        run_target(label, defines, inputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
