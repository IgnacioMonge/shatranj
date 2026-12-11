#ifndef NETCHESSZX_SPECTRUM_CONFIG_APP_CONFIG_FORMAT_H
#define NETCHESSZX_SPECTRUM_CONFIG_APP_CONFIG_FORMAT_H

#include <stdint.h>

#include "spectrum/config/session.h"
#include "spectrum/board3d_caps.h"
#include "common/protocol/platform_protocol.h"

/* The CRC-protected version 1 record is followed by an optional player-name
   tail: 1.2 files are exactly the 46-byte record, 1.3 files add 11 bytes. */
#define NETCHESSZX_APP_CONFIG_VERSION 1u
#define NETCHESSZX_APP_CONFIG_SIZE 46u
#define NETCHESSZX_APP_CONFIG_NAME_OFF NETCHESSZX_APP_CONFIG_SIZE
#define NETCHESSZX_APP_CONFIG_FILE_SIZE \
    (NETCHESSZX_APP_CONFIG_SIZE + NETCHESS_PLAYER_NAME_SIZE)
#define NETCHESSZX_APP_CONFIG_READ_SIZE (NETCHESSZX_APP_CONFIG_FILE_SIZE + 1u)

#define NETCHESSZX_APP_CONFIG_MAGIC_0 0u
#define NETCHESSZX_APP_CONFIG_MAGIC_1 1u
#define NETCHESSZX_APP_CONFIG_MAGIC_2 2u
#define NETCHESSZX_APP_CONFIG_MAGIC_3 3u
#define NETCHESSZX_APP_CONFIG_VERSION_OFF 4u
#define NETCHESSZX_APP_CONFIG_LENGTH_OFF 5u
#define NETCHESSZX_APP_CONFIG_FLAGS_OFF 6u
/* Everything chosen in GAME setup, packed into one byte. */
#define NETCHESSZX_APP_CONFIG_GAME_OFF 7u
#define NETCHESSZX_APP_CONFIG_TZ_OFF 8u
#define NETCHESSZX_APP_CONFIG_TZ_LAST_OFF 9u
#define NETCHESSZX_APP_CONFIG_PORT_LO_OFF 10u
#define NETCHESSZX_APP_CONFIG_PORT_HI_OFF 11u
#define NETCHESSZX_APP_CONFIG_ROOM_OFF 12u
#define NETCHESSZX_APP_CONFIG_HOST_OFF \
    (NETCHESSZX_APP_CONFIG_ROOM_OFF + NETCHESSZX_MQTT_CODE_MAX + 1u)
/* CRC-protected room padding; the marker distinguishes legacy defaults. */
#define NETCHESSZX_APP_CONFIG_REVIEW_OFF (NETCHESSZX_APP_CONFIG_HOST_OFF - 3u)
#define NETCHESSZX_APP_CONFIG_EVERY_OFF (NETCHESSZX_APP_CONFIG_HOST_OFF - 2u)
#define NETCHESSZX_APP_CONFIG_REVIEW_MARKER 0x80u
/* SOUND OFF is 1 in the padding byte before REVIEW. Older firmware ignores
   it and writes 0, so its files read as SOUND ON. */
#define NETCHESSZX_APP_CONFIG_AUDIO_OFF (NETCHESSZX_APP_CONFIG_REVIEW_OFF - 1u)
#ifdef NETCHESSZX_BOARD_3D
/* The fixed-size room field has padding after every valid room code. */
#define NETCHESSZX_APP_CONFIG_VIEW_OFF (NETCHESSZX_APP_CONFIG_HOST_OFF - 1u)
#define NETCHESSZX_APP_CONFIG_VIEW_3D 3u
#endif
#define NETCHESSZX_APP_CONFIG_CRC_OFF (NETCHESSZX_APP_CONFIG_SIZE - 1u)

#define NETCHESSZX_APP_CONFIG_FLAG_ROLE 0x01u
#define NETCHESSZX_APP_CONFIG_FLAG_TRANSPORT 0x02u
#ifdef NETCHESSZX_SPECTRANEXT
/* Spectranext only: DIRECT through the matchmaking service. Classic
   and Next never read this file, so the bit stays reserved there. */
#define NETCHESSZX_APP_CONFIG_FLAG_MATCH 0x04u
/* CREATE asks the matchmaking controller for a joining code. */
#define NETCHESSZX_APP_CONFIG_FLAG_MATCH_CODE 0x08u
#define NETCHESSZX_APP_CONFIG_FLAG_RESERVED_MASK 0xf0u
#else
#define NETCHESSZX_APP_CONFIG_FLAG_RESERVED_MASK 0xfcu
#endif

