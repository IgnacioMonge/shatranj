# Direct Spectranext HTTP(S) Launch

Launches the Spectranext cartridge edition from an HTTP(S) resource folder
without installing it to local XFS. The installer flavour
(`packaging/spectranext/installer.json`, `make spectranext-port-build`) is
unchanged and remains the way to install.

## Build

```sh
make spectranext-direct SPXN_DIR=/path/to/SpectraNext/driver
```

This builds the Spectranext TAP (`make tap-spectranext`), writes the compact
tape launcher, stages `packaging/spectranext/direct.json` into
`build/spectranext-direct/` and runs `tests/tools/test_spectranext_direct.py`.
The previous folder is replaced atomically (stage, then rename) and kept if
staging fails. The Spectranext test suite is not run here;
`spectranext-port-build` owns it. Building does not publish anything.

The folder contains `boot.zx`, `SHATRANJ.tap`, `SHATRANJ.OVL`, `SHATRANJ.DAT`,
`SHATRANJ.NET` (`196,608 B`, 48 relocated 4 KiB CX1.2 neural-net pages),
plus the SDK's `index.txt`, `index.html`, `package.json` and `.nojekyll`. The
payloads are byte-identical to `release/Spectranext/`. `boot.zx` is a BASIC autostart (line 10) whose only
statement is `%tapein"SHATRANJ.tap":` followed by tokenized `LOAD ""`.
No `%fs` and no persistent flash installation run.

The Spectranext TAP (`tools/package_spectranext_tap.py`) loads its CODE, then
the installer's picture (`assets/spectrum/installer.scr`) as SCREEN$, pauses
half a second and starts, as SpecTalkZX does; the installed copy uses the same
TAP.

## Publication

- Publish all files of one build together, in one deployment.
- Never mix TAP, OVL and DAT from different builds.

Releases publish the folder at the root of the public GitHub Pages site,
`https://ignaciomonge.github.io/shatranj/`, with the landing page as its
`index.html`; the guided installer lives under `install/` (the SpecTalkZX
layout). `make spectranext-pages SPXN_DIR=...` assembles that tree in
`build/spectranext-pages/`; publish it as one Pages deployment. Pages serves each file with `Cache-Control: max-age=600`, so for up to ten
minutes after an update a start may combine cached and new files. Startup
verifies both `SHATRANJ.OVL` and `SHATRANJ.DAT` against the build's atlas
fingerprint and fills the five CPU-borrowed overlay pages from `SHATRANJ.DAT`
(omitted from `SHATRANJ.OVL` to avoid storing them twice), so a stale OVL or
DAT fails closed at boot; a stale TAP without matching OVL or DAT is also
rejected by the fingerprint check.

Before a release date is known, keep the changes under `Unreleased`, set
`VERSION` to the candidate version, and stage locally without a dated entry:

```sh
make spectranext-port-build spectranext-direct SPXN_DIR=/path/to/SpectraNext/driver
python3 tools/build_spectranext_pages.py --preview-codename "Thinking Ahead"
python3 tests/tools/test_spectranext_pages.py
```

This only creates local files. Once publication is approved, date the release
in the changelog and run the Pages builder without `--preview-codename`;
it checks that the release heading matches `VERSION`. Existing matching
TAP/OVL/DAT and installer resources need no rebuild for that metadata change.

## Firmware

Startup asks the cartridge for its build version (`$3EF0` operation 15). Both
manifests (`direct.json` and `installer.json`) declare `minimum_firmware` **`1.4`**:
firmware 1.4 or later is required for controller `cp`/`rm` (`$3EF0` op 6, used by
both the PSRAM SPXI installer and Direct HTTPS CX1.2 RAM staging) and verified
mailbox channel 1 for MATCH. Tested on physical Spectranext stable firmware `2.1`.

## Launch

- Load Resource URL with the folder URL (HTTP or HTTPS).
- LAN HTTP mount: `%fs N`, then `%load "boot.zx"`.

## Resource lifetime

- `SHATRANJ.DAT` is opened once on the inherited launch mount and its
  descriptor is retained for the session. About and piece-set changes re-read
  through it.
- `SHATRANJ.OVL` is opened on the same mount, copied once into cartridge SRAM
  pages at startup, then closed.
- **Direct HTTPS CX1.2 staging (`_computer_probe_net`):** when launched from a
  remote mount (`$3F6F != 0`), startup ignores any prior local flash install and
  copies `SHATRANJ.OVL → /SNXOVL.TMP` and `SHATRANJ.NET → /SNXNET.TMP` into
  uncommitted local RAM XFS via controller `cp` (`$3EF0` op 6, zero flash writes;
  vanish on power-off). Both files are verified (atlas fingerprint + exact
  `196,608 B` `"S8"`/`bank 5` header), activating `CORE CX1.2` (`0x5BFC = 1`,
  `0x5BFD = 1`); if the remote server lacks `SHATRANJ.NET` or `cp` fails,
  Shatranj falls back cleanly to `CX1.0` (`0x5BFC = 0`).
- If the launch mount lacks `SHATRANJ.DAT`, the loader falls back to local slot 0
  (installed package), where `_computer_probe_net` verifies `0:SHATRANJ.OVL` +
  `0:SHATRANJ.NET` (`0x5BFC = 1`, `0x5BFD = 0`) with zero network traffic.
- Configuration, saved games, journal and recovery stay on local XFS slot 0,
  unchanged.
- The source server is only needed at launch.

## Cartridge validation

Check a new package on the cartridge with these steps:

1. LAN HTTP launch (`%fs N`, `%load "boot.zx"`) with no local DAT/OVL.
2. Stop the server after startup, then check About, a piece-set change, a
   networked game, save/load, a power cycle and relaunch.
3. HTTPS launch via Load Resource URL.
4. Confirm the installed package still launches.
5. Check the 4-handle VFS budget (retained DAT, config/save handles, tape).
