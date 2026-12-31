EXTERN overlay_ctx_args2
IFNDEF NETCHESSZX_NEXT_EXTENSION
_spectrum_input_parse_move:
    call overlay_ctx_args2
    ld hl, SPECTRUM_OVL_INPUT_EDIT + (SPECTRUM_OVL_INPUT_EDIT_PARSE_MOVE_PRIVATE * 256)
    jp _spectrum_overlay_exec_cached
ENDIF

_netchesszx_setup_step_overlay:
    ld a, l
    ld (NETCHESSZX_OVERLAY_CONTEXT), a
    ld hl, SPECTRUM_OVL_SETUP + (SPECTRUM_OVL_SETUP_STEP * 256)
    jp _spectrum_overlay_exec_cached

; fastcall key in L. MENU_CONFIG owns vertical movement and its visual state;
; TIME and ACTION own horizontal/select input in TIME_CONFIG.
_netchesszx_setup_dispatch_overlay:
    ld a, (_setup_room_editing)
    or a
    jr z, setup_dispatch_not_editing
    ld a, (_setup_edit_row)
    cp 4
    jr z, setup_dispatch_time
    jr _netchesszx_setup_step_overlay
setup_dispatch_not_editing:
    ; QAOP and 5-8 move, except on an empty text field, which takes them
    ; as its first character.
    call setup_dispatch_typing
    call nz, _netchesszx_setup_nav_key_alias
    ld a, l
    cp 0x81
    jr z, setup_dispatch_menu_nav
    cp 0x82
    jr z, setup_dispatch_menu_nav
    ld a, (_setup_cursor)
    cp 4
    jr z, setup_dispatch_time
    cp 10
    jr nz, _netchesszx_setup_step_overlay
setup_dispatch_time:
    ld a, l
    ld (NETCHESSZX_OVERLAY_CONTEXT), a
    ld hl, SPECTRUM_OVL_TIME_CONFIG + (SPECTRUM_OVL_TIME_CONFIG_STEP * 256)
    jr setup_time_exec
setup_dispatch_menu_nav:
    ld a, l
    ld (NETCHESSZX_OVERLAY_CONTEXT), a
    ld hl, SPECTRUM_OVL_MENU_CONFIG + (SPECTRUM_OVL_MENU_CONFIG_NAV_PRIVATE * 256)
    jp _spectrum_overlay_exec_cached

_netchesszx_setup_time_ui:
    ld hl, SPECTRUM_OVL_TIME_CONFIG + (SPECTRUM_OVL_TIME_CONFIG_UI * 256)
    jr setup_time_exec

; fastcall init flags in L.
_netchesszx_setup_time_init:
    ld a, l
    ld (NETCHESSZX_OVERLAY_CONTEXT), a
    ld hl, SPECTRUM_OVL_TIME_CONFIG + (SPECTRUM_OVL_TIME_CONFIG_INIT * 256)
setup_time_exec:
IFDEF NETCHESSZX_UPDATE_ENABLED
IF NETCHESSZX_UPDATE_ENABLED
    ld a, (upd_boot_state)
    and 2
ELSE
    xor a
ENDIF
ELSE
    xor a
ENDIF
    ld (NETCHESSZX_OVERLAY_CONTEXT + 7), a
    jp _spectrum_overlay_exec_cached

_netchesszx_setup_time_commit:
    ld hl, SPECTRUM_OVL_TIME_CONFIG + (SPECTRUM_OVL_TIME_CONFIG_COMMIT * 256)
    jp _spectrum_overlay_exec_cached

IFDEF NETCHESSZX_UPDATE_ENABLED
IF NETCHESSZX_UPDATE_ENABLED
PUBLIC _update_toggle_open
_update_toggle_open:
    ld hl, SPECTRUM_OVL_ABOUT + (SPECTRUM_OVL_ABOUT_UPDATE_TOGGLE * 256)
    call _spectrum_overlay_exec_cached
    jp _spectrum_input_flush_until_release
ENDIF
ENDIF

_netchesszx_config_load_overlay:
    ld hl, SPECTRUM_OVL_CONFIG + (SPECTRUM_OVL_CONFIG_LOAD * 256)
    jr setup_config_overlay
_netchesszx_config_save_overlay:
    ld hl, SPECTRUM_OVL_CONFIG + (SPECTRUM_OVL_CONFIG_SAVE * 256)
