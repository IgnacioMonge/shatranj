#include "pc/client/board_widget.h"
#include "pc/client/chess_helpers.h"
#include "pc/client/main_window.h"
#include "pc/client/save_game_store.h"
#include "common/chess/legal.h"

#include <QApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QKeyEvent>
#include <QMessageBox>
#include <QPushButton>
#include <QSettings>
#include <QTcpServer>
#include <QTemporaryDir>
#include <QToolButton>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <stdexcept>

static void check(bool ok, const char *message)
{
    if (!ok) throw std::runtime_error(message);
}

static bool waitUntil(const std::function<bool()> &done, int timeout = 2000)
{
    QElapsedTimer timer;
    timer.start();
    while (!done() && timer.elapsed() < timeout) QApplication::processEvents();
    return done();
}

static void key(QWidget *widget, int code)
{
    QKeyEvent press(QEvent::KeyPress, code, Qt::NoModifier);
    QApplication::sendEvent(widget, &press);
}

static QPushButton *square(BoardWidget *board, const QString &name)
{
    for (auto *button : board->findChildren<QPushButton *>()) {
        if (button->accessibleName() == "Board square " + name.toUpper()) return button;
    }
    throw std::runtime_error("missing square");
}

static void promotionGame(bool white, const QString &directory)
{
    QTcpServer server;
    check(server.listen(QHostAddress::LocalHost, 0), "listen");
    MainWindow window;
    window.testSetSavesDirectory(directory);
    window.showNormal();
    window.testStartDirectGuestConnection("127.0.0.1", server.serverPort());
    check(waitUntil([&]() { return server.hasPendingConnections(); }), "connect");
    std::unique_ptr<QTcpSocket> peer(server.nextPendingConnection());
    QByteArray received;
    const auto drain = [&]() { received += peer->readAll(); };
    const auto expect = [&](const QByteArray &text) {
        check(waitUntil([&]() { drain(); return received.contains(text); }), text.constData());
    };
    const auto send = [&](const QByteArray &text) {
        check(peer->write(text) == text.size() && peer->waitForBytesWritten(2000), "peer write");
    };
    expect("HELLO DIRECT GUEST\n");
    send(white ? "HELLO DIRECT HOST WHITE=GUEST\n" : "HELLO DIRECT HOST WHITE=HOST\n");
    check(waitUntil([&]() { return window.testSessionReady(); }), "ready");

    BoardWidget *board = nullptr;
    for (auto *top : QApplication::topLevelWidgets()) {
        if (auto *found = top->findChild<BoardWidget *>("boardFrame")) board = found;
    }
    check(board != nullptr, "board");
    netchesszx_save_state_t state = {};
    std::memset(state.cells, '.', sizeof(state.cells));
    state.cells[0] = 'k';
    state.cells[56] = 'K';
    const int from = white ? 11 : 52, to = white ? 4 : 60;
    state.cells[from] = white ? 'P' : 'p';
    if (white) state.cells[to] = 'r';
    state.side = white ? NETCHESSZX_SAVE_SIDE_WHITE : NETCHESSZX_SAVE_SIDE_BLACK;
    state.ply = white ? 20 : 21;
    state.host_color = white ? NETCHESSZX_SAVE_HOST_BLACK : NETCHESSZX_SAVE_HOST_WHITE;
    state.ep = NETCHESSZX_SAVE_EP_NONE;
    state.flags = NETCHESSZX_SAVE_FLAG_ACTIVE;
    check(SaveGameStore::write(directory + "/promotion.stj", state), "save fixture");
    const QString source = white ? "d7" : "e2", destination = white ? "e8" : "e1";
    const auto load = [&]() {
        received.clear();
        window.testSubmitChat("/load promotion");
        expect("RQ\n");
        send("RY\n");
        check(waitUntil([&]() { drain(); return received.contains("RS00 ") && received.contains("RS01 "); }), "snapshot chunks");
        send("RA\n");
        check(waitUntil([&]() { return window.testRestoreUiIdle(); }), "restore finished");
        board->stopAnimations();
        board->refresh();
        drain();
        received.clear();
    };
    const auto begin = [&]() {
        square(board, source)->click();
        square(board, destination)->click();
        check(board->isPromoting(), "promotion started without modal dialog");
        check(QApplication::activeModalWidget() == nullptr, "no promotion modal");
        check(window.testChatDraft().isEmpty(), "input stays blank");
        check(window.testStatusContextText().contains("Q/R/B/N OR ARROWS + ENTER"), "notification help");
    };
    const auto unchanged = [&]() {
        // Saving is disabled while awaiting ACK; inspect the domain state directly.
        CompactRulesState rules = {};
        char cells[64];
        check(netchesszx_rules_save(&rules, sizeof(rules)) == 0, "observe rules position");
        ChessHelpers::asciiBoardFromCompact(rules.board, cells);
        check(std::memcmp(state.cells, cells, sizeof(cells)) == 0, "preview/awaiting ACK never changes position");
    };

    for (int choice = 0; choice < 4; ++choice) {
        load();
        if (choice == 0) {
            const QString king = white ? "a1" : "a8";
            const QString target = white ? "b1" : "b8";
            square(board, king)->click();
            square(board, target)->click();
            const QString ordinary = king + target;
            check(window.testChatDraft() == ordinary, "ordinary move selected");
            window.testSubmitChat(ordinary + "q");
            check(window.testChatDraft() == ordinary + "q" &&
                  window.testStatusContextText().contains("Illegal move"), "reject edited promotion suffix locally");
        }
        begin();
        if (choice == 0) {
            key(square(board, destination), Qt::Key_Escape);
            check(!board->isPromoting(), "Esc cancels");
            unchanged();
            drain();
            check(!received.contains("MOVE "), "cancel sends no move");
            begin();
            send("DRAW\n");
            check(waitUntil([&]() { return !board->isPromoting(); }), "remote prompt cancels preview");
            auto *box = qobject_cast<QMessageBox *>(QApplication::activeModalWidget());
            check(box != nullptr, "remote draw prompt");
            box->button(QMessageBox::No)->click();
            expect("NACK DRAW\n");
            check(waitUntil([&]() { return window.testRestoreUiIdle(); }), "draw rejected");
            received.clear();
            begin();
        }
        if (choice == 3) key(square(board, destination), Qt::Key_N);
        unchanged();
        send("PING\n");
        expect("ACK PING\n");
        check(board->isPromoting() && !received.contains("MOVE "), "selection keeps session alive without sending");
        check(window.testChatDraft().isEmpty() &&
              window.testStatusContextText().contains("ESC: CANCEL"), "persistent help and blank input");
        if (choice == 3) {
            const QString artifacts = qEnvironmentVariable("SHATRANJ_TEST_ARTIFACT_DIR");
            if (!artifacts.isEmpty()) {
                check(QDir().mkpath(artifacts), "screenshot directory");
                check(board->window()->grab().save(artifacts + (white ? "/white.png" : "/black.png")), "screenshot");
            }
        }
        const char piece = "qrbn"[choice];
        const QByteArray move = QByteArray("MOVE ") + QByteArray::number(state.ply + 1) + ' ' +
            (source + destination).toLatin1() + piece + '\n';
        if (choice == 1 || choice == 2) {
            auto *picker = board->findChild<QWidget *>("promotionPicker");
            check(picker && picker->isVisible(), "promotion picker visible");
            for (auto *button : picker->findChildren<QToolButton *>()) {
                if (button->text() == QString(QChar(piece)).toUpper()) {
                    button->click();
                    break;
                }
            }
        } else {
            key(square(board, destination), choice == 3 ? Qt::Key_Enter : Qt::Key_Return);
        }
        expect(move);
        check(received.count("MOVE ") == 1 && !board->isPromoting(), "one move on confirmation");
        unchanged();
        send(QByteArray("ACK ") + QByteArray::number(state.ply + 1) + '\n');
        check(waitUntil([&]() {
            const QString turn = window.testTurnLabelText();
            return turn.endsWith(" TO MOVE") || turn == "OPPONENT IN CHECK";
        }), "ACK committed");
        netchesszx_save_state_t saved = {};
        const QString committed = directory + QString("/committed-%1-%2.stj").arg(white).arg(choice);
        check(window.testWriteSaveFilePath(committed) &&
              SaveGameStore::read(committed, &saved), "read committed save");
        check(saved.cells[from] == '.' && saved.cells[to] == (white ? piece - 'a' + 'A' : piece), "chosen piece committed");
    }
    load();
    begin();
    peer->abort();
    check(waitUntil([&]() { return !board->isPromoting(); }), "disconnect cancels");
}

int main(int argc, char **argv)
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "offscreen");
    QApplication app(argc, argv);
    QTemporaryDir directory;
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, directory.path());
    QCoreApplication::setOrganizationName("NetChessZXTests");
    QCoreApplication::setApplicationName("PromotionSelection");
    try {
        promotionGame(true, directory.path());
        promotionGame(false, directory.path());
    } catch (const std::exception &error) {
        std::fprintf(stderr, "FAIL: %s\n", error.what());
        return 1;
    }
    return 0;
}
