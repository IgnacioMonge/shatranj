/* Combined Classic cold auto-updater (0x9000..0xB5FF while window backed up).
   Must NEVER call any resident symbol inside [0x9000, 0xB600) or [0x6800, 0x7000). */

#include <string.h>

#include "updater_config.h"
#include "spectrum/update/update_shared.h"

#ifndef UPD_CAT_DEFINED
#define UPD_CAT_DEFINED
static char *upd_cat(char *dst, const char *src)
{
    while (*src != '\0') {
        *dst++ = *src++;
    }
    *dst = '\0';
    return dst;
}
#endif

#include "spectrum/update/update_ui.inc"
#include "spectrum/update/update_swap.inc"

static char *classic_manifest_dst;
static uint16_t classic_manifest_len;
static int16_t classic_fd = -1;
static uint32_t classic_written;
static uint32_t classic_expected;
static const char classic_host[] = NETCHESSZX_UPDATE_HOST;
static const char classic_ver[] = NETCHESSZX_UPDATE_VERSION;
static const char classic_dl_verb[] = "DOWNLOADING";

static upd_http_req_t classic_req = {
    classic_host, NETCHESSZX_UPDATE_PORT, NETCHESSZX_UPDATE_PATH,
    0, 0u, 0, 0, 0
};

static uint8_t classic_http_get(const char *path_b, uint16_t chunk_tout,
                                upd_sink_fn sink, uint32_t *out_bytes)
{
    uint8_t rx_buf[UPD_CHUNK_MAX];

    classic_req.path_b = path_b;
    classic_req.chunk_tout = chunk_tout;
    classic_req.sink = sink;
    classic_req.rx_buf = rx_buf;
    classic_req.out_bytes = out_bytes;
    return upd_http_get_req(&classic_req);
}

static uint8_t classic_manifest_sink(const uint8_t *buf, uint16_t len)
{
    if (len > (uint16_t)(SHATRANJ_UPDATE_MANIFEST_MAX - classic_manifest_len)) {
        return 2u;
    }
    memcpy(classic_manifest_dst + classic_manifest_len, buf, len);
    classic_manifest_len += len;
    return 1u;
}

static uint8_t classic_file_sink(const uint8_t *buf, uint16_t len)
{
    int16_t w;
    if (classic_fd < 0) {
        upd_io_step = 0u;
        return 0u;
    }
    if (classic_written + len > classic_expected) {
        upd_io_step = 8u;
        return 2u;
    }
    upd_esx_last_err = 0u;
    upd_io_step = 8u;
    w = upd_esx_write((uint16_t)classic_fd, buf, len);
    if (w != (int16_t)len) {
        return 0u;
    }
    classic_written += len;
    upd_progress_add(classic_dl_verb, len);
    return 1u;
}

extern const char asset_filename[];
extern const uint8_t asset_tap_known;

static uint8_t classic_cwd_present(const shatranj_update_manifest_t *m)
{
    const char *name = m->files[0].name;
    int16_t fd;

    if (!asset_tap_known || m->file_count != 1u || strcasecmp(asset_filename, name) != 0) {
        return 0u;
    }
    fd = upd_esx_open_ro(name);
    if (fd < 0) {
        return 0u;
    }
    (void)upd_esx_close((uint16_t)fd);
    return 1u;
}

static void classic_pause(uint8_t frames) __z88dk_fastcall
{
    while (frames-- != 0u) {
        spectrum_frame_wait();
    }
}

static void upd_show_err_and_wait(uint8_t rc) __z88dk_fastcall
{
    upd_notify_error_rc(rc);
}

uint8_t spectrum_update_classic_boot(void)
{
    char manifest_buf[SHATRANJ_UPDATE_MANIFEST_MAX];
    uint32_t total = 0UL;
    shatranj_update_manifest_t *manifest;
    uint8_t rc;

    if (upd_auto_is_off() || classic_host[0] == '\0') {
        return UPDATE_RC_NONE;
    }
    spectrum_info_line(UPD_ROW_STATUS "UPDATES");
    spectrum_gui_notify_persistent("BREAK TO SKIP");
    classic_manifest_dst = manifest_buf;
    classic_manifest_len = 0u;
    manifest = spectrum_update_manifest;
    rc = classic_http_get("/classic.txt", 125u, classic_manifest_sink, &total);
    spectrum_gui_notify_persistent("");
    if (rc == UPDATE_RC_CANCEL) {
        return UPDATE_RC_NONE;
    }
    if (rc != UPDATE_RC_OK ||
        total != (uint32_t)classic_manifest_len ||
        !shatranj_update_manifest_parse(manifest_buf, classic_manifest_len,
                                        SHATRANJ_UPDATE_TARGET_CLASSIC,
                                        manifest)) {
        spectrum_info_line(UPD_ROW_STATUS "UPDATES FAIL");
        classic_pause(50u);
        return UPDATE_RC_NONE;
    }
    spectrum_info_line(UPD_ROW_STATUS "UPDATES OK");
    if (!shatranj_version_is_newer(classic_ver, manifest->version)) {
        classic_pause(20u);
        return UPDATE_RC_NONE;
    }
    upd_set_available_notice(manifest->version, classic_cwd_present(manifest));
    return UPDATE_RC_AVAILABLE;
}

