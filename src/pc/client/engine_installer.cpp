#include "engine_installer.h"

#include <QDir>
#include <QFileInfo>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSignalBlocker>
#include <QStandardPaths>
#include <QSysInfo>

namespace {

constexpr qint64 kMaxReleaseJsonBytes = 2 * 1024 * 1024;
constexpr qint64 kMaxArchiveBytes = 256LL * 1024 * 1024;
constexpr int kTarTimeoutMs = 60000;

bool isAllowedHost(const QUrl &url, bool allowApi)
{
    if (!url.isValid() || url.scheme() != QStringLiteral("https") ||
        !url.userInfo().isEmpty()) {
        return false;
    }
    const QString host = url.host().toLower();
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

QString enginesRoot()
{
    return QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) +
           QStringLiteral("/engines");
}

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

QString tarProgram()
{
#if defined(Q_OS_WIN)
    // System32 bsdtar reads .zip; a GNU tar earlier on PATH would not.
    return qEnvironmentVariable("SystemRoot", QStringLiteral("C:\\Windows")) +
           QStringLiteral("\\System32\\tar.exe");
#else
    if (QFileInfo::exists(QStringLiteral("/usr/bin/tar"))) {
        return QStringLiteral("/usr/bin/tar");
    }
    if (QFileInfo::exists(QStringLiteral("/bin/tar"))) {
        return QStringLiteral("/bin/tar");
    }
    return QStringLiteral("/usr/bin/tar");
#endif
}

QNetworkRequest githubRequest(const QUrl &url)
{
    QNetworkRequest request(url);
    request.setHeader(QNetworkRequest::UserAgentHeader, QStringLiteral("shatranj-client"));
    // A stalled transfer aborts as a network error and reaches onFailed.
    request.setTransferTimeout(30000);
    return request;
}

} // namespace

EngineInstaller::EngineInstaller(QObject *parent)
    : QObject(parent), installLock_(enginesRoot() + QStringLiteral(".lock"))
{
    installLock_.setStaleLockTime(0);
    tarTimer_.setSingleShot(true);
    tarTimer_.setInterval(kTarTimeoutMs);
    QObject::connect(&tarTimer_, &QTimer::timeout, this, [this]() {
        if (extracting_) {
            fail(QStringLiteral("timed out unpacking %1").arg(asset_.name));
        }
    });
    QObject::connect(&tar_, &QProcess::finished, this,
                     [this](int exitCode, QProcess::ExitStatus status) { extractFinished(exitCode, status); });
    QObject::connect(&tar_, &QProcess::errorOccurred, this,
                     [this](QProcess::ProcessError error) {
        if (extracting_ && error == QProcess::FailedToStart) {
            fail(QStringLiteral("cannot run %1").arg(tarProgram()));
        }
    });
}

EngineInstaller::~EngineInstaller()
{
    cancel();
    if (tar_.state() != QProcess::NotRunning) {
        tar_.waitForFinished(-1);
        cleanupStagedFiles();
    }
}

void EngineInstaller::setLatestUrlForTest(const QUrl &url)
{
    latestUrlOverride_ = url;
}

QString EngineInstaller::installedBinary()
{
    return StockfishRelease::findInstalledBinary(enginesRoot());
}

QString EngineInstaller::installedTag()
{
    const QString binary = installedBinary();
    if (binary.isEmpty()) {
        return QString();
    }
    const QString relative = QDir(enginesRoot()).relativeFilePath(binary);
    return relative.section(QLatin1Char('/'), 0, 0);
}

bool EngineInstaller::isManaged(const QString &binaryPath)
{
    return !binaryPath.isEmpty() &&
           QFileInfo(binaryPath).absoluteFilePath().startsWith(
               QDir(enginesRoot()).absolutePath() + QLatin1Char('/'));
}

bool EngineInstaller::uninstall()
{
    QLockFile lock(enginesRoot() + QStringLiteral(".lock"));
    lock.setStaleLockTime(0);
    return lock.tryLock() && QDir(enginesRoot()).removeRecursively();
}

