# Changelog

Changes to Shatranj that affect players and people building it from source
are documented here.

---

## [Unreleased]

## [1.5] - 2026-12-11 - Move by Move

### Added

- 3D boards on every client. Classic and Spectranext draw a 3D board on the
  ULA with the CLASSIC, ISOMET and SCULPT pieces; if Classic cannot load the
  3D image, VIEW reports
  `3D VIEW UNAVAILABLE` and stays in 2D. The Next draws a 640×256 Layer 2
  board where CALIF, MPCHESS and TOTOY have their own 3D models. Choose VIEW
  in Setup or under THEME during play; legal-move hints stay visible over
  the pieces.
- The desktop client has a 3D board: press the 2D/3D button at the top right
  of the board or choose **View: 3D board** in Preferences > Board. With the
  camera button on, drag to orbit and use the wheel to zoom; the home button
  restores the view. All six piece sets have 3D models; merida uses the
  MIT-licensed Staunton models by clarkerubber. The full-screen button or F11
  gives the board, in 2D or 3D, the whole screen with moves and chat beside
  it; F11 or Esc returns.
- Offline game review on Spectrum and desktop. On the Spectrum, choose
  `GAME REVIEW` in Setup and then LOAD. REVIEW GAMES lists your saves and every
  `.PGN` in `/SYS/CONFIG` (`/CFG` on Spectranext), filtered by LIST (`ALL`,
  `PGN`, `SAVED`), with the date, time and type of each file. F stars a
  favourite and E erases the selected file after `Erase? Y/N`. Classic and
  Next open long PGN names through their FAT alias, in any letter case.
- The Spectrum review screen shows the move list beside the board. O/P step
  one half-move and Q/A jump to either end. The `FILE PLAY THEME HELP` menu
  offers START/STOP playback, GOTO a move number, flip, notation, board,
  pieces and 2D/3D. AUTO starts playback when a game opens and EVERY sets the
  pause (1–99 seconds, 3 by default). NOTES shows PGN comments and saved
  notes; INFO shows players, result, move count and duration. SAVE in Setup
  remembers these options.
- On the desktop, disconnect and press **Review** to open a PGN or a
  Spectrum save. A PGN must hold one game from the standard starting
  position; review follows its main line, castling is written `O-O` or
  `O-O-O`, and FEN starts or several games are rejected.
- Saved games use the STJ2 format, which adds the players, link, start time
  and result. Private notes: **OFFER → NOTE** or `/comment text` attaches up
  to 32 characters to the current position (64 notes per game) after `Save
  note? Y/N`; `/comment` alone deletes the note. Notes are never sent to the
  opponent and appear when the game is reviewed. STJ1 saves still open.
- `examples/games/` holds an annotated four-move mate and a Spanish opening,
  each as PGN and STJ2, and four saves one move from promotion.
- Promotion to any piece on the Spectrum: the chosen piece appears on the
  destination, the arrows cycle Q/R/B/N, ENTER plays the move and BREAK
  cancels. The desktop shows the four pieces beside the destination: click
  one, or preview with Q/R/B/N or the arrows and press Enter; Esc cancels.
- Sound cues on Classic, Next and Spectranext: the opponent's move, check,
  mate, the end of the game, offers, chat, the link ready or lost and a
  rejected move. Machines without an AY use the speaker. Setup's SOUND ON/OFF
  is saved, and THEME → MUTE/SOUND switches the cues during play.
- Classic and Next have a STATS tab during play. It stays open while the
  game goes on and lists captured pieces as initials.
- An on-screen Help manual on every Spectrum: an index and seven topics,
  opened from Setup, from **INFO → HELP** during play and from REVIEW's HELP.
- In the in-game FILE browser, `S` saves to the selected slot; an occupied
  slot asks `Y` to overwrite, and `N` or BREAK cancels. An overwrite cut
  short by a power loss is cleaned up on the next FILE listing.
- MQTT backup brokers. The room code's second letter selects HiveMQ (`C`, the
  default), Mosquitto (`D`) or EMQX (`E`). If a broker is down, the host picks
  another and shares the new code. The Spectrum shows the broker beside ROOM
  in Setup; the desktop lists the brokers in the HOST field's menu. `D` and
  `E` rooms need 1.5 on both sides; `NC` rooms still work with 1.4.
