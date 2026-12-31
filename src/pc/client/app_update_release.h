#ifndef SHATRANJ_APP_UPDATE_RELEASE_H
#define SHATRANJ_APP_UPDATE_RELEASE_H

#include <QByteArray>
#include <QString>
#include <QStringList>
#include <QUrl>

// Release metadata for the Desktop Qt application update check and
// SHA-256-verified installer download (GitHub latest release API).
struct AppUpdateRelease {
    QString version;
    QString tag;
    QUrl releaseUrl;
    bool canDownload = false;
    QString assetName;
    QUrl assetUrl;
    QByteArray assetSha256; // 64-char lowercase hex from release asset "digest"
    qint64 assetSize = 0;
};

namespace AppUpdate {

constexpr const char *kLatestUrl =
    "https://api.github.com/repos/IgnacioMonge/shatranj/releases/latest";
constexpr const char *kReleasesPageUrl =
    "https://github.com/IgnacioMonge/shatranj/releases/latest";
constexpr qint64 kMaxAssetBytes = 256LL * 1024 * 1024;

enum class ParseResult {
    UpdateAvailable,
    UpToDate,
    Invalid
};

// Restrict update URLs to verified HTTPS GitHub endpoints (or loopback HTTP/HTTPS
// only when explicitly enabled by unit tests). Rejects URLs carrying userInfo.
bool isAllowedUrl(const QUrl &url, bool allowApi, bool allowLocalhost = false);

// Reject unsafe path traversal or special directory segments in asset names.
bool safeAssetName(const QString &name);

// Candidate release asset filename suffixes in preference order for os/cpu.
QStringList platformAssetSuffixes(const QString &os, const QString &cpu,
                                  const QString &buildCpu);

// Parse GitHub /releases/latest JSON, compare remote version against currentVersion,
// and select a SHA-256-verified matching asset when available.
ParseResult parseLatestRelease(const QByteArray &releaseJson,
                                 const QString &currentVersion,
                                 const QStringList &assetSuffixes,
                                 AppUpdateRelease *out,
                                 bool allowLocalhost = false);

} // namespace AppUpdate

#endif // SHATRANJ_APP_UPDATE_RELEASE_H
