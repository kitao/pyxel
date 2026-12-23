import hashlib
import os
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import copy2, copymode
from tempfile import TemporaryDirectory

import pyxel
from pyxel import pyxel_binding

from .colors import MAX_COLORS
from .resources import has_image_data, has_sound, has_tilemap_data, load_banks


class ResourceChangedError(Exception):
    def __init__(self, path):
        super().__init__(str(path))
        self.path = path


def _resource_digest(path):
    try:
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").digest()
    except FileNotFoundError:
        return None


def _same_file(path, current):
    if current is None:
        return False
    if path == current:
        return True
    try:
        return path.samefile(current)
    except FileNotFoundError:
        return False


class Project:
    def __init__(self, path=None, omitted=()):
        self.saved_resource = None
        self.omitted = set(omitted)
        self.colors = list(pyxel.colors) if path else list(pyxel.DEFAULT_COLORS)
        self.saved_colors = self.colors.copy()
        self.companion = palette_bytes(path) if path else None

    def writes_palette(self, path, current):
        if self.colors != self.saved_colors:
            return True
        # Leave an unchanged palette to the external palette editor, including
        # when Save As names the same companion through a different path.
        companion = path.with_suffix(".pyxpal")
        if current and _same_file(companion, current.with_suffix(".pyxpal")):
            return False
        return (
            self.companion is not None
            or companion.exists()
            or self.colors != list(pyxel.DEFAULT_COLORS)
        )

    def overwrite_targets(self, path, current):
        paths = [path]
        if self.writes_palette(path, current):
            paths.append(path.with_suffix(".pyxpal"))
        return {p: (p.resolve(), _resource_digest(p)) for p in paths if p.is_file()}

    def conflict(self, path, current):
        if _same_file(path, current) and _resource_digest(path) != self.saved_resource:
            return path
        companion = path.with_suffix(".pyxpal")
        if (
            current
            and self.colors != self.saved_colors
            and _same_file(companion, current.with_suffix(".pyxpal"))
            and palette_bytes(path) != self.companion
        ):
            return companion
        return None


def palette_bytes(path):
    try:
        return path.with_suffix(".pyxpal").read_bytes()
    except FileNotFoundError:
        return None


@contextmanager
def open_project(path, *, create=False):
    digest = _resource_digest(path) if path else None
    new = create and digest is None
    with load_banks(None if new else path):
        if new:
            try:
                pyxel.load_pal(str(path))
            except Exception as err:
                raise ValueError(str(err)) from err
        omitted = set()
        if not pyxel.images[0].width:
            omitted.add("image")
            pyxel.images[:] = [
                pyxel.Image(pyxel.IMAGE_SIZE, pyxel.IMAGE_SIZE)
                for _ in range(pyxel.NUM_IMAGES)
            ]
        if not pyxel.tilemaps:
            omitted.add("tilemap")
            pyxel.tilemaps[:] = [
                pyxel.Tilemap(pyxel.TILEMAP_SIZE, pyxel.TILEMAP_SIZE, 0)
                for _ in range(pyxel.NUM_TILEMAPS)
            ]
        if not pyxel.sounds:
            omitted.add("sound")
            pyxel.sounds[:] = [pyxel.Sound() for _ in range(pyxel.NUM_SOUNDS)]
        if not pyxel.musics:
            omitted.add("music")
            pyxel.musics[:] = [pyxel.Music() for _ in range(pyxel.NUM_MUSICS)]
        project = Project(path, omitted if path and not new else ())
        project.saved_resource = digest
        if not 1 <= len(project.colors) <= MAX_COLORS:
            raise ValueError(f"PALETTE MUST HAVE 1 TO {MAX_COLORS} COLORS")
        yield project


def save_project(path, project, *, current):
    companion = path.with_suffix(".pyxpal")
    palette = project.colors
    targets = project.overwrite_targets(path, current) if path != current else None
    write_palette = project.writes_palette(path, current)
    # Once a section has been written, clearing it must write an empty bank.
    omitted = project.omitted.copy()
    for name, bank, used in (
        ("image", pyxel.images, has_image_data),
        ("tilemap", pyxel.tilemaps, has_tilemap_data),
        ("sound", pyxel.sounds, has_sound),
        ("music", pyxel.musics, lambda music: any(music.seqs)),
    ):
        if name in omitted and any(map(used, bank)):
            omitted.remove(name)

    # Replace each file where it really is, so that a link keeps its target
    resource_target = path.resolve()
    palette_target = companion.resolve()
    if resource_target == palette_target:
        raise ValueError("RESOURCE AND PALETTE SHARE A DESTINATION")
    for target in (resource_target, palette_target if write_palette else None):
        if target is not None and target.exists() and not os.access(target, os.W_OK):
            raise PermissionError(f"FILE IS READ-ONLY: {target.name}")

    # The native writer truncates the destination. Finish serialization and
    # stage both files beside their targets before replacing either one.
    with ExitStack() as stack:

        def staged(target):
            try:
                directory = stack.enter_context(TemporaryDirectory(dir=target.parent))
            except OSError as err:
                # Name the folder, not the temporary entry it refused.
                reason = (err.strerror or "CANNOT WRITE").upper()
                raise type(err)(f"{reason}: {target.parent}") from err
            return Path(directory) / target.name

        resource = staged(resource_target)
        pyxel_binding._write_resource(
            str(resource),
            exclude_images="image" in omitted,
            exclude_tilemaps="tilemap" in omitted,
            exclude_sounds="sound" in omitted,
            exclude_musics="music" in omitted,
        )
        digest = _resource_digest(resource)
        if resource_target.is_file():
            copymode(resource_target, resource)
        old = None
        if write_palette:
            staged_palette = staged(palette_target)
            data = "".join(f"{color:06x}\n" for color in palette).encode("ascii")
            staged_palette.write_bytes(data)
            if palette_target.exists():
                old = staged_palette.with_name("previous-palette")
                copy2(palette_target, old)
                copymode(palette_target, staged_palette)

        # Serialization can take long enough for another writer to intervene.
        if conflict := project.conflict(path, current):
            raise ResourceChangedError(conflict)
        if targets is not None:
            latest = project.overwrite_targets(path, current)
            for dest in (path, companion):
                if targets.get(dest) != latest.get(dest):
                    raise ResourceChangedError(dest)
        if write_palette:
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
        if companion.is_file():
            window._savePyxelFile(str(companion))
    project.saved_resource = digest
    project.omitted = omitted
    project.saved_colors = palette.copy()
    if write_palette:
        project.companion = data
