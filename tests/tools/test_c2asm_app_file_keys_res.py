#!/usr/bin/env python3
"""Compare the file-key and note ports of src/spectrum/app/app.c, C and ASM.

app.c is compiled with the production resident flags twice: with the
hand-written Z80 of setup_review_key(), fileui_process_key() and
note_store() (APP_FILE_KEYS_ASM=1, plus the session_fact_* entries and the
app_submit_game_active() accessor that note_store() reads the game state
through, linked as real code and left out of the ASM size) and with their
C reference (APP_FILE_KEYS_ASM=0). Both run under the harness of
c2asm_calls.Family. Every callee is a stub that logs, in call order,
its index, its arguments (the text behind text arguments, the journal
record byte for byte), the variables (review_reason_shown, confirm_action,
the session state, spectrum_stj_info) and the first bytes of local_input,
where the note text is edited in place; the I/O stubs return scripted
results and the rest return with the registers and flags scrambled. After
each call a scripted variable may change, so a read moved across a call
shows up. A case passes when both logs, the result, the final state, SP, IX
and IY match, no logged callee sees a deeper stack under the ASM (per
call), and the ASM reaches no deeper overall (0xA5 sentinels).

Cases: every key the C tells apart, with and without a pending erase
confirmation and a shown reason; every result of each I/O callee in turn
(confirm alias, erase, browser key, study run, browser refresh, journal
append); every study result bit pattern; note texts of length 0, 1, 2, 31,
32 (the maximum), 33 and more, with leading and trailing blanks, at the
note limit and around it, with the game active, over or neither.

A second pass marks every label and conditional branch of both versions;
every marker must be reached. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run.
"""

from __future__ import annotations

import random
import re

from c2asm_calls import (
    FACT_STORAGE,
    LI_ADDR,
    Family,
    Layout,
    pair_harness,
    pair_stub_text,
)
from c2asm_vectors import Vector

ENTRIES = ("setup_review_key", "fileui_process_key", "note_store")
RETURNS = (0, 1, 0)
# The accessor comes last, in front of the session facts, so its bytes can
# be taken off the ASM size.
ACCESSOR = "app_submit_game_active"
NATIVE = ENTRIES + (ACCESSOR,)
STATE_SIZE = 16
INFO_SIZE = 32
LI_SIZE = 56
LAYOUT = Layout(
    variables=(
        ("_review_reason_shown", 1),
        ("_confirm_action", 1),
        ("_netchesszx_session_state", STATE_SIZE),
        ("_spectrum_stj_info", INFO_SIZE),
        ("_setup_restart_requested", 1),
    ),
    args=1,
    li=LI_SIZE,
    data=0,
    queue=4,
    mut_pairs=16,
)
REASON, CONFIRM = 0, 1
ACTIVE, OVER = 2 + 11, 2 + 12
NOTES = 2 + STATE_SIZE + 23
BATCH = 50

