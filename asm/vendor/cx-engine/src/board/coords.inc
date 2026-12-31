cpu_coord:
    ld a,l
    sub 0x44
    ld c,a
    and 7
    add a,'a'
    ld (de),a
    inc de
    ld a,c
    rrca
    rrca
    rrca
    rrca
    and 7
    neg
    add a,'8'
    ld (de),a
    inc de
    ret

