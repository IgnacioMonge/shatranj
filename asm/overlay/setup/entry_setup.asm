SECTION code_user

INCLUDE "asm/app/board3d_caps.inc"

PUBLIC _setup_step_ovl_entry

EXTERN _setup_choice
EXTERN _setup_focus_choice
EXTERN _setup_focus_board_theme
EXTERN _setup_game_focus
EXTERN _setup_defined_mask
EXTERN _setup_visible_mask
EXTERN _setup_cursor
EXTERN _setup_room_editing
EXTERN _setup_edit_row
EXTERN _setup_port_text
EXTERN _setup_config_dirty
EXTERN _setup_action_focus
EXTERN _setup_edit_backup
EXTERN _netchesszx_mqtt_code
EXTERN _netchesszx_direct_host
EXTERN _netchesszx_direct_port
EXTERN _spectrum_gui_edit_bind
EXTERN _spectrum_gui_edit_key
EXTERN _spectrum_gui_edit_hide
EXTERN _netchess_mqtt_session_parse_u16_token
EXTERN _edit_buf
EXTERN _edit_max
EXTERN _netchesszx_review_flags

INCLUDE "asm/app/overlay_layout.inc"
CTX             EQU OVL_CONTEXT
CTX_KEY         EQU CTX + 0
CTX_FORCE_LO    EQU CTX + 1
CTX_FORCE_HI    EQU CTX + 2
CTX_CLEAR_FROM  EQU CTX + 3
CTX_ACTION      EQU CTX + 4
CTX_NOTICE      EQU CTX + 5
CTX_FLAGS       EQU CTX + 6

; su_after_select's "a CONNECTION row changed" mark lives in su_marks, not
; in CTX_NOTICE: there it showed the key notice again on every GAME/LINK
; change.
SU_MARKS_CONFIG EQU su_marks

KEY_UP          EQU 0x81
KEY_DOWN        EQU 0x82
KEY_LEFT        EQU 0x83
KEY_RIGHT       EQU 0x84
KEY_HOME        EQU 0x88
KEY_END         EQU 0x89
KEY_CANCEL      EQU 0x8a
SETUP_CLEAR_NONE EQU 0xff
SETUP_CLEAR_ENDPOINT EQU 0xfe
SETUP_CLEAR_REVIEW EQU 0xfd

FLAG_RENDER     EQU 0x01
FLAG_PAINT      EQU 0x02
FLAG_EDIT       EQU 0x04
FLAG_SUPPRESS   EQU 0x08
FLAG_TIME_UI    EQU 0x10
FLAG_ACTION_UI  EQU 0x20
ACTION_SET      EQU 2
NOTICE_SELECT   EQU 1
NOTICE_BAD_IP   EQU 3
NOTICE_BAD_ROOM EQU 4
NOTICE_BAD_PORT EQU 5

INCLUDE "asm/app/setup_rows_layout.inc"
IFDEF NETCHESSZX_BOARD_3D
GAME_SETUP_COMPLETE_BIT EQU 0  ; SET; HINTS can keep its current value.
EXTERN _spectrum_next_3d_start_view
IFDEF NETCHESSZX_CLASSIC_BOOT
EXTERN c3d_ready
ENDIF
FLAG_VIEW       EQU 0x40
ELSE
GAME_SETUP_COMPLETE_BIT EQU 1  ; HINTS
ENDIF
IFDEF NETCHESSZX_SETUP_AUDIO
EXTERN _netchesszx_audio_mute
ENDIF
; No row owns mask bits 12-15, so GAME: REVIEW lives
; in the defined mask's high byte: bit 12 chosen, bit 13 focused. Choosing
; it keeps CREATE/JOIN and their rows for when REVIEW is left.
REVIEW_CHOSEN   EQU 4           ; bit of _setup_defined_mask + 1
REVIEW_FOCUS    EQU 5
; GAME with LIST in LINK's slot (row 1), the review options on TIME's row
; (4: AUTO, EVERY, NOTES, INFO), COLOR (the side the board shows first),
; NOTAT (with VIEW on a 3D board), BOARD, SET and ACTION: what a review
; uses.
MASK_REVIEW     EQU 0x05f3
; netchesszx_review_flags (session.h): bits 0-1 LIST, bit 2 AUTO.
REVIEW_LIST_MASK EQU 0x03
REVIEW_AUTO     EQU 0x04

INCLUDE "asm/app/player_name_layout.inc"
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/app/link_match_layout.inc"
ENDIF

    DEFB 2
    DW _setup_step_ovl_entry
    DW _setup_compute_visible_ovl_entry

_setup_compute_visible_ovl_entry:
    ex de, hl
    push hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    call su_compute_visible
    pop de
    ld a, l
    ld (de), a
    inc de
    ld a, h
    ld (de), a
    ret

_setup_step_ovl_entry:
    xor a
    ld hl, CTX_FORCE_LO
    ld b, 6
su_clear_loop:
    ld (hl), a
    inc hl
    djnz su_clear_loop
    dec a
    ld (CTX_CLEAR_FROM), a
    ld a, (_setup_room_editing)
    or a
    jp nz, su_edit_key
    ld a, (CTX_KEY)
    cp KEY_UP
    jr z, su_nav_prev
    cp KEY_DOWN
    jr z, su_nav_next
    cp KEY_LEFT
    jr z, su_focus
    cp KEY_RIGHT
    jr z, su_focus
    cp 32
    jr z, su_select_key
    cp 13
    jp nz, su_type_first
