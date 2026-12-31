; Compact passive-pull HTTP/1.0 GET client & Next 921600-baud helper in Z80 ASM.
; Preserves IX and IY across all public entry points.

IFDEF UPD_HTTP_SCRATCH_ADDR
DEFC http_req_ptr    = UPD_HTTP_SCRATCH_ADDR + 0
DEFC http_line       = UPD_HTTP_SCRATCH_ADDR + 2
DEFC http_st         = UPD_HTTP_SCRATCH_ADDR + 66
DEFC http_t0         = UPD_HTTP_SCRATCH_ADDR + 80
DEFC http_tout       = UPD_HTTP_SCRATCH_ADDR + 82
DEFC http_stall_t0   = UPD_HTTP_SCRATCH_ADDR + 84
DEFC http_pending_rx = UPD_HTTP_SCRATCH_ADDR + 86
DEFC http_chunk_n    = UPD_HTTP_SCRATCH_ADDR + 88
DEFC http_closed     = UPD_HTTP_SCRATCH_ADDR + 90
DEFC http_break      = UPD_HTTP_SCRATCH_ADDR + 91
DEFC http_hdr_done   = UPD_HTTP_SCRATCH_ADDR + 92
DEFC http_status_ok  = UPD_HTTP_SCRATCH_ADDR + 93
DEFC http_st_pos     = UPD_HTTP_SCRATCH_ADDR + 94
DEFC http_hdr_llen   = UPD_HTTP_SCRATCH_ADDR + 95
DEFC http_lpos       = UPD_HTTP_SCRATCH_ADDR + 96
DEFC http_got_hdr    = UPD_HTTP_SCRATCH_ADDR + 97
DEFC http_got_chunk  = UPD_HTTP_SCRATCH_ADDR + 98
DEFC http_rc         = UPD_HTTP_SCRATCH_ADDR + 99
DEFC http_digits     = UPD_HTTP_SCRATCH_ADDR + 100
DEFC http_expect_end = UPD_HTTP_SCRATCH_ADDR + 101
IFDEF UPD_NEXT_FETCH
DEFC http_fast       = UPD_HTTP_SCRATCH_ADDR + 102
ENDIF
DEFC http_no_break   = UPD_HTTP_SCRATCH_ADDR + 103
DEFC http_err_cnt    = UPD_HTTP_SCRATCH_ADDR + 104
ELSE
SECTION bss_user

http_req_ptr:    DEFS 2
http_line:       DEFS 64
http_st:         DEFS 14
http_t0:         DEFS 2
http_tout:       DEFS 2
http_stall_t0:   DEFS 2
http_pending_rx: DEFS 2
http_chunk_n:    DEFS 2
http_closed:     DEFS 1
http_break:      DEFS 1
http_hdr_done:   DEFS 1
http_status_ok:  DEFS 1
http_st_pos:     DEFS 1
http_hdr_llen:   DEFS 1
http_lpos:       DEFS 1
http_got_hdr:    DEFS 1
http_got_chunk:  DEFS 1
http_rc:         DEFS 1
http_digits:     DEFS 1
http_expect_end: DEFS 1
http_no_break:   DEFS 1
http_err_cnt:    DEFS 1
IFDEF UPD_NEXT_FETCH
http_fast:       DEFS 1
ENDIF
ENDIF

SECTION code_user

PUBLIC _upd_http_get_req
IFDEF UPD_NEXT_FETCH
PUBLIC _upd_next_switch_baud_asm
ENDIF

EXTERN _spectrum_frame_wait
EXTERN _spectrum_uart_send_string
EXTERN _spectrum_uart_send_crlf
EXTERN _spectrum_uart_ready
EXTERN _spectrum_uart_read
EXTERN _upd_poll_break
EXTERN _upd_uart_read_buf

IFDEF NETCHESSZX_NEXT_BANKING
EXTERN _spectrum_uart_error
EXTERN _spectrum_uart_flush
EXTERN _net_uart_rx_error
ELSE
EXTERN _upd_io_step
ENDIF

IFDEF UPD_NEXT_FETCH
EXTERN _upd_next_uart_set_baud
ENDIF

