; Setup rows: logical row numbers (mask bit = row) shared by SETUP,
; MENU_CONFIG and the row walk (asm/app/setup_rows.inc). Include once.
ROW_GAME        EQU 0
ROW_LINK1       EQU 1
ROW_LINK2       EQU 2
ROW_TIME        EQU 4
ROW_COLOR       EQU 5
ROW_NOTATION    EQU 6
ROW_BOARD       EQU 7
ROW_SET         EQU 8
ROW_HINTS       EQU 9
ROW_ACTION      EQU 10
; NAME is logical row 11 (mask bit 11) but sits between TIME and NOTAT on
; screen and in navigation: see setup_row_order. COLOR sits right of NOTAT
; on one line, so JOIN, which hides COLOR, leaves NOTAT alone there.
ROW_NAME        EQU 11
; GAME: CPU only, on the endpoint's line: ENGINE is read-only and never takes
; focus (it is not in setup_row_order); LEVEL is.
ROW_ENGINE      EQU 12
ROW_LEVEL       EQU 13
IFDEF NETCHESSZX_BOARD_3D
; VIEW opens the line below NOTAT's and shares NOTAT's mask bit.
ROW_VIEW        EQU 14
ENDIF
; SOUND (the AY cues, asm/spectrum/audio.asm) sits right of VIEW and shares
; NOTAT's mask bit: every game shows it.
DEFINE NETCHESSZX_SETUP_AUDIO
ROW_AUDIO       EQU 15
