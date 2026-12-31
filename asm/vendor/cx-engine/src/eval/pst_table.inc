; Map mailbox L ($44=a8, $bb=h1) to the rank-major square table.
; A is the piece, including bit 7 for Black. Preserve BC, DE.
cw_addr:
    defw EV_W,EV_B1,EV_W+64,EV_B1+64,EV_W+128,EV_B1+128,EV_W+192,EV_B2,EV_W+256,EV_B2+64,EV_W+320,EV_B2+128
ASSERT $ <= cpu_entry + 0x100
cpu_worth:
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld (cw_idx+1),a               ; evita guardar DE
    ld h,BH+1                     ; mapa de casillas
    ld a,(hl)
cw_idx:
    ld l,0
    ld h,cw_fast / 256
    xor (hl)
    inc l
    ld h,(hl)
    ld l,a
    ld a,(hl)
    ret

