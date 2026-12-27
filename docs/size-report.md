# Size report

## Current baselines

| Target | Size limits | Overlay ABI |
|---|---|---|
| Classic | [Size report](size_report.baseline.json) | [Manifest](abi_manifest.baseline.json) |
| Next | [Size report](size_report.next.baseline.json) | [Manifest](abi_manifest.next.baseline.json) |
| SpectraNext | [Size report](size_report.spectranext.baseline.json) | [Manifest](abi_manifest.spectranext.baseline.json) |

Use the tracked limits above for comparisons. Dated measurements below
describe individual revisions. See also [the ABI checks](abi-guard.md).

## Commands

`make size-report` brings the Classic artifacts up to date and writes
`build/size_report.json`.

`make overlay-size OVERLAY=SETUP` (or `GUI_LOG`, `TIME_CONFIG`, …) rebuilds
one Classic overlay against the existing `build/SHATRANJ.map`, checks its
2048-byte cap, and compares it with `docs/size_report.baseline.json`. It does
not relink TAP or pack the atlas. It refreshes `spectrum_config.json` and
fails if the map is missing or older than that stamp; run `make tap` once
in the worktree to create a matching map. Pass
`SIZE_CHECK_FLAGS=--fail-on-growth` when the overlay is expected not to grow.

`make nex-size-report` reports the self-contained Next release in
`build/nex/size_report.json` and compares it with
`docs/size_report.next.baseline.json`. It measures the final NEX and the
extension binary separately so that a larger extension is visible even if
the NEX still uses the same number of banks. Like `size-check`, it fails on the
3072-byte Next SP floor and on a missing baseline but by default only reports
growth.

`make spectranext-size-check SPXN_DIR=/path/to/SpectraNext/driver` builds
SpectraNext once, runs the linked BOARD/PGN/Study checks, and compares against
`docs/size_report.spectranext.baseline.json`. It always fails on growth or a
missing baseline, and retains the 512-byte SP floor. `SIZE_CHECK_FLAGS=` does
not disable this gate. The existing atlas builder enforces at most 18 logical
SRAM pages; the gate does not introduce a second packing limit.

The gate requires the driver revision in `packaging/spectranext/driver.rev`
and rejects modified or untracked files inside its `driver/` directory.
`spectranext-size-report` and `tap-spectranext` remain available for experiments
with other driver revisions. Use the pinned z88dk revision `762578732c` and
the normal `MAX_ALLOCS_PER_NODE=50000` for baseline measurements. Change the
driver pin only with an intentional, reviewed baseline update.

## SpectraNext baseline history

On 2026-11-05 the pin moved to `0fb72cd0dfca15a2830bcb9b175f622c65a3747b`, whose
`SPXN_OMIT_ACCEPT`/`SPXN_OMIT_STATUS` options the resident now uses, with a
new baseline. On 2026-11-08 it moved to
`cb8506a7f84ead5d888353c607c9bbc6107db9b0` (API 0.13.0, firmware reference
1.4-5217bab9), again with a new baseline.

`make spectranext-size-baseline spectranext-size-check SPXN_DIR=...` writes
and checks an intentional new baseline in one build. It is not a workaround
for a failing growth check. The initial baseline is measured from source
`66150ddd79244ec2b909ad75013b63ff0fb5de6b` plus the gate/tooling changes,
with driver `766095a71b72f19ec0efd5635c3d150d6b6bdb83`; no runtime source
changes accompany it. It is independent of the Classic and Next baselines.
Revalidated after integration on `f970979b` with identical sizes; the baseline
also records the integrated report's zero extra SRAM pages.

Measured on 2026-11-08: resident 36024 B, BSS 237 B, SP gap 679 B (floor
512 B), DIRECT 4073/4096 B, and 15/18 logical pages. TAP/OVL/DAT are
43733/55554/7513 B. The linked BOARD, PGN, Study menu and Study return vectors
pass. This is a software size baseline; it adds no hardware acceptance.

On 2026-11-28 the pin moves to SpectraNext v1.0.0 (`4ac45655`, driver API
0.15.0). Its atomic XFS replacement verifies both temporary and final files.
Against the preceding tracked baseline, CONFIG grows 2985 to 3280 B and
RECOVERY grows 2939 to 3380 B. The OVL grows 63994 to 64502 B. The new linked
baseline uses 17 of 18 logical pages, 35582 B resident, 199 B BSS and a 1161 B
SP gap against the 512 B floor. DIRECT fits in 4091 of 4096 B.

Enabling the second ULA 3D piece set adds 65 B of resident code for set
selection, view changes and redraws. CONFIG uses 13 B more to handle old
saved selections. A linked build with the same driver measures 35647 B
resident and a 1096 B stack gap. MENU_CONFIG and SETUP shrink by 22 B and
27 B respectively. The packed OVL drops from 64502 to 64466 B and still
occupies 17 of the 18 pages. The SpectraNext size baseline records this build.

