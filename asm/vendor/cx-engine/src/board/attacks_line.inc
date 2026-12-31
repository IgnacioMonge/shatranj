; Return the vector in B, signed offset in E and NZ on a queen line.
ck_line:
    sub c
    ld e,a
    jr nc,ck_abs
    neg
ck_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld b,(hl)
    bit 5,b
    ret
