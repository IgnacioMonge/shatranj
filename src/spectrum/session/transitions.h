#ifndef NETCHESSZX_SPECTRUM_SESSION_TRANSITIONS_H
#define NETCHESSZX_SPECTRUM_SESSION_TRANSITIONS_H

#include <stddef.h>
#include <string.h>
#include "common/protocol/game_protocol.h"
#include "spectrum/session/identity.h"
#include "spectrum/session/state.h"
#include "spectrum/session/event.h"
#include "spectrum/session/timing.h"

static uint8_t netchesszx_session_active_peer_ready(void)
{
    return (uint8_t)(!netchesszx_session_view()->game_status_active ||
                     netchesszx_session_peer_view());
}

static void netchesszx_session_takeback_history_clear(void)
{
    netchesszx_session_set_takeback_pending_ply(0u);
    netchesszx_session_set_last_accepted_takeback_ply(0u);
    netchesszx_session_set_last_control_accept(CONTROL_ACCEPT_NONE);
}

#define netchesszx_session_new_move_committed() do { \
    netchesszx_session_set_control_pending(0u); \
    netchesszx_session_takeback_history_clear(); \
} while (0)

typedef char session_phase_clear_layout_check[
    offsetof(netchesszx_session_state_t, game_status_active) ==
        offsetof(netchesszx_session_state_t, restore_rx_mask) + 1u &&
    offsetof(netchesszx_session_state_t, game_over) ==
        offsetof(netchesszx_session_state_t, restore_rx_mask) + 2u &&
    offsetof(netchesszx_session_state_t, start_pending) ==
        offsetof(netchesszx_session_state_t, restore_rx_mask) + 3u &&
    offsetof(netchesszx_session_state_t, control_pending) ==
        offsetof(netchesszx_session_state_t, restore_rx_mask) + 4u ? 1 : -1];
/* The app disposes of pending moves and undo separately. */
static void netchesszx_session_phase_clear(void);

#define netchesszx_session_disconnected() do { \
    netchesszx_session_set_resign_pending(0u); \
    netchesszx_session_phase_clear(); \
} while (0)
/* The peer is gone but the broker link stays: like a disconnect, nobody is
   left to acknowledge a pending RESIGN. */
#define netchesszx_session_peer_wait() do { \
    netchesszx_session_set_resign_pending(0u); \
    netchesszx_session_phase_clear(); \
    netchesszx_session_set_game_ply(0u); \
} while (0)

#define LOCAL_MOVE_NET_FAIL 0u
#define LOCAL_MOVE_REJECTED 1u
#define LOCAL_MOVE_SENT 2u

/* takeback_pending_ply holds either this side's TAKEBACK awaiting its reply
   or the peer's TAKEBACK awaiting Y/N. This side only asks to take back its
   own move and the peer only its own, so the snapshot owner tells them
   apart: only our own request is retransmitted or answered by ACK/NACK. */
#define SESSION_LOCAL_TAKEBACK_PENDING() \
    (netchesszx_session_view()->takeback_pending_ply != 0u && \
     SESSION_APP_TAKEBACK_IS_LOCAL())

#define SESSION_LOCAL_LOAD_BLOCKED() \
    (netchesszx_session_view()->pending_local_ply != 0u || \
     netchesszx_session_view()->start_pending || \
     netchesszx_session_view()->resign_pending || \
     netchesszx_session_view()->control_pending || \
     netchesszx_session_view()->takeback_pending_ply != 0u || \
     (netchesszx_session_view()->restore_rx_mask & \
      (RESTORE_TX_PENDING | RESTORE_TX_AWAIT_ACK | RESTORE_RX_RECEIVE)) != 0u)

/* The caller supplies the exit label and therefore owns the return value. */
/* Only reached with a ready peer: FILE LOAD sits behind SESSION_PEER_GATE and
   the resume offer is made on peer ready and dropped with the peer. */
#define SESSION_LOAD_PREPARED(meta, done) do { \
    if (!SESSION_APP_BUILD_LOADED(meta)) { \
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_LOAD_FAIL); \
        goto done; \
    } \
    netchesszx_session_set_restore_rx_mask(RESTORE_TX_PENDING); \
    if (!session_tcp_send(msg_restore_rq)) { \
        netchesszx_session_set_restore_rx_mask(0u); \
        goto done; \
    } \
    SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_LOAD_WAITING_APPROVAL); \
    goto done; \
} while (0)

#define SESSION_CONFIRM_PROMPT(kind, msg) \
    session_confirm_prompt((uint16_t)((kind) | ((uint16_t)(msg) << 8)))

#define SESSION_GAME_OVER_IDLE() session_game_over_idle()

/* The session tests drive the reject through its former statement form. */
#define SESSION_REJECT_CONFIRM(done, failed) do { \
    if (session_reject_confirm()) { goto done; } \
    goto failed; \
} while (0)

/* Local input outcomes: ok = handled (result 1); cursor_ok = handled after
   stopping input and showing the cursor; done = result already set. */
