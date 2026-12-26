#ifndef NETCHESSZX_SPECTRUM_GUI_H
#define NETCHESSZX_SPECTRUM_GUI_H

#include <stdint.h>
#include "spectrum/ui/menu.h"

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

/* Core turn-label modes; the game's own modes are in board_view.h. */
#define SPECTRUM_GUI_TURN_CLEAR 4u
#define SPECTRUM_GUI_TURN_MARKER_CLEAR 5u

#define SPECTRUM_GUI_MSG_PACK(id, kind) \
    ((uint16_t)(uint8_t)(id) | ((uint16_t)(uint8_t)(kind) << 8))
#define SPECTRUM_GUI_MSG_ID(packed) ((uint8_t)(packed))
#define SPECTRUM_GUI_MSG_KIND(packed) ((uint8_t)((packed) >> 8))

void spectrum_gui_set_status(const char *text) NETCHESSZX_FASTCALL;
/* Returns zero when the status overlay could not be loaded. */
uint8_t spectrum_gui_status_phase(uint8_t phase) NETCHESSZX_FASTCALL;
#define SPECTRUM_GUI_TIME_CLOCK 0x01u
#define SPECTRUM_GUI_TIME_GAME 0x02u
#define SPECTRUM_GUI_TIME_FORCE 0x04u
#define SPECTRUM_GUI_TIME_CLEAR_TURN 0x08u
void spectrum_gui_time_changed(uint8_t dirty) NETCHESSZX_FASTCALL;
void spectrum_gui_set_turn_label(uint8_t mode) NETCHESSZX_FASTCALL;
void spectrum_gui_set_connected(uint8_t connected) NETCHESSZX_FASTCALL;
void spectrum_gui_notify(const char *text, uint8_t is_error);
void spectrum_gui_notify_persistent(const char *text) NETCHESSZX_FASTCALL;
void spectrum_gui_notify_success(const char *text) NETCHESSZX_FASTCALL;
void spectrum_gui_notify_msg(uint16_t packed) NETCHESSZX_FASTCALL;
void spectrum_gui_present_tick(uint8_t dirty) NETCHESSZX_FASTCALL;
void spectrum_gui_draw_status(void);
void spectrum_gui_restore_side_panels(void);
/* Repaint the MOVES column header (colour discs and player names) when the
   side panels are on screen; a no-op otherwise. */
void spectrum_gui_moves_header(void);
uint8_t spectrum_gui_side_panels_visible(void);
void spectrum_gui_reset_moves(void);
void spectrum_gui_reset_chat(void);
void spectrum_gui_reset_logs(void);
void spectrum_gui_add_move(const char *ply, const char *move);
void spectrum_gui_prepare_move_row(void);
void spectrum_gui_mark_last_move(char suffix) NETCHESSZX_FASTCALL;
void spectrum_gui_remove_last_move(uint16_t ply) NETCHESSZX_FASTCALL;
void spectrum_gui_add_chat(char who, const char *text);
void spectrum_gui_set_input(const char *text) NETCHESSZX_FASTCALL;
uint8_t spectrum_gui_show_about(void);
uint8_t spectrum_gui_about_visible(void);
uint8_t spectrum_help_active(void);
uint8_t spectrum_help_open(uint8_t page) NETCHESSZX_FASTCALL;
uint8_t spectrum_help_step(uint8_t key) NETCHESSZX_FASTCALL;
void spectrum_help_close(void);
uint8_t spectrum_gui_show_board_page(uint8_t page) NETCHESSZX_FASTCALL;
#define spectrum_gui_show_fileui() spectrum_gui_show_board_page(2u)
uint8_t spectrum_gui_fileui_visible(void);

#endif
