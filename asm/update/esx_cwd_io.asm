; CWD (*) esxDOS I/O wrappers, fast UART burst reader, and platform helpers.
; Always targets current launch drive/directory ('*', NOT '$'), preserves
; IX and IY across every call and RST 8, and switches Next MMU1 to ROM around
; RST 8. Callers must keep all path strings and buffers at >= 0x4000.

SECTION code_user

PUBLIC _upd_esx_open_ro
PUBLIC _upd_esx_close
PUBLIC _upd_esx_unlink
PUBLIC _upd_poll_break
IFNDEF UPD_NEXT_FETCH
PUBLIC _upd_esx_read
PUBLIC _upd_wait_any_key
IFNDEF UPD_NEXT_VERIFY
PUBLIC _upd_auto_is_off
PUBLIC _upd_set_boot_state
PUBLIC _upd_confirm_yn
EXTERN upd_boot_state
EXTERN _spectrum_input_poll_event
EXTERN _spectrum_input_flush_until_release
EXTERN _spectrum_net_runtime_wait_frame_plain
ENDIF
ENDIF
IFNDEF UPD_NEXT_VERIFY
PUBLIC _upd_esx_create
ENDIF
EXTERN _spectrum_info_line
EXTERN _spectrum_gui_notify_persistent
IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_VERIFY
PUBLIC _upd_esx_write
PUBLIC _upd_ui_begin
EXTERN _spectrum_info_clear_tail
EXTERN _spectrum_render_ikkle_at
ENDIF
PUBLIC _upd_progress_begin
PUBLIC _upd_progress_add
IFNDEF UPD_NEXT_FETCH
PUBLIC _upd_progress_done_eq_total
PUBLIC _upd_esx_rename
PUBLIC _upd_esx_last_err
PUBLIC _upd_io_step
PUBLIC _upd_platform_reboot
IFNDEF NETCHESSZX_NEXT_BANKING
PUBLIC _upd_stage_new
PUBLIC _upd_cleanup_new_files
PUBLIC _upd_classic_swap_files
ENDIF
ENDIF
IFNDEF UPD_NEXT_VERIFY
PUBLIC _upd_uart_read_buf
EXTERN _uart_ring
EXTERN _uart_ring_head
EXTERN _uart_ring_tail
ENDIF
ENDIF

IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/next/extension_bank_layout.asm"
IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_VERIFY
EXTERN _net_uart_rx_error
ENDIF
ENDIF
IFDEF UPD_NEXT_FETCH
EXTERN uart_set_baud
EXTERN uart_baud_115200
PUBLIC _upd_next_uart_flow_is_on
PUBLIC _upd_next_uart_set_baud
ENDIF
ELSE
IFNDEF UPD_CHECK_ONLY
EXTERN _spectrum_classic_128k
ENDIF
ENDIF

UPD_ESX_DRIVE EQU '*'

; int16_t upd_esx_open_ro(const char *path) __z88dk_fastcall
_upd_esx_open_ro:
    ld b, 0x01                          ; FA_READ
    jr upd_esx_open_common

IFNDEF UPD_NEXT_VERIFY
; int16_t upd_esx_create(const char *path) __z88dk_fastcall
_upd_esx_create:
    ld b, 0x0E                          ; FA_WRITE | FA_CREATE_AL
ENDIF
upd_esx_open_common:
    push iy
    push ix
    push hl
    pop ix
    ld a, UPD_ESX_DRIVE
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9A                           ; F_OPEN
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    jr c, upd_esx_err_hl
    ld l, a
    ld h, 0
    pop ix
    pop iy
    ret

; uint8_t upd_esx_close(uint16_t handle) __z88dk_fastcall
_upd_esx_close:
    push iy
    push ix
    ld a, l
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9B                           ; F_CLOSE
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    ld hl, 0
    jr c, uec_err
    inc l
    jr uec_done
uec_err:
IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_FETCH
    ld (_upd_esx_last_err), a
ENDIF
ENDIF
uec_done:
    pop ix
    pop iy
    ret

; int16_t upd_esx_read(uint16_t handle, void *buf, uint16_t len) __z88dk_callee
IFNDEF UPD_NEXT_FETCH
_upd_esx_read:
    pop hl                              ; ret
    pop de                              ; E = handle
    pop bc                              ; BC = buf
    ex (sp), hl                         ; HL = len, (sp) = ret
    push iy
    push ix
    push bc
    pop ix                              ; IX = buf
    ld b, h
    ld c, l                             ; BC = len
    push ix
    pop hl                              ; HL = buf
    ld a, e
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9D                           ; F_READ
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    jr c, upd_esx_err_hl
    ld h, b
    ld l, c
    pop ix
    pop iy
    ret
ENDIF

upd_esx_err_hl:
IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_FETCH
    ld (_upd_esx_last_err), a
ENDIF
ENDIF
    ld hl, 0xffff
    pop ix
    pop iy
    ret

IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_VERIFY
; int16_t upd_esx_write(uint16_t handle, const void *buf, uint16_t len) __z88dk_callee
_upd_esx_write:
    pop hl                              ; ret
    pop de                              ; E = handle
    pop bc                              ; BC = buf
    ex (sp), hl                         ; HL = len, (sp) = ret
    push iy
    push ix
    push bc
    pop ix
    ld b, h
    ld c, l
    push ix
    pop hl
    ld a, e
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9E                           ; F_WRITE
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    jr c, upd_esx_err_hl
    ld h, b
    ld l, c
    pop ix
    pop iy
    ret
ENDIF
ENDIF

; uint8_t upd_esx_unlink(const char *path) __z88dk_fastcall
_upd_esx_unlink:
    push iy
    push ix
    push hl
    pop ix
    ld a, UPD_ESX_DRIVE
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0xAD                           ; F_UNLINK
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    sbc a, a
    inc a
    ld l, a
    ld h, 0
    pop ix
    pop iy
    ret

IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_FETCH
IFNDEF NETCHESSZX_NEXT_BANKING
; void upd_esx_tapein_close(void)
; Detaches virtual TAPEIN (M_TAPEIN B=1) before renaming SHATRANJ.tap.
_upd_esx_tapein_close:
    push iy
    push ix
    ld a, UPD_ESX_DRIVE
    ld b, 1
    rst 8
    defb 0x8B                           ; M_TAPEIN in_close
    pop ix
    pop iy
    ret

_upd_stage_new:
    DEFW upd_new_0, upd_new_1, upd_new_2
