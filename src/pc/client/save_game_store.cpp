#include "save_game_store.h"

#include "game_review.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QSaveFile>
#include <QStandardPaths>
#include <cstring>

extern "C" {
#include "common/savegame/journal.h"
}
#include "common/ui_messages.h"

namespace {

constexpr const char *kSaveExtension = ".stj";

bool infoNameOk(const char *name)
{
    for (int i = 0; name[i] != '\0'; ++i) {
        const char c = name[i];
        if (i == NETCHESSZX_STJ_INFO_NAME_SIZE ||
            !((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '_')) {
            return false;
        }
    }
    return true;
}

// What INFO cannot hold becomes unknown; the desktop writes no notes.
netchesszx_stj_info_t writableInfo(const netchesszx_stj_info_t &in)
{
    netchesszx_stj_info_t out = in;
    if (!infoNameOk(out.white)) {
        out.white[0] = '\0';
    }
    if (!infoNameOk(out.black)) {
        out.black[0] = '\0';
    }
    if (out.link > NETCHESSZX_STJ_LINK_MATCH) {
        out.link = NETCHESSZX_STJ_LINK_UNKNOWN;
    }
    if (out.result > NETCHESSZX_STJ_RESULT_DRAW ||
        out.reason > NETCHESSZX_STJ_REASON_DRAW_AGREED) {
        out.result = NETCHESSZX_STJ_RESULT_NONE;
        out.reason = NETCHESSZX_STJ_REASON_NONE;
    }
    out.notes = 0;
    return out;
}

QChar slotB32(int value)
{
    return QChar(value < 10 ? '0' + value : 'A' + value - 10);
}

int slotB32Value(QChar c)
{
    if (c >= QLatin1Char('0') && c <= QLatin1Char('9')) {
        return c.unicode() - '0';
    }
    if (c >= QLatin1Char('A') && c <= QLatin1Char('V')) {
        return c.unicode() - 'A' + 10;
    }
    return -1;
}

bool parseSlotBaseName(const QString &base, int *slot, QDateTime *when)
{
    if (base.size() != 8 || !base.at(0).isDigit() || !base.at(1).isDigit() ||
        !base.at(6).isDigit() || !base.at(7).isDigit()) {
        return false;
    }
    const int slotValue = base.mid(0, 2).toInt();
    if (slotValue < 1 || slotValue > SaveGameStore::kSlotCount) {
        return false;
    }
    if (base.mid(2) == QStringLiteral("000000")) {
        *slot = slotValue;
        *when = QDateTime(QDate(2020, 1, 1), QTime(0, 0));
        return true;
    }
    const int year = slotB32Value(base.at(2));
    const int month = slotB32Value(base.at(3));
    const int day = slotB32Value(base.at(4));
    const int hour = slotB32Value(base.at(5));
    const int minute = base.mid(6, 2).toInt();

    if (year < 0 || month < 1 || month > 12 || day < 1 || day > 31 ||
        hour < 0 || hour > 23 || minute > 59) {
        return false;
    }
    *slot = slotValue;
    *when = QDateTime(QDate(2020 + year, month, day), QTime(hour, minute));
    return when->isValid();
}

} // namespace

namespace SaveGameStore {

QString defaultDirectory()
{
    const QString docs =
        QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation);
    QDir dir(docs.isEmpty() ? QDir::homePath() : docs);
    (void)dir.mkpath(QStringLiteral("Shatranj/Saves"));
    return dir.filePath(QStringLiteral("Shatranj/Saves"));
}

QString ensureExtension(QString path)
{
    path = path.trimmed();
    if (path.isEmpty() ||
        path.endsWith(QString::fromLatin1(kSaveExtension), Qt::CaseInsensitive)) {
        return path;
    }
    const QFileInfo info(path);
    if (info.suffix().isEmpty()) {
        return path + QString::fromLatin1(kSaveExtension);
    }
    return info.dir().filePath(info.completeBaseName() +
                               QString::fromLatin1(kSaveExtension));
}

QString normalizedName(const QString &name)
{
    QString safe;
    for (const QChar ch : name.trimmed()) {
        const ushort u = ch.unicode();
        if ((u >= 'a' && u <= 'z') || (u >= 'A' && u <= 'Z') ||
            (u >= '0' && u <= '9') || u == '_' || u == '-' || u == '.') {
            safe += QChar(u);
        } else if (u == ' ') {
            safe += '_';
        }
    }
    while (safe.startsWith('.')) {
        safe.remove(0, 1);
    }
    if (safe.isEmpty()) {
        return QString();
    }
    if (!safe.endsWith(QString::fromLatin1(kSaveExtension),
                       Qt::CaseInsensitive)) {
        safe += QString::fromLatin1(kSaveExtension);
    }
    return safe;
}

QString pathForName(const QString &directory, const QString &name)
{
    const QString safe = normalizedName(name);
    return safe.isEmpty() ? QString() : QDir(directory).filePath(safe);
}

QString slotBaseName(int slot, const QDateTime &when)
{
    const QDate date = when.date();
    const QTime time = when.time();
    QString name;

    name += QChar('0' + slot / 10);
    name += QChar('0' + slot % 10);
    if (!when.isValid() || date.year() < 2020 || date.year() > 2051) {
        return name + QStringLiteral("000000");
    }
    name += slotB32(date.year() - 2020);
    name += slotB32(date.month());
    name += slotB32(date.day());
    name += slotB32(time.hour());
    name += QStringLiteral("%1").arg(time.minute(), 2, 10, QLatin1Char('0'));
    return name;
}

QString slotFilePath(const QString &directory, const QString &baseName)
{
    return QDir(directory).filePath(ensureExtension(baseName));
}

QVector<SaveSlotEntry> scanSlots(const QString &directory)
{
    QVector<SaveSlotEntry> entries(kSlotCount);
    const QStringList files = QDir(directory).entryList(
        QStringList() << QStringLiteral("*.stj"), QDir::Files);

    for (const QString &file : files) {
        const QString base = QFileInfo(file).completeBaseName().toUpper();
        int slot = 0;
        QDateTime when;

        if (!parseSlotBaseName(base, &slot, &when)) {
            continue;
        }
        SaveSlotEntry &entry = entries[slot - 1];
        if (entry.used) {
            entry.duplicate = true;
            continue;
        }
        entry.baseName = base;
        entry.fileName = file;
        entry.when = when;
        entry.used = true;
    }
    return entries;
}

bool write(const QString &path, const netchesszx_save_state_t &state,
           const netchesszx_stj_info_t &gameInfo)
{
    const QString fullPath = ensureExtension(path);
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE];

