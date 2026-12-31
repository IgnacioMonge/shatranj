#ifndef SHATRANJ_APP_UPDATER_H
#define SHATRANJ_APP_UPDATER_H

#include "app_update_release.h"

#include <QCryptographicHash>
#include <QNetworkAccessManager>
#include <QObject>
#include <QPointer>
#include <QSaveFile>
#include <QString>
#include <QUrl>

#include <functional>
#include <optional>

class QNetworkReply;

// Asynchronous updater for Desktop Qt: checks GitHub Releases API over HTTPS
// and optionally downloads a SHA-256-verified installer archive to a
// user-selected folder without altering or restarting the running binary.
class AppUpdater final : public QObject {
    Q_OBJECT
public:
    std::function<void(const AppUpdateRelease &release, bool userInitiated)> onUpdateAvailable;
    std::function<void(bool userInitiated)> onUpToDate;
    std::function<void(qint64 received, qint64 total)> onDownloadProgress;
    std::function<void(const QString &savedPath)> onDownloadVerified;
    std::function<void(const QString &error, bool userInitiated)> onFailed;

    explicit AppUpdater(QString currentVersion, QObject *parent = nullptr);
    ~AppUpdater() override;

    void checkForUpdates(bool userInitiated);
    void downloadUpdate(const AppUpdateRelease &release, const QString &destDir);
    void cancel();
    bool isBusy() const;

    void setLatestUrlForTest(const QUrl &url);
    void setAllowLocalhostForTest(bool allow);
    void setPlatformForTest(const QString &os, const QString &cpu, const QString &buildCpu);

private:
    enum class Mode {
        Idle,
        Checking,
        Downloading
    };

    void checkFinished();
    void downloadFinished();
    void fail(const QString &error, bool userInitiated);

    QNetworkAccessManager net_;
    QPointer<QNetworkReply> reply_;
    std::optional<QSaveFile> saveFile_;
    QCryptographicHash hash_{QCryptographicHash::Sha256};
    AppUpdateRelease activeRelease_;
    QString currentVersion_;
    QByteArray releaseJson_;
    QUrl latestUrlOverride_;
    QString osOverride_;
    QString cpuOverride_;
    QString buildCpuOverride_;
    qint64 downloadedBytes_ = 0;
    bool allowLocalhost_ = false;
    bool activeUserInitiated_ = false;
    Mode mode_ = Mode::Idle;
};

#endif // SHATRANJ_APP_UPDATER_H