UPD_RC_OK       EQU 3
UPD_RC_CANCEL   EQU 4
UPD_RC_ERR_NET  EQU 5
UPD_RC_ERR_IO   EQU 7
UPD_FRAMES_ADDR EQU 0x5C78

IFDEF NETCHESSZX_NEXT_BANKING
UPD_CHUNK_MAX   EQU 2048
ELSE
UPD_CHUNK_MAX   EQU 1024
ENDIF

; ---- String / UART helpers ----

; Append NUL-terminated DE into HL. Returns HL = NUL terminator.
http_cat:
    ld a, (de)
    or a
    jr z, hc_done
    ld (hl), a
    inc de
    inc hl
    jr http_cat
hc_done:
    ld (hl), 0
    ret

; strlen(HL) -> BC. Preserves DE.
http_slen:
    ld bc, 0
hs_loop:
    ld a, (hl)
    or a
    ret z
    inc hl
    inc bc
    jr hs_loop

; Zero-terminate prefix check: Z=1 iff (HL) starts with (DE).
http_starts:
    ld a, (de)
    or a
    ret z
    cp (hl)
    ret nz
    inc hl
    inc de
    jr http_starts

; Z=1 iff (HL) ends with "CLOSED".
http_is_closed:
    push hl
    call http_slen
    pop hl
    ld a, b
    or a
    jr nz, hic_check
    ld a, c
    cp 6
    ret c                               ; len < 6 -> Z=0
hic_check:
    add hl, bc
    ld bc, -6
    add hl, bc
    ld de, str_closed
    jr http_starts

; Append decimal uint16 DE into HL. Returns HL = NUL. Preserves IX and IY.
http_u16_append:
    push ix
    ex de, hl                           ; DE = dst, HL = val
    ld ix, http_pow10
    ld c, 0                             ; C = started
    ld b, 4
hua_pow:
    push bc
    push de
    ld e, (ix + 0)
    ld d, (ix + 1)
    inc ix
    inc ix
    ld a, '0'
hua_sub:
    or a
    sbc hl, de
    jr c, hua_add_back
    inc a
    jr hua_sub
hua_add_back:
    add hl, de
    pop de
    pop bc
    cp '0'
    jr nz, hua_emit
    bit 0, c
    jr z, hua_next
hua_emit:
    ld (de), a
    inc de
    ld c, 1
hua_next:
    djnz hua_pow
    ld a, '0'
    add a, l
    ld (de), a
    inc de
    xor a
    ld (de), a
    ex de, hl
    pop ix
    ret

http_pow10:
    DEFW 10000, 1000, 100, 10

; Output: CF=1 iff ((FRAMES) - DE) >= BC. Destroys HL.
http_timed_out:
    ld hl, (UPD_FRAMES_ADDR)
    or a
    sbc hl, de
    or a
    sbc hl, bc
    ccf
    ret

; Send C string HL + CRLF. Returns CF=1 on success.
http_send_cmd:
    call _spectrum_uart_send_string
    ld a, l
    or a
    ret z                               ; CF=0 from OR A
    call _spectrum_uart_send_crlf
    ld a, l
    sub 1
    ccf                                 ; CF=1 iff L != 0
    ret

; Wait for one UART byte with busy-poll + 256-poll Break/timeout check.
; Returns CF=1, A=byte on success; CF=0 on error/Break/timeout (sets http_break).
; Preserves BC, DE, HL, IX, IY.
http_getc:
    push bc
    push de
    push hl
    ld b, 0
hg_loop:
    push bc
    call _spectrum_uart_ready
    ld a, l
    or a
    jr z, hg_not_ready
    call _spectrum_uart_read
    ld a, l
    pop bc
    pop hl
    pop de
    pop bc
    scf
    ret
hg_not_ready:
IFDEF NETCHESSZX_NEXT_BANKING
    call _spectrum_uart_error
    ld a, l
    or a
    jr nz, hg_fail
ENDIF
    pop bc
    djnz hg_loop
    push bc
    ld a, (http_no_break)
    or a
    jr nz, hg_chk_tout
    call _upd_poll_break
    ld a, l
    or a
    jr nz, hg_brk
hg_chk_tout:
    ld de, (http_t0)
    ld bc, (http_tout)
    call http_timed_out
    jr c, hg_fail
    pop bc
    jr hg_loop
