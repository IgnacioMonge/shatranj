; Z80N 64-unit NNUE v3 HOT kernel (Next 2 MB, page 104, MMU4 0x8000..0x9FFF).
; Dedicated ultra-fast architecture for H=64, KB=1, OB=1, ANTI=0 (1..6 phase nets, 62/64p).
; Because KB=1, OB=1, and H=64:
;   - ZERO king-bucket tracking, ZERO mirror XOR, ZERO Finny cache, ZERO phase/OB tracking
;   - King moves run in the fast hot path (never fall back to P105!)
;   - Each piece type (both own & enemy views) fits in 1 single 8 KiB page:
;       lower 4 KiB (H bit4=0) = own (enemy=0), upper 4 KiB (H bit4=1) = opp (enemy=1)
;     -> W->B view flip is ZERO MMU switches (just H ^= 0x1E, L -= 64) for BOTH quiet AND captures!
;   - T0 (16 KiB = 2p) and T1 (16 KiB = 2p) each map in ONE single MMU6+MMU7 window (64u straight-line)!
;   - acc_buf[0..15] = 16 x 128 B = 2048 B -> full 64u straight-line hot loops fit in P104!

IFNDEF NN_BH_HI
NN_BH_HI        EQU 0x3E
ENDIF
IFNDEF NN_STACK_OK_VAR
NN_STACK_OK_VAR EQU 0
ENDIF
IFNDEF NN_IRQ_FLAG_VAR
NN_IRQ_FLAG_VAR EQU 0x6EFE
ENDIF
IFNDEF NN_R_SHIFT
NN_R_SHIFT      EQU 1
ENDIF

FRAME           EQU 52
NN_MAX_PLY      EQU 16              ; acc_buf[0..15] = 16 x 128 B = 2048 B (covers MAX_PLY=15!)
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

; IM2 interrupt handler at 0x8000 while MMU4 = 104 (identical copy in page 105).
nn_isr:
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, NN_IRQ_FLAG_VAR
    set 0, (hl)
    pop hl
    ei
    reti

ASSERT ($ - nn_org) <= 0x0020
    defs 0x0020 - ($ - nn_org)

; Fixed entry vectors (identical ABI to H=32 / H=128 nn32_bridge.inc!):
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
nn_cur_t0_base: defb NN_NET0_T0     ; 2-contiguous T0 page base for active net
nn_cur_t1_base: defb NN_NET0_T1     ; 2-contiguous T1 page base for active net
nn_cur_cst:     defw NN_NET0_CST    ; 16-bit rounded bias for active net
nn_cur_tb_w:    defb 0              ; T_base for White half (T0 if W stm, T1 if B stm)
nn_cur_tb_b:    defb 0              ; T_base for Black half (T1 if W stm, T0 if B stm)
nn_tmp_cnt:     defb 0
nn_eval_wptr:   defw 0
nn_eval_bptr:   defw 0
nn_tmp_src:     defw 0
nn_tmp_dst:     defw 0
nn_tmp_frame:   defw 0
nn_has:         defs 24             ; valid bitmask per ply (bit0=W, bit1=B; 3=both valid)

; ---------------------------------------------------------------------------
; Main evaluation entry for frame IX (H=64 KB=1 OB=1 hot path in Page 104).
; Exit:
;   CF = 0: HL = signed D, A = irq_flag (cleared under DI!), MMU6=0/MMU7=1.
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

    ld h, acc_buf >> 8
    ld l, 0
    ld d, h
    ld e, 64
    call nn_run_w_b
    jp nn_eval_exit

nn_anc_chk_fail:
    pop ix
nn_fallback_eval:
    scf                             ; signal bridge to run cold P105 0x8023 then P104 0x8026
    ret

nn_non_root:
    ld (nn_target_ply), a
    cp NN_MAX_PLY                   ; CF = 1 iff ply <= 15 (fits in acc_buf[0..15])
    jr nc, nn_leaf_zero
    ld a, (ix + S_LEFT)
    dec a
    cp 127
    ld a, 1
    jr c, nn_set_leaf
