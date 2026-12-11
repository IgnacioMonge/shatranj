# Qt Core/Game boundary

The desktop split preserves Shatranj's UI, Direct/MQTT wire grammar, saved
games, PGN review and engine behavior. It adds no runtime plugin mechanism
and changes no Spectrum source or memory layout.

## Options and cost

| Option | Evidence and cost | Risk / verification | Decision |
| --- | --- | --- | --- |
| Reuse `DesktopSessionController::Callbacks` and separate static targets | Session adapter/controller already delegate game decisions; no new dispatch layer or runtime allocation | Missing transitive dependencies or accidental chess linkage; build the application and a core-only alternate-game test | Do |
| Move endpoint validation out of `ChessHelpers` | Room/IP checks use only Qt Network; identical bodies and caller updates | Preserve validation cases in the codec suite | Do |
| Share command input and native window chrome independently | Existing widgets do not use board rules; no replacement UI | Preserve the application's move example and existing widget tests | Do |
| Add runtime plugins, new transport grammar or a second product game | No requirement for discovery, new wire formats or another application | More interfaces and compatibility risk | Reject |
| Replace the entire Shatranj window with a generic game window | Current window composes chess board, promotions, PGN and Stockfish | Large UI/lifecycle rewrite without a second product's requirements | Defer |

The before-state has one desktop core archive containing session code and
chess/save/engine helpers. The after-state must link the alternate-game test
without `shatranj-common`, `shatranj-desktop-game` or `shatranj-client-ui`.
Acceptance is `make client-test`, including existing application regressions.
If the split needs new runtime dispatch or changes wire/save bytes, undo that
part instead of broadening the refactor. No firmware or release package is
needed for this Qt-only change.

## Link ownership

All platforms keep the same sources in `src/pc/client/`; CMake owns the
boundary, without copied implementations or alternate platform trees.

| Target | Owns | Project dependencies |
| --- | --- | --- |
| `shatranj-common-core` | Portable MQTT, protocol, session reducers, rectangular geometry, turn statistics | None |
| `shatranj-common` | Chess rules/notation/statistics and save/journal/review codecs | `shatranj-common-core` |
| `shatranj-desktop-core` | Session adapter/controller, transport framing and endpoint validation, manual indexing | `shatranj-common-core` |
| `shatranj-desktop-game` | Chess helpers, persistence/review, preferences and Stockfish release selection | `shatranj-desktop-core`, `shatranj-common` |
| `shatranj-desktop-widgets` | Command input, shared theme, native window chrome | None (Qt Widgets only) |
| `shatranj-client-ui` | Shatranj composition: MainWindow, board, pieces, promotions, engine and dialogs | `shatranj-desktop-game`, `shatranj-desktop-widgets` |
| `shatranj-client` | Entrypoint, assets and OS packaging | `shatranj-client-ui` |

Core session/transport tests link only `shatranj-desktop-core`. Chess helper,
review, persistence, preference and engine-release tests explicitly opt into
`shatranj-desktop-game`. Application integration tests keep the same concrete
UI target as the executable.

## Existing game ports

A game supplies `DesktopSessionController::Callbacks`; the controller owns
one adapter, correlated session events, timers and dispatch ordering.

- `send`, `mqttTransportReady`, `closeLink`: transport operations and readiness.
  `send` returns the transport handoff result; it does not acknowledge a move.
- `decision`: ask the user about a correlated session control; respond with
  `submitUserDecision` after the callback.
- `game`: apply or reject remote moves, commit peer-accepted local moves,
  perform takeback, decode snapshots and consume game/control notifications.
  Synchronous results go in the provided `DesktopSessionFollowup` vector;
  asynchronous results use `submitGameResult` when complete. A snapshot result
  supplies the restored turn and phase, not a chess board interpreted by core.
- `sessionChanged`, `sideChanged`, `error`: update the product's state/UI.

A different game can link core and the common widgets and provide its own
state, rules, snapshot codec and window. `MainWindow` remains Shatranj's
composition root; this change does not turn it into a configurable generic
board or make its PGN, promotions, preferences or Stockfish code reusable.

The wire envelope remains compatible with existing peers: two player sides,
existing MOVE token limits/syntax and the configured fixed-size base64 RESTORE
payload. `common/game_limits.h` still selects the default profile. Arbitrary
notation, board dimensions or snapshot sizes are not promised by this split;
changing those requires an explicit compatible protocol/profile change.

## Regression evidence

`tests/pc/test_desktop_game_ports.cpp` links core alone. A counter game accepts
`a1a2` (illegal in the initial chess position), rejects another move, handles
duplicate delivery, commits a local move only after ACK and applies takeback.
It rejects a foreign snapshot, restores its own `COUNT` format and resumes at
the restored turn, over both Direct and MQTT. MQTT retained moves stay inert.
No chess rules, save codec, Widgets or product UI library is linked into this
fixture. Existing Shatranj tests cover the actual product's rules, persistence,
review, widgets, engine flow and transport lifecycle.

Close-out command: `make client-test` on Windows with the installed Qt/MSVC
presets. The CI workflow (`.github/workflows/ci.yml`)
runs the same suite on Windows, macOS and Linux with Qt 6.10.3; consult the run
for the published commit for its results. Physical peers and release packaging
are outside this refactor's validation scope.

Measured close-out (2026-11-05): `make client-test` passed all 22 tests on
Windows/MSVC with Qt 6.11.0 (the previous suite had 21 tests). Evidence:
`build/qt-game-client-test.log`. The generated game-port test project links
only `shatranj-desktop-core`, `shatranj-common-core`, Qt Core/Network and system
libraries. No portable C or Spectrum source changed; no firmware size/ABI
measurement is needed for this desktop target split.
