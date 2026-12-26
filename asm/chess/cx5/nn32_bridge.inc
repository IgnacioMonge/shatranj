; ZX Spectrum Next H=32 NNUE bridge in HIGH (MMU5 page 91 >= 0xA000, never unmapped
; inside nn32.asm). Page 89 (MMU3, always mapped) holds per-ply state between
; cx_streak (0x6DAB) and EVAL (0x7000).

NN_D_VALID  EQU 0x6E00              ; 20 bytes: 1 iff NN_D_VAL[ply] is valid
NN_D_VAL    EQU 0x6E20              ; 40 bytes: signed 16-bit NN correction per ply
NN_STACK_OK EQU 0x6EFF              ; 1 byte: valid ancestor watermark in acc_buf[0..ok]

ASSERT cx_streak + 1 <= NN_D_VALID
ASSERT NN_STACK_OK < EVAL

nn_bridge_start:
ASSERT nn_bridge_start >= 0xA000

; Compute root acc_buf[0] in page 104 and service any deferred THINK tick.
; Preserves IX, IY.
nn_call_init:
    defb 0xed, 0x91, 0x54, 104      ; NEXTREG 0x54, 104
    call 0x8020                     ; nn_init_vec -> A = irq_flag, DI!
    jr nn_exit_bank

; Evaluate NN correction for frame IX in page 104 -> HL = signed D.
; Preserves IX, IY.
nn_call_eval:
    defb 0xed, 0x91, 0x54, 104      ; NEXTREG 0x54, 104
    call 0x8023                     ; nn_eval_vec -> HL = D, A = irq_flag, DI!
nn_exit_bank:
    defb 0xed, 0x91, 0x54, 90       ; restore MMU4 = 90 under DI before EI / defer
    or a
    jr z, nn_ei_ret
    ld a, (0x2121)
    cp 0xc3                         ; jp 0x8000 installed by next_think?
    jr nz, nn_ei_ret
    jp 0x801F                       ; think_nn_defer (cannot INCLUDE think_layout.inc here)
nn_ei_ret:
    ei
    ret

; Drop-in replacement for cn_static on >=8-piece Next positions.
; Out: HL = offset-binary static + NN score (clamped to +-9000), CF = 0.
; Preserves IX, IY.
nn_static:
    ld l, (ix + S_VALUE)
    ld h, (ix + S_VALUE + 1)
    ld de, 4
    add hl, de                      ; HL = v = S_VALUE + 4
    push hl
    ld e, (ix + S_HI)
    ld d, (ix + S_HI + 1)
    or a
    sbc hl, de                      ; HL = v - hi, CF = 1 if v < hi
    jr c, nn_chk_lo
    ld de, P_NN32_MARGIN
    or a
    sbc hl, de                      ; CF = 0 iff v - hi >= P_NN32_MARGIN
    jr nc, nn_skip_pop
nn_chk_lo:
    pop hl
    push hl
    ld e, (ix + S_LO)
    ld d, (ix + S_LO + 1)
    ex de, hl                       ; HL = lo, DE = v
    or a
    sbc hl, de                      ; HL = lo - v, CF = 1 if lo < v
    jr c, nn_do_eval
    ld de, P_NN32_MARGIN
    or a
    sbc hl, de                      ; CF = 0 iff lo - v >= P_NN32_MARGIN
    jr c, nn_do_eval
nn_skip_pop:
    pop hl
    or a
    ret

nn_do_eval:
    call nn_call_eval               ; HL = signed D, IX/IY preserved
    push hl
    ld c, (ix + S_PLY)
    ld h, NN_D_VALID >> 8
    ld l, c
    ld (hl), 1
    ld a, c
    add a, a
    add a, NN_D_VAL & 255
    ld l, a
    pop de                          ; DE = signed D
    ld (hl), e
    inc l
    ld (hl), d
    pop hl                          ; HL = v
    ld a, h
    xor 0x80
    ld h, a                         ; signed v - 0x8000
    bit 7, (ix + S_COLOR)
    jr z, nn_cl_add
    inc hl                          ; Black bias 0x7FFF -> +1
nn_cl_add:
    add hl, de                      ; HL = o = v - bias + D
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

; Add signed NN_D_VAL[S_PLY] to HL if NN_D_VALID[S_PLY] != 0.
; Preserves A (required by ct_delta!), BC, IX, IY.
nn_add_hl_d:
    push bc
    ld b, a
    ld a, (ix + S_PLY)
    ld d, NN_D_VALID >> 8
    ld e, a
    ld a, (de)
    or a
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

; Add signed NN_D_VAL[S_PLY] to DE if NN_D_VALID[S_PLY] != 0.
; Preserves HL, BC, IX, IY; guarantees CF = 0 (required by cx_futdiff).
nn_add_de_d:
    push hl
    push bc
    ld l, (ix + S_PLY)
    ld h, NN_D_VALID >> 8
    ld a, (hl)
    or a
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
