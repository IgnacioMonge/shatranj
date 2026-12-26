; Private storage entries hosted in PGN_TEXT's spare cold space. esxDOS:
; SHATSWAP.ID ("SWP1" + original basename) owns SHATSWAP.TMP/BAK. Intent is
; verified before staging; no unmarked existing private file is touched.
; XFS uses the existing codec's atomic replacement at the original name.
SECTION code_user
INCLUDE "asm/app/overlay_layout.inc"
RECOVERY_CTX EQU OVL_CONTEXT
RECOVERY_CTX_BUF EQU OVL_CONTEXT + 2
RECOVERY_CTX_RESULT EQU OVL_CONTEXT + 4
IFDEF NETCHESSZX_NEXT_BANKING
RCV_SCRATCH EQU ow_io
ELSE
RCV_SCRATCH EQU OVL_SCRATCH
ENDIF
PUBLIC _overwrite_prepare_ovl, _overwrite_publish_ovl, _overwrite_repair_ovl
EXTERN _esx_fopen, _esx_fclose, _esx_funlink, _esx_frename
EXTERN _esx_handle, _esx_buf, _esx_result
IFNDEF NETCHESSZX_SPECTRANEXT
EXTERN _esx_fcreate_new, _esx_fwrite, _esx_fread, _esx_fsync, _esx_count
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _spxn_rom_error
OW_MISSING EQU 2
OW_PREFIX EQU 5
ELSE
OW_MISSING EQU 5
OW_PREFIX EQU 12
ENDIF
OW_OLD EQU RCV_SCRATCH
OW_BACK EQU OW_OLD + 25
OW_NEW EQU OW_BACK + 25
OW_SWAP EQU OW_NEW + 25
OW_ID EQU OW_SWAP + 25
OW_MARK EQU OW_ID + 25
OW_EXT EQU OW_PREFIX + 9

_overwrite_prepare_ovl:
    call ow_paths
    jp nz, ow_bad_name
    ld hl, OW_OLD
    call ow_probe
    jp nz, ow_error
IFDEF NETCHESSZX_SPECTRANEXT
    xor a
ELSE
    ld hl, OW_ID
    call ow_probe
    cp 1
    jp nz, ow_error
    ld hl, OW_BACK
    call ow_probe
    cp 1
    jp nz, ow_error
    ld hl, OW_SWAP
    call ow_probe
    cp 1
    jp nz, ow_error
    call ow_intent_create
    or a
ENDIF
    jp ow_result

_overwrite_repair_ovl:
IFDEF NETCHESSZX_SPECTRANEXT
    xor a
ELSE
    call ow_id_path
    call ow_intent_read
    cp 1
    jp z, ow_success            ; absent intent
    cp 4
    jp z, ow_success            ; foreign/invalid intent never owns any file
    cp 3
    jr z, ow_drop_id            ; torn create: the ID alone, before TMP/BAK
    or a
    jp nz, ow_error
    call ow_repair
    jp nz, ow_error
    ld hl, OW_SWAP
    call ow_remove
    jp nz, ow_error
ow_drop_id:
    ld hl, OW_ID
    call ow_unlink
ENDIF
    jp ow_result

_overwrite_publish_ovl:
IFNDEF NETCHESSZX_SPECTRANEXT
    call ow_id_path
    call ow_intent_read
    or a
    jp nz, ow_error
    call ow_intent_name_check
    jp nz, ow_error
ENDIF
    call ow_paths
    jp nz, ow_bad_name
    ld hl, (RECOVERY_CTX_BUF)
    ld de, OW_NEW
    call ow_path
    jp nz, ow_bad_name
    xor a
    ld (ow_stamp), a
    ; A regressed/unknown clock or metadata collision keeps the old basename.
    ; Favourites survive every publication boundary.
    ld hl, OW_NEW + OW_PREFIX + 2
    ld de, OW_OLD + OW_PREFIX + 2
    ld b, 6
ow_known_clock:
    ld a, (de)
    cp (hl)
    jr c, ow_clock
    jr nz, ow_commit
    inc hl
    inc de
    djnz ow_known_clock
    jr ow_commit
ow_clock:
    ld hl, OW_NEW
    call ow_probe
    cp 1
    jr nz, ow_commit_check
    ld hl, OW_NEW
    call ow_marker
    cp 1
    jr nz, ow_commit_check
    ld hl, OW_OLD
    call ow_marker
    cp 1
    jr nz, ow_commit_check
    ld (ow_stamp), a
ow_commit_check:
IFNDEF NETCHESSZX_SPECTRANEXT
    ; XFS already replaced the original: an uncertain probe keeps its name.
    cp 2
    jr z, ow_error
ENDIF
ow_commit:
IFNDEF NETCHESSZX_SPECTRANEXT
    ld hl, OW_OLD
    ld de, OW_BACK
    call ow_rename
    jr nz, ow_publish_failed
    ld hl, OW_SWAP
    ld de, OW_OLD
    call ow_rename
    jr z, ow_committed
    ld hl, OW_BACK
    ld de, OW_OLD
    call ow_rename               ; failed rollback leaves the validated intent
    jr nz, ow_error
