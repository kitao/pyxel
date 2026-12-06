import pyxel

from .. import sample
from ..parts.chrome import InkWell
from ..parts.views import PixelView
from ..ui import Button, Fill, Gap, Panel, Row
from .common import (
    LEFT_WIDTH,
    TOOLS,
    Screen,
    canvas,
    edit_footer,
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


class ImageScreen(Screen):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = number(
            0, len(pyxel.images) - 1, "IMAGE NUMBER: TYPE, OR USE THE ARROWS"
        )
        self.color = 8
        self.view = PixelView(
            self.image_size, image_paint(lambda: self.index.value), zoom=8
        )
        self.view.grid = True

        self.size_label = sub_label()
        self.size_button = Button(
            hint="CHANGE THE SIZE OF THIS IMAGE (ADV)", visible=False
        )
        self.size_button.bind(click=lambda _: app.open_resize(self))
        zoom = zoom_choice([1, 2, 4, 8, 16], 8)
        zoom.bind(value=lambda _, z: setattr(self.view, "zoom", z))
        grid = grid_button(self.view)

        tools = tool_group(TOOLS, self.view)
        ink = InkWell(self.paint_ink, hint=lambda: f"DRAWING COLOR {self.color}")
        footer, actions = edit_footer(
            self.view, [ink], source="EDIT THIS COLOR IN PALETTE (ADV)"
        )
        self.source = actions["source"]
        for name, button in actions.items():
            if name != "source":
                button.bind(click=lambda _, name=name: self.not_in_mock(name.upper()))
        self.source.bind(click=lambda _: self.open_source())

        self.panel = Panel(
            "IMAGE",
            Row(tools, canvas(self.view)),
            header=[
                self.index,
                Gap(4),
                self.size_label,
                self.size_button,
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
            lambda x, y: pyxel.images[self.index.value].pget(x, y),
            self.image_size,
            (158, 160),
            "PIXEL {x},{y}: CLICK OR DRAG TO MOVE THE EDITING AREA",
            lambda: self.index.value,
        )
        self.add_child(two_columns(self.panel, self.palette, self.overview))

        self.view.bind(pick=self.__on_view_pick)
        self.view.bind(draw=lambda _, tool: self.not_in_mock("DRAWING"))
        self.index.bind(value=lambda *_: self._show_size())
        self.bind(adv=lambda *_: self._show_size())
        self._show_size()

    # Public methods

    def open_source(self):
        palette = self.app.screens["palette"]
        palette.preview_index.value = self.index.value
        palette.select(self.color)
        self.app.jump("palette", f"IMAGE {self.index.value}")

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

    def _show_size(self):
        w, h = self.image_size()
        self.size_label.text = f"{w}X{h} PX"
        self.size_button.text = f"{w}X{h}"
        self.size_label.visible, self.size_button.visible = not self.adv, self.adv
        self.source.visible = self.adv

    # Event handlers

    def __on_view_pick(self, _, u, v):
        color = pyxel.images[self.index.value].pget(u, v)
        self.palette.grid.selected = color
        self.show_message(f"PICKED COLOR {color}")

    # Drawing

    def paint_ink(self, g, x, y, w, h):
        theme = g.theme
        g.rect(x, y, 13, h, sample.ART + self.color)
        g.vline(x + 13, y, h, theme.ink)
        label = str(self.color)
        g.text(
            x + 15 + (w - 15 - theme.text_width(label)) // 2, y + 4, label, theme.ink
        )
