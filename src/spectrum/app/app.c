#include "spectrum/board/board.h"
#include "spectrum/app/input_cmd.h"
#include "spectrum/app/time.h"
#include "spectrum/app/game_stats.h"
#include "spectrum/saveload/saveload.h"
#include "spectrum/fileui/fileui.h"
#include "spectrum/study/study.h"
#include "spectrum/restore/restore.h"
#include "spectrum/ui/gui.h"
#include "spectrum/ui/board_view.h"
#include "spectrum/ui/layout.h"
#include "spectrum/ui/render.h"
#include "spectrum/ui/presentation.h"
#include "spectrum/ui/info_panel.h"
#include "spectrum/config/session.h"
#include "spectrum/config/setup_menu.h"
#include "spectrum/ui/setup.h"
#include "spectrum/app/setup_ports.h"
#include "spectrum/session/state.h"
#include "spectrum/session/transitions.h"
#include "spectrum/session/direct.h"
#include "spectrum/session/event.h"
#include "spectrum/session/mqtt.h"
#include "spectrum/session/mqtt_wire.h"
#include "spectrum/session/outgoing.h"
#include "spectrum/session/ping.h"
#include "spectrum/session/poll.h"
#include "spectrum/transport/link.h"
#include "spectrum/platform/platform.h"
#include "spectrum/platform/input.h"
#include "spectrum/lowram_map.h"
#include "spectrum/platform/net_runtime.h"
#include "spectrum/platform/audio.h"
#include "spectrum/platform/text.h"
#include "spectrum/render_status.h"
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
#include "spectrum/update/update_shared.h"
#endif
#include "common/protocol/game_protocol.h"
#include "common/protocol/mqtt_session_protocol.h"
#include "common/savegame/journal.h"
#include "common/savegame/savegame_format.h"
#include "common/ui_messages.h"

#include <stddef.h>
#include <string.h>

#ifdef NETCHESSZX_FIXED_LOW_RAM
__at(NETCHESSZX_LOWRAM_TURN_STATS_ADDR)
#endif
uint8_t spectrum_game_stats[TURN_STATS_SIZE];
/* ABOUT reads this byte without touching the live timing undo backup. */
typedef char game_stats_over_offset[
    offsetof(netchesszx_session_state_t, game_over) == 12u ? 1 : -1];
#ifdef NETCHESSZX_HOST_SESSION_TEST
static const char *spectrum_game_stats_result;
#endif

uint8_t netchesszx_asm_mqtt_strlen8(const char *text) NETCHESSZX_FASTCALL;
uint8_t netchesszx_setup_nav_key_alias(uint8_t key) NETCHESSZX_FASTCALL;
#ifdef NETCHESSZX_HOST_SESSION_TEST
static uint8_t netchesszx_confirm_key_alias(uint8_t key)
{
    if (key == 13u || key == ' ') {
        return 'y';
    }
    return key == 0x8au ? 'n' : key;
}
#else
uint8_t netchesszx_confirm_key_alias(uint8_t key) NETCHESSZX_FASTCALL;
#endif
#if defined(NETCHESSZX_JOURNAL_HOOK) && !defined(NETCHESSZX_HOST_SESSION_TEST)
void spectrum_journal_after_move(const char *move) NETCHESSZX_FASTCALL;
void spectrum_journal_after_takeback(void);
void spectrum_journal_notify(void);
#else
#define spectrum_journal_after_move(move) ((void)(move))
#define spectrum_journal_after_takeback() ((void)0)
#define spectrum_journal_notify() ((void)0)
#endif
#ifdef NETCHESSZX_JOURNAL_HOOK
/* History switches for the next append; see asm/spectrum/journal.asm. */
extern uint8_t spectrum_journal_fd;
extern uint8_t spectrum_journal_pend;
extern uint8_t spectrum_journal_warning;
extern const char spectrum_journal_warning_text[];
/* STJ2 INFO (asm/spectrum/journal.asm): byte 32 of the staged block is set
   by a validated STJ2 LOAD; arm adopts it, or starts an empty INFO that the
   next RECOVERY checkpoint fills. */
extern uint8_t spectrum_stj_info_load[33];
void spectrum_stj_info_arm(void);
void spectrum_stj_info_clear(void);
/* Appends a whole STJ2 note record; nonzero once it is on the card. */
uint8_t spectrum_journal_note(char *record) NETCHESSZX_FASTCALL;
/* An empty history from the next append on. */
void spectrum_journal_new_game(void);
#define spectrum_journal_arm_load() do { \
    spectrum_journal_pend |= 0x80u; spectrum_journal_warning = 0u; \
    spectrum_stj_info_arm(); \
} while (0)
#define spectrum_journal_remote_restore() do { \
    spectrum_journal_pend = 0xc0u; spectrum_stj_info_clear(); \
} while (0)
#define spectrum_journal_unstage_info() (spectrum_stj_info_load[32] = 0u)
#else
#define spectrum_journal_unstage_info() ((void)0)
#define spectrum_journal_new_game() ((void)0)
#define spectrum_journal_arm_load() ((void)0)
#define spectrum_journal_remote_restore() ((void)0)
#endif


#define KEY_UP 0x81u
#define KEY_DOWN 0x82u
#define KEY_LEFT 0x83u
#define KEY_RIGHT 0x84u
#define KEY_HOME 0x88u
#define KEY_END 0x89u
#define KEY_CANCEL 0x8au
#define NO_SQUARE 0xffu
#define LOCAL_KEY_OK 1u
#define LOCAL_KEY_CHAT_SENT 2u
#define LOCAL_CHAT_TEXT_MAX NETCHESSZX_CHAT_MESSAGE_TEXT_MAX
#define LOCAL_INPUT_MAX LOCAL_CHAT_TEXT_MAX
#define INPUT_HISTORY_SIZE 2u
#define INPUT_HISTORY_TEXT_MAX 31u
#define STATUS_PHASE_CONNECTION_SETUP 0u
#define STATUS_PHASE_GAME_SETUP 1u
#define STATUS_PHASE_CONNECTING 2u
#define STATUS_PHASE_CONNECTED 3u
#define STATUS_PHASE_GAME 4u
#define INPUT_HISTORY_NONE 0xffu
#define CONFIRM_DISCONNECT 1u
#define CONFIRM_FILE_ERASE 10u
/* A typed note waits in local_input for the answer. */
#define CONFIRM_NOTE_SAVE 12u
#define CONFIRM_FILE_OVERWRITE 13u

#ifdef NETCHESSZX_HOST_SESSION_TEST
static char session_test_local_input[NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE];
static char session_test_input_history[NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE];
#define local_input session_test_local_input
#define input_history session_test_input_history
void netchesszx_host_session_observe_move_result(const char *notation);
#define HOST_SESSION_OBSERVE_MOVE_RESULT(notation) \
    netchesszx_host_session_observe_move_result(notation)
void netchesszx_host_session_observe_move_rejection(const char *reason);
#define HOST_SESSION_OBSERVE_MOVE_REJECTION(reason) \
    netchesszx_host_session_observe_move_rejection(reason)
/* A remote MOVE is delivered when the board commits it, before its ACK;
   the log, flash and journal/checkpoint I/O follow that ACK. */
void netchesszx_host_session_observe_remote_move(const char *move);
#define HOST_SESSION_OBSERVE_REMOTE_MOVE(move) \
    netchesszx_host_session_observe_remote_move(move)
extern netchesszx_session_ping_t *netchesszx_host_session_ping;
#define HOST_SESSION_EXPOSE_PING(ping) \
    (netchesszx_host_session_ping = (ping))
#else
#define local_input ((char *)NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR)
#define input_history ((char *)NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR)
#define HOST_SESSION_OBSERVE_MOVE_RESULT(notation) ((void)0)
#define HOST_SESSION_OBSERVE_MOVE_REJECTION(reason) ((void)0)
#define HOST_SESSION_OBSERVE_REMOTE_MOVE(move) ((void)0)
#define HOST_SESSION_EXPOSE_PING(ping) ((void)0)
#endif
#if LOCAL_INPUT_MAX + 1u > NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE
#error "local input exceeds fixed low-RAM region"
#endif
#if INPUT_HISTORY_SIZE * (INPUT_HISTORY_TEXT_MAX + 1u) > NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE
#error "input history exceeds fixed low-RAM region"
#endif
#define input_history_slot(index) \
    (input_history + ((uint16_t)(index) * (INPUT_HISTORY_TEXT_MAX + 1u)))
#include "spectrum/ui/editor.h"
#ifdef NETCHESSZX_HOST_SESSION_TEST
uint8_t spectrum_editor_append_hot(uint8_t key)
{
    if (key < 32u || key >= 127u || local_input_cursor != local_input_len) {
        return 0u;
    }
    if (local_input_len >= spectrum_editor_max_len()) {
        return 1u;
    }
    local_input[local_input_len++] = (char)key;
    local_input[local_input_len] = '\0';
    local_input_cursor = local_input_len;
    input_history_pos = INPUT_HISTORY_NONE;
    return 1u;
}
#endif
static uint8_t confirm_action;
/* Bit 0 asks to leave for Setup. Bit 2 is COMPUTER_ACTIVE(): session/outgoing.c
   and SAVELOAD read it too, and the UART guards need it until computer_play()
   has given the cold RAM back. Bit 3 opens the CPU browser in LOAD mode
   instead of SAVE. */
uint8_t setup_restart_requested;
#define SETUP_LINK_OFFLINE_BIT 0x02u
#define CPU_FILEUI_LOAD_BIT 0x08u
#if (defined(NETCHESSZX_CLASSIC_BOOT) || defined(NETCHESSZX_SPECTRANEXT) || \
     defined(NETCHESSZX_NEXT_BANKING)) && \
    !defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_HOST_SESSION_TEST)
#define APP_COMPUTER 1
#define COMPUTER_ACTIVE() (setup_restart_requested & 4u)
#else
#define APP_COMPUTER 0
#define COMPUTER_ACTIVE() 0u
#endif
#ifdef NETCHESSZX_RECOVERY
#define RECOVERY_WARNING 0x02u
#define RECOVERY_NOTICE_PENDING 0x08u
/* Host-only resume offer, raised when the peer becomes ready. */
#define CONFIRM_RESUME 11u
static uint8_t recovery_state;
#endif
#include "spectrum/ui/interaction.h"
#include "spectrum/app/ux_ports.h"
static uint8_t hints_selected_row = NO_SQUARE;
static uint8_t hints_selected_col = NO_SQUARE;
static uint8_t local_turn;
spectrum_board_undo_t spectrum_stats_undo;
static uint16_t takeback_snapshot_ply;
static uint8_t takeback_snapshot_local;
/* The session control and confirmation ASM read these as a byte, a word
   and a byte. */
typedef char session_control_port_width_check[
    sizeof(confirm_action) == 1u && sizeof(takeback_snapshot_ply) == 2u &&
    sizeof(takeback_snapshot_local) == 1u ? 1 : -1];
/* Game-defined position state (GAME_STATE_* ports), live and as saved
   with the takeback snapshot. */
static uint8_t takeback_snapshot_check_state;
static uint8_t game_check_state;
/* Low bits are the UI phase; high bits hold optional MACH peer identity. */
static uint8_t status_phase_current;

static void session_send_mach(void);

/* Restore, application config, and Setup are mutually exclusive phases. The
   CONFIG overlay may overwrite Setup while saving; Setup then reconstructs
   itself from the committed globals before the next render. */
typedef union {
    /* SAVE leaves its six-character name stamp after the payload. */
    char restore_b64[NETCHESSZX_SAVE_WIRE_B64_SIZE + 6u];
    spectrum_board_snapshot_t restore_snapshot;
#ifdef NETCHESSZX_HOST_SESSION_TEST
    spectrum_setup_view_t setup;
#else
    uint8_t setup[SPECTRUM_SETUP_WORKSPACE_SIZE];
#endif
    uint8_t config_record[SPECTRUM_CONFIG_RECORD_SIZE];
} app_workspace_t;

#if defined(NETCHESSZX_SPECTRANEXT) && defined(NETCHESSZX_FIXED_LOW_RAM)
/* Spectranext's stack gap is its binding limit: keep these bytes in the dead
   boot stage, which main() clears after the assets load. */
__at(NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_ADDR) app_workspace_t app_workspace;
typedef char app_workspace_stage_check[
    sizeof(app_workspace_t) == NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_SIZE ? 1 : -1];
#elif defined(NETCHESSZX_CLASSIC_BOOT) && defined(NETCHESSZX_SDCC_IY) && \
    !defined(NETCHESSZX_HOST_TEST)
/* Above the IM2 table (overlay_loader.asm DEFS 67); the capsule zeroes it.
   Host tests that set CLASSIC_BOOT keep their own, wider, definition. */
extern app_workspace_t app_workspace;
typedef char app_workspace_high_check[sizeof(app_workspace_t) == 67u ? 1 : -1];
#else
app_workspace_t app_workspace;
#endif

#ifndef NETCHESSZX_HOST_SESSION_TEST
typedef char app_workspace_size_check[
    sizeof(app_workspace_t) == sizeof(spectrum_board_snapshot_t) ? 1 : -1];
typedef char app_config_record_size_check[
    sizeof(app_workspace_t) >= SPECTRUM_CONFIG_RECORD_SIZE ? 1 : -1];
#endif

#define restore_b64_pending app_workspace.restore_b64
#define restore_snapshot app_workspace.restore_snapshot
#define setup_config_record app_workspace.config_record

/* User-facing notice strings (<= 28 chars). Transport-agnostic and framed as
   PLAYER (local) vs OPPONENT (remote); never device identity or role-specific
   host/peer wording. Sentence case, with CAPS reserved for critical events. */
#ifndef APP_COLD_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && defined(NETCHESSZX_FIXED_LOW_RAM)
#define APP_COLD_ASM 1
#else
#define APP_COLD_ASM 0
#endif
#endif

#if defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
extern const char msg_connect_failed[];
extern const char msg_preflight_failed[];
extern const char msg_retrying[];
#else
static const char msg_connect_failed[] = NETCHESSZX_UI_ERROR_CONNECTION_FAILED;
#if APP_COLD_ASM
extern const char msg_preflight_failed[];
#else
static const char msg_preflight_failed[] = NETCHESSZX_UI_ERROR_PREFLIGHT;
#endif
#endif
const char spectrum_app_overlay_load_error[] = NETCHESSZX_UI_ERROR_OVERLAY_LOAD;
static const char msg_connection_lost[] = NETCHESSZX_UI_ERROR_CONNECTION_LOST;
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
/* The next "opponent lost" teardown's notice: a BOARD change that could not
   load (SESSION_APP_BOARD_LOST) names that cause instead. */
static const char *disconnect_message = msg_connection_lost;
#endif
static const char msg_host_busy[] = NETCHESSZX_UI_SPECTRUM_ERROR_HOST_BUSY;
#include "spectrum/app/game_ports.inc"
static const char command_resign[] = "/resign";
static const char command_draw[] = "/draw";
static const char command_takeback[] = "/takeback";
#ifdef NETCHESSZX_JOURNAL_HOOK
/* "/comment text" stores a private note, "/comment" deletes this ply's. */
static const char command_comment[] = "/comment";
/* The typed word and the NOTE prompt leave the note at one offset. */
typedef char command_comment_check[
    sizeof(command_comment) == SPECTRUM_EDITOR_NOTE_PROMPT_LEN ? 1 : -1];
#endif
static const char msg_draw_agreed[] = NETCHESSZX_UI_EVENT_DRAW_AGREED;
static const char msg_resignation_lost[] = NETCHESSZX_UI_EVENT_RESIGNATION_LOST;
static const char msg_opponent_resign[] = NETCHESSZX_UI_EVENT_OPPONENT_RESIGN;
#if !(defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_HOST_TEST) && \
      !defined(NETCHESSZX_HOST_SESSION_TEST)) && !APP_COLD_ASM
static const char msg_retrying[] = "RETRYING...";
#endif
static const char msg_control_cancelled[] = " cancelled: no response";
static const char msg_control_expired[] = " request withdrawn";
static const char msg_load_cancelled[] = "Load cancelled";
static const char *preflight_retry_msg;

static void handle_opponent_disconnected(void);
static void handle_opponent_disconnected_with(const char *message);
static void mqtt_peer_disconnected_wait(void);
static void end_game_over(const char *message);
static void local_controls_reset(uint8_t is_local_turn) NETCHESSZX_FASTCALL;
static uint8_t tcp_required(uint8_t sent) __z88dk_fastcall;
static uint8_t session_tcp_send(const char *text) __z88dk_fastcall;
static uint8_t session_tcp_reply(const char *text) __z88dk_fastcall;
static uint8_t session_tcp_control_reply(const char *text) __z88dk_fastcall;
static uint8_t session_tcp_move_reply(uint8_t ack, uint16_t ply) NETCHESSZX_CALLEE;
static uint8_t send_takeback_wire(uint16_t ply);
static uint8_t send_move_wire(uint16_t ply, const char *move);
static uint8_t restore_transfer_pending(void);
static uint8_t restore_cancel_pending_request(void);
static void disconnect_to_setup(void);
static uint8_t local_save_game(const char *name) NETCHESSZX_FASTCALL;
#ifdef NETCHESSZX_RECOVERY
static void recovery_checkpoint(void);
#else
#define recovery_checkpoint() ((void)0)
#endif
static uint8_t local_action_ready(void);
static uint8_t game_start_local(uint8_t start_key);
static uint8_t send_local_move(const char *move);
static void about_restore_full_board(void);

#ifndef APP_SUBMIT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define APP_SUBMIT_ASM 1
#else
#define APP_SUBMIT_ASM 0
#endif
#endif
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define APP_SHELL_ASM_DEFAULT 1
#else
#define APP_SHELL_ASM_DEFAULT 0
#endif
#ifndef APP_KEY_ASM
#define APP_KEY_ASM APP_SHELL_ASM_DEFAULT
#endif
#ifndef APP_LOOP_ASM
#define APP_LOOP_ASM APP_SHELL_ASM_DEFAULT
#endif
#ifndef APP_WAIT_ASM
#define APP_WAIT_ASM APP_SHELL_ASM_DEFAULT
#endif

#if APP_WAIT_ASM
typedef char app_wait_keys_check[
    NETCHESSZX_TIME_RTC == 127 && SETUP_LINK_OFFLINE_BIT == 2u && KEY_CANCEL == 0x8au ? 1 : -1];
#endif
#if APP_COLD_ASM
#ifdef NETCHESSZX_NEXT_BANKING
#define APP_COLD_PEER_NAME_ADDR 0x3f3b
#else
#define APP_COLD_PEER_NAME_ADDR 0x65ea
#endif
#ifdef NETCHESSZX_SPECTRANEXT
#define APP_COLD_SETUP_LOBBY_ADDR 0x62a6
#define APP_COLD_LINK_MATCH_ADDR 0x5bd7
#define APP_COLD_MATCH_CODE_ON_ADDR 0x5bfb
#endif
typedef char app_cold_asm_check[
    APP_COLD_PEER_NAME_ADDR == NETCHESSZX_LOWRAM_PEER_NAME_ADDR &&
#ifdef NETCHESSZX_SPECTRANEXT
    APP_COLD_SETUP_LOBBY_ADDR == NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_ADDR &&
    APP_COLD_LINK_MATCH_ADDR == NETCHESSZX_LOWRAM_SPXN_LINK_MATCH_ADDR &&
    APP_COLD_MATCH_CODE_ON_ADDR == NETCHESSZX_LOWRAM_SPXN_MATCH_CODE_ON_ADDR &&
    offsetof(spectrum_setup_view_t, visible_mask) == 17u &&
    offsetof(spectrum_setup_view_t, choice) + SETUP_CHOICE_ROLE == 0u &&
    SETUP_ROW_LINK_SECOND == 2u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u &&
#endif
    NETCHESSZX_TIME_RTC == 127 &&
    SETUP_LINK_OFFLINE_BIT == 2u &&
    NETCHESSZX_PIECE_SET_STD == 0u &&
    SPECTRUM_LINK_PREFLIGHT_OK == 1u &&
    SPECTRUM_LINK_PREFLIGHT_RETRYING == 2u &&
    SPECTRUM_LINK_PREFLIGHT_OVL_FAIL == 3u &&
    SPECTRUM_CONFIG_STATE_SAVED == 3u &&
    SPECTRUM_CONFIG_STATE_INVALID == 4u &&
    SPECTRUM_CONFIG_STATE_IO == 5u &&
    STATUS_PHASE_GAME_SETUP == 1u &&
    SETUP_GAME_COMPUTER == 0x4000u &&
    CONFIRM_NONE == 0u &&
    AUDIO_CUE_LOST == 7u &&
    offsetof(spectrum_setup_view_t, defined_mask) == 15u &&
    offsetof(spectrum_setup_view_t, config_dirty) == 33u &&
    sizeof(netchesszx_board_theme_index) == 1u &&
    sizeof(netchesszx_piece_set_index) == 1u &&
    sizeof(netchesszx_movement_hints) == 1u &&
    sizeof(netchesszx_audio_mute) == 1u &&
    sizeof(netchesszx_timezone) == 1u &&
    sizeof(netchesszx_timezone_last) == 1u &&
    sizeof(netchesszx_rtc_available) == 1u &&
    sizeof(setup_restart_requested) == 1u &&
    sizeof(confirm_action) == 1u &&
    sizeof(local_turn) == 1u &&
    sizeof(preflight_retry_msg) == 2u &&
#ifdef NETCHESSZX_BOARD_3D
    sizeof(spectrum_next_3d_start_view) == 1u &&
#endif
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_CONFIG_INVALID,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x012cu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_CONFIG_IO,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x012eu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SETUP_KEYS,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0033u ? 1 : -1];
#endif
#ifndef APP_STATUS_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define APP_STATUS_ASM 1
#else
#define APP_STATUS_ASM 0
#endif
#endif
#ifndef APP_FILE_KEYS_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && \
    !(defined(APP_SUBMIT_ASM) && !APP_SUBMIT_ASM)
#define APP_FILE_KEYS_ASM 1
#else
#define APP_FILE_KEYS_ASM 0
#endif
#endif
#ifndef APP_SAVELOAD_ASM
#if APP_SHELL_ASM_DEFAULT && !(defined(APP_SUBMIT_ASM) && !APP_SUBMIT_ASM) && \
    (APP_KEY_ASM || APP_LOOP_ASM)
#define APP_SAVELOAD_ASM 1
#else
#define APP_SAVELOAD_ASM 0
#endif
#endif
#if APP_SAVELOAD_ASM
typedef char app_saveload_asm_check[
    sizeof(const char *) == 2u &&
    sizeof(confirm_action) == 1u &&
    sizeof(local_turn) == 1u &&
    sizeof(game_check_state) == 1u &&
    CONFIRM_NONE == 0u &&
    CPU_FILEUI_LOAD_BIT == 8u &&
    STATUS_PHASE_GAME == 4u &&
    TURN_STATS_UNDO == 19u && TURN_STATS_UNDO + 2u <= TURN_STATS_SIZE &&
    NETCHESSZX_SAVE_FLAG_ACTIVE == 1u &&
    NETCHESSZX_SAVE_FLAG_GAME_OVER == 2u &&
    offsetof(netchesszx_save_meta_t, ply) == 0u &&
    offsetof(netchesszx_save_meta_t, flags) == 2u &&
    offsetof(netchesszx_save_meta_t, timers) == 5u &&
    ('W' | NETCHESSZX_CHAT_EVENT_SIDE_FLAG) == 0xd7 &&
    ('B' | NETCHESSZX_CHAT_EVENT_SIDE_FLAG) == 0xc2 ? 1 : -1];
