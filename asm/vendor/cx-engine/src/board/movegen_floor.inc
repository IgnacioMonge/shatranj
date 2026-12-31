cx_mode: defb 0

; Menor prioridad de captura (152 + 16 * victima, o tipo 2..6 si P_FQCAP) que acepta ct_delta con el alfa actual. En B.
cg_floor:
IF P_NN32
    call nn_cg_floor_sub
    ret c
ELSE
    ld a,(ix+S_LO)
    sub (ix+S_EVAL)
    ld c,a
    ld a,(ix+S_LO+1)
    sbc a,(ix+S_EVAL+1)
    ret c
ENDIF
IF P_FQCAP
    ld b,6
    ret nz
cg_fl_q:
    ld a,P_VQ
    cp c
    ret c
    dec b
cg_fl_r:
    ld a,P_VR
    cp c
    ret c
    dec b
cg_fl_b:
    ld a,P_VB
    cp c
    ret c
    dec b
cg_fl_n:
    ld a,P_VN
    cp c
    ret c
    dec b
cg_fl_p:
    ld a,P_VP
    cp c
    ret c
    ld b,0
    ret
ELSE
    ld b,152+6*16
    ret nz
cg_fl_q:
    ld a,P_VQ
    cp c
    ret c
    ld b,152+5*16
cg_fl_r:
    ld a,P_VR
    cp c
    ret c
    ld b,152+4*16
cg_fl_b:
    ld a,P_VB
    cp c
    ret c
    ld b,152+3*16
cg_fl_n:
    ld a,P_VN
    cp c
    ret c
    ld b,152+2*16
cg_fl_p:
    ld a,P_VP
    cp c
    ret c
    ld b,0
    ret
ENDIF