upd_new_0: DEFM "SHATNEW.TAP", 0
upd_new_1: DEFM "SHATNEW.OVL", 0
upd_new_2: DEFM "SHATNEW.DAT", 0
upd_old_0: DEFM "SHATOLD.TAP", 0
upd_old_1: DEFM "SHATOLD.OVL", 0
upd_old_2: DEFM "SHATOLD.DAT", 0

; void upd_cleanup_new_files(uint8_t count) __z88dk_fastcall (L = count)
_upd_cleanup_new_files:
    ld b, l
    ld hl, upd_new_0
upd_unlink_12:
    ld a, b
    or a
    ret z
uu12_loop:
    push bc
    push hl
    call _upd_esx_unlink
    pop hl
    ld bc, 12
    add hl, bc
    pop bc
    djnz uu12_loop
    ret

; Rename B files between m->files (stride 49, IX) and 12-byte table (HL).
; C bit 7: 0 = IX->HL (live->table), 1 = HL->IX (table->live).
; C & 0x0F: starting _upd_io_step (0 = rollback, leave _upd_io_step unchanged).
; Returns Z=0 ok, or Z=1 fail with A = completed count before failure.
upd_rename_loop:
    xor a
    inc b
    dec b
    jr nz, url_next
    or 1
    ret
url_next:
    push af
    push bc
    push hl
    ld a, c
    and 0x0f
    jr z, url_no_step
    ld (_upd_io_step), a
url_no_step:
    push ix
    pop de
    bit 7, c
    jr nz, url_call
    ex de, hl
url_call:
    call upd_esx_rename_hl_de
    pop hl
    pop bc
    jr z, url_fail
    pop af
    inc a
    ld de, 12
    add hl, de
    ld de, 49
    add ix, de
    ld d, a
    ld a, c
    and 0x0f
    jr z, url_step_ok
    inc c
url_step_ok:
    ld a, d
    djnz url_next
    or 1
    ret
url_fail:
    pop af
    cp a
    ret

; uint8_t upd_classic_swap_files(const shatranj_update_manifest_t *m) __z88dk_fastcall
_upd_classic_swap_files:
    push ix
    push iy
    ld de, 16
    add hl, de
    ld b, (hl)                          ; B = m->file_count
    inc hl                              ; HL = &m->files[0]
    push bc
    push hl
    call _upd_esx_tapein_close
    pop hl
    pop bc
    push bc
    push hl
    ld hl, upd_old_0
    call upd_unlink_12
    pop ix
    pop bc
    push bc
    push ix
    ld hl, upd_old_0
    ld c, 0x01                          ; live -> SHATOLD.*, step 1..n
    call upd_rename_loop
    jr z, ucs_fail1
    pop ix
    pop bc
    push bc
    push ix
    ld hl, upd_new_0
    ld c, 0x84                          ; SHATNEW.* -> live, step 4..n+3
    call upd_rename_loop
    jr z, ucs_fail2
    pop hl
    pop bc
    ld hl, upd_old_0
    call upd_unlink_12
    ld hl, 1
    pop iy
    pop ix
    ret
ucs_fail2:
    pop ix
    pop bc
    push bc
    push ix
    ld b, a
    ld hl, upd_new_0
    ld c, 0x00                          ; rollback live -> SHATNEW.*
    call upd_rename_loop
    pop ix
    pop bc
    push bc
    push ix
    ld a, b
ucs_fail1:
    pop ix
    pop bc
    push bc
    ld b, a
    ld hl, upd_old_0
    ld c, 0x80                          ; rollback SHATOLD.* -> live
    call upd_rename_loop
    pop bc
    ld hl, upd_new_0
    call upd_unlink_12
    ld hl, 0
    pop iy
    pop ix
    ret
ENDIF

; uint8_t upd_esx_rename(const char *old_path, const char *new_path) __z88dk_callee
_upd_esx_rename:
    pop bc                              ; ret
    pop hl                              ; old_path
    pop de                              ; new_path
    push bc                             ; restore ret
upd_esx_rename_hl_de:
    push iy
    push ix
    push hl
    pop ix                              ; IX = HL = old_path, DE = new_path
    ld a, UPD_ESX_DRIVE
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0xB0                           ; F_RENAME
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    ld hl, 0
    jr nc, uer_ok
    ld (_upd_esx_last_err), a
    xor a                               ; Z=1 fail, HL=0
    jr uer_done
uer_ok:
    inc l                               ; HL=1
    or 1                                ; Z=0 ok
uer_done:
    pop ix
    pop iy
    ret
ENDIF

IFNDEF UPD_NEXT_VERIFY
; uint8_t upd_uart_read_buf(uint8_t *dst, uint16_t len, uint16_t t0, uint16_t tout) __z88dk_callee
; Reads len body bytes directly from UART hardware FIFO after HTTP headers.
; Returns L = 0 ok, 1 error/timeout, 2 BREAK pressed. Preserves IX and IY.
_upd_uart_read_buf:
    pop bc                              ; ret
    pop de                              ; dst
    pop hl                              ; len
    exx
    pop de                              ; DE' = t0
    pop hl                              ; HL' = tout
    ld b, 0                             ; B' = 256-poll divider
    exx
    push bc                             ; [ret]
    ld a, h
    or l
    jr z, urb_ok

IFDEF NETCHESSZX_NEXT_BANKING
    ld a, (_net_uart_rx_error)
    or a
    jr nz, urb_err
ENDIF
    ld bc, _uart_ring                   ; B = high byte of 256-byte page-aligned _uart_ring
urb_ring_loop:
    ld a, (_uart_ring_head)
    ld c, a
    ld a, (_uart_ring_tail)
    cp c
    jr z, urb_hw_start
    ld a, c
    inc a
    ld (_uart_ring_head), a
    ld a, (bc)
    ld (de), a
    inc de
    dec hl
    ld a, h
    or l
    jr nz, urb_ring_loop
    jr urb_ok
urb_hw_start:
IFDEF NETCHESSZX_NEXT_BANKING
    ld bc, 0x153b                       ; UART_SELECT
    xor a                               ; ESP UART (without latching prescaler bits)
    out (c), a
    ld b, 0x13                          ; 0x133B UART_TX status
urb_next_loop:
    in a, (c)
    and 0x45                            ; framing | overflow | rx_ready
    jr z, urb_next_empty
    cp 2                                ; clean rx_ready (0x01) -> CF=1
    jr nc, urb_next_rx_err
    inc b                               ; 0x143B UART_RX
    in a, (c)
    dec b                               ; 0x133B UART_TX
    ld (de), a
    inc de
    dec hl
    ld a, h
    or l
    jr nz, urb_next_loop
    jr urb_ok

