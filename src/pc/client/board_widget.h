#pragma once

#include <QPoint>
#include <QRect>
#include <QString>
#include <QStringList>
#include <QVector>
#include <QWidget>

#include "board3d.h"

#include <functional>

class QLabel;
class QGridLayout;
class QPushButton;
class QTimer;
class QToolButton;
class QTransform;

class BoardWidget final : public QWidget {
    Q_OBJECT

public:
    struct GameStatsView {
        QString result;
        QString names[2];
        QStringList metrics[2];  // TIME, AVG, LONGEST, AT, FASTEST, AT
        QString share[2];        // share of both clocks, empty when unknown
        QString material[2];     // value of the pieces each side captured
        QString captured[2];
        bool partial = false;
    };

    struct SelectionState {
        int selectedRow = -1;
        int selectedCol = -1;
        int targetRow = -1;
        int targetCol = -1;
        QStringList legalTargets;
    };

    explicit BoardWidget(QWidget *parent = nullptr);
    ~BoardWidget() override;

    void setPosition(const char board[8][8]);
    void setShowHints(bool showHints);
    // Perspective board (the Spectrum VIEW 3D) instead of the button grid.
    void setView3d(bool on);
    bool view3d() const;
    // Full-screen layout: the board, 2D or 3D, grows with the window instead
    // of keeping its fixed size.
    void setExpanding(bool on);
    Board3d::Camera camera() const;
    void setCamera(const Board3d::Camera &camera);
    // Area a board square covers in this widget, in either view.
    QRect squareGeometry(int row, int col) const;
    SelectionState selection() const;
    void setSelection(int row, int col, const QStringList &legalTargets);
    void setTarget(int row, int col);
    void clearSelection();
    void beginPromotion(int row, int col);
    bool isPromoting() const;
    bool isLegalTarget(int row, int col) const;
    void refresh();
    void refreshChangedSquares(const char previous[8][8]);

    bool whiteAtBottom() const;
    bool setWhiteAtBottom(bool whiteAtBottom);
    bool piecesVisible() const;
    bool hasPendingPieceFlash() const;
    void setPiecesVisible(bool visible);
    QPoint flipButtonGlobalPosition() const;

    void refreshFrameStyle();
    void setBotMode(bool bot);
    void animatePiecesIn();
    void animatePiecesMorph();
    void stopAnimations();
    void invalidatePieceFlash();
    void invalidateDestinationFeedback();
    void flashPieceAt(int row, int col, std::function<void(bool)> done);
    void showDestinationFeedback(int row, int col);
    void showGameStats(const GameStatsView &view);
    void hideGameStats();
    bool gameStatsVisible() const;

signals:
    void squareActivated(int row, int col);
    void flipRequested();
    void fullScreenRequested();
    void view3dToggleRequested();
    void gameStatsVisibilityChanged(bool visible);
    void promotionSelected(const QString &move);
    void promotionCancelled();

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void wheelEvent(QWheelEvent *event) override;
    void resizeEvent(QResizeEvent *event) override;
    void keyPressEvent(QKeyEvent *event) override;
    void focusInEvent(QFocusEvent *event) override;
    void focusOutEvent(QFocusEvent *event) override;

private:
    enum class SquareUpdate { Full, ShowPiece, HidePiece };
    struct SquareFlags {
        bool selected;
        bool target;
        bool legalHint;
        bool feedback;
        char piece;
    };

