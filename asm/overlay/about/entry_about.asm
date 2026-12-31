SECTION code_user

PUBLIC _about_render_ovl_entry
PUBLIC _game_stats_render_ovl_entry
PUBLIC _about_update_toggle_ovl_entry

IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/next/extension_bank_layout.asm"

    DEFB 3
    DW _about_render_ovl_entry
    DW _game_stats_render_ovl_entry
    DW _about_update_toggle_ovl_entry

; The banking Next build owns a separate Layer 2 About image. Keep only a
; valid atlas entry; the loader never calls this ZX renderer.
_about_render_ovl_entry:
    ld hl, 0
    ret

ELSE

EXTERN ovl_close_overlay_file
EXTERN ovl_read_chunked
EXTERN pixel_down_hl

IFDEF NETCHESSZX_SPECTRANEXT
EXTERN _spxn_dat_bind
EXTERN _esx_fclose
EXTERN _esx_handle
ELSE
EXTERN asset_filename
ENDIF

about_row_bytes EQU 32
about_chunk_rows EQU 14
about_chunk_bytes EQU 448
about_tail_rows EQU 12
about_tail_bytes EQU 384
about_pixel_chunks EQU 10
about_attr_tail_rows EQU 5
about_attr_tail_bytes EQU 160
; The band covers screen rows 3-21: scene, one blank row and the key hint.
about_board_top_y EQU 24
; ULA address of that row: top third, scan 0.
about_pixel_base EQU 0x4000 + about_board_top_y * 4
about_board_attr_top EQU 3
about_board_attr_rows EQU 19
about_attr_bytes EQU about_board_attr_rows * about_row_bytes
about_attr_base EQU 0x5800 + (about_board_attr_top * about_row_bytes)
; Transient DAT buffer: reuse the inactive MQTT packet, overlay scratch and
; timer-roll tail while this overlay owns execution. The GUI completes any
; live roll before entering ABOUT.
IFDEF NETCHESSZX_NEXT_BANKING
about_input EQU 0x3B2B
ELSE
IFDEF NETCHESSZX_SPECTRANEXT
about_payload_offset EQU 1273
about_input EQU 0x662B
about_input_size EQU 448
ELSE
; Classic puts the two alternate piece sets and MENU_CONFIG's cold block
; before the packed About payload, making their seek offsets independent of
; the compression ratio. Each ZX0 stream expands in-place at about_input; the
; directory lives above the largest output and the compressor-proven overlap
; margin.
INCLUDE "asm/esxdos/classic_bank_layout.inc"
about_payload_offset EQU 2512
ASSERT about_payload_offset = classic_menu_cold_dat + classic_menu_cold_slot
about_directory_bytes EQU 26
about_zx0_delta EQU 3
about_input EQU 0x6616
about_directory EQU about_input + about_chunk_bytes + about_zx0_delta
about_input_size EQU 477
ENDIF
ENDIF

    DEFB 3
    DW _about_render_ovl_entry
    DW _game_stats_render_ovl_entry
    DW _about_update_toggle_ovl_entry

_about_render_ovl_entry:
    push ix
    push iy
    ; The dispatcher enters under DI. Classic's resident IM2 handler remains
    ; reachable while DivMMC owns the ROM window; Next retains ROM IM1.
IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
    ei
ENDIF

ENDIF
    call ovl_close_overlay_file
IFDEF NETCHESSZX_SPECTRANEXT
    ; Borrow the DAT descriptor the loader retained and seek to the payload;
    ; about_close then only detaches it. A failed bind closes harmlessly.
    ld hl, about_payload_offset
    call _spxn_dat_bind
    ld a, l
    or a
    jp z, about_fail_close
ELSE
    ld ix, asset_filename
    ld b, 0x01
    ld a, '*'
    push iy
    rst 8
    defb 0x9a
    pop iy
    jp c, about_fail
    ld (about_handle), a

    ld de, 0x7000 + about_payload_offset ; DAT base in the single TAP
    ld bc, 0
    ld ix, 0
    ld l, 0
    push iy
    rst 8
    defb 0x9f
    pop iy
    jr c, about_fail_close
ENDIF

IFNDEF NETCHESSZX_SPECTRANEXT
    ld ix, about_directory
    ld bc, about_directory_bytes
    ld a, (about_handle)
    call ovl_read_chunked
    jr c, about_fail_close
    ld hl, about_directory
    ld (about_directory_cursor), hl
