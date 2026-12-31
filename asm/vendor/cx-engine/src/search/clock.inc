; HL negativo si la nota cae mas de P_DROP frente a la vuelta anterior.
cx_score:
    ld (cpu_score),hl
    sbc hl,de                     ; XOR en cs_commit deja C a cero
cx_clk_drop:
    ld de,P_DROP
    jp po,cx_scok
    ld de,0x8000
cx_scok:
    add hl,de
    ret
; BC identifica la jugada completa (ficha y promocion, destino).
; Tiempo restante hasta el tope de 2 niveles. Si la jugada se mantiene
; P_STREAK vueltas, parar a los 7/16 del nivel. Si cambia o cae la nota, a 11/16.
; Con cpu_max = 9 (THINK antes del acierto), solo registra racha y sigue a cx_capped.
cx_clock:
    ld hl,(cx_previous)
    ld (cx_previous),bc
    sbc hl,bc                     ; CP 7 dio NC
    ld hl,cx_streak
    jr z,cx_repeat_move
    ld (hl),0
cx_repeat_move:
    inc (hl)
    cp 7
    jp nz,cx_capped
    ld a,(hl)
    bit 7,d
IF P_NN32
    ld hl,(nn_eff_frames)
ELSE
    ld hl,(cpu_frames)
ENDIF
    ld d,h
    ld e,l
cx_clk_unc:
    ld b,P_UNC-1
    jr nz,cx_mul
cx_clk_streak:
    cp P_STREAK
    jr c,cx_mul
cx_clk_stb:
    ld b,P_STB-1
cx_mul:
    add hl,de
    djnz cx_mul
    ld b,4
cx_div:
    srl h
    rr l
    djnz cx_div                   ; nivel * P_STB o P_UNC / 16
cx_time:
    CX_HAL_CLOCK_DE
    add hl,de
    ld de,(cpu_until)
IF P_FGEN
cx_time_left:
    or a
    sbc hl,de
    bit 7,h
    ret z
    ld a,P_DEEP
    jp cx_capped
ELSE
    jp cx_time_left
ENDIF
IF P_FGEN
cx_dropped: defb 1
IF P_FUT
cx_drop_sync:
    ld a,(cx_dropped)
    or a
    ret nz
    inc a
    ld (cx_dropped),a
    set 5,(ix+S_STAGE)
    ret
ENDIF
ENDIF
IF P_FNODE
ck_root_chk:
    ld (ix+S_CHECK),0
    jp cpu_attacked
ENDIF
