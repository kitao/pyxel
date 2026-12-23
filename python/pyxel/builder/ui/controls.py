import math

import pyxel

from .drawing import ink_box
from .properties import Property
from .widget import Widget

ENTER_KEYS = (pyxel.KEY_RETURN, pyxel.KEY_KP_ENTER)
ACTIVATE_KEYS = (*ENTER_KEYS, pyxel.KEY_SPACE)


class Label(Widget):
    # Variables:
    #   text
    #   color
    #
    # Events:
    #   none

    kind = "label"
    text = Property("")
    color = Property(None)

    def __init__(self, text="", *, color=None, **kw):
        super().__init__(**kw)
        self.text, self.color = text, color

    def preferred_size(self):
        theme = self.theme
        return theme.text_width(self.text), theme.control_height

    def on_draw(self, g):
        theme = self.theme
        color = self.color if self.color is not None else theme.ink
        if not self.enabled:
            color = theme.muted
        g.text(0, (self.height - theme.text_height) // 2, self.text, color)


# Press and release over it to click; moving off before release cancels. With
# repeat=True it clicks on press and keeps clicking while held. A focused
# button also clicks with Space or Enter.
class Button(Widget):
    # Variables:
    #   text
    #   icon
    #   latched
    #   pressed
    #   hovered
    #
    # Events:
    #   click

    events = ("click",)
    text = Property("")
    icon = Property(None)
    latched = Property(False)  # Drawn as a toggle that is on
    pressed = Property(False)  # Held down by a pointer over it or by a key
    hovered = Property(False)
    focusable = True
    outset = (0, 0, 0, 1)
    icon_lift = 0  # Pixels the icon rises to draw attention

    def __init__(self, text="", *, icon=None, primary=False, repeat=False, **kw):
        super().__init__(**kw)
        self.text, self.icon = text, icon
        self.primary, self.repeat = primary, repeat
        self._press = None
        self._held_frames = 0
        self._flash_end = 0

    @property
    def kind(self):
        if self.icon is not None and not self.text:
            width = self.fixed_width
            if width is None or width == self.theme.icon_width:
                return "icon"
        return "control"

    @property
    def yields_to_pan(self):
        return not self.repeat

    def preferred_size(self):
        theme = self.theme
        if self.icon is not None and not self.text:
            return theme.icon_width, theme.control_height
        return theme.long_width, theme.control_height

    # Activation

    def activate(self):
        self._flash_end = self.root._state().frame + self.theme.flash_frames
        self.on_click()
        self.dispatch("click")

    # Respond to a click before listeners are told, as subclasses need
    def on_click(self):
        pass

    def _start(self, press):
        self._press = press
        self.pressed = True
        self._held_frames = 0
        if self.repeat or self.theme.activate_on_press:
            self.activate()

    def _end(self):
        self._press = None
        self.pressed = False

    # Event handlers

    def drag_hint(self, pointer):
        # A touch has no hover. While held, show what releasing will do.
        if (
            pointer.device == "touch"
            and self.pressed
            and self._press == ("pointer", pointer.id)
        ):
            return self.focus_hint()
        return ""

    def on_pointer_down(self, e):
        if self._press is None:
            self._start(("pointer", e.pointer.id))
        return True

    def on_pointer_move(self, e):
        if self._press == ("pointer", e.pointer.id):
            self.pressed = self.contains(e.x, e.y)
        return True

    def on_pointer_up(self, e):
        if self._press == ("pointer", e.pointer.id):
            self._end()
            immediate = self.repeat or self.theme.activate_on_press
            if self.contains(e.x, e.y) and not immediate:
                self.activate()
        return True

    def on_pointer_cancel(self, e):
        if self._press == ("pointer", e.pointer.id):
            self._end()
        return True

    def on_pointer_enter(self, e):
        self.hovered = True

    def on_pointer_leave(self, e):
        self.hovered = False

    def on_key_down(self, e):
        if e.key not in ACTIVATE_KEYS or e.control:
            return False
        if self._press is None:
            self._start(("key", e.key))
        return True

    def on_key_up(self, e):
        if self._press == ("key", e.key):
            self._end()
            if not self.repeat and not self.theme.activate_on_press:
                self.activate()
        return True

    def on_key_cancel(self, e):
        if self._press == ("key", e.key):
            self._end()
        return True

    def on_update(self):
        if self.repeat and self.pressed:
            theme = self.theme
            self._held_frames += 1
            held = self._held_frames - theme.hold_frames
            if held >= 0 and held % theme.repeat_frames == 0:
                self.activate()

    # Drawing

    @property
    def down(self):
        return self.pressed or self.root._state().frame < self._flash_end

    # Draw the body for the current state; return (ink, face, dy)
    def draw_body(self, g, inverted=None):
        theme = self.theme
        if not self.enabled:
            g.frame(0, 0, self.width, self.height, theme.muted, theme.face, 2)
            return theme.muted, theme.face, 0

        down = self.down
        if inverted is None:
            inverted = self.latched or (self.primary != down)
        face = theme.ink if inverted else theme.face
        g.raised(0, 0, self.width, self.height, face, latched=self.latched, down=down)
        ink, face = (theme.face, theme.ink) if inverted else (theme.ink, theme.face)
        return ink, face, 1 if down else 0

    def on_draw(self, g):
        ink, face, dy = self.draw_body(g)
        self.draw_content(g, ink, face, dy)

    def draw_content(self, g, ink, face, dy):
        theme = self.theme
        available = self.width - 2 * theme.pad
        icon_width = 0
        if self.icon is not None and self.text:
            icon_width = ink_box(tuple(self.icon))[2] + theme.gap
        text = theme.fit_text(self.text, available - icon_width)
        x = (self.width - icon_width - theme.text_width(text) + 1) // 2
        if self.icon is not None:
            left, width = (x, icon_width - theme.gap) if text else (1, self.width - 2)
            top = 1 + dy - self.icon_lift
            g.icon_in(left, top, width, self.height - 2, self.icon, ink, face)
        if text:
            g.text(
                x + icon_width, (self.height - theme.text_height) // 2 + dy, text, ink
            )


class ToggleButton(Button):
    # Variables:
    #   value
    #   text
    #   icon
    #
    # Events:
    #   click

    value = Property(False)

    def __init__(self, text="", *, value=False, **kw):
        super().__init__(text, **kw)
        self.value = value
        self.latched = value
        self.bind(value=lambda _, v: setattr(self, "latched", v))

    def on_click(self):
        self.value = not self.value


# A button whose pressed state is the value, for a momentary view.
class HoldButton(Button):
    # Variables:
    #   pressed
    #   text
    #   icon
    #
    # Events:
    #   none

    def activate(self):
        pass

    def on_draw(self, g):
        ink, face, dy = self.draw_body(g, inverted=self.pressed)
        self.draw_content(g, ink, face, dy)


class CheckBox(Button):
    # Variables:
    #   value
    #   text
    #
    # Events:
    #   click

    value = Property(False)
    outset = (0, 0, 0, 0)

    def __init__(self, text="", *, value=False, **kw):
        super().__init__(text, **kw)
        self.value = value

    def preferred_size(self):
        theme = self.theme
        extra = theme.pad + theme.text_width(self.text) if self.text else 0
        return 9 + extra, theme.control_height

    def on_click(self):
        self.value = not self.value

    def on_draw(self, g):
        theme = self.theme
        ink = theme.ink if self.enabled else theme.muted
        top = (self.height - 9) // 2
        face = theme.selection if self.enabled and self.down else theme.face
        g.frame(0, top, 9, 9, ink, face)
        if self.value:
            g.rect(2, top + 2, 5, 5, ink)
        if self.text:
            g.text(
                9 + theme.pad, (self.height - theme.text_height) // 2, self.text, ink
            )


class Link(Button):
    # Variables:
    #   text
    #   color
    #
    # Events:
    #   click

    kind = "label"
    color = Property(None)
    outset = (0, 0, 0, 0)

    def __init__(self, text="", *, color=None, **kw):
        super().__init__(text, **kw)
        self.color = color

    def preferred_size(self):
        theme = self.theme
        return theme.text_width(self.text), theme.control_height

    def on_draw(self, g):
        theme = self.theme
        if not self.enabled:
            color = theme.muted
        elif self.hovered or self.pressed:
            color = theme.accent
        else:
            color = theme.ink if self.color is None else self.color
        g.text(0, (self.height - theme.text_height) // 2, self.text, color)


# A one-line entry. A press starts editing with everything selected. Enter or
# Tab confirms, Esc cancels; Esc on an entry left as it was goes on to close
# the popup it is in. An entry that does not parse stays red and is not
# confirmed; input that would act elsewhere waits for it.
class TextField(Widget):
    # Variables:
    #   value
    #
    # Events:
    #   commit (value)

    events = ("commit",)
    value = Property("")
    focusable = True
    cursor = "ibeam"
    text_input = True
    outset = (1, 1, 1, 1)

    def __init__(self, value="", *, chars=8, allowed=None, upper=False, **kw):
        super().__init__(**kw)
        self.value = value
        self.chars, self.allowed, self.upper = chars, allowed, upper
        self.draft = None
        self.caret = 0
        self.fresh = False  # The whole draft is selected and typing replaces it
        self.blink = 0

    def preferred_size(self):
        theme = self.theme
        return self.field_width(), theme.control_height

    def field_width(self):
        return 5 + self.chars * self.theme.char_width

    # Conversion

    def format(self, value):
        return str(value)

    # Return the value of text, or raise ValueError
    def parse(self, text):
        return text

    def untouched(self):
        return self.draft is None or self.draft == self.format(self.value)

    # An untouched draft stands for the value, even one that would not parse
    def valid(self):
        if self.untouched():
            return True
        try:
            self.parse(self.draft)
        except ValueError:
            return False
        return True

    def invalid_hint(self):
        return self.theme.phrase("invalid_text")

    def alert(self):
        return "" if self.valid() else self.invalid_hint()

    # Editing

    def begin_edit(self):
        if self.draft is None:
            self.draft = self.format(self.value)
            self.caret = len(self.draft)
            self.fresh = True
            self.blink = 0

    def commit_edit(self):
        if self.untouched():
            self.draft = None
            return True
        try:
            value = self.parse(self.draft)
        except ValueError:
            return False

        self.draft = None
        if value != self.value:
            self.value = value
            self.dispatch("commit", value)
        return True

    def cancel_edit(self):
        self.draft = None

    def insert(self, text):
        self.begin_edit()
        if self.upper:
            text = text.upper()
        if self.allowed is not None:
            text = "".join(ch for ch in text if ch in self.allowed)
        if not text:
            return

        if self.fresh:
            self.draft, self.caret, self.fresh = "", 0, False
        room = self.chars - len(self.draft)
        text = text[: max(0, room)]
        self.draft = self.draft[: self.caret] + text + self.draft[self.caret :]
        self.caret += len(text)
        self.blink = 0

    # Event handlers

    def on_focus(self):
        self.begin_edit()

    def on_blur(self):
        self.draft = None

    def on_pointer_down(self, e):
        if e.device != "touch" and self.request_focus():
            self.begin_edit()
        return True

    def on_pointer_up(self, e):
        # A touch edits on a tap, so a drag over the field can still pan
        if e.device == "touch" and self.contains(e.x, e.y) and self.request_focus():
            self.begin_edit()
        return True

    def on_text(self, e):
        self.insert(e.text)
        return True

    def on_key_down(self, e):
        key = e.key
        if key == pyxel.KEY_ESCAPE:
            if self.draft is None:
                return False
            changed = not self.untouched()
            self.cancel_edit()
            self.root._state().set_focus(None)
            return changed  # An untouched entry lets Esc close its popup

        if key in ENTER_KEYS or key == pyxel.KEY_TAB:
            if not self.commit_edit():
                return True
            if key in ENTER_KEYS:
                state = self.root._state()
                state.set_focus(None)
                # A dialog can accept the same Enter. Screen shortcuts cannot.
                return state.scope is self.root
            return False  # Tab moves the focus

        if e.control:
            if key == pyxel.KEY_A:
                self.begin_edit()
                self.fresh = True
                return True
            return False

        self.begin_edit()
        if key in (pyxel.KEY_BACKSPACE, pyxel.KEY_DELETE):
            if self.fresh:
                self.draft, self.caret = "", 0
            elif key == pyxel.KEY_BACKSPACE and self.caret:
                self.draft = self.draft[: self.caret - 1] + self.draft[self.caret :]
                self.caret -= 1
            elif key == pyxel.KEY_DELETE:
                self.draft = self.draft[: self.caret] + self.draft[self.caret + 1 :]
        elif key in (pyxel.KEY_LEFT, pyxel.KEY_HOME):
            self.caret = 0 if key == pyxel.KEY_HOME or self.fresh else self.caret - 1
            self.caret = max(0, self.caret)
        elif key in (pyxel.KEY_RIGHT, pyxel.KEY_END):
            end = len(self.draft)
            self.caret = end if key == pyxel.KEY_END or self.fresh else self.caret + 1
            self.caret = min(end, self.caret)
        else:
            return False
        self.fresh = False
        self.blink = 0
        return True

    def on_update(self):
        self.blink += 1

    # Drawing

    def right_aligned(self):
        return False

    def on_draw(self, g):
        theme = self.theme
        width = self.field_width()
        editing = self.draft is not None and self.focused
        valid = self.valid()
        shown = self.draft if editing else self.format(self.value)
        if not self.enabled:
            border, ink, face = theme.muted, theme.secondary, theme.face
        else:
            border = theme.ink if valid or not editing else theme.alert
            ink, face = theme.ink, theme.field

        square = "right" if width < self.width else None
        g.frame(0, 0, width, self.height, border, face, 2, square)

        shown = shown[-self.chars :] if len(shown) > self.chars else shown
        tx = 3
        if self.right_aligned():
            tx += max(0, self.chars - len(shown)) * theme.char_width
        ty = (self.height - theme.text_height) // 2
        if editing and self.fresh and shown:
            g.rect(tx - 1, ty - 2, len(shown) * theme.char_width + 1, 9, theme.ink)
            g.text(tx, ty, shown, theme.field)
        else:
            g.text(tx, ty, shown, ink)

        if editing and not self.fresh and self.blink // theme.caret_frames % 2 == 0:
            g.vline(tx + self.caret * theme.char_width - 1, ty - 1, 7, theme.ink)
        if editing and not valid:
            g.rectb(-1, -1, width + 2, self.height + 2, theme.alert)


# A number entry: kind is "int", "hex" (exactly chars digits), or "float". With
# stepper=True, Classic Macintosh little arrows step by 1 (10 with Shift),
# repeating while held, and the wheel steps while not editing.
class NumberField(TextField):
    # Variables:
    #   value
    #
    # Events:
    #   commit (value)

    def __init__(
        self,
        value=0,
        *,
        chars=3,
        min=None,
        max=None,
        kind="int",
        decimals=2,
        stepper=False,
        **kw,
    ):
        if stepper and (kind != "int" or min is None or max is None):
            raise ValueError("stepper requires kind 'int' with min and max")
        allowed = {"hex": "0123456789ABCDEFabcdef", "float": "0123456789."}.get(
            kind, "0123456789"
        )
        if kind != "hex" and (min is None or min < 0):
            allowed += "-"

        super().__init__(value, chars=chars, allowed=allowed, upper=kind == "hex", **kw)
        self.number_kind, self.decimals = kind, decimals
        self.min, self.max = min, max
        self.stepper = stepper
        self.step_size = 1
        self._step = None  # Pointer id and delta while an arrow is held
        self._held_frames = 0

    def preferred_size(self):
        width, height = super().preferred_size()
        return width + (self.theme.step_width if self.stepper else 0), height

    # Conversion

    # A value outside the range or wider than the field, as data may hold,
    # shows as ? until replaced
    def format(self, value):
        if not self._in_range(value):
            return "?"
        if self.number_kind == "hex":
            text = f"{value:0{self.chars}X}"
        elif self.number_kind == "float":
            text = f"{value:.{self.decimals}f}"
        else:
            text = str(value)
        return text if len(text) <= self.chars else "?"

    def parse(self, text):
        try:
            if self.number_kind == "hex":
                if len(text) != self.chars:
                    raise ValueError(text)
                value = int(text, 16)
            elif self.number_kind == "float":
                value = float(text)
                if not math.isfinite(value):
                    raise ValueError(text)
            else:
                value = int(text)
        except ValueError:
            raise ValueError(text) from None

        if not self._in_range(value):
            raise ValueError(text)
        return value

    def _in_range(self, value):
        return (self.min is None or value >= self.min) and (
            self.max is None or value <= self.max
        )

    def invalid_hint(self):
        theme = self.theme
        values = {"chars": self.chars, "min": self.min, "max": self.max}
        if self.number_kind == "hex":
            key = "hex"
        elif self.min is not None and self.max is not None:
            key = "between"
        elif self.min is not None:
            key = "at_least"
        elif self.max is not None:
            key = "at_most"
        else:
            key = "number"
        return theme.phrase("invalid", needed=theme.phrase(key, **values))

    # Stepping

    @property
    def yields_to_pan(self):
        return self._step is None

    def _step_base(self):
        if self.untouched():
            return self.value
        try:
            return self.parse(self.draft)
        except ValueError:
            return None

    def can_step(self, delta):
        value = self._step_base()
        if value is None:
            return False
        if delta > 0:
            return self.max is None or value < self.max
        return self.min is None or value > self.min

    def step(self, delta):
        value = self._step_base()
        if value is None:
            return
        # Stepping a draft is a single edit, even when the old value was
        # at the limit. The intermediate number must not change banks.
        if self.focused:
            self.cancel_edit()
            self.root._state().set_focus(None)
        value += delta * self.step_size
        if self.min is not None:
            value = max(self.min, value)
        if self.max is not None:
            value = min(self.max, value)
        if value != self.value:
            self.value = value
            self.dispatch("commit", value)

    def _arrow_at(self, x, y):
        if not self.stepper or x < self.field_width() - 1:
            return None
        return 1 if y < self.height // 2 else -1

    def hint_at(self, x, y):
        arrow = self._arrow_at(x, y)
        if arrow is not None and self.can_step(arrow):
            theme = self.theme
            direction = theme.phrase("up" if arrow > 0 else "down")
            return theme.phrase(
                "step",
                direction=direction,
                amount=self.step_size,
                large=10 * self.step_size,
            )
        return super().hint_at(x, y)

    def cursor_at(self, x, y):
        return None if self._arrow_at(x, y) is not None else self.cursor

    # Event handlers

    def on_pointer_down(self, e):
        arrow = self._arrow_at(e.x, e.y)
        if arrow is None:
            return super().on_pointer_down(e)
        e.pointer.data["stepper"] = True
        if self._step is None and self.can_step(arrow):
            self._step = (e.pointer.id, arrow * (10 if e.shift else 1))
            self._held_frames = 0
            self.step(self._step[1])
        return True

    def on_pointer_up(self, e):
        if e.pointer.data.get("stepper"):
            if self._step and self._step[0] == e.pointer.id:
                self._step = None
            return True
        return super().on_pointer_up(e)

    def on_pointer_cancel(self, e):
        if self._step and self._step[0] == e.pointer.id:
            self._step = None
        return True

    def on_wheel(self, e):
        if not self.stepper or self.draft is not None or not e.dy:
            return False
        self.step(e.dy * (10 if e.shift else 1))
        return True

    def on_update(self):
        super().on_update()
        if self._step is not None:
            theme = self.theme
            self._held_frames += 1
            held = self._held_frames - theme.hold_frames
            if held >= 0 and held % theme.repeat_frames == 0:
                self.step(self._step[1])

    # Drawing

    def right_aligned(self):
        return self.number_kind != "hex"

    def on_draw(self, g):
        super().on_draw(g)
        if not self.stepper:
            return

        theme = self.theme
        x = self.field_width() - 1
        w = theme.step_width + 1
        border = theme.ink if self.enabled else theme.muted
        g.frame(x, 0, w, self.height, border, theme.face, 2, "left")
        g.hline(x + 1, 7, w - 2, theme.muted)

        held = self._step[1] if self._step else 0
        for top, sign in ((0, 1), (8, -1)):
            if held * sign > 0:
                g.rect(x + 1, top + (1 if sign > 0 else 0), w - 2, 6, theme.ink)
                ink = theme.face
            elif self.enabled and self.can_step(sign):
                ink = theme.ink
            else:
                ink = theme.muted
            cx = x + w // 2
            if sign > 0:
                g.pset(cx, top + 3, ink)
                g.hline(cx - 1, top + 4, 3, ink)
            else:
                g.hline(cx - 1, top + 2, 3, ink)
                g.pset(cx, top + 3, ink)


# Drag the thumb or press the track to set an integer value.
class Slider(Widget):
    # Variables:
    #   value
    #
    # Events:
    #   commit (value)

    events = ("commit",)
    value = Property(0)
    focusable = True
    cursor = "hand"
    yields_to_pan = False

    def __init__(self, value=0, *, min=0, max=1, **kw):
        super().__init__(**kw)
        self.min, self.max = min, max
        self.value = value
        self._drag = None

    @property
    def dragging(self):
        return self._drag is not None

    def preferred_size(self):
        return 63, self.theme.control_height

    def cursor_at(self, x, y):
        return "grab" if self._drag else self.cursor

    def finish_drag(self):
        if self._drag is None:
            return False
        start = self._drag[2]
        self._drag = None
        if self.value != start:
            self.dispatch("commit", self.value)
        return True

    def cancel_drag(self):
        if self._drag is not None:
            self.value = self._drag[2]
            self._drag = None

    # Helpers

    def _thumb_x(self, value):
        span = max(1, self.max - self.min)
        return int((self.width - 5) * (value - self.min) / span)

    def _value_at(self, x):
        span = max(1, self.max - self.min)
        value = self.min + round(x * span / max(1, self.width - 5))
        return max(self.min, min(self.max, value))

    # Event handlers

    def on_pointer_down(self, e):
        if self._drag is not None:
            return True
        thumb = self._thumb_x(self.value)
        on_thumb = thumb <= e.x < thumb + 5

        # Holding the thumb keeps the value until it moves; a press on the
        # track centers the thumb under the pointer
        grip = e.x - thumb if on_thumb else 2
        self._drag = (e.pointer.id, grip, self.value, e.x if on_thumb else None)
        self.request_focus()
        self.on_pointer_move(e)
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            _, grip, start, start_x = self._drag
            self.value = start if e.x == start_x else self._value_at(e.x - grip)
        return True

    def on_pointer_up(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            self.on_pointer_move(e)
            self.finish_drag()
        return True

    def on_pointer_cancel(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            self.cancel_drag()
        return True

    def on_key_down(self, e):
        delta = {
            pyxel.KEY_LEFT: -1,
            pyxel.KEY_DOWN: -1,
            pyxel.KEY_RIGHT: 1,
            pyxel.KEY_UP: 1,
        }.get(e.key)
        if delta is None:
            return False
        value = max(self.min, min(self.max, self.value + delta))
        if value != self.value:
            self.value = value
            self.dispatch("commit", value)
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        ink = theme.ink if self.enabled else theme.muted
        g.hline(0, 7, self.width, ink)
        x = self._thumb_x(self.value)
        g.frame(x, 2, 5, 11, ink, ink)


# A named place, such as a file or the way back: an icon, then the name.
class Chip(Button):
    # Variables:
    #   text
    #   icon
    #   latched
    #
    # Events:
    #   click

    def preferred_size(self):
        theme = self.theme
        return theme.chip_width, theme.control_height

    def draw_content(self, g, ink, face, dy):
        theme = self.theme
        x = 1 + theme.pad
        if self.icon is not None:
            _, _, w, _ = ink_box(tuple(self.icon))
            g.icon_in(x, 1 + dy, w, self.height - 2, self.icon, ink, face)
            x += w + theme.pad
        g.text(
            x,
            (self.height - theme.text_height) // 2 + dy,
            theme.fit_text(self.text, self.width - 4 - x, middle=True),
            ink,
        )
