"""Run linked PGN overlays with their resident helpers; no firmware rebuild."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from test_spectrum_asm_vectors import required_tool, symbol_address

ROOT = Path(__file__).resolve().parents[2]
arguments = argparse.ArgumentParser(description=__doc__)
arguments.add_argument("build", type=Path)
arguments.add_argument("--resident-build", type=Path)
arguments.add_argument("--next", action="store_true")
arguments.add_argument("--spectranext", action="store_true")
args = arguments.parse_args()
resident = args.resident_build or args.build
mapping = (resident / "SHATRANJ.map").read_text()
code = (resident / "SHATRANJ_CODE.bin").read_bytes()
base = symbol_address(mapping, "_overlay_code_slot")
assert base == (0x2000 if args.spectranext else 0x6000 if args.next else 0x6800)
images = {name: (args.build / f"SHATRANJ_{name}.OVL").read_bytes()
          for name in ("PGN_TEXT", "PGN_TAG", "PGN_SAN", "REVIEW_PGN", "RESTORE")}
assert all(len(image) <= (4096 if args.next or args.spectranext else 2048)
           for image in images.values())

with tempfile.TemporaryDirectory(prefix="pgn-z80-") as directory:
    temp = Path(directory)
    probe = temp / "layout.c"
    probe.write_text('#include "spectrum/study/study.h"\n'
                     '#include "spectrum/study/panel.h"\n#include <stddef.h>\n'
                     'const uint8_t layout[] = {sizeof(spectrum_pgn_state_t),'
                     'offsetof(spectrum_pgn_state_t,san),'
                     'offsetof(spectrum_pgn_state_t,byte),'
                     'offsetof(spectrum_pgn_state_t,action),'
                     'offsetof(spectrum_pgn_state_t,status),'
                     'offsetof(netchesszx_pgn_parser_t,result),'
                     'offsetof(netchesszx_pgn_parser_t,tag_active),'
                     'offsetof(netchesszx_pgn_parser_t,text)};\n'
                     'const uint16_t study_layout[] = {'
                     'offsetof(spectrum_study_t,depth),'
                     'offsetof(spectrum_study_t,request),'
                     'offsetof(spectrum_study_t,phase),'
                     'offsetof(spectrum_study_t,result),'
                     'offsetof(spectrum_study_t,record),'
                     'offsetof(spectrum_study_t,move),'
                     'offsetof(spectrum_study_t,owner),'
                     'offsetof(spectrum_study_t,kind),'
                     'offsetof(spectrum_study_t,total),'
                     'offsetof(spectrum_study_t,source.stj.info),'
                     'offsetof(spectrum_study_t,source.stj.meta.ply),'
                     'offsetof(spectrum_study_t,source.stj.meta.flags),'
                     'offsetof(spectrum_study_t,source.stj.meta.timers),'
                     'offsetof(spectrum_study_t,duration),'
                     'offsetof(spectrum_study_t,chat),'
                     'offsetof(spectrum_study_t,pgn_op),'
                     'offsetof(netchesszx_pgn_parser_t,tag),'
                     'STUDY_CHAT_Y(0),STUDY_CHAT_Y(1),STUDY_PANEL_COL,'
                     'offsetof(spectrum_study_t,io)};\n')
    layout_file = temp / "layout.bin"
    subprocess.run([required_tool("zcc"), "+zx", "-vn", "-clib=sdcc_iy", "--no-crt",
                    "-Cl-r0x8000", f"-I{ROOT / 'src'}", str(probe), "-o", str(layout_file)],
                   check=True, capture_output=True)
    layout = layout_file.read_bytes()
    size, san, byte, action, status, result, tag, text = layout[:8]
    (depth, request, phase, resolved, record, move, owner, kind, total,
     info, meta_ply, meta_flags, timers, duration, chat_flags, pgn_op,
     tag_name, date_y, metrics_y, panel_col, io) = (
        int.from_bytes(layout[i:i + 2], "little") for i in range(8, len(layout), 2))
    assert size <= 184
    workspace, context, input_address = 0x5CB6, 0x5FE0, 0x5DD0
    ram = bytearray(65536)
    origin = symbol_address(mapping, "__CODE_head")
    ram[origin:origin + len(code)] = code
    ram[context + 8:context + 16] = b"\xa5" * 8
    source, output = temp / "input.bin", temp / "output.ram"
    calls = 0

    def call(name, entry):
        global ram, calls
        image = images[name]
        assert entry < image[0]
        address = int.from_bytes(image[1 + entry * 2:3 + entry * 2], "little")
        assert base <= address < base + len(image)
        ram[base:base + len(image)] = image
        ram[context:context + 2] = workspace.to_bytes(2, "little")
        harness = (b"\x31\x58\xff\xdd\x21\x34\x12\xfd\x21\x3a\x5c\x21" +
                   context.to_bytes(2, "little") + b"\xcd" + address.to_bytes(2, "little") +
                   b"\x7d\x32\x80\x5e\xed\x73\x81\x5e\xdd\x22\x83\x5e\xfd\x22\x85\x5e")
        done = 0x5000 + len(harness)
        ram[0x5000:done + 1] = harness + b"\x76"
        source.write_bytes(ram)
        subprocess.run([required_tool("z88dk-ticks"), "-mz80", "-l", "0", "-pc", "5000",
                        "-end", f"{done:x}", "-counter", "2000000", "-output", str(output),
                        str(source)], check=True, capture_output=True)
        dumped = output.read_bytes()
        assert int.from_bytes(dumped[0x10006:0x10008], "little") == done, (name, entry)
        ram[:] = dumped[:65536]
        assert ram[0x5E80:0x5E87] == b"\x01\x58\xff\x34\x12\x3a\x5c", (name, entry)
        assert ram[context + 8:context + 16] == b"\xa5" * 8, "context overrun"
        calls += 1
        value = ram[workspace + status]
        return value - 256 if value >= 128 else value

    def game(data, chunk):
        call("PGN_TAG", 1)
        tokens = []
        for start in range(0, len(data), chunk):
            block = data[start:start + chunk]
            ram[input_address:input_address + len(block)] = block
            ram[context + 5:context + 7] = input_address.to_bytes(2, "little")
            ram[context + 7] = len(block)
            while ram[context + 7]:
                before = ram[context + 7]
                rc = call("PGN_TAG" if ram[workspace + tag] else "PGN_TEXT", 0)
                assert ram[context + 7] < before, "pump must consume input"
                pointer = int.from_bytes(ram[context + 5:context + 7], "little")
                assert pointer == input_address + len(block) - ram[context + 7]
                if rc < 0:
                    return rc, tokens
                if rc == 1:
                    token = bytes(ram[workspace + text:workspace + text + 16]).split(b"\0")[0]
                    assert call("PGN_SAN", 0) == 0, token
                    tokens.append(token)
        return call("PGN_TAG", 2), tokens

    valid = b'[ Event"x" ]1.e4 e5 2.Nf3 (2.Bc4 {ignored )}) Nc6*'
    for chunk in (1, 2, 7, 64):
        rc, tokens = game(valid, chunk)
        assert (rc, tokens) == (3, [b"e4", b"e5", b"Nf3", b"Nc6"]), (chunk, rc, tokens)
        assert ram[workspace + result] == 4
    for data, expected in ((b'[FEN"x"]*', -4), (b"e4", -5),
                           (b"e4 (d4 *", -2), (b"e4* e5", -7)):
        rc, _ = game(data, 64)
        assert rc == expected, (data, rc)

    # The native-only counter specialization must retain its full 32-bit range.
    for offset in (0xFFFF, 0xFFFFFF, 0xFFFFFFFF):
        call("PGN_TAG", 1)
        ram[workspace:workspace + 4] = offset.to_bytes(4, "little")
        ram[workspace + byte] = ord(' ')
        ram[context + 7] = 0
        assert call("PGN_TEXT", 0) == 0
        assert int.from_bytes(ram[workspace:workspace + 4], "little") == (offset + 1) & 0xFFFFFFFF

    for token, expected, castle, suffix in (
        (b"O-O", 0, 1, 0), (b"O-O+", 0, 1, 1), (b"O-O#", 0, 1, 2),
        (b"O-O!?", 0, 1, 0), (b"O-O-O+", 0, 2, 1), (b"O-O-O#", 0, 2, 2),
        (b"O-O-O+!?", 0, 2, 1), (b"O-O-O?", 0, 2, 0), (b"e4", 0, 0, 0),
        (b"", -2, 0, 0), (b"O-O-O-O", -2, 0, 0), (b"O-0", -2, 0, 0),
        (b"0-0", -2, 0, 0), (b"O-Ox", -2, 0, 0), (b"OOO", -2, 0, 0),
        (b"O-O+#", -2, 0, 0), (b"O-O-O-O+", -2, 0, 0)):
        call("PGN_TAG", 1)
        ram[workspace + text:workspace + text + len(token) + 1] = token + b"\0"
        assert call("PGN_SAN", 0) == expected, token
        if expected == 0:
            assert ram[workspace + san + 6:workspace + san + 8] == bytes((castle, suffix)), token
        assert ram[workspace + request] == (14 if expected == 0 else 2), token
    for side in (0, 1):
        for token, encoded in ((b"e4", b"\xff\x24\x01"),
                               (b"Nbd2", b"\xf1\x33\x02"),
                               (b"R1e2", b"\x7f\x34\x04"),
                               (b"exd8=Q+", b"\xf4\x03\x81"),
                               (b"O-O", bytes((4 if side else 0x74,
                                                 6 if side else 62, 6))),
                               (b"O-O-O", bytes((4 if side else 0x74,
                                                   2 if side else 58, 6)))):
            call("PGN_TAG", 1)
            ram[workspace + depth:workspace + depth + 2] = bytes((side, 0))
            ram[workspace + text:workspace + text + len(token) + 1] = token + b"\0"
            assert call("PGN_SAN", 0) == 0, token
            assert ram[workspace + action:workspace + action + 3] == encoded, (side, token)
            assert ram[workspace + request] == 14 and ram[workspace + phase] == 23
    # Pass legal source squares back from RULES to the real review encoder.
    # Cover all four low-bit pairs of the destination and a promotion.
    for token, first, last, promo, coords in (
        (b"e4", 52, 36, 0, b"e2e4"),
        (b"Nf3", 62, 45, 0, b"g1f3"),
        (b"Nc6", 1, 18, 0, b"b8c6"),
        (b"exd8=Q+", 12, 3, 1, b"e7d8q"),
    ):
        call("PGN_TAG", 1)
        ram[workspace + text : workspace + text + len(token) + 1] = token + b"\0"
        assert call("PGN_SAN", 0) == 0, token
        ram[workspace + resolved] = 0x80 | first
        call("REVIEW_PGN", 0)
        packed = first | (last << 6) | (promo << 12)
        assert ram[workspace + record : workspace + record + 2] == packed.to_bytes(
            2, "little"
        ), token
        assert (
            ram[workspace + move : workspace + move + len(coords) + 1] == coords + b"\0"
        ), token
        assert ram[workspace + request] == 6 and ram[workspace + phase] == 7, token

    # Capture the actual INFO rows while retaining linked code and decimal
    # formatting. The renderer stub only copies its fixed-width input rows.
    # study_chat_t has a 15-byte entry followed by row/pos/brk/command/stop.
    line = workspace + io + 15 + 5
    log_start, log_cursor, render_stub = 0x4800, 0x47F0, 0x5100
    renderer = symbol_address(mapping, "_spectrum_render_ikkle_abs_at")
    ram[renderer:renderer + 3] = b"\xc3" + render_stub.to_bytes(2, "little")
    render_capture = (
        b"\xf5\xc5\xd5\xe5\xed\x5b" + log_cursor.to_bytes(2, "little") +
        b"\x01\x20\x00\xed\xb0\xed\x53" + log_cursor.to_bytes(2, "little") +
        b"\xe1\xd1\xc1\xf1\xc9"
    )
    ram[render_stub:render_stub + len(render_capture)] = render_capture

    def paint_info():
        ram[line + 1:line + 3] = bytes((panel_col, 7))
        ram[log_cursor:log_cursor + 2] = log_start.to_bytes(2, "little")
        ram[log_start:log_start + 128] = b"\xa5" * 128
        call("RESTORE", 2)
        assert int.from_bytes(ram[log_cursor:log_cursor + 2], "little") == log_start + 128
        rows = [bytes(ram[at:at + 32]) for at in range(log_start, log_start + 128, 32)]
        assert [row[0] for row in rows] == [date_y + i * (metrics_y - date_y) for i in range(4)]
        assert all(row[1:3] == bytes((panel_col, 7)) for row in rows)
        text_rows = [row[3:].split(b"\0")[0].decode("ascii") for row in rows]
        assert all(len(row) <= 27 for row in text_rows)
        assert ram[workspace + request] == 12 and ram[workspace + pgn_op] == 4
        return text_rows

    # Every month, including FAT month bit 3 crossing the byte boundary;
    # maximum encodable year and valid clock fields exercise all high bits.
    for year, month, day, hour, minute in (
        *((2026, month, 1, 16, 5) for month in range(1, 13)),
        (1980, 1, 1, 0, 0), (1999, 12, 31, 23, 59),
        (2000, 2, 29, 9, 9), (2107, 12, 31, 23, 59),
    ):
        ram[workspace:workspace + 476] = bytes(476)
        fat_date = ((year - 1980) << 9) | (month << 5) | day
        fat_time = (hour << 11) | (minute << 5)
        ram[workspace + info + 24:workspace + info + 28] = (
            fat_date.to_bytes(2, "little") + fat_time.to_bytes(2, "little"))
        ram[workspace + info + 21] = 1
        ram[workspace + meta_ply:workspace + meta_ply + 2] = b"\xff\xff"
        ram[workspace + timers:workspace + timers + 3] = bytes((99, 59, 59))
        assert paint_info() == [
            f"DATE: {year:04}.{month:02}.{day:02} {hour:02}:{minute:02}",
            "RESULT: WHITE won", "MOVES: 32768", "DURATION: 99:59:59",
        ]

    for value, expected in (
        ("0:00:00", "00:00:00"), ("1:02:03", "01:02:03"),
        ("99:59:59", "99:59:59"), ("", "UNKNOWN"),
        ("ab:cd:ef", "UNKNOWN"), ("01:60:00", "UNKNOWN"),
        ("01:00:60", "UNKNOWN"), ("12:34:56x", "UNKNOWN"),
    ):
        ram[workspace:workspace + 476] = bytes(476)
        ram[workspace + owner] = 2  # validation's tag-completion handoff
        ram[workspace + kind] = 1
        ram[workspace + phase] = 21
        ram[workspace + chat_flags] = 1
        ram[workspace + tag_name:workspace + tag_name + 9] = b"Duration\0"
        encoded = value.encode("ascii") + b"\0"
        ram[workspace + text:workspace + text + len(encoded)] = encoded
        call("REVIEW_PGN", 0)
        ram[workspace + result] = 4
        ram[workspace + total:workspace + total + 2] = b"\x03\0"
        assert paint_info() == ["DATE: UNKNOWN", "RESULT: UNFINISHED",
                                "MOVES: 2", f"DURATION: {expected}"], value

    for flags, expected in ((0, "UNFINISHED"), (2, "UNKNOWN")):
        ram[workspace:workspace + 476] = bytes(476)
        ram[workspace + meta_flags] = flags
        assert paint_info() == ["DATE: UNKNOWN", f"RESULT: {expected}",
                                "MOVES: 0", "DURATION: 00:00:00"]
    print(
        f"PGN Z80: {calls} real-entry calls; chunks, syntax, castling, move encoding, "
        "counter, INFO FAT stamps/durations, IX/IY/SP/context guards passed"
    )
