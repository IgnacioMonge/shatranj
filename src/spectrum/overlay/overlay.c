#include "spectrum/overlay/overlay.h"
#include "spectrum/app/input_cmd.h"
#include "spectrum/session/event.h"
#include "spectrum/session/direct.h"
#include "spectrum/ui/gui.h"
#include "spectrum/ui/board_view.h"

#define SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE 4u
#define SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE 5u
#define SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE 6u
#if defined(NETCHESSZX_SPECTRANEXT) || \
    (defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_HOST_TEST))
#define SPECTRUM_OVL_GUI_LOG_APPLY_MOVE_PRIVATE 7u
#endif

/* OVERLAY_CALLS_ASM: the wrappers below as hand-written Z80, with the C under
   #else as their reference (tests/tools/test_c2asm_overlay_calls_res.py). Each
   stores its arguments in the context, where the stack order is the context
   order, and leaves the overlay in L and its entry in H. The inline ASM
   hardcodes these literals (C macros carry a u suffix). */
#ifndef OVERLAY_CALLS_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define OVERLAY_CALLS_ASM 1
#else
#define OVERLAY_CALLS_ASM 0
#endif
#endif

#if OVERLAY_CALLS_ASM
#ifdef NETCHESSZX_SPECTRANEXT
#define OVERLAY_CALLS_SPXN 1
#else
#define OVERLAY_CALLS_SPXN 0
#endif
#if defined(NETCHESSZX_SPECTRANEXT) || defined(NETCHESSZX_CLASSIC_BOOT)
#define OVERLAY_CALLS_APPLY_MOVE 1
#else
#define OVERLAY_CALLS_APPLY_MOVE 0
#endif
typedef char overlay_calls_asm_contract[
    SPECTRUM_OVL_CTX_PTR_LO == 0 && SPECTRUM_OVL_CTX_GUI_MSG_ID == 0 &&
    SPECTRUM_OVL_CTX_GUI_MSG_KIND == 1 &&
    SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO == 0 &&
    SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_LO == 2 &&
    SPECTRUM_OVL_CTX_GUI_CHAT_WHO == 0 &&
    SPECTRUM_OVL_CTX_GUI_CHAT_TEXT_LO == 1 &&
    SPECTRUM_OVL_CTX_GUI_RENDER == 4 && SPECTRUM_OVL_CTX_INPUT_KEY == 0 &&
    SPECTRUM_OVL_CTX_STATUS_PHASE == 0 && SPECTRUM_OVL_CTX_STATUS_REVIEW == 0 &&
    SPECTRUM_OVL_GUI_LOG == 2 && SPECTRUM_OVL_GUI_LOG_ADD_MOVE == 0 &&
    SPECTRUM_OVL_GUI_LOG_ADD_CHAT == 1 && SPECTRUM_OVL_GUI_LOG_NOTIFY_MSG == 2 &&
    SPECTRUM_OVL_GUI_LOG_REMOVE_LAST_MOVE == 3 &&
    SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE == 4 &&
    SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE == 5 &&
    SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE == 6 &&
    SPECTRUM_OVL_STATUS == 7 && SPECTRUM_OVL_STATUS_PHASE == 0 &&
    SPECTRUM_OVL_STATUS_MOVES_HEADER == 1 && SPECTRUM_OVL_STATUS_HELP == 3 &&
    SPECTRUM_OVL_STATUS_HELP_STEP == 4 &&
    SPECTRUM_OVL_INPUT_EDIT == 9 && SPECTRUM_OVL_INPUT_EDIT_RENDER == 0 &&
    SPECTRUM_OVL_INPUT_EDIT_BEGIN_EMPTY == 1 &&
    SPECTRUM_OVL_INPUT_EDIT_STOP_CLEAR == 2 &&
    SPECTRUM_OVL_INPUT_EDIT_KEY == 3 &&
    SPECTRUM_OVL_INPUT_EDIT_HISTORY_ADD == 4 &&
    SPECTRUM_OVL_CONTROL == 14 && SPECTRUM_OVL_CONTROL_CLASSIFY == 0 &&
    SPECTRUM_OVL_MQTT_CONNECT == 3 && SPECTRUM_OVL_MQTT_CONNECT_CLASSIFY == 4 &&
    SPECTRUM_OVL_MQTT_CONNECT_HOST_FLAGS == 5 && SPECTRUM_OVL_DIRECT == 5 &&
    SPECTRUM_OVL_DIRECT_HANDSHAKE == (OVERLAY_CALLS_SPXN ? 3 : 5) &&
    SPECTRUM_GUI_TURN_MARKER_CLEAR == 5 ? 1 : -1];

