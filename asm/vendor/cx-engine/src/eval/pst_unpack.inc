EV_HALF EQU 3*64                  ; three piece-square tables per half
ce_unpack:
    ld de,EV_W
    ld b,48
cn_row:
    ld c,(hl)
    inc hl
    push bc
    ld b,4
cn_pair:
    ld a,(hl)
    and 0xf0
    rrca
    rrca
    rrca
    rrca
    add a,c
    ld (de),a
    inc de
    ld a,(hl)
    and 15
    add a,c
    ld (de),a
    inc de
    inc hl
    djnz cn_pair
    pop bc
    djnz cn_row
cn_share:
    ld hl,EV_W
    ld de,EV_B1
    ld bc,EV_HALF
    ldir
    ld de,EV_B2
    ld c,EV_HALF
    ldir
    ret

; XOR off the mailbox origin and reverse Black's ranks in one lookup.
cw_fast:
    defw EV_W+36,EV_B1+28,EV_W+100,EV_B1+92,EV_W+164,EV_B1+156,EV_W+228,EV_B2+28,EV_W+292,EV_B2+92,EV_W+356,EV_B2+156
ASSERT (cw_fast & 255) <= 232

