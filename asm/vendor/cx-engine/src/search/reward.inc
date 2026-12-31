; Reward quiet cutoffs, with saturation below the killer priority.
cpu_reward:
    ld a,(ix+S_MCODE)
    ld (ix+S_KILLER),a
    rrca
    rrca
    rrca
    ld c,a
    ld a,(ix+S_TO)
    ld (ix+S_KILLER+1),a
    xor c
    ld l,a
    ld h,HISTORY / 256
    ld a,(hl)
    cp 64
    ret nc
    add a,9
    ld (hl),a
    ret

