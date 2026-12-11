#include "common/savegame/journal.h"

#include <stdio.h>
#include <stdint.h>
#include <string.h>

#include "stj_samples.h"

static uint8_t failures;

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
        ++failures; \
    } \
} while (0)

static uint16_t sample_word(const uint8_t *bytes)
{
    return (uint16_t)bytes[0] | ((uint16_t)bytes[1] << 8);
}

/* Header CRC with bytes 14..15 as zero, and the body CRC, of a sample. */
static void check_sample_crcs(const uint8_t *file, uint16_t size,
                              uint16_t header_size)
{
    static const uint8_t zero[2] = {0u, 0u};
    uint16_t crc;

    CHECK(sample_word(file + 6u) == header_size);
    CHECK(size == header_size + 2u * sample_word(file + 8u));
    crc = netchesszx_crc16_ccitt(NETCHESSZX_STJ_CRC_INIT, file, 14u);
    crc = netchesszx_crc16_ccitt(crc, zero, 2u);
    crc = netchesszx_crc16_ccitt(crc, file + 16u, (uint16_t)(header_size - 16u));
    CHECK(crc == sample_word(file + 14u));
    CHECK(netchesszx_crc16_ccitt(NETCHESSZX_STJ_CRC_INIT, file + header_size,
                                 (uint16_t)(size - header_size)) ==
          sample_word(file + 10u));
}

/* Appends the words of one note, as a writer packs them. */
static uint16_t pack_note(uint16_t *out, const char *text)
{
    uint8_t len = (uint8_t)strlen(text);
    uint16_t n = 0u;
    uint8_t i;

    out[n++] = NETCHESSZX_JOURNAL_NOTE_START(len);
    for (i = 0u; i < len; i = (uint8_t)(i + 2u)) {
        out[n++] = NETCHESSZX_JOURNAL_NOTE_TEXT(
            (uint8_t)text[i], i + 1u < len ? (uint8_t)text[i + 1u] : ' ');
    }
    return n;
}

static void test_stj2_encoding(void)
{
    /* PARTIDA2.STJ body from offset 108: note at ply 0, e2e4, note. */
    static const char *const notes[] = {"AMISTOSA CON PEPE", "abro con e4"};
    const uint8_t *body = stj_sample_v2 + NETCHESSZX_STJ2_HEADER_SIZE;
    const uint8_t *info = stj_sample_v2 + NETCHESSZX_STJ_INFO_OFFSET;
    uint16_t words[40];
    uint16_t n;
    uint16_t i;

    CHECK(NETCHESSZX_STJ2_HEADER_SIZE ==
          NETCHESSZX_STJ1_HEADER_SIZE + NETCHESSZX_STJ_INFO_SIZE);
    CHECK(NETCHESSZX_STJ_HEADER_SIZE == NETCHESSZX_STJ1_HEADER_SIZE);
    CHECK(NETCHESSZX_STJ_INFO_RESERVED + NETCHESSZX_STJ_INFO_RESERVED_SIZE ==
          NETCHESSZX_STJ_INFO_SIZE);
    CHECK(memcmp(stj_sample_v1, "STJ1\x01", 5u) == 0);
    CHECK(memcmp(stj_sample_v2, "STJ2\x02", 5u) == 0);
    check_sample_crcs(stj_sample_v1, sizeof(stj_sample_v1),
                      NETCHESSZX_STJ1_HEADER_SIZE);
    check_sample_crcs(stj_sample_v2, sizeof(stj_sample_v2),
                      NETCHESSZX_STJ2_HEADER_SIZE);
    /* The 60-byte snapshot and bytes 5 and 8..13 mean the same in both. */
    CHECK(memcmp(stj_sample_v1 + 16u, stj_sample_v2 + 16u, 60u) == 0);

    n = pack_note(words, notes[0]);
    words[n++] = NETCHESSZX_JOURNAL_PACK_MOVE(52u, 36u, 0u);
    n = (uint16_t)(n + pack_note(words + n, notes[1]));
    CHECK(n == 1u + 9u + 1u + 1u + 6u);
    for (i = 0u; i < n; ++i) {
        CHECK(words[i] == sample_word(body + 2u * i));
    }
    CHECK(words[0] == 0x8111u && words[1] == 0xcd41u && words[9] == 0xa045u);
    CHECK(NETCHESSZX_JOURNAL_IS_NOTE_START(words[0]) &&
          NETCHESSZX_JOURNAL_NOTE_LEN(words[0]) == 17u &&
          NETCHESSZX_JOURNAL_NOTE_WORDS(17u) == 9u);
    CHECK(NETCHESSZX_JOURNAL_NOTE_FIRST(words[1]) == 'A' &&
          NETCHESSZX_JOURNAL_NOTE_SECOND(words[1]) == 'M');
    /* The deleting note that closes the body is a bare start word. */
    CHECK(sample_word(stj_sample_v2 + sizeof(stj_sample_v2) - 2u) ==
          NETCHESSZX_JOURNAL_NOTE_START(0u));
    CHECK(NETCHESSZX_JOURNAL_NOTE_WORDS(0u) == 0u &&
          NETCHESSZX_JOURNAL_NOTE_WORDS(32u) == 16u &&
          NETCHESSZX_JOURNAL_NOTE_WORDS(31u) == 16u);

    /* Text words are 0xa0xx..0xfexx with printable low bytes. */
    CHECK(NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0xa020u));
    CHECK(NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0xfe7eu));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0x9f20u));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0xff20u));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0xa01fu));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0xa07fu));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(0x2020u));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(NETCHESSZX_JOURNAL_UNDO_ONE));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_START(NETCHESSZX_JOURNAL_UNDO_ONE));
    CHECK(!NETCHESSZX_JOURNAL_IS_NOTE_START(0x8200u));

    /* INFO of PARTIDA2: IGNACIO - PEPE, MQTT, '*', 6 notes, 30/11/26 16:05. */
    CHECK(memcmp(info + NETCHESSZX_STJ_INFO_WHITE, "IGNACIO\0\0\0", 10u) == 0);
    CHECK(memcmp(info + NETCHESSZX_STJ_INFO_BLACK, "PEPE\0\0\0\0\0\0", 10u) == 0);
    CHECK(info[NETCHESSZX_STJ_INFO_LINK] == NETCHESSZX_STJ_LINK_MQTT);
    CHECK(info[NETCHESSZX_STJ_INFO_RESULT] == NETCHESSZX_STJ_RESULT_NONE);
    CHECK(info[NETCHESSZX_STJ_INFO_REASON] == NETCHESSZX_STJ_REASON_NONE);
    CHECK(info[NETCHESSZX_STJ_INFO_NOTES] == 6u);
    CHECK(sample_word(info + NETCHESSZX_STJ_INFO_DATE) ==
          NETCHESSZX_STJ_FAT_DATE(2026u, 11u, 30u));
    CHECK(sample_word(info + NETCHESSZX_STJ_INFO_TIME) ==
          NETCHESSZX_STJ_FAT_TIME(16u, 5u, 0u));
    CHECK(NETCHESSZX_STJ_FAT_DATE(2026u, 11u, 30u) == 0x5d7eu);
    CHECK(NETCHESSZX_STJ_FAT_TIME(16u, 5u, 59u) == 0x80bdu);
    for (i = 0u; i < NETCHESSZX_STJ_INFO_RESERVED_SIZE; ++i) {
        CHECK(info[NETCHESSZX_STJ_INFO_RESERVED + i] == 0u);
    }
}

