// Game flow with Stockfish playing this side, end to end: a scripted DIRECT
// peer on a loopback socket and the fake UCI engine built next to this test
// (argv[1]). SHATRANJ_TEST_REAL_STOCKFISH opts into the official installer
// and plays a short game with its executable in an isolated test profile.

#include <QAbstractButton>
#include <QApplication>
#include <QByteArray>
#include <QCoreApplication>
#include <QDateTime>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QHostAddress>
#include <QMessageBox>
#include <QPushButton>
#include <QSettings>
#include <QStandardPaths>
#include <QString>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QTimer>
#include <QToolButton>
#include <QWidget>

#include "common/chess/legal.h"
#include "common/chess/rules_compact.h"
#include "common/savegame/savegame_wire.h"
#include "pc/client/chess_helpers.h"
#include "pc/client/engine_installer.h"
#include "pc/client/engine_player.h"
#include "pc/client/main_window.h"
#include "pc/client/preferences.h"
#include "pc/client/preferences_dialog.h"
#include "pc/client/save_game_store.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <memory>

namespace {

bool waitUntil(const std::function<bool()> &done, int timeoutMs)
{
    QElapsedTimer wait;
    wait.start();
    while (!done() && wait.elapsed() < timeoutMs) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
    }
    return done();
}

void pump(int ms)
{
    (void)waitUntil([]() { return false; }, ms);
}

struct EngineGame {
    QTcpServer server;
    std::unique_ptr<QTcpSocket> peer;
    std::unique_ptr<MainWindow> window;
    QByteArray received;

    // Appends what the window sent so far and tells whether `needle` arrived.
    bool waitForLine(const QByteArray &needle, int timeoutMs)
    {
        return waitUntil([this, &needle]() {
            received.append(peer->readAll());
            return received.contains(needle);
        }, timeoutMs);
    }

    bool send(const QByteArray &line)
    {
        return peer->write(line) == line.size() && peer->waitForBytesWritten(2000);
    }

    void finish()
    {
        if (window) {
            window->testSocket()->abort();
        }
        if (peer) {
            peer->abort();
        }
        QCoreApplication::processEvents();
        window.reset();
    }
};

// The next MainWindow starts the fake engine from these stored preferences.
void storeEnginePreferences(const QString &enginePath, int pauseSeconds = 0)
{
    QSettings settings;
    settings.setValue(QStringLiteral("engine/path"), enginePath);
    settings.setValue(QStringLiteral("engine/shown"), true);
    settings.setValue(QStringLiteral("engine/plays"), true);
    settings.setValue(QStringLiteral("engine/level"), 7);
    settings.setValue(QStringLiteral("engine/delay"), pauseSeconds);
    settings.remove(QStringLiteral("player/name"));
    settings.sync();
}

void clearEnginePreferences()
{
    QSettings settings;
    settings.remove(QStringLiteral("engine"));
    settings.sync();
}

void setEnvOrUnset(const char *name, const QByteArray &value)
{
    if (value.isEmpty()) {
        qunsetenv(name);
    } else {
        qputenv(name, value);
    }
}

// Fake engine behaviour for the processes started from now on.
void setFakeEngineMode(const QByteArray &delayMs, const QString &crashOnceFile,
                       bool crashAlways, const QString &startLog,
                       const QByteArray &moves = QByteArray())
{
    setEnvOrUnset("SHATRANJ_FAKE_UCI_MOVES", moves);
    setEnvOrUnset("SHATRANJ_FAKE_UCI_DELAY_MS", delayMs);
    setEnvOrUnset("SHATRANJ_FAKE_UCI_CRASH_FILE", crashOnceFile.toLocal8Bit());
    setEnvOrUnset("SHATRANJ_FAKE_UCI_CRASH_ALWAYS", crashAlways ? QByteArray("1") : QByteArray());
    setEnvOrUnset("SHATRANJ_FAKE_UCI_START_LOG", startLog.toLocal8Bit());
}

int countLines(const QString &path)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) {
        return 0;
    }
    return static_cast<int>(file.readAll().count('\n'));
}

// Window as DIRECT guest with the white pieces, STOCKFISH announced, game
// started: when this returns true the engine has been asked for move 1.
bool startEngineGame(EngineGame &game, const char *label)
{
    if (!game.server.listen(QHostAddress::LocalHost, 0)) {
        std::fprintf(stderr, "FAIL: %s: listen\n", label);
        return false;
    }
    game.window = std::make_unique<MainWindow>();
    if (!waitUntil([&game] { return game.window->testEngineReady(); }, 5000)) {
        std::fprintf(stderr, "FAIL: %s: engine did not finish UCI startup\n", label);
        return false;
    }
    game.window->testStartDirectGuestConnection(QStringLiteral("127.0.0.1"),
                                                game.server.serverPort());
    if (!waitUntil([&game]() { return game.server.hasPendingConnections(); }, 2000)) {
        std::fprintf(stderr, "FAIL: %s: guest did not connect\n", label);
        return false;
    }
    game.peer.reset(game.server.nextPendingConnection());
    if (!game.waitForLine(QByteArrayLiteral("HELLO DIRECT GUEST\n"), 2000)) {
        std::fprintf(stderr, "FAIL: %s: guest HELLO\n", label);
        return false;
    }
    game.received.clear();
    if (!game.send(QByteArrayLiteral("HELLO DIRECT HOST WHITE=GUEST\n")) ||
        !waitUntil([&game]() { return game.window->testSessionReady(); }, 2000) ||
        !game.waitForLine(QByteArrayLiteral("MNAME STOCKFISH\n"), 2000)) {
        std::fprintf(stderr, "FAIL: %s: session ready with STOCKFISH identity\n", label);
        return false;
    }
    if (!game.send(QByteArrayLiteral("GAME START WHITE=GUEST\n")) ||
        !game.waitForLine(QByteArrayLiteral("ACK GAME START\n"), 2000)) {
        std::fprintf(stderr, "FAIL: %s: game start\n", label);
        return false;
    }
    return true;
}

bool runInstalledStockfishGame(const QString &enginePath)
{
    QByteArray black;
    EnginePlayer opponent;
    opponent.onBestMove = [&](const QString &, const QString &move) { black = move.toLatin1(); };
    opponent.start(enginePath, 7);
    if (!waitUntil([&] { return opponent.running(); }, 10000)) {
        std::fputs("FAIL: could not start the test opponent\n", stderr);
        return false;
    }
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "official Stockfish")) return false;

    CompactRulesState state = {};
    const auto appliedPosition = [&](uint8_t side) {
        return netchesszx_rules_save(&state, sizeof(state)) == NETCHESSZX_OK &&
               state.side == side;
    };
    for (int turn = 0; turn < 4; ++turn) {
        const QByteArray ply = QByteArray::number(turn * 2 + 1);
        const QByteArray prefix = "MOVE " + ply + ' ';
        QByteArray white;
        if (!waitUntil([&] {
                game.received.append(game.peer->readAll());
                const qsizetype start = game.received.indexOf(prefix);
                if (start < 0) return false;
                const qsizetype end = game.received.indexOf('\n', start);
                if (end < 0) return false;
                white = game.received.mid(start + prefix.size(), end - start - prefix.size());
                return true;
            }, 8000) ||
            netchesszx_rules_can_play(white.constData()) != NETCHESSZX_OK ||
            !appliedPosition(NETCHESSZX_RULE_WHITE) || !game.send("ACK " + ply + '\n') ||
            !waitUntil([&] { return appliedPosition(NETCHESSZX_RULE_BLACK); }, 2000)) {
            std::fprintf(stderr, "FAIL: Stockfish move %s did not validate and commit\n", ply.constData());
            return false;
        }
        std::printf("Stockfish %s %s verified and committed on ACK\n", ply.constData(), white.constData());

        if (turn < 3) {
            black.clear();
            opponent.request(ChessHelpers::fenFromCompact(state, turn + 1), 80);
            const QByteArray replyPly = QByteArray::number(turn * 2 + 2);
            if (!waitUntil([&] { return !black.isEmpty(); }, 8000) ||
                netchesszx_rules_can_play(black.constData()) != NETCHESSZX_OK ||
                !game.send("MOVE " + replyPly + ' ' + black + '\n') ||
                !game.waitForLine("\nACK " + replyPly + ' ', 3000) ||
                !appliedPosition(NETCHESSZX_RULE_WHITE)) {
                std::fprintf(stderr, "FAIL: test opponent move %s %s\n%s",
                             replyPly.constData(), black.constData(), game.received.constData());
                return false;
            }
            std::printf("Opponent %s %s accepted\n", replyPly.constData(), black.constData());
        }
    }
    game.finish();
    return true;
}

