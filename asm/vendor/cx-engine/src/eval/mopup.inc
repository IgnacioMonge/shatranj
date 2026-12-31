; In a sparse ending, help the stronger king approach its opponent.
; Black's table uses reflected ranks.
cpu_mop:
    ld a,(cpu_mass)
    cp 8
    ret nc
    ld a,d
    cp 0x80
    ret c
    jr nz,co_adv
    ld a,e
    cp 38
    ret c
co_adv:
    ld c,(ix+S_THEIR)
    ld a,c
    sub 0x44
    ld c,a
    ld de,EV_W+320
    bit 7,(ix+S_COLOR)
    jr z,co_up
    ld de,EV_B2+128
    ld a,c
    xor 0x70
    ld c,a
co_up:
    ld a,c
    and 0x70
    rrca
    ld l,a
    ld a,c
    and 7
    or l
co_white:
    ld c,a
    and 7
    ld l,a
    ld a,c
    and 0x38
    ld h,a
    ld b,64
    ld a,e
    add a,63
    ld e,a
co_loop:
    ld a,b
    dec a
    and 0x38
    sub h
    jr nc,co_y
    neg
co_y:
    rrca
    rrca
    rrca
    ld c,a
    ld a,b
    dec a
    and 7
    sub l
    jr nc,co_x
    neg
co_x:
    add a,c
    add a,a
    add a,a
    neg
    add a,56                      ; con menos, las esquinas bajan de 0 y dan la vuelta; la constante se cancela
    ld c,a
    ld a,(de)
    add a,c
    ld (de),a
    dec de
    djnz co_loop
    ret
