from pathlib import Path

from .. import sample
from ..parts.chrome import icon_button
from ..ui import (
    Button,
    CheckBox,
    Chip,
    Column,
    DropDown,
    Gap,
    Label,
    NumberField,
    Panel,
    Row,
    Widget,
)
from .common import THEME, sub_label
from .editing import EditingScreen
from .import_data import banks, import_resources, occupied_slots

FROM_WIDTH = 176
ROWS = 10  # Items shown from a source, each with its destination


class Rule(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def preferred_size(self):
        return 1, self.height

    def on_draw(self, g):
        g.vline(0, 0, self.height, self.theme.muted)


class Thumb(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, item, **kw):
        super().__init__(width=33, height=17, **kw)
        self.item = item

    def on_draw(self, g):
        theme = self.theme
        item = self.item
        g.frame(0, 0, 33, 17, theme.ink, 0)
        if "thumb" in item:
            thumb = item["thumb"]
            sample.art_pal(g)
            g.blt(
                (33 - thumb.width) // 2,
                (17 - thumb.height) // 2,
                thumb,
                0,
                0,
                thumb.width,
                thumb.height,
            )
            g.pal()
        elif item["kind"] == "SOUNDS":
            g.rect(1, 1, 31, 15, theme.face)
            for j in range(5):
                g.rect(4 + j * 5, 4 + (j * 3) % 8, 3, 1, 3)
        else:
            g.rect(1, 1, 31, 15, theme.field)
            for j in range(3):
                g.hline(3, 4 + j * 4, 27, theme.field_line)


class ImportScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.current = 0
        self.checked = {}
        self.destinations = {}  # Slot of each (source, item), once assigned
        self.chosen = set()  # Keys whose slot the user set
        self.notes = []  # (key, item, label) of each destination shown
        self.slot_fields = []

        self.sources = list(sample.SUMMARIES)
        self.chips = []
        self.source_list = Row(grow=1)
        self.plus = icon_button(
            "plus", "ADD ANOTHER FILE (OR DROP ONE ONTO THE WINDOW)"
        )
        self.plus.bind(click=lambda _: self.choose_file())
        self._show_sources()
        self.page = 0
        self.page_label = sub_label()
        self.previous = Button("<", hint="PREVIOUS ITEMS", width=16)
        self.next = Button(">", hint="NEXT ITEMS", width=16)
        self.previous.bind(click=lambda _: self.show_page(self.page - 1))
        self.next.bind(click=lambda _: self.show_page(self.page + 1))
        self.items = Column(gap=5)
        self.targets = Column(gap=5)
        self.summary = Label(grow=1)
        left = Column(sub_label("FROM"), self.items, width=FROM_WIDTH, gap=4)
        self.destination = sub_label()
        self.set_destination(app.project_name)
        right = Column(
            self.destination,
            self.targets,
            Gap(6),
            sub_label("REFERENCES ARE RENUMBERED TO MATCH", height=THEME.text_height),
            grow=1,
            gap=4,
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
        self.ok.bind(click=lambda _: self.transfer())

        self.panel = self.add_child(
            Panel(
                "IMPORT",
                Row(left, Gap(4), Rule(), Gap(4), right, align="stretch"),
                header=[
                    Gap(),
                    self.source_list,
                    Gap(),
                    self.page_label,
                    self.previous,
                    self.next,
                ],
                footer=[self.summary, cancel, self.ok],
                width=412,
                floating=True,
            )
        )
        self.ok.enabled = False
        if self.sources:
            self.show_source(0)
        self.bind(visible=self.__on_visible_change)

    def layout(self):
        panel = self.panel
        panel.width, panel.height = panel.measure()
        panel.x = (self.width - panel.width) // 2
        panel.y = (self.height - panel.height) // 2

    # Public methods

    def show_source(self, k):
        self.current = k
        for i, chip in enumerate(self.chips):
            chip.latched = i == k
        self.show_page(0)

    def show_page(self, page):
        self.page = page
        k = self.current
        items = self.sources[k]["items"]
        self.previous.visible = self.next.visible = len(items) > ROWS
        self.page_label.visible = self.previous.visible
        self.page_label.text = f"{page + 1}/{-(-len(items) // ROWS)}"
        self.previous.enabled = page > 0
        self.next.enabled = (page + 1) * ROWS < len(items)
        self.items.clear_children()
        self.items.fixed_height = self.targets.fixed_height = max(
            0, min(len(items), ROWS) * 22 - 5
        )
        for i in range(page * ROWS, min(len(items), (page + 1) * ROWS)):
            item = items[i]
            key = (k, i)
            check = CheckBox(
                value=self.checked.get(key, True), hint="INCLUDE OR LEAVE OUT"
            )
            check.bind(value=lambda _, on, key=key: self.__on_check(key, on))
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

    def show_targets(self):
        self.targets.clear_children()
        self.notes = []
        self.slot_fields = []
        self.verbs = {}
        source = self.sources[self.current]
        self.assign_destinations(self.current)
        rows = [
            (i, item)
            for i, item in enumerate(source["items"])
            if self.checked.get((self.current, i), True)
        ]
        for i, item in enumerate(source["items"]):
            if i // ROWS != self.page:
                continue
            key = (self.current, i)
            if not self.checked.get(key, True):
                self.targets.add_child(Widget(height=17))
                continue
            field = NumberField(
                self.destinations[key],
                chars=max(3, len(str(len(banks()[item["kind"]]) - 1))),
                min=0,
                max=max(0, len(banks()[item["kind"]]) - item["count"]),
                stepper=True,
                hint="DESTINATION NUMBER",
            )
            field.bind(value=lambda _, slot, key=key: self.__on_slot_change(key, slot))
            self.slot_fields.append(field)
            note = sub_label(height=7)
            verb = Label("ADD", color=sample.OK_COLOR, height=7)
            self.notes.append((key, item, note))
            self.verbs[key] = verb
            words = Column(verb, note, gap=1)
            self.targets.add_child(
                Row(
                    Label(item_name(item)[:12].ljust(12)),
                    sub_label("TO"),
                    field,
                    Gap(4),
                    words,
                    align="center",
                    height=17,
                )
            )
        unit = "ITEM" if len(rows) == 1 else "ITEMS"
        self.summary.text = THEME.fit_text(
            f"{len(rows)} {unit} FROM {source['name']}", 296, middle=True
        )
        self.show_notes()

    # Slots the Builder chose follow the project as it is now
    def refresh_destinations(self):
        for key in [key for key in self.destinations if key not in self.chosen]:
            del self.destinations[key]
        if self.sources:
            self.show_targets()

    def set_destination(self, name):
        self.destination.text = THEME.fit_text(f"INTO {name}", 215, middle=True)

    def _show_sources(self):
        self.source_list.clear_children()
        self.chips.clear()
        if len(self.sources) > len(sample.SOURCES):
            menu = DropDown(
                list(range(len(self.sources))),
                value=self.current,
                format=lambda i: self.sources[i]["name"],
                hint="IMPORT SOURCE",
                grow=1,
            )
            menu.bind(commit=lambda _, i: self.show_source(i))
            self.source_list.add_child(menu)
        else:
            for k, source in enumerate(self.sources):
                chip = Chip(source["name"], hint=f"SHOW WHAT {source['name']} CONTAINS")
                chip.bind(click=lambda _, k=k: self.show_source(k))
                self.chips.append(chip)
                self.source_list.add_child(chip)
        self.source_list.add_child(self.plus)

    def add_files(self, paths):
        new = []
        try:
            paths = [Path(path).expanduser() for path in paths]
            resources = [p for p in paths if p.suffix.lower() == ".pyxres"]
            companions = {p.with_suffix("") for p in resources}
            if not resources or any(
                p.suffix.lower() != ".pyxres"
                and (
                    p.suffix.lower() != ".pyxpal" or p.with_suffix("") not in companions
                )
                for p in paths
            ):
                raise ValueError("CHOOSE .PYXRES FILES WITH THEIR MATCHING PALETTES")
            for path in resources:
                new.append(sample.summarize(path))
        except (OSError, ValueError, RuntimeError) as err:
            self.show_message(str(err))
            return False
        if new:
            self.sources.extend(new)
            self.current = len(self.sources) - len(new)
            self._show_sources()
            self.show_source(self.current)
        return bool(new)

    def choose_file(self):
        self.app.files.open(self.app, self.add_files, multiple=True)

    def transfer(self):
        source = self.sources[self.current]
        rows = [
            (item, self.destinations[self.current, i])
            for i, item in enumerate(source["items"])
            if self.checked.get((self.current, i), True)
        ]
        if not rows:
            return
        try:
            replacements = import_resources(rows)
        except (ValueError, IndexError, OverflowError) as err:
            self.show_message(str(err))
            return
        project = banks()
        target = tuple(replacements)
        before = tuple(project[kind][i] for kind, i in target)
        self.apply_edit(target, before, tuple(replacements.values()))
        self.app.go_back_from_import(imported=True)
        self.show_message(f"IMPORTED {len(target)} SLOTS FROM {source['name']}")

    def restore_edit(self, target, resources):
        project = banks()
        for (kind, i), value in zip(target, resources):
            project[kind][i] = value
        self.refresh_destinations()

    def edited_bank(self, kind, bank):
        # Once a newly imported slot is edited, its old project state can no
        # longer be restored independently of that edit.
        for stack in (self._undo, self._redo):
            affected = {(kind, bank)}
            kept = []
            for edit in reversed(stack):
                slots = edit[0]
                if affected.isdisjoint(slots):
                    kept.append(edit)
                else:
                    # This entire import must stay applied (or unapplied).
                    # Earlier entries touching its other slots share the boundary.
                    affected.update(slots)
            stack[:] = reversed(kept)

    def view_fields(self):
        return tuple(self.slot_fields)

    def status(self):
        return f"IMPORT INTO {self.app.project_name}"

    # Helpers

    # Give the unassigned items of source k free slots, apart from one another
    # and from the slots already assigned
    def assign_destinations(self, k):
        items = list(enumerate(self.sources[k]["items"]))
        taken = {}
        for i, item in items:
            if (k, i) in self.destinations:
                slot = self.destinations[k, i]
                taken.setdefault(item["kind"], set()).update(
                    range(slot, slot + item["count"])
                )
        occupied = {}
        for i, item in items:
            kind = item["kind"]
            if (k, i) in self.destinations:
                continue
            if kind not in occupied:
                occupied[kind] = occupied_slots(kind)
            slots = taken.setdefault(kind, set())
            slot = free_slot(len(banks()[kind]), item["count"], slots, occupied[kind])
            self.destinations[k, i] = slot
            slots.update(range(slot, slot + item["count"]))

    def show_notes(self):
        targets = {}
        errors = {}
        occupied = {}
        for i, item in enumerate(self.sources[self.current]["items"]):
            key = (self.current, i)
            if not self.checked.get(key, True):
                continue
            kind = item["kind"]
            start = self.destinations[key]
            if not 0 <= start <= len(banks()[kind]) - item["count"]:
                errors[key] = "OUT OF RANGE"
                continue
            for slot in range(start, start + item["count"]):
                other = targets.setdefault((kind, slot), key)
                if other != key:
                    errors[other] = errors[key] = "SLOT CONFLICT"
        self.ok.enabled = bool(targets) and not errors
        for key, item, label in self.notes:
            slot = self.destinations[key]
            kind = item["kind"]
            if kind not in occupied:
                occupied[kind] = occupied_slots(kind)
            replaces = not occupied[kind].isdisjoint(range(slot, slot + item["count"]))
            verb = self.verbs[key]
            verb.text = errors.get(key, "REPLACE" if replaces else "ADD")
            verb.color = (
                sample.LOSS_COLOR if replaces or key in errors else sample.OK_COLOR
            )
            if item["kind"] == "TILEMAP":
                label.text = f"TILES FROM IMAGE {self.image_slot(item['imgsrc'])}"
            elif item["count"] == 1:
                label.text = "IN USE" if replaces else "EMPTY SLOT"
            else:
                label.text = f"INTO {slot}-{slot + item['count'] - 1}"

    # Where image index of the shown source goes: its destination if it is
    # imported, or else the same number in the project
    def image_slot(self, index):
        for i, item in enumerate(self.sources[self.current]["items"]):
            key = (self.current, i)
            if (
                item["kind"] == "IMAGE"
                and item["index"] == index
                and self.checked.get(key, True)
            ):
                return self.destinations[key]
        return index

    # Event handlers

    def __on_visible_change(self, _, visible):
        if visible:
            self.refresh_destinations()

    def __on_check(self, key, on):
        self.checked[key] = on
        self.show_targets()

    def __on_slot_change(self, key, slot):
        self.destinations[key] = slot
        self.chosen.add(key)
        self.show_notes()


def item_name(item):
    first, count = item["index"], item["count"]
    return item["kind"] + (
        f" {first}" if count == 1 else f" {first}-{first + count - 1}"
    )


# Prefer an empty run, then the one that replaces the fewest occupied slots.
def free_slot(size, count, taken, occupied):
    best, fewest = 0, count + 1
    for start in range(size - count + 1):
        slots = range(start, start + count)
        if not taken.isdisjoint(slots):
            continue
        cost = sum(i in occupied for i in slots)
        if cost == 0:
            return start
        if cost < fewest:
            best, fewest = start, cost
    return best
