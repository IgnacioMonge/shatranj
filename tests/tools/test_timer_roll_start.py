"""Execute production timer/menu Roller code and its resident controller."""

from pathlib import Path
from itertools import product
import re
import subprocess
import tempfile

from asm_harness import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)
from asm_data import parse_defb_with_offsets


def check_timer_format(assembler, emulator, temp):
    """Compare the native formatter with the retained C path, including u8 limits."""
    gui = (ROOT / "src/spectrum/ui/gui.c").read_text()
    native = re.search(r"static void build_game_timer_line[^\n]* __naked\s*"
                       r"\{\s*(?:\(void\)\w+;\s*)*#asm\n(.*?)#endasm", gui, re.S)[1]
    portable = re.search(r"#else\n(static void build_game_timer_line.*?\n})\n#endif",
                         gui, re.S)[1]
    digit = re.search(r"static void put_timer_digit.*?\n}", gui, re.S)[0]
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text()
    native_digit = kernels.split("netchesszx_put_timer_digit_de_b:\n", 1)[1].split(
        "; DE = hours, BC = minutes, HL = seconds.", 1)[0]
    cases = []
    for i in range(256):
        for hour in (0, (i + 1) & 255):
            cases.append(bytes([7, 8, 9, 1, (1, 2, 255)[i % 3],
                                i, (i + 17) & 255, 222, hour,
                                (i + 43) & 255, (i + 71) & 255]))
    cases += [bytes([0, 0, 0, 0, 0] + [i] * 6) for i in (0, 59, 99, 255)]
    oracle = temp / "format.c"
    oracle.write_text('''#include <stdio.h>
#include <string.h>
#include "spectrum/app/time_view.h"
#define NETCHESSZX_FASTCALL
#define NETCHESSZX_GAME_TIMER_TEXT_SIZE 23u
static spectrum_time_view_t state;
const spectrum_time_view_t *spectrum_time_snapshot(void) { return &state; }
''' + digit + "\n" + portable + "\nstatic const unsigned char cases[][11] = {\n" +
        ",\n".join("{" + ",".join(map(str, case)) + "}" for case in cases) + '''};
int main(void) {
    unsigned i, j;
    char text[24];
    for (i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        memcpy(&state, cases[i], sizeof state);
        build_game_timer_line(text);
        for (j = 0; j < sizeof text; ++j) printf("%02x", (unsigned char)text[j]);
        puts("");
    }
    return 0;
}
''', encoding="ascii")
    executable = temp / "format.exe"
    subprocess.run([required_tool("gcc"), "-std=c99", "-O2", f"-I{ROOT / 'src'}",
                    str(oracle), "-o", str(executable)], check=True)
    expected = [bytes.fromhex(row) for row in subprocess.check_output(
        [str(executable)], text=True).splitlines()]
    harness = temp / "format.asm"
    harness.write_text('''SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,output+1
    call _build_game_timer_line
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    xor a
    ld (test_result),a
test_done: jp test_done
test_result: defb 255
saved_ix: defw 0
saved_iy: defw 0
saved_sp: defw 0
time_seed: defs 11
output: defs 26,165
_spectrum_time_snapshot:
    ld bc,0x9876
    ld de,0x5432
    ld hl,time_seed
    ret
_build_game_timer_line:
''' + native + "\nPUBLIC netchesszx_put_timer_digit_de_b\n"
        "netchesszx_put_timer_digit_de_b:\n" + native_digit, encoding="ascii")
    binary = temp / "format.bin"
    symbols = assemble_vector(assembler, harness, [], binary)
    addr = lambda name: symbol_address(symbols, name)
    original = binary.read_bytes()
    for case, output in zip(cases, expected):
        image = bytearray(original)
        offset = addr("time_seed") - 0x8000
        image[offset:offset + 11] = case
        binary.write_bytes(image)
        result, _, pc, _, _ = execute_vector(emulator, binary, symbols, counter=30000)
        assert result == 0 and pc == addr("test_done"), case
        ram = binary.with_suffix(".ram").read_bytes()
        start = addr("output")
        assert ram[start:start + 26] == b"\xa5" + output + b"\xa5", case
        for name, value in (("saved_ix", 0x1234), ("saved_iy", 0x5c3a),
                            ("saved_sp", 0xff00)):
            assert int.from_bytes(ram[addr(name):addr(name) + 2], "little") == value, case
    print(f"Timer formatter: {len(cases)} native/C byte, boundary and ABI cases passed")