su_select_key:
    jp su_select

; A = flag bits; ORs into CTX_FLAGS then falls through to return 1.
su_or_flags:
    ld hl, CTX_FLAGS
    or (hl)
    ld (hl), a
su_ret1:
    ld l, 1
    ret

su_nav_prev:
    xor a
    jr su_nav_go
su_nav_next:
    ld a, 1
su_nav_go:
    ld b, a
    ld a, (_setup_cursor)
    push af
    ld a, b
    call setup_row_step
    ld (_setup_cursor), a
    cp ROW_ACTION
    jr nz, su_nav_paint
    ld a, (_setup_config_dirty)
    xor 1
    inc a
    ld (_setup_action_focus), a
su_nav_paint:
    pop af
    ld e, a
    call su_mark_paint_row
    ld a, e
    cp ROW_BOARD
    jr nz, su_nav_next_mark
    ld a, (_setup_game_focus)
    ld (_setup_focus_board_theme), a
su_nav_next_mark:
IFDEF NETCHESSZX_SPECTRANEXT
    call su_focus_paint
    jp su_nav_notice
ELSE
    jr su_focus_paint
ENDIF

; LEFT/RIGHT move to the other control on the cursor's line: GAME/LINK,
; IP/PORT, NOTAT/COLOR, VIEW/SOUND and SET/HINTS. BOARD's swatches are its
; controls.
su_focus:
    ld a, (_setup_cursor)
    cp ROW_BOARD
    jr z, su_focus_board
    cp 4
    jr c, su_focus_pair
    cp ROW_SET
    jr z, su_focus_pair
    cp ROW_HINTS
    jr z, su_focus_pair
    ; VIEW and SOUND, the last two rows, pair as xor 1.
IFDEF NETCHESSZX_BOARD_3D
ASSERT ROW_VIEW == ROW_AUDIO - 1 && (ROW_AUDIO & 1) == 1
ENDIF
    cp ROW_AUDIO - 1
    jr nc, su_focus_pair
    cp ROW_COLOR
    jr z, su_focus_notation
    cp ROW_NOTATION
    jp nz, su_ret1
su_focus_notation:
    xor ROW_COLOR ^ ROW_NOTATION
    jr su_focus_go
su_focus_pair:
    xor 1
su_focus_go:
    call setup_row_visible
    jp z, su_ret1
    ld hl, _setup_cursor
    ld a, (hl)
    ld (hl), e
    push af
    jr su_nav_paint
su_focus_board:
    ; Each swatch previews its theme as the cursor reaches it.
    ld hl, CTX_FLAGS
    set 3, (hl)
    ld hl, _setup_focus_board_theme
    ld b, 5
    call su_cycle_choice
su_focus_paint:
    ld a, (_setup_cursor)

; A = logical row. Accumulates its bit in CTX_FORCE and routes its painter.
su_mark_paint_row:
    push af
    ld hl, CTX_FORCE_LO
    call su_or_row_bit
    pop af
    ld d, FLAG_TIME_UI
    cp ROW_TIME
    jr z, su_mark_ui
    ld d, FLAG_ACTION_UI
    cp ROW_ACTION
    jr z, su_mark_ui
    ld d, FLAG_PAINT
su_mark_ui:
    ld a, d
    jp su_or_flags

IFDEF NETCHESSZX_SPECTRANEXT
su_nav_notice:
    ; The LINK painter owns its warning; restore SELECT only on leaving.
    ld l, 1
    ld a, (LINK_MATCH_OK)
    or a
    ret nz
    ld a, (_setup_cursor)
    dec a
    jr z, su_nav_notice_store
    ld a, (CTX_FORCE_LO)
    and 2
    ret z
    ld a, NOTICE_SELECT
su_nav_notice_store:
    ld (CTX_NOTICE), a
    ret
ENDIF

su_cycle_choice:
    ld a, (CTX_KEY)
    cp KEY_LEFT
    jr z, su_cycle_left
    ld a, (hl)
    inc a
    cp b
    jr c, su_cycle_store
    xor a
su_cycle_store:
    ld (hl), a
    ret
su_cycle_left:
    ld a, (hl)
    dec a
    cp b
    jr c, su_cycle_store
    ld a, b
    dec a
    jr su_cycle_store

; Moves GAME's focused value one step forward, wrapping.
su_cycle_game:
    ld hl, _setup_defined_mask + 1
    bit REVIEW_FOCUS, (hl)
    res REVIEW_FOCUS, (hl)
    jr nz, su_cg_zero
    ld a, (_setup_focus_choice)
    inc a
    cp 2
    jr c, su_cg_store
    set REVIEW_FOCUS, (hl)
    ret
su_cg_zero:
    xor a
su_cg_store:
    ld (_setup_focus_choice), a
    ret
su_toggle:
    ld a, (hl)
    xor 1
    ld (hl), a
    ret

; ENTER/SPACE. An answered row moves to its next value and commits it in
; place: the cursor stays and the value rolls. An unanswered row commits
; the value it shows and the menu goes on to the next question.
su_select:
    ld a, (_setup_cursor)
IFDEF NETCHESSZX_SETUP_AUDIO
    cp ROW_AUDIO
    jp z, su_select_audio
ENDIF
IFDEF NETCHESSZX_BOARD_3D
    cp ROW_VIEW
    jp z, su_select_view
