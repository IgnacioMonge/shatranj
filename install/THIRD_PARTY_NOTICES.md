# Third-party notices

Classic and Next embed the UartZX UART cores by M. Ignacio Monge Garcia,
distributed under the MIT license. The pinned Git submodule is in
`asm/vendor/uartzx/`; its complete license is in `asm/vendor/uartzx/LICENSE`
and is carried as `licenses/UartZX-MIT.txt` in release packages. The build
selects only the Classic/Next leaves; no AY backend is linked.

Shatranj's desktop packages for Windows, macOS, and Linux dynamically link Qt 6
libraries distributed under the GNU Lesser General Public License version 3.
Their corresponding source is available from
<https://www.qt.io/download-open-source>. The packages keep Qt as replaceable
shared libraries (DLLs on Windows, frameworks on macOS, shared objects in the
Linux AppImage). See `licenses/Qt-LGPL-3.0.txt` and `licenses/GPL-3.0.txt`.

Shatranj does not include Stockfish. When the user asks for it, the desktop
client downloads an unmodified official Stockfish release, distributed by the
Stockfish developers (<https://stockfishchess.org>) under the GNU General
Public License version 3, and runs it as a separate program. Shatranj is not
affiliated with the Stockfish project.

The Lichess-derived boards and Gioco pieces are distributed under AGPL-3.0-or-
later. The selected piece sets have their own upstream terms: California by
Jerry S. is CC BY-NC-SA 4.0; Kiwen-Suwi by neverRare and TotoY by Kosal Sen are
CC BY 4.0; Merida by Armando Hernandez Marroquin is GPL-2.0-or-later; and
MPChess by Maxime Chupin is GPL-3.0-or-later. Source paths, conversion notes,
and per-set provenance are in `assets/lichess/`.

The desktop client's 3D MERIDA pieces (`assets/pc-client/piece_sets/merida/3d.json`)
are simplified from the Staunton STL models by clarkerubber,
<https://github.com/clarkerubber/Staunton-Pieces>, distributed under the MIT
license; see `licenses/Staunton-Pieces-MIT.txt`. `tools/import_staunton_3d.py`
records the conversion.

`SHATRANJ.nex` embeds 16×16 sprites converted from California (CC BY-NC-SA
4.0), MPChess (GPL-3.0-or-later) and TotoY (CC BY 4.0), and board tiles from
the Lichess boards blue3, green, brown and wood (AGPL-3.0-or-later per
`assets/lichess/board/source.json`) and black&white (provenance not recorded).

Spectrum artwork and font, with upstream terms as published when checked on
2026-10-25:

- BERRY pieces: "Chess Pieces 16×16 One-bit" by BerryArray,
  <https://berryarray.itch.io/chess-pieces-16x16-one-bit>. CC0 1.0 per the
  itch.io page. Embedded in the Classic TAP/OVL/DAT, SpectraNext and Next
  builds (`SHATRANJ.nex` packs the DAT built by `tools/gen_assets.py`).
- SPICY pieces: "Chess Pieces" by Spicy Game,
  <https://spicygame.itch.io/chess-pieces>. CC0 1.0 per the itch.io page.
  Embedded in the same Classic, SpectraNext and Next builds.
- PIXEL pieces: "Pixel Art Chess Pieces" by Ben Rosen,
  <https://benrosen.github.io/posts/pixel-art-chess-pieces/>. The author states
  that the sprites are free for commercial use and that no attribution is
  required; no named license. Embedded in the same Classic, SpectraNext and
  Next builds.
- Ikkle 4 font by Jack Oatley (Bitty/Brixdee),
  <https://www.dafont.com/ikkle-4.font>, the basis of the compact Spectrum UI
  font. The original archive's readme permits use, requests credit and forbids
  claiming authorship; the TTF's embedded license name is "FontStruct
  Non-Commercial License". These conflicting terms need clarification;
  neither has been silently discarded. Source archive:
  <https://dl.dafont.com/dl/?f=ikkle_4>. Embedded in every Spectrum build.

Desktop packages carry this file, `LICENSE` and the texts under `licenses/`;
Spectrum release packages must carry the same set.
