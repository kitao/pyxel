import pyxel

from .canvas_page import ColorPanel, EditableCanvasPage
from .components import Surface, button


class ImagePage(EditableCanvasPage):
    resizable = True

    def __init__(self, app):
        self.color = 8
        super().__init__(app, "image", 8, "select", grid=True)
        self.ink = self.main.body.add_widget(Surface(6, 274, 31, 15, self.paint_ink))
        x = self.add_edit_buttons(45)
        self.source_button = button(
            self.main.body,
            x,
            274,
            self.open_color,
            icon="source",
            hint="Edit color in Palette",
        )
        self.color_panel = self.column.add_widget(
            ColorPanel(app.color_count, self.color, self.set_color)
        )
        self.add_overview(128)
        self.set_zoom(self.zoom)
        self.view.scroll_to(0, 64)

    @property
    def brush_value(self):
        return self.color

    def draw_cell(self, c, x, y, value):
        c.rect(x * self.zoom, y * self.zoom, self.zoom, self.zoom, 16 + value)

    def refresh_counts(self):
        super().refresh_counts()
        self.color = min(self.color, self.app.color_count - 1)
        self.color_panel.resize_colors(self.app.color_count, self.color)

    def refresh_mode(self):
        super().refresh_mode()
        self.source_button.visible = self.app.advanced

    def import_art(self, path):
        colors = list(pyxel.colors)
        try:
            pyxel.colors[:] = colors[16:]
            image = pyxel.Image.from_image(str(path))
        finally:
            pyxel.colors[:] = colors
        self.paste_at_focus(image)

    def status(self):
        return f"IMAGE {self.bank}   COLOR {self.color}"

    def open_color(self):
        self.app.jump("palette")
        self.app.page.set_color(self.color)

    def paint_ink(self, c, w):
        c.frame(0, 0, 31, 15, 7)
        c.rect(1, 1, 13, 13, 16 + self.color)
        c.line(14, 1, 14, 13, 1)
        c.text(16 + (14 - (len(str(self.color)) * 4 - 1)) // 2, 5, str(self.color), 1)