def check_phase_steps(assembler, emulator, temp):
    """Execute the native GUI scheduler, including clobbering render calls."""
    gui = (ROOT / "src/spectrum/ui/gui.c").read_text()
    bodies = []
    for name in ("timer_roll_tick", "timer_roll_finish"):
        body = re.search(rf"static void {name}\(void\) __naked\s*"
                         r"\{\s*#asm\n(.*?)#endasm", gui, re.S)
        assert body, name
        bodies.append(f"_{name}:\n" + body[1])
    harness = temp / "phase.asm"
    harness.write_text('''SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,(state_seed)
    ld (0x5fe8),hl
    ld a,(finish_seed)
    or a
    jr nz,force_finish
    call _timer_roll_tick
    jr phase_done
force_finish:
    call _timer_roll_finish
phase_done:
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done
test_result: defb 255
state_seed: defs 2
finish_seed: defb 0
rearm_seed: defb 0
game_calls: defb 0
clock_calls: defb 0
game_seen: defb 255
clock_seen: defb 255
saved_ix: defw 0
saved_iy: defw 0
saved_sp: defw 0
''' + "\n".join(bodies) + "\n".join(
        f'''_render_{name}_only:
    ld hl,{kind}_calls
    inc (hl)
    ld a,({address})
    ld ({kind}_seen),a
    ld hl,rearm_seed
    or (hl)
    ld ({address}),a
    ld bc,0x9876
    ld de,0x5432
    ld hl,0xdead
    xor a
    ret
''' for name, kind, address in (("game_timer", "game", "0x5fe8"),
                                ("clock", "clock", "0x5fe9"))), encoding="ascii")
    binary = temp / "phase.bin"
    symbols = assemble_vector(assembler, harness, [], binary)
    addr = lambda name: symbol_address(symbols, name)
    original = binary.read_bytes()
    assert addr("_timer_roll_finish") - addr("_timer_roll_tick") == 34
    assert addr("_render_game_timer_only") - addr("_timer_roll_finish") == 19
    total = 0
    for finish, rearm, game, clock in product((0, 1), (0, 128),
                                            (0, 128, 129, 130, 131),
                                            (0, 128, 129, 130, 131)):
        image = bytearray(original)
        for name, data in (("state_seed", bytes([game, clock])),
                           ("finish_seed", bytes([finish])),
                           ("rearm_seed", bytes([rearm]))):
            offset = addr(name) - 0x8000
            image[offset:offset + len(data)] = data
        binary.write_bytes(image)
        result, _, pc, _, _ = execute_vector(emulator, binary, symbols)
        case = (finish, rearm, game, clock)
        assert result == 0 and pc == addr("test_done"), case
        ram = binary.with_suffix(".ram").read_bytes()
        for i, (kind, phase) in enumerate((("game", game), ("clock", clock))):
            called = bool(finish or phase)
            q = 4 if finish else (phase & 7) + 1
            assert ram[addr(f"{kind}_calls")] == called, case
            assert ram[addr(f"{kind}_seen")] & 7 == (q if called else 7), case
            expected = 0 if finish or not phase or q == 4 else phase + 1
            assert ram[0x5fe8 + i] == expected, case
        for name, value in (("saved_ix", 0x1234), ("saved_iy", 0x5c3a),
                            ("saved_sp", 0xff00)):
            assert int.from_bytes(ram[addr(name):addr(name) + 2], "little") == value, case
        total += 1
    print(f"Roller native phase step: {total} independent-state, forced-finish and ABI cases passed")