ENDIF

    ; Zero the band's attributes before copying pixels: the payload paints
    ; pixels top-down while attributes arrive last, so the live board's
    ; colours would otherwise bleed through the reveal. On black the scene
    ; appears hidden, then the two attribute chunks unroll its colours.
    ld hl, about_attr_base
    ld (hl), 0
    ld d, h
    ld e, l
    inc de
    ld bc, about_attr_bytes - 1
    ldir

    ld hl, about_pixel_base
    ld (about_dst), hl
    ld a, about_pixel_chunks
    ld (about_chunks_left), a
about_pixel_chunk_loop:
    ld bc, about_chunk_bytes
    call about_read_input
    ld b, about_chunk_rows
    call about_copy_pixels
    ld a, (about_chunks_left)
    dec a
    ld (about_chunks_left), a
    jr nz, about_pixel_chunk_loop

    ld bc, about_tail_bytes
    call about_read_input
    ld b, about_tail_rows
    call about_copy_pixels

    ld bc, about_chunk_bytes
    call about_read_input
    ld de, about_attr_base
    ld bc, about_chunk_bytes
    ldir
    ld bc, about_attr_tail_bytes
    call about_read_input
    ld de, about_attr_base + about_chunk_bytes
    ld bc, about_attr_tail_bytes
    ldir

about_ok:
    call about_close
    pop iy
    pop ix
    ld hl, 1
    ret

about_fail_close:
    call about_close
about_fail:
    pop iy
    pop ix
    ld hl, 0
    ret

; HL=source, B=row count; about_dst is the next row's ULA address.
about_copy_pixels:
    ld de, (about_dst)
about_copy_pixels_loop:
    push bc
    push de
    ld bc, about_row_bytes
    ldir
    ex (sp), hl
    call pixel_down_hl
    ex de, hl
    pop hl
    pop bc
    djnz about_copy_pixels_loop
    ld (about_dst), de
    ret

; BC=expanded bytes. Returns HL=about_input; any failure leaves the entry
; through about_fail_close instead of returning.
about_read_input:
IFDEF NETCHESSZX_SPECTRANEXT
    ld ix, about_input
    ld a, (_esx_handle)
    call ovl_read_chunked
ELSE
    ; Place the packed stream so its last byte remains about_zx0_delta
    ; bytes above the last output byte during forward decode.
    push bc
    ld hl, (about_directory_cursor)
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    ld (about_directory_cursor), hl
    ld a, b
    or c
    pop de
    jr z, about_read_fail
    ld (about_output_left), de
    ld h, d
    ld l, e
    or a
    sbc hl, bc
    jr c, about_read_fail
    ld hl, about_input + about_zx0_delta
    add hl, de
    or a
    sbc hl, bc
    push hl
    push hl
    pop ix
    ld a, (about_handle)
    call ovl_read_chunked
    pop hl
    jr c, about_read_fail
    ld de, about_input
    call about_dzx0_standard
ENDIF
    ld hl, about_input
    ret nc
about_read_fail:
    pop hl                      ; drop the caller's return
    jr about_fail_close

IFNDEF NETCHESSZX_SPECTRANEXT
; Classic ZX0 standard decoder by Einar Saukas, with bounded output.
; HL=source, DE=destination; uses main registers plus A' and preserves IX/IY.
about_dzx0_standard:
    ld bc, 0xffff
    push bc
    inc bc
    ld a, 0x80
about_dzx0_literals:
    call about_dzx0_elias
    call about_dzx0_check_room
    jr c, about_dzx0_overflow
    ldir
    add a, a
    jr c, about_dzx0_new_offset
    call about_dzx0_elias
about_dzx0_copy:
    call about_dzx0_check_room
    jr c, about_dzx0_overflow
    ex (sp), hl
    push hl
    add hl, de
    ldir
    pop hl
    ex (sp), hl
    add a, a
    jr nc, about_dzx0_literals
about_dzx0_new_offset:
    call about_dzx0_elias
    ex af, af'
    pop af
    xor a
    sub c
    ret z
    ld b, a
    ex af, af'
    ld c, (hl)
    inc hl
    rr b
    rr c
    push bc
    ld bc, 1
    call nc, about_dzx0_elias_backtrack
    inc bc
    jr about_dzx0_copy
about_dzx0_overflow:
    pop bc                      ; discard the saved last offset
    scf
    ret
about_dzx0_check_room:
    push af
    push hl
    ld a, b
    or c
    jr z, about_dzx0_no_room
    ld hl, (about_output_left)
    or a
    sbc hl, bc
    jr c, about_dzx0_no_room
    ld (about_output_left), hl
    pop hl
    pop af
    or a
    ret
about_dzx0_no_room:
    pop hl
    pop af
    scf
    ret
about_dzx0_elias:
    inc c
about_dzx0_elias_loop:
    add a, a
    jr nz, about_dzx0_elias_skip
    ld a, (hl)
    inc hl
    rla
