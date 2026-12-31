; SpectraNext zero-swap THINK + CX1.2 bridge: CX5 borrows logical overlay pages 0..4
; from SHATRANJ.DAT (Page 0 at 0x2000, Page 1 at 0x1000, Pages 2..3 back up [0x9000..0xAFFF]
; once on _computer_load, Page 4 at 0x1000 holds think_spxn_page.asm + CX1.2 services).
; When 0:SHATRANJ.OVL + 0:SHATRANJ.NET are verified (by STUDY-staged probe at 0xF400),
; Page 4 reserves 3 dynamic SRAM pages and CX1.2 lazily borrows OVL pages P5..P10
; (8 net pages + P9 4 KiB Page-B cache). Unpaged XFS net/OVL I/O runs from the ROWS
; zero tail (0x6B56..0x6C1B) loaded into main RAM by computer_load_body.
; Staging 0x6E00..0x6F48 holds loader/swapper/dyn-alloc and 0x6E6E main-RAM IM2 vector.
; ponder_* + dyn_pages live inside idle _mqtt_stream (0x6500..0x650E); think_vector/
; regs/stack/net shadows live at SPXN_THINK_VARS (0xFB00..0xFB33), 0 B resident BSS.

PUBLIC _computer_unload, _computer_probe_net
PUBLIC computer_exchange
PUBLIC computer_stage, computer_stage_end, computer_table, computer_snapshot
PUBLIC spxn_resume, spxn_pause, spxn_driver, spxn_call, spxn_open_slot0

EXTERN _spectrum_net_runtime_wait_frame_plain
EXTERN spectrum_spxn_frame_woke, _spectrum_gui_tick
EXTERN _spectrum_board_undo_restore, _spectrum_board_apply_trusted_move_with_undo
EXTERN _spxn_overlay_page_table
EXTERN ovl_spxn_restore_all_borrowed, ovl_spxn_page_total, ovl_spxn_wait_space_up
EXTERN ovl_filename
EXTERN _esx_fopen, _esx_handle
EXTERN _spxn_regs, _spxn_rom_error_clear, _spxn_rom_ixcall
EXTERN asm_z80_push_di, asm_z80_pop_ei

INCLUDE "asm/spectrum/computer_spxn_stage.inc"
INCLUDE "cx5_spxn.inc"

; Cold-boot CX1.2 probe (runs before CONFIG while $3F6F still holds launch slot):
;   - Installed / local launch (launch_slot == 0):
;       Verify 0:SHATRANJ.OVL + 0:SHATRANJ.NET -> (spxn_net_avail) = 1,
;       (spxn_direct_staged) = 0.
;   - Direct HTTPS / remote launch (launch_slot != 0, FW >= 1.4):
;       Never reuse or depend on local flash files. Stage SHATRANJ.OVL ->
;       /SNXOVL.TMP and SHATRANJ.NET -> /SNXNET.TMP from the remote launch slot
;       into uncommitted local RAM XFS via controller cp ($3EF0 op 6) while
;       $3F6F still selects the launch mount, then verify both ->
;       (spxn_net_avail) = 1, (spxn_direct_staged) = 1 (zero flash writes;
;       spxn_direct_staged survives mid-game CX1.0 fallback for OVL restore).
;   - Any failure -> (spxn_net_avail) = 0 (clean CX1.0 fallback).
_computer_probe_net:
    xor a
    ld (spxn_net_avail), a
    ld (spxn_direct_staged), a
    call spxn_read_cur_slot
    or a
    jr nz, cpn_direct_launch
    ld hl, ovl_filename
    ld de, spxn_net_src
    jp computer_probe_stage
cpn_direct_launch:
    call spxn_direct_cp_cx12
    ret c
    ld hl, spxn_tmp_ovl
    ld de, spxn_tmp_net
    call computer_probe_stage
    ld a, (spxn_net_avail)
    or a
    ret z
    ld (spxn_direct_staged), a          ; 1 = Direct HTTPS RAM-staged (/SNX*.TMP)
    ret

spxn_read_cur_slot:
    call asm_z80_push_di
    push iy
    call spxn_pagein
    ld a, (0x3f6f)
    ld b, a
    call spxn_pageout
    pop iy
    call asm_z80_pop_ei
    ld a, b
    ret

; Copies SHATRANJ.OVL and SHATRANJ.NET from the current remote launch slot
; ($3F6F) into uncommitted local RAM XFS (/SNXOVL.TMP, /SNXNET.TMP).
spxn_direct_cp_cx12:
    ld hl, ovl_filename
    ld de, spxn_tmp_ovl
    call spxn_direct_cp_file
    ret c
    ld hl, spxn_net_src
    ld de, spxn_tmp_net
spxn_direct_cp_file:
    call ovl_spxn_wait_space_up
    ld (_spxn_regs + 5), hl
    ld (_spxn_regs + 3), de
    ld hl, spxn_cp_cmd
    ld (_spxn_regs + 1), hl
    ld a, 6                             ; CONTROLLER_ENGINE
    ld (_spxn_regs), a
    call _spxn_rom_error_clear
    ld hl, 0x3ef0                       ; ROM_SPECTRANEXT
    call _spxn_rom_ixcall
    bit 0, l
    ret z
    scf
    ret

spxn_net_src:
    DEFM "SHATRANJ.NET"
    DEFB 0
spxn_tmp_ovl:
    DEFM "/SNXOVL.TMP"
    DEFB 0
spxn_tmp_net:
    DEFM "/SNXNET.TMP"
    DEFB 0
