#ifndef NETCHESSZX_SPECTRUM_OVERLAY_H
#define NETCHESSZX_SPECTRUM_OVERLAY_H

#include <stdint.h>
#include "spectrum/overlay/overlay_context.h"

#ifndef NETCHESSZX_CALLEE
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_CALLEE __z88dk_callee
#else
#define NETCHESSZX_CALLEE
#endif
#endif

#define SPECTRUM_OVL_RULES 0u
#define SPECTRUM_OVL_RULES_PLAY 0u
#define SPECTRUM_OVL_RULES_CHECK 1u
#define SPECTRUM_OVL_RULES_RESOLVE 4u
#define SPECTRUM_OVL_BOARD 1u
#define SPECTRUM_OVL_BOARD_APPLY 0u
#define SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE 1u
#define SPECTRUM_OVL_BOARD_SNAPSHOT_RESTORE 2u
#define SPECTRUM_OVL_BOARD_UNDO_RESTORE 3u
#define SPECTRUM_OVL_BOARD_REVIEW_NOTES 4u
#define SPECTRUM_OVL_GUI_LOG 2u
#define SPECTRUM_OVL_GUI_LOG_ADD_MOVE 0u
#define SPECTRUM_OVL_GUI_LOG_ADD_CHAT 1u
#define SPECTRUM_OVL_GUI_LOG_NOTIFY_MSG 2u
#define SPECTRUM_OVL_GUI_LOG_REMOVE_LAST_MOVE 3u
#define SPECTRUM_OVL_NET_CONNECT 3u
#define SPECTRUM_OVL_MQTT_CONNECT SPECTRUM_OVL_NET_CONNECT
#define SPECTRUM_OVL_MQTT_CONNECT_START 0u
#define SPECTRUM_OVL_MQTT_CONNECT_ACTIVATE 1u
#define SPECTRUM_OVL_NET_PREFLIGHT 2u
#define SPECTRUM_OVL_MQTT_CONNECT_PROBE_SEAT 3u
#define SPECTRUM_OVL_MQTT_CONNECT_CLASSIFY 4u
#define SPECTRUM_OVL_MQTT_CONNECT_HOST_FLAGS 5u
#define SPECTRUM_OVL_MQTT_TX 4u
#define SPECTRUM_OVL_MQTT_TX_SEND_TEXT 0u
#define SPECTRUM_OVL_MQTT_TX_PUBLISH_SETUP 1u
#define SPECTRUM_OVL_MQTT_TX_SYNC_TIME 2u
#define SPECTRUM_OVL_MQTT_TX_PUBLISH_PRESENCE 3u
#define SPECTRUM_OVL_MQTT_TX_CLOCK_RETRY_START 4u
#define SPECTRUM_OVL_MQTT_TX_CLOCK_RETRY_POLL 5u
#define SPECTRUM_OVL_MQTT_TX_RTC_CLOCK 6u /* Classic only */
#define SPECTRUM_OVL_DIRECT 5u
#define SPECTRUM_OVL_DIRECT_LISTEN 0u
#define SPECTRUM_OVL_DIRECT_CONNECT 1u
#define SPECTRUM_OVL_DIRECT_WAIT_CONNECT 2u
#ifdef NETCHESSZX_SPECTRANEXT
/* SpectraNext DIRECT keeps the data phase. LINK (SPECTRUM_OVL_LINK) sets the
   link up: LISTEN, CONNECT and WAIT_CONNECT above, then MATCH_SETUP. */
