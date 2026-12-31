SECTION code_user
INCLUDE "asm/app/board3d_caps.inc"

; Next ROM IM1 requires IY=$5C3A while interrupts are live. Classic now uses a
; resident IM2 frame ISR, but shared live-interrupt code keeps the same IY
; contract. The esxDOS-compatible API preserves IY; every RST 8 site also saves
; it defensively before returning to resident C or pumping the UART.
;
; Fastcall: L = ovl_id, H = entry_id.

PUBLIC _spectrum_overlay_exec
PUBLIC _spectrum_overlay_exec_cached
IFNDEF NETCHESSZX_CLASSIC_BOOT
PUBLIC _spectrum_assets_load
PUBLIC _spectrum_assets_fatal
ENDIF
PUBLIC _spectrum_render_about
PUBLIC _spectrum_render_game_stats
PUBLIC _spectrum_render_chlog
PUBLIC _netchesszx_piece_set_load
PUBLIC ovl_dat_read
PUBLIC _spectrum_overlay_loaded_id
PUBLIC _overlay_code_slot
PUBLIC _overlay_scratch_base
IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC _spxn_overlay_page_table
PUBLIC _spxn_overlay_loader_start
PUBLIC _spxn_overlay_loader_end
PUBLIC _spectrum_spxn_frame_wait
PUBLIC spectrum_spxn_frame_woke
PUBLIC _spxn_rom_held
PUBLIC _spxn_dat_id
PUBLIC spxn_copy_tt_to_page
PUBLIC spxn_read_tt
PUBLIC ovl_spxn_wait_space_up
PUBLIC ovl_spxn_retry_if_space
PUBLIC ovl_spxn_page_total
PUBLIC ovl_filename
ENDIF
PUBLIC _spectrum_overlay_context
PUBLIC ovl_close_overlay_file
PUBLIC ovl_read_chunked
IFNDEF NETCHESSZX_SPECTRANEXT
PUBLIC ovl_esx_open_readonly
PUBLIC ovl_close_fd
ENDIF

EXTERN _spectrum_uart_background_pump
IFDEF NETCHESSZX_CLASSIC_BOOT
EXTERN _spectrum_classic_128k
PUBLIC ovl_bank_load_end
PUBLIC ovl_bank_copy
PUBLIC ovl_piece_cache_ready
PUBLIC ovl_review_ram_capacity
PUBLIC asset_filename
PUBLIC _asset_filename, _asset_tap_known
ENDIF

IFDEF NETCHESSZX_SPECTRANEXT
; The external Spectranext driver and compatibility adapter own the XFS
; handles. Keep these declarations local to the consumer seam so Classic
; remains a pure esxDOS/RST 8 path.
EXTERN _spxn_detect
EXTERN _esx_handle
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
EXTERN _esx_fopen
EXTERN _esx_fread
EXTERN _esx_fclose
EXTERN _spxn_xfs_open_here
EXTERN _spxn_xfs_select_slot0
EXTERN _spxn_dat_bind
EXTERN _spxn_dat_release
EXTERN _spxn_xfs_firmware_probe
EXTERN _spxn_xfs_init
EXTERN _spxn_xfs_fseek24
EXTERN _spectrum_input_frame_tick
EXTERN _spectrum_audio_step
EXTERN asm_z80_push_di
EXTERN asm_z80_pop_ei
ENDIF

_spectrum_overlay_context EQU 0x5FE0
; Payload offsets inside the single TAP; tools/pack_single_tap.py places them.
classic_dat_base EQU 0x7000
classic_ovl_segment EQU 1
classic_ovl_offset EQU 0x2000
_overlay_scratch_base EQU 0x672B
IFDEF NETCHESSZX_SPECTRANEXT
_overlay_code_slot EQU 0x2000
_spxn_overlay_page_table EQU 0x6800
spxn_pagein EQU 0x3FF9
spxn_pageout EQU 0x007C
spxn_push_page_a EQU 0x3E81
spxn_pop_page_a EQU 0x3E84
spxn_set_page_b EQU 0x3E36
spxn_push_page_b EQU 0x3E87
spxn_pop_page_b EQU 0x3E8A
spxn_reserve_page EQU 0x3E9F
spxn_free_page EQU 0x3EA2
spxn_overlay_owner EQU 0x4E
spxn_overlay_stage EQU 0x6820
spxn_overlay_chunk EQU 1150             ; up to spxn_boot_org, with its length
spxn_boot_org EQU 0x6ca0
spxn_overlay_chunk_size EQU spxn_overlay_stage + spxn_overlay_chunk
spxn_dat_fingerprint EQU 0x7dfc
ELSE
_overlay_code_slot EQU 0x6800
ENDIF
ovl_invalid_id EQU 0xff
INCLUDE "overlay_atlas_table.asm"
IFDEF NETCHESSZX_CLASSIC_BOOT
INCLUDE "asm/esxdos/classic_bank_layout.inc"
INCLUDE "asm/esxdos/classic_div_layout.inc"
IF ovl_atlas_count <= classic_review_id
ovl_review_ram_capacity EQU classic_review_capacity
ELSE
ovl_review_ram_capacity EQU 0
ENDIF
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
IF ovl_atlas_page_count > 32
    ERROR "Spectranext page table holds 32 pages"
ENDIF
IFDEF ovl_atlas_cx12_count
INCLUDE "asm/spectrum/computer_spxn_stage.inc"
INCLUDE "cx5_spxn.inc"
EXTERN _computer_cancel
ENDIF
IFDEF NETCHESSZX_ULA_3D
; The ULA 3D kernel is the atlas tail: two pages the preload reserves and
; fills like any other (asm/spectrum/board3d_ula.inc maps them).
PUBLIC c3d_spxn_pages
EXTERN next3d_present
ASSERT ovl_atlas_tail_pages = 2
DEFC c3d_spxn_pages = _spxn_overlay_page_table + ovl_atlas_tail_page
IFDEF ovl_atlas_relac_page
PUBLIC spxn_relac_page_slot
DEFC spxn_relac_page_slot = _spxn_overlay_page_table + ovl_atlas_relac_page
ENDIF
ENDIF
ENDIF
asset_load_addr EQU 0x6001
asset_load_size EQU 1273
asset_piece_offset EQU 889
piece_sprite_set_size EQU 384
about_board_size EQU 5472
IFDEF NETCHESSZX_SPECTRANEXT
about_board_offset EQU asset_load_size
piece_set_extra_offset EQU about_board_offset + about_board_size
ELSE
piece_set_extra_offset EQU asset_load_size
ENDIF
about_ovl_id EQU 12
about_render_entry EQU 0
; The changelog text page is entry 2 of the status (MENU_LOGIC) overlay.
chlog_ovl_id EQU 7
ovl_atlas_fingerprint_offset EQU 124
ovl_atlas_fingerprint_size EQU 4

