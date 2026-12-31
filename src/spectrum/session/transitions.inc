#define SESSION_DISPATCH_UNHANDLED 0u
#define SESSION_DISPATCH_HANDLED 1u
#define SESSION_DISPATCH_EXIT 2u
#define SESSION_DISPATCH_HANDLED_LIVE 3u
#define SESSION_DISPATCH_RETRY_RESET 4u

#define SESSION_BEGIN_EVENT(event) do { \
    if ((event) != NETCHESSZX_SESSION_EVENT_CHAT && \
        (event) != netchesszx_session_view()->answer_replay_event) { \
        netchesszx_session_set_answer_replay_polls(0u); \
    } \
} while (0)
#define SESSION_PRESENCE_RESET_PING(event, ping) do { \
    if (netchesszx_transport_is_mqtt() && \
        ((event) == NETCHESSZX_SESSION_EVENT_BYE || \
         (event) == NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE)) { \
        netchesszx_session_ping_reset(ping); \
    } \
} while (0)
#define SESSION_TEXT_EVENT(event, payload) do { \
    if ((event) == NETCHESSZX_SESSION_EVENT_MQTT_TEXT) { \
        SESSION_APP_NOTICE_INFO(payload); \
    } \
} while (0)

/* The three event steps above as calls, for game_message_loop() and its
   hand-written Z80 (APP_LOOP_ASM in app.c), which may not name these
   events or the replay state. */

#ifndef NETCHESSZX_HOST_SESSION_TEST
#define SESSION_REPLAY_DECAY() do { \
    if (netchesszx_session_view()->answer_replay_polls != 0u) { \
        netchesszx_session_decay_answer_replay(); \
    } \
} while (0)
/* Nonzero while a retry of the request answered last may still cross that
   answer: SESSION_BEGIN_EVENT already ended the window for any other event. */
#define answer_replay_live() (netchesszx_session_view()->answer_replay_polls != 0u)
/* Shared verbatim with the production-configuration replay regression. A
   refusal changes nothing, so it is replayed as is; an ACK only while the new
   game it started has no move, or the peer would reset a game this side
   continued. */
#define SESSION_REPLAY_RESET() do { \
    if (answer_replay_live() && \
        (!netchesszx_session_view()->answer_replay_ack || \
         netchesszx_session_view()->game_ply == 0u)) { \
        if (!session_tcp_reply(netchesszx_session_view()->answer_replay_ack \
                                   ? msg_ack_reset : msg_nack_reset)) { \
            goto dispatch_exit; \
        } \
        goto dispatch_handled; \
    } \
} while (0)
#else
#define SESSION_REPLAY_DECAY() ((void)0)
#define SESSION_REPLAY_RESET() ((void)0)
#define answer_replay_live() 0u
#endif

/* The approval interval is below half the 16-bit frame range. */
#define SESSION_DEADLINE_REACHED(now, deadline) \
    ((uint16_t)((now) - (deadline)) < 32768u)

#ifndef NETCHESSZX_HOST_SESSION_TEST
static void session_begin_event(netchesszx_session_event_t event) __z88dk_fastcall;
#endif
static void session_presence_reset_ping(netchesszx_session_event_t event,
                                        netchesszx_session_ping_t *ping);
static void session_text_event(netchesszx_session_event_t event, char *payload);
static void disconnect_to_setup_net(void);
static void session_mqtt_failure_cleanup(void);
static uint16_t parse_u16(const char *text);
static uint8_t session_tcp_move_reply(uint8_t ack, uint16_t ply) NETCHESSZX_CALLEE;
static uint8_t send_takeback_wire(uint16_t ply);
static uint8_t send_move_wire(uint16_t ply, const char *move);
static uint8_t restore_send_chunks(void);
static uint8_t restore_cancel_pending_request(void);
static uint8_t session_cancel_remote_control(uint8_t reset) __z88dk_fastcall;
static uint8_t session_cancel_remote_takeback(uint16_t ply) __z88dk_fastcall;
static void session_send_mach(void);
static uint8_t restore_handle_event(netchesszx_session_event_t event,
                                    char *payload);

#if APP_KEY_ASM || APP_LOOP_ASM
/* Read-only session facts for the application's hand-written Z80
   (APP_KEY_ASM, APP_LOOP_ASM in app.c), which may not name session storage.
   Each entry loads one value and returns it in A and L with Z set when it is
   zero; the pending-ply entry returns the OR of the word's two bytes. */
typedef char session_app_facts_layout_check[
    offsetof(netchesszx_session_state_t, pending_local_ply) == 2u &&
    offsetof(netchesszx_session_state_t, resign_pending) == 9u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    sizeof(netchesszx_session_state.pending_local_ply) == 2u &&
    sizeof(netchesszx_session_state.resign_pending) == 1u &&
    sizeof(netchesszx_session_state.game_over) == 1u &&
    sizeof(netchesszx_session_state.control_pending) == 1u &&
    sizeof(netchesszx_session_peer_ready_state) == 1u &&
    sizeof(netchesszx_session_role) == 1u &&
    sizeof(netchesszx_transport) == 1u &&
    sizeof(netchesszx_host_color_ready) == 1u &&
    sizeof(netchesszx_local_color) == 1u ? 1 : -1];

void session_app_facts(void) __naked
{
#asm
_session_fact_pending_ply:
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    ld l,a
    ret
_session_fact_peer:
    ld a,(_netchesszx_session_peer_ready_state)
    jr session_fact_ret
_session_fact_resign_pending:
    ld a,(_netchesszx_session_state+9)
    jr session_fact_ret
_session_fact_game_over:
    ld a,(_netchesszx_session_state+12)
    jr session_fact_ret
_session_fact_control_pending:
    ld a,(_netchesszx_session_state+14)
    jr session_fact_ret
_session_fact_role:
    ld a,(_netchesszx_session_role)
    jr session_fact_ret
_session_fact_transport:
    ld a,(_netchesszx_transport)
    jr session_fact_ret
_session_fact_host_color_ready:
    ld a,(_netchesszx_host_color_ready)
    jr session_fact_ret
_session_fact_local_color:
    ld a,(_netchesszx_local_color)
session_fact_ret:
    ld l,a
    or a
    ret
#endasm
}
#endif

#if APP_SAVELOAD_ASM || APP_LOW_ASM
typedef char session_app_commits_layout_check[
    offsetof(netchesszx_session_state_t, game_ply) == 0u &&
    offsetof(netchesszx_session_state_t, pending_local_ply) == 2u &&
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, resign_pending) == 9u &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, game_status_active) == 11u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, start_pending) == 13u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    offsetof(netchesszx_session_state_t, pending_local_move) == 16u &&
    RESTORE_RX_RECEIVE == 0x10u &&
    RESTORE_TX_PENDING == 0x80u &&
    (RESTORE_TX_PENDING | RESTORE_TX_AWAIT_ACK | RESTORE_RX_RECEIVE) == 0xd0u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u &&
    sizeof(netchesszx_host_color) == 1u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_STARTS_GAME,
                          SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0225u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_STARTING_GAME,
                          SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0226u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_START_FAILED,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x013eu &&
    sizeof(netchesszx_session_view()->control_pending) == 1u &&
    NETCHESSZX_COLOR_WHITE == 0u &&
    sizeof(netchesszx_local_color) == 1u &&
    CONFIRM_NONE == 0u &&
    CONFIRM_RESTART_GAME == 4u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESTART_GAME_CONFIRM,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0113u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESTART_WAIT,
                          SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0232u &&
    NETCHESSZX_SAVE_FLAG_ACTIVE == 1u &&
    NETCHESSZX_SAVE_FLAG_GAME_OVER == 2u ? 1 : -1];

void session_app_commits(void) __naked
{
#asm
#if APP_SAVELOAD_ASM
_session_fact_restore_rx:
    ld a,(_netchesszx_session_state+10)
    and 0x10
    ld l,a
    ret
_session_commit_game_started:
    ld hl,0
    ld (_netchesszx_session_state),hl
    ld hl,_netchesszx_session_state+9
    xor a
    ld (hl),a
    ld hl,_netchesszx_session_state+11
    ld (hl),1
    inc hl
    ld (hl),a
    inc hl
    ld (hl),a
    ret
_session_commit_takeback:
    ld (_netchesszx_session_state),hl
    ld hl,_netchesszx_session_state+11
    ld (hl),1
    inc hl
    ld (hl),0
    ret
_session_commit_restore:
    ld (_netchesszx_session_state),hl
    ld hl,_netchesszx_session_state+9
    ld (hl),0
    inc hl
    inc hl
    ld c,a
    and 1
    ld (hl),a
    inc hl
    ld a,c
    and 2
    ld (hl),a
    xor a
    inc hl
    ld (hl),a
    inc hl
    ld (hl),a
    ret
#endif
#if APP_LOW_ASM
_session_fact_host_color:
    ld a,(_netchesszx_host_color)
    ret
_session_fact_load_blocked:
    ld hl,_netchesszx_session_state+2
    ld a,(hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    ld de,4
    add hl,de
    or (hl)
    inc hl
    ld c,a
    ld a,(hl)
    and 0xd0
    or c
    inc hl
    inc hl
    inc hl
    or (hl)
    inc hl
    or (hl)
    ld l,a
    ret
_session_set_restore_rx_mask:
    ld (_netchesszx_session_state+10),a
    ret
_session_fact_pending_ply_word:
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    ret
_session_fact_pending_move_ptr:
    ld hl,_netchesszx_session_state+16
    ret
_session_commit_pending_move:
    ld hl,(_netchesszx_session_state+2)
    ld (_netchesszx_session_state),hl
    ret
#endif
#endasm
}
#endif

static void disconnect_to_setup(void)
{
    SESSION_APP_BEGIN_SETUP_EXIT();
    if (SESSION_APP_COMPUTER_ACTIVE()) {
        /* No link to close: computer_play() leaves on its own. */
        return;
    }
    disconnect_to_setup_net();
}

static uint8_t tcp_required(uint8_t sent) __z88dk_fastcall
{
    if (sent) {
        return 1u;
    }
    SESSION_APP_DISCONNECT();
    return 0u;
}

static uint8_t session_tcp_send(const char *text) __z88dk_fastcall
{
    return tcp_required(netchesszx_session_send_text(text));
}

static uint8_t session_tcp_reply(const char *text) __z88dk_fastcall
{
    return tcp_required(netchesszx_session_send_ack_text(text));
}

static uint8_t session_tcp_control_reply(const char *text) __z88dk_fastcall
{
    return tcp_required(netchesszx_session_send_control_text(text));
}

static uint8_t send_draw_reply(uint8_t accepted) __z88dk_fastcall
{
    return tcp_required(accepted ? netchesszx_session_send_ack_move(msg_draw) :
        netchesszx_session_send_nack_move(msg_draw));
}

static void accepted_draw_end(void)
{
    SESSION_APP_END_DRAW();
    netchesszx_session_set_last_control_accept(CONTROL_ACCEPT_DRAW);
}

/* Remembers that this side answered the peer request `event`, for its
   crossing retries. */
static void note_answer_replay(uint8_t event) __z88dk_fastcall
{
#ifndef NETCHESSZX_HOST_SESSION_TEST
    netchesszx_session_set_answer_replay(event);
    netchesszx_session_set_answer_replay_polls(NETCHESSZX_SESSION_DIRECT_3S_POLLS);
#else
    (void)event;
#endif
}

static void accepted_reset_start(void)
{
    SESSION_APP_CLEAR_CONFIRMATION();
    netchesszx_session_set_control_pending(0u);
    SESSION_APP_RESET_START();
    netchesszx_session_set_last_control_accept(CONTROL_ACCEPT_RESET);
    /* The reset already restarted the game at ply 0. */
    note_answer_replay(NETCHESSZX_SESSION_EVENT_RESET);
#ifndef NETCHESSZX_HOST_SESSION_TEST
    netchesszx_session_set_answer_replay_ack();
#endif
}

/* The firmware runs local_action_ready(), retry_pending_outgoing() and
   local_retry_pending() as hand-written Z80. SESSION_RETRY_ASM=0 builds
   their C: the host path and the reference of
   tests/tools/test_c2asm_session_retry_res.py. The ASM makes the calls of
   the C with the same arguments, writes no state and calls nothing before
   the C would; restore_transfer_pending() stays C (would save under 15
   bytes), while session_busy() lives under APP_LOW_ASM. */
#ifndef SESSION_RETRY_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_RETRY_ASM 1
#else
#define SESSION_RETRY_ASM 0
#endif
#endif

#if SESSION_RETRY_ASM
typedef char local_action_ready_check[
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, resign_pending) == 9u &&
    offsetof(netchesszx_session_state_t, game_status_active) == 11u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    sizeof(netchesszx_session_state.takeback_pending_ply) == 2u &&
    sizeof(netchesszx_session_state.resign_pending) == 1u &&
    sizeof(netchesszx_session_state.game_status_active) == 1u &&
    sizeof(netchesszx_session_state.control_pending) == 1u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_WAITING_RESIGN_ACK, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x023du &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_GAME_NOT_STARTED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0107u ? 1 : -1];

/* Returns L. */
static uint8_t local_action_ready(void) __naked
{
#asm
    ld a,(_netchesszx_session_state+9)
    or a
    ld hl,0x023d
    jr nz,lar_notify
    ld a,(_netchesszx_session_state+11)
    or a
    ld hl,0x0107
    jr z,lar_notify
    ld hl,(_netchesszx_session_state+4)
    ld a,(_netchesszx_session_state+14)
    or h
    or l
    ld l,1
    ret z
    call _notify_wait_opponent_ack
    jr lar_zero
lar_notify:
    call _spectrum_gui_notify_msg
lar_zero:
    ld l,0
    ret
#endasm
}
#else
static uint8_t local_action_ready(void)
{
    if (netchesszx_session_view()->resign_pending) {
        SESSION_APP_SHOW_WAITING_RESIGN_ACK();
        return 0u;
    }
    if (!netchesszx_session_view()->game_status_active) {
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_GAME_NOT_STARTED);
        return 0u;
    }
    if (netchesszx_session_view()->control_pending ||
        netchesszx_session_view()->takeback_pending_ply != 0u) {
        SESSION_APP_WAIT_FOR_ACK();
        return 0u;
    }
    return 1u;
}
#endif

/* Both callers have already required an active game. */
static uint8_t send_local_move(const char *move)
{
    uint16_t ply;

    if (netchesszx_session_view()->control_pending &&
        !CONTROL_IS_CANCEL(netchesszx_session_view()->control_pending)) {
        goto wait_opponent_ack;
    }
    /* Both callers have already required no pending local ply. */
    if (netchesszx_session_view()->takeback_pending_ply != 0u) {
        goto wait_opponent_ack;
    }
    if (netchesszx_session_view()->game_ply == 65535u ||
        !SESSION_APP_MOVE_IS_LEGAL(move)) {
        SESSION_APP_REJECT_LOCAL_MOVE();
        return LOCAL_MOVE_REJECTED;
    }
    ply = (uint16_t)(netchesszx_session_view()->game_ply + 1u);
    SESSION_APP_SHOW_LOCAL_MOVE(move);
    if (!SESSION_APP_COMPUTER_ACTIVE() && !send_move_wire(ply, move)) {
        session_mqtt_failure_cleanup();
        return LOCAL_MOVE_NET_FAIL;
    }
    SESSION_APP_CLEAR_MOVE_HINTS();
    netchesszx_session_set_pending_local_ply(ply);
    netchesszx_session_store_pending_move(move);
    return LOCAL_MOVE_SENT;

wait_opponent_ack:
    SESSION_APP_WAIT_FOR_ACK();
    return LOCAL_MOVE_REJECTED;
}

static uint8_t restore_transfer_pending(void)
{
    return (uint8_t)((netchesszx_session_view()->restore_rx_mask &
        (RESTORE_TX_PENDING | RESTORE_TX_AWAIT_ACK | RESTORE_RX_RECEIVE)) != 0u);
}

/* A control, move or takeback awaits its reply, or a Y/N prompt is up. */
#if !APP_LOW_ASM
static uint8_t session_busy(void)
{
    return (uint8_t)(netchesszx_session_view()->control_pending ||
                     netchesszx_session_view()->pending_local_ply != 0u ||
                     netchesszx_session_view()->takeback_pending_ply != 0u ||
                     netchesszx_session_view()->resign_pending ||
                     SESSION_APP_CONFIRMATION() != CONFIRM_NONE);
}
#else
static uint8_t session_busy(void) __naked
{
#asm
    ld hl,(_netchesszx_session_state+2)
    ld de,(_netchesszx_session_state+4)
    ld a,h
    or l
    or d
    or e
    ld hl,_netchesszx_session_state+9
    or (hl)
    ld hl,_netchesszx_session_state+14
    or (hl)
    ld hl,_confirm_action
    or (hl)
    ld l,0
    ret z
    inc l
    ret
#endasm
}
#endif

/* Hide the menu and raise a Y/N prompt: kind in the low byte, error
   message id in the high byte, so each caller loads one register pair. */
static void session_confirm_prompt(uint16_t kind_msg) NETCHESSZX_FASTCALL
{
    SESSION_APP_HIDE_MENU();
    SESSION_APP_CONFIRM((uint8_t)kind_msg);
    SESSION_APP_NOTICE_ERROR_MSG((uint8_t)(kind_msg >> 8));
}

/* OVER: only the host offers a new game, so requests never cross between
   two current builds. The guest waits for that offer with the statistics
   one key away; BREAK leaves on either side. */
#if !APP_LOW_ASM
static void session_game_over_idle(void)
{
    if (netchesszx_session_is_host()) {
        SESSION_APP_CONFIRM(CONFIRM_RESTART_GAME);
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_RESTART_GAME_CONFIRM);
    } else {
        SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_RESTART_WAIT);
    }
}
#else
static void session_game_over_idle(void) __naked
{
#asm
    ld a,(_netchesszx_session_role)
    or a
    ld hl,0x0232            ; SPECTRUM_GUI_MSG_RESTART_WAIT, WAIT
    jr nz,sgoi_notify
    ld a,4                  ; CONFIRM_RESTART_GAME
    ld (_confirm_action),a
    ld hl,0x0113            ; SPECTRUM_GUI_MSG_RESTART_GAME_CONFIRM, ERROR
sgoi_notify:
    jp _spectrum_gui_notify_msg
#endasm
}
#endif
#ifndef SESSION_CONFIRM_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_CONFIRM_ASM 1
#else
#define SESSION_CONFIRM_ASM 0
#endif
#endif

/* Y and N on a pending confirmation. Both return 0 only once the link is
   gone, else 1; accept also returns 1 for an application-only
   confirmation, which it leaves untouched. */
