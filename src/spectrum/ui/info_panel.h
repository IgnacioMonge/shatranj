#ifndef NETCHESSZX_SPECTRUM_UI_INFO_PANEL_H
#define NETCHESSZX_SPECTRUM_UI_INFO_PANEL_H

#include <stdint.h>

enum { SPECTRUM_PANEL_MOVES, SPECTRUM_PANEL_CHAT, SPECTRUM_PANEL_INFO,
       SPECTRUM_PANEL_ANALYSIS };
void spectrum_info_show_game(uint8_t panel) __z88dk_fastcall;
#ifndef NETCHESSZX_CLASSIC_BOOT
void spectrum_info_show_setup(void);
void spectrum_info_show_game_setup(void);
#endif
void spectrum_info_show_preflight(void);
void spectrum_info_clear_tail(uint8_t row) __z88dk_fastcall;
void spectrum_info_line(const char *line) __z88dk_fastcall;

#endif
