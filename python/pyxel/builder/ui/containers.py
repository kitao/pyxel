import pyxel

from .controls import ENTER, Button, Label
from .events import Property
from .widget import Widget


class Panel(Widget):
    paint_outset = (1, 1)
    interactive = True
    folded = Property(False)
    header_height = 23

    def __init__(self, *args, title="", collapsible=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.title = title
        body_y = self.header_height - 1
        self.body = self.add_widget(
            Widget(0, body_y, self.width, max(0, self.height - body_y))
        )
        self.header = self.add_widget(Widget(0, 0, self.width, body_y))
        self.caption = self.header.add_widget(
            Label(6, 4, len(title) * 4, 15, text=title.upper())
        )
        self.fold_button = None
        if collapsible:
            self.fold_button = self.header.add_widget(
                Button(self.width - 21, 4, 15, 15)
            )
            self.fold_button.bind(on_release=self._toggle)
        self.bind(folded=self._fold)

    @property
    def expanded_height(self):
        return self.preferred_height

    @expanded_height.setter
    def expanded_height(self, height):
        self.preferred_height = height
        if not self.folded:
            self.height = height

    def layout_size(self):
        return (
            self.preferred_width,
            self.header_height if self.folded else self.expanded_height,
        )

    def _toggle(self, _):
        self.folded = not self.folded

    def _fold(self, _, folded):
        self.body.visible = not folded
        self.height = self.header_height if folded else self.expanded_height

    def layout(self):
        self.body.width = self.header.width = self.width
        self.body.y = self.header.height = self.header_height - 1
        self.body.height = max(0, self.height - self.body.y)
        if self.fold_button:
            self.fold_button.hint = "Unfold" if self.folded else "Fold"
            self.fold_button.x = self.width - 21
            chevron = ("....#....", "...#.#...", "..#...#..", ".#.....#.", "#.......#")
            self.fold_button.icon = chevron[::-1] if self.folded else chevron

    def on_draw(self, c):
        c.shadow(self.width, self.height, c.theme.accent, self.paint_outset[0])
        c.frame(0, 0, self.width, self.height, c.theme.face, c.theme.ink)
        if not self.folded:
            c.line(1, self.body.y, self.width - 2, self.body.y, 13)


class ScrollView(Widget):
    mouse_buttons = (pyxel.MOUSE_BUTTON_RIGHT,)
    interactive = True
    scroll_x = Property(0)
    scroll_y = Property(0)

    def __init__(self, *args, content_width=None, content_height=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.content_width = self.width if content_width is None else content_width
        self.content_height = self.height if content_height is None else content_height
        self._pans = {}
        self.fixed_bottom = 0

    def child_offset(self, child):
        return -self.scroll_x, -self.scroll_y

    def scroll_to(self, x, y):
        self.scroll_x = max(0, min(max(0, self.content_width - self.width), round(x)))
        self.scroll_y = max(0, min(max(0, self.content_height - self.height), round(y)))

    def layout(self):
        self.scroll_to(self.scroll_x, self.scroll_y)

    def can_pan(self, dx, dy):
        return bool(
            (dx and abs(dx) >= abs(dy) and self.content_width > self.width)
            or (dy and abs(dy) >= abs(dx) and self.content_height > self.height)
        )

    def pan_by(self, dx, dy):
        old = self.scroll_x, self.scroll_y
        self.scroll_to(old[0] + dx, old[1] + dy)
        return old != (self.scroll_x, self.scroll_y)

    def start_pan(self, e):
        self._pans[e.pointer] = (e.x, e.y)

    def on_pointer_down(self, e):
        if e.device == "touch" or e.button == pyxel.MOUSE_BUTTON_RIGHT:
            e.grab(self)
            self.start_pan(e)
            return True
        return False

    def on_pointer_move(self, e):
        if e.pointer in self._pans:
            x, y = self._pans[e.pointer]
            self.pan_by(x - e.x, y - e.y)
            self.start_pan(e)
        return True

    def on_pointer_up(self, e):
        self._pans.pop(e.pointer, None)
        return True

    on_pointer_cancel = on_pointer_up

    def on_wheel(self, e):
        dx, dy = (-16 * e.dy, 0) if e.shift else (-16 * e.dx, -16 * e.dy)
        handled = False
        for view in self.ancestors():
            if not isinstance(view, ScrollView):
                continue
            old_x, old_y = view.scroll_x, view.scroll_y
            if view.pan_by(dx, dy):
                handled = True
                dx -= view.scroll_x - old_x
                dy -= view.scroll_y - old_y
            if not dx and not dy:
                break
        return handled


class ScrollBar(Widget):
    interactive = focusable = True
    allow_scroll = False

    def __init__(self, *args, view, vertical=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.view, self.vertical = view, vertical
        self._drag = None

    def metrics(self):
        length = self.height if self.vertical else self.width
        view = self.view
        shown, total, pos = (
            (view.height, view.content_height, view.scroll_y)
            if self.vertical
            else (view.width, view.content_width, view.scroll_x)
        )
        if self.vertical:
            shown -= view.fixed_bottom
            total -= view.fixed_bottom
        length = max(1, length - 2)
        size = min(length, max(6, int(length * shown / max(1, total))))
        limit = max(0, total - shown)
        start = 1 + (int((length - size) * pos / limit) if limit else 0)
        return length, size, limit, start

    def position(self, pos):
        view = self.view
        view.scroll_to(view.scroll_x, pos) if self.vertical else view.scroll_to(
            pos, view.scroll_y
        )

    def on_pointer_down(self, e):
        if self._drag:
            return True
        _length, size, limit, start = self.metrics()
        at = e.y if self.vertical else e.x
        if limit and not start <= at < start + size:
            page = self.view.height if self.vertical else self.view.width
            now = self.view.scroll_y if self.vertical else self.view.scroll_x
            self.position(now + (page if at >= start + size else -page))
        elif limit:
            self._drag = (e.pointer, at - start)
            e.grab(self)
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[0] == e.pointer:
            length, size, limit, _ = self.metrics()
            self.position(
                ((e.y if self.vertical else e.x) - self._drag[1] - 1)
                * limit
                / max(1, length - size)
            )
        return True

    def on_pointer_up(self, e):
        if self._drag and self._drag[0] == e.pointer:
            self._drag = None
        return True

    on_pointer_cancel = on_pointer_up

    def on_wheel(self, e):
        return self.view.on_wheel(e)

    def on_key_down(self, e):
        step = {
            pyxel.KEY_LEFT: -1,
            pyxel.KEY_UP: -1,
            pyxel.KEY_RIGHT: 1,
            pyxel.KEY_DOWN: 1,
        }.get(e.key)
        if step:
            self.position(
                (self.view.scroll_y if self.vertical else self.view.scroll_x) + step * 8
            )
            return True
        return False

    def on_draw(self, c):
        _length, size, limit, start = self.metrics()
        c.rect(0, 0, self.width, self.height, c.theme.face)
        c.frame(0, 0, self.width, self.height, None, c.theme.muted, 2)
        if limit:
            if self.vertical:
                c.frame(1, start, self.width - 2, size, c.theme.ink, c.theme.ink)
            else:
                c.frame(start, 1, size, self.height - 2, c.theme.ink, c.theme.ink)


class Popup(Widget):
    interactive = True
    dismiss_outside = True

    def show(self, anchor):
        self.anchor = anchor
        return anchor.router.open(self, anchor)

    def layout(self):
        rx, ry = self.root.origin
        x, y = self.anchor.origin
        scope = self.root
        for item in self.router.overlays:
            if item[0] is self:
                break
            scope = item[0]
        left, top, w, h = scope.bounds
        self.x = max(left, min(x, left + w - self.width)) - rx
        below = y + self.anchor.height + 1
        self.y = (
            max(
                top,
                min(
                    below if below + self.height <= top + h else y - self.height - 2,
                    top + h - self.height,
                ),
            )
            - ry
        )

    paint_outset = (1, 1)

    def on_draw(self, c):
        c.shadow(self.width, self.height, c.theme.muted)
        c.frame(0, 0, self.width, self.height, c.theme.face)


class MenuItem(Button):
    def on_draw(self, c):
        active = self.latched
        if active or self.router.hover is self or self.pressed:
            c.rect(
                0,
                0,
                self.width,
                self.height,
                c.theme.ink if active else c.theme.selection,
            )
        c.text(3, 2, self.text, c.theme.face if active else c.theme.ink)


class Menu(Popup):
    events = ("on_select",)

    def __init__(self, options, *, selected=None, min_width=31, **kwargs):
        options = list(options)
        super().__init__(
            width=max(
                min_width, max((len(label) for _, label in options), default=0) * 4 + 7
            ),
            height=4 + len(options) * 9,
            **kwargs,
        )
        for i, (value, label) in enumerate(options):
            b = self.add_widget(
                MenuItem(1, 2 + i * 9, self.width - 2, 9, text=label, flat=True)
            )
            b.latched = value == selected
            b.bind(on_release=lambda _, v=value: self.choose(v))

    def choose(self, v):
        self.router.close(self)
        self.dispatch("on_select", v)

    def on_key_down(self, e):
        if e.key in (pyxel.KEY_DOWN, pyxel.KEY_UP):
            i = (
                self.children.index(self.router.focus)
                if self.router.focus in self.children
                else 0
            )
            self.children[
                (i + (1 if e.key == pyxel.KEY_DOWN else -1)) % len(self.children)
            ].request_focus()
            return True
        return False


class DropDown(Button):
    opens_on_press = True
    value = Property(None)

    def __init__(self, *args, options, value=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.options = list(options)
        self.value = self.options[0][0] if value is None and self.options else value

    def activate(self):
        menu = Menu(self.options, selected=self.value, min_width=self.width)
        menu.bind(on_select=self._select)
        menu.show(self)

    def _select(self, _, value):
        self.value = value

    def on_draw(self, c):
        opened = any(anchor is self for _, anchor, _ in self.router.overlays)
        ink, _, _ = self.draw_face(c, latched=opened)
        c.text(4, (self.height - 5) // 2, dict(self.options).get(self.value, ""), ink)
        c.arrow_down(self.width - 9, 6, ink)


class TabBar(Widget):
    value = Property(None)

    def __init__(self, *args, items, **kwargs):
        super().__init__(*args, **kwargs)
        self.buttons = {}
        for value, icon, hint, x in items:
            b = self.add_widget(
                Button(x, 0, 31, 15, icon=icon, hint=hint, name=str(value))
            )
            b.bind(on_release=lambda _, v=value: setattr(self, "value", v))
            self.buttons[value] = b
        self.bind(value=self._select)

    def _select(self, _, value):
        for k, b in self.buttons.items():
            b.latched = k == value


class Dialog(Panel):
    paint_outset = (2, 2)
    events = ("on_accept",)

    def on_key_down(self, e):
        if e.key in ENTER:
            self.dispatch("on_accept")
            return True
        return False

    def show(self, anchor):
        return anchor.router.open(self, anchor)
