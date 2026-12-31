; ZX Spectrum Next CX+1.0 helper in HIGH (page 90, 0x9000..0x9FFF):
;   - Exact 24 KiB KPK bitbase lookup in banks 46..47 (pages 92..94, read-only).

IFDEF KPK_PAGE
cx_kpk_root:
    ; Restore default search entry instructions before checking root piece count.
    ld hl, 0x6edd                 ; LD L, (IX + S_VALUE)
    ld (cn_static), hl
    ld a, S_VALUE
    ld (cn_static+2), a
    ld a, 0xcd                    ; CALL cn_static
    ld (cpu_prune), a
    ld hl, cn_static
    ld (cpu_prune+1), hl
    ld a, 0x20                    ; JR NZ, cn_staged
    ld (cx_razor_j), a
IF P_NN32
    xor a
    ld (cx_tt_net + 1), a         ; default TT M3 salt = 0 (perft / net 0)
    ld hl, NN_D_VALID
    ld b, 20
cx_nn_clr:
    ld (hl), a
    inc l
    djnz cx_nn_clr
    ld (NN_IRQ_FLAG), a
    ld (NN_STACK_OK), a
    call nn_apply_pclk            ; proportional phase clock (timed mode only; preserves IX, IY)
    call nn_fase                  ; search constants of the root phase
ENDIF
    ld hl, (cpu_pieces)
    ld a, l
    add a, h
    cp 8
IF P_NN32
    jr c, cx_kpk_only
    ld a, (cpu_mode)
    or a
    jp nz, eg_root
    ld a, 0xc3                    ; JP nn_static (cpu_prune also enters cn_static)
    ld (cn_static), a
    ld hl, nn_static
    ld (cn_static+1), hl
    call nn_call_init
    jp eg_root
cx_kpk_only:
    ld a, 0xe5                    ; distinct TT M3 salt for <=7-piece KPK/EG mode
    ld (cx_tt_net + 1), a
    xor a
    ld (nn_zk2_pure_now), a
ELSE
    jp nc, eg_root
ENDIF
    ; Root has <= 7 pieces: activate KPK static hook.
    ld a, 0xc3                    ; JP cx_kpk_static
    ld (cn_static), a
    ld hl, cx_kpk_static
    ld (cn_static+1), hl
    ld hl, (cpu_pieces)
    ld a, l
    add a, h
    cp 3
    jr nz, cx_kpk_sub
    ld a, (cpu_mass)
    or a
    jr z, cx_kpk_pure
cx_kpk_sub:
    ; Non-pure KPK root (4..7 pieces or cpu_mass != 0): also cut at ply >= 1 in cpu_prune.
    ld a, 0xcd                    ; CALL cx_kpk_prune
    ld (cpu_prune), a
    ld hl, cx_kpk_prune
    ld (cpu_prune+1), hl
    jp eg_root
cx_kpk_pure:
    ; Pure 3-piece KPK root: search full depth (no cpu_prune cutoff), restore ct_window,
    ; disable futility/razoring, keep ce_final.
    ld hl, 0x2f7a                 ; LD A, D / CPL
    ld (ct_window), hl
    ld a, 0xdd
    ld (ct_window+2), a
    xor a
    ld (cx_futtop+1), a
    ld a, 0x18                    ; JR cn_staged
    ld (cx_razor_j), a
    ld de, 0x8000
    ret

cx_kpk_static:
    call cx_kpk_eval
    ret z                         ; HL = exact KPK score, CF = 0
    ld l, (ix+S_VALUE)
    jp cn_static_hi

cx_kpk_prune:
    call cx_kpk_eval
    jr z, cx_kpk_cut
    ld l, (ix+S_VALUE)
    jp cn_static_hi
cx_kpk_cut:
    pop de                        ; discard return address into cpu_prune
    scf                           ; cn_inner returns HL immediately
    ret

; Output: Z=1, CF=0, HL=offset-binary score if legal 3-piece KPK; NZ otherwise.
; Preserves IX and IY.
cx_kpk_eval:
    ld de, 0                      ; D = pawn mb square (0 = none), E = pawn color (0 / 0x80)
    ld hl, (cpu_pieces)           ; L = white count, H = black count
    ld c, 0
    ld b, l
    call cx_kpk_scan
    ret nz
    ld c, 16
    ld b, h
    call cx_kpk_scan
    ret nz
    ld a, d
    or a
    jp z, cx_kpk_no               ; K vs K (no pawn)
    ; stm = 0 iff strong side is side-to-move.
    ld a, (ix+S_COLOR)
    xor e
    ld h, 0
    jr z, cx_kpk_stm0
    ld h, 0x10
    ld b, (ix+S_THEIR)
    ld c, (ix+S_KING)
    jr cx_kpk_kings
cx_kpk_stm0:
    ld b, (ix+S_KING)
    ld c, (ix+S_THEIR)
cx_kpk_kings:
    ld (cx_kpk_stm+1), a
    ld a, h
    ld (cx_kpk_qhi+1), a
    ld h, 0x70
    bit 7, e
    jr z, cx_kpk_wf
    ld h, 0
