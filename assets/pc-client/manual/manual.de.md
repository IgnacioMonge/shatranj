# Shatranj-Handbuch

Mit Shatranj spielst du über das Netzwerk Schach. Dein Gegenüber kann einen Computer, ZX Spectrum, ZX Spectrum Next oder SpectraNext mit Shatranj verwenden. Im lokalen Netz steht Direct zur Verfügung, im Internet MQTT.

## Erste Schritte

1. Vereinbare mit deinem Gegner **Direct** im selben Netzwerk oder **MQTT** über das Internet.
2. Einer von euch ist Gastgeber (**Host**), der andere Gast (**Guest**). Der Gastgeber wählt die Farben und startet jede Partie.
3. Stelle in der ersten Zeile die Verbindung und in der zweiten deine Rolle ein. Klicke auf **Connect**.
4. Sobald beide verbunden sind, wählt der Gastgeber **Start Game**.

Unter **Preferences** (Zahnrad, Strg+, oder Cmd+,) stellst du deinen Namen, das Brett, die Figuren und Stockfish ein. **?** oder F1 öffnet dieses Handbuch. Oben kannst du die Sprache wechseln.

## Verbindung herstellen

### Direct im lokalen Netz

- **Host**: Wähle `Direct` und `Host`. Gib dem Gast die angezeigte lokale IP-Adresse und den Port (standardmäßig 5000). Klicke auf **Connect**. Bei `LISTENING` wartet dein Client auf den Gast.
- **Guest**: Wähle `Direct` und `Guest`, gib IP-Adresse und Port des Gastgebers ein und klicke auf **Connect**. Zuletzt verwendete Adressen stehen in der Liste neben dem Eingabefeld.

### MQTT über das Internet

- Beide Spieler wählen `MQTT` und denselben Raum. Der Code besteht aus `N`, einem Serverbuchstaben und vier Hexadezimalziffern, etwa `NC1A2B`. Auf Port 1883 stehen `C` für `broker.hivemq.com`, `D` für `test.mosquitto.org` und `E` für `broker.emqx.io`.
- Ist ein Server ausgefallen, wählt der Gastgeber im Feld **HOST** einen anderen und gibt den neuen Raumcode weiter. Beim Gast legt die Eingabe des Codes den Server fest.
- Einer wählt **Host**, der andere **Guest**.

Sobald dein Gegner bereit ist, zeigt die untere Leiste dessen Gerät an: `VS ZX`, `VS NXT`, `VS SPCX`, `VS PC`, `VS MAC` oder `VS LNX`. Mit **Disconnect** trennst du die Verbindung.

### MATCH auf dem SpectraNext

Seit Shatranj 1.4 können sich zwei SpectraNext-Module mit Firmware ab 1.2 über deren MATCH-Dienst finden. Für eine Partie zwischen Desktop und SpectraNext wählt ihr auf beiden Geräten Direct oder MQTT.

## Spielen

- Wenn du am Zug bist, klicke auf eine Figur und dann auf das Zielfeld. Bei eingeschalteten Hinweisen sind legale Ziele markiert. Du kannst einen Zug auch ins Nachrichtenfeld eingeben, etwa `e2e4` oder `e7e8q` für die Umwandlung in eine Dame.
- Erreicht ein Bauer per Mausklick die letzte Reihe, erscheinen neben dem Ziel vier Figuren. Klicke auf eine, um den Zug zu senden. Mit **Q/R/B/N** oder den Pfeiltasten siehst du die Auswahl auf dem Zielfeld, mit **Enter** bestätigst du sie. **Esc** oder die Schließen-Schaltfläche bricht ab. Die Empfangsbestätigung des Gegners schließt den Zug ab.
- Eine Chatnachricht hat höchstens 42 Zeichen. Enter sendet die Zeile.
- Auch diese Befehle gehören ins Nachrichtenfeld:

  ```text
  /draw          Remis anbieten
  /resign        aufgeben
  /takeback      Rücknahme des letzten Zugs erbitten
  /save [Name]   Stellung auf diesem Computer speichern
  /load [Name]   gespeicherte Stellung zum Weiterspielen vorschlagen
  ```

- Unter dem Nachrichtenfeld kannst du eine Zugrücknahme, einen Neustart oder Remis anfragen.
- Die Uhren zeigen die Dauer der Partie und die Zeit des laufenden Zugs.
- Die Schaltfläche mit dem Balkendiagramm blendet die Statistik über dem Brett ein und wieder aus.
- Nach einer Partie kann der Gastgeber **Restart Game** wählen. Der Gast muss zustimmen. Lehnt er ab, endet die Sitzung für beide.

## Speichern und Laden

