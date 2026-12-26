INCLUDE "asm/next/board3d_contract.inc"
INCLUDE "asm/next/extension_bank_layout.asm"

B3F_SUSPENDED EQU 1
B3F_COMMIT    EQU 2
B3F_INITED    EQU 4

SECTION bss_user
PUBLIC next3d_mode, _next3d_mode, next3d_cache, next3d_cache_dirty, next3d_mmu
PUBLIC _spectrum_next_3d_start_view
DEFC next3d_cache = next_3d_cache
DEFC _next3d_mode = next3d_mode
_spectrum_next_3d_start_view: DEFS 1
next3d_mode: DEFS 1
next3d_cache_dirty: DEFS 1
next3d_flags: DEFS 1
next3d_applied_theme: DEFS 1
next3d_coord: DEFS 1
next3d_mmu: DEFS 3
next3d_turbo: DEFS 1            ; 4th byte of next3d_regs save/restore (NEXTREG 0x07)
next3d_phase: DEFS 2            ; line/2 on entry, then the last distance from it

SECTION code_user
PUBLIC next3d_call, next3d_present, next3d_refresh, next3d_suspend, next3d_mark_coord
PUBLIC _spectrum_next_3d_toggle, _spectrum_next_3d_leave
PUBLIC _spectrum_next_3d_apply_setup_view
EXTERN nextreg_read
EXTERN next_extension_restore
EXTERN _spectrum_uart_background_pump
EXTERN _spectrum_gui_board_flipped
EXTERN _netchesszx_board_theme_index
EXTERN _netchesszx_piece_set_index
EXTERN _spectrum_next_sprites_hide_all
EXTERN _spectrum_gui_notify_persistent
EXTERN _spectrum_gui_restore_board_area

next3d_regs:
    DEFB 0x50, 0x51, 0x52, 0x07

; The private renderer borrows MMU0/1/2 and returns with interrupts disabled.
next3d_call:
    di
    push bc
    push de
    push hl
    push ix
    push iy
    push af
    push bc
    push de
    push hl
    ld hl, next3d_regs
    ld de, next3d_mmu
    ld b, 4
next3d_save_loop:
    push bc
    ld a, (hl)
    call nextreg_read
    ld (de), a
    inc hl
    inc de
    pop bc
    djnz next3d_save_loop
    and 3
    dec de
    ld (de), a
    DEFB 0xed, 0x91, 0x07, 3
    DEFB 0xed, 0x91, 0x52, B3_KERNEL_PAGE
    pop hl
    pop de
    pop bc
    pop af
    call 0x4000
    push af
    ld hl, next3d_regs
    ld de, next3d_mmu
    ld b, 4
next3d_restore_loop:
    push bc
    ld bc, 0x243b
    ld a, (hl)
    out (c), a
    inc b
    ld a, (de)
    out (c), a
    inc hl
    inc de
    pop bc
    djnz next3d_restore_loop
    pop af
    pop iy
    pop ix
    pop hl
    pop de
    pop bc
    ret

; The frame-wait caller has installed live IM1 and ROM IY.
next3d_present:
    ld a, (next3d_mode)
    or a
    ret z
    ld a, (next3d_flags)
    rra
    ret c
    ; The frame ISR has just run: passing this line again means another frame.
    call next3d_line
    ld (hl), a
    inc hl
    ld (hl), 0
    ld hl, next3d_flags
    bit 2, (hl)
    jr nz, next3d_inited
    set 2, (hl)
    xor a
    call next3d_call_pump
next3d_inited:
    ld a, (next3d_cache_dirty)
    or a
    jr z, next3d_present_step
    call next_extension_restore
    ld hl, next3d_cache
    ld a, B3_SYNC
    call next3d_call_pump
    xor a
    ld (next3d_cache_dirty), a
next3d_present_step:
    ld a, (_netchesszx_piece_set_index)
    add a, a
    ld b, a
    ld a, (_spectrum_gui_board_flipped)
    or b
    ld b, a
    ld a, (next3d_coord)
    ld c, a
    ld a, B3_PRESENT
    call next3d_call_pump
    cp 1
    jr z, next3d_present_step
    push af
; Within 16 lines of the frame edge, stay masked until it is counted: IM1
; and the COMMIT window can then neither miss it nor count it twice.
next3d_frame_edge:
    call next3d_tick
    cp 256 - 8
    jr nc, next3d_frame_edge
    cp 123
    jr c, next3d_frame_edge_ok
    ld a, (next3d_phase)
    cp 8
    jr c, next3d_frame_edge
next3d_frame_edge_ok:
    pop af
    ei
    cp 2
    ld e, B3_COMMIT
    jr z, next3d_wait_frame
    ld hl, next3d_flags
    bit 1, (hl)
    jr nz, next3d_recommit_wait
    ld a, (_netchesszx_board_theme_index)
    ld hl, next3d_applied_theme
    cp (hl)
    ret z