On 2026-11-29 two size steps regenerate the baseline. Per-overlay XFS
aggregates (`5fbea2a`) cut seven file overlays by 2032 B and the atlas to 16
of 18 pages. Splitting DIRECT into DIRECT and LINK then leaves DIRECT at
516 B and LINK at 3592 B of 4096; the largest overlay is SAVELOAD at 3689 B.
That build measures 35417 B resident, 199 B BSS, a 1326 B SP gap and an
OVL of 62444 B in 16 of 18 pages. `docs/z80-optimization-ledger.md` has the
per-overlay figures. Moving `session_presence_handle_event` to ASM (C2 lot 1)
then saves 253 B of resident on every target: SpectraNext measures 35164 B
resident and a 1579 B SP gap, with the OVL unchanged. MQTT_CONNECT in ASM
(C3) cuts that overlay from 1610 to 1481 B and the OVL to 62315 B, still in
16 of 18 pages. The control handler in ASM (C2 lot 2) saves 442 B more of
resident: 34722 B, a 2021 B SP gap and a 42391 B TAP.
Merging main 5e0547f (`cursor_hide()` on disconnect, Next 3D board kept
after RESTORE) adds 9 B: 34731 B resident, a 2012 B SP gap and a 42400 B TAP.
On 2026-12-05 the Z80 lot leaves 34295 B resident and a 2445 B SP gap. The AY
cues, Setup's AUDIO and THEME's MUTE/AUDIO switch then add 375 B: 34670 B
resident, a 2069 B SP gap, a 42343 B TAP and an OVL of 64515 B in 17 of 18
pages. On 2026-12-06 Setup's NOTAT · COLOR and VIEW · SOUND lines shrink the
OVL to 64414 B; resident and TAP are unchanged.

## CI and growth checks

The development repository runs this gate in its Windows `spectranext` job, with the official
`z88dk-win32-20260630-762578732c-24860.zip` and w64devkit 2.8.0 pinned by
SHA-256, Python 3.11.9 and Pillow 12.3.0. The compiler identity check remains
enabled. The Spectrum/host job shares that toolchain installation and runs
the complete `full-check`, with its compiler identity check enabled too.
The former Docker image contained zcc `4d530b6e`; its 2025 assembler rejected
current ASM vectors in hosted run `41989160221` before the firmware gates.
The [CI workflow](../.github/workflows/ci.yml) runs the cartridge job only in
the development repository. It requires `SPECTRANEXT_READ_TOKEN` for read
access to the driver. Public checkouts can run the gate locally with `SPXN_DIR`.
The first hosted SpectraNext job passed on `bfe51d6d`
and reproduced the sizes measured locally at that revision.

The Classic `classic_cache` profile splits the slots beyond the atlas into
REVIEW and unassigned slots. The piece sets and Setup data occupy separate
bank tails above the slots after a successful 128K DAT preload.
Spectranext's `spectranext_pages` profile reports the
shared 18-page ceiling, the game's `extra_pages` and the headroom not yet
reserved from the cartridge; the atlas build fails when overlay pages plus
extra pages exceed 18. Neither report proves an extra runtime allocation.
Next's `next_pages` profile (`[SIZE] NEXT_PAGES`) lists eight 8K pages
available to the program after boot (24..31, which hold the compressed bundle
until then). CX+1.0 no longer uses them: its 512 KiB transposition table takes
pages 128..191, outside this report, as are its engine pages 88..111. Boot expands the 3D kernel into page 37 and
the first 3D asset bank into pages 70..71.

`make size-baseline` writes `docs/size_report.baseline.json` after a known-good
build. Commit that baseline before shrink work. `make nex-size-baseline` writes
only the Next baseline, `docs/size_report.next.baseline.json`; the Classic
baseline stays with `make size-baseline`.

The tracked baseline is a set of independently maintained guardrails, not
necessarily one coherent build snapshot. Do not sum its per-overlay ceilings
or regenerate the whole file unless deliberately establishing a new baseline.

`make size-check` compares the current report with the baseline. On Classic
it checks TAP, OVL and DAT sizes independently. By default it reports deltas
without failing on growth. Pass `SIZE_CHECK_FLAGS=--fail-on-growth`
when a branch is expected to be size-neutral or smaller.

`make firmware-check`, `make full-check` and `make release-check` all run at
`MAX_ALLOCS_PER_NODE=50000` with `--fail-on-growth` for both `size-check` and
`nex-size-report`, so Classic or Next growth fails them.
The tracked baselines record reviewed size limits; growth beyond them must be
reviewed and re-baselined explicitly.

## Measurements by revision

**1.6.1 (`main`, `VERSION=1.6.1`, MQTT `0xB0` `UNSUBACK`, SpectraNext `SAVE` empty-history fix, clean-`START` `LOAD`/`Resume` stats clear, Classic 128K/+2 `ovl_bank_copy` `ei` — 2026-12-27).**
Measured on Classic, Next, and SpectraNext (pinned driver `b3acb5ae`) at
`MAX_ALLOCS_PER_NODE=50000`: accepting `0xB0` in ASM/C `mqtt_take_stream_packet`
(`+4 B` resident on Next/SpectraNext; `+4 B` plus `+1 B` `ei` before `halt` in
`ovl_bank_copy` = `+5 B` resident on Classic), clearing 33 B
`_spectrum_game_stats` on `pend == 0x80` (`CONTROL` `+17 B` across all three
targets via `rcv_resume.asm`, `JOURNAL` `+11 B` on Classic and `SAVELOAD` `+11 B`
on Next via `stj_load_snap`), removing the stale `0x3f` journal-error skip and
splitting `stj_xfs_io_bad` (`CF=1`) vs `stj_xfs_io_bad_close` (`CF=0`) in
SpectraNext `stj_xfs_save_fd` (`SAVELOAD` `-7 B` on SpectraNext), and bumping
`VERSION` to `1.6.1`. All three tracked `docs/size_report*.baseline.json` files
are refreshed to these measurements; ABI manifests match `1.6` with zero diffs.

