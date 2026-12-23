# Bundled resources seed the initial unnamed project and the Import list.

from pathlib import Path

import pyxel

from .resources import summarize

ASSETS = Path(pyxel.__file__).parent / "examples" / "assets"
PROJECT = "sample.pyxres"
SOURCES = ("platformer.pyxres", "jump_game.pyxres", "offscreen.pyxres")

SUMMARIES = []  # What each source file holds, for Import


def load_sources():
    SUMMARIES[:] = [summarize(ASSETS / name) for name in SOURCES]


def load():
    load_sources()
    # Graphics from the project, sounds and music from platformer.pyxres
    pyxel.load(str(ASSETS / PROJECT))
    pyxel.load(
        str(ASSETS / "platformer.pyxres"), exclude_images=True, exclude_tilemaps=True
    )
