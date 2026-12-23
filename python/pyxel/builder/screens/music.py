from contextlib import contextmanager
from math import isfinite

import pyxel

from ..parts.audio import (
    METERS,
    NOTE_COLOR,
    TIME_SPACING,
    ClipLane,
    Ruler,
    contour,
    draw_contour_note,
    draw_time_label,
    duration_label,
    in_air,
    is_heard,
    seek_seconds,
    step_at,
    step_length,
    tick_seconds,
    ticks,
)
from ..parts.chrome import Transport, clip_buttons, clipboard_actions, source_button
from ..parts.icons import ICONS
from ..resources import DEFAULT_SOUND_SPEED, has_sound, used_sounds
from ..ui import (
    Button,
    Column,
    Dialog,
    DropDown,
    Fill,
    Gap,
    Label,
    Row,
    ScrollView,
    ToggleButton,
    sync,
)
from ..ui.controls import ENTER_KEYS
from .arrangement import ArrangementDialog, clip_range
from .audio_editing import STEP_KEYS, AudioScreen, set_sound_data, sound_data
from .common import THEME, invitation, number, spacer, speed_field, sub_label
from .editing import CLIPBOARD_KEYS

ZOOM_PITCH = {"1/2X": 4, "1X": 8, "2X": 16, "4X": 32, "8X": 64}  # Pixels per second
LABEL_WIDTH = 16  # "CH0" and air before the lanes
NO_FIXED_END = "AN EARLIER CLIP HAS NO FIXED END"


# Narrows its gaps by a pixel where that gives every lane the same height.
# The room for the lanes changes when the sound list folds.
class _LaneColumn(Column):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def layout(self):
        count = len(self.children)
        gap = self.theme.row_gap
        narrow = gap - 1
        even = (self.height - narrow * (count - 1)) % count == 0
        self.gap = narrow if even else gap
        super().layout()


