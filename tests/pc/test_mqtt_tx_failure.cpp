#include <QAbstractSocket>
#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QCoreApplication>
#include <QDialog>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QHostAddress>
#include <QItemSelectionModel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPushButton>
#include <QRadioButton>
#include <QSettings>
#include <QSpinBox>
#include <QTableWidget>
#include <QTcpServer>
#include <QTemporaryDir>
#include <QTimer>
#include <QToolButton>
#include <QVector>

#include "common/session/session.h"
#include "pc/client/board_widget.h"
#include "pc/client/desktop_transport_codec.h"
#include "pc/client/main_window.h"
#include "pc/client/piece_renderer.h"
#include "pc/client/save_game_store.h"

#include <cstdio>
#include <memory>

namespace {

bool portableClientId(const QByteArray &clientId)
{
    if (clientId.isEmpty() || clientId.size() > 23) {
        return false;
    }
    for (char ch : clientId) {
        if (!((ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9'))) {
            return false;
        }
    }
    return true;
}

QByteArray expectedLocalMachPayload()
{
#if defined(Q_OS_MACOS)
    return QByteArrayLiteral("MACH MAC");
#elif defined(Q_OS_LINUX)
    return QByteArrayLiteral("MACH LNX");
#elif defined(Q_OS_WIN)
    return QByteArrayLiteral("MACH PC");
#else
    return QByteArray();
#endif
}

QByteArray takeDirectBytes(QTcpSocket *peer)
{
    QElapsedTimer wait;
    QElapsedTimer idle;
    wait.start();
    idle.start();
    QByteArray bytes;
    while (wait.elapsed() < 1000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
        if (peer->bytesAvailable() != 0) {
            bytes.append(peer->readAll());
            idle.restart();
        } else if (!bytes.isEmpty() && idle.elapsed() >= 50) {
            break;
        }
    }
    return bytes;
}

QByteArray mqttAckPacket(bool unsubscribe, uint16_t packetId,
                         uint8_t returnCode = 0u)
{
    QByteArray packet;
    packet.append(static_cast<char>(unsubscribe ? 0xb0u : 0x90u));
    packet.append(static_cast<char>(unsubscribe ? 2u : 3u));
    packet.append(static_cast<char>(packetId >> 8));
    packet.append(static_cast<char>(packetId));
    if (!unsubscribe) {
        packet.append(static_cast<char>(returnCode));
    }
    return packet;
}

QVector<QByteArray> takeMqttPackets(QTcpSocket *peer)
{
    QCoreApplication::processEvents();
    if (peer->bytesAvailable() == 0) {
        peer->waitForReadyRead(500);
    }
    QByteArray bytes = peer->readAll();
    while (peer->waitForReadyRead(10)) {
        bytes.append(peer->readAll());
    }

    DesktopTransportCodec codec;
    bool malformed = false;
    const QVector<QByteArray> packets = codec.feedMqtt(bytes, &malformed);
    return malformed ? QVector<QByteArray>() : packets;
}

int mqttPacketCount(const QVector<QByteArray> &packets, uint8_t type)
{
    int count = 0;
    for (const QByteArray &packet : packets) {
        if (!packet.isEmpty() &&
            (static_cast<uint8_t>(packet.at(0)) >> 4) == type) {
            ++count;
        }
    }
    return count;
}

int mqttPublishPayloadCount(const QVector<QByteArray> &packets,
                            const QByteArray &payload)
{
    int count = 0;
    for (const QByteArray &raw : packets) {
        DesktopTransportCodec::MqttPacket packet;
        if (DesktopTransportCodec::decodeMqttPacket(raw, &packet) &&
            packet.type == DesktopTransportCodec::MqttPacketType::Publish &&
            packet.payload == payload) {
            ++count;
        }
    }
    return count;
}

bool connectMqttTestPeer(MainWindow &window, QTcpServer &server,
                         std::unique_ptr<QTcpSocket> &peer,
                         bool bootstrap = false, bool host = false)
{
    if (!server.listen(QHostAddress::LocalHost, 0)) {
        return false;
    }
    QTcpSocket *socket = window.testSocket();
    socket->abort();
    socket->connectToHost(QHostAddress::LocalHost, server.serverPort());
    if (!socket->waitForConnected(2000) ||
        !server.waitForNewConnection(2000)) {
        return false;
    }
    peer.reset(server.nextPendingConnection());
    return peer != nullptr &&
           (host ? window.testPrepareMqttHostSession()
                 : bootstrap ? window.testPrepareMqttGuestBootstrap()
                             : window.testPrepareMqttGuestSession());
}

void acknowledgeSubscribes(MainWindow &window,
                           const QHash<uint16_t, QString> &pending)
{
    for (auto it = pending.cbegin(); it != pending.cend(); ++it) {
        window.testHandleMqttPacket(mqttAckPacket(false, it.key()));
    }
    QCoreApplication::processEvents();
}

void acknowledgeUnsubscribes(MainWindow &window,
                             const QHash<uint16_t, QString> &pending)
{
    for (auto it = pending.cbegin(); it != pending.cend(); ++it) {
        window.testHandleMqttPacket(mqttAckPacket(true, it.key()));
    }
    QCoreApplication::processEvents();
}

bool runMqttClientIdCase(MainWindow &first)
{
    const QByteArray host = mqttClientIdFor(true, 0x1234u);
    const QByteArray join = mqttClientIdFor(false, 0x1234u);
    const QByteArray otherJoin = mqttClientIdFor(false, 0x1235u);
    if (host != "PCH0000000000001234" || host == join ||
        join == otherJoin || !portableClientId(host) ||
        !portableClientId(join)) {
        std::fputs("FAIL: MQTT ClientId format or role separation\n", stderr);
        return false;
    }

    const QByteArray stable = first.testMqttClientId(false);
    MainWindow second;
    if (stable != first.testMqttClientId(false) ||
        stable == second.testMqttClientId(false) ||
        !portableClientId(stable)) {
        std::fputs("FAIL: MQTT ClientId instance identity\n", stderr);
        return false;
    }
    return true;
}

bool runMqttSubscriptionTransitionCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) {
        std::fputs("FAIL: prepare MQTT subscription transition\n", stderr);
        return false;
    }
    (void)takeMqttPackets(peer.get());

    window.testFeedMqtt("meta", "H W 77", false);
    QCoreApplication::processEvents();
    QHash<uint16_t, QString> pending = window.testMqttPendingSubacks();
    QVector<QByteArray> packets = takeMqttPackets(peer.get());
    if (pending.size() != 4 || window.testMqttOperational() ||
        !window.testMqttPendingUnsubacks().isEmpty() ||
        mqttPacketCount(packets, 8u) != 4 ||
        mqttPacketCount(packets, 3u) != 0) {
        std::fputs("FAIL: live host did not gate initial subscriptions\n", stderr);
        return false;
    }

    const uint16_t firstSuback = pending.constBegin().key();
    window.testHandleMqttPacket(mqttAckPacket(false, 0xfffeu));
    if (window.testMqttPendingSubacks().size() != 4) {
        std::fputs("FAIL: foreign SUBACK advanced transition\n", stderr);
        return false;
    }
    window.testHandleMqttPacket(mqttAckPacket(false, firstSuback));
    window.testHandleMqttPacket(mqttAckPacket(false, firstSuback));
    if (window.testMqttPendingSubacks().size() != 3 ||
        window.testMqttOperational()) {
        std::fputs("FAIL: duplicate SUBACK advanced transition\n", stderr);
        return false;
    }
    pending.remove(firstSuback);
    acknowledgeSubscribes(window, pending);
    packets = takeMqttPackets(peer.get());
    const QSet<QString> blackTopics = {
        QStringLiteral("meta"), QStringLiteral("w2b"),
        QStringLiteral("ack_b"), QStringLiteral("pres_w"),
        QStringLiteral("pres_b")};
    if (!window.testMqttOperational() ||
        window.testMqttActiveSubscriptions() != blackTopics ||
        !window.testMqttPendingSubacks().isEmpty() ||
        mqttPublishPayloadCount(packets, QByteArray("O B 77")) != 1) {
        std::fputs("FAIL: initial transition did not activate exactly once\n", stderr);
        return false;
    }

    window.testFeedMqtt("meta", "H B 78", false);
    QCoreApplication::processEvents();
    pending = window.testMqttPendingSubacks();
    packets = takeMqttPackets(peer.get());
    if (pending.size() != 2 || window.testMqttOperational() ||
        !window.testMqttPendingUnsubacks().isEmpty() ||
        mqttPacketCount(packets, 8u) != 2 ||
        mqttPacketCount(packets, 10u) != 0 ||
        mqttPacketCount(packets, 3u) != 0) {
        std::fputs("FAIL: side flip did not begin with new subscriptions\n", stderr);
        return false;
    }

    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        400u, QByteArray("netchesszx/v1/room/w2b"), QByteArray("PING"),
        false));
    packets = takeMqttPackets(peer.get());
    if (mqttPacketCount(packets, 4u) != 1 ||
        mqttPacketCount(packets, 3u) != 0) {
        std::fputs("FAIL: lateral RX was delivered during side transition\n",
                   stderr);
        return false;
    }

    acknowledgeSubscribes(window, pending);
    QHash<uint16_t, QString> pendingUnsub =
        window.testMqttPendingUnsubacks();
    packets = takeMqttPackets(peer.get());
    const QSet<QString> allDirectionalTopics = {
        QStringLiteral("meta"), QStringLiteral("w2b"),
        QStringLiteral("ack_b"), QStringLiteral("b2w"),
        QStringLiteral("ack_w"), QStringLiteral("pres_w"),
        QStringLiteral("pres_b")};
    if (pendingUnsub.size() != 2 || window.testMqttOperational() ||
        window.testMqttActiveSubscriptions() != allDirectionalTopics ||
        mqttPacketCount(packets, 10u) != 2 ||
        mqttPacketCount(packets, 3u) != 0) {
        std::fputs("FAIL: obsolete topics removed before UNSUBACK\n", stderr);
        return false;
    }

    const auto firstUnsub = pendingUnsub.constBegin();
    const uint16_t firstUnsuback = firstUnsub.key();
    const QString firstObsolete = firstUnsub.value();
    window.testHandleMqttPacket(mqttAckPacket(false, firstUnsuback));
    window.testHandleMqttPacket(mqttAckPacket(true, 0xfffdu));
    if (window.testMqttPendingUnsubacks().size() != 2) {
        std::fputs("FAIL: foreign or wrong-type ACK advanced unsubscribe\n",
                   stderr);
        return false;
    }
    window.testHandleMqttPacket(mqttAckPacket(true, firstUnsuback));
    window.testHandleMqttPacket(mqttAckPacket(true, firstUnsuback));
    if (window.testMqttPendingUnsubacks().size() != 1 ||
        window.testMqttActiveSubscriptions().contains(firstObsolete) ||
        window.testMqttOperational()) {
        std::fputs("FAIL: duplicate UNSUBACK advanced transition\n", stderr);
        return false;
    }
    pendingUnsub.remove(firstUnsuback);
    acknowledgeUnsubscribes(window, pendingUnsub);
    packets = takeMqttPackets(peer.get());
    const QSet<QString> whiteTopics = {
        QStringLiteral("meta"), QStringLiteral("b2w"),
        QStringLiteral("ack_w"), QStringLiteral("pres_w"),
        QStringLiteral("pres_b")};
    if (!window.testMqttOperational() ||
        window.testMqttActiveSubscriptions() != whiteTopics ||
        mqttPublishPayloadCount(packets, QByteArray("O W 78")) != 1 ||
        mqttPublishPayloadCount(packets, QByteArray("ACK PING")) != 0) {
        std::fputs("FAIL: side flip did not activate atomically\n", stderr);
        return false;
    }

    window.testFeedMqtt("meta", "H B 79", false);
    QCoreApplication::processEvents();
    packets = takeMqttPackets(peer.get());
    if (!window.testMqttOperational() ||
        !window.testMqttPendingSubacks().isEmpty() ||
        !window.testMqttPendingUnsubacks().isEmpty() ||
        window.testMqttActiveSubscriptions() != whiteTopics ||
        mqttPacketCount(packets, 8u) != 0 ||
        mqttPacketCount(packets, 10u) != 0 ||
        mqttPublishPayloadCount(packets, QByteArray("O W 79")) != 1) {
        std::fputs("FAIL: same-side transition was not idempotent\n", stderr);
        return false;
    }

    window.testFeedMqtt("meta", "H W 80", false);
    QCoreApplication::processEvents();
    pending = window.testMqttPendingSubacks();
    (void)takeMqttPackets(peer.get());
    if (pending.size() != 2 || window.testMqttOperational()) {
        std::fputs("FAIL: rejected dynamic transition did not start\n", stderr);
        return false;
    }
    window.testHandleMqttPacket(
        mqttAckPacket(false, pending.constBegin().key(), 0x80u));
    QCoreApplication::processEvents();
    if (window.testSocket()->state() != QAbstractSocket::UnconnectedState) {
        window.testSocket()->waitForDisconnected(2000);
    }
    if (window.testSocket()->state() != QAbstractSocket::UnconnectedState ||
        window.testMqttOperational() ||
        !window.testMqttPendingSubacks().isEmpty() ||
        !window.testMqttPendingUnsubacks().isEmpty() ||
        !window.testMqttActiveSubscriptions().isEmpty()) {
        std::fputs("FAIL: rejected dynamic SUBACK left side operational\n",
                   stderr);
        return false;
    }
    return true;
}

bool runMqttPreSubackReplayCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer, true)) {
        std::fputs("FAIL: prepare MQTT pre-SUBACK replay\n", stderr);
        return false;
    }
    (void)takeMqttPackets(peer.get());

    window.testHandleMqttPacket(QByteArray::fromHex("20020000"));
    QHash<uint16_t, QString> pending = window.testMqttPendingSubacks();
    QVector<QByteArray> packets = takeMqttPackets(peer.get());
    if (pending.size() != 1 || pending.constBegin().value() != "meta" ||
        mqttPacketCount(packets, 8u) != 1 ||
        !window.testMqttActiveSubscriptions().isEmpty()) {
        std::fputs("FAIL: bootstrap meta subscription\n", stderr);
        return false;
    }

    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        300u, QByteArray("netchesszx/v1/room/meta"),
        QByteArray("H W 77"), true));
    packets = takeMqttPackets(peer.get());
    if (mqttPacketCount(packets, 4u) != 1 ||
        mqttPacketCount(packets, 8u) != 0 ||
        window.testMqttPendingSubacks().size() != 1 ||
        !window.testMqttActiveSubscriptions().isEmpty()) {
        std::fputs("FAIL: retained host processed before meta SUBACK\n",
                   stderr);
        return false;
    }

    window.testHandleMqttPacket(
        mqttAckPacket(false, pending.constBegin().key()));
    QCoreApplication::processEvents();
    pending = window.testMqttPendingSubacks();
    packets = takeMqttPackets(peer.get());
    if (pending.size() != 4 || mqttPacketCount(packets, 8u) != 4 ||
        window.testMqttActiveSubscriptions() !=
            QSet<QString>{QStringLiteral("meta")} ||
        window.testMqttOperational()) {
        std::fputs("FAIL: retained host not replayed after meta SUBACK\n",
                   stderr);
        return false;
    }

    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        301u, QByteArray("netchesszx/v1/room/pres_b"),
        QByteArray("O B 77"), true));
    packets = takeMqttPackets(peer.get());
    if (mqttPacketCount(packets, 4u) != 1 ||
        mqttPacketCount(packets, 3u) != 0 ||
        window.testSocket()->state() != QAbstractSocket::ConnectedState) {
        std::fputs("FAIL: retained occupancy processed before side SUBACK\n",
                   stderr);
        return false;
    }

    acknowledgeSubscribes(window, pending);
    packets = takeMqttPackets(peer.get());
    QCoreApplication::processEvents();
    if (window.testSocket()->state() != QAbstractSocket::UnconnectedState) {
        window.testSocket()->waitForDisconnected(2000);
    }
    if (window.testSocket()->state() != QAbstractSocket::UnconnectedState ||
        window.testSessionReady() ||
        mqttPublishPayloadCount(packets, QByteArray("O B 77")) != 0 ||
        mqttPublishPayloadCount(packets, QByteArray("J 77")) != 0) {
        std::fputs("FAIL: retained occupancy not replayed as BUSY\n", stderr);
        return false;
    }
    return true;
}

bool runMqttHostPeerReplacementCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer, false, true)) {
        std::fputs("FAIL: prepare MQTT host peer replacement\n", stderr);
        return false;
    }
    (void)takeMqttPackets(peer.get());

    window.testFeedMqtt("meta", "J 77", false);
    QVector<QByteArray> packets = takeMqttPackets(peer.get());
    if (!window.testSessionReady() ||
        !window.testDisconnectButtonAvailable() ||
        mqttPublishPayloadCount(packets, QByteArray("H W 77")) != 1 ||
        mqttPublishPayloadCount(packets, expectedLocalMachPayload()) != 1 ||
        !window.testStatusContextText().endsWith(QStringLiteral("VS ?"))) {
        std::fputs("FAIL: initial MQTT host peer did not become ready\n", stderr);
        return false;
    }

    window.testFeedMqtt("b2w", "MACH ZX", false);
    if (!window.testStatusContextText().endsWith(QStringLiteral("VS ZX"))) {
        std::fputs("FAIL: MQTT host did not show peer machine\n", stderr);
        return false;
    }
    if (!window.testStatusBarProjection()) {
        std::fputs("FAIL: status bar lost the result or the pending answer\n", stderr);
        return false;
    }
    if (!window.testBotIdentity()) {
        std::fputs("FAIL: Stockfish identity leaked the user name or unlocked input\n", stderr);
        return false;
    }
    window.testFeedMqtt("w2b", "MACH NXT", false);
    window.testFeedMqtt("b2w", "MACH ZZ", false);
    window.testFeedMqtt("b2w", "MACH NXT", true);
    if (!window.testStatusContextText().endsWith(QStringLiteral("VS ZX"))) {
        std::fputs("FAIL: invalid, wrong-route, or retained MACH replaced peer\n",
                   stderr);
        return false;
    }

    window.testFeedMqtt("pres_b", "F B 77", false);
    packets = takeMqttPackets(peer.get());
    if (window.testSocket()->state() != QAbstractSocket::ConnectedState ||
        window.testSessionReady() ||
        !window.testDisconnectButtonAvailable() ||
        window.testStatusContextText().contains(QStringLiteral("VS ")) ||
        mqttPublishPayloadCount(packets, QByteArray("O W 77")) != 1 ||
        mqttPublishPayloadCount(packets, QByteArray("H W 77")) != 1) {
        std::fputs("FAIL: MQTT host did not restart on the live broker link\n",
                   stderr);
        return false;
    }

    window.testFeedMqtt("meta", "J 77", false);
    packets = takeMqttPackets(peer.get());
    const bool ready = window.testSessionReady() &&
                       window.testDisconnectButtonAvailable() &&
                       mqttPublishPayloadCount(packets,
                                               QByteArray("H W 77")) == 1 &&
                       mqttPublishPayloadCount(
                           packets, expectedLocalMachPayload()) == 1 &&
                       window.testStatusContextText().endsWith(
                           QStringLiteral("VS ?"));
    if (!ready) {
        std::fputs("FAIL: replacement MQTT guest did not become ready\n", stderr);
    }
    window.testSocket()->abort();
    return ready;
}

bool runMqttGuestHostReplacementCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) {
        std::fputs("FAIL: prepare MQTT guest host replacement\n", stderr);
        return false;
    }
    (void)takeMqttPackets(peer.get());

    window.testFeedMqtt("meta", "H W 77", false);
    acknowledgeSubscribes(window, window.testMqttPendingSubacks());
    QVector<QByteArray> packets = takeMqttPackets(peer.get());
    if (!window.testSessionReady() ||
        mqttPublishPayloadCount(packets, QByteArray("O B 77")) != 1 ||
        mqttPublishPayloadCount(packets, QByteArray("J 77")) != 1 ||
        mqttPublishPayloadCount(packets, expectedLocalMachPayload()) != 1 ||
        !window.testStatusContextText().endsWith(QStringLiteral("VS ?"))) {
        std::fputs("FAIL: initial MQTT guest did not become ready\n", stderr);
        return false;
    }
    window.testFeedMqtt("w2b", "MACH NXT", false);
    if (!window.testStatusContextText().endsWith(QStringLiteral("VS NXT"))) {
        std::fputs("FAIL: MQTT guest did not show peer machine\n", stderr);
        return false;
    }

    window.testFeedMqtt("pres_w", "F W 77", false);
    (void)takeMqttPackets(peer.get());
    if (window.testSocket()->state() != QAbstractSocket::ConnectedState ||
        window.testSessionReady() ||
        !window.testDisconnectButtonAvailable() ||
        window.testStatusContextText().contains(QStringLiteral("VS "))) {
        std::fputs("FAIL: MQTT guest did not rearm on the live broker link\n",
                   stderr);
        return false;
    }

    window.testFeedMqtt("meta", "H W 88", false);
    packets = takeMqttPackets(peer.get());
    const bool ready = window.testSessionReady() &&
                       window.testDisconnectButtonAvailable() &&
                       mqttPublishPayloadCount(packets,
                                               QByteArray("O B 88")) == 1 &&
                       mqttPublishPayloadCount(packets,
                                               QByteArray("J 88")) == 1 &&
                       mqttPublishPayloadCount(
                           packets, expectedLocalMachPayload()) == 1 &&
                       window.testStatusContextText().endsWith(
                           QStringLiteral("VS ?"));
    if (!ready) {
        std::fputs("FAIL: replacement MQTT host did not restore guest ready\n",
                   stderr);
    }
    window.testSocket()->abort();
    return ready;
}

bool runMqttRestoreReplacementUiCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) {
        std::fputs("FAIL: prepare MQTT restore replacement UI\n", stderr);
        return false;
    }
    (void)takeMqttPackets(peer.get());
    window.testFeedMqtt("meta", "H W 77", false);
    acknowledgeSubscribes(window, window.testMqttPendingSubacks());
    (void)takeMqttPackets(peer.get());

    if (!window.testSessionReady() || !window.testBeginMqttRestore() ||
        mqttPublishPayloadCount(takeMqttPackets(peer.get()),
                                QByteArray("RQ")) != 1) {
        std::fputs("FAIL: local MQTT restore did not become busy\n", stderr);
        return false;
    }
    window.testFeedMqtt("meta", "H W 88", false);
    QVector<QByteArray> packets = takeMqttPackets(peer.get());
    if (!window.testRestoreUiIdle() ||
        mqttPublishPayloadCount(packets, QByteArray("O B 88")) != 1 ||
        mqttPublishPayloadCount(packets, QByteArray("J 88")) != 1) {
        std::fputs("FAIL: peer replacement did not release restore busy\n",
                   stderr);
        return false;
    }

    window.testFeedMqtt("w2b", "RQ", false);
    if (window.testRestoreUiIdle()) {
        std::fputs("FAIL: remote MQTT restore did not open prompt\n", stderr);
        return false;
    }
    window.testFeedMqtt("meta", "H W 99", false);
    packets = takeMqttPackets(peer.get());
    const bool ok = window.testRestoreUiIdle() &&
                    mqttPublishPayloadCount(packets,
                                            QByteArray("O B 99")) == 1 &&
                    mqttPublishPayloadCount(packets,
                                            QByteArray("J 99")) == 1;
    if (!ok) {
        std::fputs("FAIL: peer replacement did not close restore prompt\n",
                   stderr);
    }
    window.testSocket()->abort();
    return ok;
}

