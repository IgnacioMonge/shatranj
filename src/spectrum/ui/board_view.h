#ifndef NETCHESSZX_SPECTRUM_UI_BOARD_VIEW_H
#define NETCHESSZX_SPECTRUM_UI_BOARD_VIEW_H

/* Game board view: the playfield, its pieces, cursor and move animation, and
   the game's turn-label modes. gui.h keeps the game-independent frame
   (status row, side panels, logs, notices and pages over the board area). */

#include <stdint.h>

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif
#ifndef NETCHESSZX_CALLEE
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_CALLEE __z88dk_callee
#else
#define NETCHESSZX_CALLEE
#endif
#endif

/* spectrum_gui_set_turn_label() modes below SPECTRUM_GUI_TURN_CLEAR. */
#define SPECTRUM_GUI_TURN_WHITE 0u
#define SPECTRUM_GUI_TURN_BLACK 1u
#define SPECTRUM_GUI_TURN_WHITE_CHECK 2u
#define SPECTRUM_GUI_TURN_BLACK_CHECK 3u

void spectrum_gui_set_board_view(uint8_t local_black) NETCHESSZX_FASTCALL;
uint8_t spectrum_gui_is_board_flipped(void);
void spectrum_gui_toggle_board_view(void);
/* Host judges copy a snapshot; product reads gui.c's immutable low-RAM view. */
#ifdef NETCHESSZX_HOST_SESSION_TEST
void spectrum_gui_set_board_snapshot(const char *cells) NETCHESSZX_FASTCALL;
#else
#define spectrum_gui_set_board_snapshot(cells) ((void)0)
#endif
void spectrum_gui_set_board_pieces_visible(uint8_t visible) NETCHESSZX_FASTCALL;
uint8_t spectrum_gui_are_board_pieces_visible(void);
void spectrum_gui_hide_board_pieces(void);
void spectrum_gui_draw_board(void);
void spectrum_gui_redraw_board_view(void);
void spectrum_gui_restore_board_area(void);
#ifndef NETCHESSZX_NEXT_BANKING
void spectrum_gui_restore_game_center(void);
#endif
void spectrum_gui_animate_board_pieces(void);
void spectrum_gui_morph_board_pieces(void);
void spectrum_gui_redraw_board_squares(void);
void spectrum_gui_prepare_move(const char *move) NETCHESSZX_FASTCALL;
void spectrum_gui_apply_move(const char *move) NETCHESSZX_FASTCALL;
void spectrum_gui_redraw_square(uint8_t row, uint8_t col);
void spectrum_gui_mark_cursor(uint8_t row, uint8_t col, uint8_t selected)
    NETCHESSZX_CALLEE;
void spectrum_gui_clear_cursor_coords(void);

#endif
