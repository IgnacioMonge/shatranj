/* session_idle_step() and session_move_event() in hand-written Z80 for the
   SDCC targets (SESSION_LOOP_ASM, included by transitions.inc). The C in
   transitions.inc is the host path and the reference that
   tests/tools/test_c2asm_session_loop_res.py compares this with: every
   call, argument and state write of the C, in the same order. The idle
   step tail-jumps to session_presence_reannounce with its own arguments.
   The move handler keeps the C frame (incoming ply, then ply[6], move[6],
   notation[8] and the SAN text[12]) without the IX link; the SAN ready flag
   and display pointer ride on the stack until finish_applied_move. */
typedef char session_loop_layout_check[
    sizeof(netchesszx_session_event_t) == 1u &&
    NETCHESSZX_SESSION_EVENT_MOVE == 0x19 &&
    offsetof(netchesszx_session_state_t, game_ply) == 0u &&
    offsetof(netchesszx_session_state_t, pending_local_ply) == 2u &&
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, game_status_active) == 11u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    offsetof(netchesszx_session_state_t, pending_local_move) == 16u &&
    offsetof(netchesszx_session_state_t, answer_replay_polls) == 22u &&
    offsetof(netchesszx_session_schedule_t, pending_retry_wait) == 2u &&
    offsetof(netchesszx_session_schedule_t, control_retry_count) == 3u &&
    offsetof(netchesszx_session_schedule_t, decision_kind) == 6u &&
    sizeof(netchesszx_session_state.game_ply) == 2u &&
    sizeof(netchesszx_session_state.pending_local_ply) == 2u &&
    sizeof(netchesszx_session_state.takeback_pending_ply) == 2u &&
    sizeof(netchesszx_session_state.restore_rx_mask) == 1u &&
    sizeof(netchesszx_session_state.game_status_active) == 1u &&
    sizeof(netchesszx_session_state.game_over) == 1u &&
    sizeof(netchesszx_session_state.control_pending) == 1u &&
    sizeof(netchesszx_session_state.answer_replay_polls) == 1u &&
    sizeof(((netchesszx_session_schedule_t *)0)->pending_retry_wait) == 1u &&
    sizeof(((netchesszx_session_schedule_t *)0)->control_retry_count) == 1u &&
    sizeof(((netchesszx_session_schedule_t *)0)->decision_kind) == 1u &&
    CONTROL_IS_CANCEL(0x80u) && !CONTROL_IS_CANCEL(0x7Fu) &&
    CONTROL_REPLY_RETRIES == 5u && CONFIRM_NONE == 0u &&
    CONTROL_PENDING_RESET_WAIT == 4u && CONTROL_PENDING_DRAW_WAIT == 6u &&
    RESTORE_TX_AWAIT_ACK == 0x40u &&
    (RESTORE_TX_PENDING | RESTORE_RX_RECEIVE) == 0x90u &&
    GAME_MOVE_TEXT_LEN == 5u && SPECTRUM_SAN_TEXT_MAX == 12u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_GAME_NOT_STARTED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0107u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_TURN, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0106u &&
    SESSION_DISPATCH_UNHANDLED == 0u && SESSION_DISPATCH_HANDLED == 1u &&
    SESSION_DISPATCH_EXIT == 2u ? 1 : -1];

