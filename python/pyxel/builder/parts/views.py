# Zoomed views of pixels and cells, and the overview that steers them.

import pyxel

from ..ui import Property, ScrollView, Widget

TOOL_CURSORS = {
    "select": "corner",
    "pencil": "pencil",
    "rectb": "corner",
    "rect": "corner",
    "circb": "corner",
    "circ": "corner",
    "bucket": "bucket",
    "pick": "pick",
    "hand": "hand",
}


# Units of a source shown zoomed, as the content of a ScrollView. A unit is a
# pixel (cell=1) or a tile (cell=8). size() gives the source size in units, and
# paint(g, x, y, u, v, w, h, zoom) draws units u, v, w x h with their top left
# at local pixel x, y. The view reacts to the tool: select drags a selection
# and reports select(selection) on release, pick reports pick(u, v), bucket
# reports draw(tool) on press, and the other drawing tools on release.
class PixelView(Widget):
    # Variables:
    #   zoom
    #   tool
    #   grid
    #   selection
    #
    # Events:
    #   select (selection)
    #   pick (u, v)
    #   draw (tool)

    events = ("select", "pick", "draw")
    zoom = Property(1)
    tool = Property("select")
    grid = Property(False)
    selection = Property(None)  # (u, v, w, h) in units
    selection_style = "dashed"  # Or "frame", the viewport marker
    deselects_on_click = True  # Whether a click without a drag clears it

    def __init__(self, size, paint, *, cell=1, zoom=1, tool="select", **kw):
        super().__init__(**kw)
        self.source_size, self.paint, self.cell = size, paint, cell
        self.zoom, self.tool = zoom, tool
        self.hover_unit = None
        self._drag = None
        self._frames = 0  # Moves the selection's dashes

    @property
    def unit(self):
        return self.zoom * self.cell

    @property
    def view(self):
        for node in self.ancestors():
            if isinstance(node, ScrollView):
                return node
        return None

    @property
    def mouse_buttons(self):
        return () if self.tool == "hand" else (pyxel.MOUSE_BUTTON_LEFT,)

    def preferred_size(self):
        w, h = self.source_size()
        return w * self.unit, h * self.unit

    def unit_at(self, x, y):
        w, h = self.source_size()
        u, v = x // self.unit, y // self.unit
        return (u, v) if 0 <= u < w and 0 <= v < h else None

    def clamp_unit(self, x, y):
        w, h = self.source_size()
        return max(0, min(w - 1, x // self.unit)), max(0, min(h - 1, y // self.unit))

    def cursor_at(self, x, y):
        return TOOL_CURSORS.get(self.tool)

    # Event handlers

    def on_pointer_hover(self, e):
        self.hover_unit = self.unit_at(e.x, e.y)

    def on_pointer_leave(self, e):
        self.hover_unit = None

    def on_pointer_down(self, e):
        if self._drag is not None:
            return True
        unit = self.unit_at(e.x, e.y)
        if unit is None:
            return True

        if self.tool == "pick":
            self.dispatch("pick", *unit)
        elif self.tool == "select":
            self._drag = (e.pointer.id, unit, self.selection)
            self.selection = (*unit, 1, 1)
        elif self.tool == "bucket":
            self.dispatch("draw", self.tool)
        else:
            self._drag = (e.pointer.id, unit, None)
        return True

    def on_pointer_move(self, e):
        if self._drag is None or self._drag[0] != e.pointer.id:
            return True
        if self.tool == "select":
            view = self.view
            if view is not None:
                vx, vy = (
                    e.x - view.scroll_x + view.viewport.x,
                    e.y - view.scroll_y + view.viewport.y,
                )
                view.edge_scroll(vx, vy)
            u0, v0 = self._drag[1]
            u1, v1 = self.clamp_unit(e.x, e.y)
            self.selection = (
                min(u0, u1),
                min(v0, v1),
                abs(u1 - u0) + 1,
                abs(v1 - v0) + 1,
            )
        return True

    def on_pointer_up(self, e):
        if self._drag is None or self._drag[0] != e.pointer.id:
            return True
        _, start, _ = self._drag
        self._drag = None
        if self.tool == "select":
            single = self.selection and self.selection[2:] == (1, 1)
            clicked = single and self.unit_at(e.x, e.y) == start
            if clicked and self.deselects_on_click:
                self.selection = None
            self.dispatch("select", self.selection)
        else:
            self.dispatch("draw", self.tool)
        return True

    def on_pointer_cancel(self, e):
        if self._drag is not None and self._drag[0] == e.pointer.id:
            if self.tool == "select":
                self.selection = self._drag[2]
            self._drag = None
        return True

    def on_update(self):
        self._frames += 1

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        unit = self.unit
        w, h = self.source_size()
        cx, cy, cw, ch = g.clip_rect
        ox, oy = g.origin
        u0, v0 = max(0, (cx - ox) // unit), max(0, (cy - oy) // unit)
        u1 = min(w, (cx + cw - ox) // unit + 1)
        v1 = min(h, (cy + ch - oy) // unit + 1)
        if u1 <= u0 or v1 <= v0:
            return

        g.rect(u0 * unit, v0 * unit, (u1 - u0) * unit, (v1 - v0) * unit, 0)
        self.paint(g, u0 * unit, v0 * unit, u0, v0, u1 - u0, v1 - v0, self.zoom)

        if self.grid and unit >= 8:
            step = 8 * self.zoom if self.cell == 1 else unit
            for gx in range(-(-u0 * unit // step) * step, u1 * unit, step):
                if gx > 0:
                    g.vline(gx, v0 * unit, (v1 - v0) * unit, theme.secondary)
            for gy in range(-(-v0 * unit // step) * step, v1 * unit, step):
                if gy > 0:
                    g.hline(u0 * unit, gy, (u1 - u0) * unit, theme.secondary)

        if self.selection:
            su, sv, sw, sh = self.selection
            x, y = su * unit, sv * unit
            if self.selection_style == "frame":
                view_frame(g, x, y, sw * unit, sh * unit)
            else:
                phase = self._frames // 8
                g.dashed_rect(x, y, sw * unit, sh * unit, theme.face, theme.ink, phase)

        hover = self.hover_unit
        if hover and self._drag is None and self.tool not in ("hand", "pick", "select"):
            g.rectb(
                hover[0] * unit,
                hover[1] * unit,
                unit,
                unit,
                theme.face if unit >= 4 else theme.ink,
            )


# The whole of a source, reduced to one pixel per divisor() units of a
# PixelView, with the part in view framed; press or drag to move the view
# there. picture() gives the reduced image, and palette(g) maps its colors.
class Overview(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, picture, divisor, pixel_view, *, palette, **kw):
        super().__init__(**kw)
        self.picture, self.divisor, self.pixel_view = picture, divisor, pixel_view
        self.palette = palette

    def preferred_size(self):
        img = self.picture()
        return img.width + 2, img.height + 2

    def hint_at(self, x, y):
        d = self.divisor()
        return self.hint.format(x=(x - 1) * d, y=(y - 1) * d)

    # Helpers

    def _move_to(self, x, y):
        pv = self.pixel_view
        view = pv.view
        d = self.divisor()  # One overview pixel is d units of the view
        unit = pv.unit
        cx, cy = (x - 1) * d * unit, (y - 1) * d * unit
        view.scroll_to(cx - view.view_width // 2, cy - view.view_height // 2)

    # Event handlers

    def on_pointer_down(self, e):
        self._move_to(e.x, e.y)
        return True

    def on_pointer_move(self, e):
        if e.pointer and e.pointer.owner is self:
            self._move_to(e.x, e.y)
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        img = self.picture()
        g.frame(0, 0, self.width, self.height, theme.ink, 0)
        self.palette(g)
        g.blt(1, 1, img, 0, 0, img.width, img.height)
        g.pal()

        pv = self.pixel_view
        view = pv.view
        d = self.divisor()
        unit = pv.unit
        x, y = view.scroll_x // unit // d, view.scroll_y // unit // d
        w = max(1, view.view_width // unit // d)
        h = max(1, view.view_height // unit // d)
        view_frame(g, 1 + x, 1 + y, w, h)


# A viewport marker: a light outer line and a dark inner one
def view_frame(g, x, y, w, h):
    theme = g.theme
    g.rectb(x - 2, y - 2, w + 4, h + 4, theme.face)
    g.rectb(x - 1, y - 1, w + 2, h + 2, theme.ink)
