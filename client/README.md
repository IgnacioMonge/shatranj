# Shatranj desktop client

[Español](README.es.md) · [Project documentation](../docs/README.md)

Qt desktop client for Shatranj 1.6. Windows, macOS, and Linux use the same
implementation and support both transports:

- **Direct TCP**: a host listens for one guest; the guest connects to the
  host's address and port.
- **MQTT**: both peers join a room through a broker; the broker carries the
  session payloads and presence messages.

The transport-neutral payloads and topic rules are defined in
[`docs/wire-contract.md`](../docs/wire-contract.md). Do not copy that grammar
into client documentation: this file describes how to use and build the Qt
adapter.

## Using the Qt client

Press **?** or **F1** for the complete offline manual. Choose English,
Spanish, French, German, Simplified Chinese or Japanese at the top
of the window. Switching languages keeps your place in the index.
[Read the English manual](../assets/pc-client/manual/manual.en.md).

For a larger board, press **F11**. The move list and chat stay beside it.
The **3D** button at the top right changes perspective. Enable the star to
orbit by dragging or zoom with the wheel. The home button resets the camera.
Press F11 or Esc to leave full screen.

To study a game, disconnect and choose **Review**. Open a PGN or a Spectrum
STJ with a complete move history and use Left/Right or Home/End. STJ2 can
also show private notes written on the Spectrum. A save made by Qt stores
the current position and game information. [Read the 1.6 release notes](../docs/releases/1.6.md).

The **Game stats** toggle (the bar-chart icon between Load game and **Log**)
shows the statistics over the board, during a game and after checkmate,
stalemate, resignation or an agreed draw, and hides them when pressed again;
moves and chat stay visible, and the page updates after every move. The host
may request **Restart Game**; the guest must consent, and
declining it ends the session for both.
Statistics cover completed turns and actual captures in this game; applied
loads/restores start an empty partial sample.

1. Select `Direct` or `MQTT` and enter the required endpoint/room settings.
   Optionally set your name in **Preferences → Player** (up to ten of `A-Z 0-9 - _`); it is remembered
   and shown to the opponent in the move-list header.
2. Choose `Host` or `Guest`; the host selects the colour and starts the game.
3. Click a source square and a target square on your turn.
4. Use the chat box for messages; pressing Enter sends the current line.
5. Use the command forms below when a session control action is needed:

   ```text
   /draw       offer a draw
   /resign     resign the current game
   /takeback   request undo of the last applied ply
   /save [name] save the current position locally
   /load [name] load a local position and request peer restore
   ```

   Either linked peer may initiate the explicit restore exchange; the other
   peer must accept before the snapshot is sent or applied, and the save's host
   colour must match the current seating. MQTT retained state is not a
   substitute for the restore protocol. When a pawn reaches its last rank,
   the board offers four pieces next to the destination. Click a piece to
   send the move, or preview with Q/R/B/N or the arrows and press Enter.
   Esc or the close button cancels.

The client remembers connection settings and recent Direct guest addresses,
shows turn/game/move clocks, and exposes an RX/TX log. Once a Direct or MQTT
peer is ready, the bottom context ends in `VS ZX|NXT|MAC|LNX|PC|SPCX`; legacy peers
appear as `VS ?`. A hardware Spectrum host can be tested with the steps in
[Test Direct TCP with hardware](#test-direct-tcp-with-hardware).

## Architecture

The reusable `shatranj-common-core` and `shatranj-desktop-core` targets own
protocol/session handling, TCP/MQTT framing and timing without linking chess
rules or save codecs. `shatranj-desktop-widgets` supplies command input, theme
and native window chrome independently of the game.

`shatranj-common` and `shatranj-desktop-game` own chess, saves, PGN review,
preferences and Stockfish helpers. `shatranj-client-ui` composes them into the
Shatranj window/board/dialogs, compiled once for the application and integration
tests. The executable owns its entrypoint and OS packaging. All platforms use
the same source and target boundaries.

A game uses the existing session callbacks and links the targets it needs. The
[Qt Core/Game contract](../docs/qt-game-ports.md) describes those ports, the
unchanged wire limits and a core-only counter-game regression test.

## Build and test

Use the repository `Makefile` entry points from the project root:

```sh
make client-test   # configure, build, and run Qt tests
make client        # release packaging for the current desktop platform
make tap           # Classic ZX: SHATRANJ.tap, .OVL, and .DAT
make nex           # Spectrum Next (2 MB): self-contained SHATRANJ.nex
make full-check    # host, Spectrum, ABI, and size guards
```

`make client-test` is the supported desktop development loop on Windows,
macOS, and Linux. On Windows, `client\build-pc.cmd` is an equivalent
interactive wrapper; the MSVC CMake presets keep the build tree under the root
`build` directory and provide Qt DLLs to CTest. Do not use a qmake fallback or
an ad-hoc raw CMake build.

On Windows, `make client` keeps its incremental MSVC tree in `build\pc-dist`,
separate from the `build\pc-build` tree used by `make client-test`. Use
`client\build-msvc.ps1 -CleanBuild` only when a genuinely clean CMake
configuration is required.

Both Windows entry points launch CMake, MSBuild, the compiler, and CTest with
normal inherited standard handles. Do not put these tools behind managed output
pipes, heartbeat loops, or wrapper timeouts: their native progress must flow
directly to the invoking terminal or agent. The shared launcher also disables
MSBuild file-access tracking because its injected tracker can leave compiler and
linker children suspended under process-managed agent hosts.

`make client` produces the Windows executable, deploys a macOS application
bundle, or builds the supported and tested Linux executable against the system
Qt installation. The **Build Linux AppImage** GitHub Actions workflow packages
and inspects a self-contained x86_64 AppImage, uploads it as a workflow
artifact. Attaching that artifact to a published release is a separate manual
step. On macOS,
the command also installs the current bundle at `/Applications/Shatranj.app`;
set `CLIENT_MAC_APPLICATIONS_DIR` to choose another Applications directory.

The Spectrum targets accept these configuration variables when a configured
build is required:

```sh
PORT=5000 MQTT_HOST=broker.example MQTT_PORT=1883 MQTT_CODE=1234 make tap
```

## Test Direct TCP with hardware

1. Build the matching Classic or Next target (`make tap` or `make nex`).
2. On a Classic host, copy `SHATRANJ.tap`, `SHATRANJ.OVL`, and `SHATRANJ.DAT`
   together; on Next (2 MB), copy the self-contained `SHATRANJ.nex`.
3. Start the host and note its LAN address and configured port (the default is
   `5000` for the Classic build).
4. Start the Qt client, select `Direct` and `Guest`, enter the address/port,
   and connect.
5. Wait for the host to start the game, then play when the status says it is
   your turn; chat is available in the same window.

For Spectrum-specific input, the command line accepts `/draw`, `/resign`, and
`/takeback`; saving and loading are available from the FILE menu. The
protocol-level expectations are documented in the
[`wire contract`](../docs/wire-contract.md).
