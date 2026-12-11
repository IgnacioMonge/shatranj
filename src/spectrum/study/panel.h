#ifndef NETCHESSZX_SPECTRUM_STUDY_PANEL_H
#define NETCHESSZX_SPECTRUM_STUDY_PANEL_H

/* Review move panel: the in-game moves and chat areas together, 6-pixel rows
   like the game log, one row per move pair. REVIEW_IO paints a whole window
   from SHATREV.TMP; STUDY only moves the marker inside it. */
#include "spectrum/ui/layout.h"

#define STUDY_PANEL_ROWS \
    ((uint8_t)((NETCHESSZX_INFO_NOTICE_ROW * 8u - NETCHESSZX_INFO_MOVES_FIRST_Y) / \
               NETCHESSZX_INFO_TIGHT_LINE_STEP))
#define STUDY_PANEL_Y(row) \
    ((uint8_t)(NETCHESSZX_INFO_MOVES_FIRST_Y + \
               (uint8_t)(row) * NETCHESSZX_INFO_TIGHT_LINE_STEP))
/* "NNN. SAN" in the white column, " SAN" in the black one; the space before
   each SAN is the marker slot. */
#define STUDY_PANEL_COL NETCHESSZX_INFO_TEXT_COL
#define STUDY_PANEL_WIDTH ((uint8_t)(64u - NETCHESSZX_INFO_TEXT_COL))
#define STUDY_PANEL_WHITE_MARK_COL ((uint8_t)(NETCHESSZX_INFO_TEXT_COL + 4u))
#define STUDY_PANEL_BLACK_MARK_COL ((uint8_t)NETCHESSZX_MOVE_BLACK_COL)
#define STUDY_PANEL_MARK '>'
/* The CHAT area below the game's moves area (Setup's NOTES/INFO): same
   columns and row step, the moves header labels above both. */
#define STUDY_CHAT_Y(row) \
    ((uint8_t)(NETCHESSZX_INFO_CHAT_FIRST_Y + \
               (uint8_t)(row) * NETCHESSZX_INFO_TIGHT_LINE_STEP))
#define STUDY_HEADER_Y ((uint8_t)(NETCHESSZX_INFO_HEADER_ROW * 8u + 2u))
#define STUDY_NOTE_ATTR NETCHESSZX_ATTR_TEXT /* same shared attribute cells as INFO */
#define STUDY_INFO_ROWS 5u

#endif