nn_leaf_zero:
    xor a
nn_set_leaf:
    ld (nn_leaf_flag), a

    ; Invalidate stale plies > ok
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
    ld hl, nn_has
    defb 0xed, 0x31                 ; HL = &nn_has[nn_last_top]
nn_sync_loop:
    ld (hl), 0
    dec hl
    dec a
    cp b
    jr nz, nn_sync_loop
    ld (nn_last_top), a
nn_sync_done:

    ; If ply > NN_MAX_PLY (i.e. ply >= 17), parent >= 16 cannot sit in acc_buf -> cold P105.
    ld a, (nn_target_ply)
    cp NN_MAX_PLY + 1
    jr nc, nn_fallback_eval

    ; Unified normal move gate (KB=1: king moves are normal moves too!).
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_fallback_eval
    ld a, (ix + P_SPEC)
    or a
    jr nz, nn_fallback_eval
    ld a, (ix + P_MAN)
    cp (ix + P_PUT)
    jr nz, nn_fallback_eval

    ; Check if parent p - 1 already has both W+B valid in acc_buf[p - 1].
    ld a, (nn_target_ply)
    dec a                           ; A = p - 1 (0..15)
    ld hl, nn_has
    defb 0xed, 0x31
    ld a, (hl)
    and 3
    cp 3
    jp z, nn_fast_ready

    ; Recover missing normal/null ancestors from ok = nn_last_top .. p - 1 (all <= 15!).
    ld a, (nn_last_top)
    ld d, a                         ; D = ok
    ld a, (nn_target_ply)
    dec a
    sub d                           ; steps = (p - 1) - ok
    jr c, nn_fallback_eval
    jr z, nn_fallback_eval
    ld c, a                         ; C = count >= 1
    ld hl, nn_has
    ld a, d
    defb 0xed, 0x31
    ld a, (hl)
    and 3
    cp 3
    jr nz, nn_fallback_eval

    push ix
    ld a, c                         ; steps back -> frame[ok + 1]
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
nn_anc_chk_ok:
    ld de, FRAME
    add ix, de
    djnz nn_anc_chk

    ; All ancestors ok+1..p-1 are normal/null moves: populate acc_buf[ok+1..p-1] together!
    ld a, (nn_last_top)
    ld e, a                         ; E = ok
    call nn_acc_ptr                 ; HL = acc_buf[ok]
    ld (nn_tmp_src), hl
    ld ix, (nn_tmp_frame)
    inc e                           ; E = q = ok + 1
    ld a, (nn_target_ply)
    sub e
    ld (nn_tmp_cnt), a
nn_fast_anc_loop:
    ld hl, (nn_tmp_src)
    push de
    ld de, 128
    add hl, de                      ; dst = acc_buf[q] = src + 128!
    ld (nn_tmp_dst), hl
    call nn_apply_fast_move_128
    pop de
    ld hl, nn_has
    ld a, e
    defb 0xed, 0x31
    ld (hl), 3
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
    jr nn_fr_go

; Parent p - 1 is ready in acc_buf[p - 1] and ply p is a normal move.
nn_fast_ready:
    ld a, (nn_target_ply)
    dec a
    call nn_acc_ptr
    ld (nn_tmp_src), hl

nn_fr_go:
    ; Set White/Black LUT base pages from side-to-move (OB=1 -> constant T0/T1!).
    bit 7, (ix + S_COLOR)
    jr nz, nn_fr_blk
    ld a, (nn_cur_t0_base)
    ld (nn_cur_tb_w), a
    ld a, (nn_cur_t1_base)
    ld (nn_cur_tb_b), a
    jr nn_fr_branch
nn_fr_blk:
    ld a, (nn_cur_t1_base)
    ld (nn_cur_tb_w), a
    ld a, (nn_cur_t0_base)
    ld (nn_cur_tb_b), a
