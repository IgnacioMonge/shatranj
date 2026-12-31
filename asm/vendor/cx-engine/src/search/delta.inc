; Stand pat has raised alpha already. A capture must at least
; cover the remaining gap, with headroom for square bonuses.
ct_delta:
    ld a,(ix+S_MCODE)
    and 0xe0
    jr nz,cd_take
    ld a,(hl)
    and 7
    jr z,cd_take
    push hl
    ld l,(ix+S_EVAL)
    ld h,(ix+S_EVAL+1)
IF P_NN32
    call nn_add_hl_d
ENDIF
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    ex de,hl
    ld hl,cd_prices-1
    ld c,a
    ld b,0
    add hl,bc
    ld l,(hl)
    ld h,b
    add hl,de
    pop hl
    ret
cd_take:
    scf
    ret
cd_prices:
    defb P_VP,P_VN,P_VB,P_VR,P_VQ