#if SESSION_CONFIRM_ASM
#include "spectrum/session/confirm_asm.inc"
#else
static uint8_t session_accept_confirm(void)
{
    if (SESSION_APP_CONFIRMATION() == CONFIRM_RESET_SEND ||
        SESSION_APP_CONFIRMATION() == CONFIRM_RESTART_GAME) {
        if (!netchesszx_session_send_text(msg_reset_wire)) {
            session_mqtt_failure_cleanup();
            return 0u;
        }
        netchesszx_session_set_control_pending(CONTROL_PENDING_RESET);
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_WAIT_FOR_ACK();
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_RESET_ACCEPT) {
        if (netchesszx_session_view()->control_pending ==
            CONTROL_PENDING_DRAW_INCOMING) {
            if (!send_draw_reply(1u)) { return 1u; }
            accepted_draw_end();
        } else if (!session_tcp_reply(msg_ack_reset)) {
            return 1u;
        } else {
            accepted_reset_start();
        }
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_RESIGN_SEND) {
        if (!session_tcp_send(msg_resign_wire)) { return 1u; }
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_END_LOCAL_RESIGN();
        netchesszx_session_set_resign_pending(1u);
        SESSION_APP_SHOW_WAITING_RESIGN_ACK();
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_DRAW_SEND) {
        if (!session_tcp_send(msg_draw)) { return 1u; }
        netchesszx_session_set_control_pending(CONTROL_PENDING_DRAW_SENT);
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_WAIT_FOR_ACK();
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_TAKEBACK_SEND) {
        if (!tcp_required(send_takeback_wire(SESSION_APP_TAKEBACK_PLY()))) {
            return 1u;
        }
        netchesszx_session_set_takeback_pending_ply(SESSION_APP_TAKEBACK_PLY());
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_TAKEBACK_SENT);
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) {
        if (!session_tcp_send(msg_restore_ry)) { return 1u; }
        netchesszx_session_set_restore_rx_mask(RESTORE_RX_RECEIVE);
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_NOTICE_INFO_MSG(SPECTRUM_GUI_MSG_LOAD_ACCEPTED);
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_TAKEBACK_ACCEPT) {
        uint16_t accepted_ply = netchesszx_session_view()->takeback_pending_ply;
        SESSION_APP_BOARD_APPLY(SESSION_APP_APPLY_TAKEBACK(),
            SESSION_APP_BOARD_LOST();
            return 0u);
        if (!session_tcp_move_reply(1u, accepted_ply)) { return 1u; }
        netchesszx_session_set_last_accepted_takeback_ply(accepted_ply);
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_NOTICE_INFO_MSG(SPECTRUM_GUI_MSG_TAKEBACK_DONE);
    } else {
        /* An application-only confirmation: nothing to do here. */
        return 1u;
    }
    SESSION_APP_SUPPRESS_KEY();
    return 1u;
}

static uint8_t session_reject_confirm(void)
{
    uint8_t was_restart =
        (uint8_t)(SESSION_APP_CONFIRMATION() == CONFIRM_RESTART_GAME);
    if (SESSION_APP_CONFIRMATION() == CONFIRM_RESET_ACCEPT) {
        if (netchesszx_session_view()->control_pending ==
            CONTROL_PENDING_DRAW_INCOMING) {
            netchesszx_session_set_control_pending(0u);
            netchesszx_session_set_last_control_accept(CONTROL_REJECT_DRAW);
            if (!send_draw_reply(0u)) { return 1u; }
        } else if (!session_tcp_reply(msg_nack_reset)) {
            return 1u;
        } else if (netchesszx_session_view()->game_over) {
            /* Declining a new game ends the session, as N on the host's own
               offer does. */
            SESSION_APP_CLEAR_CONFIRMATION();
            SESSION_APP_DISCONNECT_SETUP();
            was_restart = 1u;
        } else {
            note_answer_replay(NETCHESSZX_SESSION_EVENT_RESET);
            SESSION_APP_REFRESH_STATUS();
        }
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTART_GAME) {
        SESSION_APP_CLEAR_CONFIRMATION();
        SESSION_APP_DISCONNECT_SETUP();
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) {
        if (!netchesszx_session_send_text(msg_restore_rn)) {
            session_mqtt_failure_cleanup();
            return 0u;
        }
        netchesszx_session_set_restore_rx_mask(0u);
        note_answer_replay(NETCHESSZX_SESSION_EVENT_RESTORE_RQ);
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_LOAD_DECLINED);
        was_restart = 1u;
    } else if (SESSION_APP_CONFIRMATION() == CONFIRM_TAKEBACK_ACCEPT) {
        if (!session_tcp_move_reply(
                0u, netchesszx_session_view()->takeback_pending_ply)) {
            return 1u;
        }
        note_answer_replay(NETCHESSZX_SESSION_EVENT_TAKEBACK);
        netchesszx_session_set_takeback_pending_ply(0u);
    }
    SESSION_APP_CLEAR_CONFIRMATION();
    if (!was_restart) {
        SESSION_APP_CLEAR_NOTICE();
        SESSION_APP_REFRESH_STATUS();
    }
    SESSION_APP_SUPPRESS_KEY();
    return 1u;
}
#endif

/* session_control_handle_event() is hand-written Z80 on the SDCC targets.
   Its C is the host-test path and the reference that
   tests/tools/test_c2asm_session_control_res.py compares the ASM with
   (SESSION_CONTROL_ASM=0). The ASM keeps every call, argument, state read
   and write of the C in the same order. Past the RESTORE range (a tail
   jump, the stack untouched) it pushes the address of its HANDLED return,
   so a handler that ends HANDLED returns or tail-jumps to its last callee;
   the EXIT, LIVE and UNHANDLED tails drop that address first. The ACK/NACK
   move handler keeps ack, ply[6] and notation[8] in a 16-byte frame. */
#ifndef SESSION_CONTROL_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_CONTROL_ASM 1
#else
#define SESSION_CONTROL_ASM 0
#endif
#endif

#if SESSION_CONTROL_ASM
/* Classic checks the BOARD-loading applies (SESSION_APP_BOARD_APPLY). */
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
#define SESSION_ASM_BOARD_FAIL 1
#else
#define SESSION_ASM_BOARD_FAIL 0
#endif
/* The ASM hard-codes these values, layouts and C conventions (app.c pins
   the widths of the SESSION_APP_CONFIRMATION/TAKEBACK_* state it reads). */
typedef char session_control_layout_check[
    sizeof(netchesszx_session_event_t) == 1u &&
    NETCHESSZX_SESSION_EVENT_ACK_MOVE == 0x04 &&
    NETCHESSZX_SESSION_EVENT_ACK_RESET == 0x05 &&
    NETCHESSZX_SESSION_EVENT_ACK_DRAW == 0x06 &&
    NETCHESSZX_SESSION_EVENT_ACK_GAME_START == 0x07 &&
    NETCHESSZX_SESSION_EVENT_ACK_RESIGN == 0x08 &&
    NETCHESSZX_SESSION_EVENT_NACK_MOVE == 0x09 &&
    NETCHESSZX_SESSION_EVENT_NACK_RESET == 0x0a &&
    NETCHESSZX_SESSION_EVENT_NACK_DRAW == 0x0b &&
    NETCHESSZX_SESSION_EVENT_NACK_GAME_START == 0x0c &&
    NETCHESSZX_SESSION_EVENT_BYE == 0x0d &&
    NETCHESSZX_SESSION_EVENT_RESET == 0x0e &&
    NETCHESSZX_SESSION_EVENT_DRAW == 0x0f &&
    NETCHESSZX_SESSION_EVENT_CANCEL_RESET == 0x10 &&
    NETCHESSZX_SESSION_EVENT_CANCEL_DRAW == 0x11 &&
    NETCHESSZX_SESSION_EVENT_RESIGN == 0x12 &&
    NETCHESSZX_SESSION_EVENT_GAME_START == 0x13 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RQ == 0x14 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RA == 0x18 &&
    NETCHESSZX_SESSION_EVENT_TAKEBACK == 0x1a &&
    NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK == 0x25 &&
    offsetof(netchesszx_session_state_t, game_ply) == 0u &&
    offsetof(netchesszx_session_state_t, pending_local_ply) == 2u &&
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, last_accepted_takeback_ply) == 6u &&
    offsetof(netchesszx_session_state_t, last_control_accept) == 8u &&
    offsetof(netchesszx_session_state_t, resign_pending) == 9u &&
    offsetof(netchesszx_session_state_t, game_status_active) == 11u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, start_pending) == 13u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    offsetof(netchesszx_session_state_t, answer_replay_polls) == 22u &&
    offsetof(netchesszx_session_state_t, answer_replay_ack) == 24u &&
    sizeof(netchesszx_session_role) == 1u && sizeof(netchesszx_transport) == 1u &&
    sizeof(netchesszx_session_peer_ready_state) == 1u &&
    sizeof(msg_nack_reset_busy) == 16u &&
    CONTROL_PENDING_RESET == 1u && CONTROL_PENDING_RESET_WAIT == 4u &&
    CONTROL_PENDING_DRAW_SENT == 2u && CONTROL_PENDING_DRAW_WAIT == 6u &&
    CONTROL_PENDING_DRAW_INCOMING == 3u &&
    CONTROL_PENDING_RESET_CANCEL == 0x81u && CONTROL_PENDING_DRAW_CANCEL == 0x82u &&
    CONTROL_PENDING_TAKEBACK_CANCEL == 0x83u &&
    CONTROL_ACCEPT_DRAW == 2u && CONTROL_REJECT_DRAW == 3u &&
    CONFIRM_NONE == 0u && CONFIRM_RESET_ACCEPT == 3u &&
    CONFIRM_RESTART_GAME == 4u && CONFIRM_TAKEBACK_ACCEPT == 8u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u && NETCHESSZX_TRANSPORT_MQTT == 1u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_GAME_STARTED, SPECTRUM_GUI_MSG_KIND_SUCCESS) == 0x030eu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_TAKEBACK_DONE, SPECTRUM_GUI_MSG_KIND_INFO) == 0x0018u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_TAKEBACK_REJECTED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0119u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESET_REJECTED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x010cu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_DRAW_REJECTED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x010fu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_DRAW_REQUEST, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0111u &&
    (CONFIRM_RESET_ACCEPT | (SPECTRUM_GUI_MSG_RESTART_REQUEST << 8)) == 0x0b03u &&
    (CONFIRM_RESET_ACCEPT | (SPECTRUM_GUI_MSG_RESET_REQUEST << 8)) == 0x0a03u &&
    (CONFIRM_TAKEBACK_ACCEPT | (SPECTRUM_GUI_MSG_TAKEBACK_REQUEST << 8)) == 0x1608u &&
    SESSION_DISPATCH_UNHANDLED == 0u && SESSION_DISPATCH_HANDLED == 1u &&
    SESSION_DISPATCH_EXIT == 2u && SESSION_DISPATCH_HANDLED_LIVE == 3u &&
    SESSION_DISPATCH_RETRY_RESET == 4u ? 1 : -1];