ENDIF
    ld e, a
    call setup_row_bit_bc
    ld hl, (_setup_defined_mask)
    call setup_row_mask_has_bc
    ld (su_stay), a
    ld a, e
    cp 2
    jp c, su_select_conn_entry
    cp 4
    jr c, su_select_endpoint
    cp ROW_NAME
    jp z, su_select_name
    cp ROW_BOARD
    jr z, su_select_board
    cp ROW_SET
    jr z, su_select_set
    ld b, a
    cp ROW_COLOR
    jp c, su_ret1
    cp ROW_BOARD
    jr c, su_select_binary_low
    cp ROW_HINTS
    jp nz, su_ret1
    ld e, 4
    jr su_select_binary_ptr
su_select_binary_low:
    sub 3
    ld e, a
su_select_binary_ptr:
    ld d, 0
    ld hl, _setup_focus_choice
    add hl, de
    ld a, (su_stay)
    or a
    call nz, su_toggle
    ld a, (hl)
    ld hl, _setup_choice
    add hl, de
    ld (hl), a
    ld a, b
    jr su_define_game_row_and_finish

su_select_board:
    ld a, (_setup_focus_board_theme)
    ld (_setup_game_focus), a
    ld a, ROW_BOARD
su_define_game_row_and_finish:
    call su_set_defined_row
    jp su_after_game_select

su_select_set:
    ld a, ACTION_SET
    ld (CTX_ACTION), a
    ; Accepting a different SET turns EDIT into SAVE: repaint ACTION now,
    ; not when the cursor next reaches it. An answered SET rolls to its next
    ; set first; the resident caller commits it once loaded, or puts the
    ; loaded one back.
    ld a, FLAG_ACTION_UI
    call su_or_flags
    ld a, (su_stay)
    or a
    ret z
    ld hl, _setup_focus_choice + 5
    ld b, 3
    call su_cycle_choice
    jp su_focus_paint

su_select_endpoint:
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH's CODE row: CREATE flips its OFF/ON slot (the text changes, so
    ; the row is redrawn, not only repainted); JOIN types its code.
    ld a, (LINK_MATCH)
    or a
    jr z, su_select_endpoint_plain
    ld a, (_setup_choice)
    or a
    jr nz, su_select_endpoint_plain
    ld hl, LINK_MATCH_CODE_ON
    ld a, (hl)
    xor 1
    ld (hl), a
    xor a
    ld (LINK_MATCH_CODE), a
    ld a, FLAG_RENDER | FLAG_SUPPRESS
    call su_or_flags
    jp su_focus_paint
su_select_endpoint_plain:
ENDIF
    call su_room_editable
    jr z, su_endpoint_define
su_select_name:
su_endpoint_edit:
    call su_begin_room_edit
su_mark_current_suppress:
    call su_focus_paint
    ld a, FLAG_SUPPRESS
    jp su_or_flags
su_endpoint_define:
    ; DIRECT's PORT is always typed, so row 3 lands here only in MQTT.
    ld a, (_setup_cursor)
    cp 3
    jp nz, su_define_row_and_finish

; MQTT's row 3 is the room's broker, its second letter: C, D, E, wrapping
; (docs/wire-contract.md). The changed code and name are redrawn in place.
su_select_broker:
    ld hl, _netchesszx_mqtt_code + 1
    inc (hl)
    ld a, (hl)
    cp 'E' + 1
    jr c, su_sb_dirty
    ld (hl), 'C'
su_sb_dirty:
    ld e, FLAG_RENDER
    jr su_dirty_flags_e

su_select_conn_entry:
    ld e, a
    ; GAME: REVIEW puts LIST in LINK's slot: ALL, PGN, SAVED, in place.
    ld hl, _setup_defined_mask + 1
    bit REVIEW_CHOSEN, (hl)
    jr z, su_select_conn_game
    or a
    jr nz, su_select_list
su_select_conn_game:
    ld a, (su_stay)
    or a
    ld a, e
    jr z, su_select_conn
    or a
    jr nz, su_select_cycle_link
    call su_cycle_game
    xor a
    jr su_select_conn
su_select_cycle_link:
IFDEF NETCHESSZX_SPECTRANEXT
    ; LINK cycles MQTT, DIRECT and MATCH (only MQTT and DIRECT when the
    ; firmware has no matchmaking).
    ld a, (LINK_MATCH_OK)
    add a, 2
    ld b, a
    ld hl, LINK_FOCUS
    call su_cycle_choice
    jp su_select_link
ELSE
    ld hl, _setup_focus_choice + 1
    call su_toggle
    ld a, 1
    jr su_select_conn_pick
ENDIF

su_select_list:
    ld hl, _netchesszx_review_flags
    ld a, (hl)
    and REVIEW_LIST_MASK
    inc a
    cp 3
    jr c, su_list_store
    xor a
su_list_store:
    xor (hl)
    and REVIEW_LIST_MASK
    xor (hl)
    ld (hl), a
    ld e, FLAG_ACTION_UI
; E = flags. Marks the record dirty and repaints the focused row in place.
su_dirty_flags_e:
    call su_mark_dirty
    ld a, e
    call su_or_flags
    jp su_mark_current_suppress

; A = cursor: 0 GAME, 1 LINK. Its defined bit is cursor + 1.
su_select_conn:
    or a
IFDEF NETCHESSZX_SPECTRANEXT
    jp nz, su_select_link
ELSE
    jr nz, su_select_conn_pick
