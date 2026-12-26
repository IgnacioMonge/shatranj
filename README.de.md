<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Online- und Offline-Schach für die ZX-Spectrum-Familie und aktuelle Desktop-Rechner.</strong><br>
  Direct TCP, MQTT oder MATCH · Eingebaute Engine (CX1.0 / CX+1.0) · ZX Spectrum Classic, Next (2 MB) und Spectranext · Windows, macOS und Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Version-1.6-blue" alt="Version 1.6">
  <img src="https://img.shields.io/badge/Protokolle-Direct%20TCP%20%7C%20MQTT%20%7C%20MATCH-2ea44f" alt="Protokolle: Direct TCP, MQTT und MATCH">
  <img src="https://img.shields.io/badge/Desktop-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Desktop: Windows, macOS und Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum: Classic, Next und Spectranext">
  <img src="https://img.shields.io/badge/Lizenz-GPL--3.0--or--later-555" alt="Lizenz: GPL 3.0 oder später">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><img src="https://img.shields.io/badge/Download-Shatranj%201.6-238636?style=for-the-badge" alt="Shatranj 1.6 herunterladen"></a>
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><img src="https://img.shields.io/badge/Engine-Shatranj%20CX1.0-8957e5?style=for-the-badge" alt="Shatranj CX1.0 Engine"></a>
</p>

---