bool runDirectRetryReconnectCase(MainWindow &window)
{
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: listen for direct retry\n", stderr);
        return false;
    }

    window.testStartDirectGuestConnection(QStringLiteral("127.0.0.1"),
                                          server.serverPort());
    QElapsedTimer wait;
    wait.start();
    while (!server.hasPendingConnections() && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    if (!server.hasPendingConnections()) {
        std::fputs("FAIL: accept initial direct guest\n", stderr);
        return false;
    }

    std::unique_ptr<QTcpSocket> stale(server.nextPendingConnection());
    wait.restart();
    constexpr int handshakeTimeoutMs =
        SESSION_PROTOCOL_TICK_MS * SESSION_DIRECT_HELLO_TICKS *
        (SESSION_DIRECT_HELLO_RETRIES + 1);
    while (!window.testDirectRetryPending() &&
           wait.elapsed() < handshakeTimeoutMs + 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    if (!window.testDirectRetryPending()) {
        std::fputs("FAIL: unanswered DIRECT handshake did not schedule retry\n",
                   stderr);
        return false;
    }

    wait.restart();
    while (!server.hasPendingConnections() &&
           wait.elapsed() < kDirectConnectRetryIntervalMs + 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    if (!server.hasPendingConnections()) {
        std::fputs("FAIL: direct guest did not reconnect after handshake timeout\n",
                   stderr);
        return false;
    }

    std::unique_ptr<QTcpSocket> host(server.nextPendingConnection());
    QByteArray guestHello = host->readAll();
    QEventLoop helloLoop;
    QTimer helloTimeout;
    helloTimeout.setSingleShot(true);
    const QMetaObject::Connection helloReadyConnection =
        QObject::connect(host.get(), &QTcpSocket::readyRead, &helloLoop, [&]() {
            guestHello.append(host->readAll());
            if (guestHello.contains('\n')) {
                helloLoop.quit();
            }
        });
    QObject::connect(&helloTimeout, &QTimer::timeout, &helloLoop,
                     &QEventLoop::quit);
    if (!guestHello.contains('\n')) {
        helloTimeout.start(2000);
        helloLoop.exec();
    }
    QObject::disconnect(helloReadyConnection);
    if (guestHello != "HELLO DIRECT GUEST\n") {
        std::fputs("FAIL: reconnected direct guest did not send HELLO\n", stderr);
        return false;
    }
    host->write("HELLO DIRECT HOST WHITE=HOST\n");
    host->flush();
    wait.restart();
    while (!window.testSessionReady() && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    const bool sessionConnected = window.testSessionReady() &&
        window.testSocket()->state() == QAbstractSocket::ConnectedState;
    const QByteArray directOutput = takeDirectBytes(host.get());
    const bool announcementSent = directOutput.count(
        expectedLocalMachPayload() + '\n') == 1;
    const bool legacyShown = window.testStatusContextText().endsWith(
        QStringLiteral("VS ?"));
    const bool connected = sessionConnected && announcementSent && legacyShown;
    if (!sessionConnected) {
        std::fputs("FAIL: direct MACH session not connected\n", stderr);
    } else if (!announcementSent) {
        std::fprintf(stderr, "FAIL: direct MACH announcement missing: %s\n",
                     directOutput.toHex().constData());
    } else if (!legacyShown) {
        std::fprintf(stderr, "FAIL: direct legacy machine missing: %s\n",
                     window.testStatusContextText().toUtf8().constData());
    }
    if (connected &&
        (host->write("MACH NXT\n") != 9 ||
         !host->waitForBytesWritten(2000))) {
        std::fputs("FAIL: send direct peer machine\n", stderr);
        return false;
    }
    wait.restart();
    while (connected &&
           !window.testStatusContextText().endsWith(QStringLiteral("VS NXT")) &&
           wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    const bool recognized = connected &&
        window.testStatusContextText().endsWith(QStringLiteral("VS NXT"));
    window.testSocket()->abort();
    QCoreApplication::processEvents();
    if (!recognized) {
        std::fputs("FAIL: direct retry did not exchange peer machine\n", stderr);
    }
    return recognized;
}

bool runDirectRemoteMoveFlashCancellationCase()
{
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: listen for remote move flash cancellation\n", stderr);
        return false;
    }

    MainWindow window;
    window.testStartDirectGuestConnection(QStringLiteral("127.0.0.1"),
                                          server.serverPort());
    QElapsedTimer wait;
    wait.start();
    while (!server.hasPendingConnections() && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    }
    if (!server.hasPendingConnections()) {
        std::fputs("FAIL: accept remote move flash peer\n", stderr);
        return false;
    }

    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    if (!peer || takeDirectBytes(peer.get()) !=
                     QByteArrayLiteral("HELLO DIRECT GUEST\n")) {
        std::fputs("FAIL: remote move flash guest HELLO\n", stderr);
        return false;
    }

    const QByteArray hostHello =
        QByteArrayLiteral("HELLO DIRECT HOST WHITE=HOST\n");
    if (peer->write(hostHello) != hostHello.size() ||
        !peer->waitForBytesWritten(2000)) {
        std::fputs("FAIL: send remote move flash host HELLO\n", stderr);
        return false;
    }
    wait.restart();
    while (!window.testSessionReady() && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    }
    if (!window.testSessionReady()) {
        std::fputs("FAIL: remote move flash direct session not ready\n", stderr);
        return false;
    }
    (void)takeDirectBytes(peer.get());

    const QByteArray start = QByteArrayLiteral("GAME START WHITE=HOST\n");
    if (peer->write(start) != start.size() ||
        !peer->waitForBytesWritten(2000)) {
        std::fputs("FAIL: send remote move flash GAME START\n", stderr);
        return false;
    }
    QByteArray startReply;
    wait.restart();
    while (!startReply.contains("ACK GAME START\n") && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        startReply.append(peer->readAll());
    }
    if (!startReply.contains("ACK GAME START\n")) {
        std::fputs("FAIL: remote move flash GAME START ACK\n", stderr);
        return false;
    }

    const QByteArray move = QByteArrayLiteral("MOVE 1 e2e4\n");
    if (peer->write(move) != move.size() ||
        !peer->waitForBytesWritten(2000)) {
        std::fputs("FAIL: send remote move flash MOVE\n", stderr);
        return false;
    }
    bool cancelled = false;
    wait.restart();
    while (!cancelled && wait.elapsed() < 1000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 1);
        cancelled = window.testCancelPendingPieceFlash();
    }

    QByteArray reply;
    wait.restart();
    while (!reply.contains("NACK 1") && wait.elapsed() < 1000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        reply.append(peer->readAll());
    }
    const bool ok = cancelled && reply.contains("NACK 1");
    if (!ok) {
        std::fputs("FAIL: cancelled remote move stranded reducer/busy state\n",
                   stderr);
    }
    window.testSocket()->abort();
    peer->abort();
    QCoreApplication::processEvents();
    return ok;
}

bool runDirectPlayerNameCase()
{
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: listen for player name exchange\n", stderr);
        return false;
    }

    MainWindow window;
    window.testSetPlayerName(QStringLiteral("tester"));
    window.testStartDirectGuestConnection(QStringLiteral("127.0.0.1"),
                                          server.serverPort());
    QElapsedTimer wait;
    wait.start();
    while (!server.hasPendingConnections() && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    }
    std::unique_ptr<QTcpSocket> peer(
        server.hasPendingConnections() ? server.nextPendingConnection()
                                       : nullptr);
    if (!peer || takeDirectBytes(peer.get()) !=
                     QByteArrayLiteral("HELLO DIRECT GUEST\n")) {
        std::fputs("FAIL: player name guest HELLO\n", stderr);
        return false;
    }
    const QStringList idle = window.testMoveHeaderLabels();
    const QByteArray hostHello =
        QByteArrayLiteral("HELLO DIRECT HOST WHITE=HOST\n");
    if (peer->write(hostHello) != hostHello.size() ||
        !peer->waitForBytesWritten(2000)) {
        std::fputs("FAIL: send player name host HELLO\n", stderr);
        return false;
    }
    QByteArray announced;
    wait.restart();
    while ((!announced.contains("MNAME TESTER\n") ||
            !announced.contains(expectedLocalMachPayload() + '\n')) &&
           wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        announced.append(peer->readAll());
    }
    const int machAt = announced.indexOf(expectedLocalMachPayload() + '\n');
    const int nameAt = announced.indexOf("MNAME TESTER\n");
    const bool sent = window.testSessionReady() && machAt >= 0 &&
                      nameAt >= 0 && machAt > nameAt &&
                      announced.count("MNAME TESTER\n") == 1;
    const QStringList ownOnly = window.testMoveHeaderLabels();

    const QByteArray names = QByteArrayLiteral(
        "MNAME pepe\nMNAME CONSTANTINO\nMNAME PEPE\n");
    bool received = false;
    if (sent && peer->write(names) == names.size() &&
        peer->waitForBytesWritten(2000)) {
        wait.restart();
        while (window.testMoveHeaderLabels().first() != QStringLiteral("PEPE") &&
               wait.elapsed() < 2000) {
            QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        }
        received = window.testMoveHeaderLabels() ==
                   QStringList({QStringLiteral("PEPE"),
                                QStringLiteral("TESTER")});
    }

    window.testSocket()->abort();
    peer->abort();
    wait.restart();
    while (window.testSessionReady() && wait.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    }
    const QStringList after = window.testMoveHeaderLabels();
    const QStringList colours = {QStringLiteral("WHITE"),
                                 QStringLiteral("BLACK")};
    window.testSetPlayerName(QString());
    QSettings settings;
    settings.remove(QStringLiteral("player/name"));

    const bool ok = idle == colours && sent &&
                    ownOnly == QStringList({QStringLiteral("WHITE"),
                                            QStringLiteral("TESTER")}) &&
                    received && after == colours;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: player name exchange idle=%s sent=%d own=%s "
                     "received=%d after=%s bytes=%s\n",
                     idle.join(',').toUtf8().constData(), sent ? 1 : 0,
                     ownOnly.join(',').toUtf8().constData(), received ? 1 : 0,
                     after.join(',').toUtf8().constData(),
                     announced.constData());
    }
    return ok;
}

bool runDirectHostPreHelloCancelCase()
{
    QTcpServer portPicker;
    if (!portPicker.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: reserve direct host cancel port\n", stderr);
        return false;
    }
    const quint16 port = portPicker.serverPort();
    portPicker.close();

    MainWindow window;
    if (!window.testStartDirectHostListener(port)) {
        std::fputs("FAIL: direct host did not start listener\n", stderr);
        return false;
    }

    QTcpSocket peer;
    peer.connectToHost(QHostAddress::LocalHost, port);
    if (!peer.waitForConnected(2000)) {
        std::fputs("FAIL: connect pre-HELLO direct peer\n", stderr);
        return false;
    }
    QElapsedTimer acceptTimer;
    acceptTimer.start();
    while (window.testSocket()->state() != QAbstractSocket::ConnectedState &&
           acceptTimer.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    if (!window.testDirectListenerActive() ||
        window.testSocket()->state() != QAbstractSocket::ConnectedState ||
        window.testSessionReady()) {
        std::fputs("FAIL: prepare connected pre-HELLO direct host\n", stderr);
        return false;
    }

    window.testClickConnectButton();
    QCoreApplication::processEvents(QEventLoop::AllEvents, 100);
    const bool closed =
        !window.testDirectListenerActive() &&
        window.testSocket()->state() == QAbstractSocket::UnconnectedState;
    if (!closed) {
        std::fputs("FAIL: Cancel left direct listener or socket open\n", stderr);
    }
    peer.abort();
    return closed;
}

bool runDirectHostRapidReplacementCase()
{
    QTcpServer portPicker;
    if (!portPicker.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: reserve direct replacement port\n", stderr);
        return false;
    }
    const quint16 port = portPicker.serverPort();
    portPicker.close();

    MainWindow window;
    if (!window.testStartDirectHostListener(port)) {
        std::fputs("FAIL: direct replacement host did not listen\n", stderr);
        return false;
    }

    QTcpSocket first;
    first.connectToHost(QHostAddress::LocalHost, port);
    if (!first.waitForConnected(2000)) {
        std::fputs("FAIL: connect first direct peer\n", stderr);
        return false;
    }
    QElapsedTimer readyTimer;
    readyTimer.start();
    while (window.testSocket()->state() != QAbstractSocket::ConnectedState &&
           readyTimer.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    if (window.testSocket()->state() != QAbstractSocket::ConnectedState ||
        first.write("HELLO DIRECT GUEST\n") != 19 ||
        !first.waitForBytesWritten(2000)) {
        std::fputs("FAIL: prepare first direct peer\n", stderr);
        return false;
    }
    readyTimer.restart();
    while (!window.testSessionReady() && readyTimer.elapsed() < 2000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
    }
    if (!window.testSessionReady()) {
        std::fputs("FAIL: prepare active direct peer\n", stderr);
        return false;
    }

    QTcpSocket replacement;
    replacement.connectToHost(QHostAddress::LocalHost, port);
    if (!replacement.waitForConnected(2000) ||
        first.write("BYE\n") != 4 ||
        !first.waitForBytesWritten(2000)) {
        std::fputs("FAIL: prepare rapid direct replacement\n", stderr);
        return false;
    }

    const bool clean = window.testReplaceDirectClientBeforeDisconnect();
    if (!clean) {
        std::fputs("FAIL: rapid direct replacement left a stale socket link\n",
                   stderr);
    }
    replacement.abort();
    first.abort();
    return clean;
}

bool runConnectedWindowShutdownCase()
{
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: listen for connected window shutdown\n", stderr);
        return false;
    }

    auto window = std::make_unique<MainWindow>();
    QTcpSocket *socket = window->testSocket();
    socket->connectToHost(QHostAddress::LocalHost, server.serverPort());
    if (!socket->waitForConnected(2000) ||
        !server.waitForNewConnection(2000)) {
        std::fputs("FAIL: connect for connected window shutdown\n", stderr);
        return false;
    }
    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    if (!peer) {
        std::fputs("FAIL: accept connected window shutdown peer\n", stderr);
        return false;
    }

    window.reset();
    return true;
}

bool runSubscriptionWriteFailureCase(MainWindow &window)
{
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: listen\n", stderr);
        return false;
    }

    QTcpSocket *socket = window.testSocket();
    socket->abort();
    socket->connectToHost(QHostAddress::LocalHost, server.serverPort());
    if (!socket->waitForConnected(2000) || !server.waitForNewConnection(2000)) {
        std::fputs("FAIL: connect\n", stderr);
        return false;
    }
    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    if (!peer || !window.testPrepareMqttGuestSession()) {
        std::fputs("FAIL: prepare guest session\n", stderr);
        return false;
    }

    window.testSetMqttWriteFailure(true);
    window.testFeedMqtt("meta", "H W 77", false);
    QCoreApplication::processEvents();
    if (socket->state() != QAbstractSocket::UnconnectedState) {
        socket->waitForDisconnected(2000);
    }

    bool ok = true;
    if (socket->state() != QAbstractSocket::UnconnectedState) {
        std::fputs("FAIL: MQTT SUBSCRIBE failure did not close link\n", stderr);
        ok = false;
    }
    if (window.testSessionReady() || window.testMqttOperational() ||
        !window.testMqttPendingSubacks().isEmpty() ||
        !window.testMqttActiveSubscriptions().isEmpty()) {
        std::fputs("FAIL: SUBSCRIBE failure left deferred MQTT state\n", stderr);
        ok = false;
    }
    window.testSetMqttWriteFailure(false);
    socket->abort();
    return ok;
}

