import pyxel

from .. import sample
from ..parts.audio import KEYBOARD_WIDTH, NoteRoll, OctaveBar, PianoKeys, Ruler, StepRow
from ..parts.chrome import Transport, icon_button
from ..parts.icons import ICONS
from ..ui import (
    Button,
    Column,
    DropDown,
    Fill,
    Gap,
    Label,
    Panel,
    Row,
    ScrollBar,
    ScrollView,
    ToolGroup,
    sync,
)
from ..ui.controls import ENTER_KEYS
from .common import THEME, listen_channel, number, sounds_panel, spacer, sub_label
from .editing import EditingScreen

ZOOM_PITCH = {"1X": 4, "2X": 8, "4X": 16}  # Pixels per step
ROW_HEIGHT = 4  # Pixels per note in the roll
KEYS_LEFT = 3 + 1  # The octave bar, then a pixel of air
ROLL_LEFT = KEYS_LEFT + KEYBOARD_WIDTH + 2

# Two octaves of piano on the computer keyboard, from C of the first octave of
# the octave bar: the bottom row and the row of letters above, as in the Editor
NOTE_KEYS = (
    pyxel.KEY_Z,
    pyxel.KEY_S,
    pyxel.KEY_X,
    pyxel.KEY_D,
    pyxel.KEY_C,
    pyxel.KEY_V,
    pyxel.KEY_G,
    pyxel.KEY_B,
    pyxel.KEY_H,
    pyxel.KEY_N,
    pyxel.KEY_J,
    pyxel.KEY_M,
    pyxel.KEY_Q,
    pyxel.KEY_2,
    pyxel.KEY_W,
    pyxel.KEY_3,
    pyxel.KEY_E,
    pyxel.KEY_R,
    pyxel.KEY_5,
    pyxel.KEY_T,
    pyxel.KEY_6,
    pyxel.KEY_Y,
    pyxel.KEY_7,
    pyxel.KEY_U,
)
STEP_KEYS = (pyxel.KEY_LEFT, pyxel.KEY_RIGHT, pyxel.KEY_UP, pyxel.KEY_DOWN)

EFFECT_NAMES = {
    0: "NONE",
    1: "SLIDE",
    2: "VIBRATO",
    3: "FADEOUT",
    4: "HALF-FADEOUT",
    5: "QUARTER-FADEOUT",
}
EFFECT_HINTS = (
    "NO EFFECT",
    "GLIDE FROM THE PREVIOUS PITCH",
    "WAVER ABOVE AND BELOW THE PITCH",
    "FADE OUT OVER THE WHOLE NOTE",
    "FADE OUT OVER THE LAST HALF",
    "FADE OUT OVER THE LAST QUARTER",
)


class SoundScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, *, initial=0, **kw):
        super().__init__(app, **kw)
        self.index = number(
            min(initial, len(pyxel.sounds) - 1), len(pyxel.sounds) - 1, "SOUND NUMBER"
        )
        self.speed = number(30, 99, "SPEED: 1/120 S PER STEP (1-99)")
        self.speed.min = 1
        self.speed.bind(
            commit=lambda *_: self.apply_edit(
                (self.index.value, "speed"), self.sound().speed, self.speed.value
            )
        )
        self._clipboard = None
        self._column = None
        self.length = sub_label()
        self.transport = Transport()
        self.transport.bind(act=lambda _, name: self.act(name))
        self.playing = self.looping = False
        self.audition_channel = None
        self.held_keys = []  # Piano keys in the order pressed

        self.zoom = DropDown(
            list(ZOOM_PITCH), value="2X", hint="TIME ZOOM (DOES NOT CHANGE THE SPEED)"
        )

        self.preview_tone = 0
        self.roll = NoteRoll(
            lambda: self.sound().notes, self.timeline_length, row=ROW_HEIGHT
        )
        roll_view = ScrollView(
            self.roll,
            bars="v",
            grow=1,
            align_self="stretch",
            framed=False,
            fit="xy",
            unit=(8, ROW_HEIGHT),
        )
        self.roll_view = roll_view
        self._unfolded_center = 0

        self.keys = PianoKeys(
            0,
            59,
            key_length=ROW_HEIGHT,
            hold=True,
            hint="{note}: HOLD TO LISTEN, ENTER WRITES IT",
        )
        self.keys.bind(held=self.__on_piano_key)
        sync(roll_view, "scroll_y", self.keys, "scroll_y")
        octave = OctaveBar(59, key_length=ROW_HEIGHT)
        octave.hint = lambda: (
            f"KEYBOARD OCTAVES {octave.first}-{octave.first + 1}: "
            "CLICK OR PAGE UP/DOWN TO MOVE"
        )
        sync(roll_view, "scroll_y", octave, "scroll_y")
        self.octave = octave
        octave.bind(first=self.__on_octave_change)

        ruler = Ruler(str, end=self.step_count, grow=1)
        self.rows = {
            "tone": StepRow(
                lambda: self.sound().tones, "TSPN", sample.TONE_NAMES, grow=1
            ),
            "volume": StepRow(
                lambda: self.sound().volumes,
                "01234567",
                {i: str(i) for i in range(8)},
                grow=1,
            ),
            "effect": StepRow(
                lambda: self.sound().effects, "NSVFHQ", EFFECT_NAMES, grow=1
            ),
        }
        self.fields = {"note": self.roll, **self.rows}
        for part in (ruler, *self.rows.values()):
            sync(roll_view, "scroll_x", part, "scroll_x")

        def set_zoom(_, z):
            old, pitch = self.roll.pitch, ZOOM_PITCH[z]
            for part in (self.roll, ruler, *self.rows.values()):
                part.pitch = pitch
            roll_view.unit = (pitch, self.roll.row)
            # Keep the marked step in place, or the first step if unmarked.
            first = roll_view.scroll_x // old
            mark = self.marked_part()
            if mark:
                a, b = mark.selection or (mark.caret, mark.caret)
                shown = max(1, roll_view.view_width // pitch)
                if b - a >= shown:
                    a = b = b if mark.caret == b + 1 else a
                first = max(b + 1 - shown, min(a, a - round((a - first) * old / pitch)))
            roll_view.scroll_to(first * pitch, roll_view.scroll_y)

        self.zoom.bind(value=set_zoom)
        for part in self.fields.values():
            part.bind(caret=self.__on_mark_change)
            part.bind(selection=self.__on_mark_change)
        self.roll.bind(write=lambda _, step, note: self.write(step, note))
        self.roll.bind(preview=self.__on_note_preview)
        self.roll.bind(
            inspect=lambda _, step: self.show_message(self.describe_note(step))
        )

        # One time axis for the ruler, roll, and all three attribute rows.
        def time_row(part, label=""):
            return Row(
                Label(label, width=ROLL_LEFT, height=THEME.text_height)
                if label
                else Gap(ROLL_LEFT),
                part,
                spacer(width=THEME.scroll_gap + THEME.track),
                gap=0,
                align="center",
            )

        body = Column(
            time_row(ruler),
            Gap(2),
            Row(octave, Gap(1), self.keys, Gap(2), roll_view, align="stretch", grow=1),
            Gap(2),
            Column(
                *(time_row(row, name.upper()) for name, row in self.rows.items()),
                gap=1,
            ),
            Gap(THEME.scroll_gap),
            time_row(ScrollBar(roll_view, vertical=False, grow=1)),
        )

        tools = ToolGroup(
            [
                ("select", ICONS["select"], "SELECT STEPS, OR SHIFT-DRAG"),
                ("pencil", ICONS["pencil"], "WRITE NOTES"),
            ],
            value="pencil",
            vertical=False,
        )
        sync(tools, "value", self.roll, "tool")
        self.readout = sub_label()
        self.entry = {"note": Row(tools, Gap(), self.readout)}
        self.prompts = {}
        for name, row in self.rows.items():
            row.bind(reveal=lambda _, step: self.reveal_step(step))
            self.entry[name] = self._input_buttons(name, row)

        actions = [
            icon_button("copy", "COPY (CTRL+C)"),
            icon_button("cut", "CUT (CTRL+X)"),
            icon_button("paste", "PASTE (CTRL+V)"),
            Gap(),
            icon_button("down", "DOWN ONE (CTRL+D), HOLD TO REPEAT", repeat=True),
            icon_button("up", "UP ONE (CTRL+U), HOLD TO REPEAT", repeat=True),
        ]
        for button, action in zip(
            actions, ("copy", "cut", "paste", None, "down", "up")
        ):
            if action:
                button.bind(click=lambda _, action=action: self.edit_steps(action))
        self.paste = actions[2]
        self.paste.enabled = False
        self.selection_actions = [actions[0], actions[1], actions[4], actions[5]]

        footer = [*self.entry.values(), Fill(), *actions]
        panel = Panel(
            "SOUND",
            body,
            header=[
                self.index,
                Gap(),
                Label("SPEED"),
                self.speed,
                Gap(4),
                self.length,
                Fill(),
                self.zoom,
                Gap(),
                self.transport,
            ],
            footer=footer,
            grow=1,
        )

        self.shelf = sounds_panel(
            "",
            lambda k: (
                f"SOUND {k:02d}: CLICK TO OPEN"
                + ("  (EMPTY)" if not sample.has_sound(pyxel.sounds[k]) else "")
            ),
        )
        self.shelf.shelf.bind(activate=lambda _, k: setattr(self.index, "value", k))
        self.add_child(Column(panel, self.shelf))

        self.index.bind(value=lambda *_: self.refresh_bank())
        self.bind(visible=self.__on_visible_change)
        self.refresh_bank()

    def arrange(self):
        view = self.roll_view
        old_height = view.view_height
        # With the shelf folded, 60 pitches and the rest row fit at 3 px each.
        row = 3 if self.shelf.folded else ROW_HEIGHT
        if row != self.roll.row:
            if self.shelf.folded:
                self._unfolded_center = (
                    view.scroll_y + old_height // 2
                ) / self.roll.row
            self.roll.row = self.keys.key_length = self.octave.key_length = row
            view.unit = (self.roll.pitch, row)
        super().arrange()
        # Only pitches have keys. Leave out the rest row and scrollbar.
        for strip in (self.keys, self.octave):
            strip.y = view.y + 1
            strip.height = max(0, view.view_height - row - 2)
        if self._opening_note is not None and view.view_width and view.view_height:
            step, note = self._opening_note
            x = step * self.roll.pitch
            left = (
                0
                if x + self.roll.pitch <= view.view_width
                else x - view.view_width // 4
            )
            y = (self.roll.top - note) * self.roll.row
            view.scroll_to(left, y - view.view_height // 2)
            if self.shelf.folded:
                self._unfolded_center = self.roll.top - note
            self._opening_note = None
        elif view.view_height < old_height:
            # Reopening the shelf can cover the pitch at the editing position.
            view.scroll_to(
                view.scroll_x,
                round(self._unfolded_center * row) - view.view_height // 2,
            )
            note = self.held_note()
            step = self.roll.caret
            if note is None and step is not None and self.step_count():
                note = self.sound().notes[min(step, self.step_count() - 1)]
            if note is not None and 0 <= note <= self.roll.top:
                self.reveal_pitch(note)

    # Public methods

    def sound(self):
        return pyxel.sounds[self.index.value]

    def step_count(self):
        return len(self.sound().notes)

    def timeline_length(self):
        return max(len(part.values()) for part in self.fields.values())

    def cancel_gesture(self):
        for part in self.fields.values():
            part.cancel_drag()

    def write(self, step, note):
        notes = list(self.roll.values())
        if step >= len(notes):
            notes.extend([-1] * (step + 1 - len(notes)))
        notes[step] = note
        self._edit("note", notes, step)

    # Inserting replaces a selection or pushes the following values right.
    # Nothing in the other three sequences moves with it.
    def insert(self, value):
        name = self.active_field()
        self._insert_values(name, [value])
        if name == "note" and value >= 0:
            self.reveal_pitch(value)

    def edit_steps(self, action):
        name = self.active_field()
        part = self.fields[name]
        values = list(part.values())
        if action == "paste":
            if self._clipboard and self._clipboard[0] == name:
                self._insert_values(name, self._clipboard[1])
            return
        if action == "all":
            if values:
                part.selection = (0, len(values) - 1)
                part.caret = 0
                self.reveal_step(0)
            return
        if part.selection:
            a, b = part.selection
        elif part.caret is not None:
            a = b = part.caret - (action == "backspace")
        else:
            return
        if not 0 <= a <= b < len(values):
            return

        if action in ("copy", "cut"):
            self._clipboard = name, values[a : b + 1]
            if action == "copy":
                return
        if action in ("cut", "delete", "backspace"):
            del values[a : b + 1]
            self._edit(name, values, a)
        elif action in ("up", "down"):
            limit = self.roll.top if part is self.roll else len(part.symbols) - 1
            delta = 1 if action == "up" else -1
            for i in range(a, b + 1):
                if 0 <= values[i] <= limit and 0 <= values[i] + delta <= limit:
                    values[i] += delta
            self._edit(name, values, part.caret, part.selection)

    def _insert_values(self, name, inserted):
        part = self.fields[name]
        values = list(part.values())
        if part.selection:
            start, last = part.selection
            end = last + 1
        else:
            start = end = (
                len(values) if part.caret is None else min(part.caret, len(values))
            )
        values[start:end] = inserted
        self._edit(name, values, start + len(inserted))
        part.request_focus()

    def _edit(self, name, values, caret, selection=None):
        part = self.fields[name]
        before = tuple(part.values())
        after = tuple(values)
        if before == after:
            self._place(part, caret, selection)
            return
        self.apply_edit(
            (self.index.value, name),
            (before, part.caret, part.selection),
            (after, caret, selection),
        )

    def _place(self, part, caret, selection):
        self._column = None
        if caret is not None:
            caret = min(caret, len(part.values()))
        part.selection = selection
        part.caret = caret
        if caret is not None:
            self.reveal_step(caret)
        elif selection:
            self.reveal_step(selection[0])

    def restore_edit(self, target, state):
        bank, name = target
        self.index.value = bank
        if name == "speed":
            self.sound().speed = state
        else:
            part = self.fields[name]
            values, caret, selection = state
            part.values()[:] = values
            self._opening_note = None
            self._place(part, caret, selection)
        self._refresh_length()

    def shortcut(self, e):
        action = self.transport.key_action(e, self.playing)
        if action:
            if not e.repeat:
                self.act(action)
            return True
        if not e.control and not e.alt and e.key == pyxel.KEY_ESCAPE:
            self.cancel_gesture()
            return True
        if not e.control and not e.alt and self.keyboard(e):
            return True
        if not e.alt:
            action = (
                {
                    pyxel.KEY_A: "all",
                    pyxel.KEY_C: "copy",
                    pyxel.KEY_X: "cut",
                    pyxel.KEY_V: "paste",
                    pyxel.KEY_U: "up",
                    pyxel.KEY_D: "down",
                }.get(e.key)
                if e.control
                else None
            )
            if action:
                self.edit_steps(action)
                return True
        return super().shortcut(e)

    # Enter writes a held note even while a button has the focus
    def takes_key(self, e):
        return (
            e.key in ENTER_KEYS
            and not e.shift
            and not e.control
            and not e.alt
            and self.marked_part() in (None, self.roll)
            and self.held_note() is not None
        )

    def release_key(self, e):
        if e.key in self.held_keys:
            self.held_keys.remove(e.key)
            self.listen_held()

    # Only the note row plays the piano. A key held while changing rows
    # must not start writing the same key into the next row.
    def keyboard(self, e):
        part = self.marked_part() or self.roll
        if e.key in STEP_KEYS:
            self.move_mark(e.key, e.shift)
        elif e.key in (pyxel.KEY_PAGEUP, pyxel.KEY_PAGEDOWN):
            step = 1 if e.key == pyxel.KEY_PAGEUP else -1
            self.octave.first = max(0, min(3, self.octave.first + step))
        elif e.key in (pyxel.KEY_BACKSPACE, pyxel.KEY_DELETE):
            self.edit_steps("backspace" if e.key == pyxel.KEY_BACKSPACE else "delete")
        elif e.shift:
            return False
        elif part is not self.roll:
            if e.key not in part.keys:
                return False
            if not e.repeat:
                self.insert(part.keys.index(e.key))
        elif e.key == pyxel.KEY_1:
            if not e.repeat and pyxel.tones:
                self.preview_tone = (self.preview_tone + 1) % min(4, len(pyxel.tones))
                self.show_message(
                    f"PREVIEW ONLY: {sample.TONE_NAMES[self.preview_tone]}"
                )
                self.listen_held()
        elif e.key in NOTE_KEYS or e.key == pyxel.KEY_A:
            if not e.repeat and e.key not in self.held_keys:
                self.held_keys.append(e.key)
                self.listen_held()
        elif e.key in ENTER_KEYS and self.held_note() is not None:
            self.insert(self.held_note())
        else:
            return False
        return True

    # The key held on the piano takes precedence over the computer keyboard.
    def held_note(self):
        if self.keys.held is not None or not self.held_keys:
            return self.keys.held
        key = self.held_keys[-1]
        if key == pyxel.KEY_A:
            return -1
        return self.octave.first * 12 + NOTE_KEYS.index(key)

    def listen_held(self):
        note = self.held_note()
        if note is not None and note >= 0 and self.keys.held is None:
            self.reveal_pitch(note)
        self.listen(note if note is not None and note >= 0 else None)

    # The roll or attribute row with the caret or selection, or None
    def marked_part(self):
        part = self.fields[self.active_field()]
        return part if part.caret is not None or part.selection else None

    def active_field(self):
        for name, row in self.rows.items():
            if row.selection or row.caret is not None:
                return name
        return "note"

    # Arrows move the caret along the steps and between the roll and the rows;
    # with Shift, left and right extend the selection
    def move_mark(self, key, extend):
        parts = list(self.fields.values())
        part = self.marked_part() or self.roll
        count = len(part.values())
        selection, caret = part.selection, part.caret
        if key in (pyxel.KEY_UP, pyxel.KEY_DOWN):
            k = parts.index(part) + (1 if key == pyxel.KEY_DOWN else -1)
            if 0 <= k < len(parts):
                self.move_to_row(parts[k])
            return
        self._column = None
        delta = 1 if key == pyxel.KEY_RIGHT else -1
        if extend and count:
            if selection:
                anchor, head = selection[0], selection[1] + 1
                if caret == anchor:
                    anchor, head = head, anchor
            else:
                anchor = head = min(caret or 0, count)
            head = max(0, min(count, head + delta))
            part.selection = (
                (min(anchor, head), max(anchor, head) - 1) if anchor != head else None
            )
            part.caret = head
            self.reveal_step(head)
            return
        if selection:
            step = selection[1] + 1 if delta > 0 else selection[0]
        else:
            step = 0 if caret is None else caret + delta
        part.selection = None
        part.caret = max(0, min(count, step))
        self.reveal_step(part.caret)

    def move_to_row(self, other):
        part = self.marked_part() or self.roll
        # Passing a short row must not lose the column on a longer one.
        step = self._column
        if step is None:
            step = part.selection[0] if part.selection else part.caret or 0
        self._place(other, step, None)
        self._column = step
        other.request_focus()

    # Scroll the roll and the rows to show the place before step
    def reveal_step(self, step):
        view, pitch = self.roll_view, self.roll.pitch
        shown = max(1, view.view_width // pitch)
        first = max(step + 1 - shown, min(step, view.scroll_x // pitch))
        view.scroll_to(first * pitch, view.scroll_y)

    def reveal_pitch(self, note):
        view, row = self.roll_view, self.roll.row
        # The bottom row is reserved for rests, even when scrolled.
        shown = max(1, (view.view_height - 2) // row - 1)
        y = self.roll.top - note
        first = view.scroll_y // row
        if not first <= y < first + shown:
            view.scroll_to(view.scroll_x, (y - shown // 2) * row)

    # The preview instrument never changes the edited sound.
    def listen(self, note, *, loop=True):
        self.keys.lit = note
        if note is None:
            if self.audition_channel is not None:
                if self.audition_channel < len(pyxel.channels):
                    pyxel.stop(self.audition_channel)
                self.audition_channel = None
            return
        channel = listen_channel()
        if channel < 0 or not pyxel.tones:
            self.show_message("AUDITION NEEDS A CHANNEL AND A TONE")
            return
        if channel == 0 and self.playing:
            self.show_message("STOP PLAYBACK TO AUDITION ON THIS CHANNEL")
            return
        sound = pyxel.Sound()
        sound.set(sample.note_name(note), str(self.preview_tone), "3", "n", 30)
        pyxel.play(channel, sound, loop=loop)
        self.audition_channel = channel

    # Only the readout follows playback through a shorter, repeating pattern.
    def describe_note(self, step):
        sound = self.sound()
        tone = step_value(sound.tones, step, 0)
        volume = step_value(sound.volumes, step, 7)
        effect = step_value(sound.effects, step, 0)
        return (
            f"STEP {step}  {sample.note_name(sound.notes[step])}    "
            f"TONE {sample.TONE_NAMES.get(tone, tone)}    VOLUME {volume}    "
            f"EFFECT {EFFECT_NAMES.get(effect, effect)}"
        )

    def act(self, name):
        if name in ("play", "playcur"):
            if not pyxel.channels:
                self.show_message("NO PLAYBACK CHANNELS")
                return
            if self.audition_channel == 0:
                self.listen(None)
            step = 0
            if name == "playcur":
                for part in self.fields.values():
                    if part.selection or part.caret is not None:
                        step = part.selection[0] if part.selection else part.caret
                        break
            try:
                pyxel.play(
                    0,
                    self.index.value,
                    sec=step * self.sound().speed / 120,
                    loop=self.looping,
                )
            except ValueError as err:
                self.show_message(str(err).upper())
                return
            self.playing = True
        elif name == "stop":
            if pyxel.channels:
                pyxel.stop(0)
            self.playing = False
        elif name == "loop":
            self.looping = not self.looping
        self.transport.show(playing=self.playing, looping=self.looping)

    def view_fields(self):
        return (self.index,)

    def status(self):
        text = f"SOUND {self.index.value}  "
        name = self.active_field()
        if name != "note":
            row = self.rows[name]
            if row.selection:
                mark = f"STEPS {row.selection[0]}-{row.selection[1]}  {name.upper()}"
            else:
                values = row.values()
                if row.caret == len(values):
                    mark = f"APPEND {name.upper()}"
                else:
                    value = values[row.caret]
                    mark = f"STEP {row.caret}  {name.upper()} {row.names.get(value, value)}"
            return f"{text}{mark}  KEYS {row.symbols}  BS/DEL TO REMOVE"
        sel = self.roll.selection
        note = self.held_note()
        if note is not None:
            if sel:
                action = f"REPLACE STEPS {sel[0]}-{sel[1]}"
            else:
                step = self.roll.caret
                action = f"INSERT AT STEP {self.step_count() if step is None else step}"
            return f"{text}{sample.note_name(note)}  ENTER TO {action}"
        if sel:
            a, b = sel
            notes = [n for n in self.sound().notes[a : b + 1] if n >= 0]
            text += f"NOTES {a}-{b} SELECTED"
            if notes:
                text += (
                    f"   {sample.note_name(min(notes))}-{sample.note_name(max(notes))}"
                )
            return text
        first = self.octave.first
        return (
            text
            + f"HOLD Z/S/X.. Q/2/W.. A(REST) + ENTER  OCT {first}-{first + 1}  1: PREVIEW TONE"
        )

    # Helpers

    def _input_buttons(self, name, row):
        buttons = []
        for value, key in enumerate(row.symbols):
            label = row.names[value]
            hint = f"{key}: {label}"
            if name == "volume":
                hint = {0: "0: SILENT", 7: "7: MAX VOLUME"}.get(
                    value, f"VOLUME {value}"
                )
            elif name == "effect":
                label = {4: "HALF FADE", 5: "QTR FADE"}.get(value, label)
                hint = f"{key}: {EFFECT_HINTS[value]}"
            icon = None if name == "volume" else ICONS[f"{name}{value}"]
            button = Button(
                label,
                icon=icon,
                width=THEME.wide_width if name == "volume" else 53,
                hint=hint,
            )
            button.bind(click=lambda _, value=value: self._insert_values(name, [value]))
            buttons.append(button)
        self.prompts[name] = Label("INSERT", width=27)
        return Row(self.prompts[name], *buttons, visible=False)

    def _refresh_length(self):
        sound = self.sound()
        n = len(sound.notes)
        self.speed.value = sound.speed
        unit = "STEP" if n == 1 else "STEPS"
        self.length.text = f"{n} {unit}  {sample.duration_label(sound)}"

    def refresh_usage(self):
        used = sample.used_sounds()
        self.shelf.caption.text = f"{len(used)} USED IN MUSIC"

    def refresh_bank(self):
        self.cancel_gesture()
        self.held_keys.clear()
        self.keys.release()
        self.listen(None)
        if self.playing:
            self.act("stop")
        self._refresh_length()
        self.shelf.shelf.current = self.index.value
        self.refresh_usage()
        self._column = None
        for part in self.fields.values():
            part.selection = part.caret = None
        # Place the first pitched note in view once layout knows the roll size.
        self._opening_note = next(
            (
                (step, note)
                for step, note in enumerate(self.sound().notes)
                if 0 <= note <= self.roll.top
            ),
            (0, 36),
        )

    # Event handlers

    def __on_note_preview(self, _, preview):
        if preview is None:
            if self.held_note() is not None:
                self.listen_held()
            else:
                self.keys.lit = None
        else:
            note = preview[1]
            self.listen(note if note >= 0 else None, loop=False)

    def __on_piano_key(self, _, note):
        if note is not None and self.marked_part() not in (None, self.roll):
            self.move_to_row(self.roll)
        self.listen_held()

    def __on_octave_change(self, _, first):
        if self.held_keys:
            self.listen_held()
        else:
            self.reveal_pitch(first * 12 + 12)

    def __on_visible_change(self, _, visible):
        if not visible:
            self.cancel_gesture()
            self.held_keys.clear()
            self.keys.release()
            self.listen(None)

    # One caret or selection at a time across the roll and the attribute rows
    def __on_mark_change(self, owner, mark):
        if mark is None:
            return
        self._column = None
        if owner is not self.roll and self.held_keys:
            self.held_keys.clear()
            self.listen(None)
        for part in self.fields.values():
            if part is not owner:
                part.selection = part.caret = None

    def on_update(self):
        name = self.active_field()
        for field, entry in self.entry.items():
            entry.visible = field == name
        part = self.fields[name]
        if part is not self.roll:
            self.prompts[name].text = "REPLACE" if part.selection else "INSERT"
        has = part.selection is not None or (
            part.caret is not None and part.caret < len(part.values())
        )
        for button in self.selection_actions:
            button.enabled = has
        self.paste.enabled = bool(self._clipboard and self._clipboard[0] == name)

        position = pyxel.play_pos(0) if self.playing and pyxel.channels else None
        # The audio clock can round a seek just below the requested step.
        self.roll.playhead = (
            int((position[1] + 1e-6) * 120 / max(1, self.sound().speed))
            if position
            else None
        )
        if self.playing and position is None:
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)

        if part is self.roll:
            step = self.roll.playhead
            if step is None:
                step = self.roll.hover[0] if self.roll.hover else self.roll.caret
            if step is None and self.roll.selection:
                step = self.roll.selection[0]
            if step is not None and 0 <= step < self.step_count():
                self.readout.text = self.describe_note(step)
            else:
                self.readout.text = "CLICK A ROW TO ENTER TONES, VOLUME OR EFFECTS"


def step_value(values, step, default):
    return values[step % len(values)] if values else default