#endif
#ifndef APP_LOW_ASM
#if APP_SHELL_ASM_DEFAULT && !(defined(APP_SUBMIT_ASM) && !APP_SUBMIT_ASM) && \
    (APP_KEY_ASM || APP_LOOP_ASM)
#define APP_LOW_ASM 1
#else
#define APP_LOW_ASM 0
#endif
#endif
#if APP_LOW_ASM
typedef char app_low_asm_check[
    NO_SQUARE == 0xffu &&
    sizeof(hints_selected_row) == 1u &&
    sizeof(hints_selected_col) == 1u &&
    sizeof(netchesszx_movement_hints) == 1u &&
    sizeof(netchesszx_hinted_rows) == 8u &&
    sizeof(local_turn) == 1u &&
    sizeof(takeback_snapshot_local) == 1u &&
    sizeof(netchesszx_save_meta_t) == 11u &&
    offsetof(netchesszx_save_meta_t, host_color) == 3u &&
    CONTROL_IS_CANCEL(0x80u) && !CONTROL_IS_CANCEL(0x7fu) &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SAVE_OK,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x001bu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SAVE_FAIL,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x011du &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_FAIL,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x011eu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESET_WAIT,
                          SPECTRUM_GUI_MSG_KIND_WAIT) == 0x020du &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_WAITING_APPROVAL,
                          SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0221u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_TURN,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0006u &&
    CONFIRM_NONE == 0u &&
    CONFIRM_DISCONNECT == 1u &&
    CONFIRM_RESET_SEND == 2u &&
    CONFIRM_RESTART_GAME == 4u &&
    sizeof(confirm_action) == 1u &&
    SPECTRUM_EDITOR_NOTE == 3u &&
    SPECTRUM_FILEUI_ACT_NONE == 0u &&
    SPECTRUM_FILEUI_ACT_IO == 0xfeu &&
    SPECTRUM_FILEUI_ACT_FAIL == 0xffu &&
    SPECTRUM_GUI_MSG_GAME_NOT_STARTED == 7u &&
    SPECTRUM_GUI_MSG_DISCONNECT_CONFIRM == 8u &&
    SPECTRUM_GUI_MSG_RESET_CONFIRM == 9u &&
    SPECTRUM_GUI_MSG_RESET_WAIT == 13u &&
    SPECTRUM_GUI_MSG_HINTS_OFF == 48u &&
    SPECTRUM_GUI_MSG_LEAVE_CONFIRM == 65u &&
    SPECTRUM_GUI_MSG_KIND_INFO == 0u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_GAME_NOT_STARTED,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0107u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESET_WAIT,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x010du &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_HINTS_OFF,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0030u &&
#ifdef NETCHESSZX_RECOVERY
    RECOVERY_WARNING == 0x02u && RECOVERY_NOTICE_PENDING == 0x08u &&
    sizeof(recovery_state) == 1u &&
#endif
#ifdef NETCHESSZX_JOURNAL_HOOK
    SPECTRUM_SAVELOAD_ERR_NEWER == 5u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NEWER_SAVE_VERSION,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0137u &&
#endif
    1 ? 1 : -1];
#endif

#if defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT) || \
    defined(NETCHESSZX_HOST_SESSION_TEST)
#define clock_sync_run spectrum_link_sync_time
#else
static uint8_t clock_sync_run(void);
#endif
#if APP_COMPUTER
static uint8_t computer_calm;
#endif
/* Classic's snapshot applies return 0 when BOARD could not load, with the
   board, ply and history unchanged; elsewhere BOARD always loads and they
   return nothing (SESSION_APP_BOARD_APPLY). */
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
#define BOARD_APPLY_RESULT uint8_t
#define BOARD_APPLIED 1u
#else
#define BOARD_APPLY_RESULT void
#define BOARD_APPLIED
#endif

static void notify_control_timeout(uint8_t kind) __z88dk_fastcall;
static void wait_after_notice(void);
static BOARD_APPLY_RESULT apply_takeback_snapshot(void);
static uint8_t send_busy_move_reply(const char *ply, uint8_t control);
static void status_show_endpoint(void);
static void clear_disconnected_session_state(void);
static void disconnect_to_setup(void);
static void ready_notice(uint8_t message) NETCHESSZX_FASTCALL;
#if APP_COMPUTER
static uint8_t session_computer_reply(void);
#endif
static uint8_t game_start_local(uint8_t start_key);
static uint8_t send_local_move(const char *move);
static uint8_t local_action_ready(void);
static uint8_t restore_transfer_pending(void);
static uint8_t restore_cancel_pending_request(void);
static uint8_t session_busy(void);
static void session_confirm_prompt(uint16_t kind_msg) NETCHESSZX_FASTCALL;
static void session_game_over_idle(void);
static uint8_t session_accept_confirm(void);
static uint8_t session_reject_confirm(void);
static uint8_t session_control_handle_event(netchesszx_session_event_t event,
                                            char *payload);

void notify_info(const char *text) NETCHESSZX_FASTCALL
{
    /* Existing application entry bindings and phase-shared CONFIG buffer. */
#ifndef NETCHESSZX_HOST_SESSION_TEST
#asm
    EXTERN _netchesszx_config_save_overlay
    PUBLIC _spectrum_setup_save_config
    defc _spectrum_setup_save_config = _netchesszx_config_save_overlay
    PUBLIC _setup_config_record
    defc _setup_config_record = _app_workspace
    PUBLIC _NETCHESS_PROTO_GAME_START
    defc _NETCHESS_PROTO_GAME_START = _msg_ack_game_start + 4
#endasm
#endif
    spectrum_gui_notify(text, 0u);
}

void notify_error(const char *text) NETCHESSZX_FASTCALL
{
    spectrum_gui_notify(text, 1u);
}

#define notify_info_msg(id) \
    spectrum_gui_notify_msg(SPECTRUM_GUI_MSG_PACK((id), SPECTRUM_GUI_MSG_KIND_INFO))
#define notify_error_msg(id) \
    spectrum_gui_notify_msg(SPECTRUM_GUI_MSG_PACK((id), SPECTRUM_GUI_MSG_KIND_ERROR))
#define notify_wait_msg(id) \
    spectrum_gui_notify_msg(SPECTRUM_GUI_MSG_PACK((id), SPECTRUM_GUI_MSG_KIND_WAIT))
#define notify_success_msg(id) \
    spectrum_gui_notify_msg(SPECTRUM_GUI_MSG_PACK((id), SPECTRUM_GUI_MSG_KIND_SUCCESS))
static void notify_wait_opponent(void)
{
    notify_wait_msg(SPECTRUM_GUI_MSG_WAITING_OPPONENT);
}


static void notify_wait_opponent_ack(void)
{
    if (COMPUTER_ACTIVE()) {
        return;
    }
    notify_wait_msg(SPECTRUM_GUI_MSG_RESET_WAIT);
}

/* A move the player just tried: no sound, the player is at the keys. */
static void notify_local_move_rejected(void)
{
    spectrum_gui_notify_msg(SPECTRUM_GUI_MSG_PACK(
        SPECTRUM_GUI_MSG_MOVE_REJECTED, SPECTRUM_GUI_MSG_KIND_ERROR_BRIEF));
}

/* The peer refused our move (NACK) or sent one the board refuses. */
static void notify_move_rejected(void)
{
    spectrum_audio_cue(AUDIO_CUE_ERROR);
    notify_local_move_rejected();
}

static void status_show_phase(uint8_t phase) NETCHESSZX_FASTCALL
{
    status_phase_current = SPECTRUM_STATUS_WITH_PHASE(status_phase_current,
                                                      phase);
    if (!spectrum_gui_status_phase(status_phase_current)) {
        status_phase_current |= SPECTRUM_STATUS_STALE;
    }
}

/* status_refresh_game() as hand-written Z80 (APP_STATUS_ASM). Its C is the
   host-test path and the reference that
   tests/tools/test_c2asm_app_status_res.py compares the ASM with
   (APP_STATUS_ASM=0). The two arms share the signature line because
   tests/tools/test_classic_overlay_dispatch.py cuts the function out by its
   first line and compiles the text with gcc. The game-active test stays C:
   the ASM could read it only through a call, deeper than the C on that
   path. The rest reads the game ply through app_submit_game_ply(), defined
   under APP_SUBMIT_ASM after this point (so only a -D can turn it off).
   GAME_TURN_LABEL_SHOW() is expanded as the C does: its label modes and
   check state are game tokens app.c may not name, so the vector pins them.
   status_show_phase() and its three wrappers stay C: each port would save
   under 15 bytes. turn_set_notice() and local_controls_reset() share one
   ASM body further down, under the same guard. */
#if APP_STATUS_ASM
/* The ASM below hard-codes these values. */
typedef char app_status_asm_check[
    SPECTRUM_STATUS_STALE == 0x80u && SPECTRUM_STATUS_PHASE_MASK == 0x07u &&
    STATUS_PHASE_GAME == 4u &&
    sizeof(status_phase_current) == 1u && sizeof(game_check_state) == 1u ? 1 : -1];

/* status_refresh_game() once the game is active. */
static void status_refresh_active(void) __naked
{
#asm
    ; A GAME phase already painted and not stale is not repainted.
    ld a,(_status_phase_current)
    and 0x87
    cp 4
    ld l,4
    call nz,_status_show_phase
    ; GAME_TURN_LABEL_SHOW: mode 2 in check, plus 1 when the ply is odd.
    call _app_submit_game_ply
    ld a,l
    and 1
    ld l,a
    ld a,(_game_check_state)
    dec a
    jr nz,ast_label
    set 1,l
ast_label:
    jp _spectrum_gui_set_turn_label
#endasm
}
#endif

static void status_refresh_game(void)
#if APP_STATUS_ASM
{
    if (netchesszx_session_view()->game_status_active) {
        status_refresh_active();
    }
}
#else
{
    if (!netchesszx_session_view()->game_status_active) {
        return;
    }
    /* A recorded GAME phase is already on the status row: every other row
       writer either repaints the recorded phase or is followed by a phase
       change. Skipping the identical repaint saves a Classic STATUS overlay
       load on every ply; a paint whose overlay failed to load is retried. */
    if ((status_phase_current &
         (SPECTRUM_STATUS_STALE | SPECTRUM_STATUS_PHASE_MASK)) !=
        STATUS_PHASE_GAME) {
        status_show_phase(STATUS_PHASE_GAME);
    }
    GAME_TURN_LABEL_SHOW();
}
#endif

static void pending_local_clear(void)
{
    netchesszx_session_pending_move_clear();
}

static void takeback_clear(void)
{
    takeback_snapshot_ply = 0u;
    takeback_snapshot_local = 0u;
    netchesszx_session_takeback_history_clear();
}

static void pending_takeback_clear(void)
{
    pending_local_clear();
    takeback_clear();
}

/* The peer's move; a local one sets takeback_snapshot_local afterwards. */
static void takeback_snapshot_save(uint16_t ply) NETCHESSZX_FASTCALL
{
    takeback_snapshot_ply = ply;
    takeback_snapshot_local = 0u;
    takeback_snapshot_check_state = game_check_state;
    netchesszx_session_new_move_committed();
}

/* The local player's color at the bottom of the board. */
static void board_view_local(void);

static void restore_about_full_board_if_visible(void)
{
    if (spectrum_gui_about_visible()) {
        about_restore_full_board();
    } else if (!spectrum_gui_side_panels_visible()) {
        spectrum_help_close();
        spectrum_gui_restore_side_panels();
    }
}

static void reset_board_moves_chat(void);

#define nav_key_alias netchesszx_setup_nav_key_alias

static void suppress_current_key(void)
{
    spectrum_input_flush_until_release();
}

static void suppress_key_until_release(uint8_t key) NETCHESSZX_FASTCALL;

#ifdef NETCHESSZX_HOST_SESSION_TEST
uint8_t spectrum_setup_save_config(void) { return 1u; }
#endif

#define FILEUI_CLOSE_KEY 0x8au

/* Erase the source first. A failed or cancelled erase keeps its favourite.
   The selected name is valid until the browser refreshes its scratch area. */
#if !APP_LOW_ASM
static uint8_t fileui_erase_selected(void)
{
    uint8_t cleaned;
    if (!spectrum_saveload_erase(spectrum_fileui_selected_name())) {
        return SPECTRUM_FILEUI_ACT_IO;
    }
    cleaned = spectrum_fileui_erase_completed();
    if (!spectrum_fileui_rerender()) {
        return SPECTRUM_FILEUI_ACT_FAIL;
    }
    return cleaned ? SPECTRUM_FILEUI_ACT_NONE : SPECTRUM_FILEUI_ACT_IO;
}
#else
static uint8_t fileui_erase_selected(void) __naked
{
#asm
    call _spectrum_fileui_selected_name
    call _spectrum_saveload_erase
    ld a,l
    or a
    jr z,fes_io
    call _spectrum_fileui_erase_completed
    push hl
    call _spectrum_fileui_rerender
    pop de
    ld a,l
    or a
    ld l,0xff               ; SPECTRUM_FILEUI_ACT_FAIL
    ret z
    ld a,e
    or a
    ld l,0                  ; SPECTRUM_FILEUI_ACT_NONE
    ret nz
fes_io:
    ld l,0xfe               ; SPECTRUM_FILEUI_ACT_IO
    ret
#endasm
}
#endif

static void fileui_io_error(void)
{
    notify_error_msg(SPECTRUM_GUI_MSG_FILE_IO_FAILED);
}

/* setup_review_key(), the FILE keys with their save and prompt, and
   note_store() as hand-written Z80 (APP_FILE_KEYS_ASM). Their C (the other arm) is the host-test path and
   the reference that
   tests/tools/test_c2asm_app_file_keys_res.py compares the ASM with
   (APP_FILE_KEYS_ASM=0). setup_review_key() shares the erase prompt of
   fileui_process_key(). note_store() reads the game state through the
   app_submit_game_active() view and session_fact_game_over(): APP_SUBMIT_ASM
   is set after this point, so only a -D can turn it off. */
#if APP_FILE_KEYS_ASM
/* The ASM of setup_review_key() and fileui_process_key() hard-codes these. */
typedef char app_file_keys_check[
    sizeof(confirm_action) == 1u && CONFIRM_FILE_ERASE == 10u &&
    CONFIRM_FILE_OVERWRITE == 13u && SPECTRUM_FILEUI_ACT_OVERWRITE == 4u &&
    CPU_FILEUI_LOAD_BIT == 8u &&
    CONFIRM_NONE == 0u && FILEUI_CLOSE_KEY == 0x8au &&
    SPECTRUM_GUI_KEY_MENU == 0x90u && SPECTRUM_GUI_KEY_MENU_FILE == 0x91u &&
    SPECTRUM_FILEUI_ACT_NONE == 0u && SPECTRUM_FILEUI_ACT_LOAD == 1u &&
    SPECTRUM_FILEUI_ACT_SAVE == 2u && SPECTRUM_FILEUI_ACT_ERASE == 3u &&
    SPECTRUM_FILEUI_ACT_IO == 0xfeu && SPECTRUM_FILEUI_ACT_FAIL == 0xffu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SELECT_OPTIONS,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0002u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SETUP_KEYS,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0033u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_ERASE_CONFIRM,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x012du ? 1 : -1];
#endif

static uint8_t input_has_text(const char *text) NETCHESSZX_FASTCALL
{
    while (*text != '\0') {
        if (*text != ' ') {
            return 1u;
        }
        ++text;
    }
    return 0u;
}

static void edit_stop_clear(void)
{
    netchesszx_input_edit_stop_clear_overlay();
}


uint8_t spectrum_ux_can_navigate(void)
{
    if ((COMPUTER_ACTIVE() || netchesszx_session_active_peer_ready()) &&
        netchesszx_session_view()->pending_local_ply == 0u &&
        !spectrum_gui_about_visible()) {
        return local_turn;
    }
    return 0u;
}

uint8_t spectrum_ux_local_turn(void) { return local_turn; }
uint16_t spectrum_ux_move_pending(void)
{
    return netchesszx_session_view()->pending_local_ply;
}
#include "spectrum/app/game_ux.inc"

typedef char spectrum_ux_move_results_match[
    UX_MOVE_FAILED == LOCAL_MOVE_NET_FAIL &&
    UX_MOVE_REJECTED == LOCAL_MOVE_REJECTED &&
    UX_MOVE_ACCEPTED == LOCAL_MOVE_SENT ? 1 : -1];

#if !APP_LOW_ASM
void movement_hints_clear(void)
{
    uint8_t row;
    uint8_t has_hints = 0u;

    for (row = 0u; row < 8u; ++row) {
        if (netchesszx_hinted_rows[row] != 0u) {
            has_hints = 1u;
            break;
        }
    }
    if (has_hints) {
        spectrum_board_clear_legal_hints();
    }
    hints_selected_row = NO_SQUARE;
    hints_selected_col = NO_SQUARE;
}

void movement_hints_show(uint16_t square) NETCHESSZX_FASTCALL
{
    uint8_t row = (uint8_t)square;
    uint8_t col = (uint8_t)(square >> 8);
    if (netchesszx_movement_hints == 0u ||
        local_turn == 0u || netchesszx_session_view()->pending_local_ply != 0u) {
        return;
    }
    if (hints_selected_row == row && hints_selected_col == col) {
        return;
    }
    spectrum_board_show_legal_hints(row, col);
    hints_selected_row = row;
    hints_selected_col = col;
}
#else
void movement_hints_clear(void) __naked
{
#asm
    ld hl,_netchesszx_hinted_rows
    ld b,8
    xor a
mhc_scan:
    or (hl)
    inc hl
    djnz mhc_scan
    call nz,_spectrum_board_clear_legal_hints
    ld a,0xff
    ld (_hints_selected_row),a
    ld (_hints_selected_col),a
    ret
#endasm
}

void movement_hints_show(uint16_t square) NETCHESSZX_FASTCALL __naked
{
    (void)square;
#asm
    ld a,(_netchesszx_movement_hints)
    or a
    ret z
    ld a,(_local_turn)
    or a
    ret z
    push hl
    call _session_fact_pending_ply
    pop de
    ret nz
    ld a,(_hints_selected_row)
    cp e
    jr nz,mhs_show
    ld a,(_hints_selected_col)
    cp d
    ret z
mhs_show:
    push de
    push de
    call _spectrum_board_show_legal_hints
    pop af
    pop de
    ld a,e
    ld (_hints_selected_row),a
    ld a,d
    ld (_hints_selected_col),a
    ret
#endasm
}
#endif

static void cursor_sync_hints_and_show(void)
{
    cursor_request_hints();
    cursor_show();
}

static void input_stop_and_show_cursor(void)
{
    edit_stop_clear();
    cursor_show();
}

#if !APP_SAVELOAD_ASM
static void about_restore_game(void)
{
#if APP_COMPUTER
    setup_restart_requested &= (uint8_t)~CPU_FILEUI_LOAD_BIT;
#endif
    spectrum_presentation_restore_about(spectrum_board_cells());
    if (spectrum_editor_active) {
        netchesszx_input_edit_render_overlay();
    } else if (local_turn) {
        cursor_sync_hints_and_show();
    }
    suppress_current_key();
}
#else
static void about_restore_game(void) __naked
{
#asm
#if APP_COMPUTER
    ld hl,_setup_restart_requested
    res 3,(hl)
#endif
#ifdef NETCHESSZX_NEXT_BANKING
    call _spectrum_render_about_off
    call _spectrum_gui_restore_board_area
#else
    call _spectrum_gui_about_visible
    ld a,l
    cp 2
    jr c,arg_center
    call _spectrum_gui_restore_board_area
    jr arg_after
arg_center:
    call _spectrum_gui_restore_game_center
arg_after:
#endif
    ld a,(_spectrum_editor_active)
    or a
    jr z,arg_turn
    call _netchesszx_input_edit_render_overlay
    jr arg_done
arg_turn:
    ld a,(_local_turn)
    or a
    call nz,_cursor_sync_hints_and_show
arg_done:
    jp _suppress_current_key
#endasm
}
#endif

static void about_restore_full_board(void)
{
    spectrum_presentation_close_about();
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
    spectrum_gui_draw_board();
    status_show_phase(status_phase_current);
    spectrum_gui_restore_side_panels();
    if (spectrum_editor_active) {
        netchesszx_input_edit_render_overlay();
    }
}

#if !APP_LOW_ASM
static void game_stats_render(void)
{
    uint8_t rendered = spectrum_render_game_stats();

    spectrum_gui_show_board_page(3u);
    if (!rendered) {
        about_restore_game();
        if (confirm_action == CONFIRM_RESTART_GAME) {
            confirm_action = CONFIRM_NONE;
        }
        notify_error(spectrum_app_overlay_load_error);
    }
}

static void game_stats_refresh(void)
{
    if (spectrum_gui_about_visible() == 3u) {
        game_stats_render();
    }
}
#else
static void game_stats_render(void) __naked
{
#asm
    call _spectrum_render_game_stats
    push hl
    ld l,3
    call _spectrum_gui_show_board_page
    pop hl
    ld a,l
    or a
    ret nz
    call _about_restore_game
    ld a,(_confirm_action)
    sub 4                   ; CONFIRM_RESTART_GAME
    jr nz,gsr_notify
    ld (_confirm_action),a
gsr_notify:
    ld hl,_spectrum_app_overlay_load_error
    jp _notify_error
#endasm
}

static void game_stats_refresh(void) __naked
{
#asm
    call _spectrum_gui_about_visible
    ld a,l
    cp 3
    ret nz
    jr _game_stats_render
#endasm
}
#endif

/* TabOption calls resident callbacks after hiding its bar. */
void game_stats_open(void)
{
    if (!netchesszx_session_view()->game_status_active &&
        !netchesszx_session_view()->game_over) {
        notify_info_msg(SPECTRUM_GUI_MSG_GAME_NOT_STARTED);
        return;
    }
    restore_about_full_board_if_visible();
    cursor_hide();
    spectrum_presentation_hide_board();
    game_stats_render();
    suppress_current_key();
}

#if !APP_LOW_ASM
void help_open(void)
{
    if (!spectrum_help_open(0u)) {
        spectrum_gui_restore_side_panels();
        notify_error(spectrum_app_overlay_load_error);
        return;
    }
    suppress_current_key();
}

void about_open(void)
{
    spectrum_help_close();
    movement_hints_clear();
    spectrum_gui_clear_cursor_coords();
#ifdef NETCHESSZX_ULA_3D
    /* The About band covers the 3D board's window too. */
    spectrum_presentation_hide_board();
#endif
    if (!spectrum_gui_show_about()) {
        about_restore_game();
        notify_error(spectrum_app_overlay_load_error);
        return;
    }
    suppress_current_key();
}
#else
void help_open(void) __naked
{
#asm
    ld l,0
    call _spectrum_help_open
    ld a,l
    or a
    jp nz,_suppress_current_key
    call _spectrum_gui_restore_side_panels
    jp gsr_notify
#endasm
}

void about_open(void) __naked
{
#asm
    call _spectrum_help_close
    call _movement_hints_clear
    call _spectrum_gui_clear_cursor_coords
#ifdef NETCHESSZX_ULA_3D
#ifdef NETCHESSZX_NEXT_BANKING
    call _spectrum_next_sprites_hide_all
#else
    call _spectrum_board3d_suspend
#endif
#endif
    call _spectrum_gui_show_about
    ld a,l
    or a
    jp nz,_suppress_current_key
    call _about_restore_game
    jp gsr_notify
#endasm
}
#endif

/* turn_set_notice() and local_controls_reset() as one hand-written body
   (APP_STATUS_ASM); their C is the reference of
   tests/tools/test_c2asm_app_status_res.py. Each shares its signature line
   with its C, as status_refresh_game() does and for the same test. */
#if APP_STATUS_ASM
/* The ASM below hard-codes these values. */
typedef char app_turn_asm_check[
    GAME_CURSOR_HOME == 0x0406u && sizeof(local_turn) == 1u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_TURN,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0006u ? 1 : -1];
