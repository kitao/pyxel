from math import isfinite

import pyxel

from ..parts.audio import (
    KEY_LEFT,
    KEYBOARD_WIDTH,
    METERS,
    TICK_SECONDS,
    TONE_NAMES,
    NoteRoll,
    PianoKeys,
    Ruler,
    StepRow,
    duration_label,
    expand,
    in_air,
    note_name,
    seek_seconds,
    step_at,
    step_length,
    ticks,
)
from ..parts.chrome import Transport, clipboard_actions, icon_button
from ..parts.icons import ICONS
from ..resources import DEFAULT_SOUND_SPEED, has_sound
from ..ui import (
    Button,
    Column,
    Dialog,
    DropDown,
    Gap,
    Label,
    Menu,
    Row,
    ScrollBar,
    ScrollView,
    ToolGroup,
    sync,
)
from ..ui.controls import ENTER_KEYS
from .audio_editing import STEP_KEYS, AudioScreen, set_sound_data, sound_data
from .common import (
    THEME,
    invitation,
    listen_channel,
    number,
    spacer,
    speed_field,
    sub_label,
)
from .editing import CLIPBOARD_KEYS

ZOOM_PITCH = {"1X": 4, "2X": 8, "4X": 16}  # Pixels per step
ROW_HEIGHT = 5  # Pixels per note in the roll
ROLL_LEFT = KEYBOARD_WIDTH + THEME.gap
PAST_END = "SELECTION IS PAST THE END OF THIS CLIP"

# Z and Q play the lower and upper C of the two visible octaves.
NOTE_KEY_NAMES = "ZSXDCVGBHNJMQ2W3ER5T6Y7U"
NOTE_KEYS = tuple(getattr(pyxel, "KEY_" + name) for name in NOTE_KEY_NAMES)

STEP_DEFAULTS = {"tone": 0, "volume": 7, "effect": 0}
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


class SoundLength(Label):
    def set_duration(self, steps, duration):
        unit = "STEP" if steps == 1 else "STEPS"
        self.steps = f"{steps} {unit}"
        self.short_steps = f"{steps} ST"
        self.hint = f"{self.steps} {duration_label(duration)}"
        self.clock = duration_label(duration, clock=True)
        self.text = self.hint

    def layout(self):
        # Leave the exact duration in the hint when clip actions need room.
        for text in (
            self.hint,
            f"{self.steps} {self.clock}",
            self.steps,
            self.short_steps,
        ):
            if self.theme.text_width(text) <= self.width:
                self.text = text
                break


