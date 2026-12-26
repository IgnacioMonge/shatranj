/* Host reference for Shatranj. Only the real game moves survive a search. */
#include "common/chess/legal.h"
#include "common/chess/rules_compact.h"
#include "spectrum/board/board.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { MATE = 30000, MAX_PLY = 32, MAX_DEPTH = 8, QUIESCENCE_PLIES = 2, MOVE_SIZE = 6 };

static void require(int ok) {
    if (!ok) {
        fputs("Engine board invariant failed\n", stderr);
        exit(EXIT_FAILURE);
    }
}

static int load_fen(const char *fen) {
    netchesszx_position_t pos;
    spectrum_board_snapshot_t board;
    int kings[2] = {0, 0};

    if (netchesszx_fen_import(&pos, fen) != NETCHESSZX_OK) {
        return 0;
    }
    board.side = pos.side_to_move == NETCHESSZX_BLACK;
    board.castle = pos.castle_rights;
    board.ep = -1;
    for (int i = 0; i < 64; ++i) {
        int square = 21 + (7 - i / 8) * 10 + i % 8;
        int piece = pos.board[square];
        int black = (piece & NETCHESSZX_BLACK) != 0;
        int type = (piece & NETCHESSZX_TYPE_MASK) >> 3;
        board.cells[i] = (black ? ".pnbrqk" : ".PNBRQK")[type];
        kings[black] += type == NETCHESSZX_RULE_KING;
        if (type == NETCHESSZX_RULE_PAWN && (i < 8 || i >= 56)) {
            return 0;
        }
        if (square == pos.ep_square) {
            board.ep = (int8_t)i;
        }
    }
    if (kings[0] != 1 || kings[1] != 1) {
        return 0;
    }
    if (board.ep >= 0 && (board.ep / 8 != (board.side ? 5 : 2) ||
        board.cells[board.ep] != '.' ||
        board.cells[board.ep + (board.side ? -8 : 8)] != (board.side ? 'P' : 'p'))) {
        return 0;
    }
    /* The side that just moved cannot have left its king in check. */
    spectrum_board_test_set(board.cells, !board.side, board.castle, -1);
    int state = spectrum_board_check_state();
    return state != SPECTRUM_BOARD_CHECK && state != SPECTRUM_BOARD_CHECK_MATE &&
           spectrum_board_snapshot_restore(&board);
}

typedef struct {
    int pair;
    int promotion;
    int quiet;
} moves_t;

/* Visit captures and promotions first. No per-ply array of legal moves. */
static int next_move(moves_t *it, int side, int tactical_only, char *text) {
    for (;;) {
        if (it->pair == 64 * 64) {
            if (it->quiet || tactical_only) {
                return 0;
            }
            it->quiet = 1;
            it->pair = 0;
            continue;
        }
        int from = it->pair / 64;
        int to = it->pair % 64;
        int piece = spectrum_board_test_rule_cell(from);
        if (!piece || (piece < 0) != side) {
            it->pair = (from + 1) * 64;
            continue;
        }
        int pawn = abs(piece) == NETCHESSZX_RULE_PAWN;
        int promotion = pawn && (to < 8 || to >= 56);
        int capture = spectrum_board_test_rule_cell(to) || (pawn && from % 8 != to % 8);
        if (it->quiet != (!promotion && !capture) ||
            !spectrum_board_is_legal_move_coords(from, to)) {
            ++it->pair;
            continue;
        }
        netchesszx_action_t action = {(uint8_t)from, (uint8_t)to, 0};
        if (promotion) {
            action.promo = "qrbn"[it->promotion++];
        }
        if (!promotion || it->promotion == 4) {
            it->promotion = 0;
            ++it->pair;
        }
        require(netchesszx_action_encode(&action, text, MOVE_SIZE) == NETCHESSZX_OK);
        return 1;
    }
}

static unsigned long long perft(int side, int depth) {
    moves_t moves = {0};
    char move[MOVE_SIZE];
    unsigned long long count = 0;
    if (!depth) {
        return 1;
    }
    while (next_move(&moves, side, 0, move)) {
        spectrum_board_undo_t undo;
        require(spectrum_board_apply_trusted_move_with_undo(move, &undo));
        count += perft(!side, depth - 1);
        require(spectrum_board_undo_restore(&undo));
    }
    return count;
}

static int evaluate(int side) {
    static const int value[] = {0, 100, 320, 330, 500, 900, 0};
    int score = 0;
    for (int i = 0; i < 64; ++i) {
        int piece = spectrum_board_test_rule_cell(i);
        int type = abs(piece);
        int points = value[type];
        if (type == NETCHESSZX_RULE_PAWN) {
            points += 6 * (piece > 0 ? 6 - i / 8 : i / 8 - 1);
        } else if (type == NETCHESSZX_RULE_KNIGHT || type == NETCHESSZX_RULE_BISHOP) {
            points += 3 * (14 - abs(2 * (i % 8) - 7) - abs(2 * (i / 8) - 7));
        }
        score += piece > 0 ? points : -points;
    }
    return side ? -score : score;
}

typedef struct {
    int limit;
    int nodes;
    int stopped;
    char best[MOVE_SIZE];
} search_t;

