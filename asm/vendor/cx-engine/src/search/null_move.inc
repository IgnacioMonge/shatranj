; Null-move pruning (si la masa permite, sin ser ya null-move ni jaque).
cu_null:
    ld a,(cpu_mass)
cx_null_mass:
    cp P_NULLMASS
IFDEF QCAP_IN_P14
    jp c,cu_no
ELSE
    jr c,cu_no
ENDIF
    ld a,(ix+S_FLAGS)
    or a
    ret nz
    ld (ix+FRAME+S_EP),a
    inc a
    ld (ix+FRAME+S_FLAGS),a
    ld a,(ix+S_KING)
    ld (ix+FRAME+S_THEIR),a
IF P_FNODE
    ld a,(ix+S_THEIR)
    ld (ix+FRAME+S_KING),a
ENDIF
    ld a,(ix+S_CASTLE)
    ld (ix+FRAME+S_CASTLE),a
    ld a,(ix+S_LEFT)
cx_null_r:
    sub P_NULLR
IF P_NULLR > P_NULL               ; si no, la resta nunca baja de 0
    jr nc,cu_depth
    xor a
cu_depth:
ENDIF
    ld (ix+FRAME+S_LEFT),a
    ld a,(ix+S_KEY)
    cpl
    ld (ix+FRAME+S_KEY),a
IF P_KEYS
    ld a,(ix+S_ZK)
    cpl
    ld (ix+FRAME+S_ZK),a
    ld a,(ix+S_ZK+1)
    xor (ix+S_EP)
    ld (ix+FRAME+S_ZK+1),a
    ld a,(ix+S_ZK+2)
    ld (ix+FRAME+S_ZK+2),a
IF P_NN32
    call nn_zk2_null
ELSE
    ld a,(ix+S_ZK+3)
ENDIF
    ld (ix+FRAME+S_ZK+3),a
ENDIF
    ld l,(ix+S_FIRST)
    ld h,(ix+S_FIRST+1)
    ld (ix+FRAME+S_FIRST),l
    ld (ix+FRAME+S_FIRST+1),h
    ld a,(ix+S_VALUE)
    cpl
    ld (ix+FRAME+S_VALUE),a
    ld a,(ix+S_VALUE+1)
    cpl
    ld (ix+FRAME+S_VALUE+1),a
    ld hl,0xffff
    sbc hl,de                     ; xor/sub dejo C a cero: HL = ~DE
    ld (ix+FRAME+S_LO),l
    ld (ix+FRAME+S_LO+1),h
    inc hl
    ld (ix+FRAME+S_HI),l
    ld (ix+FRAME+S_HI+1),h
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
IF P_FNODE
    ld (ix+FRAME+S_FLAGS),0
ENDIF
    ld a,h
    cpl
    ld h,a
    ld a,l
    cpl
    ld l,a
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    or a
    sbc hl,de
    jp nc,cu_yes
cu_more:
IF P_FNODE=0
    xor a
    ld (ix+FRAME+S_FLAGS),a
ELSE
    or a
ENDIF
    ret