#define NETCHESSZX_APP_CONFIG_GAME_COLOR 0x01u
#define NETCHESSZX_APP_CONFIG_GAME_NOTATION 0x02u
#define NETCHESSZX_APP_CONFIG_GAME_HINTS 0x04u
#define NETCHESSZX_APP_CONFIG_GAME_THEME_MASK 0x38u
#define NETCHESSZX_APP_CONFIG_GAME_THEME_SHIFT 3u
#define NETCHESSZX_APP_CONFIG_GAME_SET_MASK 0xc0u
#define NETCHESSZX_APP_CONFIG_GAME_SET_SHIFT 6u
/* Mirrors the cycle limits in asm/overlay/setup/entry_setup.asm. */
#define NETCHESSZX_APP_CONFIG_THEME_COUNT 5u
#define NETCHESSZX_APP_CONFIG_SET_COUNT NETCHESSZX_PIECE_SET_COUNT

#ifndef CONFIG_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define CONFIG_ASM_KERNELS 1
#else
#define CONFIG_ASM_KERNELS 0
#endif
#endif

#if CONFIG_ASM_KERNELS
typedef char config_asm_contract[
    NETCHESSZX_APP_CONFIG_CRC_OFF == 45u ? 1 : -1];

static uint8_t netchesszx_app_config_crc8(const uint8_t *record) __z88dk_fastcall __naked
{
    (void)record;
#asm
    ld bc, 0x2d00
crc_byte:
    ld a, c
    xor (hl)
    inc hl
    ld d, 8
crc_bit:
    add a, a
    jr nc, crc_next
    xor 7
crc_next:
    dec d
    jr nz, crc_bit
    ld c, a
    djnz crc_byte
    ld l, c
    ret
#endasm
}

static uint8_t netchesszx_app_config_has_nul(const uint8_t *text,
                                              uint16_t size) __z88dk_callee __naked
{
    (void)text;
    (void)size;
#asm
    pop hl
    pop de
    pop bc
    push hl
    ex de, hl
    ld a, b
    or c
    ld l, 0
    ret z
    xor a
    cpir
    ret nz
    inc l
    ret
#endasm
}

static uint8_t netchesszx_app_config_room_valid(const uint8_t *text) __z88dk_fastcall __naked
{
    (void)text;
#asm
    ld a, (hl)
    cp 0x4e
    jr nz, rv_no
    inc hl
    ld a, (hl)
    sub 0x43                ; broker letter: C, D or E
    cp 3
    jr nc, rv_no
    ld b, 4
rv_hex:
    inc hl
    ld a, (hl)
    sub 0x30
    cp 10
    jr c, rv_next
    sub 0x11
    cp 6
    jr nc, rv_no
rv_next:
    djnz rv_hex
    inc hl
    ld a, (hl)
    or a
    jr nz, rv_no
    ld l, 1
    ret
rv_no:
    ld l, 0
    ret
#endasm
}
#else
static uint8_t netchesszx_app_config_crc8(const uint8_t *record) NETCHESSZX_FASTCALL
{
    uint8_t crc = 0u;
    uint8_t i;

    for (i = 0u; i < NETCHESSZX_APP_CONFIG_CRC_OFF; ++i) {
        uint8_t bit;

        crc ^= record[i];
        for (bit = 0u; bit < 8u; ++bit) {
            crc = (uint8_t)((crc & 0x80u) != 0u
                                ? (uint8_t)((crc << 1) ^ 0x07u)
                                : (uint8_t)(crc << 1));
        }
    }
    return crc;
}

static uint8_t netchesszx_app_config_has_nul(const uint8_t *text,
                                              uint8_t size)
{
    while (size-- != 0u) {
        if (*text++ == 0u) {
            return 1u;
        }
    }
    return 0u;
}

static uint8_t netchesszx_app_config_room_valid(const uint8_t *text) NETCHESSZX_FASTCALL
{
    uint8_t i;

    /* The second letter names the broker: C, D or E. */
    if (text[0] != 'N' || text[1] < 'C' || text[1] > 'E') {
        return 0u;
    }
    for (i = 2u; i < 6u; ++i) {
        if (!((text[i] >= '0' && text[i] <= '9') ||
              (text[i] >= 'A' && text[i] <= 'F'))) {
            return 0u;
        }
    }
    return (uint8_t)(text[6] == 0u);
}
#endif

#if CONFIG_ASM_KERNELS
uint8_t netchesszx_app_config_ipv4_valid(const uint8_t *text) __z88dk_fastcall;
#else
static uint8_t netchesszx_app_config_ipv4_valid(const uint8_t *text)
{
    uint8_t groups = 0u;

    while (*text != 0u) {
        uint16_t value = 0u;
        uint8_t digits = 0u;

        while (*text >= '0' && *text <= '9') {
            value = (uint16_t)(value * 10u + (uint8_t)(*text++ - '0'));
            if (++digits > 3u || value > 255u) {
                return 0u;
            }
        }
        if (digits == 0u || ++groups > 4u) {
            return 0u;
        }
        if (*text == 0u) {
            break;
        }
        if (*text++ != '.' || *text == 0u) {
            return 0u;
        }
    }
    return (uint8_t)(groups == 4u);
}
#endif

