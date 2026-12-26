; A = tipo, C bit 1 = bando. Llena su tabla con 100 - 8 * distancia de rey a eg_to. La pendiente esta en
; eg_cell+3: eg_pawns la pone a 0 para un peon que no es de torre, y vuelve a -8 al acabar cada tabla.
eg_table:
    call ev_table
    ld a,e
    or 63
    ld l,a
    ld h,d
    ld e,0x77
eg_cell:
    push hl
    ld hl,0xf864
eg_to:
    ld a,0
    call ev_span
    ld a,l
    pop hl
    ld (hl),a
    dec hl
    ld a,e
    sub 1
    jr c,eg_filled
    and 0x77
    ld e,a
    jr eg_cell
eg_filled:
    ld a,0xf8
    ld (eg_cell+3),a
    ret