ENDIF
    ld hl, _setup_defined_mask + 1
    bit REVIEW_FOCUS, (hl)
    jr nz, su_select_review
    bit REVIEW_CHOSEN, (hl)
    jr z, su_select_conn_pick
    ; Leaving REVIEW: its rows come back as they were, then CREATE is
    ; committed like any other GAME value.
    res REVIEW_CHOSEN, (hl)
    ld hl, _netchesszx_review_flags
    res 6, (hl)
    call su_select_conn_pick
    jr su_review_toggled
su_select_conn_pick:
    ld e, a
    ld d, 0
    ld hl, _setup_focus_choice
    add hl, de
    ld a, (hl)
    ld hl, _setup_choice
    add hl, de
    inc e
    ld d, e
    call su_select_primary
su_select_conn_result:
    jr z, su_select_unchanged
    ld a, b
    or a
    jr z, su_conn_kept
    call su_prepare_complete_connection
    jp nz, su_after_select
    ; Unfinished menu: keep GAME (and LINK) defined, clear from the next row.
    ld a, (_setup_cursor)
    inc a
    ld (CTX_CLEAR_FROM), a
    add a, a
    dec a
    ld hl, _setup_defined_mask
    and (hl)
    ld (hl), a
    inc hl
    ld (hl), 0
su_conn_kept:
    ; Only LINK auto-defines row 2: the static CREATE+DIRECT IP.
    ld a, (_setup_cursor)
    or a
    jr z, su_after_select
su_link_auto_room:
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH)
    or a
    jp nz, su_link_auto_match
ENDIF
    ld hl, (_setup_choice)
    ld a, h
    or l
    jr nz, su_after_select
    ld a, 2
    ld (CTX_CLEAR_FROM), a
    jp su_define_row_and_finish

; A = focused choice, D = defined bit, HL = stored choice.
; Returns B = value changed, Z only when value and defined bit are unchanged.
su_select_primary:
    ld e, a
    sub (hl)
    ld b, a
    ld (hl), e
    ld hl, _setup_defined_mask
    ld a, (hl)
    ld c, a
    or d
    ld (hl), a
    xor c
    or b
    ret z
    push bc
    call su_update_room
    pop bc
    or 1
    ret

; Choosing REVIEW keeps the cursor on GAME.
su_select_review:
    bit REVIEW_CHOSEN, (hl)
    jr nz, su_select_unchanged
    set REVIEW_CHOSEN, (hl)
    ld hl, _netchesszx_review_flags
    set 6, (hl)
su_review_toggled:
    call su_mark_dirty
    ; GAME's value rolls, then MENU_CONFIG clears the rows that go and draws
    ; the ones that come (CLEAR_REVIEW); the rest of the panel stays.
    ld a, SETUP_CLEAR_REVIEW
    ld (CTX_CLEAR_FROM), a
    call su_focus_paint
    ld a, FLAG_RENDER | FLAG_TIME_UI | FLAG_ACTION_UI | FLAG_SUPPRESS
    jp su_or_flags

su_select_unchanged:
    ; An answered row keeps the cursor. From GAME/LINK the next visible row
    ; is LINK, IP or PORT: any visible mask with ACTION also has rows 1-3,
    ; so nav's ACTION/BOARD hooks idle.
    ld a, FLAG_SUPPRESS
    call su_or_flags
    ld a, (su_stay)
    or a
    ret nz
    jp su_nav_next

; A complete menu remains an editor when GAME/LINK changes. Invalidate only
; the endpoint, then immediately restore it when the stored values are valid.
su_prepare_complete_connection:
    ld hl, _setup_defined_mask + 1
    bit GAME_SETUP_COMPLETE_BIT, (hl)
    ret z
    dec hl
    ld a, (hl)
    and 0xf3
    ld (hl), a
    ld a, SETUP_CLEAR_ENDPOINT
    ld (CTX_CLEAR_FROM), a
    call su_endpoint_valid
    call nz, su_set_defined_rows_2_3
    or 1
    ret

su_define_row_and_finish:
    call su_set_defined_row

su_after_select:
    ld a, 1
    jr su_after_select_dirty
su_after_game_select:
    xor a
su_after_select_dirty:
    ld (SU_MARKS_CONFIG), a
    ld bc, (_setup_defined_mask)
    call su_compute_visible
    ld (su_scratch), hl
    ld a, (CTX_CLEAR_FROM)
    call su_write_force_from_row
    ld a, (su_stay)
    or a
    jp nz, su_as_stay
    ld a, (CTX_CLEAR_FROM)
    cp SETUP_CLEAR_ENDPOINT
    jr nz, su_as_endpoint_progress
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH's CODE row is optional: a changed GAME or LINK continues at
    ; TIME, as the first MATCH answer does.
    ld a, (LINK_MATCH)
    or a
    jr nz, su_as_endpoint_next
ENDIF
    ; Advance through the common filter: GAME goes to LINK; LINK goes to the
    ; first editable endpoint, skipping static CREATE-DIRECT IP.
    ld a, 1
    call setup_row_step
    jr su_as_store_next
su_as_endpoint_progress:
    cp 2
    jr nz, su_as_clear_visible
su_as_endpoint_next:
    ld a, (_setup_defined_mask)
    cpl
    and 0x0c
    ld a, 4
    jr z, su_as_store_next
    ld hl, (_setup_choice)
    ld a, l
    or a
    jr nz, su_as_clear_visible
    ; CREATE: MQTT generates its room and DIRECT keeps a valid stored port
    ; (5000 unless changed), so both continue at TIME; PORT stays reachable.
    ; Only an invalid port still stops on PORT.
