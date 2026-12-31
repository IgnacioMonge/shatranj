; Decode only the moves we actually visit. For a pawn, S_PUSH is the
; forward square, whether the move was a push, a capture or en passant.
IF P_FTRY
cpu_try:
    ld a,(ix+S_MCODE)
    ld d,a
    and 31
    ld (ix+S_SLOT),a
    ld l,a
    ld h,BH
    ld e,(hl)
    ld (ix+S_FROM),e
    ld l,e
    ld b,(hl)
    ld (ix+S_MAN),b
    ld (ix+S_PUT),b
    ld c,(ix+S_TO)
    ld (ix+S_SPEC),0
    ld a,b
    and 7
    dec a
    jr z,ct_pawn
    cp 5
    jr nz,ct_board
    ld l,e
    ld a,c
    sub e
    cp 2
    jr z,ct_king
    cp -2
    jr nz,ct_board
    dec l
    ld (ix+S_EXTRA),l
    dec l
    dec l
    dec l
    jr ct_castle
ct_king:
    inc l
    ld (ix+S_EXTRA),l
    inc l
    inc l
ct_castle:
    ld (ix+S_ROOK),l
    ld (ix+S_PASS),0
    ld (ix+S_SPEC),l
    jr ct_board
ct_pawn:
    ld a,-16
    bit 7,b
    jr z,ct_up
    neg
ct_up:
    ld l,a
    add a,e
    ld (ix+S_PUSH),a
    ld a,c
    cp (ix+S_EP)
    jr nz,ct_promote
    sub l
    ld (ix+S_PASS),a
    ld (ix+S_SPEC),a
    ld (ix+S_ROOK),0
ct_promote:
    ld a,d
    rlca
    rlca
    rlca
    and 7
    jr z,ct_board
    or (ix+S_COLOR)
    ld b,a
    ld (ix+S_PUT),b
ct_board:
    ld l,c
    ld d,(hl)
    ld (ix+S_TAKEN),d
    ld a,(ix+S_QUIET)
    or a
    jr z,ct_play
    dec a
    jr z,ct_guarded
    call ct_delta
    ret nc
ct_guarded:
    ld a,(ix+S_MAN)
    and 7
    cp 2
    jr c,ct_play_reload
    cp 6
    jr z,ct_play_reload
    ld c,a
    ld a,(hl)
    and 7
    cp c
    jr nc,ct_play_reload
    cp 2
    jr nz,ct_losing
    ld a,c
    cp 3
    jr z,ct_play_reload
ct_losing:
    ld a,(ix+S_THEIR)
    sub l
    add a,17
    cp 35
IF P_NN32
    call c,nn_ct_kadj
    jr c,ct_play_reload
    ld d,(ix+FRAME+S_COLOR)
    jp nn_ct_att
ELSE
    jr c,ct_play_reload
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    ret z
    ld l,c
ENDIF
ct_play_reload:
    ld b,(ix+S_PUT)
    ld e,(ix+S_FROM)
    ld c,(ix+S_TO)
    ld d,(ix+S_TAKEN)
ct_play:
    ld (hl),b
    ld l,e
    ld (hl),0
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_check
    ld a,(ix+S_PASS)
    or a
    jr z,ct_rook
    ld l,a
    ld a,(hl)
    ld (ix+S_PASSMAN),a
    ld (hl),0
    ld a,l
    jr ct_remove
ct_rook:
    ld a,(ix+S_ROOK)
    ld l,a
    ld a,(hl)
    ld (hl),0
    ld l,(ix+S_EXTRA)
    ld (hl),a
    ld a,(ix+S_ROOK)
    ld l,(ix+S_LIMIT)
ct_rook_slot:
    dec l
    cp (hl)
    jr nz,ct_rook_slot
    ld (ix+S_CASTLED),l
    ld a,(ix+S_EXTRA)
    ld (hl),a
    jr ct_exposure
IF P_FTRY2 && P_NNC
ct_exp_king:
    ld a,c
    exx
    ld c,a
    jr ct_verify