- Private Spectranext MATCH games. The host sets **CODE ON** in Setup and
  shares the four-character code shown there and on the status row; the
  guest types it under JOIN before START. A wrong code keeps the host list
  open with `WRONG CODE`. Public MATCH still needs firmware 1.2+; private
  games need firmware with joining codes, and firmware 1.4 is recommended.
- The Spectrum move list marks the last move of a drawn game with `=` and of
  a resigned game with `$`.
- A 128K Classic keeps overlays, piece sets and review data in RAM, so play
  and review read the SD card far less, and the banner shows `(128K)`. A 48K
  keeps the most used overlays in divMMC RAM.
- The desktop client lets you browse earlier chat messages without losing
  your draft, keeps the final clocks on screen and in saves, saves `/save`
  without a name into the first free slot, asks before overwriting a save or
  closing the window during a session, and opens `.stj` saves copied from a
  Spectrum.

### Changed

- Spectrum Setup shows one label and one value per row. The arrows only
  move: Up/Down walk the rows and Left/Right cross the paired controls
  (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT). Enter or Space
  confirms an unanswered row or rolls to the next value. Typing on an empty
  NAME, or JOIN's empty ROOM, IP or CODE, starts editing at once.
- The in-game tabs are FILE · NTWRK · OFFER · THEME · STATS · INFO. FLIP and
  the board, piece, hint, view and sound options are under THEME, and INFO
  (formerly ABOUT) opens Help or About.
- DIRECT on Classic and Next needs ESP-AT firmware that supports
  `AT+CIPRECVMODE`; it was tested with AT 1.7 and 2.x. Firmware that rejects
  that command can no longer host or join DIRECT games; MQTT is unaffected.
- BREAK at the startup network retry opens Setup offline, so REVIEW works
  without a connection, and START checks the ESP again. BREAK also cancels an
  MQTT connection in progress. A DIRECT host waiting for a guest listens again
  after its ESP restarts.
- FILE and REVIEW GAMES show the date and time a game was saved, taken from
  the save name instead of the esxDOS directory stamp. PGN files show no date.
- Error messages are clearer: a failed save or erase reports `Write failed`,
  and a failed overlay or `SHATRANJ.DAT` load reports `File read failed`.
- The Spectrum firmware is smaller and faster. Classic resident code drops
  from 34034 to 30560 bytes and the TAP from 34609 to 32315. Copy
  `SHATRANJ.tap`, `SHATRANJ.OVL` and `SHATRANJ.DAT` from the same package:
  the DAT now holds runtime state, Spectranext's OVL uses a new layout, and
  Classic stops with `OVL?` when the OVL does not match the TAP.
- The Next NEX loads into banks 12–15, leaving NextZXOS's allocation bitmap
  intact. It still ships as one `SHATRANJ.nex`, with a new banner logo.
- Stockfish starts in the background, and the desktop client enables
  connections once the engine is ready. A stalled engine is restarted once.
- The READMEs, the 1.5 release notes and the desktop F1 manual come in
  English, Spanish, French, German, Simplified Chinese and Japanese.
- Release packages carry `LICENSE`, `THIRD_PARTY_NOTICES.md` and the license
  texts, and the notices list the Spectrum piece sets, font and Next sources.
- Building from source: initialize the pinned UartZX submodule with
  `git submodule update --init --recursive`. Classic and Next builds refuse a
  z88dk other than revision `762578732`. `make full-check` checks the rules
  against python-chess (`chess==1.11.2`), `make preflight` checks the
  toolchain in a second, and incremental builds are much faster. Spectranext
  builds need the cartridge backend v1.0.0 driver (`SPXN_DIR`).

### Removed

- The Russian README, release notes and desktop manual.
- The unrelated space demo and the unused Next UART diagnostic TAP.

### Fixed

- `Resume last game? Y/N` no longer returns after the host declines it.
- A move the opponent answers with `BUSY` stays pending and is sent again
  instead of being rejected.
- Changing the piece set during a game or review on Classic and Spectranext
  redraws every piece, not only those on ranks 1, 2, 7 and 8.
