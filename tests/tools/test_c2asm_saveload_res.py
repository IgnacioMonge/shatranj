#!/usr/bin/env python3
"""Run the save and recovery entries of src/spectrum/saveload/saveload.c as
hand-written Z80 and as their C (SAVELOAD_RUN_ASM=0) on the three targets.

The overlay call is a stub: it logs the pair, the context and the text behind
the name and stamp pointers (the overwrite keeps both on its stack, where the
two builds differ), then sets its scripted result. STAGE also writes the new
stamp, which PUBLISH must receive."""

from __future__ import annotations

import itertools
import re
from pathlib import Path

from c2asm_calls import Case, Stub, check

ROOT = Path(__file__).resolve().parents[2]
CONTEXT = int(
    re.search(
        r"_spectrum_overlay_context EQU (0x[0-9A-Fa-f]+)",
        (ROOT / "asm/esxdos/overlay_loader.asm").read_text(),
    )[1],
    16,
)
ENTRIES = {
    "spectrum_saveload_write": "nb",
    "spectrum_saveload_read": "nb",
    "spectrum_saveload_overwrite": "nb",
    "spectrum_saveload_repair": "",
    "spectrum_saveload_erase": "h",
    "spectrum_recovery_read": "h",
    "spectrum_recovery_write": "h",
    "spectrum_recovery_capture": "fb",
    "spectrum_recovery_retire": "v",
}
FILE = {"Classic": 17, "Next": 10, "SpectraNext": 10}

# Context 0..1, 2..3 and 5..6 are pointers. One into the harness or its stack
# differs between the builds: the log has a mark and the three bytes behind it.
EXEC_BODY = f"""
    ld hl,({CONTEXT})
    call log_pointer
    ld hl,({CONTEXT + 2})
    call log_pointer
    ld a,({CONTEXT + 4})
    call log_a
    ld a,({CONTEXT + 5})
    ld hl,{CONTEXT + 6}
    bit 7,(hl)                          ; the stamp buffer, still empty
    call z,log_a
    ld a,(hl)
    call z,log_a
    ; STAGE returns the new stamp through context 5..6.
    ld a,(a_hl+1)
    cp 3
    jr nz,exec_done
    ld a,(a_hl)
    cp 0+STAGE_OVERLAY
    jr nz,exec_done
    ld hl,({CONTEXT + 5})
    ld b,9
    ld a,0x41
exec_stamp:
    ld (hl),a
    inc a
    inc hl
    djnz exec_stamp
exec_done:
"""
EXTRA = f"""
PUBLIC _spectrum_overlay_context
PUBLIC _spectrum_journal_pend
_spectrum_overlay_context EQU {CONTEXT}
_spectrum_journal_pend: DEFB 0
log_pointer:
    ld a,h
    cp 0x80
    jr nc,log_text
    call log_a
    ld a,l
    jp log_a
log_text:
    ld a,0x5c
    call log_a
    ld b,3
    jp log_block
game_name: DEFM "0169201"
    DEFB 0x30, 0
"""


