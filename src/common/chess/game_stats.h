#ifndef NETCHESSZX_GAME_STATS_H
#define NETCHESSZX_GAME_STATS_H

#include "common/stats/turn_stats.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Spectrum and desktop use the same packed timing and capture bytes.
   Chess adds one pair of capture counters per piece type (P/N/B/R/Q). */
#define GAME_STATS_CAPTURED TURN_STATS_SIZE
#define GAME_STATS_CAPTURE_SIZE 5u
#define GAME_STATS_SIZE (TURN_STATS_SIZE + GAME_STATS_CAPTURE_SIZE)
#define GAME_STATS_SIDE_SIZE TURN_STATS_SIDE_SIZE
#define GAME_STATS_LONGEST TURN_STATS_LONGEST
#define GAME_STATS_FASTEST TURN_STATS_FASTEST
#define GAME_STATS_BASE TURN_STATS_BASE
#define GAME_STATS_FLAGS TURN_STATS_FLAGS
#define GAME_STATS_UNDO TURN_STATS_UNDO
#define GAME_STATS_AT_SATURATED TURN_STATS_AT_SATURATED
#define GAME_STATS_PARTIAL TURN_STATS_PARTIAL
#define GAME_STATS_TOTAL_LIMIT_WHITE TURN_STATS_TOTAL_LIMIT_WHITE
#define GAME_STATS_UNDO_VALID TURN_STATS_UNDO_VALID

typedef struct {
    uint8_t bytes[GAME_STATS_SIZE];
} game_stats_t;

void game_stats_reset(game_stats_t *stats, uint16_t base_ply, uint8_t partial);
/* Call exactly once per committed move, after the position/ply changes and
   before TURN resets. Rejected moves and duplicate protocol traffic never call. */
void game_stats_record(game_stats_t *stats, uint16_t ply,
                       uint32_t seconds, uint8_t captured_type);
/* The existing one-move undo supplies the same captured type as record. */
void game_stats_takeback(game_stats_t *stats, uint16_t ply_after,
                         uint8_t captured_type);
uint16_t game_stats_total(const game_stats_t *stats, uint8_t side);
uint16_t game_stats_longest(const game_stats_t *stats, uint8_t side);
uint8_t game_stats_at(const game_stats_t *stats, uint8_t side);
uint16_t game_stats_fastest(const game_stats_t *stats, uint8_t side);
uint8_t game_stats_fastest_at(const game_stats_t *stats, uint8_t side);
uint16_t game_stats_moves(const game_stats_t *stats, uint16_t ply, uint8_t side);
uint8_t game_stats_captured(const game_stats_t *stats, uint8_t side, uint8_t type);
uint8_t game_stats_capture_type(char piece);
/* Material taken by one side: pawn 1, knight/bishop 3, rook 5, queen 9. */
uint16_t game_stats_material(const game_stats_t *stats, uint8_t side);
int16_t game_stats_balance(const game_stats_t *stats);
/* White's share of both totals, rounded; black's is 100 minus it. Returns
   255 when no time was recorded. Mirrors the Spectrum page's scaling. */
uint8_t game_stats_white_share(const game_stats_t *stats);

#ifdef __cplusplus
}
#endif
#endif