SECTION bss_user
IFDEF NETCHESSZX_SPECTRANEXT
ORG 0x5B00
; The C variables follow the 1 KB that the loading stage, the MATCH picker,
; the review controller and the CPU game share. main() clears them after the
; assets load, its first call; nothing before that reads or writes one.
SECTION bss_compiler
ORG 0x6C21
SECTION bss_user
ENDIF

ovl_handle:   DEFS 1
ovl_id:       DEFS 1
ovl_entry_id: DEFS 1
ASSERT ovl_entry_id = ovl_id + 1
IFNDEF NETCHESSZX_SPECTRANEXT
ovl_cache_ready: DEFS 1
ENDIF
ovl_file_open: DEFS 1
IFDEF NETCHESSZX_CLASSIC_BOOT
ovl_piece_cache_ready: DEFS 1
; 48K: the boot capsule filled the divMMC cache (ovl_div_slots).
ovl_div_ready: DEFS 1
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
ovl_xfs_ready: DEFS 1
ovl_atlas_file_fingerprint: DEFS ovl_atlas_fingerprint_size
_spxn_rom_held EQU ovl_atlas_file_fingerprint + 3
ELSE
; Reject recursive dispatch before cache/id mutation or overwriting the slot.
ovl_call_active: DEFS 1
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
_spectrum_overlay_loaded_id: DEFS 1
ovl_load_size: DEFS 2
; Retained SHATRANJ.DAT descriptor (fd+1, 0 = none). It must stay inside the
; 0x50 bytes _spectrum_assets_load clears and outside the XFS state/scratch;
; the byte comes from the write-only ovl_atlas_ready this change deleted.
_spxn_dat_id: DEFS 1
ELSE
ovl_load_size: DEFS 2
_spectrum_overlay_loaded_id: DEFS 1

; The CRT stack starts right below the IM2 trampoline (REGISTER_SP=0xfdfc),
; so resident code and BSS grow up to it in one block. The 255 bytes above the
; table (0xff01..0xffff, the unused UDGs) hold buffers the TAP does not load:
; with the boot capsule, line_buf, app_workspace and the STJ2 INFO blocks,
; which the capsule zeroes before main uses them, then the DIRECT receive
; slot, which never relied on zeroing. With the capsule, the second slot
; reuses the dead banner texts in the loaded DAT (asm/spectrum/screen.asm).
IFDEF NETCHESSZX_HIGH_SCRATCH
SECTION bss_high_scratch
ORG 0xff01
IFDEF NETCHESSZX_CLASSIC_BOOT
PUBLIC _line_buf
PUBLIC _app_workspace
PUBLIC _spectrum_stj_info
PUBLIC _spectrum_stj_info_load
PUBLIC _classic_high_zero_end
_line_buf: DEFS 48                      ; SPECTRUM_NET_LINE_MAX (esp_at.c)
_app_workspace: DEFS 67                 ; sizeof(app_workspace_t) (app.c)
_spectrum_stj_info: DEFS 32             ; asm/spectrum/journal.asm
_spectrum_stj_info_load: DEFS 33
_classic_high_zero_end:                 ; the capsule zeroes up to here
ENDIF
PUBLIC _direct_rx_payload
PUBLIC _direct_rx_payload_end
_direct_rx_payload: DEFS 48
IFNDEF NETCHESSZX_CLASSIC_BOOT
PUBLIC _direct_rx_payload2
_direct_rx_payload2: DEFS 48
ENDIF
_direct_rx_payload_end:
ENDIF

; The IM2 table and its trampoline have fixed addresses in the never-loaded
; gap: the TAP does not load this section; frame_clock_init fills it at boot
; (JP frame_clock_isr at 0xfdfd, 257 bytes of 0xfd at 0xfe00) before enabling
; IM2, so any byte on the bus reaches the ISR. Ordinary loader state stays in
; the zeroed TAP. The last two table bytes are the 0xfeff pointer.
SECTION bss_frame_clock_vector
ORG 0xfdfd
PUBLIC _spectrum_frame_clock_vector_jump
PUBLIC _spectrum_frame_clock_vector_table
PUBLIC _spectrum_frame_clock_vector_reservation
_spectrum_frame_clock_vector_jump: DEFS 3
_spectrum_frame_clock_vector_table: DEFS 255
_spectrum_frame_clock_vector_reservation: DEFS 2
SECTION bss_user
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
; These states never overlap: the fingerprint is dead after boot verification,
; and id/entry are dead while their selected overlay is executing.
ovl_spxn_pages_ready EQU ovl_atlas_file_fingerprint
ovl_spxn_page_count EQU _spectrum_overlay_loaded_id
ovl_spxn_current_page EQU ovl_id
ovl_spxn_return_value EQU ovl_id        ; both bytes
ovl_spxn_copy_dst EQU ovl_atlas_file_fingerprint + 1
; Page lengths are preload-only; the mapped overlay's base is call-only.
ovl_spxn_base EQU ovl_load_size
; The copy destination is dead after preload. Keep activity independent of
; ROM visibility, which frame_wait temporarily drops during an overlay call.
ovl_call_active EQU ovl_atlas_file_fingerprint + 2
ENDIF

SECTION code_user

; Fastcall: L = ovl_id, H = entry_id. A nested plain exec leaves the cache
; flag alone and fails in the cached path below.
_spectrum_overlay_exec:
IFNDEF NETCHESSZX_SPECTRANEXT
    ld a, (ovl_call_active)
    or a
    jr nz, _spectrum_overlay_exec_cached
    ld (ovl_cache_ready), a
ENDIF

_spectrum_overlay_exec_cached:
    ld a, (ovl_call_active)
    or a
    jr nz, ovl_exec_nested_fail
    ld (ovl_id), hl

    jr ovl_exec_after_xfs_helper
ovl_exec_nested_fail:
    ld hl, 0
    ret
IFDEF NETCHESSZX_SPECTRANEXT
; Code that only the boot needs loads with the TAP above the loading stage.
; main() clears it, as the cold state of what lives there (lowram_map.h).
SECTION spxn_boot
ORG spxn_boot_org
; HL=ASCIIZ path. Establish cartridge identity and firmware 1.0 before the
; first XFS open; the external adapter intentionally does not repeat
; detection per operation. ovl_xfs_ready: 0 no cartridge, 1 ready, 2 firmware
; older than 1.0 (the fatal screen names it). Opens on the current mount (no
; SETMOUNTPOINT). Return A=compatibility handle with carry clear, or carry set
; on failure.
ovl_xfs_open_readonly:
    ld a, (ovl_xfs_ready)
    dec a
    jr z, ovl_xfs_open
    push hl
    call _spxn_detect
    xor a
    dec l
    jr nz, ovl_xfs_checked
    ld hl, asset_load_addr      ; reply buffer: the DAT has not loaded yet
    call _spxn_xfs_firmware_probe
    ld a, 1
    bit 0, l
    jr z, ovl_xfs_checked
    inc a
