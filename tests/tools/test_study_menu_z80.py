"""Exercise the linked REVIEW descriptor and its real callbacks in Z80."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from asm_harness import required_tool, symbol_address


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--next", action="store_true")
    parser.add_argument("--spectranext", action="store_true")
    args = parser.parse_args()
    mapping = (args.build / "SHATRANJ.map").read_text()
    study_map = (args.build / "ovl/STUDY/SHATRANJ_STUDY.map").read_text()
    code = (args.build / "SHATRANJ_CODE.bin").read_bytes()
    image = (args.build / "SHATRANJ_STUDY.OVL").read_bytes()
    base = symbol_address(mapping, "_overlay_code_slot")
    assert base == (0x2000 if args.spectranext else 0x6000 if args.next else 0x6800)
    ram = bytearray(65536)
    origin = symbol_address(mapping, "__CODE_head")
    ram[origin:origin + len(code)] = code
    ram[base:base + len(image)] = image
    # PLAY groups START and GOTO; THEME adds FLIP, optional VIEW and COORD/SAN
    # after BOARD and ASSET; HELP and EXIT are direct tabs 4 and 5.
    board3d = re.search(r"^_spectrum_next_3d_start_view\s*=", mapping,
                        re.MULTILINE) is not None
    theme_items = 5 if board3d else 4
    callbacks = 5 + theme_items
    descriptor = symbol_address(study_map, "_spectrum_study_menu")
    assert base <= descriptor < base + len(image) - 11
    assert ram[descriptor] == 5
    assert ram[descriptor + 7:descriptor + 12] == bytes((
        (callbacks - 3) * 8, 2, 2 * 8 + theme_items,
        (callbacks - 2) * 8, (callbacks - 1) * 8))
    labels = int.from_bytes(ram[descriptor + 1:descriptor + 3], "little")
    sub_labels = int.from_bytes(ram[descriptor + 3:descriptor + 5], "little")
    assert bytes(ram[labels:labels + 27]) == b"FILE\0PLAY \0THEME\0HELP\0EXIT\0"
    sub_text = (b"STARTGOTO BOARDASSETFLIP " + (b"VIEW " if board3d else b"") +
                b"COORD")
    assert bytes(ram[sub_labels:sub_labels + len(sub_text)]) == sub_text
    table = int.from_bytes(ram[descriptor + 5:descriptor + 7], "little")
    for index in range(callbacks):
        callback = int.from_bytes(ram[table + 2 * index:
                                      table + 2 + 2 * index], "little")
        assert base <= callback < base + len(image)

    # Rendering has its own pixel/attribute vectors. Here stub only that
    # boundary, leaving descriptor traversal, dispatch and callbacks real.
    ram[symbol_address(mapping, "_spectrum_render_menu")] = 0xC9
    ram[symbol_address(mapping, "_spectrum_gui_about_visible_state")] = 0
    cases = ((0, 0, 0x91), (1, 1, 0x99), (1, 2, 0x9A),
             (2, 1, 0x8F), (2, 2, 0x95), (2, 3, 0x8B), (3, 0, 0x9B),
             (4, 0, 0x8A))
    if board3d:
        cases += ((2, 4, 0x98), (2, 5, 0x97))
    else:
        cases += ((2, 4, 0x97),)
    ticks = required_tool("z88dk-ticks")
    with tempfile.TemporaryDirectory(prefix="study-menu-z80-") as directory:
        source = Path(directory) / "input.bin"
        output = Path(directory) / "output.ram"
        for focus, item, action in cases:
            memory = bytearray(ram)
            memory[0x5CB6:0x5CB6 + 476] = bytes(476)
            memory[symbol_address(mapping, "_netchesszx_board_theme_index")] = 2
            memory[symbol_address(mapping, "_netchesszx_piece_set_index")] = 1
            harness = bytearray(b"\x31\x58\xff\xdd\x21\x34\x12\xfd\x21\x3a\x5c")
            harness += b"\xcd" + symbol_address(mapping, "_spectrum_setup_sync_visuals").to_bytes(2, "little")
            harness += b"\x21" + descriptor.to_bytes(2, "little")
            harness += b"\xcd" + symbol_address(mapping, "_taboption_set_menu").to_bytes(2, "little")
            for name, value in (("taboption_visible_addr", 1),
                                ("taboption_focus_addr", focus), ("taboption_item_addr", item)):
                harness += bytes((0x3E, value, 0x32))
                harness += symbol_address(mapping, name).to_bytes(2, "little")
            harness += b"\x2e\x0d\xcd"
            harness += symbol_address(mapping, "_spectrum_gui_handle_menu_key").to_bytes(2, "little")
            harness += b"\x7d\x32\x90\x5f\xed\x73\x91\x5f\xdd\x22\x93\x5f\xfd\x22\x95\x5f"
            done = 0x5000 + len(harness)
            memory[0x5000:done + 1] = harness + b"\x76"
            source.write_bytes(memory)
            subprocess.run([ticks, "-mz80", "-l", "0", "-pc", "5000", "-end", f"{done:x}",
                            "-counter", "2000000", "-output", str(output), str(source)],
                           check=True, capture_output=True)
            dumped = output.read_bytes()
            assert int.from_bytes(dumped[0x10006:0x10008], "little") == done, (focus, item)
            assert dumped[0x5F90:0x5F97] == b"\x00\x58\xff\x34\x12\x3a\x5c", (focus, item)
            assert dumped[symbol_address(mapping, "taboption_visible_addr")] == 0
            assert dumped[symbol_address(mapping, "_setup_focus_board_theme")] == 2
            assert dumped[symbol_address(mapping, "_setup_choice") + 5] == 1
            assert dumped[symbol_address(mapping, "_setup_focus_choice") + 5] == 1
            changes = [(i, value) for i, value in enumerate(dumped[0x5CB6:0x5CB6 + 476]) if value]
            assert len(changes) == 1 and changes[0][1] == action, (focus, item, changes)
    target = "SpectraNext" if args.spectranext else "Next" if args.next else "Classic"
    print(f"Linked REVIEW menu: {len(cases)} callbacks and IX/IY/SP passed ({target})")


if __name__ == "__main__":
    main()