def cases(label: str) -> list[Case]:
    out = []
    results = [(1, 0), (1, 1), (1, 0xFF), (0, 0), (0, 0xFF), (0x80, 0)]

    def call(result: tuple[int, int]) -> tuple[int, dict[str, bytes]]:
        return result[0] | 0x5500, {f"{CONTEXT + 4}": bytes([result[1]])}

    entries = dict(ENTRIES)
    if label == "SpectraNext":
        entries["spectrum_recovery_replay"] = "01"
    for name, shape in entries.items():
        for result in results:
            calls = [call(result)]
            if shape == "nb":
                if name.endswith("overwrite"):
                    continue
                init = {"_spectrum_journal_pend": b"\x00"} if name.endswith("read") else {}
                out.append(Case(name, stack=b"\x34\x12\x78\x56", init=init, calls=calls, callee=4))
            elif shape == "fb":
                for flags in (0, 0x81):
                    out.append(
                        Case(name, stack=bytes([flags, 0x21, 0x43]), calls=calls, callee=3)
                    )
            elif shape == "h":
                out += [Case(name, hl=hl, calls=calls) for hl in (0, 0x1234)]
            elif shape == "01":
                out += [Case(name, hl=0x9900 + b, calls=calls) for b in (0, 1)]
            else:
                out.append(Case(name, calls=calls, ret=0 if shape == "v" else 1))
    # R1: spectrum_saveload_read pre-settles armed NEW/partial (pend & 0x80 and
    # pend & 0x41) on Classic/Next via SAVELOAD entry 4 (HL=2), failing closed
    # if SAVELOAD leaves pend armed.
    for pend in (0x00, 0x40, 0x80, 0x81, 0xC0, 0xC1):
        for clear in (1, 0):
            need_settle = label != "SpectraNext" and (pend & 0x80) != 0 and (pend & 0x41) != 0
            settle_call = (1 | 0x5500, {"_spectrum_journal_pend": bytes([0 if clear else pend])})
            calls = ([settle_call] if need_settle else []) + (
                [] if (need_settle and not clear) else [call((1, 0))]
            )
            out.append(
                Case(
                    "spectrum_saveload_read",
                    stack=b"\x34\x12\x78\x56",
                    init={"_spectrum_journal_pend": bytes([pend])},
                    calls=calls,
                    callee=4,
                )
            )
    for chain in itertools.product([(1, 0), (1, 2), (0, 0)], repeat=4):
        out.append(
            Case(
                "spectrum_saveload_overwrite",
                # name is patched to the harness text below.
                stack=b"NN\x78\x56",
                calls=[call(result) for result in chain],
                callee=4,
            )
        )
    return out


MUTANTS = (
    (r"(ld\s+de,14)\s*\+\s*0x0200", r"\1+0x0100"),
    (r"dec\s+sp\s+pop\s+af", "pop af"),
    (r"(ld\s+h,)1(\s+ld\s+l,)", r"\g<1>2\2"),
    (r"sub\s+1\s", "sub 2\n"),
    (r"(ld\s+hl,-)10", r"\g<1>8"),
    (r"(_spectrum_overlay_context\+)5(\),hl)", r"\g<1>6\2"),
    (r"jr\s+nz,sl_staged", "jr sl_staged"),
    (r"(ld\s+hl,\s*23\s*\+\s*0x0)2(00)", r"\g<1>3\2"),
    (r"(sl_name:\s+ld\s+bc,)0", r"\g<1>1"),
    (r"(and\s+)0x41(\s+jr\s+z,sl_read_go)", r"\g<1>0x01\2"),
)


def main() -> None:
    import c2asm_calls

    plain = c2asm_calls.case_text

    def case_text(case: Case) -> str:
        return plain(case).replace("78,78,", "game_name % 256,game_name / 256,", 1)

    c2asm_calls.case_text = case_text
    check(
        "saveload",
        "src/spectrum/saveload/saveload.c",
        ("saveload_run_asm",),
        (
            "spectrum_saveload_run",
            *(e for e in (*ENTRIES, "spectrum_recovery_replay")),
        ),
        "-DSAVELOAD_RUN_ASM=0",
        stubs=lambda label: [
            Stub(
                "spectrum_overlay_exec_cached",
                "LH",
                body=EXEC_BODY.replace("STAGE_OVERLAY", str(FILE[label])),
            )
        ],
        watch=lambda label: [(f"{CONTEXT + 4}", 1), (f"{CONTEXT + 7}", 1), ("_spectrum_journal_pend", 1)],
        cases=cases,
        mutants=MUTANTS,
        extra=EXTRA,
        defines=("-DATLAS_PGN_TEXT", "-DNETCHESSZX_JOURNAL_HOOK"),
    )


if __name__ == "__main__":
    main()