ovl_xfs_checked:
    pop hl
    ld (ovl_xfs_ready), a
    dec a
    jr nz, ovl_xfs_open_fail
ovl_xfs_open:
    call _spxn_xfs_open_here
    ld a, (_esx_handle)
    or a
    ret nz
ovl_xfs_open_fail:
    xor a
    ld (_esx_handle), a
    scf
    ret
SECTION code_user
ELSE
; HL=ASCIIZ path. Return A=esxDOS handle with carry clear, or carry set.
ovl_esx_open_readonly:
    push hl
    pop ix
    ld b, 0x01
    ld a, '*'
    push iy
    rst 8
    defb 0x9a
    pop iy
    ret
ENDIF
ovl_exec_after_xfs_helper:

    push ix
    push iy

    call ovl_ensure_loaded
    jp c, ovl_fail
IFDEF NETCHESSZX_SPECTRANEXT
    jp ovl_spxn_call_loaded
ELSE
    jp ovl_call_loaded
ENDIF

IFNDEF NETCHESSZX_CLASSIC_BOOT
IFDEF NETCHESSZX_SPECTRANEXT
SECTION spxn_boot
ENDIF
_spectrum_assets_load:
IFDEF NETCHESSZX_SPECTRANEXT
    ; bss_user is anchored below the TAP CODE block to recover the inactive
    ; printer buffer.  This is the first product call from main, so clear its
    ; complete reserved range before consulting any loader or driver state.
    ld hl, 0x5B00
    ld de, 0x5B01
    ld bc, 0x004F
    xor a
    ld (hl), a
    ldir
    call _spxn_xfs_init
ENDIF
    push ix
    push iy
IFNDEF NETCHESSZX_SPECTRANEXT
    call ovl_close_overlay_file
ENDIF
    ld hl, asset_filename
IFDEF NETCHESSZX_SPECTRANEXT
    ; Launch mount first (direct HTTP(S) start); an installed package lives
    ; on slot 0. The descriptor stays open as the retained resource.
    call ovl_xfs_open_readonly
    jr nc, assets_dat_open
    ld a, (ovl_xfs_ready)
    dec a
    jr nz, assets_fail_release
    call _spxn_xfs_select_slot0
    ld hl, asset_filename
    call ovl_xfs_open_readonly
    jr c, assets_fail_release
assets_dat_open:
    ld a, (_esx_handle)
    ld (_spxn_dat_id), a
ELSE
    call ovl_esx_open_readonly
    jr c, assets_fail
ENDIF
    ld (ovl_handle), a

    ld a, (ovl_handle)
    ld ix, asset_load_addr
    ld bc, asset_load_size
    call ovl_read_chunked
    jr c, assets_fail_close

    call ovl_close
IFDEF NETCHESSZX_SPECTRANEXT
assets_spxn_preload:
    call ovl_spxn_preload_all
    jr nc, assets_spxn_done
    call ovl_spxn_retry_if_space
    jr nc, assets_spxn_preload
    jr assets_fail_release
assets_spxn_done:
    ; The CX5 bridge takes the place of that code. L = 0 is a failed load.
    pop iy
    pop ix
    ld hl, 0x0216                       ; STUDY, SPECTRUM_OVL_STUDY_COMPUTER
    jp _spectrum_overlay_exec_cached
assets_fail_close:
    call ovl_close
    call ovl_spxn_retry_if_space
    jr c, assets_fail_release
    ld hl, 0
    ld de, asset_load_addr
    ld bc, asset_load_size
    call ovl_dat_read
    jr c, assets_fail_release
    jr assets_spxn_preload
assets_fail_release:
    call _spxn_dat_release
    jp assets_fail
SECTION code_user
ENDIF
ENDIF
assets_success:
    pop iy
    pop ix
    ld hl, 1
    ret

IFNDEF NETCHESSZX_SPECTRANEXT
assets_fail_close:
    call ovl_close
ENDIF
assets_fail:
    pop iy
    pop ix
    ld hl, 0
    ret

_netchesszx_piece_set_load:
    ld a, l
    cp 3
    jr c, npsl_index_ok
    xor a
npsl_index_ok:
    push ix
    push iy
    push af
    call ovl_close_overlay_file
    pop af
    add a, a
    ld e, a
    ld d, 0
    ld hl, piece_set_offsets
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
IFDEF NETCHESSZX_CLASSIC_BOOT
    ld a, (ovl_piece_cache_ready)
    or a
    jr z, npsl_sd
    ld a, d                            ; DAT page 3, 4 or 6 is the set's bank
    or classic_cache_home
    ld hl, classic_piece_tail_addr
    ld de, asset_load_addr + asset_piece_offset
    ld bc, piece_sprite_set_size
    ei                                 ; ovl_bank_copy flag 2 owns HALT/DI
    call ovl_bank_copy
    jr assets_success
npsl_sd:
ENDIF
    ex de, hl
    ld de, asset_load_addr + asset_piece_offset
    ld bc, piece_sprite_set_size
    call ovl_dat_read_after_close
    jr nc, assets_success
    jr assets_fail

; Read BC bytes from SHATRANJ.DAT at 16-bit offset HL into DE.
; Returns CF clear on success, CF set on error. Preserves IX/IY.
ovl_dat_read:
    push hl
    push de
    push bc
    call ovl_close_overlay_file
    pop bc
    pop de
    pop hl
ovl_dat_read_after_close:
    push ix
    push iy
IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
    ei
ENDIF
ENDIF
    push de
    push bc
IFDEF NETCHESSZX_SPECTRANEXT
    push hl
odr_spxn_try:
    call _spxn_dat_bind
    ld a, (_esx_handle)
    ld (ovl_handle), a
    ld a, l
    or a
    jr z, odr_spxn_fail
    pop hl
    pop bc
    pop de
    push de
    push bc
    push hl
    push de
    pop ix
    ld a, (ovl_handle)
    call ovl_read_chunked
    jr nc, odr_spxn_ok
odr_spxn_fail:
    call ovl_close
    call ovl_spxn_retry_if_space
    jr c, odr_spxn_fail_pop
    pop hl
    push hl
    jr odr_spxn_try
