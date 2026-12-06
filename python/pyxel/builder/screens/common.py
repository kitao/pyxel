# What the screens share: the theme, the 2D columns, and their panels.

import re

import pyxel

from .. import sample
from ..parts.audio import SoundShelf
from ..parts.chrome import edit_actions
from ..parts.icons import ICONS
from ..parts.views import Overview
from ..ui import (
    ColorGrid,
    Column,
    DropDown,
    Fill,
    Gap,
    Label,
    NumberField,
    Panel,
    Property,
    Row,
    ScrollView,
    Theme,
    ToggleButton,
    ToolGroup,
    Well,
    Widget,
    sync,
)
from ..ui.theme import TEXTS

FPS = 60


def frames(seconds):
    return max(1, round(seconds * FPS))


# Text in capitals, as the Builder shows it, keeping {fields} as they are
def capitals(text):
    return "".join(
        part if part.startswith("{") else part.upper()
        for part in re.split(r"(\{\w+\})", text)
    )


THEME = Theme(
    texts={key: capitals(text) for key, text in TEXTS.items()},
    double_click_frames=frames(0.33),
    hold_frames=frames(0.25),
    repeat_frames=frames(0.05),
    flash_frames=frames(0.1),
    caret_frames=frames(0.25),
    message_frames=frames(2.5),
)
CANVAS = 256  # A default image fits its well exactly at 1x

# The 2D panel: its sides, the tools, the canvas well with its frame, and the
# scrollbar
LEFT_WIDTH = (
    2 * (1 + THEME.pad_x)
    + THEME.control_height
    + THEME.gap
    + CANVAS
    + 2
    + THEME.scroll_gap
    + THEME.track
)

TOOLS = [
    ("select", ICONS["select"], "SELECT (S)"),
    ("pencil", ICONS["pencil"], "PENCIL (P)"),
    ("rectb", ICONS["rectb"], "RECTANGLE (R)"),
    ("rect", ICONS["rect"], "FILLED RECTANGLE (SHIFT+R)"),
    ("circb", ICONS["circb"], "ELLIPSE (C)"),
    ("circ", ICONS["circ"], "FILLED ELLIPSE (SHIFT+C)"),
    ("bucket", ICONS["bucket"], "FILL (B)"),
    ("pick", ICONS["pick"], "PICK (I), OR RIGHT-CLICK"),
    ("hand", ICONS["hand"], "MOVE THE VIEW, OR RIGHT-DRAG"),
]


# One screen of the work area. The app shows one at a time and its status bar
# shows status().
class Screen(Widget):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    adv = Property(False)

    def __init__(self, app, *children, **kw):
        super().__init__(*children, **kw)
        self.app = app

    def layout(self):
        for child in self.children:
            child.x = child.y = 0
            child.width, child.height = self.width, self.height

    def not_in_mock(self, what):
        self.app.not_in_mock(what)


def number(value, maximum, hint, chars=3):
    return NumberField(value, chars=chars, min=0, max=maximum, stepper=True, hint=hint)


def sub_label(text="", **kw):
    return Label(text, color=THEME.secondary, **kw)


def spacer(width=0, height=0):
    return Widget(width=width, height=height)


def zoom_choice(options, value, hint="ZOOM"):
    return DropDown(options, value=value, format=lambda z: f"{z}X", hint=hint)


def two_columns(left, *right):
    return Row(left, Column(*right, grow=1, align_self="stretch"), align="stretch")


# A PixelView in a framed, scrolled well that right-drags to pan and
# right-clicks to pick
def canvas(pixel_view, *, face=None):
    view = ScrollView(
        pixel_view,
        pan="right",
        grow=1,
        align_self="stretch",
        face=face,
        unit=(pixel_view.unit,) * 2,
    )
    pixel_view.bind(zoom=lambda pv, _: setattr(view, "unit", (pv.unit, pv.unit)))
    pixel_view.bind(
        tool=lambda pv, tool: setattr(
            view, "pan", "both" if tool == "hand" else "right"
        )
    )
    view.bind(secondary_click=lambda _, x, y, button: _pick(pixel_view, x, y, button))
    return view


