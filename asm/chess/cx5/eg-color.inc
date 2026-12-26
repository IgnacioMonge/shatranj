; A = casilla (o 0), L = ficha. Z si la pieza esta en casillas del color de A.
eg_colour:
    ld h,BH
    ld l,(hl)
    xor l
    ld e,a
    rrca
    rrca
    rrca
    rrca
    xor e
    and 1
    ret

; Dos alfiles: el de casillas negras queda como alfil y el otro hace de caballo, siempre igual aunque cambie el
; orden de las fichas. Las tres son 0, 1 y 2 sobre la primera: la que falta es el o exclusivo. H = alfil visto.
eg_two:
    ld a,(eg_slot)
    xor h
    xor c
    ld l,a
    push hl
    xor a
    call eg_colour
    pop hl
    jr z,eg_order
    ld a,l
    ld l,h
    ld h,a
eg_order:
    ld (eg_slot+1),hl
    ret