odr_spxn_ok:
    call ovl_close
    pop hl
    pop bc
    pop de
    pop iy
    pop ix
    or a
    ret
odr_spxn_fail_pop:
    pop hl
    pop bc
    pop de
    jr odr_fail
ELSE
    ld a, h
    add a, classic_dat_base / 256
    ld h, a
    push hl
    ld hl, asset_filename
    call ovl_esx_open_readonly
    pop de
    jr c, odr_fail_pop
    ld (ovl_handle), a
    ld h, a
    ld bc, 0
    ld a, d
    cp classic_dat_base / 256
    rl c
    ld a, h
    ld ix, 0
    ld l, 0
    push iy
    rst 8
    defb 0x9f
    pop iy
    jr c, odr_fail_close_pop
    pop bc
    pop ix
    ld a, (ovl_handle)
    call ovl_read_chunked
    jr c, odr_fail_close
    call ovl_close
    pop iy
    pop ix
    or a
    ret
odr_fail_pop:
    pop bc
    pop de
    jr odr_fail
odr_fail_close_pop:
    pop bc
    pop de
odr_fail_close:
    call ovl_close
ENDIF
odr_fail:
    pop iy
    pop ix
    scf
    ret

piece_set_offsets:
    DW asset_piece_offset
    DW piece_set_extra_offset
    DW piece_set_extra_offset + piece_sprite_set_size
IFDEF NETCHESSZX_CLASSIC_BOOT
; The 128K piece cache pages each set's bank from its DAT offset high byte;
; the boot capsule reads the three sets and MENU_CONFIG's cold slot as one
; contiguous run.
ASSERT piece_set_extra_offset = asset_piece_offset + piece_sprite_set_size
ASSERT ((asset_piece_offset / 256) | classic_cache_home) = classic_cache_bank3
ASSERT ((piece_set_extra_offset / 256) | classic_cache_home) = classic_cache_bank4
ASSERT (((piece_set_extra_offset + piece_sprite_set_size) / 256) | classic_cache_home) = classic_cache_bank6
; The last read loads MENU_CONFIG into bank 7, the largest cache tail.
ASSERT classic_menu_cold_dat = piece_set_extra_offset + piece_sprite_set_size * 2
ASSERT classic_menu_cold_slot >= piece_sprite_set_size
ASSERT ((classic_menu_cold_dat / 256) | classic_cache_home) = classic_menu_cold_bank
ENDIF

IFNDEF NETCHESSZX_CLASSIC_BOOT
IFDEF NETCHESSZX_SPECTRANEXT
SECTION spxn_boot
ENDIF
_spectrum_assets_fatal:
    di
IFDEF NETCHESSZX_SPECTRANEXT
    call _spxn_dat_release
ENDIF
    ; Every cartridge call has paged out again: name the cause on row 0
    ; in the 48K ROM font (0x3D00), bright red on black.
    ld a, 2
    out (254), a
    ld bc, assets_fatal_text
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (ovl_xfs_ready)
    cp 2
    jr nz, assets_fatal_print
    ; Firmware older than 1.0: clear the screen and name the cause instead
    ; of DAT?.
    ld hl, 0x4000
    ld de, 0x4001
    ld bc, 6911
    ld (hl), l
    ldir
    ld bc, assets_firmware_text
assets_fatal_print:
ENDIF
    ld de, 0x4000
assets_fatal_char:
    ld a, (bc)
    add a, a                    ; Z at the NUL
    jr z, assets_fatal_halt
    ld l, a
    ld h, 0x0f
    add hl, hl
    add hl, hl                  ; HL = 0x3C00 + 8 * char
assets_fatal_glyph:
    ld a, (hl)
    ld (de), a
    inc hl
    inc d
    bit 3, d
    jr z, assets_fatal_glyph
    set 4, d                    ; 0x48xx: the cell's attribute at 0x58xx
    ld a, 0x42
    ld (de), a
    ld d, 0x40
    inc e
    inc bc
    jr assets_fatal_char
assets_fatal_halt:
    jr assets_fatal_halt
assets_fatal_text:
    DEFM "DAT?"
    DEFB 0
IFDEF NETCHESSZX_SPECTRANEXT
assets_firmware_text:
    DEFM "FIRMWARE OUTDATED: SEE README"
    DEFB 0
SECTION code_user
ENDIF
ENDIF

_spectrum_render_about:
    ld hl, about_ovl_id + (about_render_entry * 256)
    jr render_about_entry
_spectrum_render_chlog:
    ld hl, chlog_ovl_id + 512
    jr render_about_entry
_spectrum_render_game_stats:
    ld hl, about_ovl_id + 256
render_about_entry:
    jp _spectrum_overlay_exec

ovl_ensure_loaded:
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (ovl_spxn_pages_ready)
    or a
    jr z, ovl_spxn_not_ready
    ld a, (ovl_id)
    cp ovl_atlas_count
    jr nc, ovl_spxn_not_ready
    ld (_spectrum_overlay_loaded_id), a
IFDEF ovl_atlas_cx12_count
    ld e, a
    ld a, (computer_ovl_borrowed)
    or a
    ret z
    jp ovl_spxn_maybe_restore
ELSE
    or a
    ret
ENDIF
ovl_spxn_not_ready:
    scf
    ret
ELSE
    ld a, (ovl_cache_ready)
    or a
    jr z, ovl_load
    ld a, (_spectrum_overlay_loaded_id)
    ld hl, ovl_id
    cp (hl)
    jr nz, ovl_load
    ret
ENDIF

IFNDEF NETCHESSZX_SPECTRANEXT
; One retry for a failed load: the failed attempt closed the file, so the
; second one reopens, seeks and reads again from scratch.
ovl_load:
    call ovl_load_try
    ret nc
ovl_load_try:
    xor a
    ld (ovl_cache_ready), a
IFDEF NETCHESSZX_CLASSIC_BOOT
    ld a, (_spectrum_classic_128k)
    or a
    jp nz, ovl_bank_load
    ld a, (ovl_div_ready)
    or a
    jp nz, ovl_div_load
ovl_load_sd:
ENDIF

    ld a, (ovl_file_open)
    or a
    jr nz, ovl_file_ready
    ld hl, ovl_filename
    call ovl_esx_open_readonly
    jp c, ovl_load_fail
    ld (ovl_handle), a
    ld a, 1
    ld (ovl_file_open), a

ovl_file_ready:
    call ovl_select_atlas_entry
    jp c, ovl_load_fail_close