ENDIF
ct_check:
    ld a,d
    or a
    jr z,ct_exposure
    ld a,c
ct_remove:
    ld l,16
    bit 7,(ix+S_COLOR)
    jr z,ct_find
    ld l,0
ct_find:
    cp (hl)
    jr z,ct_found
    inc l
    cp (hl)
    jr z,ct_found
    inc l
    cp (hl)
    jr z,ct_found
    inc l
    cp (hl)
    jr z,ct_found
    inc l
    jr ct_find
ct_found:
    ld (ix+S_CASTLED),l
    ld (hl),0x22
ct_exposure:
IF P_FTRY2
    ld a,(ix+S_KING)
    cp e
    jr z,ct_exp_king
    ex af,af'
    ld a,e
    exx
    ld d,a
    ex af,af'
    ld c,a
IF P_NNC=0
    jr ct_pin_after
ct_exp_king:
    ld a,c
    exx
    ld c,a
    jr ct_verify
ENDIF
ct_pin_after:
ELSE
    ld a,(ix+S_KING)
    cp e
    jr z,ct_verify
    ld c,a
    ld a,e
ct_pin:
    ld d,a
ENDIF
ELSE
cpu_try:
    ld a,(ix+S_MCODE)
    and 31
    ld (ix+S_SLOT),a
    ld l,a
    ld h,BH
    ld l,(hl)
    ld (ix+S_FROM),l
    ld a,(hl)
    ld (ix+S_MAN),a
    ld (ix+S_PUT),a
    ld (ix+S_SPEC),0
    and 7
    dec a
    jr z,ct_pawn
    cp 5
    jr nz,ct_board
    ld a,(ix+S_TO)
    sub l
    cp 2
    jr z,ct_king
    cp -2
    jr nz,ct_board
    dec l
    ld (ix+S_EXTRA),l
    dec l
    dec l
    dec l
    jr ct_castle
ct_king:
    inc l
    ld (ix+S_EXTRA),l
    inc l
    inc l
ct_castle:
    ld (ix+S_ROOK),l
    ld (ix+S_PASS),0
    ld (ix+S_SPEC),l
    jr ct_board
ct_pawn:
    ld a,-16
    bit 7,(ix+S_MAN)
    jr z,ct_up
    neg
ct_up:
    ld c,a
    add a,l
    ld (ix+S_PUSH),a
    ld a,(ix+S_TO)
    cp (ix+S_EP)
    jr nz,ct_promote
    sub c
    ld (ix+S_PASS),a
    ld (ix+S_SPEC),a
    ld (ix+S_ROOK),0
ct_promote:
    ld a,(ix+S_MCODE)
    rlca
    rlca
    rlca
    and 7
    jr z,ct_board
    or (ix+S_COLOR)
    ld (ix+S_PUT),a
ct_board:
    ld l,(ix+S_TO)
    ld a,(hl)
    ld (ix+S_TAKEN),a
    ; A recapture on a guarded square can only gain if the victim
    ; covers our investment. Never prune promotions or evasions here.
    ld a,(ix+S_QUIET)
    or a
    jr z,ct_play
    dec a                         ; 1: alfa no ha subido y el generador ya aplico ct_delta
    jr z,ct_guarded
    call ct_delta
    ret nc
ct_guarded:
    ld a,(ix+S_MAN)
    and 7
    cp 2
    jr c,ct_play
    cp 6
    jr z,ct_play
    ld c,a
    ld a,(hl)
    and 7
    cp c
    jr nc,ct_play
    cp 2
    jr nz,ct_losing
    ld a,c
    cp 3
    jr z,ct_play
ct_losing:
    ld a,(ix+S_THEIR)
    sub l
    add a,17
    cp 35
    jr c,ct_play
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    ret z
    ld l,c