#endif

/* Low byte: the local player is to move. High byte: show the notice. */
#define TURN_NOTICE(is_local_turn, show_notice) \
    ((uint16_t)(uint8_t)(is_local_turn) | ((uint16_t)(uint8_t)(show_notice) << 8))
static void turn_set_notice(uint16_t turn) NETCHESSZX_FASTCALL
#if APP_STATUS_ASM
__naked
{
    (void)turn;
#asm
    ex de,hl                ; E = is_local_turn, D = show_notice
atn_set:
    push de
    call _cursor_hide
    pop de
    inc e
    dec e
    jr z,atn_remote
    push de
    call _cursor_reset_default_square
    ld hl,_local_turn
    ld (hl),1
    call _status_refresh_game
    pop de
    inc d
    dec d
    ld hl,atn_your_turn
    call nz,_notify_info
    jp _cursor_show
atn_remote:
    ; D = show the opponent notice after the status refresh.
    xor a
    ld (_local_turn),a
    push de
    call _status_refresh_game
    pop de
    inc d
    dec d
    ret z
    ld hl,0x0006            ; OPPONENT_TURN, info
    jp _spectrum_gui_notify_msg
atn_your_turn:
    DEFM NETCHESSZX_UI_PHASE_YOUR_TURN
    DEFB 0
#endasm
}
#else
{
    uint8_t show_notice = (uint8_t)(turn >> 8);

    cursor_hide();
    if ((uint8_t)turn) {
        cursor_reset_default_square();
        local_turn = 1u;
        status_refresh_game();
        if (show_notice) {
            notify_info(NETCHESSZX_UI_PHASE_YOUR_TURN);
        }
        cursor_show();
    } else {
        local_turn = 0u;
        status_refresh_game();
        if (show_notice) {
            notify_info_msg(SPECTRUM_GUI_MSG_OPPONENT_TURN);
        }
    }
}
#endif

static void local_controls_reset(uint8_t is_local_turn) NETCHESSZX_FASTCALL
#if APP_STATUS_ASM
__naked
{
    (void)is_local_turn;
#asm
    push hl
    call _edit_stop_clear
    call _spectrum_input_flush_until_release
    ld hl,0x0406            ; GAME_CURSOR_HOME
    call _cursor_home
    pop de                  ; E = is_local_turn
    ld d,1
    inc e
    dec e
    jr nz,atn_set           ; turn_set_notice(1, 1)
    ; The other side to move: refresh and notice only in an active game.
    ; status_refresh_game() tests it again, as it does under the C.
    call _app_submit_game_active
    ld d,l
    jr atn_remote
#endasm
}
#else
{
    edit_stop_clear();
    spectrum_input_flush_until_release();
    cursor_home(GAME_CURSOR_HOME);
    if (is_local_turn) {
        turn_set_notice(TURN_NOTICE(1u, 1u));
    } else {
        local_turn = 0u;
        if (netchesszx_session_view()->game_status_active) {
            status_refresh_game();
            notify_info_msg(SPECTRUM_GUI_MSG_OPPONENT_TURN);
        }
    }
}
#endif

static void suppress_key_until_release(uint8_t key) NETCHESSZX_FASTCALL
{
    spectrum_input_suppress_until_release(key);
}

/* Whether the side to move is the local player. */
#if !APP_LOW_ASM
static uint8_t local_turn_now(void)
{
    return netchesszx_session_has_local_turn(GAME_SIDE_TO_MOVE_IS_FIRST());
}
#else
static uint8_t local_turn_now(void) __naked
{
#asm
    call _app_submit_game_ply
    ld b,l
    call _session_fact_local_color
    sub 1                   ; C iff local player is White (0)
    sbc a,a                 ; 0xff if White else 0x00
    xor b
    and 1
    ld l,a
    ret
#endasm
}
#endif

static uint8_t saveload_flags(void)
{
    uint8_t flags = 0u;

    if (netchesszx_session_view()->game_status_active) {
        flags |= NETCHESSZX_SAVE_FLAG_ACTIVE;
    }
    if (netchesszx_session_view()->game_over) {
        flags |= NETCHESSZX_SAVE_FLAG_GAME_OVER;
    }
    GAME_SNAPSHOT_SAVE_STATE(flags);
    return flags;
}

#ifdef NETCHESSZX_RECOVERY
/* RECOVERY encodes the live position itself, so an applied snapshot is
   checkpointed as the board now stands. */
#if !APP_LOW_ASM
static void recovery_checkpoint(void)
{
    if (COMPUTER_ACTIVE()) {
        /* No checkpoint, but INFO takes the start date now, not at SAVE. */
        if (netchesszx_session_view()->game_ply == 0u) {
            (void)spectrum_recovery_capture(saveload_flags(),
                                            restore_b64_pending);
        }
        return;
    }
    if (!spectrum_recovery_capture(saveload_flags(), 0) &&
        !(recovery_state & RECOVERY_WARNING)) {
        recovery_state |= RECOVERY_WARNING | RECOVERY_NOTICE_PENDING;
    }
}
#else
static void recovery_checkpoint(void) __naked
{
#asm
#if APP_COMPUTER
    ld a,(_setup_restart_requested)
    and 4
    jr z,rc_net
    call _app_submit_game_ply
    ld a,h
    or l
    ret nz
    ld de,_app_workspace
    jr rc_cap
rc_net:
#endif
    ld de,0
    call rc_cap
    ld a,l
    or a
    ret nz
    ld hl,_recovery_state
    bit 1,(hl)
    ret nz
    ld a,(hl)
    or 0x0a
    ld (hl),a
    ret
rc_cap:
    pop hl
    push de
    push hl
    call _saveload_flags
    pop de
    ld a,l
    push af
    inc sp
    push de
    jp _spectrum_recovery_capture
#endasm
}
#endif

static void recovery_notify(void);
#else
#define recovery_notify() ((void)0)
#endif

#if !APP_LOW_ASM || !defined(NETCHESSZX_RECOVERY)
static uint8_t local_save_game(const char *name) NETCHESSZX_FASTCALL
{
#ifndef NETCHESSZX_RECOVERY
    netchesszx_save_meta_t meta;

    spectrum_board_snapshot_save(&restore_snapshot);
    meta.ply = netchesszx_session_view()->game_ply;
    meta.flags = saveload_flags();
    meta.host_color = netchesszx_session_identity_host_color();
    meta.view_flags = spectrum_gui_is_board_flipped()
        ? NETCHESSZX_SAVE_VIEW_FLIPPED
        : 0u;
    spectrum_time_game_timer_save(meta.timers);
#endif
    if (
#ifdef NETCHESSZX_RECOVERY
        spectrum_recovery_capture(saveload_flags(), restore_b64_pending)
#else
        spectrum_restore_build_b64(&restore_snapshot, &meta,
                                   restore_b64_pending)
#endif
        &&
        (name[2] != '\0'  /* two characters for a free slot, eight for an existing file */
            ? spectrum_saveload_overwrite(name, restore_b64_pending)
            : spectrum_saveload_write(name, restore_b64_pending))) {
        notify_info_msg(SPECTRUM_GUI_MSG_SAVE_OK);
        return 1u;
    }
    notify_error_msg(SPECTRUM_GUI_MSG_SAVE_FAIL);
    return 0u;
}
#else
static uint8_t local_save_game(const char *name) NETCHESSZX_FASTCALL __naked
{
    (void)name;
#asm
    push hl
    ld de,_app_workspace
    call rc_cap
    pop de
    ld a,l
    or a
    jr z,lsg_fail
    ld hl,_app_workspace
    push hl
    push de
    inc de
    inc de
    ld a,(de)
    or a
    jr z,lsg_write
    call _spectrum_saveload_overwrite
    jr lsg_check
lsg_write:
    call _spectrum_saveload_write
lsg_check:
    ld a,l
    or a
    jr z,lsg_fail
    ld hl,0x001b
    call _spectrum_gui_notify_msg
    ld l,1
    ret
lsg_fail:
    ld hl,0x011d
    call _spectrum_gui_notify_msg
    ld l,0
    ret
#endasm
}
#endif

/* Applies and checkpoints the decoded snapshot; on Classic 0 when BOARD
   could not load, with the board, ply and history unchanged. */
#if !APP_SAVELOAD_ASM
static BOARD_APPLY_RESULT saveload_apply_snapshot(
    const netchesszx_save_meta_t *meta, uint8_t board_flipped)
{
    movement_hints_clear();
    pending_takeback_clear();
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    if (!spectrum_board_snapshot_restore(&restore_snapshot)) {
        return 0u;
    }
#else
    (void)spectrum_board_snapshot_restore(&restore_snapshot);
#endif
    /* A failed BOARD load must leave the staged/local history untouched. */
    if (netchesszx_session_view()->restore_rx_mask & RESTORE_RX_RECEIVE) {
        spectrum_journal_remote_restore();
    }
    spectrum_gui_set_board_view(board_flipped);
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
#ifdef NETCHESSZX_NEXT_BANKING
    /* The 2D Next frees its piece sprites before the repaint below. In 3D
       (Next and ULA) square paints refresh the cache; only panels suspend
       that board, and hiding it here left the 3D board empty. */
    if (!next3d_mode) {
        spectrum_presentation_hide_board();
    }
#endif
    netchesszx_session_restore_committed(
        meta->ply,
        (uint8_t)(meta->flags & NETCHESSZX_SAVE_FLAG_ACTIVE),
        (uint8_t)(meta->flags & NETCHESSZX_SAVE_FLAG_GAME_OVER));
    GAME_SNAPSHOT_LOAD_STATE(meta);
    confirm_action = CONFIRM_NONE;
    /* Arm the staged history; the append call below consumes it at once
       (asm/spectrum/journal.asm), before the post-apply checkpoint. */
    spectrum_game_stats_result = 0;
    spectrum_journal_arm_load();
    spectrum_gui_reset_logs();
#if defined(NETCHESSZX_JOURNAL_HOOK) && !defined(NETCHESSZX_HOST_SESSION_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT)
    /* Classic and Next: SAVELOAD replays SHATJRNL.NEW from ply zero when the
       staged body is complete (pend bit 0 set, bit 6 clear), otherwise it
       paints the RESTORED marker (3 = odd ply, white column; 1 = even ply,
       black column). The same call then consumes the armed switch. */
    spectrum_journal_after_move((const char *)(uintptr_t)(
        (meta->ply & 1u) != 0u ? 3u : 1u));
#else
#if defined(NETCHESSZX_SPECTRANEXT) && defined(NETCHESSZX_RECOVERY) && \
    defined(NETCHESSZX_JOURNAL_HOOK) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    /* SpectraNext: SAVELOAD has no room for the replay; RECOVERY paints the
       history (or the marker) before the switch is consumed below. */
    if (!spectrum_recovery_replay((meta->ply & 1u) != 0u))
#endif
    {
        /* GUI_LOG maps a null move to the clockless RESTORED marker. */
        spectrum_gui_add_move((meta->ply & 1u) != 0u ? "1" : "2", 0);
    }
#if defined(NETCHESSZX_RECOVERY) && defined(NETCHESSZX_JOURNAL_HOOK) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
    /* Consume the armed switch now, as Classic's replay call does, so the
       checkpoint written after this apply already names the live TMP. */
    spectrum_journal_after_move((const char *)1);
#endif
#endif
    spectrum_gui_set_board_pieces_visible(1u);
    spectrum_gui_redraw_board_squares();
    if (netchesszx_session_view()->game_status_active && !netchesszx_session_view()->game_over) {
        if (GAME_SIDE_TO_MOVE_IS_FIRST()) {
            spectrum_gui_prepare_move_row();
        }
        spectrum_app_game_timer_start();
        turn_set_notice(TURN_NOTICE(local_turn_now(), 0u));
    } else {
        spectrum_app_game_timer_stop();
        cursor_hide();
        local_turn = 0u;
        status_refresh_game();
    }
    /* Start clears a new game's timers; loaded values replace them afterwards. */
    spectrum_app_game_timer_restore(meta->timers);
#ifdef NETCHESSZX_RECOVERY
    recovery_state = 0u;
#endif
    recovery_checkpoint();
    game_stats_refresh();
    return BOARD_APPLIED;
}
#else
static BOARD_APPLY_RESULT saveload_apply_snapshot(
    const netchesszx_save_meta_t *meta, uint8_t board_flipped) __naked
{
    (void)meta;
    (void)board_flipped;
#asm
    EXTERN _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_leave_ix
    call ___sdcc_enter_ix
    call _movement_hints_clear
    call _pending_takeback_clear
    ld hl,_app_workspace
    call _spectrum_board_snapshot_restore
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    ld a,l
    or a
    jp z,_netchesszx_asm_leave_ix
#endif
    call _session_fact_restore_rx
    jr z,sas_view
#ifdef NETCHESSZX_JOURNAL_HOOK
    ld a,0xc0
    ld (_spectrum_journal_pend),a
    call _spectrum_stj_info_clear
#endif
sas_view:
    ld l,(ix+6)
    call _spectrum_gui_set_board_view
#ifdef NETCHESSZX_NEXT_BANKING
    ld a,(_next3d_mode)
    or a
    call z,_spectrum_next_sprites_hide_all
#endif
    call _netchesszx_asm_ld_hl_ix4
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    ld b,a
    and 4
    rrca
    rrca
    ld (_game_check_state),a
    ld a,b
    ex de,hl
    call _session_commit_restore
    xor a
    ld (_confirm_action),a
    ld hl,0
    ld (_spectrum_game_stats+19),hl
#ifdef NETCHESSZX_JOURNAL_HOOK
    ld hl,_spectrum_journal_pend
    set 7,(hl)
    ld (_spectrum_journal_warning),a
    call _spectrum_stj_info_arm
#endif
    call _spectrum_gui_reset_logs
#if defined(NETCHESSZX_JOURNAL_HOOK) && !defined(NETCHESSZX_SPECTRANEXT)
    call _netchesszx_asm_ld_hl_ix4
    ld a,(hl)
    and 1
    add a,a
    inc a
    ld l,a
    ld h,0
    call _spectrum_journal_after_move
#else
    call _netchesszx_asm_ld_hl_ix4
    ld a,(hl)
    and 1
#if defined(NETCHESSZX_SPECTRANEXT) && defined(NETCHESSZX_RECOVERY) && defined(NETCHESSZX_JOURNAL_HOOK)
    ld l,a
    push af
    call _spectrum_recovery_replay
    pop af
    inc l
    dec l
    jr nz,sas_after_mark
#endif
    ld hl,sas_m2
    or a
    jr z,sas_mark_push
    ld hl,sas_m1
sas_mark_push:
    ld de,0
    push de
    push hl
    call _spectrum_gui_add_move
    pop bc
    pop bc
sas_after_mark:
#if defined(NETCHESSZX_RECOVERY) && defined(NETCHESSZX_JOURNAL_HOOK)
    ld hl,1
    call _spectrum_journal_after_move
#endif
#endif
    ld l,1
    call _spectrum_gui_set_board_pieces_visible
    call _spectrum_gui_redraw_board_squares
    call _app_submit_game_active
    ld a,l
    or a
    jr z,sas_stopped
    call _session_fact_game_over
    jr nz,sas_stopped
    call _app_submit_game_ply
    bit 0,l
    call z,_spectrum_gui_prepare_move_row
    call _spectrum_app_game_timer_start
    call _local_turn_now
    ld h,0
    call _turn_set_notice
    jr sas_timers
sas_stopped:
    call _spectrum_app_game_timer_stop
    call _cursor_hide
    xor a
    ld (_local_turn),a
    call _status_refresh_game
sas_timers:
    call _netchesszx_asm_ld_hl_ix4
    ld de,5
    add hl,de
    call _spectrum_app_game_timer_restore
#ifdef NETCHESSZX_RECOVERY
    xor a
    ld (_recovery_state),a
    call _recovery_checkpoint
#endif
    call _game_stats_refresh
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    ld l,1
#endif
    jp _netchesszx_asm_leave_ix
#if defined(NETCHESSZX_SPECTRANEXT) || !defined(NETCHESSZX_JOURNAL_HOOK)
sas_m1:
    DEFM "1",0
sas_m2:
    DEFM "2",0
#endif
#endasm
}
#endif

#if !APP_LOW_ASM
static uint8_t restore_host_color_ok(const netchesszx_save_meta_t *meta) NETCHESSZX_FASTCALL
{
    return (uint8_t)(COMPUTER_ACTIVE() ||
                     meta->host_color == netchesszx_session_identity_host_color());
}

/* Study decodes saves without a session, so the check stays out of the codec. */
static uint8_t restore_decode_session(netchesszx_save_meta_t *meta) NETCHESSZX_FASTCALL
{
    return (uint8_t)(spectrum_restore_decode(restore_b64_pending,
                                             &restore_snapshot, meta) &&
                     restore_host_color_ok(meta));
}
#else
static uint8_t restore_decode_session(netchesszx_save_meta_t *meta) NETCHESSZX_FASTCALL __naked
{
    (void)meta;
#asm
    push hl
    ld de,_app_workspace
    push de
    push hl
    push de
    call _spectrum_restore_decode_ctx
    pop bc
    pop bc
    pop bc
    ld a,l
    pop hl
    or a
    jr z,rds_zero
#if APP_COMPUTER
    ld a,(_setup_restart_requested)
    and 4
    jr nz,rds_one
#endif
    inc hl
    inc hl
    inc hl
    ld c,(hl)
    call _session_fact_host_color
    cp c
    jr z,rds_one
rds_zero:
    ld l,0
    ret
rds_one:
    ld l,1
    ret
#endasm
}
#endif

#include "spectrum/app/session_ports.h"

#if APP_COMPUTER
static void computer_apply_loaded(const netchesszx_save_meta_t *meta) NETCHESSZX_FASTCALL;
#endif

#if !APP_LOW_ASM
static void local_load_game(const char *name) NETCHESSZX_FASTCALL
{
    netchesszx_save_meta_t meta;

    if (SESSION_LOCAL_LOAD_BLOCKED()) {
        notify_wait_msg(SPECTRUM_GUI_MSG_RESET_WAIT);
        return;
    }
    /* name == 0 stages the resume checkpoint; its history rides in
       SHATJRNL.NEW exactly like a JOURNAL LOAD body. Only a validated STJ2
       LOAD stages INFO again; any other apply starts an empty one. */
    spectrum_journal_unstage_info();
    if (!(name == 0 ? spectrum_recovery_read(restore_b64_pending)
                    : spectrum_saveload_read(name, restore_b64_pending)) ||
        !restore_decode_session(&meta)) {
        uint16_t message = SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_FAIL,
                                                 SPECTRUM_GUI_MSG_KIND_ERROR);
#ifdef NETCHESSZX_JOURNAL_HOOK
        if (spectrum_saveload_result() == SPECTRUM_SAVELOAD_ERR_NEWER) {
            message = SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NEWER_SAVE_VERSION,
                                            SPECTRUM_GUI_MSG_KIND_ERROR);
        }
#endif
        spectrum_gui_notify_msg(message);
        return;
    }
#if APP_COMPUTER
    if (COMPUTER_ACTIVE()) {
        computer_apply_loaded(&meta);
        return;
    }
#endif
    SESSION_LOAD_PREPARED(&meta, load_done);
load_done:
    return;
}
#else
static void local_load_game(const char *name) NETCHESSZX_FASTCALL __naked
{
    (void)name;
#asm
    push hl
    call _session_fact_load_blocked
    pop de
    ld hl,0x020d
    jp nz,_spectrum_gui_notify_msg
#ifdef NETCHESSZX_JOURNAL_HOOK
    xor a
    ld (_spectrum_stj_info_load+32),a
#endif
    ld hl,_app_workspace
    ld a,d
    or e
    jr nz,llg_file
#ifdef NETCHESSZX_RECOVERY
    call _spectrum_recovery_read
    jr llg_read_done
#else
    jr llg_fail
#endif
llg_file:
    push hl
    push de
    call _spectrum_saveload_read
llg_read_done:
    ld a,l
    or a
    jr z,llg_fail
    ld hl,-11
    add hl,sp
    ld sp,hl
    call _restore_decode_session
    ld a,l
    or a
    jr z,llg_fail_free
    ld hl,0
    add hl,sp
#if APP_COMPUTER
    ld a,(_setup_restart_requested)
    and 4
    jr z,llg_net
    call _computer_apply_loaded
    jr llg_free
llg_net:
#endif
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
    jr z,llg_load_fail
    ld a,0x80
    call _session_set_restore_rx_mask
    ld hl,_msg_restore_rq
    call _session_tcp_send
    ld a,l
    or a
    jr nz,llg_wait
    xor a
    call _session_set_restore_rx_mask
    jr llg_free
llg_wait:
    ld hl,0x0221
    jr llg_notify_free
llg_load_fail:
    ld hl,0x011e
llg_notify_free:
    call _spectrum_gui_notify_msg
llg_free:
    ld hl,11
    add hl,sp
    ld sp,hl
    ret
llg_fail_free:
    ld hl,11
    add hl,sp
    ld sp,hl
llg_fail:
    ld hl,0x011e
#ifdef NETCHESSZX_JOURNAL_HOOK
    push hl
    call _spectrum_saveload_result
    ld a,l
    pop hl
    cp 5
    jr nz,llg_notify
    ld l,0x37
llg_notify:
#endif
    jp _spectrum_gui_notify_msg
#endasm
}
#endif

#if !APP_SAVELOAD_ASM
static void fileui_open_body(void)
{
    spectrum_help_close();
    movement_hints_clear();
    spectrum_gui_clear_cursor_coords();
    spectrum_presentation_hide_board();
    spectrum_gui_show_fileui();
    if (!spectrum_fileui_open_render()) {
#if APP_COMPUTER
        setup_restart_requested &= (uint8_t)~CPU_FILEUI_LOAD_BIT;
#endif
        spectrum_gui_set_board_snapshot(spectrum_board_cells());
        spectrum_gui_restore_board_area();
        notify_error(spectrum_app_overlay_load_error);
        return;
    }
    suppress_current_key();
}

void fileui_open(void)
{
#if APP_COMPUTER
    setup_restart_requested &= (uint8_t)~CPU_FILEUI_LOAD_BIT;
#endif
    fileui_open_body();
}

#if APP_COMPUTER
void fileui_load_open(void)
{
    setup_restart_requested |= CPU_FILEUI_LOAD_BIT;
    fileui_open_body();
}
#endif
#else
#if APP_COMPUTER
void fileui_load_open(void);
#endif
void fileui_open(void) __naked
{
#asm
#if APP_COMPUTER
    PUBLIC _fileui_load_open
    ld hl,_setup_restart_requested
    res 3,(hl)
    jr _fileui_open_body
_fileui_load_open:
    ld hl,_setup_restart_requested
    set 3,(hl)
#endif
_fileui_open_body:
    call _spectrum_help_close
    call _movement_hints_clear
    call _spectrum_gui_clear_cursor_coords
#ifdef NETCHESSZX_NEXT_BANKING
    call _spectrum_next_sprites_hide_all
#elif defined(NETCHESSZX_ULA_3D)
    call _spectrum_board3d_suspend
#endif
    ld l,2
    call _spectrum_gui_show_board_page
    call _spectrum_fileui_open_render
    ld a,l
    or a
    jp nz,_suppress_current_key
#if APP_COMPUTER
    ld hl,_setup_restart_requested
    res 3,(hl)
#endif
    call _spectrum_gui_restore_board_area
    ld hl,_spectrum_app_overlay_load_error
    jp _notify_error
#endasm
}
#endif

