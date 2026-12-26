; LEVEL 0 a 4: ruido en la raiz. HL = valor de la jugada para el bando de la
; raiz. Con cpu_noise a 0, o un mate, sigue en ci_verify sin cambiarlo.
; Si no, suma un azar uniforme de -2^(n-1) a 2^(n-1)-1. Cada jugada tiene el
; suyo durante toda la busqueda, de cpu_until y su origen y destino, asi que
; las repeticiones de busqueda y las iteraciones la valoran igual. Las jugadas
; que no pasan la ventana nula no lo reciben: el error queda entre parecidas.
; Desde la profundidad 2 tampoco lo reciben las que no superan el suelo: su valor
; es solo una cota y el azar las haria ganar.
cx_noise:
    ld a,(cpu_noise)
    or a
    jr z,cz_out
    ld b,a
    ld a,(cpu_depth)
    dec a
    jr z,cz_value
    ex de,hl
    ld hl,(ROOT+S_LO)
    sbc hl,de                     ; or a dejo C a cero
    ex de,hl
    jr nc,cz_out
cz_value:
    ld a,h
    sub 0x70
    cp 0x20
    jr nc,cz_out                  ; mate: sin azar
    push hl
    ld hl,(cpu_until)
    ld a,(ix+S_FROM)
    xor l
    ld l,a
    ld a,(ix+S_TO)
    xor h
    ld h,a
    or l
    jr nz,cz_mix
    inc l
cz_mix:
    ld c,2
cz_round:
    ld a,h                        ; xorshift de 16 bits (7, 9, 8)
    rra
    ld a,l
    rra
    xor h
    ld h,a
    ld a,l
    rra
    ld a,h
    rra
    xor l
    ld l,a
    xor h
    ld h,a
    dec c
    jr nz,cz_round
    ld a,16                       ; requiere 1 <= cpu_noise <= 15 (el firmware usa 5..9)
    sub b
    ld b,a
    ld c,a
cz_shl:
    add hl,hl
    djnz cz_shl
    ld a,h
    xor 0x80
    ld h,a
    ld b,c
cz_shr:
    sra h
    rr l
    djnz cz_shr
    pop de
    add hl,de
cz_out:
    jp ci_verify
