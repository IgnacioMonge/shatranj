#ifndef STOCKFISH_RELEASE_H
#define STOCKFISH_RELEASE_H

#include <QByteArray>
#include <QString>
#include <QStringList>
#include <QUrl>

// Pure helpers for the on-demand Stockfish download (GitHub latest release).
struct StockfishAsset {
    QString tag;
    QString name;
    QUrl url;
    QByteArray sha256; // lowercase hex from the release "digest" field
    qint64 size = 0;
};

namespace StockfishRelease {

constexpr const char *kLatestUrl =
    "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest";
constexpr qint64 kMaxArchiveBytes = 256LL * 1024 * 1024;

// Asset name prefixes in preference order, e.g. "stockfish-windows-x86-64".
QStringList platformPrefixes(const QString &os, const QString &cpu, const QString &buildCpu);
// HTTPS on a GitHub download host and without credentials; allowApi also
// admits the API host.
bool isAllowedUrl(const QUrl &url, bool allowApi);
// Release tag and asset name become file names under the engines root.
bool safePathComponent(const QString &name);
bool pickAsset(const QByteArray &releaseJson, const QStringList &prefixes, StockfishAsset *out);
// Fallback when the API refuses the release query (it allows 60 unauthenticated
// requests an hour per public IP): a known release with its published digests.
// Release downloads are not under that limit.
bool pickPinned(const QStringList &prefixes, StockfishAsset *out);
// The engine is the largest executable named stockfish* in the unpacked tree.
QString findBinary(const QString &dir);
QString findInstalledBinary(const QString &root);
// Moves the unpacked tree to root/tag, keeping the previous engine until that
// rename succeeds; then removes every other directory under root.
bool adoptUnpacked(const QString &root, const QString &unpackDir, const QString &tag);

} // namespace StockfishRelease

#endif // STOCKFISH_RELEASE_H