nn_fr_branch:
    ld a, (nn_leaf_flag)
    or a
    jp nz, nn_fast_store

    ; --- Super-fast fused leaf (H=64, ZERO MMU switch on W->B flip!) ---
    ld bc, (nn_cur_cst)
    push bc
    exx
    pop bc                          ; BC' = rounded bias
    exx

    ld a, (ix + P_TAKEN)
    or a
    jr nz, nn_fl_cap

    ; Quiet fused leaf: 1 MMU6+MMU7 window per half, ZERO MMU0 switch on W->B!
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w64_w               ; HL = W_from_w (MMU0)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w
    push de
    exx
    pop hl                          ; HL' = W_to_w
    exx
    ld bc, (nn_tmp_src)             ; BC = src_w
    ld a, (nn_cur_tb_w)
    call nn_leaf_64_run             ; BC -> src_b (+64), adds 64u to BC'
    ; Flip W->B in-place (SAME MMU0 page! H ^= 0x1E, L -= 64)
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    ld a, (nn_cur_tb_b)
    call nn_leaf_64_run
nn_fl_exit:
    exx
    push bc
    exx
    pop hl
    jp nn_eval_exit

    ; Capture fused leaf: MMU0=W_man, MMU7=W_taken (SAME page for W+B!), MMU6 sweeps T+0,T+1
nn_fl_cap:
    ld h, piece_page >> 8
    ld l, a
    ld a, (hl)                      ; W_taken page (holds BOTH White and Black views!)
    defb 0xed, 0x92, 0x57           ; NEXTREG 0x57, W_taken_page (MMU7!)
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w64_w               ; HL = W_from_w (MMU0)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w (bit 4 = half[man])
    push de
    exx
    pop hl                          ; HL' = W_to_w (MMU0)
    exx
    ld a, d
    xor 0x10                        ; taken is ALWAYS opposite color of mover!
    or 0xe0
    ld d, a                         ; DE = W_taken_w in MMU7 (0xE000..0xFFFF)
    ld bc, (nn_tmp_src)             ; BC = src_w
    ld a, (nn_cur_tb_w)
    call nn_leaf_cap_64_run         ; BC -> src_b (+64), adds 64u to BC'
    ; Flip W->B in-place (ZERO MMU0 or MMU7 switches!)
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    ld a, d
    xor 0x1e                        ; preserves top 0xE0!
    ld d, a
    ld a, e
    sub 64
    ld e, a
    exx
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    ld a, (nn_cur_tb_b)
    call nn_leaf_cap_64_run
    jr nn_fl_exit

; --- Super-fast unified store + dot product (interior ply p <= 15) ---
nn_fast_store:
    ld hl, (nn_tmp_src)
    ld de, 128
    add hl, de                      ; dst = acc_buf[p] = acc_buf[p - 1] + 128!
    ld (nn_tmp_dst), hl

    ld a, (nn_target_ply)
    ld e, a
    ld hl, nn_has
    defb 0xed, 0x31
    ld (hl), 3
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

    ; Fused quiet store + dot product in ONE single pass (ZERO MMU0 switch on W->B!)
    ld bc, (nn_cur_cst)
    push bc
    exx
    pop bc                          ; BC' = rounded bias
    exx
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w64_w               ; HL = W_from_w
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w
    push de
    exx
    pop hl                          ; HL' = W_to_w
    exx
    ld bc, (nn_tmp_src)             ; BC = src_w
    ld de, (nn_tmp_dst)             ; DE = dst_w
    ld a, (nn_cur_tb_w)
    call nn_store_eval_64_run       ; writes dst_w AND dots; BC -> src_b, DE -> dst_b!
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    ld a, (nn_cur_tb_b)
    call nn_store_eval_64_run
    jp nn_fl_exit

nn_fs_cap:
    call nn_apply_fast_move_128
    ld hl, (nn_tmp_dst)             ; HL = acc[p] (W)
    ld bc, (nn_cur_cst)
    ld a, (nn_cur_tb_w)
    call nn_dot_64                  ; HL advances +64 -> acc[p] + 64 (B)!
    ld a, (nn_cur_tb_b)
    call nn_dot_64
    ld h, b
    ld l, c
    jr nn_eval_exit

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
    ret z
    xor a                           ; CF = 0!
    ld (NN_IRQ_FLAG_VAR), a
    inc a                           ; A = 1, CF = 0, HL preserved, DI
    ret

