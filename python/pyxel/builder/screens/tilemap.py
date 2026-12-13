import pyxel

from .. import sample
from ..parts.chrome import source_button
from ..parts.views import PixelView
from ..ui import Column, Fill, Gap, Panel, Row, ScrollView, Tray
from .common import (
    LEFT_WIDTH,
    TOOLS,
    canvas,
    grid_button,
    number,
    overview_panel,
    sub_label,
    tool_group,
    two_columns,
    zoom_choice,
)
from .graphics import GraphicsScreen

SAMPLE_STAMPS = [
    (1, 12, 2, 2),
    (8, 1, 1, 1),
    (6, 13, 1, 1),
    (12, 13, 1, 1),
    (11, 14, 1, 1),
    (0, 12, 1, 3),
    (14, 0, 1, 1),
]


class TilemapScreen(GraphicsScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, *, sample_stamps=False, **kw):
        index = number(0, len(pyxel.tilemaps) - 1, "TILEMAP NUMBER")
        view = PixelView(
            self.map_size,
            self.paint_map,
            cell=8,
            zoom=2,
            tool="pencil",
            paint_brush=self.paint_brush,
        )
        super().__init__(app, index, view, **kw)
        self.recent = list(SAMPLE_STAMPS) if sample_stamps else [(0, 0, 1, 1)]
        self.stamp = self.recent[0]
        self._stamp_source = self.imgsrc()
        self._saved_stamps = {}

        self.size_label = sub_label()
        zoom = zoom_choice([1 / 8, 1 / 4, 1 / 2, 1, 2, 4], 2)
        zoom.bind(value=lambda _, z: setattr(self.view, "zoom", z))
        grid = grid_button(self.view)

        tools = tool_group(TOOLS, self.view)
        self.source = source_button("IMAGE", "OPEN THE SOURCE TILE IN IMAGE")
        self.source.bind(click=lambda _: self.open_source())

        panel = Panel(
            "TILEMAP",
            Row(tools, canvas(self.view)),
            header=[
                self.index,
                Gap(4),
                self.size_label,
                Fill(),
                grid,
                zoom,
            ],
            footer=[*self.edit_footer(), Fill(), self.source],
            width=LEFT_WIDTH,
        )

        self.overview = overview_panel(
            self.view,
            self.overview_colors,
            self.map_size,
            (158, 120),
            "CELL {x},{y}: CLICK OR DRAG TO MOVE THE EDITING AREA",
            lambda: (self.index.value, self.imgsrc()),
            fold_direction="up",
        )
        self.add_child(two_columns(panel, self.overview, self.make_bank_panel()))

        self.view.bind(pick=self.__on_view_pick)
        self.index.bind(value=lambda *_: self.refresh_bank())
        self.refresh_bank()

    empty_cell = (0, 0)

    @property
    def resource(self):
        return pyxel.tilemaps[self.index.value]

    @property
    def brush(self):
        return self.stamp

    # Public methods

    def set_stamp(self, stamp):
        self.stamp = stamp
        self.bank_view.selection = stamp
        self.bank_view.reveal_units(*stamp)
        if stamp not in self.recent:
            self.recent.insert(0, stamp)
            del self.recent[8:]
            self.tray.count = len(self.recent)
        self.tray.selected = self.recent.index(stamp)

    def shortcut(self, e):
        i = e.key - pyxel.KEY_1
        if not (e.control or e.alt or e.shift) and 0 <= i < len(self.recent):
            self.set_stamp(self.recent[i])
            return True
        return super().shortcut(e)

    def open_source(self):
        image = self.app.screens["image"]
        if self.view.selection:
            tx, ty = self.resource.pget(*self.view.selection[:2])
            sw = sh = 1
        else:
            tx, ty, sw, sh = self.stamp
        x, y = tx * 8, ty * 8
        w = min(sw * 8, self.bank().width - x)
        h = min(sh * 8, self.bank().height - y)
        if w <= 0 or h <= 0:
            self.show_message(f"TILE {tx},{ty} IS OUTSIDE IMAGE {self.imgsrc()}")
            return
        image.index.value = self.imgsrc()
        image.view.selection = (x, y, w, h)
        self.app.jump("image", f"TILEMAP {self.index.value}")
        image.view.center_on(x + w / 2, y + h / 2)

    def restore_edit(self, target, state):
        if isinstance(target, int):
            self.index.value = target
            self.resource.imgsrc = state
            self.refresh_bank()
        else:
            super().restore_edit(target, state)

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
        self.source_index.bind(commit=self.__on_source_change)

        self.bank_view = PixelView(
            self.bank_size, self.paint_bank, cell=8, zoom=1, tool="select"
        )
        self.bank_view.selection_style = "frame"
        self.bank_view.selection = self.stamp
        self.bank_view.bind(select=self.__on_stamp_select)
        zoom = zoom_choice([1 / 2, 1, 2], 1, "ZOOM OF THE TILE SOURCE")
        zoom.bind(value=lambda _, z: setattr(self.bank_view, "zoom", z))
        view = ScrollView(self.bank_view, pan="right", grow=1, unit=(8, 8))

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
                self.set_stamp(self.recent[i])
                if i is not None and self.stamp != self.recent[i]
                else None
            )
        )

        return Panel(
            "TILES FROM IMAGE",
            Column(view, self.tray, align="center"),
            header=[self.source_index, Fill(), zoom],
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
        bank = self.bank()
        # A tilemap stores each image tile coordinate in 16 bits.
        return min((bank.width + 7) // 8, 65536), min((bank.height + 7) // 8, 65536)

    def overview_colors(self):
        tile_at, bank = self.resource.pget, self.bank()
        colors = {}

        def color(x, y):
            tile = tile_at(x, y)
            if tile not in colors:
                tx, ty = tile[0] * 8, tile[1] * 8
                colors[tile] = (
                    bank.pget(min(tx + 3, bank.width - 1), min(ty + 3, bank.height - 1))
                    if tx < bank.width and ty < bank.height
                    else 0
                )
            return colors[tile]

        return color

    def refresh_bank(self):
        w, h = self.map_size()
        self.size_label.text = f"{w}X{h} CELLS"
        self.source_index.value = self.imgsrc()
        self.refresh_tiles()

    def refresh_tiles(self):
        self.bank_view.cancel_drag()
        source = self.imgsrc()
        self.source.text = f"IMAGE {source}"
        if source != self._stamp_source:
            self._saved_stamps[self._stamp_source] = self.stamp, self.recent
            self.stamp, self.recent = self._saved_stamps.get(source, ((0, 0, 1, 1), []))
            self._stamp_source = source
        w, h = self.bank_size()
        self.recent = [
            st for st in self.recent if st[0] + st[2] <= w and st[1] + st[3] <= h
        ] or [(0, 0, 1, 1)]
        if self.stamp not in self.recent:
            self.stamp = self.recent[0]
        self.bank_view.selection = self.stamp
        self.bank_view.reveal_units(*self.stamp)
        self.tray.count = len(self.recent)
        self.tray.selected = self.recent.index(self.stamp)

    # Event handlers

    def __on_source_change(self, _, source):
        self.cancel_gesture()
        self.apply_edit(self.index.value, self.resource.imgsrc, source)

    def __on_stamp_select(self, _, stamp):
        self.set_stamp(stamp)
        self.view.tool = "pencil"

    def __on_view_pick(self, _, u, v):
        tx, ty = pyxel.tilemaps[self.index.value].pget(u, v)
        w, h = self.bank_size()
        if tx >= w or ty >= h:
            self.show_message(f"TILE {tx},{ty} IS OUTSIDE IMAGE {self.imgsrc()}")
            return
        self.set_stamp((tx, ty, 1, 1))
        self.show_message(f"PICKED TILE {tx},{ty}")

    # Drawing

    def paint_brush(self, g, x, y, u, v):
        tx, ty, sw, sh = self.stamp
        w, h = min(sw, self.resource.width - u), min(sh, self.resource.height - v)
        self.paint_bank(g, x, y, tx, ty, w, h, self.view.zoom)
        g.dashed_rect(
            x, y, w * self.view.unit, h * self.view.unit, g.theme.face, g.theme.ink
        )

    def paint_map(self, g, x, y, u, v, w, h, zoom):
        sample.art_pal(g)
        pw, ph = w * 8, h * 8
        tm = self.picture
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