Bei Zugrücknahme, Remis, Neustart und Laden hat dein Gegner **60 Sekunden** Zeit für Y oder N. Ohne Antwort läuft die Anfrage auf beiden Seiten ab. Die Verbindung bleibt auch dann bestehen, wenn die Rücknahme der Anfrage unterwegs verloren geht. Überschneiden sich Zustimmung und Rücknahme, gleicht Shatranj beide Stellungen vor dem nächsten Zug ab. Beim Laden gilt das Zeitlimit für die Zustimmung vor der Übertragung. Bei älteren Clients muss der Gegner eine stehen gebliebene Anfrage gegebenenfalls selbst schließen.

- `/save` oder die Speicherschaltfläche belegt den ersten freien Platz. `/save Name` schreibt `Name.stj` und fragt vor dem Überschreiben nach. Du findest die Dateien in `Documents/Shatranj/Saves`.
- `/load Name` oder die Ladeschaltfläche schlägt dem Gegner die Stellung vor. Er muss zustimmen und der Gastgeber dieselbe Farbe spielen wie im Spielstand. Auch vom Spectrum kopierte `.stj`-Dateien lassen sich laden.
- Die Statistik beginnt bei der geladenen Stellung neu.

### PGN importieren und eine Partie nachspielen

Trenne die Verbindung und öffne über **Review** eine `.pgn`- oder `.stj`-Datei. Mit **First**, **Previous**, **Next** und **Last** sowie den Pfeiltasten links/rechts und Pos1/Ende navigierst du durch die Stellungen. Schließe das Fenster, um zurückzukehren. Beim Nachspielen wird die Datei nur gelesen und kein Zug an einen Gegner gesendet.

Eine PGN-Datei darf eine reguläre Schachpartie aus der Anfangsstellung enthalten. Jeder Zug wird geprüft. Kommentare und Varianten werden übersprungen. FEN-Startstellungen und Dateien mit mehreren Partien werden abgewiesen. Die Grenzen liegen bei 1 MiB und 32.767 Halbzügen. Ein vollständiges STJ1- oder STJ2-Protokoll des Spectrum enthält die Zugfolge. STJ2 kann dazu Namen, Ergebnis, Dauer und eine private Notiz zur angezeigten Stellung enthalten. Qt speichert die Stellung und Partiedaten in STJ2. Eigene Qt-Spielstände und unvollständige Protokolle öffnen sich an der gespeicherten Stellung.

## Einstellungen

**OK** übernimmt die Einstellungen, **Cancel** verwirft die Änderungen. Installation, Aktualisierung und Deinstallation von Stockfish wirken sich sofort auf die Dateien auf deinem Computer aus.

### Brett

Brettoberfläche, Figurensatz und Zughinweise kannst du auch während einer Partie wechseln.

**3D board** in der Zeile **View** oder **3D** oben rechts am Brett schaltet die perspektivische Ansicht ein. Zurück geht es mit **2D**. Wie auf dem Spectrum blickst du von deiner Seite auf das Brett. Es zeigt die gewählte Oberfläche mit einem Rahmen in der Brettfarbe und plastische Figuren mit Beleuchtung und Schatten. California, mpchess und totoy haben die Formen der Next-Version. Merida verwendet klassische Staunton-Figuren.

Zum Ziehen klickst du auf Figur und Ziel. Ragt eine Figur vor das Feld dahinter, wählt ein Klick auf ihren sichtbaren Teil die Figur aus. Hat das Brett den Tastaturfokus, bewegen die Pfeiltasten einen gestrichelten Cursor. Enter oder Leertaste wählt sein Feld. Brett drehen und Züge eintippen funktioniert wie in 2D.

Die Eckschaltflächen bleiben an ihrem Platz: unten links das Brett drehen, unten rechts Vollbild, oben rechts die Ansicht. In 3D schaltet der vierzackige Stern neben **2D** die Kamerasteuerung ein. Ziehe mit der linken oder rechten Maustaste, um die Kamera zu drehen oder ihre Höhe zu ändern. Mit dem Mausrad zoomst du. Ein einfacher Klick spielt weiter einen Zug. Schalte den Stern aus, um die Kamera zu fixieren. Das Haussymbol erscheint nach der ersten Bewegung und bringt dich hinter deine Figuren zurück.

Die Vollbildschaltfläche oder F11 vergrößert das Brett in beiden Ansichten. Zugliste und Chat bleiben rechts sichtbar. F11 oder Esc kehrt zum Fenster zurück.

### Spieler

Dein Name darf bis zu zehn Zeichen aus `A-Z`, `0-9`, `-` und `_` enthalten. Dein Gegner sieht ihn über der Zugliste. `STOCKFISH` ist für die Engine reserviert. Während einer Verbindung ist dieser Reiter gesperrt.

### Engine

