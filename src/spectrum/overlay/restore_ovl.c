#include "spectrum/overlay/overlay_context.h"
#include "spectrum/board/board.h"
#include "common/savegame/savegame_format.h"

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#include <stddef.h>
#define RESTORE_ASM_KERNELS 1
/* Literals the kernels below hard-code. */
typedef char restore_kernel_contract[
    NETCHESSZX_SAVE_WIRE_SIZE == 45 && NETCHESSZX_SAVE_WIRE_B64_SIZE == 60 &&
    NETCHESSZX_SAVE_PIECE_COUNT == 14u &&
    NETCHESSZX_SAVE_PIECE_RESERVED == 7u &&
    NETCHESSZX_SAVE_WIRE_VERSION == 1u &&
    NETCHESSZX_SAVE_FLAGS_MASK == 7u &&
    NETCHESSZX_SAVE_VIEW_FLIPPED == 1u &&
    NETCHESSZX_SAVE_EP_NONE == 0xffu &&
    offsetof(spectrum_board_snapshot_t, side) == 64u &&
    offsetof(spectrum_board_snapshot_t, castle) == 65u &&
    offsetof(spectrum_board_snapshot_t, ep) == 66u &&
    offsetof(netchesszx_save_meta_t, ply) == 0u &&
    offsetof(netchesszx_save_meta_t, flags) == 2u &&
    offsetof(netchesszx_save_meta_t, host_color) == 3u &&
    offsetof(netchesszx_save_meta_t, view_flags) == 4u &&
    offsetof(netchesszx_save_meta_t, timers) == 5u
        ? 1 : -1];
#else
#define RESTORE_ASM_KERNELS 0
#endif

static uint8_t restore_wire[NETCHESSZX_SAVE_WIRE_SIZE];

#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
#if !RESTORE_ASM_KERNELS
static uint8_t restore_b64_value(char ch, uint8_t *out)
{
    if (ch >= 'A' && ch <= 'Z') {
        *out = (uint8_t)(ch - 'A');
        return 1u;
    }
    if (ch >= 'a' && ch <= 'z') {
        *out = (uint8_t)(26u + (uint8_t)(ch - 'a'));
        return 1u;
    }
    if (ch >= '0' && ch <= '9') {
        *out = (uint8_t)(52u + (uint8_t)(ch - '0'));
        return 1u;
    }
    if (ch == '-') {
        *out = 62u;
        return 1u;
    }
    if (ch == '_') {
        *out = 63u;
        return 1u;
    }
    return 0u;
}
#endif
#endif

#if !RESTORE_ASM_KERNELS
static char restore_b64_char(uint8_t value)
{
    if (value < 26u) {
        return (char)('A' + value);
    }
    if (value < 52u) {
        return (char)('a' + (value - 26u));
    }
    if (value < 62u) {
        return (char)('0' + (value - 52u));
    }
    return value == 62u ? '-' : '_';
}
#endif

#if RESTORE_ASM_KERNELS
/* HL -> data, B = length (1..255). Returns the CRC in A with HL past the
   data. Preserves DE. */
static void restore_crc8(void) __naked
{
#asm
    xor a
restore_crc_byte:
    xor (hl)
    inc hl
    ld c,8
restore_crc_bit:
    add a,a
    jr nc,restore_crc_next_bit
    xor 7
restore_crc_next_bit:
    dec c
    jr nz,restore_crc_bit
    djnz restore_crc_byte
    ret
#endasm
}
#else
static uint8_t restore_crc8(const uint8_t *data, uint8_t len)
{
    uint8_t crc = 0u;
    uint8_t i;
    uint8_t bit;

    for (i = 0u; i < len; ++i) {
        crc ^= data[i];
        for (bit = 0u; bit < 8u; ++bit) {
            crc = (crc & 0x80u) != 0u ?
                (uint8_t)((crc << 1) ^ 0x07u) : (uint8_t)(crc << 1);
        }
    }
    return crc;
}
#endif

/* The chess snapshot codec is game-owned; this file keeps the core
   mechanism (wire buffer, CRC8, base64 and the overlay entries). */
#include "restore_codec.inc"

