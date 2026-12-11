#include "engine_player.h"
#include "chess_helpers.h"

#include <QDeadlineTimer>
#include <QFuture>
#include <QProcess>

#include <utility>

// CreateProcess can block inside QProcess::start on Windows. The process,
// its pipe notifiers and every operation on them live on the same I/O thread.
class EngineIo final : public QProcess
{
    Q_OBJECT
public:
    EngineIo()
    {
        setStandardErrorFile(nullDevice());
        connect(this, &QProcess::readyReadStandardOutput, this, [this] {
            emit output(generation_, readAllStandardOutput());
        });
        connect(this, &QProcess::errorOccurred, this, [this](ProcessError error) {
            if (error == FailedToStart) emit lost(generation_, errorString());
        });
        connect(this, &QProcess::finished, this, [this](int code, ExitStatus status) {
            emit lost(generation_, status == CrashExit ? QStringLiteral("engine crashed")
                : QStringLiteral("engine exited with code %1").arg(code));
        });
    }

    void launch(quint64 generation, const QString &path)
    {
        shutdown();
        generation_ = generation;
        start(path, QStringList());
        if (state() != NotRunning) write("uci\n");
    }

    void shutdown()
    {
        if (state() == NotRunning) return;
        write("quit\n");
        if (!waitForFinished(500)) {
            kill();
            waitForFinished();
        }
    }

signals:
    void output(quint64 generation, const QByteArray &bytes);
    void lost(quint64 generation, const QString &error);

private:
    quint64 generation_ = 0;
};

EnginePlayer::EnginePlayer()
{
    searchTimer_.setSingleShot(true);
    connect(&searchTimer_, &QTimer::timeout, this, [this]() {
        failSearch(starting() ? QStringLiteral("engine did not finish UCI startup")
                              : QStringLiteral("engine did not answer the search"));
    });
}

void EnginePlayer::reportLoss(const QString &error)
{
    const bool duringStartup = starting();
    phase_ = Phase::Idle;
    ++generation_;
    searchTimer_.stop();
    searching_ = false;
    queuedFen_.clear();
    buffer_.clear();
    if (onError) onError(error, duringStartup);
}

EnginePlayer::~EnginePlayer()
{
    if (io_) {
        if (ioThread_.isRunning()) {
            QMetaObject::invokeMethod(io_, &EngineIo::shutdown, Qt::BlockingQueuedConnection);
        }
        ioThread_.quit();
        ioThread_.wait();
    }
}

void EnginePlayer::start(const QString &path, int skill)
{
    if (!io_) {
        io_ = new EngineIo;
        io_->moveToThread(&ioThread_);
        connect(&ioThread_, &QThread::finished, io_, &QObject::deleteLater);
        connect(io_, &EngineIo::output, this, [this](quint64 generation, const QByteArray &bytes) {
            if (generation == generation_) readOutput(bytes);
        });
        connect(io_, &EngineIo::lost, this, [this](quint64 generation, const QString &error) {
            if (generation == generation_) reportLoss(error);
        });
        ioThread_.start();
    }
    const quint64 generation = ++generation_;
    phase_ = Phase::Uci;
    skill_ = skill;
    name_.clear();
    buffer_.clear();
    searching_ = false;
    queuedFen_.clear();
    searchTimer_.start(std::chrono::seconds(10));
    QMetaObject::invokeMethod(io_, [io = io_, generation, path] { io->launch(generation, path); });
}

void EnginePlayer::stop(std::function<void()> stopped)
{
    const bool active = phase_ != Phase::Idle;
    phase_ = Phase::Idle;
    ++generation_;
    searchTimer_.stop();
    searching_ = false;
    queuedFen_.clear();
    buffer_.clear();
    if (!io_) {
        if (stopped) stopped();
        return;
    }
    if (active || stopped) {
        QMetaObject::invokeMethod(io_, [this, io = io_, stopped = std::move(stopped)] {
            io->shutdown();
            if (stopped) QMetaObject::invokeMethod(this, stopped, Qt::QueuedConnection);
        });
    }
}

