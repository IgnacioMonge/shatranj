#ifndef NETCHESSZX_TURN_STATS_H
#define NETCHESSZX_TURN_STATS_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Packed little-endian record shared with the Spectrum timing accumulator.
   Each side has total(2), longest(2), longest-at(1), fastest(2), fastest-at(1).
   An AT of 0 means no move yet. 255 means move 255 or later. */
#define TURN_STATS_SIZE 28u
#define TURN_STATS_SIDE_SIZE 8u
#define TURN_STATS_LONGEST 2u
#define TURN_STATS_FASTEST 5u
#define TURN_STATS_BASE 16u
#define TURN_STATS_FLAGS 18u
#define TURN_STATS_UNDO 19u
#define TURN_STATS_AT_SATURATED 255u
#define TURN_STATS_PARTIAL 0x01u
#define TURN_STATS_TOTAL_LIMIT_WHITE 0x02u
#define TURN_STATS_UNDO_VALID 0x20u

void turn_stats_reset(uint8_t stats[TURN_STATS_SIZE], uint16_t base_ply,
                      uint8_t partial);
void turn_stats_record(uint8_t stats[TURN_STATS_SIZE], uint16_t ply,
                       uint32_t seconds);
/* Return 1 when the backup was applied, or 0 after resetting a partial sample. */
uint8_t turn_stats_takeback(uint8_t stats[TURN_STATS_SIZE], uint16_t ply_after);
uint16_t turn_stats_total(const uint8_t stats[TURN_STATS_SIZE], uint8_t side);
uint16_t turn_stats_longest(const uint8_t stats[TURN_STATS_SIZE], uint8_t side);
uint8_t turn_stats_at(const uint8_t stats[TURN_STATS_SIZE], uint8_t side);
uint16_t turn_stats_fastest(const uint8_t stats[TURN_STATS_SIZE], uint8_t side);
uint8_t turn_stats_fastest_at(const uint8_t stats[TURN_STATS_SIZE], uint8_t side);
uint16_t turn_stats_moves(const uint8_t stats[TURN_STATS_SIZE], uint16_t ply,
                          uint8_t side);
uint8_t turn_stats_white_share(const uint8_t stats[TURN_STATS_SIZE]);

#ifdef __cplusplus
}
#endif
#endif
