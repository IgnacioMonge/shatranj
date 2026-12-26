#include "common/savegame/savegame_wire.h"
#include "spectrum/restore/restore.h"

#include <stdio.h>
#include <string.h>

static int failures;

typedef struct {
    const char *name;
    uint8_t offset;
    uint8_t and_mask;
    uint8_t or_mask;
    int expected_error;
} negative_restore_vector_t;

static const negative_restore_vector_t negative_restore_vectors[] = {
    {"game hour 100", 37u, 0u, 100u, NETCHESSZX_SAVE_ERR_FIELD},
    {"game minute 60", 38u, 0u, 60u, NETCHESSZX_SAVE_ERR_FIELD},
    {"move second 60", 42u, 0u, 60u, NETCHESSZX_SAVE_ERR_FIELD},
    {"missing black king", 2u, 0x0fu, 0u, NETCHESSZX_SAVE_ERR_BOARD},
    {"missing white king", 30u, 0x0fu, 0u, NETCHESSZX_SAVE_ERR_BOARD},
    {"duplicate black king", 8u, 0x0fu, 0xd0u, NETCHESSZX_SAVE_ERR_BOARD},
    {"duplicate white king", 8u, 0x0fu, 0x60u, NETCHESSZX_SAVE_ERR_BOARD},
    {"white pawn on rank 8", 0u, 0x0fu, 0x10u, NETCHESSZX_SAVE_ERR_BOARD},
    {"black pawn on rank 1", 31u, 0xf0u, 0x08u, NETCHESSZX_SAVE_ERR_BOARD},
    {"33 pieces", 8u, 0x0fu, 0x20u, NETCHESSZX_SAVE_ERR_BOARD},
    {"idle king in check", 26u, 0x0fu, 0xc0u, NETCHESSZX_SAVE_ERR_BOARD}
};

typedef struct {
    const char *name;
    uint8_t squares[4];
    char pieces[5];
    uint8_t side;
    int common_rc;
    uint8_t spectrum_ok;
} attack_snapshot_t;

/* Index = square (row 0 = rank 8); pieces[k] sits on squares[k]. */
static const attack_snapshot_t attack_snapshots[] = {
    {"knight check", {4u, 21u, 60u}, "kNK", 0u, NETCHESSZX_SAVE_ERR_BOARD, 0u},
    {"white pawn check", {28u, 35u, 60u}, "kPK", 0u, NETCHESSZX_SAVE_ERR_BOARD, 0u},
    {"black pawn check", {4u, 27u, 36u}, "kpK", 1u, NETCHESSZX_SAVE_ERR_BOARD, 0u},
    {"far rook check", {7u, 4u, 60u}, "krK", 1u, NETCHESSZX_SAVE_ERR_BOARD, 0u},
    {"far bishop check", {7u, 24u, 60u}, "kbK", 1u, NETCHESSZX_SAVE_ERR_BOARD, 0u},
    {"blocked rook", {7u, 4u, 36u, 60u}, "krNK", 1u, NETCHESSZX_SAVE_OK, 1u},
    {"white pawn behind", {28u, 19u, 60u}, "kPK", 0u, NETCHESSZX_SAVE_OK, 1u},
    {"black pawn behind", {4u, 43u, 36u}, "kpK", 1u, NETCHESSZX_SAVE_OK, 1u}
};

static void expect_int(const char *name, int got, int want)
{
    if (got != want) {
        printf("FAIL %s: got %d want %d\n", name, got, want);
        ++failures;
    }
}

static void expect_true(const char *name, int got)
{
    if (!got) {
        printf("FAIL %s\n", name);
        ++failures;
    }
}

static uint8_t test_crc8(const uint8_t *data, uint8_t len)
{
    uint8_t crc = 0u;
    uint8_t i;
    uint8_t bit;

    for (i = 0u; i < len; ++i) {
        crc ^= data[i];
        for (bit = 0u; bit < 8u; ++bit) {
            crc = (crc & 0x80u) != 0u ?
                (uint8_t)((crc << 1) ^ 0x07u) : (uint8_t)(crc << 1);
        }
    }
    return crc;
}

static netchesszx_save_state_t sample_state(void)
{
    netchesszx_save_state_t state;
    static const char board[] =
        "rnbqkbnr"
        "pppp.ppp"
        "........"
        "....p..."
        "....P..."
        "........"
        "PPPP.PPP"
        "RNBQKBNR";

    memset(&state, 0, sizeof(state));
    memcpy(state.cells, board, 64u);
    state.ply = 3u;
    state.side = 1u;
    state.castle = 0x0fu;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    state.host_color = NETCHESSZX_SAVE_HOST_BLACK;
    state.flags = NETCHESSZX_SAVE_FLAG_ACTIVE | NETCHESSZX_SAVE_FLAG_CHECK;
    state.game_hour = 1u;
    state.game_minute = 2u;
    state.game_second = 3u;
    state.move_hour = 0u;
    state.move_minute = 4u;
    state.move_second = 5u;
    state.view_flags = NETCHESSZX_SAVE_VIEW_FLIPPED;
    return state;
}

