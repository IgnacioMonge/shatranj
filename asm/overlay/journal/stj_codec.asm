; Shared STJ LOAD/SAVE codec (docs/save-format-stj2.md). LOAD reads STJ1 and
; STJ2; SAVE writes STJ2. Linked by the Classic JOURNAL overlay and by
; SAVELOAD entries 0/1 on Next and SpectraNext when STJ_SAVELOAD=1. The
; overlay context contract is the SAVELOAD one: ctx[0..1] = name, ctx[2..3] =
; snapshot buffer pointer, ctx[4] = result (5 = a newer STJ version). State
; contract and bit layout: asm/spectrum/journal.asm.

SECTION code_user

PUBLIC _stj_load_ovl
PUBLIC _stj_save_ovl
PUBLIC _stj_stage_ovl
; Private to overlays which link this codec (SAVELOAD reuses the path parser).
PUBLIC stj_build_path, stj_path
IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC stj_xfs_stage_path
ENDIF

INCLUDE "asm/app/overlay_layout.inc"
INCLUDE "asm/app/turn_stats_layout.inc"
stj_ctx EQU OVL_CONTEXT
IFDEF NETCHESSZX_NEXT_BANKING
; esxDOS runs RST 8 with MMU1 = ROM and DivMMC over 0x0000..0x3FFF, so file
; buffers must live above 0x3FFF: SAVELOAD's overlay-BSS journal buffer.
EXTERN ja_io_buf
stj_scratch EQU ja_io_buf
ELSE
stj_scratch EQU OVL_SCRATCH
ENDIF

; Bytes 0..75 mean the same in STJ1 and STJ2 and stay in scratch; STJ2's
; 32-byte INFO follows them in the file, written from the resident live block
; and read into the resident staging block (asm/spectrum/journal.asm).
STJ_HDR EQU stj_scratch
STJ_HDR_SIZE EQU 76
STJ_INFO_SIZE EQU 32
STJ2_HDR_SIZE EQU STJ_HDR_SIZE + STJ_INFO_SIZE
STJ_ERR_NEWER EQU 5
STJ_CHUNK EQU STJ_HDR + STJ_HDR_SIZE
; XFS also keeps two paths in scratch; esxDOS can use its whole tail.
IFDEF NETCHESSZX_SPECTRANEXT
STJ_CHUNK_SIZE EQU 32
ELSE
STJ_CHUNK_SIZE EQU 84
ENDIF
ASSERT (STJ_CHUNK_SIZE & 1) = 0
ASSERT STJ_HDR_SIZE + STJ_CHUNK_SIZE <= 160
IFDEF NETCHESSZX_SPECTRANEXT
STJ_PATH_SIZE EQU 18
stj_path EQU STJ_CHUNK + STJ_CHUNK_SIZE
stj_xfs_path_arg EQU stj_path + STJ_PATH_SIZE
ASSERT stj_xfs_path_arg + STJ_PATH_SIZE <= stj_scratch + 160
; spxn_rom_error() code of a failed OPEN.
STJ_XFS_ENOENT EQU 2
ENDIF
CTX_BUF EQU stj_ctx + 2
CTX_RESULT EQU stj_ctx + 4

EXTERN _esx_fopen
EXTERN _esx_fcreate
IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _esx_fopen_update
EXTERN _esx_fopen_write_trunc
EXTERN _esx_commit
EXTERN _esx_frename
EXTERN _esx_fseek_end
EXTERN _spxn_xfs_fseek
EXTERN _spxn_regs
EXTERN _stj_spxn_adopt_new
ELSE
EXTERN _esx_fcreate_new
EXTERN _esx_fsync
EXTERN _esx_fseek_set
ENDIF
EXTERN _esx_fread
EXTERN _esx_fwrite
EXTERN _esx_fclose
EXTERN _esx_funlink
EXTERN _esx_mkdir
EXTERN _esx_handle
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _spxn_rom_error
ENDIF
EXTERN _spectrum_journal_fd
EXTERN _spectrum_journal_pend
EXTERN _spectrum_game_stats
EXTERN _spectrum_stj_info
EXTERN _spectrum_stj_info_load
EXTERN _spectrum_net_background_drain