| Target | Resident | BSS | SP gap | Overlays / image | Notes |
|---|---:|---:|---:|---|---|
| Classic | 29,891 B | 702 B | 6,243 B | OVL 45,724 B, TAP 25,044 B, DAT 33,382 B | `RAM_END` `0xFFE5`; stack guard `6,247 B`; `_session_begin_event` `0x8FD3` (45 B below `0x9000`); `_netchess_proto_takeback_ply` `0xB6C3` (195 B above `0xB600`); `CONTROL` 1,501 B (3 B under 48K 1,504 B cache cap), `JOURNAL` 1,895 B (153 B free), `MQTT_CONNECT` 2,003 B (45 B free), `SAVELOAD` 1,883 B (165 B free), `RECOVERY` 1,774 B (274 B free) |
| Next | 26,444 B | 631 B | 9,621 B | NEX 360,960 B, ext 4,343 B (1,033 B free) | `RAM_END` `0xD9C3`; stack guard `9,277 B`; 22 banks, 2 MB RAM required; `CONTROL` 1,701 B, `MQTT_CONNECT` 2,966 B, `RECOVERY` 1,982 B, `SAVELOAD` 3,841 B (255 B free) |
| SpectraNext | 28,730 B | 194 B | 8,130 B | OVL 43,981 B, TAP 36,633 B, DAT 52,736 B | `RAM_END` `0xE03E`; stack guard `7,618 B`; 17/18 pages; `__spxn_boot_tail` `0x6DFC` (4 B below `0x6E00`); `_session_begin_event` `0x8F69` (151 B below `0x9000`); `_spxn_private_rom_close` `0xB0B8` (184 B above `0xB000`); `CONTROL` 1,774 B, `GUI_LOG` 2,105 B, `MQTT_CONNECT` 2,683 B, `RECOVERY` 3,677 B (419 B free), `SAVELOAD` 3,872 B (224 B free), `LINK` 3,930 B (166 B free); `SHATRANJ.PKG` `88,939 B` (22/23 SRAM pages) |

**1.6 (`main`, second & third pre-release audit fixes `F1`–`F5`, `G1`–`G2`, `T1`, `R1`–`R7`, Classic THINK NMI `trace_nmi`, `"Illegal move"`, Classic `ovl_close` `IX` preservation — 2026-12-26).**
Measured on Classic, Next, and SpectraNext (pinned driver `b3acb5ae`) at
`MAX_ALLOCS_PER_NODE=50000` after closing `F1`–`F5`, `G1`–`G2`, `T1`, and
`R1`–`R7`: unified `SAVELOAD` entry-4 (`HL = 2`) pre-settle in `saveload.c`
before Classic/Next `LOAD` (deleting duplicate `stj_adopt_new` from
`stj_codec.asm`, freeing `126 B` in Classic `JOURNAL` and `118 B` in Next
`SAVELOAD`, and fixing disabled CPU `SAVE` to read `SHATJRNL.CPU`), XFS
short-read accumulation across `LOAD` copy (`R2`), checkpoint scan/readback
(`R3`), and move-list replay (`R7`), pass-2 full-prefix CRC re-verification
during Resume note trim (`R5`), `SessionState` 40-byte bit-1 takeback latch
across rejected moves (`R4`), exact `CALL computer_unmap` guard in
`check_cpu_lent_ram.py` (`R6`), MQTT-only key-poll deferral (`F4`), Classic
THINK `trace_nmi` bit-6 guard, `Bad move` → `Illegal move`, and `push ix`/`pop ix`
in Classic `ovl_close` (`+4 B` Classic resident for `esxDOS 0.9.0` `F_CLOSE`
safety). All three tracked `docs/size_report*.baseline.json` files are refreshed
to these measurements.

| Target | Resident | BSS | SP gap | Overlays / image | Notes |
|---|---:|---:|---:|---|---|
| Classic | 29,886 B | 702 B | 6,248 B | OVL 45,696 B, TAP 25,034 B, DAT 33,382 B | `RAM_END` `0xFFE5`; stack guard `6,252 B`; `_session_begin_event` `0x8FD2` (46 B below `0x9000`); `_netchess_proto_takeback_ply` `0xB6BE` (190 B above `0xB600`); `CONTROL` 1,484 B (20 B under 48K 1,504 B cache cap), `JOURNAL` 1,884 B (164 B free), `MQTT_CONNECT` 2,003 B (45 B free), `SAVELOAD` 1,883 B (165 B free), `RECOVERY` 1,774 B (274 B free) |
| Next | 26,440 B | 631 B | 9,625 B | NEX 360,960 B, ext 4,343 B (1,033 B free) | `RAM_END` `0xD9BF`; stack guard `9,281 B`; 22 banks, 2 MB RAM required; `CONTROL` 1,684 B, `MQTT_CONNECT` 2,966 B, `RECOVERY` 1,982 B, `SAVELOAD` 3,830 B (266 B free) |
| SpectraNext | 28,726 B | 194 B | 8,134 B | OVL 43,988 B, TAP 36,629 B, DAT 52,736 B | `RAM_END` `0xE03A`; stack guard `7,622 B`; 17/18 pages; `__spxn_boot_tail` `0x6DFC` (4 B below `0x6E00`); `_session_begin_event` `0x8F69` (151 B below `0x9000`); `_spxn_private_rom_close` `0xB0B4` (180 B above `0xB000`); `CONTROL` 1,757 B, `GUI_LOG` 2,105 B, `MQTT_CONNECT` 2,683 B, `RECOVERY` 3,677 B (419 B free), `SAVELOAD` 3,879 B (217 B free), `LINK` 3,930 B (166 B free); `SHATRANJ.PKG` `88,931 B` (22/23 SRAM pages) |

**Pre-1.6 (`main`, post-audit `3bb0b263` + directed `shrink-z80` pass).**
Measured on Classic, Next, and SpectraNext after the 18-finding pre-release
audit (`3bb0b263`) and the directed shrink pass (`1b1b3bd6` + SpectraNext
`session_setup_run` in `APP_COLD_ASM`). All three tracked
`docs/size_report*.baseline.json` files are refreshed to these measurements;
all three targets beat the preceding `4e9c67dc` resident baselines.

