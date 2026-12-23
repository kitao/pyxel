import pyxel

from .properties import EventDispatcher, Property
from .theme import Theme

DEFAULT_THEME = Theme()


# A node of a widget tree. Positions are relative to the parent, and on_draw(g)
# draws through the Painter g in local pixels clipped to the widget.
class Widget(EventDispatcher):
    # Variables:
    #   visible
    #   enabled
    #   hint
    #   opacity
    #   offset_x
    #   offset_y
    #
    # Events:
    #   none

    visible = Property(True)
    enabled = Property(True)
    hint = Property("")  # Text, or a function giving it
    opacity = Property(1.0)  # 0-1, multiplied by ancestors and applied as dither
    offset_x = Property(0)  # Drawn displacement that layout leaves alone
    offset_y = Property(0)

    kind = "control"  # Spacing role for Row and Column (see Theme.gap_between)
    focusable = False
    clips_children = False
    outset = (0, 0, 0, 0)  # Pixels drawn left, above, right, and below the box
    cursor = None
    disabled_hint = ""  # Explain how to enable an unavailable control
    text_input = False  # End text input when a command commits the entry
    cancels_edit = False  # This control dismisses an entry even if it is invalid
    mouse_buttons = (pyxel.MOUSE_BUTTON_LEFT,)
    pannable = False  # Scrolls its contents when a touch drags over them
    yields_to_pan = True  # A touch that starts here may turn into a pan

    def __init__(
        self,
        *children,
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
        self.parent = None
        self._children = []
        self.x = self.y = 0
        self.fixed_width, self.fixed_height = width, height
        self.width, self.height = width or 0, height or 0
        self.grow = grow
        self.align_self = align_self  # Cross placement in a Row or Column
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
        if child in self.ancestors():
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
        state = self.root._root_state
        if state is not None:
            state.detach(child)
        self._children.remove(child)
        child.parent = None

    def clear_children(self):
        for child in self.children:
            self.remove_child(child)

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

    # Where children are drawn relative to their own positions
    def content_offset(self):
        return 0, 0

    def contains(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    @property
    def shown(self):
        return all(node.visible for node in self.ancestors())

    @property
    def active(self):
        return all(node.visible and node.enabled for node in self.ancestors())

    # Layout

    # The natural size, used where width or height is not fixed
    def preferred_size(self):
        return self.width, self.height

    def measure(self):
        width, height = self.fixed_width, self.fixed_height
        if width is None or height is None:
            natural = self.preferred_size()
            width = natural[0] if width is None else width
            height = natural[1] if height is None else height
        return width, height

    # Pixels drawn below the box, such as a shadow, that spacing counts as air
    def air_below(self):
        return self.outset[3]

    # By default the children keep their own positions and take their measured
    # size
    def layout(self):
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

    # Confirm a pending entry before input moves elsewhere; False keeps the
    # focus, such as for an invalid entry
    def commit_edit(self):
        return True

    def cancel_edit(self):
        pass

    def focus_rect(self):
        return 0, 0, self.width, self.height

    # The area outlined while focused, or None if the widget itself shows it
    def focus_ring(self):
        return self.focus_rect()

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

    # Scroll so that the rectangle in content coordinates is in view
    def reveal(self, x, y, w, h):
        pass

    def on_focus(self):
        pass

    def on_blur(self):
        pass

    # Input handlers, which return True to take the event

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

    def on_pointer_hover(self, e):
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

    # Touch panning, for widgets that scroll their contents

    def can_pan(self, dx, dy):
        return False

    def begin_pan(self, pointer):
        pass

    # Status and drag sources

    def show_message(self, text, frames=None, *, until_input=False):
        self.root._state().message(text, frames, until_input=until_input)

    # The status line's text: a focused entry's alert, a message, or the hover
    # hint
    def status_text(self):
        return self.root._state().status_text()

    # Text that outranks hover hints while this widget has the focus
    def alert(self):
        return ""

    # Let this press become a drag carrying data once it leaves the widget
    def offer_drag(self, e, data, paint=None):
        self.root._state().offer_drag(e.pointer, self, data, paint)

    # Per-item input

    # The item under a local point, which double clicks compare
    def item_at(self, x, y):
        return self

    def focus_hint(self):
        return self.hint() if callable(self.hint) else self.hint

    def hint_at(self, x, y):
        return self.focus_hint()

    def drag_hint(self, pointer):
        return ""

    def cursor_at(self, x, y):
        return self.cursor

    # End a drag in progress as a release where the pointer is would, so that
    # a command acts on its result. Return whether there was one.
    def finish_drag(self):
        return False

    # Update and draw

    def on_update(self):
        pass

    def on_draw(self, g):
        pass

    # Draw above the children, in the same clip as on_draw
    def on_draw_over(self, g):
        pass

    # The root draws the backdrop only below the foremost modal.
    def on_draw_modal(self, g):
        pass

    def dialog_area(self):
        return 0, 0, self.width, self.height

    # Process this frame's input and advance the tree under this root; events
    # replaces the host's input with a list of raw events, as tests do
    def update(self, events=None):
        if self.parent is not None:
            raise ValueError("Only a root widget can be updated")
        self._state().update(events)

    # Offscreen images include the widgets and popups but not the mouse.
    def draw(self, target=None):
        if self.parent is not None:
            raise ValueError("Only a root widget can be drawn")
        self._state().draw(target)

    def _state(self):
        if self._root_state is None:
            from .routing import RootState  # Deferred, as routing imports this module

            self._root_state = RootState(self)
        return self._root_state

    def _advance(self):
        if not self.visible:
            return
        self.on_update()
        for child in self.children:
            if child.parent is self:
                child._advance()

    # Painting and hit testing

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
            if self is g.focus and (rect := self.focus_ring()):
                self._draw_focus_ring(g, rect, inner)

    def _draw_focus_ring(self, g, rect, inner):
        # Outline the visible area, before its parent paints overlays.
        # Clipping the outline itself can hide all four sides after scrolling.
        ox, oy = g.origin
        fx, fy, fw, fh = rect
        x, y, w, h = intersect((ox + fx, oy + fy, fw, fh), inner)
        if w and h:
            frame = (x - 1, y - 1, w + 2, h + 2)
            radius = 1 if self.parent and self.parent.clips_children else 2
            g.begin(0, 0, frame, g.alpha, g.theme)
            g.frame(*frame, g.theme.accent, None, radius)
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


def intersect(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return x0, y0, max(0, x1 - x0), max(0, y1 - y0)


def inside(rect, x, y):
    return rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]