class SoundScreen(AudioScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    bank_name = "SOUND"

    def __init__(self, app, *, initial=0, **kw):
        super().__init__(app, **kw)
        self.index = self.bank_number(pyxel.sounds, initial)
        self.speed = speed_field(
            DEFAULT_SOUND_SPEED, "SPEED: TICKS PER STEP (1 TICK = 1/120 S)"
        )
        self.speed.bind(
            commit=lambda *_: self.apply_edit(
                (self.index.value, "speed"), self.sound().speed, self.speed.value
            )
        )
        self._column = None
        self.length = SoundLength(color=THEME.secondary, grow=1)
        self.song = None
        self.in_song = False
        self.entry_mode = DropDown(
            ["INSERT", "REPLACE"],
            width=43,
            hint="INSERT TO EXTEND, REPLACE TO KEEP THE SOUND LENGTH",
        )
        self.copy_button = Button(
            "EDIT COPY",
            hint="EDIT ONLY THIS CLIP. KEEP THE ORIGINAL SOUND (SHIFT+ENTER)",
            visible=False,
        )
        self.copy_button.bind(click=lambda _: self.edit_song_copy())
        self.song_button = Button(
            "IN SONG",
            hint=lambda: self.playback_hint(song=True),
            visible=False,
        )
        self.song_button.bind(click=lambda _: self.act("song"))
        self.transport = Transport(cursor_hint=self.playback_hint)
        self.transport.bind(act=lambda _, name: self.act(name))
        self.playing = self.looping = False
        self.audition_channel = None
        self.held_keys = []  # Piano keys in the order pressed

        self.zoom = DropDown(
            list(ZOOM_PITCH), value="2X", hint="TIME ZOOM (DOES NOT CHANGE THE SPEED)"
        )

        self.preview_tone = 0
        self.roll = NoteRoll(self.sound, self.timeline_length, row=ROW_HEIGHT)
        self.entry_mode.bind(
            value=lambda _, mode: setattr(self.roll, "replace", mode == "REPLACE")
        )
        roll_view = ScrollView(
            self.roll,
            pan="both",
            bars="v",
            grow=1,
            align_self="stretch",
            framed=False,
            fit="xy",
            unit=(8, 12 * ROW_HEIGHT),
            placeholder=invitation(
                "sound", "DRAW NOTES HERE", lambda: self.sound().total_sec() == 0
            ),
        )
        self.roll_view = roll_view

        self.keys = PianoKeys(
            0,
            59,
            key_length=ROW_HEIGHT,
            hold=True,
            grow=1,
            note_hint=self.piano_hint,
        )
        self.first_octave = 2
        self.rest_label = sub_label(
            "REST", height=THEME.text_height, align_self="start"
        )
        self.keys.timeline = roll_view
        self.keys.bind(held=self.__on_piano_key, pick=self.__on_piano_pick)
        sync(roll_view, "scroll_y", self.keys, "scroll_y")
        roll_view.bind(scroll_y=self.__on_pitch_scroll)

        self.ruler = Ruler(str, end=self.roll.note_count, grow=1)
        self.ruler.bind(seek=self.__on_seek)
        extra = range(4, min(10, len(pyxel.tones)))
        tones = "TSPN" + "".join(map(str, extra))
        tone_names = {**TONE_NAMES, **{i: f"TONE {i}" for i in extra}}
        self.rows = {
            "tone": StepRow(lambda: self.sound().tones, tones, tone_names, grow=1),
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
        self.meter = DropDown(METERS, hint="GRID ONLY: ONE STEP IS A SIXTEENTH NOTE")

        def set_meter(_, meter):
            for part in self.fields.values():
                part.groups = METERS[meter]
            beat, bar = METERS[meter]
            self.ruler.every = bar if bar // beat % 2 else bar // 2

        self.meter.bind(value=set_meter)
        for part in (self.ruler, *self.rows.values()):
            sync(roll_view, "scroll_x", part, "scroll_x")

        def set_zoom(_, z):
            old, pitch = self.roll.pitch, ZOOM_PITCH[z]
            for part in (self.roll, self.ruler, *self.rows.values()):
                part.pitch = pitch
            roll_view.unit = (pitch, roll_view.unit[1])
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
        self.bind_time_zoom(self.ruler, self.fields.values(), roll_view)
        for part in self.fields.values():
            part.timeline = roll_view
            part.bind(begin=self.__on_field_begin, cancel=self.__on_field_cancel)
            part.bind(reveal=lambda _, step: self.reveal_step(step))
            part.bind(caret=self.__on_mark_change)
            part.bind(selection=self.__on_mark_change)
        self.roll.bind(write=lambda _, step, notes: self.write(step, notes))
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
            time_row(self.ruler),
            Gap(2),
            Row(
                Column(self.keys, self.rest_label, gap=0),
                Gap(THEME.gap),
                Column(roll_view, spacer(height=1), gap=0, grow=1),
                align="stretch",
                grow=1,
            ),
            Gap(0),
            Column(
                *(time_row(row, name.upper()) for name, row in self.rows.items()),
                gap=1,
            ),
            Gap(THEME.scroll_gap),
            time_row(ScrollBar(roll_view, vertical=False, grow=1)),
        )

        tools = ToolGroup(
            [
                ("select", ICONS["select"], "SELECT STEPS, OR SHIFT+DRAG"),
                ("pencil", ICONS["pencil"], "WRITE NOTES"),
                ("hand", ICONS["hand"], "MOVE THE VIEW"),
            ],
            value="pencil",
            vertical=False,
        )
        sync(tools, "value", self.roll, "tool")
        self.picked_note = None
        self.write_note = Button("WRITE", enabled=False)
        self.write_note.disabled_hint = "CLICK A PIANO KEY FIRST"
        self.write_note.bind(click=self.__on_write_note)
        self.readout = sub_label(grow=1)
        self.note_actions = Row(Label("SET"), visible=False)
        for name in self.rows:
            button = Button(
                name.upper(),
                width=THEME.wide_width,
                hint=f"SET {name.upper()} FOR THE SELECTED NOTES ONLY",
            )
            button.bind(click=lambda button, name=name: self._note_menu(button, name))
            self.note_actions.add_child(button)
        self.move = Button(
            "MOVE", hint="MOVE THE SELECTED NOTES WITH TONE, VOLUME AND EFFECT"
        )
        self.move.bind(click=lambda _: self.move_dialog())
        self.rest = Button(
            "REST",
            hint=lambda: (
                f"A + ENTER: {self.entry_mode.value} WITH RESTS"
                + self._row_hint("note")
            ),
        )
        self.advance = DropDown(
            [1, 2, 3, 4, 6, 8, 12, 16],
            width=THEME.wide_width - (THEME.group_gap - THEME.gap),
            hint="STEPS PER ENTRY. LEN SETS HOW MANY PLAY BEFORE THE REST",
        )
        self.note_length = number(1, 1, "STEPS TO SOUND BEFORE RESTING", chars=2)
        self.note_length.min = 1
        self._preferred_length = self.note_length.value
        self.advance.bind(value=self.__on_advance)
        self.advance.bind(commit=self.__on_duration)
        self.note_length.bind(commit=self.__on_duration)
        self.rest.bind(click=lambda _: self.insert_note(-1))
        self.step_controls = Row(
            Label("STEP"), self.advance, Gap(), Label("LEN"), self.note_length
        )
        self.entry = {
            "note": Row(
                tools,
                Gap(THEME.label_gap),
                self.write_note,
                self.rest,
                Gap(),
                self.step_controls,
                self.move,
                Gap(THEME.label_gap),
                self.readout,
                self.note_actions,
                grow=1,
            )
        }
        self.prompts = {}
        for name, row in self.rows.items():
            self.entry[name] = self._input_buttons(name, row)

        actions, buttons = clipboard_actions()
        actions.append(Gap())
        for name, hint in (("down", "DOWN ONE (CTRL+D)"), ("up", "UP ONE (CTRL+U)")):
            buttons[name] = icon_button(name, hint + ", HOLD TO REPEAT", repeat=True)
            actions.append(buttons[name])
        for name, button in buttons.items():
            button.bind(click=lambda _, action=name: self.edit_steps(action))
        self.paste = buttons.pop("paste")
        buttons["delete"].hint = lambda: (
            "REPLACE NOTES WITH RESTS (DELETE)"
            if self.active_field() == "note" and self.roll.replace
            else "DELETE (DELETE)"
        )
        self.paste.hint = self.paste_hint
        self.selection_actions = list(buttons.values())

        footer = [*self.entry.values(), Gap(), *actions]
        panel = self.bank_panel(
            body,
            header=[
                Label("SPEED"),
                self.speed,
                Gap(THEME.label_gap),
                self.length,
                self.entry_mode,
                self.copy_button,
                self.song_button,
                Gap(),
                self.meter,
                self.zoom,
                Gap(),
                self.transport,
            ],
            footer=footer,
            grow=1,
        )

        self.shelf = self.make_shelf(lambda: self.usage.clips)
        self.shelf.fold_button.fixed_width = 55
        self.shelf.bind(folded=self.__on_keyboard_size)
        self.__on_keyboard_size(self.shelf, self.shelf.folded)
        self.shelf.shelf.bind(activate=lambda _, k: setattr(self.index, "value", k))
        self.add_child(Column(panel, self.shelf))

        self.index.bind(value=self.__on_sound_change)
        self.bind(visible=self.__on_visible_change)
        self.refresh_bank()

    def arrange(self):
        view = self.roll_view
        # The normal view shows the two octaves played by Z..M and Q..U.
        # The full keyboard keeps that pair when the shelf is folded.
        row = 3 if self.shelf.folded else ROW_HEIGHT
        changed = row != self.roll.row
        self.roll.row = self.keys.key_length = row
        view.unit = (self.roll.pitch, 12 * row)
        super().arrange()
        self.keys.y = 1
        self.keys.height = self.roll.pitch_height
        # Center REST under the keys, clear of the lowest octave label.
        self.rest_label.x = (
            KEY_LEFT + (self.keys.width - KEY_LEFT - self.rest_label.width) // 2
        )
        rest_top = self.keys.height + 2
        space = view.height - 1 - rest_top
        self.rest_label.y = rest_top + max(0, (space - self.rest_label.height) // 2)
        if changed:
            self.keys.follow_pointer()
        if self._opening_position is not None and view.view_width and view.view_height:
            step, first = self._opening_position
            x = step * self.roll.pitch
            left = (
                0
                if x + self.roll.pitch <= view.view_width
                else x - view.view_width // 4
            )
            view.scroll_to(left, (3 - first) * 12 * row)
            self._set_octave(first)
            self._opening_position = None
        elif changed and not self.shelf.folded:
            view.scroll_to(view.scroll_x, (3 - self.first_octave) * 12 * row)

    # Public methods

    def open_clip(self, sound, *, offset=None):
        # A clip starts at its first note even if the same sound was
        # selected on the shelf or used by the previous clip.
        if self.index.value == sound:
            self.refresh_bank()
        else:
            # Keep the sound's grid and note length, but seek to the
            # clip instead of restoring a cursor from a previous visit.
            previous = self._positions.pop(sound, None)
            self.index.value = sound
            if previous:
                self._restore_controls(previous)
        # Correct an existing part in time with the rest of the song.
        if self.sound().notes:
            self.entry_mode.value = "REPLACE"
            if offset is None:
                self.roll.caret = 0
            else:
                self.seek_clip(offset)
        else:
            self.entry_mode.value = "INSERT"

    def seek_clip(self, offset):
        notes = self.sound().notes
        if notes:
            step = min(len(notes) - 1, round(offset / max(1, self.sound().speed)))
            self.roll.caret = step
            visible = max(1, self.roll_view.view_width // self.roll.pitch)
            self._opening_position = (
                step,
                self._fit_octaves(notes[step : step + visible], self.first_octave),
            )

    def set_song(self, bank, ch, k, sound):
        if self.song is None:
            self._song_visit = object()
        self.song = bank, ch, k, sound
        self.looping = self.partner.looping
        self.transport.show(playing=False, looping=self.looping)
        self.song_button.visible = True

    def can_edit_song_copy(self):
        if not self.song_matches():
            return False
        _, ch, k, _ = self.song
        return not self.partner.pending and self.partner.selected() == (ch, (k, k))

    def edit_song_copy(self):
        self.root._state().finish_drags()
        if not self.can_edit_song_copy():
            return
        # Keep the same step, pitch and attribute row across the bank switch.
        part = self.fields[self.active_field()]
        mark, note = self._mark(part), self.picked_note
        mode = self.entry_mode.value
        opening = self._opening_position
        self.partner.edit_copy()
        if self.partner.pending:
            # The original may still be waiting for its first layout.
            self._opening_position = opening
            self._restore_mark(part, mark)
            self.picked_note = note
            self.entry_mode.value = mode

    def record_edit(self, target, before, after):
        if self.partner:
            self.partner.commit_pending()
        if self.song_matches():
            target = (*target, self._song_visit, self.song[2])
        super().record_edit(target, before, after)

    def bank_actions(self):
        actions = super().bank_actions()
        if self._bank_clipboard is not None:
            actions.append(
                ("paste_rows", "PASTE TONE, VOLUME, EFFECT", "KEEP NOTES AND SPEED")
            )
        return actions

    def edit_bank(self, action):
        if not self.can_transfer_sound(self.sound()):
            return
        if action != "paste_rows":
            super().edit_bank(action)
            return
        self.root._state().finish_drags()
        before = self.bank_data()
        after = before[:2] + self._bank_clipboard[2:]
        if after == before:
            self.show_message("NO CHANGE", until_input=True)
            return
        name = self.active_field()
        mark = self._mark(self.fields[name])
        self.apply_edit(
            (self.index.value, "bank"),
            (before, name, mark),
            (after, "note", mark if name == "note" else None),
        )
        self.show_message(
            "PASTED TONE, VOLUME AND EFFECT. KEPT NOTES AND SPEED", until_input=True
        )

    def bank_data(self):
        return sound_data(self.sound())

    def empty_bank(self):
        return DEFAULT_SOUND_SPEED, (), (), (), ()

    def replace_bank(self, before, after):
        if before == after:
            return
        name = self.active_field()
        part = self.fields[name]
        self.apply_edit(
            (self.index.value, "bank"),
            (before, name, self._mark(part)),
            (after, "note", None),
        )

    def sound(self):
        return pyxel.sounds[self.index.value]

    def step_count(self):
        return len(self.sound().notes)

    def timeline_length(self):
        return max(len(part.values()) for part in self.fields.values())

    def cancel_gesture(self):
        for part in self.fields.values():
            part.cancel_drag()

    def deselect(self):
        part = self.fields[self.active_field()]
        if not part.selection:
            return False
        self._place(part, part.selection[0], None)
        return True

    def write(self, step, values):
        stop = step + len(values)
        notes = list(self.roll.values())
        if step > len(notes):
            notes.extend([-1] * (step - len(notes)))
        notes[step:stop] = values
        self._edit("note", notes, stop, span=(step, stop))

    # Inserting replaces a selection or pushes the following values right.
    # Nothing in the other three sequences moves with it.
    def insert(self, value):
        name = self.active_field()
        if name == "note":
            self.insert_note(value)
        else:
            self._insert_values(name, [value])

    def insert_note(self, value):
        self.root._state().finish_drags()
        # Advance spaces new notes. A correction keeps the selected span
        # in time with the other channels, including repeated clips.
        if self.roll.selection:
            first, last = self.roll.selection
            self.write(first, [value] * (last - first + 1))
            self.roll.request_focus()
            return
        length = self.note_length.value
        notes = [value] * length + [-1] * (self.advance.value - length)
        self._insert_values("note", notes)

    def edit_steps(self, action):
        self.root._state().finish_drags()
        name = self.active_field()
        part = self.fields[name]
        values = list(part.values())
        if action == "paste":
            if self._clipboard:
                field, copied = self._clipboard
                if field == name:
                    self._insert_values(name, copied)
                else:
                    self.show_message(
                        f"PASTE IN THE {field.upper()} ROW", until_input=True
                    )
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
            self.clipboard_message(
                action, f"{name.upper()} {step_range(a, b)}" + self._row_hint(name)
            )
            if action == "copy":
                return
        if action in ("cut", "delete", "backspace"):
            if name == "note" and self.roll.replace:
                values[a : b + 1] = [-1] * (b - a + 1)
                self._edit(name, values, a, span=(a, b + 1))
            else:
                del values[a : b + 1]
                self._edit(name, values, a, span=(a, a))
        elif action in ("up", "down"):
            limit = self.roll.top if part is self.roll else len(part.symbols) - 1
            delta = 1 if action == "up" else -1
            label = "PITCH" if part is self.roll else name.upper()
            shifted = self.shift_values(values[a : b + 1], delta, limit, label)
            if shifted is None:
                return
            values[a : b + 1] = shifted
            self._edit(name, values, part.caret, part.selection, span=(a, b + 1))

    # The steps that a paste would replace, and why it cannot be done
    def _insert_span(self, name, count):
        part = self.fields[name]
        size = len(part.values())
        if part.selection:
            start, last = part.selection
            end = last + 1
        else:
            start = end = size if part.caret is None else min(part.caret, size)
        if name == "note" and self.roll.replace:
            if part.selection and end - start != count:
                return start, end, "SELECT THE SAME NUMBER OF STEPS OR CHOOSE INSERT"
            end = start + count
            if end > size:
                return start, end, "NOT ENOUGH STEPS. CHOOSE INSERT TO EXTEND"
        return start, end, ""

    def _insert_values(self, name, inserted):
        self.root._state().finish_drags()
        part = self.fields[name]
        values = list(part.values())
        start, end, problem = self._insert_span(name, len(inserted))
        if problem:
            self.show_message(problem, until_input=True)
            return
        values[start:end] = inserted
        stop = start + len(inserted)
        self._edit(name, values, stop, span=(start, stop))
        part.request_focus()

    def _row_hint(self, field):
        if field == "note" and any(len(row.values()) > 1 for row in self.rows.values()):
            return "  TONE, VOLUME AND EFFECT STAY IN PLACE"
        return ""

    def paste_hint(self):
        if not self._clipboard:
            return "PASTE (CTRL+V)"
        field, copied = self._clipboard
        start, end, problem = self._insert_span(field, len(copied))
        if problem:
            return problem
        where = f"OVER {start}-{end - 1}" if end > start else f"AT {start}"
        unit = "STEP" if len(copied) == 1 else "STEPS"
        return (
            f"PASTE {len(copied)} {field.upper()} {unit} {where} (CTRL+V)"
            + self._row_hint(field)
        )

    def piano_hint(self, note):
        text = f"{note_name(note)}: CLICK THEN WRITE"
        if self.marked_part() not in (None, self.roll):
            return text
        index = note - 12 * self.first_octave
        if 0 <= index < len(NOTE_KEYS):
            key = NOTE_KEY_NAMES[index]
            text += f" OR HOLD {key} + ENTER"
        return text + ". 1: PREVIEW TONE"

    def _note_menu(self, button, name):
        self.root._state().finish_drags()
        if not self.roll.selection:
            return
        row = self.rows[name]
        a, b = self.roll.selection
        current = {
            step_value(row.values(), i, STEP_DEFAULTS[name])
            for i, note in enumerate(self.sound().notes[a : b + 1], a)
            if note >= 0
        }
        menu = Menu(
            list(row.names.items()),
            selected=current.pop() if len(current) == 1 else None,
            min_width=button.width,
        )
        for item in menu.items:
            item.hint = (
                EFFECT_HINTS[item.value]
                if name == "effect"
                else f"SET {name.upper()} TO {item.text} ON SELECTED NOTES"
            )
        menu.bind(select=lambda _, value: self.set_notes(name, value))
        menu.open(button)

    def move_dialog(self):
        self.root._state().finish_drags()
        if not self.roll.selection:
            return
        a, b = self.roll.selection
        dest = number(
            a, self.step_count() - (b - a + 1), "FIRST STEP AFTER MOVING", chars=5
        )
        mode = DropDown(["MOVE", "SWAP"])
        info = sub_label()
        dialog = Dialog(
            "MOVE NOTES",
            Column(
                Label(f"{step_range(a, b)} WITH TONE, VOLUME AND EFFECT"),
                Row(mode, Label("TO STEP"), dest),
                info,
            ),
            ok="APPLY",
            width=210,
        )

        def update(*_):
            swap = mode.value == "SWAP"
            overlap = swap and abs(dest.value - a) <= b - a
            dialog.ok_enabled = dest.value != a and not overlap
            if overlap:
                info.text = "CHOOSE A SEPARATE RANGE"
            elif swap:
                info.text = (
                    f"EXCHANGE WITH {step_range(dest.value, dest.value + b - a)}"
                )
            else:
                info.text = "SHIFT THE STEPS IN BETWEEN"

        mode.bind(value=update)
        dest.bind(value=update)
        update()
        dialog.bind(
            accept=lambda _: self.move_notes(dest.value, swap=mode.value == "SWAP")
        )
        dialog.open(self.app)

    def move_notes(self, dest, *, swap=False):
        a, b = self.roll.selection
        width = b + 1 - a
        count = self.step_count()
        if (
            not 0 <= dest <= count - width
            or dest == a
            or (swap and abs(dest - a) < width)
        ):
            return

        def moved(row):
            row = list(row)
            block = row[a : b + 1]
            if swap:
                row[a : b + 1] = row[dest : dest + width]
            else:
                del row[a : b + 1]
            stop = dest + width if swap else dest
            row[dest:stop] = block
            return tuple(row)

        before = self.bank_data()
        speed, notes, *styles = before
        after = [speed, moved(notes)]
        for row, default in zip(styles, STEP_DEFAULTS.values()):
            full = expand(row, max(count, len(row)), default)
            result = moved(full)
            after.append(row if result == tuple(full) else result)
        mark = dest, (dest, dest + width - 1), None, None
        if tuple(after) == before:
            self._place(self.roll, *mark)
            return
        self.apply_edit(
            (self.index.value, "bank"),
            (before, "note", self._mark(self.roll)),
            (tuple(after), "note", mark),
        )

    def set_notes(self, name, value):
        if not self.roll.selection:
            return
        a, b = self.roll.selection
        self.roll.request_focus()
        notes = self.sound().notes[a : b + 1]
        steps = [i for i, note in enumerate(notes, a) if note >= 0]
        if not steps:
            self.show_message("ONLY RESTS SELECTED")
            return
        values = list(self.rows[name].values())
        default = STEP_DEFAULTS[name]
        if all(step_value(values, i, default) == value for i in steps):
            self.show_message("NO CHANGE", until_input=True)
            return
        # The selected notes can share a repeating value with later notes.
        # Leave rests, surrounding steps and unused trailing values intact.
        after = expand(values, max(self.step_count(), len(values)), default)
        for i in steps:
            after[i] = value
        if len(after) > len(values):
            self.show_message(
                f"{name.upper()} EXPANDED TO {len(after)} STEPS", until_input=True
            )
        self._edit(name, after, self.roll.caret, self.roll.selection, field="note")

    def _edit(self, name, values, caret, selection=None, *, field=None, span=None):
        field = field or name
        part = self.fields[field]
        before = tuple(self.fields[name].values())
        after = tuple(values)
        # The caret after an insertion points past the edited notes. Keep
        # their actual range for both directions of the edit.
        old_span = correction = None
        if name == "note":
            start, stop = span
            old_span = start, max(start, stop + len(before) - len(after))
            self._check_note_volume(after, start, stop)
            # After replacing notes, keep typing at the end but replay from
            # the first changed step until the user moves the cursor.
            if not selection and caret == stop and start < min(stop, old_span[1]):
                correction = start
        else:
            span = None
        mark = caret, selection, None, correction
        if before == after:
            self._place(part, *mark)
            if span:
                self._reveal_notes(after, span)
            return
        self.apply_edit(
            (self.index.value, name),
            (before, field, self._mark(part), old_span),
            (after, field, mark, span),
        )

    def _check_note_volume(self, notes, start, stop):
        # Audition plays the pitch even if the volume pattern mutes the edit.
        volumes = self.sound().volumes
        if not volumes:
            return
        first = None
        for i in range(start, stop):
            if notes[i] < 0:
                continue
            if volumes[i % len(volumes)]:
                return
            if first is None:
                first = i
        if first is not None:
            self.show_message(
                f"VOLUME 0 AT STEP {first}. SELECT THE NOTE TO SET VOLUME",
                until_input=True,
            )

    def _mark(self, part):
        return part.caret, part.selection, self._column, self._correction

    def _restore_mark(self, part, mark):
        # Moving the caret or selection resets the other two positions.
        part.caret, part.selection, self._column, self._correction = mark

    def _place(self, part, caret, selection, column=None, correction=None):
        if caret is not None:
            caret = min(caret, len(part.values()))
        if caret is None and not selection and (marked := self.marked_part()):
            marked.selection = marked.caret = None
        self._restore_mark(part, (caret, selection, column, correction))
        if caret is not None:
            self.reveal_step(caret)
        elif selection:
            self.reveal_step(selection[0])

    def edit_slots(self, target):
        return [("SOUNDS", target[0])]

    def restore_edit(self, target, state):
        # Playback retains the previous notes and timing, including on undo.
        if self.playing:
            self.act("stop")
        bank, name = target[:2]
        # Only follow a clip during the visit that made the edit. Reopening
        # the same sound from another occurrence must keep its new context.
        if len(target) == 4 and self.song and target[2] is self._song_visit:
            _, ch, k, _ = self.song
            clips = self.partner.clips(ch)
            index = target[3]
            if k != index and index < len(clips) and clips[index][0] == bank:
                self.partner.open_sound(ch, index, navigate=True)
        self.index.value = bank
        if name == "bank":
            data, field, mark = state
            set_sound_data(self.sound(), data)
            self.refresh_bank()
            if mark and (mark[0] is not None or mark[1]):
                self._opening_position = None
                self._place(self.fields[field], *mark)
            return
        if name == "speed":
            self.sound().speed = state
        else:
            values, field, mark, span = state
            self.fields[name].values()[:] = values
            self._opening_position = None
            self._place(self.fields[field], *mark)
            if span:
                self._reveal_notes(values, span)
        self._refresh_length()

    def shortcut(self, e):
        if super().shortcut(e):
            return True
        if e.control and not e.alt and e.key in ENTER_KEYS and self.song_matches():
            if not e.repeat:
                self.root._state().finish_drags()
                if hint := self._song_unavailable():
                    self.show_message(hint, until_input=True)
                else:
                    self.song_button.activate()
            return True
        if self.transport.shortcut(e, self.playing):
            return True
        if (
            e.key in ENTER_KEYS
            and e.shift
            and not e.control
            and not e.alt
            and self.can_edit_song_copy()
        ):
            if not e.repeat:
                self.edit_song_copy()
            return True
        if not e.control and not e.alt and self.keyboard(e):
            return True
        if not e.alt:
            action = (
                {
                    pyxel.KEY_A: "all",
                    **CLIPBOARD_KEYS,
                    pyxel.KEY_U: "up",
                    pyxel.KEY_D: "down",
                }.get(e.key)
                if e.control
                else None
            )
            if action:
                self.edit_steps(action)
                return True
        return False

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
            self.root._state().finish_drags()
            self.move_mark(e.key, e.shift)
        elif e.key in (pyxel.KEY_PAGEUP, pyxel.KEY_PAGEDOWN):
            step = 1 if e.key == pyxel.KEY_PAGEUP else -1
            first = max(0, min(3, self.first_octave + step))
            if self.shelf.folded:
                self._set_octave(first)
            else:
                view = self.roll_view
                view.scroll_to(view.scroll_x, (3 - first) * 12 * self.roll.row)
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
                self.preview_tone = (self.preview_tone + 1) % min(10, len(pyxel.tones))
                self.show_message(
                    f"PREVIEW ONLY: {self.rows['tone'].names[self.preview_tone]}",
                    until_input=True,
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
        # A bank change and a key press can arrive before the next layout.
        first = (
            self._opening_position[1] if self._opening_position else self.first_octave
        )
        return first * 12 + NOTE_KEYS.index(key)

    def piano_note(self):
        held = self.held_note()
        return held if held is not None else self.picked_note

    def listen_held(self):
        note = self.held_note()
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
        self._column = self._correction = None

        def destination(step):
            if key == pyxel.KEY_HOME:
                return 0
            if key == pyxel.KEY_END:
                return count
            return max(0, min(count, step + (1 if key == pyxel.KEY_RIGHT else -1)))

        if extend and count:
            if selection:
                anchor, head = selection[0], selection[1] + 1
                if caret == anchor:
                    anchor, head = head, anchor
            else:
                anchor = head = min(caret or 0, count)
            head = destination(head)
            part.selection = (
                (min(anchor, head), max(anchor, head) - 1) if anchor != head else None
            )
            part.caret = head
            self.reveal_step(head)
            return
        if selection and key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT):
            step = selection[1] + 1 if key == pyxel.KEY_RIGHT else selection[0]
        else:
            step = destination(caret if caret is not None else -1)
        part.selection = None
        part.caret = step
        self.reveal_step(part.caret)

    def move_to_row(self, other):
        part = self.marked_part() or self.roll
        # Passing a short row must not lose the column on a longer one.
        step = self._column
        if step is None:
            step = part.selection[0] if part.selection else part.caret or 0
        self._place(other, step, None, step)
        other.request_focus()

    # Scroll the roll and the rows to show the place before step
    def reveal_step(self, step):
        view, pitch = self.roll_view, self.roll.pitch
        shown = max(1, view.view_width // pitch)
        first = max(step + 1 - shown, min(step, view.scroll_x // pitch))
        view.scroll_to(first * pitch, view.scroll_y)

    def _reveal_notes(self, values, span):
        start, stop = span
        # A long paste can leave the beginning of the phrase off screen.
        view, pitch = self.roll_view, self.roll.pitch
        left = max(start, view.scroll_x // pitch)
        right = min(stop, (view.scroll_x + view.view_width) // pitch)
        if left < right:
            start, stop = left, right
        first = self._fit_octaves(values[start:stop], self.first_octave)
        if first == self.first_octave:
            return
        if self.shelf.folded:
            self._set_octave(first)
        else:
            view.scroll_to(view.scroll_x, (3 - first) * 12 * self.roll.row)

    def _fit_octaves(self, notes, preferred):
        octaves = [note // 12 for note in notes if 0 <= note <= self.roll.top]
        if not octaves:
            return preferred
        # Keep the first pitch visible. Of its two possible neighbors,
        # prefer the octave containing more notes, retaining the view on ties.
        first = octaves[0]
        below = octaves.count(first - 1)
        above = octaves.count(first + 1)
        if below != above:
            return first - 1 if below > above else first
        return max(first - 1, min(preferred, first))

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
            self.show_message("LISTENING NEEDS A CHANNEL AND A TONE")
            return
        if self.in_song or (channel == 0 and self.playing):
            if self.roll.preview is None:
                self.show_message(
                    "STOP PLAYBACK TO LISTEN ON THIS CHANNEL", until_input=True
                )
            return
        sound = pyxel.Sound()
        sound.set(note_name(note), "t", "3", "n", 30)
        sound.tones[:] = [self.preview_tone]
        pyxel.play(channel, sound, loop=loop)
        self.audition_channel = channel

    # The readout follows the pattern without lengthening the stored rows.
    def describe_note(self, step, *, compact=False):
        sound = self.sound()
        tone = step_value(sound.tones, step, STEP_DEFAULTS["tone"])
        volume = step_value(sound.volumes, step, STEP_DEFAULTS["volume"])
        effect = step_value(sound.effects, step, STEP_DEFAULTS["effect"])
        pitch = note_name(sound.notes[step])
        tone = TONE_NAMES.get(tone, tone)
        effect = EFFECT_NAMES.get(effect, effect)
        if compact:
            if effect == "QUARTER-FADEOUT":
                effect = "1/4 FADE"
            elif effect == "HALF-FADEOUT":
                effect = "1/2 FADE"
            return f"{pitch} {tone} V{volume} {effect}"
        return (
            f"STEP {step}  {pitch}    TONE {tone}    VOLUME {volume}    EFFECT {effect}"
        )

    def song_matches(self):
        if self.song is None:
            return False
        bank, ch, k, sound = self.song
        music = self.app.screens["music"]
        if self.index.value != sound or music.index.value != bank:
            return False
        clips = music.clips(ch)
        return k < len(clips) and clips[k][0] == sound

    def _song_sounds(self, positions):
        return {
            lane.clips[position[0]][0]
            for lane, position in zip(self.partner.lanes, positions)
            if position and position[0] < len(lane.clips)
        }

    def _song_notes(self, step, positions):
        _, channel, _, sound = self.song
        lanes = self.partner.lanes
        scope = self.scope(sound, in_song=True)
        if self.partner.pending:
            scope += "  EDIT TO KEEP CLIP"
        tick = self._song_tick(step)
        if not isfinite(tick):
            return scope
        if not self.partner.pending:
            if self.roll.playhead is not None:
                scope += f"  PLAYING STEP {step}"
            elif positions is not None:
                # The song has moved on. The caret no longer describes
                # the notes heard on the other channels.
                scope += "  PLAYING"
            else:
                scope += f"  STEP {step}"
        compact = len(lanes) > 4
        parts = []
        for ch, lane in enumerate(lanes):
            if ch == channel:
                continue
            name = "-"
            if positions is None:
                end = lane.times[-1]
                pos = tick % end if self.looping and 0 < end < float("inf") else tick
                k = lane.index_at(pos)
                elapsed = (pos - lane.time_at(k)) * TICK_SECONDS
            elif ch < len(positions) and positions[ch] is not None:
                # Each channel can loop at a different time.
                k, elapsed = positions[ch]
            else:
                k = len(lane.clips)
            if k < len(lane.clips):
                index, _ = lane.clips[k]
                if 0 <= index < len(pyxel.sounds):
                    voice = pyxel.sounds[index]
                    i = step_at(voice, elapsed)
                    if 0 <= i < len(voice.notes):
                        name = note_name(voice.notes[i])
            if compact:
                parts.append(f"{ch}:{'R' if name == 'REST' else name}")
            else:
                parts.append(f"CH{ch}: {name}")
        notes = "CH " + " ".join(parts) if compact else "  ".join(parts)
        return f"{scope}  {notes}"

    def playback_step(self):
        if self._correction is not None:
            return self._correction
        part = self.fields[self.active_field()]
        if part.selection:
            step = part.selection[0]
            return step if step < self.step_count() else None
        # An insertion point beyond the last note has nothing to preview.
        return (
            part.caret
            if part.caret is not None and part.caret < self.step_count()
            else 0
        )

    def _song_tick(self, step):
        _, channel, clip, _ = self.song
        return self.partner.lanes[channel].time_at(clip) + step * self.sound().speed

    def _song_unavailable(self):
        step = self.playback_step()
        if step is None:
            return PAST_END
        if not self.partner.duration:
            return "ADD NOTES TO PLAY THE SONG"
        tick = self._song_tick(step)
        if not isfinite(tick):
            return "CANNOT START PLAYBACK AT THIS CLIP"
        if not self.looping and tick >= self.partner.duration:
            return "ADD NOTES TO PLAY FROM HERE"
        return ""

    def playback_hint(self, *, song=False):
        step = self.playback_step()
        if step is None:
            return PAST_END
        if song:
            return f"PLAY ALL CHANNELS FROM STEP {step} (CTRL+ENTER)"
        return f"PLAY FROM STEP {step} (SHIFT+SPACE)"

    def act(self, name):
        if name in ("play", "playcur", "song"):
            self.root._state().finish_drags()
        self.shelf.listen.stop()
        if self.in_song and name != "loop":
            pyxel.stop()
            self.in_song = self.playing = False
            self.transport.show(playing=False, looping=self.looping)
        step = self.playback_step() if name in ("playcur", "song") else 0
        if step is None:
            self.show_message(PAST_END)
            return
        if name == "song" and self.song_matches():
            music = self.partner
            lane = music.lanes[self.song[1]]
            start = self._song_tick(step)
            if not pyxel.channels or not isfinite(start):
                self.show_message("CANNOT START PLAYBACK AT THIS CLIP")
                return
            # playm leaves unused channels alone, including a previous solo.
            if self.playing:
                self.act("stop")
            self.listen(None)
            try:
                music.play_from(lane, start, self.looping)
            except Exception as err:  # noqa: BLE001 - Native playback raises plain Exception.
                self.show_message(str(err).upper())
                return
            self.in_song = self.playing = True
        elif name in ("play", "playcur"):
            if not pyxel.channels:
                self.show_message("NO PLAYBACK CHANNELS")
                return
            if self.audition_channel == 0 or self.held_note() is None:
                self.listen(None)
            try:
                pyxel.play(
                    0,
                    self.index.value,
                    sec=seek_seconds(step * self.sound().speed),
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
            self.looping = self.transport.toggle_loop(
                self.looping, playing=self.playing, channel=None if self.in_song else 0
            )
        if self.playing and name != "loop":
            self.start_following(self.roll_view)
        if name == "loop" and self.song_matches():
            self.partner.looping = self.looping
            self.partner.transport.show(playing=False, looping=self.looping)
        self.transport.show(
            playing=self.playing, looping=self.looping, in_song=self.in_song
        )

    def view_fields(self):
        return (self.index, self.note_length)

    def status(self):
        text = f"SOUND {self.index.value}  "
        name = self.active_field()
        if name != "note":
            row = self.rows[name]
            if row.selection:
                mark = f"{step_range(*row.selection)}  {name.upper()}"
            else:
                values = row.values()
                if row.caret == len(values):
                    mark = f"APPEND {name.upper()}"
                else:
                    value = values[row.caret]
                    mark = f"STEP {row.caret}  {name.upper()} {row.names.get(value, value)}"
            size = len(row.values())
            if not size:
                return f"{text}{name.upper()}  ONE VALUE FOR ALL NOTES. ADD MORE TO REPEAT A PATTERN  KEYS {row.symbols}"
            if 0 < size < self.step_count():
                repeat = "ALL STEPS" if size == 1 else f"REPEATS EVERY {size} STEPS"
                return f"{text}{mark}  {repeat}  KEYS {row.symbols}"
            return f"{text}{mark}  KEYS {row.symbols}  BS/DEL TO REMOVE"
        sel = self.roll.selection
        note = self.held_note()
        if note is not None:
            if sel:
                action = f"FILL STEPS {sel[0]}-{sel[1]}"
            else:
                step = self.roll.caret
                action = f"{self.entry_mode.value} AT STEP {self.step_count() if step is None else step}"
            return f"{text}{note_name(note)}  ENTER TO {action}"
        if sel:
            a, b = sel
            notes = [n for n in self.sound().notes[a : b + 1] if n >= 0]
            text += f"{step_range(a, b)} SELECTED"
            if notes:
                text += f"   {note_name(min(notes))}-{note_name(max(notes))}"
            if self.song_button.visible:
                text += "   CTRL+ENTER: IN SONG"
            return text
        first = self.first_octave
        if self.roll.caret is not None:
            text += f"STEP {self.roll.caret}  "
        if self.roll.replace and self.roll.caret is not None:
            text += f"REMAINING {max(0, self.step_count() - self.roll.caret)}  "
        return text + f"OCT {first}-{first + 1}"

    # Helpers

    def __on_extra_tones(self, button):
        menu = Menu(
            [(i, v) for i, v in self.rows["tone"].names.items() if i >= 4],
            min_width=button.width,
        )
        menu.bind(select=lambda _, value: self._insert_values("tone", [value]))
        menu.open(button)

    def _input_buttons(self, name, row):
        # Six choices with an icon or eight numeric choices fit before
        # the clipboard group. Extra tones share the same row geometry.
        width = THEME.wide_width if name == "volume" else 49
        buttons = []
        for value, key in enumerate(row.symbols):
            label = row.names[value]
            hint = f"{key}: {label}"
            if name == "tone" and value == 4 and len(row.symbols) > 6:
                button = Button("MORE", width=width, hint="CHOOSE AN EXTRA TONE")
                button.bind(click=self.__on_extra_tones)
                buttons.append(button)
                break
            if name == "volume":
                hint = {0: "0: SILENT", 7: "7: MAX VOLUME"}.get(
                    value, f"VOLUME {value}"
                )
            elif name == "effect":
                label = {4: "1/2 FADE", 5: "1/4 FADE"}.get(value, label)
                hint = f"{key}: {EFFECT_HINTS[value]}"
            icon = ICONS.get(f"{name}{value}") if name != "volume" else None
            button = Button(
                label,
                icon=icon,
                width=width,
                hint=hint,
            )
            button.bind(click=lambda _, value=value: self._insert_values(name, [value]))
            buttons.append(button)
        self.prompts[name] = Label("INSERT", width=27)
        return Row(self.prompts[name], *buttons, grow=1, visible=False)

    def _refresh_length(self):
        sound = self.sound()
        self.speed.value = sound.speed
        n = self.roll.note_count()
        duration = n * sound.speed if self.roll.preview else ticks(sound)
        self.transport.set_playable(duration, "DRAW NOTES ON THE GRID TO PLAY")
        self.length.set_duration(n, duration)

    def scope(self, k, *, in_song=False):
        count = self.usage.clips[k]
        if not count:
            return "NOT USED IN MUSIC"
        label = "EDITING 1 CLIP" if count == 1 else f"EDITING {count} CLIPS"
        songs = self.usage.songs[k]
        if len(songs) == 1:
            return label if in_song else f"{label} IN MUSIC {songs[0]}"
        return f"{label} IN {len(songs)} SONGS"

    def sound_hint(self, k):
        sound = pyxel.sounds[k]
        detail = "" if sound.notes else " (DATA)" if has_sound(sound) else " (EMPTY)"
        count = self.usage.clips[k]
        uses = "  1 CLIP" if count == 1 else f"  {count} CLIPS" if count else ""
        return f"SOUND {k:02d}{detail}{uses}: CLICK TO OPEN"

    def refresh_bank(self):
        self._correction = None
        self.cancel_gesture()
        self.held_keys.clear()
        self.picked_note = None
        self.keys.release()
        self.listen(None)
        if self.playing:
            self.act("stop")
        self._refresh_length()
        self.shelf.shelf.current = self.index.value
        self._column = None
        for part in self.fields.values():
            part.selection = part.caret = None
        # Place the first pitched note in view once layout knows the roll size.
        notes = self.sound().notes[:]
        step = next(
            (i for i, note in enumerate(notes) if 0 <= note <= self.roll.top), 0
        )
        self._opening_position = step, self._fit_octaves(notes, self.first_octave)

    # Event handlers

    def __on_keyboard_size(self, shelf, folded):
        shelf.fold_button.text = "BIG KEYS" if folded else "ALL KEYS"
        shelf.fold_button.hint = (
            "SHOW TWO OCTAVES AND THE SOUND LIST"
            if folded
            else "SHOW ALL FIVE OCTAVES AND HIDE THE SOUND LIST"
        )

    def __on_seek(self, _, step):
        self.root._state().finish_drags()
        self.stop_following()
        self._place(self.roll, step, None)
        self.roll.request_focus()

    def __on_advance(self, _, steps):
        self.note_length.max = steps
        self.note_length.value = min(steps, self._preferred_length)

    def __on_duration(self, field, _):
        length = self.note_length.value
        if field is self.note_length:
            self._preferred_length = length
        steps = self.advance.value
        self.show_message(
            f"WRITE: PLAY {length}, REST {steps - length}   REST: SKIP {steps}",
            until_input=True,
        )

    def __on_note_preview(self, _, preview):
        self._refresh_length()
        if preview is None:
            if self.held_note() is not None:
                self.listen_held()
            else:
                self.keys.lit = None
        else:
            note = preview[1]
            first, last = self.roll.preview_span
            count = last - first + 1
            unit = "STEP" if count == 1 else "STEPS"
            self.readout.text = f"{note_name(note)}  #{first}-{last}  {count} {unit}"
            pitch = note if note >= 0 else None
            if self.keys.lit != pitch:
                self.listen(pitch, loop=False)

    def __on_piano_key(self, _, note):
        if note is not None and self.marked_part() not in (None, self.roll):
            self.move_to_row(self.roll)
        self.listen_held()

    def __on_piano_pick(self, _, note):
        self.picked_note = note

    def __on_write_note(self, _):
        note = self.piano_note()
        if note is not None:
            self.insert_note(note)

    def __on_pitch_scroll(self, _, y):
        self.keys.follow_pointer()
        if not self.shelf.folded:
            self._set_octave(3 - y // (12 * self.roll.row))

    def _set_octave(self, first):
        if self.first_octave != first:
            self.first_octave = first
            if self.held_keys:
                self.listen_held()

    def _restore_controls(self, position):
        _, _, grid, entry = position
        self.meter.value, self.zoom.value = grid
        self.entry_mode.value, steps, self._preferred_length = entry
        self.advance.value = steps
        self.note_length.value = min(steps, self._preferred_length)

    def __on_sound_change(self, *_):
        field = self.active_field()
        part = self.fields[field]
        caret = part.selection[0] if part.selection else part.caret
        view = self.roll_view
        previous = self.switch_position(
            (
                (view.scroll_x // self.roll.pitch, self.first_octave),
                (field, caret, self._column),
                (self.meter.value, self.zoom.value),
                (self.entry_mode.value, self.advance.value, self._preferred_length),
            )
        )
        if self.partner and self.partner.pending:
            self.partner.cancel_pending()
        self.refresh_bank()
        if previous is None:
            self.entry_mode.value = "INSERT"
            return
        self._restore_controls(previous)
        (step, first), (field, caret, column), _, _ = previous
        self._opening_position = None
        view.scroll_to(step * self.roll.pitch, (3 - first) * 12 * self.roll.row)
        self._set_octave(first)
        if caret is not None:
            self._place(self.fields[field], caret, None, column)

    def __on_visible_change(self, _, visible):
        if visible:
            self._refresh_length()
        else:
            self.in_song = self.song_button.visible = self.copy_button.visible = False
            self.cancel_gesture()
            self.held_keys.clear()
            self.picked_note = None
            self.keys.release()
            self.listen(None)

    def __on_field_begin(self, _, pointer):
        self.stop_following()
        for part in self.fields.values():
            part.finish_drag()
        part = self.marked_part() or self.roll
        pointer.data["mark"] = part, self._mark(part)
        self._column = self._correction = None

    def __on_field_cancel(self, owner, pointer):
        owner.selection = owner.caret = None
        part, mark = pointer.data["mark"]
        self._restore_mark(part, mark)

    # One caret or selection at a time across the roll and the attribute rows
    def __on_mark_change(self, owner, mark):
        self._correction = None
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
        super().on_update()
        name = self.active_field()
        for field, entry in self.entry.items():
            entry.visible = field == name
        part = self.fields[name]
        self.entry_mode.enabled = part is self.roll
        if part is not self.roll:
            self.prompts[name].text = "REPLACE" if part.selection else "INSERT"
        has = part.selection is not None or (
            part.caret is not None and part.caret < len(part.values())
        )
        for button in self.selection_actions:
            button.enabled = has
        self.paste.enabled = bool(self._clipboard and self._clipboard[0] == name)
        self.paste.disabled_hint = (
            f"PASTE IN THE {self._clipboard[0].upper()} ROW" if self._clipboard else ""
        )

        self.song_button.visible = self.song_matches()
        if self.song_button.visible:
            self.song_button.disabled_hint = self._song_unavailable()
            self.song_button.enabled = not self.song_button.disabled_hint
        self.copy_button.visible = self.song_button.visible
        self.copy_button.enabled = self.can_edit_song_copy()
        self.copy_button.disabled_hint = "EDIT THIS CLIP FIRST OR GO BACK TO CANCEL"
        if self.in_song and not self.song_button.visible:
            self.act("stop")
        positions = None
        if self.in_song:
            _, ch, k, _ = self.song
            positions = [pyxel.play_pos(i) for i in range(len(pyxel.channels))]
            position = positions[ch] if ch < len(positions) else None
            if not position or position[0] != k:
                position = None
            if not any(positions):
                self.in_song = False
                positions = None
        else:
            position = pyxel.play_pos(0) if self.playing and pyxel.channels else None
        self.roll.playhead = None
        if position:
            sound, (_, seconds) = self.sound(), position
            length = step_length(sound)
            self.roll.playhead = step_at(sound, seconds)
            self.roll.hop = in_air(seconds, length)
            beat, _ = self.roll.groups
            self.on_beat = in_air(seconds, beat * length)
            self.follow_playhead(self.roll_view, self.roll.playhead * self.roll.pitch)
        else:
            self.on_beat = False
        self.shelf.shelf.lit = self._song_sounds(positions) if positions else ()
        if self.playing and not self.in_song and position is None:
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)

        self.song_button.latched = self.in_song
        step = self.roll.playhead
        if self.held_note() is None and self.roll.preview is None:
            notes = self.sound().notes
            note = notes[step] if step is not None and 0 <= step < len(notes) else -1
            self.keys.lit = note if 0 <= note <= self.roll.top else None
        if step is None and self.roll.hover:
            step = self.roll.hover[0]
        if step is None:
            step = part.selection[0] if part.selection else part.caret
        if self.song_button.visible:
            # A clip can open before the shelf has had its first layout.
            inner = self.width - 2 * (1 + self.theme.pad_x)
            reserved = self.shelf.header.measure()[0] - self.shelf.caption.measure()[0]
            self.shelf.caption.text = self.theme.fit_text(
                self._song_notes(step or 0, positions),
                inner - reserved - self.theme.label_gap,
            )
        else:
            self.shelf.caption.text = self.scope(self.index.value)
        if part is self.roll:
            selected = bool(self.roll.selection)
            self.advance.enabled = not selected
            self.note_length.enabled = not selected and self.advance.value > 1
            self.note_length.disabled_hint = (
                "WRITE OR REST FILLS THE SELECTION"
                if selected
                else "CHOOSE MORE THAN ONE STEP TO SET NOTE LENGTH"
            )
            self.step_controls.visible = not selected
            self.move.visible = selected
            self.note_actions.visible = selected
            self.readout.visible = not selected
            note = self.piano_note()
            self.write_note.enabled = note is not None
            if note is None:
                self.write_note.text = "WRITE"
            else:
                pitch = note_name(note)
                self.write_note.text = f"WRITE {pitch}"
                self.write_note.hint = (
                    f"FILL SELECTED STEPS WITH {pitch}"
                    if selected
                    else f"{self.entry_mode.value} {pitch} AT THE CURSOR"
                )
            if self.roll.preview:
                return
            if self.roll.replace and step is not None and step >= self.step_count():
                self.readout.text = "END. INSERT TO EXTEND"
            elif step is not None and 0 <= step < self.step_count():
                self.readout.text = self.describe_note(step, compact=True)
            elif self.roll.tool == "select":
                self.readout.text = "CLICK END TO APPEND"
            elif not self.step_count():
                self.readout.text = (
                    "CLICK A KEY, THEN WRITE" if note is None else "OR DRAW ON THE GRID"
                )
            else:
                self.readout.text = "SELECT A ROW OR NOTES"


def step_range(first, last):
    return f"STEP {first}" if first == last else f"STEPS {first}-{last}"


def step_value(values, step, default):
    return values[step % len(values)] if values else default
