# The frame of the Builder window and small parts shared by its screens.

import pyxel

from .. import sample
from ..ui import Button, Chip, Gap, Row, SplitButton, TabBar, Widget
from .icons import ICONS

TRANSPORT_HINTS = {
    "play": "PLAY (SPACE)",
    "playcur": "PLAY FROM THE CURSOR (SHIFT+SPACE)",
    "stop": "STOP (SPACE)",
    "loop": "LOOP (L)",
}


class TopBar(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, groups, **kw):
        super().__init__(**kw)
        self.open = SplitButton(
            ICONS["open"],
            (),
            hint="OPEN (CTRL+O)",
            menu_hint="NEW, RECENT FILES, IMPORT",
        )
        self.save = SplitButton(
            ICONS["save"], (), hint="SAVE (CTRL+S)", menu_hint="SAVE AS"
        )
        self.undo = icon_button("undo", "UNDO (CTRL+Z), HOLD TO REPEAT", repeat=True)
        self.redo = icon_button("redo", "REDO (CTRL+Y), HOLD TO REPEAT", repeat=True)
        self.left = self.add_child(
            Row(self.open, self.save, Gap(), self.undo, self.redo)
        )

        self.tabs = self.add_child(TabBar(groups))
        for tab in self.tabs.tabs:
            tab.text = tab.tab_name.upper()

        self.logo = pyxel.Image.from_image(str(sample.ASSETS / "pyxel_logo_38x16.png"))
        self.back = self.add_child(Chip(icon=ICONS["back"], visible=False))

    def preferred_size(self):
        theme = self.theme
        # Include the button shadow and reserve the logo's space even with Back.
        content = max(theme.control_height + Button.outset[3], self.logo.height)
        return self.width, 2 * theme.pad + content + 1

    def layout(self):
        theme = self.theme
        m = theme.panel_gap
        for row in (self.left, self.tabs, self.back):
            row.width, row.height = row.measure()
            row.y = theme.pad
        self.left.x = m
        self.tabs.x = (self.width - self.tabs.width) // 2
        self.back.x = self.width - m - self.back.width

    def on_draw(self, g):
        theme = self.theme
        g.rect(0, 0, self.width, self.height - 1, theme.face)
        g.hline(0, self.height - 1, self.width, theme.ink)
        if not self.back.visible:
            right = self.width - theme.panel_gap - self.logo.width
            top = (self.height - 1 - self.logo.height) // 2
            g.blt(
                right,
                top,
                self.logo,
                0,
                0,
                self.logo.width,
                self.logo.height,
                0,
            )


# The state of the screen at the left, the status text for the pointer at the
# right.
class StatusBar(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, screen_status, **kw):
        super().__init__(**kw)
        self.screen_status = screen_status  # A function giving the left text

    def preferred_size(self):
        theme = self.theme
        return self.width, 1 + 2 * theme.panel_gap + theme.text_height

    def on_draw(self, g):
        theme = self.theme
        g.hline(0, 0, self.width, theme.ink)
        g.rect(0, 1, self.width, self.height - 1, theme.face)

        m = theme.panel_gap
        y = 1 + (self.height - 1 - theme.text_height) // 2
        width = self.width - 2 * m
        right = self.status_text()
        reserve = (
            min(theme.text_width(right) + theme.group_gap, width // 2) if right else 0
        )
        left = theme.fit_text(self.screen_status(), width - reserve)
        g.text(m, y, left, theme.ink)
        right = theme.fit_text(right, width - theme.text_width(left) - theme.group_gap)
        if right:
            g.text(self.width - m - theme.text_width(right), y, right, theme.secondary)


# What the tools draw with, shown in a frame: paint(g, x, y, w, h).
class InkWell(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    kind = "ink"

    def __init__(self, paint, **kw):
        super().__init__(**kw)
        self.paint = paint

    def preferred_size(self):
        theme = self.theme
        return theme.wide_width, theme.control_height

    def on_draw(self, g):
        theme = self.theme
        g.frame(0, 0, self.width, self.height, theme.ink, theme.face)
        self.paint(g, 1, 1, self.width - 2, self.height - 2)


# Play, play from the cursor, stop, loop: one order for every audio panel.
# act(name) tells which was pressed; playing and looping latch play and loop.
class Transport(Row):
    # Variables:
    #   none
    #
    # Events:
    #   act (name)

    events = ("act",)

    def __init__(self, *, with_cursor=True, **kw):
        super().__init__(**kw)
        names = (
            ("play", "playcur", "stop", "loop")
            if with_cursor
            else ("play", "stop", "loop")
        )
        self.buttons = {}
        for name in names:
            button = self.add_child(icon_button(name, TRANSPORT_HINTS[name]))
            button.bind(click=lambda _, name=name: self.dispatch("act", name))
            self.buttons[name] = button

    def show(self, *, playing, looping):
        self.buttons["play"].latched = playing
        self.buttons["loop"].latched = looping

    # The button a key stands for, as the hints announce, or None
    def key_action(self, e, playing):
        if e.control or e.alt:
            return None
        if e.key == pyxel.KEY_SPACE:
            if playing:
                return "stop"
            return "playcur" if e.shift and "playcur" in self.buttons else "play"
        return "loop" if e.key == pyxel.KEY_L else None


def icon_button(name, hint, **kw):
    return Button(icon=ICONS[name], hint=hint, **kw)


# The destination and up to three digits of its bank number
def source_button(name, hint):
    return Chip(name, icon=ICONS["source"], hint=hint, width=55)


# Clipboard and transform buttons in the same order on both 2D screens.
# Return the row's items and the buttons by name.
def edit_actions():
    names = [
        ("copy", "COPY (CTRL+C)"),
        ("cut", "CUT (CTRL+X)"),
        ("paste", "PASTE (CTRL+V)"),
        None,
        ("fliph", "FLIP HORIZONTALLY (H)"),
        ("flipv", "FLIP VERTICALLY (V)"),
        ("rotate", "ROTATE 90 (T)"),
    ]
    widgets = {}
    items = []
    for entry in names:
        if entry is None:
            items.append(Gap())
            continue
        name, hint = entry
        widgets[name] = icon_button(name, hint)
        items.append(widgets[name])
    return items, widgets