#define SESSION_LOCAL_MOVE_REQUEST(input, move, result, done, ok, cursor_ok) do { \
    if (netchesszx_session_view()->game_over) { \
        SESSION_APP_GAME_NOT_STARTED(); \
        goto cursor_ok; \
    } \
    if ((netchesszx_session_view()->control_pending && \
         !CONTROL_IS_CANCEL(netchesszx_session_view()->control_pending)) || \
        netchesszx_session_view()->takeback_pending_ply != 0u) { \
        SESSION_APP_WAIT_FOR_ACK(); \
        goto cursor_ok; \
    } \
    if (!netchesszx_session_view()->game_status_active) { \
        if (!game_start_local(0u)) { goto ok; } \
        if (!netchesszx_session_view()->game_status_active) { \
            goto cursor_ok; \
        } \
    } \
    if (!SESSION_APP_HAS_LOCAL_TURN()) { \
        SESSION_APP_OPPONENT_TURN(); \
        goto cursor_ok; \
    } \
    if (netchesszx_session_view()->pending_local_ply != 0u) { \
        SESSION_APP_WAIT_FOR_ACK(); \
        goto cursor_ok; \
    } \
    SESSION_APP_ADD_INPUT_HISTORY(input); \
    (result) = send_local_move(move); \
    if ((result) == LOCAL_MOVE_REJECTED) { \
        SESSION_APP_SHOW_CURSOR(); \
    } else { \
        SESSION_APP_STOP_EDIT_CLEAR(); \
    } \
    (result) = (uint8_t)((result) != LOCAL_MOVE_NET_FAIL); \
    goto done; \
} while (0)

#define SESSION_LOCAL_COMMAND(input, ok, cursor_ok) do { \
    if (spectrum_streq((input), command_resign)) { \
        if (SESSION_APP_CONFIRMATION() != CONFIRM_NONE) { goto cursor_ok; } \
        if (!local_action_ready()) { goto ok; } \
        SESSION_APP_CONFIRM(CONFIRM_RESIGN_SEND); \
        SESSION_APP_STOP_EDIT_CLEAR(); \
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_RESIGN_CONFIRM); \
    } else if (spectrum_streq((input), command_draw)) { \
        if (SESSION_APP_CONFIRMATION() != CONFIRM_NONE) { goto cursor_ok; } \
        if (netchesszx_session_view()->pending_local_ply != 0u) { \
            SESSION_APP_WAIT_FOR_ACK(); \
            goto ok; \
        } \
        if (!local_action_ready()) { goto ok; } \
        SESSION_APP_CONFIRM(CONFIRM_DRAW_SEND); \
        SESSION_APP_STOP_EDIT_CLEAR(); \
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_DRAW_REQUEST); \
    } else if (spectrum_streq((input), command_takeback)) { \
        if (SESSION_APP_CONFIRMATION() != CONFIRM_NONE) { goto cursor_ok; } \
        if (!local_action_ready()) { \
            goto cursor_ok; \
        } \
        if (netchesszx_session_view()->pending_local_ply != 0u) { \
            SESSION_APP_WAIT_FOR_ACK(); \
            goto cursor_ok; \
        } \
        if (!SESSION_APP_TAKEBACK_IS_LOCAL() || \
            SESSION_APP_TAKEBACK_PLY() != netchesszx_session_view()->game_ply) { \
            SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_NO_TAKEBACK); \
            goto cursor_ok; \
        } \
        SESSION_APP_CONFIRM(CONFIRM_TAKEBACK_SEND); \
        SESSION_APP_STOP_EDIT_CLEAR(); \
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_TAKEBACK_CONFIRM); \
    } else { \
        break; \
    } \
    goto ok; \
} while (0)

#define SESSION_LOCAL_CHAT_READY(ok) do { \
    if (netchesszx_session_view()->pending_local_ply != 0u) { \
        SESSION_APP_WAIT_FOR_ACK(); \
        goto ok; \
    } \
} while (0)

#define SESSION_PEER_GATE(cancel, done) do { \
    if (!netchesszx_session_peer_view()) { \
        if (cancel) { \
            SESSION_APP_DISCONNECT_SETUP(); \
            SESSION_APP_SUPPRESS_KEY(); \
        } else { \
            SESSION_APP_NOTICE_WAIT(); \
        } \
        goto done; \
    } \
} while (0)

#define SESSION_TRANSFER_GATE(cancel, done, failed) do { \
    if (restore_transfer_pending()) { \
        if (cancel) { \
            if (restore_cancel_pending_request()) { goto done; } \
            goto failed; \
        } else { \
            SESSION_APP_NOTICE_WAIT_MSG(SPECTRUM_GUI_MSG_LOAD_WAITING_APPROVAL); \
            SESSION_APP_SUPPRESS_KEY(); \
        } \
        goto done; \
    } \
} while (0)

#define SESSION_EDITOR_GATE(done) do { \
    if (netchesszx_session_view()->pending_local_ply != 0u) { \
        SESSION_APP_WAIT_FOR_ACK(); \
        goto done; \
    } \
} while (0)

