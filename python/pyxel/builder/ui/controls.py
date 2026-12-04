import math

import pyxel

from .events import Property
from .widget import Widget

ENTER = (pyxel.KEY_RETURN, pyxel.KEY_KP_ENTER)
ACTIVATE = (*ENTER, pyxel.KEY_SPACE)


class Label(Widget):
    text = Property("")

    def __init__(self, *args, text="", color=1, **kwargs):
        kwargs.setdefault("width", max(0, len(text) * 4 - 1)) if len(args) < 3 else None
        kwargs.setdefault("height", 7) if len(args) < 4 else None
        super().__init__(*args, **kwargs)
        self.text, self.color = text, color

    def on_draw(self, c):
        c.text(0, (self.height - 5) // 2, self.text, self.color)


class Button(Widget):
    interactive = focusable = True
    events = ("on_release",)
    pressed = Property(False)
    flash = 0.0
    text = Property("")

    def __init__(
        self,
        *args,
        text="",
        icon=None,
        primary=False,
        flat=False,
        repeat=False,
        cancel=False,
        **kwargs,
    ):
        if len(args) < 3:
            kwargs.setdefault("width", max(15, len(text) * 4 + 8))
        if len(args) < 4:
            kwargs.setdefault("height", 15)
        super().__init__(*args, **kwargs)
        self.text, self.icon, self.primary, self.flat, self.repeat = (
            text,
            icon,
            primary,
            flat,
            repeat,
        )
        self.cancel_action = cancel
        self._press = None
        self._delay = 0

    def activate(self):
        from .animation import Animation

        self.flash = 1.0
        Animation(duration=0.08, flash=0).start(self)
        self.dispatch("on_release")

    def on_pointer_down(self, e):
        if e.device != "touch" and getattr(self, "opens_on_press", False):
            self.activate()
            return True
        if self._press is None:
            self._press = ("pointer", e.pointer)
            self._repeat_started = False
            e.grab(self)
            self._delay = 0.3
            self.pressed = True
            if self.repeat and self._press is not None and e.device != "touch":
                self._repeat_started = True
                self.activate()
        return True

    def on_pointer_move(self, e):
        if self._press == ("pointer", e.pointer):
            self.pressed = self.inside(e.x, e.y)
        return True

    def on_pointer_up(self, e):
        if self._press == ("pointer", e.pointer):
            inside = self.inside(e.x, e.y)
            self._press = None
            self.pressed = False
            if (
                inside
                and (self.cancel_action or not self.focusable or self.request_focus())
                and (not self.repeat or not self._repeat_started)
            ):
                self.activate()
        return True

    def on_pointer_cancel(self, e):
        if self._press == ("pointer", e.pointer):
            self._press = None
            self.pressed = False

    def on_key_down(self, e):
        if e.key not in ACTIVATE:
            return False
        if self._press is None:
            self._press = ("key", e.key)
            self.pressed = True
            self._delay = 0.3
            if self.repeat and self._press is not None:
                self.activate()
        return True

    def on_key_up(self, e):
        if self._press == ("key", e.key):
            self._press = None
            self.pressed = False
            if not self.repeat:
                self.activate()
        return True

    def on_key_cancel(self, e):
        if self._press == ("key", e.key):
            self._press = None
            self.pressed = False

    def on_update(self, dt):
        if self.repeat and self.pressed:
            self._delay -= dt
            if self._delay <= 0:
                self._delay = 0.06
                if self.router.commit_focus(self):
                    self._repeat_started = True
                    if self._press[0] == "pointer":
                        self.router.touches.pop(self._press[1], None)
                    self.activate()

    paint_outset = (0, 1)

    def draw_face(self, c, *, latched=False, down=False):
        theme = c.theme
        if not self.enabled:
            c.frame(0, 0, self.width, self.height, theme.face, theme.muted, 2)
            return theme.muted, theme.face, 0
        inverted = latched or (self.primary != down)
        ink, face = (theme.face, theme.ink) if inverted else (theme.ink, theme.face)
        offset = int(down)
        if not latched and not down:
            c.line(2, self.height, self.width - 3, self.height, theme.muted)
        c.frame(0, offset, self.width, self.height, face, theme.ink, 2)
        return ink, face, offset

    def on_draw(self, c):
        latched = getattr(self, "value", False) is True or getattr(
            self, "latched", False
        )
        if self.flat:
            ink = getattr(
                self,
                "text_color",
                c.theme.muted
                if not self.enabled
                else c.theme.accent
                if self.primary
                else c.theme.ink,
            )
            face, y = c.theme.face, 0
        else:
            ink, face, y = self.draw_face(
                c, latched=latched, down=self.pressed or self.flash > 0.3
            )
        if self.icon:
            c.icon(0, y, self.width, self.height, self.icon, ink, face)
        else:
            c.text(
                4
                if getattr(self, "left_align", False)
                else (self.width - 4 * len(self.text) + 1) // 2,
                (self.height - 5) // 2 + y,
                self.text,
                ink,
            )


class ActionArea(Button):
    """One independently focusable action in a control with a shared outline."""

    def on_draw(self, c):
        pass


class SplitButton(Button):
    events = ("on_menu",)
    interactive = focusable = False

    def __init__(self, *args, icon, menu_hint="", **kwargs):
        super().__init__(*args, icon=icon, **kwargs)
        self.main = self.add_widget(
            ActionArea(0, 0, self.height, self.height, hint=self.hint, name=self.name)
        )
        self.arrow = self.add_widget(
            ActionArea(
                self.height,
                0,
                self.width - self.height,
                self.height,
                hint=menu_hint,
                name=self.name + " menu",
            )
        )
        self.main.bind(on_release=lambda _: self.dispatch("on_release"))
        self.arrow.opens_on_press = True
        self.arrow.bind(on_release=lambda _: self.dispatch("on_menu"))

    def on_draw(self, c):
        opened = any(anchor is self for _, anchor, _ in self.router.overlays)
        ink, face, y = self.draw_face(
            c,
            latched=opened,
            down=self.main.pressed or self.main.flash > 0.3 or self.arrow.pressed,
        )
        w = self.height
        c.icon(1, 1 + y, w - 2, w - 2, self.icon, ink, face)
        c.line(w, 3 + y, w, self.height - 4 + y, ink)
        x = w + (self.width - w - 5) // 2 + 1
        c.arrow_down(x, 6 + y, ink)


class ToggleButton(Button):
    value = Property(False)

    def activate(self):
        self.value = not self.value
        super().activate()


class CheckBox(ToggleButton):
    def on_draw(self, c):
        y = (self.height - 9) // 2
        c.frame(0, y, 9, 9, 7)
        if self.value:
            c.rect(2, y + 2, 5, 5, 1)
        c.text(13, y + 2, self.text, 1 if self.enabled else 13)


class SelectionGrid(Widget):
    interactive = focusable = True
    events = ("on_select", "on_activate")
    value = Property(None)

    def __init__(
        self,
        *args,
        items,
        columns,
        cell_width,
        cell_height,
        paint,
        drag_data=None,
        repeat=False,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.items = tuple(items)
        self.columns, self.cell_width, self.cell_height = (
            columns,
            cell_width,
            cell_height,
        )
        self.paint = paint
        self.drag_data, self.repeat = drag_data, repeat
        self._pointer = None
        self._pending = None

    def item_at(self, x, y):
        if not self.inside(x, y) or x // self.cell_width >= self.columns:
            return None
        i = y // self.cell_height * self.columns + x // self.cell_width
        return self.items[i] if i < len(self.items) else None

    def click_target(self, x, y):
        ox, oy = self.origin
        return self.item_at(x - ox, y - oy)

    def select(self, item):
        if item is not None:
            self.value = item
            self.dispatch("on_select", item)

    def on_pointer_down(self, e):
        if self._pointer is None:
            self._pointer = e.pointer
            e.grab(self)
            self._pending = self.item_at(e.x, e.y)
            self._hold_time = 0.3
            self._repeated = False
            if self.drag_data and self._pending is not None:
                e.offer_drag(self, self.drag_data(self._pending))
            if e.device != "touch":
                self.request_focus()
                self.select(self._pending)
        return True

    def on_pointer_move(self, e):
        if self._pointer == e.pointer:
            item = self.item_at(e.x, e.y)
            if self.drag_data:
                if item != self._pending:
                    self._hold_time = None
                return True
            if item != self._pending:
                self._hold_time = 0.3
                self._pending = item
                if e.device != "touch":
                    self.select(item)
        return True

    def on_pointer_up(self, e):
        if self._pointer == e.pointer:
            self._pointer = None
            item = self.item_at(e.x, e.y)
            if self.drag_data and item != self._pending:
                item = None
            self._pending = None
            if item is not None:
                self.request_focus()
                if e.device == "touch":
                    self.select(item)
                if not self._repeated:
                    self.dispatch("on_activate", item)
        return True

    def on_update(self, dt):
        if (
            self.repeat
            and self._pointer is not None
            and self._pending is not None
            and self._hold_time is not None
        ):
            self._hold_time -= dt
            if self._hold_time <= 0:
                if not self.router.commit_focus(self):
                    self._hold_time = None
                    return
                self._repeated = True
                self.router.touches.pop(self._pointer, None)
                self.router.drags.cancel(self._pointer)
                self._hold_time = 0.06
                self.dispatch("on_activate", self._pending)

    def on_pointer_cancel(self, e):
        if self._pointer == e.pointer:
            self._pointer = self._pending = None

    def on_key_down(self, e):
        delta = {
            pyxel.KEY_LEFT: -1,
            pyxel.KEY_RIGHT: 1,
            pyxel.KEY_UP: -self.columns,
            pyxel.KEY_DOWN: self.columns,
        }
        if self.items and e.key in delta:
            i = self.items.index(self.value) if self.value in self.items else 0
            self.select(self.items[max(0, min(len(self.items) - 1, i + delta[e.key]))])
            return True
        if self.value is not None and e.key in ACTIVATE:
            self.dispatch("on_activate", self.value)
            return True
        return False

    def on_draw(self, c):
        for i, item in enumerate(self.items):
            x = i % self.columns * self.cell_width
            y = i // self.columns * self.cell_height
            if y >= self.height:
                break
            self.paint(
                c, item, x, y, self.cell_width, self.cell_height, item == self.value
            )


class ToolGroup(SelectionGrid):
    paint_outset = (0, 1)

    def __init__(self, x, y, tools, *, value, vertical=True, **kwargs):
        self.vertical = vertical
        self.symbols = dict(tools)
        extent = 14 * len(tools) + 1
        super().__init__(
            x,
            y,
            15 if vertical else extent,
            extent if vertical else 15,
            items=self.symbols,
            columns=1 if vertical else len(tools),
            cell_width=15 if vertical else 14,
            cell_height=14 if vertical else 15,
            paint=self.paint_tool,
            **kwargs,
        )
        self.value = value

    def paint_tool(self, c, item, x, y, w, h, selected):
        if x:
            c.line(x, 1, x, 13, c.theme.muted)
        if y:
            c.line(1, y, 13, y, c.theme.muted)
        ink, face = c.theme.ink, c.theme.face
        if selected:
            c.rect(x + 1, y + 1, 13, 13, ink)
            ink, face = face, ink
        c.icon(x + 1, y + 1, 13, 13, self.symbols[item], ink, face)

    def on_draw(self, c):
        c.line(2, self.height, self.width - 3, self.height, c.theme.muted)
        c.frame(0, 0, self.width, self.height, c.theme.face, c.theme.ink, 2)
        super().on_draw(c)


class Slider(Widget):
    cursor = "hand"
    interactive = focusable = True
    allow_scroll = False
    value = Property(0)
    events = ("on_commit",)

    def __init__(self, *args, min=0, max=1, step=1, value=0, **kwargs):
        if len(args) < 3:
            kwargs.setdefault("width", 63)
        if len(args) < 4:
            kwargs.setdefault("height", 11)
        super().__init__(*args, **kwargs)
        self.min, self.max, self.step, self.value = min, max, step, value
        self._pointer = None
        self._start = value

    def set_value(self, v):
        self.value = max(
            self.min,
            min(self.max, self.min + round((v - self.min) / self.step) * self.step),
        )

    def on_pointer_down(self, e):
        if self._pointer is None:
            self._pointer = e.pointer
            self._start = self.value
            at = int(
                (self.width - 5)
                * (self.value - self.min)
                / max(self.step, self.max - self.min)
            )
            self._grip = e.x - at if at <= e.x < at + 5 else 2
            self._start_x = e.x if at <= e.x < at + 5 else None
            self.request_focus()
            e.grab(self)
            self.on_pointer_move(e)
        return True

    def on_pointer_move(self, e):
        if e.pointer == self._pointer:
            self.set_value(
                self._start
                if e.x == self._start_x
                else self.min
                + (self.max - self.min) * (e.x - self._grip) / max(1, self.width - 5)
            )
        return True

    def finish_edit(self):
        if self._pointer is not None:
            self._pointer = None
            if self.value != self._start:
                self.dispatch("on_commit", self.value)
        return True

    def on_pointer_up(self, e):
        if e.pointer == self._pointer:
            self.on_pointer_move(e)
            self.finish_edit()
        return True

    def cancel_edit(self):
        if self._pointer is not None:
            self._pointer = None
            self.value = self._start

    def on_pointer_cancel(self, e):
        if e.pointer == self._pointer:
            self.cancel_edit()

    def on_key_down(self, e):
        moves = {
            pyxel.KEY_LEFT: -1,
            pyxel.KEY_DOWN: -1,
            pyxel.KEY_RIGHT: 1,
            pyxel.KEY_UP: 1,
        }
        if e.key in moves:
            old = self.value
            self.set_value(old + moves[e.key] * self.step)
            if old != self.value:
                self.dispatch("on_commit", self.value)
            return True
        return False

    def on_draw(self, c):
        y = self.height // 2
        c.line(0, y, self.width - 1, y, 1)
        x = int(
            (self.width - 5)
            * (self.value - self.min)
            / max(self.step, self.max - self.min)
        )
        c.frame(x, 0, 5, self.height, 1)


class TextInput(Widget):
    cursor = "ibeam"
    interactive = focusable = True
    events = ("on_commit",)
    value = Property("")
    draft = Property(None)

    def __init__(self, *args, value="", **kwargs):
        super().__init__(*args, **kwargs)
        self.value = value
        self.draft = None
        self.caret = 0
        self.selected = False
        self.invalid = False
        self.composition = ""

    def _changed(self, name, value):
        if name == "value" and getattr(self, "draft", None) is not None:
            self.cancel_edit()
        super()._changed(name, value)

    def display(self, value):
        return str(value)

    def parse(self, text):
        return text

    def begin(self):
        if self.draft is None:
            self.draft = self.display(self.value)
            self.caret = len(self.draft)
            self.selected = True
            self.invalid = False

    def on_pointer_down(self, e):
        if e.device == "touch":
            e.grab(self)
        elif self.request_focus():
            self.begin()
        return True

    def on_pointer_up(self, e):
        if e.device == "touch" and e.clicks and self.request_focus():
            self.begin()
        return True

    def on_text(self, e):
        self.begin()
        if self.selected:
            self.draft = ""
            self.caret = 0
            self.selected = False
        self.draft = self.draft[: self.caret] + e.text + self.draft[self.caret :]
        self.caret += len(e.text)
        self.composition = ""
        self.invalid = False
        return True

    def on_replace_text(self, e):
        self.draft = e.text
        self.caret = max(0, min(len(e.text), e.caret))
        self.selected = False
        self.invalid = False
        self.composition = ""
        return True

    def on_composition(self, e):
        self.begin()
        self.composition = e.text
        return True

    def validate_edit(self):
        if self.draft is None:
            return True
        try:
            self.parse(self.draft)
        except ValueError:
            self.invalid = True
            return False
        return True

    def finish_edit(self):
        if self.draft is None:
            return True
        if not self.validate_edit():
            return False
        value = self.parse(self.draft)
        self.cancel_edit()
        if value != self.value:
            self.value = value
            self.dispatch("on_commit", value)
        return True

    def cancel_edit(self):
        self.draft = None
        self.composition = ""
        self.invalid = False
        self.selected = False

    def on_key_down(self, e):
        if self.composition and e.key in (
            *ENTER,
            pyxel.KEY_ESCAPE,
            pyxel.KEY_LEFT,
            pyxel.KEY_RIGHT,
        ):
            return True
        if e.key == pyxel.KEY_ESCAPE and self.draft is not None:
            self.cancel_edit()
            return True
        if e.key in ENTER:
            return not self.finish_edit() or not self.router.overlays
        if e.key == pyxel.KEY_TAB:
            return not self.finish_edit()
        if e.control and e.key != pyxel.KEY_A:
            return False
        self.begin()
        if e.control and e.key == pyxel.KEY_A:
            self.selected = True
        elif e.key in (pyxel.KEY_BACKSPACE, pyxel.KEY_DELETE):
            if self.selected:
                self.draft = ""
                self.caret = 0
            elif e.key == pyxel.KEY_BACKSPACE and self.caret:
                self.draft = self.draft[: self.caret - 1] + self.draft[self.caret :]
                self.caret -= 1
            elif e.key == pyxel.KEY_DELETE:
                self.draft = self.draft[: self.caret] + self.draft[self.caret + 1 :]
            self.selected = False
        elif e.key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT, pyxel.KEY_HOME, pyxel.KEY_END):
            self.caret = {
                pyxel.KEY_HOME: 0,
                pyxel.KEY_END: len(self.draft),
                pyxel.KEY_LEFT: max(0, self.caret - 1),
                pyxel.KEY_RIGHT: min(len(self.draft), self.caret + 1),
            }[e.key]
            self.selected = False
        return True

    def on_draw(self, c):
        width = getattr(self, "field_width", self.width)
        joined = getattr(self, "stepper", False)
        c.frame(
            0,
            0,
            width,
            self.height,
            c.theme.field,
            c.theme.error if self.invalid else c.theme.ink,
            2,
            "right" if joined else None,
        )
        s = (
            self.display(self.value)
            if self.draft is None
            else self.draft[: self.caret] + self.composition + self.draft[self.caret :]
        )
        count = max(1, (width - 5) // 4)
        offset = max(0, self.caret - count + 1) if self.draft is not None else 0
        y = (self.height - 5) // 2
        x = (
            3 + 4 * max(0, count - len(s))
            if isinstance(self, NumberInput) and self.base != 16
            else 3
        )
        if self.selected and self.focused:
            c.rect(x, y - 1, min(len(s), count) * 4, 7, 6)
        c.text(x, y, s[offset : offset + count], c.theme.ink)
        if self.focused and self.draft is not None and not self.selected:
            c.rect(x + (self.caret - offset) * 4, y - 1, 1, 7, 1)


class _StepArrow(ActionArea):
    focusable = False

    def __init__(self, x, y, delta):
        direction = "Up" if delta > 0 else "Down"
        super().__init__(
            x,
            y,
            8,
            7,
            repeat=True,
            hint=f"{direction} by 1 (Shift: 10), hold to repeat",
        )
        self.delta = delta
        self.multiplier = 1

    @property
    def available(self):
        field = self.parent
        if self.delta > 0:
            return field.max is None or field.value < field.max
        return field.min is None or field.value > field.min

    def on_pointer_down(self, e):
        if self.available and self._press is None:
            self.multiplier = 10 if e.shift else 1
            return super().on_pointer_down(e)
        return True

    def activate(self):
        self.parent.step(self.delta * self.multiplier)


class NumberInput(TextInput):
    def __init__(
        self,
        *args,
        value=0,
        min=None,
        max=None,
        base=10,
        decimals=0,
        stepper=False,
        **kwargs,
    ):
        super().__init__(*args, value=value, **kwargs)
        self.min, self.max, self.base = min, max, base
        self.stepper = stepper
        self.decimals = decimals
        self.field_width = self.width - 8 if stepper else self.width
        self.arrows = []
        if stepper:
            for i, delta in enumerate((1, -1)):
                self.arrows.append(
                    self.add_widget(_StepArrow(self.field_width, i * 8, delta))
                )

    def on_wheel(self, e):
        if self.stepper and not self.focused and e.dy:
            if self.router.commit_focus(self) and self.router.active(self):
                self.step(e.dy * (10 if e.shift else 1))
            return True
        return False

    def step(self, delta):
        if self.finish_edit():
            v = self.value + delta
            if self.min is not None:
                v = max(self.min, v)
            if self.max is not None:
                v = min(self.max, v)
            if v != self.value:
                self.value = v
                self.dispatch("on_commit", v)

    def on_draw(self, c):
        super().on_draw(c)
        if not self.stepper:
            return
        x = self.field_width - 1
        theme = c.theme
        c.frame(
            x,
            0,
            9,
            15,
            theme.face,
            theme.ink if self.enabled else theme.muted,
            2,
            "left",
        )
        c.line(x + 1, 7, x + 7, 7, theme.muted)
        for i, part in enumerate(self.arrows):
            top = 8 * i
            down = part.pressed and self.enabled
            if down:
                c.rect(x + 1, top + (i == 0), 7, 6, theme.ink)
            ink = (
                theme.face
                if down
                else theme.ink
                if part.available and self.enabled
                else theme.muted
            )
            c.pset(x + 4, top + 3, ink)
            c.line(
                x + 3,
                top + (4 if i == 0 else 2),
                x + 5,
                top + (4 if i == 0 else 2),
                ink,
            )

    def edit_value(self):
        return self.value if self.draft is None else self.parse(self.draft)

    def parse(self, text):
        v = float(text) if self.decimals else int(text, self.base)
        if self.decimals and not math.isfinite(v):
            raise ValueError("Invalid number")
        if (self.min is not None and v < self.min) or (
            self.max is not None and v > self.max
        ):
            raise ValueError("Number outside range")
        return v

    def display(self, value):
        if self.decimals:
            return f"{value:.{self.decimals}f}"
        if self.base == 16:
            return f"{value:0{max(1, (self.field_width - 5) // 4)}X}"
        return str(value)
