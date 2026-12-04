import pyxel

from .audio import SequencerPage, draw_ruler
from .components import Surface, button, label, viewport
from .sound_shelf import contour


def duration(seq):
    return sum(
        len(pyxel.sounds[n].notes) * pyxel.sounds[n].speed
        for n in seq
        if 0 <= n < len(pyxel.sounds)
    )


def timestamp(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"


class MusicPage(SequencerPage):
    def __init__(self, app):
        super().__init__(app, "music", bank=0, bank_count=len(pyxel.musics), zoom=1)
        self.channel = min(1, len(pyxel.channels) - 1)
        self.cursor = 3
        self.replacing = True
        self.duration_label = label(self.editor.header, 58, 4, "", color=5, width=64)
        self.add_transport()
        self.build_music()
        self.add_shelf(current=None, usage="THIS MUSIC")
        self.shelf.grid.drag_data = lambda item: ("sound", item)
        self.shelf.grid.repeat = True
        self.shelf.grid.bind(on_activate=self.use_sound)
        self.shelf.set_used({n for seq in self.sequences for n in seq})
        self.refresh_counts()

    def refresh_counts(self):
        self.update_bank_limit(len(pyxel.musics))
        count = len(pyxel.channels)
        self.sequences.extend([] for _ in range(max(0, count - len(self.sequences))))
        self.channel = min(self.channel, count - 1)
        self.shelf.refresh_counts()
        self.resize_editor()

    def layout_timeline(self, extra):
        available = 128 + extra
        shown = min(len(pyxel.channels), max(1, (available + 4) // 22))
        self.pitch, remainder = divmod(available + 4, shown)
        self.layout_channels(shown, 16 + remainder)
        self.size_view(15 + remainder, available - remainder)
        self.sync_extent()

    def sync_extent(self):
        ticks = max((duration(seq) for seq in self.sequences), default=0)
        self.duration_label.text = timestamp(ticks // 120)
        self.set_extent(
            ticks * 8 * self.zoom // 120 + 16, len(pyxel.channels) * self.pitch - 4
        )

    def set_bank(self, v):
        self.bank_field.value = self.bank = v
        self.load_sequences()
        self.replacing = False
        self.sync_music_selection()
        self.sync_extent()

    def play(self, from_cursor=False):
        sec = (
            duration(self.sequences[self.channel][: self.cursor]) / 120
            if from_cursor
            else 0.0
        )
        pyxel.playm(self.bank, sec=sec, loop=self.loop)
        self.start_playback(sec)

    def ruler(self, c, w):
        scale = 8 * self.zoom
        draw_ruler(
            c,
            w.width,
            self.timeline.scroll_x,
            scale,
            4 if self.zoom > 1 else 8,
            timestamp,
            playhead=self.play_position() * scale if self.playing else None,
        )

    def on_update(self, dt):
        super().on_update(dt)
        first = self.timeline.scroll_y // self.pitch
        for i, lbl in enumerate(self.channels):
            lbl.text = f"CH{i + first}"

    def load_sequences(self):
        self.sequences = [list(seq) for seq in pyxel.musics[self.bank].seqs]
        self.sequences.extend(
            [] for _ in range(len(pyxel.channels) - len(self.sequences))
        )

    def clips(self, seq):
        ticks = 0
        for i, n in enumerate(seq):
            start = ticks * 8 * self.zoom // 120
            if 0 <= n < len(pyxel.sounds):
                snd = pyxel.sounds[n]
                ticks += len(snd.notes) * snd.speed
            end = ticks * 8 * self.zoom // 120
            yield i, n, start, max(2, end - start)

    def build_music(self):
        b = self.editor.body
        self.load_sequences()
        b.add_widget(Surface(23, 4, 434, 8, self.ruler))
        self.pitch = 33
        self.channels = [
            label(b, 6, 16 + i * 33, "CH" + str(i), height=29, width=14)
            for i in range(min(4, len(self.sequences)))
        ]
        self.timeline, self.timeline_content = viewport(
            b,
            22,
            15,
            434,
            128,
            1100,
            max(128, len(self.sequences) * 33 - 4),
            self.lanes,
            self.point_clip,
            finish=self.release_clip,
            name="Music lanes",
        )
        self.timeline_content.click_target = self.clip_click_target
        self.timeline_content.on_drag_over = self.accept_sound
        self.timeline_content.on_drop = self.drop_sound
        self.timeline.parent.on_draw = self.lane_frames
        footer = self.add_footer(19)
        self.prefix = label(footer, 6, 0, "REPLACE", width=40, color=5)
        self.location = label(
            footer, 37, 0, f"CH{self.channel} STEP {self.cursor}", width=170
        )
        self.clip_actions = []
        for x, k in zip(
            (373, 389, 405, 428, 451), ("copy", "cut", "paste", "trash", "source")
        ):
            action = (
                self.open_sound
                if k == "source"
                else lambda k=k: self.app.message(k.upper())
            )
            item = button(footer, x, 0, action, icon=k)
            if k != "paste":
                self.clip_actions.append(item)

    def layout_channels(self, shown, top):
        while len(self.channels) < shown:
            self.channels.append(label(self.editor.body, 6, 0, "", width=14))
        for i, lbl in enumerate(self.channels):
            lbl.visible = i < shown
            lbl.y = top + i * self.pitch
            lbl.height = self.pitch - 4

    def lane_frames(self, c):
        w = self.timeline.parent
        c.rect(0, 0, w.width, w.height, 7)
        for ch in range(len(pyxel.channels)):
            c.frame(
                0, ch * self.pitch - self.timeline.scroll_y, w.width, self.pitch - 2, 10
            )

    def lanes(self, c, w):
        step = 32 * self.zoom
        c.rect(
            self.timeline.scroll_x,
            self.timeline.scroll_y,
            self.timeline.width,
            self.timeline.height,
            7,
        )
        for ch, seq in enumerate(self.sequences[: len(pyxel.channels)]):
            y = ch * self.pitch
            height = self.pitch - 4
            left = self.timeline.scroll_x
            c.rect(left, y, self.timeline.width, height, 10)
            c.line(left, y - 1, left + self.timeline.width - 1, y - 1, 1)
            c.line(left, y + height, left + self.timeline.width - 1, y + height, 1)
            for x in range(0, min(w.width, self.timeline.scroll_x + 465), step):
                c.line(x, y, x, y + height - 1, 9)
            for i, n, x, width in self.clips(seq):
                if not 0 <= n < len(pyxel.sounds):
                    continue
                sel = self.replacing and (ch, i) == (self.channel, self.cursor)
                c.frame(x + 1, y + 2, width - 1, height - 4, 1 if sel else 7)
                c.text(x + 4, y + 5, f"{n:02d}", 7 if sel else 1)
                contour(
                    c,
                    pyxel.sounds[n],
                    x + 4,
                    y + 13,
                    max(1, width - 7),
                    height - 17,
                    sel,
                )

            if not self.replacing and ch == self.channel:
                x = duration(seq[: self.cursor]) * 8 * self.zoom // 120
                c.rect(x, y + 1, 2, height - 2, c.theme.accent)

    def point_clip(self, e, _):
        self.channel, self.cursor = self.clip_at(e.x, e.y)
        self.replacing = self.cursor < len(self.sequences[self.channel])
        self.sync_music_selection()

    def clip_at(self, x, y):
        channel = max(0, min(len(pyxel.channels) - 1, y // self.pitch))
        seq = self.sequences[channel]
        for i, sound, left, width in self.clips(seq):
            if 0 <= sound < len(pyxel.sounds) and left <= x < left + width:
                return channel, i
        return channel, len(seq)

    def clip_click_target(self, x, y):
        ox, oy = self.timeline_content.origin
        channel, index = self.clip_at(x - ox, y - oy)
        if (
            index < len(self.sequences[channel])
            and 2 <= (y - oy) % self.pitch < self.pitch - 6
        ):
            return self.timeline_content, channel, index
        return None

    def sync_music_selection(self):
        self.shelf.set_used({n for seq in self.sequences for n in seq})
        for item in self.clip_actions:
            item.enabled = self.replacing
        self.prefix.text = "REPLACE" if self.replacing else "INSERT AT"
        self.location.x = 6 + len(self.prefix.text) * 4 + 3
        self.location.text = f"CH{self.channel} STEP {self.cursor}"

    def release_clip(self, event, _):
        if event.clicks == 2 and self.replacing:
            self.open_sound()

    def accept_sound(self, event):
        data = event.data
        return (
            isinstance(data, tuple)
            and len(data) == 2
            and data[0] == "sound"
            and isinstance(data[1], int)
            and 0 <= data[1] < len(pyxel.sounds)
        )

    def drop_sound(self, event):
        if not self.accept_sound(event):
            return False
        self.point_clip(event, None)
        self.use_sound(None, event.data[1])
        return True

    def use_sound(self, _, v):
        seq = self.sequences[min(self.channel, len(self.sequences) - 1)]
        i = min(len(seq), self.cursor)
        if self.replacing and i < len(seq):
            seq[i] = v
        else:
            seq.insert(i, v)
        lanes = pyxel.musics[self.bank].seqs
        if self.channel >= len(lanes):
            lanes.extend([[] for _ in range(self.channel + 1 - len(lanes))])
        lanes[self.channel][:] = seq
        self.app.modified = True
        self.cursor = i + 1
        self.replacing = False
        self.sync_music_selection()
        self.sync_extent()

    def open_sound(self):
        seq = self.sequences[self.channel] if self.sequences else []
        self.app.jump("sound")
        if self.cursor < len(seq):
            self.app.page.set_bank(seq[self.cursor])

    def status(self):
        seq = self.sequences[self.channel]
        t = duration(seq[: self.cursor]) // 120
        label = (
            f"CH{self.channel} CLIP {self.cursor}: SOUND {seq[self.cursor]:02d} AT"
            if self.replacing and self.cursor < len(seq)
            else f"CURSOR CH{self.channel} AT {self.cursor}"
        )
        stamp = timestamp(t)
        return f"MUSIC {self.bank}   {label} " + (
            stamp if self.replacing else f"({stamp})"
        )
