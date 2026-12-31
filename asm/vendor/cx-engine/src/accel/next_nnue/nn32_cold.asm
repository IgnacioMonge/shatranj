; Z80N 32-unit NNUE v3 COLD kernel (Next 2 MB, page 105, MMU4 0x8000..0x9FFF).
; Lives in the second 8 KiB half of Bank 52 (+0 B NEX for 1-net; multi-net NQV3
; weights/LUTs span free pages 96..127 and 192..223, skipping TT 128..191).
; Supports: N=1..6 nets (phase_rule 0..4), KB=1..4 (kb_rule 0..3, 16-slot Finny),
; OB=1..8, OWN=0/1/2, r_shift=0..3.
; Called from nn32_bridge.inc (MMU5 page 91) with Page 104 mapped in MMU7 (0xE000..0xFFFF).
; All shared Page 104 symbols are accessed via P104_* (+0x6000) defines emitted by gen_nn32.py.

IFNDEF NN_BH_HI
NN_BH_HI        EQU 0x3E
ENDIF
IFNDEF NN_STACK_OK_VAR
NN_STACK_OK_VAR EQU 0
ENDIF
IFNDEF NN_IRQ_FLAG_VAR
NN_IRQ_FLAG_VAR EQU 0x6EFE
ENDIF
IFNDEF NN_N_NETS
NN_N_NETS       EQU 1
ENDIF
IFNDEF NN_PHASE_RULE
NN_PHASE_RULE   EQU 0
ENDIF
IFNDEF NN_OWN_MODE
NN_OWN_MODE     EQU 2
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
nn_c_org:

; Identical IM2 handler at 0x8000 while MMU4 = 105 (sets shared NN_IRQ_FLAG_VAR in MMU3).
nn_c_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, NN_IRQ_FLAG_VAR
    set 0, (hl)
    pop hl
    ei
    reti

ASSERT ($ - nn_c_org) <= 0x0020
    defs 0x0020 - ($ - nn_c_org)

; Fixed entry vectors in Page 105:
nn_p105_init_vec:   jp nn_init_root     ; +0x0020: init/switch net -> A=irq, C=salt, B=own_mode, DI!
nn_p105_gen_vec:    jp nn_general_path  ; +0x0023: cold fallback -> populates acc_buf/scratch & wptr/bptr

; Cold-only local variables (Page 105)
nn_c_mmu0:          defb 0xff
nn_active_net:      defb 0              ; net 0 is preloaded in P104 at assembly time!
nn_active_salt:     defb 0              ; net 0 TT/cache salt = 0x00
nn_finny_valid_w:   defb 0
nn_finny_valid_b:   defb 0
nn_cur_view:        defb 0
nn_cur_kb_idx:      defb 0
nn_cur_hi_xor:      defb 0
nn_cur_row_xor:     defb 0
nn_cur_lo_xor:      defb 0
nn_cur_kb_add:      defb 0
nn_finny_off:       defb 0
nn_cur_facc_hi:     defb 0
nn_cur_fsq_hi:      defb 0
nn_ir_cnt:          defb 0
nn_ir_hasq:         defb 0
nn_tmp_src_ply:     defb 0
nn_tmp_cur_st:      defb 0
nn_tmp_changed:     defb 0
nn_tmp_v:           defb 0
nn_tmp_bit:         defb 0
nn_tmp_st_or:       defb 0
nn_tmp_king:        defb 0
nn_tmp_half_off:    defb 0
nn_tmp_ks_hi:       defb 0
nn_tmp_cnt:         defb 0
nn_cur_b1_base:     defw nn_b1_net0
nn_tmp_desc:        defw 0
nn_tmp_src:         defw 0
nn_tmp_dst:         defw 0
nn_tmp_frame:       defw 0

INCLUDE "nn32_cold_meta.inc"

; ---------------------------------------------------------------------------
; Compute root acc_buf[0] from BH[0..31] via Finny cache, switch active phase
; net if needed, and init per-ply metadata.
; Entry: MMU4 = 105, MMU7 = 104 (at 0xE000..0xFFFF), MMU1 = page 14 (BH).
; Exit:  A = irq_flag (cleared under DI!), C = net_salt, B = (net_id<<2)|own_mode. Preserves IX, IY.
; ---------------------------------------------------------------------------
nn_init_root:
    xor a
    ld (P104_LOCAL_OK), a