ovl_read:
    ld a, (ovl_handle)
    ld ix, _overlay_code_slot
    ld bc, (ovl_load_size)
    call ovl_read_chunked
    jr c, ovl_load_fail_close

ovl_read_done:
    ld a, (ovl_id)
    ld (_spectrum_overlay_loaded_id), a
    xor a                               ; NC: success, whatever the bank copy's
    inc a                               ; UART pump left in carry
    ld (ovl_cache_ready), a
    ret

IFDEF NETCHESSZX_CLASSIC_BOOT
; Decision 0010: with 128K paging the boot capsule preloaded every overlay into
; banks 1, 3, 4, 6 and 7, seven 2048-byte slots per bank from 0xC000. Each
; bank also carries the IM2 table and a FRAMES-only ISR above its slots; both
; copy paths mask interrupts across the paged LDIR (+2A/+3 with DI/EI, 128K/+2
; with HALT/DI and I = 0..0xFE). This copy runs from code_home, below 0xC000;
; between the two OUTs it touches only registers, the slot and the paged bank.
SECTION code_home
ovl_bank_load:
    call ovl_atlas_size
    jp c, ovl_load_fail
    ld a, (ovl_id)
    ld hl, ovl_bank_ports - 1
ovl_bank_div:
    inc hl
    sub classic_cache_bank_slots
    jr nc, ovl_bank_div
    ; slot * 8 + 0xc0 after three doublings
    add a, classic_cache_bank_slots + classic_cache_base / classic_cache_slot_size
    add a, a
    add a, a
    add a, a
    ld d, (hl)
    ld h, a
    ld l, 0
    ld a, d
    ld de, _overlay_code_slot
    ld bc, (ovl_load_size)              ; ovl_load_size is above 0xC000
    call ovl_bank_copy
    call _spectrum_uart_background_pump
    jp ovl_read_done

; Private link-only seam: A=7FFD latch, HL=source, DE=destination, BC=count.
; Caller owns EI and a nonzero count; IX/IY/SP and overlay state are untouched.
ovl_bank_copy:
    exx                                 ; port in BC', bank in E', flag in D'
    ld bc, 0x7ffd
    ld e, a
    ld a, (_spectrum_classic_128k)
    ld d, a
    dec a
    jr z, ovl_bank_page                 ; +2A/+3: interrupts stay on
    ; 128K/+2: their ULA crashes when I points at a contended bank (1, 3, 7).
    ; Copy under DI with I = 0, right after a frame interrupt, so the copy
    ; ends before the next one. A preceding divMMC NMI under CONMEM (e.g.
    ; during computer_restore_window or 3D redraw) can return via RET with
    ; IFF1 clear, so re-enable interrupts before HALT.
    ei
    halt
    di
    xor a
    ld i, a
ovl_bank_page:
    out (c), e
    exx
    ldir
    exx
    ld a, classic_cache_home            ; ROM 1, bank 0, as the boot probe left it
    out (c), a
    dec d
    jr z, ovl_bank_restored
    ld a, 0xfe                          ; frame_clock_vector_page
    ld i, a
    ei
ovl_bank_restored:
    exx
    ret
ovl_bank_ports:
    DEFB classic_cache_bank1, classic_cache_bank3, classic_cache_bank4, classic_cache_bank6, classic_cache_bank7
ovl_bank_load_end:
ASSERT classic_cache_slot_size = 2048   ; the three doublings above
IF ovl_atlas_count > classic_cache_slots
    ERROR "the 128K overlay cache holds 35 slots"
ENDIF
SECTION code_user

; C1: on 48K the capsule copied the hot overlays into divMMC banks 11-14.
; Copy the id's image through the CONMEM window at 0x2000, then check the
; bank's signature at ovl_div_sig_addr (its port value, then 'Z'): an NMI that
; drops the mapping, or a bank that is not ours, sends the load to the SD.
; Interrupts stay as the caller left them: the IM2 ISR touches only RAM
; above 0x4000. Code and stack stay in main RAM and the exit is an OUT.
ovl_div_load:
    call ovl_atlas_size
    jp c, ovl_load_sd
    ld a, (ovl_id)
    ld e, a
    ld d, 0
    ld hl, ovl_div_slots
    add hl, de
    ld a, (hl)
    or a
    jp z, ovl_load_sd
    ld c, a
    and 0xf8
    ld h, a
    ld l, d                             ; HL = window slot
    ld a, c
    and 7
    add a, ovl_div_port0                ; A = 0x80 | bank
    ld de, _overlay_code_slot
    ld bc, (ovl_load_size)
    out (ovl_div_port), a
    ldir
    ld hl, (ovl_div_sig_addr)
    cp l
    jr nz, ovl_div_lost
    ld a, h
    cp ovl_div_sig_tag
ovl_div_lost:
    ld a, 0                             ; keeps Z
    out (ovl_div_port), a
    jp nz, ovl_load_sd
    call _spectrum_uart_background_pump
    jp ovl_read_done
ENDIF

ENDIF

IFDEF NETCHESSZX_SPECTRANEXT
; Reject a stale SHATRANJ.OVL before executing any of its offsets.  The build
; fingerprint covers the atlas layout, consumer sources, flags and linked
; cartridge sources, so a partial installation fails closed instead of calling
; an entry from the wrong overlay bytes.
SECTION spxn_boot
ovl_verify_atlas:
    ld a, (ovl_handle)
    ld ix, _overlay_scratch_base
    ld bc, ovl_atlas_fingerprint_offset + ovl_atlas_fingerprint_size
    call ovl_read_chunked
    ret c
    ld hl, _overlay_scratch_base + ovl_atlas_fingerprint_offset
    jp ovl_verify_fingerprint
SECTION code_user
PUBLIC ovl_verify_fingerprint
ovl_verify_fingerprint:                 ; HL = four bytes, CF unless they match
    ld de, ovl_verify_atlas_expected
    ld b, ovl_atlas_fingerprint_size
ovl_verify_atlas_byte:
    ld a, (de)
    cp (hl)
    scf                                 ; keeps Z: a mismatch returns C
    ret nz
    inc hl
    inc de
    djnz ovl_verify_atlas_byte
    or a
    ret
ovl_verify_atlas_expected:
    DEFB ovl_atlas_fingerprint_0, ovl_atlas_fingerprint_1
    DEFB ovl_atlas_fingerprint_2, ovl_atlas_fingerprint_3

SECTION spxn_overlay_backend
ORG 0x6E00
_spxn_overlay_loader_start:

