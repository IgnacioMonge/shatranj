#include "pc/client/desktop_session_controller.h"

#include <QCoreApplication>
#include <QPair>

#include <cstdio>

static int failures;

static void check(bool ok, const char *label)
{
    if (!ok) {
        std::printf("FAIL: %s\n", label);
        ++failures;
    }
}

// A counter game uses the existing wire envelope, but no chess rules or codec.
static void testGamePorts(DesktopSessionController::Mode mode)
{
    using Mode = DesktopSessionController::Mode;
    std::printf("game ports: %s\n", mode == Mode::Direct ? "DIRECT" : "MQTT");
    DesktopSessionController controller;
    QVector<QPair<QByteArray, QByteArray>> sent;
    int counter = 0;
    int remoteMoves = 0;
    int localMoves = 0;
    int restores = 0;
    int takebacks = 0;
    uint8_t status = 0u;
    uint8_t decisionId = 0u;
    uint8_t decisionControl = 0u;

    DesktopSessionController::Callbacks callbacks;
    callbacks.send = [&](Mode transport, const SessionAction &action,
                         const QByteArray &payload) {
        check(transport == mode, "send keeps the selected transport");
        const QByteArray topic = mode == Mode::Mqtt
            ? controller.mqttTopicSuffixForRoute(action.data.send.route)
            : QByteArray();
        sent.append(qMakePair(topic, payload));
        return true;
    };
    callbacks.sessionChanged = [&](uint8_t changed, uint8_t) {
        status = changed;
    };
    callbacks.decision = [&](uint8_t id, uint8_t control, uint16_t) {
        decisionId = id;
        decisionControl = control;
    };
    callbacks.error = [&](const QString &message) {
        std::printf("controller error: %s\n", qPrintable(message));
        ++failures;
    };
    callbacks.game = [&](Mode transport, uint8_t kind, uint8_t deliveryId,
                         uint16_t value, const QByteArray &payload,
                         QVector<DesktopSessionFollowup> &followups) {
        check(transport == mode, "game port keeps the selected transport");
        bool accepted;
        switch (kind) {
        case SESSION_DELIVER_REMOTE_MOVE:
            ++remoteMoves;
            accepted = payload == "a1a2";
            if (accepted) {
                ++counter;
            }
            followups.append(DesktopSessionFollowup{
                SESSION_EV_GAME_RESULT, deliveryId,
                static_cast<uint8_t>(accepted ? SESSION_GAME_ACCEPTED
                                              : SESSION_GAME_REJECTED),
                value, accepted ? QByteArray() : QByteArray("INVALID")});
            break;
        case SESSION_DELIVER_LOCAL_MOVE:
            check(payload == "a1a2", "local move reaches the game unchanged");
            ++localMoves;
            ++counter;
            break;
        case SESSION_DELIVER_TAKEBACK:
            ++takebacks;
            check(counter == value, "takeback identifies the applied turn");
            --counter;
            followups.append(DesktopSessionFollowup{
                SESSION_EV_GAME_RESULT, deliveryId, SESSION_GAME_ACCEPTED,
                value, QByteArray()});
            break;
        case SESSION_DELIVER_RESTORE: {
            ++restores;
            const QByteArray decoded = QByteArray::fromBase64(payload);
            accepted = decoded.size() == SESSION_RESTORE_BYTES / 4 * 3 &&
                       decoded.startsWith("COUNT");
            if (accepted) {
                counter = static_cast<unsigned char>(decoded.at(5));
            }
            followups.append(DesktopSessionFollowup{
                SESSION_EV_GAME_RESULT, deliveryId,
                static_cast<uint8_t>(accepted ? SESSION_GAME_ACCEPTED
                                              : SESSION_GAME_REJECTED),
                static_cast<uint16_t>(counter),
                accepted ? QByteArray(1, static_cast<char>(SESSION_PHASE_ACTIVE))
                         : QByteArray("INVALID")});
            break;
        }
        default:
            break;
        }
    };
    controller.setCallbacks(callbacks);

    auto receive = [&](const QByteArray &payload,
                       const QByteArray &topic = "w2b", bool retained = false) {
        sent.clear();
        if (mode == Mode::Direct) {
            controller.receiveDirect(1u, payload);
            controller.pump();
        } else {
            check(controller.receiveMqtt(1u, topic, retained, payload),
                  "known MQTT route is accepted");
        }
    };
    auto hasSent = [&](const QByteArray &payload, const QByteArray &topic) {
        return sent.contains(qMakePair(mode == Mode::Mqtt ? topic : QByteArray(),
                                      payload));
    };
    auto acceptDecision = [&](uint8_t control) {
        check(decisionId != 0u && decisionControl == control,
              "game control requires a correlated user decision");
        controller.submitUserDecision(decisionId, SESSION_DECISION_ACCEPT);
        decisionId = 0u;
        decisionControl = 0u;
    };
    auto restore = [&](const QByteArray &snapshot) {
        receive("RQ");
        acceptDecision(SESSION_REQUEST_RESTORE);
        check(hasSent("RY", "b2w"), "restore consent precedes snapshot delivery");
        receive(QByteArray("RS00 ") + snapshot.left(30));
        receive(QByteArray("RS01 ") + snapshot.mid(30));
    };

    check(mode == Mode::Direct
              ? controller.initializeDirect(SESSION_ROLE_GUEST, SESSION_COLOR_UNKNOWN)
              : controller.initializeMqtt(SESSION_ROLE_GUEST, SESSION_COLOR_UNKNOWN, 0u),
          "initialize counter game session");
    controller.linkUp(1u);
    if (mode == Mode::Direct) {
        receive("HELLO DIRECT HOST WHITE=HOST");
    } else {
        receive("H W 77", "meta");
    }
    check(status == SESSION_CHANGED_READY, "counter game reaches READY");
    receive(mode == Mode::Direct ? "GAME START WHITE=HOST" : "GAME START", "meta");
    check(status == SESSION_CHANGED_STARTED && hasSent("ACK GAME START", "b2w"),
          "counter game starts through the shared session");

    if (mode == Mode::Mqtt) {
        receive("MOVE 1 a1a2", "w2b", true);
        check(counter == 0 && remoteMoves == 0,
              "retained move cannot reach the game port");
    }
    receive("MOVE 1 a1a2");
    check(counter == 1 && remoteMoves == 1 && hasSent("ACK 1", "ack_w"),
          "game accepts a move illegal in the initial chess position");
    receive("MOVE 1 a1a2");
    check(counter == 1 && remoteMoves == 1 && hasSent("ACK 1", "ack_w"),
          "duplicate move is acknowledged without applying it twice");
    receive("MOVE 2 b1b2");
    check(counter == 1 && remoteMoves == 2 && hasSent("NACK 2 INVALID", "ack_w"),
          "game rejection preserves state and returns its reason");

    sent.clear();
    controller.submitLocalRequest(SESSION_REQUEST_MOVE, 0u, "a1a2", SESSION_PHASE_ACTIVE);
    check(counter == 1 && localMoves == 0 && hasSent("MOVE 2 a1a2", "b2w"),
          "local move waits for peer acceptance");
    receive("ACK 2", "ack_b");
    check(counter == 2 && localMoves == 1, "peer ACK commits the local game move");
    receive("TAKEBACK 2");
    acceptDecision(SESSION_REQUEST_TAKEBACK);
    check(counter == 1 && takebacks == 1 && hasSent("ACK 2", "ack_w"),
          "takeback delegates state rollback to the game");

    restore(QByteArray(SESSION_RESTORE_BYTES, 'A'));
    check(counter == 1 && restores == 1 && hasSent("RN", "b2w"),
          "game rejects a snapshot in another format without changing state");
    QByteArray snapshot(SESSION_RESTORE_BYTES / 4 * 3, '\0');
    snapshot.replace(0, 5, "COUNT");
    snapshot[5] = 7;
    restore(snapshot.toBase64());
    check(counter == 7 && restores == 2 && hasSent("RA", "b2w"),
          "restore applies the game's own snapshot codec");
    sent.clear();
    controller.submitLocalRequest(SESSION_REQUEST_MOVE, 0u, "a1a2", SESSION_PHASE_ACTIVE);
    check(hasSent("MOVE 8 a1a2", "b2w"),
          "restored phase and turn feed the shared session sequence");
    receive("ACK 8", "ack_b");
    check(counter == 8 && localMoves == 2, "play resumes after custom restore");
    controller.linkDown(1u);
    check(status == SESSION_CHANGED_ENDED, "transport loss ends the game session");
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    testGamePorts(DesktopSessionController::Mode::Direct);
    testGamePorts(DesktopSessionController::Mode::Mqtt);
    return failures == 0 ? 0 : 1;
}
