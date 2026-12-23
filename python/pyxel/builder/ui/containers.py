import pyxel

from .controls import ACTIVATE_KEYS, ENTER_KEYS, Button, Label
from .drawing import ink_box
from .icons import ICONS
from .layout import Column, Fill, Gap, Row
from .properties import Property
from .widget import Widget


# A framed area. The frame is part of the box, so spacing is measured between
# visible edges.
class Well(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    clips_children = True

    def __init__(self, child=None, *, face=None, **kw):
        super().__init__(**kw)
        self.face = face
        self.add_child(child)

    def preferred_size(self):
        if not self.children:
            return self.width, self.height
        w, h = self.children[0].measure()
        return w + 2, h + 2

    def layout(self):
        for child in self.children:
            child.x, child.y = 1, 1
            child.width, child.height = self.width - 2, self.height - 2

    def on_draw(self, g):
        theme = self.theme
        face = theme.muted if self.face is None else self.face
        g.frame(0, 0, self.width, self.height, theme.ink, face)


# In a fixed view an empty track means everything is in view, as on the
# Classic Macintosh. Drag the thumb, or press and hold the rail to page.
class ScrollBar(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    yields_to_pan = False

    def __init__(self, view, *, vertical=True, **kw):
        super().__init__(**kw)
        self.view, self.vertical = view, vertical
        self._drag = None
        self._rail = None
        self._held_frames = 0

    def preferred_size(self):
        track = self.theme.track
        return (track, self.height) if self.vertical else (self.width, track)

    def hint_at(self, x, y):
        return self.theme.phrase("scroll") if self._metrics()[2] else ""

    def cursor_at(self, x, y):
        if not self._metrics()[2]:
            return None
        return "grab" if self._drag else "hand"

    # Helpers

    def _metrics(self):
        view = self.view
        if self.vertical:
            shown, total, pos = view.view_height, view.content_height, view.scroll_y
            length = self.height
        else:
            shown, total, pos = view.view_width, view.content_width, view.scroll_x
            length = self.width
        limit = max(0, total - shown)
        track = length - 2
        size = max(6, int(track * shown / total)) if total else track
        start = 1 + (int((track - size) * pos / limit) if limit else 0)
        return track, size, limit, start

    def _set(self, pos):
        if self.vertical:
            self.view.scroll_to(self.view.scroll_x, pos)
        else:
            self.view.scroll_to(pos, self.view.scroll_y)

    @property
    def _pos(self):
        return self.view.scroll_y if self.vertical else self.view.scroll_x

    def _page(self, at):
        _, size, _, start = self._metrics()
        shown = self.view.view_height if self.vertical else self.view.view_width
        if at < start:
            self._set(self._pos - shown)
        elif at >= start + size:
            self._set(self._pos + shown)

    # Event handlers

    def on_pointer_down(self, e):
        _, size, limit, start = self._metrics()
        if not limit or self._drag or self._rail:
            return True

        at = e.y if self.vertical else e.x
        if start <= at < start + size:
            self._drag = (e.pointer.id, at - start)
        else:
            self._rail = (e.pointer.id, at)
            self._held_frames = 0
            self._page(at)
        return True

    def on_pointer_move(self, e):
        at = e.y if self.vertical else e.x
        if self._drag and self._drag[0] == e.pointer.id:
            track, size, limit, _ = self._metrics()
            self._set(round((at - self._drag[1] - 1) * limit / max(1, track - size)))
        elif self._rail and self._rail[0] == e.pointer.id:
            self._rail = (e.pointer.id, at)
        return True

    def on_pointer_up(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            self._drag = None
        if self._rail and self._rail[0] == e.pointer.id:
            self._rail = None
        return True

    on_pointer_cancel = on_pointer_up

    def on_wheel(self, e):
        return self.view.scroll_by_wheel(e, horizontal=not self.vertical)

    def on_update(self):
        if self._rail:
            theme = self.theme
            self._held_frames += 1
            held = self._held_frames - theme.hold_frames
            if held >= 0 and held % theme.repeat_frames == 0:
                self._page(self._rail[1])

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        g.rect(0, 0, self.width, self.height, theme.face)
        g.frame(0, 0, self.width, self.height, theme.muted, None, 2)
        _, size, limit, start = self._metrics()
        if not limit or not self.enabled:
            return

        k = theme.track - 2  # The thumb inside the track's frame, ends rounded
        if self.vertical:
            g.rect(1, start + 1, k, size - 2, theme.ink)
            g.hline(2, start, k - 2, theme.ink)
            g.hline(2, start + size - 1, k - 2, theme.ink)
        else:
            g.rect(start + 1, 1, size - 2, k, theme.ink)
            g.vline(start, 2, k - 2, theme.ink)
            g.vline(start + size - 1, 2, k - 2, theme.ink)


class _Viewport(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    clips_children = True
    pannable = True

    def __init__(self, view):
        super().__init__()
        self.view = view
        self._pans = {}  # Each pointer and where it started from
        self._pan_origin = 0, 0

    @property
    def mouse_buttons(self):
        pan = self.view.pan
        if pan == "both":
            return (pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT)
        return (pyxel.MOUSE_BUTTON_RIGHT,) if pan == "right" else ()

    def content_offset(self):
        return -self.view.scroll_x, -self.view.scroll_y

    def layout(self):
        view = self.view
        for child in self.children:
            child.x = child.y = 0
            child.width, child.height = view.content_width, view.content_height

    def reveal(self, x, y, w, h):
        def place(start, size, shown, current, unit):
            low, high = sorted((start, start + size - shown))
            # Round toward the visible interval. Rounding to the nearest
            # unit can otherwise leave part of the target outside the view.
            first, last = -(-low // unit) * unit, high // unit * unit
            if first <= last:
                low, high = first, last
            return max(low, min(high, current))

        view = self.view
        view.scroll_to(
            place(x, w, self.width, view.scroll_x, view.unit[0]),
            place(y, h, self.height, view.scroll_y, view.unit[1]),
        )

    def can_pan(self, dx, dy):
        view = self.view
        horizontal = abs(dx) >= abs(dy)
        if horizontal:
            return view.content_width > view.view_width
        return view.content_height > view.view_height

    def begin_pan(self, pointer):
        x, y = pointer.start_x, pointer.start_y
        if pointer.device == "touch":
            dx, dy = pointer.moved
            distance = max(abs(dx), abs(dy), 1)
            x += round(dx * self.theme.drag_distance / distance)
            y += round(dy * self.theme.drag_distance / distance)
        self._restart_pans()
        self._pans[pointer.id] = pointer, x, y

    # Continue from here with the pointers that are down now
    def _restart_pans(self):
        for pid, (pointer, _, _) in self._pans.items():
            self._pans[pid] = pointer, pointer.x, pointer.y
        self._pan_origin = self.view.scroll_x, self.view.scroll_y

    def cursor_at(self, x, y):
        if self._pans:
            return "grab"
        return None

    # Event handlers

    def on_pointer_down(self, e):
        if e.device == "mouse" and e.button in self.mouse_buttons:
            self.begin_pan(e.pointer)
            e.pointer.data["moved"] = False
            return True
        return False

    def on_pointer_move(self, e):
        if e.pointer.id in self._pans:
            _, x, y = self._pans[e.pointer.id]
            dx, dy = e.screen_x - x, e.screen_y - y
            if max(abs(dx), abs(dy)) >= self.theme.drag_distance:
                e.pointer.data["moved"] = True
            if e.device == "touch" or e.pointer.data.get("moved"):
                self._pan()
        return True

    # The view follows the middle of the pointers, so a pinch holds it still.
    def _pan(self):
        count = len(self._pans)
        dx = sum(pointer.x - x for pointer, x, _ in self._pans.values())
        dy = sum(pointer.y - y for pointer, _, y in self._pans.values())
        x, y = self._pan_origin
        self.view.scroll_to(x - round(dx / count), y - round(dy / count))

    def on_pointer_up(self, e):
        self.on_pointer_move(e)
        started = self._pans.pop(e.pointer.id, None)
        self._restart_pans()
        if started and e.device == "mouse" and not e.pointer.data.get("moved"):
            # A button press that did not move is a click on the content
            view = self.view
            x, y = e.x + view.scroll_x, e.y + view.scroll_y
            view.dispatch("secondary_click", x, y, e.button)
        return True

    def on_pointer_cancel(self, e):
        self._pans.pop(e.pointer.id, None)
        self._restart_pans()
        return True

    def on_wheel(self, e):
        return self.view.scroll_by_wheel(e)


# A scrolled area: the content in a well with scrollbars outside it. The
# content widget is laid out at content_width x content_height, or at its
# measured size. scroll_x and scroll_y are properties, so several views can
# share a position with sync().
#
# pan="right" scrolls with a right-drag, "both" with either button; touches pan
# whenever the content can move. fit="x", "y", or "xy" lays the content out at
# least as large as the view on those axes. A panning press that does not move
# reports secondary_click in content pixels, so a right click can still pick or
# open a menu. fit_cells centers a grid of whole units and includes only
# the scrollbars needed to reach its content.
class ScrollView(Widget):
    # Variables:
    #   scroll_x
    #   scroll_y
    #
    # Events:
    #   secondary_click (x, y, button)

    events = ("secondary_click",)
    scroll_x = Property(0)
    scroll_y = Property(0)

    def __init__(
        self,
        content=None,
        *,
        bars="vh",
        framed=True,
        pan=None,
        face=None,
        content_width=None,
        content_height=None,
        unit=(1, 1),
        fit_cells=False,
        fit="",
        placeholder=None,
        **kw,
    ):
        super().__init__(**kw)
        self.bars, self.framed, self.pan, self.face = bars, framed, pan, face
        self.fit = fit
        # Returns (icon, text) while there is nothing in the view, else None
        self.placeholder = placeholder
        self.fixed_content = (content_width, content_height)
        self.unit = unit
        self.fit_cells = fit_cells

        self.viewport = self.add_child(_Viewport(self))
        self.vbar = self.add_child(ScrollBar(self, visible="v" in bars))
        self.hbar = self.add_child(ScrollBar(self, vertical=False, visible="h" in bars))
        self.viewport.add_child(content)

    # Content and view

    @property
    def content(self):
        children = self.viewport.children
        return children[0] if children else None

    @property
    def content_width(self):
        width = self.fixed_content[0]
        if width is None:
            width = self.content.measure()[0] if self.content else 0
        return max(width, self.view_width) if "x" in self.fit else width

    @property
    def content_height(self):
        height = self.fixed_content[1]
        if height is None:
            height = self.content.measure()[1] if self.content else 0
        return max(height, self.view_height) if "y" in self.fit else height

    def set_content_size(self, width, height):
        self.fixed_content = (width, height)
        self.scroll_to(self.scroll_x, self.scroll_y)

    @property
    def view_width(self):
        return self.viewport.width

    @property
    def view_height(self):
        return self.viewport.height

    @property
    def bar_gap(self):
        return self.theme.scroll_gap

    def preferred_size(self):
        edge = 2 if self.framed else 0
        bar = self.bar_gap + self.theme.track
        width = self.content_width + edge + (bar if "v" in self.bars else 0)
        height = self.content_height + edge + (bar if "h" in self.bars else 0)
        return width, height

    def _fit_cells(self, bar, edge):
        width, height = self.width - 2 * edge, self.height - 2 * edge
        cw, ch = self.content_width, self.content_height
        # One scrollbar may leave too little room on the other axis.
        horizontal = "h" in self.bars and cw > width
        vertical = "v" in self.bars and ch > height
        if horizontal or vertical:
            horizontal = "h" in self.bars and cw > width - bar
            vertical = "v" in self.bars and ch > height - bar
        self.hbar.visible, self.vbar.visible = horizontal, vertical
        if horizontal:
            height -= bar
        if vertical:
            width -= bar

        ux, uy = self.unit
        w = min(cw, width - width % ux if width >= ux else width)
        h = min(ch, height - height % uy if height >= uy else height)
        return (width - w) // 2, (height - h) // 2, w + 2 * edge, h + 2 * edge

    def layout(self):
        theme = self.theme
        bar = self.bar_gap + theme.track
        edge = 1 if self.framed else 0
        if self.fit_cells:
            x, y, well_w, well_h = self._fit_cells(bar, edge)
        else:
            x = y = 0
            well_w = self.width - (bar if "v" in self.bars else 0)
            well_h = self.height - (bar if "h" in self.bars else 0)
        self.well = (x, y, well_w, well_h)

        vp = self.viewport
        vp.x, vp.y = x + edge, y + edge
        vp.width, vp.height = max(0, well_w - 2 * edge), max(0, well_h - 2 * edge)
        self.vbar.x, self.vbar.y = x + well_w + self.bar_gap, y
        self.vbar.width, self.vbar.height = theme.track, well_h
        self.hbar.x, self.hbar.y = x, y + well_h + self.bar_gap
        self.hbar.width, self.hbar.height = well_w, theme.track
        self.scroll_to(self.scroll_x, self.scroll_y)

    # Scrolling

    # Scroll to whole units, as far as the content goes
    def scroll_to(self, x, y):
        ux, uy = self.unit
        limit_x = max(0, self.content_width - self.view_width)
        limit_y = max(0, self.content_height - self.view_height)
        limit_x, limit_y = -(-limit_x // ux) * ux, -(-limit_y // uy) * uy
        self.scroll_x = max(0, min(limit_x, round(x / ux) * ux))
        self.scroll_y = max(0, min(limit_y, round(y / uy) * uy))

    def scroll_by_wheel(self, e, horizontal=False):
        ux, uy = self.unit
        wheel = self.theme.wheel_pixels
        down_ok = "v" in self.bars and self.content_height > self.view_height
        old = self.scroll_x, self.scroll_y
        if e.dx:
            self.scroll_to(
                self.scroll_x - e.dx * max(1, wheel // ux) * ux, self.scroll_y
            )
        if e.dy:
            if horizontal or e.shift or not down_ok:
                step = max(1, wheel // ux) * ux
                self.scroll_to(self.scroll_x - e.dy * step, self.scroll_y)
            else:
                step = max(1, wheel // uy) * uy
                self.scroll_to(self.scroll_x, self.scroll_y - e.dy * step)
        return old != (self.scroll_x, self.scroll_y)

    # Clamp a captured pointer to visible content. Advance at most once per
    # frame, independently of how often the device sends motion events.
    def restore_drag_scroll(self, pointer):
        if "scroll_origin" in pointer.data:
            self.scroll_to(*pointer.data.pop("scroll_origin"))

    def drag_position(self, pointer, *, scroll=False, horizontal=False):
        ox, oy = self.viewport.screen_origin
        x, y = pointer.x - ox, pointer.y - oy
        w, h = self.view_width, self.view_height
        if scroll:
            ux, uy = self.unit
            dx = -ux if x < 0 else ux if x >= w else 0
            dy = -uy if y < 0 else uy if y >= h else 0
            if horizontal:
                dy = 0
            if dx or dy:
                pointer.data.setdefault("scroll_origin", (self.scroll_x, self.scroll_y))
                self.scroll_to(self.scroll_x + dx, self.scroll_y + dy)
        return (
            self.scroll_x + max(0, min(w - 1, x)),
            self.scroll_y + max(0, min(h - 1, y)),
        )

    # Drawing

    def on_draw(self, g):
        if self.framed:
            theme = self.theme
            face = theme.muted if self.face is None else self.face
            g.frame(*self.well, theme.ink, face)

    def on_draw_over(self, g):
        if self.placeholder is None:
            return
        state = self.root._state()
        if state.modal is not None and state.layer_of(self) is not state.modal:
            return
        # The card makes way for the pointer that comes to fill the view.
        points = [(p.x, p.y) for p in state.pointers.values()]
        if state.mouse:
            points.append(state.mouse)
        x, y, w, h = self.viewport.screen_rect
        if any(x <= px < x + w and y <= py < y + h for px, py in points):
            return
        content = self.placeholder()
        if content is None:
            return
        theme = self.theme
        icon, text = content
        icon_width = ink_box(tuple(icon))[2]
        inset = icon_width + theme.pad
        width = inset + theme.text_width(text) + 2 * theme.group_gap
        height = theme.control_height + 2 * theme.pad
        # Small content leaves an empty margin that cannot be filled.
        w, h = min(w, self.content_width), min(h, self.content_height)
        if width > w or height > h:
            return
        left = self.viewport.x + (w - width) // 2
        top = self.viewport.y + (h - height) // 2
        g.panel_frame(left, top, width, height)
        left += theme.group_gap
        g.icon_in(left, top, icon_width, height, icon, theme.ink, theme.face)
        g.text(left + inset, top + (height - theme.text_height) // 2, text, theme.ink)


# A framed area with an optional header and footer row. The header holds the
# title and header widgets; a Fill among them sends the rest to the right end.
# A panel can fold up or down to leave just its header. The button points
# where the panel edge will move.
class Panel(Widget):
    # Variables:
    #   folded
    #   title
    #
    # Events:
    #   none

    kind = "panel"
    outset = (0, 0, 1, 1)
    folded = Property(False)
    title = Property("")

    def __init__(
        self,
        title="",
        body=None,
        *,
        header=(),
        footer=(),
        fold_direction=None,
        folded=False,
        **kw,
    ):
        super().__init__(**kw)
        if fold_direction not in (None, "up", "down"):
            raise ValueError("fold_direction must be 'up', 'down' or None")
        self.fold_direction = fold_direction
        self.title = title
        self.folded = folded

        header = list(header)
        self.caption = Label(title)
        self.bind(title=lambda _, text: setattr(self.caption, "text", text))
        items = [self.caption, *header] if title else header

        self.fold_button = None
        if fold_direction:
            self.fold_button = Button()
            self.fold_button.bind(
                click=lambda _: setattr(self, "folded", not self.folded)
            )
            self.bind(folded=self.__on_folded_change)
            self.__on_folded_change(self, folded)
            if not any(isinstance(item, Fill) for item in header):
                items.append(Fill())
            items += [Gap(), self.fold_button]

        self.header = self.add_child(Row(*items)) if items else None
        self.body = self.add_child(body)
        self.footer = self.add_child(Row(*footer)) if footer else None

    @property
    def grow(self):
        return 0 if self.folded else self._grow

    @grow.setter
    def grow(self, value):
        self._grow = value

    # Panels are spaced panel_gap apart, which already allows for the shadow
    def air_below(self):
        return 0

    def preferred_size(self):
        theme = self.theme
        if self.folded:
            return self.width, theme.header_height

        side, top, bottom = self._insets()
        body_w, body_h = self.body.measure() if self.body else (0, 0)
        footer_w, footer_h = self.footer.measure() if self.footer else (0, 0)
        header_w = self.header.measure()[0] if self.header else 0
        if self.footer and self.body:
            body_h += theme.panel_gap + footer_h
        elif self.footer:
            body_h = footer_h
        width = max(body_w, footer_w, header_w) + 2 * side
        return width, top + body_h + bottom

    def layout(self):
        theme = self.theme
        side, top, bottom = self._insets()
        inner_w = self.width - 2 * side
        if self.header:
            self.header.x, self.header.y = side, 1 + theme.pad
            self.header.width, self.header.height = inner_w, theme.control_height

        open_ = not self.folded
        for part in (self.body, self.footer):
            if part is not None:
                part.visible = open_

        bottom_y = self.height - bottom
        if self.footer:
            self.footer.x, self.footer.width = side, inner_w
            self.footer.height = theme.control_height
            self.footer.y = bottom_y - theme.control_height
            bottom_y = self.footer.y - theme.panel_gap
        if self.body:
            self.body.x, self.body.y = side, top
            self.body.width, self.body.height = inner_w, max(0, bottom_y - top)

    # Helpers

    def _insets(self):
        theme = self.theme
        side = 1 + theme.pad_x
        top = theme.header_height + theme.pad if self.header else 1 + theme.pad
        bottom = 1 + theme.pad
        return side, top, bottom

    # Event handlers

    def __on_folded_change(self, _, folded):
        down = (self.fold_direction == "down") != folded
        self.fold_button.icon = ICONS["chev_down" if down else "chev_up"]
        self.fold_button.hint = lambda: self.theme.phrase(
            "unfold" if folded else "fold", title=self.title
        ).strip()

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        g.panel_frame(0, 0, self.width, self.height)
        if self.header and not self.folded:
            g.hline(1, theme.header_height - 1, self.width - 2, theme.muted)


# Content above the tree that alone takes input while open. A transient popup
# closes on Esc or a press outside it, and that press reaches nothing else. A
# modal one keeps the input until it closes.
class Popup(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   close

    events = ("close",)
    transient = True

    # Open above the tree that anchor belongs to. The popup closes when anchor
    # goes away. It is placed next to at, a screen point (x, y) or rect
    # (x, y, w, h) that defaults to anchor's rect, on side "below" (a list) or
    # "right" (a submenu).
    def open(self, anchor, *, at=None, side="below", preserve_edit=False):
        if side not in ("below", "right"):
            raise ValueError(f"side must be 'below' or 'right', not '{side}'")
        self.anchor, self.at, self.side = anchor, at, side
        return anchor.root._state().open(self, anchor, preserve_edit=preserve_edit)

    def close(self):
        root = self.parent
        if root is not None:
            root._state().close(self)

    # Close in response to Esc, which a dialog also reports as a cancel
    def dismiss(self):
        self.close()

    @property
    def is_open(self):
        return self.parent is not None

    def initial_focus(self):
        return None

    def on_close(self):
        self.dispatch("close")

    # Where the popup goes on its side of the place it opened at. A list goes
    # below, or above if there is no room, else as low as fits. A submenu goes
    # to the right, or to the left if there is no room.
    def place(self, width, height):
        sw, sh = self.parent.width or pyxel.width, self.parent.height or pyxel.height
        at = self.at if self.at is not None else self.anchor.screen_rect
        ax, ay, aw, ah = (*at, 0, 0) if len(at) == 2 else at
        if self.side == "right":
            x = ax + aw if ax + aw + width <= sw - 2 else max(0, ax - width)
            return x, max(0, min(ay, sh - 2 - height))

        x = max(0, min(ax, sw - 2 - width))
        if ay + ah + 1 + height <= sh - 2:
            y = ay + ah + 1
        elif ay - 2 - height >= 0:
            y = ay - 2 - height
        else:
            y = max(0, sh - 2 - height)
        return x, y


class MenuItem(Button):
    # Variables:
    #   text
    #
    # Events:
    #   click

    outset = (0, 0, 0, 0)

    def __init__(self, value, text, *, selected=False, **kw):
        super().__init__(text, **kw)
        self.value, self.selected = value, selected

    def preferred_size(self):
        return self.theme.text_width(
            self.text
        ) + 2 * self.theme.pad, self.theme.line_height(self.text) + 4

    def focus_ring(self):
        return None

    # Event handlers

    def on_pointer_hover(self, e):
        state = self.root._state()
        if not state.keyboard and state.layer_of(self) is state.scope:
            self.request_focus()

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        if self.selected:
            g.rect(0, 0, self.width, self.height, theme.ink)
        elif self.pressed or self.focused:
            g.rect(0, 0, self.width, self.height, theme.selection)
        ink = theme.face if self.selected else theme.ink
        if not self.enabled:
            ink = theme.muted
        g.text(
            theme.pad,
            (self.height - theme.text_height) // 2,
            theme.fit_text(self.text, self.width - 2 * theme.pad, middle=True),
            ink,
        )


class Menu(Popup):
    # Variables:
    #   none
    #
    # Events:
    #   select (value)
    #   close

    events = ("select",)
    outset = (0, 0, 1, 1)

    def __init__(self, items, *, selected=None, min_width=0, **kw):
        super().__init__(**kw)
        self.min_width = min_width
        self.scroll = None
        for value, text in items:
            item = self.add_child(MenuItem(value, text, selected=value == selected))
            item.bind(click=self.__on_item_click)
        self.items = self.children

    def initial_focus(self):
        selected = next((c for c in self.items if c.selected and c.enabled), None)
        if selected is not None:
            selected.scroll_into_view()
        return selected

    def preferred_size(self):
        theme = self.theme
        texts = [theme.text_width(item.text) for item in self.items]
        width = max(self.min_width, 2 * (1 + theme.pad) + max(texts, default=0))
        height = sum(theme.line_height(item.text) + 4 for item in self.items) + 4
        if self.parent and height > self.root.height - 2:
            width += theme.track + theme.scroll_gap
            height = self.root.height - 2
        return min(width, self.root.width - 2) if self.parent else width, height

    def layout(self):
        self.width, self.height = self.measure()
        self.x, self.y = self.place(self.width, self.height)
        if (
            self.scroll is None
            and sum(item.measure()[1] for item in self.items) > self.height - 4
        ):
            self.clear_children()
            self.scroll = self.add_child(
                ScrollView(Column(*self.items, gap=0), bars="v", framed=False, fit="x")
            )
        if self.scroll is not None:
            self.scroll.x, self.scroll.y = 1, 2
            self.scroll.width, self.scroll.height = self.width - 2, self.height - 4
            return
        y = 2
        for item in self.items:
            item.x, item.y = 1, y
            item.width, item.height = (
                self.width - 2,
                self.theme.line_height(item.text) + 4,
            )
            y += item.height

    # Event handlers

    def __on_item_click(self, item):
        self.close()
        self.dispatch("select", item.value)

    def on_key_down(self, e):
        if e.key not in (pyxel.KEY_UP, pyxel.KEY_DOWN):
            return False
        items = [item for item in self.items if item.enabled]
        if not items:
            return True
        state = self.root._state()
        step = 1 if e.key == pyxel.KEY_DOWN else -1
        index = (
            items.index(state.focus)
            if state.focus in items
            else (-1 if step > 0 else 0)
        )
        state.keyboard = True
        state.set_focus(items[(index + step) % len(items)])
        return True

    # Drawing

    def on_draw(self, g):
        g.panel_frame(0, 0, self.width, self.height)


# Choose one of a few values from a list that opens on press. commit reports a
# choice that changes the value, and not a value set by the program.
class DropDown(Button):
    # Variables:
    #   value
    #
    # Events:
    #   commit (value)

    events = ("commit",)
    value = Property(None)

    def __init__(self, options, *, value=None, format=str, **kw):
        super().__init__(**kw)
        self.options = list(options)
        self.format = format
        self.value = self.options[0] if value is None and self.options else value
        self.menu = None

    def preferred_size(self):
        theme = self.theme
        return theme.wide_width, theme.control_height

    def open_menu(self):
        items = [(value, self.format(value)) for value in self.options]
        self.menu = Menu(items, selected=self.value, min_width=self.width)
        self.menu.bind(select=self.__on_menu_select)
        self.menu.open(self)

    # Event handlers

    def __on_menu_select(self, _, value):
        if value != self.value:
            self.value = value
            self.dispatch("commit", value)

    def on_pointer_down(self, e):
        if self.menu is None or not self.menu.is_open:
            self.open_menu()
        return True

    def on_key_down(self, e):
        if e.key in (*ACTIVATE_KEYS, pyxel.KEY_DOWN) and not e.control:
            self.open_menu()
            return True
        return False

    def on_key_up(self, e):
        return False

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        opened = self.menu is not None and self.menu.is_open
        if not self.enabled:
            g.frame(0, 0, self.width, self.height, theme.muted, theme.face, 2)
            ink = theme.secondary
        else:
            face = theme.ink if opened else theme.face
            g.raised(0, 0, self.width, self.height, face, latched=opened)
            ink = theme.face if opened else theme.ink

        text = theme.fit_text(
            self.format(self.value), self.width - theme.pad - 12, middle=True
        )
        g.arrow_down(self.width - 9, 6, ink if self.enabled else theme.muted)
        g.clip(1 + theme.pad, 1, self.width - theme.pad - 12, self.height - 2)
        g.text(1 + theme.pad, (self.height - theme.text_height) // 2, text, ink)


# An icon part that clicks and an arrow part that opens a menu of more.
class SplitButton(Button):
    # Variables:
    #   icon
    #
    # Events:
    #   click
    #   select (value)

    kind = "control"
    events = ("select",)

    def __init__(self, icon, items, *, menu_hint="", **kw):
        super().__init__(icon=icon, **kw)
        self.items = list(items)
        self.menu_hint = menu_hint
        self.menu = None

    def preferred_size(self):
        theme = self.theme
        return theme.wide_width, theme.control_height

    def hint_at(self, x, y):
        return self.menu_hint if self._on_arrow(x) else super().hint_at(x, y)

    def open_menu(self):
        self.menu = Menu(self.items)
        self.menu.bind(select=lambda _, value: self.dispatch("select", value))
        self.menu.open(self)

    # Helpers

    def _on_arrow(self, x):
        return x >= self.height

    # Event handlers

    def on_pointer_down(self, e):
        if self._on_arrow(e.x):
            if self.items and (self.menu is None or not self.menu.is_open):
                self.open_menu()
            return True
        return super().on_pointer_down(e)

    def on_pointer_move(self, e):
        if self._press == ("pointer", e.pointer.id):
            self.pressed = self.contains(e.x, e.y) and not self._on_arrow(e.x)
        return True

    def on_pointer_up(self, e):
        if self._press == ("pointer", e.pointer.id) and self._on_arrow(e.x):
            self._end()
            return True
        return super().on_pointer_up(e)

    def on_key_down(self, e):
        if e.key == pyxel.KEY_DOWN and not e.control and self.items:
            self.open_menu()
            return True
        return super().on_key_down(e)

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        opened = self.menu is not None and self.menu.is_open
        if not self.enabled:
            g.frame(0, 0, self.width, self.height, theme.muted, theme.face, 2)
            ink, face, dy = theme.muted, theme.face, 0
        elif opened:
            g.raised(0, 0, self.width, self.height, theme.ink, latched=True)
            ink, face, dy = theme.face, theme.ink, 0
        else:
            ink, face, dy = self.draw_body(g)

        h = self.height
        g.icon_in(1, 1 + dy, h - 2, h - 2, self.icon, ink, face)
        g.vline(h, 3 + dy, h - 6, ink)
        g.arrow_down(h + (self.width - h - 5) // 2 + 1, 6 + dy, ink)


# A modal panel with the confirming button at the bottom right and Cancel to
# its left. Enter, also one that confirms a field, accepts; Esc cancels.
class Dialog(Popup):
    # Variables:
    #   ok_enabled
    #
    # Events:
    #   accept
    #   cancel
    #   close

    events = ("accept", "cancel")
    transient = False
    ok_enabled = Property(True)

    def __init__(
        self, title, body, *, ok=None, cancel=None, width=None, height=None, **kw
    ):
        super().__init__(**kw)
        self.ok_text, self.cancel_text = ok, cancel
        self.ok_button = Button(primary=True)
        self.cancel_button = Button(hint=lambda: self.theme.phrase("cancel_hint"))
        self.cancel_button.cancels_edit = True
        self.ok_button.bind(click=lambda _: self.accept())
        self.cancel_button.bind(click=lambda _: self.dismiss())
        self.bind(ok_enabled=lambda _, on: setattr(self.ok_button, "enabled", on))

        self.panel = self.add_child(
            Panel(
                title,
                body,
                footer=[Fill(), self.cancel_button, self.ok_button],
                width=width,
                height=height,
            )
        )

    def accept(self):
        state = self.root._state()
        if self.ok_enabled and state.commit_focus():
            # Closing cancels captured pointers. Keep the accepted preview.
            state.finish_drags()
            self.close()
            self.dispatch("accept")

    def dismiss(self):
        self.close()
        self.dispatch("cancel")

    # The first entry of the body, or else the confirming button, so that
    # Enter accepts
    def initial_focus(self):
        order = self.root._state().focus_order()
        entry = next((w for w in order if self.panel.body in w.ancestors()), None)
        if entry is None and self.ok_button in order:
            return self.ok_button
        return entry

    def layout(self):
        # The buttons follow the theme of the tree the dialog opened in, known
        # only once it is open
        theme = self.theme
        for button, text, key in (
            (self.ok_button, self.ok_text, "ok"),
            (self.cancel_button, self.cancel_text, "cancel"),
        ):
            button.text = text or theme.phrase(key)
            button.fixed_width = theme.long_width

        panel = self.panel
        panel.width, panel.height = panel.measure()
        self.width, self.height = panel.width, panel.height
        x, y, w, h = self.parent.dialog_area()
        self.x = x + (w - self.width) // 2
        self.y = y + (h - self.height) // 2
        panel.x = panel.y = 0

    def on_key_down(self, e):
        if e.key in ENTER_KEYS:
            self.accept()
            return True
        return False
