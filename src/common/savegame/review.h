#ifndef NETCHESSZX_SAVEGAME_REVIEW_H
#define NETCHESSZX_SAVEGAME_REVIEW_H

#include <stddef.h>
#include <stdint.h>

#include "common/savegame/savegame_format.h"

#ifdef __cplusplus
extern "C" {
#endif

/* journal.h declares C functions without its own C++ guard. */
#include "common/savegame/journal.h"

#define NETCHESSZX_REVIEW_MAX_RECORDS 32767u

enum {
    NETCHESSZX_REVIEW_OK = 0,
    NETCHESSZX_REVIEW_HISTORY_UNAVAILABLE = 1,
    NETCHESSZX_REVIEW_ERR_ARGUMENT = -1,
    NETCHESSZX_REVIEW_ERR_SIZE = -2,
    NETCHESSZX_REVIEW_ERR_HEADER = -3,
    NETCHESSZX_REVIEW_ERR_SNAPSHOT = -4,
    NETCHESSZX_REVIEW_ERR_CRC = -5,
    NETCHESSZX_REVIEW_ERR_RECORD = -6,
    NETCHESSZX_REVIEW_ERR_TARGET = -7,
    /* An "STJ" file of a version this reader does not know (above 2). */
    NETCHESSZX_REVIEW_ERR_VERSION = -8
};

/* record_count counts body words: moves, undos and (STJ2) note words. */
typedef struct {
    netchesszx_save_state_t snapshot;
    uint16_t record_count;
    uint16_t body_crc;
    uint8_t complete;
    uint8_t version;      /* 1 or 2 */
    uint8_t header_size;  /* 76 or 108: the body starts here */
    uint8_t info[NETCHESSZX_STJ_INFO_SIZE]; /* raw STJ2 INFO; zero in STJ1 */
} netchesszx_review_header_t;

/* STJ2 INFO, decoded for display. Names are NUL-terminated; the reserved
   bytes are not kept (writers write zero, readers ignore them). */
typedef struct {
    char white[NETCHESSZX_STJ_INFO_NAME_SIZE + 1u];
    char black[NETCHESSZX_STJ_INFO_NAME_SIZE + 1u];
    uint8_t link;
    uint8_t result;
    uint8_t reason;
    uint8_t notes;
    uint16_t date; /* FAT date of the game start, 0 = unknown */
    uint16_t time; /* FAT time of the game start */
} netchesszx_stj_info_t;

/* The note a ply keeps after the whole body: the last one written at that
   ply, unless it was empty or an UNDO removed the ply. */
typedef struct {
    uint16_t ply;
    uint8_t len;
    char text[NETCHESSZX_JOURNAL_NOTE_MAX + 1u];
} netchesszx_review_note_t;

/* Fixed scan storage; callers initialize with scan_begin, never edit fields. */
typedef struct {
    uint16_t record_count;
    uint16_t seen;
    uint16_t body_crc;
    uint16_t crc;
    uint16_t depth;
    uint16_t target;
    uint16_t candidate;
    uint16_t notes;      /* STJ2 note records seen */
    uint8_t version;
    uint8_t text_left;   /* text words the open note still needs */
    int8_t status;
} netchesszx_review_scan_t;

/* Header size the first 8 bytes declare: 76 (STJ1) or 108 (STJ2), or
   ERR_SIZE (fewer than 8 bytes), ERR_HEADER (no STJ1/STJ2 header) or
   ERR_VERSION (an "STJ" magic with a version above 2). */
int netchesszx_review_header_size(const uint8_t *bytes, size_t len);

/* len must be the declared header size exactly. Invalid input leaves out
   unchanged. A valid partial header populates out but returns
   HISTORY_UNAVAILABLE; it cannot start a complete-line scan. INFO values
   are not range-checked here: the header CRC covers them. */
int netchesszx_review_header(const uint8_t *bytes, size_t len,
                            netchesszx_review_header_t *out);

/* Display decoding of a raw INFO block: copies names up to the first NUL
   (other bytes outside A-Z 0-9 - _ become '?') and the numeric fields. */
void netchesszx_stj_info_unpack(const uint8_t *raw,
                                netchesszx_stj_info_t *out);
/* Writer side: 0 and 32 bytes in raw, or ERR_ARGUMENT (raw untouched) for
   a name outside A-Z 0-9 - _ or longer than 10, or a value out of range. */
int netchesszx_stj_info_pack(uint8_t *raw, const netchesszx_stj_info_t *info);

/* Body form with or without history, as every reader checks it: len must
   be 2 * record_count; each word must be a move with a known promotion,
   UNDO_ONE or (STJ2) a note word in place, and a complete history may not
   end inside a note (a partial one may: a torn append). INFO.NOTES is a
   writer-side counter and is not checked against the body. No ply tracking:
   an UNDO before the body is allowed. On ERR_RECORD, *bad (if given) is the
   0-based index of the first bad word, or record_count for a note cut short. */
int netchesszx_review_body_form(const netchesszx_review_header_t *header,
                                const uint8_t *body, size_t len,
                                uint16_t *bad);

/* Surviving notes of a complete history, sorted by ply (spec 3.4). Ply 0
   is the note written before the first move. Fails on any error the line
   scan would report except the CRC; out has room for max notes. */
int netchesszx_review_notes(const netchesszx_review_header_t *header,
                            const uint8_t *body, size_t len,
                            netchesszx_review_note_t *out, uint16_t max,
                            uint16_t *count);

int netchesszx_review_scan_begin(netchesszx_review_scan_t *scan,
                                const netchesszx_review_header_t *header,
                                uint16_t target_ply);
int netchesszx_review_scan_record(netchesszx_review_scan_t *scan,
                                 uint16_t record);
/* Results are trustworthy only after successful end AND caller-verified exact
   file EOF (including no trailing odd byte). Errors are sticky until begin.
   Target zero denotes the initial position and returns move zero. This checks
   structure/integrity, not chess legality or terminal snapshot agreement.
   STJ2 note words leave the ply alone; a note cut short fails end with
   ERR_RECORD. */
int netchesszx_review_scan_end(netchesszx_review_scan_t *scan,
                              uint16_t *final_ply, uint16_t *target_move);

#ifdef __cplusplus
}
#endif

#endif