; ---------------------------------------------------------------------------
; H=64 Helpers (KB=1, OB=1, mir=0, same-page W->B flip!)
; ---------------------------------------------------------------------------

; In: A = ply (0..15). Out: HL = acc_buf + 128 * A. Destroys A. Preserves BC, DE, IX, IY.
nn_acc_ptr:
    srl a                           ; A = ply >> 1 (0..7), CF = ply & 1
    ld h, a                         ; preserves CF!
    ld a, 0                         ; preserves CF!
    rra                             ; 0x00 (even ply) or 0x80 (odd ply)
    ld l, a
    ld a, h
    add a, acc_buf >> 8
    ld h, a
    ret

; Build 128-byte acc at (nn_tmp_dst) from (nn_tmp_src) for normal/null move at IX.
; Preserves IX, IY.
nn_apply_fast_move_128:
    ld a, (ix + S_FLAGS)
    dec a
    jr nz, nn_afm_moved
    ld hl, (nn_tmp_src)
    ld de, (nn_tmp_dst)
    ld bc, 128
    ldir
    ret
nn_afm_moved:
    ld a, (ix + P_MAN)
    ld c, (ix + P_FROM)
    call nn_map_w64_w               ; HL = W_from_w (MMU0)
    ld a, (ix + P_TO)
    call nn_sq_de_w                 ; DE = W_to_w
    push hl                         ; stack: W_from_w
    push de                         ; stack: W_to_w, W_from_w
    ld hl, (nn_tmp_dst)             ; preserves DE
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
    call nn_store_64                ; BC -> src_b (+64), DE' -> dst_b (+64)
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    jp nn_store_64

nn_afm_cap:
    ld h, piece_page >> 8
    ld l, a
    ld a, (hl)                      ; W_taken page (SAME page for W+B!)
    ld hl, nn_cur_mmu6
    cp (hl)
    jr z, nn_ac_m6ok
    ld (hl), a
    defb 0xed, 0x92, 0x56           ; NEXTREG 0x56, W_taken_page
nn_ac_m6ok:
    ld a, d
    xor 0x10                        ; taken is opposite color of mover
    or 0xc0
    ld d, a                         ; DE = W_taken_w in MMU6 (0xC000..0xDFFF)
    pop hl                          ; HL = W_from_w
    ld bc, (nn_tmp_src)             ; BC = src_w
    call nn_store_cap_64            ; writes dst_w; BC -> src_b, DE' -> dst_b
    ; Flip W->B in-place (ZERO MMU0 or MMU6 switches!)
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    ld a, d
    xor 0x1e                        ; preserves top 0xC0!
    ld d, a
    ld a, e
    sub 64
    ld e, a
    exx
    ld a, h
    xor 0x1e
    ld h, a
    ld a, l
    sub 64
    ld l, a
    exx
    jp nn_store_cap_64

; In: HL = w_ptr, DE = b_ptr. Out: HL = sum (pre-shift). Preserves IX, IY.
nn_run_w_b:
    push de
    ld bc, (nn_cur_cst)
    bit 7, (ix + S_COLOR)
    jr nz, nn_rwb_black
    ld a, (nn_cur_t0_base)
    call nn_dot_64
    pop hl
    ld a, (nn_cur_t1_base)
    call nn_dot_64
    ld h, b
    ld l, c
    ret
nn_rwb_black:
    ld a, (nn_cur_t1_base)
    call nn_dot_64
    pop hl
    ld a, (nn_cur_t0_base)
    call nn_dot_64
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