spxn_cp_cmd:
    DEFM "cp"
    DEFB 0

; Wait for SPACE release and open ASCIIZ path HL on slot 0. When
; (spxn_direct_staged) != 0 (Direct HTTPS RAM-staged CX1.2), redirect
; SHATRANJ.OVL -> /SNXOVL.TMP and SHATRANJ.NET -> /SNXNET.TMP.
; Out: CF=0 ok, CF=1 error. Preserves IX, IY.
spxn_open_slot0:
    ld a, (spxn_direct_staged)
    or a
    jr z, sos_open
    ld de, ovl_filename
    or a
    sbc hl, de
    ld hl, spxn_tmp_ovl
    jr z, sos_open
    ld hl, spxn_tmp_net
sos_open:
    call ovl_spxn_wait_space_up
    call _esx_fopen
    ld a, (_esx_handle)
    or a
    ret nz
    scf
    ret

spxn_pagein   EQU 0x3ff9
spxn_pageout  EQU 0x007c
spxn_set_a    EQU 0x3e33
spxn_set_b    EQU 0x3e36
spxn_push_a   EQU 0x3e81
spxn_pop_a    EQU 0x3e84
spxn_push_b   EQU 0x3e87
spxn_pop_b    EQU 0x3e8a

ponder_state  EQU 0x6500                ; 1 B inside idle _mqtt_stream (< 0x652B)
ponder_undo   EQU 0x6501                ; 5 B
ponder_move   EQU 0x6506                ; 6 B

spxn_think_load   EQU 0
spxn_think_search EQU 3
spxn_think_slice  EQU 6
spxn_think_turn   EQU 9
spxn_think_reply  EQU 12
spxn_think_cancel EQU 15
spxn_think_warm   EQU 18
spxn_think_prep   EQU 21
spxn_think_post   EQU 24

think_vector    EQU spxn_think_vars
think_game_sp   EQU think_vector + 2
think_engine_sp EQU think_game_sp + 2
think_regs      EQU think_engine_sp + 2
think_regs_end  EQU think_regs + 20

; spxn_vectors is emitted by tools/build_cx5.py into cx5_spxn.inc (0xAB00 = 0x6E*257 -> 0x6E6E).
spxn_isr_plain  EQU computer_stage + computer_isr_plain_at

; Load CX5 + THINK into borrowed pages and swap cold [0x9000..0xAFFF] once. L = 1.
_computer_load:
    ld a, (computer_ram_swapped)
    or a
    jr z, spxn_load_cold
    call _computer_cancel
    ld l, spxn_think_warm
    jp computer_gate
spxn_load_cold:
    call computer_stage                 ; 0x6E00 staged computer_load (also loads ROWS + 0x6B56 IO)
    dec l
    jr nz, spxn_load_fail
    xor a
    ld (ponder_state), a
    ld (computer_ovl_borrowed), a
    ld (computer_dyn_count), a
    ld a, (ovl_spxn_page_total)
    ld e, a
    ld l, spxn_think_load
    call computer_gate
    dec l
    jr z, spxn_load_ok
    call _computer_unload
spxn_load_fail:
    ld l, 0
    ret
spxn_load_ok:
    ld l, 1
    ret

; Cancel ponder, restore any borrowed P5..P10 from 0:SHATRANJ.OVL (while 0x6B56 IO
; is still live), then staged unload frees dynamic pages, unswaps [0x9000..0xAFFF],
; and restores P0..P4 from SHATRANJ.DAT.
_computer_unload:
    ld a, (computer_ram_swapped)
    or a
    jr z, spxn_unload_stage
    call _computer_cancel
    call ovl_spxn_restore_all_borrowed
    jr c, spxn_load_fail
spxn_unload_stage:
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
    jp computer_gate

; HL points to a board snapshot, replaced with the coordinate move (6 B) + score (2 B).
_computer_search:
    push hl
    ex de, hl
    ld l, spxn_think_prep
    call computer_gate                  ; L = 0xFF if ready, else 0..5 to stream net
    ld a, l
    inc a
    jr z, cs_ready
    dec a
    push af
    call spxn_cpu_io_base + spxn_net_load_at
    sbc a, a                            ; 0 on ok (CF=0), 0xFF on error (CF=1)
    pop de                              ; D = want_slot (0..5)
    ld e, a
    ld l, spxn_think_post
    call computer_gate
cs_ready:
    pop de
    ld l, spxn_think_search
    jp computer_gate

; L = service offset inside Page 4 (0x1000). Preserves DE on entry, and HL,
; DE and flags on return. Preserves IX/IY. Never enables interrupts with IM1 +
; cartridge paged in; think_spxn_page only switches IM2 + Page 1/0 via helpers.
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
    ld a, (spxn_win_b)
    call spxn_set_b
    ld a, (spxn_win_a)
spxn_set_engine_a:
    call spxn_set_a
    ld a, spxn_vectors
    ld i, a
    im 2
    ret

spxn_enter_think:
    im 1
    ld a, (_spxn_overlay_page_table)
    call spxn_set_b
    ld a, (_spxn_overlay_page_table + 4)
    jp spxn_set_a

; Synchronous CX5 entry from Page 4 (think_vector already spxn_isr_plain).
; Page B is already Engine Page 0 (computer_gate pushed it); set both shadows first.
spxn_call:
    di
    ld a, (_spxn_overlay_page_table)
    ld (spxn_win_b), a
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

; HL = spxn_pause or spxn_isr_plain: run engine on Page A+B shadows with IM2 until INT or done.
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