bool runRealStockfishInstall(const QTemporaryDir &dir)
{
    QStandardPaths::setTestModeEnabled(true);
    QCoreApplication::setApplicationName(QFileInfo(dir.path()).fileName());
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, dir.path());
    const QString root = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) + "/engines";
    if (QFileInfo::exists(root)) {
        std::fputs("FAIL: the test profile already contains an engine directory\n", stderr);
        return false;
    }

    EngineInstaller installer;
    StockfishAsset asset;
    QString binary;
    QString installError;
    qint64 received = 0;
    QEventLoop download;
    installer.onReleaseFound = [&](const StockfishAsset &choice) {
        asset = choice;
        std::printf("Official release %s, %s, %lld bytes, SHA-256 %s\n",
                    qPrintable(asset.tag), qPrintable(asset.name),
                    static_cast<long long>(asset.size), asset.sha256.constData());
        std::fflush(stdout);
        installer.install(choice);
    };
    installer.onProgress = [&](qint64 bytes, qint64) { received = bytes; };
    installer.onInstalled = [&](const QString &path) { binary = path; download.quit(); };
    installer.onFailed = [&](const QString &error) { installError = error; download.quit(); };
    QTimer::singleShot(180000, &download, &QEventLoop::quit);
    installer.checkLatest();
    download.exec();
    installer.cancel();

    const QString detected = EngineInstaller::installedBinary();
    const bool clean = !QDir(root).exists(asset.name) && !QDir(root).exists(QStringLiteral("unpack")) &&
                       !QFileInfo::exists(root + ".lock");
    std::printf("Installer downloaded %lld bytes, binary %s, detected %s, tag %s, temporary files cleared %d\n",
                static_cast<long long>(received), qPrintable(QFileInfo(binary).fileName()),
                qPrintable(QFileInfo(detected).fileName()), qPrintable(EngineInstaller::installedTag()), clean);
    QString name;
    if (!binary.isEmpty() && detected == binary && EngineInstaller::installedTag() == asset.tag &&
        EngineInstaller::isManaged(binary) && clean) {
        QObject probeContext;
        bool probed = false;
        EnginePlayer::probeNameAsync(binary, &probeContext, [&](const QString &reported) {
            name = reported;
            probed = true;
        });
        (void)waitUntil([&] { return probed; }, 6000);
    }
    bool ok = name.startsWith(QStringLiteral("Stockfish "));
    if (ok) {
        std::printf("Installer verified the archive and installed %s (%s)\n",
                    qPrintable(name), qPrintable(QFileInfo(binary).fileName()));
        ok = runInstalledStockfishGame(binary);
    } else {
        std::fprintf(stderr, "FAIL: official Stockfish installation or UCI probe: %s\n",
                     qPrintable(installError.isEmpty() ? QStringLiteral("incomplete installation or probe") : installError));
        if (!binary.isEmpty() && name.isEmpty()) {
            QProcess probe;
            probe.start(binary, QStringList());
            if (probe.waitForStarted(3000)) {
                probe.write("uci\nisready\nquit\n");
                probe.closeWriteChannel();
                probe.waitForFinished(6000);
            }
            std::fprintf(stderr, "UCI diagnostics: exit %d, %s, stdout %s, stderr %s\n",
                         probe.exitCode(), qPrintable(probe.errorString()),
                         probe.readAllStandardOutput().left(512).constData(),
                         probe.readAllStandardError().left(512).constData());
        }
    }
    if (QDir(root).exists() && !EngineInstaller::uninstall()) {
        std::fprintf(stderr, "FAIL: could not clean the isolated installation %s\n", qPrintable(root));
        ok = false;
    }
    return ok;
}

void answerActiveQuestionNo()
{
    auto *box = qobject_cast<QMessageBox *>(QApplication::activeModalWidget());
    if (box == nullptr) {
        return;
    }
    if (QAbstractButton *no = box->button(QMessageBox::No)) {
        no->click();
    } else {
        box->reject();
    }
}

// 1. The engine answers while the operator's own Draw prompt is open. That
//    answer is dropped, so closing the prompt with No must ask again.
bool runPromptDropCase(const QString &enginePath)
{
    setFakeEngineMode("300", QString(), false, QString());
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "prompt drop")) {
        return false;
    }
    // bestmove lands at ~300 ms; the prompt stays open until 1200 ms.
    QTimer::singleShot(1200, &answerActiveQuestionNo);
    const bool prompted = game.window->testClickDrawButton();
    game.received.append(game.peer->readAll());
    const bool droppedWhileOpen = !game.received.contains("MOVE 1");
    const bool moved = game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000);
    if (moved) {
        (void)game.send(QByteArrayLiteral("ACK 1 e4\n"));
    }
    game.finish();
    const bool ok = prompted && droppedWhileOpen && moved;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: prompt drop: prompted=%d dropped=%d moved=%d\n",
                     prompted ? 1 : 0, droppedWhileOpen ? 1 : 0, moved ? 1 : 0);
    }
    return ok;
}

// 2. The engine dies before answering. The client restarts it once, keeps the
//    STOCKFISH identity and its single announcement, and the move arrives.
bool runEngineLossRestartCase(const QString &enginePath, const QTemporaryDir &dir)
{
    const QString startLog = dir.filePath(QStringLiteral("restart-starts.log"));
    setFakeEngineMode("0", dir.filePath(QStringLiteral("crash-once")), false, startLog);
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "engine loss")) {
        return false;
    }
    const bool moved = game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000);
    if (moved) {
        (void)game.send(QByteArrayLiteral("ACK 1 e4\n"));
    }
    pump(200);
    game.received.append(game.peer->readAll());
    const int starts = countLines(startLog);
    const bool identityKept = game.received.count("MNAME ") == 1 &&
                              game.received.count("CHAT ") == 1 &&
                              game.received.contains("PLAYS WHITE - LEVEL 7\n");
    game.finish();
    const bool ok = moved && starts == 2 && identityKept;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: engine loss: moved=%d starts=%d identity=%d\n",
                     moved ? 1 : 0, starts, identityKept ? 1 : 0);
    }
    return ok;
}

QMessageBox *activeQuestion()
{
    return qobject_cast<QMessageBox *>(QApplication::activeModalWidget());
}

// 3. The engine dies again right after the restart. The client gives up: the
//    turn label says so instead of "thinking", nothing else is restarted, and
//    the session stays up for the operator to resign or disconnect; `/resign`
//    is accepted again and reaches the peer.
bool runEngineLossGiveUpCase(const QString &enginePath, const QTemporaryDir &dir)
{
    const QString startLog = dir.filePath(QStringLiteral("giveup-starts.log"));
    setFakeEngineMode("0", QString(), true, startLog);
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "engine give-up")) {
        return false;
    }
    const bool stopped = waitUntil([&game]() {
        return game.window->testTurnLabelText().startsWith(QStringLiteral("STOCKFISH STOPPED"));
    }, 3000);
    pump(500);
    game.received.append(game.peer->readAll());
    const int starts = countLines(startLog);
    const bool quiet = !game.received.contains("MOVE 1");
    const bool sessionUp = game.window->testSessionReady();
    const QString label = game.window->testTurnLabelText();
    QTimer::singleShot(300, []() {
        if (QMessageBox *box = activeQuestion()) box->button(QMessageBox::Yes)->click();
    });
    game.window->testSubmitChat(QStringLiteral("/resign"));
    const bool resigned = game.waitForLine(QByteArrayLiteral("RESIGN\n"), 3000);
    game.finish();
    const bool ok = stopped && starts == 2 && quiet && sessionUp && resigned;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: engine give-up: label=\"%s\" starts=%d quiet=%d session=%d "
                     "resigned=%d\n",
                     label.toUtf8().constData(), starts, quiet ? 1 : 0, sessionUp ? 1 : 0,
                     resigned ? 1 : 0);
    }
    return ok;
}

bool runBadEngineAnswerCase(const QString &enginePath, const QTemporaryDir &dir,
                            const QByteArray &move)
{
    const QString startLog = dir.filePath(QStringLiteral("bad-answer-%1.log")
                                              .arg(QString::fromLatin1(move)));
    setFakeEngineMode(QByteArray(), QString(), false, startLog, move);
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "invalid engine move")) return false;
    const bool gaveUp = waitUntil([&game]() {
        return game.window->testStatusContextText().contains(QStringLiteral("resign or disconnect"));
    }, 3000);
    game.received.append(game.peer->readAll());
    const bool ok = gaveUp && countLines(startLog) == 2 &&
                    !game.received.contains("MOVE ") && game.window->testSessionReady();
    if (!ok) std::fprintf(stderr, "FAIL: invalid engine move %s did not stop after one restart\n",
                          move.constData());
    return ok;
}