; Verify the packed atlas through the ordinary VFS seam, reserve one cartridge
; SRAM page per logical page image, then stage XFS reads in Spectrum RAM and
; copy them into Page B. ROM READ rejects destinations in the cart window.
; Overlays share logical pages; each is linked at its own base in Page B.
; _spxn_overlay_page_table holds the physical page of each logical page.
ovl_spxn_preload_all:
    xor a
    ld (ovl_spxn_pages_ready), a
    ld (ovl_spxn_page_count), a
    call ovl_close_overlay_file
    ld hl, ovl_filename
    call ovl_xfs_open_readonly
    ret c
    ld a, (_esx_handle)
    ld (ovl_handle), a
    ld a, 1
    ld (ovl_file_open), a
    call ovl_verify_atlas
    jr c, ovl_spxn_preload_fail_allocated
ovl_spxn_preload_loop:
    ld a, (ovl_spxn_page_count)
    cp ovl_atlas_page_count
    jp z, ovl_spxn_preload_done
    ; The verified header in scratch gives this page image's length: 0..4096
    ; (0 reserves the page now and loads its image from SHATRANJ.DAT later).
    add a, a
    ld e, a
    ld d, 0
    ld hl, _overlay_scratch_base + ovl_atlas_page_len_offset
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld (ovl_load_size), hl
    ld de, 0x1001
    or a
    sbc hl, de
    jr nc, ovl_spxn_preload_fail_allocated

    call asm_z80_push_di
    push iy
    call spxn_pagein
    ld a, spxn_overlay_owner
    call spxn_reserve_page
    jr c, ovl_spxn_reserve_fail_paged
    ld (ovl_spxn_current_page), a
    call spxn_pageout
    pop iy
    call asm_z80_pop_ei
    ld hl, _spxn_overlay_page_table
    ld a, (ovl_spxn_page_count)
    ld b, a
    ld a, (ovl_spxn_current_page)
    inc b
    jr ovl_spxn_page_unique_check
ovl_spxn_page_unique_loop:
    cp (hl)
    jr z, ovl_spxn_preload_fail_allocated
    inc hl
ovl_spxn_page_unique_check:
    djnz ovl_spxn_page_unique_loop
    ld (hl), a
    ld hl, ovl_spxn_page_count
    inc (hl)
    call ovl_spxn_copy_page
    jr nc, ovl_spxn_preload_loop
    jr ovl_spxn_preload_fail_allocated

ovl_spxn_reserve_fail_paged:
    call spxn_pageout
    pop iy
    call asm_z80_pop_ei
ovl_spxn_preload_fail_allocated:
    call ovl_close_overlay_file
    ld a, (ovl_spxn_page_count)
    or a
    jr z, ovl_spxn_preload_freed
    call asm_z80_push_di
    push iy
    call spxn_pagein
    ld a, (ovl_spxn_page_count)
    ld b, a
    ld hl, _spxn_overlay_page_table
ovl_spxn_preload_free_loop:
    ld a, (hl)
    push hl
    push bc
    call spxn_free_page
    pop bc
    pop hl
    inc hl
    djnz ovl_spxn_preload_free_loop
    call spxn_pageout
    pop iy
    call asm_z80_pop_ei
ovl_spxn_preload_freed:
    xor a
    ld (ovl_spxn_page_count), a
    scf
    ret

ovl_spxn_preload_done:
    call ovl_close_overlay_file
    jr c, ovl_spxn_preload_fail_allocated
    ld hl, (_overlay_scratch_base + ovl_atlas_page_len_offset)
    ld a, h
    or l
    jr nz, ovl_spxn_preload_ready
    call ovl_spxn_dat_bind_verify
    jr c, ovl_spxn_preload_fail_allocated
    ld hl, ovl_file_open
    inc (hl)
    ld hl, _spxn_overlay_page_table
    ld b, 5
ovl_spxn_dat_loop:
    ld a, (hl)
    ld (ovl_spxn_current_page), a
    push hl
    push bc
    ld a, 0x10
    ld (ovl_load_size + 1), a
    call ovl_spxn_copy_page
    pop bc
    pop hl
    jr c, ovl_spxn_preload_fail_allocated
    inc hl
    djnz ovl_spxn_dat_loop
    call ovl_close_overlay_file
    jr c, ovl_spxn_preload_fail_allocated
ovl_spxn_preload_ready:
    xor a
    ld (ovl_call_active), a
    inc a
    ld (ovl_spxn_pages_ready), a
    or a
    ret

ovl_spxn_copy_page:
    ld hl, _overlay_code_slot
    ld (ovl_spxn_copy_dst), hl
ovl_spxn_copy_loop:
    ld hl, (ovl_load_size)
    ld a, h
    or l
    ret z
    ld bc, spxn_overlay_chunk
    or a
    sbc hl, bc
    jr nc, ovl_spxn_chunk_ready
    add hl, bc
    ld b, h
    ld c, l
    ld hl, 0
ovl_spxn_chunk_ready:
    ld (ovl_load_size), hl
    ld (spxn_overlay_chunk_size), bc
    ld a, (ovl_handle)
    ld ix, spxn_overlay_stage
    call ovl_read_chunked
    ret c

    call asm_z80_push_di
    push iy
    call spxn_pagein
    ld a, (ovl_spxn_current_page)
    call spxn_push_page_b
    ld bc, (spxn_overlay_chunk_size)
    ld hl, spxn_overlay_stage
    ld de, (ovl_spxn_copy_dst)
    ldir
    ld (ovl_spxn_copy_dst), de
    call spxn_pop_page_b
    call spxn_pageout
    pop iy
    call asm_z80_pop_ei
    jr ovl_spxn_copy_loop

ovl_spxn_call_loaded:
ovl_spxn_map:
    di
    call spxn_pagein
    ; ovl_ensure_loaded bounded the id. Save the overlay's base before its
    ; physical page replaces the id; PUSHPAGEB keeps the old page on this stack.
    ld a, (ovl_id)
    ld e, a
    ld d, 0
    ld hl, ovl_atlas_table
    add hl, de
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld (ovl_spxn_base), hl
    ; The build caps logical pages, so the 256-byte aligned list needs no check.
    ld hl, ovl_atlas_page_of
    add hl, de
    ld e, (hl)
    ld d, _spxn_overlay_page_table / 256
    ld a, (de)
    ld (ovl_spxn_current_page), a
    call spxn_push_page_b
    ld a, 1
    ld (_spxn_rom_held), a
    ld (ovl_call_active), a

    ; Byte 0 at the base is the entry count; absolute entry words follow.
    ld hl, (ovl_spxn_base)
    ld a, (ovl_entry_id)
    cp (hl)
    jr nc, ovl_spxn_bad_entry
    inc hl
    ld e, a
    ld d, 0
    add hl, de
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld bc, ovl_spxn_return
    push bc
    push de
    ld de, _spectrum_overlay_context
    ld h, d
    ld l, e
    di
    ret

