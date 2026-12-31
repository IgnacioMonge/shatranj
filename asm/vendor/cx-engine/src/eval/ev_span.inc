; L += H * distancia de rey entre A y E.
ev_span:
    push de
    ld d,a
    and 0x70
    ld b,a
    ld a,e
    and 0x70
    sub b
    jr nc,ev_dy
    neg
ev_dy:
    rrca
    rrca
    rrca
    rrca
    ld b,a
    ld a,d
    and 7
    ld d,a
    ld a,e
    and 7
    sub d
    jr nc,ev_dx
    neg
ev_dx:
    cp b
    jr nc,ev_far
    ld a,b
ev_far:
    pop de
    or a
    ret z
    ld b,a
    ld a,l
ev_add:
    add a,h
    djnz ev_add
    ld l,a
    ret