/* Stack: event (byte), payload (word); returns L. */
static uint8_t session_control_handle_event(netchesszx_session_event_t event,
                                           char *payload) __naked
{
    (void)event;
    (void)payload;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    sub 0x14
    cp 5
    jp c,_restore_handle_event
    ld hl,session_ctl_handled
    push hl
    cp 6
    jp z,session_ctl_takeback
    cp 0x11
    jr z,session_ctl_cancel_takeback
    inc a
    jp z,session_ctl_game_start
    inc a
    jp z,session_ctl_resign
    inc a
    jr z,session_ctl_cancel_draw
    inc a
    jr z,session_ctl_cancel_reset
    inc a
    jp z,session_ctl_draw
    inc a
    jp z,session_ctl_reset
    inc a
    inc a
    jr z,session_ctl_nack_start
    inc a
    jp z,session_ctl_nack_draw
    inc a
    jr z,session_ctl_nack_reset
    inc a
    jp z,session_ctl_nack_move
    inc a
    jr z,session_ctl_ack_resign
    inc a
    jp z,session_ctl_ack_start
    inc a
    jr z,session_ctl_ack_draw
    inc a
    jr z,session_ctl_ack_reset
    inc a
    jr z,session_ctl_ack_move
    pop hl
    ld l,0
    ret
session_ctl_cancel_takeback:
    pop hl
    ex de,hl
    call _netchess_proto_takeback_ply
    jp _session_cancel_remote_takeback
session_ctl_cancel_reset:
    inc a
session_ctl_cancel_draw:
    pop hl
    ld l,a
    jp _session_cancel_remote_control
session_ctl_nack_reset_notice:
    call session_ctl_rejected
    ld a,(_netchesszx_session_state+12)
    or a
    ret nz
    jp _status_refresh_game
session_ctl_ack_draw:
    call session_ctl_is_draw
    ret nz
    jp _accepted_draw_end
session_ctl_ack_resign:
    ld hl,_netchesszx_session_state+9
    ld a,(hl)
    or a
    ret z
    ld (hl),0
    ld hl,_msg_resignation_lost
    jp _spectrum_gui_notify_persistent
session_ctl_nack_reset:
    call session_ctl_is_reset
    ret nz
    ld a,(hl)
    ld (hl),0
    ld c,0x81
    ld hl,0x010c
    cp c
    jr z,session_ctl_nack_reset_notice
    ld a,(_netchesszx_session_state+12)
    or a
    jr z,session_ctl_nack_reset_notice
    push hl
    ld hl,10
    add hl,de
    ld a,(hl)
    pop hl
    or a
    ld a,0
    jr nz,session_ctl_nack_reset_notice
    call _spectrum_gui_notify_msg
    call _disconnect_to_setup
    jp session_ctl_exit
session_ctl_nack_start:
    ld hl,_netchesszx_session_state+13
    ld a,(hl)
    or a
    ret z
    ld (hl),0
    ld hl,session_ctl_str_rejected
    call _notify_error
    jp _status_show_endpoint
session_ctl_ack_reset:
    call session_ctl_is_reset
    ret nz
    ld (hl),0
    jp _reset_auto_start
session_ctl_ack_move:
    inc a
session_ctl_nack_move:
    ld hl,-14
    add hl,sp
    ld sp,hl
    ld c,a
    push bc
    ld hl,_NETCHESS_PROTO_NACK_PREFIX
    or a
    jr z,session_ctl_move_prefix
    ld hl,_NETCHESS_PROTO_ACK_PREFIX
session_ctl_move_prefix:
    push hl
    push de
    call _netchess_after_prefix
    ex de,hl
    ld a,8
    push af
    inc sp
    ld hl,9
    add hl,sp
    push hl
    ld a,6
    push af
    inc sp
    ld hl,6
    add hl,sp
    push hl
    push de
    call _netchess_proto_parse_ply_tail
    pop af
    pop af
    pop af
    pop af
    ld a,l
    or a
    jp z,session_ctl_move_handled
    ld hl,8
    add hl,sp
    ld de,_NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX+1
    push de
    push hl
    call _spectrum_streq
    pop bc
    ld b,l                  ; frame[1]: exact TK detail, frame[0]: ACK flag
    push bc
    ld hl,2
    add hl,sp
    push hl
    call _parse_u16
    pop af
    ex de,hl
    ld hl,(_netchesszx_session_state+4)
    ld a,h
    or l
    jr z,session_ctl_move_pending
    ld a,(_takeback_snapshot_local)
    or a
    jr z,session_ctl_move_pending
    sbc hl,de
    jr nz,session_ctl_move_pending
    pop bc
    push bc
    dec c
    jr nz,session_ctl_tk_reply
    ld a,b
    or a
    jr nz,session_ctl_tk_reply
    ld hl,8
    add hl,sp
    ld a,(hl)
    or a
    jr nz,session_ctl_move_pending
session_ctl_tk_reply:
    pop bc
    ld hl,14
    add hl,sp
    ld sp,hl
    ld hl,session_ctl_live_ret
    ex (sp),hl
    ld hl,_netchesszx_session_state+14
    ld a,(hl)
    ld (hl),0
    dec c
    jr nz,session_ctl_move_tk_nack
    call _apply_takeback_snapshot
IF SESSION_ASM_BOARD_FAIL
    ld a,l
    or a
    jr z,session_ctl_board_lost
ENDIF
    ld hl,0x0018
    jp _spectrum_gui_notify_msg
session_ctl_move_pending:
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    jr z,session_ctl_move_handled
    sbc hl,de
    jr nz,session_ctl_move_handled
    pop bc
    push bc
    ld hl,8
    add hl,sp
    dec c
    jr nz,session_ctl_move_nack
    ld a,b
    or a
    jr nz,session_ctl_move_handled
    push hl
    call _apply_pending_local_move
    pop af
    jr session_ctl_move_live
session_ctl_move_handled:
    ld hl,16
    add hl,sp
    ld sp,hl
session_ctl_handled:
    ld l,1
    ret
session_ctl_rejected:
    cp c
    jp nz,_spectrum_gui_notify_msg
    ld l,a
    jp _notify_control_timeout
session_ctl_move_tk_nack:
    ld hl,0
    ld (_netchesszx_session_state+4),hl
    ld c,0x83
    ld hl,0x0119
    jr session_ctl_rejected_refresh
session_ctl_nack_draw:
    call session_ctl_is_draw
    ret nz
    ld a,(hl)
    ld (hl),0
    ld c,0x82
    ld hl,0x010f
session_ctl_rejected_refresh:
    call session_ctl_rejected
    jp _status_refresh_game
IF SESSION_ASM_BOARD_FAIL
session_ctl_board_lost:
    ld hl,_spectrum_app_overlay_load_error
    ld (_disconnect_message),hl
    call _handle_opponent_disconnected
    jp session_ctl_exit
ENDIF
session_ctl_move_nack:
    ld de,_msg_nack_reset_busy+11
    push de
    push hl
    call _spectrum_streq
    ld a,l
    or a
    jr nz,session_ctl_move_retry
    call _pending_local_clear
    call _notify_move_rejected
    call _cursor_show
session_ctl_move_live:
    ld hl,16
    add hl,sp
    ld sp,hl
session_ctl_live:
    pop hl
session_ctl_live_ret:
    ld l,3
    ret
session_ctl_move_retry:
    ld hl,16
    add hl,sp
    ld sp,hl
    pop hl
    ld l,4
    ret
session_ctl_takeback:
    ld hl,_NETCHESS_PROTO_TAKEBACK_PREFIX
    push hl
    push de
    call _netchess_after_prefix
    ld a,h
    or l
    jr z,session_ctl_takeback_ply
    push hl
    call _parse_u16
    pop af
session_ctl_takeback_ply:
    ex de,hl
    ld a,d
    or e
    jr z,session_ctl_takeback_nack
    ld a,(_confirm_action)
    cp 8
    jr nz,session_ctl_takeback_new
    ld hl,(_netchesszx_session_state+4)
    sbc hl,de
    ret z
session_ctl_takeback_new:
    ld hl,(_netchesszx_session_state+6)
    or a
    sbc hl,de
    ld a,1
    jr z,session_ctl_move_reply
    ld hl,(_netchesszx_session_state+11)
    ld a,l
    or a
    jr z,session_ctl_takeback_nack
    ld a,h
    or a
    jr nz,session_ctl_takeback_nack
    push de
    call _session_busy
    pop de
    ld a,l
    or a
    jr nz,session_ctl_takeback_nack
    ld a,(_takeback_snapshot_local)
    or a
    jr nz,session_ctl_takeback_nack
    ld a,(_netchesszx_session_state+22)
    or a
    jr nz,session_ctl_takeback_nack
    ld hl,(_netchesszx_session_state)
    sbc hl,de
    jr nz,session_ctl_takeback_nack
    ld hl,(_takeback_snapshot_ply)
    sbc hl,de
    jr nz,session_ctl_takeback_nack
    ld (_netchesszx_session_state+4),de
    ld hl,0x1608
    jp _session_confirm_prompt
session_ctl_draw_other:
    ld hl,(_netchesszx_session_state+11)
    ld a,h
    or a
    jr nz,session_ctl_draw_nack
    ld a,l
    or a
    jr z,session_ctl_draw_nack
    call _session_busy
    ld a,l
    or a
    jr nz,session_ctl_draw_nack
    ld a,3
    ld (_netchesszx_session_state+14),a
    ld (_confirm_action),a
    ld hl,0x0111
    jp _spectrum_gui_notify_msg
session_ctl_takeback_nack:
    xor a
session_ctl_move_reply:
    push de
    push af
    inc sp
    call _session_tcp_move_reply
    jr session_ctl_result
session_ctl_draw:
    ld a,(_netchesszx_session_state+14)
    cp 3
    ret z
    ld a,(_netchesszx_session_state+8)
    cp 3
    jr z,session_ctl_draw_nack
    cp 2
    jr nz,session_ctl_draw_open
    ld a,(_netchesszx_session_state+12)
    or a
    ld l,1
    jr nz,session_ctl_draw_reply
session_ctl_draw_open:
    call session_ctl_is_draw
    jr nz,session_ctl_draw_other
    ld l,1
    call _send_draw_reply
    call session_ctl_must
    jp _accepted_draw_end
session_ctl_draw_nack:
    ld l,0
session_ctl_draw_reply:
    call _send_draw_reply
session_ctl_result:
    ld a,l
    or a
    ret nz
session_ctl_exit:
    pop hl
    ld l,2
    ret
session_ctl_nack_reset_reply:
    ld hl,_NETCHESS_PROTO_NACK_RESET
session_ctl_tcp_reply:
    call _session_tcp_reply
    jr session_ctl_result
session_ctl_reset:
    ld a,(_netchesszx_session_state+22)
    or a
    jr z,session_ctl_reset_fresh
    ld a,(_netchesszx_session_state+24)
    ld hl,_NETCHESS_PROTO_NACK_RESET
    or a
    jr z,session_ctl_tcp_reply
    inc hl
    ld de,(_netchesszx_session_state)
    ld a,d
    or e
    jr z,session_ctl_tcp_reply
session_ctl_reset_fresh:
    ld a,(_confirm_action)
    cp 3
    jr nz,session_ctl_reset_open
    ld a,(_netchesszx_session_state+14)
    or a
    ret z
session_ctl_reset_open:
    ld a,(_netchesszx_session_state+9)
    or a
    jr nz,session_ctl_reset_busy
    ld a,(_netchesszx_session_state+12)
    or a
    jr z,session_ctl_reset_live
    call session_ctl_is_reset
    jr nz,session_ctl_reset_over
    ld hl,_NETCHESS_PROTO_NACK_RESET+1
    call session_ctl_must_reply
    jp _accepted_reset_start
session_ctl_reset_idle:
    ld a,(_netchesszx_session_state+14)
    ld hl,_confirm_action
    or (hl)
    jr nz,session_ctl_nack_reset_reply
    ld hl,0x0a03
    jp _session_confirm_prompt
session_ctl_reset_live:
    ld a,(_netchesszx_session_state+11)
    or a
    jr z,session_ctl_nack_reset_reply
    call session_ctl_is_reset
    jr z,session_ctl_reset_busy
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    ld hl,(_netchesszx_session_state+4)
    or h
    or l
    jr z,session_ctl_reset_idle
session_ctl_reset_busy:
    ld hl,_msg_nack_reset_busy
    jr session_ctl_tcp_reply
session_ctl_reset_over:
    ld a,(_confirm_action)
    or a
    jr z,session_ctl_reset_restart
    cp 4
    jr nz,session_ctl_nack_reset_reply
session_ctl_reset_restart:
    ld hl,0x0b03
    jp _session_confirm_prompt
session_ctl_start_busy:
    pop hl
    ld a,1
    push af
    inc sp
    ld hl,_NETCHESS_PROTO_GAME_START
    push hl
    call _send_busy_move_reply
    pop af
    inc sp
    jp session_ctl_result
session_ctl_must_reply:
    call _session_tcp_reply
session_ctl_must:
    ld a,l
    or a
    ret nz
    pop hl
    jp session_ctl_exit
session_ctl_start_direct:
    ld a,(_netchesszx_session_state+13)
    or a
    jr nz,session_ctl_start_busy
    call _session_busy
    ld a,l
    or a
    jr nz,session_ctl_start_busy
    call _restore_transfer_pending
    ld a,l
    or a
    jr nz,session_ctl_start_busy
    pop hl
    call _netchesszx_session_direct_apply_start_side
    ld a,l
    or a
    jr nz,session_ctl_start_valid
    ld hl,session_ctl_str_bad
    call _notify_error
    ld hl,session_ctl_str_nack
    call _session_tcp_control_reply
    jp session_ctl_result
session_ctl_game_start:
    ld a,(_netchesszx_session_role)
    or a
    ret z
    push de
    ld a,(_netchesszx_transport)
    dec a
    jr nz,session_ctl_start_direct
    call _netchesszx_session_mqtt_can_accept_game_start
    ld a,l
    or a
    jr nz,session_ctl_start_direct
    pop de
    jp _notify_wait_opponent
session_ctl_ack_start:
    ld a,(_netchesszx_session_state+13)
    or a
    ret z
session_ctl_start_game:
    call _game_start_state
    ld hl,0x030e
    jp _spectrum_gui_notify_msg
session_ctl_is_draw:
    ld bc,0x0602
session_ctl_is_control:
    ld hl,_netchesszx_session_state+14
    ld a,(hl)
    cp b
    ret z
    and 0x7f
    cp c
    ret
session_ctl_resign:
    ld hl,_NETCHESS_PROTO_ACK_RESIGN
    call session_ctl_must_reply
    xor a
    ld (_netchesszx_session_state+9),a
    ld a,(_netchesszx_session_state+11)
    or a
    ret z
    ld hl,_msg_opponent_resign
    push hl
    call _end_game_over
    pop af
    ret
session_ctl_is_reset:
    ld bc,0x0401
    jr session_ctl_is_control
session_ctl_start_valid:
    ld a,(_netchesszx_session_peer_ready_state)
    push af
    call _netchesszx_session_peer_mark_ready
    pop af
    or a
    call z,_session_send_mach
    ld hl,_msg_ack_game_start
    call _session_tcp_control_reply
    call session_ctl_must
    ld hl,(_netchesszx_session_state+11)
    ld a,l
    or a
    jr z,session_ctl_start_game
    ld a,h
    or a
    ret z
    jr session_ctl_start_game
session_ctl_str_nack:
    DEFM "NACK GAME START BAD"
    DEFB 0
    ; Offset the TK checks before the 0x9000 cut with 25 bytes of UI text.
    SECTION rodata_compiler
session_ctl_str_rejected:
    DEFM NETCHESSZX_UI_ERROR_START_REJECTED
    DEFB 0
session_ctl_str_bad:
    DEFM NETCHESSZX_UI_ERROR_BAD_START
    DEFB 0
    SECTION code_compiler
#endasm
}
#else
static uint8_t session_control_handle_event(netchesszx_session_event_t event,
                                           char *payload)
{
    if (event >= NETCHESSZX_SESSION_EVENT_RESTORE_RQ &&
        event <= NETCHESSZX_SESSION_EVENT_RESTORE_RA) {
        return restore_handle_event(event, payload);
    }
    if (event == NETCHESSZX_SESSION_EVENT_ACK_GAME_START) {
        if (netchesszx_session_view()->start_pending) {
            SESSION_APP_START_GAME();
            SESSION_APP_NOTICE_SUCCESS_MSG(SPECTRUM_GUI_MSG_GAME_STARTED);
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_ACK_RESET) {
        if (CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
            netchesszx_session_set_control_pending(0u);
            SESSION_APP_RESET_START();
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_ACK_DRAW) {
        if (CONTROL_IS_LOCAL_DRAW(netchesszx_session_view()->control_pending)) {
            accepted_draw_end();
        }
        goto dispatch_handled;
    }

    /* A move reply answers the pending takeback or the pending move of its
       ply; only a takeback this side asked for takes an ACK or a NACK (the
       peer's request waits for Y/N). A NACK's reason lands in notation:
       BUSY keeps the own move pending so SESSION_IDLE_STEP resends it. */
    if (event == NETCHESSZX_SESSION_EVENT_ACK_MOVE ||
        event == NETCHESSZX_SESSION_EVENT_NACK_MOVE) {
        uint8_t ack = (uint8_t)(event == NETCHESSZX_SESSION_EVENT_ACK_MOVE);
        char ply[6];
        char notation[8];

        if (netchess_proto_parse_ply_tail(
                netchess_after_prefix(payload, ack ? NETCHESS_PROTO_ACK_PREFIX
                                                   : NETCHESS_PROTO_NACK_PREFIX),
                ply, sizeof(ply), notation, (uint8_t)sizeof(notation))) {
            uint8_t takeback_detail = spectrum_streq(notation, NETCHESS_PROTO_TAKEBACK_ACK_DETAIL);
            uint16_t reply_ply = parse_u16(ply);

            if (SESSION_LOCAL_TAKEBACK_PENDING() &&
                reply_ply == netchesszx_session_view()->takeback_pending_ply &&
                (!ack || takeback_detail || notation[0] == '\0')) {
                /* A NACK answering our CANCEL TAKEBACK confirms it. */
                uint8_t cancelled = (uint8_t)(
                    netchesszx_session_view()->control_pending == CONTROL_PENDING_TAKEBACK_CANCEL);

                netchesszx_session_set_control_pending(0u);
                if (ack) {
                    SESSION_APP_BOARD_APPLY(SESSION_APP_APPLY_TAKEBACK(),
                                            goto board_lost);
                    SESSION_APP_NOTICE_INFO_MSG(SPECTRUM_GUI_MSG_TAKEBACK_DONE);
                } else {
                    netchesszx_session_set_takeback_pending_ply(0u);
                    if (cancelled) {
                        SESSION_APP_NOTICE_CONTROL_TIMEOUT(0x83u);
                    } else {
                        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_TAKEBACK_REJECTED);
                    }
                    SESSION_APP_REFRESH_STATUS();
                }
                goto dispatch_live;
            } else if (netchesszx_session_view()->pending_local_ply != 0u &&
                       reply_ply == netchesszx_session_view()->pending_local_ply &&
                       (!ack || !takeback_detail)) {
                if (ack) {
                    SESSION_APP_APPLY_PENDING_MOVE(notation);
                } else {
                    if (spectrum_streq(notation, msg_nack_reset_busy + 11)) {
                        return SESSION_DISPATCH_RETRY_RESET;
                    }
                    SESSION_APP_CLEAR_PENDING_MOVE();
                    SESSION_APP_REJECT_MOVE();
                    SESSION_APP_SHOW_CURSOR();
                    HOST_SESSION_OBSERVE_MOVE_REJECTION(payload);
                }
                goto dispatch_live;
            }
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_NACK_GAME_START) {
        if (netchesszx_session_view()->start_pending) {
            netchesszx_session_set_start_pending(0u);
            SESSION_APP_NOTICE_ERROR(NETCHESSZX_UI_ERROR_START_REJECTED);
            SESSION_APP_SHOW_ENDPOINT();
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_NACK_RESET) {
        if (CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
            uint8_t pending = netchesszx_session_view()->control_pending;
            uint8_t cancelled = (uint8_t)(pending == CONTROL_PENDING_RESET_CANCEL);
            netchesszx_session_set_control_pending(0u);
            if (netchesszx_session_view()->game_over && !cancelled &&
                payload[10] == '\0') {
                /* The opponent declined a new game: the session ends.
                   An expired request (its NACK answers our CANCEL) keeps
                   OVER and the next key offers again. */
                SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_RESET_REJECTED);
                SESSION_APP_DISCONNECT_SETUP();
                goto dispatch_exit;
            } else if (cancelled) {
                SESSION_APP_NOTICE_CONTROL_TIMEOUT(0x81u);
            } else {
                SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_RESET_REJECTED);
            }
            if (!netchesszx_session_view()->game_over) {
                SESSION_APP_REFRESH_STATUS();
            }
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_NACK_DRAW) {
        if (CONTROL_IS_LOCAL_DRAW(netchesszx_session_view()->control_pending)) {
            uint8_t cancelled = (uint8_t)(
                netchesszx_session_view()->control_pending == CONTROL_PENDING_DRAW_CANCEL);

            netchesszx_session_set_control_pending(0u);
            if (cancelled) {
                SESSION_APP_NOTICE_CONTROL_TIMEOUT(0x82u);
            } else {
                SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_DRAW_REJECTED);
            }
            SESSION_APP_REFRESH_STATUS();
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_CANCEL_RESET ||
        event == NETCHESSZX_SESSION_EVENT_CANCEL_DRAW) {
        return session_cancel_remote_control(
            (uint8_t)(event == NETCHESSZX_SESSION_EVENT_CANCEL_RESET));
    }
    if (event == NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK) {
        return session_cancel_remote_takeback(netchess_proto_takeback_ply(payload));
    }

    if (event == NETCHESSZX_SESSION_EVENT_RESET) {
        SESSION_REPLAY_RESET();
        if (SESSION_APP_CONFIRMATION() == CONFIRM_RESET_ACCEPT && netchesszx_session_view()->control_pending == 0u) {
            goto dispatch_handled;
        }
        if (netchesszx_session_view()->resign_pending) {
            if (!session_tcp_reply(msg_nack_reset_busy)) {
                goto dispatch_exit;
            }
        } else if (netchesszx_session_view()->game_over) {
            if (CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
                if (!session_tcp_reply(msg_ack_reset)) {
                    goto dispatch_exit;
                }
                accepted_reset_start();
            } else if (SESSION_APP_CONFIRMATION() != CONFIRM_NONE &&
                       SESSION_APP_CONFIRMATION() != CONFIRM_RESTART_GAME) {
                /* The local S:STATS/RESTART prompt is only an offer: the
                   peer's request supersedes it and asks this player. */
                if (!session_tcp_reply(msg_nack_reset)) {
                    goto dispatch_exit;
                }
            } else {
                SESSION_CONFIRM_PROMPT(CONFIRM_RESET_ACCEPT, SPECTRUM_GUI_MSG_RESTART_REQUEST);
            }
        } else if (netchesszx_session_view()->game_status_active &&
                  (CONTROL_IS_RESET(netchesszx_session_view()->control_pending) ||
                    netchesszx_session_view()->resign_pending ||
                    netchesszx_session_view()->pending_local_ply != 0u || netchesszx_session_view()->takeback_pending_ply != 0u)) {
            if (!session_tcp_reply(msg_nack_reset_busy)) {
                goto dispatch_exit;
            }
        } else if (!netchesszx_session_view()->game_status_active || netchesszx_session_view()->control_pending ||
            SESSION_APP_CONFIRMATION() != CONFIRM_NONE) {
            if (!session_tcp_reply(msg_nack_reset)) {
                goto dispatch_exit;
            }
        } else {
            SESSION_CONFIRM_PROMPT(CONFIRM_RESET_ACCEPT, SPECTRUM_GUI_MSG_RESET_REQUEST);
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_RESIGN) {
        /* ACK unconditionally: a retransmitted RESIGN (our ACK was lost)
           must be re-ACKed or the peer retries forever. */
        if (!session_tcp_reply(msg_ack_resign)) {
            goto dispatch_exit;
        }
        netchesszx_session_set_resign_pending(0u);
        if (netchesszx_session_view()->game_status_active) {
            SESSION_APP_END_OPPONENT_RESIGN();
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_ACK_RESIGN) {
        if (netchesszx_session_view()->resign_pending) {
            netchesszx_session_set_resign_pending(0u);
            SESSION_APP_SHOW_LOCAL_RESIGN();
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_DRAW) {
        if (netchesszx_session_view()->control_pending == CONTROL_PENDING_DRAW_INCOMING) {
            goto dispatch_handled;
        }
        /* The finished game's accepted DRAW survives later declined RESETs. */
        if (netchesszx_session_view()->last_control_accept == CONTROL_ACCEPT_DRAW &&
            netchesszx_session_view()->game_over) {
            if (!send_draw_reply(1u)) {
                goto dispatch_exit;
            }
            goto dispatch_handled;
        }
        /* A declined DRAW answers a crossed retransmission the same way,
           ahead of the crossed-offer check, as the canonical reducer does. */
        if (netchesszx_session_view()->last_control_accept == CONTROL_REJECT_DRAW) {
            goto draw_nack;
        }
        if (CONTROL_IS_LOCAL_DRAW(netchesszx_session_view()->control_pending)) {
            if (!send_draw_reply(1u)) {
                goto dispatch_exit;
            }
            accepted_draw_end();
            goto dispatch_handled;
        } else if (netchesszx_session_view()->game_over || !netchesszx_session_view()->game_status_active ||
                   session_busy()) {
draw_nack:
            if (!send_draw_reply(0u)) {
                goto dispatch_exit;
            }
        } else {
            netchesszx_session_set_control_pending(CONTROL_PENDING_DRAW_INCOMING);
            SESSION_APP_CONFIRM(CONFIRM_RESET_ACCEPT);
            SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_OPPONENT_DRAW_REQUEST);
        }
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_TAKEBACK) {
        const char *requested_text = netchess_after_prefix(payload, msg_takeback_wire);
        uint16_t requested_ply = requested_text == 0 ? 0u : parse_u16(requested_text);

        if (requested_ply != 0u && SESSION_APP_CONFIRMATION() == CONFIRM_TAKEBACK_ACCEPT &&
            netchesszx_session_view()->takeback_pending_ply == requested_ply) {
            goto dispatch_handled;
        }

        /* Retransmit of an already-applied takeback (peer missed our ACK
           on the split ack-topic). Re-ACK idempotently instead of NACKing.
           Tracked explicitly: cleared on the next applied move and on
           reset/restore/game-over. */
        if (requested_ply != 0u &&
            requested_ply == netchesszx_session_view()->last_accepted_takeback_ply) {
            if (!session_tcp_move_reply(1u, requested_ply)) {
                goto dispatch_exit;
            }
            goto dispatch_handled;
        }

        /* answer_replay_live(): a retry of the takeback just declined. */
        if (requested_ply == 0u || !netchesszx_session_view()->game_status_active || netchesszx_session_view()->game_over ||
            session_busy() || SESSION_APP_TAKEBACK_IS_LOCAL() || answer_replay_live() ||
            requested_ply != netchesszx_session_view()->game_ply ||
            requested_ply != SESSION_APP_TAKEBACK_PLY()) {
            if (!session_tcp_move_reply(0u, requested_ply)) {
                goto dispatch_exit;
            }
            goto dispatch_handled;
        }
        /* The menu repaint reads no session state. */
        netchesszx_session_set_takeback_pending_ply(requested_ply);
        SESSION_CONFIRM_PROMPT(CONFIRM_TAKEBACK_ACCEPT, SPECTRUM_GUI_MSG_TAKEBACK_REQUEST);
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_GAME_START) {
        if (netchesszx_session_is_host()) {
            goto dispatch_handled;
        }
        if (netchesszx_transport_is_mqtt() &&
            !netchesszx_session_mqtt_can_accept_game_start()) {
            SESSION_APP_NOTICE_WAIT();
            goto dispatch_handled;
        }
        if (netchesszx_session_view()->start_pending || session_busy() ||
            restore_transfer_pending()) {
            if (!SESSION_APP_SEND_BUSY_MOVE_REPLY(NETCHESS_PROTO_GAME_START, 1u)) {
                goto dispatch_exit;
            }
            goto dispatch_handled;
        }
        if (!netchesszx_session_direct_apply_start_side(payload)) {
            SESSION_APP_NOTICE_ERROR(NETCHESSZX_UI_ERROR_BAD_START);
            if (!session_tcp_control_reply("NACK GAME START BAD")) {
                goto dispatch_exit;
            }
            goto dispatch_handled;
        }
        {
            uint8_t was_ready = netchesszx_session_peer_view();

            netchesszx_session_peer_mark_ready();
            if (!was_ready) {
                session_send_mach();
            }
        }
        /* ACK before the blocking piece reveal so the host starts in parallel. */
        if (!session_tcp_control_reply(msg_ack_game_start)) {
            goto dispatch_exit;
        }
        if (!netchesszx_session_view()->game_status_active || netchesszx_session_view()->game_over) {
            SESSION_APP_START_GAME();
            SESSION_APP_NOTICE_SUCCESS_MSG(SPECTRUM_GUI_MSG_GAME_STARTED);
        }
        goto dispatch_handled;
    }

    return SESSION_DISPATCH_UNHANDLED;
dispatch_handled:
    return SESSION_DISPATCH_HANDLED;
#ifdef SESSION_APP_BOARD_LOST
board_lost:
    /* BOARD could not load: this board no longer matches the peer's. */
    SESSION_APP_BOARD_LOST();
    SESSION_APP_DISCONNECT();
#endif
dispatch_exit:
    return SESSION_DISPATCH_EXIT;
dispatch_live:
    return SESSION_DISPATCH_HANDLED_LIVE;
}
#endif

#if APP_COMPUTER
/* GAME: CPU has no peer: answer a restart, a draw offer or a resignation as
   one would. The computer takes a draw from ply 40 when its score is not above
   zero or the game has been level and quiet for 4 of its moves; from ply 80 it
   offers one itself after 10. Returns 0 when a restart cannot reload the
   engine. */
extern uint8_t computer_load(void);
/* The computer's moves in a row with a level score and no capture or pawn
   move on either side, and whether its score is not above zero
   (computer_judge). A restart or a new game need not clear it: by ply 40 the
   count is either their own or past both limits. */
static uint8_t computer_calm;

#if !defined(COMPUTER_REPLY_ASM) && defined(NETCHESSZX_SDCC_IY) && \
    !defined(NETCHESSZX_HOST_TEST)
#define COMPUTER_REPLY_ASM 1
#endif
#if COMPUTER_REPLY_ASM
typedef char computer_reply_asm_contract[
    NETCHESSZX_SESSION_EVENT_ACK_RESET == 5 &&
    NETCHESSZX_SESSION_EVENT_ACK_DRAW == 6 &&
    NETCHESSZX_SESSION_EVENT_NACK_DRAW == 11 &&
    NETCHESSZX_SESSION_EVENT_ACK_RESIGN == 8 &&
    NETCHESSZX_SESSION_EVENT_DRAW == 15 && CONTROL_PENDING_DRAW_INCOMING == 3 &&
    CONTROL_IS_RESET(1) && CONTROL_IS_RESET(0x81) && CONTROL_IS_RESET(4) &&
    !CONTROL_IS_RESET(2) && !CONTROL_IS_RESET(0x84) ? 1 : -1];

static uint8_t session_computer_reply(void) __naked
{
#asm
    ld a,(_netchesszx_session_state+14)
    or a
    jr z,scr_idle
    cp 3
    jr z,scr_done                       ; its own offer waits for the player
    cp 4
    jr z,scr_reset
    and 0x7f
    dec a
    jr z,scr_reset
    ld hl,(_netchesszx_session_state)
    ld bc,-40
    add hl,bc
    ld a,11
    jr nc,scr_event                     ; before ply 40
    ld a,(_computer_calm)
    cp 4
    ld a,11
    jr c,scr_event                      ; it stands better
    ld a,6
    jr scr_event
scr_reset:
    call _computer_load
    ld a,l
    or a
    ret z
    ld a,5
    jr scr_event
scr_idle:
    ld a,(_netchesszx_session_state+9)
    or a
    ld a,8
    jr nz,scr_event
    ld a,(_local_turn)
    or a
    jr z,scr_done                       ; its own move comes first
    ld hl,(_netchesszx_session_state)
    ld bc,-80
    add hl,bc
    jr nc,scr_done                      ; before ply 80
    ld hl,_computer_calm
    ld a,(hl)
    and 0x7f
    cp 10
    jr c,scr_done
    xor (hl)
    ld (hl),a                           ; a declined offer starts over
    ld a,15
scr_event:
    ld hl,0
    push hl
    push af
    inc sp
    call _session_control_handle_event
    pop af
    inc sp
scr_done:
    ld l,1
    ret
#endasm
}
#else
static uint8_t session_computer_reply(void)
{
    netchesszx_session_event_t event;

    if (netchesszx_session_view()->control_pending == CONTROL_PENDING_DRAW_INCOMING) {
        return 1u; /* its own offer waits for the player */
    }
    if (netchesszx_session_view()->control_pending) {
        if (CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
            if (!computer_load()) {
                return 0u;
            }
            event = NETCHESSZX_SESSION_EVENT_ACK_RESET;
        } else {
            event = netchesszx_session_view()->game_ply >= 40u &&
                    computer_calm >= 4u /* or COMPUTER_CALM_NO_EDGE */
                ? NETCHESSZX_SESSION_EVENT_ACK_DRAW
                : NETCHESSZX_SESSION_EVENT_NACK_DRAW;
        }
    } else if (netchesszx_session_view()->resign_pending) {
        event = NETCHESSZX_SESSION_EVENT_ACK_RESIGN;
    } else if (SESSION_APP_HAS_LOCAL_TURN() &&
               netchesszx_session_view()->game_ply >= 80u &&
               (computer_calm & COMPUTER_CALM_COUNT) >= 10u) {
        computer_calm &= COMPUTER_CALM_NO_EDGE; /* a declined offer starts over */
        event = NETCHESSZX_SESSION_EVENT_DRAW;
    } else {
        return 1u;
    }
    (void)session_control_handle_event(event, 0);
    return 1u;
}
#endif
#endif

/* === COLD DURING GAME: CPU === */

#ifndef NETCHESSZX_HOST_SESSION_TEST
static void session_begin_event(netchesszx_session_event_t event) __z88dk_fastcall
{
    SESSION_BEGIN_EVENT(event);
}
#endif

#if !APP_LOW_ASM
static uint8_t game_start_local(uint8_t start_key)
{
    if (netchesszx_session_view()->game_status_active) {
        return 1u;
    }
    if (!netchesszx_session_can_start_game()) {
        SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_OPPONENT_STARTS_GAME);
        return 1u;
    }
    if (netchesszx_session_view()->start_pending) {
        SESSION_APP_WAIT_FOR_ACK();
        return 1u;
    }
    SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_STARTING_GAME);
    if (!netchesszx_session_send_start_game()) {
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_START_FAILED);
        return 0u;
    }
    netchesszx_session_set_game_over(0u);
    netchesszx_session_set_start_pending(1u);
    SESSION_APP_SUPPRESS_KEY_UNTIL_RELEASE(start_key);
    SESSION_APP_SHOW_CURSOR();
    return 1u;
}
#else
static uint8_t game_start_local(uint8_t start_key) __naked
{
    (void)start_key;
#asm
    ld a,(_netchesszx_session_state+11)
    or a
    jr nz,gsl_one
    ld a,(_netchesszx_session_role)
    or a
    ld hl,0x0225
    jr nz,gsl_notify_one
    ld a,(_netchesszx_session_state+13)
    or a
    jr z,gsl_send
    call _notify_wait_opponent_ack
    jr gsl_one
gsl_send:
    ld hl,0x0226
    call _spectrum_gui_notify_msg
    call _netchesszx_session_send_start_game
    ld a,l
    or a
    jr nz,gsl_started
    ld hl,0x013e
    call _spectrum_gui_notify_msg
    ld l,0
    ret
gsl_started:
    ld hl,0x0100
    ld (_netchesszx_session_state+12),hl
    ld hl,2
    add hl,sp
    ld l,(hl)
    call _suppress_key_until_release
    call _cursor_show
    jr gsl_one
gsl_notify_one:
    call _spectrum_gui_notify_msg
gsl_one:
    ld l,1
    ret
#endasm
}
#endif

static void disconnect_to_setup_net(void)
{
#ifdef NETCHESSZX_SPECTRANEXT
    uint8_t sent;
#endif

    if (netchesszx_transport_is_mqtt()) {
        /* Only an activated seat owns a room channel and retained presence. */
        if (netchesszx_session_identity_host_color_ready() &&
            netchesszx_session_identity_mqtt_session_id() != 0u) {
            (void)netchesszx_session_send_text(msg_bye);
            session_mqtt_failure_cleanup();
        }
        spectrum_net_mqtt_stop();
    } else {
#ifdef NETCHESSZX_SPECTRANEXT
        sent = netchesszx_session_send_text(msg_bye);
        /* Warm Setup preflight does not close the cartridge stream. */
        SESSION_APP_CLOSE_DIRECT(sent ? 150u : 0u);
        spectrum_net_start_uart();
#else
        (void)netchesszx_session_send_text(msg_bye);
#endif
    }
    SESSION_APP_FINISH_SETUP_EXIT();
}

static void session_mqtt_failure_cleanup(void)
{
    if (netchesszx_transport_is_mqtt()) {
        (void)netchesszx_session_mqtt_publish_offline(
            NETCHESSZX_SESSION_ROUTE_PRESENCE);
    }
}

#if !APP_LOW_ASM
static uint16_t parse_u16(const char *text)
{
    uint16_t value;
    return netchess_mqtt_session_parse_u16_token(text, &value) == 0 ? 0u : value;
}
#else
static uint16_t parse_u16(const char *text) __naked
{
    (void)text;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    push hl                 ; reserve 2-byte stack slot for value
    ld hl,0
    add hl,sp
    push hl
    push de
    call _netchess_mqtt_session_parse_u16_token
    pop de
    ld a,h
    or l
    ret z
    ex de,hl
    ret
#endasm
}
#endif

static void netchesszx_session_phase_clear(void)
{
    /* restore_rx_mask, game_status_active, game_over, start_pending and
       control_pending: one block is 15 bytes shorter than five stores. */
    memset(&netchesszx_session_state.restore_rx_mask, 0, 5u);
}

static void session_presence_reset_ping(netchesszx_session_event_t event,
                                        netchesszx_session_ping_t *ping)
{
    SESSION_PRESENCE_RESET_PING(event, ping);
}

static void session_text_event(netchesszx_session_event_t event, char *payload)
{
    SESSION_TEXT_EVENT(event, payload);
}

static uint8_t session_begin_link(void)
{
    if (!netchesszx_session_direct_send_hello()) {
        SESSION_APP_DISCONNECT();
        return 0u;
    }
    return 1u;
}

/* The firmware builds the wire texts of session_tcp_move_reply(),
   send_takeback_wire() and send_move_wire() in hand-written Z80
   (SESSION_WIRE_ASM), with the calling conventions of the C: hand-written
   callers in this unit and in confirm_asm.inc push their arguments.
   SESSION_WIRE_ASM=0 builds their C: the host path and the
   reference of tests/tools/test_c2asm_session_wire_res.py, which also pins
   the protocol prefixes the ASM tests (a MOVE text is the one that starts
   with 'M'). The two senders share one body. */
#ifndef SESSION_WIRE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_WIRE_ASM 1
#else
#define SESSION_WIRE_ASM 0
#endif
#endif

#if SESSION_WIRE_ASM
/* The ASM below hard-codes these values. */
typedef char session_wire_check[
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    sizeof(netchesszx_session_state.control_pending) == 1u &&
    CONTROL_PENDING_TAKEBACK_CANCEL == 0x83u ? 1 : -1];

/* Only TAKEBACK replies use this helper. Stack: ack (byte), ply (word),
   both popped here. The nine bytes under SP fit "65535 TK" and the NUL. */
static uint8_t session_tcp_move_reply(uint8_t ack, uint16_t ply) NETCHESSZX_CALLEE __naked
{
    (void)ack;
    (void)ply;
#asm
    pop bc
    dec sp
    pop af                  ; A = ack
    pop de                  ; DE = ply
    push bc
    ld hl,-9
    add hl,sp
    ld sp,hl
    push hl                 ; the argument of the sender
    push af
    push de
    push hl
    call _spectrum_append_u16
    pop af
    or a
    jr z,stmr_nack
    ld de,_NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX
    push de
    push hl
    call _spectrum_append_text
    call _netchesszx_session_send_ack_move
    jr stmr_sent
stmr_nack:
    call _netchesszx_session_send_nack_move
stmr_sent:
    inc sp
    pop af
    pop af
    pop af
    pop af
    pop af
    jp _tcp_required
#endasm
}
#else
static uint8_t session_tcp_move_reply(uint8_t ack, uint16_t ply) NETCHESSZX_CALLEE
{
    char ply_text[5u + sizeof(NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX)];
    char *end = spectrum_append_u16(ply_text, ply);

    if (ack) {
        (void)spectrum_append_text(end, NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX);
    }
    return tcp_required(ack
        ? netchesszx_session_send_ack_move(ply_text)
        : netchesszx_session_send_nack_move(ply_text));
}
#endif

#if SESSION_WIRE_ASM
/* Stack: ply (word), then move (word) for send_move_wire(); returns L.
   DE = the prefix; IX frame: ply +4, move +6, the 24-byte text at -24.
   send_move_wire() is the entry below; a MOVE text goes on with " <move>". */
static uint8_t send_takeback_wire(uint16_t ply) __naked
{
    (void)ply;
#asm
    EXTERN _NETCHESS_PROTO_TAKEBACK_PREFIX
    EXTERN _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX
    EXTERN _NETCHESS_PROTO_MOVE_PREFIX
    EXTERN _netchesszx_asm_ld_hl_ix4
    EXTERN _netchesszx_asm_ld_de_ix6
    EXTERN _netchesszx_asm_leave_ix
    ld de,_NETCHESS_PROTO_TAKEBACK_PREFIX
    ld a,(_netchesszx_session_state+14)
    cp 0x83
    jr nz,swr_build
    ld de,_NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX
    jr swr_build
_send_move_wire:
    ld de,_NETCHESS_PROTO_MOVE_PREFIX
swr_build:
    call ___sdcc_enter_ix
    ld hl,-24
    add hl,sp
    ld sp,hl
    push de
    push hl
    call _spectrum_append_text
    ex de,hl
    call _netchesszx_asm_ld_hl_ix4
    push hl
    push de
    call _spectrum_append_u16
    ld a,(ix-24)
    cp 0x4d
    jr nz,swr_send
    ld (hl),0x20
    inc hl
    call _netchesszx_asm_ld_de_ix6
    push de
    push hl
    call _spectrum_append_text
swr_send:
    ld hl,0
    add hl,sp
    call _netchesszx_session_send_text
    jp _netchesszx_asm_leave_ix
#endasm
}
#else
static uint8_t send_takeback_wire(uint16_t ply)
{
    char payload[24];
    char *p = spectrum_append_text(payload,
        netchesszx_session_view()->control_pending == CONTROL_PENDING_TAKEBACK_CANCEL
            ? NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX : msg_takeback_wire);

    p = spectrum_append_u16(p, ply);
    *p = '\0';
    return netchesszx_session_send_text(payload);
}

static uint8_t send_move_wire(uint16_t ply, const char *move)
{
    char payload[24];
    char *p = spectrum_append_text(payload, msg_move_prefix);

    p = spectrum_append_u16(p, ply);
    *p++ = ' ';
    (void)spectrum_append_text(p, move);
    return netchesszx_session_send_text(payload);
}
#endif

#if SESSION_RETRY_ASM
/* One scan in the order of retry_pending_outgoing() serves both: B = 1 sends
   the first pending item (a tail call, or the C argument frame), B = 0 only
   reports it (L = 1) and, for a TAKEBACK, requires our own snapshot. The
   query tests the pending move first, its common case, so its scan finds no
   move. The item handlers sit in retry_pending_outgoing(), the scan in
   local_retry_pending() (SDCC emits the two in source order); every jump
   between them is short. Nothing is called before an item is found.
   app.c pins the byte width of takeback_snapshot_local. */
typedef char session_retry_layout_check[
    offsetof(netchesszx_session_state_t, pending_local_ply) == 2u &&
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, resign_pending) == 9u &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, start_pending) == 13u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    offsetof(netchesszx_session_state_t, pending_local_move) == 16u &&
    sizeof(netchesszx_session_state.pending_local_ply) == 2u &&
    sizeof(netchesszx_session_state.takeback_pending_ply) == 2u &&
    sizeof(netchesszx_session_state.resign_pending) == 1u &&
    sizeof(netchesszx_session_state.restore_rx_mask) == 1u &&
    sizeof(netchesszx_session_state.start_pending) == 1u &&
    sizeof(netchesszx_session_state.control_pending) == 1u &&
    RESTORE_TX_PENDING == 0x80u && RESTORE_TX_AWAIT_ACK == 0x40u &&
    CONTROL_PENDING_RESET == 1u && CONTROL_PENDING_RESET_WAIT == 4u &&
    CONTROL_PENDING_RESET_CANCEL == 0x81u && CONTROL_PENDING_DRAW_SENT == 2u &&
    CONTROL_PENDING_DRAW_WAIT == 6u && CONTROL_PENDING_DRAW_CANCEL == 0x82u &&
    CONTROL_IS_RESET(1u) && CONTROL_IS_RESET(4u) && CONTROL_IS_RESET(0x81u) &&
    !CONTROL_IS_RESET(0u) && !CONTROL_IS_RESET(0x84u) &&
    CONTROL_IS_LOCAL_DRAW(2u) && CONTROL_IS_LOCAL_DRAW(6u) &&
    CONTROL_IS_LOCAL_DRAW(0x82u) && !CONTROL_IS_LOCAL_DRAW(3u) &&
    !CONTROL_IS_LOCAL_DRAW(0x83u) && !CONTROL_IS_LOCAL_DRAW(0x86u) ? 1 : -1];

