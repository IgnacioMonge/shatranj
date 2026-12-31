; Dedicated check-evasion generator + staged TT move + single-check ct_pin fast path.
; Lives in XBASE (0 B in Next FAST_SEARCH and 0 B added to Classic 0x2000..0x2D00).

cx_ev_entry:
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,cx_ev_nostage
ENDIF
    ld a,(ix+S_PLY)
    or a
    jr z,cx_ev_nostage
    ld l,(ix+S_FIRST)
    ld h,(ix+S_FIRST+1)
    ld (ix+S_BEST),l
    ld (ix+S_BEST+1),h
    ld l,(ix+S_KEY)
    ld h,HASH / 256
    ld b,(hl)
    inc h
    ld c,(hl)
    ld a,c
    or a
    jr z,cx_ev_nostage
    call cx_valid
    jr nz,cx_ev_nostage
    set 0,(ix+S_STAGE)
    ld (ix+S_HMOVE),b
    ld (ix+S_HMOVE+1),c
    ld a,254
    call cx_try_move
    jp c,cn_cut

cx_ev_nostage:
    xor a
    ld (cx_mode),a
    ld a,(ix+S_CHECK)
    dec a
    jr nz,cx_ev_known
IF P_NNC == 0
    ld a,(ix+S_PLY)
    or a
    jp nz,cx_ev_legacy
ENDIF
    call cpu_generate
    jp cn_listed

cx_ev_known:
    ld e,a
    xor a
    ld (eva_double),a
    ld (eva_nblock),a
    ld a,e
    sra a
    jr nc,cx_ev_slider
    ld a,(ix+S_TO-FRAME)
    ld (eva_checker),a
    jr cx_ev_single

cx_ev_slider:
    push af
    call cx_ev_incstamp
    ld c,b                        ; C = stamp
    pop af
    ld b,a                        ; B = signed step from king toward checker
    ld de,eva_blocks
    ld l,(ix+S_KING)
cx_ev_walk:
    ld a,l
    add a,b
    ld l,a
    ld h,BH
    ld a,(hl)
    or a
    jr nz,cx_ev_hit
    ld h,MARK / 256
    ld (hl),c
    ld a,l
    ld (de),a
    inc de
    jr cx_ev_walk
cx_ev_hit:
    ld a,l
    ld (eva_checker),a
    or a
    ld hl,eva_blocks
    ex de,hl
    sbc hl,de
    ld a,l
    ld (eva_nblock),a
    ld a,(eva_checker)
    cp (ix+S_TO-FRAME)
    jr z,cx_ev_single
    ld c,(ix+S_KING)
    ld d,(ix+FRAME+S_COLOR)
    call eva_test_direct
    jr nz,cx_ev_single
    ld a,1
    ld (eva_double),a
    jr cx_ev_gen

cx_ev_single:
    set 6,(ix+S_STAGE)

cx_ev_gen:
    ld hl,eva_piece
    ld (cg_full_hl+1),hl
    call cpu_generate
    ld hl,gx_full_piece
    ld (cg_full_hl+1),hl
    jp cn_listed

; Inputs: C = (ix+S_KING), D = (ix+FRAME+S_COLOR). Returns Z if (ix+S_TO-FRAME) also attacks C.
eva_test_direct:
    ld a,(ix+S_TO-FRAME)
    sub c
    ld e,a
    jr nc,eva_td_abs
    neg
eva_td_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(hl)
    or a
    jr z,eva_td_no
    ld b,a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,cpu_entry / 256
    ld a,(hl)
    and b
    jr z,eva_td_no
    cp 4
    ret z
    jp nc,ck_ray
    ld a,e
    xor d
    and 0x80
    ret
eva_td_no:
    or 1
    ret

; Called via cg_tactical: A = cpu_kind (1..6), B = color, C = origin, H = BH, DE = cursor.
eva_piece:
    cp 6
    jp z,gfp_prep
    ld l,a
    ld a,(eva_double)
    or a
    jp nz,cg_next
    ld a,l
    dec a
    jr z,eva_pawn
    dec a
    jp z,eva_knight

eva_slider:
    ld a,(cpu_kind)
    add a,ck_type-cpu_entry
    ld l,a
    ld h,cpu_entry / 256
    ld a,(hl)
    ld (eva_pmask),a
    ld a,(eva_checker)
    call eva_ray_test
    jr nz,eva_s_blocks
    ld a,(hl)
    call cg_capture
eva_s_blocks:
    ld a,(eva_nblock)
    or a
    jp z,cg_next
    xor a
    ld (eva_qinit),a
    ld a,(eva_nblock)
    ld hl,eva_blocks
eva_s_loop:
    push af
    push hl
    ld a,(hl)
    ld (eva_target),a
    call eva_ray_test
    jr nz,eva_s_next
    ld a,(eva_qinit)
    or a
    call z,eva_quiet_setup
    ld a,(eva_target)
    ld l,a
    ld h,BH
    call cg_quiet
