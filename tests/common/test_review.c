#include "common/savegame/review.h"
#include "common/savegame/journal.h"
#include "common/savegame/savegame_wire.h"

#include <stdio.h>
#include <string.h>

#include "stj_samples.h"

static unsigned failures;

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #expr); \
        ++failures; \
    } \
} while (0)

static void put_word(uint8_t *bytes, uint16_t value)
{
    bytes[0] = (uint8_t)value;
    bytes[1] = (uint8_t)(value >> 8);
}

static uint16_t records_crc(const uint16_t *records, uint16_t count)
{
    uint16_t crc = NETCHESSZX_STJ_CRC_INIT;
    uint16_t i;
    uint8_t bytes[2];

    for (i = 0u; i < count; ++i) {
        put_word(bytes, records[i]);
        crc = netchesszx_crc16_ccitt(crc, bytes, sizeof(bytes));
    }
    return crc;
}

static void header_crc_size(uint8_t *bytes, uint16_t size)
{
    put_word(bytes + 14u, 0u);
    put_word(bytes + 14u, netchesszx_crc16_ccitt(
        NETCHESSZX_STJ_CRC_INIT, bytes, size));
}

static void header_crc(uint8_t bytes[76])
{
    header_crc_size(bytes, 76u);
}

static void snapshot_crc(uint8_t wire[45])
{
    uint8_t crc = 0u;
    unsigned i;
    unsigned bit;

    for (i = 0u; i < 44u; ++i) {
        crc ^= wire[i];
        for (bit = 0u; bit < 8u; ++bit) {
            crc = (uint8_t)((crc << 1) ^ ((crc & 0x80u) ? 7u : 0u));
        }
    }
    wire[44] = crc;
}

static void make_header(uint8_t bytes[76], uint16_t count, uint16_t crc,
                        uint8_t complete)
{
    static const char initial[] =
        "rnbqkbnrpppppppp................................PPPPPPPPRNBQKBNR";
    netchesszx_save_state_t state = {0};
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];

    memcpy(state.cells, initial, 64u);
    state.castle = 15u;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    CHECK(netchesszx_save_wire_pack(wire, sizeof(wire), &state) == 0);
    memset(bytes, 0, 76u);
    memcpy(bytes, "STJ1", 4u);
    bytes[4] = 1u;
    bytes[5] = complete;
    put_word(bytes + 6u, 76u);
    put_word(bytes + 8u, count);
    put_word(bytes + 10u, crc);
    CHECK(netchesszx_save_wire_b64_encode((char *)bytes + 16u, 60u,
                                          wire, sizeof(wire)) == 0);
    header_crc(bytes);
}

static netchesszx_review_header_t metadata(const uint16_t *records,
                                          uint16_t count)
{
    uint8_t bytes[76];
    uint8_t before[76];
    netchesszx_review_header_t out;

    make_header(bytes, count, records_crc(records, count), 1u);
    memcpy(before, bytes, sizeof(bytes));
    CHECK(netchesszx_review_header(bytes, sizeof(bytes), &out) == 0);
    CHECK(memcmp(bytes, before, sizeof(bytes)) == 0);
    return out;
}

static void rejected_header(const uint8_t *bytes, size_t len, int error)
{
    netchesszx_review_header_t out;
    netchesszx_review_header_t before;
    uint8_t input[76];

    memset(&out, 0xa5, sizeof(out));
    memcpy(&before, &out, sizeof(out));
    memcpy(input, bytes, sizeof(input));
    CHECK(netchesszx_review_header(bytes, len, &out) == error);
    CHECK(memcmp(&out, &before, sizeof(out)) == 0);
    CHECK(memcmp(input, bytes, sizeof(input)) == 0);
}