su_as_create_endpoint:
    or h
    call z, su_parse_port
    ld a, 3
    jr z, su_as_store_next
    call su_set_defined_rows_2_3
    ld a, 4
    jr su_as_store_next
su_as_clear_visible:
    ld a, (CTX_CLEAR_FROM)
    cp SETUP_CLEAR_NONE
    jr z, su_as_first_new
    ld e, a
    call setup_row_bit_bc
    ld hl, (su_scratch)
    call setup_row_mask_has_bc
    ld a, e
    jr nz, su_as_store_next
su_as_first_new:
    ; The first row that answer revealed: NOTAT's goes on to COLOR (CREATE)
    ; or BOARD, past VIEW and SOUND, which always hold one.
    ld hl, (su_scratch)
    ld de, (_setup_visible_mask)
    ld a, e
    cpl
    and l
    ld l, a
    ld a, d
    cpl
    and h
    ld h, a
    call su_first_row
    cp SETUP_CLEAR_NONE
    jr nz, su_as_store_next
    ld a, 1
    call setup_row_step
    jr su_as_store_next
su_as_stay:
    ; An answered row keeps the cursor and its new value rolls in; the rows
    ; below render only when the change reached them.
    call su_focus_paint
    ld a, (CTX_CLEAR_FROM)
    inc a
    jr nz, su_as_flags
    ld hl, (su_scratch)
    ld de, (_setup_visible_mask)
    or a
    sbc hl, de
    jr nz, su_as_flags
    call su_mark_dirty
    ld a, FLAG_ACTION_UI | FLAG_SUPPRESS
    jp su_or_flags
su_as_store_next:
    ld (_setup_cursor), a
    call su_room_editable
    jr z, su_as_flags
    ld a, (hl)
    or a
    call z, su_begin_room_edit
su_as_flags:
    call su_mark_dirty
    ld a, (SU_MARKS_CONFIG)
    or a
    ld a, FLAG_ACTION_UI | FLAG_RENDER | FLAG_SUPPRESS
    jr z, su_as_ui
    ld a, FLAG_TIME_UI | FLAG_ACTION_UI | FLAG_RENDER | FLAG_SUPPRESS
su_as_ui:
IFDEF NETCHESSZX_SPECTRANEXT
    call su_or_flags
    jp su_nav_notice
ELSE
    jp su_or_flags
ENDIF

IFDEF NETCHESSZX_BOARD_3D
; VIEW always holds an answer: ENTER/SPACE switch the board's view in place,
; once per press.
su_select_view:
    ld hl, _spectrum_next_3d_start_view
    ld a, (hl)
    xor 1
    ld (hl), a
IFDEF NETCHESSZX_CLASSIC_BOOT
    ; The resident VIEW handler puts 2D back and reports an unavailable
    ; kernel.
    ld a, (c3d_ready)
    cp (hl)
    ld a, FLAG_VIEW | FLAG_SUPPRESS
    jp c, su_or_flags
ENDIF
    call su_mark_dirty
IFDEF NETCHESSZX_ULA_3D
    ; SET has different names in each view; RENDER also repaints ACTION.
    ld a, 1 << (ROW_SET - 8)
    ld (CTX_FORCE_HI), a
    ld a, FLAG_VIEW | FLAG_RENDER | FLAG_SUPPRESS
ELSE
    ld a, FLAG_VIEW | FLAG_ACTION_UI | FLAG_SUPPRESS
ENDIF
    call su_or_flags
    jp su_focus_paint
ENDIF

IFDEF NETCHESSZX_SETUP_AUDIO
; SOUND always holds an answer: ENTER/SPACE switch the AY cues on or off in
; place, once per press; SAVE keeps the choice.
su_select_audio:
    ld hl, _netchesszx_audio_mute
    ld a, (hl)
    xor 1
    ld (hl), a
    call su_mark_dirty
    ld a, FLAG_ACTION_UI | FLAG_SUPPRESS
    call su_or_flags
    jp su_focus_paint
ENDIF

; A letter, digit, '-' or '_' on an empty text field (NAME; JOIN's ROOM,
; IP or code) opens its edit and types itself: the resident dispatcher
; leaves QAOP and 5-8 unaliased there.
su_type_first:
    call su_name_char
    or a
    jr z, su_tf_ret1
    ld hl, PLAYER_NAME
    ld a, (_setup_cursor)
    cp ROW_NAME
    jr z, su_tf_check
    call su_room_editable
    jr z, su_tf_ret1
su_tf_check:
    ld a, (hl)
    or a
    jr nz, su_tf_ret1
    call su_begin_room_edit
    call su_focus_paint
    jr su_edit_key
su_tf_ret1:
    ld l, 1
    ret

su_mark_dirty:
    ld a, 1
    ld (_setup_config_dirty), a
    ld (_setup_action_focus), a
    ret

su_edit_key:
    ld a, (CTX_KEY)
    cp KEY_CANCEL
    jr z, su_edit_cancel
    cp 8
    jr z, su_edit_apply
    cp 13
    jr z, su_edit_confirm
    cp 32
    jr z, su_edit_confirm
    cp KEY_LEFT
    jr c, su_edit_char
    cp KEY_END + 1
    jr c, su_edit_apply
su_edit_char:
    ld c, a
    call su_editing_name
    ld a, c
    jr nz, su_edit_char_endpoint
    call su_name_char
    jr su_edit_char_checked
