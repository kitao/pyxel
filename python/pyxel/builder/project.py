import os
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import copy2, copymode
from tempfile import TemporaryDirectory

import pyxel
from pyxel import pyxel_binding


def tone_values():
    return [
        (tone.mode, tone.sample_bits, tuple(tone.wavetable), tone.gain)
        for tone in pyxel.tones
    ]


# Start from fresh banks: a .pyxres with an omitted section inherits its
# runtime bank, and a file without a companion palette inherits the colors.
@contextmanager
def open_project(path):
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
    previous = [list(bank) for bank in banks]
    colors = list(pyxel.colors)
    try:
        pyxel.images[:] = [
            pyxel.Image(pyxel.IMAGE_SIZE, pyxel.IMAGE_SIZE)
            for _ in range(pyxel.NUM_IMAGES)
        ]
        pyxel.tilemaps[:] = [
            pyxel.Tilemap(pyxel.TILEMAP_SIZE, pyxel.TILEMAP_SIZE, 0)
            for _ in range(pyxel.NUM_TILEMAPS)
        ]
        pyxel.sounds[:] = [pyxel.Sound() for _ in range(pyxel.NUM_SOUNDS)]
        pyxel.musics[:] = [pyxel.Music() for _ in range(pyxel.NUM_MUSICS)]
        pyxel.colors[:] = pyxel.DEFAULT_COLORS
        if path is not None:
            pyxel.load(str(path))
        palette = list(pyxel.colors)
        if len(palette) > 16 or any(
            max(bytes(img.data_ptr()), default=0) > 15 for img in pyxel.images
        ):
            raise ValueError(
                "THIS PROJECT USES COLORS OUTSIDE THE BUILDER'S 16-COLOR PALETTE"
            )
        # Drawing and the palette editor always have 16 artwork slots.
        artwork = palette + [palette[-1]] * (16 - len(palette))
        pyxel.colors[:] = [*pyxel.DEFAULT_COLORS, *artwork, 0]
        yield palette
    except Exception:
        for bank, old in zip(banks, previous):
            bank[:] = old
        pyxel.colors[:] = colors
        raise


def save_project(path, colors, original_palette, *, with_palette=False):
    palette = list(colors)
    # Retain a short source palette unless the user edits a padded slot.
    while len(palette) > len(original_palette) and palette[-1] == palette[-2]:
        palette.pop()
    companion = path.with_suffix(".pyxpal")
    write_palette = (
        with_palette or companion.exists() or palette != list(pyxel.DEFAULT_COLORS)
    )
    # Replace each file where it really is, so that a link keeps its target
    resource_target = path.resolve()
    palette_target = companion.resolve() if write_palette else None
    for target in (resource_target, palette_target):
        if target is not None and target.exists() and not os.access(target, os.W_OK):
            raise PermissionError(f"{target.name} is read-only")

    # The native writer truncates the destination. Finish serialization and
    # stage both files beside their targets before replacing either one.
    with ExitStack() as stack:

        def staged(target):
            directory = stack.enter_context(TemporaryDirectory(dir=target.parent))
            return Path(directory) / target.name

        resource = staged(resource_target)
        pyxel_binding._write_resource(str(resource))
        if resource_target.is_file():
            copymode(resource_target, resource)
        old = None
        if write_palette:
            staged_palette = staged(palette_target)
            staged_palette.write_text(
                "".join(f"{color:06x}\n" for color in palette), encoding="ascii"
            )
            if palette_target.exists():
                old = staged_palette.with_name("previous-palette")
                copy2(palette_target, old)
                copymode(palette_target, staged_palette)
            staged_palette.replace(palette_target)
        try:
            resource.replace(resource_target)
        except OSError:
            if old is not None:
                old.replace(palette_target)
            elif write_palette:
                palette_target.unlink()
            raise
    if sys.platform == "emscripten":
        from js import window

        window._savePyxelFile(str(path))
        if write_palette:
            window._savePyxelFile(str(companion))
