#include "pc/client/game_review.h"
#include "pc/client/save_game_store.h"

#include <QFile>
#include <QTemporaryDir>

#include <cstdio>
#include <cstring>

extern "C" {
#include "common/savegame/journal.h"
}
#include "common/ui_messages.h"

static int failures;

static void check(bool ok, const char *label)
{
    if (!ok) {
        std::printf("FAIL: %s\n", label);
        ++failures;
    }
}

static uint8_t crc8(const uint8_t *data, uint8_t length)
{
    uint8_t crc = 0u;

    for (uint8_t i = 0u; i < length; ++i) {
        crc ^= data[i];
        for (uint8_t bit = 0u; bit < 8u; ++bit) {
            crc = (crc & 0x80u) != 0u
                      ? static_cast<uint8_t>((crc << 1) ^ 0x07u)
                      : static_cast<uint8_t>(crc << 1);
        }
    }
    return crc;
}

static netchesszx_save_state_t sampleState()
{
    static const char board[] =
        "rnbqkbnr"
        "pppp.ppp"
        "........"
        "....p..."
        "....P..."
        "........"
        "PPPP.PPP"
        "RNBQKBNR";
    netchesszx_save_state_t state;

    std::memset(&state, 0, sizeof(state));
    std::memcpy(state.cells, board, 64u);
    state.ply = 3u;
    state.side = 1u;
    state.castle = 0x0fu;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    state.host_color = NETCHESSZX_SAVE_HOST_BLACK;
    state.flags = NETCHESSZX_SAVE_FLAG_ACTIVE;
    return state;
}

static void put(QByteArray &bytes, int at, uint16_t value)
{
    bytes[at] = static_cast<char>(value);
    bytes[at + 1] = static_cast<char>(value >> 8);
}

// STJ1 (no info) or STJ2 (info) with a complete history of records.
static QByteArray stjFile(const netchesszx_save_state_t &snapshot,
                          const QVector<uint16_t> &records,
                          const netchesszx_stj_info_t *info,
                          int bodyCrcOverride = -1)
{
    const int headerSize = info != nullptr ? NETCHESSZX_STJ2_HEADER_SIZE
                                           : NETCHESSZX_STJ1_HEADER_SIZE;
    QByteArray bytes(headerSize + 2 * records.size(), '\0');
    std::memcpy(bytes.data(), info != nullptr ? "STJ2" : "STJ1", 4);
    bytes[4] = static_cast<char>(info != nullptr ? NETCHESSZX_STJ_VERSION2
                                                 : NETCHESSZX_STJ_VERSION1);
    bytes[5] = 1;
    put(bytes, 6, static_cast<uint16_t>(headerSize));
    put(bytes, 8, static_cast<uint16_t>(records.size()));
    for (int i = 0; i < records.size(); ++i) {
        put(bytes, headerSize + 2 * i, records[i]);
    }
    auto *data = reinterpret_cast<uint8_t *>(bytes.data());
    if (info != nullptr) {
        check(netchesszx_stj_info_pack(data + NETCHESSZX_STJ_INFO_OFFSET, info) ==
                  NETCHESSZX_REVIEW_OK,
              "fixture info");
    }
    const uint16_t bodyCrc = netchesszx_crc16_ccitt(
        0xffff, data + headerSize, static_cast<uint16_t>(2 * records.size()));
    put(bytes, 10, bodyCrcOverride >= 0 ? static_cast<uint16_t>(bodyCrcOverride)
                                        : bodyCrc);
    uint8_t wire[NETCHESSZX_SAVE_WIRE_SIZE];
    char b64[NETCHESSZX_SAVE_WIRE_B64_SIZE + 1];
    check(netchesszx_save_wire_pack(wire, sizeof(wire), &snapshot) ==
              NETCHESSZX_SAVE_OK,
          "fixture pack");
    check(netchesszx_save_wire_b64_encode(b64, sizeof(b64), wire, sizeof(wire)) ==
              NETCHESSZX_SAVE_OK,
          "fixture base64");
    std::memcpy(bytes.data() + 16, b64, NETCHESSZX_SAVE_WIRE_B64_SIZE);
    put(bytes, 14, netchesszx_crc16_ccitt(0xffff, data, static_cast<uint16_t>(headerSize)));
    return bytes;
}

