; ZX Spectrum Next CX+1.0 helper in ROWS (page 89, 0x7300..0x77FF):
; Fast stack-push clearing for the 512 KiB TT on the required 2 MB Next
; (64 x 8 KiB pages, TT_PAGE..TT_PAGE+TT_PAGES-1 = 128..191).
; Each page is cleared with interrupts off, losing about five FRAMES ticks total.
cx_tt_wipe_hi:
    ld a, TT_PAGE + TT_PAGES - 1
cx_tt_wipe_loop:
    defb 0xed, 0x92, 0x50
    di
    ld (cx_wipe_sp+1), sp
    ld sp, 0x2000
    ld de, 0
    ld b, 0
cx_wipe_blk:
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    djnz cx_wipe_blk              ; 256 * 32 = 8192 bytes
cx_wipe_sp:
    ld sp, 0
    ei
    dec a
    cp TT_PAGE - 1
    jr nz, cx_tt_wipe_loop
    ret
