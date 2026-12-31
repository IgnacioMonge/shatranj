; Classic-only cold boot code.  The TAP loads this capsule into the overlay
; slot before the resident image; CONFIG may overwrite it after main starts.

SECTION code_boot
ORG 0x6800

INCLUDE "classic_boot_defs.asm"
INCLUDE "ui_layout.inc"
INCLUDE "asm/ula3d/board3d_ula_contract.inc"
INCLUDE "asm/esxdos/classic_dat.inc"

; IM2 table at page*256 filled with page-1: any bus byte reads pointer
; (page-1)*0x0101, where a JP to the resident ISR lives (same rule as
; frame_clock.asm).
classic_boot_im2_table EQU frame_clock_vector_page * 256
classic_boot_im2_fill EQU frame_clock_vector_page - 1
classic_boot_im2_jump EQU classic_boot_im2_fill * 0x0101
ASSERT frame_clock_vector_pointer = classic_boot_im2_table + 0xff

; Payload offsets inside the single TAP; tools/pack_single_tap.py places them.
classic_dat_base EQU 0x7000
classic_ovl_segment EQU 1
classic_ovl_offset EQU 0x2000

PUBLIC _spectrum_assets_load
PUBLIC _spectrum_assets_fatal
PUBLIC _spectrum_frame_clock_init
PUBLIC _spectrum_app_tick_init

_spectrum_assets_load:
    push ix
    push iy
    call ovl_close_overlay_file
    call boot_find_tap
    ld de, classic_dat_base
    call boot_open_dat
    jr c, boot_assets_fail

    ld a, (ovl_handle)
    ld ix, asset_load_addr
    ld bc, asset_load_size
    call ovl_read_chunked
    jr c, boot_assets_fail_close

    call ovl_close
    ld hl, asset_load_addr + classic_dat_fp_offset
    call cbp_check_fp
    jp z, boot_assets_ok
boot_assets_fail:
    jp assets_fail
boot_assets_fail_close:
    jp assets_fail_close

; Fixed 15-byte slot: prepare the table fill, finish in the tail routine.
_spectrum_frame_clock_init:
    di
    ld hl, classic_boot_im2_table
    ld (hl), classic_boot_im2_fill
    ld de, classic_boot_im2_table + 1
    ld bc, 256
    jp classic_boot_im2_install

_spectrum_app_tick_init:
    ld hl, (frame_clock_frames)
    ld (_last_frame_count), hl
    ret

ASSERT _spectrum_frame_clock_init - _spectrum_assets_load = 51
ASSERT _spectrum_app_tick_init - _spectrum_assets_load = 66

_spectrum_assets_fatal:
    di
    ld a, 2
    out (254), a
    ld hl, assets_fatal_bitmap
assets_fatal_draw:
    push hl
    call loading_hide
    pop hl
    ld de, 0x4000
    ld b, 8
assets_fatal_row:
    push bc
    ld b, 4
assets_fatal_col:
    ld a, (hl)
    ld (de), a
    inc hl
    inc e
    djnz assets_fatal_col
    ld a, e
    sub 4
    ld e, a
    inc d
    pop bc
    djnz assets_fatal_row
    ld hl, 0x5800
    ld a, 0x42
    ld b, 4
assets_fatal_attr:
    ld (hl), a
    inc hl
    djnz assets_fatal_attr
assets_fatal_halt:
    jr assets_fatal_halt

assets_fatal_bitmap:
    DEFB 0xf8,0x38,0xfe,0x7c
    DEFB 0x84,0x44,0x10,0x82
    DEFB 0x82,0x82,0x10,0x02
    DEFB 0x82,0xfe,0x10,0x0c
    DEFB 0x82,0x82,0x10,0x10
    DEFB 0x84,0x82,0x10,0x00
    DEFB 0xf8,0x82,0x10,0x10
    DEFB 0x00,0x00,0x00,0x00

ASSERT _spectrum_assets_fatal - _spectrum_assets_load = 73

; Define the atlas count before evaluating the optional bank-6 cache guard.
INCLUDE "overlay_atlas_table.asm"
INCLUDE "asm/esxdos/classic_bank_layout.inc"
INCLUDE "asm/esxdos/classic_div_layout.inc"
ASSERT ovl_atlas_count <= classic_cache_slots

