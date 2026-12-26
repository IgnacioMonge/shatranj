; Tabla vacia: TT_PAGES paginas en la ranura 0.
cx_tt_begin:
IFDEF TT_GEN
    ld a,(cx_gen)
    add a,0x10
    and 0x30
    ld (cx_gen),a
ENDIF
IFDEF TT_KEEP
    ld a,(cx_tt_dirty)
    or a
    ret z
    xor a
    ld (cx_tt_dirty),a
ENDIF
IFDEF TT_FAST_WIPE
    jp cx_tt_wipe_hi
ELSE
cx_tt_wipe:
    ld a,TT_PAGE+TT_PAGES-1
cx_tt_page:
    defb 0xed,0x92,0x50
    ld hl,0
    ld de,1
    ld bc,0x1fff
    ld (hl),l
    ldir
    dec a
    cp TT_PAGE-1
    jr nz,cx_tt_page
    ret
ENDIF
