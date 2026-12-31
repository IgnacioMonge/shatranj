; Z80N 32-unit NNUE v2 HOT kernel (Next 2 MB, page 104, MMU4 0x8000..0x9FFF).
; Cold init/Finny/fallback live in page 105 (nn32_cold.asm, same Bank 52, +0 B NEX).
; Architecture: SCReLU (H=32, OB=4, KB=2, R=2) + 8-slot Finny table.
; Commit Z1: P104+P105 split + O2..O6 strict 0-diff 1-wait optimizations.
; Memory map while running (interrupt-safe, EI enabled until final MMU4 switch):
;   MMU0 (0x0000..0x1FFF): weights (pages 96..101; 32 B/sq, 2 pieces x 2 colors/page)
;   MMU1 (0x2000..0x3FFF): page 14 (0-wait CX5 core + WORK BH), UNTOUCHED
;   MMU2 (0x4000..0x5FFF): page 10 (screen + 0x5C78 FRAMES), UNTOUCHED
;   MMU3 (0x6000..0x7FFF): page 89 (EVAL/ROWS/stack/IM2 0x7E00 + NN_IRQ_FLAG 0x6EFE), UNTOUCHED
;   MMU4 (0x8000..0x9FFF): page 104 (this hot kernel, nn_isr, tables, acc_buf[0..19])
;   MMU5 (0xA000..0xBFFF): page 91 (XBASE + nn32_bridge + ARENA/IX frames), UNTOUCHED
;   MMU6 (0xC000..0xDFFF): T[ob][0][32][256] or W_taken during capture loops
;   MMU7 (0xE000..0xFFFF): T[ob][1][32][256] or W_taken during cross-page leaf capture

IFNDEF NN_BH_HI
NN_BH_HI        EQU 0x3E
ENDIF
IFNDEF NN_STACK_OK_VAR
NN_STACK_OK_VAR EQU 0               ; set to NN_STACK_OK address in CX5 (MMU3 0x6EFF)
ENDIF
IFNDEF NN_IRQ_FLAG_VAR
NN_IRQ_FLAG_VAR EQU 0x6EFE          ; shared deferred IM2 flag in MMU3 (always mapped)
ENDIF
IFNDEF NN_R_SHIFT
NN_R_SHIFT      EQU 1               ; right shift count (0..3) applied to 16-bit signed sum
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
; IM2 interrupt handler at 0x8000 while MMU4 = 104 (identical copy in page 105).
; Preserves ALL flags and registers; increments FRAMES once and records a
; deferred interrupt bit in MMU3 (NN_IRQ_FLAG_VAR) for THINK pause on exit.
; ---------------------------------------------------------------------------
nn_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, NN_IRQ_FLAG_VAR
    set 0, (hl)                     ; preserves S/Z/H/P/N/C
    pop hl
    ei
    reti

ASSERT ($ - nn_org) <= 0x0020
    defs 0x0020 - ($ - nn_org)

; Fixed entry vectors (known at build time from page 104 base):
nn_unused_vec:  ret                 ; +0x0020: (init lives at 0x8020 in page 105)
                defb 0, 0
nn_eval_vec:    jp nn_eval          ; +0x0023: in IX=frame -> CF=0: HL=D, A=irq, DI! CF=1: call P105
nn_gp_run_vec:  jp nn_gp_run        ; +0x0026: finish general path after P105 -> HL=D, A=irq, DI, CF=0!

; Hot state shared with page 105 (via MMU7 = 104 -> +0x6000 offset)
nn_target_ply:  defb 0
nn_leaf_flag:   defb 0
nn_local_ok:    defb 0
nn_last_top:    defb 0
nn_cur_mmu0:    defb 0xff
nn_cur_mmu6:    defb 0xff
nn_cur_lo_xor:  defb 0
nn_cur_kb_add:  defb 0
nn_cur_phase:   defb 0
nn_fast_ws:     defb 0xff           ; 0xFF = cache invalid (O3)
nn_fast_bs:     defb 0xff           ; must immediately follow nn_fast_ws!
ASSERT nn_fast_bs == nn_fast_ws + 1
nn_fast_mir_dx: defb 0
nn_fast_kb_del: defb 0
nn_fast_d_b:    defb 0
nn_tmp_t0:      defb 0              ; cached T0 page for O2 cross-page leaf capture
nn_tmp_tpg:     defb 0              ; W_taken_w page for O2 cross-page leaf capture
nn_tmp_cnt:     defb 0
nn_eval_wptr:   defw 0
nn_eval_bptr:   defw 0
nn_tmp_src:     defw 0
nn_tmp_dst:     defw 0
nn_tmp_frame:   defw 0
nn_kb_base:     defb NN_KB0_PAGE, NN_KB1_PAGE, NN_KB2_PAGE, NN_KB3_PAGE

