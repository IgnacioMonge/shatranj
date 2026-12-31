
; Clave de posicion de 32 bits: piezas, turno, enroque y captura al paso. Cada pagina de bytes aleatorios sirve a dos
; tipos de pieza: peon y caballo, alfil y torre, dama y rey. El segundo usa la casilla con el bit 3
; cambiado (columnas 12-3 en vez de 4-11) y las negras, con el bit 7 cambiado. La clave de una
; pieza son los cuatro bytes desde su casilla, con vuelta dentro de la pagina.
; A = pieza, L = casilla. Mezcla en E,D,C,B. Destruye A,HL.
cz_piece:
IF P_NNC
    ld h,l
    rlca
    add a,a
    add a,(cz_tab & 255)-4
    ld l,a
    ld a,h
    ld h,cz_tab / 256
    xor (hl)
    inc l
    ld h,(hl)
    ld l,a
ELSE
    dec a
    ld h,a
    and 0x80
    bit 0,h
    jr z,cz_first
    xor 8
cz_first:
    xor l
    ld l,a
    ld a,h
    and 6
    rrca
    add a,ZT / 256
    ld h,a
ENDIF
    ld a,(hl)
    xor e
    ld e,a
    inc l
    ld a,(hl)
    xor d
    ld d,a
    inc l
    ld a,(hl)
    xor c
    ld c,a
    inc l
    ld a,(hl)
    xor b
    ld b,a
    ret