/* C first: tests/tools/test_setup_flow.py reads its text. */
#if !APP_FILE_KEYS_ASM
static void fileui_save_selected(void)
{
    uint8_t saved = local_save_game(spectrum_fileui_selected_name());
    confirm_action = CONFIRM_NONE;
    if (saved && COMPUTER_ACTIVE()) {
        about_restore_game();
    } else if (!spectrum_fileui_rerender()) {
        about_restore_game();
        notify_error(spectrum_app_overlay_load_error);
    }
}

static void fileui_overwrite_prompt(void)
{
    char prompt[23];
    const char *name = spectrum_fileui_selected_name();
    char *end;

#if APP_COMPUTER
    if (setup_restart_requested & CPU_FILEUI_LOAD_BIT) {
        return;
    }
    /* The codec refuses these CPU histories: say why before asking. */
    if (COMPUTER_ACTIVE()) {
        /* A note takes the armed switch as a move does: count plies. */
        if (netchesszx_session_view()->game_ply == 0u) {
            notify_error("No moves to save");
            return;
        }
        if ((spectrum_journal_pend | spectrum_journal_fd) & 0x40u) {
            notify_error(spectrum_journal_warning_text);
            return;
        }
    }
#endif
    end = spectrum_append_text(prompt, name[2] ? "Overwrite " : "Save ");
    end = spectrum_append_text(end, name[0] == 'C' ? "CPU " : "GAME ");
    if (name[0] == '1' || name[1] == 'A') {
        end = spectrum_append_text(end, "10");
    } else {
        *end++ = name[1];
    }
    spectrum_append_text(end, "? Y/N");
    confirm_action = CONFIRM_FILE_OVERWRITE;
    notify_error(prompt);
}

static uint8_t fileui_process_key(uint8_t key) NETCHESSZX_FASTCALL
{
    uint8_t action;

    if (key == 0u) {
        return 1u;
    }
    if (key == FILEUI_CLOSE_KEY || key == SPECTRUM_GUI_KEY_MENU_FILE ||
        key == SPECTRUM_GUI_KEY_MENU) {
        about_restore_game();
        return 1u;
    }
    action = spectrum_fileui_send_key(key);
    if (action == SPECTRUM_FILEUI_ACT_LOAD) {
        about_restore_game();
        local_load_game(spectrum_fileui_selected_name());
    } else if (action == SPECTRUM_FILEUI_ACT_SAVE) {
        fileui_save_selected();
    } else if (action == SPECTRUM_FILEUI_ACT_OVERWRITE) {
        fileui_overwrite_prompt();
    } else if (action == SPECTRUM_FILEUI_ACT_ERASE) {
        confirm_action = CONFIRM_FILE_ERASE;
        notify_error_msg(SPECTRUM_GUI_MSG_ERASE_CONFIRM);
    } else if (action == SPECTRUM_FILEUI_ACT_FAIL) {
        /* Same exit as the close key, then the existing overlay notice. */
        about_restore_game();
        notify_error(spectrum_app_overlay_load_error);
    }
    suppress_current_key();
    return 1u;
}
#else
static void fileui_save_selected(void) __naked
{
#asm
    call _spectrum_fileui_selected_name
    call _local_save_game
    xor a                   ; CONFIRM_NONE
    ld (_confirm_action),a
#if APP_COMPUTER
    or l
    jr z,fss_refresh
    ld a,(_setup_restart_requested)
    and 4
    jp nz,_about_restore_game
fss_refresh:
#endif
    call _spectrum_fileui_rerender
    ld a,l
    or a
    ret nz
fss_fail:                   ; leave the browser, then the overlay notice
    call _about_restore_game
    ld hl,_spectrum_app_overlay_load_error
    jp _notify_error
#endasm
}

/* PICK prepares the prompt after the 9-byte name in local_input.
   Next still formats it here. */
#define FILEUI_PROMPT_ADDR NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR+9
/* 23 = "Overwrite GAME 10? Y/N" and its NUL. A number: SDCC keeps a copy of a
   literal under sizeof. */
typedef char fileui_prompt_check[
    9u + 23u <= NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE ? 1 : -1];

static void fileui_overwrite_prompt(void) __naked
{
#asm
#ifdef NETCHESSZX_NEXT
    EXTERN session_reply_copyz
#endif
#if APP_COMPUTER
    ld a,(_setup_restart_requested)
    bit 3,a
    ret nz
    and 4
    jr z,fop_ask
    ; The codec refuses these CPU histories: say why before asking.
    ; A note takes the armed switch as a move does: count plies.
    call _app_submit_game_ply
    ld a,h
    or l
    ld hl,fop_no_moves
    jp z,_notify_error
    ld a,(_spectrum_journal_pend)
    ld hl,_spectrum_journal_fd
    or (hl)
    and 0x40
    ld hl,_spectrum_journal_warning_text
    jp nz,_notify_error
fop_ask:
#endif
    ld a,13                 ; CONFIRM_FILE_OVERWRITE
    ld (_confirm_action),a
#ifdef NETCHESSZX_NEXT
    ld de,FILEUI_PROMPT_ADDR
    ld a,(NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR+2)
    or a
    ld bc,fop_save
    jr z,fop_verb
    ld bc,fop_overwrite
fop_verb:
    call session_reply_copyz
    dec de
    ld hl,(NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR)
    ld a,l
    cp 0x43
    ld bc,fop_cpu
    jr z,fop_kind
    ld bc,fop_game
fop_kind:
    call session_reply_copyz
    dec de
    ld a,h
    cp 0x41                 ; CA or 10
    jr z,fop_ten
    cp 0x30
    jr nz,fop_unit
fop_ten:
    ld a,0x31
    ld (de),a
    inc de
    ld a,0x30
fop_unit:
    ld (de),a
    inc de
    ld bc,fop_yn
    call session_reply_copyz
#endif
    ld hl,FILEUI_PROMPT_ADDR
    jp _notify_error
#ifdef NETCHESSZX_NEXT
fop_overwrite:
    DEFM "Overwrite "
    DEFB 0
fop_save:
    DEFM "Save "
    DEFB 0
fop_cpu:
    DEFM "CPU "
    DEFB 0
fop_game:
    DEFM "GAME "
    DEFB 0
fop_yn:
    DEFM "? Y/N"
    DEFB 0
#endif
#if APP_COMPUTER
fop_no_moves:
    DEFM "No moves to save"
    DEFB 0
#endif
#endasm
}

/* L = key; returns L = 1. afk_erase is also the erase prompt of
   setup_review_key(). */
static uint8_t fileui_process_key(uint8_t key) NETCHESSZX_FASTCALL __naked
{
    (void)key;
#asm
    ld a,l
    or a
    jr z,afk_one
    cp 0x8a                 ; the close key
    jr z,afk_close
    and 0xfe                ; MENU and MENU_FILE
    cp 0x90
    jr z,afk_close
    ld a,l
    push af
    inc sp
    call _spectrum_fileui_send_key
    inc sp
    ld a,l
    inc a                   ; ACT_FAIL
    jr z,afk_fail
    sub 2                   ; ACT_LOAD
    jr z,afk_load
    dec a                   ; ACT_SAVE
    jr z,afk_save
    dec a                   ; ACT_ERASE
    jr z,afk_erase
    dec a                   ; ACT_OVERWRITE
    jr nz,afk_done
    call _fileui_overwrite_prompt
    jr afk_done
afk_erase:
    ld a,10                 ; CONFIRM_FILE_ERASE
    ld (_confirm_action),a
    ld hl,0x012d            ; ERASE_CONFIRM, error
    call _spectrum_gui_notify_msg
    jr afk_done
afk_save:
    call _fileui_save_selected
    jr afk_done
afk_fail:
    call fss_fail
    jr afk_done
afk_load:
    call _about_restore_game
    call _spectrum_fileui_selected_name
    call _local_load_game
afk_done:
    call _suppress_current_key
afk_one:
    ld l,1
    ret
afk_close:
    call _about_restore_game
    jr afk_one
#endasm
}
#endif

#include "spectrum/app/game_move.inc"

/* end_game_over() and input_submit() as hand-written Z80 (APP_SUBMIT_ASM).
   Their C under #else is the host-test path and the reference that
   tests/tools/test_c2asm_app_submit_res.py compares the ASM with
   (APP_SUBMIT_ASM=0). app.c may not name session storage: the ASM reads it
   through the session_fact_* entries of transitions.inc and, for the fields
   those lack, through the app_submit_* views below, which also hold the
   game-ended session operation. */
#if APP_SUBMIT_ASM
#ifdef NETCHESSZX_RECOVERY
#define APP_SUBMIT_RECOVERY 1
#else
#define APP_SUBMIT_RECOVERY 0
#endif
#ifdef NETCHESSZX_JOURNAL_HOOK
#define APP_SUBMIT_NOTES 1
#else
#define APP_SUBMIT_NOTES 0
#endif

/* The ASM of end_game_over() hard-codes these values. */
typedef char app_submit_end_check[
    sizeof(const char *) == 2u &&
    TURN_STATS_UNDO == 19u && TURN_STATS_UNDO + 2u <= TURN_STATS_SIZE &&
    NETCHESSZX_MOVE_SUFFIX_RESIGN == 0x24u &&
    NETCHESSZX_MOVE_SUFFIX_DRAW == 0x3du &&
    ('W' | NETCHESSZX_CHAT_EVENT_SIDE_FLAG) == 0xd7 &&
    ('B' | NETCHESSZX_CHAT_EVENT_SIDE_FLAG) == 0xc2 &&
    NETCHESSZX_COLOR_WHITE == 0u &&
    CONTROL_PENDING_DRAW_SENT == 2u && CONTROL_PENDING_DRAW_WAIT == 6u &&
    CONTROL_IS_LOCAL_DRAW(0x02u) && CONTROL_IS_LOCAL_DRAW(0x82u) &&
    CONTROL_IS_LOCAL_DRAW(0x06u) && !CONTROL_IS_LOCAL_DRAW(0x86u) &&
    !CONTROL_IS_LOCAL_DRAW(0x00u) && !CONTROL_IS_LOCAL_DRAW(0x04u) &&
    AUDIO_CUE_END == 3u ? 1 : -1];

/* Session views for the ASM of input_submit(). */
static uint8_t app_submit_game_active(void)
{
    return netchesszx_session_view()->game_status_active;
}

static uint16_t app_submit_takeback_ply(void)
{
    return netchesszx_session_view()->takeback_pending_ply;
}

static uint16_t app_submit_game_ply(void)
{
    return netchesszx_session_view()->game_ply;
}

/* end_game_over() in C where it binds the game ports or ends the session:
   the mark of any other result, and the state from edit_stop_clear() to
   status_show_endpoint(). The ASM calls both with nothing of its own on
   the stack, so their callees see the stack depth of the C. */
static void app_submit_end_other(const char *message) NETCHESSZX_FASTCALL
{
    if (GAME_IS_STALEMATE_MESSAGE(message)) {
        spectrum_gui_mark_last_move(NETCHESSZX_MOVE_SUFFIX_DRAW);
    }
}

static void app_submit_end_state(void)
{
    edit_stop_clear();
    cursor_hide();
    local_turn = 0u;
    GAME_STATE_CLEAR();
    pending_takeback_clear();
    netchesszx_session_game_ended();
    confirm_action = CONFIRM_NONE;
    spectrum_app_game_timer_stop();
    status_show_endpoint();
}

/* B = local event, C = move suffix. The message is read from the argument
   slot, where the C reads it too. */
static void end_game_over(const char *message) __naked
{
    (void)message;
#asm
    EXTERN _netchesszx_asm_ld_de_sp2
    pop bc
    pop hl
    push hl
    push bc
    ld de,_msg_opponent_resign
    ld bc,0x0024
    or a
    sbc hl,de
    add hl,de
    jr z,ego_mark
    inc b
    ld de,_msg_resignation_lost
    or a
    sbc hl,de
    add hl,de
    jr z,ego_mark
    ld de,_msg_draw_agreed
    or a
    sbc hl,de
    add hl,de
    jr z,ego_draw
    call _app_submit_end_other
    jr ego_tail
ego_draw:
    ; Draw agreed: the local event when this side offered it.
    ld c,0x3d
    call _session_fact_control_pending
    cp 6
    jr z,ego_mark
    and 0x7f
    cp 2
    jr z,ego_mark
    dec b
ego_mark:
    push bc
    ld l,c
    call _spectrum_gui_mark_last_move
    pop bc
    call _netchesszx_asm_ld_de_sp2
    ; W when the event side is White, else B; both with the event flag.
    call _session_fact_local_color
    ld a,b
    jr nz,ego_side
    xor 1
ego_side:
    or a
    ld a,0xd7
    jr z,ego_chat
    ld a,0xc2
ego_chat:
    push de
    push af
    inc sp
    call _spectrum_gui_add_chat
    pop af
    inc sp
ego_tail:
    call _app_submit_end_state
    call _netchesszx_asm_ld_de_sp2
    ex de,hl
    ld (_spectrum_game_stats+19),hl
    call _notify_error
IF APP_SUBMIT_RECOVERY
    call _recovery_checkpoint
ENDIF
    call _game_stats_refresh
    ld l,3
    jp _spectrum_audio_cue
#endasm
}
#else
static void end_game_over(const char *message)
{
    uint8_t local_event;
    char suffix;

    if (message == msg_opponent_resign) {
        local_event = 0u;
        suffix = NETCHESSZX_MOVE_SUFFIX_RESIGN;
    } else if (message == msg_resignation_lost) {
        local_event = 1u;
        suffix = NETCHESSZX_MOVE_SUFFIX_RESIGN;
    } else if (message == msg_draw_agreed) {
        local_event = CONTROL_IS_LOCAL_DRAW(netchesszx_session_view()->control_pending);
        suffix = NETCHESSZX_MOVE_SUFFIX_DRAW;
    } else {
        if (GAME_IS_STALEMATE_MESSAGE(message)) {
            spectrum_gui_mark_last_move(NETCHESSZX_MOVE_SUFFIX_DRAW);
        }
        goto end_without_chat;
    }
    spectrum_gui_mark_last_move(suffix);
    spectrum_gui_add_chat(
        (char)((local_event == netchesszx_local_is_white() ? 'W' : 'B') |
               NETCHESSZX_CHAT_EVENT_SIDE_FLAG), message);
end_without_chat:
    edit_stop_clear();
    cursor_hide();
    local_turn = 0u;
    GAME_STATE_CLEAR();
    pending_takeback_clear();
    netchesszx_session_game_ended();
    confirm_action = CONFIRM_NONE;
    spectrum_app_game_timer_stop();
    status_show_endpoint();
    spectrum_game_stats_result = message;
    notify_error(message);
    /* Mate, stalemate, draw and resignation: an OVER checkpoint is never
       offered, so a finished game cannot come back as a live one. */
    recovery_checkpoint();
    game_stats_refresh();
    spectrum_audio_cue(AUDIO_CUE_END);
}
#endif

#if !APP_SAVELOAD_ASM
static void game_start_state(void)
{
    uint8_t local_black = (uint8_t)!netchesszx_local_is_white();
    uint8_t animate;

    if (spectrum_gui_is_board_flipped() != local_black) {
        spectrum_gui_hide_board_pieces();
    }
    spectrum_gui_set_board_view(local_black);
    /* Only a first start with the correct Setup preview skips the reveal. */
    animate = (uint8_t)(netchesszx_session_view()->game_status_active |
                        netchesszx_session_view()->game_over |
                        !spectrum_gui_are_board_pieces_visible());
    spectrum_board_reset();
    spectrum_journal_new_game();
#ifdef NETCHESSZX_RECOVERY
    recovery_state = 0u;
#endif
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
    spectrum_gui_reset_moves();
    pending_takeback_clear();
    GAME_STATE_CLEAR();
    netchesszx_session_game_started();
    spectrum_app_game_timer_start();
    if (animate) {
        spectrum_gui_animate_board_pieces();
    }
    spectrum_gui_set_connected(2u);
    /* A ply-zero checkpoint retires the previous game's resume offer. Finish
       its synchronous I/O before exposing the playable cursor and resetting
       input. Failure only raises the once-per-game "Recovery failed" notice. */
    recovery_checkpoint();
    /* Every start, rematch or RESET included, repaints the status row once;
       per-ply refreshes then keep the unchanged GAME status. */
    status_show_phase(STATUS_PHASE_GAME);
    local_controls_reset(local_turn_now());
    cursor_show();
}
#else
static void game_start_state(void) __naked
{
#asm
    call _session_fact_local_color
    ld a,l
    sub 1
    sbc a,a
    inc a
    push af
    call _spectrum_gui_is_board_flipped
    pop af
    push af
    cp l
    call nz,_spectrum_gui_hide_board_pieces
    pop hl
    ld l,h
    call _spectrum_gui_set_board_view
    call _app_submit_game_active
    push hl
    call _session_fact_game_over
    pop de
    ld a,l
    or e
    push af
    call _spectrum_gui_are_board_pieces_visible
    ld a,l
    sub 1
    sbc a,a
    pop de
    or d
    push af
    call _spectrum_board_reset
#ifdef NETCHESSZX_JOURNAL_HOOK
    call _spectrum_journal_new_game
#endif
#ifdef NETCHESSZX_RECOVERY
    xor a
    ld (_recovery_state),a
#endif
    call _spectrum_gui_reset_moves
    call _pending_takeback_clear
    xor a
    ld (_game_check_state),a
    call _session_commit_game_started
    call _spectrum_app_game_timer_start
    pop af
    or a
    call nz,_spectrum_gui_animate_board_pieces
    ld l,2
    call _spectrum_gui_set_connected
#ifdef NETCHESSZX_RECOVERY
    call _recovery_checkpoint
#endif
    ld l,4
    call _status_show_phase
    call _local_turn_now
    call _local_controls_reset
    jp _cursor_show
#endasm
}
#endif

/* Accepted RESET/rematch starts immediately on both peers; GAME START is only
   for the initial game start path. */
static void reset_auto_start(void)
{
    /* The peer may accept while this player reads the statistics. */
    restore_about_full_board_if_visible();
    game_start_state();
    notify_success_msg(SPECTRUM_GUI_MSG_GAME_STARTED);
}

/* Folded into the ASM of input_submit() when APP_SUBMIT_ASM is set. */
#if !APP_SUBMIT_ASM
static uint8_t send_local_chat(const char *text) NETCHESSZX_FASTCALL
{
    char *payload = spectrum_link_payload_scratch();

    if (!input_has_text(text)) {
        return 1u;
    }
    {
        char *p = spectrum_append_text(payload, NETCHESS_PROTO_CHAT_PREFIX);
        char *end = payload + SPECTRUM_LINK_PAYLOAD_MAX - 1u;

        while (*text != '\0' && p < end) {
            *p++ = *text++;
        }
        *p = '\0';
    }
    if (!netchesszx_session_send_text(payload)) {
        return 0u;
    }
    spectrum_gui_add_chat(netchesszx_local_side_char(), payload + 5u);
    return 1u;
}
#endif

#if !APP_LOW_ASM
static void apply_pending_local_move(const char *notation)
{
    char ply_text[8];
    GAME_MOVE_TEXT_WORKSPACE();

    if (netchesszx_session_view()->pending_local_ply == 0u) {
        return;
    }

    (void)spectrum_append_u16(ply_text, netchesszx_session_view()->pending_local_ply);
    GAME_MOVE_TEXT_PREPARE(netchesszx_session_view()->pending_local_move, notation);
    /* No source flash for our own move: the player picked that square, and
       the 0.48 s would only stretch the wait after the ACK. */
    if (!spectrum_board_apply_trusted_move_with_undo(netchesszx_session_view()->pending_local_move,
                                                      &spectrum_stats_undo)) {
        pending_local_clear();
        notify_local_move_rejected();
        cursor_show();
        return;
    }
    takeback_snapshot_save(netchesszx_session_view()->pending_local_ply);
    if (!COMPUTER_ACTIVE()) {
        takeback_snapshot_local = 1u;
    }
    spectrum_gui_set_board_snapshot(spectrum_board_cells());

    netchesszx_session_move_committed(
        netchesszx_session_view()->pending_local_ply);
    GAME_MOVE_FINISH(ply_text, netchesszx_session_view()->pending_local_move,
                     (uint8_t)(COMPUTER_ACTIVE() && !local_turn));
    HOST_SESSION_OBSERVE_MOVE_RESULT(notation);
}

static uint8_t cursor_select_or_move(uint8_t key) NETCHESSZX_FASTCALL
{
    if (!netchesszx_session_view()->game_status_active) {
        if (!game_start_local(key)) {
            return 1u;
        }
        return 1u;
    }
    if (netchesszx_session_view()->control_pending &&
        !CONTROL_IS_CANCEL(netchesszx_session_view()->control_pending)) {
        notify_wait_opponent_ack();
        return 1u;
    }

    if (!local_turn) {
        notify_info_msg(SPECTRUM_GUI_MSG_OPPONENT_TURN);
        return 1u;
    }
    if (netchesszx_session_view()->pending_local_ply != 0u) {
        notify_wait_opponent_ack();
        return 1u;
    }

    return spectrum_ux_board_activate();
}
#else
static void apply_pending_local_move(const char *notation) __naked
{
    (void)notation;
#asm
    EXTERN _netchesszx_asm_ld_hl_ix4, _netchesszx_asm_leave_ix
    call _session_fact_pending_ply_word
    ret z
    call ___sdcc_enter_ix
    ld hl,-20
    add hl,sp
    ld sp,hl
    call _session_fact_pending_ply_word
    push hl
    ld hl,2
    add hl,sp
    push hl
    call _spectrum_append_u16
    ld hl,8
    add hl,sp
    push hl
    call _session_fact_pending_move_ptr
    push hl
    call _move_san_prepare
    pop de
    pop bc
    ld a,l
    or a
    jr nz,aplm_have_disp
    call _netchesszx_asm_ld_hl_ix4
    push hl
    push de
    call _move_display_text
    pop de
    pop bc
    ld b,h
    ld c,l
    xor a
aplm_have_disp:
    push bc
    push af
    ld hl,_spectrum_stats_undo
    push hl
    push de
    call _spectrum_board_apply_trusted_move_with_undo
    pop de
    pop bc
    ld a,l
    or a
    jr nz,aplm_ok
    call _pending_local_clear
    call _notify_local_move_rejected
    call _cursor_show
    jr aplm_exit
aplm_ok:
    call _session_fact_pending_ply_word
    call _takeback_snapshot_save
#if APP_COMPUTER
    ld a,(_setup_restart_requested)
    and 4
    jr nz,aplm_commit
#endif
    ld a,1
    ld (_takeback_snapshot_local),a
aplm_commit:
    call _session_commit_pending_move
    pop de
    pop bc
    xor a
#if APP_COMPUTER
    ld hl,_setup_restart_requested
    bit 2,(hl)
    jr z,aplm_nlt
    ld a,(_local_turn)
    sub 1
    sbc a,a
    and 1
aplm_nlt:
#endif
    push af
    inc sp
    push bc
    push de
    inc sp
    ld hl,12
    add hl,sp
    push hl
    call _session_fact_pending_move_ptr
    push hl
    ld hl,8
    add hl,sp
    push hl
    call _finish_applied_move
aplm_exit:
    jp _netchesszx_asm_leave_ix
#endasm
}

static uint8_t cursor_select_or_move(uint8_t key) NETCHESSZX_FASTCALL __naked
{
    (void)key;
#asm
    push hl
    call _app_submit_game_active
    ld a,l
    pop hl
    or a
    jr nz,csm_active
    ld a,l
    push af
    inc sp
    call _game_start_local
    inc sp
    jr csm_one
csm_active:
    call _session_fact_control_pending
    jr z,csm_turn
    rlca
    jr nc,csm_wait
csm_turn:
    ld a,(_local_turn)
    or a
    jr nz,csm_ply
    ld hl,0x0006
    call _spectrum_gui_notify_msg
    jr csm_one
csm_ply:
    call _session_fact_pending_ply
    jp z,_spectrum_ux_board_activate
csm_wait:
    call _notify_wait_opponent_ack
csm_one:
    ld l,1
    ret
#endasm
}
#endif

