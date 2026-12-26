"""Hand-pixelled Staunton reliefs, independently drawn at both board depths.

O: dark keyline; E: ebony edge; H: softbox; W: body; S: shadow; R: reflected lip.
Black pieces retain H/R and the selected E contour; their W mass is dark wood.
"""

from PIL import Image


FAR_FOOT = (
    "..OOHHWSSEO..",
    ".OHHWWWWWSSE.",
    "OHWWWWWWWWSSE",
    "OHHWWSSSSRRSE",
    ".OSHHHHHRRSE.",
    "..OSSRRRSSE..",
)

NEAR_FOOT = (
    "..OOHHWWWSSEO..",
    ".OHHWWWWWWWSSE.",
    "OHWWWWWWWWWWSSE",
    "OHHWWWSSSSSRRSE",
    ".OSHHHHHHHRRSE.",
    "..OSSSRRRRSSE..",
)

PATTERNS = {
    (False, "P"): (
        "...OHHHE...",
        "..OHWWWRE..",
        ".OHWWWWSSE.",
        ".OHWWWSSRE.",
        "..OHWSSRE..",
        "...OSRRE...",
        "..OHHWWRE..",
        "...OSRRE...",
        "...OHWSE...",
        "..OHWWSSE..",
        ".OHHWWWSSE.",
        "OHWWWWWWSSE",
        "OHHWSSSRRSE",
        ".OSHHHRRSE.",
        "..OSRRSSE..",
    ),
    (False, "N"): (
        "....OO.OO....",
        "...OHWEHE....",
        "...OHWWSSEO..",
        "..OHWHHWWSSE.",
        "..OHHSHWWSSE.",
        ".OHWWWWWWSSE.",
        "OHWWWWWWWSSE.",
        "OHWWSSEWSSRE.",
        ".OHHEO.OHSRE.",
        "..OO...OHSRE.",
        "......OHWSRE.",
        ".....OHWWSRE.",
        "....OHWWWSSE.",
        "...OHWWWWSSE.",
    ) + FAR_FOOT,
    (False, "B"): (
        ".....OO......",
        "....OHWE.....",
        "...OHWWSE....",
        "..OHWSSE.....",
        "..OHSE.OO....",
        ".OHWE.OHWE...",
        ".OHWWEWSSE...",
        "..OHWWWSSE...",
        "...OHHWWE....",
        "..OHHHWWSSE..",
        "...OHWWSSE...",
        "....OHWSE....",
        "....OHWSE....",
        "...OHWWSSE...",
    ) + FAR_FOOT,
    (False, "R"): (
        ".OHE.OHE.OHE.",
        ".OHE.OHE.OHE.",
        ".OHWEWWWEWSE.",
        "..OHHHHHWSE..",
        "..OWWWWWSSE..",
        "...OHWWSSE...",
        "...OHWWSSE...",
        "...OHWWSSE...",
        "...OHWWSSE...",
        "..OHWWWWSSE..",
    ) + FAR_FOOT,
    (False, "Q"): (
        "......H......",
        ".H...OHE...H.",
        ".OHE.OHWE.OHE",
        ".OHWEHWWSEWHE",
        "..OHWWWWWSSE.",
        "..OHHHHHWWE..",
        "..OWWWWWSSE..",
        "...OHWWSSE...",
        "....OHWSE....",
        "....OHWSE....",
        "....OHWSE....",
        "...OHWWSSE...",
        "..OHWWWWSSE..",
    ) + FAR_FOOT,
    (False, "K"): (
        ".....OHE.....",
        ".....OHE.....",
        "...OHHHHHE...",
        "...OWWWWRE...",
        ".....OHE.....",
        "...OOHHWEO...",
        "..OHWWWWSSE..",
        "..OHWWWWSSE..",
        "...OHHWWEO...",
        "..OHHHWWSSE..",
        "...OHWWSSE...",
        "....OHWSE....",
        "....OHWSE....",
        "...OHWWSSE...",
        "..OHWWWWSSE..",
    ) + FAR_FOOT,
    (True, "P"): (
        "....OHHHE....",
        "...OHWWWRE...",
        "..OHWWWWSSE..",
        "..OHWWWSSRE..",
        "...OHWSSRE...",
        "....OSRRE....",
        "...OHHHWWE...",
        "...OSHHRRE...",
        "....OHWSE....",
        "....OHWSE....",
        "...OHWWSSE...",
        "..OHWWWWSSE..",
        ".OHHWWWWWSSE.",
        "OHWWWWWWWWSSE",
        "OHHWWSSSSRRSE",
        ".OSHHHHHRRSE.",
        "..OSSRRRSSE..",
    ),
    (True, "N"): (
        ".....OO.OO.....",
        "....OHWEHE.....",
        "....OHWWWSEO...",
        "...OHWHHWWSSE..",
        "...OHHSHWWSSE..",
        "..OHWWWWWWSSE..",
        ".OHWWWWWWWSSE..",
        "OHWSWWWSSSSRE..",
        "OHWWSSEOWSSRE..",
        ".OHHHE.OHWSRE..",
        "..OOO..OHWSRE..",
        ".......OHWSRE..",
        "......OHWWSRE..",
        ".....OHWWWSRE..",
        "....OHWWWWSSE..",
        "...OHWWWWWSSE..",
    ) + NEAR_FOOT,
    (True, "B"): (
        "......OO.......",
        ".....OHWE......",
        "....OHWWWE.....",
        "...OHWWWWE.....",
        "..OHHWWE.OO....",
        "..OHWWE.OHWE...",
        "..OHWE.OHWWE...",
        "..OHWWWWWSSE...",
        "...OHWWWSSE....",
        "....OHHWWE.....",
        "...OHHHWWSSE...",
        "....OHWWSSE....",
        ".....OHWSE.....",
        ".....OHWSE.....",
        "....OHWWSSE....",
        "...OHWWWWSSE...",
    ) + NEAR_FOOT,
    (True, "R"): (
        ".OHHE.OHE.OHHE.",
        ".OHWE.OHE.OHWE.",
        ".OHWE.OHE.OHWE.",
        ".OHWWEWWWEWSSE.",
        "..OHHHHHHHWSE..",
        "..OWWWWWWWSSE..",
        "...OHWWWWSSE...",
        "...OHWWWWSSE...",
        "....OHWWSSE....",
        "....OHWWSSE....",
        "....OHWWSSE....",
        "...OHWWWWSSE...",
    ) + NEAR_FOOT,
    (True, "Q"): (
        ".......H.......",
        "......OHE......",
        "..H...OHWE..H..",
        ".OHE..OHWE.OHE.",
        ".OHWE.OHWE.OHE.",
        ".OHWWEHWWSEHWE.",
        "..OHWWWWWWSSE..",
        "..OHWWWWWWSSE..",
        "...OHHHHHWWE...",
        "...OWWWWWSSE...",
        "....OHWWSSE....",
        ".....OHWSE.....",
        ".....OHWSE.....",
        ".....OHWSE.....",
        "....OHWWSSE....",
        "...OHWWWWSSE...",
    ) + NEAR_FOOT,
    (True, "K"): (
        "......OHE......",
        "......OHE......",
        "....OHHHHHE....",
        "....OWWWWRE....",
        "......OHE......",
        ".....OOHEO.....",
        "...OOHHWWWEO...",
        "..OHWWWWWWSSE..",
        "..OHWWWWWWSSE..",
        "...OHWWWWSSE...",
        "....OHHWWEO....",
        "...OHHHWWSSE...",
        "....OHWWSSE....",
        ".....OHWSE.....",
        ".....OHWSE.....",
        ".....OHWSE.....",
        "....OHWWSSE....",
        "...OHWWWWSSE...",
    ) + NEAR_FOOT,
}


