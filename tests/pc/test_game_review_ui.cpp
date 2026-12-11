#include "pc/client/game_review_dialog.h"
#include "pc/client/board_widget.h"
#include "pc/client/main_window.h"
#include "pc/client/piece_renderer.h"
#include <QApplication>
#include <QElapsedTimer>
#include <QFile>
#include <QHostAddress>
#include <QKeyEvent>
#include <QLabel>
#include <QPushButton>
#include <QSettings>
#include <QTemporaryDir>
#include <QTcpServer>
#include <QTimer>
#include <algorithm>
#include <cstdio>
#include <cstring>
extern "C" {
#include "common/chess/legal.h"
}

static int failures;
static void check(bool ok, const char *label)
{
    if (!ok) { std::fprintf(stderr, "FAIL: %s\n", label); ++failures; }
}
static void key(QWidget &widget, int code)
{
    QKeyEvent press(QEvent::KeyPress, code, Qt::NoModifier);
    QApplication::sendEvent(&widget, &press);
}
static QPushButton *reviewButton()
{
    for (QWidget *window : QApplication::topLevelWidgets()) {
        auto *button = window->findChild<QPushButton *>(QStringLiteral("reviewGameButton"));
        if (button) return button;
    }
    return nullptr;
}
static bool squareShows(const BoardWidget &board, const char *name, char piece)
{
    const QString square = QStringLiteral("Board square %1").arg(QString::fromLatin1(name));
    for (auto *button : board.findChildren<QPushButton *>()) {
        if (button->accessibleName() == square)
            return button->icon().cacheKey() == PieceRenderer::pieceIcon(piece).cacheKey();
    }
    return false;
}