; Destroys AF, BC, DE and HL.
classic_boot_im2_install:
    ldir                                ; DE = table + 257, B = 0
    ; The high BSS above the table is not in the TAP: zero what relied on the
    ; TAP's zeros (line_buf, app_workspace, STJ2 INFO) before main uses it.
    ld h, d
    ld l, e
    inc de
    ld (hl), b
    ld bc, _classic_high_zero_end - classic_boot_im2_table - 258
    ldir
    xor a                               ; I off contended RAM while the probe
    ld i, a                             ; and preload page banks (128K ULA)
    call classic_boot_probe_128k
    call classic_boot_preload
    call classic_boot_load_3d
    call classic_boot_div_preload
    call classic_boot_banner
    ld a, 0xc3                          ; JP nn
    ld (classic_boot_im2_jump), a
    ld hl, classic_boot_frame_clock_isr
    ld (classic_boot_im2_jump + 1), hl
    ld a, frame_clock_vector_page
    ld i, a
    im 2
    ei
    ret

; Decision 0010: set _spectrum_classic_128k to 1 on a +2A/+3 and to 2 on a
; 128K or grey +2 when 0x7FFD pages RAM, 0 otherwise.
; Runs under DI from below 0xC000 and uses no stack while bank 1 hides the
; top 16K, which holds the flag, the stack and the IM2 table. Bank 1 never
; aliases live memory (banks 2 and 5 would). Ends on ROM 1 (ROM 3 on a
; +2A/+3), bank 0, normal screen, unlocked; a 48 BASIC lock ignores the
; writes. Assumes the loader
; left bank 0 at 0xC000, as ROM, 128 BASIC and esxDOS loaders do. Destroys
; AF, BC, DE and HL.
ASSERT _spectrum_classic_128k >= 0xc000
classic_boot_probe_128k:
    ld hl, _spectrum_classic_128k
    ld (hl), 0
    ld bc, 0x7ffd
    ld a, 0x11                          ; ROM 1, bank 1
    out (c), a
    ld (hl), 1                          ; lands in bank 1 if paging works
    dec a                               ; ROM 1, bank 0
    out (c), a
    ld a, (hl)
    xor 1                               ; the 0 survived: 128K
    ld (hl), a
    ret z
    ; The 128K/+2 ULA crashes when I points at a contended bank; the +2A/+3
    ; gate array does not. Their ROM 3 (0x1FFD bit 2 and 0x7FFD bit 4) holds
    ; 0x7F, 0x3A at 0x3881, where every 48K, 128K and grey +2 ROM differs.
    ; Any other ROM gets the safe copy. A 128K decodes 0x1FFD as 0x7FFD: the
    ; first write pages bank 4 until the second one restores bank 0.
    ld b, 0x1f
    ld a, 4                             ; +2A/+3: ROM 3 high bit, motor off
    out (c), a
    ld b, 0x7f
    ld a, 0x10                          ; ROM 1 (3), bank 0
    out (c), a
    ld de, (0x3881)
    ld a, e
    cp 0x7f
    jr nz, probe_128k_safe_copy
    ld a, d
    cp 0x3a
    ret z
probe_128k_safe_copy:
    inc (hl)
    ret

; Validate the Classic bundle even on 48K, then (decision 0010, T4) load
; every overlay into the slot ovl_bank_load copies
; from (bank id/7, address 0xC000 + (id%7)*2048), then give banks 1, 3, 4, 6
; and 7 the IM2 block; written last, it is out of reach of esxDOS's stack in
; the paged bank. An invalid header stops with OVL?; a subsequent preload
; failure clears _spectrum_classic_128k, leaving the loader on the SD path.
; Runs under DI with I = 0, before IM2 is enabled. While a
; cache bank is paged in, only capsule code and capsule data are used, and
; any push is popped under the same bank. Destroys AF, BC, DE, HL and IX.
ASSERT ovl_bank_load_end <= 0xc000
classic_boot_preload:
    xor a
    ld (ovl_piece_cache_ready), a
    ld de, classic_ovl_offset
    call boot_open_ovl
    jp c, cbp_ovl_fatal
    ld (cbp_handle), a
    ld (ovl_handle), a
    ld ix, _overlay_scratch_base
    ld bc, 128
    call ovl_read_chunked
    jp c, cbp_ovl_fatal_close
    ld hl, _overlay_scratch_base + 124
    call cbp_check_fp
    jp nz, cbp_ovl_fatal_close
    ld a, (_spectrum_classic_128k)
    or a
    jp z, ovl_close                      ; 48K keeps the ordinary SD loader
    ld de, (ovl_atlas_table)
    ld a, d
    add a, classic_ovl_offset / 256
    ld d, a
    ld a, (cbp_handle)                  ; A held the 128K flag, not the handle
    ld bc, classic_ovl_segment
    ld ix, 0
    ld l, 0
    push iy
    rst 8
    defb 0x9f                           ; F_SEEK to the first overlay
    pop iy
    jp c, cbp_fail_close
    ld hl, ovl_atlas_table
    ld (cbp_entry), hl
    ld hl, classic_boot_bank_ports
    ld (cbp_port), hl
    ld hl, classic_cache_base
    ld (cbp_dest), hl
    ld a, ovl_atlas_count
    ld (cbp_left), a