/* Returns L: the result of the retry sent, or 1 with nothing pending. */
static uint8_t retry_pending_outgoing(void) __naked
{
#asm
    ld b,1
    jr rpo_scan
    ; Item handlers of the scan below. HL = pending_local_ply.
rpo_move:
    ld de,_netchesszx_session_state+16
    push de
    push hl
    call _send_move_wire
    pop af
    pop af
    ret
rpo_start:
    djnz rpo_one
    jp _netchesszx_session_send_start_game
rpo_chunks:
    djnz rpo_one
    jp _restore_send_chunks
rpo_rq:
    ld hl,_msg_restore_rq
    jr rpo_text
rpo_resign:
    ld hl,_NETCHESS_PROTO_ACK_RESIGN+4
    ; HL = the text to resend.
rpo_text:
    djnz rpo_one
    jp _netchesszx_session_send_text
rpo_takeback_local:
    ld a,(_takeback_snapshot_local)
    or a
    ld l,a
    ret z
rpo_one:
    ld l,1
    ret
#endasm
}

/* Returns L. */
static uint8_t local_retry_pending(void) __naked
{
#asm
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    jr nz,rpo_one
    ld b,a
rpo_scan:
    ld a,(_netchesszx_session_state+9)
    or a
    jr nz,rpo_resign
    ld hl,(_netchesszx_session_state+2)
    ld a,h
    or l
    jr nz,rpo_move
    ld a,(_netchesszx_session_state+13)
    or a
    jr nz,rpo_start
    ld a,(_netchesszx_session_state+14)
    or a
    jr z,rpo_restore
    ; Control 1 or 4 resends RESET, 2 or 6 DRAW, 0x81 and 0x82 their CANCEL.
    ld hl,_NETCHESS_PROTO_NACK_RESET+5
    dec a
    jr z,rpo_text
    cp 3
    jr z,rpo_text
    ld hl,_NETCHESS_PROTO_DRAW
    dec a
    jr z,rpo_text
    cp 4
    jr z,rpo_text
    ld hl,_NETCHESS_PROTO_CANCEL_RESET
    cp 0x7f
    jr z,rpo_text
    ld hl,_NETCHESS_PROTO_CANCEL_DRAW
    cp 0x80
    jr z,rpo_text
rpo_restore:
    ld a,(_netchesszx_session_state+10)
    add a,a
    jr c,rpo_rq
    jp m,rpo_chunks
    ld hl,(_netchesszx_session_state+4)
    ld a,h
    or l
    jr z,rpo_none
    djnz rpo_takeback_local
    push hl
    call _send_takeback_wire
    pop af
    ret
rpo_none:
    ld l,b
    ret
#endasm
}
#else
static uint8_t retry_pending_outgoing(void)
{
    if (netchesszx_session_view()->resign_pending) {
        return netchesszx_session_send_text(msg_resign_wire);
    }
    if (netchesszx_session_view()->pending_local_ply != 0u) {
        return send_move_wire(netchesszx_session_view()->pending_local_ply, netchesszx_session_view()->pending_local_move);
    }
    if (netchesszx_session_view()->start_pending) {
        return netchesszx_session_send_start_game();
    }
    if (CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
        return netchesszx_session_send_text(
            netchesszx_session_view()->control_pending == CONTROL_PENDING_RESET_CANCEL
                ? NETCHESS_PROTO_CANCEL_RESET : msg_reset_wire);
    }
    if (CONTROL_IS_LOCAL_DRAW(netchesszx_session_view()->control_pending)) {
        return netchesszx_session_send_text(
            netchesszx_session_view()->control_pending == CONTROL_PENDING_DRAW_CANCEL
                ? NETCHESS_PROTO_CANCEL_DRAW : msg_draw);
    }
    if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_PENDING) != 0u) {
        return netchesszx_session_send_text(msg_restore_rq);
    }
    if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_AWAIT_ACK) != 0u) {
        return restore_send_chunks();
    }
    /* Last on purpose: both callers reach this only with a reset/draw or a
       local_retry_pending() item, and every earlier item has returned, so a
       pending ply here is this side's own TAKEBACK, never the peer's request
       awaiting Y/N (SESSION_LOCAL_TAKEBACK_PENDING). */
    if (netchesszx_session_view()->takeback_pending_ply != 0u) {
        return send_takeback_wire(netchesszx_session_view()->takeback_pending_ply);
    }
    return 1u;
}

