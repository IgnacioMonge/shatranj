#ifndef NETCHESSZX_SPECTRUM_UI_MENU_H
#define NETCHESSZX_SPECTRUM_UI_MENU_H

#include <stdint.h>

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

#define SPECTRUM_GUI_KEY_MENU 0x90u
#define SPECTRUM_GUI_KEY_MENU_FILE 0x91u
#define SPECTRUM_GUI_KEY_MENU_ABOUT 0x8cu
#define SPECTRUM_GUI_KEY_MENU_FLIP 0x8bu
#define SPECTRUM_GUI_KEY_MENU_DISCC 0x8du
#define SPECTRUM_GUI_KEY_MENU_REST 0x8eu
#define SPECTRUM_GUI_KEY_MENU_THEME 0x8fu
#define SPECTRUM_GUI_KEY_MENU_TAKEBACK 0x92u
#define SPECTRUM_GUI_KEY_MENU_DRAW 0x93u
#define SPECTRUM_GUI_KEY_MENU_RESIGN 0x94u
#define SPECTRUM_GUI_KEY_MENU_ASSET 0x95u
#define SPECTRUM_GUI_KEY_MENU_HINTS 0x96u
#define SPECTRUM_GUI_KEY_MENU_STATS 0x97u
/* Host session tests only: production reaches menu_note through the TAB. */
#define SPECTRUM_GUI_KEY_MENU_NOTE 0x9au
#define SPECTRUM_GUI_KEY_MENU_HELP 0x9bu

/* Descriptors/callbacks must stay mapped until the menu is closed. */
uint8_t spectrum_gui_handle_menu_key(uint8_t key) NETCHESSZX_FASTCALL;
void spectrum_gui_hide_menu(void);
void taboption_set_menu(const void *menu) NETCHESSZX_FASTCALL;
void help_open(void);
extern const uint8_t taboption_menu[];
/* GAME: CPU: FILE (SAVE/LOAD), GAME (RESET/LEAVE), no takeback. */
extern const uint8_t taboption_computer_menu[];

#endif