bool runEngineStartupCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    qputenv("SHATRANJ_FAKE_UCI_READY_DELAY_MS", "500");
    EnginePlayer engine;
    int ready = 0, failures = 0, ticks = 0;
    bool startupError = false;
    engine.onReady = [&] { ++ready; };
    engine.onError = [&](const QString &, bool duringStartup) {
        ++failures;
        startupError = duringStartup;
    };
    QTimer heartbeat;
    QObject::connect(&heartbeat, &QTimer::timeout, [&] {
        if (engine.starting() && !engine.name().isEmpty()) ++ticks;
    });
    heartbeat.start(20);
    engine.start(enginePath, 7);
    const bool pending = engine.starting() && !engine.running() && ready == 0;
    const bool responsive = waitUntil([&] { return engine.running(); }, 5000) &&
                            ticks > 0 && ready == 1 && engine.name() == "Stockfish Fake";
    // A replacement may still have its old bytes/exit queued on the GUI.
    engine.start(enginePath, 1);
    engine.stop();
    engine.start(QStringLiteral("missing-shatranj-test-engine"), 3);
    const bool missing = waitUntil([&] { return failures != 0; }, 5000) &&
                         startupError && !engine.running() && !engine.starting();
    qunsetenv("SHATRANJ_FAKE_UCI_READY_DELAY_MS");
    engine.start(enginePath, 9);
    const bool recovered = waitUntil([&] { return engine.running(); }, 5000) &&
                           ready == 2 && failures == 1;
    if (!pending || !responsive || !missing || !recovered)
        std::fprintf(stderr, "FAIL: engine startup pending=%d responsive=%d ticks=%d missing=%d recovered=%d\n",
                     pending, responsive, ticks, missing, recovered);
    return pending && responsive && missing && recovered;
}

bool runWindowEngineStartupCase(const QString &enginePath)
{
    QTcpServer portPicker;
    if (!portPicker.listen(QHostAddress::LocalHost, 0)) return false;
    const quint16 port = portPicker.serverPort();
    portPicker.close();
    storeEnginePreferences(enginePath);
    qputenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS", "500");
    bool gated;
    {
        MainWindow window;
        gated = window.testStatusContextText().contains(QStringLiteral("STOCKFISH STARTING")) &&
                !window.testStartDirectHostListener(port) &&
                waitUntil([&] { return window.testEngineReady(); }, 5000) &&
                window.testStartDirectHostListener(port);
    }
    qunsetenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS");
    storeEnginePreferences(QStringLiteral("missing-shatranj-test-engine"));
    MainWindow window;
    const bool manual = waitUntil([&] {
        return window.testStatusContextText().contains(QStringLiteral("you play this side"));
    }, 5000) && !QSettings().value(QStringLiteral("engine/plays")).toBool() &&
        window.testStartDirectHostListener(port);
    clearEnginePreferences();
    if (!gated || !manual)
        std::fprintf(stderr, "FAIL: engine startup window gated=%d manual fallback=%d\n", gated, manual);
    return gated && manual;
}

bool runEngineSearchTimeoutCase(const QString &enginePath)
{
    setFakeEngineMode(QByteArray("15000"), QString(), false, QString());
    EnginePlayer engine;
    QString failure;
    bool moved = false;
    engine.onError = [&](const QString &error, bool) { failure = error; };
    engine.onBestMove = [&](const QString &, const QString &) { moved = true; };
    engine.start(enginePath, 5);
    if (!waitUntil([&] { return engine.running(); }, 3000)) return false;
    engine.request(QStringLiteral("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"), 10);
    const bool ok = waitUntil([&]() { return !failure.isEmpty(); }, 7000) &&
                    failure.contains(QStringLiteral("did not answer")) && !engine.running() && !moved;
    if (!ok) std::fputs("FAIL: no engine answer did not terminate the search\n", stderr);
    return ok;
}

// 4. The peer takes back its last move while the engine is thinking and the
//    operator accepts: the stale answer is dropped, the position goes back,
//    the peer's new move is accepted again and the engine answers that one.
bool runPeerTakebackWhileThinkingCase(const QString &enginePath, bool withdraw)
{
    setFakeEngineMode("300", QString(), false, QString(), "e2e4,g1f3");
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "peer takeback")) {
        return false;
    }
    if (!game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000) ||
        !game.send(QByteArrayLiteral("ACK 1 e4\n")) ||
        !game.send(QByteArrayLiteral("MOVE 2 e7e5\n")) ||
        !game.waitForLine(QByteArrayLiteral("ACK 2"), 3000)) {
        std::fputs("FAIL: peer takeback: opening exchange\n", stderr);
        game.finish();
        return false;
    }
    // The engine is asked now; its answer lands at ~300 ms, inside the prompt.
    QElapsedTimer sinceAsk;
    sinceAsk.start();
    if (!game.send(QByteArrayLiteral("TAKEBACK 2\n")) ||
        !waitUntil([]() { return activeQuestion() != nullptr; }, 2000)) {
        std::fputs("FAIL: peer takeback: no decision prompt\n", stderr);
        game.finish();
        return false;
    }
    (void)waitUntil([&sinceAsk]() { return sinceAsk.elapsed() >= 700; }, 1000);
    game.received.append(game.peer->readAll());
    const bool heldWhileAsked = !game.received.contains("MOVE 3");
    if (withdraw) {
        const bool cancelled = game.send(QByteArrayLiteral("CANCEL TAKEBACK 2\n")) &&
            game.waitForLine(QByteArrayLiteral("NACK 2\n"), 2000) &&
            waitUntil([]() { return activeQuestion() == nullptr; }, 1000);
        const bool answered = game.waitForLine(QByteArrayLiteral("MOVE 3 g1f3\n"), 3000);
        const bool unchanged = game.received.count("\nACK 2") == 1 &&
                               game.window->testSessionReady();
        if (answered) {
            (void)game.send(QByteArrayLiteral("ACK 3 Nf3\n"));
        }
        game.finish();
        const bool ok = heldWhileAsked && cancelled && answered && unchanged;
        if (!ok) {
            std::fprintf(stderr,
                         "FAIL: withdrawn takeback: held=%d cancelled=%d answered=%d unchanged=%d\n",
                         heldWhileAsked, cancelled, answered, unchanged);
        }
        return ok;
    }
    if (QMessageBox *box = activeQuestion()) {
        box->button(QMessageBox::Yes)->click();
    }
    const bool takebackAcked = waitUntil([&game]() {
        game.received.append(game.peer->readAll());
        return game.received.count("ACK 2") >= 2;
    }, 2000);
    const bool heldAfterTakeback = !game.received.contains("MOVE 3");
    const bool replayed = game.send(QByteArrayLiteral("MOVE 2 d7d5\n")) &&
                          waitUntil([&game]() {
                              game.received.append(game.peer->readAll());
                              return game.received.count("ACK 2") >= 3;
                          }, 3000);
    const bool answered = game.waitForLine(QByteArrayLiteral("MOVE 3 g1f3\n"), 3000);
    if (answered) {
        (void)game.send(QByteArrayLiteral("ACK 3 Nf3\n"));
    }
    game.finish();
    const bool ok = heldWhileAsked && takebackAcked && heldAfterTakeback &&
                    replayed && answered;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: peer takeback: held=%d acked=%d heldAfter=%d "
                     "replayed=%d answered=%d\n%s\n",
                     heldWhileAsked ? 1 : 0, takebackAcked ? 1 : 0,
                     heldAfterTakeback ? 1 : 0, replayed ? 1 : 0,
                     answered ? 1 : 0, game.received.constData());
    }
    return ok;
}

