#!/usr/bin/env python3
"""AY cue table and sequencer (asm/spectrum/audio.asm).

Checks the palette's shape against the design (short, mid-range, decaying
notes in AUDIO_CUE_* order) and runs the production engine on a Z80: each
cue's first note at once, the next one when FRAMES reaches its due frame
(a second step in the same frame plays nothing), the rest of a cue dropped
when the steps come 32 frames late, nothing while SOUND is OFF. The
Classic build runs it again as a 48K: the same sequence and no AY write,
each note a beep of about 25 ms at its pitch, timed before it, black
border, speaker low after. SpectraNext probes the AY on each cue: when R11
reads back it plays the AY, when it reads the floating bus it beeps.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

from asm_harness import (
    ROOT,
    assemble_vector,
    execute_vector,
    required_tool,
    symbol_address,
)

sys.path.insert(0, str(ROOT / "tools"))
from audio_sampler import (  # noqa: E402
    BEEP_UNITS,
    CLOCKS,
    cue_seconds,
    parse_cues,
    render,
)

HARNESS = """SECTION code_user
FRAMES EQU 0x5c78
test_start:
    ld sp, 0xff00
    ld hl, test_log
    ld (test_log_ptr), hl
    ld a, 0xf8                          ; the due frame wraps past 255
    ld (FRAMES), a
    xor a
test_cue:
    push af
    ld l, a
    call _spectrum_audio_cue
test_log_step:
    call test_log_state
    ld a, (audio_next + 1)
    or a
    jr z, test_cue_done
    ld hl, FRAMES                       ; one frame, stepped twice
    inc (hl)
    call _spectrum_audio_step
    call _spectrum_audio_step
    jr test_log_step
test_cue_done:
    pop af
    inc a
    cp CUES
    jr nz, test_cue
    ; Late: MATE's second step comes 32 frames after its due frame.
    ld l, 2
    call _spectrum_audio_cue
    ld hl, FRAMES
    ld a, (audio_due)
    add a, 31
    ld (hl), a
    call _spectrum_audio_step           ; 31 late: plays the second note
    call test_log_state
    ld hl, FRAMES
    ld a, (audio_due)
    add a, 32
    ld (hl), a
    call _spectrum_audio_step           ; 32 late: drops the rest
    call test_log_state
    ; SOUND OFF: a cue leaves the sequencer idle.
    ld a, 1
    ld (_netchesszx_audio_mute), a
    ld l, 0
    call _spectrum_audio_cue
    call test_log_state
    ; Mid-cue mute: start MATE, mute before note 2 is due, step drops the rest;
    ; unmuting later still plays MOVE.
    xor a
    ld (_netchesszx_audio_mute), a
    ld l, 2
    call _spectrum_audio_cue
    ld a, 1
    ld (_netchesszx_audio_mute), a
    ld hl, FRAMES
    ld a, (audio_due)
    ld (hl), a
    call _spectrum_audio_step           ; muted mid-cue: drops remaining notes
    call test_log_state
    xor a
    ld (_netchesszx_audio_mute), a
    ld l, 0
    call _spectrum_audio_cue
    call test_log_state
    xor a
    ld (test_result), a
test_done:
    jp test_done

; Logs the due frame and the next note's address.
test_log_state:
    ld hl, (test_log_ptr)
    ld a, (audio_due)
    ld (hl), a
    inc hl
    ld de, (audio_next)
    ld (hl), e
    inc hl
    ld (hl), d
    inc hl
    ld (test_log_ptr), hl
    ret

test_result: DEFB 0xff
test_log_ptr: DEFW 0
_netchesszx_audio_mute: DEFB 0
_spectrum_classic_128k: DEFB 0          ; a 48K for NETCHESSZX_CLASSIC_BOOT

; The port vector calls these in place of the OUTs: each speaker write,
; then the due frame the beep's end finds, and a count of AY writes.
test_out_end:
    call test_out
    push af
    ld a, (audio_due)
    call test_out
    pop af
    ret
test_out:
    push hl
    ld hl, (test_out_ptr)
    ld (hl), a
    inc hl
    ld (test_out_ptr), hl
    pop hl
    ret
test_ay_write:
    push hl
    ld hl, test_ay_writes
    inc (hl)
    pop hl
    ret

