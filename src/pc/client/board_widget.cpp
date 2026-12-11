#include "board_widget.h"

#include <QGridLayout>
#include <QApplication>
#include <QEvent>
#include <QIcon>
#include <QKeyEvent>
#include <QLabel>
#include <QLineF>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPolygonF>
#include <QPushButton>
#include <QStyle>
#include <QTimer>
#include <QToolButton>
#include <QTransform>
#include <QtMath>
#include <QVBoxLayout>
#include <QWheelEvent>

#include <cmath>
#include <cstring>
#include <utility>

#include "board3d.h"
#include "piece_renderer.h"
#include "ui_theme.h"

namespace {

constexpr int kBoardSquareSize = 52;
constexpr int kBoardCoordSize = 24;
constexpr int kPieceIconSize = 50;
constexpr int kSpectrumFrameMs = 20;
constexpr int kPieceRevealStepMs = 5 * kSpectrumFrameMs;
constexpr int kPieceRevealMiddlePauseMs = 3 * kSpectrumFrameMs;
constexpr int kPieceMorphStepMs = kSpectrumFrameMs;
constexpr int kPieceMorphMiddlePauseMs = kSpectrumFrameMs;
constexpr int kPieceFlashStepMs = 90;


constexpr struct {
    char piece;
    int key;
    const char *name;
} kPromotionOptions[] = {
    {'q', Qt::Key_Q, "Queen"},
    {'r', Qt::Key_R, "Rook"},
    {'b', Qt::Key_B, "Bishop"},
    {'n', Qt::Key_N, "Knight"},
};
constexpr int kPromotionCount = sizeof(kPromotionOptions) / sizeof(kPromotionOptions[0]);

QString boardFrameStyle(bool bot)
{
    return QStringLiteral(
        "QWidget#boardFrame { background:%1;"
        " border:%2; border-radius:" SHZ_R_LG "; }")
        .arg(PieceRenderer::boardWellColor(kBoardSquareSize).name(),
             bot ? QStringLiteral("3px solid " SHZ_BOT)
                 : QStringLiteral("1px solid " SHZ_BOARD_EDGE));
}

PieceRenderer::SquareCorner displayCorner(int row, int col)
{
    if (row == 0 && col == 0) return PieceRenderer::CornerTopLeft;
    if (row == 0 && col == 7) return PieceRenderer::CornerTopRight;
    if (row == 7 && col == 0) return PieceRenderer::CornerBottomLeft;
    if (row == 7 && col == 7) return PieceRenderer::CornerBottomRight;
    return PieceRenderer::CornerNone;
}

QString squareName(int row, int col)
{
    return QString(QChar('a' + col)) + QChar('8' - row);
}

QLabel *coordLabel(QWidget *parent, const QSize &size)
{
    auto *label = new QLabel(parent);
    label->setAlignment(Qt::AlignCenter);
    label->setFixedSize(size);
    label->setStyleSheet(
        "QLabel { color:" SHZ_TEXT "; background:transparent;"
        " font-weight:700; font-size:11px; letter-spacing:1px;"
        " padding:0; margin:0; }");
    return label;
}

// Colours of one square, shared by the 2D buttons and the 3D floor.
struct SquareLook {
    const char *background;
    const char *border;
    int borderPx;
    bool dot;           // legal-move dot on an empty square
    int dotAlphaPct;
};

SquareLook squareLook(int row, int col, bool selected, bool target,
                      bool legalHint, bool feedback, bool hasPiece, bool bot)
{
    const bool light = ((row + col) % 2) == 0;
    const bool dot = legalHint && !hasPiece;
    if (feedback) {
        return {bot ? SHZ_BOT_HIT : SHZ_SQ_HIT, bot ? SHZ_BOT_HIT_EDGE : SHZ_SQ_HIT_EDGE, 4, false, 0};
    }
    if (selected) return {SHZ_SQ_SEL, SHZ_SQ_SEL_EDGE, 3, false, 0};
    if (target) return {SHZ_SQ_TGT, SHZ_SQ_TGT_EDGE, 3, dot, 28};
    if (legalHint && hasPiece) {
        return {light ? SHZ_SQ_HINT_L : SHZ_SQ_HINT_D, SHZ_SQ_HINT_EDGE, 2, false, 0};
    }
    return {light ? SHZ_SQ_LIGHT : SHZ_SQ_DARK, SHZ_SQ_EDGE, 1, dot, 25};
}

QString squareStyle(int row, int col, bool selected, bool target,
                    bool legalHint, bool feedback, bool hasPiece,
                    bool texturedBoard, PieceRenderer::SquareCorner corner,
                    bool bot, int squareSize)
{
    const bool light = ((row + col) % 2) == 0;
    const SquareLook look = squareLook(row, col, selected, target, legalHint,
                                       feedback, hasPiece, bot);
    QString background = QString::fromLatin1(look.background);
    if (look.dot && !(target && texturedBoard)) {
        const QString dotColor = QStringLiteral("rgba(0, 0, 0, 0.%1)").arg(look.dotAlphaPct);
        background = QString("qradialgradient(cx:0.5, cy:0.5, radius:0.12, fx:0.5, fy:0.5, stop:0 %1, stop:0.85 %1, stop:0.9 %2, stop:1.0 %2)").arg(dotColor, background);
    }
    const QString border = QStringLiteral("%1px solid %2").arg(look.borderPx)
                                                          .arg(QLatin1String(look.border));

    const QString foreground = light || selected || target || feedback
        ? QStringLiteral("#1e1e1e") : QStringLiteral("#ffffff");
    return PieceRenderer::boardSquareStyle(row, col, squareSize,
                                           background, foreground, border, corner);
}

} // namespace

