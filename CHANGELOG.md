# Changelog

Changes to Shatranj that affect players and people building it from source
are documented here.

---

## [Unreleased]

### Added

- **Spectranext CX1.2 (Option S1)** in both local install and isolated Direct
  HTTPS (`minimum_firmware: 1.4`, validated on physical Spectranext stable
  firmware `2.1`, zero Classic/Next regression):
  - Six 32 KiB `int8+LUT` QAT neural nets relocated for `NNC_BASE=0x10`
    (`"S8"` mark, `196,608 B` / 48 × 4 KiB pages in `SHATRANJ.NET`), 7-slot
    phase clock (`400/510/750/735/640/490/325` + `510` fallback), and 20-site
    per-phase SPSA patcher inside `think_spxn_page.asm` (`4,088 / 4,096 B`),
    backed by a 4 KiB Page-B score cache (`1,016` slots on lazily borrowed `P9`,
    evictable without net reload), 3 dynamic `RESERVEPAGE` slots (`20/20` real
    ROM pages `$C4..$D7`), main-RAM `IM2` at `0x6E6E`, shadow-first
    `SETPAGEA/B` without `DI`, and `spxn_cpu_io.asm` (`196 / 198 B`) in the
    `ROWS` zero tail (`0x6B56`). Emulated Z80 parity is `7/7` bit-exact vs
    Classic CX1.2 at `+5.45%` T-states.
  - **Isolated Direct HTTPS CX1.2** (`packaging/spectranext/direct.json` ships
    `SHATRANJ.NET`): when launched from a remote mount (`$3F6F != 0`),
    `_computer_probe_net` ignores any local flash install and stages
    `SHATRANJ.OVL → /SNXOVL.TMP` and `SHATRANJ.NET → /SNXNET.TMP` into
    uncommitted RAM XFS via controller `cp` (`$3EF0` op 6, zero flash writes),
    with persistent `spxn_direct_staged` (`0x5BFD`) so lazy overlay restore
    survives a mid-game `CX1.0` fallback (`0x5BFC = 0`).
  - **PSRAM SPXI installer** (`SpectraNext` driver `f7bfb02`, `"staging":
    "psram"`, `SHATRANJ.INS 3,324 B`, `SHATRANJ.PKG 216,126 B`, `0` reserved
    SRAM pages) installs all six files including `SHATRANJ.NET` with 24-bit
    `LSEEK` verification and clean `/SPXI.PKG` removal.
  - **Dynamic `CORE` label** (`CX1.2` / `CX1.0`) in Setup and status bar
    (`RESIDENT 29,298 B`, `RAM_END 0xE276`, `SP_GAP 7,562 B`, `TAP 37,201 B`).
  - **Driver API `0.21.0` & `OVL_TIME` deduplication**: pinned
    `SpectraNext` `f7bfb02` (one-datagram-per-call `spxudp_recvfrom`) and
    unified sync/async SNTP in `src/spectrum/overlay/time_ovl.c` onto
    `lib/spxtime/spxtime_parse_sntp.c` with explicit `SPXN_EPOLLIN`
    continuation (`OVL_TIME 2,837 -> 2,514 B`, `-323 B`; `SHATRANJ.OVL`
    `44,317 -> 43,962 B`; `0 B` resident delta).
- **Next 2 MB `CX+2.0` (`cx-engine` `64075ec`)**: fixed `nn_apply_pclk`
  signed 16-bit `cpu_until` overflow when `THINK` runs unlimited pondering
  (`cpu_frames = 0x3FFF`) with `nn_pclk_scale >= 128`.

## [1.6.2] - 2026-12-31 - Thinking Ahead

### Added

- Classic **CX1.2** now embeds six 32 KiB 32-unit `int8+LUT` QAT neural nets
  (`196,608 B` total, `0.000 %` wraps) directly inside the single self-reading
  `SHATRANJ.tap` (`0x20000`, stride `0x8004`) to correct its Z80 table
  evaluation (divMMC banks 5–8; score cache in banks 9–10). In native
  exact-T-state matches without THINK or opening book:
  - Shipped **CX1.2** (`r3[4000:8000]` virgin holdout, 8,000 games/rival
    `AVG10`; `INFIN` 1,000 games/rival): **51.09 %** [50.10, 52.12] (`+7.6 Elo`;
    `+1.49 pp` [+0.16, +2.83] equal-time norm vs CX1.1, `9.86 s` vs `10.04 s`)
    against Quirkafleeg 128K 2.1 and **70.26 %** [69.37, 71.17] (`+149.4 Elo`;
    `+1.79 pp` [+0.55, +3.09] equal-time norm vs CX1.1, `9.95 s` vs `10.13 s`)
    against Quirkafleeg 48K 3.3 (`+1.64 pp` / `+12.4 Elo` combined equal-time
    norm, `14/14` phases > 0); `INFIN` 1k: **59.05 %** vs 2.1 and **71.00 %**
    vs 3.3.
  - Prior milestones (separate opening pools): baseline 6-net `k32` (12,000
    games/setting) jumped from 1.6.1 tables (`24.0 %`/`29.5 %` vs QF 128K 2.0.1
    and `40.9 %`/`46.7 %` vs QF 48K 3.2) to `49.75 %`/`57.22 %` and
    `68.83 %`/`74.52 %`; **CX1.1** (`400/720/560` clock + refitted LUTs +
    per-net constants, 21,996 games/row AVG10) progressed from `k32`
    `45.72 % → 49.80 %` vs QF 128K 2.1 and `65.59 % → 69.00 %` vs QF 48K 3.3.
  - Physical hardware timings (including real SD card net-load latency, ~4.8
    switches/game) remain pending. If the TAP is truncated before the nets or
    unreadable, the CPU falls back to table evaluation (similar to 1.6.1). See
    [the engine guide](docs/engine.md).
- Add `tools/pack_single_tap.py` and wire `make tap` to pack the Classic
  program TAP, DAT (`0x7000`), OVL (`0x12000`) and all six 32 KiB engine nets
  (`0x20000`) into one self-contained `release/SHATRANJ.tap` (`327,701` bytes).
  Classic needs no separate `SHATRANJ.OVL`, `SHATRANJ.DAT` or `SHATRANJ.NET`
  files on the SD card.
