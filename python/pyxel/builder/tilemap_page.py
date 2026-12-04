from collections import Counter

import pyxel

from .canvas_page import EditableCanvasPage
from .components import button, choice, number, panel, viewport
from .ui import SelectionGrid


class TilemapPage(EditableCanvasPage):
    cell_size = 8
    size_unit = "CELLS"
    size_width = 51

    def __init__(self, app):
        self.stamp = (1, 12)
        self.stamp_size = (2, 2)
        self._tile_counts = {}
        super().__init__(app, "tilemap", 2, "pencil")
        x = self.add_edit_buttons(6)
        self.actions["source"] = button(
            self.main.body,
            x,
            274,
            lambda: self.app.jump("image"),
            icon="source",
            hint="Source",
        )
        self.add_overview(86)
        p = panel(self.column, 0, 0, 172, 193, "Tiles from Image", fold=True, fill=True)
        self.source_field = number(
            p.header,
            73,
            4,
            0,
            0,
            len(pyxel.images) - 1,
            self.set_source,
            name="Tile source",
        )
        self.source = 0
        self.source_zoom = 1
        choice(
            p.header,
            112,
            4,
            [(1, "1X"), (2, "2X"), (4, "4X")],
            1,
            self.source_scale,
        )
        self.source_view, self.source_art = viewport(
            p.body,
            6,
            4,
            150,
            129,
            256,
            256,
            self.paint_source,
            self.pick_stamp,
            finish=self.store_stamp,
            name="Tile source view",
        )
        self.recent = [
            (1, 12, 2, 2),
            (8, 1, 1, 1),
            (6, 13, 1, 1),
            (12, 13, 1, 1),
            (11, 14, 1, 1),
            (0, 12, 1, 3),
            (14, 0, 1, 1),
        ]
        self.tray = p.body.add_widget(
            SelectionGrid(
                6,
                147,
                153,
                20,
                items=range(8),
                columns=8,
                cell_width=19,
                cell_height=20,
                paint=self.paint_stamp,
            )
        )
        p.body.layout = self.layout_source
        self.tray.value = 0
        self.tray.bind(on_select=self.choose_stamp)
        self.source_panel = p
        self.set_zoom(self.zoom)

    @property
    def banks(self):
        return pyxel.tilemaps

    @property
    def brush_value(self):
        return self.stamp

    def import_art(self, path):
        self.paste_at_focus(pyxel.Tilemap.from_tmx(str(path), 0))

    def draw_bank(self, c, x, y, u, v, width, height):
        c.bltm(x, y, self.bank, u, v, width, height, None, 0, self.zoom)

    def draw_cell(self, c, x, y, value):
        tx, ty = value
        s = self.zoom
        c.blt(
            x * 8 * s + 4 * (s - 1),
            y * 8 * s + 4 * (s - 1),
            self.source,
            tx * 8,
            ty * 8,
            8,
            8,
            None,
            0,
            s,
        )

    def pick(self, value):
        self.stamp = value

    def overview_sampler(self):
        tilemap = self.resource
        src = tilemap.imgsrc
        image = pyxel.images[src] if isinstance(src, int) else src

        def sample(x, y):
            tx, ty = tilemap.pget(x, y)
            return image.pget(tx * 8 + 3, ty * 8 + 3)

        return sample

    def invalidate_overview(self):
        self._tile_counts.clear()

    def refresh_counts(self):
        super().refresh_counts()
        self.source_field.max = len(pyxel.images) - 1
        self.set_source(min(self.source, self.source_field.max))
        self._tile_counts.clear()

    def layout_source(self):
        panel = self.source_panel
        height = panel.height - 64
        self.tray.y = panel.height - 46
        view = self.source_view
        view.height = height
        view.parent.height = height + 2
        for bar in panel.body.children:
            if getattr(bar, "view", None) is view:
                if bar.vertical:
                    bar.height = height + 2
                else:
                    bar.y = height + 8

    def set_source(self, value):
        self.source = self.source_field.value = value
        self.source_scale(self.source_zoom)

    def source_scale(self, v):
        self.source_zoom = v
        self.source_art.width = self.source_view.content_width = (
            pyxel.images[self.source].width * v
        )
        self.source_art.height = self.source_view.content_height = (
            pyxel.images[self.source].height * v
        )

    def paint_source(self, c, w):
        s = self.source_zoom
        for i in range(self.app.color_count):
            c.pal(i, 16 + i)
        img = pyxel.images[self.source]
        c.blt(
            img.width * (s - 1) / 2,
            img.height * (s - 1) / 2,
            img,
            0,
            0,
            img.width,
            img.height,
            None,
            0,
            s,
        )
        c.pal()
        x, y = self.stamp
        c.rectb(
            x * 8 * s - 2,
            y * 8 * s - 2,
            self.stamp_size[0] * 8 * s + 4,
            self.stamp_size[1] * 8 * s + 4,
            7,
        )
        c.rectb(
            x * 8 * s - 1,
            y * 8 * s - 1,
            self.stamp_size[0] * 8 * s + 2,
            self.stamp_size[1] * 8 * s + 2,
            1,
        )

    def pick_stamp(self, e, w):
        x, y = (
            max(0, min(e.x, w.width - 1)) // (8 * self.source_zoom),
            max(0, min(e.y, w.height - 1)) // (8 * self.source_zoom),
        )
        if e.kind == "pointer_down":
            self._stamp_start = x, y
        sx, sy = self._stamp_start
        self.stamp = min(x, sx), min(y, sy)
        self.stamp_size = abs(x - sx) + 1, abs(y - sy) + 1
        current = (*self.stamp, *self.stamp_size)
        self.tray.value = self.recent.index(current) if current in self.recent else None

    def store_stamp(self, e, w):
        entry = (*self.stamp, *self.stamp_size)
        if entry not in self.recent:
            self.recent = [entry, *self.recent[:7]]
        self.tray.value = self.recent.index(entry)
        self.select_tool("pencil")

    def choose_stamp(self, _, index):
        if index < len(self.recent):
            *coords, width, height = self.recent[index]
            self.stamp, self.stamp_size = tuple(coords), (width, height)
        else:
            self.tray.value = (
                self.recent.index((*self.stamp, *self.stamp_size))
                if (*self.stamp, *self.stamp_size) in self.recent
                else None
            )

    def paint_stamp(self, c, item, x, y, w, h, sel):
        if item == 0:
            c.frame(0, 0, 153, h, 7)
        c.rect(x + 1, y + 1, w - 1, h - 2, 0)
        if item:
            c.line(x, y + 1, x, y + h - 2, 1)
        if item >= len(self.recent):
            return
        tx, ty, sw, sh = self.recent[item]
        z = 2 if (sw, sh) == (1, 1) else 1
        pw, ph = min(sw * 8 * z, 16), min(sh * 8 * z, 16)
        c.blt(
            x + 1 + (w - 1 - pw) // 2 + (pw // z) * (z - 1) / 2,
            y + 1 + (h - 2 - ph) // 2 + (ph // z) * (z - 1) / 2,
            self.source,
            tx * 8,
            ty * 8,
            pw // z,
            ph // z,
            None,
            0,
            z,
        )
        if sel:
            c.rectb(x + 1, y + 1, 18, 18, 7)

    def status(self):
        if self.bank not in self._tile_counts:
            obj = self.resource
            self._tile_counts[self.bank] = Counter(
                obj.pget(x, y) for y in range(obj.height) for x in range(obj.width)
            )
        x, y = self.stamp
        sw, sh = self.stamp_size
        n = sum(
            self._tile_counts[self.bank][(i, j)]
            for i in range(x, x + sw)
            for j in range(y, y + sh)
        )
        return f"TILEMAP {self.bank}   STAMP {sw}X{sh} AT {x},{y}  " + (
            f"IN {n} CELLS" if n else "NOT PLACED"
        )
