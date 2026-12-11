#!/usr/bin/env python3
"""Execute native Study READ/WRITE carry and 32-bit SEEK with real esxDOS wrappers."""

from pathlib import Path
import tempfile

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)

HARNESS = r"""
SECTION code_user
PUBLIC test_start, test_done, test_result
EXTERN _study_read, _study_seek32, _study_open_update, _config_read_close
EXTERN _esx_handle, _esx_buf, _esx_count, _esx_result, _esx_fwrite
IFNDEF ESX_NO_CREATE
EXTERN _esx_fcreate
ENDIF
IFNDEF ESX_NO_CREATE_NEW
EXTERN _esx_fcreate_new
ENDIF
PUBLIC _config_load_ovl, _config_save_ovl, _config_defaults_ovl
PUBLIC _netchess_mqtt_session_parse_u16_token
_config_load_ovl:
_config_save_ovl:
_config_defaults_ovl:
_netchess_mqtt_session_parse_u16_token:
    ret

test_start:
    di
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x2345
    ld a, 0xc3
    ld (8), a
    ld hl, rom
    ld (9), hl
    ld hl, filename
    call _study_open_update
    ld a, (_esx_handle)
    cp 1                       ; raw fd zero remains valid
    jp nz, failed
    ld a, (open_mode)
    cp 3                       ; update, never truncate/create
    jp nz, failed
IFNDEF ESX_NO_CREATE
    ld hl, filename
    call _esx_fcreate
    ld a, (open_mode)
    cp 14                      ; write + create/truncate, even without CREATE_NEW
    jp nz, failed
ENDIF
IFNDEF ESX_NO_CREATE_NEW
    ld hl, filename
    call _esx_fcreate_new
    ld a, (open_mode)
    cp 6                       ; write + exclusive create
    jp nz, failed
ENDIF
    ld hl, buffer
    ld (_esx_buf), hl
    ld hl, 2
    ld (_esx_count), hl
    call _study_read
    dec l
    jp nz, failed
    ld hl, (_esx_result)
    ld a, l
    cp 2
    jp nz, failed
    ld a, 1
    ld (mode), a
    call _study_read             ; EOF is a successful zero-byte read
    dec l
    jp nz, failed
    ld hl, (_esx_result)
    ld a, h
    or l
    jp nz, failed
    ld a, 2
    ld (mode), a
    call _study_read             ; READ carry must not become EOF success
    ld a, l
    or a
    jp nz, failed
    call _config_read_close      ; READ fails, CLOSE succeeds
    ld a, l
    or a
    jp z, failed
    ld a, 1                     ; successful empty file
    ld (mode), a
    call _config_read_close
    ld a, l
    or a
    jp nz, failed
    ld a, 3                     ; READ succeeds, CLOSE fails
    ld (mode), a
    call _config_read_close
    ld a, l
    or a
    jp z, failed
    ld a, (closes)
    cp 3
    jp nz, failed
    xor a
    ld (mode), a
    call _esx_fwrite             ; WRITE success keeps the count and clears carry
    jp c, failed
    ld hl, (_esx_result)
    ld de, 2
    or a
    sbc hl, de
    jp nz, failed
    ld a, 2
    ld (mode), a
    call _esx_fwrite             ; WRITE failure keeps carry and stores zero
    jp nc, failed
    ld hl, (_esx_result)
    ld a, h
    or l
    jp nz, failed
    ld hl, offset
    call _study_seek32
    dec l
    jp nz, failed
    ld hl, (seek_low)
    ld de, 0x5678
    or a
    sbc hl, de
    jp nz, failed
    ld hl, (seek_high)
    ld de, 0x1234
    or a
    sbc hl, de
    jp nz, failed
    push iy
    pop hl
    ld de, 0x5c3a
    or a
    sbc hl, de
    jp nz, failed
    push ix
    pop hl
    ld de, 0x2345
    or a
    sbc hl, de
    jp nz, failed
    xor a
    jr finish
failed:
    ld a, 1
finish:
    ld (test_result), a
test_done:
    jp test_done

rom:
    ld (io_handle), a
    ex (sp), hl
    ld a, (hl)
    inc hl
    ex (sp), hl
    cp 0x9a
    jr z, rom_open
    cp 0x9f
    jr z, rom_seek
    cp 0x9b
    jr z, rom_close
    cp 0x9e
    jr z, rom_io
    cp 0x9d
    jr nz, rom_error
rom_io:
    ld a, (io_handle)
    or a                       ; raw fd zero is passed to both READ and WRITE
    jr nz, rom_error
    ld a, b
    or a
    jr nz, rom_error
    ld a, c
    cp 2
    jr nz, rom_error
    push ix
    pop hl
    ld de, buffer
    or a
    sbc hl, de
    jr nz, rom_error
    ld ix, 0x7788              ; ROM clobbers must not escape either wrapper
    ld iy, 0x99aa
    ld a, (mode)
    cp 2
    jr z, rom_error
    cp 1
    ld bc, 0
    ret z
    ld bc, 2
    or a
    ret
rom_open:
    ld a, b
    ld (open_mode), a
    xor a
    ret
rom_close:
    ld hl, closes
    inc (hl)
    ld a, (mode)
    cp 3
    jr z, rom_error
    or a
    ret
rom_seek:
    ld (seek_low), de
    ld (seek_high), bc
    or a
    ret
rom_error:
    ld ix, 0x7788
    ld iy, 0x99aa
    ld a, 9
    scf
    ret
filename: defm "/SYS/CONFIG/SHATREV.TMP"
    defb 0
offset: defb 0x78, 0x56, 0x34, 0x12
mode: defb 0
closes: defb 0
open_mode: defb 0
io_handle: defb 0
seek_low: defw 0
seek_high: defw 0
buffer: defs 2
test_result: defb 255
"""


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="study-file-ports-") as folder:
        root = Path(folder)
        profiles = {
            "full": [],
            "config": ["ESX_NO_CREATE", "ESX_NO_MKDIR"],
            "recovery": ["ESX_NO_CREATE_NEW"],
            "review": ["ESX_NO_CREATE_NEW", "ESX_NO_MKDIR"],
        }
        for platform, flags in (("classic", []), ("next", ["NETCHESSZX_NEXT_BANKING"])):
            for name, profile in profiles.items():
                directory = root / platform / name
                directory.mkdir(parents=True)
                harness = directory / "harness.asm"
                binary = directory / "study.bin"
                harness.write_text(HARNESS, encoding="ascii")
                symbols = assemble_vector(required_tool("z88dk-z80asm"), harness, [
                    ROOT / "asm/overlay/review_io/file_ports.asm",
                    ROOT / "asm/overlay/config/entry_config.asm",
                    ROOT / "asm/esxdos/esx_fileio_spectalk.asm",
                ], binary, defines=flags + profile)
                for flag, symbol in (("ESX_NO_CREATE", "_esx_fcreate"),
                                     ("ESX_NO_CREATE_NEW", "_esx_fcreate_new"),
                                     ("ESX_NO_MKDIR", "_esx_mkdir")):
                    assert (f"{symbol} " in symbols) == (flag not in profile), (platform, name, symbol)
                result, output, pc, _, _ = execute_vector(
                    required_tool("z88dk-ticks"), binary, symbols, counter=100000,
                    cpu="z80n" if flags else "z80")
                assert result == 0 and pc == symbol_address(symbols, "test_done"), (platform, name, output)
    print("study native READ/WRITE/SEEK ports ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
