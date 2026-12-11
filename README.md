<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Online chess across the ZX Spectrum family and modern desktops.</strong><br>
  Direct TCP or MQTT · ZX Spectrum Classic, Next, and Spectranext · Windows, macOS, and Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.5-blue" alt="Version 1.5">
  <img src="https://img.shields.io/badge/protocols-Direct%20TCP%20%7C%20MQTT-2ea44f" alt="Protocols: Direct TCP and MQTT">
  <img src="https://img.shields.io/badge/desktop-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Desktop: Windows, macOS, and Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum: Classic, Next, and Spectranext">
  <img src="https://img.shields.io/badge/license-GPL--2.0-555" alt="License: GPL 2.0">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a><br>
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest">Download</a> ·
  <a href="docs/README.md">Developer documentation</a> ·
  <a href="client/README.md">Qt client guide</a>
</p>

---

Shatranj lets two people play network chess from an original 48K Spectrum, a
Spectrum Next, a Spectrum fitted with a Spectranext cartridge, or the Qt
desktop client on Windows, macOS, and Linux. Every client uses the same game
protocol and chess rules, so any supported platform can play against any other.

Play Spectrum-to-Spectrum, Spectrum-to-desktop, or desktop-to-desktop. Use a
direct connection when the guest can reach the host, or meet in an MQTT room
when a direct connection is impractical. No account or central game server is
required.

## Why Shatranj

|  |  |
| --- | --- |
| **Play** | Spectrum ↔ Spectrum, Spectrum ↔ desktop, or desktop ↔ desktop |
| **Connect** | Direct TCP, MQTT through a shared broker and room, or MATCH on Spectranext |
| **Platforms** | ZX Spectrum Classic, Spectrum Next, Spectranext, Windows, macOS, and Linux |
| **In game** | Legal-move hints, clocks, history, chat, draw, resign, takeback, save/restore, and current-game statistics |
| **Review** | Replay a PGN or a complete Spectrum journal offline. Open a Qt save to view its position. |
| **Stockfish** | The desktop client can let Stockfish play your side against any opponent |
| **Resilient** | Spectrum clients resume a game interrupted by a crash, reset, or power cut |
| **Consistent play** | The same rules, protocol, and session behavior on every client |
| **Native retro builds** | TAP + OVL + DAT for Classic and Spectranext; one self-contained NEX for Next |

## What's new in 1.5 — Move by Move

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/screenshots/shatranj-1.5-hero.png">
    <img src="docs/screenshots/shatranj-1.5-hero.webp" alt="Morphy's Opera Game played live in 3D on a ZX Spectrum Classic, a Spectrum Next and the desktop client" width="880">
  </picture>
</p>

- **3D on every screen.** Classic and Spectranext draw CLASSIC, ISOMET and SCULPT pieces. The Next gives CALIF, MPCHESS and TOTOY their own 3D models. On the desktop, orbit the camera and zoom. Switch VIEW in Setup or during play.
- **Review games offline.** Step through a PGN or a saved Spectrum game, move by move, on Spectrum or desktop. On Spectrum, **GOTO** jumps to a move, **AUTO** plays the game back and **F** stars a favourite.
- **Private notes.** On Spectrum, **OFFER → NOTE** pins a note to the position. It is saved with the game and appears again when you review it on Spectrum or desktop.
- **Promote to any piece on Spectrum.** Preview queen, rook, bishop or knight on the square, then confirm.
- **Sound and live statistics.** AY cues, or the 48K speaker, announce your opponent's move, check, offers and chat. On Classic and Next, **STATS** stays open while you play.
- **Easier to meet.** If an MQTT broker is down, the host picks one of two backups and shares the new room code. Spectranext MATCH games can be private with a four-character code.
- **Six languages.** The desktop manual (**F1**) and this guide come in English, Spanish, French, German, Chinese and Japanese.

<p align="center">
  <a href="docs/releases/1.5.md"><strong>1.5 release notes</strong></a> ·
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><strong>Download Shatranj 1.5</strong></a>
</p>

## Contents

