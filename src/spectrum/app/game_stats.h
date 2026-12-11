#ifndef NETCHESSZX_SPECTRUM_GAME_STATS_H
#define NETCHESSZX_SPECTRUM_GAME_STATS_H

#include "common/stats/turn_stats.h"
#include "spectrum/lowram_map.h"

#if TURN_STATS_SIZE != NETCHESSZX_LOWRAM_TURN_STATS_SIZE
#error "turn statistics must fill the timing slot"
#endif

#ifdef NETCHESSZX_FIXED_LOW_RAM
extern __at(NETCHESSZX_LOWRAM_TURN_STATS_ADDR)
#else
extern
#endif
uint8_t spectrum_game_stats[TURN_STATS_SIZE];
/* After OVER there is no live takeback. Its timing backup can
   retain the result text pointer without another resident byte. */
#ifndef NETCHESSZX_HOST_SESSION_TEST
#define spectrum_game_stats_result \
    (*(const char **)(spectrum_game_stats + TURN_STATS_UNDO))
#endif

#endif