// 5. The peer rejects the engine's move again and again (boards out of sync):
//    the engine is asked a bounded number of times, then the client stops and
//    says so, leaving the session up for the operator.
bool runPeerRejectsEngineMoveCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "peer rejects")) {
        return false;
    }
    int rejected = 0;
    while (rejected < 3) {
        if (!waitUntil([&game, rejected]() {
                game.received.append(game.peer->readAll());
                return game.received.count("MOVE 1 e2e4\n") > rejected;
            }, 3000) ||
            !game.send(QByteArrayLiteral("NACK 1 SYNC\n"))) {
            std::fprintf(stderr, "FAIL: peer rejects: move %d not resent\n", rejected + 1);
            game.finish();
            return false;
        }
        ++rejected;
    }
    const bool stopped = waitUntil([&game]() {
        return game.window->testTurnLabelText().startsWith(QStringLiteral("STOCKFISH STOPPED"));
    }, 2000);
    pump(1500);
    game.received.append(game.peer->readAll());
    const int sent = static_cast<int>(game.received.count("MOVE 1 e2e4\n"));
    const bool sessionUp = game.window->testSessionReady();
    const QString label = game.window->testTurnLabelText();

    // M4: accepting RESET after 3 sync rejections at the starting FEN must
    // clear the rejection halt so Stockfish plays move 1 of the new game.
    bool resumedAfterReset = false;
    if (stopped && sent == 3 && sessionUp) {
        game.received.clear();
        if (game.send(QByteArrayLiteral("RESET\n")) &&
            waitUntil([]() { return activeQuestion() != nullptr; }, 2000)) {
            if (QMessageBox *box = activeQuestion()) {
                box->button(QMessageBox::Yes)->click();
            }
            resumedAfterReset =
                game.waitForLine(QByteArrayLiteral("ACK RESET\n"), 2000) &&
                game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000);
        }
    }
    game.finish();
    const bool ok = stopped && sent == 3 && sessionUp && resumedAfterReset;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: peer rejects / M4 reset: label=\"%s\" sent=%d session=%d resumed=%d\n",
                     label.toUtf8().constData(), sent, sessionUp ? 1 : 0,
                     resumedAfterReset ? 1 : 0);
    }
    return ok;
}

// B4: toggling 2D/3D view while Stockfish is thinking or waiting out its
// pre-move pause must not discard the in-flight search or send a second "go".
bool runView3dToggleKeepsEngineRequestCase(const QString &enginePath,
                                           const QTemporaryDir &dir)
{
    const QString goLog = dir.filePath(QStringLiteral("b4-go.log"));
    QFile::remove(goLog);
    setEnvOrUnset("SHATRANJ_FAKE_UCI_GO_LOG", goLog.toLocal8Bit());
    setFakeEngineMode("350", QString(), false, QString());
    storeEnginePreferences(enginePath, 1);
    EngineGame game;
    if (!startEngineGame(game, "B4 view3d toggle")) {
        setEnvOrUnset("SHATRANJ_FAKE_UCI_GO_LOG", QByteArray());
        return false;
    }
    const bool firstGoSent = waitUntil([&goLog]() { return countLines(goLog) >= 1; }, 2000);
    auto clickViewToggle = [&]() {
        for (QWidget *w : QApplication::topLevelWidgets()) {
            for (QPushButton *b : w->findChildren<QPushButton *>()) {
                if (b->accessibleName() == QStringLiteral("3D board") ||
                    b->accessibleName() == QStringLiteral("2D board")) {
                    b->click();
                    return true;
                }
            }
        }
        return false;
    };
    // Toggle while searching (before 350 ms bestmove) and again during the 1 s pause.
    const bool toggledSearching = clickViewToggle();
    pump(450);
    const bool toggledPaused = clickViewToggle();
    const bool movePlayed = game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000);
    const int goCount = countLines(goLog);
    game.finish();
    setEnvOrUnset("SHATRANJ_FAKE_UCI_GO_LOG", QByteArray());
    const bool ok = firstGoSent && toggledSearching && toggledPaused &&
                    movePlayed && goCount == 1;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: B4 view3d toggle: firstGo=%d tog1=%d tog2=%d move=%d goCount=%d\n",
                     firstGoSent ? 1 : 0, toggledSearching ? 1 : 0,
                     toggledPaused ? 1 : 0, movePlayed ? 1 : 0, goCount);
    }
    return ok;
}

// 6. The chat announcement keeps retrying while the game runs instead of
//    giving up after a few refusals.
bool runAnnouncementRetryCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    storeEnginePreferences(enginePath);
    MainWindow window;
    const bool ok = window.testEngineAnnounceKeepsRetrying();
    if (!ok) {
        std::fputs("FAIL: engine announcement gave up while the game was running\n", stderr);
    }
    return ok;
}

// 7. Stockfish plays this side, as White. After an accepted RESET it moves at
//    once, so the peer's RESET retry that crossed our ACK arrives after move 1
//    of the new game. That retry must neither ask again nor restart the game
//    the engine already began: the peer has that move.
bool runResetRetryAfterEngineMoveCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "reset retry after engine move")) {
        return false;
    }
    const auto question = []() { return activeQuestion() != nullptr; };
    bool ok = game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000) &&
              game.send(QByteArrayLiteral("ACK 1 e4\n"));
    game.received.clear();
    ok = ok && game.send(QByteArrayLiteral("RESET\n")) && waitUntil(question, 2000);
    if (QMessageBox *box = activeQuestion()) {
        box->button(QMessageBox::Yes)->click();
    }
    ok = ok && game.waitForLine(QByteArrayLiteral("ACK RESET\n"), 2000) &&
         game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000);
    if (!ok) {
        std::fputs("FAIL: reset retry after engine move: accepted reset and move 1\n", stderr);
        game.finish();
        return false;
    }
    const QString log = game.window->testChatLogText();
    game.received.clear();
    const bool again = game.send(QByteArrayLiteral("RESET\n")) && waitUntil(question, 800);
    if (QMessageBox *box = activeQuestion()) {
        // What a player does with the same question asked twice.
        box->button(QMessageBox::Yes)->click();
    }
    pump(500);
    game.received.append(game.peer->readAll());
    const bool restarted = game.received.contains("MOVE 1") ||
                           game.window->testChatLogText() != log;
    game.finish();
    if (again || restarted) {
        std::fprintf(stderr,
                     "FAIL: reset retry after engine move: prompted_again=%d "
                     "restarted=%d\n%s\n",
                     again, restarted, game.received.constData());
        return false;
    }
    return true;
}