; ---------------------------------------------------------------------------
; Main evaluation entry for frame IX (hot path in Page 104).
; Exit:
;   CF = 0: HL = signed D, A = irq_flag (cleared atomically under DI!), MMU6=0/MMU7=1.
;   CF = 1: EI still active, MMU6/7 untouched; bridge calls P105 0x8023 then P104 0x8026.
; Preserves IX, IY.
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

nn_anc_chk_fail:
    pop ix
nn_fallback_eval:
    scf                             ; signal bridge to run cold P105 0x8023 then P104 0x8026
    ret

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

    ; Unified normal non-king move gate: skip cold P105 path when eligible.
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_fallback_eval
    ld a, (ix + P_SPEC)
    or a
    jr nz, nn_fallback_eval
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jr nz, nn_fallback_eval
    and 7
    cp 6
    jr z, nn_fallback_eval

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
    jr c, nn_fallback_eval
    jr z, nn_fallback_eval
    ld c, a                         ; C = count >= 1
    ld l, d
    set 6, l
    ld a, (hl)
    and 7
    cp 7
    jr nz, nn_fallback_eval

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
    or nn_ph & 255
    ld l, a
    ld a, (hl)
    ld (nn_cur_phase), a
    ld a, e
    or nn_ws & 255
    ld l, a
    ld c, (hl)
    ld a, e
    or nn_bs & 255
    ld l, a
    ld b, (hl)
    call nn_setup_fast_wb           ; O3 cached lookup; preserves B, C, DE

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
    call nn_setup_fast_wb           ; O3 cached lookup; preserves E

    ld a, e
    call nn_acc_ptr                 ; HL = acc[p - 1] (W)
    ld (nn_tmp_src), hl

nn_fr_go:
    ld a, (nn_leaf_flag)
    or a
    jp nz, nn_fast_store

    ; --- Super-fast fused leaf (single W->B MMU0 & ptr progression + O2 cross-page cap fusion) ---
    call nn_map_ob_and_bias         ; A = T0 page, BC = rounded bias; MMU6 = T0, MMU7 = T1
    ld (nn_tmp_t0), a
    push bc
    ld a, 0xdf
    bit 7, (ix + S_COLOR)
    jr z, nn_fl_db
    ld a, 0xbf
nn_fl_db:
    ld (nn_fast_d_b), a
    xor 0x60                        ; D' for White (0xBF if W to move, 0xDF if B to move)
    exx
    pop bc                          ; BC' = rounded bias
    ld d, a                         ; D' = White T base - 1
    exx

    ld a, (ix + P_TAKEN)
    or a
    jr nz, nn_fl_cap

    ; Quiet leaf
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32_w               ; HL = W_from_w (O4)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w (O4)
    push de
    exx
    pop hl                          ; HL' = W_to_w (D' & BC' already set)
    exx
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_leaf_half               ; BC -> src_b, HL -> W_from_w+32, HL' -> W_to_w+32
    ; Inline flip HL -> W_from_b (O6)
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
    jr z, nn_fl_q_samekb
    push hl
    ld hl, nn_cur_mmu0
    add a, (hl)
    ld (hl), a
    defb 0xed, 0x92, 0x50
    pop hl
nn_fl_q_samekb:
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

