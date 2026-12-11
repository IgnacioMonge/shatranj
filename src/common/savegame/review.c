#include "common/savegame/review.h"

#include <string.h>

#include "common/savegame/journal.h"
#include "common/savegame/savegame_wire.h"

enum {
    REVIEW_WORD_MOVE = 0,
    REVIEW_WORD_UNDO = 1,
    REVIEW_WORD_NOTE = 2
};

static uint16_t review_word(const uint8_t *bytes)
{
    return (uint16_t)bytes[0] | ((uint16_t)bytes[1] << 8);
}

static void review_put_word(uint8_t *bytes, uint16_t value)
{
    bytes[0] = (uint8_t)value;
    bytes[1] = (uint8_t)(value >> 8);
}

/* At the end of a complete body no note may be open. A partial history may
   end in a note cut short: the append that tore it is what made the history
   partial. INFO.NOTES is not checked against the body: it is the writer's
   cap counter since the game started or last resumed (a cold resume restarts
   it at 0 while the body keeps its notes), so it can only be a hint. */
static int review_notes_end(uint8_t text_left, uint8_t complete)
{
    return text_left == 0u || complete != NETCHESSZX_STJ_FLAG_COMPLETE;
}

/* One body word after the words before it: text_left is what the open note
   still needs and notes counts note records. Below version 2 the only
   control is UNDO_ONE. */
static int review_classify(uint8_t version, uint8_t *text_left,
                           uint16_t *notes, uint16_t record)
{
    if (*text_left != 0u) {
        if (!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(record)) {
            return NETCHESSZX_REVIEW_ERR_RECORD;
        }
        --*text_left;
        return REVIEW_WORD_NOTE;
    }
    if (!NETCHESSZX_JOURNAL_IS_CONTROL(record)) {
        return NETCHESSZX_JOURNAL_PROMO(record) > NETCHESSZX_JOURNAL_PROMO_MAX ?
            NETCHESSZX_REVIEW_ERR_RECORD : REVIEW_WORD_MOVE;
    }
    if (record == NETCHESSZX_JOURNAL_UNDO_ONE) {
        return REVIEW_WORD_UNDO;
    }
    if (version >= NETCHESSZX_STJ_VERSION2 &&
        NETCHESSZX_JOURNAL_IS_NOTE_START(record) &&
        NETCHESSZX_JOURNAL_NOTE_LEN(record) <= NETCHESSZX_JOURNAL_NOTE_MAX) {
        *text_left = NETCHESSZX_JOURNAL_NOTE_WORDS(
            NETCHESSZX_JOURNAL_NOTE_LEN(record));
        ++*notes;
        return REVIEW_WORD_NOTE;
    }
    return NETCHESSZX_REVIEW_ERR_RECORD;
}

