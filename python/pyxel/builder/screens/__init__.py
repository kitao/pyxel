from .image import ImageScreen
from .importer import ImportScreen
from .music import MusicScreen
from .palette import PaletteScreen
from .sound import SoundScreen
from .tilemap import TilemapScreen
from .tone import ToneScreen


def build_screens(app):
    return {
        "palette": PaletteScreen(app),
        "image": ImageScreen(app),
        "tilemap": TilemapScreen(app),
        "tone": ToneScreen(app),
        "sound": SoundScreen(app),
        "music": MusicScreen(app),
        "import": ImportScreen(app),
    }
