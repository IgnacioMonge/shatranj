#include "check.h"
#include "pc/client/app_updater.h"

#include <QByteArray>
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QFile>
#include <QHostAddress>
#include <QPointer>
#include <QTcpServer>
#include <QTcpSocket>
#include <QStringList>
#include <QTemporaryDir>

#include <cstdio>
#include <functional>

namespace {

bool waitUntil(const std::function<bool()> &done, int timeoutMs = 10000)
{
    QElapsedTimer timer;
    timer.start();
    while (!done() && timer.elapsed() < timeoutMs) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
    }
    return done();
}

struct MockRoute {
    QByteArray response;
    bool keepOpenAfterInitial = false;
    int initialBytes = 0;
};

class LoopbackUpdateServer {
public:
    QHash<QByteArray, MockRoute> routes;
    QHash<QByteArray, int> hits;
    QTcpServer server;

    bool start()
    {
        if (!server.listen(QHostAddress::LocalHost, 0)) return false;
        QObject::connect(&server, &QTcpServer::newConnection, &server, [this]() {
            while (QTcpSocket *sock = server.nextPendingConnection()) {
                QObject::connect(sock, &QTcpSocket::readyRead, sock, [this, sock]() {
                    const QByteArray req = sock->peek(4096);
                    const int hdrEnd = req.indexOf("\r\n\r\n");
                    if (hdrEnd < 0) return;
                    sock->read(hdrEnd + 4);
                    const int lineEnd = req.indexOf("\r\n");
                    const QByteArray reqLine = lineEnd > 0 ? req.left(lineEnd) : req;
                    const QList<QByteArray> parts = reqLine.split(' ');
                    const QByteArray path = parts.size() >= 2 ? parts[1] : QByteArray("/");
                    hits[path] = hits.value(path, 0) + 1;
                    const MockRoute route = routes.value(
                        path,
                        MockRoute{"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                                  false, 0});
                    if (route.keepOpenAfterInitial && route.initialBytes > 0) {
                        sock->write(route.response.left(route.initialBytes));
                        sock->flush();
                    } else {
                        sock->write(route.response);
                        sock->flush();
                        sock->disconnectFromHost();
                    }
                });
                QObject::connect(sock, &QTcpSocket::disconnected, sock, &QTcpSocket::deleteLater);
            }
        });
        return true;
    }

    QUrl url(const QString &path) const
    {
        return QUrl(QStringLiteral("http://127.0.0.1:%1%2").arg(server.serverPort()).arg(path));
    }
};

QByteArray http200(const QByteArray &body, const QByteArray &contentType = "application/octet-stream")
{
    return "HTTP/1.1 200 OK\r\nContent-Type: " + contentType +
           "\r\nContent-Length: " + QByteArray::number(body.size()) +
           "\r\nConnection: close\r\n\r\n" + body;
}

QByteArray makeReleaseBody(const QString &tag, const QUrl &assetUrl, const QByteArray &payload)
{
    const QByteArray sha = QCryptographicHash::hash(payload, QCryptographicHash::Sha256).toHex();
    return QStringLiteral(
        "{\n"
        "  \"tag_name\": \"%1\",\n"
        "  \"html_url\": \"https://github.com/IgnacioMonge/shatranj/releases/tag/%1\",\n"
        "  \"draft\": false,\n"
        "  \"prerelease\": false,\n"
        "  \"assets\": [{\n"
        "    \"name\": \"Shatranj-1.6.2-Windows-x86_64.zip\",\n"
        "    \"size\": %2,\n"
        "    \"digest\": \"sha256:%3\",\n"
        "    \"browser_download_url\": \"%4\"\n"
        "  }]\n"
        "}")
        .arg(tag)
        .arg(payload.size())
        .arg(QString::fromLatin1(sha), assetUrl.toString())
        .toUtf8();
}

} // namespace

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);

    LoopbackUpdateServer srv;
    check(srv.start(), "start loopback HTTP server");

    const QByteArray goodPayload = QByteArray("SHATRANJ-ZIP-PAYLOAD-") + QByteArray(1024, 'Z');
    srv.routes["/asset.zip"] = MockRoute{http200(goodPayload), false, 0};
    srv.routes["/latest-new"] = MockRoute{
        http200(makeReleaseBody("v1.6.2", srv.url("/asset.zip"), goodPayload), "application/json"),
        false, 0};
    srv.routes["/latest-same"] = MockRoute{
        http200(makeReleaseBody("v1.6.1", srv.url("/asset.zip"), goodPayload), "application/json"),
        false, 0};
    srv.routes["/latest-500"] = MockRoute{
        "HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
        false, 0};
    srv.routes["/redir-evil"] = MockRoute{
        "HTTP/1.1 302 Found\r\nLocation: https://evil.example/evil.zip\r\n"
        "Content-Length: 0\r\nConnection: close\r\n\r\n",
        false, 0};
    // Reachable loopback URL carrying userInfo (disallowed by isAllowedUrl):
    // must receive 0 requests under UserVerifiedRedirectPolicy.
    const QByteArray disallowedReachable =
        QStringLiteral("http://evil@127.0.0.1:%1/disallowed-target")
            .arg(srv.server.serverPort())
            .toUtf8();
    srv.routes["/redir-reachable-disallowed"] = MockRoute{
        "HTTP/1.1 302 Found\r\nLocation: " + disallowedReachable +
            "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
        false, 0};
    srv.routes["/disallowed-target"] = MockRoute{http200(goodPayload), false, 0};
    const QByteArray redirHtml = "<html><body>Redirecting...</body></html>";
    srv.routes["/redir-allowed"] = MockRoute{
        "HTTP/1.1 302 Found\r\nLocation: " + srv.url("/asset.zip").toEncoded() +
            "\r\nContent-Type: text/html\r\nContent-Length: " +
            QByteArray::number(redirHtml.size()) +
            "\r\nConnection: close\r\n\r\n" + redirHtml,
        false, 0};

    QByteArray slowHeaders =
        "HTTP/1.1 200 OK\r\nContent-Length: 262144\r\nConnection: close\r\n\r\n" +
        QByteArray(32768, 'P');
    srv.routes["/slow.zip"] = MockRoute{slowHeaders, true, static_cast<int>(slowHeaders.size())};

    // 1. Newer release detected
    AppUpdateRelease foundRelease;
    {
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        updater.setPlatformForTest("windows", "x86_64", "x86_64");
        updater.setLatestUrlForTest(srv.url("/latest-new"));

        bool done = false;
        bool gotUserFlag = false;
        updater.onUpdateAvailable = [&](const AppUpdateRelease &r, bool ui) {
            foundRelease = r;
            gotUserFlag = ui;
            done = true;
        };
        updater.checkForUpdates(true);
        check(waitUntil([&]() { return done; }) &&
                  gotUserFlag &&
                  foundRelease.version == "1.6.2" &&
                  foundRelease.canDownload,
              "detect newer release from loopback");
    }

    // 2. Up-to-date callback preserves userInitiated=false
    {
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        updater.setPlatformForTest("windows", "x86_64", "x86_64");
        updater.setLatestUrlForTest(srv.url("/latest-same"));

        bool done = false;
        bool gotUserFlag = true;
        updater.onUpToDate = [&](bool ui) {
            gotUserFlag = ui;
            done = true;
        };
        updater.checkForUpdates(false);
        check(waitUntil([&]() { return done; }) && !gotUserFlag,
              "up-to-date callback keeps silent flag");
    }

    // 3. HTTP 500 error triggers onFailed cleanly
    {
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        updater.setPlatformForTest("windows", "x86_64", "x86_64");
        updater.setLatestUrlForTest(srv.url("/latest-500"));

        bool done = false;
        bool gotUserFlag = false;
        QString err;
        updater.onFailed = [&](const QString &e, bool ui) {
            err = e;
            gotUserFlag = ui;
            done = true;
        };
        updater.checkForUpdates(true);
        check(waitUntil([&]() { return done; }) && gotUserFlag && !err.isEmpty(),
              "HTTP 500 reports error with userInitiated=true");
    }

    QTemporaryDir tmpDir;
    check(tmpDir.isValid(), "temp download dir");

    // 4. Verified download atomically replaces the old final file.
    {
        const QString finalPath = QDir(tmpDir.path()).filePath(foundRelease.assetName);
        QFile oldFinal(finalPath);
        check(oldFinal.open(QIODevice::WriteOnly) && oldFinal.write("OLD-FILE") == 8,
              "create old final file for atomic replace");
        oldFinal.close();
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        QString savedPath;
        bool done = false;
        updater.onDownloadVerified = [&](const QString &p) {
            savedPath = p;
            done = true;
        };
        updater.downloadUpdate(foundRelease, tmpDir.path());
        check(waitUntil([&]() { return done; }) &&
                  QFile::exists(savedPath) &&
                  QDir(tmpDir.path()).entryList(QDir::Files | QDir::Hidden | QDir::System) ==
                      QStringList{foundRelease.assetName},
              "verified download leaves only the final file");
        QFile f(savedPath);
        check(f.open(QIODevice::ReadOnly) && f.readAll() == goodPayload,
              "verified download contents match payload");
    }

    // 5. SHA mismatch cleans its unique temporary file and keeps final target untouched.
    {
        QTemporaryDir badDir;
        check(badDir.isValid(), "bad sha dir");
        AppUpdateRelease badSha = foundRelease;
        badSha.assetSha256 = QByteArray(64, '0');
        const QString finalPath = QDir(badDir.path()).filePath(badSha.assetName);
        QFile oldFinal(finalPath);
        check(oldFinal.open(QIODevice::WriteOnly) && oldFinal.write("KEEP-ME") == 7,
              "create final file before sha failure");
        oldFinal.close();
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        bool done = false;
        QString err;
        updater.onFailed = [&](const QString &e, bool) {
            err = e;
            done = true;
        };
        updater.downloadUpdate(badSha, badDir.path());
        check(waitUntil([&]() { return done; }) &&
                  err.contains("SHA-256") &&
                  QFile(finalPath).exists() &&
                  QDir(badDir.path()).entryList(QDir::Files | QDir::Hidden | QDir::System) ==
                      QStringList{badSha.assetName} &&
                  [&]() {
                      QFile kept(finalPath);
                      return kept.open(QIODevice::ReadOnly) && kept.readAll() == "KEEP-ME";
                  }(),
              "sha mismatch keeps final file untouched");
    }

    // 6. Disallowed redirect blocked pre-flight (0 requests to reachable target) and cleans temp file.
    {
        QTemporaryDir redirDir;
        check(redirDir.isValid(), "redir dir");
        AppUpdateRelease redirRel = foundRelease;
        redirRel.assetUrl = srv.url("/redir-evil");
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        bool done = false;
        updater.onFailed = [&](const QString &, bool) { done = true; };
        updater.downloadUpdate(redirRel, redirDir.path());
        check(waitUntil([&]() { return done; }) &&
                  QDir(redirDir.path()).entryList(QDir::Files | QDir::Hidden | QDir::System).isEmpty(),
              "disallowed redirect blocked and leaves directory clean");

        // Reachable disallowed redirect target must never be contacted (pre-flight gate).
        srv.hits.clear();
        AppUpdateRelease reachRel = foundRelease;
        reachRel.assetUrl = srv.url("/redir-reachable-disallowed");
        bool reachDone = false;
        QString reachErr;
        updater.onFailed = [&](const QString &e, bool) {
            reachErr = e;
            reachDone = true;
        };
        updater.downloadUpdate(reachRel, redirDir.path());
        check(waitUntil([&]() { return reachDone; }) &&
                  reachErr.contains("Blocked unsafe redirect") &&
                  srv.hits.value("/disallowed-target", 0) == 0 &&
                  QDir(redirDir.path()).entryList(QDir::Files | QDir::Hidden | QDir::System).isEmpty(),
              "reachable disallowed redirect receives 0 requests");

        // Allowed 302 redirect (with HTML 302 body, like GitHub -> objects.githubusercontent.com)
        // must be explicitly approved and deliver the exact verified payload.
        bool allowedDone = false;
        QString allowedSaved;
        AppUpdateRelease allowedRel = foundRelease;
        allowedRel.assetUrl = srv.url("/redir-allowed");
        updater.onFailed = nullptr;
        updater.onDownloadVerified = [&](const QString &p) {
            allowedSaved = p;
            allowedDone = true;
        };
        updater.downloadUpdate(allowedRel, redirDir.path());
        check(waitUntil([&]() { return allowedDone; }) &&
                  QFile::exists(allowedSaved) &&
                  [&]() {
                      QFile f(allowedSaved);
                      return f.open(QIODevice::ReadOnly) && f.readAll() == goodPayload;
                  }(),
              "allowed 302 redirect with HTML body downloads verified payload");
    }

    // 7. Mid-download cancel cleans its temporary file and preserves the final file.
    {
        QTemporaryDir cancelDir;
        check(cancelDir.isValid(), "cancel dir");
        AppUpdateRelease slowRel = foundRelease;
        slowRel.assetName = QStringLiteral("Shatranj-1.6.2-slow.zip");
        slowRel.assetUrl = srv.url("/slow.zip");
        slowRel.assetSize = 262144;
        const QString finalPath = QDir(cancelDir.path()).filePath(slowRel.assetName);
        QFile oldFinal(finalPath);
        check(oldFinal.open(QIODevice::WriteOnly) && oldFinal.write("KEEP-ON-CANCEL") == 14,
              "create final file before cancellation");
        oldFinal.close();
        AppUpdater updater("1.6.1");
        updater.setAllowLocalhostForTest(true);
        bool gotChunk = false;
        bool callbackFired = false;
        QString unexpectedErr;
        updater.onDownloadProgress = [&](qint64 rec, qint64) {
            if (rec > 0) gotChunk = true;
        };
        updater.onFailed = [&](const QString &e, bool) {
            callbackFired = true;
            unexpectedErr = e;
        };
        updater.onDownloadVerified = [&](const QString &) { callbackFired = true; };
        updater.downloadUpdate(slowRel, cancelDir.path());
        const bool okChunk = waitUntil([&]() { return gotChunk || callbackFired; });
        if (!gotChunk) {
            std::fprintf(stderr, "slow chunk debug: callbackFired=%d err=%s\n",
                         callbackFired, unexpectedErr.toUtf8().constData());
        }
        check(okChunk && gotChunk, "received initial slow chunk");
        updater.cancel();
        QCoreApplication::processEvents();
        check(!updater.isBusy() &&
                  !callbackFired &&
                  QFile(finalPath).exists() &&
                  QDir(cancelDir.path()).entryList(QDir::Files | QDir::Hidden | QDir::System) ==
                      QStringList{slowRel.assetName},
              "mid-download cancel preserves final file and emits no callbacks");
        QFile kept(finalPath);
        check(kept.open(QIODevice::ReadOnly) && kept.readAll() == "KEEP-ON-CANCEL",
              "mid-download cancel leaves final contents untouched");
        bool retryDone = false;
        QString retryPath;
        updater.onDownloadVerified = [&](const QString &path) {
            retryPath = path;
            retryDone = true;
        };
        updater.downloadUpdate(foundRelease, cancelDir.path());
        check(waitUntil([&]() { return retryDone; }) &&
                  QFile::exists(retryPath),
              "same updater retries successfully after cancellation");
        QFile retryFile(retryPath);
        check(retryFile.open(QIODevice::ReadOnly) && retryFile.readAll() == goodPayload,
              "retry after cancellation writes verified contents");
    }

    // 8. Concurrent downloads to one destination use isolated temporary files.
    {
        QTemporaryDir concurrentDir;
        check(concurrentDir.isValid(), "concurrent download dir");
        AppUpdateRelease slowRel = foundRelease;
        slowRel.assetUrl = srv.url("/slow.zip");
        slowRel.assetSize = 262144;

        AppUpdater slow("1.6.1");
        AppUpdater fast("1.6.1");
        slow.setAllowLocalhostForTest(true);
        fast.setAllowLocalhostForTest(true);
        bool slowChunk = false;
        bool slowCallback = false;
        bool fastDone = false;
        slow.onDownloadProgress = [&](qint64 received, qint64) {
            if (received > 0) slowChunk = true;
        };
        slow.onFailed = [&](const QString &, bool) { slowCallback = true; };
        slow.onDownloadVerified = [&](const QString &) { slowCallback = true; };
        // Cancel while the second file is open, before it can commit.
        fast.onDownloadProgress = [&](qint64, qint64) { slow.cancel(); };
        fast.onDownloadVerified = [&](const QString &) { fastDone = true; };
        slow.downloadUpdate(slowRel, concurrentDir.path());
        check(waitUntil([&]() { return slowChunk; }),
              "first concurrent download receives data");
        fast.downloadUpdate(foundRelease, concurrentDir.path());
        check(waitUntil([&]() { return !fast.isBusy(); }) && fastDone,
              "second concurrent download completes");
        check(!slow.isBusy() && !slowCallback,
              "cancelling first concurrent download emits no callback");
        QFile fastFile(QDir(concurrentDir.path()).filePath(foundRelease.assetName));
        check(fastFile.open(QIODevice::ReadOnly) && fastFile.readAll() == goodPayload,
              "cancelling first download preserves second payload");
        check(QDir(concurrentDir.path()).entryList(QDir::Files | QDir::Hidden | QDir::System) ==
                  QStringList{foundRelease.assetName},
              "concurrent cancellation removes only its temporary file");
    }

    if (failures > 0) {
        return 1;
    }
    std::printf("app updater tests ok\n");
    return 0;
}
