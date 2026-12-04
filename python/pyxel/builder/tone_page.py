import pyxel

from .components import Surface, button, choice, label, number, panel, tool_group
from .piano_keyboard import PianoKeyboard
from .ui import Widget


class TonePage(Widget):
    paint_outset = (1, 1)
    overflow_shadow = True

    def __init__(self, app):
        super().__init__(0, 0, 480, 315, name="tone")
        self.app = app
        self.bank = 0
        self.original_waves = {}
        self.tool = "pencil"
        self.loop = True
        self.selection = None
        p = panel(self, 4, 0, 472, 315, "Tone")
        h, b = p.header, p.body
        self.bank_field = number(
            h, 25, 4, 0, 0, len(pyxel.tones) - 1, self.set_bank, name="Tone"
        )
        self.tone_name = label(h, 52, 4, "TRIANGLE", color=5, width=34)
        self.settings_row = h.add_widget(Widget(91, 4, 260, 16))
        row = self.settings_row
        label(row, 0, 0, "MODE")
        self.mode = choice(
            row,
            19,
            0,
            [(0, "WAVE"), (1, "NOISE S"), (2, "NOISE L")],
            0,
            self.preview_mode,
            width=47,
        )
        self.settings = {}
        for key, x, fx, fw, v, hi in (
            ("BITS", 165, 184, 13, 4, 16),
            ("SAMPLES", 213, 244, 17, 32, 256),
            ("GAIN", 277, 296, 21, 1.0, 4),
        ):
            label(row, x - 91, 0, key)
            self.settings[key] = number(
                row,
                fx - 91,
                0,
                v,
                0 if key == "GAIN" else 1,
                hi,
                lambda v: app.message("TONE PREVIEW"),
                width=fw,
                step=key != "GAIN",
                decimals=2 if key == "GAIN" else 0,
            )
        for i, k in enumerate(("play", "stop", "loop")):
            control = button(h, 419 + i * 16, 4, lambda k=k: self.transport(k), icon=k)
            if k == "loop":
                self.loop_button = control
                control.latched = True
        self.curve = b.add_widget(
            Surface(19, 3, 418, 226, self.paint, action=self.edit, name="Waveform")
        )
        self.axis = [label(b, 6, 0, "", width=16, color=5, height=7) for _ in range(5)]
        self.key_label = label(b, 6, 239, "KEY")
        self.keys = b.add_widget(PianoKeyboard(20, 234, 253, 26, test_note=33))
        self.links = b.add_widget(Widget(282, 234, 183, 24))
        tool_group(
            b,
            6,
            274,
            ("select", "pencil"),
            self.tool,
            lambda k: setattr(self, "tool", k),
            vertical=False,
        )
        label(b, 43, 274, "SHAPE")
        self.wave_actions = []
        for i, k in enumerate(("tone0", "tone1", "saw")):
            self.wave_actions.append(
                button(b, 66 + i * 16, 274, lambda i=i: self.preset(i), icon=k)
            )
        self.revert = button(
            b,
            121,
            274,
            lambda: self.replace_wave(self.initial),
            text="REVERT",
            width=47,
        )
        self.transforms = []
        for x, k in zip((396, 412, 435, 451), ("copy", "paste", "fliph", "flipv")):
            act = button(
                b,
                x,
                274,
                lambda k=k: (
                    self.flip(k)
                    if k.startswith("flip")
                    else app.message(k.upper() + " PREVIEW")
                ),
                icon=k,
            )
            if k.startswith("flip"):
                self.transforms.append(act)
            else:
                self.wave_actions.append(act)
        self.bind(visible=self._visible_changed)
        self.set_bank(0)

    def _visible_changed(self, _, visible):
        if not visible:
            self.keys.silence("preview")

    def sync_actions(self):
        self.revert.enabled = self.wave != self.initial
        for control in self.transforms:
            control.enabled = self.selection is not None

    def preview_mode(self, value):
        actual = pyxel.tones[self.bank].mode
        if value != actual:
            self.mode.value = actual
            self.app.message("TONE MODE PREVIEW")

    def transport(self, action):
        if action == "loop":
            self.loop = not self.loop
            self.loop_button.latched = self.loop
        elif action == "stop":
            self.keys.silence("preview")
        else:
            self.keys.play_note(
                "preview",
                self.keys.test_note,
                loop=self.loop,
                volume=4 if self.loop else 6,
                speed=30 if self.loop else 60,
            )

    def refresh_counts(self):
        self.bank_field.max = len(pyxel.tones) - 1
        self.original_waves = {
            i: wave for i, wave in self.original_waves.items() if i < len(pyxel.tones)
        }
        if self.bank > self.bank_field.max:
            self.set_bank(self.bank_field.max)

    def refresh_links(self):
        for child in tuple(self.links.children):
            self.links.remove_widget(child)
        users = [
            k
            for k, s in enumerate(pyxel.sounds)
            if any(
                n >= 0 and self.bank == (s.tones[i % len(s.tones)] if s.tones else 0)
                for i, n in enumerate(s.notes)
            )
        ]
        label(self.links, 0, 0, f"USED IN {len(users)} SOUNDS", height=9)
        x = 0
        for k in users[:4]:
            text = f"SOUND {k}"
            width = len(text) * 4 - 1
            btn = button(
                self.links,
                x,
                8,
                lambda k=k: self.open_user(k),
                text=text,
                width=width,
                height=9,
                flat=True,
            )
            btn.text_color = 5
            x += width + 8

    def open_user(self, k):
        self.app.jump("sound")
        self.app.page.set_bank(k)

    def set_bank(self, v):
        self.bank = self.keys.tone = self.bank_field.value = v
        tone = pyxel.tones[v]
        self.wave = list(tone.wavetable)
        self.initial = self.original_waves.setdefault(v, self.wave.copy())
        self.selection = None
        self.levels = 1 << tone.sample_bits
        self.mode.value = tone.mode
        self.settings["BITS"].value = tone.sample_bits
        self.settings["SAMPLES"].value = len(self.wave)
        self.settings["GAIN"].value = tone.gain
        name = ("TRIANGLE", "SQUARE", "PULSE", "NOISE")[v] if v < 4 else "CUSTOM"
        self.tone_name.text = name
        self.settings_row.x = 91 + 4 * (len(name) - 8)
        self.noise = tone.mode != 0 or not self.wave
        if self.noise:
            width, height = 446, 40
        else:
            width = max(1, 446 // len(self.wave)) * len(self.wave)
            height = min(232, max(1, 232 // self.levels) * self.levels)
        self.curve.width, self.curve.height = width + 2, height + 2
        self.curve.interactive = self.curve.focusable = not self.noise
        marks = range(self.levels, -1, -max(1, self.levels // 4))
        for i, axis in enumerate(self.axis):
            axis.visible = not self.noise and i < len(marks)
            if axis.visible:
                value = marks[i]
                axis.text = f"{min(self.levels - 1, value):2}"
                axis.y = 1 + min(
                    height - 1, (self.levels - value) * height // self.levels
                )
        self.keys.y = self.links.y = height + 10
        self.key_label.y = self.keys.y + 5
        for control in self.wave_actions:
            control.enabled = not self.noise
        self.refresh_links()
        self.sync_actions()

    def replace_wave(self, samples):
        if self.wave == samples:
            return
        self.wave = list(samples)
        pyxel.tones[self.bank].wavetable[:] = self.wave
        self.app.modified = True
        self.sync_actions()

    def flip(self, direction):
        if self.selection is None:
            return
        a, b = self.selection
        samples = self.wave.copy()
        part = samples[a : b + 1]
        samples[a : b + 1] = (
            part[::-1]
            if direction == "fliph"
            else [self.levels - 1 - min(v, self.levels - 1) for v in part]
        )
        self.replace_wave(samples)

    def preset(self, i):
        n = len(self.wave)
        top = self.levels - 1
        if i == 0:
            samples = [round(top * (1 - abs(2 * k / n - 1))) for k in range(n)]
        elif i == 1:
            samples = [top if k < n // 2 else 0 for k in range(n)]
        else:
            samples = [round(top * k / max(1, n - 1)) for k in range(n)]
        self.replace_wave(samples)

    def edit(self, e, w):
        if not self.wave:
            return
        index = max(
            0, min(len(self.wave) - 1, (e.x - 1) * len(self.wave) // (w.width - 2))
        )
        if self.tool == "pencil":
            value = max(
                0,
                min(
                    self.levels - 1,
                    self.levels - 1 - (e.y - 1) * self.levels // (w.height - 2),
                ),
            )
            first = index if e.kind == "pointer_down" else self.start
            left, right = sorted((first, index))
            samples = self.wave.copy()
            samples[left : right + 1] = [value] * (right - left + 1)
            self.replace_wave(samples)
            self.start = index
        elif e.kind == "pointer_down":
            self.start = index
            self.selection = (index, index)
        else:
            self.selection = tuple(sorted((self.start, index)))
        self.sync_actions()

    def paint(self, c, w):
        width, height = w.width - 2, w.height - 2
        if self.noise:
            c.frame(1, 1, width, height, 7, 13)
            c.text(
                9, 18, "NOISE TONES HAVE NO WAVEFORM TO DRAW. USE MODE TO SWITCH.", 5
            )
            return
        c.frame(0, 0, w.width, w.height, 7, 1, 0)
        for lv in range(0, self.levels + 1, max(1, self.levels // 4)):
            y = min(height, 1 + height - lv * height // self.levels)
            c.line(1, y, width, y, 13)
        if not self.wave:
            return
        step = width // len(self.wave)
        for i in range(0, len(self.wave), 8):
            c.line(1 + i * step, 1, 1 + i * step, height, 13)
        if self.selection:
            a, b = self.selection
            c.rect(1 + a * step, 1, (b - a + 1) * step, height, 6)
        for i, v in enumerate(self.wave):
            x = 2 + i * step
            bar = (min(v, self.levels - 1) + 1) * height // self.levels
            y = 1 + height - bar
            c.rect(x, y, step - 1, bar, 3)
            c.line(x, y, x + step - 2, y, 1)

    def status(self):
        if self.selection is not None:
            a, b = self.selection
            return f"TONE {self.bank}   SAMPLES {a}-{b} SELECTED   VALUES {self.wave[a]}-{self.wave[b]}"
        return f"TONE {self.bank}   {len(self.wave)} SAMPLES  {pyxel.tones[self.bank].sample_bits}-BIT"