IF NN_STACK_OK_VAR
    ld (NN_STACK_OK_VAR), a
ENDIF
    ld (P104_LAST_TOP), a
    ld (nn_finny_valid_w), a
    ld (nn_finny_valid_b), a
    ld (P104_PH), a
    ld (nn_ir_cnt), a
    ld (nn_ir_hasq), a
    dec a
    ld (nn_c_mmu0), a
    ld (P104_FAST_WS), a            ; invalidate O3 (ws, bs) cache in P104

    ld hl, P104_HAS
    ld b, NN_MAX_PLY
    xor a
nn_ir_clr:
    ld (hl), a
    inc l
    djnz nn_ir_clr
    ld a, 7
    ld (P104_HAS), a
    ; Fallback king states (e1 = 0xB8, e8 = 0x48)
    ld a, (nn_kstate_w + 0xb8)
    ld (P104_WS), a
    ld a, (nn_kstate_b + 0x48)
    ld (P104_BS), a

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
    ld e, a                         ; save piece type in E
    ld hl, nn_ir_cnt
    inc (hl)                        ; count alive piece (for phase_rule)
    ld a, e
    cp 6
    jr nz, nn_ir_notk
    ; King: L was overwritten by nn_ir_cnt! Reload mb from BH[c].
    ld h, NN_BH_HI
    ld l, c
    ld l, (hl)                      ; L = mailbox square
    bit 7, d
    jr nz, nn_ir_bk
    ld h, nn_kstate_w >> 8
    ld a, (hl)
    ld (P104_WS), a
    jr nn_ir_snext
nn_ir_bk:
    ld h, nn_kstate_b >> 8
    ld a, (hl)
    ld (P104_BS), a
    jr nn_ir_snext
nn_ir_notk:
    cp 5
    jr nz, nn_ir_phase
    ld a, 1
    ld (nn_ir_hasq), a              ; queen present on board
    ld a, 5
nn_ir_phase:
    ld hl, nn_c_pv_tab
    defb 0xed, 0x31
    ld a, (P104_PH)
    add a, (hl)
    ld (P104_PH), a
nn_ir_snext:
    inc c
    djnz nn_ir_scan

IF NN_N_NETS > 1
    call nn_select_net              ; A = net_id (0..NN_N_NETS-1)
    ld hl, nn_active_net
    cp (hl)
    call nz, nn_switch_net
ENDIF

    ld a, (P104_WS)                 ; White view (0..7)
    call nn_finny_refresh
    ld de, P104_ACC_BUF
    ld bc, 32
    ldir

    ld a, (P104_BS)
    or 8                            ; Black view (8..15)
    call nn_finny_refresh
    ld de, P104_ACC_BUF + 32
    ld bc, 32
    ldir

    di
    ld a, (nn_active_salt)
    ld c, a
    ld a, (nn_active_net)
    add a, a
    add a, a
    or NN_OWN_MODE
    ld b, a
    ld a, (NN_IRQ_FLAG_VAR)
    or a
    ret z
    xor a
    ld (NN_IRQ_FLAG_VAR), a
    inc a
    ret

IF NN_N_NETS > 1
; Compute net_id (0..NN_N_NETS-1) from (nn_ir_cnt, nn_ir_hasq) using NN_PHASE_RULE.
nn_select_net:
    ld a, (nn_ir_cnt)
IF NN_PHASE_RULE == 4
    ; 2f: <=20 -> 0, >20 -> 1
    cp 21
    ld a, 0
    ret c
    inc a
    ret
ENDIF
IF NN_PHASE_RULE == 1
    ; 3f: <=16 -> 0, 17..24 -> 1, >=25 -> 2
    cp 17
    jr c, nn_sn_0
    cp 25
    jr c, nn_sn_1
    ld a, 2
    ret
