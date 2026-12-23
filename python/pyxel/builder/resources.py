# Read Pyxel resources without inheriting unrelated banks from the open project.

from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from struct import iter_unpack

import pyxel

from .canvas import reduced

DEFAULT_SOUND_SPEED = pyxel.Sound().speed


# pyxel.load leaves omitted banks alone. Empty images with no dimensions
# distinguish a missing section from an authored blank image and let a
# tilemap-only file refer to existing image numbers.
@contextmanager
def load_banks(path, *, preview=False):
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
    previous = [list(bank) for bank in banks]
    colors = list(pyxel.colors)
    keep = False
    try:
        count = len(previous[0]) if preview else pyxel.NUM_IMAGES
        pyxel.images[:] = [pyxel.Image(0, 0)] * count
        for bank in banks[1:]:
            bank[:] = []
        pyxel.colors[:] = pyxel.DEFAULT_COLORS
        if path is not None:
            try:
                pyxel.load(str(path))
            except Exception as err:
                # The native resource loader reports malformed files as Exception.
                raise ValueError(str(err)) from err
        yield
        keep = not preview
    finally:
        if not keep:
            for bank, saved in zip(banks, previous):
                bank[:] = saved
            pyxel.colors[:] = colors


def summarize(path):
    with load_banks(path, preview=True):
        return _source_items(Path(path))


def artwork_bounds(source, pixels):
    # Trim only whole cells. Each tile is two unsigned 16-bit coordinates.
    stride = 4 if isinstance(source, pyxel.Tilemap) else 1
    pitch = source.width * stride
    pixels = memoryview(pixels).cast("B")
    left, top, right, bottom = pitch, source.height, 0, 0
    for y in range(source.height):
        row = bytes(pixels[y * pitch : (y + 1) * pitch])
        end = len(row.rstrip(b"\0"))
        if end:
            left = min(left, pitch - len(row.lstrip(b"\0")))
            right = max(right, end)
            top, bottom = min(top, y), y + 1
    if not right:
        return 0, 0, 0, 0
    return left // stride, top, -(-right // stride), bottom


def image_thumbnail(img, pixels):
    # Keep small sprites at 1x with their surroundings, including artwork
    # against a bank edge.
    w, h = img.width, img.height
    left, top, right, bottom = artwork_bounds(img, pixels)
    width = min(w, max(31, right - left))
    height = min(h, max(15, bottom - top))
    x = max(0, min(w - width, (left + right - width) // 2))
    y = max(0, min(h - height, (top + bottom - height) // 2))
    divisor = max(-(-width // 31), -(-height // 15))
    return reduced(lambda u, v: img.pget(x + u, y + v), width, height, divisor)


def _source_items(path):
    items = []
    for i, img in enumerate(pyxel.images):
        if img.width and img.height and has_image_data(img):
            pixels = bytes(img.data_ptr())
            items.append(
                {
                    "kind": "IMAGE",
                    "index": i,
                    "count": 1,
                    "thumb": image_thumbnail(img, pixels),
                    "data": img,
                    "indices": set(pixels),
                }
            )

    for i, tm in enumerate(pyxel.tilemaps):
        if has_tilemap_data(tm):
            src = tm.imgsrc if isinstance(tm.imgsrc, int) else 0
            items.append(
                {
                    "kind": "TILEMAP",
                    "index": i,
                    "count": 1,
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
                    "sounds": ids,
                    "data": [list(seq) for seq in m.seqs],
                }
            )

    return {
        "name": path.name,
        "path": path,
        "items": items,
        "colors": list(pyxel.colors),
    }


def is_blank(resource):
    data = bytes(resource.data_ptr())
    return data == bytes(len(data))


def has_image_data(img):
    return (img.width, img.height) != (pyxel.IMAGE_SIZE,) * 2 or not is_blank(img)


def has_tilemap_data(tm):
    return (
        (tm.width, tm.height) != (pyxel.TILEMAP_SIZE,) * 2
        or tm.imgsrc != 0
        or not is_blank(tm)
    )


def tile_counts(tm):
    # Each cell stores two native unsigned 16-bit coordinates.
    data = bytes(tm.data_ptr())
    if not data.strip(b"\0"):
        return Counter({(0, 0): tm.width * tm.height})
    return Counter(iter_unpack("HH", data))


def clipped_tile_mask(tm, image):
    # A TMX layer supplies whole tiles. Mark them once per destination so
    # dragging a crop only has to count the marked bytes in its rows.
    cols, rows = image.width // 8, image.height // 8
    return bytes(x >= cols or y >= rows for x, y in iter_unpack("HH", tm.data_ptr()))


def tile_clipped(x, y, size, original=None):
    # A partial tile at the original image edge only loses artwork if
    # the new edge cuts further into the tile.
    w, h = size
    u, v = x * 8, y * 8
    if original is None:
        return u + 8 > w or v + 8 > h
    ow, oh = original
    return u < ow and v < oh and (min(u + 8, ow) > w or min(v + 8, oh) > h)


def clipped_cells(counts, image, original=None):
    size = image.width, image.height
    return sum(n for (x, y), n in counts.items() if tile_clipped(x, y, size, original))


def has_sound(sound):
    return bool(
        sound.notes
        or sound.tones
        or sound.volumes
        or sound.effects
        or sound.speed != DEFAULT_SOUND_SPEED
        or sound.total_sec() != 0
    )


def used_sounds(music=None):
    musics = pyxel.musics if music is None else [pyxel.musics[music]]
    return {k for m in musics for seq in m.seqs for k in seq}