// 8. A requester resends its request every 2.5 s until our reply arrives, so
//    a retry can cross the reply. The same request answered moments ago gets
//    the same reply again, never a second prompt; a genuine request after a
//    move or after the replay window still asks.
bool runRetryCrossesAnswerCase()
{
    clearEnginePreferences();
    EngineGame game;
    if (!game.server.listen(QHostAddress::LocalHost, 0)) {
        std::fputs("FAIL: retry crosses answer: listen\n", stderr);
        return false;
    }
    game.window = std::make_unique<MainWindow>();
    game.window->testStartDirectGuestConnection(QStringLiteral("127.0.0.1"),
                                                game.server.serverPort());
    if (!waitUntil([&game]() { return game.server.hasPendingConnections(); }, 2000)) {
        std::fputs("FAIL: retry crosses answer: guest did not connect\n", stderr);
        return false;
    }
    game.peer.reset(game.server.nextPendingConnection());
    const auto prompted = [](int ms) {
        return waitUntil([]() { return activeQuestion() != nullptr; }, ms);
    };
    const auto answer = [](QMessageBox::StandardButton button) {
        if (QMessageBox *box = activeQuestion()) {
            box->button(button)->click();
        }
    };
    // Sends `request`, answers its prompt, then resends it: the retry must be
    // answered with exactly `reply` again and open no prompt.
    const auto crossed = [&](const char *label, const QByteArray &request,
                             QMessageBox::StandardButton button,
                             const QByteArray &reply) {
        game.received.clear();
        const bool asked = game.send(request) && prompted(2000);
        answer(button);
        const bool replied = asked && game.waitForLine(reply, 2000);
        // The retry leaves the game as the answer left it: no second RESET
        // in the log and no restart clearing the player's chat draft.
        const QString log = game.window->testChatLogText();
        game.window->testSetChatDraft(QStringLiteral("draft"));
        game.received.clear();
        const bool resent = replied && game.send(request);
        const bool again = resent && prompted(800);
        if (again) {
            answer(QMessageBox::No);
        }
        const bool same = resent && game.waitForLine(reply, 2000) &&
                          (reply.startsWith("NACK") || !game.received.contains("NACK"));
        const bool kept = game.window->testChatLogText() == log &&
                          game.window->testChatDraft() == QStringLiteral("draft");
        game.window->testSetChatDraft(QString());
        if (!asked || !replied || again || !same || !kept) {
            std::fprintf(stderr,
                         "FAIL: retry crosses answer: %s: asked=%d replied=%d "
                         "prompted_again=%d same_reply=%d game_kept=%d\n%s\n",
                         label, asked, replied, again, same, kept,
                         game.received.constData());
            return false;
        }
        return true;
    };
    bool ok = game.waitForLine(QByteArrayLiteral("HELLO DIRECT GUEST\n"), 2000) &&
        game.send(QByteArrayLiteral("HELLO DIRECT HOST WHITE=HOST\n")) &&
        waitUntil([&game]() { return game.window->testSessionReady(); }, 2000) &&
        game.send(QByteArrayLiteral("GAME START WHITE=HOST\n")) &&
        game.waitForLine(QByteArrayLiteral("ACK GAME START\n"), 2000);
    if (!ok) {
        std::fputs("FAIL: retry crosses answer: game start\n", stderr);
    }
    ok = ok && crossed("declined RESET", QByteArrayLiteral("RESET\n"),
                       QMessageBox::No, QByteArrayLiteral("NACK RESET\n"));
    ok = ok && crossed("declined LOAD", QByteArrayLiteral("RQ\n"),
                       QMessageBox::No, QByteArrayLiteral("RN\n"));
    if (ok) {
        // Past the replay window the same request is a new one again.
        pump(3200);
        game.received.clear();
        const bool asked = game.send(QByteArrayLiteral("RQ\n")) && prompted(2000);
        answer(QMessageBox::No);
        ok = asked && game.waitForLine(QByteArrayLiteral("RN\n"), 2000);
        if (!ok) {
            std::fputs("FAIL: retry crosses answer: LOAD after the window asks again\n", stderr);
        }
    }
    ok = ok && game.send(QByteArrayLiteral("MOVE 1 e2e4\n")) &&
         game.waitForLine(QByteArrayLiteral("ACK 1"), 2000);
    ok = ok && crossed("declined TAKEBACK", QByteArrayLiteral("TAKEBACK 1\n"),
                       QMessageBox::No, QByteArrayLiteral("NACK 1"));
    if (ok) {
        game.received.clear();
        ok = game.send(QByteArrayLiteral("DRAW\n")) && prompted(2000);
        answer(QMessageBox::Yes);
        ok = ok && game.waitForLine(QByteArrayLiteral("ACK DRAW\n"), 2000);
        if (!ok) {
            std::fputs("FAIL: retry crosses answer: draw\n", stderr);
        }
    }
    ok = ok && crossed("accepted RESET after DRAW", QByteArrayLiteral("RESET\n"),
                       QMessageBox::Yes, QByteArrayLiteral("ACK RESET\n"));
    if (ok) {
        // A move ends the replay: the next RESET is a genuine request.
        game.received.clear();
        const bool asked = game.send(QByteArrayLiteral("MOVE 1 e2e4\n")) &&
            game.waitForLine(QByteArrayLiteral("ACK 1"), 2000) &&
            game.send(QByteArrayLiteral("RESET\n")) && prompted(2000);
        answer(QMessageBox::No);
        ok = asked;
        if (!ok) {
            std::fputs("FAIL: retry crosses answer: RESET after a move asks again\n", stderr);
        }
    }
    game.finish();
    return ok;
}

// 9. With a one-second pause the engine's answer is held that long, while the
//    turn label keeps saying Stockfish is thinking, and then sent as usual.
bool runPausedMoveCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    storeEnginePreferences(enginePath, 1);
    EngineGame game;
    if (!startEngineGame(game, "paused move")) {
        return false;
    }
    QElapsedTimer sinceAsk;
    sinceAsk.start();
    pump(600);
    game.received.append(game.peer->readAll());
    const bool held = !game.received.contains("MOVE 1");
    const QString label = game.window->testTurnLabelText();
    const bool thinking = label.startsWith(QStringLiteral("STOCKFISH THINKING"));
    const bool moved = game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000);
    const qint64 elapsed = sinceAsk.elapsed();
    if (moved) {
        (void)game.send(QByteArrayLiteral("ACK 1 e4\n"));
    }
    game.finish();
    // A coarse QTimer may fire a few percent early.
    const bool ok = held && thinking && moved && elapsed >= 900;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: paused move: held=%d label=\"%s\" moved=%d after=%lld ms\n",
                     held ? 1 : 0, label.toUtf8().constData(), moved ? 1 : 0,
                     static_cast<long long>(elapsed));
    }
    return ok;
}

// 10. The peer takes back its move while the engine's answer waits out the
//     pause and the operator accepts: that answer is never sent, and after
//     the peer's new move the engine answers the new position, again paused.
bool runTakebackDuringPauseCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString(), "e2e4,g1f3");
    storeEnginePreferences(enginePath, 1);
    EngineGame game;
    if (!startEngineGame(game, "takeback during pause")) {
        return false;
    }
    if (!game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000) ||
        !game.send(QByteArrayLiteral("ACK 1 e4\n")) ||
        !game.send(QByteArrayLiteral("MOVE 2 e7e5\n")) ||
        !game.waitForLine(QByteArrayLiteral("ACK 2"), 3000)) {
        std::fputs("FAIL: takeback during pause: opening exchange\n", stderr);
        game.finish();
        return false;
    }
    // The engine answers g1f3 at once; that answer now waits out the pause.
    pump(200);
    if (!game.send(QByteArrayLiteral("TAKEBACK 2\n")) ||
        !waitUntil([]() { return activeQuestion() != nullptr; }, 2000)) {
        std::fputs("FAIL: takeback during pause: no decision prompt\n", stderr);
        game.finish();
        return false;
    }
    if (QMessageBox *box = activeQuestion()) {
        box->button(QMessageBox::Yes)->click();
    }
    const bool takebackAcked = waitUntil([&game]() {
        game.received.append(game.peer->readAll());
        return game.received.count("ACK 2") >= 2;
    }, 2000);
    // Well past the pause: the dropped answer never surfaces.
    pump(1300);
    game.received.append(game.peer->readAll());
    const bool dropped = !game.received.contains("MOVE 3");
    const bool replayed = game.send(QByteArrayLiteral("MOVE 2 d7d5\n")) &&
                          waitUntil([&game]() {
                              game.received.append(game.peer->readAll());
                              return game.received.count("ACK 2") >= 3;
                          }, 3000);
    QElapsedTimer sinceReplay;
    sinceReplay.start();
    const bool answered = game.waitForLine(QByteArrayLiteral("MOVE 3 g1f3\n"), 3000);
    const bool paused = sinceReplay.elapsed() >= 900;
    const int sent = static_cast<int>(game.received.count("MOVE 3"));
    if (answered) {
        (void)game.send(QByteArrayLiteral("ACK 3 Nf3\n"));
    }
    game.finish();
    const bool ok = takebackAcked && dropped && replayed && answered && paused && sent == 1;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: takeback during pause: acked=%d dropped=%d replayed=%d "
                     "answered=%d paused=%d sent=%d\n%s\n",
                     takebackAcked ? 1 : 0, dropped ? 1 : 0, replayed ? 1 : 0,
                     answered ? 1 : 0, paused ? 1 : 0, sent, game.received.constData());
    }
    return ok;
}

// 11. The operator disconnects while the engine's answer waits out the
//     pause: the move is never sent, neither then nor when the pause ends.
bool runDisconnectDuringPauseCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    storeEnginePreferences(enginePath, 1);
    EngineGame game;
    if (!startEngineGame(game, "disconnect during pause")) {
        return false;
    }
    pump(200);
    QTimer::singleShot(100, []() {
        if (QMessageBox *box = activeQuestion()) {
            box->button(QMessageBox::Yes)->click();
        }
    });
    game.window->testClickConnectButton();
    const bool bye = game.waitForLine(QByteArrayLiteral("BYE"), 2000);
    pump(1500);
    game.received.append(game.peer->readAll());
    const bool quiet = !game.received.contains("MOVE 1");
    game.finish();
    const bool ok = bye && quiet;
    if (!ok) {
        std::fprintf(stderr, "FAIL: disconnect during pause: bye=%d quiet=%d\n%s\n",
                     bye ? 1 : 0, quiet ? 1 : 0, game.received.constData());
    }
    return ok;
}

