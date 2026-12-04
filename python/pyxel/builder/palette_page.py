import pyxel

from .canvas_page import CanvasPage, ColorPanel
from .components import Surface, button, label, number, panel
from .ui import Slider


class PalettePage(CanvasPage):
    def __init__(self, app):
        self.color = 12
        super().__init__(app, "palette", "Preview", 2, "pick", ("pick", "hand"))
        self.usage = label(self.main.body, 6, 274, "", width=260, color=5)
        self.color_panel = self.column.add_widget(
            ColorPanel(app.color_count, self.color, self.set_color)
        )
        self.build_rgb()
        self.set_zoom(self.zoom)

    def build_header(self, p, x):
        b = button(
            p.header,
            226,
            4,
            lambda: None,
            text="BEFORE",
            width=31,
            hint="Hold for original palette",
        )
        b.bind(pressed=lambda _, v: setattr(self, "before", v))

    def set_color(self, color):
        super().set_color(color)
        self.sync_rgb()

    def refresh_counts(self):
        super().refresh_counts()
        self.color = min(self.color, self.app.color_count - 1)
        self.color_panel.resize_colors(self.app.color_count, self.color)
        self.sync_rgb()

    def set_bank(self, bank):
        super().set_bank(bank)
        self.sync_rgb()

    def build_rgb(self):
        self.rgb_panel = p = panel(
            self.column, 0, 0, 172, 247, "Color 12", fold=True, fill=True
        )
        p.body.add_widget(Surface(6, 4, 154, 15, self.paint_comparison))
        self.fields = []
        self.sliders = []
        for i, ch in enumerate("RGB"):
            y = 24 + i * 20
            label(p.body, 6, y, ch)
            field = number(
                p.body, 13, y, 0, 0, 255, lambda v, k=i: self.change_rgb(k, v), name=ch
            )
            slider = p.body.add_widget(
                Slider(42, y + 2, 124, 11, min=0, max=255, value=0, name=ch + " slider")
            )
            slider.bind(value=lambda _, v, k=i: self.change_rgb(k, v))
            self.fields.append(field)
            self.sliders.append(slider)
        label(p.body, 6, 84, "HEX")
        self.hex = number(
            p.body,
            21,
            84,
            0,
            0,
            0xFFFFFF,
            self.set_rgb,
            width=29,
            base=16,
            step=False,
            name="Hex",
        )
        p.body.add_widget(
            Surface(6, 103, 160, 1, lambda c, w: c.rect(0, 0, w.width, 1, 13))
        )
        label(p.body, 6, 106, "USED IN", height=7)
        p.body.add_widget(Surface(6, 114, 160, 60, self.paint_usage))
        button(p.body, 6, 206, lambda: self.app.message("COLOR COPIED"), icon="copy")
        button(p.body, 22, 206, lambda: self.app.message("PASTE PREVIEW"), icon="paste")
        self.revert = button(
            p.body,
            45,
            206,
            lambda: self.set_rgb(self.app.original[self.color]),
            text="REVERT",
            width=47,
        )
        self.sync_rgb()

    def paint_usage(self, c, w):
        counts = self.app.usage(self.color)
        maximum = max(1, *counts)
        for i, count in enumerate(counts[:6]):
            y = 3 + i * 10
            c.text(0, y, f"IMAGE {i}", 5)
            size = count * 89 // maximum
            if size:
                c.rect(34, y, max(1, size), 5, 16 + self.color)
            c.text(34 + (size + 4 if count else 0), y, f"{count} PX", 5)

    def paint_comparison(self, c, w):
        c.frame(0, 0, 31, 15, self.color if self.color < 16 else 16 + self.color)
        c.frame(34, 0, 31, 15, 16 + self.color)
        c.text(68, 5, "BEFORE / NOW", 5)

    def set_rgb(self, v):
        self.app.modified = self.app.modified or pyxel.colors[16 + self.color] != v
        pyxel.colors[16 + self.color] = v
        self.sync_rgb()

    def change_rgb(self, k, value):
        if getattr(self, "_syncing", False):
            return
        shift = (2 - k) * 8
        self.set_rgb(
            (pyxel.colors[16 + self.color] & ~(255 << shift)) | (value << shift)
        )

    def sync_rgb(self):
        self._syncing = True
        rgb = pyxel.colors[16 + self.color]
        self.rgb_panel.caption.text = f"COLOR {self.color}"
        self.hex.value = rgb
        self.revert.enabled = rgb != self.app.original[self.color]
        for k in range(3):
            self.fields[k].value = self.sliders[k].value = (rgb >> (16 - k * 8)) & 255
        self.usage.text = f"COLOR {self.color} IS USED BY {self.app.usage(self.color)[self.bank]} PX IN IMAGE {self.bank}"
        self._syncing = False

    def status(self):
        rgb = self.app.original[self.color]
        new = pyxel.colors[16 + self.color]
        return f"PALETTE   COLOR {self.color}   {rgb:06X}" + (
            f" -> {new:06X}" if rgb != new else ""
        )