eva_s_next:
    pop hl
    pop af
    inc hl
    dec a
    jr nz,eva_s_loop
    jp cg_next

eva_pawn:
    ld a,-16
    bit 7,b
    jr z,eva_p_up
    neg
eva_p_up:
    ld (eva_pdir+1),a
    add a,c
    ld l,a
    dec l
    ld a,(eva_checker)
    cp l
    jr z,eva_p_cap1
    ld a,(ix+S_EP)
    cp l
    jr nz,eva_p_chk2
eva_p_cap1:
    ld h,BH
    call cg_take
eva_p_chk2:
    inc l
    inc l
    ld a,(eva_checker)
    cp l
    jr z,eva_p_cap2
    ld a,(ix+S_EP)
    cp l
    jr nz,eva_p_quiet
eva_p_cap2:
    ld h,BH
    call cg_take
eva_p_quiet:
    ld a,(eva_nblock)
    or a
    jp z,cg_next
    dec l
    ld h,BH
    ld a,(hl)
    or a
    jp nz,cg_next
    ld a,l
    ld (eva_target),a
    ld h,MARK / 256
    ld a,(hl)
    ld hl,cx_stamp
    cp (hl)
    jr nz,eva_p_dbl
    ld a,(eva_target)
    ld l,a
    and 0xf0
    cp 0x40
    jr z,eva_p_promo
    cp 0xb0
    jr z,eva_p_promo
    call eva_quiet_setup
    ld a,(eva_target)
    ld l,a
    ld h,BH
    call cg_quiet
    jp cg_next
eva_p_promo:
    ld h,BH
    call cg_choices
    jp cg_next
eva_p_dbl:
    ld a,c
    bit 7,b
    jr z,eva_p_home
    cpl
eva_p_home:
    and 0xf0
    cp 0xa0
    jp nz,cg_next
    ld a,(eva_target)
eva_pdir:
    add a,0
    ld l,a
    ld h,BH
    ld a,(hl)
    or a
    jp nz,cg_next
    ld a,l
    ld (eva_target),a
    ld h,MARK / 256
    ld a,(hl)
    ld hl,cx_stamp
    cp (hl)
    jp nz,cg_next
    call eva_quiet_setup
    ld a,(eva_target)
    ld l,a
    ld h,BH
    call cg_quiet
    jp cg_next

eva_knight:
    ld a,(eva_checker)
    sub c
    jr nc,eva_k_abs
    neg
eva_k_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    bit 2,(hl)
    jr z,eva_k_blocks
    ld a,(eva_checker)
    ld l,a
    ld h,BH
    ld a,(hl)
    call cg_capture
eva_k_blocks:
    ld a,(eva_nblock)
    or a
    jp z,cg_next
    xor a
    ld (eva_qinit),a
    ld a,(eva_nblock)
    ld hl,eva_blocks
eva_k_loop:
    push af
    push hl
    ld a,(hl)
    ld (eva_target),a
    sub c
    jr nc,eva_k_babs
    neg
eva_k_babs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    bit 2,(hl)
    jr z,eva_k_next
    ld a,(eva_qinit)
    or a
    call z,eva_quiet_setup
    ld a,(eva_target)
    ld l,a
    ld h,BH
    call cg_quiet
eva_k_next:
    pop hl
    pop af
    inc hl
    dec a
    jr nz,eva_k_loop
    jp cg_next

eva_quiet_setup:
    ld a,(cpu_kind)
    add a,ck_type-cpu_entry
    ld l,a
    ld h,cpu_entry / 256
    ld a,(hl)
    ld (cg_mask+1),a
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
    ld a,1
    ld (eva_qinit),a
    ret

; Inputs: C = origin, A = target, (eva_pmask) = pmask.
; Returns Z if clear ray from C to target; H = BH, L = target. Preserves BC, DE.
eva_ray_test:
    push bc
    push de
    ld d,a
    sub c
    ld e,a
    jr nc,eva_rt_abs
    neg
eva_rt_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(eva_pmask)
    and (hl)
    jr z,eva_rt_no
    ld a,(hl)
    rlca
    rlca
    and 3
    jr z,eva_rt_step
    add a,13
eva_rt_step:
    inc a
    bit 7,e
    jr z,eva_rt_fwd
    neg
eva_rt_fwd:
    ld e,a
    ld h,BH
    ld l,c
eva_rt_walk:
    ld a,l
    add a,e
    ld l,a
    cp d
    jr z,eva_rt_done
    ld a,(hl)
    or a
    jr z,eva_rt_walk
eva_rt_done:
    pop de
    pop bc
    ret
eva_rt_no:
    or 1
    pop de
    pop bc
    ret

; Scratch live only during cx_ev_nostage..cg_full (non-reentrant).
IF P_FNODE && P_NNC == 0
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
eva_checker: defb 0
eva_nblock:  defb 0
eva_double:  defb 0
eva_qinit:   defb 0
eva_pmask:   defb 0
eva_target:  defb 0
eva_blocks:  defs 8
eva_end:
