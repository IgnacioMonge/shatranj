#include "pc/client/stockfish_release.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>

#include <cstdio>

static int failures;

static void check(bool ok, const char *label)
{
    if (!ok) {
        std::printf("FAIL: %s\n", label);
        ++failures;
    }
}

static const char kRelease[] = R"({
  "tag_name": "sf_19",
  "assets": [
    {"name": "stockfish-linux-arm64-universal.tar.gz", "size": 80181250,
     "digest": null,
     "browser_download_url": "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-arm64-universal.tar.gz"},
    {"name": "stockfish-linux-x86-64-universal.tar.gz", "size": 81388977,
     "digest": "sha256:9DEFC0D4E55D49C65A6D042F3E571A39FCEA499ADE6DBE741B53B8C65E03611F",
     "browser_download_url": "https://objects.githubusercontent.com/official-stockfish/linux-x86-64.tar.gz"},
    {"name": "stockfish-windows-x86-64-universal.zip", "size": 81431614,
     "digest": "sha256:3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7",
     "browser_download_url": "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip"},
    {"name": "stockfish-macos-universal.tar.gz", "size": 82323876,
     "digest": "sha256:a1f0e3bcc5a6927a11fe6fc8e54a779754645f3c2bae2cf13420fd1957adaa77",
     "browser_download_url": "http://github.com/official-stockfish/macos.tar.gz"}
  ]
})";

static QByteArray releaseWithTag(const QString &tag)
{
    return QString::fromLatin1(kRelease)
        .replace(QStringLiteral("\"tag_name\": \"sf_19\""),
                 QStringLiteral("\"tag_name\": \"%1\"").arg(tag))
        .toUtf8();
}

static QByteArray releaseWithName(const QString &name)
{
    return QString::fromLatin1(kRelease)
        .replace(QStringLiteral("\"name\": \"stockfish-windows-x86-64-universal.zip\""),
                 QStringLiteral("\"name\": \"%1\"").arg(name))
        .toUtf8();
}

static QByteArray lastBinary;

// Recreates root/unpack holding a stockfish binary with content unique to this call.
static void makeUnpack(const QString &root)
{
    static int generation;
    QDir(root + "/unpack").removeRecursively();
    QDir(root).mkpath("unpack/stockfish");
    lastBinary = QByteArray("engine build ") + QByteArray::number(++generation);
    QFile file(root + "/unpack/stockfish/stockfish.exe");
    check(file.open(QIODevice::WriteOnly) && file.write(lastBinary) == lastBinary.size(),
          "write unpack fixture");
    file.close();
#ifndef Q_OS_WIN
    check(file.setPermissions(file.permissions() | QFileDevice::ExeOwner), "set fixture executable");
#endif
}

static bool hasNewBinary(const QString &dir)
{
    QFile file(StockfishRelease::findBinary(dir));
    return file.open(QIODevice::ReadOnly) && file.readAll() == lastBinary;
}

static QStringList onlyDirs(const QString &root)
{
    return QDir(root).entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
}

