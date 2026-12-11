#include "common/savegame/journal.h"

/* The CRC runs in ASM on the target; host and client builds keep the C. A
   test may predefine 0 to compile the C reference for the Z80 vector. */
#ifndef JOURNAL_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define JOURNAL_ASM_KERNELS 1
#else
#define JOURNAL_ASM_KERNELS 0
#endif
#endif

#if JOURNAL_ASM_KERNELS
/* Stack: crc, data, len. The low byte of len runs through stj_crc and each
   whole 256-byte block through stj_crc_byte with B = 0. stj_crc below is a
   verbatim copy of the one in asm/overlay/journal/stj_codec.asm (overlay C
   cannot INCLUDE a repository path); the Z80 vector checks the copy. */
uint16_t netchesszx_crc16_ccitt(uint16_t crc, const uint8_t *data,
                               uint16_t len) __naked
{
    (void)crc;
    (void)data;
    (void)len;
#asm
    pop af
    pop hl
    pop de
    pop bc
    push bc
    push de
    push hl
    push af
    ld a, b
    push af
    call stj_crc
    pop af
crc_block:
    or a
    ret z
    ld b, 0
    push af
    call stj_crc_byte
    pop af
    dec a
    jr crc_block

; CRC-16/CCITT-FALSE. HL = running CRC, DE = data, C = count (1..255).
stj_crc:
    ld b, c
    ld a, b
    or a
    ret z
stj_crc_byte:
    ld a, (de)
    inc de
    xor h
    ld h, a
    push bc
    ld b, 8
stj_crc_bit:
    add hl, hl
    jr nc, stj_crc_nox
    ld a, l
    xor 0x21
    ld l, a
    ld a, h
    xor 0x10
    ld h, a
stj_crc_nox:
    djnz stj_crc_bit
    pop bc
    djnz stj_crc_byte
    ret
#endasm
}
#else
uint16_t netchesszx_crc16_ccitt(uint16_t crc, const uint8_t *data, uint16_t len)
{
    uint16_t i;
    uint8_t bit;

    for (i = 0u; i < len; ++i) {
        crc ^= (uint16_t)data[i] << 8;
        for (bit = 0u; bit < 8u; ++bit) {
            if (crc & 0x8000u) {
                crc = (uint16_t)((crc << 1) ^ 0x1021u);
            } else {
                crc <<= 1;
            }
        }
    }
    return crc;
}
#endif

#ifndef NETCHESSZX_JOURNAL_CRC_ONLY
int netchesszx_journal_decode(const uint8_t *data, uint16_t len,
                              uint16_t *out, uint16_t max, uint16_t *count)
{
    uint16_t n;
    uint16_t i;
    uint16_t rec;

    if (count == 0) {
        return NETCHESSZX_JOURNAL_ERR_SIZE;
    }
    *count = 0u;
    if (data == 0 || (len & 1u) != 0u) {
        return NETCHESSZX_JOURNAL_ERR_SIZE;
    }
    n = (uint16_t)(len >> 1);
    if (out == 0 || n > max) {
        return NETCHESSZX_JOURNAL_ERR_ROOM;
    }
    for (i = 0u; i < n; ++i) {
        rec = (uint16_t)data[i * 2u] | ((uint16_t)data[i * 2u + 1u] << 8);
        if (NETCHESSZX_JOURNAL_IS_CONTROL(rec)) {
            if (rec != NETCHESSZX_JOURNAL_UNDO_ONE) {
                return NETCHESSZX_JOURNAL_ERR_RECORD;
            }
        } else if (NETCHESSZX_JOURNAL_FROM(rec) > 63u ||
                   NETCHESSZX_JOURNAL_TO(rec) > 63u ||
                   NETCHESSZX_JOURNAL_PROMO(rec) > NETCHESSZX_JOURNAL_PROMO_MAX) {
            return NETCHESSZX_JOURNAL_ERR_RECORD;
        }
        out[i] = rec;
    }
    *count = n;
    return NETCHESSZX_JOURNAL_OK;
}
#endif