hg_brk:
    ld a, 1
    ld (http_break), a
hg_fail:
    pop bc
    pop hl
    pop de
    pop bc
    or a                                ; CF=0
    ret

; Read line into http_line. A = want_gt (1 if '>' is a complete line).
; Returns CF=1 on complete line, CF=0 on error/Break/timeout.
http_read_line:
    ld b, a                             ; B = want_gt
    xor a
    ld (http_lpos), a
hrl_next:
    call http_getc
    ret nc
    cp 13                               ; '\r'
    jr z, hrl_next
    cp 10                               ; '\n'
    jr nz, hrl_char
    ld a, (http_lpos)
    or a
    jr z, hrl_next
    ld e, a
    ld d, 0
    ld hl, http_line
    add hl, de
    ld (hl), 0
    push bc
    ld hl, http_line
    call http_is_closed
    jr nz, hrl_not_closed
    ld a, 1
    ld (http_closed), a
hrl_not_closed:
    pop bc
    scf
    ret
hrl_char:
    ld c, a
    ld a, (http_lpos)
    cp 63
    jr nc, hrl_check_gt
    push af
    ld e, a
    ld d, 0
    ld hl, http_line
    add hl, de
    ld (hl), c
    pop af
    inc a
    ld (http_lpos), a
hrl_check_gt:
    ld a, b
    or a
    jr z, hrl_next
    ld a, (http_lpos)
    cp 1
    jr nz, hrl_next
    ld a, c
    cp '>'
    jr nz, hrl_next
    xor a
    ld (http_line + 1), a
    scf
    ret

; Wait for ok1 (HL) or ok2 (DE, 0 if none) within BC frames. Returns CF=1 if seen.
http_wait_tok:
    push hl
    push de
    ld hl, (UPD_FRAMES_ADDR)
    ld (http_t0), hl
    ld (http_tout), bc
hwt_loop:
    pop de
    pop hl
    push hl
    push de
    ld a, (hl)
    sub '>'
    ld a, 1
    jr z, hwt_gt
    xor a
hwt_gt:
    call http_read_line
    jr nc, hwt_fail_tout
    pop de
    pop hl
    push hl
    push de
    ex de, hl
    ld hl, http_line
    call http_starts
    jr z, hwt_match
    pop de
    push de
    ld a, d
    or e
    jr z, hwt_chk_err
    ld hl, http_line
    call http_starts
    jr z, hwt_match
hwt_chk_err:
    ld de, str_error
    call http_starts_line
    jr z, hwt_fail_err
    ld de, str_fail
    call http_starts_line
    jr z, hwt_fail_err
    ld de, str_send_fail
    call http_starts_line
    jr z, hwt_fail_err
    jr hwt_loop
hwt_match:
    pop de
    pop hl
    scf
    ret
hwt_fail_tout:
    xor a
    jr hwt_fail
hwt_fail_err:
    ld a, 1
hwt_fail:
    pop de
    pop hl
    or a
    ret

http_starts_line:
    ld hl, http_line
    jp http_starts

IFNDEF NETCHESSZX_NEXT_BANKING
; Bounded 2-frame drain (up to 512 UART bytes per pass).
http_drain_uart:
    ld b, 3
hdu_outer:
    push bc
    ld de, 512
hdu_inner:
    ld a, d
    or e
    jr z, hdu_wait
    push de
    call _spectrum_uart_ready
    ld a, l
    or a
    jr z, hdu_wait_pop
    call _spectrum_uart_read
    pop de
    dec de
    jr hdu_inner
hdu_wait_pop:
    pop de
hdu_wait:
    pop bc
    djnz hdu_step
    ret
hdu_step:
    push bc
    call _upd_poll_break
    ld a, l
    or a
    jr nz, hdu_brk
    call _spectrum_frame_wait
    pop bc
    jr hdu_outer
hdu_brk:
    pop bc
    ret
ENDIF

; Send string at *(IX + A). Returns CF=1 on success.
http_send_ix_str:
    ld ix, (http_req_ptr)
    ld e, a
    ld d, 0
    add ix, de
    ld l, (ix + 0)
    ld h, (ix + 1)
    call _spectrum_uart_send_string
    ld a, l
    sub 1
    ccf
    ret