static QByteArray stj1(const netchesszx_save_state_t &snapshot,
                       const QVector<uint16_t> &records,
                       int bodyCrcOverride = -1)
{
    return stjFile(snapshot, records, nullptr, bodyCrcOverride);
}

static netchesszx_stj_info_t sampleInfo()
{
    netchesszx_stj_info_t info = {};
    std::memcpy(info.white, "STOCKFISH", sizeof("STOCKFISH"));
    std::memcpy(info.black, "PEPE_2", sizeof("PEPE_2"));
    info.link = NETCHESSZX_STJ_LINK_MQTT;
    info.result = NETCHESSZX_STJ_RESULT_BLACK;
    info.reason = NETCHESSZX_STJ_REASON_RESIGNATION;
    info.date = NETCHESSZX_STJ_FAT_DATE(2026, 7, 22);
    info.time = NETCHESSZX_STJ_FAT_TIME(9, 5, 30);
    return info;
}

static bool sameInfo(const netchesszx_stj_info_t &a, const netchesszx_stj_info_t &b)
{
    return std::strcmp(a.white, b.white) == 0 && std::strcmp(a.black, b.black) == 0 &&
           a.link == b.link && a.result == b.result && a.reason == b.reason &&
           a.notes == b.notes && a.date == b.date && a.time == b.time;
}

// A note of text on the current ply: start word, then two characters a word.
static QVector<uint16_t> noteWords(const char *text)
{
    const int len = static_cast<int>(std::strlen(text));
    QVector<uint16_t> words{static_cast<uint16_t>(NETCHESSZX_JOURNAL_NOTE_START(len))};
    for (int i = 0; i < len; i += 2) {
        words.append(static_cast<uint16_t>(
            NETCHESSZX_JOURNAL_NOTE_TEXT(text[i], i + 1 < len ? text[i + 1] : ' ')));
    }
    return words;
}

static QString writeBytes(const QTemporaryDir &dir, const char *name,
                          const QByteArray &bytes)
{
    const QString path = dir.filePath(QString::fromLatin1(name));
    QFile file(path);
    check(file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size(),
          name);
    return path;
}

