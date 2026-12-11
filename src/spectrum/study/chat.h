#ifndef NETCHESSZX_SPECTRUM_STUDY_CHAT_H
#define NETCHESSZX_SPECTRUM_STUDY_CHAT_H

/* The review's CHAT area, painted where validation leaves room once
   REVIEW_IO's PAINT_CHAT hands over (owner STUDY_PGN): PGN_TAG paints
   Setup's names/Event/Round once, RESTORE's INFO entry the metrics, and
   PGN_SAN the cursor's note. REVIEW_IO's note entry
   stays at io's start; then the row being built and the note wrapper's
   state, which lasts over the round trips that read the note's next PGN
   bytes. All of it stays below SpectraNext's file name copy at io's end. */
#include "spectrum/study/study.h"
#include "spectrum/study/panel.h"

typedef struct {
    uint8_t entry[STUDY_RECORD_SIZE];
    uint8_t row;     /* CHAT row being built */
    uint8_t pos;     /* next text column */
    uint8_t brk;     /* column of the row's last space, panel width for none */
    uint8_t command; /* inside a [...] command */
    uint8_t stop;    /* the comment's end: '}', or '\n' for ';' */
    char line[3u + STUDY_PANEL_WIDTH + 1u]; /* y, column, attribute, text */
} study_chat_t;
typedef char study_chat_fits[
    sizeof(study_chat_t) <= 80u - STUDY_XFS_CACHE_PATH_SIZE &&
    STUDY_INFO_NAME < STUDY_PANEL_WIDTH ? 1 : -1];
#define chat_state ((study_chat_t *)SPECTRUM_STUDY_CONTEXT(0)->io)
#define chat_text (chat_state->line + 3)

void spectrum_render_ikkle_abs_at(const char *spec) __z88dk_fastcall;

#ifndef STUDY_CHAT_ROW_CUSTOM
/* Renders the NUL-terminated text at the current row, which moves down. */
static void chat_row(void)
{
    study_chat_t *s = chat_state;

    s->line[0] = (char)STUDY_CHAT_Y(s->row);
    spectrum_render_ikkle_abs_at(s->line);
    ++s->row;
}
#endif

#endif
