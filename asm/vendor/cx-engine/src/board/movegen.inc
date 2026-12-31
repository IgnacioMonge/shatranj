; Generate into the free tail of the shared arena. DE is the write cursor,
; B the colour, C the origin, HL a board pointer. HL' walks the ray table.
; A record is priority, piece slot with promotion in bits 5..7, destination.
cpu_generate:
    ld e,(ix+S_FIRST)
    ld d,(ix+S_FIRST+1)
cpu_generate_de:
IF P_QCAP
    ld a,(cx_mode)               ; 0 todo, 1 capturas de quiescencia, 2 capturas con prueba de perdida
    ld (cpu_only),a
    or a
    jp nz,qc_entry
    ld a,(ix+S_KEY)
    ld l,a
    ld h,HASH / 256
    ld a,(hl)
    ld (cg_hash_slot+1),a
    inc h
    ld a,(hl)
    ld (cg_hash_to+1),a
    ld a,(ix+S_KILLER)
    ld (cg_kill_slot+1),a
    ld a,(ix+S_KILLER+1)
    ld (cg_kill_to+1),a
    ld a,(ix+S_THEIR)
    ld (cg_their+1),a
IF P_FGEN
    ld (cg_drop_their+1),a
ENDIF
    ld b,0
    ; Premio por huir de la ultima pieza rival: sus datos valen para todo el nodo.
    ld a,(ix+S_PLY)
    or a
    jr z,cg_pzero
    ld a,(ix+S_TO-FRAME)
    ld (cg_pto+1),a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,cpu_entry / 256
    ld a,(hl)
cg_pzero:
    ld (cg_pmask+1),a             ; 0 en la raiz: sin premio
cg_full_hl:
    ld hl,gx_full_piece
ELSE
    ld a,(ix+S_KEY)
    ld l,a
    ld h,HASH / 256
    ld a,(hl)
    ld (cg_hash_slot+1),a
    inc h
    ld a,(hl)
    ld (cg_hash_to+1),a
    ld a,(ix+S_KILLER)
    ld (cg_kill_slot+1),a
    ld a,(ix+S_KILLER+1)
    ld (cg_kill_to+1),a
    ld a,(ix+S_THEIR)
    ld (cg_their+1),a
IF P_FGEN
    ld (cg_drop_their+1),a
ENDIF
    ld a,(cx_mode)               ; 0 todo, 1 capturas de quiescencia, 2 capturas con prueba de perdida
    ld (cpu_only),a
    ld b,0
    or a
    jr nz,cg_quick
    ; Premio por huir de la ultima pieza rival: sus datos valen para todo el nodo.
    ld a,(ix+S_PLY)
    or a
    jr z,cg_pzero
    ld a,(ix+S_TO-FRAME)
    ld (cg_pto+1),a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,cpu_entry / 256
    ld a,(hl)
cg_pzero:
    ld (cg_pmask+1),a             ; 0 en la raiz: sin premio
cg_full_hl:
    ld hl,gx_full_piece
    jr cg_full
cg_quick:
    ld hl,gx_quick_ex
    dec a
    call z,cg_floor
ENDIF
cg_full:
    ld a,b
    ld (cg_need+1),a
    ld (cg_tactical+1),hl
    ld b,(ix+S_COLOR)
    ld hl,cpu_pieces
    xor a
    bit 7,b
    jr z,cg_white
    inc hl
    ld a,16
cg_white:
    ld (cpu_slot),a
    ld c,a
    add a,(hl)
    ld (cg_end_slot+1),a
    ld (ix+S_LIMIT),a
    ld a,c
    jr cg_scan
cg_next:
    ld hl,cpu_slot
    inc (hl)
    ld a,(hl)
cg_end_slot:
    cp 0
    ret z
cg_scan:
    ld l,a
    ld h,BH
    ld c,(hl)
    ld a,c
    cp 0x22
    jr z,cg_next
    ld l,c
    ld a,(hl)
    xor b
    ld (cpu_kind),a
cg_tactical:
    jp gx_full_piece
cg_rank_body:
    ld h,cpu_entry / 256
    ld a,(hl)
    ld (cg_mask+1),a
    ; Only quiet moves need the slot and its history offset.
    ld a,(cpu_slot)
    ld (cg_slot+1),a
    rrca
    rrca
    rrca
    ld (cg_history+1),a
    ld h,BH
    ld l,c
    ld a,(hl)
IF P_FGEN
    call cg_piece_pst
ELSE
    call cpu_worth
    call cg_table
ENDIF
IF P_FUT
    ld l,a
    ld a,(cx_futon)
    or a
    call nz,cx_futset
ENDIF
    ld h,BH
    ld l,c
cg_prepared:
    ld a,(cpu_kind)
    cp 1
    jp z,cg_pawn
    cp 6
    jr nz,cg_man
    ld a,(ix+S_CASTLE)
    or a
    call nz,cpu_castle
