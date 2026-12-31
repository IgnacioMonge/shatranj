/* Next cold updater Page 78 (0x6000): HTTP manifest fetch & 921600-baud download. */

#include <string.h>

#include "updater_config.h"
#include "spectrum/update/update_shared.h"
#include "spectrum/ui/info_panel.h"

static char *fetch_dst;
static uint16_t fetch_len;
static uint8_t fetch_fd;
static uint32_t fetch_rem;
static const char fetch_dl_verb[] = "DOWNLOADING";
static const char fetch_host[] = NETCHESSZX_UPDATE_HOST;
static const char fetch_stage_new[] = "SHATNEW.NEX";

static char *upd_cat(char *dst, const char *src)
{
    while (*src != '\0') {
        *dst++ = *src++;
    }
    *dst = '\0';
    return dst;
}

static upd_http_req_t fetch_req = {
    fetch_host, NETCHESSZX_UPDATE_PORT, NETCHESSZX_UPDATE_PATH,
    0, 0u, 0, 0, 0
};

static uint8_t next_http_get(const char *path_b, uint16_t chunk_tout,
                             upd_sink_fn sink, uint32_t *out_bytes)
{
    uint8_t rx_buf[UPD_CHUNK_MAX];

    fetch_req.path_b = path_b;
    fetch_req.chunk_tout = chunk_tout;
    fetch_req.sink = sink;
    fetch_req.rx_buf = rx_buf;
    fetch_req.out_bytes = out_bytes;
    return upd_http_get_req(&fetch_req);
}

static uint8_t manifest_sink(const uint8_t *buf, uint16_t len)
{
    if (len > (uint16_t)(SHATRANJ_UPDATE_MANIFEST_MAX - fetch_len)) {
        return 2u;
    }
    memcpy(fetch_dst + fetch_len, buf, len);
    fetch_len += len;
    return 1u;
}

static uint8_t download_sink(const uint8_t *buf, uint16_t len)
{
    if ((uint32_t)len > fetch_rem) {
        return 2u;
    }
    if (upd_esx_write(fetch_fd, buf, len) != (int16_t)len) {
        return 0u;
    }
    fetch_rem -= len;
    upd_progress_add(fetch_dl_verb, len);
    return 1u;
}

uint8_t upd_fetch_install_flag;

uint16_t upd_next_fetch_common(char *dst) __z88dk_fastcall
{
    uint32_t total;
    uint8_t inst = upd_fetch_install_flag;
    uint8_t rc;

    if (inst) {
        upd_ui_begin();
    }
    if (fetch_host[0] == '\0') {
        dst[0] = (char)UPDATE_RC_ERR_NET;
        return 0u;
    }
    if (!inst) {
        spectrum_info_line(UPD_ROW_STATUS "UPDATES");
        spectrum_gui_notify_persistent("BREAK TO SKIP");
    }
    fetch_dst = dst;
    fetch_len = 0u;
    rc = next_http_get("/next.txt", 125u, manifest_sink, &total);
    if (!inst) {
        spectrum_gui_notify_persistent("");
    }
    if (rc == UPDATE_RC_CANCEL) {
        dst[0] = (char)UPDATE_RC_CANCEL;
        return 0u;
    }
    if (rc != UPDATE_RC_OK || fetch_len == 0u) {
        if (inst) {
            dst[0] = (char)UPDATE_RC_ERR_NET;
        } else {
            uint8_t i = 50u;
            spectrum_info_line(UPD_ROW_STATUS "UPDATES FAIL");
            while (i-- != 0u) {
                spectrum_frame_wait();
            }
        }
        return 0u;
    }
    return fetch_len;
}

uint8_t upd_next_download_file(void)
{
    const shatranj_update_manifest_t *m = spectrum_update_manifest;
    char subpath[32];
    char *d = subpath;
    uint32_t rx_total;
    uint8_t flow_on;
    uint8_t brk = 0u;
    uint8_t fast_baud;
    int16_t fd;
    uint8_t rc;

    if (m->file_count != 1u) {
        return UPDATE_RC_ERR_IO;
    }
    *d++ = '/';
    d = upd_cat(d, m->version);
    *d++ = '/';
    (void)upd_cat(d, m->files[0].name);

    flow_on = upd_next_uart_flow_is_on();
    fast_baud = upd_next_switch_baud_asm(
        (uint16_t)(((uint16_t)flow_on << 8) | 1u), &brk);
    if (fast_baud == UPDATE_RC_ERR_NET) {
        return UPDATE_RC_ERR_NET;
    }
    if (brk) {
        /* BREAK during UART_CUR can coincide with a successful fast ping. */
        rc = UPDATE_RC_CANCEL;
        goto restore_baud;
    }

    for (;;) {
        fetch_rem = m->files[0].size;
        upd_progress_begin(fetch_dl_verb, &fetch_rem);
        (void)upd_esx_unlink(fetch_stage_new);
        fd = upd_esx_create(fetch_stage_new);
        if (fd < 0) {
            rc = UPDATE_RC_ERR_IO;
        } else {
            fetch_fd = (uint8_t)fd;
            rc = next_http_get(subpath, 750u, download_sink, &rx_total);
            if (!upd_esx_close(fetch_fd) && rc == UPDATE_RC_OK) {
                rc = UPDATE_RC_ERR_IO;
            }
        }
    restore_baud:
        if (fast_baud &&
            upd_next_switch_baud_asm((uint16_t)((uint16_t)flow_on << 8), &brk) != 1u) {
            return UPDATE_RC_ERR_NET;  /* VERIFY removes the staged file on error. */
        }
        if (rc == UPDATE_RC_OK && fetch_rem == 0UL) {
            return UPDATE_RC_OK;
        }
        (void)upd_esx_unlink(fetch_stage_new);
        if (rc == UPDATE_RC_CANCEL || rc == UPDATE_RC_ERR_IO) {
            return rc;
        }
        if (!fast_baud) {
            return UPDATE_RC_ERR_NET;
        }
        fast_baud = 0u;
    }
}