- Automatic update detection, SHA-256 verification, and rollback-protected
  installation on ZX Spectrum Classic (single `SHATRANJ.tap`, `divMMC` /
  `esxDOS`) and ZX Spectrum Next (`SHATRANJ.nex`), plus update detection and
  SHA-256-verified installer download in the Desktop Qt client
  (`docs/update-contract.md`; SpectraNext remains out of scope):
  - **Shared manifest, SHA-256 & two-phase GitLab Pages release feed**:
    `src/common/update/sha256.{h,c}`, `src/common/update/update_manifest.{h,c}`,
    `asm/update/update_manifest_z80.asm`, `tools/build_update_feed.py`
    (`make release-spectrum`, `make update-feed`), and
    `tools/publish_update_feed.py` (`make update-feed-dry-run`,
    `make update-feed-publish`, `make update-feed-verify`) build, verify
    embedded host/path/version in Classic and Next binaries, generate
    `classic.txt` (single `SHATRANJ.tap`, up to 512 KiB) and `next.txt`
    (`SHATRANJ.nex`) manifests and immutable `<version>/` payloads, and
    publish to GitLab Pages in two phases (binaries first + raw anonymous
    `HTTP/1.0` `200 OK` / exact-size / SHA-256 verification before pushing
    manifests).
  - **Classic & Next**: cold updater binaries (`classic_updater.bin` inside DAT
    at `0x8300` loaded into borrowed RAM `0x9000..0xB5FF`; Next pages `78–80`
    in NEX banks `39–40`) run on online startup preflight when `UPDATE_HOST` is
    configured, expose Setup row-19 `UPDATE` / offline `INFO → UPDAT`
    (`SHATNOUP` toggle), stream HTTP/1.0 GET payloads via `AT+CIPRECVDATA` +
    direct UART FIFO reads (Next `28 MHz` turbo and `921600` baud with `115200`
    fallback), verify SHA-256 on SD with fast bank/page LUTs, perform
    rollback-safe `SHATOLD.*` rename swaps, and relaunch directly into the new
    single `SHATRANJ.tap` or `SHATRANJ.nex` (with soft-reset fallback).
  - **Desktop Qt**: `AppUpdate` (`src/pc/client/app_update_release.{h,cpp}`) and
    `AppUpdater` (`src/pc/client/app_updater.{h,cpp}`) query the GitHub
    latest-release API over HTTPS (`api.github.com`), show a non-modal update
    banner and manual `"Check for Updates"` triggers, and download
    `sha256:`-verified assets without self-replacing the running executable.

### Changed

- Upgrade Classic engine to **CX1.2** and Next 2 MB engine to **CX+2.0** by
  bumping `asm/vendor/cx-engine` to `c2a03a3` (via `981416d`; `0 B` added to
  the 14,848 B Classic Z80 engine image and `0 B` added to the 32,768 B Next
  engine image; SpectraNext keeps its 1.6.1 payload unchanged):
  - **Classic CX1.2 (`SHATRANJ.tap` stays `327,701 B`, resident `29,955 -> 29,952 B`,
    `−3 B`, `DAT 43,264 -> 43,520 B`, `+256 B`):** replaces the six 32 KiB nets
    with int8+LUT QAT nets (`0.000 %` wraps), expands the Bank 13 selector and
    patcher (`net_cfg_classic_page.asm`, `0x3E00..0x3FFF`, `256 -> 512 B`,
    loaded from DAT `+0xA800` above the `0x3D00..0x3DFF` divMMC automap trap)
    with a 7-slot selector (`net_match7`, separating `<8` pieces into slot 6
    without reading SD), the 7-slot LEVEL 9 clock
    (`400/510/750/735/640/490/325` frames, scaled proportionally on LEVEL 5–8;
    `510` fallback), global `P_STREAK=4`/`P_DROP=9`, and SPSA-tuned per-slot
    constants patched across 16 MAIN sites plus 4 Bank-14 sites (`0x296E`,
    `0x2967`, `0x3060`, `0x3067` via a 24 B TT-scratch stub at `0xEB00`).
    `CN-1` in `c2a03a3` omits rare `cx_ev_legacy` under `P_NNC` (`0-diff`),
    raising `shatranj-classic-net` `XBASE` headroom from `1 B` to **`86 B`
    free** (`6,570 / 6,656 B`) and updating the 4 shifted MAIN patch addresses
    (`0xA411→0xA3BC`, `0xA3E4→0xA38F`, `0xA4F2→0xA49D`, `0xA513→0xA4BE`). In
    native exact-T-state holdout (`r3[4000:8000]`, 8,000 games/rival, AVG10):
    **51.09 %** [50.10, 52.12] (`+7.6` Elo; `+1.49 pp` norm vs CX1.1) against
    Quirkafleeg 128K 2.1 and **70.26 %** [69.37, 71.17] (`+149.4` Elo;
    `+1.79 pp` norm vs CX1.1) against Quirkafleeg 48K 3.3 (`+12.4` Elo combined
    norm; `INFIN` 1k: **59.05 %** vs 2.1, **71.00 %** vs 3.3).
  - **Next 2 MB CX+2.0 (`SHATRANJ.nex` `393,728 -> 770,560 B`, `+376,832 B` /
    `+23` banks, `47` banks total, `max_bank = 110 < 112` native NEX V1.1,
    `278,016 B` below the `1 MiB` OTA limit; resident `26,648 B` unchanged):**
    replaces the 8-bank `H=32` v2 network with the frozen `3×H128` Q-split
    (`pr=5`, `OWN=0`, `P_NN32_MARGIN=80`) NQV3 network
    (`cx2_3xH128_qsplit.nqv3`, `62/64` pages packed via `NP32` across banks
    `48..63` and `96..110`, skipping TT banks `64..95` and preserving updater
    banks `39..40` and 3D banks `36..38`), six shared NNUE loops in 0-wait BRAM
    Page 14, an `8K × 8 B` runtime eval cache in reclaimed boot pages `24..31`
    (`0 B` in `.nex`), 48-bit phase-pure TT isolation, `T5`/`T6` search tuning,
    and proportional phase clock (`nn_apply_pclk`). `c2a03a3` additionally
    rebalances `1-wait` margins (`FAST_SEARCH 27 B`, `EVAL 153 B`, `ROWS 73 B`,
    `HIGH 234 B` free; `0.000 %` T1 delta, `next.inc` bit-exact). In Gate-3
    exact `1-wait` 28 MHz (`BRAM={10,14}`, `frames=484`, no THINK/book):
    **72.75 %** [67.50, 77.75] (`+170.6` Elo raw / `+186.8` Elo equal-time
    norm, `ΔT = −6.96 %`) head-to-head vs `CX+1.0` (200 g), **45.50 %**
    [39.75, 51.25] (`−31.4` raw / `−34.6` norm, `+193.1` Elo norm over
    `CX+1.0`) vs Quirkafleeg Next Beta 4 (200 g), and **84.50 %**
    [82.60, 86.35] (`+294.6` Elo) vs Stockfish 19 `UCI_Elo 2300 @ 25k`
    (1,000 g). Physical hardware validation of the CX1.2/CX+2.0 binaries is
    pending.
- Share the online game restore code on Spectrum, freeing 43 bytes of
  resident memory on Classic and 38 on Next.