nn_fl_cap:
    ld b, a                         ; B = P_TAKEN
    ld h, piece_page >> 8
    ld l, a
    ld c, (hl)                      ; C = piece_page[P_TAKEN]
    ld l, (ix + P_MAN)
    ld a, (hl)                      ; A = piece_page[P_MAN]
    cp c
    jr nz, nn_fl_cap_xpage

    ; Same-page leaf capture (51% of leaf captures, O5 full 32-unit body)
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32_w               ; HL = W_from_w (MMU0 holds P_MAN & P_TAKEN)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w, B = sq_hi[P_TO]
    push de
    exx
    pop hl                          ; HL' = W_to_w
    exx
    push hl                         ; save W_from_w
    ld h, piece_slot >> 8
    ld l, (ix + P_TAKEN)
    ld a, (hl)                      ; piece_slot[P_TAKEN]
    or b                            ; B = sq_hi[P_TO]
    ld d, a                         ; DE = W_taken_w in MMU0 (E already valid)
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_leaf_cap32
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
    call nn_leaf_cap32
    jr nn_fl_exit

    ; O2: Cross-page leaf capture (49% of leaf captures) using idle MMU7/MMU6 slot!
    ; Avoids nn_victim_half + scratch write/read completely (-1,662 T per capture!).
nn_fl_cap_xpage:
    ld a, (nn_cur_kb_add)
    add a, c                        ; A = W_taken_w page (C = piece_page[P_TAKEN])
    ld (nn_tmp_tpg), a
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32_w               ; HL = W_from_w (MMU0)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w, B = sq_hi[P_TO]
    push de
    exx
    pop hl                          ; HL' = W_to_w
    exx
    push hl                         ; save W_from_w
    ld h, piece_slot >> 8
    ld l, (ix + P_TAKEN)
    ld a, (hl)
    or b                            ; A = piece_slot[P_TAKEN] | sq_hi[P_TO]
    ld c, a                         ; save slot|sq_hi in C
    ld a, (nn_tmp_tpg)              ; A = W_taken_w page
    bit 7, (ix + S_COLOR)
    jr nz, nn_fl_cx_blk

    ; White to move: White half uses T0 in MMU6 (0xC000) -> map W_taken_w into idle MMU7 (0xE000)!
    defb 0xed, 0x92, 0x57           ; NEXTREG 0x57, W_taken_w_page
    ld a, c
    or 0xe0
    ld d, a                         ; DE = W_taken_w in MMU7 (E already valid!)
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_leaf_cap32
    ; Black half uses T1 in MMU7 -> restore MMU7 = T1, map W_taken_b into idle MMU6 (0xC000)!
    ld a, (nn_tmp_t0)
    inc a
    defb 0xed, 0x92, 0x57           ; NEXTREG 0x57, T1
    ld a, (nn_fast_kb_del)
    push hl
    ld hl, nn_tmp_tpg
    add a, (hl)
    pop hl
    defb 0xed, 0x92, 0x56           ; NEXTREG 0x56, W_taken_b_page
    jr nn_fl_cx_flip

nn_fl_cx_blk:
    ; Black to move: White half uses T1 in MMU7 (0xE000) -> map W_taken_w into idle MMU6 (0xC000)!
    defb 0xed, 0x92, 0x56           ; NEXTREG 0x56, W_taken_w_page
    ld a, c
    or 0xc0
    ld d, a                         ; DE = W_taken_w in MMU6
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_leaf_cap32
    ; Black half uses T0 in MMU6 -> restore MMU6 = T0, map W_taken_b into idle MMU7 (0xE000)!
    ld a, (nn_tmp_t0)
    defb 0xed, 0x92, 0x56           ; NEXTREG 0x56, T0
    ld a, (nn_fast_kb_del)
    push hl
    ld hl, nn_tmp_tpg
    add a, (hl)
    pop hl
    defb 0xed, 0x92, 0x57           ; NEXTREG 0x57, W_taken_b_page

nn_fl_cx_flip:
    ; Flip HL -> W_from_b, DE -> W_taken_b (xor 0x2F flips BOTH MMU6<->MMU7 slot AND color+rank!)
    call nn_flip_w32_hl
    ld a, d
    xor 0x2f
    ld d, a
    ld a, e
    sub 32
    ld e, a
    ld a, (nn_fast_mir_dx)
    xor e
    ld e, a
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
    ld a, (nn_fast_d_b)
    ld d, a
    exx
    call nn_leaf_cap32
    jp nn_fl_exit

; --- Super-fast unified store + dot product (O5: fused quiet store+eval!) ---
nn_fast_store:
    ld hl, (nn_tmp_src)
    ld de, 64
    add hl, de
    ld (nn_tmp_dst), hl

    ; Update per-ply metadata + watermark once (identical for quiet and capture)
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
    jr c, nn_fs_go_chk
    ld (hl), a