ovl_spxn_bad_entry:
    ld hl, 0
ovl_spxn_return:
    ld (ovl_spxn_return_value), hl
    di
    call spxn_pop_page_b
    xor a
    ld (_spxn_rom_held), a
    call spxn_pageout
    pop iy
    xor a
    ld (ovl_call_active), a
    pop ix
    ei
    ld hl, (ovl_spxn_return_value)
    ret

; Called by spectrum_frame_wait.  While an overlay owns Page B, expose the
; Spectrum ROM only for HALT/IM1 and the resident input and audio ticks, then
; restore the exact overlay page before returning.
_spectrum_spxn_frame_wait:
    push ix
    push iy
    push af
    push bc
    push de
    push hl
    ld a, (_spxn_rom_held)
    or a
    jr z, ovl_spxn_frame_plain
    di
    xor a
    ld (_spxn_rom_held), a
    call spxn_pageout
    ld a, 1
    jr ovl_spxn_frame_marker
ovl_spxn_frame_plain:
    xor a
ovl_spxn_frame_marker:
    push af
    ld iy, 0x5C3A
    ei
    halt
    call spectrum_spxn_frame_woke
    pop af
    or a
    jr z, ovl_spxn_frame_done
    di
    call spxn_pagein
    ld a, (ovl_spxn_current_page)
    call spxn_set_page_b
    ld a, 1
    ld (_spxn_rom_held), a
ovl_spxn_frame_done:
    pop hl
    pop de
    pop bc
    pop af
    pop iy
    pop ix
    ret

_spxn_overlay_loader_end:
SECTION code_user
spectrum_spxn_frame_woke:
    call _spectrum_input_frame_tick
    call _spectrum_audio_step
IFDEF NETCHESSZX_ULA_3D
    call next3d_present
ENDIF
    ret

; Wait until SPACE ($7FFE bit 0) is released so TNFS ROM ($22CB) does not
; abort LSEEK/READ. Preserves BC, DE, HL, IX, IY. Uses _spectrum_spxn_frame_wait
; when an overlay holds cartridge Page B so IM 1 never vectors into flash $0038.
ovl_spxn_wait_space_up:
    ld a, 0x7f
    in a, (0xfe)
    rra
    ret c
    ld a, (_spxn_rom_held)
    or a
    jr nz, ovl_spxn_wait_space_held
    ei
    halt
    jr ovl_spxn_wait_space_up
ovl_spxn_wait_space_held:
    call _spectrum_spxn_frame_wait
    jr ovl_spxn_wait_space_up
; If SPACE ($7FFE bit 0) is held, wait for release and return CF=0 (retry).
; Otherwise return CF=1 (real failure). Preserves HL, DE, BC, IX, IY.
ovl_spxn_retry_if_space:
    ld a, 0x7f
    in a, (0xfe)
    rra
    ret c
    call ovl_spxn_wait_space_up
    or a
    ret

ovl_spxn_page_total:
    DEFB ovl_atlas_page_count

; Read BC bytes from active _esx_handle into TT staging (0xE500).
; Out: CF=0 ok (BC preserved), CF=1 error. Preserves IX, IY.
spxn_read_tt:
    push ix
    ld a, (_esx_handle)
    ld ix, 0xe500
    call ovl_read_chunked
    pop ix
    ret

; Copy BC bytes (1..4096) from TT staging (0xE500) to cartridge SRAM page A
; mapped in Page A (0x1000). Runs unpaged (cart OUT, IM1, EI). Preserves IX, IY.
spxn_copy_tt_to_page:
    push iy
    push af
    push bc
    di
    call spxn_pagein
    pop bc
    pop af
    call spxn_push_page_a
    ld hl, 0xe500
    ld de, 0x1000
    ldir
    call spxn_pop_page_a
    call spxn_pageout
    pop iy
    ei
    ret

IFDEF ovl_atlas_cx12_count
PUBLIC ovl_spxn_restore_all_borrowed
PUBLIC ovl_atlas_cx12_offsets
ASSERT spxn_eng_p1 = spxn_eng_p0 + 1
ASSERT ovl_atlas_cx12_lengths = ovl_atlas_cx12_offsets + ovl_atlas_cx12_count * 2

; Check whether ovl_id (in E) lives in a currently borrowed CX1.2 page (P5..P10).
; Runs in ovl_ensure_loaded before PAGEIN (cart OUT, IM1, EI, IX/IY saved by caller).
; Calls spxn_ovl_restore_page staged in ROWS tail (0x6B59) while GAME: CPU owns it.
ovl_spxn_maybe_restore:
    ld d, 0
    ld hl, ovl_atlas_page_of
    add hl, de
    ld a, (hl)
    sub ovl_atlas_cx12_first
    ccf
    ret nc                              ; page < 5 -> CF=0
    cp ovl_atlas_cx12_count
    ret nc                              ; page >= 11 -> CF=0
    ld b, a                             ; B = idx (0..5)
    inc a
    ld c, 0
    scf
osmr_sh:
    rl c
    dec a
    jr nz, osmr_sh                      ; C = 1 << idx
    ld a, (computer_ovl_borrowed)
    and c
    ret z                               ; not borrowed -> CF=0
    push bc
    call _computer_cancel
    pop bc
    ; Golden invariant: point bank 0 Page B at Engine Page 0 (0x2892 = 0xDD33 != "S8")
    ; whenever any P5..P10 page is un-borrowed so nnc_root exits immediately.
    ld a, (spxn_eng_p0)
    ld (spxn_net_pages + 1), a
    ; Evicting P9 (4 KiB cache) keeps net weights intact; evicting a net page
    ; invalidates only an active net phase (0..5), never slot 6 or fallback (0xFE).
    ld a, b
    cp ovl_atlas_cx12_cache_page - ovl_atlas_cx12_first
    jr z, osmr_restore
    ld a, (computer_net_phase)
    cp 6
    jr nc, osmr_restore
    ld a, 0xff
    ld (computer_net_phase), a
osmr_restore:
    jp spxn_cpu_io_base + spxn_ovl_restore_at

; Restore all currently borrowed P5..P10 pages from 0:SHATRANJ.OVL.
; Clears each bit only on full success so BREAK retries only remaining pages.
; Preserves IX, IY (spxn_read_tt preserves IX).
ovl_spxn_restore_all_borrowed:
    ld b, 0
    ld c, 1
osrab_loop:
    ld a, (computer_ovl_borrowed)
    and c
    jr z, osrab_next
    push bc
    call spxn_cpu_io_base + spxn_ovl_restore_at
    pop bc
    ret c
