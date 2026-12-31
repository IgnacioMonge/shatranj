/* Next cold updater Page 80 (0x6000): on-SD SHA-256 verification and swap. */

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

#include "spectrum/update/update_swap.inc"

uint8_t upd_next_verify_and_install(uint8_t download_rc) __z88dk_fastcall
{
    const shatranj_update_manifest_t *m = spectrum_update_manifest;
    uint8_t aborted;
    uint8_t rc = download_rc;

    upd_io_step = 0u;
    if (rc != UPDATE_RC_OK) {
        goto fail_unlink;
    }
    if (m->file_count != 1u) {
        rc = UPDATE_RC_ERR_IO;
        goto fail_unlink;
    }

    upd_progress_begin(upd_verify_verb, &m->files[0].size);
    if (!upd_verify_file_sha(upd_next_new, &m->files[0], &aborted)) {
        rc = aborted ? UPDATE_RC_CANCEL : UPDATE_RC_ERR_SHA;
    fail_unlink:
        (void)upd_esx_unlink(upd_next_new);
    fail_notify:
        upd_notify_error_rc(rc);
        return rc;
    }

    rc = upd_swap_and_reboot(m);
    if (rc != UPDATE_RC_OK) {
        goto fail_notify;
    }
    return rc;
}
