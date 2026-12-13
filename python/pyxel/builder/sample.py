# Bundled resources seed the initial unnamed project and the Import list.

from pathlib import Path

import pyxel

ASSETS = Path(pyxel.__file__).parent / "examples" / "assets"
PROJECT = "sample.pyxres"
SOURCES = ("platformer.pyxres", "jump_game.pyxres", "offscreen.pyxres")
NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
DEFAULT_SOUND_SPEED = pyxel.Sound().speed
NOTE_COLOR = 8
TONE_NAMES = {0: "TRIANGLE", 1: "SQUARE", 2: "PULSE", 3: "NOISE"}
LOSS_COLOR = 8  # Data that an action would remove
OK_COLOR = 3
ART = 16  # Slots 16-31 hold the artwork's own copy of colors 0-15
SPARE = 32  # A slot after them, for a color shown apart from the artwork

SUMMARIES = []  # What each source file holds, for Import


# Read a source without letting its banks or companion palette become the
# project. Pyxel.load replaces the selected banks, leaving omitted banks alone.
def summarize(path):
    path = Path(path)
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
    previous = [list(bank) for bank in banks]
    colors = list(pyxel.colors)
    try:
        # Tilemap-only files can refer to an existing image bank number.
        # A serialized image always has positive dimensions. Empty sentinels
        # allow a map-only file to refer to the destination's image banks.
        pyxel.images[:] = [pyxel.Image(0, 0)] * len(previous[0])
        for bank in banks[1:]:
            bank[:] = []
        try:
            pyxel.load(str(path))
        except Exception as err:
            # The native resource loader reports malformed files as Exception.
            raise ValueError(str(err)) from err
        return _source_items(path)
    finally:
        for bank, saved in zip(banks, previous):
            bank[:] = saved
        pyxel.colors[:] = colors


def _source_items(path):
    items = []
    for i, img in enumerate(pyxel.images):
        if img.width and img.height and has_image_data(img):
            divisor = max(1, -(-img.width // 31), -(-img.height // 15))
            thumb = reduced(img.pget, img.width, img.height, divisor)
            items.append(
                {"kind": "IMAGE", "index": i, "count": 1, "thumb": thumb, "data": img}
            )

    for i, tm in enumerate(pyxel.tilemaps):
        if has_tilemap_data(tm):
            src = tm.imgsrc if isinstance(tm.imgsrc, int) else 0
            items.append(
                {
                    "kind": "TILEMAP",
                    "index": i,
                    "count": 1,
                    "needs": f"IMAGE {src}",
                    "imgsrc": src,
                    "data": tm,
                }
            )

    # Group adjacent nonempty sounds. A hole in the file must not erase
    # an unrelated sound at the destination.
    for i, sound in enumerate(pyxel.sounds):
        if not has_sound(sound):
            continue
        if (
            items
            and items[-1]["kind"] == "SOUNDS"
            and items[-1]["index"] + items[-1]["count"] == i
        ):
            items[-1]["data"].append(sound)
            items[-1]["count"] += 1
        else:
            items.append({"kind": "SOUNDS", "index": i, "count": 1, "data": [sound]})

    for i, m in enumerate(pyxel.musics):
        if any(len(seq) for seq in m.seqs):
            ids = sorted({k for seq in m.seqs for k in seq})
            items.append(
                {
                    "kind": "MUSIC",
                    "index": i,
                    "count": 1,
                    "needs": f"SOUNDS {ids[0]}-{ids[-1]}",
                    "data": [list(seq) for seq in m.seqs],
                }
            )

    return {"name": path.name, "path": path, "items": items}


def has_image_data(img):
    return (img.width, img.height) != (pyxel.IMAGE_SIZE,) * 2 or any(
        bytes(img.data_ptr())
    )


def has_tilemap_data(tm):
    return (
        (tm.width, tm.height) != (pyxel.TILEMAP_SIZE,) * 2
        or tm.imgsrc != 0
        or any(bytes(tm.data_ptr()))
    )


def has_sound(sound):
    return bool(
        sound.notes
        or sound.tones
        or sound.volumes
        or sound.effects
        or sound.speed != DEFAULT_SOUND_SPEED
        or sound.total_sec() != 0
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


def ticks(sound):
    seconds = sound.total_sec()
    return float("inf") if seconds is None else seconds * 120


def duration_label(sound):
    seconds = sound.total_sec()
    return "NO FIXED END" if seconds is None else f"{seconds:.1f} SEC"


# The shape of a melody, one short bar per note
def contour(g, sound, x, y, w, h, color=None):
    notes = sound.notes[:]
    if color is None:
        color = NOTE_COLOR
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
        g.rect(x0, py, max(1, x1 - x0), 1, color)


def used_sounds(music=None):
    musics = pyxel.musics if music is None else [pyxel.musics[music]]
    return {k for m in musics for seq in m.seqs for k in seq}


# A w x h picture reduced by d, each block keeping its most common nonzero
# color
def reduced(color, w, h, d, img=None, area=None):
    if img is None:
        img = pyxel.Image((w + d - 1) // d, (h + d - 1) // d)
    left, top, width, height = (0, 0, w, h) if area is None else area
    for y in range(top // d, -(-(top + height) // d)):
        for x in range(left // d, -(-(left + width) // d)):
            counts = {}
            for j in range(min(d, h - y * d)):
                for i in range(min(d, w - x * d)):
                    c = color(x * d + i, y * d + j)
                    if c:
                        counts[c] = counts.get(c, 0) + 1
            img.pset(x, y, max(counts, key=counts.get) if counts else 0)
    return img