void EngineInstaller::checkLatest()
{
    cancel();
    const QUrl latestUrl = latestUrlOverride_.isValid()
                               ? latestUrlOverride_
                               : QUrl(QString::fromLatin1(StockfishRelease::kLatestUrl));
    QNetworkReply *const reply = net_.get(githubRequest(latestUrl));
    reply_ = reply;
    QObject::connect(reply, &QNetworkReply::redirected, this,
                     [this, reply](const QUrl &target) {
        if (reply != reply_) return;
        if (!isAllowedHost(target, true)) {
            fail(QStringLiteral("blocked unsafe redirect to %1").arg(target.toString()));
        }
    });
    QObject::connect(reply, &QNetworkReply::readyRead, this, [this, reply]() {
        if (reply != reply_) return;
        const qint64 remaining = kMaxReleaseJsonBytes - releaseJson_.size();
        if (reply->bytesAvailable() > remaining) {
            fail(QStringLiteral("release metadata exceeds size limit"));
            return;
        }
        releaseJson_.append(reply->readAll());
        if (releaseJson_.size() > kMaxReleaseJsonBytes) {
            fail(QStringLiteral("release metadata exceeds size limit"));
        }
    });
    QObject::connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply != reply_) return;
        reply_ = nullptr;
        reply->deleteLater();
        StockfishAsset asset;
        const QStringList prefixes = StockfishRelease::platformPrefixes(
            hostOs(), QSysInfo::currentCpuArchitecture(), QSysInfo::buildCpuArchitecture());
        if (reply->error() != QNetworkReply::NoError) {
            // Only fall back to the pinned release on GitHub API rate-limit responses.
            const int httpStatus =
                reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
            if ((httpStatus != 403 && httpStatus != 429) ||
                !StockfishRelease::pickPinned(prefixes, &asset)) {
                fail(reply->errorString());
                return;
            }
        } else {
            const QByteArray tail = reply->readAll();
            if (releaseJson_.size() + tail.size() > kMaxReleaseJsonBytes) {
                fail(QStringLiteral("release metadata exceeds size limit"));
                return;
            }
            releaseJson_.append(tail);
            if (!StockfishRelease::pickAsset(releaseJson_, prefixes, &asset)) {
                fail(QStringLiteral("no verified Stockfish build for %1").arg(prefixes.join(", ")));
                return;
            }
        }
        releaseJson_.clear();
        if (onReleaseFound) onReleaseFound(asset);
    });
}

void EngineInstaller::install(const StockfishAsset &asset)
{
    cancel();
    asset_ = asset;
    if (!isAllowedHost(asset.url, false) ||
        asset.size <= 0 || asset.size > kMaxArchiveBytes ||
        !StockfishRelease::safePathComponent(asset.tag) ||
        !StockfishRelease::safePathComponent(asset.name)) {
        fail(QStringLiteral("invalid Stockfish asset metadata"));
        return;
    }
    if (tar_.state() != QProcess::NotRunning ||
        !QDir().mkpath(enginesRoot()) || !installLock_.tryLock()) {
        fail(QStringLiteral("cannot lock the Stockfish installation directory"));
        return;
    }
    archive_.setFileName(enginesRoot() + QLatin1Char('/') + asset.name);
    if (!archive_.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        const QString error = archive_.errorString();
        archive_.setFileName(QString());
        fail(error);
        return;
    }
    hash_.reset();
    downloadedBytes_ = 0;
    QNetworkReply *const reply = net_.get(githubRequest(asset.url));
    reply_ = reply;
    QObject::connect(reply, &QNetworkReply::redirected, this,
                     [this, reply](const QUrl &target) {
        if (reply != reply_) return;
        if (!isAllowedHost(target, false)) {
            fail(QStringLiteral("blocked unsafe redirect to %1").arg(target.toString()));
        }
    });
    QObject::connect(reply, &QNetworkReply::readyRead, this, [this, reply]() {
        if (reply != reply_) return;
        const qint64 available = reply->bytesAvailable();
        if (available > kMaxArchiveBytes - downloadedBytes_) {
            fail(QStringLiteral("Stockfish download exceeds size limit"));
            return;
        }
        const QByteArray chunk = reply->readAll();
        downloadedBytes_ += chunk.size();
        if (downloadedBytes_ > kMaxArchiveBytes) {
            fail(QStringLiteral("Stockfish download exceeds size limit"));
            return;
        }
        hash_.addData(chunk);
        if (archive_.write(chunk) != chunk.size()) {
            fail(archive_.errorString());
        }
    });
    QObject::connect(reply, &QNetworkReply::downloadProgress, this,
                     [this, reply](qint64 received, qint64 total) {
        if (reply != reply_) return;
        if (received > kMaxArchiveBytes || total > kMaxArchiveBytes) {
            fail(QStringLiteral("Stockfish download exceeds size limit"));
            return;
        }
        if (onProgress) onProgress(received, total > 0 ? total : asset_.size);
    });
    QObject::connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        if (reply == reply_) downloadFinished();
    });
}

