; The last move may have attacked a piece. Order its evasions
; before reducing this ply, even if they lose square-table points.
IF P_FGEN
cg_piece_pst:
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld l,a
    ld h,cw_fast / 256
    ld a,(hl)
    ld (cg_rank+1),a
    inc l
    push hl
    ld h,BH+1
    ld l,c
    xor (hl)
    pop hl
    ld h,(hl)
    ld l,a
    ld a,h
    ld (cg_page+1),a
    ld a,(hl)
ELSE
cg_table:
    push af
    ld a,h
    ld (cg_page+1),a
    ld a,l
    and 0xc0
    bit 7,b
    jr z,cg_base
    xor 0x38
cg_base:
    xor 0x24                      ; el mapa difiere en 0x24 del orden de las tablas
    ld (cg_rank+1),a
    pop af
ENDIF
cg_prioritize:
    sub 32
    ld (cg_prior+1),a
    ld a,(cpu_kind)
    dec a
    ret z
cg_pto:
    ld a,0                        ; destino de la ultima jugada rival
    sub c
    jr nc,cg_delta
    neg
cg_delta:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(hl)
cg_pmask:
    and 0                         ; tipo de esa pieza
    ret z
    ld hl,cg_prior+1
    ld a,(hl)
    sub 15
    ld (hl),a
    ld a,15                       ; A = premio en todas las salidas: las demas devuelven 0
    ret

; Count a pawn push on ranks four through seven only after checking
; all three files in front of it. Ignore enemy pawns already passed.
IF P_PASO
cf_pass:
    ld a,(ix+S_PUT)
    and 7
    dec a
    ret nz
    ld l,(ix+S_TO)
    ld h,BH
    ld a,l
    ld b,-16
    bit 7,(ix+S_COLOR)
    jr z,cf_pushed
    cpl
    ld b,16
cf_pushed:
    and 0xf0
    cp 0x90
    ret nc
    ld a,(ix+FRAME+S_COLOR)
    inc a
    ld c,a
cf_scan:
    ld a,l
    add a,b
    ld l,a
    ld a,(hl)
    cp 0x7f
    jr z,cf_advance
    cp c
    ret z
    dec l
    ld a,(hl)
    cp c
    ret z
    inc l
    inc l
    ld a,(hl)
    cp c
    ret z
    dec l
    jr cf_scan
cf_advance:
    ld hl,5
    ld a,(cpu_mass)
    cp 14
    jr nc,cf_done
    add hl,hl
cf_done:
    add hl,de
    ex de,hl
    ret
ENDIF

cg_store:
    push bc
    jp cg_inline