osrab_next:
    sla c
    inc b
    ld a, b
    cp ovl_atlas_cx12_count
    jr nz, osrab_loop
    or a
    ret
ENDIF
ENDIF

; A=handle, IX=destination, BC=length. Classic reads the whole length with one
; F_READ and drains the polling UART once afterwards: the pump never runs inside
; a synchronous RST 8, where the required CTS flow control holds the ESP, as it
; already does for F_OPEN and F_SYNC. Returns the original length in BC, CF on
; error or short read; IX is not preserved. The handle is mirrored in
; ovl_handle because esxDOS may clobber A.
ovl_read_chunked:
IFDEF NETCHESSZX_SPECTRANEXT
    ld (ovl_handle), a
    ld (_esx_handle), a
    call ovl_spxn_wait_space_up
    push bc
    push ix
    pop hl
    ld (_esx_buf), hl
    ld (_esx_count), bc
    call _esx_fread
    pop bc
    ld hl, (_esx_result)
    or a
    sbc hl, bc
    ret z
    scf
    ret
ELSE
    ld (ovl_handle), a
    ld a, b
    or c
    ret z
    ld a, (ovl_handle)
    push bc
    push iy
    rst 8
    defb 0x9d
    pop iy
    pop de
    jr c, ovl_read_fail
    ld h, b
    ld l, c
    sbc hl, de
    jr nz, ovl_read_fail
    push de
    call _spectrum_uart_background_pump
    pop bc
    or a
    ret
ovl_read_fail:
    ld b, d
    ld c, e
    scf
    ret
ENDIF

IFNDEF NETCHESSZX_SPECTRANEXT
ovl_load_fail_close:
    call ovl_close_overlay_file

ovl_load_fail:
    xor a
    ld (ovl_cache_ready), a
    ld a, ovl_invalid_id
    ld (_spectrum_overlay_loaded_id), a
    scf
    ret
ENDIF

ovl_call_loaded:
IFNDEF NETCHESSZX_SPECTRANEXT
    ld a, (ovl_entry_id)
    ld hl, _overlay_code_slot
    cp (hl)
    jr nc, ovl_fail
    add a, a
    jr c, ovl_fail
    ld e, a
    ld d, 0
    ld hl, _overlay_code_slot + 1
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)

    push de
    ex de, hl
    ld de, _overlay_code_slot
    or a
    sbc hl, de
    jr c, ovl_bad_entry
    ld de, (ovl_load_size)
    or a
    sbc hl, de
    jr nc, ovl_bad_entry
    pop de
    pop iy
    pop ix
    ld a, 1
    ld (ovl_call_active), a
    ; C fastcall entries need the context in HL; native ASM entries use DE.
    ; Stack the target so both registers can carry the same context pointer.
    ld bc, ovl_return
    push bc
    push de
    ld de, _spectrum_overlay_context
    ld h, d
    ld l, e
    ; Overlay entry starts under DI and ovl_return enables interrupts.
    ; Overlay callees may re-enable interrupts (for example via frame_wait), so
    ; this is not a whole-overlay DI guarantee.
    di
    ret

ovl_return:
    xor a
    ld (ovl_call_active), a
    ei
    ret

ovl_bad_entry:
    pop de
    jr ovl_fail
ENDIF

ovl_fail:
IFNDEF NETCHESSZX_SPECTRANEXT
    xor a
    ld (ovl_cache_ready), a
ENDIF
    jp assets_fail

IFNDEF NETCHESSZX_SPECTRANEXT
ovl_select_atlas_entry:
    call ovl_atlas_size
    ret c
    ld a, d
    add a, classic_ovl_offset / 256
    ld d, a
    ld bc, classic_ovl_segment
    ld a, (ovl_handle)
    ld ix, 0
    ld l, 0
    push iy
    rst 8
    defb 0x9f
    pop iy
    ret

; Validate ovl_id and set ovl_load_size; DE = file offset, CF on a bad entry.
ovl_atlas_size:
    ld a, (ovl_id)
    cp ovl_atlas_count
    jr nc, ovl_select_bad
    add a, a
    ld e, a
    ld d, 0
    ld hl, ovl_atlas_table
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    or a
    sbc hl, de
    ld (ovl_load_size), hl
    ; 1..2048 maps to 0..2047. Zero wraps to 0xffff.
    dec hl
    ld a, h
    cp 8
    ccf
    ret
ovl_select_bad:
    scf
    ret
ENDIF

ovl_close_overlay_file:
    ld a, (ovl_file_open)
    or a
    ret z
    call ovl_close
IFDEF NETCHESSZX_SPECTRANEXT
    ret c
ENDIF
    ld a, 0
    ld (ovl_file_open), a
    ret

ovl_close:
    ld a, (ovl_handle)
IFDEF NETCHESSZX_SPECTRANEXT
    ld (_esx_handle), a
    call _esx_fclose
    ld a, l
    or a
    ret z
    scf
    ret
ELSE
ovl_close_fd:
    push ix
    push iy
    rst 8
    defb 0x9b
    pop iy
    pop ix
    ret
ENDIF

IFDEF NETCHESSZX_SPECTRANEXT
SECTION spxn_boot
asset_filename:
    DEFM "SHATRANJ.DAT"
    DEFB 0
; Bind retained SHATRANJ.DAT at 0x7DFC, verify its 4-byte atlas fingerprint,
; and leave the borrow open at 0x7E00 (borrowed pages 0..4). CF on error.
ovl_spxn_dat_bind_verify:
    ld hl, spxn_dat_fingerprint
    call _spxn_dat_bind
    ld a, (_esx_handle)
    ld (ovl_handle), a
    dec l
    jr nz, spxn_dat_verify_fail
    ld ix, spxn_overlay_stage
    ld bc, 4
    call ovl_read_chunked
    jr c, spxn_dat_verify_fail
    ld hl, spxn_overlay_stage
    call ovl_verify_fingerprint
    ret nc
spxn_dat_verify_fail:
    call ovl_close
    scf
    ret
SECTION code_user
ENDIF

IFDEF NETCHESSZX_CLASSIC_BOOT
ovl_filename:
asset_filename:
_asset_filename:
    DEFM "SHATRANJ.TAP"
    DEFB 0
_asset_tap_known:
    DEFB 0                     ; fallback name alone never authorizes an update
ELSE
ovl_filename:
    DEFM "SHATRANJ.OVL"
    DEFB 0
IFNDEF NETCHESSZX_SPECTRANEXT
asset_filename:
    DEFM "SHATRANJ.DAT"
    DEFB 0
ENDIF
ENDIF
