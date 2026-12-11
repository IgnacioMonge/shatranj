#include "spectrum/overlay/overlay.h"
#include "spectrum/app/input_cmd.h"
#include "spectrum/session/event.h"
#include "spectrum/session/direct.h"
#include "spectrum/ui/gui.h"
#include "spectrum/ui/board_view.h"

#define SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE 4u
#define SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE 5u
#define SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE 6u
#ifdef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_GUI_LOG_APPLY_MOVE_PRIVATE 7u
#endif

netchesszx_session_event_t netchesszx_session_classify_game_payload(
    const char *payload)
{
    uint16_t payload_addr = (uint16_t)payload;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, payload_addr);
    return (netchesszx_session_event_t)
        spectrum_overlay_exec_cached(SPECTRUM_OVL_CONTROL,
                                     SPECTRUM_OVL_CONTROL_CLASSIFY);
}

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && defined(NETCHESSZX_NEXT)
netchesszx_session_event_t netchesszx_session_mqtt_classify(const char *payload,
                                                            uint8_t retained,
                                                            uint8_t is_host)
{
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, (uint16_t)payload);
    spectrum_overlay_context[2] = retained;
    spectrum_overlay_context[3] = is_host;
    return (netchesszx_session_event_t)
        spectrum_overlay_exec_cached(SPECTRUM_OVL_MQTT_CONNECT,
                                     SPECTRUM_OVL_MQTT_CONNECT_CLASSIFY);
}

uint8_t netchesszx_session_mqtt_host_flags(const char *payload,
                                           uint8_t game_active,
                                           uint8_t retained,
                                           uint8_t *bad_color)
{
    uint8_t flags;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, (uint16_t)payload);
    spectrum_overlay_context[2] = game_active;
    spectrum_overlay_context[3] = retained;
    flags = spectrum_overlay_exec_cached(SPECTRUM_OVL_MQTT_CONNECT,
                                         SPECTRUM_OVL_MQTT_CONNECT_HOST_FLAGS);
    *bad_color = spectrum_overlay_context[4];
    return flags;
}
#endif

#ifdef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_CONTROL_FORMAT_BUSY_PRIVATE 1u
uint8_t netchesszx_session_format_busy(const char *ply)
{
    uint16_t ply_addr = (uint16_t)ply;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, ply_addr);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_CONTROL,
                                       SPECTRUM_OVL_CONTROL_FORMAT_BUSY_PRIVATE);
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
uint8_t netchesszx_session_direct_handshake(const char *payload, uint8_t kind)
{
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, (uint16_t)payload);
    spectrum_overlay_context[2] = kind;
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_DIRECT,
                                        SPECTRUM_OVL_DIRECT_HANDSHAKE);
}
#endif

static void gui_log_exec_private(uint8_t entry) NETCHESSZX_FASTCALL
{
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_GUI_LOG, entry);
}

void spectrum_gui_animate_board_pieces(void)
{
    gui_log_exec_private(SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE);
}

void spectrum_gui_morph_board_pieces(void)
{
    gui_log_exec_private(SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE);
}

void spectrum_gui_restore_side_panels(void)
{
    gui_log_exec_private(SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE);
    spectrum_gui_moves_header();
}

#ifdef NETCHESSZX_SPECTRANEXT
void spectrum_gui_apply_move(const char *move) NETCHESSZX_FASTCALL
{
    uint16_t move_addr = (uint16_t)move;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, move_addr);
    gui_log_exec_private(SPECTRUM_OVL_GUI_LOG_APPLY_MOVE_PRIVATE);
}
#endif

/* The overlay skips the paint while the side panels are hidden. */
void spectrum_gui_moves_header(void)
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_STATUS_REVIEW] = 0u;
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_STATUS,
                                       SPECTRUM_OVL_STATUS_MOVES_HEADER);
}

uint8_t spectrum_gui_status_phase(uint8_t phase) __z88dk_fastcall
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_STATUS_PHASE] = phase;
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_STATUS,
                                        SPECTRUM_OVL_STATUS_PHASE);
}

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && defined(NETCHESSZX_NEXT)
uint16_t spectrum_render_help_step(uint16_t key_state) __z88dk_fastcall
{
    uint8_t kept;

    spectrum_overlay_context[0] = (uint8_t)key_state;
    spectrum_overlay_context[4] = (uint8_t)(key_state >> 8);
    kept = spectrum_overlay_exec_cached(SPECTRUM_OVL_STATUS,
                                        SPECTRUM_OVL_STATUS_HELP_STEP);
    return (uint16_t)kept | ((uint16_t)spectrum_overlay_context[4] << 8);
}
#endif

