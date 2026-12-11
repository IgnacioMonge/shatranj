#include "common/chess/pgn_resolve.h"
#include "common/chess/rules_compact.h"

int netchesszx_pgn_next_candidate(const char cells[64], uint8_t side,
                                 const netchesszx_pgn_san_t *san,
                                 uint8_t *cursor, netchesszx_action_t *out)
{
    netchesszx_action_t action;
    char piece;
    uint8_t to;
    if (cells == 0 || san == 0 || cursor == 0 || out == 0) {
        return NETCHESSZX_PGN_ERR_NULL;
    }
    if (side > 1u || *cursor > 64u || san->castle > 2u ||
        (san->castle == 0u && san->to >= 64u)) {
        return NETCHESSZX_PGN_ERR_SYNTAX;
    }
    piece = side ? (char)(san->piece + ('a' - 'A')) : san->piece;
    to = san->castle ? (uint8_t)((side ? 0u : 56u) + (san->castle == 1u ? 6u : 2u))
                     : san->to;
    while (*cursor < 64u) {
        uint8_t from = (*cursor)++;
        uint8_t capture;
        if (cells[from] != piece ||
            (san->from_file != NETCHESSZX_PGN_ANY && (from & 7u) != san->from_file) ||
            (san->from_rank != NETCHESSZX_PGN_ANY && (7u - (from >> 3)) != san->from_rank)) {
            continue;
        }
        if (san->castle && from != (uint8_t)((side ? 0u : 56u) + 4u)) {
            continue;
        }
        if (!san->castle && san->piece == 'K' &&
            ((from & 7u) + 1u < (to & 7u) ||
             (to & 7u) + 1u < (from & 7u))) {
            continue;
        }
        capture = (uint8_t)(cells[to] != '.' ||
            (san->piece == 'P' && (from & 7u) != (to & 7u)));
        if (capture != san->capture) {
            continue;
        }
        action.from = from;
        action.to = to;
        action.promo = san->promotion;
        *out = action;
        return 1;
    }
    return 0;
}

int netchesszx_pgn_resolve_san(const char cells[64], uint8_t side,
                              const netchesszx_pgn_san_t *san,
                              netchesszx_pgn_legal_fn legal, void *context,
                              netchesszx_action_t *out)
{
    netchesszx_action_t candidate;
    netchesszx_action_t found;
    uint8_t cursor = 0u;
    uint8_t count = 0u;
    int rc;
    if (legal == 0 || out == 0) {
        return NETCHESSZX_PGN_ERR_NULL;
    }
    while ((rc = netchesszx_pgn_next_candidate(cells, side, san, &cursor, &candidate)) > 0) {
        if (legal(context, &candidate)) {
            if (count != 0u) {
                return NETCHESSZX_PGN_ERR_AMBIGUOUS;
            }
            found = candidate;
            count = 1u;
        }
    }
    if (rc < 0) {
        return rc;
    }
    if (count == 0u) {
        return NETCHESSZX_PGN_ERR_ILLEGAL;
    }
    *out = found;
    return NETCHESSZX_PGN_NONE;
}

int netchesszx_pgn_suffix_matches(const netchesszx_pgn_san_t *san,
                                 uint8_t check_state)
{
    uint8_t suffix = check_state == NETCHESSZX_RULE_CHECK_MATE ? 2u :
        (check_state == NETCHESSZX_RULE_CHECK ? 1u : 0u);
    if (san == 0) {
        return NETCHESSZX_PGN_ERR_NULL;
    }
    return check_state <= NETCHESSZX_RULE_STALEMATE &&
        (san->suffix == 0u || suffix == san->suffix)
        ? NETCHESSZX_PGN_NONE : NETCHESSZX_PGN_ERR_SUFFIX;
}
