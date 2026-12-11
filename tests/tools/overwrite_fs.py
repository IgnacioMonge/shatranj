"""Reuse the strict esxDOS byte-file model for storage transaction vectors."""
from test_spectrum_asm_vectors import JOURNAL_FS_ASM, JOURNAL_FS_DATA

NAMES = ("01692010.STJ", "01692011.STJ", "SHATSWAP.BAK", "SHATSWAP.TMP",
         "01692010.STF", "01692011.STF", "SHATSWAP.ID", "01692010.SOB")

PATH_LOOKUP = r"""
fs_path_file:
    push ix
    pop hl
    ld de, 0
fs_basename:
    ld a, (hl)
    inc hl
    or a
    jr z, fs_find_name
    cp '/'
    jr nz, fs_basename
    ld e, l
    ld d, h
    jr fs_basename
fs_find_name:
    ld (fs_basename_ptr), de
    ld ix, fs_names
    ld b, 0
fs_find_next:
    ld e, (ix)
    ld d, (ix+1)
    ld hl, (fs_basename_ptr)
fs_find_char:
    ld a, (de)
    cp (hl)
    jr nz, fs_find_other
    inc de
    inc hl
    or a
    jr nz, fs_find_char
    push bc
    call fs_base
    pop bc
    or a
    ret
fs_find_other:
    inc ix
    inc ix
    inc b
    ld a, b
    cp 8
    jr nz, fs_find_next
    scf
    ret
fs_basename_ptr: defw 0
"""

RENAME = r"""
fs_rename:
    push de
    call fs_path_file
    pop de
    jp c, fs_err
    ld (fs_rename_source), hl
    push de
    pop ix
    call fs_path_file
    jp c, fs_err
    ld (fs_rename_dest), hl
    ld a, (rename_count)
    inc a
    ld (rename_count), a
    ld b, a
    ld a, 1
fs_rename_bit:
    dec b
    jr z, fs_rename_mask
    add a, a
    jr fs_rename_bit
fs_rename_mask:
    ld b, a
    ld a, (rename_fail)
    and b
    jp nz, fs_err
    ld hl, (fs_rename_dest)
    ld a, (hl)
    or a
    jp nz, fs_err
    ld hl, (fs_rename_source)
    ld a, (hl)
    or a
    jp z, fs_err
    ld de, (fs_rename_dest)
    ld bc, FS_FILE_SIZE
    ldir
    ld hl, (fs_rename_source)
    ld (hl), 0
    xor a
    ret
fs_rename_source: defw 0
fs_rename_dest: defw 0
rename_count: defb 0
rename_fail: defb 0
unlink_fail: defb 255
probe_fail: defb 255
fs_names: defw name_0,name_1,name_2,name_3,name_4,name_5,name_6,name_7
"""


def model() -> str:
    source = JOURNAL_FS_ASM.replace("FS_FILE_SIZE EQU 0x220", "FS_FILE_SIZE EQU 0x100")
    start = source.index("fs_path_file:")
    end = source.index("fs_open:\n", start)
    source = source[:start] + PATH_LOOKUP + source[end:]
    source = source.replace("    cp 0xAD\n", "    cp 0xB0\n    jp z, fs_rename\n    cp 0xAD\n")
    source = source.replace("    jp c, fs_err\n    push hl\n", """    jp c, fs_err
    ld a, (probe_fail)
    cp b
    ld a, 6
    scf
    ret z
    push hl
""", 1)
    source = source.replace("fs_unlink:\n    call fs_path_file\n", """fs_unlink:
    call fs_path_file
    ld a, (unlink_fail)
    cp b
    jp z, fs_err
""")
    return source + RENAME + JOURNAL_FS_DATA + "\n" + "\n".join(
        f'name_{i}: defm "{name}"\n defb 0' for i, name in enumerate(NAMES))