static void test_rejects_bad_state(void)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    netchesszx_save_state_t state = sample_state();

    expect_int("short wire pack", netchesszx_save_wire_pack(wire, 4u, &state),
               NETCHESSZX_SAVE_ERR_BUFFER);

    state = sample_state();
    state.side = 0u;
    expect_int("bad ply side", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);

    state = sample_state();
    state.cells[0] = 'x';
    expect_int("bad piece", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_BOARD);

    state = sample_state();
    state.castle = 0x10u;
    expect_int("bad castle", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);

    state = sample_state();
    state.ep = 64u;
    expect_int("bad ep", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);

    state = sample_state();
    state.move_second = 60u;
    expect_int("bad timer", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);

    state = sample_state();
    state.view_flags = 0x02u;
    expect_int("bad view flags", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);
}

static void test_wire_roundtrip(void)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    uint8_t decoded_wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    netchesszx_save_state_t in = sample_state();
    netchesszx_save_state_t out;

    expect_int("wire pack", netchesszx_save_wire_pack(wire, sizeof(wire), &in),
               NETCHESSZX_SAVE_OK);
    expect_int("wire unpack", netchesszx_save_wire_unpack(&out, wire, sizeof(wire)),
               NETCHESSZX_SAVE_OK);
    expect_true("wire state", memcmp(&out, &in, sizeof(in)) == 0);

    expect_int("b64 encode",
               netchesszx_save_wire_b64_encode(b64, sizeof(b64), wire, sizeof(wire)),
               NETCHESSZX_SAVE_OK);
    expect_int("b64 decode",
               netchesszx_save_wire_b64_decode(decoded_wire, sizeof(decoded_wire),
                                               b64, sizeof(b64)),
               NETCHESSZX_SAVE_OK);
    expect_true("b64 wire", memcmp(decoded_wire, wire, sizeof(wire)) == 0);
    expect_true("chunk frame length",
                NETCHESSZX_SAVE_RESTORE_FRAME_MAX <= 47u &&
                (2u + 2u + 1u + NETCHESSZX_SAVE_WIRE_CHUNK_SIZE) ==
                    NETCHESSZX_SAVE_RESTORE_FRAME_MAX);
}

static void test_spectrum_golden_vector(void)
{
    static const char expected_b64[] =
        "uazam4iIiIgAAAAAAAAAAAAAAAAAAAAAEREREUI1YyR8_wAAAQEAAAAAOwGm";
    static const char initial_board[] =
        "rnbqkbnr"
        "pppppppp"
        "........"
        "........"
        "........"
        "........"
        "PPPPPPPP"
        "RNBQKBNR";
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    uint8_t decoded_wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    netchesszx_save_state_t source;
    netchesszx_save_state_t decoded;

    memset(&source, 0, sizeof(source));
    memcpy(source.cells, initial_board, sizeof(source.cells));
    source.side = NETCHESSZX_SAVE_SIDE_WHITE;
    source.castle = 0x0fu;
    source.ep = NETCHESSZX_SAVE_EP_NONE;
    source.host_color = NETCHESSZX_SAVE_HOST_WHITE;
    source.flags = NETCHESSZX_SAVE_FLAG_ACTIVE;
    source.game_hour = 1u;
    source.move_second = 59u;
    source.view_flags = NETCHESSZX_SAVE_VIEW_FLIPPED;

    expect_int("golden wire pack",
               netchesszx_save_wire_pack(wire, sizeof(wire), &source),
               NETCHESSZX_SAVE_OK);
    expect_int("golden b64 encode",
               netchesszx_save_wire_b64_encode(b64, sizeof(b64),
                                               wire, sizeof(wire)),
               NETCHESSZX_SAVE_OK);
    expect_true("Spectrum golden encode",
                sizeof(expected_b64) - 1u == sizeof(b64) &&
                memcmp(b64, expected_b64, sizeof(b64)) == 0);
    expect_int("golden b64 decode",
               netchesszx_save_wire_b64_decode(decoded_wire,
                                               sizeof(decoded_wire),
                                               expected_b64,
                                               sizeof(expected_b64) - 1u),
               NETCHESSZX_SAVE_OK);
    expect_int("golden wire unpack",
               netchesszx_save_wire_unpack(&decoded, decoded_wire,
                                           sizeof(decoded_wire)),
               NETCHESSZX_SAVE_OK);
    expect_true("Spectrum golden state",
                memcmp(&decoded, &source, sizeof(source)) == 0);
}