static uint8_t local_retry_pending(void)
{
    return (uint8_t)(netchesszx_session_view()->pending_local_ply != 0u || netchesszx_session_view()->start_pending ||
        netchesszx_session_view()->resign_pending || CONTROL_IS_RESET(netchesszx_session_view()->control_pending) ||
        CONTROL_IS_LOCAL_DRAW(netchesszx_session_view()->control_pending) ||
        SESSION_LOCAL_TAKEBACK_PENDING() ||
        (netchesszx_session_view()->restore_rx_mask &
         (RESTORE_TX_PENDING | RESTORE_TX_AWAIT_ACK)) != 0u);
}
#endif

/* The firmware runs restore_send_chunks() and restore_handle_event() as
   hand-written Z80. SESSION_RESTORE_ASM=0 builds their C: the host path and
   the reference of tests/tools/test_c2asm_session_restore_res.py. */
#ifndef SESSION_RESTORE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_RESTORE_ASM 1
#else
#define SESSION_RESTORE_ASM 0
#endif
#endif

#if SESSION_RESTORE_ASM
/* The frame is SESSION_APP_RESTORE_FRAME() (local_input) and the chunks are
   restore_b64_pending (app_workspace), both bound in session_ports.h. */
typedef char restore_send_chunks_check[
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    sizeof(netchesszx_session_state.restore_rx_mask) == 1u &&
    (RESTORE_TX_PENDING | RESTORE_TX_AWAIT_ACK) == 0xc0u &&
    RESTORE_TX_AWAIT_ACK == 0x40u &&
    NETCHESSZX_SAVE_WIRE_CHUNK_SIZE == 30u &&
    NETCHESSZX_SAVE_RESTORE_FRAME_MAX == 35u &&
    NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE > NETCHESSZX_SAVE_RESTORE_FRAME_MAX &&
    offsetof(app_workspace_t, restore_b64) == 0u &&
    sizeof(((app_workspace_t *)0)->restore_b64) >= 2u * NETCHESSZX_SAVE_WIRE_CHUNK_SIZE &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESET_WAIT, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x020du ? 1 : -1];

/* Returns L. Chunk n is "RS0n ", 30 cache bytes and a NUL. */
static uint8_t restore_send_chunks(void) __naked
{
#asm
    ld a,(_netchesszx_session_state+10)
    and 0xc0
    ld l,a
    ret z
    ld hl,_app_workspace
    ld a,0x30
    call restore_tx_chunk
    jr z,restore_tx_failed
    ld hl,_app_workspace+30
    ld a,0x31
    call restore_tx_chunk
    scf
    jr z,restore_tx_failed
    ld a,0x40
    ld (_netchesszx_session_state+10),a
    ld hl,0x020d
    call _spectrum_gui_notify_msg
    ld l,1
    ret
restore_tx_failed:
    ld a,0                  ; keeps carry: set when the second chunk failed
    ld (_netchesszx_session_state+10),a
    call c,_session_mqtt_failure_cleanup
    ld l,0
    ret
; HL = cache chunk, A = chunk digit. Builds the frame, sends it; Z if not sent.
restore_tx_chunk:
    ld de,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    ex de,hl
    ld (hl),0x52
    inc hl
    ld (hl),0x53
    inc hl
    ld (hl),0x30
    inc hl
    ld (hl),a
    inc hl
    ld (hl),0x20
    inc hl
    ex de,hl
    ld bc,30
    ldir
    xor a
    ld (de),a
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    call _netchesszx_session_send_text
    ld a,l
    or a
    ret
#endasm
}
#else
static uint8_t restore_send_chunks(void)
{
    uint8_t chunk;

    if ((netchesszx_session_view()->restore_rx_mask &
         (RESTORE_TX_PENDING | RESTORE_TX_AWAIT_ACK)) == 0u) {
        return 0u;
    }
    for (chunk = 0u; chunk < 2u; ++chunk) {
        SESSION_APP_RESTORE_PREPARE_FRAME(chunk);
        if (!netchesszx_session_send_text(SESSION_APP_RESTORE_FRAME())) {
            netchesszx_session_set_restore_rx_mask(0u);
            if (chunk != 0u) {
                session_mqtt_failure_cleanup();
            }
            return 0u;
        }
    }
    netchesszx_session_set_restore_rx_mask(RESTORE_TX_AWAIT_ACK);
    SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_RESET_WAIT);
    return 1u;
}
#endif

static uint8_t restore_cancel_pending_request(void)
{
    if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_PENDING) == 0u) {
        SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_RESET_WAIT);
        SESSION_APP_SUPPRESS_KEY();
        return 1u;
    }
    if (!netchesszx_session_send_text(msg_restore_rn)) {
        return 0u;
    }
    netchesszx_session_set_restore_rx_mask(0u);
    SESSION_APP_NOTICE_LOAD_CANCELLED();
    SESSION_APP_SUPPRESS_KEY();
    return 1u;
}

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#include <stddef.h>
typedef char session_deadline_layout_check[
    offsetof(netchesszx_session_state_t, takeback_pending_ply) == 4u &&
    offsetof(netchesszx_session_state_t, last_accepted_takeback_ply) == 6u &&
    offsetof(netchesszx_session_state_t, last_control_accept) == 8u &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    offsetof(netchesszx_session_schedule_t, control_cancel_wait) == 4u &&
    offsetof(netchesszx_session_schedule_t, decision_kind) == 6u &&
    CONTROL_PENDING_RESET == 1u && CONTROL_PENDING_RESET_WAIT == 4u &&
    CONTROL_PENDING_DRAW_SENT == 2u && CONTROL_PENDING_DRAW_WAIT == 6u &&
    CONTROL_PENDING_DRAW_INCOMING == 3u && CONFIRM_RESET_ACCEPT == 3u &&
    CONTROL_PENDING_RESET_CANCEL == 0x81u && CONTROL_PENDING_DRAW_CANCEL == 0x82u &&
    CONTROL_PENDING_TAKEBACK_CANCEL == 0x83u &&
    CONFIRM_TAKEBACK_ACCEPT == 8u && CONFIRM_RESTORE_ACCEPT == 9u &&
    RESTORE_RX_RECEIVE == 0x10u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_DECLINED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0123u &&
    NETCHESS_PROTO_DECISION_SECONDS == 60u ? 1 : -1];

static uint8_t session_decision_kind(void) __naked
{
#asm
    ld a,(_netchesszx_session_state+14)
    bit 7,a
    jr nz,session_kind_none
    cp 4
    ld l,1
    ret z
    and 0xfb
    dec a
    cp 2
    jr nc,session_kind_other
    inc a
    ld l,a
    ret
session_kind_other:
    ld a,(_takeback_snapshot_local)
    or a
    jr z,session_kind_restore
    ld hl,(_netchesszx_session_state+4)
    ld a,h
    or l
    jr z,session_kind_restore
    ld l,3
    ret
session_kind_restore:
    ld a,(_netchesszx_session_state+10)
    bit 7,a
    jr z,session_kind_restore_rx
    ld l,4
    ret
session_kind_restore_rx:
    bit 4,a
    jr z,session_kind_confirmation
    ld l,9
    ret
session_kind_confirmation:
    ld a,(_confirm_action)
    sub 8
    cp 2
    jr nc,session_kind_remote_control
    add a,7
    ld l,a
    ret
session_kind_remote_control:
    cp 251
    jr nz,session_kind_none
    ld a,(_netchesszx_session_state+14)
    cp 3
    ld l,5
    ret nz
    ld l,6
    ret
session_kind_none:
    ld l,0
    ret
#endasm
}
#else
static uint8_t session_decision_kind(void)
{
    uint8_t pending = netchesszx_session_view()->control_pending;

    if (CONTROL_IS_CANCEL(pending)) { return 0u; }
    if (pending == CONTROL_PENDING_RESET || pending == CONTROL_PENDING_RESET_WAIT) { return 1u; }
    if (pending == CONTROL_PENDING_DRAW_SENT || pending == CONTROL_PENDING_DRAW_WAIT) { return 2u; }
    if (SESSION_LOCAL_TAKEBACK_PENDING()) { return 3u; }
    if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_PENDING) != 0u) { return 4u; }
    if ((netchesszx_session_view()->restore_rx_mask & RESTORE_RX_RECEIVE) != 0u) { return 9u; }
    if (SESSION_APP_CONFIRMATION() == CONFIRM_TAKEBACK_ACCEPT) { return 7u; }
    if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) { return 8u; }
    if (SESSION_APP_CONFIRMATION() == CONFIRM_RESET_ACCEPT) {
        return pending == CONTROL_PENDING_DRAW_INCOMING ? 6u : 5u;
    }
    return 0u;
}

#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_SPECTRANEXT) && NETCHESSZX_SESSION_FRAME_HZ == 60
#define SESSION_ASM_DEFAULT_FRAMES 3600
#define SESSION_ASM_DEFAULT_REPLY 75
#else
#define SESSION_ASM_DEFAULT_FRAMES 3000
#define SESSION_ASM_DEFAULT_REPLY 63
#endif

#ifdef NETCHESSZX_NEXT
#define SESSION_ASM_NEXT 1
#else
#define SESSION_ASM_NEXT 0
#endif
#ifdef NETCHESSZX_SPECTRANEXT
#define SESSION_ASM_SPECTRANEXT 1
/* SpectraNext's DIRECT reply period; DEFAULT_REPLY is its MQTT one. */
#define SESSION_ASM_DIRECT_REPLY 125
typedef char session_asm_reply_check[
    NETCHESSZX_SESSION_DIRECT_REPLY_POLLS == SESSION_ASM_DIRECT_REPLY &&
    NETCHESSZX_SESSION_MQTT_REPLY_POLLS == SESSION_ASM_DEFAULT_REPLY ? 1 : -1];
#else
#define SESSION_ASM_SPECTRANEXT 0
#endif
#ifdef NETCHESSZX_RECOVERY
#define SESSION_ASM_RECOVERY 1
#else
#define SESSION_ASM_RECOVERY 0
#endif
/* netchesszx_peer_name (lowram_map.h), checked where the ASM uses it. */
#ifdef NETCHESSZX_NEXT_BANKING
#define SESSION_ASM_PEER_NAME 0x3f3b
#else
#define SESSION_ASM_PEER_NAME 0x65ea
#endif

/* HL is the seven-byte stack scheduler; return the expired kind in L. */
static uint8_t session_deadline_step(netchesszx_session_schedule_t *schedule) __z88dk_fastcall __naked
{
    (void)schedule;
#asm
    push hl
    call _session_decision_kind
    ld b,l
    pop hl
    ld de,6
    add hl,de
    ld a,b
    or a
    jr z,session_deadline_none
    ld a,(hl)
    cp b
    jr z,session_deadline_same
    ld (hl),b
    push hl
    ld de,(0x5c78)
    ld hl,SESSION_ASM_DEFAULT_FRAMES
    ld c,SESSION_ASM_DEFAULT_REPLY
IF SESSION_ASM_NEXT
    ld a,(_net_uart_direct_idle_ticks)
    cp 90
    jr nz,session_deadline_rate_ready
    ld hl,3600
    ld c,75
ENDIF
IF SESSION_ASM_SPECTRANEXT
    ld a,(_netchesszx_transport)
    or a
    jr nz,session_deadline_rate_ready
    ld c,SESSION_ASM_DIRECT_REPLY
ENDIF
session_deadline_rate_ready:
    add hl,de
    ex de,hl
    pop hl
    dec hl
    ld (hl),d
    dec hl
    ld (hl),e
    dec hl
    xor a
    ld (hl),a
    dec hl
    ld (hl),c
    ld l,a
    ret
session_deadline_same:
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
    ld hl,(0x5c78)
    or a
    sbc hl,de
    add hl,hl
    ld l,0
    ret c
    ld l,b
    ret
session_deadline_none:
    xor a
    ld (hl),a
    ld l,a
    ret
#endasm
}
#else
static uint8_t session_deadline_step(netchesszx_session_schedule_t *schedule,
                                    uint8_t pending_period, uint16_t decision_period)
{
    uint8_t kind = session_decision_kind();
    uint16_t now;

    if (kind == 0u) {
        netchesszx_session_schedule_set_decision_kind(schedule, 0u);
        return 0u;
    }
    now = SESSION_APP_FRAME_COUNT();
    if (kind != netchesszx_session_schedule_view(schedule)->decision_kind) {
        netchesszx_session_schedule_set_decision_kind(schedule, kind);
        netchesszx_session_schedule_set_control_cancel_wait(schedule, (uint16_t)(now + decision_period));
        SESSION_RETRY_RESET(schedule, pending_period);
        return 0u;
    }
    return SESSION_DEADLINE_REACHED(now, netchesszx_session_schedule_view(schedule)->control_cancel_wait)
        ? kind : 0u;
}

#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define SESSION_DEADLINE_STEP(schedule, pending, decision) session_deadline_step(schedule)
#else
#define SESSION_DEADLINE_STEP(schedule, pending, decision) session_deadline_step(schedule, pending, decision)
#endif

#define SESSION_PENDING_STEP(schedule, pending_period, decision_period, ok) do { \
    uint8_t session_kind = SESSION_DEADLINE_STEP(schedule, pending_period, decision_period); \
    (ok) = 1u; \
    if (session_kind != 0u) { \
        if (!session_expire_decision(session_kind)) { (ok) = 0u; break; } \
        netchesszx_session_schedule_set_decision_kind(schedule, 0u); \
        SESSION_RETRY_RESET((schedule), (pending_period)); \
    } \
} while (0)

/* session_idle_step(), session_move_event(), session_accept_confirm() and
   session_reject_confirm() are the session halves of game_message_loop()
   and process_local_key(). They were statement macros expanded in place;
   as functions they are hand-written Z80 on the SDCC targets
   (SESSION_LOOP_ASM, SESSION_CONFIRM_ASM). Their C is the host-test path
   and the reference that tests/tools/test_c2asm_session_loop_res.py and
   test_c2asm_session_confirm_res.py compare the ASM with. */
#ifndef SESSION_LOOP_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_LOOP_ASM 1
#else
#define SESSION_LOOP_ASM 0
#endif
#endif

/* An idle poll: replay decay, the pending-reply retry clock and the
   presence re-announce. Returns 0 once the link is gone. */
static uint8_t session_presence_reannounce(netchesszx_session_schedule_t *schedule);
uint8_t netchesszx_asm_mqtt_strlen8(const char *text) __z88dk_fastcall;

#if SESSION_LOOP_ASM
#include "spectrum/session/loop_asm.inc"
#else
static uint8_t session_idle_step(netchesszx_session_schedule_t *schedule,
                                 uint8_t pending_period)
{
    SESSION_REPLAY_DECAY();
    if (local_retry_pending()) {
        if (netchesszx_session_schedule_view(schedule)->pending_retry_wait != 0u) {
            netchesszx_session_schedule_tick_pending_retry_wait(schedule);
        }
        if (netchesszx_session_schedule_view(schedule)->pending_retry_wait == 0u) {
            if (netchesszx_session_schedule_view(schedule)->control_retry_count >= CONTROL_REPLY_RETRIES) {
                if (netchesszx_session_schedule_view(schedule)->decision_kind == 0u) {
                    session_mqtt_failure_cleanup();
                    SESSION_APP_DISCONNECT();
                    return 0u;
                } else if (netchesszx_session_schedule_view(schedule)->decision_kind == 1u) {
                    netchesszx_session_set_control_pending(CONTROL_PENDING_RESET_WAIT);
                } else if (netchesszx_session_schedule_view(schedule)->decision_kind == 2u) {
                    netchesszx_session_set_control_pending(CONTROL_PENDING_DRAW_WAIT);
                }
            } else {
                if (!tcp_required(retry_pending_outgoing())) {
                    return 0u;
                }
                if (!CONTROL_IS_CANCEL(netchesszx_session_view()->control_pending) ||
                    netchesszx_session_view()->pending_local_ply != 0u) {
                    netchesszx_session_schedule_inc_control_retry_count(schedule);
                }
            }
            netchesszx_session_schedule_set_pending_retry_wait(schedule, pending_period);
        }
    } else {
        SESSION_RETRY_RESET(schedule, pending_period);
    }
    return session_presence_reannounce(schedule);
}

/* A MOVE event: SESSION_DISPATCH_UNHANDLED for any other event or an
   unparsable MOVE, else HANDLED, or EXIT once the link is gone. */
