; Peones de una sola columna contra rey solo. Casilla objetivo, vista por el bando fuerte (fila 0 = coronacion):
; la esquina si la columna es de torre; si no, dos filas por delante del peon. Con alfil solo se actua si
; la columna es de torre y el alfil no domina la esquina.
; A = suma de piezas, C bit 4 = bando fuerte, B = 0, D = casilla del peon.
eg_pawns:
    ld l,a
    bit 4,c
    jr z,eg_white
    ld b,0x70
eg_white:
    ld a,d
    sub 0x44
    xor b
    ld e,a
    and 7
    jr z,eg_rook
    cp 7
    jr z,eg_rook
    inc l
    dec l
    jp nz,eg_none
    ld a,l
    ld (eg_cell+3),a              ; peon sin pendiente: que el rey vaya delante y el avance sea un tiempo
    ld a,e
    sub 0x20
    jr nc,eg_peonok
    and 7
    jr eg_peonok
eg_rook:
    ld e,a
    dec l
    jp m,eg_goal
    jp nz,eg_none
    ld a,(eg_slot+2)
    ld l,a
    inc a
    jp z,eg_none
    push de
    ld a,e
    xor b
    call eg_colour
    pop de
    jp z,eg_none
    ld a,e
eg_peonok:
    jp eg_goal
