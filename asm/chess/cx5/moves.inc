; Generadores desenrollados por direccion.
; gx_full_piece: un peon bloqueado solo prueba sus capturas, sin preparar tablas.
; gx_quick_ex: solo capturas. gx_full_steps: capturas y tranquilas. Mismo orden que las tablas de pasos.
; A = tipo de pieza, B = color, C = origen, H = BH, DE = cursor de la lista.
; Los pasos sueltos de rey y caballo comparten gx_one y gx_hit. Las lineas no: alli costaria mas ciclos.
gx_full_piece:
    cp 1
    jr nz,gfp_prep
    ld a,c
    sub 16
    bit 7,b
    jr z,gfp_fwd
    add a,32
gfp_fwd:
    ld l,a
    ld a,(hl)
    or a
    jp nz,cg_diag
    inc a
gfp_prep:
    add a,ck_type & 255
    ld l,a
    jp cg_rank_body

; Un paso suelto a HL: casilla vacia, tranquila; pieza rival, captura; propia o borde, nada.
gx_one:
    ld a,(hl)
    or a
    jp z,cg_quiet
; Lo mismo con la casilla ocupada y su pieza en A.
gx_hit:
    xor b
    ret p
    cp 0xff
    ret z
    jp cg_capture

IF P_QCAP=0
gx_quick_ex:
    cp 1
    jp z,cg_fast_pawn
    cp 2
    jp z,gqx_knights
    cp 6
    jp z,gqx_kings
    cp 4
    jr z,gqx_ortho
    ld l,c
gqx_diag0_s:
    ld a,l
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr z,gqx_diag0_s
    xor b
    jp p,gqx_diag1
    cp 0xff
    call nz,cg_capture
gqx_diag1:
    ld l,c
gqx_diag1_s:
    ld a,l
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr z,gqx_diag1_s
    xor b
    jp p,gqx_diag2
    cp 0xff
    call nz,cg_capture
gqx_diag2:
    ld l,c
gqx_diag2_s:
    ld a,l
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr z,gqx_diag2_s
    xor b
    jp p,gqx_diag3
    cp 0xff
    call nz,cg_capture
gqx_diag3:
    ld l,c
gqx_diag3_s:
    ld a,l
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr z,gqx_diag3_s
    xor b
    jp p,gqx_diag_end
    cp 0xff
    call nz,cg_capture
gqx_diag_end:
    ld a,(cpu_kind)
    cp 3
    jr z,gqx_line3_end
gqx_ortho:
    ld l,c
gqx_line0_s:
    ld a,l
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr z,gqx_line0_s
    xor b
    jp p,gqx_line1
    cp 0xff
    call nz,cg_capture
gqx_line1:
    ld l,c
gqx_line1_s:
    dec l
    ld a,(hl)
    or a
    jr z,gqx_line1_s
    xor b
    jp p,gqx_line2
    cp 0xff
    call nz,cg_capture
gqx_line2:
    ld l,c
gqx_line2_s:
    inc l
    ld a,(hl)
    or a
    jr z,gqx_line2_s
    xor b
    jp p,gqx_line3
    cp 0xff
    call nz,cg_capture
gqx_line3:
    ld l,c
gqx_line3_s:
    ld a,l
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr z,gqx_line3_s
    xor b
    jp p,gqx_line3_end
    cp 0xff
    call nz,cg_capture
gqx_line3_end:
    jp cg_next

gqx_knights:
    ld a,c
    add a,-33
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit                ; conserva L: la pareja esta a dos casillas
    inc l
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    ld a,c
    add a,-18
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    ld a,c
    add a,-14
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    ld a,c
    add a,14
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    ld a,c
    add a,18
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    ld a,c
    add a,31
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    inc l
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    jp cg_next

gqx_kings:
    ld a,c
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    ld l,c
    dec l
    ld a,(hl)
    or a
    call nz,gx_hit
    inc l
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    ld a,c
    add a,15
    ld l,a
    ld a,(hl)
    or a
    call nz,gx_hit
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    inc l
    ld a,(hl)
    or a
    call nz,gx_hit
    jp cg_next
ENDIF

gx_full_steps:
    cp 2
    jp z,gfs_knights
    cp 6
    jp z,gfs_kings
    cp 4
    jr z,gfs_rooks
    ld a,c
gfs_d0_step:
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr nz,gfs_d0_occ
    call cg_quiet
    ld a,l
    jr gfs_d0_step
gfs_d0_occ:
    xor b
    jp p,gfs_d1
    cp 0xff
    call nz,cg_capture
gfs_d1:
    ld a,c
gfs_d1_step:
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr nz,gfs_d1_occ
    call cg_quiet
    ld a,l
    jr gfs_d1_step
gfs_d1_occ:
    xor b
    jp p,gfs_d2
    cp 0xff
    call nz,cg_capture
gfs_d2:
    ld a,c
gfs_d2_step:
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr nz,gfs_d2_occ
    call cg_quiet
    ld a,l
    jr gfs_d2_step
gfs_d2_occ:
    xor b
    jp p,gfs_d3
    cp 0xff
    call nz,cg_capture
gfs_d3:
    ld a,c
gfs_d3_step:
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr nz,gfs_d3_occ
    call cg_quiet
    ld a,l
    jr gfs_d3_step
gfs_d3_occ:
    xor b
    jp p,gfs_d3_end
    cp 0xff
    call nz,cg_capture
gfs_d3_end:
    ld a,(cpu_kind)
    cp 3
    jr z,gfs_l3_end
gfs_rooks:
    ld a,c
gfs_l0_step:
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr nz,gfs_l0_occ
    call cg_quiet
    ld a,l
    jr gfs_l0_step
gfs_l0_occ:
    xor b
    jp p,gfs_l1
    cp 0xff
    call nz,cg_capture
gfs_l1:
    ld l,c
gfs_l1_step:
    dec l
    ld a,(hl)
    or a
    jr nz,gfs_l1_occ
    call cg_quiet
    jr gfs_l1_step
gfs_l1_occ:
    xor b
    jp p,gfs_l2
    cp 0xff
    call nz,cg_capture
gfs_l2:
    ld l,c
gfs_l2_step:
    inc l
    ld a,(hl)
    or a
    jr nz,gfs_l2_occ
    call cg_quiet
    jr gfs_l2_step
gfs_l2_occ:
    xor b
    jp p,gfs_l3
    cp 0xff
    call nz,cg_capture
gfs_l3:
    ld a,c
gfs_l3_step:
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr nz,gfs_l3_occ
    call cg_quiet
    ld a,l
    jr gfs_l3_step
gfs_l3_occ:
    xor b
    jp p,gfs_l3_end
    cp 0xff
    call nz,cg_capture
gfs_l3_end:
    jp cg_next

gfs_kings:
    ld a,c
    add a,-17
    ld l,a
    call gx_row3
    ld l,c
    dec l
    call gx_one
    inc l
    inc l
    call gx_one
    ld a,c
    add a,15
    ld l,a
    call gx_row3
    jp cg_next
gx_row3:
    call gx_one
    inc l
    call gx_one
    inc l
    jp gx_one
