; Hot core of the color-split capture generator (qcap.inc).
; On Next (FAST_SEARCH) this block lives in 0-wait page 14 (0x3480..0x3DFF);
; Classic and SpectraNext include it inline right after qc_entry in XBASE.

IFDEF QCAP_IN_P14
    INCLUDE "src/board/qcap_mid.inc"
ENDIF

qc_start:
    ld a,(ix+S_KEY)
    ld l,a
    ld h,HASH / 256
    ld a,(hl)
    ld (cg_hash_slot+1),a
    inc h
    ld a,(hl)
    ld (cg_hash_to+1),a
    bit 7,(ix+S_COLOR)
    jr nz,qc_init_b
    ld a,(ix+S_EP)
    or a
    ld a,0x60
    jr z,qc_w_epok
    ld a,0x80
qc_w_epok:
    ld (qc_w_pchk+1),a
    ld a,(cpu_pieces)
    ld (qc_w_end+1),a
    ld b,0
    ld h,BH
    jp qc_w_loop

qc_init_b:
    ld a,(ix+S_EP)
    or a
    ld a,0xa0
    jr z,qc_b_epok
    ld a,0x80
qc_b_epok:
    ld (qc_b_pchk+1),a
    ld a,(cpu_pieces+1)
    add a,16
    ld (qc_b_end+1),a
    ld b,16
    ld h,BH
    jp qc_b_loop

qc_w_next:
    inc b
    ld a,b
qc_w_end:
    cp 0
    ret z
qc_w_loop:
    ld l,b
    ld c,(hl)
    ld l,c
    ld a,(hl)
    dec a
    jr nz,qc_w_notpawn
    ld a,c
qc_w_pchk:
    cp 0x60
    jr c,qc_w_pspec_tr
    sub 17
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wpcap
ELSE
    call m,qc_pcap
ENDIF
    inc l
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wpcap
ELSE
    call m,qc_pcap
ENDIF
    jr qc_w_next

qc_w_pspec_tr:
    jp qc_w_pspec

qc_w_notpawn:
    cp 6
    jr nc,qc_w_next               ; captured slot 0x22 gives 0x7f - 1 = 0x7e
    dec a
    jp z,qc_w_knight
    cp 4
    jp z,qc_w_king
    add a,2
    ld (cpu_kind),a
    ld a,b
    ld (cpu_slot),a
    ld b,0
    jp qc_sliders

qc_b_next:
    inc b
    ld a,b
qc_b_end:
    cp 0
    ret z
qc_b_loop:
    ld l,b
    ld c,(hl)
    ld l,c
    ld a,(hl)
    sub 0x81
    jr nz,qc_b_notpawn
    ld a,c
qc_b_pchk:
    cp 0xa0
    jr nc,qc_b_pspec_tr
    add a,15
    ld l,a
    ld a,(hl)
    dec a
    cp 6
IF P_FQCAP
    call c,qc_bpcap
ELSE
    call c,qc_pcap
ENDIF
    inc l
    inc l
    ld a,(hl)
    dec a
    cp 6
IF P_FQCAP
    call c,qc_bpcap
ELSE
    call c,qc_pcap
ENDIF
    jr qc_b_next

qc_b_pspec_tr:
    jp qc_b_pspec

qc_b_notpawn:
    cp 6
    jr nc,qc_b_next               ; captured slot 0x22 gives 0x7f - 0x81 = 0xfe
    dec a
    jp z,qc_b_knight
    cp 4
    jp z,qc_b_king
    add a,2
    ld (cpu_kind),a
    ld a,b
    ld (cpu_slot),a
    ld b,0x80

qc_sliders:
    ld a,(cpu_kind)
    cp 4
    jr z,qc_s_ortho
    ld l,c
qc_d0_s:
    ld a,l
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr z,qc_d0_s
    xor b
    jp p,qc_d1
    cp 0xff
    call nz,cg_capture
qc_d1:
    ld l,c
qc_d1_s:
    ld a,l
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr z,qc_d1_s
    xor b
    jp p,qc_d2
    cp 0xff
    call nz,cg_capture
qc_d2:
    ld l,c
qc_d2_s:
    ld a,l
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr z,qc_d2_s
    xor b
    jp p,qc_d3
    cp 0xff
    call nz,cg_capture
qc_d3:
    ld l,c
qc_d3_s:
    ld a,l
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr z,qc_d3_s
    xor b
    jp p,qc_d3_end
    cp 0xff
    call nz,cg_capture
qc_d3_end:
    ld a,(cpu_kind)
    cp 3
    jr z,qc_s_done
qc_s_ortho:
    ld l,c
qc_l0_s:
    ld a,l
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr z,qc_l0_s
    xor b
    jp p,qc_l1
    cp 0xff
    call nz,cg_capture
qc_l1:
    ld l,c
IF P_FQCAP
    xor a
qc_l1_s:
    dec l
    or (hl)
    jr z,qc_l1_s
ELSE
qc_l1_s:
    dec l
    ld a,(hl)
    or a
    jr z,qc_l1_s
ENDIF
    xor b
    jp p,qc_l2
    cp 0xff
    call nz,cg_capture
qc_l2:
    ld l,c
IF P_FQCAP
    xor a
qc_l2_s:
    inc l
    or (hl)
    jr z,qc_l2_s
ELSE
qc_l2_s:
    inc l
    ld a,(hl)
    or a
    jr z,qc_l2_s
ENDIF
    xor b
    jp p,qc_l3
    cp 0xff
    call nz,cg_capture
qc_l3:
    ld l,c
qc_l3_s:
    ld a,l
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr z,qc_l3_s
    xor b
    jp p,qc_s_done
    cp 0xff
    call nz,cg_capture
qc_s_done:
    ld a,(cpu_slot)
    ld b,a
    bit 4,b
    jp z,qc_w_next
    jp qc_b_next

IF P_FQCAP
qc_bpcap:
    inc a
    jr qc_pneed
qc_wpcap:
    and 7
qc_pneed:
    cp 0
    ret c
    add a,a
    add a,a
    add a,a
    add a,a
    add a,151
    push bc
    ld c,b
    ld b,a
    jp cg_rate
ELSE
qc_b_nhit:
    ret m
    cp 0x7f
    ret z
    jr qc_ncap
qc_b_khit:
    ret m
    cp 0x7f
    ret z
    jr qc_kcap

qc_pcap:
    ld a,1
    jr qc_cap_go
qc_ncap:
    ld a,2
    jr qc_cap_go
qc_kcap:
    ld a,6
qc_cap_go:
    ld (cpu_kind),a
    ld a,b
    ld (cpu_slot),a
    ld a,(hl)
    jp cg_capture
ENDIF
qc_end:
