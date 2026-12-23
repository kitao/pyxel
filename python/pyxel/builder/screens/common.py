# What the screens share: the theme, the 2D columns, and their panels.
import re

import pyxel

from ..canvas import reduced
from ..parts.chrome import InkWell
from ..parts.icons import ICONS
from ..parts.views import CanvasView, Overview
from ..ui import (
    CellGrid,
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
    Theme,
    ToggleButton,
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
    ("select", ICONS["select"], "SELECT (S). DRAG INSIDE TO MOVE, SHIFT+DRAG TO COPY"),
    ("pencil", ICONS["pencil"], "PENCIL (P). SHIFT+DRAG FOR A STRAIGHT LINE"),
    ("line", ICONS["line"], "LINE (L). DRAG FROM START TO END"),
    ("rectb", ICONS["rectb"], "RECTANGLE (R)"),
    ("rect", ICONS["rect"], "FILLED RECTANGLE (SHIFT+R)"),
    ("circb", ICONS["circb"], "ELLIPSE (C)"),
    ("circ", ICONS["circ"], "FILLED ELLIPSE (SHIFT+C)"),
    ("bucket", ICONS["bucket"], "FILL A CONNECTED AREA (B)"),
    ("replace", ICONS["replace"], "REPLACE ALL MATCHES IN A SELECTED AREA (SHIFT+B)"),
    ("pick", ICONS["pick"], "PICK (I). DRAG FROM HERE OR RIGHT-CLICK TO PICK ONCE"),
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


def speed_field(value, hint):
    # SoundSpeed is an unsigned 16-bit count of ticks.
    return NumberField(value, chars=5, min=1, max=65535, stepper=True, hint=hint)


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


# An invitation to start, with the picture from the screen's own tab
def invitation(name, text, empty):
    content = ICONS["tab_" + name], text
    return lambda: content if empty() else None


# A PixelView in a framed, scrolled well that right-drags to pan and
# right-clicks to pick
def canvas(pixel_view, **kw):
    view = CanvasView(
        pixel_view,
        pan="right",
        grow=1,
        align_self="stretch",
        unit=(pixel_view.unit,) * 2,
        **kw,
    )
    pixel_view.bind(
        tool=lambda pv, tool: setattr(
            view, "pan", "both" if tool == "hand" else "right"
        )
    )
    view.bind(secondary_click=lambda _, x, y, button: _pick(pixel_view, x, y, button))
    return view


# A PixelView painter in the artwork's colors
def draw_scaled(g, source, x, y, u, v, w, h, zoom):
    # Both blits scale about the region's center. Match the parity of
    # source and destination spans so their centers align exactly. The
    # viewport clips the extra source pixel when enlarging an odd span.
    if zoom > 1:
        w += w % 2
        h += h % 2
    width, height = int(w * zoom), int(h * zoom)
    if zoom == 1 / 8:
        w += width % 2
        h += height % 2
    draw = g.bltm if isinstance(source, pyxel.Tilemap) else g.blt
    draw(x + (width - w) // 2, y + (height - h) // 2, source, u, v, w, h, None, 0, zoom)


def image_paint(display, picture, *, muted=None):
    def paint(g, x, y, u, v, w, h, zoom):
        display.apply(g, muted=muted is not None and muted())

        source = picture()
        if isinstance(source, pyxel.Tilemap):
            u, v, w, h = u * 8, v * 8, w * 8, h * 8
        draw_scaled(g, source, x, y, u, v, w, h, zoom)
        g.pal()

    return paint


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


class ResourceThumbnail(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, display, item, **kw):
        self.display = display
        super().__init__(width=33, height=17, **kw)
        self.item = item

    def on_draw(self, g):
        theme = self.theme
        item = self.item
        if "thumb" in item:
            g.frame(0, 0, self.width, self.height, theme.ink, 0)
            if max(item["indices"]) >= len(self.display.colors):
                g.text(15, 6, "?", theme.face)
                return
            thumb = item["thumb"]
            self.display.apply(g)
            g.blt(
                (self.width - thumb.width) // 2,
                (self.height - thumb.height) // 2,
                thumb,
                0,
                0,
                thumb.width,
                thumb.height,
            )
            g.pal()
        else:
            kind = "sound" if item["kind"] == "SOUNDS" else item["kind"].lower()
            g.icon_in(0, 0, self.width, self.height, ICONS["tab_" + kind], theme.ink)


# Contiguous colors, with the selection ring of ColorGrid outside the swatch
class _SwatchGrid(CellGrid):
    # Variables:
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    outset = (2, 2, 2, 2)

    def on_draw_over(self, g):
        if self.selected is None:
            return
        x, y, w, h = self.cell_rect(self.selected)
        g.frame(x - 2, y - 2, w + 4, h + 4, self.theme.ink)
        g.rectb(x - 1, y - 1, w + 2, h + 2, self.theme.face)


# Keep the whole palette in view, in project order. Larger palettes use
# contiguous swatches so adjacent shades can be compared directly.
class PalettePanel(Panel):
    # Variables:
    #   selected
    #
    # Events:
    #   none

    selected = Property(None)

    def __init__(self, display, selected):
        self.display = display
        count = len(display.colors)
        if count <= 16:
            self.grid = ColorGrid(
                count, min(count, 8), 16, color=lambda i: display.slots[i]
            )
        else:
            self.grid = _SwatchGrid(
                count, 16, 8, 8 if count <= 128 else 6, self.paint_color
            )
        self.grid.cell_hint = self.color_hint
        self.comparison = InkWell(
            self.paint_comparison,
            width=32,
            hint="DRAWING COLOR AND COLOR UNDER POINTER",
        )
        self.readout = sub_label()
        well = Well(self.grid, face=THEME.muted)
        well.clips_children = False  # The ring reaches past the edge swatches.
        super().__init__(
            "PALETTE",
            Column(well, align="center"),
            header=[Gap(), self.comparison, Fill(), self.readout],
        )
        sync(self, "selected", self.grid, "selected")
        self.selected = selected

    def color_hint(self, i):
        return f"COLOR {i}  #{self.display.colors[i]:06X}"

    # The RGB value can change without a change of selection.
    def on_update(self):
        self.readout.text = self.color_hint(self.selected)

    def paint_comparison(self, g, x, y, w, h):
        slots = self.display.slots
        g.rect(x, y, w, h, slots[self.selected])
        if self.grid.hot is not None:
            g.rect(x + w // 2, y, w // 2, h, slots[self.grid.hot])

    def paint_color(self, g, index, x, y, w, h, state):
        g.rect(x, y, w, h, self.display.slots[index])
        if x and y and not state.selected:
            g.pset(x, y, self.theme.muted)
        if state.hot and not state.selected:
            for left in (x, x + w - 3):
                g.rect(left, y, 3, 3, self.theme.ink)
                g.pset(left + 1, y + 1, self.theme.face)


# A cached whole-source picture. A committed edit updates the blocks it
# touches; replacing a bank drops any pictures that depend on it.
def overview_panel(
    display, pixel_view, get_color, size, room, hint, key, *, fold_direction=None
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
            cache[key_now] = reduced(get_color(), w, h, d)
        return cache[key_now]

    def update(area):
        d = divisor()
        img = cache.get((key(), d))
        if img is not None:
            reduced(get_color(), *size(), d, img, area)

    def invalidate(matches=None):
        for cache_key in tuple(cache):
            if matches is None or matches(cache_key[0]):
                del cache[cache_key]

    overview = Overview(picture, divisor, pixel_view, palette=display.apply, hint=hint)
    panel = Panel(
        "OVERVIEW", Column(overview, align="center"), fold_direction=fold_direction
    )
    panel.update_picture = update
    panel.invalidate_picture = invalidate
    return panel


# A left click also arrives here while the Hand tool pans with either button
def _pick(pixel_view, x, y, button):
    if button != pyxel.MOUSE_BUTTON_RIGHT:
        return
    unit = pixel_view.unit_at(x, y)
    if unit is not None:
        pixel_view.dispatch("pick", *unit)
