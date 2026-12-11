#!/usr/bin/env python3
"""Compare note lookup and source-EOF kernels with their production C oracles."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from test_spectrum_asm_vectors import ROOT

SOURCE = ROOT / "src/spectrum/overlay/review_io_ovl.c"
SAN = ROOT / "src/spectrum/overlay/pgn_san_ovl.c"
PLIES = (2, 6, 9, 32767)
WS = 0x5CB6
WS_TOTAL, WS_SAN_MODE, WS_VIEW_VALID, WS_VIEW_ROW, WS_NEG_ROWS = (
    WS + 194,
    WS + 215,
    WS + 216,
    WS + 220,
    WS + 432,
)

OPS = r"""
PUBLIC clear_right_pixel_band_abs
clear_right_pixel_band_abs:
    ld a,0xe6
    jp fail
op_table: DEFW op_poke, op_fill, op_find, op_valid, op_panel
op_panel:
    call fetch_word
    ld (WS_TOTAL),de
    call fetch_word
    ld (WS_VIEW_ROW),de
    call fetch_word
    ld (WS_NEG_ROWS),de
    call fetch
    ld (WS_SAN_MODE),a
    call fetch_word
    ld (panel_left),de
    ld hl,panel_records
    ld (panel_ptr),hl
    xor a
    ld (fault),a
    ld (WS_VIEW_VALID),a
    inc a
    ld (panel_mode),a
    ld hl,filename
    call _panel_paint
    xor a
    ld (panel_mode),a
    ld a,l
    call log_a
    ld a,(WS_VIEW_VALID)
    call log_a
    jp next_op
_ram_read:
    ld l,0
    ret
_spectrum_render_ikkle_abs_at:
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    inc hl
    ld a,(hl)
    call log_a
    inc hl
    ld b,27
sria_loop:
    ld a,(hl)
    call log_a
    inc hl
    djnz sria_loop
    ld a,(hl)
    or a
    ld a,0xe7
    jp nz,fail
    ret
op_find:
    call fetch_word
    ld (CURSOR),de
    call fetch
    ld (fault),a
    xor a
    ld hl,counts
    ld b,4
zero_counts:
    ld (hl),a
    inc hl
    djnz zero_counts
    ld hl,filename
    call _note_find
    ld a,l
    call log_a
    ld hl,(EMPTY)
    call log_hl
    ld hl,(EMPTY + 2)
    call log_hl
    ld hl,counts
    ld b,4
    call log_block
    ld a,(fault)
    call log_a
    jp next_op
op_valid:
    call fetch_word
    ld (READ_OFFSET),de
    call fetch_word
    ld (READ_OFFSET + 2),de
    call fetch_word
    ld (SOURCE_END),de
    call fetch_word
    ld (SOURCE_END + 2),de
    call fetch
    ld (READ_COUNT),a
    call fetch
    ld (READ_OP),a
    call _chat_read_valid
    ld a,l
    call log_a
    jp next_op

; Return NZ after the requested failure, then clear the one-shot fault.
fault_at:
    ld hl,fault
    cp (hl)
    jr z,fault_match
    xor a
    ret
fault_match:
    ld (hl),0
    or a
    ret
_esx_fopen:
    ld hl,counts
    inc (hl)
    ld a,1
    call fault_at
    jr z,open_ok
    xor a
    ld (_esx_handle),a
    ret
open_ok:
    ld a,1
    ld (_esx_handle),a
    ret
_study_seek32:
    ld de,counts + 1
    ld a,(de)
    inc a
    ld (de),a
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (file_pos),de
    ld a,(hl)
    inc hl
    or (hl)
    ld a,0xe5
    jp nz,fail
    ld a,2
    call fault_at
    ld l,0
    ret nz
    inc l
    ret
_study_read:
    ld hl,counts + 2
    inc (hl)
    ld a,(panel_mode)
    or a
    jr nz,read_panel
    ld a,3
    call fault_at
    jr z,read_ok
    ld hl,0xbeef
    ld (_esx_result),hl
    ld l,0
    ret
read_ok:
    ld hl,records
    ld de,(file_pos)
    add hl,de
    ld de,(_esx_buf)
    ld bc,15
    ldir
    ld a,5
    call fault_at
    ld hl,15
    jr z,read_full
    dec hl
read_full:
    ld (_esx_result),hl
    ld l,1
    ret