ow_publish_failed:
    call _overwrite_repair_ovl
    jr ow_error
ow_committed:
    ld hl, OW_BACK
    call ow_unlink
    ; A cleanup failure is recoverable while original.STJ still exists.
    jr nz, ow_success
    ld hl, OW_ID
    call ow_unlink
    jr nz, ow_success
ENDIF
    ld a, (ow_stamp)
    or a
    jr z, ow_success
    ld hl, OW_OLD
    ld de, OW_NEW
    call ow_rename               ; clock refresh failure keeps the committed save
ow_success:
    xor a
ow_result:
    jr nz, ow_error
    ld hl, 1
    ld (RECOVERY_CTX_RESULT), a
    ret
ow_bad_name:
    ld a, 1
    jr ow_fail
ow_error:
    ld a, 3
ow_fail:
    ld (RECOVERY_CTX_RESULT), a
    ld hl, 0
    ret

; Paths live in RECOVERY's existing I/O scratch, above ROM on Next.
ow_paths:
    ld hl, (RECOVERY_CTX)
    ld de, OW_OLD
IFDEF NETCHESSZX_SPECTRANEXT
    jr ow_path
ELSE
    call ow_path
    ret nz
    ld hl, ow_back_name
    ld de, OW_BACK
    call ow_fixed
    ld hl, ow_swap
    ld de, OW_SWAP
    call ow_fixed
ow_id_path:
    ld hl, ow_id_name
    ld de, OW_ID
ow_fixed:
    call ow_prefix
ENDIF
ow_copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, ow_copy
    ret
ow_path:
    ld a, (hl)
    inc hl
    ld c, (hl)
    dec hl
    cp 'C'
    jr nz, ow_network
    ld a, c
    cp 'A'
    jr z, ow_slot_ok
    jr ow_slot_one
ow_network:
    cp '0'
    jr z, ow_slot_one
    cp '1'
    jr nz, ow_invalid
    ld a, c
    cp '0'
    jr nz, ow_invalid
    jr ow_slot_ok
ow_slot_one:
    ld a, c
    sub '1'
    cp 9
    jr nc, ow_invalid
ow_slot_ok:
    call ow_prefix
    ld b, 8
ow_name:
    ld a, (hl)
    sub '0'
    cp 10
    jr c, ow_name_ok
    add a, '0' - 'A'
    cp 26
    jr nc, ow_invalid
ow_name_ok:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    djnz ow_name
    ld a, (hl)
    or a
    ret nz
    ld hl, ow_ext
    jr ow_copy
ow_invalid:
    or 1
    ret
ow_prefix:
    push hl
    ld hl, ow_dir
    ld bc, OW_PREFIX
    ldir
    pop hl
    ret

; A = 0 existing, 1 absent, 2 uncertain; close failures are never absence.
ow_probe:
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jr z, ow_probe_absent
    call ow_close
    ret z
    ld a, 2
    ret
ow_probe_absent:
IFDEF NETCHESSZX_SPECTRANEXT
    call _spxn_rom_error
ENDIF
    ld a, l
    cp OW_MISSING
    ld a, 1
    ret z
    inc a
    ret
ow_marker:
    push hl
    ld bc, OW_EXT + 2
    add hl, bc
    ld (hl), 'F'
    ex (sp), hl
    call ow_probe
    pop hl
    ld (hl), 'J'
    ret
IFNDEF NETCHESSZX_SPECTRANEXT
ow_remove:
    push hl
    call ow_probe
    pop hl
    cp 1
    jr z, ow_removed
    or a
    ret nz
ow_unlink:
    call _esx_funlink
    ld hl, (_esx_result)
    ld a, l
    dec a
    ret
ow_removed:
    xor a
    ret
ENDIF
ow_rename:
    ld (_esx_buf), de
    call _esx_frename
    ld hl, (_esx_result)
    ld a, l
    dec a
    ret
IFNDEF NETCHESSZX_SPECTRANEXT
ow_repair:
    ld hl, OW_BACK
    call ow_probe
    cp 1
    jr z, ow_removed
    or a
    ret nz
    ld hl, OW_OLD
    call ow_probe
    cp 1
    jr z, ow_restore
    or a
    ret nz
    ld hl, OW_BACK
    jr ow_unlink
ow_restore:
    ld hl, OW_BACK
    ld de, OW_OLD
    jr ow_rename
ENDIF

ow_close:
    call _esx_fclose
    ld a, l
    or a
    ret

IFNDEF NETCHESSZX_SPECTRANEXT
; Read exact intent (SWP1, basename, CRC16) without mutating files. 0 valid, 1 absent, 2 I/O,
; 3 torn create (shorter than 14 B, a prefix of SWP1 or empty), 4 foreign/invalid.
; PREPARE creates the ID before TMP or BAK exist, so a torn ID owns nothing else.
ow_intent_read:
    ld hl, OW_ID
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jr nz, ow_intent_open
    ld a, l
    cp 5
    ld a, 1
    ret z
    inc a
    ret
