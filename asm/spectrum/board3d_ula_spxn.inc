; Spectranext VIEW 3D bridge (included by asm/spectrum/board3d_ula.inc, and
; unchanged by tests/tools/test_spxn_view3d.py). Needs next3d_mode,
; c3d_dirty, c3d_cache and c3d_spxn_pages.

; Cartridge ROM entries (Spectranext driver docs/memory.md).
c3d_spxn_pagein EQU 0x3ff9
c3d_spxn_pageout EQU 0x007c
c3d_spxn_push_a EQU 0x3e81
c3d_spxn_pop_a EQU 0x3e84
c3d_spxn_push_b EQU 0x3e87
c3d_spxn_pop_b EQU 0x3e8a

; Frame wait, cartridge out, interrupts on, IY = ROM IY. The kernel's pages
; replace the cartridge's own at 0x1000 and 0x2000 for the call (PUSHPAGE and
; POPPAGE pair on this stack frame). The cartridge flash at 0x0038 must not
; take the frame interrupt, so the call runs in IM 2 on the vector table at
; the start of the image, whose ISR keeps FRAMES counting.
next3d_present:
    ld a, (next3d_mode)
    or a
    ret z
    ld a, (c3d_dirty)
    or a
    ret z
    ret m
    push ix                         ; the ROM entries keep neither IX nor IY
    push iy
    di
    ld a, i
    push af
    ld a, C3D_SPXN_IM2_PAGE
    ld i, a
    im 2
    call c3d_spxn_pagein
    ld a, (c3d_spxn_pages)
    call c3d_spxn_push_a
    ld a, (c3d_spxn_pages + 1)
    call c3d_spxn_push_b
    ld hl, c3d_cache
    ld de, C3D_SPXN_ORG + C3D_CACHE_OFFSET
    ld bc, C3D_CACHE_SIZE
    ldir
    ld hl, c3d_dirty
    ld a, (hl)
    ld (hl), b                      ; B = 0 after LDIR
    ei
    call C3D_SPXN_ENTRY
    di
    call c3d_spxn_pop_b
    call c3d_spxn_pop_a
    call c3d_spxn_pageout
    im 1
    pop af
    ld i, a
    pop iy
    pop ix
    ei
    ret