BoardWidget::BoardWidget(QWidget *parent)
    : QWidget(parent)
{
    std::memset(board_, '.', sizeof(board_));
    setObjectName(QStringLiteral("boardFrame"));
    // Style sheets paint the frame (edge, well, engine violet) only on plain
    // QWidgets; a subclass has to ask for it.
    setAttribute(Qt::WA_StyledBackground, true);
    setFixedSize(kBoardCoordSize * 2 + kBoardSquareSize * 8 + 2,
                 kBoardCoordSize * 2 + kBoardSquareSize * 8 + 2);
    setStyleSheet(boardFrameStyle(false));

    auto *layout = new QGridLayout(this);
    layout->setContentsMargins(1, 1, 1, 1);
    layout->setSpacing(0);
    for (int col = 0; col < 8; ++col) {
        fileLabelsTop_[col] = coordLabel(this, QSize(kBoardSquareSize, kBoardCoordSize));
        fileLabelsBottom_[col] = coordLabel(this, QSize(kBoardSquareSize, kBoardCoordSize));
        layout->addWidget(fileLabelsTop_[col], 0, col + 1, Qt::AlignCenter);
        layout->addWidget(fileLabelsBottom_[col], 9, col + 1, Qt::AlignCenter);
    }
    for (int row = 0; row < 8; ++row) {
        rankLabelsLeft_[row] = coordLabel(this, QSize(kBoardCoordSize, kBoardSquareSize));
        rankLabelsRight_[row] = coordLabel(this, QSize(kBoardCoordSize, kBoardSquareSize));
        layout->addWidget(rankLabelsLeft_[row], row + 1, 0, Qt::AlignCenter);
        layout->addWidget(rankLabelsRight_[row], row + 1, 9, Qt::AlignCenter);
    }
    for (int row = 0; row < 8; ++row) {
        for (int col = 0; col < 8; ++col) {
            auto *button = new QPushButton(this);
            button->setFixedSize(kBoardSquareSize, kBoardSquareSize);
            button->setIconSize(QSize(kBoardSquareSize, kBoardSquareSize));
            button->setFocusPolicy(Qt::StrongFocus);
            connect(button, &QPushButton::clicked, this, [this, row, col]() {
                activateSquare(boardRowForDisplay(row), boardColForDisplay(col));
            });
            squares_[row][col] = button;
            layout->addWidget(button, row + 1, col + 1);
        }
    }

    flipButton_ = new QPushButton(QString(QChar(0x21bb)), this);
    flipButton_->setAccessibleName(QStringLiteral("Flip board"));
    flipButton_->setToolTip(QStringLiteral("Flip board"));
    flipButton_->setFixedSize(kBoardCoordSize - 4, kBoardCoordSize - 4);
    flipButton_->setFocusPolicy(Qt::StrongFocus);
    flipButton_->setGeometry(2, height() - kBoardCoordSize + 2,
                             kBoardCoordSize - 4, kBoardCoordSize - 4);
    flipButton_->setStyleSheet(
        "QPushButton { background:" SHZ_QUIET "; color:" SHZ_ACCENT ";"
        " border:1px solid " SHZ_BORDER "; border-radius:" SHZ_R ";"
        " font-weight:700; font-size:11px; padding:0; min-height:0; }"
        "QPushButton:hover { background:" SHZ_SURFACE_ALT ";"
        " border-color:" SHZ_ACCENT "; color:" SHZ_TEXT "; }");
    connect(flipButton_, &QPushButton::clicked, this, &BoardWidget::flipRequested);
    flipButton_->raise();
    const auto cornerButton = [this](QChar glyph, const QString &name, const QString &tip) {
        auto *button = new QPushButton(QString(glyph), this);
        button->setAccessibleName(name);
        button->setToolTip(tip);
        button->setFixedSize(flipButton_->size());
        button->setFocusPolicy(Qt::StrongFocus);
        button->setStyleSheet(flipButton_->styleSheet());
        button->hide();
        return button;
    };
    homeButton_ = cornerButton(QChar(0x2302), QStringLiteral("Reset view"),
                               QStringLiteral("Reset view"));
    connect(homeButton_, &QPushButton::clicked, this, [this]() { setCamera(Board3d::Camera()); });
    // The camera moves only while this is on, so a slip of the mouse while
    // playing never turns the board.
    cameraButton_ = cornerButton(QChar(0x2725), QStringLiteral("Move camera"),
                                 QStringLiteral("Move camera: drag to turn, wheel to zoom"));
    cameraButton_->setCheckable(true);
    cameraButton_->setStyleSheet(flipButton_->styleSheet() +
                                 QStringLiteral("QPushButton:checked { background:" SHZ_ACCENT ";"
                                                " color:" SHZ_INK "; border-color:" SHZ_ACCENT "; }"));
    connect(cameraButton_, &QPushButton::toggled, this, [this](bool on) {
        if (on) {
            setCursor(Qt::OpenHandCursor);
        } else {
            unsetCursor();
        }
    });
    fullScreenButton_ = cornerButton(QChar(0x26f6), QStringLiteral("Full screen"),
                                     QStringLiteral("Full screen (F11)"));
    fullScreenButton_->show();
    connect(fullScreenButton_, &QPushButton::clicked, this, &BoardWidget::fullScreenRequested);
    viewButton_ = cornerButton(QChar(), QStringLiteral("3D board"), QStringLiteral("3D board"));
    viewButton_->setText(QStringLiteral("3D"));
    viewButton_->setFixedWidth(kBoardCoordSize - 2);
    viewButton_->show();
    connect(viewButton_, &QPushButton::clicked, this, &BoardWidget::view3dToggleRequested);

    revealTimer_ = new QTimer(this);
    revealTimer_->setSingleShot(true);
    connect(revealTimer_, &QTimer::timeout, this, &BoardWidget::advancePieceReveal);
    flashTimer_ = new QTimer(this);
    flashTimer_->setSingleShot(true);
    connect(flashTimer_, &QTimer::timeout, this, &BoardWidget::advancePieceFlash);
    feedbackTimer_ = new QTimer(this);
    feedbackTimer_->setSingleShot(true);
    connect(feedbackTimer_, &QTimer::timeout, this, &BoardWidget::advanceDestinationFeedback);
    refresh();
}

BoardWidget::~BoardWidget()
{
    qApp->removeEventFilter(this);
    revealTimer_->stop();
    flashTimer_->stop();
    feedbackTimer_->stop();
    flashDone_ = {};
}

void BoardWidget::showGameStats(const GameStatsView &view)
{
    const bool wasVisible = gameStatsVisible();
    pressed_ = false;
    if (dragging_) {
        dragging_ = false;
        if (cameraButton_->isChecked()) {
            setCursor(Qt::OpenHandCursor);
        } else {
            unsetCursor();
        }
    }
    if (!statsPanel_) buildGameStatsPanel();
    statsResult_->setText(view.result);
    statsPartial_->setVisible(view.partial);
    for (int side = 0; side < 2; ++side) {
        statsNames_[side]->setText((side == 0 ? QStringLiteral("\u25cb ")
                                             : QStringLiteral("\u25cf ")) + view.names[side]);
        const auto &values = view.metrics[side];
        for (int row = 0; row < 6; ++row) {
            statsMetrics_[side][row]->setText(values.value(row));
            statsMetrics_[side][row]->setVisible(row < values.size());
        }
        statsShare_[side]->setText(view.share[side]);
        statsShare_[side]->setVisible(!values.isEmpty() && !view.share[side].isEmpty());
        statsMaterial_[side]->setText(view.material[side].isEmpty() ? QStringLiteral("0")
                                                                 : view.material[side]);
        auto &icons = statsCaptures_[side];
        const auto &pieces = view.captured[side];
        while (icons.size() < pieces.size()) {
            auto *icon = new QLabel(statsPanel_);
            icon->setAlignment(Qt::AlignCenter);
            statsCapturesLayout_[side]->addWidget(icon, icons.size() / 5, icons.size() % 5);
            icons.append(icon);
        }
        for (int i = 0; i < icons.size(); ++i) {
            const bool captured = i < pieces.size();
            if (captured) {
                // Refresh even unchanged captures: the piece set may have changed.
                icons[i]->setPixmap(PieceRenderer::pieceIcon(pieces[i].toLatin1()).pixmap(24, 24));
                icons[i]->setAccessibleName(QStringLiteral("Captured %1").arg(pieces[i]));
            }
            icons[i]->setVisible(captured);
        }
    }
    statsPanel_->show();
    statsPanel_->raise();
    if (!wasVisible) emit gameStatsVisibilityChanged(true);
}