urb_next_rx_err:
    and 0x44
    push hl
    ld hl, _net_uart_rx_error
    or (hl)
    ld (hl), a
    pop hl
    jr urb_err

urb_next_empty:
    exx
    djnz urb_next_resume
    exx
    call urb_check_slow
    jr z, urb_next_loop
    ret
urb_next_resume:
    exx
    jr urb_next_loop
ELSE
    ld bc, 0xfc3b                       ; ZXUNO_ADDR
urb_classic_loop:
    ld a, 0xc7                          ; UART_STAT_REG
    out (c), a
    inc b                               ; 0xFD3B ZXUNO_REG
    in a, (c)
    add a, a                            ; RX ready -> CF
    jr nc, urb_classic_empty
    dec b
    ld a, 0xc6                          ; UART_DATA_REG
    out (c), a
    inc b
    in a, (c)
    dec b                               ; 0xFC3B ZXUNO_ADDR
    ld (de), a
    inc de
    dec hl
    ld a, h
    or l
    jr nz, urb_classic_loop
    jr urb_ok

urb_classic_empty:
    dec b                               ; restore BC = 0xFC3B
    exx
    djnz urb_classic_resume
    exx
    call urb_check_slow
    jr z, urb_classic_loop
    ret
urb_classic_resume:
    exx
    jr urb_classic_loop
ENDIF

urb_ok:
    ld l, 0
    ret
urb_err:
    ld l, 1
    ret

; Preserves BC, DE, HL on return with Z=1 (continue). On Z=0 returns L=1/2.
urb_check_slow:
    push bc
    push de
    push hl
    call _upd_poll_break
    ld a, l
    or a
    jr nz, urb_slow_cancel
    exx
    push hl                             ; tout
    push de                             ; t0
    exx
    ld hl, (0x5c78)                     ; FRAMES
    pop de                              ; t0
    or a
    sbc hl, de
    pop de                              ; tout
    or a
    sbc hl, de                          ; CF=1 while elapsed < tout
    pop hl
    pop de
    pop bc
    jr nc, urb_slow_timeout
    xor a                               ; Z=1 -> keep reading
    ret
urb_slow_cancel:
    pop hl
    pop de
    pop bc
    ld l, 2
    ret                                 ; A != 0 -> Z=0
urb_slow_timeout:
    ld l, 1
    or l                                ; A != 0 -> Z=0
    ret
ENDIF
ENDIF

IFNDEF UPD_NEXT_FETCH
IFNDEF UPD_NEXT_VERIFY
umr_no_upd_name:
    DEFM "SHATNOUP", 0

; void upd_set_boot_state(uint8_t state) __z88dk_fastcall
_upd_set_boot_state:
    ld a, l
    ld (upd_boot_state), a
    ret

; uint8_t upd_auto_is_off(void)
_upd_auto_is_off:
    ld hl, umr_no_upd_name
    call _upd_esx_open_ro
    bit 7, h
    jr nz, uaio_on
    call _upd_esx_close
    ld hl, 1
    ret
uaio_on:
    ld hl, 0
    ret

; uint8_t upd_confirm_yn(void)
; Prompts "UPDATE SHATRANJ? Y/N" on the bottom notice bar before starting install.
; Returns L = 1 on Y/y, L = 0 on N/n/BREAK (clearing the notice).
_upd_confirm_yn:
    ld hl, upd_str_confirm
    call _spectrum_gui_notify_persistent
    call _spectrum_input_flush_until_release
ucy_wait:
    call _spectrum_input_poll_event
    ld a, l
    or a
    jr nz, ucy_key
    call _spectrum_net_runtime_wait_frame_plain
    jr ucy_wait
ucy_key:
    cp 'y'
    jr z, ucy_yes
    cp 'Y'
    jr z, ucy_yes
    cp 'n'
    jr z, ucy_no
    cp 'N'
    jr z, ucy_no
    cp 0x8a                             ; BREAK
    jr nz, ucy_wait
ucy_no:
    ld hl, upd_str_empty
    call _spectrum_gui_notify_persistent
    ld hl, 0
    ret
ucy_yes:
    ld hl, 1
    ret

upd_str_confirm:
    DEFM "UPDATE SHATRANJ? Y/N", 0
upd_str_empty:
    DEFB 0
ENDIF
ENDIF

IFNDEF UPD_CHECK_ONLY
IFNDEF UPD_NEXT_VERIFY
upd_draw_hline:
    ld (hl), 0x0f
    ld b, 13
udh_pix:
    inc l
    ld (hl), 0xff
    djnz udh_pix
    ex de, hl
    ld b, 14
udh_attr:
    ld (hl), 0x07
    inc l
    djnz udh_attr
    ret

; void upd_ui_begin(void)
; Clears GAME SETUP (Rows 11..20) and draws UPDATE SHATRANJ on Row 11 + line on Row 12.
_upd_ui_begin:
    ld l, 5
    call _spectrum_info_clear_tail
    ld hl, upd_hdr_spec
    call _spectrum_render_ikkle_at
    ld hl, 0x4892                       ; Row 12 scanline 0, col 18 (108 px)
    ld de, 0x5992                       ; Row 12 cols 18..31 attrs = white
    call upd_draw_hline
    ld hl, upd_str_cancel
    jp _spectrum_gui_notify_persistent

upd_hdr_spec:
    DEFB 11, 37, 0x06
    DEFM "UPDATE SHATRANJ", 0
ENDIF

; void upd_progress_begin(const char *verb, const uint32_t *total) __z88dk_callee
_upd_progress_begin:
    pop bc                              ; ret
    pop de                              ; verb
    pop hl                              ; total_ptr
    push bc                             ; [ret]
    push de                             ; save verb
    ld de, upd_prog_total
    ld bc, 4
    ldir
    ld hl, upd_prog_done
    xor a
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    ld (upd_prog_pct), a
    ld hl, (0x5c78)
    ld (upd_prog_t0), hl
    ld (upd_prog_eta_f), hl
    ld hl, upd_str_cancel
    call _spectrum_gui_notify_persistent

    ; Initialize Row 15 half-char (108x4 px) yellow progress bar at cols 18..31.
    ld hl, upd_bar_init_tbl
    ld b, 7
ups_bar_init:
    push bc
    ld d, (hl)
    inc hl
    ld a, (hl)
    inc hl
    ld c, (hl)
    inc hl
    push hl
    ld h, d
    call upd_bar_fill14
    pop hl
    pop bc
    djnz ups_bar_init

    pop de                              ; DE = verb
    xor a                               ; pct = 0
    call upd_progress_draw
    jp upd_eta_dash