| Target | Resident | BSS | SP gap | Overlays / image | Notes |
|---|---:|---:|---:|---|---|
| Classic | 29,821 B | 702 B | 6,313 B | OVL 45,516 B, TAP 24,985 B, DAT 33,382 B | `RAM_END` `0xFFE5`; stack guard `6,317 B`; `_session_begin_event` `0x8FA2` (94 B below `0x9000`); `_netchess_proto_takeback_ply` `0xB681` (129 B above `0xB600`); `MQTT_CONNECT` 1,997 B (51 B free), `JOURNAL` 1,987 B (61 B free) |
| Next | 26,379 B | 631 B | 9,686 B | NEX 360,960 B, ext 4,343 B (1,033 B free) | `RAM_END` `0xD982`; 22 banks, 2 MB RAM required; `MQTT_CONNECT` 2,964 B, `SAVELOAD` 3,879 B (217 B free) |
| SpectraNext | 28,707 B | 194 B | 8,153 B | OVL 43,617 B, TAP 36,610 B, DAT 52,736 B | `RAM_END` `0xE027`; stack guard `7,641 B`; 17/18 pages; `__spxn_boot_tail` `0x6DFC` (4 B below `0x6E00`); `_session_begin_event` `0x8F63` (157 B below `0x9000`); `_spxn_private_rom_close` `0xB0A1` (161 B above `0xB000`); `MQTT_CONNECT` 2,681 B, `SAVELOAD` 3,815 B (281 B free) |

**Pre-1.6 (`main`, refreshed baselines post-`N-1`/`N-2`).** Measured on Classic,
Next, and SpectraNext after the expanded Setup change (`057b01be`), pre-1.6
audit fixes, moving network-only `CONTROL` into `COMPUTER_IDLE` on SpectraNext,
`N-1` (key polling waits for queued MQTT payloads), and `N-2` (SpectraNext
initial DAT read and boot preload retry after SPACE aborts). All three tracked
`docs/size_report*.baseline.json` files are refreshed to these measurements.

| Target | Resident | BSS | SP gap | Overlays / image | Notes |
|---|---:|---:|---:|---|---|
| Classic | 29,835 B | 702 B | 6,299 B | OVL 45,350 B, TAP 24,955 B, DAT 33,382 B | `RAM_END` `0xFFE5`; stack guard `6,303 B`; `_session_begin_event` `0x8FE3` (29 B below `0x9000`); `_netchess_proto_takeback_ply` `0xB68B` (139 B above `0xB600`) |
| Next | 26,467 B | 631 B | 9,598 B | NEX 360,960 B, ext 4,343 B (1,033 B free) | `RAM_END` `0xD9DA`; 22 banks, 2 MB RAM required |
| SpectraNext | 28,714 B | 194 B | 8,146 B | OVL 43,430 B, TAP 36,617 B, DAT 52,736 B | `RAM_END` `0xE02E`; stack guard `7,634 B`; 17/18 pages; `__spxn_boot_tail` `0x6DFC` (4 B below `0x6E00`); `_session_begin_event` `0x8FB9` (71 B below `0x9000`); `_spxn_private_rom_close` `0xB088` (136 B above `0xB000`); page 14 `2,594 B` free tail for `CX5 relac`; `SHATRANJ.PKG` `88,485 B` |

**Audit and size pass on `9b280cca`.** Measured on the three linked builds.
The ledger (`docs/z80-optimization-ledger.md` in the development checkout)
lists each change and the ideas left for later.

| Target | CODE/DATA | BSS | SP gap | Overlays |
|---|---:|---:|---:|---|
| Classic | 29,991 → 29,873 | 709 → 703 | 6,136 → 6,260 | FILEUI −17, REVIEW −42, REVIEW_FILES −18, STUDY −11, RESTORE +9 |
| SpectraNext | 28,673 → 28,555 | 201 → 195 | 8,187 → 8,305 | FILEUI −16, REVIEW −42, STUDY −11, RESTORE +9 |
| Next | 26,677 → 26,667 | 636 → 632 | 9,383 → 9,397 | FILEUI −17, REVIEW −42, REVIEW_FILES −18, RESTORE +9 |

The Classic TAP drops from 24,897 to 24,895 B and its OVL from 46,804 to
46,725 B. SpectraNext's TAP drops from 36,577 to 36,459 B and its OVL from
64,140 to 64,080 B. The Next extension drops from 4,318 to 4,232 B. The
NEX stays at 197,120 B. The THINK page keeps 2 free bytes on Classic, 640
on SpectraNext and 364 on Next.

**Next 3D, TramaZX v0.11.1 on `acdd4735`.** The 288 references still
select 240 images (102,835 B decoded). Max reduces their streams from
39,233 to 38,167 B. Packing by color, set and piece type cuts page padding
from 111 to 35 B. With the same background and coordinates the four banks
use 61,804 B instead of 62,946 B. The compressed boot copy of page 37
shrinks from 4,508 to 4,499 B. The 12-bank NEX stays at 197,120 B.
Resident code and data (26,680 B), BSS (636 B) and SP gap (9,380 B)
are unchanged.

The same 69-byte reader expands all images in 8,830,487 T, up from
8,730,529 T. The worst image drops from 52,486 to 52,468 T. Across the
six initial views at 28 MHz with fixed raster and empty RX, the longest
`next3d_present` rises from 3,107,939 to 3,120,350 T. With `e4` and
`e5` included, the longest interval between UART status reads at either
entry speed (3.5 or 28 MHz) is 105,927 T normalized to 28 MHz, below
145,600 T. These are emulated CPU timings without contention. With a
moving raster, the normal CALI view after `e5` at 3.5 MHz took an extra
3.11 ms in one run. Only 0.11 ms of that difference preceded the frame
edge check. Repeat on hardware with an active link.

