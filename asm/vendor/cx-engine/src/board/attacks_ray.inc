; C = king, D = enemy colour, B = vector, E = signed displacement.
; Only the first occupied square can attack. The border is never empty.
ck_ray:
    ld a,b
    rlca
    rlca
    and 3
    jr z,ck_rank
    add a,13
ck_rank:
    inc a
    bit 7,e
    jr z,ck_forward
    neg
ck_forward:
    ld e,a
    ld h,BH
    ld l,c
ck_scan:
    ld a,l
    add a,e
    ld l,a
    ld a,(hl)
    or a
    jr z,ck_scan
    xor d
    cp 5
    ret z
    bit 6,b
    jr z,ck_orthogonal
    inc a
ck_orthogonal:
    cp 4
    ret
