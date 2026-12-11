#include "common/stats/turn_stats.h"

#include <string.h>

static uint16_t read16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static void write16(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
}

void turn_stats_reset(uint8_t stats[TURN_STATS_SIZE], uint16_t base_ply,
                      uint8_t partial)
{
    memset(stats, 0, TURN_STATS_SIZE);
    write16(stats + TURN_STATS_BASE, base_ply);
    stats[TURN_STATS_FLAGS] = partial ? TURN_STATS_PARTIAL : 0u;
}

uint16_t turn_stats_total(const uint8_t stats[TURN_STATS_SIZE], uint8_t side)
{
    return read16(stats + side * TURN_STATS_SIDE_SIZE);
}

uint16_t turn_stats_longest(const uint8_t stats[TURN_STATS_SIZE], uint8_t side)
{
    return read16(stats + side * TURN_STATS_SIDE_SIZE + TURN_STATS_LONGEST);
}

uint8_t turn_stats_at(const uint8_t stats[TURN_STATS_SIZE], uint8_t side)
{
    return stats[side * TURN_STATS_SIDE_SIZE + TURN_STATS_LONGEST + 2u];
}

uint16_t turn_stats_fastest(const uint8_t stats[TURN_STATS_SIZE], uint8_t side)
{
    return read16(stats + side * TURN_STATS_SIDE_SIZE + TURN_STATS_FASTEST);
}

uint8_t turn_stats_fastest_at(const uint8_t stats[TURN_STATS_SIZE], uint8_t side)
{
    return stats[side * TURN_STATS_SIDE_SIZE + TURN_STATS_FASTEST + 2u];
}

uint16_t turn_stats_moves(const uint8_t stats[TURN_STATS_SIZE], uint16_t ply,
                          uint8_t side)
{
    uint16_t base = read16(stats + TURN_STATS_BASE);
    uint32_t round = side == 0u ? 1u : 0u;

    if (ply < base) {
        return 0u;
    }
    return (uint16_t)(((uint32_t)ply + round) / 2u -
                      ((uint32_t)base + round) / 2u);
}

/* Extreme (value, AT) pair: an AT of 0 marks the side's first move, which
   always replaces; ties keep the first occurrence. */
static void update_extreme(uint8_t *extreme, uint16_t sample, uint16_t ply,
                           uint8_t fastest)
{
    uint16_t current = read16(extreme);
    uint16_t at = (uint16_t)(((uint32_t)ply + 1u) / 2u);

    if (extreme[2] == 0u ||
        (fastest ? sample < current : sample > current)) {
        write16(extreme, sample);
        extreme[2] = at > TURN_STATS_AT_SATURATED ?
            (uint8_t)TURN_STATS_AT_SATURATED : (uint8_t)at;
    }
}

void turn_stats_record(uint8_t stats[TURN_STATS_SIZE], uint16_t ply,
                       uint32_t seconds)
{
    uint8_t side = (uint8_t)((ply - 1u) & 1u);
    uint8_t *entry = stats + side * TURN_STATS_SIDE_SIZE;
    uint8_t *flags = stats + TURN_STATS_FLAGS;
    uint16_t total = read16(entry);
    uint16_t sample = seconds > 65535u ? 65535u : (uint16_t)seconds;

    memcpy(stats + TURN_STATS_UNDO, entry, TURN_STATS_SIDE_SIZE);
    stats[TURN_STATS_UNDO + TURN_STATS_SIDE_SIZE] = *flags;
    *flags |= TURN_STATS_UNDO_VALID;
    if (seconds > (uint32_t)(65535u - total)) {
        write16(entry, 65535u);
        *flags |= (uint8_t)(TURN_STATS_TOTAL_LIMIT_WHITE << side);
    } else {
        write16(entry, (uint16_t)(total + seconds));
    }
    update_extreme(entry + TURN_STATS_LONGEST, sample, ply, 0u);
    update_extreme(entry + TURN_STATS_FASTEST, sample, ply, 1u);
}

uint8_t turn_stats_takeback(uint8_t stats[TURN_STATS_SIZE], uint16_t ply_after)
{
    uint8_t side = (uint8_t)(ply_after & 1u);

    if ((stats[TURN_STATS_FLAGS] & TURN_STATS_UNDO_VALID) == 0u) {
        turn_stats_reset(stats, ply_after, 1u);
        return 0u;
    }
    memcpy(stats + side * TURN_STATS_SIDE_SIZE,
           stats + TURN_STATS_UNDO, TURN_STATS_SIDE_SIZE);
    stats[TURN_STATS_FLAGS] = (uint8_t)(
        stats[TURN_STATS_UNDO + TURN_STATS_SIDE_SIZE] &
        (uint8_t)~TURN_STATS_UNDO_VALID);
    return 1u;
}

uint8_t turn_stats_white_share(const uint8_t stats[TURN_STATS_SIZE])
{
    uint32_t sum = (uint32_t)turn_stats_total(stats, 0u) +
                   turn_stats_total(stats, 1u);
    uint16_t white = turn_stats_total(stats, 0u);

    if (sum == 0u) {
        return 255u;
    }
    /* Keep white * 100 + sum / 2 inside 16 bits, exactly as the Z80 page. */
    while (sum >= 640u) {
        sum >>= 1;
        white >>= 1;
    }
    return (uint8_t)(((uint16_t)(white * 100u) + (uint16_t)(sum / 2u)) /
                     (uint16_t)sum);
}
