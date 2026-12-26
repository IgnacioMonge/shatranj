"""Execute linked MENU_LOGIC help renderer (_help_render_ovl_entry) in Z80."""

import argparse
from pathlib import Path
import subprocess
import tempfile

import z80

from asm_harness import required_tool, symbol_address


HELP_PACK_ADDR = 0x0200
CLASSIC_DAT_OFFSET = 9216
NEXT_DAT_OFFSET = 2041


def check_help_open(mapping, ram):
    render = symbol_address(mapping, "_spectrum_render_help")
    state = symbol_address(mapping, "_help_state")
    panels = symbol_address(mapping, "_spectrum_gui_side_panels_visible_state")
    for page in range(8):  # Index and seven topics.
        sel = max(0, page - 1)
        for ok in (0, 1):
            cpu = z80.Z80Machine()
            cpu.memory[:] = ram
            cpu.memory[panels] = 1
            cpu.memory[symbol_address(mapping, "_spectrum_gui_hide_menu")] = 0xc9
            cpu.set_memory_block(render, bytes((0x2e, ok, 0xc9)))  # LD L,ok / RET
            cpu.pc = symbol_address(mapping, "_spectrum_help_open")
            cpu.hl, cpu.sp, cpu.ix, cpu.iy = page, 0xf800, 0x1234, 0x5c3a
            cpu.set_memory_block(cpu.sp, b"\x00\x00")
            cpu.set_breakpoint(render)
            cpu.set_breakpoint(0)
            cpu.ticks_to_stop = 10000
            cpu.run()
            assert cpu.pc == render and cpu.sp == 0xf800 - 6
            assert bytes(cpu.memory[cpu.sp + 2:cpu.sp + 6]) == bytes((page, sel, 0, 0))
            active = 0x80 | (sel << 4) | page
            assert cpu.memory[panels] == 0 and cpu.memory[state] == active
            cpu.clear_breakpoint(render)
            cpu.run()
            assert cpu.pc == 0 and cpu.l == ok and cpu.memory[state] == (active if ok else 0)
            assert (cpu.sp, cpu.ix, cpu.iy) == (0xf802, 0x1234, 0x5c3a)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--next", action="store_true")
    args = parser.parse_args()

    mapping = (args.build / "SHATRANJ.map").read_text()
    ovl_map = (args.build / "ovl/MENU_LOGIC/SHATRANJ_MENU_LOGIC.map").read_text()
    code = (args.build / "SHATRANJ_CODE.bin").read_bytes()
    image = (args.build / "SHATRANJ_MENU_LOGIC.OVL").read_bytes()
    dat = (args.build / "SHATRANJ.DAT" if not args.next
           else args.build / "stage/SHATRANJ.DAT").read_bytes()
    help_pack = (args.build / "help_pack.bin").read_bytes()
    assert len(help_pack) == 3072

    base = symbol_address(mapping, "_overlay_code_slot")
    assert base == (0x6000 if args.next else 0x6800)

    ram = bytearray(65536)
    origin = symbol_address(mapping, "__CODE_head")
    ram[origin:origin + len(code)] = code
    check_help_open(mapping, ram)
    if args.next:
        ext = (args.build / "SHATRANJ_EXTENSION.BIN").read_bytes()
        ram[0x2000:0x2000 + len(ext)] = ext
        ner = symbol_address(mapping, "next_extension_restore")
        ram[ner] = 0xC9  # ret: extension bank is already mapped at 0x2000 in flat RAM
        # Screen stubs page slot 1 inline in next_ext_call: skip that NEXTREG too.
        nec = symbol_address(mapping, "next_ext_call")
        at = ram.index(b"\xed\x91", nec, nec + 16)
        ram[at:at + 4] = bytes(4)
    ram[base:base + len(image)] = image

    asset_addr = symbol_address(mapping, "asset_load_addr")
    ram[asset_addr:asset_addr + 889] = dat[:889]
    ram[HELP_PACK_ADDR:HELP_PACK_ADDR + len(help_pack)] = help_pack

    # Verify overlay entry table has 5 entries and entry 3 resolves to _help_render_ovl_entry.
    assert ram[base] == 5, ram[base]
    entry_addr = int.from_bytes(ram[base + 1 + 6:base + 1 + 8], "little")
    assert entry_addr == symbol_address(ovl_map, "_help_render_ovl_entry")

    # Patch ovl_dat_read to jump to our RAM stub at 0x1000 (clear of 0x4000..0x5aff screen).
    ovl_dat_read = symbol_address(mapping, "ovl_dat_read")
    stub_addr = 0x1000
    ram[ovl_dat_read:ovl_dat_read + 3] = b"\xc3" + stub_addr.to_bytes(2, "little")

    dat_offset = NEXT_DAT_OFFSET if args.next else CLASSIC_DAT_OFFSET
    # Data block at 0x1080:
    #   +0: dat_calls (1 B)
    #   +1: dat_fail (1 B)
    #   +2: dat_last_off (2 B)
    #   +4: dat_last_de (2 B)
    #   +6: dat_last_bc (2 B)
    data_addr = 0x1080
    stub = bytearray()
    stub += b"\x3a" + (data_addr + 0).to_bytes(2, "little")      # ld a,(dat_calls)
    stub += b"\x3c"                                              # inc a
    stub += b"\x32" + (data_addr + 0).to_bytes(2, "little")      # ld (dat_calls),a
    stub += b"\x22" + (data_addr + 2).to_bytes(2, "little")      # ld (dat_last_off),hl
    stub += b"\xed\x53" + (data_addr + 4).to_bytes(2, "little")  # ld (dat_last_de),de
    stub += b"\xed\x43" + (data_addr + 6).to_bytes(2, "little")  # ld (dat_last_bc),bc
    stub += b"\x3a" + (data_addr + 1).to_bytes(2, "little")      # ld a,(dat_fail)
    stub += b"\xb7"                                              # or a
    stub += b"\x28\x02"                                          # jr z,+2
    stub += b"\x37\xc9"                                          # scf; ret
    stub += b"\xd5"                                              # push de
    stub += b"\x11" + dat_offset.to_bytes(2, "little")           # ld de,dat_offset
    stub += b"\xb7\xed\x52"                                      # or a; sbc hl,de
    stub += b"\x11" + HELP_PACK_ADDR.to_bytes(2, "little")       # ld de,HELP_PACK_ADDR
    stub += b"\x19"                                              # add hl,de
    stub += b"\xd1"                                              # pop de
    stub += b"\xed\xb0"                                          # ldir
    stub += b"\xb7\xc9"                                          # or a; ret
    ram[stub_addr:stub_addr + len(stub)] = stub

    ctx_addr = symbol_address(mapping, "_spectrum_overlay_context")
    ticks = required_tool("z88dk-ticks")

    def run_case(page, sel, mode, prev_sel, fail=0, init_memory=None):
        memory = bytearray(ram if init_memory is None else init_memory)
        if init_memory is None:
            # Seed full screen pixels+attrs (0x4000..0x5aff) with sentinel 0xA5.
            memory[0x4000:0x5B00] = b"\xa5" * 6912
        memory[ctx_addr:ctx_addr + 4] = bytes((page, sel, mode, prev_sel))
        memory[data_addr:data_addr + 8] = bytes((0, fail, 0, 0, 0, 0, 0, 0))
        if mode == 1 and init_memory is None:
            # Pre-seed row (6 + prev_sel) right-panel attrs as if index was active.
            r = 6 + prev_sel
            base_a = 0x5800 + r * 32 + 18
            memory[base_a:base_a + 14] = b"\x38" * 14

        harness = bytearray()
        harness += b"\x31\x58\xff"                      # ld sp,0xff58
        harness += b"\xdd\x21\x34\x12"                  # ld ix,0x1234
        harness += b"\xfd\x21\x3a\x5c"                  # ld iy,0x5c3a
        harness += b"\x11" + ctx_addr.to_bytes(2, "little")
        harness += b"\x62\x6b"                          # ld h,d; ld l,e
        harness += b"\xcd" + entry_addr.to_bytes(2, "little")
        harness += b"\x22\x98\x5f"                      # ld (0x5f98),hl (ret)
        harness += b"\xed\x73\x91\x5f"                  # ld (0x5f91),sp
        harness += b"\xdd\x22\x93\x5f"                  # ld (0x5f93),ix
        harness += b"\xfd\x22\x95\x5f"                  # ld (0x5f95),iy
        done = 0x1100 + len(harness)
        memory[0x1100:done + 1] = harness + b"\x76"

        with tempfile.TemporaryDirectory(prefix="help-render-z80-") as tmp:
            src = Path(tmp) / "in.bin"
            out = Path(tmp) / "out.ram"
            src.write_bytes(memory)
            subprocess.run(
                [ticks, "-mz80n" if args.next else "-mz80", "-l", "0", "-pc", "1100", "-end", f"{done:x}",
                 "-counter", "2000000", "-output", str(out), str(src)],
                check=True, capture_output=True,
            )
            dumped = out.read_bytes()
        pc_val = int.from_bytes(dumped[0x10006:0x10008], "little")
        assert pc_val == done, (hex(pc_val), hex(done), dumped[data_addr:data_addr + 8].hex())
        assert dumped[0x5F91:0x5F97] == b"\x58\xff\x34\x12\x3a\x5c", (
            dumped[0x5F91:0x5F97].hex(),
            dumped[data_addr:data_addr + 8].hex(),
            int.from_bytes(dumped[0x5F98:0x5F9A], "little"),
        )
        ret = int.from_bytes(dumped[0x5F98:0x5F9A], "little")
        dat_calls = dumped[data_addr]
        last_off = int.from_bytes(dumped[data_addr + 2:data_addr + 4], "little")
        return dumped, ret, dat_calls, last_off

    # 1. Index full render (page 0, sel 2), verify left board + outer rows untouched.
    dumped, ret, calls, off = run_case(0, 2, 0, 0)
    assert ret == 1 and calls == 1 and off == dat_offset, (ret, calls, off)
    # Every pixel line in rows 0..3 and 21..23, and cols 0..17 in rows 4..20, must remain 0xA5.
    for row in range(24):
        attr_base = 0x5800 + row * 32
        if row < 4 or row > 20:
            assert dumped[attr_base:attr_base + 32] == b"\xa5" * 32, row
        else:
            assert dumped[attr_base:attr_base + 18] == b"\xa5" * 18, row
    # Selected topic 2 (row 8) must have inverse attribute 0x38 across cols 18..31.
    assert dumped[0x5800 + 8 * 32 + 18:0x5800 + 8 * 32 + 32] == b"\x38" * 14
    # Dividers on row 5 (scanline 0) and row 14 (scanline 0) have 0xFF across cols 18..31.
    # row 5 -> 0x40A0, row 14 -> 0x48C0
    assert dumped[0x40A0 + 18:0x40A0 + 32] == b"\xff" * 14
    assert dumped[0x48C0 + 18:0x48C0 + 32] == b"\xff" * 14
    # Non-selected topic row 6 has cyan number cell + white title cells.
    assert dumped[0x5800 + 6 * 32 + 18] == 0x45
    assert dumped[0x5800 + 6 * 32 + 19:0x5800 + 6 * 32 + 32] == b"\x07" * 13

    # 2. Index fast cursor move (mode 1): prev_sel 2 -> sel 5, zero DAT reads.
    dumped, ret, calls, _ = run_case(0, 5, 1, 2)
    assert ret == 1 and calls == 0
    assert dumped[0x5800 + 8 * 32 + 18] == 0x45
    assert dumped[0x5800 + 8 * 32 + 19:0x5800 + 8 * 32 + 32] == b"\x07" * 13
    assert dumped[0x5800 + 11 * 32 + 18:0x5800 + 11 * 32 + 32] == b"\x38" * 14
    assert dumped[0x5800 + 8 * 32:0x5800 + 8 * 32 + 18] == b"\xa5" * 18

    # 3. Topic pages 1..7 full render: verify DAT offset, cyan keyword cols 18..20, divider, board intact.
    for page in range(1, 8):
        dumped, ret, calls, off = run_case(page, page - 1, 0, 0)
        assert ret == 1 and calls == 1 and off == dat_offset + page * 384, (page, ret, calls, off)
        assert dumped[0x40A0 + 18:0x40A0 + 32] == b"\xff" * 14
        for row in range(6, 20):
            attr_base = 0x5800 + row * 32
            assert dumped[attr_base:attr_base + 18] == b"\xa5" * 18
            assert dumped[attr_base + 18:attr_base + 21] == b"\x45\x45\x45", (page, row)

    # 4. Topic -> Topic in-place turn (mode 2): page 7 (11 lines) -> page 6 (10 lines)
    # keeps row 5 hline, header tail and footer in place while wiping trailing line 10.
    dumped, ret, calls, _ = run_case(7, 6, 0, 0)
    assert ret == 1 and calls == 1
    dumped = bytearray(dumped)
    dumped[0x40A0 + 18:0x40A0 + 32] = b"\x5a" * 14      # row 5 scan 0 sentinel
    dumped[0x4280 + 29:0x4280 + 32] = b"\x5a" * 3       # row 4 scan 2 right of 21-char header (not cleared)
    dumped[0x5000 + 18:0x5000 + 32] = b"\x5a" * 14      # row 16 scan 0 sentinel
    dumped[0x5800 + 16 * 32 + 18:0x5800 + 16 * 32 + 32] = b"\x5a" * 14
    dumped2, ret, calls, off = run_case(6, 5, 2, 6, init_memory=dumped)
    assert ret == 1 and calls == 1 and off == dat_offset + 6 * 384
    assert dumped2[0x40A0 + 18:0x40A0 + 32] == b"\x5a" * 14
    assert dumped2[0x4280 + 29:0x4280 + 32] == b"\x5a" * 3
    assert dumped2[0x5000 + 18:0x5000 + 32] == b"\x5a" * 14
    assert dumped2[0x5800 + 16 * 32 + 18:0x5800 + 16 * 32 + 32] == b"\x5a" * 14
    # Footer page digit ('7'->'6' at col 19) updates while 'I: INDEX  BREAK: EXIT' stays intact.
    assert any(dumped2[a + 19] != dumped[a + 19] for a in (0x5280, 0x5380, 0x5480, 0x5580))
    for addr in (0x5280, 0x5380, 0x5480, 0x5580):
        assert dumped2[addr + 21:addr + 32] == dumped[addr + 21:addr + 32], hex(addr)
    # Old line 10 from page 7 (y=110..113 -> row 13 scans 6..7 + row 14 scans 0..1)
    for addr in (0x4EA0, 0x4FA0, 0x48C0, 0x49C0):
        assert dumped2[addr + 18:addr + 32] == b"\x00" * 14, hex(addr)
    for row in range(6, 20):
        attr_base = 0x5800 + row * 32
        assert dumped2[attr_base:attr_base + 18] == b"\xa5" * 18
        if row != 16:
            assert dumped2[attr_base + 18:attr_base + 21] == b"\x45\x45\x45", row

    # 5. Index <-> Topic transitions (mode 3): preserve row 5 divider and restore row 14 on Index return.
    dumped, ret, calls, _ = run_case(0, 2, 0, 0)
    assert ret == 1 and calls == 1
    dumped = bytearray(dumped)
    dumped[0x40A0 + 18:0x40A0 + 32] = b"\x5a" * 14
    dumped2, ret, calls, off = run_case(3, 2, 3, 2, init_memory=dumped)
    assert ret == 1 and calls == 1 and off == dat_offset + 3 * 384
    assert dumped2[0x40A0 + 18:0x40A0 + 32] == b"\x5a" * 14
    assert dumped2[0x5800 + 8 * 32 + 18:0x5800 + 8 * 32 + 21] == b"\x45\x45\x45"
    assert dumped2[0x5800 + 8 * 32 + 21:0x5800 + 8 * 32 + 32] == b"\x07" * 11
    dumped2 = bytearray(dumped2)
    dumped2[0x40A0 + 18:0x40A0 + 32] = b"\x5a" * 14
    dumped3, ret, calls, off = run_case(0, 2, 3, 2, init_memory=dumped2)
    assert ret == 1 and calls == 1 and off == dat_offset
    assert dumped3[0x40A0 + 18:0x40A0 + 32] == b"\x5a" * 14
    assert dumped3[0x48C0 + 18:0x48C0 + 32] == b"\xff" * 14
    assert dumped3[0x5800 + 8 * 32 + 18:0x5800 + 8 * 32 + 32] == b"\x38" * 14

    # 6. DAT read failure propagates HL=0 without drawing over panel.
    dumped, ret, calls, _ = run_case(0, 0, 0, 0, fail=1)
    assert ret == 0 and calls == 1
    assert dumped[0x4000:0x5B00] == b"\xa5" * 6912

    print("Linked Help renderer: Index, cursor move, in-place turn, transitions, 7 pages, DAT fail passed")


if __name__ == "__main__":
    main()
