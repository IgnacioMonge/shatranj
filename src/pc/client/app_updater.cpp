#include "app_updater.h"

#include <QDir>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSysInfo>

using AppUpdate::isAllowedUrl;
using AppUpdate::kMaxAssetBytes;

namespace {

constexpr qint64 kMaxReleaseJsonBytes = 2 * 1024 * 1024;
constexpr int kCheckTimeoutMs = 10000;
constexpr int kDownloadTimeoutMs = 30000;

QString hostOs()
{
#if defined(Q_OS_WIN)
    return QStringLiteral("windows");
#elif defined(Q_OS_MACOS)
    return QStringLiteral("macos");
#else
    return QStringLiteral("linux");
#endif
}

QNetworkRequest releaseRequest(const QUrl &url, const QString &currentVersion,
                               bool apiRequest, int timeoutMs)
{
    QNetworkRequest request(url);
    request.setHeader(QNetworkRequest::UserAgentHeader,
                      QStringLiteral("Shatranj/%1").arg(currentVersion));
    if (apiRequest) {
        request.setRawHeader("Accept", "application/vnd.github+json");
    }
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute,
                         QNetworkRequest::UserVerifiedRedirectPolicy);
    request.setTransferTimeout(timeoutMs);
    return request;
}

} // namespace

AppUpdater::AppUpdater(QString currentVersion, QObject *parent)
    : QObject(parent), currentVersion_(std::move(currentVersion))
{
}

AppUpdater::~AppUpdater()
{
    cancel();
}

bool AppUpdater::isBusy() const
{
    return mode_ != Mode::Idle;
}

void AppUpdater::setLatestUrlForTest(const QUrl &url)
{
    latestUrlOverride_ = url;
}

void AppUpdater::setAllowLocalhostForTest(bool allow)
{
    allowLocalhost_ = allow;
}

void AppUpdater::setPlatformForTest(const QString &os, const QString &cpu,
                                    const QString &buildCpu)
{
    osOverride_ = os;
    cpuOverride_ = cpu;
    buildCpuOverride_ = buildCpu;
}

void AppUpdater::cancel()
{
    mode_ = Mode::Idle;
    releaseJson_.clear();
    downloadedBytes_ = 0;
    activeUserInitiated_ = false;
    if (reply_ != nullptr) {
        QNetworkReply *reply = reply_;
        reply_ = nullptr;
        QObject::disconnect(reply, nullptr, this, nullptr);
        reply->abort();
        reply->deleteLater();
    }
    if (saveFile_) {
        saveFile_->cancelWriting();
        saveFile_.reset();
    }
}

void AppUpdater::fail(const QString &error, bool userInitiated)
{
    cancel();
    if (onFailed) {
        onFailed(error, userInitiated);
    }
}

void AppUpdater::checkForUpdates(bool userInitiated)
{
    cancel();
    const QUrl latestUrl = latestUrlOverride_.isValid()
                               ? latestUrlOverride_
                               : QUrl(QString::fromLatin1(AppUpdate::kLatestUrl));
    if (!isAllowedUrl(latestUrl, true, allowLocalhost_)) {
        fail(QStringLiteral("Update check URL is not allowed"), userInitiated);
        return;
    }

    mode_ = Mode::Checking;
    activeUserInitiated_ = userInitiated;
    QNetworkReply *const reply = net_.get(
        releaseRequest(latestUrl, currentVersion_, true, kCheckTimeoutMs));
    reply_ = reply;

    QObject::connect(reply, &QNetworkReply::redirected, this,
                     [this, reply](const QUrl &target) {
        if (reply != reply_) return;
        const QUrl resolved = target.isRelative() ? reply->url().resolved(target) : target;
        if (!isAllowedUrl(resolved, true, allowLocalhost_)) {
            fail(QStringLiteral("Blocked unsafe redirect to %1").arg(resolved.toString()),
                 activeUserInitiated_);
            return;
        }
        emit reply->redirectAllowed();
    });
    QObject::connect(reply, &QNetworkReply::readyRead, this, [this, reply]() {
        if (reply != reply_) return;
        const qint64 remaining = kMaxReleaseJsonBytes - releaseJson_.size();
        if (reply->bytesAvailable() > remaining) {
            fail(QStringLiteral("Release metadata exceeds size limit"),
                 activeUserInitiated_);
            return;
        }
        releaseJson_.append(reply->readAll());
        if (releaseJson_.size() > kMaxReleaseJsonBytes) {
            fail(QStringLiteral("Release metadata exceeds size limit"),
                 activeUserInitiated_);
        }
    });
    QObject::connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply == reply_) checkFinished();
    });
}

void AppUpdater::checkFinished()
{
    QNetworkReply *const reply = reply_;
    const bool userInitiated = activeUserInitiated_;
    reply_ = nullptr;
    reply->deleteLater();

    if (reply->error() != QNetworkReply::NoError) {
        const QString err = reply->errorString();
        cancel();
        if (onFailed) onFailed(err, userInitiated);
        return;
    }

    const QByteArray tail = reply->readAll();
    if (tail.size() > kMaxReleaseJsonBytes - releaseJson_.size()) {
        fail(QStringLiteral("Release metadata exceeds size limit"), userInitiated);
        return;
    }
    releaseJson_.append(tail);
    const QByteArray json = releaseJson_;
    cancel();

    const QString os = osOverride_.isEmpty() ? hostOs() : osOverride_;
    const QString cpu = cpuOverride_.isEmpty()
                            ? QSysInfo::currentCpuArchitecture()
                            : cpuOverride_;
    const QString buildCpu = buildCpuOverride_.isEmpty()
                                 ? QSysInfo::buildCpuArchitecture()
                                 : buildCpuOverride_;

    AppUpdateRelease parsed;
    const AppUpdate::ParseResult res = AppUpdate::parseLatestRelease(
        json, currentVersion_,
        AppUpdate::platformAssetSuffixes(os, cpu, buildCpu),
        &parsed, allowLocalhost_);

    if (res == AppUpdate::ParseResult::Invalid) {
        if (onFailed) {
            onFailed(QStringLiteral("Invalid release metadata"), userInitiated);
        }
        return;
    }
    if (res == AppUpdate::ParseResult::UpToDate) {
        if (onUpToDate) onUpToDate(userInitiated);
        return;
    }
    if (onUpdateAvailable) {
        onUpdateAvailable(parsed, userInitiated);
    }
}

