from math import isfinite

import pyxel

from .. import sample
from ..parts.audio import ClipLane, Ruler, draw_time_label
from ..parts.chrome import Transport, icon_button, source_button
from ..ui import Column, DropDown, Fill, Gap, Label, Panel, Row, ScrollView, sync
from .common import THEME, number, sounds_panel, spacer, sub_label
from .editing import EditingScreen

ZOOM_PITCH = {"1/2X": 4, "1X": 8, "2X": 16, "4X": 32, "8X": 64}  # Pixels per second
LABEL_WIDTH = 16  # "CH0" and air before the lanes


class MusicScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = number(0, len(pyxel.musics) - 1, "MUSIC NUMBER")
        self.length = sub_label()
        self.transport = Transport()
        self.transport.bind(act=lambda _, name: self.act(name))
        self.playing = self.looping = False
        self._clipboard = None

        zoom = DropDown(
            list(ZOOM_PITCH), value="1X", hint="TIME ZOOM (DOES NOT CHANGE THE SPEED)"
        )
        ruler = Ruler(clock, grow=1)
        self.lanes = [
            ClipLane(lambda ch=ch: self.clips(ch), self.paint_clip, grow=1)
            for ch in range(max(1, len(pyxel.channels)))
        ]
        for ch, lane in enumerate(self.lanes):
            lane.bind(selection=self.__on_lane_mark_change)
            lane.bind(caret=self.__on_lane_mark_change)
            lane.bind(open=lambda _, k, ch=ch: self.open_sound(ch, k))
        # A clip needs space for its number and contour. Scroll excess channels
        # together with their labels, preserving the four-channel layout.
        count = len(self.lanes)
        height = count * 18 + (count - 1) * THEME.row_gap
        lanes_view = ScrollView(
            Column(*self.lanes),
            content_height=height,
            framed=False,
            fit="xy",
            grow=1,
            align_self="stretch",
        )
        sync(lanes_view, "scroll_x", ruler, "scroll_x")

        def set_zoom(_, z):
            pitch = ZOOM_PITCH[z]
            ruler.pitch, ruler.every = pitch, 64 // pitch
            for lane in self.lanes:
                lane.pitch = pitch
            for lane in self.lanes:
                if lane.caret is not None or lane.selection:
                    lane.scroll_into_view()
                    break

        zoom.bind(value=set_zoom)

        channel_labels = ScrollView(
            Column(*[Label(f"CH{ch}", grow=1) for ch in range(count)]),
            content_height=height,
            bars="",
            framed=False,
            fit="y",
            grow=1,
        )
        sync(lanes_view, "scroll_y", channel_labels, "scroll_y")
        labels = Column(
            channel_labels,
            Gap(0),
            # Beside the lanes' scrollbar
            spacer(height=THEME.scroll_gap + THEME.track),
            width=LABEL_WIDTH,
        )

        self.where = sub_label()
        self.target = Label()
        self.selection_actions = [
            icon_button("copy", "COPY (CTRL+C)"),
            icon_button("cut", "CUT (CTRL+X)"),
        ]
        paste = icon_button("paste", "PASTE (CTRL+V)", enabled=False)
        self.paste = paste
        trash = icon_button("trash", "DELETE (DELETE)")
        self.source = source_button("SOUND", "OPEN THE SELECTED SOUND")
        self.source.bind(click=lambda _: self.open_selected())
        self.selection_actions += [trash, self.source]
        for button, action in zip(
            (*self.selection_actions[:3], paste), ("copy", "cut", "delete", "paste")
        ):
            button.bind(click=lambda _, action=action: self.edit_clips(action))

        body = Column(
            Row(
                Gap(LABEL_WIDTH + 1),
                ruler,
                spacer(width=THEME.scroll_gap + THEME.track + 1),
                gap=0,
            ),
            Gap(2),
            Row(labels, lanes_view, gap=0, align="stretch", grow=1),
        )
        panel = Panel(
            "MUSIC",
            body,
            header=[
                self.index,
                Gap(4),
                self.length,
                Fill(),
                zoom,
                Gap(),
                self.transport,
            ],
            footer=[
                self.where,
                self.target,
                Fill(),
                *self.selection_actions[:2],
                paste,
                Gap(),
                trash,
                Gap(),
                self.source,
            ],
            grow=1,
        )

        self.shelf = sounds_panel(
            "",
            lambda k: (
                f"SOUND {k:02d}  "
                + (
                    "EMPTY"
                    if not sample.has_sound(pyxel.sounds[k])
                    else sample.duration_label(pyxel.sounds[k])
                )
                + ": CLICK TO INSERT, HOLD TO REPEAT"
            ),
            used=lambda: sample.used_sounds(self.index.value),
        )
        self.shelf.shelf.bind(activate=lambda _, k: self.insert(k))
        self.add_child(Column(panel, self.shelf))

        self.index.bind(value=lambda *_: self.refresh_bank())
        self.refresh_bank()

    # Public methods

    def music(self):
        return pyxel.musics[self.index.value]

    def clips(self, ch):
        seqs = self.music().seqs
        seq = list(seqs[ch]) if ch < len(seqs) else []
        return [
            (k, sample.ticks(pyxel.sounds[k]) if 0 <= k < len(pyxel.sounds) else 0)
            for k in seq
        ]

    def selected(self):
        for ch, lane in enumerate(self.lanes):
            if lane.selection:
                return ch, lane.selection
        return None

    def open_selected(self):
        sel = self.selected()
        if sel:
            self.open_sound(sel[0], sel[1][0])

    def open_sound(self, ch, k):
        sound_screen = self.app.screens["sound"]
        sound = self.clips(ch)[k][0]
        if not 0 <= sound < len(pyxel.sounds):
            self.show_message(f"MISSING SOUND {sound}")
            return
        sound_screen.index.value = sound
        self.app.jump("sound", f"MUSIC {self.index.value}  CH{ch}")

    def insert(self, k):
        self._replace([k])

    def _target(self):
        sel = self.selected()
        if sel:
            ch, (a, b) = sel
            return ch, a, b + 1
        for ch, lane in enumerate(self.lanes):
            if lane.caret is not None:
                return ch, lane.caret, lane.caret
        seqs = self.music().seqs
        end = len(seqs[0]) if seqs else 0
        return 0, end, end

    def _replace(self, clips):
        ch, a, end = self._target()
        before = tuple(tuple(seq) for seq in self.music().seqs)
        seqs = list(before)
        while len(seqs) <= ch:
            seqs.append(())
        seqs[ch] = seqs[ch][:a] + tuple(clips) + seqs[ch][end:]
        lane = self.lanes[ch]
        caret = a + len(clips)
        if before == tuple(seqs):
            lane.selection, lane.caret = None, caret
            lane.scroll_into_view()
            return
        self.apply_edit(
            self.index.value,
            (before, ch, lane.selection, lane.caret),
            (tuple(seqs), ch, None, caret),
        )

    def edit_clips(self, action):
        if action == "paste":
            if self._clipboard:
                self._replace(self._clipboard)
            return
        if not self.selected():
            return
        ch, a, end = self._target()
        if action in ("copy", "cut"):
            self._clipboard = list(self.music().seqs[ch])[a:end]
            self.paste.enabled = True
        if action in ("cut", "delete"):
            self._replace([])

    def restore_edit(self, bank, state):
        seqs, channel, selection, caret = state
        self.index.value = bank
        self.music().seqs[:] = seqs
        # Playback keeps the arrangement it started with
        if self.playing:
            self.act("stop")
        self.refresh_length()
        for lane in self.lanes:
            lane.selection = lane.caret = None
        lane = self.lanes[channel]
        lane.selection, lane.caret = selection, caret
        if caret is not None:
            lane.scroll_into_view()

    def shortcut(self, e):
        action = self.transport.key_action(e, self.playing)
        if action:
            if not e.repeat:
                self.act(action)
            return True
        if not e.alt:
            action = (
                {pyxel.KEY_C: "copy", pyxel.KEY_X: "cut", pyxel.KEY_V: "paste"}.get(
                    e.key
                )
                if e.control
                else None
            )
            if not e.control and e.key == pyxel.KEY_DELETE:
                action = "delete"
            if action:
                self.edit_clips(action)
                return True
        return super().shortcut(e)

    def act(self, name):
        if name in ("play", "playcur"):
            if not pyxel.channels:
                self.show_message("NO PLAYBACK CHANNELS")
                return
            ch, step, _ = self._target()
            start = (
                sum(t for _, t in self.clips(ch)[:step]) / 120
                if name == "playcur"
                and any(lane.caret is not None or lane.selection for lane in self.lanes)
                else 0
            )
            if not isfinite(start):
                self.show_message("AN EARLIER CLIP HAS NO FIXED END")
                return
            try:
                pyxel.playm(self.index.value, sec=start, loop=self.looping)
            except Exception as err:  # noqa: BLE001 - Native playback raises plain Exception.
                self.app.show_message(str(err).upper())
                return
            self.playing = True
        elif name == "stop":
            pyxel.stop()
            self.playing = False
        elif name == "loop":
            self.looping = not self.looping
        self.transport.show(playing=self.playing, looping=self.looping)

    def view_fields(self):
        return (self.index,)

    def status(self):
        text = f"MUSIC {self.index.value}   "
        sel = self.selected()
        if sel:
            ch, (a, b) = sel
            clips = self.clips(ch)
            seconds = sum(t for _, t in clips[:a]) / 120
            what = f"CLIP {a}: SOUND {clips[a][0]:02d}" if a == b else f"CLIPS {a}-{b}"
            text += (
                f"CH{ch} {what} AT {clock(int(seconds)) if isfinite(seconds) else '?'}"
            )
        return text

    # Helpers

    def refresh_length(self):
        total = max(
            [sum(t for _, t in self.clips(ch)) for ch in range(len(self.lanes))] + [1]
        )
        self.length.text = (
            clock(round(total / 120)) if isfinite(total) else "NO FIXED END"
        )
        used = sample.used_sounds(self.index.value)
        self.shelf.caption.text = (
            f"{len(used)} USED IN THIS MUSIC" if used else "PICK A SOUND TO INSERT IT"
        )

    def refresh_bank(self):
        if self.playing:
            self.act("stop")
        self.refresh_length()
        for lane in self.lanes:
            lane.selection = lane.caret = None

    # Event handlers

    # One selection or caret at a time across the lanes
    def __on_lane_mark_change(self, owner, mark):
        if mark is None:
            return
        for lane in self.lanes:
            if lane is not owner:
                lane.selection = lane.caret = None

    def on_update(self):
        sel = self.selected()
        for button in self.selection_actions:
            button.enabled = sel is not None

        ch, start, end = self._target()
        self.source.text = (
            f"SOUND {self.music().seqs[ch][start]:02d}" if sel else "SOUND"
        )
        self.where.text = "REPLACE" if sel else "INSERT AT"
        self.target.text = f"CH{ch} " + (
            f"CLIPS {start}-{end - 1}" if end > start + 1 else f"CLIP {start}"
        )

        for ch, lane in enumerate(self.lanes):
            lane.playhead = (
                pyxel.play_pos(ch)
                if self.playing and ch < len(pyxel.channels)
                else None
            )
        if self.playing and not any(lane.playhead for lane in self.lanes):
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)

    # Drawing

    def paint_clip(self, g, clip, x, y, w, h, selected):
        theme = g.theme
        sound = clip[0]
        if w <= 2:
            g.rect(x, y, w, h, theme.accent if selected else theme.ink)
            return
        ink, face = (theme.face, theme.ink) if selected else (theme.ink, theme.face)
        g.frame(x, y, w, h, theme.ink, face)
        if w < 4:
            return
        label = f"{sound:02d}"
        show_number = w >= theme.text_width(label) + 6
        if show_number:
            draw_time_label(g, x + 3, y + 3, label, ink)
        if not 0 <= sound < len(pyxel.sounds):
            return
        top = 11 if show_number else 2
        if h <= top + 2:
            return
        pad = min(3, (w - 1) // 2)
        sample.contour(
            g,
            pyxel.sounds[sound],
            x + pad,
            y + top,
            w - 2 * pad,
            h - top - 2,
            theme.face if selected else None,
        )


def clock(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"
