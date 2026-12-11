"""Exercise the linked BOARD entry, including its real 16-bit context decoder.

No relink: pass a complete Classic or Next build directory. Paging/interrupts
are outside this test; the target's BOARD page is already mapped in the image.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile

from test_spectrum_asm_vectors import required_tool, symbol_address

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("build", type=Path)
parser.add_argument("--next", action="store_true")
parser.add_argument("--spectranext", action="store_true")
args = parser.parse_args()
mapping = (args.build / "SHATRANJ.map").read_text()
code = (args.build / "SHATRANJ_CODE.bin").read_bytes()
overlay = (args.build / "SHATRANJ_BOARD.OVL").read_bytes()
base = 0x6000 if args.next else 0x2000 if args.spectranext else 0x6800
# APPLY, snapshot save/restore, UNDO and the appended review-notes entry.
assert overlay[0] == 5
entries = [int.from_bytes(overlay[i:i + 2], "little") for i in range(1, 11, 2)]
assert all(base + 11 <= address < base + len(overlay) for address in entries)
entry = entries[0]
state_addresses = [symbol_address(mapping, name) for name in
                   ("_side_to_move", "_castle_rights", "_ep_square")]
pieces = "PNBRQKpnbrqk"


def rules(cells):
    return bytes(0 if c == ord('.') else
                 (pieces.index(chr(c)) + 1 if chr(c).isupper() else
                  -(pieces.index(chr(c)) - 5)) & 255 for c in cells)


def fen_cells(fen):
    return bytearray(''.join('.' * int(c) if c.isdigit() else c
                             for c in fen.replace('/', '')), 'ascii')


def run_entries(cells, state, calls, extra):
    """Run (entry_index, ctx_addr, result_addr) calls in one fastcall harness."""
    image = bytearray(65536)
    origin = symbol_address(mapping, "__CODE_head")
    image[origin:origin + len(code)] = code
    image[base:base + len(overlay)] = overlay
    image[0x5f60:0x5fa0] = cells
    image[0x5fa0:0x5fe0] = rules(cells)
    for address, value in zip(state_addresses, state):
        image[address] = value
    for address, data in extra.items():
        image[address:address + len(data)] = data
    harness = b'\x31\x58\xff'
    for index, ctx, result in calls:
        addr = int.from_bytes(overlay[1 + 2 * index:3 + 2 * index], 'little')
        assert base <= addr < base + len(overlay)
        harness += (b'\x21' + ctx.to_bytes(2, 'little') +
                    b'\xcd' + addr.to_bytes(2, 'little') +
                    b'\x7d\x32' + result.to_bytes(2, 'little'))
    harness += b'\xed\x73\x81\x5e'
    done = 0x5000 + len(harness)
    image[0x5000:done + 1] = harness + b'\x76'
    source.write_bytes(image)
    subprocess.run([required_tool('z88dk-ticks'), '-mz80', '-l', '0',
                    '-pc', '5000', '-end', f'{done:x}', '-counter', '1000000',
                    '-output', str(output), str(source)],
                   capture_output=True, check=True)
    ram = output.read_bytes()
    assert int.from_bytes(ram[0x10006:0x10008], 'little') == done
    return ram


# (name, FEN, state, token, from, to, cells after entry 0, state after, undo)
SPECIAL_CASES = (
    ("e1g1", "4k3/8/8/8/8/8/8/R3K2R", (0, 15, 255), b"e1g1", 60, 62,
     {62: 'K', 61: 'R', 60: '.', 63: '.'}, (1, 12, 255), (60, 62, '.', 15, 255)),
    ("e1c1", "4k3/8/8/8/8/8/8/R3K2R", (0, 15, 255), b"e1c1", 60, 58,
     {58: 'K', 59: 'R', 60: '.', 56: '.'}, (1, 12, 255), (60, 58, '.', 15, 255)),
    ("e8g8", "r3k2r/8/8/8/8/8/8/4K3", (1, 15, 255), b"e8g8", 4, 6,
     {6: 'k', 5: 'r', 4: '.', 7: '.'}, (0, 3, 255), (4, 6, '.', 15, 255)),
    ("e5d6-ep", "4k3/8/8/3pP3/8/8/8/4K3", (0, 0, 19), b"e5d6", 28, 19,
     {19: 'P', 27: '.', 28: '.'}, (1, 0, 255), (28, 19, '.', 0, 19)),
    ("d4e3-ep", "4k3/8/8/8/3pP3/8/8/4K3", (1, 0, 44), b"d4e3", 35, 44,
     {44: 'p', 35: '.', 36: '.'}, (0, 0, 255), (35, 44, '.', 0, 44)),
    ("b2xh8", "4k2r/8/8/8/8/8/1B6/4K3", (0, 15, 255), b"b2h8", 49, 7,
     {7: 'B', 49: '.'}, (1, 11, 255), (49, 7, 'r', 15, 255)),
)


with tempfile.TemporaryDirectory(prefix="board-action-z80-") as directory:
    source = Path(directory) / "input.bin"
    output = Path(directory) / "output.ram"
    cases = [(suffix, False, False) for suffix in range(256)]
    cases += [(ord(p), True, False) for p in "qrbnQRBN"]
    cases += [(ord('q'), False, True)]
    for suffix, black, trailing in cases:
        image = bytearray(65536)
        origin = symbol_address(mapping, "__CODE_head")
        image[origin:origin + len(code)] = code
        image[base:base + len(overlay)] = overlay
        cells = bytearray(b'.' * 64)
        start, end = (54, 61) if black else (9, 2)
        cells[start] = ord('p' if black else 'P')
        cells[end] = ord('B' if black else 'b')
        cells[4], cells[60] = ord('k'), ord('K')
        image[0x5f60:0x5fa0] = cells
        image[0x5fa0:0x5fe0] = rules(cells)
        before_state = bytes([black, 15, 255])
        for address, value in zip(state_addresses, before_state):
            image[address] = value
        token = b'g2f1' if black else b'b7c8'
        image[0x5e20:0x5e26] = token + bytes([suffix, 120 if trailing else 0])
        image[0x5e00:0x5e08] = bytes([0x20, 0x5e, start // 8, start % 8,
                                     end // 8, end % 8, 0x40, 0x5e])
        image[0x5e40:0x5e45] = b'\xa5' * 5
        # z88dk_fastcall context in HL; save uint8 result L and final SP.
        harness = (b'\x31\x58\xff\x21\x00\x5e\xcd' + entry.to_bytes(2, 'little') +
                   b'\x7d\x32\x80\x5e\xed\x73\x81\x5e')
        done = 0x5000 + len(harness)
        image[0x5000:done + 1] = harness + b'\x76'
        source.write_bytes(image)
        subprocess.run([required_tool('z88dk-ticks'), '-mz80', '-l', '0',
                        '-pc', '5000', '-end', f'{done:x}', '-counter', '1000000',
                        '-output', str(output), str(source)],
                       capture_output=True, check=True)
        ram = output.read_bytes()
        assert int.from_bytes(ram[0x10006:0x10008], 'little') == done
        accepted = suffix in b'qrbnQRBN' and not trailing
        assert ram[0x5e80] == accepted, (suffix, black, trailing)
        assert ram[0x5e81:0x5e83] == b'\x58\xff', 'unbalanced stack'
        expected = cells.copy()
        expected_state = before_state
        expected_undo = b'\xa5' * 5
        if accepted:
            expected[start] = ord('.')
            expected[end] = ord(chr(suffix).lower() if black else chr(suffix).upper())
            expected_state = bytes([not black, 15, 255])
            expected_undo = bytes([start | 128, end, cells[end], 15, 255])
        assert ram[0x5f60:0x5fa0] == expected
        assert ram[0x5fa0:0x5fe0] == rules(expected)
        assert bytes(ram[a] for a in state_addresses) == expected_state
        assert ram[0x5e40:0x5e45] == expected_undo
        assert ram[0x5e00:0x5e08] == image[0x5e00:0x5e08], 'context changed'
        assert ram[0x5e20:0x5e26] == image[0x5e20:0x5e26], 'borrowed text changed'
    # Plain moves: z88dk 26468's zsdcc at --max-allocs-per-node 50000 stored
    # undo->from into the promotion flag, so every moved piece became a queen.
    initial = bytearray(b"rnbqkbnrpppppppp" + b"." * 32 + b"PPPPPPPPRNBQKBNR")
    for token, start, end, ep in ((b"e2e4", 52, 36, 44), (b"g1f3", 62, 45, 255)):
        image = bytearray(65536)
        origin = symbol_address(mapping, "__CODE_head")
        image[origin:origin + len(code)] = code
        image[base:base + len(overlay)] = overlay
        image[0x5f60:0x5fa0] = initial
        image[0x5fa0:0x5fe0] = rules(initial)
        for address, value in zip(state_addresses, (0, 15, 255)):
            image[address] = value
        image[0x5e20:0x5e26] = token + b"\0\0"
        image[0x5e00:0x5e08] = bytes([0x20, 0x5e, start // 8, start % 8,
                                     end // 8, end % 8, 0x40, 0x5e])
        image[0x5e40:0x5e45] = b'\xa5' * 5
        harness = (b'\x31\x58\xff\x21\x00\x5e\xcd' + entry.to_bytes(2, 'little') +
                   b'\x7d\x32\x80\x5e\xed\x73\x81\x5e')
        done = 0x5000 + len(harness)
        image[0x5000:done + 1] = harness + b'\x76'
        source.write_bytes(image)
        subprocess.run([required_tool('z88dk-ticks'), '-mz80', '-l', '0',
                        '-pc', '5000', '-end', f'{done:x}', '-counter', '1000000',
                        '-output', str(output), str(source)],
                       capture_output=True, check=True)
        ram = output.read_bytes()
        expected = initial.copy()
        expected[end], expected[start] = initial[start], ord('.')
        assert ram[0x5e80] == 1, token
        assert ram[0x5f60:0x5fa0] == expected, (token, chr(ram[0x5f60 + end]))
        assert ram[0x5fa0:0x5fe0] == rules(expected), token
        assert bytes(ram[a] for a in state_addresses) == bytes([1, 15, ep]), token
        assert ram[0x5e40:0x5e45] == bytes([start, end, ord('.'), 15, 255]), token
        assert ram[0x5e81:0x5e83] == b'\x58\xff', 'unbalanced stack'
    # Castling, en passant and rook-capture rights through entry 0; then the
    # zsdcc-built entry 3 (undo restore) must return to the starting position.
    for name, fen, state, token, start, end, changes, after, undo in SPECIAL_CASES:
        cells = fen_cells(fen)
        undo = bytes([undo[0], undo[1], ord(undo[2]), undo[3], undo[4]])
        extra = {0x5e20: token + b"\0\0",
                 0x5e00: bytes([0x20, 0x5e, start // 8, start % 8,
                                end // 8, end % 8, 0x40, 0x5e]),
                 0x5e40: b'\xa5' * 5,
                 0x5e90: bytes([0x40, 0x5e])}
        expected = cells.copy()
        for index, piece in changes.items():
            expected[index] = ord(piece)
        for calls, want_cells, want_state in (
                ([(0, 0x5e00, 0x5e80)], expected, after),
                ([(0, 0x5e00, 0x5e80), (3, 0x5e90, 0x5e84)], cells, state)):
            ram = run_entries(cells, state, calls, extra)
            assert all(ram[r] == 1 for _, _, r in calls), name
            assert ram[0x5e81:0x5e83] == b'\x58\xff', ('unbalanced stack', name)
            assert ram[0x5f60:0x5fa0] == want_cells, (name, len(calls))
            assert ram[0x5fa0:0x5fe0] == rules(want_cells), (name, len(calls))
            assert bytes(ram[a] for a in state_addresses) == bytes(want_state), (name, len(calls))
            assert ram[0x5e40:0x5e45] == undo, (name, len(calls))
            assert ram[0x5e00:0x5e08] == extra[0x5e00], ('context changed', name)
            assert ram[0x5e90:0x5e92] == extra[0x5e90], ('context changed', name)
            assert ram[0x5e20:0x5e26] == extra[0x5e20], ('borrowed text changed', name)
    # Entry 2 (snapshot restore) replaces board, rules board and state.
    snapshot = fen_cells("r3k2r/pppq1ppp/8/3pP3/8/8/PPP2PPP/R3K2R")
    extra = {0x5d00: bytes(snapshot) + bytes([0, 5, 19]), 0x5ea0: bytes([0x00, 0x5d])}
    ram = run_entries(initial, (0, 15, 255), [(2, 0x5ea0, 0x5e80)], extra)
    assert ram[0x5e80] == 1, 'snapshot'
    assert ram[0x5e81:0x5e83] == b'\x58\xff', ('unbalanced stack', 'snapshot')
    assert ram[0x5f60:0x5fa0] == snapshot, 'snapshot'
    assert ram[0x5fa0:0x5fe0] == rules(snapshot), 'snapshot'
    assert bytes(ram[a] for a in state_addresses) == bytes([0, 5, 19]), 'snapshot'
    assert ram[0x5d00:0x5d43] == extra[0x5d00], 'snapshot changed'
    assert ram[0x5ea0:0x5ea2] == extra[0x5ea0], 'context changed'
    total = len(cases) + 2 + len(SPECIAL_CASES) + 1
    target = 'Next' if args.next else 'Spectranext' if args.spectranext else 'Classic'
    print(f"BOARD {target}: {total} real-entry cases passed; semantic state, rejection, undo and SP")
