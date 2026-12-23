import pyxel

from ..canvas import region
from ..ui import Button, Column, DropDown, Fill, HoldButton, Label, Panel, Row
from .common import sub_label

FLAG_COLORS = (10, 9, 8, 14, 15, 12, 3, 11)
_MIXED = 7
_TRANSPARENT = 255


class FlagButton(Button):
    # Variables:
    #   latched
    #   mixed
    #
    # Events:
    #   click

    mixed = False

    def __init__(self, index, **kw):
        super().__init__(str(index), width=18, **kw)
        self.color = FLAG_COLORS[index]

    def draw_content(self, g, ink, face, dy):
        g.frame(3, 4 + dy, 7, 7, ink, self.color)
        g.text(12, 5 + dy, self.text, ink)
        if self.mixed:
            g.hline(11, 11 + dy, 5, ink)


# A temporary plane per map. Only the tile coordinates belong to the project.
class CellFlags(Panel):
    # Variables:
    #   visible
    #
    # Events:
    #   none

    def __init__(self, page):
        self.page = page
        self.layers = {}
        self.brush = 0
        self.pen = 0
        self.preview = None
        self.invalidate()
        self.show_mask = HoldButton(
            "MASK", hint="HOLD TO SEE MATCHING CELLS AS LIGHT BLOCKS WITHOUT THE TILES"
        )
        self.filter = DropDown(
            [None, *range(8)],
            value=self.pen,
            format=lambda i: "ANY FLAG" if i is None else f"FLAG {i}",
            width=page.theme.long_width,
            hint=lambda: (
                "CHOOSE A FLAG TO SHOW AND PAINT, OR VIEW ALL FLAGS"
                if self.page.view.tool == "flag"
                else "SHOW CELLS WITH ANY FLAG OR ONE FLAG"
            ),
        )
        self.filter.bind(commit=lambda _, value: self.choose_pen(value))
        self.buttons = []
        for i in range(8):
            button = FlagButton(i, hint=lambda i=i: self.flag_hint(i))
            button.bind(click=lambda _, i=i: self.toggle(i))
            self.buttons.append(button)

        self.target = Label()
        self.view_status = sub_label()
        super().__init__(
            "FLAGS",
            Column(
                Row(*self.buttons, gap=2, align_self="center"),
                Row(self.target, Fill(), self.view_status),
                gap=1,
            ),
            header=[sub_label("NOT SAVED"), Fill(), self.show_mask, self.filter],
            visible=False,
        )

    @property
    def layer(self):
        return self.layers.get(self.page.index.value)

    def invalidate(self):
        self._shown = self._cache = self._view_key = None

    def read(self, area):
        if self.layer is not None:
            return region(self.layer, *area)
        return pyxel.Image(*area[2:])

    def write(self, area, patch):
        x, y, w, h = area
        bank = self.page.index.value
        if bank not in self.layers:
            self.layers[bank] = pyxel.Image(*self.page.map_size())
        self.layer.blt(x, y, patch, 0, 0, w, h)
        if not any(bytes(self.layer.data_ptr())):
            del self.layers[bank]
        self.invalidate()

    def needs_all_flags(self, area, patch):
        # History may restore a different bit from the one being edited.
        # Show the complete change without replacing the user's pen.
        if self.filter.value is None:
            return True
        previous = bytes(self.read(area).data_ptr())
        changed = bytes(patch.data_ptr())
        hidden = 255 ^ self.mask
        return any((a ^ b) & hidden for a, b in zip(previous, changed))

    def pick(self, x, y):
        if self.visible:
            self.brush = self.value_at(x, y)
            if self.brush:
                self.pen = self.brush.bit_length() - 1
                self._follow(self.brush)

    def choose_pen(self, index):
        if index is not None and self.page.view.tool == "flag":
            self.pen = index
            self.brush = 1 << index

    def _follow(self, bits):
        self.filter.value = bits.bit_length() - 1 if bits.bit_count() == 1 else None

    def follow_tool(self):
        view = self.page.view
        if not self.visible or view.selection:
            return
        if view.tool == "flag":
            self._follow(1 << self.pen)
        elif self.brush:
            self._follow(self.brush)

    def _pen_action(self, cell):
        return "CLEAR" if self.value_at(*cell) & (1 << self.pen) else "SET"

    def pen_label(self):
        if self.preview is not None:
            return f"{self._action} FLAG {self.pen}"
        hover = self.page.view.hover_unit
        if hover is None:
            return f"FLAG PEN {self.pen}"
        return f"{self._pen_action(hover)} FLAG {self.pen}"

    def begin_preview(self, stroke, pen):
        bits = 1 << self.pen if pen else self.brush
        self._action = self._pen_action(stroke.start) if pen else "SET"
        clear = self._action == "CLEAR"
        self._previous_filter = self.filter.value
        if self.filter.value is not None:
            self._follow(bits)
        # Fix the operation at the first cell, even when the path doubles back.
        self._operation = bytes(v & ~bits if clear else v | bits for v in range(256))
        self.update_preview(stroke)

    def update_preview(self, stroke):
        mask = stroke.marks or stroke.preview
        self.preview = self.read((0, 0, *self.page.map_size()))
        x, y, w, h = stroke.area
        patch = self.read(stroke.area)
        pixels = memoryview(patch.data_ptr()).cast("B")
        for i, mark in enumerate(bytes(region(mask, *stroke.area).data_ptr())):
            if mark == 1:
                pixels[i] = self._operation[pixels[i]]
        self.preview.blt(x, y, patch, 0, 0, w, h)
        self.invalidate()

    def end_preview(self, *, commit):
        if self.preview is None:
            return
        if not commit:
            self.filter.value = self._previous_filter
        self.preview = None
        self.invalidate()

    def value_at(self, x, y):
        return self.layer.pget(x, y) if self.layer else 0

    def preview_value(self, x, y):
        if self.preview is not None:
            return self.preview.pget(x, y)
        return self.value_at(x, y)

    def flag_hint(self, i):
        if not self.page.active_selection():
            if self.page.view.tool == "flag":
                return (
                    f"CHOOSE FLAG {i}. DRAG TO SET OR CLEAR IT WITHOUT CHANGING TILES"
                )
            if self.brush & (1 << i):
                return f"FLAG {i}: STOP ADDING WHEN DRAWING"
            return f"FLAG {i}: ADD WHEN DRAWING. SELECT CELLS TO EDIT"
        state = self.buttons[i]
        action = "CLEAR" if state.latched else "SET"
        prefix = "MIXED: " if state.mixed else ""
        return f"{prefix}{action} FLAG {i} ON SELECTED CELLS"

    def toggle(self, i):
        self.page.view.finish_drag()
        area = self.page.view.selection
        bit = 1 << i
        self.choose_pen(i)
        if area is None:
            if self.page.view.tool != "flag":
                self.brush ^= bit
            self._follow(self.brush)
            return

        patch = self.read(area)
        pixels = patch.data_ptr()
        values = bytes(pixels)
        clear = all(value & bit for value in values)
        table = bytes(v & ~bit if clear else v | bit for v in range(256))
        memoryview(pixels).cast("B")[:] = values.translate(table)
        self.page.set_flags(area, patch)
        self._follow(bit)

    def on_update(self):
        area = self.page.active_selection()
        pen = self.page.view.tool == "flag"
        self._update_view_status(area)
        point = self.page.view.pick_unit
        sample = self.value_at(*point) if point else None
        key = self.page.index.value, area, self.brush, pen, self.pen, sample
        if key == self._shown:
            return
        self._shown = key
        if sample is not None:
            self.target.text = f"PICK VALUE {sample}"
            common = used = sample
        elif area is None and pen:
            self.target.text = "DRAG TO SET OR CLEAR"
            common = used = 1 << self.pen
        elif area is None:
            self.target.text = (
                f"BRUSH VALUE {self.brush}" if self.brush else "ADD ON DRAW"
            )
            common = used = self.brush
        else:
            self.target.text = f"SELECTED {area[2]}X{area[3]}"
            common, used = 255, 0
            patch = region(self.preview, *area) if self.preview else self.read(area)
            for value in set(bytes(patch.data_ptr())):
                common &= value
                used |= value
            if used == common:
                self.target.text += f"  VALUE {used}"
            else:
                self.target.text += "  MIXED"
        for i, button in enumerate(self.buttons):
            button.latched = bool(common & (1 << i))
            button.mixed = bool((used ^ common) & (1 << i))

    def _update_view_status(self, area):
        x, y, w, h = self.page.view.visible_units()
        key = (
            self.page.index.value,
            self.filter.value,
            x,
            y,
            w,
            h,
            area,
            self.show_mask.pressed,
        )
        if key == self._view_key:
            return
        self._view_key = key
        if self.show_mask.pressed:
            self.view_status.text = "WHITE: ON"
            return
        self.view_status.text = "HOLD MASK"
        layer = self.preview or self.layer
        if area or w <= 0 or h <= 0:
            return
        values = set(bytes(region(layer, x, y, w, h).data_ptr())) if layer else {0}
        if self.filter.value is None and any(v.bit_count() > 1 for v in values):
            self.view_status.text = "WHITE: MIXED"
            return
        if all(v & self.mask for v in values):
            self.view_status.text = "ALL IN VIEW"
        elif not any(v & self.mask for v in values):
            self.view_status.text = "NONE IN VIEW"

    @property
    def mask(self):
        return 255 if self.filter.value is None else 1 << self.filter.value

    # Drawing

    def paint(self, g, u, v, w, h, unit):
        if not self.visible:
            return
        layer = self.preview or self.layer
        solid = self.show_mask.pressed
        if layer is None:
            if solid:
                g.rect(u * unit, v * unit, w * unit, h * unit, g.theme.ink)
            return

        key = (self.page.index.value, self.filter.value, unit, u, v, w, h, solid)
        if self._cache is None or self._cache[0] != key:
            cells = region(layer, u, v, w, h)
            pixels = memoryview(cells.data_ptr()).cast("B")
            if solid:
                colors = [g.theme.ink] + [g.theme.face] * 255
            else:
                colors = [_TRANSPARENT] + [_MIXED] * 255
                for i, color in enumerate(FLAG_COLORS):
                    colors[1 << i] = color
            pixels[:] = bytes(pixels).translate(
                bytes(colors[i & self.mask] for i in range(256))
            )
            self._cache = key, expand_marks(cells, unit, solid)
        _, marks = self._cache
        g.blt(u * unit, v * unit, marks, 0, 0, marks.width, marks.height, _TRANSPARENT)


def expand_marks(cells, unit, solid):
    if unit == 1:
        return cells
    w, h = cells.width, cells.height
    marks = pyxel.Image(w * unit, h * unit)
    # At overview scales each cell is already a dot. Enlarge the whole
    # layer in one blit, as for the temporary full-size mask.
    if solid or unit == 2:
        # Scale about an integer center, including for odd viewport sizes.
        w += w % 2
        h += h % 2
        marks.blt(
            w * (unit - 1) // 2, h * (unit - 1) // 2, cells, 0, 0, w, h, None, 0, unit
        )
        return marks

    marks.cls(_TRANSPARENT)
    size = min(8, unit // 4 + 2) if unit >= 8 else 2
    offset = (unit - size) // 2
    for i, color in enumerate(bytes(cells.data_ptr())):
        if color != _TRANSPARENT:
            x = i % w * unit + offset
            y = i // w * unit + offset
            marks.rect(x, y, size, size, color)
    return marks
