import pyxel

from .events import EventDispatcher, Property


def intersection(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    return (
        x,
        y,
        max(0, min(a[0] + a[2], b[0] + b[2]) - x),
        max(0, min(a[1] + a[3], b[1] + b[3]) - y),
    )


def contains(rect, x, y):
    left, top, width, height = rect
    return left <= x < left + width and top <= y < top + height


class Widget(EventDispatcher):
    events = ("focused",)
    visible = Property(True)
    enabled = Property(True)
    focusable = False
    interactive = False
    mouse_buttons = (0, pyxel.MOUSE_BUTTON_LEFT)
    paint_outset = (0, 0)

    def __init__(
        self,
        x=0,
        y=0,
        width=0,
        height=0,
        *,
        name="",
        hint="",
        stretch=False,
        min_width=0,
        min_height=0,
    ):
        super().__init__()
        self.x, self.y = x, y
        self.width, self.height = width, height
        self.preferred_width, self.preferred_height = width, height
        self.min_width, self.min_height = min_width, min_height
        self.stretch = stretch
        self.name, self.hint = name, hint
        self.parent = None
        self.children = []
        self._router = None

    @property
    def root(self):
        node = self
        while node.parent is not None:
            node = node.parent
        return node

    @property
    def router(self):
        root = self.root
        if root._router is None:
            from .routing import Router

            root._router = Router(root)
        return root._router

    def add_widget(self, child):
        if child.parent is not None or child in self.ancestors():
            raise ValueError("Widget already attached or would create a cycle")
        if child._router:
            child._router.cancel_all()
            child._router.disconnect_input()
            child._router = None
        child.parent = self
        self.children.append(child)
        return child

    def remove_widget(self, child):
        if child.parent is not self:
            raise ValueError("Widget is not a child")
        router = self.root._router
        self.children.remove(child)
        child.parent = None
        if router:
            router.invalidate(child)

    def ancestors(self):
        node = self
        while node:
            yield node
            node = node.parent

    @property
    def origin(self):
        if self.parent is None:
            return self.x, self.y
        px, py = self.parent.origin
        dx, dy = self.parent.child_offset(self)
        return px + self.x + dx, py + self.y + dy

    def child_offset(self, child):
        return 0, 0

    @property
    def bounds(self):
        return *self.origin, self.width, self.height

    def _changed(self, name, value):
        if name in ("visible", "enabled") and not value and self.root._router:
            self.router.invalidate(self)
        super()._changed(name, value)

    @property
    def focused(self):
        return self.root._router is not None and self.router.focus is self

    def request_focus(self):
        return self.router.set_focus(self)

    def layout_size(self):
        return self.preferred_width, self.preferred_height

    def layout(self):
        pass

    def arrange(self):
        self.layout()
        for child in tuple(self.children):
            if child.visible:
                child.arrange()

    @property
    def visible_bounds(self):
        clip = self.bounds
        for parent in self.ancestors():
            if not parent.visible:
                return (0, 0, 0, 0)
            clip = intersection(clip, parent.bounds)
        return clip

    def inside(self, x, y):
        ox, oy = self.origin
        return all(contains(w.bounds, x + ox, y + oy) for w in self.ancestors())

    def hit(self, x, y):
        if self.visible and contains(self.bounds, x, y):
            for child in reversed(self.children):
                if found := child.hit(x, y):
                    return found
            if self.interactive:
                return self
        return None

    def click_target(self, x, y):
        """Identify the item under a point in root coordinates."""
        return self

    def on_draw(self, canvas):
        pass

    def on_update(self, dt):
        pass

    def advance(self, dt):
        if self.visible:
            children = tuple(self.children)
            self.on_update(dt)
            for child in children:
                if child.parent is self:
                    child.advance(dt)

    def connect_input(self):
        self.router.connect_input()

    def disconnect_input(self):
        self.router.disconnect_input()

    def update(self, events=None, *, dt=None, on_unhandled=None):
        self.router.update(events, dt, on_unhandled)

    def draw(self, target=None):
        from .drawing import draw_tree

        self.arrange()
        draw_tree(self, target)


class BoxLayout(Widget):
    def __init__(self, *args, orientation="horizontal", padding=0, spacing=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.orientation = orientation
        self.padding, self.spacing = padding, spacing

    def layout(self):
        horizontal = self.orientation == "horizontal"
        children = [c for c in self.children if c.visible]
        available = (
            (self.width if horizontal else self.height)
            - 2 * self.padding
            - max(0, len(children) - 1) * self.spacing
        )
        mins = [c.min_width if horizontal else c.min_height for c in children]
        basis = [
            max(m, c.layout_size()[0 if horizontal else 1]) if not c.stretch else m
            for m, c in zip(mins, children)
        ]
        extra = available - sum(basis)
        growing = [i for i, c in enumerate(children) if c.stretch]
        if extra > 0 and growing:
            q, r = divmod(extra, len(growing))
            for index, i in enumerate(growing):
                basis[i] += q + (index < r)
        while extra < 0:
            shrinking = [
                i
                for i, size in enumerate(basis)
                if size > mins[i]
                and not children[i].stretch
                and not getattr(children[i], "fixed", False)
            ]
            if not shrinking:
                break
            q, r = divmod(-extra, len(shrinking))
            for index, i in enumerate(shrinking):
                change = min(basis[i] - mins[i], q + (index < r))
                basis[i] -= change
                extra += change
        pos = self.padding
        for child, size in zip(children, basis):
            if horizontal:
                child.x, child.y = pos, self.padding
                child.width, child.height = (
                    size,
                    child.preferred_height or max(0, self.height - 2 * self.padding),
                )
            else:
                child.x, child.y = self.padding, pos
                child.width, child.height = (
                    child.preferred_width or max(0, self.width - 2 * self.padding),
                    size,
                )
            pos += size + self.spacing