**TramaZX and UartZX on `b3d7e534`.** The middle column of each
sequence is the local v0.10.0 build, including the first loader and
3D layout changes. The final build uses v0.11.0 and UartZX `c70cf97`.
All measurements are in bytes. See the experiment ledger
(`docs/z80-optimization-ledger.md` in the development checkout)
for the rejected resident codecs, page layout and timings.

| Target | CODE/DATA | BSS | SP gap | Net fixed RAM saved since v0.10.0 |
|---|---:|---:|---:|---:|
| Classic | 30,047 → 30,028 → 29,994 | 710 → 709 → 709 | 6,079 → 6,099 → 6,133 | 34 |
| SpectraNext | 28,728 → 28,704 → 28,670 | 203 → 201 → 201 | 8,132 → 8,156 → 8,190 | 34 |
| Next | 26,746 → 26,741 → 26,680 | 636 → 635 → 636 | 9,314 → 9,320 → 9,380 | 60 |

`__CODE_head` is 0x7000. The final `__DATA_END_tail` values are
0xE52A, 0xDFFE and 0xD838. Classic has 221 contiguous BSS bytes and
488 at 0xFDFD above SP. SpectraNext has 72 at 0x5B00, 125 at 0x6C21
and 4 after DATA. Use the end of that last region for the SP gap.
Next has 636 contiguous BSS bytes. Help's measured call stack drops
from 14 to 6 B on each target. This is a local peak with rendering
stubbed. The SP gaps are static and include reserved memory.

The Classic TAP drops from 24,432 to 24,396 B.
OVL and DAT stay at 46,804 and 30,226 B. SpectraNext's TAP drops from
36,608 to 36,574 B. OVL and DAT stay at 64,137 and 52,736 B.

| Compressed payload | Original ZX0 | v0.10.0 | v0.11.0 |
|---|---:|---:|---:|
| 13 About blocks | 2,832 | 2,832 | 2,832 |
| 40 boot pages including the 3D kernel | 64,243 | 64,987 | 64,989 |
| 240 unique piece streams | 51,019 | 39,524 | 39,233 |
| 293 blocks | 118,094 | 107,343 | 107,054 |
| Final NEX | 213,504 | 197,120 | 197,120 |

The dictionary is already inside the compressed kernel. The last step
adds 215 B of room to the 3D resources and 50 B to page 37. The first
step removed bank 39 from the NEX and released scratch page 81. These
three pages recover 24 KiB of paged RAM. Page 80 was already free,
so both banks 39 and 40 are available. Pages 24..31 remain in use.

**Classic loading screen.** The 419-byte INTRO block holds the two pawns,
their shared mask, the caption and the player. It is the first CODE block:
BASIC calls it at `0xF800` on a black screen before BOOT loads, and black
ink on black paper hides the ROM's `Bytes:` lines. The pawns move two
pixels per step and complete two turns while the 30,088-byte image unpacks.
They sit in the bottom screen third, so the last pose stays until the
banner. The CRT can reuse the whole INTRO area for its stack immediately.
The boot capsule uses 1,592 of 2,048 bytes and the TAP takes 24,934 bytes.
The Classic set takes 101,885 bytes. Resident RAM, the stack gap and the
DAT stay unchanged. Update the OVL with the TAP to match its fingerprint.

Unpacking and checking takes 8,212,774 T-states to the CRT, 2.35 s at
3.5 MHz. The same image without animation takes 7,557,022. These CPU
counts exclude I/O and ULA contention. The real 48K ROM ran the loader in
a headless Z80 model: the first frame is on screen when BASIC asks for
BOOT, and the hidden `Bytes:` lines land on rows 12 and 14, clear of the
sprite tables. Headless ZEsarUX with divMMC reached Setup on 48K and 128K.
Only the pawns and caption were visible from the end of `Program: Loader`
to the banner: about 2.9 s turning and 0.6 s still.

**Since `7ecd81b7`**, Classic and SpectraNext each save **208 resident
bytes**. The first link moved the 137-byte MQTT PUBLISH builder into
MQTT_CONNECT and MQTT_TX, leaving 30,118 B and 28,799 B resident on the
two targets. In the final maps the timezone handler shrank from 94 to
49 B and the notice wait from 56 to 30 B. The two notice entry points
still occupy 13 B together. Both receive drains run on every frame.

| Target | Resident | SP gap | TAP | OVL | DAT | Total on disk | Disk change |
|---|---:|---:|---:|---:|---:|---:|---:|
| Classic | 30,047 B | 6,079 B | 24,448 B | 46,804 B | 30,226 B | 101,478 B | +140 B |
| SpectraNext | 28,728 B | 8,132 B | 36,632 B | 64,137 B | 52,736 B | 153,505 B | +66 B |

Each OVL grows by 274 B. A Classic SD load of either MQTT overlay still
uses one read, now 137 B longer. MQTT_CONNECT has 51 B free and MQTT_TX
has 29 B free. Check reconnection and sustained traffic on physical
hardware. The SpectraNext atlas still occupies 17 of 18 pages.

Moving the 44-byte ACK/NACK builder below the CPU window and placing
network constants inside the window keeps the Classic takeback routine
at `0xB611` and the SpectraNext socket close entry at `0xB017`. These
placements contribute zero bytes to the savings. BSS and the CPU game
stack gaps are unchanged.

**From `5ec7c0e6` to `7ecd81b7`**, each row shows the linked resident
size after that step.