#define SPECTRUM_OVL_DIRECT_READ 0u
#define SPECTRUM_OVL_DIRECT_SEND 1u
#define SPECTRUM_OVL_DIRECT_CLOSE 2u
#define SPECTRUM_OVL_DIRECT_HANDSHAKE 3u
#define SPECTRUM_OVL_DIRECT_MATCH_SETUP 3u
#else
#define SPECTRUM_OVL_DIRECT_READ 3u
#define SPECTRUM_OVL_DIRECT_SEND 4u
#define SPECTRUM_OVL_DIRECT_HANDSHAKE 5u
#endif
#define SPECTRUM_OVL_MENU_CONFIG 6u
#define SPECTRUM_OVL_MENU_CONFIG_RUN 0u
#define SPECTRUM_OVL_MENU_CONFIG_PAINT_ATTRS 1u
#define SPECTRUM_OVL_MENU_CONFIG_VALIDATE_IP 2u
#define SPECTRUM_OVL_MENU_CONFIG_EDIT_LINE 3u
#define SPECTRUM_OVL_MENU_CONFIG_RENDER 4u
#define SPECTRUM_OVL_STATUS 7u
#define SPECTRUM_OVL_STATUS_PHASE 0u
#define SPECTRUM_OVL_STATUS_MOVES_HEADER 1u
#define SPECTRUM_OVL_STATUS_CHLOG 2u
#define SPECTRUM_OVL_STATUS_HELP 3u
#define SPECTRUM_OVL_STATUS_HELP_STEP 4u
#define SPECTRUM_OVL_HINTS SPECTRUM_OVL_RULES
#define SPECTRUM_OVL_HINTS_SHOW 2u
#define SPECTRUM_OVL_HINTS_CLEAR 3u
#define SPECTRUM_OVL_SETUP 8u
#define SPECTRUM_OVL_SETUP_STEP 0u
#define SPECTRUM_OVL_INPUT_EDIT 9u
#define SPECTRUM_OVL_INPUT_EDIT_RENDER 0u
#define SPECTRUM_OVL_INPUT_EDIT_BEGIN_EMPTY 1u
#define SPECTRUM_OVL_INPUT_EDIT_STOP_CLEAR 2u
#define SPECTRUM_OVL_INPUT_EDIT_KEY 3u
#define SPECTRUM_OVL_INPUT_EDIT_HISTORY_ADD 4u
#define SPECTRUM_OVL_SAVELOAD 10u
#define SPECTRUM_OVL_SAVELOAD_LOAD_NCZS 0u
#define SPECTRUM_OVL_SAVELOAD_SAVE_NCZS 1u
#define SPECTRUM_OVL_SAVELOAD_ERASE_NCZS 2u
#define SPECTRUM_OVL_SAVELOAD_STAGE 3u
#define SPECTRUM_OVL_SAVELOAD_JOURNAL_APPEND 4u
#define SPECTRUM_OVL_RESTORE 11u
#define SPECTRUM_OVL_RESTORE_BUILD_FRAME 0u
#define SPECTRUM_OVL_RESTORE_DECODE 1u
#define SPECTRUM_OVL_RESTORE_REVIEW_INFO 2u
#define SPECTRUM_OVL_ABOUT 12u
#define SPECTRUM_OVL_ABOUT_RENDER 0u
#define SPECTRUM_OVL_ABOUT_STATS 1u
#define SPECTRUM_OVL_ABOUT_UPDATE_TOGGLE 2u
#define SPECTRUM_OVL_FILEUI 13u
#define SPECTRUM_OVL_FILEUI_RENDER 0u
#define SPECTRUM_OVL_FILEUI_PICK 1u
#define SPECTRUM_OVL_CONTROL 14u
#define SPECTRUM_OVL_CONTROL_CLASSIFY 0u
#define SPECTRUM_OVL_CONTROL_RECOVERY_RESUME 2u
#define SPECTRUM_OVL_CONFIG 15u
#define SPECTRUM_OVL_CONFIG_LOAD 0u
#define SPECTRUM_OVL_CONFIG_SAVE 1u
#define SPECTRUM_OVL_TIME_CONFIG 16u
#define SPECTRUM_OVL_TIME_CONFIG_UI 0u
#define SPECTRUM_OVL_TIME_CONFIG_STEP 1u
#define SPECTRUM_OVL_TIME_CONFIG_INIT 2u
#define SPECTRUM_OVL_TIME_CONFIG_COMMIT 3u
/* Overlay ids are atlas indexes: gen_overlay_atlas.py ORDER, then the target's
   Makefile ATLAS_EXTRA. check_overlay_entry_abi.py checks every target, so an
   overlay absent from a target's atlas must not define its id there. */
/* Half-open ranges: required game [0, CORE_FIRST), core and mixed
   [CORE_FIRST, OPTIONAL_FIRST), optional game [OPTIONAL_FIRST, COUNT). */
