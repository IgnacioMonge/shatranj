/* Next cold updater Page 79 (0x6000): manifest parse, CWD probe, notice/toggle. */

#include "updater_config.h"
#include "spectrum/update/update_shared.h"
#include "spectrum/update/update_ui.inc"
#include "spectrum/ui/info_panel.h"

static uint8_t next_cwd_present(void)
{
    uint8_t hdr[4];
    int16_t fd;
    int16_t got;

    fd = upd_esx_open_ro("SHATRANJ.nex");
    if (fd < 0) {
        return 0u;
    }
    got = upd_esx_read((uint16_t)fd, hdr, 4u);
    (void)upd_esx_close((uint16_t)fd);
    return (uint8_t)(got == 4 && hdr[0] == 'N' && hdr[1] == 'e' &&
                     hdr[2] == 'x' && hdr[3] == 't');
}

static void next_check_pause(uint8_t frames) __z88dk_fastcall
{
    while (frames-- != 0u) {
        spectrum_net_runtime_wait_frame_plain();
    }
}

uint8_t upd_next_check_boot(const char *buf, uint16_t len)
{
    shatranj_update_manifest_t *manifest = spectrum_update_manifest;

    if (!shatranj_update_manifest_parse(buf, len,
                                        SHATRANJ_UPDATE_TARGET_NEXT,
                                        manifest)) {
        spectrum_info_line(UPD_ROW_STATUS "UPDATES FAIL");
        next_check_pause(50u);
        return UPDATE_RC_NONE;
    }
    spectrum_info_line(UPD_ROW_STATUS "UPDATES OK");
    if (!shatranj_version_is_newer(NETCHESSZX_UPDATE_VERSION,
                                   manifest->version)) {
        next_check_pause(20u);
        return UPDATE_RC_NONE;
    }
    upd_set_available_notice(manifest->version, next_cwd_present());
    return UPDATE_RC_AVAILABLE;
}

uint8_t upd_next_parse_install(const char *buf, uint16_t len)
{
    shatranj_update_manifest_t *manifest = spectrum_update_manifest;

    if (!shatranj_update_manifest_parse(buf, len,
                                        SHATRANJ_UPDATE_TARGET_NEXT,
                                        manifest) ||
        !shatranj_version_is_newer(NETCHESSZX_UPDATE_VERSION,
                                   manifest->version)) {
        return UPDATE_RC_ERR_NET;
    }
    return next_cwd_present() ? UPDATE_RC_OK : UPDATE_RC_ERR_IO;
}