def sprite(kind, near, white):
    rows = PATTERNS[bool(near), kind]
    image = Image.new("RGBA", (max(map(len, rows)), len(rows)))
    bayer = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
    for y, row in enumerate(rows):
        left, right = len(row) - len(row.lstrip(".")), len(row.rstrip(".")) - 1
        for x, tone in enumerate(row):
            if tone == ".":
                continue
            across = (x - left) / max(1, right - left)
            d = bayer[y % 4][x % 4]
            lit = tone in "HR" or (tone == "E" and not white)
            if tone == "W":
                if white:
                    lit = across < .50 or d < (14 if across < .64 else 9)
                else:
                    lit = y < len(rows) - 4 and .18 <= across <= .46 and d < 6
            elif tone == "S" and across >= .63:
                lit = d < (7 if white else 2)
            value = 255 if lit else 0
            image.putpixel((x, y), (value, value, value, 255))
    if white:
        return image
    # Separate the reflected edge of ebony from floor dots and the piece
    # behind it. A capped horizontal guard fits the kernel's 16-bit mask.
    width = min(16, image.width + 2)
    dx = width // 2 - image.width // 2
    guarded = Image.new("RGBA", (width, image.height + 1))
    mask = image.getchannel("A")
    for left, top in ((dx-1, 1), (dx+1, 1), (dx, 0), (dx, 2)):
        guarded.paste((0, 0, 0, 255), (left, top, left+image.width, top+image.height), mask)
    guarded.paste(image, (dx, 1), mask)
    return guarded
