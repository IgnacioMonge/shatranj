#include <QApplication>
#include <QUrl>

#include "main_window.h"
#include "ui_theme.h"
#include "window_chrome.h"

int main(int argc, char *argv[])
{
    // Let Qt register with the desktop portal during platform initialization.
    QApplication::setDesktopFileName(
        QStringLiteral("io.github.ignaciomonge.shatranj"));
    QApplication app(argc, argv);
    QApplication::setApplicationName("Shatranj");
    QApplication::setOrganizationName("Shatranj");
    UiTheme::apply(app);
    installWindowChrome(&app, QColor(QStringLiteral(SHZ_INK)),
                        QColor(QStringLiteral(SHZ_TEXT)));
    const QIcon appIcon = MainWindow::appIcon();
    QApplication::setWindowIcon(appIcon);

    MainWindow window;
    window.setWindowIcon(appIcon);
    window.showNormal();
    const QString localUpdateUrl =
        qEnvironmentVariable("SHATRANJ_UPDATE_LOCAL_URL").trimmed();
    if (!localUpdateUrl.isEmpty()) {
        window.configureLocalUpdateUrl(QUrl(localUpdateUrl));
    }
    if (!qEnvironmentVariableIsSet("SHATRANJ_DISABLE_UPDATE_CHECK")) {
        window.scheduleStartupUpdateCheck();
    }

    return app.exec();
}
