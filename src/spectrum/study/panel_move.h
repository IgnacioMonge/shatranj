#ifndef NETCHESSZX_SPECTRUM_STUDY_PANEL_MOVE_H
#define NETCHESSZX_SPECTRUM_STUDY_PANEL_MOVE_H

/* A cache record's move as the panel shows it, for REVIEW_IO's rows and
   PGN_SAN's note prefix: each overlay links its own copy. */
#include "spectrum/study/study.h"
#include <stddef.h>

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
typedef char panel_record_layout[offsetof(spectrum_study_record_t, san) == 7 ? 1 : -1];

/* Append SAN or coordinates into the panel's space-filled row, without a NUL. */
static void panel_move(char *q, const uint8_t *r, uint8_t san) __naked
{
    (void)q; (void)r; (void)san;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld a,(hl)
    ld h,b
    ld l,c
    or a
    jr z,panel_coordinates
    ld bc,7
    push hl
    add hl,bc
    ld a,(hl)
    or a
    jr nz,panel_copy_san
    pop hl
panel_coordinates:
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld a,c
    call panel_write_square
    ld h,b
    ld l,c
    add hl,hl
    add hl,hl
    ld a,h                  ; destination occupies bits 6..11 of the move
    call panel_write_square
    ld a,b
    rrca
    rrca
    rrca
    rrca
    and 7
    dec a
    cp 4
    ret nc
    ld c,a
    ld b,0
    ld hl,panel_promotions
    add hl,bc
    ld a,(hl)
    ld (de),a
    ret
panel_copy_san:
    pop bc
panel_copy_character:
    ld (de),a
    inc de
    inc hl
    ld a,(hl)
    or a
    jr nz,panel_copy_character
    ret
panel_write_square:
    push af
    and 7
    add a,97                ; file a..h
    ld (de),a
    inc de
    pop af
    rrca
    rrca
    rrca
    cpl
    and 7
    add a,49                ; board row 0..7 becomes rank 8..1
    ld (de),a
    inc de
    ret
panel_promotions:
    defm "qrbn"
#endasm
}
#else
/* "e2" for a 0..63 square, a8 = 0. */
static char *panel_square(char *q, uint8_t sq)
{
    q[0] = (char)('a' + (sq & 7u));
    q[1] = (char)('8' - (sq >> 3));
    return q + 2;
}

/* The recorded SAN (NUL-padded, at most seven characters) when wanted, else
   the coordinate move from the packed record. */
static void panel_move(char *q, const uint8_t *r, uint8_t san)
{
    const char *s = (const char *)r + offsetof(spectrum_study_record_t, san);
    uint8_t lo = r[0];
    uint8_t hi = r[1];

    if (san && *s) {
        while (*s) {
            *q++ = *s++;
        }
        return;
    }
    q = panel_square(q, (uint8_t)(lo & 63u));
    q = panel_square(q, (uint8_t)(((lo >> 6) | (hi << 2)) & 63u));
    hi = (uint8_t)((hi >> 4) & 7u);
    if (hi != 0u && hi <= 4u) {
        *q = "qrbn"[hi - 1u];
    }
}
#endif

#endif