cx_kpk_wf:
    ld a, d
    sub 0x44
    xor h
    bit 2, a                      ; pawn file >= 4 -> mirror files
    jr z, cx_kpk_nomir
    set 0, h
    set 1, h
    set 2, h
    xor 7
cx_kpk_nomir:
    call cx_kpk_sq64
    ld d, a                       ; D = p1 (0..63)
    rrca
    rrca
    rrca
    and 7
    dec a
    cp 6
    jp nc, cx_kpk_no
    inc a
    ld e, a                       ; E = pr (1..6)
    ld a, d
    and 7
    ld (cx_kpk_pf+1), a
    ld a, b
    sub 0x44
    xor h
    call cx_kpk_sq64
    ld b, a                       ; B = k1 (0..63)
    ld a, c
    sub 0x44
    xor h
    call cx_kpk_sq64
    ld c, a                       ; C = k2 (0..63)
    ; R = pf * 6 + (pr - 1) in 0..23.
cx_kpk_pf:
    ld a, 0
    add a, a
    ld l, a
    add a, a
    add a, l
    add a, e
    dec a
    ld l, a
    and 7
    ld (cx_kpk_bit+1), a
    ld a, l
    rrca
    rrca
    rrca
    and 3
    ld (cx_kpk_rbyte+1), a
    ; Q = (stm << 12) | (k1 << 6) | k2; byte_off = Q * 3 + (R >> 3).
    push de                       ; D = p1, E = pr
    push bc                       ; B = k1, C = k2
    ld a, b
    rrca
    rrca
    and 15
cx_kpk_qhi:
    or 0
    ld h, a
    ld a, b
    rrca
    rrca
    and 0xc0
    or c
    ld l, a
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
cx_kpk_rbyte:
    ld e, 0
    ld d, 0
    add hl, de                    ; 0..24575 (0x0000..0x5FFF)
    ld a, h
    rlca
    rlca
    rlca
    and 3
    add a, KPK_PAGE
    defb 0xed, 0x92, 0x50         ; NEXTREG 0x50, 92..94
    ld a, h
    and 0x1f
    ld h, a
    ld l, (hl)
    pop bc                        ; B = k1
    ld a, l
cx_kpk_bit:
    ld l, 0
    ld h, 0
    ld de, cx_kpk_bits
    add hl, de
    and (hl)                      ; A = 0 (draw) or bit (win)
    pop de                        ; D = p1, E = pr
    ld hl, 0x8000
    bit 7, (ix+S_COLOR)
    jr z, cx_kpk_col
    dec hl
cx_kpk_col:
    or a
    ret z                         ; draw: Z = 1, CF = 0, HL = 0x8000/0x7FFF
    ; Win: S = 72 + 10*pr + (7 - cheb(k1, p1 + 8)) = 79 - cheb + 10*pr (82..139).
    push hl
    ld c, e
    inc c                         ; C = pr + 1 (2..7)
    ld a, b
    rrca
    rrca
    rrca
    and 7                         ; A = k1_rank (0..7)
    sub c                         ; CF = 1 iff k1_rank < pr + 1
    jr nc, cx_kpk_dr
    neg
cx_kpk_dr:
    ld c, a
    ld a, b
    and 7
    ld b, a
    ld a, d
    and 7
    sub b
    jr nc, cx_kpk_df
    neg
cx_kpk_df:
    cp c
    jr nc, cx_kpk_max
    ld a, c
cx_kpk_max:
    ld c, a
    ld a, 79
    sub c
    ld c, a
    ld a, e
    add a, a
    ld e, a
    add a, a
    add a, a
    add a, e
    add a, c
    ld e, a
    ld d, 0
    pop hl
cx_kpk_stm:
    ld a, 0
    or a
    jr z, cx_kpk_add
    sbc hl, de                    ; or a cleared CF
    xor a
    ret
cx_kpk_add:
    add hl, de
    xor a
    ret

cx_kpk_no:
    or 1
    ret

cx_kpk_scan:
    ld a, b
    or a
    ret z
    push hl
cx_kpk_sloop:
    ld h, BH
    ld l, c
    ld l, (hl)
    ld a, l
    cp 0x22
    jr z, cx_kpk_snext
    ld a, (hl)
    and 7
    cp 6
    jr z, cx_kpk_snext
    dec a
    jr nz, cx_kpk_sbad
    ld a, d
    or a
    jr nz, cx_kpk_sbad
    ld d, l
    ld a, (hl)
    and 0x80
    ld e, a
cx_kpk_snext:
    inc c
    djnz cx_kpk_sloop
    pop hl
    xor a
    ret
cx_kpk_sbad:
    pop hl
    or 1
    ret

cx_kpk_sq64:
    push de
    ld e, a
    and 0x70
    rrca
    ld d, a
    ld a, e
    and 7
    or d
    pop de
    ret

cx_kpk_bits:
    defb 1, 2, 4, 8, 16, 32, 64, 128
ENDIF
