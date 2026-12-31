; Fast color-split capture generator (cx_mode 1 and 2) plus high-need (>= 216)
; zero-move filter. Replaces gx_quick_ex and cg_fast_pawn when P_QCAP=1.
; Cold entry and infrequent pieces stay in XBASE; hot loops live in qcap_hot.inc
; (0-wait page 14 FAST_SEARCH on Next, inline below qc_entry elsewhere).

qc_w_pspec:
    ld a,b
    ld (cpu_slot),a
    ld b,0
    ld a,c
    sub 16
    ld l,a
    jp qc_pspec_go

qc_b_pspec:
    ld a,b
    ld (cpu_slot),a
    ld b,0x80
    ld a,c
    add a,16
    ld l,a

qc_pspec_go:
    ld a,1
    ld (cpu_kind),a
    ld a,(hl)
    or a
    jr nz,qc_pspec_diag
    ld a,l
    and 0xf0
    cp 0x40
    jr z,qc_pspec_pro
    cp 0xb0
    jr nz,qc_pspec_diag
qc_pspec_pro:
    call cg_choices
qc_pspec_diag:
    dec l
    call cg_take
    inc l
    inc l
    call cg_take
    ld a,(cpu_slot)
    ld b,a
    bit 4,b
    jp z,qc_w_next
    jp qc_b_next

qc_w_king:
    ld a,c
    add a,-17
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    ld l,c
    dec l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    inc l
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    ld a,c
    add a,15
    ld l,a
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    inc l
    ld a,(hl)
    or a
IF P_FQCAP
    call m,qc_wkcap
ELSE
    call m,qc_kcap
ENDIF
    jp qc_w_next

qc_b_king:
    ld a,c
    add a,-17
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    ld l,c
    dec l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    inc l
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    ld a,c
    add a,15
    ld l,a
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    inc l
    ld a,(hl)
IF P_FQCAP
    dec a
    cp 6
    call c,qc_bkcap
ELSE
    or a
    call nz,qc_b_khit
ENDIF
    jp qc_b_next

IF P_FQCAP
qc_bkcap:
    inc a
    jr qc_kneed
qc_wkcap:
    and 7
qc_kneed:
    cp 0
    ret c
    add a,a
    add a,a
    add a,a
    add a,a
    add a,146
    push bc
    ld c,b
    ld b,a
    jp cg_rate
ENDIF

IFNDEF QCAP_IN_P14
    INCLUDE "src/board/qcap_mid.inc"
ENDIF
IFDEF FAST_SEARCH
IFNDEF QCAP_IN_P14
    jp qc_start
ENDIF
ELSE
    INCLUDE "src/board/qcap_hot.inc"
ENDIF
