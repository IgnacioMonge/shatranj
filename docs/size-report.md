# Size report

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
`docs/size_report.next.baseline.json`. Like `size-check`, it fails on the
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
driver pin only with an intentional, reviewed baseline update. On
2026-11-05 the pin moved to `0fb72cd0dfca15a2830bcb9b175f622c65a3747b`, whose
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

CI runs this gate in its own Windows `spectranext` job, with the official
`z88dk-win32-20260630-762578732c-24860.zip` and w64devkit 2.8.0 pinned by
SHA-256, Python 3.11.9 and Pillow 12.3.0. The compiler identity check remains
enabled. The Spectrum/host job shares that toolchain installation and runs
the complete `full-check`, with its compiler identity check enabled too.
The former Docker image contained zcc `4d530b6e`; its 2025 assembler rejected
current ASM vectors in hosted run `41989160221` before the firmware gates.
Configure `SPECTRANEXT_READ_TOKEN` with read-only contents access to
`IgnacioMonge/SpectraNext` in each repository that runs the workflow. The job
fails explicitly when that secret is unavailable, including fork pull
requests; it never silently skips the cartridge build. Driver checkout does
not persist credentials. The first hosted SpectraNext job passed on `bfe51d6d`
and reproduced the sizes measured locally at that revision.

The Classic `classic_cache` profile separates slots outside the atlas from
the build's piece-cache and REVIEW claims; these are available only after a
successful 128K preload. Spectranext's `spectranext_pages` profile reports the
shared 18-page ceiling, the game's `extra_pages` and the headroom not yet
reserved from the cartridge; the atlas build fails when overlay pages plus
extra pages exceed 18. Neither report proves an extra runtime allocation.
Next's `next_pages` profile (`[SIZE] NEXT_PAGES`) lists the nine 8K pages
24..31 and 37 free after boot; the NEX holds no NextZXOS page reservation and
owns them by NEX takeover. `docs/core-memory-plan.md` records the post-boot
profile and its validation.

`make size-baseline` writes `docs/size_report.baseline.json` after a known-good
build. Commit that baseline before shrink work. `make nex-size-baseline` writes
only the Next baseline, `docs/size_report.next.baseline.json`; the Classic
baseline stays with `make size-baseline`.

The tracked baseline is a set of independently maintained guardrails, not
necessarily one coherent build snapshot. Do not sum its per-overlay ceilings
or regenerate the whole file unless deliberately establishing a new baseline.

`make size-check` compares the current report with the baseline. By default it
reports deltas without failing on growth. Pass `SIZE_CHECK_FLAGS=--fail-on-growth`
when a branch is expected to be size-neutral or smaller.

`make firmware-check` and `make full-check` always enable `--fail-on-growth`
for both `size-check` and `nex-size-report`, so Classic or Next growth fails
them. `make release-check` passes `SIZE_CHECK_FLAGS=` and only reports growth.
The tracked baselines record reviewed size limits; growth beyond them must be
reviewed and re-baselined explicitly.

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

The Classic boot capsule reuses `0x6800` until the first CONFIG load. Its bytes
remain in the TAP, so count resident savings separately from tape savings:
the second CODE pair and extra BASIC LOAD add 30 bytes of framing/loader data.
`check_tap_image.py` verifies both CODE payloads, their order, `CLEAR 0x67ff`,
and entry at the resident CRT. Next retains its existing boot packaging.

On 2026-11-29 the 48K divMMC overlay cache (C1) grows the capsule from 1143
to 1406 B and the resident from 33394 to 33492 B, with one more BSS byte
(`ovl_div_ready`). `docs/size_report.baseline.json` raises only its
`bss_bytes` guardrail from 639 to 640 B for that byte; the other Classic
ceilings stay as they were. The TAP grows from 34975 to 35337 B.