    if (fullPath.isEmpty() ||
        netchesszx_save_wire_pack(wire, sizeof(wire), &state) != NETCHESSZX_SAVE_OK ||
        netchesszx_save_wire_b64_encode(b64, sizeof(b64), wire, sizeof(wire)) !=
            NETCHESSZX_SAVE_OK) {
        return false;
    }
    // STJ2 carries the snapshot and INFO without claiming an unavailable
    // move history: zero body words, empty-body CRC.
    QByteArray bytes(NETCHESSZX_STJ2_HEADER_SIZE, '\0');
    std::memcpy(bytes.data(), "STJ2\x02", 5);
    bytes[6] = static_cast<char>(NETCHESSZX_STJ2_HEADER_SIZE);
    bytes[10] = bytes[11] = static_cast<char>(0xff);
    std::memcpy(bytes.data() + 16, b64, sizeof(b64));
    const netchesszx_stj_info_t packed = writableInfo(gameInfo);
    if (netchesszx_stj_info_pack(
            reinterpret_cast<uint8_t *>(bytes.data()) + NETCHESSZX_STJ_INFO_OFFSET,
            &packed) != NETCHESSZX_REVIEW_OK) {
        return false;
    }
    const uint16_t crc = netchesszx_crc16_ccitt(NETCHESSZX_STJ_CRC_INIT,
        reinterpret_cast<const uint8_t *>(bytes.constData()), bytes.size());
    bytes[14] = static_cast<char>(crc);
    bytes[15] = static_cast<char>(crc >> 8);
    const QFileInfo info(fullPath);
    QDir directory = info.dir();
    if (!directory.exists() && !directory.mkpath(QStringLiteral("."))) {
        return false;
    }
    QSaveFile file(fullPath);
    return file.open(QIODevice::WriteOnly) &&
           file.write(bytes) == bytes.size() &&
           file.commit();
}

