/* Shared bottom-notice Y/N prompt & manual-update notices for cold updaters. */

#include "spectrum/platform/input.h"
#include "spectrum/platform/net_runtime.h"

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

static void upd_notify_ver(const char *ver, const char *suffix,
                           uint8_t max_prefix_len)
{
    char msg[29];
    char *q = msg;
    *q++ = 'V';
    while (*ver != '\0' && (uint8_t)(q - msg) < max_prefix_len) {
        *q++ = *ver++;
    }
    (void)upd_cat(q, suffix);
    spectrum_gui_notify_persistent(msg);
}

static void upd_set_available_notice(const char *ver, uint8_t is_auto)
{
    if (is_auto) {
        upd_notify_ver(ver, " AVAILABLE", 7u);
        upd_set_boot_state(0x83u);
    } else {
        upd_notify_ver(ver, " AVAIL. MANUAL UPDATE", 6u);
        upd_set_boot_state(0x81u);
    }
}