; LOAD accepts only a complete STJ1 or STJ2 file: exactly 76 (STJ1) or 108
; (STJ2) + 2 * record_count bytes, valid magic/version/flags/size/reserved,
; header CRC (STJ2: over INFO too) and matching body CRC. The whole file is
; validated before any resident or card state changes, so a rejected file
; leaves snapshot, fd, pend, TMP and SHATJRNL.NEW untouched and stages no
; INFO (the staging block's data bytes are scratch until its byte 32 is set).
; After validation it copies the snapshot to the caller, stages STJ2's INFO
; for the apply (byte 32 = 32; STJ1 clears it), stages the body in SHATJRNL.NEW
; and leaves pend unarmed (bit 7 clear). Body words with bit 15 other than
; UNDO_ONE (STJ2 notes, reserved controls) are carried, not interpreted.
_stj_load_ovl:
IFDEF NETCHESSZX_SPECTRANEXT
    jp stj_xfs_load
ELSE
    xor a
    ld (stj_tmp_fd), a
    call stj_build_path
    jp nz, stj_fail_name
    call stj_open_fd_path
    jp z, stj_fail_open
    call stj_drain
    call stj_file_check
    jp nz, stj_fail_data_close
    ld a, (_spectrum_journal_pend)
    or a
    jp p, stj_load_armed_ok
    and 0x41
    jp nz, stj_fail_load_io     ; armed NEW/partial must be settled via SAVELOAD first
stj_load_armed_ok:
    ld a, (STJ_HDR + 5)
    and 1
    xor 1
    rrca
    rrca
    ld c, a                     ; 0x40 unless HISTORY_COMPLETE
    ld hl, STJ_HDR + 16
    call stj_load_snap
    ld a, (stj_info_n)          ; 32: the validated INFO is staged
    ld (_spectrum_stj_info_load + STJ_INFO_SIZE), a
    add a, STJ_HDR_SIZE
    ld l, a
    ld h, 0
    call stj_seek_fd            ; the body follows the header and INFO
    jr nz, stj_load_body_lost
    ld hl, (STJ_HDR + 8)
    ld a, (stj_note_words)
    ld e, a
    ld d, 0
    or a
    sbc hl, de                  ; drop trailing torn note before continuing
    ld a, h
    or l
    jr z, stj_load_close
    push hl
    ld hl, stj_new
    call stj_create_tmp_fd
    pop hl
    jr z, stj_load_body_lost
    add hl, hl
    call stj_copy_hl
    jr nz, stj_load_body_lost
    call stj_close_tmp
    ld a, l
    or a
    jr nz, stj_load_body_lost
    ld hl, _spectrum_journal_pend
    inc (hl)                    ; BODY
    jr stj_load_close
stj_load_body_lost:             ; second-pass copy failed: snapshot still loads,
    call stj_close_tmp          ; the continuation is explicitly partial
    ld hl, stj_new
    call _esx_funlink
    ld a, 0x40
    ld (_spectrum_journal_pend), a
stj_load_close:
    call stj_close_file
    xor a
    jp stj_ok

; HL = 60-byte snapshot, C = staged pend. An armed switch with NEW or a
; partial restore (0x81/0xC0/0xC1) was already settled by saveload.c before
; entering LOAD; an armed ply-0 switch (0x80) only closes any old live handle.
stj_load_snap:
    push bc
    ld de, (CTX_BUF)
    ld bc, 60
    ldir
    ld a, (_spectrum_journal_pend)
    or a
    jp p, stj_snap_stage
    and 0x40
    push af
    call stj_close_live
    pop af
    ld (_spectrum_journal_fd), a
    jr nz, stj_snap_stage
    ld hl, _spectrum_game_stats
    ld b, TURN_STATS_SIZE + GAME_STATS_SLOT_SIZE
stj_zero_stats:
    ld (hl), a
    inc hl
    djnz stj_zero_stats
stj_snap_stage:
    pop bc
    ld a, c
    ld (_spectrum_journal_pend), a
    ret
stj_open_fd_path:
    ld hl, stj_path
stj_open_fd:
    call _esx_fopen
    ld a, (_esx_handle)
    ld (stj_fd), a
    or a
    ret
stj_create_path:
    ld hl, stj_path
    call _esx_fcreate_new
    ld a, (_esx_handle)
    or a
    ret
stj_create_tmp_fd:
    call _esx_fcreate
    ld a, (_esx_handle)
    ld (stj_tmp_fd), a
    or a
    ret
stj_seek_fd_zero:
    ld hl, 0
stj_seek_fd:
    ld a, (stj_fd)
    ld (_esx_handle), a
stj_seek_hl:
    call _esx_fseek_set
    ld a, l
    or a
    ret
stj_close_file:
    ld hl, stj_fd
    jr stj_close_hl
stj_close_tmp:
    ld hl, stj_tmp_fd
stj_close_hl:
    ld a, (hl)
    or a
    jr nz, stj_close_go
    ld l, a
    ret
stj_close_go:
    ld (_esx_handle), a
    ld (hl), 0
    jp _esx_fclose
ENDIF

; SAVE reads the history named by pend (armed) or fd and leaves the live handle
; at EOF. If an error also prevents that cleanup, disable append rather than
; leave the handle positioned to overwrite the unread tail.
; Overwrite first computes the new clock name with the ordinary SAVE encoder.
; ctx[0..1] is the two-digit slot, ctx[5..6] a caller-owned nine-byte basename.
; The private staged file remains invisible until RECOVERY publishes it.
_stj_stage_ovl:
    ld a, 1
    call stj_build_path
IFDEF NETCHESSZX_SPECTRANEXT
    jp nz, stj_xfs_fail_name
ELSE
    jp nz, stj_fail_name
ENDIF
    ld hl, stj_path + stj_dir_len
    ld de, (stj_ctx + 5)
    ld bc, 8
    ldir
    xor a
    ld (de), a
IFDEF NETCHESSZX_SPECTRANEXT
    jp stj_xfs_ok               ; XFS replaces the original directly, below API
ELSE
    ld hl, stj_swap_name
    ld (stj_ctx), hl
    jr _stj_save_ovl
stj_swap_name:
    defm "SHATSWAP.TMP"
    defb 0
ENDIF

_stj_save_ovl:
IFDEF NETCHESSZX_SPECTRANEXT
    jp stj_xfs_save
ELSE
    xor a
    ld (stj_tmp_fd), a
    ld (stj_live), a
    ld (stj_src), a
    ld (stj_odd), a
    inc a
    call stj_build_path
    jp nz, stj_fail_name
    call stj_create_path
    jr nz, stj_save_opened
    call stj_open_fd_path
    jr z, stj_save_mkdir
    ld bc, 1
    call stj_io_read_any
    push af
    call stj_close_file
    pop af
    jp c, stj_fail_open
    ld hl, (_esx_result)
    ld a, h
    or l
    jp nz, stj_fail_open
    ld hl, stj_path
    call _esx_funlink
    jr stj_save_retry
stj_save_mkdir:
    ld (stj_path + stj_dir_len - 1), a
    ld hl, stj_path
    call _esx_mkdir
    ld a, '/'
    ld (stj_path + stj_dir_len - 1), a
stj_save_retry:
    call stj_create_path
    jp z, stj_fail_open
stj_save_opened:
    ld (stj_fd), a
    call stj_drain
    ld hl, 0
    ld (stj_left), hl
    dec hl
    ld (stj_jcrc), hl
    ld a, (_spectrum_journal_pend)
    or a
    jp p, stj_save_fd
    ld c, a
    and 0x40
    ld (stj_flags), a
    ld hl, stj_new
    bit 0, c
    jr nz, stj_save_named
    jr stj_save_hdr
stj_save_fd:
    ld a, (_spectrum_journal_fd)
    ld c, a
    and 0x40
    ld (stj_flags), a
    ld a, c
    and 0x3f
    jr z, stj_save_hdr
    cp 0x3f
    jr nz, stj_save_live        ; disabled: reread the surviving prefix
    ld hl, stj_tmp
    ld a, (stj_path + stj_dir_len)
    cp 'C'
    jr nz, stj_save_named
    ld hl, stj_cpu_tmp
    jr stj_save_named
stj_save_live:
    ld (stj_live), a
    ld (stj_src), a
    ld (_esx_handle), a
    call _esx_fsync
    jp c, stj_fail_io
    ld hl, 0
    call stj_seek_hl
    jp nz, stj_fail_io
    jr stj_save_hdr
stj_save_named:
    call _esx_fopen
    ld a, (_esx_handle)
    ld (stj_tmp_fd), a
    ld (stj_src), a
    or a
    jr nz, stj_save_hdr
    ld a, 0x40                  ; body unreadable: empty, partial
    ld (stj_flags), a
stj_save_hdr:
    ld hl, 0
    ld (stj_n), hl
    call stj_put_header         ; placeholder, rewritten below
    jp nz, stj_fail_io
    ld a, (stj_src)
    or a
    jr z, stj_save_patch
stj_save_loop:
    ld a, (stj_src)
    ld (_esx_handle), a
    ld hl, STJ_CHUNK
    ld bc, STJ_CHUNK_SIZE
    ld a, (stj_odd)
    or a
    jr z, stj_save_read
    inc hl
    dec c
stj_save_read:
    call stj_io_read_any_hl
    jp c, stj_fail_io
    ld a, (_esx_result)
    or a
    jr z, stj_save_eof
    ld hl, stj_odd
    add a, (hl)
    ld c, a
    and 1
    ld (hl), a
    res 0, c
    call stj_save_put
    jp nz, stj_fail_io
    ld a, (stj_odd)
    or a
    jr z, stj_save_loop
    ld hl, STJ_CHUNK
    add hl, bc
    ld a, (hl)
    ld (STJ_CHUNK), a
    jr stj_save_loop
stj_save_eof:
    ld a, (stj_odd)
    or a
    jr z, stj_save_patch
    ld hl, stj_flags
    set 6, (hl)                 ; torn record at true EOF: drop it
stj_save_patch:
    ld hl, (stj_left)
    srl h
    rr l
    ld (stj_n), hl
    call stj_seek_fd_zero
    jr nz, stj_fail_io
    call stj_put_header
    jr nz, stj_fail_io
    call stj_close_tmp
    call stj_close_file
    ld a, l
    or a
    jr nz, stj_fail_io_closed
    call stj_open_fd_path
    jr z, stj_fail_io_closed
    call stj_file_check
    jr nz, stj_fail_io
    call stj_close_file
    ld a, l
    or a
    jr nz, stj_fail_io_closed
stj_ok:
    ld (CTX_RESULT), a
    ld hl, 1
    ret

; C = even byte count in STJ_CHUNK. Z on success, BC = C preserved.
stj_save_put:
    ld b, 0
    ld a, c
    or a
    ret z
    ld hl, (stj_left)
    add hl, bc
    ld (stj_left), hl
    push bc
    ld de, STJ_CHUNK
    ld hl, (stj_jcrc)
    call stj_crc
    ld (stj_jcrc), hl
    pop bc
    ld a, (stj_fd)
    ld (_esx_handle), a
    ld hl, STJ_CHUNK
    jp stj_io_write

stj_put_header:
    call stj_fill_header
    ld a, (stj_fd)
    ld (_esx_handle), a
    jp stj_write_header

stj_fail_io:
    call stj_close_file
stj_fail_io_closed:
    call stj_close_tmp
    call stj_live_eof
    ld hl, stj_path
    call _esx_funlink
    ld a, 3
    jr stj_err
stj_fail_load_io:
    call stj_close_file
    ld a, 3
    jr stj_err
stj_fail_data_close:
    call stj_close_file
    ld a, (CTX_RESULT)
    add a, STJ_ERR_NEWER        ; 0xff -> 4 (data), 0 -> 5 (newer)
    jr stj_err
stj_fail_open:
    ld a, 2
    jr stj_err
stj_fail_name:
    ld a, 1
stj_err:
    ld (CTX_RESULT), a
    ld hl, 0
    ret
ENDIF

stj_drain:
    ld iy, 0x5c3a
    jp _spectrum_net_background_drain

IFDEF NETCHESSZX_SPECTRANEXT

; SpectraNext XFS exposes one compatibility handle. Keep format validation
; shared, but reopen each source/destination block instead of switching fd.
; ROM calls page their module over Page B, so no path argument may point into
; this overlay. Copy constants to the fixed low-RAM scratch tail first; the
; generated target path already lives there.
stj_stage_save_tmp:
    ld hl, stj_save_tmp
stj_xfs_stage_path:
    ld de, stj_xfs_path_arg
    push de
stj_xfs_stage_path_loop:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, stj_xfs_stage_path_loop
    pop hl
    ret

; Validate the currently open XFS file without closing it. XFS exposes the
; 32-bit size separately, so reject files beyond the v1 16-bit exact length.
stj_xfs_file_check:
    call _esx_fseek_end
    ld a, l
    or a
    jr nz, stj_xfs_check_bad
    ld hl, (_spxn_regs + 3)
    ld a, h
    or l
    jr nz, stj_xfs_check_bad
    ld hl, (_spxn_regs + 5)
    ld (stj_file_size), hl
    ld de, STJ_HDR_SIZE
    or a
    sbc hl, de
    jr c, stj_xfs_check_bad
    ld hl, 0
    call _spxn_xfs_fseek
    ld a, l
    dec a
    or h
    jr nz, stj_xfs_check_bad
    call stj_read_header
    ret nz
    ld hl, (STJ_HDR + 8)
    add hl, hl
    jr c, stj_xfs_check_bad
    ld a, (stj_info_n)
    add a, STJ_HDR_SIZE
    ld e, a
    ld d, 0
    add hl, de
    jr c, stj_xfs_check_bad
    ld de, (stj_file_size)
    or a
    sbc hl, de
    ret nz
    ld hl, (STJ_HDR + 8)
    add hl, hl
    jp stj_body_check
stj_xfs_check_bad:
    or 1
    ret

stj_xfs_load:
    xor a
    call stj_build_path
    jp nz, stj_xfs_fail_name
    ld hl, stj_path
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jp z, stj_xfs_fail_open
    call stj_drain
    call stj_xfs_file_check
    jp nz, stj_xfs_fail_data_close
    call stj_xfs_close
    jp nz, stj_xfs_fail_data

    ld a, (STJ_HDR + 5)
    and 1
    xor 1
    rrca
    rrca
    ld (stj_flags), a           ; 0x40 unless HISTORY_COMPLETE
    ld hl, STJ_HDR + 16
    ld de, (CTX_BUF)
    ld bc, 60
    ldir
    ld hl, (STJ_HDR + 8)
    ld a, (stj_note_words)
    ld e, a
    ld d, 0
    or a
    sbc hl, de                  ; drop trailing torn note before continuing
    add hl, hl
    ld (stj_left), hl
    xor a
    ld (stj_odd), a
    call stj_xfs_settle_pending
    ld hl, stj_path
    ld (stj_src_path), hl
    ld hl, 0
    ld (stj_write_base), hl
    ld (stj_pos), hl
    ld a, (stj_info_n)          ; 32: the validated INFO is staged
    ld (_spectrum_stj_info_load + STJ_INFO_SIZE), a
    add a, STJ_HDR_SIZE
    ld l, a
    ld h, 0
    ld (stj_read_base), hl      ; the body follows the header and INFO
    ld hl, (stj_left)
    ld a, h
    or l
    jr z, stj_xfs_load_empty
    ld hl, stj_new
    ld (stj_dst_path), hl
    call stj_xfs_create_dst
    jr nz, stj_xfs_load_body_lost
stj_xfs_load_stage:
    call stj_xfs_take_left
    call stj_xfs_read_chunk
    jr nz, stj_xfs_load_body_lost
    ld a, (stj_chunk_n)
    ld b, a
    ld a, (stj_take)
    cp b
    jr nz, stj_xfs_load_body_lost
    call stj_xfs_write_chunk
    jr nz, stj_xfs_load_body_lost
    call stj_xfs_advance
    ld hl, (stj_left)
    ld a, h
    or l
    jr nz, stj_xfs_load_stage
    ld a, (stj_flags)
    or 1
    jr stj_xfs_load_set_pend
stj_xfs_load_empty:
    ld hl, stj_new
    call stj_xfs_stage_path
    call _esx_funlink
    ld a, (stj_flags)
stj_xfs_load_set_pend:
    ld (_spectrum_journal_pend), a
    jp stj_xfs_ok

stj_xfs_load_body_lost:
    ld hl, stj_new
    call stj_xfs_stage_path
    call _esx_funlink
    ld a, 0x40
    ld (_spectrum_journal_pend), a
    jp stj_xfs_ok

; Settle an older accepted LOAD before replacing SHATJRNL.NEW.
stj_xfs_settle_pending:
    ld a, (_spectrum_journal_pend)
    or a
    ret p
    ld c, a
    and 0x40
    ld (_spectrum_journal_fd), a
    bit 0, c
    jr nz, stj_xfs_settle_adopt
    or a
    ret nz
    ld hl, _spectrum_game_stats
    ld b, TURN_STATS_SIZE + GAME_STATS_SLOT_SIZE
stj_xfs_zero_stats:
    ld (hl), a
    inc hl
    djnz stj_xfs_zero_stats
    ret
stj_xfs_settle_adopt:
    call _stj_spxn_adopt_new
    ret z
    ld a, 0x40
    ld (_spectrum_journal_fd), a
    ret

stj_xfs_save:
    xor a
    inc a
    call stj_build_path
    jp nz, stj_xfs_fail_name
    call stj_drain
    ld hl, 0
    ld (stj_src_path), hl
    ld (stj_left), hl
    ld (stj_pos), hl
    dec hl
    ld (stj_jcrc), hl
    ld a, (_spectrum_journal_pend)
    or a
    jp p, stj_xfs_save_fd
    ld c, a
    and 0x40
    ld (stj_flags), a
    bit 0, c
    jr z, stj_xfs_save_target
    ld hl, stj_new
    ld (stj_src_path), hl
    jr stj_xfs_save_target
stj_xfs_save_fd:
    ld a, (_spectrum_journal_fd)
    ld c, a
    and 0x40
    ld (stj_flags), a
    ld a, c
    and 0x3f
    jr z, stj_xfs_save_target
    ld hl, stj_tmp
    ld a, (stj_path + stj_dir_len)
    cp 'C'
    jr nz, stj_xfs_source
    ld hl, stj_cpu_tmp
stj_xfs_source:
    ld (stj_src_path), hl
stj_xfs_save_target:
    ld hl, stj_mkdir
    call stj_xfs_stage_path
    call _esx_mkdir
    call stj_stage_save_tmp
    call _esx_funlink
    ld hl, (_esx_result)
    ld a, h
    or l
    jr nz, stj_xfs_save_create
    ; A failed UNLINK leaves the caller's page-A number, not an errno: only
    ; OPEN tells an absent temp from a committed leftover.
    call stj_stage_save_tmp
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jr nz, stj_xfs_save_leftover
    call _spxn_rom_error
    ld a, l
    cp STJ_XFS_ENOENT
    jr z, stj_xfs_save_create
    jp stj_xfs_fail_open
stj_xfs_save_leftover:
    ; A committed leftover (cut before RENAME) can be neither unlinked nor
    ; re-created with O_CREAT: rewrite it with O_WRONLY|O_TRUNC, skip the
    ; second commit (bit 7) and RENAME it over the target. Opening it closes
    ; the probe's handle.
    ld hl, stj_flags
    set 7, (hl)
    call stj_stage_save_tmp
    call _esx_fopen_write_trunc
    jr stj_xfs_save_opened
stj_xfs_save_create:
    call stj_stage_save_tmp
    call _esx_fcreate
stj_xfs_save_opened:
    ld a, (_esx_handle)
    or a
    jp z, stj_xfs_fail_open
    ld hl, 0
    ld (stj_n), hl
    call stj_fill_header
    call stj_write_header
    jp nz, stj_xfs_save_fail_close
    call stj_xfs_close
    jp nz, stj_xfs_save_fail
    ld hl, (stj_src_path)
    ld a, h
    or l
    jp z, stj_xfs_save_patch
    ld hl, 0
    ld (stj_read_base), hl
    ld (stj_pos), hl
    ld hl, stj_save_tmp
    ld (stj_dst_path), hl
    ld hl, STJ2_HDR_SIZE
    ld (stj_write_base), hl
    xor a
    ld (stj_odd), a
stj_xfs_save_loop:
    ld a, (stj_odd)
    ld c, a
    ld a, STJ_CHUNK_SIZE
    sub c
    ld (stj_take), a
    call stj_xfs_read_chunk
    jr z, stj_xfs_save_got
    jp nc, stj_xfs_save_fail
    ld hl, (stj_pos)
    ld a, h
    or l
    jp nz, stj_xfs_save_fail
    ld hl, stj_flags
    set 6, (hl)
    jr stj_xfs_save_patch
stj_xfs_save_got:
    ld a, (stj_chunk_n)
    or a
    jr z, stj_xfs_save_eof
    call stj_xfs_advance_pos
    jp c, stj_xfs_save_fail     ; 64 KiB source: the 16-bit position wrapped
    ld hl, stj_odd
    ld a, (stj_chunk_n)
    add a, (hl)
    ld c, a
    and 1
    ld (hl), a
    res 0, c
    call stj_xfs_save_put_c
    jp nz, stj_xfs_save_fail
    ld a, (stj_odd)
    or a
    jr z, stj_xfs_save_loop
    ld hl, STJ_CHUNK
    add hl, bc
    ld a, (hl)
    ld (STJ_CHUNK), a
    jr stj_xfs_save_loop
stj_xfs_save_eof:
    ld a, (stj_odd)
    or a
    jr z, stj_xfs_save_patch
    ld hl, stj_flags
    set 6, (hl)                 ; torn record at true EOF: drop it
stj_xfs_save_patch:
    ld hl, (stj_left)
    srl h
    rr l
    ld (stj_n), hl
    call stj_fill_header
    call stj_stage_save_tmp
    call _esx_fopen_update
    ld a, (_esx_handle)
    or a
    jr z, stj_xfs_save_fail
    ld hl, 0
    call _spxn_xfs_fseek
    ld a, l
    dec a
    or h
    jr nz, stj_xfs_save_fail_close
    call stj_write_header
    jr nz, stj_xfs_save_fail_close
    call stj_xfs_close
    jr nz, stj_xfs_save_fail
    call stj_stage_save_tmp
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jr z, stj_xfs_save_fail
    call stj_xfs_file_check
    jr nz, stj_xfs_save_fail_close
    call stj_xfs_close
    jr nz, stj_xfs_save_fail
    ld a, (stj_flags)
    rlca                        ; bit 7: the temp is already in flash
    jr c, stj_xfs_save_rename
    call stj_stage_save_tmp
    call _esx_commit
    ld hl, (_esx_result)
    ld a, h
    or l
    jr z, stj_xfs_save_fail
stj_xfs_save_rename:
    ld hl, stj_path
    ld (_esx_buf), hl
    call stj_stage_save_tmp
    call _esx_frename
    ld hl, (_esx_result)
    ld a, h
    or l
    jr nz, stj_xfs_ok
stj_xfs_save_fail:
    ; UNLINK of a committed temp fails and leaves it for the retry path.
    call stj_stage_save_tmp
    call _esx_funlink
    ld a, 3
    jr stj_xfs_err
stj_xfs_save_fail_close:
    call _esx_fclose
    jr stj_xfs_save_fail

stj_xfs_fail_data_close:
    call _esx_fclose
stj_xfs_fail_data:
    ld a, (CTX_RESULT)
    add a, STJ_ERR_NEWER        ; 0xff -> 4 (data), 0 -> 5 (newer)
    jr stj_xfs_err
stj_xfs_fail_open:
    ld a, 2
    jr stj_xfs_err
stj_xfs_fail_name:
    ld a, 1
stj_xfs_err:
    ld (CTX_RESULT), a
    ld hl, 0
    ret
stj_xfs_ok:
    xor a
    ld (CTX_RESULT), a
    ld hl, 1
    ret

; Create an empty destination, closing it before another path is opened.
stj_xfs_create_dst:
    ld hl, stj_mkdir
    call stj_xfs_stage_path
    call _esx_mkdir
    ld hl, (stj_dst_path)
    call stj_xfs_stage_path
    call _esx_fcreate
    ld a, (_esx_handle)
    or a
    jp z, stj_xfs_io_bad
    jp stj_xfs_close

; Select min(left, 32) for the exact LOAD staging loop.
stj_xfs_take_left:
    ld hl, (stj_left)
    ld a, h
    or a
    ld a, STJ_CHUNK_SIZE
    jr nz, stj_xfs_take_store
    ld a, l
    cp STJ_CHUNK_SIZE + 1
    jr c, stj_xfs_take_store
    ld a, STJ_CHUNK_SIZE
stj_xfs_take_store:
    ld (stj_take), a
    ret

; Read up to stj_take bytes from src_path at read_base + pos across short
; reads on the same open handle until full or true 0-byte EOF.
stj_xfs_read_chunk:
    ld hl, (stj_src_path)
    call stj_xfs_stage_path
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    jp z, stj_xfs_io_bad
    ld hl, (stj_pos)
    ld de, (stj_read_base)
    add hl, de
    call _spxn_xfs_fseek
    ld a, l
    dec a
    or h
    jp nz, stj_xfs_io_bad_close
    ld a, (stj_take)
    ld c, a
    ld b, 0
    ld a, (stj_odd)
    ld e, a
    ld d, 0
    ld hl, STJ_CHUNK
    add hl, de
stj_xrc_lp:
    push hl
    push bc
    call stj_io_read_any_hl
    pop bc
    pop hl
    jr c, stj_xfs_io_bad_close
    ld de, (_esx_result)
    ld a, d
    or e
    jr z, stj_xrc_done
    ld a, d
    or a
    jr nz, stj_xfs_io_bad_close
    ld a, c
    sub e
    jr c, stj_xfs_io_bad_close
    add hl, de
    ld c, a
    jr nz, stj_xrc_lp
stj_xrc_done:
    ld a, (stj_take)
    sub c
    ld (stj_chunk_n), a
    jp stj_xfs_close

; Write stj_chunk_n bytes to dst_path at write_base + pos.
stj_xfs_write_chunk:
    ld hl, (stj_dst_path)
    call stj_xfs_stage_path
    call _esx_fopen_update
    ld a, (_esx_handle)
    or a
    jr z, stj_xfs_io_bad
    ld hl, (stj_pos)
    ld de, (stj_write_base)
    add hl, de
    call _spxn_xfs_fseek
    ld a, l
    dec a
    or h
    jr nz, stj_xfs_io_bad_close
    ld hl, STJ_CHUNK
    ld a, (stj_chunk_n)
    ld c, a
    ld b, 0
    call stj_io_write
    jr nz, stj_xfs_io_bad_close
    jp stj_xfs_close

stj_xfs_advance_pos:
    ld a, (stj_chunk_n)
    ld c, a
    ld b, 0
    ld hl, (stj_pos)
    add hl, bc
    ld (stj_pos), hl
    ret
stj_xfs_advance:
    call stj_xfs_advance_pos
    ld hl, (stj_left)
    or a
    sbc hl, bc
    ld (stj_left), hl
    ret

stj_xfs_io_bad_close:
    call _esx_fclose
    or 1
    ret
stj_xfs_io_bad:
    or 1
    scf
    ret
stj_xfs_close:
    call _esx_fclose
    ld a, l
    or a
    ret

; Write C even bytes from STJ_CHUNK at stj_write_base + stj_left, updating
; stj_jcrc and stj_left while preserving stj_pos. Z on success.
stj_xfs_save_put_c:
    ld b, 0
    ld a, c
    or a
    ret z
    ld (stj_chunk_n), a
    push bc
    ld de, STJ_CHUNK
    ld hl, (stj_jcrc)
    call stj_crc
    ld (stj_jcrc), hl
    ld hl, (stj_pos)
    push hl
    ld hl, (stj_left)
    ld (stj_pos), hl
    call stj_xfs_write_chunk
    pop hl
    ld (stj_pos), hl
    pop bc
    ret nz
    ld hl, (stj_left)
    add hl, bc
    ld (stj_left), hl
    xor a
    ret

ENDIF

IFNDEF NETCHESSZX_SPECTRANEXT
stj_close_live:
    ld a, (_spectrum_journal_fd)
    and 0x3f
    ret z
    cp 0x3f
    ret z
    ld (_esx_handle), a
    jp _esx_fclose

; The live handle is shared with append: park it at EOF again after a read.
stj_live_eof:
    ld a, (stj_live)
    or a
    ret z
    ld (_esx_handle), a
stj_eof_lp:
    ld bc, STJ_CHUNK_SIZE
    call stj_io_read_any
    jr c, stj_eof_lost
    ld a, (_esx_result)
    or a
    jr nz, stj_eof_lp
    ret
stj_eof_lost:
    call _esx_fclose
    ld a, 0x7f
    ld (_spectrum_journal_fd), a
    ret

; Copy HL bytes stj_fd -> stj_tmp_fd after full validation. Z on success.
stj_copy_hl:
    ld (stj_left), hl
stj_copy_loop:
    ld hl, (stj_left)
    ld a, h
    or l
    ret z
    call stj_read_next_chunk
    ret nz
    call stj_write_tmp_c
    ret nz
    jr stj_copy_loop

stj_write_tmp_c:
    ld b, 0
    ld a, (stj_tmp_fd)
    ld (_esx_handle), a
    ld hl, STJ_CHUNK
    jr stj_io_write
ENDIF

; HL = (stj_left) > 0. Clamps to STJ_CHUNK_SIZE, records stj_chunk_n, updates
; stj_left, reads into STJ_CHUNK, and returns Z on full read with C = chunk_n.
stj_read_next_chunk:
    ld c, STJ_CHUNK_SIZE
    ld a, h
    or a
    jr nz, stj_rnc_take
    ld a, l
    cp STJ_CHUNK_SIZE + 1
    jr nc, stj_rnc_take
    ld c, a
stj_rnc_take:
    ld a, c
    ld (stj_chunk_n), a
    ld b, 0
    or a
    sbc hl, bc
    ld (stj_left), hl
IFNDEF NETCHESSZX_SPECTRANEXT
    ld a, (stj_fd)
    ld (_esx_handle), a
ENDIF
    ld hl, STJ_CHUNK
    jr stj_io_read

stj_io_write:
    push bc
    ld (_esx_buf), hl
    ld (_esx_count), bc
    call _esx_fwrite
    pop bc
    ld hl, (_esx_result)
    or a
    sbc hl, bc
    ret

; Read exactly BC bytes (BC < 256) into HL across short reads, preserving BC.
; Z on success.
ASSERT STJ_HDR_SIZE < 256 && STJ_INFO_SIZE < 256 && STJ_CHUNK_SIZE < 256
stj_io_read:
    push bc
stj_io_read_lp:
    ld a, c
    or a
    jr z, stj_io_read_ok
    push hl
    push bc
    ld (_esx_buf), hl
    ld (_esx_count), bc
    call _esx_fread
    pop bc
    pop hl
    jr c, stj_io_read_err
    ld de, (_esx_result)
    ld a, d
    or e
    jr z, stj_io_read_err
    add hl, de
    ld a, c
    sub e
    ld c, a
    jr stj_io_read_lp
stj_io_read_ok:
    pop bc
    ret
stj_io_read_err:
    pop bc
    or 1
    ret

; Reads into STJ_CHUNK (or HL for stj_io_read_any_hl); BC = byte count.
stj_io_read_any:
    ld hl, STJ_CHUNK
stj_io_read_any_hl:
    ld (_esx_buf), hl
    ld (_esx_count), bc
IFDEF NETCHESSZX_SPECTRANEXT
    ; Physical XFS READ at end of file carries with EOF ($21) and 0 bytes:
    ; the esxDOS 0-byte read every caller treats as end of file.
    call _esx_fread
    call _spxn_rom_error
    ld a, l
    or a
    ret z
    cp 0x21
    ret z
    scf
    ret
ELSE
    jp _esx_fread
ENDIF

; CRC-16/CCITT-FALSE. HL = running CRC, DE = data, C = count (1..255).
stj_crc:
    ld b, c
    ld a, b
    or a
    ret z
stj_crc_byte:
    ld a, (de)
    inc de
    xor h
    ld h, a
    push bc
    ld b, 8
stj_crc_bit:
    add hl, hl
    jr nc, stj_crc_nox
    ld a, l
    xor 0x21
    ld l, a
    ld a, h
    xor 0x10
    ld h, a
stj_crc_nox:
    djnz stj_crc_bit
    pop bc
    djnz stj_crc_byte
    ret

; Bytes 0..75, then the live INFO, at the open handle's position. Z on
; success.
stj_write_header:
    ld hl, STJ_HDR
    ld bc, STJ_HDR_SIZE
    call stj_io_write
    ret nz
    ld hl, _spectrum_stj_info
    ld bc, STJ_INFO_SIZE
    jp stj_io_write

stj_fill_header:
    ld hl, stj_magic
    ld de, STJ_HDR
    ld bc, 8
    ldir
    ld a, (stj_flags)
    and 0x40
    jr nz, stj_fill_partial
    ld hl, STJ_HDR + 5
    inc (hl)                    ; HISTORY_COMPLETE
stj_fill_partial:
    ld hl, (stj_n)
    ld (STJ_HDR + 8), hl
    ld hl, (stj_jcrc)
    ld (STJ_HDR + 10), hl
    ld hl, 0
    ld (STJ_HDR + 12), hl
    ld (STJ_HDR + 14), hl
    ld hl, (CTX_BUF)
    ld de, STJ_HDR + 16
    ld bc, 60
    ldir
    ld a, STJ_INFO_SIZE
    ld (stj_info_n), a
    ld de, _spectrum_stj_info
    call stj_header_crc
    ld (STJ_HDR + 14), hl
    ret

; Z when bytes 0..75 name STJ1 (size 76) or STJ2 (size 108) with valid flags
; and reserved bytes; then BC = stj_info_n = the INFO bytes that follow (0 or
; 32). Any "STJ" version above 2 also zeroes the result, so the caller's data
; error (result + 5, entered as 0xff) reports 5.
stj_header_ok:
    ld hl, stj_magic
    ld de, STJ_HDR
    ld b, 3
stj_hok_lp:
    ld a, (de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz stj_hok_lp
    ld a, (STJ_HDR + 4)
    dec a                       ; 0 = STJ1, 1 = STJ2
    cp 2
    jr nc, stj_hok_other
    ld c, a
    add a, '1'
    ex de, hl                   ; HL = STJ_HDR + 3, the magic's digit
    cp (hl)
    ret nz
    ld a, c
    rrca
    rrca
    rrca                        ; 0 or STJ_INFO_SIZE
    ld c, a
    ld (stj_info_n), a
    add a, STJ_HDR_SIZE
    ld hl, STJ_HDR + 6
    cp (hl)
    ret nz
    inc hl
    ld a, (STJ_HDR + 5)
    and 0xfe                    ; flags: HISTORY_COMPLETE only
    or (hl)                     ; size high byte
    ld hl, (STJ_HDR + 12)
    or h
    or l                        ; reserved
    ret
stj_hok_other:
    inc a
    jr z, stj_hok_bad           ; version 0
    xor a                       ; newer: the data error becomes 5
    ld (CTX_RESULT), a
stj_hok_bad:
    or 1
    ret

; CRC-16 of bytes 0..75 (14..15 zero), then of stj_info_n INFO bytes at DE.
stj_header_crc:
    push de
    ld de, STJ_HDR
    ld hl, 0xffff
    ld c, STJ_HDR_SIZE
    call stj_crc
    pop de
    ld a, (stj_info_n)
    ld c, a
    jp stj_crc

IFNDEF NETCHESSZX_SPECTRANEXT
; Validate the complete file at its current position. Z on success.
stj_file_check:
    call stj_read_header
    ret nz
    ld hl, (STJ_HDR + 8)
    add hl, hl
    jp nc, stj_body_check
    or 1
    ret
ENDIF

; Reads bytes 0..75 and, for STJ2, INFO into _spectrum_stj_info_load's 32
; data bytes (only its byte 32 marks it staged, set by LOAD after the whole
; file validates); Z when the header and its CRC are valid. Clears bytes
; 14..15 as a side effect.
stj_read_header:
    ld hl, STJ_HDR
    ld bc, STJ_HDR_SIZE
    call stj_io_read
    ret nz
    call stj_header_ok
    ret nz
    ld a, c
    or a
    jr z, stj_rh_crc            ; STJ1: no INFO
    ld hl, _spectrum_stj_info_load
    call stj_io_read            ; BC = 32
    ret nz
stj_rh_crc:
    ld hl, (STJ_HDR + 14)
    push hl
    ld hl, 0
    ld (STJ_HDR + 14), hl
    ld de, _spectrum_stj_info_load
    call stj_header_crc
    pop de
    or a
    sbc hl, de
    ret

; HL = expected body byte count. Reads exactly that many bytes into the CRC,
; validates every MOVE promotion and UNDO_ONE, permits other controls only
; in STJ2 (notes and reserved words), then requires EOF. A short file, trailing byte,
; invalid record or CRC mismatch fails with Z clear. Reads only; stj_fd must be
; positioned at the body start.
stj_body_check:
    ld (stj_left), hl
    ld hl, 0xffff
    ld (stj_jcrc), hl
    inc hl                      ; HL = 0
    ld (stj_note_words), hl     ; clears stj_note_words and stj_note_left
stj_bc_loop:
    ld hl, (stj_left)
    ld a, h
    or l
    jp z, stj_bc_eof
    call stj_read_next_chunk
    ret nz                      ; short read: smaller than record_count
    ld hl, STJ_CHUNK            ; little-endian records: lo then hi
    ld a, c
    srl a
    ld b, a
stj_bc_record:
    ld e, (hl)                  ; E = lo
    inc hl
    ld a, (hl)                  ; A = hi
    inc hl
    ld d, a                     ; keep hi in D across note-state check
    ld a, (stj_note_left)
    or a
    ld a, d                     ; restore hi in A (LD preserves Z)
    jr z, stj_bc_normal
    ; Inside an open STJ2 note: consume valid text words; reject non-text.
    sub 0xa0
    cp 0x5f
    jr nc, stj_bc_bad_record
    ld a, e
    sub 0x20
    cp 0x5f
    jr nc, stj_bc_bad_record
    ex de, hl
    ld hl, stj_note_words
    inc (hl)
    inc hl
    dec (hl)
    jr nz, stj_bc_note_keep
    dec hl
    ld (hl), 0
stj_bc_note_keep:
    ex de, hl
    jr stj_bc_record_next
stj_bc_normal:
    bit 7, a
    jr nz, stj_bc_control
    and 0x70                    ; v1 promotion is 0..4
    cp 0x50
    jr nc, stj_bc_bad_record
    jr stj_bc_record_next
stj_bc_control:
    xor 0x80                   ; 0x80xx must be exactly UNDO_ONE
    jr nz, stj_bc_ctrl_other
    or e
    jr nz, stj_bc_bad_record
    jr stj_bc_record_next
stj_bc_ctrl_other:
    ld a, (stj_info_n)
    or a
    jr z, stj_bc_bad_record     ; STJ1 only knows UNDO_ONE
    ld a, d
    cp 0x81
    jr nz, stj_bc_record_next   ; STJ2 note text/reserved: carried
    ld a, e
    cp 33                       ; NETCHESSZX_JOURNAL_NOTE_MAX + 1
    jr nc, stj_bc_bad_record
    inc a
    srl a                       ; ceil(len / 2) text words
    jr z, stj_bc_record_next    ; 0-length note clears in 1 word
    ld d, a
    ld e, 1
    ld (stj_note_words), de     ; stj_note_words = 1, stj_note_left = A
stj_bc_record_next:
    djnz stj_bc_record
    ld de, STJ_CHUNK
    ld hl, (stj_jcrc)
    call stj_crc
    ld (stj_jcrc), hl
    jp stj_bc_loop
stj_bc_bad_record:
    or 1
    ret
stj_bc_eof:
    ld a, (stj_note_left)
    or a
    jr z, stj_bc_eof_read
    ld a, (STJ_HDR + 5)
    bit 0, a                    ; HISTORY_COMPLETE forbids open trailing note
    jr nz, stj_bc_bad_record
stj_bc_eof_read:
IFNDEF NETCHESSZX_SPECTRANEXT
    ld a, (stj_fd)
    ld (_esx_handle), a
ENDIF
    ld bc, 1
    call stj_io_read_any
    jr c, stj_bc_bad_record
    ld a, (_esx_result)
    or a
    ret nz                      ; trailing byte: larger than record_count
    ld hl, (stj_jcrc)
    ld de, (STJ_HDR + 10)
    or a
    sbc hl, de
    ret

; A = 0 load (8.3 name as given), 1 save (a two-digit slot gets the FAT
; stamp YMDHmm, the six characters RECOVERY's CAPTURE leaves after the
; snapshot in the caller's buffer).
stj_build_path:
    ld (stj_chunk_n), a
    ld hl, stj_dir
    ld de, stj_path
    ld bc, stj_dir_len
    ldir
    ld hl, (stj_ctx)
    ld a, (hl)
    or a
    jp z, stj_path_bad
    ld a, (stj_chunk_n)
    or a
    jr z, stj_cp8
    ld a, (hl)
    cp 'C'                      ; C1..C9, CA: the ten CPU slots
    jr z, stj_slot_length       ; only FILEUI writes two-character names
    sub '0'
    cp 10
    jr nc, stj_cp8
    inc hl
    ld a, (hl)
    dec hl
    sub '0'
    cp 10
    jr nc, stj_cp8
stj_slot_length:
    inc hl
    inc hl
    ld a, (hl)
    dec hl
    dec hl
    or a
    jr nz, stj_cp8
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    ld a, (hl)
    ld (de), a
    inc de
    ld hl, (CTX_BUF)
    ld bc, 60
    add hl, bc
    ld c, 6
    ldir
    ld a, (stj_path + stj_dir_len)
    cp 'C'
    jr nz, stj_suf
    ; Reject an empty or incomplete history before staging an overwrite.
    ld a, (_spectrum_journal_fd)
    and 0x40
    ret nz
    ld a, (_spectrum_journal_pend)
    or a
    ret nz
    ld (_spectrum_stj_info + 20), a  ; no network link
    jr stj_suf
stj_cp8:
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (stj_chunk_n)
    or a
    jp z, stj_xfs_try_pgn
stj_xfs_cp8_std:
ENDIF
    ld b, 8
stj_cpname:
    ld a, (hl)
    or a
    jr z, stj_suf
    cp '.'
    jr z, stj_cpext
    call stj_name_char
    jr c, stj_path_bad
    ld (de), a
    inc hl
    inc de
    djnz stj_cpname
    ld a, (hl)
    or a
    jr z, stj_suf
    cp '.'
    jr nz, stj_path_bad
stj_cpext:
    ; The review browser passes full 8.3 names (.STJ or .PGN): keep up to
    ; three validated extension characters instead of appending .STJ.
    ld a, b
    cp 8
    jr z, stj_path_bad          ; no base name before the dot
    ld a, '.'
    ld (de), a
    inc hl
    inc de
    ld b, 3
stj_cpext_c:
    ld a, (hl)
    or a
    jr z, stj_cpext_end
    call stj_name_char
    jr c, stj_path_bad
    ld (de), a
    inc hl
    inc de
    djnz stj_cpext_c
    ld a, (hl)
    or a
    jr nz, stj_path_bad
stj_cpext_end:
    ld (de), a                  ; A = 0: Z flag reports success
    ret
stj_path_bad:
    or 1
    ret
stj_suf:
    ld hl, stj_ext
stj_cpsuf:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, stj_cpsuf
    xor a
    ret

IFDEF NETCHESSZX_SPECTRANEXT
; Accept 1..8 safe XFS base bytes + case-insensitive .pgn when loading/erasing.
stj_xfs_try_pgn:
    push hl
    ld c, 0
stj_xfs_pgn_len:
    ld a, (hl)
    or a
    jr z, stj_xfs_pgn_gotlen
    inc hl
    inc c
    ld a, c
    cp 13
    jr c, stj_xfs_pgn_len
stj_xfs_pgn_fallback:
    pop hl
    jp stj_xfs_cp8_std
stj_xfs_pgn_gotlen:
    ld a, c
    cp 5
    jr c, stj_xfs_pgn_fallback
    dec hl
    dec hl
    dec hl
    dec hl
    ld a, (hl)
    cp '.'
    jr nz, stj_xfs_pgn_fallback
    inc hl
    ld a, (hl)
    or 0x20
    cp 'p'
    jr nz, stj_xfs_pgn_fallback
    inc hl
    ld a, (hl)
    or 0x20
    cp 'g'
    jr nz, stj_xfs_pgn_fallback
    inc hl
    ld a, (hl)
    or 0x20
    cp 'n'
    jr nz, stj_xfs_pgn_fallback
    pop hl
    ld a, c
    sub 4
    ld b, a
    ld c, 0
stj_xfs_pgn_base:
    ld a, (hl)
    cp 0x20
    jr c, stj_path_bad
    cp 0x7f
    jr z, stj_path_bad
    cp '/'
    jr z, stj_path_bad
    cp 0x5c                     ; '\\'
    jr z, stj_path_bad
    cp ':'
    jr z, stj_path_bad
    cp '.'
    jr nz, stj_xfs_pgn_keep
    ld a, c
    cp '.'
    jr z, stj_path_bad
    ld a, '.'
stj_xfs_pgn_keep:
    ld c, a
    ld (de), a
    inc hl
    inc de
    djnz stj_xfs_pgn_base
    ld a, c
    cp '.'
    jr z, stj_path_bad
    ld bc, 5
    ldir
    xor a
    ret
ENDIF

; A = name character: carry clear (a-z upper-cased, except on SpectraNext,
; which keeps the XFS name), or carry set when it is not a FAT 8.3
; short-name character. Keeps HL, DE and B.
stj_name_char:
    cp 0x21
    ret c
    push hl
    push bc
    ld hl, stj_name_bad
    ld bc, 17
    cpir
    pop bc
    pop hl
    scf
    ret z
IFNDEF NETCHESSZX_SPECTRANEXT
    cp 'a'
    jr c, stj_name_ok
    cp 'z' + 1
    jr nc, stj_name_ok
    sub 32
stj_name_ok:
ENDIF
    or a
    ret
; Printable bytes FAT forbids in short names: "*+,./:;<=>?[\]| and DEL.
stj_name_bad:
    defb 0x22, 0x2a, 0x2b, 0x2c, 0x2e, 0x2f, 0x3a, 0x3b, 0x3c, 0x3d
    defb 0x3e, 0x3f, 0x5b, 0x5c, 0x5d, 0x7c, 0x7f

stj_magic:                      ; the STJ2 header SAVE writes
    defm "STJ2"
    defb 2, 0, STJ2_HDR_SIZE, 0

stj_ext:
    defm ".STJ"
    defb 0
IFDEF NETCHESSZX_SPECTRANEXT
stj_dir:
    defm "/CFG/"
    defb 0
stj_dir_end:
stj_mkdir:
    defm "/CFG"
    defb 0
stj_mkdir_end:
stj_cpu_tmp:
    defm "/CFG/SHATJRNL.CPU"
    defb 0
stj_tmp:
    defm "/CFG/SHATJRNL.TMP"
    defb 0
stj_tmp_end:
stj_new:
    defm "/CFG/SHATJRNL.NEW"
    defb 0
stj_new_end:
stj_save_tmp:
    defm "/CFG/SHATSAVE.TMP"
    defb 0
stj_save_tmp_end:
ASSERT stj_dir_end - stj_dir <= STJ_PATH_SIZE
ASSERT stj_mkdir_end - stj_mkdir <= STJ_PATH_SIZE
ASSERT stj_tmp_end - stj_tmp <= STJ_PATH_SIZE
ASSERT stj_new_end - stj_new <= STJ_PATH_SIZE
ASSERT stj_save_tmp_end - stj_save_tmp <= STJ_PATH_SIZE
stj_dir_len EQU stj_dir_end - stj_dir - 1
ELSE
stj_dir_len EQU 12              ; "/SYS/CONFIG/", stj_tmp's prefix
stj_dir:
stj_tmp:
    defm "/SYS/CONFIG/SHATJRNL.TMP"
    defb 0
stj_cpu_tmp:
    defm "/SYS/CONFIG/SHATJRNL.CPU"
    defb 0
stj_new:
    defm "/SYS/CONFIG/SHATJRNL.NEW"
    defb 0
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
stj_src_path:
    defw 0
stj_dst_path:
    defw 0
stj_read_base:
    defw 0
stj_write_base:
    defw 0
stj_pos:
    defw 0
stj_file_size:
    defw 0
stj_take:
    defb 0
ELSE
stj_path:
    defs 26
stj_fd:
    defb 0
stj_tmp_fd:
    defb 0
stj_src:
    defb 0
stj_live:
    defb 0
ENDIF
stj_flags:
    defb 0
stj_n:
    defw 0
stj_jcrc:
    defw 0
stj_left:
    defw 0
stj_chunk_n:
    defb 0
stj_info_n:                     ; INFO bytes of the header in hand (0/32)
    defb 0
stj_odd:
    defb 0
stj_note_words:                 ; adjacent pair cleared/loaded as 16-bit word
    defb 0
stj_note_left:
    defb 0