ENDIF
IF NN_PHASE_RULE == 2
    ; 4f: <=16 -> 0, 17..24 -> 1, 25..28 -> 2, >=29 -> 3
    cp 17
    jr c, nn_sn_0
    cp 25
    jr c, nn_sn_1
    cp 29
    jr c, nn_sn_2
    ld a, 3
    ret
ENDIF
IF NN_PHASE_RULE == 3
    ; 6f: <=16 (+Q:0,-Q:1), 17..24 (+Q:2,-Q:3), 25..28 -> 4, >=29 -> 5
    cp 17
    jr c, nn_sn_q0
    cp 25
    jr c, nn_sn_q2
    cp 29
    jr c, nn_sn_4
    ld a, 5
    ret
nn_sn_q0:
    ld a, (nn_ir_hasq)
    xor 1                           ; hasq=1 -> 0, hasq=0 -> 1
    ret
nn_sn_q2:
    ld a, (nn_ir_hasq)
    xor 1
    add a, 2                        ; hasq=1 -> 2, hasq=0 -> 3
    ret
nn_sn_4:
    ld a, 4
    ret
ENDIF
IF NN_PHASE_RULE == 5
    ; 3f Q-split: >=25 -> 2; <=24: -Q (hasq=0) -> 0, +Q (hasq=1) -> 1
    cp 25
    jr nc, nn_sn_2
    ld a, (nn_ir_hasq)
    ret
ENDIF
nn_sn_0:
    xor a
    ret
nn_sn_1:
    ld a, 1
    ret
nn_sn_2:
    ld a, 2
    ret

; Switch active net in P104 tables (called ONLY when net_id changes, ~3-5 times/game!).
; In: A = net_id (0..NN_N_NETS-1). Preserves IX, IY.
nn_switch_net:
    ld (nn_active_net), a
    ld d, a
    ld e, 64
    defb 0xed, 0x30                 ; DE = net_id * 64
    ld hl, nn_net_desc
    add hl, de
    ld (nn_tmp_desc), hl            ; save desc ptr

    ; 1. Copy kb_base[0..3] (desc+0..3) -> P104_KB_BASE
    ld de, P104_KB_BASE
    ld bc, 4
    ldir

    ; 2. Patch 12 entries of P104_PIECE_PAGE from kb_base[0]
    ld a, (P104_KB_BASE)
    ld hl, P104_PIECE_PAGE + 1
    ld (hl), a
    inc l
    ld (hl), a
    inc l
    inc a
    ld (hl), a
    inc l
    ld (hl), a
    inc l
    inc a
    ld (hl), a
    inc l
    ld (hl), a
    ld a, (P104_KB_BASE)
    ld hl, P104_PIECE_PAGE + 0x81
    ld (hl), a
    inc l
    ld (hl), a
    inc l
    inc a
    ld (hl), a
    inc l
    ld (hl), a
    inc l
    inc a
    ld (hl), a
    inc l
    ld (hl), a

    ; 3. Rebuild P104_PH_PAGE (128 entries: t0[0..127], b_lo[0..127], b_hi[0..127])
    ld b, 0                         ; B = ph = 0..127
nn_sw_ph_loop:
    ld a, b
    cp 32
    jr c, nn_sw_idx_ok
    ld a, 31
nn_sw_idx_ok:
    add a, 28                       ; desc + 28 + idx = &ob_map[idx]
    ld hl, (nn_tmp_desc)
    defb 0xed, 0x31
    ld c, (hl)                      ; C = ob (0..7)

    ld hl, (nn_tmp_desc)
    ld a, c
    add a, 4                        ; desc + 4 + ob = &t0_pages[ob]
    defb 0xed, 0x31
    ld a, (hl)                      ; A = t0_page
    ld d, P104_PH_PAGE >> 8
    ld e, b
    ld (de), a                      ; P104_PH_PAGE + ph = t0_page

    ld hl, (nn_tmp_desc)
    ld a, c
    add a, 12                       ; desc + 12 + ob = &cst_lo[ob]
    defb 0xed, 0x31
    ld a, (hl)
    inc d                           ; Page B (+0x00..0x7F = b_lo)
    ld (de), a

    ld hl, (nn_tmp_desc)
    ld a, c
    add a, 20                       ; desc + 20 + ob = &cst_hi[ob]
    defb 0xed, 0x31
    ld a, (hl)
    set 7, e                        ; Page B (+0x80..0xFF = b_hi)
    ld (de), a

    inc b
    ld a, b
    cp 128
    jr nz, nn_sw_ph_loop

    ; 4. Load b1_ptr (desc+60..61) and salt (desc+62)
    ld hl, (nn_tmp_desc)
    ld a, 60
    defb 0xed, 0x31
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (hl)
    ld (nn_cur_b1_base), de
    ld (nn_active_salt), a

    xor a
    ld (nn_finny_valid_w), a
    ld (nn_finny_valid_b), a
    dec a
    ld (P104_FAST_WS), a
    ret
