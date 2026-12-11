#ifndef ENGINE_PLAYER_H
#define ENGINE_PLAYER_H

#include <QByteArray>
#include <QObject>
#include <QString>
#include <QThread>
#include <QTimer>

#include <functional>

// Minimal UCI client: one external engine process, one search at a time.
class EngineIo;

class EnginePlayer : public QObject {
public:
    std::function<void(const QString &fen, const QString &move)> onBestMove;
    std::function<void()> onReady;
    std::function<void(const QString &error, bool duringStartup)> onError;

    EnginePlayer();
    ~EnginePlayer();

    void start(const QString &path, int skill);
    // Runs the binary once without blocking and calls done exactly once with
    // its UCI "id name", or empty (no start, no answer within 5 s). done never
    // runs once context is destroyed; the probe then frees itself.
    static void probeNameAsync(const QString &path, QObject *context,
                               std::function<void(const QString &name)> done);
    void stop(std::function<void()> stopped = {});
    bool running() const { return phase_ == Phase::Ready; }
    bool starting() const { return phase_ == Phase::Uci || phase_ == Phase::IsReady; }
    // UCI "id name", e.g. "Stockfish 19"; empty until the engine reports it.
    QString name() const { return name_; }
    void setSkill(int skill);
    // A newer request supersedes the search in progress; its result is dropped.
    void request(const QString &fen, int moveTimeMs);
    void failSearch(const QString &error);

private:
    void write(const QByteArray &command);
    void readOutput(const QByteArray &bytes);
    void reportLoss(const QString &error);

    enum class Phase { Idle, Uci, IsReady, Ready };
    Phase phase_ = Phase::Idle;
    QThread ioThread_;
    EngineIo *io_ = nullptr;
    quint64 generation_ = 0;
    int skill_ = 0;
    QTimer searchTimer_;
    QByteArray buffer_;
    QString name_;
    QString searchFen_;
    QString queuedFen_;
    int queuedMoveTimeMs_ = 0;
    bool searching_ = false;
};

#endif // ENGINE_PLAYER_H
