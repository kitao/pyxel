import pyxel

from .properties import EventDispatcher, Property
from .theme import Theme

DEFAULT_THEME = Theme()


def intersect(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return x0, y0, max(0, x1 - x0), max(0, y1 - y0)


def inside(rect, x, y):
    return rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]


class Widget(EventDispatcher):
    """A node of a widget tree.

    As with Cube nodes, the application builds a tree and calls update() and
    draw() on its root every frame. Positions are relative to the parent, and
    on_draw(g) draws through the Painter g in local pixels clipped to the widget.

    Input handlers (on_pointer_down, on_key_down, ...) return True to stop the
    event; results are announced to listeners bound with bind().
    """

    visible = Property(True)
    enabled = Property(True)
    hint = Property("")  # text, or a function giving it
    opacity = Property(1.0)  # 0-1, multiplied by ancestors and applied as dither
    offset_x = Property(0)  # drawn displacement that layout leaves alone
    offset_y = Property(0)

    kind = "control"  # spacing role in a Row: control, icon, label, ink, gap
    focusable = False
    clips_children = False
    outset = (0, 0, 0, 0)  # pixels drawn left, above, right, and below the box
    cursor = None
    mouse_buttons = (pyxel.MOUSE_BUTTON_LEFT,)
    yields_to_scroll = True  # a touch that starts here may turn into a scroll

    def __init__(
        self,
        *children,
        name="",
        width=None,
        height=None,
        grow=0,
        align_self=None,
        visible=True,
        enabled=True,
        hint="",
        theme=None,
    ):
        EventDispatcher.__init__(self)
        self.name = name
        self.parent = None
        self._children = []
        self.x = self.y = 0
        self.fixed_width, self.fixed_height = width, height
        self.width, self.height = width or 0, height or 0
        self.grow = grow
        self.align_self = align_self  # cross placement in a Row or Column
        self.visible, self.enabled, self.hint = visible, enabled, hint
        self._theme = theme
        self._root_state = None
        for child in children:
            self.add_child(child)

    # Hierarchy

    @property
    def children(self):
        return tuple(self._children)

    @property
    def root(self):
        node = self
        while node.parent is not None:
            node = node.parent
        return node

    def ancestors(self):
        node = self
        while node is not None:
            yield node
            node = node.parent

    def add_child(self, child, index=None):
        if child is None:
            return None
        if child.parent is not None:
            raise ValueError("Widget already has a parent")
        if self in child.ancestors():
            raise ValueError("Widget cannot be its own descendant")
        child.parent = self
        if index is None:
            self._children.append(child)
        else:
            self._children.insert(index, child)
        return child

    def remove_child(self, child):
        if child.parent is not self:
            raise ValueError("Widget is not a child")
        self._children.remove(child)
        child.parent = None

    def clear_children(self):
        for child in self.children:
            self.remove_child(child)

    def find_by_name(self, name):
        found = [self] if self.name == name else []
        for child in self._children:
            found += child.find_by_name(name)
        return found

    @property
    def theme(self):
        for node in self.ancestors():
            if node._theme is not None:
                return node._theme
        return DEFAULT_THEME

    @theme.setter
    def theme(self, theme):
        self._theme = theme

    # Geometry

    @property
    def screen_origin(self):
        x, y = self.x + round(self.offset_x), self.y + round(self.offset_y)
        node = self.parent
        while node is not None:
            dx, dy = node.content_offset()
            x += node.x + round(node.offset_x) + dx
            y += node.y + round(node.offset_y) + dy
            node = node.parent
        return x, y

    @property
    def screen_rect(self):
        return (*self.screen_origin, self.width, self.height)

    def content_offset(self):
        """Where children are drawn relative to their own positions."""
        return 0, 0

    def contains(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    @property
    def shown(self):
        """Whether the widget and all its ancestors are visible."""
        return all(node.visible for node in self.ancestors())

    @property
    def active(self):
        """Whether the widget is shown and takes input."""
        return all(node.visible and node.enabled for node in self.ancestors())

    # Layout

    def preferred_size(self):
        """The natural size, used where width or height is not fixed."""
        return self.width, self.height

    def measure(self):
        width, height = self.fixed_width, self.fixed_height
        if width is None or height is None:
            natural = self.preferred_size()
            width = natural[0] if width is None else width
            height = natural[1] if height is None else height
        return width, height

    def air_below(self):
        """Pixels drawn below the box, such as a shadow, that spacing counts as air."""
        return self.outset[3]

    def layout(self):
        """Place the children. By default they keep their own positions and
        take their measured size."""
        for child in self._children:
            child.width, child.height = child.measure()

    def arrange(self):
        self.layout()
        for child in self._children:
            if child.visible:
                child.arrange()

    # Focus

    @property
    def focused(self):
        state = self.root._root_state
        return state is not None and state.focus is self

    def request_focus(self):
        state = self.root._root_state
        return state.set_focus(self) if state else False

    def commit_edit(self):
        """Confirm a pending entry before input moves elsewhere.

        Returns False to keep the focus, such as for an invalid entry.
        """
        return True

    def cancel_edit(self):
        pass

    def focus_rect(self):
        return 0, 0, self.width, self.height

    def scroll_into_view(self):
        x, y, w, h = self.focus_rect()
        node = self
        while node.parent is not None:
            parent = node.parent
            x, y = x + node.x, y + node.y
            parent.reveal(x, y, w, h)
            dx, dy = parent.content_offset()
            x, y = x + dx, y + dy
            node = parent

    def reveal(self, x, y, w, h):
        """Scroll so that the rectangle in content coordinates is in view."""

    # Input handlers: return True to take the event

    def on_pointer_down(self, e):
        return False

    def on_pointer_move(self, e):
        return False

    def on_pointer_up(self, e):
        return False

    def on_pointer_cancel(self, e):
        return False

    def on_pointer_enter(self, e):
        return False

    def on_pointer_leave(self, e):
        return False

    def on_wheel(self, e):
        return False

    def on_key_preview(self, e):
        return False

    def on_key_down(self, e):
        return False

    def on_key_up(self, e):
        return False

    def on_key_cancel(self, e):
        return False

    def on_text(self, e):
        return False

    def on_composition(self, e):
        return False

    def on_file_drop(self, e):
        return False

    def on_drag_over(self, e):
        return False

    def on_drag_leave(self, e):
        return False

    def on_drop(self, e):
        return False

    def on_close_request(self, e):
        return False

    def on_restart_request(self, e):
        return False

    def on_focus(self):
        pass

    def on_blur(self):
        pass

    def alert(self):
        """Text that outranks hover hints while this widget has the focus."""
        return ""

    # Touch panning, for widgets that scroll their contents

    pannable = False

    def can_pan(self, dx, dy):
        return False

    def begin_pan(self, pointer):
        pass

    # Status and drag sources

    def show_message(self, text, frames=None):
        self.root._state().message(text, frames)

    def status_text(self):
        return self.root._state().hint()

    def offer_drag(self, e, data, paint=None):
        """Let this press become a drag carrying data once it leaves the widget."""
        self.root._state().offer_drag(e.pointer, self, data, paint)

    # Per-item input

    def item_at(self, x, y):
        """The item under a local point, which double clicks compare."""
        return self

    def hint_at(self, x, y):
        """The hint for a local point: hint, or what it returns if callable."""
        return self.hint() if callable(self.hint) else self.hint

    def cursor_at(self, x, y):
        return self.cursor

    # Update and draw

    def on_update(self):
        pass

    def on_draw(self, g):
        pass

    def on_draw_over(self, g):
        """Draw above the children, in the same clip as on_draw."""

    def update(self, events=None):
        """Process this frame's input and advance the tree under this root.

        events replaces the host's input with a list of raw events, as tests do.
        """
        if self.parent is not None:
            raise ValueError("Only a root widget can be updated")
        self._state().update(events)

    def draw(self, target=None):
        """Lay out and draw the tree under this root, then its popups."""
        if self.parent is not None:
            raise ValueError("Only a root widget can be drawn")
        self._state().draw(pyxel.screen if target is None else target)

    def _state(self):
        if self._root_state is None:
            from .routing import RootState

            self._root_state = RootState(self)
        return self._root_state

    def _advance(self):
        if not self.visible:
            return
        self.on_update()
        for child in self.children:
            if child.parent is self:
                child._advance()

    def _paint(self, g, ox, oy, clip, alpha=1.0, theme=None):
        alpha *= self.opacity
        if not self.visible or alpha <= 0:
            return
        theme = self._theme or theme or DEFAULT_THEME
        ox, oy = ox + round(self.offset_x), oy + round(self.offset_y)
        left, top, right, bottom = self.outset
        own = intersect(
            clip,
            (
                ox - left,
                oy - top,
                self.width + left + right,
                self.height + top + bottom,
            ),
        )
        drawn = own[2] > 0 and own[3] > 0
        if drawn:
            g.begin(ox, oy, own, alpha, theme)
            self.on_draw(g)
            g.end()
        inner = intersect(clip, (ox, oy, self.width, self.height))
        child_clip = inner if self.clips_children else clip
        if child_clip[2] and child_clip[3]:
            dx, dy = self.content_offset()
            for child in self._children:
                child._paint(
                    g, ox + dx + child.x, oy + dy + child.y, child_clip, alpha, theme
                )
        if drawn:
            g.begin(ox, oy, own, alpha, theme)
            self.on_draw_over(g)
            g.end()

    def _hit(self, x, y, ox, oy, clip):
        if not self.visible:
            return None
        ox, oy = ox + round(self.offset_x), oy + round(self.offset_y)
        rect = (ox, oy, self.width, self.height)
        child_clip = intersect(clip, rect) if self.clips_children else clip
        dx, dy = self.content_offset()
        for child in reversed(self._children):
            found = child._hit(x, y, ox + dx + child.x, oy + dy + child.y, child_clip)
            if found is not None:
                return found
        if inside(intersect(clip, rect), x, y):
            return self
        return None
