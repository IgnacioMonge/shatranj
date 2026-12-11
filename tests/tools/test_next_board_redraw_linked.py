"""Exercise the Next GUI repaint and its 32-slot allocator with the extension mapped."""

from pathlib import Path
import subprocess
import sys
import tempfile

from test_spectrum_asm_vectors import required_tool, symbol_address


def occupied(board, flipped):
    return sorted(
        63 - i if flipped else i for i, piece in enumerate(board) if piece != ord(".")
    )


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
