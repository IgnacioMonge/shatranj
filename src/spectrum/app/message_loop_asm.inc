/* game_message_loop() in hand-written Z80 for the SDCC targets (APP_LOOP_ASM,
   included by app.c). The C in app.c is the host path and the reference
   that tests/tools/test_c2asm_message_loop_res.py compares this with: every
   call, argument and state write of the C, in the same order. Session state
   is read only through the session_fact_* entries of transitions.inc; the
   game ply reset stays the C statement it was.
   IX holds the payload scratch pointer; the caller IX sits above the frame:
   poll result[2], ping[3], on Next the retry period read once at entry,
   then the seven-byte schedule (Classic: 12 bytes, Next: 13, two less
   than the C frame). Each loop pass is a subroutine, so a pass that
   continues returns and a pass that leaves jumps to app_ml_stop; its
   return address takes those two bytes, so every callee enters no deeper
   than under the C. The event stays in B, saved where the C saves it.
   SpectraNext (DIRECT retry period 125/150) fails the layout check below. */
#ifdef NETCHESSZX_JOURNAL_HOOK
#define APP_ML_JOURNAL 1
#else
#define APP_ML_JOURNAL 0
#endif

typedef char app_message_loop_layout_check[
    sizeof(netchesszx_session_schedule_t) == 7u &&
    offsetof(netchesszx_session_schedule_t, mqtt_setup_reannounce_wait) == 0u &&
    offsetof(netchesszx_session_schedule_t, direct_hello_reannounce_wait) == 1u &&
    offsetof(netchesszx_session_schedule_t, pending_retry_wait) == 2u &&
    offsetof(netchesszx_session_schedule_t, control_retry_count) == 3u &&
    offsetof(netchesszx_session_schedule_t, control_cancel_wait) == 4u &&
    offsetof(netchesszx_session_schedule_t, decision_kind) == 6u &&
    sizeof(netchesszx_session_ping_t) == 3u &&
    sizeof(netchesszx_session_event_t) == 1u &&
    sizeof(netchesszx_session_poll_result_t) == 2u &&
    offsetof(netchesszx_session_poll_result_t, event) == 0u &&
    offsetof(netchesszx_session_poll_result_t, retained) == 1u &&
    MQTT_SETUP_REANNOUNCE_TICKS == 200u &&
    NETCHESSZX_SESSION_DIRECT_REPLY_POLLS_AT(50u) == 63u &&
    NETCHESSZX_SESSION_MQTT_REPLY_POLLS_AT(50u) == 63u &&
    NETCHESSZX_SESSION_DIRECT_REPLY_POLLS_AT(60u) == 75u &&
    NETCHESSZX_SESSION_MQTT_REPLY_POLLS_AT(60u) == 75u &&
    NETCHESSZX_SESSION_DIRECT_3S_POLLS_AT(60u) == 90u &&
#if SESSION_ASM_NEXT
    SESSION_ASM_DEFAULT_REPLY == 63u &&
#else
    SESSION_ASM_DEFAULT_REPLY == NETCHESSZX_SESSION_DIRECT_REPLY_POLLS &&
#endif
    NETCHESSZX_TRANSPORT_MQTT == 1u && NETCHESSZX_COLOR_WHITE == 0u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_WAITING_OPPONENT, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0203u &&
    LOCAL_KEY_CHAT_SENT == 2u && SPECTRUM_LINK_PAYLOAD_MAX == 48u &&
    NETCHESSZX_SESSION_POLL_EVENT == 1u && NETCHESSZX_SESSION_POLL_DISCONNECTED == 2u &&
    NETCHESSZX_SESSION_EVENT_CHAT == 0x1b &&
    SESSION_DISPATCH_HANDLED == 1u && SESSION_DISPATCH_EXIT == 2u &&
    SESSION_DISPATCH_HANDLED_LIVE == 3u && SESSION_DISPATCH_RETRY_RESET == 4u ? 1 : -1];