static void overlay_calls_asm(void) __naked
{
#asm
    PUBLIC _netchesszx_session_classify_game_payload
    PUBLIC _netchesszx_session_direct_apply_start_side
    PUBLIC _netchesszx_session_direct_apply_hello
    PUBLIC _spectrum_gui_animate_board_pieces
    PUBLIC _spectrum_gui_morph_board_pieces
    PUBLIC _spectrum_gui_restore_side_panels
    PUBLIC _spectrum_gui_moves_header
    PUBLIC _spectrum_gui_status_phase
    PUBLIC _spectrum_render_help
    PUBLIC _spectrum_render_help_step
    PUBLIC _spectrum_gui_add_move
    PUBLIC _spectrum_gui_prepare_move_row
    PUBLIC _spectrum_gui_mark_last_move
    PUBLIC _spectrum_gui_add_chat
    PUBLIC _spectrum_gui_remove_last_move
    PUBLIC _spectrum_gui_notify_msg
    PUBLIC _netchesszx_input_edit_render_overlay
    PUBLIC _netchesszx_input_edit_stop_clear_overlay
    PUBLIC _netchesszx_input_edit_begin_overlay
    PUBLIC _netchesszx_input_edit_history_add_overlay
    PUBLIC _netchesszx_input_edit_key_overlay
    PUBLIC overlay_ctx_args2
    EXTERN _spectrum_overlay_context
    EXTERN _spectrum_overlay_exec_cached
    EXTERN _spectrum_gui_set_turn_label
    EXTERN _spectrum_gui_side_panels_visible
; DEFB 0x11 is LD DE,nn and 0x01 LD BC,nn: each swallows the two-byte load of
; the next entry.
; Copies the caller two stacked words to the context.
overlay_ctx_args2:
    ld hl,4
    add hl,sp
    ld de,_spectrum_overlay_context
    ld bc,4
    ldir
    ret

ovc_exec:
    jp _spectrum_overlay_exec_cached

IF OVERLAY_CALLS_SPXN
    PUBLIC _netchesszx_session_format_busy
_netchesszx_session_format_busy:
    ld de,0x010e
    jr ovc_pointer
ENDIF
_netchesszx_session_classify_game_payload:
    ld de,0x000e
ovc_pointer:
    ld (_spectrum_overlay_context),hl
    ex de,hl
    jr ovc_exec

_netchesszx_session_direct_apply_start_side:
    ld a,1
    defb 0x01
_netchesszx_session_direct_apply_hello:
    ld a,0
    ld (_spectrum_overlay_context+2),a
IF OVERLAY_CALLS_SPXN
    ld de,0x0305
ELSE
    ld de,0x0505
ENDIF
    jr ovc_pointer

_spectrum_render_help:
    call overlay_ctx_args2
    ld hl,0x0307
    jr ovc_exec

; L = key, H = help state. Returns the result in L and the new state in H.
_spectrum_render_help_step:
    ld a,h
    ld (_spectrum_overlay_context+4),a
    ld h,4
    call ovc_status
    ld a,(_spectrum_overlay_context+4)
    ld h,a
    ret

_spectrum_gui_restore_side_panels:
    ld h,6
    call ovc_gui_log
_spectrum_gui_moves_header:
    ld hl,0x0100
    defb 0x11
_spectrum_gui_status_phase:
    ld h,0
; L = context byte 0, H = the STATUS entry.
ovc_status:
    ld a,l
    ld (_spectrum_overlay_context),a
    ld l,7
    jr ovc_exec

IF OVERLAY_CALLS_APPLY_MOVE
    PUBLIC _spectrum_gui_apply_move
_spectrum_gui_apply_move:
    ld de,0x0702
    jr ovc_pointer
ENDIF

_netchesszx_input_edit_history_add_overlay:
    ld (_spectrum_overlay_context),hl
    ld h,4
    defb 0x11
_netchesszx_input_edit_stop_clear_overlay:
    ld h,2
    defb 0x11
_netchesszx_input_edit_render_overlay:
    ld h,0
ovc_input_edit:
    ld l,9
    jr ovc_exec
_netchesszx_input_edit_begin_overlay:
    ld h,1
    defb 0x11
_netchesszx_input_edit_key_overlay:
    ld h,3
    ld a,l
    ld (_spectrum_overlay_context),a
    jr ovc_input_edit

; spectrum_gui_notify_msg. shortcut: a GUI_LOG load failure drops this notice
; (C3 already retried the read; remote prompts expire at 60 s). Upgrade to
; spectrum_gui_notify(spectrum_app_overlay_load_error, 1u) (~12 B resident) if
; such a failure is ever observed.
_spectrum_gui_notify_msg:
    ld (_spectrum_overlay_context),hl
    ld h,2
    defb 0x11
_spectrum_gui_animate_board_pieces:
    ld h,4
    defb 0x11
_spectrum_gui_morph_board_pieces:
    ld h,5
ovc_gui_log:
    ld l,2
    jr ovc_exec

_spectrum_gui_add_move:
    ld l,5                              ; SPECTRUM_GUI_TURN_MARKER_CLEAR
    call _spectrum_gui_set_turn_label
    call overlay_ctx_args2              ; ply, move
    ld hl,0
    jr ovc_log_render
_spectrum_gui_add_chat:
    call overlay_ctx_args2              ; who, text; context 3 is not read
    ld hl,0x0100
    jr ovc_log_render
_spectrum_gui_remove_last_move:
    ld (_spectrum_overlay_context),hl
    ld hl,0x0300
    jr ovc_log_render
_spectrum_gui_prepare_move_row:
    ld hl,0x0080
    jr ovc_log_render
_spectrum_gui_mark_last_move:
    ld a,l
    ld (_spectrum_overlay_context),a
    ld hl,0x0040
; H = the GUI_LOG entry, L = the flags over "side panels visible".
ovc_log_render:
    push hl
    call _spectrum_gui_side_panels_visible
    ld a,l
    pop hl
    or l
    ld (_spectrum_overlay_context+4),a
    jr ovc_gui_log
#endasm
}

