; A new check requires a direct hit, an exposed ray, or a compound move.
; For the initial board and castling/en passant use the full attack test.
IF P_FTRY
ck_flagged:
    dec a
IF P_FNODE
    jp nz,ck_root_chk
ELSE
    jp nz,cpu_attacked            ; raiz: ataque completo
ENDIF
ck_dmiss:
    inc a                         ; tras el pase no hay jaque
    ret
ck_special:
    ld a,(ix+S_FLAGS)
    or a
    jr nz,ck_flagged
IF P_FNODE
    jp ck_root_chk
ELSE
    jp cpu_attacked
ENDIF
cpu_king_in_check:
    ld a,(ix+S_FLAGS)
    or (ix+S_SPEC-FRAME)
    jr nz,ck_special
ELSE
ck_flagged:
    dec a
IF P_FNODE
    jp nz,ck_root_chk            ; raiz: ataque completo
ELSE
    jp nz,cpu_attacked            ; raiz: ataque completo
ENDIF
ck_dmiss:
    inc a                         ; tras el pase no hay jaque
    ret
cpu_king_in_check:
    ld a,(ix+S_FLAGS)
    or a
    jr nz,ck_flagged
    ld a,(ix+S_SPEC-FRAME)
    or a
IF P_FNODE
    jp nz,ck_root_chk
ELSE
    jp nz,cpu_attacked
ENDIF
ENDIF
    ld a,(ix+S_FROM-FRAME)
    sub c
    ld e,a
    jr nc,ck_kabs
    neg
ck_kabs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld b,(hl)
    bit 5,b
    jr z,ck_direct
    call ck_slider
    ret z
ck_direct:
    ld a,(ix+S_TO-FRAME)
    sub c
    ld e,a
    jr nc,ck_dabs
    neg
ck_dabs:                          ; ck_line aqui mismo: si no hay linea, no hay jaque
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(hl)
    or a
    jr z,ck_dmiss
    ld b,a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,cpu_entry / 256
    ld a,(hl)
    and b
    jr z,ck_dmiss
    cp 4                         ; knight
    jp z,ck_jump
    jp nc,ck_slider              ; bishop, rook or queen
    ld a,e                       ; white attacks towards lower mailbox addresses
    xor d
    and 0x80
    ret nz
    jp ck_jump

