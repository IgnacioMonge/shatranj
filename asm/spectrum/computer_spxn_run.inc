; The SpectraNext CX5 staged bridge, assembled for 0x6e00..0x6f48 (and under
; COMPUTER_STAGE_PROBE, the one-shot cold-boot net probe staged at 0xF400).
; STUDY carries it (asm/overlay/study/computer_stage.asm), so it may call
; resident helpers, page the cartridge, and keep the IM2 vector stub outside
; cartridge pages. Search/THINK code itself runs from Page 4 at 0x1000.
IFDEF COMPUTER_STAGE_PROBE
EXTERN _esx_fopen, _esx_fclose, _esx_handle, _spxn_xfs_fseek
EXTERN _spxn_regs, _spxn_rom_error_clear, _spxn_rom_ixcall
EXTERN ovl_read_chunked, ovl_verify_fingerprint

; Boot-time probe on slot 0 (runs from 0xF400, reading into 0xE500..0xEA67,
; 2.4 KiB below this code): verify OVL path in HL (atlas fingerprint at +124)
; and NET path in DE (exact 196,608 B = 0x00030000, bank 0 "S8" = 0x3853 at
; +0x1892 + bank id 5 at +0x1DF9). Sets (spxn_net_avail) = 1 iff both pass,
; else 0. Preserves IX, IY.
computer_probe_net_entry:
    push ix
    push de                             ; save net_path
    xor a
    ld (spxn_net_avail), a
    call cpn_open                       ; HL = ovl_path on slot 0
    jr z, cpn_done_pop
    ld hl, 124                          ; ovl_atlas_fingerprint_offset
    ld bc, 4
    call cpn_seek_read
    jr c, cpn_close_pop
    ld hl, 0xe500
    call ovl_verify_fingerprint
    jr c, cpn_close_pop
    pop hl                              ; HL = net_path; _esx_fopen auto-closes OVL
    call cpn_open
    jr z, cpn_done
    ; 32-bit SEEK_END (C=2, DEHL=0) via ROM_LSEEK ($3ECF) -> exact file size.
    dec a                               ; active_fd = (_esx_handle) - 1
    ld (_spxn_regs), a
    ld hl, 0
    ld (_spxn_regs + 3), hl
    ld (_spxn_regs + 5), hl
    ld l, 2
    ld (_spxn_regs + 1), hl
    call cpn_wait_space
    call _spxn_rom_error_clear
    ld hl, 0x3ecf
    call _spxn_rom_ixcall
    bit 0, l
    jr nz, cpn_close
    ld hl, _spxn_regs + 3
    ld a, (hl)                          ; E == 3 (0x00030000 == 196,608 B)
    sub 3
    inc hl
    or (hl)                             ; D == 0
    inc hl
    or (hl)                             ; L == 0
    inc hl
    or (hl)                             ; H == 0
    jr nz, cpn_close
    ld hl, 0x1892
    ld bc, 0x0568                       ; 0x1892..0x1DF9 inclusive (1,384 B)
    call cpn_seek_read
    jr c, cpn_close
    ld hl, (0xe500)
    ld de, 0x3853                       ; spxn_net_mark ("S8")
    or a
    sbc hl, de
    jr nz, cpn_close
    ld a, (0xe500 + 0x0567)             ; file offset 0x1DF9 = bank id 5
    cp 5
    jr nz, cpn_close
    ld hl, spxn_net_avail
    inc (hl)
cpn_close:
    call _esx_fclose
cpn_done:
    pop ix
    ret
cpn_close_pop:
    pop de
    jr cpn_close
cpn_done_pop:
    pop de
    jr cpn_done

cpn_open:
    call cpn_wait_space
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    ret

cpn_seek_read:
    push bc
    call cpn_wait_space
    call _spxn_xfs_fseek
    pop bc
    dec l
    scf
    ret nz
    ld a, (_esx_handle)
    ld ix, 0xe500
    jp ovl_read_chunked

cpn_wait_space:
    ld a, 0x7f
    in a, (0xfe)
    rra
    ret c
    ei
    halt
    jr cpn_wait_space
ELSE
EXTERN ovl_dat_read, ovl_verify_fingerprint, _spxn_overlay_page_table
EXTERN computer_exchange

computer_pagein   EQU 0x3ff9
computer_pageout  EQU 0x007c
computer_set_a    EQU 0x3e33
computer_push_a   EQU 0x3e81
computer_pop_a    EQU 0x3e84
computer_reserve  EQU 0x3e9f
computer_free     EQU 0x3ea2
computer_dyn_tag  EQU 0x4e              ; 'N' non-zero owner tag for RESERVEPAGE

; Offsets / 256 in SHATRANJ.DAT. Page images count from RAM page 0x70.
computer_dat_engine   EQU 0x2a          ; SPXN_DAT_ENGINE in tools/build_cx5.py
computer_dat_table    EQU computer_dat_engine + 5 * 16
computer_dat_overlays EQU computer_dat_table + 4

computer_load:
    jp computer_load_body
computer_unload:
    jp computer_unload_body
spxn_isr_plain:
    ei
    reti
spxn_think_isr:
    jp spxn_im2_entry
computer_reserve_dyn:
    jp computer_reserve_dyn_paged