upd_bar_init_tbl:
    DEFB 0x48, 0x00, 0x00
    DEFB 0x49, 0x00, 0x00
    DEFB 0x4A, 0x0F, 0xFF
    DEFB 0x4D, 0x0F, 0xFF
    DEFB 0x4E, 0x00, 0x00
    DEFB 0x4F, 0x00, 0x00
    DEFB 0x59, 0x06, 0x06

upd_bar_fill14:
    ld l, 0xf2
    ld (hl), a
    ld b, 13
ubf_loop:
    inc l
    ld (hl), c
    djnz ubf_loop
    ret

upd_str_cancel:
    DEFB "BREAK TO CANCEL", 0

; void upd_progress_add(const char *verb, uint16_t delta) __z88dk_callee
_upd_progress_add:
    pop hl                              ; ret
    pop de                              ; verb
    pop bc                              ; delta (16-bit)
    push hl                             ; [ret]
    push de                             ; save verb
    ld hl, (upd_prog_done)
    add hl, bc
    ld (upd_prog_done), hl
    jr nc, upa_no_carry
    ld hl, (upd_prog_done + 2)
    inc hl
    ld (upd_prog_done + 2), hl
upa_no_carry:
    push ix
    ld hl, -8
    add hl, sp
    ld sp, hl
    push hl
    pop ix                              ; IX+0..3 = done32, IX+4..7 = tot32
    ld hl, upd_prog_done
    push ix
    pop de
    ld bc, 8
    ldir

    ld a, (ix + 4)
    or (ix + 5)
    or (ix + 6)
    or (ix + 7)
    jr z, ups_ret_100
ups_shift:
    ld a, (ix + 5)
    or (ix + 6)
    or (ix + 7)
    jr z, ups_shifted
    push ix
    pop hl
    ld de, 7
    add hl, de
    call ups_shr4
    call ups_shr4
    jr ups_shift
ups_shr4:
    ld b, 4
    or a
ups_shr4_l:
    rr (hl)
    dec hl
    djnz ups_shr4_l
    ret
ups_shifted:
    ld a, (ix + 1)
    or (ix + 2)
    or (ix + 3)
    jr nz, ups_ret_100
    ld a, (ix + 0)
    cp (ix + 4)
    jr nc, ups_ret_100
    ld l, a
    ld h, 0
    ld d, h
    ld e, l
    add hl, hl                          ; 2d
    add hl, hl                          ; 4d
    add hl, de                          ; 5d
    add hl, hl                          ; 10d
    add hl, hl                          ; 20d
    ld d, h
    ld e, l
    add hl, hl                          ; 40d
    add hl, hl                          ; 80d
    add hl, de                          ; 100d
    ld e, (ix + 4)
    ld d, 0
    xor a
ups_div:
    or a
    sbc hl, de
    jr c, ups_got_pct
    inc a
    cp 100
    jr nz, ups_div
ups_got_pct:
    push af                             ; save pct
    ld a, (ix + 4)                      ; total_s
    ld b, (ix + 0)                      ; B = done_s
    sub b
    ld c, a                             ; C = rem_s = total_s - done_s
    pop af                              ; A = pct
    jr ups_have_ratios
ups_ret_100:
    ld bc, 0x0100                       ; B = 1, C = 0 (rem_s = 0 -> 00m 00s)
    ld a, 100
ups_have_ratios:
    ld hl, 8
    add hl, sp
    ld sp, hl
    pop ix
    pop de                              ; DE = verb
    ld hl, upd_prog_pct
    cp (hl)
    jr nz, upa_draw_all
    ; pct unchanged: refresh Row 16 ETA at most once per second (50 frames)
    ld hl, (0x5c78)
    ld de, (upd_prog_eta_f)
    or a
    sbc hl, de
    ld de, 50
    or a
    sbc hl, de
    ret c
    jp upd_eta_draw
upa_draw_all:
    ld (hl), a
    push bc                             ; save B = done_s, C = rem_s
    call upd_progress_draw
    pop bc
    jp upd_eta_draw

; A = pct (0..100), DE = verb. Draws row 14 text and row 15 108x4px bar.
upd_progress_draw:
    ld b, a
    ld hl, -30
    add hl, sp
    ld sp, hl
    push hl
    push bc
    ld (hl), 0x0E
    inc hl
upd_cpy_verb:
    ld a, (de)
    or a
    jr z, upd_verb_done
    ld (hl), a
    inc de
    inc hl
    jr upd_cpy_verb
upd_verb_done:
    ld (hl), ' '
    inc hl
    ld a, b
    cp 100
    jr c, upd_lt100
    ld (hl), '1'
    inc hl
    ld (hl), '0'
    inc hl
    ld (hl), '0'
    inc hl
    jr upd_pct_end
upd_lt100:
    ld (hl), ' '
    inc hl
    ld e, 10
    call upd_div_e
    ld d, a
    ld a, c
    or a
    ld a, ' '
    jr z, upd_space_tens
    ld a, '0'
    add a, c
upd_space_tens:
    ld (hl), a
    inc hl
    ld a, '0'
    add a, d
    ld (hl), a
    inc hl
upd_pct_end:
    ld (hl), '%'
    inc hl
    ld (hl), 0
    pop bc                              ; B = pct
    pop hl                              ; msg ptr
    push bc
    call _spectrum_info_line
    pop bc                              ; B = pct
    ld hl, 30
    add hl, sp
    ld sp, hl

    ld a, b
    rrca
    rrca
    rrca
    rrca
    and 0x0f
    add a, b                            ; pct + (pct >> 4) = 0..106 interior px
    add a, 5                            ; k = 5..111 (4 blank gutter bits + 1 left cap + fill)
    ld b, a
    and 0x07
    ld hl, upd_bar_mask_tbl
    add a, l
    ld l, a
    jr nc, ubp_nc
    inc h
ubp_nc:
    ld d, (hl)                          ; partial byte mask
    ld a, b
    rrca
    rrca
    rrca
    and 0x1f
    ld e, a                             ; full byte count (0..13)
    ld hl, 0x4bf2                       ; Row 15 scanlines 3 & 4 (0x4BF2/0x4CF2)
    ld c, 0
ubp_loop:
    ld a, c
    cp e
    jr c, ubp_full
    jr z, ubp_part
    xor a
    jr ubp_caps
ubp_full:
    ld a, 0xff
    jr ubp_caps
ubp_part:
    ld a, d
ubp_caps:
    inc c
    dec c
    jr nz, ubp_not0
    and 0x0f                            ; col 18: clear gutter bits 7..4; bit 3 stays 1
