; Existing packed font -> four repeated-nibble rows. Caller owns rendering.
tr_pack_glyph:
    cp 33
    jr c,tr_space
    cp 128
    jr nc,tr_space
    cp 96
    jr c,tr_upper
    sub 32
tr_upper:
    sub 32
    add a,a
    ld l,a
    ld h,0
    ld bc,timer_roll_font
    add hl,bc
    ld b,2
tr_pack_pair:
    ld a,(hl)
    ld c,a
    rrca
    rrca
    rrca
    rrca
    xor c
    ld c,a
    and 15
    xor (hl)
    ld (de),a
    inc de
    xor c
    ld (de),a
    inc de
    inc hl
    djnz tr_pack_pair
    ret
tr_space:
    xor a
    ld b,4
tr_blank_row:
    ld (de),a
    inc de
    djnz tr_blank_row
    ret