- On a +3 with esxDOS, accepting a loaded `.STJ` game no longer stalls on
  `WAITING ACK` or damages `/SYS/CONFIG`.
- Spectranext FILE SAVE keeps the saved game after power-off, keeps working
  after a power cut during a save, and reports a failure instead of hanging
  on a very long game. About opens every time, and FILE and REVIEW report
  read errors instead of showing a partial list.
- A Spectranext MATCH host gets its cartridge's matchmaking name back once a
  guest pairs, so the `(W)`/`(B)` mark no longer stays in other applications.
- The Spectrum file browser returns to the previous page when an erase
  empties the last one, moves with `6`/`7` without CAPS SHIFT, and ERASE
  accepts every character a FAT short name allows (on Spectranext, except a
  space and `+,;=[]`).
- Saved games and restores in which the side not to move is in check are
  rejected on the Spectrum and the desktop.
- Setup keeps the saved configuration when reading it fails.
- On the Next 2D board, TAKEBACK keeps all 32 pieces visible; Next STATS
  bands read correctly on every board theme.
- When the opponent disconnects during your turn, the cursor's file and rank
  no longer stay lit.
- A lost connection reports only on the notice row, and an old ESP or Wi-Fi
  error clears when a new connection starts. On the Next, a UART receive
  error no longer ends a DIRECT game.
- MQTT clients skip oversized messages and carry on; the Spectrum no longer
  takes a file date from a malformed SNTP reply.
- A resignation during a save restoration is acknowledged, and the agreed
  restoration is not cancelled.
- Desktop client: cancelled connections, a game ending during the draw
  prompt, editing a promotion into an ordinary move, missing board textures,
  board animations, open statistics after takebacks, and saves made while the
  opponent disconnects behave correctly. Direct and MQTT remember their own
  port and endpoint. MQTT keeps pinging, gives up a silent handshake after
  15 s and acknowledges messages it cannot decode. LOG shows text literally,
  save names use local time, and `/resign` works after Stockfish gives up.
- Stockfish installation checks its download hosts, sizes and file names,
  stops after 30 s without data, cleans up on cancel or failure, never
  freezes Preferences while checking the engine, and keeps the installed
  engine when an update cannot be completed.

## [1.4] - 2026-10-21 - Open Match

### Added

- MATCH on Spectranext firmware 1.2+: find an opponent from Shatranj without
  exchanging IP addresses, opening router ports or choosing an MQTT broker.
  CREATE advertises the host's name and colour; JOIN shows up to nine hosts
  in a live list. UP/DOWN selects, ENTER or SPACE joins, and BREAK returns to
  Setup. The two players need different public IP addresses for normal use.
- MATCH keeps the usual game controls, chat, clocks, save/restore and
  statistics. DIRECT and MQTT remain available across all platforms.

### Changed

- English and Spanish guides and the web landing page explain how to host
  and join MATCH games, with new borderless screenshots from release 1.4.
  The desktop manual and Spectrum What's New screen describe the new mode.
- The host picker preserves selection while the lobby updates and keeps
  navigation responsive. Connection progress appears before pairing; a
  stale selection or failed connection returns the guest to Setup. The host
  returns to the lobby after a pairing failure. No substitute host is chosen.
- Older supported Spectranext firmware keeps DIRECT/MQTT, explains the 1.2
  requirement and opens a saved MATCH configuration as DIRECT.

### Fixed

- Cancelling MATCH or recovering from a failed connection no longer leaves
  a stale lobby entry. Switching from CREATE to JOIN clears the old host
  colour mark, and cancelling CREATE restores the cartridge's original name.
- Leaving a Spectranext game lets the opponent receive the exit message
  before the connection closes. Unexpected disconnects still allow recovery.
  Leaving the host list no longer leaves fragments of it on the screen.
- Spectrum move-list headers display player names correctly.

## [1.3] - 2026-10-13 - Sealed Move

Shatranj 1.3 lets Stockfish play from the desktop client, resumes interrupted
games on every Spectrum, adds player names and end-of-game statistics, and lets
the Spectranext edition start straight from the web. Play is also faster and
steadier on every platform.

### Highlights

