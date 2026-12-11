; Classic LOAD/SAVE use JOURNAL. Keep the old entry table and a compact ERASE
; operation instead of linking the generic C save-path builder for one caller.
SECTION code_user
INCLUDE "asm/app/overlay_layout.inc"
PUBLIC _saveload_load_nczs_ovl, _saveload_save_nczs_ovl
PUBLIC _saveload_erase_nczs_ovl
PUBLIC _saveload_stage_ovl
EXTERN _esx_funlink, _esx_result
EXTERN ja_tmp                   ; journal_append: "/SYS/CONFIG/SHATJRNL.TMP"

_saveload_load_nczs_ovl:
_saveload_save_nczs_ovl:
_saveload_stage_ovl:
    ld a, 2
    jr ec_error

_saveload_erase_nczs_ovl:
    ld hl, (OVL_CONTEXT)
    ld a, h
    or l
    jr z, ec_bad_name
    ld a, (hl)
    or a
    jr z, ec_bad_name
    push hl
    ld hl, ja_tmp               ; its 12-byte "/SYS/CONFIG/" prefix
    ld de, ec_path
    ld bc, 12
    ldir
    pop hl
    ld b, 8
ec_name:
    ld a, (hl)
    or a
    jr z, ec_suffix
    cp '.'
    jr z, ec_dot
    call ec_check
    jr c, ec_bad_name
    ld (de), a
    inc de
    inc hl
    djnz ec_name
    ld a, (hl)
    or a
    jr z, ec_suffix
    cp '.'
    jr nz, ec_bad_name
ec_dot:
    ; The review browser erases by full 8.3 name (.STJ or .PGN): keep up to
    ; three validated extension characters instead of appending .STJ.
    ld a, b
    cp 8
    jr z, ec_bad_name           ; no base name before the dot
    ld a, '.'
    ld (de), a
    inc de
    inc hl
    ld b, 3
ec_extc:
    ld a, (hl)
    or a
    jr z, ec_term
    call ec_check
    jr c, ec_bad_name
    ld (de), a
    inc de
    inc hl
    djnz ec_extc
    ld a, (hl)
    or a
    jr nz, ec_bad_name
ec_term:
    ld (de), a
    jr ec_unlink
ec_suffix:
    ld hl, ec_ext
    ld bc, 5
    ldir
ec_unlink:
    ld hl, ec_path
    call _esx_funlink
    ld hl, (_esx_result)
    ld a, h
    or l
    ld a, 2
    jr z, ec_error
    xor a
    ld (OVL_CONTEXT + 4), a
    ld hl, 1
    ret
ec_bad_name:
    ld a, 1
ec_error:
    ld (OVL_CONTEXT + 4), a
    ld hl, 0
    ret
; A = name character: a-z upper-cased with carry clear, or carry set when it
; is not a FAT 8.3 short-name character. Keeps HL, DE and B.
ec_check:
    cp 0x21
    ret c
    push hl
    push bc
    ld hl, ec_bad
    ld bc, 17
    cpir
    pop bc
    pop hl
    scf
    ret z
    cp 'z'+1
    ret nc
    cp 'a'
    jr c, ec_check_ok
    sub 32
ec_check_ok:
    or a
    ret
; Printable bytes FAT forbids in short names: "*+,./:;<=>?[\]| and DEL.
ec_bad: defb 0x22, 0x2a, 0x2b, 0x2c, 0x2e, 0x2f, 0x3a, 0x3b, 0x3c, 0x3d
    defb 0x3e, 0x3f, 0x5b, 0x5c, 0x5d, 0x7c, 0x7f
ec_ext: defm ".STJ"
    defb 0
ec_path: defs 25
