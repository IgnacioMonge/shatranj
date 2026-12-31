; C means cutoff (P_FRAISE keeps the score in HL). With C clear, Z means no change.
cpu_raise:
IF P_FRAISE
    ld a,(ix+S_LO)
    sub l
    ld a,(ix+S_LO+1)
    sbc a,h
    jr nc,cr_same
    ld (ix+S_LO),l
    ld (ix+S_LO+1),h
    ld a,l
    sub (ix+S_HI)
    ld a,h
    sbc a,(ix+S_HI+1)
    ccf
    ret c
    or 1                          ; High byte can be zero even on a borrow.
    ret
ELSE
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jr c,cr_same
    ret z
    add hl,de
    ld (ix+S_LO),l
    ld (ix+S_LO+1),h
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    ex de,hl
    sbc hl,de
    ret nz
    scf
    ret
ENDIF
cr_same:
    xor a
    ret

