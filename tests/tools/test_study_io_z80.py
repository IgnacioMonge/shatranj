"""Independent Classic/Next Study I/O vectors with an adversarial fake RST 8."""

from pathlib import Path
import subprocess
import tempfile

from asm_harness import ROOT, assemble_vector, required_tool, symbol_address

HARNESS = """
SECTION code_user
PUBLIC test_start, test_done, test_result
EXTERN _study_read, _study_seek32, _study_open_update
EXTERN _esx_handle, _esx_buf, _esx_count

test_start:
    di
    ld sp, 0xff00
    ld ix, 0x1234
    ld iy, 0x5c3a
    ld a, 0xc3
    ld (8), a
    ld hl, fake_rom
    ld (9), hl
    ld a, 1
    ld (_esx_handle), a
    ld hl, buffer
    ld (_esx_buf), hl
    ld hl, 2
    ld (_esx_count), hl
argument:
    ld hl, filename
entry_call:
    call _study_read
    ld a, l
    ld (status), a
    ld (saved_sp), sp
    ld (saved_ix), ix
    ld (saved_iy), iy
    xor a
    ld (test_result), a
test_done:
    jp test_done

fake_rom:
    ld (raw_a), a
    ld (raw_bc), bc
    ld (raw_de), de
    ld (raw_ix), ix
    ld (raw_hl), hl
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    ld (opcode), a
    cp 0x9a
    jr z, rom_open
    cp 0x9d
    jr z, rom_read
    cp 0x9f
    jr z, rom_seek
    jr rom_fail
rom_open:
    ld a, (mode)
    or a
    jr nz, rom_fail
    xor a                        ; successful raw descriptor zero
    jr rom_return
rom_read:
    ld a, (mode)
    cp 2
    jr z, rom_fail
    cp 1
    jr z, rom_eof
    ld bc, 2
    xor a
    jr rom_return
rom_eof:
    ld bc, 0
    xor a
    jr rom_return
rom_seek:
    ld a, (mode)
    or a
    jr nz, rom_fail
    xor a
    jr rom_return
rom_fail:
    ld bc, 0xbeef                 ; garbage length must not escape as EOF/data
    ld a, 9
    scf
rom_return:
    ld ix, 0xdead                 ; wrappers must restore both callee registers
    ld iy, 0xbeef
    ret

filename: defm "/SYS/CONFIG/SHATREV.TMP"
    defb 0
offset: defb 0x78, 0x56, 0x34, 0x12
buffer: defs 2
mode: defb 0
opcode: defb 0
raw_a: defb 0
raw_bc: defw 0
raw_de: defw 0
raw_ix: defw 0
raw_hl: defw 0
status: defb 255
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
test_result: defb 255
"""


def main():
    cases = (("_study_open_update", 0, 0x9A, 0, None, 1),
             ("_study_open_update", 1, 0x9A, 9, None, 0),
             ("_study_read", 0, 0x9D, 1, 2, 1),
             ("_study_read", 1, 0x9D, 1, 0, 1),
             ("_study_read", 2, 0x9D, 0, 0, 1),
             ("_study_seek32", 0, 0x9F, 1, None, 1),
             ("_study_seek32", 1, 0x9F, 0, None, 1))
    with tempfile.TemporaryDirectory(prefix="study-io-independent-") as directory:
        temp = Path(directory)
        for next_target in (False, True):
            harness = temp / "harness.asm"
            binary = temp / ("next.bin" if next_target else "classic.bin")
            harness.write_text(HARNESS, encoding="ascii")
            symbols = assemble_vector(required_tool("z88dk-z80asm"), harness,
                                      [ROOT / "asm/overlay/review_io/file_ports.asm",
                                       ROOT / "asm/esxdos/esx_fileio_spectalk.asm"], binary,
                                      defines=["NETCHESSZX_NEXT_BANKING"] if next_target else [])
            address = lambda name: symbol_address(symbols, name)
            original = binary.read_bytes()
            if next_target:
                seek = original[address("_study_seek32") - 0x8000:
                                address("_study_read") - 0x8000]
                assert b"\xed\x91\x51\xff" in seek
                assert b"\xed\x91\x51\x20" in seek
            for function, mode, opcode, status, transferred, handle in cases:
                image = bytearray(original)

                def patch(name, value, delta=0):
                    offset = address(name) - 0x8000 + delta
                    image[offset:offset + len(value)] = value

                patch("mode", bytes([mode]))
                patch("entry_call", address(function).to_bytes(2, "little"), 1)
                argument = "offset" if opcode == 0x9F else "filename"
                patch("argument", address(argument).to_bytes(2, "little"), 1)
                binary.write_bytes(image)
                dump = binary.with_suffix(".ram")
                subprocess.run([required_tool("z88dk-ticks"), "-mz80n" if next_target else "-mz80",
                                "-l", "0x8000", "-pc", f"{address('test_start'):x}", "-end",
                                f"{address('test_done'):x}", "-counter", "100000", "-output",
                                str(dump), str(binary)], check=True, capture_output=True)
                ram = dump.read_bytes()
                case = (next_target, function, mode)
                word = lambda name: int.from_bytes(ram[address(name):address(name) + 2], "little")
                assert int.from_bytes(ram[0x10006:0x10008], "little") == address("test_done"), case
                assert ram[address("test_result")] == 0, case
                assert ram[address("status")] == status, case
                assert ram[address("opcode")] == opcode, case
                assert ram[address("_esx_handle")] == handle, case
                assert (word("saved_sp"), word("saved_ix"), word("saved_iy")) == \
                    (0xFF00, 0x1234, 0x5C3A), case
                if opcode == 0x9A:
                    assert ram[address("raw_a")] == (ord('$') if next_target else ord('*')), case
                    assert ram[address("raw_bc") + 1] == 3, "update must not truncate"
                    assert word("raw_ix") == word("raw_hl") == address("filename"), case
                else:
                    assert ram[address("raw_a")] == 0, "encoded descriptor one decodes to raw zero"
                if opcode == 0x9D:
                    assert word("raw_bc") == 2 and word("raw_ix") == address("buffer"), case
                    assert word("_esx_result") == transferred, case
                if opcode == 0x9F:
                    assert word("raw_bc") == 0x1234 and word("raw_de") == 0x5678, case
                    assert ram[address("raw_hl")] == 0 and word("raw_ix") == 0, case
    print("Study I/O: 14 Classic/Next real-ASM cases passed; READ carry/EOF, 32-bit seek, fd0, update and IX/IY/SP")


if __name__ == "__main__":
    main()
