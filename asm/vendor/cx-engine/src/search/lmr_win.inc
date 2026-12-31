ct_lmr_win:
    ld l,(ix+FRAME+S_HI)
    ld h,(ix+FRAME+S_HI+1)
    dec hl
    ld (ix+FRAME+S_LO),l
    ld (ix+FRAME+S_LO+1),h
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jp c,ct_discard
    jp z,ct_discard
ct_retry:
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
    ld l,(ix+S_BEST)
    ld h,(ix+S_BEST+1)
    ld (ix+FRAME+S_FIRST),l
    ld (ix+FRAME+S_FIRST+1),h
    ld (ix+S_CUT),0
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
    jp ct_full
