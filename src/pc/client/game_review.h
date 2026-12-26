#pragma once

#include <QString>
#include <QStringList>
#include <QVector>

#include "common/savegame/review.h"

namespace GameReview {

inline constexpr qint64 kMaxFileBytes = 1024 * 1024;
inline constexpr int kMaxPlies = 32767;

struct Position {
    char cells[8][8] = {};
    QString move;
    int ply = 0;
    bool whiteToMove = true;
    QString note; // STJ2 private note this ply keeps, if any
};

struct Game {
    QVector<Position> positions;
    QString source;
    QString result;
    bool historyAvailable = true;
    // STJ2 INFO; STJ1, PGN and the legacy snapshot have none.
    bool hasInfo = false;
    netchesszx_stj_info_t info = {};
    // From the STJ snapshot: moves = (ply + 1) / 2, duration = GAME clock.
    int snapshotPly = 0;
    int gameSeconds = 0;
};

// Reads only; failure leaves out unchanged. Synchronous: no event processing.
bool load(const QString &path, Game *out, QString *error);

// Shared STJ1/STJ2 integrity gate: header, exact file size, body CRC and
// each word's form, notes included (not the moves' legality). A legacy
// snapshot gives version 0 and only the snapshot. On failure header is
// unchanged and error (if any) is set.
bool stjHeader(const QByteArray &bytes, netchesszx_review_header_t *header, QString *error);

// True when stjHeader's error says the file is a newer STJ version.
bool isNewerVersionError(const QString &error);

// INFO lines for display: names, then link and start, then result, reason,
// moves and duration. Empty when the game has no INFO.
QStringList infoLines(const Game &game);

} // namespace GameReview
