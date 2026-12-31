; Z80N 128-unit NNUE v3 COLD kernel (Next 2 MB, page 105, MMU4 0x8000..0x9FFF).
; Dedicated ultra-clean cold kernel for H=128, KB=1, OB=1, ANTI=0 (1..3 nets, 62/64p).
; No Finny cache, no king-bucket tables, no OB phase tracking — root refreshes directly
; into P104_ACC_BUF[0], net switch updates only 16 bytes in P104 (~300 T once per phase change!).
; Cold fallback only handles promotions, castling, EP, null moves, or ply >= 17.
; Called from nn32_bridge.inc (MMU5 page 91) with Page 104 mapped in MMU7 (0xE000..0xFFFF).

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
NN_MAX_PLY      EQU 16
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

; Fixed entry vectors in Page 105 (identical ABI to H=32!):
nn_p105_init_vec:   jp nn_init_root     ; +0x0020: init/switch net -> A=irq, C=salt, B=own_mode, DI!
nn_p105_gen_vec:    jp nn_general_path  ; +0x0023: cold fallback -> populates acc_buf/scratch & wptr/bptr

; Cold-only local variables (Page 105)
nn_c_mmu0:          defb 0xff
nn_active_net:      defb 0              ; net 0 is preloaded in P104 at assembly time
nn_active_salt:     defb 0
nn_cur_pg_xor:      defb 0              ; 0 for White view, 1 for Black view
nn_cur_hi_xor:      defb 0              ; 0 for White view, 0x1C for Black view
nn_ir_cnt:          defb 0
nn_ir_hasq:         defb 0
nn_tmp_v:           defb 0
nn_tmp_bit:         defb 0
nn_tmp_half_off:    defb 0
nn_tmp_src_ply:     defb 0
nn_tmp_cnt:         defb 0
nn_cur_b1_base:     defw nn_b1_net0
nn_tmp_src:         defw 0
nn_tmp_dst:         defw 0
nn_tmp_frame:       defw 0

INCLUDE "nn128_cold_meta.inc"

; ---------------------------------------------------------------------------
; Compute root acc_buf[0] (256 B: 128 W + 128 B) from BH[0..31], switch active
; phase net if needed, and init per-ply metadata.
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
    ld (nn_ir_cnt), a
    ld (nn_ir_hasq), a
    dec a
    ld (nn_c_mmu0), a

    ld hl, P104_HAS
    ld b, 24
    xor a
nn_ir_clr:
    ld (hl), a
    inc hl
    djnz nn_ir_clr
    ld a, 3
    ld (P104_HAS), a

IF NN_N_NETS > 1
    ; Quick scan BH[0..31] to count alive pieces & detect queens for net selection
    ld bc, 0x2000                   ; B = 32, C = 0
nn_ir_cnt_loop:
    ld h, NN_BH_HI
    ld l, c
    ld l, (hl)
    ld a, l
    cp 0x7f
    jr z, nn_ir_cnext
    cp 0x44
    jr c, nn_ir_cnext
    cp 0xbc
    jr nc, nn_ir_cnext
    ld a, (hl)
    and 7
    dec a
    cp 6
    jr nc, nn_ir_cnext
    ld hl, nn_ir_cnt
    inc (hl)
    cp 4                            ; pt1 - 1 == 4 -> Queen (pt1 == 5)
    jr nz, nn_ir_cnext
    ld a, 1
    ld (nn_ir_hasq), a
nn_ir_cnext:
    inc c
    djnz nn_ir_cnt_loop

    call nn_select_net              ; A = net_id (0..NN_N_NETS-1)
    ld hl, nn_active_net
    cp (hl)
    call nz, nn_switch_net
ENDIF

    ; Initialize acc_buf[0] White (+0x00) and Black (+0x80) with B1[net_id][0..127]
    ld hl, (nn_cur_b1_base)
    ld de, P104_ACC_BUF
    ld bc, 128
    ldir
    ld hl, (nn_cur_b1_base)
    ld de, P104_ACC_BUF + 128
    ld bc, 128
    ldir

    ; Add all alive pieces in BH[0..31] to BOTH White and Black root accumulators!
    ld bc, 0x2000                   ; B = 32 slots, C = 0
