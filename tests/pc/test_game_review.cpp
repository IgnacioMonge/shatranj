#include "check.h"
#include "pc/client/game_review.h"
#include "pc/client/chess_helpers.h"
#include "pc/client/save_game_store.h"
#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>
#include <algorithm>
#include <cstdio>
#include <cstring>
extern "C" {
#include "common/chess/legal.h"
#include "common/savegame/journal.h"
}

static bool write(const QString &path, const QByteArray &bytes)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size();
}
static QByteArray read(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
}
static void put(QByteArray &bytes, int at, uint16_t value)
{
    bytes[at] = static_cast<char>(value);
    bytes[at + 1] = static_cast<char>(value >> 8);
}
static netchesszx_save_state_t snapshot(int ply)
{
    CompactRulesState compact = {};
    netchesszx_rules_save(&compact, sizeof(compact));
    netchesszx_save_state_t save = {};
    ChessHelpers::asciiBoardFromCompact(compact.board, save.cells);
    save.ply = ply;
    save.side = compact.side;
    save.castle = compact.castle;
    save.ep = compact.ep < 0 ? NETCHESSZX_SAVE_EP_NONE : compact.ep;
    return save;
}
// STJ1, or STJ2 when info is given.
static QByteArray native(const QVector<uint16_t> &records, const netchesszx_save_state_t &save,
                         bool complete = true, const netchesszx_stj_info_t *info = nullptr)
{
    const int size = info ? NETCHESSZX_STJ2_HEADER_SIZE : NETCHESSZX_STJ1_HEADER_SIZE;
    QByteArray bytes(size + 2 * records.size(), '\0');
    std::memcpy(bytes.data(), info ? "STJ2" : "STJ1", 4);
    bytes[4] = info ? 2 : 1;
    bytes[5] = complete ? 1 : 0;
    put(bytes, 6, size);
    put(bytes, 8, records.size());
    for (int i = 0; i < records.size(); ++i) put(bytes, size + 2 * i, records[i]);
    auto *data = reinterpret_cast<uint8_t *>(bytes.data());
    if (info) check(netchesszx_stj_info_pack(data + NETCHESSZX_STJ_INFO_OFFSET, info) == 0, "fixture info");
    put(bytes, 10, netchesszx_crc16_ccitt(0xffff, data + size, 2 * records.size()));
    uint8_t wire[45];
    char b64[61];
    check(netchesszx_save_wire_pack(wire, sizeof(wire), &save) == 0, "fixture pack");
    check(netchesszx_save_wire_b64_encode(b64, sizeof(b64), wire, sizeof(wire)) == 0, "fixture base64");
    std::memcpy(bytes.data() + 16, b64, 60);
    put(bytes, 14, netchesszx_crc16_ccitt(0xffff, data, size));
    return bytes;
}
// A note on the current ply: start word, then two characters a word.
static QVector<uint16_t> note(const char *text)
{
    const int len = static_cast<int>(std::strlen(text));
    QVector<uint16_t> words{NETCHESSZX_JOURNAL_NOTE_START(len)};
    for (int i = 0; i < len; i += 2)
        words.append(NETCHESSZX_JOURNAL_NOTE_TEXT(text[i], i + 1 < len ? text[i + 1] : ' '));
    return words;
}
static uint16_t record(const char *move)
{
    netchesszx_action_t action;
    check(netchesszx_action_decode(move, &action) == 0, "fixture move");
    const char *promos = "qrbn";
    const char *promotion = action.promo ? std::strchr(promos, action.promo) : nullptr;
    return NETCHESSZX_JOURNAL_PACK_MOVE(action.from, action.to, promotion ? promotion - promos + 1 : 0);
}

static QByteArray knightCycles(int cycles, bool comments)
{
    QByteArray bytes("[Event \"Deterministic knight cycles\"]\n[Result \"*\"]\n");
    for (int i = 0; i < cycles; ++i) {
        bytes += QByteArray::number(2 * i + 1) + ".Nf3 Nf6 " +
                 QByteArray::number(2 * i + 2) + ".Ng1 Ng8 ";
        if (comments) bytes += '{' + QByteArray(2000, 'x') + "} ";
    }
    if (comments)
        bytes += '{' + QByteArray(static_cast<int>(GameReview::kMaxFileBytes) - bytes.size() - 4, 'x') + "} ";
    return bytes + '*';
}

