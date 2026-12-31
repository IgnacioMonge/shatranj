#ifndef NETCHESSZX_SPECTRUM_UPDATE_SHARED_H
#define NETCHESSZX_SPECTRUM_UPDATE_SHARED_H

#include <stdint.h>

#include "common/update/update_manifest.h"
#include "spectrum/lowram_map.h"

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

#ifndef NETCHESSZX_CALLEE
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_CALLEE __z88dk_callee
#else
#define NETCHESSZX_CALLEE
#endif
#endif

#define UPDATE_RC_NONE      0u
#define UPDATE_RC_AVAILABLE 1u
#define UPDATE_RC_MANUAL    2u
#define UPDATE_RC_OK        3u
#define UPDATE_RC_CANCEL    4u
#define UPDATE_RC_ERR_NET   5u
#define UPDATE_RC_ERR_SHA   6u
#define UPDATE_RC_ERR_IO    7u

/* Shared low-RAM manifest handoff across check and install steps.
   Setup owns MOVE_LOG/CHAT_LOG only lazily through MENU_CONFIG, and
   update_bridge resets logs before returning to Setup. */
#define NETCHESSZX_UPDATE_MANIFEST_ADDR NETCHESSZX_LOWRAM_MOVE_LOG_ADDR

typedef char upd_manifest_fits_arena[
    sizeof(shatranj_update_manifest_t) <=
    (NETCHESSZX_LOWRAM_MOVE_LOG_SIZE + NETCHESSZX_LOWRAM_CHAT_LOG_SIZE) ? 1 : -1];

#define spectrum_update_manifest \
    ((shatranj_update_manifest_t *)NETCHESSZX_UPDATE_MANIFEST_ADDR)

#define UPD_ROW_STATUS   "\013" /* Row 11: UPDATES [OK|FAIL] (preflight tail) */
#define UPD_ROW_ACTION   "\016" /* Row 14: phase + % / VERIFIED / COMPLETED (below row 11/12 header) */
#define UPD_ROW_ETA      "\020" /* Row 16: ETA: MMm SSs (below row 15 progress bar) */

void spectrum_frame_wait(void);
void spectrum_gui_notify(const char *text, uint8_t is_error);
void spectrum_gui_notify_persistent(const char *text) NETCHESSZX_FASTCALL;

void spectrum_update_on_boot(void);
void spectrum_update_pulse(void);

#ifdef NETCHESSZX_NEXT_BANKING
#define UPD_CHUNK_MAX 2048u
#else
#define UPD_CHUNK_MAX 1024u
#endif

typedef uint8_t (*upd_sink_fn)(const uint8_t *buf, uint16_t len);

typedef struct {
    const char *host;
    uint16_t port;
    const char *path_a;
    const char *path_b;
    uint16_t chunk_tout;
    upd_sink_fn sink;
    uint8_t *rx_buf;
    uint32_t *out_bytes;
} upd_http_req_t;

typedef char upd_http_req_layout_ok[sizeof(upd_http_req_t) == 16u ? 1 : -1];

/* Fast UART body reader, HTTP GET, progress bar, & Next baud helpers. */
uint8_t upd_http_get_req(const upd_http_req_t *req) NETCHESSZX_FASTCALL;
uint8_t upd_uart_read_buf(uint8_t *dst, uint16_t len,
                          uint16_t t0, uint16_t tout) NETCHESSZX_CALLEE;
void upd_ui_begin(void);
void upd_progress_begin(const char *verb,
                        const uint32_t *total) NETCHESSZX_CALLEE;
void upd_progress_add(const char *verb, uint16_t delta) NETCHESSZX_CALLEE;
uint8_t upd_progress_done_eq_total(void);
#ifdef NETCHESSZX_NEXT_BANKING
uint8_t upd_next_uart_flow_is_on(void);
void upd_next_uart_set_baud(uint8_t fast) NETCHESSZX_FASTCALL;
/* 1 = requested rate confirmed, 0 = fast skipped or recovered at 115200,
   UPDATE_RC_ERR_NET = 115200 unavailable. Check out_break on a skipped switch. */
uint8_t upd_next_switch_baud_asm(uint16_t fast_and_flow,
                                 uint8_t *out_break) NETCHESSZX_CALLEE;
#endif

/* CWD (*) esxDOS I/O wrappers + platform helpers in asm/update/esx_cwd_io.asm. */
int16_t upd_esx_open_ro(const char *path) NETCHESSZX_FASTCALL;
int16_t upd_esx_create(const char *path) NETCHESSZX_FASTCALL;
int16_t upd_esx_read(uint16_t handle, void *buf, uint16_t len) NETCHESSZX_CALLEE;
int16_t upd_esx_write(uint16_t handle, const void *buf,
                      uint16_t len) NETCHESSZX_CALLEE;
uint8_t upd_esx_close(uint16_t handle) NETCHESSZX_FASTCALL;
uint8_t upd_esx_unlink(const char *path) NETCHESSZX_FASTCALL;
uint8_t upd_esx_rename(const char *old_path,
                       const char *new_path) NETCHESSZX_CALLEE;
extern uint8_t upd_esx_last_err;
extern uint8_t upd_io_step;
#ifndef NETCHESSZX_NEXT_BANKING
extern const char *const upd_stage_new[SHATRANJ_UPDATE_MAX_FILES];
void upd_cleanup_new_files(uint8_t count) NETCHESSZX_FASTCALL;
uint8_t upd_classic_swap_files(
    const shatranj_update_manifest_t *m) NETCHESSZX_FASTCALL;
#endif
uint8_t upd_poll_break(void);
void upd_wait_any_key(void);
uint8_t upd_confirm_yn(void);
void upd_platform_reboot(void);
uint8_t upd_auto_is_off(void);
void upd_auto_set_off(uint8_t off) NETCHESSZX_FASTCALL;
void upd_toggle_auto(void);
void upd_set_boot_state(uint8_t state) NETCHESSZX_FASTCALL;
uint8_t spectrum_update_take_notice(void);
void spectrum_update_manual(uint8_t mode) NETCHESSZX_FASTCALL;

/* Pure Z80 SHA-256 kernels in asm/update/sha256_z80.asm and sha256_next_fast.asm. */
#define UPD_SHA256_STATE_SIZE 104u
void sha256_z80_init(uint8_t *state) NETCHESSZX_FASTCALL;
void sha256_z80_update(uint8_t *state, const void *data,
                       uint16_t len) NETCHESSZX_CALLEE;
void sha256_z80_final(uint8_t *state, uint8_t *out32) NETCHESSZX_CALLEE;

#endif