# A PixelView painter for images[index()] in the artwork's colors
def image_paint(index):
    def paint(g, x, y, u, v, w, h, zoom):
        sample.art_pal(g)
        img = pyxel.images[index()]

        # blt scales about the region's center
        g.blt(
            x + w * (zoom - 1) / 2,
            y + h * (zoom - 1) / 2,
            img,
            u,
            v,
            w,
            h,
            None,
            0,
            zoom,
        )
        g.pal()

    return paint


# A tool column whose choice is pixel_view's tool, either way
def tool_group(tools, pixel_view):
    group = ToolGroup(tools, value=pixel_view.tool)
    sync(group, "value", pixel_view, "tool")
    return group


# A button that shows and hides the tile grid of pixel_view
def grid_button(pixel_view):
    button = ToggleButton(icon=ICONS["grid"], hint="TILE GRID", value=pixel_view.grid)
    sync(button, "value", pixel_view, "grid")
    return button


# The 2D footer: lead, then clipboard and transforms that follow the selection
# of pixel_view, then the source button
def edit_footer(pixel_view, lead=(), *, source=None):
    items, widgets = edit_actions(source=source)
    copied = False

    def follow(_, selection):
        for name in ("copy", "cut", "fliph", "flipv", "rotate"):
            widgets[name].enabled = selection is not None
        widgets["paste"].enabled = copied

    def copy(_):
        nonlocal copied
        copied = True
        follow(None, pixel_view.selection)

    widgets["copy"].bind(click=copy)
    widgets["cut"].bind(click=copy)
    pixel_view.bind(selection=follow)
    follow(None, pixel_view.selection)
    return [*lead, *([Gap()] if lead else []), *items], widgets


# Every color in 16 px cells, 8 to a row
def palette_panel(selected=8):
    grid = ColorGrid(16, 8, 16, selected=selected, color=lambda i: sample.ART + i)
    grid.cell_hint = lambda i: f"COLOR {i}  #{pyxel.colors[sample.ART + i]:06X}"
    panel = Panel("PALETTE", Row(Well(grid, face=THEME.muted)), foldable=True)
    panel.grid = grid
    return panel


# The whole source of pixel_view, reduced to fit room (w, h). color(u, v) is the
# color of a unit, size() the source size in units, and key() tells when the
# source changes.
def overview_panel(pixel_view, color, size, room, hint, key):
    cache = {}

    def divisor():
        w, h = size()
        d = 1
        while (w + d - 1) // d > room[0] or (h + d - 1) // d > room[1]:
            d += 1
        return d

    def picture():
        d = divisor()
        key_now = (key(), d)
        if key_now not in cache:
            w, h = size()
            cache[key_now] = sample.reduced(color, w, h, d)
        return cache[key_now]

    overview = Overview(picture, divisor, pixel_view, palette=sample.art_pal, hint=hint)
    return Panel("OVERVIEW", Row(overview), foldable=True)


# All sounds as cards, for the Sound and Music screens
def sounds_panel(label, hint):
    shelf = SoundShelf(
        lambda: len(pyxel.sounds),
        lambda k: pyxel.sounds[k],
        sample.used_sounds,
        lambda g, k, x, y, w, h, color: sample.contour(
            g, pyxel.sounds[k], x, y, w, h, color
        ),
        cell_hint=hint,
    )
    view = ScrollView(shelf, bars="", face=THEME.muted)
    caption = sub_label(label)
    panel = Panel("SOUNDS", Row(Fill(), view, Fill()), header=[caption], foldable=True)
    panel.shelf, panel.caption = shelf, caption
    return panel


# A left click also arrives here while the Hand tool pans with either button
def _pick(pixel_view, x, y, button):
    if button != pyxel.MOUSE_BUTTON_RIGHT:
        return
    unit = pixel_view.unit_at(x, y)
    if unit is not None:
        pixel_view.dispatch("pick", *unit)