- Stockfish joins the game: the Qt client installs the official engine and lets
  it play your side at levels 0-20, against any Spectrum or desktop opponent.
- Interrupted games come back: Classic, Next, and Spectranext resume a game
  after a crash, reset, or power cut, with the board, clocks, and move list.
- Player names of up to ten characters appear in both players' move lists.
- End-of-game statistics on Spectrum and Qt: time per move, longest and
  fastest moves, and every captured piece.
- Spectranext can start Shatranj from its web address without installing it;
  the guided installer remains available.
- A Qt Preferences dialog and a bilingual English/Spanish manual.
- Faster, steadier play: quicker move replies, fewer disk loads on Classic,
  clocks that keep time during disk access, and requests that expire cleanly.

### Added

#### Stockfish in the desktop client

- The Qt client installs the latest official Stockfish release for the
  computer from GitHub, verified by SHA-256 and installed for the current user
  only. It can also update or remove the engine, or use an existing Stockfish.
- Stockfish can play your side at levels 0-20. The knight button beside the
  settings button switches it on or off; while it plays, the button, the board
  frame, and the turn label turn violet and the status bar shows
  `STOCKFISH L<n>`.
- An optional pause of up to 30 seconds before each engine move
  (**Preferences > Engine**) leaves the opponent time to ask for a takeback.
- The opponent sees `STOCKFISH` as the player name and a chat line such as
  `STOCKFISH 19 PLAYS WHITE - LEVEL 5`; Spectrum clients add it to the
  opponent's platform, as in `VS MAC: STOCKFISH`. The choice is fixed for the
  session.
- While the engine plays, the takeback, draw, and resign decisions belong to
  it. The operator can still chat and answer the opponent's requests.
- If the engine stops unexpectedly, the client restarts it once; if it stops
  again, the turn label reads `STOCKFISH STOPPED` and the operator can resign
  or disconnect.

#### Players and statistics

- Player names of up to ten characters (`A-Z 0-9 - _`): Spectrum Setup has a
  NAME row, and Qt sets the name in **Preferences > Player**. Both clients show
  the two names in the MOVES column headers instead of WHITE and BLACK.
- End-of-game statistics on Spectrum and Qt: each player's completed-turn time
  and share of the clock; average, longest, and fastest moves with their move
  numbers; and the captured pieces with the material each side took, including
  en passant and takebacks. On Spectrum, press S after the game; Qt's
  **Game stats** button works during and after the game. Loaded or restored
  games report a partial sample.

#### Interrupted and saved games

- Classic, Next, and Spectranext resume a game interrupted by a crash, reset,
  or power cut. When the opponent is ready, the host is asked
  `Resume last game? Y/N`; the guest approves the restore as usual, and the
  board, flags, clocks, and move list come back. Choosing to disconnect ends
  the game for recovery; a lost connection, reset, or power cut keeps the offer.
- Spectrum saves keep the complete move list with checksums and are verified
  after writing; a failed save keeps the game and its history. Loading a save
  or recovering a game repaints the move list.

#### Spectranext

- Direct launch: open `https://ignaciomonge.github.io/shatranj/` with
  **Load Resource URL** to play without installing anything. The guided
  installer moves to `https://ignaciomonge.github.io/shatranj/install/`.
  Settings and saved games stay in the cartridge's local storage, shared by
  both.
- Spectranext shows the Shatranj title screen for two seconds while it starts
  (any key skips it).

#### Spectrum interface

- The in-game menu keeps FILE, FLIP, and ABOUT as direct tabs and adds rolling
  NTWRK (disconnect, reset), OFFER (takeback, draw, resign), and THEME (board,
  piece set, hints) groups. Up/Down or `Q`/`A` cycles through a group's
  actions.
- Classic and Spectranext: press C on the About screen to see what is new in
  this release.
- Toggling hints confirms `HINTS ON` or `HINTS OFF`.
- `CONFIG I/O ERROR` reports a settings file that exists but cannot be read.

#### Desktop client

- Preferences dialog (gear button, Ctrl+, or the macOS Preferences menu) with
  Board, Player, and Engine tabs.
- English and Spanish manual with an index, opened with the **?** button or
  F1, and from the matching Preferences section.