#ifdef NETCHESSZX_JOURNAL_HOOK
extern uint8_t spectrum_stj_info[NETCHESSZX_STJ_INFO_SIZE];
/* note_store walks character pairs, so the maximum must be even. */
typedef char note_store_max_check[(NETCHESSZX_JOURNAL_NOTE_MAX & 1u) == 0u ? 1 : -1];
/* STJ2 note (docs/save-format-stj2.md 3.4) on the current ply: TEXT is 0..32
   printable characters inside local_input, at least two bytes past its start
   (prompt or "/comment"); empty deletes the ply's note. It becomes a 0x81LL
   start word over the two bytes before TEXT and text words in place (second
   character | 0x80, odd lengths padded with a space), and SAVELOAD's journal
   append writes the record to SHATJRNL.TMP. Private: never sent to the peer.
   The input line is cleared right after. */
#if APP_FILE_KEYS_ASM
#if !APP_SUBMIT_ASM || !(APP_KEY_ASM || APP_LOOP_ASM)
#error "APP_FILE_KEYS_ASM reads the game state through APP_SUBMIT_ASM and the session facts"
#endif
/* The ASM of note_store() hard-codes these values. */
typedef char note_store_asm_check[
    sizeof(spectrum_stj_info[0]) == 1u && NETCHESSZX_JOURNAL_NOTE_MAX == 32u &&
    NETCHESSZX_STJ_INFO_NOTES == 23u && NETCHESSZX_STJ_NOTES_MAX == 64u &&
    SPECTRUM_EDITOR_NOTE_PROMPT_LEN == 9u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NOTE_LIMIT,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0138u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NOTE_SAVED,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0039u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NOTE_NOT_SAVED,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x013au ? 1 : -1];

/* HL = TEXT. The record and the chat line as in the C below; the prompt is
   copied down from its own text. */
static void note_store(char *text) NETCHESSZX_FASTCALL __naked
{
    (void)text;
#asm
    push hl                 ; TEXT
    call _app_submit_game_active
    ld a,l
    push af
    call _session_fact_game_over
    pop bc
    or b                    ; active or over
    pop de                  ; DE = TEXT
    jr z,ans_lost
    ld a,(_spectrum_stj_info+23)
    cp 0x40                 ; the note limit
    ld hl,0x0138            ; NOTE_LIMIT, error
    jr nc,ans_notify
    ld h,d
    ld l,e
    ld b,16                 ; character pairs
ans_pair:
    ld a,(hl)
    or a
    jr z,ans_len
    inc hl
    ld a,(hl)
    or a
    jr z,ans_pad
    set 7,(hl)
    inc hl
    djnz ans_pair
    jr ans_len
ans_pad:
    ld (hl),0xa0            ; an odd length pads with a space
ans_len:
    ld a,l
    sub e
    ld c,a                  ; C = length
    ex de,hl                ; DE = TEXT + length
    dec hl
    ld (hl),0x81
    dec hl
    ld (hl),c               ; HL = the record
    push de
    push bc
    call _spectrum_journal_note
    pop bc
    pop de
    inc l
    dec l
    jr z,ans_lost
    ld hl,_spectrum_stj_info+23
    inc (hl)
    ld a,c
    or a
    jr z,ans_saved
    ex de,hl
    ld (hl),0
    ld b,c
ans_clear:
    dec hl
    res 7,(hl)
    djnz ans_clear
    ex de,hl                ; DE = TEXT
    dec de
    ld hl,ans_prompt+8
    ld bc,9
    lddr
    inc de                  ; DE = TEXT - 9
    push de
    ld a,0x43               ; the comment side
    push af
    inc sp
    call _spectrum_gui_add_chat
    pop af
    inc sp
ans_saved:
    ld hl,0x0039            ; NOTE_SAVED, info
    jr ans_notify
ans_lost:
    ld hl,0x013a            ; NOTE_NOT_SAVED, error
ans_notify:
    jp _spectrum_gui_notify_msg
ans_prompt:
    DEFM SPECTRUM_EDITOR_NOTE_PROMPT
#endasm
}
#else
static void note_store(char *text) NETCHESSZX_FASTCALL
{
    char *p = text;
    uint8_t len;

    if (!(netchesszx_session_view()->game_status_active |
          netchesszx_session_view()->game_over)) {
        goto note_lost;
    }
    if (spectrum_stj_info[NETCHESSZX_STJ_INFO_NOTES] >=
            NETCHESSZX_STJ_NOTES_MAX) {
        notify_error_msg(SPECTRUM_GUI_MSG_NOTE_LIMIT);
        return;
    }
    /* Character pairs: NOTE_MAX is even, so only an even length can reach it. */
    while (*p != '\0' && (uint8_t)(p - text) < NETCHESSZX_JOURNAL_NOTE_MAX) {
        ++p;
        if (*p == '\0') {
            *p = (char)0xa0;
            break;
        }
        *p = (char)(*p | 0x80);
        ++p;
    }
    len = (uint8_t)(p - text);
    text[-2] = (char)len;
    text[-1] = (char)0x81;
    if (spectrum_journal_note(text - 2)) {
        ++spectrum_stj_info[NETCHESSZX_STJ_INFO_NOTES];
        if (len != 0u) {
            /* p is text + len: terminate there, then clear bit 7 back to text. */
            *p = '\0';
            do {
                --p;
                *p = (char)(*p & 0x7fu);
            } while (--len != 0u);
            memcpy(p - SPECTRUM_EDITOR_NOTE_PROMPT_LEN,
                   SPECTRUM_EDITOR_NOTE_PROMPT,
                   SPECTRUM_EDITOR_NOTE_PROMPT_LEN);
            spectrum_gui_add_chat('C', p - SPECTRUM_EDITOR_NOTE_PROMPT_LEN);
        }
        notify_info_msg(SPECTRUM_GUI_MSG_NOTE_SAVED);
        return;
    }
note_lost:
    notify_error_msg(SPECTRUM_GUI_MSG_NOTE_NOT_SAVED);
}
#endif
#else
static void note_store(char *text) NETCHESSZX_FASTCALL
{
    (void)text;
    notify_error_msg(SPECTRUM_GUI_MSG_NOTE_NOT_SAVED);
}
#endif

#if APP_SUBMIT_ASM
#if !(APP_KEY_ASM || APP_LOOP_ASM)
#error "APP_SUBMIT_ASM reads session facts that need APP_KEY_ASM or APP_LOOP_ASM"
#endif
/* The ASM of input_submit() hard-codes these values. */
typedef char app_submit_input_check[
    sizeof(spectrum_editor_active) == 1u && sizeof(local_turn) == 1u &&
    sizeof(confirm_action) == 1u && sizeof(takeback_snapshot_local) == 1u &&
    sizeof(takeback_snapshot_ply) == 2u &&
    SPECTRUM_EDITOR_NOTE == 3u && SPECTRUM_EDITOR_NOTE_PROMPT_LEN == 9u &&
    GAME_MOVE_TEXT_LEN + 1u == 6u &&
    CONTROL_IS_CANCEL(0x80u) && !CONTROL_IS_CANCEL(0x7fu) &&
    CONFIRM_RESIGN_SEND == 5u && CONFIRM_DRAW_SEND == 6u &&
    CONFIRM_TAKEBACK_SEND == 7u && CONFIRM_NOTE_SAVE == 12u &&
    LOCAL_MOVE_NET_FAIL == 0u && LOCAL_MOVE_REJECTED == 1u &&
    LOCAL_KEY_OK == 1u && LOCAL_KEY_CHAT_SENT == 2u &&
    SPECTRUM_LINK_PAYLOAD_MAX - 1u == 47u && NETCHESSZX_COLOR_WHITE == 0u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_GAME_NOT_STARTED, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0107u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_TURN, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0106u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESIGN_CONFIRM, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0112u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_DRAW_REQUEST, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0110u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NO_TAKEBACK, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x011au &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_TAKEBACK_CONFIRM, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0115u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_NOTE_CONFIRM, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0140u
    ? 1 : -1];

/* char move[6] lives on the stack from entry to isub_ret for every path. */
static uint8_t input_submit(void) __naked
{
#asm
    push hl
    push hl
    push hl
    ld a,(_spectrum_editor_active)
    cp 3
    jr nz,isub_line
    ; NOTE prompt: a non-blank note asks Y/N before it is stored; a blank
    ; one closes the prompt.
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR+9
    call _input_has_text
    inc l
    dec l
    jr z,isub_cursor_ok
isub_note:
    ; The note stays in local_input past its first byte, which closing
    ; the editor clears, until process_local_key() gets the Y.
    ld a,(_confirm_action)
    or a
    jr nz,isub_cursor_ok
    call _cursor_show
    ld a,12
    ld hl,0x0140
    jp isub_confirm
isub_line:
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    call _input_has_text
    inc l
    dec l
IF APP_SUBMIT_NOTES
    jr z,isub_cursor_ok
    ; The comment word, alone or before a space: a note to confirm.
    ld de,_command_comment
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
isub_word:
    ld a,(de)
    or a
    jr z,isub_word_end
    cp (hl)
    jr nz,isub_parse
    inc de
    inc hl
    jr isub_word
isub_word_end:
    or (hl)
    jr z,isub_note
    cp 0x20
    jr z,isub_note
    jr isub_parse
ELSE
    jr nz,isub_parse
ENDIF
isub_cursor_ok:
    call _input_stop_and_show_cursor
isub_ok:
    ld l,1
isub_ret:
    pop bc
    pop bc
    pop bc
    ret
isub_parse:
    ld hl,0
    add hl,sp
    push hl
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    push hl
    call _spectrum_input_parse_move
    pop af
    pop af
    inc l
    dec l
    jr z,isub_resign
    ld a,(_confirm_action)
    or a
    jr nz,isub_cursor_ok
    ; A move: the gates of SESSION_LOCAL_MOVE_REQUEST.
    call _session_fact_game_over
    ld hl,0x0107
    jr nz,isub_notify_cursor
    call _session_fact_control_pending
    jr z,isub_takeback_busy
    rlca
    jr nc,isub_wait_cursor
isub_takeback_busy:
    call _app_submit_takeback_ply
    ld a,h
    or l
    jr nz,isub_wait_cursor
    call _app_submit_game_active
    inc l
    dec l
    jr nz,isub_turn
    xor a
    push af
    inc sp
    call _game_start_local
    inc sp
    inc l
    dec l
    jr z,isub_ok
    call _app_submit_game_active
    inc l
    dec l
    jr z,isub_cursor_ok
isub_turn:
    ld a,(_local_turn)
    or a
    ld hl,0x0106
    jr z,isub_notify_cursor
    call _session_fact_pending_ply
    jr nz,isub_wait_cursor
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    call _netchesszx_input_edit_history_add_overlay
    ld hl,0
    add hl,sp
    push hl
    call _send_local_move
    pop af
    ; Rejected: cursor back; sent or failed: editor closed. 1 unless failed.
    push hl
    dec l
    call z,_cursor_show
    pop hl
    push hl
    dec l
    call nz,_edit_stop_clear
    pop hl
    ld a,l
    sub 1
    sbc a,a
    inc a
    ld l,a
    jr isub_ret
    ; Far exits go through isub_cursor_jp, isub_ok_jp and isub_ret_jp.
isub_wait_cursor:
    call _notify_wait_opponent_ack
    jr isub_cursor_jp
isub_no_takeback:
    ld hl,0x011a
isub_notify_cursor:
    call _spectrum_gui_notify_msg
isub_cursor_jp:
    jp isub_cursor_ok
isub_wait_ok:
    call _notify_wait_opponent_ack
    jr isub_ok_jp
    ; Commands: SESSION_LOCAL_COMMAND.
isub_resign:
    ld hl,_command_resign
    call isub_streq
    jr z,isub_draw
    call _local_action_ready
    inc l
    dec l
    jr z,isub_ok_jp
    ld a,5
    ld hl,0x0112
    jr isub_confirm
isub_draw:
    ld hl,_command_draw
    call isub_streq
    jr z,isub_takeback
    call _session_fact_pending_ply
    jr nz,isub_wait_ok
    call _local_action_ready
    inc l
    dec l
    jr z,isub_ok_jp
    ld a,6
    ld hl,0x0110
    jr isub_confirm
isub_takeback:
    ld hl,_command_takeback
    call isub_streq
    jr z,isub_chat
    call _local_action_ready
    inc l
    dec l
    jr z,isub_cursor_jp
    call _session_fact_pending_ply
    jr nz,isub_wait_cursor
    ld a,(_takeback_snapshot_local)
    or a
    jr z,isub_no_takeback
    call _app_submit_game_ply
    ex de,hl
    ld hl,(_takeback_snapshot_ply)
    or a
    sbc hl,de
    jr nz,isub_no_takeback
    ld a,7
    ld hl,0x0115
isub_confirm:
    ld (_confirm_action),a
    push hl
    call _edit_stop_clear
    pop hl
    call _spectrum_gui_notify_msg
isub_ok_jp:
    jp isub_ok
    ; Chat: SESSION_LOCAL_CHAT_READY, then the line goes to the peer.
isub_chat:
    call _session_fact_pending_ply
    jr nz,isub_wait_ok
    ; send_local_chat(local_input) folded in: a blank line counts as sent.
    call _spectrum_net_payload_scratch
    push hl
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    call _input_has_text
    pop bc
    inc l
    dec l
    jr z,isub_chat_sent
    push bc
    ld hl,_NETCHESS_PROTO_CHAT_PREFIX
    push hl
    push bc
    call _spectrum_append_text
    ex de,hl
    pop hl
    push hl
    ld bc,47
    add hl,bc
    ld bc,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    ; DE = p, HL = end, BC = text: copy while p < end and *text.
isub_chat_copy:
    ld a,e
    sub l
    ld a,d
    sbc a,h
    jr nc,isub_chat_end
    ld a,(bc)
    or a
    jr z,isub_chat_end
    ld (de),a
    inc de
    inc bc
    jr isub_chat_copy
isub_chat_end:
    xor a
    ld (de),a
    pop hl
    push hl
    call _netchesszx_session_send_text
    pop bc
    inc l
    dec l
    jr z,isub_ret_jp
    ld hl,5
    add hl,bc
    push hl
    call _session_fact_local_color
    ld a,0x57
    jr z,isub_chat_side
    ld a,0x42
isub_chat_side:
    push af
    inc sp
    call _spectrum_gui_add_chat
    pop af
    inc sp
isub_chat_sent:
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    call _netchesszx_input_edit_history_add_overlay
    call _input_stop_and_show_cursor
    ld l,2
isub_ret_jp:
    jp isub_ret
    ; HL = command: Z when local_input differs.
    ; Matching a command while a Y/N prompt is open closes the editor
    ; without clobbering confirm_action or the prompt notice.
isub_streq:
    push hl
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    push hl
    call _spectrum_streq
    inc l
    dec l
    ret z
    ld a,(_confirm_action)
    or a
    jr nz,isub_streq_cfm
    inc a
    ret
isub_streq_cfm:
    pop af
    jp isub_cursor_ok
#endasm
}
#else
static uint8_t input_submit(void)
{
    char move[GAME_MOVE_TEXT_LEN + 1u];
    uint8_t rc;

    /* NOTE: ENTER asks Y/N before a non-blank note is stored; a blank one
       closes the prompt. */
    if (spectrum_editor_active == SPECTRUM_EDITOR_NOTE) {
        if (input_has_text(local_input + SPECTRUM_EDITOR_NOTE_PROMPT_LEN)) {
            goto input_note;
        }
        goto input_cursor_ok;
    }

    if (!input_has_text(local_input)) {
        goto input_cursor_ok;
    }

#ifdef NETCHESSZX_JOURNAL_HOOK
    {
        const char *word = command_comment;
        char *text = local_input;

        while (*word != '\0' && *text == *word) {
            ++text;
            ++word;
        }
        if (*word == '\0' && (*text == '\0' || *text == ' ')) {
            goto input_note;
        }
    }
#endif

    if (spectrum_input_parse_move(local_input, move)) {
        if (confirm_action != CONFIRM_NONE) {
            goto input_cursor_ok;
        }
        SESSION_LOCAL_MOVE_REQUEST(local_input, move, rc, input_done,
                                   input_ok, input_cursor_ok);
    }

    SESSION_LOCAL_COMMAND(local_input, input_ok, input_cursor_ok);
    SESSION_LOCAL_CHAT_READY(input_ok);
    rc = send_local_chat(local_input);
    if (rc) {
        netchesszx_input_edit_history_add_overlay(local_input);
        input_stop_and_show_cursor();
        return LOCAL_KEY_CHAT_SENT;
    }
    return 0u;
input_note:
    if (confirm_action != CONFIRM_NONE) {
        goto input_cursor_ok;
    }
    /* The note stays in local_input past its first byte, which closing
       the editor clears, until process_local_key() gets the Y. */
    cursor_show();
    confirm_action = CONFIRM_NOTE_SAVE;
    edit_stop_clear();
    notify_error_msg(SPECTRUM_GUI_MSG_NOTE_CONFIRM);
    goto input_ok;
input_cursor_ok:
    input_stop_and_show_cursor();
input_ok:
    rc = LOCAL_KEY_OK;
input_done:
    return rc;
}
#endif

static void menu_command(const char *command) NETCHESSZX_FASTCALL
{
    local_input[0] = '\0';
    (void)spectrum_append_text(local_input, command);
    (void)input_submit();
}

#ifdef NETCHESSZX_SDCC_IY
void menu_takeback(void) __naked
{
#asm
    PUBLIC _menu_draw
    PUBLIC _menu_resign
    ld hl,_command_takeback
    jr menu_cmd_go
_menu_draw:
    ld hl,_command_draw
    jr menu_cmd_go
_menu_resign:
    ld hl,_command_resign
menu_cmd_go:
    jp _menu_command
#endasm
}
#else
void menu_takeback(void) { menu_command(command_takeback); }
void menu_draw(void) { menu_command(command_draw); }
void menu_resign(void) { menu_command(command_resign); }
#endif

/* TAB > OFFER > NOTE: open the "COMMENT: " prompt on the input line. */
#if !APP_LOW_ASM
void menu_note(void)
{
    SESSION_EDITOR_GATE(note_done);
    cursor_hide();
    netchesszx_input_edit_begin_overlay(SPECTRUM_EDITOR_NOTE);
note_done:
    ;
}

void menu_disconnect(void)
{
    SESSION_CONFIRM_PROMPT(CONFIRM_DISCONNECT,
                           COMPUTER_ACTIVE() ? SPECTRUM_GUI_MSG_LEAVE_CONFIRM
                                             : SPECTRUM_GUI_MSG_DISCONNECT_CONFIRM);
    suppress_current_key();
}

void menu_reset(void)
{
    SESSION_RESET_REQUEST();
}
#else
void menu_note(void) __naked
{
#asm
    call _session_fact_pending_ply
    jp nz,_notify_wait_opponent_ack
    call _cursor_hide
    ld l,3                  ; SPECTRUM_EDITOR_NOTE
    jp _netchesszx_input_edit_begin_overlay
#endasm
}

void menu_disconnect(void) __naked
{
#asm
    ld hl,0x0801            ; CONFIRM_DISCONNECT | (DISCONNECT_CONFIRM << 8)
#if APP_COMPUTER
    ld a,(_setup_restart_requested)
    and 4
    jr z,md_prompt
    ld h,0x41               ; SPECTRUM_GUI_MSG_LEAVE_CONFIRM
#endif
md_prompt:
    call _session_confirm_prompt
    jp _suppress_current_key
#endasm
}

void menu_reset(void) __naked
{
#asm
    call _app_submit_game_active
    ld a,l
    or a
    ld hl,0x0107            ; SPECTRUM_GUI_MSG_GAME_NOT_STARTED, ERROR
    jr z,mr_notify
    call _session_busy
    ld a,l
    or a
    jr z,mr_prompt
    ld hl,0x010d            ; SPECTRUM_GUI_MSG_RESET_WAIT, ERROR
mr_notify:
    jp _spectrum_gui_notify_msg
mr_prompt:
    ld hl,0x0902            ; CONFIRM_RESET_SEND | (RESET_CONFIRM << 8)
    jr md_prompt
#endasm
}
#endif

void menu_flip(void)
{
    cursor_refresh();
    spectrum_gui_toggle_board_view();
    cursor_sync_hints_and_show();
}

#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
void menu_view(void)
{
    movement_hints_clear();
    cursor_refresh();
    spectrum_next_3d_toggle();
    spectrum_gui_restore_board_area();
    cursor_sync_hints_and_show();
}
#endif

#if !APP_LOW_ASM
void menu_hints(void)
{
    netchesszx_movement_hints ^= 1u;
    if (netchesszx_movement_hints == 0u) {
        movement_hints_clear();
    }
    cursor_sync_hints_and_show();
    /* HINTS_ON == HINTS_OFF + 1: one cold catalog call, no resident text. */
    notify_info_msg((uint8_t)(SPECTRUM_GUI_MSG_HINTS_OFF +
                              netchesszx_movement_hints));
}
#else
void menu_hints(void) __naked
{
#asm
    ld hl,_netchesszx_movement_hints
    ld a,(hl)
    xor 1
    ld (hl),a
    push af
    call z,_movement_hints_clear
    call _cursor_sync_hints_and_show
    pop af
    add a,48                ; SPECTRUM_GUI_MSG_HINTS_OFF, KIND_INFO = 0
    ld l,a
    ld h,0
    jp _spectrum_gui_notify_msg
#endasm
}
#endif

static void menu_visual_refresh(uint8_t is_theme) NETCHESSZX_FASTCALL
{
    movement_hints_clear();
    spectrum_gui_clear_cursor_coords();
    if (is_theme) {
        spectrum_presentation_apply_theme(
            (uint8_t)(netchesszx_board_theme_index + 1u));
    } else {
        spectrum_setup_next_piece_set();
    }
    cursor_sync_hints_and_show();
}

#ifdef NETCHESSZX_SDCC_IY
void menu_theme(void) __naked
{
#asm
    PUBLIC _menu_asset
    ld l,1
    DEFB 0x06
_menu_asset:
    ld l,0
    jp _menu_visual_refresh
#endasm
}
#else
void menu_theme(void) { menu_visual_refresh(1u); }
void menu_asset(void) { menu_visual_refresh(0u); }
#endif