next3d_recommit_wait:
    ld e, B3_RECOMMIT
; FRAMES stays in D: nextreg_read reloads BC on every call.
next3d_wait_frame:
    ld hl, 0x5c78
    ld d, (hl)
next3d_wait_raster:
    call next3d_line
    sub 28 / 2
    cp 176 / 2 - 28 / 2
    jr nc, next3d_commit_now
    ld a, (0x5c78)
    cp d
    jr nz, next3d_commit_now
    push de
    call _spectrum_uart_background_pump
    pop de
    jr next3d_wait_raster
next3d_commit_now:
    ld a, (_netchesszx_board_theme_index)
    ld d, a
    ld a, e
    call next3d_call
    or a
    jr z, next3d_committed
    call next3d_line
    ld (hl), a
    inc hl
    ld (hl), 0
    jr next3d_present_step
next3d_committed:
    ld a, d
    ld (next3d_applied_theme), a
    ld hl, next3d_flags
    res 1, (hl)
    ei
    ret

; Returns DI: a redraw runs with IM1 out and counts its own frames.
next3d_call_pump:
    call next3d_call
    push af
    call next3d_tick
    call _spectrum_uart_background_pump
    pop af
    ret

; Called under DI at least once per frame; A = distance from the entry line.
; The third FRAMES byte is left to the ROM: the application only reads the
; low word.
next3d_tick:
    call next3d_line
    sub (hl)
    inc hl
    cp (hl)
    ld (hl), a
    ret nc                      ; still the same frame
    ld hl, 0x5c78
    inc (hl)
    ret nz
    inc l
    inc (hl)
    ret

; A = active video line / 2, HL = next3d_phase. NEXTREG reads keep CF.
next3d_line:
    call next3d_line_high
    ld a, 0x1f
    call nextreg_read
    inc a
    dec a
    ; Low byte 0: bit 8 may predate the carry, so take it again. One reread
    ; is enough and cannot spin if the register never moves.
    call z, next3d_line_high
    rra
    ld hl, next3d_phase
    ret
; CF = line bit 8, A = 0.
next3d_line_high:
    ld a, 0x1e
    call nextreg_read
    srl a
    ret

; Suspend while another page owns the board rectangle; keep the header tilemap live.
next3d_suspend:
    ld a, (next3d_mode)
    or a
    ret z
    ld a, (next3d_flags)
    and B3F_INITED
    or B3F_SUSPENDED
    ld (next3d_flags), a
    push bc
    ld bc, 0x123b
    xor a
    out (c), a
    pop bc
    DEFB 0xed, 0x91, 0x6b, 0xe1
    ret

next3d_refresh:
    ld a, (next3d_mode)
    or a
    ret z
    xor a
    ld (next3d_coord), a
    dec a
    ld (next3d_applied_theme), a
    ld a, (next3d_flags)
    and B3F_INITED
    or B3F_COMMIT
    ld (next3d_flags), a
    ret

; HL points to display row, column and the existing 2D highlight flag.
next3d_mark_coord:
    inc hl
    inc hl
    ld a, (hl)
    or a
    jr z, next3d_store_coord
    dec hl
    ld c, (hl)
    dec hl
    ld a, (hl)
    add a, a
    add a, a
    add a, a
    add a, c
    inc a
next3d_store_coord:
    ld (next3d_coord), a
    ret

; A changed Setup choice repaints the board through the usual area entry.
_spectrum_next_3d_apply_setup_view:
    ld hl, _spectrum_next_3d_start_view
    ld a, (next3d_mode)
    cp (hl)
    ret z
    push af
    call _spectrum_next_3d_toggle
    pop bc
    ld a, (next3d_mode)
    cp b
    ret z
    jp _spectrum_gui_restore_board_area

_spectrum_next_3d_toggle:
    ld a, (next3d_mode)
    or a
    jr nz, next3d_toggle_off
    ld a, 1
    call nextreg_read
    cp 0x30
    jr c, next3d_old_core
    jr nz, next3d_enter
    ld a, 0x0e
    call nextreg_read
    cp 6
    jr c, next3d_old_core
next3d_enter:
    call _spectrum_next_sprites_hide_all
    ld a, 1
    ld (next3d_mode), a
    ld (_spectrum_next_3d_start_view), a
    jp next3d_refresh
next3d_toggle_off:
    xor a
    ld (_spectrum_next_3d_start_view), a
_spectrum_next_3d_leave:
    call next3d_suspend
    xor a
    ld (next3d_mode), a
    ret
next3d_old_core:
    xor a
    ld (_spectrum_next_3d_start_view), a
    ld hl, next3d_core_message
    jp _spectrum_gui_notify_persistent
next3d_core_message:
    DEFB "CORE 3.0.6 REQUIRED", 0