static void benchmarkPgn(const QTemporaryDir &dir)
{
    if (qgetenv("SHATRANJ_QT_BENCH") != "1") return;
#ifndef NDEBUG
    check(false, "SHATRANJ_QT_BENCH requires a Release build");
    return;
#endif
    struct Fixture {
        const char *name;
        QByteArray bytes;
        int plies;
        const char *result;
        const char *lastMove;
        const char *finalBoard;
    };
    static const char initial[] = "rnbqkbnr" "pppppppp" "........" "........"
                                  "........" "........" "PPPPPPPP" "RNBQKBNR";
    const Fixture fixtures[] = {
        {"opera-1858", "[Event \"Paris Opera 1858\"]\n[White \"Morphy\"]\n[Result \"1-0\"]\n"
            "1.e4 e5 2.Nf3 d6 3.d4 Bg4 4.dxe5 Bxf3 5.Qxf3 dxe5 6.Bc4 Nf6 "
            "7.Qb3 Qe7 8.Nc3 c6 9.Bg5 b5 10.Nxb5 cxb5 11.Bxb5+ Nbd7 "
            "12.O-O-O Rd8 13.Rxd7 Rxd7 14.Rd1 Qe6 15.Bxd7+ Nxd7 "
            "16.Qb8+ Nxb8 17.Rd8# 1-0", 33, "1-0", "Rd8#",
            ".n.Rkb.r" "p....ppp" "....q..." "....p.B."
            "....P..." "........" "PPP..PPP" "..K....."},
        {"knights-256", knightCycles(64, false), 256, "*", "Ng8", initial},
        {"knights-2048", knightCycles(512, false), 2048, "*", "Ng8", initial},
        {"knights-32000", knightCycles(8000, false), 32000, "*", "Ng8", initial},
        {"comments-1MiB", knightCycles(512, true), 2048, "*", "Ng8", initial},
    };
    CompactRulesState before = {};
    check(netchesszx_rules_save(&before, sizeof(before)) == NETCHESSZX_OK, "benchmark preserves board fixture");
    for (const Fixture &fixture : fixtures) {
        const QString path = dir.filePath(QString::fromLatin1(fixture.name) + QStringLiteral(".pgn"));
        if (!write(path, fixture.bytes)) { check(false, "write benchmark PGN"); continue; }
        QVector<qint64> samples;
        // Warm the OS file cache once; time the complete synchronous loader only.
        for (int sample = -1; sample < 5; ++sample) {
            GameReview::Game game;
            QString error;
            QElapsedTimer timer;
            timer.start();
            const bool ok = GameReview::load(path, &game, &error);
            const qint64 elapsed = timer.nsecsElapsed();
            if (!ok) std::fprintf(stderr, "BENCH FAIL %s: %s\n", fixture.name, qPrintable(error));
            check(ok, "benchmark PGN load");
            if (!ok) break;
            check(game.positions.size() == fixture.plies + 1 &&
                  game.result == QString::fromLatin1(fixture.result) && game.historyAvailable &&
                  !game.hasInfo && game.source == QFileInfo(path).fileName(), "benchmark game metadata");
            check(std::memcmp(game.positions.first().cells, initial, 64) == 0 &&
                  std::memcmp(game.positions.last().cells, fixture.finalBoard, 64) == 0 &&
                  game.positions.last().move == QString::fromLatin1(fixture.lastMove), "benchmark final position");
            for (int ply = 0; ply < game.positions.size(); ++ply) {
                const GameReview::Position &position = game.positions[ply];
                check(position.ply == ply && position.whiteToMove == (ply % 2 == 0) &&
                      position.note.isEmpty(), "benchmark position metadata");
            }
            CompactRulesState after = {};
            netchesszx_rules_save(&after, sizeof(after));
            check(std::memcmp(&before, &after, sizeof(before)) == 0, "benchmark singleton unchanged");
            if (sample >= 0) samples.append(elapsed);
        }
        check(read(path) == fixture.bytes, "benchmark source unchanged");
        if (samples.size() != 5) continue;
        QByteArray values;
        for (qint64 ns : samples) {
            if (!values.isEmpty()) values += ',';
            values += QByteArray::number(ns / 1000000.0, 'f', 3);
        }
        std::sort(samples.begin(), samples.end());
        std::fprintf(stdout, "SHATRANJ_QT_BENCH case=%s bytes=%lld plies=%d median_ms=%.3f samples_ms=%s\n",
                     fixture.name, static_cast<long long>(fixture.bytes.size()), fixture.plies,
                     samples[samples.size() / 2] / 1000000.0, values.constData());
        std::fflush(stdout);
    }
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir dir;
    check(dir.isValid(), "temporary directory");
    const QString pgn = dir.filePath(QStringLiteral("game.pgn"));
    const QString stj = dir.filePath(QStringLiteral("native.stj"));
    const QString recovery = dir.filePath(QStringLiteral("SHATRCV0.RCV"));
    check(write(recovery, "untouched recovery"), "recovery sentinel");
    netchesszx_rules_reset();
    netchesszx_rules_play("d2d4");
    CompactRulesState before;
    netchesszx_rules_save(&before, sizeof(before));
    GameReview::Game game;
    QString error;
    const auto loadPgn = [&](const QByteArray &text) {
        check(write(pgn, text), "write PGN fixture");
        bool ok = GameReview::load(pgn, &game, &error);
        CompactRulesState after;
        netchesszx_rules_save(&after, sizeof(after));
        check(std::memcmp(&before, &after, sizeof(before)) == 0, "PGN preserves singleton on success/failure");
        check(read(pgn) == text && read(recovery) == "untouched recovery", "PGN/source and RCV immutable");
        return ok;
    };
    check(loadPgn("[Event \"Study\"]\n1.e4 {comment} e5 (1...c5 (2.Nf3)) 2.Nf3 $1 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 *"), "PGN comments/NAG/RAV/castle");
    check(game.positions.size() == 11 && game.positions.last().cells[7][6] == 'K', "PGN snapshots and castling board");
    check(loadPgn("1.e4 a6 2.e5 d5 3.exd6 *") && game.positions.last().cells[3][3] == '.', "PGN en passant");
    check(loadPgn("1.a4 h5 2.a5 h4 3.a6 h3 4.axb7 hxg2 5.bxa8=N gxh1=R *") &&
          game.positions.last().cells[0][0] == 'N' && game.positions.last().cells[7][7] == 'r', "PGN underpromotion");
    check(loadPgn("1.f3 e5 2.g4 Qh4# 0-1") && game.result == QStringLiteral("0-1"), "PGN mate suffix/result at EOF");
    check(!loadPgn("1.e4+ *") && error.contains(QStringLiteral("ply 1")) && error.contains(QStringLiteral("byte")), "PGN invalid suffix with context");
    check(!loadPgn("1.e4# *"), "PGN mate suffix on a move without check rejected");
    check(!loadPgn("1.f3 e5 2.g4 Qh4+ 0-1"), "PGN check suffix on mate rejected");
    check(loadPgn("1.f3 e5 2.g4 Qh4 *") && game.positions.size() == 5, "PGN missing mate suffix accepted");
    check(loadPgn("1.e4 e5 2.Bc4 Nc6 3.Bxf7+ Kxf7 *") && game.positions.size() == 7 &&
          game.positions.last().cells[1][5] == 'k', "PGN real check suffix and legal reply accepted");
    check(loadPgn("1.e4 e5 2.Bc4 Nc6 3.Bxf7 Kxf7 *") && game.positions.size() == 7 &&
          game.positions.last().cells[1][5] == 'k', "PGN missing check suffix and legal reply accepted");
    check(!loadPgn("1.e4 e5 2.Bc4 Nc6 3.Bxf7# *") &&
          error.contains(QStringLiteral("ply 5")) && error.contains(QStringLiteral("Bxf7#")) &&
          game.positions.size() == 7 && game.positions.last().cells[1][5] == 'k',
          "PGN false mate suffix rejected without publishing partial game");
    check(!loadPgn("1.e4 e5 2.Bc4 Nc6 3.Bxf7 a6 *"), "PGN omitted check still requires a legal reply");
    check(!loadPgn("1.Nf3 Nf6 2.d3 d6 3.Nd2 *"), "PGN ambiguous SAN");
    check(loadPgn("1.Nf3 Nf6 2.d3 d6 3.Nbd2 *"), "PGN disambiguated SAN");
    const int preserved = game.positions.size();
    check(!loadPgn("1.e4 * (unfinished") && game.positions.size() == preserved, "PGN validates complete syntax before publishing");
    check(!loadPgn("[SetUp \"1\"]\n[FEN \"x\"]\n*"), "PGN FEN unsupported");
    check(!loadPgn("1.e4 * 1.d4 *"), "PGN multiple games rejected");
    check(!loadPgn("1.e5 *"), "PGN illegal move");
    check(!loadPgn("1.e4"), "PGN requires result");
    // Errors outside a move name the plies read, not a stale token.
    check(!loadPgn("1. e4 ") && error.contains(QStringLiteral("ply 1")) &&
              !error.contains(QStringLiteral("token")), "PGN missing result: plies read, no token");
    check(!loadPgn("[Event \"Torneo\"] $1 *") && !error.contains(QStringLiteral("Torneo")),
          "PGN early NAG: no stale tag value");
    check(loadPgn("[SourceVersionDate \"2026.12.25\"]\n1.e4 e5 *") &&
          game.positions.size() == 3, "PGN tag name longer than 15 chars accepted");
    check(loadPgn("\xef\xbb\xbf[Event \"BOM\"]\n1.e4 *") &&
          game.positions.size() == 2, "PGN UTF-8 BOM accepted");
    check(!loadPgn("\xef\xbb" "1.e4 *"), "PGN truncated UTF-8 BOM rejected");

    netchesszx_rules_reset();
    netchesszx_rules_play("e2e4");
    netchesszx_rules_play("e7e6");
    const auto save = snapshot(2);
    QByteArray valid = native({record("e2e4"), record("e7e5"), NETCHESSZX_JOURNAL_UNDO_ONE, record("e7e6")}, save);
    netchesszx_rules_restore(&before, sizeof(before));
    const auto loadStj = [&](const QByteArray &bytes) {
        check(write(stj, bytes), "write STJ fixture");
        bool ok = GameReview::load(stj, &game, &error);
        CompactRulesState after;
        netchesszx_rules_save(&after, sizeof(after));
        check(std::memcmp(&before, &after, sizeof(before)) == 0, "STJ preserves singleton on success/failure");
        check(read(stj) == bytes && read(recovery) == "untouched recovery", "STJ/source and RCV immutable");
        return ok;
    };
    check(loadStj(valid) && game.positions.size() == 3 && game.positions.last().move == QStringLiteral("e7e6"), "STJ effective UNDO line");
    check(!loadStj(valid + 'x'), "STJ exact EOF");
    QByteArray corrupt = valid;
    corrupt[78] = static_cast<char>(corrupt[78] ^ 1);
    check(!loadStj(corrupt), "STJ body CRC");
    corrupt = valid;
    corrupt[20] = static_cast<char>(corrupt[20] ^ 1);
    check(!loadStj(corrupt), "STJ header CRC");
    check(!loadStj(native({NETCHESSZX_JOURNAL_UNDO_ONE}, save)), "STJ undo underflow");
    check(!loadStj(native({record("e2e5"), NETCHESSZX_JOURNAL_UNDO_ONE, record("e2e4"), record("e7e6")}, save)), "STJ rejects illegal discarded branch");
    auto mismatch = save;
    mismatch.castle = 0;
    check(!loadStj(native({record("e2e4"), record("e7e6")}, mismatch)), "STJ terminal snapshot agreement");
    check(loadStj(native({}, save, false)) && !game.historyAvailable && game.positions.size() == 1, "partial STJ position-only");
    // History-less journals still check every record's form (as the
    // Spectrum does); an undo reaching before the journal is allowed.
    check(loadStj(native({NETCHESSZX_JOURNAL_UNDO_ONE}, save, false)) && !game.historyAvailable,
          "partial STJ accepts a well-formed undo");
    check(!loadStj(native({0x8001}, save, false)), "partial STJ rejects a bad record");

    // STJ1 has neither INFO nor notes.
    check(loadStj(valid) && !game.hasInfo && GameReview::infoLines(game).isEmpty() &&
          std::all_of(game.positions.begin(), game.positions.end(),
                      [](const GameReview::Position &p) { return p.note.isEmpty(); }),
          "STJ1 shows no INFO and no notes");
    check(!loadStj(native(note("X"), save)), "STJ1 rejects note words");

    // STJ2: INFO, and the note each ply keeps on the final line.
    auto timed = save;
    timed.game_hour = 1;
    timed.game_minute = 2;
    timed.game_second = 3;
    netchesszx_stj_info_t info = {};
    std::memcpy(info.white, "STOCKFISH", sizeof("STOCKFISH"));
    std::memcpy(info.black, "PEPE", sizeof("PEPE"));
    info.link = NETCHESSZX_STJ_LINK_MQTT;
    info.result = NETCHESSZX_STJ_RESULT_BLACK;
    info.reason = NETCHESSZX_STJ_REASON_RESIGNATION;
    info.date = NETCHESSZX_STJ_FAT_DATE(2026, 7, 22);
    info.time = NETCHESSZX_STJ_FAT_TIME(9, 5, 30);
    info.notes = 7;
    QVector<uint16_t> noted = note("AT START");
    noted += record("e2e4");
    noted += note("OLD");
    noted += note("E4");              // the last note of a ply wins
    noted += record("e7e5");
    noted += note("DROPPED");         // the undo below drops it
    noted += NETCHESSZX_JOURNAL_UNDO_ONE;
    noted += record("e7e6");
    noted += note("TEMP");
    noted += note("");                // an empty note deletes
    noted += note("FRENCH!");         // odd length: the pad is not text
    check(loadStj(native(noted, timed, true, &info)) && game.historyAvailable &&
          game.positions.size() == 3 && game.positions.last().move == QStringLiteral("e7e6"),
          "STJ2 history with notes");
    check(game.positions[0].note == QStringLiteral("AT START") &&
          game.positions[1].note == QStringLiteral("E4") &&
          game.positions[2].note == QStringLiteral("FRENCH!"), "STJ2 notes per ply");
    check(game.hasInfo && std::strcmp(game.info.white, "STOCKFISH") == 0 &&
          std::strcmp(game.info.black, "PEPE") == 0 && game.info.notes == 7 &&
          game.snapshotPly == 2 && game.gameSeconds == 3723, "STJ2 INFO and snapshot clock");
    const QStringList lines = GameReview::infoLines(game);
    check(lines == QStringList({QStringLiteral("STOCKFISH – PEPE"),
                                QStringLiteral("MQTT · started 2026-07-22 09:05"),
                                QStringLiteral("0-1 resignation · 1 move · 1h02m")}),
          "STJ2 INFO lines");
    info.notes = 6;
    // INFO.NOTES is only the writer's cap counter (it restarts after a cold
    // resume): a mismatch is not an error.
    check(loadStj(native(noted, timed, true, &info)) && game.positions.size() == 3,
          "STJ2 INFO.NOTES is a hint");
    QVector<uint16_t> cut = note("ABC");
    cut.removeLast();
    cut += record("e2e4");
    info.notes = 1;
    check(!loadStj(native(cut, timed, true, &info)), "STJ2 move inside a note");
    // Partial STJ2: INFO, position only, no notes per ply.
    check(loadStj(native(note("LATER"), timed, false, &info)) && !game.historyAvailable &&
          game.hasInfo && game.positions.size() == 1 && game.positions[0].note.isEmpty(),
          "partial STJ2 keeps INFO, shows no notes");
    netchesszx_stj_info_t unknown = {};
    check(loadStj(native({record("e2e4"), record("e7e6")}, save, true, &unknown)) &&
          GameReview::infoLines(game) ==
              QStringList({QStringLiteral("? – ?"), QStringLiteral("link unknown · start unknown"),
                           QStringLiteral("* · 1 move · 0h00m")}),
          "STJ2 unknown INFO lines");
    QByteArray newer = native({}, save, false, &unknown);
    newer[3] = '3';
    newer[4] = 3;
    check(!loadStj(newer) && GameReview::isNewerVersionError(error), "newer STJ version error");
    check(!loadStj(native({}, save, false).replace(0, 4, "STJ2")) &&
          !GameReview::isNewerVersionError(error), "magic/version mismatch is corrupt, not newer");

    const QString legacy = dir.filePath(QStringLiteral("legacy.stj"));
    check(SaveGameStore::write(legacy, save, info), "desktop save fixture");
    const QByteArray originalLegacy = read(legacy);
    check(GameReview::load(legacy, &game, &error) && !game.historyAvailable &&
          game.positions.size() == 1 && game.positions.first().ply == 2 && game.hasInfo &&
          std::strcmp(game.info.white, "STOCKFISH") == 0 && game.info.notes == 0,
          "desktop STJ2 position-only with INFO");
    check(read(legacy) == originalLegacy && read(recovery) == "untouched recovery", "legacy and RCV immutable");
    check(!loadPgn(QByteArray(GameReview::kMaxFileBytes + 1, ' ')), "bounded whole-file input");
    check(!GameReview::load(dir.filePath(QStringLiteral("missing.pgn")), &game, &error), "missing file error");
    benchmarkPgn(dir);
    return failures ? 1 : 0;
}