nn_fs_go_chk:
    ld a, (ix + P_TAKEN)
    or a
    jr nz, nn_fs_cap

    ; O5: Fused quiet store + dot product in ONE single pass (no 2nd pass over acc_buf!)
    call nn_map_ob_and_bias         ; BC = rounded bias, MMU6 = T0, MMU7 = T1
    push bc
    ld a, 0xdf
    bit 7, (ix + S_COLOR)
    jr z, nn_fse_db
    ld a, 0xbf
nn_fse_db:
    ld (nn_fast_d_b), a
    xor 0x60                        ; D' for White
    exx
    pop bc                          ; BC' = rounded bias
    ld d, a                         ; D' = White T base - 1
    exx

    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w32_w               ; HL = W_from_w
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w
    push de
    exx
    pop hl                          ; HL' = W_to_w
    exx
    ld bc, (nn_tmp_src)             ; BC = src_w
    ld de, (nn_tmp_dst)             ; DE = dst_w
    call nn_store_eval_half         ; writes dst_w AND accumulates BC'; BC->src_b, DE->dst_b!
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
    call nn_store_eval_half         ; writes dst_b AND accumulates BC'!
    jp nn_fl_exit

nn_fs_cap:
    ; Capture store: uses MMU6 for W_taken -> write acc_buf[p] via nn_store_cap32, then dot via nn_stored_half
    call nn_apply_fast_move_64
    call nn_map_ob_and_bias
    ld hl, (nn_tmp_dst)             ; HL = acc[p] (W)
    ld d, 0xbf
    bit 7, (ix + S_COLOR)
    jr z, nn_fs_dot_go
    ld d, 0xdf
nn_fs_dot_go:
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

; Entry +0x0026: finish general path after cold P105 populated acc_buf/scratch & wptr/bptr.
nn_gp_run:
    ld hl, (nn_eval_wptr)
    ld de, (nn_eval_bptr)
    call nn_run_w_b

nn_eval_exit:
IF NN_R_SHIFT >= 1
    sra h
    rr l
ENDIF
IF NN_R_SHIFT >= 2
    sra h
    rr l
ENDIF
IF NN_R_SHIFT >= 3
    sra h
    rr l
ENDIF
    ; Restore MMU6/7 to RAM pages 0/1 strictly BEFORE caller restores MMU4=90.
    defb 0xed, 0x91, 0x56, 0
    defb 0xed, 0x91, 0x57, 1
    di
    ld a, (NN_IRQ_FLAG_VAR)
    or a                            ; CF = 0!
    ret z                           ; O6 fast exit (99.9% of calls): HL = D, A = 0, DI, CF = 0
    xor a                           ; CF = 0!
    ld (NN_IRQ_FLAG_VAR), a
    inc a                           ; A = 1, CF = 0, HL preserved, DI
    ret

; ---------------------------------------------------------------------------
; O3: Cached Fast W->B Setup & Pointer-Flip Helpers
; ---------------------------------------------------------------------------

; In: C = ws (0..7: bit0=mir, bits2..1=kb), B = bs (0..7).
; Configures nn_cur_* for White and nn_fast_* deltas for KB=1..4 with arbitrary kb_base pages.
; Destroys A, HL. Preserves BC, DE, IX, IY.
nn_setup_fast_wb:
    ld hl, nn_fast_ws
    ld a, c
    cp (hl)
    jr nz, nn_sfw_miss
    inc hl                          ; nn_fast_bs
    ld a, b
    cp (hl)
    ret z                           ; O3 fast hit (99% of calls!)
    dec hl
nn_sfw_miss:
    ld (hl), c                      ; nn_fast_ws = C
    inc hl
    ld (hl), b                      ; nn_fast_bs = B
    xor a
    bit 0, c
    jr z, nn_sfw_lo0
    ld a, 0xe0
nn_sfw_lo0:
    ld (nn_cur_lo_xor), a
    ld a, c
    xor b
    and 1
    jr z, nn_sfw_md0
    ld a, 0xe0
