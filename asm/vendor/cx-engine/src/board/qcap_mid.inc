; Mid-hot capture generation routines shared between XBASE (qcap.inc)
; and Next 0-wait page 14 (qcap_hot.inc) when P_FP14=1.

qc_high_need:
    ld a,(ix+S_EP)
    or a
    jp nz,qc_start
    ld a,(ix+S_COLOR)
    bit 7,a
    ld hl,BH*256+0x54
    ld c,1
    jr z,qc_hn_p7
    ld l,0xa4
    ld c,0x81
qc_hn_p7:
IF P_FQCAP
    ld a,c
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    inc l
    cp (hl)
    jp z,qc_start
    ld a,(cg_need+1)
    cp 6
    ret z
    push de
    ld b,a
    ld d,(ix+S_COLOR)
    ld a,d
    xor 0x80
    or b
    ld (qc_hn_sub+1),a
    ld a,6
    sub b
    ld (qc_hn_cnt+1),a
    bit 7,d
    jr nz,qc_hn_opp_w
    ld a,(cpu_pieces+1)
    ld b,a
    ld e,16
    jr qc_hn_go
qc_hn_opp_w:
    ld a,(cpu_pieces)
    ld b,a
    ld e,0
qc_hn_go:
    ld h,BH
qc_hn_loop:
    ld l,e
    ld c,(hl)
    ld l,c
    ld a,(hl)
qc_hn_sub:
    sub 0
qc_hn_cnt:
    cp 0
    jr nc,qc_hn_next
    push bc
    push de
    call cpu_attacked
    pop de
    pop bc
    jr nz,qc_hn_next
    pop de
    jp qc_start
qc_hn_next:
    inc e
    djnz qc_hn_loop
    pop de
    ret
ELSE
    ld b,8
qc_hn_p7_l:
    ld a,(hl)
    cp c
    jp z,qc_start
    inc l
    djnz qc_hn_p7_l
    ld a,(cg_need+1)
    cp 248
    ret z
    ld c,4
    cp 232
    jr nz,qc_hn_min_set
    inc c
qc_hn_min_set:
    ld a,c
    ld (qc_hn_min+1),a
    push de
    ld d,(ix+S_COLOR)
    bit 7,d
    jr nz,qc_hn_opp_w
    ld a,(cpu_pieces+1)
    add a,16
    ld b,16
    jr qc_hn_go
qc_hn_opp_w:
    ld a,(cpu_pieces)
    ld b,0
qc_hn_go:
    ld (qc_hn_end+1),a
    ld h,BH
qc_hn_loop:
    ld l,b
    ld c,(hl)
    ld l,c
    ld a,(hl)
    and 7
    cp 6
    jr nc,qc_hn_next              ; skip enemy king (6) and captured slot 0x22 (0x7f & 7 = 7)
qc_hn_min:
    cp 4
    jr c,qc_hn_next
    call cpu_attacked
    jr nz,qc_hn_next
    pop de
    jp qc_start
qc_hn_next:
    inc b
    ld a,b
qc_hn_end:
    cp 0
    jr nz,qc_hn_loop
    pop de
    ret
ENDIF

qc_w_knight:
    ld a,c
    add a,-33
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    inc l
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    ld a,c
    add a,-18
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    ld a,c
    add a,-14
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    ld a,c
    add a,14
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    ld a,c
    add a,18
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    ld a,c
    add a,31
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    inc l
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wncap
ELSE
    call m,qc_ncap
ENDIF
    jp qc_w_next

qc_b_knight:
    ld a,c
    add a,-33
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    inc l
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    ld a,c
    add a,-18
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    ld a,c
    add a,-14
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    ld a,c
    add a,14
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    ld a,c
    add a,18
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    ld a,c
    add a,31
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    inc l
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bncap
ELSE
    or a
    call nz,qc_b_nhit
ENDIF
    jp qc_b_next

IF P_FQCAP
qc_bncap:
    inc a
    jr qc_nneed
qc_wncap:
    and 7
qc_nneed:
    cp 0
    ret c
    dec a
    jr nz,qc_ngood
    ld a,(cpu_only)
    dec a
    jr z,qc_npawn_ok
    ld a,2
    ld (cpu_kind),a
    ld a,b
    ld (cpu_slot),a
    ld a,1
    jp cg_cap_post
qc_npawn_ok:
    xor a
qc_ngood:
    add a,a
    add a,a
    add a,a
    add a,a
    add a,166
    push bc
    ld c,b
    ld b,a
    jp cg_rate
ENDIF

qc_entry:
    ld b,0
    dec a
    call z,cg_floor
    ld a,b
IF P_FQCAP
    ld (cg_need+1),a
    ld (qc_pneed+1),a
    ld (qc_kneed+1),a
    ld (qc_nneed+1),a
    cp P_QCHN
    jp nc,qc_high_need
ELSE
    ld (cg_need+1),a
    cp 216
    jp nc,qc_high_need
ENDIF