void BoardWidget::buildGameStatsPanel()
{
    statsPanel_ = new QWidget(this);
    statsPanel_->setObjectName(QStringLiteral("gameStatsPanel"));
    statsPanel_->setAttribute(Qt::WA_NoMousePropagation, true);
    statsPanel_->setFixedSize(square_ * 8, square_ * 8);
    placeOverlays();
    statsPanel_->setStyleSheet(
        "QWidget#gameStatsPanel { background:" SHZ_CARD "; }"
        "QWidget#gameStatsPanel QLabel { background:transparent; color:" SHZ_TEXT
        "; font-size:12px; padding:0; }"
        "QWidget#gameStatsPanel QLabel[statsCaption=\"true\"] { color:" SHZ_ACCENT
        "; font-weight:700; }"
        "QWidget#gameStatsPanel QLabel#gameStatsResult { background:" SHZ_ACCENT
        "; color:" SHZ_INK "; font-weight:700; padding:4px; }"
        "QWidget#gameStatsPanel QLabel#gameStatsTitle { font-size:18px; }"
        "QWidget#gameStatsPanel QPushButton { font-size:12px; padding:4px; min-height:0; }");
    auto *layout = new QVBoxLayout(statsPanel_);
    layout->setContentsMargins(16, 10, 16, 10);
    layout->setSpacing(5);
    const auto label = [this](const QString &text, bool caption = false) {
        auto *item = new QLabel(text, statsPanel_);
        item->setTextFormat(Qt::PlainText);
        item->setAlignment(Qt::AlignCenter);
        item->setProperty("statsCaption", caption);
        return item;
    };
    auto *title = label(QStringLiteral("GAME STATS"), true);
    title->setObjectName(QStringLiteral("gameStatsTitle"));
    layout->addWidget(title);
    statsResult_ = label(QString());
    statsResult_->setObjectName(QStringLiteral("gameStatsResult"));
    statsResult_->setWordWrap(true);
    layout->addWidget(statsResult_);
    statsPartial_ = label(QStringLiteral("PARTIAL - since load"), true);
    layout->addWidget(statsPartial_);
    auto *table = new QGridLayout;
    table->setHorizontalSpacing(12);
    table->setVerticalSpacing(3);
    for (int side = 0; side < 2; ++side) {
        statsNames_[side] = label(QString());
        table->addWidget(statsNames_[side], 0, side + 1);
    }
    // Same rows as the Spectrum page; the share follows TIME.
    const QStringList captions = {QStringLiteral("TIME"), QStringLiteral("AVG"),
                                  QStringLiteral("MAX"), QStringLiteral("AT"),
                                  QStringLiteral("MIN"), QStringLiteral("AT")};
    const QStringList ids = {QStringLiteral("TIME"), QStringLiteral("AVG"),
                             QStringLiteral("LONGEST"), QStringLiteral("AT"),
                             QStringLiteral("FASTEST"), QStringLiteral("FASTAT")};
    for (int row = 0; row <= captions.size(); ++row) {
        auto *caption = label(row < captions.size() ? captions[row]
                                                    : QStringLiteral("CAPTURED"), true);
        caption->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
        table->addWidget(caption, row + 1, 0);
    }
    for (int side = 0; side < 2; ++side) {
        for (int row = 0; row < ids.size(); ++row) {
            auto *value = label(QString());
            statsMetrics_[side][row] = value;
            value->setObjectName(QStringLiteral("gameStats%1%2").arg(ids[row]).arg(side));
            if (row == 0) {
                auto *cell = new QHBoxLayout;
                cell->setSpacing(8);
                auto *share = label(QString());
                statsShare_[side] = share;
                share->setObjectName(QStringLiteral("gameStatsShare%1").arg(side));
                cell->addWidget(value);
                cell->addWidget(share);
                table->addLayout(cell, row + 1, side + 1);
            } else {
                table->addWidget(value, row + 1, side + 1);
            }
        }
        auto *material = label(QString(), true);
        statsMaterial_[side] = material;
        material->setObjectName(QStringLiteral("gameStatsMaterial%1").arg(side));
        table->addWidget(material, captions.size() + 1, side + 1);
        // The pieces sit in the side's own column, under its header.
        auto *captures = new QGridLayout;
        statsCapturesLayout_[side] = captures;
        for (int col = 0; col < 5; ++col) captures->setColumnStretch(col, 1);
        captures->setHorizontalSpacing(4);
        captures->setVerticalSpacing(2);
        table->addLayout(captures, captions.size() + 2, side + 1);
    }
    layout->addLayout(table);
    layout->addStretch();
}

void BoardWidget::hideGameStats()
{
    if (gameStatsVisible()) {
        statsPanel_->hide();
        emit gameStatsVisibilityChanged(false);
    }
}

bool BoardWidget::gameStatsVisible() const
{
    return statsPanel_ != nullptr && !statsPanel_->isHidden();
}

void BoardWidget::setPosition(const char board[8][8])
{
    if (isPromoting()) clearSelection();
    std::memcpy(board_, board, sizeof(board_));
}

void BoardWidget::setShowHints(bool showHints)
{
    showHints_ = showHints;
}

BoardWidget::SelectionState BoardWidget::selection() const
{
    return selection_;
}

void BoardWidget::setSelection(int row, int col, const QStringList &legalTargets)
{
    const SelectionState previous = selection_;
    selection_ = {row, col, -1, -1, legalTargets};
    refreshSelectionFootprint(previous);
}

void BoardWidget::setTarget(int row, int col)
{
    const SelectionState previous = selection_;
    selection_.targetRow = row;
    selection_.targetCol = col;
    refreshSelectionFootprint(previous);
}

void BoardWidget::clearSelection()
{
    const SelectionState previous = selection_;
    if (isPromoting()) {
        promotionChoice_ = -1;
        qApp->removeEventFilter(this);
        promotionPicker_->hide();
    }
    selection_ = {};
    refreshSelectionFootprint(previous);
}

bool BoardWidget::isPromoting() const
{
    return promotionChoice_ >= 0;
}

void BoardWidget::buildPromotionPicker()
{
    promotionPicker_ = new QWidget(this);
    promotionPicker_->setObjectName(QStringLiteral("promotionPicker"));
    promotionPicker_->setAccessibleName(QStringLiteral("Promote pawn"));
    promotionPicker_->setAttribute(Qt::WA_StyledBackground);
    promotionPicker_->setStyleSheet(
        "QWidget#promotionPicker { background:" SHZ_WELL ";"
        " border:1px solid " SHZ_BORDER "; border-radius:" SHZ_R_LG "; }"
        "QToolButton { background:" SHZ_SURFACE_ALT "; color:" SHZ_TEXT ";"
        " border:1px solid " SHZ_BORDER "; border-radius:" SHZ_R ";"
        " font-size:11px; font-weight:700; padding:0; }"
        "QToolButton:hover { background:" SHZ_HOVER "; }"
        "QToolButton:checked, QToolButton:focus {"
        " border-color:" SHZ_ACCENT "; background:" SHZ_ACCENT_FILL "; }");

    auto *layout = new QHBoxLayout(promotionPicker_);
    layout->setContentsMargins(5, 5, 5, 5);
    layout->setSpacing(4);
    for (int choice = 0; choice < kPromotionCount; ++choice) {
        const auto &option = kPromotionOptions[choice];
        auto *button = new QToolButton(promotionPicker_);
        button->setText(QString(QChar(option.key)));
        button->setAccessibleName(QString::fromLatin1(option.name));
        button->setToolTip(QStringLiteral("%1 (%2)").arg(button->accessibleName(), button->text()));
        button->setToolButtonStyle(Qt::ToolButtonTextUnderIcon);
        button->setIconSize(QSize(34, 34));
        button->setFixedSize(44, 52);
        button->setFocusPolicy(Qt::StrongFocus);
        button->setCheckable(true);
        button->setAutoExclusive(true);
        promotionButtons_[choice] = button;
        layout->addWidget(button);
        connect(button, &QToolButton::clicked, this, [this, choice]() { submitPromotion(choice); });
    }
    promotionCancel_ = new QToolButton(promotionPicker_);
    promotionCancel_->setText(QStringLiteral("\u00d7"));
    promotionCancel_->setAccessibleName(QStringLiteral("Cancel promotion"));
    promotionCancel_->setToolTip(QStringLiteral("Cancel (Esc)"));
    promotionCancel_->setFixedSize(22, 24);
    promotionCancel_->setFocusPolicy(Qt::StrongFocus);
    layout->addWidget(promotionCancel_);
    connect(promotionCancel_, &QToolButton::clicked, this, &BoardWidget::cancelPromotion);
    promotionPicker_->setFixedSize(layout->sizeHint());
}

void BoardWidget::positionPromotionPicker()
{
    const int row = displayRowForBoard(selection_.targetRow);
    const int col = displayColForBoard(selection_.targetCol);
    const QRect target = squareGeometry(selection_.targetRow, selection_.targetCol);
    constexpr int gap = 5;
    const int x = col < 4 ? target.right() + 1 + gap
                          : target.left() - gap - promotionPicker_->width();
    const int y = row == 0 ? target.bottom() + 1 - promotionPicker_->height()
                           : target.top();
    // An orbited camera can put the square near an edge; keep the picker in.
    promotionPicker_->move(qBound(0, x, width() - promotionPicker_->width()),
                           qBound(0, y, height() - promotionPicker_->height()));
}