su_edit_char_endpoint:
IFDEF NETCHESSZX_SPECTRANEXT
    ; The joining code takes NAME's characters (digits and letters).
    ld a, (LINK_MATCH)
    or a
    ld a, c
    jr z, su_edit_char_room
    call su_name_char
    jr su_edit_char_checked
su_edit_char_room:
ENDIF
    call su_room_char
su_edit_char_checked:
    or a
    jr z, su_tf_ret1
su_edit_apply:
    ld l, a
    call _spectrum_gui_edit_key
    ld a, l
    or a
    jr z, su_tf_ret1
    ld a, FLAG_EDIT
    jp su_or_flags

su_edit_cancel:
    call _spectrum_gui_edit_hide
    xor a
    ld (_setup_room_editing), a
    call su_restore_edit
    ld a, NOTICE_SELECT
    ld (CTX_NOTICE), a
    ld a, (_setup_edit_row)
    call su_mark_paint_row
    ld a, FLAG_EDIT | FLAG_SUPPRESS
    jp su_or_flags

su_edit_confirm:
    ; NAME is optional: an empty or any filtered entry confirms as typed.
    call su_editing_name
    jr z, su_ec_not_direct
IFDEF NETCHESSZX_SPECTRANEXT
    ; So is the joining code: public hosts need none.
    ld a, (LINK_MATCH)
    or a
    jr nz, su_ec_not_direct
ENDIF
    ; Empty text needs no pre-check: each validator below rejects it.
    ld a, (_setup_choice + 1)
    or a
    jr z, su_ec_direct
    call su_validate_room
    jr nz, su_ec_not_direct
su_ec_bad_room:
    ld a, NOTICE_BAD_ROOM
    jr su_ec_bad
su_ec_direct:
    ld a, (_edit_max)
    cp 5
    jr z, su_ec_check_port
    call su_validate_ip
    jr nz, su_ec_not_direct
su_ec_bad_ip:
    ld a, NOTICE_BAD_IP
    jr su_ec_bad
su_ec_check_port:
    call su_parse_port
    jr nz, su_ec_not_direct
su_ec_bad_port:
    ld a, NOTICE_BAD_PORT
su_ec_bad:
    ; A rejected entry must not survive in the live config: _edit_buf
    ; points straight at the setting, so the invalid text was already
    ; committed and the row stayed marked defined. Put the last accepted
    ; value back and rebind the editor so the user can retype it.
    ld (CTX_NOTICE), a
    call su_restore_edit
    jp su_begin_room_edit
su_ec_not_direct:
    call _spectrum_gui_edit_hide
    xor a
    ld (_setup_room_editing), a
    ld a, (_setup_edit_row)
    call su_set_defined_row
    call su_editing_name
    jr z, su_ec_after_port
    ; MQTT has no port; DIRECT keeps a valid stored port defined, so an
    ; accepted IP continues at TIME instead of walking through PORT.
    ld a, (_setup_choice + 1)
    or a
    call z, su_parse_port
    jr z, su_ec_after_port
    ld a, 3
    call su_set_defined_row
su_ec_after_port:
    ld bc, (_setup_defined_mask)
    call su_compute_visible
    ld (_setup_visible_mask), hl
    ; With PORT defined, an accepted IP steps on from PORT's position.
    ld a, (_setup_defined_mask)
    and 0x08
    jr z, su_ec_step
    ld hl, _setup_cursor
    ld a, (hl)
    cp 2
    jr nz, su_ec_step
    inc (hl)
su_ec_step:
    ld a, 1
    call setup_row_step
    ld (_setup_cursor), a
    call su_mark_dirty
    ld a, (_setup_edit_row)
    ld hl, CTX_FORCE_LO
    call su_or_row_bit
    ld a, NOTICE_SELECT
    ld (CTX_NOTICE), a
    ld a, FLAG_TIME_UI | FLAG_ACTION_UI | FLAG_RENDER | FLAG_SUPPRESS
    jp su_or_flags

su_update_room:
IFDEF NETCHESSZX_SPECTRANEXT
    ; Changing GAME (CREATE <-> JOIN) or changing LINK in CREATE drops any
    ; lobby/typed code before the row and its attributes are redrawn.
    ld a, (_setup_choice)
    add a, d
    cp 3
    jr z, su_ur_keep_code
    xor a
    ld (LINK_MATCH_CODE), a
su_ur_keep_code:
ENDIF
    ld a, (_setup_choice + 1)
    or a
    ret z
    ld a, (_setup_choice)
    or a
    jr z, su_ur_prepare
    call su_validate_room
    ret nz
    scf
su_ur_prepare:
    ld hl, 0x434e
    ld (_netchesszx_mqtt_code), hl
    ld de, _netchesszx_mqtt_code + 2
    ld (de), a
    ret c
    ld hl, (0x5c78)
    ld a, h
    or l
    jr nz, su_ur_seed_done
    ld hl, 0x5a3c
su_ur_seed_done:
    ld b, 2
su_ur_byte:
    ld a, h
    rrca
    rrca
    rrca
    rrca
    call su_ur_store_hex
    ld a, h
    call su_ur_store_hex
    ld h, l
    djnz su_ur_byte
    xor a
    ld (de), a
    ret
su_ur_store_hex:
    and 0x0f
    add a, 0x90
    daa
    adc a, 0x40
    daa
    ld (de), a
    inc de
    ret