http_call_hl:
    jp (hl)

IFNDEF NETCHESSZX_NEXT_BANKING
http_set_stage:
    ld (_upd_io_step), a
    ret
ENDIF

; ---- Main HTTP/1.0 GET state machine ----
; uint8_t upd_http_get_req(const upd_http_req_t *req) __z88dk_fastcall
_upd_http_get_req:
    push ix
    ld (http_req_ptr), hl
    push hl
    pop ix

    ; *out_bytes = 0UL; clear state flags
    ld l, (ix + 14)
    ld h, (ix + 15)
    xor a
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    ld (http_closed), a
    ld (http_break), a
    ld (http_hdr_done), a
    ld (http_status_ok), a
    ld (http_st_pos), a
    ld (http_hdr_llen), a
    ld (http_no_break), a
    ld (http_err_cnt), a
    ld a, UPD_RC_ERR_NET
    ld (http_rc), a

IFDEF NETCHESSZX_NEXT_BANKING
    ld hl, 1
    call _spectrum_uart_flush
ELSE
    call http_drain_uart
ENDIF

IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, 1
    call http_set_stage
ENDIF
    ld hl, str_ciprecvmode1
    call http_send_cmd
    jp nc, http_cleanup
    ld hl, str_ok
    ld de, 0
    ld bc, 50
    call http_wait_tok
    jp nc, http_getc_err

    ; Validate strlen(host) <= 32 and send AT+CIPSTART="TCP","<host>",<port>
    ld ix, (http_req_ptr)
    ld l, (ix + 0)
    ld h, (ix + 1)
    call http_slen
    ld a, b
    or a
    jp nz, http_cleanup
    ld a, c
    cp 33
    jp nc, http_cleanup

hc_build_cipstart:
    ld hl, http_line
    ld de, str_cipstart
    call http_cat
    ld ix, (http_req_ptr)
    ld e, (ix + 0)
    ld d, (ix + 1)
    call http_cat
    ld (hl), '"'
    inc hl
    ld (hl), ','
    inc hl
    ld e, (ix + 2)
    ld d, (ix + 3)
    call http_u16_append
IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, 2
    call http_set_stage
ENDIF
    ld hl, http_line
    call http_send_cmd
    jp nc, http_cleanup
    ld ix, (http_req_ptr)
    ld c, (ix + 8)
    ld b, (ix + 9)
    ld a, b
    or a
    jr nz, hc_clamp_250
    ld a, c
    cp 251
    jr c, hc_start_wait
hc_clamp_250:
    ld bc, 250
hc_start_wait:
    ld hl, str_ok
    ld de, 0
    call http_wait_tok
    jr c, hc_start_ok
    or a
    jp z, http_getc_err
    ld hl, http_err_cnt
    ld a, (hl)
    or a
    jp nz, http_cleanup
    inc (hl)
    call http_send_cipclose
    jr hc_build_cipstart
hc_start_ok:
    xor a
    ld (http_err_cnt), a

IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, 3
    call http_set_stage
ENDIF

    ; Compute req_len = 44 + strlen(path_a) + strlen(path_b) + strlen(host)
    ld ix, (http_req_ptr)
    ld de, 44
    push de
    ld l, (ix + 4)
    ld h, (ix + 5)
    call http_slen
    pop hl
    add hl, bc
    push hl
    ld ix, (http_req_ptr)
    ld l, (ix + 6)
    ld h, (ix + 7)
    call http_slen
    pop hl
    add hl, bc
    push hl
    ld ix, (http_req_ptr)
    ld l, (ix + 0)
    ld h, (ix + 1)
    call http_slen
    pop hl
    add hl, bc
    push hl
    ld hl, http_line
    ld de, str_cipsend
    call http_cat
    pop de
    call http_u16_append
    ld hl, http_line
    call http_send_cmd
    jp nc, http_cleanup
    ld hl, str_gt
    ld de, 0
    ld bc, 150
    call http_wait_tok
    jp nc, http_getc_err

    ; Stream HTTP/1.0 GET request
    ld hl, str_get
    call _spectrum_uart_send_string
    ld a, l
    or a
    jp z, http_cleanup
    ld a, 4
    call http_send_ix_str
    jp nc, http_cleanup
    ld a, 6
    call http_send_ix_str
    jp nc, http_cleanup
    ld hl, str_http_host
    call _spectrum_uart_send_string
    ld a, l
    or a
    jp z, http_cleanup
    ld a, 0
    call http_send_ix_str
    jp nc, http_cleanup
    ld hl, str_conn_close
    call _spectrum_uart_send_string
    ld a, l
    or a
    jp z, http_cleanup
IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, 4
    call http_set_stage
ENDIF
    ld hl, str_send_ok
    ld de, 0
    ld bc, 250
    call http_wait_tok
    jp nc, http_getc_err

    ld hl, (UPD_FRAMES_ADDR)
    ld (http_stall_t0), hl

http_outer:
IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, (http_hdr_done)
    or a
    jr nz, ho_st6
    ld a, 5
    jr ho_st_set
ho_st6:
    ld a, 6
ho_st_set:
    call http_set_stage
ENDIF
    xor a
    ld (http_got_hdr), a
    ld (http_got_chunk), a
    ld (http_lpos), a
    ld hl, 0
    ld (http_pending_rx), hl

    ld hl, str_ciprecvdata
    call http_send_cmd
    jp nc, http_cleanup

    ld hl, (UPD_FRAMES_ADDR)
    ld (http_t0), hl
    ld ix, (http_req_ptr)
    ld l, (ix + 8)
    ld h, (ix + 9)
    ld (http_tout), hl

http_inner:
    call http_getc
    jp nc, http_getc_err
    cp 13
    jr z, http_inner
    cp 10
    jr nz, http_inner_char
    ld a, (http_lpos)
    or a
    jr z, http_inner
    ld e, a
    ld d, 0
    ld hl, http_line
    add hl, de
    ld (hl), 0
    xor a
    ld (http_lpos), a
    ld hl, http_line
    call http_is_closed
    jr nz, hi_not_closed
    ld a, 1
    ld (http_closed), a
    jr http_inner
hi_not_closed:
    ld de, str_ok
    call http_starts_line
    jr nz, hi_not_ok
    xor a
    ld (http_err_cnt), a
    jp http_inner_done
hi_not_ok:
    ld de, str_error
    call http_starts_line
    jr nz, http_inner
    ld a, (http_hdr_done)
    or a
    jp z, http_inner_done
    ld hl, http_err_cnt
    inc (hl)
    ld a, (hl)
    cp 3
    jp c, http_inner_done
    ld a, 1
    ld (http_closed), a
    jp http_inner_done

http_inner_char:
    ld c, a
    ld a, (http_lpos)
    cp 63
    jr nc, hic_chk_hdr
    push af
    ld e, a
    ld d, 0
    ld hl, http_line
    add hl, de
    ld (hl), c
    pop af
    inc a
    ld (http_lpos), a
hic_chk_hdr:
    ld a, (http_got_hdr)
    or a
    jp nz, http_inner
    ld a, (http_lpos)
    cp 13
    jp nz, http_inner
    ld a, c
    cp ','
    jr z, hic_match_pfx
    cp ':'
    jp nz, http_inner
hic_match_pfx:
    push bc                             ; C = sep (',' or ':')
    xor a
    ld (http_line + 12), a
    ld de, str_ciprecv_pfx
    call http_starts_line
    pop bc
    jr z, hic_parse_len
    ld a, c
    ld (http_line + 12), a
    jp http_inner

hic_parse_len:
    ld a, c
    xor ',' ^ ':'
    ld (http_expect_end), a
    ld a, 1
    ld (http_got_hdr), a
    xor a
    ld (http_lpos), a
    ld (http_digits), a
    ld hl, 0
    ld (http_chunk_n), hl

h_digit_loop:
    call http_getc
    jp nc, http_getc_err
    cp '0'
    jr c, h_digit_end
    cp '9' + 1
    jr nc, h_digit_end
    sub '0'
    ld c, a
    ld a, (http_digits)
    inc a
    cp 5
    jp nc, http_cleanup
    ld (http_digits), a
    ; chunk_n = chunk_n * 10 + C; check <= UPD_CHUNK_MAX
    ld hl, (http_chunk_n)
    add hl, hl                          ; 2x
    ld d, h
    ld e, l
    add hl, hl                          ; 4x
    add hl, hl                          ; 8x
    add hl, de                          ; 10x
    ld b, 0
    add hl, bc
    ld (http_chunk_n), hl
    ld de, UPD_CHUNK_MAX + 1
    or a
    sbc hl, de
    jp nc, http_cleanup
    jr h_digit_loop

