IF P_FTRY2
ct_hash_promo:
    ld b,(ix+S_MAN)
    ld d,e
    ld a,b
    rrca
    rrca
    rrca
    add a,d
    ld l,a
    ld h,ZT / 256
    ld e,(hl)
    ld a,l
    sub d
    add a,c
    ld l,a
    ld a,(hl)
    xor e
    xor (ix+S_KEY)
    cpl
    ld (ix+FRAME+S_KEY),a
    ld a,b
    ld l,d
    call cpu_worth
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    ld l,a
    ld a,e
    sub l
    ld e,a
    jr nc,ct_pp_nb
    dec d
ct_pp_nb:
    ld l,c
    ld a,(ix+S_PUT)
    call cpu_gain
    ld l,c
    jp ct_after_pst
ELSE
ct_promo_pst:
    ld l,d
    call cpu_worth
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    ld l,a
    ld a,e
    sub l
    ld e,a
    jr nc,ct_pp_nb
    dec d
ct_pp_nb:
    ld l,c
    ld a,(ix+S_PUT)
    call cpu_gain
    ld l,c
    jp ct_after_pst
ENDIF