void BoardWidget::beginPromotion(int row, int col)
{
    if (selection_.selectedRow < 0 || selection_.selectedRow >= 8 ||
        selection_.selectedCol < 0 || selection_.selectedCol >= 8 ||
        row < 0 || row >= 8 || col < 0 || col >= 8 ||
        !isLegalTarget(row, col)) {
        return;
    }
    if (promotionPicker_ == nullptr) buildPromotionPicker();

    const SelectionState previous = selection_;
    selection_.targetRow = row;
    selection_.targetCol = col;
    promotionChoice_ = 0;
    invalidateDestinationFeedback();
    refreshSelectionFootprint(previous);
    for (int choice = 0; choice < kPromotionCount; ++choice) {
        const char piece = kPromotionOptions[choice].piece;
        promotionButtons_[choice]->setIcon(PieceRenderer::pieceIcon(
            row == 0 ? static_cast<char>(piece - 'a' + 'A') : piece));
    }
    promotionButtons_[0]->setChecked(true);
    positionPromotionPicker();
    promotionPicker_->show();
    promotionPicker_->raise();
    qApp->installEventFilter(this);
    promotionButtons_[0]->setFocus();
}

void BoardWidget::selectPromotion(int choice)
{
    if (choice == promotionChoice_) return;
    promotionChoice_ = choice;
    promotionButtons_[choice]->setChecked(true);
    refreshSquareVisual(selection_.targetRow, selection_.targetCol, SquareUpdate::ShowPiece);
}

void BoardWidget::submitPromotion(int choice)
{
    if (!isPromoting()) return;
    emit promotionSelected(squareName(selection_.selectedRow, selection_.selectedCol) +
                           squareName(selection_.targetRow, selection_.targetCol) +
                           QChar(kPromotionOptions[choice].piece));
}

void BoardWidget::cancelPromotion()
{
    if (!isPromoting()) return;
    clearSelection();
    emit promotionCancelled();
}

bool BoardWidget::eventFilter(QObject *watched, QEvent *event)
{
    auto *widget = qobject_cast<QWidget *>(watched);
    if (!isPromoting() || widget == nullptr || widget->window() != window()) return false;

    if ((event->type() == QEvent::WindowDeactivate && widget == window()) ||
        (event->type() == QEvent::Hide && (widget == this || widget == window())) ||
        (event->type() == QEvent::MouseButtonPress &&
         widget != this && !isAncestorOf(widget))) {
        cancelPromotion();
        return false;
    }
    if (event->type() == QEvent::FocusIn) {
        if (widget != this && !isAncestorOf(widget)) {
            cancelPromotion();
            return false;
        }
        for (int choice = 0; choice < kPromotionCount; ++choice) {
            if (widget == promotionButtons_[choice]) selectPromotion(choice);
        }
        return false;
    }
    if (event->type() != QEvent::ShortcutOverride && event->type() != QEvent::KeyPress) return false;

    const auto *key = static_cast<QKeyEvent *>(event);
    if (key->modifiers() & (Qt::ControlModifier | Qt::AltModifier | Qt::MetaModifier)) return false;

    const int code = key->key();
    const bool cancel = code == Qt::Key_Escape;
    if (!cancel && widget != this && !isAncestorOf(widget)) return false;

    const bool confirm = code == Qt::Key_Return || code == Qt::Key_Enter;
    int choice = -1;
    if (code == Qt::Key_Left || code == Qt::Key_Up) {
        choice = (promotionChoice_ + kPromotionCount - 1) % kPromotionCount;
    } else if (code == Qt::Key_Right || code == Qt::Key_Down) {
        choice = (promotionChoice_ + 1) % kPromotionCount;
    } else {
        for (int i = 0; i < kPromotionCount; ++i) {
            if (kPromotionOptions[i].key == code) choice = i;
        }
    }
    if (!cancel && !confirm && choice < 0) return false;
    if (event->type() == QEvent::ShortcutOverride) {
        event->accept();
    } else if (cancel || (confirm && widget == promotionCancel_)) {
        cancelPromotion();
    } else if (confirm) {
        if (!key->isAutoRepeat()) submitPromotion(promotionChoice_);
    } else {
        selectPromotion(choice);
        promotionButtons_[choice]->setFocus();
    }
    return true;
}

char BoardWidget::displayedPiece(int row, int col) const
{
    if (isPromoting()) {
        if (row == selection_.selectedRow && col == selection_.selectedCol) return '.';
        if (row == selection_.targetRow && col == selection_.targetCol) {
            const char piece = kPromotionOptions[promotionChoice_].piece;
            return board_[selection_.selectedRow][selection_.selectedCol] == 'P'
                ? static_cast<char>(piece - 'a' + 'A') : piece;
        }
    }
    return board_[row][col];
}

void BoardWidget::refresh()
{
    refreshCoordinates();
    for (int row = 0; row < 8; ++row) {
        for (int col = 0; col < 8; ++col) {
            refreshSquareVisual(row, col);
        }
    }
    if (isPromoting()) positionPromotionPicker();
}

void BoardWidget::refreshChangedSquares(const char previous[8][8])
{
    for (int row = 0; row < 8; ++row) {
        for (int col = 0; col < 8; ++col) {
            if (previous[row][col] != board_[row][col]) {
                refreshSquareVisual(row, col);
            }
        }
    }
}

void BoardWidget::refreshSelectionFootprint(const SelectionState &previous)
{
    bool refreshed[8][8] = {};
    const auto refreshOnce = [&](int row, int col) {
        if (row >= 0 && row < 8 && col >= 0 && col < 8 && !refreshed[row][col]) {
            refreshed[row][col] = true;
            refreshSquareVisual(row, col);
        }
    };
    const SelectionState *states[] = {&previous, &selection_};
    for (const SelectionState *state : states) {
        refreshOnce(state->selectedRow, state->selectedCol);
        refreshOnce(state->targetRow, state->targetCol);
        for (const QString &target : state->legalTargets) {
            if (target.size() >= 2) refreshOnce('8' - target[1].unicode(), target[0].unicode() - 'a');
        }
    }
}

bool BoardWidget::whiteAtBottom() const
{
    return whiteAtBottom_;
}

bool BoardWidget::setWhiteAtBottom(bool whiteAtBottom)
{
    if (whiteAtBottom_ == whiteAtBottom) {
        return false;
    }
    whiteAtBottom_ = whiteAtBottom;
    coordinatesDirty_ = true;
    return true;
}

bool BoardWidget::piecesVisible() const
{
    return piecesVisible_;
}

bool BoardWidget::hasPendingPieceFlash() const
{
    return static_cast<bool>(flashDone_);
}

void BoardWidget::setPiecesVisible(bool visible)
{
    piecesVisible_ = visible;
}

QPoint BoardWidget::flipButtonGlobalPosition() const
{
    return flipButton_->mapToGlobal(QPoint(0, 0));
}

void BoardWidget::refreshFrameStyle()
{
    setStyleSheet(boardFrameStyle(botMode_));
    style()->unpolish(this);
    style()->polish(this);
    update();
}

int BoardWidget::boardRowForDisplay(int row) const
{
    return whiteAtBottom_ ? row : 7 - row;
}

int BoardWidget::boardColForDisplay(int col) const
{
    return whiteAtBottom_ ? col : 7 - col;
}

int BoardWidget::displayRowForBoard(int row) const
{
    return whiteAtBottom_ ? row : 7 - row;
}

int BoardWidget::displayColForBoard(int col) const
{
    return whiteAtBottom_ ? col : 7 - col;
}

