# CX1.2 & CX+2.0, the chess engines inside Shatranj

Shatranj's built-in chess engine is written in Z80/Z80N assembly and runs on the
Spectrum itself, with no network and no PC: **CX1.2** on Classic with divMMC and
on Spectranext (with automatic **CX1.0** table fallback if `SHATRANJ.NET` is
unavailable), and **CX+2.0** on the 2 MB Spectrum Next. Choose **GAME → CPU** in
Setup on any of the three targets (Setup's `CORE` label and the in-game status
bar read `CX1.2` on Classic and Spectranext — or `CX1.0` on Spectranext fallback
— and `CX+2.0` on Next).

<p align="center">
  <img src="screenshots/shatranj-1.6-cpu-2d.png" alt="A game against Shatranj's built-in Z80 chess engine on a Spectranext, with the ANALYSIS line showing the moves the engine is exploring" width="640">
</p>

- Ten levels, from beginner mistakes to about ten seconds per move (phase-scaled across 7 slots on Classic and Spectranext CX1.2, and proportionally on Next CX+2.0).
- **THINK** prepares its reply while you think (including `F2` hit-clock synchronization and `R1` atomic `Cache8K` commits on Next CX+2.0).
- A 2 KiB opening book, dedicated endgame knowledge, **six 32 KiB 32-unit int8+LUT QAT neural nets** (7-slot phase clock and SPSA per-slot search constants) embedded in the single Classic `SHATRANJ.tap` (`327,701 B`) and shipped as `SHATRANJ.NET` (`196,608 B`, 48 relocated 4 KiB Option-S1 pages) on **Spectranext** (both Direct HTTPS and PSRAM installer, firmware `1.4+`, validated on stable `2.1`), and on the **2 MB Next (`CX+2.0`, `SHATRANJ.nex` `770,560 B`)** a pure `3×H128` Q-split NNUE (`pr=5`, `OWN=0`, `P_NN32_MARGIN=80`) across 62/64 pages (banks `48..63` & `96..110`), six shared BRAM 0-wait loops in Page 14, a 64 KiB runtime `Cache8K`, a 512 KiB 48-bit phase-pure TT, and a 24 KiB 3-piece KPK bitbase.
- **2,200 real board games** across Classic CX1.2 and Next 2 MB CX+2.0 (THINK off, no opening book), backed by multi-thousand-game virgin holdout confirmations and 1,200 Syzygy endgame checks: [results](#results).

[Play it](#play-it) · [Levels](#levels) · [THINK](#think) ·
[Results](#results) · [Test conditions](#test-conditions) ·
[How it plays](#how-it-plays) · [Where it lives](#where-it-lives) ·
[Credits](#credits-and-copyright)

## Play it

1. On Classic, copy the self-contained `SHATRANJ.tap` (which embeds assets,
   overlays and all six neural nets). On Spectranext (firmware `1.4+`), load
   `https://ignaciomonge.github.io/shatranj/` directly from the web or install
   locally via `https://ignaciomonge.github.io/shatranj/install/` (both deliver
   `SHATRANJ.tap`, `SHATRANJ.OVL`, `SHATRANJ.DAT`, and `SHATRANJ.NET` together).
   The Next needs only `SHATRANJ.nex` (2 MB RAM required; 1 MB Next machines
   should stay on 1.5).
2. In Setup, set **GAME** to **CPU**, then choose your **COLOR** and a
   **LEVEL** from 0 to 9. Black lets the computer open.
3. Press **START**.

A Spectrum that finds no network at power-on opens Setup by itself with
**REVIEW** and **CPU**, so you can play straight away.

| During the game | Key |
| --- | --- |
| Move a piece | Cursor keys or `Q` `A` `O` `P`, then **Space** on the source and destination squares |
| Type a move | **Enter**, then `e2e4` |
| Make the computer move now | **BREAK** while it thinks |
| Menu | **EDIT**: FILE (SAVE, LOAD), GAME (RESET, LEAVE), OFFER (DRAW, RESGN, NOTE), THEME, STATS, INFO |

The status line reads `SHATRANJ (CX1.2 LEVEL 5) VS ANA` on Classic and
Spectranext (`CX1.0` on Spectranext if `SHATRANJ.NET` is unavailable, and
`CX+2.0` on the Next). While the computer
thinks, **ANALYSIS** takes the place of the chat and shows up to four
half-moves of the line it is exploring.

- **Draws.** The computer accepts a draw after move 20 unless it stands
  better, or when the last four moves were level and quiet. After move 40 it
  may offer one itself.
- **Saving & loading.** **FILE → SAVE** keeps the game, with your notes, in one
  of ten CPU slots, apart from network games. **FILE → LOAD** resumes any saved
  CPU slot directly on **Enter** (no Y/N prompt) and continues against the
  computer with the saved side, clock, and move log; prior move-repetition
  history (`cx_ring`) resets on load. Open saved files read-only with **REVIEW**.
- **Notes.** **OFFER → NOTE** pins a private comment to the position.
- CPU games have no takeback. On Classic, the divMMC NMI menu
  opens during either turn and the game carries on when you close it.

## Levels

| LEVEL | How it plays |
| --- | --- |
| 0, 1, 2 | Looks one move ahead and makes random mistakes, fewer at each level |
| 3, 4 | Looks two and three half-moves ahead, with a little chance |
| 5 | About 1.9 seconds per move (the default; scaled by phase on Classic/Spectranext CX1.2 and Next CX+2.0) |
| 6 | About 2.9 seconds |
| 7 | About 4.3 seconds |
| 8 | About 6.5 seconds |
| 9 | About 9.7 seconds (Classic and Spectranext CX1.2 scale across 7 slots `400/510/750/735/640/490/325` frames with `510` fallback without nets; Next CX+2.0 scales proportionally via `nn_apply_pclk`) |

On levels 5 to 9 the time is a target, not a limit. The computer stops early
when its choice stays the same and may spend up to twice the target on a hard
move. On **Classic and Spectranext CX1.2 with neural nets**, the 7-slot
selector (`net_match7`, Bank 13 `0x3E03` on Classic and THINK Page 4 on
Spectranext) updates the LEVEL 5–9 target frames across seven root-position
slots before each search (slot 6 separates `<8` pieces without reading storage):

| Slot & root pieces | Active net | LEVEL 5 · 6 · 7 · 8 · 9 (frames at 50 Hz) | LEVEL 9 nominal |
| --- | --- | ---: | ---: |
| Slot 0 (`8–16`, with queens) | Net 0 | `75 · 113 · 169 · 254 · 400` | 8.0 s |
| Slot 1 (`8–16`, no queens) | Net 1 | `96 · 144 · 216 · 323 · 510` | 10.2 s |
| Slot 2 (`17–24`, with queens) | Net 2 | `141 · 211 · 317 · 476 · 750` | 15.0 s |
| Slot 3 (`17–24`, no queens) | Net 3 | `138 · 207 · 311 · 466 · 735` | 14.7 s |
| Slot 4 (`25–28`, any) | Net 4 | `120 · 180 · 271 · 406 · 640` | 12.8 s |
| Slot 5 (`29–32`, any) | Net 5 | `92 · 138 · 207 · 311 · 490` | 9.8 s |
| Slot 6 (`<8` pieces) | Tables only (no SD read) | `61 · 92 · 137 · 206 · 325` | 6.5 s |
| Fallback (nets absent/unreadable) | Tables only | `96 · 144 · 216 · 324 · 510` | 10.2 s |

On **Next 2 MB (`CX+2.0`)**, `nn_apply_pclk` scales `cpu_frames` proportionally
by phase (`[129, 124, 137, 143, 118, 103, 75] >> 7`, yielding
`[487, 468, 518, 540, 446, 389, 283]` frames at LEVEL 9 / `484` nominal frames)
only during timed searches (`cpu_mode == 0 && cpu_max == 7`), keeping mailbox
`0x2006` read-only and leaving fixed depths `1..6`, `THINK`, and `THINK` hits
(`F2` copies `cpu_frames → nn_eff_frames`) intact.

Levels 5 to 9 also use the opening book. On a 2 MB Spectrum Next
(`CX+2.0`), it runs at 28 MHz and searches up to 13 half-moves deep instead of 9.
**SAVE** in Setup keeps GAME: CPU, your colour, LEVEL and THINK.

## THINK

THINK is classic chess pondering: it lets the computer use your thinking time.
It is on by default: switch it off or on in Setup, beside GAME: CPU.

While you think, the engine guesses your move and prepares its answer. A small
yellow ring spins at the right of ANALYSIS while it works. If you play the
move it expected, it keeps that work, so it replies sooner or plays stronger
(up to 1.75 times the target on levels 5 to 9). If you play something else,
it starts afresh. The keyboard stays as responsive as without THINK. On Next
CX+2.0 (`c2a03a3`), fix `F2` synchronizes `nn_eff_frames` from `cpu_frames` on
THINK hits so the 1.75× deadline stays exact under `nn_apply_pclk`, and `R1`
invalidates and commits `Cache8K` entries atomically across THINK pauses.

## Results

All 2,200 board games in the chart below were played with **CX1.2** (Classic
3.5 MHz) and **CX+2.0** (Next 2 MB 28 MHz `1-wait` `BRAM={10,14}`), with **THINK
off** and **no opening book** for clean, reproducible clock parity.

<p align="center">
  <img src="assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj (Classic CX1.2 / Next 2 MB CX+2.0, 2,200 games, THINK off): Classic own clocks (300g each) Colossus 4.2 95.5% (280-13-7), Quirkafleeg 48K 3.3 71.5% (191-47-62), Quirkafleeg NNUE 128K 2.1 51.3% (124-60-116), Stockfish 19 2100 71.2% (188-51-61); Next 2 MB 28 MHz 1-wait (200g each) Stockfish 19 2300 85.5% (156-30-14), Quirkafleeg Next Beta 4 45.5% (55-72-73); Classic 10 s cap (300g each) Colossus 4.2 98.5% (293-5-2), Quirkafleeg 48K 3.3 54.2% (130-65-105)." width="880">
  <img src="assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj (Classic CX1.2 / Next 2 MB CX+2.0, 2,200 games, THINK off): Classic own clocks (300g each) Colossus 4.2 95.5% (280-13-7), Quirkafleeg 48K 3.3 71.5% (191-47-62), Quirkafleeg NNUE 128K 2.1 51.3% (124-60-116), Stockfish 19 2100 71.2% (188-51-61); Next 2 MB 28 MHz 1-wait (200g each) Stockfish 19 2300 85.5% (156-30-14), Quirkafleeg Next Beta 4 45.5% (55-72-73); Classic 10 s cap (300g each) Colossus 4.2 98.5% (293-5-2), Quirkafleeg 48K 3.3 54.2% (130-65-105)." width="880">
</p>

### ZX Spectrum Classic · own clocks (CX1.2, 3.5 MHz)

Each 300-game match used 150 paired openings played with both colours (LEVEL 9
7-slot phase clock, THINK off, no opening book; Stockfish 19 held to 2100 at
50,000 nodes/move).

| Opponent | Won · drawn · lost | Share of points (95 % CI) | Relative Elo (95 % CI) | Mean time (CX1.2 vs rival) |
| --- | ---: | ---: | ---: | ---: |
| [Colossus 4.2](https://en.wikipedia.org/wiki/Colossus_Chess) | 280 · 13 · 7 | **95.5 %** (93.3–97.3) | +531 (+458 to +625) | 11.37 s vs 14.96 s |
| [Quirkafleeg 48K 3.3](https://frontpoint-sport.com/quirkafleeg/zx.html) (`AVG10`) | 191 · 47 · 62 | **71.5 %** (66.7–76.3) | +160 (+120 to +203) | 10.54 s vs 9.16 s |
| [Quirkafleeg NNUE 128K 2.1](https://frontpoint-sport.com/quirkafleeg/zx.html) (`AVG10`) | 124 · 60 · 116 | **51.3 %** (46.7–56.0) | +9 (−23 to +42) | 10.42 s vs 9.24 s |
| [Stockfish 19](https://stockfishchess.org/), 2100 (`50k` nodes) | 188 · 51 · 61 | **71.2 %** (66.3–75.8) | +157 (+118 to +199) | 10.91 s vs 50k nodes |

### ZX Spectrum Next 2 MB · 28 MHz `1-wait` (CX+2.0)

Each 200-game match ran on Suites 21–22 (100 paired openings × 2 colours) under
exact calibrated 28 MHz `1-wait` timings (`BRAM={10,14}`, `484` nominal frames,
THINK off, no opening book).

| Opponent | Won · drawn · lost | Share of points (95 % CI) | Relative Elo (95 % CI) | Mean time (CX+2.0 vs rival) |
| --- | ---: | ---: | ---: | ---: |
| [Stockfish 19](https://stockfishchess.org/), 2300 (`25k` nodes) | 156 · 30 · 14 | **85.5 %** (80.8–89.5) | +308 (+249 to +372) | 8.72 s vs 25k nodes |
| [Quirkafleeg Next Beta 4](https://frontpoint-sport.com/quirkafleeg/zx.html) (`AVG10`) | 55 · 72 · 73 | **45.5 %** (39.8–51.3) | −31 (−72 to +9) | 8.59 s vs 8.44 s |

Against Quirkafleeg Next Beta 4, equal-time normalization gives **−34.6 Elo**
(`+193.1 Elo` over Shatranj 1.6 `CX+1.0`'s `23.75 %` / `−227.7 Elo` norm).

### ZX Spectrum Classic · ten-second limit (CX1.2 control)

Replayed from the same 150 paired openings with a strict **10 s (35M T)** hard
cap per move, THINK off, and no opening book.

| Opponent | Won · drawn · lost | Share of points (95 % CI) | Relative Elo (95 % CI) | Mean time (CX1.2 vs rival) |
| --- | ---: | ---: | ---: | ---: |
| Colossus 4.2 | 293 · 5 · 2 | **98.5 %** (97.2–99.5) | +727 (+614 to +920) | 7.89 s vs 9.39 s |
| Quirkafleeg 48K 3.3 (`INFIN` 10 s cap) | 130 · 65 · 105 | **54.2 %** (49.3–58.8) | +29 (−5 to +62) | 7.75 s vs 9.86 s |

Note on the hard 10 s cap: cutting off CX1.2 strictly at 35M T clips its
adaptive 7-slot clock before hard-move extensions finish, leaving CX1.2 with
only **~7.8 s/move** (`7.75 s` vs QF 48K 3.3's `9.86 s`, `−21 %` time). On
these same 150 openings with equal **~10 s `INFIN`** clocks, CX1.2 scores
**65.7 %** vs Quirkafleeg 48K 3.3 (`10.60 s` vs `9.85 s`) and **53.7 %** vs
Quirkafleeg 128K 2.1 (`10.51 s` vs `9.87 s`).

### Large-scale holdout confirmation

To confirm strength with tight confidence intervals outside the 2,200 chart
games, both engines were validated on virgin multi-thousand-game holdout sets
at exact Z80 / Z80N `1-wait` T-states (THINK off, no opening book):

| Engine & holdout suite | Games | Score (95 % CI) | Relative Elo | Notes |
| --- | ---: | ---: | ---: | --- |
| Classic **CX1.2** vs QF 128K 2.1 (`r3[4000:8000]` `AVG10`) | 8,000 | **51.09 %** (50.10–52.12) | +7.6 Elo | `+1.49 pp` `[+0.16, +2.83]` equal-time norm vs CX1.1 (`9.86` vs `10.04 s`) |
| Classic **CX1.2** vs QF 48K 3.3 (`r3[4000:8000]` `AVG10`) | 8,000 | **70.26 %** (69.37–71.17) | +149.4 Elo | `+1.79 pp` `[+0.55, +3.09]` equal-time norm vs CX1.1 (`9.95` vs `10.13 s`) |
| Classic **CX1.2** vs QF 128K 2.1 (`INFIN`, equal ~10 s) | 1,000 | **59.05 %** | — | `+0.63 pp` vs CX1.1 (`150` chart openings equal ~10 s: `53.7 %`) |
| Classic **CX1.2** vs QF 48K 3.3 (`INFIN`, equal ~10 s) | 1,000 | **71.00 %** | — | `+2.16 pp` vs CX1.1 (`150` chart openings equal ~10 s: `65.7 %`) |
| Next **CX+2.0** vs Stockfish 19 2300 @ 25k (Gate-3 `verif[0:500]`) | 1,000 | **84.50 %** (82.60–86.35) | **+294.6 Elo** | 28 MHz `1-wait` `BRAM={10,14}`, `8.65 s/move` (`CX+1.0` baseline: `75.00 %`) |
| Next **CX+2.0** vs Shatranj 1.6 `CX+1.0` H=32 (Gate-3 `S21+22`) | 200 | **72.75 %** (67.50–77.75) | **+170.6 raw / +186.8 norm** | `−7.0 %` mean time vs 1.6 `CX+1.0` |

A win earns one point and a draw half a point. Elo figures are relative to each
match and do not constitute FIDE ratings; Stockfish's 2100/2300 settings belong
to Stockfish's own scale.

**[Open the full report →](https://ignaciomonge.github.io/shatranj/engine/)**
Every one of the 2,200 chart games is a square you can point at, beside the
large-scale holdout confirmations, Syzygy endgame boards, and THINK reference
figures.

### Endgames

Each test started from 100 random positions, all checked with Syzygy
tablebases. Stockfish 19 with Syzygy defended or attacked, and Classic had ten
seconds per move without book or THINK.

| Task | Result |
| --- | ---: |
| Mate with bishop and knight | 99 of 100 |
| Hold the draw against the wrong bishop and a rook's pawn | 97 of 100 |

The bishop-and-knight positions helped tune the engine. As an independent
check, it then played 1,000 new winning positions, half with each colour, and
delivered mate in 966.

## Test conditions

| Match (THINK off, no book) | Shatranj clock / Opponent clock | Avg time per move | Max move time | White / Black pts |
| --- | --- | ---: | ---: | ---: |
| Colossus 4.2 (Classic CX1.2) | LEVEL 9 7-slot clock / 10 s avg (Prediction off) | 11.37 s · 14.96 s | 29.97 s · 200.00 s | 140.0 · 146.5 |
| Quirkafleeg 48K 3.3 (Classic CX1.2) | LEVEL 9 7-slot clock / AVG10 (Ponder off) | 10.54 s · 9.16 s | 29.97 s · 20.71 s | 107.5 · 107.0 |
| Quirkafleeg NNUE 128K 2.1 (Classic CX1.2) | LEVEL 9 7-slot clock / AVG10 (Ponder off) | 10.42 s · 9.24 s | 29.96 s · 20.70 s | 76.5 · 77.5 |
| Stockfish 19, 2100 (Classic CX1.2) | LEVEL 9 7-slot clock / 50,000 nodes | 10.91 s · 50k nodes | 29.97 s · — | 106.0 · 107.5 |
| Stockfish 19, 2300 (Next 2 MB CX+2.0) | LEVEL 9 proportional (484f) / 25,000 nodes | 8.72 s · 25k nodes | 21.68 s · — | 85.5 · 85.5 |
| Quirkafleeg Next Beta 4 (Next 2 MB CX+2.0) | LEVEL 9 proportional (484f) / AVG10 (28 MHz 1-wait) | 8.59 s · 8.44 s | 21.68 s · 20.36 s | 47.0 · 44.0 |
| Colossus 4.2 (Classic 10 s cap) | LEVEL 9 hard 35M T cap / hard 35M T cap | 7.89 s · 9.39 s | 9.93 s · 10.00 s | 148.0 · 147.5 |
| Quirkafleeg 48K 3.3 (Classic 10 s cap) | LEVEL 9 hard 35M T cap / INFIN hard 35M T cap | 7.75 s · 9.86 s | 9.93 s · 10.00 s | 85.5 · 77.0 |

- Shatranj did not play with its default settings (LEVEL 5 with THINK on).
  LEVEL 9 is the level closest to its rivals' ten seconds; THINK and opening
  books were turned off across all 2,200 chart games and all holdout suites so
  scores compare engine strength cleanly under reproducible clocks. (In
  Shatranj 1.6's own-clock THINK-on emulator matches, THINK predicted ~47–50 %
  of opponent replies: 8,594/17,161 vs QF 2.9, 7,334/15,510 vs Colossus 4.2,
  8,415/16,933 vs QF 128K 1.0, 5,145/15,626 vs SF19 2100, and 5,908/12,305 on
  Next vs QF Beta 2.)
- Classic CX1.2 and its rivals ran compiled Z80 code translated to native code
  executing exact Z80 instructions and T-states (3.5 MHz for 48K/CX1.2,
  3.5469 MHz for the 128K rival snapshot; verified 0 divergences against the
  Z80 emulator).
- Next 2 MB CX+2.0 and Quirkafleeg Next Beta 4 ran compiled Z80N code under
  calibrated 28 MHz `1-wait` timings (`BRAM={10,14}`, `559,104 T/frame`,
  `1.08320×` on 40-pos d6, `0-diff` vs emulator, IM2 verified).
- Hardware requirements differ: Classic CX1.2 uses a divMMC (48K/128K), whereas
  Colossus 4.2 and Quirkafleeg 48K 3.3 run on unexpanded 48K RAM; Quirkafleeg
  NNUE 128K 2.1 requires 128K; CX+2.0 and Quirkafleeg Next Beta 4 require a 2 MB
  Spectrum Next.
- Classic chart matches used 150 three-move openings (300 games with swapped
  colours) and Next chart matches used 100 three-move openings (`S21+22`, 200
  games with swapped colours), with zero adjudication. Draws follow stalemate,
  insufficient material, threefold repetition, 50-move claims, and the 125-move
  (250-ply) cap.
- 95 % confidence intervals come from paired-opening bootstrap resampling.
- Native exact-T-state runs do not measure real SD/XFS latency (including
  Classic's ~4.8 net switches per game, ~0.6 s per load in ZEsarUX), ULA
  contention, loading or animations. Spectranext CX1.2 (Option S1, 4 KiB Page-B
  cache) matches Classic CX1.2 bit-exact (`7/7` search slots) at `+5.45%` Z80
  T-states in emulation and has been validated on physical Spectranext firmware
  `2.1` (both Direct HTTPS and PSRAM install); physical hardware validation of
  the Classic CX1.2 and Next CX+2.0 binaries remains pending.

## How it plays

- **Search.** Iterative deepening with alpha-beta and a capture search, so it
  sees exchanges through to the end (up to 9 plies on Classic/Spectranext, 13 on
  the 2 MB Next).
- **Memory of positions.** A two-way transposition table: 512 entries (4 KiB)
  on Classic and Spectranext, and 65,536 phase-pure 48-bit entries (512 KiB) on
  the 2 MB Next. It also remembers the last 16 turns, so it does not throw away
  a won game by repetition.
- **Evaluation.** On **Classic with divMMC (`CX1.2`)**, the engine corrects its
  fast hand-written integer Z80 evaluation with a 32-unit neural network: six
  32 KiB int8+LUT QAT nets (196,608 B total, `0.000 %` wraps) are embedded
  inside the single `SHATRANJ.tap`, chosen by root piece count and queen
  presence (`8–16` with/without queens, `17–24` with/without queens, `25–28`,
  `29–32`), while `<8` pieces are separated into slot 6 (tables only, no SD
  read). The active net runs in divMMC banks 5–8 and caches scores in banks
  9–10; static evaluation blends half the table score, the net output, and
  hanging pieces around the last two moves, falling back to tables alone below
  8 pieces, in special endings, outside the `P_NNC_HI`/`P_NNC_LO` window, or if
  the nets are absent. On slot switches, a 512 B host routine in divMMC bank 13
  (`0x3E00..0x3FFF`) updates the 7-slot phase clock
  (`400/510/750/735/640/490/325` frames at LEVEL 9, `510` fallback), sets
  `P_STREAK=4`/`P_DROP=9`, and patches SPSA-tuned per-slot search constants
  across 20 sites (16 MAIN + 4 Bank-14 via a 24 B TT-scratch stub at `0xEB00`)
  without growing the 14,848 B Z80 engine image (`XBASE` `86 B` free via
  `CN-1`). On **Spectranext (`CX1.2`, Option S1)**, the same six 32 KiB QAT nets
  (relocated to `NNC_BASE=0x10`, mark `"S8"`, `48 × 4 KiB` pages in `SHATRANJ.NET`
  for local installs or temporary `/SNXNET.TMP` in Direct HTTPS) run across 8
  borrowed/dynamic cartridge SRAM pages (Page A `0x1000..0x1FFF` + Page B
  `0x2000..0x2FFF` via firmware `SETPAGEA`/`SETPAGEB`, shadow-first without `DI`)
  plus a 4 KiB Page-B score cache (`1,016` slots on lazily borrowed `P9`), using
  the exact same 7-slot clock and 20-site per-slot SPSA patcher inside THINK Page
  4 (falling back automatically to `CX1.0` tables if `SHATRANJ.NET` is unavailable).
  On the **2 MB Next (`CX+2.0`)**, non-trivial positions evaluate
  via a pure `3×H128` Q-split NNUE (`pr=5`: `8–24 −Q`, `8–24 +Q`, `25–32`,
  `OWN=0`, `P_NN32_MARGIN=80`, `492,101 B` `NQV3` packed into 62/64 pages
  across 31 NEX banks `48..63` & `96..110`) backed by six shared inner loops in
  0-wait BRAM Page 14, an atomic 64 KiB runtime `Cache8K` (`R1`, pages
  `24..31`), and the 24 KiB KPK bitbase.
- **Opening book.** 2 KiB, 294 positions and 518 weighted moves, built into
  the program. Levels 0 to 4 skip it.
- **Endgames.** When one side has a lone king, it switches to dedicated
  knowledge: mate with bishop and knight or with two bishops, the draw of the
  wrong bishop with a rook's pawn, and the key squares of king and pawn
  endings (plus an exact 3-piece KPK bitbase on the 2 MB Next, probed when a
  root position has 7 pieces or fewer).
- **Safety.** Shatranj checks every move the engine proposes against its own
  rules before it reaches the board.

The shared reference Z80 core image is 13,504 bytes; the Classic `shatranj-classic-net`
image is 14,848 bytes (`XBASE` 86 B free) inside the self-contained 327,701-byte
`SHATRANJ.tap` (which also embeds all six 32 KiB QAT nets); the self-contained
Next `SHATRANJ.nex` is 770,560 bytes across 47 banks (native NEX V1.1,
`max_bank = 110 < 112`, 278,016 B below the 1 MiB OTA limit; previously
393,728 bytes / 24 banks with `H=32` + updater and 360,960 bytes / 22 banks in
1.6.1).

## Where it lives

| | Classic with divMMC (`CX1.2`) | Spectranext (`CX1.2`, fallback `CX1.0`) | Next 2 MB (`CX+2.0`) |
| --- | --- | --- | --- |
| Stored in | Single self-contained `SHATRANJ.tap` (DAT at `0x7000`, OVL at `0x12000`, six 32 KiB QAT nets at `0x20000`, stride `0x8004`) | `SHATRANJ.DAT` (engine) + `SHATRANJ.NET` (`196,608 B`, 6 nets; staged to temporary `/SNXNET.TMP` in Direct HTTPS) | `SHATRANJ.nex` (`770,560 B`, 47 banks) |
| During a CPU game | divMMC bank 14 and RAM `0x9000`–`0xB5FF`, saved in banks 12 and 13 (bank 13 `0x3E00..0x3FFF` holds the 512 B 7-slot selector, phase-clock & 20-site patcher; `0x3D00`–`0x3DFF` stays code-free); one net in banks 5 to 8 and its scores in 9 and 10 | 5 engine/THINK SRAM pages (`P0..P4`) + 3 dynamic `RESERVEPAGE` slots (`20/20`) + lazily borrowed `P5..P10` (`8` pages = 32 KiB net + `P9` = 4 KiB Page-B cache, auto-restored on overlay open / `LEAVE`), RAM `0x9000`–`0xAFFF` backed up in `P2..P3`, main-RAM `IM2` at `0x6E6E` | its own 8K MMU pages at 28 MHz (Page 14 BRAM 0-wait w/ 6 shared NNUE loops + KPK banks `46..47` + 31-bank `3×H128` NNUE banks `48..63` & `96..110` + 64 KiB `Cache8K` pages `24..31` + 512 KiB phase-pure TT banks `64..95`) |

The engine borrows that memory when a CPU game starts and gives it back when
you leave. On a 48K Classic, divMMC banks 12 to 14 stop caching overlays until
the next restart, so some screens load from the SD card instead.

## Credits and copyright

- **[Colossus 4 Chess](https://en.wikipedia.org/wiki/Colossus_Chess)**
  © 1986 Martin Bryant. Published by CDS Software Ltd.
- **[Quirkafleeg 48K 3.3, NNUE 128K 2.1 & Next Beta 4](https://frontpoint-sport.com/quirkafleeg/zx.html)**
  © 2026 Anders Strange. You may download, play and share the unmodified
  program for free. Resale is prohibited.
- **[Stockfish 19](https://stockfishchess.org/)**
  © The Stockfish developers. Free software under the GNU GPL v3.
- **[Syzygy tablebases](https://github.com/syzygy1/tb)**
  by Ronald de Man. Used to check the endgame positions.

Shatranj has no connection with these authors or publishers, and none of them
has endorsed these results. None of these programs is included with Shatranj.
CX1.2, CX+2.0, and the opening book are Shatranj's own work, free software under
the GNU GPL v3 or later.

[Player guide](../README.md) · [1.6 release notes](releases/1.6.md) ·
[Full changelog](../CHANGELOG.md)
