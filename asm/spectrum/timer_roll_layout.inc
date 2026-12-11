IFNDEF NETCHESSZX_MENU_FILE_TEXT_COL
NETCHESSZX_MENU_FILE_TEXT_COL EQU 1
ENDIF

IFNDEF timer_roll_buffer
; Application glue shared by the timer, clock and menu nibble blits.
timer_roll_state_addr EQU 0x5fe8
IFDEF NETCHESSZX_NEXT_BANKING
timer_roll_buffer EQU 0x3f18
IFNDEF timer_roll_font
timer_roll_font EQU 0x3526
ENDIF
IFNDEF taboption_game_labels
taboption_game_labels EQU 0x37ad
ENDIF
IFNDEF taboption_game_sub_labels
taboption_game_sub_labels EQU 0x381d
ENDIF
ELSE
timer_roll_buffer EQU 0x67cb
IFNDEF timer_roll_font
timer_roll_font EQU 0x6027
ENDIF
IFNDEF taboption_game_labels
taboption_game_labels EQU 0x62ae
ENDIF
IFNDEF taboption_game_sub_labels
taboption_game_sub_labels EQU 0x631e
ENDIF
ENDIF
taboption_cache EQU timer_roll_buffer+5
ENDIF

taboption_visible_addr EQU timer_roll_state_addr+5
taboption_focus_addr EQU timer_roll_state_addr+6
taboption_item_addr EQU timer_roll_state_addr+7
