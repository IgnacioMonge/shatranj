/* session_accept_confirm() and session_reject_confirm() as hand-written Z80
   (SESSION_CONFIRM_ASM). Their C in transitions.inc is the host-test path
   and the reference that tests/tools/test_c2asm_session_confirm_res.py
   compares this ASM with (SESSION_CONFIRM_ASM=0). The ASM keeps every call,
   argument, state read and write of the C in the same order, and no callee
   sees a deeper stack than under the C. The tails between the two bodies
   are shared; session_cfm_need returns 1 from either function when L is 0.
   Blocks are ordered so that most jumps stay relative. */

/* Classic checks the takeback apply (SESSION_APP_BOARD_APPLY). */
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
#define SESSION_CONFIRM_BOARD_FAIL 1
#else
#define SESSION_CONFIRM_BOARD_FAIL 0
#endif

/* The ASM hard-codes these values and layouts (app.c pins the widths of
   the confirmation and takeback state it reads). The texts are the symbols
   behind msg_reset_wire (NACK_RESET+5), msg_ack_reset (+1), msg_nack_reset,
   msg_resign_wire (ACK_RESIGN+4) and msg_draw; "" is the NUL of "RN".
   Those text offsets are not constant expressions: the vector test pins
   them. */
typedef char session_confirm_layout_check[
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, last_accepted_takeback_ply) == 6u &&
    offsetof(netchesszx_session_state_t, last_control_accept) == 8u &&
    offsetof(netchesszx_session_state_t, resign_pending) == 9u &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    sizeof(netchesszx_session_state.takeback_pending_ply) == 2u &&
    sizeof(netchesszx_session_state.last_accepted_takeback_ply) == 2u &&
    sizeof(netchesszx_session_state.last_control_accept) == 1u &&
    sizeof(netchesszx_session_state.resign_pending) == 1u &&
    sizeof(netchesszx_session_state.restore_rx_mask) == 1u &&
    sizeof(netchesszx_session_state.game_over) == 1u &&
    sizeof(netchesszx_session_state.control_pending) == 1u &&
    sizeof(msg_restore_rn) == 3u &&
    CONFIRM_NONE == 0u && CONFIRM_RESET_SEND == 2u &&
    CONFIRM_RESET_ACCEPT == 3u && CONFIRM_RESTART_GAME == 4u &&
    CONFIRM_RESIGN_SEND == 5u && CONFIRM_DRAW_SEND == 6u &&
    CONFIRM_TAKEBACK_SEND == 7u && CONFIRM_TAKEBACK_ACCEPT == 8u &&
    CONFIRM_RESTORE_ACCEPT == 9u &&
    CONTROL_PENDING_RESET == 1u && CONTROL_PENDING_DRAW_SENT == 2u &&
    CONTROL_PENDING_DRAW_INCOMING == 3u && CONTROL_REJECT_DRAW == 3u &&
    RESTORE_RX_RECEIVE == 0x10u &&
    NETCHESSZX_SESSION_EVENT_RESET == 0x0e &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RQ == 0x14 &&
    NETCHESSZX_SESSION_EVENT_TAKEBACK == 0x1a &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_WAITING_RESIGN_ACK, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x023du &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_TAKEBACK_SENT, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0217u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_ACCEPTED, SPECTRUM_GUI_MSG_KIND_INFO) == 0x0022u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_TAKEBACK_DONE, SPECTRUM_GUI_MSG_KIND_INFO) == 0x0018u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_DECLINED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0123u
    ? 1 : -1];

