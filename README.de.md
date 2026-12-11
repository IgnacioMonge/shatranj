<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Online-Schach für die ZX-Spectrum-Familie und heutige Desktop-Rechner.</strong><br>
  Direct TCP oder MQTT · ZX Spectrum Classic, Next und Spectranext · Windows, macOS und Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-1.5-blue" alt="Version 1.5">
  <img src="https://img.shields.io/badge/Protokolle-Direct%20TCP%20%7C%20MQTT-2ea44f" alt="Protokolle: Direct TCP und MQTT">
  <img src="https://img.shields.io/badge/Desktop-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Desktop: Windows, macOS und Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum: Classic, Next und Spectranext">
  <img src="https://img.shields.io/badge/Lizenz-GPL--2.0-555" alt="Lizenz: GPL 2.0">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a><br>
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest">Herunterladen</a> ·
  <a href="docs/README.md">Entwicklerdokumentation</a> ·
  <a href="client/README.md">Anleitung zum Qt-Client</a>
</p>

---

Mit Shatranj spielst du über das Netzwerk Schach: auf einem originalen 48K-Spectrum, auf dem
Spectrum Next, auf einem Spectrum mit Spectranext-Modul oder mit dem Qt-Client für Windows, macOS
und Linux. Alle Clients verwenden dieselben Regeln und dasselbe Protokoll. So kann jede unterstützte
Plattform gegen jede andere antreten.

Spiele mit zwei Spectrum-Rechnern, mit einem Spectrum gegen einen PC oder mit zwei Desktop-Rechnern.
Nutze eine Direktverbindung, wenn der Gast den Gastgeber erreichen kann, andernfalls einen
MQTT-Raum. Du brauchst weder ein Konto noch einen zentralen Spielserver.

## Warum Shatranj?

|  |  |
| --- | --- |
| **Spielpaarungen** | Spectrum ↔ Spectrum, Spectrum ↔ Desktop oder Desktop ↔ Desktop |
| **Verbindung** | Direct TCP, MQTT über einen gemeinsamen Broker und Raum oder MATCH auf dem Spectranext |
| **Plattformen** | ZX Spectrum Classic, Spectrum Next, Spectranext, Windows, macOS und Linux |
| **Am Brett** | Zughinweise, Uhren, Zugliste, Chat, Remis, Aufgabe, Zugrücknahme, Spielstände und Partiestatistik |
| **Nachspielen** | Spiele eine PGN oder ein vollständiges Spectrum-Protokoll offline nach. Öffne einen Qt-Spielstand, um die gespeicherte Stellung zu sehen. |
| **Stockfish** | Der Desktop-Client kann deine Seite gegen jeden Gegner von Stockfish spielen lassen |
| **Wiederaufnahme** | Die Spectrum-Clients setzen eine durch Absturz, Reset oder Stromausfall unterbrochene Partie fort |
| **Einheitlicher Spielablauf** | Dieselben Regeln, dasselbe Protokoll und derselbe Sitzungsablauf auf allen Clients |
| **Native Retro-Versionen** | TAP + OVL + DAT für Classic und Spectranext, eine eigenständige NEX-Datei für den Next |

## Neu in Version 1.5 — Move by Move

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/screenshots/shatranj-1.5-hero.png">
    <img src="docs/screenshots/shatranj-1.5-hero.webp" alt="Morphys Opernpartie live in 3D auf einem ZX Spectrum Classic, einem Spectrum Next und dem Desktop-Client" width="880">
  </picture>
</p>