STUBS = (
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_netchesszx_confirm_key_alias", "L", "q"),
    ("_fileui_erase_selected", "", "q"),
    ("_setup_review_fail", "", "v"),
    ("_setup_review_close", "", "v"),
    ("_spectrum_fileui_send_key", "SB", "q"),
    ("_spectrum_gui_set_status", "TEXT", "v"),
    ("_spectrum_fileui_selected_name", "", "v"),
    ("_spectrum_study_run", "HL", "q"),
    ("_spectrum_board_reset", "", "v"),
    ("_spectrum_gui_reset_logs", "", "v"),
    ("_spectrum_setup_redraw", "", "v"),
    ("_spectrum_gui_set_input", "TEXT", "v"),
    ("_spectrum_setup_review", "L", "v"),
    ("_notify_error", "TEXT", "v"),
    ("_fileui_io_error", "", "v"),
    ("_suppress_current_key", "", "v"),
    ("_about_restore_game", "", "v"),
    ("_local_load_game", "HL", "v"),
    ("_fileui_save_selected", "", "v"),
    ("_fileui_overwrite_prompt", "", "v"),
    ("_spectrum_journal_note", "REC", "q"),
    ("_spectrum_gui_add_chat", "CHAT", "v"),
)
LOAD = "    ld a,(hl)\n    inc hl\n    ld h,(hl)\n    ld l,a\n"
ARGUMENTS = {
    "": "",
    "L": "    ld a,l\n    call log_a\n",
    "HL": "    call log_hl\n",
    "TEXT": "    call log_str\n",
    # One caller-cleared stack byte.
    "SB": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n    ld a,(hl)\n    call log_a\n",
    # The journal record: its address and 36 bytes (length, 0x81, 32 text).
    "REC": "    call log_hl\n    ld b,36\n    call log_block\n",
    # (who, text): the stack byte, then the text pointer and its text.
    "CHAT": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n    ld a,(hl)\n"
    "    call log_a\n    inc hl\n" + LOAD + "    call log_hl\n    call log_str\n",
}
RESULTS = {"v": "    jp scramble\n", "q": "    jp stub_queue\n"}
EXTRA = (
    FACT_STORAGE
    + """_netchesszx_local_color: DEFS 1
_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0
; The failure exit of fileui_save_selected (test_c2asm_file_save_res.py). Its
; return address, one word more than the C uses, is left out of the stack check.
fss_fail:
    pop hl
    ld (fss_return),hl
    call _about_restore_game
    ld hl,_spectrum_app_overlay_load_error
    call _notify_error
    ld hl,(fss_return)
    jp (hl)
fss_return: DEFW 0
"""
)


def keys_harness(cover: bool, entries) -> str:
    return pair_harness(
        LAYOUT,
        cover,
        entries,
        RETURNS,
        BATCH,
        log_size=2400,
        depth_size=24,
        frame_size=2,
        extra=EXTRA,
    )