def check_menu_roll(assembler, emulator, temp):
    harness = temp / "menu.asm"
    harness.write_text('''SECTION code_user
NETCHESSZX_TABOPTION_STANDALONE EQU 1
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,font_seed
    ld de,timer_roll_font
    ld bc,128
    ldir
    ld hl,gen_labels_seed
    ld de,taboption_game_labels
    ld bc,35
    ldir
    ld hl,labels_seed
    ld de,taboption_game_sub_labels
    ld bc,70
    ldir
    ld hl,(menu_ptr_seed)
    ld (taboption_menu_ptr),hl
    ld a,(focus_seed)
    ld (taboption_focus_addr),a
    ld hl,cache_seed
    ld de,taboption_cache
    ld bc,5
    ldir
    ld hl,screen_seed
    ld de,0x4000
    ld bc,6912
    ldir
    ld hl,(spec_seed)
    call _netchesszx_asm_menu_roll
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done
test_result: defb 255
saved_ix: defb 0, 0
saved_iy: defb 0, 0
saved_sp: defb 0, 0
focus_seed: defb 0
menu_ptr_seed: defw taboption_menu
spec_seed: defw 0
cache_seed: defs 5
gen_labels_seed: defs 35
labels_seed: defs 70
font_seed: defs 128
screen_seed: defs 6912
_spectrum_gui_about_visible_state: defb 0
_spectrum_render_menu:
_netchesszx_setup_nav_key_alias:
_spectrum_frame_wait:
_spectrum_uart_background_pump:
_fileui_open:
_fileui_load_open:
_menu_disconnect:
_menu_reset:
_menu_takeback:
_menu_draw:
_menu_resign:
_menu_note:
_menu_flip:
_menu_theme:
_menu_asset:
_menu_hints:
_menu_view:
_game_stats_open:
_help_open:
_about_open:
_spectrum_audio_cue:
_spectrum_gui_notify_msg:
    ret
_netchesszx_audio_mute: defb 0
_setup_restart_requested: defb 0
INCLUDE "asm/spectrum/timer_roll.asm"
''', encoding="ascii")
    child_base = {1: 0, 2: 2, 3: 6, 5: 12}
    roots = {1: b"NTWRK", 2: b"OFFER", 3: b"THEME", 5: b"INFO "}
    transitions = [
        (1, 0, 1, True), (1, 1, 2, True), (1, 2, 0, True), (1, 0, 2, False),
        (2, 0, 1, True), (2, 1, 2, True), (2, 2, 3, True), (2, 3, 4, True),
        (2, 4, 0, True),
        (3, 0, 1, True), (3, 1, 2, True), (3, 2, 3, True), (3, 3, 4, True),
        (3, 4, 5, True), (3, 5, 6, True), (3, 6, 0, True),
        (5, 0, 1, True), (5, 1, 2, True), (5, 2, 0, True),
    ]
    labels = [b"DISCN", b"RESET",
              b"TKBCK", b"DRAW ", b"RESGN", b"NOTE ",
              b"BOARD", b"ASSET", b"HINTS", b"FLIP ", b"VIEW ", b"MUTE ",
              b"HELP ", b"ABOUT"]
    tab_cols = {1: 6, 2: 12, 3: 18, 5: 30}
    total = 0
    for next_target in (False, True):
        binary = temp / ("menu_next.bin" if next_target else "menu_classic.bin")
        symbols = assemble_vector(assembler, harness, [], binary,
            defines=["NETCHESSZX_NEXT_BANKING" if next_target else "NETCHESSZX_CLASSIC_BOOT"])
        addr = lambda name: symbol_address(symbols, name)
        original = binary.read_bytes()
        assets, offsets = parse_defb_with_offsets((ROOT / "assets" /
            ("next" if next_target else "spectrum") / "ui_runtime_assets.asm").read_text())
        asset_base = 0x3500 if next_target else 0x6001
        expanded = b"FILE\0NTWRK\0OFFER\0THEME\0STATS\0INFO \0"
        start = offsets["taboption_game_labels"]
        assert addr("taboption_game_labels") == asset_base + start
        assert assets[start:start + len(expanded)] == expanded
        # Every label fills the five-cell roll.
        cpu = addr("_taboption_computer_menu") - 0x8000
        start = int.from_bytes(original[cpu + 1:cpu + 3], "little") - 0x8000
        cpu_roots = b"FILE\0GAME \0OFFER\0THEME\0STATS\0INFO \0"
        prefix = b"SAVE LOAD RESETLEAVE"
        assert original[cpu - len(prefix):cpu] == prefix
        assert original[cpu] == 6 and original[cpu + 7:cpu + 10] == bytes((16 * 8 + 2, 18 * 8 + 2, 3 * 8 + 3))
        assert original[start:start + len(cpu_roots)] == cpu_roots
        assert len(expanded) * 4 <= 41 * 4, "menu overlaps the clock"
        font = assets[offsets["timer_ikkle_packed"]:offsets["timer_ikkle_packed"] + 128]
        target_labels = labels
        target_transitions = transitions
        sub_start = offsets["taboption_game_sub_labels"]
        assert addr("taboption_game_sub_labels") == asset_base + sub_start
        assert assets[sub_start:sub_start + len(target_labels) * 5] == b"".join(target_labels)

        def glyph(ch):
            if ch < 33 or ch >= 128:
                return [0] * 4
            if ch >= 96:
                ch -= 32
            pair = font[(ch - 32) * 2:(ch - 32) * 2 + 2]
            return [pair[0] >> 4, pair[0] & 15, pair[1] >> 4, pair[1] & 15]

        def put(screen, col, rows):
            dest = 0x4240 + col // 2 - 0x4000
            shift = 0 if col & 1 else 4
            mask = 15 << shift
            for row, nibble in enumerate(rows):
                pos = dest + row * 256
                screen[pos] = (screen[pos] & ~mask) | (nibble << shift)

        def net_lbl(focus, idx):
            return roots[focus] if idx == 0 else target_labels[child_base[focus] + idx - 1]
        cpu_labels = (b"FILE ", b"SAVE ", b"LOAD ")
        roll_cases = [
            (addr("taboption_menu"), 5, focus, old_id, new_id, down,
             net_lbl(focus, old_id), net_lbl(focus, new_id), tab_cols[focus])
            for focus, old_id, new_id, down in target_transitions
        ] + [
            (addr("_taboption_computer_menu"), 4, 0, old_id, new_id, down,
             cpu_labels[old_id], cpu_labels[new_id], 1)
            for old_id, new_id, down in ((0, 1, True), (1, 2, True), (2, 0, True))
        ]
        for menu_ptr, width, focus, old_id, new_id, down, old_lbl, new_lbl, col in roll_cases:
            for phase in range(1, 5):
                image = bytearray(original)
                def seed(label, data):
                    offset = addr(label) - 0x8000
                    image[offset:offset + len(data)] = data
                seed("font_seed", font)
                seed("gen_labels_seed", expanded)
                seed("labels_seed", b"".join(labels))
                seed("menu_ptr_seed", menu_ptr.to_bytes(2, "little"))
                seed("focus_seed", bytes([focus]))
                seed("cache_seed", old_lbl)
                spec = (new_id | (old_id << 4) | (phase << 8) |
                        (int(not down) << 14))
                seed("spec_seed", spec.to_bytes(2, "little"))
                screen = bytearray((i * 37 + 91) & 255 for i in range(6912))
                for index, ch in enumerate(old_lbl[:width]):
                    put(screen, col + index,
                        [row ^ 15 for row in glyph(ch)])
                expected_screen = bytearray(screen)
                for index, (old_ch, new_ch) in enumerate(zip(old_lbl[:width], new_lbl[:width])):
                    if down:
                        strip = glyph(old_ch) + glyph(new_ch)
                        start = phase
                    else:
                        strip = glyph(new_ch) + glyph(old_ch)
                        start = 4 - phase
                    put(expected_screen, col + index,
                        [row ^ 15 for row in strip[start:start + 4]])
                seed("screen_seed", screen)
                binary.write_bytes(image)
                result, _, pc, _, _ = execute_vector(
                    emulator, binary, symbols, counter=1000000)
                case = (next_target, menu_ptr == addr("_taboption_computer_menu"),
                        focus, old_id, new_id, down, phase)
                assert result == 0 and pc == addr("test_done"), case
                ram = binary.with_suffix(".ram").read_bytes()
                actual_screen = ram[0x4000:0x5b00]
                differences = [(0x4000 + i, expected, actual_screen[i])
                               for i, expected in enumerate(expected_screen)
                               if actual_screen[i] != expected]
                assert not differences, (case, differences[:12])
                expected_cache = new_lbl if phase == 4 else old_lbl
                assert ram[addr("taboption_cache"):addr("taboption_cache") + 5] == expected_cache, case
                for label, value in (("saved_ix", 0x1234), ("saved_iy", 0x5c3a),
                                     ("saved_sp", 0xff00)):
                    assert int.from_bytes(
                        ram[addr(label):addr(label) + 2], "little") == value, case
                total += 1
    print(f"Roller menu: {total} Classic/Next label, selection, phase and ABI cases passed")