ubp_not0:
    ld b, a
    ld a, c
    cp 13
    ld a, b
    jr nz, ubp_write
    or 0x01                             ; col 31: always keep right cap bit 0
ubp_write:
    ld (hl), a
    inc h
    ld (hl), a
    dec h
    inc l
    inc c
    ld a, c
    cp 14
    jr nz, ubp_loop
    ret

upd_div_e:
    ld c, 0
upd_div_e_l:
    cp e
    ret c
    sub e
    inc c
    jr upd_div_e_l

upd_bar_mask_tbl:
    DEFB 0x00, 0x80, 0xC0, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE

; Draw Row 16 "ETA: MMm SSs" (or "ETA: --m --s") below the Row 15 progress bar.
; Input: B = done_s (0..255), C = rem_s (0..255).
upd_eta_draw:
    ld hl, (0x5c78)
    ld (upd_prog_eta_f), hl
    ld de, (upd_prog_t0)
    or a
    sbc hl, de                          ; HL = elapsed_frames (0..65535)
    ld a, c
    or a
    jr z, upe_zero                      ; rem_s == 0 (100%) -> 00m 00s
    ld a, b
    or a
    jr z, upd_eta_dash                  ; done_s == 0 -> --m --s
    ld a, h
    or a
    jr nz, upe_calc                     ; elapsed >= 256 frames
    ld a, l
    cp 25
    jr c, upd_eta_dash                  ; elapsed < 0.5 s -> --m --s
upe_calc:
    ex de, hl                           ; DE = elapsed_frames
    push bc                             ; save B = done_s
    xor a
    ld hl, 0
    ld b, 8
upe_mul:
    add hl, hl
    rla
    rl c
    jr nc, upe_mul_nc
    add hl, de
    adc a, 0
upe_mul_nc:
    djnz upe_mul                        ; A:HL = elapsed_frames * rem_s (24-bit)
    pop de                              ; D = done_s
    ld e, a                             ; E:HL = 24-bit product
    call upd_div24_8                    ; E:HL = rem_frames
    ld d, 50                            ; 50 Hz -> rem_sec
    call upd_div24_8                    ; E:HL = rem_sec
    ld a, e
    or h
    or l
    jr nz, upe_chk_cap
    inc l                               ; round up to >= 1 s while rem_s > 0
upe_chk_cap:
    ld a, e
    or a
    jr nz, upe_clamp
    push hl
    ld de, 6000
    or a
    sbc hl, de
    pop hl
    jr c, upe_split                     ; < 6000 s (99m 59s max)
upe_clamp:
    ld hl, 5999
upe_split:
    ld de, 0x3c00                       ; D = 60, E = 0
    call upd_div24_8                    ; L = minutes (0..99), A = seconds (0..59)
    ld b, l
    ld c, a
    jr upe_format
upe_zero:
    ld bc, 0
upe_format:
    ld hl, upd_eta_buf + 6
    ld a, b
    push bc
    call upe_put_2d
    pop bc
    inc hl
    inc hl
    ld a, c
    call upe_put_2d
upe_draw:
    ld hl, upd_eta_buf
    jp _spectrum_info_line

upd_eta_dash:
    ld hl, upd_eta_buf + 6
    ld a, '-'
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    inc hl
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    jr upe_draw

; Append 2 zero-padded decimal digits for A (0..99) at (HL), advancing HL.
upe_put_2d:
    ld e, 10
    call upd_div_e                      ; C = tens, A = ones
    push af
    ld a, '0'
    add a, c
    ld (hl), a
    inc hl
    pop af
    add a, '0'
    ld (hl), a
    inc hl
    ret

; Unsigned 24-bit E:HL / 8-bit D (D > 0) -> E:HL quotient, A remainder.
upd_div24_8:
    xor a
    ld b, 24
ud24_loop:
    add hl, hl
    rl e
    rla
    jr c, ud24_sub
    cp d
    jr c, ud24_next
ud24_sub:
    sub d
    inc l
ud24_next:
    djnz ud24_loop
    ret

upd_eta_buf:
    DEFB 0x10, "ETA: --m --s", 0

IFNDEF UPD_NEXT_FETCH
; uint8_t upd_progress_done_eq_total(void) -> L = 1 iff upd_prog_done == upd_prog_total
_upd_progress_done_eq_total:
    ld hl, upd_prog_done
    ld de, upd_prog_total
    ld bc, 0x0400
updet_loop:
    ld a, (de)
    cp (hl)
    jr nz, updet_ret
    inc hl
    inc de
    djnz updet_loop
    inc c
updet_ret:
    ld l, c
    ret
ENDIF
ENDIF

IFDEF UPD_NEXT_FETCH
; uint8_t upd_next_uart_flow_is_on(void)
_upd_next_uart_flow_is_on:
    ld a, i
    di
    push af
    ld bc, 0x153b                       ; UART_SELECT
    in d, (c)
    xor a
    out (c), a                          ; select ESP without latching prescaler bits
    inc b                               ; 0x163B UART_FRAME
    in a, (c)
    dec b                               ; 0x153B UART_SELECT
    out (c), d
    ld l, 0
    bit 5, a
    jr z, unu_flow_done
    inc l
unu_flow_done:
    pop af
    ret po
    ei
    ret

; void upd_next_uart_set_baud(uint8_t fast) __z88dk_fastcall
_upd_next_uart_set_baud:
    ld a, l
    or a
    ld hl, uart_baud_115200
    jr z, unu_set_baud
    ld hl, uart_baud_921600
unu_set_baud:
    jp uart_set_baud

INCLUDE "asm/vendor/uartzx/src/next_baud_921600.inc"
ENDIF

; uint8_t upd_poll_break(void)
; Returns L = 1 when CAPS SHIFT (FEFE bit 0) + SPACE (7FFE bit 0) are pressed.
_upd_poll_break:
    ld bc, 0xfefe
    in a, (c)
    and 1
    jr nz, upd_no_break
    ld b, 0x7f
    in a, (c)
    and 1
    jr nz, upd_no_break
    ld l, 1
    ret
upd_no_break:
    ld l, 0
    ret

IFNDEF UPD_NEXT_FETCH
; void upd_wait_any_key(void)
; Waits for full release then any key press via direct keyboard ULA scan.
_upd_wait_any_key:
    ei
upd_wait_rel:
    halt
    call upd_scan_any_key
    jr nz, upd_wait_rel
upd_wait_press:
    halt
    call upd_scan_any_key
    jr z, upd_wait_press
    ret

upd_scan_any_key:
    xor a
    in a, (0xfe)
    cpl
    and 0x1f
    ret