ct_play:
    ld a,(ix+S_PUT)
    ld (hl),a
    ld l,(ix+S_FROM)
    ld (hl),0
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_check
    ld a,(ix+S_PASS)
    or a
    jr z,ct_rook
    ld l,a
    ld a,(hl)
    ld (ix+S_PASSMAN),a
    ld (hl),0
    ld a,l
    jr ct_remove
ct_rook:
    ld a,(ix+S_ROOK)
    ld l,a
    ld a,(hl)
    ld (hl),0
    ld l,(ix+S_EXTRA)
    ld (hl),a
    ld a,(ix+S_ROOK)
    ld l,(ix+S_LIMIT)
ct_rook_slot:
    dec l
    cp (hl)
    jr nz,ct_rook_slot
    ld (ix+S_CASTLED),l
    ld a,(ix+S_EXTRA)
    ld (hl),a
    jr ct_exposure
ct_check:
    ld a,(ix+S_TAKEN)
    or a
    jr z,ct_exposure
    ld a,(ix+S_TO)
ct_remove:
    ld l,16
    bit 7,(ix+S_COLOR)
    jr z,ct_find
    ld l,0
ct_find:
    ld b,1
    cpir
    dec l
ct_found:
    ld (ix+S_CASTLED),l
    ld (hl),0x22
ct_exposure:
    ld c,(ix+S_KING)
    ld a,(ix+S_FROM)
    cp c
    jr nz,ct_pin
    ld c,(ix+S_TO)
    jr ct_verify
ct_pin:
    ld d,a
ENDIF
    ld a,(ix+S_SPEC)
    or (ix+S_CHECK)
IF P_EVA2
    jr nz,ct_pin_chk
ct_pin_go:
ELSE
    jr nz,ct_verify
ENDIF
    ld (ix+FRAME+S_THEIR),c
    ; Only the ray vacated by this piece can expose the king.
    ld a,d
    call ck_line
    jr z,ct_legal
    ld d,(ix+FRAME+S_COLOR)
    call ck_ray
    jp ct_checked
IF P_EVA2
ct_pin_chk:
    ld a,(ix+S_SPEC)
    or a
    jr nz,ct_verify
    bit 6,(ix+S_STAGE)
    jr nz,ct_pin_go
ENDIF
ct_verify:
    ld (ix+FRAME+S_THEIR),c
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
ct_checked:
IF P_FTRY && P_FTRY2
    jp z,ct_discard_exx
ct_legal:
    exx
    ld h,BH
    ld l,(ix+S_SLOT)
    ld (hl),c
    inc (ix+S_LEGAL)
ct_rights:
    ld a,(ix+S_CASTLE)
    or a
    jr z,ct_rights_done
    push bc
    ld h,c
    ld b,a
    ld a,e
    call cpu_rights
    ld a,h
    call cpu_rights
    ld a,b
    pop bc
ct_rights_done:
    ld (ix+FRAME+S_CASTLE),a
    ld (ix+FRAME+S_EP),0
    ld a,b
    and 7
    dec a
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    add a,a
    sub e
    cp c
    jr nz,ct_value
    ; Sin peon rival al lado no hay captura al paso: la posicion es la misma que sin ella.
    push bc
    ld l,c
    ld c,(ix+FRAME+S_COLOR)
    call cx_ep
    pop bc
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    ld (ix+FRAME+S_EP),a
ct_value:
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_first
IF P_FNODE
    ld (ix+FRAME+S_STAGE),a
ENDIF
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,ct_first
ENDIF
    ld a,(cpu_result)
    or a
    jr nz,ct_first
    push bc
    push de
IF P_KEYS
    call cz_child                 ; tras fijar los derechos del hijo, que entran en la clave
ENDIF
    call cpu_remember
    call cpu_publish
    pop de
    pop bc
    CX_HAL_CHECK_ABORT_ROOT ct_first
ELSE
    jp z,ct_discard
ct_legal:
    ld h,BH
    ld l,(ix+S_SLOT)
    ld a,(ix+S_TO)
    ld (hl),a
    inc (ix+S_LEGAL)
