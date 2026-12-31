; ZX Spectrum Next width-agnostic NNUE bridge in HIGH (MMU5 page 91 >= 0xA000,
; never unmapped inside nn32_kernel.asm / nn32_cold.asm).
; Supports:
;   - Multi-phase NQV3 switching (P105 returns net TT/cache salt in C and own_mode in B)
;   - TT M3 isolation (patches cx_tt_net+1 in FAST_SEARCH with per-net salt)
;   - 8K x 8B Eval Cache (49+ bit key) in runtime-only pages 24..31 (P_NN32_CACHE, toggleable via nn_cache_on)
;   - OWN=2 (1.0*own), OWN=1 (0.5*own), OWN=0 (0.0*own pure NNUE) with 0 B in FAST_SEARCH/EVAL
;   - Runtime-patchable single-byte margin nn_margin_val (0 = INF / 100% leaf eval, 1..255 = margin)
;   - Proportional phase clock (nn_apply_pclk / nn_eff_frames) for timed mode (cpu_max == 7) only

NN_D_VALID      EQU 0x6E00          ; 20 bytes: bit0=D valid, bit1=lazy S_ZK valid
NN_D_VAL        EQU 0x6E20          ; 40 bytes: signed 16-bit effective NN delta per ply
NN_ZK2_LO       EQU 0x6E80          ; 20 bytes: secondary root-pure Zobrist LO per ply (0x80..0x93)
NN_ZK2_HI       EQU 0x6EC0          ; 20 bytes: secondary root-pure Zobrist HI per ply (0xC0..0xD3)
NN_IRQ_FLAG     EQU 0x6EFE          ; 1 byte: deferred IM2 flag shared by P104 and P105
NN_STACK_OK     EQU 0x6EFF          ; 1 byte: valid ancestor watermark in acc_buf[0..ok]
NN_CACHE_PAGE   EQU 24              ; 8 runtime-only pages (24..31 = 64 KiB = 8,192 x 8 B, 0 B NEX)

ASSERT cx_streak + 1 <= NN_D_VALID
ASSERT NN_D_VAL + 40 <= NN_ZK2_LO
ASSERT NN_ZK2_LO + 20 <= NN_ZK2_HI
ASSERT NN_ZK2_HI + 20 <= NN_IRQ_FLAG
ASSERT NN_STACK_OK < EVAL

nn_bridge_start:
ASSERT nn_bridge_start >= 0xA000

