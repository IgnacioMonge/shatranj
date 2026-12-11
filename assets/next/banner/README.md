# Next header

`next-badge.png` is the unmodified crop `(468, 0, 512, 16)` from
SpecTalkZX's `release/next_banner/banner_512x16.png` at revision `7353cad`.
The Next NEX packs its 44×16 pixels into 4bpp tiles with the original
RGB333 colors. Black is transparent.

`shatranj-bevel.png` is the native 128×16 RGBA raster from
`drawLogo(context, "bevel")` in the approved `logo-shatranj.html` mockup.
Each pair of identical canvas scanlines becomes one native row. Black in
the demo is transparent in the resource. The four RGB333 grays and the
empty first and last rows are part of the artwork.

Both images use the same 640×256 tilemap, leaving the ULA version,
platform text and separator visible.
