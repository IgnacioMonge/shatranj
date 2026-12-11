#ifndef SAVE_GAME_STORE_H
#define SAVE_GAME_STORE_H

#include <QDateTime>
#include <QString>
#include <QVector>

extern "C" {
#include "common/savegame/savegame_wire.h"
}
#include "common/savegame/review.h"

struct SaveSlotEntry {
    QString baseName;
    QString fileName;
    QDateTime when;
    bool used = false;
    bool duplicate = false;
};

namespace SaveGameStore {

constexpr int kSlotCount = 10;

QString defaultDirectory();
QString ensureExtension(QString path);
QString normalizedName(const QString &name);
QString pathForName(const QString &directory, const QString &name);
QString slotBaseName(int slot, const QDateTime &when);
QString slotFilePath(const QString &directory, const QString &baseName);
QVector<SaveSlotEntry> scanSlots(const QString &directory);

// Writes STJ2: the snapshot and INFO, no body words and no claim of a move
// history. INFO.NOTES is always 0 (the desktop keeps no journal); a name or
// value INFO cannot hold is written as unknown.
bool write(const QString &path, const netchesszx_save_state_t &state,
           const netchesszx_stj_info_t &info = {});
// Reads STJ1, STJ2 or the legacy 60-byte snapshot. info, when given, gets
// the STJ2 INFO or zeros; error, when given, gets why a read failed.
bool read(const QString &path, netchesszx_save_state_t *state,
          netchesszx_stj_info_t *info = nullptr, QString *error = nullptr);
bool remove(const QString &path);

// INFO RESULT and REASON for a game-over event (common/ui_messages.h) as
// the desktop shows it, seen from the side the PC plays; false otherwise.
bool resultForEvent(const QString &event, bool pcPlaysWhite, uint8_t *result,
                    uint8_t *reason);
// FAT date and time of a local time; both 0 outside 1980..2107.
void fatStamp(const QDateTime &when, uint16_t *date, uint16_t *time);

} // namespace SaveGameStore

#endif // SAVE_GAME_STORE_H
