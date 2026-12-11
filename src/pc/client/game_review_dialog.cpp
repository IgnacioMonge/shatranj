#include "game_review_dialog.h"

#include <QDialogButtonBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QPushButton>
#include <QShortcut>
#include <QVBoxLayout>
#include <utility>

#include "board_widget.h"

GameReviewDialog::GameReviewDialog(GameReview::Game game, QWidget *parent)
    : QDialog(parent), game_(std::move(game))
{
    setObjectName(QStringLiteral("gameReviewDialog"));
    setWindowTitle(QStringLiteral("Review game — %1").arg(game_.source));
    setModal(true);
    auto *layout = new QVBoxLayout(this);
    auto *notice = new QLabel(game_.historyAvailable
        ? QStringLiteral("Read-only review · %1").arg(game_.result)
        : QStringLiteral("Position only — history unavailable"), this);
    layout->addWidget(notice);
    // STJ2 INFO: names, link and start, result with moves and duration.
    const QStringList info = GameReview::infoLines(game_);
    if (!info.isEmpty()) {
        auto *infoLabel = new QLabel(info.join(QLatin1Char('\n')), this);
        infoLabel->setObjectName(QStringLiteral("reviewInfo"));
        infoLabel->setTextFormat(Qt::PlainText);
        layout->addWidget(infoLabel);
    }
    board_ = new BoardWidget(this);
    board_->setObjectName(QStringLiteral("reviewBoard"));
    board_->setWhiteAtBottom(true);
    board_->setShowHints(false);
    board_->setEnabled(false);
    board_->setPiecesVisible(true);
    layout->addWidget(board_, 0, Qt::AlignHCenter);
    position_ = new QLabel(this);
    position_->setObjectName(QStringLiteral("reviewPosition"));
    position_->setAlignment(Qt::AlignCenter);
    position_->setTextFormat(Qt::PlainText);
    layout->addWidget(position_);
    // The private note of the shown ply, only for games that have notes.
    for (const auto &position : game_.positions) {
        if (position.note.isEmpty()) continue;
        note_ = new QLabel(this);
        note_->setObjectName(QStringLiteral("reviewNote"));
        note_->setAlignment(Qt::AlignCenter);
        note_->setTextFormat(Qt::PlainText);
        note_->setMinimumHeight(note_->fontMetrics().lineSpacing());
        layout->addWidget(note_);
        break;
    }
    auto *navigation = new QHBoxLayout;
    const auto button = [&](const QString &text, const QString &name, int destination) {
        auto *result = new QPushButton(text, this);
        result->setObjectName(name);
        result->setAutoDefault(false);
        navigation->addWidget(result);
        connect(result, &QPushButton::clicked, this, [this, destination] {
            setCurrentIndex(destination == -1 ? index_ - 1 : destination == -2 ? index_ + 1 : destination);
        });
        return result;
    };
    first_ = button(QStringLiteral("First"), QStringLiteral("reviewFirst"), 0);
    previous_ = button(QStringLiteral("Previous"), QStringLiteral("reviewPrevious"), -1);
    next_ = button(QStringLiteral("Next"), QStringLiteral("reviewNext"), -2);
    last_ = button(QStringLiteral("Last"), QStringLiteral("reviewLast"), game_.positions.size() - 1);
    layout->addLayout(navigation);
    for (const int key : {Qt::Key_Left, Qt::Key_Right, Qt::Key_Home, Qt::Key_End}) {
        auto *shortcut = new QShortcut(QKeySequence(key), this);
        connect(shortcut, &QShortcut::activated, this, [this, key] {
            setCurrentIndex(key == Qt::Key_Home ? 0 : key == Qt::Key_End ? game_.positions.size() - 1
                            : index_ + (key == Qt::Key_Left ? -1 : 1));
        });
    }
    auto *close = new QDialogButtonBox(QDialogButtonBox::Close, this);
    connect(close, &QDialogButtonBox::rejected, this, &QDialog::reject);
    layout->addWidget(close);
    setCurrentIndex(0);
}

void GameReviewDialog::setCurrentIndex(int index)
{
    if (game_.positions.isEmpty()) return;
    const int previous = index_;
    index_ = qBound(0, index, static_cast<int>(game_.positions.size()) - 1);
    const auto &position = game_.positions[index_];
    board_->setPosition(position.cells);
    if (previous < 0) board_->refresh();
    else board_->refreshChangedSquares(game_.positions[previous].cells);
    position_->setText(QStringLiteral("Ply %1%2 · %3 to move · %4")
        .arg(position.ply)
        .arg(game_.historyAvailable ? QStringLiteral(" / %1").arg(game_.positions.size() - 1) : QString())
        .arg(position.whiteToMove ? QStringLiteral("White") : QStringLiteral("Black"), position.move));
    if (note_)
        note_->setText(position.note.isEmpty() ? QString() : QStringLiteral("Note: %1").arg(position.note));
    first_->setEnabled(index_ > 0);
    previous_->setEnabled(index_ > 0);
    next_->setEnabled(index_ + 1 < game_.positions.size());
    last_->setEnabled(index_ + 1 < game_.positions.size());
}
