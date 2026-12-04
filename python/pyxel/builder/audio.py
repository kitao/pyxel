import pyxel

from .components import button, choice, number
from .sound_shelf import SoundShelf
from .ui import BoxLayout, Panel, ScrollBar, Widget


def draw_ruler(
    c, width, offset, scale, interval, format_tick, *, end=None, playhead=None
):
    first = offset // scale // interval * interval
    for value in range(first, (offset + width) // scale + 1, interval):
        x = value * scale - offset
        c.line(x, 0, x, 6, 13)
        c.text(x + (7 if value * scale == end else 2), 0, format_tick(value), 5)
    if end is not None:
        c.rect(end - offset, 0, 5, 7, 1)
    if playhead is not None:
        x = int(playhead) - offset
        c.line(x, 0, x, 6, 8)


class SequencerPage(Widget):
    """The two timeline editors share transport controls and a foldable sound shelf."""

    paint_outset = (1, 1)
    overflow_shadow = True

    def __init__(self, app, name, *, bank, bank_count, zoom):
        super().__init__(0, 0, 480, 315, name=name)
        self.app = app
        self.bank = bank
        self.zoom = zoom
        self.loop = False
        self.playing = False
        self.column = self.add_widget(
            BoxLayout(4, 0, 472, 315, orientation="vertical", spacing=4)
        )
        self.column.paint_outset = (1, 1)
        self.column.overflow_shadow = True
        self.editor = self.column.add_widget(
            Panel(0, 0, 472, 199, title=name, name=name, stretch=True)
        )
        self.bank_field = number(
            self.editor.header,
            29,
            4,
            bank,
            0,
            bank_count - 1,
            self.set_bank,
            name="Bank",
        )
        self._scroll_before_fold = None
        self._scroll_when_folded = None

    def add_transport(self):
        header = self.editor.header
        choice(
            header,
            364,
            4,
            [(v, f"{v}X") for v in (1, 2, 4, 8)],
            self.zoom,
            self.set_zoom,
        )
        for i, (icon, action) in enumerate(
            (
                ("play", self.play),
                ("playcur", lambda: self.play(True)),
                ("stop", self.stop),
                ("loop", self.toggle_loop),
            )
        ):
            control = button(
                header, 403 + 16 * i, 4, action, icon=icon, hint=icon.title()
            )
            if icon == "loop":
                self.loop_button = control

    def add_shelf(self, *, current, usage):
        self.shelf = self.column.add_widget(SoundShelf(current=current, usage=usage))
        self.shelf.bind(folded=self.fold)

    def add_footer(self, height):
        body = self.editor.body
        self.footer = body.add_widget(
            Widget(0, body.height - height, body.width, height)
        )
        return self.footer

    def update_bank_limit(self, count):
        self.bank_field.max = count - 1
        if self.bank >= count:
            self.set_bank(count - 1)

    def resize_editor(self):
        self.column.layout()
        extra = self.editor.height - 199
        self.layout_timeline(extra)
        self.editor.layout()
        self.footer.y = self.editor.body.height - self.footer.height

    def fold(self, _, folded):
        if folded:
            self._scroll_before_fold = self.timeline.scroll_y
        self.resize_editor()
        if folded:
            self._scroll_when_folded = self.timeline.scroll_y
        elif self.timeline.scroll_y == self._scroll_when_folded:
            self.timeline.scroll_to(self.timeline.scroll_x, self._scroll_before_fold)

    def size_view(self, top, height):
        view = self.timeline
        view.height = height
        view.parent.y = top
        view.parent.height = height + 2
        for bar in self.editor.body.children:
            if isinstance(bar, ScrollBar) and bar.view is view:
                if bar.vertical:
                    bar.y, bar.height = top, height + 2
                else:
                    bar.y = top + height + 4

    def set_extent(self, width, height):
        view = self.timeline
        view.content_width = self.timeline_content.width = max(view.width, width)
        view.content_height = self.timeline_content.height = max(view.height, height)
        view.scroll_to(view.scroll_x, view.scroll_y)

    def set_zoom(self, value):
        self.zoom = value
        self.sync_extent()

    def start_playback(self, sec):
        self.start_time = sec
        self.play_frame = pyxel.frame_count
        self.playing = True

    def stop(self):
        pyxel.stop()
        self.playing = False

    def toggle_loop(self):
        self.loop = not self.loop
        self.loop_button.latched = self.loop
        self.app.message("LOOP ON" if self.loop else "LOOP OFF")

    def on_update(self, dt):
        if self.playing and all(
            pyxel.play_pos(ch) is None for ch in range(len(pyxel.channels))
        ):
            self.playing = False

    def play_position(self):
        return self.start_time + (pyxel.frame_count - self.play_frame) / 60
