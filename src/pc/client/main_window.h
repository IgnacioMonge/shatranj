#pragma once

#include <QByteArray>
#include <QHash>
#include <QIcon>
#include <QSet>
#include <QString>
#include <QStringList>
#include <QTcpSocket>
#include <QUrl>

#include <memory>

class MainWindowImpl;

QByteArray mqttClientIdFor(bool host, quint64 nonce);
QStringList directIpHistoryWith(const QStringList &history, const QString &host);
QString directRetryStatus(QAbstractSocket::SocketError error, const QString &errorString,
                          int retry);

inline constexpr int kDirectConnectRetryIntervalMs = 2000;
inline constexpr int kDirectIpHistoryMax = 8;
inline constexpr char kDirectIpHistorySettingsKey[] = "connection/directIpHistory";

class MainWindow final {
public:
    MainWindow();
    ~MainWindow();

    MainWindow(const MainWindow &) = delete;
    MainWindow &operator=(const MainWindow &) = delete;

    static QIcon appIcon();
    void setWindowIcon(const QIcon &icon);
    void showNormal();
    void configureLocalUpdateUrl(const QUrl &url);
    void scheduleStartupUpdateCheck();

    // Integration-test seam. The shared UI target provides these methods so
    // the production executable and the MQTT lifecycle test reuse one build.
    bool testCanReviewGame() const;
    bool testEngineReady() const;
    bool testOpenGameReview(const QString &path);
    QTcpSocket *testSocket() const;
    bool testPrepareMqttGuestSession();
    bool testPrepareMqttHostSession();
    bool testEndAndRelinkMqttSession();
    bool testPrepareMqttGuestBootstrap();
    void testFeedMqtt(const QByteArray &suffix, const QByteArray &payload,
                      bool retained);
    bool testBeginMqttRestore();
    bool testRestoreUiIdle() const;
    void testSetMqttWriteFailure(bool enabled);
    bool testSessionReady() const;
    QString testChatLogText() const;
    // Switches the side panel to the LOG view; testLogText reads it back.
    void testShowLog();
    QString testLogText() const;
    QString testChatDraft() const;
    void testSetChatDraft(const QString &text);
    // Puts the text in the chat field and submits it like the Send button.
    void testSubmitChat(const QString &text);
    bool testWriteSaveFilePath(const QString &path);
    // Non-empty replaces the default saves directory; empty restores it.
    void testSetSavesDirectory(const QString &dir);
    QString testStatusContextText() const;
    bool testStatusBarProjection();
    bool testStatusBarAligned();
    bool testBoardFullScreen();
    bool testDisconnectButtonAvailable() const;
    QByteArray testMqttClientId(bool host) const;
    void testHandleMqttPacket(const QByteArray &packet);
    QHash<uint16_t, QString> testMqttPendingSubacks() const;
    bool testMqttHandshakeTimerActive() const;
    void testExpireMqttHandshake();
    void testCheckMqttKeepalive(qint64 txIdleMs, qint64 pingWaitMs);
    bool testMqttPingPending() const;
    QHash<uint16_t, QString> testMqttPendingUnsubacks() const;
    QSet<QString> testMqttActiveSubscriptions() const;
    bool testMqttOperational() const;
    void testStartDirectGuestConnection(const QString &host, quint16 port);
    bool testDirectRetryPending() const;
    bool testStartDirectHostListener(quint16 port);
    bool testDirectListenerActive() const;
    void testClickConnectButton();
    // Closes the window like the title-bar button; false when it stayed open.
    bool testCloseWindow();
    bool testReplaceDirectClientBeforeDisconnect();
    bool testResignRestartUiProjection();
    bool testGameStatsProjection();
    bool testRestoredMoveProjection();
    bool testSessionEndPresentation();
    bool testCancelPendingPieceFlash();
    void testSetPlayerName(const QString &name);
    bool testBotIdentity();
    QStringList testMoveHeaderLabels() const;
    // Opens the Draw prompt (modal); false when the button is disabled.
    bool testClickDrawButton();
    QString testTurnLabelText() const;
    // Bot identity, clock running, no session: the chat announcement must
    // keep retrying beyond a handful of refusals.
    bool testEngineAnnounceKeepsRetrying();

private:
    std::unique_ptr<MainWindowImpl> impl_;
};
