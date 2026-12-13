# What the screens share: the theme, the 2D columns, and their panels.

import re

import pyxel

from .. import sample
from ..parts.audio import SoundShelf
from ..parts.icons import ICONS
from ..parts.views import Overview
from ..ui import (
    ColorGrid,
    Column,
    DropDown,
    Fill,
    Label,
    NumberField,
    Panel,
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
    #   none
    #
    # Events:
    #   none

    def __init__(self, app, *children, **kw):
        super().__init__(*children, **kw)
        self.app = app

    def layout(self):
        for child in self.children:
            child.x = child.y = 0
            child.width, child.height = self.width, self.height

    # Entries that only choose what is shown, so an unconfirmed one is not a
    # change to save
    def view_fields(self):
        return ()


# The channel for listening: the fourth, away from playback on the first, or
# the last when there are fewer
def listen_channel():
    return min(3, len(pyxel.channels) - 1)


def number(value, maximum, hint, chars=3):
    return NumberField(value, chars=chars, min=0, max=maximum, stepper=True, hint=hint)


def sub_label(text="", **kw):
    return Label(text, color=THEME.secondary, **kw)


def spacer(width=0, height=0):
    return Widget(width=width, height=height)


def zoom_choice(options, value, hint="ZOOM"):
    def label(zoom):
        return f"1/{int(1 / zoom)}X" if zoom < 1 else f"{zoom}X"

    return DropDown(options, value=value, format=label, hint=hint)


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
    pixel_view.bind(
        tool=lambda pv, tool: setattr(
            view, "pan", "both" if tool == "hand" else "right"
        )
    )
    view.bind(secondary_click=lambda _, x, y, button: _pick(pixel_view, x, y, button))
    return view


# A PixelView painter in the artwork's colors
def image_paint(picture):
    def paint(g, x, y, u, v, w, h, zoom):
        sample.art_pal(g)

        # blt scales about the region's center
        g.blt(
            x + w * (zoom - 1) / 2,
            y + h * (zoom - 1) / 2,
            picture(),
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
    # Leave 4 px at the panel edge and 3 px next to the canvas.
    group.offset_x = -1
    sync(group, "value", pixel_view, "tool")
    return group


# A button that shows and hides the tile grid of pixel_view
def grid_button(pixel_view):
    def hint():
        if pixel_view.cell != 1 and pixel_view.grid_spacing == 1:
            return "TILE GRID"
        spacing = pixel_view.grid_spacing
        unit = "PX" if pixel_view.cell == 1 else "CELLS"
        return f"GRID: {spacing}X{spacing} {unit}"

    button = ToggleButton(icon=ICONS["grid"], hint=hint, value=pixel_view.grid)
    sync(button, "value", pixel_view, "grid")
    return button


# Every color in 16 px cells, 8 to a row
def palette_panel(selected=8):
    grid = ColorGrid(16, 8, 16, selected=selected, color=lambda i: sample.ART + i)
    grid.cell_hint = lambda i: f"COLOR {i}  #{pyxel.colors[sample.ART + i]:06X}"
    panel = Panel("PALETTE", Column(Well(grid, face=THEME.muted), align="center"))
    panel.grid = grid
    return panel


# A cached whole-source picture. A committed edit updates the blocks it
# touches; replacing a bank drops any pictures that depend on it.
def overview_panel(
    pixel_view, get_color, size, room, hint, key, *, fold_direction=None
):
    cache = {}

    def divisor():
        w, h = size()
        return max(1, -(-w // room[0]), -(-h // room[1]))

    def picture():
        d = divisor()
        key_now = (key(), d)
        if key_now not in cache:
            w, h = size()
            cache[key_now] = sample.reduced(get_color(), w, h, d)
        return cache[key_now]

    def update(area):
        d = divisor()
        img = cache.get((key(), d))
        if img is not None:
            sample.reduced(get_color(), *size(), d, img, area)

    def invalidate(matches=None):
        for cache_key in tuple(cache):
            if matches is None or matches(cache_key[0]):
                del cache[cache_key]

    overview = Overview(picture, divisor, pixel_view, palette=sample.art_pal, hint=hint)
    panel = Panel(
        "OVERVIEW", Column(overview, align="center"), fold_direction=fold_direction
    )
    panel.update_picture = update
    panel.invalidate_picture = invalidate
    return panel


# All sounds as cards, for the Sound and Music screens. used() gives the sounds
# marked as in use.
def sounds_panel(label, hint, used=sample.used_sounds):
    shelf = SoundShelf(
        lambda: len(pyxel.sounds),
        lambda k: pyxel.sounds[k],
        used,
        lambda g, k, x, y, w, h, color: sample.contour(
            g, pyxel.sounds[k], x, y, w, h, color
        ),
        cell_hint=hint,
    )
    # Keep the standard four rows visible; larger banks scroll inside the shelf.
    rows = min(shelf.row_count, 4)
    view = ScrollView(
        shelf,
        bars="v" if shelf.row_count > rows else "",
        height=rows * shelf.cell_height + 2,
        unit=(1, shelf.cell_height),
        face=THEME.muted,
    )
    shelf.bind(current=lambda _, i: view.viewport.reveal(*shelf.cell_rect(i)))
    caption = sub_label(label)
    panel = Panel(
        "SOUNDS", Row(Fill(), view, Fill()), header=[caption], fold_direction="down"
    )
    panel.shelf, panel.caption = shelf, caption
    return panel


# A left click also arrives here while the Hand tool pans with either button
def _pick(pixel_view, x, y, button):
    if button != pyxel.MOUSE_BUTTON_RIGHT:
        return
    unit = pixel_view.unit_at(x, y)
    if unit is not None:
        pixel_view.dispatch("pick", *unit)