uint8_t spectrum_render_help(uint16_t page_sel, uint16_t mode_prev)
{
    spectrum_overlay_context[0] = (uint8_t)page_sel;
    spectrum_overlay_context[1] = (uint8_t)(page_sel >> 8);
    spectrum_overlay_context[2] = (uint8_t)mode_prev;
    spectrum_overlay_context[3] = (uint8_t)(mode_prev >> 8);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_STATUS,
                                        SPECTRUM_OVL_STATUS_HELP);
}

static void gui_log_exec_rendered(uint8_t entry) NETCHESSZX_FASTCALL
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_GUI_RENDER] =
        spectrum_gui_side_panels_visible();
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_GUI_LOG, entry);
}

void spectrum_gui_add_move(const char *ply, const char *move)
{
    uint16_t ply_addr = (uint16_t)ply;

    spectrum_gui_set_turn_label(SPECTRUM_GUI_TURN_MARKER_CLEAR);
    uint16_t move_addr = (uint16_t)move;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO,
                           SPECTRUM_OVL_CTX_GUI_MOVE_PLY_HI, ply_addr);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_LO,
                           SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_HI, move_addr);
    gui_log_exec_rendered(SPECTRUM_OVL_GUI_LOG_ADD_MOVE);
}

static void gui_log_add_move_flag(uint8_t flag) NETCHESSZX_FASTCALL
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_GUI_RENDER] =
        (uint8_t)(flag | spectrum_gui_side_panels_visible());
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_GUI_LOG,
                                       SPECTRUM_OVL_GUI_LOG_ADD_MOVE);
}

void spectrum_gui_prepare_move_row(void)
{
    gui_log_add_move_flag(0x80u);
}

void spectrum_gui_mark_last_move(char suffix) NETCHESSZX_FASTCALL
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO] = (uint8_t)suffix;
    gui_log_add_move_flag(0x40u);
}

void spectrum_gui_add_chat(char who, const char *text)
{
    uint16_t text_addr = (uint16_t)text;

    spectrum_overlay_context[SPECTRUM_OVL_CTX_GUI_CHAT_WHO] = (uint8_t)who;
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_GUI_CHAT_TEXT_LO,
                           SPECTRUM_OVL_CTX_GUI_CHAT_TEXT_HI, text_addr);
    gui_log_exec_rendered(SPECTRUM_OVL_GUI_LOG_ADD_CHAT);
}

void spectrum_gui_remove_last_move(uint16_t ply)
{
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO,
                           SPECTRUM_OVL_CTX_GUI_MOVE_PLY_HI, ply);
    gui_log_exec_rendered(SPECTRUM_OVL_GUI_LOG_REMOVE_LAST_MOVE);
}

void spectrum_gui_notify_msg(uint16_t packed) __z88dk_fastcall
{
    /* packed is id | kind << 8, the two adjacent context bytes. */
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_GUI_MSG_ID,
                           SPECTRUM_OVL_CTX_GUI_MSG_KIND, packed);
    /* shortcut: a GUI_LOG load failure drops this notice (C3 already
     * retried the read; remote prompts expire at 60 s). Upgrade to
     * spectrum_gui_notify(spectrum_app_overlay_load_error, 1u) (~12 B
     * resident) if such a failure is ever observed. */
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_GUI_LOG,
                                       SPECTRUM_OVL_GUI_LOG_NOTIFY_MSG);
}

static void input_edit_exec(uint8_t entry) NETCHESSZX_FASTCALL
{
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_INPUT_EDIT, entry);
}

void netchesszx_input_edit_render_overlay(void)
{
    input_edit_exec(SPECTRUM_OVL_INPUT_EDIT_RENDER);
}

void netchesszx_input_edit_stop_clear_overlay(void)
{
    input_edit_exec(SPECTRUM_OVL_INPUT_EDIT_STOP_CLEAR);
}

/* mode: 1 = chat/move line, SPECTRUM_EDITOR_NOTE = TAB's NOTE prompt. */
void netchesszx_input_edit_begin_overlay(uint8_t mode) __z88dk_fastcall
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_INPUT_KEY] = mode;
    input_edit_exec(SPECTRUM_OVL_INPUT_EDIT_BEGIN_EMPTY);
}

void netchesszx_input_edit_history_add_overlay(const char *text) __z88dk_fastcall
{
    uint16_t text_addr = (uint16_t)text;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, text_addr);
    input_edit_exec(SPECTRUM_OVL_INPUT_EDIT_HISTORY_ADD);
}

void netchesszx_input_edit_key_overlay(uint8_t key) __z88dk_fastcall
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_INPUT_KEY] = key;
    input_edit_exec(SPECTRUM_OVL_INPUT_EDIT_KEY);
}