- Classic now opens its own `SHATRANJ.TAP` to read assets, overlays and neural
  nets. It boots from any folder and under any 8.3 filename: the boot loader
  asks esxDOS for the attached TAP (`M_TAPEIN`), changes to its drive and
  folder, and opens it by its real name; ABOUT and the engine net loader reuse
  that name. Next and SpectraNext are unchanged. Classic boot, cache,
  dispatcher and computer-play tests cover the single-TAP offsets and I/O
  fallbacks.
- Build the Z80 opponent, opening book, KPK and NNUE data from the pinned
  [cx-engine](https://github.com/IgnacioMonge/cx-engine) submodule (`c2a03a3`).
  Run `git submodule update --init --recursive` after pulling. Developers can
  fast-forward the engine with `make cx-engine-update`. SpectraNext keeps its
  1.6.1 engine payload unchanged while Classic ships CX1.2 and Next 2 MB ships
  CX+2.0.
- Move the engine lab and split experiment ledgers (`experiments-classic.md`
  and `experiments-next.md`) to `cx-engine`. Update build, source export,
  attribution, report/charts, and maintenance instructions for both submodules.

### Fixed

- **Prerelease updater, Desktop Qt, and release-feed hardening**:
  - Spectrum updater (`asm/update/upd_http_z80.asm`, `esx_cwd_io.asm`,
    `update_classic.c`, `update_next_fetch.c`): suppress `BREAK` polling during
    ESP-AT teardown (`http_cleanup`) and Next `115200`-baud recovery
    (`usb_restore`) so a held `BREAK` key no longer aborts `AT+CIPCLOSE`/
    `AT+CIPRECVMODE=0` or turns a cancelled `921600`-baud download into
    `UPDATE FAILED`; flush/clear Next `_net_uart_rx_error` on HTTP entry and
    exit and retry `AT+CIPSTART` once after `AT+CIPCLOSE` instead of reusing a
    stale `ALREADY CONNECTED` stream; best-effort re-attach `SHATRANJ.tap` via
    `M_TAPEIN` (`B=0`) before Classic direct TAP relaunch; report oversized
    HTTP payloads as network errors rather than disk errors; enforce real
    `--no-crt` `__tail` RAM bounds in `tools/build_updater.py`
    (`next_upd_fetch.bin` `4,081/4,096 B` RAM with GitLab host/path).
  - Desktop Qt (`app_updater.cpp`, `engine_installer.cpp`, `main_window.cpp`):
    switch update and Stockfish HTTP requests to
    `QNetworkRequest::UserVerifiedRedirectPolicy` with explicit
    `redirectAllowed()` approval so disallowed redirects never dispatch an
    outbound request; guard manual `"Check for Updates"` while an update
    download is active and skip the 1.5 s startup check when the updater or
    banner is already active.
  - Release feed, shared C, and CI (`tools/build_update_feed.py`,
    `tools/publish_update_feed.py`, `Makefile`, `sha256.{h,c}`,
    `.github/workflows/build-{windows-client,linux-appimage}.yml`): require
    `net_cfg_classic_page` (`DAT >= 0xAA00`) and all six 32 KiB CX1.2 neural
    net blocks at `0x20000` in Classic OTA feeds; run binary structural checks
    unconditionally in `load_feed()`; clear read-only flags when reusing
    `--work-dir` on Windows; run `abi-check` and `linked-check` on
    `UPDATE_HOST`-enabled builds in `make release-spectrum`; add `extern "C"`
    in `sha256.h`, overflow-safe block loop in `sha256.c`, Windows notice
    assertions, and `SHATRANJ_DISABLE_UPDATE_CHECK=1` in desktop CI smoke runs.
- **Next CX+2.0 THINK hit clock (`F2`) and atomic `Cache8K` commit (`R1`)**
  (via `cx-engine c2a03a3`): `nclk_go` now copies `cpu_frames` into
  `nn_eff_frames` on a THINK hit (`bit 7,(cpu_max)`), preserving the `1.75×`
  hit deadline under `nn_apply_pclk`; `nn_cache_miss` invalidates `[+5]=0xFF`
  before writing key/value and commits `[+5]` last so a THINK pause/resume
  cannot read a torn `Cache8K` entry.

- Tag accepted online takebacks and their retries so a delayed reply cannot
  commit a new move at the same ply. Keep accepting bare replies from v1.6
  and v1.6.1.
- Reject unsupported STJ1 controls on Spectrum before replacing the current
  game journal. STJ2 notes and reserved words retain their existing handling.
- Restore both the ESP and the Next UART to 115200 baud after a failed
  fast ping. Honour BREAK during the fast switch before downloading the
  file. Stop the update if the slow link cannot be confirmed.
- Include the Classic TAP packer and screen helper in source archives so
  the firmware build and boot test can run from the exported tree.
- Reject incomplete Classic TAP and Next NEX files before staging an update
  feed, even when the embedded host check is disabled.
- Prevent a renamed or unidentified Classic TAP from replacing another
  copy of `SHATRANJ.tap` in the same folder.
- Save each desktop update independently and replace a previous installer
  only after the new download passes its size and SHA-256 checks.
- Keep DIRECT and MQTT sessions responsive by leaving the blocking boot
  update toggle out of the online game menu.
- Propagate the 16-bit addition carry into `BC` in Classic `ovl_dat_read`
  (`asm/esxdos/overlay_loader.asm`) when `classic_dat_base` (`0x7000`) plus the
  DAT offset crosses `0x10000`, so single-TAP `F_SEEK` reads above 64 KiB (such
  as `net_cfg_classic_page` at DAT `+0xA800`, file offset `0x11800`) land at
  the exact byte offset.
- Handle closed MQTT streams immediately, allow BREAK during SpectraNext
  connection waits and restore the correct board orientation on LOAD.
- Correct duplicate and conflicting requests, pending acknowledgements,
  room exit and peer resets in DIRECT and MQTT games.
- Recover missing save directories and empty journal files. Check that the
  Classic DAT and OVL belong to the same build.
- Restore game prompts and close stale help panels during statistics,
  disconnect and reset. Refresh size baselines, build dependencies and
  regression checks for the session, storage and Spectrum fixes.

## [1.6.1] - 2026-12-27 - Thinking Ahead

### Fixed

- Accept MQTT `UNSUBACK` (`0xB0`) headers in both the Z80 and C implementations
  of `mqtt_take_stream_packet` (`src/spectrum/transport/net.c`), stopping the
  20–120 s guest freeze when a host reopens a room and the guest switches
  sessions on Classic, Next, and SpectraNext.
- Remove the stale `0x3f` journal-error skip in `stj_xfs_save_fd` and distinguish
  open-time `SHATJRNL.TMP` failures from post-open seek/read/close errors via
  `CF` (`asm/overlay/journal/stj_codec.asm`), so SpectraNext `SAVE` recovers
  move history instead of silently writing a 0-ply save while still failing
  closed on post-open I/O errors.
- Clear the 33-byte `_spectrum_game_stats` block whenever `LOAD`
  (`stj_load_snap` on Classic/Next, `stj_xfs_settle_pending` on SpectraNext) or
  staged `Resume` (`asm/overlay/recovery/rcv_resume.asm`) consumes a clean
  `START` marker (`pend == 0x80`), preventing a rejected or cancelled restore
  right after `START` from leaking the previous game's clocks and stats into
  the new game.
- Re-enable interrupts (`ei`) before `halt` in Classic `ovl_bank_copy`
  (`asm/esxdos/overlay_loader.asm`) so pressing the divMMC NMI button during
  bank copies (for example when leaving `GAME → CPU` or redrawing the 3D
  board) does not pause execution on 128K and +2 machines until a second NMI.

### Tests & Baselines

- Add regression coverage for `0xB0` `UNSUBACK` framing and `mqtt_take_res`
  C-vs-ASM parity, SpectraNext `SAVE` missing-TMP / post-open I/O failure paths,
  Classic/Next/SpectraNext `LOAD` and `Resume` clean-`START` stats erasure, and
  Classic 128K/+2 `ovl_bank_copy` NMI safety; authorize `_spectrum_game_stats`
  imports across `control`, `journal`, and `recovery` in
  `docs/overlay_capabilities.json`.
- Update Classic, Next, and SpectraNext size baselines at `VERSION=1.6.1`. All
  fixes are verified across host tests, Z80 simulation/vectors, and CI; physical
  hardware validation of the `1.6.1` builds is pending (base `1.6` passed on
  physical Classic 48K/128K divMMC, 2 MB Next KS3, and SpectraNext).

## [1.6] - 2026-12-26 - Thinking Ahead

### Added

- Classic shows two pawns circling above `loading` as soon as its BASIC
  loader starts. The TAP loads a separate `INTRO` block first and hides the
  ROM's `Bytes:` lines. The pawns turn while the game unpacks and stay on
  screen until the banner appears. The feature uses no resident RAM.
- **GAME → CPU** plays either color offline against CX1.0 (CX+1.0 on the Next),
  a chess engine written in Z80 assembly, on Classic with divMMC, Spectranext
  and Next. BREAK asks for an early reply. Keep the TAP, OVL and DAT from the
  same build together. On the Next, CX+1.0 ships in `SHATRANJ.nex` at 28 MHz,
  requires a 2 MiB Next (`ram_req=1`; 1 MiB Next machines cannot launch 1.6
  and should stay on 1.5), uses a 512 KiB two-way transposition table
  (pages 128–191) kept across moves with a generation field, expands the move
  arena to 1,322 entries (`P_DEEP=13`, `MAX_PLY=17`), bundles an exact 24 KiB
  3-piece KPK bitbase in banks 46–47 (`tools/gen_kpk.py`, probed at ≤ 7 root
  pieces), and evaluates non-trivial positions with an H=32 8-bit NNUE v2
  (`OB=4`, `KB=2`, `SCReLU`, 8-slot Finny cache) using Z80N `MUL D,E` and
  `ADD HL|DE|BC,A` in 8 NEX banks (banks 48–55, 131,072 bytes via
  `tools/gen_nn32.py`). Classic and Spectranext stay CX1.0 and stop at 9 plies.
- On LEVEL 5 to 9, CX1.0 can reply from a 2 KiB opening book with 294
  positions and 518 weighted moves. Levels 0 to 4 skip the book.
- With GAME on CPU, Setup names the engine in **CORE** (CX1.0, or CX+1.0 on
  the Next) and sets its
  **LEVEL** from 0 to 9, saved with the other settings. Levels 0 to 2 look one
  ply ahead and make random mistakes, fewer at each level; 3 and 4 look two
  and three plies ahead with a little chance. Levels 5 to 9 target 1.9, 2.9,
  4.3, 6.5 and 9.7 seconds per move, including on a Next at 60 Hz. CX1.0
  stops from 7/16 of the target on a stable choice and from 11/16 otherwise
  (3/16 and 7/16 after a THINK hit). A search already under way can run up
  to twice the target (1.75 times after a THINK hit). Older settings
  files open at level 5. Engine fixes raise the decimal (CX1.1) and major
  changes the integer (CX2); source paths keep `cx5`.
- **THINK** (CPU pondering during the player's turn) is now available on all three
  platforms — Classic with divMMC, Spectranext and Next. It is on by default;
  switch it off in Setup, beside GAME: CPU. The computer guesses your move and prepares its reply while you
  think, for up to 16,383 frames (about 5.5 minutes at 50 Hz) or to depth 9
  (13 on the Next). THINK reuses the predicted reply from the last search
  when the position matches. On LEVEL 5 to 9 a right guess keeps the search
  and its move-stability streak. LEVEL 0 to 4 keep their depth and noise
  limits. A wrong guess restores repetition history and starts a fresh search.
  Classic and Spectranext borrow cold firmware RAM once at GAME: CPU
  entry (`0x9000..0xB5FF` / `0x9000..0xAFFF`) and restore it once
  at exit, avoiding per-move swap stalls. THINK is saved
  with LEVEL (`0..9` = THINK on, `10..19` = THINK off), so older settings
  files open at level 5 with THINK on.
- Spectrum in-game Help (`tools/gen_help_pack.py`) has been reorganized within
  its existing 3,072-byte (8 × 384 B) pack: Setup and options share page 1,
  page 2 covers **PLAY VS CPU** (CORE, LEVEL 0–9, book, THINK default on,
  BREAK early move, ANALYSIS, CPU menus and draw rules), Board + Moves fixes
  Spectrum promotion instructions and adds text commands, Top Menu documents
  both network and CPU tabs, and Network + Sync and Saves + Files are now
  separate pages while Review stays on page 7.
- In a CPU game, **EDIT → FILE → SAVE** opens the saved-game manager and
  **EDIT → FILE → LOAD** resumes a saved CPU game (restoring color, flip,
  move-log cursor, and clock). **EDIT → GAME** holds **RESET** and **LEAVE**;
  THINK is chosen in Setup. Choose one of ten separate CPU slots and confirm
  before saving or overwriting. The shortcuts are centered and a successful
  save returns to the board. **EDIT → OFFER → NOTE** saves private comments
  just as in network games. **REVIEW** opens CPU games for replay only. A
  separate move log preserves any interrupted network game.
- The computer's column in MOVES reads **SHATRANJ**. The **ANALYSIS**
  heading lines up with its rule and a yellow 4×4 ring spins at the far
  right while THINK is active. **GAME → LEAVE** asks before leaving.
  RESET asks `RESET? y/n` directly. BREAK no longer interrupts a game in progress.
- The computer accepts a draw after move 20 unless it stands better, and also
  when its last 4 moves were level and quiet: no capture or pawn move on
  either side. After move 40 and 10 such moves it offers a draw itself; if you
  decline, it counts again from zero. A lone bishop or knight against the king
  counts as level. Levels 0 to 4 judge by the material on the board, because
  their score includes the random mistakes.
- In CPU games the status line shows the core, level and player name, for
  example `SHATRANJ (CX1.0 LEVEL 5) VS ANA` (`CX+1.0` on the Next). ANALYSIS
  replaces CHAT and shows up to four half-moves as CX1.0 explores them.
- CX1.0 remembers the last 16 turns to avoid repeating won positions and
  prepares its piece-square tables from the pawns and kings on the board.
  Against a lone king it knows how to mate with bishop and knight or with two
  bishops, recognizes the draws of the wrong bishop with a rook pawn and fights
  for the key squares of a pawn. Its pruning, reductions, capture prices and
  clock thresholds were tuned together by self-play on a native copy of the
  engine, `tools/cx5_native.py`, which plays the same games as the Z80 image.
  The duel and tuning scripts are in `tools/cx5lab/`.
  The native copy also builds on macOS and runs the Next's paged table; by
  default it has the memory of a 2 MB Next and the KPK bitbase. The
  CX2 experiments are in `tools/cx2lab/`; the rejected `P_LMR2` and `Z80N`
  switches were removed from the engine source while the winning Next features
  shipped as CX+1.0, leaving Classic and Spectranext CX1.0 unchanged.
  Futility pruning treats quiet pawn moves like any other move.
  `tools/build_cx5.py` assembles it, verifies its SHA-256 digest and writes
  the image each firmware carries. CX1.0 now uses a two-way transposition table.
- `make engine-check SPXN_DIR=...` builds and tests a modified CX1.0 on all
  three targets before accepting its SHA-256. The Next bridge gets its
  addresses and lengths from the engine build.
  The linked games check writes outside engine memory. They run in `full-check` for Classic and Next and in
  `spectranext-size-check` for the cartridge.
  The Setup and chat tests now check where Setup selects CPU and how
  GUI_LOG protects the engine's workspace before enabling chat rendering.
- `make engine-test` checks the C99 console opponent. `make computer-test`
  compares the engine in the three linked Spectrum builds with the reference
  image and plays games through their menus with THINK, including a RESET
  during the search. Next runs at both 50 and 60 Hz.
  On Spectranext it also fails each cartridge read of a RESET and checks that
  the overlay pages come back.
  `tools/e2e_bench.py` plays the CPU on the emulated machines with the
  `computer-game` scenarios.
- `tools/chess_match.py` and `tools/chess_series.py` play paired games against
  the original Quirkafleeg 2.9 Spectrum snapshot, supplied separately, and
  export them to PGN.
- The engine report generator builds the public page and the README chart
  from the records of six 300-game Classic matches, a 200-game match and a
  1,000-game UCI gauntlet on the Next, THINK predictions and the endgame tests.
- The READMEs open with what is new in 1.6, shown on Setup and a CPU game
  in 3D, the Spectrum 3D gallery shows the redrawn pieces, and Piece sets
  and board themes shows the three 3D sets. [docs/engine.md](docs/engine.md) presents CX1.0: how to
  play it, its levels, THINK, how it plays, its results and how those games
  were played. The 3,000 games ran on the 1.6 engines: on Classic,
  four matches with each program on its own clock and THINK on, and two with a
  ten-second limit for both sides; on the 2 MB Next, 200 games against
  Quirkafleeg Next Beta 2 and 1,000 against Demolito and Koivisto 9.0. An
  animated chart shows every game, and the Spectranext site adds the full engine report at
  `/engine/`. Release notes for 1.6 come in the six languages of the READMEs.
- `docs/cx5-intentos.md` is the single record of what has been tried on CX1.0
  and why it failed. `AGENTS.md` makes every agent read it before working on
  the engine and record the outcome afterwards.
- In REVIEW, an **EXIT** tab returns directly to Setup.

### Changed

- Shatranj is now licensed under the GNU General Public License version 3
  or (at your option) any later version, replacing GPL-2.0. `LICENSE`, the
  READMEs, the About screens on every platform and the Spectranext site say
  so, and `THIRD_PARTY_NOTICES.md` also credits the ZX0 decoder in the
  Classic loader and CX1.0's opening book.
- A Spectrum that finds no network when it starts opens Setup by itself, and
  GAME offers only REVIEW and CPU until the next reset. It no longer waits at
  a retry notice for BREAK. That notice remains for a link that worked and
  was lost later, where BREAK now leaves the same two choices. An overlay
  that fails to load from SD is not taken for a missing network: Setup names
  the SD error, and the next return to Setup tries the network again. START no
  longer checks the network again. On a cold start Spectranext waits up to
  7 seconds for its address before it gives up, as the ESP targets already did.
- All three Spectrum builds share the THINK code. Classic and Next also
  share routines for the 2D board and esxDOS file operations. Reusing the
  ESP-AT commands for baud recovery and flow control saves 30 bytes in
  MQTT_CONNECT on Next. The development notes track the new memory margins
  and pending hardware checks.
- The SNTP clock retry of MQTT_TX, the STJ header check of REVIEW and the
  FILE browser's newest-save choice now run as hand-written Z80 on Classic
  and Next. On both, MQTT_TX shrinks by 137 bytes, FILEUI by 97 and REVIEW
  by 94. On Classic those three overlays now have 131 to 166 bytes of room.
  Their tests run the Z80 against the C it replaces.
- CONTROL (`control_ovl.c`), `uart_flush.inc` and
  resident helpers (`mqtt_session_protocol.c`, `game_protocol_extra.c`,
  `platform.c`, `board.c`, `esp_at.c`) now run as hand-written Z80 on Classic
  and Next, with six new C-vs-ASM differential vectors and zero-cost
  rebalancing of Classic's `0x9000..0xB600` CPU-lent window. Against
  `69d0d1ea`, resident code shrinks by 247 bytes on Classic and 262 bytes on
  Next, `CONTROL` by 611 bytes on both, Classic `MQTT_CONNECT` by 21 bytes
  and TAP by 181 bytes on Classic / 262 bytes on Next. CONTROL names every
  message with one table instead of a branch for each.
- The [developer guide](docs/README.md) links source directories to their
  tests. The development checkout groups contracts by topic and separates
  open checks from past audits and completed plans.
- The STJ1 and STJ2 test games moved from `work/stj2/muestras/` to
  [tests/fixtures/stj/](tests/fixtures/stj/). Use `tools/stj_read.py` to
  inspect either file. The original format prototype and its generated
  report have been retired.
- The CLASSIC 3D pieces on Classic and Spectranext have cleaner outlines and
  less shading, and the king carries a wider cross.
- The SCULPT 3D pieces on Classic and Spectranext are redrawn with a separate
  base, less shading, a narrower rook and a shorter king.
- The ULA 3D board redraws move hints faster and frees 32 bytes in the
  Classic 3D bank.
- On a 48K Classic the CPU game takes divMMC banks 12 to 14. From then until
  the next restart, the overlays cached there load from SD.
- Spectranext shares the hand-written Z80 code of Classic and Next and keeps
  cold code in the overlays, which gives back about 7 KiB of the memory
  between the program and its stack. Its overlays take 17 of the 18
  cartridge pages. Nothing changes on screen.
- Spectranext builds the SpectraNext driver at `b3acb5a` with its Z80 send,
  receive, poll and socket routines (`-DSPXN_Z80_IO`), smaller than the C
  ones.
- Classic overlays for Setup, saves, settings, statistics and messages
  have been streamlined to fit their 2,048-byte slots. Moving more Setup
  labels and options into `SHATRANJ.DAT` frees 93 bytes in MENU_CONFIG.
- Smaller board and text drawing routines save 207 bytes of resident
  memory on Classic.
- Building the save prompt in FILEUI and sharing ULA text drawing code
  free another 180 bytes of resident RAM on Classic and Spectranext.
  Moving socket setup into the two Spectranext connection overlays
  frees a further 148 bytes there. The size and ABI checks track the
  new layout.
- Classic and Spectranext free another 208 bytes of resident RAM by
  building MQTT PUBLISH packets in the two overlays that send them
  and shortening timezone changes and notice waits. Each OVL file
  grows by 274 bytes. New tests check both builders, clock retries,
  network servicing and BREAK during notices.
- Classic uses one ZX0 decoder for the TAP and the 3D board. The loader
  reuses the resident overlay tables and reads the compressed board in
  one pass. The DAT now occupies 33,382 bytes. The checksum also counts
  carries to detect repeated high-bit errors after decompression.
- Setup shares the connection loop across transports. Starting a game
  reuses the board preview when it already faces the player. Session
  resets share code for clearing pending requests and takeback history.
- The [size report](docs/size-report.md#measurements-by-revision) lists
  the room for new features in resident memory and overlays on each target.
- Next runs its startup code in the space above the tilemap header and
  copies the resident code directly to each overlay page. Together with
  the session changes this frees 574 bytes of RAM.
- Next frees 64 bytes of resident memory by moving keyboard event capture
  and square parity into the extension. Keyboard polling remains available
  during paging. Pieces and markers share a smaller sprite slot lookup.
- The Next NEX now occupies 22 banks (360,960 bytes), ten of them for the KPK
  bitbase and the neural network. Startup expands
  the 3D kernel and the first graphics bank. Bank 39 and scratch page 81
  are available for other uses. The 3D pieces share a pretrained TramaZX
  Max dictionary and leave 3,732 bytes free in page 77. The source export
  includes the dictionary, TramaZX v0.11.1 and its licenses. Building the
  NEX requires a C++17 host compiler and skips dictionary training.
- The CX1.0 notes now record the cost of compressing evaluation tables
  and review ideas from other chess engines.
- Opening Help uses 34 fewer resident bytes and eight fewer stack bytes
  on each Spectrum target. Classic and Spectranext also use less memory
  for loading overlays and piece sets. Linked tests cover the Help call,
  atlas bounds and the 3D decoder.
- Next uses UartZX `c70cf97` to reuse video timing for baud changes.
  Together with the shorter ESP reset sequence this saves 26 bytes of RAM.
- The size baselines now guard the smaller resident and MENU_CONFIG
  overlay on all three platforms, the smaller Classic TAP and DAT,
  the smaller Spectranext TAP and OVL, and the smaller Next NEX, extension
  and BSS. Spectranext CI installs `chess==1.11.2` and `z80==1.2.0`
  for its linked tests.
- Returning to Setup keeps the current settings, including CPU mode and the
  human player's color. Startup still loads the settings saved with SAVE,
  which remembers GAME: CPU and your color in it too.
- On the Next the code that runs CX1.0 and THINK lives in the engine's own
  pages. It takes 84 bytes of the program instead of 858, reads the keys
  sooner while the computer thinks and keeps a 3D board up to date. The 2 KiB
  tilemap header now loads into bank 5 page 11 (`0x2000..0x27FF`), so THINK
  copies CX1.0's entry page once into bank 7 page 14 and executes core, `EXT`,
  `cxext.asm`, `moves.inc` and `WORK` (`0x2000..0x3FFF`) without memory wait
  states, while root-only `EVAL`/`ROWS`, the engine stack and `IM2` live in
  page 89 (`0x7000..0x7F00`).
- CX1.0 fits the adaptive clock, BREAK interruption, signed overflow guard in
  `cx_score`, `di`/`ei` clock arming and live analysis in the existing engine
  image. It checks the time limit, BREAK and ANALYSIS once per frame instead
  of at every node, which takes about 0.7% fewer cycles at depth 5 with the
  same moves.
- CX1.0 stops its move list three bytes before the end of the list area; it
  could write one byte past it. The endgame code enters `ct_window` through
  a label, and an `ASSERT` guards the bytes the root patches there. Neither
  change alters play.
  The Z80 match runner requests a move with BREAK when a tournament sets a
  tighter time limit.
- The CPU game emulator test checks the status line, ANALYSIS and the return
  to Setup. It times the replies by the machine's own frame counter, allows
  for polling delays when comparing levels and retries empty board reads while
  the Next 3D renderer borrows the board's memory.
- The resident code that loads overlays, saves games, browses files and runs
  the CPU game is hand-written Z80 now, which leaves about 1,000 more bytes
  above the program on the three platforms.
- On Spectranext the CPU game borrows five overlay pages and Setup refills
  them from `SHATRANJ.DAT` when it ends. Aligning the engine to a 256-byte
  boundary saves 1,536 bytes and brings the DAT to 52,736 bytes, while
  omitting those five duplicated pages from `SHATRANJ.OVL` shrinks it to
  about 43.4 KiB (-20 KiB; 43,430 bytes with `CONTROL` in `COMPUTER_IDLE`,
  down from 43,937 before the 1.6 baseline refresh) so the `SPXI`
  cartridge installer fits within its
  23-page SRAM staging cap and startup verifies `SHATRANJ.DAT`'s fingerprint
  before filling them. Install the matching TAP, OVL and DAT together on both
  Classic and Spectranext.
- Public source exports leave out the match tools against Quirkafleeg and
  their tests.
- Test scripts run again only when a file they read has changed, and the ones
  that check the linked firmware run in parallel. Firmware builds compile the
  resident C and compress the NEX pages in parallel. All the worktrees of a
  checkout share what passed. Editing the ASM vectors no longer reruns every
  script that uses their helpers, which are now in `tests/tools/asm_harness.py`.
  `make clean` in the main checkout, or deleting its `build/test-passes`,
  makes every test run again.
- `AGENTS.md` keeps `make full-check` and `make firmware-check` for releases.
  Commits need only the checks of the areas they change.
  `.claude/settings.json` makes Claude Code ask before it runs either one.
- An audit and size pass on `9b280cca` frees 118 bytes of resident memory
  on Classic and Spectranext, 10 on Next and 86 in the Next extension. Key
  repeat reads its delays from one table. The input row is drawn without
  clearing it first. The 2D board, the 2D pieces and the panel clear keep
  their counters in registers. Session resets clear five flags as one
  block. New tests compare key repeat and the board loops with models.
- On a 48K Classic, STUDY reads its GAME SETUP text from `SHATRANJ.DAT`
  and fits a small divMMC cache slot again, so MENU_LOGIC returns to the
  cache. The build stops if a cached overlay loses its slot. REVIEW checks
  the game file signature in 42 fewer bytes. FILEUI and REVIEW_FILES share
  the directory close, which leaves 34 free bytes in FILEUI on Classic.
- The size baselines of the three platforms guard the smaller layout and
  allow RESTORE 9 more bytes.
- Spectranext TAP shortens its BASIC loading splash pause from 2.0 s (`PAUSE 100`)
  to 0.5 s (`PAUSE 25`).
- Setup now opens fully expanded on CREATE/DIRECT defaults with UTC+0 and
  cursor on GAME, removing the progressive wizard, and redraws roughly 2×
  faster with attributes painted before pixels.
- DIRECT hosts now wait three 450-tick windows (27 s instead of 18 s) before
  timing out a quiet peer, matching slow opponent Y/N decisions on both
  Spectrum and PC.
- MQTT/ROOM on Classic and Next ESP targets requires ESP-AT firmware
  supporting `AT+CIPRECVMODE` (tested with AT 1.7 and 2.x).
- CX1.0 cold routines share six common includes across `cxext.asm` and
  `cx_p14_cold.inc` with bit-identical engine images. CX1.0 and CX+1.0
  update search bounds faster, and on Next CX+1.0 reuses the parent
  position's neural network state and fuses capture updates into the neural
  network loops (at depth 6 across 300 positions, 0.32% fewer cycles on
  Classic and 1.69% fewer on Next with one wait state, with identical search
  results). The E2E bench (`tools/e2e/`) is updated for 1.6 Setup/CPU menus,
  STJ2 note word counts, Next MMU banking, and macOS paths.
- Spectrum builds use less resident memory after the pre-release audit and
  directed shrink pass; linked tests cover the assembly Setup path on all
  three targets, and the invalid-move notice is renamed from `Bad move` to
  `Illegal move`.

### Removed

- Source that no build used: the C version of the save overlay and its two
  host tests, a keepalive helper, an overlay stub, the `journal_dump`
  Spectrum utility and 49 unused texts. The resident program and the overlays
  share one copy of the compiler's optimization rules,
  `tools/netchesszx_copt`.
- Wrappers and duplicate texts of the Spectrum programs. The resident part is
  233 bytes smaller on Classic, 255 on Spectranext and 200 on Next. The MQTT
  presence, DIRECT handshake and Help key logic each have one source for the
  firmware and the host tests.
- About 3,700 lines of repeated scaffolding in the tests that compare the Z80
  code with its C reference. They run the same cases.
- PC client code for older Qt versions and for missing artwork. Building the
  client needs Qt 6.10 or later. `build-msvc.ps1` has no `-BuildDir` and the
  `msvc-debug` preset is gone. A saved piece set that the client does not
  include opens as *merida*. Three hidden buttons and labels are gone too.

### Fixed

- On the Spectrum, `Illegal move` (renamed from `Bad move`) now clears after
  about five seconds instead of staying until the next notice. In a CPU game,
  ENTER prompts `Type move/cmd` and no longer mentions chat.
- If loading a CPU game on Spectranext fails before the first overlay
  page changes, returning to Setup skips the extra reads from
  `SHATRANJ.DAT`. After a failed RESET, the loader still restores the
  pages the game had already borrowed.
- On Spectranext, XFS now discards the file handle after a failed close
  so the next open does not try to close it again. A failed directory
  close keeps its handle for a retry.
- The Classic 3D board reserves `0x3DF0..0x3DFF` for divMMC NMI handling
  and records bank 15 at `0x3DF9` when building the image.
- The Classic theme test in `make test` and `make full-check` now checks
  the entire square drawing routine after the shared 2D code moved.
- The CPU memory check no longer reports the jump from
  `_computer_wait_frame` to `plain_wait` in the THINK image when another
  label is linked at that address.
- The CPU memory check recognizes data declared in inline assembly in
  headers. It no longer reads the configuration signature as Z80 code.
- Against a lone king, CX1.0 now scores losing a minor piece below repeating
  the position. Together with adjusted scores for both kings, this restored
  all eight missed bishop-and-knight mates in the 100-position test.
- The match report now keeps bootstrap samples scoring 0% or 100% at the
  ends of the Elo distribution when calculating confidence intervals.
- `tools/emu_desktop_play.py` stops when it cannot back up the desktop
  client's settings. It used to go on and delete them at the end.
- `make full-check` runs the Next 3D board tests, which no target ran. They
  expect the selected square to stay visible under the cursor.
- Public source exports include the build and test inputs for CX1.0, the
  opening book, the MQTT test broker and Staunton asset generation.
- On LEVEL 5–9, THINK keeps its time limit when the player matches
  the prediction before CX1.0 has started its clock. A regression test pauses
  the first search at five points on Classic and Next.
- On Classic with divMMC, NMI opens the esxDOS menu during either turn in
  GAME: CPU, with THINK on or off. Closing the menu resumes the game and
  any search in progress. The linked tests check for one menu per press.
- In Setup on the Spectrum, HELP, SAVE/EDIT and START stay on screen when
  GAME: JOIN has no address yet. SAVE and START take you to the missing field.
- In Setup, going back to GAME: CREATE after SAVE under CPU no
  longer treats a valid PORT as missing.
- A private note written before the first move no longer mixes the previous
  game's figures into STATS.
- On Next, the captured pieces in STATS no longer use IY while interrupts
  are on. The ROM interrupt handler writes through IY and could corrupt
  memory.
- A RESIGN still waiting for its acknowledgement is dropped when the
  opponent leaves an MQTT game. It used to stay pending.
- RESTORE and the save file check reject a board with more than 32 pieces,
  which the Next cannot draw with its 32 sprites.
- `make test` passes on macOS with Apple clang 21. The DIRECT overlay's
  host-only variables no longer stop the build, and the FILEUI policy test
  no longer copies a string onto itself.
- On ZX Spectrum Next, esxDOS `/SYS` operations use the NextZXOS system drive
  (`$`) instead of the current drive (`*`), so launching `SHATRANJ.nex` from
  an external SD card (`D:`) reads and saves configuration, saves and PGNs
  on `C:/SYS` without `CONFIG I/O ERROR`.
- SpectraNext preloads borrowed overlay pages 0–4 from `SHATRANJ.DAT` at boot,
  skips redundant DAT reloads on warm CPU RESET/LOAD (`spxn_think_warm`),
  flushes keys and retries TNFS SPACE aborts under `Loading CPU...`, retries
  initial `SHATRANJ.DAT` reads and boot overlay preloads after SPACE aborts
  (while non-SPACE errors still fail closed), exempts
  `ROM_ERR_EOF` (`0x21`) in `fileui_marker_close()`, copies the MQTT broker
  hostname into `mqtt_packet_ovl` before `spxn_resolve()` so room-letter
  broker selection works, cancels pending clock retries in `app.c` before
  entering REVIEW or HELP, creates `/CFG` via `esx_mkdir` before
  `OPEN|O_CREAT` across config/fileui/review/journal overlays, and supplies
  missing stubs in `tests/spectrum/test_spectranext_link.c`.
- Build, release, and export checks now update the Classic/SpectraNext
  in-game changelog to 1.6 (with a `VERSION` match guard), count
  `loading_blit` entries rather than tick slices in `test_classic_unpack.py`,
  allow `test_uartzx.py` to pass in `.git`-free public exports, and remove
  broken links to unexported internal docs from `docs/size-report.md`.
- Session and network fixes: DIRECT PC host renews liveness on duplicate
  control requests so 60-second prompts no longer drop around 17 s; MQTT
  Spectrum host generates a fresh session ID on reconnect so a dropped guest
  can rejoin instead of receiving `BUSY`; MQTT guest side switches on live
  `H` announcements always refresh subscriptions and presence even after `F`
  with a reused session ID; MQTT PC guest cancels its READY
  join-reannounce timer while a LOAD prompt is open; PC MQTT chat during a
  pending control request keeps liveness armed; duplicate LOAD chunks no
  longer clear a pending local move (DIRECT and MQTT); network games reject
  moves while a restore is pending; Spectrum crossed
  requests (`LOAD` vs `RESIGN`/`TAKEBACK`, `RESET` vs `RESIGN`), chat during
  a rejected `RESET` replay window, and moves arriving while awaiting `RA` no
  longer stall turns or desync boards; `game_message_loop()` skips key
  polling while `mqtt_payload_count != 0` only on MQTT (and aborting MQTT
  clears the queued payload count and head) so Help/About cannot overwrite
  queued MQTT payloads without blocking keyboard input or `BREAK` after
  switching to DIRECT; typing in chat/editor no longer
  accidentally accepts an arriving opponent Y/N prompt (Spectrum editor keeps
  the keyboard until submitted or cancelled; PC prompts default to No with
  `Y`/`N` mnemonics removed).
- Storage, journal, and recovery fixes: Spectrum saves, `LOAD` staging,
  journal adoption, checkpoint scan/readback, move-list replay, and
  checkpoint recovery accumulate short even/odd storage reads on Classic,
  Next, and SpectraNext XFS until a full chunk or true EOF (rejecting
  genuinely odd-length files so count and CRC stay synchronized), settle any
  armed staged journal via `SAVELOAD` entry 4 (`HL = 2`) before Classic/Next
  `LOAD` so CPU loads cannot overwrite a suspended network `SHATJRNL.TMP` and
  network `RN` paths preserve recovery count/CRC (also reading `SHATJRNL.CPU`
  when saving a disabled CPU journal), keep the current journal isolated on
  read errors before creating `.TMP`, and trim trailing incomplete STJ2 notes
  during partial-checkpoint Resume while re-verifying the full original
  checkpoint CRC across the trim pass so subsequent saves succeed;
  `tools/stj_read.py` reports a trailing torn note on a partial STJ2 as a
  remark (exit 0) while still failing on complete STJ2, interior corruption,
  bad CRC, and `.TMP`.
- Startup, Setup, audio, and CPU NMI fixes: Classic `ovl_close` now preserves
  `IX` across `esxDOS` `F_CLOSE` (`0x9B`) so returning to Setup from
  `GAME: CPU` or `CREATE`/`JOIN` on 48K (`esxDOS 0.9.0`) no longer drops into
  offline `ESP/WiFi failed` mode (covered by a new Z80 regression vector in
  `tests/tools/test_classic_overlay_dispatch.py`); offline startup checks the
  hardware clock on Classic and Next (explicitly modeled and target-checked
  in `tests/tools/test_computer_play.py`, alongside `ED B0` opcode validation
  on the Classic `relac` NMI breakpoint and exact `CALL computer_unmap`
  verification in `tools/check_cpu_lent_ram.py`); Spectrum Setup retains
  preference changes on return; muting stops queued audio immediately; and
  Classic THINK NMI stack detection tests bit 6 (`SP < 0x8000`) so a user
  stack at `0xF000` is recognized as safe.
- Desktop client and PGN fixes: accepted `TAKEBACK` is excluded from Qt's
  3-second UI answer replay (delegating genuine duplicates to the session
  core, which preserves the accepted remote `TAKEBACK` latch across rejected
  illegal moves within the 40-byte `SessionState`) and cached answers and
  Stockfish rejections are invalidated when moves, takebacks, restores, or
  game resets occur so a second `TAKEBACK` after a new move prompts again;
  agreed draws clear `directUiBusy_` so
  Restart, Save, Load, and chat stay usable; delayed remote-move flashes after
  a pause or timeout no longer apply an already-timed-out move; macOS modal
  sheets no longer block clicks when an opponent prompt arrives; cancelling a
  local confirmation restores connected UI buttons; a fresh RESET right after
  game over is not treated as a replay; `/load` with no filename opens Saved
  games; macOS port-5000 listen failures note that the port is in use
  (AirPlay Receiver); desktop packages now bundle all six piece sets (adding
  TotoY); Gioco attribution in `THIRD_PARTY_NOTICES.md` and `source.json` is
  corrected to `sadsnake1` (CC BY-NC-SA 4.0); the PGN reader accepts UTF-8 BOM
  and tag names longer than 15 characters on PC and Spectrum; and macOS
  desktop tests clean up temporary `.plist` preferences.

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

[Unreleased]: https://github.com/IgnacioMonge/shatranj/compare/v1.6.1...main
[1.6.1]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.6.1
[1.6]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.6
[1.5]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.5
[1.4]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.4
[1.3]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.3
[1.2]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.2
[1.1]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.1
[1.0]: https://github.com/IgnacioMonge/shatranj/releases/tag/v1.0
