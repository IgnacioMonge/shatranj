/* Shared CWD probe, download staging, SHA-256 verification, and rollback swap. */

#include <stddef.h>
#include <string.h>

#include "spectrum/ui/info_panel.h"

static const char upd_press_key[] = ". PRESS KEY";
static const char upd_verify_verb[] = "VERIFYING";
static const char upd_hex[] = "0123456789ABCDEF";
#ifdef NETCHESSZX_NEXT_BANKING
static const char upd_next_cur[] = "SHATRANJ.nex";
static const char upd_next_new[] = "SHATNEW.NEX";
static const char upd_next_old[] = "SHATOLD.NEX";
#endif

#ifndef NETCHESSZX_NEXT_BANKING
typedef char upd_manifest_layout_ok[
    sizeof(shatranj_update_file_t) == 49u &&
    offsetof(shatranj_update_manifest_t, file_count) == 16u &&
    offsetof(shatranj_update_manifest_t, files) == 17u ? 1 : -1];
#endif

static void upd_notify_error_rc(uint8_t rc) __z88dk_fastcall
{
    char msg[29];
    char *q;
    if (
#ifdef NETCHESSZX_NEXT_BANKING
        rc == UPDATE_RC_ERR_IO
#else
        (rc == UPDATE_RC_ERR_IO || rc == UPDATE_RC_ERR_NET)
#endif
        && upd_io_step != 0u) {
        uint8_t err = upd_esx_last_err;
#ifndef NETCHESSZX_NEXT_BANKING
        if (rc == UPDATE_RC_ERR_IO) {
#endif
            q = upd_cat(msg, "DISK ERR ");
            *q++ = (char)('0' + upd_io_step);
            *q++ = '/';
            *q++ = upd_hex[err >> 4];
            *q++ = upd_hex[err & 0x0Fu];
#ifndef NETCHESSZX_NEXT_BANKING
        } else {
            q = upd_cat(msg, "NET ERR ");
            *q++ = (char)('0' + err);
            *q++ = '/';
            *q++ = (char)('0' + upd_io_step);
        }
#endif
    } else {
        const char *pfx = "UPDATE FAILED";
        if (rc == UPDATE_RC_CANCEL) {
            pfx = "UPDATE CANCELLED";
        } else if (rc == UPDATE_RC_ERR_SHA) {
            pfx = "SHA-256 MISMATCH";
        } else if (rc == UPDATE_RC_ERR_IO) {
            pfx = "UPDATE DISK ERR";
        }
        q = upd_cat(msg, pfx);
    }
    (void)upd_cat(q, upd_press_key);
    spectrum_gui_notify(msg, 1u);
    upd_wait_any_key();
    spectrum_gui_notify_persistent("");
}

static uint8_t upd_verify_file_sha(const char *path,
                                   const shatranj_update_file_t *f,
                                   uint8_t *aborted)
{
    uint8_t io_buf[1024];
    uint8_t sha_state[UPD_SHA256_STATE_SIZE];
    uint8_t sha_digest[32];
    int16_t fd;
    int16_t got;
    uint8_t ok = 0u;

    *aborted = 0u;
    fd = upd_esx_open_ro(path);
    if (fd < 0) {
        return 0u;
    }
    sha256_z80_init(sha_state);
    for (;;) {
        if (upd_poll_break()) {
            *aborted = 1u;
            goto close_out;
        }
        got = upd_esx_read((uint16_t)fd, io_buf, 1024u);
        if (got < 0) {
            goto close_out;
        }
        if (got == 0) {
            break;
        }
        sha256_z80_update(sha_state, io_buf, (uint16_t)got);
        upd_progress_add(upd_verify_verb, (uint16_t)got);
    }
    if (upd_progress_done_eq_total()) {
        sha256_z80_final(sha_state, sha_digest);
        ok = (uint8_t)(memcmp(sha_digest, f->sha256, 32u) == 0);
    }
close_out:
    (void)upd_esx_close((uint16_t)fd);
    return ok;
}

static void upd_show_ver_line(const char *ver, const char *suffix)
{
    char msg[29];
    char *q = upd_cat(msg, UPD_ROW_ACTION "UPDATE ");
    while (*ver != '\0' && q < msg + 18) {
        *q++ = *ver++;
    }
    (void)upd_cat(q, suffix);
    spectrum_info_line(msg);
    spectrum_info_line(UPD_ROW_ETA);
}

static uint8_t upd_swap_and_reboot(const shatranj_update_manifest_t *m)
{
    upd_show_ver_line(m->version, " VERIFIED");
    upd_io_step = 0u;
#ifdef NETCHESSZX_NEXT_BANKING
    (void)upd_esx_unlink(upd_next_old);
    upd_io_step = 1u;
    if (!upd_esx_rename(upd_next_cur, upd_next_old)) {
        goto swap_fail;
    }
    upd_io_step = 2u;
    if (!upd_esx_rename(upd_next_new, upd_next_cur)) {
        (void)upd_esx_rename(upd_next_old, upd_next_cur);
    swap_fail:
        (void)upd_esx_unlink(upd_next_new);
        return UPDATE_RC_ERR_IO;
    }
    (void)upd_esx_unlink(upd_next_old);
#else
    if (!upd_classic_swap_files(m)) {
        return UPDATE_RC_ERR_IO;
    }
#endif

    upd_show_ver_line(m->version, " COMPLETED");
    spectrum_gui_notify_persistent("PRESS ANY KEY TO RESTART");
    upd_wait_any_key();
#ifdef NETCHESSZX_NEXT_BANKING
    {
        static const char upd_restarting[] = UPD_ROW_ACTION "RESTARTING...";
        upd_progress_begin(upd_restarting + 1, &m->files[0].size);
        spectrum_info_line(upd_restarting);
        spectrum_info_line(UPD_ROW_ETA);
        spectrum_gui_notify_persistent("");
    }
#endif
    upd_platform_reboot();
    return UPDATE_RC_OK;
}
