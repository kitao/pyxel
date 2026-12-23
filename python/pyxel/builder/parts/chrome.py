# The frame of the Builder window and small parts shared by its screens.

import pyxel
from pyxel import pyxel_binding

from .. import sample
from ..ui import Button, Chip, Gap, Row, SplitButton, TabBar, Widget
from .icons import ICONS

TRANSPORT_HINTS = {
    "play": "PLAY (SPACE)",
    "stop": "STOP (SPACE)",
    "loop": "LOOP (L)",
}


def clip_buttons(width):
    return (
        Button("<", width=width, repeat=True, hint="PREVIOUS CLIP"),
        Button(">", width=width, repeat=True, hint="NEXT CLIP"),
    )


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
        self.unsaved = False
        self.undo = icon_button("undo", "UNDO (CTRL+Z), HOLD TO REPEAT", repeat=True)
        self.redo = icon_button("redo", "REDO (CTRL+Y), HOLD TO REPEAT", repeat=True)
        self.left = self.add_child(
            Row(self.open, self.save, Gap(), self.undo, self.redo)
        )

        self.tabs = self.add_child(TabBar(groups))
        for tab in self.tabs.tabs:
            tab.text = tab.tab_name.upper()

        self.logo = pyxel.Image.from_image(str(sample.ASSETS / "pyxel_logo_38x16.png"))
        self.previous, self.next = clip_buttons(self.theme.icon_width)
        self.clips = self.add_child(Row(self.previous, self.next, visible=False))
        self.back = self.add_child(Chip(icon=ICONS["back"], visible=False))

    def preferred_size(self):
        theme = self.theme
        # Include the button shadow and reserve the logo's space even with Back.
        content = max(theme.control_height + Button.outset[3], self.logo.height)
        return self.width, 2 * theme.pad + content + 1

    def layout(self):
        theme = self.theme
        m = theme.panel_gap
        for row in (self.left, self.tabs, self.clips, self.back):
            row.width, row.height = row.measure()
            row.y = theme.pad
        self.left.x = m
        self.tabs.x = (self.width - self.tabs.width) // 2
        self.back.x = self.width - m - self.back.width
        self.clips.x = self.back.x - theme.gap - self.clips.width

    def on_draw(self, g):
        theme = self.theme
        g.rect(0, 0, self.width, self.height - 1, theme.face)
        g.hline(0, self.height - 1, self.width, theme.ink)
        if self.unsaved:
            gap = self.save.x + self.save.width
            x = self.left.x + (gap + self.undo.x - theme.text_width("*")) // 2
            y = self.left.y + (self.save.height - theme.text_height) // 2
            g.text(x, y, "*", theme.ink)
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
        # Give feedback priority while keeping the editing context visible.
        reserve = (
            min(theme.text_width(right) + theme.group_gap, width * 3 // 4)
            if right
            else 0
        )
        left = self.screen_status()
        # Keep the first field intact. Drop optional fields as units.
        while "  " in left and theme.text_width(left) > width - reserve:
            left = left.rsplit("  ", 1)[0].rstrip()
        left = theme.fit_text(left, width - reserve)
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

    def __init__(self, *, cursor_hint=None, **kw):
        super().__init__(**kw)
        names = (
            ("play", "playcur", "stop", "loop")
            if cursor_hint is not None
            else ("play", "stop", "loop")
        )
        self.buttons = {}
        for name in names:
            hint = cursor_hint if name == "playcur" else TRANSPORT_HINTS[name]
            button = self.add_child(icon_button(name, hint))
            button.bind(click=lambda _, name=name: self.dispatch("act", name))
            self.buttons[name] = button
        self.show(playing=False, looping=False)

    def show(self, *, playing, looping, in_song=False):
        self.buttons["play"].hint = "PLAY" if playing else TRANSPORT_HINTS["play"]
        self.buttons["stop"].hint = TRANSPORT_HINTS["stop"] if playing else "STOP"
        self.buttons["stop"].enabled = playing
        self.buttons["play"].latched = playing and not in_song
        self.buttons["loop"].latched = looping

    def set_playable(self, duration, empty_hint):
        for name in ("play", "playcur"):
            button = self.buttons[name]
            button.enabled = bool(duration)
            button.disabled_hint = empty_hint

    def toggle_loop(self, looping, *, playing, channel=None):
        enabled = not looping
        if playing and pyxel.channels:
            pyxel_binding._set_playback_loop(enabled, channel)
        return enabled

    def shortcut(self, e, playing):
        if e.control or e.alt:
            return False
        if e.key == pyxel.KEY_SPACE:
            name = "playcur" if e.shift and "playcur" in self.buttons else "play"
            if playing and name == "play":
                name = "stop"
        elif e.key == pyxel.KEY_L:
            name = "loop"
        else:
            return False
        if not e.repeat:
            button = self.buttons[name]
            if button.enabled:
                button.activate()
            elif button.disabled_hint:
                self.show_message(button.disabled_hint, until_input=True)
        return True


def icon_button(name, hint, **kw):
    return Button(icon=ICONS[name], hint=hint, **kw)


# The destination and up to three digits of its bank number
def source_button(name, hint):
    return Chip(name, icon=ICONS["source"], hint=hint, width=55)


# Keep the same groups and order wherever a selection can be edited.
def clipboard_actions():
    buttons = {
        "copy": icon_button("copy", "COPY (CTRL+C)"),
        "cut": icon_button("cut", "CUT (CTRL+X)"),
        "paste": icon_button("paste", "PASTE (CTRL+V)", enabled=False),
        "delete": icon_button("trash", "DELETE (DELETE)"),
    }
    return [
        buttons["copy"],
        buttons["cut"],
        buttons["paste"],
        Gap(),
        buttons["delete"],
    ], buttons


def edit_actions():
    items, buttons = clipboard_actions()
    items.append(Gap())
    for name, hint in (
        ("fliph", "FLIP HORIZONTALLY (H)"),
        ("flipv", "FLIP VERTICALLY (V)"),
        ("rotate", "ROTATE 90 (T)"),
    ):
        buttons[name] = icon_button(name, hint)
        items.append(buttons[name])
    return items, buttons