#if defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT)
static void overlay_calls_paged_asm(void) __naked
{
#asm
    PUBLIC _netchesszx_session_mqtt_classify
    PUBLIC _netchesszx_session_mqtt_host_flags
_netchesszx_session_mqtt_classify:
    call overlay_ctx_args2              ; payload, retained, is_host
    ld hl,0x0403
    jp _spectrum_overlay_exec_cached

_netchesszx_session_mqtt_host_flags:
    call overlay_ctx_args2              ; payload, game_active, retained
    ld hl,0x0503
    call _spectrum_overlay_exec_cached
    ld e,l
    ld hl,6
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                              ; bad_color
    ld a,(_spectrum_overlay_context+4)
    ld (hl),a
    ld l,e
    ret
#endasm
}
#endif
#else
netchesszx_session_event_t netchesszx_session_classify_game_payload(
    const char *payload) NETCHESSZX_FASTCALL
{
    uint16_t payload_addr = (uint16_t)payload;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, payload_addr);
    return (netchesszx_session_event_t)
        spectrum_overlay_exec_cached(SPECTRUM_OVL_CONTROL,
                                     SPECTRUM_OVL_CONTROL_CLASSIFY);
}

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    (defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT))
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
uint8_t netchesszx_session_format_busy(const char *ply) NETCHESSZX_FASTCALL
{
    uint16_t ply_addr = (uint16_t)ply;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, ply_addr);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_CONTROL,
                                       SPECTRUM_OVL_CONTROL_FORMAT_BUSY_PRIVATE);
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
static uint8_t direct_handshake(const char *payload, uint8_t kind)
{
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_PTR_LO,
                           SPECTRUM_OVL_CTX_PTR_HI, (uint16_t)payload);
    spectrum_overlay_context[2] = kind;
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_DIRECT,
                                        SPECTRUM_OVL_DIRECT_HANDSHAKE);
}

uint8_t netchesszx_session_direct_apply_start_side(const char *payload)
    NETCHESSZX_FASTCALL
{
    return direct_handshake(payload, 1u);
}

uint8_t netchesszx_session_direct_apply_hello(const char *payload)
    NETCHESSZX_FASTCALL
{
    return direct_handshake(payload, 0u);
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

#if defined(NETCHESSZX_SPECTRANEXT) || \
    (defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_HOST_TEST))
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

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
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

void spectrum_gui_remove_last_move(uint16_t ply) NETCHESSZX_FASTCALL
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
#endif