class FileKeysFamily(Family):
    """The ASM size and branch count without the linked accessor."""

    ACCESSOR_BYTES = 4

    def run_target(self, label, defines, native, reference, inputs, tmp):
        body = native[
            native.index(f"_{ACCESSOR}:") : native.index("_session_app_facts:")
        ]
        assert re.fullmatch(
            rf"_{ACCESSOR}:\s+ld\s+hl,\s*\(_netchesszx_session_state\s*\+\s*11\)\s+ret\s*",
            body,
        ), (label, "accessor body changed", body)
        branches, markers, asm_size, c_size = super().run_target(
            label, defines, native, reference, inputs, tmp
        )
        # Per function: from its entry to the next one (C literals included).
        names = [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"]
        address = Vector(
            tmp, f"{self.name}_sizes", self.text(native, reference), names
        ).address
        asm_ends = [f"_{n}" for n in NATIVE[1:]]
        c_ends = [f"_ref_{n}" for n in ENTRIES[1:]] + ["reference_end"]
        print(
            f"     {label}: "
            + "; ".join(
                f"{n} ASM {address(a) - address('_' + n)} B, "
                f"C {address(c) - address('_ref_' + n)} B"
                for n, a, c in zip(ENTRIES, asm_ends, c_ends)
            )
        )
        # Its entry label is one marker.
        return branches - 1, markers, asm_size - self.ACCESSOR_BYTES, c_size


# --- Cases -------------------------------------------------------------------

KEYS = (0x00, 0x8A, 0x91, 0x90, 0x92, 0x8B, 0x0D, 0x20, ord("y"), ord("n"), 0xFF)
SEND = (0, 1, 2, 3, 4, 0x80, 0xFD, 0xFE, 0xFF)
ERASE = (0, 1, 3, 0x80, 0xFE, 0xFF)
ALIAS = (ord("y"), ord("n"), ord("Y"), 0, 0xF9)
CONFIRMS = (10, 10, 0, 9, 11, 0x8A)
REASONS = (0, 1, 0x80)
STUDY = tuple(range(16)) + (0x10, 0x1F, 0x80, 0x8B, 0xF2, 0xFF)
NOTE_COUNTS = (0, 1, 0x3F, 0x40, 0x41, 0x80, 0xFF)
PRINTABLE = bytes(range(0x21, 0x7F))
MUT_TARGETS = (REASON, CONFIRM, ACTIVE, OVER, NOTES)


def mutations(rng: random.Random) -> list[tuple[int, int, int]]:
    if rng.random() < 0.5:
        return []
    return [
        (call, rng.choice(MUT_TARGETS), rng.choice((0x01, 0x80, 0xFF, 0x0B)))
        for call in range(LAYOUT.mut_pairs)
        if rng.random() < 0.25
    ]


def note_text(rng: random.Random, length: int, lead=0, trail=0, high=False) -> bytes:
    body = max(length - lead - trail, 0)
    chars = bytes(rng.choice(PRINTABLE) for _ in range(body))
    if high and chars:
        chars = bytes(c | (0x80 if rng.random() < 0.3 else 0) for c in chars)
    return (b" " * lead + chars + b" " * trail)[:length]


def case(
    rng,
    kind,
    key=0,
    reason=0,
    confirm=0,
    active=1,
    over=0,
    notes=0,
    queue=b"",
    text=b"",
    cpu=0,
    offset=9,
    mut=None,
) -> bytes:
    state = bytearray(rng.randrange(256) for _ in range(STATE_SIZE))
    state[11], state[12] = active, over
    info = bytearray(rng.randrange(256) for _ in range(INFO_SIZE))
    info[23] = notes
    li = bytearray(rng.randrange(256) for _ in range(LI_SIZE))
    hl = rng.randrange(256) << 8 | key
    if kind == 2:
        assert offset + len(text) < LI_SIZE
        li[offset : offset + len(text) + 1] = text + b"\0"
        hl = LI_ADDR + offset
    queue = (bytes(queue) + bytes(rng.randrange(256) for _ in range(4)))[:4]
    return LAYOUT.record(
        kind,
        hl,
        bytes((rng.randrange(256),)),
        {
            "_review_reason_shown": reason,
            "_confirm_action": confirm,
            "_netchesszx_session_state": int.from_bytes(state, "little"),
            "_spectrum_stj_info": int.from_bytes(info, "little"),
            "_setup_restart_requested": cpu,
        },
        li=bytes(li),
        queue=queue,
        mut=mutations(rng) if mut is None else mut,
    )


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    out = []
    # setup_review_key: the erase confirmation, every alias and erase result.
    for reason in REASONS:
        for alias in ALIAS:
            for erase in ERASE:
                out.append(
                    (
                        f"review confirm r{reason:x} a{alias:x} e{erase:x}",
                        case(
                            rng,
                            0,
                            key=rng.choice(KEYS),
                            reason=reason,
                            confirm=10,
                            queue=(alias, erase),
                            mut=[],
                        ),
                    )
                )
    # setup_review_key: every key and browser result without a confirmation.
    for confirm in CONFIRMS[2:]:
        for key in KEYS:
            for send in SEND:
                out.append(
                    (
                        f"review c{confirm:x} k{key:x} s{send:x}",
                        case(
                            rng,
                            0,
                            key=key,
                            reason=rng.choice(REASONS),
                            confirm=confirm,
                            queue=(send, 0),
                            mut=[],
                        ),
                    )
                )
    # setup_review_key: a game picked, every study result.
    for study in STUDY:
        for reason in (0, 1):
            out.append(
                (
                    f"review load st{study:x} r{reason}",
                    case(
                        rng,
                        0,
                        key=0x20,
                        reason=reason,
                        confirm=0,
                        queue=(1, study),
                        mut=[],
                    ),
                )
            )
    # fileui_process_key: every key and browser result, refresh both ways.
    for key in KEYS:
        for send in SEND:
            for refresh in (0, 1, 0x80):
                out.append(
                    (
                        f"file k{key:x} s{send:x} f{refresh:x}",
                        case(
                            rng,
                            1,
                            key=key,
                            confirm=rng.choice(CONFIRMS),
                            cpu=4 if refresh == 1 else 0,
                            queue=(send, refresh),
                            mut=[],
                        ),
                    )
                )
    # note_store: the game state, the note limit and the journal result.
    for active, over in ((0, 0), (1, 0), (0, 1), (1, 1), (0x80, 0), (0, 0x80)):
        for notes in NOTE_COUNTS:
            for journal in (0, 1, 0x80):
                out.append(
                    (
                        f"note a{active:x} o{over:x} n{notes:x} j{journal:x}",
                        case(
                            rng,
                            2,
                            active=active,
                            over=over,
                            notes=notes,
                            queue=(journal,),
                            text=note_text(rng, rng.randrange(1, 9)),
                            mut=[],
                        ),
                    )
                )
    # note_store: every length to past the maximum, blanks at either end.
    for length in (0, 1, 2, 3, 4, 5, 15, 16, 17, 30, 31, 32, 33, 34, 35, 40, 46):
        for lead, trail in ((0, 0), (1, 0), (0, 1), (2, 3), (3, 2)):
            for journal in (0, 1):
                for offset in (9, 9, 10):
                    if offset + length >= LI_SIZE:
                        continue
                    out.append(
                        (
                            f"note l{length} b{lead}/{trail} j{journal} o{offset}",
                            case(
                                rng,
                                2,
                                active=1,
                                notes=rng.choice((0, 0x3F)),
                                queue=(journal,),
                                text=note_text(
                                    rng,
                                    length,
                                    min(lead, length),
                                    min(trail, max(length - lead, 0)),
                                ),
                                offset=offset,
                                mut=[],
                            ),
                        )
                    )
    # note_store: the note count is read again after the journal append.
    for value in (0x01, 0x80, 0xFF):
        out.append(
            (
                f"note count mutated x{value:x}",
                case(
                    rng,
                    2,
                    active=1,
                    notes=5,
                    queue=(1,),
                    text=note_text(rng, 7),
                    mut=[(0, NOTES, value)],
                ),
            )
        )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(1500):
        kind = rng.randrange(3)
        if kind == 2:
            length = rng.choice((0, 1, 2, 31, 32, 33, rng.randrange(46)))
            record = case(
                rng,
                2,
                active=rng.choice((0, 1, 0x80)),
                over=rng.choice((0, 0, 1)),
                notes=rng.choice(NOTE_COUNTS + (rng.randrange(256),)),
                queue=(rng.choice((0, 1, 0x80, rng.randrange(256))),),
                text=note_text(
                    rng,
                    length,
                    rng.randrange(3),
                    rng.randrange(3),
                    high=rng.random() < 0.2,
                ),
                offset=rng.choice((9, 10, 9)),
            )
        else:
            first = rng.choice(SEND + ALIAS + (rng.randrange(256),))
            second = rng.choice(ERASE + STUDY + (0, 1, rng.randrange(256)))
            record = case(
                rng,
                kind,
                key=rng.choice(KEYS + (rng.randrange(256),)),
                reason=rng.choice(REASONS),
                confirm=rng.choice(CONFIRMS),
                queue=(first, second, rng.randrange(256)),
            )
        result.append((f"random-{n}", record))
    # Mixed order: the mutant probe (the first batches) then covers every kind.
    rng.shuffle(result)
    # Every study result leads, so the probe also holds each of them.
    result.sort(key=lambda item: not item[0].startswith("review load"))
    return result


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    # setup_review_key
    (
        "reason test",
        r"(ld\s+a,\(_review_reason_shown\)\s+or\s+a\s+)jr\s+z,srk_confirm",
        r"\1jr nz,srk_confirm",
    ),
    (
        "reason cleared",
        r"(push\s+hl\s+)xor\s+a(\s+ld\s+\(_review_reason_shown\),a)",
        r"\1ld a,2\2",
    ),
    (
        "reason notice",
        r"(ld\s+\(_review_reason_shown\),a\s+ld\s+hl,)0x0002",
        r"\g<1>0x0003",
    ),
    (
        "key kept",
        r"(call\s+_spectrum_gui_notify_msg\s+)pop\s+hl(\s+srk_confirm:)",
        r"\1pop de\2",
    ),
    ("confirm value", r"cp\s+10", "cp 11"),
    ("confirm test", r"jr\s+nz,srk_key", "jr z,srk_key"),
    (
        "confirm cleared",
        r"xor\s+a(\s+ld\s+\(_confirm_action\),a\s+call\s+_netchesszx_confirm_key_alias)",
        r"ld a,1\1",
    ),
    ("yes key", r"cp\s+0x79", "cp 0x59"),
    ("yes test", r"jr\s+nz,srk_select", "jr z,srk_select"),
    (
        "erase io",
        r"(call\s+_fileui_erase_selected\s+ld\s+a,l\s+)cp\s+0xfe",
        r"\1cp 0xfd",
    ),
    ("erase io test", r"(cp\s+0xfe\s+)jr\s+z,srk_io(\s+inc\s+a)", r"\1jr nz,srk_io\2"),
    ("erase fail", r"jp\s+z,_setup_review_fail", "jp nz,_setup_review_fail"),
    ("select notice", r"(srk_select:\s+ld\s+hl,)0x0002", r"\g<1>0x0033"),
    (
        "select done",
        r"(srk_select:\s+ld\s+hl,0x0002\s+call\s+_spectrum_gui_notify_msg\s+)jp\s+_suppress_current_key",
        r"\1ret",
    ),
    ("close key", r"cp\s+0x8a(\s+jp\s+z,_setup_review_close)", r"cp 0x8b\1"),
    ("menu file key", r"cp\s+0x91(\s+jp\s+z,_setup_review_close)", r"cp 0x90\1"),
    (
        "browser key",
        r"(jp\s+z,_setup_review_close\s+)push\s+af(\s+inc\s+sp\s+call\s+_spectrum_fileui_send_key)",
        r"\1push hl\2",
    ),
    ("erase action", r"cp\s+3(\s+jp\s+z,afk_erase)", r"cp 2\1"),
    ("erase action test", r"jp\s+z,afk_erase", "jp nz,afk_erase"),
    ("load action", r"(jp\s+z,afk_erase\s+)dec\s+a", r"\1inc a"),
    ("io action", r"cp\s+0xfd(\s+jr\s+z,srk_io)", r"cp 0xfc\1"),
    ("fail action", r"cp\s+0xfe(\s+jp\s+nz,_suppress_current_key)", r"cp 0xfd\1"),
    (
        "fail done",
        r"(call\s+_setup_review_fail\s+)jp\s+_suppress_current_key",
        r"\1ret",
    ),
    ("study text", r"(srk_load:\s+ld\s+hl,)srk_validating", r"\1srk_empty"),
    (
        "study order",
        r"call\s+_spectrum_fileui_selected_name(\s+call\s+_spectrum_study_run)",
        r"call _spectrum_board_reset\1",
    ),
    ("study kept", r"(call\s+_spectrum_study_run\s+)ld\s+a,l", r"\1ld a,h"),
    ("loaded bit", r"rra(\s+jr\s+nc,srk_loaded)", r"rla\1"),
    ("loaded test", r"jr\s+nc,srk_loaded", "jr c,srk_loaded"),
    ("input text", r"ld\s+hl,srk_empty", "ld hl,srk_validating"),
    ("reopen bit", r"bit\s+3,a", "bit 2,a"),
    ("reopen test", r"jr\s+nz,srk_reopen", "jr z,srk_reopen"),
    ("keys notice", r"ld\s+l,0x33", "ld l,0x34"),
    ("keep error bit", r"bit\s+1,a(\s+ld\s+l,0x33)", r"bit 0,a\1"),
    (
        "keep error test",
        r"(ld\s+l,0x33\s+)call\s+z,_spectrum_gui_notify_msg",
        r"\1call nz,_spectrum_gui_notify_msg",
    ),
    ("reopen keep error", r"(srk_reopen:\s+bit\s+)1,a", r"\g<1>2,a"),
    ("reopen key", r"ld\s+l,0(\s+call\s+_spectrum_setup_review)", r"ld l,1\1"),
    (
        "overlay bit",
        r"bit\s+2,a(\s+ld\s+hl,_spectrum_app_overlay_load_error)",
        r"bit 3,a\1",
    ),
    ("overlay test", r"call\s+nz,_notify_error", "call z,_notify_error"),
    ("reason mask", r"and\s+3(\s+cp\s+2)", r"and 7\1"),
    ("reason value", r"(and\s+3\s+)cp\s+2", r"\1cp 1"),
    ("reason set test", r"jr\s+z,srk_reason_set", "jr nz,srk_reason_set"),
    ("io reason", r"(srk_reason_set:\s+)ld\s+a,1", r"\1ld a,2"),
    ("io notice", r"call\s+_fileui_io_error", "call _setup_review_close"),
    (
        "close test",
        r"(cp\s+0x8a\s+)jp\s+z,_setup_review_close",
        r"\1jp nz,_setup_review_close",
    ),
    (
        "menu file test",
        r"(cp\s+0x91\s+)jp\s+z,_setup_review_close",
        r"\1jp nz,_setup_review_close",
    ),
    ("load test", r"jr\s+z,srk_load", "jr nz,srk_load"),
    ("io test", r"(cp\s+0xfd\s+)jr\s+z,srk_io", r"\1jr nz,srk_io"),
    ("fail test", r"jp\s+nz,_suppress_current_key", "jp z,_suppress_current_key"),
    ("reopen notice", r"ld\s+hl,0x0002(\s+bit\s+3,a)", r"ld hl,0x0003\1"),
    (
        "reopen keep error test",
        r"(srk_reopen:\s+bit\s+1,a\s+)call\s+z,_spectrum_gui_notify_msg",
        r"\1call nz,_spectrum_gui_notify_msg",
    ),
    (
        "overlay text",
        r"(bit\s+2,a\s+ld\s+hl,)_spectrum_app_overlay_load_error",
        r"\1srk_empty",
    ),
    ("reason clear", r"xor\s+a(\s+jr\s+srk_reason)", r"ld a,2\1"),
    ("study status", r'DEFM\s+"VALIDATING GAME\.\.\."', 'DEFM "VALIDATING GAME.."'),
    # fileui_process_key
    ("no key", r"(ld\s+a,l\s+or\s+a\s+)jr\s+z,afk_one", r"\1jr nz,afk_one"),
    ("file close key", r"cp\s+0x8a(\s+jr\s+z,afk_close)", r"cp 0x8b\1"),
    ("file menu keys", r"and\s+0xfe(\s+cp\s+0x90)", r"and 0xff\1"),
    ("file menu value", r"cp\s+0x90", "cp 0x92"),
    ("file key restored", r"(jr\s+z,afk_close\s+)ld\s+a,l(\s+push\s+af)", r"\1nop\2"),
    ("fail exit", r"(afk_fail:\s+)call\s+fss_fail", r"\1nop"),
    ("file fail test", r"jr\s+z,afk_fail", "jr nz,afk_fail"),
    ("file load value", r"sub\s+2(\s+jr\s+z,afk_load)", r"sub 1\1"),
    ("file load test", r"jr\s+z,afk_load", "jr nz,afk_load"),
    ("file save test", r"jr\s+z,afk_save", "jr nz,afk_save"),
    ("file erase test", r"jr\s+z,afk_erase", "jr nz,afk_erase"),
    ("file overwrite test", r"jr\s+nz,afk_done(\s+call\s+_fileui_overwrite_prompt)", r"jr z,afk_done\1"),
    ("erase confirm", r"ld\s+a,10", "ld a,9"),
    ("erase notice", r"ld\s+hl,0x012d", "ld hl,0x012e"),
    ("save selected", r"call\s+_fileui_save_selected", "call _fileui_overwrite_prompt"),
    ("overwrite prompt", r"call\s+_fileui_overwrite_prompt", "call _fileui_save_selected"),
    (
        "load order",
        r"(afk_load:\s+)call\s+_about_restore_game(\s+call\s+_spectrum_fileui_selected_name)",
        r"\1call _suppress_current_key\2",
    ),
    ("file done", r"(afk_done:\s+)call\s+_suppress_current_key", r"\1nop"),
    ("file result", r"(afk_one:\s+)ld\s+l,1", r"\1ld l,0"),
    (
        "close no suppress",
        r"(afk_close:\s+call\s+_about_restore_game\s+)jr\s+afk_one",
        r"\1jr afk_done",
    ),
    ("file close test", r"(cp\s+0x8a\s+)jr\s+z,afk_close", r"\1jr nz,afk_close"),
    ("file menu test", r"(cp\s+0x90\s+)jr\s+z,afk_close", r"\1jr nz,afk_close"),
    # note_store
    ("active read", r"(call\s+_app_submit_game_active\s+)ld\s+a,l", r"\1ld a,0"),
    ("over read", r"call\s+_session_fact_game_over", "xor a"),
    ("game test", r"(pop\s+de\s+)jr\s+z,ans_lost", r"\1jr nz,ans_lost"),
    (
        "note count",
        r"ld\s+a,\(_spectrum_stj_info\+23\)",
        "ld a,(_spectrum_stj_info+22)",
    ),
    ("note limit", r"cp\s+0x40", "cp 0x3f"),
    ("limit notice", r"ld\s+hl,0x0138", "ld hl,0x0139"),
    ("limit test", r"jr\s+nc,ans_notify", "jr c,ans_notify"),
    ("pairs", r"ld\s+b,16", "ld b,15"),
    (
        "first end",
        r"(ans_pair:\s+ld\s+a,\(hl\)\s+or\s+a\s+)jr\s+z,ans_len",
        r"\1jr nz,ans_len",
    ),
    ("second end", r"jr\s+z,ans_pad", "jr nz,ans_pad"),
    ("pair mark", r"set\s+7,\(hl\)", "set 6,(hl)"),
    ("pair loop", r"djnz\s+ans_pair", "nop\n    nop"),
    ("pad", r"ld\s+\(hl\),0xa0", "ld (hl),0x20"),
    ("length", r"ld\s+a,l(\s+sub\s+e\s+ld\s+c,a)", r"ld a,h\1"),
    ("start word", r"ld\s+\(hl\),0x81", "ld (hl),0x80"),
    ("record", r"(ld\s+\(hl\),0x81\s+)dec\s+hl", r"\1nop"),
    (
        "journal test",
        r"(pop\s+de\s+inc\s+l\s+dec\s+l\s+)jr\s+z,ans_lost",
        r"\1jr nz,ans_lost",
    ),
    ("count up", r"inc\s+\(hl\)", "dec (hl)"),
    ("empty test", r"jr\s+z,ans_saved", "jr nz,ans_saved"),
    ("terminator", r"ld\s+\(hl\),0(\s+ld\s+b,c)", r"ld (hl),0x20\1"),
    ("unmark", r"res\s+7,\(hl\)", "res 6,(hl)"),
    ("prompt end", r"ld\s+hl,ans_prompt\+8", "ld hl,ans_prompt+7"),
    ("prompt size", r"ld\s+bc,9", "ld bc,8"),
    ("chat text", r"(lddr\s+)inc\s+de", r"\1nop"),
    ("chat who", r"ld\s+a,0x43", "ld a,0x42"),
    ("saved notice", r"ld\s+hl,0x0039", "ld hl,0x003a"),
    ("lost notice", r"ld\s+hl,0x013a", "ld hl,0x013b"),
    ("clear loop", r"djnz\s+ans_clear", "nop\n    nop"),
    ("count address", r"ld\s+hl,_spectrum_stj_info\+23", "ld hl,_spectrum_stj_info+22"),
    ("prompt text", r'DEFM\s+"COMMENT: "', 'DEFM "COMMENT; "'),
)

FAMILY = FileKeysFamily(
    "file_keys",
    "APP_FILE_KEYS_ASM",
    ENTRIES,
    RETURNS,
    NATIVE,
    ENTRIES,
    keys_harness,
    pair_stub_text(STUBS, ARGUMENTS, RESULTS),
    MUTANTS,
    BATCH,
    probe_batches=16,
)


def main() -> int:
    return FAMILY.main(cases(random.Random(0xF11E)))


if __name__ == "__main__":
    raise SystemExit(main())