static void test_headers(void)
{
    static const uint8_t offsets[] = {0u, 3u, 4u, 5u, 6u, 7u, 12u, 13u};
    uint8_t valid[76];
    uint8_t bytes[76];
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    netchesszx_review_header_t out;
    size_t i;

    CHECK(netchesszx_crc16_ccitt(0xffffu, (const uint8_t *)"123456789", 9u)
          == 0x29b1u);
    make_header(valid, 0u, 0xffffu, 1u);
    CHECK(netchesszx_review_header(valid, 76u, &out) == 0);
    CHECK(out.complete == 1u && out.record_count == 0u);
    CHECK(out.body_crc == 0xffffu && out.snapshot.ply == 0u);
    CHECK(out.snapshot.cells[4] == 'k' && out.snapshot.cells[60] == 'K');
    for (i = 0u; i < 76u; ++i) {
        rejected_header(valid, i, NETCHESSZX_REVIEW_ERR_SIZE);
    }
    rejected_header(valid, 77u, NETCHESSZX_REVIEW_ERR_SIZE);
    for (i = 0u; i < sizeof(offsets); ++i) {
        memcpy(bytes, valid, sizeof(bytes));
        bytes[offsets[i]] ^= offsets[i] == 5u ? 2u : 1u;
        header_crc(bytes);
        rejected_header(bytes, 76u, NETCHESSZX_REVIEW_ERR_HEADER);
    }
    memcpy(bytes, valid, sizeof(bytes));
    bytes[14] ^= 1u;
    rejected_header(bytes, 76u, NETCHESSZX_REVIEW_ERR_CRC);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[16] = '@';
    header_crc(bytes);
    rejected_header(bytes, 76u, NETCHESSZX_REVIEW_ERR_SNAPSHOT);
    memcpy(bytes, valid, sizeof(bytes));
    CHECK(netchesszx_save_wire_b64_decode(wire, sizeof(wire),
          (const char *)valid + 16u, 60u) == 0);
    wire[44] ^= 1u;
    CHECK(netchesszx_save_wire_b64_encode((char *)bytes + 16u, 60u,
                                          wire, sizeof(wire)) == 0);
    header_crc(bytes);
    rejected_header(bytes, 76u, NETCHESSZX_REVIEW_ERR_SNAPSHOT);
    wire[37] = 100u;
    snapshot_crc(wire);
    CHECK(netchesszx_save_wire_b64_encode((char *)bytes + 16u, 60u,
                                          wire, sizeof(wire)) == 0);
    header_crc(bytes);
    rejected_header(bytes, 76u, NETCHESSZX_REVIEW_ERR_SNAPSHOT);
    make_header(bytes, 32768u, 0xffffu, 1u);
    rejected_header(bytes, 76u, NETCHESSZX_REVIEW_ERR_SIZE);
    make_header(bytes, 32767u, 0xffffu, 1u);
    CHECK(netchesszx_review_header(bytes, 76u, &out) == 0);
    make_header(bytes, 0u, 0xffffu, 0u);
    CHECK(netchesszx_review_header(bytes, 76u, &out) ==
          NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    CHECK(out.complete == 0u && out.record_count == 0u);
    make_header(bytes, 3u, 0x1234u, 0u);
    CHECK(netchesszx_review_header(bytes, 76u, &out) ==
          NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    CHECK(out.complete == 0u && out.record_count == 3u);
    CHECK(netchesszx_review_header(0, 76u, &out) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_header(valid, 76u, 0) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    /* A Qt legacy snapshot is not a truncated STJ1 history. */
    rejected_header(valid + 0u, 60u, NETCHESSZX_REVIEW_ERR_SIZE);
}

static void rejected_end(netchesszx_review_scan_t *scan, int error)
{
    uint16_t ply = 0xaaaau;
    uint16_t move = 0xbbbbu;

    CHECK(netchesszx_review_scan_end(scan, &ply, &move) == error);
    CHECK(ply == 0xaaaau && move == 0xbbbbu);
    CHECK(netchesszx_review_scan_record(scan, 1u) == error);
    CHECK(netchesszx_review_scan_end(scan, &ply, &move) == error);
    CHECK(ply == 0xaaaau && move == 0xbbbbu);
}

static void test_scan_errors(void)
{
    static const uint16_t records[] = {1u, 2u, NETCHESSZX_JOURNAL_UNDO_ONE};
    static const uint16_t invalid[] = {0x5000u, 0x6000u, 0x7000u,
                                      0x8001u, 0x8100u, 0xffffu};
    netchesszx_review_header_t header = metadata(records, 3u);
    netchesszx_review_scan_t scan;
    uint16_t ply;
    uint16_t move;
    size_t i;

    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) == 0);
    CHECK(netchesszx_review_scan_record(&scan, records[0]) == 0);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_SIZE);
    CHECK(netchesszx_review_scan_begin(&scan, &header, 4u) ==
          NETCHESSZX_REVIEW_ERR_TARGET);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_TARGET);
    CHECK(netchesszx_review_scan_begin(&scan, &header, 2u) == 0);
    for (i = 0u; i < 3u; ++i) {
        CHECK(netchesszx_review_scan_record(&scan, records[i]) == 0);
    }
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_TARGET);
    header.body_crc ^= 1u;
    CHECK(netchesszx_review_scan_begin(&scan, &header, 1u) == 0);
    for (i = 0u; i < 3u; ++i) {
        CHECK(netchesszx_review_scan_record(&scan, records[i]) == 0);
    }
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_CRC);
    for (i = 0u; i < sizeof(invalid) / sizeof(invalid[0]); ++i) {
        header = metadata(invalid + i, 1u);
        CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) == 0);
        CHECK(netchesszx_review_scan_record(&scan, invalid[i]) ==
              NETCHESSZX_REVIEW_ERR_RECORD);
        rejected_end(&scan, NETCHESSZX_REVIEW_ERR_RECORD);
    }
    header = metadata(records, 3u);
    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) == 0);
    CHECK(netchesszx_review_scan_record(&scan, NETCHESSZX_JOURNAL_UNDO_ONE)
          == NETCHESSZX_REVIEW_ERR_RECORD);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_RECORD);
    header = metadata(0, 0u);
    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) == 0);
    CHECK(netchesszx_review_scan_end(&scan, &ply, &move) == 0);
    CHECK(ply == 0u && move == 0u);
    CHECK(netchesszx_review_scan_record(&scan, 1u) ==
          NETCHESSZX_REVIEW_ERR_SIZE);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_SIZE);
    header.complete = 0u;
    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) ==
          NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    rejected_end(&scan, NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    header = metadata(records, 3u);
    header.complete = 0u;
    CHECK(netchesszx_review_scan_begin(&scan, &header, 1u) ==
          NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    rejected_end(&scan, NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    CHECK(netchesszx_review_scan_begin(&scan, 0, 0u) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_scan_begin(0, &header, 0u) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_scan_record(0, 0u) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_scan_end(0, &ply, &move) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    header = metadata(0, 0u);
    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) == 0);
    CHECK(netchesszx_review_scan_end(&scan, 0, &move) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) == 0);
    CHECK(netchesszx_review_scan_end(&scan, &ply, 0) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    header.record_count = 32768u;
    CHECK(netchesszx_review_scan_begin(&scan, &header, 0u) ==
          NETCHESSZX_REVIEW_ERR_SIZE);
    rejected_end(&scan, NETCHESSZX_REVIEW_ERR_SIZE);
}

static void check_all_targets(const uint16_t *records, uint16_t count)
{
    uint16_t stack[256];
    uint16_t before[256];
    uint16_t depth = 0u;
    uint16_t i;
    uint16_t target;
    uint16_t ply;
    uint16_t move;
    netchesszx_review_header_t header = metadata(records, count);
    netchesszx_review_header_t original;
    netchesszx_review_scan_t scan;

    CHECK(count <= 256u);
    memcpy(&original, &header, sizeof(header));
    memcpy(before, records, count * sizeof(*records));
    for (i = 0u; i < count; ++i) {
        if (records[i] == NETCHESSZX_JOURNAL_UNDO_ONE) {
            CHECK(depth != 0u);
            --depth;
        } else {
            stack[depth++] = records[i];
        }
    }
    for (target = 0u; target <= count; ++target) {
        CHECK(netchesszx_review_scan_begin(&scan, &header, target) == 0);
        for (i = 0u; i < count; ++i) {
            CHECK(netchesszx_review_scan_record(&scan, records[i]) == 0);
        }
        ply = 0xaaaau;
        move = 0xbbbbu;
        if (target <= depth) {
            CHECK(netchesszx_review_scan_end(&scan, &ply, &move) == 0);
            CHECK(ply == depth);
            CHECK(move == (target == 0u ? 0u : stack[target - 1u]));
        } else {
            CHECK(netchesszx_review_scan_end(&scan, &ply, &move) ==
                  NETCHESSZX_REVIEW_ERR_TARGET);
            CHECK(ply == 0xaaaau && move == 0xbbbbu);
        }
    }
    CHECK(memcmp(records, before, count * sizeof(*records)) == 0);
    CHECK(memcmp(&header, &original, sizeof(header)) == 0);
}

static void test_final_line(void)
{
    static const uint16_t branches[] = {1u, 2u, 0x8000u, 3u, 4u,
        0x8000u, 0x8000u, 0x8000u, 5u, 6u, 0x8000u, 7u};
    static const uint16_t empty_line[] = {1u, 2u, 0x8000u, 0x8000u};
    uint16_t records[256];
    uint16_t depth;
    uint16_t i;
    uint16_t run;
    uint32_t seed = 0x53a7b19du;

    check_all_targets(branches, sizeof(branches) / sizeof(branches[0]));
    check_all_targets(empty_line, sizeof(empty_line) / sizeof(empty_line[0]));
    for (run = 0u; run < 32u; ++run) {
        depth = 0u;
        for (i = 0u; i < 256u; ++i) {
            seed = seed * 1664525u + 1013904223u;
            if (depth != 0u && (seed >> 28) < 7u) {
                records[i] = NETCHESSZX_JOURNAL_UNDO_ONE;
                --depth;
            } else {
                records[i] = NETCHESSZX_JOURNAL_PACK_MOVE(
                    (seed >> 8) & 63u, (seed >> 16) & 63u, seed % 5u);
                ++depth;
            }
        }
        check_all_targets(records, 256u);
    }
}

static void test_maximum(void)
{
    const uint16_t record = NETCHESSZX_JOURNAL_PACK_MOVE(52u, 36u, 0u);
    netchesszx_review_header_t header = metadata(0, 0u);
    netchesszx_review_scan_t scan;
    uint8_t bytes[2];
    uint16_t i;
    uint16_t ply;
    uint16_t move;

    header.record_count = NETCHESSZX_REVIEW_MAX_RECORDS;
    put_word(bytes, record);
    for (i = 0u; i < header.record_count; ++i) {
        header.body_crc = netchesszx_crc16_ccitt(header.body_crc,
                                                 bytes, sizeof(bytes));
    }
    CHECK(netchesszx_review_scan_begin(&scan, &header, header.record_count)
          == 0);
    for (i = 0u; i < header.record_count; ++i) {
        CHECK(netchesszx_review_scan_record(&scan, record) == 0);
    }
    CHECK(netchesszx_review_scan_end(&scan, &ply, &move) == 0);
    CHECK(ply == header.record_count && move == record);
    CHECK(sizeof(scan) <= 20u);
}

/* --- STJ2 ---------------------------------------------------------------- */

#define V2_SIZE 108u
#define NOTE_TEXT(a, b) NETCHESSZX_JOURNAL_NOTE_TEXT((uint8_t)(a), (uint8_t)(b))
#define NOTE_START(len) NETCHESSZX_JOURNAL_NOTE_START(len)
#define UNDO NETCHESSZX_JOURNAL_UNDO_ONE
#define E2E4 NETCHESSZX_JOURNAL_PACK_MOVE(52u, 36u, 0u)
#define E7E5 NETCHESSZX_JOURNAL_PACK_MOVE(12u, 28u, 0u)

static void make_header_v2(uint8_t bytes[108], uint16_t count, uint16_t crc,
                           uint8_t complete, uint8_t notes)
{
    make_header(bytes, count, crc, complete);
    memset(bytes + 76u, 0, 32u);
    memcpy(bytes, "STJ2", 4u);
    bytes[4] = 2u;
    put_word(bytes + 6u, V2_SIZE);
    memcpy(bytes + 76u + NETCHESSZX_STJ_INFO_WHITE, "ANA", 3u);
    memcpy(bytes + 76u + NETCHESSZX_STJ_INFO_BLACK, "BEA_2", 5u);
    bytes[76u + NETCHESSZX_STJ_INFO_LINK] = NETCHESSZX_STJ_LINK_DIRECT;
    bytes[76u + NETCHESSZX_STJ_INFO_NOTES] = notes;
    header_crc_size(bytes, V2_SIZE);
}

static netchesszx_review_header_t metadata_v2(const uint16_t *words,
                                             uint16_t count, uint8_t notes,
                                             uint8_t complete)
{
    uint8_t bytes[V2_SIZE];
    netchesszx_review_header_t out;

    memset(&out, 0, sizeof(out));
    make_header_v2(bytes, count, records_crc(words, count), complete, notes);
    CHECK(netchesszx_review_header(bytes, sizeof(bytes), &out) ==
          (complete ? 0 : NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE));
    CHECK(out.version == 2u && out.header_size == V2_SIZE);
    return out;
}

static void rejected_header_v2(const uint8_t *bytes, size_t len, int error)
{
    netchesszx_review_header_t out;
    netchesszx_review_header_t before;
    uint8_t input[V2_SIZE];

    memset(&out, 0xa5, sizeof(out));
    memcpy(&before, &out, sizeof(out));
    memcpy(input, bytes, sizeof(input));
    CHECK(netchesszx_review_header(bytes, len, &out) == error);
    CHECK(memcmp(&out, &before, sizeof(out)) == 0);
    CHECK(memcmp(input, bytes, sizeof(input)) == 0);
}

static void words_bytes(uint8_t *out, const uint16_t *words, uint16_t count)
{
    uint16_t i;

    for (i = 0u; i < count; ++i) {
        put_word(out + 2u * i, words[i]);
    }
}

/* Every reader of one body: the line scan, the form check and the notes. */
static int scan_words(const netchesszx_review_header_t *header,
                      const uint16_t *words, uint16_t count, uint16_t target,
                      uint16_t *ply, uint16_t *move)
{
    netchesszx_review_scan_t scan;
    uint16_t i;

    netchesszx_review_scan_begin(&scan, header, target);
    for (i = 0u; i < count; ++i) {
        netchesszx_review_scan_record(&scan, words[i]);
    }
    return netchesszx_review_scan_end(&scan, ply, move);
}

static void rejected_body(const uint16_t *words, uint16_t count, uint8_t notes,
                          uint16_t bad_index)
{
    static uint8_t body[2u * 64u];
    netchesszx_review_header_t header = metadata_v2(words, count, notes, 1u);
    netchesszx_review_note_t kept[4];
    uint16_t ply = 0xaaaau;
    uint16_t move = 0xbbbbu;
    uint16_t bad = 0xccccu;
    uint16_t n = 0xddddu;

    CHECK(count <= 64u);
    words_bytes(body, words, count);
    CHECK(scan_words(&header, words, count, 0u, &ply, &move) ==
          NETCHESSZX_REVIEW_ERR_RECORD);
    CHECK(ply == 0xaaaau && move == 0xbbbbu);
    CHECK(netchesszx_review_body_form(&header, body, 2u * count, &bad) ==
          NETCHESSZX_REVIEW_ERR_RECORD);
    CHECK(bad == bad_index);
    CHECK(netchesszx_review_notes(&header, body, 2u * count, kept, 4u, &n) ==
          NETCHESSZX_REVIEW_ERR_RECORD);
    CHECK(n == 0u);
    /* A partial history is checked for form just the same, except that it
       may end inside a note (the torn append that made it partial). */
    header = metadata_v2(words, count, notes, 0u);
    CHECK(netchesszx_review_body_form(&header, body, 2u * count, 0) ==
          (bad_index < count ? NETCHESSZX_REVIEW_ERR_RECORD : NETCHESSZX_REVIEW_OK));
}

/* Kept notes after a valid body, each "ply:text", joined by '|'. */
static int kept_notes(const uint16_t *words, uint16_t count, uint8_t notes,
                      const char *expected)
{
    static uint8_t body[2u * 64u];
    char joined[256];
    netchesszx_review_header_t header = metadata_v2(words, count, notes, 1u);
    netchesszx_review_note_t kept[8];
    uint16_t n;
    uint16_t i;
    uint16_t ply;
    uint16_t move;
    size_t used = 0u;

    words_bytes(body, words, count);
    if (scan_words(&header, words, count, 0u, &ply, &move) != 0 ||
        netchesszx_review_body_form(&header, body, 2u * count, 0) != 0 ||
        netchesszx_review_notes(&header, body, 2u * count, kept, 8u, &n) != 0) {
        return 0;
    }
    joined[0] = '\0';
    for (i = 0u; i < n; ++i) {
        CHECK(kept[i].len == strlen(kept[i].text));
        used += (size_t)sprintf(joined + used, "%s%u:%s", i ? "|" : "",
                                (unsigned)kept[i].ply, kept[i].text);
    }
    if (strcmp(joined, expected) != 0) {
        fprintf(stderr, "notes \"%s\" != \"%s\"\n", joined, expected);
        return 0;
    }
    return 1;
}

static void test_headers_v2(void)
{
    uint8_t valid[V2_SIZE + 2u];
    uint8_t bytes[V2_SIZE + 2u];
    netchesszx_review_header_t out;
    size_t i;

    memset(valid, 0, sizeof(valid));
    make_header_v2(valid, 0u, 0xffffu, 1u, 0u);
    CHECK(netchesszx_review_header_size(valid, sizeof(valid)) == 108);
    CHECK(netchesszx_review_header_size(valid, 8u) == 108);
    CHECK(netchesszx_review_header_size(valid, 7u) ==
          NETCHESSZX_REVIEW_ERR_SIZE);
    CHECK(netchesszx_review_header_size(0, 8u) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_header(valid, V2_SIZE, &out) == 0);
    CHECK(out.version == 2u && out.header_size == V2_SIZE);
    CHECK(out.complete == 1u && out.record_count == 0u &&
          out.body_crc == 0xffffu);
    CHECK(memcmp(out.info, valid + 76u, 32u) == 0);
    CHECK(out.snapshot.cells[4] == 'k' && out.snapshot.cells[60] == 'K');
    for (i = 0u; i < V2_SIZE; ++i) {
        rejected_header_v2(valid, i, NETCHESSZX_REVIEW_ERR_SIZE);
    }
    rejected_header_v2(valid, V2_SIZE + 1u, NETCHESSZX_REVIEW_ERR_SIZE);

    /* Newer versions are their own error, whatever else the header says. */
    memcpy(bytes, valid, sizeof(bytes));
    bytes[3] = '3';
    bytes[4] = 3u;
    CHECK(netchesszx_review_header_size(bytes, 8u) ==
          NETCHESSZX_REVIEW_ERR_VERSION);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_VERSION);
    rejected_header_v2(bytes, 76u, NETCHESSZX_REVIEW_ERR_VERSION);
    bytes[4] = 0xffu;
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_VERSION);
    rejected_header_v2(bytes, 7u, NETCHESSZX_REVIEW_ERR_SIZE);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[4] = 3u;
    header_crc_size(bytes, V2_SIZE);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_VERSION);

    /* Magic, version and header size must agree. */
    memcpy(bytes, valid, sizeof(bytes));
    bytes[4] = 1u;
    header_crc_size(bytes, V2_SIZE);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_HEADER);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[3] = '1';
    header_crc_size(bytes, V2_SIZE);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_HEADER);
    memcpy(bytes, valid, sizeof(bytes));
    put_word(bytes + 6u, 76u);
    header_crc_size(bytes, 76u);
    rejected_header_v2(bytes, 76u, NETCHESSZX_REVIEW_ERR_HEADER);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[4] = 0u;
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_HEADER);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[5] = 3u;
    header_crc_size(bytes, V2_SIZE);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_HEADER);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[13] = 1u;
    header_crc_size(bytes, V2_SIZE);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_HEADER);

    /* The CRC covers INFO; the reserved INFO bytes are kept raw, unchecked. */
    memcpy(bytes, valid, sizeof(bytes));
    bytes[76u + NETCHESSZX_STJ_INFO_NOTES] ^= 1u;
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_CRC);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[107] ^= 0x40u;
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_CRC);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[14] ^= 1u;
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_CRC);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[76u + NETCHESSZX_STJ_INFO_RESERVED] = 0x5au;
    header_crc_size(bytes, V2_SIZE);
    CHECK(netchesszx_review_header(bytes, V2_SIZE, &out) == 0);
    CHECK(out.info[NETCHESSZX_STJ_INFO_RESERVED] == 0x5au);
    memcpy(bytes, valid, sizeof(bytes));
    bytes[16] = '@';
    header_crc_size(bytes, V2_SIZE);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_SNAPSHOT);

    make_header_v2(bytes, 32768u, 0xffffu, 1u, 0u);
    rejected_header_v2(bytes, V2_SIZE, NETCHESSZX_REVIEW_ERR_SIZE);
    make_header_v2(bytes, 32767u, 0xffffu, 1u, 0u);
    CHECK(netchesszx_review_header(bytes, V2_SIZE, &out) == 0);
    make_header_v2(bytes, 2u, 0x1234u, 0u, 1u);
    CHECK(netchesszx_review_header(bytes, V2_SIZE, &out) ==
          NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    CHECK(out.complete == 0u && out.record_count == 2u && out.version == 2u);

    /* STJ1 reports its version and leaves INFO zero. */
    memset(bytes, 0x77, sizeof(bytes));
    make_header(bytes, 0u, 0xffffu, 1u);
    CHECK(netchesszx_review_header_size(bytes, 76u) == 76);
    CHECK(netchesszx_review_header(bytes, 76u, &out) == 0);
    CHECK(out.version == 1u && out.header_size == 76u);
    for (i = 0u; i < sizeof(out.info); ++i) {
        CHECK(out.info[i] == 0u);
    }
    bytes[4] = 3u;
    CHECK(netchesszx_review_header(bytes, 76u, &out) ==
          NETCHESSZX_REVIEW_ERR_VERSION);
}