| Change | Classic | SpectraNext |
|---|---:|---:|
| Previous baseline | 30,435 B | 29,264 B |
| Open sockets in LINK and MQTT_CONNECT | 30,435 B | 29,116 B |
| Format save confirmations in FILEUI | 30,341 B | 29,022 B |
| Compact 4×6 and 4×4 ULA text drawing | 30,255 B | 28,936 B |
| Resident savings | **180 B** | **328 B** |

The two cartridge connection overlays gain 148 B each. FILEUI grows
by 127 B on both targets. The 4×6 and 4×4 paths save 39 and 47 B
respectively. On Classic, placing 94 B of existing text routines in
`code_home` keeps the first cold routine at `0x8FFE`. BSS stays at
710 B on Classic and 203 B on SpectraNext. The SP gaps are 5,871 B
and 7,924 B respectively. The separate GAME → CPU stack gaps remain
764 B and 1,242 B, above the 512 B minimum.

A timing run of the Ikkle text vector used the production font lookup
and assets with the same inputs before and after the change. The timer
and five 4×4 cases took 90,430 T-states, down from 98,932. The four
64-column lines took 104,155, down from 121,225. Each group produced
identical pixels and attributes in simulation, excluding contention.

| Target | TAP | OVL | DAT | Total on disk | Change |
|---|---:|---:|---:|---:|---:|
| Classic | 24,582 B | 46,530 B | 30,226 B | 101,338 B | −38 B |
| SpectraNext | 36,840 B | 63,863 B | 52,736 B | 153,439 B | +95 B |

The previous measurements below and the Next baseline use the linked
images from `e8ae44f6`.
Compared with `18161f58`, Classic saves 2,358 bytes on disk. The TAP
falls from 24,798 to 24,747 bytes, the OVL from 46,406 to 46,403 and
the DAT from 32,530 to 30,226. Together they occupy 101,376 bytes.
The loader shares the ZX0 decoder between the TAP and 3D board and uses
the resident atlas tables. The board stream occupies 3,686 bytes of a
3,840-byte slot, with a four-byte header. The resident falls from 30,528
to 30,435 bytes, BSS stays at 710 and the SP gap rises to 5,691 bytes.

Classic reaches the CRT in 8,980,762 T-states in the 48K and 128K
simulations. Loading the 3D board takes 1,623,601 T-states with one
read instead of two. Together these steps cost about 0.57 seconds more
at 3.5 MHz, excluding I/O and contention.

Next moves 454 bytes of boot code and data to page 11 and copies the
resident directly to the 26 overlay pages. With the session changes the
resident falls from 27,317 to 26,746 bytes, BSS from 639 to 636 and the
SP gap rises to 9,314 bytes. The 13-bank NEX remains 213,504 bytes.

Against the SpectraNext baseline in `18161f58`, the TAP drops from 37,450 to
37,168 bytes and the OVL from 63,443 to 63,440. Moving the engine to
offset 10,752 saves 1,536 bytes in the DAT alone, from 54,272 to 52,736.
The three files total 153,344 bytes. The resident drops from 29,546 to
29,264 bytes, BSS stays at 203 and the SP gap rises to 7,596 bytes.
The cartridge still uses 17 of 18 pages. Install the matching TAP, OVL
and DAT together on Classic and SpectraNext.

**Historical snapshot: room for features after the TramaZX changes (`e8ae44f6`).**
Superseded by the tracked baselines and pre-1.6 figures above; kept for
layout context. The size checks also compare the resident, BSS, individual
overlays and files against their separate tracked limits.

| Target | End of contiguous resident RAM, exclusive | First reserved address | Maximum contiguous growth |
|---|---:|---:|---:|
| Classic | `0xE607` | `0xEB00` (CX5) | 1,273 B |
| SpectraNext | `0xE002` | `0xE500` (CX5) | 1,278 B |
| Next | `0xDAB4` | `0xF358` (SP minus 3,072 B) | 6,308 B |

These were upper bounds for additions at the end of the resident at `e8ae44f6`.
On Classic the first cold routine started at `0x8FFD` and had to stay below
`0x9000`; adding three bytes before it required a layout change.
Check the borrowed ranges after linking. On SpectraNext the separate C
variable area had 82 bytes left.

- Classic has 8,620 B spread over 27 overlays. FILEUI has 17 B left
  and the largest gap is 822 B.
  The 128K cache can take one more 2,048-byte overlay while keeping REVIEW.
- SpectraNext has 5,623 B spread over 15 overlay pages, with 2,523 B in
  the largest gap. Two more pages hold the 3D board. One 4,096-byte page
  remains in the budget, subject to allocation on the cartridge.
- Next has 57,918 B spread over 26 overlay pages after reserving the
  4 KiB resident mirror in each, with 352–2,890 B per overlay.
  The four compressed boot banks have 468 B left between them. Repack
  to check any addition. The 3D resources leave 3,732 contiguous bytes
  in page 77, starting at offset `0x116C`. The 3,584 B of common board
  and marker sprites would fit there, freeing space in page 35. This
  would require a new copy path because `next_copy_bundle` addresses
  pages 32–39. Neither page counts as resident RAM. The permanent
  extension can grow by 546 B while retaining its 512-byte reserve.

Compared with `4dec69ea`, the Classic files total 103,734 bytes, down
from 116,135. The DAT drops from 37,504 to 32,530 bytes by removing
2,816 bytes before the 3D image, 2,048 trailing zeros from the image and
110 bytes after the book. The OVL stays at 46,406 bytes. Install all
three files together because the offsets changed.

The TAP drops from 32,225 to 24,798 bytes. ZX0 stores the 30,750-byte
image in 23,100 bytes. The capsule grows from 1,365 to 1,588 bytes,
including the new 3D loader and unpacker. Reaching the CRT takes about
8.41 million T-states in simulation, excluding tape and disk I/O.
Classic resident code and data stay at 30,528 bytes.

