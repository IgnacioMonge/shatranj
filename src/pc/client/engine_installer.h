#ifndef ENGINE_INSTALLER_H
#define ENGINE_INSTALLER_H

#include "stockfish_release.h"

#include <QCryptographicHash>
#include <QFile>
#include <QLockFile>
#include <QNetworkAccessManager>
#include <QObject>
#include <QPointer>
#include <QProcess>
#include <QTimer>
#include <QUrl>

#include <functional>

class QNetworkReply;

// Downloads the latest official Stockfish build for this machine into the
// per-user data directory. Each step reports through one callback.
class EngineInstaller final : public QObject {
    Q_OBJECT
public:
    std::function<void(const StockfishAsset &)> onReleaseFound;
    std::function<void(qint64 received, qint64 total)> onProgress;
    std::function<void(const QString &binaryPath)> onInstalled;
    std::function<void(const QString &error)> onFailed;

    explicit EngineInstaller(QObject *parent = nullptr);
    ~EngineInstaller() override;

    static QString installedBinary();
    // Release tag of the managed install (its folder name), or empty.
    static QString installedTag();
    // True when the binary lives in the managed engines folder.
    static bool isManaged(const QString &binaryPath);
    // Deletes the managed engines folder; the engine must not be running.
    static bool uninstall();
    void checkLatest();
    void install(const StockfishAsset &asset);
    void cancel();
    void setLatestUrlForTest(const QUrl &url);

private:
    void fail(const QString &error);
    void downloadFinished();
    void extractFinished(int exitCode, QProcess::ExitStatus status);
    void cleanupStagedFiles();

    QNetworkAccessManager net_;
    QPointer<QNetworkReply> reply_;
    QProcess tar_;
    QTimer tarTimer_;
    QLockFile installLock_;
    QFile archive_;
    QCryptographicHash hash_{QCryptographicHash::Sha256};
    StockfishAsset asset_;
    QByteArray releaseJson_;
    QUrl latestUrlOverride_;
    QString unpackDir_;
    qint64 downloadedBytes_ = 0;
    bool extracting_ = false;
    bool deferredCleanup_ = false;
};

#endif // ENGINE_INSTALLER_H
