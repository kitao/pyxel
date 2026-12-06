import pyxel

from .. import sample
from ..parts.audio import ClipLane, Ruler
from ..parts.chrome import Transport, icon_button
from ..ui import Column, DropDown, Fill, Gap, Label, Panel, Row, ScrollView, sync
from .common import THEME, Screen, number, sounds_panel, spacer, sub_label

ZOOM_PITCH = {"1X": 8, "2X": 16, "4X": 32}  # Pixels per second
LABEL_WIDTH = 16  # "CH0" and air before the lanes


class MusicScreen(Screen):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = number(0, len(pyxel.musics) - 1, "MUSIC NUMBER")
        self.length = sub_label()
        self.transport = Transport()
        self.transport.bind(act=lambda _, name: self.act(name))
        self.playing = self.looping = False

        zoom = DropDown(
            list(ZOOM_PITCH), value="1X", hint="TIME ZOOM (DOES NOT CHANGE THE SPEED)"
        )
        ruler = Ruler(clock, grow=1)
        self.lanes = [
            ClipLane(lambda ch=ch: self.clips(ch), self.paint_clip, grow=1)
            for ch in range(len(pyxel.channels))
        ]
        for ch, lane in enumerate(self.lanes):
            lane.bind(selection=self.__on_lane_mark_change)
            lane.bind(caret=self.__on_lane_mark_change)
            lane.bind(open=lambda _, k, ch=ch: self.open_sound(ch, k))
        lanes_view = ScrollView(
            Column(*self.lanes), framed=False, fit="y", grow=1, align_self="stretch"
        )
        sync(lanes_view, "scroll_x", ruler, "scroll_x")

        def set_zoom(_, z):
            pitch = ZOOM_PITCH[z]
            ruler.pitch, ruler.every = pitch, 8 if pitch == 8 else 4
            for lane in self.lanes:
                lane.pitch = pitch

        zoom.bind(value=set_zoom)

        labels = Column(
            *[Label(f"CH{ch}", grow=1) for ch in range(len(self.lanes))],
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
        paste = icon_button("paste", "PASTE (CTRL+V)")
        trash = icon_button("trash", "DELETE (DELETE)")
        source = icon_button("source", "OPEN THE SOUND WITH THE OTHER CHANNELS SHOWN")
        source.bind(click=lambda _: self.open_selected())
        self.selection_actions += [trash, source]
        for button in (*self.selection_actions[:3], paste):
            button.bind(click=lambda b: self.not_in_mock(b.hint.split(" (")[0]))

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
                source,
            ],
            grow=1,
        )

        self.shelf = sounds_panel(
            "",
            lambda k: (
                f"SOUND {k:02d}  "
                + (
                    "EMPTY"
                    if not pyxel.sounds[k].notes
                    else f"{sample.ticks(pyxel.sounds[k]) / 120:.1f} SEC"
                )
                + ": CLICK TO INSERT, HOLD TO REPEAT"
            ),
        )
        self.shelf.shelf.bind(activate=lambda _, k: self.insert(k))
        self.add_child(Column(panel, self.shelf))

        self.index.bind(value=lambda *_: self._show_music())
        self._show_music()
        if len(self.clips(1)) > 3:
            self.lanes[1].selection = (3, 3)
            self.lanes[1].caret = 3

    # Public methods

    def music(self):
        return pyxel.musics[self.index.value]

    def clips(self, ch):
        seqs = self.music().seqs
        seq = list(seqs[ch]) if ch < len(seqs) else []
        return [(k, sample.ticks(pyxel.sounds[k])) for k in seq]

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
        sound_screen.index.value = self.clips(ch)[k][0]
        self.app.jump("sound", f"MUSIC {self.index.value}  CH{ch}")

    def insert(self, k):
        sel = self.selected()
        if sel:
            ch, (a, b) = sel
            where = f"STEPS {a}-{b}" if a != b else f"STEP {a}"
            self.not_in_mock(f"REPLACING CH{ch} {where} WITH SOUND {k:02d}")
        else:
            self.not_in_mock(f"INSERTING SOUND {k:02d}")

    def act(self, name):
        if name in ("play", "playcur"):
            pyxel.playm(self.index.value, loop=self.looping)
            self.playing = True
        elif name == "stop":
            pyxel.stop()
            self.playing = False
        elif name == "loop":
            self.looping = not self.looping
        self.transport.show(playing=self.playing, looping=self.looping)

    def status(self):
        text = f"MUSIC {self.index.value}   "
        sel = self.selected()
        if sel:
            ch, (a, b) = sel
            clips = self.clips(ch)
            seconds = sum(t for _, t in clips[:a]) // 120
            what = f"CLIP {a}: SOUND {clips[a][0]:02d}" if a == b else f"CLIPS {a}-{b}"
            text += f"CH{ch} {what} AT {clock(seconds)}"
        return text

    # Helpers

    def _show_music(self):
        total = max(
            [sum(t for _, t in self.clips(ch)) for ch in range(len(self.lanes))] + [1]
        )
        self.length.text = clock(total // 120)
        used = sample.used_sounds(self.index.value)
        self.shelf.caption.text = f"{len(used)} USED IN THIS MUSIC"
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

        if sel:
            ch, (a, b) = sel
            self.where.text = "REPLACE"
            self.target.text = f"CH{ch} " + (
                f"STEPS {a}-{b}" if a != b else f"STEP {a}"
            )
        else:
            caret = next(
                (
                    (ch, lane.caret)
                    for ch, lane in enumerate(self.lanes)
                    if lane.caret is not None
                ),
                None,
            )
            self.where.text = "INSERT AT"
            self.target.text = f"CH{caret[0]} STEP {caret[1]}" if caret else ""

        playing = any(
            pyxel.play_pos(ch) is not None for ch in range(len(pyxel.channels))
        )
        if self.playing and not playing:
            self.playing = False
            self.transport.show(playing=False, looping=self.looping)

    # Drawing

    def paint_clip(self, g, clip, x, y, w, h, selected):
        theme = g.theme
        sound = clip[0]
        ink, face = (theme.face, theme.ink) if selected else (theme.ink, theme.face)
        g.frame(x, y, w, h, theme.ink, face)
        g.text(x + 3, y + 3, f"{sound:02d}", ink)
        sample.contour(
            g,
            pyxel.sounds[sound],
            x + 3,
            y + 11,
            w - 6,
            h - 13,
            theme.face if selected else None,
        )


def clock(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"
