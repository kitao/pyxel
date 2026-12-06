import pyxel

from .. import sample
from ..parts.chrome import icon_button
from ..ui import (
    Button,
    CheckBox,
    Chip,
    Column,
    Fill,
    Gap,
    Label,
    NumberField,
    Panel,
    Row,
    Widget,
)
from .common import THEME, Screen, sub_label

FROM_WIDTH = 176


class Rule(Widget):
    """A vertical line between two columns."""

    def preferred_size(self):
        return 1, self.height

    def on_draw(self, g):
        g.vline(0, 0, self.height, self.theme.muted)


class Thumb(Widget):
    """A small picture of an item to import."""

    def __init__(self, item, **kw):
        super().__init__(width=33, height=17, **kw)
        self.item = item

    def on_draw(self, g):
        theme = self.theme
        item = self.item
        g.frame(0, 0, 33, 17, theme.ink, 0)
        if "thumb" in item:
            g.blt(1, 1, item["thumb"], 0, 0, 31, 15)
        elif item["kind"] == "SOUNDS":
            g.rect(1, 1, 31, 15, theme.face)
            for j in range(5):
                g.rect(4 + j * 5, 4 + (j * 3) % 8, 3, 1, 3)
        else:
            g.rect(1, 1, 31, 15, theme.field)
            for j in range(3):
                g.hline(3, 4 + j * 4, 27, 9)


def item_name(item):
    first, count = item["index"], item["count"]
    return item["kind"] + (
        f" {first}" if count == 1 else f" {first}-{first + count - 1}"
    )


class ImportScreen(Screen):
    title = "Import"

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.current = 0
        self.chips = []
        chip_rows = []
        for k, source in enumerate(sample.SUMMARIES):
            chip = Chip(source["name"], hint=f"SHOW WHAT {source['name']} CONTAINS")
            chip.bind(click=lambda _, k=k: self.show_source(k))
            self.chips.append(chip)
            row = [chip]
            if k == 0:
                plus = icon_button(
                    "plus", "ADD ANOTHER FILE (OR DROP ONE ONTO THE WINDOW)"
                )
                plus.bind(click=lambda _: self.not_in_mock("ADDING FILES"))
                row.append(plus)
            chip_rows.append(Row(*row))
        self.items = Column(gap=5)
        self.targets = Column(gap=7)
        self.summary = Label()
        left = Column(
            sub_label("FROM", height=THEME.text_height),
            *chip_rows,
            Gap(6),
            self.items,
            width=FROM_WIDTH,
        )
        left_rows = left
        right = Column(
            sub_label(f"INTO {sample.PROJECT}", height=THEME.text_height),
            self.targets,
            Gap(6),
            sub_label("REFERENCES ARE RENUMBERED TO MATCH", height=THEME.text_height),
            grow=1,
        )
        cancel = Button(
            "CANCEL", hint="CLOSE WITHOUT IMPORTING", width=THEME.long_width
        )
        cancel.bind(click=lambda _: app.go_back_from_import())
        self.ok = Button(
            "IMPORT",
            primary=True,
            hint="IMPORT THE CHECKED ITEMS",
            width=THEME.long_width,
        )
        self.ok.bind(
            click=lambda _: (self.not_in_mock("IMPORT"), app.go_back_from_import())
        )
        panel = Panel(
            "IMPORT",
            Row(left_rows, Gap(4), Rule(), Gap(4), right, align="stretch"),
            footer=[self.summary, Fill(), cancel, self.ok],
        )
        self.add_child(panel)
        self.checked = {}
        if sample.SUMMARIES:
            self.show_source(0)

    def show_source(self, k):
        self.current = k
        for i, chip in enumerate(self.chips):
            chip.latched = i == k
        self.items.clear_children()
        for i, item in enumerate(sample.SUMMARIES[k]["items"][:6]):
            key = (k, i)
            check = CheckBox(
                value=self.checked.get(key, True), hint="INCLUDE OR LEAVE OUT"
            )
            check.bind(value=lambda _, on, key=key: self._check(key, on))
            note = item.get(
                "needs", f"{item['count']} ITEM" + ("S" if item["count"] > 1 else "")
            )
            names = Column(
                Label(item_name(item), height=7), sub_label(note, height=7), gap=1
            )
            self.items.add_child(
                Row(check, Gap(4), Thumb(item), Gap(5), names, align="center")
            )
        self.show_targets()

    def _check(self, key, on):
        self.checked[key] = on
        self.show_targets()

    def show_targets(self):
        self.targets.clear_children()
        source = sample.SUMMARIES[self.current]
        rows = [
            (i, item)
            for i, item in enumerate(source["items"][:6])
            if self.checked.get((self.current, i), True)
        ]
        for i, item in rows[:5]:
            slot = self.default_target(item["kind"], item["count"])
            field = NumberField(
                slot, chars=3, min=0, max=63, stepper=True, hint="DESTINATION NUMBER"
            )
            if item["kind"] == "TILEMAP":
                note = f"TILES FROM IMAGE {slot}"
            else:
                note = (
                    "EMPTY SLOT"
                    if item["count"] == 1
                    else f"INTO {slot}-{slot + item['count'] - 1}"
                )
            words = Column(
                Label("ADD", color=sample.OK_COLOR, height=7),
                sub_label(note, height=7),
                gap=1,
            )
            self.targets.add_child(
                Row(
                    Label(item_name(item)[:12].ljust(12)),
                    sub_label("TO"),
                    field,
                    Gap(4),
                    words,
                    align="center",
                )
            )
        self.summary.text = f"{len(rows)} ITEMS FROM {source['name']}"
        self.ok.enabled = bool(rows)

    def default_target(self, kind, count):
        """The first run of count slots of the project that hold nothing."""
        if kind == "IMAGE":
            items = pyxel.images
            used = {
                i
                for i, img in enumerate(items)
                if any(
                    img.pget(x, y)
                    for y in range(0, img.height, 8)
                    for x in range(0, img.width, 8)
                )
            }
        elif kind == "TILEMAP":
            items = pyxel.tilemaps
            used = {
                i
                for i, tm in enumerate(items)
                if any(tm.pget(x, y) != (0, 0) for y in range(32) for x in range(32))
            }
        elif kind == "SOUNDS":
            items = pyxel.sounds
            used = {i for i, sound in enumerate(items) if sound.notes}
        else:
            items = pyxel.musics
            used = {
                i
                for i, music in enumerate(items)
                if any(len(seq) for seq in music.seqs)
            }
        for start in range(len(items) - count + 1):
            if not any(k in used for k in range(start, start + count)):
                return start
        return 0

    def status(self):
        return f"IMPORT INTO {sample.PROJECT}"
