# Shatranj manual

Shatranj is a network chess client. This desktop program plays against
another Shatranj desktop client or against a ZX Spectrum, ZX Spectrum Next or
SpectraNext running Shatranj, over your local network (Direct) or over the
Internet (MQTT).

## Getting started

1. Agree with your opponent on how to connect: **Direct** on the same network,
   or **MQTT** through the Internet.
2. One of you is the **Host** and the other is the **Guest**. The host chooses
   the colours and starts each game.
3. Fill in the first row (connection), choose your role in the second row and
   press **Connect**.
4. When both sides are linked, the host presses **Start Game**.

Open **Preferences** (gear button, or Ctrl+, / Cmd+,) to set your name, the
board and pieces, and the Stockfish engine. Press **?** or F1 at any time to
open this manual. Choose your language at the top of the window.

## Connecting

### Direct (local network)

- **Host**: select `Direct` and `Host`. The address field shows your local IP;
  give it to your opponent. The default port is 5000. Press **Connect**: the
  client waits for the guest ("LISTENING").
- **Guest**: select `Direct` and `Guest`, type the host's IP and port and press
  **Connect**. Recent addresses are remembered in the list next to the field.

### MQTT (Internet)

- Both players select `MQTT` and use the same **room** code: `N`, a broker
  letter and four hexadecimal digits, for example `NC1A2B`. The letter picks
  the broker (port 1883): `C` `broker.hivemq.com`, `D` `test.mosquitto.org`,
  `E` `broker.emqx.io`.
- The host can pick another broker from the list in the **HOST** field if one
  is down; the room code changes with it. Typing the code sets the guest's
  broker.
- One player joins as **Host** and the other as **Guest**.

When the opponent is ready, the bottom bar ends with `VS ZX`, `VS NXT`,
`VS SPCX`, `VS PC`, `VS MAC` or `VS LNX`, showing which machine you play
against. Press **Disconnect** to leave.

### Spectranext MATCH

Shatranj 1.4 adds MATCH on Spectranext cartridges with firmware 1.2 or later.
It pairs two cartridges through their firmware service. The desktop client
continues to use Direct or MQTT; choose one of those modes on both sides
when playing desktop-to-Spectranext.

## Playing

- On your turn, click the piece and then the target square. Legal targets are
  highlighted when hints are enabled. You can also type a move such as `e2e4`
  (or `e7e8q` for a promotion) in the message box.
- When a pawn reaches its last rank by clicking, four pieces appear beside
  the destination. Click one to send the move. Use **Q/R/B/N** or the arrow
  keys to preview a piece on the destination and **Enter** to send it.
  **Esc** or the close button cancels. The opponent's ACK commits the move.
- The message box sends chat to your opponent (up to 42 characters). Enter
  sends the line.
- Commands typed in the message box:

  ```text
  /draw         offer a draw
  /resign       resign the current game
  /takeback     ask to undo the last move
  /save [name]  save the position on this computer
  /load [name]  load a saved position and ask the opponent to restore it
  ```

- The buttons under the message box ask for a takeback, a reset or a draw.
- The clocks show the game time and the time of the current move.
- The bar-chart button shows the game statistics over the board; press it
  again to hide them.
- After the game, the host may press **Restart Game**. The guest must accept;
  declining ends the session for both players.

## Saving and loading

Takeback, Draw, Reset and Load requests give the opponent **60 seconds** to
answer Y/N. If nobody answers, the requester withdraws the question.
The current game stays connected even if the withdrawal reply is lost. The
remote question also expires automatically. A crossed acceptance is completed
before the next move commits, keeping both positions synchronized. Load's
deadline covers approval, before the position is transferred. Older peers may
need their operator to close a question that they cannot withdraw automatically.

- `/save` (or the save button) stores the position in the first free slot;
  `/save name` stores it as `name.stj` and asks before replacing an existing
  file. Named saves load with `/load name`. Saves live in
  `Documents/Shatranj/Saves`.
- `/load name` (or the load button) proposes that position to your opponent.
  The opponent must accept, and the host must play the same colour as in the
  saved game. It also opens `.stj` saves copied from a Spectrum.
- Statistics restart from the loaded position.

### Importing PGN and reviewing a game

With no active connection or game, press **Review** and open a `.pgn` or `.stj`
file. The window is read-only: **First**, **Previous**, **Next** and **Last**
navigate the positions; the left/right arrows, **Home** and **End** work too.
Close the window to return to the application. Review does not change the
source file or send moves to an opponent.

PGN supports one orthodox game from the initial position and checks every move
for legality. Comments and analysis variations are skipped; FEN starts and
multiple-game files are rejected. Limits are 1 MiB and 32,767 plies. A complete
Spectrum STJ1 or STJ2 journal provides replayable history. STJ2 can also show
the players, result, duration and a private note for the current position.
Qt writes STJ2 snapshots with game information. Its own saves and partial
journals open at the saved position.

## Preferences

**OK** saves your preferences. **Cancel** discards edits to those settings.
Installing, updating or uninstalling Stockfish changes the files on your
computer immediately.

### Board

Chessboard texture, piece set and legal-move hints. These can be changed at
any time, even during a game.