#if APP_KEY_ASM
#include "spectrum/app/process_key_asm.inc"
#else
static uint8_t process_local_key(uint8_t key) NETCHESSZX_FASTCALL
{
    if (spectrum_editor_active == SPECTRUM_EDITOR_PREVIEW && confirm_action) {
        input_stop_and_show_cursor();
    }
    if (key == 0u) {
        return 1u;
    }
    /* Full-width About hides pending notices, so dismiss it before handling
       a confirmation. FILE leaves the notice panel visible and stays behind
       the confirmation gate below. */
    if (spectrum_gui_about_visible() & 1u) {
#if NETCHESSZX_ABOUT_HAS_CHANGELOG
        /* C on About (not on statistics) swaps in the changelog page; on
           that page, or after a failed load, C closes like any other key. */
        if (spectrum_gui_about_visible() == 1u && (key | 0x20u) == 'c' &&
            *(volatile uint8_t *)NETCHESSZX_CHLOG_TITLE_ATTR_ADDR !=
                NETCHESSZX_CHLOG_TITLE_ATTR &&
            spectrum_render_chlog()) {
            goto key_suppressed;
        }
#endif
        /* Any key only closes a page: an accidental Y/N must never restart
           or leave. Re-show the prompt still waiting behind it, including
           a peer restart request that arrived while the page was open. */
        about_restore_game();
        if (confirm_action == CONFIRM_RESTART_GAME) {
            notify_error_msg(SPECTRUM_GUI_MSG_RESTART_GAME_CONFIRM);
        } else if (confirm_action == CONFIRM_RESET_ACCEPT) {
            notify_error_msg(netchesszx_session_view()->game_over
                                 ? SPECTRUM_GUI_MSG_RESTART_REQUEST
                                 : SPECTRUM_GUI_MSG_RESET_REQUEST);
        } else if (netchesszx_session_view()->game_over) {
            if (netchesszx_session_view()->resign_pending) {
                notify_wait_msg(SPECTRUM_GUI_MSG_WAITING_RESIGN_ACK);
            } else if (netchesszx_session_view()->control_pending) {
                notify_wait_opponent_ack();
            } else {
                session_game_over_idle();
            }
        }
        return 1u;
    }
    if (spectrum_editor_active && confirm_action != CONFIRM_NONE) {
        if (key == KEY_CANCEL || key == SPECTRUM_GUI_KEY_MENU) {
            input_stop_and_show_cursor();
            return 1u;
        }
        if (key == 13u) {
            return input_submit();
        }
        if (spectrum_editor_active == SPECTRUM_EDITOR_PREVIEW) {
            netchesszx_input_edit_key_overlay(nav_key_alias(key));
        } else if (!spectrum_editor_append_hot(key)) {
            netchesszx_input_edit_key_overlay(key);
        }
        return 1u;
    }
    /* Key-priority layers: CONFIRM > FILE > MENU > GAME. A pending Y/N
       prompt lives in the right-hand panel and is answered with the
       browser still on screen. Accepting an erase refreshes the list in
       place; every other accepted action closes the browser first so it
       repaints a visible board. Declining leaves the browser untouched. */
    /* After the game S opens the statistics from the host's offer, from an
       opponent's restart request (a 1.2 peer sends one after every DRAW)
       and from the guest's wait for the offer. Not while a request of this
       player's own awaits its answer. */
    if (!spectrum_editor_active && netchesszx_session_view()->game_over) {
        if (key == 's' &&
            (confirm_action == CONFIRM_RESTART_GAME ||
             confirm_action == CONFIRM_RESET_ACCEPT ||
             (confirm_action == CONFIRM_NONE &&
              !netchesszx_session_view()->control_pending &&
              !netchesszx_session_is_host())) &&
            !spectrum_gui_fileui_visible()) {
            game_stats_open();
            return 1u;
        }
        /* BREAK answers either restart prompt with N: both leave. */
        if (key == KEY_CANCEL && (confirm_action == CONFIRM_RESTART_GAME ||
                                  confirm_action == CONFIRM_RESET_ACCEPT)) {
            key = 'n';
        }
    }
    if (confirm_action == CONFIRM_RESTART_GAME && key == 13u) {
        /* The offer is local: chat stays open after the game and the
           next ordinary key re-arms it through SESSION_GAME_OVER_GATE. */
        confirm_action = CONFIRM_NONE;
    }
    if (confirm_action != CONFIRM_NONE) {
        if (confirm_action == CONFIRM_FILE_OVERWRITE) {
            if (key == 'y' || key == 'Y') {
                fileui_save_selected();
                goto key_suppressed;
            }
            if (key == 'n' || key == 'N' || key == KEY_CANCEL) {
                return session_reject_confirm();
            }
            return 1u;
        }
        if (confirm_action == CONFIRM_FILE_ERASE) {
            key = netchesszx_confirm_key_alias(key);
        }
#ifdef NETCHESSZX_RECOVERY
        /* Y resumes through the FILE LOAD consent/RESTORE path; N retires
           the offered game at once, so no later exit or cut offers it. */
        if (confirm_action == CONFIRM_RESUME) {
            if (key == 'y' || key == 'n') {
                confirm_action = CONFIRM_NONE;
                if (key == 'y') {
                    local_load_game(0);
                } else {
                    spectrum_recovery_retire();
                    notify_wait_msg(SPECTRUM_GUI_MSG_OPPONENT_READY_GO);
                }
                goto key_suppressed;
            }
            return 1u;
        }
#endif
        if (key == 'y') {
            if (confirm_action == CONFIRM_NOTE_SAVE) {
                /* The bare comment word ends one byte before the place
                   where any other note starts. */
                char *note = local_input + SPECTRUM_EDITOR_NOTE_PROMPT_LEN - 1u;

                confirm_action = CONFIRM_NONE;
                if (*note != '\0') {
                    ++note;
                }
                note_store(note);
                goto key_suppressed;
            }
            if (confirm_action == CONFIRM_FILE_ERASE) {
                uint8_t erased = fileui_erase_selected();
                if (erased == SPECTRUM_FILEUI_ACT_IO) {
                    confirm_action = CONFIRM_NONE;
                    fileui_io_error();
                    goto key_suppressed;
                }
                /* Erase is list maintenance: keep the browser open. */
                if (erased == SPECTRUM_FILEUI_ACT_FAIL) {
                    confirm_action = CONFIRM_NONE;
                    about_restore_game();
                    notify_error(spectrum_app_overlay_load_error);
                    goto key_suppressed;
                }
                goto reject_confirm;
            }
            if (confirm_action == CONFIRM_DISCONNECT) {
                confirm_action = CONFIRM_NONE;
                /* A chosen exit ends a live game for recovery. */
                spectrum_recovery_retire();
                disconnect_to_setup();
                goto key_suppressed;
            }
            return session_accept_confirm();
        } else if (key == 'n') {
reject_confirm:
            return session_reject_confirm();
        }
        return 1u;
    }

    /* Every local move, command, chat and start below relies on this gate
       for its peer check. */
    SESSION_PEER_GATE((uint8_t)(key == KEY_CANCEL), confirm_handled);

    /* Restore borrows app_workspace while TX or partial RX is pending. Keep
       FILE, editor and cursor input behind this gate until the transfer ends. */
    SESSION_TRANSFER_GATE((uint8_t)(key == KEY_CANCEL), confirm_handled, confirm_failed);

    if (spectrum_gui_fileui_visible()) {
        return fileui_process_key(key);
    }

    if (spectrum_help_active()) {
        if (key == SPECTRUM_GUI_KEY_MENU) {
            spectrum_help_close();
            spectrum_gui_restore_side_panels();
        } else {
            if (!spectrum_help_step(key)) {
                spectrum_gui_restore_side_panels();
            }
            goto key_suppressed;
        }
    }

    if (key == SPECTRUM_GUI_KEY_MENU && spectrum_editor_active) {
        input_stop_and_show_cursor();
    }
    key = spectrum_gui_handle_menu_key(key);
    if (key == 0u) {
        return 1u;
    }

    if (spectrum_editor_active) {
        if (key == KEY_CANCEL) {
            input_stop_and_show_cursor();
            return 1u;
        }
        if (key == 13u) {
            return input_submit();
        }
        if (spectrum_editor_active == SPECTRUM_EDITOR_PREVIEW) {
            netchesszx_input_edit_key_overlay(nav_key_alias(key));
        } else if (!spectrum_editor_append_hot(key)) {
            netchesszx_input_edit_key_overlay(key);
        }
        return 1u;
    }

    /* ENTER precedes the OVER gate: chatting stays possible after a game. */
    if (key == 13u) {
        SESSION_EDITOR_GATE(confirm_handled);
        cursor_hide();
        netchesszx_input_edit_begin_overlay(1u);
        notify_info_msg(SPECTRUM_GUI_MSG_TYPE_MOVE_CHAT);
        return 1u;
    }

    /* After the game BREAK leaves to Setup, also while the host waits for
       the answer to its restart request. */
    if (netchesszx_session_view()->game_over && key == KEY_CANCEL) {
        disconnect_to_setup();
        goto key_suppressed;
    }

    SESSION_GAME_OVER_GATE(confirm_handled);

#ifdef NETCHESSZX_HOST_SESSION_TEST
    if (key == SPECTRUM_GUI_KEY_MENU_STATS) {
        game_stats_open();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_ABOUT) {
        about_open();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_HELP) {
        help_open();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_FILE) {
        fileui_open();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_DISCC) {
        menu_disconnect();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_REST) {
        menu_reset();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_TAKEBACK) {
        menu_takeback();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_DRAW) {
        menu_draw();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_RESIGN) {
        menu_resign();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_NOTE) {
        menu_note();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_FLIP) {
        menu_flip();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_HINTS) {
        menu_hints();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_THEME) {
        menu_theme();
        return 1u;
    }
    if (key == SPECTRUM_GUI_KEY_MENU_ASSET) {
        menu_asset();
        return 1u;
    }
#endif

    key = nav_key_alias(key);

    if (key == 32u) {
        return cursor_select_or_move(key);
    }
    if (key == KEY_UP || key == KEY_DOWN || key == KEY_LEFT ||
        key == KEY_RIGHT) {
        cursor_move(key);
    }
confirm_handled:
    return 1u;
confirm_failed:
    return 0u;
key_suppressed:
    suppress_current_key();
    return 1u;
}
#endif

#if APP_COMPUTER
#ifdef NETCHESSZX_JOURNAL_HOOK
static uint8_t app_streq_peer(const char *name) NETCHESSZX_FASTCALL
{
    return spectrum_streq(name, netchesszx_peer_name);
}
#endif
#include "spectrum/app/computer.inc"
#endif

void spectrum_setup_preview_piece_set(uint8_t set) NETCHESSZX_FASTCALL
{
    if (set >= NETCHESSZX_PIECE_SET_COUNT) {
        return;
    }
    if (set == netchesszx_piece_set_index) {
        return;
    }
    if (!netchesszx_piece_set_load(set)) {
        notify_error_msg(SPECTRUM_GUI_MSG_SET_LOAD_FAILED);
        return;
    }
    netchesszx_piece_set_index = set;
#ifndef NETCHESSZX_HOST_SESSION_TEST
    if (spectrum_gui_are_board_pieces_visible()) {
        spectrum_gui_morph_board_pieces();
    }
#endif
}

void spectrum_setup_next_piece_set(void)
{
    uint8_t next_set = (uint8_t)(netchesszx_piece_set_index + 1u);
    if (next_set >= NETCHESSZX_PIECE_SET_COUNT) {
        next_set = 0u;
    }
    spectrum_setup_preview_piece_set(next_set);
}

static void status_show_endpoint(void)
{
    status_show_phase(STATUS_PHASE_CONNECTED);
}


#include "spectrum/session/transitions.inc"


/* === COLD DURING GAME: CPU === */

void spectrum_setup_apply_timezone(int8_t previous) NETCHESSZX_FASTCALL
#if APP_WAIT_ASM
    __naked
{
    (void)previous;
#asm
    push hl
    call _spectrum_net_clock_retry_cancel
    call _netchesszx_setup_time_commit
    ld a,l
    pop hl
    or a
    ret z
    push hl
    call _spectrum_net_runtime_clock_ready
    ld a,l
    pop hl
    or a
    jr z,l_timezone_retry
    ld a,(_netchesszx_timezone)
    cp 127
#if defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT)
    jp z,_spectrum_net_sync_time
#else
    jp z,_clock_sync_run
#endif
    ld b,a
    ld a,l
    cp 127
    jr z,l_timezone_retry
    ld a,b
    sub l
    ld l,a
    jp _spectrum_app_shift_clock
l_timezone_retry:
    ld a,(_setup_restart_requested)
    and 2
    ret nz
    jp _spectrum_net_clock_retry_start
#endasm
}
#else
{
    spectrum_link_clock_retry_cancel();
    if (netchesszx_setup_time_commit()) {
        if (spectrum_net_runtime_clock_ready()) {
            if (previous != NETCHESSZX_TIME_RTC &&
                netchesszx_timezone != NETCHESSZX_TIME_RTC) {
                spectrum_app_shift_clock(
                    (int8_t)(netchesszx_timezone - previous));
            } else if (netchesszx_timezone == NETCHESSZX_TIME_RTC) {
                (void)clock_sync_run();
            } else if (!(setup_restart_requested & SETUP_LINK_OFFLINE_BIT)) {
                spectrum_link_clock_retry_start();
            }
        } else if (!(setup_restart_requested & SETUP_LINK_OFFLINE_BIT)) {
            spectrum_link_clock_retry_start();
        }
    }
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
static void notify_control_timeout(uint8_t kind) __z88dk_fastcall __naked
{
    (void)kind;
#asm
    ld a,l
    push af
    call _spectrum_net_payload_scratch
    pop bc
    push hl
    push bc
    ld a,b
    and 3
    ld de,_NETCHESS_PROTO_TAKEBACK_PREFIX
    cp 3
    jr z,control_notice_prefix
    ld de,_NETCHESS_PROTO_NACK_RESET+5
    cp 1
    jr z,control_notice_prefix
    ld de,_NETCHESS_PROTO_DRAW
control_notice_prefix:
    push de
    push hl
    call _spectrum_append_text
    pop bc
    ld a,b
    and 3
    cp 3
    jr nz,control_notice_end
    dec hl
control_notice_end:
    ld de,_msg_control_expired
    bit 7,b
    jr z,control_notice_suffix
    ld de,_msg_control_cancelled
control_notice_suffix:
    push de
    push hl
    call _spectrum_append_text
    pop hl
    call _notify_info
    ret
#endasm
}
#else
static void notify_control_timeout(uint8_t kind) __z88dk_fastcall
{
    char *payload = spectrum_link_payload_scratch();
    uint8_t name = (uint8_t)(kind & 3u);
    char *end = spectrum_append_text(payload, name == 3u ? NETCHESS_PROTO_TAKEBACK :
                                            name == 1u ? msg_reset_wire : msg_draw);

    (void)spectrum_append_text(end, (kind & 0x80u) ? msg_control_cancelled : msg_control_expired);
    notify_info(payload);
}
#endif

static void wait_after_notice(void);

#if APP_WAIT_ASM
static uint8_t wait_notice_frames(uint8_t cancel_key) NETCHESSZX_FASTCALL __naked
{
    (void)cancel_key;
#asm
    ld b,250
    ld c,l
l_notice_frame:
    push bc
    call _spectrum_net_runtime_wait_frame
    ; wait_frame drains before the tick. Service RX again before polling.
    call _spectrum_net_background_drain_clock
    pop bc
    ld a,c
    or a
    jr z,l_notice_next
    push bc
    call _spectrum_input_poll_event
    pop bc
    ld a,l
    cp 0x8a
    ld l,1
    ret z
l_notice_next:
    djnz l_notice_frame
    ld l,b                  ; exhausted the 250 frames
    ret
#endasm
}
#else
static uint8_t wait_notice_frames(uint8_t cancel_key) NETCHESSZX_FASTCALL
{
    uint16_t wait_frames = 250u;

    while (wait_frames-- != 0u) {
        spectrum_frame_wait();
        spectrum_link_background_drain();
        spectrum_app_tick();
        spectrum_link_background_drain();
        if (cancel_key && spectrum_input_poll_event() == KEY_CANCEL) {
            return 1u;
        }
    }
    return 0u;
}
#endif

static uint8_t retry_after_error(const char *msg) NETCHESSZX_FASTCALL
{
    notify_error(msg);
    return wait_notice_frames(1u);
}

static void wait_after_notice(void)
{
    (void)wait_notice_frames(0u);
}

#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
#if !APP_COLD_ASM
static uint8_t clock_sync_run(void)
{
    if (netchesszx_timezone == NETCHESSZX_TIME_RTC) {
        netchesszx_rtc_available = spectrum_net_apply_rtc_clock();
        if (netchesszx_rtc_available) {
            return 1u;
        }
        netchesszx_timezone = netchesszx_timezone_last;
    }
    if (setup_restart_requested & SETUP_LINK_OFFLINE_BIT) {
        return 0u;
    }
    return spectrum_link_sync_time();
}
#else
static uint8_t clock_sync_run(void) __naked
{
#asm
    EXTERN _netchesszx_rtc_available
    EXTERN _netchesszx_timezone_last
    EXTERN _spectrum_net_apply_rtc_clock
    EXTERN _spectrum_net_sync_time
    ld a,(_netchesszx_timezone)
    cp 127                  ; NETCHESSZX_TIME_RTC
    jr nz,csr_net
    call _spectrum_net_apply_rtc_clock
    ld a,l
    ld (_netchesszx_rtc_available),a
    or a
    ld l,1
    ret nz
    ld a,(_netchesszx_timezone_last)
    ld (_netchesszx_timezone),a
csr_net:
    ld a,(_setup_restart_requested)
    and 2                   ; SETUP_LINK_OFFLINE_BIT
    ld l,0
    ret nz
    jp _spectrum_net_sync_time
#endasm
}
#endif
#endif

#ifndef NETCHESSZX_SPECTRANEXT
static void preflight_clock_line(const char *line) NETCHESSZX_FASTCALL
{
    spectrum_info_line(line);
    spectrum_frame_wait();
    spectrum_app_tick();
}

static void preflight_clock_run(void)
{
    preflight_clock_line(NETCHESSZX_PREFLIGHT_ROW_TIME_PREFIX "CLOCK WAIT");
    (void)clock_sync_run();
    preflight_clock_line(spectrum_net_runtime_clock_ready()
        ? NETCHESSZX_PREFLIGHT_ROW_TIME_PREFIX "CLOCK OK  "
        : NETCHESSZX_PREFLIGHT_ROW_TIME_PREFIX "CLOCK FAIL");
}
#endif

/* C first: tests/tools/test_setup_flow.py and test_spectranext_build.py read its text. */
#if !APP_COLD_ASM
static uint8_t connection_preflight_run(uint8_t quiet) NETCHESSZX_FASTCALL
{
    uint8_t rc;

    notify_info("");
    rc = spectrum_link_preflight_run(quiet);

    if (rc == SPECTRUM_LINK_PREFLIGHT_OK) {
        if (!quiet && !spectrum_net_runtime_clock_ready()) {
#ifdef NETCHESSZX_SPECTRANEXT
            (void)clock_sync_run();
#else
            preflight_clock_run();
#endif
        }
        return 1u;
    }
    if (rc == SPECTRUM_LINK_PREFLIGHT_RETRYING) {
        preflight_retry_msg = msg_retrying;
    } else if (rc == SPECTRUM_LINK_PREFLIGHT_OVL_FAIL) {
        preflight_retry_msg = spectrum_app_overlay_load_error;
        spectrum_gui_draw_status();
    } else {
        preflight_retry_msg = msg_preflight_failed;
    }
    return 0u;
}
#else
static uint8_t connection_preflight_run(uint8_t quiet) NETCHESSZX_FASTCALL __naked
{
    (void)quiet;
#asm
    EXTERN _spectrum_net_preflight_run
    EXTERN _spectrum_gui_draw_status
#ifdef NETCHESSZX_SPECTRANEXT
    EXTERN _spectrum_net_sync_time
#endif
    push hl                 ; save quiet
    ld hl,cpr_empty
    call _notify_info
    pop hl
    push hl                 ; keep quiet across preflight_run
    call _spectrum_net_preflight_run
    pop bc                  ; C = quiet
    ld a,l
    dec a                   ; SPECTRUM_LINK_PREFLIGHT_OK == 1
    jr nz,cpr_not_ok
    or c                    ; A == 0: Z iff quiet == 0
    jr nz,cpr_ret1
    call _spectrum_net_runtime_clock_ready
    ld a,l
    or a
#ifdef NETCHESSZX_SPECTRANEXT
    call z,_spectrum_net_sync_time
#else
    call z,_preflight_clock_run
#endif
cpr_ret1:
    ld l,1
    ret
cpr_not_ok:
    ld hl,_msg_retrying
    sub 1                   ; RETRYING (2) -> 0, C = 0
    jr z,cpr_store
    ld hl,_msg_preflight_failed
    sub 1                   ; OVL_FAIL (3) -> 0, C = 0
    jr nz,cpr_store
    ld hl,_spectrum_app_overlay_load_error
    scf                     ; C = 1: draw_status after storing
cpr_store:
    ld (_preflight_retry_msg),hl
    call c,_spectrum_gui_draw_status
    ld l,0
    ret
#ifndef NETCHESSZX_CLASSIC_BOOT
    PUBLIC _msg_preflight_failed
    PUBLIC _msg_retrying
_msg_preflight_failed:
    DEFM NETCHESSZX_UI_ERROR_PREFLIGHT
    DEFB 0
_msg_retrying:
    DEFM "RETRYING..."
#endif
cpr_empty:
    DEFB 0
#endasm
}
#endif

static void status_show_connection_setup(void)
{
    status_show_phase(STATUS_PHASE_CONNECTION_SETUP);
}

static void clear_disconnected_session_state(void)
{
    spectrum_help_close();
    local_turn = 0u;
    netchesszx_session_disconnected();
    GAME_STATE_CLEAR();
    netchesszx_session_peer_reset();
    status_phase_current &= SPECTRUM_STATUS_PHASE_MASK;
    SESSION_FORGET_DISCONNECTED_COLOR();
    pending_takeback_clear();
    spectrum_input_flush_until_release();
    spectrum_app_game_timer_stop();
}

static uint16_t mqtt_new_session_id(void)
{
    uint16_t prev = netchesszx_session_identity_mqtt_session_id();
    uint16_t id = *(volatile uint16_t *)0x5c78u;
    if (id == 0u) {
        id = 1u;
    }
    if (id == prev) {
        if (++id == 0u) {
            id = 1u;
        }
    }
    return id;
}

uint8_t spectrum_setup_start(uint8_t key) NETCHESSZX_FASTCALL
{
    spectrum_link_clock_retry_cancel();
    if (!netchesszx_setup_time_commit()) {
        return 0u;
    }
    netchesszx_session_set_id(0u);
    if (spectrum_setup_view.choice[SETUP_CHOICE_ROLE] == NETCHESSZX_SESSION_ROLE_JOIN) {
        netchesszx_session_forget_color();
    }
    netchesszx_session_set_mqtt_seat_probed(0u);
    suppress_key_until_release(key);
    return 1u;
}

#ifndef NETCHESSZX_HOST_SESSION_TEST
/* The browser and the replay only paint inside the board frame, so leaving
   them restores the board area (and the Next piece sprites) the way the
   in-game FILE menu does. */
static void setup_review_close(void)
{
#ifdef NETCHESSZX_NEXT_BANKING
    spectrum_presentation_restore_about(spectrum_board_cells());
#else
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
    spectrum_gui_restore_board_area();
#endif
    status_show_phase(STATUS_PHASE_GAME_SETUP);
    suppress_current_key();
}

/* The browser cannot go on (overlay load or refresh failed). */
#if !APP_LOW_ASM
static void setup_review_fail(void)
{
    setup_review_close();
    notify_error(spectrum_app_overlay_load_error);
}
#else
static void setup_review_fail(void) __naked
{
#asm
    call _setup_review_close
    jp gsr_notify
#endasm
}
#endif

#ifdef NETCHESSZX_SPECTRANEXT
static void setup_lobby_finish(uint8_t want) NETCHESSZX_FASTCALL;
#endif

void spectrum_setup_info(uint8_t mode) NETCHESSZX_FASTCALL;

#if !APP_COLD_ASM
#ifndef NETCHESSZX_SPECTRANEXT
static void setup_restore_idle(void)
{
    uint8_t online = (uint8_t)!(setup_restart_requested & SETUP_LINK_OFFLINE_BIT);

    spectrum_setup_redraw();
    if (online) {
        notify_info_msg(SPECTRUM_GUI_MSG_SETUP_KEYS);
        if (!spectrum_net_runtime_clock_ready()) {
            spectrum_link_clock_retry_start();
        }
    } else {
        notify_info(preflight_retry_msg == spectrum_app_overlay_load_error
                        ? spectrum_app_overlay_load_error
                        : msg_preflight_failed);
    }
}
#endif

void spectrum_setup_info(uint8_t mode) NETCHESSZX_FASTCALL
{
    spectrum_link_clock_retry_cancel();
#ifndef NETCHESSZX_SPECTRANEXT
    if (mode) {
        spectrum_update_manual(mode);
        setup_restore_idle();
    }
#else
    (void)mode;
#endif
    suppress_current_key();
}
#else
typedef char setup_info_asm_check[
    sizeof(setup_restart_requested) == 1u &&
    SETUP_LINK_OFFLINE_BIT == 2u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SETUP_KEYS, SPECTRUM_GUI_MSG_KIND_INFO) == 0x0033u
    ? 1 : -1];

