IF P_FUT
; Parte fija de la clave del hijo para la pieza de tipo cpu_kind en C, color B.
cx_repman:
    ld a,(cpu_kind)
    dec a
    rrca                          ; bit 7: segundo tipo de la pagina
    ld h,a
    and 3
    add a,ZT / 256
    ld (cx_reppage+1),a
    bit 7,h
    ld h,a
    ld a,b
    jr z,cx_repfirst
    xor 8
cx_repfirst:
    ld (cx_repflip+1),a
    xor c
    ld l,a
    ld a,(ix+S_ZK)
    cpl
    xor (hl)
    ld (cx_reppre+1),a
    ret
ENDIF