#define NETCHESSZX_OVERLAY_CORE_FIRST 2u
#ifdef NETCHESSZX_NEXT
#define NETCHESSZX_OVERLAY_OPTIONAL_FIRST 18u
#define NETCHESSZX_OVERLAY_COUNT 26u
#else
#ifdef NETCHESSZX_SPECTRANEXT
#define NETCHESSZX_OVERLAY_OPTIONAL_FIRST 20u
#define NETCHESSZX_OVERLAY_COUNT 27u
#else
#define NETCHESSZX_OVERLAY_OPTIONAL_FIRST 19u
#define NETCHESSZX_OVERLAY_COUNT 27u
#endif
#endif
#ifndef NETCHESSZX_NEXT
#ifndef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_JOURNAL 17u
#endif
#endif
#ifdef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_TIME 17u
#define SPECTRUM_OVL_TIME_SYNC 0u
#define SPECTRUM_OVL_TIME_CLOCK_RETRY_START 1u
#define SPECTRUM_OVL_TIME_CLOCK_RETRY_POLL 2u
#define SPECTRUM_OVL_TIME_CLOCK_RETRY_CANCEL 3u
#define SPECTRUM_OVL_LINK 18u
#endif
#define SPECTRUM_OVL_JOURNAL_LOAD SPECTRUM_OVL_SAVELOAD_LOAD_NCZS
#define SPECTRUM_OVL_JOURNAL_SAVE SPECTRUM_OVL_SAVELOAD_SAVE_NCZS
#define SPECTRUM_OVL_JOURNAL_ERASE SPECTRUM_OVL_SAVELOAD_ERASE_NCZS
#define SPECTRUM_OVL_JOURNAL_STAGE SPECTRUM_OVL_SAVELOAD_STAGE
#ifdef NETCHESSZX_NEXT
#define SPECTRUM_OVL_RECOVERY 17u
#else
#ifdef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_RECOVERY 19u
#else
#define SPECTRUM_OVL_RECOVERY 18u
#endif
#endif
#define SPECTRUM_OVL_RECOVERY_WRITE 0u
#define SPECTRUM_OVL_RECOVERY_CAPTURE 1u
#define SPECTRUM_OVL_RECOVERY_REPLAY 2u
#define SPECTRUM_OVL_RECOVERY_RETIRE 3u
#define SPECTRUM_OVL_RECOVERY_CONFIG_COMMIT 4u
#ifdef NETCHESSZX_NEXT
#define SPECTRUM_OVL_REVIEW_IO 18u
#define SPECTRUM_OVL_REVIEW 19u
#define SPECTRUM_OVL_STUDY 20u
#define SPECTRUM_OVL_REVIEW_PGN 21u
#define SPECTRUM_OVL_PGN_TEXT 22u
#define SPECTRUM_OVL_PGN_TAG 23u
#define SPECTRUM_OVL_PGN_SAN 24u
#define SPECTRUM_OVL_REVIEW_FILES 25u
#else
#ifdef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_REVIEW_IO 20u
#define SPECTRUM_OVL_REVIEW 21u
#define SPECTRUM_OVL_STUDY 22u
#define SPECTRUM_OVL_REVIEW_PGN 23u
#define SPECTRUM_OVL_PGN_TEXT 24u
#define SPECTRUM_OVL_PGN_TAG 25u
#define SPECTRUM_OVL_PGN_SAN 26u
#if SPECTRUM_OVL_RECOVERY != 19u || SPECTRUM_OVL_RECOVERY_CONFIG_COMMIT != 4u
#error "screen_dispatch.inc SpectraNext RECOVERY config-commit ids drifted"
#endif
#else
#define SPECTRUM_OVL_REVIEW_IO 19u
#define SPECTRUM_OVL_REVIEW 20u
#define SPECTRUM_OVL_STUDY 21u
#define SPECTRUM_OVL_REVIEW_PGN 22u
#define SPECTRUM_OVL_PGN_TEXT 23u
#define SPECTRUM_OVL_PGN_TAG 24u
#define SPECTRUM_OVL_PGN_SAN 25u
#define SPECTRUM_OVL_REVIEW_FILES 26u
#endif
#endif
#ifdef NETCHESSZX_SPECTRANEXT
#if SPECTRUM_OVL_RULES != 0u || SPECTRUM_OVL_BOARD != 1u || \
    SPECTRUM_OVL_BOARD + 1u != NETCHESSZX_OVERLAY_CORE_FIRST || \
    SPECTRUM_OVL_GUI_LOG != NETCHESSZX_OVERLAY_CORE_FIRST || \
    SPECTRUM_OVL_RECOVERY + 1u != NETCHESSZX_OVERLAY_OPTIONAL_FIRST || \
    SPECTRUM_OVL_REVIEW_IO != NETCHESSZX_OVERLAY_OPTIONAL_FIRST || \
    SPECTRUM_OVL_PGN_SAN + 1u != NETCHESSZX_OVERLAY_COUNT
