"""Exercise the Next GUI repaint and its 32-slot allocator with the extension mapped."""

from pathlib import Path
import subprocess
import sys
import tempfile

from asm_harness import required_tool, symbol_address


def occupied(board, flipped):
    return sorted(
        63 - i if flipped else i for i, piece in enumerate(board) if piece != ord(".")
    )


def check_extension(image, address):
    import z80

    cpu = z80.Z80Machine()
    cpu.set_memory_block(0, bytes(image))
    cpu.set_memory_block(0x2000, bytes(image[:0x2000]))
    cpu.set_breakpoint(0x6000)
    rows, writes = {}, []
    cpu.set_input_callback(lambda port: rows.get(port >> 8, 255))
    cpu.set_output_callback(lambda port, value: writes.append((port, value)))

    def call(name):
        cpu.pc, cpu.sp = address(name), 0xFF00
        cpu.set_memory_block(cpu.sp, b"\x00\x60")
        cpu.ticks_to_stop = 100000
        for _ in range(8):
            cpu.run()
            if cpu.pc == 0x6000:
                assert cpu.sp == 0xFF02
                return cpu.l
        raise AssertionError(name)

    def press(*ports):
        for row in ports:
            rows[row] = 0xFE
        call("next_ext_input_frame_tick")
        rows.clear()
        call("next_ext_input_frame_tick")

    for modifier, event in ((None, ord("a")), (0x7F, 0x8A), (0xF7, 0x90)):
        press(0xFD)  # A
        press(0xFB)  # Q
        if modifier:
            press(0xFE, modifier)
            press(0xFD)
        assert call("_spectrum_key_poll") == event
        assert call("_spectrum_key_poll") == (0 if modifier else ord("q"))
        assert call("_spectrum_key_poll") == 0
    press(0xFD)
    call("next_ext_input_flush")
    assert call("_spectrum_key_poll") == 0

    cpu.set_memory_block(address("piece_slot_squares"), b"\xff" * 64 + bytes(32))
    for square in range(64):
        row, col = divmod(square, 8)
        cpu.memory[address("board_row")] = row
        cpu.memory[address("board_col")] = col
        cpu.a = ord(".")
        call("next_ext_draw_one_board_square")
        assert writes[-1] == (0x57, 0x80 + 12 + ((row + col) & 1))
        call("next_ext_marker_set_hint")
        assert writes[-1] == (0x57, 0x80 + 22)
        for selected in (0, 1):
            cpu.memory[address("tmp_attr")] = selected
            call("next_ext_draw_square_mark")
            assert writes[-1] == (0x57, 0x80 + 24 + selected)
        cpu.a = ord(".")
        call("next_ext_draw_one_board_square")
        assert cpu.memory[address("marker_slot_squares")] == 255
        assert cpu.memory[address("marker_slot_flags")] == 0


def check(build):
    mapping = (build / "SHATRANJ.map").read_text()

    def address(symbol):
        return symbol_address(mapping, symbol)

    image = bytearray(65536)
    core = (build / "SHATRANJ_CODE.bin").read_bytes()
    origin = address("__CODE_head")
    image[origin : origin + len(core)] = core
    # Stage MMU1's boot contents in slot 0 for the harness to copy to page 32.
    extension = (build / "SHATRANJ_EXTENSION.BIN").read_bytes()
    assets = (build / "SHATRANJ.DAT").read_bytes()[: address("asset_load_size")]
    offset = address("asset_load_addr") - address("next_extension_org")
    assert len(extension) <= offset and offset + len(assets) <= 0x2000
    image[: len(extension)] = extension
    image[offset : offset + len(assets)] = assets

    check_extension(image, address)

    # After e2e4, with a7a5 undone. The repaint starts with a5's slot occupied.
    board = bytearray(b"rnbqkbnrpppppppp" + b"." * 32 + b"PPPPPPPPRNBQKBNR")
    board[52], board[36] = ord("."), ord("P")
    before_undo = board.copy()
    before_undo[8], before_undo[24] = ord("."), ord("p")
    image[0x5F60:0x5FA0] = board
    image[address("_spectrum_gui_board_pieces_visible")] = 1
    markers = address("marker_slot_squares")
    image[markers : markers + 32] = b"\xff" * 32
    slots = address("piece_slot_squares")
    init = (
        b"\xf3\x31\x58\xff\xed\x91\x51\x20"  # DI, SP=0xff58, MMU1=32
        b"\x21\x00\x00\x11\x00\x20\x01\x00\x20\xed\xb0"  # LDIR 8K from 0 to 0x2000
    )
    done = 0x6000 + len(init) + 3
    ticks = [required_tool("z88dk-ticks"), "-mz80n", "-b", "zxn", "-l", "0"]

    with tempfile.TemporaryDirectory() as directory:
        binary, output = (Path(directory) / name for name in ("board.bin", "board.ram"))
        for flipped in (False, True):
            image[address("_spectrum_gui_board_flipped")] = flipped
            for name, cells, old_flip in (
                ("redraw_board_squares", before_undo, flipped),
                ("redraw_board_view", board, not flipped),
            ):
                image[slots : slots + 32] = occupied(cells, old_flip)
                call = address("_spectrum_gui_" + name).to_bytes(2, "little")
                image[0x6000:done] = init + b"\xcd" + call
                binary.write_bytes(image)
                subprocess.run(
                    ticks
                    + [
                        "-pc",
                        "6000",
                        "-end",
                        f"{done:x}",
                        "-counter",
                        "3000000",
                        "-output",
                        str(output),
                        str(binary),
                    ],
                    capture_output=True,
                    check=True,
                )
                ram = output.read_bytes()
                assert int.from_bytes(ram[0x10006:0x10008], "little") == done, name
                actual = sorted(ram[slots : slots + 32])
                assert actual == occupied(board, flipped), (name, flipped, actual)
    print("Next linked TAKEBACK and FLIP keep all 32 sprite slots in both orientations")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