- **Game stats** toggle that shows the statistics over the board and updates
  after every move.

### Changed

- Draw, takeback, restart, and load requests share a 60-second answer
  deadline on Spectrum and Qt. An unanswered request is withdrawn without
  ending the session, the opponent's question closes by itself, and a
  takeback accepted at the last moment still completes on both boards.
- Games no longer restart automatically after a draw or resignation. Only the
  host asks for a new game: Spectrum shows the host `S:STATS  RESTART? Y/N`
  and the guest `S:STATS  WAITING OPPONENT`, and Qt enables **Restart Game**
  for the host. Declining a new game, or BREAK, ends the session for both
  players.
- Spectrum acknowledges the opponent's move as soon as it is on the board,
  before updating the move list and its recovery data; on Classic the
  opponent waits about 1.6 seconds less per move.
- Classic loads fewer overlays per move and reads each one with a single disk
  call, so play, setup, and game start respond faster.
- Classic clocks keep running during disk access. On every Spectrum the turn
  timer starts as soon as a move is entered, so both players' statistics agree.
- Spectrum Setup no longer walks Direct players through PORT when the stored
  port is valid, enables SAVE after a piece-set change, and redraws only the
  rows that change.
- The Spectrum saved-game list shows the newest save for each slot, erasing
  refreshes the list in place, and the erase prompt also accepts Enter, Space,
  or Cancel.
- Save timestamps follow time-zone changes and midnight on the live clock.
  Selecting RTC in Setup reads the hardware clock again.
- Loading a game on Spectrum restores the board orientation it was saved with.
- Chat and commands wait for the acknowledgement of a pending move instead of
  sending a second message.
- The Qt status bar is shorter and clearer. It names the phase, the pending
  notice, the post-game action, and the opponent's platform, in plain wording
  such as `Opponent offers a draw` and `Connection lost`.
- The Windows and macOS packages include the secure-connection support needed
  to download Stockfish; desktop packages include the manual.

### Fixed

- A takeback requested by the opponent and answered after a few seconds on
  Spectrum no longer turns into a rejection that blocks the board.
- A declined draw no longer reopens when a repeated offer crosses the refusal;
  it stays declined until the position changes.
- A request whose retransmission crosses the answer no longer asks the player
  twice.
- Classic and Next Direct no longer lose a message when a network header
  arrives in pieces while the Spectrum is sending.
- Spectranext Direct accepts each peer on a single socket, so repeated
  reconnections no longer run out of sockets, and a host whose cartridge
  refuses to listen keeps its clock running and accepts cancel.
- Classic retries an overlay that fails to load. If the board code still
  cannot be loaded during a takeback or restore, the game ends with
  `OVL load failed` instead of applying a partial change.
- Qt sends draw, restart, and resignation acknowledgements on the correct MQTT
  topic and reads Direct messages containing stray carriage returns as
  Spectrum does.
- Loading a saved game keeps both clocks exact, and resetting the turn timer
  can no longer shorten the game clock.

### Compatibility notes

- 1.3 plays with 1.2 peers. Player names, request withdrawal, and the
  host-only restart need 1.3 on both sides: a 1.2 peer shows WHITE and BLACK,
  its operator closes an expired takeback question, and it still restarts
  automatically after a draw or resignation, which a 1.3 Spectrum answers with
  `S:STATS ACCEPT RESTART? Y/N`.
- Spectrum settings saved by 1.2 load without a player name. Returning to 1.2
  after saving settings in 1.3 resets them once.
- Spectrum saves use a new format with the full move list, so Spectrum 1.3
  cannot load saves written by 1.2. The Qt client keeps its own save format,
  and restoring a game over the network works as before.
- The Spectranext addresses are now lowercase:
  `https://ignaciomonge.github.io/shatranj/` starts the game without
  installing it, and `.../shatranj/install/` runs the installer. The 1.2
  address, `https://ignaciomonge.github.io/Shatranj/`, no longer works.
- Spectranext 1.3 requires cartridge firmware 1.0 or later, which fixes
  seeking in files read over HTTPS. Older firmware stops at
  `FIRMWARE OUTDATED: SEE README`.
- Spectranext keeps the recovery journal in cartridge flash and writes to it
  after every move.