Spiele zu zweit Schach auf einem originalen 48K-Spectrum, einem 2-MB-Spectrum-Next, einem Spectrum mit Spectranext-Modul oder dem Qt-Client für Windows, macOS und Linux — über Direct TCP, MQTT oder MATCH auf dem Spectranext, ohne Konto oder zentralen Spielserver. Steht kein menschlicher Gegner bereit, spielt Shatranj direkt auf dem Spectrum offline gegen dich, angetrieben von der eingebauten Z80-Engine ([CX1.0 / CX+1.0](https://ignaciomonge.github.io/shatranj/engine/)).

## Neu in Version 1.6

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-hero.png" alt="Setup auf einem Spectranext mit GAME auf CPU, LEVEL 9 und THINK aktiv über einem 3D-Brett, daneben eine 3D-Partie gegen CX1.0 auf einem ZX Spectrum 128K mit ANALYSIS für die berechnete Variante" width="880">
</p>

<p align="center">
  <img src="docs/assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj (CX1.0 / CX+1.0) über 300 Partien pro Classic-Match (200 auf Next 2 MB). Classic eigene Uhr: 91,7 % gegen Colossus 4.2, 77,2 % gegen Quirkafleeg 2.9, 71,2 % gegen Quirkafleeg NNUE 128K, 55,0 % gegen Stockfish 19 auf 2100. Next 2 MB 28 MHz 1-wait: 79,3 % gegen Quirkafleeg Next Beta 2. Classic 10-s-Limit: 96,7 % gegen Colossus 4.2 und 77,7 % gegen Quirkafleeg 2.9" width="880">
  <img src="docs/assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj (CX1.0 / CX+1.0) über 300 Partien pro Classic-Match (200 auf Next 2 MB). Classic eigene Uhr: 91,7 % gegen Colossus 4.2, 77,2 % gegen Quirkafleeg 2.9, 71,2 % gegen Quirkafleeg NNUE 128K, 55,0 % gegen Stockfish 19 auf 2100. Next 2 MB 28 MHz 1-wait: 79,3 % gegen Quirkafleeg Next Beta 2. Classic 10-s-Limit: 96,7 % gegen Colossus 4.2 und 77,7 % gegen Quirkafleeg 2.9" width="880">
</p>

<p align="center">
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><strong>Interaktiver CX1.0-Bericht</strong></a> ·
  <a href="docs/engine.md"><strong>Engine-Handbuch</strong></a> ·
  <a href="docs/releases/1.6.de.md"><strong>Versionshinweise 1.6</strong></a> ·
  <a href="#galerie-und-figurensätze"><strong>Galerie</strong></a> ·
  <a href="#schnellstart"><strong>Schnellstart</strong></a>
</p>

<table>
  <tbody>
    <tr>
      <td><strong>Offline gegen Shatranj spielen</strong><br><code>GAME → CPU</code> startet CX1.0 auf Classic mit divMMC und Spectranext sowie CX+1.0 auf dem 2-MB-Next (512-KiB-TT, 3-Figuren-KPK-Bitbase, H=32-8-Bit-NNUE). Ohne Netzwerk, ohne PC.</td>
      <td><strong>Zehn Stufen &amp; THINK</strong><br>Von Anfängerfehlern auf LEVEL 0 bis zu ~10 s/Zug auf LEVEL 9 (der Next sucht bis 13 Halbzüge bei 28 MHz). <strong>THINK</strong> ist standardmäßig aktiv, <strong>ANALYSIS</strong> zeigt die Variante.</td>
    </tr>
    <tr>
      <td><strong>Eröffnungsbuch &amp; Endspiele</strong><br>294 Buchstellungen sowie das Wissen für Läufer-Springer-Matt und das Halten klassischer Remis-Endspiele.</td>
      <td><strong>CPU-Partien speichern, fortsetzen &amp; nachspielen</strong><br>Zehn eigene Speicherplätze mit privaten Notizen (<code>OFFER → NOTE</code>). Speichern oder fortsetzen über <code>FILE → SAVE</code> / <code>FILE → LOAD</code>, nachspielen über <strong>REVIEW</strong>.</td>
    </tr>
    <tr>
      <td><strong>Start ohne Netzwerk</strong><br>Findet ein Spectrum beim Einschalten kein Netzwerk, öffnet sich Setup von selbst, bereit für <strong>CPU</strong> oder <strong>REVIEW</strong>.</td>
      <td><strong>Neue 3D-Figuren &amp; mehr Z80</strong><br>Sauberere CLASSIC- und SCULPT-Umrisse auf Classic und Spectranext, schnellere Zughinweise und mehr freier Speicher auf jedem Spectrum.</td>
    </tr>
  </tbody>
</table>

## Plattformen und Fähigkeiten

| Client | Plattformen | Netzwerk- und Offline-Modi | Lieferform |
| --- | --- | --- | --- |
| **Qt-Desktop** | Windows, macOS, Linux | Direct TCP, MQTT, Stockfish-Assistent, Nachspielen | Paket oder ausführbare Datei |
| **ZX Spectrum Classic** | ZX Spectrum mit 48K oder 128K | Direct TCP, MQTT, CPU offline (9 Halbzüge) | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| **Spectrum Next** | ZX Spectrum Next (2 MB, 28 MHz) | Direct TCP, MQTT, CPU offline (13 Halbzüge) | `SHATRANJ.nex` (eigenständig) |
| **Spectranext** | ZX Spectrum mit Spectranext-Modul | Direct TCP, MQTT, MATCH (Fw ab 1.2), CPU offline | Direktstart oder geführter Installer aus dem Web |

- **Jeder spielt gegen jeden:** dieselben Schachregeln, dasselbe Protokoll, Zughinweise, Uhren, Zugliste, Chat, Remis/Aufgabe/Zugrücknahme, Spielstände und Live-Statistik.
- **Ausfallsicher &amp; offline nutzbar:** Spectrum-Clients setzen durch Absturz, Reset oder Stromausfall unterbrochene Partien fort; **REVIEW** spielt PGN, Spectrum-Protokolle und CPU-Partien offline nach, Qt bindet auf Wunsch Stockfish ein oder öffnet Qt-Spielstände.

> [!NOTE]
> **Spectrum-Hardware:** Für Netzwerkpartien auf Classic und Next ist eine UART-ESP-Verbindung mit ESP-AT-Firmware nötig (ZX-Uno-kompatible UARTs brauchen CTS-Flusskontrolle am ESP, einrichtbar mit [NetManZX](https://github.com/IgnacioMonge/NetManZX)); MQTT/ROOM erfordert ESP-AT-Firmware mit `AT+CIPRECVMODE` (getestet mit AT 1.7 und 2.x). Der Next braucht nur eine NEX-Datei und ab Version 1.6 **zwingend 2 MB RAM**; Spectranext nutzt sein eigenes Modulnetzwerk (Firmware ab 1.0, ab 1.2 für MATCH). `GAME → CPU` benötigt kein Netzwerk, aber der Classic weiterhin divMMC/esxDOS für OVL und DAT.

## Download und Installation

Lade die fertigen Pakete von der [aktuellen Veröffentlichung](https://github.com/IgnacioMonge/shatranj/releases/latest) herunter. Wähle für den Desktop das Systempaket, für Classic die drei Dateien oder für Next die eigenständige NEX-Datei; die Spectranext-Version startet direkt aus dem Web.

### Desktop

Lade das Paket für Windows, macOS oder Linux herunter, entpacke es bei Bedarf und starte Shatranj. Für Partien zwischen Desktop-Rechnern brauchst du keine Spectrum-Hardware.

### ZX Spectrum Classic

Kopiere `SHATRANJ.tap`, `SHATRANJ.OVL` und `SHATRANJ.DAT` in dasselbe Verzeichnis auf der divMMC-Karte und lade `SHATRANJ.tap`. Zwei Bauern kreisen über `loading`, während das Spiel entpackt wird, und bleiben bis zum Banner auf dem Bildschirm.

> [!IMPORTANT]
> Bewahre `SHATRANJ.tap`, `SHATRANJ.OVL` und `SHATRANJ.DAT` aus **demselben Build** zusammen auf und lasse ihre Dateinamen unverändert.

### Spectrum Next

Kopiere `SHATRANJ.nex` auf die SD-Karte des Next und starte die Datei über den Dateibrowser von NextZXOS.

> [!IMPORTANT]
> **2 MB Spectrum Next erforderlich.** Ab Shatranj 1.6 legt `SHATRANJ.nex` das neuronale Netz von CX+1.0 in den Bänken 48–55 ab und erzwingt 2 MB RAM. Ein Next mit 1 MB kann 1.6 nicht starten (auch nicht für Netzwerkpartien) und sollte bei **Shatranj 1.5** bleiben.

### Spectranext-Modul

1. Aktualisiere das Modul auf **Spectranext-Firmware 1.0 oder neuer** (ältere Firmware hält mit `FIRMWARE OUTDATED: SEE README` an) und richte Modul samt WLAN nach der [offiziellen Spectranext-Anleitung](https://docs.spectranext.net/tutorials/setting-up-mounts) ein.
2. Wähle im Spectranext-Menü **Load Resource URL** und gib eine dieser Adressen ein:
   - `https://ignaciomonge.github.io/shatranj/` startet ohne Installation; bei jedem Start wird die neueste Version aus dem Web geladen.
   - `https://ignaciomonge.github.io/shatranj/install/` startet den geführten Installer auf den Modulspeicher. Danach startest du `SHATRANJ.ZX` aus dem lokalen XFS; erneuter Aufruf aktualisiert.
3. Einstellungen und Spielstände bleiben auf dem Modul, werden gemeinsam genutzt und bei Updates bewahrt.
4. Für **MATCH** brauchst du Firmware **1.2 oder neuer** (ältere unterstützte Firmware bietet DIRECT/MQTT und zeigt `MATCH NEEDS FIRMWARE 1.2+`; gespeichertes MATCH öffnet als DIRECT).

> [!NOTE]
> Ein ZIP-Archiv von GitHub Releases lässt sich auf dem Spectranext **nicht** als Ressource einbinden; gib eine der obigen HTTPS-Adressen ein.

## Schnellstart

### Gegen den Computer spielen

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-cpu-setup.png" alt="Spectrum-Setup mit GAME auf CPU, CORE CX1.0, THINK aktiv und LEVEL 9" width="480">
</p>

1. Stelle in Setup **GAME** auf **CPU**.
2. Wähle deine Farbe (**COLOR**) und eine Stufe (**LEVEL**) von 0 bis 9. **THINK** ist standardmäßig aktiv; schalte es bei Bedarf aus.
3. Drücke **START**.

**BREAK** fordert den Computer auf, seinen bisher besten Zug zu spielen. **EDIT** öffnet das Menü: **FILE** speichert oder setzt CPU-Partien fort, **GAME** setzt zurück oder verlässt die Partie. Auf der [CX1.0-Seite](docs/engine.md) stehen Steuerung, Stufen und alle Ergebnisse.

### Online spielen (Direct TCP, MQTT und MATCH)

1. Starte Shatranj auf beiden Geräten.
2. Wähle auf einem **Host**, auf dem anderen **Guest**, und auf beiden Seiten **Direct** oder **MQTT** (oder **LINK MATCH** auf dem Spectranext).
3. Bei **Direct TCP** gib beim Gast Adresse und Port des Gastgebers ein und prüfe Firewall/Routing (Direct nutzt keinen MQTT-Broker). Unter macOS 12+ belegt der AirPlay-Empfänger standardmäßig TCP-Port 5000: wähle auf beiden Seiten einen anderen Port (oder schalte den AirPlay-Empfänger aus), wenn du Direct auf einem Mac hostest.
4. Bei **MQTT** stelle auf beiden Geräten denselben Broker, Port und Raum ein; der zweite Buchstabe wählt den Broker (`C` HiveMQ als Standard, `D` Mosquitto, `E` EMQX — fällt einer aus, wählt der Gastgeber einen anderen und gibt den neuen Code weiter).
5. Bei **MATCH (Spectranext)** brauchen beide Firmware ab 1.2 (empfohlen 1.4) und verschiedene öffentliche IP-Adressen: Der Gastgeber wählt **CREATE**, Namen und Farbe und startet (`NAME (W)`/`NAME (B)`); der Gegner wählt **JOIN**, startet, wählt mit Auf/Ab und bestätigt mit ENTER/SPACE (BREAK bricht ab). Für private Partien aktiviert der Gastgeber **CODE ON** und teilt den vierstelligen Code (bleibt in der Statuszeile); der Gast gibt ihn unter **CODE** ein (`WRONG CODE` hält die Liste offen, nach START erscheint `*`). MATCH nutzt danach das DIRECT-Protokoll; gegen Classic, Next oder Qt wählst du DIRECT oder MQTT.
6. Der Gastgeber wählt seine Farbe und startet die Partie; schreibt oder zieht, sobald die Zuganzeige freigibt.

## Galerie und Figurensätze

### 3D auf dem ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-classic-3d.png" alt="Figuren CLASSIC, ISOMET und SCULPT in 3D auf einem Spectranext, jede auf einer anderen Brettpalette" width="880"><br>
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

### Figurensätze und Brettdesigns

Auf dem Spectrum wählst du sie in Setup oder während der Partie unter **THEME**. Auf dem Desktop öffnest du **Preferences → Board**.

#### ZX Spectrum Classic und Spectranext

Classic und Spectranext bieten drei Figurensätze mit 16×16 Pixeln, **BERRY**, **SPICY** und **PIXEL**, sowie fünf Farbpaletten: **Classic**, **Blue**, **Green**, **Cyan** und **Magenta**.

Steht **VIEW** auf **3D**, bieten **SET** im Setup und **THEME → ASSET** während der Partie drei 3D-Figurensätze: **CLASSIC** (Shatranj 2), **ISOMET** (isometrisch mit quadratischem Sockel) und **SCULPT** (Skulpturen).

<p align="center">
  <img src="docs/assets/piece-sets-3d.png#gh-light-mode-only" alt="3D-Figurensätze CLASSIC, ISOMET und SCULPT auf dem ZX-Spectrum-Brett" width="760">
  <img src="docs/assets/piece-sets-3d-dark.png#gh-dark-mode-only" alt="3D-Figurensätze CLASSIC, ISOMET und SCULPT auf dem ZX-Spectrum-Brett" width="760">
</p>

<table>
  <tr>
    <th>2D-Figurensätze</th>
    <th>Brettdesigns</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="Figurensätze BERRY, SPICY und PIXEL" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Brettdesigns Classic, Blue, Green, Cyan und Magenta" width="620"></td>
  </tr>
</table>

#### ZX Spectrum Next

Der Next nutzt 16×16-Hardware-Sprites mit drei von Lichess abgeleiteten Figurensätzen, **California**, **MPChess** und **TotoY**, und fünf RGB333-Brettdesigns: **Black & White**, **Blue 3**, **Green**, **Brown** und **Wood**. Steht **VIEW** auf **3D**, hat jeder Satz eigene 3D-Figuren auf einem 640×256-Brett.

<table>
  <tr>
    <th>Figurensätze für den Next</th>
    <th>Brettdesigns für den Next</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Figurensätze California, MPChess und TotoY auf dem Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Brettdesigns Black &amp; White, Blue 3, Green, Brown und Wood auf dem Spectrum Next" width="620"></td>
  </tr>
</table>

#### Desktop

Der Qt-Client bietet sechs Figurensätze, **california**, **gioco**, **kiwen-suwi**, **merida**, **mpchess** und **totoy**, und fünf Bretttexturen. Jeder Satz hat auch 3D-Figuren für **View: 3D board**.

## Shatranj spielen und Referenz

Der Gastgeber startet die Partie; beide Spieler können Remis, Zugrücknahme oder das Laden eines kompatiblen Spielstands vorschlagen. Ziehen darf nur die Seite am Zug.

Nach Partieende gibt es keine automatische Revanche; nur der Gastgeber schlägt sie vor (`S:STATS  RESTART? Y/N`, beim Gast `S:STATS  WAITING OPPONENT`; eine Absage oder BREAK beendet die Sitzung). Qt bietet **Game stats** und **Restart Game**. Die Statistik zählt abgeschlossene Züge und geschlagene Figuren (nach Laden ab der neuen Stellung).

Zum Nachspielen ohne Verbindung wähle auf dem Spectrum **REVIEW** und **LOAD**, um Spielstände und `.PGN`-Dateien in `/SYS/CONFIG` (`/CFG` auf Spectranext) durchzusehen (oder mit LIST filtern). Classic und Next behalten lange PGN-Namen auf FAT-SD-Karten (Kurznamen wie `TORNEO~2`, Groß-/Kleinschreibung egal). TYPE zeigt PGN/STJ; **F** setzt Favoritenstern; **O/P** bzw. Pfeile gehen Züge durch, **Q/A** springen zum Anfang/Ende; **PLAY → GOTO** springt zu einem Zug; **AUTO** spielt im Takt **EVERY** (1–99 s) ab; **NOTES** zeigt PGN/STJ2-Notizen; **INFO** Partiedaten; **THEME** dreht Brett/wechselt 2D/3D/Notation; **SAVE** speichert REVIEW-Optionen. Trenne auf dem Desktop die Verbindung und wähle **Review**.

<details>
<summary><strong>Bedienung auf dem Desktop</strong> (Qt-Client, Stockfish, 3D-Kamera, Handbuch)</summary>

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

Der Client merkt sich die Einstellungen und zuletzt verwendete gültige Direct-Adressen. Er zeigt Uhren für Partie, Spielzug und aktuellen Zug an.

</details>

<details>
<summary><strong>Bedienung auf dem Spectrum</strong> (Setup, Cursor, Menü FILE, Spielmenü-Tabs)</summary>

| Kontext | Bedienung |
| --- | --- |
| Setup: Navigieren | Auf/Ab oder `Q`/`A` gehen durch die Felder. Links/Rechts oder `O`/`P` wechseln innerhalb einer Zeile (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup: Option ändern | Leertaste oder Enter schaltet direkt zum nächsten Wert (oder führt eine Aktionszeile aus) |
| Setup: Textfeld bearbeiten | Leertaste oder Enter auf CODE, IP, ROOM, TIME oder NAME. Bei leerem NAME (oder ROOM, IP oder CODE bei JOIN) direkt tippen. Caps Shift + `5` bis `8` oder BREAK verlässt das Feld ohne Eingabe. |
| Brett: Cursor bewegen | Cursortasten (`5`/`6`/`7`/`8`) oder `Q`/`A`/`O`/`P` |
| Brett: Ausgangs-/Zielfeld wählen | Leertaste |
| Eingabe öffnen bzw. absenden | Enter |
| Spielmenü öffnen | **EDIT** (`Caps Shift` + `1` auf der klassischen Tastatur) |
| Menü FILE | `Q`/`A` wählen den Speicherplatz. Enter/Leertaste lädt einen belegten Platz oder speichert in einen freien. `S` speichert in den gewählten Platz. Zum Überschreiben `Y` drücken; `N` oder BREAK bricht ab. `E` löscht. |
| Statistik während der Partie | **STATS** wählen. Eine beliebige Taste führt zurück zum Brett. |
| Nach Partieende | `S` öffnet die Statistik. Der Gastgeber antwortet auf `RESTART? Y/N`. |
| Infofenster | `C` zeigt die Neuerungen (Classic und Spectranext) |

Die Menügruppen heißen **FILE · NTWRK · OFFER · THEME · STATS · INFO**. Links/Rechts wählt die Gruppe, Auf/Ab die Aktion, Enter/Leertaste bestätigt. In einer CPU-Partie heißen die Gruppen **FILE** (SAVE, LOAD), **GAME** (RESET, LEAVE), **OFFER**, **THEME**, **STATS** und **INFO** (THINK wird in Setup gewählt). **OFFER → NOTE** fügt der Stellung eine private Notiz hinzu. **THEME** enthält Brett, Figuren (ASSET), Zughinweise, Brettdrehung, Ansicht und Ton. **INFO** öffnet die Hilfe oder ABOUT. STATS bleibt beim gegnerischen Zug offen; nach Zugbestätigung werden die Werte ohne Neuzeichnen von Rahmen und Überschriften aktualisiert, während Uhren und Verbindung weiterlaufen.

</details>

<details>
<summary><strong>Textbefehle und Bauernumwandlung</strong> (<code>/draw</code>, <code>/resign</code>, <code>/takeback</code>, <code>/comment</code>)</summary>

| Eingabe | Wirkung | Verfügbarkeit |
| --- | --- | --- |
| `e2e4` | Zug in Koordinatenschreibweise senden | Qt und Spectrum |
| `/draw` | Remis anbieten | Qt und Spectrum |
| `/resign` | Partie aufgeben | Qt und Spectrum |
| `/takeback` | Rücknahme des letzten Zugs erbitten | Qt und Spectrum |
| `/comment Text` | Private Notiz zur Stellung nach Bestätigung mit Y speichern | Spectrum |
| `/save [Name]` | Stellung lokal speichern | Qt, auf dem Spectrum über FILE |
| `/load [Name]` | Wiederherstellung eines Spielstands vorschlagen | Qt, auf dem Spectrum über FILE |

Anderer Text wird als Chatnachricht gesendet. Erreicht ein Bauer die letzte Reihe, zeigt Qt die vier Figuren neben dem Zielfeld: Klicke eine an oder wähle sie mit Q/R/B/N oder den Pfeiltasten und bestätige mit **Enter**; **Esc** bricht ab. Alle Spectrum-Versionen zeigen eine Dame auf dem Zielfeld mit blinkendem Cursor: Pfeiltasten oder die gewohnten Navigationstasten wechseln zwischen Q/R/B/N, **ENTER** bestätigt und **BREAK** bricht ab. Dort nennt die Hinweiszeile Pfeiltasten und ENTER, die Eingabezeile bleibt leer. Beim Eintippen kannst du die Figur direkt angeben, etwa `e7e8n`. Die Gruppe OFFER auf dem Spectrum sendet dieselben Befehle `/takeback`, `/draw` und `/resign`. Spielt Stockfish deine Seite, lehnt Qt diese drei Befehle ab. Diese Entscheidungen liegen dann bei der Engine.

</details>

<details>
<summary><strong>Aus dem Quellcode bauen &amp; Entwicklung</strong> (<code>make tap</code>, <code>make nex</code>, <code>make test</code>, <code>make client-test</code>)</summary>

Initialisiere nach dem Klonen, Aktualisieren oder Wechseln des Branches die fixierte UartZX-Abhängigkeit:

```sh
git submodule update --init --recursive
```

Für einen neuen Checkout nutze `git clone --recurse-submodules`. Die Quellarchive von GitHub enthalten keine Submodul-Inhalte. `make uartzx-updates` listet neue UartZX-Änderungen auf, ohne die fixierte Revision zu ändern.

`make nex` benötigt auf dem Host einen C++17-Compiler (`CXX`) für den mitgelieferten TramaZX-Kompressor. Der Qt-Client benötigt Qt 6.10 oder neuer.

Der unterstützte Einstiegspunkt zum Bauen ist das Makefile im Repository:

```sh
make tap              # TAP + OVL + DAT für den Spectrum Classic
make nex              # eigenständige NEX-Datei für den Spectrum Next
make client-test      # Qt-Client bauen und testen
make test             # gemeinsame Tests und Spectrum-Tests auf dem Host
```

`make tap` schreibt die Classic-Dateien nach `release/`. Bewahre TAP, OVL und DAT zusammen auf. `make nex` schreibt das eigenständige Next-Abbild nach `release/Next/SHATRANJ.nex`.

In der [Entwicklerdokumentation](docs/README.md) findest du Build-Voraussetzungen, Architektur, Protokollspezifikationen und Prüfverfahren. Anweisungen speziell für den Desktop-Client stehen im [Qt-Leitfaden](client/README.md).

</details>

## Danksagung und Lizenz

- **BERRY-Figuren:** nach [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) von [BerryArray](https://berryarray.itch.io).
- **SPICY-Figuren:** nach [Chess Pieces](https://spicygame.itch.io/chess-pieces) von [Spicy Game](https://spicygame.itch.io).
- **PIXEL-Figuren:** nach [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) von [Ben Rosen](https://benrosen.github.io).
- **Ikkle-Schrift:** [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) von Brixdee bildet die Grundlage der kompakten Spectrum-Schrift.
- Code und Grafiken von Dritten behalten ihre ursprünglichen Lizenzen und Hinweise.

Shatranj ist freie Software unter der [GNU General Public License v3.0](LICENSE) oder später. Die Bedingungen für Drittinhalte stehen in den [Lizenzhinweisen](THIRD_PARTY_NOTICES.md).

## Autor

**M. Ignacio Monge Garcia — 2026**

Fehlermeldungen und Beiträge sind im [offiziellen Repository](https://github.com/IgnacioMonge/shatranj) willkommen.

<p align="center"><sub>Seit 2026 bringt Shatranj den ZX Spectrum zum Online-Schach.</sub></p>