test_out_ptr: DEFW test_beeps
test_ay_writes: DEFB 0
"""


def header_ids(path: str, pattern: str) -> dict[str, int]:
    text = (ROOT / path).read_text(encoding="ascii")
    return {
        name.lower(): int(value)
        for name, value in re.findall(pattern, text, re.MULTILINE)
    }


def test_palette(cues) -> None:
    ids = header_ids(
        "src/spectrum/platform/audio.h", r"^#define AUDIO_CUE_(\w+) (\d+)u$"
    )
    assert [name for name, _, _ in cues] == sorted(ids, key=ids.get), ids
    # finish_applied_move rings the board's check state as the cue.
    board = header_ids(
        "src/spectrum/board/board.h", r"^#define SPECTRUM_BOARD_(CHECK(?:_NONE)?) (\d+)u$"
    )
    assert board == {"check_none": ids["move"], "check": ids["check"]}, board
    # GUI_LOG (OFFER, CHAT) and THEME's switch (MOVE) keep copies of the ids.
    for path in ("asm/overlay/gui_log/entry_gui_log.asm", "asm/spectrum/taboption.asm"):
        copies = header_ids(path, r"^audio_cue_(\w+) EQU (\d+)")
        assert copies == {name: ids[name] for name in copies} and copies, (path, copies)
    for name, envelope, words in cues:
        assert 1 <= envelope <= 15, name
        assert 1 <= len(words) <= 4, name
        assert words[-1][1] == 0 and all(1 <= gap <= 15 for _, gap in words[:-1]), name
        for period, _ in words:
            # Mid-range only: no high beeps (about 330 Hz to 1.1 kHz).
            assert 100 <= period <= 400, (name, period)
        for clock in CLOCKS.values():
            assert cue_seconds(envelope, words, clock) <= 0.65, name
        samples = render(envelope, words, CLOCKS["128k"])
        assert max(samples) > 0 and samples[-1] == 0, name


CLASSIC = ("NETCHESSZX_CLASSIC_BOOT",)
SPECTRANEXT = ("NETCHESSZX_SPECTRANEXT",)


def run_engine(
    cues, defines=(), log_ports=False, bus="0xff"
) -> tuple[bytes, str, int]:
    """Runs the harness on audio.asm: RAM, map and T states taken."""
    source = (ROOT / "asm/spectrum/audio.asm").read_text(encoding="ascii")
    # SpectraNext's AY probe reads R11 back: "e" models an AY, which returns
    # the value written, 0xff a 48K's idle floating bus.
    source = source.replace("in d, (c)", f"ld d, {bus}", 1)
    source = source.replace("in a, (c)", f"ld a, {bus}", 1)
    # One module with the harness: its locals are the sequencer state.
    for name in ("_netchesszx_audio_mute", "_spectrum_classic_128k"):
        source = source.replace(f"EXTERN {name}\n", "", 1)
    if log_ports:
        source = source.replace(
            "out (0xfe), a                       ; speaker low", "call test_out_end"
        )
        source = source.replace("out (0xfe), a", "call test_out")
        source = source.replace("audio_reg:\n", "audio_reg:\n    jp test_ay_write\n")
    with tempfile.TemporaryDirectory() as directory:
        harness = Path(directory) / "audio_vector.asm"
        harness.write_text(
            f"CUES EQU {len(cues)}\n"
            + HARNESS
            + source
            + "SECTION bss_user\ntest_log: DEFS 512\ntest_beeps: DEFS 2048\n",
            encoding="ascii",
        )
        binary = Path(directory) / "audio.bin"
        symbols = assemble_vector(
            required_tool("z80asm"), harness, [], binary, list(defines)
        )
        result, out, _, _, _ = execute_vector(
            required_tool("z88dk-ticks"), binary, symbols, counter=4000000
        )
        ram = binary.with_suffix(".ram").read_bytes()
    assert result == 0, result
    return ram, symbols, int(out.splitlines()[-1])


def check_sequence(cues, ram: bytes, symbols: str) -> None:
    addr = lambda name: symbol_address(symbols, name)  # noqa: E731
    def state(due: int, note: int) -> bytes:
        return bytes((due,)) + note.to_bytes(2, "little")

    expected = bytearray()
    frames, due = 0xF8, 0
    offsets = ram[addr("audio_cue_offsets") : addr("audio_cue_offsets") + len(cues)]
    starts = []
    for (_, envelope, words), offset in zip(cues, offsets):
        assert ram[addr("audio_cues") + offset] == envelope
        note = addr("audio_cues") + offset + 1
        starts.append(note)
        for _, gap in words:
            note += 2  # the pointer past the note just played
            if not gap:
                # The last note: idle (high byte 0), due frame unchanged.
                expected += state(due, note & 0xFF)
                break
            due = (frames + gap) & 0xFF
            for _ in range(gap):  # one state per frame until the due one
                expected += state(due, note)
                frames += 1
    # MATE again: its second step 31 frames late still plays the second
    # note, the next one 32 frames late drops the rest; OFF changes nothing.
    mate, (_, first_gap), (_, second_gap) = starts[2], *cues[2][2][:2]
    move_start = starts[0]
    late = (frames + first_gap + 31 + second_gap) & 0xFF
    expected += state(late, mate + 4) + state(late, (mate + 4) & 0xFF) * 2
    # Mid-cue mute: MATE plays note 1 (due = late_frames + first_gap), then
    # muted step on due drops remaining notes (H = 0); unmuted MOVE plays
    # its first note and arms note 2.
    mid_due = (late + 32 + first_gap) & 0xFF
    move_due = (mid_due + cues[0][2][0][1]) & 0xFF
    expected += state(mid_due, (mate + 2) & 0xFF)
    expected += state(move_due, move_start + 2)
    log = ram[addr("test_log") : addr("test_log") + len(expected) + 3]
    assert log == expected + bytes(3), (log.hex(), expected.hex())


def test_engine(cues) -> None:
    ram, symbols, ay_ticks = run_engine(cues)
    check_sequence(cues, ram, symbols)
    played = [period for _, _, words in cues for period, _ in words]
    played += [period for period, _ in cues[2][2][:2]]  # MATE's late run
    played += [cues[2][2][0][0], cues[0][2][0][0]]  # mid-cue mute MATE note 1 + unmuted MOVE
    # The AY build writes four registers a cue (9 palette + late MATE + muted
    # MATE + unmuted MOVE = 12; OFF writes none) and three a note, and never
    # the speaker. SpectraNext on a host with an AY plays the same, after two
    # probe writes a cue.
    for defines, bus, probes in (((), "0xff", 0), (SPECTRANEXT, "e", 2)):
        ram, symbols, _ = run_engine(cues, defines, log_ports=True, bus=bus)
        check_sequence(cues, ram, symbols)
        writes = ram[symbol_address(symbols, "test_ay_writes")]
        assert writes == (4 + probes) * 12 + 3 * len(played), (defines, writes)
        assert ram[symbol_address(symbols, "test_beeps")] == 0, defines
    for defines, probes in ((CLASSIC, 0), (SPECTRANEXT, 2)):
        test_beeper(cues, played, ay_ticks, defines, probes)


def test_beeper(cues, played, ay_ticks, defines, probes) -> None:
    # A 48K: the same sequence, each played note a beep instead.
    ram, symbols, beep_ticks = run_engine(cues, defines)
    check_sequence(cues, ram, symbols)
    seconds = (beep_ticks - ay_ticks) / len(played) / 3500000
    assert 0.024 <= seconds <= 0.027, (defines, seconds)
    # The 48K writes no AY register but SpectraNext's probe. Each note
    # toggles the speaker from low with the border black, in half periods
    # of period / 2 steps until 25 ms run out, and leaves it low with the
    # next note already timed.
    ram, symbols, _ = run_engine(cues, defines, log_ports=True)
    writes = ram[symbol_address(symbols, "test_ay_writes")]
    assert writes == probes * 12, (defines, writes)
    frames, due, timeline = 0xF8, 0, []
    for _, _, words in cues:
        for period, gap in words:
            due = (frames + gap) & 0xFF if gap else due
            timeline.append((period, due))
            frames += gap
    (first, first_gap), (second, second_gap) = cues[2][2][:2]
    late_due = (frames + first_gap + 31 + second_gap) & 0xFF
    mid_due = (late_due + 32 + first_gap) & 0xFF
    move_due = (mid_due + cues[0][2][0][1]) & 0xFF
    timeline += [
        (first, (frames + first_gap) & 0xFF),
        (second, late_due),
        (first, mid_due),
        (cues[0][2][0][0], move_due),
    ]
    expected = bytearray()
    for period, due in timeline:
        flips = BEEP_UNITS // (period // 2) + 1
        expected += bytes((0x10, 0) * flips)[:flips] + bytes((0, due))
    beeps = symbol_address(symbols, "test_beeps")
    log = ram[beeps : beeps + len(expected) + 1]
    assert log == expected + bytes(1), (defines, log.hex(), expected.hex())


def main() -> None:
    cues = parse_cues()
    test_palette(cues)
    test_engine(cues)
    print(
        f"AY cues: {len(cues)} motifs, palette bounds, Z80 sequencer, 48K"
        " beeper and SpectraNext AY probe passed"
    )


if __name__ == "__main__":
    main()