### Release artifacts

- ZX Spectrum Classic: `SHATRANJ.tap`, `SHATRANJ.OVL`, and `SHATRANJ.DAT`.
- ZX Spectrum Next: self-contained `SHATRANJ.nex`.
- Spectranext: direct launch at `https://ignaciomonge.github.io/shatranj/` and
  guided installer at `https://ignaciomonge.github.io/shatranj/install/`.
- Desktop: Windows portable package, macOS application archives for Apple
  silicon and Intel, and Linux AppImage.

### Known limitations

- Spectrum clients promote pawns to a queen; the Qt client also offers rook,
  bishop, and knight.
- Restoring a saved game requires its host color to match the current seating.
- Direct TCP requires the guest to reach the host's address and port.
- Stockfish plays only from the Qt client, and installing it needs internet
  access to GitHub.
- Only Spectrum clients resume an interrupted game; the Qt client does not.
- The Spectranext direct launch downloads the game at every start, so its web
  address must be reachable; the installed copy starts from local storage.
- Spectranext needs cartridge firmware 1.0 or later.
- Over Direct, Classic and Next can drop chat lines when more than three
  arrive while they are busy; moves are retransmitted.
- The Linux AppImage is available for x86_64 systems.
- Classic requires matching TAP, OVL, and DAT files. The Next NEX is
  self-contained.
- Classic and Next network play require a UART-to-ESP link running ESP-AT
  firmware. Spectranext uses the cartridge's own networking.

---

## [1.2] - 2026-09-04 - Connected Rooks

Shatranj 1.2 adds a native Spectranext cartridge edition and improves setup,
presentation, networking, and saved-game reliability across every supported
platform.

### Highlights

- Added Spectranext support with Direct TCP, MQTT, cartridge clock, persistent
  settings and saved games, and a guided resource installer.
- Added persistent Spectrum setup for connection, clock, color, notation,
  board theme, piece set, and legal-move hints.
- Added live board and piece previews during Spectrum setup.
- Made Spectrum setup, typing, theme changes, and board updates faster and
  smoother.
- Refreshed the Qt desktop interface and improved responsiveness during games.
- Improved Direct, MQTT, reconnection, saved-game restoration, takeback, and
  rematch behavior across mixed-platform games.

### Added

#### Spectranext cartridge edition

- Native Spectranext client for a ZX Spectrum fitted with the cartridge.
- Direct TCP and MQTT play through the cartridge's network connection.
- Cartridge clock support.
- Persistent connection settings and local saved games.
- Guided installation from the public Spectranext resource URL; reinstalling
  the resource preserves settings and saved games.
- Spectranext-specific title screen and opponent-platform identification.

#### Spectrum setup and presentation

- Persistent CONNECTION SETUP and GAME SETUP choices.
- Guided setup that reveals each required choice in order and shows SAVE, EDIT,
  and START only when applicable.
- Editable Direct address and port, plus validated MQTT room entry.
- Live previews for board themes and piece sets.
- Startup clock status on Classic and Next.
- Opponent-platform display for Classic, Next, Spectranext, Windows, macOS, and
  Linux; older peers appear as `?`.
- Full-color About screen on Classic.
- Desktop action buttons for draw, takeback, and restart.

### Changed

- Spectrum setup navigation and typing respond more reliably to fast input.
- Board-theme, piece, move-list, chat, clock, cursor, and prompt updates are
  faster and show less flicker.
- Returning to setup refreshes connection information without unnecessarily
  redrawing the startup panel.
- When no hardware clock is available, Spectrum falls back to the last saved
  UTC offset.
- The Qt client has refreshed connection panels, board presentation, title bar,
  icons, dialogs, and status messages on Windows, macOS, and Linux.
- Desktop board animation and network activity remain more responsive during
  play.
- Log timestamps follow the user's locale.
- Either player may request restoration of a saved game when it matches the
  current seating.
- Direct and MQTT connections recover more reliably when a player disconnects,
  reconnects, or rejoins.
- Next can recover an ESP module left at the wrong baud rate or temporarily
  unresponsive.

### Fixed

#### Spectrum setup and display

- Fixed GAME SETUP choices disappearing, failing to enable SAVE, or not being
  restored after changing connection mode.