// Closing the window mid-game asks "Disconnect?" like the button. No keeps
// the window and the session open; Yes closes it and sends BYE.
bool runCloseConfirmCase(const QString &enginePath)
{
    setFakeEngineMode("5000", QString(), false, QString());
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "close confirm")) {
        return false;
    }
    QTimer::singleShot(300, &answerActiveQuestionNo);
    const bool keptOpen = !game.window->testCloseWindow();
    pump(200);
    game.received.append(game.peer->readAll());
    const bool noBye = !game.received.contains("BYE") && game.window->testSessionReady();
    QTimer::singleShot(300, []() {
        if (QMessageBox *box = activeQuestion()) box->button(QMessageBox::Yes)->click();
    });
    const bool closed = game.window->testCloseWindow();
    const bool bye = game.waitForLine(QByteArrayLiteral("BYE\n"), 2000);
    game.finish();
    const bool ok = keptOpen && noBye && closed && bye;
    if (!ok) {
        std::fprintf(stderr, "FAIL: close confirm: keptOpen=%d noBye=%d closed=%d bye=%d\n%s\n",
                     keptOpen ? 1 : 0, noBye ? 1 : 0, closed ? 1 : 0, bye ? 1 : 0,
                     game.received.constData());
    }
    return ok;
}

QByteArray fileBytes(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
}

// `/save name` asks before replacing an existing file: No keeps it, Yes
// replaces it. A bare `/save` takes the first free slot like the Save button,
// and the slot name carries the local time, not UTC.
bool runSaveOverwriteCase(const QString &enginePath, const QTemporaryDir &dir)
{
    setFakeEngineMode("100", QString(), false, QString());
    storeEnginePreferences(enginePath);
    EngineGame game;
    if (!startEngineGame(game, "save overwrite")) {
        return false;
    }
    CompactRulesState committed = {};
    if (!game.waitForLine(QByteArrayLiteral("MOVE 1 e2e4\n"), 3000) ||
        !game.send(QByteArrayLiteral("ACK 1\n")) ||
        !waitUntil([&]() {
            return netchesszx_rules_save(&committed, sizeof(committed)) == NETCHESSZX_OK &&
                   committed.side == NETCHESSZX_RULE_BLACK;
        }, 2000)) {
        std::fputs("FAIL: save overwrite: first move did not commit\n", stderr);
        game.finish();
        return false;
    }
    // The peer names itself after the start: INFO takes the name late.
    game.send(QByteArrayLiteral("MNAME PEPE\n"));
    // Saving needs the pieces to have finished animating in.
    int probe = 0;
    const bool canSave = waitUntil([&game, &dir, &probe]() {
        return game.window->testWriteSaveFilePath(
            dir.filePath(QStringLiteral("probe%1.stj").arg(++probe)));
    }, 3000);
    const QString path = dir.filePath(QStringLiteral("overwrite.stj"));
    QFile sentinel(path);
    if (!canSave || !sentinel.open(QIODevice::WriteOnly) || sentinel.write("sentinel") != 8) {
        std::fputs("FAIL: save overwrite: could not prepare the existing save\n", stderr);
        game.finish();
        return false;
    }
    sentinel.close();
    QTimer::singleShot(300, &answerActiveQuestionNo);
    const bool refused = !game.window->testWriteSaveFilePath(path);
    const bool intact = fileBytes(path) == QByteArrayLiteral("sentinel");
    QTimer::singleShot(300, []() {
        if (QMessageBox *box = activeQuestion()) box->button(QMessageBox::Yes)->click();
    });
    netchesszx_save_state_t savedState = {};
    netchesszx_stj_info_t savedInfo = {};
    const bool replaced =
        game.window->testWriteSaveFilePath(path) &&
        SaveGameStore::read(path, &savedState, &savedInfo);
    // STJ2 INFO: players by colour, link, start stamp, game still running.
    const bool infoSaved =
        std::strcmp(savedInfo.white, "STOCKFISH") == 0 &&
        std::strcmp(savedInfo.black, "PEPE") == 0 &&
        savedInfo.link == NETCHESSZX_STJ_LINK_DIRECT && savedInfo.date != 0u &&
        savedInfo.result == NETCHESSZX_STJ_RESULT_NONE &&
        savedInfo.reason == NETCHESSZX_STJ_REASON_NONE && savedInfo.notes == 0u;

    QTemporaryDir slotDir; // not `slots`: Qt defines it as a keyword macro
    game.window->testSetSavesDirectory(slotDir.path());
    game.window->testSubmitChat(QStringLiteral("/save"));
    const QStringList files =
        QDir(slotDir.path()).entryList({QStringLiteral("*.stj")}, QDir::Files);
    const QVector<SaveSlotEntry> scanned = SaveGameStore::scanSlots(slotDir.path());
    const bool slotSaved =
        slotDir.isValid() && files.size() == 1 && scanned[0].used &&
        std::llabs(scanned[0].when.secsTo(QDateTime::currentDateTime())) < 120;
    game.window->testSetSavesDirectory(QString());

    bool disconnectedDuringQuestion = false;
    QTimer::singleShot(0, [&]() {
        if (QMessageBox *box = activeQuestion()) {
            game.peer->abort();
            disconnectedDuringQuestion = waitUntil([&]() {
                return !game.window->testSessionReady();
            }, 2000);
            box->button(QMessageBox::Yes)->click();
        }
    });
    netchesszx_save_state_t savedAfterDisconnect = {};
    const bool snapshotPreserved = game.window->testWriteSaveFilePath(path) &&
        disconnectedDuringQuestion && SaveGameStore::read(path, &savedAfterDisconnect) &&
        savedAfterDisconnect.ply == 1 && savedAfterDisconnect.side == NETCHESSZX_SAVE_SIDE_BLACK &&
        (savedAfterDisconnect.flags & NETCHESSZX_SAVE_FLAG_ACTIVE) != 0u &&
        savedAfterDisconnect.cells[36] == 'P' && savedAfterDisconnect.cells[52] == '.';
    game.finish();
    const bool ok = canSave && refused && intact && replaced && infoSaved && slotSaved &&
                    snapshotPreserved;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: save overwrite: canSave=%d refused=%d intact=%d replaced=%d "
                     "info=%d (%s/%s link %d date %d result %d) slotSaved=%d files=%d "
                     "snapshotPreserved=%d\n",
                     canSave ? 1 : 0, refused ? 1 : 0, intact ? 1 : 0, replaced ? 1 : 0,
                     infoSaved ? 1 : 0, savedInfo.white, savedInfo.black,
                     static_cast<int>(savedInfo.link), static_cast<int>(savedInfo.date),
                     static_cast<int>(savedInfo.result), slotSaved ? 1 : 0,
                     static_cast<int>(files.size()), snapshotPreserved ? 1 : 0);
    }
    return ok;
}

// The engine name probe never blocks: it returns at once, reports the name
// later, gives up with an empty name when the engine never answers (killed at
// 5 s) or never starts, calls back exactly once, and never calls back once its
// context widget is gone (the Preferences dialog closed mid-probe).
bool runAsyncProbeCase(const QString &enginePath)
{
    qputenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS", "1500");
    QObject context;
    int calls = 0;
    QString name;
    QElapsedTimer t;
    t.start();
    EnginePlayer::probeNameAsync(enginePath, &context, [&](const QString &n) {
        ++calls;
        name = n;
    });
    const bool returnedAtOnce = t.elapsed() < 500;
    const bool named =
        waitUntil([&] { return calls == 1; }, 5000) && name == QStringLiteral("Stockfish Fake");
    qputenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS", "8000"); // never answers in time
    calls = 0;
    name = QStringLiteral("x");
    EnginePlayer::probeNameAsync(enginePath, &context, [&](const QString &n) {
        ++calls;
        name = n;
    });
    const bool timedOut = waitUntil([&] { return calls == 1; }, 7000) && name.isEmpty();
    calls = 0;
    EnginePlayer::probeNameAsync(QStringLiteral("missing-engine-binary"), &context,
                                 [&](const QString &n) {
        ++calls;
        name = n;
    });
    const bool missing = waitUntil([&] { return calls == 1; }, 2000) && name.isEmpty();
    pump(300);
    const bool once = calls == 1;
    // A QWidget context destroyed mid-probe, as when PreferencesDialog closes.
    qputenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS", "8000");
    calls = 0;
    auto *w = new QWidget;
    EnginePlayer::probeNameAsync(enginePath, w, [&](const QString &n) {
        ++calls;
        name = n;
    });
    pump(200);
    delete w;
    pump(5500); // past the 5 s kill
    const bool silentAfterDestroy = calls == 0;
    qunsetenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS");
    const bool ok = returnedAtOnce && named && timedOut && missing && once && silentAfterDestroy;
    if (!ok) {
        std::fprintf(stderr,
                     "FAIL: async probe: returnedAtOnce=%d named=%d timedOut=%d missing=%d "
                     "once=%d silentAfterDestroy=%d\n",
                     returnedAtOnce ? 1 : 0, named ? 1 : 0, timedOut ? 1 : 0, missing ? 1 : 0,
                     once ? 1 : 0, silentAfterDestroy ? 1 : 0);
    }
    return ok;
}