/* Stack: schedule (word), pending_period (byte); returns L. */
static uint8_t session_idle_step(netchesszx_session_schedule_t *schedule,
                                 uint8_t pending_period) __naked
{
    (void)schedule;
    (void)pending_period;
#asm
    ld hl,_netchesszx_session_state+22
    ld a,(hl)
    or a
    jr z,session_lp_decayed
    dec (hl)
session_lp_decayed:
    call _local_retry_pending
    ld a,l
    pop de
    pop hl
    pop bc
    push bc
    push hl
    push de
    inc hl
    inc hl
    inc hl
    or a
    jr nz,session_lp_retry
    ld (hl),a
    dec hl
session_lp_rearm_hl:
    ld (hl),c
session_lp_tail:
    jp _session_presence_reannounce
session_lp_retry:
    dec hl
    ld a,(hl)
    or a
    jr z,session_lp_due
    dec (hl)
    jr nz,session_lp_tail
session_lp_due:
    ld e,l
    ld d,h
    inc hl
    ld a,(hl)
    cp 5
    jr c,session_lp_send
    inc hl
    inc hl
    inc hl
    ld a,(hl)
    or a
    jr z,session_lp_fail
    cp 3
    jr nc,session_lp_rearm
    add a,a
    add a,2
    ld (_netchesszx_session_state+14),a
session_lp_rearm:
    ex de,hl
    jr session_lp_rearm_hl
session_lp_fail:
    call _session_mqtt_failure_cleanup
    call _handle_opponent_disconnected
    ld l,0
    ret
session_lp_send:
    push de
    push bc
    call _retry_pending_outgoing
    call _tcp_required
    pop bc
    pop de
    ld a,l
    or a
    ret z
    ld a,(_netchesszx_session_state+14)
    rlca
    jr nc,session_lp_count
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    jr z,session_lp_rearm
session_lp_count:
    ld h,d
    ld l,e
    inc hl
    inc (hl)
    jr session_lp_rearm
#endasm
}