IFNDEF UPD_CHECK_ONLY
; void upd_platform_reboot(void)
_upd_platform_reboot:
    di
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x56, 82           ; MMU6 = Page 82 (0xC000..0xDFFF scratch)
    ld hl, rel_stub_src
    ld de, 0xc000
    ld bc, rel_stub_end - rel_stub_start
    ldir
    ld sp, 0xdf00
    ld iy, 0x5c3a
    im 1
    DEFB 0xed, 0x91, 0x50, 0xff         ; MMU0 = ROM
    jp rel_stub_start

rel_stub_src:
    PHASE 0xc000
rel_stub_start:
    ld a, UPD_ESX_DRIVE
    ld b, 0x01
    ld ix, rel_nex_name
    DEFB 0xed, 0x91, 0x51, 0xff
    rst 8
    defb 0x9A                           ; F_OPEN
    DEFB 0xed, 0x91, 0x51, next_extension_page
    jp c, rel_soft_reset
    ld (rel_fd), a

    ld hl, 0xc800
    ld de, 512
    call rel_read_exact
    jp c, rel_close_fallback

    ld hl, 0xc800
    ld de, rel_nex_magic
    ld b, 4
rel_chk_magic:
    ld a, (de)
    cp (hl)
    jp nz, rel_close_fallback
    inc hl
    inc de
    djnz rel_chk_magic
    ld a, (0xc800 + 10)
    or a
    jp nz, rel_close_fallback
    ld a, (0xc800 + 18 + 41)
    or a
    jp nz, rel_close_fallback
    ld a, (0xc800 + 18 + 42)
    or a
    jp nz, rel_close_fallback
    ld a, (0xc800 + 15)
    cp 0x40
    jp c, rel_close_fallback

    ld a, (0xc800 + 9)                  ; total banks in NEX header
    ld (rel_bank_total), a
    xor a
    ld (rel_bank_done), a

    ; Load banks in NEX V1.1 order: 5 (staged in pages 84..85), 2, 0, then 1..111.
    ld hl, rel_main_banks
    ld b, 3
rel_main_loop:
    push bc
    ld a, 18
    add a, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    ld h, 0xc8
    ld l, a
    ld a, (hl)
    or a
    jr z, rel_main_skip
    ld a, d
    call rel_load_bank_pages
rel_main_skip:
    pop hl
    pop bc
    jp c, rel_close_fallback
    djnz rel_main_loop
    ld b, 1
rel_bank_loop:
    ld a, b
    cp 2
    jr z, rel_bank_next
    cp 5
    jr z, rel_bank_next
    ld h, 0xc8
    add a, 18
    ld l, a
    ld a, (hl)
    or a
    jr z, rel_bank_next
    ld a, b
    add a, a
    push bc
    call rel_load_bank_pages
    pop bc
    jp c, rel_close_fallback
rel_bank_next:
    inc b
    ld a, b
    cp 112
    jr nz, rel_bank_loop

    call rel_close

    DEFB 0xed, 0x91, 0x15, 0x00         ; sprites off
    DEFB 0xed, 0x91, 0x6b, 0x00         ; tilemap off
    DEFB 0xed, 0x91, 0x68, 0x00         ; ULA default
    DEFB 0xed, 0x91, 0x69, 0x00         ; display control default
    DEFB 0xed, 0x91, 0x07, 0x00         ; 3.5 MHz default
    ld bc, 0x123b
    xor a
    out (c), a                          ; Layer 2 off
    out (0xfe), a                       ; black border

    ld a, (0xc800 + 18 + 5)
    or a
    jr z, rel_skip_copy5
    DEFB 0xed, 0x91, 0x52, 10
    DEFB 0xed, 0x91, 0x53, 11
    ld a, 84
    ld de, 0x4000
    call rel_copy8k
    ld a, 85
    ld de, 0x6000
    call rel_copy8k
rel_skip_copy5:

    DEFB 0xed, 0x91, 0x50, 0xff
    DEFB 0xed, 0x91, 0x51, 0xff
    DEFB 0xed, 0x91, 0x52, 10
    DEFB 0xed, 0x91, 0x53, 11
    DEFB 0xed, 0x91, 0x54, 4
    DEFB 0xed, 0x91, 0x55, 5
    ld hl, (0xc800 + 12)
    ld (rel_tramp_sp + 1), hl
    ld hl, (0xc800 + 14)
    ld (rel_tramp_pc + 1), hl
    ld hl, rel_tramp
    ld de, 0x5b00
    ld bc, rel_tramp_end - rel_tramp
    ldir
    jp 0x5b00

rel_copy8k:
    DEFB 0xed, 0x92, 0x54
    ld hl, 0x8000
    ld bc, 0x2000
    ldir
    ret

rel_load_bank_pages:
    DEFB 0xed, 0x92, 0x54
    push af
    ld hl, 0x8000
    ld de, 0x2000
    call rel_read_exact
    jr c, rel_lbp_err
    pop af
    inc a
    DEFB 0xed, 0x92, 0x54
    ld hl, 0x8000
    ld de, 0x2000
    call rel_read_exact
    ret c
    jr rel_bar_step
rel_lbp_err:
    pop bc
    ret

; Self-contained Row 15 yellow bar sweep (cols 18..31) per loaded NEX bank.
rel_bar_step:
    ld a, (rel_bank_total)
    or a
    ret z
    ld hl, rel_bank_done
    inc (hl)
    ld b, (hl)
    ld de, 106
    ld hl, 0
rbs_mul:
    add hl, de
    djnz rbs_mul
    ld e, a
    ld d, 0
    ld b, 0
rbs_div:
    or a
    sbc hl, de
    jr c, rbs_div_done
    inc b
    ld a, b
    cp 106
    jr c, rbs_div
    ld b, 106
rbs_div_done:
    ld a, b
    add a, 5
    ld b, a
    and 0x07
    ld hl, rel_bar_mask_tbl
    add a, l
    ld l, a
    jr nc, rbs_nc
    inc h
rbs_nc:
    ld d, (hl)
    ld a, b
    rrca
    rrca
    rrca
    and 0x1f
    ld e, a
    ld hl, 0x4bf2
    ld c, 0
rbs_paint:
    ld a, c
    cp e
    jr c, rbs_full
    jr z, rbs_part
    xor a
    jr rbs_caps
rbs_full:
    ld a, 0xff
    jr rbs_caps
rbs_part:
    ld a, d
rbs_caps:
    inc c
    dec c
    jr nz, rbs_not0
    and 0x0f
