#ifndef PIECE_RENDERER_H
#define PIECE_RENDERER_H

#include <QColor>
#include <QIcon>
#include <QImage>
#include <QStringList>
#include <QString>

#include <cstdint>

namespace PieceRenderer {

QString assetPath(const QString &relativePath);

// An unknown name selects the default set.
void setPieceSet(const QString &name);
QString pieceSet();
QStringList pieceSets();

void setBoardTexture(const QString &name);
QString boardTexture();
QStringList boardTextures();

// Which vertex of the 8x8 block a square sits on, so the inner corners get the
// same blunt radius as the frame drawn around them.
enum SquareCorner : uint8_t {
    CornerNone = 0,
    CornerTopLeft,
    CornerTopRight,
    CornerBottomLeft,
    CornerBottomRight
};

QString boardSquareStyle(int row, int col, int squareSize,
                         const QString &background, const QString &foreground,
                         const QString &border, SquareCorner corner = CornerNone);
QIcon boardSquareIcon(char piece, int row, int col, int squareSize,
                      int pieceIconSize, bool pieceVisible, bool legalHint,
                      bool targetHighlight, SquareCorner corner = CornerNone,
                      qreal dpr = 1.0);

// Frame ground behind the board: the selected texture's dark square, pushed
// down, so the well tracks the chosen board instead of a fixed near-black.
QColor boardWellColor(int squareSize);

QIcon pieceIcon(char piece);

QIcon makeShatranjIcon();

QImage boardTextureImage(int squareSize, qreal dpr = 1.0);

} // namespace PieceRenderer

#endif // PIECE_RENDERER_H