#error "Overlay IDs do not match the required game, core/mixed and optional game ranges"
#endif
#else
#if SPECTRUM_OVL_RULES != 0u || SPECTRUM_OVL_BOARD != 1u || \
    SPECTRUM_OVL_BOARD + 1u != NETCHESSZX_OVERLAY_CORE_FIRST || \
    SPECTRUM_OVL_GUI_LOG != NETCHESSZX_OVERLAY_CORE_FIRST || \
    SPECTRUM_OVL_RECOVERY + 1u != NETCHESSZX_OVERLAY_OPTIONAL_FIRST || \
    SPECTRUM_OVL_REVIEW_IO != NETCHESSZX_OVERLAY_OPTIONAL_FIRST || \
    SPECTRUM_OVL_REVIEW_FILES + 1u != NETCHESSZX_OVERLAY_COUNT
#error "Overlay IDs do not match the required game, core/mixed and optional game ranges"
#endif
#endif
/* The FILE browser built for Setup review; same entries as FILEUI. */
#define SPECTRUM_OVL_REVIEW_FILES_RENDER 0u
#define SPECTRUM_OVL_REVIEW_FILES_PICK 1u
#define SPECTRUM_OVL_REVIEW_IO_RUN 0u
#define SPECTRUM_OVL_REVIEW_STEP 0u
#define SPECTRUM_OVL_STUDY_STEP 0u
#ifdef NETCHESSZX_SPECTRANEXT
#define SPECTRUM_OVL_STUDY_INSTALL 1u
#define SPECTRUM_OVL_STUDY_COMPUTER 2u /* overlay_loader.asm, at boot */
#endif
#define SPECTRUM_OVL_REVIEW_PGN_STEP 0u
#define SPECTRUM_OVL_PGN_TEXT_FEED 0u
/* Private durable storage shares PGN_TEXT's cold block; no nested dispatch. */
#define SPECTRUM_OVL_STORAGE_PREPARE 1u
#define SPECTRUM_OVL_STORAGE_PUBLISH 2u
#define SPECTRUM_OVL_STORAGE_REPAIR 3u
#define SPECTRUM_OVL_PGN_TAG_FEED 0u
#define SPECTRUM_OVL_PGN_TAG_INIT 1u
#define SPECTRUM_OVL_PGN_TAG_FINISH 2u
#define SPECTRUM_OVL_PGN_SAN_PARSE 0u
#define SPECTRUM_OVL_INVALID 0xffu

/* Nested dispatch returns 0 without changing the active overlay or IFF.
   Accepted overlay exec enters under DI and returns through an unconditional EI.
   Callees may re-enable interrupts internally; call only from normal app flow,
   not from a caller-owned DI section (a Classic 128K/+2 cache load HALTs for
   the next frame interrupt). The public return value is L/uint8_t;
   any 16-bit HL passthrough is an ASM-wrapper-local contract. Classic copies
   a fresh image on every load, but banking-Next and SpectraNext overlay pages
   are persistent RAM that a plain exec only remaps: entries must initialize
   mutable local state before reading it. */
#ifdef NETCHESSZX_HOST_TEST
uint8_t spectrum_overlay_exec(uint8_t ovl_id, uint8_t entry_id);
uint8_t spectrum_overlay_exec_cached(uint8_t ovl_id, uint8_t entry_id);
#else
/* Fastcall: one word, the overlay in L and its entry in H. */
uint8_t spectrum_overlay_exec(uint16_t pair) __z88dk_fastcall;
uint8_t spectrum_overlay_exec_cached(uint16_t pair) __z88dk_fastcall;
#define SPECTRUM_OVL_PAIR(ovl_id, entry_id) \
    ((uint16_t)(((uint16_t)(uint8_t)(entry_id) << 8) | (uint8_t)(ovl_id)))
#define spectrum_overlay_exec(ovl_id, entry_id) \
    spectrum_overlay_exec(SPECTRUM_OVL_PAIR(ovl_id, entry_id))
#define spectrum_overlay_exec_cached(ovl_id, entry_id) \
    spectrum_overlay_exec_cached(SPECTRUM_OVL_PAIR(ovl_id, entry_id))
#endif
uint8_t spectrum_assets_load(void);
void spectrum_assets_fatal(void);
extern uint8_t overlay_code_slot[];
extern uint8_t spectrum_overlay_loaded_id;

#endif
