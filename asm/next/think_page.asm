; What runs with the CPU engine mapped, at 28 MHz, in the spare half of page 90.
; tools/gen_next_graphics_defs.py gives it the resident's addresses and
; tools/build_cx5.py adds it to the engine's pages.
INCLUDE "asm/next/think_layout.inc"
INCLUDE "asm/next/extension_bank_layout.asm"
INCLUDE "cx5_next.inc"
INCLUDE "next_think_defs.asm"

think_vectors   EQU 0x7e                ; IM2 table in page 89, all 0x2121
NETCHESSZX_CHESS_BOARD EQU 0x5f60

ORG think_org

; The engine's interrupt routine jumps here. Like the one it replaces, it keeps
; AF and takes no more of the engine's stack.
think_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, (think_vector)
    ex (sp), hl
    ret
ASSERT $ - think_isr == think_load - think_org
    jp load
    jp search
    jp slice
    jp turn
    jp reply
    jp cancel
    jp nn_defer
ASSERT $ - think_isr == think_entry - think_org
ASSERT 0x8000 + ($ - think_isr - 3) == 0x801f ; nn32_bridge calls fixed think_nn_defer address

; DI. L = service; DE is its argument. Back with DI, and HL, DE and the flags of
; the service; the engine keeps IX and IY.
    ld a, 0x07
    call nextreg_read
    and 3
    ld (think_speed), a
    DEFB 0xed, 0x91, 0x07, 3
    ld a, 0x53
    call nextreg_read
    ld (think_mmu3), a
    ld a, (think_fast_ready)
    or a
    jr nz, think_fast_mapped
    push hl
    push de
    DEFB 0xed, 0x91, 0x51, computer_page
    DEFB 0xed, 0x91, 0x53, computer_fast_page
    ld hl, 0x2000
    ld de, 0x6000
    ld bc, 0x2000
    ldir
    ld a, 1
    ld (think_fast_ready), a
    pop de
    pop hl
think_fast_mapped:
    ; Restore/map MMU3 off page 14 before mapping MMU1 to page 14 so no slot overlaps.
    DEFB 0xed, 0x91, 0x53, computer_page + 1
    DEFB 0xed, 0x91, 0x51, computer_fast_page
    DEFB 0xed, 0x91, 0x55, computer_page + 3
    ld a, think_vectors
    ld i, a
    im 2
    ei
    ld h, think_org / 256
    call think_jump
    di
    im 1
    ld a, (think_mmu3)
    DEFB 0xed, 0x92, 0x53
    DEFB 0xed, 0x91, 0x50, 0xff         ; the ROM, over the last page of the table
    DEFB 0xed, 0x91, 0x51, next_extension_page
    DEFB 0xed, 0x91, 0x55, 5
    ld a, (think_speed)
    DEFB 0xed, 0x92, 0x07
    ret
think_jump:
    jp (hl)

load:
    call cancel
    ld a, 3
    ld (0x2008), a
    call 0x2000
    xor a
    ld (0x2008), a
    call book_init
    ld l, 1
    ret

defc THINK_NEXT_LIMITS = 1
INCLUDE "asm/spectrum/think_core.inc"

; The second thread: one search, then back to the game for good. A slice waits
; here for its interrupt, which the DI of the way back could miss; pause does
; not come back. finish wants the answer at once.
driver:
    call 0x2000
    ld hl, ponder_state
    inc (hl)
    ld a, (think_vector)
    cp isr_plain & 255
    jr nz, $
    di
    jr to_game

isr_plain:
    ei
    reti
nn_defer:
    push hl
    ld hl, (think_vector)
    ld de, isr_plain
    or a
    sbc hl, de
    jr z, think_nn_plain
    ld hl, (think_vector)
    ex (sp), hl
    ret
think_nn_plain:
    pop hl
    ei
    ret
pause:
    ld (think_engine_sp), sp
    ld sp, think_regs_end
    push af
    push bc
    push de
    push hl
    push ix
    push iy
    ex af, af'
    exx
    push af
    push bc
    push de
    push hl
    ld a, 0x50
    call nextreg_read
    push af                             ; the page of CX5's table in MMU0
to_game:
    ld hl, isr_plain
    ld (think_vector), hl
    ld sp, (think_game_sp)
    pop iy
    pop ix
    ret

; Run the search until it ends.
finish:
    ld hl, isr_plain
    call resume
    ei
    ret

; HL = pause: run the search until the frame interrupt. Back with DI.
resume:
    push ix
    push iy
    di
    ld (think_game_sp), sp
    ld (think_vector), hl
    ld sp, think_regs
    pop af
    DEFB 0xed, 0x92, 0x50
    pop hl
    pop de
    pop bc
    pop af
    ex af, af'
    exx
    pop iy
    pop ix
    pop hl
    pop de
    pop bc
    pop af
    ld sp, (think_engine_sp)
    ei
    ret

INCLUDE "asm/spectrum/think_ring.inc"

; LEVEL's limits, with a fifth more frames at 60 Hz.
limits:
    call computer_set_level
    ld a, 0x05
    call nextreg_read
    and 4                               ; 60 Hz: the frames come 6/5 faster
    ret z
computer_level_60hz:
    ld hl, (0x2006)
    ld bc, -1
    ld de, -5
computer_level_fifth:
    inc bc
    add hl, de
    jr c, computer_level_fifth
    ld hl, (0x2006)
    add hl, bc
    ld (0x2006), hl
    ret
INCLUDE "asm/spectrum/computer_level.inc"
INCLUDE "asm/spectrum/computer_book.inc"

think_vector:    DEFW isr_plain         ; where the engine's frame interrupt goes
think_fast_ready: DEFB 0
think_speed:     DEFS 1
think_mmu3:      DEFS 1
think_game_sp:   DEFS 2
think_engine_sp: DEFS 2
think_regs:      DEFW 0xff00            ; the ROM, until CX5 maps its table
                 DEFS 20
think_regs_end:
think_stack:     DEFS 12
think_stack_end:
think_ring:      DEFS COMPUTER_RING_LEN
book_valid:      DEFB 0
book_tag:        DEFS 3

BOOK_DATA:
    INCBIN "opening_book.bin"

think_next_end:
ASSERT (think_next_end - think_isr) <= 4096
