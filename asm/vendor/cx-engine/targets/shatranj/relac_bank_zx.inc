IFDEF RELAC_BANK13
; Copy one relac.inc phase from Classic divMMC Bank 13 (0x343A..0x3D8D) into TT
; (wiped later by cx_begin). Runs in XBASE (0x9000+) with RAM stack at TT+0x500.
; Under linked firmware/THINK (I == 0xFE), interrupts stay enabled across LDIR
; and ev_rel_bank (CLASSIC_THINK_VARS - 1) lets resume restore Bank 13 on pause.
ev_rel_bank EQU DIVMMC_GAME_SP - 3
ev_fetch_relac:
    call ce_unpack
    pop bc
    ld (ev_rel_ret),bc
    pop hl
    ld bc,RELAC_MAX
    ld de,TT
    ld a,i
    cp 0xfe
    jr nz,ev_rel_di
    ld (ev_rel_sp),sp
    ld sp,TT+0x500
    ld a,0x8d
    ld (ev_rel_bank),a
    out (0xe3),a
    ldir
    ld a,0x8e
    ld (ev_rel_bank),a
    out (0xe3),a
    ld sp,(ev_rel_sp)
    jr ev_rel_done
ev_rel_di:
    di
    ld (ev_rel_sp),sp
    ld sp,TT+0x500
    ld a,0x8d
    out (0xe3),a
    ldir
    ld a,0x8e
    out (0xe3),a
    ld sp,(ev_rel_sp)
    ei
ev_rel_done:
    ld hl,TT
    push hl
    ld hl,(ev_rel_ret)
    jp (hl)
ev_rel_sp:
    defw 0
ev_rel_ret:
    defw 0
ELSE
; Copy one relac.inc phase from SpectraNext OVL page tail (Page A 0x16AC..0x1FFF)
; into TT (wiped later by cx_begin). Runs in XBASE (0x9000+) with RAM stack at
; TT+0x500 and EI enabled across ldir; SPXN_WIN_A tracks active Page A so THINK
; pause/resume restores relac_page seamlessly, while DI wraps only SETPAGEA (0x3E33).
ASSERT (er_mg / 256) < (er_eg / 256) && (er_eg / 256) < (er_fin / 256)
ev_fetch_relac:
    call ce_unpack
    pop bc
    ld (ev_rel_ret),bc
    pop hl
    ld (ev_rel_src),hl
    ld (ev_rel_sp),sp
    ld sp,TT+0x500
ev_rel_page_op:
    ld a,0xd1
    call ev_rel_switch
    ld hl,(ev_rel_src)
    ld a,h
    cp er_eg / 256
    ld bc,760
    jr nc,ev_rel_len
    ld bc,868
ev_rel_len:
    ld de,TT
    ldir
ev_rel_p1_op:
    ld a,0xc4
    call ev_rel_switch
    ld sp,(ev_rel_sp)
    ld hl,TT
    push hl
    ld hl,(ev_rel_ret)
    jp (hl)
ev_rel_switch:
    push ix
    push iy
    ld (SPXN_WIN_A),a
    di
    call 0x3e33
    ei
    or a
    pop iy
    pop ix
    ret
ev_rel_sp:
    defw 0
ev_rel_ret:
    defw 0
ev_rel_src:
    defw 0
ENDIF
