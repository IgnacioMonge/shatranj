SECTION code_user
IFNDEF STUDY_NOTES_IO
IFDEF NETCHESSZX_CLASSIC_BOOT
IFNDEF NETCHESSZX_SPECTRANEXT
IFNDEF NETCHESSZX_NEXT_BANKING
PUBLIC _study_ram_capacity
PUBLIC _study_ram_transfer
PUBLIC _ram_read
PUBLIC _ram_store
EXTERN _spectrum_classic_128k
EXTERN ovl_review_ram_capacity
INCLUDE "asm/esxdos/classic_bank_layout.inc"
EXTERN ovl_bank_copy
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
EXTERN _study_ram_offset
EXTERN _study_ram_bytes
EXTERN _study_ram_len
EXTERN _study_ram_io

; Signed remaining prefix, with DE=offset; BC is the caller's byte count.
ram_remaining:
    ld de, (_study_ram_offset + 2)
    ld a, d
    or e
    jr nz, ram_unavailable
    ld de, (_study_ram_offset)
    ld hl, (_study_ram_bytes)
    ld a, h
    or d
    jp m, ram_unavailable
    sbc hl, de
    ret
ram_unavailable:
    ld hl, 0xffff
    ret

_ram_read:
    ld c, l
    ld b, 0
    call ram_remaining
    bit 7, h
    jr nz, ram_miss
    or a
    sbc hl, bc
    jr c, ram_miss
    push bc
    call ram_transfer
    pop bc
    ld a, l
    or a
    jr z, ram_disable
    ld (_esx_result), bc
    ret
ram_disable:
    ld hl, 0xffff
    ld (_study_ram_bytes), hl
ram_miss:
    ld l, 0
    ret

_ram_store:
    call ram_remaining
    bit 7, h
    ret nz
    ld a, (_study_ram_len)
    ld c, a
    ld b, 0
    ex de, hl
    add hl, bc
    push hl
    ld de, 14337
    sbc hl, de
    pop hl
    jr nc, ram_truncate
    push hl
    ld de, (_study_ram_offset)
    set 7, d
    call ram_transfer
    ld a, l
    or a
    pop de
    jr z, ram_disable
    ld hl, (_study_ram_bytes)
    sbc hl, de
    ret nc
    ex de, hl
    ld (_study_ram_bytes), hl
    ret
ram_truncate:
    ld hl, (_study_ram_offset)
    ld (_study_ram_bytes), hl
    ret

ram_transfer:
    ld hl, _study_ram_io
    ld (_esx_buf), hl
    ld (_esx_count), bc
    ex de, hl
    jp _study_ram_transfer

_study_ram_capacity:
    ld hl, 0
    ld a, (_spectrum_classic_128k)
    or a
    ret z
    ld hl, ovl_review_ram_capacity
    ret

; Fastcall request: bit 15 writes; low 15 bits are the bank-7 byte offset.
; Use only REVIEW's existing <=80-byte overlay buffer, never paged pointers.
_study_ram_transfer:
    ex de, hl
    call _study_ram_capacity
    ld a, h
    or l
    ret z
    ld a, d
    res 7, d
    push af
    push de
    ex de, hl
    ld bc, (_esx_count)
    ld a, b
    or a
    jr nz, study_ram_invalid
    ld a, c
    cp 81
    jr nc, study_ram_invalid
    add hl, bc
    ex de, hl
    sbc hl, de
    jr nc, study_ram_valid
study_ram_invalid:
    pop hl
    pop af
    ld l, 0
    ret
study_ram_valid:
    pop hl
    pop af
    ld de, classic_cache_base
    add hl, de
    ld de, (_esx_buf)
    rla
    jr nc, study_ram_read
    ex de, hl
study_ram_read:
    ld a, b
    or c
    jr z, study_ram_success
    ; REVIEW may enter under DI; flag-2 copying waits for a real frame IRQ.
    ei
    ld a, classic_cache_bank7
    call ovl_bank_copy
study_ram_success:
    ld l, 1
    ret
ENDIF
ENDIF
ENDIF

ENDIF

PUBLIC _study_seek32
PUBLIC _study_open_update
PUBLIC _study_read
EXTERN _esx_handle
EXTERN _esx_fread

IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _esx_fopen_update
EXTERN _spxn_regs
EXTERN _spxn_rom_error_clear
EXTERN _spxn_rom_ixcall
EXTERN _spxn_rom_error
DEFC _study_open_update = _esx_fopen_update

_study_seek32:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld (_spxn_regs + 5), de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld (_spxn_regs + 3), de
    ld a, (_esx_handle)
    dec a
    ld (_spxn_regs), a
    xor a
    ld (_spxn_regs + 1), a
    ld (_spxn_regs + 2), a
    call _spxn_rom_error_clear
    ld hl, 0x3ecf
    call _spxn_rom_ixcall
    ld a, l
    and 1
    xor 1
    ld l, a
    ret

_study_read:
    call _esx_fread
    call _spxn_rom_error
    ld a, l
    or a
    jr z, study_read_good
    cp 0x21
    jr z, study_read_good
    ld l, 0
    ret
ELSE
EXTERN esx_open_common
IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/next/extension_bank_layout.asm"
ENDIF
_study_open_update:
    ld b, 3
    jp esx_open_common

_study_seek32:
    push iy
    push ix
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    ld a, (_esx_handle)
    dec a
    ld ix, 0
    ld l, 0
IFDEF NETCHESSZX_NEXT_BANKING
    defb 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9f
IFDEF NETCHESSZX_NEXT_BANKING
    defb 0xed, 0x91, 0x51, next_extension_page
ENDIF
    ld l, 0
    jr c, study_seek_done
    inc l
study_seek_done:
    pop ix
    pop iy
    ret

; Consume READ carry entirely in ASM; no compiler glue crosses this seam.
_study_read:
    call _esx_fread
    ld l, 0
    ret c
ENDIF
study_read_good:
    ld l, 1
    ret