static uint8_t session_move_event(netchesszx_session_event_t event,
                                  char *payload,
                                  netchesszx_session_ping_t *ping)
{
    char ply[6];
    char move[GAME_MOVE_TEXT_LEN + 1u];
    char notation[8];
    uint16_t incoming_ply;
    uint8_t applied;
    SESSION_APP_REMOTE_MOVE_WORKSPACE();

    if (event != NETCHESSZX_SESSION_EVENT_MOVE ||
        !netchess_proto_parse_move(payload, ply, sizeof(ply), move,
                                   sizeof(move), notation, sizeof(notation))) {
        return SESSION_DISPATCH_UNHANDLED;
    }
    incoming_ply = parse_u16(ply);
    netchesszx_session_ping_rx_data(ping);
    if (incoming_ply == 0u) {
        SESSION_APP_REJECT_MOVE();
        goto nack_move;
    }
    if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_AWAIT_ACK) != 0u ||
        CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
        goto busy;
    }
    if (incoming_ply <= netchesszx_session_view()->game_ply) {
        memcpy(payload + 1u, NETCHESS_PROTO_NACK_PREFIX + 1u, 4u);
        payload[6u + netchesszx_asm_mqtt_strlen8(ply) +
                netchesszx_asm_mqtt_strlen8(move)] = '\0';
        return session_tcp_reply(payload + 1u) ? SESSION_DISPATCH_HANDLED
                                               : SESSION_DISPATCH_EXIT;
    }
    if ((netchesszx_session_view()->restore_rx_mask &
         (RESTORE_TX_PENDING | RESTORE_RX_RECEIVE)) != 0u) {
        goto busy;
    }
    if (!CONTROL_IS_CANCEL(netchesszx_session_view()->control_pending) &&
        (netchesszx_session_view()->control_pending ||
         netchesszx_session_view()->takeback_pending_ply != 0u)) {
        goto busy;
    }
    if (SESSION_APP_CONFIRMATION() != CONFIRM_NONE) {
        goto busy_quiet;
    }
    if (netchesszx_session_view()->game_over) {
        applied = netchesszx_session_send_nack_move(ply);
        goto sent;
    }
    if (!netchesszx_session_view()->game_status_active) {
        SESSION_APP_GAME_NOT_STARTED();
        goto nack_move;
    }
    if (netchesszx_session_view()->pending_local_ply != 0u) {
        if (incoming_ply == netchesszx_session_view()->pending_local_ply &&
            spectrum_streq(move, netchesszx_session_view()->pending_local_move)) {
            goto busy;
        }
        if (incoming_ply ==
            (uint16_t)(netchesszx_session_view()->pending_local_ply + 1u)) {
            SESSION_APP_APPLY_PENDING_MOVE(0);
        }
        if (netchesszx_session_view()->pending_local_ply != 0u) {
            SESSION_APP_WAIT_FOR_ACK();
            goto nack_move;
        }
    }
    if (SESSION_APP_HAS_LOCAL_TURN()) {
        SESSION_APP_OPPONENT_TURN();
        goto nack_move;
    }
    if (incoming_ply != (uint16_t)(netchesszx_session_view()->game_ply + 1u)) {
        SESSION_APP_REJECT_MOVE();
        memcpy(payload, "NACK", 4u);
        memcpy(payload + 6u + netchesszx_asm_mqtt_strlen8(ply), "SYNC", 5u);
        return session_tcp_reply(payload) ? SESSION_DISPATCH_HANDLED
                                          : SESSION_DISPATCH_EXIT;
    }
    if (!SESSION_APP_MOVE_IS_LEGAL(move)) {
        SESSION_APP_REJECT_MOVE();
        goto nack_move;
    }
    SESSION_APP_APPLY_REMOTE_MOVE(incoming_ply, move, notation, applied);
    if (applied) {
        /* ACK once the board holds the move. A failed send still finishes
           (log, journal, checkpoint) before the link drops. */
        applied = netchesszx_session_send_ack_move(ply);
        SESSION_APP_FINISH_REMOTE_MOVE(ply, move);
        goto sent;
    }
nack_move:
    applied = netchesszx_session_send_nack_move(ply);
sent:
    return tcp_required(applied) ? SESSION_DISPATCH_HANDLED
                                 : SESSION_DISPATCH_EXIT;
busy:
    SESSION_APP_WAIT_FOR_ACK();
busy_quiet:
    return SESSION_APP_SEND_BUSY_MOVE_REPLY(ply, 0u) ? SESSION_DISPATCH_HANDLED
                                                     : SESSION_DISPATCH_EXIT;
}
#endif

/* The session tests drive the handlers through their former statement
   forms; the scratch ply/move/notation now live in the handler frame. */
#define SESSION_IDLE_STEP(schedule, pending_period, ok) \
    ((ok) = session_idle_step((schedule), (pending_period)))
#define SESSION_MOVE_EVENT(event, payload, ply, move, notation, ping, result) \
    ((void)(ply), (void)(move), (void)(notation), \
     (result) = session_move_event((event), (payload), (ping)))

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
static uint8_t session_cancel_remote_control(uint8_t reset) __z88dk_fastcall __naked
{
    (void)reset;
#asm
    ld c,l
    ld a,(_netchesszx_session_state+14)
    ld b,a
    ld a,l
    or a
    jr z,session_cancel_ctrl_draw
    ld a,b
    or a
    jr nz,session_cancel_ctrl_unmatched
    ld a,(_confirm_action)
    cp 3
    jr nz,session_cancel_ctrl_unmatched
    jr session_cancel_ctrl_matched
session_cancel_ctrl_draw:
    ld a,b
    cp 3
    jr nz,session_cancel_ctrl_unmatched
session_cancel_ctrl_matched:
    set 1,c
    xor a
    ld (_confirm_action),a
    ld (_netchesszx_session_state+14),a
    jr session_cancel_ctrl_reply
session_cancel_ctrl_unmatched:
    ld a,2
    sub c
    ld b,a
    ld a,(_netchesszx_session_state+8)
    cp b
    jr nz,session_cancel_ctrl_reply
    set 2,c
session_cancel_ctrl_reply:
    ld a,c
    push af
    bit 0,c
    jr z,session_cancel_ctrl_draw_reply
    ld hl,_NETCHESS_PROTO_NACK_RESET
    bit 2,c
    jr z,session_cancel_ctrl_reset_reply
    inc hl
session_cancel_ctrl_reset_reply:
    call _session_tcp_reply
    jr session_cancel_ctrl_sent
session_cancel_ctrl_draw_reply:
    ld a,c
    and 4
    rrca
    rrca
    ld l,a
    call _send_draw_reply
session_cancel_ctrl_sent:
    ld a,l
    or a
    pop bc
    jr z,session_cancel_ctrl_exit
    bit 1,b
    jr z,session_cancel_ctrl_handled
    bit 0,b
    jr z,session_cancel_ctrl_notice
    ld a,(_netchesszx_session_state+12)
    or a
    jr z,session_cancel_ctrl_notice
    call _session_game_over_idle
    jr session_cancel_ctrl_handled
session_cancel_ctrl_notice:
    ld a,b
    and 1
    xor 3
    dec a
    ld l,a
    call _notify_control_timeout
session_cancel_ctrl_handled:
    ld l,1
    ret
session_cancel_ctrl_exit:
    ld l,2
    ret
#endasm
}
#else
static uint8_t session_cancel_remote_control(uint8_t reset) __z88dk_fastcall
{
    uint8_t matched = reset
                          ? (uint8_t)(SESSION_APP_CONFIRMATION() == CONFIRM_RESET_ACCEPT &&
                                      netchesszx_session_view()->control_pending == 0u)
                          : (uint8_t)(netchesszx_session_view()->control_pending ==
                                      CONTROL_PENDING_DRAW_INCOMING);

    if (!matched && netchesszx_session_view()->last_control_accept ==
        (reset ? CONTROL_ACCEPT_RESET : CONTROL_ACCEPT_DRAW)) {
        if (!(reset ? session_tcp_reply(msg_ack_reset) : send_draw_reply(1u))) {
            goto dispatch_exit;
        }
        goto dispatch_handled;
    }
    if (matched) {
        SESSION_APP_CLEAR_CONFIRMATION();
        netchesszx_session_set_control_pending(0u);
    }
    if (!(reset ? session_tcp_reply(msg_nack_reset)
                : send_draw_reply(0u))) {
        goto dispatch_exit;
    }
    if (matched) {
        if (reset && netchesszx_session_view()->game_over) {
            /* OVER: the request expired on the peer; back to waiting
               (guest) or to this player's own offer (host). */
            SESSION_GAME_OVER_IDLE();
        } else {
            SESSION_APP_NOTICE_CONTROL_TIMEOUT(reset ? 1u : 2u);
        }
    }
    goto dispatch_handled;
dispatch_handled:
    return SESSION_DISPATCH_HANDLED;
dispatch_exit:
    return SESSION_DISPATCH_EXIT;
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
static uint8_t session_cancel_remote_takeback(uint16_t ply) __z88dk_fastcall __naked
{
    (void)ply;
#asm
    ld a,h
    or l
    jr z,session_cancel_tk_handled
    push hl
    ld de,(_netchesszx_session_state+6)
    or a
    sbc hl,de
    ld b,0
    jr nz,session_cancel_tk_accepted
    inc b
session_cancel_tk_accepted:
    pop hl
    ld c,0
    ld a,(_confirm_action)
    cp 8
    jr nz,session_cancel_tk_reply
    push hl
    ld de,(_netchesszx_session_state+4)
    or a
    sbc hl,de
    pop hl
    jr nz,session_cancel_tk_reply
    inc c
    xor a
    ld (_confirm_action),a
    ld (_netchesszx_session_state+4),a
    ld (_netchesszx_session_state+5),a
session_cancel_tk_reply:
    ld a,c
    rlca
    or b
    push af
    push hl
    ld a,b
    push af
    inc sp
    call _session_tcp_move_reply
    ld a,l
    or a
    pop bc
    jr z,session_cancel_tk_exit
    bit 1,b
    jr z,session_cancel_tk_handled
    ld l,3
    call _notify_control_timeout
session_cancel_tk_handled:
    ld l,1
    ret
session_cancel_tk_exit:
    ld l,2
    ret
#endasm
}
#else
static uint8_t session_cancel_remote_takeback(uint16_t ply) __z88dk_fastcall
{
    uint8_t accepted;
    uint8_t matched;

    if (ply == 0u) {
        goto dispatch_handled;
    }
    accepted = (uint8_t)(ply == netchesszx_session_view()->last_accepted_takeback_ply);
    matched = (uint8_t)(SESSION_APP_CONFIRMATION() == CONFIRM_TAKEBACK_ACCEPT &&
        ply == netchesszx_session_view()->takeback_pending_ply);
    if (matched) {
        SESSION_APP_CLEAR_CONFIRMATION();
        netchesszx_session_set_takeback_pending_ply(0u);
    }
    if (!session_tcp_move_reply(accepted, ply)) {
        goto dispatch_exit;
    }
    if (matched) {
        SESSION_APP_NOTICE_CONTROL_TIMEOUT(3u);
    }
    goto dispatch_handled;
dispatch_handled:
    return SESSION_DISPATCH_HANDLED;
dispatch_exit:
    return SESSION_DISPATCH_EXIT;
}

#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
static uint8_t session_expire_decision(uint8_t kind) __z88dk_fastcall __naked
{
    (void)kind;
#asm
    ld a,l
    cp 5
    jr nc,session_expire_remote
    cp 4
    jr z,session_expire_local_load
    or 0x80
    ld (_netchesszx_session_state+14),a
    push af
    call _retry_pending_outgoing
    call _tcp_required
    ld a,l
    or a
    pop bc
    jr z,session_expire_failed
    ld l,b
    call _notify_control_timeout
    jr session_expire_ok
session_expire_local_load:
    ld hl,_msg_restore_rn
    call _session_tcp_send
    ld a,l
    or a
    ret z
    xor a
    ld (_netchesszx_session_state+10),a
    ld hl,_msg_load_cancelled
    call _notify_info
    jr session_expire_ok
session_expire_remote:
    cp 7
    jr nz,session_expire_not_tk
    ld hl,(_netchesszx_session_state+4)
    call _session_cancel_remote_takeback
    jr session_expire_result
session_expire_not_tk:
    cp 8
    jr nc,session_expire_load
    push af
    ld l,0
    cp 5
    jr nz,session_expire_control
    inc l
session_expire_control:
    call _session_cancel_remote_control
    ld a,l
    cp 2
    pop bc
    jr z,session_expire_failed
    ld a,b
    cp 6
    jr nz,session_expire_ok
    ld a,3
    ld (_netchesszx_session_state+8),a
    jr session_expire_ok
session_expire_load:
    push af
    ld hl,_msg_restore_rn
    call _session_tcp_send
    ld a,l
    or a
    pop bc
    ret z
    ld a,b
    cp 8
    jr nz,session_expire_load_mask
    xor a
    ld (_confirm_action),a
session_expire_load_mask:
    xor a
    ld (_netchesszx_session_state+10),a
    ld hl,0x0123
    call _spectrum_gui_notify_msg
session_expire_ok:
    ld l,1
    ret
session_expire_result:
    ld a,2
    sub l
    ld l,a
    ret
session_expire_failed:
    ld l,0
    ret
#endasm
}
#else
static uint8_t session_expire_decision(uint8_t kind) __z88dk_fastcall
{
    if (kind < 4u) {
        netchesszx_session_set_control_pending((uint8_t)(kind | 0x80u));
        if (!tcp_required(retry_pending_outgoing())) { return 0u; }
        SESSION_APP_NOTICE_CONTROL_TIMEOUT((uint8_t)(kind | 0x80u));
        return 1u;
    }
    if (kind == 4u) {
        if (!session_tcp_send(msg_restore_rn)) { return 0u; }
        netchesszx_session_set_restore_rx_mask(0u);
        SESSION_APP_NOTICE_LOAD_CANCELLED();
        return 1u;
    }
    if (kind == 7u) {
        return (uint8_t)(session_cancel_remote_takeback(
            netchesszx_session_view()->takeback_pending_ply) != SESSION_DISPATCH_EXIT);
    }
    if (kind >= 8u) {
        if (!session_tcp_send(msg_restore_rn)) { return 0u; }
        if (kind == 8u) {
            SESSION_APP_CLEAR_CONFIRMATION();
        }
        netchesszx_session_set_restore_rx_mask(0u);
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_LOAD_DECLINED);
        return 1u;
    }
    if (session_cancel_remote_control((uint8_t)(kind == 5u)) == SESSION_DISPATCH_EXIT) {
        return 0u;
    }
    if (kind == 6u) { netchesszx_session_set_last_control_accept(CONTROL_REJECT_DRAW); }
    return 1u;
}
#endif

static void session_send_mach(void)
{
#ifndef NETCHESSZX_HOST_SESSION_TEST
    /* Advisory identity never changes session control flow. */
    (void)netchesszx_session_send_text(LOCAL_MACH_TEXT);
    if (netchesszx_player_name[0] != '\0') {
        (void)netchesszx_session_send_text(netchesszx_player_name_line);
    }
#endif
}

/* session_presence_handle_event() is hand-written Z80 on the SDCC targets.
   Its C is the host-test path and the reference that
   tests/tools/test_c2asm_session_presence_res.py compares the ASM with
   (SESSION_PRESENCE_ASM=0). Only that dispatcher uses the two helpers
   below, so the ASM carries them inline. */
#ifndef SESSION_PRESENCE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    defined(NETCHESSZX_FIXED_LOW_RAM)
#define SESSION_PRESENCE_ASM 1
#else
#define SESSION_PRESENCE_ASM 0
#endif
#endif

#if !SESSION_PRESENCE_ASM
static uint8_t session_has_live_peer(void)
{
    return (uint8_t)(netchesszx_session_view()->game_status_active || netchesszx_session_view()->start_pending ||
                     netchesszx_session_peer_view());
}

static uint8_t session_show_ready(uint8_t wait_msg)
{
    session_send_mach();
    SESSION_APP_SHOW_READY(wait_msg);
    return SESSION_DISPATCH_HANDLED;
}
#endif

/* The firmware runs session_presence_reannounce() as hand-written Z80:
   it closes every idle poll. SESSION_REANNOUNCE_ASM=0 builds its C, the host
   path and the reference of tests/tools/test_c2asm_session_reannounce_res.py. */
#ifndef SESSION_REANNOUNCE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_REANNOUNCE_ASM 1
#else
#define SESSION_REANNOUNCE_ASM 0
#endif
#endif

#if SESSION_REANNOUNCE_ASM
#ifdef NETCHESSZX_SPECTRANEXT
#define SESSION_ASM_HELLO_POLLS 150
#elif NETCHESSZX_SESSION_FRAME_HZ == 60
#define SESSION_ASM_HELLO_POLLS 90
#else
#define SESSION_ASM_HELLO_POLLS 75
#endif
typedef char session_reannounce_layout_check[
    offsetof(netchesszx_session_schedule_t, mqtt_setup_reannounce_wait) == 0u &&
    offsetof(netchesszx_session_schedule_t, direct_hello_reannounce_wait) == 1u &&
    sizeof(((netchesszx_session_schedule_t *)0)->mqtt_setup_reannounce_wait) == 1u &&
    sizeof(((netchesszx_session_schedule_t *)0)->direct_hello_reannounce_wait) == 1u &&
    offsetof(netchesszx_session_state_t, game_status_active) == 11u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    sizeof(netchesszx_session_state.game_status_active) == 1u &&
    sizeof(netchesszx_session_state.game_over) == 1u &&
    sizeof(netchesszx_session_peer_ready_state) == 1u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u && NETCHESSZX_TRANSPORT_MQTT == 1u &&
    NETCHESSZX_SESSION_MQTT_SETUP_RETAINED == 1u &&
#ifndef NETCHESSZX_NEXT
    DIRECT_HELLO_REANNOUNCE_POLLS == SESSION_ASM_HELLO_POLLS &&
#endif
    MQTT_SETUP_REANNOUNCE_TICKS == 200u ? 1 : -1];

