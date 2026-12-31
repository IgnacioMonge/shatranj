IF P_TT
; Guarda la nota HL con la que sale el nodo. Conserva HL.
cx_store:
IF P_REP
    ld a,(cx_dep)
    and (ix+S_DEP)
    inc a
    jr z,cx_free                  ; ninguna nota pendiente depende del camino
    call cx_depout
    ret c
cx_free:
ENDIF
    ld a,h
    cp 2
    ret c
    cp 0xfe
    ret nc                        ; notas de mate y ventanas abiertas no se guardan
    push hl
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    or a
    sbc hl,de
    ld a,0x40                     ; corte: cota inferior
    jr nc,cx_kind
    ld a,0x80                     ; nada subio alfa: cota superior
    bit 2,(ix+S_STAGE)
    jr z,cx_kind
    ld a,0xc0                     ; exacta
cx_kind:
    or (ix+S_LEFT)
    ld e,a
IFDEF TT_GEN
    call cx_find_gen
ELSE
    call cx_find
ENDIF
    jr z,cx_hit
    jp cx_pnew
cx_hit:
IF P_NN32
    jp nn_tt_hit
cx_hit_go:
ENDIF
    bit 6,e
    jr nz,cx_move
    inc l                         ; misma posicion sin jugada nueva: conservar la anterior
    inc l
    jr cx_value
cx_new:
    ld (hl),b
    inc l
    ld (hl),c
    inc l
    ld (hl),d
    inc l
    bit 6,e
    jr nz,cx_move
    xor a
    ld (hl),a
    inc l
    ld (hl),a
    inc l
    jr cx_value
cx_move:
IF P_NN32
    ld a,(ix+S_QUIET)
    or a
    jr z,cx_move_bm
    ld a,(ix+S_MCODE)
    ld c,(ix+S_TO)
    jr cx_move_put
cx_move_bm:
    ld a,(ix+S_BM)
    ld c,(ix+S_BM+1)
cx_move_put:
    cp 32
    jr nc,cx_move_nopromo
    push hl
    ld h,BH
    ld l,a
    ld a,(hl)                     ; slot-independent from_sq (0x44..0xBB)
    pop hl
    jr cx_move_put2
cx_move_nopromo:
    xor a
    ld c,a                        ; promo: store (0,0) so cx_nomove skips fast
cx_move_put2:
    ld (hl),a
    inc l
    ld (hl),c
    inc l
ELSE
    ld a,(ix+S_QUIET)
    or a
    jr z,cx_move_bm
    ; Solo capturas: ct_raised no anota S_BM y solo el corte llega aqui; la jugada es la actual.
    ld a,(ix+S_MCODE)
    ld (hl),a
    inc l
    ld a,(ix+S_TO)
    jr cx_move_to
cx_move_bm:
    ld a,(ix+S_BM)
    ld (hl),a
    inc l
    ld a,(ix+S_BM+1)
cx_move_to:
    ld (hl),a
    inc l
ENDIF
cx_value:
    pop bc
    ld (hl),c
    inc l
    ld (hl),b
    inc l
    ld (hl),e
    ld h,b
    ld l,c
    ret
ENDIF