int main(void)
{
    uint8_t bytes[8];
    uint16_t out[4];
    uint16_t count;
    uint16_t e2e4;
    uint16_t rec;

    e2e4 = NETCHESSZX_JOURNAL_PACK_MOVE(52u, 36u, 0u);
    bytes[0] = (uint8_t)e2e4;
    bytes[1] = (uint8_t)(e2e4 >> 8);
    bytes[2] = (uint8_t)NETCHESSZX_JOURNAL_UNDO_ONE;
    bytes[3] = (uint8_t)(NETCHESSZX_JOURNAL_UNDO_ONE >> 8);
    CHECK(netchesszx_journal_decode(bytes, 4u, out, 4u, &count) ==
          NETCHESSZX_JOURNAL_OK);
    CHECK(count == 2u);
    CHECK(out[0] == e2e4);
    CHECK(NETCHESSZX_JOURNAL_FROM(out[0]) == 52u);
    CHECK(NETCHESSZX_JOURNAL_TO(out[0]) == 36u);
    CHECK(out[1] == NETCHESSZX_JOURNAL_UNDO_ONE);

    CHECK(netchesszx_journal_decode(bytes, 3u, out, 4u, &count) ==
          NETCHESSZX_JOURNAL_ERR_SIZE);
    rec = 0x8001u;
    bytes[0] = (uint8_t)rec;
    bytes[1] = (uint8_t)(rec >> 8);
    CHECK(netchesszx_journal_decode(bytes, 2u, out, 4u, &count) ==
          NETCHESSZX_JOURNAL_ERR_RECORD);
    CHECK(netchesszx_journal_decode(bytes, 2u, out, 0u, &count) ==
          NETCHESSZX_JOURNAL_ERR_ROOM);

    CHECK(netchesszx_crc16_ccitt(NETCHESSZX_STJ_CRC_INIT, 0, 0u) ==
          NETCHESSZX_STJ_CRC_INIT);

    test_stj2_encoding();

    if (failures != 0u) {
        return 1;
    }
    puts("journal decode and STJ2 encoding ok");
    return 0;
}