; White-view MMU0 mapping: A = piece code, C = mailbox sq -> HL = W64 in MMU0.
; Destroys A, B, HL. Preserves C, DE, IX, IY.
nn_map_w64_w:
    ld h, piece_page >> 8
    ld l, a
    ld a, (hl)
    inc h                           ; piece_half == piece_page + 256
    ld b, (hl)                      ; 0x00 (W) or 0x10 (B)
    ld hl, nn_cur_mmu0
    cp (hl)
    jr z, nn_mww_same
    ld (hl), a
    defb 0xed, 0x92, 0x50           ; NEXTREG 0x50, A
nn_mww_same:
    ld h, sq_hi >> 8
    ld l, c
    ld a, (hl)                      ; s >> 2 (0x00..0x0F)
    or b                            ; 0x00..0x0F (W) or 0x10..0x1F (B)
    inc h                           ; sq_lo == sq_hi + 256
    ld l, (hl)                      ; (s & 3) << 6
    ld h, a
    ret

; White-view same-piece dest address: A = mb_to, H = H_from (bit4 = half) -> DE = W_to64.
; Preserves BC, HL, IX, IY.
nn_sq_de_w:
    ld d, sq_hi >> 8
    ld e, a
    ld a, (de)
    inc d                           ; sq_lo
    ld e, (de)
    ld d, a
    ld a, h
    and 0x10
    or d
    ld d, a
    ret

; ---------------------------------------------------------------------------
; 64-unit wrappers calling shared 0-wait BRAM Page 14 (0x2000..0x3FFF) loops
; ---------------------------------------------------------------------------
NN_P14_LEAF_CAP_16      EQU 0x212d
NN_P14_STORE_EVAL_16    EQU 0x222e
NN_P14_STORED_16        EQU 0x2b1e
NN_P14_LEAF_16          EQU 0x3140
NN_P14_STORE_CAP_16     EQU 0x3211
NN_P14_STORE_8          EQU 0x3400

nn_dot_64:
    defb 0xed, 0x92, 0x56
    inc a
    defb 0xed, 0x92, 0x57
    ld d, 0xbf
    call NN_P14_STORED_16
    call NN_P14_STORED_16
    call NN_P14_STORED_16
    jp NN_P14_STORED_16

nn_leaf_64_run:
    defb 0xed, 0x92, 0x56
    inc a
    defb 0xed, 0x92, 0x57
    exx
    ld d, 0xbf
    exx
    call NN_P14_LEAF_16
    call NN_P14_LEAF_16
    call NN_P14_LEAF_16
    jp NN_P14_LEAF_16

nn_store_eval_64_run:
    defb 0xed, 0x92, 0x56
    inc a
    defb 0xed, 0x92, 0x57
    exx
    ld d, 0xbf
    exx
    call NN_P14_STORE_EVAL_16
    call NN_P14_STORE_EVAL_16
    call NN_P14_STORE_EVAL_16
    jp NN_P14_STORE_EVAL_16

nn_leaf_cap_64_run:
    defb 0xed, 0x92, 0x56
    inc a
    push af
    exx
    ld d, 0xbf
    exx
    call NN_P14_LEAF_CAP_16
    call NN_P14_LEAF_CAP_16
    pop af
    defb 0xed, 0x92, 0x56
    exx
    ld d, 0xbf
    exx
    call NN_P14_LEAF_CAP_16
    jp NN_P14_LEAF_CAP_16

nn_store_64:
    call nn_store_16
    call nn_store_16
    call nn_store_16
nn_store_16:
    call NN_P14_STORE_8
    jp NN_P14_STORE_8

nn_store_cap_64:
    call NN_P14_STORE_CAP_16
    call NN_P14_STORE_CAP_16
    call NN_P14_STORE_CAP_16
    jp NN_P14_STORE_CAP_16

; ---------------------------------------------------------------------------
; 256-aligned tables + scratch + acc_buf[0..15] (2048 B)
; ---------------------------------------------------------------------------
INCLUDE "nn64_aligned.inc"

    align 256
ASSERT ($ & 255) == 0
scratch:        defs 256            ; +0x00..0x3F White, +0x40..0x7F Black

ASSERT ($ & 255) == 0
acc_buf:        defs NN_MAX_PLY * 128

nn32_end:
ASSERT (nn32_end - nn_org) <= 8192