void AppUpdater::downloadUpdate(const AppUpdateRelease &release, const QString &destDir)
{
    cancel();
    if (!release.canDownload ||
        !isAllowedUrl(release.assetUrl, false, allowLocalhost_) ||
        !AppUpdate::safeAssetName(release.assetName) ||
        release.assetSize <= 0 || release.assetSize > kMaxAssetBytes ||
        release.assetSha256.size() != 64 ||
        QByteArray::fromHex(release.assetSha256).toHex() != release.assetSha256) {
        fail(QStringLiteral("Invalid release asset metadata"), true);
        return;
    }

    QDir dir(destDir);
    if (destDir.isEmpty() || !dir.exists()) {
        fail(QStringLiteral("Destination folder does not exist"), true);
        return;
    }

    saveFile_.emplace(dir.absoluteFilePath(release.assetName));
    if (!saveFile_->open(QIODevice::WriteOnly)) {
        fail(saveFile_->errorString(), true);
        return;
    }

    mode_ = Mode::Downloading;
    activeRelease_ = release;
    activeUserInitiated_ = true;
    hash_.reset();
    downloadedBytes_ = 0;

    QNetworkReply *const reply = net_.get(
        releaseRequest(release.assetUrl, currentVersion_, false, kDownloadTimeoutMs));
    reply_ = reply;

    QObject::connect(reply, &QNetworkReply::redirected, this,
                     [this, reply](const QUrl &target) {
        if (reply != reply_) return;
        const QUrl resolved = target.isRelative() ? reply->url().resolved(target) : target;
        if (!isAllowedUrl(resolved, false, allowLocalhost_)) {
            fail(QStringLiteral("Blocked unsafe redirect to %1").arg(resolved.toString()),
                 true);
            return;
        }
        emit reply->redirectAllowed();
    });
    QObject::connect(reply, &QNetworkReply::readyRead, this, [this, reply]() {
        if (reply != reply_) return;
        const qint64 remaining = activeRelease_.assetSize - downloadedBytes_;
        if (reply->bytesAvailable() > remaining) {
            fail(QStringLiteral("Download exceeds expected size"), true);
            return;
        }
        const QByteArray chunk = reply->readAll();
        if (chunk.size() > activeRelease_.assetSize - downloadedBytes_) {
            fail(QStringLiteral("Download exceeds expected size"), true);
            return;
        }
        downloadedBytes_ += chunk.size();
        hash_.addData(chunk);
        if (saveFile_->write(chunk) != chunk.size() || !saveFile_->flush()) {
            fail(saveFile_->errorString(), true);
            return;
        }
        if (onDownloadProgress) {
            onDownloadProgress(downloadedBytes_, activeRelease_.assetSize);
        }
    });
    QObject::connect(reply, &QNetworkReply::downloadProgress, this,
                     [this, reply](qint64 received, qint64 total) {
        if (reply != reply_) return;
        if (received > activeRelease_.assetSize || total > kMaxAssetBytes) {
            fail(QStringLiteral("Download exceeds expected size"), true);
            return;
        }
    });
    QObject::connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply == reply_) downloadFinished();
    });
}

void AppUpdater::downloadFinished()
{
    QNetworkReply *const reply = reply_;
    reply_ = nullptr;
    reply->deleteLater();

    if (reply->error() != QNetworkReply::NoError) {
        fail(reply->errorString(), true);
        return;
    }

    const QByteArray tail = reply->readAll();
    if (tail.size() > activeRelease_.assetSize - downloadedBytes_) {
        fail(QStringLiteral("Download exceeds expected size"), true);
        return;
    }
    if (!tail.isEmpty()) {
        downloadedBytes_ += tail.size();
        hash_.addData(tail);
        if (saveFile_->write(tail) != tail.size()) {
            fail(saveFile_->errorString(), true);
            return;
        }
    }
    if (!saveFile_->flush()) {
        fail(saveFile_->errorString(), true);
        return;
    }

    if (downloadedBytes_ != activeRelease_.assetSize) {
        fail(QStringLiteral("Download size mismatch for %1")
                 .arg(activeRelease_.assetName),
             true);
        return;
    }
    if (hash_.result().toHex() != activeRelease_.assetSha256) {
        fail(QStringLiteral("SHA-256 verification failed for %1")
                 .arg(activeRelease_.assetName),
             true);
        return;
    }

    const QString finalPath = saveFile_->fileName();
    if (!saveFile_->commit()) {
        const QString err = saveFile_->errorString();
        fail(err.isEmpty() ? QStringLiteral("Cannot replace %1").arg(finalPath) : err, true);
        return;
    }
    saveFile_.reset();
    cancel();
    if (onDownloadVerified) {
        onDownloadVerified(finalPath);
    }
}