void BoardWidget::refreshCoordinates()
{
    if (!coordinatesDirty_) return;
    coordinatesDirty_ = false;
    for (int col = 0; col < 8; ++col) {
        const QString file(QChar('A' + boardColForDisplay(col)));
        fileLabelsTop_[col]->setText(file);
        fileLabelsBottom_[col]->setText(file);
    }
    for (int row = 0; row < 8; ++row) {
        const QString rank(QChar('8' - boardRowForDisplay(row)));
        rankLabelsLeft_[row]->setText(rank);
        rankLabelsRight_[row]->setText(rank);
        for (int col = 0; col < 8; ++col) {
            squares_[row][col]->setAccessibleName(QStringLiteral("Board square %1%2")
                .arg(QChar('A' + boardColForDisplay(col))).arg(rank));
        }
    }
}

bool BoardWidget::isLegalTarget(int row, int col) const
{
    return selection_.legalTargets.contains(squareName(row, col));
}

bool BoardWidget::isFeedbackSquare(int row, int col) const
{
    return feedbackOn_ && row == feedbackRow_ && col == feedbackCol_;
}

void BoardWidget::setSquareStyle(int row, int col, const QString &styleText)
{
    if (squareStyleCache_[row][col] == styleText) {
        return;
    }
    squareStyleCache_[row][col] = styleText;
    squares_[row][col]->setStyleSheet(styleText);
}

void BoardWidget::refreshSquareVisual(int row, int col, SquareUpdate update)
{
    if (row < 0 || row >= 8 || col < 0 || col >= 8) {
        return;
    }
    const int displayRow = displayRowForBoard(row);
    const int displayCol = displayColForBoard(col);
    const auto corner = displayCorner(displayRow, displayCol);
    const auto [selected, target, legalHint, feedback, piece] = squareFlags(row, col);
    const bool hasPiece = piece != '.';
    const qreal dpr = devicePixelRatioF();
    const bool texturedBoard = !PieceRenderer::boardTextureImage(square_, dpr).isNull();
    if (update == SquareUpdate::Full) {
        setSquareStyle(displayRow, displayCol,
                       squareStyle(row, col, selected, target, legalHint, feedback,
                                   hasPiece, texturedBoard, corner, botMode_, square_));
    }
    const bool styledBackground = selected || feedback || (target && hasPiece) ||
                                  (legalHint && hasPiece);
    const bool textured = texturedBoard && !styledBackground;
    const bool visible = piecesVisible_ && update != SquareUpdate::HidePiece;
    pieceShown_[row][col] = visible;
    if (view3d_) this->update();
    const int pieceSize = square_ - (kBoardSquareSize - kPieceIconSize);
    const int iconSize = textured ? square_ : pieceSize;
    const QIcon icon = textured ? PieceRenderer::boardSquareIcon(
        piece, row, col, square_, pieceSize,
        visible, legalHint && !hasPiece, target && !hasPiece, corner, dpr)
        : (visible ? PieceRenderer::pieceIcon(piece) : QIcon());
    auto *button = squares_[displayRow][displayCol];
    button->setIconSize(QSize(iconSize, iconSize));
    if (button->icon().cacheKey() != icon.cacheKey()) button->setIcon(icon);
}

void BoardWidget::invalidatePieceReveal()
{
    revealTimer_->stop();
    morphSquares_.clear();
}

void BoardWidget::stopAnimations()
{
    if (isPromoting()) clearSelection();
    invalidatePieceFlash();
    invalidatePieceReveal();
    invalidateDestinationFeedback();
}

void BoardWidget::invalidatePieceFlash()
{
    const bool flashing = flashTimer_->isActive();
    flashTimer_->stop();
    if (flashing) refreshSquareVisual(flashRow_, flashCol_, SquareUpdate::ShowPiece);
    auto done = std::move(flashDone_);
    flashDone_ = {};
    if (done) {
        done(true);
    }
}

void BoardWidget::invalidateDestinationFeedback()
{
    feedbackTimer_->stop();
    const int row = std::exchange(feedbackRow_, -1);
    const int col = std::exchange(feedbackCol_, -1);
    if (std::exchange(feedbackOn_, false)) refreshSquareVisual(row, col);
}

void BoardWidget::revealSquarePair(int rowA, int colA, int rowB, int colB)
{
    refreshSquareVisual(rowA, colA, SquareUpdate::ShowPiece);
    refreshSquareVisual(rowB, colB, SquareUpdate::ShowPiece);
}

void BoardWidget::advancePieceReveal()
{
    if (revealIsMorph_) {
        if (revealStep_ >= morphSquares_.size()) {
            revealTimer_->stop();
            return;
        }
        const QPoint square = morphSquares_.at(revealStep_);
        refreshSquareVisual(square.x(), square.y(), SquareUpdate::ShowPiece);
        ++revealStep_;
        if (revealStep_ >= morphSquares_.size()) {
            revealTimer_->stop();
            return;
        }
        int nextMs = kPieceMorphStepMs;
        if (revealStep_ == morphMid_) {
            nextMs += kPieceMorphMiddlePauseMs;
        }
        revealTimer_->start(nextMs);
        return;
    }
    if (revealStep_ >= 16) {
        revealTimer_->stop();
        return;
    }
    const int index = revealStep_ < 8 ? revealStep_ : revealStep_ - 8;
    if (revealStep_ < 8) {
        revealSquarePair(0, index, 7, 7 - index);
    } else {
        revealSquarePair(1, 7 - index, 6, index);
    }
    ++revealStep_;
    if (revealStep_ >= 16) {
        revealTimer_->stop();
        return;
    }
    int nextMs = revealStepMs_;
    if (revealStep_ == 8) {
        nextMs += revealPauseMs_;
    }
    revealTimer_->start(nextMs);
}

void BoardWidget::animatePiecePairs(int stepMs, int pauseMs, bool hideFirst)
{
    invalidatePieceReveal();
    revealIsMorph_ = false;
    revealStep_ = 0;
    revealStepMs_ = stepMs;
    revealPauseMs_ = pauseMs;
    piecesVisible_ = true;
    if (hideFirst) {
        for (int row = 0; row < 8; ++row) {
            for (int col = 0; col < 8; ++col) {
                refreshSquareVisual(row, col, SquareUpdate::HidePiece);
            }
        }
    }
    advancePieceReveal();
}

void BoardWidget::animatePiecesIn()
{
    animatePiecePairs(kPieceRevealStepMs, kPieceRevealMiddlePauseMs, true);
}

void BoardWidget::animatePiecesMorph()
{
    if (!piecesVisible_) {
        animatePiecesIn();
        return;
    }
    invalidatePieceReveal();
    revealIsMorph_ = true;
    revealStep_ = 0;
    morphSquares_.clear();
    morphSquares_.reserve(32);
    for (int row = 0; row < 8; ++row) {
        for (int col = 0; col < 8; ++col) {
            if (board_[row][col] != '.') {
                morphSquares_.append(QPoint(row, col));
            } else {
                refreshSquareVisual(row, col, SquareUpdate::ShowPiece);
            }
        }
    }
    morphMid_ = morphSquares_.size() / 2;
    if (!morphSquares_.isEmpty()) {
        advancePieceReveal();
    }
}

void BoardWidget::advancePieceFlash()
{
    ++flashStep_;
    if (flashRow_ < 0 || flashCol_ < 0 || flashStep_ > 5) {
        return;
    }
    refreshSquareVisual(flashRow_, flashCol_,
                        (flashStep_ % 2) != 0 ? SquareUpdate::ShowPiece : SquareUpdate::HidePiece);
    if (flashStep_ < 5) {
        flashTimer_->start(kPieceFlashStepMs);
        return;
    }
    auto done = std::move(flashDone_);
    flashDone_ = {};
    if (done) {
        done(false);
    }
}