void EnginePlayer::probeNameAsync(const QString &path, QObject *context,
                                  std::function<void(const QString &name)> done)
{
    QtFuture::makeReadyVoidFuture().then(QtFuture::Launch::Async, [path]() -> QString {
        QProcess probe;
        QDeadlineTimer deadline(5000);
        probe.setStandardErrorFile(QProcess::nullDevice());
        probe.start(path, QStringList());
        if (!probe.waitForStarted(static_cast<int>(deadline.remainingTime()))) return {};
        probe.write("uci\nquit\n");
        probe.closeWriteChannel();
        if (!probe.waitForFinished(static_cast<int>(deadline.remainingTime()))) {
            probe.kill();
            probe.waitForFinished(1000);
            return {};
        }
        constexpr qint64 kMaxProbeStdoutBytes = 64 * 1024;
        for (const QByteArray &line : probe.read(kMaxProbeStdoutBytes).split('\n')) {
            if (line.startsWith("id name ")) return QString::fromLatin1(line.mid(8)).trimmed();
        }
        return {};
    }).then(context, std::move(done));
}

void EnginePlayer::setSkill(int skill)
{
    skill_ = qBound(0, skill, 20);
    if (phase_ == Phase::IsReady || running()) {
        write("setoption name Skill Level value " + QByteArray::number(skill_));
    }
}

void EnginePlayer::request(const QString &fen, int moveTimeMs)
{
    if (!running()) {
        return;
    }
    if (searching_) {
        queuedFen_ = fen;
        queuedMoveTimeMs_ = moveTimeMs;
        write("stop");
        return;
    }
    searching_ = true;
    searchFen_ = fen;
    write("position fen " + fen.toLatin1());
    write("go movetime " + QByteArray::number(moveTimeMs));
    // Allow scheduling slack in addition to the requested search time.
    searchTimer_.start(std::chrono::milliseconds(moveTimeMs) + std::chrono::seconds(5));
}

void EnginePlayer::failSearch(const QString &error)
{
    if (phase_ == Phase::Idle) return;
    QMetaObject::invokeMethod(io_, &QProcess::kill);
    reportLoss(error);
}

void EnginePlayer::write(const QByteArray &command)
{
    QMetaObject::invokeMethod(io_, [io = io_, command] { io->write(command + '\n'); });
}

void EnginePlayer::readOutput(const QByteArray &bytes)
{
    buffer_ += bytes;
    int end;
    while ((end = buffer_.indexOf('\n')) >= 0) {
        const QByteArray line = buffer_.left(end).trimmed();
        buffer_.remove(0, end + 1);
        if (line.startsWith("id name ")) {
            name_ = QString::fromLatin1(line.mid(8)).trimmed();
            continue;
        }
        if (phase_ == Phase::Uci && line == "uciok") {
            phase_ = Phase::IsReady;
            setSkill(skill_);
            write("isready");
            continue;
        }
        if (phase_ == Phase::IsReady && line == "readyok") {
            phase_ = Phase::Ready;
            searchTimer_.stop();
            if (onReady) onReady();
            continue;
        }
        if (!searching_ || !line.startsWith("bestmove")) {
            continue;
        }
        searchTimer_.stop();
        searching_ = false;
        if (!queuedFen_.isEmpty()) {
            const QString next = queuedFen_;
            queuedFen_.clear();
            request(next, queuedMoveTimeMs_);
            continue;
        }
        const QString move = ChessHelpers::uciBestMove(line);
        if (move.isEmpty()) {
            failSearch(QStringLiteral("engine returned an invalid bestmove"));
            return;
        }
        if (onBestMove) onBestMove(searchFen_, move);
    }
    constexpr qsizetype kMaxOutputLineBytes = 64 * 1024;
    if (buffer_.size() > kMaxOutputLineBytes) {
        failSearch(QStringLiteral("engine output line is too long"));
    }
}

#include "engine_player.moc"
