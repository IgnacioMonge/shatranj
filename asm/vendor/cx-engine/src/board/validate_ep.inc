; L = peon que avanzo dos casillas, C = color que captura. Z si tiene un peon al lado.
cx_ep:
    inc c
    ld h,BH
    dec l
    ld a,(hl)
    cp c
    ret z
    inc l
    inc l
    ld a,(hl)
    cp c
    ret

IF P_FUT
; La jugada a C tiene geometria de jaque y HL apunta a su vector. NZ si da jaque: peon o caballo,
; o pieza de linea sin nada entre el rey y el destino. Conserva BC, DE.
cx_clear:
    ld a,(cpu_kind)
    cp 3
    ret c
    push bc
    push de
    ld b,(hl)
    ld a,c
    ld d,a
    ld hl,cg_their+1
    ld c,(hl)
    sub c
    ld e,a
    call ck_ray                   ; L = primera casilla ocupada desde el rey
    ld a,d
    cp l
    bit 7,e
    jr z,cx_clearup
    ccf
cx_clearup:
    pop de
    pop bc
    sbc a,a
    ret
ENDIF