ct_rights:
    ld a,(ix+S_CASTLE)
    or a
    jr z,ct_rights_done
    ld b,a
    ld a,(ix+S_FROM)
    call cpu_rights
    ld a,(ix+S_TO)
    call cpu_rights
    ld a,b
ct_rights_done:
    ld (ix+FRAME+S_CASTLE),a
    ld (ix+FRAME+S_EP),0
    ld a,(ix+S_MAN)
    and 7
    cp 1
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    add a,a
    sub (ix+S_FROM)
    cp (ix+S_TO)
    jr nz,ct_value
    ; Sin peon rival al lado no hay captura al paso: la posicion es la misma que sin ella.
    ld l,(ix+S_TO)
    ld c,(ix+FRAME+S_COLOR)
    call cx_ep
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    ld (ix+FRAME+S_EP),a
ct_value:
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_first
IF P_FNODE
    ld (ix+FRAME+S_STAGE),a
ENDIF
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,ct_first
ENDIF
    ld a,(cpu_result)
    or a
    jr nz,ct_first
IF P_KEYS
    call cz_child                 ; tras fijar los derechos del hijo, que entran en la clave
ENDIF
    call cpu_remember
    call cpu_publish
    CX_HAL_CHECK_ABORT_ROOT ct_first
ENDIF
ct_first:
    ld l,(ix+S_BEST)
    ld h,(ix+S_BEST+1)
    ld (ix+FRAME+S_FIRST),l
    ld (ix+FRAME+S_FIRST+1),h
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jp nz,ct_descend
ENDIF
IF P_FTRY
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
IF P_FTRY2 && P_NNC
    ld iyh,1                      ; live only until the child window is selected
ELSE
    ld (ix+S_CUT),0
ENDIF
    dec a
    cp 127
    jr c,ct_key
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_hash
IF P_FTRY2
IF P_KEYS
    exx
    call cz_child
    exx
ENDIF
    jr ct_hash
ct_key:
IF P_KEYS
    exx
    call cz_child
    exx
ENDIF
    ld a,d
    or (ix+S_CHECK)
    jr nz,ct_hash
ELSE
IF P_KEYS
    call cz_child
ENDIF
    jr ct_hash
ct_key:
IF P_KEYS
    call cz_child
ENDIF
    ld a,(ix+S_TAKEN)
    or (ix+S_CHECK)
    jr nz,ct_hash
ENDIF
    ld a,(ix+S_LEFT)
cx_lmr_dmax:
    cp P_LMRDMAX
    jr nc,ct_hash
    ld a,(ix+S_LEGAL)
cx_lmr_from:
    cp P_LMRFROM
    jr c,ct_hash
    ld a,(ix+S_RATING)
cx_lmr_rate:
    cp P_LMRRATE
    jr nc,ct_hash
    dec (ix+FRAME+S_LEFT)
IF P_FTRY2 && P_NNC
    dec iyh
ELSE
IF P_LMR2M
    call nn_lmr2                  ; 3 B, como inc (ix+S_CUT)
ELSE
    inc (ix+S_CUT)
ENDIF
ENDIF
ct_hash:
    ; The hash table only orders legal moves. Collisions cannot set a score.
IF P_FTRY2
    ld a,d
    ex af,af'
    ld a,b
    cp (ix+S_MAN)
    jp nz,ct_hash_promo
    ld d,e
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
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld l,a
    ld h,cw_fast / 256
    ld b,(hl)
    inc l
    ld a,(hl)
    ld h,BH+1
    ld l,d
    ld d,(hl)
    ld l,c
    ld e,(hl)
    ld h,a
    ld a,d
    xor b
    ld l,a
    ld d,(hl)
    ld a,e
    xor b
    ld l,a
    ld a,(hl)
    sub d
    ld l,a
    sbc a,a
    ld h,a
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    add hl,de
    ex de,hl
    ld l,c
ct_after_pst:
    ex af,af'
    or a
    jr nz,ct_gain