bool runPreferencesProbeAcceptanceCase(const QString &enginePath)
{
    QTemporaryDir candidateDir;
    const QString candidate = candidateDir.filePath(QFileInfo(enginePath).fileName());
    if (!candidateDir.isValid() || !QFile::copy(enginePath, candidate) ||
        !QFile::setPermissions(candidate, QFileInfo(enginePath).permissions())) return false;
    qputenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS", "1500");
    ClientPreferences prefs;
    prefs.enginePath = enginePath;
    bool informational = false;
    {
        PreferencesDialog dialog(prefs, false);
        dialog.show();
        auto *buttons = dialog.findChild<QDialogButtonBox *>();
        const bool enabled = buttons->button(QDialogButtonBox::Ok)->isEnabled();
        dialog.accept();
        informational = enabled && dialog.result() == QDialog::Accepted && !dialog.isVisible();
    }

    qunsetenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS");
    PreferencesDialog dialog(prefs, false);
    dialog.show();
    auto *buttons = dialog.findChild<QDialogButtonBox *>();
    QPushButton *okButton = buttons->button(QDialogButtonBox::Ok);
    QPushButton *locate = nullptr;
    for (QPushButton *button : dialog.findChildren<QPushButton *>()) {
        if (button->text() == QStringLiteral("Locate existing...")) locate = button;
    }
    const bool ready = locate && waitUntil([&]() { return locate->isEnabled(); }, 4000);
    const bool nativeDialogsDisabled = QApplication::testAttribute(Qt::AA_DontUseNativeDialogs);
    QApplication::setAttribute(Qt::AA_DontUseNativeDialogs, true);
    qputenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS", "1500");
    bool selected = false;
    if (ready) {
        QTimer::singleShot(0, [&]() {
            auto *picker = qobject_cast<QFileDialog *>(QApplication::activeModalWidget());
            if (!picker) return;
            picker->selectFile(candidate);
            selected = QMetaObject::invokeMethod(picker, "accept", Qt::DirectConnection);
        });
        locate->click();
    }
    QApplication::setAttribute(Qt::AA_DontUseNativeDialogs, nativeDialogsDisabled);
    const bool disabled = !okButton->isEnabled();
    dialog.accept();
    const bool stayedOpen = dialog.isVisible();
    const bool checked = waitUntil([&]() { return okButton->isEnabled(); }, 4000);
    dialog.accept();
    const bool accepted = dialog.result() == QDialog::Accepted && !dialog.isVisible() &&
                          dialog.preferences().enginePath == candidate;
    qunsetenv("SHATRANJ_FAKE_UCI_ID_DELAY_MS");
    const bool ok = informational && ready && selected && disabled && stayedOpen && checked && accepted;
    if (!ok) std::fprintf(stderr,
                         "FAIL: Preferences probe: informational=%d ready=%d selected=%d "
                         "disabled=%d stayedOpen=%d checked=%d accepted=%d\n",
                         informational, ready, selected, disabled, stayedOpen, checked, accepted);
    return ok;
}

// Installation actions survive Cancel. Follow a replaced managed engine,
// clear an uninstalled one, and keep an external path or a cancelled first install.
bool runPreferencesCancelCase(const QString &enginePath)
{
    setFakeEngineMode("0", QString(), false, QString());
    QTemporaryDir unique;
    if (!unique.isValid()) return false;
    const QString appName = QCoreApplication::applicationName();
    const bool testMode = QStandardPaths::isTestModeEnabled();
    QCoreApplication::setApplicationName(QStringLiteral("ShatranjEngineCancel-") +
                                        QFileInfo(unique.path()).fileName());
    QStandardPaths::setTestModeEnabled(true);
    const QString settingsFile = QSettings().fileName();
    const QString profile = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);
    const QString root = profile + QStringLiteral("/engines");
    const bool fresh = !QFileInfo::exists(profile);
    const bool ok = fresh && [&]() {
        const auto makeEngine = [&](const QString &folder) {
            const QString dir = root + QLatin1Char('/') + folder;
            const QString path = dir + QStringLiteral("/stockfish.exe");
            return QDir().mkpath(dir) && QFile::copy(enginePath, path) &&
                   QFile::setPermissions(path, QFileInfo(enginePath).permissions());
        };
        const auto replaceManaged = [&](const QString &tag) {
            return makeEngine(QStringLiteral("unpack")) &&
                   StockfishRelease::adoptUnpacked(root, root + QStringLiteral("/unpack"), tag);
        };
        const auto cancelAfter = [&](const std::function<bool()> &change) {
            QToolButton *settingsButton = nullptr;
            for (QWidget *widget : QApplication::topLevelWidgets()) {
                for (QToolButton *button : widget->findChildren<QToolButton *>()) {
                    if (button->accessibleName() == QStringLiteral("Preferences")) {
                        settingsButton = button;
                    }
                }
            }
            if (!settingsButton) return false;
            bool changed = false;
            bool closed = false;
            QTimer answer;
            QObject::connect(&answer, &QTimer::timeout, [&]() {
                auto *dialog = qobject_cast<QDialog *>(QApplication::activeModalWidget());
                if (!dialog) return;
                answer.stop();
                // Let the name probe exit before replacing its executable on Windows.
                const bool ready = waitUntil([&]() {
                    for (QPushButton *button : dialog->findChildren<QPushButton *>()) {
                        if ((button->text() == QStringLiteral("Update to latest") ||
                             button->text() == QStringLiteral("Install latest")) &&
                            button->isEnabled()) return true;
                    }
                    return false;
                }, 3000);
                changed = ready && change();
                dialog->reject();
                closed = true;
            });
            answer.start(10);
            settingsButton->click();
            return waitUntil([&] { return closed; }, 5000) && changed;
        };
        const auto runCase = [&](const QString &path, bool plays,
                                 const std::function<bool()> &change,
                                 const QString &expected, bool shown, bool expectedPlays) {
            ClientPreferences before;
            before.enginePath = path;
            before.engineShown = !path.isEmpty();
            before.enginePlays = plays;
            QSettings settings;
            before.save(settings);
            MainWindow window;
            const bool cancelled = cancelAfter(change);
            const ClientPreferences after = ClientPreferences::load(settings);
            return cancelled && after.enginePath == expected &&
                   after.engineShown == shown && after.enginePlays == expectedPlays;
        };
        if (!makeEngine(QStringLiteral("sf_old"))) return false;
        const QString old = root + QStringLiteral("/sf_old/stockfish.exe");
        const QString updated = root + QStringLiteral("/sf_new/stockfish.exe");
        const bool update = runCase(old, true, [&]() {
            return replaceManaged(QStringLiteral("sf_new"));
        }, updated, true, true);
        const bool uninstall = runCase(updated, true, [&]() {
            return EngineInstaller::uninstall();
        }, QString(), false, false);
        const bool firstInstall = runCase(QString(), false, [&]() {
            return replaceManaged(QStringLiteral("sf_first"));
        }, QString(), false, false);
        const bool external = runCase(enginePath, true, [&]() {
            return replaceManaged(QStringLiteral("sf_other"));
        }, enginePath, true, true);
        if (!update || !uninstall || !firstInstall || !external) {
            std::fprintf(stderr,
                         "FAIL: cancel engine preferences: update=%d uninstall=%d first=%d external=%d\n",
                         update, uninstall, firstInstall, external);
        }
        return update && uninstall && firstInstall && external;
    }();
    if (fresh) {
        QSettings().clear();
        QSettings().sync();
        if (!settingsFile.isEmpty() && QFileInfo::exists(settingsFile)) {
            QFile::remove(settingsFile);
        }
        QDir(profile).removeRecursively();
    }
    QCoreApplication::setApplicationName(appName);
    QStandardPaths::setTestModeEnabled(testMode);
    return ok;
}