class MusicScreen(AudioScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    bank_name = "MUSIC"

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.index = self.bank_number(pyxel.musics)
        self.bank_button.hint = self.bank_hint
        self.length = sub_label(width=THEME.long_width)
        self.transport = Transport(cursor_hint=self.playback_hint)
        self.transport.bind(act=lambda _, name: self.act(name))
        self.playing = self.looping = False
        self.arrange_button = Button(
            "ARRANGE", hint="MOVE OR REPEAT CLIPS AND ADD RESTS ON ONE OR MORE CHANNELS"
        )
        self.arrange_button.bind(click=lambda _: self.arrange_clips())
        self._column = None
        self.pending = None
        self._made_rests = {}

        zoom = DropDown(
            list(ZOOM_PITCH), value="1X", hint="TIME ZOOM (DOES NOT CHANGE THE SPEED)"
        )
        self.zoom = zoom
        ruler = Ruler(clock, grow=1)
        self.meter = DropDown(
            ["TIME", *METERS],
            hint="TIME SHOWS SECONDS. CHOOSE A BAR GRID TO PLACE SOUNDS AFTER A REST",
        )
        self.grid_speed = speed_field(
            15, "SPEED OF ONE SIXTEENTH NOTE FOR GRID AND NEW SOUNDS"
        )
        self.grid_label = sub_label()
        self.grid_label.visible = self.grid_speed.visible = False

        def set_grid(*_):
            groups = METERS.get(self.meter.value)
            self.grid_label.visible = self.grid_speed.visible = bool(groups)
            step = self.grid_speed.value / 120
            if groups:
                beat, _ = groups
                bpm = 60 / (beat * step)
                bpm = round(bpm, 1 if bpm >= 1 else 2)
                self.grid_label.text = f"GRID {bpm:g} BPM   SPEED"
            ruler.beats = (step, groups) if groups else None
            for lane in self.lanes:
                lane.beats = ruler.beats
                # A change of ruler must not discard an existing rest.
                if lane.step_ticks != self.grid_speed.value:
                    lane.step_ticks = self.grid_speed.value
                    self._column = None
                    if lane.gap:
                        self._reveal_mark(lane)

        self.meter.bind(value=set_grid)
        self.grid_speed.bind(value=set_grid)
        self.lanes = [
            ClipLane(self.paint_clip, self.paint_note, grow=1)
            for ch in range(max(1, len(pyxel.channels)))
        ]
        set_grid()
        for ch, lane in enumerate(self.lanes):
            lane.bind(begin=self.__on_lane_begin, cancel=self.__on_lane_cancel)
            lane.bind(selection=self.__on_lane_mark_change)
            lane.bind(caret=self.__on_lane_mark_change)
            lane.bind(
                open=lambda _, k, offset, ch=ch: self.open_sound(ch, k, offset=offset)
            )
        # A clip needs space for its number and contour. Scroll excess channels
        # together with their labels, preserving the four-channel layout.
        count = len(self.lanes)
        height = count * 18 + (count - 1) * THEME.row_gap
        lanes_view = ScrollView(
            _LaneColumn(*self.lanes),
            content_height=height,
            framed=False,
            fit="xy",
            grow=1,
            align_self="stretch",
            placeholder=invitation(
                "music", "PLACE SOUNDS HERE", lambda: not any(self.music().seqs)
            ),
        )
        self.lanes_view = lanes_view
        for lane in self.lanes:
            lane.timeline = lanes_view
        sync(lanes_view, "scroll_x", ruler, "scroll_x")

        def set_zoom(_, z):
            pitch = ZOOM_PITCH[z]
            left = lanes_view.scroll_x * pitch / ruler.pitch
            ruler.pitch, ruler.every = pitch, TIME_SPACING // pitch
            for lane in self.lanes:
                lane.pitch = pitch
            for lane in self.lanes:
                if lane.caret is not None or lane.selection:
                    self._reveal_mark(lane)
                    break
            else:
                lanes_view.scroll_to(left, lanes_view.scroll_y)

        zoom.bind(value=set_zoom)
        self.bind_time_zoom(ruler, self.lanes, lanes_view)

        self.channels = [Label(f"CH{ch}", grow=1) for ch in range(count)]
        channel_labels = ScrollView(
            _LaneColumn(*self.channels),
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

        self.previous, self.next = clip_buttons(THEME.icon_width)
        self.extend = ToggleButton(
            icon=ICONS["select"],
            hint="EXTEND THE SELECTION WITH < OR > OR CLICK ANOTHER CLIP",
        )
        self.extend.bind(value=self.__on_extend_change)
        self.previous.bind(
            click=lambda _: self.move_mark(pyxel.KEY_LEFT, self.extend.value)
        )
        self.next.bind(
            click=lambda _: self.move_mark(pyxel.KEY_RIGHT, self.extend.value)
        )
        self.whole = Button(
            "WHOLE", hint="SELECT THE WHOLE REST FOR REPLACEMENT", visible=False
        )
        self.whole.bind(click=lambda _: self.select_whole())
        self.where = sub_label()
        self.rest_steps = number(0, 99999, self.rest_hint, chars=5)
        self.rest_steps.bind(commit=self.__on_rest_steps)
        self.target = Label(grow=1)

        actions, buttons = clipboard_actions()
        for name, button in buttons.items():
            button.bind(click=lambda _, action=name: self.edit_clips(action))
        self.paste, self.trash = buttons["paste"], buttons["delete"]
        self.paste.hint = self.paste_hint
        self._copied_sounds = {}
        self._bank_sounds = {}
        self.repeat = Button(
            "REPEAT", hint="INSERT ANOTHER PLAY OF THE SELECTION RIGHT AFTER IT (R)"
        )
        self.before = Button(
            "INSERT", hint="INSERT BEFORE THE SELECTION (INSERT OR ESC)"
        )
        self.before.bind(click=lambda _: self.insert_before())
        self.create = Button("NEW SOUND")
        self.create.disabled_hint = "SELECT ONE CLIP TO EDIT A COPY"
        self.create.bind(click=lambda _: self.create_sound())
        self.source = source_button("SOUND", "EDIT THIS SOUND IN EVERY CLIP (ENTER)")
        self.source.disabled_hint = "SELECT ONE CLIP TO OPEN ITS SOUND"
        self.source.bind(click=lambda _: self.open_selected())
        self.repeat.bind(click=lambda _: self.edit_clips("repeat"))
        self.selection_actions = [
            buttons["copy"],
            buttons["cut"],
            self.repeat,
            self.before,
        ]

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
        panel = self.bank_panel(
            body,
            header=[
                self.length,
                self.arrange_button,
                Fill(),
                self.grid_label,
                self.grid_speed,
                self.meter,
                zoom,
                Gap(),
                self.transport,
            ],
            footer=[
                self.previous,
                self.next,
                self.extend,
                Gap(),
                self.where,
                self.rest_steps,
                self.target,
                self.whole,
                *actions,
                Gap(),
                self.repeat,
                self.before,
                self.create,
                self.source,
            ],
            grow=1,
        )

        self.shelf = self.make_shelf(lambda: self.used)
        self.shelf.bind(folded=lambda *_: self._refresh_shelf_caption())
        self.meter.bind(value=lambda *_: self._refresh_shelf_caption())
        self.shelf.shelf.bind(activate=self.__on_sound_select)
        self.add_child(Column(panel, self.shelf))

        self.index.bind(value=self.__on_music_change)
        self.refresh_bank()

    # Public methods

    def music(self):
        return pyxel.musics[self.index.value]

    def clips(self, ch):
        return self.lanes[ch].clips

    def inherit_clipboards(self, previous):
        super().inherit_clipboards(previous)
        self._copied_sounds = previous._copied_sounds
        self._bank_sounds = previous._bank_sounds
        self.paste.enabled = bool(self._clipboard)

    def bank_data(self):
        return tuple(tuple(seq) for seq in self.music().seqs)

    def shared_sounds(self):
        return sorted(k for k in self.used if len(self.usage.songs[k]) > 1)

    def bank_hint(self):
        if self.shared_sounds():
            return "COPY, CUT OR PASTE MUSIC. SEPARATE SOUNDS FROM OTHER SONGS"
        return "COPY, CUT OR PASTE THE WHOLE MUSIC"

    def bank_actions(self):
        actions = super().bank_actions()
        if self.shared_sounds():
            actions.append(
                (
                    "separate",
                    "SEPARATE SOUNDS",
                    "COPY SOUNDS SHARED WITH OTHER SONGS. KEEP REPEATS",
                )
            )
        return actions

    def clipboard_message(self, action, target):
        if action == "paste" and self.shared_sounds():
            self.show_message(
                f"PASTED TO {target}. SOUNDS ARE SHARED. SEPARATE THEM IN THE ... MENU",
                until_input=True,
            )
        else:
            super().clipboard_message(action, target)

    # Clips refer to numbers. Undo, import or another project can put a
    # different voice at the same number between copying and pasting.
    @staticmethod
    def _voices(clips):
        return {
            k: (sound_data(pyxel.sounds[k]), pyxel.sounds[k].total_sec())
            if 0 <= k < len(pyxel.sounds)
            else None
            for k in sorted(set(clips))
        }

    def _paste_numbers(self, originals, paste):
        current = self._voices(originals)
        for k, data in current.items():
            if data is None:
                self.show_message(f"MISSING SOUND {k}", until_input=True)
                return
        changed = [k for k in originals if originals[k] != current[k]]
        if not changed:
            paste()
            return
        count = len(changed)
        if count == 1:
            k = changed[0]
            status = "HAS CHANGED" if has_sound(pyxel.sounds[k]) else "IS NOW EMPTY"
            reason = f"SOUND {k} {status}."
        else:
            empty = sum(not has_sound(pyxel.sounds[k]) for k in changed)
            reason = f"{count} SOUNDS HAVE CHANGED."
            if empty:
                reason = f"{count} SOUNDS CHANGED, {empty} EMPTY."
        dialog = Dialog(
            "PASTE SOUND NUMBERS?",
            Column(Label(reason), Label("USE THE CURRENT SOUNDS?")),
            ok="PASTE",
        )
        dialog.bind(accept=lambda _: paste())
        dialog.open(self.app)

    def edit_bank(self, action):
        if action == "paste" and self._bank_clipboard is not None:
            self.root._state().finish_drags()
            edit = super().edit_bank
            self._paste_numbers(self._bank_sounds, lambda: edit("paste"))
            return
        if action != "separate":
            previous = self._bank_clipboard
            super().edit_bank(action)
            if previous is not self._bank_clipboard:
                self._bank_sounds = self._voices(
                    k for seq in self._bank_clipboard for k in seq
                )
            return
        self.root._state().finish_drags()
        shared = self.shared_sounds()
        if not shared:
            return
        for k in shared:
            if not 0 <= k < len(pyxel.sounds):
                self.show_message(f"MISSING SOUND {k}")
                return
            if not self.can_transfer_sound(pyxel.sounds[k]):
                return
        unit = "SOUND" if len(shared) == 1 else "SOUNDS"
        slots = self._free_sounds(len(shared))
        if len(slots) < len(shared):
            self.show_message(
                f"NEED {len(shared)} FREE {unit}. {len(slots)} AVAILABLE",
                until_input=True,
            )
            return

        # Copy each source once, including repeats on other channels.
        remap = dict(zip(shared, slots))
        before = self.bank_data()
        after = tuple(tuple(remap.get(k, k) for k in seq) for seq in before)
        ch = self._target()[0]
        mark = self._mark(self.lanes[ch])
        self.apply_edit(
            (self.index.value, *slots),
            self._bank_state((before, ch, mark), slots),
            ((after, ch, mark), tuple(sound_data(pyxel.sounds[k]) for k in shared), {}),
        )
        self.show_message(
            f"COPIED {len(shared)} {unit} FOR MUSIC {self.index.value}",
            until_input=True,
        )

    def empty_bank(self):
        return tuple(() for _ in self.music().seqs)

    def replace_bank(self, before, after):
        if before != after:
            ch = self._target()[0]
            lane = self.lanes[ch]
            self.apply_edit(
                self.index.value,
                (before, ch, self._mark(lane), self._song_view()),
                (after, ch, None),
            )

    def arrange_clips(self):
        self.root._state().finish_drags()
        ArrangementDialog(self).open(self.app)

    def insert_before(self):
        self._finish_selection()
        return self.deselect()

    def deselect(self):
        selection = self.selected()
        if not selection:
            return False
        ch, (k, _) = selection
        lane = self.lanes[ch]
        lane.selection = None
        lane.caret = k
        self._reveal_mark(lane)
        return True

    def rest_hint(self):
        if self.lanes[self._target()[0]].rest_step is not None:
            return "START STEP INSIDE THE REST. KEEP THE NEXT CLIP IN PLACE"
        return "REST BEFORE THE NEXT CLIP. ZERO USES NO EXTRA SOUND"

    def select_whole(self):
        self.lanes[self._target()[0]].rest_step = None

    def can_write(self, k):
        return (
            self.partner is not None
            and not self.usage.clips[k]
            and not has_sound(pyxel.sounds[k])
        )

    def sound_hint(self, k):
        ch, a, _ = self._target()
        lane = self.lanes[ch]
        if lane.rest_step is not None:
            speed, count = lane.rests[a]
            if self.can_write(k):
                return f"SOUND {k:02d}  WRITE INTO {count - lane.rest_step} REST STEPS"
            duration = ticks(pyxel.sounds[k])
            start = lane.rest_step
            length = duration / speed
            if not (0 < length <= count - start and length.is_integer()):
                return f"SOUND {k:02d} DOES NOT FIT. WHOLE REPLACES THE REST"
            return f"SOUND {k:02d}  PLACE AT STEP {start}, LEAVE {count - start - int(length)} REST STEPS"
        if self.can_write(k):
            action = "REPLACE AND WRITE NOTES" if self.selected() else "WRITE NOTES"
            return f"SOUND {k:02d}  EMPTY: CLICK TO {action}"
        sound = pyxel.sounds[k]
        label = duration_label(ticks(sound)) if has_sound(sound) else "EMPTY"
        action = (
            "REPLACE, HOLD TO ADD MORE" if self.selected() else "INSERT, HOLD TO REPEAT"
        )
        return f"SOUND {k:02d}  {label}: CLICK TO {action}"

    def create_sound(self):
        if self.lanes[self._target()[0]].rest_step is not None:
            self.new_sound()
        else:
            self.edit_copy()

    def edit_copy(self):
        self._finish_selection()
        ch, start, end = self._target()
        if end > start + 1:
            return
        if start < end:
            original = self.music().seqs[ch][start]
            if not 0 <= original < len(pyxel.sounds):
                self.show_message("MISSING SOUND")
                return
            sound = pyxel.sounds[original]
            if not self.can_transfer_sound(sound):
                return
            data = sound_data(sound)
        else:
            self.new_sound()
            return
        self._replace([], draft=data)

    def new_sound(self, slot=None):
        ch, start, end = self._target()
        speed = DEFAULT_SOUND_SPEED
        if self.meter.value in METERS:
            speed = self.grid_speed.value
        elif self.lanes[ch].clips:
            # Match the first replaced clip, or the preceding clip on insertion.
            index = start if start < end else max(0, start - 1)
            sound = self.music().seqs[ch][index]
            if 0 <= sound < len(pyxel.sounds):
                speed = pyxel.sounds[sound].speed
        else:
            # A second part can start at the same pace as the first.
            speed = self._common_speed() or DEFAULT_SOUND_SPEED
        if speed < 1:
            speed = DEFAULT_SOUND_SPEED
        self._replace([], draft=(speed, (), (), (), ()), slot=slot)

    # Let IN SONG audition the proposed arrangement. Until the first edit,
    # Back can discard it without touching either screen's history.
    def commit_pending(self):
        if self.pending:
            change, self.pending = self.pending, None
            self.record_edit(*change)

    def cancel_pending(self):
        if self.pending:
            (target, before, _), self.pending = self.pending, None
            self.restore_edit(target, before)
            self._unlink_sound()
            self.app._update_history()

    @contextmanager
    def saved_arrangement(self):
        if not self.pending:
            yield
            return
        target, before, after = self.pending
        self._set_banks(target, before)
        try:
            yield
        finally:
            self._set_banks(target, after)

    def selected(self):
        for ch, lane in enumerate(self.lanes):
            if lane.selection:
                return ch, lane.selection
        return None

    def open_selected(self):
        self._finish_selection()
        sel = self.selected()
        if sel and sel[1][0] == sel[1][1]:
            ch, (k, _) = sel
            lane = self.lanes[ch]
            offset = None
            if lane.rest_step is not None:
                offset = lane.rest_step * lane.rests[k][0]
            self.open_sound(ch, k, offset=offset)

    def open_sound(self, ch, k, *, navigate=False, offset=None):
        sound_screen = self.app.screens["sound"]
        sound = self.clips(ch)[k][0]
        if not 0 <= sound < len(pyxel.sounds):
            self.show_message(f"MISSING SOUND {sound}")
            return
        if navigate:
            lane = self.lanes[ch]
            lane.gap = 0
            lane.caret = k
            lane.selection = (k, k)
            self._reveal_mark(lane)
        sound_screen.open_clip(sound, offset=offset)
        label = f"MUSIC {self.index.value} CH{ch} #{k}"
        if self.meter.value in METERS:
            sound_screen.meter.value = self.meter.value
        if self.app.current != "sound":
            self.app.jump("sound", label)
        else:
            self.app.update_back_label(label)
        sound_screen.set_song(self.index.value, ch, k, sound)

    def step_sound(self, delta):
        self.root._state().finish_drags()
        if self.pending or not self.partner.song_matches():
            return
        _, ch, k, _ = self.partner.song
        if 0 <= k + delta < len(self.clips(ch)):
            self.open_sound(ch, k + delta, navigate=True)

    def insert(self, k):
        self._finish_selection()
        self._replace([k])

    def _finish_selection(self):
        for lane in self.lanes:
            lane.finish_drag()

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

    @staticmethod
    def _free_sounds(count, clips=()):
        used = used_sounds().union(clips)
        slots = []
        for i, sound in enumerate(pyxel.sounds):
            if len(slots) == count:
                break
            if i not in used and not has_sound(sound):
                slots.append(i)
        return slots

    def reserve_rest(self, speed, count, additions, exclude=(), *, rows=((), (), ())):
        # Reuse a detached rest only as-is. A sound can be used outside Music.
        data = speed, (-1,) * count, *rows
        for k, original in self._made_rests.items():
            if (
                original == data
                and k < len(pyxel.sounds)
                and k not in exclude
                and k not in additions
                and not self.usage.clips[k]
                and sound_data(pyxel.sounds[k]) == data
            ):
                additions[k] = data
                return k
        free = self._free_sounds(1, (*additions, *exclude))
        if not free:
            return None
        k = free[0]
        additions[k] = data
        return k

    def apply_arrangement(self, old, new, additions, *, draft_slot=None):
        changed = {
            k: data
            for k, data in additions.items()
            if k == draft_slot or sound_data(pyxel.sounds[k]) != data
        }
        if not changed:
            self.apply_edit(self.index.value, old, new)
            return
        target = (self.index.value, *changed)
        before = self._bank_state(old, changed)
        rests = {k: data for k, data in changed.items() if k != draft_slot}
        after = new, tuple(changed.values()), rests
        if draft_slot is not None:
            self.restore_edit(target, after)
            _, channel, (_, caret, *_) = new
            self.open_sound(channel, caret)
            self.pending = target, before, after
            self.app._update_history()
        else:
            self.apply_edit(target, before, after)

    def _replace(self, clips, *, target=None, draft=None, slot=None, select=False):
        ch, a, end = target or self._target()
        lane = self.lanes[ch]
        before = self.bank_data()
        old = (before, ch, self._mark(lane))
        seqs = list(before)
        while len(seqs) <= ch:
            seqs.append(())
        # Plan the whole edit before touching the sound bank. A placement
        # inside a rest must preserve both ends of that interval.
        fill = (
            target is None
            and lane.rest_step is not None
            and (bool(clips) or (draft is not None and not draft[1]))
        )
        lead, tail = lane.gap, 0
        remaining = None
        tail_rows = ()
        speed = self.grid_speed.value
        rows = ((), (), ())
        if fill:
            speed, count = lane.rests[a]
            lead = lane.rest_step
            source = sound_data(pyxel.sounds[seqs[ch][a]])
            rows = source[2:]
            if draft is not None:
                draft = speed, (-1,) * (count - lead), *rest_rows(rows, lead)
            else:
                duration = sum(ticks(pyxel.sounds[k]) for k in clips)
                if not 0 < duration <= (count - lead) * speed or duration % speed:
                    self.show_message(
                        "DOES NOT FIT. SELECT WHOLE TO REPLACE THE REST",
                        until_input=True,
                    )
                    return
                tail = count - lead - int(duration / speed)
                if tail:
                    tail_rows = rest_rows(rows, count - tail)
                    if not lead and self._made_rests.get(seqs[ch][a]) == source:
                        remaining = seqs[ch][a]
        additions = {}
        rests = []
        exclude = clips if slot is None else [slot]
        # Shorten only the active remainder we generated. Other channels,
        # songs and the user's own rest sounds must keep their durations.
        for size, pattern in ((lead, rows), (tail, tail_rows)):
            if not size:
                continue
            if (
                remaining is not None
                and remaining not in exclude
                and self.usage.clips[remaining] == 1
            ):
                rest = remaining
                additions[rest] = speed, (-1,) * size, *pattern
            else:
                rest = self.reserve_rest(speed, size, additions, exclude, rows=pattern)
            if rest is None:
                self.show_message("NO FREE SOUND FOR REST", until_input=True)
                return
            rests.append(rest)
        start = a + bool(lead)
        if draft is not None:
            if slot is None:
                free = self._free_sounds(1, additions)
                if not free:
                    self.show_message(
                        "NEED TWO FREE SOUNDS FOR REST AND NOTE"
                        if lead
                        else "NO FREE SOUND"
                    )
                    return
                slot = free[0]
            additions[slot] = draft
            clips = [slot]
        split = 1 if lead else 0
        inserted = (*rests[:split], *clips, *rests[split:])
        seqs[ch] = seqs[ch][:a] + inserted + seqs[ch][end:]
        caret = start + len(clips)
        if before == tuple(seqs):
            lane.selection, lane.caret = None, caret
            self._reveal_mark(lane)
            return
        selection = None
        if select or draft is not None:
            selection, caret = (start, caret - 1), start
        elif tail:
            selection = (caret, caret)
        new = (tuple(seqs), ch, (selection, caret, 0, None, 0 if tail else None))
        self.apply_arrangement(old, new, additions, draft_slot=slot)

    def paste_hint(self):
        ch, a, end = self._target()
        if self.lanes[ch].rest_step is not None:
            return f"PASTE AT REST STEP {self.lanes[ch].rest_step} ON CH{ch} (CTRL+V)"
        where = f"OVER {a}-{end - 1}" if end > a else f"AT {a}"
        count = len(self._clipboard or ())
        return f"PASTE {count} {'CLIP' if count == 1 else 'CLIPS'} ON CH{ch} {where} (CTRL+V)"

    def edit_clips(self, action):
        self._finish_selection()
        if action == "paste":
            if self._clipboard:
                self._paste_numbers(
                    self._copied_sounds, lambda: self._replace(self._clipboard)
                )
            return
        ch, a, end = self._target()
        if action in ("delete", "backspace"):
            if a == end:
                if action == "backspace":
                    a -= 1
                else:
                    end += 1
                if a < 0 or end > len(self.clips(ch)):
                    return
            self._replace([], target=(ch, a, end))
            return
        if a == end:
            return
        clips = list(self.music().seqs[ch])[a:end]
        if action == "repeat":
            self._replace(clips, target=(ch, end, end), select=True)
            return
        if action in ("copy", "cut"):
            self._clipboard = clips
            self._copied_sounds = self._voices(clips)
            self.clipboard_message(action, f"CH{ch} {clip_range(a, end)}")
            self.paste.enabled = True
        if action == "cut":
            self._replace([])

    def _bank_state(self, position, slots):
        sounds = tuple(sound_data(pyxel.sounds[i]) for i in slots)
        rests = {k: self._made_rests[k] for k in slots if k in self._made_rests}
        return position, sounds, rests

    def _set_banks(self, target, state):
        position, sounds, rests = state
        for slot, data in zip(target[1:], sounds):
            self._made_rests.pop(slot, None)
            set_sound_data(pyxel.sounds[slot], data)
        self._made_rests.update(rests)
        pyxel.musics[target[0]].seqs[:] = position[0]

    def edit_slots(self, target):
        if isinstance(target, tuple):
            return [("MUSIC", target[0]), *(("SOUNDS", i) for i in target[1:])]
        return [("MUSIC", target)]

    def shown_slots(self):
        return super().shown_slots() | {("SOUNDS", i) for i in self.used}

    def restore_edit(self, bank, state):
        if isinstance(bank, tuple):
            self._set_banks(bank, state)
            if self.partner:
                self.partner.forget_positions(bank[1:])
                if self.partner.index.value in bank[1:]:
                    self.partner.refresh_bank()
            self.index.value = bank[0]
            state = state[0]
        else:
            self.index.value = bank
            self.music().seqs[:] = state[0]
        _, channel, mark, *view = state
        # Playback keeps the arrangement it started with
        if self.playing:
            self.act("stop")
        self.refresh_arrangement()
        for lane in self.lanes:
            lane.selection = lane.caret = None
            lane.gap = 0
        # A whole-song paste starts a fresh view. Undo restores the old one.
        if mark is None:
            self._fit_song()
            return
        if view:
            self._restore_view(view[0])
        lane = self.lanes[channel]
        self._restore_mark(lane, mark)
        if lane.caret is not None:
            self._reveal_mark(lane)

    def _mark(self, lane):
        return lane.selection, lane.caret, lane.gap, self._column, lane.rest_step

    def _restore_mark(self, lane, mark):
        lane.selection, lane.caret, lane.gap, self._column, step = mark
        if step is not None and lane.selection and lane.selection[0] in lane.rests:
            lane.rest_step = min(step, lane.rests[lane.selection[0]][1] - 1)

    def _reveal_mark(self, lane, *, follow_edge=True):
        view = self.lanes_view
        x, y, width, height = lane.focus_rect()
        # Keep both ends inside the one-pixel frame.
        view.viewport.reveal(x - 1, lane.y + y, width + 2, height)
        # If the range cannot fit, show the moving edge, not the anchor.
        if follow_edge and lane.selection and width + 2 > view.view_width:
            first, last = lane.selection
            forward = first != last and lane.caret == first
            left = x + width + 1 - view.view_width if forward else x - 1
            view.scroll_to(left, view.scroll_y)

    @staticmethod
    def _time_span(lane, k):
        return lane.cursor_time(k), lane.time_at(k + 1) if k < len(lane.clips) else None

    def move_mark(self, key, extend):
        self._finish_selection()
        ch, a, end = self._target()
        lane = self.lanes[ch]
        anchor = lane.caret if lane.caret is not None else a
        k = end - 1 if lane.selection and anchor == a else a
        gap = 0
        rest_step = None
        column = None
        # An insertion caret lies between clips. Start on the side the
        # user is extending towards, including Home and End.
        if extend and not lane.selection and key not in (pyxel.KEY_UP, pyxel.KEY_DOWN):
            if key in (pyxel.KEY_LEFT, pyxel.KEY_HOME):
                anchor -= 1
            if not 0 <= anchor < len(lane.clips):
                return
        if key in (pyxel.KEY_UP, pyxel.KEY_DOWN):
            dest = ch + (1 if key == pyxel.KEY_DOWN else -1)
            if not 0 <= dest < len(self.lanes):
                return
            # Keep the original time across channels, even when a long
            # clip on an intermediate channel starts much earlier.
            # Undo can restore this mark after a clip or gap changed length.
            if self._column and self._column[2] == self._time_span(lane, k):
                tick, from_gap, _ = self._column
            else:
                tick, from_gap = (
                    lane.cursor_time(k),
                    bool(lane.gap) or lane.rest_step is not None,
                )
            lane = self.lanes[dest]
            k = lane.index_at(tick)
            if k in lane.rests and (from_gap or tick > lane.time_at(k)):
                rest_step = lane.rest_step_at(tick, k)
            if lane.beats or from_gap:
                gap = lane.gap_at(tick)
            column = tick, from_gap or bool(gap)
            extend = False
        elif key in (pyxel.KEY_HOME, pyxel.KEY_END):
            extend = extend and bool(lane.clips)
            k = 0 if key == pyxel.KEY_HOME else len(lane.clips)
            if extend:
                k = min(k, len(lane.clips) - 1)
        elif extend and lane.clips:
            k = k + (1 if key == pyxel.KEY_RIGHT else -1) if lane.selection else anchor
            k = max(0, min(k, len(lane.clips) - 1))
        else:
            k = end if key == pyxel.KEY_RIGHT or lane.gap else a - 1
            k = max(0, min(k, len(lane.clips)))
            extend = False
        lane.rest_step = None
        lane.gap = gap
        lane.caret = anchor if extend else k
        lane.selection = (
            (min(anchor, k), max(anchor, k))
            if extend
            else ((k, k) if k < len(lane.clips) else None)
        )
        lane.rest_step = rest_step
        self._column = (*column, self._time_span(lane, k)) if column else None
        self._reveal_mark(lane)

    def shortcut(self, e):
        self._finish_selection()
        if super().shortcut(e):
            return True
        if not e.alt and not e.control and e.key in STEP_KEYS:
            self.move_mark(e.key, e.shift)
            return True
        if not e.alt and not e.control and not e.shift and e.key == pyxel.KEY_R:
            if not e.repeat:
                self.edit_clips("repeat")
            return True
        if not e.alt:
            ch, a, end = self._target()
            lane = self.lanes[ch]
            if not e.control and e.key == pyxel.KEY_INSERT:
                self.insert_before()
                return True
            if not e.control and e.key in ENTER_KEYS:
                if not e.repeat:
                    if lane.selection and not e.shift:
                        self.open_selected()
                    else:
                        self.create_sound()
                return True
            if e.control and e.key == pyxel.KEY_A:
                if lane.clips:
                    lane.gap = 0
                    lane.rest_step = None
                    lane.selection, lane.caret = (0, len(lane.clips) - 1), 0
                return True
            if e.control and e.key in (pyxel.KEY_U, pyxel.KEY_D):
                if lane.selection and pyxel.sounds:
                    delta = 1 if e.key == pyxel.KEY_U else -1
                    data = self.bank_data()
                    seqs = list(data)
                    seq = seqs[ch]
                    shifted = self.shift_values(
                        seq[a:end], delta, len(pyxel.sounds) - 1, "SOUND NUMBER"
                    )
                    if shifted is None:
                        return True
                    seqs[ch] = seq[:a] + shifted + seq[end:]
                    mark = (ch, self._mark(lane))
                    self.apply_edit(
                        self.index.value, (data, *mark), (tuple(seqs), *mark)
                    )
                return True
            if not e.control and e.key == pyxel.KEY_BACKSPACE:
                if lane.gap:
                    self._column = None
                    lane.gap = 0
                    self._reveal_mark(lane)
                else:
                    self.edit_clips("backspace")
                return True
        if self.transport.shortcut(e, self.playing):
            return True
        if not e.alt:
            action = CLIPBOARD_KEYS.get(e.key) if e.control else None
            if not e.control and e.key == pyxel.KEY_DELETE:
                action = "delete"
            if action:
                self.edit_clips(action)
                return True
        return False

    def _playback_start(self):
        ch, step, _ = self._target()
        lane = self.lanes[ch]
        if not lane.selection and lane.caret is None:
            return 0
        tick = lane.cursor_time(step)
        # An append caret can still be inside a longer channel.
        if step == len(lane.clips) and isfinite(tick) and tick >= self.duration:
            return 0
        return tick

    def playback_hint(self):
        start = self._playback_start()
        if not isfinite(start):
            return NO_FIXED_END
        where = "START" if not start else time_label(start)
        return f"PLAY FROM {where} (SHIFT+SPACE)"

    def play_from(self, lane, tick, loop):
        start = seek_seconds(tick, lane.clips)
        if 0 < tick < lane.times[-1]:
            start = self._align_seek(lane, tick, start)
        pyxel.playm(self.index.value, sec=start, loop=loop)

    @staticmethod
    def _align_seek(lane, tick, start):
        # Crossing a PCM clip rounds the rest of the seek down to whole
        # samples. Measure the actual position without playing into the mix.
        probe = pyxel.Channel()
        probe.play([index for index, _ in lane.clips], sec=start)
        position = probe.play_pos()
        if position is None:
            return start
        index, elapsed = position
        sound, duration = lane.clips[index]
        unit = tick_seconds(duration)
        behind = index < lane.index_at(tick)
        if behind and isinstance(duration, int):
            # A recording can cover notes of the same nominal length.
            # Check whether the clip really ends on the step clock.
            probe.play(sound, sec=seek_seconds(duration))
            if probe.play_pos() is not None:
                unit = 1 / 120
        missing = (tick - lane.time_at(index)) * unit - elapsed
        if behind or missing > 0:
            start += max(0, missing) + 1 / 22050
        return start

    def act(self, name):
        self.shelf.listen.stop()
        if name in ("play", "playcur"):
            if not pyxel.channels:
                self.show_message("NO PLAYBACK CHANNELS")
                return
            start = self._playback_start() if name == "playcur" else 0
            if not isfinite(start):
                self.show_message(NO_FIXED_END)
                return
            try:
                self.play_from(self.lanes[self._target()[0]], start, self.looping)
            except Exception as err:  # noqa: BLE001 - Native playback raises plain Exception.
                self.show_message(str(err).upper())
                return
            self.playing = True
            self.start_following(self.lanes_view)
        elif name == "stop":
            pyxel.stop()
            self.playing = False
        elif name == "loop":
            self.looping = self.transport.toggle_loop(
                self.looping, playing=self.playing
            )
        self.transport.show(playing=self.playing, looping=self.looping)

    def view_fields(self):
        return (self.index, self.grid_speed, self.rest_steps)

    def status(self):
        text = f"MUSIC {self.index.value}   "
        ch, step, end = self._target()
        lane = self.lanes[ch]
        if step < end:
            if lane.rest_step is not None:
                remaining = lane.rests[step][1] - lane.rest_step
                return (
                    f"{text}CH{ch}  STEP {lane.rest_step} IN REST   "
                    f"REMAINING {remaining}   WHOLE SELECTS THE CLIP"
                )
            tick = lane.time_at(step)
            what = (
                f"CLIP {step}: SOUND {lane.clips[step][0]:02d}"
                if end == step + 1
                else clip_range(step, end)
            )
        else:
            tick = lane.cursor_time(step)
            what = "INSERT"
        position = time_label(tick) if isfinite(tick) else "?"
        text += f"CH{ch} {what} AT {position}"
        # At low zoom several clips can occupy one pixel. The two buttons
        # below the tracks still reach each one, including from the end.
        if lane.clips and not lane.gap and not self.extend.value:
            k = min(step, len(lane.clips) - 1)
            if lane.edges[k + 1] - lane.edges[k] < THEME.icon_width:
                return text + "   USE < > BELOW THE TRACKS TO PICK A CLIP"
        if (
            lane.caret == len(lane.clips)
            and step == end
            and not lane.beats
            and not lane.gap
        ):
            text += "   TO START LATER, CHANGE TIME TO A METER LIKE 4/4"
        return text

    # Helpers

    def refresh_arrangement(self):
        self.usage.refresh()
        self.used = used_sounds(self.index.value)
        self.refresh_length()

    def forget_rests(self, slots):
        for k in slots:
            self._made_rests.pop(k, None)

    def refresh_length(self, changed_sounds=()):
        self.forget_rests(changed_sounds)
        # Playback still uses the notes and timing from before the edit.
        if not self.used.isdisjoint(changed_sounds):
            if self.playing:
                self.act("stop")
            if self.partner and self.partner.in_song:
                self.partner.act("stop")
        seqs = self.music().seqs
        durations = {}
        rests = {}
        moved = None
        for ch, lane in enumerate(self.lanes):
            clips = []
            for k in seqs[ch] if ch < len(seqs) else ():
                if k not in durations:
                    durations[k] = (
                        ticks(pyxel.sounds[k]) if 0 <= k < len(pyxel.sounds) else 0
                    )
                    if 0 <= k < len(pyxel.sounds) and durations[k] > 0:
                        voice = pyxel.sounds[k]
                        if durations[k] == len(voice.notes) * voice.speed and all(
                            n == -1 for n in voice.notes
                        ):
                            rests[k] = voice.speed, len(voice.notes)
                clips.append((k, durations[k]))
            # Editing a shared sound can move every later clip. Preserve a
            # manual scroll if the marked interval itself hasn't moved.
            marked = lane.selection or lane.caret is not None
            previous = (
                lane.focus_rect() if marked and len(clips) == len(lane.clips) else None
            )
            lane.set_clips(clips)
            lane.rests = {i: rests[k] for i, (k, _) in enumerate(clips) if k in rests}
            if lane.rest_step is not None and (
                lane.caret not in lane.rests
                or lane.rest_step >= lane.rests[lane.caret][1]
            ):
                lane.rest_step = None
            if previous is not None and lane.focus_rect() != previous:
                moved = lane
        if moved is not None:
            self._reveal_mark(moved, follow_edge=False)
        self.duration = max(lane.times[-1] for lane in self.lanes)
        self.transport.set_playable(self.duration, "ADD A SOUND WITH NOTES TO PLAY")
        self.length.text = time_label(self.duration)
        self._refresh_shelf_caption()

    def _refresh_shelf_caption(self):
        if self.used:
            caption = f"{len(self.used)} USED IN THIS MUSIC"
            if shared := len(self.shared_sounds()):
                caption += f"   {shared} SHARED WITH OTHER SONGS"
        else:
            target = "CHANNEL" if self.meter.value == "TIME" else "START"
            if self.shelf.folded:
                action = "NEW SOUND OR OPEN THE LIST"
            elif any(has_sound(s) for s in pyxel.sounds):
                action = "A SOUND BELOW OR NEW SOUND"
            else:
                action = "NEW SOUND TO WRITE NOTES"
            caption = f"PICK A {target}, THEN {action}"
        self._shelf_caption = caption

    def _unlink_sound(self):
        # The clip that opened Sound no longer belongs to this arrangement.
        if self.partner and self.partner.song is not None:
            self.partner.song = None
            self.app.update_back_label(f"MUSIC {self.index.value}")

    def _common_speed(self):
        speeds = {
            pyxel.sounds[k].speed
            for k in self.used
            if 0 <= k < len(pyxel.sounds) and pyxel.sounds[k].notes
        }
        return speeds.pop() if len(speeds) == 1 else None

    def _song_view(self):
        view = self.lanes_view
        return (
            view.scroll_x / self.lanes[0].pitch,
            view.scroll_y,
            self.meter.value,
            self.grid_speed.value,
            self.zoom.value,
        )

    def _restore_view(self, position):
        seconds, y, meter, speed, zoom = position
        self.zoom.value = zoom
        self.grid_speed.value = speed
        self.meter.value = meter
        self.lanes_view.scroll_to(seconds * self.lanes[0].pitch, y)

    def _fit_song(self):
        if speed := self._common_speed():
            self.grid_speed.value = speed
        # Allow 432 pixels for clips, leaving room for the end marker.
        # Reserve 8X for editing details, even when starting an empty song.
        self.zoom.value = next(
            (
                z
                for z in ("4X", "2X", "1X")
                if self.duration * ZOOM_PITCH[z] <= 432 * 120
            ),
            "1/2X",
        )
        self.lanes_view.scroll_to(0, 0)

    def refresh_bank(self, *, resume=False):
        self._unlink_sound()
        if self.playing:
            self.act("stop")
        for lane in self.lanes:
            lane.selection = lane.caret = None
            lane.gap = 0
        self.refresh_arrangement()
        if not resume:
            self._fit_song()

    # Event handlers

    def __on_music_change(self, *_):
        anchor = None
        for ch, lane in enumerate(self.lanes):
            caret = lane.selection[0] if lane.selection else lane.caret
            if caret is not None:
                # A position inside a rest is an insertion point. Dropping
                # it inserts before the entire rest and shifts the song.
                rest = None
                if lane.rest_step is not None:
                    rest = lane.clips[caret][0], lane.rests[caret], lane.rest_step
                anchor = ch, caret, lane.gap, self._column, rest
                break
        previous = self.switch_position((self._song_view(), anchor))
        self.refresh_bank(resume=previous is not None)
        if previous is None:
            return
        # The gap is measured in grid steps. Restore their duration first.
        position, anchor = previous
        self._restore_view(position)
        if anchor is not None:
            ch, caret, gap, column, rest = anchor
            lane = self.lanes[ch]
            lane.caret = min(caret, len(lane.clips))
            lane.gap = gap
            if rest:
                sound, timing, step = rest
                if lane.rests.get(caret) == timing and lane.clips[caret][0] == sound:
                    lane.selection = (caret, caret)
                    lane.rest_step = step
            self._column = column
            self._reveal_mark(lane)

    def __on_sound_select(self, shelf, k):
        self._finish_selection()
        if self.can_write(k):
            self.new_sound(k)
        else:
            lane = self.lanes[self._target()[0]]
            start = lane.rest_step
            self.insert(k)
            # A held press that filled the rest must not switch to insertion.
            if start is not None and lane.rest_step is None:
                shelf.stop_repeat()

    def __on_extend_change(self, _, extend):
        for lane in self.lanes:
            lane.extend = extend

    # The mark belongs to the whole song. A cancelled touch may need to
    # restore a selection on a different channel, or no mark at all.
    def __on_lane_begin(self, _, pointer):
        self.stop_following()
        self._finish_selection()
        lane = self.lanes[self._target()[0]]
        pointer.data["mark"] = lane, self._mark(lane)
        self._column = None

    def __on_rest_steps(self, _, steps):
        self._finish_selection()
        ch, start, end = self._target()
        lane = self.lanes[ch]
        if lane.rest_step is not None:
            self._column = None
            lane.rest_step = min(steps, lane.rests[start][1] - 1)
            self._reveal_mark(lane)
        elif start == end == len(lane.clips) and isfinite(lane.times[-1]):
            self._column = None
            lane.caret = start
            lane.gap = steps
            self._reveal_mark(lane)

    def __on_lane_cancel(self, owner, pointer):
        owner.selection = owner.caret = None
        owner.gap = 0
        lane, mark = pointer.data["mark"]
        self._restore_mark(lane, mark)

    # One selection or caret at a time across the lanes
    def __on_lane_mark_change(self, owner, mark):
        self._column = None
        owner.rest_step = None
        if mark is None:
            return
        for lane in self.lanes:
            if lane is not owner:
                lane.selection = lane.caret = None
                lane.gap = 0

    def on_update(self):
        super().on_update()
        sel = self.selected()
        for button in self.selection_actions:
            button.enabled = sel is not None

        ch, start, end = self._target()
        self.source.text = (
            f"SOUND {self.music().seqs[ch][start]:02d}" if end == start + 1 else "SOUND"
        )
        lane = self.lanes[ch]
        self.arrange_button.enabled = bool(lane.clips) and not lane.gap
        self.arrange_button.disabled_hint = "SELECT A CLIP TO ARRANGE"
        self.previous.enabled = start > 0 or lane.gap > 0
        self.previous.hint = (
            "RETURN TO END OF CHANNEL (LEFT)" if lane.gap else "PREVIOUS CLIP (LEFT)"
        )
        self.extend.enabled = sel is not None
        if not sel:
            self.extend.value = False
        self.next.enabled = start < len(lane.clips)
        self.next.hint = "NEXT CLIP (RIGHT)"
        if self.extend.value:
            self.previous.hint = "EXTEND TO PREVIOUS CLIP (SHIFT+LEFT)"
            self.next.hint = "EXTEND TO NEXT CLIP (SHIFT+RIGHT)"
            head = end - 1 if lane.caret == start else start
            self.previous.enabled = head > 0
            self.next.enabled = head + 1 < len(lane.clips)
        self.trash.enabled = start < len(lane.clips)
        self.source.enabled = end == start + 1
        self.create.enabled = end - start <= 1
        filling = lane.rest_step is not None
        self.whole.visible = filling
        self.rest_steps.max = lane.rests[start][1] - 1 if filling else 99999
        self.create.text = "EDIT COPY" if sel and not filling else "NEW SOUND"
        self.create.hint = (
            "COPY THIS SOUND AND EDIT ONLY THIS CLIP (SHIFT+ENTER)"
            if sel
            else "INSERT AN UNUSED SOUND AND EDIT IT (ENTER)"
        )
        self.where.text = "REPLACE" if sel else "INSERT AT"
        self.target.text = f"CH{ch} {clip_range(start, end)}"

        caption = self._shelf_caption
        if end == start + 1:
            sound = self.music().seqs[ch][start]
            count = self.usage.clips[sound]
            if count > 1:
                self.target.text += f"  {count} USES"
            scope = "ORIGINAL" if count == 1 else f"ALL {count} CLIPS"
            songs = len(self.usage.songs[sound])
            if songs > 1:
                scope += f" IN {songs} SONGS"
            local = "NEW SOUND: HERE ONLY" if filling else "EDIT COPY: THIS CLIP ONLY"
            caption = f"{local}   SOUND {sound:02d}: {scope}"
        elif end > start + 1:
            caption = "ARRANGE TO MOVE, REPEAT OR ADD RESTS ACROSS CHANNELS"
        self.shelf.caption.text = caption
        self.rest_steps.visible = bool(
            filling
            or lane.gap
            or (lane.beats and start == len(lane.clips) and isfinite(lane.times[-1]))
        )
        if self.rest_steps.visible and not filling:
            self.where.text = f"CH{ch}  REST"
            self.rest_steps.value = lane.gap
            self.target.text = "STEPS"
        if filling:
            self.where.text = "STEP"
            self.rest_steps.value = lane.rest_step
            self.target.text = ""
            self.create.hint = "WRITE INTO THE REMAINING REST STEPS"
        target = lane
        for ch, lane in enumerate(self.lanes):
            lane.insert_target = lane is target
            self.channels[ch].color = (
                self.theme.ink if lane.insert_target else self.theme.secondary
            )
            lane.loop_end = self.duration if self.looping else None
            lane.playhead = (
                pyxel.play_pos(ch)
                if self.playing and ch < len(pyxel.channels)
                else None
            )
        self.shelf.shelf.lit = {
            lane.clips[lane.playhead[0]][0]
            for lane in self.lanes
            if lane.playhead_x() is not None
        }
        self.on_beat = False
        if self.playing:
            lane = (
                target
                if target.playhead
                else next((part for part in self.lanes if part.playhead), None)
            )
            if lane is None:
                self.playing = False
                self.transport.show(playing=False, looping=self.looping)
            elif (x := lane.playhead_x()) is not None:
                self.follow_playhead(self.lanes_view, x)
                k, seconds = lane.playhead
                sound, duration = lane.clips[k]
                if has_steps(sound, duration):
                    beat, _ = METERS.get(self.meter.value, METERS["4/4"])
                    length = beat * step_length(pyxel.sounds[sound])
                    self.on_beat = in_air(seconds, length)

    # Drawing

    def paint_clip(self, g, clip, x, y, w, h, selected, *, min_width, playing=False):
        theme = g.theme
        sound = clip[0]
        if min_width < theme.text_width("00") + 4:
            if selected or playing:
                g.rect(x, y, w, h, theme.accent if selected else theme.active)
            if 0 <= sound < len(pyxel.sounds):
                notes = pyxel.sounds[sound].notes
                if any(n >= 0 for n in notes):
                    g.rect(
                        x,
                        y + h // 2 - 2,
                        w,
                        5,
                        theme.face if selected else NOTE_COLOR,
                    )
                else:
                    g.hline(
                        x, y + h // 2, w, theme.face if selected else theme.secondary
                    )
            return
        ink, face = self._clip_colors(theme, selected, playing)
        # Share the separator between adjacent clips. Leave one pixel of
        # air between the first clip and the lane's outer frame.
        left = max(2, x - 1)
        border = theme.ink if playing else theme.muted
        g.frame(left, y, x + w + 1 - left, h, border, face)
        self._draw_clip_number(g, sound, x, y, min_width, ink)
        if not 0 <= sound < len(pyxel.sounds):
            return
        box = contour_box(theme, sound, x, y, w, h, min_width)
        if box:
            contour(g, pyxel.sounds[sound], *box, ink if selected else None)

    @staticmethod
    def _clip_colors(theme, selected, playing):
        if selected:
            return theme.active if playing else theme.face, theme.ink
        return theme.ink, theme.active if playing else theme.face

    @staticmethod
    def _draw_clip_number(g, sound, x, y, min_width, ink):
        theme = g.theme
        label = f"{sound:02d}"
        if min_width >= theme.text_width(label + " REST") + 4 and 0 <= sound < len(
            pyxel.sounds
        ):
            notes = pyxel.sounds[sound].notes
            if notes and all(n < 0 for n in notes):
                label += " REST"
        margin = (min_width - theme.text_width(label)) // 2
        if margin >= 2:
            draw_time_label(g, x + min(3, margin), y + 3, label, ink)

    def paint_note(self, g, clip, x, y, w, h, selected, seconds, *, min_width):
        theme = g.theme
        index, duration = clip
        if min_width < theme.text_width("00") + 4:
            return
        # Keep the number readable in front of the playhead.
        ink, _ = self._clip_colors(theme, selected, True)
        self._draw_clip_number(g, index, x, y, min_width, ink)
        if not has_steps(index, duration):
            return
        sound = pyxel.sounds[index]
        step = step_at(sound, seconds)
        box = contour_box(theme, index, x, y, w, h, min_width)
        if box and is_heard(sound, step):
            up = in_air(seconds, step_length(sound))
            color = theme.face if selected else theme.ink
            draw_contour_note(g, sound, step, up, *box, color)


# MML and PCM keep their own time, so their notes do not follow the playback.
def has_steps(sound, duration):
    return 0 <= sound < len(pyxel.sounds) and isinstance(duration, int)


# The shape of a clip goes below its number, when that fits
def contour_box(theme, sound, x, y, w, h, min_width):
    top = 11 if min_width >= theme.text_width(f"{sound:02d}") + 4 else 2
    if h <= top + 2:
        return None
    pad = min(3, (w - 1) // 2)
    return x + pad, y + top, w - 2 * pad, h - top - 2


# A split rest can later become notes. Preserve the phase of each row.
def rest_rows(rows, start):
    result = []
    for row in rows:
        offset = start % len(row) if row else 0
        result.append(row[offset:] + row[:offset])
    return tuple(result)


def time_label(duration):
    return duration_label(duration, clock=True)


def clock(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"