cbp_ovl:
    ld hl, (cbp_entry)
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld (cbp_entry), hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    or a
    sbc hl, de
    ld (cbp_size), hl
    ld hl, (cbp_port)
    ld a, (hl)
    ld bc, 0x7ffd
    out (c), a
    ld ix, (cbp_dest)
    ld bc, (cbp_size)
    ld a, (cbp_handle)
    push iy
    rst 8
    defb 0x9d                           ; F_READ into the paged bank
    pop iy
    ld (cbp_got), bc
    ld bc, 0x7ffd                       ; keeps CF from F_READ
    ld a, classic_cache_home
    out (c), a
    jp c, cbp_fail_close
    ld hl, (cbp_got)
    ld de, (cbp_size)
    or a
    sbc hl, de
    jp nz, cbp_fail_close
    ld a, (cbp_dest + 1)
    add a, classic_cache_slot_size / 256
    cp classic_cache_end / 256
    jr c, cbp_same_bank
    ld hl, (cbp_port)
    inc hl
    ld (cbp_port), hl
    ld a, classic_cache_base / 256
cbp_same_bank:
    ld (cbp_dest + 1), a
    ld hl, cbp_left
    dec (hl)
    jr nz, cbp_ovl
    call ovl_close
    call cbp_piece_preload
    ld ix, classic_boot_bank_ports
cbp_im2:
    ld a, (ix+0)
    or a
    jr z, cbp_im2_done
    ld bc, 0x7ffd
    out (c), a
    ld hl, classic_boot_im2_table
    ld de, classic_boot_im2_table + 1
    ld bc, 256
    ld (hl), classic_boot_im2_fill
    ldir
    ld hl, classic_boot_bank_im2
    ld de, classic_boot_im2_jump
    ld c, 3
    ldir
    ld de, classic_boot_bank_isr_addr
    ld c, classic_boot_bank_isr_end - classic_boot_bank_isr
    ldir
    inc ix
    jr cbp_im2
cbp_im2_done:
    ld bc, 0x7ffd                       ; no call or ret before: the stack is
    ld a, classic_cache_home            ; the paged bank's. ROM 1, bank 0
    out (c), a
    ret
