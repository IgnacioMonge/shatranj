#include "check.h"
#include "pc/client/app_update_release.h"

#include <QByteArray>
#include <QString>
#include <QUrl>

#include <cstdio>

namespace {

const char kDigest64[] =
    "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789ABCDEF";

QByteArray makeReleaseJson(const char *tag,
                           const char *htmlUrl = "https://github.com/IgnacioMonge/shatranj/releases/tag/v1.6.2",
                           const char *winDigest = kDigest64,
                           const char *winUrl = "https://github.com/IgnacioMonge/shatranj/releases/download/v1.6.2/Shatranj-1.6.2-Windows-x86_64.zip",
                           qint64 winSize = 1234567,
                           bool draft = false,
                           bool prerelease = false)
{
    const QString json = QStringLiteral(
        "{\n"
        "  \"tag_name\": \"%1\",\n"
        "  \"html_url\": \"%2\",\n"
        "  \"draft\": %3,\n"
        "  \"prerelease\": %4,\n"
        "  \"assets\": [\n"
        "    {\"name\": \"Shatranj-1.6.2-Windows-x86_64.zip\", \"size\": %5, "
        "\"digest\": %6, \"browser_download_url\": \"%7\"},\n"
        "    {\"name\": \"Shatranj-1.6.2-Linux-x86_64.AppImage\", \"size\": 2234567, "
        "\"digest\": \"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\", "
        "\"browser_download_url\": \"https://objects.githubusercontent.com/shatranj/Shatranj-1.6.2-Linux-x86_64.AppImage\"},\n"
        "    {\"name\": \"Shatranj-1.6.2-macOS-arm64.zip\", \"size\": 3234567, "
        "\"digest\": \"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\", "
        "\"browser_download_url\": \"https://github.com/IgnacioMonge/shatranj/releases/download/v1.6.2/Shatranj-1.6.2-macOS-arm64.zip\"},\n"
        "    {\"name\": \"Shatranj-1.6.2-macOS-x86_64.zip\", \"size\": 4234567, "
        "\"digest\": \"sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc\", "
        "\"browser_download_url\": \"https://github.com/IgnacioMonge/shatranj/releases/download/v1.6.2/Shatranj-1.6.2-macOS-x86_64.zip\"}\n"
        "  ]\n"
        "}")
                             .arg(QString::fromUtf8(tag),
                                  QString::fromUtf8(htmlUrl),
                                  draft ? QStringLiteral("true") : QStringLiteral("false"),
                                  prerelease ? QStringLiteral("true") : QStringLiteral("false"))
                             .arg(winSize)
                             .arg(winDigest == nullptr
                                      ? QStringLiteral("null")
                                      : QStringLiteral("\"%1\"").arg(QString::fromUtf8(winDigest)),
                                  QString::fromUtf8(winUrl));
    return json.toUtf8();
}

} // namespace

