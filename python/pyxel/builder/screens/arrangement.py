from math import gcd, isfinite

import pyxel

from ..parts.audio import METERS, duration_label
from ..parts.icons import ICONS
from ..ui import (
    Chip,
    Column,
    Dialog,
    DropDown,
    Gap,
    Label,
    Row,
    ScrollView,
    ToggleButton,
)
from .common import THEME, number, sub_label


class SoundOrder(Label):
    outset = (1, 0, 1, 0)  # One pixel of selection color beside the digits

    def set_order(self, sequence, first, digits, start, stop):
        self.highlight = None
        if sequence is None:
            self.text = "-"
            return
        # Keep the two rows aligned, including banks beyond sound 99.
        prefix = "... " if first else ""
        count = (THEME.chip_width + THEME.long_width) // THEME.char_width
        last = min(len(sequence), first + (count + 1) // (digits + 1))
        order = " ".join(f"{n:0{digits}d}" for n in sequence[first:last])
        suffix = " ..." if last < len(sequence) else ""
        self.text = prefix + (order or "-") + suffix
        if start < min(stop, last):
            x = len(prefix) + (start - first) * (digits + 1)
            width = (min(stop, last) - start) * (digits + 1) - 1
            self.highlight = x, width

    def on_draw(self, g):
        if self.highlight:
            x, width = self.highlight
            cw, h = self.theme.char_width, self.theme.text_height
            g.rect(
                x * cw - 1,
                (self.height - h) // 2 - 1,
                width * cw + 1,
                h + 2,
                self.theme.selection,
            )
        super().on_draw(g)


class ArrangementDialog(Dialog):
    # Variables:
    #   ok_enabled
    #
    # Events:
    #   accept
    #   cancel
    #   close

    def __init__(self, music):
        self.music = music
        self.channel, self.start, self.end = music._target()
        lane = music.lanes[self.channel]
        a, b = self.start, self.end
        title = f"ARRANGE   CH{self.channel}"
        if a != b:
            title += f"   {clip_range(a, b)}"
        elif a == len(lane.clips):
            title += "   AT END"
        else:
            title += f"   BEFORE CLIP {a}"
        self.actions = {}
        choices = Column(gap=THEME.row_gap)
        for name, enabled in (
            ("MOVE LEFT", a != b and a > 0),
            ("MOVE RIGHT", a != b and b < len(lane.clips)),
            ("REPEAT", a != b),
            ("REPEAT TO END", True),
            ("MAKE REST", a != b),
            ("INSERT REST", True),
            ("REST TO END", True),
        ):
            if name in ("REPEAT", "MAKE REST"):
                choices.add_child(Gap())
            icon = ICONS[name.lower().replace(" ", "_")]
            button = Chip(name, icon=icon, enabled=enabled)
            button.bind(click=self.__on_action)
            choices.add_child(button)
            self.actions[name] = button
        # A swap of identical clips can still move another channel, but makes
        # a poor first preview when only this channel is selected.
        clips = lane.clips[a:b]
        if not clips:
            self.action = "INSERT REST"
        elif b < len(lane.clips) and any(c != lane.clips[b] for c in clips):
            self.action = "MOVE RIGHT"
        elif a and any(c != lane.clips[a - 1] for c in clips):
            self.action = "MOVE LEFT"
        else:
            self.action = "REPEAT"
        _, bar = METERS.get(music.meter.value, (4, 16))
        self.steps = number(bar, 99999, "STEPS OF REST BEFORE THE SELECTION", chars=5)
        self.steps.min = 1
        self.steps.bind(value=self.__on_change)
        self.gap_row = Row(Label("STEPS"), self.steps)
        self.copies = number(1, 99999, "EXTRA PLAYS AFTER THE SELECTION", chars=5)
        self.copies.min = 1
        self.copies.bind(value=self.__on_change)
        self.repeat_row = Row(Label("COPIES"), self.copies)
        self.scope = DropDown(
            ["SELECTION", "CHANNEL"],
            value="SELECTION" if b == len(lane.clips) else "CHANNEL",
            width=THEME.chip_width,
        )
        self.scope.bind(value=self.__on_change)
        self.buttons = {}
        rows = []
        for ch, part in enumerate(music.lanes):
            if ch == self.channel or not part.clips:
                continue
            button = ToggleButton(f"CH{ch}", width=THEME.wide_width)
            button.bind(value=self.__on_change)
            if len(self.buttons) % 8 == 0:
                rows.append(Row())
            self.buttons[ch] = button
            rows[-1].add_child(button)
        channels = Column(*rows)
        if len(rows) > 5:
            channels = ScrollView(
                channels,
                height=5 * (THEME.control_height + THEME.row_gap),
                bars="v",
                framed=False,
                fit="x",
            )
        self.summary = sub_label()
        self.order_label = Label()
        self.before = SoundOrder()
        self.after = SoundOrder()
        if rows:
            context = Column(Label("ALSO APPLY TO"), channels, gap=THEME.row_gap)
        else:
            context = Column(
                Row(
                    sub_label("START", width=THEME.wide_width),
                    Label(duration_label(lane.times[a], clock=True)),
                ),
                Row(
                    sub_label("LENGTH", width=THEME.wide_width),
                    Label(duration_label(lane.times[b] - lane.times[a])),
                ),
                gap=THEME.row_gap,
            )
        settings = Column(
            context,
            Gap(),
            Row(self.gap_row, self.repeat_row, self.scope, height=THEME.control_height),
            self.summary,
            Gap(),
            self.order_label,
            Row(sub_label("BEFORE", width=THEME.wide_width), self.before),
            Row(sub_label("AFTER", width=THEME.wide_width), self.after),
            gap=THEME.row_gap,
            grow=1,
        )
        super().__init__(
            title,
            Row(choices, Gap(), settings, align="center"),
            ok="APPLY",
            width=390 if len(self.buttons) > 6 else 336,
        )
        self.bind(accept=self.__on_accept)
        self.__on_change()

    def initial_focus(self):
        return self.ok_button if self.ok_enabled else self.actions[self.action]

    def __on_action(self, button):
        self.action = button.text
        self.__on_change()

    def __on_change(self, *_):
        for name, button in self.actions.items():
            button.latched = name == self.action
        self.gap_row.visible = self.action == "INSERT REST"
        self.repeat_row.visible = self.action == "REPEAT"
        self.scope.visible = (
            self.action == "REPEAT TO END"
            and self.start < self.end
            and (self.start > 0 or self.end < len(self.music.lanes[self.channel].clips))
        )
        self.change = None
        try:
            self.change = self._plan()
        except ValueError as err:
            self.summary.text = str(err)
            self.ok_enabled = False
            self._preview(self.channel, self.music.bank_data()[self.channel], None)
        else:
            self.ok_enabled = True
            (before, ch, _), (after, _, _), _ = self.change
            # A channel already at the end can stay unchanged while others grow.
            if before[ch] == after[ch]:
                ch = next(i for i in self.buttons if before[i] != after[i])
            self._preview(ch, before[ch], after[ch])

    def _preview(self, ch, before, after):
        index = self.start
        if after is not None:
            index = next(
                (i for i, (a, b) in enumerate(zip(before, after)) if a != b),
                min(len(before), len(after)),
            )
        elif self.action in ("REPEAT TO END", "REST TO END"):
            index = len(before)
        first = max(0, index - 3)
        self.order_label.text = f"CH{ch} SOUND ORDER"
        if first:
            self.order_label.text += f" FROM CLIP {first}"
        # A shared suffix moves when a block is inserted, but its sounds
        # are unchanged. Mark only the changed part of each row.
        old_end = new_end = index
        if after is not None:
            old_end, new_end = len(before), len(after)
            while (
                min(old_end, new_end) > index
                and before[old_end - 1] == after[new_end - 1]
            ):
                old_end -= 1
                new_end -= 1
        digits = max(2, len(str(len(pyxel.sounds) - 1)))
        self.before.set_order(before, first, digits, index, old_end)
        self.after.set_order(after, first, digits, index, new_end)

    def __on_accept(self, _):
        if self.change is not None:
            self.music.apply_arrangement(*self.change)

    def _plan(self):
        music = self.music
        ch, start, end = self.channel, self.start, self.end
        action = self.action
        lane = music.lanes[ch]
        before = music.bank_data()
        old = before, ch, music._mark(lane)
        seqs = list(before)
        additions = {}
        channels = [ch, *(i for i, button in self.buttons.items() if button.value)]
        mark = music._mark(lane)
        if self.scope.visible and self.scope.value == "SELECTION":
            self._repeat_tail(seqs, channels, lane.times[start])
        elif action in ("REST TO END", "REPEAT TO END"):
            for i in channels:
                length = music.lanes[i].times[-1]
                if length == music.duration:
                    continue
                if not (0 < length < music.duration and isfinite(music.duration)):
                    raise ValueError(f"CH{i} HAS NO FIXED LENGTH")
                if action == "REST TO END":
                    rest = self._rest(music.duration - length, additions)
                    seqs[i] += (rest,)
                else:
                    times, extra = divmod(music.duration, length)
                    if extra or times * len(seqs[i]) > 99999:
                        raise ValueError(f"CH{i} CANNOT REPEAT EXACTLY TO THE END")
                    seqs[i] *= int(times)
            if tuple(seqs) == before:
                raise ValueError("CHANNELS ALREADY REACH THE END")
            verb = "ADD RESTS" if action == "REST TO END" else "REPEAT WHOLE CHANNELS"
            self.summary.text = f"{verb} TO {duration_label(music.duration)}"
        elif action == "INSERT REST":
            speed = music.grid_speed.value
            gap = self.steps.value * speed
            rest = self._rest(gap, additions)
            for i in channels:
                k = start if i == ch else self._boundary(i, lane.times[start])
                seqs[i] = seqs[i][:k] + (rest,) + seqs[i][k:]
            mark = (start, start), start, 0, None, None
            where = (
                f"BEFORE CLIP {start}"
                if start < len(lane.clips)
                else f"AT END OF CH{ch}"
            )
            self.summary.text = f"ADD {duration_label(gap)} {where} AT SPEED {speed}"
        elif action == "MAKE REST":
            begin, stop = lane.times[start], lane.times[end]
            if not isfinite(stop) or stop <= begin:
                raise ValueError("SELECT CLIPS WITH A FIXED LENGTH")
            for i in channels:
                first, last = self._boundary(i, begin), self._boundary(i, stop)
                seq = seqs[i]
                if all(k in music.lanes[i].rests for k in range(first, last)):
                    continue
                rest = self._rest(stop - begin, additions)
                seqs[i] = seq[:first] + (rest,) + seq[last:]
            if seqs[ch] != before[ch]:
                mark = (start, start), start, 0, None, 0
            if tuple(seqs) == before:
                raise ValueError("SELECTION IS ALREADY SILENT")
            self.summary.text = (
                f"REPLACE WITH {duration_label(stop - begin)} OF REST. KEEP TIMING"
            )
        else:
            left = action == "MOVE LEFT"
            right = action == "MOVE RIGHT"
            a, b, c = (
                (start - 1, start, end) if left else (start, end, end + int(right))
            )
            times = lane.times[a], lane.times[b], lane.times[c]
            for i in channels:
                first, mid, last = (
                    (a, b, c) if i == ch else (self._boundary(i, t) for t in times)
                )
                seq = seqs[i]
                block = seq[first:mid]
                if left or right:
                    other = seq[mid:last]
                else:
                    if len(seq) + len(block) * self.copies.value > 99999:
                        raise ValueError(f"TOO MANY CLIPS ON CH{i}")
                    other = block * self.copies.value
                seqs[i] = seq[:first] + other + block + seq[last:]
            at = start - 1 if left else start + 1 if right else end
            mark = (at, at + end - start - 1), at, 0, None, None
            self.summary.text = (
                f"SWAP WITH CH{ch} CLIP {a if left else end}"
                if left or right
                else f"REPEAT {self.copies.value} MORE AFTER THE SELECTION"
            )
        if tuple(seqs) == before:
            raise ValueError("SAME CLIPS. NOTHING TO MOVE")
        return old, (tuple(seqs), ch, mark), additions

    def _repeat_tail(self, seqs, channels, start):
        times = self.music.lanes[self.channel].times
        if self.end != len(times) - 1:
            raise ValueError("SELECT THROUGH THE LAST CLIP TO REPEAT")
        end = times[-1]
        if not isfinite(self.music.duration) or end <= start:
            raise ValueError("SELECT CLIPS WITH A FIXED LENGTH")
        count, extra = divmod(self.music.duration - end, end - start)
        if extra:
            raise ValueError("SELECTION DOES NOT FIT EXACTLY TO THE END")
        for ch in channels:
            first = self._boundary(ch, start)
            if self.music.lanes[ch].times[-1] != end:
                raise ValueError(f"CH{ch} MUST END WITH THE SELECTION")
            tail = seqs[ch][first:]
            if len(seqs[ch]) + count * len(tail) > 99999:
                raise ValueError(f"TOO MANY CLIPS ON CH{ch}")
            seqs[ch] += tail * int(count)
        if not count:
            raise ValueError("SELECTION ALREADY REACHES THE END")
        self.summary.text = (
            f"REPEAT {int(count)} MORE TO REACH {duration_label(self.music.duration)}"
        )

    def _boundary(self, ch, tick):
        times = self.music.lanes[ch].times
        if not isfinite(tick) or times.count(tick) != 1:
            at = duration_label(tick)
            if self.music.meter.value in METERS:
                _, bar = METERS[self.music.meter.value]
                length = self.music.grid_speed.value * bar
                if tick % length == 0:
                    at = f"BAR {int(tick / length) + 1}"
            raise ValueError(f"CH{ch} NEEDS A CLIP EDGE AT {at}")
        return times.index(tick)

    def _rest(self, ticks, additions):
        if not isfinite(ticks) or ticks <= 0 or ticks != int(ticks):
            raise ValueError("LENGTH DOES NOT MATCH WHOLE TICKS")
        ticks = int(ticks)
        speed = gcd(self.music.grid_speed.value, ticks)
        count = ticks // speed
        if count > 99999:
            raise ValueError("REST TOO LONG")
        k = self.music.reserve_rest(speed, count, additions)
        if k is None:
            raise ValueError("NO FREE SOUND FOR REST")
        return k


def clip_range(start, end):
    return f"CLIPS {start}-{end - 1}" if end > start + 1 else f"CLIP {start}"
