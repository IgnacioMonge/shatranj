#include "spectrum/overlay/overlay_api.h"
#include "spectrum/app/time.h"

/* RECOVERY is the only reader of the FAT date and time. */
uint16_t spectrum_net_runtime_fat_date(void)
{
    return spectrum_time_fat_date();
}

uint16_t spectrum_net_runtime_fat_time(void)
{
    return spectrum_time_fat_time();
}

int16_t spectrum_net_runtime_fat_day_delta(void)
{
    return spectrum_time_fat_day_delta();
}
