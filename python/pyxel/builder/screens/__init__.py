import pyxel

from ..colors import DisplayPalette
from .audio_editing import SoundUsage
from .image import ImageScreen
from .importer import ImportScreen
from .music import MusicScreen
from .palette import PaletteScreen
from .sound import SoundScreen
from .tilemap import TilemapScreen


def build_screens(app, *, demo=False, artwork=None):
    display = DisplayPalette(
        artwork if artwork is not None else list(pyxel.DEFAULT_COLORS)
    )
    usage = SoundUsage()
    screens = {
        "palette": PaletteScreen(app, display),
        "image": ImageScreen(app, display),
        "tilemap": TilemapScreen(app, display, sample_stamps=demo),
        "sound": SoundScreen(app, usage=usage, initial=4 if demo else 0),
        "music": MusicScreen(app, usage=usage),
    }
    image, tilemap = screens["image"], screens["tilemap"]
    screens["import"] = ImportScreen(app, display, tilemap)

    def image_edited(_, target):
        bank, *area = target
        image.overview.update_picture(area)
        tilemap.overview.invalidate_picture(lambda key: key[1] == bank)
        if tilemap.imgsrc() == bank:
            tilemap.invalidate_stamps()
        screens["palette"].usage.clear()

    def tilemap_edited(_, target):
        image.invalidate_tiles(bank_of(target))
        if isinstance(target, int):
            tilemap.overview.invalidate_picture(lambda key: key[0] == target)
        else:
            tilemap.overview.update_picture(target[1:])

    image.bind(edited=image_edited)
    tilemap.bind(edited=tilemap_edited)
    sound, music, importer = screens["sound"], screens["music"], screens["import"]
    sound.partner, music.partner = music, sound
    sound.bind(edited=lambda _, target: music.refresh_length({target[0]}))

    editors = {"IMAGE": image, "TILEMAP": tilemap, "SOUNDS": sound, "MUSIC": music}

    def bank_of(target):
        return target[0] if isinstance(target, tuple) else target

    def imported(importer, edit):
        target = importer.edit_slots(edit)
        origin = screens[edit[0]]
        for kind, screen in editors.items():
            slots = {i for k, i in target if k == kind}
            if not slots:
                continue
            screen.forget_positions(slots)
            # Follow a single destination through import, undo and redo.
            # Keep linked source visits and multi-bank choices intact.
            follow = (
                len(slots) == 1
                and origin is screen
                and app.current in ("import", edit[0])
                and not app.back_stack
            )
            if follow:
                screen.index.value = next(iter(slots))
            if screen.index.value in slots:
                screen.cancel_gesture()
                screen.refresh_bank()
                if screen in (image, tilemap):
                    screen.view.selection = None
                    if follow:
                        screen.reveal_artwork()
            if kind == "IMAGE":
                screens["palette"].usage.clear()
                image.overview.invalidate_picture(slots.__contains__)
                tilemap.overview.invalidate_picture(
                    lambda key, slots=slots: key[1] in slots
                )
                if tilemap.imgsrc() in slots:
                    tilemap.refresh_tiles()
            elif kind == "TILEMAP":
                for slot in slots:
                    image.invalidate_tiles(slot)
                tilemap.overview.invalidate_picture(
                    lambda key, slots=slots: key[0] in slots
                )
            elif kind == "MUSIC" and screen.index.value not in slots:
                usage.refresh()
        # A replacement song already refreshed all its clips and durations.
        sounds = {i for kind, i in target if kind == "SOUNDS"}
        if ("MUSIC", music.index.value) in target:
            music.forget_rests(sounds)
        elif sounds:
            music.refresh_length(sounds)

    importer.bind(edited=imported)
    return screens
