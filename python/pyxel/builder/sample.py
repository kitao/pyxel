# Example data the mock shows, with helpers that summarize and draw it.
# Nothing is written back to the files.

from pathlib import Path

import pyxel

ASSETS = Path(pyxel.__file__).parent / "examples" / "assets"
PROJECT = "sample.pyxres"  # The file the mock pretends to edit
SOURCES = ("platformer.pyxres", "jump_game.pyxres", "offscreen.pyxres")
NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
TONE_COLORS = {0: 3, 1: 2, 2: 8, 3: 4}
TONE_NAMES = {0: "TRIANGLE", 1: "SQUARE", 2: "PULSE", 3: "NOISE"}
FX_NAMES = {
    0: "NONE",
    1: "SLIDE",
    2: "VIBRATO",
    3: "FADEOUT",
    4: "HALF-FADEOUT",
    5: "QUARTER-FADEOUT",
}
LOSS_COLOR = 8  # Data that an action would remove
OK_COLOR = 3
ART = 16  # Slots 16-31 hold the artwork's own copy of colors 0-15
SPARE = 32  # A slot after them, for a color shown apart from the artwork

SUMMARIES = []  # What each source file holds, for Import


# The items of a resource file, with a small picture of each image. This loads
# the file over Pyxel's banks, so it runs before the shown data is loaded.
def summarize(path):
    pyxel.load(str(path))

    items = []
    for i, img in enumerate(pyxel.images):
        if has_pixels(img):
            thumb = pyxel.Image(31, 15)
            for py in range(15):
                for px in range(31):
                    thumb.pset(px, py, img.pget(px * 4, py * 8))
            items.append({"kind": "IMAGE", "index": i, "count": 1, "thumb": thumb})

    for i, tm in enumerate(pyxel.tilemaps):
        if has_tiles(tm):
            src = tm.imgsrc if isinstance(tm.imgsrc, int) else 0
            items.append(
                {
                    "kind": "TILEMAP",
                    "index": i,
                    "count": 1,
                    "needs": f"IMAGE {src}",
                    "imgsrc": src,
                }
            )

    sounds = [i for i, s in enumerate(pyxel.sounds) if s.notes]
    if sounds:
        items.append(
            {"kind": "SOUNDS", "index": sounds[0], "count": sounds[-1] - sounds[0] + 1}
        )

    for i, m in enumerate(pyxel.musics):
        if any(len(seq) for seq in m.seqs):
            ids = sorted({k for seq in m.seqs for k in seq})
            items.append(
                {
                    "kind": "MUSIC",
                    "index": i,
                    "count": 1,
                    "needs": f"SOUNDS {ids[0]}-{ids[-1]}",
                }
            )

    return {"name": path.name, "items": items}


# Whether an image or a tilemap holds anything, judged on a sparse grid
def has_pixels(img):
    return any(
        img.pget(x, y) for y in range(0, img.height, 4) for x in range(0, img.width, 4)
    )


def has_tiles(tm):
    return any(
        tm.pget(x, y) != (0, 0)
        for y in range(0, tm.height, 2)
        for x in range(0, tm.width, 2)
    )


def load():
    SUMMARIES[:] = [summarize(ASSETS / name) for name in SOURCES]

    # Graphics from the project, sounds and music from platformer.pyxres
    pyxel.load(str(ASSETS / PROJECT))
    pyxel.load(
        str(ASSETS / "platformer.pyxres"), exclude_images=True, exclude_tilemaps=True
    )
    prepare_colors()


def prepare_colors():
    pyxel.colors[:] = list(pyxel.colors[:16]) * 2 + [0]


def art_pal(g):
    for i in range(16):
        g.pal(i, ART + i)


def note_name(note):
    return f"{NOTE_NAMES[note % 12]}{note // 12}" if note >= 0 else "REST"


# Shorter attribute lists repeat from the start, as in Sound.set
def expand(values, n, default):
    values = list(values)
    if not values:
        return [default] * n
    return [values[k % len(values)] for k in range(n)]


def steps(sound):
    notes = list(sound.notes)
    n = len(notes)
    return (
        notes,
        expand(sound.tones, n, 0),
        expand(sound.volumes, n, 7),
        expand(sound.effects, n, 0),
    )


def ticks(sound):
    return len(sound.notes) * sound.speed


# The shape of a melody: one short bar per note, in its tone's color
def contour(g, sound, x, y, w, h, color=None):
    notes, tones, _, _ = steps(sound)
    n = len(notes)
    if n == 0:
        return

    pitched = [note for note in notes if note >= 0]
    if not pitched:
        g.hline(x, y + h // 2, w, 13)
        return

    low, high = min(pitched), max(pitched)
    span = max(1, high - low)
    for i, note in enumerate(notes):
        if note < 0:
            continue
        x0, x1 = x + i * w // n, x + (i + 1) * w // n
        py = y + h - 1 - (note - low) * (h - 1) // span
        col = color if color is not None else TONE_COLORS.get(tones[i], 1)
        g.rect(x0, py, max(1, x1 - x0), 1, col)


def used_sounds(music=None):
    musics = pyxel.musics if music is None else [pyxel.musics[music]]
    return {k for m in musics for seq in m.seqs for k in seq}


# A w x h picture reduced by d, each block keeping its most common nonzero
# color
def reduced(color, w, h, d):
    img = pyxel.Image((w + d - 1) // d, (h + d - 1) // d)
    for y in range(img.height):
        for x in range(img.width):
            counts = {}
            for j in range(min(d, h - y * d)):
                for i in range(min(d, w - x * d)):
                    c = color(x * d + i, y * d + j)
                    if c:
                        counts[c] = counts.get(c, 0) + 1
            img.pset(x, y, max(counts, key=counts.get) if counts else 0)
    return img