bool read(const QString &path, netchesszx_save_state_t *state,
          netchesszx_stj_info_t *info, QString *error)
{
    const auto fail = [error](const QString &message) {
        if (error != nullptr) {
            *error = message;
        }
        return false;
    };
    const QString fullPath = ensureExtension(path);
    if (fullPath.isEmpty() || state == nullptr) {
        return fail(QStringLiteral("No save file."));
    }
    QFile file(fullPath);
    if (!file.open(QIODevice::ReadOnly)) {
        return fail(file.errorString());
    }
    if (file.size() > GameReview::kMaxFileBytes) {
        return fail(QStringLiteral("Save files are limited to 1 MiB."));
    }
    const QByteArray data = file.read(GameReview::kMaxFileBytes + 1);
    if (file.error() != QFile::NoError || !file.atEnd()) {
        return fail(QStringLiteral("Could not read the complete save file."));
    }
    if (data.size() != NETCHESSZX_SAVE_WIRE_B64_SIZE) {
        // STJ1 or STJ2 (e.g. copied from a Spectrum): the snapshot and INFO
        // are used; the body only has to pass the integrity gate.
        netchesszx_review_header_t header;
        QString message;
        if (!GameReview::stjHeader(data, &header, &message)) {
            return fail(message);
        }
        *state = header.snapshot;
        if (info != nullptr) {
            *info = {};
            if (header.version >= NETCHESSZX_STJ_VERSION2) {
                netchesszx_stj_info_unpack(header.info, info);
            }
        }
        return true;
    }
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];

    if (netchesszx_save_wire_b64_decode(wire, sizeof(wire), data.constData(),
                                        static_cast<size_t>(data.size())) !=
            NETCHESSZX_SAVE_OK ||
        netchesszx_save_wire_unpack(state, wire, sizeof(wire)) !=
            NETCHESSZX_SAVE_OK) {
        return fail(QStringLiteral("Invalid legacy snapshot."));
    }
    if (info != nullptr) {
        *info = {};
    }
    return true;
}

bool remove(const QString &path)
{
    return QFile::remove(path);
}

bool resultForEvent(const QString &event, bool pcPlaysWhite, uint8_t *result,
                    uint8_t *reason)
{
    // winner: 1 the PC's side, -1 the peer's, 0 a draw.
    struct Outcome {
        const char *event;
        int winner;
        uint8_t reason;
    };
    static const Outcome outcomes[] = {
        {NETCHESSZX_UI_EVENT_CHECKMATE_WON, 1, NETCHESSZX_STJ_REASON_CHECKMATE},
        {NETCHESSZX_UI_EVENT_CHECKMATE_LOST, -1, NETCHESSZX_STJ_REASON_CHECKMATE},
        {NETCHESSZX_UI_EVENT_RESIGNATION_WON, 1, NETCHESSZX_STJ_REASON_RESIGNATION},
        {NETCHESSZX_UI_EVENT_RESIGNATION_LOST, -1, NETCHESSZX_STJ_REASON_RESIGNATION},
        {NETCHESSZX_UI_EVENT_STALEMATE, 0, NETCHESSZX_STJ_REASON_STALEMATE},
        {NETCHESSZX_UI_EVENT_DRAW_AGREED, 0, NETCHESSZX_STJ_REASON_DRAW_AGREED},
    };
    if (result == nullptr || reason == nullptr) {
        return false;
    }
    for (const Outcome &outcome : outcomes) {
        if (event != QLatin1String(outcome.event)) {
            continue;
        }
        if (outcome.winner == 0) {
            *result = NETCHESSZX_STJ_RESULT_DRAW;
        } else {
            *result = (outcome.winner > 0) == pcPlaysWhite
                          ? NETCHESSZX_STJ_RESULT_WHITE
                          : NETCHESSZX_STJ_RESULT_BLACK;
        }
        *reason = outcome.reason;
        return true;
    }
    return false;
}

void fatStamp(const QDateTime &when, uint16_t *date, uint16_t *time)
{
    const QDate day = when.date();
    const QTime clock = when.time();
    const bool ok = when.isValid() && day.year() >= 1980 && day.year() <= 2107;

    if (date != nullptr) {
        *date = ok ? NETCHESSZX_STJ_FAT_DATE(day.year(), day.month(), day.day()) : 0u;
    }
    if (time != nullptr) {
        *time = ok ? NETCHESSZX_STJ_FAT_TIME(clock.hour(), clock.minute(), clock.second()) : 0u;
    }
}

} // namespace SaveGameStore