nn_ir_add_loop:
    push bc
    ld h, NN_BH_HI
    ld l, c
    ld l, (hl)
    ld a, l
    cp 0x7f
    jr z, nn_ir_anext
    cp 0x44
    jr c, nn_ir_anext
    cp 0xbc
    jr nc, nn_ir_anext
    ld a, (hl)
    ld d, a                         ; D = piece code
    and 7
    dec a
    cp 6
    jr nc, nn_ir_anext
    ld e, l                         ; E = mailbox square

    ; White view: pg_xor = 0, hi_xor = 0
    xor a
    ld (nn_cur_pg_xor), a
    ld (nn_cur_hi_xor), a
    ld a, d
    ld c, e
    push de
    call nn_map_w128
    ld de, P104_ACC_BUF
    call nn_add_w128
    pop de

    ; Black view: pg_xor = 1, hi_xor = 0x1C
    ld a, 1
    ld (nn_cur_pg_xor), a
    ld a, 0x1c
    ld (nn_cur_hi_xor), a
    ld a, d
    ld c, e
    call nn_map_w128
    ld de, P104_ACC_BUF + 128
    call nn_add_w128
nn_ir_anext:
    pop bc
    inc c
    djnz nn_ir_add_loop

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
    cp 17
    jr c, nn_sn_0
    cp 25
    jr c, nn_sn_1
    cp 29
    jr c, nn_sn_2
    ld a, 3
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

; Switch active net in P104 (copies only 12 piece pages + T0/T1/cst = 16 B, ~300 T!).
; In: A = net_id (0..NN_N_NETS-1). Preserves IX, IY.
nn_switch_net:
    ld (nn_active_net), a
    ld d, a
    ld e, 32
    defb 0xed, 0x30                 ; DE = net_id * 32
    ld hl, nn_net_desc
    add hl, de                      ; HL = &nn_net_desc[net_id]

    ; Patch 12 entries in P104_PIECE_PAGE from desc+0..5 (even page for White piece, even|1 for Black)
    ld b, 6
    ld c, 1                         ; piece code 1..6 (White) and 0x81..0x86 (Black)
nn_sw_pp:
    ld a, (hl)                      ; even page for White piece c
    ld d, P104_PIECE_PAGE >> 8
    ld e, c
    ld (de), a
    or 1                            ; odd page for Black piece c | 0x80
    set 7, e
    ld (de), a
    inc hl
    inc c
    djnz nn_sw_pp

    ; Copy T0_base, T1_base, cst_lo, cst_hi (4 bytes: desc+6..9) -> P104_CUR_T0_BASE..+3
    ld de, P104_CUR_T0_BASE
    ld bc, 4
    ldir

    ; Load b1_ptr (desc+10..11) and salt (desc+12)
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (hl)
    ld (nn_cur_b1_base), de
    ld (nn_active_salt), a
    ret
ENDIF

; ---------------------------------------------------------------------------
; Cold fallback path (promotions, castling, EP, null moves, or ply >= 17).
; Entry: MMU4 = 105, MMU7 = 104 (0xE000), EI active.
; Exit:  P104_EVAL_WPTR, P104_EVAL_BPTR (converted to 0x8000..0x9FFF!) set.
; Preserves IX, IY. EI remains active.
; ---------------------------------------------------------------------------
nn_general_path:
    ld a, 0xff
    ld (nn_c_mmu0), a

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
    cp NN_MAX_PLY
    jr c, nn_gp_top
    ld a, NN_MAX_PLY - 1            ; cap watermark at 15 (highest acc_buf slot)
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
; View Mapping & Single-Half Fallback (writes P104 acc_buf/scratch via MMU7)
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