h_digit_end:
    ld b, a                             ; separator / CR / LF
    ld a, (http_digits)
    or a
    jp z, http_cleanup
    ld hl, (http_chunk_n)
    ld a, h
    or l
    jr nz, h_chunk_nonzero
    ld a, b
    cp 13
    jp z, http_inner
    cp 10
    jp z, http_inner
h_chunk_nonzero:
    ld a, (http_expect_end)
    cp b
    jp nz, http_cleanup
    ld a, h
    or l
    jp z, http_inner

    ld a, 1
    ld (http_got_chunk), a

h_hdr_loop:
    ld hl, (http_chunk_n)
    ld a, h
    or l
    jp z, h_body_done
    ld a, (http_hdr_done)
    or a
    jp nz, h_fast_body
    dec hl
    ld (http_chunk_n), hl
    call http_getc
    jp nc, http_getc_err
    cp 13
    jr z, h_hdr_loop
    cp 10
    jr nz, h_hdr_char
    ld a, (http_hdr_llen)
    or a
    jr nz, h_chk_status
    ld a, (http_status_ok)
    or a
    jp z, http_cleanup
    ld a, 1
    ld (http_hdr_done), a
    jr h_hdr_reset_llen
h_chk_status:
    ld a, (http_status_ok)
    or a
    jr nz, h_hdr_reset_llen
    ld a, (http_st_pos)
    ld e, a
    ld d, 0
    ld hl, http_st
    add hl, de
    ld (hl), 0
    ld hl, http_st
    ld de, str_http1_dot
    call http_starts
    jp nz, http_cleanup
    ld a, (http_st + 7)
    cp '0'
    jr z, h_ver_ok
    cp '1'
    jp nz, http_cleanup
h_ver_ok:
    ld hl, http_st + 8
    ld de, str_space_200
    call http_starts
    jp nz, http_cleanup
    ld a, (http_st + 12)
    cp ' '
    jr z, h_st_ok
    or a
    jp nz, http_cleanup
h_st_ok:
    ld a, 1
    ld (http_status_ok), a
h_hdr_reset_llen:
    xor a
    ld (http_hdr_llen), a
    jp h_hdr_loop

h_hdr_char:
    ld c, a
    ld a, (http_status_ok)
    or a
    jr nz, h_hdr_inc_llen
    ld a, (http_st_pos)
    cp 13
    jr nc, h_hdr_inc_llen
    push af
    ld e, a
    ld d, 0
    ld hl, http_st
    add hl, de
    ld (hl), c
    pop af
    inc a
    ld (http_st_pos), a
h_hdr_inc_llen:
    ld hl, http_hdr_llen
    ld a, (hl)
    inc a
    jp z, h_hdr_loop
    ld (hl), a
    jp h_hdr_loop

h_fast_body:
    ; Wait: upd_uart_read_buf(rx_buf, chunk_n, t0, tout) __z88dk_callee
    ld (http_pending_rx), hl
IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, 6
    call http_set_stage
ENDIF
    ld hl, (http_pending_rx)
    ld bc, (http_tout)
    push bc
    ld bc, (http_t0)
    push bc
    push hl
    ld ix, (http_req_ptr)
    ld c, (ix + 12)
    ld b, (ix + 13)
    push bc
    call _upd_uart_read_buf
    ld a, l
    or a
    jr z, h_body_done
    cp 2
    ld a, UPD_RC_ERR_NET
    jr nz, h_set_rc_cln
    ld a, UPD_RC_CANCEL
h_set_rc_cln:
    ld (http_rc), a
    jp http_cleanup

h_body_done:
    jp http_inner

http_getc_err:
    ld a, (http_break)
    or a
    ld a, UPD_RC_ERR_NET
    jr z, hge_store
    ld a, UPD_RC_CANCEL