static void test_rejects_bad_wire(void)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    uint8_t decoded_wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    netchesszx_save_state_t state = sample_state();
    netchesszx_save_state_t out;

    expect_int("wire pack good", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_OK);

    wire[0] ^= 0x01u;
    expect_int("bad crc", netchesszx_save_wire_unpack(&out, wire, sizeof(wire)),
               NETCHESSZX_SAVE_ERR_CRC);

    expect_int("wire repack", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_OK);
    wire[0] = 0x70u;
    wire[44] = 0u;
    expect_true("force crc update",
                netchesszx_save_wire_pack(wire, sizeof(wire), &state) ==
                    NETCHESSZX_SAVE_OK);
    wire[0] = 0x70u;
    wire[44] = test_crc8(wire, 44u);
    expect_int("reserved nibble", netchesszx_save_wire_unpack(&out, wire, sizeof(wire)),
               NETCHESSZX_SAVE_ERR_BOARD);

    expect_int("wire repack 2", netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_OK);
    expect_int("b64 encode good",
               netchesszx_save_wire_b64_encode(b64, sizeof(b64), wire, sizeof(wire)),
               NETCHESSZX_SAVE_OK);
    b64[3] = '=';
    expect_int("bad b64",
               netchesszx_save_wire_b64_decode(decoded_wire, sizeof(decoded_wire),
                                               b64, sizeof(b64)),
               NETCHESSZX_SAVE_ERR_TOKEN);
}

static void test_ep_rank(void)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    netchesszx_save_state_t state = sample_state();

    state = sample_state();
    state.ep = 44u;
    expect_int("black ep rank5 ok",
               netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_OK);

    state = sample_state();
    state.ep = 20u;
    expect_int("black ep rank2 rejected",
               netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);

    state = sample_state();
    state.side = NETCHESSZX_SAVE_SIDE_WHITE;
    state.ply = 2u;
    state.ep = 20u;
    expect_int("white ep rank2 ok",
               netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_OK);

    state = sample_state();
    state.side = NETCHESSZX_SAVE_SIDE_WHITE;
    state.ply = 2u;
    state.ep = 44u;
    expect_int("white ep rank5 rejected",
               netchesszx_save_wire_pack(wire, sizeof(wire), &state),
               NETCHESSZX_SAVE_ERR_FIELD);
}

static void test_negative_restore_vectors(void)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    uint8_t decoded_wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    netchesszx_save_state_t source = sample_state();
    netchesszx_save_state_t decoded;
    spectrum_board_snapshot_t spectrum_snapshot;
    netchesszx_save_meta_t spectrum_meta;
    size_t i;
    int rc;

    for (i = 0u;
         i < sizeof(negative_restore_vectors) /
                 sizeof(negative_restore_vectors[0]);
         ++i) {
        const negative_restore_vector_t *vector = &negative_restore_vectors[i];

        expect_int("negative vector base pack",
                   netchesszx_save_wire_pack(wire, sizeof(wire), &source),
                   NETCHESSZX_SAVE_OK);
        wire[vector->offset] =
            (uint8_t)((wire[vector->offset] & vector->and_mask) |
                      vector->or_mask);
        wire[44] = test_crc8(wire, 44u);
        expect_int("negative vector b64 encode",
                   netchesszx_save_wire_b64_encode(b64, sizeof(b64),
                                                  wire, sizeof(wire)),
                   NETCHESSZX_SAVE_OK);
        expect_int("negative vector b64 decode",
                   netchesszx_save_wire_b64_decode(decoded_wire,
                                                  sizeof(decoded_wire),
                                                  b64, sizeof(b64)),
                   NETCHESSZX_SAVE_OK);
        rc = netchesszx_save_wire_unpack(&decoded, decoded_wire,
                                         sizeof(decoded_wire));
        if (rc != vector->expected_error) {
            printf("FAIL common rejects %s: got %d want %d\n",
                   vector->name, rc, vector->expected_error);
            ++failures;
        }
        if (spectrum_restore_decode(b64, &spectrum_snapshot, &spectrum_meta)) {
            printf("FAIL Spectrum rejects %s\n", vector->name);
            ++failures;
        }
    }
}

static void test_restore_frame_builder(void)
{
    const char wire[] =
        "012345678901234567890123456789"
        "abcdefghijklmnopqrstuvwxyzABCD";
    char frame[NETCHESSZX_SAVE_RESTORE_FRAME_MAX + 2u];
    uint8_t chunk;

    for (chunk = 0u; chunk < 2u; ++chunk) {
        memset(frame, '#', sizeof frame);
        NETCHESSZX_SAVE_BUILD_RESTORE_FRAME(frame, wire, chunk);
        if (memcmp(frame, chunk ? "RS01 " : "RS00 ", 5u) != 0 ||
            memcmp(frame + 5u, wire + chunk * 30u, 30u) != 0 ||
            frame[35] != '\0' || frame[36] != '#') {
            puts("FAIL fixed RESTORE frame bytes/bounds");
            ++failures;
        }
    }
}

