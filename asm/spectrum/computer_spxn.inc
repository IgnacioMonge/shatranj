; SpectraNext zero-swap THINK bridge: CX5 borrows logical overlay pages 0..4.
; Page 0 (0x2000) and Page 1 (0x1000) hold core/extension; [0x9000..0xAFFF] swaps
; ONCE with Pages 2..3 on _computer_load and swaps back ONCE on _computer_unload;
; Page 4 (0x1000) holds think_spxn_page.asm (search/THINK/slice/turn/reply/cancel
; + think_ring). Staging 0x6E00..0x6F48 holds loader/swapper and spxn_think_isr.
; ponder_* live inside idle _mqtt_stream (0x6500..0x650B); think_vector/regs/
; stack live above XRAM at SPXN_THINK_VARS (0xFB00..0xFB25), 0 B resident BSS.

PUBLIC _computer_unload
PUBLIC computer_exchange
PUBLIC computer_stage, computer_stage_end, computer_table, computer_snapshot
PUBLIC spxn_resume, spxn_pause, spxn_driver, spxn_call

EXTERN _spectrum_net_runtime_wait_frame_plain
EXTERN spectrum_spxn_frame_woke, _spectrum_gui_tick
EXTERN _spectrum_board_undo_restore, _spectrum_board_apply_trusted_move_with_undo
EXTERN _spxn_overlay_page_table

INCLUDE "asm/spectrum/computer_spxn_stage.inc"
INCLUDE "cx5_spxn.inc"

spxn_pagein   EQU 0x3ff9
spxn_pageout  EQU 0x007c
spxn_set_a    EQU 0x3e33
spxn_push_a   EQU 0x3e81
spxn_pop_a    EQU 0x3e84
spxn_push_b   EQU 0x3e87
spxn_pop_b    EQU 0x3e8a

ponder_state  EQU 0x6500                ; 1 B inside idle _mqtt_stream (< 0x65d9)
ponder_undo   EQU 0x6501                ; 5 B
ponder_move   EQU 0x6506                ; 6 B

spxn_think_load   EQU 0
spxn_think_search EQU 3
spxn_think_slice  EQU 6
spxn_think_turn   EQU 9
spxn_think_reply  EQU 12
spxn_think_cancel EQU 15
spxn_think_warm   EQU 18

think_vector    EQU spxn_think_vars
think_game_sp   EQU think_vector + 2
think_engine_sp EQU think_game_sp + 2
think_regs      EQU think_engine_sp + 2
think_regs_end  EQU think_regs + 20

; spxn_vectors is emitted by tools/build_cx5.py into cx5_spxn.inc (IM2 table in Page 3 RAM).
spxn_isr_plain  EQU computer_stage + computer_isr_plain_at

; Load CX5 + THINK into borrowed pages and swap cold [0x9000..0xAFFF] once. L = 1.
_computer_load:
    ld a, (computer_ram_swapped)
    or a
    jr z, spxn_load_cold
    call _computer_cancel
    ld l, spxn_think_warm
    jr computer_gate
spxn_load_cold:
    call computer_stage                 ; 0x6E00 staged computer_load
    dec l
    jr nz, spxn_load_fail
    xor a
    ld (ponder_state), a
    ld l, spxn_think_load
    call computer_gate
    dec l
    jr z, spxn_load_ok
    call computer_stage + computer_unload_at
spxn_load_fail:
    ld l, 0
    ret
spxn_load_ok:
    inc l
    ret

; Cancel ponder and restore borrowed RAM and overlay pages when leaving GAME: CPU.
_computer_unload:
    ld a, (computer_ram_swapped)
    or a
    call nz, _computer_cancel
    jp computer_stage + computer_unload_at

; Every frame of the game loop. Without a search in progress, the usual wait.
_computer_wait_frame:
    ld a, (ponder_state)
    rra
    jp nc, _spectrum_net_runtime_wait_frame_plain
    ld l, spxn_think_slice
    call computer_gate
    call spectrum_spxn_frame_woke
    jp _spectrum_gui_tick

; Every frame of the player's turn.
_computer_think:
    ld a, (_netchesszx_cpu_level)
    cp 10
    jr nc, _computer_cancel
    ld a, (ponder_state)
    and 0xfd
    ret nz
    ld l, spxn_think_turn
    call computer_gate
    ret nz
    push hl
    push de
    call _spectrum_board_apply_trusted_move_with_undo
    pop de
    pop de
    dec l
    ret nz
    ld l, spxn_think_reply
    call computer_gate
    ld hl, ponder_undo
    jp _spectrum_board_undo_restore

; Stop any THINK search in the player's turn and restore history/ring.
_computer_cancel:
    ld a, (ponder_state)
    or a
    ret z
    ld l, spxn_think_cancel
    jr computer_gate

; HL points to a board snapshot, replaced with the coordinate move (6 B) + score (2 B).
_computer_search:
    ex de, hl
    ld l, spxn_think_search
; L = service offset inside Page 4 (0x1000). Preserves DE on entry, and HL,
; DE and flags on return. Preserves IX/IY. Never enables interrupts with IM1 +
; cartridge paged in; think_spxn_page only switches IM2 + Page 1 via helpers.
computer_gate:
    push ix
    push iy
    ld (computer_snapshot), de
    ld a, l
    ld (computer_result), a
    di
    call spxn_pagein
    ld a, (_spxn_overlay_page_table)
    call spxn_push_b
    ld a, (_spxn_overlay_page_table + 4)
    call spxn_push_a
    ld a, (computer_result)
    ld l, a
    ld h, 0x10
    ld de, (computer_snapshot)
    call cgate_jump
    di
    ld (computer_snapshot), hl
    ld (computer_result), de
    ex af, af'
    call spxn_pop_a
    call spxn_pop_b
    call spxn_pageout
    ex af, af'
    ld hl, (computer_snapshot)
    ld de, (computer_result)
    pop iy
    pop ix
    ei
    ret
cgate_jump:
    jp (hl)

spxn_enter_engine:
    di
    ld a, (spxn_win_a)
spxn_set_engine_a:
    call spxn_set_a
    ld a, spxn_vectors
    ld i, a
    im 2
    ret

spxn_enter_think:
    im 1
    ld a, (_spxn_overlay_page_table + 4)
    jp spxn_set_a

; Synchronous CX5 entry from Page 4 (think_vector already spxn_isr_plain).
spxn_call:
    di
    ld a, (_spxn_overlay_page_table + 1)
    ld (spxn_win_a), a
    call spxn_set_engine_a
    ei
    call 0x2000
    di
    jr spxn_enter_think

; A slice waits here for its interrupt, which the DI of the way back could
; miss; spxn_pause does not come back. finish wants the answer at once: its
; spxn_isr_plain is in the stage, in a 256-byte page with no resident code.
spxn_driver:
    call 0x2000
    ld hl, ponder_state
    inc (hl)
    ld a, (think_vector + 1)
    cp spxn_isr_plain / 256
    jr nz, ASMPC
    di
    jr spxn_to_game

spxn_pause:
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
spxn_to_game:
    ld hl, spxn_isr_plain
    ld (think_vector), hl
    ld sp, (think_game_sp)
    call spxn_enter_think
    pop iy
    pop ix
    ret

; HL = spxn_pause or spxn_isr_plain: run engine on Page 1 with IM2 until INT or done.
spxn_resume:
    push ix
    push iy
    ld (think_game_sp), sp
    ld (think_vector), hl
    call spxn_enter_engine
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