void EngineInstaller::cleanupStagedFiles()
{
    if (!archive_.fileName().isEmpty()) {
        if (archive_.isOpen()) archive_.close();
        archive_.remove();
        archive_.setFileName(QString());
    }
    if (!unpackDir_.isEmpty()) {
        QDir(unpackDir_).removeRecursively();
        unpackDir_.clear();
    }
    installLock_.unlock();
    deferredCleanup_ = false;
}

void EngineInstaller::cancel()
{
    tarTimer_.stop();
    releaseJson_.clear();
    downloadedBytes_ = 0;
    extracting_ = false;
    if (reply_ != nullptr) {
        QNetworkReply *reply = reply_;
        reply_ = nullptr;
        QObject::disconnect(reply, nullptr, this, nullptr);
        reply->abort();
        reply->deleteLater();
    }
    if (tar_.state() != QProcess::NotRunning) {
        const QSignalBlocker blocker(&tar_);
        tar_.kill();
        tar_.waitForFinished(5000);
    }
    if (tar_.state() != QProcess::NotRunning) {
        deferredCleanup_ = true;
        return;
    }
    cleanupStagedFiles();
}

void EngineInstaller::fail(const QString &error)
{
    cancel();
    if (onFailed) onFailed(error);
}

void EngineInstaller::downloadFinished()
{
    QNetworkReply *reply = reply_;
    reply_ = nullptr;
    reply->deleteLater();
    if (reply->error() != QNetworkReply::NoError) {
        fail(reply->errorString());
        return;
    }
    const QByteArray tail = reply->readAll();
    if (tail.size() > kMaxArchiveBytes - downloadedBytes_) {
        fail(QStringLiteral("Stockfish download exceeds size limit"));
        return;
    }
    downloadedBytes_ += tail.size();
    hash_.addData(tail);
    if (archive_.write(tail) != tail.size() || !archive_.flush()) {
        fail(archive_.errorString());
        return;
    }
    archive_.close();
    if (hash_.result().toHex() != asset_.sha256) {
        fail(QStringLiteral("SHA-256 mismatch for %1").arg(asset_.name));
        return;
    }
    unpackDir_ = enginesRoot() + QStringLiteral("/unpack");
    if (!QDir(unpackDir_).removeRecursively() || !QDir().mkpath(unpackDir_)) {
        fail(QStringLiteral("cannot prepare the Stockfish extraction directory"));
        return;
    }
    extracting_ = true;
    tarTimer_.start();
    tar_.start(tarProgram(), { QStringLiteral("-xf"), archive_.fileName(),
                               QStringLiteral("-C"), unpackDir_ });
}

void EngineInstaller::extractFinished(int exitCode, QProcess::ExitStatus status)
{
    tarTimer_.stop();
    if (!extracting_) {
        if (deferredCleanup_ && tar_.state() == QProcess::NotRunning) {
            cleanupStagedFiles();
        }
        return;
    }
    extracting_ = false;
    if (unpackDir_.isEmpty()) return;
    const QString root = enginesRoot();
    const QString target = root + QLatin1Char('/') + asset_.tag;
    if (status != QProcess::NormalExit || exitCode != 0 ||
        StockfishRelease::findBinary(unpackDir_).isEmpty()) {
        fail(QStringLiteral("cannot unpack %1").arg(asset_.name));
        return;
    }
    if (!StockfishRelease::adoptUnpacked(root, unpackDir_, asset_.tag)) {
        fail(QStringLiteral("cannot install into %1").arg(target));
        return;
    }
    const QString binary = StockfishRelease::findBinary(target);
    cancel();
    if (onInstalled) onInstalled(binary);
}