static void game_message_loop(void) __naked
{
#asm
    call _spectrum_net_payload_scratch
    push hl
    ex (sp),ix
    ld hl,0
IF SESSION_ASM_NEXT
    ld a,(_net_uart_direct_idle_ticks)
    cp 90
    ld a,SESSION_ASM_DEFAULT_REPLY
    jr nz,app_ml_period
    ld a,75
app_ml_period:
    push hl
    push hl
    ld h,a
    push hl
    ld l,a
    ld h,200
    push hl
    push hl
    push hl
    dec sp
ELSE
    push hl
    push hl
    ld h,SESSION_ASM_DEFAULT_REPLY
    push hl
    ld h,200
    push hl
    push hl
    push hl
ENDIF
    call _spectrum_gui_side_panels_visible
    inc l
    dec l
    call z,_spectrum_gui_restore_side_panels
    call _reset_board_moves_chat
#endasm
    netchesszx_session_loop_begin();
#asm
    call _clear_disconnected_session_state
    call _session_fact_host_color_ready
    jr z,app_ml_view_done
    call _session_fact_local_color
    jr z,app_ml_view
    ld l,1
app_ml_view:
    call _spectrum_gui_set_board_view
app_ml_view_done:
    call _session_fact_transport
    dec a
    ld l,1
    jr z,app_ml_link
    inc l
app_ml_link:
    call _spectrum_gui_set_connected
    call _status_show_endpoint
    ld hl,0x0203
    call _spectrum_gui_notify_msg
    ld l,0
    call _local_controls_reset
    call app_ml_live
    call _session_begin_link
    call app_ml_tail
app_ml_loop:
    call app_ml_pass
    jr app_ml_loop
app_ml_pass:
    call _spectrum_gui_tick
IF APP_ML_JOURNAL
    call _spectrum_journal_notify
ENDIF
IF SESSION_ASM_RECOVERY
    call _recovery_notify
ENDIF
    ld hl,7+SESSION_ASM_NEXT
    add hl,sp
    call _session_deadline_step
    inc l
    dec l
    jr z,app_ml_key
    call _session_expire_decision
    inc l
    dec l
    jr z,app_ml_stop
    call app_ml_retry
    inc hl
    inc hl
    inc hl
    ld (hl),a
app_ml_key:
    call _spectrum_input_poll_event
    call _process_local_key
    ld a,l
    or a
    jr z,app_ml_lost
    cp 2
    jr nz,app_ml_restart
    ld hl,4
    add hl,sp
    call _netchesszx_session_ping_reset
app_ml_restart:
    ld a,(_setup_restart_requested)
    or a
    jr nz,app_ml_stop
    ld hl,2
    add hl,sp
    push hl
    ld a,48
    push af
    inc sp
    push ix
    inc hl
    inc hl
    push hl
    call _netchesszx_session_poll
    pop af
    pop af
    pop af
    inc sp
    ld a,l
    dec a
    jr z,app_ml_event
    dec a
    jr z,app_ml_lost
    ld hl,7
    add hl,sp
IF SESSION_ASM_NEXT
    ld a,(hl)
    inc hl
ELSE
    ld a,SESSION_ASM_DEFAULT_REPLY
ENDIF
    push af
    inc sp
    push hl
    call _session_idle_step
    pop af
    inc sp
app_ml_tail:
    inc l
    dec l
    ret nz
app_ml_stop:
    ld hl,14+SESSION_ASM_NEXT
    add hl,sp
    ld sp,hl
    pop ix
    ret
app_ml_lost:
    call _handle_opponent_disconnected
    jr app_ml_stop
; SESSION_RETRY_RESET, called from a pass: returns HL at the retry count,
; A = 0 and Z set.
app_ml_retry:
IF SESSION_ASM_NEXT
    ld hl,9
    add hl,sp
    ld a,(hl)
    inc hl
    inc hl
    inc hl
    ld (hl),a
ELSE
    ld hl,11
    add hl,sp
    ld (hl),SESSION_ASM_DEFAULT_REPLY
ENDIF
    inc hl
    xor a
    ld (hl),a
    ret
app_ml_event:
    pop hl
    pop bc
    push bc
    push hl
    push bc
    ld l,c
    call _session_begin_event
    pop bc
    push bc
    push bc
    inc sp
    push ix
    ld b,c
    push bc
    inc sp
    call _session_presence_handle_event
    pop af
    pop af
    pop bc
    ld b,c
    ld a,l
    dec a
    jr z,app_ml_present
    dec a
    jr z,app_ml_stop
    call _session_fact_transport
    dec a
    jr z,app_ml_control
    call _session_fact_peer
    ret z
app_ml_control:
    push bc
    push ix
    push bc
    inc sp
    call _session_control_handle_event
    pop af
    inc sp
    pop bc
    ld a,l
    dec a
    ret z
    dec a
    jr z,app_ml_stop
    dec a
    jr z,app_ml_live
    dec a
    call z,app_ml_retry
    ret z
    push bc
    ld hl,6
    add hl,sp
    push hl
    push ix
    push bc
    inc sp
    call _session_move_event
    pop af
    pop af
    inc sp
    pop bc
    ld a,l
    dec a
    ret z
    dec a
    jr z,app_ml_stop
    ld a,b
    cp 0x1b
    jr nz,app_ml_text
    push bc
    ld a,48
    push af
    inc sp
    push ix
    push ix
    call _netchess_proto_parse_chat
    pop af
    pop af
    inc sp
    inc l
    dec l
    jr z,app_ml_chat_done
    call _session_fact_local_color
    ld a,0x42
    jr z,app_ml_side
    ld a,0x57
app_ml_side:
    push ix
    push af
    inc sp
    call _spectrum_gui_add_chat
    pop af
    inc sp
app_ml_chat_done:
    pop bc
app_ml_text:
    push ix
    push bc
    inc sp
    call _session_text_event
app_ml_drop3:
    pop af
    inc sp
    ret
app_ml_present:
    ld hl,4
    add hl,sp
    push hl
    push bc
    inc sp
    call _session_presence_reset_ping
    jr app_ml_drop3
app_ml_live:
    ld hl,4
    add hl,sp
    jp _netchesszx_session_ping_reset
#endasm
}