#define SESSION_GAME_OVER_GATE(done) do { \
    if (netchesszx_session_view()->game_over) { \
        SESSION_APP_HIDE_MENU(); \
        if (netchesszx_session_view()->resign_pending) { \
            SESSION_APP_SHOW_WAITING_RESIGN_ACK(); \
        } else if (netchesszx_session_view()->control_pending) { \
            SESSION_APP_WAIT_FOR_ACK(); \
        } else { \
            SESSION_GAME_OVER_IDLE(); \
        } \
        SESSION_APP_SUPPRESS_KEY(); \
        goto done; \
    } \
} while (0)

/* Reached only with no Y/N prompt up, so session_busy() adds no case. */
#define SESSION_RESET_REQUEST() do { \
    if (!netchesszx_session_view()->game_status_active) { \
        SESSION_APP_GAME_NOT_STARTED(); \
    } else if (session_busy()) { \
        SESSION_APP_NOTICE_ERROR_MSG(SPECTRUM_GUI_MSG_RESET_WAIT); \
    } else { \
        SESSION_CONFIRM_PROMPT(CONFIRM_RESET_SEND, SPECTRUM_GUI_MSG_RESET_CONFIRM); \
        SESSION_APP_SUPPRESS_KEY(); \
    } \
} while (0)

#define MQTT_SETUP_REANNOUNCE_TICKS 200u
#define DIRECT_HELLO_REANNOUNCE_POLLS NETCHESSZX_SESSION_DIRECT_3S_POLLS
#define PENDING_RETRY_POLLS \
    (netchesszx_transport_is_mqtt() \
         ? NETCHESSZX_SESSION_MQTT_REPLY_POLLS \
         : NETCHESSZX_SESSION_DIRECT_REPLY_POLLS)
#define CONTROL_REPLY_RETRIES 5u
#define SESSION_CAN_DISPATCH_CONTROL() \
    (netchesszx_transport_is_mqtt() || netchesszx_session_peer_view())
#define SESSION_FORGET_DISCONNECTED_COLOR() do { \
    if (!netchesszx_transport_is_mqtt() && !netchesszx_session_is_host()) { \
        netchesszx_session_forget_color(); \
    } \
} while (0)
#define SESSION_RETRY_RESET(schedule, period) do { \
    netchesszx_session_schedule_set_control_retry_count((schedule), 0u); \
    netchesszx_session_schedule_set_pending_retry_wait((schedule), (period)); \
} while (0)
#define SESSION_SCHEDULE_BEGIN(schedule, pending, cancel) do { \
    netchesszx_session_schedule_set_mqtt_setup_reannounce_wait((schedule), MQTT_SETUP_REANNOUNCE_TICKS); \
    netchesszx_session_schedule_set_direct_hello_reannounce_wait((schedule), 0u); \
    SESSION_RETRY_RESET((schedule), (pending)); \
    netchesszx_session_schedule_set_control_cancel_wait((schedule), 0u); \
    netchesszx_session_schedule_set_decision_kind((schedule), 0u); \
} while (0)
#define CONTROL_DECISION_FRAMES NETCHESSZX_SESSION_DECISION_FRAMES

#if defined(NETCHESSZX_SPECTRANEXT)
#define LOCAL_MACH_TEXT NETCHESS_PROTO_MACH_PREFIX "SPCX"
#elif defined(NETCHESSZX_NEXT)
#define LOCAL_MACH_TEXT NETCHESS_PROTO_MACH_PREFIX "NXT"
#else
#define LOCAL_MACH_TEXT NETCHESS_PROTO_MACH_PREFIX "ZX"
#endif

#define CONFIRM_NONE 0u
#define CONFIRM_RESET_SEND 2u
#define CONFIRM_RESET_ACCEPT 3u
#define CONFIRM_RESTART_GAME 4u
#define CONFIRM_RESIGN_SEND 5u
#define CONFIRM_DRAW_SEND 6u
#define CONFIRM_TAKEBACK_SEND 7u
#define CONFIRM_TAKEBACK_ACCEPT 8u
#define CONFIRM_RESTORE_ACCEPT 9u

#define msg_move_prefix NETCHESS_PROTO_MOVE_PREFIX
#define msg_reset_wire NETCHESS_PROTO_RESET
#define msg_ack_reset NETCHESS_PROTO_ACK_RESET
#define msg_nack_reset NETCHESS_PROTO_NACK_RESET
#define msg_ack_resign NETCHESS_PROTO_ACK_RESIGN
#define msg_takeback_wire NETCHESS_PROTO_TAKEBACK_PREFIX
#define msg_bye NETCHESS_PROTO_BYE
#define msg_draw NETCHESS_PROTO_DRAW
#define msg_resign_wire NETCHESS_PROTO_RESIGN
static const char msg_nack_reset_busy[] = "NACK RESET BUSY";
static const char msg_ack_game_start[] = "ACK GAME START";
static const char msg_restore_rq[] = NETCHESS_PROTO_RESTORE_RQ;
static const char msg_restore_ry[] = NETCHESS_PROTO_RESTORE_RY;
static const char msg_restore_rn[] = NETCHESS_PROTO_RESTORE_RN;
static const char msg_restore_ra[] = NETCHESS_PROTO_RESTORE_RA;

#endif