Unter **Engine** installierst, aktualisierst oder entfernst du Stockfish. Dort stellst du Spielstärke und Zugverzögerung ein und kannst die ♞-Schaltfläche im Hauptfenster ein- oder ausblenden. Der Reiter ist während einer Verbindung gesperrt.

## Mit Stockfish spielen

Stockfish ist eine freie, quelloffene Schachengine. Sie kann deine Seite gegen jeden Gegner übernehmen, auch gegen einen Spieler auf dem ZX Spectrum.

### Installieren und entfernen

- **Install / Update to latest** lädt die aktuelle offizielle Version für deinen Computer von GitHub, prüft die SHA-256-Prüfsumme und installiert sie nur für dein Benutzerkonto.
- **Uninstall** entfernt die heruntergeladene Engine.
- **Locate existing** verwendet eine vorhandene Installation. Die Engine muss sich als Stockfish zu erkennen geben.

### Stockfish die Züge überlassen

Klicke auf **♞** neben dem Zahnrad. Die Schaltfläche wird violett und unten erscheint etwa `STOCKFISH L5`. Klicke erneut, um selbst zu spielen. Die Schaltfläche erscheint nach der Installation. Unter **Preferences → Engine → Show Stockfish in the main window** kannst du sie ausblenden. Die Spielstärke reicht von 0 (schwächste) bis 20 (stärkste). Wenn Stockfish nachdenkt, wird der Brettrahmen violett und die Anzeige lautet `STOCKFISH THINKING`. **Connect** wird freigegeben, sobald die Engine bereit ist.

Stockfish antwortet oft sofort. **Pause before each move** gibt deinem Gegner Zeit, etwa für eine Rücknahme. Stelle 0 bis 30 Sekunden ein (Standard 0). Während der Pause bleibt `STOCKFISH THINKING` sichtbar. Zugrücknahme, Neustart, Laden, Trennen oder Partieende verwirft den wartenden Zug. Stockfish bewertet eine neue Stellung erneut. Beantwortest du während der Pause ein Remisangebot oder eine Rücknahmeanfrage, beginnt die Wartezeit von vorn.

Spielt Stockfish, kannst du chatten und auf gegnerische Remis- oder Rücknahmeanfragen antworten. Eigene Züge, Rücknahmeanfragen, Remisangebote und Aufgabe sind gesperrt. Die Schaltflächen verschwinden und `/takeback`, `/draw` und `/resign` werden abgewiesen. Steht dort `STOCKFISH STOPPED`, kannst du mit `/resign` wieder aufgeben.

### Was dein Gegner sieht

- In seiner Zugliste steht `STOCKFISH` anstelle deines Namens.
- Einmal pro Sitzung erscheint zum ersten Partiestart oder beim Wiederherstellen eines Spielstands eine Chatmeldung wie `STOCKFISH 19 PLAYS WHITE - LEVEL 5`.
- Die Entscheidung für die Engine und ihre Spielstärke gelten für die gesamte Sitzung.

### Lizenz

Die Stockfish-Entwickler vertreiben die Engine unter der GNU GPL Version 3 (stockfishchess.org). Shatranj lädt die unveränderte offizielle Version und startet sie als separates Programm. Die Projekte sind unabhängig voneinander.

## Gegen einen ZX Spectrum spielen

Ein ZX Spectrum, Spectrum Next oder SpectraNext mit Shatranj verbindet sich wie ein Desktop-Client.

- **Direct**: Der Spectrum kann Gastgeber oder Gast sein. Als Gast am Computer gibst du die IP vom Verbindungsbildschirm des Spectrum ein. Verbindet sich der Spectrum als Gast, gib ihm deine lokale IP.
- **MQTT**: Beide Seiten brauchen denselben Server und Raumcode.

Die Figurenwahl bei der Umwandlung wird auf beiden Plattformen gleich übertragen. Namen, Chat und Stockfish-Ankündigungen erscheinen auch auf dem Spectrum.

## Fehlerbehebung

- **Die Windows-Firewall fragt beim Hosten nach**: Das geschieht beim ersten Warten auf Verbindungen einmal pro Programm. Wähle **Zulassen**, wenn andere Geräte im Netz dich erreichen sollen. Für eine Partie auf demselben Computer funktioniert `127.0.0.1` in beiden Fällen.
- **CONNECT FAILED**: Prüfe IP-Adresse, Port, ob der Gastgeber wartet und ob ihr im selben Netz seid.
- **HOST BUSY**: Der Gastgeber hat bereits einen Gast.
- **MQTT verbindet sich nicht**: Vergleicht Server, Raumcode und die Rollen Host und Guest.
- **Stockfish kann nicht heruntergeladen werden**: Prüfe deine Internetverbindung oder verwende **Locate existing** für eine vorhandene Installation.
- Unter **Log** siehst du die übertragenen Nachrichten im Rohformat. Sie helfen, ein Problem zu melden.