IFDEF NETCHESSZX_SPECTRANEXT
    call _spectrum_overlay_exec_cached
    ld a, l
    or a
    ret z
    ld hl, 19 + (4 * 256)           ; SPECTRUM_OVL_RECOVERY, _CONFIG_COMMIT
ENDIF
setup_config_overlay:
    jp _spectrum_overlay_exec_cached

; fastcall key in L. Keep the classic numeric aliases and QAOP aliases in
; one target-side table so setup and game navigation share the same mapping.
_netchesszx_setup_nav_key_alias:
    ld a, l
    ld b, 8
    ld hl, setup_nav_aliases
    jr setup_nav_alias_loop
_netchesszx_confirm_key_alias:
    ld a, l
    ld b, 3
    ld hl, confirm_key_aliases
setup_nav_alias_loop:
    cp (hl)
    inc hl
    jr z, setup_nav_alias_found
    inc hl
    djnz setup_nav_alias_loop
    ld l, a
    ret
setup_nav_alias_found:
    ld l, (hl)
    ret
setup_nav_aliases:
    DEFB '5', 0x83, 'o', 0x83
    DEFB '6', 0x82, 'a', 0x82
    DEFB '7', 0x81, 'q', 0x81
    DEFB '8', 0x84, 'p', 0x84
confirm_key_aliases:
    DEFB 13, 'y', 32, 'y', 0x8a, 'n'

_netchesszx_setup_render_edit_line:
    ; L = row (0xff all), H = Spectranext wait dots for CODE ON.
    ld (NETCHESSZX_OVERLAY_CONTEXT), hl
    ld hl, SPECTRUM_OVL_INPUT_EDIT + (SPECTRUM_OVL_INPUT_EDIT_SETUP_LINE_PRIVATE * 256)
    jp _spectrum_overlay_exec_cached

_netchesszx_setup_compute_visible:
    ld (NETCHESSZX_OVERLAY_CONTEXT), hl
    ld hl, SPECTRUM_OVL_SETUP + (SPECTRUM_OVL_SETUP_COMPUTE_VISIBLE_PRIVATE * 256)
    jp _spectrum_overlay_exec_cached

_netchesszx_setup_render_overlay:
    call overlay_ctx_args2
    ld hl, SPECTRUM_OVL_MENU_CONFIG + (SPECTRUM_OVL_MENU_CONFIG_RENDER * 256)
    jp _spectrum_overlay_exec_cached

_netchesszx_setup_paint_attrs:
    ld hl, SPECTRUM_OVL_MENU_CONFIG + (SPECTRUM_OVL_MENU_CONFIG_PAINT_ATTRS * 256)
    jp _spectrum_overlay_exec_cached

; PLAYER_NAME: the screen module includes asm/ula/panel_draw.inc, except
; the Next resident one.
IFDEF NETCHESSZX_NEXT_RESIDENT
INCLUDE "asm/app/player_name_layout.inc"
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/app/link_match_layout.inc"
ENDIF
EXTERN _netchesszx_mqtt_code, _netchesszx_direct_host

; Z when the cursor is on an empty text field: NAME, or JOIN's endpoint
; (ROOM, IP or the MATCH code). Keeps L.
setup_dispatch_typing:
    ld a, (_setup_cursor)
    ld de, PLAYER_NAME
    cp 11                   ; ROW_NAME
    jr z, setup_dispatch_empty
    cp 2                    ; ROW_LINK2
    ret nz
    ld a, (_setup_choice)
    dec a
    ret nz
    ld a, (_setup_choice + 1)
    or a
    ld de, _netchesszx_mqtt_code + 2
    jr nz, setup_dispatch_empty
    ld de, _netchesszx_direct_host
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH)
    or a
    jr z, setup_dispatch_empty
    ld de, LINK_MATCH_CODE
ENDIF
setup_dispatch_empty:
    ld a, (de)
    or a
    ret

INCLUDE "asm/app/board_hints_clear.inc"

read_square_spec:
    ld a, (hl)
    ld (board_row), a
    inc hl
    ld a, (hl)
    ld (board_col), a
    inc hl
    ld a, (hl)
    ret

compute_square_bc:
    ld a, (board_row)
    add a, a
    add a, NETCHESSZX_GAME_BOARD_TOP_ROW
    ld b, a
    ld a, (board_col)
    add a, a
    add a, NETCHESSZX_GAME_BOARD_LEFT_COL
    ld c, a
    ret
