#include "game_review.h"

#include <QDate>
#include <QFile>
#include <QFileInfo>
#include <QTime>
#include <cstring>
#include <initializer_list>
#include <utility>

#include "chess_helpers.h"
extern "C" {
#include "common/chess/legal.h"
#include "common/chess/pgn_resolve.h"
#include "common/savegame/journal.h"
#include "common/savegame/review.h"
#include "common/savegame/savegame_wire.h"
}

namespace GameReview {
namespace {

class SavedRules {
public:
    CompactRulesState state = {};
    bool valid = netchesszx_rules_save(&state, sizeof(state)) == NETCHESSZX_OK;
    ~SavedRules() { if (valid) netchesszx_rules_restore(&state, sizeof(state)); }
};

Position position(const CompactRulesState &state, int ply, const QString &move)
{
    Position result;
    ChessHelpers::asciiBoardFromCompact(state.board, &result.cells[0][0]);
    result.ply = ply;
    result.move = move;
    result.whiteToMove = state.side == 0;
    return result;
}

uint8_t legal(void *, const netchesszx_action_t *action)
{
    char move[6];
    return netchesszx_action_encode(action, move, sizeof(move)) == NETCHESSZX_OK &&
           netchesszx_rules_can_play(move) == NETCHESSZX_OK;
}

QString pgnError(int code)
{
    switch (code) {
    case NETCHESSZX_PGN_ERR_SYNTAX: return QStringLiteral("Invalid syntax");
    case NETCHESSZX_PGN_ERR_LIMIT: return QStringLiteral("Token, tag or variation exceeds parser limits");
    case NETCHESSZX_PGN_ERR_UNSUPPORTED: return QStringLiteral("Unsupported game setup or variant; orthodox initial position required");
    case NETCHESSZX_PGN_ERR_RESULT: return QStringLiteral("Missing or inconsistent game result");
    case NETCHESSZX_PGN_ERR_MULTIPLE: return QStringLiteral("Only one game per file is supported");
    case NETCHESSZX_PGN_ERR_TRAILING: return QStringLiteral("Unexpected content after the game result");
    case NETCHESSZX_PGN_ERR_ILLEGAL: return QStringLiteral("Illegal SAN move");
    case NETCHESSZX_PGN_ERR_AMBIGUOUS: return QStringLiteral("Ambiguous SAN move");
    case NETCHESSZX_PGN_ERR_SUFFIX: return QStringLiteral("Check or mate suffix does not match the position");
    default: return QStringLiteral("Invalid PGN (%1)").arg(code);
    }
}

bool pgn(const QByteArray &bytes, Game &game, QString &error)
{
    netchesszx_pgn_parser_t parser;
    netchesszx_pgn_init(&parser);
    CompactRulesState state = {};
    netchesszx_rules_reset();
    netchesszx_rules_save(&state, sizeof(state));
    game.positions.append(position(state, 0, QStringLiteral("Initial position")));
    // A move error names its SAN and the ply it would have been; any other
    // error names the plies read so far, and parser.text only while a token
    // is open (the parser keeps the last one after it ends).
    const auto failure = [&](int code, bool move) {
        error = QStringLiteral("%1 at byte %2, ply %3")
                    .arg(pgnError(code)).arg(parser.offset)
                    .arg(game.positions.size() - (move ? 0 : 1));
        if (move || parser.len != 0)
            error += QStringLiteral(", token '%1'").arg(QString::fromLatin1(parser.text));
        error += QLatin1Char('.');
        return false;
    };
    for (const char byte : bytes) {
        netchesszx_pgn_san_t san;
        int rc = netchesszx_pgn_feed(&parser, static_cast<uint8_t>(byte), &san);
        if (rc < 0) return failure(rc, false);
        if (rc != NETCHESSZX_PGN_MOVE) continue;
        if (game.positions.size() > kMaxPlies) {
            error = QStringLiteral("PGN exceeds the limit of %1 plies.").arg(kMaxPlies);
            return false;
        }
        const char *cells = reinterpret_cast<const char *>(&game.positions.constLast().cells);
        netchesszx_action_t action;
        rc = netchesszx_pgn_resolve_san(cells, state.side, &san, legal, nullptr, &action);
        if (rc < 0) return failure(rc, true);
        if (netchesszx_rules_apply_action(&action) != NETCHESSZX_OK)
            return failure(NETCHESSZX_PGN_ERR_ILLEGAL, true);
        // An omitted suffix is accepted whether or not the move gives check.
        if (san.suffix != 0u) {
            rc = netchesszx_pgn_suffix_matches(&san, netchesszx_rules_check_state());
            if (rc < 0) return failure(rc, true);
        }
        netchesszx_rules_save(&state, sizeof(state));
        game.positions.append(position(state, game.positions.size(),
                                        QString::fromLatin1(parser.text)));
    }
    const int rc = netchesszx_pgn_finish(&parser);
    if (rc != NETCHESSZX_PGN_DONE) return failure(rc, false);
    static const char *results[] = {"", "1-0", "0-1", "1/2-1/2", "*"};
    game.result = QString::fromLatin1(results[parser.result]);
    return true;
}

uint16_t word(const QByteArray &bytes, int offset)
{
    return static_cast<uint8_t>(bytes[offset]) |
           (static_cast<uint16_t>(static_cast<uint8_t>(bytes[offset + 1])) << 8);
}

const QString &newerVersionPrefix()
{
    static const QString prefix = QStringLiteral("Saved in a newer STJ version");
    return prefix;
}

bool stj(const QByteArray &bytes, Game &game, QString &error)
{
    netchesszx_review_header_t header = {};
    if (!stjHeader(bytes, &header, &error)) return false;
    game.hasInfo = header.version >= NETCHESSZX_STJ_VERSION2;
    if (game.hasInfo) netchesszx_stj_info_unpack(header.info, &game.info);
    game.snapshotPly = header.snapshot.ply;
    game.gameSeconds = header.snapshot.game_hour * 3600 + header.snapshot.game_minute * 60 +
                       header.snapshot.game_second;
    if (!header.complete) {
        Position only;
        std::memcpy(only.cells, header.snapshot.cells, sizeof(only.cells));
        only.ply = header.snapshot.ply;
        only.whiteToMove = header.snapshot.side == 0;
        only.move = QStringLiteral("Position only — history unavailable");
        game.positions.append(only);
        game.historyAvailable = false;
        return true;
    }
    CompactRulesState state = {};
    QVector<CompactRulesState> states;
    netchesszx_rules_reset();
    netchesszx_rules_save(&state, sizeof(state));
    states.append(state);
    game.positions.append(position(state, 0, QStringLiteral("Initial position")));
    const QString format = QStringLiteral("STJ%1").arg(static_cast<int>(header.version));
    const int body = header.header_size;
    netchesszx_review_scan_t scan;
    netchesszx_review_scan_begin(&scan, &header, 0);
    for (int i = 0; i < header.record_count; ++i) {
        const uint16_t record = word(bytes, body + 2 * i);
        if (netchesszx_review_scan_record(&scan, record) != 0) {
            error = QStringLiteral("Invalid %1 history at record %2.").arg(format).arg(i + 1);
            return false;
        }
        if (record == NETCHESSZX_JOURNAL_UNDO_ONE) {
            states.removeLast();
            game.positions.removeLast();
            state = states.last();
            netchesszx_rules_restore(&state, sizeof(state));
            continue;
        }
        // Any other control the scan accepted is a note word: no ply change.
        if (NETCHESSZX_JOURNAL_IS_CONTROL(record)) continue;
        if (game.positions.size() > kMaxPlies) {
            error = QStringLiteral("%1 exceeds the limit of %2 plies.").arg(format).arg(kMaxPlies);
            return false;
        }
        static const char promos[] = "\0qrbn";
        netchesszx_action_t action = {NETCHESSZX_JOURNAL_FROM(record), NETCHESSZX_JOURNAL_TO(record),
                                      promos[NETCHESSZX_JOURNAL_PROMO(record)]};
        if (netchesszx_rules_apply_action(&action) != NETCHESSZX_OK) {
            error = QStringLiteral("Illegal %1 move at record %2, ply %3.").arg(format).arg(i + 1).arg(states.size());
            return false;
        }
        char move[6];
        netchesszx_action_encode(&action, move, sizeof(move));
        netchesszx_rules_save(&state, sizeof(state));
        states.append(state);
        game.positions.append(position(state, game.positions.size(), QString::fromLatin1(move)));
    }
    uint16_t finalPly, unused;
    if (netchesszx_review_scan_end(&scan, &finalPly, &unused) != 0 ||
        finalPly != header.snapshot.ply || state.side != header.snapshot.side ||
        state.castle != header.snapshot.castle ||
        (state.ep < 0 ? NETCHESSZX_SAVE_EP_NONE : state.ep) != header.snapshot.ep ||
        std::memcmp(game.positions.last().cells, header.snapshot.cells, 64) != 0) {
        error = QStringLiteral("%1 final position does not match its snapshot.").arg(format);
        return false;
    }
    // The note each ply keeps; positions[i] is ply i of the final line.
    QVector<netchesszx_review_note_t> notes(NETCHESSZX_STJ_NOTES_MAX);
    uint16_t noteCount = 0;
    if (netchesszx_review_notes(&header, reinterpret_cast<const uint8_t *>(bytes.constData()) + body,
                                2u * header.record_count, notes.data(),
                                static_cast<uint16_t>(notes.size()), &noteCount) != NETCHESSZX_REVIEW_OK) {
        error = QStringLiteral("Invalid %1 notes.").arg(format);
        return false;
    }
    for (int i = 0; i < noteCount; ++i) {
        const netchesszx_review_note_t &note = notes[i];
        if (note.ply < game.positions.size())
            game.positions[note.ply].note = QString::fromLatin1(note.text, note.len);
    }
    return true;
}

} // namespace

bool stjHeader(const QByteArray &bytes, netchesszx_review_header_t *header, QString *error)
{
    QString message;
    netchesszx_review_header_t parsed = {};
    if (bytes.size() == NETCHESSZX_SAVE_WIRE_B64_SIZE) {
        uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
        if (netchesszx_save_wire_b64_decode(wire, sizeof(wire), bytes.constData(), bytes.size()) != 0 ||
            netchesszx_save_wire_unpack(&parsed.snapshot, wire, sizeof(wire)) != 0) {
            if (error) *error = QStringLiteral("Invalid legacy snapshot.");
            return false;
        }
        *header = parsed;
        return true;
    }
    const auto *data = reinterpret_cast<const uint8_t *>(bytes.constData());
    // The first 8 bytes declare the version and so the header size.
    int rc = netchesszx_review_header_size(data, static_cast<size_t>(bytes.size()));
    if (rc >= 0)
        rc = bytes.size() < rc ? static_cast<int>(NETCHESSZX_REVIEW_ERR_SIZE)
                               : netchesszx_review_header(data, static_cast<size_t>(rc), &parsed);
    if (rc == NETCHESSZX_REVIEW_ERR_VERSION) {
        message = QStringLiteral("%1 (%2); this client reads STJ1 and STJ2.")
                      .arg(newerVersionPrefix()).arg(static_cast<int>(static_cast<uint8_t>(bytes[4])));
    } else if (rc < 0) {
        message = QStringLiteral("Invalid STJ header (%1).").arg(rc);
    } else {
        const QString format = QStringLiteral("STJ%1").arg(static_cast<int>(parsed.version));
        const uint16_t words = parsed.record_count;
        if (bytes.size() != parsed.header_size + 2 * words) {
            message = QStringLiteral("%1 record count does not match exact file size.").arg(format);
        } else {
            const uint8_t *body = data + parsed.header_size;
            uint16_t bad = 0;
            if (netchesszx_crc16_ccitt(NETCHESSZX_STJ_CRC_INIT, body, 2 * words) != parsed.body_crc)
                message = QStringLiteral("%1 body CRC mismatch.").arg(format);
            // Every word's form, notes included, with or without history.
            else if (netchesszx_review_body_form(&parsed, body, 2u * words, &bad) != NETCHESSZX_REVIEW_OK)
                message = bad < words ? QStringLiteral("Invalid %1 record %2.").arg(format).arg(bad + 1)
                                      : QStringLiteral("%1 ends inside a note.").arg(format);
        }
    }
    if (!message.isEmpty()) {
        if (error) *error = message;
        return false;
    }
    *header = parsed;
    return true;
}

bool isNewerVersionError(const QString &error)
{
    return error.startsWith(newerVersionPrefix());
}

QStringList infoLines(const Game &game)
{
    if (!game.hasInfo) return {};
    const netchesszx_stj_info_t &info = game.info;
    const auto name = [](const char *text) {
        return *text ? QString::fromLatin1(text) : QStringLiteral("?");
    };
    const auto pick = [](uint8_t value, std::initializer_list<const char *> names) {
        return static_cast<size_t>(value) < names.size() ? QString::fromLatin1(names.begin()[value])
                                    : QStringLiteral("#%1").arg(static_cast<int>(value));
    };
    QString start = QStringLiteral("start unknown");
    if (info.date != 0) {
        const QDate date(1980 + (info.date >> 9), (info.date >> 5) & 15, info.date & 31);
        const QTime time(info.time >> 11, (info.time >> 5) & 63);
        start = date.isValid() && time.isValid()
                    ? QStringLiteral("started %1 %2").arg(date.toString(QStringLiteral("yyyy-MM-dd")),
                                                          time.toString(QStringLiteral("HH:mm")))
                    : QStringLiteral("start invalid");
    }
    QString result = pick(info.result, {"*", "1-0", "0-1", "1/2-1/2"});
    const QString reason = pick(info.reason, {"", "checkmate", "resignation", "stalemate", "draw agreed"});
    if (!reason.isEmpty()) result += QLatin1Char(' ') + reason;
    const int moves = (game.snapshotPly + 1) / 2;
    return {
        QStringLiteral("%1 – %2").arg(name(info.white), name(info.black)),
        QStringLiteral("%1 · %2").arg(pick(info.link, {"link unknown", "DIRECT", "MQTT", "MATCH"}), start),
        QStringLiteral("%1 · %2 · %3h%4m")
            .arg(result, moves == 1 ? QStringLiteral("1 move") : QStringLiteral("%1 moves").arg(moves))
            .arg(game.gameSeconds / 3600)
            .arg((game.gameSeconds / 60) % 60, 2, 10, QLatin1Char('0')),
    };
}

bool load(const QString &path, Game *out, QString *error)
{
    QString message;
    Game game;
    QFile file(path);
    bool ok = false;
    if (!out) message = QStringLiteral("Missing review output.");
    else if (!file.open(QIODevice::ReadOnly)) message = file.errorString();
    else if (file.size() > kMaxFileBytes) message = QStringLiteral("Review files are limited to 1 MiB.");
    else {
        const QByteArray bytes = file.read(kMaxFileBytes + 1);
        if (file.error() != QFile::NoError || !file.atEnd() || bytes.size() > kMaxFileBytes)
            message = QStringLiteral("Could not read the complete review file.");
        else {
            SavedRules saved;
            if (!saved.valid) message = QStringLiteral("Could not preserve the current board.");
            else ok = QFileInfo(path).suffix().compare(QStringLiteral("pgn"), Qt::CaseInsensitive) == 0
                          ? pgn(bytes, game, message) : stj(bytes, game, message);
        }
    }
    if (ok) {
        game.source = QFileInfo(path).fileName();
        *out = std::move(game);
    }
    if (error) *error = message;
    return ok;
}

} // namespace GameReview