Next resident code and data drop from 27,381 to 27,317 bytes and the
extension from 4,417 to 4,373 bytes. BSS stays at 639 bytes and the SP
gap rises from 8,676 to 8,740 bytes. The NEX still uses 13 banks and
occupies 213,504 bytes.

On 2026-12-19, compared with `f8aee9d7`, the shared drawing routines and
Classic square marks cut Classic resident code and data from 30,735 to
30,528 bytes. BSS stays at 710 bytes and the stack gap rises from 5,391 to
5,598 bytes. The TAP drops from 32,432 to 32,225 bytes.

Classic MENU_CONFIG drops from 1,955 to 1,862 bytes, leaving 186 bytes in
its slot. The OVL drops from 46,499 to 46,406 bytes. The 471-byte Setup
block fits in the existing 37,504-byte DAT and leaves five bytes in the
shared log area. Bank 7 has 1,061 bytes below the initial SP while paged.
Use the TAP, OVL and DAT from the same build.

The Next extension drops from 4,551 to 4,417 bytes. Resident code and
data remain at 27,381 bytes, BSS at 639 and the stack gap at 8,676.
Expanding the kernel and first graphics bank at boot removes banks 35 and
40 from the NEX, shrinking it from 246,272 to 213,504 bytes. The four
compressed banks have 1,176 bytes free in total across separate gaps.

Displaying saved STJ2 comments in REVIEW adds 40 resident bytes on Classic
and Next. The note index uses the existing temporary file format. BOARD uses
1805/2048 bytes on Classic and 1853/4096 on Next. The shared comment renderer
uses 2046 bytes. Classic's atlas grows by 1002 bytes to 51662; it still has
27 overlays and a 975-byte stack gap. Next retains its fixed 212992-byte
atlas and has a 4339-byte stack gap. Neither target needs additional BSS.

Classic keeps a fixed IM2 reservation at the top of RAM: a `JP` at `0xFDFD`
and the 257-byte table at `0xFE00..0xFF00`. The DIRECT receive slots and
other boot-zeroed buffers sit above it (`0xFF01..0xFFE4`). The CRT stack
starts at `0xFDFC`, below the `JP`, and `SP_GAP` runs down to the last BSS
region below that SP. Shrinking the resident image or its BSS therefore
grows the stack gap byte for byte (4288 bytes on 2026-12-05, 3962 after
the AY audio cues and the 48K beeper the same day, 3910 after THEME's
MUTE/AUDIO switch and its AUDIO OFF notice, 3958 after Setup's NOTAT · COLOR
and VIEW · SOUND lines on 2026-12-06).

The Classic boot capsule reuses `0x6800` until the first CONFIG load. Count
the capsule in the TAP and the expanded CODE in resident memory.
`check_tap_image.py` verifies all three CODE payloads, their order, `CLEAR 0x67ff`,
the linked unpacker entry and the complete decompressed image. The linked
test runs the loader up to the CRT at `0x7000`. A red border and halt
before the banner indicate a rejected compressed stream.

On 2026-11-29 the 48K divMMC overlay cache (C1) grows the capsule from 1143
to 1406 B and the resident from 33394 to 33492 B, with one more BSS byte
(`ovl_div_ready`). `docs/size_report.baseline.json` raises only its
`bss_bytes` guardrail from 639 to 640 B for that byte; the other Classic
ceilings stay as they were. The TAP grows from 34975 to 35337 B.

On 2026-12-15 the size work of `claude/shrink-a-fondo-ff1d24` moves the three
size baselines, measured with driver `4ac45655` and the normal
`MAX_ALLOCS_PER_NODE=50000`. `docs/z80-optimization-ledger.md` lists each
step and the ideas left out.

| | Classic | Next | Spectranext |
|---|---:|---:|---:|
| Resident bytes | 31500 -> 30538 | 28238 -> 27308 | 36106 -> 29342 |
| BSS bytes | 707 -> 708 | 627 -> 628 | 201 -> 202 |
| SP gap | 4629 -> 5590 | 7831 -> 8760 | 632 -> 7518 |
| TAP | 33194 -> 32233 | 28945 -> 28016 | 43780 -> 37246 |
| OVL | 47684 -> 46143 | 212992 | 65828 -> 62489 |
| Overlay pages | | | 17 -> 16 of 18 |

Every Classic overlay keeps at least 128 of its 2048 bytes free; the fullest
is PGN_TEXT, 1918. Some ceilings rise on purpose, because code that only one
overlay runs left the resident for it:

- MQTT_TX, +417 bytes on Classic: the clock setters and the RTC probe that
  TIME_CONFIG ran before.
- RECOVERY, +127 bytes on Classic and +119 on Next: the FAT date and time of
  a recovered save.
- LINK, DIRECT, MQTT_CONNECT, MENU_LOGIC, MENU_CONFIG and STUDY on
  Spectranext: the listening side of the driver, the DIRECT handshake, the
  stream mode, the menu tables and the review controller.
- STUDY, +2 bytes on every target: the pointer to the shared menu callbacks.
- BSS, +1 byte on every target: the player's role while the CPU plays, which
  the C version kept on the stack.

The CX5 engine keeps 261 contiguous free bytes at `0xa5fb..0xa6ff` and plays
the same nodes with the same cycle count.

Later on 2026-12-15 `packaging/spectranext/driver.rev` moves to `607af6f`,
whose Z80 TCP routines the cartridge builds with `-DSPXN_Z80_IO`. The
resident drops from 29342 to 29061 bytes, the TAP from 37246 to 36965 and the
SP gap rises from 7518 to 7799. The overlays and their 16 pages do not
change, and the ABI manifest moves only addresses. `607af6f` is on the
SpectraNext branch `codex/spxn-z80-io`.

