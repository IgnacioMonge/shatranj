cpu_attacked:
    ld h,BH
    ld e,d                        ; D es 0 o 0x80: E = peon atacante
    inc e
    ld a,c
    add a,15
    bit 7,d
    jr z,ca_pawn
    sub 32
ca_pawn:
    ld l,a
    ld a,e
    cp (hl)
    ret z
    inc l                         ; la otra diagonal esta a dos casillas
    inc l
    cp (hl)
    ret z
    inc e
    ld a,c
    add a,-33
    ld l,a
    ld a,e
    cp (hl)
    ret z
    inc l
    inc l
    cp (hl)
    ret z
    ld a,c
    add a,-18
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,-14
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,14
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,18
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,31
    ld l,a
    ld a,e
    cp (hl)
    ret z
    inc l
    inc l
    cp (hl)
    ret z
    ld a,c
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far0
    xor d
    cp 6
    ret z
    jr ca_slider0
ca_far0:
    ld a,l
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far0
    xor d
ca_slider0:
    sub 3                         ; alfil 3 o dama 5: quedan 0 y 2
    and 0xfd
    ret z
    ld a,c
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far1
    xor d
    cp 6
    ret z
    jr ca_slider1
ca_far1:
    ld a,l
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far1
    xor d
ca_slider1:
    sub 3
    and 0xfd
    ret z
    ld a,c
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far2
    xor d
    cp 6
    ret z
    jr ca_slider2
ca_far2:
    ld a,l
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far2
    xor d
ca_slider2:
    sub 3
    and 0xfd
    ret z
    ld a,c
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far3
    xor d
    cp 6
    ret z
    jr ca_slider3
ca_far3:
    ld a,l
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far3
    xor d
ca_slider3:
    sub 3
    and 0xfd
    ret z
    ld a,c
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far4
    xor d
    cp 6
    ret z
    jr ca_slider4
ca_far4:
    ld a,l
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far4
    xor d
ca_slider4:
    or 1                          ; torre 4 o dama 5
    cp 5
    ret z
    ld l,c
    dec l
    ld a,(hl)
    or a
    jr z,ca_far5
    xor d
    cp 6
    ret z
    jr ca_slider5
ca_far5:
    dec l
IF P_FGEN
    or (hl)
ELSE
    ld a,(hl)
    or a
ENDIF
    jr z,ca_far5
    xor d
ca_slider5:
    or 1
    cp 5
    ret z
    ld l,c
    inc l
    ld a,(hl)
    or a
    jr z,ca_far6
    xor d
    cp 6
    ret z
    jr ca_slider6
ca_far6:
    inc l
IF P_FGEN
    or (hl)
ELSE
    ld a,(hl)
    or a
ENDIF
    jr z,ca_far6
    xor d
ca_slider6:
    or 1
    cp 5
    ret z
    ld a,c
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far7
    xor d
    cp 6
    ret z
    jr ca_slider7
ca_far7:
    ld a,l
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far7
    xor d
ca_slider7:
    or 1
    cp 5
    ret