ENDIF

; ---------------------------------------------------------------------------
; Cold fallback path (ply p was special/king/null, or ancestor chain had king/special).
; Entry: MMU4 = 105, MMU7 = 104 (0xE000), EI active. P104_TARGET_PLY, P104_LEAF_FLAG,
;        P104_LAST_TOP already synced by P104.
; Exit:  P104_CUR_PHASE, P104_EVAL_WPTR, P104_EVAL_BPTR (converted to 0x8000..0x9FFF!) set.
;        Preserves IX, IY. EI remains active.
; ---------------------------------------------------------------------------
nn_general_path:
    ld a, 0xff
    ld (nn_c_mmu0), a
    ld (P104_FAST_WS), a            ; invalidate O3 (ws, bs) cache since cold path may touch state
    call nn_update_phase

    xor a
    call nn_prep_half               ; HL = 0xE000-based ptr into P104 acc_buf/scratch
    ld a, h
    sub 0x60                        ; convert MMU7 (0xE000+) -> MMU4 (0x8000+)
    ld h, a
    ld (P104_EVAL_WPTR), hl

    ld a, 1
    call nn_prep_half
    ld a, h
    sub 0x60
    ld h, a
    ld (P104_EVAL_BPTR), hl

    ld a, (P104_LEAF_FLAG)
    or a
    ld a, (P104_TARGET_PLY)
    jr nz, nn_gp_top
    dec a
nn_gp_top:
IF NN_STACK_OK_VAR
    ld (NN_STACK_OK_VAR), a
ELSE
    ld (P104_LOCAL_OK), a
ENDIF
    ld hl, P104_LAST_TOP
    cp (hl)
    ret c
    ld (hl), a
    ret

; ---------------------------------------------------------------------------
; Phase Tracking
; ---------------------------------------------------------------------------
nn_step_phase:
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_sp_same
    ld a, (ix + P_TAKEN)
    or a
    jr z, nn_sp_promo
    and 7
    ld hl, nn_c_pv_tab
    defb 0xed, 0x31
    ld a, c
    sub (hl)
    ld c, a
nn_sp_promo:
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jr z, nn_sp_same
    and 7
    ld hl, nn_c_pv_tab
    defb 0xed, 0x31
    ld a, c
    sub (hl)
    ld c, a
    ld a, (ix + P_PUT)
    and 7
    ld hl, nn_c_pv_tab
    defb 0xed, 0x31
    ld a, c
    add a, (hl)
    ld c, a
nn_sp_same:
    ld a, c
    ret

nn_update_phase:
    ld a, (P104_TARGET_PLY)
    dec a                           ; A = p - 1
    ld e, a
    ld h, P104_META >> 8
nn_up_find:
    ld l, e
    set 6, l
    ld a, (hl)
    and 4
    jr nz, nn_up_found
    dec e
    jr nn_up_find
nn_up_found:
    ld a, e
    or P104_PH & 255
    ld l, a
    ld c, (hl)                      ; C = phase[e]
    ld a, (P104_TARGET_PLY)
    dec a
    sub e
    jr z, nn_up_at_p

    push ix
    push bc
    push de
    call nn_ix_back
    push hl
    pop ix
    pop de
    pop bc
    inc e
