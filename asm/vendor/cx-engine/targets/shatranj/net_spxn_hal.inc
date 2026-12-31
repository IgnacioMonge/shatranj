; Spectranext Option S1 NNC paging helpers in XBASE (unpaged main RAM).
; Uses firmware SETPAGEA (0x3E33) and SETPAGEB (0x3E36) (93 T each, 86 T tail JP),
; preserving all registers and flags. Writes SPXN_WIN_A/B shadow BEFORE calling
; SETPAGEA/B without DI/EI so any IM2 THINK pause is atomic with spxn_enter_engine.
ASSERT NNC_CACHE_4K == 1
ASSERT (SPXN_WIN_A + 1) == SPXN_WIN_B
ASSERT (SPXN_WIN_A / 256) == (SPXN_WIN_B / 256)
ASSERT ((SPXN_NET_PAGES - 2 * NNC_SLOT_BASE) / 256) == ((SPXN_NET_PAGES + 8) / 256)

; A = logical token: NNC_SLOT_BASE..NNC_SLOT_BASE+3 (net bank 0..3 -> Page A + Page B).
; 4 KiB cache mapping uses CX_HAL_NET_CACHE_MAP/RAW directly on Page B (SPXN_NET_PAGES+8).
; Preserves BC, DE, HL, IX, IY, alternates. Clobbers A and flags.
spxn_net_map:
    ld (SPXN_NET_CUR),a
    push hl
    add a,a
    add a,(SPXN_NET_PAGES - 2 * NNC_SLOT_BASE) & 255
    ld l,a
    ld h,SPXN_NET_PAGES / 256
    ld a,(hl)
    inc l
    ld (SPXN_WIN_A),a
    call 0x3e33
    ld a,(hl)
    ld (SPXN_WIN_B),a
    pop hl
    jp 0x3e36

; Restore Engine Page 1 (Page A) only if changed, and always Engine Page 0 (Page B).
; Preserves BC, DE, IX, IY, alternates. Clobbers A, HL and flags.
spxn_net_restore:
    ld hl,SPXN_WIN_A
    ld a,(SPXN_ENG_P1)
    cp (hl)
    jr z,snr_page_b
    ld (hl),a
    call 0x3e33
snr_page_b:
    inc l
    ld a,(SPXN_ENG_P0)
    ld (hl),a
    jp 0x3e36