nn_sfw_md0:
    ld (nn_fast_mir_dx), a
    push bc
    ld a, c
    rrca
    and 3
    ld hl, nn_kb_base
    defb 0xed, 0x31
    ld c, (hl)                      ; C = nn_kb_base[kb_w]
    ld a, (nn_kb_base)              ; A = nn_kb_base[0]
    ld l, a
    ld a, c
    sub l
    ld (nn_cur_kb_add), a
    ld a, b
    rrca
    and 3
    ld hl, nn_kb_base
    defb 0xed, 0x31
    ld a, (hl)                      ; A = nn_kb_base[kb_b]
    sub c                           ; A = nn_kb_base[kb_b] - nn_kb_base[kb_w]
    ld (nn_fast_kb_del), a
    pop bc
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
    call nn_map_w32_w               ; HL = W_from_w (MMU0, O4)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w, B = sq_hi[P_TO], preserves HL (O4)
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
    defb 0xed, 0x92, 0x56           ; NEXTREG 0x56, A
nn_ac_m6ok:
    ld a, c
    or b                            ; B = sq_hi[P_TO]
    or 0xc0
    ld d, a                         ; DE = W_taken_w in MMU6 (E already valid)
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_store_cap32             ; O5 full 32-unit capture store!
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
    jp nn_store_cap32

; ---------------------------------------------------------------------------
; O6: Branchless Phase->OB & Bias Mapping + O4 White-View Mapping Helpers
; ---------------------------------------------------------------------------

; Map MMU6/7 directly from nn_cur_phase (0..127) via nn_ph_page (Page A + Page B).
; Out: A = T0 page, BC = rounded bias. Destroys A, BC, HL. Preserves DE, IX, IY.
nn_map_ob_and_bias:
    ld a, (nn_cur_phase)
    ld h, nn_ph_page >> 8
    ld l, a
    ld a, (hl)                      ; T0 page (phase 0..127)
    defb 0xed, 0x92, 0x56           ; NEXTREG 0x56, T0
    inc a
    defb 0xed, 0x92, 0x57           ; NEXTREG 0x57, T1 (T0 + 1)
    dec a                           ; return T0 in A
    inc h                           ; Page B (+0x00..0x7F = b_lo)
    ld c, (hl)                      ; bias lo
    set 7, l                        ; Page B (+0x80..0xFF = b_hi)
    ld b, (hl)                      ; bias hi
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

; O4: Fast White-view (hi_xor=0) MMU0 mapping: A = piece, C = sq -> HL = W32.
; Destroys A, BC, HL. Preserves DE, IX, IY.
nn_map_w32_w:
    ld h, piece_page >> 8
    ld l, a
    ld a, (nn_cur_kb_add)
    add a, (hl)
    inc h                           ; piece_slot == piece_page + 256
    ld b, (hl)                      ; B = piece_slot (bits 4..3)
    ld hl, nn_cur_mmu0
    cp (hl)
    jr z, nn_mww_same
    ld (hl), a
    defb 0xed, 0x92, 0x50           ; NEXTREG 0x50, A
nn_mww_same:
    ld h, sq_hi >> 8
    ld l, c
    ld a, (hl)                      ; sq_hi (bits 2..0)
    or b                            ; disjoint with piece_slot (bits 4..3)
    ld b, a                         ; B = H_out
    inc h                           ; sq_lo
    ld a, (nn_cur_lo_xor)
    xor (hl)
    ld l, a
    ld h, b
    ret

; O4: Fast White-view (row_xor=0) same-piece destination address: A = mb_to, H = H_from -> DE = W_to32, B = sq_hi[mb_to].
; Destroys A, B, DE. Preserves HL, IX, IY.
nn_sq_de_w:
    ld d, sq_hi >> 8
    ld e, a
    ld a, (de)
    ld b, a                         ; B = sq_hi[mb_to]
    inc d                           ; sq_lo
    ld a, (de)
    ld e, a
    ld a, (nn_cur_lo_xor)
    xor e
    ld e, a
    ld a, h
    and 0x18
    or b
    ld d, a
    ret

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

; ---------------------------------------------------------------------------
; Unrolled Z80N hot loops + 256-aligned tables generated by tools/gen_nn32.py
; ---------------------------------------------------------------------------
INCLUDE "nn32_hot_loops.inc"
INCLUDE "nn32_aligned.inc"
INCLUDE "nn32_ph_page.inc"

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
acc_buf:        defs NN_MAX_PLY * 64

ASSERT NN_MAX_PLY <= 32

nn32_end:
ASSERT (nn32_end - nn_org) <= 8192