nn_up_loop:
    call nn_step_phase
    ld h, P104_META >> 8
    ld a, e
    or P104_PH & 255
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
    ld a, (P104_TARGET_PLY)
    cp e
    jr nz, nn_up_loop
    pop ix

nn_up_at_p:
    call nn_step_phase
    ld a, c
    ld (P104_CUR_PHASE), a
    ld a, (P104_LEAF_FLAG)
    or a
    ret z
    ld a, (P104_TARGET_PLY)
    ld e, a
    ld h, P104_META >> 8
    or P104_PH & 255
    ld l, a
    ld (hl), c
    ld a, e
    set 6, a
    ld l, a
    set 2, (hl)
    ret

; ---------------------------------------------------------------------------
; View Setup, Weight Addressing & 16-Slot Finny Refresh (KB=1..4)
; ---------------------------------------------------------------------------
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

; In: A = (view << 3) | kstate (0..7 White, 8..15 Black; kstate = (kb << 1) | mir).
; Preserves IX, IY.
nn_set_view:
    ld c, a
    and 7                           ; slot 0..7
    rrca
    rrca
    rrca
    and 0xe0                        ; slot * 32 (0, 32, ..., 224)
    ld (nn_finny_off), a

    ld a, c
    rrca
    rrca
    rrca
    and 1                           ; view = 0 (W) or 1 (B)
    ld (nn_cur_view), a
    or a
    jr z, nn_sv_w
    ld a, 0x0f
    ld (nn_cur_hi_xor), a
    ld a, 0x07
    ld (nn_cur_row_xor), a
    ld a, finny_acc_b >> 8
    ld (nn_cur_facc_hi), a
    ld a, finny_sq_b >> 8
    ld (nn_cur_fsq_hi), a
    jr nn_sv_mir
nn_sv_w:
    xor a
    ld (nn_cur_hi_xor), a
    ld (nn_cur_row_xor), a
    ld a, finny_acc_w >> 8
    ld (nn_cur_facc_hi), a
    ld a, finny_sq_w >> 8
    ld (nn_cur_fsq_hi), a
nn_sv_mir:
    xor a
    bit 0, c
    jr z, nn_sv_lo0
    ld a, 0xe0
nn_sv_lo0:
    ld (nn_cur_lo_xor), a
    ld a, c
    rrca
    and 3                           ; kb = 0..3
    ld (nn_cur_kb_idx), a
    ld hl, P104_KB_BASE
    defb 0xed, 0x31
    ld a, (hl)                      ; kb_base[kb]
    ld hl, P104_KB_BASE
    sub (hl)                        ; kb_add = kb_base[kb] - kb_base[0]
    ld (nn_cur_kb_add), a
    ret

nn_map_w32:
    ld h, P104_PIECE_PAGE >> 8
    ld l, a
    ld a, (nn_cur_kb_add)
    add a, (hl)
    inc h                           ; piece_slot == piece_page + 256
    ld b, (hl)
    ld hl, nn_c_mmu0
    cp (hl)
    jr z, nn_mw_same
    ld (hl), a
    defb 0xed, 0x92, 0x50           ; NEXTREG 0x50, A
nn_mw_same:
    ld h, P104_SQ_HI >> 8
    ld l, c
    ld a, (nn_cur_hi_xor)
    xor (hl)
    xor b
    ld b, a
    inc h                           ; sq_lo
    ld a, (nn_cur_lo_xor)
    xor (hl)
    ld l, a
    ld h, b
    ret

nn_sq_de_same_piece:
    ld d, P104_SQ_HI >> 8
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

; In: A = (view << 3) | kstate (0..15). Out: HL = finny_acc_{w|b} + slot*32.
nn_finny_refresh:
    call nn_set_view
    ld a, (nn_finny_off)
    rlca
    rlca
    rlca                            ; slot 0..7
    ld hl, nn_bit_tab
    defb 0xed, 0x31
    ld b, (hl)                      ; B = 1 << slot
    ld a, (nn_cur_view)
    or a
    ld hl, nn_finny_valid_w
    jr z, nn_fr_vptr
    ld hl, nn_finny_valid_b