; Runtime configuration knobs (patchable by harness/host without reassembly):
IF P_NN32_CACHE
nn_cache_on:    defb 1              ; 1 = 8K x 8B Eval Cache (52+ bit key) active, 0 = bypassed
ENDIF
nn_own_mode:    defb 2              ; 2 = 1.0*own, 1 = 0.5*own, 0 = 0.0*own (updated by nn_call_init)
nn_margin_val:  defb P_NN32_MARGIN  ; 0 = INF (eval 100% of leaves); 1..255 = margin (nn_fase writes the one of the root phase)
nn_tt_pure:     defb 1              ; 1 = root-pure 48-bit TT/Cache8K under OWN=0; 0 = per-root epoch isolation
nn_zk2_pure_now: defb 0             ; 1 iff active root is >=8p && OWN=0 && nn_tt_pure!=0
nn_zk2_epoch:   defw 0              ; monotonic 16-bit root epoch when nn_zk2_pure_now == 0
nn_fast_1leg:   defb 1              ; 0=OFF, k(1..6)=stop root immediately if S_LEGAL==1 and depth>=k (timed only)
nn_fix17:       defb 1              ; 0=legacy +-17 band, 1=exact Chebyshev<=1 in ct_guarded
nn_pclk_on:     defb 1              ; 1 = proportional phase clock active when cpu_max == 7; 0 = flat cpu_frames
; 7-bucket phase clock scale S (eff = max(1, (cpu_frames * S) >> 7)); at 484f -> [722,684,707,741,559,506,374]:
; [0]=8..16+Q, [1]=8..16-Q, [2]=17..24+Q, [3]=17..24-Q, [4]=25..28, [5]=29..32, [6]=<=7
nn_pclk_scale:  defb 191, 181, 187, 196, 148, 134, 99
nn_eff_frames:  defw P_FRAMES       ; runtime effective frames for cx_clock (caller's cpu_frames at 0x2006 untouched)

; Compute root acc_buf[0] in page 105 (with page 104 mapped at MMU7 0xE000), switch
; active phase net if needed, update TT/cache salt, own_mode, nn_zk2_pure_now,
; and service any deferred THINK tick. Preserves IX, IY.
nn_call_init:
    defb 0xed, 0x91, 0x54, 105      ; NEXTREG 0x54, 105 (cold kernel)
    defb 0xed, 0x91, 0x57, 104      ; NEXTREG 0x57, 104 (hot state/acc_buf at 0xE000)
    call 0x8020                     ; nn_p105_init_vec -> A=irq, C=salt, B=(net<<2)|own, DI!
    defb 0xed, 0x91, 0x57, 1        ; flush P104 and restore MMU7 = 1 under DI
    defb 0xed, 0x91, 0x54, 90       ; restore MMU4 = 90 under DI before EI / defer
    ld e, a                         ; save irq_flag in E
    ld a, c
    ld (cx_tt_net + 1), a           ; TT M3 salt (full 8-bit)
IF P_NN32_CACHE
    and 0xfe                        ; clear bit 0 for stm_bit; all 6 net salts distinct & != 0xFF
    ld (nn_cache_salt + 1), a       ; 8K Eval Cache net tag (0-wipe across net switches)
ENDIF
    ld a, b
    and 3
    ld (nn_own_mode), a             ; OWN=0/1/2 mode from NQV3 header
    ; Pure 48-bit cross-move TT/Cache8K active iff >=8p (always true here), OWN=0, and nn_tt_pure != 0.
    or a
    jr nz, nn_ci_impure
    ld a, (nn_tt_pure)
    or a
    jr z, nn_ci_impure
    ld a, 1
    jr nn_ci_pstore
nn_ci_impure:
    xor a
nn_ci_pstore:
    ld (nn_zk2_pure_now), a
    ld a, e                         ; restore irq_flag
nn_exit_irq:
    or a
    jr z, nn_ei_ret
    ld a, (0x2121)
    cp 0xc3                         ; jp 0x8000 installed by next_think?
    jr nz, nn_ei_ret
    jp 0x801F                       ; think_nn_defer (cannot INCLUDE think_layout.inc here)
nn_ei_ret:
    ei
    ret

; Service deferred THINK tick from nn_run_kernel (called ONLY when A != 0, DI active).
nn_do_defer:
    ld a, (0x2121)
    cp 0xc3
    jr nz, nn_ei_ret
    jp 0x801F                       ; returns to caller with HL preserved and EI active

; Invoke P104 hot kernel (+ P105 cold fallback on CF=1) -> HL = signed D, MMU4=90, EI active.
; Preserves IX, IY.
nn_run_kernel:
    defb 0xed, 0x91, 0x54, 104      ; NEXTREG 0x54, 104
    call 0x8023                     ; nn_eval_vec -> CF=0: HL=D, A=irq, DI! CF=1: need P105
    jr nc, nn_got_d
    ; Cold fallback (~2% of evals): EI is still active, MMU6/7 untouched.
    defb 0xed, 0x91, 0x54, 105      ; NEXTREG 0x54, 105 (flushes P104 first)
    defb 0xed, 0x91, 0x57, 104      ; NEXTREG 0x57, 104 (maps P104 at 0xE000)
    call 0x8023                     ; nn_p105_gen_vec -> fills acc_buf/scratch & wptr/bptr
    defb 0xed, 0x91, 0x57, 1        ; flush P104 and restore MMU7 = 1
    defb 0xed, 0x91, 0x54, 104      ; NEXTREG 0x54, 104
    call 0x8026                     ; nn_gp_run_vec -> HL=D, A=irq, DI, CF=0!
nn_got_d:
    defb 0xed, 0x91, 0x54, 90       ; restore MMU4 = 90 under DI before EI / defer
    or a
    call nz, nn_do_defer            ; rare (~0.1%): preserves HL, returns with EI
    ei
    ret

IF P_NN32_CACHE
; Populate S_ZK for frame IX (and any missing QS ancestors) using cz_child.
; Entry: IX = frame[ply], ply >= 2, S_LEFT <= 0, S_FLAGS != 1. Preserves IX, IY.
nn_ensure_zk:
    push ix
    ld c, 0
nn_ez_back:
    ld de, -FRAME
    add ix, de
    inc c
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_ez_fwd                 ; null-move child always has valid S_ZK
    ld a, (ix + S_PLY)
    cp 2
    jr c, nn_ez_fwd                 ; ply 0 or 1 always has valid S_ZK
    ld a, (ix + S_LEFT)
    dec a
    cp 127
    jr c, nn_ez_fwd                 ; interior node (S_LEFT >= 1) always has valid S_ZK
    ld h, NN_D_VALID >> 8
    ld l, (ix + S_PLY)
    bit 1, (hl)
    jr z, nn_ez_back
nn_ez_fwd:
    push bc
    call cz_child                   ; writes frame[k+1].S_ZK; preserves IX, IY
    pop bc
    ld de, FRAME
    add ix, de
    ld h, NN_D_VALID >> 8
    ld l, (ix + S_PLY)
    set 1, (hl)                     ; mark frame[k+1].S_ZK valid
    dec c
    jr nz, nn_ez_fwd
    pop ix
    ret
ENDIF

; Drop-in replacement for cn_static on >=8-piece Next positions.
; Out: HL = offset-binary static + NN score (clamped to +-9000), CF = 0.
; Preserves IX, IY.
nn_static:
    ld l, (ix + S_VALUE)
    ld h, (ix + S_VALUE + 1)
    ld de, 4
    add hl, de                      ; HL = v = S_VALUE + 4
    ld a, (nn_margin_val)           ; 0 = INF (eval 100% of leaves); 1..255 = margin
    or a
    jr z, nn_do_eval
    ld c, a                         ; C = margin (1..255)
    ld e, (ix + S_HI)
    ld d, (ix + S_HI + 1)
    or a
    sbc hl, de                      ; HL = v - hi, CF = 1 iff v < hi
    jr c, nn_chk_lo
    ld a, h
    or a
    jr nz, nn_skip_add              ; v - hi >= 256 >= margin -> skip
    ld a, l
    cp c                            ; CF = 0 iff v - hi >= margin
    jr nc, nn_skip_add
    add hl, de                      ; restore HL = v (v >= hi >= lo -> lo - v <= 0 < margin)
    jr nn_do_eval
nn_chk_lo:
    add hl, de                      ; restore HL = v
    ld e, (ix + S_LO)
    ld d, (ix + S_LO + 1)
    ex de, hl                       ; HL = lo, DE = v
    or a
    sbc hl, de                      ; HL = lo - v, CF = 1 iff lo < v
    jr c, nn_do_eval_de             ; v > lo -> lo - v < 0 < margin -> eval
    ld a, h
    or a
    jr nz, nn_skip_de               ; lo - v >= 256 >= margin -> skip
    ld a, l
    cp c                            ; CF = 0 iff lo - v >= margin
    jr c, nn_do_eval_de
nn_skip_de:
    ex de, hl                       ; HL = v
    or a                            ; CF = 0
    ret
nn_skip_add:
    add hl, de                      ; restore HL = v
    or a                            ; CF = 0
    ret
nn_do_eval_de:
    ex de, hl                       ; HL = v

nn_do_eval:
    push hl                         ; stack: [v]
IF P_NN32_CACHE
    ld a, (nn_cache_on)
    or a
    jp z, nn_eval_uncached
    ; Ensure S_ZK is valid for IX (already valid if S_LEFT >= 1 or S_PLY <= 1 or S_FLAGS == 1 or bit1 set)
    ld a, (ix + S_LEFT)
    dec a
    cp 127
    jr c, nn_zk_ready
    ld a, (ix + S_PLY)
    cp 2
    jr c, nn_zk_ready
    ld a, (ix + S_FLAGS)
    dec a
    jr z, nn_zk_ready
    ld h, NN_D_VALID >> 8
    ld l, (ix + S_PLY)
    bit 1, (hl)
    call z, nn_ensure_zk
nn_zk_ready:
    ; 8K x 8B Eval Cache in runtime pages 24..31 (49-bit uniform key, 0xFF empty sentinel):
    ;   page = 24 + ((S_ZK+1 >> 2) & 7)              [3 bits -> pages 24..31]
    ;   slot = (((S_ZK+1 & 3) << 8) | S_ZK) * 8      [10 bits -> 0x0000..0x1FF8, 8B aligned]
    ;   entry: [+0]=S_ZK+2, [+1]=S_ZK+3, [+2]=S_ZK+1, [+3]=NN_ZK2_LO[ply], [+4]=NN_ZK2_HI[ply],
    ;          [+5]=meta=(salt&0xFE)|stm, [+6]=D_lo, [+7]=D_hi
    ld a, (ix + S_ZK + 1)
    ld h, a
    rrca
    rrca
    and 7
    add a, NN_CACHE_PAGE
    defb 0xed, 0x92, 0x50           ; NEXTREG 0x50, cache_page (24..31)
    ld c, a                         ; C = cache_page
    ld a, h
    and 3
    ld h, a
    ld l, (ix + S_ZK)
    add hl, hl
    add hl, hl
    add hl, hl                      ; HL = 8-byte aligned slot in 0x0000..0x1FF8
    ld a, (ix + S_ZK + 2)
    cp (hl)                         ; [+0] S_ZK+2 (rejects 99.6% of misses on byte 0!)
    jr nz, nn_cache_miss
    inc l
    ld a, (ix + S_ZK + 3)
    cp (hl)                         ; [+1] S_ZK+3
    jr nz, nn_cache_miss
    inc l
    ld a, (ix + S_ZK + 1)
    cp (hl)                         ; [+2] S_ZK+1 (completes all 32 bits of S_ZK!)
    jr nz, nn_cache_miss
    inc l
    ld d, NN_ZK2_LO >> 8
    ld a, (ix + S_PLY)
    or 0x80
    ld e, a
    ld a, (de)
    cp (hl)                         ; [+3] NN_ZK2_LO[ply] (root-pure 48-bit guard)
    jr nz, nn_cache_miss
    inc l
    set 6, e
    ld a, (de)
    cp (hl)                         ; [+4] NN_ZK2_HI[ply] (root-pure 48-bit guard)
    jr nz, nn_cache_miss
    inc l
    ld a, (ix + S_COLOR)
    rlca
    and 1
nn_cache_salt:
    or 0                            ; patched by nn_call_init with (salt & 0xFE)
    cp (hl)                         ; [+5] meta (net + stm; also rejects 0xFF empty sentinel!)
    jr nz, nn_cache_miss
    inc l
    ld e, (hl)                      ; [+6] D_lo
    inc l
    ld h, (hl)                      ; [+7] D_hi
    ld l, e                         ; CACHE HIT! HL = signed D
    jr nn_have_d
nn_cache_miss:
    ld a, l
    and 0xf8
    ld l, a                         ; rewind HL to 8-byte aligned slot base (+0)
    push bc                         ; C = cache_page
    push hl                         ; HL = slot base
    call nn_run_kernel              ; HL = signed D
    pop de                          ; DE = slot base
    pop bc                          ; C = cache_page
    ld a, c
    defb 0xed, 0x92, 0x50           ; NEXTREG 0x50, cache_page
    ex de, hl                       ; HL = slot base (+0), DE = signed D
    ; Invalidate [+5] meta first and commit it last so a mid-store THINK cancel never leaves a torn hit.
    ld a, l
    or 5
    ld l, a
    ld (hl), 0xff                   ; [+5] empty sentinel before overwriting key/payload
    and 0xf8
    ld l, a                         ; rewind HL to slot base (+0)
    ld a, (ix + S_ZK + 2)
    ld (hl), a                      ; [+0] S_ZK+2
    inc l
    ld a, (ix + S_ZK + 3)
    ld (hl), a                      ; [+1] S_ZK+3
    inc l
    ld a, (ix + S_ZK + 1)
    ld (hl), a                      ; [+2] S_ZK+1
    inc l
    ld b, NN_ZK2_LO >> 8
    ld a, (ix + S_PLY)
    or 0x80
    ld c, a
    ld a, (bc)
    ld (hl), a                      ; [+3] NN_ZK2_LO[ply]
    inc l
    set 6, c
    ld a, (bc)
    ld (hl), a                      ; [+4] NN_ZK2_HI[ply]
    inc l                           ; +5 (skip meta until D_lo/D_hi are written)
    inc l                           ; +6
    ld (hl), e                      ; [+6] D_lo
    inc l                           ; +7
    ld (hl), d                      ; [+7] D_hi
    dec l
    dec l                           ; +5
    ld a, (ix + S_COLOR)
    rlca
    and 1
    ld c, a
    ld a, (nn_cache_salt + 1)
    or c
    ld (hl), a                      ; [+5] commit meta = (salt & 0xFE) | stm LAST
    ex de, hl                       ; HL = signed D
    jr nn_have_d
nn_eval_uncached:
ENDIF
    call nn_run_kernel              ; HL = signed D

nn_have_d:
    ex de, hl                       ; DE = signed D
    ld a, (nn_own_mode)
    cp 2
    jr nz, nn_own_scaled
    ; Mode 2 (1.0 * own): store D directly and add to v = S_VALUE + 4
    ld c, (ix + S_PLY)
    ld h, NN_D_VALID >> 8
    ld l, c
    set 0, (hl)                     ; preserve bit 1 (S_ZK valid)!
    ld a, c
    add a, a
    add a, NN_D_VAL & 255
    ld l, a
    ld (hl), e
    inc l
    ld (hl), d
    pop hl                          ; HL = v
    add hl, de                      ; HL = v + D
    ld a, h
    sub 0x5d
    cp 0x46                         ; CF = 1 iff H in 0x5D..0xA2 (strictly inside +-9000)
    jr nc, nn_cl_slow
    or a                            ; CF = 0
    ret

nn_own_scaled:
    ; Mode 1 (0.5 * own) or Mode 0 (0.0 * own pure NNUE). DE = signed D, stack top = v.
    pop bc                          ; discard v
    or a
    jr z, nn_os_zero
    ; Mode 1 (0.5 * own): half = (S_VALUE >> 1) + 0x4000, base_ob = half + 4
    ld l, (ix + S_VALUE)
    ld h, (ix + S_VALUE + 1)
    srl h
    rr l
    ld a, h
    add a, 0x40
    ld h, a                         ; HL = half
    push hl
    add hl, de                      ; HL = half + D
    ld c, (ix + S_VALUE)
    ld b, (ix + S_VALUE + 1)
    or a
    sbc hl, bc                      ; HL = D_eff = half + D - S_VALUE
    call nn_store_d_hl              ; preserves DE
    pop hl                          ; HL = half
    ld bc, 4
    add hl, bc                      ; HL = base_ob = half + 4
    jr nn_os_finish
nn_os_zero:
    ; Mode 0 (0.0 * own pure NNUE): base_ob = 0x8000 (W) or 0x7FFF (B)
    ld hl, 0x8000
    bit 7, (ix + S_COLOR)
    jr z, nn_os_zbase
    dec hl
nn_os_zbase:
    push hl
    add hl, de                      ; HL = base_ob + D
    ld c, (ix + S_VALUE)
    ld b, (ix + S_VALUE + 1)
    or a
    sbc hl, bc                      ; HL = D_eff = base_ob + D - S_VALUE
    call nn_store_d_hl              ; preserves DE
    pop hl                          ; HL = base_ob
nn_os_finish:
    add hl, de                      ; HL = base_ob + D (DE still = signed D)
    ld a, h
    sub 0x5d
    cp 0x46
    jr nc, nn_cl_slow
    or a
    ret

; Store HL into NN_D_VAL[S_PLY] and set bit 0 of NN_D_VALID[S_PLY]. Preserves DE, IX, IY.
nn_store_d_hl:
    push de
    ex de, hl                       ; DE = D_eff
    ld c, (ix + S_PLY)
    ld h, NN_D_VALID >> 8
    ld l, c
    set 0, (hl)
    ld a, c
    add a, a
    add a, NN_D_VAL & 255
    ld l, a
    ld (hl), e
    inc l
    ld (hl), d
    pop de
    ret

nn_cl_slow:
    or a
    sbc hl, de                      ; restore HL = base_ob for exact +-9000 clamp
    ld a, h
    xor 0x80
    ld h, a                         ; signed base_ob - 0x8000
    bit 7, (ix + S_COLOR)
    jr z, nn_cl_add
    inc hl                          ; Black bias 0x7FFF -> +1
nn_cl_add:
    add hl, de                      ; HL = signed score = base + D
    bit 7, h
    jr nz, nn_cl_neg
    ld d, h
    ld e, l
    ld hl, 9000
    or a
    sbc hl, de                      ; CF = 1 iff DE > 9000
    jr nc, nn_cl_ok_de
    ld de, 9000
nn_cl_ok_de:
    ex de, hl
    jr nn_cl_unbias
nn_cl_neg:
    push hl
    ld de, 9000
    add hl, de                      ; CF = 1 iff HL >= -9000
    pop hl
    jr c, nn_cl_unbias
    ld hl, 0xdcd8                   ; -9000
nn_cl_unbias:
    bit 7, (ix + S_COLOR)
    jr z, nn_cl_w
    dec hl
nn_cl_w:
    ld a, h
    xor 0x80
    ld h, a
    or a
    ret

; Add signed NN_D_VAL[S_PLY] to HL if bit 0 of NN_D_VALID[S_PLY] != 0.
; Preserves A (required by ct_delta!), BC, IX, IY.
nn_add_hl_d:
    push bc
    ld b, a
    ld a, (ix + S_PLY)
    ld d, NN_D_VALID >> 8
    ld e, a
    ld a, (de)
    bit 0, a
    jr z, nn_ahl_done
    ld a, e
    add a, a
    add a, NN_D_VAL & 255
    ld e, a
    ld a, (de)
    inc e
    ex de, hl
    ld h, (hl)
    ld l, a
    add hl, de
nn_ahl_done:
    ld a, b
    pop bc
    ret

; Add signed NN_D_VAL[S_PLY] to DE if bit 0 of NN_D_VALID[S_PLY] != 0.
; Preserves HL, BC, IX, IY; guarantees CF = 0 (required by cx_futdiff).
nn_add_de_d:
    push hl
    push bc
    ld l, (ix + S_PLY)
    ld h, NN_D_VALID >> 8
    ld a, (hl)
    bit 0, a
    jr z, nn_aded_done
    ld a, l
    add a, a
    add a, NN_D_VAL & 255
    ld l, a
    ld c, (hl)
    inc l
    ld h, (hl)
    ld l, c
    add hl, de
    ex de, hl
nn_aded_done:
    pop bc
    pop hl
    or a
    ret

; Compute gap = (ix+S_LO) - (ix+S_VALUE) - D (when valid).
; Out: CF = 1 if gap < 0; else CF = 0, C = gap & 255, Z = (gap <= 255).
; Preserves HL, DE, B, IX, IY.
nn_cg_floor_sub:
    push hl
    push de
    ld l, (ix + S_VALUE)
    ld h, (ix + S_VALUE + 1)
    call nn_add_hl_d                ; preserves BC!
    ex de, hl
    ld l, (ix + S_LO)
    ld h, (ix + S_LO + 1)
    or a
    sbc hl, de
    jr c, nn_cg_neg
    ld c, l
    ld a, h
    or a
    pop de
    pop hl
    ret
nn_cg_neg:
    scf
    pop de
    pop hl
    ret

; Proportional phase clock for timed mode (cpu_max == 7, cpu_mode == 0, nn_pclk_on != 0).
; Sets nn_eff_frames = max(1, (cpu_frames * nn_pclk_scale[row]) >> 7) and re-arms
; cpu_until = CLOCK + 2 * nn_eff_frames atomically. Never mutates cpu_frames (0x2006).
; Pure standard Z80 (no ED 30 in HIGH -> Z80Engine and NativeEngine are 100% 0-diff).
; Preserves IX, IY.
nn_apply_pclk:
    ld de, (cpu_frames)
    ld (nn_eff_frames), de          ; default: exact cpu_frames (fixed depth 1..6, THINK 9/0x87, perft, pclk_on=0)
    ld a, (nn_pclk_on)
    or a
    ret z
    ld a, (cpu_mode)
    or a
    ret nz
    ld a, (cpu_max)
    cp 7
    ret nz                          ; never scale fixed-depth (1..6), THINK ponder (9), or THINK hit (0x87)
    ld a, d
    cp 0x20
    ret nc                          ; never scale unlimited THINK ponder (0x3FFF): 2*eff would wrap signed 16-bit cpu_until
    ; 7-bucket phase row matching phase_row_for():
    ;   0: 8..16+Q, 1: 8..16-Q, 2: 17..24+Q, 3: 17..24-Q, 4: 25..28, 5: 29..32, 6: <=7
    ld hl, (cpu_pieces)
    ld a, l
    add a, h                        ; A = total alive pieces (2..32)
    cp 8
    jr nc, npc_ge8
    ld a, 6
    jr npc_have_row
npc_ge8:
    cp 25
    jr c, npc_mid
    cp 29
    ld a, 4
    jr c, npc_have_row
    inc a                           ; 5 (29..32)
    jr npc_have_row
npc_mid:
    ; 8..24 pieces: C = 0 if <=16 else 2; scan BH[0..31] for any Queen ((sq) & 7 == 5).
    cp 17
    ld c, 0
    jr c, npc_qscan
    ld c, 2
npc_qscan:
    ld b, 32
    ld hl, BH * 256
npc_qloop:
    ld a, (hl)
    cp 0x7f
    jr z, npc_qnext
    push hl
    ld l, a
    ld a, (hl)
    pop hl
    and 7
    cp 5
    jr z, npc_hasq
npc_qnext:
    inc l
    djnz npc_qloop
    inc c                           ; no Queen -> odd bucket (1 or 3)
npc_hasq:
    ld a, c                         ; Queen present -> even bucket (0 or 2)
npc_have_row:
    ld hl, nn_pclk_scale
    add a, l
    ld l, a
    jr nc, npc_snc
    inc h
npc_snc:
    ld a, (hl)                      ; A = scale S (0..255)
    ; 16x8 -> 24-bit multiply: C:HL = DE * A (DE = cpu_frames).
    ld hl, 0
    ld c, h
    ld b, 8
npc_mul:
    add hl, hl
    rl c
    add a, a
    jr nc, npc_mnext
    add hl, de
    jr nc, npc_mnext
    inc c
npc_mnext:
    djnz npc_mul
    ; Divide by 128 (>> 7): shift C:HL left 1 bit, take C:H!
    add hl, hl
    rl c
    ld l, h
    ld h, c
    ld a, h
    or l
    jr nz, npc_nonzero
    inc hl                          ; clamp >= 1 frame
npc_nonzero:
    ld (nn_eff_frames), hl
    ex de, hl                       ; DE = nn_eff_frames
    CX_HAL_ARM_LOCK
    CX_HAL_CLOCK_HL
    add hl, de
    add hl, de                      ; hard cap = 2 * nn_eff_frames (cpu_max == 7)
    ld (cpu_until), hl
    CX_HAL_ARM_UNLOCK
    ret

; Constantes de busqueda por fase de la raiz (>=25, 17..24, 8..16, <=7 piezas), escritas en el codigo
; antes de cada busqueda. Ajuste por autojuego: docs/experiments-next.md. Conserva IX, IY.
NN_FASE_N       EQU 12
nn_fase:
    ld hl, (cpu_pieces)
    ld a, l
    add a, h
    ld hl, nn_fase_val
    ld bc, NN_FASE_N
    cp 25
    jr nc, nnf_go
    add hl, bc
    cp 17
    jr nc, nnf_go
    add hl, bc
    cp 8
    jr nc, nnf_go
    add hl, bc
nnf_go:
    ld de, nn_fase_dir
    ld b, NN_FASE_N
nnf_loop:
    push bc
    ld a, (de)
    ld c, a
    inc de
    ld a, (de)
    ld b, a
    inc de
    ld a, (hl)
    inc hl
    ld (bc), a
    pop bc
    djnz nnf_loop
    ret
nn_fase_dir:
    defw cx_stat1+1, cx_stat2+1, cx_futk+1, cx_lmr_from+1, cx_lmr_from_v+1, cx_null_d+1
    defw cx_stat_cap+1, cx_null_mass+1, nn_margin_val, cx_clk_stb+1, cx_clk_unc+1, cx_clk_streak+1
nn_fase_val:    ; STAT1 STAT2 FUT1 LMRFROM LMRFROM-1 NULL STAT_CAP NULLMASS MARGIN STB-1 UNC-1 STREAK
    defb  6, 20, 30,  5,  4,  5,  5,  2, 64, 25, 20,  5
    defb 10, 27, 36,  5,  4,  4,  4,  2, 55, 26, 20,  5
    defb 10, 22, 37,  4,  3,  4,  4,  2, 38, 27, 21,  4
    defb  7, 26, 30,  5,  4,  4,  4,  3, 50, 27, 21,  5

; Segunda reduccion de jugadas tardias (desde ct_hash, ya reducidas una vez). Solo usa A y F.
nn_lmr2:
    inc (ix + S_CUT)
    ld a, P_LMR2M-1
    cp (ix + S_LEGAL)
    ret nc
    ld a, P_LMR2D-1
    cp (ix + S_LEFT)
    ret nc
    dec (ix + FRAME + S_LEFT)       ; ct_retry repone S_LEFT - 1 si falla por arriba
    ret

; Fast-one-legal wrapper before cx_clock (0 B FAST_SEARCH, 0 B shift in next.inc!).
; Entry: A = cpu_max & 0x7F (>= 7), IX = ROOT, BC = root move, D = score drop sign.
; Preserves BC, DE, HL, IX, IY; guarantees CF = 0 and A = cpu_max & 0x7F into cx_clock.
nn_clock:
    cp 7
    jr nz, nclk_go                  ; never cut THINK pondering (cpu_max == 9)
    ld a, (nn_fast_1leg)
    or a
    jr z, nclk_go
    ld a, (ix + S_LEGAL)
    dec a
    jr nz, nclk_go                  ; >1 legal root move
    ld a, (nn_fast_1leg)
    dec a                           ; A = min_depth - 1
    push hl
    ld hl, cpu_depth
    cp (hl)                         ; CF = 1 iff (min_depth - 1) < cpu_depth, i.e. cpu_depth >= min_depth
    pop hl
    jr nc, nclk_go
    xor a                           ; Z = 1 -> stop root search immediately!
    ret
nclk_go:
    ld a, (cpu_max)
    bit 7, a
    jr z, nclk_nohit
    ld hl, (cpu_frames)
    ld (nn_eff_frames), hl          ; THINK hit (0x87): replace stale ponder 0x3FFF with host budget
nclk_nohit:
    and 0x7f                        ; clears CF = 0 (required by cx_clock: sbc hl,bc!)
    jp cx_clock

; Exact Chebyshev <= 1 king-adjacency filter for ct_guarded (0 B shift in make_unmake.inc!).
; Entry (only when d = (their - to + 17) < 35): A = d, L = to_sq.
; Exit: CF = 1 iff skip ct_guarded (adjacent to enemy king, or nn_fix17 == 0). Preserves L, IX, IY.
nn_ct_kadj:
    ld d, a
    ld a, (nn_fix17)
    or a
    jr z, nck_adj
    ld a, d
    and 15
    cp 3                            ; CF = 1 iff (d & 15) in {0, 1, 2} (exact |df| <= 1)
    ret
nck_adj:
    scf
    ret

; Tail of ct_losing (keeps make_unmake.inc 0-byte shift -> next.inc 100% bit-exact!).
; Entry: L = to_sq, D = (ix+FRAME+S_COLOR).
nn_ct_att:
    ld c, l
    call cpu_attacked               ; Z=1 & CF=0 iff destination defended -> prune!
    ret z
    ld l, c
    jp ct_play_reload
