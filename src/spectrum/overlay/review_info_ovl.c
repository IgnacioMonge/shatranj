#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/chat.h"
#include "common/savegame/journal.h"

/* Reuse the resident decimal formatter, padding single-digit fields. */
static char *info_pair(char *p, uint8_t value)
{
    if (value < 10u) {
        *p++ = '0';
    }
    return spectrum_append_u16(p, value);
}

static char *info_stamp(char *p)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    const uint8_t *raw = w->source.stj.info;
    uint16_t date = (uint16_t)raw[NETCHESSZX_STJ_INFO_DATE] |
        ((uint16_t)raw[NETCHESSZX_STJ_INFO_DATE + 1u] << 8);
    uint16_t time = (uint16_t)raw[NETCHESSZX_STJ_INFO_TIME] |
        ((uint16_t)raw[NETCHESSZX_STJ_INFO_TIME + 1u] << 8);
    p = spectrum_append_u16(p, (uint16_t)(1980u + (date >> 9)));

    *p++ = '.';
    p = info_pair(p, (uint8_t)((date >> 5) & 15u));
    *p++ = '.';
    p = info_pair(p, (uint8_t)(date & 31u));
    *p++ = ' ';
    p = info_pair(p, (uint8_t)(time >> 11));
    *p++ = ':';
    p = info_pair(p, (uint8_t)((time >> 5) & 63u));
    *p = '\0';
    return p;
}

/* Labels and Event/Round have already been painted by PGN_TAG. */
static void info_paint(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    study_chat_t *s = chat_state;
    const uint8_t *raw = w->source.stj.info;
    const char *result = "UNFINISHED\0WHITE won\0BLACK won\0DRAW";
    uint8_t n = w->kind ? w->source.pgn.parser.result :
                         raw[NETCHESSZX_STJ_INFO_RESULT];
    char *p;

    p = spectrum_append_text(chat_text, "DATE: ");
    if (w->kind && w->source.ui.info.date[0]) {
        p = spectrum_append_text(p, w->source.ui.info.date);
    } else if (!w->kind &&
               (raw[NETCHESSZX_STJ_INFO_DATE] || raw[NETCHESSZX_STJ_INFO_DATE + 1u])) {
        p = info_stamp(p);
    } else {
        p = spectrum_append_text(p, "UNKNOWN");
    }
    chat_row();
    if (n > NETCHESSZX_STJ_RESULT_DRAW) {
        n = 0u;
    }
    if (!n && !w->kind &&
        (w->source.stj.meta.flags & NETCHESSZX_SAVE_FLAG_GAME_OVER)) {
        result = "UNKNOWN";
    } else {
        while (n--) {
            while (*result++) {
            }
        }
    }
    p = spectrum_append_text(chat_text, "RESULT: ");
    p = spectrum_append_text(p, result);
    chat_row();
    p = spectrum_append_text(chat_text, "MOVES: ");
    {
        uint16_t ply = w->kind ? w->total : w->source.stj.meta.ply;
        spectrum_append_u16(p, (uint16_t)((ply >> 1) + (ply & 1u)));
    }
    chat_row();
    p = spectrum_append_text(chat_text, "DURATION: ");
    if (w->kind) {
        if (w->duration[0]) {
            spectrum_append_text(p, w->duration);
        } else {
            spectrum_append_text(p, "UNKNOWN");
        }
    } else {
        n = 0u;
        do {
            p = info_pair(p, w->source.stj.meta.timers[n]);
            *p++ = ++n == 3u ? '\0' : ':';
        } while (n != 3u);
    }
    chat_row();
    w->note_row = s->row;
}

uint8_t review_info_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);

    info_paint();
    w->request = STUDY_PGN;
    w->pgn_op = SPECTRUM_PGN_PARSE_SAN;
    return 1u;
}
