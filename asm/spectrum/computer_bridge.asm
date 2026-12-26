; The application calls from the resident loop, never inside an overlay.
SECTION code_user

PUBLIC _computer_load, _computer_search
PUBLIC _computer_wait_frame, _computer_think, _computer_cancel
PUBLIC ponder_state, ponder_undo, ponder_move
EXTERN ovl_dat_read, _netchesszx_cpu_level

IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/spectrum/computer_next.inc"
ELSE

IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/spectrum/computer_spxn.inc"

; Trade BC bytes (a multiple of four) between HL and DE.
computer_exchange:
    REPT 4
    ld a, (de)
    ldi
    dec hl
    ld (hl), a
    inc hl
    ENDR
    jp pe, computer_exchange
    ret
ELSE
; Classic 48K/128K + divMMC zero-swap THINK bridge: CX5 fills divMMC bank 14
; and borrowed cold RAM 0x9000..0xb5ff once at _computer_load (backed up once to
; banks 12 and 13 and restored once at _computer_unload). No swap runs per move.
PUBLIC _computer_unload
EXTERN _spectrum_overlay_loaded_id
EXTERN _spectrum_net_runtime_wait_frame_plain, spectrum_frame_woke, _spectrum_gui_tick
EXTERN _spectrum_board_apply_trusted_move_with_undo, _spectrum_board_undo_restore

INCLUDE "cx5_classic.inc"
INCLUDE "asm/esxdos/classic_dat.inc"

computer_port   EQU 0xe3
computer_engine EQU 0x8e                ; CONMEM | 14
computer_code   EQU 0x8c                ; CONMEM | 12
computer_saved  EQU 0x8d                ; CONMEM | 13
computer_dat    EQU classic_cpu_dat     ; classic_image_size B + THINK
computer_book_dat EQU computer_dat + classic_image_size + (classic_window_end - classic_think_at)
computer_book_len EQU 2048 + classic_book_code_size + classic_relac_size
ASSERT (computer_dat & 0xff) = 0
ASSERT (computer_book_dat & 0xff) = 0
ASSERT (classic_think_at & 0xff) = 0
ASSERT 0x2900 + 2048 + classic_book_code_size = classic_relac_at
ASSERT 0x2900 + computer_book_len <= 0x3de0

computer_load_think EQU 13
computer_search_svc EQU 16
computer_slice_svc  EQU 19
computer_turn_svc   EQU 22
computer_reply_svc  EQU 25
computer_cancel_svc EQU 28

ponder_state    EQU 0x65c0              ; 1 B inside idle _mqtt_stream (< 0x65d9)
ponder_undo     EQU 0x65c1              ; 5 B
ponder_move     EQU 0x65c6              ; 6 B

SECTION bss_user
computer_loaded: DEFS 1
SECTION code_user

; Backup cold resident [0x9000, 0xAD00) into bank 12 and [0xAD00, 0xB600) into
; bank 13, then load bank 14, CX5 HIGH (0x9000), and THINK page (0xB200).
; L = 1 when ready, L = 0 (with cold RAM restored) on read/verify failure.
_computer_load:
    ld a, (computer_loaded)
    or a
    jp nz, computer_load_warm
    dec a
    ld (_spectrum_overlay_loaded_id), a
    ld a, computer_code
computer_own_bank:
    out (computer_port), a
    ld hl, 0x3de0                       ; ovl_div_sig_addr
    ld (hl), 0
    ld l, 0xf9                          ; esxDOS NMI bank shadow
    ld c, a
    and 0x3f
    ld (hl), a
    ld a, c
    inc a
    cp computer_engine + 1
    jr nz, computer_own_bank
    xor a
    out (computer_port), a
    call computer_backup_window
    ld hl, computer_load_tbl
computer_load_next:
    ld a, (hl)                          ; dat_hi (0 = end)
    or a
    jr z, computer_load_done
    inc hl
    ld d, (hl)                          ; dst_hi
    inc hl
    ld c, (hl)                          ; len_lo
    inc hl
    ld b, (hl)                          ; len_hi
    inc hl
    ld e, (hl)                          ; bank (0 = direct to dst)
    inc hl
    push hl
    push de
    push bc
    ld h, a
    ld l, 0
    ld a, e
    ld e, 0
    or a
    jr z, computer_load_direct
    ld d, 0x90                          ; stage in backed-up cold RAM
