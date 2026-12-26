# Chess Piece Assets

Spectrum sprite package. The ASM asset is referenced by the current Spectrum
build.

- `chess_pieces_16x16.asm`: 24 public one-bit sprite labels for the Spectrum
  board, generated from `chess_pieces_16x16_onebit.zip/pieces.png`.
- Variant order is `white/light`, `white/dark`, `black/light`, `black/dark`.
- Piece order inside each variant is `K Q R B N P`.
- Source cells are already 16x16. Import is exact per-pixel: no threshold,
  scaling, smoothing, or redrawing.
- In the source atlas, the top row is black pieces and the bottom row is white
  pieces.
- The atlas has identical masks for `white/light == black/dark` and
  `white/dark == black/light`, so those pairs are label aliases instead of
  duplicated data.
- Each sprite is 16 rows x 16 pixels, stored as 32 bytes.
- Each row is two bytes, most-significant bit first, left to right.
- `1` bit means draw ink pixel. `0` bit means paper/background.

The current Spectrum renderer uses 16x16 pixel board squares, so these sprites
drop directly into the board path without rescaling. Compression is intentionally
disabled until the visual set is validated on hardware.

## Classic loading screen

[`spectrum/loading.bin`](spectrum/loading.bin) stores the white pawn, black
pawn and shared mask in that order. Each pawn is 12×23 pixels, centered
in 16 bits per row, MSB first. The three planes take 138 bytes.

INTRO pads each row to three bytes and builds eight horizontal shifts in
the hidden upper third of the screen. The same two drawings move two pixels
per step, with both bases at y=158 throughout the 20-step turn. The mask
hides the rear pawn at crossings. The only caption is `loading`.

## Torneo pieces for the ULA 3D board

The [Torneo set](spectrum/board3d_sets/torneo/) includes six editable
Wavefront objects and the complete artwork for the Classic and SpectraNext
3D prototype. The board and pieces share a camera elevated 42 degrees.
The renderer uses two sprite sizes. The knight's muzzle, bishop's slit,
rook's battlements, queen's crown and king's cross are drawn into both
sizes at their final resolution. The squares have solid fills.

Use this directory as the prototype's artwork source. Keep `floor.png`,
`pieces.png` and `board3d.json` together so the anchors match the floor.
Open `torneo.obj` alongside `torneo.mtl` to edit the six models.

## Staunton pieces for the ULA 3D board

[Staunton](spectrum/board3d_sets/staunton.png) is an original set for the
Classic and SpectraNext 3D board prototype. The six master meshes have a
turned plinth, a carved horse, an open diagonal cut in the mitre, curved
battlements, a six-point coronet and a bevelled king's cross. The board
sprites have individually drawn near and far silhouettes and one-bit shading.
The [preview](../docs/assets/ula-staunton.png) shows a Z80-rendered position
alongside the models and near sprites.

The 256×192 RGBA interchange sheet has six columns (pawn, knight, bishop,
rook, queen, king) and four rows (far white, far black, near white, near
black). Opaque black covers the background; transparent pixels expose it.
The PNG carries the foot offset in each cell. Preserve its size and spacing.

```sh
python3 tools/build_ula_3d_staunton.py --obj build/staunton/staunton.obj
```

This regenerates the sheet and exports six named objects in one Wavefront
file with matching materials. To preview the set in a checkout containing
`tools/ula_3d_sheet.py`, copy that checkout's `assets/spectrum/board3d`
directory to a working directory, then run the importer on the copy.

```sh
python3 tools/ula_3d_sheet.py --source /path/to/board3d-copy import /path/to/staunton.png
```

## Provenance

- BERRY (`BRRY` in the sources): `assets/spectrum/chess_pieces_16x16.asm` comes from
  `chess_pieces_16x16_onebit.zip/pieces.png`, the "Chess Pieces 16×16 One-bit"
  atlas by BerryArray.
- SPICY (`SPCY`): `assets/spectrum/piece_sets/spicy/`, "Chess Pieces" by Spicy Game.
- PIXEL (`PIXL`): `assets/spectrum/piece_sets/pixel/`, "Pixel Art Chess Pieces" by Ben Rosen.
- `tools/build_piece_sets.py` converts the SPICY and PIXEL sources.

Upstream links and terms are in `THIRD_PARTY_NOTICES.md`.
