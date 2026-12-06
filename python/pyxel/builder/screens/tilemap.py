import pyxel

from .. import sample
from ..parts.views import PixelView
from ..ui import Button, Column, Fill, Gap, Panel, Row, ScrollView, Tray
from .common import (
    LEFT_WIDTH,
    TOOLS,
    Screen,
    canvas,
    edit_footer,
    grid_button,
    number,
    overview_panel,
    sub_label,
    tool_group,
    two_columns,
    zoom_choice,
)

RECENT = [
    (1, 12, 2, 2),
    (8, 1, 1, 1),
    (6, 13, 1, 1),
    (12, 13, 1, 1),
    (11, 14, 1, 1),
    (0, 12, 1, 3),
    (14, 0, 1, 1),
]


class TilemapScreen(Screen):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = number(0, len(pyxel.tilemaps) - 1, "TILEMAP NUMBER")
        self.view = PixelView(
            self.map_size, self.paint_map, cell=8, zoom=2, tool="pencil"
        )
        self.stamp = RECENT[0]
        self.recent = list(RECENT)

        self.size_label = sub_label()
        self.size_button = Button(
            hint="CHANGE THE SIZE OF THIS MAP (ADV)", visible=False
        )
        self.size_button.bind(click=lambda _: self.not_in_mock("TILEMAP SIZE"))
        zoom = zoom_choice([1, 2, 4], 2)
        zoom.bind(value=lambda _, z: setattr(self.view, "zoom", z))
        grid = grid_button(self.view)

        tools = tool_group(TOOLS, self.view)
        footer, actions = edit_footer(self.view, source="OPEN THE SOURCE TILE IN IMAGE")
        for name, button in actions.items():
            if name != "source":
                button.bind(click=lambda _, name=name: self.not_in_mock(name.upper()))
        actions["source"].bind(click=lambda _: self.open_source())

        panel = Panel(
            "TILEMAP",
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

        overview = overview_panel(
            self.view,
            self.overview_color,
            self.map_size,
            (158, 120),
            "CELL {x},{y}: CLICK OR DRAG TO MOVE THE EDITING AREA",
            lambda: (self.index.value, self.imgsrc()),
        )
        self.add_child(two_columns(panel, overview, self.make_bank_panel()))

        self.view.bind(pick=self.__on_view_pick)
        self.view.bind(draw=lambda _, tool: self.not_in_mock("PLACING TILES"))
        self.index.bind(value=lambda *_: self._show_map())
        self.bind(adv=lambda *_: self._show_map())
        self._show_map()

    # Public methods

    def set_stamp(self, stamp):
        self.stamp = stamp
        self.bank_view.selection = stamp
        if stamp not in self.recent:
            self.recent.insert(0, stamp)
            del self.recent[8:]
            self.tray.count = len(self.recent)
        self.tray.selected = self.recent.index(stamp)
        self.view.tool = "pencil"

    def open_source(self):
        image = self.app.screens["image"]
        image.index.value = self.imgsrc()
        tx, ty, sw, sh = self.stamp
        image.view.selection = (tx * 8, ty * 8, sw * 8, sh * 8)
        self.app.jump("image", f"TILEMAP {self.index.value}")

    def status(self):
        text = f"TILEMAP {self.index.value}   "
        sel = self.view.selection
        if sel:
            text += f"SELECTION {sel[0]},{sel[1]}  {sel[2]}X{sel[3]} CELLS   "
        elif self.view.hover_unit:
            text += "CELL {},{}   ".format(*self.view.hover_unit)
        tx, ty, sw, sh = self.stamp
        return text + f"STAMP {sw}X{sh} AT {tx},{ty}"

    # Helpers

    def make_bank_panel(self):
        self.source_index = number(
            self.imgsrc(), len(pyxel.images) - 1, "IMAGE THIS MAP TAKES TILES FROM"
        )
        self.source_index.bind(
            commit=lambda *_: self.not_in_mock("CHANGING THE REFERENCED IMAGE")
        )

        self.bank_view = PixelView(
            self.bank_size, self.paint_bank, cell=8, zoom=1, tool="select"
        )
        self.bank_view.selection_style = "frame"
        self.bank_view.deselects_on_click = False
        self.bank_view.selection = self.stamp
        self.bank_view.bind(select=lambda _, stamp: self.set_stamp(stamp))
        zoom = zoom_choice([1, 2], 1, "ZOOM OF THE TILE SOURCE")
        zoom.bind(value=lambda _, z: setattr(self.bank_view, "zoom", z))
        view = ScrollView(self.bank_view, pan="right", grow=1, unit=(8, 8))
        self.bank_view.bind(
            zoom=lambda pv, _: setattr(view, "unit", (pv.unit, pv.unit))
        )

        self.tray = Tray(
            8, 19, self.paint_recent, count=len(self.recent), mark=False, height=20
        )
        self.tray.cell_hint = lambda i: (
            f"RECENT STAMP {i + 1} (KEY {i + 1})"
            if i < len(self.recent)
            else "EMPTY: STAMPS YOU PICK APPEAR HERE"
        )
        self.tray.selected = 0
        self.tray.bind(
            selected=lambda _, i: (
                self.set_stamp(self.recent[i]) if i is not None else None
            )
        )

        return Panel(
            "TILES FROM IMAGE",
            Column(view, self.tray, align="start"),
            header=[self.source_index, Fill(), zoom],
            foldable=True,
            grow=1,
        )

    def imgsrc(self):
        src = pyxel.tilemaps[self.index.value].imgsrc
        return src if isinstance(src, int) else 0

    def bank(self):
        return pyxel.images[self.imgsrc()]

    def map_size(self):
        tm = pyxel.tilemaps[self.index.value]
        return tm.width, tm.height

    def bank_size(self):
        return self.bank().width // 8, self.bank().height // 8

    def overview_color(self, x, y):
        tx, ty = pyxel.tilemaps[self.index.value].pget(x, y)
        return self.bank().pget(tx * 8 + 3, ty * 8 + 3)

    def _show_map(self):
        w, h = self.map_size()
        self.size_label.text = f"{w}X{h} CELLS"
        self.size_button.text = f"{w}X{h}"
        self.size_label.visible, self.size_button.visible = not self.adv, self.adv
        self.source_index.value = self.imgsrc()

    # Event handlers

    def __on_view_pick(self, _, u, v):
        tx, ty = pyxel.tilemaps[self.index.value].pget(u, v)
        self.set_stamp((tx, ty, 1, 1))
        self.show_message(f"PICKED TILE {tx},{ty}")

    # Drawing

    def paint_map(self, g, x, y, u, v, w, h, zoom):
        sample.art_pal(g)
        pw, ph = w * 8, h * 8
        tm = pyxel.tilemaps[self.index.value]
        g.bltm(
            x + pw * (zoom - 1) / 2,
            y + ph * (zoom - 1) / 2,
            tm,
            u * 8,
            v * 8,
            pw,
            ph,
            None,
            0,
            zoom,
        )
        g.pal()

    def paint_bank(self, g, x, y, u, v, w, h, zoom):
        sample.art_pal(g)
        pw, ph = w * 8, h * 8
        g.blt(
            x + pw * (zoom - 1) / 2,
            y + ph * (zoom - 1) / 2,
            self.bank(),
            u * 8,
            v * 8,
            pw,
            ph,
            None,
            0,
            zoom,
        )
        g.pal()

    def paint_recent(self, g, i, x, y, w, h, state):
        g.rect(x, y, w, h, 0)
        if i >= len(self.recent):
            return

        tx, ty, sw, sh = self.recent[i]
        zoom = 2 if (sw, sh) == (1, 1) else 1
        pw, ph = min(sw * 8 * zoom, 16), min(sh * 8 * zoom, 16)
        sample.art_pal(g)
        g.blt(
            x + (w - pw) // 2 + pw // zoom * (zoom - 1) / 2,
            y + (h - ph) // 2 + ph // zoom * (zoom - 1) / 2,
            self.bank(),
            tx * 8,
            ty * 8,
            pw // zoom,
            ph // zoom,
            None,
            0,
            zoom,
        )
        g.pal()

        if state.selected:
            g.rectb(x + (w - 18) // 2, y, 18, 18, g.theme.face)
