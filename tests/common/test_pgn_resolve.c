#include "common/chess/pgn_resolve.h"
#include "common/chess/legal.h"
#include "common/chess/rules_compact.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int8_t board[64];
    uint8_t side;
    uint8_t castle;
    int8_t ep;
} compact_state_t;

static unsigned checks;

static void check(int condition, const char *message)
{
    ++checks;
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

static void cells_from_state(const compact_state_t *state, char cells[64])
{
    static const char pieces[] = ".PNBRQK";
    uint8_t i;
    for (i = 0u; i < 64u; ++i) {
        int8_t piece = state->board[i];
        cells[i] = pieces[piece < 0 ? -piece : piece];
        if (piece < 0) {
            cells[i] = (char)(cells[i] + ('a' - 'A'));
        }
    }
}

static void set_fen(const char *fen)
{
    netchesszx_position_t position;
    compact_state_t state;
    uint8_t i;
    check(netchesszx_fen_import(&position, fen) == 0, "fixture FEN");
    for (i = 0u; i < 64u; ++i) {
        uint8_t piece = position.board[(9u - (i >> 3)) * 10u + 1u + (i & 7u)];
        int8_t value = (int8_t)((piece & NETCHESSZX_TYPE_MASK) >> 3);
        state.board[i] = piece & NETCHESSZX_BLACK ? (int8_t)-value : value;
    }
    state.side = position.side_to_move == NETCHESSZX_BLACK ? 1u : 0u;
    state.castle = position.castle_rights;
    state.ep = position.ep_square < 0 ? -1 : (int8_t)
        ((9u - position.ep_square / 10u) * 8u + position.ep_square % 10u - 1u);
    check(netchesszx_rules_restore(&state, sizeof(state)) == 0, "fixture compact state");
}

static uint8_t legal(void *context, const netchesszx_action_t *action)
{
    char move[6];
    (void)context;
    check(netchesszx_action_encode(action, move, sizeof(move)) == 0, "candidate coordinates");
    return (uint8_t)(netchesszx_rules_can_play(move) == 0);
}

static int resolve(const char *text, netchesszx_action_t *out)
{
    netchesszx_pgn_san_t san;
    compact_state_t before;
    compact_state_t after;
    char cells[64];
    int rc = netchesszx_pgn_parse_san(text, &san);
    if (rc < 0) {
        return rc;
    }
    check(netchesszx_rules_save(&before, sizeof(before)) == 0, "save before resolver");
    cells_from_state(&before, cells);
    rc = netchesszx_pgn_resolve_san(cells, before.side, &san, legal, 0, out);
    check(netchesszx_rules_save(&after, sizeof(after)) == 0, "save after resolver");
    check(memcmp(&before, &after, sizeof(before)) == 0, "resolution never mutates rules");
    return rc;
}

static void expect_move(const char *san_text, const char *coordinates)
{
    netchesszx_action_t action;
    netchesszx_pgn_san_t san;
    char move[6];
    int rc = resolve(san_text, &action);
    if (rc != 0) {
        fprintf(stderr, "SAN %s failed: %d\n", san_text, rc);
    }
    check(rc == 0, "unique legal SAN");
    check(netchesszx_action_encode(&action, move, sizeof(move)) == 0 &&
          strcmp(move, coordinates) == 0, "resolved action");
    check(netchesszx_rules_apply_action(&action) == 0, "apply resolved action");
    check(netchesszx_pgn_parse_san(san_text, &san) == 0 &&
          netchesszx_pgn_suffix_matches(&san, netchesszx_rules_check_state()) == 0,
          "check suffix agrees with engine");
}

static void specials(void)
{
    const char *promotions[] = {"a8=Q+", "a8=R+", "a8=B", "a8=N"};
    const char *moves[] = {"a7a8q", "a7a8r", "a7a8b", "a7a8n"};
    unsigned i;
    check(netchesszx_rules_reset() == 0, "reset opening");
    expect_move("e4", "e2e4");
    expect_move("e5", "e7e5");
    expect_move("Nf3", "g1f3");
    expect_move("Nc6", "b8c6");
    expect_move("Bc4", "f1c4");
    expect_move("Nf6", "g8f6");
    expect_move("O-O", "e1g1");
    set_fen("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1");
    expect_move("O-O-O", "e8c8");
    set_fen("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1");
    expect_move("exd6", "e5d6");
    for (i = 0u; i < 4u; ++i) {
        set_fen("7k/P7/8/8/8/8/8/7K w - - 0 1");
        expect_move(promotions[i], moves[i]);
    }
    set_fen("1r5k/P7/8/8/8/8/8/7K w - - 0 1");
    expect_move("axb8=N", "a7b8n");
    set_fen("4k3/8/8/8/8/8/6K1/R6R w - - 0 1");
    expect_move("Rae1+", "a1e1");
    set_fen("6k1/8/8/8/8/R7/6K1/R7 w - - 0 1");
    expect_move("R1a2", "a1a2");
    set_fen("6k1/8/8/8/8/Q7/8/Q1Q4K w - - 0 1");
    expect_move("Qa1c3", "a1c3");
    set_fen("k3r3/8/8/8/8/8/4N1N1/4K3 w - - 0 1");
    expect_move("Nf4", "g2f4");
    check(netchesszx_rules_reset() == 0, "reset mate");
    expect_move("f3", "f2f3");
    expect_move("e5", "e7e5");
    expect_move("g4", "g2g4");
    expect_move("Qh4#", "d8h4");
}

static void invalid_and_ambiguous(void)
{
    netchesszx_action_t action = {0xa5u, 0xa5u, (char)0xa5};
    netchesszx_action_t before = action;
    netchesszx_pgn_san_t san;
    char cells[64];
    uint8_t cursor = 0u;
    set_fen("4k3/8/8/8/8/8/6K1/R6R w - - 0 1");
    check(resolve("Re1+", &action) == NETCHESSZX_PGN_ERR_AMBIGUOUS,
          "two legal sources rejected");
    check(memcmp(&action, &before, sizeof(action)) == 0, "ambiguous output intact");
    check(netchesszx_rules_reset() == 0, "reset illegal");
    check(resolve("e5", &action) == NETCHESSZX_PGN_ERR_ILLEGAL, "illegal pawn move");
    check(resolve("Nxf3", &action) == NETCHESSZX_PGN_ERR_ILLEGAL, "false capture rejected");
    check(resolve("O-O", &action) == NETCHESSZX_PGN_ERR_ILLEGAL, "blocked castle rejected");
    check(memcmp(&action, &before, sizeof(action)) == 0, "illegal output intact");
    check(netchesszx_pgn_parse_san("e4+", &san) == 0, "suffix fixture");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_CHECK_NONE) ==
          NETCHESSZX_PGN_ERR_SUFFIX, "false check rejected");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_CHECK_MATE) ==
          NETCHESSZX_PGN_ERR_SUFFIX, "mate requires hash");
    check(netchesszx_pgn_suffix_matches(0, 0u) == NETCHESSZX_PGN_ERR_NULL, "null suffix");
    memset(cells, '.', sizeof(cells));
    check(netchesszx_pgn_next_candidate(cells, 2u, &san, &cursor, &action) < 0,
          "invalid side rejected");
    check(netchesszx_pgn_resolve_san(cells, 0u, &san, 0, 0, &action) ==
          NETCHESSZX_PGN_ERR_NULL, "null callback");
    check(netchesszx_pgn_next_candidate(0, 0u, &san, &cursor, &action) ==
          NETCHESSZX_PGN_ERR_NULL, "null board");
}

