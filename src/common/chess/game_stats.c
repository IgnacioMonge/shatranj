#include "common/chess/game_stats.h"

#include <string.h>

static void clear_captures(game_stats_t *stats)
{
    memset(stats->bytes + GAME_STATS_CAPTURED, 0, GAME_STATS_CAPTURE_SIZE);
}

void game_stats_reset(game_stats_t *stats, uint16_t base_ply, uint8_t partial)
{
    turn_stats_reset(stats->bytes, base_ply, partial);
    clear_captures(stats);
}

uint16_t game_stats_total(const game_stats_t *stats, uint8_t side)
{
    return turn_stats_total(stats->bytes, side);
}

uint16_t game_stats_longest(const game_stats_t *stats, uint8_t side)
{
    return turn_stats_longest(stats->bytes, side);
}

uint8_t game_stats_at(const game_stats_t *stats, uint8_t side)
{
    return turn_stats_at(stats->bytes, side);
}

uint16_t game_stats_fastest(const game_stats_t *stats, uint8_t side)
{
    return turn_stats_fastest(stats->bytes, side);
}

uint8_t game_stats_fastest_at(const game_stats_t *stats, uint8_t side)
{
    return turn_stats_fastest_at(stats->bytes, side);
}

uint16_t game_stats_moves(const game_stats_t *stats, uint16_t ply, uint8_t side)
{
    return turn_stats_moves(stats->bytes, ply, side);
}

uint8_t game_stats_captured(const game_stats_t *stats, uint8_t side, uint8_t type)
{
    return (uint8_t)((stats->bytes[GAME_STATS_CAPTURED + type - 1u] >>
                     (side * 4u)) & 15u);
}

static void capture_change(game_stats_t *stats, uint8_t side, uint8_t type,
                            int8_t delta)
{
    uint8_t count;
    uint8_t *packed;
    uint8_t shift = (uint8_t)(side * 4u);

    if (type == 0u) {
        return;
    }
    count = game_stats_captured(stats, side, type);
    if ((delta > 0 && count == 15u) || (delta < 0 && count == 0u)) {
        stats->bytes[GAME_STATS_FLAGS] |= GAME_STATS_PARTIAL;
        return;
    }
    packed = stats->bytes + GAME_STATS_CAPTURED + type - 1u;
    *packed = (uint8_t)((*packed & (uint8_t)~(15u << shift)) |
                        ((uint8_t)(count + delta) << shift));
}

void game_stats_record(game_stats_t *stats, uint16_t ply,
                       uint32_t seconds, uint8_t captured_type)
{
    turn_stats_record(stats->bytes, ply, seconds);
    capture_change(stats, (uint8_t)((ply - 1u) & 1u), captured_type, 1);
}

void game_stats_takeback(game_stats_t *stats, uint16_t ply_after,
                         uint8_t captured_type)
{
    if (turn_stats_takeback(stats->bytes, ply_after)) {
        capture_change(stats, (uint8_t)(ply_after & 1u), captured_type, -1);
    } else {
        clear_captures(stats);
    }
}

uint8_t game_stats_capture_type(char piece)
{
    switch (piece) {
    case 'P': case 'p': return 1u;
    case 'N': case 'n': return 2u;
    case 'B': case 'b': return 3u;
    case 'R': case 'r': return 4u;
    case 'Q': case 'q': return 5u;
    default: return 0u;
    }
}

uint16_t game_stats_material(const game_stats_t *stats, uint8_t side)
{
    static const uint8_t value[GAME_STATS_CAPTURE_SIZE] = {1u, 3u, 3u, 5u, 9u};
    uint16_t material = 0u;
    uint8_t type;

    for (type = 1u; type <= GAME_STATS_CAPTURE_SIZE; ++type) {
        material = (uint16_t)(material + value[type - 1u] *
                              game_stats_captured(stats, side, type));
    }
    return material;
}

int16_t game_stats_balance(const game_stats_t *stats)
{
    return (int16_t)((int16_t)game_stats_material(stats, 0u) -
                     (int16_t)game_stats_material(stats, 1u));
}

uint8_t game_stats_white_share(const game_stats_t *stats)
{
    return turn_stats_white_share(stats->bytes);
}