void spectrum_setup_info(uint8_t mode) NETCHESSZX_FASTCALL __naked
{
    (void)mode;
#asm
    push hl
    call _spectrum_net_clock_retry_cancel
    pop hl
#ifndef NETCHESSZX_SPECTRANEXT
    ld a,l
    or a
    jr z,sri_done
    call _spectrum_update_manual
    call _spectrum_setup_redraw
    ld a,(_setup_restart_requested)
    and 2                   ; SETUP_LINK_OFFLINE_BIT
    jr nz,sri_offline
    ld hl,0x0033            ; SPECTRUM_GUI_MSG_SETUP_KEYS, INFO
    call _spectrum_gui_notify_msg
    call _spectrum_net_runtime_clock_ready
    dec l
    call nz,_spectrum_net_clock_retry_start
    jr sri_done
sri_offline:
    call ssr_notify_offline
sri_done:
#endif
    jp _suppress_current_key
#endasm
}
#endif

uint8_t spectrum_setup_review(uint8_t key) NETCHESSZX_FASTCALL
{
    (void)key;
    spectrum_link_clock_retry_cancel();
#ifdef NETCHESSZX_SPECTRANEXT
    setup_lobby_finish(0u);
#endif
    spectrum_presentation_hide_board();
    spectrum_gui_show_fileui();
    if (!spectrum_fileui_open_review()) {
        setup_review_fail();
    }
    suppress_current_key();
    return 0u;
}

void spectrum_setup_help(void)
{
    spectrum_link_clock_retry_cancel();
    (void)spectrum_help_open(0u);
}

/* A replay blanks the Setup panel and uses the status/input rows, so it
   rebuilds Setup and closes the browser. A game rejected during validation
   leaves its reason on the status row and the list open for another pick.
   Either way the engine board and the log arena (the study workspace) are
   reset. */
static uint8_t review_reason_shown;

/* C first: tests/tools/test_setup_flow.py reads its text. */
#if !APP_FILE_KEYS_ASM
static void setup_review_key(uint8_t key) NETCHESSZX_FASTCALL
{
    uint8_t action;

    /* Error notices never expire: the next key puts the list's notice back
       over a rejected game's reason. */
    if (review_reason_shown) {
        review_reason_shown = 0u;
        notify_info_msg(SPECTRUM_GUI_MSG_SELECT_OPTIONS);
    }
    if (confirm_action == CONFIRM_FILE_ERASE) {
        /* Erase? Y/N for the selected game or PGN; the list stays open. */
        confirm_action = CONFIRM_NONE;
        if (netchesszx_confirm_key_alias(key) == 'y') {
            action = fileui_erase_selected();
            if (action == SPECTRUM_FILEUI_ACT_IO) {
                goto io_error;
            }
            if (action == SPECTRUM_FILEUI_ACT_FAIL) {
                setup_review_fail();
                return;
            }
        }
        notify_info_msg(SPECTRUM_GUI_MSG_SELECT_OPTIONS);
        goto done;
    }
    if (key == FILEUI_CLOSE_KEY || key == SPECTRUM_GUI_KEY_MENU_FILE) {
        setup_review_close();
        return;
    }
    action = spectrum_fileui_send_key(key);
    if (action == SPECTRUM_FILEUI_ACT_ERASE) {
        confirm_action = CONFIRM_FILE_ERASE;
        notify_error_msg(SPECTRUM_GUI_MSG_ERASE_CONFIRM);
    } else if (action == SPECTRUM_FILEUI_ACT_LOAD) {
        /* The study validates the whole game before it shows anything. */
        spectrum_gui_set_status("VALIDATING GAME...");
        action = spectrum_study_run(spectrum_fileui_selected_name());
        spectrum_board_reset();
        spectrum_gui_reset_logs();
        if (action & 1u) {
            spectrum_setup_redraw();
            spectrum_gui_set_input("");
            /* Paint normal help first: a failed FILE reopen must keep its error. */
            if (!(action & 2u)) {
                notify_info_msg((action & 8u) ? SPECTRUM_GUI_MSG_SELECT_OPTIONS
                                              : SPECTRUM_GUI_MSG_SETUP_KEYS);
            }
            if (action & 8u) {
                spectrum_setup_review(0u);
            } else {
                setup_review_close();
            }
        }
        if (action & 4u) {
            notify_error(spectrum_app_overlay_load_error);
        }
        review_reason_shown = (uint8_t)((action & 3u) == 2u);
    } else if (action == SPECTRUM_FILEUI_ACT_IO) {
io_error:
        fileui_io_error();
        review_reason_shown = 1u;
    } else if (action == SPECTRUM_FILEUI_ACT_FAIL) {
        setup_review_fail();
    }
done:
    suppress_current_key();
}
#else
typedef char setup_review_key_check[sizeof(review_reason_shown) == 1u ? 1 : -1];

/* L = key. The erase prompt is the one of fileui_process_key(); the study
   result keeps the action in the frame. */
static void setup_review_key(uint8_t key) NETCHESSZX_FASTCALL __naked
{
    (void)key;
#asm
    ld a,(_review_reason_shown)
    or a
    jr z,srk_confirm
    push hl                 ; the key
    xor a
    ld (_review_reason_shown),a
    ld hl,0x0002            ; SELECT_OPTIONS, info
    call _spectrum_gui_notify_msg
    pop hl
srk_confirm:
    ld a,(_confirm_action)
    cp 10                   ; CONFIRM_FILE_ERASE
    jr nz,srk_key
    xor a
    ld (_confirm_action),a
    call _netchesszx_confirm_key_alias
    ld a,l
    cp 0x79                 ; y
    jr nz,srk_select
    call _fileui_erase_selected
    ld a,l
    cp 0xfe                 ; ACT_IO
    jr z,srk_io
    inc a                   ; ACT_FAIL
    jp z,_setup_review_fail
srk_select:
    ld hl,0x0002            ; SELECT_OPTIONS, info
    call _spectrum_gui_notify_msg
    jp _suppress_current_key
srk_key:
    ld a,l
    cp 0x8a                 ; the close key
    jp z,_setup_review_close
    cp 0x91                 ; MENU_FILE
    jp z,_setup_review_close
    push af
    inc sp
    call _spectrum_fileui_send_key
    inc sp
    ld a,l
    cp 3                    ; ACT_ERASE
    jp z,afk_erase
    dec a                   ; ACT_LOAD
    jr z,srk_load
    cp 0xfd                 ; ACT_IO
    jr z,srk_io
    cp 0xfe                 ; ACT_FAIL
    jp nz,_suppress_current_key
    call _setup_review_fail
    jp _suppress_current_key
srk_io:
    call _fileui_io_error
srk_reason_set:
    ld a,1
srk_reason:
    ld (_review_reason_shown),a
    jp _suppress_current_key
srk_load:
    ld hl,srk_validating
    call _spectrum_gui_set_status
    call _spectrum_fileui_selected_name
    call _spectrum_study_run
    ld a,l
    push af                 ; the study result
    call _spectrum_board_reset
    call _spectrum_gui_reset_logs
    pop af
    push af
    rra                     ; bit 0: replayed
    jr nc,srk_loaded
    call _spectrum_setup_redraw
    ld hl,srk_empty
    call _spectrum_gui_set_input
    pop af
    push af
    ld hl,0x0002            ; SELECT_OPTIONS, info
    bit 3,a                 ; bit 3: reopen the list
    jr nz,srk_reopen
    bit 1,a                 ; bit 1: keep the error
    ld l,0x33               ; SETUP_KEYS, info
    call z,_spectrum_gui_notify_msg
    call _setup_review_close
    jr srk_loaded
srk_reopen:
    bit 1,a
    call z,_spectrum_gui_notify_msg
    ld l,0
    call _spectrum_setup_review
srk_loaded:
    pop af
    push af
    bit 2,a                 ; bit 2: the overlay failed
    ld hl,_spectrum_app_overlay_load_error
    call nz,_notify_error
    pop af
    and 3                   ; a rejected game shows its reason
    cp 2
    jr z,srk_reason_set
    xor a
    jr srk_reason
srk_validating:
    DEFM "VALIDATING GAME..."
srk_empty:
    DEFB 0
#endasm
}
#endif
#endif

#ifdef NETCHESSZX_SPECTRANEXT
/* Setup's CODE row: ON registers the MATCH lobby at once and steps it
   until the controller's code arrives, which the row then shows; OFF,
   JOIN, another LINK, offline or leaving Setup other than through CREATE
   cancels the lobby, one step per idle frame so the keys stay live. The
   lobby goes without the role mark, so no guest's picker lists it and NAME
   and COLOR stay free: START adds the mark, keeping the code, and only then
   can a guest join. Ten seconds without a code (no socket, no controller)
   close the lobby with CONNECTION FAILED; it stays closed until CODE goes
   through OFF. */
#define SETUP_LOBBY_GIVE_UP 500u
#ifdef NETCHESSZX_FIXED_LOW_RAM
/* The stack gap is SpectraNext's binding limit and Setup runs after the load. */
#define SETUP_LOBBY_AT(offset) \
    __at(NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_ADDR + (offset))
typedef char setup_lobby_dat_spare_check[
    6u <= NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_SIZE ? 1 : -1];
#else
#define SETUP_LOBBY_AT(offset)
#endif
/* Offset 0 is netchesszx_setup_lobby, which the overlay reads. */
static SETUP_LOBBY_AT(1u) uint8_t setup_lobby_failed;
static SETUP_LOBBY_AT(2u) uint8_t setup_lobby_cancel;
static SETUP_LOBBY_AT(3u) uint8_t setup_lobby_shown;
static SETUP_LOBBY_AT(4u) uint16_t setup_lobby_ticks;

/* Starts or steps the lobby's close. A pending close already has
   the lobby byte clear, so clearing it again changes nothing. */
static void setup_lobby_close(void)
{
    netchesszx_setup_lobby = 0u;
    setup_lobby_cancel = spectrum_net_match_setup(0u);
}

static void setup_lobby_sync(uint8_t want) NETCHESSZX_FASTCALL
{
    if (setup_lobby_cancel) {
        setup_lobby_close();
        return;
    }
    if (!want) {
        setup_lobby_failed = 0u;
        if (netchesszx_setup_lobby) {
            setup_lobby_close();
        }
        return;
    }
    if (setup_lobby_failed) {
        return;
    }
    if (!netchesszx_setup_lobby) {
        spectrum_link_clock_retry_cancel();
        netchesszx_setup_lobby = NETCHESSZX_SETUP_LOBBY_QUIET;
        setup_lobby_ticks = 0u;
        netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                     NETCHESSZX_TRANSPORT_DIRECT,
                                     spectrum_setup_view.choice[SETUP_CHOICE_COLOR]);
        /* Low RAM holds no lobby yet: register before the first step. */
        (void)spectrum_link_listen();
    }
    (void)spectrum_net_match_setup(1u);
    if (netchesszx_match_code[0] == '\0') {
        /* Not there yet, or a controller failure dropped it and the lobby
           registers again: the next code repaints the row. */
        setup_lobby_shown = 0u;
        if (++setup_lobby_ticks == SETUP_LOBBY_GIVE_UP) {
            setup_lobby_failed = 1u;
            setup_lobby_close();
            netchesszx_setup_render_edit_line(SETUP_ROW_LINK_SECOND);
            notify_error(msg_connect_failed);
        } else if ((setup_lobby_ticks & 15u) == 0u) {
            /* Waiting: one more dot every 16 frames, none after three. */
            netchesszx_setup_render_edit_line(
                (uint16_t)(((setup_lobby_ticks >> 4) & 3u) << 8) |
                SETUP_ROW_LINK_SECOND);
        }
    } else if (!setup_lobby_shown) {
        setup_lobby_shown = 1u;
        netchesszx_setup_render_edit_line(SETUP_ROW_LINK_SECOND);
        netchesszx_setup_paint_attrs();
    }
}

/* Leaving Setup: a closing lobby finishes first; the next screen owns the
   socket. */
static void setup_lobby_finish(uint8_t want) NETCHESSZX_FASTCALL
{
    setup_lobby_sync(want);
    while (setup_lobby_cancel) {
        setup_lobby_close();
        spectrum_net_runtime_wait_frame();
    }
}

#if !APP_COLD_ASM
static uint8_t setup_lobby_wanted(uint8_t online) NETCHESSZX_FASTCALL
{
    if (!online || !netchesszx_link_match || !netchesszx_match_code_on ||
        !(spectrum_setup_view.visible_mask & (1u << SETUP_ROW_LINK_SECOND))) {
        return 0u;
    }
    return (uint8_t)(spectrum_setup_view.choice[SETUP_CHOICE_ROLE] ==
                     NETCHESSZX_SESSION_ROLE_HOST);
}
#endif
#endif

/* C first: tests/tools/test_setup_flow.py reads its text. */
#if !APP_COLD_ASM
static uint8_t session_setup_run(uint8_t config_state, uint8_t online)
{
    uint8_t key;
    uint8_t requested_set = netchesszx_piece_set_index;

    netchesszx_piece_set_index = 0xffu;
    if (!netchesszx_piece_set_load(requested_set)) {
        requested_set = NETCHESSZX_PIECE_SET_STD;
        (void)netchesszx_piece_set_load(requested_set);
    }
    netchesszx_piece_set_index = requested_set;
    if (!online) {
        setup_restart_requested |= SETUP_LINK_OFFLINE_BIT;
    } else {
        setup_restart_requested &= (uint8_t)~SETUP_LINK_OFFLINE_BIT;
    }
#ifdef NETCHESSZX_SPECTRANEXT
    /* A CREATE cancelled before the overlay took START's announce. */
    netchesszx_setup_lobby = 0u;
#endif
    spectrum_setup_open(config_state);
    spectrum_board_reset();
    {
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
        uint8_t view_rejected = spectrum_setup_apply_initial_view();
#endif
        spectrum_gui_animate_board_pieces();
        status_show_phase(STATUS_PHASE_GAME_SETUP);
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
        {
            uint8_t upd_notice = spectrum_update_take_notice();
#endif
        if (config_state == SPECTRUM_CONFIG_STATE_INVALID) {
            notify_error_msg(SPECTRUM_GUI_MSG_CONFIG_INVALID);
        } else if (config_state == SPECTRUM_CONFIG_STATE_IO) {
            notify_error_msg(SPECTRUM_GUI_MSG_CONFIG_IO);
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
        } else if (!view_rejected) {
#else
        } else {
#endif
            if (online) {
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
                if (!upd_notice) {
                    notify_info_msg(SPECTRUM_GUI_MSG_SETUP_KEYS);
                }
#else
                notify_info_msg(SPECTRUM_GUI_MSG_SETUP_KEYS);
#endif
            } else {
                /* Why GAME offers only REVIEW and CPU. */
                notify_info(preflight_retry_msg == spectrum_app_overlay_load_error
                                ? spectrum_app_overlay_load_error
                                : msg_preflight_failed);
            }
        }
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
        }
#endif
    }
    suppress_current_key();

    while (1) {
        key = spectrum_input_poll_event();
        if (key == 0u) {
            spectrum_net_runtime_wait_frame();
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
            spectrum_update_pulse();
#endif
#ifdef NETCHESSZX_SPECTRANEXT
            setup_lobby_sync(setup_lobby_wanted(online));
#endif
            continue;
        }
#ifndef NETCHESSZX_HOST_SESSION_TEST
        {
            uint8_t page = spectrum_gui_about_visible();
            if (page == 2u) {
                setup_review_key(key);
                continue;
            }
        }
#endif
        if (spectrum_setup_step(key)) {
#ifdef NETCHESSZX_SPECTRANEXT
            /* Setup leaves only through START: CREATE waits on the live
               lobby, anything else cancels it. */
            setup_lobby_finish(setup_lobby_wanted(online));
#else
            (void)online;
#endif
            setup_restart_requested &= (uint8_t)~SETUP_LINK_OFFLINE_BIT;
#if APP_COMPUTER
            if (spectrum_setup_view.defined_mask & SETUP_GAME_COMPUTER) {
                setup_restart_requested = 4u;
                /* MOVES and STJ2 INFO share the opponent's name until LEAVE. */
                memcpy(netchesszx_peer_name, "SHATRANJ", 9u);
                /* TIME_CONFIG restores CPU on the next Setup. */
                return (uint8_t)((SPECTRUM_CONFIG_STATE_SAVED | 8u) ^ spectrum_setup_view.config_dirty);
            }
#endif
            return (uint8_t)(SPECTRUM_CONFIG_STATE_SAVED ^ spectrum_setup_view.config_dirty);
        }
    }
}
#else
static uint8_t session_setup_run(uint8_t config_state, uint8_t online) __naked
{
    (void)config_state;
    (void)online;
#asm
    EXTERN _spectrum_setup_open
    EXTERN _spectrum_gui_animate_board_pieces
    EXTERN _spectrum_setup_step
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    EXTERN _spectrum_update_pulse
#endif
#ifdef NETCHESSZX_BOARD_3D
    EXTERN _spectrum_setup_apply_initial_view
#endif
    ld hl,_netchesszx_piece_set_index
    ld a,(hl)
    ld (hl),0xff
    push af
    ld l,a
    call _netchesszx_piece_set_load
    pop af
    inc l
    dec l
    jr nz,ssr_set_ok
    ld l,0                  ; NETCHESSZX_PIECE_SET_STD
    call _netchesszx_piece_set_load
    xor a
ssr_set_ok:
    ld (_netchesszx_piece_set_index),a
    pop bc
    pop de                  ; E = config_state, D = online
    push de
    push bc
    ld hl,_setup_restart_requested
    res 1,(hl)              ; SETUP_LINK_OFFLINE_BIT
    inc d
    dec d
    jr nz,ssr_open
    set 1,(hl)
ssr_open:
#ifdef NETCHESSZX_SPECTRANEXT
    xor a
    ld (APP_COLD_SETUP_LOBBY_ADDR),a
#endif
    push de
    ld l,e
    call _spectrum_setup_open
    call _spectrum_board_reset
#ifdef NETCHESSZX_BOARD_3D
    call _spectrum_setup_apply_initial_view
    push hl                 ; L = view_rejected
#endif
    call _spectrum_gui_animate_board_pieces
    ld l,1                  ; STATUS_PHASE_GAME_SETUP
    call _status_show_phase
#ifdef NETCHESSZX_BOARD_3D
    pop bc                  ; C = view_rejected
#endif
    pop de                  ; E = config_state, D = online
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    push bc
    push de
    call _spectrum_update_take_notice
    ld a,l
    pop de
    pop bc
    ld b,a                  ; B = upd_notice
#endif
#ifdef NETCHESSZX_SPECTRANEXT
    push de                 ; keep online in D across notice and loop
#endif
    ld a,e
    cp 4                    ; SPECTRUM_CONFIG_STATE_INVALID
    ld hl,0x012c            ; CONFIG_INVALID, error
    jr z,ssr_msg
    cp 5                    ; SPECTRUM_CONFIG_STATE_IO
    ld hl,0x012e            ; CONFIG_IO, error
    jr z,ssr_msg
#ifdef NETCHESSZX_BOARD_3D
    inc c
    dec c
    jr nz,ssr_notice_done
#endif
    inc d
    dec d
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    jr z,ssr_offline
    dec b
    jr z,ssr_notice_done
    ld hl,0x0033            ; SETUP_KEYS, info
    jr ssr_msg
ssr_offline:
#else
    ld hl,0x0033            ; SETUP_KEYS, info
    jr nz,ssr_msg
#endif
    call ssr_notify_offline
    jr ssr_notice_done
ssr_msg:
    call _spectrum_gui_notify_msg
ssr_notice_done:
    call _suppress_current_key
ssr_loop:
    call _spectrum_input_poll_event
    ld a,l
    or a
    jr nz,ssr_have_key
    call _spectrum_net_runtime_wait_frame
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    call _spectrum_update_pulse
#endif
#ifdef NETCHESSZX_SPECTRANEXT
    pop de
    push de
    ld l,d
    call ssr_lobby_wanted
    call _setup_lobby_sync
#endif
    jr ssr_loop
ssr_have_key:
    push hl
    call _spectrum_gui_about_visible
    ld a,l
    pop hl
    cp 2
    jr nz,ssr_step
    call _setup_review_key
    jr ssr_loop
ssr_step:
    call _spectrum_setup_step
    ld a,l
    or a
    jr z,ssr_loop
#ifdef NETCHESSZX_SPECTRANEXT
    pop de
    ld l,d
    call ssr_lobby_wanted
    call _setup_lobby_finish
#endif
    ld hl,_setup_restart_requested
    res 1,(hl)
#if APP_COMPUTER
    ld a,(_spectrum_setup_view + 16) ; high byte of defined_mask
    and 0x40                         ; SETUP_GAME_COMPUTER == 0x4000
    ld a,3                           ; SPECTRUM_CONFIG_STATE_SAVED (keeps Z)
    jr z,ssr_ret
    ld (hl),4
    ld hl,ssr_shatranj
    ld de,APP_COLD_PEER_NAME_ADDR
    ld bc,9
    ldir
    ld a,11                          ; SPECTRUM_CONFIG_STATE_SAVED | 8u
ssr_ret:
#else
    ld a,3
#endif
    ld hl,_spectrum_setup_view + 33  ; config_dirty
    xor (hl)
    ld l,a
    ret
ssr_notify_offline:
    ld hl,(_preflight_retry_msg)
    ld de,_spectrum_app_overlay_load_error
    or a
    sbc hl,de
    jr z,ssr_offline_info
    ld de,_msg_preflight_failed
ssr_offline_info:
    ex de,hl
    jp _notify_info
#ifdef NETCHESSZX_SPECTRANEXT
ssr_lobby_wanted:
    ld a,l
    or a
    ret z
    ld a,(APP_COLD_LINK_MATCH_ADDR)
    or a
    jr z,ssr_lw_no
    ld a,(APP_COLD_MATCH_CODE_ON_ADDR)
    or a
    jr z,ssr_lw_no
    ld a,(_spectrum_setup_view + 17) ; visible_mask low byte
    and 4                            ; 1 << SETUP_ROW_LINK_SECOND
    jr z,ssr_lw_no
    ld a,(_spectrum_setup_view)      ; choice[SETUP_CHOICE_ROLE]
    or a                             ; NETCHESSZX_SESSION_ROLE_HOST == 0
    ld l,1
    ret z
ssr_lw_no:
    ld l,0
    ret
#endif
#if APP_COMPUTER
ssr_shatranj:
    DEFM "SHATRANJ"
    DEFB 0
#endif
#endasm
}
#endif

/* READY_GO is the host's peer-ready notice. Before any game or clock starts,
   the host offers its newest checkpoint instead; accepting reuses LOAD. */
static void ready_notice(uint8_t message) NETCHESSZX_FASTCALL
{
#ifdef NETCHESSZX_RECOVERY
    if (message == SPECTRUM_GUI_MSG_OPPONENT_READY_GO &&
        spectrum_recovery_read(0)) {
        confirm_action = CONFIRM_RESUME;
        notify_error_msg(SPECTRUM_GUI_MSG_RESUME_OFFER);
        return;
    }
#endif
    spectrum_audio_cue(AUDIO_CUE_CONNECT);
    notify_wait_msg(message);
}

