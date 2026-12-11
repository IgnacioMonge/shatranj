#include "pc/client/piece_renderer.h"
#include "pc/client/board_widget.h"

#include <QApplication>
#include <QColor>
#include <QImage>
#include <QPushButton>

#include <cstdio>

static bool scaledBoardRetainsColor(const QString &name)
{
    constexpr int squareSize = 52;

    PieceRenderer::setBoardTexture(name);
    const QImage board = PieceRenderer::boardTextureImage(squareSize);
    if (board.size() != QSize(squareSize * 8, squareSize * 8)) {
        std::fprintf(stderr, "FAIL: %s board texture did not load\n",
                     name.toUtf8().constData());
        return false;
    }

    const QColor darkSquare = board.pixelColor(squareSize + squareSize / 2,
                                                squareSize / 2);
    if (darkSquare.red() == darkSquare.green() &&
        darkSquare.green() == darkSquare.blue()) {
        std::fprintf(stderr,
                     "FAIL: %s lost its color palette while scaling\n",
                     name.toUtf8().constData());
        return false;
    }
    return true;
}

static bool missingBoardUsesPlainHints()
{
    PieceRenderer::setBoardTexture(QString());
    BoardWidget board;
    board.setWhiteAtBottom(true);
    board.refresh();
    board.setSelection(6, 4, {QStringLiteral("e4")});
    board.setTarget(4, 4);
    QPushButton *target = nullptr;
    for (auto *button : board.findChildren<QPushButton *>()) {
        if (button->accessibleName() == QStringLiteral("Board square E4")) target = button;
    }
    if (!target) return false;
    const QString style = target->styleSheet();
    const QSize iconSize = target->iconSize();
    PieceRenderer::setBoardTexture(QStringLiteral("__missing_board_texture__.png"));
    board.refresh();
    const bool ok = PieceRenderer::boardTextureImage(52).isNull() &&
                    style.contains(QStringLiteral("qradialgradient")) &&
                    target->styleSheet() == style && target->iconSize() == iconSize;
    if (!ok) std::fprintf(stderr, "FAIL: missing board texture changed plain-board move hints\n");
    PieceRenderer::setBoardTexture(QString());
    return ok;
}

static bool hidpiSquareIconHasPhysicalResolution()
{
    PieceRenderer::setBoardTexture(QStringLiteral("blue.png"));
    PieceRenderer::setPieceSet(QStringLiteral("merida"));
    const QImage hiBoard = PieceRenderer::boardTextureImage(52, 2.0);
    if (hiBoard.size() != QSize(52 * 2 * 8, 52 * 2 * 8) ||
        hiBoard.devicePixelRatio() != 2.0) {
        std::fprintf(stderr, "FAIL: HiDPI board texture resolution mismatch\n");
        return false;
    }
    const QIcon icon = PieceRenderer::boardSquareIcon(
        'K', 0, 0, 52, 50, true, false, false, PieceRenderer::CornerTopLeft, 2.0);
    const QPixmap pm = icon.pixmap(QSize(52, 52), 2.0);
    if (pm.size() != QSize(104, 104) || pm.devicePixelRatio() != 2.0) {
        std::fprintf(stderr, "FAIL: HiDPI square icon size=%dx%d dpr=%.2f\n",
                     pm.width(), pm.height(), pm.devicePixelRatio());
        return false;
    }
    PieceRenderer::setBoardTexture(QString());
    return true;
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);

    return scaledBoardRetainsColor(QStringLiteral("blue.png")) &&
                   scaledBoardRetainsColor(QStringLiteral("green.png")) &&
                   missingBoardUsesPlainHints() &&
                   hidpiSquareIconHasPhysicalResolution()
               ? 0
               : 1;
}
