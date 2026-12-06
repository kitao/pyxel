import pyxel

from .. import sample
from ..parts.audio import NoteRoll, OctaveBar, PianoKeys, Ruler, StepRow
from ..parts.chrome import Transport, icon_button
from ..parts.icons import ICONS
from ..ui import (
    Column,
    DropDown,
    Fill,
    Gap,
    Label,
    Panel,
    Row,
    ScrollView,
    ToolGroup,
    Tray,
    sync,
)
from .common import THEME, Screen, number, sounds_panel, spacer, sub_label

ZOOM_PITCH = {"1X": 4, "2X": 8, "4X": 16}  # Pixels per step
ROW_HEIGHT = 4  # Pixels per note in the roll
KEYS_LEFT = 3 + 1  # The octave bar, then a pixel of air
ROLL_LEFT = KEYS_LEFT + 13 + 4  # The keys, then air before the roll's well
LISTEN_CHANNEL = 3  # Apart from channel 0, which plays the sound


class SoundScreen(Screen):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = number(4, len(pyxel.sounds) - 1, "SOUND NUMBER")
        self.speed = number(30, 99, "SPEED: 1/120 S PER STEP (1-99)")
        self.speed.min = 1
        self.speed.bind(commit=lambda *_: self.not_in_mock("CHANGING THE SPEED"))
        self.length = sub_label()
        self.transport = Transport()
        self.transport.bind(act=lambda _, name: self.act(name))
        self.playing = self.looping = False

        zoom = DropDown(
            list(ZOOM_PITCH), value="2X", hint="TIME ZOOM (DOES NOT CHANGE THE SPEED)"
        )

        self.roll = NoteRoll(self.roll_notes, self.step_count, row=ROW_HEIGHT)
        roll_view = ScrollView(
            self.roll,
            grow=1,
            align_self="stretch",
            face=THEME.face,
            unit=(8, ROW_HEIGHT),
        )
        self.roll_view = roll_view

        self.keys = PianoKeys(
            0,
            59,
            key_length=ROW_HEIGHT,
            hold=True,
            hint="{note}: HOLD TO LISTEN, SLIDE ACROSS KEYS",
        )
        self.keys.bind(held=lambda _, note: self.listen(note))
        sync(roll_view, "scroll_y", self.keys, "scroll_y")
        octave = OctaveBar(59, key_length=ROW_HEIGHT)
        octave.hint = lambda: (
            f"KEYBOARD OCTAVES {octave.first}-{octave.first + 1}: CLICK TO MOVE"
        )
        sync(roll_view, "scroll_y", octave, "scroll_y")
        self.octave = octave

        ruler = Ruler(str, end=self.step_count, grow=1)
        self.rows = {
            "tone": StepRow(self.step_count, self.paint_tone, row_height=7, grow=1),
            "vol": StepRow(self.step_count, self.paint_volume, row_height=9, grow=1),
            "fx": StepRow(self.step_count, self.paint_fx, row_height=7, grow=1),
        }
        for part in (ruler, *self.rows.values()):
            sync(roll_view, "scroll_x", part, "scroll_x")
        for part in (self.roll, ruler, *self.rows.values()):
            zoom.bind(
                value=lambda _, z, part=part: setattr(part, "pitch", ZOOM_PITCH[z])
            )
        zoom.bind(
            value=lambda _, z: setattr(roll_view, "unit", (ZOOM_PITCH[z], ROW_HEIGHT))
        )
        for part in (self.roll, *self.rows.values()):
            part.bind(caret=self.__on_mark_change)
            part.bind(selection=self.__on_mark_change)
        self.roll.bind(write=lambda _, step, note: self.not_in_mock("WRITING NOTES"))
        self.roll.bind(pick=lambda _, step: self.pick(step))

        body = Column(
            Row(
                Gap(ROLL_LEFT + 1),
                ruler,
                spacer(width=THEME.scroll_gap + THEME.track + 1),
                gap=0,
            ),
            Gap(2),
            Row(octave, Gap(1), self.keys, Gap(4), roll_view, align="stretch", grow=1),
            self._attribute("TONE", self.rows["tone"]),
            Gap(2),
            self._attribute("VOL", self.rows["vol"]),
            Gap(2),
            self._attribute("FX", self.rows["fx"]),
        )

        tools = ToolGroup(
            [
                ("select", ICONS["select"], "SELECT STEPS, OR SHIFT-DRAG"),
                ("pencil", ICONS["pencil"], "WRITE NOTES"),
                ("pick", ICONS["pick"], "PICK A NOTE STYLE, OR RIGHT-CLICK"),
            ],
            value="pencil",
            vertical=False,
        )
        sync(tools, "value", self.roll, "tool")
        tone = Tray(4, 12, paint_tone_cell, selected=1, mark=False)
        tone.cell_hint = lambda i: f"TONE {sample.TONE_NAMES[i]}"
        volume = Tray(8, 12, paint_volume_cell, selected=3, mark=False)
        volume.cell_hint = lambda i: f"VOLUME {i} (KEY {i})"
        fx = Tray(6, 12, paint_fx_cell, selected=2, mark=False)
        fx.cell_hint = lambda i: f"EFFECT {sample.FX_NAMES[i]}"
        self.trays = {"tone": tone, "vol": volume, "fx": fx}

        self.source = icon_button(
            "source", "EDIT THIS TONE IN TONE (ADV)", visible=False
        )
        self.source.bind(click=lambda _: self.open_tone())
        actions = [
            icon_button("copy", "COPY (CTRL+C)"),
            icon_button("cut", "CUT (CTRL+X)"),
            icon_button("paste", "PASTE (CTRL+V)"),
            Gap(),
            icon_button(
                "down", "DOWN A SEMITONE (CTRL+D), HOLD TO REPEAT", repeat=True
            ),
            icon_button("up", "UP A SEMITONE (CTRL+U), HOLD TO REPEAT", repeat=True),
        ]
        for button in actions:
            if not isinstance(button, Gap):
                button.bind(click=lambda b: self.not_in_mock(b.hint.split(" (")[0]))
        self.selection_actions = [actions[0], actions[1], actions[4], actions[5]]

        footer = [
            tools,
            Gap(),
            Label("TONE"),
            tone,
            Gap(),
            Label("VOL"),
            volume,
            Gap(),
            Label("FX"),
            fx,
            Fill(),
            self.source,
            Gap(),
            *actions,
        ]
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
                zoom,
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
                + ("  (EMPTY)" if not pyxel.sounds[k].notes else "")
            ),
        )
        self.shelf.shelf.bind(activate=lambda _, k: setattr(self.index, "value", k))
        self.add_child(Column(panel, self.shelf))

        self.index.bind(value=lambda *_: self._show_sound())
        self.bind(adv=lambda _, adv: setattr(self.source, "visible", adv))
        self._show_sound()
        self.roll.selection = (8, 15)

    # Public methods

    def sound(self):
        return pyxel.sounds[self.index.value]

    def step_count(self):
        return len(self.sound().notes)

    # Sound a held key in the note style of the trays until it is let go
    def listen(self, note):
        self.keys.lit = note
        if note is None:
            pyxel.stop(LISTEN_CHANNEL)
            return
        sound = pyxel.Sound()
        sound.set_notes(sample.note_name(note))
        sound.tones[:] = [self.trays["tone"].selected]
        sound.volumes[:] = [self.trays["vol"].selected]
        sound.effects[:] = [self.trays["fx"].selected]
        sound.speed = self.sound().speed
        pyxel.play(LISTEN_CHANNEL, sound, loop=True)

    # Take the tone, volume, and effect of a step into the trays
    def pick(self, step):
        _, tones, volumes, effects = sample.steps(self.sound())
        for name, value in (
            ("tone", tones[step]),
            ("vol", volumes[step]),
            ("fx", effects[step]),
        ):
            tray = self.trays[name]
            if 0 <= value < tray.count:
                tray.selected = value
        self.show_message(f"PICKED THE NOTE STYLE OF STEP {step}")

    def act(self, name):
        if name in ("play", "playcur"):
            pyxel.play(0, self.index.value, loop=self.looping)
            self.playing = True
        elif name == "stop":
            pyxel.stop(0)
            self.playing = False
        elif name == "loop":
            self.looping = not self.looping
        self.transport.show(playing=self.playing, looping=self.looping)

    def open_tone(self):
        self.app.screens["tone"].index.value = self.trays["tone"].selected or 0
        self.app.jump("tone", f"SOUND {self.index.value}")

    def status(self):
        text = f"SOUND {self.index.value}   "
        sel = self.roll.selection
        if sel:
            a, b = sel
            notes = [n for n in sample.steps(self.sound())[0][a : b + 1] if n >= 0]
            text += f"NOTES {a}-{b} SELECTED"
            if notes:
                text += (
                    f"   {sample.note_name(min(notes))}-{sample.note_name(max(notes))}"
                )
            return text
        return text + f"KEYBOARD OCTAVE {self.octave.first}-{self.octave.first + 1}"

    # Helpers

    def _attribute(self, name, row):
        return Row(
            Label(name, width=ROLL_LEFT, height=row.row_height + 2),
            row,
            spacer(width=THEME.scroll_gap + THEME.track),
            gap=0,
        )

    def roll_notes(self):
        notes, tones, _, _ = sample.steps(self.sound())
        return [
            (note, sample.TONE_COLORS.get(tone, 1)) for note, tone in zip(notes, tones)
        ]

    def _show_sound(self):
        sound = self.sound()
        n = len(sound.notes)
        self.speed.value = sound.speed
        self.length.text = f"{n} STEPS  {n * sound.speed / 120:.1f} SEC"
        self.shelf.shelf.current = self.index.value
        used = sample.used_sounds()
        self.shelf.caption.text = f"{len(used)} USED IN MUSIC"
        for part in (self.roll, *self.rows.values()):
            part.selection = part.caret = None
        self.roll_view.scroll_to(0, 0)

    # Event handlers

    # One caret or selection at a time across the roll and the attribute rows
    def __on_mark_change(self, owner, mark):
        if mark is None:
            return
        for part in (self.roll, *self.rows.values()):
            if part is not owner:
                part.selection = part.caret = None

    def on_update(self):
        has = self.roll.selection is not None
        for button in self.selection_actions:
            button.enabled = has

        if self.playing and pyxel.play_pos(0) is None:
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)

    # Drawing

    def paint_tone(self, g, i, x, y, w, h):
        tone = sample.steps(self.sound())[1][i]
        if tone in sample.TONE_COLORS:
            g.icon_in(x, y, w, h, ICONS[f"tone{tone}"], sample.TONE_COLORS[tone])
        else:
            paint_unknown(g, x, y, w, h)

    def paint_volume(self, g, i, x, y, w, h):
        volume = sample.steps(self.sound())[2][i]
        if 0 <= volume <= 7:
            g.rect(x + 1, y + h - 1 - volume, max(1, w - 2), volume, g.theme.ink)
        else:
            paint_unknown(g, x, y, w, h)

    def paint_fx(self, g, i, x, y, w, h):
        fx = sample.steps(self.sound())[3][i]
        if fx in sample.FX_NAMES:
            g.icon_in(x, y, w, h, ICONS[f"fx{fx}"], g.theme.ink)
        else:
            paint_unknown(g, x, y, w, h)