ELSE
    ld b,(ix+S_MAN)
    ld c,(ix+S_TO)
    ld d,(ix+S_FROM)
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
    cp (ix+S_PUT)
    jp nz,ct_promo_pst
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld l,a
    ld h,cw_fast / 256
    ld b,(hl)
    inc l
    ld a,(hl)
    ld h,BH+1
    ld l,d
    ld d,(hl)
    ld l,c
    ld e,(hl)
    ld h,a
    ld a,d
    xor b
    ld l,a
    ld d,(hl)
    ld a,e
    xor b
    ld l,a
    ld a,(hl)
    sub d
    ld l,a
    sbc a,a
    ld h,a
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    add hl,de
    ex de,hl
    ld l,c
ct_after_pst:
    ld a,(ix+S_TAKEN)
    or a
    jr nz,ct_gain
ENDIF
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_window
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_castling
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
ct_gain:
    call cpu_gain
    call cf_take
    jr ct_window
ct_castling:
    call cf_king
ct_window:
IF P_PASO
    call cf_pass
ENDIF
    ld a,d
    cpl
    ld (ix+FRAME+S_VALUE+1),a
ct_low:                           ; eg_note entra aqui con el byte alto ya guardado
    ASSERT ct_low == ct_window + 5; eg_root reescribe LD A,D / CPL / DD en ct_window
    ld a,e
    cpl
    ld (ix+FRAME+S_VALUE),a
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
IF P_FTRY2 && P_NNC
    dec iyh                       ; 1 -> 0 full, 0 -> 255 reduced
ELSE
    ld a,(ix+S_CUT)
    or a
ENDIF
    jp nz,ct_lmr_win
ct_full:
    ld a,(ix+S_HI)
    cpl
    ld (ix+FRAME+S_LO),a
    ld a,(ix+S_HI+1)
    cpl
    ld (ix+FRAME+S_LO+1),a
ct_descend:
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jp nz,ct_discard
ENDIF
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
ct_raise:
ELSE
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
IF P_KEYS
    ; El hijo necesita clave si es un nodo interior, o si es la respuesta a la raiz.
    dec a
    cp 127
    jr c,ct_key
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_nokey
ct_key:
    call cz_child
ct_nokey:
ENDIF
    ld (ix+S_CUT),0
    ld a,(ix+S_TAKEN)
    or a
    jr nz,ct_hash
    ld a,(ix+S_CHECK)
    or a
    jr nz,ct_hash
    ld a,(ix+S_LEFT)
    cp 2
    jr c,ct_hash
cx_lmr_dmax:
    cp P_LMRDMAX
    jr nc,ct_hash
    ld a,(ix+S_LEGAL)
cx_lmr_from:
    cp P_LMRFROM
    jr c,ct_hash
    ld a,(ix+S_RATING)
cx_lmr_rate:
    cp P_LMRRATE
    jr nc,ct_hash
    dec (ix+FRAME+S_LEFT)
    inc (ix+S_CUT)
ct_hash:
    ; The hash table only orders legal moves. Collisions cannot set a score.
    ld b,(ix+S_MAN)
    ld c,(ix+S_TO)
    ld d,(ix+S_FROM)
    ld a,b
    rrca
    rrca
    rrca
    add a,d
    ld l,a
    ld h,ZT / 256                 ; cualquier pagina fija sirve para la clave corta
    ld e,(hl)
    ld a,l
    sub d                         ; quita el origen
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
    jr nc,ct_noborrow
    dec d
ct_noborrow:
    ld l,c
    ld a,(ix+S_PUT)
    call cpu_gain
    ld l,c
    ld a,(ix+S_TAKEN)
    or a
    jr nz,ct_gain
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_window
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_castling
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
ct_gain:
    call cpu_gain
    call cf_take
    jr ct_window
ct_castling:
    call cf_king
ct_window:
IF P_PASO
    call cf_pass
ENDIF
    ld a,d
    cpl
    ld (ix+FRAME+S_VALUE+1),a