/* Stack: schedule (word); returns L. */
static uint8_t session_presence_reannounce(netchesszx_session_schedule_t *schedule) __naked
{
    (void)schedule;
#asm
    pop bc
    pop de                  ; DE = schedule: MQTT wait, then DIRECT wait
    push de
    push bc
    ld hl,_netchesszx_session_state+11
    ld a,(hl)
    inc hl
    or (hl)
    ld c,a                  ; C = 0 before a game: not active, not over
    ld a,(_netchesszx_session_role)
    sub 1
    sbc a,a
    neg
    ld b,a                  ; B = 1 on the host
    ld a,(_netchesszx_transport)
    dec a
    or c
    jr nz,session_rn_mqtt_rest
    ld a,(_netchesszx_session_peer_ready_state)
    cp b
    jr z,session_rn_mqtt_rest
    ld a,(de)               ; MQTT seat still open: SETUP every 200 polls
    or a
    jr z,session_rn_mqtt_due
    dec a
    ld (de),a
    jr nz,session_rn_direct
session_rn_mqtt_due:
    push de
    ld l,b                  ; SETUP from the host is retained
    call _spectrum_net_mqtt_publish_setup
    pop de
    ld a,l
    or a
    jr z,session_rn_lost
    ld a,200
    jr session_rn_mqtt_set
session_rn_mqtt_rest:
    ld a,b                  ; a guest before the game keeps the full wait
    or c
    ld a,200
    jr z,session_rn_mqtt_set
    xor a
session_rn_mqtt_set:
    ld (de),a
session_rn_direct:
    inc de
    ld a,(_netchesszx_transport)
    dec a
    jr z,session_rn_direct_rest
    ld a,(_netchesszx_session_state+11)
    ld hl,_netchesszx_session_peer_ready_state
    or (hl)
    jr nz,session_rn_direct_rest
    ld a,(de)               ; DIRECT without a peer: HELLO every 3 seconds
    or a
    jr z,session_rn_direct_due
    dec a
    ld (de),a
    jr nz,session_rn_done
session_rn_direct_due:
    push de
    call _netchesszx_session_direct_send_hello
    pop de
    ld a,l
    or a
    jr z,session_rn_lost
IF SESSION_ASM_NEXT
    ld a,(_net_uart_direct_idle_ticks)
ELSE
    ld a,SESSION_ASM_HELLO_POLLS
ENDIF
    jr session_rn_direct_set
session_rn_direct_rest:
    xor a
session_rn_direct_set:
    ld (de),a
session_rn_done:
    ld l,1
    ret
session_rn_lost:
    call _handle_opponent_disconnected
    ld l,0
    ret
#endasm
}
#else
static uint8_t session_presence_reannounce(netchesszx_session_schedule_t *schedule)
{
    uint8_t mqtt_is_host = netchesszx_session_is_host();

    if (netchesszx_transport_is_mqtt() &&
        !netchesszx_session_view()->game_status_active &&
        !netchesszx_session_view()->game_over &&
        mqtt_is_host != netchesszx_session_peer_view()) {
        if (netchesszx_session_schedule_view(schedule)->mqtt_setup_reannounce_wait != 0u) {
            netchesszx_session_schedule_tick_mqtt_setup_reannounce_wait(schedule);
        }
        if (netchesszx_session_schedule_view(schedule)->mqtt_setup_reannounce_wait == 0u) {
            if (!netchesszx_session_mqtt_publish_setup(
                    mqtt_is_host ? NETCHESSZX_SESSION_MQTT_SETUP_RETAINED : 0u)) {
                SESSION_APP_DISCONNECT();
                return 0u;
            }
            netchesszx_session_schedule_set_mqtt_setup_reannounce_wait(schedule, MQTT_SETUP_REANNOUNCE_TICKS);
        }
    } else {
        netchesszx_session_schedule_set_mqtt_setup_reannounce_wait(schedule, (uint8_t)(!mqtt_is_host &&
                                     !netchesszx_session_view()->game_status_active &&
                                     !netchesszx_session_view()->game_over)
            ? MQTT_SETUP_REANNOUNCE_TICKS : 0u);
    }

    if (!netchesszx_transport_is_mqtt() &&
        !netchesszx_session_view()->game_status_active &&
        !netchesszx_session_peer_view()) {
        if (netchesszx_session_schedule_view(schedule)->direct_hello_reannounce_wait != 0u) {
            netchesszx_session_schedule_tick_direct_hello_reannounce_wait(schedule);
        }
        if (netchesszx_session_schedule_view(schedule)->direct_hello_reannounce_wait == 0u) {
            if (!netchesszx_session_direct_send_hello()) {
                SESSION_APP_DISCONNECT();
                return 0u;
            }
            netchesszx_session_schedule_set_direct_hello_reannounce_wait(schedule, DIRECT_HELLO_REANNOUNCE_POLLS);
        }
    } else {
        netchesszx_session_schedule_set_direct_hello_reannounce_wait(schedule, 0u);
    }
    return 1u;
}
#endif

#if SESSION_PRESENCE_ASM
/* The ASM hard-codes these values, layouts and C conventions. */
typedef char session_presence_layout_check[
    sizeof(netchesszx_session_event_t) == 1u &&
    NETCHESSZX_SESSION_EVENT_DIRECT_HELLO == 0x01 &&
    NETCHESSZX_SESSION_EVENT_BYE == 0x0d &&
    NETCHESSZX_SESSION_EVENT_HOST_BUSY == 0x1c &&
    NETCHESSZX_SESSION_EVENT_MQTT_EMPTY == 0x1d &&
    NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE == 0x1e &&
    NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST == 0x1f &&
    NETCHESSZX_SESSION_EVENT_MQTT_HOST == 0x20 &&
    NETCHESSZX_SESSION_EVENT_MQTT_PEER_READY == 0x21 &&
    NETCHESSZX_SESSION_EVENT_MQTT_LOCAL_OFFLINE == 0x22 &&
    NETCHESSZX_SESSION_EVENT_MQTT_SEAT_TAKEN == 0x23 &&
    NETCHESSZX_SESSION_EVENT_MACH_BASE == 0x40u &&
    NETCHESSZX_SESSION_EVENT_MACH_MASK == 0xf8u &&
    NETCHESSZX_SESSION_EVENT_MACH_PLATFORM(0x47u) == 7u &&
    NETCHESSZX_SESSION_EVENT_IDENTITY_NAME == 7u &&
    SPECTRUM_STATUS_PLATFORM_SHIFT == 3u &&
    SPECTRUM_STATUS_PLATFORM_MASK == 0x38u && SPECTRUM_STATUS_PHASE_MASK == 0x07u &&
    NETCHESS_PROTO_NAME_PREFIX_LEN == 6u &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, game_status_active) == 11u &&
    offsetof(netchesszx_session_state_t, game_over) == 12u &&
    offsetof(netchesszx_session_state_t, start_pending) == 13u &&
    offsetof(netchesszx_session_state_t, mqtt_seat_probed) == 15u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u && NETCHESSZX_TRANSPORT_MQTT == 1u &&
    NETCHESSZX_COLOR_WHITE == 0u &&
    CONFIRM_NONE == 0u && CONFIRM_RESTORE_ACCEPT == 9u &&
    NETCHESSZX_SESSION_ROUTE_PRESENCE == 2u &&
    NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER == 5u &&
    NETCHESSZX_SESSION_MQTT_HOST_COLOR_CHANGED == 0x01u &&
    NETCHESSZX_SESSION_MQTT_HOST_ACTIVATE_SIDE == 0x02u &&
    NETCHESSZX_SESSION_MQTT_HOST_RETAINED_WAIT == 0x04u &&
    NETCHESSZX_SESSION_MQTT_HOST_READY_WAIT == 0x08u &&
    NETCHESSZX_SESSION_MQTT_HOST_PUBLISH_SETUP == 0x10u &&
    NETCHESSZX_SESSION_MQTT_HOST_NEW_LIVE_SESSION == 0x20u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_HOST_BUSY, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0127u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_ROOM_CONFLICT, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0114u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_WAITING_OPPONENT, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0203u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_READY_WAIT, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0205u &&
    SPECTRUM_GUI_MSG_OPPONENT_READY_GO == 4u &&
    SPECTRUM_GUI_MSG_OPPONENT_READY_WAIT == 5u &&
    NETCHESSZX_LOWRAM_PEER_NAME_ADDR == SESSION_ASM_PEER_NAME &&
    SESSION_DISPATCH_UNHANDLED == 0u && SESSION_DISPATCH_HANDLED == 1u &&
    SESSION_DISPATCH_EXIT == 2u ? 1 : -1];

/* Stack: event (byte), payload (word), retained (byte); returns L. */
static uint8_t session_presence_handle_event(netchesszx_session_event_t event,
                                             char *payload,
                                             uint8_t retained) __naked
{
    (void)event;
    (void)payload;
    (void)retained;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    ld b,a
    and 0xf8
    cp 0x40
    jr z,session_pres_mach
    ld a,b
    dec a
    jp z,session_pres_hello
    sub 0x0c
    jp z,session_pres_bye
    sub 0x0f
    jp z,session_pres_host_busy
    dec a
    jp z,session_pres_handled
    dec a
    jp z,session_pres_peer_offline
    dec a
    jr z,session_pres_foreign_host
    dec a
    jp z,session_pres_mqtt_host
    dec a
    jr z,session_pres_peer_ready
    dec a
    jr z,session_pres_local_offline
    dec a
    jr z,session_pres_seat_taken
    ld l,0
    ret
session_pres_local_offline:
    ld hl,(_netchesszx_mqtt_session_id)
    ld a,h
    or l
    jr z,session_pres_handled
    call session_pres_active_or_peer
    jr z,session_pres_handled
    call _netchesszx_session_mqtt_publish_presence
    jr session_pres_handled
session_pres_foreign_host:
    call session_pres_live_peer
    jr nz,session_pres_handled
    ld a,(_local_turn)
    or a
    call nz,_cursor_hide
    call _netchesszx_session_peer_reset
    xor a
    ld (_netchesszx_session_state+13),a
    ld hl,0x0114
session_pres_connected_notice:
    push hl
    ld l,1
    call _spectrum_gui_set_connected
    call _status_show_endpoint
    pop hl
session_pres_notify_handled:
    call _spectrum_gui_notify_msg
    jr session_pres_handled
session_pres_seat_taken:
    call session_pres_active_or_peer
    jr nz,session_pres_handled
    ld hl,_msg_host_busy
    push hl
    call _handle_opponent_disconnected_with
    pop af
    call _wait_after_notice
    ld a,1
    ld (_setup_restart_requested),a
    jp session_pres_exit
session_pres_mach:
    ld a,(_netchesszx_session_peer_ready_state)
    or a
    jr z,session_pres_handled
    ld a,b
    and 7
    cp 7
    jr nz,session_pres_machine
    ld hl,6
    add hl,de
    push hl
    ld hl,SESSION_ASM_PEER_NAME
    push hl
    call _spectrum_append_text
    call _spectrum_gui_moves_header
    jr session_pres_handled
session_pres_error:
    call _notify_error
session_pres_handled:
    ld l,1
    ret
session_pres_peer_ready:
    ld a,(_netchesszx_session_state+11)
    or a
    ld hl,session_pres_str_active
    jr nz,session_pres_error
    ld a,(_netchesszx_session_peer_ready_state)
    or a
    push af
    call z,_netchesszx_session_peer_mark_ready
    ld l,0
    call _spectrum_net_mqtt_publish_setup
    pop bc
    ld a,l
    or a
    jr z,session_pres_disconnect
    ld a,b
    or a
    jr nz,session_pres_handled
    ld a,4
session_pres_show_ready:
    push af
    call _session_send_mach
    ld l,2
    call _spectrum_gui_set_connected
    call _status_show_endpoint
    pop af
    ld l,a
    call _ready_notice
    call _cursor_show
    jr session_pres_handled
session_pres_peer_offline:
    call session_pres_live_peer
    jr z,session_pres_handled
session_pres_peer_lost:
    call _mqtt_peer_disconnected_wait
    jr session_pres_handled
session_pres_host_busy:
    ld hl,0x0127
    call _spectrum_gui_notify_msg
    jr session_pres_exit
session_pres_machine:
    add a,a
    add a,a
    add a,a
    ld c,a
    ld a,(_status_phase_current)
    ld b,a
    xor c
    and 0x38
    jr z,session_pres_handled
    ld a,b
    and 7
    or c
    ld (_status_phase_current),a
    ld l,a
    call _status_show_phase
    jr session_pres_handled
session_pres_bye:
    push de
IF SESSION_ASM_RECOVERY
    ld a,(de)
    or a
    call nz,_spectrum_recovery_retire
ENDIF
    ld a,(_netchesszx_transport)
    dec a
    jr nz,session_pres_bye_direct
    call session_pres_live_peer
    pop de
    jr z,session_pres_handled
    ld a,(_netchesszx_session_role)
    or a
    jr nz,session_pres_peer_lost
    ld a,(de)
    or a
    jr z,session_pres_peer_lost
    ld l,5
    call _netchesszx_session_mqtt_publish_offline
    ld a,l
    or a
    jr nz,session_pres_peer_lost
    ld l,2
    call _netchesszx_session_mqtt_publish_offline
session_pres_disconnect:
    call _handle_opponent_disconnected
session_pres_exit:
    ld l,2
    ret
session_pres_bye_direct:
    pop de
IF SESSION_ASM_SPECTRANEXT
    ld l,0
    call _spectrum_net_close_direct
ENDIF
    jr session_pres_disconnect
session_pres_hello_valid:
    call _spectrum_net_direct_peer_mark_valid
    ld a,(_netchesszx_session_peer_ready_state)
    push af
    call _netchesszx_session_peer_mark_ready
    pop af
    or a
    jp nz,session_pres_handled
    call _netchesszx_session_direct_send_hello
    call _tcp_required
    ld a,l
    or a
    jr z,session_pres_exit
    call _session_send_mach
    call _status_show_endpoint
    ld a,(_netchesszx_session_role)
    or a
    jr nz,session_pres_hello_guest
    ld l,4
    call _ready_notice
    jp session_pres_handled
session_pres_hello:
    ex de,hl
    call _netchesszx_session_direct_apply_hello
    ld a,l
    or a
    jr nz,session_pres_hello_valid
    ld hl,session_pres_str_hello
    call _notify_error
    ld hl,_NETCHESS_PROTO_BYE
    call _netchesszx_session_send_text
    jr session_pres_disconnect
session_pres_hello_guest:
    call _board_view_local
    call _spectrum_gui_moves_header
    ld hl,0x0205
    jp session_pres_notify_handled
session_pres_mqtt_host:
    ld hl,(_netchesszx_session_state+11)
    ld a,l
    or h
    jr z,session_pres_host_idle
    ld a,1
session_pres_host_idle:
    ld b,c
    ld c,a
    push hl
    ld hl,0
    add hl,sp
    push hl
    push bc
    push de
    call _netchesszx_session_mqtt_host_flags
    pop af
    pop af
    pop af
    pop bc
    ld b,l
    ld a,c
    or a
    ld hl,session_pres_str_color
    jp nz,session_pres_error
    push bc
    bit 5,b
    jr z,session_pres_host_side
    call _restore_transfer_pending
    xor a
    ld (_netchesszx_session_state+10),a
    ld a,(_confirm_action)
    sub 9
    jr nz,session_pres_host_restore
    ld (_confirm_action),a
    ld l,1
session_pres_host_restore:
    ld a,l
    or a
    ld hl,_msg_load_cancelled
    call nz,_notify_info
session_pres_host_side:
    pop bc
    push bc
    bit 0,b
    jr z,session_pres_host_activate
    call _board_view_local
    call _spectrum_gui_redraw_board_view
    call _spectrum_gui_moves_header
session_pres_host_activate:
    pop bc
    push bc
    bit 1,b
    jr z,session_pres_host_retained
    call _netchesszx_session_mqtt_activate_side
    ld a,l
    or a
    jr z,session_pres_host_drop
session_pres_host_retained:
    pop bc
    push bc
    bit 2,b
    jr z,session_pres_host_setup
    ld a,(_netchesszx_session_state+15)
    ld hl,_netchesszx_session_state+11
    or (hl)
    ld hl,_netchesszx_host_color_ready
    or (hl)
    jr nz,session_pres_host_wait
    ld a,(_netchesszx_session_role)
    or a
    jr z,session_pres_host_wait
    push hl
    push hl
    ld hl,2
    add hl,sp
    push hl
    ld hl,2
    add hl,sp
    push hl
    ld hl,13
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push hl
    call _netchess_mqtt_session_parse_host
    pop af
    pop af
    pop af
    pop bc
    pop de
    ld a,l
    or a
    jr z,session_pres_host_wait
    ld a,c
    xor 1
    ld (_netchesszx_local_color),a
    ld (_netchesszx_mqtt_session_id),de
    call _netchesszx_session_mqtt_probe_seat
    ld a,l
    or a
    jr z,session_pres_host_drop
    ld a,1
    ld (_netchesszx_session_state+15),a
session_pres_host_wait:
    pop bc
    ld hl,0x0203
    jp session_pres_connected_notice
session_pres_live_peer:
    ld a,(_netchesszx_session_state+13)
    jr session_pres_live_or
session_pres_host_setup:
    bit 4,b
    jr z,session_pres_host_ready
    ld l,0
    call _spectrum_net_mqtt_publish_setup
    ld a,l
    or a
    jr z,session_pres_host_drop
session_pres_host_ready:
    pop bc
    bit 3,b
    jp z,session_pres_handled
    ld a,5
    jp session_pres_show_ready
session_pres_active_or_peer:
    xor a
session_pres_live_or:
    ld hl,_netchesszx_session_state+11
    or (hl)
    ld hl,_netchesszx_session_peer_ready_state
    or (hl)
    ret
session_pres_host_drop:
    pop bc
    jp session_pres_disconnect
session_pres_str_hello:
    DEFM NETCHESSZX_UI_ERROR_BAD_DIRECT_HELLO
    DEFB 0
session_pres_str_color:
    DEFM NETCHESSZX_UI_ERROR_BAD_COLOR
    DEFB 0
session_pres_str_active:
    DEFM NETCHESSZX_UI_ERROR_GAME_ALREADY_ACTIVE
    DEFB 0
#endasm
}
#else
static uint8_t session_presence_handle_event(netchesszx_session_event_t event,
                                             char *payload,
                                             uint8_t retained)
{
    uint8_t host_flags;
    uint8_t bad_color;

    if (NETCHESSZX_SESSION_EVENT_IS_MACH(event)) {
        uint8_t platform = NETCHESSZX_SESSION_EVENT_MACH_PLATFORM(event);
        if (!netchesszx_session_peer_view()) {
            goto dispatch_handled;
        }
        if (platform == NETCHESSZX_SESSION_EVENT_IDENTITY_NAME) {
            /* The classifier validated the whole "MNAME <name>" payload. */
            SESSION_APP_SHOW_PEER_NAME(payload + NETCHESS_PROTO_NAME_PREFIX_LEN);
        } else {
            SESSION_APP_SHOW_PEER_MACHINE(platform);
        }
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_HOST_BUSY) {
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_HOST_BUSY);
        goto dispatch_exit;
    }

    if (event == NETCHESSZX_SESSION_EVENT_DIRECT_HELLO) {
        uint8_t was_ready;

        if (!netchesszx_session_direct_apply_hello(payload)) {
            SESSION_APP_NOTICE_ERROR(NETCHESSZX_UI_ERROR_BAD_DIRECT_HELLO);
            (void)netchesszx_session_send_text(msg_bye);
            SESSION_APP_DISCONNECT();
            goto dispatch_exit;
        }
        spectrum_link_direct_peer_mark_valid();
        was_ready = netchesszx_session_peer_view();
        netchesszx_session_peer_mark_ready();
        /* Answer the first valid HELLO after link-up. This recovers either
           side's initial lost HELLO before both peers stop re-announcing.
           Once ready, consume duplicates without creating an echo loop. */
        if (was_ready) {
            goto dispatch_handled;
        }
        if (!tcp_required(netchesszx_session_direct_send_hello())) {
            goto dispatch_exit;
        }
        session_send_mach();
        SESSION_APP_DIRECT_READY(netchesszx_session_is_host());
        goto dispatch_handled;
    }

    if (event == NETCHESSZX_SESSION_EVENT_MQTT_EMPTY) {
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE) {
        if (session_has_live_peer()) {
            SESSION_APP_MQTT_PEER_LOST();
        }
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_MQTT_LOCAL_OFFLINE) {
        if (netchesszx_session_identity_mqtt_session_id() != 0u &&
            (netchesszx_session_view()->game_status_active || netchesszx_session_peer_view())) {
            (void)netchesszx_session_mqtt_publish_presence();
        }
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST) {
        if (session_has_live_peer()) {
            goto dispatch_handled;
        }
        SESSION_APP_PREPARE_ROOM_CONFLICT();
        netchesszx_session_peer_reset();
        netchesszx_session_set_start_pending(0u);
        SESSION_APP_SHOW_ROOM_CONFLICT();
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_MQTT_HOST) {
        host_flags = netchesszx_session_mqtt_host_flags(payload,
                                                        (uint8_t)(netchesszx_session_view()->game_status_active || netchesszx_session_view()->game_over),
                                                        retained,
                                                        &bad_color);
        if (bad_color) {
            SESSION_APP_NOTICE_ERROR(NETCHESSZX_UI_ERROR_BAD_COLOR);
            goto dispatch_handled;
        }
        if (host_flags & NETCHESSZX_SESSION_MQTT_HOST_NEW_LIVE_SESSION) {
            uint8_t restore_pending = (uint8_t)(
                restore_transfer_pending() ||
                SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT);

            netchesszx_session_set_restore_rx_mask(0u);
            if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) {
                SESSION_APP_CLEAR_CONFIRMATION();
            }
            if (restore_pending) {
            SESSION_APP_NOTICE_LOAD_CANCELLED();
            }
        }
        if (host_flags & NETCHESSZX_SESSION_MQTT_HOST_COLOR_CHANGED) {
            SESSION_APP_REFRESH_SIDE();
        }
        if ((host_flags & NETCHESSZX_SESSION_MQTT_HOST_ACTIVATE_SIDE) &&
            !netchesszx_session_mqtt_activate_side()) {
            SESSION_APP_DISCONNECT();
            goto dispatch_exit;
        }
        if (host_flags & NETCHESSZX_SESSION_MQTT_HOST_RETAINED_WAIT) {
            /* Retained host announcement: the host won't re-announce live
               mid-game, so learn which seat we'd take and probe it (subscribe
               only, no claim). An occupied seat replies with a retained O ->
               MQTT_SEAT_TAKEN -> BUSY, instead of hanging on "waiting". */
            if (!netchesszx_session_view()->mqtt_seat_probed && !netchesszx_session_view()->game_status_active &&
                !netchesszx_session_identity_host_color_ready() &&
                !netchesszx_session_is_host()) {
                uint8_t host_color;
                uint16_t probe_session;

                if (netchesszx_session_mqtt_parse_host_payload(payload,
                                                               &host_color,
                                                               &probe_session)) {
                    /* A retained H supplies the probe identity, not readiness. */
                    netchesszx_session_probe_identity(host_color, probe_session);
                    if (!netchesszx_session_mqtt_probe_seat()) {
                        SESSION_APP_DISCONNECT();
                        goto dispatch_exit;
                    }
                    netchesszx_session_set_mqtt_seat_probed(1u);
                }
            }
            SESSION_APP_WAITING_OPPONENT();
            goto dispatch_handled;
        }
        if ((host_flags & NETCHESSZX_SESSION_MQTT_HOST_PUBLISH_SETUP) &&
             !netchesszx_session_mqtt_publish_setup(0u)) {
            SESSION_APP_DISCONNECT();
            goto dispatch_exit;
        }
        if (host_flags & NETCHESSZX_SESSION_MQTT_HOST_READY_WAIT) {
            return session_show_ready(SPECTRUM_GUI_MSG_OPPONENT_READY_WAIT);
        }
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_MQTT_SEAT_TAKEN) {
        /* Guest joining a room whose seat is already held (retained O for
           our side): report BUSY and leave; announcing would steal the
           legitimate guest's presence slot. */
        if (netchesszx_session_view()->game_status_active || netchesszx_session_peer_view()) {
            goto dispatch_handled;
        }
        SESSION_APP_HOST_BUSY_EXIT();
        goto dispatch_exit;
    }
    if (event == NETCHESSZX_SESSION_EVENT_MQTT_PEER_READY) {
        if (netchesszx_session_view()->game_status_active) {
            /* Don't answer with BYE: the shared out-topic also reaches the
               legitimate guest and would kill the live game. The stray
               joiner self-detects via the retained presence slot. */
            SESSION_APP_NOTICE_ERROR(NETCHESSZX_UI_ERROR_GAME_ALREADY_ACTIVE);
            goto dispatch_handled;
        }
        if (netchesszx_session_peer_view()) {
            if (!netchesszx_session_mqtt_publish_setup(0u)) {
                SESSION_APP_DISCONNECT();
                goto dispatch_exit;
            }
            goto dispatch_handled;
        }
        netchesszx_session_peer_mark_ready();
        if (!netchesszx_session_mqtt_publish_setup(0u)) {
            SESSION_APP_DISCONNECT();
            goto dispatch_exit;
        }
        return session_show_ready(SPECTRUM_GUI_MSG_OPPONENT_READY_GO);
    }
    if (event == NETCHESSZX_SESSION_EVENT_BYE) {
        /* Only a BYE the peer sent carries text: a chosen exit, which ends a
           live game, or the resume offer still waiting, for recovery. MQTT's
           logical BYE after a lost PING is empty and keeps the offer. */
        if (payload[0] != '\0') {
            SESSION_APP_PEER_LEFT();
        }
        if (netchesszx_transport_is_mqtt()) {
            if (session_has_live_peer()) {
                if (payload[0] != '\0' &&
                    netchesszx_session_is_host() &&
                    !netchesszx_session_mqtt_publish_offline(
                        NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER)) {
                    (void)netchesszx_session_mqtt_publish_offline(
                        NETCHESSZX_SESSION_ROUTE_PRESENCE);
                    SESSION_APP_DISCONNECT();
                    goto dispatch_exit;
                }
                SESSION_APP_MQTT_PEER_LOST();
            }
            goto dispatch_handled;
        }
#ifdef NETCHESSZX_SPECTRANEXT
        SESSION_APP_CLOSE_DIRECT(0u);
#endif
        SESSION_APP_DISCONNECT();
        goto dispatch_exit;
    }
    return SESSION_DISPATCH_UNHANDLED;