hge_store:
    ld (http_rc), a
    jp http_cleanup

http_inner_done:
    ld hl, (http_pending_rx)
    ld a, h
    or l
    jr z, h_after_sink

    ; *req->out_bytes += http_pending_rx
    ex de, hl
    ld ix, (http_req_ptr)
    ld l, (ix + 14)
    ld h, (ix + 15)
    ld a, (hl)
    add a, e
    ld (hl), a
    inc hl
    ld a, (hl)
    adc a, d
    ld (hl), a
    inc hl
    jr nc, h_no_carry32
    inc (hl)
    jr nz, h_no_carry32
    inc hl
    inc (hl)
h_no_carry32:
    ld hl, (http_pending_rx)
    push hl
    ld l, (ix + 12)
    ld h, (ix + 13)
    push hl
    ld l, (ix + 10)
    ld h, (ix + 11)
    call http_call_hl
    pop bc
    pop bc
    ld a, l
    dec a
    jr z, h_after_sink                  ; 1 = ok
    dec a
    jr z, http_getc_err                 ; 2 = size/protocol error (or break)
    call _upd_poll_break
    ld a, l
    or a
    ld a, UPD_RC_ERR_IO
    jr z, hge_store
    ld a, UPD_RC_CANCEL
    jr hge_store

h_after_sink:
    ld a, (http_got_chunk)
    or a
    jr z, h_idle_check
    xor a
    ld (http_err_cnt), a
    ld hl, (UPD_FRAMES_ADDR)
    ld (http_stall_t0), hl
    jp http_outer

h_idle_check:
    ld a, (http_closed)
    or a
    jr z, h_not_closed_yet
    ld a, (http_hdr_done)
    or a
    jr z, http_cleanup
IFNDEF NETCHESSZX_NEXT_BANKING
    xor a
    call http_set_stage
ENDIF
    ld a, UPD_RC_OK
    ld (http_rc), a
    jr http_cleanup

h_not_closed_yet:
    ld ix, (http_req_ptr)
    ld c, (ix + 8)
    ld b, (ix + 9)
    ld de, (http_stall_t0)
    call http_timed_out
    jr nc, h_stall_wait
IFNDEF NETCHESSZX_NEXT_BANKING
    ld a, 7
    call http_set_stage
ENDIF
    jr http_cleanup
h_stall_wait:
    call _spectrum_frame_wait
    call _upd_poll_break
    ld a, l
    or a
    jr z, h_loop_outer
    ld a, UPD_RC_CANCEL
    ld (http_rc), a
    jr http_cleanup
h_loop_outer:
    jp http_outer

http_send_cipclose:
    ld hl, str_cipclose
    call http_send_cmd
    ld hl, str_ok
    ld de, str_error
    ld bc, 15
    jp http_wait_tok

http_cleanup:
    ld a, 1
    ld (http_no_break), a
IFDEF NETCHESSZX_NEXT_BANKING
    ld hl, 1
    call _spectrum_uart_flush
ENDIF
    call http_send_cipclose
    ld hl, str_ciprecvmode0
    call http_send_cmd
    ld hl, str_ok
    ld de, str_error
    ld bc, 25
    call http_wait_tok
IFDEF NETCHESSZX_NEXT_BANKING
    xor a
    ld (_net_uart_rx_error), a
ENDIF
    ld a, (http_rc)
    ld l, a
    ld h, 0
    pop ix
    ret

IFDEF UPD_NEXT_FETCH
; uint8_t upd_next_switch_baud_asm(uint16_t fast_and_flow, uint8_t *out_break) __z88dk_callee
; fast_and_flow: L bit 0 = fast (1 -> 921600, 0 -> 115200), H bit 0 = flow_on.
; L = 1 requested rate confirmed, 0 fast skipped/recovered, UPD_RC_ERR_NET no link.
_upd_next_switch_baud_asm:
    pop hl                              ; ret
    pop bc                              ; B = flow_on, C = fast
    ex (sp), hl                         ; HL = out_break, (sp) = ret
    push hl                             ; save out_break on stack
    xor a
    ld (http_break), a
    ld (http_no_break), a
    inc a
    ld (http_rc), a                     ; success at the requested rate
    bit 0, b
    ld a, '0'
    jr z, usb_flow_ok
    ld a, '3'