rbs_not0:
    ld b, a
    ld a, c
    cp 13
    ld a, b
    jr nz, rbs_write
    or 0x01
rbs_write:
    ld (hl), a
    inc h
    ld (hl), a
    dec h
    inc l
    inc c
    ld a, c
    cp 14
    jr nz, rbs_paint
    or a
    ret

rel_read_exact:
    ld a, d
    or e
    ret z
    push hl
    pop ix
    ld b, d
    ld c, e
    push de
    push hl
    ld a, (rel_fd)
    DEFB 0xed, 0x91, 0x51, 0xff
    rst 8
    defb 0x9D                           ; F_READ
    DEFB 0xed, 0x91, 0x51, next_extension_page
    pop hl
    pop de
    ret c
    ld a, b
    or c
    jr nz, rel_re_ok
    scf
    ret
rel_re_ok:
    ex de, hl
    or a
    sbc hl, bc
    ex de, hl
    add hl, bc
    jr rel_read_exact

rel_close_fallback:
    call rel_close
rel_soft_reset:
    DEFB 0xed, 0x91, 0x02, 0x01         ; NEXTREG 0x02, 1 (soft reset)
upd_reboot_halt:
    jr upd_reboot_halt

rel_close:
    ld a, (rel_fd)
    DEFB 0xed, 0x91, 0x51, 0xff
    rst 8
    defb 0x9B                           ; F_CLOSE
    DEFB 0xed, 0x91, 0x51, next_extension_page
    ret

rel_main_banks:
    DEFB 5, 84, 2, 4, 0, 0

rel_tramp:
    DEFB 0xed, 0x91, 0x56, 0x00
    DEFB 0xed, 0x91, 0x57, 0x01
rel_tramp_sp:
    ld sp, 0x0000
    ld iy, 0x5c3a
    im 1
    ei
rel_tramp_pc:
    jp 0x0000
rel_tramp_end:

rel_nex_name:
    DEFB "SHATRANJ.nex", 0
rel_nex_magic:
    DEFB "Next"
rel_fd:
    DEFB 0
rel_bank_total:
    DEFB 0
rel_bank_done:
    DEFB 0
rel_bar_mask_tbl:
    DEFB 0x00, 0x80, 0xC0, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE
rel_stub_end:
    DEPHASE
ELSE
    xor a
    out (0xe3), a                       ; ensure DivMMC CONMEM off
    ld i, a
    im 1
    ld a, (_spectrum_classic_128k)
    or a
    jr z, cr_p_48k
    dec a
    jr nz, cr_p_128k                    ; 128K/+2: never write 0x1FFD
    ld bc, 0x1ffd
    ld a, 4                             ; +2A/+3: 48 BASIC ROM high bit, bank 0
    out (c), a
cr_p_128k:
    ld bc, 0x7ffd
    ld a, 0x10                          ; ROM 1 (48 BASIC / +3 ROM 3), bank 0
    out (c), a
cr_p_48k:
    ld hl, cr_stub_src
    ld de, 0x6000
    ld bc, cr_stub_end - cr_stub_start
    ldir
    ld a, (_spectrum_classic_128k)
    ld (cr_128k), a
    ld sp, 0x67f0
    ld iy, 0x5c3a
    jp cr_stub_start

cr_buf EQU 0x6400

cr_stub_src:
    PHASE 0x6000
cr_stub_start:
    ld a, UPD_ESX_DRIVE
    ld b, 0x01                          ; FA_READ
    ld ix, cr_tap_name
    push iy
    rst 8
    defb 0x9A                           ; F_OPEN
    pop iy
    jp c, cr_fallback_reset
    ld (cr_fd), a
    xor a
    ld (cr_has_intro), a
    ld (cr_code_cnt), a
    ld l, a
    ld h, a
    ld (cr_entry), hl
    dec a
    ld (cr_hdr_type), a

cr_block_loop:
    ld ix, cr_buf
    ld bc, 2
    ld a, (cr_fd)
    push iy
    rst 8
    defb 0x9D                           ; F_READ 2-byte block_len
    pop iy
    jp c, cr_close_fallback
    ld a, b
    or c
    jp z, cr_eof
    dec bc
    ld a, b
    or c
    jr nz, cr_have_len
    ld hl, cr_buf + 1
    ld de, 1
    call cr_read_exact
    jp c, cr_close_fallback
cr_have_len:
    ld hl, (cr_buf)
    ld de, 2
    or a
    sbc hl, de
    jp c, cr_close_fallback
    ld (cr_pay_len), hl
    ld hl, cr_buf + 2
    ld de, 1
    call cr_read_exact
    jp c, cr_close_fallback
    ld a, (cr_buf + 2)
    or a
    jr z, cr_is_hdr
    cp 0xff
    jr z, cr_is_data
    jp cr_close_fallback

cr_is_hdr:
    ld hl, (cr_pay_len)
    ld de, 17
    or a
    sbc hl, de
    jp nz, cr_close_fallback
    ld hl, cr_buf + 3
    ld de, 18                           ; 17 header bytes + 1 checksum
    call cr_read_exact
    jp c, cr_close_fallback
    ld hl, cr_buf + 2
    ld bc, 19
    call cr_xor_mem
    jp nz, cr_close_fallback
    ld a, (cr_buf + 3)
    ld (cr_hdr_type), a
    ld hl, (cr_buf + 14)
    ld (cr_hdr_len), hl
    ld hl, (cr_buf + 16)
    ld (cr_hdr_org), hl
    jp cr_block_loop

cr_is_data:
    ld a, (cr_hdr_type)
    cp 0xff
    jp z, cr_eof                        ; headerless single-TAP payload starts here
    ld b, a
    ld a, 0xff
    ld (cr_hdr_type), a
    ld hl, (cr_pay_len)
    ld de, (cr_hdr_len)
    or a
    sbc hl, de
    jp nz, cr_close_fallback
    ld a, b
    or a
    jr z, cr_data_basic
    cp 3
    jp z, cr_data_code
    jp cr_close_fallback

cr_data_basic:
    ld a, d
    or a
    jp nz, cr_close_fallback
    ld a, e
    or a
    jp z, cr_close_fallback
    cp 251
    jp nc, cr_close_fallback
    inc de                              ; data + checksum
    ld hl, cr_buf + 3
    call cr_read_exact
    jp c, cr_close_fallback
    ld hl, cr_buf + 2
    ld bc, (cr_hdr_len)
    inc bc
    inc bc
    call cr_xor_mem
    jp nz, cr_close_fallback
    ld hl, cr_buf + 3
    ld a, (cr_hdr_len)
    ld c, a