; In: A = ply (0..15 -> P104_ACC_BUF + ply*256; >=16 -> P104_SCRATCH).
; Out: HL = 0xE000-based pointer (+ nn_tmp_half_off). Preserves BC, DE.
nn_acc_ptr_half:
    cp NN_MAX_PLY
    jr nc, nn_aph_scratch
    add a, P104_ACC_BUF >> 8
    ld h, a
    ld a, (nn_tmp_half_off)
    ld l, a
    ret
nn_aph_scratch:
    ld h, P104_SCRATCH >> 8
    ld a, (nn_tmp_half_off)
    ld l, a
    ret

; In: A = piece code, C = mailbox sq. Uses nn_cur_pg_xor, nn_cur_hi_xor. Out: HL = W128 in MMU0.
; Preserves BC, DE, IX, IY.
nn_map_w128:
    ld h, P104_PIECE_PAGE >> 8
    ld l, a
    ld a, (nn_cur_pg_xor)
    xor (hl)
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
    inc h                           ; sq_lo
    ld l, (hl)
    ld h, a
    ret

; Prepare one half (A = 0 White, 1 Black) for P104_TARGET_PLY.
; Out: HL = 0xE000-based pointer into P104 (acc_buf or scratch).
nn_prep_half:
    ld (nn_tmp_v), a
    or a
    jr z, nn_ph_w
    ld a, 2
    ld (nn_tmp_bit), a
    ld a, 128
    ld (nn_tmp_half_off), a
    ld a, 1
    ld (nn_cur_pg_xor), a
    ld a, 0x1c
    ld (nn_cur_hi_xor), a
    jr nn_ph_find_init
nn_ph_w:
    ld a, 1
    ld (nn_tmp_bit), a
    xor a
    ld (nn_tmp_half_off), a
    ld (nn_cur_pg_xor), a
    ld (nn_cur_hi_xor), a
nn_ph_find_init:
    ld a, (P104_TARGET_PLY)
    dec a
    cp NN_MAX_PLY
    jr c, nn_ph_b_ok
    ld a, NN_MAX_PLY - 1            ; valid acc_buf slots are strictly 0..15!
nn_ph_b_ok:
    ld b, a                         ; B = search start ply (<= 15)
    ld a, (nn_tmp_bit)
    ld c, a
nn_ph_find:
    ld hl, P104_HAS
    ld a, b
    defb 0xed, 0x31
    ld a, (hl)
    and c
    jr nz, nn_ph_found
    dec b
    jr nn_ph_find
nn_ph_found:
    ld a, b
    ld (nn_tmp_src_ply), a          ; src_ply in 0..15

    ld a, (P104_TARGET_PLY)
    dec a
    sub b                           ; missing ancestors = (p - 1) - src_ply
    jr z, nn_ph_at_p_noix

    push ix
    call nn_ix_back                 ; HL = frame[src_ply + 1]
    push hl
    pop ix
    ld a, (nn_tmp_src_ply)
    ld e, a
    inc e                           ; E = q = src_ply + 1
    ld a, (P104_TARGET_PLY)
    sub e                           ; count = p - (src_ply + 1) >= 1
    ld (nn_tmp_cnt), a
nn_ph_anc_loop:
    push de
    ld a, e
    dec a
    call nn_acc_ptr_half
    ld (nn_tmp_src), hl
    pop de
    push de
    ld a, e
    call nn_acc_ptr_half
    ld (nn_tmp_dst), hl
    call nn_apply_move_half
    pop de
    ld a, e
    cp NN_MAX_PLY
    jr nc, nn_ph_anc_nomark         ; e >= 16 used scratch -> do NOT mark nn_has[e]!
    ld hl, P104_HAS
    defb 0xed, 0x31
    ld a, (nn_tmp_bit)
    or (hl)
    ld (hl), a
nn_ph_anc_nomark:
    inc e
    push de
    ld de, FRAME
    add ix, de
    pop de
    ld hl, nn_tmp_cnt
    dec (hl)
    jr nz, nn_ph_anc_loop
    pop ix