about_dzx0_elias_skip:
    ret c
about_dzx0_elias_backtrack:
    add a, a
    rl c
    rl b
    jr about_dzx0_elias_loop
ENDIF

IFDEF NETCHESSZX_SPECTRANEXT
defc about_close = _esx_fclose
ELSE
about_close:
    ld a, (about_handle)
    push iy
    rst 8
    defb 0x9b
    pop iy
    ret

about_handle: DEFB 0
ENDIF
about_dst: DEFW 0
about_chunks_left: DEFB 0
IFNDEF NETCHESSZX_SPECTRANEXT
about_directory_cursor: DEFW 0
about_output_left: DEFW 0
ENDIF

ENDIF

_game_stats_render_ovl_entry:                  ; falls into gs_render_page
INCLUDE "asm/overlay/about/game_stats_render.asm"

; ABOUT entry 2: in-game INFO -> UPDAT toggle for boot-check flag (SHATNOUP).
; Runs entirely in overlay RAM so CX5 borrowed RAM (Classic 0x9000..0xB5FF)
; stays untouched during CPU games.
_about_update_toggle_ovl_entry:
IFDEF NETCHESSZX_UPDATE_ENABLED
IF NETCHESSZX_UPDATE_ENABLED
    EXTERN _spectrum_gui_notify_persistent
    EXTERN _spectrum_input_poll_event
    EXTERN _spectrum_input_flush_until_release
    EXTERN _spectrum_uart_background_pump
    push ix
    push iy
IFNDEF NETCHESSZX_SPECTRANEXT
    ei
ENDIF
IFNDEF NETCHESSZX_NEXT_BANKING
    call ovl_close_overlay_file
ENDIF
    ld b, 0x01                          ; FA_READ
    call aut_esx_open
    ld d, 0                             ; D = 0 -> SHATNOUP absent (enabled)
    jr c, aut_have_state
    call aut_esx_close
    ld d, 1                             ; D = 1 -> SHATNOUP present (disabled)
aut_have_state:
    push de
    ld a, d
    or a
    ld hl, aut_str_disable
    jr z, aut_prompt
    ld hl, aut_str_enable
aut_prompt:
    call _spectrum_gui_notify_persistent
    call _spectrum_input_flush_until_release
aut_wait:
    call _spectrum_input_poll_event
    ld a, l
    or a
    jr nz, aut_key
    call aut_pump_frame
    jr aut_wait
aut_key:
    cp 'y'
    jr z, aut_yes
    cp 'Y'
    jr z, aut_yes
    cp 'n'
    jr z, aut_clear
    cp 'N'
    jr z, aut_clear
    cp 0x8a                             ; BREAK
    jr nz, aut_wait
aut_clear:
    pop de
aut_done_msg:
    ld hl, aut_str_empty
    call _spectrum_gui_notify_persistent
    pop iy
    pop ix
    ret
aut_yes:
    pop de
    ld a, d
    or a
    jr nz, aut_enable
    ld b, 0x0e                          ; FA_WRITE | FA_CREATE_AL
    call aut_esx_open
    jr c, aut_done_msg
    call aut_esx_close
    ld hl, aut_str_disabled
    jr aut_confirm
aut_enable:
    ld ix, aut_no_upd_name
    ld a, '*'
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    push iy
    rst 8
    defb 0xAD                           ; F_UNLINK
    pop iy
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    jr c, aut_done_msg
    ld hl, aut_str_enabled
aut_confirm:
    call _spectrum_gui_notify_persistent
    ld b, 35
aut_pause:
    push bc
    call aut_pump_frame
    pop bc
    djnz aut_pause
    jr aut_done_msg

aut_pump_frame:
    call _spectrum_frame_wait
    jp _spectrum_uart_background_pump

aut_esx_open:
    ld ix, aut_no_upd_name
    ld a, '*'
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    push iy
    rst 8
    defb 0x9A                           ; F_OPEN
    pop iy
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    ret

aut_esx_close:
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    push iy
    rst 8
    defb 0x9B                           ; F_CLOSE
    pop iy
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    ret

aut_no_upd_name:  DEFM "SHATNOUP", 0
aut_str_disable:  DEFM "DISABLE BOOT UPDATE? Y/N", 0
aut_str_enable:   DEFM "ENABLE BOOT UPDATE? Y/N", 0
aut_str_disabled: DEFM "BOOT UPDATE DISABLED", 0
aut_str_enabled:  DEFM "BOOT UPDATE ENABLED", 0
aut_str_empty:    DEFB 0
ELSE
    ret
ENDIF
ELSE
    ret
ENDIF