- **3D auf jedem Bildschirm.** Classic und Spectranext zeichnen die Figuren CLASSIC, ISOMET und SCULPT. Auf dem Next haben CALIF, MPCHESS und TOTOY eigene 3D-Modelle. Auf dem Desktop drehst und zoomst du die Kamera. VIEW wechselst du in Setup oder während der Partie.
- **Partien offline nachspielen.** Geh eine PGN-Datei oder eine gespeicherte Spectrum-Partie Zug für Zug durch, auf dem Spectrum oder dem Desktop. Auf dem Spectrum springt **GOTO** zu einem Zug, **AUTO** spielt die Partie ab und **F** markiert einen Favoriten.
- **Private Notizen.** Auf dem Spectrum heftet **OFFER → NOTE** eine Notiz an die Stellung. Sie wird mit der Partie gespeichert und erscheint wieder, wenn du sie auf dem Spectrum oder dem Desktop nachspielst.
- **Umwandlung in jede Figur auf dem Spectrum.** Sieh dir Dame, Turm, Läufer oder Springer auf dem Feld an und bestätige dann.
- **Klang und Live-Statistik.** AY-Signale oder der 48K-Lautsprecher melden den Zug des Gegners, Schach, Angebote und Chat. Auf Classic und Next bleibt **STATS** beim Spielen geöffnet.
- **Leichter zusammenfinden.** Fällt ein MQTT-Broker aus, wählt der Host einen von zwei Ersatz-Brokern und teilt den neuen Raumcode. MATCH-Partien auf Spectranext lassen sich mit einem vierstelligen Code privat halten.
- **Sechs Sprachen.** Das Desktop-Handbuch (**F1**) und diese Anleitung gibt es auf Englisch, Spanisch, Französisch, Deutsch, Chinesisch und Japanisch.

<p align="center">
  <a href="docs/releases/1.5.de.md"><strong>Versionshinweise 1.5</strong></a> ·
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><strong>Shatranj 1.5 herunterladen</strong></a>
</p>

## Inhalt