    bool eventFilter(QObject *watched, QEvent *event) override;
    SquareFlags squareFlags(int row, int col) const;
    Board3d::View view3dCamera() const;
    QTransform floorTransform() const;
    void placeOverlays();
    void fitSquares();
    void paintBackground3d(const Board3d::View &view);
    const Board3d::Layer &pieceLayer() const;
    bool squareAt3d(const QPoint &pos, int &row, int &col) const;
    void activateSquareAt3d(const QPoint &pos);
    void activateSquare(int row, int col);
    void buildGameStatsPanel();
    void buildPromotionPicker();
    void positionPromotionPicker();
    void selectPromotion(int choice);
    void submitPromotion(int choice);
    void cancelPromotion();
    char displayedPiece(int row, int col) const;
    void invalidatePieceReveal();
    // Turning the board is its own inverse, for rows and columns alike.
    int turned(int index) const { return whiteAtBottom_ ? index : 7 - index; }
    int boardRowForDisplay(int displayRow) const { return turned(displayRow); }
    int boardColForDisplay(int displayCol) const { return turned(displayCol); }
    int displayRowForBoard(int boardRow) const { return turned(boardRow); }
    int displayColForBoard(int boardCol) const { return turned(boardCol); }
    void refreshCoordinates();
    void refreshSelectionFootprint(const SelectionState &previous);
    void setSquareStyle(int displayRow, int displayCol, const QString &style);
    void refreshSquareVisual(int row, int col, SquareUpdate update = SquareUpdate::Full);
    bool isFeedbackSquare(int row, int col) const;
    void revealSquarePair(int rowA, int colA, int rowB, int colB);
    void advancePieceReveal();
    void advancePieceFlash();
    void advanceDestinationFeedback();

    QLabel *fileLabelsTop_[8] = {};
    QLabel *fileLabelsBottom_[8] = {};
    QLabel *rankLabelsLeft_[8] = {};
    QLabel *rankLabelsRight_[8] = {};
    QPushButton *squares_[8][8] = {};
    QPushButton *flipButton_ = nullptr;
    QPushButton *homeButton_ = nullptr;        // 3D: back to the home camera
    QPushButton *cameraButton_ = nullptr;      // 3D: dragging and the wheel move the camera
    QPushButton *fullScreenButton_ = nullptr;  // 3D: full-screen layout
    QPushButton *viewButton_ = nullptr;        // 2D <-> 3D, in either view
    QWidget *statsPanel_ = nullptr;
    QLabel *statsResult_ = nullptr;
    QLabel *statsPartial_ = nullptr;
    QLabel *statsNames_[2] = {};
    QLabel *statsMetrics_[2][6] = {};
    QLabel *statsShare_[2] = {};
    QLabel *statsMaterial_[2] = {};
    QGridLayout *statsCapturesLayout_[2] = {};
    QVector<QLabel *> statsCaptures_[2];
    QTimer *revealTimer_ = nullptr;
    QTimer *flashTimer_ = nullptr;
    QTimer *feedbackTimer_ = nullptr;
    QWidget *promotionPicker_ = nullptr;
    QToolButton *promotionButtons_[4] = {};
    QToolButton *promotionCancel_ = nullptr;
    int promotionChoice_ = -1;
    QString squareStyleCache_[8][8];
    char board_[8][8] = {};
    bool pieceShown_[8][8] = {};
    mutable Board3d::Layer layer_;
    mutable QByteArray layerKey_;
    QImage background_;  // 3D room and frame, drawn again when the camera or theme changes
    QByteArray backgroundKey_;
    QImage floor_;
    QByteArray floorKey_;
    SelectionState selection_;
    QVector<QPoint> morphSquares_;
    std::function<void(bool)> flashDone_;
    int feedbackRow_ = -1;
    int feedbackCol_ = -1;
    int revealStep_ = 0;
    int morphMid_ = 0;
    int flashStep_ = 0;
    int flashRow_ = -1;
    int flashCol_ = -1;
    int feedbackStep_ = 0;
    bool showHints_ = true;
    bool botMode_ = false;
    bool feedbackOn_ = false;
    bool revealIsMorph_ = false;
    bool coordinatesDirty_ = true;
    bool whiteAtBottom_ = false;
    bool piecesVisible_ = false;
    bool view3d_ = false;
    int square_ = 52;        // 2D square side; grows with the full-screen board
    int cursorRow_ = 7;     // keyboard cursor of the 3D view, display coordinates
    int cursorCol_ = 4;
    bool cursorShown_ = false;  // only after the arrow keys, not after a click
    Board3d::Camera camera_;
    Board3d::Camera pressCamera_;  // camera when the drag started
    QPoint pressPos_;
    bool pressed_ = false;   // a press that may still become a click
    bool dragging_ = false;  // the pointer is orbiting the camera
};
