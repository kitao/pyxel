import pyxel

from .components import (
    PanelColumn,
    Surface,
    Well,
    button,
    choice,
    number,
    panel,
    tool_group,
    viewport,
)
from .ui import Panel, SelectionGrid, Widget

TOOLS = ("select", "pencil", "rectb", "rect", "circb", "circ", "bucket", "pick", "hand")


class ColorPanel(Panel):
    def __init__(self, count, selected, choose):
        super().__init__(
            0, 0, 172, 64, title="Palette", collapsible=True, name="Palette"
        )
        well = self.body.add_widget(Well(6, 4, 130, 34))
        self.grid = well.add_widget(
            SelectionGrid(
                1,
                1,
                128,
                32,
                items=range(count),
                columns=8,
                cell_width=16,
                cell_height=16,
                paint=self.paint_color,
                name="Colors",
            )
        )
        self.grid.value = selected
        self.grid.bind(on_select=lambda _, color: choose(color))

    def resize_colors(self, count, selected):
        grid = self.grid
        grid.items = tuple(range(count))
        grid.value = selected
        grid.columns, grid.cell_width = (8, 16) if count <= 16 else (16, 8)
        grid.cell_height = grid.cell_width
        grid.height = ((count + grid.columns - 1) // grid.columns) * grid.cell_height
        grid.parent.height = grid.height + 2
        self.expanded_height = grid.height + 32

    def paint_color(self, c, i, x, y, w, h, selected):
        size = w * 4 // 5
        edge = (w - size) // 2
        c.frame(x + edge, y + edge, size, size, 16 + i)
        if selected:
            c.frame(x + edge - 1, y + edge - 1, size + 2, size + 2, None, 7, 2)


class CanvasPage(Widget):
    paint_outset = (1, 1)
    overflow_shadow = True
    cell_size = 1
    before = False

    def __init__(self, app, name, title, zoom, tool, tools, *, grid=False):
        super().__init__(0, 0, 480, 315, name=name)
        self.app = app
        self.bank = 0
        self.zoom, self.tool, self.grid = zoom, tool, grid
        self.mark = self.last = None
        self.main = p = panel(self, 4, 0, 296, 315, title)
        x = 10 + len(title) * 4
        self.bank_field = number(
            p.header, x - 1, 4, 0, 0, len(self.banks) - 1, self.set_bank, name="Bank"
        )
        self.build_header(p, x)
        choice(
            p.header,
            259,
            4,
            [(v, f"{v}X") for v in (1, 2, 4, 8, 16)],
            self.zoom,
            self.set_zoom,
            name="Zoom",
        )
        self.tools = tool_group(
            p.body,
            6,
            4,
            tools,
            self.tool,
            self.select_tool,
        )
        self.view, self.art = viewport(
            p.body,
            24,
            4,
            256,
            256,
            1,
            1,
            self.draw_canvas,
            self.pointer,
            finish=self.release,
            cancel=self.cancel,
            name=title + " canvas",
        )
        self.art.mouse_buttons = (0, pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT)
        self.art.cursor = self.cursor_shape()
        self.column = self.add_widget(PanelColumn(304, 0, 172, 315))

    @property
    def banks(self):
        return pyxel.images

    @property
    def resource(self):
        return self.banks[self.bank]

    def refresh_counts(self):
        self.bank_field.max = len(self.banks) - 1
        self.set_bank(min(self.bank, self.bank_field.max))

    def set_bank(self, bank):
        if self.bank != bank:
            self.mark = None
        self.bank = self.bank_field.value = bank
        self.set_zoom(self.zoom)

    def refresh_mode(self):
        pass

    def set_zoom(self, zoom):
        old, self.zoom = self.zoom, zoom
        unit = zoom * self.cell_size
        self.art.width = self.view.content_width = self.resource.width * unit
        self.art.height = self.view.content_height = self.resource.height * unit
        self.view.scroll_to(
            self.view.scroll_x * zoom / old, self.view.scroll_y * zoom / old
        )

    def cursor_shape(self):
        return (
            self.tool if self.tool in ("pencil", "pick", "hand", "bucket") else "corner"
        )

    def select_tool(self, key):
        self.tool = key
        self.tools.value = key
        self.art.cursor = self.cursor_shape()

    def draw_canvas(self, c, surface):
        zoom, view = self.zoom, self.view
        unit = zoom * self.cell_size
        u = view.scroll_x // unit * self.cell_size
        v = view.scroll_y // unit * self.cell_size
        cols = min(
            (view.width // unit + 1) * self.cell_size,
            self.resource.width * self.cell_size - u,
        )
        rows = min(
            (view.height // unit + 1) * self.cell_size,
            self.resource.height * self.cell_size - v,
        )
        if cols <= 0 or rows <= 0:
            return
        c.rect(u * zoom, v * zoom, cols * zoom, rows * zoom, 0)
        if not self.before:
            for i in range(self.app.color_count):
                c.pal(i, 16 + i)
        self.draw_bank(
            c,
            u * zoom + cols * (zoom - 1) / 2,
            v * zoom + rows * (zoom - 1) / 2,
            u,
            v,
            cols,
            rows,
        )
        c.pal()
        step = zoom * 8
        if self.grid and step >= 8:
            for x in range(
                view.scroll_x // step * step, view.scroll_x + view.width, step
            ):
                if x > view.scroll_x:
                    c.line(x, view.scroll_y, x, view.scroll_y + view.height - 1, 5)
            for y in range(
                view.scroll_y // step * step, view.scroll_y + view.height, step
            ):
                if y > view.scroll_y:
                    c.line(view.scroll_x, y, view.scroll_x + view.width - 1, y, 5)

        self.draw_selection(c, unit)
        if self.mark:
            x, y = self.mark
            c.rectb(x * unit, y * unit, unit, unit, 7)

    def draw_bank(self, c, x, y, u, v, width, height):
        c.blt(x, y, self.bank, u, v, width, height, None, 0, self.zoom)

    def draw_selection(self, c, unit):
        pass

    def pointer(self, e, w):
        unit = self.zoom * self.cell_size
        x, y = e.x // unit, e.y // unit
        if e.kind == "pointer_down":
            if self.last is not None:
                return
            self.last = (e.pointer, e.x, e.y)
            self.start = x, y
            self.panning = self.tool == "hand" or e.button == pyxel.MOUSE_BUTTON_RIGHT
            self.right = e.button == pyxel.MOUSE_BUTTON_RIGHT
            self.drag_origin = e.x - self.view.scroll_x, e.y - self.view.scroll_y
            self.pan_origin = self.view.scroll_x, self.view.scroll_y
            self.moved = False
        if self.last is None or self.last[0] != e.pointer:
            return
        _, px, py = self.last
        if self.panning:
            if e.kind == "pointer_move":
                dx = self.drag_origin[0] - (e.x - self.view.scroll_x)
                dy = self.drag_origin[1] - (e.y - self.view.scroll_y)
                self.moved |= max(abs(dx), abs(dy)) > 1
                self.view.scroll_to(self.pan_origin[0] + dx, self.pan_origin[1] + dy)
        elif w.inside(e.x, e.y):
            self.mark = (x, y)
            if self.tool == "pick":
                self.pick(self.resource.pget(x, y))

            else:
                self.edit_cell(x, y, px, py, unit)
        self.last = (e.pointer, e.x, e.y)
        if self.panning and self.moved:
            self.art.cursor = "grab"

    def release(self, e, w):
        if self.last and self.last[0] == e.pointer:
            if self.right and not self.moved and w.inside(e.x, e.y):
                unit = self.zoom * self.cell_size
                self.pick(self.resource.pget(e.x // unit, e.y // unit))
            self.finish_edit()

    def finish_edit(self):
        self.last = None
        self.art.cursor = self.cursor_shape()
        return True

    def cancel(self, e, w):
        if self.last and self.last[0] == e.pointer:
            self.last = None
            self.art.cursor = self.cursor_shape()

    def pick(self, color):
        self.set_color(color % self.app.color_count)

    def set_color(self, color):
        self.color = color
        self.color_panel.grid.value = color


class EditableCanvasPage(CanvasPage):
    size_unit = "PX"
    size_width = 39
    resizable = False

    def __init__(self, app, name, zoom, tool, *, grid=False):
        self.selection = self.old_selection = None
        self.stroke = {}
        self.actions = {}
        self.copied = False
        self.undo_steps = []
        self.redo_steps = []
        super().__init__(app, name, name.title(), zoom, tool, TOOLS, grid=grid)

    def build_header(self, panel, x):
        self.size_button = button(
            panel.header,
            x + 28,
            4,
            lambda: self.app.resize(self),
            text="",
            width=self.size_width,
            flat=True,
        )
        self.size_button.text_color = 5
        self.grid_button = button(
            panel.header, 242, 4, self.toggle_grid, icon="grid", hint="Toggle grid"
        )
        self.grid_button.latched = self.grid

    def add_edit_buttons(self, x):
        for key in ("copy", "cut", "paste", "fliph", "flipv", "rotate"):
            self.actions[key] = button(
                self.main.body,
                x,
                274,
                lambda k=key: self.edit_action(k),
                icon=key,
                hint=key.title(),
            )
            x += 23 if key in ("paste", "rotate") else 16
        self.sync_actions()
        return x

    def add_overview(self, width):
        p = panel(self.column, 0, 0, 172, width + 32, "Overview", fold=True)
        well = p.body.add_widget(Well(6, 4, width + 2, width + 2))
        well.add_widget(
            Surface(
                1,
                1,
                width,
                width,
                self.paint_overview,
                action=self.go_overview,
                name="Overview map",
            )
        )
        p.body.add_widget(Surface(5, 3, width + 4, width + 4, self.paint_view_frame))

    def refresh_mode(self):
        active = self.app.advanced and self.resizable
        self.size_button.enabled = active
        self.size_button.flat = not active
        self.size_button.width = 47 if active else self.size_width
        self.size_button.text = f"{self.resource.width}X{self.resource.height}" + (
            "" if active else " " + self.size_unit
        )

    def set_bank(self, bank):
        if bank != self.bank:
            self.selection = None
            self.stroke.clear()
            self.sync_actions()
        super().set_bank(bank)
        self.refresh_mode()

    def draw_selection(self, c, unit):
        for (x, y), value in self.stroke.items():
            self.draw_cell(c, x, y, value)
        if self.selection:
            left, top, right, bottom = self.selection
            c.rectb(
                left * unit,
                top * unit,
                (right - left + 1) * unit,
                (bottom - top + 1) * unit,
                7,
            )

    def pointer(self, e, w):
        if e.kind == "pointer_down" and self.last is None:
            self.old_selection = self.selection
        super().pointer(e, w)

    def edit_cell(self, x, y, px, py, unit):
        if self.tool == "select":
            sx, sy = self.start
            self.selection = min(sx, x), min(sy, y), max(sx, x), max(sy, y)
            self.sync_actions()
            return
        value = self.brush_value
        if self.tool in ("rect", "rectb", "circ", "circb"):
            self.stroke.clear()
            sx, sy = self.start
            l, r = sorted((sx, x))
            t, b = sorted((sy, y))
            if self.tool.startswith("circ"):
                mask = pyxel.Image(r - l + 1, b - t + 1)
                draw = mask.elli if self.tool == "circ" else mask.ellib
                draw(0, 0, mask.width, mask.height, 1)
                for j in range(mask.height):
                    for i in range(mask.width):
                        if mask.pget(i, j):
                            self.stroke[l + i, t + j] = value
            else:
                for j in range(t, b + 1):
                    for i in range(l, r + 1):
                        if self.tool == "rect" or i in (l, r) or j in (t, b):
                            self.stroke[i, j] = value
        else:
            x0, y0 = (px // unit, py // unit) if self.art.inside(px, py) else (x, y)
            distance = max(abs(x - x0), abs(y - y0), 1)
            for i in range(distance + 1):
                xx = round(x0 + (x - x0) * i / distance)
                yy = round(y0 + (y - y0) * i / distance)
                if (
                    0 <= xx < self.art.width // unit
                    and 0 <= yy < self.art.height // unit
                ):
                    self.stroke[xx, yy] = value

    def finish_edit(self):
        if self.stroke:
            self.commit_cells(self.stroke)
            self.stroke.clear()
        return super().finish_edit()

    def cancel(self, e, w):
        if self.last and self.last[0] == e.pointer:
            self.selection = self.old_selection
            self.stroke.clear()
            self.sync_actions()
        super().cancel(e, w)

    def commit_cells(self, cells):
        obj = self.resource
        updates = [
            (x, y, obj.pget(x, y), value)
            for (x, y), value in cells.items()
            if obj.pget(x, y) != value
        ]
        if updates:
            self.undo_steps.append((self.bank, updates))
            self.redo_steps.clear()
            self.apply_cells(obj, updates, True)

    def forget_bank_history(self, bank):
        for steps in (self.undo_steps, self.redo_steps):
            steps[:] = [step for step in steps if step[0] != bank]

    def prune_history(self):
        count = len(self.banks)
        for steps in (self.undo_steps, self.redo_steps):
            steps[:] = [step for step in steps if step[0] < count]

    def undo(self, redo=False):
        source, dest = (
            (self.redo_steps, self.undo_steps)
            if redo
            else (self.undo_steps, self.redo_steps)
        )
        if source:
            bank, changes = source.pop()
            self.set_bank(bank)
            self.apply_cells(self.resource, changes, redo)
            dest.append((bank, changes))
        return True

    def apply_cells(self, resource, changes, forward):
        for x, y, old, new in changes:
            resource.pset(x, y, new if forward else old)
        self.app.invalidate_art()

    def paste_at_focus(self, source):
        left, top = self.mark or (
            self.view.scroll_x // (self.zoom * self.cell_size),
            self.view.scroll_y // (self.zoom * self.cell_size),
        )
        w = min(source.width, self.resource.width - left)
        h = min(source.height, self.resource.height - top)
        self.commit_cells(
            {(left + x, top + y): source.pget(x, y) for y in range(h) for x in range(w)}
        )

    def toggle_grid(self):
        self.grid = not self.grid
        self.grid_button.latched = self.grid

    def edit_action(self, key):
        if key in ("copy", "cut"):
            self.copied = True
        self.sync_actions()
        self.app.message(key.upper() + " PREVIEW")

    def sync_actions(self):
        for key, b in self.actions.items():
            b.enabled = (
                self.copied
                if key == "paste"
                else key == "source" or self.selection is not None
            )

    def overview_sampler(self):
        return self.resource.pget

    def paint_overview(self, c, w):
        key = (self.name, self.bank, w.width)
        if key not in self.app.overviews:
            n = w.width
            img = pyxel.Image(n, n)
            obj = self.resource
            divisor = max(1, (max(obj.width, obj.height) + n - 1) // n)
            sample = self.overview_sampler()
            for j in range(n):
                for i in range(n):
                    counts = {}
                    for y in range(j * divisor, min(obj.height, (j + 1) * divisor)):
                        for x in range(i * divisor, min(obj.width, (i + 1) * divisor)):
                            color = sample(x, y)
                            if color:
                                counts[color] = counts.get(color, 0) + 1
                    img.pset(i, j, 16 + (max(counts, key=counts.get) if counts else 0))
            self.app.overviews[key] = img
        c.blt(0, 0, self.app.overviews[key], 0, 0, w.width, w.height)

    def paint_view_frame(self, c, w):
        size = w.width - 4
        unit = self.cell_size * self.zoom
        divisor = max(
            1, (max(self.resource.width, self.resource.height) + size - 1) // size
        )
        scale = unit * divisor
        x, y = self.view.scroll_x // scale, self.view.scroll_y // scale
        width, height = (
            max(1, self.view.width // scale),
            max(1, self.view.height // scale),
        )
        c.rectb(x, y, width + 4, height + 4, 7)
        c.rectb(x + 1, y + 1, width + 2, height + 2, 1)

    def go_overview(self, e, w):
        self.view.scroll_to(
            e.x * self.art.width / w.width - self.view.width / 2,
            e.y * self.art.height / w.height - self.view.height / 2,
        )