bool runTxFailureCase(MainWindow &window)
{
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) {
        std::fputs("FAIL: prepare MQTT TX failure\n", stderr);
        return false;
    }

    window.testFeedMqtt("meta", "H W 77", true);
    QCoreApplication::processEvents();
    const QHash<uint16_t, QString> pending =
        window.testMqttPendingSubacks();
    if (pending.size() != 4) {
        std::fputs("FAIL: retained host did not request subscriptions\n",
                   stderr);
        return false;
    }
    acknowledgeSubscribes(window, pending);
    (void)takeMqttPackets(peer.get());
    if (!window.testMqttOperational()) {
        std::fputs("FAIL: retained host subscriptions did not activate\n",
                   stderr);
        return false;
    }

    if (!window.testEndAndRelinkMqttSession()) {
        std::fputs("FAIL: ENDED disabled later MQTT LINK_UP\n", stderr);
        return false;
    }

    window.testSetMqttWriteFailure(true);
    window.testFeedMqtt("meta", "H W 77", false);
    QCoreApplication::processEvents();
    if (window.testSocket()->state() != QAbstractSocket::UnconnectedState) {
        window.testSocket()->waitForDisconnected(2000);
    }
    const bool closed =
        window.testSocket()->state() == QAbstractSocket::UnconnectedState;
    if (!closed) {
        std::fputs("FAIL: MQTT SEND failure did not close link\n", stderr);
    }
    window.testSocket()->abort();
    return closed;
}

// Prepares first so handleSocketConnected sees MQTT mode and sends CONNECT.
bool connectMqttBootstrapUntilConnect(MainWindow &window, QTcpServer &server,
                                      std::unique_ptr<QTcpSocket> &peer)
{
    if (!window.testPrepareMqttGuestBootstrap() ||
        !server.listen(QHostAddress::LocalHost, 0)) {
        return false;
    }
    QTcpSocket *socket = window.testSocket();
    socket->abort();
    socket->connectToHost(QHostAddress::LocalHost, server.serverPort());
    if (!socket->waitForConnected(2000) ||
        !server.waitForNewConnection(2000)) {
        return false;
    }
    peer.reset(server.nextPendingConnection());
    if (peer == nullptr) {
        return false;
    }
    const QByteArray bytes = takeDirectBytes(peer.get());
    return !bytes.isEmpty() && static_cast<uint8_t>(bytes.at(0)) == 0x10u;
}

bool runMqttHandshakeTimeoutCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttBootstrapUntilConnect(window, server, peer)) {
        std::fputs("FAIL: MQTT bootstrap did not send CONNECT\n", stderr);
        return false;
    }
    const bool armed = window.testMqttHandshakeTimerActive();
    window.testExpireMqttHandshake();
    const bool failed =
        window.testSocket()->state() == QAbstractSocket::UnconnectedState;

    QTcpServer secondServer;
    std::unique_ptr<QTcpSocket> secondPeer;
    if (!connectMqttBootstrapUntilConnect(window, secondServer, secondPeer)) {
        std::fputs("FAIL: MQTT reconnect did not send CONNECT\n", stderr);
        return false;
    }
    window.testHandleMqttPacket(QByteArray("\x20\x02\x00\x00", 4));
    const bool stillArmed = window.testMqttHandshakeTimerActive();
    acknowledgeSubscribes(window, window.testMqttPendingSubacks());
    const bool disarmed = !window.testMqttHandshakeTimerActive();
    window.testSocket()->abort();

    const bool ok = armed && failed && stillArmed && disarmed;
    if (!ok) {
        std::fputs("FAIL: MQTT handshake timer did not arm, expire, or disarm\n",
                   stderr);
    }
    return ok;
}

bool waitForPeerBytes(QTcpSocket *peer, const QByteArray &needle)
{
    QElapsedTimer wait;
    wait.start();
    QByteArray bytes;
    while (wait.elapsed() < 1000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
        bytes.append(peer->readAll());
        if (bytes.contains(needle)) {
            return true;
        }
    }
    return false;
}

template <typename Predicate>
bool pumpUntil(Predicate done)
{
    QElapsedTimer wait;
    wait.start();
    while (!done() && wait.elapsed() < 1000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
    }
    return done();
}

bool runMqttControlWriteFailureCase()
{
    constexpr qint64 kSilence = 10001;
    MainWindow window;
    window.testShowLog();
    QTcpServer first;
    if (!window.testPrepareMqttGuestBootstrap() || !first.listen(QHostAddress::LocalHost, 0)) {
        return false;
    }
    window.testSetMqttWriteFailure(true);
    window.testSocket()->connectToHost(QHostAddress::LocalHost, first.serverPort());
    const bool connectFailed = pumpUntil([&] {
        return window.testLogText().contains(QStringLiteral("MQTT CONNECT send failed"));
    }) && window.testSocket()->state() == QAbstractSocket::UnconnectedState &&
         !window.testMqttHandshakeTimerActive();

    window.testSetMqttWriteFailure(false);
    QTcpServer second;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, second, peer)) return false;
    window.testSetMqttWriteFailure(true);
    window.testCheckMqttKeepalive(kSilence, 0);
    const bool pingFailed = window.testSocket()->state() == QAbstractSocket::UnconnectedState &&
                            !window.testMqttPingPending() &&
                            window.testLogText().contains(QStringLiteral("MQTT PINGREQ send failed"));
    if (!connectFailed || !pingFailed) {
        std::fputs("FAIL: MQTT control write failure left a connection or timer active\n", stderr);
    }
    return connectFailed && pingFailed;
}

// TX idle schedules a ping even with recent RX; later TX cannot answer it.
bool runMqttPingTimeoutCase()
{
    constexpr qint64 kSilence = 10001;
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) {
        std::fputs("FAIL: MQTT ping test peer did not connect\n", stderr);
        return false;
    }
    window.testCheckMqttKeepalive(0, kSilence);
    const bool txActive = !window.testMqttPingPending() &&
                          window.testSocket()->state() == QAbstractSocket::ConnectedState;
    window.testCheckMqttKeepalive(kSilence, 0);
    const bool pinged = waitForPeerBytes(peer.get(), QByteArray("\xC0\x00", 2)) &&
                        window.testMqttPingPending();
    peer->write(QByteArray("\x30\x05\x00\x01" "a" "zz", 7)); // a PUBLISH, not PINGRESP
    const bool received = pumpUntil([&] { return !window.testMqttPingPending(); });
    window.testCheckMqttKeepalive(kSilence, 0);
    const bool alive = waitForPeerBytes(peer.get(), QByteArray("\xC0\x00", 2)) &&
                       window.testMqttPingPending() &&
                       window.testSocket()->state() == QAbstractSocket::ConnectedState;
    // A real outbound packet resets TX idle, but must not answer the ping.
    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        99u, QByteArrayLiteral("a"), QByteArrayLiteral("zz"), false));
    const bool sent = waitForPeerBytes(peer.get(), QByteArray("\x40\x02\x00\x63", 4)) &&
                      window.testMqttPingPending();
    window.testCheckMqttKeepalive(0, kSilence);
    const bool failed =
        window.testSocket()->state() == QAbstractSocket::UnconnectedState;

    const bool ok = txActive && pinged && received && alive && sent && failed;
    if (!ok) {
        std::fputs("FAIL: MQTT PINGRESP timeout did not ping, stay alive, or fail\n",
                   stderr);
    }
    return ok;
}

