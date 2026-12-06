# Mock of Pyxel Builder built on the widget tree: the screens respond to input,
# but only palette colors change, in memory, and saving and history are not
# implemented.

import pyxel

from . import sample
from .parts.chrome import StatusBar, TopBar
from .parts.icons import ICONS
from .screens import build_screens
from .screens.common import FPS, THEME
from .screens.dialogs import CountsDialog, ResizeDialog
from .ui import Widget

WIDTH, HEIGHT = 480, 360
GRAPHICS = ("palette", "image", "tilemap")
AUDIO = ("tone", "sound", "music")
ADVANCED_PEERS = {"palette": "image", "tone": "sound"}  # Shown when Advanced is off
TAB_HINTS = {
    "palette": "PALETTE: THE COLORS THEMSELVES (ADV)",
    "image": "IMAGE: PIXELS OF AN IMAGE",
    "tilemap": "TILEMAP: TILES PLACED FROM AN IMAGE",
    "tone": "TONE: WAVEFORMS (ADV)",
    "sound": "SOUND: NOTES OF ONE SOUND",
    "music": "MUSIC: SOUNDS ARRANGED ON CHANNELS",
}
SCREEN_CORNER = (4, 2, 1, 1)  # Pixels cut from each row of the window's corners


class App(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self):
        pyxel.init(
            WIDTH,
            HEIGHT,
            title=f"Pyxel Builder - {sample.PROJECT}",
            fps=FPS,
            quit_key=pyxel.KEY_NONE,
        )
        sample.load()

        super().__init__(width=WIDTH, height=HEIGHT, theme=THEME)
        self.adv = False
        self.back_stack = []  # (label, screen) of each place Back returns to
        self.before_import = "image"
        self.current = None

        self.top_bar = self.add_child(TopBar(self.tab_groups(), width=WIDTH))
        self.status_bar = self.add_child(StatusBar(self.screen_status))
        self.screens = {}
        for name, screen in build_screens(self).items():
            screen.visible = False
            self.screens[name] = self.add_child(screen)

        self._wire_top_bar()
        self.switch("image")

    def layout(self):
        theme = self.theme
        m = theme.panel_gap
        top_bar = self.top_bar
        top_bar.x = top_bar.y = 0
        top_bar.width, top_bar.height = self.width, top_bar.measure()[1]

        y0 = top_bar.height + m
        status_y = self.height - (2 * 4 + theme.text_height)  # Line, air, text, air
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

    # Public methods

    def run(self):
        pyxel.run(self.update, self.draw)

    def switch(self, name):
        if name != self.current:
            pyxel.stop()
        for key, screen in self.screens.items():
            screen.visible = key == name
        self.current = name
        self.top_bar.tabs.value = name if name in GRAPHICS + AUDIO else None

    # Open a source on another screen; Back returns to this place
    def jump(self, name, back_label):
        self.back_stack.append((back_label, self.current))
        self.switch(name)
        self._show_back()

    def go_back(self):
        if self.back_stack:
            _, name = self.back_stack.pop()
            self.switch(name)
        self._show_back()

    def go_back_from_import(self):
        self.switch(self.before_import)

    def set_adv(self, adv):
        self.adv = adv
        self.top_bar.tabs.set_tabs(self.tab_groups())
        for screen in self.screens.values():
            screen.adv = adv

        # Leave the Advanced screens, also on the ways back
        if not adv:
            self.back_stack = [
                (label, name)
                for label, name in self.back_stack
                if name not in ADVANCED_PEERS
            ]
            self.before_import = ADVANCED_PEERS.get(
                self.before_import, self.before_import
            )
            if self.current in ADVANCED_PEERS:
                self.switch(ADVANCED_PEERS[self.current])
            while self.back_stack and self.back_stack[-1][1] == self.current:
                self.back_stack.pop()
        self._show_back()

        self.top_bar.save.items = self._save_items()
        self.show_message(
            "ADVANCED ON: PALETTE, TONE, AND CHANGES TO SIZES AND COUNTS"
            if adv
            else "ADVANCED OFF"
        )

    def open_counts(self):
        CountsDialog(self).open(self)

    def open_resize(self, screen):
        ResizeDialog(screen).open(self)

    def not_in_mock(self, what):
        self.show_message(f"{what}: NOT PART OF THIS MOCK")

    def screen_status(self):
        screen = self.screens.get(self.current)
        return screen.status() if screen else ""

    # Helpers

    def tab_groups(self):
        groups = (GRAPHICS, AUDIO) if self.adv else (GRAPHICS[1:], AUDIO[1:])
        return [
            [(name, ICONS["tab_" + name], TAB_HINTS[name]) for name in group]
            for group in groups
        ]

    def _save_items(self):
        return [("saveas", "SAVE AS...")] + (
            [("counts", "COUNTS...")] if self.adv else []
        )

    def _show_back(self):
        back = self.top_bar.back
        back.visible = bool(self.back_stack)
        if self.back_stack:
            back.text = self.back_stack[-1][0]
            back.hint = f"BACK TO {self.back_stack[-1][0]}"

    def _wire_top_bar(self):
        top_bar = self.top_bar
        recent = [(f"recent{k}", name) for k, name in enumerate(sample.SOURCES)]
        top_bar.open.items = [("new", "NEW"), *recent, ("import", "IMPORT...")]
        top_bar.open.bind(click=lambda _: self.not_in_mock("OPEN"))
        top_bar.open.bind(select=self.__on_open_select)
        top_bar.save.items = self._save_items()
        top_bar.save.bind(click=lambda _: self.not_in_mock("SAVE"))
        top_bar.save.bind(select=self.__on_save_select)
        top_bar.undo.bind(click=lambda _: self.not_in_mock("UNDO"))
        top_bar.redo.bind(click=lambda _: self.not_in_mock("REDO"))
        top_bar.tabs.bind(value=self.__on_tabs_value_change)
        top_bar.adv.bind(value=lambda _, adv: self.set_adv(adv))
        top_bar.back.bind(click=lambda _: self.go_back())

    # Event handlers

    def __on_tabs_value_change(self, _, name):
        if name is not None:
            self.switch(name)

    def __on_open_select(self, _, value):
        if value == "import":
            if self.current != "import":
                self.before_import = self.current
            self.switch("import")
        else:
            self.not_in_mock("NEW" if value == "new" else "OPEN")

    def __on_save_select(self, _, value):
        if value == "counts":
            self.open_counts()
        else:
            self.not_in_mock("SAVE AS")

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

    # Drawing

    def on_draw(self, g):
        g.cls(self.theme.desktop)

    def on_draw_over(self, g):
        for j, k in enumerate(SCREEN_CORNER):
            for x0, x1 in ((0, k), (self.width - k, self.width)):
                for y in (j, self.height - 1 - j):
                    g.line(x0, y, x1 - 1, y, 0)
