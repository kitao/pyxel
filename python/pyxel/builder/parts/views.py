# Zoomed views of pixels and cells, and the overview that steers them.

import pyxel

from ..ui import Property, ScrollView, ToolGroup, Widget, sync
from ..ui.icons import draw_cursor
from ..ui.widget import inside, intersect

FRAME_OUTSET = 2  # The viewport marker extends beyond the one-pixel well border.

TOOL_CURSORS = {
    "select": "corner",
    "pencil": "pencil",
    "line": "pencil",
    "flag": "pencil",
    "rectb": "corner",
    "rect": "corner",
    "circb": "corner",
    "circ": "corner",
    "bucket": "bucket",
    "replace": "replace",
    "pick": "pick",
    "hand": "hand",
}


# A tap selects the picker. Dragging it onto the canvas samples once
# and lets the grid restore the old tool when the drag starts.
class DrawingTools(ToolGroup):
    # Variables:
    #   value
    #
    # Events:
    #   activate (index)

    def __init__(self, tools, view):
        super().__init__(tools, value=view.tool)
        self.view = view
        # Leave 4 px at the panel edge and 3 px next to the canvas.
        self.offset_x = -1
        sync(self, "value", view, "tool")

    def on_pointer_down(self, e):
        index = self.cell_at(e.x, e.y)
        if index is not None and self.tools[index][0] == "pick":
            self.offer_drag(
                e, self.view, self.paint_picker if e.device == "touch" else None
            )
        return super().on_pointer_down(e)

    def paint_picker(self, g, x, y):
        draw_cursor(g, self.view.tool_cursor("pick"), x, y)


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
    #   stroke_begin (tool, unit, shift)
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
        self.paint_overlay = None
        self.preview_selection = lambda: self.selection
        self.can_move_selection = None
        self.select_block = None
        self.zoom, self.tool = zoom, tool
        self.zoom_control = None
        self.hover_unit = None
        self._hover_point = None
        self.brush_visible = True
        self._pick_unit = None
        self._drag = None
        self._pending_view = None
        self._view_size = (0, 0)
        self._frames = 0  # Moves the selection's dashes
        self.bind(tool=self.__on_tool_change, zoom=self.__on_zoom_change)

    @property
    def unit(self):
        return int(self.zoom * self.cell)

    @property
    def pick_unit(self):
        return self._pick_unit or (self.hover_unit if self.tool == "pick" else None)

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

    def layout(self):
        view = self.view
        if view is None:
            return
        previous = self._view_size
        self._view_size = view.view_width, view.view_height
        if self._pending_view:
            self._position_view(*self._pending_view)
        elif self._view_size != previous and self._selection_visible(view, *previous):
            self.reveal_units(*self.selection)

    def unit_at(self, x, y):
        w, h = self.source_size()
        u, v = x // self.unit, y // self.unit
        return (u, v) if 0 <= u < w and 0 <= v < h else None

    def visible_units(self):
        view, unit = self.view, self.unit
        width, height = self.source_size()
        x, y = view.scroll_x // unit, view.scroll_y // unit
        right = (view.scroll_x + view.view_width + unit - 1) // unit
        bottom = (view.scroll_y + view.view_height + unit - 1) // unit
        return x, y, min(width, right) - x, min(height, bottom) - y

    def clamp_unit(self, x, y):
        w, h = self.source_size()
        return max(0, min(w - 1, x // self.unit)), max(0, min(h - 1, y // self.unit))

    def center_on(self, x, y):
        self._position_view(x, y, None, None)

    def reveal_units(self, x, y, w, h):
        self._position_view(x, y, w, h)

    def _position_view(self, x, y, w, h):
        # Undo can change banks on a hidden screen. Defer positioning
        # only until the viewport has a size.
        view = self.view
        if view is None or not view.view_width or not view.view_height:
            self._pending_view = x, y, w, h
            return
        self._pending_view = None
        unit = self.unit
        if w is None:
            view.scroll_to(
                x * unit - view.view_width / 2, y * unit - view.view_height / 2
            )
            return
        if self.selection_style == "frame":
            view.viewport.reveal(x * unit - 3, y * unit - 3, w * unit + 6, h * unit + 6)
        # Give the actual cells priority if there is no room for the frame.
        view.viewport.reveal(x * unit, y * unit, w * unit, h * unit)

    @property
    def selection_visible(self):
        view = self.view
        return view is not None and self._selection_visible(
            view, view.view_width, view.view_height
        )

    def _selection_visible(self, view, width, height):
        if not self.selection or not width or not height:
            return False
        x, y, w, h = self.selection
        ux, uy = view.unit
        return (
            x * ux < view.scroll_x + width
            and (x + w) * ux > view.scroll_x
            and y * uy < view.scroll_y + height
            and (y + h) * uy > view.scroll_y
        )

    def _on_selection(self, unit):
        return (
            self.tool == "select"
            and self.can_move_selection
            and self.selection
            and unit
            and inside(self.selection, *unit)
            and self.selection[2:] not in ((1, 1), self.source_size())
            and self.can_move_selection()
        )

    def _single_target(self, unit):
        return (
            self.selection == (*unit, 1, 1)
            and self.can_move_selection
            and self.can_move_selection()
        )

    def cursor_at(self, x, y):
        if self._pick_unit:
            return self.tool_cursor("pick")
        if self._drag and self._drag[1] == "move":
            return "hand"
        if not self._drag and self._on_selection(self.unit_at(x, y)):
            return "hand"
        return self.tool_cursor(self.tool)

    def tool_cursor(self, tool):
        if tool == "hand":
            return "hand"
        if self.unit <= 2:
            return "point"
        # Leave the cell's center readable when inspecting an overlay.
        if self.paint_overlay:
            return "corner"
        return TOOL_CURSORS.get(tool)

    def drag_hint(self, pointer):
        if not self._drag or self._drag[0] is not pointer:
            return ""
        tool = self._drag[1]
        if tool == "select" and self.selection and self.selection_style == "frame":
            u, v, w, h = self.selection
            return f"STAMP {w}X{h} AT {u},{v}   ESC TO CANCEL"
        if tool in ("bucket", "replace"):
            action = "FILL" if tool == "bucket" else "REPLACE"
            return f"RELEASE TO {action}. MOVE AWAY TO CANCEL"
        if tool == "move":
            action = "COPY" if self._drag[0].data["copy"] else "MOVE"
            u, v, w, h = self.selection
            return f"{action} {w}X{h} TO {u},{v}   ESC TO CANCEL"
        return ""

    def hint_at(self, x, y):
        if self._pick_unit:
            return "RELEASE TO PICK"
        if self.tool == "replace":
            return self._replace_hint()
        if self.tool == "bucket":
            return (
                "FILL INSIDE THE SELECTION"
                if self.selection
                else "FILL CONNECTED AREA. SELECT FIRST TO LIMIT IT"
            )
        if self.selection_style == "frame" and self.tool == "select":
            u, v = self.clamp_unit(x, y)
            return f"TILE {u},{v}. DRAG TO PICK A LARGER STAMP"
        if self.tool == "select" and not self._drag:
            if self._single_target(self.clamp_unit(x, y)):
                return "HOLD THEN DRAG TO MOVE. DRAG TO SELECT"
            if self.select_block and (
                not self.selection or self.selection[2:] == (1, 1)
            ):
                return "DRAG TO SELECT. DOUBLE-CLICK TO SELECT A TILE"
        if not self._drag and self._on_selection(self.unit_at(x, y)):
            return "DRAG TO MOVE SELECTION. SHIFT+DRAG TO COPY"
        return super().hint_at(x, y)

    def bind_zoom(self, control):
        self.zoom_control = control
        control.hint += ". CTRL+WHEEL AT THE POINTER"
        sync(control, "value", self, "zoom")

    def _replace_hint(self):
        item = "COLOR" if self.cell == 1 else "TILE"
        if not self.selection or (self._drag and self._drag[1] == "select"):
            return f"DRAG TO SELECT AN AREA, THEN CLICK A {item} TO REPLACE IT"
        return f"CLICK A {item} IN THE SELECTION TO REPLACE ALL MATCHES"

    # Event handlers

    def __on_tool_change(self, _, tool):
        self.finish_drag()
        self.brush_visible = True
        if tool == "replace":
            self.show_message(self._replace_hint(), until_input=True)

    @property
    def drawing(self):
        return self._drag is not None and self._drag[1] not in ("select", "move")

    def on_wheel(self, e):
        control = self.zoom_control
        if not control or not e.control or not e.dy:
            return False
        point = self.unit_at(e.x, e.y)
        if point is None or self._drag or not control.enabled:
            return True
        index = control.options.index(self.zoom) + (1 if e.dy > 0 else -1)
        if 0 <= index < len(control.options):
            view = self.view
            x, y = e.x - view.scroll_x, e.y - view.scroll_y
            control.value = control.options[index]
            unit = self.unit
            view.scroll_to((point[0] - x // unit) * unit, (point[1] - y // unit) * unit)
        return True

    def __on_zoom_change(self, *_):
        self.finish_drag()
        view = self.view
        if view is None:
            return
        old_x, old_y = view.unit
        w, h = self.source_size()
        cx = view.scroll_x / old_x + min(w, view.view_width / old_x) / 2
        cy = view.scroll_y / old_y + min(h, view.view_height / old_y) / 2
        # Zoom around the current view. Keep a visible selection in reach,
        # but don't jump back to one the user has panned away from.
        visible = self._selection_visible(view, view.view_width, view.view_height)
        view.unit = (self.unit, self.unit)
        self.center_on(cx, cy)
        if visible:
            self.reveal_units(*self.selection)

    def on_drag_over(self, e):
        if e.data is not self:
            return False
        self._pick_unit = self.unit_at(e.x, e.y)
        return self._pick_unit is not None

    def on_drag_leave(self, e):
        self._pick_unit = None

    def on_drop(self, e):
        if e.data is not self or self._pick_unit is None:
            return False
        self.dispatch("pick", *self._pick_unit)
        return True

    def on_pointer_hover(self, e):
        point = e.screen_x, e.screen_y
        if point != self._hover_point:
            self.brush_visible = True
        self._hover_point = point
        self.hover_unit = self.unit_at(e.x, e.y)

    def on_pointer_leave(self, e):
        self._hover_point = None
        self.hover_unit = None

    def on_pointer_down(self, e):
        self.brush_visible = True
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
            tool = self.tool
            if tool == "replace" and not self.selection:
                tool = "select"
            elif self._on_selection(unit):
                tool = "move"
                e.pointer.data["copy"] = e.shift
            self._drag = (e.pointer, tool, unit, self.selection)
            if tool == "select":
                if self._single_target(unit):
                    e.pointer.data["hold"] = self._frames
                    e.pointer.data["copy"] = e.shift
                self.selection = (*unit, 1, 1)
            elif tool != "pick":
                self.dispatch("stroke_begin", tool, unit, e.shift)
        return True

    def _update_drag(self, e):
        _, tool, start, _ = self._drag
        if tool in ("bucket", "replace"):
            # A tap can straddle a pixel, especially at low zoom.
            moved = max(map(abs, e.pointer.moved))
            if self.unit_at(e.x, e.y) != start and (
                e.device != "touch" or moved >= self.theme.drag_distance
            ):
                self.cancel_drag()
            return
        view = self.view
        point = view.drag_position(e.pointer) if view is not None else (e.x, e.y)
        self._drag_to(self.clamp_unit(*point))

    def _drag_to(self, unit):
        pointer, tool, start, _ = self._drag
        if tool == "move" and not pointer.data.get("moving"):
            if unit == start:
                return
            distance = self.theme.drag_distance
            if pointer.device == "mouse":
                distance = min(distance, self.unit)
            if max(map(abs, pointer.moved)) < distance:
                return
            pointer.data["moving"] = True
        if tool == "select":
            if unit != start:
                pointer.data.pop("hold", None)
            u, v = start
            x, y = unit
            self.selection = min(u, x), min(v, y), abs(u - x) + 1, abs(v - y) + 1
        elif tool != "pick":
            self.dispatch("stroke_move", unit)

    def on_pointer_move(self, e):
        if self._drag is not None and self._drag[0] is e.pointer:
            self._update_drag(e)
        return True

    def on_pointer_up(self, e):
        if self._drag is None or self._drag[0] is not e.pointer:
            return True
        self._update_drag(e)
        if not self._drag:
            return True
        pointer, tool, start, previous = self._drag
        if tool == "select" and self.tool == "replace":
            # A slightly unsteady tap can straddle two cells.
            distance = min(self.unit, self.theme.drag_distance)
            if self.selection[2:] == (1, 1) or (
                pointer.device == "touch" and max(map(abs, pointer.moved)) < distance
            ):
                self.cancel_drag()
            else:
                self.finish_drag()
            self.show_message(self._replace_hint(), until_input=True)
        elif (
            tool in ("select", "move")
            and self.select_block
            and e.double_click
            and previous == (*start, 1, 1)
            and self.unit_at(e.x, e.y) == start
            and not e.pointer.data.get("moving")
        ):
            self.cancel_drag()
            size = self.select_block
            x, y = (p // size * size for p in start)
            w, h = self.source_size()
            self.selection = (x, y, min(size, w - x), min(size, h - y))
            self.dispatch("select", self.selection)
        elif tool == "move" and not e.pointer.data.get("moving"):
            # A click inside the selection still places a paste destination.
            self.cancel_drag()
            self.selection = (*start, 1, 1)
            self.dispatch("select", self.selection)
        elif tool == "pick":
            self._drag = None
            if self.unit_at(e.x, e.y) == start:
                self.dispatch("pick", *start)
        else:
            self.finish_drag(released=True)
        return True

    def finish_drag(self, *, released=False):
        if self._drag is None:
            return False
        _, tool, _, _ = self._drag
        # Only a release on the seed can confirm a whole-area preview.
        if tool in ("bucket", "replace") and not released:
            return self.cancel_drag()
        self._drag = None
        if tool == "select":
            self.dispatch("select", self.selection)
        elif tool != "pick":
            self.dispatch("stroke_end")
        return True

    def cancel_drag(self):
        if self._drag is None:
            return False
        pointer, tool, _, selection = self._drag
        self._drag = None
        if self.view is not None:
            self.view.restore_drag_scroll(pointer)
        if tool == "select":
            self.selection = selection
        elif tool != "pick":
            self.dispatch("stroke_cancel")
        return True

    def on_pointer_cancel(self, e):
        if self._drag is not None and self._drag[0] is e.pointer:
            self.cancel_drag()
        return True

    def on_update(self):
        self._frames += 1
        if self._drag and self._drag[1] in ("select", "move", "place"):
            pointer, tool, start, previous = self._drag
            hold = pointer.data.get("hold")
            if (
                tool == "select"
                and hold is not None
                and self._frames - hold >= self.theme.hold_frames
            ):
                self._drag = pointer, "move", start, previous
                self.dispatch("stroke_begin", "move", start, pointer.data["copy"])
            view = self.view
            if view is not None:
                point = view.drag_position(self._drag[0], scroll=True)
                self._drag_to(self.clamp_unit(*point))

    # Drawing

    def on_draw(self, g):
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

        selection = self.preview_selection()
        if selection and self.selection_style == "dashed":
            su, sv, sw, sh = selection
            self._draw_selection(g, su * unit, sv * unit, sw * unit, sh * unit)

        hover = self.hover_unit
        if self.pick_unit:
            u, v = self.pick_unit
            view_frame(g, u * unit, v * unit, unit, unit)
        elif hover and self._drag is None and self.tool not in ("hand", "select"):
            x, y = hover[0] * unit, hover[1] * unit
            if (
                self.brush_visible
                and self.tool in ("pencil", "line")
                and self.paint_brush
            ):
                self.paint_brush(g, x, y, *hover)
            else:
                view_frame(g, x, y, unit, unit)

        if self.paint_overlay:
            self.paint_overlay(g, u0, v0, u1 - u0, v1 - v0, unit)

    @property
    def selection_phase(self):
        return self._frames // 8

    def _draw_selection(self, g, x, y, w, h):
        # An inside line can hide a whole row or column at small scales.
        # Draw outside, keeping the original edge when the selection
        # already spans the entire viewport in both directions.
        if self.unit <= 4:
            cx, cy, cw, ch = g.clip_rect
            left, top = cx - g.origin[0], cy - g.origin[1]
            if x > left or y > top or x + w < left + cw or y + h < top + ch:
                x, y, w, h = x - 1, y - 1, w + 2, h + 2
        else:
            g.rectb(x + 1, y + 1, w - 2, h - 2, g.theme.ink)
        g.rectb(x - 1, y - 1, w + 2, h + 2, g.theme.ink)
        g.dashed_rect(x, y, w, h, g.theme.face, g.theme.ink, self.selection_phase)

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

    outset = (FRAME_OUTSET,) * 4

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
        divisor = self.divisor()
        # Check the full size before rounding partial blocks at either edge.
        if pv.width > view.view_width or pv.height > view.view_height:
            scale = pv.unit * divisor
            x, y = view.scroll_x // scale, view.scroll_y // scale
            right = min(
                img.width, (view.scroll_x + view.view_width + scale - 1) // scale
            )
            bottom = min(
                img.height, (view.scroll_y + view.view_height + scale - 1) // scale
            )
            view_frame(g, 1 + x, 1 + y, right - x, bottom - y)
        if area := pv.preview_selection():
            u, v, w, h = area
            left, top = u // divisor, v // divisor
            width = (u + w - 1) // divisor - left + 1
            height = (v + h - 1) // divisor - top + 1
            g.dashed_rect(
                1 + left,
                1 + top,
                width,
                height,
                theme.face,
                theme.ink,
                pv.selection_phase,
            )


# A stamp's outline extends two pixels beyond the well. Clip the selected
# area before framing it so even a stamp larger than the view stays visible.
class CanvasView(ScrollView):
    def __init__(self, content, **kw):
        super().__init__(content, **kw)
        self.frame_margin = FRAME_OUTSET if content.selection_style == "frame" else 0
        self.outset = (self.frame_margin, self.frame_margin, 0, 0)

    @property
    def bar_gap(self):
        return super().bar_gap + self.frame_margin

    def scroll_to(self, x, y):
        # A stroke stays anchored to the picture, even when another finger
        # moves the overview or a scrollbar. Selections track scrolling.
        if not self.content.drawing:
            super().scroll_to(x, y)

    def on_draw_over(self, g):
        super().on_draw_over(g)
        unit = self.content.unit
        area = self.content.preview_selection()
        if not area or (unit > 2 and not self.frame_margin):
            return
        u, v, w, h = area
        x, y = u * unit - self.scroll_x, v * unit - self.scroll_y
        left, top, width, height = intersect(
            (x, y, w * unit, h * unit), (0, 0, self.view_width, self.view_height)
        )
        if not width or not height:
            return
        ox, oy = self.viewport.x, self.viewport.y
        if self.frame_margin:
            view_frame(g, ox + left, oy + top, width, height)
            return

        # At overview scales a dashed line can land on neighbouring cells.
        # Mark its span without covering the artwork.
        for edge in (oy - 1, oy + self.view_height):
            g.hline(ox + left, edge, width, g.theme.selection)
        for edge in (ox - 1, ox + self.view_width):
            g.vline(edge, oy + top, height, g.theme.selection)


# A light stroke with the same ink on both sides. Keep the center clear,
# even when it represents just one pixel of the artwork.
def view_frame(g, x, y, w, h):
    g.frame(x - 3, y - 3, w + 6, h + 6, g.theme.ink)
    g.rectb(x - 2, y - 2, w + 4, h + 4, g.theme.face)
    g.rectb(x - 1, y - 1, w + 2, h + 2, g.theme.ink)