static uint8_t session_accept_confirm(void) __naked
{
#asm
    ld a,(_confirm_action)
    sub 2
    jr z,session_cfm_reset_send
    dec a
    jr z,session_cfm_reset_accept
    dec a
    jr z,session_cfm_reset_send
    dec a
    jr z,session_cfm_resign
    dec a
    jr z,session_cfm_draw
    dec a
    jr z,session_cfm_takeback
    dec a
    jp z,session_cfm_takeback_accept
    dec a
    jp nz,session_cfm_one
    ld hl,_msg_restore_ry
    call _session_tcp_send
    call session_cfm_need
    ld a,0x10
    ld (_netchesszx_session_state+10),a
    ld hl,0x0022
    jr session_cfm_takeback_msg
session_cfm_draw:
    ld hl,_NETCHESS_PROTO_DRAW
    call _session_tcp_send
    call session_cfm_need
    ld a,2
    jr session_cfm_wait_ack
session_cfm_reset_accept:
    ld a,(_netchesszx_session_state+14)
    cp 3
    jr nz,session_cfm_ack_reset
    ld l,1
    call _send_draw_reply
    call session_cfm_need
    call _accepted_draw_end
    jr session_cfm_ack_reset_end
session_cfm_takeback:
    ld hl,(_takeback_snapshot_ply)
    push hl
    call _send_takeback_wire
    pop af
    call _tcp_required
    call session_cfm_need
    ld hl,(_takeback_snapshot_ply)
    ld (_netchesszx_session_state+4),hl
    ld hl,0x0217
session_cfm_takeback_msg:
    jr session_cfm_clear_msg
session_cfm_reset_send:
    ld hl,_NETCHESS_PROTO_NACK_RESET+5
    call _netchesszx_session_send_text
    ld a,l
    or a
    jr z,session_cfm_cleanup
    ld a,1
session_cfm_wait_ack:
    ld (_netchesszx_session_state+14),a
    xor a
    ld (_confirm_action),a
    call _notify_wait_opponent_ack
    jr session_cfm_suppress
session_cfm_resign:
    ld hl,_NETCHESS_PROTO_ACK_RESIGN+4
    call _session_tcp_send
    call session_cfm_need
    xor a
    ld (_confirm_action),a
    ld hl,_msg_resignation_lost
    push hl
    call _end_game_over
    pop af
    ld a,1
    ld (_netchesszx_session_state+9),a
    ld hl,0x023d
    jr session_cfm_notify
session_cfm_ack_reset:
    ld hl,_NETCHESS_PROTO_NACK_RESET+1
    call _session_tcp_reply
    call session_cfm_need
    call _accepted_reset_start
session_cfm_ack_reset_end:
    jr session_cfm_suppress
session_cfm_takeback_accept:
    ld hl,(_netchesszx_session_state+4)
    push hl
    call _apply_takeback_snapshot
IF SESSION_CONFIRM_BOARD_FAIL
    ld a,l
    pop hl
    or a
    jr z,session_cfm_board_lost
    push hl
ELSE
    pop hl
    push hl
ENDIF
    push hl
    ld a,1
    push af
    inc sp
    call _session_tcp_move_reply
    ld a,l
    pop hl
    or a
    jr z,session_cfm_one
    ld (_netchesszx_session_state+6),hl
    ld hl,0x0018
session_cfm_clear_msg:
    xor a
    ld (_confirm_action),a
session_cfm_notify:
    call _spectrum_gui_notify_msg
session_cfm_suppress:
    call _suppress_current_key
session_cfm_one:
    ld l,1
    ret
session_cfm_need:
    inc l
    dec l
    ret nz
    inc l
    pop af
    ret
session_cfm_cleanup:
    call _session_mqtt_failure_cleanup
session_cfm_zero:
    ld l,0
    ret
IF SESSION_CONFIRM_BOARD_FAIL
session_cfm_board_lost:
    ld hl,_spectrum_app_overlay_load_error
    ld (_disconnect_message),hl
    jr session_cfm_zero
ENDIF
#endasm
}

static uint8_t session_reject_confirm(void) __naked
{
#asm
    ld a,(_confirm_action)
    sub 3
    jr z,session_cfm_rj_reset
    dec a
    jr z,session_cfm_rj_setup
    sub 4
    jr z,session_cfm_rj_takeback
    dec a
    jr nz,session_cfm_rj_refresh
    ld hl,_msg_restore_rn
    call _netchesszx_session_send_text
    ld a,l
    or a
    jr z,session_cfm_cleanup
    xor a
    ld (_netchesszx_session_state+10),a
    ld l,0x14
    call _note_answer_replay
    ld hl,0x0123
    call _spectrum_gui_notify_msg
    jr session_cfm_rj_restart
session_cfm_rj_nack:
    ld hl,_NETCHESS_PROTO_NACK_RESET
    call _session_tcp_reply
    call session_cfm_need
    ld a,(_netchesszx_session_state+12)
    or a
    jr nz,session_cfm_rj_setup
    ld l,0x0e
    call _note_answer_replay
    call _status_refresh_game
session_cfm_rj_refresh:
    xor a
    ld (_confirm_action),a
    ld hl,_msg_restore_rn+2
    call _notify_info
    call _status_refresh_game
    jr session_cfm_suppress
session_cfm_rj_setup:
    xor a
    ld (_confirm_action),a
    call _disconnect_to_setup
session_cfm_rj_restart:
    xor a
    ld (_confirm_action),a
    jr session_cfm_suppress
session_cfm_rj_reset:
    ld hl,_netchesszx_session_state+14
    ld a,(hl)
    sub 3
    jr nz,session_cfm_rj_nack
    ld (hl),a
    ld l,a
    ld a,3
    ld (_netchesszx_session_state+8),a
    call _send_draw_reply
    call session_cfm_need
session_cfm_rj_refresh_jr:
    jr session_cfm_rj_refresh
session_cfm_rj_takeback:
    ld hl,(_netchesszx_session_state+4)
    push hl
    xor a
    push af
    inc sp
    call _session_tcp_move_reply
    call session_cfm_need
    ld l,0x1a
    call _note_answer_replay
    ld hl,0
    ld (_netchesszx_session_state+4),hl
    jr session_cfm_rj_refresh_jr
#endasm
}