def check_menu_controller(assembler, emulator, temp):
    """Exercise the product ASM state machine instead of the host C model."""
    harness = temp / "menu_controller.asm"
    harness.write_text('''SECTION code_user
NETCHESSZX_TABOPTION_STANDALONE EQU 1
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,font_seed
    ld de,timer_roll_font
    ld bc,128
    ldir
    ld hl,gen_labels_seed
    ld de,taboption_game_labels
    ld bc,35
    ldir
    ld hl,labels_seed
    ld de,taboption_game_sub_labels
    ld bc,70
    ldir
    ld a,(custom_menu_seed)
    or a
    jr z,skip_custom_menu
    ld hl,alt_menu
    call _taboption_set_menu
skip_custom_menu:
    ld a,(_setup_restart_requested)
    or a
    jr z,skip_cpu_menu
    ld hl,_taboption_computer_menu
    call _taboption_set_menu
skip_cpu_menu:
    ld a,(visible_seed)
    ld (taboption_visible_addr),a
    ld a,(focus_seed)
    ld (taboption_focus_addr),a
    ld a,(item_seed)
    ld (taboption_item_addr),a
    ld a,(about_seed)
    ld (_spectrum_gui_about_visible_state),a
    ld a,(mute_seed)
    ld (_netchesszx_audio_mute),a
    ld a,(key_seed)
    ld l,a
    call _netchesszx_asm_menu_key
    ld a,l
    ld (returned),a
menu_done:
    ld a,(taboption_visible_addr)
    ld (visible_result),a
    ld a,(taboption_focus_addr)
    ld (focus_result),a
    ld a,(taboption_item_addr)
    ld (item_result),a
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done

_fileui_open:      ld a,0x91
                   jr record_action
_fileui_load_open: ld a,0x9c
                   jr record_action
_menu_disconnect:  ld a,0x8d
                   jr record_action
_menu_reset:       ld a,0x8e
                   jr record_action
_menu_takeback:    ld a,0x92
                   jr record_action
_menu_draw:        ld a,0x93
                   jr record_action
_menu_resign:      ld a,0x94
                   jr record_action
_menu_note:        ld a,0x9a
                   jr record_action
_menu_flip:        ld a,0x8b
                   jr record_action
_menu_theme:       ld a,0x8f
                   jr record_action
_menu_asset:       ld a,0x95
                   jr record_action
_menu_hints:       ld a,0x96
                   jr record_action
_menu_view:        ld a,0x98
                   jr record_action
_game_stats_open:  ld a,0x97
                   jr record_action
_help_open:        ld a,0x9b
                   jr record_action
_about_open:       ld a,0x8c
                   jr record_action
alt_cb_go:         ld a,0xa1
                   jr record_action
alt_cb_fast:       ld a,0xa2
                   jr record_action
alt_cb_slow:       ld a,0xa3
                   jr record_action
_spectrum_audio_cue: ld a,0xa4             ; plus the cue in L
                   add a,l
                   jr record_action
_spectrum_gui_notify_msg: ld a,0xa5-63     ; SOUND OFF (63), INFO (H = 0)
                   add a,l
                   add a,h
record_action:
    ld (action_called),a
    ret

alt_gen_labels:
    DEFB "GO", 0, "MODE", 0
alt_sub_labels:
    DEFB "FAST ", "SLOW "
alt_menu:
    DEFB 2
    DEFW alt_gen_labels
    DEFW alt_sub_labels
    DEFW alt_callbacks
    DEFB 2 * 8, 0 * 8 + 2
alt_callbacks:
    DEFW alt_cb_fast, alt_cb_slow
    DEFW alt_cb_go

_spectrum_render_menu:
    ld a,l
    ld (render_last),a
    ld hl,render_calls
    inc (hl)
    ret

_netchesszx_setup_nav_key_alias:
    ld a,l
    ld hl,nav_aliases
    ld b,8
nav_alias_loop:
    cp (hl)
    inc hl
    jr z,nav_alias_found
    inc hl
    djnz nav_alias_loop
    ld l,a
    ret
nav_alias_found:
    ld l,(hl)
    ret
nav_aliases:
    DEFB '5',0x83,'o',0x83,'6',0x82,'a',0x82
    DEFB '7',0x81,'q',0x81,'8',0x84,'p',0x84

test_result: defb 255
custom_menu_seed: defb 0
visible_seed: defb 0
focus_seed: defb 0
item_seed: defb 0
about_seed: defb 0
key_seed: defb 0
mute_seed: defb 0
_netchesszx_audio_mute: defb 0
_setup_restart_requested: defb 0
returned: defb 255
action_called: defb 0
visible_result: defb 255
focus_result: defb 255
item_result: defb 255
render_calls: defb 0
render_last: defb 255
saved_ix: defw 0
saved_iy: defw 0
saved_sp: defw 0
wait_calls: defb 0
pump_calls: defb 0
roll_spec: defb 255
roll_dir: defb 255
gen_labels_seed: defs 35
labels_seed: defs 70
font_seed: defs 128
_spectrum_gui_about_visible_state: defb 0
_spectrum_frame_wait:
    ld a,(roll_spec)
    inc a
    jr nz,wait_already
    ld a,l
    ld (roll_spec),a
    ld a,h
    ld (roll_dir),a
wait_already:
    ld hl,wait_calls
    inc (hl)
    ret
_spectrum_uart_background_pump:
    ld hl,pump_calls
    inc (hl)
    ret
INCLUDE "asm/spectrum/timer_roll.asm"
''', encoding="ascii")

    child_base = {1: 0, 2: 2, 3: 6, 5: 12}
    roots = {1: b"NTWRK", 2: b"OFFER", 3: b"THEME", 5: b"INFO "}
    labels = [b"DISCN", b"RESET",
              b"TKBCK", b"DRAW ", b"RESGN", b"NOTE ",
              b"BOARD", b"ASSET", b"HINTS", b"FLIP ", b"VIEW ", b"MUTE ",
              b"HELP ", b"ABOUT"]
    cases = [
        # name, visible, focus, item, about, key, inter-phase waits,
        # return, action_called, visible, focus, item, render calls, render spec, cache label
        ("hidden passthrough", 0, 2, 3, 0, ord('x'), 0,
         ord('x'), 0, 0, 2, 3, 0, 255, None),
        ("about owns menu key", 0, 0, 0, 1, 0x90, 0,
         0x90, 0, 0, 0, 0, 0, 255, None),
        ("cold garbage focus clamps before open", 0, 0xff, 0xa5, 0, 0x90, 0,
         0, 0, 1, 0, 0, 1, 1, None),
        ("open on NTWRK enters DISCN", 0, 1, 2, 0, 0x90, 3,
         0, 0, 1, 1, 1, 1, 2, b"DISCN"),
        ("close and redraw roots", 1, 1, 2, 0, 0x90, 0,
         0, 0, 0, 1, 2, 1, 0, None),
        ("left wraps", 1, 0, 0, 0, 0x83, 3,
         0, 0, 1, 5, 1, 1, 0x85, b"HELP "),
        ("right wraps", 1, 5, 0, 0, ord('p'), 0,
         0, 0, 1, 0, 0, 1, 0xa8, None),
        ("enter NTWRK rolls to DISCN", 1, 0, 0, 0, ord('8'), 3,
         0, 0, 1, 1, 1, 1, 0x81, b"DISCN"),
        ("THEME to OFFER", 1, 3, 1, 0, ord('5'), 6,
         0, 0, 1, 2, 1, 1, 0x9a, b"TKBCK"),
        ("enter THEME rolls to BOARD", 1, 4, 0, 0, ord('5'), 3,
         0, 0, 1, 3, 1, 1, 0xa3, b"BOARD"),
        ("leave child rolls back LINKS", 1, 1, 2, 0, ord('8'), 6,
         0, 0, 1, 2, 1, 1, 0x8a, b"TKBCK"),
        ("leave child rolls back MATCH", 1, 2, 1, 0, ord('8'), 6,
         0, 0, 1, 3, 1, 1, 0x93, b"BOARD"),
        ("leave child rolls back THEME", 1, 3, 1, 0, ord('8'), 3,
         0, 0, 1, 4, 0, 1, 0x9c, b"THEME"),
        ("LINK down", 1, 1, 1, 0, 0x82, 3,
         0, 0, 1, 1, 2, 0, 255, b"RESET"),
        ("LINK up wraps", 1, 1, 1, 0, ord('q'), 3,
         0, 0, 1, 1, 2, 0, 255, b"RESET"),
        ("GAME numeric down", 1, 2, 1, 0, ord('6'), 3,
         0, 0, 1, 2, 2, 0, 255, b"DRAW "),
        ("leave child rolls back HINTS", 1, 3, 3, 0, ord('8'), 3,
         0, 0, 1, 4, 0, 1, 0x9c, b"THEME"),
        ("LINK down wraps children", 1, 1, 2, 0, 0x82, 3,
         0, 0, 1, 1, 1, 0, 255, b"DISCN"),
        ("MATCH up wraps children", 1, 2, 1, 0, 0x81, 3,
         0, 0, 1, 2, 4, 0, 255, b"NOTE "),
        ("MATCH down reaches NOTE", 1, 2, 3, 0, 0x82, 3,
         0, 0, 1, 2, 4, 0, 255, b"NOTE "),
        ("NOTE down wraps to TKBCK", 1, 2, 4, 0, 0x82, 3,
         0, 0, 1, 2, 1, 0, 255, b"TKBCK"),
        ("enter INFO rolls to HELP", 1, 4, 0, 0, ord('p'), 3,
         0, 0, 1, 5, 1, 1, 0xa5, b"HELP "),
        ("INFO down reaches ABOUT", 1, 5, 1, 0, 0x82, 3,
         0, 0, 1, 5, 2, 0, 255, b"ABOUT"),
        ("INFO up wraps to ABOUT", 1, 5, 1, 0, 0x81, 3,
         0, 0, 1, 5, 2, 0, 255, b"ABOUT"),
        ("open on THEME while muted names SOUND", 0, 3, 0, 0, 0x90, 3,
         0, 0, 1, 3, 1, 1, 4, b"BOARD"),
        ("audio switch while muted", 1, 3, 6, 0, 13, 0,
         0, 0xa4, 0, 3, 6, 1, 0, None),
        ("FILE action", 1, 0, 0, 0, 32, 0,
         0, 0x91, 0, 0, 0, 1, 0, None),
        ("STATS action", 1, 4, 0, 0, 13, 0,
         0, 0x97, 0, 4, 0, 1, 0, None),
        ("HELP action", 1, 5, 1, 0, 13, 0,
         0, 0x9b, 0, 5, 1, 1, 0, None),
        ("ABOUT action", 1, 5, 2, 0, 13, 0,
         0, 0x8c, 0, 5, 2, 1, 0, None),
    ]
    for focus, item, action in ((1, 1, 0x8d), (1, 2, 0x8e),
                                (2, 1, 0x92), (2, 2, 0x93),
                                (2, 3, 0x94), (2, 4, 0x9a), (3, 1, 0x8f),
                                (3, 2, 0x95), (3, 3, 0x96), (3, 4, 0x8b),
                                (3, 5, 0x98), (3, 6, 0xa5), (5, 1, 0x9b),
                                (5, 2, 0x8c)):
        cases.append((f"child action {focus}:{item}", 1, focus, item, 0, 13, 0,
                      0, action, 0, focus, item, 1, 0, None))

    total = 0
    for next_target in (False, True):
        binary = temp / ("menu_controller_next.bin" if next_target else
                         "menu_controller_classic.bin")
        symbols = assemble_vector(assembler, harness, [], binary,
            defines=["NETCHESSZX_NEXT_BANKING" if next_target else "NETCHESSZX_CLASSIC_BOOT"])
        addr = lambda name: symbol_address(symbols, name)
        original = binary.read_bytes()
        assets, offsets = parse_defb_with_offsets((ROOT / "assets" /
            ("next" if next_target else "spectrum") / "ui_runtime_assets.asm").read_text())
        font = assets[offsets["timer_ikkle_packed"]:offsets["timer_ikkle_packed"] + 128]

        target_cases = cases + [
            ("THEME numeric up", 1, 3, 1, 0, ord('7'), 3,
             0, 0, 1, 3, 6, 0, 255, b"MUTE "),
            ("THEME down wraps children", 1, 3, 6, 0, 0x82, 3,
             0, 0, 1, 3, 1, 0, 255, b"BOARD"),
        ]
        # The computer's menu: SAVE, LOAD; RESET, LEAVE; DRAW, RESGN, NOTE; ...
        target_cases += [
            ("cpu open FILE", 0, 0, 0, 0, 0x90, 3,
             0, 0, 1, 0, 1, 1, 1, b"SAVE "),
            ("cpu FILE down", 1, 0, 1, 0, 0x82, 3,
             0, 0, 1, 0, 2, 0, 255, b"LOAD "),
            ("cpu OFFER up wraps to NOTE", 1, 2, 1, 0, 0x81, 3,
             0, 0, 1, 2, 3, 0, 255, b"NOTE "),
        ]
        target_cases += [
            (f"cpu action {focus}:{item}", 1, focus, item, 0, 13, 0,
             0, action, 0, focus, item, 1, 0, None)
            for focus, item, action in (
                (0, 1, 0x91), (0, 2, 0x9c), (1, 1, 0x8e), (1, 2, 0x8d),
                (2, 1, 0x93), (2, 2, 0x94), (2, 3, 0x9a), (3, 1, 0x8f), (3, 5, 0x98),
                (4, 0, 0x97), (5, 1, 0x9b), (5, 2, 0x8c))
        ]
        for case in target_cases:
            (name, visible, focus, item, about, key, expected_waits,
             expected_return, expected_action, expected_visible, expected_focus,
             expected_item, expected_calls, expected_render, cache_label) = case
            image = bytearray(original)

            def seed(label, data):
                offset = addr(label) - 0x8000
                image[offset:offset + len(data)] = data

            mute = int("while muted" in name)
            for label, value in (("visible_seed", visible), ("focus_seed", focus),
                                 ("item_seed", item), ("about_seed", about),
                                 ("key_seed", key), ("mute_seed", mute),
                                 ("_setup_restart_requested",
                                  4 * name.startswith("cpu"))):
                seed(label, bytes((value,)))
            seed("font_seed", font)
            seed("gen_labels_seed", b"FILE\0NTWRK\0OFFER\0THEME\0STATS\0INFO \0")
            opened = (visible, about, key) == (0, 0, 0x90)
            seed("labels_seed", b"".join(labels))
            binary.write_bytes(image)
            result, _, pc, _, _ = execute_vector(
                emulator, binary, symbols, counter=1000000)
            ram = binary.with_suffix(".ram").read_bytes()
            actual = (ram[addr("returned")], ram[addr("action_called")],
                      ram[addr("visible_result")], ram[addr("focus_result")],
                      ram[addr("item_result")], ram[addr("render_calls")],
                      ram[addr("render_last")], ram[addr("wait_calls")],
                      ram[addr("pump_calls")])
            expected = (expected_return, expected_action, expected_visible,
                        expected_focus, expected_item, expected_calls,
                        expected_render, expected_waits, expected_waits)
            assert result == 0 and pc == addr("test_done"), (next_target, name)
            assert actual == expected, (next_target, name, actual, expected)
            # MUTE/SOUND: the switch flips SOUND; turning it on rings MOVE
            # (cue 0, 0xa4), turning it off shows SOUND OFF (0xa5). An open
            # names it from SOUND, nothing else touches the label.
            labels_ram = addr("taboption_game_sub_labels")
            assert ram[labels_ram:labels_ram + 5] == b"DISCN", (next_target, name)
            assert ram[addr("_netchesszx_audio_mute")] == mute ^ (
                expected_action in (0xa4, 0xa5)), (next_target, name)
            assert ram[labels_ram + 55:labels_ram + 60] == (
                (b"SOUND" if mute else b"MUTE ") if opened else b"MUTE "), (
                next_target, name, ram[labels_ram + 55:labels_ram + 60])
            if cache_label is not None:
                cache = 0x3f1d if next_target else 0x67d0
                assert ram[cache:cache + 5] == cache_label, (next_target, name, ram[cache:cache + 5], cache_label)
            leave_child_roll = {
                "leave child rolls back LINKS": 0x20,
                "leave child rolls back MATCH": 0x10,
                "leave child rolls back THEME": 0x10,
                "leave child rolls back HINTS": 0x30,
                "THEME to OFFER": 0x10,
            }
            enter_roll = {
                "open on NTWRK enters DISCN": 0x01,
                "left wraps": 0x01,
                "enter NTWRK rolls to DISCN": 0x01,
                "enter OFFER rolls to TKBCK": 0x01,
                "enter THEME rolls to BOARD": 0x01,
                "enter INFO rolls to HELP": 0x01,
            }
            for rolls, direction in ((leave_child_roll, 0x42),
                                     (enter_roll, 0x02)):
                if name in rolls:
                    assert (ram[addr("roll_spec")], ram[addr("roll_dir")]) == (
                        rolls[name], direction), (
                        next_target, name, ram[addr("roll_spec")],
                        ram[addr("roll_dir")])
            for label, value in (("saved_ix", 0x1234), ("saved_iy", 0x5c3a),
                                 ("saved_sp", 0xff00)):
                assert int.from_bytes(
                    ram[addr(label):addr(label) + 2], "little") == value, (next_target, name)
            total += 1

        # Also verify reusability via _taboption_set_menu with a 2-tab custom menu
        for focus, item, key, exp_action, exp_focus, exp_item, exp_waits in (
            (0, 0, 13, 0xa1, 0, 0, 0),
            (0, 0, 0x83, 0, 1, 1, 3),
            (1, 2, 13, 0xa3, 1, 2, 0),
        ):
            image = bytearray(original)
            def seed(label, data):
                offset = addr(label) - 0x8000
                image[offset:offset + len(data)] = data
            for label, value in (("custom_menu_seed", 1), ("visible_seed", 1),
                                 ("focus_seed", focus), ("item_seed", item),
                                 ("about_seed", 0), ("key_seed", key)):
                seed(label, bytes((value,)))
            seed("font_seed", font)
            seed("gen_labels_seed", b"FILE\0NTWRK\0OFFER\0THEME\0STATS\0INFO \0")
            seed("labels_seed", b"".join(labels))
            binary.write_bytes(image)
            result, _, pc, _, _ = execute_vector(
                emulator, binary, symbols, counter=1000000)
            ram = binary.with_suffix(".ram").read_bytes()
            assert result == 0 and pc == addr("test_done")
            assert ram[addr("action_called")] == exp_action
            assert ram[addr("focus_result")] == exp_focus
            assert ram[addr("item_result")] == exp_item
            assert ram[addr("wait_calls")] == exp_waits
            total += 1
    print(f"Roller menu controller: {total} Classic/Next navigation, action and ABI cases passed")


