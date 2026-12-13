import pyxel

from .. import sample
from ..parts.chrome import InkWell
from ..parts.views import PixelView
from ..ui import Fill, Gap, Panel, Row, Widget
from .common import (
    LEFT_WIDTH,
    TOOLS,
    canvas,
    grid_button,
    image_paint,
    number,
    overview_panel,
    palette_panel,
    sub_label,
    tool_group,
    two_columns,
    zoom_choice,
)
from .graphics import GraphicsScreen


# Actual pixels around the center of the canvas, including the current stroke.
# A selection isolates a sprite from its neighbors.
class Preview(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, editor):
        super().__init__(hint="ACTUAL SIZE: SELECT A REGION TO SEE IT ALONE")
        self.editor = editor

    def on_draw(self, g):
        picture = self.editor.picture
        canvas = self.editor.view
        view = canvas.view
        if canvas.selection:
            x, y, w, h = canvas.selection
        else:
            x, y, w, h = 0, 0, picture.width, picture.height
        width, height = min(w, self.width - 2), min(h, self.height - 2)
        cx = (view.scroll_x + view.view_width // 2) // canvas.unit
        cy = (view.scroll_y + view.view_height // 2) // canvas.unit
        if not canvas.selection and canvas.hover_unit:
            # Pan only where the visible canvas is larger than the preview.
            if view.view_width > width * canvas.unit:
                cx = canvas.hover_unit[0]
            if view.view_height > height * canvas.unit:
                cy = canvas.hover_unit[1]
        u = max(x, min(cx - width // 2, x + w - width))
        v = max(y, min(cy - height // 2, y + h - height))
        g.frame(0, 0, self.width, self.height, g.theme.ink, 0)
        sample.art_pal(g)
        g.blt(
            (self.width - width) // 2,
            (self.height - height) // 2,
            picture,
            u,
            v,
            width,
            height,
        )
        g.pal()


class ImageScreen(GraphicsScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, **kw):
        index = number(
            0, len(pyxel.images) - 1, "IMAGE NUMBER: TYPE, OR USE THE ARROWS"
        )
        view = PixelView(
            self.image_size,
            image_paint(lambda: self.picture),
            zoom=8,
            tool="pencil",
            paint_brush=self.paint_brush,
        )
        super().__init__(app, index, view, **kw)
        self.color = 8
        self.view.grid = True

        self.size_label = sub_label()
        zoom = zoom_choice([1, 2, 4, 8, 16], 8)
        zoom.bind(value=lambda _, z: setattr(self.view, "zoom", z))
        grid = grid_button(self.view)

        tools = tool_group(TOOLS, self.view)
        ink = InkWell(self.paint_ink, hint=lambda: f"DRAWING COLOR {self.color}")
        footer = self.edit_footer([ink])

        self.panel = Panel(
            "IMAGE",
            Row(tools, canvas(self.view)),
            header=[
                self.index,
                Gap(4),
                self.size_label,
                Fill(),
                grid,
                zoom,
            ],
            footer=footer,
            width=LEFT_WIDTH,
        )

        self.palette = palette_panel(self.color)
        self.palette.grid.bind(selected=lambda _, i: setattr(self, "color", i))
        self.overview = overview_panel(
            self.view,
            lambda: self.resource.pget,
            self.image_size,
            (158, 160),
            "PIXEL {x},{y}: CLICK OR DRAG TO MOVE THE EDITING AREA",
            lambda: self.index.value,
        )
        self.preview = Preview(self)
        preview = Panel(
            "PREVIEW", self.preview, header=[Fill(), sub_label("1X")], grow=1
        )
        self.add_child(two_columns(self.panel, self.palette, self.overview, preview))

        self.view.bind(pick=self.__on_view_pick)
        self.index.bind(value=lambda *_: self.refresh_bank())
        self.refresh_bank()

    empty_cell = 0

    @property
    def resource(self):
        return pyxel.images[self.index.value]

    @property
    def brush(self):
        return self.color

    # Public methods

    def shortcut(self, e):
        i = e.key - pyxel.KEY_1
        if not (e.control or e.alt) and 0 <= i < 8:
            self.palette.grid.selected = i + (8 if e.shift else 0)
            return True
        return super().shortcut(e)

    def status(self):
        text = f"IMAGE {self.index.value}   "
        sel = self.view.selection
        if sel:
            text += f"SELECTION {sel[0]},{sel[1]}  {sel[2]}X{sel[3]} PX   "
        elif self.view.hover_unit:
            text += "PIXEL {},{}   ".format(*self.view.hover_unit)
        return text + f"COLOR {self.color}"

    # Helpers

    def image_size(self):
        img = pyxel.images[self.index.value]
        return img.width, img.height

    def refresh_bank(self):
        w, h = self.image_size()
        self.size_label.text = f"{w}X{h} PX"

    # Event handlers

    def __on_view_pick(self, _, u, v):
        color = pyxel.images[self.index.value].pget(u, v)
        if color >= self.palette.grid.count:
            self.show_message(f"COLOR {color} IS OUTSIDE THE BUILDER PALETTE")
            return
        self.palette.grid.selected = color
        self.show_message(f"PICKED COLOR {color}")

    # Drawing

    def paint_brush(self, g, x, y, u, v):
        unit = self.view.unit
        g.rect(x, y, unit, unit, sample.ART + self.color)
        if unit >= 4:
            g.rectb(x - 1, y - 1, unit + 2, unit + 2, g.theme.face)

    def paint_ink(self, g, x, y, w, h):
        theme = g.theme
        g.rect(x, y, 13, h, sample.ART + self.color)
        g.vline(x + 13, y, h, theme.ink)
        label = str(self.color)
        g.text(
            x + 15 + (w - 15 - theme.text_width(label)) // 2, y + 4, label, theme.ink
        )
