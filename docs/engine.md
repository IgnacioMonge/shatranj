# CX1.0, the chess engine inside Shatranj

CX1.0 is a chess engine written in Z80 assembly for Shatranj. It runs on the
Spectrum itself, with no network and no PC. Choose **GAME → CPU** in Setup on
a Classic with divMMC, a Spectranext or a Spectrum Next.

<p align="center">
  <img src="screenshots/shatranj-1.6-cpu-2d.png" alt="A game against CX1.0 on a Spectranext, with the ANALYSIS line showing the moves the engine is exploring" width="640">
</p>

- Ten levels, from beginner mistakes to about ten seconds per move.
- **THINK** prepares its reply while you think.
- A 2 KiB opening book, dedicated endgame knowledge, and on the 2 MB Next (`CX+1.0`) a 512 KiB table, 24 KiB 3-piece KPK bitbase and an 8-bit H=32 NNUE (`OB=4, KB=2, SCReLU`).
- 3,000 match games against Colossus 4.2, Quirkafleeg 2.9 / NNUE 128K / Next Beta 2, Stockfish 19, Demolito and Koivisto 9.0:
  [results](#results).

[Play it](#play-it) · [Levels](#levels) · [THINK](#think) ·
[Results](#results) · [Test conditions](#test-conditions) ·
[How it plays](#how-it-plays) · [Where it lives](#where-it-lives) ·
[Credits](#credits-and-copyright)

## Play it

1. On Classic and Spectranext, keep `SHATRANJ.tap`, `SHATRANJ.OVL` and
   `SHATRANJ.DAT` from the same build together. The Next needs only
   `SHATRANJ.nex` (2 MB RAM required; 1 MB Next machines should stay on 1.5).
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

The status line reads `SHATRANJ (CX1.0 LEVEL 5) VS ANA` (`CX+1.0`
on the Next). While the computer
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
| 5 | About 1.9 seconds per move (the default) |
| 6 | About 2.9 seconds |
| 7 | About 4.3 seconds |
| 8 | About 6.5 seconds |
| 9 | About 9.7 seconds |

On levels 5 to 9 the time is a target, not a limit. The computer stops early
when its choice stays the same and may spend up to twice the target on a hard
move. Levels 5 to 9 also use the opening book. On a 2 MB Spectrum Next
(`CX+1.0`), it runs at 28 MHz and searches up to 13 half-moves deep instead of 9.
**SAVE** in Setup keeps GAME: CPU, your colour, LEVEL and THINK.

## THINK

THINK is classic chess pondering: it lets the computer use your thinking time.
It is on by default: switch it off or on in Setup, beside GAME: CPU.

While you think, CX1.0 guesses your move and prepares its answer. A small
yellow ring spins at the right of ANALYSIS while it works. If you play the
move it expected, it keeps that work, so it replies sooner or plays stronger
(up to 1.75 times the target on levels 5 to 9). If you play something else,
it starts afresh. The keyboard stays as responsive as without THINK.

## Results

In December 2026, CX1.0 played 300-game Classic matches at 3.5 MHz (own clocks
and ten-second limit), and **CX+1.0** played 200 calibrated 28 MHz `1-wait`
games against **Quirkafleeg Next Beta 2** plus a 1,000-game external UCI
gauntlet on the 2 MB Next.

<p align="center">
  <img src="assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj (CX1.0 / CX+1.0) over 300 games per Classic match (200 on Next 2 MB). Classic own clocks: 91.7% vs Colossus 4.2, 77.2% vs Quirkafleeg 2.9, 71.2% vs Quirkafleeg NNUE 128K, 55.0% vs Stockfish 19 at 2100. Next 2 MB 28 MHz 1-wait: 79.3% vs Quirkafleeg Next Beta 2. Classic ten-second limit: 96.7% vs Colossus 4.2 and 77.7% vs Quirkafleeg 2.9" width="880">
  <img src="assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj (CX1.0 / CX+1.0) over 300 games per Classic match (200 on Next 2 MB). Classic own clocks: 91.7% vs Colossus 4.2, 77.2% vs Quirkafleeg 2.9, 71.2% vs Quirkafleeg NNUE 128K, 55.0% vs Stockfish 19 at 2100. Next 2 MB 28 MHz 1-wait: 79.3% vs Quirkafleeg Next Beta 2. Classic ten-second limit: 96.7% vs Colossus 4.2 and 77.7% vs Quirkafleeg 2.9" width="880">
</p>

**Classic (3.5 MHz), own clocks.** Each match used 150 openings played with
both colours (LEVEL 9, book and THINK on; Stockfish had 50,000 nodes/move).

| Opponent | Points of 300 | Won · drawn · lost | Share of points (95 % interval) |
| --- | ---: | ---: | ---: |
| [Colossus 4.2](https://en.wikipedia.org/wiki/Colossus_Chess) | 275.0 | 264 · 22 · 14 | 91.7 % (88.5–94.5) |
| [Quirkafleeg 2.9](https://frontpoint-sport.com/quirkafleeg/zx.html) | 231.5 | 211 · 41 · 48 | 77.2 % (72.8–81.5) |
| [Quirkafleeg NNUE 128K](https://frontpoint-sport.com/quirkafleeg/zx.html) | 213.5 | 187 · 53 · 60 | 71.2 % (66.8–75.5) |
| [Stockfish 19](https://stockfishchess.org/), 2100 setting | 165.0 | 129 · 72 · 99 | 55.0 % (50.2–59.7) |

**Spectrum Next 2 MB (28 MHz `1-wait`), CX+1.0.** On Next 2 MB hardware
timings (`1.1269×` vs `1.2658×` wait factor), CX+1.0 (`H=32 OB=4 KB=2 SCReLU`
+ Finny 8-bank NNUE and 512 KiB TT) scored **79.3 %** over 200 games against
**Quirkafleeg Next Beta 2** (`145 · 27 · 28`, 95 % CI 74.5–83.8, `+233 Elo`).
In 1,000 external UCI gauntlet games (500 independent three-move openings, no
THINK), it scored **66.7 %** (`588 · 158 · 254`, `+121 Elo`: **67.7 %** vs
[Demolito](https://github.com/nescitus/Demolito) `depth 7` and **65.7 %** vs
[Koivisto 9.0](https://github.com/Luecx/Koivisto) at `1,800 nodes`).

**The same ten-second limit for both (Classic control).** Replayed from the
same openings with at most ten seconds per move, books on, and THINK off.

| Opponent | Points of 300 | Won · drawn · lost | Share of points (95 % interval) |
| --- | ---: | ---: | ---: |
| Colossus 4.2 | 290.0 | 286 · 8 · 6 | 96.7 % (94.8–98.3) |
| Quirkafleeg 2.9 | 233.0 | 214 · 38 · 48 | 77.7 % (73.3–81.8) |

A win earns one point and a draw half a point. Against Stockfish the 95 %
interval (`50.2–59.7 %`, `+1` to `+68 Elo`) clears 50 % slightly. The
2100 setting belongs to Stockfish's own scale: these results give CX1.0 no FIDE
rating.

THINK guessed the reply in 8,594 of 17,161 turns against Quirkafleeg 2.9,
7,334 of 15,510 against Colossus 4.2, 8,415 of 16,933 against QF NNUE 128K,
5,145 of 15,626 against Stockfish 19, and 5,908 of 12,305 on the 2 MB Next
against QF Beta 2.

**[Open the full report →](https://ignaciomonge.github.io/shatranj/engine/)**
Every game is a square you can point at, beside the Next 2 MB gauntlet, endgame boards and THINK figures.

### Endgames

Each test started from 100 random positions, all checked with Syzygy
tablebases. Stockfish 19 with Syzygy defended or attacked, and CX1.0 had ten
seconds per move without book or THINK.

| Task | Result |
| --- | ---: |
| Mate with bishop and knight | 99 of 100 |
| Hold the draw against the wrong bishop and a rook's pawn | 97 of 100 |

The bishop-and-knight positions helped tune the engine. As an independent
check, it then played 1,000 new winning positions, half with each colour, and
delivered mate in 966.

## Test conditions

| Program | On its own clock | With the ten-second limit |
| --- | --- | --- |
| CX1.0 | LEVEL 9 (9.7 s target), book, THINK on | LEVEL 9, book, THINK off. BREAK just before 10 s |
| Colossus 4.2 | As it loads: 10 s average, book, prediction on | 1 min 10 s average, book, prediction off. DELETE at 10 s |
| Quirkafleeg 2.9 | Official snapshot as it starts: AVG10, book, pondering on | INFIN, book, pondering off. SPACE at 10 s |
| Quirkafleeg NNUE 128K | AVG10, book, pondering on | Not played |
| Quirkafleeg Next Beta 2 | AVG10, against CX+1.0 at LEVEL 9 with book and THINK | Not played |
| Stockfish 19 | `UCI_LimitStrength`, `UCI_Elo 2100`, one thread, 16 MiB, 50,000 nodes per move, counted as 10 s | Not played |

| Average time per move | CX1.0 | Opponent |
| --- | ---: | ---: |
| Colossus 4.2, Classic own clocks | 9.2 s | 14.2 s |
| Quirkafleeg 2.9, Classic own clocks | 9.2 s | 10.8 s |
| Quirkafleeg NNUE 128K, Classic own clocks | 9.4 s | 11.4 s |
| Stockfish 19, Classic own clocks | 9.2 s | 50,000 nodes |
| Quirkafleeg Next Beta 2, Next 2 MB `1-wait` | 9.4 s | 11.0 s |
| Colossus 4.2, ten-second limit | 7.7 s | 10.2 s |
| Quirkafleeg 2.9, ten-second limit | 7.8 s | 10.2 s |

- CX1.0 did not play with its default settings, which are LEVEL 5 with THINK
  on. LEVEL 9 is the level closest to its rivals' ten seconds.
- On its own clock, Colossus spent more time on its own moves than CX1.0, but
  CX1.0 had more time to think on the opponent's: about 12.7 s per turn against
  5.2 s. Colossus takes longer to move, and it loses time to typing and
  redrawing the board. The ten-second match removes that difference.
- With the ten-second limit, no CX1.0 move went over 10 s. Its rivals received
  the order to play at 10 s (35 million Z80 cycles) and took up to 1.2 s more
  to obey. CX1.0 still spent about 2.4 to 2.5 s less per move on average.
- CX1.0 needs a divMMC on a Classic. Colossus and Quirkafleeg 2.9 run on a plain
  48K Spectrum; Quirkafleeg NNUE 128K runs on a 128K Spectrum; CX+1.0 Next and
  Quirkafleeg Next Beta 2 require a 2 MB Spectrum Next.
- Classic Spectrum programs ran their Z80 code in a 3.5 MHz, 50 Hz emulator.
  Next matches used real 28 MHz `1-wait` wait-state factors (`1.1269×` vs
  `1.2658×` for Beta 2).
- Classic matches used the 150 openings of `tools/chess_challenge21.txt`–`23.txt`
  and the Next match the 100 of the first two files (3 moves/side, swapped
  colours, 0 adjudication). The UCI gauntlet used 500
  three-move openings with swapped colours (250 pairs per opponent). Every
  planned game was played.
- No engine adjudicated a position. Games still running after 125 moves
  counted as draws, as did stalemate, insufficient material and positions
  where repetition or the fifty-move rule allowed a claim.
- A script checked every game: legal moves, colours, result, final position
  and the time each side was offered.
- The 95 % intervals come from resampling the opening pairs 20,000 times.
- The emulator is deterministic: the same engine, openings and settings play
  the same games again.
- All benchmark matches and endgame checks reflect the Shatranj 1.6 engines
  measured in December 2026.
- Emulation does not measure card latency, ULA contention, loading or
  animations.

## How it plays

- **Search.** Iterative deepening with alpha-beta and a capture search, so it
  sees exchanges through to the end (up to 9 plies on Classic/Spectranext, 13 on
  the 2 MB Next).
- **Memory of positions.** A two-way transposition table: 512 entries (4 KiB)
  on Classic and Spectranext, 65,536 entries (512 KiB) on the 2 MB Next. It
  also remembers the last 16 turns, so it does not throw away a won game by
  repetition.
- **Evaluation.** Fast hand-written integer Z80 evaluation on Classic and
  Spectranext; on the 2 MB Next (`CX+1.0`), non-trivial positions evaluate via
  an H=32 8-bit `SCReLU` NNUE (`OB=4, KB=2`, 8-slot Finny accumulator cache)
  across 8 NEX banks (131,072 bytes) alongside the 24 KiB KPK bitbase.
- **Opening book.** 2 KiB, 294 positions and 518 weighted moves, built into
  the program. Levels 0 to 4 skip it.
- **Endgames.** When one side has a lone king, it switches to dedicated
  knowledge: mate with bishop and knight or with two bishops, the draw of the
  wrong bishop with a rook's pawn, and the key squares of king and pawn
  endings (plus an exact 3-piece KPK bitbase on the 2 MB Next, probed when a
  root position has 7 pieces or fewer).
- **Safety.** Shatranj checks every move the engine proposes against its own
  rules before it reaches the board.

The shared Z80 core image is 13,504 bytes; the self-contained Next
`SHATRANJ.nex` is 360,960 bytes across 22 banks.

## Where it lives

| | Classic with divMMC | Spectranext | Next (2 MB) |
| --- | --- | --- | --- |
| Stored in | `SHATRANJ.DAT` | `SHATRANJ.DAT` | `SHATRANJ.nex` |
| During a CPU game | divMMC bank 14 and RAM `0x9000`–`0xB5FF`, saved in banks 12 and 13 | five 4 KB overlay pages of the cartridge and RAM `0x9000`–`0xAFFF` | its own 8K MMU pages at 28 MHz (plus KPK + 8-bank NNUE + 512 KiB TT) |

The engine borrows that memory when a CPU game starts and gives it back when
you leave. On a 48K Classic, divMMC banks 12 to 14 stop caching overlays until
the next restart, so some screens load from the SD card instead.

## Credits and copyright

- **[Colossus 4 Chess](https://en.wikipedia.org/wiki/Colossus_Chess)**
  © 1986 Martin Bryant. Published by CDS Software Ltd.
- **[Quirkafleeg 2.9, NNUE 128K 1.0 & Next Beta 2](https://frontpoint-sport.com/quirkafleeg/zx.html)**
  © 2026 Anders Strange. You may download, play and share the unmodified
  program for free. Resale is prohibited.
- **[Stockfish 19](https://stockfishchess.org/)**
  © The Stockfish developers. Free software under the GNU GPL v3.
- **[Demolito](https://github.com/nescitus/Demolito)**
  © Lucas Braesch. Free software under the GNU GPL v3.
- **[Koivisto 9.0](https://github.com/Luecx/Koivisto)**
  © Kim Kahre and Finn Eggers. Free software under the GNU GPL v3.
- **[Syzygy tablebases](https://github.com/syzygy1/tb)**
  by Ronald de Man. Used to check the endgame positions.

Shatranj has no connection with these authors or publishers, and none of them
has endorsed these results. None of these programs is included with Shatranj.
CX1.0 and its opening book are Shatranj's own work, free software under the
GNU GPL v3 or later.

[Player guide](../README.md) · [1.6 release notes](releases/1.6.md) ·
[Full changelog](../CHANGELOG.md)
