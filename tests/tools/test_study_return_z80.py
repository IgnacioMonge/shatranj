"""Exercise linked Study return flags, source requests and fixed-workspace helpers."""

import argparse
import binascii
from pathlib import Path
import re
import subprocess
import tempfile

from asm_harness import ROOT, required_tool, symbol_address


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    mapping = (args.build / "SHATRANJ.map").read_text()
    code = (args.build / "SHATRANJ_CODE.bin").read_bytes()
    origin = symbol_address(mapping, "__CODE_head")
    entry = symbol_address(mapping, "_spectrum_study_run")
    flush = symbol_address(mapping, "_spectrum_input_flush_until_release")
    slot = symbol_address(mapping, "_overlay_code_slot")
    classic_ram = "ovl_review_ram_capacity" in mapping
    next_target = slot == 0x6000

    with tempfile.TemporaryDirectory(prefix="study-return-z80-") as directory:
        temp = Path(directory)
        probe = temp / "layout.c"
        fields = ("key", "error", "phase", "ui_phase", "request", "owner", "pgn_op",
                  "result", "depth", "io_op", "io_len", "io_offset", "path", "io",
                  "move", "source.pgn.status", "source.pgn.san", "source.pgn.action",
                  "count", "expected_crc", "source.stj.b64", "seen", "input", "input_len",
                  "batch_count", "record", "check", "source.pgn.parser.text", "kind", "source_offset",
                  "total", "cursor", "target", "jump", "input_pos", "view_valid", "view_row",
                  "marked", "panel_neg_rows", "panel_neg_half", "key_held", "note_low",
                  "source.pgn.parser.result", "source.stj.info",
                  "source.stj.meta.flags", "cache_owned", "notes", "chat")
        if classic_ram:
            fields += ("ram_bytes",)
        probe.write_text(
            '#include "spectrum/study/study.h"\n#include "spectrum/ui/menu.h"\n'
            '#include <stddef.h>\nconst uint16_t layout[] = {'
            'NETCHESSZX_LOWRAM_MOVE_LOG_ADDR,SPECTRUM_STUDY_ARENA_SIZE,'
            'sizeof(spectrum_study_t),'
            'STUDY_EXIT,SPECTRUM_GUI_KEY_MENU_FILE,SPECTRUM_PGN_INIT,' +
            ','.join(f'offsetof(spectrum_study_t,{field})' for field in fields) + '};\n')
        layout_file = temp / "layout.bin"
        subprocess.run([required_tool("zcc"), "+zx", "-vn", "-clib=sdcc_iy", "--no-crt",
                        *(["-DNETCHESSZX_CLASSIC_BOOT"] if classic_ram else []),
                        *(["-DNETCHESSZX_NEXT"] if next_target else []),
                        "-Cl-r0x8000", f"-I{ROOT / 'src'}", str(probe), "-o", str(layout_file)],
                       check=True, capture_output=True)
        layout = layout_file.read_bytes()
        assert len(layout) == 2 * (6 + len(fields))
        workspace, arena, workspace_size, exit_action, file_key, pgn_init, *offsets = (
            int.from_bytes(layout[i:i + 2], "little") for i in range(0, len(layout), 2))
        offsets = dict(zip(fields, offsets))
        assert exit_action == 0 and workspace + arena <= 0x5F90 and workspace_size <= arena
        source, dumped = temp / "input.bin", temp / "output.ram"

        # SpectraNext: STUDY's installer copies the controller to the loading
        # stage. Its LDIR runs here from a copy of the overlay at 0x1000.
        controller = None
        if slot == 0x2000:
            image = (args.build / "SHATRANJ_STUDY.OVL").read_bytes()
            install = re.search(
                rb"\x21..\x11\x20\x68\x01(..)\xed\xb0\x2e\x01\xc9", image, re.S)
            length = int.from_bytes(install[1], "little")
            controller = image[install.end():install.end() + length]
            assert len(controller) == length <= 1024

        def memory(loads=True):
            ram = bytearray(65536)
            ram[origin:origin + len(code)] = code
            ram[0x5FE0:0x5FE2] = workspace.to_bytes(2, "little")
            if controller is not None:
                ram[0x1000:0x1000 + len(controller)] = controller
                run = symbol_address(mapping, "_spectrum_overlay_exec_cached")
                stub = bytes.fromhex("2100101120680100002e01c9")
                stub = (stub[:7] + len(controller).to_bytes(2, "little")
                        + b"\xed\xb0" + stub[9:]) if loads else b"\x2e\x00\xc9"
                ram[run:run + len(stub)] = stub
            return ram

        def call(ram, address, argument=0x5FE0, expected=1):
            harness = bytearray.fromhex("f33158ffdd213412fd213a5c21")
            harness += argument.to_bytes(2, "little") + b"\xcd" + address.to_bytes(2, "little")
            harness += bytes.fromhex("7d32905fed73915fdd22935ffd22955f")
            done = 0x4000 + len(harness)
            ram[0x4000:done + 1] = harness + b"\x76"
            source.write_bytes(ram)
            subprocess.run([required_tool("z88dk-ticks"), "-mz80", "-l", "0", "-pc", "4000",
                            "-end", f"{done:x}", "-counter", "2000000", "-output", str(dumped),
                            str(source)], check=True, capture_output=True)
            result = dumped.read_bytes()
            assert int.from_bytes(result[0x10006:0x10008], "little") == done, "did not return"
            if expected is not None:
                assert result[0x5F90] == expected, (result[0x5F90], expected)
            assert result[0x5F91:0x5F97] == bytes.fromhex("58ff34123a5c"), "SP/IX/IY"
            return result

        cases = ((0, 0, 0), (1, 0, 2), (0, file_key, 8),
                 (1, file_key, 10), (4, file_key, 10))
        for error, key, expected in cases:
            ram = memory()
            # Both flushes request EXIT and inject flags; no filesystem/board I/O.
            stub = bytearray.fromhex("e5d5c521") + workspace.to_bytes(2, "little")
            stub += b"\x11" + (workspace + 1).to_bytes(2, "little")
            stub += b"\x01" + (arena - 1).to_bytes(2, "little") + bytes.fromhex("af77edb0")
            for offset, value in ((offsets["error"], error), (offsets["key"], key)):
                stub += bytes((0x3E, value, 0x32)) + (workspace + offset).to_bytes(2, "little")
            stub += bytes.fromhex("c1d1e1c9")
            ram[0x4800:0x4800 + len(stub)] = stub
            ram[flush:flush + 3] = b"\xc3\x00\x48"
            ram[0x4500:0x4509] = b"TEST.PGN\0"
            call(ram, entry, 0x4500, expected)

        if controller is not None:
            call(memory(loads=False), entry, 0x4500, 6)

        overlay_cases = 0
        goto_reads = []

        if next_target:
            study_image = (args.build / "SHATRANJ_STUDY.OVL").read_bytes()
            study_entry = int.from_bytes(study_image[1:3], "little")

            def study_memory(values):
                ram = memory()
                ram[slot:slot + len(study_image)] = study_image
                for name in ("_spectrum_gui_hide_menu", "_taboption_set_menu",
                             "_spectrum_gui_redraw_board_squares", "_spectrum_frame_wait"):
                    ram[symbol_address(mapping, name)] = 0xC9
                for field, value in values.items():
                    size = 2 if field in ("total", "cursor", "target", "view_row", "marked",
                                          "panel_neg_rows", "panel_neg_half") else 1
                    start = workspace + offsets[field]
                    ram[start:start + size] = value.to_bytes(size, "little")
                return ram

            def field(ram, name, size=1):
                start = workspace + offsets[name]
                return int.from_bytes(ram[start:start + size], "little")

            def record(index):
                packed = (index % 64) | ((index * 7 + 1) % 64) << 6 | (index % 5) << 12
                return packed.to_bytes(2, "little") + bytes((index & 255,)) * 13

            def coordinates(index):
                packed = int.from_bytes(record(index)[:2], "little")
                squares = (packed & 63, (packed >> 6) & 63)
                text = "".join(chr(97 + (sq & 7)) + str(8 - (sq >> 3)) for sq in squares)
                return (text + ("qrbn"[(packed >> 12) - 1] if packed >> 12 else "")).encode()

            # Only cache and BOARD effects are supplied by the harness. All
            # batching, record decoding and cursor updates run in linked STUDY.
            for cursor, target in ((100, 200), (200, 100)):
                ram = study_memory(dict(cursor=cursor, target=target, total=304,
                                        jump=1, ui_phase=7, result=1))
                reads = moves = 0
                for _ in range(130):
                    ram = bytearray(call(ram, study_entry)[:65536])
                    action = field(ram, "request")
                    if action == 3:
                        current = field(ram, "cursor", 2)
                        first = current if target > cursor else current - 4
                        assert field(ram, "io_op") == 2
                        assert field(ram, "io_offset", 4) == first, (cursor, moves, first)
                        assert field(ram, "io_len") == 60, (cursor, moves, field(ram, "io_len"))
                        start = workspace + offsets["io"]
                        ram[start:start + 60] = b"".join(record(i) for i in range(first, first + 4))
                        reads += 1
                    elif action in (6, 7):
                        assert action == (6 if target > cursor else 7)
                        index = cursor + moves if action == 6 else cursor - moves - 1
                        start = workspace + offsets["record"]
                        assert ram[start:start + 15] == record(index), (cursor, moves, "record")
                        start = workspace + offsets["move"]
                        assert bytes(ram[start:start + 6]).split(b"\0")[0] == coordinates(index)
                        moves += 1
                    else:
                        assert action == 1 and not field(ram, "jump"), (cursor, moves, action)
                        assert field(ram, "cursor", 2) == target and moves == 100
                        break
                    ram[workspace + offsets["result"]] = 1
                    ram[workspace + offsets["request"]] = 1
                else:
                    raise AssertionError("linked GOTO did not arrive")
                assert reads == 25
                goto_reads.append(reads)

            for key, index, phase in ((ord("p"), 100, 4), (ord("o"), 99, 3)):
                ram = study_memory(dict(cursor=100, total=304, ui_phase=2, view_valid=1,
                                        marked=100, view_row=49, panel_neg_rows=65517,
                                        panel_neg_half=65527))
                address = symbol_address(mapping, "_spectrum_key_poll")
                ram[address:address + 3] = bytes((0x2E, key, 0xC9))
                result = call(ram, study_entry)
                assert field(result, "request") == 3 and field(result, "io_op") == 2
                assert field(result, "io_len") == 15 and field(result, "io_offset", 4) == index
                assert field(result, "ui_phase") == phase and not field(result, "jump")

        def overlay_case(module, inputs, expected, private=None, failed_open=False,
                         ram_result=None, read_data=None, entry_index=0):
            nonlocal overlay_cases
            ram = memory()
            image = (args.build / f"SHATRANJ_{module}.OVL").read_bytes()
            ram[slot:slot + len(image)] = image
            for field, value in inputs.items():
                data = value if isinstance(value, bytes) else bytes((value,))
                start = workspace + offsets[field]
                ram[start:start + len(data)] = data
            if failed_open:
                # Only intercept the filesystem boundary; execute offset conversion.
                ovl_map = (args.build / f"ovl/{module}/SHATRANJ_{module}.map").read_text()
                ram[symbol_address(ovl_map, "_esx_handle")] = 0
                for name in ("_esx_fopen", "_study_open_update"):
                    ram[symbol_address(ovl_map, name)] = 0xC9
            if ram_result is not None:
                ovl_map = (args.build / f"ovl/{module}/SHATRANJ_{module}.map").read_text()
                address = symbol_address(ovl_map, "_study_ram_transfer")
                stub = bytes.fromhex("22904e21") + ram_result.to_bytes(2, "little") + b"\xc9"
                ram[address:address + len(stub)] = stub
            if read_data is not None:
                ovl_map = (args.build / f"ovl/{module}/SHATRANJ_{module}.map").read_text()
                def word(name):
                    return symbol_address(ovl_map, name).to_bytes(2, "little")
                stubs = {
                    "_esx_fopen": b"\x3e\x01\x32" + word("_esx_handle") + b"\xc9",
                    "_study_seek32": b"\x21\x01\x00\xc9",
                    "_esx_fclose": b"\x21\x00\x00\xc9",
                    "_study_read": b"\x2a" + word("_esx_buf") +
                        b"\xeb\x21\x00\x4d\x01" + len(read_data).to_bytes(2, "little") +
                        b"\xed\xb0\x21" + len(read_data).to_bytes(2, "little") +
                        b"\x22" + word("_esx_result") + b"\x21\x01\x00\xc9",
                }
                ram[0x4D00:0x4D00 + len(read_data)] = read_data
                for i, (name, stub) in enumerate(stubs.items()):
                    address = 0x4B00 + i * 64
                    ram[address:address + len(stub)] = stub
                    target = symbol_address(ovl_map, name)
                    ram[target:target + 3] = b"\xc3" + address.to_bytes(2, "little")
            if private:
                ovl_map = (args.build / f"ovl/{module}/SHATRANJ_{module}.map").read_text()
                address = symbol_address(ovl_map, private)
            else:
                offset = 1 + 2 * entry_index
                address = int.from_bytes(image[offset:offset + 2], "little")
            result = call(ram, address, expected=None if private else 1)
            overlay_cases += 1
            for field, value in expected.items():
                data = value if isinstance(value, bytes) else bytes((value,))
                start = workspace + offsets[field]
                actual = bytes(result[start:start + len(data)])
                assert actual == data, (module, field, "expected", data.hex(), "got", actual.hex())
            return result

        for module, good, bad, error, phase, op, length in (
            ("REVIEW", b"TEST.STJ\0", b"TEST.PGN\0", 2, 1, 5, 108),
            ("REVIEW_PGN", b"TEST.PGN\0", b"TEST.STJ\0", 4, 3, 3, 0),
            ("REVIEW_PGN", b"/SYS/CONFIG/TOURNE~2.pGn\0", b"X.PGN.BIN\0", 4, 3, 3, 0),
            ("REVIEW_PGN", b"/SYS/CONFIG/\xadA.B!'~1.pgn\0", b"N\0", 4, 3, 3, 0)):
            overlay_case(module, {"path": bad}, {"error": error, "ui_phase": 8, "request": 1})
            overlay_case(module, {"path": good},
                         {"phase": phase, "owner": 2, "request": 3, "io_op": op, "io_len": length})
            if module == "REVIEW":
                overlay_case(module, {"phase": 7, "result": 1, "depth": b"\x02\0"},
                             {"phase": 8, "owner": 2, "request": 3, "io_op": 1,
                              "io_len": 15, "io_offset": b"\x02\0\0\0"})
        overlay_case("REVIEW_PGN", {"phase": 19},
                     {"pgn_op": pgn_init, "phase": 20, "owner": 2, "request": 12})
        # SAN to one RULES_RESOLVE request: Nbd2 for White, O-O-O for Black.
        overlay_case("PGN_SAN", {"phase": 22, "owner": 2,
                                 "source.pgn.parser.text": b"Nbd2\0"},
                     {"phase": 23, "owner": 2, "request": 14,
                      "source.pgn.action": b"\xf1\x33\x02"})
        overlay_case("PGN_SAN", {"phase": 22, "owner": 2, "depth": b"\1\0",
                                 "source.pgn.parser.text": b"O-O-O\0"},
                     {"phase": 23, "owner": 2, "request": 14,
                      "source.pgn.action": b"\x04\x02\x06"})
        overlay_case("PGN_SAN", {"phase": 22, "source.pgn.parser.text": b"O-0\0"},
                     {"phase": 22, "request": 2, "source.pgn.status": b"\xfe"})
        for count in range(4):
            record = bytes(range(15))
            pending = b"\xa5" * (count * 15)
            expected = {"batch_count": count + 1, "depth": bytes((count + 1, 0)),
                        "io": pending + record}
            if count == 3:
                expected.update(phase=8, owner=2, request=3, io_op=1, io_len=60,
                                io_offset=bytes(4))
            else:
                expected.update(phase=25, owner=2, request=2, result=1)
            overlay_case("REVIEW_PGN", {"phase": 7, "result": 1, "check": 1,
                                       "depth": bytes((count, 0)), "batch_count": count,
                                       "record": record, "io": pending}, expected)
        for count in (1, 2, 3):
            overlay_case("REVIEW_PGN", {"phase": 26, "result": 1,
                                       "source.pgn.status": 3, "batch_count": count,
                                       "depth": bytes((count, 0))},
                         {"phase": 29, "request": 3, "io_op": 1,
                          "io_len": count * 15, "io_offset": bytes(4)})
        overlay_case("REVIEW_PGN", {"phase": 7, "result": 1, "batch_count": 2,
                                   "depth": (954).to_bytes(2, "little")},
                     {"phase": 8, "request": 3, "io_len": 45,
                      "io_offset": (952).to_bytes(4, "little")})
        overlay_case("REVIEW_PGN", {"phase": 29, "result": 0},
                     {"error": 1, "ui_phase": 8, "request": 1})
        overlay_case("REVIEW_PGN", {"phase": 23, "result": 0x80 | 52,
                                  "source.pgn.action": b"\xff\x24\x01"},
                     {"phase": 7, "owner": 2, "request": 6, "move": b"e2e4\0\0"})
        overlay_case("REVIEW_PGN", {"phase": 23, "result": 0},
                     {"error": 4, "ui_phase": 8, "request": 1})
        # REVIEW consumes the high-bit word; BOARD handles the retained-note
        # index before returning the original UNDO read to the coordinator.
        undo = {"depth": b"\2\0", "input_len": 2, "input": b"\0\x80"}
        overlay_case("REVIEW", {**undo, "phase": 4, "seen": b"\1\0", "count": b"\2\0"},
                     {"phase": 16, "owner": 2, "request": 16, "input_pos": 2})
        overlay_case("BOARD", {**undo, "phase": 16, "owner": 2, "input_pos": 2},
                     {"phase": 9, "owner": 2, "request": 3, "io_op": 2,
                      "io_len": 15, "io_offset": b"\1\0\0\0"}, entry_index=4)
        overlay_case("BOARD", {"phase": 16, "owner": 2, "input_pos": 2,
                               "input": b"\3\x81", "source_offset": b"\x6c\0\0\0"},
                     {"phase": 4, "request": 2, "seen": b"\1\0", "note_low": b"\2\0"},
                     entry_index=4)
        # BOARD phases 17..19 patch the final SAN with '=' / '$' or finish.
        overlay_case("BOARD", {"phase": 17, "owner": 2, "kind": 1, "cache_owned": 1,
                               "depth": b"\3\0", "source.pgn.parser.result": 1},
                     {"phase": 18, "owner": 16, "request": 3, "io_op": 2,
                      "io_len": 15, "io_offset": b"\2\0\0\0"}, entry_index=4)
        overlay_case("BOARD", {"phase": 17, "owner": 2, "kind": 1, "cache_owned": 1,
                               "depth": b"\4\0", "check": 2, "source.pgn.parser.result": 2},
                     {"owner": 1, "ui_phase": 1, "request": 4, "total": b"\4\0"},
                     entry_index=4)
        stj_draw = bytearray(32)
        stj_draw[21] = 3
        stj_draw[22] = 4
        overlay_case("BOARD", {"phase": 17, "owner": 2, "kind": 0, "cache_owned": 1,
                               "depth": b"\2\0", "source.stj.info": bytes(stj_draw)},
                     {"phase": 18, "owner": 16, "request": 3, "io_op": 2,
                      "io_len": 15, "io_offset": b"\1\0\0\0"}, entry_index=4)
        overlay_case("BOARD", {"phase": 18, "owner": 16, "kind": 1, "cache_owned": 1,
                               "depth": b"\3\0", "result": 1, "io_len": 15,
                               "source.pgn.parser.result": 1,
                               "io": bytes(7) + b"Nf3\0\0\0\0\0"},
                     {"phase": 19, "request": 3, "io_op": 1, "io_len": 15,
                      "io_offset": b"\2\0\0\0",
                      "io": bytes(7) + b"Nf3$\0\0\0\0"}, entry_index=4)
        overlay_case("BOARD", {"phase": 18, "owner": 16, "kind": 1, "cache_owned": 1,
                               "depth": b"\4\0", "result": 1, "io_len": 15,
                               "source.pgn.parser.result": 2,
                               "io": bytes(7) + b"exd8=Q+\0"},
                     {"phase": 19, "request": 3, "io_op": 1, "io_len": 15,
                      "io_offset": b"\3\0\0\0",
                      "io": bytes(7) + b"exd8=Q$\0"}, entry_index=4)
        overlay_case("BOARD", {"phase": 18, "owner": 16, "kind": 1, "cache_owned": 1,
                               "depth": b"\4\0", "result": 1, "io_len": 15,
                               "source.pgn.parser.result": 2,
                               "io": bytes(7) + b"Qh4#\0\0\0\0"},
                     {"owner": 1, "ui_phase": 1, "request": 4, "total": b"\4\0",
                      "io": bytes(7) + b"Qh4#\0\0\0\0"}, entry_index=4)
        overlay_case("BOARD", {"phase": 18, "owner": 16, "result": 0, "io_len": 15},
                     {"error": 1, "ui_phase": 8, "request": 1}, entry_index=4)
        overlay_case("BOARD", {"phase": 19, "owner": 16, "result": 0},
                     {"error": 1, "ui_phase": 8, "request": 1}, entry_index=4)
        overlay_case("BOARD", {"phase": 19, "owner": 16, "cache_owned": 1,
                               "depth": b"\3\0", "result": 1},
                     {"owner": 1, "ui_phase": 1, "request": 4, "total": b"\3\0"},
                     entry_index=4)
        for count, history in ((10, 1), (10, 0), (32767, 1), (32768, 1)):
            header = bytearray(b"STJ1\1" + bytes((history,)) + b"L\0" +
                               count.to_bytes(2, "little") + b"\xcd\xab" + bytes(4) + b"A" * 60)
            header[14:16] = binascii.crc_hqx(header, 0xFFFF).to_bytes(2, "little")
            expected = {"error": 2} if count > 32767 else {
                "error": 0 if history else 5, "count": count.to_bytes(2, "little"),
                "expected_crc": b"\xcd\xab", "source.stj.b64": b"A" * 60}
            overlay_case("REVIEW", {"phase": 1, "result": 1, "io": bytes(header), "io_len": 76},
                         expected)
        info = bytes(range(32))
        header = bytearray(b"STJ2\2\1" + (76 + len(info)).to_bytes(2, "little") +
                           bytes(8) + b"A" * 60)
        header[14:16] = binascii.crc_hqx(header + info, 0xFFFF).to_bytes(2, "little")
        overlay_case("REVIEW", {"phase": 1, "result": 1, "io": bytes(header) + info,
                                "io_len": 108},
                     {"error": 0, "source_offset": (108).to_bytes(4, "little"),
                      "source.stj.b64": b"A" * 60})
        overlay_case("REVIEW", {"phase": 1, "result": 1, "io": bytes(header) + bytes(32),
                                "io_len": 108}, {"error": 2})
        overlay_case("REVIEW", {"phase": 1, "result": 1, "io": bytes(header) + info,
                                "io_len": 107}, {"error": 2})
        for op, value, expected in ((1, 32766, 491490), (2, 32766, 491490),
                                    (0, 0x12345678, 0x12345678),
                                    (5, 0x12345678, 0x12345678)):
            overlay_case("REVIEW_IO", {"io_op": op, "io_offset": value.to_bytes(4, "little")},
                         {"result": 0, "io_offset": expected.to_bytes(4, "little")},
                         failed_open=True)
        for kind in (0, 1):
            data = bytes(range(64))
            overlay_case("REVIEW_IO", {"io_op": 0, "kind": kind, "io_len": 64,
                                      "io": b"\xa5" * 60, "input": b"\x5a" * 64},
                         {"result": 1, "io_len": 64,
                          "input": data, "io": b"\xa5" * 60}, read_data=data)
        if classic_ram:
            # Execute linked SDCC cache policy; only bank transport/SD open are stubs.
            inputs = {"io_op": 2, "io_len": 15, "io_offset": b"\1\0\0\0",
                      "ram_bytes": b"\x1e\0", "io": b"\x34\x09" + bytes(13)}
            result = overlay_case("REVIEW_IO", inputs,
                                  {"result": 1, "io_len": 15, "move": b"e2e4\0\0"},
                                  failed_open=True, ram_result=1)
            assert result[0x4E90:0x4E92] == b"\x0f\0", "RAM request uses byte offset"
            overlay_case("REVIEW_IO", inputs,
                         {"result": 0, "ram_bytes": b"\xff\xff"},
                         failed_open=True, ram_result=0)
            overlay_case("REVIEW_IO", {**inputs, "ram_bytes": b"\x0f\0"},
                         {"result": 0}, failed_open=True, ram_result=1)
            for index in (4000, 5000):
                overlay_case("REVIEW_IO", {**inputs, "io_offset": index.to_bytes(4, "little"),
                                          "ram_bytes": (14325).to_bytes(2, "little")},
                             {"result": 0}, failed_open=True, ram_result=1)
    print(f"Study Z80: 5 return + {overlay_cases} overlay/helper calls; SAN dispatch, batches, "
          "source buffers, flags, offsets and SP/IX/IY passed"
          + ("; 5 linked RAM-policy cases" if classic_ram else "")
          + (f"; Next GOTO 100 plies each way: {goto_reads} cache yields; single steps 15 B"
             if next_target else "")
          + f"; workspace {workspace_size}/{arena} B")


if __name__ == "__main__":
    main()
