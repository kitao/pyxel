from collections import Counter

import pyxel

from ..parts.audio import SoundShelf, SoundUsageKey, contour
from ..ui import Fill, Gap, Panel, Row, ScrollView
from .common import sub_label
from .editing import BankScreen

STEP_KEYS = (
    pyxel.KEY_LEFT,
    pyxel.KEY_RIGHT,
    pyxel.KEY_UP,
    pyxel.KEY_DOWN,
    pyxel.KEY_HOME,
    pyxel.KEY_END,
)


def sound_data(sound):
    return (
        sound.speed,
        tuple(sound.notes),
        tuple(sound.tones),
        tuple(sound.volumes),
        tuple(sound.effects),
    )


def set_sound_data(sound, data):
    speed, notes, tones, volumes, effects = data
    sound.speed = speed
    sound.notes[:], sound.tones[:] = notes, tones
    sound.volumes[:], sound.effects[:] = volumes, effects


class SoundUsage:
    def __init__(self):
        self.refresh()

    def refresh(self):
        # Count stored clips, including channels beyond the playback limit.
        self.clips = Counter()
        self.songs = {}
        for bank, music in enumerate(pyxel.musics):
            counts = Counter(i for seq in music.seqs for i in seq)
            self.clips.update(counts)
            for i in counts:
                self.songs.setdefault(i, []).append(bank)


class AudioScreen(BankScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, *, usage=None, **kw):
        super().__init__(app, **kw)
        self.usage = usage if usage is not None else SoundUsage()
        self.on_beat = False  # Whether the playing sound has just reached a beat
        self._follow_x = None
        self.bind(visible=self.__on_visibility_change)

    def bind_time_zoom(self, ruler, rows, view):
        def zoom_at(screen_x, delta):
            if self.root._state().pointers or not self.zoom.enabled:
                return
            options = self.zoom.options
            index = options.index(self.zoom.value) + (1 if delta > 0 else -1)
            if not 0 <= index < len(options):
                return
            x = screen_x - view.viewport.screen_origin[0]
            old = ruler.pitch
            position = view.scroll_x + x
            self.zoom.value = options[index]
            if view.unit[0] > 1:
                # Sound scrolls by whole steps. Music scrolls by pixels.
                left = (position // old - x // ruler.pitch) * ruler.pitch
            else:
                left = (position - 1) * ruler.pitch / old + 1 - x
            view.scroll_to(left, view.scroll_y)

        self.zoom.hint += ". CTRL+WHEEL AT THE POINTER"
        ruler.zoom_at = zoom_at
        for part in rows:
            part.zoom_at = zoom_at

    # Playback

    # All sounds as cards, for the Sound and Music screens. used() gives the sounds
    # marked as in use.
    def make_shelf(self, used):
        shelf = SoundShelf(
            lambda: len(pyxel.sounds),
            lambda k: pyxel.sounds[k],
            used,
            lambda g, k, x, y, w, h, color: contour(
                g, pyxel.sounds[k], x, y, w, h, color
            ),
            cell_hint=lambda k: (
                self.sound_hint(k)
                + (". RIGHT-DRAG TO LISTEN" if shelf.listen.enabled else "")
            ),
        )
        # Keep the same shelf height in both editors, even for small banks.
        # The remaining space in Sound fits two complete octaves.
        rows = 4
        view = ScrollView(
            shelf,
            bars="v" if shelf.row_count > rows else "",
            height=rows * shelf.cell_height,
            unit=(1, shelf.cell_height),
            framed=False,
        )
        shelf.bind(current=lambda _, i: view.viewport.reveal(*shelf.cell_rect(i)))
        shelf.listen.bind(listen=self.__on_listen)
        caption = sub_label()
        legend = SoundUsageKey(
            hint="USED IN THIS MUSIC" if self.bank_name == "MUSIC" else "USED IN MUSIC"
        )
        panel = Panel(
            "SOUNDS",
            Row(Fill(), view, Fill()),
            header=[Gap(), caption, Fill(), legend, Gap(), shelf.listen],
            fold_direction="down",
        )
        panel.bind(
            folded=lambda _, folded: setattr(shelf.listen, "visible", not folded)
        )
        panel.bind(folded=lambda _, folded: setattr(legend, "visible", not folded))
        panel.shelf, panel.caption, panel.listen = shelf, caption, shelf.listen
        return panel

    def __on_visibility_change(self, _, visible):
        if not visible and self.playing:
            self.act("stop")

    def on_update(self):
        listen = self.shelf.listen
        listen.enabled = not self.playing and bool(pyxel.channels)
        listen.disabled_hint = (
            "STOP PLAYBACK TO LISTEN" if self.playing else "NO PLAYBACK CHANNELS"
        )

    def __on_listen(self, _, index):
        if self.playing or not pyxel.channels:
            return
        pyxel.stop(0)
        if index is not None and pyxel.sounds[index].total_sec() != 0:
            try:
                pyxel.play(0, index)
            except ValueError as err:
                self.show_message(str(err).upper(), until_input=True)

    def start_following(self, view):
        self._follow_x = view.scroll_x

    def stop_following(self):
        self._follow_x = None

    def follow_playhead(self, view, x):
        # A manual scroll takes precedence until the next play command.
        if self._follow_x != view.scroll_x:
            self.stop_following()
            return
        if not view.scroll_x < x < view.scroll_x + view.view_width - 1:
            view.scroll_to(x - view.view_width // 4, view.scroll_y)
            self._follow_x = view.scroll_x

    def shift_values(self, values, delta, limit, label):
        # Keep intervals intact. Rests stay in place and an unsupported
        # value must never be clamped into a different sound or instrument.
        if any(v > limit or not 0 <= v + delta <= limit for v in values if v >= 0):
            self.show_message(f"{label} OUT OF RANGE. SELECTION UNCHANGED")
            return None
        if not any(v >= 0 for v in values):
            self.show_message("ONLY RESTS SELECTED")
            return None
        self.show_message(f"{label} {delta:+d}", until_input=True)
        return tuple(v + delta if v >= 0 else v for v in values)

    def can_transfer_sound(self, sound):
        # Playback-only MML and PCM voices have no note rows to transfer.
        if not sound.notes and sound.total_sec() != 0:
            self.show_message("CANNOT TRANSFER MML OR PCM AS NOTES")
            return False
        return True

    def clear_bank(self, data):
        empty = self.empty_bank()
        if data == empty:
            return False
        self.replace_bank(data, empty)
        return True

    def paste_bank(self, data):
        before = self.bank_data()
        if before == data:
            self.show_message("NO CHANGE", until_input=True)
            return False
        self.replace_bank(before, data)
        return True
