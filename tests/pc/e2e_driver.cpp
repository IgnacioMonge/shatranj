// Headless driver for end-to-end runs: the production MainWindow on the
// offscreen platform, settings in a private INI directory, commands as JSON
// lines on stdin, one JSON reply line per command on stdout. No window, no
// keyboard focus and no registry access. Ops (driven by tools/e2e/desktop.py):
// ping, texts, enabled, invoke, select, toggle, value, type, range, click,
// plus state, modal, log, widgets, key, grab and quit.
#include "pc/client/chess_helpers.h"
#include "pc/client/main_window.h"
#include "pc/client/ui_theme.h"
#include "common/chess/legal.h"

#include <QAbstractButton>
#include <QAbstractSpinBox>
#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QDir>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeyEvent>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QPointer>
#include <QRadioButton>
#include <QSettings>
#include <QSpinBox>
#include <QTextEdit>
#include <QTimer>

#include <cstdio>
#include <iostream>
#include <string>
#include <thread>

namespace {

QString plain(QString text)
{
    return text.remove(QLatin1Char('&')).trimmed();
}

bool shown(const QWidget *widget)
{
    return widget != nullptr && widget->isVisibleTo(widget->window()) &&
           widget->window()->isVisible();
}

QString widgetName(const QWidget *widget)
{
    if (!widget->accessibleName().isEmpty()) return widget->accessibleName();
    if (const auto *button = qobject_cast<const QAbstractButton *>(widget)) {
        return plain(button->text());
    }
    return widget->objectName();
}

bool typeMatches(const QWidget *widget, const QString &type)
{
    if (type.isEmpty()) return true;
    if (type == QLatin1String("Button")) {
        return qobject_cast<const QAbstractButton *>(widget) != nullptr &&
               qobject_cast<const QCheckBox *>(widget) == nullptr &&
               qobject_cast<const QRadioButton *>(widget) == nullptr;
    }
    if (type == QLatin1String("CheckBox")) {
        const auto *button = qobject_cast<const QAbstractButton *>(widget);
        return button != nullptr && button->isCheckable() &&
               qobject_cast<const QRadioButton *>(widget) == nullptr;
    }
    if (type == QLatin1String("RadioButton")) return qobject_cast<const QRadioButton *>(widget);
    if (type == QLatin1String("Edit")) {
        return qobject_cast<const QLineEdit *>(widget) ||
               qobject_cast<const QTextEdit *>(widget) ||
               qobject_cast<const QPlainTextEdit *>(widget);
    }
    if (type == QLatin1String("Spinner")) return qobject_cast<const QAbstractSpinBox *>(widget);
    if (type == QLatin1String("ComboBox")) return qobject_cast<const QComboBox *>(widget);
    if (type == QLatin1String("Text")) return qobject_cast<const QLabel *>(widget);
    return false;
}

// Modal dialogs first, so a prompt's "Yes" wins over a main-window button.
QList<QWidget *> windowsInOrder()
{
    QList<QWidget *> windows;
    if (QWidget *modal = QApplication::activeModalWidget()) windows.append(modal);
    for (QWidget *top : QApplication::topLevelWidgets()) {
        if (top->isVisible() && !windows.contains(top)) windows.append(top);
    }
    return windows;
}

QWidget *findWidget(const QString &type, const QString &name)
{
    for (QWidget *top : windowsInOrder()) {
        QList<QWidget *> all = top->findChildren<QWidget *>();
        all.prepend(top);
        for (QWidget *widget : all) {
            if (shown(widget) && typeMatches(widget, type) && widgetName(widget) == name) {
                return widget;
            }
        }
    }
    return nullptr;
}

QString editText(QWidget *widget)
{
    if (auto *line = qobject_cast<QLineEdit *>(widget)) return line->text();
    if (auto *text = qobject_cast<QTextEdit *>(widget)) return text->toPlainText();
    if (auto *text = qobject_cast<QPlainTextEdit *>(widget)) return text->toPlainText();
    return QString();
}

void setEditText(QWidget *widget, const QString &value)
{
    if (auto *line = qobject_cast<QLineEdit *>(widget)) {
        line->setFocus();
        line->setText(value);
        // A user's typing also emits textEdited; some views listen to it.
        emit line->textEdited(value);
    } else if (auto *text = qobject_cast<QTextEdit *>(widget)) {
        text->setPlainText(value);
    } else if (auto *text = qobject_cast<QPlainTextEdit *>(widget)) {
        text->setPlainText(value);
    }
}

// Reply first, click after: a click that opens a modal dialog runs exec()
// and would hold this command's reply until the dialog closes.
void clickLater(QAbstractButton *button)
{
    QPointer<QAbstractButton> guard(button);
    QTimer::singleShot(0, button, [guard]() {
        if (guard) guard->click();
    });
}

QJsonObject fail(const QString &message)
{
    return QJsonObject{{"ok", false}, {"error", message}};
}

QJsonObject boardState()
{
    CompactRulesState rules = {};
    if (netchesszx_rules_save(&rules, sizeof(rules)) != 0) return fail("rules_save failed");
    char cells[64];
    ChessHelpers::asciiBoardFromCompact(rules.board, cells);
    return QJsonObject{
        {"ok", true},
        {"cells", QString::fromLatin1(cells, 64)},
        {"fen", ChessHelpers::fenFromCompact(rules, 1)},
        {"side", rules.side},
    };
}

class Driver {
public:
    explicit Driver(MainWindow *window) : window_(window) {}