computer_load_direct:
    call ovl_dat_read
    pop bc
    pop de
    pop hl
    jr c, computer_load_failed
    ld a, e
    or a
    jr z, computer_load_next
    push hl
    out (computer_port), a
    ld e, 0
    ld hl, 0x9000
    ldir
    xor a
    out (computer_port), a
    pop hl
    jr computer_load_next
computer_load_done:
    ld (ponder_state), a                ; A = 0 from table terminator
    ld l, computer_load_think
    call computer_gate
    dec l
    jr nz, computer_load_failed
    inc l
    ld a, l
    ld (computer_loaded), a
    ret
computer_load_failed:
    call computer_restore_window
    ld l, 0
    ret
computer_load_warm:
    ld l, computer_load_think
    jr computer_gate

; Restore borrowed cold RAM from banks 12/13 when leaving GAME: CPU. L = 1.
_computer_unload:
    ld a, (computer_loaded)
    or a
    jr z, computer_unload_done
    call _computer_cancel
    call computer_restore_window
    xor a
    ld (computer_loaded), a
computer_unload_done:
    ld l, 1
    ret

; Every frame of the game loop. Without a search in progress, the usual wait.
_computer_wait_frame:
    ld a, (ponder_state)
    rra
    jp nc, classic_think_at + 31         ; plain_wait
    ld l, computer_slice_svc
    call computer_gate
    call spectrum_frame_woke
    jp _spectrum_gui_tick

; Every frame of the player's turn.
_computer_think:
    ld a, (_netchesszx_cpu_level)
    cp 10
    jr nc, _computer_cancel
    ld a, (ponder_state)
    and 0xfd
    ret nz                              ; neither 0 nor 2
    ld l, computer_turn_svc
    call computer_gate
    ret nz                              ; else HL = ponder_undo, DE = ponder_move
    push hl
    push de
    call _spectrum_board_apply_trusted_move_with_undo
    pop de
    pop de
    dec l
    ret nz
    ld l, computer_reply_svc
    call computer_gate
    ld hl, ponder_undo
    jp _spectrum_board_undo_restore

; Stop any THINK search in the player's turn and restore history/ring.
_computer_cancel:
    ld a, (ponder_state)
    or a
    ret z
    ld l, computer_cancel_svc
    jr computer_gate

; HL points to a board snapshot, replaced with the coordinate move (6 bytes)
; and the engine's score (2). L = 3 when there is one.
_computer_search:
    ex de, hl
    ld l, computer_search_svc
; L = service offset inside page classic_think_at. Keeps DE on entry, and HL,
; DE and flags on return. Preserves IX/IY.
computer_gate:
    push ix
    push iy
    di
    ld a, computer_engine
    out (computer_port), a
    ld h, classic_think_at / 256
    ei
    call computer_gate_jump
    di
    push af
    call computer_unmap                 ; also catch NMI after the last node
    pop af
    pop iy
    pop ix
    ei
    ret
computer_gate_jump:
    jp (hl)

computer_backup_window:
    xor a
    jr computer_copy_window
computer_restore_window:
    ld a, 1
computer_copy_window:
    ex af, af'
    ld a, computer_code
    ld hl, 0x9000
    ld bc, 0x1d00
    call computer_copy_bank
    ld a, computer_saved
    ld hl, 0xad00
    ld bc, 0x0900
    call computer_copy_bank
    xor a
    out (computer_port), a
    ret
computer_copy_bank:
    out (computer_port), a
    ld de, 0x2000
    ex af, af'
    or a
    jr z, computer_copy_go
    ex de, hl
computer_copy_go:
    ex af, af'
    ldir
    ret

; Table of SHATRANJ.DAT segments loaded by _computer_load:
;   DB dat_off_hi, dst_hi, DW len, DB divmmc_bank (0 = direct RAM load)
computer_load_tbl:
    DEFB computer_dat / 256, 0x20
    DEFW 8192
    DEFB computer_engine
    DEFB computer_book_dat / 256, 0x29
    DEFW computer_book_len
    DEFB computer_saved
    DEFB (computer_dat + 8192) / 256, 0x90
    DEFW classic_high_len
    DEFB 0
    DEFB (computer_dat + classic_image_size) / 256, classic_think_at / 256
    DEFW classic_window_end - classic_think_at
    DEFB 0
    DEFB 0
ENDIF

ENDIF
