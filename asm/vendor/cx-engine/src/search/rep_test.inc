IF P_FUT
; C = destino. NZ si el primer byte de la clave del hijo coincide con alguna anotada.
; Una coincidencia casual solo deja la jugada sin podar. Conserva BC, DE.
cx_reptest:
    ld a,c
cx_repflip:
    xor 0
    ld l,a
cx_reppage:
    ld h,0
cx_reppre:
    ld a,0
    xor (hl)
    ld l,a
    ld h,RMARK / 256
    ld a,(cx_repn)
    and (hl)
    ret
ENDIF
