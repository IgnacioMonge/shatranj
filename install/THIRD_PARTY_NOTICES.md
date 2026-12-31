# Third-party notices

Shatranj is free software by M. Ignacio Monge García, distributed under the
GNU General Public License version 3 or (at your option) any later version
(SPDX: `GPL-3.0-or-later`); see `LICENSE`. Releases up to 1.5 were published
under GPL-2.0; from 1.6 the whole project is GPL-3.0-or-later, which is
compatible with the GPL-3.0 and AGPL-3.0 works listed below. The works below
keep their own licenses.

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

The Lichess-derived boards are distributed under AGPL-3.0-or-later. The
selected piece sets have their own upstream terms: California by Jerry S. and
Gioco by sadsnake1 are CC BY-NC-SA 4.0; Kiwen-Suwi by neverRare and TotoY by
Kosal Sen are CC BY 4.0; Merida by Armando Hernandez Marroquin is
GPL-2.0-or-later; and MPChess by Maxime Chupin is GPL-3.0-or-later. Source
paths, conversion notes, and per-set provenance are in `assets/lichess/`.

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
  Non-Commercial License", and the dafont page lists it as "100% Free".
  Shatranj relies on the author's readme permission, credits the author
  and never charges for the game; the 4×4 glyphs were redrawn by hand and
  extended with Shatranj's own symbols. Source archive:
  <https://dl.dafont.com/dl/?f=ikkle_4>. Embedded in every Spectrum build.

CX1.0's opening book (`asm/vendor/cx-engine/src/book/opening_book.tsv`, packed by
`asm/vendor/cx-engine/tools/pack_opening_book.py`) is Shatranj's own selection of common opening
moves and weights, embedded in every Spectrum build.

Next 2 MB CX2.0's neural-network weights (`asm/vendor/cx-engine/src/accel/next_nnue/cx2_3xH128_qsplit.nqv3`,
492,101 bytes, SHA-256 `2a4de5c956af16e0746773d138d23a57160288f7c2da2adaa7dcb9663cce7e90`,
architecture `3×H128 Q-split`, `pr=5`, `OWN=0`, packed into 62/64 pages across
31 NEX banks) are distributed under `GPL-3.0-or-later`. They were trained and
quantized with `asm/vendor/cx-engine/lab/cx2lab/` (`train_qsplit.py`, `tr_v3.c`,
`quant_v3.c`, `fit_lut_v3.c`, `pack_nqv3.py`) from engine positions labeled by
Stockfish 19 (GPL-3.0); Stockfish itself is not bundled.

Classic CX1.2's six 32 KiB neural-network weights (`asm/vendor/cx-engine/src/accel/classic_nnc/nets.bin`,
196,608 bytes, SHA-256 `a078495a950cb31001c55cd7d51cb8cc376db8fafd2931a1b3b11694776ab8a4`,
six 32-unit `int8+LUT` QAT networks embedded in `SHATRANJ.tap`) are distributed
under `GPL-3.0-or-later`. They were trained and quantized with
`asm/vendor/cx-engine/lab/rivals/` (`rank_z80.c`, `fit_nnc_exact.c`,
`export_nnc.py`, `mknets.py`) from engine leaves labeled by Stockfish 19
(GPL-3.0); Stockfish itself is not bundled.

Desktop packages carry this file, `LICENSE` and the texts under `licenses/`;
Spectrum release packages must carry the same set.

## TramaZX and ZX0

The Next build uses [TramaZX from Z80 Skills v0.11.1](https://github.com/IgnacioMonge/z80-skills/tree/v0.11.1/tools/tramazx)
on the host. The Next 3D kernel embeds the Compact short reader derived from
Einar Saukas's ZX0 decoder, and the Classic loader (`asm/spectrum/classic_unpack.inc`)
embeds a decoder based on his standard ZX0 decoder. The source licenses are in
`tools/tramazx/LICENSE` and `tools/tramazx/LICENSE-zx0`.

### TramaZX

```text
MIT License

Copyright (c) 2026 M. Ignacio Monge García

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### ZX0

```text
BSD 3-Clause License

Copyright (c) 2021, Einar Saukas
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