// T-06: a QoS 1 PUBLISH that cannot be decoded is still acknowledged.
bool runUndecodablePublishAckCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) {
        std::fputs("FAIL: undecodable PUBLISH test peer did not connect\n", stderr);
        return false;
    }
    const QByteArray topic("NC1234/x");
    const QByteArray payload(300, 'p');
    const int remaining = 2 + topic.size() + 2 + payload.size();
    QByteArray big;
    big.append(char(0x32));
    big.append(char(0x80 | (remaining & 0x7f)));
    big.append(char(remaining >> 7));
    big.append(char(0x00));
    big.append(char(topic.size()));
    big.append(topic);
    big.append(char(0x12));
    big.append(char(0x34));
    big.append(payload);
    window.testHandleMqttPacket(big);
    const bool ok = waitForPeerBytes(peer.get(), QByteArray("\x40\x02\x12\x34", 4));
    if (!ok) {
        std::fputs("FAIL: undecodable QoS1 PUBLISH was not acknowledged\n", stderr);
    }
    return ok;
}

bool runLogPlainTextCase()
{
    MainWindow window;
    window.testShowLog();
    const QByteArray payload = QByteArrayLiteral("<b>X</b><img src=y> &lt;z&gt;");
    // encodeMqttPublish is always QoS 1, so packet id 0 would not encode.
    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        1u, QByteArrayLiteral("NC1234/t"), payload, false));
    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        2u, QByteArrayLiteral("NC1234/t"), QByteArrayLiteral("<!doctype html>"), false));
    const QString log = window.testLogText();
    const bool ok = log.contains(QStringLiteral("<b>X</b><img src=y> &lt;z&gt;")) &&
                    log.contains(QStringLiteral("<!doctype html>"));
    if (!ok) {
        std::fputs("FAIL: LOG did not show MQTT payload markup literally\n", stderr);
    }
    return ok;
}

bool runDirectIpHistoryCase()
{
    const QStringList initial = {
        QStringLiteral("192.168.0.2"),
        QStringLiteral("invalid"),
        QStringLiteral("192.168.0.3"),
        QStringLiteral("192.168.0.2"),
    };
    const QStringList expected = {
        QStringLiteral("192.168.0.3"),
        QStringLiteral("192.168.0.2"),
    };
    QSettings settings;
    settings.remove(kDirectIpHistorySettingsKey);
    settings.setValue(kDirectIpHistorySettingsKey,
                      directIpHistoryWith(initial, QStringLiteral(" 192.168.0.3 ")));
    settings.sync();

    QSettings restored;
    QStringList many;
    for (int octet = 1; octet <= kDirectIpHistoryMax; ++octet) {
        many.append(QStringLiteral("10.0.0.%1").arg(octet));
    }
    const QStringList capped = directIpHistoryWith(many, QStringLiteral("10.0.0.9"));
    const bool ok = restored.value(kDirectIpHistorySettingsKey).toStringList() == expected &&
                    capped.size() == kDirectIpHistoryMax &&
                    capped.at(0) == QStringLiteral("10.0.0.9") &&
                    capped.at(kDirectIpHistoryMax - 1) == QStringLiteral("10.0.0.7");
    restored.remove(kDirectIpHistorySettingsKey);
    restored.sync();
    if (!ok) {
        std::fputs("FAIL: Direct IP history did not persist unique valid entries\n", stderr);
    }
    return ok;
}

bool runEndpointSwitchCase()
{
    QSettings settings;
    settings.setValue("connection/mqtt", true);
    settings.setValue("connection/pcHost", false);
    settings.setValue("connection/host", "192.0.2.10");
    settings.setValue("connection/port", 1888);
    MainWindow window;
    QObject *root = window.testSocket()->parent();
    const auto radio = [root](const QString &text) -> QRadioButton * {
        for (auto *button : root->findChildren<QRadioButton *>()) {
            if (button->text() == text) return button;
        }
        return nullptr;
    };
    QLineEdit *endpoint = nullptr;
    for (auto *edit : root->findChildren<QLineEdit *>()) {
        if (edit->accessibleName() == "Host") endpoint = edit;
    }
    auto *port = root->findChild<QSpinBox *>();
    auto *mqtt = radio("MQTT"), *direct = radio("Direct"), *host = radio("Host"), *guest = radio("Guest");
    if (!port || !mqtt || !direct || !host || !guest || !endpoint ||
        !mqtt->isChecked() || port->value() != 1888 || endpoint->text() != "192.0.2.10") return false;
    direct->click();
    endpoint->setText("192.0.2.20");
    port->setValue(5123);
    host->click();
    mqtt->click();
    if (endpoint->text() != "192.0.2.10" || port->value() != 1888 || endpoint->isReadOnly()) return false;
    endpoint->setText("chess.lan");
    direct->click();
    if (!endpoint->isReadOnly()) return false;
    guest->click();
    if (endpoint->text() != "192.0.2.20" || port->value() != 5123) return false;
    mqtt->click();
    return endpoint->text() == "chess.lan" && port->value() == 1888;
}

bool runDirectRetryStatusCase()
{
    const bool ok =
        directRetryStatus(QAbstractSocket::ConnectionRefusedError,
                          QStringLiteral("Connection refused"), 3) ==
            QStringLiteral("Opponent not ready - retry 3 in 2 s") &&
        directRetryStatus(QAbstractSocket::UnknownSocketError, QString(), 1) ==
            QStringLiteral("Opponent not ready - retry 1 in 2 s") &&
        directRetryStatus(QAbstractSocket::NetworkError,
                          QStringLiteral("Host unreachable"), 2) ==
            QStringLiteral("Host unreachable - retry 2 in 2 s");
    if (!ok) {
        std::fputs("FAIL: DIRECT retry status hid the socket error\n", stderr);
    }
    return ok;
}

bool runCancelDirectThenMqttConnectsCase()
{
    QTcpServer silentDirect;
    QTcpServer mockMqtt;
    if (!silentDirect.listen(QHostAddress::LocalHost, 0) ||
        !mockMqtt.listen(QHostAddress::LocalHost, 0)) {
        return false;
    }
    MainWindow window;
    QObject *root = window.testSocket()->parent();
    const auto radio = [root](const QString &text) -> QRadioButton * {
        for (auto *button : root->findChildren<QRadioButton *>()) {
            if (button->text() == text) return button;
        }
        return nullptr;
    };
    QLineEdit *endpoint = nullptr;
    QLineEdit *room = nullptr;
    for (auto *edit : root->findChildren<QLineEdit *>()) {
        if (edit->accessibleName() == QStringLiteral("Host")) endpoint = edit;
        if (edit->accessibleName() == QStringLiteral("Room")) room = edit;
    }
    auto *port = root->findChild<QSpinBox *>();
    auto *mqtt = radio(QStringLiteral("MQTT"));
    auto *guest = radio(QStringLiteral("Guest"));
    if (!endpoint || !room || !port || !mqtt || !guest) return false;

    window.testStartDirectGuestConnection(QStringLiteral("127.0.0.1"),
                                          silentDirect.serverPort());
    if (!pumpUntil([&] { return silentDirect.hasPendingConnections(); })) {
        std::fputs("FAIL: direct guest did not connect before cancel\n", stderr);
        return false;
    }
    std::unique_ptr<QTcpSocket> directPeer(silentDirect.nextPendingConnection());
    // Cancel while still pre-HELLO connecting.
    window.testClickConnectButton();
    QCoreApplication::processEvents();

    // Now switch to MQTT and connect cleanly.
    mqtt->click();
    guest->click();
    endpoint->setText(QStringLiteral("127.0.0.1"));
    port->setValue(mockMqtt.serverPort());
    room->setText(QStringLiteral("NC1234"));
    window.testClickConnectButton();

    if (!pumpUntil([&] { return mockMqtt.hasPendingConnections(); })) {
        std::fputs("FAIL: MQTT after cancelled Direct did not connect\n", stderr);
        return false;
    }
    std::unique_ptr<QTcpSocket> mqttPeer(mockMqtt.nextPendingConnection());
    (void)pumpUntil([&] { return mqttPeer->bytesAvailable() > 0; });
    const QVector<QByteArray> packets = takeMqttPackets(mqttPeer.get());
    const bool sentConnect = mqttPacketCount(packets, 1u) == 1;
    window.testSocket()->abort();
    if (!sentConnect) {
        std::fputs("FAIL: MQTT after cancelled Direct did not send CONNECT\n", stderr);
    }
    return sentConnect;
}

bool runHostConnackSubscribesOwnPresenceCase()
{
    MainWindow window;
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) return false;

    QObject *root = window.testSocket()->parent();
    const auto radio = [root](const QString &text) -> QRadioButton * {
        for (auto *button : root->findChildren<QRadioButton *>()) {
            if (button->text() == text) return button;
        }
        return nullptr;
    };
    QLineEdit *endpoint = nullptr;
    QLineEdit *room = nullptr;
    for (auto *edit : root->findChildren<QLineEdit *>()) {
        if (edit->accessibleName() == QStringLiteral("Host")) endpoint = edit;
        if (edit->accessibleName() == QStringLiteral("Room")) room = edit;
    }
    auto *port = root->findChild<QSpinBox *>();
    auto *mqtt = radio(QStringLiteral("MQTT"));
    auto *host = radio(QStringLiteral("Host"));
    auto *white = radio(QStringLiteral("White"));
    if (!endpoint || !room || !port || !mqtt || !host || !white) return false;

    mqtt->click();
    host->click();
    white->click();
    endpoint->setText(QStringLiteral("127.0.0.1"));
    port->setValue(server.serverPort());
    room->setText(QStringLiteral("NCABCD"));
    window.testClickConnectButton();
    if (!pumpUntil([&] { return server.hasPendingConnections(); })) return false;
    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    (void)pumpUntil([&] { return peer->bytesAvailable() > 0; });
    if (mqttPacketCount(takeMqttPackets(peer.get()), 1u) != 1) return false;

    window.testHandleMqttPacket(QByteArray::fromHex("20020000"));
    QCoreApplication::processEvents();
    const QHash<uint16_t, QString> pending = window.testMqttPendingSubacks();
    QSet<QString> pendingSet;
    for (auto it = pending.cbegin(); it != pending.cend(); ++it) {
        pendingSet.insert(it.value());
    }
    const QSet<QString> expected = {
        QStringLiteral("meta"), QStringLiteral("b2w"),
        QStringLiteral("ack_w"), QStringLiteral("pres_b"),
        QStringLiteral("pres_w")};
    if (pending.size() != 5 || pendingSet != expected) {
        std::fputs("FAIL: Host CONNACK did not subscribe own presence topic\n", stderr);
        return false;
    }
    acknowledgeSubscribes(window, pending);
    const bool ok = window.testMqttOperational() &&
                    window.testMqttActiveSubscriptions() == expected;
    window.testSocket()->abort();
    if (!ok) {
        std::fputs("FAIL: Host MQTT subscriptions did not become operational\n", stderr);
    }
    return ok;
}