static int review_name_char(uint8_t c)
{
    return (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
        c == '-' || c == '_';
}

int netchesszx_review_header_size(const uint8_t *bytes, size_t len)
{
    uint16_t size;

    if (bytes == 0) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    if (len < 8u) {
        return NETCHESSZX_REVIEW_ERR_SIZE;
    }
    if (memcmp(bytes, "STJ", 3u) != 0) {
        return NETCHESSZX_REVIEW_ERR_HEADER;
    }
    if (bytes[4] > NETCHESSZX_STJ_VERSION2) {
        return NETCHESSZX_REVIEW_ERR_VERSION;
    }
    size = review_word(bytes + 6u);
    if (bytes[3] == '1' && bytes[4] == NETCHESSZX_STJ_VERSION1 &&
        size == NETCHESSZX_STJ1_HEADER_SIZE) {
        return (int)size;
    }
    if (bytes[3] == '2' && bytes[4] == NETCHESSZX_STJ_VERSION2 &&
        size == NETCHESSZX_STJ2_HEADER_SIZE) {
        return (int)size;
    }
    return NETCHESSZX_REVIEW_ERR_HEADER;
}

int netchesszx_review_header(const uint8_t *bytes, size_t len,
                            netchesszx_review_header_t *out)
{
    static const uint8_t zero_crc[2] = {0u, 0u};
    netchesszx_review_header_t parsed = {0};
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    uint16_t crc;
    int size;

    if (bytes == 0 || out == 0) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    size = netchesszx_review_header_size(bytes, len);
    if (size < 0) {
        return size;
    }
    if (len != (size_t)size) {
        return NETCHESSZX_REVIEW_ERR_SIZE;
    }
    if ((bytes[5] & (uint8_t)~NETCHESSZX_STJ_FLAG_COMPLETE) != 0u ||
        review_word(bytes + 12u) != 0u) {
        return NETCHESSZX_REVIEW_ERR_HEADER;
    }
    parsed.record_count = review_word(bytes + 8u);
    if (parsed.record_count > NETCHESSZX_REVIEW_MAX_RECORDS) {
        return NETCHESSZX_REVIEW_ERR_SIZE;
    }
    crc = netchesszx_crc16_ccitt(NETCHESSZX_STJ_CRC_INIT, bytes, 14u);
    crc = netchesszx_crc16_ccitt(crc, zero_crc, 2u);
    crc = netchesszx_crc16_ccitt(crc, bytes + 16u, (uint16_t)(size - 16));
    if (crc != review_word(bytes + 14u)) {
        return NETCHESSZX_REVIEW_ERR_CRC;
    }
    if (netchesszx_save_wire_b64_decode(wire, sizeof(wire),
            (const char *)bytes + 16u, NETCHESSZX_SAVE_WIRE_B64_SIZE) !=
            NETCHESSZX_SAVE_OK ||
        netchesszx_save_wire_unpack(&parsed.snapshot, wire, sizeof(wire)) !=
            NETCHESSZX_SAVE_OK) {
        return NETCHESSZX_REVIEW_ERR_SNAPSHOT;
    }
    parsed.body_crc = review_word(bytes + 10u);
    parsed.complete = bytes[5];
    parsed.version = bytes[4];
    parsed.header_size = (uint8_t)size;
    if (parsed.version >= NETCHESSZX_STJ_VERSION2) {
        memcpy(parsed.info, bytes + NETCHESSZX_STJ_INFO_OFFSET,
               NETCHESSZX_STJ_INFO_SIZE);
    }
    *out = parsed;
    return parsed.complete ? NETCHESSZX_REVIEW_OK :
        NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE;
}

static void review_unpack_name(char *out, const uint8_t *raw)
{
    uint8_t i;

    for (i = 0u; i < NETCHESSZX_STJ_INFO_NAME_SIZE && raw[i] != 0u; ++i) {
        out[i] = review_name_char(raw[i]) ? (char)raw[i] : '?';
    }
    out[i] = '\0';
}

void netchesszx_stj_info_unpack(const uint8_t *raw,
                                netchesszx_stj_info_t *out)
{
    if (raw == 0 || out == 0) {
        return;
    }
    memset(out, 0, sizeof(*out));
    review_unpack_name(out->white, raw + NETCHESSZX_STJ_INFO_WHITE);
    review_unpack_name(out->black, raw + NETCHESSZX_STJ_INFO_BLACK);
    out->link = raw[NETCHESSZX_STJ_INFO_LINK];
    out->result = raw[NETCHESSZX_STJ_INFO_RESULT];
    out->reason = raw[NETCHESSZX_STJ_INFO_REASON];
    out->notes = raw[NETCHESSZX_STJ_INFO_NOTES];
    out->date = review_word(raw + NETCHESSZX_STJ_INFO_DATE);
    out->time = review_word(raw + NETCHESSZX_STJ_INFO_TIME);
}

static int review_pack_name(uint8_t *raw, const char *name)
{
    uint8_t i;

    for (i = 0u; name[i] != '\0'; ++i) {
        if (i == NETCHESSZX_STJ_INFO_NAME_SIZE ||
            !review_name_char((uint8_t)name[i])) {
            return 0;
        }
        raw[i] = (uint8_t)name[i];
    }
    return 1;
}

int netchesszx_stj_info_pack(uint8_t *raw, const netchesszx_stj_info_t *info)
{
    uint8_t packed[NETCHESSZX_STJ_INFO_SIZE];

    if (raw == 0 || info == 0) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    memset(packed, 0, sizeof(packed));
    if (!review_pack_name(packed + NETCHESSZX_STJ_INFO_WHITE, info->white) ||
        !review_pack_name(packed + NETCHESSZX_STJ_INFO_BLACK, info->black) ||
        info->link > NETCHESSZX_STJ_LINK_MATCH ||
        info->result > NETCHESSZX_STJ_RESULT_DRAW ||
        info->reason > NETCHESSZX_STJ_REASON_DRAW_AGREED ||
        info->notes > NETCHESSZX_STJ_NOTES_MAX) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    packed[NETCHESSZX_STJ_INFO_LINK] = info->link;
    packed[NETCHESSZX_STJ_INFO_RESULT] = info->result;
    packed[NETCHESSZX_STJ_INFO_REASON] = info->reason;
    packed[NETCHESSZX_STJ_INFO_NOTES] = info->notes;
    review_put_word(packed + NETCHESSZX_STJ_INFO_DATE, info->date);
    review_put_word(packed + NETCHESSZX_STJ_INFO_TIME, info->time);
    memcpy(raw, packed, sizeof(packed));
    return NETCHESSZX_REVIEW_OK;
}

int netchesszx_review_body_form(const netchesszx_review_header_t *header,
                                const uint8_t *body, size_t len,
                                uint16_t *bad)
{
    uint16_t i;
    uint16_t notes = 0u;
    uint8_t text_left = 0u;

    if (header == 0 || (body == 0 && len != 0u)) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    if (header->record_count > NETCHESSZX_REVIEW_MAX_RECORDS ||
        len != 2u * (size_t)header->record_count) {
        return NETCHESSZX_REVIEW_ERR_SIZE;
    }
    for (i = 0u; i < header->record_count; ++i) {
        if (review_classify(header->version, &text_left, &notes,
                            review_word(body + 2u * (size_t)i)) < 0) {
            if (bad != 0) {
                *bad = i;
            }
            return NETCHESSZX_REVIEW_ERR_RECORD;
        }
    }
    if (!review_notes_end(text_left, header->complete)) {
        if (bad != 0) {
            *bad = header->record_count;
        }
        return NETCHESSZX_REVIEW_ERR_RECORD;
    }
    return NETCHESSZX_REVIEW_OK;
}

int netchesszx_review_notes(const netchesszx_review_header_t *header,
                            const uint8_t *body, size_t len,
                            netchesszx_review_note_t *out, uint16_t max,
                            uint16_t *count)
{
    netchesszx_review_note_t *note = 0;
    uint16_t i;
    uint16_t record;
    uint16_t depth = 0u;
    uint16_t kept = 0u;
    uint16_t notes = 0u;
    uint8_t text_left = 0u;
    uint8_t want = 0u;
    uint8_t opening;
    int kind;

    if (header == 0 || count == 0 || (body == 0 && len != 0u) ||
        (out == 0 && max != 0u)) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    *count = 0u;
    if (header->complete != NETCHESSZX_STJ_FLAG_COMPLETE) {
        return NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE;
    }
    if (header->record_count > NETCHESSZX_REVIEW_MAX_RECORDS ||
        len != 2u * (size_t)header->record_count) {
        return NETCHESSZX_REVIEW_ERR_SIZE;
    }
    /* Kept notes form a stack sorted by ply, all at or before the current
       ply, so the note of the current ply can only be the last one. */
    for (i = 0u; i < header->record_count; ++i) {
        record = review_word(body + 2u * (size_t)i);
        opening = text_left == 0u;
        kind = review_classify(header->version, &text_left, &notes, record);
        if (kind < 0) {
            return kind;
        }
        if (kind == REVIEW_WORD_MOVE) {
            ++depth;
        } else if (kind == REVIEW_WORD_UNDO) {
            if (depth == 0u) {
                return NETCHESSZX_REVIEW_ERR_RECORD;
            }
            if (kept != 0u && out[kept - 1u].ply == depth) {
                --kept;
            }
            --depth;
        } else if (opening) {
            /* The last note of a ply wins; an empty one only deletes. */
            if (kept != 0u && out[kept - 1u].ply == depth) {
                --kept;
            }
            note = 0;
            want = NETCHESSZX_JOURNAL_NOTE_LEN(record);
            if (want != 0u) {
                if (kept == max) {
                    return NETCHESSZX_REVIEW_ERR_SIZE;
                }
                note = &out[kept++];
                memset(note, 0, sizeof(*note));
                note->ply = depth;
            }
        } else if (note != 0) {
            /* An odd length ends in a pad space that is not text. */
            note->text[note->len++] = (char)NETCHESSZX_JOURNAL_NOTE_FIRST(record);
            if (note->len < want) {
                note->text[note->len++] =
                    (char)NETCHESSZX_JOURNAL_NOTE_SECOND(record);
            }
        }
    }
    if (text_left != 0u) {
        return NETCHESSZX_REVIEW_ERR_RECORD;
    }
    *count = kept;
    return NETCHESSZX_REVIEW_OK;
}

int netchesszx_review_scan_begin(netchesszx_review_scan_t *scan,
                                const netchesszx_review_header_t *header,
                                uint16_t target_ply)
{
    if (scan == 0) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    memset(scan, 0, sizeof(*scan));
    if (header == 0) {
        scan->status = NETCHESSZX_REVIEW_ERR_ARGUMENT;
    } else if (header->record_count > NETCHESSZX_REVIEW_MAX_RECORDS) {
        scan->status = NETCHESSZX_REVIEW_ERR_SIZE;
    } else if (header->complete != NETCHESSZX_STJ_FLAG_COMPLETE) {
        scan->status = NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE;
    } else if (target_ply > header->record_count) {
        scan->status = NETCHESSZX_REVIEW_ERR_TARGET;
    } else {
        scan->record_count = header->record_count;
        scan->body_crc = header->body_crc;
        scan->crc = NETCHESSZX_STJ_CRC_INIT;
        scan->target = target_ply;
        scan->version = header->version;
    }
    return scan->status;
}

int netchesszx_review_scan_record(netchesszx_review_scan_t *scan,
                                 uint16_t record)
{
    uint8_t bytes[2];
    int kind;

    if (scan == 0) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    if (scan->status != NETCHESSZX_REVIEW_OK) {
        return scan->status;
    }
    if (scan->seen == scan->record_count) {
        scan->status = NETCHESSZX_REVIEW_ERR_SIZE;
    } else {
        kind = review_classify(scan->version, &scan->text_left, &scan->notes,
                               record);
        if (kind < 0) {
            scan->status = (int8_t)kind;
        } else if (kind == REVIEW_WORD_UNDO) {
            if (scan->depth == 0u) {
                scan->status = NETCHESSZX_REVIEW_ERR_RECORD;
            } else {
                --scan->depth;
            }
        } else if (kind == REVIEW_WORD_MOVE) {
            ++scan->depth;
            if (scan->depth == scan->target) {
                /* A replacement branch overwrites the discarded target move. */
                scan->candidate = record;
            }
        }
    }
    if (scan->status == NETCHESSZX_REVIEW_OK) {
        bytes[0] = (uint8_t)record;
        bytes[1] = (uint8_t)(record >> 8);
        scan->crc = netchesszx_crc16_ccitt(scan->crc, bytes, sizeof(bytes));
        ++scan->seen;
    }
    return scan->status;
}

int netchesszx_review_scan_end(netchesszx_review_scan_t *scan,
                              uint16_t *final_ply, uint16_t *target_move)
{
    if (scan == 0) {
        return NETCHESSZX_REVIEW_ERR_ARGUMENT;
    }
    if (scan->status != NETCHESSZX_REVIEW_OK) {
        return scan->status;
    }
    if (final_ply == 0 || target_move == 0) {
        scan->status = NETCHESSZX_REVIEW_ERR_ARGUMENT;
    } else if (scan->seen != scan->record_count) {
        scan->status = NETCHESSZX_REVIEW_ERR_SIZE;
    } else if (scan->crc != scan->body_crc) {
        scan->status = NETCHESSZX_REVIEW_ERR_CRC;
    } else if (scan->text_left != 0u) {
        scan->status = NETCHESSZX_REVIEW_ERR_RECORD;
    } else if (scan->target > scan->depth) {
        scan->status = NETCHESSZX_REVIEW_ERR_TARGET;
    } else {
        *final_ply = scan->depth;
        *target_move = scan->candidate;
    }
    return scan->status;
}