int main()
{
    QTemporaryDir temporary;
    check(temporary.isValid(), "temporary directory");

    check(SaveGameStore::normalizedName(QStringLiteral("../ game one")) ==
              QStringLiteral("_game_one.stj"),
          "safe normalized name");
    check(SaveGameStore::ensureExtension(QStringLiteral("game.old"))
              .endsWith(QStringLiteral("game.stj")),
          "replace extension");

    const QDateTime when(QDate(2026, 7, 22), QTime(9, 5));
    const QString base = SaveGameStore::slotBaseName(1, when);
    check(SaveGameStore::slotBaseName(
              1, QDateTime(QDate(2019, 12, 31), QTime(23, 59))) ==
              QStringLiteral("01000000"),
          "pre-2020 RTC uses deterministic fallback slot name");
    check(SaveGameStore::slotBaseName(
              1, QDateTime(QDate(2052, 1, 1), QTime(0, 0))) ==
              QStringLiteral("01000000"),
          "post-2051 RTC uses deterministic fallback slot name");
    check(base == QStringLiteral("0167M905"), "slot base name");

    const QString path = SaveGameStore::slotFilePath(temporary.path(), base);
    const netchesszx_save_state_t expected = sampleState();
    netchesszx_save_state_t actual;
    check(SaveGameStore::write(path, expected), "write save");
    check(SaveGameStore::read(path, &actual), "read save");
    check(std::memcmp(&actual, &expected, sizeof(actual)) == 0,
          "save round trip");
    QFile saved(path);
    check(saved.open(QIODevice::ReadOnly), "open written save");
    const QByteArray savedBytes = saved.readAll();
    saved.close();
    netchesszx_review_header_t writtenHeader = {};
    check(savedBytes.size() == NETCHESSZX_STJ2_HEADER_SIZE &&
              savedBytes.startsWith("STJ2\x02") &&
              GameReview::stjHeader(savedBytes, &writtenHeader, nullptr) &&
              writtenHeader.version == NETCHESSZX_STJ_VERSION2 &&
              writtenHeader.header_size == NETCHESSZX_STJ2_HEADER_SIZE &&
              writtenHeader.complete == 0 && writtenHeader.record_count == 0 &&
              std::memcmp(&writtenHeader.snapshot, &expected, sizeof(expected)) == 0,
          "write a Spectrum-compatible STJ2 snapshot without invented history");
    netchesszx_stj_info_t readInfo;
    std::memset(&readInfo, 0x55, sizeof(readInfo));
    QString readError;
    check(SaveGameStore::read(path, &actual, &readInfo, &readError) &&
              sameInfo(readInfo, netchesszx_stj_info_t{}) && readError.isEmpty(),
          "default INFO is all unknown");

    // INFO round trip; NOTES is the desktop's own count, always 0.
    const QString infoPath = temporary.filePath(QStringLiteral("info.stj"));
    netchesszx_stj_info_t info = sampleInfo();
    info.notes = 3;
    check(SaveGameStore::write(infoPath, expected, info), "write save with INFO");
    info.notes = 0;
    check(SaveGameStore::read(infoPath, &actual, &readInfo, &readError) &&
              sameInfo(readInfo, info) &&
              std::memcmp(&actual, &expected, sizeof(actual)) == 0,
          "INFO round trip without notes");
    QFile infoFile(infoPath);
    check(infoFile.open(QIODevice::ReadOnly), "open INFO save");
    const QByteArray infoBytes = infoFile.readAll();
    infoFile.close();
    check(infoBytes.size() == NETCHESSZX_STJ2_HEADER_SIZE &&
              infoBytes.mid(NETCHESSZX_STJ_INFO_OFFSET, 10) ==
                  QByteArray("STOCKFISH\0", 10) &&
              infoBytes.mid(NETCHESSZX_STJ_INFO_OFFSET + 10, 10) ==
                  QByteArray("PEPE_2\0\0\0\0", 10) &&
              infoBytes.mid(NETCHESSZX_STJ_INFO_OFFSET + 20, 4) ==
                  QByteArray("\x02\x02\x02\x00", 4) &&
              infoBytes.mid(NETCHESSZX_STJ_INFO_OFFSET + 28, 4) ==
                  QByteArray(4, '\0'),
          "INFO bytes: names, link, result, reason, notes, reserved");

    // A value INFO cannot hold is written as unknown, never refused.
    netchesszx_stj_info_t odd = sampleInfo();
    std::memcpy(odd.white, "pepe", sizeof("pepe"));
    std::memcpy(odd.black, "PE PE", sizeof("PE PE"));
    odd.link = 9;
    odd.result = NETCHESSZX_STJ_RESULT_WHITE;
    odd.reason = 9;
    check(SaveGameStore::write(infoPath, expected, odd) &&
              SaveGameStore::read(infoPath, &actual, &readInfo, nullptr) &&
              readInfo.white[0] == '\0' && readInfo.black[0] == '\0' &&
              readInfo.link == NETCHESSZX_STJ_LINK_UNKNOWN &&
              readInfo.result == NETCHESSZX_STJ_RESULT_NONE &&
              readInfo.reason == NETCHESSZX_STJ_REASON_NONE &&
              readInfo.date == odd.date && readInfo.time == odd.time,
          "unwritable INFO values become unknown");
    const QString legacyPath = writeBytes(temporary, "legacy.stj", savedBytes.mid(16, 60));
    check(SaveGameStore::read(legacyPath, &actual) &&
              std::memcmp(&actual, &expected, sizeof(actual)) == 0,
          "retain legacy snapshot loading");
    check(!SaveGameStore::read(temporary.filePath(QStringLiteral("missing.stj")),
                               &actual),
          "reject missing save");
    check(!SaveGameStore::read(path, nullptr), "reject null output");

    QVector<SaveSlotEntry> entries = SaveGameStore::scanSlots(temporary.path());
    check(entries.size() == SaveGameStore::kSlotCount && entries[0].used &&
              entries[0].baseName == base &&
              entries[0].fileName == base + QStringLiteral(".stj"),
          "scan slot");

    check(SaveGameStore::remove(path) && !QFile::exists(path),
          "remove dated slot save");
    const QString zeroStampPath = temporary.filePath(
        QStringLiteral("01000000.STJ"));
    QFile zeroStamp(zeroStampPath);
    check(zeroStamp.open(QIODevice::WriteOnly), "write zero stamp save");
    zeroStamp.close();
    QFile partialZeroStamp(temporary.filePath(
        QStringLiteral("02010000.STJ")));
    check(partialZeroStamp.open(QIODevice::WriteOnly),
          "write partial zero stamp save");
    partialZeroStamp.close();
    entries = SaveGameStore::scanSlots(temporary.path());
    check(entries[0].used &&
              entries[0].baseName == QStringLiteral("01000000") &&
              entries[0].when ==
                  QDateTime(QDate(2020, 1, 1), QTime(0, 0)),
          "scan exact zero stamp");
    check(!entries[1].used, "reject partial zero stamp");

    const QString mixedName = QStringLiteral("0267m905.STJ");
    const QString mixedPath = temporary.filePath(mixedName);
    check(SaveGameStore::write(mixedPath, expected), "write mixed-case slot");
    entries = SaveGameStore::scanSlots(temporary.path());
    check(entries[1].used &&
              entries[1].baseName == QStringLiteral("0267M905") &&
              entries[1].fileName == mixedName,
          "preserve enumerated mixed-case file name");
    check(SaveGameStore::read(SaveGameStore::slotFilePath(
              temporary.path(), entries[1].fileName), &actual),
          "read enumerated mixed-case slot");
    QFile duplicate(temporary.filePath(QStringLiteral("0267M906.stj")));
    check(duplicate.open(QIODevice::WriteOnly), "write duplicate slot");
    duplicate.close();
    entries = SaveGameStore::scanSlots(temporary.path());
    check(entries[1].duplicate &&
              QFile::exists(SaveGameStore::slotFilePath(
                  temporary.path(), entries[1].fileName)),
          "duplicate slot retains an operable enumerated path");

    QFile corrupt(temporary.filePath(QStringLiteral("corrupt.stj")));
    check(corrupt.open(QIODevice::WriteOnly) && corrupt.write("bad") == 3,
          "write corrupt save");
    corrupt.close();
    check(!SaveGameStore::read(corrupt.fileName(), &actual),
          "reject corrupt save");

    QFile oversized(temporary.filePath(QStringLiteral("oversized.stj")));
    const QByteArray oversizedData(
        static_cast<int>(NETCHESSZX_SAVE_WIRE_B64_SIZE) + 1, 'x');
    check(oversized.open(QIODevice::WriteOnly) &&
              oversized.write(oversizedData) == oversizedData.size(),
          "write oversized save");
    oversized.close();
    check(!SaveGameStore::read(oversized.fileName(), &actual),
          "reject oversized save");

    QFile invalidBase64(
        temporary.filePath(QStringLiteral("invalid-base64.stj")));
    const QByteArray invalidBase64Data(
        static_cast<int>(NETCHESSZX_SAVE_WIRE_B64_SIZE), '!');
    check(invalidBase64.open(QIODevice::WriteOnly) &&
              invalidBase64.write(invalidBase64Data) == invalidBase64Data.size(),
          "write invalid base64 save");
    invalidBase64.close();
    check(!SaveGameStore::read(invalidBase64.fileName(), &actual),
          "reject invalid base64 save");

    uint8_t invalidWire[NETCHESSZX_SAVE_WIRE_SIZE] = {};
    char invalidPayload[NETCHESSZX_SAVE_WIRE_B64_SIZE] = {};
    check(netchesszx_save_wire_pack(invalidWire, sizeof(invalidWire), &expected) ==
              NETCHESSZX_SAVE_OK,
          "pack invalid semantic seed");
    invalidWire[37] = 100u;
    invalidWire[44] = crc8(invalidWire, 44u);
    check(netchesszx_save_wire_b64_encode(invalidPayload, sizeof(invalidPayload),
                                         invalidWire, sizeof(invalidWire)) ==
              NETCHESSZX_SAVE_OK,
          "encode semantically invalid save");
    QFile invalidSemantic(
        temporary.filePath(QStringLiteral("invalid-semantic.stj")));
    check(invalidSemantic.open(QIODevice::WriteOnly) &&
              invalidSemantic.write(invalidPayload, sizeof(invalidPayload)) ==
                  static_cast<qint64>(sizeof(invalidPayload)),
          "write semantically invalid save");
    invalidSemantic.close();
    check(!SaveGameStore::read(invalidSemantic.fileName(), &actual),
          "reject semantically invalid save");

    const QString stjPath = writeBytes(temporary, "native.stj", stj1(expected, {}));
    const QString trailingBytePath = writeBytes(
        temporary, "trailing.stj", stj1(expected, {}) + '\0');
    const uint16_t crcDeListaVacia = netchesszx_crc16_ccitt(0xffff, nullptr, 0);
    const QString badBodyCrcPath = writeBytes(
        temporary, "bad-body-crc.stj", stj1(expected, {0x0000}, crcDeListaVacia));
    QByteArray badMagic = stj1(expected, {});
    std::memcpy(badMagic.data(), "STJ2", 4);
    const QString badMagicPath = writeBytes(temporary, "bad-magic.stj", badMagic);
    const QString oneMiBPlusPath = writeBytes(
        temporary, "one-mib-plus.stj",
        QByteArray(static_cast<int>(GameReview::kMaxFileBytes + 1), '\0'));
    std::memset(&actual, 0, sizeof(actual));
    check(SaveGameStore::read(stjPath, &actual) &&
              std::memcmp(&actual, &expected, sizeof(actual)) == 0,
          "read STJ1 snapshot");
    check(!SaveGameStore::read(trailingBytePath, &actual),
          "reject STJ1 with trailing byte");
    check(!SaveGameStore::read(badBodyCrcPath, &actual), "reject STJ1 body CRC");
    check(!SaveGameStore::read(badMagicPath, &actual), "reject STJ1 bad header");
    check(!SaveGameStore::read(oneMiBPlusPath, &actual),
          "reject file over 1 MiB");
    QString stjError;
    netchesszx_review_header_t stjParsed;
    check(!GameReview::stjHeader(stj1(expected, {}) + '\0', &stjParsed, &stjError) &&
              stjError == QStringLiteral("STJ1 record count does not match exact file size."),
          "shared STJ1 gate reports size mismatch");
    check(!GameReview::stjHeader(stj1(expected, {0x0000}, crcDeListaVacia), &stjParsed,
                                 &stjError) &&
              stjError == QStringLiteral("STJ1 body CRC mismatch."),
          "shared STJ1 gate reports body CRC");
    // A control record other than UNDO_ONE: valid size and CRC, bad form.
    const QByteArray badRecord = stj1(expected, {0x8001});
    const QString badRecordPath = writeBytes(temporary, "bad-record.stj", badRecord);
    check(!SaveGameStore::read(badRecordPath, &actual), "reject STJ1 bad record");
    check(!GameReview::stjHeader(badRecord, &stjParsed, &stjError) &&
              stjError == QStringLiteral("Invalid STJ1 record 1."),
          "shared STJ1 gate reports bad record");
    check(!GameReview::stjHeader(badMagic, &stjParsed, &stjError) &&
              stjError == QStringLiteral("Invalid STJ header (-3).") &&
              !GameReview::isNewerVersionError(stjError),
          "shared STJ gate reports a magic/version mismatch as a bad header");
    // STJ1 has no notes: a note word is a bad record there.
    check(!GameReview::stjHeader(stj1(expected, noteWords("")), &stjParsed, &stjError) &&
              stjError == QStringLiteral("Invalid STJ1 record 1."),
          "STJ1 rejects note words");

    // STJ2 read by the shared gate and by the store.
    netchesszx_stj_info_t noted = sampleInfo();
    noted.notes = 2;
    QVector<uint16_t> notedWords = noteWords("OPENING");
    notedWords += 0x0000u;
    notedWords += noteWords("");
    const QByteArray stj2 = stjFile(expected, notedWords, &noted);
    stjError.clear();
    check(GameReview::stjHeader(stj2, &stjParsed, &stjError) && stjError.isEmpty() &&
              stjParsed.version == NETCHESSZX_STJ_VERSION2 &&
              stjParsed.header_size == NETCHESSZX_STJ2_HEADER_SIZE &&
              stjParsed.record_count == notedWords.size(),
          "shared gate accepts STJ2 with notes");
    const QString stj2Path = writeBytes(temporary, "notes.stj", stj2);
    check(SaveGameStore::read(stj2Path, &actual, &readInfo, &readError) &&
              sameInfo(readInfo, noted) &&
              std::memcmp(&actual, &expected, sizeof(actual)) == 0,
          "store reads STJ2 snapshot and INFO");
    const netchesszx_stj_info_t plain = sampleInfo();
    check(GameReview::stjHeader(stjFile(expected, {}, &plain), &stjParsed, &stjError),
          "shared gate accepts STJ2 without words");

    // INFO.NOTES is the writer's cap counter (a cold resume restarts it),
    // not a checksum of the body.
    netchesszx_stj_info_t wrongCount = noted;
    wrongCount.notes = 1;
    check(GameReview::stjHeader(stjFile(expected, notedWords, &wrongCount), &stjParsed,
                                &stjError),
          "STJ2 INFO.NOTES is only a hint");
    QVector<uint16_t> cutNote = noteWords("ABC");
    cutNote.removeLast();
    netchesszx_stj_info_t oneNote = sampleInfo();
    oneNote.notes = 1;
    check(!GameReview::stjHeader(stjFile(expected, cutNote, &oneNote), &stjParsed,
                                 &stjError) &&
              stjError == QStringLiteral("STJ2 ends inside a note."),
          "STJ2 note cut short at the end of the body");
    cutNote += 0x0000u;
    check(!GameReview::stjHeader(stjFile(expected, cutNote, &oneNote), &stjParsed,
                                 &stjError) &&
              stjError == QStringLiteral("Invalid STJ2 record 3."),
          "STJ2 move inside a note");
    check(!GameReview::stjHeader(stjFile(expected,
                                         {static_cast<uint16_t>(
                                             NETCHESSZX_JOURNAL_NOTE_TEXT('A', 'B'))},
                                         &noted),
                                 &stjParsed, &stjError) &&
              stjError == QStringLiteral("Invalid STJ2 record 1."),
          "STJ2 text word outside a note");
    check(!GameReview::stjHeader(stjFile(expected, {0x8001u}, &noted), &stjParsed,
                                 &stjError) &&
              stjError == QStringLiteral("Invalid STJ2 record 1."),
          "STJ2 unknown control word");
    check(!GameReview::stjHeader(stjFile(expected, noteWords("THIRTY-THREE CHARACTERS OF TEXT!!"),
                                         &oneNote),
                                 &stjParsed, &stjError) &&
              stjError == QStringLiteral("Invalid STJ2 record 1."),
          "STJ2 note longer than 32 characters");
    check(!GameReview::stjHeader(stjFile(expected, notedWords, &noted, 0x1234),
                                 &stjParsed, &stjError) &&
              stjError == QStringLiteral("STJ2 body CRC mismatch."),
          "STJ2 body CRC");
    check(!GameReview::stjHeader(stj2 + '\0', &stjParsed, &stjError) &&
              stjError == QStringLiteral("STJ2 record count does not match exact file size."),
          "STJ2 trailing byte");
    check(!GameReview::stjHeader(stj2.left(NETCHESSZX_STJ2_HEADER_SIZE - 1), &stjParsed,
                                 &stjError) &&
              stjError == QStringLiteral("Invalid STJ header (-2)."),
          "STJ2 header cut short");
    QByteArray badInfoCrc = stj2;
    badInfoCrc[100] = static_cast<char>(badInfoCrc[100] ^ 1);
    check(!GameReview::stjHeader(badInfoCrc, &stjParsed, &stjError) &&
              stjError == QStringLiteral("Invalid STJ header (-5)."),
          "STJ2 header CRC covers INFO");
    const QString badInfoCrcPath = writeBytes(temporary, "bad-info-crc.stj", badInfoCrc);
    readError.clear();
    check(!SaveGameStore::read(badInfoCrcPath, &actual, &readInfo, &readError) &&
              readError == QStringLiteral("Invalid STJ header (-5).") &&
              !GameReview::isNewerVersionError(readError),
          "store reports a corrupt STJ2");

    // A newer version is its own error, before any size or CRC check.
    QByteArray newer = stj2;
    newer[3] = '3';
    newer[4] = 3;
    check(!GameReview::stjHeader(newer, &stjParsed, &stjError) &&
              GameReview::isNewerVersionError(stjError) &&
              stjError.contains(QStringLiteral("(3)")),
          "shared gate reports a newer STJ version");
    const QString newerPath = writeBytes(temporary, "newer.stj", newer.left(20));
    check(!SaveGameStore::read(newerPath, &actual, &readInfo, &readError) &&
              GameReview::isNewerVersionError(readError),
          "store reports a newer STJ version");

    // INFO RESULT and REASON from the desktop's game-over events.
    uint8_t result = 0xff;
    uint8_t reason = 0xff;
    check(SaveGameStore::resultForEvent(QStringLiteral(NETCHESSZX_UI_EVENT_CHECKMATE_WON),
                                        true, &result, &reason) &&
              result == NETCHESSZX_STJ_RESULT_WHITE &&
              reason == NETCHESSZX_STJ_REASON_CHECKMATE,
          "PC white wins by checkmate");
    check(SaveGameStore::resultForEvent(QStringLiteral(NETCHESSZX_UI_EVENT_CHECKMATE_WON),
                                        false, &result, &reason) &&
              result == NETCHESSZX_STJ_RESULT_BLACK,
          "PC black wins by checkmate");
    check(SaveGameStore::resultForEvent(QStringLiteral(NETCHESSZX_UI_EVENT_RESIGNATION_LOST),
                                        true, &result, &reason) &&
              result == NETCHESSZX_STJ_RESULT_BLACK &&
              reason == NETCHESSZX_STJ_REASON_RESIGNATION,
          "PC white resigns");
    check(SaveGameStore::resultForEvent(QStringLiteral(NETCHESSZX_UI_EVENT_RESIGNATION_WON),
                                        false, &result, &reason) &&
              result == NETCHESSZX_STJ_RESULT_BLACK &&
              reason == NETCHESSZX_STJ_REASON_RESIGNATION,
          "PC black wins by resignation");
    check(SaveGameStore::resultForEvent(QStringLiteral(NETCHESSZX_UI_EVENT_STALEMATE),
                                        true, &result, &reason) &&
              result == NETCHESSZX_STJ_RESULT_DRAW &&
              reason == NETCHESSZX_STJ_REASON_STALEMATE,
          "stalemate");
    check(SaveGameStore::resultForEvent(QStringLiteral(NETCHESSZX_UI_EVENT_DRAW_AGREED),
                                        false, &result, &reason) &&
              result == NETCHESSZX_STJ_RESULT_DRAW &&
              reason == NETCHESSZX_STJ_REASON_DRAW_AGREED,
          "draw agreed");
    result = reason = 0xff;
    check(!SaveGameStore::resultForEvent(QStringLiteral("OPPONENT LEFT"), true, &result,
                                         &reason) &&
              result == 0xff && reason == 0xff,
          "other events leave the result alone");

    uint16_t fatDate = 1;
    uint16_t fatTime = 1;
    SaveGameStore::fatStamp(QDateTime(QDate(2026, 7, 22), QTime(9, 5, 31)), &fatDate,
                            &fatTime);
    check(fatDate == NETCHESSZX_STJ_FAT_DATE(2026, 7, 22) &&
              fatTime == NETCHESSZX_STJ_FAT_TIME(9, 5, 31) && fatTime == 0x48afu,
          "FAT stamp");
    SaveGameStore::fatStamp(QDateTime(QDate(1979, 12, 31), QTime(23, 59)), &fatDate,
                            &fatTime);
    check(fatDate == 0 && fatTime == 0, "FAT stamp before 1980 is unknown");

    check(SaveGameStore::remove(zeroStampPath) && !QFile::exists(zeroStampPath),
          "remove zero stamp save");

    if (failures != 0) {
        return 1;
    }
    std::printf("save game store tests ok\n");
    return 0;
}