ow_intent_open:
    ld hl, OW_MARK
    ld (_esx_buf), hl
    ld hl, 15
    ld (_esx_count), hl
    call _esx_fread
    jp c, ow_intent_io_close
    ld hl, (_esx_result)
    ld a, h
    or a
    jr nz, ow_intent_foreign_close
    ld a, l
    cp 15
    jr nc, ow_intent_foreign_close
    ld (ow_mark_len), a
    ; A short read is partial only after a separate read proves EOF.
    ld hl, OW_MARK + 15
    ld (_esx_buf), hl
    ld hl, 1
    ld (_esx_count), hl
    call _esx_fread
    jr c, ow_intent_io_close
    ld hl, (_esx_result)
    ld a, h
    or l
    jr nz, ow_intent_io_close
    call ow_close
    jr nz, ow_intent_io
    ; Compare min(length, 4) magic bytes: an empty file matches.
    ld a, (ow_mark_len)
    ld b, 4
    cp b
    jr nc, ow_intent_magic_len
    ld b, a
ow_intent_magic_len:
    ld hl, ow_magic
    ld de, OW_MARK
    inc b
    jr ow_intent_magic_next
ow_intent_magic:
    ld a, (de)
    cp (hl)
    jr nz, ow_intent_foreign
    inc hl
    inc de
ow_intent_magic_next:
    djnz ow_intent_magic
    ld a, (ow_mark_len)
    cp 14
    ld a, 3                     ; shorter SWP1 prefix: our create was cut
    ret nz
    call ow_intent_crc
    ld de, (OW_MARK + 12)
    or a
    sbc hl, de
    jr nz, ow_intent_foreign
    xor a
    ld (OW_MARK + 12), a
    ld hl, OW_MARK + 4
    ld de, OW_OLD
    call ow_path
    jr nz, ow_intent_foreign
    ld hl, ow_back_name
    ld de, OW_BACK
    call ow_fixed
    ld hl, ow_swap
    ld de, OW_SWAP
    jp ow_fixed
ow_intent_foreign_close:
    call ow_close
    jr nz, ow_intent_io
ow_intent_foreign:
    ld a, 4
    ret
ow_intent_io_close:
    call ow_close
ow_intent_io:
    ld a, 2
    ret
ow_intent_create:
    ld hl, ow_magic
    ld de, OW_MARK
    ld bc, 4
    ldir
    ld hl, OW_OLD + OW_PREFIX
    ld bc, 8
    ldir
    ld hl, OW_ID
    call _esx_fcreate_new
    ld a, (_esx_handle)
    or a
    jr z, ow_intent_io
    ld hl, OW_MARK
    ld (_esx_buf), hl
    call ow_intent_crc
    ld (OW_MARK + 12), hl
    ld hl, 14
    ld (_esx_count), hl
    call _esx_fwrite
    jr c, ow_intent_create_failed_close
    ld hl, (_esx_result)
    ld de, 14
    or a
    sbc hl, de
    jr nz, ow_intent_create_failed_close
    call _esx_fsync
    jr c, ow_intent_create_failed_close
    call ow_close
    jr nz, ow_intent_create_failed
    call ow_intent_read
    or a
    jr nz, ow_intent_create_failed
    call ow_intent_name_check
    ret z
ow_intent_create_failed:
    ld hl, OW_ID
    call _esx_funlink            ; this invocation exclusively created the file
    ld a, 2
    or a
    ret
ow_intent_create_failed_close:
    call ow_close
    jr ow_intent_create_failed
ow_intent_name_check:
    ld hl, (RECOVERY_CTX)
    ld de, OW_MARK + 4
    ld b, 8
ow_intent_compare:
    ld a, (de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz ow_intent_compare
    xor a
    ret
ow_intent_crc:
    ld hl, 0xffff
    ld de, OW_MARK
    ld c, 12
ow_crc_byte:
    ld a, (de)
    inc de
    xor h
    ld h, a
    ld b, 8
ow_crc_bit:
    add hl, hl
    jr nc, ow_crc_next
    ld a, h
    xor 0x10
    ld h, a
    ld a, l
    xor 0x21
    ld l, a
ow_crc_next:
    djnz ow_crc_bit
    dec c
    jr nz, ow_crc_byte
    ret
ow_magic: defm "SWP1"
ow_mark_len: defb 0
ENDIF

ow_dir:
IFDEF NETCHESSZX_SPECTRANEXT
    defm "/CFG/"
ELSE
    defm "/SYS/CONFIG/"
ENDIF
ow_ext: defm ".STJ"
    defb 0
IFNDEF NETCHESSZX_SPECTRANEXT
ow_swap:
    defm "SHATSWAP.TMP"
    defb 0
ow_back_name: defm "SHATSWAP.BAK"
    defb 0
ow_id_name: defm "SHATSWAP.ID"
    defb 0
ENDIF
ow_stamp: defb 0
IFDEF NETCHESSZX_NEXT_BANKING
ow_io: defs 160
ENDIF