static void expect_wire_roundtrip(const char *name,
                                  const netchesszx_save_state_t *state)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    netchesszx_save_state_t out;

    expect_int(name, netchesszx_save_wire_pack(wire, sizeof(wire), state),
               NETCHESSZX_SAVE_OK);
    expect_int(name, netchesszx_save_wire_unpack(&out, wire, sizeof(wire)),
               NETCHESSZX_SAVE_OK);
}

static void expect_spectrum_accepts(const char *name,
                                    const netchesszx_save_state_t *state)
{
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    spectrum_board_snapshot_t snap;
    netchesszx_save_meta_t meta;

    expect_true(name,
                netchesszx_save_wire_pack(wire, sizeof(wire), state) ==
                        NETCHESSZX_SAVE_OK &&
                    netchesszx_save_wire_b64_encode(b64, sizeof(b64), wire,
                                                    sizeof(wire)) ==
                        NETCHESSZX_SAVE_OK &&
                    spectrum_restore_decode(b64, &snap, &meta) == 1u);
}

static void test_attack_snapshots(void)
{
    size_t i;
    uint8_t k;
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char name[48];
    spectrum_board_snapshot_t snap;
    netchesszx_save_meta_t meta;
    netchesszx_save_state_t decoded;
    int rc;

    for (i = 0u; i < sizeof(attack_snapshots) / sizeof(attack_snapshots[0]);
         ++i) {
        const attack_snapshot_t *row = &attack_snapshots[i];

        memset(&snap, 0, sizeof(snap));
        memset(snap.cells, '.', sizeof(snap.cells));
        for (k = 0u; row->pieces[k] != '\0'; ++k) {
            snap.cells[row->squares[k]] = row->pieces[k];
        }
        snap.side = row->side;
        snap.castle = 0u;
        snap.ep = -1;
        memset(&meta, 0, sizeof(meta));
        meta.ply = row->side ? 3u : 2u;
        snprintf(name, sizeof(name), "build %s", row->name);
        expect_true(name, spectrum_restore_build_b64(&snap, &meta, b64) == 1u);

        rc = netchesszx_save_wire_b64_decode(wire, sizeof(wire), b64,
                                             sizeof(b64));
        if (rc == NETCHESSZX_SAVE_OK) {
            rc = netchesszx_save_wire_unpack(&decoded, wire, sizeof(wire));
        }
        snprintf(name, sizeof(name), "common %s", row->name);
        expect_int(name, rc, row->common_rc);

        snprintf(name, sizeof(name), "Spectrum %s", row->name);
        expect_int(name, spectrum_restore_decode(b64, &snap, &meta),
                   row->spectrum_ok);
    }
}

static void test_idle_king_in_check(void)
{
    netchesszx_save_state_t state = sample_state();   /* black to move */
    expect_spectrum_accepts("Spectrum accepts sample position", &state);
    state.cells[52] = 'q';                            /* attacks the idle white king on e1 */
    expect_int("idle king in check", netchesszx_save_state_validate(&state),
               NETCHESSZX_SAVE_ERR_BOARD);
    /* White to move; idle black has no moves but is not in check. */
    memset(state.cells, '.', 64u);
    state.cells[0] = 'k'; state.cells[10] = 'Q'; state.cells[17] = 'K';
    state.side = 0u; state.ply = 2u; state.castle = 0u;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    expect_int("idle side without moves accepted",
               netchesszx_save_state_validate(&state), NETCHESSZX_SAVE_OK);
    expect_wire_roundtrip("idle side without moves wire", &state);
    expect_spectrum_accepts("Spectrum accepts idle side without moves", &state);
    /* White to move and mated (fool's mate); the idle black king is safe. */
    memcpy(state.cells,
           "rnb.kbnr" "pppp.ppp" "........" "....p..."
           "......Pq" ".....P.." "PPPPP..P" "RNBQKBNR", 64u);
    state.side = 0u; state.ply = 4u; state.castle = 0x0fu;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    expect_int("mover in check accepted",
               netchesszx_save_state_validate(&state), NETCHESSZX_SAVE_OK);
    expect_wire_roundtrip("mover in check wire", &state);
    expect_spectrum_accepts("Spectrum accepts mover in check", &state);
    test_attack_snapshots();
}

int main(void)
{
    test_rejects_bad_state();
    test_wire_roundtrip();
    test_spectrum_golden_vector();
    test_rejects_bad_wire();
    test_ep_rank();
    test_negative_restore_vectors();
    test_restore_frame_builder();
    test_idle_king_in_check();

    if (failures != 0) {
        printf("%d failure(s)\n", failures);
        return 1;
    }
    printf("savegame wire tests ok\n");
    return 0;
}