void BoardWidget::flashPieceAt(int row, int col, std::function<void(bool)> done)
{
    if (row < 0 || row >= 8 || col < 0 || col >= 8 ||
        board_[row][col] == '.' || !piecesVisible_) {
        if (done) {
            done(false);
        }
        return;
    }
    invalidatePieceFlash();
    flashRow_ = row;
    flashCol_ = col;
    flashStep_ = 0;
    flashDone_ = std::move(done);
    refreshSquareVisual(row, col, SquareUpdate::HidePiece);
    flashTimer_->start(kPieceFlashStepMs);
}

void BoardWidget::advanceDestinationFeedback()
{
    ++feedbackStep_;
    if (feedbackStep_ >= 5) {
        invalidateDestinationFeedback();
        return;
    }
    feedbackOn_ = (feedbackStep_ % 2) == 0;
    refreshSquareVisual(feedbackRow_, feedbackCol_);
    feedbackTimer_->start(kPieceFlashStepMs);
}

void BoardWidget::setBotMode(bool bot)
{
    if (botMode_ == bot) {
        return;
    }
    botMode_ = bot;
    refreshFrameStyle();
}

void BoardWidget::showDestinationFeedback(int row, int col)
{
    invalidateDestinationFeedback();
    feedbackRow_ = row;
    feedbackCol_ = col;
    feedbackOn_ = true;
    feedbackStep_ = 0;
    refreshSquareVisual(row, col);
    feedbackTimer_->start(kPieceFlashStepMs);
}

BoardWidget::SquareFlags BoardWidget::squareFlags(int row, int col) const
{
    const bool promoting = isPromoting();
    return {!promoting && row == selection_.selectedRow && col == selection_.selectedCol,
            row == selection_.targetRow && col == selection_.targetCol,
            !promoting && showHints_ && isLegalTarget(row, col),
            isFeedbackSquare(row, col),
            displayedPiece(row, col)};
}

void BoardWidget::activateSquare(int row, int col)
{
    if (gameStatsVisible()) return;
    if (isPromoting()) {
        cancelPromotion();
    } else {
        emit squareActivated(row, col);
    }
}

void BoardWidget::setView3d(bool on)
{
    if (view3d_ == on) return;
    view3d_ = on;
    for (auto &row : squares_) {
        for (QPushButton *button : row) button->setVisible(!on);
    }
    for (int i = 0; i < 8; ++i) {
        fileLabelsTop_[i]->setVisible(!on);
        fileLabelsBottom_[i]->setVisible(!on);
        rankLabelsLeft_[i]->setVisible(!on);
        rankLabelsRight_[i]->setVisible(!on);
    }
    setFocusPolicy(on ? Qt::StrongFocus : Qt::NoFocus);
    cameraButton_->setVisible(on);
    // The button names the view it switches to.
    viewButton_->setText(on ? QStringLiteral("2D") : QStringLiteral("3D"));
    viewButton_->setAccessibleName(on ? QStringLiteral("2D board") : QStringLiteral("3D board"));
    viewButton_->setToolTip(viewButton_->accessibleName());
    if (!on) cameraButton_->setChecked(false);
    homeButton_->setVisible(on && !camera_.isHome());
    fitSquares();
    if (isPromoting()) positionPromotionPicker();
    update();
}

bool BoardWidget::view3d() const
{
    return view3d_;
}

void BoardWidget::setExpanding(bool on)
{
    const int side = kBoardCoordSize * 2 + kBoardSquareSize * 8 + 2;
    if (on) {
        setMinimumSize(side, side);
        setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
    } else {
        setFixedSize(side, side);
    }
}

Board3d::Camera BoardWidget::camera() const
{
    return camera_;
}

void BoardWidget::setCamera(const Board3d::Camera &camera)
{
    camera_ = camera.clamped();
    homeButton_->setVisible(view3d_ && !camera_.isHome());
    if (isPromoting()) positionPromotionPicker();
    update();
}

// Corner buttons keep their corner in both views, so 2D shows one in each
// coordinate corner: flip bottom left, full screen bottom right, and the view
// row from the top right leftwards (2D/3D, then the 3D camera and its reset).
// The statistics panel stays centred.
void BoardWidget::placeOverlays()
{
    const int inset = 2;
    const int bottom = height() - kBoardCoordSize + inset;
    flipButton_->move(inset, bottom);
    fullScreenButton_->move(width() - inset - fullScreenButton_->width(), bottom);
    int x = width() - inset;
    for (QPushButton *button : {viewButton_, cameraButton_, homeButton_}) {
        x -= button->width();
        button->move(x, inset);
        x -= 4;
    }
    if (statsPanel_) {
        statsPanel_->move((width() - statsPanel_->width()) / 2,
                          (height() - statsPanel_->height()) / 2);
    }
}

// The 2D squares fill the widget when it grows (full screen); the grid stays
// centred and the pieces are drawn again at the new size.
void BoardWidget::fitSquares()
{
    const int gutter = kBoardCoordSize * 2 + 2;
    const int square = view3d_ ? kBoardSquareSize
                               : qMax(kBoardSquareSize, (qMin(width(), height()) - gutter) / 8);
    if (square != square_) {
        square_ = square;
        for (int i = 0; i < 8; ++i) {
            fileLabelsTop_[i]->setFixedSize(square, kBoardCoordSize);
            fileLabelsBottom_[i]->setFixedSize(square, kBoardCoordSize);
            rankLabelsLeft_[i]->setFixedSize(kBoardCoordSize, square);
            rankLabelsRight_[i]->setFixedSize(kBoardCoordSize, square);
            for (QPushButton *button : squares_[i]) button->setFixedSize(square, square);
        }
        if (statsPanel_) statsPanel_->setFixedSize(square * 8, square * 8);
        refresh();
        placeOverlays();
    }
    const int dx = (width() - gutter - square * 8) / 2;
    const int dy = (height() - gutter - square * 8) / 2;
    layout()->setContentsMargins(1 + dx, 1 + dy, 1 + dx, 1 + dy);
}

void BoardWidget::resizeEvent(QResizeEvent *event)
{
    QWidget::resizeEvent(event);
    fitSquares();
    placeOverlays();
    if (isPromoting()) positionPromotionPicker();
}

QRect BoardWidget::squareGeometry(int row, int col) const
{
    const int displayRow = displayRowForBoard(row);
    const int displayCol = displayColForBoard(col);
    if (!view3d_) return squares_[displayRow][displayCol]->geometry();
    return floorTransform().mapRect(QRectF(displayCol, displayRow, 1, 1)).toAlignedRect();
}

Board3d::View BoardWidget::view3dCamera() const
{
    return Board3d::View::fitted(size(), camera_);
}

// Maps display squares, (0,0)-(8,8) with row 0 at the back, onto the floor.
QTransform BoardWidget::floorTransform() const
{
    return view3dCamera().floor();
}

// Shadows and pieces, rendered again only when what they show changes.
const Board3d::Layer &BoardWidget::pieceLayer() const
{
    QVector<Board3d::Piece> pieces;
    // Supersampling smooths the edges but costs four times the pixels: skip it
    // on boards bigger than the fixed 2D size, and halve again while the
    // camera moves, so an orbit keeps up with the pointer.
    const qreal dpr = devicePixelRatioF();
    const double supersample = (width() * height() * dpr * dpr > 640000 ? 1.0 : 2.0) /
                               (dragging_ ? 2 : 1);
    QByteArray key = PieceRenderer::pieceSet().toUtf8();
    key += QByteArray::number(width()) + 'x' + QByteArray::number(height()) + '@' +
           QByteArray::number(dpr) + '/' + QByteArray::number(supersample) + ' ' +
           QByteArray::number(camera_.azimuth) + ',' + QByteArray::number(camera_.elevation) +
           ',' + QByteArray::number(camera_.zoom) + ':';
    for (int displayRow = 0; displayRow < 8; ++displayRow) {
        for (int displayCol = 0; displayCol < 8; ++displayCol) {
            const int row = boardRowForDisplay(displayRow);
            const int col = boardColForDisplay(displayCol);
            const char piece = pieceShown_[row][col] ? displayedPiece(row, col) : '.';
            key += piece;
            if (piece != '.') pieces.append({displayCol, displayRow, piece});
        }
    }
    if (key != layerKey_) {
        layer_ = Board3d::render(view3dCamera(), size(), dpr, pieces, supersample);
        layerKey_ = key;
    }
    return layer_;
}

