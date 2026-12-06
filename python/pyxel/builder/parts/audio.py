# Parts for editing sound over time, shared by the Sound, Music, and Tone
# screens. Time runs left to right at pitch px per step. Parts that show the
# same time keep their scroll_x in step with sync(), so a ruler, a roll, and
# attribute rows move together. The parts read their data through functions,
# never from Pyxel's resources directly.

import pyxel

from ..sample import note_name
from ..ui import CellGrid, Property, Widget
from .views import TOOL_CURSORS

BLACK_KEYS = (1, 3, 6, 8, 10)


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
        pitch, every = self.pitch, self.every
        first = self.scroll_x // pitch // every * every
        end = self.end() if self.end else None

        step = first
        while (step - first) * pitch <= self.width + every * pitch:
            x = step * pitch - self.scroll_x
            g.text(x + (7 if step == end else 2), 0, self.label(step), theme.secondary)
            g.vline(x, 0, self.height, theme.muted)
            step += every

        if end is not None:
            g.rect(end * pitch - self.scroll_x, 0, 5, self.height, theme.ink)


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
        self.whites = [n for n in range(low, high + 1) if not is_black(n)]

    def preferred_size(self):
        if self.vertical:
            return 13, (self.high - self.low + 1) * self.key_length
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

    # Event handlers

    def on_pointer_down(self, e):
        note = self.note_at(e.x, e.y)
        if self.hold:
            self.held = note
        self.dispatch("note", note)
        return True

    def on_pointer_move(self, e):
        if self.hold and self.held is not None:
            note = self.note_at(e.x, e.y)
            if note != self.held:
                self.held = note
                self.dispatch("note", note)
        return True

    def on_pointer_up(self, e):
        self.held = None
        return True

    on_pointer_cancel = on_pointer_up

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        ink = theme.ink if self.enabled else theme.muted
        lit = self.held if self.held is not None else self.lit
        k = self.key_length

        if self.vertical:
            g.rect(0, 0, 13, self.height, theme.face)
            first = self.scroll_y // k
            for row in range(first, first + self.height // k + 2):
                note = self.high - row
                if note < self.low:
                    break
                y = row * k - self.scroll_y
                if is_black(note):
                    g.rect(0, y, 8, k, ink)
                if note % 12 == 0:
                    g.hline(0, y + k - 1, 13, ink)
                if note == lit:
                    g.rect(9, y, 3, k, theme.accent)
            g.rectb(0, 0, 13, self.height, ink)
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


# Notes by step, high notes at the top, as the content of a ScrollView. notes()
# gives (note, color) per step, a note below 0 being a rest; the rest row stays
# at the bottom of the view. count() is the number of steps, after which the
# roll is shaded. The roll reacts to the tool: select drags steps into
# selection (first, last), as shift-dragging does with any tool; pencil sets the
# caret and tells write(step, note) on release; pick, like a right click with
# any tool, tells pick(step) for a step of the sound.
class NoteRoll(Widget):
    # Variables:
    #   pitch
    #   tool
    #   selection
    #   caret
    #
    # Events:
    #   write (step, note)
    #   pick (step)

    events = ("write", "pick")
    mouse_buttons = (pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT)
    pitch = Property(8)
    tool = Property("pencil")
    selection = Property(None)
    caret = Property(None)

    def __init__(self, notes, count, *, row=4, top=59, extra=16, **kw):
        super().__init__(**kw)
        self.notes, self.count = notes, count
        self.row, self.top, self.extra = row, top, extra
        self.hover = None
        self._drag = None

    def preferred_size(self):
        shown = self.parent.width if self.parent else 0  # The viewport
        total = max(self.count() + self.extra, shown // max(1, self.pitch))
        return total * self.pitch, (self.top + 2) * self.row

    def at(self, x, y):
        step = max(0, x // self.pitch)
        if y >= self._view_bottom() - self.row:
            return step, -1
        return step, max(0, min(self.top, self.top - y // self.row))

    def hint_at(self, x, y):
        step, note = self.at(x, y)
        return (
            f"STEP {step}  {note_name(note)}   "
            "SHIFT-DRAG SELECTS, RIGHT-CLICK PICKS THE NOTE STYLE"
        )

    def cursor_at(self, x, y):
        return TOOL_CURSORS[self.tool]

    # Helpers

    def _view_bottom(self):
        viewport = self.parent
        if viewport is None:
            return self.height
        return viewport.parent.scroll_y + viewport.height

    # Event handlers

    def on_pointer_hover(self, e):
        self.hover = self.at(e.x, e.y)

    def on_pointer_leave(self, e):
        self.hover = None

    def on_pointer_down(self, e):
        step, _ = self.at(e.x, e.y)
        last = self.count() - 1
        if e.button == pyxel.MOUSE_BUTTON_RIGHT or self.tool == "pick":
            if step <= last:
                self.dispatch("pick", step)
        elif e.shift or self.tool == "select":
            if last >= 0:
                self._drag = ("select", e.pointer.id, min(step, last))
                self.selection = (self._drag[2], self._drag[2])
        else:
            self._drag = ("write", e.pointer.id, step)
            self.selection = None
            self.caret = step
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[0] == "select" and self._drag[1] == e.pointer.id:
            step = min(self.at(e.x, e.y)[0], max(0, self.count() - 1))
            anchor = self._drag[2]
            self.selection = (min(anchor, step), max(anchor, step))
        return True

    def on_pointer_up(self, e):
        if self._drag and self._drag[1] == e.pointer.id:
            if self._drag[0] == "write":
                self.dispatch("write", *self.at(e.x, e.y))
            self._drag = None
        return True

    def on_pointer_cancel(self, e):
        self._drag = None
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        sp, rh = self.pitch, self.row
        n = self.count()
        cx, cy, cw, ch = g.clip_rect
        ox, oy = g.origin
        left, right = cx - ox, cx + cw - ox
        top_y, rest_y = cy - oy, self._rest_y(g)
        end_x = n * sp

        if end_x < right:
            ex = max(left, end_x)
            g.rect(ex, top_y, right - ex, ch, theme.muted)
            for x in range(ex - ex % 4, right, 4):
                for y in range(top_y - top_y % 4, top_y + ch, 4):
                    g.pset(x + 2, y + 2, theme.face)

        for note in range(max(0, self.top - rest_y // rh), self.top + 1):
            y = (self.top - note) * rh
            if note % 12 == 0 and y < rest_y:
                g.hline(left, y + rh - 1, max(0, min(end_x, right) - left), theme.muted)
                g.text(left + 2, y - 2, f"C{note // 12}", theme.muted)

        for step in range(0, n + 1, 4):
            g.vline(
                step * sp, top_y, ch, theme.secondary if step % 16 == 0 else theme.muted
            )

        if self.selection:
            a, b = self.selection
            g.rect(a * sp + 1, top_y, (b - a + 1) * sp - 1, ch, theme.selection)

        g.rect(left, rest_y, max(0, min(end_x, right) - left), rh, theme.face)
        g.hline(left, rest_y - 1, max(0, min(end_x, right) - left), theme.secondary)

        for step, (note, color) in enumerate(self.notes()):
            if note < 0:
                g.rect(step * sp + 1, rest_y, sp - 1, rh, theme.secondary)
            else:
                y = (self.top - note) * rh
                if y < rest_y:
                    g.rect(step * sp + 1, y, sp - 1, rh, color)

        if self.caret is not None and not self.selection:
            g.vline(self.caret * sp, top_y, ch, theme.accent)
        g.vline(end_x, top_y, ch, theme.ink)

        if self.hover and self._drag is None:
            step, note = self.hover
            y = rest_y if note < 0 else (self.top - note) * rh
            g.rectb(step * sp, y - 1, sp + 1, rh + 2, theme.ink)

    def _rest_y(self, g):
        _, cy, _, ch = g.clip_rect
        return cy + ch - g.origin[1] - self.row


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


# One attribute per step in a framed yellow row that ends with the sound;
# paint(g, step, x, y, w, h) draws a step's value. Pressing puts the caret;
# dragging selects within the row.
class StepRow(Widget):
    # Variables:
    #   scroll_x
    #   pitch
    #   selection
    #   caret
    #
    # Events:
    #   none

    scroll_x = Property(0)
    pitch = Property(8)
    selection = Property(None)
    caret = Property(None)

    def __init__(self, count, paint, *, row_height, **kw):
        super().__init__(**kw)
        self.count, self.paint, self.row_height = count, paint, row_height
        self._drag = None

    def preferred_size(self):
        return self.width, self.row_height + 2

    def step_at(self, x):
        return max(
            0, min((x - 1 + self.scroll_x) // self.pitch, max(0, self.count() - 1))
        )

    def cursor_at(self, x, y):
        return "corner"

    # Event handlers

    def on_pointer_down(self, e):
        step = self.step_at(e.x)
        self._drag = (e.pointer.id, step)
        self.caret, self.selection = step, None
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[0] == e.pointer.id:
            step, anchor = self.step_at(e.x), self._drag[1]
            if step != anchor:
                self.selection = (min(anchor, step), max(anchor, step))
        return True

    def on_pointer_up(self, e):
        self._drag = None
        return True

    on_pointer_cancel = on_pointer_up

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        sp, h = self.pitch, self.row_height
        n = self.count()
        end = n * sp - self.scroll_x
        g.rectb(0, 0, min(self.width - 2, max(0, end)) + 2, h + 2, theme.ink)
        g.clip(1, 1, self.width - 2, h)

        g.rect(1 - self.scroll_x, 1, n * sp, h, theme.field)
        first = self.scroll_x // sp
        for step in range(first, min(n, first + self.width // sp + 2) + 1):
            g.vline(1 + step * sp - self.scroll_x, 1, h, theme.field_line)

        if self.selection:
            a, b = self.selection
            g.rect(
                2 + a * sp - self.scroll_x, 1, (b - a + 1) * sp - 1, h, theme.selection
            )
        elif self.caret is not None:
            g.rectb(1 + self.caret * sp - self.scroll_x, 1, sp + 1, h, theme.accent)

        for step in range(first, min(n, first + self.width // sp + 2)):
            self.paint(g, step, 2 + step * sp - self.scroll_x, 1, sp - 1, h)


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

    def spans(self):
        x = 0
        ticks_total = 0
        for k, (_, ticks) in enumerate(self.clips()):
            end = (ticks_total + ticks) * self.pitch // 120
            yield k, x, end - x
            ticks_total += ticks
            x = end

    def clip_at(self, x):
        return next((k for k, cx, cw in self.spans() if cx <= x < cx + cw), None)

    def preferred_size(self):
        return sum(w for _, _, w in self.spans()) + 16, self.height

    def hint_at(self, x, y):
        k = self.clip_at(x)
        if k is None:
            return "CLICK AFTER THE LAST CLIP TO PUT THE CURSOR AT THE END"
        sound, ticks = self.clips()[k]
        return (
            f"SOUND {sound:02d}  {ticks / 120:.1f} S: CLICK TO SELECT, "
            "SHIFT-CLICK TO EXTEND, DOUBLE-CLICK TO OPEN"
        )

    # Event handlers

    def on_pointer_down(self, e):
        k = self.clip_at(e.x)
        if k is None:
            self.selection, self.caret = None, len(self.clips())
        elif e.clicks >= 2:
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
        for t in range(0, self.width // self.pitch + 1, 4):
            g.vline(1 + t * self.pitch, 1, h, theme.field_line)

        selection = self.selection
        clips = self.clips()
        for k, x, w in self.spans():
            selected = selection is not None and selection[0] <= k <= selection[1]
            self.paint(g, clips[k], 1 + x + 1, 3, w - 1, h - 4, selected)

        if self.caret is not None and selection is None:
            x = 1 + sum(w for k, _, w in self.spans() if k < self.caret)
            g.rect(x, 2, 2, h - 2, theme.accent)


# A wavetable as bars on a grid of levels: values() gives the samples and
# levels() how many values a sample can take. Dragging draws or selects, as the
# tool says; this mock reports draw instead of writing.
class WaveBars(Widget):
    # Variables:
    #   tool
    #   selection
    #
    # Events:
    #   draw

    events = ("draw",)
    tool = Property("pencil")
    selection = Property(None)
    outset = (1, 1, 1, 1)

    def __init__(self, values, levels, **kw):
        super().__init__(**kw)
        self.values, self.levels = values, levels
        self._drag = None

    def metrics(self):
        n, levels = len(self.values()), self.levels()
        sw = max(1, self.width // max(1, n))
        lh = max(1, self.height // levels)
        return n, levels, sw, lh

    def at(self, x, y):
        n, levels, sw, lh = self.metrics()
        return max(0, min(x // sw, n - 1)), max(
            0, min((lh * levels - 1 - y) // lh, levels - 1)
        )

    def hint_at(self, x, y):
        i, v = self.at(x, y)
        action = "DRAG TO DRAW" if self.tool == "pencil" else "DRAG TO SELECT"
        return f"SAMPLE {i}  VALUE {v}   {action}"

    def cursor_at(self, x, y):
        return "pencil" if self.tool == "pencil" else "corner"

    # Event handlers

    def on_pointer_down(self, e):
        i, _ = self.at(e.x, e.y)
        self._drag = (e.pointer.id, i)
        if self.tool == "select":
            self.selection = None
        return True

    def on_pointer_move(self, e):
        if self._drag and self._drag[0] == e.pointer.id and self.tool == "select":
            i, anchor = self.at(e.x, e.y)[0], self._drag[1]
            if i != anchor:
                self.selection = (min(anchor, i), max(anchor, i))
        return True

    def on_pointer_up(self, e):
        if self._drag and self.tool == "pencil":
            self.dispatch("draw")
        self._drag = None
        return True

    on_pointer_cancel = on_pointer_up

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        n, levels, sw, lh = self.metrics()
        gw, gh = sw * n, lh * levels
        g.rect(0, 0, gw, gh, theme.face)
        for level in range(0, levels + 1, max(1, levels // 4)):
            g.hline(0, min(gh - level * lh, gh - 1), gw, theme.muted)
        for i in range(0, n + 1, 8):
            g.vline(i * sw, 0, gh, theme.muted)

        if self.selection:
            a, b = self.selection
            g.rect(a * sw, 0, (b - a + 1) * sw, gh, theme.selection)

        for i, value in enumerate(self.values()):
            bh = (min(value, levels - 1) + 1) * lh
            g.rect(i * sw + 1, gh - bh, sw - 1, bh, 3)
            g.hline(i * sw + 1, gh - bh, sw - 1, theme.ink)

    def on_draw_over(self, g):
        n, levels, sw, lh = self.metrics()
        g.rectb(-1, -1, sw * n + 2, lh * levels + 2, self.theme.ink)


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

    def _paint_card(self, g, k, x, y, w, h, state):
        theme = self.theme
        x, y, w, h = x + 1, y + 1, w - 2, h - 2
        empty = not self.sound(k).notes
        current = k == self.current
        line = theme.muted if empty and not current else theme.ink
        face = theme.ink if current else (theme.selection if state.hot else theme.face)
        g.frame(x, y, w, h, line, face, 1)

        g.text(
            x + 3,
            y + 3,
            f"{k:02d}",
            theme.face if current else (theme.muted if empty else theme.ink),
        )
        if k in self.used():
            g.rect(x + w - 6, y + 3, 3, 3, theme.face if current else theme.accent)
        if not empty:
            self.shape(g, k, x + 3, y + 9, w - 6, 6, theme.face if current else None)


def is_black(note):
    return note % 12 in BLACK_KEYS
