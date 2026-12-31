; At depth three and beyond, search a window around the previous
; score. On either bound repeat at full width using the new move order.
cpu_iteration:
    ld a,(cpu_depth)
    cp 3
    jr c,ci_node
    ld a,(cpu_mode)
    or a
    jr nz,ci_node
    ld hl,(cpu_score)
    ld a,h
    xor 0x80
    ld h,a
cx_asp_lo:
    ld de,-P_ASP
    add hl,de
    ld (ROOT+S_LO),hl
cx_asp_hi:
    ld de,2*P_ASP
    add hl,de
    ld (ROOT+S_HI),hl
ci_node:
    jp cpu_node
ci_verify:
    ld de,(ROOT+S_HI)
    or a
    sbc hl,de
    jr nc,ci_high
    add hl,de
    ld a,(ROOT+S_LEGAL)
    dec a
    jr nz,ci_raise
    ld de,(ROOT+S_LO)
    or a
    sbc hl,de
    jr c,ci_low
    jr z,ci_low
    add hl,de
ci_raise:
    jp ct_raise_now
; Only the first legal root move can fail low against the initial window.
ci_low:
    ld hl,1
    ld (ROOT+S_LO),hl
    jr ci_re
; This move is already better than all earlier moves in this iteration.
ci_high:
    call cpu_remember
    call cpu_publish
    ld hl,0xfffe
    ld (ROOT+S_HI),hl
ci_re:
    jp ct_retry
