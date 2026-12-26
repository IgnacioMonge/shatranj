#!/usr/bin/env python3
"""Run Setup VIEW selection and the normal resident composition on a Z80.

The overlay, compiled setup.c and ULA view application are production code;
only screen painting, input suppression and the notice sink are substituted.
"""

from itertools import product
from pathlib import Path
import re
import tempfile

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_module, link_and_run
from asm_harness import ROOT


HARNESS = r"""
EXTERN _setup_step_ovl_entry
PUBLIC c3d_ready
IFDEF NETCHESSZX_CLASSIC_BOOT
PUBLIC setup_row_step, setup_row_order_step
PUBLIC setup_row_mask_has_bc, setup_row_bit_bc, setup_row_visible
ENDIF
INCLUDE "asm/app/board3d_caps.inc"
INCLUDE "asm/app/setup_rows_layout.inc"
INCLUDE "asm/app/overlay_layout.inc"
CTX_KEY EQU OVL_CONTEXT
CTX_FORCE_HI EQU OVL_CONTEXT + 2
CTX_FLAGS EQU OVL_CONTEXT + 6

op_table: DEFW op_case
op_case:
    xor a
    ld hl, _app_workspace
    ld (hl), a
    ld de, _app_workspace + 1
    ld bc, 54
    ldir
    ld (notice_count), a
    ld (restore_count), a
    dec a
    ld (set_text_view), a
    ld a, ROW_VIEW
    ld (_setup_cursor), a
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    call fetch
    ld (_netchesszx_piece_set_index), a
    ld (loaded_set), a
    ld (_setup_choice + 5), a
    ld (_setup_focus_choice + 5), a
    call fetch
    ld (load_ok), a
    xor a
    ld (load_count), a
    call fetch
    ld (c3d_ready), a
    call fetch
    ld (_setup_config_dirty), a
    xor 1
    inc a
    ld (_setup_action_focus), a
    call fetch
    ld (_spectrum_next_3d_start_view), a
    ld (next3d_mode), a
    call fetch
    ld (test_aux), a
    call fetch
    ld (CTX_KEY), a
    call fetch
    or a
    jr nz, normal_step
    call _setup_step_ovl_entry
    ld a, (CTX_FLAGS)
    and 0x40
    call nz, _spectrum_next_3d_apply_setup_view
    jr report
normal_step:
    ld a, (CTX_KEY)
    ld l, a
    call _spectrum_setup_step
report:
    ld a, (_setup_config_dirty)
    call log_a
    ld a, (_setup_action_focus)
    call log_a
    ld a, (_setup_cursor)
    call log_a
    ld a, (_spectrum_next_3d_start_view)
    call log_a
    ld a, (next3d_mode)
    call log_a
    ld a, (notice_count)
    call log_a
    ld a, (restore_count)
    call log_a
    ld a, (CTX_FORCE_HI)
    call log_a
    ld a, (CTX_FLAGS)
    call log_a
    ld a, (_netchesszx_piece_set_index)
    call log_a
    ld a, (loaded_set)
    call log_a
    ld a, (load_count)
    call log_a
    ld a, (_setup_choice + 5)
    call log_a
    ld a, (_setup_focus_choice + 5)
    call log_a
    ld a, (set_text_view)
    call log_a
    jp next_op

_netchesszx_setup_dispatch_overlay:
    ld a, l
    ld (CTX_KEY), a
    jp _setup_step_ovl_entry
_netchesszx_setup_nav_key_alias:
    ret
_spectrum_gui_notify_persistent:
    ld de, expected_notice
check_notice:
    ld a, (de)
    cp (hl)
    jp nz, fail
    inc de
    inc hl
    or a
    jr nz, check_notice
    ld hl, notice_count
    inc (hl)
    ret
_spectrum_gui_restore_board_area:
    ld hl, restore_count
    inc (hl)
    ret
_netchesszx_setup_compute_visible:
    ld hl, (_setup_visible_mask)
    ret
_netchesszx_setup_render_overlay:
    ; First stack argument is the text redraw mask. SET is bit 8.
    ld hl, 3
    add hl, sp
    bit 0, (hl)
    ret z
    ld a, (_spectrum_next_3d_start_view)
    ld (set_text_view), a
    ret
_netchesszx_setup_render_edit_line:
_netchesszx_setup_paint_attrs:
_netchesszx_setup_time_ui:
_spectrum_gui_set_board_view:
_spectrum_input_suppress_until_release:
_spectrum_help_close:
c3d_clear_window:
_spectrum_next_sprites_hide_all:
next3d_suspend:
next3d_refresh:
    ret
_spectrum_help_active:
_spectrum_help_open:
_spectrum_help_step:
    ld hl, 0
    ret
_spectrum_setup_preview_piece_set:
    push hl
    ld hl, load_count
    inc (hl)
    pop hl
    ld a, (load_ok)
    or a
    ret z
    ld a, l
    ld (_netchesszx_piece_set_index), a
    ld (loaded_set), a
    ret
nextreg_read:
    ld a, 0x31
    ret

_app_workspace: DEFS 55
_netchesszx_board_theme_index: DEFB 0
_netchesszx_piece_set_index: DEFB 0
_netchesszx_timezone: DEFB 0
_netchesszx_mqtt_code: DEFS 17
_netchesszx_direct_host: DEFS 16
_netchesszx_direct_port: DEFW 5000
_edit_buf: DEFW 0
_edit_max: DEFB 0
_spectrum_next_3d_start_view: DEFB 0
_netchesszx_audio_mute: DEFB 0
_netchesszx_cpu_level: DEFB 0
test_aux: DEFB 0
next3d_mode: DEFB 0
c3d_dirty: DEFB 0
c3d_ready: DEFB 0
notice_count: DEFB 0
restore_count: DEFB 0
set_text_view: DEFB 0xff
load_count: DEFB 0
load_ok: DEFB 1
loaded_set: DEFB 0
expected_notice: DEFB "3D VIEW UNAVAILABLE", 0
C3D_REQ_FULL EQU 1
"""


