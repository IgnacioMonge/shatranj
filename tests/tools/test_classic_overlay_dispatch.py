#!/usr/bin/env python3
"""Execute the Classic dispatcher and guard live-interrupt overlay paths."""

import re
import subprocess
import tempfile
from pathlib import Path

from asm_harness import required_tool, symbol_address
from pack_single_tap import DAT_BASE, OVL_BASE

ROOT = Path(__file__).resolve().parents[2]


def block(source, start, end):
    return source[source.index(start):source.index(end, source.index(start))]


def div_table(count):
    """The C1 divMMC slot table the Classic boot loader needs: every id on SD."""
    return f"ovl_div_sig_addr EQU 0x3de0\novl_div_slots:\n    DEFS {count}\n"


def check_dispatch(work, source):
    production = block(
        source,
        "SECTION bss_user",
        "IFNDEF NETCHESSZX_CLASSIC_BOOT\nIFDEF NETCHESSZX_SPECTRANEXT\n"
        "SECTION spxn_boot\nENDIF\n_spectrum_assets_load:",
    )
    production += block(source, "assets_fail:", "_netchesszx_piece_set_load:")
    production += block(source, "ovl_call_loaded:",
                        "IFNDEF NETCHESSZX_SPECTRANEXT\novl_select_atlas_entry:")
    prefix = source[:source.index("SECTION bss_user")]
    prefix = re.sub(r"(?m)^(?:SECTION|PUBLIC|EXTERN)\b[^\n]*", "", prefix)
    (work / "overlay_atlas_table.asm").write_text("ovl_atlas_count EQU 2\n")
    harness = (ROOT / "tests/spectrum/classic_overlay_dispatch_vector.asm").read_text()
    (work / "vector.asm").write_text(harness + prefix + production)
    for command in (
        [required_tool("z88dk-z80asm"), "-b", "-m", "-r0x8000", "-I.", f"-I={ROOT}",
         "-O=.", "-o=vector.bin", "vector.asm"],
        [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc", "8000",
         "-end", "0", "-counter", "1000000", "-output", "vector.ram", "vector.bin"],
    ):
        result = subprocess.run(command, cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
    ram = (work / "vector.ram").read_bytes()
    assert ram[0xF800] == 0 and int.from_bytes(ram[0x10006:0x10008], "little") == 0, (
        f"Classic dispatcher vector failed: {ram[0xF800]}"
    )


READ_CASES = [(n, 0) for n in (0, 1, 255, 256, 511, 512, 513, 1800, 2048, 13824)]
READ_CASES += [(2048, 1), (2048, 2)]  # F_READ carry, short read

READ_HARNESS = """
    xor a
    ld (0xF800), a
    jp 0
check_frame:
    push iy
    pop hl
    ld de, 0x5C3A
    or a
    sbc hl, de
    jp nz, fail
    ld hl, 2
    add hl, sp
    ld de, 0xFF00
    or a
    sbc hl, de
    jp nz, fail
    ld a, (ovl_handle)
    cp 0x42
    jp nz, fail
    ret
check_request:
    ld a, (stub_fn)
    cp 0x9d
    jp nz, fail
    ld a, (stub_a)
    cp 0x42
    jp nz, fail
    ld hl, (stub_ix)
    ld de, 0x9000
    or a
    sbc hl, de
    jp nz, fail
    ret
rst8_stub:
    ld (stub_a), a
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    ld (stub_fn), a
    ld (stub_bc), bc
    ld (stub_ix), ix
    ld hl, stub_calls
    inc (hl)
    ld iy, 0
    ld ix, 0x5555
    ld de, 0xAAAA
    ld hl, 0x3333
    ld a, (mode)
    cp 1
    jr z, stub_carry
    cp 2
    jr nz, stub_ok
    dec bc
stub_ok:
    or a
    ret
stub_carry:
    ld bc, 0
    ld a, 5
    scf
    ret
_spectrum_uart_background_pump:
    ld hl, pump_calls
    inc (hl)
    ld bc, 0x7777
    ld de, 0x7777
    ret
fail:
    ld a, 255
    ld (0xF800), a
    jp 0
mode: defb 0
stub_calls: defb 0
pump_calls: defb 0
stub_a: defb 0
stub_fn: defb 0
stub_bc: defw 0
stub_ix: defw 0
ovl_handle: defb 0
"""


def check_read(work, source):
    """Run the production Classic reader against a hostile F_READ stub: one
    RST 8 per request, one UART pump after success, none after failure."""
    reader = block(source, "ovl_read_chunked:",
                   "IFNDEF NETCHESSZX_SPECTRANEXT\novl_load_fail_close:")
    cases = []
    for length, mode in READ_CASES:
        cases.append(f"""
    ld a, {mode}
    ld (mode), a
    xor a
    ld (stub_calls), a
    ld (pump_calls), a
    ld bc, {length}
    ld ix, 0x9000
    ld a, 0x42
    call ovl_read_chunked
    jp {'nc' if mode else 'c'}, fail
    ld hl, {length}
    or a
    sbc hl, bc
    jp nz, fail
    ld a, (stub_calls)
    cp {1 if length else 0}
    jp nz, fail
    ld a, (pump_calls)
    cp {1 if length and not mode else 0}
    jp nz, fail
    call check_frame""")
        if length:
            cases.append(f"""
    ld hl, (stub_bc)
    ld de, {length}
    or a
    sbc hl, de
    jp nz, fail
    call check_request""")
    (work / "reader.asm").write_text(
        "SECTION code_user\n"
        "    ld sp, 0xFF00\n    ld a, 254\n    ld (0xF800), a\n"
        "    ld a, 0xC3\n    ld (0x0008), a\n    ld hl, rst8_stub\n"
        "    ld (0x0009), hl\n    ld iy, 0x5C3A\n"
        + "".join(cases) + READ_HARNESS + reader)
    for command in (
        [required_tool("z88dk-z80asm"), "-b", "-m", "-r0x8000",
         "-O=.", "-o=reader.bin", "reader.asm"],
        [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc", "8000",
         "-end", "0", "-counter", "1000000", "-output", "reader.ram", "reader.bin"],
    ):
        result = subprocess.run(command, cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
    ram = (work / "reader.ram").read_bytes()
    assert ram[0xF800] == 0 and int.from_bytes(ram[0x10006:0x10008], "little") == 0, (
        f"Classic single-read vector failed: {ram[0xF800]}"
    )


# Each case: reads that fail first, whether the file starts open, then the
# expected esxDOS calls (open, seek, read, close), carry and loaded id.
LOAD_CASES = [
    (0, 0, (1, 1, 1, 0), 0, 1),   # clean load keeps the file open
    (1, 1, (1, 2, 2, 1), 0, 1),   # one failed read: close, reopen, retry
    (2, 1, (1, 2, 2, 2), 1, 255),  # retry fails too: give up, file closed
]

LOAD_HARNESS = """
SECTION code_user
    ld sp, 0xFF00
    ld a, 254
    ld (0xF800), a
    ld a, 0xC3
    ld (0x0008), a
    ld hl, load_rst8
    ld (0x0009), hl
    ld iy, 0x5C3A
{cases}
    xor a
    ld (0xF800), a
    jp 0
load_rst8:
    ld (load_seek_de), de
    ex (sp), hl
    ld e, (hl)
    inc hl
    ex (sp), hl
    ld d, 0
    ld hl, load_calls - 0x9a
    add hl, de
    inc (hl)
    ld a, e
    cp 0x9f
    jr z, load_rst8_seek
    cp 0x9d
    jr nz, load_rst8_ok
    ld hl, load_fail_reads
    ld a, (hl)
    or a
    jr z, load_rst8_ok
    dec (hl)
    ld bc, 0
    scf
    ret
load_rst8_seek:                    ; overlays start at OVL_BASE in the TAP
    ld hl, {ovl_segment}
    or a
    sbc hl, bc
    jp nz, load_fail
    ld hl, (load_seek_de)
    ld de, {ovl_offset} + 100
    or a
    sbc hl, de
    jp nz, load_fail
load_rst8_ok:
    ld a, 0x42
    or a
    ret
_spectrum_uart_background_pump:
    ret
load_fail:
    ld a, 255
    ld (0xF800), a
    jp 0
load_seek_de: defw 0
load_fail_reads: defb 0
load_calls: defs 6                 ; 0x9a open .. 0x9f seek
"""


def check_load_retry(work, source):
    """A failed overlay read is retried once from a fresh open; a second
    failure gives up with the file closed and no overlay marked loaded."""
    cases = []
    for fails, start_open, calls, carry, loaded in LOAD_CASES:
        opens, seeks, reads, closes = calls
        cases.append(f"""
    ld hl, load_calls
    ld b, 6
    xor a
clear_{fails}:
    ld (hl), a
    inc hl
    djnz clear_{fails}
    ld (ovl_cache_ready), a
    ld a, {fails}
    ld (load_fail_reads), a
    ld a, {start_open}
    ld (ovl_file_open), a
    ld a, 0x42
    ld (ovl_handle), a
    ld a, 1
    ld (ovl_id), a
    call ovl_ensure_loaded
    ld a, 0
    rla
    cp {carry}
    jp nz, load_fail
    ld a, (_spectrum_overlay_loaded_id)
    cp {loaded}
    jp nz, load_fail
    ld a, (load_calls + 0)
    cp {opens}
    jp nz, load_fail
    ld a, (load_calls + 5)
    cp {seeks}
    jp nz, load_fail
    ld a, (load_calls + 3)
    cp {reads}
    jp nz, load_fail
    ld a, (load_calls + 1)
    cp {closes}
    jp nz, load_fail""")
    loader = "\n".join(line for line in source.splitlines()
                        if not line.startswith("EXTERN"))
    (work / "overlay_atlas_table.asm").write_text(
        "ovl_atlas_count EQU 2\novl_atlas_table:\n    DW 0, 100, 300\n")
    (work / "load.asm").write_text(
        LOAD_HARNESS.format(
            cases="".join(cases),
            ovl_segment=OVL_BASE >> 16,
            ovl_offset=OVL_BASE & 0xFFFF,
        )
        + loader
    )
    for command in (
        [required_tool("z88dk-z80asm"), "-b", "-m", "-r0x8000", "-I.", f"-I={ROOT}",
         "-O=.", "-o=load.bin", "load.asm"],
        [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc", "8000",
         "-end", "0", "-counter", "1000000", "-output", "load.ram", "load.bin"],
    ):
        result = subprocess.run(command, cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
    ram = (work / "load.ram").read_bytes()
    assert ram[0xF800] == 0, f"Classic load-retry vector failed: {ram[0xF800]}"


# 128K cache: id, then its atlas size (None = id past the atlas). Ids 2 and 10
# use slots 2 and 3 of banks 0 and 1, so their flat-memory sources differ.
BANK_SIZES = [100, 100, 300, 0, 1, 2048, 2049] + [100] * 3 + [2047]
BANK_CASES = [(i, BANK_SIZES[i]) for i in (2, 3, 4, 5, 6, 10)] + [(len(BANK_SIZES), None)]

BANK_HARNESS = """
SECTION code_user
SECTION code_home
SECTION code_user
    ld sp, 0xFF00
    ld a, 254
    ld (0xF800), a
    ld a, 0xC3
    ld (0x0008), a
    ld hl, bank_rst8
    ld (0x0009), hl
    ld iy, 0x5C3A
    ld hl, 0xC000
bank_seed:                         ; flat RAM: every bank's slot reads H xor L
    ld a, h
    xor l
    ld (hl), a
    inc hl
    ld a, h
    cp 0xF8
    jr nz, bank_seed
    ld hl, 0x6800
    ld de, 0x6801
    ld bc, 2048
    ld (hl), 0xA5
    ldir
    ld hl, 0x5555
    ld (ovl_load_size), hl
    ld a, 0x55
    ld (_spectrum_overlay_loaded_id), a
    ld a, 1
    ld (ovl_cache_ready), a
    ld a, {ovl_id}
    ld (ovl_id), a
    ld a, 0x3F                     ; the ROM's I, interrupts off
    ld i, a
    call ovl_ensure_loaded
    ld a, 0
    rla
    ld (bank_carry), a
    ld a, i                        ; P/V = IFF2
    ld (bank_i), a
    push af
    pop bc
    ld a, c
    and 4
    ld (bank_iff), a
    xor a
    ld (0xF800), a
    jp 0
bank_rst8:                         ; esxDOS must not be reached
    ex (sp), hl
    inc hl
    ex (sp), hl
    ld hl, bank_sd_calls
    inc (hl)
    scf
    ret
_spectrum_uart_background_pump:
    ld hl, bank_pump_calls
    inc (hl)
    ret
_spectrum_classic_128k: defb {flag}
bank_carry: defb 0xFF
bank_i: defb 0
bank_iff: defb 0
bank_sd_calls: defb 0
bank_pump_calls: defb 0
"""


def check_bank_load(work, source, flag):
    """With 128K paging a load copies the atlas size of slot id%7 from 0xC000
    into the slot, never touches esxDOS, and rejects an id past the atlas.
    Flag 2 (128K/+2) copies under DI with I = 0 and leaves I = 0xFE with
    interrupts on; ticks raises no interrupt, so its HALT becomes a NOP."""
    loader = "\n".join(line for line in source.splitlines()
                       if not line.startswith("EXTERN"))
    if flag == 2:
        safe_halt = "re-enable interrupts before HALT.\n    ei\n    halt\n"
        assert loader.count(safe_halt) == 1
        loader = loader.replace(
            safe_halt, "re-enable interrupts before HALT.\n    ei\n    nop\n"
        )
    offsets = [0]
    for size in BANK_SIZES:
        offsets.append(offsets[-1] + size)
    (work / "overlay_atlas_table.asm").write_text(
        f"ovl_atlas_count EQU {len(BANK_SIZES)}\novl_atlas_table:\n"
        f"    DW {', '.join(map(str, offsets))}\n" + div_table(len(BANK_SIZES)))
    for ovl_id, size in BANK_CASES:
        (work / "bank.asm").write_text(
            BANK_HARNESS.format(ovl_id=ovl_id, flag=flag) + loader)
        for command in (
            [required_tool("z88dk-z80asm"), "-DNETCHESSZX_CLASSIC_BOOT", "-b",
             "-m", "-r0x8000", "-I.", f"-I={ROOT}", "-O=.", "-o=bank.bin", "bank.asm"],
            [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc",
             "8000", "-end", "0", "-counter", "3000000", "-output", "bank.ram",
             "bank.bin"],
        ):
            result = subprocess.run(command, cwd=work, text=True,
                                    capture_output=True)
            assert result.returncode == 0, result.stdout + result.stderr
        ram = (work / "bank.ram").read_bytes()
        symbols = (work / "bank.map").read_text()

        def byte(name):
            return ram[symbol_address(symbols, name)]

        state = (ram[0xF800], byte("bank_carry"), byte("bank_sd_calls"),
                 byte("bank_pump_calls"), byte("_spectrum_overlay_loaded_id"),
                 byte("ovl_cache_ready"))
        load_size = int.from_bytes(
            ram[symbol_address(symbols, "ovl_load_size"):][:2], "little")
        interrupts = (byte("bank_i"), byte("bank_iff"))
        invalid = size is None or not 1 <= size <= 2048
        if invalid or flag == 1:
            assert interrupts == (0x3F, 0), (flag, ovl_id, interrupts)
        else:
            assert interrupts == (0xFE, 4), (flag, ovl_id, interrupts)
        if invalid:
            assert state == (0, 1, 0, 0, 0xFF, 0), (ovl_id, state)
            assert load_size == (0x5555 if size is None else size), (ovl_id, load_size)
            assert ram[0x6800:0x7001] == b"\xA5" * 2049, ovl_id
            continue
        assert state == (0, 0, 0, 1, ovl_id, 1), (ovl_id, state)
        assert load_size == size, (ovl_id, load_size)
        src = 0xC000 + (ovl_id % 7) * 2048
        want = bytes((a ^ (a >> 8)) & 0xFF for a in range(src, src + size))
        assert ram[0x6800:0x6800 + size] == want, (ovl_id, hex(src))
        assert ram[0x6800 + size] == 0xA5, (ovl_id, "copied past the size")



REAL_BANK_HARNESS = r"""
SECTION code_user
SECTION code_home
SECTION code_user
DEFC frame_clock_frames = 0x5c78
    ld sp, 0xfd00
    di
    xor a
    ld i, a
    ld ix, real_ports
real_seed_bank:
    ld a, (ix+0)
    or a
    jr z, real_seeded
    ld d, a
    ld bc, 0x7ffd
    out (c), a
    ld hl, 0xc000
real_seed_byte:
    ld a, h
    xor l
    xor d
    ld (hl), a
    inc hl
    ld a, h
    cp 0xf8
    jr nz, real_seed_byte
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 256
    ld (hl), 0xfd
    ldir
    ld a, 0xc3
    ld (0xfdfd), a
    ld hl, 0xff01
    ld (0xfdfe), hl
    ld hl, real_isr
    ld de, 0xff01
    ld bc, real_isr_end - real_isr
    ldir
    inc ix
    jr real_seed_bank
real_seeded:
    ld bc, 0x7ffd
    ld a, 0x10
    out (c), a
    ld a, 0x69
    ld (0xf900), a
    ld hl, 0x6800
    ld de, 0x6801
    ld bc, 2048
    ld (hl), 0xa5
    ldir
    ld hl, 0x5555
    ld (ovl_load_size), hl
    ld a, 0x55
    ld (_spectrum_overlay_loaded_id), a
    ld a, 1
    ld (ovl_cache_ready), a
    ld a, (real_flag)
    ld (_spectrum_classic_128k), a
    ld a, (real_id)
    ld (ovl_id), a
    xor a
    ld (real_sd_calls), a
    ld (real_pump_calls), a
    ld hl, 0xfffe
    ld (0x5c78), hl
    ld a, 0xfe
    ld i, a
    im 2
    ei
    halt
    ld de, 1400                        ; put the next IRQ inside a 2048-byte LDIR
real_delay:
    dec de
    ld a, d
    or e
    jr nz, real_delay
    ld ix, 0x1357
    ld iy, 0x5c3a
    call ovl_ensure_loaded
    push af
    pop bc
    ld a, c
    and 1
    ld (real_observed), a
    ld a, i
    ld (real_observed + 1), a
    push af
    pop bc
    ld a, c
    and 4
    ld (real_observed + 2), a
    di
    ld hl, 0
    add hl, sp
    ld (real_observed + 3), hl
    push ix
    pop hl
    ld (real_observed + 5), hl
    push iy
    pop hl
    ld (real_observed + 7), hl
    ld a, (0xf900)                      ; only bank 0 carries this marker
    ld (real_observed + 9), a
    ld a, (ovl_cache_ready)
    ld (real_observed + 10), a
    ld a, (_spectrum_overlay_loaded_id)
    ld (real_observed + 11), a
    ld hl, (ovl_load_size)
    ld (real_observed + 12), hl
    ld hl, (0x5c78)
    ld (real_observed + 14), hl
    ld a, (real_pump_calls)
    ld (real_observed + 16), a
    ld a, (real_sd_calls)
    ld (real_observed + 17), a
    ld a, 'S'
    call real_emit_char
    ld hl, real_observed
    ld de, 18
    call real_emit_block
    ld hl, 0x6800
    ld de, (real_length)
    call real_emit_block
    ld a, 10
    call real_emit_char
real_done:
    jp real_done
real_emit_block:
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    call real_emit_nibble
    ld a, (hl)
    call real_emit_nibble
    inc hl
    dec de
    ld a, d
    or e
    jr nz, real_emit_block
    ret
real_emit_nibble:
    and 15
    add a, '0'
    cp '9' + 1
    jr c, real_emit_char
    add a, 7
real_emit_char:
    push bc
    ld bc, 255
    out (c), a
    pop bc
    ret
_spectrum_uart_background_pump:
    ld hl, real_pump_calls
    inc (hl)
    ret
real_ports: DEFB 0x10, 0x11, 0x13, 0x14, 0x16, 0x17, 0
DEFC _spectrum_classic_128k = 0xfa00
real_flag: DEFB 1
real_id: DEFB 0
real_length: DEFW 0
real_pump_calls: DEFB 0
real_sd_calls: DEFB 0
real_observed: DEFS 18
"""


def check_real_banks(work, source):
    """Run the unmodified loader and HALT on ticks' banked ZX128 model.
    Periodic IRQs execute the cache-bank ISR during large interrupts-on copies.
    This models CPU paging/IRQs, not ULA contention, refresh lockups or NMI."""
    sizes = [2048 if n % 7 == 6 else 100 for n in range(35)]
    offsets = [0]
    for size in sizes:
        offsets.append(offsets[-1] + size)
    (work / "overlay_atlas_table.asm").write_text(
        f"ovl_atlas_count EQU {len(sizes)}\novl_atlas_table:\n"
        f"    DW {', '.join(map(str, offsets))}\n" + div_table(len(sizes)))
    loader = "\n".join(line for line in source.splitlines()
                       if not line.startswith("EXTERN"))
    clock = (ROOT / "asm/spectrum/frame_clock.asm").read_text()
    isr = clock.split("frame_clock_isr:", 1)[1].split("ENDIF", 1)[0]
    asm = work / "real-bank.asm"
    asm.write_text(REAL_BANK_HARNESS + "\nreal_isr:" + isr
                   + "\nreal_isr_end:\n" + loader
                   + "\nASSERT ovl_bank_load_end < 0xc000\n")
    result = subprocess.run(
        [required_tool("z88dk-z80asm"), "-DNETCHESSZX_CLASSIC_BOOT", "-b",
         "-m", "-r0x8000", "-I.", f"-I={ROOT}", "-O=.", "-o=real-bank.bin", asm.name],
        cwd=work, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    symbols = (work / "real-bank.map").read_text()
    image = (work / "real-bank.bin").read_bytes()
    assert 0x8000 + len(image) < 0xc000, "fixture would page out its own code"
    ids = (0, 6, 7, 13, 14, 20, 21, 27, 28, 34, 35)
    for flag in (1, 2):
        for ovl_id in ids:
            valid = ovl_id < len(sizes)
            size = sizes[ovl_id] if valid else 2048
            trial = bytearray(image)
            for name, data in (("real_flag", bytes([flag])),
                               ("real_id", bytes([ovl_id])),
                               ("real_length", (size + 1).to_bytes(2, "little"))):
                addr = symbol_address(symbols, name) - 0x8000
                trial[addr:addr + len(data)] = data
            (work / "real-image.bin").write_bytes(trial)
            result = subprocess.run(
                [required_tool("z88dk-ticks"), "-mz80", "-b", "zx128",
                 "-int", "70908", "-iochar", "255", "-l", "0x8000",
                 "-pc", "8000", "-end",
                 f'{symbol_address(symbols, "real_done"):x}',
                 "-counter", "12000000", "real-image.bin"],
                cwd=work, text=True, capture_output=True)
            assert result.returncode == 0, (flag, ovl_id, result.stderr)
            match = re.search(r"^S([0-9A-F]+)$", result.stdout, re.M)
            assert match, (flag, ovl_id, result.stdout, result.stderr)
            observed = bytes.fromhex(match[1])
            state, payload = observed[:18], observed[18:]
            word = lambda offset: int.from_bytes(state[offset:offset + 2], "little")
            assert state[0] == (0 if valid else 1), (flag, ovl_id, state)
            assert state[1:3] == bytes([0xfe, 4]), (flag, ovl_id, state)
            assert (word(3), word(5), word(7)) == (0xfd00, 0x1357, 0x5c3a), (
                flag, ovl_id, state)
            assert state[9] == 0x69, (flag, ovl_id, "bank 0 not restored")
            assert state[10] == int(valid) and state[11] == (ovl_id if valid else 255), (
                flag, ovl_id, state)
            assert word(12) == (size if valid else 0x5555), (flag, ovl_id, state)
            assert state[16:] == bytes([int(valid), 0]), (flag, ovl_id, state)
            # The initial HALT gives FFFF. A second real IRQ must arrive inside
            # a full-size flag-1 copy, or at the flag-2 copy's HALT, wrapping to 0.
            want_frames = 0 if valid and (flag == 2 or size == 2048) else 0xffff
            assert word(14) == want_frames, (flag, ovl_id, "IM2 ticks", state)
            if valid:
                bank = (0x11, 0x13, 0x14, 0x16, 0x17)[ovl_id // 7]
                start = 0xc000 + ovl_id % 7 * 2048
                expected = bytes((addr ^ (addr >> 8) ^ bank) & 255
                                 for addr in range(start, start + size))
                assert payload == expected + b"\xa5", (flag, ovl_id, "bank/size")
            else:
                assert payload == b"\xa5" * 2049, (flag, ovl_id, "invalid write")
    print("[OK] 22 real bank loads: five banks, boundary/max-size slots, real HALT, "
          "in-copy IM2/frame wrap, IY/IX/SP and bank-0 restore")


def check_review_ram(work, source):
    """Exercise the overlay API against real ZX128 banks and the shared IM2 ISR."""
    loader = re.sub(r"(?m)^EXTERN[^\n]*", "", source)
    # One harness module holds both files and the loader already includes
    # the Classic bank map: drop REVIEW_IO's copy along with its EXTERNs.
    ports = re.sub(
        r'(?m)^(?:EXTERN|INCLUDE "asm/esxdos/classic_bank_layout.inc")[^\n]*', "",
        (ROOT / "asm/overlay/review_io/file_ports.asm").read_text())
    clock = (ROOT / "asm/spectrum/frame_clock.asm").read_text()
    isr = clock.split("frame_clock_isr:", 1)[1].split("ENDIF", 1)[0]
    # A write is read back through the API after clearing the overlay buffer.
    calls = """
    call _study_ram_capacity
    ld (ram_capacity), hl
    ld a, (ram_di)
    or a
    jr z, ram_enter
    di
ram_enter:
    ld hl, (ram_request)
    call _study_ram_transfer
    ld a, l
    ld (ram_result), a
    ld a, (ram_request + 1)
    bit 7, a
    jr z, ram_returned
    ld hl, 0x6800
    ld de, 0x6801
    ld bc, 80
    ld (hl), 0x3c
    ldir
    ld a, (ram_di)
    or a
    jr z, ram_readback
    di
ram_readback:
    ld hl, (ram_request)
    res 7, h
    call _study_ram_transfer
ram_returned:
    ld a, l
    ld (real_observed), a
"""
    harness = REAL_BANK_HARNESS.replace(
        "    call ovl_ensure_loaded\n    push af\n    pop bc\n"
        "    ld a, c\n    and 1\n    ld (real_observed), a\n", calls)
    harness += """
_esx_handle: DEFB 1
_esx_buf: DEFW 0x6800
_esx_count: DEFW 0
_esx_result: DEFW 0x7777
_study_ram_offset: DEFW 0, 0
_study_ram_bytes: DEFW 0
_study_ram_len: DEFB 0
DEFC _study_ram_io = 0x6800
_esx_fread:
esx_open_common:
    scf
    ret
ram_request: DEFW 0
ram_di: DEFB 0
ram_result: DEFB 255
ram_capacity: DEFW 0
"""
    # Emit both calls' result and the queried capacity alongside loader state.
    harness = harness.replace(
        "    ld a, 10\n    call real_emit_char\nreal_done:",
        "    ld hl, ram_result\n    ld de, 3\n    call real_emit_block\n"
        "    ld a, 10\n    call real_emit_char\nreal_done:")
    # offset/count: normal, final byte, exact end, crossing, out of range,
    # empty (no LDIR), oversized buffer, and a 16-bit count whose low byte fits.
    vectors = [(0, 80), (14256, 80), (14335, 1), (14336, 1),
               (14335, 2), (32767, 1), (14336, 0), (14337, 0),
               (0, 0), (0, 81), (0, 256)]
    count = 0
    for atlas_count in (28, 29):
        (work / "overlay_atlas_table.asm").write_text(
            f"ovl_atlas_count EQU {atlas_count}\novl_atlas_table:\n"
            f"    DW {', '.join(str(n * 100) for n in range(atlas_count + 1))}\n"
            + div_table(atlas_count))
        (work / "ram-bank.asm").write_text(
            harness + "\nreal_isr:" + isr + "\nreal_isr_end:\n"
            + loader + ports + "\nASSERT ovl_bank_load_end < 0xc000\n")
        result = subprocess.run(
            [required_tool("z88dk-z80asm"), "-DNETCHESSZX_CLASSIC_BOOT", "-b",
             "-m", "-r0x8000", "-I.", f"-I={ROOT}", "-O=.", "-o=ram-bank.bin", "ram-bank.asm"],
            cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
        symbols = (work / "ram-bank.map").read_text()
        image = (work / "ram-bank.bin").read_bytes()
        assert len(image) + 0x8000 < 0xc000
        for flag in (0, 1, 2):
            for entry_di in (0, 1):
                for write in (0, 1):
                    for offset, length in vectors:
                        capacity = 14336 if atlas_count == 28 and flag else 0
                        valid = bool(capacity and length <= 80
                                     and offset + length <= capacity)
                        trial = bytearray(image)
                        for name, data in (
                            ("real_flag", bytes([flag])), ("ram_di", bytes([entry_di])),
                            ("ram_request", (offset | write << 15).to_bytes(2, "little")),
                            ("_esx_count", length.to_bytes(2, "little")),
                            ("real_length", (min(length, 80) + 1).to_bytes(2, "little")),
                        ):
                            addr = symbol_address(symbols, name) - 0x8000
                            trial[addr:addr + len(data)] = data
                        (work / "ram-image.bin").write_bytes(trial)
                        result = subprocess.run(
                            [required_tool("z88dk-ticks"), "-mz80", "-b", "zx128",
                             "-int", "70908", "-iochar", "255", "-l", "0x8000",
                             "-pc", "8000", "-end",
                             f'{symbol_address(symbols, "real_done"):x}',
                             "-counter", "12000000", "ram-image.bin"],
                            cwd=work, text=True, capture_output=True)
                        case = (atlas_count, flag, entry_di, write, offset, length)
                        assert result.returncode == 0, (case, result.stderr)
                        match = re.search(r"^S([0-9A-F]+)$", result.stdout, re.M)
                        assert match, (case, result.stdout, result.stderr)
                        observed = bytes.fromhex(match[1])
                        state, payload, tail = observed[:18], observed[18:-3], observed[-3:]
                        word = lambda n: int.from_bytes(state[n:n + 2], "little")
                        assert state[0] == valid and tail[0] == valid, (case, state, tail)
                        assert int.from_bytes(tail[1:], "little") == capacity, case
                        assert state[1:3] == bytes([0xfe, 0 if entry_di and not
                            (valid and length) else 4]), (case, state)
                        assert (word(3), word(5), word(7)) == (0xfd00, 0x1357, 0x5c3a), case
                        assert state[9:12] == bytes([0x69, 1, 0x55]), (case, state)
                        assert word(12) == 0x5555 and state[16:] == b"\0\0", (case, state)
                        if valid and length:
                            expected = (b"\xa5" * length if write else bytes(
                                (a ^ (a >> 8) ^ 0x17) & 255
                                for a in range(0xc000 + offset, 0xc000 + offset + length)))
                            assert payload[:-1] == expected, (case, payload)
                        else:
                            assert payload == bytes([0x3c if write else 0xa5]) * len(payload), case
                        assert payload[-1] == (0x3c if write else 0xa5), (case, payload)
                        # Flag 2 must execute its HALT with interrupts enabled,
                        # even when REVIEW entered under DI; the real ISR ticks.
                        if valid and length and flag == 2:
                            assert word(14) != 0xffff, (case, "missing real frame IRQ")
                        count += 1
    # The Classic seam must add no code or imports to either other target.
    (work / "ram-other.asm").write_text(
        ports.split("PUBLIC _study_seek32", 1)[0] + "\nDEFB 0\n")
    for target in ("NETCHESSZX_NEXT_BANKING", "NETCHESSZX_SPECTRANEXT"):
        result = subprocess.run(
            [required_tool("z88dk-z80asm"), f"-D{target}", "-b", "-m",
             "-O=.", "-o=ram-other.bin", "ram-other.asm"],
            cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
        assert (work / "ram-other.bin").read_bytes() == b"\0", target
        assert "_study_ram_" not in (work / "ram-other.map").read_text(), target
    print(f"[OK] {count} REVIEW bank-7 vectors: roundtrip, bounds, flags/DI, "
          "real HALT/IM2, IY/IX/SP, cache state and atlas-29 fallback")
    check_review_ram_policy(work, loader, ports, isr)


def check_review_ram_policy(work, loader, ports, isr):
    """Native prefix policy against real bank 7, including physical readback."""
    calls = """
    di
    ld hl, (policy_count)
    ld a, (policy_store)
    or a
    jr nz, policy_write
    call _ram_read
    jr policy_returned
policy_write:
    call _ram_store
policy_returned:
    ld a, l
    ld (real_observed), a
    ld hl, (_study_ram_bytes)
    ld (policy_tail), hl
    ld hl, (_esx_result)
    ld (policy_tail + 2), hl
    ld hl, (_esx_count)
    ld (policy_tail + 4), hl
    ld hl, (_esx_buf)
    ld (policy_tail + 6), hl
"""
    harness = REAL_BANK_HARNESS.replace(
        "    call ovl_ensure_loaded\n    push af\n    pop bc\n"
        "    ld a, c\n    and 1\n    ld (real_observed), a\n", calls)
    # Capture state before readback, which deliberately enables IRQs itself.
    harness = harness.replace("    ld hl, 0x6800\n    ld de, (real_length)", """
    ld a, (policy_store)
    or a
    jr z, policy_emit
    ld hl, 0x6800
    ld de, 0x6801
    ld bc, 80
    ld (hl), 0x3c
    ldir
    ld bc, (policy_check_count)
    ld (_esx_count), bc
    ld hl, 0x6800
    ld (_esx_buf), hl
    ld hl, (policy_check_request)
    call _study_ram_transfer
policy_emit:
    ld hl, 0x6800
    ld de, (real_length)""")
    harness = harness.replace("    ld a, 10\n    call real_emit_char\nreal_done:",
        "    ld hl, policy_tail\n    ld de, 8\n    call real_emit_block\n"
        "    ld a, 10\n    call real_emit_char\nreal_done:")
    harness += """
_esx_handle: DEFB 1
_esx_buf: DEFW 0x3333
_esx_count: DEFW 0x4444
_esx_result: DEFW 0x7777
_study_ram_offset: DEFW 0, 0
_study_ram_bytes: DEFW 0
_study_ram_len: DEFB 0
DEFC _study_ram_io = 0x6800
_esx_fread:
esx_open_common:
    scf
    ret
policy_count: DEFW 0
policy_store: DEFB 0
policy_check_count: DEFW 0
policy_check_request: DEFW 0
policy_tail: DEFS 8
"""
    (work / "overlay_atlas_table.asm").write_text(
        "ovl_atlas_count EQU 28\novl_atlas_table:\n"
        f"    DW {', '.join(str(n * 100) for n in range(29))}\n" + div_table(28))
    (work / "policy-bank.asm").write_text(
        harness + "\nreal_isr:" + isr + "\nreal_isr_end:\n" + loader + ports)
    result = subprocess.run(
        [required_tool("z88dk-z80asm"), "-DNETCHESSZX_CLASSIC_BOOT", "-b", "-m",
         "-r0x8000", "-I.", f"-I={ROOT}", "-O=.", "-o=policy-bank.bin", "policy-bank.asm"],
        cwd=work, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    symbols = (work / "policy-bank.map").read_text()
    image = (work / "policy-bank.bin").read_bytes()
    policy_size = (symbol_address(symbols, "_study_ram_capacity")
                   - symbol_address(symbols, "ram_remaining"))
    assert policy_size < 180, policy_size
    # offset, prefix, count: hits, gaps, disabled/high bits, boundary truncation,
    # transfer faults, zero count and overwrite without reducing a valid tail.
    vectors = [(0, 0, 30), (0, 80, 30), (30, 80, 30), (80, 80, 30),
               (81, 80, 30), (0, 0xffff, 30), (60000, 80, 30),
               (75000, 80, 30), (0, 0x8000, 30), (0x10000, 0, 30),
               (14335, 14336, 1), (14335, 14336, 2),
               (14336, 14336, 0), (14336, 14336, 1), (0, 100, 81),
               (0, 0, 0), (10, 100, 30)]
    count = 0
    for flag in (0, 1, 2):
        for store in (0, 1):
            for offset, prefix, length in vectors:
                trial = bytearray(image)
                check_count = min(length, 80)
                check_offset = offset & 32767
                if check_offset + check_count > 14336:
                    check_offset = 0
                for name, data in (
                    ("real_flag", bytes([flag])), ("policy_store", bytes([store])),
                    ("_study_ram_offset", offset.to_bytes(4, "little")),
                    ("_study_ram_bytes", prefix.to_bytes(2, "little")),
                    ("_study_ram_len", bytes([length])),
                    ("policy_count", length.to_bytes(2, "little")),
                    ("policy_check_count", check_count.to_bytes(2, "little")),
                    ("policy_check_request", check_offset.to_bytes(2, "little")),
                    ("real_length", (81).to_bytes(2, "little")),
                ):
                    addr = symbol_address(symbols, name) - 0x8000
                    trial[addr:addr + len(data)] = data
                (work / "policy-image.bin").write_bytes(trial)
                result = subprocess.run(
                    [required_tool("z88dk-ticks"), "-mz80", "-b", "zx128", "-int",
                     "70908", "-iochar", "255", "-l", "0x8000", "-pc", "8000",
                     "-end", f'{symbol_address(symbols, "real_done"):x}',
                     "-counter", "12000000", "policy-image.bin"],
                    cwd=work, text=True, capture_output=True)
                case = (flag, store, offset, prefix, length)
                assert result.returncode == 0, (case, result.stderr)
                match = re.search(r"^S([0-9A-F]+)$", result.stdout, re.M)
                assert match, (case, result.stdout, result.stderr)
                observed = bytes.fromhex(match[1])
                state, payload, tail = observed[:18], observed[18:-8], observed[-8:]
                words = [int.from_bytes(tail[n:n + 2], "little") for n in range(0, 8, 2)]
                remaining = (-1 if offset >> 16 or (offset | prefix) & 0x8000
                             else prefix - offset)
                attempted = remaining >= (0 if store else length)
                truncated = store and attempted and offset + length > 14336
                attempted = attempted and not truncated
                transferred = bool(attempted and flag and length <= 80
                                   and offset + length <= 14336)
                want_prefix = (offset if truncated else 0xffff if attempted and
                               not transferred else max(prefix, offset + length)
                               if store and transferred else prefix)
                expected = [want_prefix, length if transferred and not store else
                            0x7777, length if attempted else 0x4444,
                            0x6800 if attempted else 0x3333]
                assert words == expected, (case, words, expected)
                if not store:
                    assert state[0] == transferred, (case, state)
                word = lambda n: int.from_bytes(state[n:n + 2], "little")
                assert (word(3), word(5), word(7)) == (0xfd00, 0x1357, 0x5c3a), case
                assert state[9:12] == bytes([0x69, 1, 0x55]), (case, state)
                assert word(12) == 0x5555 and state[16:] == b"\0\0", (case, state)
                assert state[1:3] == bytes([0xfe, 4 if transferred and length else 0]), case
                fill = 0x3c if store else 0xa5
                want = bytearray([fill] * 81)
                if store and flag and check_count:
                    want[:check_count] = (bytes([0xa5] * check_count) if transferred
                        else bytes((a ^ (a >> 8) ^ 0x17) & 255 for a in
                                   range(0xc000 + check_offset, 0xc000 + check_offset + check_count)))
                elif not store and transferred and length:
                    want[:length] = bytes((a ^ (a >> 8) ^ 0x17) & 255 for a in
                                         range(0xc000 + offset, 0xc000 + offset + length))
                assert payload == want, (case, payload, want)
                count += 1
    print(f"[OK] {count} native REVIEW prefix-policy vectors; {policy_size} overlay bytes")


# Classic overlay owning each traced call; T, E and hidden-page F load nothing.
MOVE_OVERLAYS = {"R": ("RULES",), "G": ("GUI_LOG",), "g": ("GUI_LOG",),
                 "N": ("GUI_LOG",), "J": ("SAVELOAD",), "S": ("STATUS",),
                 "K": ("BOARD", "RECOVERY"), "T": (), "E": (), "F": ()}

MOVE_STUBS = r"""
#include <stdint.h>
#include <stdio.h>
#include "spectrum/render_status.h"
#include "spectrum/platform/audio.h"
#include "common/game_limits.h"
#define NETCHESSZX_FASTCALL
#define SPECTRUM_BOARD_CHECK_NONE 0u
#define SPECTRUM_BOARD_CHECK 1u
#define SPECTRUM_BOARD_CHECK_MATE 2u
#define SPECTRUM_BOARD_STALEMATE 3u
#define STATUS_PHASE_CONNECTED 3u
#define STATUS_PHASE_GAME 4u
#define SPECTRUM_GUI_TURN_WHITE 0u
#define SPECTRUM_GUI_TURN_BLACK 1u
#define SPECTRUM_GUI_TURN_WHITE_CHECK 2u
#define SPECTRUM_GUI_TURN_BLACK_CHECK 3u
#define COMPUTER_ACTIVE() 0u
#define NETCHESSZX_UI_PHASE_YOUR_TURN "Your turn"
#define notify_info_msg(id) putchar('N')
#define netchesszx_session_view() (&view)
static struct { uint8_t game_status_active; } view = { 1u };
static uint8_t state_in, white, local_turn, game_check_state, status_phase_current;
static uint8_t status_ok = 1u;
static const char *msg_checkmate_won = "w", *msg_checkmate_lost = "l",
                  *msg_stalemate = "s";
static uint8_t spectrum_board_san_append_suffix(char *s) { (void)s; putchar('R'); return state_in; }
static uint8_t spectrum_board_check_state(void) { putchar('R'); return state_in; }
static uint8_t netchesszx_notation_is_san(void) { return 1u; }
static const char *move_display_with_check_suffix(const char *m, char *o, uint8_t s) { (void)o; (void)s; return m; }
static void spectrum_gui_add_move(const char *p, const char *d) { (void)p; (void)d; putchar('G'); }
static void spectrum_gui_prepare_move_row(void) { putchar('g'); }
static void spectrum_journal_after_move(const char *m) { (void)m; putchar('J'); }
static void spectrum_gui_apply_move(const char *m) { (void)m; }
static void pending_local_clear(void) {}
static void end_game_over(const char *m) { (void)m; putchar('E'); }
static uint8_t side_to_move_is_white(void) { return white; }
#define GAME_SIDE_TO_MOVE_IS_FIRST() side_to_move_is_white()
static void spectrum_app_move_timer_reset(void) { putchar('T'); }
static void recovery_checkpoint(void) { putchar('K'); }
static void game_stats_refresh(void) { putchar('F'); }
static uint8_t spectrum_gui_status_phase(uint8_t s) { (void)s; putchar('S'); return status_ok; }
static void spectrum_gui_set_turn_label(uint8_t m) { (void)m; }
static void cursor_hide(void) {}
static void cursor_show(void) {}
static void cursor_reset_default_square(void) {}
static void notify_info(const char *t) { (void)t; }
"""

MOVE_MAIN = r"""
int main(void)
{
    char san[8] = "e4";
    uint8_t game, local;

    for (game = 0u; game < 2u; ++game)
        for (state_in = 0u; state_in < 4u; ++state_in)
            for (white = 0u; white < 2u; ++white)
                for (local = 0u; local < 2u; ++local) {
                    status_phase_current = game ? STATUS_PHASE_GAME
                                                : STATUS_PHASE_CONNECTED;
                    finish_applied_move("1", "e2e4", san, 1u, "e4", local);
                    printf(" %u\n", (unsigned)game_check_state);
                }
    /* A GAME paint whose STATUS overlay failed to load is retried. */
    status_phase_current = STATUS_PHASE_CONNECTED;
    state_in = white = 0u;
    status_ok = 0u;
    finish_applied_move("1", "e2e4", san, 1u, "e4", 1u);
    status_ok = 1u;
    finish_applied_move("1", "e2e4", san, 1u, "e4", 1u);
    finish_applied_move("1", "e2e4", san, 1u, "e4", 1u);
    printf(" %u\n", (unsigned)status_phase_current);
    return 0;
}
"""


def classic_move_loads(trace):
    """Overlay loads in a single-slot Classic run; BOARD applied the move."""
    loaded, loads = "BOARD", 0
    for call in trace:
        for overlay in MOVE_OVERLAYS[call]:
            loads += overlay != loaded
            loaded = overlay
    return loads


def check_move_overlay_sequence(work, app):
    """Execute the real post-move bookkeeping with tracing callees: GUI_LOG's
    next row and the opponent's-turn notice follow the added move while that
    overlay is loaded, finished games get neither, and a GAME status already
    on screen is not reloaded. The chess turn label and verdict come from
    the game ports (game_ports.inc, game_move.inc)."""
    code = "".join(block(app, start, end) for start, end in (
        ("#define GAME_STATE_CLEAR()", "#define GAME_CURSOR_HOME"),
        ("static void status_show_phase(", "/* status_refresh_game()"),
        ("static void status_refresh_game(", "static void pending_local_clear("),
        ("#define TURN_NOTICE(", "static void local_controls_reset("),
        ("static void finish_applied_move(",
         "static const char *move_san_or_fallback("),
    ))
    (work / "move.c").write_text(MOVE_STUBS + code + MOVE_MAIN)
    exe = work / "move.exe"
    for command in (
        [required_tool("gcc"), "-std=c99", "-Wall", "-Wextra", "-Werror",
         "-D__z88dk_fastcall=", f"-I{ROOT / 'src'}", "move.c", "-o", str(exe)],
        [str(exe)],
    ):
        result = subprocess.run(command, cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
    lines = iter(result.stdout.split())
    for game in (0, 1):
        for state in range(4):
            for white in (0, 1):
                for local in (0, 1):
                    trace, check = next(lines), int(next(lines))
                    # The turn timer restarts as soon as the move is
                    # captured, so later bookkeeping counts for the next turn.
                    want = "RG" + ("g" if state <= 1 and white else "")
                    # The opponent's-turn notice is a GUI_LOG message too.
                    want += "N" if state == 0 and not local else ""
                    want += "JT"
                    if state >= 2:
                        want += "E"
                    else:
                        want += "" if game else "S"
                        want += "KF"
                    assert trace == want, (game, state, white, local, trace)
                    assert check == (1 if state == 1 else 0), (state, check)
                    if game and state == 0 and not local:
                        assert classic_move_loads(trace) == 5, trace
    trace, phase = next(lines), int(next(lines))
    assert trace == "RGJTSKF" * 2 + "RGJTKF", trace
    assert phase == 4, phase


HOT_CLASSIFY_SRC = (
    "src/spectrum/config/session.c", "src/spectrum/session/identity.c",
    "src/spectrum/session/state.c",
    "src/common/protocol/direct_session_protocol.c",
    "src/common/protocol/game_protocol.c",
    "src/common/protocol/game_protocol_extra.c",
    "src/common/protocol/game_protocol_mach.c",
    "src/common/protocol/mqtt_session_protocol.c",
    "src/spectrum/session/mqtt.c", "src/spectrum/session/event.c",
)

HOT_CLASSIFY_MAIN = r"""
#include <stdio.h>
#include "spectrum/session/event.h"

netchesszx_session_event_t control_classify_real(const char *payload);
static unsigned control_calls;

netchesszx_session_event_t netchesszx_session_classify_game_payload(
    const char *payload)
{
    ++control_calls;
    return control_classify_real(payload);
}

static int expect(const char *payload, netchesszx_session_event_t event,
                  unsigned calls)
{
    netchesszx_session_event_t got;

    control_calls = 0u;
    got = netchesszx_session_classify_event(payload, 0u, 0u, 1u);
    if (got != event || control_calls != calls) {
        printf("%s: event %d (want %d), CONTROL calls %u (want %u)\n",
               payload, (int)got, (int)event, control_calls, calls);
        return 1;
    }
    return 0;
}

int main(void)
{
    return expect("MOVE 1 e2e4", NETCHESSZX_SESSION_EVENT_MOVE, 0u) |
           expect("CHAT hi", NETCHESSZX_SESSION_EVENT_CHAT, 0u) |
           expect("ACK 1", NETCHESSZX_SESSION_EVENT_ACK_MOVE, 0u) |
           expect("ACK 12345 e4", NETCHESSZX_SESSION_EVENT_ACK_MOVE, 0u) |
           expect("ACK 123456", NETCHESSZX_SESSION_EVENT_UNKNOWN, 1u) |
           expect("ACK GAME START", NETCHESSZX_SESSION_EVENT_ACK_GAME_START,
                  1u);
}
"""


def check_hot_classification(work):
    """On Classic a ply's MOVE and the ACK of a move (like CHAT) are
    classified without loading CONTROL; other ACKs still go through it."""
    (work / "hot.c").write_text(HOT_CLASSIFY_MAIN)
    gcc = required_tool("gcc")
    flags = ["-std=c99", "-Wall", "-Wextra", "-Werror", f"-I{ROOT / 'src'}"]
    exe = work / "hot.exe"
    for command in (
        [gcc, *flags, "-Dnetchesszx_session_classify_game_payload="
         "control_classify_real", "-c",
         str(ROOT / "src/spectrum/overlay/control_ovl.c"), "-o", "control.o"],
        [gcc, *flags, *(str(ROOT / s) for s in HOT_CLASSIFY_SRC), "control.o",
         "hot.c", "-o", str(exe)],
        [str(exe)],
    ):
        result = subprocess.run(command, cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr


def check_gui_log_chat_interrupt(source):
    function = block(source, "_gui_log_add_chat_ovl:", "chat_new_row:")
    assert re.fullmatch(
        r"_gui_log_add_chat_ovl:\s+ld a, \(_setup_restart_requested\)\s+and 4\s+"
        r"jr z, gui_log_chat_enabled\s+ld l, 1\s+ret\s+gui_log_chat_enabled:\s+"
        r"IFDEF NETCHESSZX_SDCC_IY\s+IFNDEF NETCHESSZX_SPECTRANEXT\s+"
        r"ei\s+ENDIF\s+ENDIF\s+.*",
        re.sub(r";[^\n]*", "", function),
        re.S,
    ), "Classic/Next GUI_LOG chat entry must enable interrupts before rendering"


def check_direct_read_interrupt(source):
    marker = "uint8_t direct_read_payload_ovl("
    starts = [m.start() for m in re.finditer(re.escape(marker), source)]
    head = lambda at: source[at:source.index("\n", at)]
    start = [at for at in starts if "__naked" not in head(at)][-1]
    function = source[start:source.index(
        "return (uint8_t)SPECTRUM_NET_READ_TIMEOUT;", start)]
    assert re.search(
        r"NETCHESSZX_SDCC_IY.*?#asm\s+ei\s+#endasm.*?"
        r"direct_drain_uart_ovl\(",
        function,
        re.S,
    ), "Classic/Next DIRECT read must enable interrupts before draining UART"
    # DIRECT_AT_ASM (Classic/Next only) replaces the C with a naked entry.
    for at in (at for at in starts if "__naked" in head(at)):
        body = source[at:source.index("#endasm", at)]
        assert re.match(r"[^{]*\{\s*\(void\)ctx;\s*#asm\s+ei\s", body), (
            "Classic/Next DIRECT ASM read must enable interrupts first"
        )
        assert "call _direct_drain_uart_ovl" in body, (
            "Classic/Next DIRECT ASM read must drain UART after its ei"
        )


def check_about_interrupt(source):
    start = source.rindex("_about_render_ovl_entry:")
    function = source[start:source.index("about_ok:", start)]
    assert re.search(
        r"push ix\s+push iy.*?IFDEF NETCHESSZX_SDCC_IY\s+"
        r"IFNDEF NETCHESSZX_SPECTRANEXT\s+ei\s+ENDIF\s+ENDIF\s+"
        r"call ovl_close_overlay_file",
        function,
        re.I | re.S,
    ), "Classic About must enable its resident frame interrupt before I/O"
    read_start = source.index("about_read_input:", start)
    read_end = source.index("about_close:", read_start)
    read_input = source[read_start:read_end]
    assert "halt" not in read_input.lower(), (
        "Classic About must not add per-group input latency"
    )
    assert re.search(r"call about_dzx0_standard", read_input, re.I)
    assert re.search(r"ld ix, about_directory", function, re.I)


def check_fileui_interrupts(source):
    render = block(
        source,
        "uint8_t fileui_render_ovl(",
        "/* Resolves the file name",
    )
    pick = source[source.index("uint8_t fileui_pick_ovl("):]
    guard = (
        r"NETCHESSZX_SDCC_IY.*?!defined\(NETCHESSZX_SPECTRANEXT\).*?"
        r"#asm\s+ei\s+#endasm"
    )
    assert re.search(guard, render, re.S), (
        "Classic/Next FILEUI render must enable interrupts before drawing and I/O"
    )
    assert re.search(guard, pick, re.S), (
        "Classic/Next FILEUI pick must enable interrupts before directory I/O"
    )


def check_close_and_dat_read_preserve_ix(work, source):
    """esxDOS 0.9.0 F_CLOSE (0x9B) may clobber IX; Classic ovl_close,
    ovl_close_overlay_file and ovl_dat_read must preserve IX, IY and CF."""
    dat_read = block(source, "ovl_dat_read:", "piece_set_offsets:")
    open_ro = block(source, "ovl_esx_open_readonly:",
                    "ENDIF\novl_exec_after_xfs_helper:")
    reader = block(source, "ovl_read_chunked:",
                   "IFNDEF NETCHESSZX_SPECTRANEXT\novl_load_fail_close:")
    close_fn = block(source, "ovl_close_overlay_file:",
                     "IFDEF NETCHESSZX_SPECTRANEXT\nSECTION spxn_boot")
    harness = """
SECTION code_user
    ld sp, 0xFF00
    ld a, 254
    ld (0xF800), a
    ld a, 0xC3
    ld (0x0008), a
    ld hl, ix_rst8_stub
    ld (0x0009), hl
    ld iy, 0x5C3A

    ; 1. ovl_close_overlay_file with open handle: F_CLOSE clobbers IX/IY.
    ld a, 1
    ld (ovl_file_open), a
    ld a, 7
    ld (ovl_handle), a
    xor a
    ld (close_calls), a
    ld (close_carry), a
    ld ix, 0xFDF8
    call ovl_close_overlay_file
    ld a, (close_calls)
    cp 1
    jp nz, ix_fail
    ld a, (ovl_file_open)
    or a
    jp nz, ix_fail
    call ix_check_regs

    ; 2. ovl_close preserves CF from F_CLOSE as well as IX/IY.
    ld a, 1
    ld (close_carry), a
    ld a, 7
    ld (ovl_handle), a
    ld ix, 0xFDF8
    call ovl_close
    jp nc, ix_fail
    call ix_check_regs

    ; 3. ovl_dat_read with open overlay handle: F_CLOSE + F_OPEN + F_SEEK +
    ;    F_READ + F_CLOSE all clobber IX/IY (48K mc_cold_load / computer_load).
    xor a
    ld (close_carry), a
    ld (close_calls), a
    ld a, 1
    ld (ovl_file_open), a
    ld a, 9
    ld (ovl_handle), a
    ld ix, 0xFDF8
    ld hl, 0x0379
    ld de, 0x9000
    ld bc, 0x0020
    call ovl_dat_read
    jp c, ix_fail
    ld a, (close_calls)
    cp 2
    jp nz, ix_fail
    ld a, (ovl_file_open)
    or a
    jp nz, ix_fail
    call ix_check_regs
    ld hl, (ix_seek_bc)
    ld a, h
    or l
    jp nz, ix_fail
    ld hl, (ix_seek_de)
    ld de, 0x7379
    or a
    sbc hl, de
    jp nz, ix_fail

    ; 4. ovl_dat_read with offset >= 0x9000 (0xA800 + 0x7000 = 0x11800) must
    ;    propagate the carry into BC=0x0001, DE=0x1800 without wrapping.
    ld ix, 0xFDF8
    ld hl, 0xA800
    ld de, 0x9000
    ld bc, 0x0200
    call ovl_dat_read
    jp c, ix_fail
    call ix_check_regs
    ld hl, (ix_seek_bc)
    ld de, 0x0001
    or a
    sbc hl, de
    jp nz, ix_fail
    ld hl, (ix_seek_de)
    ld de, 0x1800
    or a
    sbc hl, de
    jp nz, ix_fail

    xor a
    ld (0xF800), a
    jp 0

ix_check_regs:
    push ix
    pop hl
    ld de, 0xFDF8
    or a
    sbc hl, de
    jp nz, ix_fail
    push iy
    pop hl
    ld de, 0x5C3A
    or a
    sbc hl, de
    jp nz, ix_fail
    ret

ix_fail:
    ld a, 255
    ld (0xF800), a
    jp 0

ix_rst8_stub:
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    ld ix, 0x2345
    ld iy, 0
    cp 0x9f
    jr nz, ix_rst8_not_seek
    ld (ix_seek_bc), bc
    ld (ix_seek_de), de
    or a
    ret
ix_rst8_not_seek:
    cp 0x9b
    jr nz, ix_rst8_not_close
    ld hl, close_calls
    inc (hl)
    ld a, (close_carry)
    rra
    ret
ix_rst8_not_close:
    cp 0x9a
    jr nz, ix_rst8_ok
    ld a, 3
ix_rst8_ok:
    or a
    ret

_spectrum_uart_background_pump:
    ret

ovl_handle:    defb 0
ovl_file_open: defb 0
close_calls:   defb 0
close_carry:   defb 0
ix_seek_bc:    defw 0
ix_seek_de:    defw 0
asset_filename:
    defm "SHATRANJ.TAP"
    defb 0
"""
    (work / "ix_preserve.asm").write_text(
        f"classic_dat_base EQU {DAT_BASE}\n" + harness
        + open_ro + dat_read + reader + close_fn)
    for command in (
        [required_tool("z88dk-z80asm"), "-b", "-m", "-r0x8000",
         "-DNETCHESSZX_SDCC_IY", "-O=.", "-o=ix_preserve.bin", "ix_preserve.asm"],
        [required_tool("z88dk-ticks"), "-mz80", "-l", "0x8000", "-pc", "8000",
         "-end", "0", "-counter", "1000000", "-output", "ix_preserve.ram",
         "ix_preserve.bin"],
    ):
        result = subprocess.run(command, cwd=work, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
    ram = (work / "ix_preserve.ram").read_bytes()
    assert ram[0xF800] == 0 and int.from_bytes(ram[0x10006:0x10008], "little") == 0, (
        f"Classic ovl_close/ovl_dat_read IX preservation vector failed: {ram[0xF800]}"
    )


def check_bank_window(source):
    """While a cache bank is paged in, the top 16K is that bank's RAM: the
    copy may use only registers and LDIR, never a resident variable, the
    stack or a call. Flat-memory vectors cannot see a violation."""
    body = source.split("ovl_bank_load:", 1)[1].split("ovl_bank_ports:", 1)[0]
    lines = [line.split(";", 1)[0].strip().lower() for line in body.splitlines()]
    lines = [line for line in lines if line]
    outs = [index for index, line in enumerate(lines) if line.startswith("out (c),")]
    assert len(outs) == 2, outs
    for line in lines[outs[0] + 1:outs[1]]:
        assert "(" not in line, line
        assert line.split()[0] not in ("call", "push", "pop", "rst", "jp", "jr"), line


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        check_dispatch(work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        check_read(work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        check_close_and_dat_read_preserve_ix(
            work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        check_load_retry(
            work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        for flag in (1, 2):
            check_bank_load(
                work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text(), flag)
        check_real_banks(work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        check_review_ram(work, (ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        check_bank_window((ROOT / "asm/esxdos/overlay_loader.asm").read_text())
        check_move_overlay_sequence(work, "".join(
            (ROOT / "src/spectrum/app" / name).read_text()
            for name in ("app.c", "game_ports.inc", "game_move.inc")))
        check_hot_classification(work)
        check_gui_log_chat_interrupt(
            (ROOT / "asm/overlay/gui_log/entry_gui_log.asm").read_text()
        )
        check_direct_read_interrupt(
            (ROOT / "src/spectrum/overlay/direct_ovl.c").read_text()
        )
        check_about_interrupt(
            (ROOT / "asm/overlay/about/entry_about.asm").read_text()
        )
        check_fileui_interrupts(
            (ROOT / "src/spectrum/overlay/fileui_ovl.c").read_text()
        )
    print("[OK] Classic dispatcher, single-read loader and its retry, "
          "128K bank load, move overlay order "
          "and live-interrupt overlay seams")
