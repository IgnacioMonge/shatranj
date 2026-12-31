"""Run the linked Classic TAP from BASIC's two USR calls to the CRT."""

from pathlib import Path
import sys

import z80

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from check_tap_image import (
    TapImageError,
    parse_blocks,
    parse_map,
    tap_block,
    validate_image,
)
from e2e.screen import pixel_line
from package_classic_boot import BOOT_TABLES, package_tap, unpack_defs


def check(build, tape):
    code = (build / "SHATRANJ_CODE.bin").read_bytes()
    resident = parse_map((build / "SHATRANJ.map").read_text())
    symbols = parse_map((build / "SHATRANJ_CLASSIC_BOOT.map").read_text())
    for name in BOOT_TABLES:
        assert symbols[name] == resident[name]
    tap = tape.read_bytes()
    blocks = parse_blocks(tap)
    program_blocks = blocks[:8]
    program_tap = b"".join(tap_block(*block) for block in program_blocks)
    boot = (build / "SHATRANJ_CLASSIC_BOOT.bin").read_bytes()
    intro = (build / "SHATRANJ_CLASSIC_BOOT_intro.bin").read_bytes()
    stream = program_blocks[7][1]
    entry, source = symbols["classic_unpack"], symbols["cbz_source"]
    intro_org = symbols["loading_start"]
    assert source + len(stream) == intro_org == 0xF800
    assert intro_org + len(intro) <= resident["REGISTER_SP"]

    def validate(blob):
        return validate_image(
            resident,
            code,
            blob,
            0x7000,
            boot_code=boot,
            boot_org=0x6800,
            clear_address=0x67FF,
            zx0_map=symbols,
            intro_code=intro,
        )

    assert validate(program_tap).payload == code
    bad = bytearray(stream)
    bad[1] ^= 1
    pairs = [
        tap_block(*header) + tap_block(*data)
        for header, data in zip(program_blocks[::2], program_blocks[1::2])
    ]
    basic, animation, capsule, packed = pairs
    for damaged in (
        program_tap[:-1],
        basic + capsule + packed,
        basic + capsule + animation + packed,
        package_tap(program_tap, boot, stream, entry, intro[:-1] + bytes([intro[-1] ^ 1])),
        package_tap(program_tap, boot, bad, entry, intro),
        package_tap(program_tap, boot, stream + b"x", entry, intro),
    ):
        try:
            validate(damaged)
        except TapImageError:
            continue
        raise AssertionError("malformed compressed TAP accepted")
    try:
        unpack_defs(code, stream, 0xF800 - 0x7000 - len(code) + 1)
    except ValueError:
        pass
    else:
        raise AssertionError("insufficient ZX0 overlap margin accepted")

    art = (
        Path(__file__).resolve().parents[2] / "assets/spectrum/loading.bin"
    ).read_bytes()
    # Use the same two drawings throughout the turn, including the crossings.
    rows = [int.from_bytes(art[i : i + 2], "big") for i in range(0, len(art), 2)]
    white, black, mask = rows[:23], rows[23:46], rows[46:]
    assert len(mask) == 23 and white[-1] == black[-1] == 0x3FFC
    for plane in (white, black):
        assert all((w | w << 1 | w >> 1) & ~m == 0 for w, m in zip(plane, mask))
    # BASIC leaves black ink on black paper and its own two bottom rows.
    basic_attrs = bytes(22 * 32) + b"\x07" * 64
    attrs = bytearray(basic_attrs)
    for row in (17, 18, 19, 21):
        attrs[row * 32 + 14 : row * 32 + 18] = b"\x47" * 4

    def check_frame(cpu, index):
        screen = cpu.memory[0x4000:0x5B00]
        assert screen[6144:] == attrs
        rear, front = (black, white) if index % 20 < 10 else (white, black)
        back_shift, front_shift = 6 + 2 * (index % 10), 26 - 2 * (index % 10)
        for y, (back, face, outline) in enumerate(zip(rear, front, mask), 136):
            pixels = (back << back_shift) & ~(outline << front_shift)
            pixels |= face << front_shift
            expected = (pixels >> 8).to_bytes(4, "big")
            assert pixel_line(screen, y)[14:18] == expected, (index, y)
        assert not any(pixel_line(screen, 159)[14:18])
        label = b"".join(pixel_line(screen, y)[14:18] for y in range(168, 176))
        offset = symbols["loading_text"] - intro_org
        assert label == intro[offset : offset + 32]

    def execute(data, *, nmi=False, good=False):
        cpu = z80.Z80Machine()
        cpu.set_memory_block(0, bytes([0xA5]) * 65536)
        cpu.set_memory_block(intro_org, intro)
        # First USR: only INTRO is loaded and its hidden "Bytes:" line is on row 1.
        cpu.set_memory_block(0x4000, bytes(6144) + basic_attrs)
        for line in range(0x40, 0x48):
            cpu.set_memory_block(line * 256 + 0x20, b"\xff" * 12)
        cpu.set_memory_block(0x67EE, b"\x08\x00")
        cpu.pc, cpu.sp, cpu.iy, cpu.alt_hl = intro_org, 0x67EE, 0x5C3A, 0x2758
        cpu.iff1 = cpu.iff2 = True
        cpu.set_breakpoint(8)
        cpu.ticks_to_stop = 1_000_000
        for _ in range(30):
            cpu.run()
            if cpu.pc == 8:
                break
        # BASIC needs IY and HL' back; the next two "Bytes:" lines follow.
        assert (cpu.pc, cpu.sp, cpu.iy, cpu.alt_hl) == (8, 0x67F0, 0x5C3A, 0x2758)
        assert cpu.iff1 and cpu.iff2
        check_frame(cpu, 0)
        for row in (0x80, 0xC0):
            for line in range(0x48, 0x50):
                cpu.set_memory_block(line * 256 + row, b"\xff" * 12)
        cpu.set_memory_block(0x6800, boot)
        cpu.set_memory_block(source, bytes(data))
        end = 0x7000 + len(code)
        guard = bytes(cpu.memory[end:])
        cpu.pc = entry
        cpu.set_breakpoint(0x7000)
        cpu.set_breakpoint(symbols["cbz_error"])
        blits = []
        drawing = False
        if good:
            cpu.set_breakpoint(symbols["loading_blit"])
        if nmi:
            cpu.set_breakpoint(symbols["cbz_copy"])
        cpu.ticks_to_stop = 12_000_000
        for _ in range(300):
            cpu.run()
            if cpu.pc in (0x7000, symbols["cbz_error"]):
                break
            if good and cpu.pc == symbols["loading_blit"] and not drawing:
                assert not cpu.iff1 and not cpu.iff2
                blits.append(12_000_000 - cpu.ticks_to_stop)
                drawing = True
                cpu.clear_breakpoint(cpu.pc)
                cpu.set_breakpoint(symbols["loading_frame"])
            elif good and cpu.pc == symbols["loading_frame"] and drawing:
                check_frame(cpu, len(blits))
                drawing = False
                cpu.clear_breakpoint(cpu.pc)
                cpu.set_breakpoint(symbols["loading_blit"])
            if nmi and cpu.pc == symbols["cbz_copy"]:
                # Model a returning NMI while the offset is on BASIC's stack.
                cpu.clear_breakpoint(cpu.pc)
                assert not cpu.iff1 and not cpu.iff2
                cpu.sp -= 2
                cpu.set_memory_block(cpu.sp, cpu.pc.to_bytes(2, "little"))
                cpu.set_memory_block(0x66, b"\xed\x45")  # RETN
                cpu.pc = 0x66
                nmi = False
        assert not nmi
        assert cpu.pc == (0x7000 if good else symbols["cbz_error"]), hex(cpu.pc)
        assert cpu.iy == 0x5C3A
        expected = bytearray(boot.ljust(2048, b"\xa5"))
        saved_sp = symbols["cbz_sp"] - 0x6800
        expected[saved_sp:saved_sp + 2] = (0x67F0 - 2).to_bytes(2, "little")
        assert bytes(cpu.memory[0x6800:0x7000]) == expected
        assert bytes(cpu.memory[0x5B00:0x6700]) == b"\xa5" * 0xC00
        assert bytes(cpu.memory[end:]) == guard
        if good:
            assert len(blits) >= 40, "the pawns did not complete two turns"
            check_frame(cpu, len(blits))
            # At 3.5 MHz no two screen updates should be 100 ms apart.
            assert max(b - a for a, b in zip(blits, blits[1:])) < 350_000
            assert cpu.sp == 0x67F0 and cpu.iff1 and cpu.iff2
            assert bytes(cpu.memory[0x7000:end]) == code
            return 12_000_000 - cpu.ticks_to_stop, len(blits)

    ticks, steps = execute(stream, good=True)
    execute(stream, nmi=True, good=True)
    execute(bad)
    execute(bytes(len(stream)))  # overflowing Elias code
    execute(b"\xe0A\x01")  # first match precedes the output
    execute(stream[:-1] + b"\x00")
    print(
        f"Classic ZX0 {len(stream)} -> {len(code)} B, {ticks} T to CRT, {steps} steps, SP/IY/IFF OK"
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
