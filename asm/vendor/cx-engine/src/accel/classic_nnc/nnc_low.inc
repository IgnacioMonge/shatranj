; Knight/bishop helpers of nnc_threats and lazy QS Zobrist helper (nnc.inc), in the hole below coords.inc.
nt_knight:
    exx
    ld hl,nt_koff
    ld b,8
nt_klp:
    ld a,(hl)
    inc hl
    exx
    add a,c
    ld l,a
    ld a,(hl)
    xor d
    sub 4
    cp 2
    call c,nt_jumped
    exx
    djnz nt_klp
    exx
    ret
nt_jumped:
    add a,(nnc_victim + 4) & 255
    jp nt_hit
nt_koff:
    defb -33,-31,-18,-14,14,18,31,33
IF NNC_CACHE == 1
; Ensure (ix+S_ZK..S_ZK+3) is valid in quiescence (S_LEFT <= 0). Runs with bank 14 mapped; keeps IX.
; Caller leaves A = S_LEFT - 1 (0xff iff S_LEFT == 0, where parent is interior so at most 1 cz_child runs).
nc_ensure_zk:
    ld b,a
    ld a,(ix+S_FLAGS)
    or a
    ret nz
    ld a,(ix+S_PLY)
    dec a
    ret z
    ld de,-FRAME
    add ix,de
    inc b
    jr nz,nc_zk_deep
nc_zk_one:
    call cz_child
    ld de,FRAME
    add ix,de
    ld a,(ix+S_PLY)
    ld (nnc_zk),a
    ret
nc_zk_deep:
    ld a,(nnc_zk)
    ld c,a
    ld b,1
nc_zk_more:
    ld a,(ix+S_LEFT)
    dec a
    cp 127
    jr c,nc_zk_step
    ld a,(ix+S_FLAGS)
    or a
    jr nz,nc_zk_step
    ld a,(ix+S_PLY)
    dec a
    jr z,nc_zk_step
    cp c
    jr c,nc_zk_step
    add ix,de
    inc b
    jr nc_zk_more
nc_zk_step:
    push bc
    call nc_zk_one
    pop bc
    djnz nc_zk_step
    ret
ENDIF
IF NNC_CACHE == 2
; Horizon QS (S_LEFT == 0): parent is interior so S_ZK needs at most one cz_child. Returns with S = 0.
nc_zk1:
    ld a,(ix+S_FLAGS)
    or a
    ret nz
    ld a,(ix+S_PLY)
    dec a
    ret z
    ld de,-FRAME
    add ix,de
    call cz_child
    ld de,FRAME
    add ix,de
    xor a
    ret
ENDIF