bool runOversizedMqttSocketPubackCase()
{
    MainWindow window;
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    if (!connectMqttTestPeer(window, server, peer)) return false;
    (void)takeMqttPackets(peer.get());

    const auto makeQos1Publish = [](int bodyLen, uint16_t packetId) {
        const QByteArray topic("netchesszx/v1/room/w2b");
        const int remaining = 2 + topic.size() + 2 + bodyLen;
        QByteArray frame;
        frame.append(char(0x32));
        int v = remaining;
        do {
            uint8_t b = static_cast<uint8_t>(v & 0x7f);
            v >>= 7;
            if (v != 0) b |= 0x80u;
            frame.append(static_cast<char>(b));
        } while (v != 0);
        frame.append(char(topic.size() >> 8));
        frame.append(char(topic.size() & 0xff));
        frame.append(topic);
        frame.append(char(packetId >> 8));
        frame.append(char(packetId & 0xff));
        frame.append(QByteArray(bodyLen, 'z'));
        return frame;
    };

    // >512 B QoS 1 PUBLISH and >=16 KiB QoS 1 PUBLISH sent in chunks over socket.
    const QByteArray med = makeQos1Publish(600, 0x0102u);
    const QByteArray huge = makeQos1Publish(16500, 0x0304u);
    for (const QByteArray &frame : {med, huge}) {
        for (qsizetype pos = 0; pos < frame.size(); pos += 43) {
            peer->write(frame.mid(pos, 43));
            peer->flush();
            QCoreApplication::processEvents();
        }
    }
    // One buffer: both PUBACKs may arrive in a single read.
    const QByteArray medAck("\x40\x02\x01\x02", 4);
    const QByteArray hugeAck("\x40\x02\x03\x04", 4);
    QByteArray acks;
    (void)pumpUntil([&] {
        acks.append(peer->readAll());
        return acks.contains(medAck) && acks.contains(hugeAck);
    });
    const bool ackedMed = acks.contains(medAck);
    const bool ackedHuge = acks.contains(hugeAck);
    const bool stillConnected = window.testSocket()->state() == QAbstractSocket::ConnectedState;

    // PUBACK write failure must fail the MQTT connection.
    window.testSetMqttWriteFailure(true);
    window.testHandleMqttPacket(DesktopTransportCodec::encodeMqttPublish(
        55u, QByteArrayLiteral("netchesszx/v1/room/meta"), QByteArrayLiteral("PING"), false));
    const bool pubackFailClosed = window.testSocket()->state() == QAbstractSocket::UnconnectedState;
    window.testSetMqttWriteFailure(false);

    if (!ackedMed || !ackedHuge || !stillConnected || !pubackFailClosed) {
        std::fprintf(stderr, "FAIL: oversized MQTT PUBACK med=%d huge=%d conn=%d fail=%d\n",
                     ackedMed, ackedHuge, stillConnected, pubackFailClosed);
        return false;
    }
    return true;
}

bool runGameOverPromptAndControlBlockCase()
{
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) return false;
    MainWindow window;
    window.testStartDirectGuestConnection(QStringLiteral("127.0.0.1"), server.serverPort());
    if (!pumpUntil([&] { return server.hasPendingConnections(); })) return false;
    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    if (!peer || takeDirectBytes(peer.get()) != QByteArrayLiteral("HELLO DIRECT GUEST\n")) {
        return false;
    }
    if (peer->write("HELLO DIRECT HOST WHITE=GUEST\n") <= 0 || !peer->waitForBytesWritten(2000) ||
        !pumpUntil([&] { return window.testSessionReady(); })) {
        return false;
    }
    (void)takeDirectBytes(peer.get());
    if (peer->write("GAME START WHITE=GUEST\n") <= 0 || !peer->waitForBytesWritten(2000)) {
        return false;
    }
    if (!waitForPeerBytes(peer.get(), QByteArrayLiteral("ACK GAME START\n"))) return false;

    const auto playLocal = [&](const char *move, const char *ack) {
        window.testSubmitChat(QString::fromLatin1(move));
        if (!waitForPeerBytes(peer.get(), QByteArray(move) + '\n')) return false;
        return peer->write(ack) > 0 && peer->waitForBytesWritten(2000);
    };
    const auto playRemote = [&](const char *move, const char *ackNeedle) {
        if (peer->write(move) <= 0 || !peer->waitForBytesWritten(2000)) return false;
        return waitForPeerBytes(peer.get(), QByteArray(ackNeedle));
    };

    if (!playLocal("f2f3", "ACK 1\n") || !playRemote("MOVE 2 e7e5\n", "ACK 2") ||
        !playLocal("g2g4", "ACK 3\n") ||
        !pumpUntil([&] {
            return window.testRestoreUiIdle() &&
                   window.testTurnLabelText() == QStringLiteral("BLACK TO MOVE");
        })) {
        std::fputs("FAIL: setup Fool's Mate opening\n", stderr);
        return false;
    }

    // Open Draw confirmation modal, and deliver checkmate while it is open.
    bool drawSent = false;
    bool modalClosed = false;
    bool mateSent = false;
    // Poll until the modal is up: a slow runner may open it after 30 ms.
    QTimer mateTimer;
    QElapsedTimer mateWait;
    mateWait.start();
    QObject::connect(&mateTimer, &QTimer::timeout, [&]() {
        if (QApplication::activeModalWidget() != nullptr) {
            mateSent = peer->write("MOVE 4 d8h4\n") > 0;
            peer->flush();
            mateTimer.stop();
        } else if (mateWait.elapsed() > 2000) {
            mateTimer.stop();
        }
    });
    mateTimer.start(10);
    const bool drawOpened = window.testClickDrawButton();
    mateTimer.stop();
    // One buffer: the mate ACK may arrive in the same read as anything else.
    QByteArray afterModal;
    QCoreApplication::processEvents();
    afterModal.append(peer->readAll());
    modalClosed = QApplication::activeModalWidget() == nullptr;
    const bool mateAcked = mateSent && pumpUntil([&] {
        afterModal.append(peer->readAll());
        return afterModal.contains("ACK 4 Qh4#\n");
    });
    drawSent = afterModal.contains("DRAW\n");

    // Late remote DRAW while gameOver_ must be rejected without opening a prompt.
    peer->write("DRAW\n");
    peer->flush();
    const bool lateDrawRejected = waitForPeerBytes(peer.get(), QByteArrayLiteral("NACK DRAW\n")) &&
                                  QApplication::activeModalWidget() == nullptr;

    // Late local /resign and /draw must not send anything.
    window.testSubmitChat(QStringLiteral("/resign"));
    window.testSubmitChat(QStringLiteral("/draw"));
    QCoreApplication::processEvents();
    const QByteArray extra = peer->readAll();
    const bool lateLocalBlocked = !extra.contains("RESIGN") && !extra.contains("DRAW") &&
                                  QApplication::activeModalWidget() == nullptr;

    // 2D click blocked when gameStatsVisible().
    QObject *root = window.testSocket()->parent();
    auto *board = root->findChild<BoardWidget *>(QStringLiteral("boardFrame"));
    auto *statsBtn = [&]() -> QPushButton * {
        for (auto *b : root->findChildren<QPushButton *>()) {
            if (b->accessibleName() == QStringLiteral("Game stats")) return b;
        }
        return nullptr;
    }();
    bool statsBlocked = false;
    if (board && statsBtn) {
        statsBtn->click();
        QCoreApplication::processEvents();
        for (auto *b : board->findChildren<QPushButton *>()) {
            if (b->accessibleName().startsWith(QStringLiteral("Board square "))) {
                b->click();
                break;
            }
        }
        statsBlocked = board->gameStatsVisible() &&
                       board->selection().selectedRow < 0;
        statsBtn->click();
    }

    // Post-game RESET from peer must still open the restart prompt.
    QTimer::singleShot(100, [&]() {
        if (auto *box = qobject_cast<QMessageBox *>(QApplication::activeModalWidget())) {
            box->button(QMessageBox::Yes)->click();
        }
    });
    peer->write("RESET\n");
    peer->flush();
    const bool restartPromptWorked = waitForPeerBytes(peer.get(), QByteArrayLiteral("ACK RESET\n"));

    window.testSocket()->abort();
    peer->abort();
    const bool ok = drawOpened && !drawSent && modalClosed && mateAcked &&
                    lateDrawRejected && lateLocalBlocked && statsBlocked && restartPromptWorked;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: D-004/D-005 opened=%d drawSent=%d closed=%d mate=%d "
                     "lateDraw=%d lateLocal=%d stats=%d restart=%d\n",
                     drawOpened, drawSent, modalClosed, mateAcked,
                     lateDrawRejected, lateLocalBlocked, statsBlocked, restartPromptWorked);
    }
    return ok;
}