static void king_notation(void)
{
    const char *positions[] = {
        "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",
        "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1"
    };
    const char *disguised[][2] = {{"Kg1", "Kc1"}, {"Kg8", "Kc8"}};
    const char *ordinary[] = {"Kf1", "Kf8"};
    const char *normal_moves[] = {"e1f1", "e8f8"};
    const char *castles[][2] = {{"e1g1", "e1c1"}, {"e8g8", "e8c8"}};
    unsigned side, wing;
    for (side = 0u; side < 2u; ++side) {
        for (wing = 0u; wing < 2u; ++wing) {
            netchesszx_action_t action = {0xa5u, 0xa5u, (char)0xa5};
            netchesszx_action_t before = action;
            set_fen(positions[side]);
            check(resolve(disguised[side][wing], &action) == NETCHESSZX_PGN_ERR_ILLEGAL,
                  "castle requires castle notation");
            check(memcmp(&action, &before, sizeof(action)) == 0,
                  "disguised castle output intact");
            expect_move(wing ? "O-O-O" : "O-O", castles[side][wing]);
        }
        set_fen(positions[side]);
        expect_move(ordinary[side], normal_moves[side]);
    }
}

static void missing_suffix(void)
{
    netchesszx_pgn_san_t san;
    check(netchesszx_pgn_parse_san("e4", &san) == 0, "bare fixture");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_CHECK) ==
          NETCHESSZX_PGN_NONE, "missing check suffix accepted");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_CHECK_MATE) ==
          NETCHESSZX_PGN_NONE, "missing mate suffix accepted");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_STALEMATE) ==
          NETCHESSZX_PGN_NONE, "bare stalemate move accepted");
    check(netchesszx_pgn_suffix_matches(&san, 4u) ==
          NETCHESSZX_PGN_ERR_SUFFIX, "invalid state rejected without suffix");
    check(netchesszx_pgn_parse_san("e4#", &san) == 0, "mate fixture");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_CHECK) ==
          NETCHESSZX_PGN_ERR_SUFFIX, "mate mark on plain check rejected");
    check(netchesszx_pgn_suffix_matches(&san, NETCHESSZX_RULE_CHECK_NONE) ==
          NETCHESSZX_PGN_ERR_SUFFIX, "mate mark without check rejected");
}

int main(void)
{
    specials();
    invalid_and_ambiguous();
    king_notation();
    missing_suffix();
    printf("PGN resolution tests ok: %u checks\n", checks);
    return 0;
}