/* C first: tests/tools/test_next_flip_sprite_slots.py reads its text. */
#if !APP_SAVELOAD_ASM
static BOARD_APPLY_RESULT apply_takeback_snapshot(void)
{
    if (takeback_snapshot_ply == 0u) {
        return BOARD_APPLIED;
    }
    movement_hints_clear();
    pending_local_clear();
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    if (!spectrum_board_undo_restore(&spectrum_stats_undo)) {
        return 0u;
    }
#else
    (void)spectrum_board_undo_restore(&spectrum_stats_undo);
#endif
    netchesszx_session_takeback_committed(
        (uint16_t)(takeback_snapshot_ply - 1u));
    game_check_state = takeback_snapshot_check_state;
    spectrum_gui_add_chat(
        (char)((takeback_snapshot_local == netchesszx_local_is_white() ? 'W' : 'B') |
               NETCHESSZX_CHAT_EVENT_SIDE_FLAG),
        NETCHESS_PROTO_TAKEBACK);
    spectrum_gui_remove_last_move(takeback_snapshot_ply);
    spectrum_journal_after_takeback();
    takeback_clear();
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
    spectrum_gui_redraw_board_squares();
    spectrum_app_move_timer_reset();
    turn_set_notice(TURN_NOTICE(local_turn_now(),
                                GAME_TURN_NOTICE_ALLOWED()));
    recovery_checkpoint();
    game_stats_refresh();
    return BOARD_APPLIED;
}
#else
static BOARD_APPLY_RESULT apply_takeback_snapshot(void) __naked
{
#asm
    ld hl,(_takeback_snapshot_ply)
    ld a,h
    or l
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    ld l,1
#endif
    ret z
    call _movement_hints_clear
    call _pending_local_clear
    ld hl,_spectrum_stats_undo
    call _spectrum_board_undo_restore
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    ld a,l
    or a
    ret z
#endif
    ld hl,(_takeback_snapshot_ply)
    dec hl
    call _session_commit_takeback
    ld a,(_takeback_snapshot_check_state)
    ld (_game_check_state),a
    call _session_fact_local_color
    ld a,l
    sub 1
    sbc a,a
    and 1
    ld hl,_takeback_snapshot_local
    cp (hl)
    ld a,0xd7
    jr z,ats_side
    ld a,0xc2
ats_side:
    ld hl,ats_takeback
    push hl
    push af
    inc sp
    call _spectrum_gui_add_chat
    pop af
    inc sp
    ld hl,(_takeback_snapshot_ply)
    call _spectrum_gui_remove_last_move
#ifdef NETCHESSZX_JOURNAL_HOOK
    call _spectrum_journal_after_takeback
#endif
    call _takeback_clear
    call _spectrum_gui_redraw_board_squares
    call _spectrum_app_move_timer_reset
    call _local_turn_now
    ld h,1
    ld a,(_game_check_state)
    dec a
    jr nz,ats_notice
    ld h,a
ats_notice:
    call _turn_set_notice
#ifdef NETCHESSZX_RECOVERY
    call _recovery_checkpoint
#endif
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    call _game_stats_refresh
    ld l,1
    ret
#else
    jp _game_stats_refresh
#endif
ats_takeback:
    DEFM "TAKEBACK",0
#endasm
}
#endif

#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)
static uint8_t send_busy_move_reply(const char *ply, uint8_t control)
{
    char *payload;

    if (!netchesszx_session_format_busy(ply)) {
        return 0u;
    }
    payload = spectrum_link_payload_scratch();
    spectrum_append_text(payload,
        (const char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR);
    return control ? session_tcp_control_reply(payload) : session_tcp_reply(payload);
}
#else
static uint8_t send_busy_move_reply(const char *ply, uint8_t control)
{
    char *payload = spectrum_link_payload_scratch();
    char *out = payload;

    out = spectrum_append_text(out, NETCHESS_PROTO_NACK_PREFIX);
    out = spectrum_append_text(out, ply);
    out = spectrum_append_text(out, msg_nack_reset_busy + 10); /* " BUSY" */
    return control ? session_tcp_control_reply(payload) : session_tcp_reply(payload);
}
#endif

static void board_view_local(void)
{
    spectrum_gui_set_board_view((uint8_t)!netchesszx_local_is_white());
}

static void reset_board_moves_chat(void)
{
    spectrum_board_reset();
    GAME_STATE_CLEAR();
    spectrum_gui_reset_logs();
}

#ifdef NETCHESSZX_RECOVERY
static void recovery_notify(void)
{
    if (recovery_state & RECOVERY_NOTICE_PENDING) {
        recovery_state &= (uint8_t)~RECOVERY_NOTICE_PENDING;
        notify_error_msg(SPECTRUM_GUI_MSG_RECOVERY_FAILED);
    }
}
#endif

#if defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
static void app_classic_cold_strings(void) __naked
{
#asm
    PUBLIC _msg_connect_failed
    PUBLIC _msg_preflight_failed
    PUBLIC _msg_retrying
_msg_connect_failed:
    defm "Connection failed",0
_msg_preflight_failed:
    defm "ESP/WiFi failed",0
_msg_retrying:
    defm "RETRYING...",0
#endasm
}
#endif

#if !APP_COLD_ASM
static void handle_opponent_disconnected_with(const char *message)
{
    confirm_action = CONFIRM_NONE;
    /* The empty-board repaint below leaves the cursor's lit file and rank
       (2D labels, 3D band), so drop the cursor while the turn is ours. */
    if (local_turn) {
        cursor_hide();
    }
    clear_disconnected_session_state();
    edit_stop_clear();
    reset_board_moves_chat();
    /* The peer name is gone; the listen/reconnect wait that follows never
       restores the side panels, so repaint the MOVES header here. */
    spectrum_gui_moves_header();
    spectrum_gui_hide_board_pieces();
    restore_about_full_board_if_visible();
    spectrum_gui_set_connected(0u);
    spectrum_audio_cue(AUDIO_CUE_LOST);
    notify_error(message);
}
#else
static void handle_opponent_disconnected_with(const char *message) __naked
{
    (void)message;
#asm
    xor a                   ; CONFIRM_NONE
    ld (_confirm_action),a
    ld a,(_local_turn)
    or a
    call nz,_cursor_hide
    call _clear_disconnected_session_state
    call _edit_stop_clear
    call _reset_board_moves_chat
    call _spectrum_gui_moves_header
    call _spectrum_gui_hide_board_pieces
    call _restore_about_full_board_if_visible
    ld l,0
    call _spectrum_gui_set_connected
    ld l,7                  ; AUDIO_CUE_LOST
    call _spectrum_audio_cue
    pop bc
    pop hl
    push hl
    push bc
    jp _notify_error
#endasm
}
#endif

static void handle_opponent_disconnected(void)
{
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    handle_opponent_disconnected_with(disconnect_message);
    disconnect_message = msg_connection_lost;
#else
    handle_opponent_disconnected_with(msg_connection_lost);
#endif
}

static void mqtt_peer_reset_wait_state(void)
{
    status_phase_current &= SPECTRUM_STATUS_PHASE_MASK;
    confirm_action = CONFIRM_NONE;
    spectrum_gui_hide_menu();
    if (local_turn) {
        cursor_hide();
    }
    netchesszx_session_peer_reset();
    spectrum_gui_moves_header();
    netchesszx_session_peer_wait();
    pending_takeback_clear();
    spectrum_app_game_timer_stop();
    reset_board_moves_chat();
    spectrum_gui_hide_board_pieces();
    local_controls_reset(0u);
    restore_about_full_board_if_visible();
    spectrum_gui_set_connected(1u);
    status_show_endpoint();
}

static void mqtt_peer_disconnected_wait(void)
{
    mqtt_peer_reset_wait_state();
    spectrum_audio_cue(AUDIO_CUE_LOST);
    notify_error(msg_connection_lost);
    wait_after_notice();
    notify_wait_opponent();
}


extern uint8_t mqtt_payload_count;

#if APP_LOOP_ASM
#include "spectrum/app/message_loop_asm.inc"
#else
static void game_message_loop(void)
{
    char *payload = spectrum_link_payload_scratch();
    netchesszx_session_ping_t ping;
    uint8_t poll_status;
    uint8_t dispatch_status;
    const uint8_t pending_retry_period = PENDING_RETRY_POLLS;
    netchesszx_session_schedule_t schedule;

    netchesszx_session_event_t event;
    netchesszx_session_poll_result_t poll;

    SESSION_SCHEDULE_BEGIN(&schedule, pending_retry_period, CONTROL_DECISION_FRAMES);

    /* The panels are normally on screen already (Setup exit, or the previous
       session's teardown): rebuilding them here blanked and repainted the
       whole MOVES header at the instant the opponent connected. */
    if (!spectrum_gui_side_panels_visible()) {
        spectrum_gui_restore_side_panels();
    }
    reset_board_moves_chat();
    netchesszx_session_loop_begin();
    clear_disconnected_session_state();
    if (netchesszx_session_identity_host_color_ready()) {
        board_view_local();
    }
    spectrum_gui_set_connected(netchesszx_transport_is_mqtt() ? 1u : 2u);
    status_show_endpoint();
    /* Peer is not confirmed at connect time: show "waiting" until the direct
       guest HELLO arrives (host) or the host HELLO arrives (guest). The
       "press SPACE" prompt is raised later, once peer ready is set. */
    notify_wait_msg(SPECTRUM_GUI_MSG_WAITING_OPPONENT);
    local_controls_reset(0u);
    netchesszx_session_ping_reset(&ping);
    HOST_SESSION_EXPOSE_PING(&ping);
    if (!session_begin_link()) {
        return;
    }

    while (1) {
        spectrum_app_tick();
        spectrum_journal_notify();
        recovery_notify();
        SESSION_PENDING_STEP(&schedule, pending_retry_period,
                             CONTROL_DECISION_FRAMES, dispatch_status);
        if (!dispatch_status) {
            return;
        }
        if (!netchesszx_transport_is_mqtt() || mqtt_payload_count == 0u) {
            dispatch_status = process_local_key(spectrum_input_poll_event());
            if (!dispatch_status) {
                goto disconnected;
            }
            if (dispatch_status == LOCAL_KEY_CHAT_SENT) {
                netchesszx_session_ping_reset(&ping);
            }
            if (setup_restart_requested) {
                return;
            }
        }
        poll_status = netchesszx_session_poll(&ping,
                                               payload,
                                               SPECTRUM_LINK_PAYLOAD_MAX,
                                               &poll);
        if (poll_status == NETCHESSZX_SESSION_POLL_DISCONNECTED) {
disconnected:
            handle_opponent_disconnected();
            return;
        }
        if (poll_status != NETCHESSZX_SESSION_POLL_EVENT) {
            if (!session_idle_step(&schedule, pending_retry_period)) {
                return;
            }
            continue;
        }
        event = poll.event;
#ifndef NETCHESSZX_HOST_SESSION_TEST
        session_begin_event(event);
#endif
        dispatch_status = session_presence_handle_event(event,
                                                        payload,
                                                        poll.retained);
        if (dispatch_status == SESSION_DISPATCH_EXIT) {
            return;
        }
        if (dispatch_status == SESSION_DISPATCH_HANDLED) {
            session_presence_reset_ping(event, &ping);
            continue;
        }
        if (!SESSION_CAN_DISPATCH_CONTROL()) {
            continue;
        }
        dispatch_status = session_control_handle_event(event, payload);
        if (dispatch_status == SESSION_DISPATCH_EXIT) {
            return;
        }
        if (dispatch_status == SESSION_DISPATCH_RETRY_RESET) {
            SESSION_RETRY_RESET(&schedule, pending_retry_period);
            continue;
        }
        if (dispatch_status == SESSION_DISPATCH_HANDLED_LIVE) {
            netchesszx_session_ping_rx_data(&ping);
            continue;
        }
        if (dispatch_status == SESSION_DISPATCH_HANDLED) {
            continue;
        }
        dispatch_status = session_move_event(event, payload, &ping);
        if (dispatch_status == SESSION_DISPATCH_EXIT) {
            return;
        }
        if (dispatch_status == SESSION_DISPATCH_HANDLED) {
            continue;
        }
        if (event == NETCHESSZX_SESSION_EVENT_CHAT &&
                   netchess_proto_parse_chat(payload,
                                             payload,
                                             SPECTRUM_LINK_PAYLOAD_MAX)) {
            spectrum_gui_add_chat(netchesszx_remote_side_char(), payload);
        }
        session_text_event(event, payload);
    }
}
#endif

#ifndef NETCHESSZX_HOST_SESSION_TEST
static void notify_connecting(void)
{
    status_show_phase(STATUS_PHASE_CONNECTING);
    notify_wait_msg(SPECTRUM_GUI_MSG_CONNECTING);
}

static void notify_connected(void)
{
    status_show_endpoint();
    notify_info_msg(SPECTRUM_GUI_MSG_CONNECTED);
}

#if !APP_COLD_ASM
static uint8_t current_theme_prefs(void)
{
    return (uint8_t)((netchesszx_board_theme_index & 7u) |
                     (uint8_t)((netchesszx_piece_set_index & 3u) << 3) |
                     (uint8_t)((netchesszx_movement_hints & 1u) << 5) |
                     (uint8_t)((netchesszx_audio_mute & 1u) << 6)
#ifdef NETCHESSZX_BOARD_3D
                     | (uint8_t)((spectrum_next_3d_start_view & 1u) << 7)
#endif
    );
}
#else
static uint8_t current_theme_prefs(void) __naked
{
#asm
    EXTERN _netchesszx_board_theme_index
    EXTERN _netchesszx_movement_hints
    EXTERN _netchesszx_audio_mute
#ifdef NETCHESSZX_BOARD_3D
    EXTERN _spectrum_next_3d_start_view
#endif
    ld a,(_netchesszx_board_theme_index)
    rrca
    rrca
    rrca
    ld l,a
    ld a,(_netchesszx_piece_set_index)
    rrca
    rr l
    rrca
    rr l
    ld a,(_netchesszx_movement_hints)
    rrca
    rr l
    ld a,(_netchesszx_audio_mute)
    rrca
    rr l
#ifdef NETCHESSZX_BOARD_3D
    ld a,(_spectrum_next_3d_start_view)
    rrca
    rr l
#else
    srl l
#endif
    ret
#endasm
}
#endif

#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
static void spxn_run_probe_net(void) __naked
{
#asm
    EXTERN _computer_probe_net
    jp _computer_probe_net
#endasm
}
#endif

int main(void)
{
    uint8_t warm_restart;
    uint8_t config_state;
    uint8_t saved_prefs = 0u;
    /* 2 until the first probe ends; then 1 without a link, 0 with one. */
    uint8_t link_offline = 2u;

    if (!spectrum_assets_load()) {
        spectrum_assets_fatal();
    }
#if defined(NETCHESSZX_SPECTRANEXT) && defined(NETCHESSZX_FIXED_LOW_RAM)
    /* The load left SHATRANJ.OVL bytes where BSS would have been zero: the
       stage tail holds the STJ2 INFO pair, the VIEW 3D cache and
       app_workspace, and before them the C variables (overlay_loader.asm).
       An even length would link l_setmem_hl (33 bytes). */
    memset((void *)NETCHESSZX_LOWRAM_SPXN_BSS_ADDR, 0,
           NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR +
           NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_SIZE -
           NETCHESSZX_LOWRAM_SPXN_BSS_ADDR);
#endif
#ifndef NETCHESSZX_CLASSIC_BOOT
#if !defined(NETCHESSZX_NEXT_BANKING) && !defined(NETCHESSZX_SPECTRANEXT)
    spectrum_frame_clock_init();
#endif
    spectrum_app_tick_init();
#endif
#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
    /* Run while CUR_SLOT ($3F6F) still holds the launch mount so Direct HTTPS
       can stage SHATRANJ.OVL + SHATRANJ.NET to uncommitted RAM XFS before
       CONFIG switches to slot 0. */
    spxn_run_probe_net();
#endif
    config_state = netchesszx_config_load_overlay();
    /* Cold boot probes and prefers a hardware RTC. The clock path falls back
       to the saved numeric UTC offset when the device has no usable RTC. */
    netchesszx_timezone = NETCHESSZX_TIME_RTC;

connection_setup:
#ifdef NETCHESSZX_BOARD_3D
    spectrum_next_3d_leave();
#endif
    confirm_action = CONFIRM_NONE;
    netchesszx_session_begin_setup();
    spectrum_journal_new_game();
    spectrum_gui_set_board_view(0u);
    spectrum_gui_set_board_pieces_visible(0u);
    /* The hint bitmap lives at a fixed low-RAM address and so has no
       cold-boot initializer. movement_hints_clear() dispatches the HINTS
       overlay for any non-zero row, which would repaint arbitrary squares
       from garbage. */
    memset(netchesszx_hinted_rows, 0, sizeof(netchesszx_hinted_rows));
    spectrum_board_clear();
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
    spectrum_gui_reset_logs();
    spectrum_gui_set_connected(0u);
    notify_info("");
    warm_restart = setup_restart_requested;
    if (warm_restart) {
        setup_restart_requested = 0u;
        if (current_theme_prefs() != saved_prefs) {
            config_state &= (uint8_t)~1u;
        }
        spectrum_gui_restore_board_area();
    } else {
        spectrum_gui_draw_board();
    }
    status_show_connection_setup();
    /* Every return to Setup must replenish the one-shot ESP hard-reset budget
       and force a fresh CIFSR into resident last_ip; skipping this strands a
       wedged link with no way back. A warm return does that silently: the
       cold-boot panel misdescribes the work and the reconnect needs neither the
       UART restart nor a clock it already has. Anything failing drops the quiet
       flag so the retry shows where it is stuck. */
    /* BREAK on an SD fault keeps Setup offline only until the next return. */
    if (link_offline != 1u ||
        preflight_retry_msg == spectrum_app_overlay_load_error) {
        link_offline &= 2u;
        while (!connection_preflight_run(warm_restart)) {
            warm_restart = 0u;
            /* No link at power-on opens Setup at once with REVIEW and CPU,
               and only a reset probes again. A link lost later is retried
               until BREAK gives it up the same way. An overlay that did not
               load is an SD fault, not a missing link: it always retries. */
            if ((link_offline &&
                 preflight_retry_msg != spectrum_app_overlay_load_error) ||
                retry_after_error(preflight_retry_msg)) {
                link_offline = 1u;
                break;
            }
        }
        link_offline &= 1u;
    }
#if !defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    if (!link_offline) {
        spectrum_update_on_boot();
    }
#endif
    /* Offline there is no SNTP to retry; its AT waits would stall Setup.
       Still probe a local hardware RTC once on cold boot so TIME offers
       RTC and offline saves stamp the real date. */
    if (!spectrum_net_runtime_clock_ready()) {
        if (!link_offline) {
            spectrum_link_clock_retry_start();
#ifndef NETCHESSZX_SPECTRANEXT
        } else if (netchesszx_timezone == NETCHESSZX_TIME_RTC) {
            setup_restart_requested |= SETUP_LINK_OFFLINE_BIT;
            (void)clock_sync_run();
#endif
        }
    }
    config_state = session_setup_run(config_state, (uint8_t)!link_offline);
    saved_prefs = current_theme_prefs();
    spectrum_link_clock_retry_cancel();
    if (COMPUTER_ACTIVE() || netchesszx_session_identity_host_color_ready()) {
        board_view_local();
    }
    spectrum_board_reset();
    spectrum_gui_set_board_snapshot(spectrum_board_cells());
#ifdef NETCHESSZX_BOARD_3D
    spectrum_next_3d_apply_setup_view();
#endif
#ifdef NETCHESSZX_CLASSIC_BOOT
    /* Setup ran MENU_CONFIG's cold block from the log arena: clear it before
       the panels paint the logs. */
    spectrum_gui_reset_logs();
#endif
    spectrum_gui_restore_side_panels();
#if APP_COMPUTER
    if (COMPUTER_ACTIVE()) {
        computer_play();
        goto cancel_to_setup;
    }
#endif
    spectrum_gui_set_connected(1u);
    status_show_endpoint();

    while (1) {
        notify_connecting();
        if (netchesszx_transport_is_mqtt()) {
            if (netchesszx_session_is_host()) {
                netchesszx_session_set_id(mqtt_new_session_id());
            }
            netchesszx_session_seat_probe_reset();
            if (!netchesszx_session_mqtt_start()) {
                goto connect_failed;
            }
        } else if (netchesszx_session_is_host()) {
            uint8_t listen_rc;

#ifdef NETCHESSZX_SPECTRANEXT
            /* Setup's CODE row left a live lobby: wait on it, announced. */
            listen_rc = netchesszx_setup_lobby;
            if (listen_rc) {
                netchesszx_setup_lobby = NETCHESSZX_SETUP_LOBBY_ANNOUNCE;
            } else {
                listen_rc = spectrum_link_listen();
            }
#else
            listen_rc = spectrum_link_listen();
#endif
            if (!listen_rc) {
                goto connect_failed;
            }
            notify_connected();
            while (1) {
                uint8_t wait_rc;

                status_show_endpoint();
                notify_wait_opponent();
                wait_rc = spectrum_link_wait_pc_connect();
                if (wait_rc == SPECTRUM_LINK_CANCELLED) {
                    goto cancel_to_setup;
                }
                if (wait_rc == SPECTRUM_LINK_FAILED) {
#ifdef NETCHESSZX_SPECTRANEXT
                    /* MATCH registers the lobby again on the next wait. */
                    if (retry_after_error(msg_connect_failed)) {
                        goto cancel_to_setup;
                    }
                    continue;
#else
                    /* ESP reboot or Next RX fault: start listening again. */
                    goto connect_failed;
#endif
                }
                if (wait_rc) {
                    goto peer_connected;
                }
            }
        } else {
            uint8_t connect_rc;

#ifdef NETCHESSZX_SPECTRANEXT
            if (netchesszx_link_match) {
                connect_rc = spectrum_net_select_host();
                if (connect_rc == 1u) {
                    spectrum_gui_restore_side_panels();
                    notify_connecting();
                    connect_rc = spectrum_net_join_host();
                }
            } else {
                connect_rc = spectrum_link_connect_host();
            }
#else
            connect_rc = spectrum_link_connect_host();
#endif
            if (connect_rc == SPECTRUM_LINK_CANCELLED) {
                goto cancel_to_setup;
            }
#ifdef NETCHESSZX_SPECTRANEXT
            /* Another guest picked this MATCH guest from its own menu. Setup
               clears the notice, so hold it before returning there. */
            if (connect_rc == SPECTRUM_LINK_NOT_HOST) {
                retry_after_error(NETCHESSZX_UI_ERROR_RIVAL_NOT_HOST);
                goto cancel_to_setup;
            }
            if (netchesszx_link_match && connect_rc != 1u) {
                retry_after_error(msg_connect_failed);
                goto cancel_to_setup;
            }
#endif
            if (!connect_rc) {
                notify_wait_msg(SPECTRUM_GUI_MSG_WAITING_HOST);
                if (wait_notice_frames(1u)) {
                    goto cancel_to_setup;
                }
                continue;
            }
        }
        notify_connected();
peer_connected:
        game_message_loop();
        if (setup_restart_requested) {
            goto connection_setup;
        }
        if (!netchesszx_transport_is_mqtt()) {
            wait_after_notice();
        }
        /* Re-listen from scratch so the ESP drops stale DIRECT links. */
        continue;
connect_failed:
        if (retry_after_error(msg_connect_failed)) {
            goto cancel_to_setup;
        }
    }

    /* The connection loops never fall out; every cancel lands here. */
cancel_to_setup:
    suppress_key_until_release(KEY_CANCEL);
    setup_restart_requested = 1u;
    goto connection_setup;
}
#endif
