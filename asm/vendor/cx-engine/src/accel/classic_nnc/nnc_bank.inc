; Inner loops of nnc.inc. They run in every bank of the net, from the upper halves of its tables' pages, at the same
; address in all of them. tools/build_engine.py takes these six pieces out of the image and puts them in each bank.
MACRO NNC_PIECE_END last
    ASSERT $ <= last
IF NNC_AVOID_TRAP
    ASSERT last <= 0x3d00 || last > 0x3e80   ; a fetch at 0x3D00..0x3DFF maps the divMMC
ENDIF
    defs last-$
    DEPHASE
ENDM

; Eight units of a view without scoring (intermediate plies of nn_down).
; Same inputs as NNC_QUIET (except D' and BC' are unused).
MACRO NNC_QUIET_ACC
    ld a,(de)
    inc e
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    exx
    ld (hl),a
    inc l
    exx
    inc h
ENDM

MACRO NNC_QUIET_ACC_LAST
    ld a,(de)
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    exx
    ld (hl),a
    exx
ENDM

; The same with a victim: HL' = its weights, DE' = accumulators here (IY untouched).
MACRO NNC_TAKE_ACC
    ld a,(de)
    inc e
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    inc h
    exx
    sub (hl)
    ld (de),a
    inc h
    inc e
    exx
ENDM

    PHASE NNC_PT * 256 + 0xb0
nnc_take_acc:
    call nnc_tacc4
nnc_tacc4:
REPT 4
    NNC_TAKE_ACC
ENDR
    ret
nr_side:
    and 8                         ; set on files e-h of the mailbox
    ret z
    ld a,(NNC_MIRROR)
    ret
nc_st:
    ld de,(NNC_CRC)               ; the exporter leaves here, in the last bank of a net, a CRC of all its banks
    ld hl,(NNC_LOW + 2)           ; L = mir_w (0/7), H = 0x70|mir_b
    add hl,de
    ex de,hl
IF NNC_CACHE == 1
    ld hl,0
    ld (nnc_ok),hl                ; clears nnc_ok and nnc_zk
ENDIF
    ret
    NNC_PIECE_END NNC_PT * 256 + 0x100

; Eight units of a view. HL = weights' page, B = arrival, C = departure, DE = accumulators above;
; HL' = accumulators here, D' = output table, BC' = sum.
MACRO NNC_QUIET
LOCAL nq_neg
    ld a,(de)
    inc e
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    exx
    ld (hl),a
    jp m,nq_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jr nc,nq_neg
    inc b
nq_neg:
    inc l
    inc d
    exx
    inc h
ENDM

MACRO NNC_QUIET_JP
LOCAL nq_neg
    ld a,(de)
    inc e
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    exx
    ld (hl),a
    jp m,nq_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jp nc,nq_neg
    inc b
nq_neg:
    inc l
    inc d
    exx
    inc h
ENDM

MACRO NNC_QUIET_LAST
LOCAL nq_neg
    ld a,(de)
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    exx
    ld (hl),a
    jp m,nq_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jp nc,nq_neg
    inc b
nq_neg:
    exx
ENDM

    PHASE NNC_PT * 256 + 0x190
nnc_quiet:
    NNC_QUIET_JP
    NNC_QUIET
    NNC_QUIET
    jp nnc_quiet3
ns_view:
    ld d,NNC_PT
ns_unit:
    ld a,(hl)
    or a
    jp m,ns_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jr nc,ns_neg
    inc b
ns_neg:
    inc d
    inc l
    ld a,l
    and 7
    jr nz,ns_unit
    ret
nn_kind:
    rlca
    or 0x80
    ld l,a
    ld h,NNC_LOW / 256
    ld c,(hl)
    inc h
    ld b,(hl)
    inc h
    ld a,(hl)
    ld h,a
    ret
nn_neg:
    xor a
    sub c
    ld c,a
    sbc a,a
    sub b
    ld b,a
    ret
    NNC_PIECE_END NNC_PT * 256 + 0x200
    PHASE NNC_PT * 256 + 0x290
nnc_quiet3:
REPT 4
    NNC_QUIET_JP
ENDR
    NNC_QUIET_LAST
    ret
    NNC_PIECE_END NNC_PT * 256 + 0x300

    PHASE NNC_PT * 256 + 0x380
nnc_quiet_acc:
REPT 7
    NNC_QUIET_ACC
ENDR
    NNC_QUIET_ACC_LAST
    ret
nr_low:
    ld hl,NNC_LOW + 2
    ld b,12
nr_llp:
    ld a,(hl)
    and 0xf8
    or e
    ld (hl),a
    inc l
    ld c,e
    ld e,d
    ld d,c
    djnz nr_llp
    ld a,d
    xor e
    xor 0xf0
    ret
np_view:                          ; HL = weights, BC = accumulators
    ld a,(bc)
    xor d
    add a,(hl)
    xor d
    ld (bc),a
    inc h
    inc c
    ld a,c
    and 7
    jr nz,np_view
    ret
    NNC_PIECE_END NNC_PT * 256 + 0x3f8

; The same with a victim: HL' = its weights, IY = accumulators here.
MACRO NNC_TAKE unit
LOCAL nc_neg
    ld a,(de)
    inc e
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    inc h
    exx
    sub (hl)
    ld (iy+unit),a
    jp m,nc_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jr nc,nc_neg
    inc b
nc_neg:
    inc h
    inc d
    exx
ENDM

MACRO NNC_TAKE_JP unit
LOCAL nc_neg
    ld a,(de)
    inc e
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    inc h
    exx
    sub (hl)
    ld (iy+unit),a
    jp m,nc_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jp nc,nc_neg
    inc b
nc_neg:
    inc h
    inc d
    exx
ENDM

MACRO NNC_TAKE_LAST unit
LOCAL nc_neg
    ld a,(de)
    ld l,c
    sub (hl)
    ld l,b
    add a,(hl)
    exx
    sub (hl)
    ld (iy+unit),a
    jp m,nc_neg
    ld e,a
    ld a,(de)
    add a,c
    ld c,a
    jr nc,nc_neg
    inc b
nc_neg:
    exx
ENDM

    PHASE NNC_PT * 256 + 0x680
nnc_take:
    NNC_TAKE 0
    NNC_TAKE 1
    NNC_TAKE 2
    NNC_TAKE 3
    NNC_TAKE 4
    jp nnc_take5
    NNC_PIECE_END NNC_PT * 256 + 0x700
    PHASE NNC_PT * 256 + 0x780
nnc_take5:
    NNC_TAKE_JP 5
    NNC_TAKE_JP 6
    NNC_TAKE_LAST 7
    ret
nr_init:
    ld hl,NNC_BIAS
    ld de,NNC_ACC * 256 + 0x80
    ld bc,8
    ldir
    ld l,NNC_BIAS & 255
    ld de,NNC_ACC * 256 + 0x180
    ld c,8
    ldir
    ld de,nnc_par
    ld c,NNC_PARS
    ldir
    ld a,(ix+S_KING)              ; each view is mirrored by the side its king stands on
    ld b,(ix+S_THEIR)
    bit 7,(ix+S_COLOR)
    jr z,nr_white
    ld c,a
    ld a,b
    ld b,c
nr_white:
    call nr_side
    ld e,a
    ld a,b
    call nr_side
    ld d,a
    jp nr_low
    NNC_PIECE_END NNC_PT * 256 + 0x800
