
; Clave del hijo tras la jugada hecha en este marco. El turno cambia el primer byte,
; que lleva tambien los derechos de enroque; el segundo lleva la casilla al paso.
; Requiere S_CASTLE y S_EP del hijo ya calculados.
cz_child:
    ld a,(ix+S_ZK)
    cpl
    xor (ix+S_CASTLE)
    xor (ix+FRAME+S_CASTLE)
    ld e,a
    ld a,(ix+S_ZK+1)
    xor (ix+S_EP)
    xor (ix+FRAME+S_EP)
    ld d,a
    ld c,(ix+S_ZK+2)
    ld b,(ix+S_ZK+3)
IF P_FNODE
    ld a,(ix+S_MAN)
    cp (ix+S_PUT)
    jr nz,cz_promo
    rlca
    add a,a
    add a,(cz_tab & 255)-4
    ld l,a
    ld h,cz_tab / 256
    ld a,(hl)
    inc l
    ld h,(hl)
IF P_FTRY2
    ld l,a
    ex af,af'
    ld a,l
ELSE
    push af
ENDIF
    xor (ix+S_FROM)
    ld l,a
    ld a,(hl)
    xor e
    ld e,a
    inc l
    ld a,(hl)
    xor d
    ld d,a
    inc l
    ld a,(hl)
    xor c
    ld c,a
    inc l
    ld a,(hl)
    xor b
    ld b,a
IF P_FTRY2
    ex af,af'
ELSE
    pop af
ENDIF
    xor (ix+S_TO)
    ld l,a
    ld a,(hl)
    xor e
    ld e,a
    inc l
    ld a,(hl)
    xor d
    ld d,a
    inc l
    ld a,(hl)
    xor c
    ld c,a
    inc l
    ld a,(hl)
    xor b
    ld b,a
    jr cz_taken
cz_promo:
    ld l,(ix+S_FROM)
    call cz_piece
    ld a,(ix+S_PUT)
    ld l,(ix+S_TO)
    call cz_piece
ELSE
    ld a,(ix+S_MAN)
    ld l,(ix+S_FROM)
    call cz_piece
    ld a,(ix+S_PUT)
    ld l,(ix+S_TO)
    call cz_piece
ENDIF
cz_taken:
    ld a,(ix+S_TAKEN)
    or a
    jr z,cz_pass
    ld l,(ix+S_TO)
    call cz_piece
IF P_NNC
    jr cz_done
ENDIF
cz_pass:
    ld a,(ix+S_SPEC)
    or a
    jr z,cz_done
    ld a,(ix+S_PASS)
    or a
    jr z,cz_rook
    ld l,a
    ld a,(ix+S_PASSMAN)
    call cz_piece
    jr cz_done
cz_rook:
IF P_NNC
    ld l,(ix+S_ROOK)
ELSE
    ld a,(ix+S_ROOK)
    or a
    jr z,cz_done
    ld l,a
ENDIF
    ld a,(ix+S_MAN)
    xor 2
    push af
    call cz_piece
    pop af
    ld l,(ix+S_EXTRA)
    call cz_piece
cz_done:
    ld (ix+FRAME+S_ZK),e
    ld (ix+FRAME+S_ZK+1),d
    ld (ix+FRAME+S_ZK+2),c
    ld (ix+FRAME+S_ZK+3),b
IF P_NN32
    jp nn_zk2_child
ELSE
    ret
ENDIF