su_begin_room_edit:
    ld a, (_setup_cursor)
    ld (_setup_edit_row), a
    call su_edit_target_hl_bc
    ld a, c
    push hl
    ld de, _setup_edit_backup
    ldir
    pop hl
    dec a
    ld c, a
    ld a, 1
    ld (_setup_room_editing), a
    call su_editing_name
    jr z, su_bre_bind
    ld a, (_setup_choice + 1)
    or a
    jr z, su_bre_bind
    ; ROOM edits the broker letter and the four digits after the fixed N.
    ; An incomplete room opens empty: its letter is typed with the digits.
    inc hl
    ld c, 5
    inc hl
    ld a, (hl)
    dec hl
    or a
    jr nz, su_bre_bind
    ld (hl), a
su_bre_bind:
    ld a, c
    ld (_edit_max), a
    call _spectrum_gui_edit_bind
    ; Explicit selection adds PAINT; auto-entry already performs full RENDER.
    ld a, FLAG_EDIT
    jp su_or_flags

su_edit_target_hl_bc:
    ld b, 0
    call su_editing_name
    jr nz, su_edit_target_endpoint
    ld hl, PLAYER_NAME
    ld c, PLAYER_NAME_MAX + 1
    ret
su_edit_target_endpoint:
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH)
    or a
    jr z, su_edit_target_direct
    ld hl, LINK_MATCH_CODE
    ld c, LINK_MATCH_CODE_MAX + 1
    ret
su_edit_target_direct:
ENDIF
    ld hl, _netchesszx_direct_host
    ld c, 16
    ld a, (_setup_choice + 1)
    or a
    jr nz, su_edit_target_mqtt
    ld a, (_setup_edit_row)
    cp 3
    ret nz
    ld hl, _setup_port_text
    ld c, 6
    ret
su_edit_target_mqtt:
    ld hl, _netchesszx_mqtt_code
    inc c
    ret

su_restore_edit:
    call su_edit_target_hl_bc
    ex de, hl
    ld hl, _setup_edit_backup
    ldir
    ld a, (_setup_edit_row)
    cp 3
    ret nz
    jp su_parse_port

su_room_editable:
    ld a, (_setup_choice + 1)
    or a
    jr nz, su_re_mqtt
    ld a, (_setup_cursor)
    cp 3
    jr z, su_re_port
    cp 2
    jr nz, su_re_false
    ld hl, _netchesszx_direct_host
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH: JOIN types the joining code where DIRECT types the IP.
    ld a, (LINK_MATCH)
    or a
    call nz, su_re_code
ENDIF
    ld a, (_setup_choice)
    or a
    ret
su_re_port:
    ld hl, _setup_port_text
    inc a
    ret
su_re_mqtt:
    ld a, (_setup_cursor)
    cp 2
    jr nz, su_re_false
    ld hl, _netchesszx_mqtt_code + 2
    inc a
    ret
su_re_false:
    xor a
    ret
IFDEF NETCHESSZX_SPECTRANEXT
su_re_code:
    ld hl, LINK_MATCH_CODE
    ret
ENDIF

su_endpoint_valid:
    ld a, (_setup_choice + 1)
    or a
    jr nz, su_validate_room
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH)
    or a
    ret nz
ENDIF
    ld hl, (_netchesszx_direct_port)
    ld a, h
    or l
    ret z
    ld a, (_setup_choice)
    or a
    jp nz, su_validate_ip
    inc a
    ret

su_room_char:
    cp '0'
    jr c, su_rc_not_digit
    cp '9' + 1
    ret c
su_rc_not_digit:
    ld c, a
    ld a, (_setup_choice + 1)
    or a
    jr z, su_rc_direct
    ld a, c
    ld d, 'F' + 1
    jr su_alpha_upper
su_rc_direct:
    ld a, (_edit_max)
    cp 5
    jr z, su_rc_bad
    ld a, c
    and 0xfd
    cp ','
    jr z, su_rc_dot
    ld a, c
    sub ':'
    cp 2
    jr c, su_rc_dot
    jr su_rc_bad
su_rc_dot:
    ld a, '.'
    ret
; Z when the edited row is NAME.
su_editing_name:
    ld a, (_setup_edit_row)
    cp ROW_NAME
    ret

; A = typed key. Returns A = the accepted upper-case name character, else 0.
su_name_char:
    cp '-'
    ret z
    cp '_'
    ret z
    cp '0'
    jr c, su_rc_bad
    cp '9' + 1
    ret c
    ld d, 'Z' + 1
su_alpha_upper:
    and 0xdf
    cp 'A'
    jr c, su_rc_bad
    cp d
    ret c
su_rc_bad:
    xor a
    ret

; N, the broker letter (C-E) and four hexadecimal digits.
su_validate_room:
    ld hl, _netchesszx_mqtt_code
    ld a, (hl)
    cp 'N'
    jr nz, su_rc_bad
    inc hl
    ld a, (hl)
    sub 'C'
    cp 3
    jr nc, su_rc_bad
    inc hl
    ld b, 4
su_vr_hex:
    ld a, (hl)
    call su_room_char
    or a
    jr z, su_rc_bad
    ld (hl), a
    inc hl
    djnz su_vr_hex
    ld a, (hl)
    or a
    jr nz, su_rc_bad
    inc a
    ret