bool runPreferencesMorphAndSavedGamesDeselectCase()
{
    QTemporaryDir savesDir;
    if (!savesDir.isValid()) return false;

    MainWindow window;
    window.testSetSavesDirectory(savesDir.path());
    QObject *root = window.testSocket()->parent();
    auto *board = root->findChild<BoardWidget *>(QStringLiteral("boardFrame"));
    auto *prefsBtn = [&]() -> QToolButton * {
        for (auto *b : root->findChildren<QToolButton *>()) {
            if (b->accessibleName() == QStringLiteral("Preferences")) return b;
        }
        return nullptr;
    }();
    if (!board || !prefsBtn) return false;

    // Ensure 2D mode, pieces visible, animations settled.
    board->setView3d(false);
    board->stopAnimations();
    board->setPiecesVisible(true);
    board->refresh();

    const QStringList sets = PieceRenderer::pieceSets();
    if (sets.size() < 2) return false;
    auto findSquare = [board](const QString &sq) -> QPushButton * {
        for (auto *b : board->findChildren<QPushButton *>()) {
            if (b->accessibleName() == QStringLiteral("Board square ") + sq) return b;
        }
        return nullptr;
    };
    QPushButton *h1Before = findSquare(QStringLiteral("H1"));
    QPushButton *a8Before = findSquare(QStringLiteral("A8"));
    if (!h1Before || !a8Before) return false;
    const QImage oldH1Icon = h1Before->icon().pixmap(50, 50).toImage();
    const QImage oldA8Icon = a8Before->icon().pixmap(50, 50).toImage();

    // Change piece set via Preferences dialog in 2D mode: morph must stay alive on tick 0.
    const QString prevSet = PieceRenderer::pieceSet();
    const QString targetSet = prevSet == sets.first() ? sets.at(1) : sets.first();
    QTimer::singleShot(0, [&]() {
        if (auto *dlg = qobject_cast<QDialog *>(QApplication::activeModalWidget())) {
            for (auto *combo : dlg->findChildren<QComboBox *>()) {
                const int idx = combo->findData(targetSet);
                if (idx >= 0) {
                    combo->setCurrentIndex(idx);
                    break;
                }
            }
            dlg->accept();
        }
    });
    prefsBtn->click();
    bool timerRunning = false;
    for (QTimer *t : board->findChildren<QTimer *>()) {
        if (t->isActive()) timerRunning = true;
    }
    const QImage h1DuringMorph = h1Before->icon().pixmap(50, 50).toImage();
    const QImage a8DuringMorph = a8Before->icon().pixmap(50, 50).toImage();
    const bool morphNotKilled = timerRunning && h1DuringMorph == oldH1Icon &&
                                a8DuringMorph != oldA8Icon;
    board->stopAnimations();

    // In 3D mode, changing piece set must skip morph animation altogether.
    board->setView3d(true);
    const QString restoreSet = prevSet.isEmpty() ? sets.first() : prevSet;
    QTimer::singleShot(0, [&]() {
        if (auto *dlg = qobject_cast<QDialog *>(QApplication::activeModalWidget())) {
            for (auto *cb : dlg->findChildren<QCheckBox *>()) {
                if (cb->text() == QStringLiteral("3D board")) cb->setChecked(true);
            }
            for (auto *combo : dlg->findChildren<QComboBox *>()) {
                const int idx = combo->findData(restoreSet);
                if (idx >= 0) {
                    combo->setCurrentIndex(idx);
                    break;
                }
            }
            dlg->accept();
        }
    });
    prefsBtn->click();
    bool anyTimerIn3d = false;
    for (QTimer *t : board->findChildren<QTimer *>()) {
        if (t->isActive()) anyTimerIn3d = true;
    }
    // Restore 2D preference cleanly in settings and UI.
    QSettings settings;
    settings.remove(QStringLiteral("appearance"));
    emit board->view3dToggleRequested();

    // Saved games deselection test: connect Direct peer so Load game is enabled.
    QTcpServer server;
    if (!server.listen(QHostAddress::LocalHost, 0)) return false;
    window.testStartDirectGuestConnection(QStringLiteral("127.0.0.1"), server.serverPort());
    if (!pumpUntil([&] { return server.hasPendingConnections(); })) return false;
    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    if (!peer || takeDirectBytes(peer.get()) != QByteArrayLiteral("HELLO DIRECT GUEST\n") ||
        peer->write("HELLO DIRECT HOST WHITE=HOST\n") <= 0 ||
        !peer->waitForBytesWritten(2000) ||
        !pumpUntil([&] { return window.testSessionReady(); })) {
        return false;
    }
    const QString slotPath = SaveGameStore::slotFilePath(
        savesDir.path(), SaveGameStore::slotBaseName(1, QDateTime::currentDateTime()));
    if (!window.testWriteSaveFilePath(slotPath)) return false;

    QPushButton *loadGameBtn = nullptr;
    for (auto *b : root->findChildren<QPushButton *>()) {
        if (b->accessibleName() == QStringLiteral("Load game")) loadGameBtn = b;
    }
    if (!loadGameBtn || !loadGameBtn->isEnabled()) return false;

    bool selectedEnabled = false;
    bool deselectedDisabled = false;
    QTimer::singleShot(0, [&]() {
        if (auto *dlg = qobject_cast<QDialog *>(QApplication::activeModalWidget())) {
            auto *table = dlg->findChild<QTableWidget *>();
            QPushButton *loadBtn = nullptr;
            QPushButton *eraseBtn = nullptr;
            for (auto *b : dlg->findChildren<QPushButton *>()) {
                if (b->text() == QStringLiteral("Load")) loadBtn = b;
                if (b->text() == QStringLiteral("Erase")) eraseBtn = b;
            }
            if (table && loadBtn && eraseBtn) {
                table->selectRow(0);
                selectedEnabled = loadBtn->isEnabled() && eraseBtn->isEnabled();
                table->selectionModel()->clearSelection();
                deselectedDisabled = table->currentRow() == 0 &&
                                     !loadBtn->isEnabled() && !eraseBtn->isEnabled();
            }
            dlg->reject();
        }
    });
    loadGameBtn->click();
    window.testSocket()->abort();
    peer->abort();
    window.testSetSavesDirectory(QString());

    const bool ok = morphNotKilled && !anyTimerIn3d && selectedEnabled && deselectedDisabled;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: D-011 morphNotKilled=%d anyTimer3d=%d sel=%d desel=%d\n",
                     morphNotKilled, anyTimerIn3d, selectedEnabled, deselectedDisabled);
    }
    return ok;
}
} // namespace

int main(int argc, char *argv[])
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) {
        qputenv("QT_QPA_PLATFORM", QByteArrayLiteral("offscreen"));
    }
    QApplication app(argc, argv);
    QApplication::setApplicationName(QStringLiteral("ShatranjMqttTxFailureTest"));
    QApplication::setOrganizationName(QStringLiteral("NetChessZXTests"));

    QTemporaryDir profile;
    if (!profile.isValid()) return 1;
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, profile.path());
    if (!runEndpointSwitchCase()) {
        std::fputs("FAIL: switching transport or role lost the endpoint or port\n", stderr);
        return 1;
    }
    QSettings().remove("connection");
    if (!runDirectIpHistoryCase()) {
        return 1;
    }
    if (!runDirectRetryStatusCase()) {
        return 1;
    }
    MainWindow window;
    if (!window.testStatusBarAligned()) {
        std::fputs("FAIL: status bar is not aligned to board controls\n", stderr);
        return 1;
    }
    if (!window.testBoardFullScreen()) {
        std::fputs("FAIL: 3D board full screen\n", stderr);
        return 1;
    }
    if (!window.testSessionEndPresentation()) {
        std::fputs("FAIL: session end cause presentation\n", stderr);
        return 1;
    }
    if (!window.testResignRestartUiProjection() ||
        !window.testGameStatsProjection() ||
        !window.testRestoredMoveProjection() ||
        !runMqttClientIdCase(window) ||
        !runMqttPreSubackReplayCase() ||
        !runMqttSubscriptionTransitionCase() ||
        !runMqttHostPeerReplacementCase() ||
        !runMqttRestoreReplacementUiCase() ||
        !runDirectRetryReconnectCase(window) ||
        !runDirectRemoteMoveFlashCancellationCase() ||
        !runDirectHostPreHelloCancelCase() ||
        !runDirectHostRapidReplacementCase() ||
        !runMqttGuestHostReplacementCase() ||
        !runConnectedWindowShutdownCase() ||
        !runSubscriptionWriteFailureCase(window) ||
        !runTxFailureCase(window) ||
        !runDirectPlayerNameCase() ||
        !runMqttHandshakeTimeoutCase() ||
        !runMqttControlWriteFailureCase() ||
        !runMqttPingTimeoutCase() ||
        !runUndecodablePublishAckCase() ||
        !runLogPlainTextCase() ||
        !runCancelDirectThenMqttConnectsCase() ||
        !runHostConnackSubscribesOwnPresenceCase() ||
        !runOversizedMqttSocketPubackCase() ||
        !runGameOverPromptAndControlBlockCase() ||
        !runPreferencesMorphAndSavedGamesDeselectCase()) {
        return 1;
    }
    std::puts("pc mqtt lifecycle, tx failure, and direct retry policy: ok");
    return 0;
}
