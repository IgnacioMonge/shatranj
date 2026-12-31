cpu_remember:
IF P_KEYS
    ld l,(ix+FRAME+S_ZK)
    ld h,(ix+FRAME+S_ZK+1)
    ld (cx_reply),hl
    ld l,(ix+FRAME+S_ZK+2)
    ld h,(ix+FRAME+S_ZK+3)
    ld (cx_reply+2),hl
    call cx_pv1_note
ENDIF
    ld a,(ix+S_MCODE)
    ld (cpu_pv),a
    ld a,(ix+S_FROM)
    ld (cpu_pick),a
    ld a,(ix+S_TO)
    ld (cpu_pick+1),a
    ld a,(ix+S_PUT)
    cp (ix+S_MAN)
    jr nz,cm_promo
    xor a
cm_promo:
    ld (cpu_pick+2),a
    ret

; The precomputed tables already price pawn structure and files.
; Charge the bishop pair only if the capture removes one of the two.
cf_take:
    ld a,(ix+S_TAKEN)
    and 7
    cp 3
    ret nz
cf_bishop:
    ld a,(ix+FRAME+S_COLOR)
    or 3
    ld c,a
    ld a,(ix+S_CASTLED)
    and 16
    ld l,a
    ld h,BH
    ld b,16
cf_other:
    push hl
    ld l,(hl)
    ld a,(hl)
    pop hl
    cp c
    jr z,cf_pair
    inc l
    djnz cf_other
    ret
cf_pair:
    ld hl,6
    add hl,de
    ex de,hl
    ret

cf_king:
    ld l,a
    ld a,(ix+S_MAN)
    xor 2
    ld c,a
    call cpu_worth
    ld l,a
    ld h,0
    ex de,hl
    or a
    sbc hl,de
    ex de,hl
    ld l,(ix+S_EXTRA)
    ld a,c
    jp cpu_gain