// The piece drawn under the pointer wins over the floor behind it.
bool BoardWidget::squareAt3d(const QPoint &pos, int &row, int &col) const
{
    const int square = pieceLayer().squareAt(QPointF(pos));
    if (square >= 0) {
        row = boardRowForDisplay(square / 8);
        col = boardColForDisplay(square % 8);
        return true;
    }
    bool invertible = false;
    const QPointF floor = floorTransform().inverted(&invertible).map(QPointF(pos));
    if (!invertible || floor.x() < 0 || floor.y() < 0 || floor.x() >= 8 || floor.y() >= 8) {
        return false;
    }
    row = boardRowForDisplay(static_cast<int>(floor.y()));
    col = boardColForDisplay(static_cast<int>(floor.x()));
    return true;
}

void BoardWidget::paintEvent(QPaintEvent *event)
{
    QWidget::paintEvent(event);
    if (!view3d_) return;

    const Board3d::View view = view3dCamera();
    const QTransform floor = view.floor();
    // The floor is drawn flat, square by square in display order, then tilted.
    // Its squares follow the near edge's size on screen, in steps that the
    // texture cache can keep.
    const double nearSquare = QLineF(floor.map(QPointF(0, 8)), floor.map(QPointF(8, 8))).length() / 8;
    const int step = kBoardSquareSize / 2;
    const int s = qBound(kBoardSquareSize, qCeil(nearSquare / step) * step, 6 * step);
    const qreal dpr = devicePixelRatioF();
    const bool focused = hasFocus();
    QByteArray floorKey = PieceRenderer::boardTexture().toUtf8();
    floorKey += '|' + QByteArray::number(width()) + 'x' + QByteArray::number(height()) +
                '@' + QByteArray::number(dpr) + ' ' +
                QByteArray::number(camera_.azimuth) + ',' +
                QByteArray::number(camera_.elevation) + ',' +
                QByteArray::number(camera_.zoom) + '|' +
                (whiteAtBottom_ ? 'W' : 'B') + (botMode_ ? '1' : '0') +
                (showHints_ ? '1' : '0') + (isPromoting() ? '1' : '0') + ':';
    for (int displayRow = 0; displayRow < 8; ++displayRow) {
        for (int displayCol = 0; displayCol < 8; ++displayCol) {
            const int row = boardRowForDisplay(displayRow);
            const int col = boardColForDisplay(displayCol);
            const auto [selected, target, legalHint, feedback, piece] = squareFlags(row, col);
            const bool hasPiece = piece != '.';
            const bool cursorHere = cursorShown_ && focused &&
                                    displayRow == cursorRow_ && displayCol == cursorCol_;
            const int bits = (selected ? 1 : 0) | (target ? 2 : 0) | (legalHint ? 4 : 0) |
                             (feedback ? 8 : 0) | (hasPiece ? 16 : 0) | (cursorHere ? 32 : 0);
            floorKey.append(static_cast<char>('0' + bits));
        }
    }
    if (floorKey != floorKey_) {
        floorKey_ = floorKey;
        const QImage texture = PieceRenderer::boardTextureImage(s);
        QImage flat(QSize(s * 8, s * 8) * dpr, QImage::Format_ARGB32_Premultiplied);
        flat.setDevicePixelRatio(dpr);
        flat.fill(Qt::transparent);
        {
            QPainter fp(&flat);
            fp.setRenderHint(QPainter::Antialiasing, true);
            // Marks are drawn in 2D square units (kBoardSquareSize), the texture in its own.
            const double unit = static_cast<double>(s) / kBoardSquareSize;
            fp.scale(unit, unit);
            for (int displayRow = 0; displayRow < 8; ++displayRow) {
                for (int displayCol = 0; displayCol < 8; ++displayCol) {
                    const int row = boardRowForDisplay(displayRow);
                    const int col = boardColForDisplay(displayCol);
                    const auto [selected, target, legalHint, feedback, piece] = squareFlags(row, col);
                    const bool hasPiece = piece != '.';
                    const SquareLook look = squareLook(row, col, selected, target, legalHint,
                                                       feedback, hasPiece, botMode_);
                    const int u = kBoardSquareSize;
                    const QRect cell(displayCol * u, displayRow * u, u, u);
                    // Same rule as the 2D icons: an empty target keeps the texture.
                    const bool styled = look.borderPx > 1 && !(target && !hasPiece);
                    if (!texture.isNull()) {
                        fp.drawImage(QRectF(cell), texture, QRectF(col * s, row * s, s, s));
                    }
                    if (texture.isNull() || styled) {
                        fp.fillRect(cell, QColor(look.background));
                    } else if (target) {
                        fp.fillRect(cell, QColor(159, 184, 217, 96));
                    }
                    if (texture.isNull() || look.borderPx > 1) {
                        const int w = look.borderPx;
                        fp.setPen(QPen(QColor(look.border), w));
                        fp.setBrush(Qt::NoBrush);
                        fp.drawRect(QRectF(cell).adjusted(w / 2.0, w / 2.0, -w / 2.0, -w / 2.0));
                    }
                    if (look.dot) {
                        fp.setPen(Qt::NoPen);
                        fp.setBrush(QColor(0, 0, 0, 255 * look.dotAlphaPct / 100));
                        fp.drawEllipse(QRectF(cell).center(), u * 0.12, u * 0.12);
                    }
                    if (cursorShown_ && focused && displayRow == cursorRow_ &&
                        displayCol == cursorCol_) {
                        fp.setPen(QPen(QColor(SHZ_ACCENT), 3, Qt::DashLine));
                        fp.setBrush(Qt::NoBrush);
                        fp.drawRect(QRectF(cell).adjusted(3, 3, -3, -3));
                    }
                }
            }
        }
        floor_ = Board3d::floorImage(view, flat, size(), dpr);
    }

    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing, true);
    paintBackground3d(view);
    p.drawImage(QPointF(0, 0), background_);
    if (!floor_.isNull()) p.drawImage(QPointF(0, 0), floor_);
    p.setPen(QPen(QColor(20, 12, 8, 160), 1.2));
    p.setBrush(Qt::NoBrush);
    p.drawPolygon(floor.map(QPolygonF(QRectF(0, 0, 8, 8))));
    const double e = Board3d::kFrame;

    // Coordinates on the near and left frame, sized to the frame on screen.
    QFont font = p.font();
    const int labelPx = qBound(11, qRound(nearSquare * e * 0.6), 22);
    font.setPixelSize(labelPx);
    font.setBold(true);
    p.setFont(font);
    p.setPen(QColor(SHZ_TEXT));
    // The statistics panel covers the board; labels would peek out beside it.
    for (int i = 0; i < 8 && !gameStatsVisible(); ++i) {
        const QPointF file = view.project(i + 0.5, 8 + e / 2);
        const QPointF rank = view.project(-e / 2, i + 0.5);
        const QSizeF box(labelPx * 2, labelPx * 1.5);
        p.drawText(QRectF(file - QPointF(box.width(), box.height()) / 2, box), Qt::AlignCenter,
                   QString(QChar('A' + boardColForDisplay(i))));
        p.drawText(QRectF(rank - QPointF(box.width(), box.height()) / 2, box), Qt::AlignCenter,
                   QString(QChar('8' - boardRowForDisplay(i))));
    }

    const Board3d::Layer &layer = pieceLayer();
    if (!layer.image.isNull()) p.drawImage(QPointF(0, 0), layer.image);
}

