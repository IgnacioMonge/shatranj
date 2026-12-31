<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Online &amp; offline chess across the ZX Spectrum family and modern desktops.</strong><br>
  Direct TCP, MQTT, or MATCH · Built-in offline engine (CX1.2 / CX+2.0) · ZX Spectrum Classic, Next (2 MB), and Spectranext · Windows, macOS, and Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.6.2-blue" alt="Version 1.6.2">
  <img src="https://img.shields.io/badge/protocols-Direct%20TCP%20%7C%20MQTT%20%7C%20MATCH-2ea44f" alt="Protocols: Direct TCP, MQTT, and MATCH">
  <img src="https://img.shields.io/badge/desktop-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Desktop: Windows, macOS, and Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum: Classic, Next, and Spectranext">
  <img src="https://img.shields.io/badge/license-GPL--3.0--or--later-555" alt="License: GPL 3.0 or later">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><img src="https://img.shields.io/badge/Download-Shatranj%201.6.2-238636?style=for-the-badge" alt="Download Shatranj 1.6.2"></a>
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><img src="https://img.shields.io/badge/Engine-CX1.2%20%C2%B7%20CX%2B2.0-8957e5?style=for-the-badge" alt="Shatranj CX1.2 and CX+2.0 engines"></a>
</p>

---

Play two-player chess across an original 48K Spectrum, a 2 MB Spectrum Next, a Spectrum fitted with a Spectranext cartridge, or the Qt desktop client on Windows, macOS, and Linux — over Direct TCP, MQTT, or Spectranext MATCH with no account or central server. When no opponent is at hand, Shatranj plays you offline on the Spectrum itself, powered by its built-in Z80 engine ([CX1.2 / CX+2.0](https://ignaciomonge.github.io/shatranj/engine/)).

## What's new in 1.6.2

<p align="center">
  <img src="docs/screenshots/shatranj-1.6.2-update.png" alt="Automatic update in Shatranj 1.6.2: ZX Spectrum Next showing V1.6.2 AVAILABLE and the UPDATE button in Setup, beside ZX Spectrum Classic (128K) downloading the 1.6.2 single TAP with progress bar and ETA" width="880">
</p>

<p align="center">
  <img src="docs/assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj (Classic CX1.2 / Next 2 MB CX+2.0, 2,200 games, THINK off): Classic own clocks (300g each) Colossus 4.2 95.5% (280-13-7), Quirkafleeg 48K 3.3 71.5% (191-47-62), Quirkafleeg NNUE 128K 2.1 51.3% (124-60-116), Stockfish 19 2100 71.2% (188-51-61); Next 2 MB 28 MHz 1-wait (200g each) Stockfish 19 2300 85.5% (156-30-14), Quirkafleeg Next Beta 4 45.5% (55-72-73); Classic 10 s cap (300g each) Colossus 4.2 98.5% (293-5-2), Quirkafleeg 48K 3.3 54.2% (130-65-105)." width="880">
  <img src="docs/assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj (Classic CX1.2 / Next 2 MB CX+2.0, 2,200 games, THINK off): Classic own clocks (300g each) Colossus 4.2 95.5% (280-13-7), Quirkafleeg 48K 3.3 71.5% (191-47-62), Quirkafleeg NNUE 128K 2.1 51.3% (124-60-116), Stockfish 19 2100 71.2% (188-51-61); Next 2 MB 28 MHz 1-wait (200g each) Stockfish 19 2300 85.5% (156-30-14), Quirkafleeg Next Beta 4 45.5% (55-72-73); Classic 10 s cap (300g each) Colossus 4.2 98.5% (293-5-2), Quirkafleeg 48K 3.3 54.2% (130-65-105)." width="880"><br>
  <sub>Large-scale holdout confirmation (THINK off, no book): Classic CX1.2 scores 51.09% vs Quirkafleeg 128K 2.1 and 70.26% vs 48K 3.3 (8,000 games/rival, AVG10; 59.05% / 71.00% INFIN); Next 2 MB CX+2.0 scores 84.50% vs Stockfish 19 2300 @ 25k (1,000 games), 72.75% (+186.8 Elo equal-time) vs 1.6 CX+1.0, and 45.50% vs Quirkafleeg Next Beta 4 (200 games, 28 MHz 1-wait).</sub>
</p>

<p align="center">
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><strong>Shatranj CX1.2 / CX+2.0 interactive report</strong></a> ·
  <a href="docs/engine.md"><strong>Engine guide</strong></a> ·
  <a href="docs/releases/1.6.2.md"><strong>1.6.2 release notes</strong></a> ·
  <a href="CHANGELOG.md"><strong>Changelog</strong></a> ·
  <a href="#gallery--piece-sets"><strong>Gallery</strong></a> ·
  <a href="#quick-start"><strong>Quick start</strong></a>
</p>

<table>
  <tbody>
    <tr>
      <td><strong>Automatic updates for Classic, Next &amp; Desktop</strong><br>Online version check at boot, live progress bar and ETA, SHA-256 verification on SD, rollback-safe swap (<code>SHATOLD.*</code>), and direct relaunch on Classic single TAP and Next NEX (28 MHz / <code>921600</code> baud with RTS/CTS + <code>115200</code> fallback), plus HTTPS + <code>sha256:</code> atomic downloads on Desktop Qt (Spectranext updates from the web / <code>/install/</code>).</td>
      <td><strong>Single self-contained Classic TAP</strong><br><code>SHATRANJ.tap</code> (327,701 B) embeds program, assets, overlays, and all six CX1.2 neural nets — no separate <code>.OVL</code>, <code>.DAT</code>, or <code>.NET</code> files on SD; boots from any folder or 8.3 filename under esxDOS.</td>
    </tr>
    <tr>
      <td><strong>Play offline against CX1.2 &amp; CX+2.0</strong><br><code>GAME → CPU</code> runs <strong>CX1.2</strong> on Classic with divMMC (six embedded 32 KiB int8+LUT QAT neural nets, 7-slot phase clock, per-slot constants), <strong>CX1.0</strong> on Spectranext, and <strong>CX+2.0</strong> on the 2 MB Next (3×H128 Q-split NNUE across 62/64 pages, 512 KiB phase-pure TT, 24 KiB KPK bitbase, proportional phase clock). No network, no PC.</td>
      <td><strong>Ten levels &amp; THINK</strong><br>From beginner mistakes at LEVEL 0 to about 10 s/move at LEVEL 9 (Next searches up to 13 plies at 28 MHz). <strong>THINK</strong> is on by default while <strong>ANALYSIS</strong> shows the line.</td>
    </tr>
    <tr>
      <td><strong>Opening book &amp; endgames</strong><br>294 book positions, plus dedicated knowledge to mate with bishop and knight and hold classic drawn endings.</td>
      <td><strong>Save, resume &amp; review CPU games</strong><br>Ten dedicated slots with private notes (<code>OFFER → NOTE</code>). Save or resume anytime via <code>FILE → SAVE</code> / <code>FILE → LOAD</code>, or replay read-only in <strong>REVIEW</strong>.</td>
    </tr>
    <tr>
      <td><strong>Start without a network</strong><br>A Spectrum that finds no network at power-on opens Setup by itself, ready for <strong>CPU</strong> or <strong>REVIEW</strong>.</td>
      <td><strong>Redrawn 3D &amp; more hand-written Z80</strong><br>Cleaner CLASSIC and SCULPT 3D pieces on Classic and Spectranext, faster move hints, and more free memory across every Spectrum.</td>
    </tr>
  </tbody>
</table>

## Platforms and capabilities

| Client | Platforms | Network &amp; offline modes | Distribution |
| --- | --- | --- | --- |
| **Qt desktop** | Windows, macOS, Linux | Direct TCP, MQTT, Stockfish assistant, Review | Platform package or executable |
| **ZX Spectrum Classic** | 48K or 128K ZX Spectrum | Direct TCP, MQTT, CPU offline (9 plies) | `SHATRANJ.tap` (self-contained) |
| **Spectrum Next** | ZX Spectrum Next (2 MB, 28 MHz) | Direct TCP, MQTT, CPU offline (13 plies) | `SHATRANJ.nex` (self-contained) |
| **Spectranext** | ZX Spectrum with Spectranext cartridge | Direct TCP, MQTT, MATCH (fw 1.2+), CPU offline | Direct launch or guided installer from the web |

- **Every client plays every other client:** identical rules, wire protocol, legal-move hints, clocks, move history, chat, draw/resign/takeback, save/restore, and live turn statistics.
- **Resilient &amp; offline-capable:** Spectrum clients resume games interrupted by a crash, reset, or power cut; **REVIEW** replays PGNs, full Spectrum journals, and CPU saves offline, while Qt can let Stockfish play your side or inspect Qt saves.

> [!NOTE]
> **Spectrum hardware:** Network play on Classic and Next uses a supported UART-to-ESP link with ESP-AT firmware (a ZX-Uno-compatible UART requires ESP transmit flow control via CTS, configured by [NetManZX](https://github.com/IgnacioMonge/NetManZX)); MQTT/ROOM requires ESP-AT firmware supporting `AT+CIPRECVMODE` (tested with AT 1.7 and 2.x). Next uses a single NEX file and **requires 2 MB RAM** from 1.6 onwards; Spectranext uses the cartridge's own networking (firmware 1.0+, 1.2+ for MATCH). `GAME → CPU` needs no network, though Classic still needs divMMC/esxDOS to read assets, overlays, and CX1.2 neural nets from `SHATRANJ.tap`.

## Download and installation

Download ready-to-run builds of **Shatranj 1.6.2** from the [latest public release](https://github.com/IgnacioMonge/shatranj/releases/latest). Choose the desktop package for your OS, the single-TAP Classic package, or the self-contained Next NEX; the Spectranext edition launches straight from the web.

### Desktop

Download the package for Windows, macOS, or Linux, extract it if necessary, and start Shatranj. No Spectrum hardware is required for desktop-to-desktop games.

### ZX Spectrum Classic

Copy `SHATRANJ.tap` to any folder on the divMMC card and load it. Two pawns circle above `loading` while the game unpacks and stay on screen until the banner appears.

> [!NOTE]
> From 1.6.2 onwards, `SHATRANJ.tap` (`327,701` B) is self-contained (program, assets, overlays, and all six **CX1.2** neural nets — no separate `.OVL`, `.DAT`, or `.NET` files on SD) and boots from any folder or 8.3 filename under esxDOS.

### Spectrum Next

Copy `SHATRANJ.nex` to the Next SD card and launch it from the NextZXOS browser.

> [!IMPORTANT]
> **2 MB Spectrum Next required.** From Shatranj 1.6 onwards, `SHATRANJ.nex` marks 2 MB mandatory; in 1.6.2, **CX+2.0** packs its `3×H128` Q-split NNUE (`62/64` pages) across **banks 48–63 and 96–110** (`770,560` B NEX, leaving banks 64–95 for the 512 KiB TT). A 1 MB Next cannot open 1.6 or later (even for online play) and should stay on **Shatranj 1.5**.

### Spectranext cartridge

1. Update the cartridge to **Spectranext firmware 1.0 or later** (older firmware stops at `FIRMWARE OUTDATED: SEE README`), then configure the cartridge and Wi-Fi using the [official Spectranext instructions](https://docs.spectranext.net/tutorials/setting-up-mounts).
2. In the Spectranext menu, select **Load Resource URL** and enter one of these addresses:
   - `https://ignaciomonge.github.io/shatranj/` to play straight away without installing anything. Shatranj is downloaded from the web at every start, so you always run the latest release.
   - `https://ignaciomonge.github.io/shatranj/install/` to run the guided installer, which installs Shatranj in the cartridge's local storage and launches it. Afterwards, start `SHATRANJ.ZX` from local XFS; to update, load the address again.
3. Either way, your configuration and saved games stay in the cartridge's local storage. Both ways of starting share them, and updates preserve them.
4. To use **MATCH**, update to firmware **1.2 or later**. With older supported firmware, LINK offers DIRECT and MQTT and shows `MATCH NEEDS FIRMWARE 1.2+` when focused. A previously saved MATCH setup opens as DIRECT.

> [!NOTE]
> A GitHub Release ZIP is **not** a mountable Spectranext resource; enter one of the HTTPS addresses above instead.

### Automatic updates

- **Classic (single `SHATRANJ.tap`) &amp; Spectrum Next (`SHATRANJ.nex`):** Builds configured with an update host check once per online boot (`BREAK` skips; Setup **UPD** / **UPDATE** and offline CPU **INFO → UPDAT** toggle auto-check via `SHATNOUP`). Confirmed updates download over HTTP/1.0, verify SHA-256 on SD, swap safely through `SHATOLD.*` with rollback on disk error, and relaunch directly (Classic requires its canonical `SHATRANJ.tap` filename in the current folder; renamed copies prompt for manual update). Plain HTTP + SHA-256 protects against UART/SD corruption and truncated or mixed files, not an active on-path MITM. *Physical LAN OTA passed on Classic divMMC (`esxDOS 0.9.0`) and 2 MB Next KS3; `esxDOS 0.8.x`, renamed/subfolder TAP checks, Next KS2 `921600`-baud RTS/CTS, and live public-feed checks remain pending on physical hardware.*
- **Desktop Qt:** Checks the GitHub latest release over HTTPS (`api.github.com`), shows a non-modal update banner (and manual **Check for Updates** in the About dialog, plus macOS Help menu), and downloads a `sha256:`-verified installer with atomic `QSaveFile` without self-replacing the running executable.
- **Spectranext:** Out of scope for the in-app updater — web launches always fetch the latest release, and local installs update via `https://ignaciomonge.github.io/shatranj/install/`.

See [docs/update-contract.md](docs/update-contract.md) for the full contract.

## Quick start

### Play the computer

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-cpu-setup.png" alt="Spectrum Setup with GAME set to CPU, CORE CX1.0, THINK on and LEVEL 9" width="480">
</p>

1. In Setup, set **GAME** to **CPU**.
2. Choose your **COLOR** and a **LEVEL** from 0 to 9. **THINK** is on by default; switch it off if you prefer.
3. Press **START**.

**BREAK** asks the computer to play its best move so far. **EDIT** opens the in-game menu, where **FILE** saves or resumes CPU games and **GAME** resets or leaves. The [engine guide](docs/engine.md) has the controls, the levels and the full results.

### Online play (Direct TCP, MQTT, and MATCH)

1. Start Shatranj on both clients.
2. Choose **Host** on one client and **Guest** on the other, then select **Direct** or **MQTT** on both sides (or **LINK MATCH** on Spectranext).
3. For **Direct TCP**, enter the host address and port on the guest and ensure firewalls/routing allow the connection (Direct uses no MQTT broker). On macOS 12+, AirPlay Receiver uses TCP port 5000 by default: pick another port on both sides (or turn off AirPlay Receiver) when hosting Direct on a Mac.
4. For **MQTT**, enter the same broker, port, and room on both clients; the room code's second letter picks the broker (`C` HiveMQ default, `D` Mosquitto, `E` EMQX — if one is down, the host picks another and shares the new code).
5. For **MATCH (Spectranext)**, both players need firmware 1.2+ (1.4 recommended) on different public IP addresses: the host chooses **CREATE**, name and colour, then starts (`NAME (W)` or `NAME (B)`); the guest chooses **JOIN**, starts, picks the host with UP/DOWN and presses ENTER or SPACE (BREAK cancels). For a private game, the host sets **CODE ON** and shares the four-character code (also shown on the status row); the guest enters it in **CODE** before starting (`WRONG CODE` keeps the list open, and the host appears marked `*` once started). MATCH uses Shatranj's DIRECT protocol once paired; against Classic, Next, or Qt, select DIRECT or MQTT.
6. The host chooses the game color and starts; use chat or coordinate entry once the turn indicator allows your move.

## Gallery & piece sets

### 3D on the ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-classic-3d.png" alt="CLASSIC, ISOMET and SCULPT pieces in 3D on a Spectranext, each on a different board palette" width="880"><br>
  <sub>Classic and Spectranext: CLASSIC, ISOMET and SCULPT on three of the five board palettes.</sub>
</p>

### 3D on the Spectrum Next

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-next-3d.png" alt="CALIF, MPCHESS and TOTOY pieces in 3D on Spectrum Next, with red diamonds on the legal moves of the bishop on c4" width="880"><br>
  <sub>CALIF on Blue 3, MPCHESS on Green and TOTOY on Wood. Red diamonds mark the selected piece's legal moves.</sub>
</p>

### 3D on the desktop

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-desktop-3d.png" alt="The desktop client's 3D board with the Merida, California, Gioco and Kiwen-suwi piece sets" width="880"><br>
  <sub>Merida, California, Gioco and Kiwen-suwi. Enable the camera to orbit and zoom.</sub>
</p>

### Review and annotate

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-review.png" alt="Spectrum Setup with GAME set to REVIEW, and the Opera Game reviewed in 3D with its PGN comment beside the board" width="592"><br>
  <sub>GAME: REVIEW in Setup, then the Opera Game in 3D with its PGN comment under INFO.</sub>
</p>

### Piece sets and board themes

On Spectrum, choose them in Setup or under **THEME** during play. On the desktop, open **Preferences → Board**.

#### ZX Spectrum Classic and Spectranext

The Classic and Spectranext clients include three 16×16 piece sets — **BERRY**, **SPICY**, and **PIXEL** — plus five board palettes: **Classic**, **Blue**, **Green**, **Cyan**, and **Magenta**.

With **VIEW** set to **3D**, the **SET** row in Setup and **THEME → ASSET** during play offer three 3D sets: **CLASSIC** (Shatranj 2), **ISOMET** (square-base isometric pieces) and **SCULPT** (Escultura).

<p align="center">
  <img src="docs/assets/piece-sets-3d.png#gh-light-mode-only" alt="CLASSIC, ISOMET and SCULPT 3D piece sets on the ZX Spectrum board" width="760">
  <img src="docs/assets/piece-sets-3d-dark.png#gh-dark-mode-only" alt="CLASSIC, ISOMET and SCULPT 3D piece sets on the ZX Spectrum board" width="760">
</p>

<table>
  <tr>
    <th>2D piece sets</th>
    <th>Board themes</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="BERRY, SPICY, and PIXEL piece sets" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Classic, Blue, Green, Cyan, and Magenta board themes" width="620"></td>
  </tr>
</table>

#### ZX Spectrum Next

The Next client uses 16×16 hardware sprites with three Lichess-derived piece sets — **California**, **MPChess**, and **TotoY** — and five RGB333 board themes: **Black & White**, **Blue 3**, **Green**, **Brown**, and **Wood**. With **VIEW** set to **3D**, each set has its own 3D pieces on a 640×256 board.

<table>
  <tr>
    <th>Next piece sets</th>
    <th>Next board themes</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="California, MPChess, and TotoY piece sets on Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Black &amp; White, Blue 3, Green, Brown, and Wood board themes on Spectrum Next" width="620"></td>
  </tr>
</table>

#### Desktop

The Qt client offers six piece sets — **california**, **gioco**, **kiwen-suwi**, **merida**, **mpchess**, and **totoy** — and five board textures. Every set also has 3D pieces for **View: 3D board**.

## Using Shatranj & reference

The host starts the game; either player can request a draw, takeback or restoration of a compatible saved game. Moves are accepted only from the side whose turn is shown.

Games finish without an automatic rematch. Only the host asks for a new game. Spectrum shows the result, then on the next key the host sees `S:STATS  RESTART? Y/N` and the guest `S:STATS  WAITING OPPONENT`: S opens statistics, any key returns, and the host's Y requests a restart. Declining a new game, or BREAK, ends the session for both players. Qt offers **Game stats** to both players and **Restart Game** to the host. Statistics include completed-turn times and captured pieces; loaded games start a partial sample.

Review needs no connection and never changes the file. On a Spectrum, choose **REVIEW** as Setup's GAME option and choose **LOAD** to browse saved games and every `.PGN` in `/SYS/CONFIG` (`/CFG` on Spectranext), or filter with Setup's LIST. Classic and Next accept long PGN names on a FAT SD card (short alias shown, e.g. `TORNEO~2`, extension case-insensitive). TYPE identifies PGN and STJ; **F** toggles a favourite star; **O/P** or arrows step moves; **Q/A** jump to first/last; **PLAY → GOTO** jumps to a move; **AUTO** starts playback on open at the **EVERY** interval (1–99 seconds); **NOTES** shows PGN comments or STJ2 notes; **INFO** shows details; **THEME** flips, switches 2D/3D, or changes notation; **SAVE** remembers review settings. On desktop, disconnect and press **Review** to open a single-game PGN, a complete Spectrum journal, or a Qt save at its saved position.

<details>
<summary><strong>Desktop controls</strong> (Qt board, Stockfish assistant, 3D camera, manual)</summary>

| Action | Control |
| --- | --- |
| Configure a session | Select Direct or MQTT, Host or Guest, then enter the host address/port or broker/room |
| Move a piece | Click the source square and then the destination square |
| Send text or a coordinate move | Type in the chat/input line and press Enter |
| Save or restore | Use the save/load buttons or `/save [name]` and `/load [name]` |
| Inspect traffic | Open **Log** to view readable RX/TX protocol messages |
| Change appearance or your name | Open **Preferences** (gear button, Ctrl+, or Cmd+,) for board, pieces, hints, player name, and Stockfish |
| Let Stockfish play your side | Install it in **Preferences > Engine** (optionally with a pause before each move), then press the **♞** button next to the gear; it turns violet while Stockfish plays |
| See statistics | Press **Game stats** (bar-chart button) during or after the game |
| 3D view and full screen | Press **3D** at the top right. Enable the star to orbit and zoom. **F11** enlarges the board and **Esc** returns. |
| Check for updates | Click **Check for Updates** in the About dialog (or **Help → Check for Updates...** on macOS), or use the non-modal update banner |
| Read the manual | Press **?** or **F1** and select a language. [Read the desktop manual](assets/pc-client/manual/manual.en.md). |

The client remembers connection settings and recent valid Direct guest addresses. It also shows game, turn, and move clocks.

</details>

<details>
<summary><strong>Spectrum controls</strong> (Setup keys, board cursor, FILE menu, in-game tabs)</summary>

| Context | Control |
| --- | --- |
| Setup: move | Cursor Up/Down or `Q`/`A` walk the controls; Left/Right or `O`/`P` move between the two on one line (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup: change an option | Space or Enter rolls the next value in place (or triggers an action row) |
| Setup: edit a text field | Space or Enter on CODE, IP, ROOM, TIME or NAME; on an empty NAME (or JOIN's ROOM, IP or CODE) typing starts the edit, and Caps Shift + `5`-`8` or BREAK leave without typing |
| Board: move the cursor | Cursor keys (`5`/`6`/`7`/`8`) or `Q`/`A`/`O`/`P` |
| Board: select source/destination | Space |
| Open and submit text input | Enter |
| Open the in-game menu | **EDIT** (`Caps Shift` + `1` on a classic keyboard) |
| FILE menu | Choose a slot with `Q`/`A`. Enter/Space loads an occupied slot or saves to an empty one. `S` saves to the selected slot. To overwrite, press `Y`; `N` or BREAK cancels. `E` erases. |
| Statistics during play | Select **STATS**; any key returns to the board |
| After a game | `S` opens the statistics; the host answers `RESTART? Y/N` |
| About screen | `C` shows what is new (Classic and Spectranext) |

The game tabs are **FILE · NTWRK · OFFER · THEME · STATS · INFO**. Use Left/Right to choose a tab, Up/Down to select an action and Enter/Space to confirm. In a CPU game the tabs are **FILE** (SAVE, LOAD), **GAME** (RESET, LEAVE), **OFFER**, **THEME**, **STATS** and **INFO** (THINK is configured in Setup). **OFFER → NOTE** adds a private note to the position. **THEME** groups board, pieces (ASSET), hints, flip, view and sound. **INFO** opens Help or About (and **UPDAT** in offline CPU mode when an update host is configured, toggling `SHATNOUP`; online DIRECT and MQTT keep only Help and About). STATS stays open when the opponent moves and refreshes after the move is confirmed, updating the data without repainting the frame or headers. Clocks and the connection stay active while you read it.

</details>

<details>
<summary><strong>Text commands and pawn promotion</strong> (<code>/draw</code>, <code>/resign</code>, <code>/takeback</code>, <code>/comment</code>)</summary>

| Input | Result | Availability |
| --- | --- | --- |
| `e2e4` | Submit a coordinate move | Qt and Spectrum |
| `/draw` | Offer a draw | Qt and Spectrum |
| `/resign` | Resign the current game | Qt and Spectrum |
| `/takeback` | Request undo of the last move | Qt and Spectrum |
| `/comment text` | Save a private note for the current position after confirming with Y | Spectrum |
| `/save [name]` | Save the current position locally | Qt; use FILE on Spectrum |
| `/load [name]` | Request restoration of a saved position | Qt; use FILE on Spectrum |

Any other submitted text is sent as chat. When a pawn reaches its last rank, Qt shows the four pieces beside the destination: click one, or preview it with Q/R/B/N or the arrows and press **Enter**; **Esc** cancels. Every Spectrum version previews a queen on the destination with a blinking cursor: the arrows or the usual navigation keys cycle Q/R/B/N, **ENTER** confirms and **BREAK** cancels. There, the notification row shows the arrow and ENTER help; the input line stays empty. Typed moves can still specify the piece, such as `e7e8n`. The Spectrum menu's OFFER group sends the same `/takeback`, `/draw`, and `/resign` commands. While Stockfish plays your side, Qt refuses those three: the decisions belong to the engine.

</details>

<details>
<summary><strong>Build from source &amp; development guides</strong> (<code>make tap</code>, <code>make nex</code>, <code>make test</code>, <code>make client-test</code>)</summary>

Initialize the pinned UartZX submodule after cloning, pulling or switching branches (`cx-engine` is bundled in the public source tree):

```sh
git submodule update --init --recursive
```

For a new checkout, use `git clone --recurse-submodules`. GitHub source archives omit submodule contents. Run `make uartzx-updates` to list upstream changes while keeping the pinned revision.

`make nex` uses a C++17 host compiler (`CXX`) to build the bundled TramaZX compressor. The Qt client needs Qt 6.10 or later.

The repository Makefile is the supported entry point:

```sh
make tap              # self-contained classic SHATRANJ.tap (program + DAT + OVL + 6 CX1.2 nets)
make nex              # self-contained Spectrum Next NEX (2 MB, CX+2.0)
make client-test      # Qt build and tests
make test             # shared and Spectrum host tests
```

`make tap` writes the self-contained Classic image to `release/SHATRANJ.tap`. `make nex` writes the self-contained Next image to `release/Next/SHATRANJ.nex`.

See the [developer documentation](docs/README.md) for build requirements, architecture, protocol specifications, and validation. Desktop-specific build instructions are in the [Qt client guide](client/README.md).

</details>

## Credits and license

- **BERRY pieces:** based on [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) by [BerryArray](https://berryarray.itch.io).
- **SPICY pieces:** based on [Chess Pieces](https://spicygame.itch.io/chess-pieces) by [Spicy Game](https://spicygame.itch.io).
- **PIXEL pieces:** based on [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) by [Ben Rosen](https://benrosen.github.io).
- **Ikkle font:** [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) by Brixdee, used as the basis for the compact Spectrum UI text.
- Third-party source and art retain their upstream licenses and notices.

Shatranj is free software released under the [GNU General Public License v3.0 or later](LICENSE). Third-party terms are listed in [the notices file](THIRD_PARTY_NOTICES.md).

## Author

**M. Ignacio Monge Garcia — 2026**

Issues and contributions are welcome in the [official repository](https://github.com/IgnacioMonge/shatranj).

<p align="center"><sub>Connecting the ZX Spectrum to online chess since 2026.</sub></p>
