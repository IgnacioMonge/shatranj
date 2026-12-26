#ifndef NETCHESSZX_SPECTRUM_RENDER_STATUS_H
#define NETCHESSZX_SPECTRUM_RENDER_STATUS_H

#include <stdint.h>

#define SPECTRUM_STATUS_PHASE_MASK 0x07u
#define SPECTRUM_STATUS_PLATFORM_SHIFT 3u
#define SPECTRUM_STATUS_PLATFORM_MASK 0x38u
#define SPECTRUM_STATUS_PLATFORM_BITS(platform) \
    ((uint8_t)(((platform) & 0x07u) << SPECTRUM_STATUS_PLATFORM_SHIFT))
/* GAME: CPU takes the free code above NETCHESS_PLAT_*: the status row then
   names the engine instead of the link. */
#define SPECTRUM_STATUS_PLATFORM_COMPUTER 7u
/* Application-only mark: the last paint failed to load its overlay, so the
   status row may still show older text. Every phase update clears it. */
#define SPECTRUM_STATUS_STALE 0x80u
#define SPECTRUM_STATUS_WITH_PHASE(status, phase) \
    ((uint8_t)(((status) & SPECTRUM_STATUS_PLATFORM_MASK) | \
               ((phase) & SPECTRUM_STATUS_PHASE_MASK)))
#define SPECTRUM_STATUS_PACK(phase, platform) \
    ((uint8_t)(((phase) & SPECTRUM_STATUS_PHASE_MASK) | \
               SPECTRUM_STATUS_PLATFORM_BITS(platform)))
#define SPECTRUM_STATUS_UNPACK_PHASE(value) \
    ((uint8_t)((value) & SPECTRUM_STATUS_PHASE_MASK))
#define SPECTRUM_STATUS_UNPACK_PLATFORM(value) \
    ((uint8_t)(((value) >> SPECTRUM_STATUS_PLATFORM_SHIFT) & 0x07u))

#endif
