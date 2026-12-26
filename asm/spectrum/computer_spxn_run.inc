; The SpectraNext CX5 staged bridge, assembled for 0x6e00..0x6f48.
; STUDY carries it (asm/overlay/study/computer_stage.asm), so it may call
; resident helpers, page the cartridge, and keep the IM2 vector stub outside
; cartridge pages. Search/THINK code itself runs from Page 4 at 0x1000.
EXTERN ovl_dat_read, ovl_verify_fingerprint, _spxn_overlay_page_table
EXTERN computer_exchange

computer_pagein   EQU 0x3ff9
computer_pageout  EQU 0x007c
computer_set_a    EQU 0x3e33
computer_push_a   EQU 0x3e81
computer_pop_a    EQU 0x3e84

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
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, (computer_think_vars)
    ex (sp), hl
    ret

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

; Restore [0x9000..0xAFFF] if swapped, then return all 5 overlay pages.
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
    push ix
    push iy
    di
    call computer_pagein
    ld a, (computer_block)
    call computer_engine_page
    call computer_push_a
    ld a, (computer_block)
    and 0x0f
    or 0x10
    ld d, a
    ld e, 0
    ld hl, computer_table
    ld bc, 1024
    ldir
    call computer_pop_a
    call computer_pageout
    ei
    pop iy
    pop ix
    pop bc
    ld a, (computer_block)
    add a, 4
    cp 0xc0
    jr nz, computer_copy_next
    ret

computer_read_table:
    ld h, computer_dat_table
computer_read:
    ld l, 0
    ld de, computer_table
    ld bc, 1024
    jp ovl_dat_read

; Trade RAM 0x9000..0xAFFF with cartridge pages 2..3 under DI and flip
; computer_ram_swapped (XOR clears CF).
computer_swap_ram_once:
    push ix
    push iy
    di
    call computer_pagein
    ld a, (_spxn_overlay_page_table + 2)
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
    ei
    pop iy
    pop ix
    ld hl, computer_ram_swapped
    ld a, (hl)
    xor 1
    ld (hl), a
    ret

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
