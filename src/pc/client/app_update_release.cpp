#include "app_update_release.h"

extern "C" {
#include "common/update/update_manifest.h"
}

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>
#include <QRegularExpression>

namespace AppUpdate {

bool isAllowedUrl(const QUrl &url, bool allowApi, bool allowLocalhost)
{
    if (!url.isValid() || !url.userInfo().isEmpty()) {
        return false;
    }
    const QString scheme = url.scheme().toLower();
    const QString host = url.host().toLower();
    if (allowLocalhost &&
        (scheme == QLatin1String("http") || scheme == QLatin1String("https")) &&
        (host == QLatin1String("127.0.0.1") || host == QLatin1String("localhost") ||
         host == QLatin1String("::1"))) {
        return true;
    }
    if (scheme != QLatin1String("https")) {
        return false;
    }
    if (host == QLatin1String("github.com")) {
        return true;
    }
    if (allowApi && host == QLatin1String("api.github.com")) {
        return true;
    }
    constexpr char kUserContent[] = ".githubusercontent.com";
    return host.endsWith(QLatin1String(kUserContent)) &&
           host.size() > static_cast<qsizetype>(sizeof(kUserContent) - 1);
}

bool safeAssetName(const QString &name)
{
    // \A...\z matches exact whole string without accepting a trailing newline.
    static const QRegularExpression pattern(
        QStringLiteral("\\A[A-Za-z0-9][A-Za-z0-9._-]*\\z"));
    return pattern.match(name).hasMatch() &&
           !name.endsWith(QLatin1Char('.')) &&
           !name.contains(QStringLiteral(".."));
}

QStringList platformAssetSuffixes(const QString &os, const QString &cpu,
                                  const QString &buildCpu)
{
    QStringList suffixes;
    const QString normOs = os.toLower();
    if (normOs == QLatin1String("windows")) {
        if (cpu == QLatin1String("x86_64") || buildCpu == QLatin1String("x86_64")) {
            suffixes << QStringLiteral("-Windows-x86_64.zip");
        }
        return suffixes;
    }
    if (normOs == QLatin1String("linux")) {
        if (cpu == QLatin1String("x86_64") || buildCpu == QLatin1String("x86_64")) {
            suffixes << QStringLiteral("-Linux-x86_64.AppImage");
        }
        return suffixes;
    }
    if (normOs == QLatin1String("macos")) {
        for (const QString &arch : { cpu, buildCpu }) {
            QString suffix;
            if (arch == QLatin1String("arm64")) {
                suffix = QStringLiteral("-macOS-arm64.zip");
            } else if (arch == QLatin1String("x86_64")) {
                suffix = QStringLiteral("-macOS-x86_64.zip");
            }
            if (!suffix.isEmpty() && !suffixes.contains(suffix)) {
                suffixes << suffix;
            }
        }
    }
    return suffixes;
}

ParseResult parseLatestRelease(const QByteArray &releaseJson,
                                 const QString &currentVersion,
                                 const QStringList &assetSuffixes,
                                 AppUpdateRelease *out,
                                 bool allowLocalhost)
{
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(releaseJson, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) {
        return ParseResult::Invalid;
    }
    const QJsonObject release = doc.object();
    if (release.value(QStringLiteral("draft")).toBool() ||
        release.value(QStringLiteral("prerelease")).toBool()) {
        return ParseResult::UpToDate;
    }

    const QString tag = release.value(QStringLiteral("tag_name")).toString().trimmed();
    if (tag.isEmpty()) {
        return ParseResult::Invalid;
    }
    QString version = tag;
    if (version.startsWith(QLatin1Char('v')) || version.startsWith(QLatin1Char('V'))) {
        version = version.mid(1);
    }

    const QByteArray curBytes = currentVersion.toUtf8();
    const QByteArray remBytes = version.toUtf8();
    shatranj_version_t parsedRemote = {};
    if (!shatranj_version_parse(remBytes.constData(), &parsedRemote) ||
        parsedRemote.is_dev != 0u) {
        return ParseResult::Invalid;
    }
    if (!shatranj_version_is_newer(curBytes.constData(), remBytes.constData())) {
        return ParseResult::UpToDate;
    }

    AppUpdateRelease result;
    result.version = version;
    result.tag = tag;
    const QUrl htmlUrl(release.value(QStringLiteral("html_url")).toString());
    result.releaseUrl = isAllowedUrl(htmlUrl, false, allowLocalhost)
                            ? htmlUrl
                            : QUrl(QString::fromLatin1(kReleasesPageUrl));
    result.canDownload = false;

    const QJsonArray assets = release.value(QStringLiteral("assets")).toArray();
    for (const QString &suffix : assetSuffixes) {
        if (suffix.isEmpty()) continue;
        for (const QJsonValue &val : assets) {
            const QJsonObject asset = val.toObject();
            const QString name = asset.value(QStringLiteral("name")).toString();
            const QString digest = asset.value(QStringLiteral("digest")).toString();
            if (!name.endsWith(suffix) || !safeAssetName(name) ||
                !digest.startsWith(QStringLiteral("sha256:"))) {
                continue;
            }
            const QByteArray sha256 = digest.mid(7).toLatin1().toLower();
            const qint64 size = asset.value(QStringLiteral("size")).toInteger();
            const QUrl url(asset.value(QStringLiteral("browser_download_url")).toString());
            if (sha256.size() != 64 ||
                QByteArray::fromHex(sha256).toHex() != sha256 ||
                size <= 0 || size > kMaxAssetBytes ||
                !isAllowedUrl(url, false, allowLocalhost)) {
                continue;
            }
            result.canDownload = true;
            result.assetName = name;
            result.assetUrl = url;
            result.assetSha256 = sha256;
            result.assetSize = size;
            break;
        }
        if (result.canDownload) break;
    }

    if (out != nullptr) {
        *out = result;
    }
    return ParseResult::UpdateAvailable;
}

} // namespace AppUpdate
