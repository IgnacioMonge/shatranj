#include "piece_renderer.h"

#include "ui_theme.h"

#include <QByteArray>
#include <QColor>
#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QHash>
#include <QImage>
#include <QPainter>
#include <QPainterPath>
#include <QPixmap>
#include <QSvgRenderer>
#include <QString>
#include <QStringList>
#include <QtGlobal>

namespace PieceRenderer {

struct SquareIconKey {
    quint16 squareSize = 0;
    quint16 pieceIconSize = 0;
    int dprMilli = 1000;
    qint8 row = 0;
    qint8 col = 0;
    char piece = 0;
    quint8 flags = 0;

    bool operator==(const SquareIconKey &other) const
    {
        return squareSize == other.squareSize &&
               pieceIconSize == other.pieceIconSize &&
               dprMilli == other.dprMilli &&
               row == other.row &&
               col == other.col &&
               piece == other.piece &&
               flags == other.flags;
    }
};

static_assert(sizeof(SquareIconKey) == 12,
              "SquareIconKey must stay packed for qHashBits");

inline size_t qHash(const SquareIconKey &key, size_t seed = 0) noexcept
{
    return qHashBits(&key, sizeof(key), seed);
}

static const QString kDefaultPieceSet = QStringLiteral("merida");
static QString g_pieceSet = kDefaultPieceSet;
static QString g_boardTexture;
static QHash<char, QIcon> s_iconCache;
static QHash<SquareIconKey, QIcon> s_squareIconCache;
static QHash<qint64, QImage> s_boardCache;  // by (squareSize, dprMilli): 2D icons and the 3D floor
static QStringList s_pcClientRoots;
static bool s_pcClientRootsResolved = false;
static QColor s_wellColor;
static int s_wellSquareSize = -1;
static bool s_postRoutineRegistered = false;
static bool s_shuttingDown = false;

static void clearIconCache()
{
    s_iconCache.clear();
    s_squareIconCache.clear();
    s_boardCache.clear();
    s_wellColor = QColor();
    s_wellSquareSize = -1;
    if (!s_shuttingDown && !QCoreApplication::closingDown() &&
        QCoreApplication::instance() != nullptr) {
        for (const char piece : QByteArray("PNBRQKpnbrqk")) {
            (void)pieceIcon(piece);
        }
    }
}

static void clearCachesPostRoutine()
{
    s_shuttingDown = true;
    clearIconCache();
}

static void ensurePostRoutine()
{
    if (!s_postRoutineRegistered && QCoreApplication::instance() != nullptr) {
        s_postRoutineRegistered = true;
        qAddPostRoutine(clearCachesPostRoutine);
    }
}

// --- Piece set discovery ---

static bool pieceSetHasAllPieces(const QDir &dir)
{
    static const char *required[] = {
        "wP.svg", "wN.svg", "wB.svg", "wR.svg", "wQ.svg", "wK.svg",
        "bP.svg", "bN.svg", "bB.svg", "bR.svg", "bQ.svg", "bK.svg",
    };
    for (const char *name : required) {
        if (!QFileInfo::exists(dir.filePath(QString::fromLatin1(name)))) {
            return false;
        }
    }
    return true;
}

QStringList pieceSets()
{
    QStringList sets;
    const QDir d(assetPath(QStringLiteral("assets/pc-client/piece_sets")));
    if (!d.exists()) return sets;
    const auto entries = d.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
    for (const QString &e : entries) {
        if (pieceSetHasAllPieces(QDir(d.filePath(e)))) {
            sets.append(e);
        }
    }
    return sets;
}

void setPieceSet(const QString &name)
{
    // A stored name may belong to a set this version does not ship.
    g_pieceSet = pieceSets().contains(name) ? name : kDefaultPieceSet;
    clearIconCache();
}
QString pieceSet() { return g_pieceSet; }

// --- Board texture discovery ---

QStringList boardTextures()
{
    QStringList boards;
    const QDir d(assetPath(QStringLiteral("assets/pc-client/boards")));
    if (!d.exists()) return boards;
    const auto entries = d.entryList({"*.png", "*.jpg", "*.jpeg"}, QDir::Files, QDir::Name);
    for (const QString &e : entries) boards.append(e);
    return boards;
}

void setBoardTexture(const QString &name)
{
    g_boardTexture = name;
    s_squareIconCache.clear();
    s_boardCache.clear();
    s_wellColor = QColor();
    s_wellSquareSize = -1;
}
QString boardTexture() { return g_boardTexture; }

static const char *cornerRadiusProperty(SquareCorner corner)
{
    switch (corner) {
    case CornerTopLeft:     return "border-top-left-radius";
    case CornerTopRight:    return "border-top-right-radius";
    case CornerBottomLeft:  return "border-bottom-left-radius";
    case CornerBottomRight: return "border-bottom-right-radius";
    case CornerNone:        break;
    }
    return nullptr;
}

QString boardSquareStyle(int row, int col, int squareSize,
                         const QString &background, const QString &foreground,
                         const QString &border, SquareCorner corner)
{
    const bool light = ((row + col) % 2) == 0;
    const QString defaultBg = light ? QStringLiteral(SHZ_SQ_LIGHT)
                                    : QStringLiteral(SHZ_SQ_DARK);
    const bool textured = background == defaultBg &&
                          !boardTextureImage(squareSize).isNull();
    const QString bg = textured ? QStringLiteral("transparent") : background;
    QString roundedVertex;
    if (const char *property = cornerRadiusProperty(corner)) {
        roundedVertex = QString(" %1:%2px;").arg(QLatin1String(property))
                                            .arg(SHZ_R_SQ);
    }
    return QString("QPushButton { background:%1; color:%2; border:%3;"
                   " border-radius:0;%4 font-weight:700; font-size:24px;"
                   " padding:0; margin:0; min-height:0; }")
        .arg(bg, foreground, border, roundedVertex);
}

// --- Asset path resolution ---

static QString pieceAssetName(char piece)
{
    const bool white = piece >= 'A' && piece <= 'Z';
    const char lower = white ? static_cast<char>(piece + 32) : piece;
    char type = '\0';
    switch (lower) {
    case 'p': type = 'P'; break;
    case 'r': type = 'R'; break;
    case 'n': type = 'N'; break;
    case 'b': type = 'B'; break;
    case 'q': type = 'Q'; break;
    case 'k': type = 'K'; break;
    default:  return QString();
    }
    return QString("%1%2").arg(white ? QLatin1Char('w') : QLatin1Char('b'))
                          .arg(QLatin1Char(type));
}

static const QStringList &pcClientRoots()
{
    if (s_pcClientRootsResolved) {
        return s_pcClientRoots;
    }
    s_pcClientRootsResolved = true;
    const QString relative = QStringLiteral("assets/pc-client");
    const QString appDir = QCoreApplication::applicationDirPath();
    const QStringList bases = {
        QDir::cleanPath(appDir + QLatin1Char('/') + relative),
        QDir::cleanPath(appDir + QStringLiteral("/../Resources/") + relative),
        QDir::cleanPath(appDir + QStringLiteral("/../../") + relative),
        QDir::cleanPath(QDir::currentPath() + QLatin1Char('/') + relative),
    };
    for (const QString &p : bases) {
        if (QFileInfo::exists(p)) {
            s_pcClientRoots.append(p);
        }
    }
    return s_pcClientRoots;
}

QString assetPath(const QString &relativePath)
{
    const QString prefix = QStringLiteral("assets/pc-client/");
    if (!relativePath.startsWith(prefix)) {
        return QString();
    }
    const QString rest = relativePath.mid(prefix.size());
    for (const QString &root : pcClientRoots()) {
        const QString path = QDir(root).filePath(rest);
        if (QFileInfo::exists(path)) {
            return QDir::cleanPath(path);
        }
    }
    return QString();
}

static QString pieceSvgPath(char piece)
{
    return assetPath("assets/pc-client/piece_sets/" + g_pieceSet + "/" +
                     pieceAssetName(piece) + ".svg");
}

// --- Icon rendering ---

QIcon pieceIcon(char piece)
{
    if (piece == '.') return QIcon();

    ensurePostRoutine();
    const auto cached = s_iconCache.constFind(piece);
    if (cached != s_iconCache.constEnd())
        return cached.value();

    QIcon icon;
    const QString svgPath = pieceSvgPath(piece);
    if (!svgPath.isEmpty()) {
        QSvgRenderer renderer(svgPath);
        if (renderer.isValid()) {
            // 52 px for the normal board, 160 px for the full-screen one.
            for (int side : {52, 160}) {
                QPixmap pixmap(side, side);
                pixmap.fill(Qt::transparent);
                QPainter p(&pixmap);
                p.setRenderHint(QPainter::Antialiasing, true);
                p.setRenderHint(QPainter::SmoothPixmapTransform, true);
                renderer.render(&p, QRectF(0, 0, side, side));
                p.end();
                icon.addPixmap(pixmap);
            }
        }
    }
    s_iconCache.insert(piece, icon);
    return icon;
}

// --- Board texture ---

QImage boardTextureImage(int squareSize, qreal dpr)
{
    if (g_boardTexture.isEmpty() || squareSize <= 0) return QImage();
    ensurePostRoutine();
    const qreal safeDpr = dpr > 0.0 ? dpr : 1.0;
    const int dprMilli = qRound(safeDpr * 1000.0);
    const qint64 cacheKey =
        (static_cast<qint64>(squareSize) << 32) | static_cast<uint32_t>(dprMilli);
    if (s_boardCache.contains(cacheKey)) return s_boardCache.value(cacheKey);
    if (s_boardCache.size() > 6) s_boardCache.clear();  // a resized 3D floor leaves old sizes
    s_boardCache.insert(cacheKey, QImage());
    const QString path = assetPath("assets/pc-client/boards/" + g_boardTexture);
    if (path.isEmpty()) return QImage();
    QImage img(path);
    if (img.isNull()) return QImage();
    if (img.depth() == 1) {
        img = img.convertToFormat(QImage::Format_ARGB32_Premultiplied);
    }
    const int physSquare = qMax(1, qRound(squareSize * safeDpr));
    const int totalPx = physSquare * 8;
    QImage scaled = img.scaled(totalPx, totalPx, Qt::IgnoreAspectRatio,
                               Qt::SmoothTransformation);
    scaled.setDevicePixelRatio(safeDpr);
    s_boardCache.insert(cacheKey, scaled);
    return scaled;
}

QColor boardWellColor(int squareSize)
{
    if (s_wellSquareSize == squareSize && s_wellColor.isValid()) {
        return s_wellColor;
    }
    const QImage board = boardTextureImage(squareSize);
    if (board.isNull() || squareSize <= 0) {
        s_wellColor = QColor(SHZ_BOARD_WELL);
    } else {
        // Average of one central dark square (edges and vignettes lie), darkened
        // so the frame still reads as a well and the coordinates keep contrast.
        const QImage sample = board.copy(4 * squareSize, 3 * squareSize,
                                         squareSize, squareSize)
                                   .scaled(1, 1, Qt::IgnoreAspectRatio,
                                           Qt::SmoothTransformation);
        s_wellColor = sample.pixelColor(0, 0).darker(190);
    }
    s_wellSquareSize = squareSize;
    return s_wellColor;
}

// Textured squares carry the board image inside the icon, where a style sheet
// radius cannot reach it, so the blunt vertex is painted into the pixmap.
static QPixmap bluntSquareVertex(const QPixmap &square, SquareCorner corner)
{
    if (corner == CornerNone) {
        return square;
    }
    const qreal dpr = square.devicePixelRatio() > 0.0 ? square.devicePixelRatio() : 1.0;
    const qreal logicalSize = square.width() / dpr;
    const qreal r = SHZ_R_SQ;
    QPainterPath path;
    path.addRoundedRect(QRectF(0, 0, logicalSize, logicalSize), r, r);
    QPainterPath squaredOff;
    if (corner != CornerTopLeft)     squaredOff.addRect(0, 0, r, r);
    if (corner != CornerTopRight)    squaredOff.addRect(logicalSize - r, 0, r, r);
    if (corner != CornerBottomLeft)  squaredOff.addRect(0, logicalSize - r, r, r);
    if (corner != CornerBottomRight) squaredOff.addRect(logicalSize - r, logicalSize - r, r, r);
    path = path.united(squaredOff);

    QPixmap out(square.size());
    out.setDevicePixelRatio(dpr);
    out.fill(Qt::transparent);
    QPainter painter(&out);
    painter.setRenderHint(QPainter::Antialiasing, true);
    painter.setPen(Qt::NoPen);
    painter.setBrush(QBrush(square));
    painter.drawPath(path);
    return out;
}

QIcon boardSquareIcon(char piece, int row, int col, int squareSize,
                      int pieceIconSize, bool pieceVisible, bool legalHint,
                      bool targetHighlight, SquareCorner corner, qreal dpr)
{
    ensurePostRoutine();
    const qreal safeDpr = dpr > 0.0 ? dpr : 1.0;
    const int dprMilli = qRound(safeDpr * 1000.0);
    SquareIconKey cacheKey;
    cacheKey.squareSize = static_cast<quint16>(qBound(0, squareSize, 0xffff));
    cacheKey.pieceIconSize = static_cast<quint16>(qBound(0, pieceIconSize, 0xffff));
    cacheKey.dprMilli = dprMilli;
    cacheKey.row = static_cast<qint8>(row);
    cacheKey.col = static_cast<qint8>(col);
    cacheKey.piece = piece;
    cacheKey.flags = static_cast<quint8>(
        (pieceVisible ? 1u : 0u) |
        (legalHint ? 2u : 0u) |
        (targetHighlight ? 4u : 0u) |
        (static_cast<unsigned>(corner) << 3));
    const auto cached = s_squareIconCache.constFind(cacheKey);
    if (cached != s_squareIconCache.constEnd()) {
        return cached.value();
    }

    const QImage board = boardTextureImage(squareSize, safeDpr);
    const int physSquare = board.width() / 8;
    if (board.isNull() || physSquare <= 0) {
        return pieceVisible ? pieceIcon(piece) : QIcon();
    }

    QPixmap pixmap = QPixmap::fromImage(
        board.copy(col * physSquare, row * physSquare, physSquare, physSquare));
    pixmap.setDevicePixelRatio(safeDpr);
    if ((pieceVisible && piece != '.') || legalHint || targetHighlight) {
        QPainter painter(&pixmap);
        painter.setRenderHint(QPainter::Antialiasing, true);
        const qreal logicalSquare = static_cast<qreal>(physSquare) / safeDpr;
        if (targetHighlight) {
            painter.setPen(QPen(QColor(47, 95, 159), 3));
            painter.setBrush(QColor(159, 184, 217, 96));
            painter.drawRect(QRectF(1, 1, logicalSquare - 2, logicalSquare - 2));
        }
        if (pieceVisible && piece != '.') {
            const QPixmap piecePixmap =
                pieceIcon(piece).pixmap(QSize(pieceIconSize, pieceIconSize), safeDpr);
            if (!piecePixmap.isNull()) {
                const qreal offset = (logicalSquare - pieceIconSize) / 2.0;
                painter.drawPixmap(QRectF(offset, offset, pieceIconSize, pieceIconSize),
                                   piecePixmap, QRectF(piecePixmap.rect()));
            }
        } else if (legalHint) {
            const int r = squareSize / 10 < 4 ? 4 : squareSize / 10;
            painter.setPen(Qt::NoPen);
            painter.setBrush(QColor(0, 0, 0, 96));
            painter.drawEllipse(QPointF(logicalSquare / 2.0, logicalSquare / 2.0), r, r);
        }
    }
    pixmap = bluntSquareVertex(pixmap, corner);
    QIcon icon(pixmap);
    if (s_squareIconCache.size() > 512) {
        s_squareIconCache.clear();
    }
    s_squareIconCache.insert(cacheKey, icon);
    return icon;
}

// --- App icon ---

QIcon makeShatranjIcon()
{
    QIcon icon;
    const QImage master(assetPath(QStringLiteral("assets/pc-client/about/app-icon.png")));
    if (!master.isNull()) {
        for (int size : {16, 32, 48, 256}) {
            icon.addPixmap(QPixmap::fromImage(
                master.scaled(size, size, Qt::IgnoreAspectRatio,
                              Qt::SmoothTransformation)));
        }
    }
    return icon;
}

} // namespace PieceRenderer
