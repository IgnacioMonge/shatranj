; Classic 48K/128K + divMMC THINK image at borrowed cold RAM 0xB200..0xB5FF
; while CX5 owns divMMC bank 14 at 0x2000..0x3FFF. tools/gen_next_graphics_defs.py
; provides resident addresses and Makefile appends this binary after SHATRANJ.DAT's
; classic_image_size-byte CX5 image.
INCLUDE "cx5_classic.inc"
INCLUDE "classic_think_defs.asm"

NETCHESSZX_CHESS_BOARD EQU 0x5f60
frame_clock_vector_target EQU 0xfdfe

think_bank      EQU classic_think_vars - 1
think_vector    EQU classic_think_vars
think_game_sp   EQU think_vector + 2
ASSERT think_game_sp = computer_game_sp
think_engine_sp EQU think_game_sp + 2
think_regs      EQU think_engine_sp + 4   ; an NMI at to_game pushes below them
think_regs_end  EQU think_regs + 20
think_stack     EQU think_regs_end
think_stack_end EQU think_stack + 12
ASSERT think_stack_end <= classic_window_end
ASSERT (think_stack & 0x4000) == 0 && ((think_stack_end - 1) & 0x4000) == 0
ASSERT (classic_think_at & 0xff) = 0

ORG classic_think_at

; While the second thread runs, IM 2 jumps through 0xfdfe here. Preserves AF
; and all other registers; takes one return slot on the active stack.
think_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, (think_vector)
    ex (sp), hl
    ret
ASSERT $ - think_isr == 13
    jp load
    jp search
    jp slice
    jp turn
    jp reply
    jp cancel

; Catch a pending NMI from a mapped board draw or overlay copy before HALT.
plain_wait:
    di
    call computer_unmap
    ei
    jp _spectrum_net_runtime_wait_frame_plain
ASSERT plain_wait - think_isr = 31

load:
    ld hl, (0x2003)
    ld de, 0x4543                       ; "CE", interface version 2
    or a
    sbc hl, de
    ld l, 0
    ret nz
    ld a, (0x2005)
    cp 2
    ret nz
    ld a, 0x8e
    ld (think_bank), a
    call cancel
    ld a, 3
    ld (0x2008), a
    call 0x2000
    xor a
    ld (0x2008), a
    ld hl, 0x3100                       ; book_init in Bank 13
    call book_call
    ld l, 1
    ret

defc THINK_CLASSIC_BOOK = 1
INCLUDE "asm/spectrum/think_core.inc"

; A slice waits here for its interrupt, which the DI of the way back could
; miss; pause does not come back. finish wants the answer at once. An NMI
; returns with interrupts off, so give up after 2.5 frames: the gate opens
; the esxDOS menu on the way out.
driver:
    call 0x2000
    ld hl, ponder_state
    inc (hl)
    ld a, (think_vector)
    cp isr_plain & 255
    jr z, driver_done
driver_wait:
    inc hl                              ; from ponder_state to 0x8000, 26 T each
    bit 7, h
    jr z, driver_wait
driver_done:
    di
    jr to_game
ASSERT ponder_state < 0x7000            ; driver_wait outlasts a frame

isr_plain:
    ei
    reti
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
to_game:
    ld a, 0x8e
    out (0xe3), a
    ld hl, frame_clock_isr              ; think_vector rests until resume sets it
    ld (frame_clock_vector_target), hl
    ld sp, (think_game_sp)
    pop iy
    pop ix
    ret

finish:
    ld hl, isr_plain
    call resume
    ei
    ret

; HL = pause or isr_plain: route IM2 via think_isr and enter CX5. Back with DI.
resume:
    push ix
    push iy
    di
    ld (think_game_sp), sp
    ld (think_vector), hl
    ld hl, think_isr
    ld (frame_clock_vector_target), hl
    ld a, (think_bank)
    out (0xe3), a
    ld sp, think_regs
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

; Call HL inside Bank 13 (opening book), then restore Bank 14 (CX5). Keeps flags.
book_call:
    ld a, 0x8d
    out (0xe3), a
    call book_call_hl
    ld a, 0x8e
    out (0xe3), a
    ret
book_call_hl:
    jp (hl)

INCLUDE "asm/spectrum/computer_level.inc"

think_ring: DEFS COMPUTER_RING_LEN

think_end:
ASSERT think_end <= think_bank
DEFS (think_bank - classic_think_at) - (think_end - think_isr)
DEFB 0x8e                           ; think_bank: Bank 14 (CX5) by default
DEFS classic_window_end - classic_think_vars