// The room and the frame: a dark room, faintly tinted by the board, inside
// the widget's edge and rounded corners, and the frame in the colour of the 2D
// well, as the theme sets it, lit from the front.
void BoardWidget::paintBackground3d(const Board3d::View &view)
{
    const qreal dpr = devicePixelRatioF();
    const QColor well = PieceRenderer::boardWellColor(kBoardSquareSize);
    QByteArray key = QByteArray::number(width()) + 'x' + QByteArray::number(height()) + '@' +
                     QByteArray::number(dpr) + ' ' + QByteArray::number(camera_.azimuth) + ',' +
                     QByteArray::number(camera_.elevation) + ',' +
                     QByteArray::number(camera_.zoom) + ' ' + well.name().toLatin1() +
                     (botMode_ ? " bot" : "");
    if (key == backgroundKey_) return;
    backgroundKey_ = key;
    background_ = QImage(size() * dpr, QImage::Format_ARGB32_Premultiplied);
    background_.setDevicePixelRatio(dpr);
    background_.fill(Qt::transparent);
    QPainter p(&background_);
    p.setRenderHint(QPainter::Antialiasing, true);

    const qreal edge = botMode_ ? 3 : 1;
    QPainterPath inside;
    inside.addRoundedRect(QRectF(rect()).adjusted(edge, edge, -edge, -edge), 9, 9);
    p.setClipPath(inside);
    const auto scaled = [](const QColor &c, double k) {
        return QColor::fromRgbF(float(c.redF() * k), float(c.greenF() * k), float(c.blueF() * k));
    };
    QRadialGradient room(view.project(4, 4), std::max(width(), height()) * 0.75);
    room.setColorAt(0, scaled(well, 0.6));
    room.setColorAt(1, scaled(well, 0.12));
    p.fillRect(rect(), room);

    // A near-black well still reads as a frame.
    const QColor frame = well.value() < 48
        ? QColor::fromHsv(well.hsvHue(), well.hsvSaturation(), 48) : well;
    const double e = Board3d::kFrame;
    const double d = Board3d::kFrameDepth;
    const double *eye = view.eye();
    // Outer sides, the ones that face the camera: near, far, left, right.
    const struct {
        bool shown;
        double x0, y0, x1, y1;
        int darker;
    } sides[] = {
        {eye[1] > 8 + e, -e, 8 + e, 8 + e, 8 + e, 135},
        {eye[1] < -e, 8 + e, -e, -e, -e, 170},
        {eye[0] < -e, -e, -e, -e, 8 + e, 150},
        {eye[0] > 8 + e, 8 + e, 8 + e, 8 + e, -e, 150},
    };
    p.setPen(Qt::NoPen);
    for (const auto &side : sides) {
        if (!side.shown) continue;
        QPolygonF face;
        face << view.project(side.x0, side.y0) << view.project(side.x1, side.y1)
             << view.project(side.x1, side.y1, -d) << view.project(side.x0, side.y0, -d);
        p.setBrush(frame.darker(side.darker));
        p.drawPolygon(face);
    }
    QPolygonF border;
    border << view.project(-e, -e) << view.project(8 + e, -e)
           << view.project(8 + e, 8 + e) << view.project(-e, 8 + e);
    QLinearGradient wood(view.project(4, -e), view.project(4, 8 + e));
    wood.setColorAt(0, frame.lighter(115));
    wood.setColorAt(1, frame.lighter(165));
    p.setBrush(wood);
    p.drawPolygon(border);
    QColor rim(SHZ_BOARD_EDGE);
    rim.setAlpha(80);
    p.setPen(QPen(rim, 1));
    p.setBrush(Qt::NoBrush);
    for (const auto &side : sides) {
        if (side.shown) p.drawLine(view.project(side.x0, side.y0), view.project(side.x1, side.y1));
    }
}

// A left click picks a square; with the camera button on, dragging with
// either button orbits the camera instead.
void BoardWidget::mousePressEvent(QMouseEvent *event)
{
    if (gameStatsVisible()) {
        QWidget::mousePressEvent(event);
        return;
    }
    const bool orbit = cameraButton_->isChecked();
    if (!view3d_ || (event->button() != Qt::LeftButton &&
                     !(orbit && event->button() == Qt::RightButton))) {
        QWidget::mousePressEvent(event);
        return;
    }
    if (event->button() == Qt::LeftButton && isPromoting()) {
        cancelPromotion();
        return;
    }
    if (!orbit) {
        int row = -1;
        int col = -1;
        if (squareAt3d(event->position().toPoint(), row, col)) {
            cursorShown_ = false;
            cursorRow_ = displayRowForBoard(row);
            cursorCol_ = displayColForBoard(col);
            emit squareActivated(row, col);
        }
        return;
    }
    pressed_ = true;
    dragging_ = false;
    pressPos_ = event->position().toPoint();
    pressCamera_ = camera_;
}

void BoardWidget::mouseMoveEvent(QMouseEvent *event)
{
    if (!pressed_) {
        QWidget::mouseMoveEvent(event);
        return;
    }
    const QPoint delta = event->position().toPoint() - pressPos_;
    if (!dragging_ && delta.manhattanLength() < QApplication::startDragDistance()) return;
    if (!dragging_) setCursor(Qt::ClosedHandCursor);
    dragging_ = true;
    // Like turning the board by hand: right turns it right, down tips it up.
    Board3d::Camera camera = pressCamera_;
    camera.azimuth -= delta.x() * 0.4;
    camera.elevation += delta.y() * 0.3;
    setCamera(camera);
}

void BoardWidget::mouseReleaseEvent(QMouseEvent *event)
{
    if (!pressed_) {
        QWidget::mouseReleaseEvent(event);
        return;
    }
    pressed_ = false;
    if (dragging_) {
        dragging_ = false;
        setCursor(Qt::OpenHandCursor);
        update();  // render again at full quality
        return;
    }
    int row = -1;
    int col = -1;
    if (event->button() == Qt::LeftButton && squareAt3d(pressPos_, row, col)) {
        cursorShown_ = false;
        cursorRow_ = displayRowForBoard(row);
        cursorCol_ = displayColForBoard(col);
        emit squareActivated(row, col);
    }
}

void BoardWidget::wheelEvent(QWheelEvent *event)
{
    if (gameStatsVisible() || !view3d_ || !cameraButton_->isChecked()) {
        QWidget::wheelEvent(event);
        return;
    }
    Board3d::Camera camera = camera_;
    camera.zoom *= std::pow(1.1, event->angleDelta().y() / 120.0);
    setCamera(camera);
    event->accept();
}

void BoardWidget::keyPressEvent(QKeyEvent *event)
{
    if (gameStatsVisible() || !view3d_ ||
        (event->modifiers() & (Qt::ControlModifier | Qt::AltModifier | Qt::MetaModifier))) {
        QWidget::keyPressEvent(event);
        return;
    }
    switch (event->key()) {
    case Qt::Key_Left: cursorCol_ = qMax(0, cursorCol_ - 1); break;
    case Qt::Key_Right: cursorCol_ = qMin(7, cursorCol_ + 1); break;
    case Qt::Key_Up: cursorRow_ = qMax(0, cursorRow_ - 1); break;
    case Qt::Key_Down: cursorRow_ = qMin(7, cursorRow_ + 1); break;
    case Qt::Key_Return:
    case Qt::Key_Enter:
    case Qt::Key_Space:
        if (!event->isAutoRepeat()) {
            activateSquare(boardRowForDisplay(cursorRow_), boardColForDisplay(cursorCol_));
        }
        break;
    default:
        QWidget::keyPressEvent(event);
        return;
    }
    cursorShown_ = true;
    update();
}

void BoardWidget::focusInEvent(QFocusEvent *event)
{
    QWidget::focusInEvent(event);
    if (view3d_) update();
}

void BoardWidget::focusOutEvent(QFocusEvent *event)
{
    QWidget::focusOutEvent(event);
    if (view3d_) update();
}