ct_low:                           ; eg_note entra aqui con el byte alto ya guardado
    ASSERT ct_low == ct_window + 5; eg_root reescribe LD A,D / CPL / DD en ct_window
    ld a,e
    cpl
    ld (ix+FRAME+S_VALUE),a
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
    ld a,(ix+S_CUT)
    or a
    jr z,ct_full
    ld l,(ix+FRAME+S_HI)
    ld h,(ix+FRAME+S_HI+1)
    dec hl
    ld (ix+FRAME+S_LO),l
    ld (ix+FRAME+S_LO+1),h
    jr ct_descend
ct_full:
    ld a,(ix+S_HI)
    cpl
    ld (ix+FRAME+S_LO),a
    ld a,(ix+S_HI+1)
    cpl
    ld (ix+FRAME+S_LO+1),a
ct_descend:
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jp nz,ct_discard
ENDIF
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
    ld a,(ix+S_CUT)
    or a
    jr z,ct_raise
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jr c,ct_discard
    jr z,ct_discard
ct_retry:
    ; Re-search a reduced move or a failed aspiration at full depth.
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
    jr ct_full
ct_raise:
ENDIF
    ld a,(ix+S_PLY)
    or a
    jp z,cx_noise                 ; then ci_verify
ct_raise_now:
    call cpu_raise
    jr c,ct_raised
    jr z,ct_discard
ct_raised:
    push af
    ld a,(ix+S_QUIET)
    or a
    jr nz,ct_raised_quiet
    ld l,(ix+S_KEY)
    ld h,HASH / 256
    ld a,(ix+S_MCODE)
    ld (hl),a
    ld (ix+S_BM),a
    inc h
    ld a,(ix+S_TO)
    ld (hl),a
    ld (ix+S_BM+1),a
    set 2,(ix+S_STAGE)
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_raised_done
    call cpu_remember
    ld a,(ix+S_LEGAL)
    cp 2
    call nc,cpu_publish
IF P_FTRY2
ct_raised_done:
    call ct_undo_nc
    pop af
    ret
ct_raised_quiet:
    ld (ix+S_QUIET),2
    jr ct_raised_done
ct_discard:
ct_undo:
ct_undo_nc:
    ld h,BH
    ld l,(ix+S_SLOT)
    ld a,(ix+S_FROM)
    ld (hl),a
    ld l,a
    ld a,(ix+S_MAN)
    ld (hl),a
    ld l,(ix+S_TO)
    ld c,(ix+S_TAKEN)
    ld (hl),c
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_restore
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_unrook
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
    ld (hl),a
    ld a,l
    jr ct_replace
ct_restore:
    ld a,c
    or a
    ret z
    ld a,l
    jr ct_replace
ct_unrook:
    ld l,(ix+S_EXTRA)
    ld c,(hl)
    ld (hl),0
    ld l,a
    ld (hl),c
ct_replace:
    ld l,(ix+S_CASTLED)
    ld (hl),a
    ret
ELSE
ct_raised_done:
    pop af
    jr ct_undo
ct_raised_quiet:
    ld (ix+S_QUIET),2
    pop af
    jr ct_undo
ct_discard:
    or a
ct_undo:
    push af
    ld h,BH
    ld l,(ix+S_SLOT)
    ld a,(ix+S_FROM)
    ld (hl),a
    ld l,a
    ld a,(ix+S_MAN)
    ld (hl),a
    ld l,(ix+S_TO)
    ld c,(ix+S_TAKEN)
    ld (hl),c
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_restore
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_unrook
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
    ld (hl),a
    ld a,l
    jr ct_replace
ct_restore:
    ld a,c
    or a
    jr z,ct_out
    ld a,l
    jr ct_replace
ct_unrook:
    ld l,(ix+S_EXTRA)
    ld c,(hl)
    ld (hl),0
    ld l,a
    ld (hl),c
ct_replace:
    ld l,(ix+S_CASTLED)
    ld (hl),a
ct_out:
    pop af
    ret
ENDIF