int main()
{
    using namespace AppUpdate;

    // Platform suffix selection
    check(platformAssetSuffixes("windows", "x86_64", "x86_64") ==
              QStringList{"-Windows-x86_64.zip"},
          "windows x64 suffix");
    check(platformAssetSuffixes("windows", "arm64", "x86_64") ==
              QStringList{"-Windows-x86_64.zip"},
          "windows arm64 running x64 build suffix");
    check(platformAssetSuffixes("linux", "x86_64", "x86_64") ==
              QStringList{"-Linux-x86_64.AppImage"},
          "linux x64 appimage suffix");
    check(platformAssetSuffixes("macos", "arm64", "x86_64") ==
              (QStringList{"-macOS-arm64.zip", "-macOS-x86_64.zip"}),
          "macos arm64 prefers arm64 then x86_64");
    check(platformAssetSuffixes("macos", "x86_64", "x86_64") ==
              QStringList{"-macOS-x86_64.zip"},
          "macos intel deduplicated");

    // URL allowlist rejections
    check(isAllowedUrl(QUrl("https://api.github.com/repos/IgnacioMonge/shatranj/releases/latest"), true),
          "api github allowed when allowApi=true");
    check(!isAllowedUrl(QUrl("https://api.github.com/repos/IgnacioMonge/shatranj/releases/latest"), false),
          "api github rejected for asset download");
    check(isAllowedUrl(QUrl("https://release-assets.githubusercontent.com/abc"), false),
          "subdomain of githubusercontent allowed");
    check(!isAllowedUrl(QUrl("http://github.com/IgnacioMonge/shatranj"), true),
          "http rejected by default");
    check(!isAllowedUrl(QUrl("https://evil.example/file.zip"), true),
          "untrusted host rejected");
    check(!isAllowedUrl(QUrl("https://notgithub.com/file.zip"), false),
          "lookalike host rejected");
    check(!isAllowedUrl(QUrl("https://githubusercontent.com/file.zip"), false),
          "bare parent domain rejected");
    check(!isAllowedUrl(QUrl("https://user:pass@github.com/file.zip"), true),
          "userinfo rejected");
    check(isAllowedUrl(QUrl("http://127.0.0.1:8080/latest"), true, true),
          "localhost allowed only when allowLocalhost=true");

    // Safe asset names
    check(safeAssetName("Shatranj-1.6.2-Windows-x86_64.zip"), "valid zip asset name");
    check(!safeAssetName("../Shatranj.zip"), "reject parent traversal");
    check(!safeAssetName("Shatranj..zip"), "reject double dot");
    check(!safeAssetName("Shatranj.zip."), "reject trailing dot");
    check(!safeAssetName("bad\nname.zip"), "reject newline");

    // Version comparison + asset match
    AppUpdateRelease rel;
    const QByteArray relJson = makeReleaseJson("v1.6.2");
    check(parseLatestRelease(relJson, "1.6.1",
                             platformAssetSuffixes("windows", "x86_64", "x86_64"), &rel) ==
              ParseResult::UpdateAvailable &&
              rel.version == "1.6.2" && rel.tag == "v1.6.2" && rel.canDownload &&
              rel.assetName == "Shatranj-1.6.2-Windows-x86_64.zip" &&
              rel.assetSize == 1234567 &&
              rel.assetSha256 ==
                  "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
          "1.6.1 updates to v1.6.2 with lowercased sha256");

    check(parseLatestRelease(makeReleaseJson("1.6.2"), "1.6.2-dev001",
                             platformAssetSuffixes("linux", "x86_64", "x86_64"), &rel) ==
              ParseResult::UpdateAvailable &&
              rel.canDownload && rel.assetName == "Shatranj-1.6.2-Linux-x86_64.AppImage",
          "dev version updates to matching release");

    check(parseLatestRelease(makeReleaseJson("v1.6.2"), "1.6.2",
                             platformAssetSuffixes("windows", "x86_64", "x86_64"), &rel) ==
              ParseResult::UpToDate,
          "same version is up to date");

    check(parseLatestRelease(makeReleaseJson("v1.6.1"), "1.6.2",
                             platformAssetSuffixes("windows", "x86_64", "x86_64"), &rel) ==
              ParseResult::UpToDate,
          "older remote is up to date");

    check(parseLatestRelease(makeReleaseJson("1.6.3-dev001"), "1.6.2",
                             platformAssetSuffixes("windows", "x86_64", "x86_64"), &rel) ==
              ParseResult::Invalid,
          "remote dev release rejected");

    check(parseLatestRelease(makeReleaseJson("v1.6.3", "https://github.com/IgnacioMonge/shatranj/releases",
                                             kDigest64, "https://github.com/x.zip", 10, true, false),
                             "1.6.2", {"-Windows-x86_64.zip"}, &rel) == ParseResult::UpToDate,
          "draft release skipped");

    check(parseLatestRelease(makeReleaseJson("v1.6.3", "https://github.com/IgnacioMonge/shatranj/releases",
                                             kDigest64, "https://github.com/x.zip", 10, false, true),
                             "1.6.2", {"-Windows-x86_64.zip"}, &rel) == ParseResult::UpToDate,
          "prerelease skipped");

    // Missing digest -> UpdateAvailable with canDownload == false
    rel = {};
    check(parseLatestRelease(makeReleaseJson("v1.6.2", "https://evil.example/tag", nullptr),
                             "1.6.1", platformAssetSuffixes("windows", "x86_64", "x86_64"), &rel) ==
              ParseResult::UpdateAvailable &&
              !rel.canDownload &&
              rel.releaseUrl == QUrl(QString::fromLatin1(kReleasesPageUrl)),
          "missing digest disables direct download and sanitizes bad html_url");

    // Unsupported platform -> UpdateAvailable with canDownload == false
    rel = {};
    check(parseLatestRelease(relJson, "1.6.1", QStringList(), &rel) ==
              ParseResult::UpdateAvailable &&
              !rel.canDownload,
          "unsupported platform leaves release page fallback");

    if (failures > 0) {
        return 1;
    }
    std::printf("app update release tests ok\n");
    return 0;
}
