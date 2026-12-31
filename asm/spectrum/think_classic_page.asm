; Classic 48K/128K + divMMC THINK image at borrowed cold RAM 0xB200..0xB5FF
; while CX5 owns divMMC bank 14 at 0x2000..0x3FFF. tools/gen_next_graphics_defs.py
; provides resident addresses and Makefile appends this binary after SHATRANJ.DAT's
; classic_image_size-byte CX5 image.
INCLUDE "cx5_classic.inc"
INCLUDE "classic_think_defs.asm"

NETCHESSZX_CHESS_BOARD EQU 0x5f60
frame_clock_vector_target EQU 0xfdfe

think_bank      EQU classic_think_vars - 1
classic_level_frames EQU think_bank - 10 ; 5 x 16-bit LEVEL 5..9 frames (patched by host per phase)
ASSERT classic_level_frames = classic_think_vars - 11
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
; Single-TAP net helpers at fixed offsets (+39 check, +47 invalidate, +50 load).
classic_net_segment EQU 2
; Check banks 8..5 for "C8" and unmap; preserves B, DE, IX, IY; Z & CF=0 on match.
net_check_sig:
    call ns_check_sig_raw
    ld a, 0                             ; unmap without altering Z / CF
    out (0xe3), a
    ret
ASSERT net_check_sig - think_isr = 39
net_invalidate:
    jp ns_invalidate
ASSERT net_invalidate - think_isr = 47
; Seek to net's 32 KiB TAP block at 0x20000 + net * 0x8004 inside the single
; TAP, stream 8x4 KiB via TT (0xEB00..0xFAFF) into divMMC banks 5..8, and
; verify "C8" on all 4 banks.
; In: A=fd, B=net (0..5). Out: CF=0 ok (resume_chk+1=1), CF=1 error (invalidated).
; Caller saves IX and closes fd. Always leaves CONMEM = 0 and preserves IY.
ASSERT classic_workspace_base + 0x480 = 0xeb00
net_load_stream:
ASSERT net_load_stream - think_isr = 50
    ld (ns_fd + 1), a
    ; Seek to 0x20000 + net * 0x8004 (6 back-to-back 32 KiB TAP blocks).
    ld a, b                             ; A = net (0..5)
    add a, a
    add a, a                            ; A = 4 * net (0, 4, 8, 12, 16, 20)
    ld e, a
    xor a                               ; A = 0, CF = 0
    srl b                               ; B = net >> 1 (0..2), CF = net & 1
    rra                                 ; A = 0x00 or 0x80
    ld d, a
    ld a, b
    add a, classic_net_segment          ; C = 2 + (net >> 1) (2..4)
    ld c, a
    ld b, 0                             ; BCDE = 0x20000 + net * 0x8004
    call ns_seek
    jr c, ns_invalidate
    ; Stream 8 x 4 KiB chunks: E = 0xF8..0xFF -> banks 5..8, halves 0x2000/0x3000.
    ld e, 0xf8
ns_chunk:
    push de
    ld bc, 0x1000
    call ns_read
    pop de                              ; preserves CF
    jr c, ns_invalidate
    ld a, b
    sub 0x10
    or c                                ; CF = 0 when Z
    jr nz, ns_invalidate
    push de
    ld a, e
    rra                                 ; A = 0x7C..0x7F, CF = half (0/1)
    ld de, 0x2000
    jr nc, ns_lo
    ld d, 0x30
ns_lo:
    add a, 9                            ; CONMEM | bank (0x85..0x88)
    ld hl, 0xeb00
    out (0xe3), a
    ldir                                ; BC is already 0x1000
    xor a
    out (0xe3), a
    pop de
    inc e
    jr nz, ns_chunk
    call net_check_sig                  ; Z, A=0, CF=0 iff banks 5..8 hold "C8"
    jr nz, ns_invalidate
    inc a                               ; A = 1, preserves CF=0
    ld (resume_chk + 1), a
    ret
ns_invalidate:                          ; clear bank 5 "C8" & resume_chk+1=0, CF=1 (preserves HL)
    ld a, 0x85
    out (0xe3), a
    xor a
    ld (0x3892), a
    ld (resume_chk + 1), a
    out (0xe3), a
    scf
    ret
ns_check_sig_raw:                       ; banks 8..5 == "C8" -> Z & CF=0 (no CONMEM=0 window)
    ld c, 4
ns_chk_lp:
    ld a, c
    add a, 0x84                         ; CONMEM | 8..5
    out (0xe3), a
    ld hl, (0x3892)
    ld a, l
    sub 0x43                            ; 'C'
    ret nz
    ld a, h
    sub 0x38                            ; '8' -> Z & CF=0 on match
    ret nz
    dec c                               ; preserves CF=0
    jr nz, ns_chk_lp
    ret
ns_read:
    ld ix, 0xeb00
    ld a, 0x9d                          ; F_READ
    jr ns_esx
ns_seek:
    ld ix, 0
    ld l, 0
    ld a, 0x9f                          ; F_SEEK (SEEK_SET)
ns_esx:
    ld (ns_op), a
ns_fd:
    ld a, 0
    push iy
    rst 8
    defb 0x00                           ; ns_op: F_READ or F_SEEK
    pop iy
    ret
ns_op EQU ns_fd + 5
ASSERT $ - ns_fd = 9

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
    call cancel
    ld a, 0x8e
    ld (think_bank), a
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
    di
resume_chk:
    ld a, 0                             ; 0 on cold image (no net); 1 after net_load_stream
    or a
    jr z, resume_ok
    push hl
    call ns_check_sig_raw               ; atomic under CONMEM != 0; Z & CF=0 iff intact
    call nz, ns_invalidate              ; lost "C8": clear bank 5, resume_chk+1=0, CF=1
    ld a, 0x8e
    out (0xe3), a                       ; restore Bank 14 (preserves CF)
    pop hl                              ; preserves CF
    jr nc, resume_ok                    ; banks 5..8 intact -> safe to resume
    ld (think_bank), a                  ; A = 0x8e: drop paused search without running it
    jp cancel_stopped                   ; restore ring, cpu_keys, ponder_state=0; return DI
resume_ok:
    push ix
    push iy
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
ASSERT (think_end - think_isr) <= (classic_level_frames - classic_think_at)
DEFS (classic_level_frames - classic_think_at) - (think_end - think_isr)
classic_level_frames_at:
    DEFW 96, 144, 216, 324, 510
ASSERT ($ - think_isr) = (think_bank - classic_think_at)
DEFB 0x8e                           ; think_bank: Bank 14 (CX5) by default
DEFS classic_window_end - classic_think_vars