/* Stack: event (byte), payload (word), ping (word); returns L. */
static uint8_t session_move_event(netchesszx_session_event_t event,
                                  char *payload,
                                  netchesszx_session_ping_t *ping) __naked
{
    (void)event;
    (void)payload;
    (void)ping;
#asm
    EXTERN _netchess_proto_parse_move
    ld hl,2
    add hl,sp
    ld a,(hl)
    sub 0x19
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld l,0
    ret nz
    ld hl,-32
    add hl,sp
    ld sp,hl
    push bc
    ld a,8
    push af
    inc sp
    ld hl,15
    add hl,sp
    push hl
    ld a,6
    push af
    inc sp
    ld bc,-6
    add hl,bc
    push hl
    push af
    inc sp
    add hl,bc
    push hl
    push de
    call _netchess_proto_parse_move
    ld a,l
    ld hl,11
    add hl,sp
    ld sp,hl
    or a
    jp z,session_mv_free
    ld hl,2
    add hl,sp
    push hl
    call _parse_u16
    pop af
    ex (sp),hl
    call _netchesszx_session_ping_reset
    pop de
    push de
    ld a,d
    or e
    jp z,session_mv_reject
    ld a,(_netchesszx_session_state+10)
    and 0x40
    jr nz,session_mv_busy
    ld a,(_netchesszx_session_state+14)
    cp 4
    jr z,session_mv_busy
    and 0x7f
    dec a
    jr z,session_mv_busy
    ld hl,(_netchesszx_session_state)
    sbc hl,de
    jp nc,session_mv_ack
    ld a,(_netchesszx_session_state+10)
    and 0x90
    jr nz,session_mv_busy
    ld a,(_netchesszx_session_state+14)
    rlca
    jr c,session_mv_confirm
    ld hl,(_netchesszx_session_state+4)
    or h
    or l
    jr nz,session_mv_busy
session_mv_confirm:
    ld a,(_confirm_action)
    or a
    jr nz,session_mv_busy_quiet
    ld hl,(_netchesszx_session_state+11)
    ld a,h
    or a
    jr nz,session_mv_nack
    or l
    ld hl,0x0107
    jr z,session_mv_notify
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    jr z,session_mv_turn
    sbc hl,de
    jr nz,session_mv_next
    ld hl,_netchesszx_session_state+16
    push hl
    ld hl,10
    add hl,sp
    push hl
    call _spectrum_streq
    ld a,l
    or a
    jr nz,session_mv_busy
    pop de
    push de
session_mv_next:
    ld hl,(_netchesszx_session_state+2)
    inc hl
    or a
    sbc hl,de
    jr nz,session_mv_pending
    push hl
    call _apply_pending_local_move
    pop af
session_mv_pending:
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    jr z,session_mv_turn
    call _notify_wait_opponent_ack
    jr session_mv_nack
session_mv_busy:
    call _notify_wait_opponent_ack
session_mv_busy_quiet:
    xor a
    push af
    inc sp
    ld hl,3
    add hl,sp
    push hl
    call _send_busy_move_reply
    pop af
    inc sp
    jr session_mv_map
session_mv_turn:
    ld a,(_local_turn)
    or a
    ld hl,0x0106
    jr nz,session_mv_notify
    pop de
    push de
    ld hl,(_netchesszx_session_state)
    inc hl
    sbc hl,de
    jr nz,session_mv_sync
    ld hl,8
    add hl,sp
    call _spectrum_board_is_legal_move
    ld a,l
    or a
    jr nz,session_mv_apply
session_mv_reject:
    call _notify_move_rejected
    jr session_mv_nack
session_mv_notify:
    call _spectrum_gui_notify_msg
session_mv_nack:
    ld hl,2
    add hl,sp
    push hl
    call _netchesszx_session_send_nack_move
    pop af
session_mv_sent:
    call _tcp_required
session_mv_map:
    ld a,l
    or a
    ld a,1
    jr nz,session_mv_free
    inc a
session_mv_free:
    ld hl,34
    add hl,sp
    ld sp,hl
    ld l,a
    ret
session_mv_sync:
    call _notify_move_rejected
    xor a
    jr session_mv_patch
session_mv_ack:
    xor a
    inc a
session_mv_patch:
    pop bc
    ld hl,35
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,_NETCHESS_PROTO_NACK_PREFIX
    jr z,session_mv_copy
    inc hl
    inc de
session_mv_copy:
    push de
    push af
    ld bc,4
    ldir
    inc de
    jr nz,session_mv_ply
    inc de
session_mv_ply:
    push de
    ld hl,6
    add hl,sp
    call _netchesszx_asm_mqtt_strlen8
    pop de
    ld h,0
    add hl,de
    pop af
    jr nz,session_mv_ack_end
    ex de,hl
    ld hl,session_mv_sync_text
    ld bc,5
    ldir
    jr session_mv_reply
session_mv_ack_end:
    push hl
    ld hl,10
    add hl,sp
    call _netchesszx_asm_mqtt_strlen8
    pop de
    ld h,0
    add hl,de
    ld (hl),0
session_mv_reply:
    pop hl
    push hl
    call _session_tcp_reply
    jr session_mv_map
session_mv_apply:
    ld hl,22
    add hl,sp
    push hl
    ld hl,10
    add hl,sp
    push hl
    call _move_san_prepare
    pop af
    pop af
    ld a,l
    ld hl,22
    add hl,sp
    or a
    jr nz,session_mv_display
    ld hl,14
    add hl,sp
    push hl
    ld hl,10
    add hl,sp
    push hl
    call _move_display_text
    pop af
    pop af
    xor a
session_mv_display:
    ; the display pointer takes the incoming slot; ready and incoming go above
    ex (sp),hl
    push af
    push hl
    ld hl,12
    add hl,sp
    call _spectrum_gui_prepare_move
    ld hl,_spectrum_stats_undo
    push hl
    ld hl,14
    add hl,sp
    push hl
    call _spectrum_board_apply_trusted_move_with_undo
    pop af
    pop af
    ld a,l
    or a
    jr z,session_mv_failed
    pop hl
    push hl
    call _takeback_snapshot_save
    pop hl
    ld (_netchesszx_session_state),hl
    ld hl,4
    add hl,sp
    push hl
    call _netchesszx_session_send_ack_move
    pop af
    ; the ACK result takes that slot under (ply, move, san, ready, display, 1)
    pop af
    pop de
    push hl
    ld h,1
    ld l,d
    push hl
    ld d,e
    ld e,a
    push de
    ld hl,26
    add hl,sp
    push hl
    ld bc,-14
    add hl,bc
    push hl
    ld c,-6
    add hl,bc
    push hl
    call _finish_applied_move
    ld hl,10
    add hl,sp
    ld sp,hl
    pop hl
    push hl
    jp session_mv_sent
session_mv_failed:
    pop af
    pop af
    jp session_mv_reject
session_mv_sync_text:
    DEFM "SYNC"
    DEFB 0
#endasm
}