The **3D board** box on the **View** row, or the **3D** button in the board's
top right corner (**2D** while in 3D), shows the board in perspective, as
VIEW 3D does on the Spectrum: the chosen texture in a frame of the board's
colour, seen from behind your side, and the chosen piece set as solid pieces
with light, highlights and shadows (california, mpchess and totoy keep the
shapes of the Next).
Click a piece or a square to move. Clicking the visible part of a piece picks
that piece, even where it covers the square behind it. With the board focused,
the arrow keys move a dashed cursor and Enter or Space plays its square. Flip
and typed moves work as in 2D.

The board's corner buttons stay in the same place in 2D and 3D: flip at the
bottom left, full screen at the bottom right, and the view buttons from the top
right corner leftwards. In 3D, next to **2D**, the four-point star turns on
camera moves: while it is lit, drag the board with either mouse button to walk
the camera around it and up or down, and the wheel moves it closer or further;
a click still plays. Turn it off and the camera stays put while you play. The
house, shown once the camera has moved, brings it back behind your side.

The full-screen button, or F11, shows the board full screen in 2D or 3D: the
board takes the screen, with the move list and the chat in a strip on the
right. F11 or Esc returns to the normal window. With merida the 3D pieces are a
classic Staunton set.

### Player

Your name, up to ten characters from `A-Z`, `0-9`, `-` and `_`. Your opponent
sees it in the header of the move list. `STOCKFISH` is reserved for the
engine. This tab is locked while you are connected.

### Engine

Installs, updates and removes Stockfish, sets its level and the pause before
each of its moves, and shows or hides the Stockfish button (♞) in the main
window. This tab is locked while you are connected. See the next section.

## Playing with Stockfish

Stockfish is a free, open-source chess engine. Shatranj can let it play your
side against any opponent, including a ZX Spectrum.

### Installing and removing

- **Install / Update to latest** downloads the latest official release for
  your computer from GitHub, checks its SHA-256 fingerprint and installs it
  for your user only. Nothing is installed system-wide.
- **Uninstall** deletes the downloaded engine.
- **Locate existing** uses a Stockfish you already have. Only engines that
  identify themselves as Stockfish are accepted.

### Letting Stockfish play

Press the **♞** button next to the gear: it turns violet and the bottom bar
shows `STOCKFISH L5`. Press it again to play yourself. The button appears
once Stockfish is installed and can be hidden with **Show Stockfish in the
main window** in Preferences, Engine tab. The
**level**, from 0 (weakest) to 20 (strongest), is set in that tab. The board frame then turns violet and the turn indicator reads `STOCKFISH THINKING`.
**Connect** stays disabled until the engine is ready.

Stockfish answers almost at once, which leaves your opponent no time to ask
for a takeback. **Pause before each move**, in the same tab, makes it wait
from 0 to 30 seconds (0, the default, means no pause) before each move is
sent; the turn indicator keeps reading `STOCKFISH THINKING` meanwhile. A
takeback, a restart, a load, a disconnection or the end of the game discards
the waiting move, and Stockfish thinks again about the new position. An
opponent's draw or takeback request answered during the pause starts it
again.

While Stockfish plays you cannot move pieces yourself, ask for a takeback,
offer a draw or resign: those buttons leave the window and `/takeback`,
`/draw` and `/resign` are refused. You can still chat and answer the draw
and takeback requests your opponent sends. If Stockfish stops (the turn
label shows `STOCKFISH STOPPED`), `/resign` is available again.

### What your opponent sees

Shatranj never lets the engine pass for a person:

- Your name is replaced by `STOCKFISH` in the opponent's move list.
- Once per session, when the first game starts or a saved game is restored,
  the opponent's chat shows a line such as
  `STOCKFISH 19 PLAYS WHITE - LEVEL 5`.
- The choice and the level cannot be changed during a session.

### Licence

Stockfish is distributed under the GNU GPL version 3 by the Stockfish
developers (stockfishchess.org). Shatranj downloads it unmodified from the
official releases page and runs it as a separate program. Shatranj is not
affiliated with the Stockfish project.

## Playing against a ZX Spectrum

A ZX Spectrum, Spectrum Next or SpectraNext running Shatranj connects in the
same way as a desktop client:

- **Direct**: the Spectrum can be host or guest. Use the IP shown on its
  connection screen, or give it your local IP when it is the guest.
- **MQTT**: both sides use the same broker and room code.

Promotion choices use the same move protocol on desktop and Spectrum. Names, chat and
announcements from Stockfish appear on the Spectrum screen as on the desktop.

## Troubleshooting

- **Windows Firewall asks for permission when you host**: Windows asks once
  per program the first time it listens for connections. Choose **Allow** if
  opponents on your network must reach you. Games on the same computer
  (`127.0.0.1`) work either way.
- **CONNECT FAILED**: check the IP and port, that the host is listening, and
  that both machines are on the same network.
- **HOST BUSY**: the host already has a guest.
- **MQTT does not link**: check that both players use the same broker and the
  same room code, and that one is host and the other guest.
- **Stockfish could not be downloaded**: check your Internet connection, or
  use **Locate existing** with a Stockfish you already have.
- The **Log** button shows the raw messages exchanged, which helps when
  reporting a problem.
