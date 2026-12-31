    ; Sigue en cx_marks.

; Marca en RMARK el primer byte de cada posicion recordada: bit 0 tras jugada propia, bit 2 con el motor al turno.
cx_marks:
    xor a
    ld hl,RMARK
    ld b,a
cx_mkz:
    ld (hl),a
    inc l
    djnz cx_mkz
IF P_FUT
    ld (cx_repn),a                ; una busqueda cortada por el reloj pudo dejarlo activo
ENDIF
    ld de,cx_ring+6
    ld b,RINGN-1
    ld h,RMARK / 256
cx_marknext:
    ld a,(de)
    ld l,a
    set 0,(hl)
    inc de
    inc de
    inc de
    ld a,(de)
    ld l,a
    set 2,(hl)
    inc de
    inc de
    inc de
    djnz cx_marknext
    ld a,(cpu_keys)
    inc a
    ret nz
    ld a,(cx_pv1+1)
    or a
    ret z
    jp cx_pv1_check