def main():
    assembler = required_tool("z80asm")
    emulator = required_tool("z88dk-ticks")
    cases = [
        (0, b"GAME:00h00m TURN:00m00s", b"GAME:01h23m TURN:45h67m"),
        (0, b"GAME:00h00m TURN:00m00s", b" " * 23),
        (0, b" " * 23, b"GAME:00h00m TURN:00m00s"),
        (0, b"GAME:00h00m TURN:00m00s", b"GAME:00h00m TURN:00m00s"),
        (8, b"23:59", b"00:00"),
        (8, b"--:--", b"12:34"),
        (8, b"12:34", b"--:--"),
        (8, b"12:34", b"12:34"),
    ]
    total = 0
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        check_timer_format(assembler, emulator, temp)
        check_phase_steps(assembler, emulator, temp)
        check_menu_roll(assembler, emulator, temp)
        check_menu_controller(assembler, emulator, temp)
        harness = temp / "start.asm"
        harness.write_text('''SECTION code_user
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,font_seed
    ld de,timer_roll_font
    ld bc,128
    ldir
    ld hl,screen_seed
    ld de,0x4000
    ld bc,6912
    ldir
    ld hl,cache_seed
    ld de,(cache_address)
    ld bc,24
    ldir
    ld hl,(state_seed)
    ld (0x5fe8),hl
    ld hl,text_seed
    ld a,(kind_seed)
    or a
    jr nz,start_clock
    call _netchesszx_asm_timer_game
    jr start_paint
start_clock:
    call _netchesszx_asm_timer_clock
start_paint:
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld (saved_sp),sp
    xor a
    ld (test_result),a
test_done:
    jp test_done
test_result: defb 255
saved_ix: defw 0
saved_iy: defw 0
saved_sp: defw 0
kind_seed: defb 0
state_seed: defs 2
cache_address: defw 0
cache_seed: defs 24
text_seed: defs 24
font_seed: defs 128
screen_seed: defs 6912
_spectrum_gui_about_visible_state: defb 0
_spectrum_render_menu: ret
_netchesszx_setup_nav_key_alias: ret
_spectrum_frame_wait: ret
_spectrum_uart_background_pump:
_fileui_open:
_fileui_load_open:
_menu_disconnect:
_menu_reset:
_menu_takeback:
_menu_draw:
_menu_resign:
_menu_note:
_menu_flip:
_menu_theme:
_menu_asset:
_menu_hints:
_menu_view:
_game_stats_open:
_help_open:
_about_open:
_spectrum_audio_cue:
_spectrum_gui_notify_msg:
    ret
_netchesszx_audio_mute: defb 0
_setup_restart_requested: defb 0
INCLUDE "asm/spectrum/timer_roll.asm"
''', encoding="ascii")
        for next_target in (False, True):
            binary = temp / ("next.bin" if next_target else "classic.bin")
            symbols = assemble_vector(assembler, harness, [], binary,
                defines=["NETCHESSZX_NEXT_BANKING"] if next_target else [])
            addr = lambda name: symbol_address(symbols, name)
            original = binary.read_bytes()
            assets, offsets = parse_defb_with_offsets((ROOT / "assets" /
                ("next" if next_target else "spectrum") / "ui_runtime_assets.asm").read_text())
            font = assets[offsets["timer_ikkle_packed"]:offsets["timer_ikkle_packed"] + 128]

            def glyph(ch):
                if ch < 33 or ch >= 128:
                    return [0] * 4
                if ch >= 96:
                    ch -= 32
                pair = font[(ch - 32) * 2:(ch - 32) * 2 + 2]
                return [pair[0] >> 4, pair[0] & 15, pair[1] >> 4, pair[1] & 15]

            for kind, old, new in cases:
                for phase in range(5):
                    image = bytearray(original)
                    def seed(label, data):
                        offset = addr(label) - 0x8000
                        image[offset:offset + len(data)] = data
                    cache = 0x5e92 if kind else 0x5e9a
                    seed("font_seed", font)
                    seed("cache_seed", old.ljust(24, b"\0"))
                    seed("text_seed", new.ljust(24, b"\0"))
                    seed("cache_address", cache.to_bytes(2, "little"))
                    seed("kind_seed", bytes([kind]))
                    state = bytearray([0x82, phase] if kind else [phase, 0x83])
                    seed("state_seed", state)
                    screen = bytearray((i * 37 + 91) & 255 for i in range(6912))
                    def put(index, rows):
                        col = (56 if kind else 41) + index
                        dest = (0x52c0 if kind else 0x4240) + col // 2 - 0x4000
                        shift = 0 if col & 1 else 4
                        mask = 15 << shift
                        for row, nibble in enumerate(rows):
                            pos = dest + row * 256
                            screen[pos] = (screen[pos] & ~mask) | (nibble << shift)
                    for index, ch in enumerate(old):
                        put(index, glyph(ch))
                    seed("screen_seed", screen)
                    jobs = [i for i, (a, b) in enumerate(zip(old, new)) if a != b]
                    expected_cache = bytearray(old.ljust(24, b"\0"))
                    for index in jobs:
                        strip = glyph(old[index]) + glyph(new[index])
                        put(index, strip[phase:phase + 4])
                        if phase == 4:
                            expected_cache[index] = new[index]
                    binary.write_bytes(image)
                    result, _, pc, _, _ = execute_vector(emulator, binary, symbols, counter=1000000)
                    case = (next_target, kind, old, new, phase)
                    assert result == 0 and pc == addr("test_done"), case
                    ram = binary.with_suffix(".ram").read_bytes()
                    assert ram[0x4000:0x5b00] == screen, case
                    assert ram[cache:cache + 24] == expected_cache, case
                    state[bool(kind)] = phase | (128 if jobs else 0)
                    assert ram[0x5fe8:0x5fea] == state, case
                    for label, value in (("saved_ix", 0x1234), ("saved_iy", 0x5c3a), ("saved_sp", 0xff00)):
                        assert int.from_bytes(ram[addr(label):addr(label) + 2], "little") == value, case
                    total += 1
    print(f"Roller UI boundary: {total} Classic/Next VRAM, attributes, delayed-cache and ABI cases passed")


if __name__ == "__main__":
    main()
