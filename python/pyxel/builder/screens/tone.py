import pyxel

from .. import sample
from ..parts.audio import PianoKeys, WaveBars
from ..parts.chrome import Transport, icon_button
from ..parts.icons import ICONS
from ..ui import (
    Button,
    Column,
    DropDown,
    Fill,
    Gap,
    Label,
    Link,
    NumberField,
    Panel,
    Row,
    ToolGroup,
    Widget,
)
from .common import THEME, Screen, number, sub_label

LEVELS_LEFT = 14  # The level numbers, then the bars
MODES = ["WAVE", "NOISE S", "NOISE L"]


# Level numbers beside WaveBars, at the bars' grid lines.
class LevelScale(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, bars, **kw):
        super().__init__(width=LEVELS_LEFT, **kw)
        self.bars = bars

    def on_draw(self, g):
        theme = self.theme
        _, levels, _, lh = self.bars.metrics()
        gh = lh * levels
        for level in range(0, levels + 1, max(1, levels // 4)):
            y = min(gh - level * lh, gh - 1)
            g.text(0, y - 2, f"{min(level, levels - 1):2d}", theme.secondary)


class ToneScreen(Screen):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = number(0, len(pyxel.tones) - 1, "TONE NUMBER")
        self.name = sub_label()

        self.mode = DropDown(
            list(range(len(MODES))),
            value=0,
            format=lambda m: MODES[m] if 0 <= m < len(MODES) else "?",
            width=THEME.long_width,
            hint="WAVEFORM OR NOISE",
        )
        self.mode.bind(commit=lambda *_: self.not_in_mock("CHANGING THE MODE"))
        self.bits = NumberField(
            4, chars=2, min=1, max=16, stepper=True, hint="BITS PER SAMPLE"
        )
        self.samples = NumberField(
            32, chars=3, min=1, max=256, stepper=True, hint="NUMBER OF SAMPLES"
        )
        self.gain = NumberField(
            1.0, chars=4, min=0, max=4, kind="float", decimals=2, hint="GAIN"
        )
        for field, what in (
            (self.bits, "BITS"),
            (self.samples, "NUMBER OF SAMPLES"),
            (self.gain, "GAIN"),
        ):
            field.bind(
                commit=lambda *_, what=what: self.not_in_mock(f"CHANGING THE {what}")
            )

        self.transport = Transport(with_cursor=False)
        self.playing, self.looping = False, True
        self.transport.show(playing=False, looping=True)
        self.transport.bind(act=lambda _, name: self.act(name))

        self.bars = WaveBars(
            lambda: list(self.tone().wavetable),
            lambda: 2 ** self.tone().sample_bits,
            grow=1,
            align_self="stretch",
        )
        self.bars.bind(draw=lambda _: self.not_in_mock("DRAWING THE WAVE"))

        self.test_note = 33
        self.keys = PianoKeys(
            12, 47, key_length=12, vertical=False, hint="{note}: CLICK TO LISTEN"
        )
        self.keys.lit = self.test_note
        self.keys.bind(note=lambda _, note: self.listen(note))
        self.users = Column(gap=0)

        tools = ToolGroup(
            [
                ("select", ICONS["select"], "SELECT SAMPLES (S)"),
                ("pencil", ICONS["pencil"], "DRAW THE WAVE (P)"),
            ],
            value="pencil",
            vertical=False,
        )
        tools.bind(value=lambda _, tool: setattr(self.bars, "tool", tool))
        shapes = [
            icon_button(icon, f"START FROM A {name} WAVE")
            for name, icon in (
                ("TRIANGLE", "tone0"),
                ("SQUARE", "tone1"),
                ("SAW", "saw"),
            )
        ]
        for button in shapes:
            button.bind(click=lambda b: self.not_in_mock(b.hint.split("FROM A ")[1]))
        revert = Button("REVERT", hint="BACK TO THE WAVE THE TONE HAD", enabled=False)
        copy, paste = icon_button("copy", "COPY"), icon_button("paste", "PASTE")
        fliph = icon_button("fliph", "REVERSE THE SELECTION")
        flipv = icon_button("flipv", "TURN THE SELECTION UPSIDE DOWN")
        self.selection_actions = (fliph, flipv)
        for button in (copy, paste, fliph, flipv):
            button.bind(click=lambda b: self.not_in_mock(b.hint))

        body = Column(
            Row(LevelScale(self.bars), self.bars, gap=0, align="stretch", grow=1),
            Gap(6),
            Row(
                Label("KEY", width=LEVELS_LEFT, height=26),
                self.keys,
                Gap(9),
                self.users,
                gap=0,
            ),
        )
        panel = Panel(
            "TONE",
            body,
            header=[
                self.index,
                self.name,
                Gap(),
                Label("MODE"),
                self.mode,
                Gap(),
                Label("BITS"),
                self.bits,
                Gap(),
                Label("SAMPLES"),
                self.samples,
                Gap(),
                Label("GAIN"),
                self.gain,
                Fill(),
                self.transport,
            ],
            footer=[
                tools,
                Gap(),
                Label("SHAPE"),
                *shapes,
                Gap(),
                revert,
                Fill(),
                copy,
                paste,
                Gap(),
                fliph,
                flipv,
            ],
        )
        self.add_child(panel)

        self.index.bind(value=lambda *_: self._show_tone())
        self._show_tone()

    # Public methods

    def tone(self):
        return pyxel.tones[self.index.value]

    def listen(self, note):
        self.test_note = self.keys.lit = note
        self.play()

    def play(self):
        sound = pyxel.Sound()
        sound.set_notes(sample.note_name(self.test_note))
        sound.tones[:] = [self.index.value]
        sound.volumes[:] = [6]
        sound.speed = 60
        pyxel.play(3, sound, loop=self.looping)
        self.playing = True
        self.transport.show(playing=True, looping=self.looping)

    def act(self, name):
        if name == "play":
            self.play()
            return
        if name == "stop":
            pyxel.stop(3)
            self.playing = False
        elif name == "loop":
            self.looping = not self.looping
        self.transport.show(playing=self.playing, looping=self.looping)

    def open_sound(self, k):
        self.app.screens["sound"].index.value = k
        self.app.jump("sound", f"TONE {self.index.value}")

    def status(self):
        tone = self.tone()
        text = f"TONE {self.index.value}   "
        sel = self.bars.selection
        if sel:
            wave = list(tone.wavetable)
            return text + (
                f"SAMPLES {sel[0]}-{sel[1]} SELECTED   "
                f"VALUES {wave[sel[0]]}-{wave[sel[1]]}"
            )
        return text + f"{len(tone.wavetable)} SAMPLES  {tone.sample_bits}-BIT"

    # Helpers

    def _show_tone(self):
        tone = self.tone()
        self.name.text = sample.TONE_NAMES.get(self.index.value, "CUSTOM")
        self.mode.value = tone.mode
        self.bits.value = tone.sample_bits
        self.samples.value = len(tone.wavetable)
        self.gain.value = tone.gain
        self.bars.selection = None

        users = [
            k
            for k, sound in enumerate(pyxel.sounds)
            if any(note >= 0 for note in sound.notes)
            and self.index.value in sample.steps(sound)[1]
        ]
        self.users.clear_children()
        self.users.add_child(Label(f"USED IN {len(users)} SOUNDS", height=8))
        links = Row(gap=8)
        for k in users[:4]:
            link = Link(
                f"SOUND {k}", color=THEME.secondary, hint=f"OPEN SOUND {k}", height=8
            )
            link.bind(click=lambda _, k=k: self.open_sound(k))
            links.add_child(link)
        self.users.add_child(links)

    # Event handlers

    def on_update(self):
        for button in self.selection_actions:
            button.enabled = self.bars.selection is not None

        if self.playing and pyxel.play_pos(3) is None:
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)