static uint8_t netchesszx_app_config_timezone_valid(int8_t timezone) NETCHESSZX_FASTCALL
{
    return (uint8_t)(timezone == NETCHESSZX_TIME_RTC ||
                     (timezone >= NETCHESSZX_TIMEZONE_MIN &&
                      timezone <= NETCHESSZX_TIMEZONE_MAX));
}

static uint8_t netchesszx_app_config_validate(const uint8_t *record) NETCHESSZX_FASTCALL
{
    uint8_t flags;
    uint8_t game;
    uint16_t port;
    int8_t timezone;
    int8_t timezone_last;

    if (record[NETCHESSZX_APP_CONFIG_MAGIC_0] != 'S' ||
        record[NETCHESSZX_APP_CONFIG_MAGIC_1] != 'H' ||
        record[NETCHESSZX_APP_CONFIG_MAGIC_2] != 'C' ||
        record[NETCHESSZX_APP_CONFIG_MAGIC_3] != 'F' ||
        record[NETCHESSZX_APP_CONFIG_VERSION_OFF] !=
            NETCHESSZX_APP_CONFIG_VERSION ||
        record[NETCHESSZX_APP_CONFIG_LENGTH_OFF] !=
            NETCHESSZX_APP_CONFIG_SIZE ||
        record[NETCHESSZX_APP_CONFIG_CRC_OFF] !=
            netchesszx_app_config_crc8(record)) {
        return 0u;
    }
    flags = record[NETCHESSZX_APP_CONFIG_FLAGS_OFF];
    if ((flags & NETCHESSZX_APP_CONFIG_FLAG_RESERVED_MASK) != 0u) {
        return 0u;
    }
    if (record[NETCHESSZX_APP_CONFIG_REVIEW_OFF] &
        NETCHESSZX_APP_CONFIG_REVIEW_MARKER) {
        uint8_t review = record[NETCHESSZX_APP_CONFIG_REVIEW_OFF];
        uint8_t every = record[NETCHESSZX_APP_CONFIG_EVERY_OFF] ^
            NETCHESSZX_REVIEW_EVERY_BIAS;

        if ((review & 0x08u) != 0u ||
            (review & NETCHESSZX_REVIEW_LIST_MASK) == 3u ||
            every == 0u || every > NETCHESSZX_REVIEW_EVERY_MAX) {
            return 0u;
        }
    }
    game = record[NETCHESSZX_APP_CONFIG_GAME_OFF];
    if (((game & NETCHESSZX_APP_CONFIG_GAME_THEME_MASK) >>
         NETCHESSZX_APP_CONFIG_GAME_THEME_SHIFT) >=
            NETCHESSZX_APP_CONFIG_THEME_COUNT ||
        ((game & NETCHESSZX_APP_CONFIG_GAME_SET_MASK) >>
         NETCHESSZX_APP_CONFIG_GAME_SET_SHIFT) >=
            NETCHESSZX_APP_CONFIG_SET_COUNT) {
        return 0u;
    }
    timezone = (int8_t)record[NETCHESSZX_APP_CONFIG_TZ_OFF];
    timezone_last = (int8_t)record[NETCHESSZX_APP_CONFIG_TZ_LAST_OFF];
    if (!netchesszx_app_config_timezone_valid(timezone) ||
        timezone_last < NETCHESSZX_TIMEZONE_MIN ||
        timezone_last > NETCHESSZX_TIMEZONE_MAX) {
        return 0u;
    }
    port = (uint16_t)record[NETCHESSZX_APP_CONFIG_PORT_LO_OFF] |
           ((uint16_t)record[NETCHESSZX_APP_CONFIG_PORT_HI_OFF] << 8);
    if (port == 0u ||
        !netchesszx_app_config_has_nul(
            record + NETCHESSZX_APP_CONFIG_ROOM_OFF,
            NETCHESSZX_MQTT_CODE_MAX + 1u) ||
        !netchesszx_app_config_has_nul(
            record + NETCHESSZX_APP_CONFIG_HOST_OFF,
            NETCHESSZX_DIRECT_HOST_MAX + 1u)) {
        return 0u;
    }
#ifdef NETCHESSZX_SPECTRANEXT
    if ((flags & NETCHESSZX_APP_CONFIG_FLAG_MATCH) != 0u) {
        /* A DIRECT link that needs no address; never combined with MQTT. */
        return (uint8_t)((flags & NETCHESSZX_APP_CONFIG_FLAG_TRANSPORT) == 0u);
    }
#endif
    if ((flags & NETCHESSZX_APP_CONFIG_FLAG_TRANSPORT) != 0u) {
        return netchesszx_app_config_room_valid(
            record + NETCHESSZX_APP_CONFIG_ROOM_OFF);
    }
    if ((flags & NETCHESSZX_APP_CONFIG_FLAG_ROLE) != 0u) {
        return netchesszx_app_config_ipv4_valid(
            record + NETCHESSZX_APP_CONFIG_HOST_OFF);
    }
    return 1u;
}

#endif