; Swap [0x9000..0xAFFF] with cartridge pages 2..3 once on GAME: CPU entry, and
; swap back once when unloading or retrying RESET. L = 1 when ready.
computer_load_body:
    ld a, (computer_ram_swapped)
    or a
    call nz, computer_swap_ram_once
    call computer_read_table
    ld hl, computer_table + 1020
    call nc, ovl_verify_fingerprint
    jr c, computer_status
    ld b, computer_dat_engine - 0x70
    call computer_copy_pages
    call nc, computer_read_table
    call nc, computer_swap_ram_once
computer_status:
    ld l, 0
    ret c
    inc l
    ret

; Restore [0x9000..0xAFFF] if swapped (freeing dynamic pages under PAGEIN),
; then return all 5 overlay pages.
computer_unload_body:
    ld a, (computer_ram_swapped)
    or a
    call nz, computer_swap_ram_once
    ld a, (computer_block)
    or a
    ld b, computer_dat_overlays - 0x70
    call nz, computer_copy_pages
    jr c, computer_status
    xor a
    ld (computer_block), a
    jr computer_status

computer_read_table:
    ld h, computer_dat_table
computer_read:
    ld l, 0
    ld de, computer_table
    ld bc, 1024
    jp ovl_dat_read

; A = RAM page 0x70..0xbf: A = its physical engine page.
computer_engine_page:
    rrca
    rrca
    rrca
    rrca
    and 15
    add a, (_spxn_overlay_page_table - 7) & 0xff
    ld l, a
    ld h, _spxn_overlay_page_table / 256
    ld a, (hl)
    ret

; Scan B bytes at HL for value E; returns Z if found, NZ otherwise.
; Placed in the 9-byte slack immediately before fixed 0x6E6E IM2 entry.
rdp_scan:
    ld a, (hl)
    cp e
    ret z
    inc hl
    djnz rdp_scan
    or 1
    ret

ASSERT $ <= computer_stage + computer_im2_entry_at
DEFS (computer_stage + computer_im2_entry_at) - $
; Exact 0x6E6E IM2 entry for spxn_vectors (0xAB00..0xAC00 filled with 0x6E).
; Executes strictly in unpaged main RAM so 50 Hz ticks never touch Page A/B.
spxn_im2_entry:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, (computer_think_vars)
    ex (sp), hl
    ret

; Copy five page images. B = their offset / 256 - 0x70. CF on a read error.
computer_copy_pages:
    ld a, 0x70
computer_copy_next:
    push bc
    push af
    add a, b
    ld h, a
    call computer_read
    pop de
    pop bc
    ret c
    ld a, d
    ld (computer_block), a
    push bc
    push iy
    di
    call computer_pagein
    ld a, d
    call computer_engine_page
    call computer_push_a
    ld a, d
    and 0x0f
    or 0x10
    ld d, a
    ld bc, 1024
    ld e, c
    ld hl, computer_table
    ldir
    call computer_pop_a
    call computer_pageout
    pop iy
    ei
    pop bc
    ld a, (computer_block)
    add a, 4
    cp 0xc0
    jr nz, computer_copy_next
    ret

; Trade RAM 0x9000..0xAFFF with cartridge pages 2..3 under DI (freeing any
; dynamic CX1.2 pages on unload) and flip computer_ram_swapped (XOR clears CF).
computer_swap_ram_once:
    push iy
    di
    call computer_pagein
    call computer_free_dyn_paged
    call computer_push_a
    ld d, 0x90
csro_next:
    push de
    ld a, d
    call computer_engine_page
    call computer_set_a
    pop de
    ld a, d
    and 0x0f
    or 0x10
    ld h, a
    ld bc, 1024
    ld e, c
    ld l, c
    call computer_exchange
    ld a, d
    cp 0xb0
    jr nz, csro_next
    call computer_pop_a
    call computer_pageout
    pop iy
    ei
    ld hl, computer_ram_swapped
    ld a, (hl)
    xor 1
    ld (hl), a
    ret

; Dynamically reserve 3 unique SRAM pages into computer_dyn_pages[0..2].
; Caller holds DI + PAGEIN (computer_gate), with computer_dyn_count == 0.
; In: E = ovl_spxn_page_total. Out: CF=0 ok (count=3), CF=1 rolled back (count=0).
computer_reserve_dyn_paged:
    ld c, e
rdp_loop:
    push bc
    ld a, computer_dyn_tag
    call computer_reserve
    pop bc
    jr c, rdp_fail
    ld e, a
    ld hl, _spxn_overlay_page_table
    ld b, c
    call rdp_scan
    jr z, rdp_fail
    ld hl, computer_dyn_pages
    ld a, (computer_dyn_count)
    or a
    jr z, rdp_store
    ld b, a
    call rdp_scan
    jr z, rdp_fail
rdp_store:
    ld (hl), e
    ld hl, computer_dyn_count
    inc (hl)
    ld a, (hl)
    cp 3
    jr nz, rdp_loop
    or a
    ret
rdp_fail:
    call computer_free_dyn_paged
    scf
    ret

; Free all dynamic SRAM pages in computer_dyn_pages[0..computer_dyn_count-1].
; Caller holds DI + cartridge paged in (computer_pagein).
computer_free_dyn_paged:
    ld a, (computer_dyn_count)
    or a
    ret z
    ld b, a
    ld hl, computer_dyn_pages
cfd_loop:
    ld a, (hl)
    push hl
    push bc
    call computer_free
    pop bc
    pop hl
    inc hl
    djnz cfd_loop
    xor a
    ld (computer_dyn_count), a
    ret
ENDIF
