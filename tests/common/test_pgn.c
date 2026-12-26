#include "common/chess/pgn.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned checks;

static void check(int condition, const char *message)
{
    ++checks;
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

static int read_game(const char *text, unsigned chunk,
                      netchesszx_pgn_parser_t *p,
                      netchesszx_pgn_san_t *moves, unsigned *count)
{
    size_t offset = 0u;
    int rc = 0;
    *count = 0u;
    netchesszx_pgn_init(p);
    while (text[offset] != '\0') {
        unsigned i;
        for (i = 0u; i < chunk && text[offset] != '\0'; ++i) {
            netchesszx_pgn_san_t move;
            memset(&move, 0xa5, sizeof(move));
            rc = netchesszx_pgn_feed(p, (uint8_t)text[offset++], &move);
            if (rc == NETCHESSZX_PGN_MOVE) {
                check(*count < 64u, "test move capacity");
                moves[(*count)++] = move;
            } else {
                netchesszx_pgn_san_t untouched;
                memset(&untouched, 0xa5, sizeof(untouched));
                check(memcmp(&move, &untouched, sizeof(move)) == 0,
                      "non-MOVE feed leaves descriptor intact");
            }
            if (rc < 0) {
                check(p->offset == offset, "error byte offset");
                check(netchesszx_pgn_feed(p, ' ', &move) == rc,
                      "feed error sticky");
                check(netchesszx_pgn_finish(p) == rc, "finish error sticky");
                return rc;
            }
        }
    }
    check(p->offset == strlen(text), "all bytes consumed");
    return netchesszx_pgn_finish(p);
}

static void expect_game(const char *text, int expected, unsigned move_count)
{
    netchesszx_pgn_parser_t p;
    netchesszx_pgn_san_t moves[64];
    unsigned count;
    int rc = read_game(text, 1u, &p, moves, &count);
    if (rc != expected) {
        fprintf(stderr, "Input: %s\nExpected %d, got %d\n", text, expected, rc);
    }
    check(rc == expected, "game status");
    if (count != move_count) {
        fprintf(stderr, "Input: %s\nExpected %u moves, got %u\n", text, move_count, count);
    }
    check(count == move_count, "tentative mainline move count");
    if (rc < 0) {
        check(netchesszx_pgn_finish(&p) == rc, "EOF error sticky");
    }
}

static netchesszx_pgn_san_t san(const char *text)
{
    netchesszx_pgn_san_t move;
    check(netchesszx_pgn_parse_san(text, &move) == 0, "valid SAN grammar");
    return move;
}

static void san_grammar(void)
{
    const char *invalid[] = {
        "", "e", "e9", "i4", "Pe4", "ne4", "ee4", "xe4", "e2e4",
        "exxe4", "Nxxe4", "N11e4", "Nabe4", "N1be4", "Kae4",
        "e4=Q", "e8=K", "Ne8=Q", "e8Q", "e8", "exd1", "O-O-O-O", "O-0", "0-0",
        "e4++", "e4+#", "e4!!!", "e4!?+", "!", "N e4", "e4\n",
        "abcdefghijklmnop"
    };
    netchesszx_pgn_san_t move;
    netchesszx_pgn_san_t before;
    unsigned i;

    move = san("e4");
    check(move.piece == 'P' && move.to == 36u && move.capture == 0u &&
          move.from_file == NETCHESSZX_PGN_ANY && move.from_rank == NETCHESSZX_PGN_ANY,
          "pawn descriptor");
    move = san("exd6");
    check(move.capture && move.from_file == 4u && move.to == 19u,
          "pawn capture including possible en passant");
    move = san("Nbd2");
    check(move.piece == 'N' && move.from_file == 1u && move.to == 51u,
          "file disambiguation");
    move = san("R1e2+");
    check(move.from_rank == 0u && move.suffix == 1u, "rank and check");
    move = san("Qh4xe1#?!");
    check(move.from_file == 7u && move.from_rank == 3u && move.capture &&
          move.suffix == 2u, "full disambiguation and annotations");
    move = san("O-O");
    check(move.castle == 1u && move.piece == 'K' && move.to == NETCHESSZX_PGN_ANY,
          "king side castle has side-dependent target");
    move = san("O-O-O+");
    check(move.castle == 2u && move.suffix == 1u, "queen side castle");
    move = san("axb8=N#");
    check(move.promotion == 'n' && move.to == 1u && move.suffix == 2u,
          "underpromotion capture");
    move = san("h1=R!");
    check(move.promotion == 'r' && move.to == 63u, "black promotion");
    (void)san("a8=B");
    (void)san("e8=Q");
    (void)san("Bh3");
    (void)san("Kxe2");
    (void)san("e5"); /* Grammar accepts this first move; legality is not checked. */
    memset(&before, 0xa5, sizeof(before));
    for (i = 0u; i < sizeof(invalid) / sizeof(invalid[0]); ++i) {
        move = before;
        check(netchesszx_pgn_parse_san(invalid[i], &move) < 0, "invalid SAN");
        check(memcmp(&before, &move, sizeof(move)) == 0, "invalid SAN atomic output");
    }
    check(netchesszx_pgn_parse_san(0, &move) == NETCHESSZX_PGN_ERR_NULL, "null SAN");
    check(netchesszx_pgn_parse_san("e4", 0) == NETCHESSZX_PGN_ERR_NULL, "null SAN output");
}

static void streaming(void)
{
    const char *text = "% exporter line\r\n[Event \"Quoted \\\"name\\\" and \\\\ path\"]\n"
        "[SetUp \"0\"][Variant \"Standard\"][Result \"1/2-1/2\"]\n"
        "1.e4{main}e5$0 2.Nf3!? (2. Bc4 $5 (2... d6) {not ) a branch} Nf6) "
        "Nc6 ; ignore 0-1 (\n3.Bb5 a6 $255 4.Ba4 Nf6 5.O-O Be7 "
        "6.Re1 b5 7.Bb3 d6 1/2-1/2 {end} ;EOF";
    netchesszx_pgn_parser_t baseline;
    netchesszx_pgn_san_t expected[64];
    unsigned expected_count;
    unsigned chunk;
    check(read_game(text, 1u, &baseline, expected, &expected_count) == NETCHESSZX_PGN_DONE,
          "representative game");
    check(expected_count == 14u && baseline.result == NETCHESSZX_PGN_DRAW,
          "RAV and comments do not emit moves or result");
    for (chunk = 2u; chunk <= strlen(text); ++chunk) {
        netchesszx_pgn_parser_t p;
        netchesszx_pgn_san_t moves[64];
        unsigned count;
        check(read_game(text, chunk, &p, moves, &count) == NETCHESSZX_PGN_DONE,
              "every chunk size");
        check(count == expected_count &&
              memcmp(moves, expected, count * sizeof(moves[0])) == 0 &&
              p.result == baseline.result, "chunk-independent events");
    }
    expect_game("*", NETCHESSZX_PGN_DONE, 0u);
    expect_game("1. e4 1-0", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1... e5 0-1\n", NETCHESSZX_PGN_DONE, 1u);
    expect_game("[Result \"*\"] *", NETCHESSZX_PGN_DONE, 0u);
    expect_game("[Variant \"Chess\"]1.e4 ! e5 ?? *", NETCHESSZX_PGN_DONE, 2u);
    expect_game("1.e4 (invalid SAN is deliberately ignored) *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1.e4\n%escaped ( line\ne5 *", NETCHESSZX_PGN_DONE, 2u);
    expect_game("1.e4*", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1.e4 $1*", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1.e4 $1e5*", NETCHESSZX_PGN_DONE, 2u);
    expect_game("[ Event \"x\" ] *", NETCHESSZX_PGN_DONE, 0u);
    expect_game("[Event\"x\"]*", NETCHESSZX_PGN_DONE, 0u);
    expect_game("[ \n Event\t\"x\"\n]*", NETCHESSZX_PGN_DONE, 0u);
    expect_game("1 e4 *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1 . e4 *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1..e4 *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("1 . . . . . . e4 1 ... e5*", NETCHESSZX_PGN_DONE, 2u);
    expect_game("1. 1. e4*", NETCHESSZX_PGN_DONE, 1u);
}

static void malformed(void)
{
    expect_game("", NETCHESSZX_PGN_ERR_RESULT, 0u);
    expect_game("1.e4", NETCHESSZX_PGN_ERR_RESULT, 0u);
    expect_game("1.e4 ", NETCHESSZX_PGN_ERR_RESULT, 1u);
    expect_game("1.e4 {", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("1.e4 (1.d4 *", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("1.e4 ) *", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("1.e4 } *", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("(1.e4) *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1.e4 $ *", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("$1 *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1.e4 $256 *", NETCHESSZX_PGN_ERR_LIMIT, 1u);
    expect_game("1.e4 $0000 *", NETCHESSZX_PGN_ERR_LIMIT, 1u);
    expect_game("1.e4 $1", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("0.e4 *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1e4 *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game(".e4 *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1.e4.e5*", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1. *", NETCHESSZX_PGN_ERR_RESULT, 0u);
    expect_game("1. (e4) *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1.e4 [Event \"late\"] *", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
    expect_game("1.e4[Event \"late\"] *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("* e4", NETCHESSZX_PGN_ERR_TRAILING, 0u);
    expect_game("* *", NETCHESSZX_PGN_ERR_TRAILING, 0u);
    expect_game("*[Event \"second\"] *", NETCHESSZX_PGN_ERR_MULTIPLE, 0u);
    expect_game("* (e4)", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Result \"1-0\"]0-1", NETCHESSZX_PGN_ERR_RESULT, 0u);
    expect_game("[Result \"no\"]*", NETCHESSZX_PGN_ERR_RESULT, 0u);
    expect_game("[Result \"1-0\"][Result \"0-1\"]*", NETCHESSZX_PGN_ERR_RESULT, 0u);
    expect_game("[FEN \"anything\"]*", NETCHESSZX_PGN_ERR_UNSUPPORTED, 0u);
    expect_game("[SetUp \"1\"]*", NETCHESSZX_PGN_ERR_UNSUPPORTED, 0u);
    expect_game("[Variant \"Chess960\"]*", NETCHESSZX_PGN_ERR_UNSUPPORTED, 0u);
    expect_game("[\"missing name\"]*", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Event \"bad\\n\"]*", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Event \"bad\nline\"]*", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Event \"unfinished", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Event \"unfinished\\", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Event \"x\"", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("[Event \"x\" extra]*", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("1.e4 !!! *", NETCHESSZX_PGN_ERR_SYNTAX, 1u);
}

static void boundaries(void)
{
    char text[512];
    netchesszx_pgn_parser_t p;
    netchesszx_pgn_san_t move;
    unsigned i;
    size_t n;
    check(sizeof(p) <= 192u && sizeof(move) == 8u, "fixed memory budgets");
    strcpy(text, "[Unknown \"");
    n = strlen(text);
    memset(text + n, 'x', NETCHESSZX_PGN_TAG_VALUE_MAX);
    strcpy(text + n + NETCHESSZX_PGN_TAG_VALUE_MAX, "\"] *");
    expect_game(text, NETCHESSZX_PGN_DONE, 0u);
    text[n + NETCHESSZX_PGN_TAG_VALUE_MAX] = 'x';
    strcpy(text + n + NETCHESSZX_PGN_TAG_VALUE_MAX + 1u, "\"] *");
    expect_game(text, NETCHESSZX_PGN_ERR_LIMIT, 0u);
    expect_game("[ABCDEFGHIJKLMNO \"\"]*", NETCHESSZX_PGN_DONE, 0u);
    expect_game("[ABCDEFGHIJKLMNOP \"\"]*", NETCHESSZX_PGN_DONE, 0u);
    expect_game("[SourceVersionDate \"2026.12.25\"] 1. e4 e5 *",
                NETCHESSZX_PGN_DONE, 2u);
    expect_game("[FENExtraLongTagName \"x\"][SetUpLongTagName \"1\"]"
                "[VariantLongTagName \"Chess960\"][ResultLongTagName \"bad\"]*",
                NETCHESSZX_PGN_DONE, 0u);
    expect_game("\xef\xbb\xbf[Event \"BOM\"] 1. e4 *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("\xef\xbb\xbf% escape after BOM\n1. e4 *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("\xef\xbb\xbf" "1. e4 *", NETCHESSZX_PGN_DONE, 1u);
    expect_game("\xef", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("\xef\xbb", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("\xef\x00", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("\xef\xbb\x20", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game(" \xef\xbb\xbf *", NETCHESSZX_PGN_ERR_SYNTAX, 0u);
    expect_game("abcdefghijklmnop *", NETCHESSZX_PGN_ERR_LIMIT, 0u);
    strcpy(text, "e4 ");
    n = strlen(text);
    for (i = 0u; i < NETCHESSZX_PGN_RAV_MAX; ++i) {
        text[n++] = '(';
    }
    for (i = 0u; i < NETCHESSZX_PGN_RAV_MAX; ++i) {
        text[n++] = ')';
    }
    strcpy(text + n, " *");
    expect_game(text, NETCHESSZX_PGN_DONE, 1u);
    text[3u + NETCHESSZX_PGN_RAV_MAX] = '(';
    expect_game(text, NETCHESSZX_PGN_ERR_LIMIT, 1u);
    netchesszx_pgn_init(&p);
    check(netchesszx_pgn_feed(&p, 0u, &move) == NETCHESSZX_PGN_ERR_SYNTAX,
          "embedded NUL rejected");
    netchesszx_pgn_init(&p);
    check(netchesszx_pgn_feed(&p, 1u, &move) == NETCHESSZX_PGN_ERR_SYNTAX,
          "control byte rejected");
    netchesszx_pgn_init(&p);
    check(netchesszx_pgn_feed(&p, '*', &move) == NETCHESSZX_PGN_RESULT,
          "star result is self-delimiting");
    check(netchesszx_pgn_finish(&p) == NETCHESSZX_PGN_DONE, "finish accepts result");
    check(netchesszx_pgn_finish(&p) == NETCHESSZX_PGN_DONE, "finish idempotent");
    check(netchesszx_pgn_feed(&p, ' ', &move) == NETCHESSZX_PGN_ERR_FINISHED,
          "feed after finish rejected");
    check(p.offset == 1u, "post-finish byte not consumed");
    check(netchesszx_pgn_feed(0, '*', &move) == NETCHESSZX_PGN_ERR_NULL, "null parser");
    check(netchesszx_pgn_feed(&p, '*', 0) == NETCHESSZX_PGN_ERR_NULL, "null feed output");
    check(netchesszx_pgn_finish(0) == NETCHESSZX_PGN_ERR_NULL, "null finish");
}

/* NOTE marks each main-line comment's first visible byte once; [%...]
   commands alone, variations and % escape lines report nothing. */
static void notes(void)
{
    static const char text[] =
        "[Event \"x\"]\n{ Intro } 1. e4 { [%clk 0:03:00] } e5 {[%eval 0.2]  Good}"
        " 2. Nf3 (2. Bc4 {side} ; side\n) ; line note\n Nc6 $1 {x}{second}\n"
        "%{escape}\n{[%clk 0:01:00]} *";
    static const char *const first[] = {"Intro", "Good", "line note", "x}", "second"};
    netchesszx_pgn_parser_t p;
    netchesszx_pgn_san_t move;
    unsigned found = 0u;
    size_t i;

    netchesszx_pgn_init(&p);
    for (i = 0u; text[i] != '\0'; ++i) {
        int rc = netchesszx_pgn_feed(&p, (uint8_t)text[i], &move);
        check(rc >= 0, "annotated game parses");
        if (rc == NETCHESSZX_PGN_NOTE) {
            check(found < sizeof(first) / sizeof(first[0]), "one note per comment");
            check(found < sizeof(first) / sizeof(first[0]) &&
                  p.offset - 1u == (size_t)(strstr(text, first[found]) - text),
                  "note at the comment's first visible byte");
            ++found;
        }
    }
    check(found == sizeof(first) / sizeof(first[0]), "every main-line note");
    check(netchesszx_pgn_finish(&p) == NETCHESSZX_PGN_DONE, "annotated game ends");
}

int main(void)
{
    san_grammar();
    streaming();
    malformed();
    boundaries();
    notes();
    printf("PGN tests ok: %u checks, parser %zu B, SAN descriptor %zu B\n",
           checks, sizeof(netchesszx_pgn_parser_t), sizeof(netchesszx_pgn_san_t));
    return 0;
}