; BC = defined rows. Build the visible mask directly in the return pair HL.
su_compute_visible:
    ld hl, MASK_REVIEW
    bit REVIEW_CHOSEN, b
    ret nz
    ld hl, 1
    bit 0, c
    ret z
    ld l, 3
    bit 1, c
    ret z
    ld l, 0x0f
    bit GAME_SETUP_COMPLETE_BIT, b
    jr nz, su_cv_complete

    ; Reveal TIME after the endpoint, NAME after TIME, then the board rows
    ; in screen order: NOTAT (with VIEW and SOUND), CREATE's COLOR, BOARD.
    bit 3, c
    ret z
    set 4, l
    bit 4, c
    ret z
    set 3, h
    bit 3, b
    ret z
    set 6, l
    bit 6, c
    ret z
    ld a, (_setup_choice)
    or a
    jr nz, su_cv_board
    set 5, l
    bit 5, c
    ret z
su_cv_board:
    set 7, l
    bit 7, c
    ret z
    inc h                       ; NAME (0x08) -> NAME + SET (0x09)
IFNDEF NETCHESSZX_BOARD_3D
    bit 0, b
    ret z
    set 1, h
ENDIF
    ret

su_cv_complete:
    ; Keep GAME SETUP visible while an endpoint is being changed. Ignore
    ; the answer bit for JOIN's hidden COLOR or CREATE+DIRECT's fixed IP.
    ld hl, 0x0bdf
    ld de, (_setup_choice)
    ld a, e
    or a
    jr nz, su_cv_join
    set 5, l
    ld a, d
    or a
    jr nz, su_cv_action
    set 2, c
    jr su_cv_action
su_cv_join:
    set 5, c
    ld a, d
    or a
    jr nz, su_cv_action
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH)
    or a
    jr nz, su_cv_action
ENDIF
    ld a, (_netchesszx_direct_host)
    or a
    ret z
su_cv_action:
    inc c
    ret nz
    set 2, h
    ret

IFDEF NETCHESSZX_CLASSIC_BOOT
EXTERN setup_row_step, setup_row_order_step, setup_row_mask_has_bc
EXTERN setup_row_bit_bc, setup_row_visible
ELSE
INCLUDE "asm/app/setup_rows.inc"
ENDIF

; HL = mask. Returns the first row of HL in screen order, or CLEAR_NONE.
su_first_row:
    xor a
    ld d, 1
su_fr_loop:
    ld e, a
    call setup_row_bit_bc
    call setup_row_mask_has_bc
    ld a, e
    ret nz
    call setup_row_order_step
    jr nc, su_fr_loop
    ld a, SETUP_CLEAR_NONE
    ret

su_set_defined_rows_2_3:
    ld hl, _setup_defined_mask
    ld a, (hl)
    or 0x0c
    ld (hl), a
    ret

su_set_defined_row:
    ld hl, _setup_defined_mask
su_or_row_bit:
    call setup_row_bit_bc
    ld a, (hl)
    or c
    ld (hl), a
    inc hl
    ld a, (hl)
    or b
    ld (hl), a
    ret

su_write_force_from_row:
    cp SETUP_CLEAR_ENDPOINT
    jr nz, su_wff_not_endpoint
    ; IP only. COLOR appear/hide stays in MENU_CONFIG so GAME SETUP is
    ; not dirtied when CONNECTION changes after HINTS is already defined.
    ld a, (_setup_visible_mask)
    cpl
    and l
    and 0x20
    or 1 << 2
    ld l, a
    ld h, 0
    jr su_wff_store
su_wff_not_endpoint:
    cp SETUP_CLEAR_NONE
    ret z
su_wff_row:
    call setup_row_bit_bc
    dec bc
    ld a, c
    cpl
    ld l, a
    ld a, b
    cpl
    ld h, a
su_wff_store:
    ld (CTX_FORCE_LO), hl
    ret

su_validate_ip:
    ld hl, _netchesszx_direct_host
    INCLUDE "asm/overlay/setup/ipv4_valid.inc"

su_parse_port:
    ld hl, su_scratch
    push hl
    ld hl, _setup_port_text
    push hl
    call _netchess_mqtt_session_parse_u16_token
    ld a, h
    or l
    ret z
    ld a, (hl)
    or a
    jr nz, ip_fail
    ld hl, (su_scratch)
    ld a, h
    or l
    ret z
    ld (_netchesszx_direct_port), hl
    ret

IFDEF NETCHESSZX_SPECTRANEXT
; LINK focus 0 MQTT, 1 DIRECT, 2 MATCH. MATCH stores DIRECT plus the flag,
; so a flag change alone must still count as a changed LINK value.
su_select_link:
    ld hl, LINK_MATCH
    ld a, (LINK_FOCUS)
    ld c, a
    cp LINK_FOCUS_MATCH
    ld a, 0
    jr nz, su_sl_flag
    inc a
su_sl_flag:
    cp (hl)
    ld (hl), a
    jr z, su_sl_value
    ld a, 0xff
    ld (_setup_choice + 1), a
su_sl_value:
    ld a, c
    or a
    ld a, 1
    jr z, su_sl_store
    xor a
su_sl_store:
    ld hl, _setup_choice + 1
    ld d, 2
    call su_select_primary
    jp su_select_conn_result

; MATCH has no endpoint to enter: its fixed line answers rows 2-3.
su_link_auto_match:
    call su_set_defined_rows_2_3
    ld a, 2
    ld (CTX_CLEAR_FROM), a
    jp su_after_select
ENDIF

; Mutually exclusive visible-mask, IP-digit and parsed-port scratch.
su_scratch: DEFW 0
; Nonzero while ENTER/SPACE acts on a row that was already answered.
su_stay: DEFB 0
; Nonzero when su_after_select also repaints TIME (a CONNECTION row).
su_marks: DEFB 0
