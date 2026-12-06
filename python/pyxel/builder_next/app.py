"""Mock of Pyxel Builder built on the widget tree: the screens respond to
input, but editing, saving, and history are not implemented."""

import os

import pyxel

from . import sample
from .parts.chrome import StatusBar, TopBar
from .parts.icons import ICONS
from .screens.common import FPS, THEME
from .ui import Widget
from .ui.input import HostInput

WIDTH, HEIGHT = 480, 360
GRAPHICS = ("palette", "image", "tilemap")
AUDIO = ("tone", "sound", "music")
TAB_HINTS = {
    "palette": "PALETTE: THE COLORS THEMSELVES (ADV)",
    "image": "IMAGE: PIXELS OF AN IMAGE",
    "tilemap": "TILEMAP: TILES PLACED FROM AN IMAGE",
    "tone": "TONE: WAVEFORMS (ADV)",
    "sound": "SOUND: NOTES OF ONE SOUND",
    "music": "MUSIC: SOUNDS ARRANGED ON CHANNELS",
}
SCREEN_CORNER = (4, 2, 1, 1)  # pixels cut from each row of the window's corners


class App(Widget):
    def __init__(self, *, headless=False):
        pyxel.init(
            WIDTH,
            HEIGHT,
            title=f"Pyxel Builder - {sample.PROJECT}",
            fps=FPS,
            quit_key=pyxel.KEY_NONE,
            headless=headless,
        )
        sample.load()
        super().__init__(width=WIDTH, height=HEIGHT, theme=THEME)
        self.adv = False
        self.back_stack = []
        self.top = self.add_child(TopBar(self.tab_groups(), width=WIDTH))
        self.status_bar = self.add_child(StatusBar(self.status_text))
        self.screens = {}
        self.current = None
        from .screens import build_screens

        for name, screen in build_screens(self).items():
            screen.visible = False
            self.screens[name] = self.add_child(screen)
        self._wire_top_bar()
        self.switch("image")

    # Navigation

    def tab_groups(self):
        groups = (GRAPHICS, AUDIO) if self.adv else (GRAPHICS[1:], AUDIO[1:])
        return [
            [(name, ICONS["tab_" + name], TAB_HINTS[name]) for name in group]
            for group in groups
        ]

    def switch(self, name):
        if name != self.current:
            pyxel.stop()
        for key, screen in self.screens.items():
            screen.visible = key == name
        self.current = name
        self.top.tabs.value = name if name in TAB_HINTS else None

    def go_back_from_import(self):
        self.switch(getattr(self, "before_import", "image"))

    def jump(self, name, back_label):
        """Open a source on another screen; Back returns to this place."""
        self.back_stack.append((back_label, self.current))
        self.switch(name)
        self._show_back()

    def go_back(self):
        if self.back_stack:
            _, name = self.back_stack.pop()
            self.switch(name)
        self._show_back()

    def _show_back(self):
        back = self.top.back
        back.visible = bool(self.back_stack)
        if self.back_stack:
            back.text = self.back_stack[-1][0]
            back.hint = f"BACK TO {self.back_stack[-1][0]}"

    def set_adv(self, adv):
        self.adv = adv
        self.top.tabs.set_tabs(self.tab_groups())
        for screen in self.screens.values():
            screen.adv = adv
        if not adv and self.current in ("palette", "tone"):
            self.switch("image" if self.current == "palette" else "sound")
        else:
            self.top.tabs.value = self.current
        self.top.save.items = [("saveas", "SAVE AS...")] + (
            [("counts", "COUNTS...")] if adv else []
        )
        self.show_message(
            "ADVANCED ON: PALETTE, TONE, AND CHANGES TO SIZES AND COUNTS"
            if adv
            else "ADVANCED OFF"
        )

    def _wire_top_bar(self):
        top = self.top
        recent = [(f"recent{k}", name) for k, name in enumerate(sample.SOURCES)]
        top.open.items = [("new", "NEW"), *recent, ("import", "IMPORT...")]
        top.open.bind(click=lambda _: self.not_in_mock("OPEN"))
        top.open.bind(select=lambda _, value: self._open_menu(value))
        top.save.items = [("saveas", "SAVE AS...")]
        top.save.bind(click=lambda _: self.not_in_mock("SAVE"))
        top.save.bind(select=lambda _, value: self._save_menu(value))
        top.undo.bind(click=lambda _: self.not_in_mock("UNDO"))
        top.redo.bind(click=lambda _: self.not_in_mock("REDO"))
        top.tabs.bind(value=lambda _, name: name and self.switch(name))
        top.adv.bind(value=lambda _, adv: self.set_adv(adv))
        top.back.bind(click=lambda _: self.go_back())

    def _open_menu(self, value):
        if value == "import":
            if self.current != "import":
                self.before_import = self.current
            self.switch("import")
        else:
            self.not_in_mock("NEW" if value == "new" else "OPEN")

    def _save_menu(self, value):
        if value == "counts":
            self.open_counts()
        else:
            self.not_in_mock("SAVE AS")

    def open_counts(self):
        from .screens.dialogs import CountsDialog

        CountsDialog(self).open(self)

    def open_resize(self, screen):
        from .screens.dialogs import ResizeDialog

        ResizeDialog(screen).open(self)

    def not_in_mock(self, what):
        self.show_message(f"{what}: NOT PART OF THIS MOCK")

    def status_text(self):
        screen = self.screens.get(self.current)
        return screen.status() if screen else ""

    # Layout and frame

    def layout(self):
        theme = self.theme
        m = theme.panel_gap
        top = self.top
        top.x = top.y = 0
        top.width, top.height = self.width, top.measure()[1]
        y0 = top.height + m
        status_y = self.height - (2 * 4 + theme.text_height)  # line, air, text, air
        bar = self.status_bar
        bar.x, bar.y, bar.width, bar.height = (
            0,
            status_y,
            self.width,
            self.height - status_y,
        )
        for screen in self.screens.values():
            screen.x, screen.y = m, y0
            screen.width, screen.height = self.width - 2 * m, status_y - m - y0

    def on_key_down(self, e):
        if e.control:
            actions = {
                pyxel.KEY_Z: "REDO" if e.shift else "UNDO",
                pyxel.KEY_Y: "REDO",
                pyxel.KEY_S: "SAVE",
                pyxel.KEY_O: "OPEN",
            }
            if e.key in actions:
                self.not_in_mock(actions[e.key])
                return True
        if e.alt and e.key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT):
            order = [name for group in self.tab_groups() for name, _, _ in group]
            k = order.index(self.current) if self.current in order else 0
            step = 1 if e.key == pyxel.KEY_RIGHT else -1
            self.switch(order[(k + step) % len(order)])
            return True
        return False

    def on_draw(self, g):
        g.cls(self.theme.desktop)

    def on_draw_over(self, g):
        for j, k in enumerate(SCREEN_CORNER):
            for x0, x1 in ((0, k), (self.width - k, self.width)):
                for y in (j, self.height - 1 - j):
                    g.line(x0, y, x1 - 1, y, 0)

    # Running

    def run(self):
        self.input = HostInput()
        pyxel.run(self.frame, lambda: None)

    def frame(self):
        self.update(self.input.read())
        self.draw()
        limit = os.environ.get("MOCK_FRAMES")
        if limit and pyxel.frame_count >= int(limit):
            pyxel.quit()
