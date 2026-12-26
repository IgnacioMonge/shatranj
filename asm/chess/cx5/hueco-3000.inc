; Rutinas completas que ocupan el relleno del nucleo anterior a 0x3000. No dependen de su posicion.

IF P_FUT
; C = destino. NZ si el primer byte de la clave del hijo coincide con alguna anotada.
; Una coincidencia casual solo deja la jugada sin podar. Conserva BC, DE.
cx_reptest:
    ld a,c
cx_repflip:
    xor 0
    ld l,a
cx_reppage:
    ld h,0
cx_reppre:
    ld a,0
    xor (hl)
    ld l,a
    ld h,RMARK / 256
    ld a,(cx_repn)
    and (hl)
    ret
ENDIF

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
    ld a,(ix+S_ROOK)
    or a
    jr z,cz_done
    ld l,a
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
    ret

; Nodo en jaque: marcar las casillas que ev_try aceptaria como destino de una
; pieza que no es el rey y hacer que el generador solo guarde esas jugadas.
;   atacante desconocido: lineas de dama desde el rey;
;   saltador: solo su captura; pieza de linea: el tramo hasta ella.
; La casilla de la ultima jugada y la de captura al paso valen siempre.
IF P_EVA2=0
cx_evasion:
    ld a,(ix+S_CHECK)
    dec a
    jr nz,cx_evknown
    ld a,(ix+S_PLY)
    or a
    jr nz,cx_evknown
    call cpu_generate             ; raiz con atacante desconocido: sin filtro
    jp cn_listed
cx_evknown:
    ld hl,cx_stamp
    inc (hl)
    jr nz,cx_evmark
    inc (hl)                      ; el sello dio la vuelta: limpiar la pagina
    xor a
    ld hl,MARK
    ld b,a
cx_evz:
    ld (hl),a
    inc l
    djnz cx_evz
cx_evmark:
    ld a,(cx_stamp)
    ld b,a
    ld h,MARK / 256
    ld a,(ix+S_EP)
    or a
    jr z,cx_evlast
    ld l,a
    ld (hl),b
cx_evlast:
    ld a,(ix+S_PLY)
    or a
    jr z,cx_evkind
    ld l,(ix+S_TO-FRAME)
    ld (hl),b
cx_evkind:
    ld a,(ix+S_CHECK)
    dec a
    jr z,cx_evlines
    sra a
    jr c,cx_evpatch               ; caballo o peon: no se puede interponer
    ld e,a
    ld l,(ix+S_KING)
cx_evseg:
    ld a,l
    add a,e
    ld l,a
    ld h,MARK / 256
    ld (hl),b
    ld h,BH
    ld a,(hl)
    or a
    jr z,cx_evseg
    jr cx_evpatch
cx_evlines:
    ld de,cx_qdirs
cx_evline:
    ld a,(de)
    inc de
    or a
    jr z,cx_evpatch
    ld c,a
    ld l,(ix+S_KING)
cx_evstep:
    ld a,l
    add a,c
    ld l,a
    ld h,BH
    ld a,(hl)
    cp 0x7f
    jr z,cx_evline
    ld h,MARK / 256
    ld (hl),b
    jr cx_evstep
cx_evpatch:
    ld a,b
    ld (cx_evq_cp+1),a
    ld (cx_evc_cp+1),a
    ld a,0xc3                     ; JP
    ld (cg_quiet),a
    ld (cg_capture),a
    ld hl,cx_evq
    ld (cg_quiet+1),hl
    ld hl,cx_evc
    ld (cg_capture+1),hl
    call cpu_generate
    call cx_evrestore
    jp cn_listed
ELSE
cx_evrestore:
    ld hl,0x4dc5                  ; PUSH BC / LD C,L
    ld (cg_quiet),hl
    ld a,0x24                     ; INC H
    ld (cg_quiet+2),a
    ld hl,0x07e6                  ; AND 7
    ld (cg_capture),hl
IF P_FQCAP
    ld a,0xfe                     ; CP min_v
ELSE
    ld a,0x87                     ; ADD A,A
ENDIF
    ld (cg_capture+2),a
    ld hl,gx_full_piece
    ld (cg_full_hl+1),hl
    ret

cx_ev_incstamp:
    ld hl,cx_stamp
    inc (hl)
    jr nz,cx_ev_stampok
    inc (hl)
    xor a
    ld hl,MARK
    ld b,a
cx_ev_z:
    ld (hl),a
    inc l
    djnz cx_ev_z
cx_ev_stampok:
    ld a,(cx_stamp)
    ld b,a
    ld h,MARK / 256
    ret

IF P_FNODE=0
; Rare non-root S_CHECK == 1 (castling or en passant check): legacy queen-ray filter.
cx_ev_legacy:
    call cx_ev_incstamp
    ld l,(ix+S_EP)
    ld a,l
    or a
    jr z,cx_ev_leglast
    ld (hl),b
cx_ev_leglast:
    ld l,(ix+S_TO-FRAME)
    ld (hl),b
    ld de,cx_qdirs
cx_ev_legline:
    ld a,(de)
    inc de
    or a
    jr z,cx_ev_legpatch
    ld c,a
    ld l,(ix+S_KING)
cx_ev_legstep:
    ld a,l
    add a,c
    ld l,a
    ld h,BH
    ld a,(hl)
    cp 0x7f
    jr z,cx_ev_legline
    ld h,MARK / 256
    ld (hl),b
    jr cx_ev_legstep
cx_ev_legpatch:
    ld a,b
    ld (cx_evq_cp+1),a
    ld (cx_evc_cp+1),a
    ld a,0xc3
    ld (cg_quiet),a
    ld (cg_capture),a
    ld hl,cx_evq
    ld (cg_quiet+1),hl
    ld hl,cx_evc
    ld (cg_capture+1),hl
    call cpu_generate
    call cx_evrestore
    jp cn_listed
ENDIF
IF P_FNODE
; Pairs (flip_byte, ZT_page) indexed like cw_fast: [WP, BP, WN, BN, WB, BB, WR, BR, WQ, BQ, WK, BK].
cz_tab:
    defb 0x00,ZT/256, 0x80,ZT/256, 0x08,ZT/256, 0x88,ZT/256
    defb 0x00,ZT/256+1, 0x80,ZT/256+1, 0x08,ZT/256+1, 0x88,ZT/256+1
    defb 0x00,ZT/256+2, 0x80,ZT/256+2, 0x08,ZT/256+2, 0x88,ZT/256+2
ASSERT (cz_tab / 256) == ((cz_tab + 23) / 256)
ASSERT (cz_tab & 255) >= 4
ENDIF
ENDIF