IF P_FUT
    ld a,(cx_futon)
    or a
    call nz,cx_futking            ; despues del enroque, que no se descarta
    ld h,BH
ENDIF
    ld a,6
cg_man:
    jp gx_full_steps

IF P_QCAP=0
cg_fast_pawn:
    ld a,c
    bit 7,b
    jr nz,cg_down
    cp 0x60
    jr c,cg_pawn
    sub 16
    ld l,a
    jr cg_diag
cg_down:
    cp 0xa0
    jr nc,cg_pawn
    add a,16
    ld l,a
    jr cg_diag
ENDIF

cg_pawn:
    ld a,-16
    bit 7,b
    jr z,cg_up
    neg
cg_up:
    add a,c
    ld l,a
    ld a,(hl)
    or a
    jr nz,cg_diag
    ld a,l
    and 0xf0
    cp 0x40
    jr z,cg_promote
    cp 0xb0
    jr z,cg_promote
    ld a,(cpu_only)
    or a
    jr nz,cg_diag
    call cg_quiet
    ld a,c
    bit 7,b
    jr z,cg_home
    cpl
cg_home:
    and 0xf0
    cp 0xa0
    jr nz,cg_diag
    push hl
    ld a,l
    add a,l
    sub c
    ld l,a
    ld a,(hl)
    or a
    call z,cg_quiet
    pop hl
    jr cg_diag
cg_promote:
    call cg_choices
cg_diag:                          ; cx_quiets lo salta con JR cg_diag_end
    dec l
    call cg_take
    inc l
    inc l
    call cg_take
cg_diag_end:
    jp cg_next
ASSERT cg_diag_end-cg_diag == 9
cg_take:
    ld a,(hl)
    cp 0x7f
    ret z
    or a
    jr z,cg_ep
    xor b
    ret p
    ld a,l
    and 0xf0
    cp 0x40
    jr z,cg_choices
    cp 0xb0
    jr z,cg_choices
    ld a,(hl)
    jr cg_capture
cg_ep:
    ld a,l
    cp (ix+S_EP)
    ret nz
    ; Al paso: ct_delta no la filtra, asi que el umbral tampoco.
    ld a,(cg_need+1)
    push af
    xor a
    ld (cg_need+1),a
    inc a
    call cg_capture
    pop af
    ld (cg_need+1),a
    ret
cg_choices:
    push bc
    ld b,5
cg_select:
    ld a,b
    rrca
    rrca
    rrca
    ld c,a
    ld a,(cpu_slot)
    or c
    ld c,a
    ld a,b
    cp 5
    ld a,236
    jr z,cg_queen
    ld a,2
cg_queen:
    call cg_store
    dec b
    ld a,b
    cp 1
    jr nz,cg_select
    pop bc
    ret

cg_capture:
    and 7
IF P_FQCAP
cg_need:
    cp 0                          ; quiescencia: victima que no cubre alfa
    ret c
cg_cap_post:
    ASSERT cg_cap_post - cg_capture == 5
    add a,a
    add a,a
    add a,a
    add a,a
    add a,152
ELSE
    add a,a
    add a,a
    add a,a
    add a,a
    add a,152
cg_need:
    cp 0                          ; quiescencia: victima que no cubre alfa
    ret c
ENDIF
    push bc
    ld b,a
    ld a,(cpu_kind)
    ld c,a
    ld a,b
    sub c
    ld b,a
    ld a,(cpu_only)
    dec a
    jr z,cg_good
    ld a,c
    cp 6
    jr z,cg_good
    ld a,(hl)
    and 7
    cp c
    jr nc,cg_good
    push de
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    ld l,c
    pop de
    jr nz,cg_good
    ld b,105
cg_good:
    ld a,(cpu_slot)
    ld c,a
    jr cg_rate
cg_quiet:
    push bc
    ld c,l
    inc h                         ; BH -> BH+1, mapa de casillas
    ld a,(hl)
cg_rank:
    xor 0
    ld l,a
cg_page:
    ld h,0
    ld a,(hl)
cg_prior:
    sub 0
IF P_FUT
cg_fut:
    jr cg_keep                    ; CP n7 en los nodos con futilidad activa
    jr c,cg_low
cg_fut6:
    cp 0                          ; n6
    jr c,cg_low6
    cp 220
    jr nc,cg_lowneg
cg_keep:
ASSERT cg_keep-cg_fut == 12
ENDIF
    ld b,a                        ; el historial solo se lee si la jugada no es futil
    ld a,c
cg_history:
    xor 0
    ld l,a
    ld h,HISTORY / 256
    ld a,(hl)
    add a,b
    ld b,a
cg_their:
    ld a,0
    sub c
    jr nc,cg_abs
    neg
cg_abs:
    ; ck_vector = EXT + 0x300. El IF mira EXT porque ck_vector aun no esta definida y valdria 0.
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld h,ck_vector / 256
    ld l,a
    ld a,(hl)
cg_mask:
    and 0
    jr z,cg_no_check
    ld a,29
    add a,b
    ld b,a