    QJsonObject run(const QJsonObject &request)
    {
        const QString op = request.value("op").toString();
        const QString type = request.value("type").toString();
        const QString name = request.value("name").toString();
        if (op == QLatin1String("ping")) {
            const QWidget *main = mainWindow();
            return QJsonObject{{"ok", true},
                               {"title", main ? main->windowTitle() : QString()}};
        }
        if (op == QLatin1String("texts")) return texts();
        if (op == QLatin1String("state")) {
            QJsonObject state = boardState();
            state.insert("turn", window_->testTurnLabelText());
            state.insert("status", window_->testStatusContextText());
            state.insert("chat", window_->testChatLogText());
            state.insert("draft", window_->testChatDraft());
            state.insert("ready", window_->testSessionReady());
            return state;
        }
        if (op == QLatin1String("log")) {
            window_->testShowLog();
            return QJsonObject{{"ok", true}, {"value", window_->testLogText()}};
        }
        if (op == QLatin1String("modal")) {
            QWidget *modal = QApplication::activeModalWidget();
            if (modal == nullptr) return QJsonObject{{"ok", true}, {"open", false}};
            QJsonArray buttons;
            for (auto *button : modal->findChildren<QAbstractButton *>()) {
                if (shown(button)) buttons.append(widgetName(button));
            }
            QString text;
            if (auto *box = qobject_cast<QMessageBox *>(modal)) text = box->text();
            return QJsonObject{{"ok", true}, {"open", true},
                               {"title", modal->windowTitle()},
                               {"text", text}, {"buttons", buttons}};
        }
        if (op == QLatin1String("click")) {
            for (QWidget *top : windowsInOrder()) {
                for (auto *button : top->findChildren<QAbstractButton *>()) {
                    if (shown(button) && button->isEnabled() && widgetName(button) == name) {
                        clickLater(button);
                        return QJsonObject{{"ok", true}};
                    }
                }
            }
            return fail("missing Button " + name);
        }
        if (op == QLatin1String("widgets")) {
            // Discovery aid: every visible named control, modal first.
            QJsonArray items;
            for (QWidget *top : windowsInOrder()) {
                for (QWidget *widget : top->findChildren<QWidget *>()) {
                    const QString wname = widgetName(widget);
                    if (!shown(widget) || wname.isEmpty()) continue;
                    items.append(QJsonObject{{"class", widget->metaObject()->className()},
                                             {"name", wname},
                                             {"enabled", widget->isEnabled()},
                                             {"window", top->windowTitle()}});
                }
            }
            return QJsonObject{{"ok", true}, {"widgets", items}};
        }
        if (op == QLatin1String("key")) {
            // A key press to the focused widget (or the named one).
            QWidget *target = name.isEmpty() ? QApplication::focusWidget()
                                             : findWidget(type, name);
            if (target == nullptr) target = QApplication::activeModalWidget();
            if (target == nullptr) return fail("no widget for key");
            const int code = request.value("key").toInt();
            const auto mods = Qt::KeyboardModifiers(request.value("modifiers").toInt());
            const QString text = request.value("text").toString();
            QKeyEvent press(QEvent::KeyPress, code, mods, text);
            QKeyEvent release(QEvent::KeyRelease, code, mods, text);
            QApplication::sendEvent(target, &press);
            QApplication::sendEvent(target, &release);
            return QJsonObject{{"ok", true}, {"target", widgetName(target)}};
        }
        if (op == QLatin1String("grab")) {
            QWidget *target = QApplication::activeModalWidget();
            if (target == nullptr) target = mainWindow();
            if (target == nullptr) return fail("nothing to grab");
            const QString path = request.value("path").toString();
            return target->grab().save(path) ? QJsonObject{{"ok", true}}
                                             : fail("grab failed " + path);
        }
        if (op == QLatin1String("quit")) {
            QTimer::singleShot(0, qApp, &QCoreApplication::quit);
            return QJsonObject{{"ok", true}};
        }

        QWidget *widget = findWidget(type, name);
        if (widget == nullptr) return fail("missing " + type + " " + name);
        if (op == QLatin1String("enabled")) {
            return QJsonObject{{"ok", true}, {"enabled", widget->isEnabled()}};
        }
        if (op == QLatin1String("invoke")) {
            auto *button = qobject_cast<QAbstractButton *>(widget);
            if (button == nullptr) return fail(name + " is not a button");
            if (!button->isEnabled()) return fail(name + " is disabled");
            clickLater(button);
            return QJsonObject{{"ok", true}};
        }
        if (op == QLatin1String("select") || op == QLatin1String("toggle")) {
            auto *button = qobject_cast<QAbstractButton *>(widget);
            if (button == nullptr) return fail(name + " is not checkable");
            const bool want = op == QLatin1String("select") ? true
                              : request.value("off").toBool() ? false
                              : request.contains("on") ? request.value("on").toBool()
                                                      : !button->isChecked();
            // click() emits clicked(), which is what the client listens to.
            if (button->isChecked() != want && button->isEnabled()) button->click();
            return QJsonObject{{"ok", true}, {"selected", button->isChecked()},
                               {"state", button->isChecked() ? "On" : "Off"}};
        }
        if (op == QLatin1String("value") || op == QLatin1String("type")) {
            if (auto *combo = qobject_cast<QComboBox *>(widget)) {
                if (request.contains("value")) {
                    const int index = combo->findText(request.value("value").toString());
                    if (index < 0) return fail("no item " + request.value("value").toString());
                    combo->setCurrentIndex(index);
                }
                return QJsonObject{{"ok", true}, {"value", combo->currentText()}};
            }
            if (request.contains("value")) {
                if (!widget->isEnabled()) return fail(name + " is read-only");
                setEditText(widget, request.value("value").toString());
            }
            return QJsonObject{{"ok", true}, {"value", editText(widget)}};
        }
        if (op == QLatin1String("range")) {
            auto *spin = qobject_cast<QSpinBox *>(widget);
            if (spin == nullptr) return fail(name + " is not a spin box");
            if (request.contains("value")) spin->setValue(request.value("value").toInt());
            return QJsonObject{{"ok", true}, {"value", spin->value()}};
        }
        return fail("unknown op " + op);
    }

private:
    QWidget *mainWindow() const
    {
        for (QWidget *top : QApplication::topLevelWidgets()) {
            if (top->isVisible() && top->windowTitle().startsWith(QLatin1String("Shatranj"))) {
                return top;
            }
        }
        return nullptr;
    }