nn_fr_vptr:
    ld a, (hl)
    and b
    jr nz, nn_finny_hit

    ld a, (hl)
    or b
    ld (hl), a
    ; HL = nn_cur_b1_base + nn_cur_kb_idx * 32
    ld a, (nn_cur_kb_idx)
    ld d, a
    ld e, 32
    defb 0xed, 0x30
    ld hl, (nn_cur_b1_base)
    add hl, de
    ld a, (nn_finny_off)
    ld e, a
    ld a, (nn_cur_facc_hi)
    ld d, a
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
    ld d, a
    and 7
    dec a
    cp 6
    jr nc, nn_fm_dead
    ld e, l
    ld a, (nn_cur_fsq_hi)
    ld h, a
    ld l, c
    ld (hl), e
    inc h                           ; finny_pc
    ld (hl), d
    ld a, d
    ld c, e
    call nn_map_w32
    ld a, (nn_cur_facc_hi)
    ld d, a
    ld a, (nn_finny_off)
    ld e, a
    call nn_add_w32
    jr nn_fm_next
nn_fm_dead:
    ld a, (nn_cur_fsq_hi)
    ld h, a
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
    ld d, l
    ld a, (hl)
    ld e, a
    and 7
    dec a
    cp 6
    jr c, nn_fh_have
nn_fh_dead:
    xor a
    ld d, a
    ld e, a
nn_fh_have:
    ld a, (nn_cur_fsq_hi)
    ld h, a
    ld l, c
    ld a, (hl)
    cp d
    jr nz, nn_fh_changed
    or a
    jr z, nn_fh_next
    inc h                           ; finny_pc
    ld a, (hl)
    cp e
    jr z, nn_fh_next
    dec h
    ld a, (hl)
nn_fh_changed:
    push bc
    inc h
    ld b, (hl)
    ld (hl), e
    dec h
    ld (hl), d
    or a
    jr z, nn_fh_add_cur
    push de
    ld c, a
    ld a, b
    call nn_map_w32
    ld a, (nn_cur_facc_hi)
    ld d, a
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
    ld a, (nn_cur_facc_hi)
    ld d, a
    ld a, (nn_finny_off)
    ld e, a
    call nn_add_w32
nn_fh_done_slot:
    pop bc
nn_fh_next:
    inc c
    djnz nn_fh_loop
nn_finny_ret:
    ld a, (nn_cur_facc_hi)
    ld h, a
    ld a, (nn_finny_off)
    ld l, a
    ret

; ---------------------------------------------------------------------------
; Accumulator Hierarchy & Single-Half Fallback Path (writes P104 acc_buf/scratch via MMU7)
; ---------------------------------------------------------------------------
nn_acc_ptr:
    ld d, a
    ld e, 64
    defb 0xed, 0x30
    ld a, d
    add a, P104_ACC_BUF >> 8
    ld h, a
    ld l, e
    ret

; Out: HL = 0xE000-based pointer into P104 (acc_buf or scratch).
nn_prep_half:
    ld (nn_tmp_v), a
    or a
    jr z, nn_ph_w_cfg
    ld a, 2
    ld (nn_tmp_bit), a
    ld a, P104_BS & 255
    ld (nn_tmp_st_or), a
    ld a, 0x86
    ld (nn_tmp_king), a
    ld a, 32
    ld (nn_tmp_half_off), a
    ld a, nn_kstate_b >> 8
    ld (nn_tmp_ks_hi), a
    jr nn_ph_cfg_done
nn_ph_w_cfg:
    ld a, 1
    ld (nn_tmp_bit), a
    ld a, P104_WS & 255
    ld (nn_tmp_st_or), a
    ld a, 0x06
    ld (nn_tmp_king), a
    xor a
    ld (nn_tmp_half_off), a
    ld a, nn_kstate_w >> 8
    ld (nn_tmp_ks_hi), a