cg_no_check:
    ld l,c
    ld h,BH
cg_slot:
    ld c,0
    ld a,b
    cp 220
    jr c,cg_test
    ld b,3
cg_test:
    ld a,c
cg_kill_slot:
    cp 0
IF P_FGEN
    jr nz,cg_hash_a
ELSE
    jr nz,cg_hash_slot
ENDIF
    ld a,l
cg_kill_to:
    cp 0
    jr nz,cg_rate
    ld b,149
cg_rate:
    ld a,c
IF P_FGEN
cg_hash_a:
ENDIF
cg_hash_slot:
    cp 0
    jr nz,cg_save
    ld a,l
cg_hash_to:
    cp 0
    jr nz,cg_save
    ld b,254
cg_save:
    ld a,b
cg_inline:
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    ld a,l
    ld (de),a
    inc de
    ld a,d
    cp (LIMIT - 1) / 256
    jr nc,cg_bound
cg_stored:
    pop bc
    ret
cg_bound:
    ld a,e
    cp (LIMIT - 2) & 255          ; la jugada siguiente (3 B) debe acabar antes de LIMIT
    jp nc,cpu_return
    jr cg_stored
IF P_FUT
; La jugada no llega a alfa: el hijo cortaria al entrar. Si no da jaque directo se guarda
; marcada en los bits de promocion: 7 = el hijo corta siempre; 6 = corta si la jugada se reduce.
cg_low6:
    ex af,af'
cg_mark6:
    ld a,0xc0                     ; 0xe0 para el rey si el nodo aun no tiene jugada legal
    jr cg_lowgo
cg_lowneg:
    ex af,af'
    ld a,(cg_fut+1)
    or a
    jr z,cg_mark6
cg_low7:
IF P_FUTDROP
    jr cg_drop
ELSE
    ld a,0xe0
    jr cg_lowgo
ENDIF
cg_low:
    ex af,af'
IF P_FUTDROP
cg_drop:
IF P_FGEN
cg_drop_their:
    ld a,0
ELSE
    ld a,(cg_their+1)
ENDIF
    sub c
    jr nc,cg_drop_abs
    neg
cg_drop_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(cg_mask+1)
    and (hl)
    call nz,cx_clear
    jr nz,cg_drop_check
IF P_REP
    ld a,(cx_repn)
    or a
    jr z,cg_dropped
    call cx_reptest
    jr nz,cg_drop_check
cg_dropped:
ENDIF
IF P_FGEN
    ld (cx_dropped),a
    ld l,c
    ld h,BH
    pop bc
    ret
ELSE
    set 5,(ix+S_STAGE)
    ld l,c                        ; el generador sigue el rayo desde HL
    ld h,BH
    jp cg_stored
ENDIF
cg_drop_check:
    ex af,af'
    jp cg_keep
ELSE
    ld a,0xe0
ENDIF
cg_lowgo:
    ld (cg_markv+1),a
    ld a,(cg_their+1)
    sub c
    jr nc,cg_low_abs
    neg
cg_low_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(cg_mask+1)
    and (hl)
    call nz,cx_clear
    jr nz,cg_low_keep
IF P_REP
    ld a,(cx_repn)
    or a
    jr z,cg_futile
    call cx_reptest
    jr z,cg_futile
ELSE
    jr cg_futile
ENDIF
cg_low_keep:
    ex af,af'
    jp cg_keep
cg_futile:
    ex af,af'
    ld b,a
    ld a,(cg_history+1)
    xor c
    ld l,a
    ld h,HISTORY / 256
    ld a,(hl)
    add a,b
    cp 220
    jr c,cg_marked
    ld a,3
cg_marked:
    ld b,a
    ld l,c
    ld h,BH
    ld a,(cg_slot+1)
cg_markv:
    or 0xe0
    ld c,a
    jp cg_save
ENDIF

cpu_castle:
    ld a,(ix+S_CHECK)
    or (ix+S_QUIET)
    ret nz
    ld a,(ix+S_CASTLE)
    bit 7,b
    jr z,cc_rights
    rrca
    rrca
cc_rights:
    and 3
    ret z
    push af
    bit 0,a
    jr z,cc_long
    ld a,1
    call cc_path
cc_long:
    pop af
    bit 1,a
    ld a,-1
    call nz,cc_path
    ret
cc_path:
    add a,c
    ld l,a
    ld a,(hl)
    or a
    ret nz
    push bc
    push de
    push hl
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    pop hl
    pop de
    pop bc
    ret z
    ld a,l
    sub c
    add a,l
    ld l,a
    ld a,(hl)
    or a
    ret nz
    push hl
    ld a,l
    cp c
    jr nc,cc_k
    dec l
    ld a,(hl)
    or a
    jr nz,cc_blocked
    dec l
    jr cc_rook
cc_k:
    inc l
cc_rook:
    ld a,(hl)
    xor b
    cp 4
    pop hl
    jp z,cg_quiet
    ret
cc_blocked:
    pop hl
    ret