static int search(search_t *s, int side, int depth, int ply, int alpha, int beta) {
    moves_t moves = {0};
    char move[MOVE_SIZE];
    if (s->nodes == s->limit || ply == MAX_PLY) {
        s->stopped = 1;
        return 0;
    }
    ++s->nodes;
    int state = spectrum_board_check_state();
    if (state == SPECTRUM_BOARD_CHECK_MATE) {
        return -MATE + ply;
    }
    if (state == SPECTRUM_BOARD_STALEMATE) {
        return 0;
    }

    /* At the horizon a checked king must still try every legal evasion. */
    int tactical_only = depth <= 0 && state != SPECTRUM_BOARD_CHECK;
    if (tactical_only) {
        int score = evaluate(side);
        /* Bound capture chains so the first iteration fits small node budgets. */
        if (depth <= -QUIESCENCE_PLIES || score >= beta) {
            return score;
        }
        if (score > alpha) {
            alpha = score;
        }
    }
    while (next_move(&moves, side, tactical_only, move)) {
        spectrum_board_undo_t undo;
        require(spectrum_board_apply_trusted_move_with_undo(move, &undo));
        int score = -search(s, !side, depth - 1, ply + 1, -beta, -alpha);
        require(spectrum_board_undo_restore(&undo));
        if (s->stopped) {
            return 0;
        }
        if (score > alpha) {
            alpha = score;
            if (!ply) {
                strcpy(s->best, move);
            }
            if (alpha >= beta) {
                break;
            }
        }
    }
    return alpha;
}

static void check_restored(const spectrum_board_snapshot_t *before) {
    spectrum_board_snapshot_t after;
    spectrum_board_snapshot_save(&after);
    require(!memcmp(before, &after, sizeof(after)));
}

static void choose(int limit, char *best) {
    spectrum_board_snapshot_t root;
    search_t s = {.limit = limit};
    int completed = 0;
    int score = 0;

    spectrum_board_snapshot_save(&root);
    for (int depth = 1; depth <= MAX_DEPTH; ++depth) {
        int result = search(&s, root.side, depth, 0, -MATE, MATE);
        check_restored(&root);
        if (s.stopped) {
            break;
        }
        completed = depth;
        score = result;
        strcpy(best, s.best);
        if (abs(score) >= MATE - MAX_PLY) {
            break;
        }
    }
    if (!completed) {
        moves_t moves = {0};
        require(next_move(&moves, root.side, 0, best));
    }
    require(spectrum_board_is_legal_move(best));
    printf("bestmove %s depth %d nodes %d", best, completed, s.nodes);
    if (completed) {
        printf(" score %d", score);
    }
    putchar('\n');
}

static void show_board(void) {
    spectrum_board_snapshot_t board;
    spectrum_board_snapshot_save(&board);
    for (int row = 0; row < 8; ++row) {
        printf("%d ", 8 - row);
        for (int file = 0; file < 8; ++file) {
            printf(" %c", board.cells[row * 8 + file]);
        }
        putchar('\n');
    }
    printf("   a b c d e f g h    %s to move\n", board.side ? "Black" : "White");
}

static void game(int play, int limit) {
    int human = play;
    for (;;) {
        int state = spectrum_board_check_state();
        if (play) {
            show_board();
        }
        if (state == SPECTRUM_BOARD_CHECK_MATE || state == SPECTRUM_BOARD_STALEMATE) {
            puts(state == SPECTRUM_BOARD_CHECK_MATE ? "checkmate" : "stalemate");
            return;
        }
        if (human) {
            char input[64];
            do {
                puts("Your move (e2e4, a7a8q, quit)");
                fflush(stdout);
                if (!fgets(input, sizeof(input), stdin)) {
                    return;
                }
                input[strcspn(input, "\r\n")] = '\0';
                if (!strcmp(input, "quit")) {
                    return;
                }
                if (spectrum_board_apply_move(input)) {
                    break;
                }
                puts("Illegal move");
            } while (1);
        } else {
            char best[MOVE_SIZE];
            choose(limit, best);
            if (!play) {
                return;
            }
            require(spectrum_board_apply_move(best));
        }
        human = !human;
    }
}

static int number(const char *arg, int min, int max) {
    char *end;
    long n = strtol(arg, &end, 10);
    if (!*arg || *end || n < min || n > max) {
        fputs("Invalid numeric argument\n", stderr);
        exit(EXIT_FAILURE);
    }
    return (int)n;
}

int main(int argc, char **argv) {
    int play = 0;
    int limit = 1500;
    int depth = -1;
    int i = 1;
    spectrum_board_reset();
    while (i < argc && argv[i][0] == '-') {
        const char *opt = argv[i++];
        if (!strcmp(opt, "--play") && depth == -1) {
            play = 1;
        } else if (!strcmp(opt, "--fen") && i < argc) {
            if (!load_fen(argv[i++])) {
                fputs("Invalid FEN\n", stderr);
                return EXIT_FAILURE;
            }
        } else if (!strcmp(opt, "--nodes") && i < argc) {
            limit = number(argv[i++], 1, 1000000);
        } else if (!strcmp(opt, "--perft") && !play && i < argc) {
            depth = number(argv[i++], 0, 4);
        } else {
            fputs("Usage: shatranj-engine [--fen FEN] [--nodes N] [--perft D | --play] [moves...]\n", stderr);
            return EXIT_FAILURE;
        }
    }
    for (; i < argc; ++i) {
        if (!spectrum_board_apply_move(argv[i])) {
            fprintf(stderr, "Illegal move %s\n", argv[i]);
            return EXIT_FAILURE;
        }
    }
    if (depth >= 0) {
        spectrum_board_snapshot_t root;
        spectrum_board_snapshot_save(&root);
        printf("%llu\n", perft(root.side, depth));
        check_restored(&root);
    } else {
        game(play, limit);
    }
    return EXIT_SUCCESS;
}