read_panel:
    ld hl,(panel_left)
    ld de,(_esx_count)
    or a
    sbc hl,de
    jr nc,read_panel_full
    ld de,(panel_left)
read_panel_full:
    ld a,d
    or e
    jr z,read_panel_done
    ld hl,(panel_ptr)
    push de
    ld b,d
    ld c,e
    ld de,(_esx_buf)
    ldir
    ld (panel_ptr),hl
    pop de
    ld hl,(panel_left)
    or a
    sbc hl,de
    ld (panel_left),hl
read_panel_done:
    ld (_esx_result),de
    ld l,1
    ret
_esx_fclose:
    ld hl,counts + 3
    inc (hl)
    xor a
    ld (_esx_handle),a
    ld a,4
    call fault_at
    ld l,0
    ret z
    inc l
    ret
filename: DEFB 'N',0
counts: DEFS 4
fault: DEFB 0
file_pos: DEFW 0
panel_mode: DEFB 0
panel_left: DEFW 0
panel_ptr: DEFW 0
_esx_handle: DEFB 0
_esx_buf: DEFW 0
_esx_count: DEFW 0
_esx_result: DEFW 0
panel_records:
    DEFB 0x34,0x09,0,0,0,0,0,"e4",0,0,0,0,0,0
    DEFB 0x0c,0x07,0,0,0,0,0,"e5",0,0,0,0,0,0
    DEFB 0xbd,0x08,0,0,0,0,0,"Bc4",0,0,0,0,0
    DEFB 0x0c,0x11,0,0,0,0,0,"e8=Q",0,0,0,0
