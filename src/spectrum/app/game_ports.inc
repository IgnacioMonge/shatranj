/* Game ports: the chess binding of the game-semantic hooks that the core
   application (app.c and session_ports.h) calls. Game-owned, like
   game_ux.inc and game_move.inc; a turn-based game supplies its own three
   files at these paths and keeps app.c. Every port expands in place: no
   function pointers and no resident wrappers. Included once by app.c at
   this point, so the game's notice strings keep their place in rodata. */

#include "spectrum/board/san.h"

static const char msg_checkmate_won[] = NETCHESSZX_UI_EVENT_CHECKMATE_WON;
static const char msg_checkmate_lost[] = NETCHESSZX_UI_EVENT_CHECKMATE_LOST;
static const char msg_stalemate[] = NETCHESSZX_UI_EVENT_STALEMATE;
#define GAME_IS_STALEMATE_MESSAGE(message) ((message) == msg_stalemate)

/* Non-zero when the first player (chess: White, even plies) is to move. */
#define GAME_SIDE_TO_MOVE_IS_FIRST() \
    ((uint8_t)((netchesszx_session_view()->game_ply & 1u) == 0u))

/* game_check_state holds the game's position state (chess: check) for the
   turn label, the turn notice and saved snapshots. */
#define GAME_STATE_CLEAR() (game_check_state = SPECTRUM_BOARD_CHECK_NONE)
/* The "your turn" notice yields to a position notice (chess: check). */
#define GAME_TURN_NOTICE_ALLOWED() \
    ((uint8_t)(game_check_state != SPECTRUM_BOARD_CHECK))
/* Status-row turn label for the side to move (modes in board_view.h). */
#define GAME_TURN_LABEL_SHOW() do { \
    uint8_t black_to_move = (uint8_t)!GAME_SIDE_TO_MOVE_IS_FIRST(); \
    if (game_check_state == SPECTRUM_BOARD_CHECK) { \
        spectrum_gui_set_turn_label(black_to_move \
                                    ? SPECTRUM_GUI_TURN_BLACK_CHECK \
                                    : SPECTRUM_GUI_TURN_WHITE_CHECK); \
    } else { \
        spectrum_gui_set_turn_label(black_to_move \
                                    ? SPECTRUM_GUI_TURN_BLACK \
                                    : SPECTRUM_GUI_TURN_WHITE); \
    } \
} while (0)
/* Snapshot meta flags carry the position state. */
#define GAME_SNAPSHOT_SAVE_STATE(flags) do { \
    if (game_check_state == SPECTRUM_BOARD_CHECK) { \
        (flags) |= NETCHESSZX_SAVE_FLAG_CHECK; \
    } \
} while (0)
#define GAME_SNAPSHOT_LOAD_STATE(meta) \
    (game_check_state = ((meta)->flags & NETCHESSZX_SAVE_FLAG_CHECK) \
        ? SPECTRUM_BOARD_CHECK \
        : SPECTRUM_BOARD_CHECK_NONE)

/* Cursor home before a turn picks its default square (chess: e2). */
#define GAME_CURSOR_HOME 0x0406u

/* Text of one applied move: the game's display buffer, the pointer the
   move log shows and whether the buffer holds it. WORKSPACE declares the
   three locals in the calling function; PREPARE fills them before the
   board changes; FINISH logs the move and applies the game's verdict
   (game_move.inc). NOTICE shows a sent move on the notice row. */
#define GAME_MOVE_TEXT_WORKSPACE() \
    char game_move_text[SPECTRUM_SAN_TEXT_MAX]; \
    const char *game_move_display; \
    uint8_t game_move_text_ready
#define GAME_MOVE_TEXT_PREPARE(move, notation) do { \
    game_move_text_ready = move_san_prepare((move), game_move_text); \
    if (game_move_text_ready) { \
        game_move_display = game_move_text; \
    } else { \
        game_move_display = move_display_text((move), (notation)); \
    } \
} while (0)
#define GAME_MOVE_FINISH(ply_text, move, next_local_turn) \
    finish_applied_move((ply_text), (move), game_move_text, \
                        game_move_text_ready, game_move_display, \
                        (next_local_turn))
#define GAME_MOVE_NOTICE(move) do { \
    char game_move_notice_text[SPECTRUM_SAN_TEXT_MAX]; \
    const char *game_move_notice = move_san_or_fallback((move), \
                                                        game_move_notice_text); \
    spectrum_gui_notify_persistent(game_move_notice); \
} while (0)

typedef char game_ports_asm_contract[
    SPECTRUM_BOARD_CHECK_NONE == 0u &&
    SPECTRUM_BOARD_CHECK == 1u &&
    SPECTRUM_SAN_TEXT_MAX == 12u &&
    NETCHESSZX_SAVE_FLAG_CHECK == 4u ? 1 : -1];