; Optional DAT cache: set n goes to the tail of the bank its DAT offset
; high byte names (classic_boot_bank_ports[1..4]: banks 3, 4, 6 and 7, the
; last for MENU_CONFIG's cold block), below the IM2 block written next. A
; failed read keeps the overlay cache and the ordinary SD fallbacks intact.
cbp_piece_preload:
    ld de, classic_dat_base + asset_piece_offset
    call boot_open_dat
    ret c
    ld a, 4                             ; three piece sets, then MENU_CONFIG's
    ld (cbp_left), a
    ld hl, classic_boot_bank_ports + 1
cbp_piece_set:
    ld (cbp_port), hl
    ld a, (hl)
    ld bc, 0x7ffd
    out (c), a
    cp classic_menu_cold_bank
    ld ix, classic_piece_tail_addr
    ld bc, piece_sprite_set_size
    jr nz, cbp_size_ready
    ld c, classic_menu_cold_slot & 0xff
cbp_size_ready:
    ld a, (cbp_handle)                  ; resident BSS is hidden by the bank
    push bc                             ; keep the request on this bank's stack
    push iy
    rst 8
    defb 0x9d
    pop iy
    pop de
    ld h, b                             ; keep count and carry across paging
    ld l, c
    ld bc, 0x7ffd
    ld a, classic_cache_home
    out (c), a
    jr c, cbp_piece_close
    or a
    sbc hl, de
    jr nz, cbp_piece_close
    ld hl, cbp_left
    dec (hl)
    ld hl, (cbp_port)
    inc hl
    jr nz, cbp_piece_set
    ld a, 1
    ld (ovl_piece_cache_ready), a
cbp_piece_close:
    jp ovl_close
ASSERT classic_menu_cold_slot / 256 = piece_sprite_set_size / 256
ASSERT classic_piece_tail_addr + piece_sprite_set_size <= classic_boot_im2_jump
ASSERT classic_menu_cold_addr + classic_menu_cold_slot <= classic_boot_im2_jump
cbp_fail_close:
    call ovl_close
cbp_fail:
    xor a
    ld (_spectrum_classic_128k), a
    ret
cbp_ovl_fatal_close:
    call ovl_close
cbp_ovl_fatal:
    ld a, 2
    out (254), a
    ld hl, cbp_ovl_bitmap
    jp assets_fatal_draw
cbp_ovl_bitmap:                          ; OVL? (the DAT fatal keeps its bitmap)
    DEFB 0x7c,0x82,0x80,0x7c
    DEFB 0x82,0x82,0x80,0x82
    DEFB 0x82,0x82,0x80,0x02
    DEFB 0x82,0x82,0x80,0x0c
    DEFB 0x82,0x82,0x80,0x10
    DEFB 0x82,0x44,0x80,0x00
    DEFB 0x7c,0x38,0xfe,0x10
    DEFB 0x00,0x00,0x00,0x00
cbp_fingerprint:
    DEFB ovl_atlas_fingerprint_0, ovl_atlas_fingerprint_1
    DEFB ovl_atlas_fingerprint_2, ovl_atlas_fingerprint_3
cbp_check_fp:
    ld de, cbp_fingerprint
    ld b, 4
cbp_verify:
    ld a, (de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz cbp_verify
    ret
boot_assets_ok:
    call _spectrum_frame_clock_init
    call _spectrum_app_tick_init
    jp assets_success
ASSERT _overlay_scratch_base + 128 <= 0x6800

; Go to the folder of the attached TAP and take its real name, so the game also
; starts from another folder or drive, or renamed. Without an attached TAP, or
; with a name longer than 8.3, SHATRANJ.TAP in the current folder stays.
boot_find_tap:
    xor a
    ld (_asset_tap_known), a
    ld b, 2
    ld ix, asset_load_addr              ; free until the DAT is read
    push iy
    rst 8
    defb 0x8b                           ; M_TAPEIN info: path at IX, drive in A
    pop iy
    ret c
    or a
    ret z                               ; no TAP: NC, drive 0, IX untouched
    push af
    push iy
    rst 8
    defb 0x89                           ; M_GETSETDRV: '*' now means its drive
    pop iy
    sbc a, a
    inc a                               ; 1 only if the drive selection succeeded
    ld (_asset_tap_known), a
    ld hl, asset_load_addr
bft_name:
    ld d, h
    ld e, l                             ; DE = after the last '/'
bft_scan:
    ld a, (hl)
    inc hl
    cp '/'
    jr z, bft_name
    or a
    jr nz, bft_scan
    sbc hl, de
    ld b, h
    ld c, l                             ; name length with its NUL
    ex de, hl
    push hl
    ld a, b
    or a
    jr nz, bft_fallback
    ld a, c
    cp 14
    jr nc, bft_fallback
    ld de, asset_filename
    ldir
    jr bft_folder
bft_fallback:
    xor a
    ld (_asset_tap_known), a
bft_folder:
    pop hl
    ld (hl), 0                          ; keep the path up to its last '/'
    pop af
    ld ix, asset_load_addr
    push iy
    rst 8
    defb 0xa9                           ; F_CHDIR
    pop iy
    ret nc
    ld a, 0
    ld (_asset_tap_known), a
    ret

; Open the program's own TAP and seek to BC:DE. A = handle, CF on error.
boot_open_ovl:
    ld bc, classic_ovl_segment
    jr boot_open_at
boot_open_dat:
    ld bc, 0
boot_open_at:
    push bc
    push de
    ld hl, asset_filename
    call ovl_esx_open_readonly
    pop de
    pop bc
    ret c
    ld (ovl_handle), a
    ld (cbp_handle), a
    ld ix, 0
    ld l, 0
    push iy
    rst 8
    defb 0x9f
    pop iy
    ld a, (ovl_handle)
    ret nc
    call ovl_close
    scf
    ret

loading_hide:
    ld bc, 768 - 1
classic_boot_mask:
    ld hl, 0x5800
    ld de, 0x5801
    ld (hl), 0
    ldir
    ret

; VIEW 3D (asm/spectrum/board3d_ula.inc): copy the ULA 3D kernel from the
; DAT into its divMMC bank through the screen bitmap, masked until the banner
; and screen initialise it. c3d_ready is set only after the whole image is in the
; bank. Every divMMC has at least 128 KiB, so bank C3D_CLASSIC_BANK is always
; its own. Runs under DI. Destroys AF, BC, DE, HL and IX.
classic_boot_load_3d:
    xor a                               ; esxDOS needs the ROM view
    out (C3D_DIVMMC_PORT), a
    ld de, classic_dat_base + C3D_CLASSIC_DAT_OFFSET
    call boot_open_dat
    ret c

    ; A single read touches all rows of the top two bitmap thirds.
    ; The banner and clear_screen restore colours after clearing the pixels.
    ld bc, 512 - 1
    call classic_boot_mask

    ld a, (cbp_handle)
    ld ix, 0x4000
    ld bc, C3D_CLASSIC_STORED
    push iy
    rst 8
    defb 0x9d                           ; F_READ the whole compressed slot
    pop iy
    jr c, cb3_close
    ld hl, C3D_CLASSIC_STORED
    or a
    sbc hl, bc
    jr nz, cb3_close
    ; Align the end of the stream to a page for the shared decoder.
    ld bc, (0x4000)
    ld hl, C3D_CLASSIC_STORED - 4
    sbc hl, bc
    jr c, cb3_close
    ld bc, 0x4004
    add hl, bc
    ld bc, (0x4002)
    ld ix, cb3_limits
    ld a, C3D_CLASSIC_MAP
    out (C3D_DIVMMC_PORT), a
    call cbz_decode
    jr nz, cb3_unmap_close
    ld hl, (C3D_CLASSIC_ORG)
    ld de, C3D_MAGIC
    or a
    sbc hl, de
    jr nz, cb3_unmap_close
    ld hl, (C3D_CLASSIC_ORG + C3D_KEY_OFFSET)
    ld de, c3d_resident_key
    sbc hl, de
    jr nz, cb3_unmap_close
    ld a, 1                             ; VIEW 3D stores it as the mode
    ld (c3d_ready), a
cb3_unmap_close:
    xor a
    out (C3D_DIVMMC_PORT), a
cb3_close:
    jp ovl_close

ASSERT C3D_CLASSIC_STORED <= 4096
ASSERT (C3D_CLASSIC_STORED & 255) = 0
cb3_limits:
    DEFB (0x4000 + C3D_CLASSIC_STORED) / 256, C3D_CLASSIC_ORG / 256
    DEFW C3D_CLASSIC_ORG + C3D_SIZE

; C1, 48K only: copy the hot overlays (ovl_div_slots) into banks 11-14 for ovl_div_load.
; Each bank first gets its signature and the esxDOS 0.8.9 NMI bank shadow.
; esxDOS reads each overlay into the masked first bitmap third while no bank is
; shown, then LDIR copies it into its slot. ovl_div_ready is set only after
; every read and every bank's signature read back; any failure leaves the SD
; loader alone. Runs under DI; code and stack stay in main RAM. Destroys AF,
; BC, DE, HL and IX.
classic_boot_div_preload:
    ld a, (_spectrum_classic_128k)
    or a
    ret nz                              ; 128K: the 0x7FFD banks hold them all
    ld a, ovl_div_port0
cdp_seed:
    out (ovl_div_port), a
    ld (ovl_div_sig_addr), a
    ld hl, ovl_div_sig_addr + 1
    ld (hl), ovl_div_sig_tag
    ld c, a
    and 0x3f
    ld (ovl_div_nmi_bank), a
    ld a, c
    inc a
    cp ovl_div_port0 + ovl_div_banks
    jr nz, cdp_seed
    xor a
    out (ovl_div_port), a
    ld bc, 255
    call classic_boot_mask              ; hide the staging third
    ld de, classic_ovl_offset
    call boot_open_ovl
    ret c
    ld hl, ovl_div_slots
    ld (cdp_slot), hl
    ld hl, ovl_atlas_table
    ld (cbp_entry), hl
    ld a, ovl_atlas_count
    ld (cbp_left), a
cdp_next:
    ld hl, (cdp_slot)
    ld a, (hl)
    inc hl
    ld (cdp_slot), hl
    ld hl, (cbp_entry)
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld (cbp_entry), hl
    or a
    jr z, cdp_skip
    ld (cdp_code), a
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    or a
    sbc hl, de
    ld (cbp_size), hl
    ld a, d
    add a, classic_ovl_offset / 256
    ld d, a
    ld a, (cbp_handle)
    ld bc, classic_ovl_segment
    ld ix, 0
    ld l, 0
    push iy
    rst 8
    defb 0x9f                           ; F_SEEK to the overlay
    pop iy
    jr c, cdp_close
    ld a, (cbp_handle)
    ld ix, 0x4000
    ld bc, (cbp_size)
    push iy
    rst 8
    defb 0x9d                           ; F_READ into the masked bitmap
    pop iy
    jr c, cdp_close
    ld hl, (cbp_size)
    or a
    sbc hl, bc
    jr nz, cdp_close
    ld a, (cdp_code)
    ld c, a
    and 0xf8
    ld d, a
    ld e, l                             ; DE = window slot (L = 0)
    ld a, c
    and 7
    add a, ovl_div_port0
    ld hl, 0x4000
    ld bc, (cbp_size)
    out (ovl_div_port), a
    ldir
    xor a
    out (ovl_div_port), a
cdp_skip:
    ld hl, cbp_left
    dec (hl)
    jr nz, cdp_next
    ld a, ovl_div_port0
cdp_check:
    out (ovl_div_port), a
    ld hl, (ovl_div_sig_addr)
    cp l
    jr nz, cdp_unmap
    ld c, a
    ld a, h
    cp ovl_div_sig_tag
    ld a, c
    jr nz, cdp_unmap
    inc a
    cp ovl_div_port0 + ovl_div_banks
    jr nz, cdp_check
    ld a, 1
    ld (ovl_div_ready), a
cdp_unmap:
    xor a
    out (ovl_div_port), a
cdp_close:
    jp ovl_close
ASSERT ovl_div_sig_addr + 1 < (ovl_div_nmi_bank & 0xfff0)

; Paint the banner (rows 0-1) once, from the loaded DAT texts: clear_screen
; keeps those rows, so the resident image carries no banner code. A 128K
; machine appends " (128K)" to the info line. Destroys AF, BC, DE and HL.
classic_boot_banner:
    xor a
    ld hl, 0x4000                       ; the loader may have left a screen
cbb_clear:
    ld (hl), a
    inc l
    bit 6, l
    jr z, cbb_clear
    ld l, a
    inc h
    bit 3, h
    jr z, cbb_clear
    call draw_banner
    ld a, (_spectrum_classic_128k)
    or a
    ret z
    ld a, (tmp_col)                     ; the column after the info line
    ld c, a
    ld b, 10
    ld hl, classic_boot_banner_128k
    jp draw_ikkle_text_abs_y
classic_boot_banner_128k:
    DEFM " (128K)"
    DEFB 0

INCLUDE "asm/ula/banner.inc"
INCLUDE "asm/ula/scaled_text.inc"
INCLUDE "asm/ula/badge.inc"

classic_boot_bank_ports:
    DEFB classic_cache_bank1, classic_cache_bank3, classic_cache_bank4, classic_cache_bank6, classic_cache_bank7, 0
classic_boot_bank_im2:
    DEFB 0xc3
    DEFW classic_boot_bank_isr_addr
; Byte for byte frame_clock_isr, copied to 0xFF01 in each cache bank (above
; its seven slots), so FRAMES keeps counting while a bank is paged in.
classic_boot_bank_isr_addr EQU frame_clock_vector_pointer + 2
classic_boot_bank_isr:
    push hl
    ld hl, (frame_clock_frames)
    inc hl
    ld (frame_clock_frames), hl
    pop hl
    ei
    reti
classic_boot_bank_isr_end:
ASSERT classic_boot_bank_isr_addr = 0xff01
ASSERT _classic_high_zero_end > classic_boot_im2_table + 258
cbp_handle: DEFB 0
cbp_left: DEFB 0
cbp_entry: DEFW 0
cbp_port: DEFW 0
cbp_dest: DEFW 0
cbp_size: DEFW 0
cbp_got: DEFW 0
cdp_code: DEFB 0
cdp_slot: DEFW 0
INCLUDE "asm/spectrum/classic_unpack.inc"
ASSERT $ - _spectrum_assets_load <= 2048
IFDEF cbz_source
INCLUDE "asm/spectrum/classic_loading.inc"
ENDIF
