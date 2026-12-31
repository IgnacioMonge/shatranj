; Seleccion de via para entrada nueva en cx_store (TwoBig1 + TTBUMP).
; Entrada: HL = via 1 (+8..+10), B,C,D = clave, E = tipo | S_LEFT.
cx_pnew:
    ld a,l
    and 0xf0
    or 7
    ld l,a
    ld a,(hl)
IFDEF TT_GEN
    push bc
    ld c,a
    and 0x30
    ld b,a
    ld a,(cx_gen)
    cp b
    ld a,c
    pop bc
    jr nz,cx_pbump
    and 15
ELSE
    and 63
ENDIF
    cp (ix+S_LEFT)
    jr z,cx_pbump
    jr nc,cx_ptow1
cx_pbump:
    ld a,l
    and 0xf0
    ld l,a
    push bc
    push de
    ld d,h
    or 8
    ld e,a
    ld bc,8
    ldir
    pop de
    pop bc
    res 3,l
    jr cx_pgo
cx_ptow1:
    inc l
cx_pgo:
    jp cx_new