static void test_info(void)
{
    const uint8_t *raw = stj_sample_v2 + NETCHESSZX_STJ_INFO_OFFSET;
    uint8_t packed[32];
    uint8_t before[32];
    uint8_t odd[32];
    netchesszx_stj_info_t info;
    netchesszx_stj_info_t bad;

    netchesszx_stj_info_unpack(raw, &info);
    CHECK(strcmp(info.white, "IGNACIO") == 0 && strcmp(info.black, "PEPE") == 0);
    CHECK(info.link == NETCHESSZX_STJ_LINK_MQTT);
    CHECK(info.result == NETCHESSZX_STJ_RESULT_NONE &&
          info.reason == NETCHESSZX_STJ_REASON_NONE);
    CHECK(info.notes == 6u && info.date == 0x5d7eu && info.time == 0x80a0u);
    memset(packed, 0xee, sizeof(packed));
    CHECK(netchesszx_stj_info_pack(packed, &info) == 0);
    CHECK(memcmp(packed, raw, sizeof(packed)) == 0);

    memcpy(before, packed, sizeof(packed));
    bad = info;
    strcpy(bad.white, "ignacio");
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    bad = info;
    strcpy(bad.black, "A B");
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    bad = info;
    memset(bad.white, 'W', sizeof(bad.white));
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    bad = info;
    bad.link = 4u;
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    bad = info;
    bad.result = 4u;
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    bad = info;
    bad.reason = 5u;
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    bad = info;
    bad.notes = 65u;
    CHECK(netchesszx_stj_info_pack(packed, &bad) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(memcmp(packed, before, sizeof(packed)) == 0);
    CHECK(netchesszx_stj_info_pack(0, &info) == NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_stj_info_pack(packed, 0) == NETCHESSZX_REVIEW_ERR_ARGUMENT);

    /* Ten characters fill a name with no NUL; empty means unknown. */
    bad = info;
    strcpy(bad.white, "ABCDEFGHIJ");
    bad.black[0] = '\0';
    bad.link = NETCHESSZX_STJ_LINK_MATCH;
    bad.result = NETCHESSZX_STJ_RESULT_DRAW;
    bad.reason = NETCHESSZX_STJ_REASON_DRAW_AGREED;
    bad.notes = NETCHESSZX_STJ_NOTES_MAX;
    CHECK(netchesszx_stj_info_pack(packed, &bad) == 0);
    CHECK(memcmp(packed, "ABCDEFGHIJ\0\0", 12u) == 0);
    netchesszx_stj_info_unpack(packed, &info);
    CHECK(strcmp(info.white, "ABCDEFGHIJ") == 0 && info.black[0] == '\0');
    CHECK(info.link == 3u && info.result == 3u && info.reason == 4u &&
          info.notes == 64u);

    /* Display decoding never trusts the bytes it shows. */
    memset(odd, 0, sizeof(odd));
    memcpy(odd, "AB c\x01", 5u);
    memcpy(odd + 10u, "XYZXYZXYZX", 10u);
    odd[NETCHESSZX_STJ_INFO_LINK] = 9u;
    netchesszx_stj_info_unpack(odd, &info);
    CHECK(strcmp(info.white, "AB???") == 0);
    CHECK(strcmp(info.black, "XYZXYZXYZX") == 0 && info.link == 9u);
}

static void test_notes(void)
{
    static const uint16_t valid[] = {
        NOTE_START(3u), NOTE_TEXT('a', 'b'), NOTE_TEXT('c', 'X'),
        E2E4, NOTE_START(0u), E7E5, NOTE_START(2u), NOTE_TEXT('o', 'k')};
    static const uint16_t last_wins[] = {
        E2E4, NOTE_START(1u), NOTE_TEXT('a', ' '),
        NOTE_START(1u), NOTE_TEXT('b', ' ')};
    static const uint16_t empty_deletes[] = {
        E2E4, NOTE_START(1u), NOTE_TEXT('a', ' '), NOTE_START(0u)};
    static const uint16_t undo_drops[] = {
        NOTE_START(1u), NOTE_TEXT('z', ' '), E2E4,
        NOTE_START(1u), NOTE_TEXT('a', ' '), UNDO, E2E4};
    static const uint16_t undo_keeps[] = {
        E2E4, NOTE_START(1u), NOTE_TEXT('a', ' '), E7E5, UNDO};
    static const uint16_t full[] = {
        NOTE_START(32u),
        NOTE_TEXT(' ', '!'), NOTE_TEXT('~', '}'), NOTE_TEXT('0', '9'),
        NOTE_TEXT('A', 'Z'), NOTE_TEXT('a', 'z'), NOTE_TEXT('-', '_'),
        NOTE_TEXT('.', ','), NOTE_TEXT(':', ';'), NOTE_TEXT('(', ')'),
        NOTE_TEXT('[', ']'), NOTE_TEXT('{', '|'), NOTE_TEXT('"', '\''),
        NOTE_TEXT('#', '$'), NOTE_TEXT('%', '&'), NOTE_TEXT('*', '+'),
        NOTE_TEXT('/', '?')};
    static const uint16_t long_start[] = {NOTE_START(33u)};
    static const uint16_t move_in_note[] = {NOTE_START(2u), E2E4};
    static const uint16_t undo_in_note[] = {E2E4, NOTE_START(4u),
                                            NOTE_TEXT('a', 'b'), UNDO};
    static const uint16_t stray_text[] = {E2E4, NOTE_TEXT('a', 'b')};
    static const uint16_t low_text[] = {NOTE_START(2u), 0xa01fu};
    static const uint16_t high_text[] = {NOTE_START(2u), 0xff41u};
    static const uint16_t reserved_text[] = {NOTE_START(2u), 0x9f41u};
    static const uint16_t control[] = {E2E4, 0x8001u};
    static const uint16_t reserved[] = {E2E4, 0x8200u};
    static const uint16_t reserved_top[] = {0x9fffu};
    static const uint16_t cut_short[] = {E2E4, NOTE_START(3u),
                                         NOTE_TEXT('a', 'b')};
    static const uint16_t one_note[] = {NOTE_START(0u)};
    static uint16_t many[64u * 18u + 2u];
    static uint8_t body[sizeof(many)];
    static netchesszx_review_note_t kept[64];
    netchesszx_review_header_t header;
    netchesszx_review_header_t v1;
    uint16_t count = 0u;
    uint16_t n;
    uint16_t i;
    uint16_t k;
    uint16_t ply;
    uint16_t move;

    CHECK(kept_notes(valid, 8u, 3u, "0:abc|2:ok"));
    CHECK(kept_notes(last_wins, 5u, 2u, "1:b"));
    CHECK(kept_notes(empty_deletes, 4u, 2u, ""));
    CHECK(kept_notes(undo_drops, 7u, 2u, "0:z"));
    CHECK(kept_notes(undo_keeps, 5u, 1u, "1:a"));
    CHECK(kept_notes(full, 17u, 1u,
                     "0: !~}09AZaz-_.,:;()[]{|\"'#$%&*+/?"));
    header = metadata_v2(valid, 8u, 3u, 1u);
    CHECK(scan_words(&header, valid, 8u, 2u, &ply, &move) == 0);
    CHECK(ply == 2u && move == E7E5);

    rejected_body(long_start, 1u, 1u, 0u);
    rejected_body(move_in_note, 2u, 1u, 1u);
    rejected_body(undo_in_note, 4u, 1u, 3u);
    rejected_body(stray_text, 2u, 0u, 1u);
    rejected_body(low_text, 2u, 1u, 1u);
    rejected_body(high_text, 2u, 1u, 1u);
    rejected_body(reserved_text, 2u, 1u, 1u);
    rejected_body(control, 2u, 0u, 1u);
    rejected_body(reserved, 2u, 0u, 1u);
    rejected_body(reserved_top, 1u, 0u, 0u);
    rejected_body(cut_short, 3u, 1u, 3u);
    /* INFO.NOTES is the writer's cap counter, not checked against the body:
       a cold resume restarts it while the body keeps its notes. */
    CHECK(kept_notes(valid, 8u, 0u, "0:abc|2:ok"));
    CHECK(kept_notes(valid, 8u, 4u, "0:abc|2:ok"));
    CHECK(kept_notes(one_note, 1u, 0u, ""));
    CHECK(kept_notes(valid, 0u, 1u, ""));

    /* STJ1 keeps UNDO_ONE as its only control. */
    v1 = metadata(one_note, 1u);
    CHECK(v1.version == 1u);
    CHECK(scan_words(&v1, one_note, 1u, 0u, &ply, &move) ==
          NETCHESSZX_REVIEW_ERR_RECORD);
    words_bytes(body, one_note, 1u);
    CHECK(netchesszx_review_body_form(&v1, body, 2u, 0) ==
          NETCHESSZX_REVIEW_ERR_RECORD);

    /* 64 notes of 32 characters, one per ply. */
    for (i = 0u; i < 64u; ++i) {
        many[count++] = NETCHESSZX_JOURNAL_PACK_MOVE(i & 63u, (i + 9u) & 63u,
                                                     0u);
        many[count++] = NOTE_START(32u);
        for (k = 0u; k < 16u; ++k) {
            many[count++] = NOTE_TEXT('A' + (i % 26u), '0' + (k % 10u));
        }
    }
    words_bytes(body, many, count);
    header = metadata_v2(many, count, 64u, 1u);
    CHECK(scan_words(&header, many, count, 64u, &ply, &move) == 0);
    CHECK(ply == 64u);
    CHECK(netchesszx_review_body_form(&header, body, 2u * count, 0) == 0);
    CHECK(netchesszx_review_notes(&header, body, 2u * count, kept, 64u, &n)
          == 0);
    CHECK(n == 64u);
    for (i = 0u; i < n; ++i) {
        CHECK(kept[i].ply == i + 1u && kept[i].len == 32u);
        CHECK(kept[i].text[0] == (char)('A' + i % 26u) && kept[i].text[31] == '5');
        CHECK(kept[i].text[32] == '\0');
    }
    CHECK(netchesszx_review_notes(&header, body, 2u * count, kept, 63u, &n)
          == NETCHESSZX_REVIEW_ERR_SIZE);
    CHECK(n == 0u);
    CHECK(netchesszx_review_body_form(&header, body, 2u * count - 2u, 0) ==
          NETCHESSZX_REVIEW_ERR_SIZE);
    /* More than 64 notes (a cold resume restarts the writer's counter) are
       still readable; the 65th, empty, deletes the note of ply 64. */
    many[count++] = NOTE_START(0u);
    words_bytes(body, many, count);
    header = metadata_v2(many, count, 0u, 1u);
    CHECK(scan_words(&header, many, count, 0u, &ply, &move) == 0);
    CHECK(netchesszx_review_body_form(&header, body, 2u * count, 0) == 0);
    CHECK(netchesszx_review_notes(&header, body, 2u * count, kept, 64u, &n) == 0);
    CHECK(n == 63u);

    /* A partial history has no plies to attach notes to. */
    header = metadata_v2(valid, 8u, 3u, 0u);
    words_bytes(body, valid, 8u);
    CHECK(netchesszx_review_body_form(&header, body, 16u, 0) == 0);
    CHECK(netchesszx_review_notes(&header, body, 16u, kept, 64u, &n) ==
          NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE);
    CHECK(netchesszx_review_notes(&header, body, 16u, 0, 0u, 0) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
    CHECK(netchesszx_review_body_form(0, body, 16u, 0) ==
          NETCHESSZX_REVIEW_ERR_ARGUMENT);
}

/* The mock's files, byte for byte: same game, STJ1 and STJ2. */
static void test_samples(void)
{
    static uint16_t words[64];
    static uint8_t copy[sizeof(stj_sample_v2)];
    const uint8_t *files[2];
    uint16_t sizes[2];
    netchesszx_review_header_t header;
    netchesszx_review_note_t kept[64];
    netchesszx_stj_info_t info;
    uint16_t count;
    uint16_t i;
    uint16_t n;
    uint16_t ply;
    uint16_t move;
    unsigned f;
    int hsize;

    files[0] = stj_sample_v1;
    files[1] = stj_sample_v2;
    sizes[0] = sizeof(stj_sample_v1);
    sizes[1] = sizeof(stj_sample_v2);
    for (f = 0u; f < 2u; ++f) {
        hsize = netchesszx_review_header_size(files[f], sizes[f]);
        CHECK(hsize == (f ? 108 : 76));
        CHECK(netchesszx_review_header(files[f], (size_t)hsize, &header) == 0);
        CHECK(header.version == f + 1u && header.header_size == hsize);
        count = header.record_count;
        CHECK(count == (f ? 52u : 9u) && count <= 64u);
        CHECK(sizes[f] == hsize + 2 * count);
        for (i = 0u; i < count; ++i) {
            words[i] = (uint16_t)(files[f][hsize + 2 * i] |
                                  (files[f][hsize + 2 * i + 1] << 8));
        }
        /* Final ply 7 matches the snapshot; ply 5 is the Bb5 replacement. */
        CHECK(scan_words(&header, words, count, 5u, &ply, &move) == 0);
        CHECK(ply == 7u && header.snapshot.ply == 7u);
        CHECK(move == NETCHESSZX_JOURNAL_PACK_MOVE(61u, 25u, 0u));
        CHECK(netchesszx_review_body_form(&header, files[f] + hsize,
                                          2u * count, 0) == 0);
        CHECK(netchesszx_review_notes(&header, files[f] + hsize, 2u * count,
                                      kept, 64u, &n) == 0);
        CHECK(n == (f ? 3u : 0u));
    }
    CHECK(kept[0].ply == 0u && strcmp(kept[0].text, "AMISTOSA CON PEPE") == 0);
    CHECK(kept[1].ply == 1u && strcmp(kept[1].text, "abro con e4") == 0);
    CHECK(kept[2].ply == 5u && strcmp(kept[2].text, "mejor la espanola") == 0);
    CHECK(kept[2].len == 17u);
    netchesszx_stj_info_unpack(header.info, &info);
    CHECK(strcmp(info.white, "IGNACIO") == 0 && info.notes == 6u);

    /* Newer version, bad header CRC, bad body CRC, bad size. */
    memcpy(copy, stj_sample_v2, sizeof(copy));
    copy[3] = '3';
    copy[4] = 3u;
    CHECK(netchesszx_review_header_size(copy, sizeof(copy)) ==
          NETCHESSZX_REVIEW_ERR_VERSION);
    CHECK(netchesszx_review_header(copy, 108u, &header) ==
          NETCHESSZX_REVIEW_ERR_VERSION);
    memcpy(copy, stj_sample_v2, sizeof(copy));
    copy[80] ^= 1u;
    CHECK(netchesszx_review_header(copy, 108u, &header) ==
          NETCHESSZX_REVIEW_ERR_CRC);
    memcpy(copy, stj_sample_v2, sizeof(copy));
    CHECK(netchesszx_review_header(copy, 76u, &header) ==
          NETCHESSZX_REVIEW_ERR_SIZE);
    CHECK(netchesszx_review_header(copy, 108u, &header) == 0);
    copy[120] ^= 1u;
    count = header.record_count;
    for (i = 0u; i < count; ++i) {
        words[i] = (uint16_t)(copy[108 + 2 * i] | (copy[109 + 2 * i] << 8));
    }
    CHECK(scan_words(&header, words, count, 0u, &ply, &move) ==
          NETCHESSZX_REVIEW_ERR_CRC);
    CHECK(netchesszx_review_body_form(&header, copy + 108, 2u * count - 2u,
                                      0) == NETCHESSZX_REVIEW_ERR_SIZE);
    CHECK(scan_words(&header, words, (uint16_t)(count - 1u), 0u, &ply, &move)
          == NETCHESSZX_REVIEW_ERR_SIZE);
}

int main(void)
{
    test_headers();
    test_scan_errors();
    test_final_line();
    test_maximum();
    test_headers_v2();
    test_info();
    test_notes();
    test_samples();
    if (failures != 0u) {
        return 1;
    }
    printf("review header/line scan ok (scan %lu B, header %lu B)\n",
           (unsigned long)sizeof(netchesszx_review_scan_t),
           (unsigned long)sizeof(netchesszx_review_header_t));
    return 0;
}
