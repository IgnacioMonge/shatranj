; Z80N 32-unit NNUE v2 kernel (Next 2 MB, page 104, MMU4 0x8000..0x9FFF).
; Architecture: SCReLU (H=32, OB=4, KB=2, R=2) + 8-slot Finny table.
; Memory map while running (interrupt-safe, EI enabled until final MMU4 switch):
;   MMU0 (0x0000..0x1FFF): weights (pages 96..101; 32 B/sq, 2 pieces x 2 colors/page)
;   MMU1 (0x2000..0x3FFF): page 14 (0-wait CX5 core + WORK BH), UNTOUCHED
;   MMU2 (0x4000..0x5FFF): page 10 (screen + 0x5C78 FRAMES), UNTOUCHED
;   MMU3 (0x6000..0x7FFF): page 89 (EVAL/ROWS/stack/IM2 0x7E00), UNTOUCHED
;   MMU4 (0x8000..0x9FFF): page 104 (this kernel, nn_isr, Finny state, acc_buf[0..19])
;   MMU5 (0xA000..0xBFFF): page 91 (XBASE + ARENA/IX frames), UNTOUCHED
;   MMU6 (0xC000..0xDFFF): T[ob][0][32][256] (pages 102/106/108/110)
;   MMU7 (0xE000..0xFFFF): T[ob][1][32][256] (pages 103/107/109/111)

IFNDEF NN_BH_HI
NN_BH_HI        EQU 0x3E
ENDIF
IFNDEF NN_STACK_OK_VAR
NN_STACK_OK_VAR EQU 0               ; set to nn_stack_ok address in CX5 (MMU1/MMU5)
ENDIF

FRAME           EQU 52
NN_MAX_PLY      EQU 20
S_COLOR         EQU 0
S_PLY           EQU 5
S_LEFT          EQU 14
S_FLAGS         EQU 36

P_FROM          EQU 15 - FRAME
P_MAN           EQU 16 - FRAME
P_TO            EQU 17 - FRAME
P_PUT           EQU 18 - FRAME
P_TAKEN         EQU 19 - FRAME
P_PASS          EQU 22 - FRAME
P_ROOK          EQU 23 - FRAME
P_EXTRA         EQU 24 - FRAME
P_SPEC          EQU 51 - FRAME

    ORG 0x8000
nn_org:

; ---------------------------------------------------------------------------
; IM2 interrupt handler at 0x8000 while MMU4 = 104 (think_isr lives at 0x8000
; in page 90). Preserves ALL flags and registers; increments FRAMES once and
; records a deferred interrupt bit for THINK pause after leaving NN32.
; ---------------------------------------------------------------------------
nn_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, nn_irq_flag
    set 0, (hl)                     ; preserves S/Z/H/P/N/C
    pop hl
    ei
    reti

ASSERT ($ - nn_org) <= 0x0020
    defs 0x0020 - ($ - nn_org)

; Fixed entry vectors (known at build time from page 104 base):
nn_init_vec:    jp nn_init_root     ; +0x0020: init acc[0]/Finny from BH -> A=irq_flag, DI!
nn_eval_vec:    jp nn_eval          ; +0x0023: in IX=frame -> out HL=D (signed), A=irq_flag, DI!

nn_irq_flag:    defb 0
nn_target_ply:  defb 0
nn_leaf_flag:   defb 0
nn_local_ok:    defb 0
nn_last_top:    defb 0
nn_cur_mmu0:    defb 0xff
nn_cur_mmu6:    defb 0xff
nn_finny_valid: defb 0
nn_cur_hi_xor:  defb 0
nn_cur_row_xor: defb 0
nn_cur_lo_xor:  defb 0
nn_cur_kb_add:  defb 0
nn_cur_phase:   defb 0
nn_finny_off:   defb 0
nn_fast_ws:     defb 0
nn_fast_bs:     defb 0
nn_fast_mir_dx: defb 0
nn_fast_kb_del: defb 0
nn_fast_d_b:    defb 0
nn_tmp_src_ply: defb 0
nn_tmp_cur_st:  defb 0
nn_tmp_changed: defb 0
nn_tmp_v:       defb 0
nn_tmp_bit:     defb 0
nn_tmp_st_or:   defb 0
nn_tmp_king:    defb 0
nn_tmp_half_off: defb 0
nn_tmp_cnt:     defb 0
nn_eval_wptr:   defw 0
nn_eval_bptr:   defw 0
nn_tmp_src:     defw 0
nn_tmp_dst:     defw 0
nn_tmp_frame:   defw 0

INCLUDE "nn32_meta.inc"

; ---------------------------------------------------------------------------
; Compute root acc_buf[0] from BH[0..31] via Finny cache and init per-ply metadata.
; Entry: MMU4 = 104, MMU1 = page 14 (BH at NN_BH_HI << 8). Preserves IX, IY.
; ---------------------------------------------------------------------------
nn_init_root:
    xor a
    ld (nn_local_ok), a
IF NN_STACK_OK_VAR
    ld (NN_STACK_OK_VAR), a
ENDIF
    ld (nn_last_top), a
    ld (nn_finny_valid), a
    ld (nn_ph), a
    dec a
    ld (nn_cur_mmu0), a

    ld hl, nn_has
    ld b, NN_MAX_PLY
    xor a
nn_ir_clr:
    ld (hl), a
    inc l
    djnz nn_ir_clr
    ld a, 7
    ld (nn_has), a
    ld a, 3                         ; fallback king bucket state (e1/e8)
    ld (nn_ws), a
    ld (nn_bs), a

    ld bc, 0x2000                   ; B = 32 slots, C = 0
nn_ir_scan:
    ld h, NN_BH_HI
    ld l, c
    ld l, (hl)
    ld a, l
    cp 0x7f
    jr z, nn_ir_snext
    cp 0x44
    jr c, nn_ir_snext
    cp 0xbc
    jr nc, nn_ir_snext
    ld a, (hl)
    ld d, a                         ; D = piece code
    and 7
    dec a
    cp 6
    jr nc, nn_ir_snext
    inc a                           ; A = piece type 1..6
    cp 6
    jr nz, nn_ir_phase
    ld a, l
    and 15
    ld hl, nn_kstate_tab
    defb 0xed, 0x31                 ; HL = &nn_kstate_tab[mb & 15]
    ld a, (hl)
    bit 7, d
    jr nz, nn_ir_bk
    ld (nn_ws), a
    jr nn_ir_snext