uint8_t spectrum_update_classic_install(void)
{
    char manifest_buf[SHATRANJ_UPDATE_MANIFEST_MAX];
    shatranj_update_manifest_t *m = spectrum_update_manifest;
    const shatranj_update_file_t *f;
    uint8_t n;
    uint8_t i;
    uint8_t rc;
    uint8_t aborted;
    uint32_t total_all = 0UL;
    uint32_t mf_total = 0UL;
    char subpath[32];

    if (classic_host[0] == '\0') {
        rc = UPDATE_RC_ERR_NET;
        goto notify;
    }
    if (!upd_confirm_yn()) {
        return UPDATE_RC_NONE;
    }

    upd_io_step = 0u;
    upd_ui_begin();
    classic_manifest_dst = manifest_buf;
    classic_manifest_len = 0u;
    rc = classic_http_get("/classic.txt", 125u, classic_manifest_sink, &mf_total);
    if (rc == UPDATE_RC_CANCEL) {
        goto notify;
    }
    if (rc != UPDATE_RC_OK ||
        mf_total != (uint32_t)classic_manifest_len ||
        !shatranj_update_manifest_parse(manifest_buf, classic_manifest_len,
                                        SHATRANJ_UPDATE_TARGET_CLASSIC, m) ||
        !shatranj_version_is_newer(classic_ver, m->version)) {
        rc = UPDATE_RC_ERR_NET;
        goto notify;
    }
    n = m->file_count;
    if (n == 0u || n > SHATRANJ_UPDATE_MAX_FILES || !classic_cwd_present(m)) {
        rc = UPDATE_RC_ERR_IO;
        goto notify;
    }

    for (i = 0u, f = m->files; i < n; ++i, ++f) {
        total_all += f->size;
    }

    upd_progress_begin(classic_dl_verb, &total_all);
    for (i = 0u, f = m->files; i < n; ++i, ++f) {
        char *d = subpath;
        uint32_t rx_total = 0UL;

        (void)upd_esx_unlink(upd_stage_new[i]);
        upd_io_step = 7u;
        classic_fd = upd_esx_create(upd_stage_new[i]);
        if (classic_fd < 0) {
            rc = UPDATE_RC_ERR_IO;
            goto fail;
        }
        classic_written = 0UL;
        classic_expected = f->size;
        upd_esx_last_err = (uint8_t)(i + 1u);
        upd_io_step = 0u;

        *d++ = '/';
        d = upd_cat(d, m->version);
        *d++ = '/';
        (void)upd_cat(d, f->name);

        rc = classic_http_get(subpath, 750u, classic_file_sink, &rx_total);
        if (!upd_esx_close((uint16_t)classic_fd) && rc == UPDATE_RC_OK) {
            upd_io_step = 9u;
            rc = UPDATE_RC_ERR_IO;
        }
        classic_fd = -1;
        if (rc != UPDATE_RC_OK) {
            if (rc == UPDATE_RC_ERR_NET) {
                upd_esx_last_err = (uint8_t)(i + 1u);
            }
            goto fail;
        }
        if (classic_written != classic_expected) {
            upd_esx_last_err = (uint8_t)(i + 1u);
            upd_io_step = 8u;
            rc = UPDATE_RC_ERR_NET;
            goto fail;
        }
    }

    upd_progress_begin(upd_verify_verb, &total_all);
    for (i = 0u, f = m->files; i < n; ++i, ++f) {
        if (!upd_verify_file_sha(upd_stage_new[i], f, &aborted)) {
            rc = aborted ? UPDATE_RC_CANCEL : UPDATE_RC_ERR_SHA;
            goto fail;
        }
    }

    rc = upd_swap_and_reboot(m);
    goto notify;

fail:
    upd_cleanup_new_files(n);
notify:
    if (rc != UPDATE_RC_OK) {
        upd_show_err_and_wait(rc);
    }
    return rc;
}
