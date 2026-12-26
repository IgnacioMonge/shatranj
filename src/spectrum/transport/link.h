#ifndef NETCHESSZX_SPECTRUM_LINK_H
#define NETCHESSZX_SPECTRUM_LINK_H

#include <stdint.h>

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

#define SPECTRUM_LINK_PAYLOAD_MAX 48u
#define SPECTRUM_LINK_READ_TIMEOUT (-3)
#define SPECTRUM_LINK_CANCELLED 2u
#define SPECTRUM_LINK_NOT_HOST 3u
#define SPECTRUM_LINK_FAILED 4u
#define SPECTRUM_LINK_PAYLOAD_RETAINED 0x01u
#define SPECTRUM_LINK_PAYLOAD_GAME_ROUTE 0x02u
#define SPECTRUM_LINK_PREFLIGHT_FAILED 0u
#define SPECTRUM_LINK_PREFLIGHT_OK 1u
#define SPECTRUM_LINK_PREFLIGHT_RETRYING 2u
#define SPECTRUM_LINK_PREFLIGHT_OVL_FAIL 3u
#define SPECTRUM_NET_MQTT_CONNECT_WILL 0x01u

/* Transport contract shared by Spectrum and Next:
   - read_payload() copies a transport-owned RX payload into caller storage.
   - payload_scratch() returns storage unused by the active backend; it may
     borrow inactive-backend storage but never the active RX queue/parser.
   - send() and background_drain() may pump the transport,
     but must not destroy a queued RX payload before read_payload() copies it.
   - link state belongs here; board/game/session state belongs above this API. */

void spectrum_net_start_uart(void);
uint8_t spectrum_net_listen(void);
uint8_t spectrum_net_connect_host(void);
uint8_t spectrum_net_wait_pc_connect(void);
void spectrum_net_direct_peer_mark_valid(void);
int16_t spectrum_net_read_payload(char *payload, uint8_t payload_cap);
uint8_t spectrum_net_send_text(const char *text) NETCHESSZX_FASTCALL;
char *spectrum_net_payload_scratch(void);
uint8_t spectrum_net_payload_flags(void);
void spectrum_net_background_drain(void);
/* Resident-only clock retry plus transport pump. */
void spectrum_net_background_drain_clock(void);
/* quiet: warm return to Setup. Do the ESP work the reconnect needs without
   repainting the cold-boot preflight panel. */
uint8_t spectrum_net_preflight_run(uint8_t quiet) NETCHESSZX_FASTCALL;
const char *spectrum_net_last_ip(void);
uint8_t spectrum_net_sync_time(void);
/* Classic RTC: MQTT_TX reads it and sets the clock and the FAT date (save
   names stamp it). Returns 0 without one. */
uint8_t spectrum_net_apply_rtc_clock(void);
void spectrum_net_clock_retry_start(void);
void spectrum_net_clock_retry_cancel(void);

#define spectrum_link_listen spectrum_net_listen
#define spectrum_link_connect_host spectrum_net_connect_host
#ifdef NETCHESSZX_SPECTRANEXT
void spectrum_net_close_direct(uint8_t wait_frames) NETCHESSZX_FASTCALL;
uint8_t spectrum_net_select_host(void);
uint8_t spectrum_net_join_host(void);
/* Setup's CODE row drives the MATCH host lobby a frame at a time after
   spectrum_net_listen registered it: non-zero is one registration step
   (stop once netchesszx_match_code holds the controller's code), zero
   drops the code and is one cancel step. Returns non-zero while the lobby
   is still open: keep calling with zero until it returns 0. */
uint8_t spectrum_net_match_setup(uint8_t want) NETCHESSZX_FASTCALL;
/* Setup's CODE ON lobby: QUIET while it only holds the code, its name without
   the role mark the picker lists; ANNOUNCE from START until the overlay adds
   the mark. Any other registration carries the mark from the start. */
#define NETCHESSZX_SETUP_LOBBY_QUIET 1u
#define NETCHESSZX_SETUP_LOBBY_ANNOUNCE 2u
#ifdef NETCHESSZX_FIXED_LOW_RAM
#define netchesszx_setup_lobby \
    (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_ADDR)
#else
extern uint8_t netchesszx_setup_lobby;
#endif
#endif
#define spectrum_link_wait_pc_connect spectrum_net_wait_pc_connect
#define spectrum_link_direct_peer_mark_valid spectrum_net_direct_peer_mark_valid
#define spectrum_link_read_payload spectrum_net_read_payload
#define spectrum_link_send_text spectrum_net_send_text
#define spectrum_link_payload_scratch spectrum_net_payload_scratch
#define spectrum_link_payload_flags spectrum_net_payload_flags
#define spectrum_link_background_drain spectrum_net_background_drain_clock
#define spectrum_link_preflight_run spectrum_net_preflight_run
#define spectrum_link_sync_time spectrum_net_sync_time
#define spectrum_link_clock_retry_start spectrum_net_clock_retry_start
#define spectrum_link_clock_retry_cancel spectrum_net_clock_retry_cancel

uint8_t spectrum_net_mqtt_connect(uint8_t flags) NETCHESSZX_FASTCALL;
uint8_t spectrum_net_mqtt_subscribe_side(void);
uint8_t spectrum_net_mqtt_subscribe_seat(void);
#ifdef NETCHESSZX_SDCC_IY
uint8_t spectrum_net_mqtt_send_routed(void);
#else
void spectrum_net_mqtt_set_publish_flags(uint8_t flags) NETCHESSZX_FASTCALL;
#endif
uint8_t spectrum_net_mqtt_publish(const char *payload) NETCHESSZX_FASTCALL;
uint8_t spectrum_net_mqtt_publish_setup(uint8_t mode) NETCHESSZX_FASTCALL;
uint8_t spectrum_net_mqtt_publish_presence(uint8_t flags) NETCHESSZX_FASTCALL;
void mqtt_abort_stream_mode(void);

#define spectrum_net_mqtt_stop mqtt_abort_stream_mode

#endif