dispatch_handled:
    return SESSION_DISPATCH_HANDLED;
dispatch_exit:
    return SESSION_DISPATCH_EXIT;
}
#endif

#if SESSION_RESTORE_ASM
/* Classic checks the BOARD-loading applies (SESSION_APP_BOARD_APPLY). */
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
#define RESTORE_ASM_BOARD_FAIL 1
typedef char restore_handle_lost_check[sizeof(disconnect_message) == 2u ? 1 : -1];
#else
#define RESTORE_ASM_BOARD_FAIL 0
#endif
/* The ASM hard-codes these values and layouts (app.c pins the width of the
   SESSION_APP_CONFIRMATION state, and its workspace union puts the RS snapshot
   at offset 0 with the cache); restore_dispatch_reply() is folded in. */
typedef char restore_handle_event_check[
    sizeof(netchesszx_session_event_t) == 1u &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RQ == 0x14 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RY == 0x15 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RN == 0x16 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RS == 0x17 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RA == 0x18 &&
    offsetof(netchesszx_session_state_t, restore_rx_mask) == 10u &&
    offsetof(netchesszx_session_state_t, answer_replay_polls) == 22u &&
    sizeof(netchesszx_session_state.answer_replay_polls) == 1u &&
    sizeof(netchesszx_session_peer_ready_state) == 1u &&
    RESTORE_RX_RECEIVE == 0x10u && RESTORE_RX_APPLIED == 0x20u &&
    RESTORE_TX_AWAIT_ACK == 0x40u && RESTORE_TX_PENDING == 0x80u &&
    RESTORE_CHUNK_REJECT == 0u && RESTORE_CHUNK_COMPLETE == 2u &&
    RESTORE_CHUNK_REACK == 3u && CONFIRM_RESTORE_ACCEPT == 9u &&
    CONFIRM_NONE == 0u &&
    sizeof(netchesszx_save_meta_t) == 11u &&
    offsetof(netchesszx_save_meta_t, view_flags) == 4u &&
    NETCHESSZX_COLOR_WHITE == 0u && sizeof(netchesszx_local_color) == 1u &&
    offsetof(app_workspace_t, restore_b64) == 0u &&
    (CONFIRM_RESTORE_ACCEPT | (SPECTRUM_GUI_MSG_RESTORE_REQUEST << 8)) == 0x2009u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_DECLINED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0123u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_FAIL, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x011eu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_OK, SPECTRUM_GUI_MSG_KIND_INFO) == 0x001cu &&
    SESSION_DISPATCH_UNHANDLED == 0u && SESSION_DISPATCH_HANDLED == 1u &&
    SESSION_DISPATCH_EXIT == 2u && SESSION_DISPATCH_RETRY_RESET == 4u ? 1 : -1];

/* Stack: event (byte), payload (word); returns L. Past the event check it
   pushes the address of its HANDLED return, so a handler that ends HANDLED
   returns or tail-jumps to its last callee; EXIT and RETRY drop it first.
   RA and a complete RS share the 11-byte meta frame. After the frame and
   the two return addresses, SP+15 holds the original event. */
static uint8_t restore_handle_event(netchesszx_session_event_t event,
                                    char *payload) __naked
{
    (void)event;
    (void)payload;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    sub 0x14
    cp 5
    ld l,0
    ret nc
    ld hl,rhe_handled
    push hl
    ld hl,_netchesszx_session_state+10
    dec a
    jr z,rhe_ry
    dec a
    jr z,rhe_rn
    dec a
    jp z,rhe_rs
    dec a
    jr z,rhe_ra
    ld a,(_netchesszx_session_peer_ready_state)
    or a
    ret z
    bit 5,(hl)
    jr z,rhe_rq_kept
    ld (hl),0
rhe_rq_kept:
    ld a,(_confirm_action)
    cp 9
    ret z
    bit 4,(hl)
    ld hl,_msg_restore_ry
    jr nz,rhe_reply
    cp 4
    push af
    jr nz,rhe_rq_busy
    xor a
    ld (_confirm_action),a
rhe_rq_busy:
    call _session_busy
    pop af
    jr nz,rhe_rq_busy_done
    ld (_confirm_action),a
rhe_rq_busy_done:
    ld a,(_netchesszx_session_state+10)
    or l
    ld hl,_netchesszx_session_state+22
    or (hl)
    ld hl,_msg_restore_rn
    jr nz,rhe_reply
    ld hl,0x2009
    jp _session_confirm_prompt
rhe_ry:
    ld a,(hl)
    add a,a
    ret nc
    call _restore_send_chunks
    ld a,l
    or a
    jr nz,rhe_retry
    call _handle_opponent_disconnected
    jr rhe_exit
rhe_rn:
    call _restore_transfer_pending
    ld a,(_confirm_action)
    sub 9
    jr nz,rhe_rn_pending
    ld (_confirm_action),a
    jr rhe_rn_mask
rhe_rn_pending:
    ld a,l
    or a
    ret z
rhe_rn_mask:
    xor a
    ld (_netchesszx_session_state+10),a
    ld hl,0x0123
    jp _spectrum_gui_notify_msg
rhe_retry:
    pop hl
    ld l,4
    ret
rhe_reply:
    call _session_tcp_send
    ld a,l
    or a
    ret nz
rhe_exit:
    pop hl
    ld l,2
    ret
rhe_handled:
    ld l,1
    ret
rhe_ra:
    bit 6,(hl)
    ret z
    jr rhe_load
rhe_rs:
    push de
    ld de,_app_workspace
    push de
    push hl
    call _netchesszx_asm_restore_chunk_step
    pop af
    pop af
    pop af
    ld a,l
    ld hl,_msg_restore_rn
    or a
    jr z,rhe_reply
    ld hl,_msg_restore_ra
    cp 3
    jr z,rhe_reply
    cp 2
    ret nz
rhe_load:
    ld hl,-11
    add hl,sp
    ld sp,hl
    call _restore_decode_session
    ld a,l
    or a
    ld de,0x011e
    jr z,rhe_result
    ld a,(_netchesszx_local_color)
    sub 1
    sbc a,a
    inc a
    push af
    inc sp
    ld hl,1
    add hl,sp
    push hl
    call _saveload_apply_snapshot
    pop af
    inc sp
IF RESTORE_ASM_BOARD_FAIL
    ld a,l
    or a
    jr z,rhe_lost
ENDIF
    ld de,0x001c
rhe_result:
    ; DE is the packed notice. Only RS (0x17) needs a reply, RA (0x18) ends here.
    ld hl,15
    add hl,sp
    bit 3,(hl)
    ex de,hl
    jr nz,rhe_ra_notice
    ld a,h                  ; INFO = 0, ERROR = 1
    or a
    jr z,rhe_rs_build
    ld hl,_msg_restore_rn
    call _session_tcp_send
    xor a
    ld (_netchesszx_session_state+10),a
    or l
    jr z,rhe_unframe_exit
    ld hl,0x011e
    jr rhe_unframe_notice
rhe_rs_build:
    ld hl,0
    add hl,sp
    ld de,_app_workspace
    push de
    push hl
    push de
    call _spectrum_restore_build_b64
    pop af
    pop af
    pop af
    ld a,l
    or a
    jr z,rhe_rs_cache
    ld a,0x20
rhe_rs_cache:
    ld (_netchesszx_session_state+10),a
    ld hl,_msg_restore_ra
    call _session_tcp_send
    ld a,l
    or a
    jr z,rhe_unframe_exit
    ld hl,0x001c
rhe_unframe_notice:
    pop bc
    pop bc
    pop bc
    pop bc
    pop bc
    inc sp
    jp _spectrum_gui_notify_msg
rhe_ra_notice:
    call _spectrum_gui_notify_msg
    xor a
    ld (_netchesszx_session_state+10),a
    ld hl,11
    add hl,sp
    ld sp,hl
    ret
IF RESTORE_ASM_BOARD_FAIL
rhe_lost:
    ld hl,_spectrum_app_overlay_load_error
    ld (_disconnect_message),hl
    call _handle_opponent_disconnected
ENDIF
rhe_unframe_exit:
    ld hl,13
    add hl,sp
    ld sp,hl
    ld l,2
    ret
#endasm
}
#else
static uint8_t restore_dispatch_reply(const char *text) __z88dk_fastcall
{
    return session_tcp_send(text)
        ? SESSION_DISPATCH_HANDLED : SESSION_DISPATCH_EXIT;
}

static uint8_t restore_handle_event(netchesszx_session_event_t event,
                                    char *payload)
{
    if (event == NETCHESSZX_SESSION_EVENT_RESTORE_RQ) {
        if (!netchesszx_session_peer_view()) {
            goto dispatch_handled;
        }
        if ((netchesszx_session_view()->restore_rx_mask & RESTORE_RX_APPLIED) != 0u) {
            netchesszx_session_set_restore_rx_mask(0u);
        }
        if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) {
            goto dispatch_handled;
        }
        if ((netchesszx_session_view()->restore_rx_mask & RESTORE_RX_RECEIVE) != 0u) {
            return restore_dispatch_reply(msg_restore_ry);
        }
        /* A non-zero mask also covers restore_transfer_pending(); a retry of
           the RQ just declined gets RN again. The local RESTART? Y/N offer
           is superseded by a peer load request, like RESET. */
        {
            uint8_t was_restart = (uint8_t)(SESSION_APP_CONFIRMATION() == CONFIRM_RESTART_GAME);
            uint8_t busy;

            if (was_restart) {
                SESSION_APP_CLEAR_CONFIRMATION();
            }
            busy = session_busy();
            if (was_restart) {
                SESSION_APP_CONFIRM(CONFIRM_RESTART_GAME);
            }
            if (busy || netchesszx_session_view()->restore_rx_mask != 0u ||
                answer_replay_live()) {
                return restore_dispatch_reply(msg_restore_rn);
            }
        }
        SESSION_CONFIRM_PROMPT(CONFIRM_RESTORE_ACCEPT, SPECTRUM_GUI_MSG_RESTORE_REQUEST);
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_RESTORE_RY) {
        if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_PENDING) == 0u) {
            goto dispatch_handled;
        }
        if (restore_send_chunks()) {
            goto dispatch_retry;
        }
        SESSION_APP_DISCONNECT();
        goto dispatch_exit;
    }
    if (event == NETCHESSZX_SESSION_EVENT_RESTORE_RN) {
        /* restore_transfer_pending() already includes RESTORE_RX_RECEIVE. */
        if (restore_transfer_pending() ||
            SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) {
            if (SESSION_APP_CONFIRMATION() == CONFIRM_RESTORE_ACCEPT) {
                SESSION_APP_CLEAR_CONFIRMATION();
            }
            netchesszx_session_set_restore_rx_mask(0u);
            SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_LOAD_DECLINED);
        }
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_RESTORE_RA) {
        if ((netchesszx_session_view()->restore_rx_mask & RESTORE_TX_AWAIT_ACK) != 0u) {
            SESSION_APP_RESTORE_WORKSPACE();

            if (!SESSION_APP_RESTORE_DECODE_VALID()) {
                SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_LOAD_FAIL);
            } else {
                SESSION_APP_BOARD_APPLY(
                    SESSION_APP_APPLY_LOADED(&session_app_meta),
                    goto board_lost);
                SESSION_APP_NOTICE_INFO_MSG(SPECTRUM_GUI_MSG_LOAD_OK);
            }
            netchesszx_session_set_restore_rx_mask(0u);
        }
        goto dispatch_handled;
    }
    if (event == NETCHESSZX_SESSION_EVENT_RESTORE_RS) {
        uint8_t result;

        result = SESSION_APP_RESTORE_CHUNK(payload);
        if (result == RESTORE_CHUNK_REJECT) {
            return restore_dispatch_reply(msg_restore_rn);
        }
        if (result == RESTORE_CHUNK_REACK) {
            return restore_dispatch_reply(msg_restore_ra);
        }
        if (result == RESTORE_CHUNK_COMPLETE) {
            SESSION_APP_RESTORE_WORKSPACE();

            if (!SESSION_APP_RESTORE_DECODE_VALID()) {
                uint8_t rc = restore_dispatch_reply(msg_restore_rn);

                netchesszx_session_set_restore_rx_mask(0u);
                if (rc != SESSION_DISPATCH_EXIT) {
                    SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_LOAD_FAIL);
                }
                return rc;
            }
            SESSION_APP_BOARD_APPLY(SESSION_APP_RESTORE_APPLY(),
                                    goto board_lost);
            netchesszx_session_set_restore_rx_mask(SESSION_APP_RESTORE_CACHE()
                ? RESTORE_RX_APPLIED : 0u);
            if (restore_dispatch_reply(msg_restore_ra) ==
                SESSION_DISPATCH_EXIT) {
                goto dispatch_exit;
            }
            SESSION_APP_NOTICE_INFO_MSG(SPECTRUM_GUI_MSG_LOAD_OK);
        }
        goto dispatch_handled;
    }
    return SESSION_DISPATCH_UNHANDLED;
dispatch_handled:
    return SESSION_DISPATCH_HANDLED;
#ifdef SESSION_APP_BOARD_LOST
board_lost:
    /* BOARD could not load: this board no longer matches the peer's. Only
       ports that can lose BOARD define this exit (SESSION_APP_BOARD_APPLY). */
    SESSION_APP_BOARD_LOST();
    SESSION_APP_DISCONNECT();
#endif
dispatch_exit:
    return SESSION_DISPATCH_EXIT;
dispatch_retry:
    return SESSION_DISPATCH_RETRY_RESET;
}
#endif

