import pyxel

from .audio import SequencerPage, draw_ruler
from .components import Surface, button, label, number, tool_group, viewport
from .icons import ICONS
from .piano_keyboard import PianoKeyboard
from .sound_shelf import TONE_COLORS
from .ui import SelectionGrid

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
NOTE_KEYS = tuple(getattr(pyxel, "KEY_" + key) for key in "ZSXDCVGBHNJMQ2W3ER5T6Y7U")


def note_name(n):
    return f"{NOTE_NAMES[n % 12]}{n // 12}"


class SoundPage(SequencerPage):
    def __init__(self, app):
        super().__init__(
            app,
            "sound",
            bank=min(4, len(pyxel.sounds) - 1),
            bank_count=len(pyxel.sounds),
            zoom=2,
        )
        self.cursor = 16
        self.note_range = (8, 15)
        self.tool = "pencil"
        label(self.editor.header, 62, 4, "SPEED")
        self.speed = number(
            self.editor.header,
            85,
            4,
            pyxel.sounds[self.bank].speed,
            1,
            999,
            lambda v: self.app.message(f"SPEED {v}"),
            name="Speed",
        )
        self.description = label(self.editor.header, 114, 4, "", width=110, color=5)
        self.update_description()
        self.add_transport()
        self.build_sound()
        self.add_shelf(current=self.bank, usage="MUSIC")
        self.shelf.grid.bind(on_select=lambda _, value: self.set_bank(value))
        self.refresh_counts()

    def set_bank(self, v):
        self.bank_field.value = self.bank = v
        self.speed.value = pyxel.sounds[v].speed
        self.shelf.grid.value = v
        self.update_description()
        self.cursor = 0
        self.sync_extent()

    def update_description(self):
        sound = pyxel.sounds[self.bank]
        self.description.text = (
            f"{len(sound.notes)} STEPS  {len(sound.notes) * sound.speed / 120:.1f} SEC"
        )

    def refresh_counts(self):
        self.update_bank_limit(len(pyxel.sounds))
        self.shelf.set_used(
            {n for music in pyxel.musics for seq in music.seqs for n in seq}
        )
        self.shelf.refresh_counts()
        self.resize_editor()

    def layout_timeline(self, extra):
        available = 92 + extra
        remainder = available % 4
        top = 14 + remainder
        height = available - remainder
        self.keyboard.y = self.octave_bar.y = top + 1
        self.octave_bar.height = height
        self.keyboard.height = height - 4
        self.rest.y = self.keyboard.y + self.keyboard.height
        self.size_view(top, height)
        self.sync_extent()

    def sync_extent(self):
        self.set_extent((len(pyxel.sounds[self.bank].notes) + 16) * 4 * self.zoom, 244)

    def play(self, from_cursor=False):
        sec = self.cursor * pyxel.sounds[self.bank].speed / 120 if from_cursor else 0.0
        pyxel.play(0, self.bank, sec=sec, loop=self.loop)
        self.start_playback(sec)

    def ruler(self, c, w):
        sound = pyxel.sounds[self.bank]
        scale = 4 * self.zoom
        draw_ruler(
            c,
            w.width,
            self.timeline.scroll_x,
            scale,
            8,
            str,
            end=len(sound.notes) * scale,
            playhead=self.play_position() * 120 / sound.speed * scale
            if self.playing
            else None,
        )

    def shortcut_down(self, event):
        if event.control or event.alt:
            return False
        if event.key in (pyxel.KEY_PAGEUP, pyxel.KEY_PAGEDOWN):
            self.octave = max(
                0, min(3, self.octave + (1 if event.key == pyxel.KEY_PAGEUP else -1))
            )
            return True
        if event.key == pyxel.KEY_A:
            if not event.repeat:
                self.keyboard.play_note(("key", event.key), -1)
            return True
        if event.key in NOTE_KEYS:
            if not event.repeat:
                self.keyboard.play_note(
                    ("key", event.key), self.octave * 12 + NOTE_KEYS.index(event.key)
                )
            return True
        if event.key in (pyxel.KEY_RETURN, pyxel.KEY_KP_ENTER) and self.keyboard.notes:
            self.cursor = min(self.cursor + 1, len(pyxel.sounds[self.bank].notes))
            self.app.message(f"NOTE ENTRY AT STEP {self.cursor}")
            return True
        return False

    def shortcut_up(self, event):
        if event.key not in NOTE_KEYS and event.key != pyxel.KEY_A:
            return False
        self.keyboard.silence(("key", event.key))
        return True

    def build_sound(self):
        b = self.editor.body
        b.add_widget(Surface(28, 4, 429, 7, self.ruler))
        self.timeline, self.timeline_content = viewport(
            b, 27, 14, 429, 92, 800, 244, self.roll, self.point_note, name="Piano roll"
        )
        self.timeline.fixed_bottom = 4
        self.keyboard = b.add_widget(PianoKeyboard(10, 15, 13, 88, roll=self.timeline))
        self.octave = 2
        self.octave_bar = b.add_widget(
            Surface(6, 15, 3, 92, self.octaves, action=self.pick_octave)
        )
        self.rest = b.add_widget(
            Surface(
                10,
                103,
                13,
                4,
                lambda c, w: (c.rect(0, 0, 13, 4, 7), c.rect(2, 1, 9, 2, 5)),
            )
        )
        footer = self.add_footer(63)
        for i, (name, y, height) in enumerate(
            (("TONE", 7, 7), ("VOL", 18, 9), ("FX", 31, 7))
        ):
            label(footer, 6, y + (height - 5) // 2 - 5, name)
            footer.add_widget(
                Surface(
                    27,
                    y - 1,
                    431,
                    height + 2,
                    lambda c, w, k=i: self.attributes(c, w, k),
                    action=self.point_attribute,
                    name=name,
                )
            )
        tool_group(
            footer,
            6,
            44,
            ("select", "pencil", "pick"),
            self.tool,
            lambda k: setattr(self, "tool", k),
            vertical=False,
        )
        for name, x, gx, items, value in (
            ("TONE", 57, 76, 4, 1),
            ("VOL", 133, 148, 8, 3),
            ("FX", 253, 264, 6, 2),
        ):
            label(footer, x, 44, name)
            grid = footer.add_widget(
                SelectionGrid(
                    gx,
                    44,
                    items * 12 + 1,
                    15,
                    items=range(items),
                    columns=items,
                    cell_width=12,
                    cell_height=15,
                    paint=lambda c, i, x, y, w, h, s, n=name: self.attribute_cell(
                        c, i, x, y, w, h, s, n
                    ),
                )
            )
            grid.value = value
            if name == "TONE":
                self.keyboard.tone = value
                grid.bind(
                    on_select=lambda _, tone: setattr(self.keyboard, "tone", tone)
                )
        for x, k in zip(
            (380, 396, 412, 435, 451), ("copy", "cut", "paste", "down", "up")
        ):
            button(footer, x, 44, lambda k=k: self.app.message(k.upper()), icon=k)

    def octaves(self, c, w):
        c.frame(0, 0, 3, w.height, 7, 13)
        top = self.keyboard.top
        hi = min(top, (self.octave + 2) * 12 - 1)
        lo = max(top - w.height // 4 + 2, self.octave * 12)
        if hi >= lo:
            c.rect(0, (top - hi) * 4, 3, (hi - lo + 1) * 4, 1)

    def pick_octave(self, e, w):
        self.octave = max(0, min(3, (self.keyboard.top - e.y // 4) // 12))

    def attribute_cell(self, c, k, x, y, w, h, sel, name):
        items = 4 if name == "TONE" else 8 if name == "VOL" else 6
        if k == 0:
            c.frame(0, 0, w * items + 1, h, 7)
        if k:
            c.line(x, 1, x, h - 2, 1)
        if sel:
            c.rect(x + 1, 1, w - 1, h - 2, 1)
        if name == "VOL":
            if k:
                c.rect(x + 4, h - 3 - k, w - 7, k, 7 if sel else 1)
            else:
                c.line(x + 3, h - 4, x + w - 3, h - 4, 7 if sel else 13)
        else:
            c.icon(
                x + 1,
                1,
                w - 1,
                h - 2,
                ICONS.get(("tone" if name == "TONE" else "fx") + str(k)),
                7 if sel else TONE_COLORS[k] if name == "TONE" else 1,
            )
        if sel:
            c.rectb(x + 1, 1, w - 1, h - 2, 7)
            c.rectb(x + 2, 2, w - 3, h - 4, 1)

    def point_attribute(self, e, _):
        self.select_step(e.kind, self.timeline.scroll_x + e.x - 1)

    def point_note(self, e, _):
        self.select_step(e.kind, e.x)

    def select_step(self, kind, x):
        self.cursor = max(0, x // (4 * self.zoom))
        if kind == "pointer_down":
            self.note_range = (self.cursor, self.cursor)
        else:
            self.note_range = (self.note_range[0], self.cursor)

    def roll(self, c, w):
        step = 4 * self.zoom
        sound = pyxel.sounds[self.bank]
        notes = list(sound.notes)
        end = len(notes) * step
        top = self.timeline.scroll_y
        left = self.timeline.scroll_x
        height = self.timeline.height
        rest = top + height - 4
        c.rect(left, top, self.timeline.width, height, 7)
        c.rect(end, top, max(0, left + self.timeline.width - end), height, 13)
        for x in range(max(end, left) + 2, left + self.timeline.width, 4):
            for y in range(top + 2, top + height, 4):
                c.pset(x, y, 7)
        for pitch in range(0, 60, 12):
            y = (59 - pitch) * 4
            c.line(0, y + 3, end - 1, y + 3, 13)
            if top <= y < rest:
                c.text(left + 2, y - 2, f"C{pitch // 12}", 13)
        c.line(left, rest - 1, end - 1, rest - 1, 5)
        for i in range(0, len(notes) + 1, 4):
            c.line(i * step, top, i * step, rest + 3, 5 if i % 16 == 0 else 13)
        a, b = sorted(self.note_range)
        c.rect(a * step + 1, top, (b - a + 1) * step - 1, height, 6)
        tones = list(sound.tones) or [0]
        for i, n in enumerate(notes):
            y = (59 - n) * 4
            if n < 0:
                c.rect(i * step + 1, rest, step - 1, 4, 5)
            elif top <= y < rest:
                c.rect(
                    i * step + 1, y, step - 1, 4, TONE_COLORS[tones[i % len(tones)] % 4]
                )
        c.line(end, top, end, rest + 3, 1)
        if self.playing:
            x = int(self.play_position() * 120 / sound.speed * step)
            c.line(x, top, x, rest + 3, 8)

    def attributes(self, c, w, k):
        snd = pyxel.sounds[self.bank]
        values = list((snd.tones, snd.volumes, snd.effects)[k]) or [7 if k == 1 else 0]
        step = 4 * self.zoom
        n = len(snd.notes)
        offset = self.timeline.scroll_x
        width = max(0, min(w.width - 2, n * step - offset))
        c.rect(1, 1, width, w.height - 2, 10)
        c.rectb(0, 0, width + 2, w.height, 1)
        for i in range(n):
            x = 1 + i * step - offset
            if not 1 <= x < w.width - 1:
                continue
            v = values[i % len(values)]
            c.line(x, 1, x, w.height - 2, 9)
            if k == 1:
                c.rect(x + (2 if step >= 8 else 1), 9 - v, max(1, step - 3), v, 1)
            elif step >= 8:
                c.icon(
                    x + 1,
                    1,
                    step - 1,
                    7,
                    ICONS.get(("tone" if k == 0 else "fx") + str(v)),
                    TONE_COLORS[v % 4] if k == 0 else 1,
                )
            elif k == 0 or v:
                c.rect(x + 1, 3, step - 1, 3, TONE_COLORS[v % 4] if k == 0 else 1)

    def status(self):
        a, b = sorted(self.note_range)
        selected = [n for n in list(pyxel.sounds[self.bank].notes)[a : b + 1] if n >= 0]
        return f"SOUND {self.bank}   NOTES {a}-{b} SELECTED   " + (
            f"{note_name(min(selected))}-{note_name(max(selected))}"
            if selected
            else "RESTS"
        )
