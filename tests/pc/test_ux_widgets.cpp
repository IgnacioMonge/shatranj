#include <QApplication>
#include <QByteArray>
#include <QComboBox>
#include <QDialog>
#include <QElapsedTimer>
#include <QFile>
#include <QImage>
#include <QKeyEvent>
#include <QLabel>
#include <QListWidget>
#include <QMouseEvent>
#include <QPushButton>
#include <QTextBrowser>
#include <QTimer>
#include <QToolButton>
#include <QWheelEvent>

#include <algorithm>
#include <cstdio>
#include <cstring>

#include "pc/client/board_widget.h"
#include "pc/client/command_input_widget.h"
#include "pc/client/board3d.h"
#include "pc/client/help_window.h"
#include "pc/client/piece_renderer.h"
#include "pc/client/ui_theme.h"

namespace {

bool helpLanguagesTest()
{
    HelpWindow help;
    auto *language = help.findChild<QComboBox *>(QStringLiteral("helpLanguage"));
    auto *index = help.findChild<QListWidget *>(QStringLiteral("helpIndex"));
    auto *text = help.findChild<QTextBrowser *>(QStringLiteral("helpText"));
    if (!language || !index || !text || language->count() != 6) return false;
    const QStringList codes = {"en", "es", "fr", "de", "zh-CN", "ja"};
    const QStringList names = {QStringLiteral("English"), QStringLiteral("Espa\u00f1ol"),
                              QStringLiteral("Fran\u00e7ais"), QStringLiteral("Deutsch"),
                              QStringLiteral("\u7b80\u4f53\u4e2d\u6587"),
                              QStringLiteral("\u65e5\u672c\u8a9e")};
    int currentSection = -1;
    for (int i = 0; i < codes.size(); ++i) {
        if (language->itemData(i).toString() != codes[i] ||
            language->itemText(i) != names[i]) return false;
        language->setCurrentIndex(i);
        QFile file(PieceRenderer::assetPath(
            QStringLiteral("assets/pc-client/manual/manual.%1.md").arg(codes[i])));
        if (!file.open(QIODevice::ReadOnly)) return false;
        const auto headings = ManualIndex::headings(QString::fromUtf8(file.readAll()));
        if (headings.isEmpty() || index->count() == 0 ||
            !text->toPlainText().contains(headings.constFirst().title)) return false;
        if (currentSection >= 0 && index->currentRow() != currentSection) return false;
        for (int section = 0; section < static_cast<int>(ManualSection::Count); ++section) {
            help.showSection(static_cast<ManualSection>(section));
            auto *item = index->currentItem();
            if (!item || item->data(Qt::UserRole).toInt() != 2 ||
                !text->toPlainText().contains(item->data(Qt::UserRole + 1).toString())) return false;
            int precedingSections = 0;
            for (int row = 0; row < index->currentRow(); ++row) {
                if (index->item(row)->data(Qt::UserRole).toInt() == 2) ++precedingSections;
            }
            if (precedingSections != section) return false;
        }
        currentSection = index->currentRow();
    }
    help.close();
    return true;
}

QPushButton *squareButton(BoardWidget &board, const QString &name)
{
    const QString accessible = QStringLiteral("Board square %1").arg(name);
    const auto buttons = board.findChildren<QPushButton *>();
    for (QPushButton *button : buttons) {
        if (button->accessibleName() == accessible) {
            return button;
        }
    }
    return nullptr;
}

bool boardProjectionTest()
{
    char position[8][8];
    std::memset(position, '.', sizeof(position));
    position[6][4] = 'P';
    char original[8][8];
    std::memcpy(original, position, sizeof(position));

    BoardWidget board;
    board.setPosition(position);
    board.setPiecesVisible(true);
    board.setSelection(6, 4, QStringList{QStringLiteral("e4")});
    board.setShowHints(true);
    board.refresh();

    QPushButton *target = squareButton(board, QStringLiteral("E4"));
    QPushButton *piece = squareButton(board, QStringLiteral("E2"));
    const bool pieceVisible = piece != nullptr && !piece->icon().isNull();
    const bool hinted = target != nullptr &&
                        target->styleSheet().contains(QStringLiteral("qradialgradient"));
    board.setShowHints(false);
    board.refresh();
    const bool hidden = target != nullptr &&
                        !target->styleSheet().contains(QStringLiteral("qradialgradient"));

    int activatedRow = -1;
    int activatedCol = -1;
    QObject::connect(&board, &BoardWidget::squareActivated,
                     [&activatedRow, &activatedCol](int row, int col) {
        activatedRow = row;
        activatedCol = col;
    });
    if (piece != nullptr) {
        piece->click();
    }
    const bool rejectedIntentPreserved = piece != nullptr && !piece->icon().isNull();
    bool flipRequested = false;
    QObject::connect(&board, &BoardWidget::flipRequested,
                     [&flipRequested]() { flipRequested = true; });
    const auto buttons = board.findChildren<QPushButton *>();
    for (QPushButton *button : buttons) {
        if (button->accessibleName() == QStringLiteral("Flip board")) {
            button->click();
            break;
        }
    }
    const bool flipIsIntentOnly = flipRequested && !board.whiteAtBottom();
    board.setPiecesVisible(false);
    board.refresh();
    const bool piecesHidden = piece != nullptr && piece->icon().isNull();
    char restored[8][8];
    std::memset(restored, '.', sizeof(restored));
    restored[4][4] = 'P';
    board.setPosition(restored);
    board.setPiecesVisible(true);
    board.refresh();
    QPushButton *restoredPiece = squareButton(board, QStringLiteral("E4"));
    const bool positionRestored = restoredPiece != nullptr &&
                                  !restoredPiece->icon().isNull();
    board.setWhiteAtBottom(true);
    board.refresh();
    QPushButton *a8 = squareButton(board, QStringLiteral("A8"));
    if (a8 != nullptr) {
        a8->click();
    }
    board.setTarget(4, 4);
    const BoardWidget::SelectionState targeted = board.selection();
    const bool selectionOwned = targeted.selectedRow == 6 &&
                                targeted.selectedCol == 4 &&
                                targeted.targetRow == 4 &&
                                targeted.targetCol == 4 &&
                                targeted.legalTargets ==
                                    QStringList{QStringLiteral("e4")};
    board.clearSelection();
    const BoardWidget::SelectionState cleared = board.selection();
    const bool selectionCleared = cleared.selectedRow < 0 &&
                                  cleared.targetRow < 0 &&
                                  cleared.legalTargets.isEmpty();
    return hinted && hidden && pieceVisible && rejectedIntentPreserved &&
           flipIsIntentOnly && piecesHidden && positionRestored &&
           selectionOwned && selectionCleared &&
           activatedRow == 0 && activatedCol == 0 &&
           std::memcmp(position, original, sizeof(position)) == 0;
}

bool promotionPreviewTest()
{
    PieceRenderer::setBoardTexture(QString());
    for (bool white : {false, true}) {
        for (bool flipped : {false, true}) {
            char position[8][8];
            std::memset(position, '.', sizeof(position));
            const int from = white ? 1 : 6, to = white ? 0 : 7;
            position[from][3] = white ? 'P' : 'p';
            position[to][4] = white ? 'r' : 'R';
            BoardWidget board;
            board.setPosition(position);
            board.setWhiteAtBottom(!flipped);
            board.setPiecesVisible(true);
            board.refresh();
            board.show();
            QApplication::processEvents();
            auto *source = squareButton(board, white ? "D7" : "D2");
            auto *target = squareButton(board, white ? "E8" : "E1");
            if (!source || !target) return false;
            const QImage pawn = source->icon().pixmap(50, 50).toImage();
            const QImage captured = target->icon().pixmap(50, 50).toImage();
            board.setSelection(from, 3, {white ? "e8" : "e1"});
            board.beginPromotion(to, 4);
            if (!board.isPromoting() || !source->icon().isNull()) return false;
            auto *picker = board.findChild<QWidget *>(QStringLiteral("promotionPicker"));
            if (!picker || !picker->isVisible() ||
                !board.rect().contains(picker->geometry()) ||
                picker->geometry().intersects(target->geometry())) return false;
            const QRect initialPicker = picker->geometry();
            board.setWhiteAtBottom(flipped);
            board.refresh();
            target = squareButton(board, white ? "E8" : "E1");
            if (!target || picker->geometry() == initialPicker ||
                !board.rect().contains(picker->geometry()) ||
                picker->geometry().intersects(target->geometry())) return false;
            board.setWhiteAtBottom(!flipped);
            board.refresh();
            target = squareButton(board, white ? "E8" : "E1");
            if (!target || !target->styleSheet().contains(QStringLiteral(SHZ_SQ_TGT))) return false;
            for (const QTimer *timer : board.findChildren<QTimer *>()) {
                if (timer->isActive()) return false;
            }
            const auto options = picker->findChildren<QToolButton *>();
            if (options.size() != 5) return false;
            const QByteArray pieces("qrbn");
            for (int i = 0; i < pieces.size(); ++i) {
                const char piece = pieces[i];
                if (options[i]->accessibleName().isEmpty() ||
                    options[i]->text() != QString(QChar(piece)).toUpper() ||
                    options[i]->icon().pixmap(34, 34).toImage() !=
                        PieceRenderer::pieceIcon(white ? piece - 'a' + 'A' : piece)
                            .pixmap(34, 34).toImage()) return false;
            }
            QString selected;
            QObject::connect(&board, &BoardWidget::promotionSelected,
                             [&](const QString &move) { selected = move; });
            const auto key = [&](int code) {
                QKeyEvent press(QEvent::KeyPress, code, Qt::NoModifier);
                QApplication::sendEvent(target, &press);
            };
            const auto iconIs = [&](char piece) {
                return target->icon().pixmap(50, 50).toImage() ==
                    PieceRenderer::pieceIcon(white ? piece - 'a' + 'A' : piece)
                        .pixmap(50, 50).toImage();
            };
            if (!iconIs('q')) return false;
            key(Qt::Key_B);
            if (!iconIs('b') || !options[2]->isChecked() || !selected.isEmpty()) return false;
            options[0]->setFocus(Qt::TabFocusReason);
            if (!iconIs('q') || !options[0]->isChecked()) return false;
            key(Qt::Key_Left);
            if (!iconIs('n')) return false;
            key(Qt::Key_Right);
            if (!iconIs('q')) return false;
            for (char piece : QByteArray("qrbn")) {
                if (!iconIs(piece)) return false;
                key(Qt::Key_Return);
                if (selected != QString(white ? "d7e8" : "d2e1") + QChar(piece)) return false;
                key(Qt::Key_Down);
            }
            key(Qt::Key_Up);
            if (!iconIs('n')) return false;
            key(Qt::Key_Escape);
            if (board.isPromoting() || picker->isVisible() ||
                source->icon().pixmap(50, 50).toImage() != pawn ||
                target->icon().pixmap(50, 50).toImage() != captured ||
                position[from][3] != (white ? 'P' : 'p')) return false;
            board.setSelection(from, 3, {white ? "e8" : "e1"});
            board.beginPromotion(to, 4);
            options.back()->click();
            if (board.isPromoting() || picker->isVisible()) return false;
            board.setSelection(from, 3, {white ? "e8" : "e1"});
            board.beginPromotion(to, 4);
            source->click();
            if (board.isPromoting() || picker->isVisible()) return false;
            board.setSelection(from, 3, {white ? "e8" : "e1"});
            board.beginPromotion(to, 4);
            board.setPosition(position);
            board.refresh();
            if (board.isPromoting() || source->icon().pixmap(50, 50).toImage() != pawn) return false;
            for (QTimer *timer : board.findChildren<QTimer *>()) {
                if (timer->isActive()) return false;
            }
        }
    }
    return true;
}

bool inputInteractionTest()
{
    CommandInputWidget input(64);
    int submissions = 0;
    QObject::connect(&input, &CommandInputWidget::submitRequested,
                     [&submissions]() { ++submissions; });

    input.setText(QStringLiteral("first"));
    input.rememberSubmission(input.text());
    input.setText(QStringLiteral("second"));
    input.rememberSubmission(input.text());
    input.clear();

    QKeyEvent up(QEvent::KeyPress, Qt::Key_Up, Qt::NoModifier);
    QApplication::sendEvent(&input, &up);
    const bool newest = input.text() == QStringLiteral("second") &&
                        input.hasSelectedText();
    QApplication::sendEvent(&input, &up);
    const bool oldest = input.text() == QStringLiteral("first");
    QKeyEvent down(QEvent::KeyPress, Qt::Key_Down, Qt::NoModifier);
    QApplication::sendEvent(&input, &down);
    QApplication::sendEvent(&input, &down);
    const bool blank = input.text().isEmpty();

    input.setText(QStringLiteral("unfinished draft"));
    QApplication::sendEvent(&input, &down);
    QApplication::sendEvent(&input, &up);
    QApplication::sendEvent(&input, &down);
    const bool restoredDraft = input.text() == QStringLiteral("unfinished draft");

    input.setText(QStringLiteral("submit"));
    input.setCursorPosition(2);
    input.setSubmissionEnabled(false);
    const bool editPreserved = input.text() == QStringLiteral("submit") &&
                               input.cursorPosition() == 2;
    QKeyEvent disabledReturn(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
    QApplication::sendEvent(&input, &disabledReturn);
    const bool disabled = submissions == 0;
    input.setSubmissionEnabled(true);
    QKeyEvent controlReturn(QEvent::KeyPress, Qt::Key_Return, Qt::ControlModifier);
    QApplication::sendEvent(&input, &controlReturn);
    return newest && oldest && blank && restoredDraft && editPreserved && disabled && submissions == 1;
}

bool stopAnimationsTest()
{
    char position[8][8];
    std::memset(position, '.', sizeof(position));
    position[6][4] = 'P';
    BoardWidget board;
    board.setPosition(position);
    board.setPiecesVisible(true);
    board.refresh();
    auto *piece = squareButton(board, QStringLiteral("E2"));
    auto *destination = squareButton(board, QStringLiteral("E4"));
    if (!piece || !destination || piece->icon().isNull()) return false;
    const QString originalStyle = destination->styleSheet();
    board.animatePiecesMorph();
    int cancellations = 0;
    board.flashPieceAt(6, 4, [&](bool cancelled) {
        if (cancelled) {
            ++cancellations;
        }
    });
    board.showDestinationFeedback(4, 4);
    if (!piece->icon().isNull() || destination->styleSheet() == originalStyle) return false;
    board.showDestinationFeedback(4, 3);
    auto *nextDestination = squareButton(board, QStringLiteral("D4"));
    if (!nextDestination || destination->styleSheet() != originalStyle ||
        !nextDestination->styleSheet().contains(QStringLiteral(SHZ_SQ_HIT))) return false;
    board.stopAnimations();
    board.stopAnimations();
    for (QTimer *timer : board.findChildren<QTimer *>()) {
        if (timer->isActive()) {
            return false;
        }
    }
    return cancellations == 1 && !piece->icon().isNull() &&
           !nextDestination->styleSheet().contains(QStringLiteral(SHZ_SQ_HIT));
}

// The frame's style sheet must reach the screen: its outer edge, and the
// engine's violet while Stockfish plays.
bool boardFrameTest()
{
    BoardWidget board;
    board.show();
    QApplication::processEvents();
    const auto edge = [&board]() {
        const QImage image = board.grab().toImage();
        return image.pixelColor(0, image.height() / 2);
    };
    const bool framed = edge() == QColor(QStringLiteral(SHZ_BOARD_EDGE));
    board.setBotMode(true);
    const bool violet = edge() == QColor(QStringLiteral(SHZ_BOT));
    return framed && violet;
}

// Mean brightness of the opaque pixels, or -1 when there are none.
int pieceBrightness(char piece)
{
    const QSizeF size(400, 400);
    const Board3d::Layer layer =
        Board3d::render(Board3d::View::fitted(size), size, 1.0, {{4, 7, piece}});
    qint64 sum = 0;
    qint64 count = 0;
    for (int y = 0; y < layer.image.height(); ++y) {
        for (int x = 0; x < layer.image.width(); ++x) {
            const QRgb pixel = layer.image.pixel(x, y);
            if (qAlpha(pixel) == 255) {
                sum += qGray(pixel);
                ++count;
            }
        }
    }
    return count > 0 ? static_cast<int>(sum / count) : -1;
}

bool view3dTest()
{
    for (char piece : QByteArray("KQRBNP")) {
        const int white = pieceBrightness(piece);
        const int black = pieceBrightness(static_cast<char>(piece - 'A' + 'a'));
        if (white < 0 || black < 0 || white < black + 80) {
            std::fprintf(stderr, "view3d: piece %c white=%d black=%d\n", piece, white, black);
            return false;
        }
    }
    // Each set has its own meshes; an unknown one selects MERIDA.
    const auto king = [] {
        const QSizeF size(400, 400);
        return Board3d::render(Board3d::View::fitted(size), size, 1.0, {{4, 7, 'K'}}).image;
    };
    PieceRenderer::setPieceSet(QStringLiteral("california"));
    const QImage califKing = king();
    PieceRenderer::setPieceSet(QStringLiteral("merida"));
    const QImage meridaKing = king();
    PieceRenderer::setPieceSet(QStringLiteral("__missing_piece_set__"));
    const bool fallsBack = PieceRenderer::pieceSet() == QStringLiteral("merida") &&
                           king() == meridaKing && !PieceRenderer::pieceIcon('K').isNull();
    if (califKing.isNull() || meridaKing.isNull() || meridaKing == califKing || !fallsBack) {
        std::fprintf(stderr, "view3d: piece sets do not change the 3D pieces %d %d %d %d\n",
                     califKing.isNull(), meridaKing.isNull(), meridaKing == califKing,
                     !fallsBack);
        return false;
    }

    PieceRenderer::setBoardTexture(QString());
    char position[8][8];
    std::memset(position, '.', sizeof(position));
    BoardWidget board;
    board.setPosition(position);
    board.setPiecesVisible(true);
    board.setView3d(true);
    board.refresh();
    board.show();
    QApplication::processEvents();

    int activatedRow = -1;
    int activatedCol = -1;
    QObject::connect(&board, &BoardWidget::squareActivated,
                     [&activatedRow, &activatedCol](int row, int col) {
        activatedRow = row;
        activatedCol = col;
    });
    const auto mouse = [&](QEvent::Type type, const QPoint &pos, Qt::MouseButton button,
                           Qt::MouseButtons held) {
        QMouseEvent event(type, QPointF(pos), board.mapToGlobal(QPointF(pos)), button, held,
                          Qt::NoModifier);
        QApplication::sendEvent(&board, &event);
    };
    const auto clickAt = [&](const QPoint &pos) {
        activatedRow = activatedCol = -1;
        mouse(QEvent::MouseButtonPress, pos, Qt::LeftButton, Qt::LeftButton);
        mouse(QEvent::MouseButtonRelease, pos, Qt::LeftButton, Qt::NoButton);
    };
    const auto allSquaresMap = [&]() {
        bool mapped = true;
        for (int row = 0; row < 8; ++row) {
            for (int col = 0; col < 8; ++col) {
                clickAt(board.squareGeometry(row, col).center());
                mapped = mapped && activatedRow == row && activatedCol == col;
            }
        }
        return mapped;
    };
    bool floorMapped = true;
    for (bool whiteAtBottom : {false, true}) {
        board.setWhiteAtBottom(whiteAtBottom);
        board.refresh();
        floorMapped = allSquaresMap() && floorMapped;
    }

    // Dragging orbits the camera and picks nothing; the squares follow it,
    // also on a bigger board, and the home button brings the camera back.
    QPushButton *home = nullptr;
    QPushButton *cameraMode = nullptr;
    QPushButton *viewSwitch = nullptr;
    for (QPushButton *button : board.findChildren<QPushButton *>()) {
        if (button->accessibleName() == QStringLiteral("Reset view")) home = button;
        if (button->accessibleName() == QStringLiteral("Move camera")) cameraMode = button;
        if (button->accessibleName() == QStringLiteral("2D board")) viewSwitch = button;
    }
    // The view buttons sit in the top right corner; the 2D/3D one asks for the switch.
    bool switchAsked = false;
    QObject::connect(&board, &BoardWidget::view3dToggleRequested,
                     [&switchAsked]() { switchAsked = true; });
    if (viewSwitch != nullptr) viewSwitch->click();
    const bool viewButtons = viewSwitch != nullptr && switchAsked && viewSwitch->isVisible() &&
                             viewSwitch->geometry().right() >= board.width() - 4 &&
                             viewSwitch->y() <= 4 && cameraMode != nullptr &&
                             cameraMode->y() == viewSwitch->y() &&
                             cameraMode->x() < viewSwitch->x();
    const QPoint grab = board.rect().center();
    const auto dragAndWheel = [&]() {
        activatedRow = -1;
        mouse(QEvent::MouseButtonPress, grab, Qt::RightButton, Qt::RightButton);
        mouse(QEvent::MouseMove, grab + QPoint(150, -40), Qt::NoButton, Qt::RightButton);
        mouse(QEvent::MouseButtonRelease, grab + QPoint(150, -40), Qt::RightButton, Qt::NoButton);
        QWheelEvent wheel(QPointF(grab), board.mapToGlobal(QPointF(grab)), QPoint(),
                          QPoint(0, 240), Qt::NoButton, Qt::NoModifier, Qt::NoScrollPhase, false);
        QApplication::sendEvent(&board, &wheel);
    };
    // Off, the camera stays put; on, dragging turns it and the wheel zooms.
    dragAndWheel();
    const bool cameraLocked = cameraMode != nullptr && cameraMode->isVisible() &&
                              board.camera().isHome();
    if (cameraMode != nullptr) cameraMode->setChecked(true);
    dragAndWheel();
    const Board3d::Camera turned = board.camera();
    const bool orbited = cameraLocked && home != nullptr && activatedRow < 0 &&
                         turned.azimuth < -30 && turned.elevation < 44 && turned.zoom > 1.1 &&
                         home->isVisible() && allSquaresMap();
    // Unzoomed, the whole board stays in view from any side.
    bool inView = true;
    for (double azimuth : {45.0, 135.0, -100.0}) {
        Board3d::Camera side;
        side.azimuth = azimuth;
        board.setCamera(side);
        for (int row = 0; row < 8; ++row) {
            for (int col = 0; col < 8; ++col) {
                inView = inView && board.rect().contains(board.squareGeometry(row, col));
            }
        }
    }
    board.setExpanding(true);
    board.resize(1100, 760);
    QApplication::processEvents();
    const bool expanded = board.width() == 1100 && allSquaresMap();
    if (home != nullptr) home->click();
    const bool homed = home != nullptr && board.camera().isHome() && !home->isVisible();
    if (cameraMode != nullptr) cameraMode->setChecked(false);
    board.setExpanding(false);
    QApplication::processEvents();
    // White at bottom: e8 is the back row, and a piece there rises above the floor.
    const QRect e8 = board.squareGeometry(0, 4);
    const QPoint above(e8.center().x(), e8.top() - 3);
    clickAt(above);
    const bool emptyHitsFloor = activatedRow < 0;
    position[0][4] = 'p';
    board.setPosition(position);
    board.refresh();
    clickAt(above);
    const bool pieceHitFirst = activatedRow == 0 && activatedCol == 4;
    clickAt(QPoint(2, 2));
    const bool outsideIgnored = activatedRow < 0;

    board.setFocus();
    QKeyEvent left(QEvent::KeyPress, Qt::Key_Left, Qt::NoModifier);
    QKeyEvent enter(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
    QApplication::sendEvent(&board, &left);
    QApplication::sendEvent(&board, &enter);
    const bool keyboard = activatedRow == 0 && activatedCol == 3;

    position[1][3] = 'P';
    board.setPosition(position);
    board.setSelection(1, 3, QStringList{QStringLiteral("d8")});
    board.beginPromotion(0, 3);
    auto *picker = board.findChild<QWidget *>(QStringLiteral("promotionPicker"));
    const bool pickerPlaced = board.isPromoting() && picker != nullptr && picker->isVisible() &&
                              board.rect().contains(picker->geometry()) &&
                              !picker->geometry().intersects(board.squareGeometry(0, 3));
    clickAt(board.squareGeometry(4, 4).center());
    const bool clickCancels = !board.isPromoting() && activatedRow < 0;

    board.setView3d(false);
    const bool flatBack = squareButton(board, QStringLiteral("E2")) != nullptr &&
                          squareButton(board, QStringLiteral("E2"))->isVisible() &&
                          viewSwitch != nullptr && viewSwitch->isVisible() &&
                          viewSwitch->text() == QStringLiteral("3D") &&
                          cameraMode != nullptr && !cameraMode->isVisible();
    // The 2D board grows too: bigger squares, centred, full screen at the bottom right.
    QPushButton *fullScreen = nullptr;
    for (QPushButton *button : board.findChildren<QPushButton *>()) {
        if (button->accessibleName() == QStringLiteral("Full screen")) fullScreen = button;
    }
    board.setExpanding(true);
    board.resize(1100, 760);
    QApplication::processEvents();
    const QRect grid = board.squareGeometry(0, 0).united(board.squareGeometry(7, 7));
    const bool flatGrown = board.squareGeometry(0, 0).width() > 52 &&
                           qAbs(grid.center().x() - board.width() / 2) <= 2 &&
                           qAbs(grid.center().y() - board.height() / 2) <= 2 &&
                           fullScreen != nullptr && fullScreen->isVisible() &&
                           fullScreen->geometry().right() >= board.width() - 4 &&
                           fullScreen->geometry().bottom() >= board.height() - 4;
    board.setExpanding(false);
    QApplication::processEvents();
    const bool flatShrunk = board.squareGeometry(0, 0).width() == 52;
    if (!(floorMapped && emptyHitsFloor && pieceHitFirst && outsideIgnored && keyboard &&
          pickerPlaced && clickCancels && flatBack && orbited && inView && expanded &&
          homed && viewButtons && flatGrown && flatShrunk)) {
        std::fprintf(stderr, "view3d: floor=%d empty=%d piece=%d outside=%d keys=%d"
                     " picker=%d cancel=%d flat=%d orbit=%d view=%d expand=%d home=%d"
                     " buttons=%d flatgrow=%d flatshrink=%d\n",
                     floorMapped, emptyHitsFloor, pieceHitFirst, outsideIgnored, keyboard,
                     pickerPlaced, clickCancels, flatBack, orbited, inView, expanded, homed,
                     viewButtons, flatGrown, flatShrunk);
        return false;
    }
    return true;
}

bool gameStatsOverlayTest()
{
    BoardWidget::GameStatsView view;
    view.result = QStringLiteral("Agreed draw");
    view.names[0] = QStringLiteral("NACHO");
    view.names[1] = QStringLiteral("PEPE");
    view.partial = true;
    view.metrics[0] = view.metrics[1] = QStringList{
        QStringLiteral("15:00:00"), QStringLiteral("1:00:00"),
        QStringLiteral("1:00:00"), QStringLiteral("1"),
        QStringLiteral("0:01"), QStringLiteral("255+")
    };
    view.share[0] = QStringLiteral("50%");
    view.share[1] = QStringLiteral("50%");
    view.material[0] = view.material[1] = QStringLiteral("39");
    view.captured[0] = QStringLiteral("qrrbbnnpppppppp");
    view.captured[1] = QStringLiteral("QRRBBNNPPPPPPPP");
    BoardWidget board;
    board.show();
    board.showGameStats(view);
    QApplication::processEvents();
    auto *panel = board.findChild<QWidget *>(QStringLiteral("gameStatsPanel"));
    if (!board.gameStatsVisible() || panel == nullptr || panel->size() != QSize(416, 416)) return false;
    QLabel *headers[2] = {};
    for (QLabel *label : panel->findChildren<QLabel *>()) {
        if (label->text().startsWith(QStringLiteral("\u25cb "))) headers[0] = label;
        if (label->text().startsWith(QStringLiteral("\u25cf "))) headers[1] = label;
    }
    if (headers[0] == nullptr || headers[1] == nullptr) return false;
    int captures = 0;
    for (QLabel *label : panel->findChildren<QLabel *>()) {
        if (label->accessibleName().startsWith(QStringLiteral("Captured "))) {
            ++captures;
            const QRect icon(label->mapTo(panel, QPoint()), label->size());
            if (!panel->rect().contains(icon)) return false;
            // Each side's pieces sit under its own header: White took the
            // lower-case (black) pieces.
            QLabel *header = headers[label->accessibleName().back().isLower() ? 0 : 1];
            const QRect column(header->mapTo(panel, QPoint()), header->size());
            if (icon.left() < column.left() || icon.right() > column.right()) return false;
        }
    }
    auto *total = panel->findChild<QLabel *>(QStringLiteral("gameStatsTIME0"));
    auto *fastAt = panel->findChild<QLabel *>(QStringLiteral("gameStatsFASTAT1"));
    auto *share = panel->findChild<QLabel *>(QStringLiteral("gameStatsShare0"));
    auto *material = panel->findChild<QLabel *>(QStringLiteral("gameStatsMaterial1"));
    if (captures != 30 || total == nullptr || total->text() != QStringLiteral("15:00:00") ||
        fastAt == nullptr || fastAt->text() != QStringLiteral("255+") ||
        share == nullptr || share->text() != QStringLiteral("50%") ||
        material == nullptr || material->text() != QStringLiteral("39") ||
        !panel->findChildren<QPushButton *>().isEmpty()) return false;
    for (QWidget *child : panel->findChildren<QWidget *>()) {
        if (child->isVisible() &&
            !panel->rect().contains(QRect(child->mapTo(panel, QPoint()), child->size()))) return false;
    }
    // The page has no button of its own and no key closes it: the owner's
    // toggle hides it and hears about every change.
    int shown = 0, hidden = 0;
    QObject::connect(&board, &BoardWidget::gameStatsVisibilityChanged,
                     [&shown, &hidden](bool visible) { ++(visible ? shown : hidden); });
    board.showGameStats(view);
    if (hidden != 0 || shown != 0) return false;
    QKeyEvent key(QEvent::KeyPress, Qt::Key_Escape, Qt::NoModifier);
    QApplication::sendEvent(&board, &key);
    if (!board.gameStatsVisible()) return false;
    board.hideGameStats();
    board.hideGameStats();
    if (board.gameStatsVisible() || hidden != 1) return false;
    board.showGameStats(view);
    return board.gameStatsVisible() && shown == 1;
}

bool matchesGameStatsView(BoardWidget &board, const BoardWidget::GameStatsView &view,
                          bool compareArtwork = false)
{
    auto *panel = board.findChild<QWidget *>(QStringLiteral("gameStatsPanel"));
    if (!board.gameStatsVisible() || !panel || panel->size() != QSize(416, 416)) return false;
    const auto matches = [panel](const QString &id, const QString &text, bool visible = true) {
        auto *label = panel->findChild<QLabel *>(id);
        return label && label->isVisible() == visible && (!visible || label->text() == text);
    };
    if (!matches(QStringLiteral("gameStatsResult"), view.result)) return false;
    const QStringList ids{"TIME", "AVG", "LONGEST", "AT", "FASTEST", "FASTAT"};
    QString captures[2];
    bool names[2] = {}, partial = false;
    for (QLabel *label : panel->findChildren<QLabel *>()) {
        if (!label->isVisible()) continue;
        if (!panel->rect().contains(QRect(label->mapTo(panel, QPoint()), label->size()))) return false;
        names[0] |= label->text() == QStringLiteral("\u25cb ") + view.names[0];
        names[1] |= label->text() == QStringLiteral("\u25cf ") + view.names[1];
        partial |= label->text() == QStringLiteral("PARTIAL - since load");
        if (label->accessibleName().startsWith(QStringLiteral("Captured "))) {
            const QChar piece = label->accessibleName().back();
            captures[piece.isLower() ? 0 : 1] += piece;
            if (label->pixmap().isNull()) return false;
            if (compareArtwork && label->pixmap().toImage() !=
                PieceRenderer::pieceIcon(piece.toLatin1()).pixmap(24, 24).toImage()) return false;
        }
    }
    if (!names[0] || !names[1] || partial != view.partial) return false;
    for (int side = 0; side < 2; ++side) {
        if (captures[side] != view.captured[side] ||
            !matches(QStringLiteral("gameStatsShare%1").arg(side), view.share[side],
                     !view.metrics[side].isEmpty() && !view.share[side].isEmpty()) ||
            !matches(QStringLiteral("gameStatsMaterial%1").arg(side),
                     view.material[side].isEmpty() ? QStringLiteral("0") : view.material[side])) return false;
        for (int row = 0; row < ids.size(); ++row) {
            if (!matches(QStringLiteral("gameStats%1%2").arg(ids[row]).arg(side),
                         view.metrics[side].value(row), row < view.metrics[side].size())) return false;
        }
    }
    return true;
}

bool gameStatsRefreshTest()
{
    const QString previousSet = PieceRenderer::pieceSet();
    PieceRenderer::setPieceSet(QString());
    const bool ok = []() {
        BoardWidget board;
        board.show();
        int shown = 0, hidden = 0;
        QObject::connect(&board, &BoardWidget::gameStatsVisibilityChanged,
                         [&](bool visible) { ++(visible ? shown : hidden); });
        const auto check = [&](const BoardWidget::GameStatsView &view) {
            board.showGameStats(view);
            QApplication::processEvents();
            return matchesGameStatsView(board, view, true);
        };
        BoardWidget::GameStatsView view;
        if (!check(view)) return false;
        view.result = QStringLiteral("Playing");
        view.names[0] = QStringLiteral("WHITE");
        view.names[1] = QStringLiteral("BLACK");
        view.partial = true;
        view.metrics[0] = view.metrics[1] = QStringList{"0:30", "0:03", "0:10", "4", "0:02", "2"};
        view.share[0] = QStringLiteral("40%");
        view.share[1] = QStringLiteral("60%");
        view.material[0] = view.material[1] = QStringLiteral("39");
        view.captured[0] = QStringLiteral("qrrbbnnpppppppp");
        view.captured[1] = QStringLiteral("QRRBBNNPPPPPPPP");
        if (!check(view)) return false;
        // Same captures, different artwork: refreshing must use the current set.
        const auto sets = PieceRenderer::pieceSets();
        if (sets.isEmpty()) return false;
        PieceRenderer::setPieceSet(sets.first());
        if (!check(view)) return false;
        board.setWhiteAtBottom(!board.whiteAtBottom());
        board.refresh();
        view.result = QStringLiteral("Agreed draw");
        view.names[0] = QStringLiteral("NACHO");
        view.names[1] = QStringLiteral("PEPE");
        view.partial = false;
        view.metrics[0] = QStringList{QStringLiteral("0:05")};
        view.metrics[1].clear();
        view.share[0].clear();
        view.share[1].clear();
        view.material[0] = QStringLiteral("3");
        view.material[1].clear();
        view.captured[0] = QStringLiteral("n");
        view.captured[1].clear();
        if (!check(view) || shown != 1 || hidden != 0) return false;
        board.hideGameStats();
        board.hideGameStats();
        if (hidden != 1 || board.gameStatsVisible()) return false;
        return check(BoardWidget::GameStatsView{}) && shown == 2 && hidden == 1;
    }();
    PieceRenderer::setPieceSet(previousSet);
    return ok;
}

bool gameStatsBenchmark()
{
    if (qEnvironmentVariableIntValue("SHATRANJ_QT_BENCH") != 1) return true;
#ifndef NDEBUG
    std::fprintf(stderr, "QT_BENCH requires a Release build\n");
    return false;
#else
    BoardWidget::GameStatsView views[2];
    for (int i = 0; i < 2; ++i) {
        auto &view = views[i];
        view.result = i ? QStringLiteral("Agreed draw") : QStringLiteral("Playing");
        view.names[0] = i ? QStringLiteral("NACHO") : QStringLiteral("WHITE");
        view.names[1] = i ? QStringLiteral("PEPE") : QStringLiteral("BLACK");
        view.partial = i != 0;
        for (int side = 0; side < 2; ++side) {
            view.metrics[side] = i ? QStringList{"15:00:00", "1:00:00", "1:00:00", "1", "0:01", "255+"}
                                   : QStringList{"0:30", "0:03", "0:10", "4", "0:02", "2"};
            view.share[side] = i ? QStringLiteral("50%") : QStringLiteral("45%");
            view.material[side] = i ? QStringLiteral("39") : QStringLiteral("2");
        }
        view.captured[0] = i ? QStringLiteral("qrrbbnnpppppppp") : QStringLiteral("pp");
        view.captured[1] = i ? QStringLiteral("QRRBBNNPPPPPPPP") : QStringLiteral("PP");
    }
    constexpr int warmups = 2, samples = 9, refreshes = 12;
    QVector<qint64> openCall, openPaint, refreshCall, refreshPaint;
    const auto deliverAndPaint = []() {
        QApplication::sendPostedEvents(nullptr, QEvent::LayoutRequest);
        QApplication::processEvents();
    };
    for (int sample = -warmups; sample < samples; ++sample) {
        BoardWidget board;
        board.show();
        deliverAndPaint();
        int shown = 0;
        QObject::connect(&board, &BoardWidget::gameStatsVisibilityChanged,
                         [&shown](bool visible) { if (visible) ++shown; });
        QElapsedTimer timer;
        timer.start();
        board.showGameStats(views[0]);
        const qint64 openingCall = timer.nsecsElapsed();
        deliverAndPaint();
        board.repaint();
        const qint64 openingPaint = timer.nsecsElapsed();
        if (!matchesGameStatsView(board, views[0]) || shown != 1) return false;
        qint64 calls = 0, paints = 0;
        for (int iteration = 0; iteration < refreshes; ++iteration) {
            const auto &view = views[(iteration + 1) % 2];
            timer.restart();
            board.showGameStats(view);
            calls += timer.nsecsElapsed();
            deliverAndPaint();
            board.repaint();
            paints += timer.nsecsElapsed();
            if (!matchesGameStatsView(board, view) || shown != 1) return false;
        }
        if (sample < 0) continue;
        openCall.append(openingCall);
        openPaint.append(openingPaint);
        refreshCall.append(calls / refreshes);
        refreshPaint.append(paints / refreshes);
    }
    const auto report = [](const char *name, QVector<qint64> values) {
        std::fprintf(stderr, "QT_BENCH stats_%s samples_us=", name);
        for (qint64 value : values) std::fprintf(stderr, " %.3f", value / 1000.0);
        std::sort(values.begin(), values.end());
        std::fprintf(stderr, " median_us=%.3f\n", values[values.size() / 2] / 1000.0);
    };
    std::fprintf(stderr, "QT_BENCH stats Release offscreen warmups=%d samples=%d refreshes_per_sample=%d paint_includes_call=1\n",
                 warmups, samples, refreshes);
    report("open_call", openCall);
    report("open_paint", openPaint);
    report("refresh_call", refreshCall);
    report("refresh_paint", refreshPaint);
    return true;
#endif
}

bool board3dBoundsAndDprTest()
{
    const QSizeF badSizes[] = {QSizeF(0, 0), QSizeF(-10, 100), QSizeF(100, 0), QSizeF(100, -5)};
    for (const QSizeF &bad : badSizes) {
        const Board3d::View view = Board3d::View::fitted(QSizeF(400, 400));
        if (!Board3d::render(view, bad, 1.0, {{0, 0, 'K'}}).image.isNull()) return false;
        QImage flat(416, 416, QImage::Format_ARGB32_Premultiplied);
        flat.fill(Qt::black);
        if (!Board3d::floorImage(view, flat, bad, 1.0).isNull()) return false;
    }
    const QSizeF size(400, 400);
    const Board3d::Layer fractional =
        Board3d::render(Board3d::View::fitted(size), size, 1.25, {{4, 7, 'K'}}, 2.0);
    return fractional.image.size() == QSize(500, 500) &&
           fractional.image.devicePixelRatio() == 1.25;
}

bool gameStatsBlocksBoardInputTest()
{
    char position[8][8];
    std::memset(position, '.', sizeof(position));
    position[6][4] = 'P';
    BoardWidget board;
    board.setPosition(position);
    board.setPiecesVisible(true);
    board.setView3d(true);
    board.refresh();
    board.show();
    QApplication::processEvents();

    // Invalid selection must not start promotion (runtime bounds guard).
    board.clearSelection();
    board.beginPromotion(0, 0);
    if (board.isPromoting()) return false;

    BoardWidget::GameStatsView view;
    view.result = QStringLiteral("Playing");
    view.names[0] = QStringLiteral("WHITE");
    view.names[1] = QStringLiteral("BLACK");
    board.showGameStats(view);
    QApplication::processEvents();

    int activated = 0;
    QObject::connect(&board, &BoardWidget::squareActivated,
                     [&activated](int, int) { ++activated; });

    QPushButton *cameraMode = nullptr;
    for (QPushButton *button : board.findChildren<QPushButton *>()) {
        if (button->accessibleName() == QStringLiteral("Move camera")) cameraMode = button;
    }
    if (cameraMode) cameraMode->setChecked(true);

    const QPoint pt = board.squareGeometry(6, 4).center();
    QMouseEvent press(QEvent::MouseButtonPress, QPointF(pt), board.mapToGlobal(QPointF(pt)),
                      Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
    QApplication::sendEvent(&board, &press);
    QMouseEvent rightPress(QEvent::MouseButtonPress, QPointF(2, 2), board.mapToGlobal(QPointF(2, 2)),
                           Qt::RightButton, Qt::RightButton, Qt::NoModifier);
    QMouseEvent rightMove(QEvent::MouseMove, QPointF(120, 2), board.mapToGlobal(QPointF(120, 2)),
                          Qt::NoButton, Qt::RightButton, Qt::NoModifier);
    QMouseEvent rightRelease(QEvent::MouseButtonRelease, QPointF(120, 2), board.mapToGlobal(QPointF(120, 2)),
                             Qt::RightButton, Qt::NoButton, Qt::NoModifier);
    QApplication::sendEvent(&board, &rightPress);
    QApplication::sendEvent(&board, &rightMove);
    QApplication::sendEvent(&board, &rightRelease);
    QWheelEvent wheel(QPointF(2, 2), board.mapToGlobal(QPointF(2, 2)), QPoint(),
                      QPoint(0, 240), Qt::NoButton, Qt::NoModifier, Qt::NoScrollPhase, false);
    QApplication::sendEvent(&board, &wheel);
    board.setFocus();
    QKeyEvent enter(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
    QApplication::sendEvent(&board, &enter);
    if (activated != 0 || !board.camera().isHome()) return false;

    board.setView3d(false);
    QApplication::processEvents();
    if (QPushButton *e2 = squareButton(board, QStringLiteral("E2"))) {
        e2->click();
    }
    return activated == 0 && board.gameStatsVisible();
}

} // namespace

int main(int argc, char **argv)
{
    qputenv("QT_QPA_PLATFORM", QByteArray("offscreen"));
    QApplication app(argc, argv);
    return helpLanguagesTest() && boardProjectionTest() && inputInteractionTest() && stopAnimationsTest() &&
           boardFrameTest() && view3dTest() && gameStatsOverlayTest() && gameStatsRefreshTest() && promotionPreviewTest() &&
           board3dBoundsAndDprTest() && gameStatsBlocksBoardInputTest() &&
           gameStatsBenchmark() ? 0 : 1;
}