cr_scan_loop:
    ld a, c
    cp 6
    jp c, cr_block_loop
    ld a, (hl)
    cp 0xf9                             ; RANDOMIZE
    jr nz, cr_scan_next
    push hl
    push bc
    inc hl
    ld a, (hl)
    cp 0xc0                             ; USR
    jr nz, cr_scan_mismatch
    inc hl
    ld a, (hl)
    cp 0xb0                             ; VAL
    jr nz, cr_scan_mismatch
    inc hl
    ld a, (hl)
    cp '"'
    jr nz, cr_scan_mismatch
    inc hl
    ld a, c
    sub 4
    ld c, a
    ld de, 0
    ld b, 0
cr_parse_digit:
    ld a, c
    or a
    jr z, cr_scan_mismatch
    ld a, (hl)
    cp '"'
    jr z, cr_parse_close
    sub '0'
    cp 10
    jr nc, cr_scan_mismatch
    push hl
    push af
    ld h, d
    ld l, e
    add hl, hl
    jr c, cr_parse_ovf
    add hl, hl
    jr c, cr_parse_ovf
    add hl, de
    jr c, cr_parse_ovf
    add hl, hl
    jr c, cr_parse_ovf
    pop af
    ld e, a
    ld d, 0
    add hl, de
    jr c, cr_parse_ovf2
    ex de, hl
    pop hl
    inc hl
    inc b
    dec c
    jr cr_parse_digit
cr_parse_ovf:
    pop af
cr_parse_ovf2:
    pop hl
cr_scan_mismatch:
    pop bc
    pop hl
cr_scan_next:
    inc hl
    dec c
    jr cr_scan_loop
cr_parse_close:
    ld a, b
    or a
    jr z, cr_scan_mismatch
    ld (cr_entry), de
    pop bc
    pop hl
    jr cr_scan_next

cr_data_code:
    ld a, d
    or e
    jp z, cr_close_fallback
    ld hl, (cr_hdr_org)
    ld a, h
    cp 0x68
    jp c, cr_close_fallback
    push hl
    dec de
    add hl, de
    pop hl
    jp c, cr_close_fallback
    inc de
    push hl
    push de
    call cr_read_exact
    jr c, cr_code_fail_pop
    ld hl, cr_buf + 3
    ld de, 1
    call cr_read_exact
    jr c, cr_code_fail_pop
    pop bc                              ; len
    pop hl                              ; org
    ld a, 0xff
    call cr_xor_mem_seed
    ld hl, cr_buf + 3
    xor (hl)
    jr nz, cr_close_fallback
    ld hl, (cr_hdr_org)
    ld de, 0xf800
    or a
    sbc hl, de
    jr nz, cr_not_intro
    ld a, 1
    ld (cr_has_intro), a
cr_not_intro:
    ld hl, cr_code_cnt
    inc (hl)
    jp cr_block_loop

cr_eof:
    call cr_close
    ld a, (cr_code_cnt)
    or a
    jr z, cr_fallback_reset
    ld hl, (cr_entry)
    ld a, h
    cp 0x68
    jr c, cr_fallback_reset
    ld a, UPD_ESX_DRIVE
    ld b, 0                             ; M_TAPEIN in_open (best-effort re-attach)
    ld ix, cr_tap_name
    push iy
    rst 8
    defb 0x8B
    pop iy
    ld a, (cr_has_intro)
    or a
    jr z, cr_launch
    xor a
    out (0xfe), a
    ld hl, 0x4000
    ld de, 0x4001
    ld bc, 0x1aff
    ld (hl), a
    ldir
    call 0xf800                         ; INTRO: loading_start
cr_launch:
    di
    ld iy, 0x5c3a
    ld hl, (cr_entry)
    jp (hl)

cr_code_fail_pop:
    pop de
    pop hl
cr_close_fallback:
    call cr_close
cr_fallback_reset:
    di
    xor a
    out (0xe3), a
    ld i, a
    im 1
    ld a, (cr_128k)
    or a
    jr z, cr_fb_48k
    dec a
    jr nz, cr_fb_128k                   ; 128K/+2: never write 0x1FFD
    ld bc, 0x1ffd
    xor a                               ; +2A/+3: ROM high bit = 0, normal paging
    out (c), a
cr_fb_128k:
    ld bc, 0x7ffd
    xor a                               ; ROM 0 (editor/boot ROM), bank 0
    out (c), a
cr_fb_48k:
    ld iy, 0x5c3a
    jp 0x0000

cr_read_exact:
    ld a, d
    or e
    ret z
    ld a, d
    cp 8
    jr c, cr_re_full
    ld bc, 0x0800
    jr cr_re_call
cr_re_full:
    ld b, d
    ld c, e
cr_re_call:
    push hl
    pop ix
    push de
    push hl
    ld a, (cr_fd)
    push iy
    rst 8
    defb 0x9D                           ; F_READ
    pop iy
    pop hl
    pop de
    ret c
    ld a, b
    or c
    jr nz, cr_re_adv
    scf
    ret
cr_re_adv:
    ex de, hl
    or a
    sbc hl, bc
    ex de, hl
    add hl, bc
    jr cr_read_exact

cr_xor_mem:
    xor a
cr_xor_mem_seed:
    xor (hl)
    inc hl
    dec bc
    ld d, a
    ld a, b
    or c
    ld a, d
    jr nz, cr_xor_mem_seed
    or a
    ret

cr_close:
    ld a, (cr_fd)
    push iy
    rst 8
    defb 0x9B                           ; F_CLOSE
    pop iy
    ret

cr_tap_name:
    DEFB "SHATRANJ.tap", 0
cr_128k:
    DEFB 0
cr_fd:
    DEFB 0
cr_has_intro:
    DEFB 0
cr_code_cnt:
    DEFB 0
cr_hdr_type:
    DEFB 0
cr_pay_len:
    DEFW 0
cr_hdr_len:
    DEFW 0
cr_hdr_org:
    DEFW 0
cr_entry:
    DEFW 0
    ASSERT $ <= cr_buf
cr_stub_end:
    DEPHASE
ENDIF
ENDIF
ENDIF

IFNDEF UPD_CHECK_ONLY
SECTION bss_user
upd_prog_done:
    DEFS 4
upd_prog_total:
    DEFS 4
upd_prog_pct:
    DEFS 1
upd_prog_t0:
    DEFS 2
upd_prog_eta_f:
    DEFS 2
IFNDEF UPD_NEXT_FETCH
_upd_esx_last_err:
    DEFS 1
_upd_io_step:
    DEFS 1
ENDIF
SECTION code_user
ENDIF