- Fixed SAVE/START focus and visibility after configuration saves.
- Fixed board-theme selection and address/port editing leaving incorrect text,
  colors, or cursor marks on screen.
- Fixed invalid Direct and MQTT values being accepted or reopening incorrectly
  for editing.
- Fixed stale move hints painting arbitrary squares after a cold boot.
- Fixed restored move markers, flipped boards, legal-move hints, turn labels,
  and move-list cursors displaying incorrectly.
- Fixed visual artifacts when opening or closing the Classic About screen.
- Fixed moved pieces retaining the previous piece set after changing it.

#### Networking and games

- Fixed background clock synchronization interfering with configuration or
  saved-game operations on Classic and Next.
- Fixed malformed MQTT or Direct traffic disrupting active games or hiding the
  next valid message.
- Fixed a corrected move being rejected after an earlier invalid attempt.
- Fixed simultaneous actions being lost, duplicated, or applied out of order.
- Fixed game start, restoration, resignation, and rematch retries leaving the
  two players in different states.
- Fixed MQTT room ownership, rejoining, and peer-loss cleanup.
- Fixed unrelated incoming Direct connections disturbing an active game.
- Fixed incomplete coordinate moves being handled incorrectly.
- Fixed restore and reconnect timing differences between Classic, Next,
  Spectranext, and desktop peers.

#### Saved games, settings, and clocks

- Made Classic, Next, and Spectranext settings and saved games safer against
  interrupted writes.
- Prevented a failed save from destroying the previous contents of a slot.
- Preserved game and move clocks when saving, loading, or restoring on Spectrum.
- Corrected clock cadence on 60 Hz Next systems.
- Added confirmation before erasing a Spectrum save.
- Fixed failed or repeated restoration transfers leaving players on different
  positions.
- Fixed desktop save filenames when the system clock is invalid or outside the
  supported year range.

#### Qt desktop client

- Fixed cancelling a remote move animation leaving the interface busy or
  applying a move after the game had changed.
- Fixed takeback requests using an outdated move number.
- Fixed missing packaged piece assets, timestamp locale, and macOS window
  initialization.
- Fixed Direct and MQTT disconnect reasons being reported incorrectly.

### Compatibility notes

- Settings saved by 1.1 are reset once because 1.2 stores additional choices;
  review them and select SAVE to keep the new configuration.
- The `.stj` saved-game format remains compatible across Classic, Next,
  Spectranext, and Qt clients.
- Opponent-platform identification is optional; 1.1 peers remain compatible and
  appear as `?`.
- Spectranext installation requires the latest stable cartridge firmware.

### Release artifacts

- ZX Spectrum Classic: `SHATRANJ.tap`, `SHATRANJ.OVL`, and `SHATRANJ.DAT`.
- ZX Spectrum Next: self-contained `SHATRANJ.nex`.
- Spectranext: guided cartridge resource installer.
- Desktop: Windows portable package, macOS application archives, and Linux
  AppImage.

### Known limitations

- Spectrum clients promote pawns to a queen; the Qt client also offers rook,
  bishop, and knight.
- Restoring a saved game requires its host color to match the current seating.
- Direct TCP requires the guest to reach the host's address and port.
- The Linux AppImage is available for x86_64 systems.
- Classic requires matching TAP, OVL, and DAT files. The Next NEX is
  self-contained.

---

## [1.1] - 2026-08-04 - Across the Board

Shatranj 1.1 expands the original ZX Spectrum 48K and Windows pairing into one
interoperable application for Classic, Spectrum Next, Windows, macOS, and
Linux.

### Highlights

- Added a native Spectrum Next edition distributed as one self-contained NEX.
- Unified the Qt client across Windows, macOS, and Linux.
- Added negotiated takebacks, stalemate detection, portable saved games,
  synchronized restoration, and post-game rematches.
- Added more board themes and piece sets for desktop and Next.
- Improved Direct and MQTT reliability, reconnection, and peer-loss handling.

### Added

- Spectrum Next graphics using hardware sprites, three piece sets, five RGB333
  board themes, and a full-screen About presentation.
