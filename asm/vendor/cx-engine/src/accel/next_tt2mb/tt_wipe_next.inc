; ZX Spectrum Next CX+1.0 helper in ROWS (page 89, 0x7300..0x77FF):
; Fast stack-push clearing for the 512 KiB TT on the required 2 MB Next
; (64 x 8 KiB pages, TT_PAGE..TT_PAGE+TT_PAGES-1 = 128..191) and, when
; P_NN32_CACHE is enabled, the 64 KiB runtime eval cache (pages 24..31,
; initialized to 0xFFFF so meta == 0xFF acts as an empty-slot sentinel).
cx_tt_wipe_hi:
    ld de, 0
    ld a, TT_PAGE + TT_PAGES - 1
    ld c, TT_PAGE - 1
    call cx_tt_wipe_range
IF P_NN32_CACHE
    ld de, 0xffff
    ld a, NN_CACHE_PAGE + 7
    ld c, NN_CACHE_PAGE - 1
ENDIF
cx_tt_wipe_range:
    defb 0xed, 0x92, 0x50
    di
    ld (cx_wipe_sp+1), sp
    ld sp, 0x2000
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
    cp c
    jr nz, cx_tt_wipe_range
    ret