static void benchmarkPgnOpening(MainWindow &window, const QTemporaryDir &dir)
{
    QFile file(dir.filePath(QStringLiteral("long.pgn")));
    QByteArray bytes = QByteArray("Nf3 Nf6 Ng1 Ng8 ").repeated(512);
    bytes += '{' + QByteArray(GameReview::kMaxFileBytes - bytes.size() - 3, 'x') + "}*";
    if (!file.open(QIODevice::WriteOnly) || file.write(bytes) != bytes.size()) {
        check(false, "write long review fixture");
        return;
    }
    file.close();
    QList<qint64> samples;
    for (int i = 0; i <= 5; ++i) {
        QElapsedTimer clock;
        qint64 elapsed = 0;
        QObject iteration;
        QTimer::singleShot(0, &iteration, [&] {
            auto *modal = qobject_cast<QDialog *>(QApplication::activeModalWidget());
            auto *review = dynamic_cast<GameReviewDialog *>(modal);
            if (review) {
                review->repaint();
                elapsed = clock.nsecsElapsed();
                auto *ply = review->findChild<QLabel *>(QStringLiteral("reviewPosition"));
                check(ply && ply->text().contains(QStringLiteral("Ply 0 / 2048")), "complete long review displayed");
            }
            if (modal) modal->reject();
        });
        clock.start();
        const bool opened = window.testOpenGameReview(file.fileName());
        check(opened && elapsed > 0, "long review opened and painted");
        if (i > 0) samples.append(elapsed);
    }
    std::sort(samples.begin(), samples.end());
    std::fprintf(stdout, "QT_BENCH pgn_open_paint bytes=%lld plies=2048 median_ms=%.3f\n",
                 static_cast<long long>(bytes.size()), samples[2] / 1e6);
}
int main(int argc, char **argv)
{
    const bool benchmark = qEnvironmentVariableIntValue("SHATRANJ_QT_BENCH") == 1;
    if (benchmark) qputenv("QT_QPA_PLATFORM", "offscreen");
    QApplication app(argc, argv);
    QTemporaryDir settings;
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, settings.path());
    QCoreApplication::setOrganizationName(QStringLiteral("ShatranjTest"));
    QCoreApplication::setApplicationName(QStringLiteral("GameReview"));
    GameReview::Game game;
    game.source = QStringLiteral("fixture.pgn");
    for (int i = 0; i < 3; ++i) {
        GameReview::Position position;
        std::memset(position.cells, '.', 64);
        position.cells[7][4] = 'K';
        position.cells[0][4] = 'k';
        position.cells[i == 0 ? 6 : 4][4] = 'P';
        position.cells[i < 2 ? 1 : 3][4] = 'p';
        position.ply = i;
        position.whiteToMove = i % 2 == 0;
        position.move = i == 0 ? QStringLiteral("Initial position") : QStringLiteral("e4");
        game.positions.append(position);
    }
    GameReviewDialog dialog(game);
    auto *first = dialog.findChild<QPushButton *>(QStringLiteral("reviewFirst"));
    auto *previous = dialog.findChild<QPushButton *>(QStringLiteral("reviewPrevious"));
    auto *next = dialog.findChild<QPushButton *>(QStringLiteral("reviewNext"));
    auto *last = dialog.findChild<QPushButton *>(QStringLiteral("reviewLast"));
    auto *label = dialog.findChild<QLabel *>(QStringLiteral("reviewPosition"));
    auto *board = dialog.findChild<BoardWidget *>(QStringLiteral("reviewBoard"));
    check(dialog.isModal() && !board->isEnabled(), "review modal; board move entry disabled");
    check(squareShows(*board, "E2", 'P') && squareShows(*board, "E4", '.'), "initial board drawn");
    check(!first->isEnabled() && !previous->isEnabled() && next->isEnabled(), "first boundary navigation");
    next->click();
    check(dialog.currentIndex() == 1 && label->text().contains(QStringLiteral("Ply 1 / 2")), "next/current ply");
    check(squareShows(*board, "E2", '.') && squareShows(*board, "E4", 'P'), "forward updates source and destination");
    last->click();
    check(dialog.currentIndex() == 2 && !next->isEnabled() && !last->isEnabled(), "last boundary navigation");
    check(squareShows(*board, "E7", '.') && squareShows(*board, "E5", 'p'), "last updates black move");
    previous->click();
    check(dialog.currentIndex() == 1, "previous");
    check(squareShows(*board, "E7", 'p') && squareShows(*board, "E5", '.'), "backward restores source and destination");
    dialog.show();
    dialog.activateWindow();
    next->setFocus();
    // Window shortcuts fire only once the window manager activates the dialog.
    QElapsedTimer activation;
    activation.start();
    do {
        QApplication::processEvents(QEventLoop::AllEvents, 10);
    } while (!dialog.isActiveWindow() && activation.elapsed() < 2000);
    key(dialog, Qt::Key_Home);
    key(dialog, Qt::Key_Left);
    check(dialog.currentIndex() == 0, "Home/left clamp");
    check(squareShows(*board, "E2", 'P') && squareShows(*board, "E4", '.'), "Home restores initial board");
    key(*next, Qt::Key_Right);
    check(dialog.currentIndex() == 1, "right keyboard");
    key(dialog, Qt::Key_End);
    check(dialog.currentIndex() == 2, "End keyboard");
    check(squareShows(*board, "E2", '.') && squareShows(*board, "E4", 'P') &&
          squareShows(*board, "E7", '.') && squareShows(*board, "E5", 'p'), "End restores final board");
    first->click();
    check(dialog.currentIndex() == 0, "first button");
    check(!dialog.findChild<QLabel *>(QStringLiteral("reviewInfo")) &&
          !dialog.findChild<QLabel *>(QStringLiteral("reviewNote")), "no INFO or note labels without STJ2 data");
    dialog.hide();
    {
        // STJ2: INFO under the notice, and the shown ply's note under the board.
        GameReview::Game stj2 = game;
        stj2.hasInfo = true;
        std::memcpy(stj2.info.white, "ANA", sizeof("ANA"));
        stj2.info.link = 1;
        stj2.snapshotPly = 2;
        stj2.positions[1].note = QStringLiteral("GOOD MOVE");
        GameReviewDialog noted(stj2);
        auto *info = noted.findChild<QLabel *>(QStringLiteral("reviewInfo"));
        auto *note = noted.findChild<QLabel *>(QStringLiteral("reviewNote"));
        check(info && info->text() == GameReview::infoLines(stj2).join(QLatin1Char('\n')) &&
              info->text().startsWith(QStringLiteral("ANA – ?\nDIRECT")), "STJ2 INFO label");
        check(note && note->text().isEmpty(), "no note on ply 0");
        noted.findChild<QPushButton *>(QStringLiteral("reviewNext"))->click();
        check(note && note->text() == QStringLiteral("Note: GOOD MOVE"), "note of the shown ply");
        noted.findChild<QPushButton *>(QStringLiteral("reviewLast"))->click();
        check(note && note->text().isEmpty(), "note cleared on a ply without one");
    }
    game.positions.resize(1);
    game.historyAvailable = false;
    GameReviewDialog partial(game);
    check(!partial.findChild<QPushButton *>(QStringLiteral("reviewNext"))->isEnabled(), "position-only navigation disabled");
    {
        MainWindow window;
        check(window.testCanReviewGame() && reviewButton() && reviewButton()->isEnabled(), "review action enabled disconnected");
        const QString source = settings.filePath(QStringLiteral("ui.pgn"));
        QFile file(source);
        check(file.open(QIODevice::WriteOnly) && file.write("1.e4 e5 *") == 9, "UI PGN fixture");
        file.close();
        bool opened = false;
        QTimer::singleShot(0, [&] {
            auto *review = dynamic_cast<GameReviewDialog *>(QApplication::activeModalWidget());
            if (review) {
                opened = true;
                review->findChild<QPushButton *>(QStringLiteral("reviewNext"))->click();
                check(review->currentIndex() == 1, "MainWindow review opens working navigation");
                review->reject();
            }
        });
        check(window.testOpenGameReview(source) && opened, "MainWindow loads PGN and presents review");
        check(file.open(QIODevice::ReadOnly) && file.readAll() == "1.e4 e5 *", "UI leaves PGN unchanged");
        file.close();
        if (benchmark) benchmarkPgnOpening(window, settings);
        QTcpServer portPicker;
        if (!portPicker.listen(QHostAddress::LocalHost, 0)) {
            check(false, "reserve listener port");
            return 1;
        }
        const quint16 port = portPicker.serverPort();
        portPicker.close();
        check(window.testStartDirectHostListener(port), "listener fixture");
        check(!window.testCanReviewGame() && !reviewButton()->isEnabled() &&
              !window.testOpenGameReview(source), "review action/opener blocked listening");
        window.testClickConnectButton();
        check(window.testCanReviewGame() && reviewButton()->isEnabled(), "review action enabled after listener cancelled");
        check(window.testPrepareMqttHostSession(), "MQTT fixture");
        check(!window.testCanReviewGame() && !reviewButton()->isEnabled() &&
              !window.testOpenGameReview(source), "review action/opener blocked linked session");
    }
    return failures ? 1 : 0;
}
