"""What the screens share: the theme, the 2D columns, and their panels."""

import re

import pyxel

from .. import sample
from ..parts.chrome import InkWell, edit_actions, icon_button
from ..parts.icons import ICONS
from ..parts.views import Overview, PixelView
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
    ToolGroup,
    Well,
    Widget,
    sync,
)
from ..ui.theme import TEXTS

FPS = 60


def frames(seconds):
    return max(1, round(seconds * FPS))


def capitals(text):
    """Text in capitals, as the Builder shows it, keeping {fields} as they are."""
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
CANVAS = 256  # a default image fits its well exactly at 1x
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
SECONDARY = THEME.secondary


class Screen(Widget):
    """One screen of the work area. The app shows one at a time."""

    adv = Property(False)
    title = ""

    def __init__(self, app, *children, **kw):
        super().__init__(*children, **kw)
        self.app = app

    def layout(self):
        for child in self.children:
            child.x = child.y = 0
            child.width, child.height = self.width, self.height

    def status(self):
        return self.title.upper()

    def not_in_mock(self, what):
        self.app.not_in_mock(what)


def number(value, maximum, hint, chars=3):
    return NumberField(value, chars=chars, min=0, max=maximum, stepper=True, hint=hint)


def sub_label(text="", **kw):
    return Label(text, color=SECONDARY, **kw)


def zoom_choice(options, value, hint="ZOOM"):
    return DropDown(options, value=value, format=lambda z: f"{z}X", hint=hint)


def canvas(pixel_view, *, face=None):
    """A PixelView in a framed, scrolled well that right-drags to pan."""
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
    view.bind(secondary_click=lambda _, x, y, button: _pick(pixel_view, x, y))
    return view


def _pick(pixel_view, x, y):
    unit = pixel_view.unit_at(x, y)
    if unit is not None:
        pixel_view.dispatch("pick", *unit)


def image_paint(index):
    """A PixelView painter for images[index()] in the artwork's colors."""

    def paint(g, x, y, u, v, w, h, zoom):
        sample.art_pal(g)
        img = pyxel.images[index()]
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


def palette_panel(selected=8):
    """Every color, twice the old editor's size, 8 to a row."""
    grid = ColorGrid(16, 8, 16, selected=selected, color=lambda i: sample.ART + i)
    grid.cell_hint = lambda i: f"COLOR {i}  #{pyxel.colors[sample.ART + i]:06X}"
    panel = Panel("PALETTE", Row(Well(grid, face=THEME.muted)), foldable=True)
    panel.grid = grid
    return panel


def overview_panel(pixel_view, color, size, room, hint, key):
    """The whole source reduced to fit room (w, h): one pixel per unit of the
    view; color(u, v) is the color of a unit, size() their count, and key()
    tells when the source changes."""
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

    overview = Overview(picture, divisor, pixel_view, hint=hint)
    return Panel("OVERVIEW", Row(overview), foldable=True)


def edit_footer(pixel_view, lead=(), *, source=None):
    """The 2D footer: lead, then clipboard and transforms that follow the
    selection of pixel_view, then the source button."""
    items, widgets = edit_actions(source=source)
    copied = [False]

    def follow(_, selection):
        for name in ("copy", "cut", "fliph", "flipv", "rotate"):
            widgets[name].enabled = selection is not None
        widgets["paste"].enabled = copied[0]

    def copy(_):
        copied[0] = True
        follow(None, pixel_view.selection)

    widgets["copy"].bind(click=copy)
    widgets["cut"].bind(click=copy)
    pixel_view.bind(selection=follow)
    follow(None, pixel_view.selection)
    return [*lead, *([Gap()] if lead else []), *items], widgets


def two_columns(left, *right):
    return Row(left, Column(*right, grow=1, align_self="stretch"), align="stretch")


def tool_group(tools, pixel_view):
    """A tool column whose choice is pixel_view's tool, either way."""
    group = ToolGroup(tools, value=pixel_view.tool)
    sync(group, "value", pixel_view, "tool")
    return group


__all__ = [
    "CANVAS",
    "LEFT_WIDTH",
    "THEME",
    "TOOLS",
    "Fill",
    "Gap",
    "InkWell",
    "Label",
    "Panel",
    "PixelView",
    "Row",
    "Screen",
    "canvas",
    "edit_footer",
    "icon_button",
    "image_paint",
    "number",
    "overview_panel",
    "palette_panel",
    "sub_label",
    "tool_group",
    "two_columns",
    "zoom_choice",
]