int main()
{
    using namespace StockfishRelease;

    check(platformPrefixes("windows", "x86_64", "x86_64") ==
              QStringList{"stockfish-windows-x86-64"},
          "windows x64 prefix");
    check(platformPrefixes("windows", "arm64", "x86_64") ==
              (QStringList{"stockfish-windows-arm64", "stockfish-windows-x86-64"}),
          "native CPU first, client build CPU as fallback");
    check(platformPrefixes("macos", "arm64", "arm64") ==
              QStringList{"stockfish-macos-universal"},
          "macOS universal build");

    StockfishAsset asset;
    check(pickAsset(kRelease, platformPrefixes("windows", "x86_64", "x86_64"), &asset) &&
              asset.tag == "sf_19" &&
              asset.name == "stockfish-windows-x86-64-universal.zip" &&
              asset.size == 81431614 &&
              asset.sha256 == "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7",
          "windows asset");
    check(pickAsset(kRelease, platformPrefixes("linux", "arm64", "x86_64"), &asset) &&
              asset.name == "stockfish-linux-x86-64-universal.tar.gz" &&
              asset.sha256.startsWith("9defc0"),
          "asset without digest is skipped; digest is lowercased");
    QByteArray badNative(kRelease);
    badNative.replace("\"digest\": null", "\"digest\": \"sha256:" + QByteArray(64, 'z') + '"');
    check(pickAsset(badNative, platformPrefixes("linux", "arm64", "x86_64"), &asset) &&
              asset.name == "stockfish-linux-x86-64-universal.tar.gz",
          "invalid native digest leaves the fallback build available");
    check(!pickAsset(kRelease, platformPrefixes("macos", "arm64", "arm64"), &asset),
          "non-HTTPS download is rejected");
    check(!pickAsset(kRelease, {"stockfish-linux-riscv64"}, &asset),
          "missing platform");
    check(!pickAsset("not json", {"stockfish-windows-x86-64"}, &asset),
          "malformed release JSON");

    QByteArray badHost(kRelease);
    badHost.replace("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip",
                    "https://evil.example/windows-x86-64.zip");
    check(!pickAsset(badHost, platformPrefixes("windows", "x86_64", "x86_64"), &asset),
          "untrusted HTTPS host is rejected");
    QByteArray lookalikeHost(kRelease);
    lookalikeHost.replace("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip",
                          "https://notgithub.com/windows-x86-64.zip");
    check(!pickAsset(lookalikeHost, platformPrefixes("windows", "x86_64", "x86_64"), &asset),
          "lookalike host is rejected");
    QByteArray bareUserContent(kRelease);
    bareUserContent.replace("https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip",
                            "https://githubusercontent.com/windows-x86-64.zip");
    check(!pickAsset(bareUserContent, platformPrefixes("windows", "x86_64", "x86_64"), &asset),
          "bare parent domain without subdomain is rejected");
    QByteArray zeroSize(kRelease);
    zeroSize.replace("81431614", "0");
    check(!pickAsset(zeroSize, platformPrefixes("windows", "x86_64", "x86_64"), &asset),
          "zero asset size is rejected");
    QByteArray oversized(kRelease);
    oversized.replace("81431614", "268435457");
    check(!pickAsset(oversized, platformPrefixes("windows", "x86_64", "x86_64"), &asset),
          "oversized asset (>256 MiB) is rejected");

    const QStringList prefixes = platformPrefixes("windows", "x86_64", "x86_64");
    check(pickAsset(releaseWithTag("sf_20"), prefixes, &asset) && asset.tag == "sf_20",
          "release variant helper keeps a valid release");
    check(!pickAsset(releaseWithTag("../x"), prefixes, &asset), "reject path tag");
    check(!pickAsset(releaseWithTag("unpack"), prefixes, &asset), "reject reserved tag");
    check(!pickAsset(releaseWithTag("replaced"), prefixes, &asset),
          "reject reserved replaced tag");
    check(!pickAsset(releaseWithTag("Replaced"), prefixes, &asset) &&
              !pickAsset(releaseWithTag("UNPACK"), prefixes, &asset),
          "reject reserved tags in any case");
    check(!pickAsset(releaseWithTag("sf_19."), prefixes, &asset),
          "reject trailing-dot tag");
    check(!pickAsset(releaseWithTag(""), prefixes, &asset), "reject empty tag");
    check(!pickAsset(releaseWithName("stockfish-windows-x86-64/../a.zip"), prefixes, &asset),
          "reject path asset name");
    check(safePathComponent("sf_19") && !safePathComponent(QStringLiteral("sf_19") + QChar(0x0a)),
          "trailing newline is not a safe name");

    {
        QTemporaryDir engines;
        const QString root = engines.path();
        QDir(root).mkpath("sf_19/stockfish");
        QFile old(root + "/sf_19/stockfish/stockfish.exe");
        check(old.open(QIODevice::WriteOnly) && old.write("old engine") == 10,
              "write old engine");
        old.close();

        makeUnpack(root);
        check(adoptUnpacked(root, root + "/unpack", "sf_20") &&
                  onlyDirs(root) == QStringList{"sf_20"},
              "new release replaces old");
        makeUnpack(root);
        check(adoptUnpacked(root, root + "/unpack", "sf_20") &&
                  hasNewBinary(root + "/sf_20") && onlyDirs(root) == QStringList{"sf_20"},
              "same tag reinstall");

        QDir(root).mkpath("replaced");
        QFile stale(root + "/replaced/leftover.txt");
        check(stale.open(QIODevice::WriteOnly) && stale.write("x") == 1,
              "write stale replaced");
        stale.close();
        makeUnpack(root);
        check(adoptUnpacked(root, root + "/unpack", "sf_20") &&
                  hasNewBinary(root + "/sf_20") && onlyDirs(root) == QStringList{"sf_20"},
              "stale replaced is cleared");

        QFile blocker(root + "/sf_21");
        check(blocker.open(QIODevice::WriteOnly) && blocker.write("x") == 1,
              "write blocking file");
        blocker.close();
        makeUnpack(root);
        check(!adoptUnpacked(root, root + "/unpack", "sf_21") &&
                  QDir(root + "/sf_20").exists() && QFileInfo(root + "/sf_21").isFile(),
              "failed rename keeps old engine");
        check(!adoptUnpacked(root, root + "/unpack", "../x") &&
                  QDir(root + "/sf_20").exists(),
              "invalid tag touches nothing");
    }

    check(pickPinned(platformPrefixes("windows", "x86_64", "x86_64"), &asset) &&
              asset.tag == "sf_19" &&
              asset.name == "stockfish-windows-x86-64-universal.zip" &&
              asset.url == QUrl("https://github.com/official-stockfish/Stockfish/releases/"
                                "download/sf_19/stockfish-windows-x86-64-universal.zip") &&
              asset.size == 81431614 &&
              asset.sha256 == "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7",
          "pinned windows asset when the API refuses the query");
    check(pickPinned(platformPrefixes("macos", "arm64", "arm64"), &asset) &&
              asset.name == "stockfish-macos-universal.tar.gz" &&
              asset.sha256.startsWith("a1f0e3"),
          "pinned macOS asset");
    check(pickPinned(platformPrefixes("linux", "riscv64", "x86_64"), &asset) &&
              asset.name == "stockfish-linux-riscv64-universal.tar.gz",
          "pinned native linux asset first");
    check(!pickPinned({"stockfish-haiku-x86-64"}, &asset), "pinned missing platform");

    QTemporaryDir dir;
    QDir(dir.path()).mkpath("stockfish/wiki");
    const auto writeFile = [&](const QString &name, int size, bool executable = false) {
        QFile file(dir.path() + "/" + name);
        check(file.open(QIODevice::WriteOnly) && file.write(QByteArray(size, 'x')) == size,
              "write fixture");
        file.close();
#ifndef Q_OS_WIN
        if (executable) {
            check(file.setPermissions(file.permissions() | QFileDevice::ExeOwner), "set fixture executable");
        }
#endif
    };
    writeFile("stockfish/Copying.txt", 100);
    writeFile("stockfish/wiki/Home.md", 50);
    writeFile("stockfish/stockfish-windows-x86-64-universal.exe", 1000, true);
    writeFile("stockfish/stockfish.txt", 1200);
    writeFile("stockfish-windows-x86-64-universal.zip", 1600);
    check(findBinary(dir.path()).endsWith("stockfish/stockfish-windows-x86-64-universal.exe"),
          "archives and documentation cannot shadow the executable");
    check(findBinary(dir.path() + "/missing").isEmpty(), "missing directory");
    QDir(dir.path()).mkpath("unpack");
    QDir(dir.path()).mkpath("replaced");
    writeFile("unpack/stockfish.exe", 2000, true);
    writeFile("replaced/stockfish.exe", 3000, true);
    check(findInstalledBinary(dir.path()).endsWith("stockfish/stockfish-windows-x86-64-universal.exe"),
          "engine selection ignores installation work directories");

    if (failures != 0) {
        return 1;
    }
    std::printf("stockfish release tests ok\n");
    return 0;
}
