# Parts for editing sound over time, shared by the Sound, Music, and Tone
# screens. Time runs left to right at pitch px per step. Parts that show the
# same time keep their scroll_x in step with sync(), so a ruler, a roll, and
# attribute rows move together. The parts read their data through functions,
# never from Pyxel's resources directly.

from bisect import bisect_right
from math import ceil, isclose, isfinite

import pyxel

from ..resources import has_sound
from ..ui import CellGrid, HoldButton, Property, Widget
from .views import TOOL_CURSORS, grid_lines

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
NOTE_COLOR = 8
TONE_NAMES = {0: "TRIANGLE", 1: "SQUARE", 2: "PULSE", 3: "NOISE"}
KEY_LEFT = 10  # Two characters for the octave and a three-pixel gap
KEY_WIDTH = 19
BLACK_WIDTH = 11
KEYBOARD_WIDTH = KEY_LEFT + KEY_WIDTH
BLACK_KEYS = (1, 3, 6, 8, 10)


# A step uses whole audio clocks (Sound::emit_fixed_params). The grid
# uses nominal 1/120 s ticks, but seeking at that rate skips short notes
# after a few minutes. Keep MML and PCM in their own time base.
AUDIO_CLOCK_RATE = 1_789_773
TICK_SECONDS = (AUDIO_CLOCK_RATE // 120) / AUDIO_CLOCK_RATE


# Time for a note to hop as it starts. A shorter note stays up, because
# a faster bounce would only flicker.
HOP_SECONDS = 0.1


def in_air(seconds, length):
    if length < HOP_SECONDS:
        return True
    return (seconds + 1e-6) % length < min(HOP_SECONDS, length / 2)


def step_length(sound):
    return max(1, sound.speed) * TICK_SECONDS


def step_at(sound, seconds):
    # The audio clock can round a seek just below the requested step.
    return int((seconds + 1e-6) / step_length(sound))


def is_heard(sound, step):
    notes, volumes = sound.notes, sound.volumes
    if not 0 <= step < len(notes) or notes[step] < 0:
        return False
    return not len(volumes) or volumes[step % len(volumes)] > 0


def note_name(note):
    return f"{NOTE_NAMES[note % 12]}{note // 12}" if note >= 0 else "REST"


# Shorter attribute lists repeat from the start, as in Sound.set
def expand(values, n, default):
    values = list(values)
    if not values:
        return [default] * n
    return [values[k % len(values)] for k in range(n)]


def tick_seconds(duration):
    # Step sequences use integral ticks. MML and PCM keep their own time.
    return TICK_SECONDS if isinstance(duration, int) else 1 / 120


def seek_seconds(tick, clips=()):
    if not tick:
        return 0
    seconds = 0
    for _, duration in clips:
        if tick <= 0:
            break
        elapsed = min(duration, tick)
        seconds += elapsed * tick_seconds(duration)
        tick -= elapsed
    seconds += tick * TICK_SECONDS
    # Seek just inside the step. Seconds and clocks round to f32,
    # then a PCM seek rounds down to a whole sample.
    return seconds * (1 + 2**-23) + 1 / AUDIO_CLOCK_RATE


def ticks(sound):
    seconds = sound.total_sec()
    if seconds is None:
        return float("inf")
    # Keep ordinary steps as ints and other durations as floats so
    # seeking can use the right clock. total_sec rounds to f32,
    # and MML and PCM can have a different duration even with notes present.
    duration = seconds * 120
    steps = len(sound.notes) * sound.speed
    return steps if isclose(duration, steps, rel_tol=2**-23) else duration


def duration_label(duration, *, clock=False):
    if not isfinite(duration):
        return "NO FIXED END"
    seconds, ms = divmod(round(duration * 1000 / 120), 1000)
    if not seconds and ms:
        return f"{ms} MS"
    fraction = f"{ms:03d}".rstrip("0")
    if clock or seconds >= 60:
        whole = f"{seconds // 60}:{seconds % 60:02d}"
        return f"{whole}.{fraction}" if fraction else whole
    return f"{seconds}.{fraction or '0'} SEC"


# The shape of a melody, one short bar per note
def contour(g, sound, x, y, w, h, color=None):
    notes = sound.notes[:]
    if color is None:
        color = NOTE_COLOR
    if notes and max(notes) < 0:
        g.hline(x, y + h // 2, w, 13)
    for _, left, top, width in _contour_bars(notes, x, y, w, h):
        g.rect(left, top, width, 1, color)


# A bar is too thin to stand out, so give the note being played a body.
def draw_contour_note(g, sound, step, up, x, y, w, h, color):
    for i, left, top, width in _contour_bars(sound.notes[:], x, y, w, h):
        if i == step:
            body = max(3, width)
            g.rect(left - (body - width) // 2, top - up, body, 2, color)


def _contour_bars(notes, x, y, w, h):
    n = len(notes)
    pitched = [note for note in notes if note >= 0]
    if not pitched:
        return
    low, high = min(pitched), max(pitched)
    # A semitone should not look like an octave. Keep small intervals
    # centered, with room for a pixel per semitone in tiny previews.
    span = max(1, high - low, min(12, h - 1))
    offset = (span - (high - low)) // 2
    for i, note in enumerate(notes):
        if note < 0:
            continue
        x0, x1 = x + i * w // n, x + (i + 1) * w // n
        py = y + ((high - note + offset) * (h - 1) + span // 2) // span
        yield i, x0, py, max(1, x1 - x0)


TIME_SPACING = 64  # Pixels between the time labels and their guides

# Steps per beat group and per bar, counting sixteenth notes.
METERS = {"4/4": (4, 16), "3/4": (4, 12), "6/8": (6, 12), "6/4": (4, 24)}


def bar_lines(left, right, step, groups):
    beat, bar = groups
    # Omit minor marks that would merge at a low zoom.
    interval = beat if beat * step >= 4 else bar
    interval *= max(1, ceil(4 / (interval * step)))
    for i in range(int(left / (step * interval)), ceil(right / (step * interval))):
        n = i * interval
        x = int(n * step + 0.5)
        if left < x < right:
            yield x, n % bar == 0


# Both the ruler and the lanes use the same numbered bars at every zoom.
def numbered_bars(left, right, width):
    # Phrases usually group bars in powers of two.
    stride = 1
    while stride * width < 36:
        stride *= 2
    first = int(left / width) // stride * stride
    for bar in range(first, ceil(right / width), stride):
        yield int(bar * width + 0.5), bar + 1


# A partial label can read as a different time, clip or value. Return whether
# the whole label fits and was drawn.
def draw_time_label(g, x, y, text, color):
    left, top, width, height = g.clip_rect
    ox, oy = g.origin
    if (
        left <= ox + x <= left + width - g.theme.text_width(text)
        and top <= oy + y <= top + height - g.theme.text_height
    ):
        g.text(x, y, text, color)
        return True
    return False


# Where the next entry goes. The flag tells it from the bar lines, and the
# pole stays on the boundary even over the left frame.
def draw_caret(g, x, y, h):
    g.vline(x, y, h, g.theme.accent)
    for dy, width in enumerate((3, 4, 3)):
        g.hline(x + 1, y + dy, width, g.theme.ink)


class TimelinePart(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    zoom_at = None

    def on_wheel(self, e):
        if not self.zoom_at or not e.control or not e.dy:
            return False
        self.zoom_at(e.screen_x, e.dy)
        return True


# Labels every `every` steps along the time; end() puts a flag there.
class Ruler(TimelinePart):
    # Variables:
    #   scroll_x
    #   pitch
    #
    # Events:
    #   seek (step)

    events = ("seek",)
    scroll_x = Property(0)
    pitch = Property(8)

    def __init__(self, label, *, every=8, end=None, **kw):
        super().__init__(**kw)
        self.label, self.every, self.end = label, every, end
        self.beats = None

    def preferred_size(self):
        return self.width, self.theme.text_height

    def _step(self, x):
        return min(self.end(), (x + self.scroll_x) // self.pitch)

    # Event handlers

    def hint_at(self, x, y):
        if self.end:
            return f"MOVE TO STEP {self._step(x)} WITHOUT WRITING"
        return super().hint_at(x, y)

    def on_pointer_down(self, e):
        if not self.end:
            return False
        self.dispatch("seek", self._step(e.x))
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        if self.beats:
            step, groups = self.beats
            width = step * self.pitch * groups[1]
            covered = set()  # Marks here would run into the digits
            for tick, number in numbered_bars(
                self.scroll_x, self.scroll_x + self.width, width
            ):
                x, text = tick - self.scroll_x, str(number)
                g.vline(x, 0, self.height, theme.muted)
                if draw_time_label(g, x + 2, 0, text, theme.secondary):
                    covered.update(range(x, x + 4 + theme.text_width(text)))
            for tick, major in bar_lines(
                self.scroll_x, self.scroll_x + self.width, step * self.pitch, groups
            ):
                x, height = tick - self.scroll_x, 4 if major else 2
                if x not in covered:
                    g.vline(x, self.height - height, height, theme.muted)
            return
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
    #   pick (note) on releasing a held key

    events = ("note", "pick")
    lit = Property(None)
    held = Property(None)
    scroll_y = Property(0)

    def __init__(
        self, low, high, *, key_length, vertical=True, hold=False, note_hint=None, **kw
    ):
        super().__init__(**kw)
        self.note_hint = note_hint
        self.low, self.high, self.key_length = low, high, key_length
        self.vertical, self.hold = vertical, hold
        self.timeline = None
        if vertical:
            # The last white key ends on the frame instead of a second seam.
            self.outset = (0, 1, 0, 0)
        self._hover = None
        self._pointer = None
        self.whites = [n for n in range(low, high + 1) if not is_black(n)]

    def preferred_size(self):
        if self.vertical:
            return KEYBOARD_WIDTH, (self.high - self.low + 1) * self.key_length
        return len(self.whites) * self.key_length + 1, 26

    # Both scales have an odd number of pixels per pitch. A black key
    # covers its whole row, centered on the seam between two white keys.
    def _white_end(self, note):
        k = self.key_length
        end = (self.high - note + 1) * k - self.scroll_y
        if note > self.low and is_black(note - 1):
            end += (k + 1) // 2
        elif note % 12 == 5:
            end += 1
        return end

    def _labels(self):
        h = self.theme.text_height
        k = self.key_length
        for note in range(self.low, self.high + 1, 12):
            y = (self.high - note) * k - self.scroll_y
            if 0 <= y < self.height:
                yield note, min(max(0, y + (k - h) // 2), self.height - h)

    def note_at(self, x, y):
        k = self.key_length
        if self.vertical:
            y = max(0, min(self.height - 1, y))
            if x < KEY_LEFT:
                for note, top in self._labels():
                    if top <= y < top + self.theme.text_height:
                        return note
                return self.high - (y + self.scroll_y) // k
            row = (y + self.scroll_y) // k
            note = self.high - row
            if is_black(note) and x >= KEY_LEFT + BLACK_WIDTH:
                note += 1 if y < self._white_end(note + 1) else -1
            return max(self.low, min(self.high, note))
        for i, note in enumerate(self.whites):
            black = note + 1
            bx = i * k + k - 3
            if black <= self.high and is_black(black) and bx <= x < bx + 7 and y < 16:
                return black
        return self.whites[max(0, min(len(self.whites) - 1, x // k))]

    def hint_at(self, x, y):
        note = self.note_at(x, y)
        if self.note_hint:
            return self.note_hint(note)
        return self.hint.format(note=note_name(note)) if self.hint else ""

    def release(self):
        self._pointer = None
        self.held = None

    # Event handlers

    def on_wheel(self, e):
        if self.timeline and self.timeline.content_height > self.timeline.view_height:
            return self.timeline.scroll_by_wheel(e)
        return False

    def on_pointer_hover(self, e):
        self._hover = e.x, e.y

    def on_pointer_leave(self, e):
        self._hover = None

    def on_pointer_down(self, e):
        if self.hold and self._pointer is not None:
            return True
        note = self.note_at(e.x, e.y)
        if self.hold:
            self._pointer = e.pointer
            self.held = note
        self.dispatch("note", note)
        return True

    def on_pointer_move(self, e):
        if self._pointer is e.pointer:
            self.follow_pointer()
        return True

    def follow_pointer(self):
        if self._pointer:
            x, y = self.screen_origin
            note = self.note_at(self._pointer.x - x, self._pointer.y - y)
            if note != self.held:
                self.held = note
                self.dispatch("note", note)

    def on_pointer_up(self, e):
        if self._pointer is e.pointer:
            note = self.held
            self.release()
            self.dispatch("pick", note)
        return True

    def on_pointer_cancel(self, e):
        if self._pointer is e.pointer:
            self.release()
        return True

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        ink = theme.ink if self.enabled else theme.muted
        lit = self.held if self.held is not None else self.lit
        k = self.key_length

        if self.vertical:
            self._draw_vertical(g, ink, lit)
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

    def _draw_vertical(self, g, ink, lit):
        theme = self.theme
        k = self.key_length
        hover = self.note_at(*self._hover) if self._hover and lit is None else None
        active = theme.accent if theme.active == theme.face else theme.active
        g.rect(KEY_LEFT, 0, KEY_WIDTH, self.height, theme.face)
        top = -self.scroll_y
        for note in reversed(self.whites):
            end = self._white_end(note)
            if end > 0:
                if note == lit or note == hover:
                    color = active if note == lit else theme.selection
                    g.rect(KEY_LEFT + 1, top, KEY_WIDTH - 2, end - top, color)
                    # The white tip may be the only part still in view.
                    if theme.selection == theme.face:
                        bottom = min(self.height, end - 1)
                        y = (max(0, top) + bottom - 1) // 2
                        g.hline(
                            KEY_LEFT + BLACK_WIDTH + 1,
                            y,
                            KEY_WIDTH - BLACK_WIDTH - 3,
                            ink,
                        )
                if note > self.low:
                    g.hline(KEY_LEFT, end - 1, KEY_WIDTH, theme.muted)
            top = end
            if top >= self.height:
                break

        # Draw the shorter black keys over the joins between white keys.
        first = self.scroll_y // k
        for row in range(first, first + self.height // k + 2):
            note = self.high - row
            if note < self.low:
                break
            y = row * k - self.scroll_y
            if is_black(note):
                color = theme.secondary if note == hover else ink
                if note == lit:
                    color = active
                g.rect(KEY_LEFT, y, BLACK_WIDTH, k, color)
                if note in (lit, hover) and theme.selection == theme.face:
                    g.hline(KEY_LEFT + 2, y + k // 2, BLACK_WIDTH - 3, theme.face)

        for note, y in self._labels():
            g.text(0, y, note_name(note), theme.secondary)
        g.rectb(KEY_LEFT, -1, KEY_WIDTH, self.height + 1, ink)


# The frame occupies one pixel at each end of the visible timeline.
def _timeline_x(view, x):
    return max(view.scroll_x + 1, min(view.scroll_x + view.view_width - 2, x))


# Notes and attributes share step boundaries. The caret is the moving
# end, just before a backwards selection or just after a forwards one.
class StepField(TimelinePart):
    # Variables:
    #   pitch
    #   selection
    #   caret
    #
    # Events:
    #   begin (pointer)
    #   cancel (pointer)
    #   reveal (step)

    events = ("begin", "cancel", "reveal")
    focusable = True
    pitch = Property(8)
    selection = Property(None)
    caret = Property(None)

    def __init__(self, values, **kw):
        super().__init__(**kw)
        self.groups = METERS["4/4"]
        self.values = values
        self._drag = None

    def begin_drag(self, e):
        self.request_focus()
        self.dispatch("begin", e.pointer)
        self._drag = e.pointer

    def begin_selection(self, e, step, select, *, extend=True):
        self.begin_drag(e)
        anchor = step
        if extend and e.shift and self.caret is not None:
            select = True
            if self.selection:
                a, b = self.selection
                anchor = b if self.caret == a else a
            else:
                self._drag.data["boundary"] = self.caret
        self._drag.data.update(anchor=anchor, select=select)
        self._select()

    def _select(self, scroll=False):
        x, _ = self.timeline.drag_position(self._drag, scroll=scroll, horizontal=True)
        x = _timeline_x(self.timeline, x)
        count = len(self.values())
        step = min(x // self.pitch, count)
        anchor = self._drag.data["anchor"]
        # An insertion point is between steps. The first selected step
        # changes sides when the pointer crosses that boundary.
        if "boundary" in self._drag.data:
            boundary = self._drag.data["boundary"]
            head = step if step < boundary else min(step + 1, count)
            a, b = sorted((boundary, head))
            self.selection = (a, b - 1) if a != b else None
            self.caret = head
        elif count and (self._drag.data["select"] or step != anchor):
            a, b = sorted((min(anchor, count - 1), min(step, count - 1)))
            self.selection = a, b
            self.caret = a if step < anchor else b + 1
        else:
            self.selection = None
            self.caret = step

    def finish_drag(self):
        if self._drag is None:
            return False
        self._drag = None
        if not self.selection and self.caret is not None:
            self.dispatch("reveal", self.caret)
        return True

    def cancel_drag(self):
        if self._drag is not None:
            pointer, self._drag = self._drag, None
            self.timeline.restore_drag_scroll(pointer)
            self.dispatch("cancel", pointer)

    # Event handlers

    def on_pointer_move(self, e):
        if self._drag is e.pointer:
            self._select()
        return True

    def on_pointer_up(self, e):
        if self._drag is e.pointer:
            self.on_pointer_move(e)
            self.finish_drag()
        return True

    def on_pointer_cancel(self, e):
        if self._drag is e.pointer:
            self.cancel_drag()
        return True

    def on_update(self):
        if self._drag is not None and "anchor" in self._drag.data:
            self._select(scroll=True)


# Notes by step, high notes at the top, as the content of a ScrollView.
# The rest row stays at the bottom. The roll shades steps beyond the notes
# but must scroll far enough to edit even a longer tone, volume or effect row.
class NoteRoll(StepField):
    # Variables:
    #   pitch
    #   tool
    #   selection
    #   caret
    #   preview
    #
    # Events:
    #   begin (pointer)
    #   cancel (pointer)
    #   reveal (step)
    #   write (step, notes)
    #   inspect (step)

    events = ("write", "inspect")
    mouse_buttons = (pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT)
    tool = Property("pencil")
    preview = Property(None)

    def __init__(self, sound, length, *, row=4, top=59, extra=16, **kw):
        super().__init__(lambda: sound().notes, **kw)
        self.sound = sound
        self.length = length
        self.row, self.top, self.extra = row, top, extra
        self.replace = False
        self.playhead = None
        self.hop = False  # Whether the note at the playhead is up
        self._hover = None
        self.bind(tool=lambda *_: self.finish_drag())

    @property
    def yields_to_pan(self):
        return self.tool == "hand"

    def preferred_size(self):
        length = self.length()
        if self.preview:
            length = max(length, self.preview_span[1] + 1)
        width = (length + self.extra) * self.pitch + 1
        # Keep the margin above rests at the last scroll position too.
        height = (self.top + 1) * self.row + 2 + self._rest_height()
        return width, height

    @property
    def hover(self):
        return self.at(*self._hover) if self._hover else None

    def note_count(self):
        count = len(self.values())
        return max(count, self.preview_span[1] + 1) if self.preview else count

    @property
    def preview_span(self):
        step = self.preview[0]
        anchor = self._drag.data["start_step"]
        return min(anchor, step), max(anchor, step)

    @property
    def pitch_height(self):
        # Only complete pitches fit above the rest row.
        height = self.parent.height if self.parent else self.height
        return max(0, height - 2 - self._rest_height())

    def at(self, x, y):
        step = _timeline_x(self.timeline, x) // self.pitch
        if self.tool == "select":
            step = min(step, len(self.values()))
        if y >= self.timeline.scroll_y + 1 + self.pitch_height:
            return step, -1
        return step, max(0, min(self.top, self.top - (y - 1) // self.row))

    def hint_at(self, x, y):
        step, note = self.at(x, y)
        if self.tool == "hand":
            action = "DRAG TO MOVE THE VIEW"
        elif self.tool == "select":
            if step >= len(self.values()):
                if self.replace:
                    return "CHOOSE INSERT TO EXTEND THE SOUND"
                return f"APPEND AT STEP {len(self.values())}"
            note = self.values()[step]
            action = "DRAG TO SELECT"
        else:
            if self.replace and step >= len(self.values()):
                return "CHOOSE INSERT TO EXTEND THE SOUND"
            action = "DRAG TO DRAW, SHIFT+DRAG TO SELECT"
            values = self.values()
            if step < len(values) and values[step] != note:
                return f"STEP {step}  {note_name(values[step])} TO {note_name(note)}  {action}"
        return f"STEP {step}  {note_name(note)}  {action}"

    def cursor_at(self, x, y):
        return TOOL_CURSORS[self.tool]

    # Helpers

    def _rest_height(self):
        inner = max(0, self.parent.height - 2) if self.parent else 0
        # Leave a divider and one clear pixel on each side of the rest marks.
        minimum = self.row + 3
        return minimum + (inner - minimum) % self.row

    def _rest_y(self):
        first = self.timeline.scroll_y + 1 + self.pitch_height
        return first + 1 + (self._rest_height() - 1 - self.row) // 2

    # Event handlers

    def on_pointer_hover(self, e):
        self._hover = e.x, e.y

    def on_pointer_leave(self, e):
        self._hover = None

    def on_pointer_down(self, e):
        if self.tool == "hand":
            return False
        if self._drag is not None:
            return True
        step, note = self.at(e.x, e.y)
        if e.button == pyxel.MOUSE_BUTTON_RIGHT:
            if step < len(self.values()):
                self.dispatch("inspect", step)
        elif e.shift or self.tool == "select":
            count = len(self.values())
            # With the pencil, Shift selects what a plain drag would. Drawing
            # has just moved the caret, so do not extend from it.
            self.begin_selection(
                e, min(step, count), step < count, extend=self.tool == "select"
            )
        elif self.replace and step >= len(self.values()):
            self.show_message("CHOOSE INSERT TO EXTEND THE SOUND", until_input=True)
        else:
            self.begin_drag(e)
            self.selection = None
            self._drag.data.update(
                start_step=step, last=(step, e.y), notes={step: note}
            )
            self.caret = step
            self.preview = step, note
        return True

    def on_pointer_move(self, e):
        if self.preview is None:
            return super().on_pointer_move(e)
        if self._drag is e.pointer:
            self._stretch()
        return True

    def _stretch(self, scroll=False):
        x, y = self.timeline.drag_position(self._drag, scroll=scroll, horizontal=True)
        step, note = self.at(x, y)
        if self.replace:
            step = min(step, len(self.values()) - 1)
        # Fill the steps a fast stroke skips by position, not by pitch. A stroke
        # into the rest row must not write the pitches hidden below the roll.
        data = self._drag.data
        old, old_y = data["last"]
        notes = data["notes"]
        for k in range(old, step, 1 if step > old else -1):
            notes[k] = self.at(x, old_y + (y - old_y) * (k - old) // (step - old))[1]
        notes[step] = note
        data["last"] = step, y
        self.preview = step, note

    def on_update(self):
        if self.preview:
            self._stretch(scroll=True)
        else:
            super().on_update()

    def finish_drag(self):
        if self.preview is None:
            return super().finish_drag()
        first, last = self.preview_span
        notes = self._drag.data["notes"]
        self.preview = self._drag = None
        self.dispatch("write", first, [notes[k] for k in range(first, last + 1)])
        return True

    def cancel_drag(self):
        self.preview = None
        super().cancel_drag()

    # Drawing

    def on_draw(self, g):
        theme = self.theme
        sp, rh = self.pitch, self.row
        notes = self.values()
        n = self.note_count()
        if self.preview:
            start, stop = self.preview_span
        cx, cy, cw, ch = g.clip_rect
        ox, oy = g.origin
        left, right = cx - ox, cx + cw - ox - 1
        top_y, rest_y = cy - oy + 1, self._rest_y()
        pitch_end = top_y + self.pitch_height
        height = ch - 2
        g.frame(left, top_y - 1, cw, ch, theme.ink, theme.face)
        g.clip(left + 1, top_y, cw - 2, height)
        end_x = n * sp
        # Keep each note centered under its step, even when zooming in
        # on time while all five octaves share the height of the roll.
        width = min(sp - 1, rh + sp // 4)
        inset = (sp + 1 - width) // 2
        hopping = None
        if self.playhead is not None and self.hop:
            hopping = self.playhead if is_heard(self.sound(), self.playhead) else None

        # Continue the staff past the end. A dotted background marks unused steps.
        if end_x < right and n:
            for x in range(max(left, end_x), right, 8):
                for y in range(top_y - top_y % 8 + 4, pitch_end, 8):
                    g.pset(x + 4, y, theme.muted)

        if self.selection:
            a, b = self.selection
            g.rect(a * sp + 1, top_y, (b - a + 1) * sp - 1, height, theme.selection)
        if self.playhead is not None:
            g.rect(self.playhead * sp + 1, top_y, sp - 1, height, theme.active)

        for note in range(self.top - self.top % 12, -1, -12):
            y = (self.top - note + 1) * rh
            if top_y <= y < pitch_end - 1:
                g.hline(left, y, cw, theme.muted)
        # Rests use the same time grid and selection, even past the last note.
        g.hline(left, pitch_end, cw, theme.muted)
        for x, major in bar_lines(left, right, sp, self.groups):
            g.vline(x, top_y, height, theme.secondary if major else theme.muted)

        first = left // sp
        end = min(n, -(-right // sp))
        visible = notes[first:end]
        volumes = self.sound().volumes
        period = len(volumes)
        for step in range(first, end):
            writing = self.preview and start <= step <= stop
            if writing:
                note = self._drag.data["notes"][step]
            elif step - first < len(visible):
                note = visible[step - first]
            else:
                note = -1
            if note < 0:
                color = theme.accent if writing else theme.secondary
                g.rect(step * sp + inset, rest_y, width, rh, color)
            elif note > self.top:  # Above the roll: shown on its top row
                draw_time_label(
                    g, step * sp + (sp - theme.char_width) // 2 + 1, 1, "?", theme.ink
                )
            else:
                y = 1 + (self.top - note) * rh
                if top_y <= y < pitch_end:
                    color = theme.accent if writing else NOTE_COLOR
                    if step == hopping:
                        # Stop at the frame instead of losing part of the note.
                        y -= min(2, y - top_y)
                    # Keep the pitch visible when the repeating volume row mutes it.
                    muted = period and volumes[step % period] == 0
                    draw = g.rectb if muted else g.rect
                    draw(step * sp + inset, y, width, rh, color)
                else:
                    # A pitch beyond the visible keys is distinct from a rest.
                    x = step * sp + sp // 2
                    up = y < top_y
                    tip = top_y + 1 if up else pitch_end - 2
                    g.pset(x, tip, theme.secondary)
                    g.hline(x - 1, tip + (1 if up else -1), 3, theme.secondary)

        g.vline(end_x, top_y, height, theme.ink)
        if self.hover and self._drag is None:
            step, note = self.hover
            y = rest_y if note < 0 else 1 + (self.top - note) * rh
            g.rectb(step * sp, y - 1, sp + 1, rh + 2, theme.ink)

    # A mark belongs to a step boundary, including the frame at step zero.
    def on_draw_over(self, g):
        _, cy, _, ch = g.clip_rect
        top = cy - g.origin[1] + 1
        if self.selection:
            if self.theme.selection == self.theme.face:
                a, b = self.selection
                g.rectb(
                    a * self.pitch,
                    top,
                    (b - a + 1) * self.pitch + 1,
                    ch - 2,
                    self.theme.ink,
                )
        elif self.caret is not None:
            draw_caret(g, self.caret * self.pitch, top, ch - 2)
        if self.playhead is not None and self.theme.active == self.theme.face:
            x = self.playhead * self.pitch
            g.rectb(x, top, self.pitch + 1, ch - 2, self.theme.ink)


# Each attribute is a separate sequence. Its end is an insertion point,
# even when the sequence is empty. Only playback cycles the values.
class StepRow(StepField):
    # Variables:
    #   scroll_x
    #   pitch
    #   selection
    #   caret
    #
    # Events:
    #   begin (pointer)
    #   cancel (pointer)
    #   reveal (step)

    scroll_x = Property(0)
    row_height = 9

    def __init__(self, values, symbols, names, **kw):
        super().__init__(values, **kw)
        self.symbols, self.names = symbols, names
        self.keys = tuple(getattr(pyxel, f"KEY_{symbol}") for symbol in symbols)

    def preferred_size(self):
        return self.width, self.row_height + 2

    def step_at(self, x):
        x = _timeline_x(self.timeline, x + self.scroll_x)
        return min(x // self.pitch, len(self.values()))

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
        step = self.step_at(e.x)
        self.begin_selection(e, step, e.double_click and step < len(self.values()))
        return True

    # Drawing

    def _mark_rect(self):
        a, b = self.selection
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
        # Only the row receiving input is a yellow field.
        editing = self.caret is not None or self.selection is not None
        face = theme.field if editing else theme.face
        g.frame(0, 0, self.width, h + 2, theme.ink, face)
        g.clip(1, 1, self.width - 2, h)
        first = self.scroll_x // sp
        end = first + self.width // sp + 2
        for x, major in bar_lines(
            self.scroll_x, self.scroll_x + self.width - 1, sp, self.groups
        ):
            g.vline(x - self.scroll_x, 1, 2, theme.secondary if major else theme.muted)

        if self.selection:
            g.rect(*self._mark_rect(), theme.selection)

        y = 1 + (h - theme.text_height) // 2
        for step, value in enumerate(values[first:end], first):
            symbol = self.symbols[value] if value < len(self.symbols) else "?"
            x = 1 + step * sp - self.scroll_x + (sp - theme.char_width) // 2
            draw_time_label(g, x, y, symbol, theme.ink)

    def on_draw_over(self, g):
        if self.selection:
            g.rectb(*self._mark_rect(), self.theme.accent)
        elif self.caret is not None:
            x = self.caret * self.pitch - self.scroll_x
            # An I-beam, since a flag would touch the letters beside it.
            h = self.row_height
            for y, width in ((1, 5), (2, 3), (h - 1, 3), (h, 5)):
                g.hline(x - width // 2, y, width, self.theme.ink)
            g.vline(x, 1, h, self.theme.accent)


# set_clips takes one channel's (sound, ticks) pairs in order.
# paint(g, clip, x, y, w, h, selected) draws one of them, and paint_note(g,
# clip, x, y, w, h, selected, seconds) the note being played. Pressing
# selects clips into selection (first, last); a double click tells open(k).
# Time runs at pitch px per second, which is 120 ticks.
class ClipLane(TimelinePart):
    # Variables:
    #   pitch
    #   selection
    #   caret
    #
    # Events:
    #   begin (pointer)
    #   cancel (pointer)
    #   open (k, offset)

    events = ("begin", "cancel", "open")
    selection = Property(None)
    caret = Property(None)
    pitch = Property(8)

    def __init__(self, paint, paint_note, **kw):
        super().__init__(**kw)
        self.paint, self.paint_note = paint, paint_note
        self.playhead = None
        self.extend = False
        self.clips = []
        self.edges = [0]
        self.times = [0]
        self.gap = 0
        self.rest_step = None
        self.rests = {}
        self.insert_target = False
        self.loop_end = None
        self.step_ticks = 0
        self.beats = None
        self._drag = None
        self.bind(pitch=lambda *_: self._project())

    def set_clips(self, clips):
        self._drag = None
        self.clips = clips
        self.times = [0]
        for _, duration in clips:
            self.times.append(self.times[-1] + duration)
        self._project()

    def _project(self):
        # Project absolute time once. A minimum width per note accumulates
        # drift between channels. Empty slots at the end remain selectable.
        ticks = 0
        self.edges = [0]
        for _, duration in self.clips:
            ticks += duration if isfinite(duration) else 120
            self.edges.append(int(ticks * self.pitch / 120 + 0.5))
        first_empty = len(self.clips)
        while first_empty and self.clips[first_empty - 1][1] == 0:
            first_empty -= 1
        # A whole run of short notes may round to zero pixels. Give only
        # its final edge a pixel, keeping every onset at its actual time.
        if first_empty:
            self.edges[first_empty] = max(1, self.edges[first_empty])
        for i in range(first_empty, len(self.clips)):
            self.edges[i + 1] = self.edges[i] + 3

    def spans(self, left=0):
        for k in range(
            max(0, bisect_right(self.edges, left) - 1) if left else 0, len(self.clips)
        ):
            yield k, self.edges[k], self.edges[k + 1] - self.edges[k]

    def playhead_x(self):
        if not self.playhead:
            return None
        k, seconds = self.playhead
        if not 0 <= k < len(self.clips):
            return None
        duration = self.clips[k][1]
        unit = tick_seconds(duration)
        fraction = seconds / (duration * unit) if duration > 0 else 0
        width = self.edges[k + 1] - self.edges[k]
        return self.edges[k] + 1 + max(0, min(width - 1, int(fraction * width)))

    def time_at(self, index):
        return self.times[index]

    def index_at(self, tick):
        return bisect_right(self.times, tick + 1e-6) - 1

    def cursor_time(self, index):
        tick = self.time_at(index)
        if self.rest_step is not None and index == self.caret and index in self.rests:
            return tick + self.rest_step * self.rests[index][0]
        return tick + self.gap * self.step_ticks

    def gap_at(self, tick):
        if not self.step_ticks or not isfinite(tick) or not isfinite(self.times[-1]):
            return 0
        return max(0, round((tick - self.times[-1]) / self.step_ticks))

    def offset_at(self, x, k):
        return max(0, (x - 1) * 120 / self.pitch - self.time_at(k))

    def rest_at(self, x, k):
        return self.rest_step_at((x - 1) * 120 / self.pitch, k)

    def rest_step_at(self, tick, k):
        speed, count = self.rests[k]
        step = round((tick - self.time_at(k)) / speed)
        return max(0, min(count - 1, step))

    def _gap_at_pixel(self, x):
        return self.gap_at((x - 1) * 120 / self.pitch) if self.beats else 0

    def clip_at(self, x):
        k = bisect_right(self.edges, max(0, x - 1)) - 1
        return k if k < len(self.clips) else None

    def preferred_size(self):
        end = self.edges[-1]
        if self.gap:
            end = max(end, round(self.cursor_time(len(self.clips)) * self.pitch / 120))
        return end + 16, self.height

    def focus_rect(self):
        if self.selection:
            start, end = self.selection
            if self.rest_step is not None and start in self.rests:
                x = round(self.cursor_time(start) * self.pitch / 120)
                x = max(self.edges[start], min(self.edges[start + 1] - 1, x))
                return x + 1, 2, 1, self.height - 4
            x = self.edges[start]
            return x + 1, 2, max(1, self.edges[end + 1] - x), self.height - 4
        if self.caret is None:
            return super().focus_rect()
        x = self.edges[self.caret]
        if self.gap:
            x = round(self.cursor_time(self.caret) * self.pitch / 120)
        return x + 1, 2, 5, self.height - 4

    def item_at(self, x, y):
        return self.clip_at(_timeline_x(self.timeline, x))

    def hint_at(self, x, y):
        x = _timeline_x(self.timeline, x)
        k = self.clip_at(x)
        if k is None:
            gap = self._gap_at_pixel(x)
            if gap:
                return f"INSERT HERE WITH {gap} REST STEPS (ONE EXTRA SOUND)"
            if not self.clips:
                return (
                    "INSERT AT 0:00. CHOOSE A BAR GRID TO LEAVE A REST FIRST"
                    if not self.beats
                    else "CLICK TO START AT THE BEGINNING OF THIS CHANNEL"
                )
            if not self.beats:
                return "APPEND TO THIS CHANNEL. CHOOSE A BAR GRID TO ADD A REST"
            return "CLICK AFTER THE LAST CLIP TO PUT THE CURSOR AT THE END"
        sound, ticks = self.clips[k]
        duration = duration_label(ticks)
        if self.extend:
            action = (
                "EXTEND THE SELECTION"
                if self.caret is not None
                else "START A SELECTION"
            )
            return f"SOUND {sound:02d}  {duration}: CLICK TO {action}"
        if k in self.rests:
            return f"REST: PLACE AT STEP {self.rest_at(x, k)} OR DOUBLE-CLICK TO OPEN"
        return (
            f"SOUND {sound:02d}  {duration}: DOUBLE-CLICK TO OPEN, "
            "DRAG OR SHIFT+CLICK TO SELECT"
        )

    # Event handlers

    # Drag from the selected clip to extend on touch screens. A swipe
    # elsewhere can still become a pan and restore the previous mark.
    @property
    def yields_to_pan(self):
        return not self._drag or not self._drag.data["selected"]

    def on_pointer_down(self, e):
        if self._drag is not None:
            return True
        self.dispatch("begin", e.pointer)
        self._drag = e.pointer
        x = _timeline_x(self.timeline, e.x)
        k = self.clip_at(x)
        e.pointer.data["selected"] = self.selection == (k, k)
        self.rest_step = None
        self.gap = self._gap_at_pixel(x) if k is None else 0
        if k is None:
            self.selection, self.caret = None, len(self.clips)
        else:
            if not (e.shift or self.extend) or self.caret is None:
                self.caret = k
            elif not self.selection:
                e.pointer.data["boundary"] = self.caret
            self._select_clip(k)
            if k in self.rests and not (e.shift or self.extend):
                self.rest_step = self.rest_at(x, k)
        return True

    def _select(self, scroll=False):
        x, _ = self.timeline.drag_position(self._drag, scroll=scroll, horizontal=True)
        x = _timeline_x(self.timeline, x)
        k = self.clip_at(x)
        if k is None:
            k = len(self.clips) - 1
        self._select_clip(k)

    def _select_clip(self, k):
        if "boundary" in self._drag.data:
            boundary = self._drag.data["boundary"]
            self.caret = boundary - 1 if k < boundary else boundary
        self.selection = min(self.caret, k), max(self.caret, k)

    def on_pointer_move(self, e):
        if self._drag is e.pointer and self.selection:
            self._select()
        return True

    def on_update(self):
        if self._drag is not None and self.selection:
            self._select(scroll=True)

    def finish_drag(self):
        active = self._drag is not None
        self._drag = None
        return active

    def on_pointer_up(self, e):
        if self._drag is e.pointer:
            self.on_pointer_move(e)
            self.finish_drag()
            if not self.selection:
                x, y, width, height = self.focus_rect()
                self.timeline.viewport.reveal(x - 1, self.y + y, width + 2, height)
            if (
                e.double_click
                and not (e.shift or self.extend)
                and e.pointer.data["selected"]
            ):
                k = self.item_at(e.x, e.y)
                if self.selection == (k, k):
                    x = _timeline_x(self.timeline, e.x)
                    self.dispatch("open", k, self.offset_at(x, k))
        return True

    def on_pointer_cancel(self, e):
        if self._drag is e.pointer:
            self.finish_drag()
            self.timeline.restore_drag_scroll(e.pointer)
            self.dispatch("cancel", e.pointer)
        return True

    # Drawing

    def _clip_box(self, k):
        x, w = self.edges[k], self.edges[k + 1] - self.edges[k]
        # Keep a separator whenever a pixel remains for the sound.
        # Rounding the two ends can add a pixel to some repeats.
        # Only count the guaranteed width when choosing details.
        gap = int(w > 1)
        duration = self.clips[k][1]
        pixels = (duration if isfinite(duration) else 120) * self.pitch / 120
        box = x + 1 + gap, 3, max(1, w - gap), self.height - 6
        return box, max(1, int(pixels) - 1)

    def _is_selected(self, k):
        return bool(self.selection) and self.selection[0] <= k <= self.selection[1]

    def _paint_clip(self, g, k, playing=False):
        box, min_width = self._clip_box(k)
        self.paint(
            g,
            self.clips[k],
            *box,
            self._is_selected(k),
            min_width=min_width,
            playing=playing,
        )

    def on_draw(self, g):
        theme = self.theme
        h = self.height - 2
        cx, _, cw, _ = g.clip_rect
        left = cx - g.origin[0]
        right = left + cw
        g.frame(left, 0, cw, self.height, theme.ink, theme.face)
        g.clip(left + 1, 1, cw - 2, h)
        # The first span and the ruler start just inside the frame.
        start = max(0, left - 2)
        stop = min(right, self.width - 1) - 1
        if self.beats:
            step, groups = self.beats
            pixels = step * self.pitch
            for x, major in bar_lines(start, stop, pixels, groups):
                if pixels * groups[1 if major else 0] >= 8:
                    g.vline(x + 1, 1, 2, theme.secondary if major else theme.muted)
            for x, _ in numbered_bars(start, stop, pixels * groups[1]):
                if start < x < stop:
                    g.vline(x + 1, 1, h, theme.secondary)
        else:
            for x in grid_lines(start, stop, TIME_SPACING):
                g.vline(x + 1, 1, h, theme.muted)

        selection = self.selection
        for k, x, w in self.spans(start):
            if x + 2 >= right:
                break
            if x + w < left:
                continue
            if w or self._is_selected(k):
                self._paint_clip(g, k)
        playhead_x = self.playhead_x()
        if playhead_x is not None:
            # Clips share a separator, so outline this one over its neighbors.
            self._paint_clip(g, self.playhead[0], playing=True)

        if selection:
            first, last = selection
            if self.rest_step is not None and first in self.rests:
                x = self.focus_rect()[0]
                # Leave the sound number clear even when the cursor is at step zero.
                g.vline(x, 11, max(1, h - 11), theme.selection)
            elif self.edges[first] == self.edges[last + 1]:
                # Several clips can share a pixel. Keep the selected one
                # visible even when the next clip paints over that pixel.
                g.vline(self.edges[first] + 1, 2, h - 2, theme.accent)
        caret = None
        if not selection and self.insert_target:
            caret = (
                self.focus_rect()[0] if self.caret is not None else self.edges[-1] + 1
            )
        if self.loop_end and 0 < self.times[-1] < self.loop_end:
            x = self.edges[-1] + 1
            g.vline(x, 2, h - 2, theme.secondary)
            label = x + 3
            if caret is not None and x < caret <= label + theme.text_width("LOOP"):
                label = caret + 3
            if label + theme.text_width("LOOP") < right:
                draw_time_label(
                    g,
                    label,
                    (self.height - theme.text_height) // 2,
                    "LOOP",
                    theme.secondary,
                )
        if caret is not None:
            draw_caret(g, caret, 2, h - 2)
        if playhead_x is not None:
            k, seconds = self.playhead
            box, min_width = self._clip_box(k)
            selected = self._is_selected(k)
            x, y, w, h = box
            # A light line stands out from the notes, number and outline of a
            # filled clip. A clip too short for one is marked by its fill.
            filled = selected or theme.active != theme.face
            if not filled or x < playhead_x < x + w - 1:
                color = theme.face if filled else theme.ink
                g.vline(playhead_x, y + 1, h - 2, color)
            self.paint_note(
                g, self.clips[k], *box, selected, seconds, min_width=min_width
            )


class SoundUsageKey(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def preferred_size(self):
        return self.theme.text_width("USED") + 6, self.theme.control_height

    def on_draw(self, g):
        g.rect(0, (self.height - 3) // 2, 3, 3, self.theme.accent)
        g.text(
            6, (self.height - self.theme.text_height) // 2, "USED", self.theme.secondary
        )


class ListenButton(HoldButton):
    # Variables:
    #   pressed
    #
    # Events:
    #   listen (index or None)

    events = ("listen",)
    focusable = False

    def __init__(self, shelf):
        super().__init__(
            "DRAG TO LISTEN",
            width=63,
            hint="DRAG FROM HERE OVER SOUNDS. RELEASE TO STOP",
        )
        self.shelf = shelf
        self.pointer = None
        self.index = None

    def on_pointer_down(self, e):
        if self.enabled and not self.pointer:
            self.pointer = e.pointer
            self.pressed = True
            self.on_pointer_move(e)
        return True

    def on_pointer_move(self, e):
        if self.pointer is e.pointer:
            local = e.at(self.shelf)
            index = self.shelf.cell_at(local.x, local.y)
            view = e.at(self.shelf.parent)
            if not self.shelf.parent.contains(view.x, view.y):
                index = None
            if self.index != index:
                self.index = index
                self.dispatch("listen", index)
        return True

    def stop(self):
        self.pointer = None
        self.pressed = False
        if self.index is not None:
            self.index = None
            self.dispatch("listen", None)

    def on_pointer_up(self, e):
        if self.pointer is e.pointer:
            self.stop()
        return True

    def on_pointer_cancel(self, e):
        return self.on_pointer_up(e)

    def drag_hint(self, pointer):
        if self.index is None:
            return self.hint
        detail = (
            "RELEASE TO STOP"
            if self.shelf.sound(self.index).total_sec() != 0
            else "NO NOTES TO PLAY"
        )
        return f"SOUND {self.index:02d}   {detail}"


# A song can refer to an empty slot. The border shows whether the slot
# contains data and a separate mark shows use in music.
class SoundShelf(CellGrid):
    # Variables:
    #   current
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    current = Property(None)
    mouse_buttons = (pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT)
    COLUMNS, CELL_WIDTH, CELL_HEIGHT = 16, 28, 12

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
        self.lit = ()  # Sounds being played
        self.listen = ListenButton(self)

    def on_pointer_down(self, e):
        if e.device == "mouse" and e.button == pyxel.MOUSE_BUTTON_RIGHT:
            return self.listen.on_pointer_down(e)
        return super().on_pointer_down(e)

    def on_pointer_move(self, e):
        if self.listen.pointer is e.pointer:
            return self.listen.on_pointer_move(e)
        return super().on_pointer_move(e)

    def on_pointer_up(self, e):
        if self.listen.pointer is e.pointer:
            return self.listen.on_pointer_up(e)
        return super().on_pointer_up(e)

    def on_pointer_cancel(self, e):
        if self.listen.pointer is e.pointer:
            return self.listen.on_pointer_cancel(e)
        return super().on_pointer_cancel(e)

    def drag_hint(self, pointer):
        return self.listen.drag_hint(pointer) if self.listen.pointer is pointer else ""

    def first_choice(self):
        return self.current or 0

    def on_draw(self, g):
        self._used = self.used()
        super().on_draw(g)

    def _paint_card(self, g, k, x, y, w, h, state):
        theme = self.theme
        w, h = w - 1, h - 1
        sound = self.sound(k)
        filled = has_sound(sound)
        current = state.enabled and k == self.current
        ink = theme.ink if state.enabled else theme.muted
        listening = self.listen.pointer and self.listen.index == k
        hot = listening if self.listen.pointer else state.hot
        face = theme.selection if hot else theme.face
        if current:
            face = theme.ink
        elif k in self.lit or listening and filled:
            face = theme.active
        border = ink if filled or current or hot else theme.muted
        g.frame(x, y, w, h, border, face)
        label = f"{k:02d}"
        g.text(x + 2, y + 3, label, theme.face if current else ink)
        mark = x + 3 + theme.text_width(label)
        if k in self._used:
            g.rect(mark, y + 4, 3, 3, theme.face if current else theme.accent)
        left = mark + 4
        width = x + w - 2 - left
        if sound.notes:
            self.shape(g, k, left, y + 3, width, 5, theme.face if current else None)
        elif filled:
            # A sound can contain MML, PCM or attributes without notes.
            center = left + width // 2
            for dx in (-2, 0, 2):
                g.pset(
                    center + dx, y + h // 2, theme.face if current else theme.secondary
                )


def is_black(note):
    return note % 12 in BLACK_KEYS