- [Neu in Version 1.5 — Move by Move](#neu-in-version-15--move-by-move)
- [Plattformen und Protokolle](#plattformen-und-protokolle)
- [Download](#download)
- [Installation](#installation)
- [Schnellstart](#schnellstart)
- [Galerie](#galerie)
- [Figurensätze und Brettdesigns](#figurensätze-und-brettdesigns)
- [Shatranj spielen](#shatranj-spielen)
- [Aus dem Quellcode bauen](#aus-dem-quellcode-bauen)
- [Entwicklung](#entwicklung)
- [Danksagung und Lizenz](#danksagung-und-lizenz)

## Plattformen und Protokolle

| Client | Plattformen | Netzwerkmodi | Lieferform |
| --- | --- | --- | --- |
| Qt-Desktop | Windows, macOS, Linux | Direct TCP, MQTT | Paket oder ausführbare Datei für das jeweilige System |
| ZX Spectrum Classic | ZX Spectrum mit 48K oder 128K | Direct TCP, MQTT | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| Spectrum Next | ZX Spectrum Next | Direct TCP, MQTT | `SHATRANJ.nex` |
| Spectranext | ZX Spectrum mit Spectranext-Modul | Direct TCP, MQTT, MATCH (Firmware ab 1.2) | Direktstart oder geführte Installation aus dem Web |

Bei Direct TCP verbindet sich der Gast direkt mit Adresse und Port des Gastgebers. Mit MQTT brauchen
die Spieler keine direkte eingehende Verbindung: Beide Clients verbinden sich mit demselben Broker
und Raum.

### Spectrum-Hardware

Für Netzwerkpartien auf Classic und Next brauchst du eine kompatible UART-Verbindung zu einem ESP
mit ESP-AT-Firmware. Der Classic benötigt außerdem divMMC/esxDOS zum Laden der OVL- und DAT-Dateien.
Eine ZX-Uno-kompatible UART benötigt CTS-Flusskontrolle beim Senden vom ESP.
[NetManZX](https://github.com/IgnacioMonge/NetManZX) richtet sie ein. Auf dem Next reicht die
eigenständige NEX-Datei. Die Spectranext-Version verwendet die Netzwerkschnittstelle des Moduls und
benötigt Firmware 1.0 oder neuer (ab 1.2 für MATCH). Über ihre Webadresse kannst du sie direkt
starten oder geführt installieren.

## Download

Lade die fertigen Pakete von der [aktuellen Veröffentlichung](https://github.com/IgnacioMonge/shatranj/releases/latest) herunter. Wähle auf dem Desktop das Paket für dein Betriebssystem, auf dem Classic die drei Dateien und auf dem Next die eigenständige NEX-Datei. Die Spectranext-Version startest du über ihre Webadresse. Siehe [Spectranext-Modul](#spectranext-modul).

## Installation

### Desktop

Lade das Paket für Windows, macOS oder Linux herunter, entpacke es bei Bedarf und starte Shatranj.
Für Partien zwischen zwei Desktop-Rechnern brauchst du keine Spectrum-Hardware.

### ZX Spectrum Classic

Kopiere `SHATRANJ.tap`, `SHATRANJ.OVL` und `SHATRANJ.DAT` mit unveränderten Namen in dasselbe
Verzeichnis auf der divMMC-Karte und lade `SHATRANJ.tap`.

### Spectrum Next

Kopiere `SHATRANJ.nex` auf die SD-Karte des Next und starte die Datei über den Dateibrowser von
NextZXOS.

### Spectranext-Modul

1. Aktualisiere das Modul auf **Spectranext-Firmware 1.0 oder neuer**. Ältere Firmware hält mit
   `FIRMWARE OUTDATED: SEE README` an. Richte das Modul und das WLAN nach der
   [offiziellen Spectranext-Anleitung](https://docs.spectranext.net/tutorials/setting-up-mounts)
   ein.
2. Wähle im Spectranext-Menü **Load Resource URL** und gib eine dieser Adressen ein:
   - <code>https://ignaciomonge.github.io/shatranj/</code> startet das Spiel ohne Installation. Bei
     jedem Start lädt das Modul die aktuelle Version aus dem Web.
   - <code>https://ignaciomonge.github.io/shatranj/install/</code> startet den geführten Installer.
     Er installiert und startet Shatranj auf dem lokalen Modulspeicher. Später startest du
     `SHATRANJ.ZX` aus dem lokalen XFS. Rufe die Adresse für Updates erneut auf.
3. Einstellungen und Spielstände bleiben bei beiden Startarten auf dem Modul. Beide greifen auf
   dieselben Daten zu und behalten sie bei Updates.
4. Für **MATCH** brauchst du Firmware **1.2 oder neuer**. Bei einer älteren unterstützten Firmware
   bietet LINK DIRECT und MQTT an und zeigt beim Anwählen `MATCH NEEDS FIRMWARE 1.2+`. Eine
   gespeicherte MATCH-Konfiguration öffnet sich als DIRECT.

Ein ZIP-Archiv von GitHub Releases lässt sich auf dem Spectranext nicht als Ressource einbinden. Gib
eine der obigen HTTPS-Adressen ein.

## Schnellstart

1. Starte Shatranj auf beiden Geräten.
2. Wähle auf einem Gerät **Host**, auf dem anderen **Guest**.
3. Wähle auf beiden Seiten **Direct** oder **MQTT**.
4. Gib bei Direct auf dem Gastgerät Adresse und Port des Gastgebers ein. Stelle bei MQTT auf beiden
   Geräten denselben Broker, Port und Raum ein.
5. Der Gastgeber wählt seine Farbe und startet die Partie. Der Gast wartet auf die Verbindung und
   zieht, sobald die Anzeige ihn als Spieler am Zug ausweist.
6. Verwende während der Partie den Chat oder die Texteingabe auf dem Spectrum, um mit deinem Gegner
   zu sprechen.

### MATCH (Spectranext)

Beide Spieler benötigen ein Spectranext-Modul mit Firmware ab 1.2 (empfohlen 1.4) und
unterschiedliche öffentliche IP-Adressen. Wähle in Setup **LINK MATCH**. Der Gastgeber wählt
**CREATE**, Namen und Farbe und startet. Er erscheint in der Lobby als `NAME (W)` oder `NAME (B)`.
Der Gegner wählt **JOIN**, startet, wählt den Gastgeber mit Auf/Ab und bestätigt mit ENTER oder
SPACE. BREAK bricht ab.

Für eine private Partie schaltet der Gastgeber in Setup **CODE ON** ein und gibt den angezeigten
vierstelligen Code weiter. Er bleibt in der Statuszeile sichtbar. Der Gast gibt ihn vor dem Start
unter **CODE** ein. Nach START erscheint der Gastgeber mit `*` in der Liste. Bei falschem Code
bleibt die Liste mit `WRONG CODE` geöffnet.

MATCH führt die Module über den Dienst der Firmware zusammen. Anschließend nutzt Shatranj sein
DIRECT-Spielprotokoll. Gegen Classic, Next oder Qt wählst du auf beiden Clients DIRECT oder MQTT.

### Direct TCP

Der Gastgeber lauscht auf dem eingestellten TCP-Port. Gib Adresse und Port an den Gast weiter und
prüfe, ob Firewall und Routing die Verbindung erlauben. Direct verwendet keinen MQTT-Broker.

### MQTT

Beide Clients verbinden sich mit demselben Broker und Raum. MQTT eignet sich, wenn eine direkte
Verbindung unpraktisch ist und beide den Broker erreichen können. Der zweite Buchstabe des Raumcodes
wählt den Broker: `C` für HiveMQ (Standard), `D` für Mosquitto oder `E` für EMQX. Fällt ein Broker
aus, wählt der Gastgeber einen anderen und gibt den neuen Code weiter.

## Galerie

### 3D auf dem ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-classic-3d.png" alt="Figuren CLASSIC, ISOMET und SCULPT in 3D auf dem ZX Spectrum Classic, jede auf einer anderen Brettpalette" width="880"><br>
  <sub>Classic und Spectranext: CLASSIC, ISOMET und SCULPT auf drei der fünf Brettpaletten.</sub>
</p>

### 3D auf dem Spectrum Next

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-next-3d.png" alt="Figuren CALIF, MPCHESS und TOTOY in 3D auf dem Spectrum Next, mit roten Rauten auf den legalen Zügen des Läufers auf c4" width="880"><br>
  <sub>CALIF auf Blue 3, MPCHESS auf Green und TOTOY auf Wood. Rote Rauten zeigen die legalen Züge der gewählten Figur.</sub>
</p>

### 3D auf dem Desktop

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-desktop-3d.png" alt="Das 3D-Brett des Desktop-Clients mit den Figurensätzen Merida, California, Gioco und Kiwen-suwi" width="880"><br>
  <sub>Merida, California, Gioco und Kiwen-suwi. Schalte die Kamera ein, um zu drehen und zu zoomen.</sub>
</p>

### Nachspielen und kommentieren

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-review.png" alt="Spectrum-Setup mit GAME auf REVIEW und die Opernpartie in 3D mit ihrem PGN-Kommentar neben dem Brett" width="592"><br>
  <sub>GAME: REVIEW in Setup, dann die Opernpartie in 3D mit ihrem PGN-Kommentar unter INFO.</sub>
</p>

## Figurensätze und Brettdesigns

Auf dem Spectrum wählst du sie in Setup oder während der Partie unter **THEME**. Auf dem
Desktop öffnest du **Preferences → Board**.

### ZX Spectrum Classic und Spectranext

Classic und Spectranext bieten drei Figurensätze mit 16×16 Pixeln, **BERRY**, **SPICY** und
**PIXEL**, sowie fünf Farbpaletten: **Classic**, **Blue**, **Green**, **Cyan** und **Magenta**.

Steht **VIEW** auf **3D**, wählst du über **SET** in Setup und im Spielmenü **CLASSIC** (Shatranj
2), **ISOMET** (isometrisch mit quadratischem Sockel) oder **SCULPT** (Skulpturen).

<table>
  <tr>
    <th>Figurensätze</th>
    <th>Brettdesigns</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="Figurensätze BERRY, SPICY und PIXEL" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Brettdesigns Classic, Blue, Green, Cyan und Magenta" width="620"></td>
  </tr>
</table>

### ZX Spectrum Next

Der Next nutzt 16×16-Hardware-Sprites mit drei von Lichess abgeleiteten Figurensätzen,
**California**, **MPChess** und **TotoY**, und fünf RGB333-Brettdesigns: **Black & White**,
**Blue 3**, **Green**, **Brown** und **Wood**. Steht **VIEW** auf **3D**, hat jeder
Satz eigene 3D-Figuren auf einem 640×256-Brett.

<table>
  <tr>
    <th>Figurensätze für den Next</th>
    <th>Brettdesigns für den Next</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Figurensätze California, MPChess und TotoY auf dem Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Brettdesigns Black & White, Blue 3, Green, Brown und Wood auf dem Spectrum Next" width="620"></td>
  </tr>
</table>

### Desktop

Der Qt-Client bietet sechs Figurensätze, **california**, **gioco**, **kiwen-suwi**,
**merida**, **mpchess** und **totoy**, und fünf Bretttexturen. Jeder Satz hat auch
3D-Figuren für **View: 3D board**.

## Shatranj spielen

Der Gastgeber startet die Partie. Beide Spieler können Remis anbieten, um eine Zugrücknahme bitten
oder einen kompatiblen Spielstand zur Wiederherstellung vorschlagen. Ziehen darf nur die Seite, die
laut Anzeige am Zug ist.

Nach Partieende gibt es keine automatische Revanche. Nur der Gastgeber kann eine neue Partie
vorschlagen. Auf dem Spectrum erscheint zunächst das Ergebnis. Nach dem nächsten Tastendruck sieht
der Gastgeber `S:STATS  RESTART? Y/N` und der Gast `S:STATS  WAITING OPPONENT`. S öffnet die
Statistik, eine beliebige Taste führt zurück und Y beim Gastgeber schlägt den Neustart vor. Eine
Absage oder BREAK beendet die Sitzung für beide. In Qt steht **Game stats** beiden Spielern offen,
**Restart Game** dem Gastgeber. Die Statistik erfasst die Dauer abgeschlossener Züge und geschlagene
Figuren. Nach dem Laden zählt sie ab der geladenen Stellung.

### Eine Partie nachspielen

Zum Nachspielen brauchst du keine Verbindung, die Datei bleibt unverändert. Wähle auf dem Spectrum
in Setup bei GAME **REVIEW** und dann **LOAD**. In der Liste stehen die Spielstände und alle nach
`/SYS/CONFIG` kopierten `.PGN`-Dateien (auf Spectranext nach `/CFG`). Auf einer FAT-SD-Karte im
Classic oder Next kannst du lange PGN-Dateinamen behalten. Die Liste zeigt deren Kurznamen wie
`TORNEO~2` und erkennt Groß- oder Kleinbuchstaben in der Endung. TYPE kennzeichnet PGN und STJ. Mit
**F** setzt oder entfernst du den Favoritenstern vor dem Namen. **SAVE** merkt sich die
REVIEW-Einstellungen für den nächsten Start. O/P oder die Pfeiltasten gehen die Züge durch, Q/A
springen zum Anfang oder Ende. **PLAY → GOTO** springt zu einer Zugnummer. **AUTO** startet die
Wiedergabe beim Öffnen, **EVERY** stellt den Abstand von 1 bis 99 Sekunden ein. **NOTES** zeigt
PGN-Kommentare oder STJ2-Notizen, **INFO** die Partiedaten. Unter **THEME** kannst du das Brett
drehen, zwischen 2D und 3D wechseln und die Notation ändern.

Trenne auf dem Desktop die Verbindung und wähle **Review**. Spiele eine PGN mit einer einzelnen
Partie aus der Anfangsstellung oder ein vollständiges Spectrum-Protokoll nach. Ein Qt-Spielstand
öffnet sich an der gespeicherten Stellung.

### Bedienung auf dem Desktop

| Aktion | Bedienung |
| --- | --- |
| Sitzung einrichten | Direct oder MQTT und Host oder Guest wählen, dann Adresse und Port bzw. Broker und Raum eingeben |
| Figur ziehen | Erst auf das Ausgangsfeld, dann auf das Zielfeld klicken |
| Text oder Zug senden | In die Chat-/Eingabezeile schreiben und Enter drücken |
| Speichern oder wiederherstellen | Schaltflächen oder `/save [Name]` und `/load [Name]` verwenden |
| Datenverkehr ansehen | **Log** zeigt lesbare empfangene und gesendete Nachrichten (RX/TX) |
| Aussehen oder Namen ändern | Unter **Preferences** (Zahnrad, Strg+, oder Cmd+,) Brett, Figuren, Hinweise, Name und Stockfish einstellen |
| Stockfish für dich spielen lassen | Unter **Preferences > Engine** installieren, bei Bedarf eine Pause vor jedem Zug einstellen und neben dem Zahnrad auf **♞** klicken. Die Schaltfläche leuchtet violett, wenn Stockfish spielt. |
| Statistik ansehen | Während oder nach der Partie **Game stats** (Balkendiagramm) wählen |
| 3D und Vollbild | Oben rechts **3D** wählen. Der Stern aktiviert Kameradrehung und Zoom mit der Maus. **F11** vergrößert das Brett, **Esc** kehrt zum Fenster zurück. |
| Handbuch lesen | **?** oder **F1** drücken und die Sprache auswählen. [Desktop-Handbuch lesen](assets/pc-client/manual/manual.de.md). |

Der Client merkt sich die Einstellungen und zuletzt verwendete gültige Direct-Adressen. Er zeigt
Uhren für Partie, Spielzug und aktuellen Zug an.

### Bedienung auf dem Spectrum

| Kontext | Bedienung |
| --- | --- |
| Setup: Navigieren | Auf/Ab oder `Q`/`A` gehen durch die Felder. Links/Rechts oder `O`/`P` wechseln innerhalb einer Zeile (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup: Option ändern | Leertaste oder Enter schaltet zum nächsten Wert und bestätigt ihn. Auf einer noch unbestätigten Zeile wird der angezeigte Wert übernommen und die Auswahl rückt weiter. |
| Setup: Textfeld bearbeiten | Leertaste oder Enter auf CODE, IP, ROOM, TIME oder NAME. Bei leerem NAME (oder ROOM, IP oder CODE bei JOIN) direkt tippen. Caps Shift + `5` bis `8` oder BREAK verlässt das Feld ohne Eingabe. |
| Brett: Cursor bewegen | Cursortasten (`5`/`6`/`7`/`8`) oder `Q`/`A`/`O`/`P` |
| Brett: Ausgangs-/Zielfeld wählen | Leertaste |
| Eingabe öffnen bzw. absenden | Enter |
| Spielmenü öffnen | **EDIT** (`Caps Shift` + `1` auf der klassischen Tastatur) |
| Menü FILE | `Q`/`A` wählen den Speicherplatz. Enter/Leertaste lädt einen belegten Platz oder speichert in einen freien. `S` speichert in den gewählten Platz. Zum Überschreiben `Y` drücken; `N` oder BREAK bricht ab. `E` löscht. |
| Statistik während der Partie (Classic/Next) | **STATS** wählen. Eine beliebige Taste führt zurück zum Brett. |
| Nach Partieende | `S` öffnet die Statistik. Der Gastgeber antwortet auf `RESTART? Y/N`. |
| Infofenster | `C` zeigt die Neuerungen (Classic und Spectranext) |

Die Menügruppen heißen **FILE · NTWRK · OFFER · THEME · STATS · INFO**. Links/Rechts wählt die
Gruppe, Auf/Ab die Aktion, Enter/Leertaste bestätigt. **OFFER → NOTE** fügt der Stellung eine
private Notiz hinzu. **THEME** enthält Brett, Figuren (ASSET), Zughinweise, Brettdrehung, Ansicht
und Ton. **INFO** öffnet die Hilfe oder ABOUT. STATS bleibt beim gegnerischen Zug offen. Nach der
Zugbestätigung werden die Werte aktualisiert, Rahmen und Überschriften bleiben stehen. Uhren und
Verbindung laufen weiter.

### Textbefehle

| Eingabe | Wirkung | Verfügbarkeit |
| --- | --- | --- |
| `e2e4` | Zug in Koordinatenschreibweise senden | Qt und Spectrum |
| `/draw` | Remis anbieten | Qt und Spectrum |
| `/resign` | Partie aufgeben | Qt und Spectrum |
| `/takeback` | Rücknahme des letzten Zugs erbitten | Qt und Spectrum |
| `/comment Text` | Private Notiz zur Stellung nach Bestätigung mit Y speichern | Spectrum |
| `/save [Name]` | Stellung lokal speichern | Qt, auf dem Spectrum über FILE |
| `/load [Name]` | Wiederherstellung eines Spielstands vorschlagen | Qt, auf dem Spectrum über FILE |

Anderer Text wird als Chatnachricht gesendet. Erreicht ein Bauer die letzte Reihe, zeigen Qt und
alle Spectrum-Versionen eine Dame auf dem Zielfeld mit blinkendem Cursor. Mit den Pfeiltasten oder
den gewohnten Navigationstasten auf dem Spectrum wählst du Q/R/B/N. **ENTER** bestätigt, **Esc**
(Qt) oder **BREAK** (Spectrum) bricht ab. Die Hinweiszeile nennt Pfeiltasten und ENTER, die
Eingabezeile bleibt leer. Beim Eintippen kannst du die Figur direkt angeben, etwa `e7e8n`. Die
Gruppe OFFER auf dem Spectrum sendet dieselben Befehle `/takeback`, `/draw` und `/resign`. Spielt
Stockfish deine Seite, lehnt Qt diese drei Befehle ab. Diese Entscheidungen liegen dann bei der
Engine.

## Aus dem Quellcode bauen

Initialisiere nach dem Klonen, Aktualisieren oder Wechseln des Branches die
fixierte UartZX-Abhängigkeit:

```sh
git submodule update --init --recursive
```

Für einen neuen Checkout nutze `git clone --recurse-submodules`. Die
Quellarchive von GitHub enthalten keine Submodul-Inhalte. `make uartzx-updates`
listet neue UartZX-Änderungen auf, ohne die fixierte Revision zu ändern.

Der unterstützte Einstiegspunkt zum Bauen ist das Makefile im Repository:

```sh
make tap              # TAP + OVL + DAT für den Spectrum Classic
make nex              # eigenständige NEX-Datei für den Spectrum Next
make client-test      # Qt-Client bauen und testen
make test             # gemeinsame Tests und Spectrum-Tests auf dem Host
```

`make tap` schreibt die Classic-Dateien nach `release/`. Bewahre TAP, OVL und DAT zusammen auf.
`make nex` schreibt das eigenständige Next-Abbild nach `release/Next/SHATRANJ.nex`.

## Entwicklung

In der [Entwicklerdokumentation](docs/README.md) findest du Build-Voraussetzungen, Architektur,
Protokollspezifikationen und Prüfverfahren. Anweisungen speziell für den Desktop-Client stehen im
[Qt-Leitfaden](client/README.md).

## Danksagung und Lizenz

- **BERRY-Figuren:** nach
  [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) von
  [BerryArray](https://berryarray.itch.io).
- **SPICY-Figuren:** nach [Chess Pieces](https://spicygame.itch.io/chess-pieces) von
  [Spicy Game](https://spicygame.itch.io).
- **PIXEL-Figuren:** nach
  [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) von
  [Ben Rosen](https://benrosen.github.io).
- **Ikkle-Schrift:** [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) von Brixdee bildet die
  Grundlage der kompakten Spectrum-Schrift.
- Code und Grafiken von Dritten behalten ihre ursprünglichen Lizenzen und Hinweise.

Shatranj ist freie Software unter der [GNU General Public License v2.0](LICENSE). Die Bedingungen
für Drittinhalte stehen in den [Lizenzhinweisen](THIRD_PARTY_NOTICES.md).

## Autor

**M. Ignacio Monge Garcia — 2026**

Fehlermeldungen und Beiträge sind im
[offiziellen Repository](https://github.com/IgnacioMonge/shatranj) willkommen.

<p align="center"><sub>Seit 2026 bringt Shatranj den ZX Spectrum zum Online-Schach.</sub></p>