    QJsonObject texts() const
    {
        QJsonArray names;
        for (QWidget *top : windowsInOrder()) {
            for (auto *label : top->findChildren<QLabel *>()) {
                if (!shown(label)) continue;
                const QString text = label->accessibleName().isEmpty()
                                         ? label->text() : label->accessibleName();
                if (!text.trimmed().isEmpty()) names.append(text);
            }
        }
        return QJsonObject{{"ok", true}, {"names", names}};
    }

    MainWindow *window_;
};

void reply(const QJsonObject &object)
{
    const QByteArray line = QJsonDocument(object).toJson(QJsonDocument::Compact);
    std::fwrite(line.constData(), 1, static_cast<size_t>(line.size()), stdout);
    std::fputc('\n', stdout);
    std::fflush(stdout);
}

} // namespace

int main(int argc, char **argv)
{
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "offscreen");
    QApplication app(argc, argv);
    QApplication::setApplicationName("Shatranj");
    QApplication::setOrganizationName("Shatranj");
    UiTheme::apply(app);

    QString settingsDir;
    QString savesDir;
    bool selfTest = false;
    const QStringList args = QCoreApplication::arguments();
    for (int i = 1; i < args.size(); ++i) {
        if (args[i] == QLatin1String("--settings") && i + 1 < args.size()) settingsDir = args[++i];
        else if (args[i] == QLatin1String("--saves") && i + 1 < args.size()) savesDir = args[++i];
        else if (args[i] == QLatin1String("--self-test")) selfTest = true;
    }
    if (settingsDir.isEmpty()) settingsDir = QDir::temp().filePath("shatranj-e2e-settings");
    // Never the user's registry: every QSettings() below lands in this INI.
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, settingsDir);

    MainWindow window;
    if (!savesDir.isEmpty()) window.testSetSavesDirectory(savesDir);
    window.showNormal();
    Driver driver(&window);

    if (selfTest) {
        const QJsonObject ping = driver.run(QJsonObject{{"op", "ping"}});
        const QJsonObject state = driver.run(QJsonObject{{"op", "state"}});
        const bool ok = ping.value("title").toString().startsWith("Shatranj") &&
                        state.value("cells").toString().size() == 64;
        std::fprintf(ok ? stdout : stderr, "%s\n", ok ? "e2e driver ok" : "e2e driver FAIL");
        return ok ? 0 : 1;
    }

    // stdin blocks, so a reader thread posts each line to the GUI thread.
    // Posted calls also run inside a modal dialog's nested event loop.
    std::thread reader([&app, &driver]() {
        std::string line;
        while (std::getline(std::cin, line)) {
            const QByteArray bytes = QByteArray::fromStdString(line);
            QMetaObject::invokeMethod(&app, [bytes, &driver]() {
                QJsonParseError error{};
                const QJsonDocument doc = QJsonDocument::fromJson(bytes, &error);
                reply(doc.isObject() ? driver.run(doc.object())
                                     : fail("bad json: " + error.errorString()));
            }, Qt::QueuedConnection);
        }
        QMetaObject::invokeMethod(&app, &QCoreApplication::quit, Qt::QueuedConnection);
    });
    reader.detach();
    return app.exec();
}
