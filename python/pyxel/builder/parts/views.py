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


# Only interior grid lines. The view's frame already marks its boundaries.
def grid_lines(start, stop, spacing):
    return range((start // spacing + 1) * spacing, stop, spacing)


# Units of a source shown zoomed, as the content of a ScrollView. A unit is a
# pixel (cell=1) or a tile (cell=8). size() gives the source size in units, and
# paint(g, x, y, u, v, w, h, zoom) draws units u, v, w x h with their top left
# at local pixel x, y. The view reacts to the tool: select drags a selection
# on release, pick reports a unit, and drawing reports a cancellable stroke.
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
    #   stroke_begin (tool, unit, constrain)
    #   stroke_move (unit)
    #   stroke_end ()
    #   stroke_cancel ()

    events = (
        "select",
        "pick",
        "stroke_begin",
        "stroke_move",
        "stroke_end",
        "stroke_cancel",
    )
    focusable = True
    zoom = Property(1)
    tool = Property("select")
    grid = Property(False)
    selection = Property(None)  # (u, v, w, h) in units
    selection_style = "dashed"  # Or "frame", the viewport marker

    def __init__(
        self, size, paint, *, cell=1, zoom=1, tool="select", paint_brush=None, **kw
    ):
        super().__init__(**kw)
        self.source_size, self.paint, self.cell = size, paint, cell
        self.paint_brush = paint_brush
        self.zoom, self.tool = zoom, tool
        self.hover_unit = None
        self._drag = None
        self._frames = 0  # Moves the selection's dashes
        self.bind(tool=lambda *_: self.finish_drag(), zoom=self.__on_zoom_change)

    @property
    def unit(self):
        return int(self.zoom * self.cell)

    @property
    def grid_spacing(self):
        if self.cell != 1 and self.unit >= 8:
            return 1  # Each tile has its own boundary
        longest_side = max(self.source_size())
        spacing = 8
        while spacing * self.unit < 64 and spacing * 2 < longest_side:
            spacing *= 2
        return spacing

    @property
    def view(self):
        for node in self.ancestors():
            if isinstance(node, ScrollView):
                return node
        return None

    @property
    def mouse_buttons(self):
        return () if self.tool == "hand" else (pyxel.MOUSE_BUTTON_LEFT,)

    @property
    def yields_to_pan(self):
        return self.tool in ("hand", "pick")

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

    def center_on(self, x, y):
        view = self.view
        view.scroll_to(
            x * self.unit - view.view_width / 2, y * self.unit - view.view_height / 2
        )

    def reveal_units(self, x, y, w, h):
        view = self.view
        if self.shown and view.view_width and view.view_height:
            unit = self.unit
            view.viewport.reveal(x * unit, y * unit, w * unit, h * unit)

    def cursor_at(self, x, y):
        return TOOL_CURSORS.get(self.tool)

    # Event handlers

    def __on_zoom_change(self, *_):
        self.finish_drag()
        view = self.view
        if view is None:
            return
        old_x, old_y = view.unit
        w, h = self.source_size()
        cx = view.scroll_x / old_x + min(w, view.view_width / old_x) / 2
        cy = view.scroll_y / old_y + min(h, view.view_height / old_y) / 2
        view.unit = (self.unit, self.unit)
        self.center_on(cx, cy)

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

        if self.tool == "hand":
            return False
        self.request_focus()
        if self.tool == "pick" and e.device != "touch":
            self.dispatch("pick", *unit)
        else:
            self._drag = (e.pointer.id, self.tool, unit, self.selection)
            if self.tool == "select":
                self.selection = (*unit, 1, 1)
            elif self.tool != "pick":
                self.dispatch("stroke_begin", self.tool, unit, e.shift)
        return True

    def _drag_unit(self, e):
        view = self.view
        if view is None:
            return self.clamp_unit(e.x, e.y)
        local = e.at(view.viewport)
        return self.clamp_unit(
            view.scroll_x + max(0, min(view.view_width - 1, local.x)),
            view.scroll_y + max(0, min(view.view_height - 1, local.y)),
        )

    def _drag_to(self, unit):
        _, tool, start, _ = self._drag
        if tool == "select":
            u, v = start
            x, y = unit
            self.selection = min(u, x), min(v, y), abs(u - x) + 1, abs(v - y) + 1
        elif tool != "pick":
            self.dispatch("stroke_move", unit)

    def on_pointer_move(self, e):
        if self._drag is not None and self._drag[0] == e.pointer.id:
            if self.tool == "select" and self.view is not None:
                view = self.view
                local = e.at(view)
                view.edge_scroll(local.x, local.y)
            self._drag_to(self._drag_unit(e))
        return True

    def on_pointer_up(self, e):
        if self._drag is None or self._drag[0] != e.pointer.id:
            return True
        _, tool, start, _ = self._drag
        self._drag_to(self._drag_unit(e))
        if tool == "pick":
            self._drag = None
            if self.unit_at(e.x, e.y) == start:
                self.dispatch("pick", *start)
        else:
            self.finish_drag()
        return True

    def finish_drag(self):
        if self._drag is None:
            return False
        _, tool, _, _ = self._drag
        self._drag = None
        if tool == "select":
            self.dispatch("select", self.selection)
        elif tool != "pick":
            self.dispatch("stroke_end")
        return True

    def cancel_drag(self):
        if self._drag is None:
            return False
        _, tool, _, selection = self._drag
        self._drag = None
        if tool == "select":
            self.selection = selection
        elif tool != "pick":
            self.dispatch("stroke_cancel")
        return True

    def on_pointer_cancel(self, e):
        if self._drag is not None and self._drag[0] == e.pointer.id:
            self.cancel_drag()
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

        if self.grid:
            self._draw_grid(g, cx - ox, cy - oy, cw, ch)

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
            x, y = hover[0] * unit, hover[1] * unit
            if self.tool == "pencil" and self.paint_brush:
                self.paint_brush(g, x, y, *hover)
            else:
                g.rectb(x, y, unit, unit, theme.face if unit >= 4 else theme.ink)

    def _draw_grid(self, g, left, top, width, height):
        step = self.grid_spacing * self.unit
        for x in grid_lines(left, left + width - 1, step):
            g.vline(x, top, height, g.theme.secondary)
        for y in grid_lines(top, top + height - 1, step):
            g.hline(left, y, width, g.theme.secondary)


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
        w, h = self.pixel_view.source_size()
        return self.hint.format(
            x=max(0, min(w - 1, (x - 1) * d)), y=max(0, min(h - 1, (y - 1) * d))
        )

    # Helpers

    def _move_to(self, x, y):
        pv = self.pixel_view
        d = self.divisor()  # One overview pixel is d units of the view
        pv.center_on((x - 1) * d, (y - 1) * d)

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
        w = max(1, min(img.width - x, -(-view.view_width // (unit * d))))
        h = max(1, min(img.height - y, -(-view.view_height // (unit * d))))
        view_frame(g, 1 + x, 1 + y, w, h)


# A viewport marker: a light outer line and a dark inner one
def view_frame(g, x, y, w, h):
    theme = g.theme
    g.rectb(x - 2, y - 2, w + 4, h + 4, theme.face)
    g.rectb(x - 1, y - 1, w + 2, h + 2, theme.ink)
