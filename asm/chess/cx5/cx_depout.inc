; Carry si la nota del nodo depende de un antepasado suyo. Conserva HL.
cx_depout:
    ld a,(cx_dep)
    ld b,a
    ld c,(ix+S_DEP)
    cp c
    jr c,cx_deplow
    ld a,c
    ld (cx_dep),a
cx_deplow:
    ld a,b
    cp (ix+S_PLY)
    ret