bool runEngineInstallerHardeningCase()
{
    QTemporaryDir unique;
    if (!unique.isValid()) return false;
    const QString appName = QCoreApplication::applicationName();
    const bool testMode = QStandardPaths::isTestModeEnabled();
    QCoreApplication::setApplicationName(QStringLiteral("ShatranjInstallerHardening-") +
                                        QFileInfo(unique.path()).fileName());
    QStandardPaths::setTestModeEnabled(true);

    const bool ok = [&]() {
        QTcpServer server;
        if (!server.listen(QHostAddress::LocalHost, 0)) return false;

        QByteArray nextResponse;
        QObject::connect(&server, &QTcpServer::newConnection, &server, [&]() {
            while (QTcpSocket *client = server.nextPendingConnection()) {
                QObject::connect(client, &QTcpSocket::readyRead, client, [client, &nextResponse]() {
                    if (client->readAll().contains("\r\n\r\n") || client->bytesAvailable() == 0) {
                        client->write(nextResponse);
                        client->flush();
                        client->disconnectFromHost();
                    }
                });
                QObject::connect(client, &QTcpSocket::disconnected, client, &QObject::deleteLater);
            }
        });

        const QUrl localUrl(QStringLiteral("http://127.0.0.1:%1/latest").arg(server.serverPort()));

        const auto runLatest = [&](const QUrl &url, const QByteArray &response,
                                   bool &found, QString &error, StockfishAsset &foundAsset) {
            nextResponse = response;
            found = false;
            error.clear();
            foundAsset = {};
            EngineInstaller installer;
            installer.setLatestUrlForTest(url);
            bool done = false;
            installer.onReleaseFound = [&](const StockfishAsset &a) {
                found = true;
                foundAsset = a;
                done = true;
            };
            installer.onFailed = [&](const QString &err) {
                error = err;
                done = true;
            };
            installer.checkLatest();
            return waitUntil([&]() { return done; }, 10000);
        };

        bool found = false;
        QString error;
        StockfishAsset asset;

        // HTTP 500 must fail instead of falling back to pickPinned().
        if (!runLatest(localUrl,
                       "HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                       found, error, asset) ||
            found || error.isEmpty()) {
            std::fputs("FAIL: HTTP 500 fell back to pinned or did not fail\n", stderr);
            return false;
        }

        // A dropped connection (network error) must fail instead of pickPinned().
        // Not a closed port: macOS CI runners never refuse it, so connect hangs.
        QTcpServer dropServer;
        if (!dropServer.listen(QHostAddress::LocalHost, 0)) return false;
        QObject::connect(&dropServer, &QTcpServer::newConnection, [&dropServer]() {
            while (QTcpSocket *socket = dropServer.nextPendingConnection()) {
                socket->abort();
                socket->deleteLater();
            }
        });
        if (!runLatest(QUrl(QStringLiteral("http://127.0.0.1:%1/latest").arg(dropServer.serverPort())),
                       QByteArray(), found, error, asset)) {
            std::fputs("FAIL: network error checkLatest timed out\n", stderr);
            return false;
        }
        if (found || error.isEmpty()) {
            std::fputs("FAIL: network error fell back to pinned\n", stderr);
            return false;
        }

        // HTTP 403 and 429 (rate limit) fall back to pickPinned().
        for (const QByteArray &resp : {
                 QByteArray("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"),
                 QByteArray("HTTP/1.1 429 Too Many Requests\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")}) {
            if (!runLatest(localUrl, resp, found, error, asset) || !found || !error.isEmpty() ||
                asset.tag.isEmpty()) {
                std::fputs("FAIL: rate-limit HTTP 403/429 did not fall back to pinned\n", stderr);
                return false;
            }
        }

        // Unsafe redirect target must be blocked.
        if (!runLatest(localUrl,
                       "HTTP/1.1 302 Found\r\nLocation: https://evil.example/latest.json\r\n"
                       "Content-Length: 0\r\nConnection: close\r\n\r\n",
                       found, error, asset) ||
            found || error.isEmpty()) {
            std::fputs("FAIL: unsafe redirect was not blocked\n", stderr);
            return false;
        }

        // Release JSON > 2 MiB must fail.
        const QByteArray oversizedBody(2 * 1024 * 1024 + 64, ' ');
        const QByteArray oversizedResp =
            "HTTP/1.1 200 OK\r\nContent-Length: " + QByteArray::number(oversizedBody.size()) +
            "\r\nConnection: close\r\n\r\n" + oversizedBody;
        if (!runLatest(localUrl, oversizedResp, found, error, asset) || found || error.isEmpty()) {
            std::fputs("FAIL: >2 MiB release JSON was not rejected\n", stderr);
            return false;
        }

        // Untrusted asset host and oversized asset size are rejected locally in install().
        for (const StockfishAsset &bad : {
                 StockfishAsset{QStringLiteral("sf_19"), QStringLiteral("stockfish.zip"),
                                QUrl(QStringLiteral("https://evil.example/stockfish.zip")),
                                QByteArray(64, 'a'), 1024},
                 StockfishAsset{QStringLiteral("sf_19"), QStringLiteral("stockfish.zip"),
                                QUrl(QStringLiteral("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish.zip")),
                                QByteArray(64, 'a'), 256LL * 1024 * 1024 + 1}}) {
            EngineInstaller installer;
            bool failed = false;
            installer.onFailed = [&](const QString &) { failed = true; };
            installer.install(bad);
            if (!failed) {
                std::fputs("FAIL: install() accepted invalid host or oversized asset\n", stderr);
                return false;
            }
        }

        // Deleting EngineInstaller mid-request must cancel cleanly without crashing.
        {
            nextResponse.clear();
            auto installer = std::make_unique<EngineInstaller>();
            installer->setLatestUrlForTest(localUrl);
            installer->checkLatest();
            pump(20);
            installer.reset();
            pump(20);
        }
        return true;
    }();

    QDir(QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)).removeRecursively();
    QCoreApplication::setApplicationName(appName);
    QStandardPaths::setTestModeEnabled(testMode);
    return ok;
}

} // namespace

int main(int argc, char *argv[])
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) {
        qputenv("QT_QPA_PLATFORM", QByteArrayLiteral("offscreen"));
    }
    QApplication app(argc, argv);
    QApplication::setApplicationName(QStringLiteral("ShatranjEngineFlowTest"));
    QApplication::setOrganizationName(QStringLiteral("NetChessZXTests"));

    if (argc < 2 || !QFile::exists(QString::fromLocal8Bit(argv[1]))) {
        std::fputs("usage: shatranj-engine-flow-test <fake-uci-engine>\n", stderr);
        return 2;
    }
    const QString enginePath = QString::fromLocal8Bit(argv[1]);
    QTemporaryDir dir;
    if (!dir.isValid()) {
        std::fputs("FAIL: temporary directory\n", stderr);
        return 1;
    }
    if (qEnvironmentVariableIntValue("SHATRANJ_TEST_REAL_STOCKFISH") == 1) {
        return runRealStockfishInstall(dir) ? 0 : 1;
    }

    bool ok = runPromptDropCase(enginePath);
    ok = runEngineLossRestartCase(enginePath, dir) && ok;
    ok = runEngineLossGiveUpCase(enginePath, dir) && ok;
    ok = runBadEngineAnswerCase(enginePath, dir, QByteArray("0000")) && ok;
    ok = runBadEngineAnswerCase(enginePath, dir, QByteArray("e2e5")) && ok;
    ok = runEngineSearchTimeoutCase(enginePath) && ok;
    ok = runEngineStartupCase(enginePath) && ok;
    ok = runWindowEngineStartupCase(enginePath) && ok;
    ok = runPeerTakebackWhileThinkingCase(enginePath, false) && ok;
    ok = runPeerTakebackWhileThinkingCase(enginePath, true) && ok;
    ok = runPeerRejectsEngineMoveCase(enginePath) && ok;
    ok = runView3dToggleKeepsEngineRequestCase(enginePath, dir) && ok;
    ok = runAnnouncementRetryCase(enginePath) && ok;
    ok = runResetRetryAfterEngineMoveCase(enginePath) && ok;
    ok = runRetryCrossesAnswerCase() && ok;
    ok = runPausedMoveCase(enginePath) && ok;
    ok = runTakebackDuringPauseCase(enginePath) && ok;
    ok = runDisconnectDuringPauseCase(enginePath) && ok;
    ok = runCloseConfirmCase(enginePath) && ok;
    ok = runSaveOverwriteCase(enginePath, dir) && ok;
    ok = runAsyncProbeCase(enginePath) && ok;
    ok = runPreferencesProbeAcceptanceCase(enginePath) && ok;
    ok = runPreferencesCancelCase(enginePath) && ok;
    ok = runEngineInstallerHardeningCase() && ok;
    clearEnginePreferences();
    if (!ok) {
        return 1;
    }
    std::printf("engine flow tests ok\n");
    return 0;
}
