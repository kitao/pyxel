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
    sync,
)
from .common import THEME, listen_channel, number, sub_label
from .editing import EditingScreen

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
        _, levels, _, gh = self.bars.metrics()
        for level in range(0, levels + 1, max(1, levels // 4)):
            y = min(gh - level * gh // levels, gh - 1)
            g.text(0, y - 2, f"{min(level, levels - 1):2d}", theme.secondary)


class ToneScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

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
        self.mode.bind(commit=lambda *_: self.change("mode", self.mode.value))
        self.bits = NumberField(
            4, chars=2, min=1, max=16, stepper=True, hint="BITS PER SAMPLE"
        )
        self.samples = NumberField(
            32, chars=3, min=1, max=256, stepper=True, hint="NUMBER OF SAMPLES"
        )
        self.gain = NumberField(
            1.0, chars=4, min=0, max=4, kind="float", decimals=2, hint="GAIN"
        )
        self.bits.bind(commit=lambda *_: self.change("sample_bits", self.bits.value))
        self.gain.bind(commit=lambda *_: self.change("gain", self.gain.value))
        self.samples.bind(commit=lambda *_: self.resize(self.samples.value))
        self.originals = [wave for _, _, wave, _ in app.default_tones]
        self._clipboard = None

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
        self.bars.bind(draw=lambda _, values: self.change("wavetable", tuple(values)))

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
        sync(tools, "value", self.bars, "tool")
        shapes = [
            icon_button(icon, f"START FROM A {name} WAVE")
            for name, icon in (
                ("TRIANGLE", "tone0"),
                ("SQUARE", "tone1"),
                ("SAW", "saw"),
            )
        ]
        for button, shape in zip(shapes, ("triangle", "square", "saw")):
            button.bind(click=lambda _, shape=shape: self.shape(shape))
        self.revert = Button("REVERT", hint="BACK TO THE WAVE THE TONE HAD")
        self.revert.bind(
            click=lambda _: self.change("wavetable", self.originals[self.index.value])
        )
        copy, self.paste = (
            icon_button("copy", "COPY"),
            icon_button("paste", "PASTE", enabled=False),
        )
        fliph = icon_button("fliph", "REVERSE THE SELECTION")
        flipv = icon_button("flipv", "TURN THE SELECTION UPSIDE DOWN")
        self.selection_actions = (fliph, flipv)
        for button, action in (
            (copy, "copy"),
            (self.paste, "paste"),
            (fliph, "reverse"),
            (flipv, "invert"),
        ):
            button.bind(click=lambda _, action=action: self.edit_wave(action))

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
                self.revert,
                Fill(),
                copy,
                self.paste,
                Gap(),
                fliph,
                flipv,
            ],
        )
        self.add_child(panel)

        self.index.bind(value=lambda *_: self.refresh_bank())
        self.bind(
            visible=lambda _, v: self.refresh_bank() if v else self.cancel_gesture()
        )
        self.refresh_bank()

    # Public methods

    def tone(self):
        return pyxel.tones[self.index.value]

    def cancel_gesture(self):
        self.bars.cancel_drag()

    def change(self, name, value):
        self.cancel_gesture()
        before = getattr(self.tone(), name)
        if name == "wavetable":
            before = tuple(before)
        self.apply_edit((self.index.value, name), before, value)

    def restore_edit(self, target, value):
        bank, name = target
        self.index.value = bank
        if name == "wavetable":
            self.tone().wavetable[:] = value
        else:
            setattr(self.tone(), name, value)
        self._refresh_fields()

    def resize(self, size):
        wave = list(self.tone().wavetable)
        self.change("wavetable", tuple(wave[:size] + [0] * max(0, size - len(wave))))

    def shape(self, shape):
        n = len(self.tone().wavetable) or 32
        peak = (1 << self.tone().sample_bits) - 1
        if shape == "triangle":
            values = [round(peak * (1 - abs(2 * i / n - 1))) for i in range(n)]
        elif shape == "square":
            values = [peak if 2 * i < n else 0 for i in range(n)]
        else:
            values = [round(peak * i / max(1, n - 1)) for i in range(n)]
        self.change("wavetable", tuple(values))

    def edit_wave(self, action):
        self.cancel_gesture()
        values = list(self.tone().wavetable)
        a, b = self.bars.selection or (0, len(values) - 1)
        if action == "copy":
            self._clipboard = values[a : b + 1]
            self.paste.enabled = bool(self._clipboard)
            return
        if action == "paste" and self._clipboard:
            if self.bars.selection:
                count = min(b - a + 1, len(self._clipboard))
                values[a : a + count] = self._clipboard[:count]
            else:
                values = self._clipboard.copy()
        elif action == "reverse":
            values[a : b + 1] = reversed(values[a : b + 1])
        elif action == "invert":
            peak = (1 << self.tone().sample_bits) - 1
            values[a : b + 1] = [peak - min(v, peak) for v in values[a : b + 1]]
        else:
            return
        self.change("wavetable", tuple(values))

    def shortcut(self, e):
        action = self.transport.key_action(e, self.playing)
        if action:
            if not e.repeat:
                self.act(action)
            return True
        if e.alt:
            return False
        if e.control and e.key in (pyxel.KEY_C, pyxel.KEY_V):
            self.edit_wave("copy" if e.key == pyxel.KEY_C else "paste")
            return True
        if not e.control and e.key in (pyxel.KEY_S, pyxel.KEY_P, pyxel.KEY_ESCAPE):
            self.cancel_gesture()
            if e.key == pyxel.KEY_ESCAPE:
                self.bars.selection = None
            else:
                self.bars.tool = "select" if e.key == pyxel.KEY_S else "pencil"
            return True
        return super().shortcut(e)

    def listen(self, note):
        self.test_note = self.keys.lit = note
        self.play()

    def play(self):
        if not pyxel.channels:
            self.show_message("NO PLAYBACK CHANNELS")
            return
        sound = pyxel.Sound()
        sound.set_notes(sample.note_name(self.test_note))
        sound.tones[:] = [self.index.value]
        sound.volumes[:] = [6]
        sound.speed = 60
        pyxel.play(listen_channel(), sound, loop=self.looping)
        self.playing = True
        self.transport.show(playing=True, looping=self.looping)

    def act(self, name):
        if name == "play":
            self.play()
            return
        if name == "stop":
            if pyxel.channels:
                pyxel.stop(listen_channel())
            self.playing = False
        elif name == "loop":
            self.looping = not self.looping
        self.transport.show(playing=self.playing, looping=self.looping)

    def open_sound(self, k):
        self.app.screens["sound"].index.value = k
        self.app.jump("sound", f"TONE {self.index.value}")

    def view_fields(self):
        return (self.index,)

    def status(self):
        tone = self.tone()
        text = f"TONE {self.index.value} (SESSION ONLY)   "
        sel = self.bars.selection
        if sel:
            wave = list(tone.wavetable)
            return text + (
                f"SAMPLES {sel[0]}-{sel[1]} SELECTED   "
                f"VALUES {wave[sel[0]]}-{wave[sel[1]]}"
            )
        return text + f"{len(tone.wavetable)} SAMPLES  {tone.sample_bits}-BIT"

    # Helpers

    def _refresh_fields(self):
        tone = self.tone()
        self.name.text = sample.TONE_NAMES.get(self.index.value, "CUSTOM")
        self.mode.value = tone.mode
        self.bits.value = tone.sample_bits
        self.samples.value = len(tone.wavetable)
        self.gain.value = tone.gain
        if self.bars.selection and self.bars.selection[1] >= len(tone.wavetable):
            self.bars.selection = None
        self.revert.enabled = tuple(tone.wavetable) != self.originals[self.index.value]

    def refresh_bank(self):
        self.cancel_gesture()
        if self.playing:
            self.act("stop")
        self.bars.selection = None
        self._refresh_fields()
        users = [
            k
            for k, sound in enumerate(pyxel.sounds)
            if any(
                n >= 0 and t == self.index.value
                for n, t in zip(
                    sound.notes, sample.expand(sound.tones, len(sound.notes), 0)
                )
            )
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

        if self.playing and (
            not pyxel.channels or pyxel.play_pos(listen_channel()) is None
        ):
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)
