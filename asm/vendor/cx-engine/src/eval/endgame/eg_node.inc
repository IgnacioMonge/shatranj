; Alfil y caballo contra rey: nota de la posicion tras la jugada de este marco. Se entra desde ct_window.
; Por pieza (rey solo, alfil, caballo, rey) suma dos entradas de eg_tabs: distancia de rey al rey solo
; y distancia al borde. La primera del rey solo es |fila - columna|: 7 en las esquinas del alfil.
eg_kbn:
    ld hl,eg_slot+3
    ld de,eg_tabs
    ld c,EG_BASE
    call eg_square
    ld a,b
    ld (eg_ref+1),a
    rrca                          ; casilla reflejada: su distancia es |fila - columna|
    rrca
    rrca
    rrca
    jr eg_dist
eg_next:
    call eg_square
eg_ref:
    ld a,0
eg_dist:
    push hl
    push de
    push bc
    ld l,e
    ld h,1
    ld e,b
    call ev_span
    pop bc
    pop de
    ld h,d
    ld a,(hl)
    add a,c
    ld c,a
    ld a,b
    call eg_fold
    ld l,a
    ld a,b
    rrca
    rrca
    rrca
    rrca
    call eg_fold
    cp l
    jr c,eg_edge
    ld a,l
eg_edge:
    add a,8
    add a,e
    ld l,a
    ld a,(hl)
    add a,c
    ld c,a
    ld a,e
    add a,12
    ld e,a
    pop hl
    cp (eg_tabs+48) & 255
    jr nz,eg_next
    ld d,0x84
    ld e,c
    jp eg_note
eg_fold:
    and 7
    cp 4
    ret c
    xor 7
    ret