#if RESTORE_ASM_KERNELS
static void restore_b64_encode(char *out) __z88dk_fastcall __naked
{
    (void)out;
#asm
    ex de,hl
    ld hl,_restore_wire
    ld b,15
restore_encode_group:
    ld a,(hl)
    ld c,a
    inc hl
    rrca
    rrca
    and 63
    call restore_encode_sextet
    ld a,c
    and 3
    rlca
    rlca
    rlca
    rlca
    ld c,a
    ld a,(hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    or c
    call restore_encode_sextet
    ld a,(hl)
    inc hl
    and 15
    rlca
    rlca
    ld c,a
    ld a,(hl)
    rlca
    rlca
    and 3
    or c
    call restore_encode_sextet
    ld a,(hl)
    inc hl
    and 63
    call restore_encode_sextet
    djnz restore_encode_group
    ret
restore_encode_sextet:
    add a,'A'
    cp 'Z'+1
    jr c,restore_encode_emit
    add a,6
    cp 'z'+1
    jr c,restore_encode_emit
    sub 75
    cp '9'+1
    jr c,restore_encode_emit
    ld a,'-'
    jr z,restore_encode_emit
    ld a,'_'
restore_encode_emit:
    ld (de),a
    inc de
    ret
#endasm
}
#else
static void restore_b64_encode(char *out) __z88dk_fastcall
{
    const uint8_t *in = restore_wire;
    uint8_t i;
    uint8_t k;
    uint8_t a;
    uint8_t b;
    uint8_t c;

    for (i = 0u; i < NETCHESSZX_SAVE_WIRE_SIZE; i = (uint8_t)(i + 3u)) {
        a = *in++;
        b = *in++;
        c = *in++;
        /* Emit the top sextet, then shift the 24-bit group left by six. */
        for (k = 0u; k < 4u; ++k) {
            *out++ = restore_b64_char((uint8_t)(a >> 2));
            a = (uint8_t)((a << 6) | (b >> 2));
            b = (uint8_t)((b << 6) | (c >> 2));
            c = (uint8_t)(c << 6);
        }
    }
}
#endif

#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
#if RESTORE_ASM_KERNELS
/* A bad quartet must leave its three output bytes untouched. */
static uint8_t restore_b64_decode(const char *text) __naked
{
    (void)text;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push ix
    push hl
    pop ix
    ld de,_restore_wire
    ld b,15
restore_decode_group:
    ld a,(ix+0)
    inc ix
    call restore_decode_value
    jr c,restore_decode_invalid
    ld c,a
    ld a,(ix+0)
    inc ix
    call restore_decode_value
    jr c,restore_decode_invalid
    ld h,a
    ld a,(ix+0)
    inc ix
    call restore_decode_value
    jr c,restore_decode_invalid
    ld l,a
    ld a,(ix+0)
    inc ix
    call restore_decode_value
    jr c,restore_decode_invalid
    push af
    ld a,c
    rlca
    rlca
    ld c,a
    ld a,h
    rrca
    rrca
    rrca
    rrca
    and 15
    or c
    ld (de),a
    inc de
    ld a,h
    rlca
    rlca
    rlca
    rlca
    and 240
    ld c,a
    ld a,l
    rrca
    rrca
    and 15
    or c
    ld (de),a
    inc de
    ld a,l
    rrca
    rrca
    and 192
    ld c,a
    pop af
    or c
    ld (de),a
    inc de
    djnz restore_decode_group
    pop ix
    ld l,1
    ret
restore_decode_invalid:
    pop ix
    ld l,0
    ret
restore_decode_value:
    sub 'A'
    cp 26
    jr c,restore_decode_valid
    sub 32
    cp 26
    jr c,restore_decode_lower
    add a,49
    cp 10
    jr c,restore_decode_digit
    cp 253
    jr z,restore_decode_dash
    cp 47
    scf
    ret nz
    ld a,63
    jr restore_decode_valid
restore_decode_dash:
    ld a,62
    jr restore_decode_valid
restore_decode_digit:
    add a,52
    jr restore_decode_valid
restore_decode_lower:
    add a,26
restore_decode_valid:
    or a
    ret
#endasm
}
#else
static uint8_t restore_b64_decode(const char *text)
{
    uint8_t i;
    uint8_t j = 0u;
    uint8_t a;
    uint8_t b;
    uint8_t c;
    uint8_t d;

    for (i = 0u; i < NETCHESSZX_SAVE_WIRE_B64_SIZE; i = (uint8_t)(i + 4u)) {
        if (!restore_b64_value(text[i], &a) ||
            !restore_b64_value(text[(uint8_t)(i + 1u)], &b) ||
            !restore_b64_value(text[(uint8_t)(i + 2u)], &c) ||
            !restore_b64_value(text[(uint8_t)(i + 3u)], &d)) {
            return 0u;
        }
        restore_wire[j++] = (uint8_t)((a << 2) | (b >> 4));
        restore_wire[j++] = (uint8_t)((b << 4) | (c >> 2));
        restore_wire[j++] = (uint8_t)((c << 6) | d);
    }
    return 1u;
}
#endif
#endif

uint8_t restore_build_b64_ovl(const spectrum_board_snapshot_t *snap,
                              const netchesszx_save_meta_t *meta,
                              char *b64)
{
    if (snap == 0 || meta == 0 || b64 == 0 ||
        !restore_pack_wire(snap, meta)) {
        return 0u;
    }
    restore_b64_encode(b64);
    return 1u;
}

#ifndef NETCHESSZX_HOST_TEST
#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
uint8_t restore_build_frame_ovl(uint8_t *ctx) __z88dk_fastcall
{
    const spectrum_board_snapshot_t *snap =
        (const spectrum_board_snapshot_t *)((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_SNAP_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_SNAP_HI] << 8));
    const netchesszx_save_meta_t *meta =
        (const netchesszx_save_meta_t *)((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_META_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_META_HI] << 8));
    char *b64 = (char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_TEXT_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_TEXT_HI] << 8));
    return restore_build_b64_ovl(snap, meta, b64);
}
#endif

#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
uint8_t restore_decode_ovl(uint8_t *ctx) __z88dk_fastcall
{
    const char *text = (const char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_TEXT_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_TEXT_HI] << 8));
    spectrum_board_snapshot_t *snap =
        (spectrum_board_snapshot_t *)((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_SNAP_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_SNAP_HI] << 8));
    netchesszx_save_meta_t *meta =
        (netchesszx_save_meta_t *)((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_META_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_RESTORE_META_HI] << 8));

    if (text == 0 || !restore_b64_decode(text)) {
        return 0u;
    }
    return restore_unpack_wire(snap, meta);
}
#endif
#else
uint8_t spectrum_restore_build_b64(const spectrum_board_snapshot_t *snap,
                                   const netchesszx_save_meta_t *meta,
                                   char *b64)
{
    return restore_build_b64_ovl(snap, meta, b64);
}

#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
uint8_t spectrum_restore_decode(const char *b64,
                                spectrum_board_snapshot_t *snap,
                                netchesszx_save_meta_t *meta)
{
    if (b64 == 0 || snap == 0 || meta == 0 || !restore_b64_decode(b64)) {
        return 0u;
    }
    return restore_unpack_wire(snap, meta);
}
#endif
#endif