- [What's new in 1.5 — Move by Move](#whats-new-in-15--move-by-move)
- [Platforms and protocols](#platforms-and-protocols)
- [Download](#download)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Gallery](#gallery)
- [Piece sets and board themes](#piece-sets-and-board-themes)
- [Using Shatranj](#using-shatranj)
- [Build from source](#build-from-source)
- [Development](#development)
- [Credits and license](#credits-and-license)

## Platforms and protocols

| Client | Platforms | Network modes | Distribution |
| --- | --- | --- | --- |
| Qt desktop | Windows, macOS, Linux | Direct TCP, MQTT | Platform package or executable |
| ZX Spectrum Classic | 48K or 128K ZX Spectrum | Direct TCP, MQTT | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| Spectrum Next | ZX Spectrum Next | Direct TCP, MQTT | `SHATRANJ.nex` |
| Spectranext | ZX Spectrum with Spectranext cartridge | Direct TCP, MQTT, MATCH (firmware 1.2+) | Direct launch or guided installer from the web |

Direct TCP is a peer connection: the guest must be able to reach the host's
address and port. MQTT avoids requiring a direct inbound connection; both
clients connect to the same broker and room instead.

### Spectrum hardware

Network play on Classic and Next uses a supported UART-to-ESP link with ESP-AT
firmware. The Classic build also needs divMMC/esxDOS to load its OVL and
DAT companions. A ZX-Uno-compatible UART requires ESP transmit flow control
via CTS; [NetManZX](https://github.com/IgnacioMonge/NetManZX) configures the
required setting. The Next release is self-contained, so only its NEX file
needs to be copied. The Spectranext edition uses the cartridge's own
networking, requires cartridge firmware 1.0 or later (1.2+ for MATCH), and
starts from its web address, either directly or through a guided installer.

## Download

Download ready-to-run builds from the
[latest public release](https://github.com/IgnacioMonge/shatranj/releases/latest).
Choose the desktop package for your operating system, the three-file Classic
set, or the self-contained Next NEX. The Spectranext edition starts from its
web address instead; see [Spectranext cartridge](#spectranext-cartridge).

## Installation

### Desktop

Download the package for Windows, macOS, or Linux, extract it if necessary,
and start Shatranj. No Spectrum hardware is required for desktop-to-desktop
games.

### ZX Spectrum Classic

Copy `SHATRANJ.tap`, `SHATRANJ.OVL`, and `SHATRANJ.DAT` into the same directory
on the divMMC card, keep their names unchanged, and load `SHATRANJ.tap`.

### Spectrum Next

Copy `SHATRANJ.nex` to the Next SD card and launch it from the NextZXOS browser.

### Spectranext cartridge

1. Update the cartridge to **Spectranext firmware 1.0 or later** (older
   firmware stops at `FIRMWARE OUTDATED: SEE README`), then configure the
   cartridge and Wi-Fi using the
   [official Spectranext instructions](https://docs.spectranext.net/tutorials/setting-up-mounts).
2. In the Spectranext menu, select **Load Resource URL** and enter one of these
   addresses:
   - <code>https://ignaciomonge.github.io/shatranj/</code> to play straight
     away without installing anything. Shatranj is downloaded from the web at
     every start, so you always run the latest release.
   - <code>https://ignaciomonge.github.io/shatranj/install/</code> to run the
     guided installer, which installs Shatranj in the cartridge's local storage and
     launches it. Afterwards, start `SHATRANJ.ZX` from local XFS; to update,
     load the address again.
3. Either way, your configuration and saved games stay in the cartridge's
   local storage. Both ways of starting share them, and updates preserve them.
4. To use **MATCH**, update to firmware **1.2 or later**. With older supported
   firmware, LINK offers DIRECT and MQTT and shows `MATCH NEEDS FIRMWARE 1.2+`
   when focused. A previously saved MATCH setup opens as DIRECT.

A GitHub Release ZIP is not a mountable Spectranext resource; enter one of the
HTTPS addresses above instead.

## Quick start

1. Start Shatranj on both clients.
2. Choose **Host** on one client and **Guest** on the other.
3. Select **Direct** or **MQTT** on both sides.
4. For Direct, enter the host address and port on the guest. For MQTT, enter
   the same broker, port, and room on both clients.
5. The host chooses the game color and starts the game. The guest waits for the
   connection and then plays when the turn indicator allows it.
6. Use the chat panel or the Spectrum text input to communicate during the game.

### MATCH (Spectranext)

Both players need a Spectranext cartridge with firmware 1.2 or later (1.4
recommended), on different public IP addresses. In Setup, select
**LINK MATCH**. The host
chooses **CREATE**, a name and a colour, then starts; its lobby entry shows
`NAME (W)` or `NAME (B)`. The other player chooses **JOIN**, starts, selects
that host with UP/DOWN and presses ENTER or SPACE. BREAK cancels.

For a private game, the host sets **CODE ON** in Setup and shares the
four-character code it shows, which also stays on the status row. The guest
types that code in **CODE** before starting; the host appears in the list,
marked `*`, once it presses START. A wrong code keeps the list open with
`WRONG CODE`.

MATCH pairs the cartridges through the firmware service, then uses Shatranj's
DIRECT game protocol. To play against Classic, Next or Qt, select DIRECT or
MQTT on both clients.

### Direct TCP

The host listens on the configured TCP port. Share that endpoint with the
guest and make sure firewalls and routing allow the connection. Direct mode
does not use an MQTT broker.

### MQTT

Both clients connect to the same broker and room. MQTT is useful when a direct
peer connection is inconvenient, provided both clients can reach that broker.
The room code's second letter picks the broker: `C` HiveMQ (default), `D`
Mosquitto or `E` EMQX. If one is down, the host picks another and shares the
new code.

## Gallery

### 3D on the ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-classic-3d.png" alt="CLASSIC, ISOMET and SCULPT pieces in 3D on ZX Spectrum Classic, each on a different board palette" width="880"><br>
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

## Piece sets and board themes

On Spectrum, choose them in Setup or under **THEME** during play. On the
desktop, open **Preferences → Board**.

### ZX Spectrum Classic and Spectranext

The Classic and Spectranext clients include three 16×16 piece sets — **BERRY**,
**SPICY**, and **PIXEL** — plus five board palettes: **Classic**, **Blue**,
**Green**, **Cyan**, and **Magenta**.

With **VIEW** set to **3D**, the **SET** row in Setup and the in-game menu
offers **CLASSIC** (Shatranj 2), **ISOMET** (square-base isometric pieces) and
**SCULPT** (Escultura).

<table>
  <tr>
    <th>Piece sets</th>
    <th>Board themes</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="BERRY, SPICY, and PIXEL piece sets" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Classic, Blue, Green, Cyan, and Magenta board themes" width="620"></td>
  </tr>
</table>

### ZX Spectrum Next

The Next client uses 16×16 hardware sprites with three Lichess-derived piece
sets — **California**, **MPChess**, and **TotoY** — and five RGB333 board themes:
**Black & White**, **Blue 3**, **Green**, **Brown**, and **Wood**. With
**VIEW** set to **3D**, each set has its own 3D pieces on a 640×256 board.

<table>
  <tr>
    <th>Next piece sets</th>
    <th>Next board themes</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="California, MPChess, and TotoY piece sets on Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Black & White, Blue 3, Green, Brown, and Wood board themes on Spectrum Next" width="620"></td>
  </tr>
</table>

### Desktop

The Qt client offers six piece sets — **california**, **gioco**,
**kiwen-suwi**, **merida**, **mpchess**, and **totoy** — and five board
textures. Every set also has 3D pieces for **View: 3D board**.

## Using Shatranj

The host starts the game; either player can request a draw, takeback or
restoration of a compatible saved game. Moves are accepted only from the
side whose turn is shown.

Games finish without an automatic rematch. Only the host asks for a new
game. Spectrum shows the result, then on the next key the host sees
`S:STATS  RESTART? Y/N` and the guest `S:STATS  WAITING OPPONENT`: S opens
statistics, any key returns, and the host's Y requests a restart. Declining a
new game, or BREAK, ends the session for both players. Qt offers
**Game stats** to both players and **Restart Game** to the host. Statistics include completed-turn times
and captured pieces; loaded games start a partial sample.

### Reviewing a game

Review needs no connection and never changes the file. On a Spectrum, choose
**REVIEW** as Setup's GAME option and choose **LOAD**. The list shows your saved
games and every `.PGN` copied into `/SYS/CONFIG` (`/CFG` on Spectranext), or
only one kind with Setup's LIST. Classic and Next accept long PGN names on a
FAT SD card. The list shows the card's short alias, such as `TORNEO~2`, and
recognizes the extension in any letter case. TYPE identifies PGN and STJ files. Press
**F** to mark or unmark a favourite. A star appears before its name.
O/P or the arrows step through the moves, Q/A jump to the first or last
position. Open **PLAY → GOTO** to jump to a move. **AUTO** starts playback
when the game opens and **EVERY** sets the interval (1–99 seconds).
**NOTES** shows PGN comments or saved STJ2 notes. **INFO** shows game details.
Under **THEME** you can flip the board, switch between 2D and 3D or change
notation. **SAVE** remembers the review settings.

On the desktop, disconnect and press **Review**. Choose a PGN with one game
from the normal starting position, or a complete Spectrum journal to replay
its moves. A save made by Qt opens at its saved position.

### Desktop controls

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
| Read the manual | Press **?** or **F1** and select a language. [Read the desktop manual](assets/pc-client/manual/manual.en.md). |

The client remembers connection settings and recent valid Direct guest
addresses. It also shows game, turn, and move clocks.

### Spectrum controls

| Context | Control |
| --- | --- |
| Setup: move | Cursor Up/Down or `Q`/`A` walk the controls; Left/Right or `O`/`P` move between the two on one line (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup: change an option | Space or Enter rolls the next value in place and confirms it; on a row not yet answered it confirms the value shown and moves on |
| Setup: edit a text field | Space or Enter on CODE, IP, ROOM, TIME or NAME; on an empty NAME (or JOIN's ROOM, IP or CODE) typing starts the edit, and Caps Shift + `5`-`8` or BREAK leave without typing |
| Board: move the cursor | Cursor keys (`5`/`6`/`7`/`8`) or `Q`/`A`/`O`/`P` |
| Board: select source/destination | Space |
| Open and submit text input | Enter |
| Open the in-game menu | **EDIT** (`Caps Shift` + `1` on a classic keyboard) |
| FILE menu | Choose a slot with `Q`/`A`. Enter/Space loads an occupied slot or saves to an empty one. `S` saves to the selected slot. To overwrite, press `Y`; `N` or BREAK cancels. `E` erases. |
| Statistics during play (Classic/Next) | Select **STATS**; any key returns to the board |
| After a game | `S` opens the statistics; the host answers `RESTART? Y/N` |
| About screen | `C` shows what is new (Classic and Spectranext) |

The game tabs are **FILE · NTWRK · OFFER · THEME · STATS · INFO**.
Use Left/Right to choose a tab, Up/Down to select an action and Enter/Space to confirm. **OFFER → NOTE** adds a private note to the position. **THEME** groups board, pieces (ASSET), hints, flip, view and sound. **INFO** opens Help or About.
STATS stays open when the opponent moves and refreshes after the move is
confirmed, updating the data without repainting the frame or headers.
Clocks and the connection stay active while you read it.

### Text commands

| Input | Result | Availability |
| --- | --- | --- |
| `e2e4` | Submit a coordinate move | Qt and Spectrum |
| `/draw` | Offer a draw | Qt and Spectrum |
| `/resign` | Resign the current game | Qt and Spectrum |
| `/takeback` | Request undo of the last move | Qt and Spectrum |
| `/comment text` | Save a private note for the current position after confirming with Y | Spectrum |
| `/save [name]` | Save the current position locally | Qt; use FILE on Spectrum |
| `/load [name]` | Request restoration of a saved position | Qt; use FILE on Spectrum |

Any other submitted text is sent as chat. Moving a pawn to its last rank
previews a queen on the destination with a blinking cursor, in Qt and on
every Spectrum target. Use the arrows (or, on Spectrum, the usual
navigation aliases) to cycle Q/R/B/N, **ENTER** to confirm, or **Esc** (Qt)
/ **BREAK** (Spectrum) to cancel. The notification row shows the arrow and
ENTER help; the input line stays empty. Typed moves can still specify the piece,
such as `e7e8n`. The Spectrum
menu's OFFER group sends the same `/takeback`, `/draw`, and `/resign`
commands. While Stockfish plays your side, Qt refuses those three: the
decisions belong to the engine.

## Build from source

Initialize the pinned UartZX dependency after cloning, pulling or switching branches:

```sh
git submodule update --init --recursive
```

For a new checkout, use `git clone --recurse-submodules`. GitHub source archives
omit submodule contents. Run `make uartzx-updates` to list upstream changes
while keeping the pinned revision.

The repository Makefile is the supported entry point:

```sh
make tap              # classic TAP + OVL + DAT
make nex              # self-contained Spectrum Next NEX
make client-test      # Qt build and tests
make test             # shared and Spectrum host tests
```

`make tap` writes the Classic files to `release/`; keep its TAP, OVL, and DAT
together. `make nex` writes the self-contained Next image to
`release/Next/SHATRANJ.nex`.

## Development

See the [developer documentation](docs/README.md) for build requirements,
architecture, protocol specifications, and validation. Desktop-specific build
instructions are in the [Qt client guide](client/README.md).

## Credits and license

- **BERRY pieces:** based on [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) by [BerryArray](https://berryarray.itch.io).
- **SPICY pieces:** based on [Chess Pieces](https://spicygame.itch.io/chess-pieces) by [Spicy Game](https://spicygame.itch.io).
- **PIXEL pieces:** based on [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) by [Ben Rosen](https://benrosen.github.io).
- **Ikkle font:** [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) by Brixdee, used as the basis for the compact Spectrum UI text.
- Third-party source and art retain their upstream licenses and notices.

Shatranj is free software released under the
[GNU General Public License v2.0](LICENSE). Third-party terms are listed in
[the notices file](THIRD_PARTY_NOTICES.md).

## Author

**M. Ignacio Monge Garcia — 2026**

Issues and contributions are welcome in the
[official repository](https://github.com/IgnacioMonge/shatranj).

<p align="center"><sub>Connecting the ZX Spectrum to online chess since 2026.</sub></p>
