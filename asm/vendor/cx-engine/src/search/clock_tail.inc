IF P_FGEN=0
cx_time_left:
    or a
    sbc hl,de
    bit 7,h
    ret z
    ld a,P_DEEP
    jp cx_capped
ENDIF
