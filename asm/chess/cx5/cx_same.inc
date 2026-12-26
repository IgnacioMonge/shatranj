; Comprueba +1 y +2; si bit 7 de D esta activo (cx_anc), tambien +3. Conserva HL.
cx_same:
    push hl
    inc hl
    ld a,(hl)
    cp (ix+S_ZK+1)
    jr nz,cx_diff
    inc hl
    ld a,(hl)
    cp (ix+S_ZK+2)
    jr nz,cx_diff
    bit 7,d
    jr z,cx_diff
    inc hl
    ld a,(hl)
    cp (ix+S_ZK+3)
cx_diff:
    pop hl
    ret