def paint_tone_cell(g, i, x, y, w, h, state):
    theme = g.theme
    if state.selected:
        g.rect(x, y, w, h, theme.ink)
    color = theme.face if state.selected else sample.TONE_COLORS.get(i, theme.ink)
    g.icon_in(x, y, w, h, ICONS[f"tone{i}"], color)


def paint_volume_cell(g, i, x, y, w, h, state):
    theme = g.theme
    if state.selected:
        g.rect(x, y, w, h, theme.ink)
    if i == 0:
        g.hline(x + 2, y + h - 3, w - 4, theme.face if state.selected else theme.muted)
    else:
        g.rect(
            x + 3, y + h - 2 - i, w - 6, i, theme.face if state.selected else theme.ink
        )


def paint_fx_cell(g, i, x, y, w, h, state):
    theme = g.theme
    if state.selected:
        g.rect(x, y, w, h, theme.ink)
    g.icon_in(x, y, w, h, ICONS[f"fx{i}"], theme.face if state.selected else theme.ink)


# A step value the Builder does not offer, shown without changing it
def paint_unknown(g, x, y, w, h):
    theme = g.theme
    g.text(
        x + (w - theme.text_width("?") + 1) // 2,
        y + (h - theme.text_height) // 2,
        "?",
        theme.ink,
    )