nn_ph_at_p_noix:
    ld a, (P104_TARGET_PLY)
    dec a
    call nn_acc_ptr_half            ; if p-1 >= 16 -> P104_SCRATCH (already populated by anc loop!)
    ld (nn_tmp_src), hl

    ld a, (P104_LEAF_FLAG)
    or a
    jr z, nn_ph_leaf_p

    ; Interior ply p <= 15: store into acc_buf[p] and mark valid!
    ld a, (P104_TARGET_PLY)
    call nn_acc_ptr_half
    ld (nn_tmp_dst), hl
    push hl
    call nn_apply_move_half
    ld a, (P104_TARGET_PLY)
    ld hl, P104_HAS
    defb 0xed, 0x31
    ld a, (nn_tmp_bit)
    or (hl)
    ld (hl), a
    pop hl
    ret

nn_ph_leaf_p:
    ld a, (ix + S_FLAGS)
    dec a
    jr nz, nn_ph_leaf_scratch
    ld hl, (nn_tmp_src)
    ret

nn_ph_leaf_scratch:
    ld h, P104_SCRATCH >> 8
    ld a, (nn_tmp_half_off)
    ld l, a
    ld (nn_tmp_dst), hl
    push hl
    call nn_apply_move_half
    pop hl
    ret

nn_apply_move_half:
    ld a, (ix + S_FLAGS)
    dec a
    jr nz, nn_am_moved
    ld hl, (nn_tmp_src)
    ld de, (nn_tmp_dst)
    ld a, h
    cp d
    ret z                           ; src == dst (in-place scratch) -> no-op!
    ld bc, 128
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
    call nn_map_w128
    ld de, (nn_tmp_src)
    ld bc, (nn_tmp_dst)
    call nn_victim_128
    ld hl, (nn_tmp_dst)
    ld (nn_tmp_src), hl
nn_am_nv:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w128                ; HL = W_from (MMU0)
    ; Compute DE = W_to in same MMU0 page!
    push hl
    ld h, P104_SQ_HI >> 8
    ld l, (ix + P_TO)
    ld a, (nn_cur_hi_xor)
    xor (hl)
    ld d, a
    inc h                           ; sq_lo
    ld e, (hl)
    pop hl
    push hl
    push de
    ld de, (nn_tmp_dst)
    push de
    exx
    pop de                          ; DE' = dst
    pop hl                          ; HL' = W_to
    exx
    pop hl                          ; HL = W_from
    ld bc, (nn_tmp_src)             ; BC = src
    jp nn_c_store_128

nn_am_special:
    ld hl, (nn_tmp_src)
    ld de, (nn_tmp_dst)
    ld a, h
    cp d
    jr z, nn_ams_copied             ; in-place scratch!
    ld bc, 128
    ldir
nn_ams_copied:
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
    call nn_map_w128
    ld de, (nn_tmp_dst)
    jp nn_sub_w128

nn_add_dst_piece:
    call nn_map_w128
    ld de, (nn_tmp_dst)
    jp nn_add_w128

; ---------------------------------------------------------------------------
; 128-unit cold wrappers over compact 32-unit unrolled loops
; ---------------------------------------------------------------------------
nn_c_store_128:
    call nn_c_store_32
    call nn_c_store_32
    call nn_c_store_32
    jp nn_c_store_32

nn_victim_128:
    call nn_victim_32
    call nn_victim_32
    call nn_victim_32
    jp nn_victim_32

nn_add_w128:
    call nn_add_w32
    call nn_add_w32
    call nn_add_w32
    jp nn_add_w32

nn_sub_w128:
    call nn_sub_w32
    call nn_sub_w32
    call nn_sub_w32
    jp nn_sub_w32

INCLUDE "nn128_cold_loops.inc"

nn32_cold_end:
ASSERT (nn32_cold_end - nn_c_org) <= 8192