nn_ph_cfg_done:

    ld a, (P104_TARGET_PLY)
    dec a
    ld b, a                         ; B = src
    ld a, (nn_tmp_bit)
    ld c, a
    ld h, P104_META >> 8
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

    ld a, (P104_TARGET_PLY)
    dec a
    sub b
    jr z, nn_ph_direct_p

    push ix
    call nn_ix_back
    ld (nn_tmp_frame), hl
    push hl
    pop ix
    ld a, (P104_TARGET_PLY)
    sub b
    ld b, a
nn_ph_kscan:
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_ph_knext
    ld a, (nn_tmp_king)
    cp (ix + P_MAN)
    jr nz, nn_ph_knext
    ld a, (nn_tmp_ks_hi)
    ld h, a
    ld l, (ix + P_TO)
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
    ld a, (nn_tmp_ks_hi)
    ld h, a
    ld l, (ix + P_TO)
    ld a, (hl)
    ld hl, nn_tmp_cur_st
    cp (hl)
    jr z, nn_ph_dp_nochg
    ld (hl), a
nn_ph_do_finny:
    ld a, (nn_tmp_v)
    rlca
    rlca
    rlca                            ; view << 3
    ld hl, nn_tmp_cur_st
    or (hl)
    call nn_finny_refresh           ; HL = finny_acc_{w|b} + slot*32
    push hl
    ld a, (P104_LEAF_FLAG)
    or a
    jr z, nn_ph_finny_leaf
    ld a, (P104_TARGET_PLY)
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld e, a
    ld d, h
    pop hl
    push de
    ld bc, 32
    ldir
    ld a, (P104_TARGET_PLY)
    call nn_mark_half_valid
    pop hl
    ret
nn_ph_finny_leaf:
    ; Copy 32 B from P105 finny_acc into P104 scratch (via MMU7) so P104 nn_run_w_b can read it!
    ld d, P104_META >> 8
    ld a, (nn_tmp_half_off)
    ld e, a
    pop hl
    push de
    ld bc, 32
    ldir
    pop hl
    ret

nn_ph_dp_nochg:
    ld a, (nn_tmp_v)
    rlca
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
    rlca
    ld hl, nn_tmp_cur_st
    or (hl)
    call nn_set_view

    ld ix, (nn_tmp_frame)
    ld a, (nn_tmp_src_ply)
    ld e, a
    inc e
    ld a, (P104_TARGET_PLY)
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
    ld a, (P104_TARGET_PLY)
    dec a
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld l, a
    ld (nn_tmp_src), hl

    ld a, (P104_LEAF_FLAG)
    or a
    jr z, nn_ph_leaf_p

    ld a, (P104_TARGET_PLY)
    call nn_acc_ptr
    ld a, (nn_tmp_half_off)
    add a, l
    ld l, a
    ld (nn_tmp_dst), hl
    push hl
    call nn_apply_move_half
    ld a, (P104_TARGET_PLY)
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
    ld h, P104_META >> 8
    ld (nn_tmp_dst), hl
    push hl
    call nn_apply_move_half
    pop hl
    ret

nn_mark_half_valid:
    push bc
    ld c, a
    ld a, (nn_tmp_st_or)
    or c
    ld l, a
    ld h, P104_META >> 8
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
    jp nn_c_store_half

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
; Cold loops + 16-slot Finny buffers in Page 105 (8 White + 8 Black for KB=1..4)
; ---------------------------------------------------------------------------
INCLUDE "nn32_cold_loops.inc"

    align 256
ASSERT ($ & 255) == 0
finny_acc_w:    defs 256
ASSERT ($ & 255) == 0
finny_acc_b:    defs 256
ASSERT (finny_acc_b >> 8) == (finny_acc_w >> 8) + 1

ASSERT ($ & 255) == 0
finny_sq_w:     defs 256
ASSERT ($ & 255) == 0
finny_pc_w:     defs 256
ASSERT (finny_pc_w >> 8) == (finny_sq_w >> 8) + 1

ASSERT ($ & 255) == 0
finny_sq_b:     defs 256
ASSERT ($ & 255) == 0
finny_pc_b:     defs 256
ASSERT (finny_pc_b >> 8) == (finny_sq_b >> 8) + 1

nn32_cold_end:
ASSERT (nn32_cold_end - nn_c_org) <= 8192
