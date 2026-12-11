#pragma once

#include <QDialog>
#include "game_review.h"

class BoardWidget;
class QLabel;
class QPushButton;

class GameReviewDialog final : public QDialog {
public:
    explicit GameReviewDialog(GameReview::Game game, QWidget *parent = nullptr);
    int currentIndex() const { return index_; }
    void setCurrentIndex(int index);

private:
    const GameReview::Game game_;
    BoardWidget *board_;
    QLabel *position_;
    QLabel *note_ = nullptr;
    QPushButton *first_;
    QPushButton *previous_;
    QPushButton *next_;
    QPushButton *last_;
    int index_ = -1;
};
