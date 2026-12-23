from functools import lru_cache

import pyxel

# Patterns the widgets draw, in the encoding of Painter.icon
_CHEVRON = [
    "....#....",
    "...#.#...",
    "..#...#..",
    ".#.....#.",
    "#.......#",
]
ICONS = {"chev_up": _CHEVRON, "chev_down": _CHEVRON[::-1]}

# Cursor patterns use palette indices, with 0 transparent and (0, 0) the tip.
CURSORS = {
    "arrow": [
        "11111100",
        "17776100",
        "17761000",
        "17676100",
        "16167610",
        "11016761",
        "00001610",
        "00000100",
    ],
    "ibeam": [
        "77077000",
        "11711000",
        "07170000",
        "07170000",
        "07170000",
        "07170000",
        "11711000",
        "77077000",
    ],
    "hand": [
        "00000000",
        "00000000",
        "00000100",
        "00001711",
        "00011771",
        "00177771",
        "00017710",
        "00001100",
    ],
    "grab": [
        "00000000",
        "00000000",
        "00000000",
        "00010100",
        "00171710",
        "01777771",
        "00177710",
        "00011100",
    ],
}


@lru_cache(maxsize=32)
def cursor_image(name):
    rows = CURSORS[name]
    image = pyxel.Image(len(rows[0]), len(rows))
    image.set(0, 0, rows)
    return image


def draw_cursor(target, name, x, y):
    image = cursor_image(name)
    target.blt(x, y, image, 0, 0, image.width, image.height, 0)