- Next hardware-clock support with network-time fallback.
- Five desktop piece sets and five selectable board textures.
- Persistent desktop connection settings and recent Direct addresses.
- Ten local saved-game slots on Spectrum and a matching desktop Saved Games
  dialog.
- Portable `.stj` saved games containing the complete playable position and
  clocks.
- `/takeback` requests with opponent approval.
- Desktop promotion choice for queen, rook, bishop, or knight.
- Native macOS packages for Apple Silicon and Intel, plus Linux support and an
  x86_64 AppImage.

### Changed

- Resignation ends the game immediately without requiring approval.
- Duplicate or simultaneous requests no longer open repeated prompts.
- Accepted restarts and post-resignation rematches synchronize both players.
- MQTT keeps the remaining player connected when the opponent leaves, allowing
  another player to join.
- Spectrum menus, file browsing, board updates, chat, and status feedback are
  faster and clearer.
- The desktop layout, connection controls, game feedback, history, chat, About
  screen, and platform integration were refreshed.

### Fixed

- Fixed Direct connection, handshake, keepalive, timeout, and reconnect errors.
- Fixed MQTT startup, room conflicts, rejoining, peer departure, and crossed
  game-action errors.
- Fixed takeback and saved-game restoration failures or disagreements between
  peers.
- Fixed Spectrum file-browser, save validation, board-flip, hint, move-list,
  chat, and game-end display problems.
- Fixed Next board graphics, colors, saved-position redraws, and modem recovery.
- Fixed desktop shutdown, connection readiness, game-over actions, geometry,
  and package contents.

### Compatibility notes

- Core 1.0 games remain compatible. Takeback, saved-game restoration, and
  synchronized rematches require peers that support the 1.1 exchanges.
- Do not mix Classic TAP, OVL, and DAT files from different builds.
- The Next NEX is self-contained and must be replaced as one file.

### Release artifacts

- ZX Spectrum Classic: `SHATRANJ.tap`, `SHATRANJ.OVL`, and `SHATRANJ.DAT`.
- ZX Spectrum Next: `SHATRANJ.nex`.
- Desktop: Windows portable package, macOS application archives, and Linux
  AppImage.

### Known limitations

- Spectrum promotion is queen-only.
- Saved-game restoration requires the save's host color to match the current
  seating.
- Direct TCP requires a reachable host.
- The Linux AppImage is available for x86_64 systems.

---

## [1.0] - 2026-06-25 - Opening Move

Initial public release of Shatranj for ZX Spectrum 48K and Windows.

### Added

- Network chess between Spectrum and desktop clients.
- Direct TCP and MQTT connection modes with Host and Guest roles.
- Complete chess rules, clocks, move history, chat, check, checkmate, draw,
  resignation, restart, and rematch handling.
- Spectrum setup for connection, color, notation, board theme, piece set, and
  legal-move hints.
- Three Spectrum piece sets and five board palettes.
- Qt desktop client with interactive board, legal-target display, connection
  setup, history, chat, clocks, status, and protocol log.
- `/draw` and `/resign` commands.

### Changed

- Renamed the project from NetChessZX to Shatranj.
- Preserved pre-game chat when a game starts.
- Improved desktop move history, connection feedback, and chat presentation.

### Fixed

- Fixed Direct and MQTT startup, move delivery, reconnection, and timeout
  problems found before the first public release.
- Fixed game start, reset, rematch, checkmate, promotion, and remote-move
  handling.
- Fixed Spectrum setup, board, hints, status, clock, and chat display problems.
- Fixed desktop move notation, history, pending-action feedback, and peer
  timeout handling.

### Release artifacts

- ZX Spectrum 48K: `SHATRANJ.tap`, `SHATRANJ.OVL`, and `SHATRANJ.DAT`.
- Windows: portable `shatranj-client.exe` package.

### Known limitations

- Spectrum promotion is queen-only.
- Saved-game restoration and takeback are not available in 1.0.
- Direct TCP requires a reachable host; MQTT is the alternative when direct
  routing is unavailable.

[Unreleased]: https://github.com/IgnacioMonge/shatranj/compare/v1.5...main
[1.5]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.5
[1.4]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.4
[1.3]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.3
[1.2]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.2
[1.1]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.1
[1.0]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.0