records:
"""

# The C oracle uses these small SDCC runtime helpers. Link the installed
# toolchain's implementations, as the production resident does.
def copy_helpers() -> str:
    from test_spectrum_asm_vectors import required_tool
    directory = Path(required_tool("zcc")).parent.parent / "libsrc/l/sdcc"
    return "\n".join((directory / (name + ".asm")).read_text() for name in (
        "____sdcc_2_copy_src_mhl_dst_deix", "____sdcc_4_ldi_nosave_bc",
        "____sdcc_store_dehl_bcix"))


def addresses(module: str) -> dict[str, int]:
    return {name: int(value, 16) for name, value in
            re.findall(r"defc\s+_(\w+)\s*=\s*(0x[0-9a-f]+)", module)}


def main() -> None:
    rng = random.Random(0x5A17)
    vectors = [(p, 0) for p in (0, 1, 0, 2, 3, 5, 4, 6, 7, 8, 9,
                                 10, 32766, 10, 32767, 32766, 1)]
    vectors += [(rng.randrange(32768), 0) for _ in range(80)]
    vectors += [(p, fault) for fault in range(1, 6) for p in (0, 2, 6, 32767)]
    for target, defines in (
        ("Classic", ("-DNETCHESSZX_CLASSIC_BOOT",)),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    ):
        with tempfile.TemporaryDirectory(prefix="c2asm_note_") as directory:
            tmp = Path(directory)
            modules, sans = {}, {}
            for kind, extra in (("asm", ()), ("c", ("-DSTUDY_ASM_KERNELS=0",))):
                modules[kind] = compile_module(SOURCE, tmp / f"note_{kind}.asm", defines + extra)
                sans[kind] = compile_module(SAN, tmp / f"san_{kind}.asm", defines + extra)
            aliases = addresses(modules["asm"]) | addresses(sans["asm"])
            fields = {"CURSOR": "note_cursor", "EMPTY": "note_empty",
                      "COUNT": "note_count", "READ_OFFSET": "chat_read_offset",
                      "SOURCE_END": "chat_source_end", "READ_COUNT": "chat_read_count",
                      "READ_OP": "chat_read_op"}
            lines = [f"    DEFB 1\n    DEFW {aliases['note_count']}\n    DEFB 4",
                     f"    DEFB 1\n    DEFW {aliases['note_count'] + 1}\n    DEFB 0",
                     f"    DEFB 2\n    DEFW {aliases['note_empty']}\n    DEFB 4,0"]
            expected = bytearray()
            low = high = 0
            for ply, fault in vectors:
                if fault:
                    low = high = 0
                    lines.append(f"    DEFB 2\n    DEFW {aliases['note_empty']}\n    DEFB 4,0")
                lines.append(f"    DEFB 3\n    DEFW {ply}\n    DEFB {fault}")
                calls = [0, 0, 0, 0]
                left_fault = fault
                answer = 1
                if not low <= ply < high:
                    low, high = 0, 32768
                    calls[0] = 1
                    if fault == 1:
                        answer, left_fault = 0, 0
                    else:
                        lo, hi = 0, len(PLIES)
                        while lo != hi:
                            mid = (lo + hi) // 2
                            calls[1] += 1
                            if fault == 2:
                                answer, left_fault = 0, 0
                                break
                            calls[2] += 1
                            if fault in (3, 5):
                                answer, left_fault = 0, 0
                                break
                            if PLIES[mid] == ply:
                                answer, high = 2, 0
                                break
                            if PLIES[mid] < ply:
                                lo, low = mid + 1, PLIES[mid] + 1
                            else:
                                hi, high = mid, PLIES[mid]
                        calls[3] = 1
                        if fault == 4:
                            answer, left_fault = 0, 0
                expected += bytes((answer,)) + low.to_bytes(2, "little") + high.to_bytes(2, "little")
                expected += bytes((*calls, left_fault))
            eof_cases = []
            for offset in (0, 1, 0xFFFF, 0xFFFFFF, 0x1234FFFF):
                for count in (0, 1, 63, 64):
                    for delta in (0, 1, 256, 65536):
                        eof_cases.append((offset, offset + count + delta, count, 0))
            eof_cases += [(0, 1000, 0, 7), (0xFFFFFFFE, 1, 3, 0)]
            for offset, end, count, op in eof_cases:
                lines.append(f"    DEFB 4\n    DEFW {offset & 65535},{offset >> 16},"
                             f"{end & 65535},{end >> 16}\n    DEFB {count},{op}")
                expected.append(int(op != 0 or count == 64 or (offset + count) & 0xFFFFFFFF == end))
            panel_cases = (
                (3, 0, 3, 1, 45, ("  1. e4        e5          ", "  2. Bc4                   ", " " * 27)),
                (3, 0, 2, 0, 45, ("  1. e2e4      e7e5        ", "  2. f1c4                  ")),
                (21, 9, 2, 1, 45, (" 10. e4        e5          ", " 11. Bc4                   ")),
                (202, 99, 2, 0, 60, ("100. e2e4      e7e5        ", "101. f1c4      e7e8q       ")),
            )
            for total, view_row, rows, san_mode, avail, texts in panel_cases:
                neg_rows = (-rows) & 0xFFFF
                lines.append(
                    f"    DEFB 5\n    DEFW {total},{view_row},{neg_rows}\n"
                    f"    DEFB {san_mode}\n    DEFW {avail}"
                )
                for row_idx, text in enumerate(texts):
                    assert len(text) == 27
                    expected += bytes((51 + row_idx * 6, 37, 7)) + text.encode("ascii")
                expected += bytes((1, 1))
            records = b"".join(bytes((0, 0)) + (p | (0x8000 if i == 1 else 0)).to_bytes(2, "little")
                               + bytes(11) for i, p in enumerate(PLIES))
            harness = "".join(f"{key} EQU {aliases[value]}\n" for key, value in fields.items())
            harness += (
                f"WS_TOTAL EQU {WS_TOTAL}\nWS_SAN_MODE EQU {WS_SAN_MODE}\n"
                f"WS_VIEW_VALID EQU {WS_VIEW_VALID}\nWS_VIEW_ROW EQU {WS_VIEW_ROW}\n"
                f"WS_NEG_ROWS EQU {WS_NEG_ROWS}\n"
            )
            harness += f"LOG_ADDR EQU {LOG_ADDR}\n" + INTERPRETER + OPS
            harness += "    DEFB " + ",".join(str(b) for b in records)
            harness += "\nscript:\n" + "\n".join(lines) + "\n    DEFB 0\n"
            logs = {}
            for kind in modules:
                logs[kind] = link_and_run(tmp, kind, modules[kind], harness,
                                         ("_note_find", "_panel_paint"),
                                         imports=("_chat_read_valid",),
                                         extra=(sans[kind] + "\nPUBLIC _chat_read_valid\n", copy_helpers()))
            assert logs["asm"] == logs["c"], f"{target}: C/ASM note or EOF mismatch"
            assert logs["asm"] == expected, f"{target}: independent note/EOF model mismatch"
            print(f"Note lookup/EOF/panel ASM vectors passed: {target} ({len(vectors)} lookups, {len(eof_cases)} reads, {len(panel_cases)} panel paints)")


if __name__ == "__main__":
    main()
