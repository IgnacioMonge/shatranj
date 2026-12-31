# Building Shatranj

[Español](README.es.md) · [User guide](../README.md) · [Qt client guide](../client/README.md)

The repository includes the shared game code, all four client targets, assets,
packaging tools and tests. Download ready-to-run packages from the
[latest release](https://github.com/IgnacioMonge/shatranj/releases/latest).

[Build and test](#build-and-test) · [Source map](#source-map) · [Reference](#reference)

The development checkout also includes `docs/INDEX.md` for internal contracts,
validation records and open work.

## Requirements

- GNU Make, a POSIX shell and a C99 compiler for the host tests.
- A C++17 host compiler (`CXX`) for the bundled TramaZX compressor (`make nex`).
- Python 3.10 or later with Pillow for asset generation and tool tests.
- z88dk `v24860-762578732` for Spectrum builds. CI pins the matching toolchain.
- Qt 6.10 or later, CMake and a supported C++ compiler for desktop builds. See the
  [platform instructions](../client/README.md).
- The SpectraNext driver SDK for cartridge builds, selected with `SPXN_DIR`.

## Build and test

Initialize the pinned UartZX and cx-engine submodules before building Spectrum targets.
To follow the latest engine during development, run `make cx-engine-update` after initialization.
The full checks also require `chess==1.11.2` and `z80==1.2.0`. Run the
commands you need from the repository root.

```sh
git submodule update --init --recursive
make preflight     # Check the compiler and Python packages
make test          # Host tests and Z80 vectors
make client-test   # Build and test the Qt client
make tap           # Classic: self-contained release/SHATRANJ.tap (program + DAT + OVL + 6 CX1.2 nets)
make nex           # Next (2 MB): self-contained release/Next/SHATRANJ.nex (CX+2.0)
make client        # Package the desktop client
make full-check    # Host tests, module boundaries, ABI and size limits
```

`full-check` already includes Classic and Next. `make release-check` runs the
same gate at the pinned `MAX_ALLOCS_PER_NODE=50000` release/baseline budget.
`make tap` produces a single self-contained `release/SHATRANJ.tap` (`327,701` B,
no separate `.OVL`, `.DAT` or `.NET` files on SD; boots from any folder or 8.3
filename under esxDOS). `make release-spectrum` builds Classic and Next with the
configured update feed embedded and stages `build/update-feed`; `make update-feed`
stages the feed from already-built binaries.

Spectranext installer and HTTP(S) packages:

```sh
make spectranext-port-build spectranext-direct SPXN_DIR=/path/to/SpectraNext/driver
make spectranext-pages SPXN_DIR=/path/to/SpectraNext/driver
```

See [Spectranext HTTP(S) launch](spectranext-direct.md) for resource layout and
firmware requirements. `PORT`, `MQTT_HOST`, `MQTT_PORT`, `MQTT_CODE`,
`UPDATE_HOST`, `UPDATE_PORT` and `UPDATE_PATH` may be passed to Make when
building preconfigured Spectrum packages.

## Source map

| Area | Sources | Tests and samples |
| --- | --- | --- |
| Rules and saved games | [Chess](../src/common/chess/) · [Files](../src/common/savegame/) | [Common](../tests/common/) · [Rules](../tests/rules/) · [STJ pair](../tests/fixtures/stj/) · [Games](../examples/games/) |
| Network | [Protocol](../src/common/protocol/) · [Session](../src/common/session/) | [Messages](../tests/net/) · [Shared scenarios](../tests/session/) |
| Spectrum | [Runtime](../src/spectrum/) · [Assembly](../asm/) · [CX1.2 / CX+2.0](../asm/vendor/cx-engine/) | [Host](../tests/spectrum/) · [Linked games](../tests/tools/test_computer_play.py) |
| Qt | [Application](../src/pc/client/) · [Build](../client/) | [Desktop tests](../tests/pc/) |
| Assets and distribution | [Graphics](../assets/) · [Updates](../src/common/update/) · [Tools](../tools/) · [Packaging](../packaging/) | [Tool tests and vectors](../tests/tools/) |

## Reference

- [Wire protocol](wire-contract.md): Direct TCP and MQTT messages and compatibility.
- [Automatic updates](update-contract.md): Classic single TAP, Next NEX and Desktop Qt update protocol, SHA-256 verification and rollback-safe swap.
- [ABI checks](abi-guard.md): Classic and Next overlay contracts.
- [Size checks](size-report.md): memory budgets and baseline comparison.
- [Spectranext deployment](spectranext-direct.md) and [Qt game ports](qt-game-ports.md).
- [CX1.2 / CX+2.0 engine](engine.md): levels, THINK, test results and memory layout.
- [1.6.2 Thinking Ahead](releases/1.6.2.md): release notes (automatic updates, single Classic TAP, CX1.2 / CX+2.0).
- [1.6.1 Thinking Ahead](releases/1.6.1.md): maintenance release notes.
- [1.6 Thinking Ahead](releases/1.6.md): release notes.
- [1.5 Move by Move](releases/1.5.md): release notes.
- [1.4 Open Match](releases/1.4.md): release notes.
- [Changelog](../CHANGELOG.md): released and upcoming changes.
