# Parts for editing sound over time, shared by the Sound, Music, and Tone
# screens. Time runs left to right at pitch px per step. Parts that show the
# same time keep their scroll_x in step with sync(), so a ruler, a roll, and
# attribute rows move together. The parts read their data through functions,
# never from Pyxel's resources directly.

from math import isfinite

import pyxel

from ..sample import NOTE_COLOR, has_sound, note_name
from ..ui import CellGrid, Property, Widget
from .views import TOOL_CURSORS, grid_lines

KEY_WIDTH = 12
KEYBOARD_WIDTH = KEY_WIDTH + 2 + 7  # Keys, gap, octave label
BLACK_KEYS = (1, 3, 6, 8, 10)


# A partial label can read as a different time, clip or value.
def draw_time_label(g, x, y, text, color):
    left, top, width, height = g.clip_rect
    ox, oy = g.origin
    if (
        left <= ox + x <= left + width - g.theme.text_width(text)
        and top <= oy + y <= top + height - g.theme.text_height
    ):
        g.text(x, y, text, color)


# Labels every `every` steps along the time; end() puts a flag there.
class Ruler(Widget):
    # Variables:
    #   scroll_x
    #   pitch
    #
    # Events:
    #   none

    scroll_x = Property(0)
    pitch = Property(8)

    def __init__(self, label, *, every=8, end=None, **kw):
        super().__init__(**kw)
        self.label, self.every, self.end = label, every, end

    def preferred_size(self):
        return self.width, self.theme.text_height + 2

    def on_draw(self, g):
        theme = self.theme
        interval = self.pitch * self.every
        flag = self.end() * self.pitch - self.scroll_x if self.end else None
        for x in range(-self.scroll_x % interval, self.width, interval):
            g.vline(x, 0, self.height, theme.muted)
            text = self.label((x + self.scroll_x) // self.pitch)
            start = x + (7 if x == flag else 2)
            if flag is not None and x < flag <= start + theme.text_width(text):
                continue
            draw_time_label(g, start, 0, text, theme.secondary)

        if flag is not None:
            g.rect(flag, 0, 5, self.height, theme.ink)


# Keys for notes low-high. Vertical puts high notes at the top, one row of
# key_length px per note, and follows scroll_y; horizontal uses white keys
# key_length px wide. Pressing tells note(n); with hold=True the note follows
# the pointer while pressed and held is the note or None.
class PianoKeys(Widget):
    # Variables:
    #   lit
    #   held
    #   scroll_y
    #
    # Events:
    #   note (note)

    events = ("note",)
    lit = Property(None)
    held = Property(None)
    scroll_y = Property(0)

    def __init__(self, low, high, *, key_length, vertical=True, hold=False, **kw):
        super().__init__(**kw)
        self.low, self.high, self.key_length = low, high, key_length
        self.vertical, self.hold = vertical, hold
        self._pointer = None
        self.whites = [n for n in range(low, high + 1) if not is_black(n)]

    def preferred_size(self):
        if self.vertical:
            return KEYBOARD_WIDTH, (self.high - self.low + 1) * self.key_length
        return len(self.whites) * self.key_length + 1, 26

    def note_at(self, x, y):
        k = self.key_length
        if self.vertical:
            return max(self.low, min(self.high, self.high - (y + self.scroll_y) // k))
        for i, note in enumerate(self.whites):
            black = note + 1
            bx = i * k + k - 3
            if black <= self.high and is_black(black) and bx <= x < bx + 7 and y < 16:
                return black
        return self.whites[max(0, min(len(self.whites) - 1, x // k))]

    def hint_at(self, x, y):
        return self.hint.format(note=note_name(self.note_at(x, y))) if self.hint else ""

    def release(self):
        self._pointer = None
        self.held = None

    # Event handlers

    def on_pointer_down(self, e):
        if self.hold and self._pointer is not None:
            return True
        note = self.note_at(e.x, e.y)
        if self.hold:
            self._pointer = e.pointer.id
            self.held = note
        self.dispatch("note", note)
        return True

    def on_pointer_move(self, e):
        if self.hold and self._pointer == e.pointer.id:
            note = self.note_at(e.x, e.y)
            if note != self.held:
                self.held = note
                self.dispatch("note", note)
        return True

    def on_pointer_up(self, e):
        if self._pointer == e.pointer.id:
            self.release()
        return True

    on_pointer_cancel = on_pointer_up

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        ink = theme.ink if self.enabled else theme.muted
        lit = self.held if self.held is not None else self.lit
        k = self.key_length

        if self.vertical:
            g.rect(0, 0, self.width, self.height, theme.face)
            first = self.scroll_y // k
            for row in range(first, first + self.height // k + 2):
                note = self.high - row
                if note < self.low:
                    break
                y = row * k - self.scroll_y
                if is_black(note):
                    g.rect(0, y, 7, k, ink)
                if note % 12 == 0:
                    g.hline(0, y + k - 1, KEY_WIDTH, ink)
                    label_y = y + (k - theme.text_height) // 2
                    if 0 <= y < self.height:
                        label_y = max(0, min(label_y, self.height - theme.text_height))
                        g.text(
                            KEY_WIDTH + 2, label_y, f"C{note // 12}", theme.secondary
                        )
                if note == lit:
                    g.rect(8, y, 3, k, theme.accent)
            g.rectb(0, 0, KEY_WIDTH, self.height, ink)
            return

        for i, note in enumerate(self.whites):
            g.frame(
                i * k,
                0,
                k + 1,
                self.height,
                ink,
                theme.accent if note == lit else theme.face,
            )

        for i, note in enumerate(self.whites):
            black = note + 1
            if black <= self.high and is_black(black):
                g.rect(i * k + k - 3, 0, 7, 16, theme.accent if black == lit else ink)


# Notes by step, high notes at the top, as the content of a ScrollView.
# The rest row stays at the bottom. The roll shades steps beyond the notes
# but must scroll far enough to edit even a longer tone, volume or effect row.
class NoteRoll(Widget):
    # Variables:
    #   pitch
    #   tool
    #   selection
    #   caret
    #   preview
    #
    # Events:
    #   write (step, note)
    #   inspect (step)

    events = ("write", "inspect")
    focusable = True
    yields_to_pan = False
    mouse_buttons = (pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT)
    pitch = Property(8)
    tool = Property("pencil")
    preview = Property(None)
    selection = Property(None)
    caret = Property(None)

    def __init__(self, values, length, *, row=4, top=59, extra=16, **kw):
        super().__init__(**kw)
        self.values, self.length = values, length
        self.row, self.top, self.extra = row, top, extra
        self.playhead = None
        self.hover = None
        self._drag = None
        self.bind(tool=lambda *_: self.finish_drag())

    def preferred_size(self):
        return (self.length() + self.extra) * self.pitch + 1, (
            self.top + 2
        ) * self.row + 2

    def at(self, x, y):
        step = max(0, min(x, self.width - 1) // self.pitch)
        if y >= self._rest_y():
            return step, -1
        return step, max(0, min(self.top, self.top - (y - 1) // self.row))

    def hint_at(self, x, y):
        step, note = self.at(x, y)
        if self.tool == "select":
            action = "DRAG TO SELECT"
        else:
            action = "CLICK TO WRITE, SHIFT-DRAG TO SELECT"
        return f"STEP {step}  {note_name(note)}  {action}"

    def cursor_at(self, x, y):
        return TOOL_CURSORS[self.tool]

    # Helpers

    def _rest_y(self):
        viewport = self.parent
        bottom = (
            self.height
            if viewport is None
            else viewport.parent.scroll_y + viewport.height
        )
        return bottom - 1 - self.row

    # Event handlers

    def on_pointer_hover(self, e):
        self.hover = self.at(e.x, e.y)

    def on_pointer_leave(self, e):
        self.hover = None

    def on_pointer_down(self, e):
        if self._drag is not None:
            return True
        self.request_focus()
        step, _ = self.at(e.x, e.y)
        last = len(self.values()) - 1
        if e.button == pyxel.MOUSE_BUTTON_RIGHT:
            if step <= last:
                self.dispatch("inspect", step)
        elif e.shift or self.tool == "select":
            if last >= 0:
                self._drag = (
                    "select",
                    e.pointer.id,
                    min(step, last),
                    self.selection,
                    self.caret,
                )
                self.selection = (self._drag[2], self._drag[2])
            else:
                self.caret = 0
        else:
            self._drag = (
                "write",
                e.pointer.id,
                self.at(e.x, e.y),
                self.selection,
                self.caret,
            )
            self.selection = None
            self.caret = step
            self.preview = self._drag[2]
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[1] == e.pointer.id:
            kind, pid, place, *marks = self._drag
            if kind == "write":
                self.preview = self.at(e.x, e.y)
                self._drag = (kind, pid, self.preview, *marks)
            else:
                step = min(self.at(e.x, e.y)[0], max(0, len(self.values()) - 1))
                self.selection = (min(place, step), max(place, step))
        return True

    def on_pointer_up(self, e):
        if self._drag and self._drag[1] == e.pointer.id:
            self.on_pointer_move(e)
            self.finish_drag()
        return True

    def finish_drag(self):
        if self._drag is None:
            return False
        kind, _, target, *_ = self._drag
        self._drag = None
        self.preview = None
        if kind == "write":
            self.dispatch("write", *target)
        return True

    def cancel_drag(self):
        if self._drag is not None:
            self.selection, self.caret = self._drag[3:]
            self._drag = None
            self.preview = None

    def on_pointer_cancel(self, e):
        if self._drag and self._drag[1] == e.pointer.id:
            self.cancel_drag()
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        sp, rh = self.pitch, self.row
        notes = self.values()
        n = len(notes)
        cx, cy, cw, ch = g.clip_rect
        ox, oy = g.origin
        left, right = cx - ox, cx + cw - ox - 1
        top_y, rest_y = cy - oy + 1, self._rest_y()
        height = ch - 2
        g.frame(left, top_y - 1, cw, ch, theme.ink, theme.face)
        g.clip(left + 1, top_y, cw - 2, height)
        end_x = n * sp

        # Continue the staff past the end. A dotted background marks unused steps.
        if end_x < right and n:
            for x in range(max(left, end_x), right, 4):
                for y in range(top_y - top_y % 4, top_y + ch, 4):
                    g.pset(x + 2, y + 2, theme.muted)

        for note in range(self.top - self.top % 12, -1, -12):
            y = (self.top - note + 1) * rh
            if top_y <= y < rest_y - 1:
                g.hline(left, y, cw, theme.muted)
        for x in grid_lines(left, right, 4 * sp):
            g.vline(
                x, top_y, height, theme.secondary if x % (16 * sp) == 0 else theme.muted
            )

        if self.selection:
            a, b = self.selection
            g.rect(a * sp + 1, top_y, (b - a + 1) * sp - 1, height, theme.selection)

        g.rect(left, rest_y, cw, rh, theme.face)
        g.hline(left, rest_y - 1, max(0, min(end_x, right) - left), theme.secondary)

        first = left // sp
        end = min(n, -(-right // sp))
        for step, note in enumerate(notes[first:end], first):
            if note < 0:
                g.rect(step * sp + 1, rest_y, sp - 1, rh, theme.secondary)
            elif note > self.top:  # Above the roll: shown on its top row
                draw_time_label(
                    g, step * sp + (sp - theme.char_width) // 2 + 1, 1, "?", theme.ink
                )
            else:
                y = 1 + (self.top - note) * rh
                if y < rest_y:
                    g.rect(step * sp + 1, y, sp - 1, rh, NOTE_COLOR)

        g.vline(end_x, top_y, height, theme.ink)
        if self.preview:
            step, note = self.preview
            y = rest_y if note < 0 else 1 + (self.top - note) * rh
            g.rect(step * sp + 1, y, sp - 1, rh, theme.accent)
        elif self.hover and self._drag is None:
            step, note = self.hover
            y = rest_y if note < 0 else 1 + (self.top - note) * rh
            g.rectb(step * sp, y - 1, sp + 1, rh + 2, theme.ink)

    # A mark belongs to a step boundary, including the frame at step zero.
    def on_draw_over(self, g):
        _, cy, _, ch = g.clip_rect
        top = cy - g.origin[1] + 1
        if self.caret is not None and not self.selection:
            g.vline(self.caret * self.pitch, top, ch - 2, self.theme.accent)
        if self.playhead is not None:
            g.vline(self.playhead * self.pitch, top, ch - 2, self.theme.alert)


# Which octaves the computer keyboard plays, beside vertical PianoKeys: the bar
# is dark over octaves first to first + 1, and follows scroll_y.
class OctaveBar(Widget):
    # Variables:
    #   first
    #   scroll_y
    #
    # Events:
    #   none

    first = Property(2)
    scroll_y = Property(0)

    def __init__(self, high, *, key_length, **kw):
        super().__init__(**kw)
        self.high, self.key_length = high, key_length

    def preferred_size(self):
        return 3, self.height

    def on_pointer_down(self, e):
        note = self.high - (e.y + self.scroll_y) // self.key_length
        self.first = max(0, min(3, note // 12 - (1 if note % 12 >= 6 else 0)))
        return True

    def on_draw(self, g):
        theme = self.theme
        g.frame(0, 0, 3, self.height, theme.muted, theme.face)
        top = (
            self.high - ((self.first + 2) * 12 - 1)
        ) * self.key_length - self.scroll_y
        g.rect(0, top, 3, 24 * self.key_length, theme.ink)


# Each attribute is a separate sequence. Its end is an insertion point,
# even when the sequence is empty. Only playback cycles the values.
class StepRow(Widget):
    # Variables:
    #   scroll_x
    #   pitch
    #   selection
    #   caret
    #
    # Events:
    #   reveal (step)

    events = ("reveal",)
    focusable = True
    scroll_x = Property(0)
    pitch = Property(8)
    selection = Property(None)
    caret = Property(None)
    row_height = 9

    def __init__(self, values, symbols, names, **kw):
        super().__init__(**kw)
        self.values, self.symbols, self.names = values, symbols, names
        self.keys = tuple(getattr(pyxel, f"KEY_{symbol}") for symbol in symbols)
        self._drag = None

    def preferred_size(self):
        return self.width, self.row_height + 2

    def step_at(self, x):
        return max(0, min((x + self.scroll_x) // self.pitch, len(self.values())))

    def item_at(self, x, y):
        return self.step_at(x)

    def hint_at(self, x, y):
        step = self.step_at(x)
        values = self.values()
        if step == len(values):
            return "CLICK TO APPEND" if step else "CLICK TO START A REPEATING PATTERN"
        value = values[step]
        return f"STEP {step}  {self.names.get(value, value)}  DOUBLE-CLICK TO REPLACE"

    def cursor_at(self, x, y):
        return "corner"

    # Event handlers

    def on_pointer_down(self, e):
        if self._drag is not None:
            return True
        self.request_focus()
        step = self.step_at(e.x)
        extend = e.shift and self.caret is not None
        anchor = self.caret if extend else step
        select = extend or (e.clicks >= 2 and step < len(self.values()))
        self._drag = (e.pointer.id, anchor, select, self.selection, self.caret)
        self.caret = anchor
        self.on_pointer_move(e)
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            _, anchor, select, *_ = self._drag
            step = self.step_at(e.x)
            last = len(self.values()) - 1
            if (select or step != anchor) and last >= 0:
                a, b = sorted((anchor, step))
                self.selection = min(a, last), min(b, last)
            else:
                self.selection = None
        return True

    def on_pointer_up(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            self.on_pointer_move(e)
            self.finish_drag()
        return True

    def finish_drag(self):
        if self._drag is None:
            return False
        self._drag = None
        if not self.selection and self.caret is not None:
            self.dispatch("reveal", self.caret)
        return True

    def cancel_drag(self):
        if self._drag is not None:
            self.selection, self.caret = self._drag[3:]
            self._drag = None

    def on_pointer_cancel(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            self.cancel_drag()
        return True

    # Drawing

    def _mark_rect(self):
        a, b = self.selection or (self.caret, self.caret)
        return (
            a * self.pitch - self.scroll_x,
            1,
            (b - a + 1) * self.pitch + 1,
            self.row_height,
        )

    def on_draw(self, g):
        theme = self.theme
        sp, h = self.pitch, self.row_height
        values = self.values()
        g.frame(0, 0, self.width, h + 2, theme.ink, theme.field)
        g.clip(1, 1, self.width - 2, h)
        first = self.scroll_x // sp
        end = first + self.width // sp + 2
        for x in grid_lines(self.scroll_x, self.scroll_x + self.width - 1, 4 * sp):
            g.vline(x - self.scroll_x, 1, 2, theme.muted)

        if self.selection or self.caret is not None:
            g.rect(*self._mark_rect(), theme.selection)

        y = 1 + (h - theme.text_height) // 2
        for step, value in enumerate(values[first:end], first):
            symbol = self.symbols[value] if value < len(self.symbols) else "?"
            x = 1 + step * sp - self.scroll_x + (sp - theme.char_width) // 2
            draw_time_label(g, x, y, symbol, theme.ink)

    def on_draw_over(self, g):
        if self.selection or self.caret is not None:
            g.rectb(*self._mark_rect(), self.theme.accent)


# One channel's clips along the time: clips() gives (sound, ticks) in order and
# paint(g, clip, x, y, w, h, selected) draws one of them. Pressing selects clips
# into selection (first, last); a double click tells open(k). Time runs at
# pitch px per second, which is 120 ticks.
class ClipLane(Widget):
    # Variables:
    #   pitch
    #   selection
    #   caret
    #
    # Events:
    #   open (k)

    events = ("open",)
    selection = Property(None)
    caret = Property(None)
    pitch = Property(8)

    def __init__(self, clips, paint, **kw):
        super().__init__(**kw)
        self.clips, self.paint = clips, paint
        self.playhead = None

    def spans(self):
        x = 0
        ticks_total = 0
        for k, (_, ticks) in enumerate(self.clips()):
            # A clip with no fixed end still needs a selectable place in the lane.
            ticks = ticks if isfinite(ticks) else 120
            end = max(x + 3, int((ticks_total + ticks) * self.pitch / 120))
            yield k, x, end - x
            ticks_total += ticks
            x = end

    def clip_at(self, x):
        # The lane's left border precedes the first span.
        x = max(0, x - 1)
        return next((k for k, cx, cw in self.spans() if cx <= x < cx + cw), None)

    def preferred_size(self):
        return sum(w for _, _, w in self.spans()) + 16, self.height

    def focus_rect(self):
        if self.selection:
            start, end = self.selection
            x = 1 + sum(w for k, _, w in self.spans() if k < start)
            width = sum(w for k, _, w in self.spans() if start <= k <= end)
            return x, 2, width, self.height - 4
        if self.caret is None:
            return super().focus_rect()
        x = 1 + sum(w for k, _, w in self.spans() if k < self.caret)
        return x, 2, 2, self.height - 4

    def hint_at(self, x, y):
        k = self.clip_at(x)
        if k is None:
            return "CLICK AFTER THE LAST CLIP TO PUT THE CURSOR AT THE END"
        sound, ticks = self.clips()[k]
        duration = f"{ticks / 120:.1f} S" if isfinite(ticks) else "NO FIXED END"
        return (
            f"SOUND {sound:02d}  {duration}: CLICK TO SELECT, "
            "SHIFT-CLICK TO EXTEND, DOUBLE-CLICK TO OPEN"
        )

    # Event handlers

    def on_pointer_down(self, e):
        k = self.clip_at(e.x)
        if k is None:
            self.selection, self.caret = None, len(self.clips())
        elif e.clicks >= 2 and self.selection == (k, k):
            self.dispatch("open", k)
        elif e.shift and self.selection:
            anchor = self.caret if self.caret is not None else k
            self.selection = (min(anchor, k), max(anchor, k))
        else:
            self.selection, self.caret = (k, k), k
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        g.frame(0, 0, self.width, self.height, theme.ink, theme.field)
        h = self.height - 2
        cx, _, cw, _ = g.clip_rect
        left = cx - g.origin[0]
        right = left + cw
        # The first span and the ruler start just inside the frame.
        start = max(0, left - 2)
        stop = min(right, self.width - 1) - 1
        for x in grid_lines(start, stop, 4 * self.pitch):
            g.vline(x + 1, 1, h, theme.field_line)

        selection = self.selection
        clips = self.clips()
        for k, x, w in self.spans():
            if x + 2 >= right:
                break
            if x + w < left:
                continue
            selected = selection is not None and selection[0] <= k <= selection[1]
            self.paint(g, clips[k], x + 2, 3, w - 1, h - 4, selected)
            if self.playhead and k == self.playhead[0]:
                ticks = clips[k][1]
                fraction = self.playhead[1] * 120 / ticks if ticks > 0 else 0
                g.vline(
                    x + 2 + min(w - 2, int(fraction * (w - 1))), 2, h - 2, theme.alert
                )

        if self.caret is not None and selection is None:
            g.rect(*self.focus_rect(), theme.accent)


# A wavetable as bars on a grid of levels: values() gives the samples and
# levels() how many values a sample can take. Dragging draws or selects, as the
# tool says. A finished pencil stroke supplies the new wavetable.
class WaveBars(Widget):
    # Variables:
    #   tool
    #   selection
    #
    # Events:
    #   draw (values)

    events = ("draw",)
    yields_to_pan = False
    tool = Property("pencil")
    selection = Property(None)
    outset = (1, 1, 1, 1)

    def __init__(self, values, levels, **kw):
        super().__init__(**kw)
        self.values, self.levels = values, levels
        self._drag = self._preview = None
        self.bind(tool=lambda *_: self.finish_drag())

    def metrics(self):
        n, levels = len(self.values()), self.levels()
        sw = max(1, self.width // max(1, n))
        height = max(1, self.height)
        return n, levels, sw, height - height % levels if levels <= height else height

    def at(self, x, y):
        n, levels, sw, height = self.metrics()
        y = max(0, min(height - 1, y))
        if levels <= height:
            value = (height - 1 - y) * levels // height
        else:
            value = round((height - 1 - y) * (levels - 1) / max(1, height - 1))
        return max(0, min(x // sw, n - 1)), value

    def hint_at(self, x, y):
        i, v = self.at(x, y)
        action = "DRAG TO DRAW" if self.tool == "pencil" else "DRAG TO SELECT"
        return f"SAMPLE {i}  VALUE {v}   {action}"

    def cursor_at(self, x, y):
        return "pencil" if self.tool == "pencil" else "corner"

    # Event handlers

    def on_pointer_down(self, e):
        if self._drag is not None or not self.values():
            return True
        i, v = self.at(e.x, e.y)
        self._drag = (e.pointer.id, i, v, self.selection)
        if self.tool == "pencil":
            self._preview = list(self.values())
            self._preview[i] = v
        else:
            self.selection = (i, i)
        return True

    def on_pointer_move(self, e):
        if self._drag is None or self._drag[0] != e.pointer.id:
            return True
        pid, start, value, selection = self._drag
        end, level = self.at(e.x, e.y)
        if self._preview is None:
            self.selection = min(start, end), max(start, end)
        else:
            for i in range(min(start, end), max(start, end) + 1):
                self._preview[i] = (
                    round(value + (level - value) * (i - start) / (end - start))
                    if end != start
                    else level
                )
            self._drag = pid, end, level, selection
        return True

    def on_pointer_up(self, e):
        if self._drag is not None and self._drag[0] == e.pointer.id:
            self.on_pointer_move(e)
            self.finish_drag()
        return True

    def finish_drag(self):
        if self._drag is None:
            return False
        values = self._preview
        self._drag = self._preview = None
        if values is not None:
            self.dispatch("draw", values)
        return True

    def cancel_drag(self):
        if self._drag is not None:
            self.selection = self._drag[3]
            self._drag = self._preview = None

    def on_pointer_cancel(self, e):
        if self._drag is not None and self._drag[0] == e.pointer.id:
            self.cancel_drag()
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        n, levels, sw, gh = self.metrics()
        gw = sw * n
        g.rect(0, 0, gw, gh, theme.face)
        for level in range(0, levels + 1, max(1, levels // 4)):
            g.hline(0, min(gh - level * gh // levels, gh - 1), gw, theme.muted)
        for i in range(0, n + 1, 8):
            g.vline(i * sw, 0, gh, theme.muted)

        if self.selection:
            a, b = self.selection
            g.rect(a * sw, 0, (b - a + 1) * sw, gh, theme.selection)

        for i, value in enumerate(
            self._preview if self._preview is not None else self.values()
        ):
            bh = max(1, (min(value, levels - 1) + 1) * gh // levels)
            g.rect(i * sw + (sw > 1), gh - bh, max(1, sw - 1), bh, 3)
            g.hline(i * sw + (sw > 1), gh - bh, max(1, sw - 1), theme.ink)

    def on_draw_over(self, g):
        n, _, sw, gh = self.metrics()
        g.rectb(-1, -1, sw * n + 2, gh + 2, self.theme.ink)


# Every sound as a card, 16 to a row: the number, the shape of the melody, and
# a mark when music uses it; empty sounds are dimmed. Pressing a card activates
# it; current is drawn inverted. sound(k) gives a sound, used() the set used,
# and shape(g, k, x, y, w, h, color) draws its melody.
class SoundShelf(CellGrid):
    # Variables:
    #   current
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    current = Property(None)
    COLUMNS, CELL_WIDTH, CELL_HEIGHT = 16, 28, 20

    def __init__(self, count, sound, used, shape, **kw):
        super().__init__(
            count(),
            self.COLUMNS,
            self.CELL_WIDTH,
            self.CELL_HEIGHT,
            self._paint_card,
            mode="action",
            **kw,
        )
        self.sound, self.used, self.shape = sound, used, shape

    def on_draw(self, g):
        self._used = self.used()
        super().on_draw(g)

    def _paint_card(self, g, k, x, y, w, h, state):
        theme = self.theme
        x, y, w, h = x + 1, y + 1, w - 2, h - 2
        sound = self.sound(k)
        current = state.enabled and k == self.current
        line = theme.ink if state.enabled else theme.muted
        face = theme.ink if current else (theme.selection if state.hot else theme.face)
        g.frame(x, y, w, h, line, face, 1)
        g.text(x + 3, y + 3, f"{k:02d}", theme.face if current else line)
        if k in self._used:
            g.rect(x + w - 6, y + 3, 3, 3, theme.face if current else theme.accent)
        if sound.notes:
            self.shape(g, k, x + 3, y + 9, w - 6, 6, theme.face if current else None)
        elif has_sound(sound):
            # A repeating attribute, a speed change, MML or PCM can exist without notes.
            g.text(x + 3, y + 10, "DATA", theme.face if current else theme.secondary)


def is_black(note):
    return note % 12 in BLACK_KEYS