THINK, on 2026-12-15, grows only the Next. Its bridge takes 602 resident
bytes and 405 of BSS; with LEVEL's 49 before it, the recorded resident goes
from 27308 to 27959 bytes and BSS from 628 to 1033. The SP gap falls from
8760 to 7704, over the 3072 floor. GUI_LOG grows 19 bytes, MENU_CONFIG 68 and
SETUP 32, inside their 8K pages; the OVL file and the ABI manifest do not
change. THINK adds nothing to Classic; its baseline now records the 18
bytes LEVEL added before (resident 30538 to 30556, SP gap 5590 to 5572).
The engine reads SPACE through a new `cpu_keys` byte: two of its free bytes,
with the CX5 image the same size on every target. Spectranext, rebuilt with
the `607af6f` pin, records LEVEL's 18 resident bytes: 29065 to 29083, TAP
36965 to 36983, SP gap 7799 to 7781, still 16 of 18 pages.

The CPU status, ANALYSIS panel and return to Setup add 30 resident bytes
on Classic (30556 to 30586, SP gap 5542). On Next, including the THINK
indicator, they add 129 bytes (27959 to 28088, SP gap 7575). BSS and the
ABI are unchanged. GUI_LOG adds 21 bytes, MENU_LOGIC 49 and TIME_CONFIG 6
on each target. Classic's atlas grows from 46143 to 46219 bytes. The NEX
stays at 246272 bytes. The trace uses the last 176 bytes of CX5's existing
image. On the depth-three test positions it adds 1.31% to the cycle count
with the same moves, scores and node counts.

The computer's draw offers and its new acceptance rule add 195 resident
bytes on Classic (30586 to 30781, SP gap 5345) and 193 on Next (28088 to
28281, SP gap 7380), with two more BSS bytes on each. The overlays and the
ABI do not change.

The CPU save manager and opponent name take Classic from 30781 to 31036
resident bytes (SP gap 5090) and Next from 28281 to 28514 (SP gap 7147).
BSS, ABI and GUI_LOG remain unchanged. The ten CPU slots and confirmations
add 127 bytes in FILEUI (1997/2048 on Classic), 11 in PGN_TEXT for safe
replacement and 48 in REVIEW_FILES. Classic adds 41 bytes in JOURNAL and
31 in SAVELOAD, taking the atlas to 46477 bytes. Next adds 72 bytes in
SAVELOAD (3761/4096). The NEX stays at 246272 bytes. The separate CPU log
writes two bytes per half-move to storage.

On Spectranext the draw rules, the CPU saves and 30 bytes that the previous
baseline lacked take the resident code from 29079 to 29559 bytes (SP gap
7301) and the overlays from 62489 to 62846. FILEUI grows most
(3181/4096), then SAVELOAD (3593/4096).

A review of those two features on 2026-12-15 recovers part of that room with
the same behavior. The resident goes from 31036 to 30874 bytes on Classic (SP
gap 5252), from 28514 to 28371 on Next (SP gap 7290) and from 29559 to 29397
on Spectranext (SP gap 7463). The overlays drop 39 bytes on Classic (46438),
39 on Next and 39 on Spectranext (62807). BSS does not change. The ABI
manifests add the constant `SPECTRUM_OVL_FILEUI_ACT_OVERWRITE`.

Later that day `computer_judge` stops taking some crowded boards for an ending
with three pieces. That adds 2 resident bytes on each target: 30876 on Classic
(SP gap 5250), 28373 on Next (SP gap 7288) and 29399 on Spectranext (SP gap
7461).

CX5 then takes 4.61 % fewer cycles for the same tree on Classic and Next and
4.29 % fewer on Spectranext. Its image keeps its 13504 bytes, with 60 free in
the block at `0x9000` (58 on Spectranext), which was full. The firmware
carries the engine outside the program, so no baseline changes for it.

The Next then moves what runs with CX5 mapped, THINK included, to the spare
half of page 90 and keeps `EV_B1` in page 89 instead of lending it the chat
log. The CPU bridge goes from 858 to 84 resident bytes and its BSS from 407 to
12: the resident from 28373 to 27599 bytes, BSS from 1035 to 640 and the SP gap
from 7288 to 8457. THINK itself is 63 and 12 of those. The page takes 824 of
4096 free bytes, and the NEX keeps its size. Classic links the same resident
bytes as before.

The Classic and Next measurements on 2026-12-16 include CPU Setup persistence
and JOIN validation (`1dc91af0`), the opening book (`4170f58c`) and the CPU
menu and notes. Relative to `9d84adf8`, CONFIG adds 60 bytes and TIME_CONFIG
76 on both targets. SETUP saves 26, MENU_CONFIG 12 and SAVELOAD 10. Classic's
overlay file grows by 88 bytes to 46627. Next retains its fixed 212992 bytes.
Sharing the menu actions and returning to play after a save together save 53
resident bytes on each target. The book saves 5 more on Classic and takes
2944 extra DAT bytes there. Classic now uses 30936 resident bytes and Next
27555, with respective SP gaps of 5189 and 8501 bytes. BSS is unchanged.

The fixes of the `b94397cd` audit, on 2026-12-16, add 32 resident bytes on
Classic (30968, SP gap 5157) and 26 on Next (27581, SP gap 8475). GUI_LOG grows
19 bytes on Classic only; RECOVERY grows 4, SAVELOAD 15 and SETUP 6 on both.
The SpectraNext baseline still described an older build. `b94397cd` measured
29773 resident bytes, an SP gap of 7087 and 63773 bytes of overlays; it is now
29801, 7059 and 63817. BSS and the CX5 image size do not change.