usb_flow_ok:
    ld (str_restore_flow), a
    ld a, c
    and 1
    ld (http_fast), a
    jr nz, usb_fast_prep
usb_restore:
    ld a, 1
    ld (http_no_break), a
    ld hl, 2
    call _spectrum_uart_flush           ; clear latched rx_error/burst tail before 115200 restore
    ld hl, str_uart_slow
    call http_send_cmd
    jr usb_step_fpga                    ; ESP may already be slow: wait two frames, then probe
usb_fast_prep:
    bit 0, b
    jr z, usb_ret0                      ; never switch to 921600 without hardware flow control
    call _upd_poll_break
    ld a, l
    or a
    jr z, usb_drain_ok
    ld (http_break), a
    jr usb_ret0
usb_drain_ok:
    ld hl, 1
    call _spectrum_uart_flush
    ld hl, str_uart_fast
    call http_send_cmd
    jr nc, usb_cmd_fail
    ld hl, str_ok
    ld de, 0
    ld bc, 5
    call http_wait_tok
    jr c, usb_step_fpga
    or a
    jr z, usb_step_fpga
usb_cmd_fail:
    call usb_fallback                   ; rejected before the FPGA switched
    jr usb_probe

usb_step_fpga:
    call _spectrum_frame_wait
    call _spectrum_frame_wait
    ld a, (http_fast)
    ld l, a
    call _upd_next_uart_set_baud
usb_probe:
    ld hl, 2
    call _spectrum_uart_flush
    ld hl, str_at
    call http_send_cmd
    jr nc, usb_ping_fail
    ld hl, str_ok
    ld de, 0
    ld bc, 25
    call http_wait_tok
    jr nc, usb_ping_fail
    ld a, (http_rc)
    ld l, a
    jr usb_exit

usb_ping_fail:
    ld a, (http_fast)
    or a
    ld l, UPD_RC_ERR_NET
    jr z, usb_exit                      ; 115200 probe failed, no further attempts
    call usb_fallback
    jp usb_restore                      ; send UART_CUR at 921600 before changing the FPGA
usb_fallback:
    xor a
    ld (http_fast), a
    ld (http_rc), a                     ; report slow fallback even if AT succeeds
    ret
usb_ret0:
    ld l, 0
usb_exit:
    pop de                              ; out_break
    ld a, (http_break)
    ld (de), a
    ld h, 0
    ret
ENDIF

; ---- String literals ----
str_ciprecvmode1: DEFM "AT+CIPRECVMODE=1", 0
str_ciprecvmode0: DEFM "AT+CIPRECVMODE=0", 0
str_cipstart:     DEFM "AT+CIPSTART=\"TCP\",\"", 0
str_cipsend:      DEFM "AT+CIPSEND=", 0
str_get:          DEFM "GET ", 0
str_http_host:    DEFM " HTTP/1.0\r\nHost: ", 0
str_conn_close:   DEFM "\r\nConnection: close\r\n\r\n", 0
IFDEF NETCHESSZX_NEXT_BANKING
str_ciprecvdata:  DEFM "AT+CIPRECVDATA=2048", 0
ELSE
str_ciprecvdata:  DEFM "AT+CIPRECVDATA=1024", 0
ENDIF
str_cipclose:     DEFM "AT+CIPCLOSE", 0
str_ciprecv_pfx:  DEFM "+CIPRECVDATA", 0
str_http1_dot:    DEFM "HTTP/1.", 0
str_space_200:    DEFM " 200", 0
str_send_ok:      DEFM "SEND OK", 0
str_send_fail:    DEFM "SEND FAIL", 0
str_fail:         DEFM "FAIL", 0
str_error:        DEFM "ERROR", 0
str_closed:       DEFM "CLOSED", 0
str_ok:           DEFM "OK", 0
str_gt:           DEFM ">", 0
IFDEF UPD_NEXT_FETCH
str_at:           DEFM "AT", 0
str_uart_fast:    DEFM "AT+UART_CUR=921600,8,1,0,3", 0
SECTION data_user
str_uart_slow:    DEFM "AT+UART_CUR=115200,8,1,0,"
str_restore_flow: DEFM "3", 0
ENDIF
