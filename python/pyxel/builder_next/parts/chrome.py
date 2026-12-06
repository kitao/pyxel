"""The frame of the Builder window and small parts shared by its screens."""

from ..ui import Button, Chip, Gap, Row, SplitButton, TabBar, TextToggle, Widget
from .icons import ICONS


class InkWell(Widget):
    """What the tools draw with, shown in a frame: paint(g, x, y, w, h)."""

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


def icon_button(name, hint, **kw):
    return Button(icon=ICONS[name], hint=hint, **kw)


TRANSPORT_HINTS = {
    "play": "PLAY (SPACE)",
    "playcur": "PLAY FROM THE CURSOR (SHIFT+SPACE)",
    "stop": "STOP (SPACE)",
    "loop": "LOOP (L)",
}


class Transport(Row):
    """Play, play from the cursor, stop, loop: one order for every audio panel.

    act(name) tells which was pressed; playing and looping latch play and loop.
    """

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


def edit_actions(hints=None, *, source=None):
    """Clipboard | transform | source: the same order on every 2D screen.

    Returns the widgets by name; source is the hint of the source button.
    """
    hints = hints or {}
    names = [
        ("copy", "COPY (CTRL+C)"),
        ("cut", "CUT (CTRL+X)"),
        ("paste", "PASTE (CTRL+V)"),
        None,
        ("fliph", "FLIP HORIZONTALLY (H)"),
        ("flipv", "FLIP VERTICALLY (V)"),
        ("rotate", "ROTATE 90 (T)"),
    ]
    if source:
        names += [None, ("source", source)]
    widgets = {}
    items = []
    for entry in names:
        if entry is None:
            items.append(Gap())
            continue
        name, hint = entry
        widgets[name] = icon_button(name, hints.get(name, hint))
        items.append(widgets[name])
    return items, widgets


class TopBar(Widget):
    """Open and save with menus of more, the history, the screen tabs in the
    middle, and at the right end Advanced and the way back."""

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
        self.adv = TextToggle(
            "ADV", hint="ADVANCED: PALETTE, TONE, AND CHANGES TO SIZES AND COUNTS"
        )
        self.back = Chip(icon=ICONS["back"], visible=False)
        self.right = self.add_child(Row(self.adv, Gap(), self.back))

    def preferred_size(self):
        theme = self.theme
        return self.width, 2 * theme.panel_gap + theme.control_height + 1

    def layout(self):
        theme = self.theme
        m = theme.panel_gap
        for row in (self.left, self.tabs, self.right):
            row.width, row.height = row.measure()
            row.y = m
        self.left.x = m
        self.tabs.x = (self.width - self.tabs.width) // 2
        self.right.x = self.width - m - self.right.width

    def on_draw(self, g):
        theme = self.theme
        g.rect(0, 0, self.width, self.height - 1, theme.face)
        g.hline(0, self.height - 1, self.width, theme.ink)


class StatusBar(Widget):
    """The state of the screen at the left, the hint for the pointer at the right."""

    def __init__(self, status, **kw):
        super().__init__(**kw)
        self.status = status  # a function giving the left text

    def on_draw(self, g):
        theme = self.theme
        g.hline(0, 0, self.width, theme.ink)
        g.rect(0, 1, self.width, self.height - 1, theme.face)
        m = theme.panel_gap
        y = 1 + (self.height - 1 - theme.text_height) // 2
        left = self.status()
        g.text(m, y, left, theme.ink)
        room = (
            self.width - 2 * m - theme.text_width(left) - theme.group_gap + 1
        ) // theme.char_width
        right = self.root._state().hint()
        if len(right) > room:
            right = right[:room]
            right = right[: right.rfind(" ")].rstrip() if " " in right else ""
        if right:
            g.text(self.width - m - theme.text_width(right), y, right, theme.secondary)
