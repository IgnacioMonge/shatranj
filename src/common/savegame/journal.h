#ifndef NETCHESSZX_SAVEGAME_JOURNAL_H
#define NETCHESSZX_SAVEGAME_JOURNAL_H

#include <stdint.h>

/* 2-byte little-endian records, headerless tmp. Spec packing, not parse_coords. */
#define NETCHESSZX_JOURNAL_UNDO_ONE 0x8000u
#define NETCHESSZX_JOURNAL_PROMO_NONE 0u
#define NETCHESSZX_JOURNAL_PROMO_MAX 4u

#define NETCHESSZX_JOURNAL_PACK_MOVE(from, to, promo) \
    ((uint16_t)(((from) & 63u) | \
                (((uint16_t)(to) & 63u) << 6) | \
                (((uint16_t)(promo) & 7u) << 12)))

#define NETCHESSZX_JOURNAL_FROM(rec) ((uint8_t)((rec) & 63u))
#define NETCHESSZX_JOURNAL_TO(rec) ((uint8_t)(((rec) >> 6) & 63u))
#define NETCHESSZX_JOURNAL_PROMO(rec) ((uint8_t)(((rec) >> 12) & 7u))
#define NETCHESSZX_JOURNAL_IS_CONTROL(rec) (((rec) & 0x8000u) != 0u)

#define NETCHESSZX_JOURNAL_OK 0
#define NETCHESSZX_JOURNAL_ERR_SIZE -1
#define NETCHESSZX_JOURNAL_ERR_RECORD -2
#define NETCHESSZX_JOURNAL_ERR_ROOM -3

/* STJ_HEADER_SIZE is the STJ1 header, and bytes 0..75 mean the same in STJ2. */
#define NETCHESSZX_STJ_HEADER_SIZE 76u
#define NETCHESSZX_STJ_FLAG_COMPLETE 0x01u
#define NETCHESSZX_STJ_CRC_INIT 0xffffu

/* docs/save-format-stj2.md: read STJ1 and STJ2, write STJ2. Magic, version
   and header size must agree; an "STJ" magic with a version above 2 is a
   newer file, not a damaged one. */
#define NETCHESSZX_STJ1_HEADER_SIZE 76u
#define NETCHESSZX_STJ2_HEADER_SIZE 108u
#define NETCHESSZX_STJ_VERSION1 1u
#define NETCHESSZX_STJ_VERSION2 2u
#define NETCHESSZX_STJ_MAX_WORDS 32767u

/* STJ2 INFO: 32 bytes at 76..107, covered by the header CRC. */
#define NETCHESSZX_STJ_INFO_OFFSET 76u
#define NETCHESSZX_STJ_INFO_SIZE 32u
#define NETCHESSZX_STJ_INFO_WHITE 0u
#define NETCHESSZX_STJ_INFO_BLACK 10u
#define NETCHESSZX_STJ_INFO_NAME_SIZE 10u
#define NETCHESSZX_STJ_INFO_LINK 20u
#define NETCHESSZX_STJ_INFO_RESULT 21u
#define NETCHESSZX_STJ_INFO_REASON 22u
#define NETCHESSZX_STJ_INFO_NOTES 23u
#define NETCHESSZX_STJ_INFO_DATE 24u
#define NETCHESSZX_STJ_INFO_TIME 26u
#define NETCHESSZX_STJ_INFO_RESERVED 28u
#define NETCHESSZX_STJ_INFO_RESERVED_SIZE 4u

#define NETCHESSZX_STJ_LINK_UNKNOWN 0u
#define NETCHESSZX_STJ_LINK_DIRECT 1u
#define NETCHESSZX_STJ_LINK_MQTT 2u
#define NETCHESSZX_STJ_LINK_MATCH 3u

#define NETCHESSZX_STJ_RESULT_NONE 0u /* "*": in play or unknown */
#define NETCHESSZX_STJ_RESULT_WHITE 1u /* "1-0" */
#define NETCHESSZX_STJ_RESULT_BLACK 2u /* "0-1" */
#define NETCHESSZX_STJ_RESULT_DRAW 3u /* "1/2-1/2" */

#define NETCHESSZX_STJ_REASON_NONE 0u
#define NETCHESSZX_STJ_REASON_CHECKMATE 1u
#define NETCHESSZX_STJ_REASON_RESIGNATION 2u
#define NETCHESSZX_STJ_REASON_STALEMATE 3u
#define NETCHESSZX_STJ_REASON_DRAW_AGREED 4u

#define NETCHESSZX_STJ_NOTES_MAX 64u

/* FAT date/time of the game start; date 0 means no clock. */
#define NETCHESSZX_STJ_FAT_DATE(year, month, day) \
    ((uint16_t)((((uint16_t)(year) - 1980u) << 9) | \
                (((uint16_t)(month) & 15u) << 5) | ((uint16_t)(day) & 31u)))
#define NETCHESSZX_STJ_FAT_TIME(hour, minute, second) \
    ((uint16_t)((((uint16_t)(hour) & 31u) << 11) | \
                (((uint16_t)(minute) & 63u) << 5) | (((uint16_t)(second) >> 1) & 31u)))

/* STJ2 body notes. A note is a start word 0x81LL (LL = length 0..32; 0
   deletes the ply's note) and ceil(LL/2) text words, each holding the first
   character in the low byte and 0x80 | the second in the high byte (an odd
   length pads with a space). Characters are 0x20..0x7e, so text words are
   0xa0xx..0xfexx and no note word is UNDO_ONE. 0x80xx (xx != 0) and
   0x82xx..0x9fxx stay invalid. STJ1 accepts no control but UNDO_ONE. */
#define NETCHESSZX_JOURNAL_NOTE_MAX 32u
#define NETCHESSZX_JOURNAL_NOTE_START(len) ((uint16_t)(0x8100u | ((len) & 0xffu)))
#define NETCHESSZX_JOURNAL_IS_NOTE_START(rec) (((rec) & 0xff00u) == 0x8100u)
#define NETCHESSZX_JOURNAL_NOTE_LEN(rec) ((uint8_t)((rec) & 0xffu))
#define NETCHESSZX_JOURNAL_NOTE_WORDS(len) ((uint8_t)(((len) + 1u) >> 1))
#define NETCHESSZX_JOURNAL_NOTE_CHAR_OK(c) ((c) >= 0x20u && (c) <= 0x7eu)
#define NETCHESSZX_JOURNAL_NOTE_TEXT(first, second) \
    ((uint16_t)(((first) & 0xffu) | ((uint16_t)(0x80u | ((second) & 0x7fu)) << 8)))
#define NETCHESSZX_JOURNAL_NOTE_FIRST(rec) ((uint8_t)((rec) & 0xffu))
#define NETCHESSZX_JOURNAL_NOTE_SECOND(rec) ((uint8_t)(((rec) >> 8) & 0x7fu))
#define NETCHESSZX_JOURNAL_IS_NOTE_TEXT(rec) \
    (((rec) & 0x8000u) != 0u && \
     NETCHESSZX_JOURNAL_NOTE_CHAR_OK(NETCHESSZX_JOURNAL_NOTE_FIRST(rec)) && \
     NETCHESSZX_JOURNAL_NOTE_CHAR_OK(NETCHESSZX_JOURNAL_NOTE_SECOND(rec)))

uint16_t netchesszx_crc16_ccitt(uint16_t crc, const uint8_t *data, uint16_t len);
/* STJ1 records only; review.h validates STJ2 bodies with notes. */
int netchesszx_journal_decode(const uint8_t *data, uint16_t len,
                              uint16_t *out, uint16_t max, uint16_t *count);

#endif