nn_ir_bk:
    ld (nn_bs), a
    jr nn_ir_snext
nn_ir_phase:
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, (nn_ph)
    add a, (hl)
    ld (nn_ph), a
nn_ir_snext:
    inc c
    djnz nn_ir_scan

    ld a, (nn_ws)
    call nn_finny_refresh
    ld de, acc_buf
    ld bc, 32
    ldir

    ld a, (nn_bs)
    or 4
    call nn_finny_refresh
    ld de, acc_buf + 32
    ld bc, 32
    ldir

    di
    ld hl, nn_irq_flag
    ld a, (hl)
    ld (hl), 0
    ret

; ---------------------------------------------------------------------------
; Main evaluation entry for frame IX.
; Entry: IX = current search frame, MMU4 = 104, EI active.
; Exit:  HL = signed D (16-bit two's complement NN correction), A = nn_irq_flag
;        cleared atomically under DI! MMU6 = 0, MMU7 = 1 restored.
; Preserves IX, IY. Caller restores MMU4 = 90 immediately and runs EI / defer.
; ---------------------------------------------------------------------------
nn_eval:
    ld a, 0xff
    ld (nn_cur_mmu0), a
    ld (nn_cur_mmu6), a

    ld a, (ix + S_PLY)
    or a
    jr nz, nn_non_root

    ld a, (nn_ph)
    ld (nn_cur_phase), a
    ld hl, acc_buf
    ld de, acc_buf + 32
    call nn_run_w_b
    jp nn_eval_exit

nn_non_root:
    ld (nn_target_ply), a
    cp 17
    jr nc, nn_force_leaf
    ld a, (ix + S_LEFT)
    dec a
    cp 127
    sbc a, a                        ; 0xFF if store (1 <= S_LEFT < 128), 0x00 if leaf
    and 1
    jr nn_set_leaf
nn_force_leaf:
    xor a
nn_set_leaf:
    ld (nn_leaf_flag), a

    ; Invalidate any per-ply metadata above caller's nn_stack_ok watermark.
IF NN_STACK_OK_VAR
    ld a, (NN_STACK_OK_VAR)
ELSE
    ld a, (nn_local_ok)
ENDIF
    ld b, a                         ; B = ok
    ld a, (nn_last_top)
    cp b
    jr c, nn_sync_done
    jr z, nn_sync_done
    ld h, nn_meta_page >> 8
nn_sync_loop:
    ld l, a
    set 6, l
    ld (hl), 0
    dec a
    cp b
    jr nz, nn_sync_loop
    ld (nn_last_top), a
nn_sync_done:

    ; Unified normal non-king move gate: skip nn_update_phase & nn_prep_half when eligible.
    ld a, (ix + S_FLAGS)
    dec a
    jp z, nn_fallback_eval
    ld a, (ix + P_SPEC)
    or a
    jp nz, nn_fallback_eval
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jp nz, nn_fallback_eval
    and 7
    cp 6
    jp z, nn_fallback_eval

    ; Normal non-king move at ply p: check if parent p - 1 already has W+B+phase valid.
    ld a, (nn_target_ply)
    dec a                           ; A = p - 1
    set 6, a
    ld l, a
    ld h, nn_meta_page >> 8
    ld a, (hl)
    and 7
    cp 7
    jp z, nn_fast_ready

    ; Recover missing normal/null ancestors from ok = nn_last_top .. p - 1 if free of kings/specials.
    ld a, (nn_last_top)
    ld d, a                         ; D = ok
    ld a, (nn_target_ply)
    dec a
    sub d                           ; steps = (p - 1) - ok
    jp c, nn_fallback_eval
    jp z, nn_fallback_eval
    ld c, a                         ; C = count >= 1
    ld l, d
    set 6, l
    ld a, (hl)
    and 7
    cp 7
    jp nz, nn_fallback_eval

    push ix
    ld a, c                         ; steps back = (p - 1) - ok -> frame[ok + 1]
    call nn_ix_back
    ld (nn_tmp_frame), hl
    push hl
    pop ix
    ld b, c                         ; B = count
nn_anc_chk:
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_anc_chk_ok
    ld a, (ix + P_SPEC)
    or a
    jp nz, nn_anc_chk_fail
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jp nz, nn_anc_chk_fail
    and 7
    cp 6
    jp z, nn_anc_chk_fail
nn_anc_chk_ok:
    ld de, FRAME
    add ix, de
    djnz nn_anc_chk

    ; All ancestors ok+1..p-1 are normal/null non-king: populate W+B+phase together.
    ld a, (nn_last_top)
    ld e, a                         ; E = ok
    ld h, nn_meta_page >> 8
    ld a, e
    or nn_ws & 255
    ld l, a
    ld c, (hl)
    ld a, e
    or nn_bs & 255
    ld l, a
    ld b, (hl)
    call nn_setup_fast_wb           ; preserves B, C, DE

    ld a, e
    or nn_ph & 255
    ld l, a
    ld a, (hl)
    ld (nn_cur_phase), a
    push de
    ld a, e
    call nn_acc_ptr
    ld (nn_tmp_src), hl
    pop de
    ld ix, (nn_tmp_frame)
    inc e                           ; E = q = ok + 1
    ld a, (nn_target_ply)
    sub e                           ; (p - (ok + 1)) = (p - 1) - ok >= 1
    ld (nn_tmp_cnt), a
nn_fast_anc_loop:
    ld hl, (nn_tmp_src)
    ld bc, 64
    add hl, bc
    ld (nn_tmp_dst), hl
    ld a, (nn_cur_phase)
    ld c, a
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_fa_ph_ok
    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_fa_ph_ok
    and 7
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, c
    sub (hl)
    ld c, a
    ld a, c
    ld (nn_cur_phase), a
nn_fa_ph_ok:
    push de
    call nn_apply_fast_move_64
    pop de
    ld h, nn_meta_page >> 8
    ld a, e
    or nn_ws & 255
    ld l, a
    ld a, (nn_fast_ws)
    ld (hl), a
    ld a, e
    or nn_bs & 255
    ld l, a
    ld a, (nn_fast_bs)
    ld (hl), a
    ld a, e
    or nn_ph & 255
    ld l, a
    ld a, (nn_cur_phase)
    ld (hl), a
    ld a, e
    set 6, a
    ld l, a
    ld (hl), 7
    ld hl, (nn_tmp_dst)
    ld (nn_tmp_src), hl
    inc e
    push de
    ld de, FRAME
    add ix, de
    pop de
    ld hl, nn_tmp_cnt
    dec (hl)
    jr nz, nn_fast_anc_loop

    pop ix                          ; restore IX = frame[p]
    ld a, (nn_target_ply)
    dec a
IF NN_STACK_OK_VAR
    ld (NN_STACK_OK_VAR), a
ELSE
    ld (nn_local_ok), a
ENDIF
    ld (nn_last_top), a
    ; The loop left both views and nn_tmp_src at p - 1. Only a capture changes phase.
    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_fr_go
    and 7
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, (nn_cur_phase)
    sub (hl)
    ld (nn_cur_phase), a
    jr nn_fr_go

nn_anc_chk_fail:
    pop ix
nn_fallback_eval:
    call nn_update_phase
    jp nn_general_path

; Parent p - 1 is ready (W+B+phase valid) and ply p is a normal non-king move.
nn_fast_ready:
    ld a, (nn_target_ply)
    dec a
    ld e, a                         ; E = p - 1
    ld h, nn_meta_page >> 8
    or nn_ph & 255
    ld l, a
    ld c, (hl)                      ; C = nn_ph[p - 1]
    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_fr_ph_set
    and 7
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, c
    sub (hl)
    ld c, a
nn_fr_ph_set:
    ld a, c
    ld (nn_cur_phase), a

    ld h, nn_meta_page >> 8
    ld a, e
    or nn_ws & 255
    ld l, a
    ld c, (hl)
    ld a, e
    or nn_bs & 255
    ld l, a
    ld b, (hl)
    call nn_setup_fast_wb           ; sets White view & W->B flip deltas; preserves E

    ld a, e
    call nn_acc_ptr                 ; HL = acc[p - 1] (W)
    ld (nn_tmp_src), hl

nn_fr_go:
    ld a, (nn_leaf_flag)
    or a
    jp nz, nn_fast_store

    ; --- Super-fast fused leaf (single W->B MMU0 & ptr progression) ---
    call nn_map_ob_and_bias
    push bc
    ld a, 0xdf
    bit 7, (ix + S_COLOR)
    jr z, nn_fl_db
    ld a, 0xbf
nn_fl_db:
    ld (nn_fast_d_b), a
    xor 0x60                        ; D' for White
    exx
    pop bc                          ; BC' = rounded bias
    ld d, a                         ; D' = White T base - 1
    exx

    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_fl_nv
    ld b, a                         ; B = P_TAKEN
    ld h, piece_page >> 8
    ld l, a
    ld c, (hl)                      ; C = piece_page[P_TAKEN]
    ld l, (ix + P_MAN)
    ld a, (hl)                      ; A = piece_page[P_MAN]
    cp c
    jr z, nn_fl_cap_same
    ld a, b                         ; cross-page capture fallback: A = P_TAKEN
    ld c, (ix + P_TO)
    call nn_map_w32                 ; HL = W_taken_w
    ld de, (nn_tmp_src)             ; acc[p - 1]
    ld bc, scratch
    call nn_victim_half             ; DE -> acc[p-1]+32, BC -> scratch+32, HL -> +32
    call nn_flip_w32_hl             ; HL = W_taken_b (+ MMU0 kb_del if needed)
    call nn_victim_half             ; writes scratch+32
    ld hl, scratch
    ld (nn_tmp_src), hl
nn_fl_nv:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32                 ; HL = W_from_w
    ld a, (ix + P_TO)
    call nn_sq_de_same_piece        ; DE = W_to_w
    push de
    exx
    pop hl                          ; HL' = W_to_w (D' & BC' already set)
    exx
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_leaf_half               ; BC -> src_b, HL -> W_from_w+32, HL' -> W_to_w+32
    call nn_flip_w32_hl             ; HL = W_from_b (+ MMU0 kb_del if needed)
    exx
    ld a, h
    xor 0x0f
    ld h, a
    ld a, l
    sub 32
    ld l, a
    ld a, (nn_fast_mir_dx)
    xor l
    ld l, a                         ; HL' = W_to_b
    ld a, (nn_fast_d_b)
    ld d, a
    exx
    call nn_leaf_half               ; BC = src_b, adds to BC'
nn_fl_exit:
    exx
    push bc
    exx
    pop hl
    jp nn_eval_exit

nn_fl_cap_same:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32                 ; HL = W_from_w (MMU0 holds P_MAN & P_TAKEN)
    ld a, (ix + P_TO)
    call nn_sq_de_same_piece        ; DE = W_to_w, B = sq_hi[P_TO]
    push de
    exx
    pop hl                          ; HL' = W_to_w (D' & BC' already set)
    exx
    push hl                         ; save W_from_w
    ld h, piece_slot >> 8
    ld l, (ix + P_TAKEN)
    ld a, (hl)                      ; piece_slot[P_TAKEN]
    or b                            ; B = sq_hi[P_TO]
    ld d, a                         ; DE = W_taken_w in MMU0 (E already valid)
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_leaf_cap16
    call nn_leaf_cap16
    call nn_flip_w32_hl             ; HL = W_from_b (+ MMU0 kb_del if needed)
    ld a, d
    xor 0x0f
    ld d, a
    ld a, e
    sub 32
    ld e, a
    ld a, (nn_fast_mir_dx)
    xor e
    ld e, a                         ; DE = W_taken_b
    exx
    ld a, h
    xor 0x0f
    ld h, a
    ld a, l
    sub 32
    ld l, a
    ld a, (nn_fast_mir_dx)
    xor l
    ld l, a                         ; HL' = W_to_b
    ld a, (nn_fast_d_b)
    ld d, a
    exx
    call nn_leaf_cap16
    call nn_leaf_cap16
    jr nn_fl_exit

; --- Super-fast unified store + contiguous dot product ---
nn_fast_store:
    ld hl, (nn_tmp_src)
    ld de, 64
    add hl, de
    ld (nn_tmp_dst), hl
    call nn_apply_fast_move_64

    ld a, (nn_target_ply)
    ld e, a
    ld h, nn_meta_page >> 8
    or nn_ws & 255
    ld l, a
    ld a, (nn_fast_ws)
    ld (hl), a
    ld a, e
    or nn_bs & 255
    ld l, a
    ld a, (nn_fast_bs)
    ld (hl), a
    ld a, e
    or nn_ph & 255
    ld l, a
    ld a, (nn_cur_phase)
    ld (hl), a
    ld a, e
    set 6, a
    ld l, a
    ld (hl), 7

    ld a, e
IF NN_STACK_OK_VAR
    ld (NN_STACK_OK_VAR), a
ELSE
    ld (nn_local_ok), a
ENDIF
    ld hl, nn_last_top
    cp (hl)
    jr c, nn_fs_dot
    ld (hl), a
nn_fs_dot:
    call nn_map_ob_and_bias
    ld hl, (nn_tmp_dst)             ; HL = acc[p] (W)
    ld d, 0xbf
    bit 7, (ix + S_COLOR)
    jr z, nn_fs_go
    ld d, 0xdf
nn_fs_go:
    push de
    call nn_stored_half             ; HL advances +32 -> acc[p] + 32 (B)
    pop de
    ld a, d
    xor 0x60
    ld d, a
    call nn_stored_half
    ld h, b
    ld l, c
    jp nn_eval_exit

; General path (ply p was special/king/null, or ancestor chain had king/special).
nn_general_path:
    xor a
    call nn_prep_half
    ld (nn_eval_wptr), hl
    ld a, 1
    call nn_prep_half
    ld (nn_eval_bptr), hl

    ld a, (nn_leaf_flag)
    or a
    ld a, (nn_target_ply)
    jr nz, nn_gp_top
    dec a
nn_gp_top:
IF NN_STACK_OK_VAR
    ld (NN_STACK_OK_VAR), a
ELSE
    ld (nn_local_ok), a
ENDIF
    ld hl, nn_last_top
    cp (hl)
    jr c, nn_gp_run
    ld (hl), a
nn_gp_run:
    ld hl, (nn_eval_wptr)
    ld de, (nn_eval_bptr)
    call nn_run_w_b

nn_eval_exit:
    sra h
    rr l
    ; Restore MMU6/7 to RAM pages 0/1 strictly BEFORE caller restores MMU4=90.
    defb 0xed, 0x91, 0x56, 0
    defb 0xed, 0x91, 0x57, 1
    di
    ld d, h
    ld e, l
    ld hl, nn_irq_flag
    ld a, (hl)
    ld (hl), 0
    ex de, hl                       ; HL = D, A = missed IRQ flag, DI
    ret

; ---------------------------------------------------------------------------
; Fast W->B Setup & Pointer-Flip Helpers
; ---------------------------------------------------------------------------

; In: C = ws (0..3), B = bs (0..3). Configures nn_cur_* for White and nn_fast_* deltas.
; Destroys A, HL. Preserves BC, DE, IX, IY.
nn_setup_fast_wb:
    ld a, c
    ld (nn_fast_ws), a
    ld a, b
    ld (nn_fast_bs), a
    xor a
    ld (nn_cur_hi_xor), a
    ld (nn_cur_row_xor), a
    ld a, c
    rrca
    sbc a, a
    and 0xe0
    ld (nn_cur_lo_xor), a
    xor a
    bit 1, c
    jr z, nn_sfw_k
    ld a, 3
nn_sfw_k:
    ld (nn_cur_kb_add), a
    ld a, c
    xor b
    ld l, a
    rrca
    sbc a, a
    and 0xe0
    ld (nn_fast_mir_dx), a
    xor a
    bit 1, l
    jr z, nn_sfw_d
    bit 1, c
    ld a, 3
    jr z, nn_sfw_d
    ld a, 0xfd
nn_sfw_d:
    ld (nn_fast_kb_del), a
    ret

; Convert White W32 pointer after 32 x inc l (HL = W_w + 32) to Black W_b + 0,
; updating MMU0 page if White and Black have different kb. Preserves BC, DE, IX, IY.
nn_flip_w32_hl:
    ld a, h
    xor 0x0f
    ld h, a
    ld a, l
    sub 32
    ld l, a
    ld a, (nn_fast_mir_dx)
    xor l
    ld l, a
    ld a, (nn_fast_kb_del)
    or a
    ret z
    push hl
    ld hl, nn_cur_mmu0
    add a, (hl)
    ld (hl), a
    defb 0xed, 0x92, 0x50
    pop hl
    ret

; Convert White W_taken in DE (MMU6, after 32 x inc e) to Black W_taken in DE,
; updating MMU6 page if kb_w != kb_b. Preserves BC, HL, IX, IY.
nn_flip_w32_de_mmu6:
    ld a, d
    xor 0x0f
    ld d, a
    ld a, e
    sub 32
    ld e, a
    ld a, (nn_fast_mir_dx)
    xor e
    ld e, a
    ld a, (nn_fast_kb_del)
    or a
    ret z
    push hl
    ld hl, nn_cur_mmu6
    add a, (hl)
    ld (hl), a
    defb 0xed, 0x92, 0x56             ; NEXTREG 0x56, A
    pop hl
    ret

; Build 64-byte acc at (nn_tmp_dst) from (nn_tmp_src) for normal/null non-king move at IX.
; Caller must have run nn_setup_fast_wb. Preserves IX, IY.
nn_apply_fast_move_64:
    ld a, (ix + S_FLAGS)
    dec a
    jr nz, nn_afm_moved
    ld hl, (nn_tmp_src)
    ld de, (nn_tmp_dst)
    ld bc, 64
    ldir
    ret
nn_afm_moved:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32                 ; HL = W_from_w (MMU0)
    ld a, (ix + P_TO)
    call nn_sq_de_same_piece        ; DE = W_to_w, B = sq_hi[P_TO], preserves HL
    push hl                         ; stack: W_from_w
    push de                         ; stack: W_to_w, W_from_w
    ld hl, (nn_tmp_dst)             ; preserves DE and B
    push hl                         ; stack: dst_w, W_to_w, W_from_w
    exx
    pop de                          ; DE' = dst_w
    pop hl                          ; HL' = W_to_w
    exx
    ld a, (ix + P_TAKEN)
    or a
    jr nz, nn_afm_cap
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_store_half              ; writes dst_w; BC = src_b, DE' = dst_b
    call nn_flip_w32_hl             ; HL = W_from_b (+ MMU0 kb_del if needed)
    exx
    ld a, h
    xor 0x0f
    ld h, a
    ld a, l
    sub 32
    ld l, a
    ld a, (nn_fast_mir_dx)
    xor l
    ld l, a
    exx
    jp nn_store_half

nn_afm_cap:
    ld h, piece_page >> 8
    ld l, a                         ; A = P_TAKEN
    ld a, (nn_cur_kb_add)
    add a, (hl)
    inc h                           ; piece_slot == piece_page + 256
    ld c, (hl)                      ; C = piece_slot[P_TAKEN]
    ld hl, nn_cur_mmu6
    cp (hl)
    jr z, nn_ac_m6ok
    ld (hl), a
    defb 0xed, 0x92, 0x56             ; NEXTREG 0x56, A
nn_ac_m6ok:
    ld a, c
    or b                            ; B = sq_hi[P_TO]
    or 0xc0
    ld d, a                         ; DE = W_taken_w in MMU6 (E already valid)
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_store_cap16
    call nn_store_cap16
    call nn_flip_w32_hl             ; HL = W_from_b (+ MMU0 kb_del if needed)
    call nn_flip_w32_de_mmu6        ; DE = W_taken_b (+ MMU6 kb_del if needed)
    exx
    ld a, h
    xor 0x0f
    ld h, a
    ld a, l
    sub 32
    ld l, a
    ld a, (nn_fast_mir_dx)
    xor l
    ld l, a
    exx
    call nn_store_cap16
    jp nn_store_cap16

; ---------------------------------------------------------------------------
; Eval & Phase Helpers
; ---------------------------------------------------------------------------

; Map MMU6/7 according to nn_cur_phase and return rounded bias in BC.
; Destroys A, BC, HL. Preserves DE, IX, IY.
nn_map_ob_and_bias:
    ld a, (nn_cur_phase)
    cp 7
    jr c, nn_ob_0
    cp 13
    jr c, nn_ob_1
    cp 19
    jr c, nn_ob_2
    ld c, 3
    jr nn_ob_go
nn_ob_0:
    ld c, 0
    jr nn_ob_go
nn_ob_1:
    ld c, 1
    jr nn_ob_go
nn_ob_2:
    ld c, 2
nn_ob_go:
    ld a, c
    ld hl, nn_ob_t0
    defb 0xed, 0x31
    ld a, (hl)
    defb 0xed, 0x92, 0x56             ; NEXTREG 0x56, T0
    inc a
    defb 0xed, 0x92, 0x57             ; NEXTREG 0x57, T1 (T0 + 1)
    ld a, c
    add a, a
    ld hl, nn_bias_tab
    defb 0xed, 0x31
    ld c, (hl)
    inc hl
    ld b, (hl)
    ret

; In: HL = w_ptr, DE = b_ptr, nn_cur_phase set. Out: HL = sum (pre-shift).
nn_run_w_b:
    push de
    push hl
    call nn_map_ob_and_bias
    pop hl
    bit 7, (ix + S_COLOR)
    jr nz, nn_rwb_black
    ld d, 0xbf
    call nn_stored_half
    pop hl
    ld d, 0xdf
    call nn_stored_half
    ld h, b
    ld l, c
    ret
nn_rwb_black:
    ld d, 0xdf
    call nn_stored_half
    pop hl
    ld d, 0xbf
    call nn_stored_half
    ld h, b
    ld l, c
    ret

; Step C = phase over move at IX -> A = C = next phase. Preserves B, DE, IX, IY.
nn_step_phase:
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_sp_same
    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_sp_promo
    and 7
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, c
    sub (hl)
    ld c, a
nn_sp_promo:
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jr z, nn_sp_same
    and 7
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, c
    sub (hl)
    ld c, a
    ld a, (ix + P_PUT)
    and 7
    ld hl, nn_pv_tab
    defb 0xed, 0x31
    ld a, c
    add a, (hl)
    ld c, a
nn_sp_same:
    ld a, c
    ret

; Populate nn_ph[src+1 .. p-1] and compute nn_cur_phase for target ply p >= 1.
; Preserves IX, IY.
nn_update_phase:
    ld a, (nn_target_ply)
    dec a                           ; A = p - 1
    ld e, a
    ld h, nn_meta_page >> 8
nn_up_find:
    ld l, a
    set 6, l
    bit 2, (hl)
    jr nz, nn_up_found
    dec a
    jr nn_up_find
nn_up_found:
    ld d, a                         ; D = src
    or nn_ph & 255
    ld l, a
    ld c, (hl)                      ; C = nn_ph[src]
    ld a, e                         ; A = p - 1
    sub d                           ; steps = (p - 1) - src
    jr z, nn_up_at_p
    push ix
    ld e, d
    inc e                           ; E = q = src + 1
    ld b, a                         ; B = count >= 1
    push de
    call nn_ix_back                 ; HL = frame[src + 1], preserves B, C
    pop de                          ; E = q = src + 1
    push hl
    pop ix
nn_up_loop:
    call nn_step_phase
    ld h, nn_meta_page >> 8
    ld a, e
    or nn_ph & 255
    ld l, a
    ld (hl), c
    ld a, e
    set 6, a
    ld l, a
    set 2, (hl)
    inc e
    push de
    ld de, FRAME
    add ix, de
    pop de
    djnz nn_up_loop
    pop ix
nn_up_at_p:
    call nn_step_phase
    ld (nn_cur_phase), a
    ld a, (nn_leaf_flag)
    or a
    ret z
    ld a, (nn_target_ply)
    ld h, nn_meta_page >> 8
    or nn_ph & 255
    ld l, a
    ld (hl), c
    ld a, (nn_target_ply)
    set 6, a
    ld l, a
    set 2, (hl)
    ret

; Compute HL = IX - A * FRAME. Destroys A, DE. Preserves BC.
nn_ix_back:
    or a
    jr z, nn_ib_zero
    ld d, a
    ld e, FRAME
    defb 0xed, 0x30
    push ix
    pop hl
    or a
    sbc hl, de
    ret
nn_ib_zero:
    push ix
    pop hl
    ret

; ---------------------------------------------------------------------------
; Perspective, Weight Mapping, and Finny Cache
; ---------------------------------------------------------------------------

; Set view & king-bucket state from A = (v << 2) | st (0..7) via nn_view_tab.
; Preserves BC, DE, IX, IY. Destroys A, HL.
nn_set_view:
    ld l, a
    rrca
    rrca
    rrca
    and 0xe0
    ld (nn_finny_off), a
    ld a, l
    add a, a
    add a, a
    ld hl, nn_view_tab
    defb 0xed, 0x31
    ld a, (hl)
    ld (nn_cur_hi_xor), a
    inc hl
    ld a, (hl)
    ld (nn_cur_row_xor), a
    inc hl
    ld a, (hl)
    ld (nn_cur_lo_xor), a
    inc hl
    ld a, (hl)
    ld (nn_cur_kb_add), a
    ret

; Map MMU0 page for piece A (1..6 or 0x81..0x86), mailbox sq C, current view -> HL = W32.
; Destroys A, BC, HL. Preserves DE, IX, IY.
nn_map_w32:
    ld h, piece_page >> 8
    ld l, a
    ld a, (nn_cur_kb_add)
    add a, (hl)
    inc h                           ; piece_slot == piece_page + 256
    ld b, (hl)                      ; B = piece_slot
    ld hl, nn_cur_mmu0
    cp (hl)
    jr z, nn_mw_same
    ld (hl), a
    defb 0xed, 0x92, 0x50             ; NEXTREG 0x50, A
nn_mw_same:
    ld h, sq_hi >> 8
    ld l, c
    ld a, (nn_cur_hi_xor)
    xor (hl)
    xor b
    ld b, a                         ; B = H_out
    inc h                           ; sq_lo
    ld a, (nn_cur_lo_xor)
    xor (hl)
    ld l, a
    ld h, b
    ret

; In: A = mb_to, H = H_from (same piece/view already mapped in MMU0).
; Out: DE = W_to32. Destroys A, B, DE. Preserves HL, IX, IY.
nn_sq_de_same_piece:
    ld d, sq_hi >> 8
    ld e, a
    ld a, (de)
    ld b, a
    inc d                           ; sq_lo
    ld a, (de)
    ld e, a
    ld a, (nn_cur_lo_xor)
    xor e
    ld e, a
    ld a, (nn_cur_row_xor)
    xor b
    ld b, a
    ld a, h
    and 0x18
    or b
    ld d, a
    ret

; Refresh or build Finny slot A = idx = (v << 2) | st (0..7) from live BH[0..31].
; Out: HL = finny_acc + idx * 32. Preserves IX, IY.
nn_finny_refresh:
    call nn_set_view
    ld a, (nn_finny_off)
    rlca
    rlca
    rlca
    ld hl, nn_bit_tab
    defb 0xed, 0x31
    ld b, (hl)                      ; B = 1 << idx
    ld a, (nn_finny_valid)
    and b
    jr nz, nn_finny_hit

    ; Miss: mark valid, initialize finny_acc[idx] from B1[kb], add all live BH pieces.
    ld a, (nn_finny_valid)
    or b
    ld (nn_finny_valid), a
    ld a, (nn_cur_kb_add)
    or a
    ld hl, nn_b1_kb0
    jr z, nn_fm_b1
    ld hl, nn_b1_kb1
nn_fm_b1:
    ld a, (nn_finny_off)
    ld e, a
    ld d, finny_acc >> 8
    ld bc, 32
    ldir

    ld a, (nn_finny_off)
    ld c, a
    ld b, 32
nn_fm_loop:
    push bc
    ld h, NN_BH_HI
    ld a, c
    and 31
    ld l, a
    ld l, (hl)
    ld a, l
    cp 0x7f
    jr z, nn_fm_dead
    cp 0x44
    jr c, nn_fm_dead
    cp 0xbc
    jr nc, nn_fm_dead
    ld a, (hl)
    ld d, a                         ; D = pc
    and 7
    dec a
    cp 6
    jr nc, nn_fm_dead
    ld e, l                         ; E = mb
    ld h, finny_sq >> 8
    ld l, c
    ld (hl), e
    inc h                           ; finny_pc
    ld (hl), d
    ld a, d
    ld c, e
    call nn_map_w32
    ld d, finny_acc >> 8
    ld a, (nn_finny_off)
    ld e, a
    call nn_add_w32
    jr nn_fm_next
nn_fm_dead:
    ld h, finny_sq >> 8
    ld l, c
    xor a
    ld (hl), a
    inc h
    ld (hl), a
nn_fm_next:
    pop bc
    inc c
    djnz nn_fm_loop
    jr nn_finny_ret

nn_finny_hit:
    ld a, (nn_finny_off)
    ld c, a
    ld b, 32
nn_fh_loop:
    ld h, NN_BH_HI
    ld a, c
    and 31
    ld l, a
    ld l, (hl)
    ld a, l
    cp 0x7f
    jr z, nn_fh_dead
    cp 0x44
    jr c, nn_fh_dead
    cp 0xbc
    jr nc, nn_fh_dead
    ld d, l                         ; D = cur_sq
    ld a, (hl)
    ld e, a                         ; E = cur_pc
    and 7
    dec a
    cp 6
    jr c, nn_fh_have
nn_fh_dead:
    xor a
    ld d, a
    ld e, a
nn_fh_have:
    ld h, finny_sq >> 8
    ld l, c
    ld a, (hl)                      ; old_sq
    cp d
    jr nz, nn_fh_changed
    or a
    jr z, nn_fh_next
    inc h                           ; finny_pc
    ld a, (hl)                      ; old_pc
    cp e
    jr z, nn_fh_next
    dec h
    ld a, (hl)                      ; restore old_sq
nn_fh_changed:
    push bc
    inc h
    ld b, (hl)                      ; B = old_pc
    ld (hl), e                      ; finny_pc = cur_pc
    dec h
    ld (hl), d                      ; finny_sq = cur_sq
    or a
    jr z, nn_fh_add_cur
    push de
    ld c, a                         ; old_sq
    ld a, b                         ; old_pc
    call nn_map_w32
    ld d, finny_acc >> 8
    ld a, (nn_finny_off)
    ld e, a
    call nn_sub_w32
    pop de
nn_fh_add_cur:
    ld a, d
    or a
    jr z, nn_fh_done_slot
    ld c, d
    ld a, e
    call nn_map_w32
    ld d, finny_acc >> 8
    ld a, (nn_finny_off)
    ld e, a
    call nn_add_w32
nn_fh_done_slot:
    pop bc
nn_fh_next:
    inc c
    djnz nn_fh_loop
nn_finny_ret:
    ld h, finny_acc >> 8
    ld a, (nn_finny_off)
    ld l, a
    ret

; ---------------------------------------------------------------------------
; Accumulator Hierarchy & Single-Half Fallback Path
; ---------------------------------------------------------------------------

; In: A = ply (0..19). Out: HL = acc_buf + 64 * A. Destroys A, DE. Preserves BC.
nn_acc_ptr:
    ld d, a
    ld e, 64
    defb 0xed, 0x30
    ld a, d
    add a, acc_buf >> 8
    ld h, a
    ld l, e
    ret

; In: A = v (0=W, 1=B). Out: HL = half_acc32 for target ply p. Preserves IX, IY.
nn_prep_half:
    ld (nn_tmp_v), a
    or a
    jr z, nn_ph_w_cfg
    ld a, 2
    ld (nn_tmp_bit), a
    ld a, nn_bs & 255
    ld (nn_tmp_st_or), a
    ld a, 0x86
    ld (nn_tmp_king), a
    ld a, 32
    ld (nn_tmp_half_off), a
    jr nn_ph_cfg_done
nn_ph_w_cfg:
    ld a, 1
    ld (nn_tmp_bit), a
    ld a, nn_ws & 255
    ld (nn_tmp_st_or), a
    ld a, 0x06
    ld (nn_tmp_king), a
    xor a
    ld (nn_tmp_half_off), a
nn_ph_cfg_done:

    ; Scan backwards src = p - 1 .. 0 for valid acc half.
    ld a, (nn_target_ply)
    dec a
    ld b, a                         ; B = src
    ld a, (nn_tmp_bit)
    ld c, a
    ld h, nn_meta_page >> 8
nn_ph_find:
    ld l, b
    set 6, l
    ld a, (hl)
    and c
    jr nz, nn_ph_found
    dec b
    jr nn_ph_find
nn_ph_found:
    ld a, b
    ld (nn_tmp_src_ply), a
    ld a, (nn_tmp_st_or)
    or b
    ld l, a
    ld a, (hl)
    ld (nn_tmp_cur_st), a
    xor a
    ld (nn_tmp_changed), a

    ; Shortcut when src == p - 1 (no ancestors, check IX directly).
    ld a, (nn_target_ply)
    dec a
    sub b
    jr z, nn_ph_direct_p

    ; Multi-ply ancestor path: scan frames q = src + 1 .. p.
    push ix
    call nn_ix_back                 ; HL = frame[src + 1], preserves B
    ld (nn_tmp_frame), hl
    push hl
    pop ix
    ld a, (nn_target_ply)
    sub b                           ; count = p - src >= 2
    ld b, a
nn_ph_kscan:
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_ph_knext
    ld a, (nn_tmp_king)
    cp (ix + P_MAN)
    jr nz, nn_ph_knext
    ld a, (ix + P_TO)
    and 15
    ld hl, nn_kstate_tab
    defb 0xed, 0x31
    ld a, (hl)
    ld hl, nn_tmp_cur_st
    cp (hl)
    jr z, nn_ph_knext
    ld (hl), a
    ld a, 1
    ld (nn_tmp_changed), a
nn_ph_knext:
    ld de, FRAME
    add ix, de
    djnz nn_ph_kscan

    ld a, (nn_tmp_changed)
    or a
    jr z, nn_ph_no_kb_change

    pop ix
    jr nn_ph_do_finny

nn_ph_direct_p:
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_ph_dp_nochg
    ld a, (nn_tmp_king)
    cp (ix + P_MAN)
    jr nz, nn_ph_dp_nochg
    ld a, (ix + P_TO)
    and 15
    ld hl, nn_kstate_tab
    defb 0xed, 0x31
    ld a, (hl)
    ld hl, nn_tmp_cur_st
    cp (hl)
    jr z, nn_ph_dp_nochg
    ld (hl), a
nn_ph_do_finny:
    ld a, (nn_tmp_v)
    rlca
    rlca
    ld hl, nn_tmp_cur_st
    or (hl)
    call nn_finny_refresh
    ld a, (nn_leaf_flag)
    or a
    ret z
    push hl
    ld a, (nn_target_ply)
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld e, a
    ld d, h
    pop hl
    push de
    ld bc, 32
    ldir
    ld a, (nn_target_ply)
    call nn_mark_half_valid
    pop hl
    ret

nn_ph_dp_nochg:
    ld a, (nn_tmp_v)
    rlca
    rlca
    ld hl, nn_tmp_cur_st
    or (hl)
    call nn_set_view
    jr nn_ph_at_p_noix

nn_ph_no_kb_change:
    ld a, (nn_tmp_v)
    rlca
    rlca
    ld hl, nn_tmp_cur_st
    or (hl)
    call nn_set_view

    ld ix, (nn_tmp_frame)
    ld a, (nn_tmp_src_ply)
    ld e, a
    inc e
    ld a, (nn_target_ply)
    dec a
    sub e
    jr c, nn_ph_at_p
    inc a
    ld (nn_tmp_cnt), a
nn_ph_anc_loop:
    push de
    ld a, e
    dec a
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld l, a
    ld (nn_tmp_src), hl
    pop de
    push de
    ld a, e
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld l, a
    ld (nn_tmp_dst), hl
    call nn_apply_move_half
    pop de
    ld a, e
    call nn_mark_half_valid
    inc e
    push de
    ld de, FRAME
    add ix, de
    pop de
    ld hl, nn_tmp_cnt
    dec (hl)
    jr nz, nn_ph_anc_loop

nn_ph_at_p:
    pop ix
nn_ph_at_p_noix:
    ld a, (nn_target_ply)
    dec a
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld l, a
    ld (nn_tmp_src), hl

    ld a, (nn_leaf_flag)
    or a
    jr z, nn_ph_leaf_p

    ld a, (nn_target_ply)
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld l, a
    ld (nn_tmp_dst), hl
    push hl
    call nn_apply_move_half
    ld a, (nn_target_ply)
    call nn_mark_half_valid
    pop hl
    ret

nn_ph_leaf_p:
    ld a, (ix + S_FLAGS)
    dec a
    jr nz, nn_ph_leaf_scratch
    ld hl, (nn_tmp_src)
    ret

nn_ph_leaf_scratch:
    ld a, (nn_tmp_half_off)
    ld l, a
    ld h, nn_meta_page >> 8
    ld (nn_tmp_dst), hl
    push hl
    call nn_apply_move_half
    pop hl
    ret

; Record nn_ws/nn_bs[ply] = nn_tmp_cur_st and nn_has[ply] |= nn_tmp_bit.
; In: A = ply. Destroys A, HL. Preserves BC, DE, IX, IY.
nn_mark_half_valid:
    push bc
    ld c, a
    ld a, (nn_tmp_st_or)
    or c
    ld l, a
    ld h, nn_meta_page >> 8
    ld a, (nn_tmp_cur_st)
    ld (hl), a
    ld a, c
    set 6, a
    ld l, a
    ld a, (nn_tmp_bit)
    or (hl)
    ld (hl), a
    pop bc
    ret

; Build 32-unit half at (nn_tmp_dst) from (nn_tmp_src) for move at IX under nn_cur_* view.
; Preserves IX, IY.
nn_apply_move_half:
    ld a, (ix + S_FLAGS)
    dec a
    jr nz, nn_am_moved
    ld hl, (nn_tmp_src)
    ld de, (nn_tmp_dst)
    ld bc, 32
    ldir
    ret
nn_am_moved:
    ld a, (ix + P_SPEC)
    or a
    jr nz, nn_am_special
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jr nz, nn_am_special

    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_am_nv
    ld c, (ix + P_TO)
    call nn_map_w32
    ld de, (nn_tmp_src)
    ld bc, (nn_tmp_dst)
    call nn_victim_half
    ld hl, (nn_tmp_dst)
    ld (nn_tmp_src), hl
nn_am_nv:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32
    ld a, (ix + P_TO)
    call nn_sq_de_same_piece
    push hl
    push de
    ld de, (nn_tmp_dst)
    push de
    exx
    pop de
    pop hl
    exx
    pop hl
    ld bc, (nn_tmp_src)
    jp nn_store_half

nn_am_special:
    ld hl, (nn_tmp_src)
    ld de, (nn_tmp_dst)
    ld bc, 32
    ldir
    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_ams_spec
    ld c, (ix + P_TO)
    call nn_sub_dst_piece
nn_ams_spec:
    ld a, (ix + P_SPEC)
    or a
    jr z, nn_ams_mover
    ld a, (ix + P_PASS)
    or a
    jr z, nn_ams_castle
    ld a, (ix + P_MAN)
    xor 0x80
    ld c, (ix + P_PASS)
    call nn_sub_dst_piece
    jr nn_ams_mover
nn_ams_castle:
    ld a, (ix + P_MAN)
    and 0x80
    or 4
    ld c, (ix + P_ROOK)
    call nn_sub_dst_piece
    ld a, (ix + P_MAN)
    and 0x80
    or 4
    ld c, (ix + P_EXTRA)
    call nn_add_dst_piece
nn_ams_mover:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_sub_dst_piece
    ld a, (ix + P_PUT)
    ld c, (ix + P_TO)
    jr nn_add_dst_piece

nn_sub_dst_piece:
    call nn_map_w32
    ld de, (nn_tmp_dst)
    jp nn_sub_w32

nn_add_dst_piece:
    call nn_map_w32
    ld de, (nn_tmp_dst)
    jp nn_add_w32

; ---------------------------------------------------------------------------
; Unrolled Z80N loops + 256-aligned tables generated by tools/gen_nn32.py
; ---------------------------------------------------------------------------
INCLUDE "nn32_loops.inc"
INCLUDE "nn32_aligned.inc"

    align 256
ASSERT ($ & 255) == 0
nn_meta_page:
scratch:        defs 64             ; +0x00..0x3F
nn_has:         defs 32             ; +0x40..0x5F
nn_ws:          defs 32             ; +0x60..0x7F
nn_bs:          defs 32             ; +0x80..0x9F
nn_ph:          defs 32             ; +0xA0..0xBF
                defs 64             ; pad to 256 bytes

ASSERT ($ & 255) == 0
finny_acc:      defs 256

ASSERT ($ & 255) == 0
finny_sq:       defs 256

ASSERT ($ & 255) == 0
finny_pc:       defs 256
ASSERT (finny_pc >> 8) == (finny_sq >> 8) + 1

ASSERT ($ & 255) == 0
acc_buf:        defs NN_MAX_PLY * 64

ASSERT NN_MAX_PLY <= 32

nn32_end:
ASSERT (nn32_end - nn_org) <= 8192
