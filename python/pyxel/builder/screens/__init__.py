from .image import ImageScreen
from .importer import ImportScreen
from .music import MusicScreen
from .palette import PaletteScreen
from .sound import SoundScreen
from .tilemap import TilemapScreen
from .tone import ToneScreen


def build_screens(app, *, demo=False):
    screens = {
        "palette": PaletteScreen(app),
        "image": ImageScreen(app),
        "tilemap": TilemapScreen(app, sample_stamps=demo),
        "tone": ToneScreen(app),
        "sound": SoundScreen(app, initial=4 if demo else 0),
        "music": MusicScreen(app),
        "import": ImportScreen(app),
    }
    image, tilemap = screens["image"], screens["tilemap"]

    def image_edited(_, target):
        bank, *area = target
        image.overview.update_picture(area)
        tilemap.overview.invalidate_picture(lambda key: key[1] == bank)
        screens["palette"].usage.clear()

    def tilemap_edited(_, target):
        if isinstance(target, int):
            tilemap.overview.invalidate_picture(lambda key: key[0] == target)
        else:
            tilemap.overview.update_picture(target[1:])

    image.bind(edited=image_edited)
    tilemap.bind(edited=tilemap_edited)
    sound, music, importer = screens["sound"], screens["music"], screens["import"]
    if demo:
        if sound.step_count() > 15:
            sound.roll.selection = (8, 15)
        if len(music.lanes) > 1 and len(music.clips(1)) > 3:
            music.lanes[1].selection = (3, 3)
            music.lanes[1].caret = 3
    sound.bind(edited=lambda *_: music.refresh_length())
    music.bind(edited=lambda *_: sound.refresh_usage())

    editors = {"IMAGE": image, "TILEMAP": tilemap, "SOUNDS": sound, "MUSIC": music}

    def bank_of(target):
        return target[0] if isinstance(target, tuple) else target

    def imported(_, target):
        for kind, screen in editors.items():
            slots = {i for k, i in target if k == kind}
            if not slots:
                continue
            screen.discard_edits(lambda target, slots=slots: bank_of(target) in slots)
            if screen.index.value in slots:
                screen.cancel_gesture()
                screen.refresh_bank()
                if screen in (image, tilemap):
                    screen.view.selection = None
            if kind == "IMAGE":
                screens["palette"].usage.clear()
                image.overview.invalidate_picture(slots.__contains__)
                tilemap.overview.invalidate_picture(
                    lambda key, slots=slots: key[1] in slots
                )
                if tilemap.imgsrc() in slots:
                    tilemap.refresh_tiles()
            elif kind == "TILEMAP":
                tilemap.overview.invalidate_picture(
                    lambda key, slots=slots: key[0] in slots
                )
            elif kind == "SOUNDS":
                music.refresh_length()
            else:
                sound.refresh_usage()

    for kind, screen in editors.items():
        screen.bind(
            edited=lambda _, target, kind=kind: importer.edited_bank(
                kind, bank_of(target)
            )
        )
    importer.bind(edited=imported)
    return screens