def test_setup_view() -> None:
    # (piece set, load ok, 3D ready, dirty, view before, key, normal step)
    cases = list(product((0, 1, 2), (0, 1), (0, 1), (0, 1), (0, 1), (13, 32), (0, 1)))
    setup_state = (ROOT / "asm/spectrum/setup_state.inc").read_text()
    aliases = re.findall(r"^\s*defc (_setup_\w+) =", setup_state, re.MULTILINE)
    for target, macros in (
        ("Classic", ("NETCHESSZX_CLASSIC_BOOT",)),
        ("Next", ("NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING")),
        ("Spectranext", ("NETCHESSZX_SPECTRANEXT",)),
    ):
        source = (
            "asm/next/board3d_resident.asm"
            if target == "Next"
            else "asm/spectrum/board3d_ula.inc"
        )
        resident = (ROOT / source).read_text()
        apply_view = resident[resident.index("_spectrum_next_3d_apply_setup_view:") :]
        defines = "".join(f"DEFINE {macro}\n" for macro in macros)
        harness = (
            defines
            + f"LOG_ADDR EQU {LOG_ADDR}\n"
            + INTERPRETER
            + HARNESS
            + "\n"
            + "\n".join(f"PUBLIC {name}" for name in aliases)
            + '\nINCLUDE "asm/spectrum/setup_state.inc"\n'
            + 'IFDEF NETCHESSZX_CLASSIC_BOOT\nINCLUDE "asm/app/setup_rows.inc"\nENDIF\n'
            + apply_view
            + "\n"
        )

        def run(prefix: str, source: str, script: list[str]) -> bytes:
            text = source + "\nscript:\n" + "\n".join(script) + "\nDEFB 0\n"
            with tempfile.TemporaryDirectory(prefix=prefix) as directory:
                tmp = Path(directory)
                module = compile_module(
                    ROOT / "src/spectrum/ui/setup.c",
                    tmp / "setup.asm",
                    tuple(f"-D{macro}" for macro in macros),
                )
                return link_and_run(
                    tmp,
                    prefix.rstrip("_"),
                    module,
                    text,
                    (),
                    imports=("_spectrum_setup_step",),
                    extra=(
                        defines + (ROOT / "asm/overlay/setup/entry_setup.asm").read_text(),
                    ),
                )

        # ENTER/SPACE on VIEW switch the view in place, once per press; the
        # cursor stays on VIEW. Classic without its 3D kernel puts 2D back.
        log = run(
            "setup_view_",
            harness,
            [
                f"DEFB 1,{piece},{load_ok},{ready},{dirty},{before},0,{key},{normal}"
                for piece, load_ok, ready, dirty, before, key, normal in cases
            ],
        )
        failures = []
        for index, case in enumerate(cases):
            piece_set, load_ok, ready, dirty, before, key, normal = case
            rejected = target == "Classic" and before == 0 and not ready
            after = before if rejected else before ^ 1
            final_dirty = dirty | (not rejected)
            set_paint = target != "Next" and not rejected
            if rejected:
                flags = 0x48
            elif target == "Next":
                flags = 0x6A
            else:
                flags = 0x6B
            expected = bytes(
                (
                    final_dirty,
                    (final_dirty ^ 1) + 1,
                    14,
                    after,
                    after,
                    rejected,
                    not rejected,
                    int(set_paint),
                    flags,
                    piece_set, piece_set, 0, piece_set, piece_set,
                    after if normal and set_paint else 0xff,
                )
            )
            actual = log[index * 15 : (index + 1) * 15]
            if actual != expected:
                failures.append(f"{target} {case}: {actual.hex()} != {expected.hex()}")
        assert len(log) == 15 * len(cases), len(log)
        assert not failures, "\n".join(failures)
        print(f"Setup VIEW {target}: {len(cases)} ASM/normal-step cases passed")

        # On an answered SET, ENTER/SPACE step all three sets (stale values
        # restart at the first); the arrows only move to HINTS.
        keys = list(product((0, 1), (0, 1, 2, 3, 255), (13, 32, 0x83, 0x84), (0, 1)))
        keyboard = harness.replace("ld a, ROW_VIEW", "ld a, ROW_SET", 1)
        log = run(
            "setup_set_",
            keyboard,
            [f"DEFB 1,{piece},1,1,0,{view},0,{key},{normal}" for view, piece, key, normal in keys],
        )
        for index, (view, piece, key, normal) in enumerate(keys):
            actual = log[index * 15 : (index + 1) * 15]
            if key in (13, 32):
                focused = piece + 1 if piece + 1 < 3 else 0
                cursor = 8
            else:
                focused = piece
                cursor = 9
            assert actual[13] == focused, (target, view, piece, key, normal, actual.hex())
            assert actual[2] == cursor, (target, view, piece, key, normal, actual.hex())
        print(f"Setup SET {target}: {len(keys)} keyboard cases passed")

        # ENTER/SPACE step to the next set and stay on SET through the normal
        # Setup path in either view. A set that fails to load leaves the loaded
        # one committed.
        commits = list(product((0, 1), range(3), (0, 1), (13, 32)))
        commit_harness = harness.replace("ld a, ROW_VIEW", "ld a, ROW_SET", 1)
        commit_harness = commit_harness.replace(
            "normal_step:\n",
            "normal_step:\n    ld a, 1\n"
            "    ld (_setup_focus_choice + 5), a\n",
        )
        log = run(
            "setup_set_commit_",
            commit_harness,
            [
                f"DEFB 1,{piece},{load_ok},1,0,{view},0,{key},1"
                for view, piece, load_ok, key in commits
            ],
        )
        for index, (view, piece, load_ok, key) in enumerate(commits):
            accepted = bool(load_ok or piece == 2)
            after = 2 if accepted else piece
            actual = log[index * 15 : (index + 1) * 15]
            case = (target, commits[index], actual.hex())
            assert actual[1] == (actual[0] ^ 1) + 1, case
            assert actual[2] == 8, case
            assert actual[9:11] == bytes((after, after)), case
            assert actual[12:14] == bytes((after, after)), case
        print(f"Setup SET commit {target}: {len(commits)} enter/space/load-failure cases passed")

        # ENTER/SPACE toggle an answered COLOR or NOTAT and keep the cursor.
        # The arrows change no value: COLOR and NOTAT share a line, so either
        # moves to the other.
        binary_keys = list(product((0, 1), (0, 1), (13, 32, 0x83, 0x84), (0, 1)))
        for row, choice in ((5, 2), (6, 3)):
            binary = harness.replace("ld a, ROW_VIEW", f"ld a, {row}", 1)
            binary = binary.replace("_setup_focus_choice + 5", f"_setup_focus_choice + {choice}")
            log = run(
                "setup_binary_",
                binary,
                [
                    f"DEFB 1,{value},1,1,0,{view},0,{key},{normal}"
                    for view, value, key, normal in binary_keys
                ],
            )
            for index, (_, value, key, _) in enumerate(binary_keys):
                select = key in (13, 32)
                cursor = row if select else row ^ 3
                assert log[index * 15 + 13] == (value ^ 1 if select else value), (
                    target, row, binary_keys[index]
                )
                assert log[index * 15 + 2] == cursor, (target, row, binary_keys[index])
        print(f"Setup COLOR/NOTAT {target}: {2 * len(binary_keys)} binary cases passed")

        # ENTER/SPACE switch SOUND in place, once per press, and leave SAVE
        # to do; the arrows go back to VIEW. The aux field is the SOUND byte
        # (1 = OFF), logged last.
        audio_harness = harness.replace("ld a, ROW_VIEW", "ld a, ROW_AUDIO", 1)
        audio_harness = audio_harness.replace(
            "    ld (test_aux), a\n", "    ld (_netchesszx_audio_mute), a\n", 1)
        audio_harness = audio_harness.replace(
            "    ld a, (set_text_view)\n", "    ld a, (_netchesszx_audio_mute)\n", 1)
        audio_keys = list(product((0, 1), (0, 1), (13, 32, 0x83, 0x84), (0, 1)))
        log = run(
            "setup_audio_",
            audio_harness,
            [
                f"DEFB 1,0,1,1,{dirty},0,{mute},{key},{normal}"
                for dirty, mute, key, normal in audio_keys
            ],
        )
        assert len(log) == 15 * len(audio_keys), (target, len(log))
        for index, (dirty, mute, key, normal) in enumerate(audio_keys):
            actual = log[index * 15 : (index + 1) * 15]
            select = key in (13, 32)
            case = (target, dirty, mute, key, normal, actual.hex())
            assert actual[0] == (1 if select else dirty), case
            assert actual[2] == (15 if select else 14), case
            assert actual[14] == (mute ^ 1 if select else mute), case
        print(f"Setup SOUND {target}: {len(audio_keys)} toggle/arrow cases passed")

        # CREATE + MQTT on ROW_LINK2 cycles the broker (C -> D -> E -> C),
        # marks the config dirty, and requests FLAG_ACTION_UI so ACTION
        # switches from EDIT to SAVE immediately (B2).
        broker_harness = harness.replace("ld a, ROW_VIEW", "ld a, ROW_LINK2", 1)
        broker_harness = broker_harness.replace(
            "    ld (test_aux), a\n",
            "    ld (_netchesszx_mqtt_code + 1), a\n",
            1,
        )
        broker_harness = broker_harness.replace(
            "    ld a, (set_text_view)\n",
            "    ld a, (_netchesszx_mqtt_code + 1)\n",
            1,
        )
        broker_cases = list(product((0, 1), (ord("C"), ord("D"), ord("E")), (13, 32), (0, 1)))
        log = run(
            "setup_broker_",
            broker_harness,
            [
                f"DEFB 1,0,1,1,{dirty},0,{broker},{key},{normal}"
                for dirty, broker, key, normal in broker_cases
            ],
        )
        assert len(log) == 15 * len(broker_cases), (target, len(log))
        next_broker = {ord("C"): ord("D"), ord("D"): ord("E"), ord("E"): ord("C")}
        for index, (dirty, broker, key, normal) in enumerate(broker_cases):
            actual = log[index * 15 : (index + 1) * 15]
            case = (target, dirty, chr(broker), key, normal, actual.hex())
            assert actual[0] == 1, case  # config_dirty
            assert actual[1] == 1, case  # action_focus = SAVE
            assert actual[8] == 0x2B, case  # RENDER | PAINT | SUPPRESS | ACTION_UI
            assert actual[14] == next_broker[broker], case
        print(f"Setup BROKER {target}: {len(broker_cases)} broker-cycle ACTION_UI cases passed")

        # LEFT/RIGHT move between the two controls of a line: NOTAT and COLOR,
        # VIEW and SOUND. In a game, under GAME: REVIEW, where COLOR
        # shows and NAME and HINTS hide, and in JOIN, where COLOR hides and
        # NOTAT keeps its line alone. MENU_CONFIG's UP/DOWN walk is checked in
        # tests/spectrum/setup_menu_render_vector.asm.
        moves = [
            # (cursor, focus, key, cursor after in a game, under REVIEW, JOIN)
            (6, 0, 0x83, 5, 5, 6),
            (6, 1, 0x84, 5, 5, 6),
            (5, 0, 0x83, 6, 6, 6),
            (5, 0, 0x84, 6, 6, 6),
            (14, 0, 0x83, 15, 14, 15),
            (14, 1, 0x84, 15, 14, 15),
            (15, 0, 0x83, 14, 14, 14),
            (15, 0, 0x84, 14, 14, 14),
            (8, 0, 0x84, 9, 8, 9),
        ]
        walk_cases = [(*move, normal) for move in moves for normal in (0, 1)]
        logs = []
        for variant, visible in enumerate((None, 0x05F3, 0x0FDF)):
            masks = harness
            if visible is not None:
                masks = harness.replace(
                    "    ld hl, 0x0fff\n"
                    "    ld (_setup_defined_mask), hl\n"
                    "    ld (_setup_visible_mask), hl\n",
                    f"    ld hl, {'0x1fff' if variant == 1 else '0x0fff'}\n"
                    "    ld (_setup_defined_mask), hl\n"
                    f"    ld hl, 0x{visible:04x}\n"
                    "    ld (_setup_visible_mask), hl\n",
                    1,
                )
                assert masks != harness
            # The focus field sets NOTAT's focus (COORD 0, SAN 1).
            nav = masks.replace(
                "    ld (test_aux), a\n",
                "    ld (_setup_focus_choice + 3), a\n",
                1,
            )
            nav = nav.replace("ld a, ROW_VIEW", "call fetch", 1)
            logs.append(run(
                "setup_walk_",
                nav,
                [
                    f"DEFB 1,{cursor},0,1,1,0,0,{focus},{key},{normal}"
                    for cursor, focus, key, _, _, _, normal in walk_cases
                ],
            ))
        for variant, log in enumerate(logs):
            assert len(log) == 15 * len(walk_cases), (target, variant, len(log))
            for index, (cursor, focus, key, *after, normal) in enumerate(walk_cases):
                assert log[index * 15 + 2] == after[variant], (
                    target, variant, cursor, focus, hex(key), normal, log[index * 15 : index * 15 + 15].hex()
                )
        print(f"Setup NOTAT/COLOR/VIEW/SOUND {target}: {3 * len(walk_cases)} row-walk cases passed")


if __name__ == "__main__":
    test_setup_view()
