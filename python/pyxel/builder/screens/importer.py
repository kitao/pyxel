from collections import Counter
from pathlib import Path

from .. import sample
from ..parts.audio import duration_label, ticks
from ..resources import (
    clipped_cells,
    has_tilemap_data,
    summarize,
    tile_counts,
    used_sounds,
)
from ..ui import (
    Button,
    CheckBox,
    Chip,
    Column,
    Dialog,
    DropDown,
    Fill,
    Gap,
    Label,
    NumberField,
    Panel,
    Row,
    ScrollView,
    Widget,
)
from .common import THEME, ResourceThumbnail, sub_label
from .editing import BankScreen, EditingScreen, discard_overlaps
from .file_picker import file_labels, fit_file_labels, project_paths
from .import_data import (
    banks,
    free_slot,
    import_resources,
    missing_reference,
    occupied_slots,
    references,
    sound_slots,
    source_slots,
)

LOSS_COLOR = 8  # Data that an action would remove
OK_COLOR = 3
FROM_WIDTH = 176
ROWS = 10  # Items shown from a source, each with its destination
SUMMARY_WIDTH = 272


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


class ImportScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, display, tilemap, **kw):
        super().__init__(app, **kw)
        self.display = display
        self.tilemap = tilemap
        self.current = 0
        self.checked = {}
        self.destinations = {}  # Slot of each (source, item), once assigned
        self.chosen = set()  # Keys whose slot the user set
        self.notes = []  # (key, item, label) of each destination shown
        self.slot_fields = []

        self.sources = list(sample.SUMMARIES)
        self.chips = []
        self.source_list = Row(grow=1)
        self.plus = Button(
            "ADD FILE", hint="ADD ANOTHER FILE (OR DROP ONE ONTO THE WINDOW)"
        )
        self.plus.bind(click=lambda _: self.choose_file())
        self._show_sources()
        self.page = 0
        self.page_label = sub_label()
        self.previous = Button("<", hint="PREVIOUS ITEMS", width=THEME.icon_width)
        self.next = Button(">", hint="NEXT ITEMS", width=THEME.icon_width)
        self.previous.bind(click=lambda _: self.show_page(self.page - 1))
        self.next.bind(click=lambda _: self.show_page(self.page + 1))
        self.items = Column(gap=5)
        self.targets = Column(gap=5)
        self.summary = Label(grow=1)
        self.all_items = Button("ALL", hint="CHECK EVERY ITEM IN THIS FILE")
        self.no_items = Button("NONE", hint="UNCHECK EVERY ITEM IN THIS FILE")
        self.all_items.bind(click=lambda _: self._check_all(True))
        self.no_items.bind(click=lambda _: self._check_all(False))
        left = Column(
            Row(sub_label("FROM"), Fill(), self.all_items, self.no_items),
            self.items,
            width=FROM_WIDTH,
            gap=4,
        )
        self.destination = sub_label()
        self.references = sub_label(height=THEME.text_height)
        self.set_destination(app.project_name)
        right = Column(
            self.destination,
            self.targets,
            Gap(6),
            self.references,
            grow=1,
            gap=4,
        )

        cancel = Button(
            "CANCEL", hint="CLOSE WITHOUT IMPORTING (ESC)", width=THEME.long_width
        )
        cancel.cancels_edit = True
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
            if item["kind"] == "IMAGE":
                image = item["data"]
                note = f"{image.width}X{image.height} PX"
            elif item["kind"] == "SOUNDS":
                note = (
                    duration_label(ticks(item["data"][0]))
                    if item["count"] == 1
                    else f"{item['count']} SOUNDS"
                )
            elif item["kind"] == "TILEMAP":
                note = f"IMAGE {item['imgsrc']}"
            else:
                note = sound_numbers(item["sounds"])
            names = Column(
                Label(item_name(item), height=7), sub_label(note, height=7), gap=1
            )
            self.items.add_child(
                Row(
                    check,
                    Gap(4),
                    ResourceThumbnail(self.display, item),
                    Gap(5),
                    names,
                    align="center",
                )
            )
        self.show_targets()

    def show_targets(self):
        self.targets.clear_children()
        self.notes = []
        self.slot_fields = []
        self.verbs = {}
        source = self.sources[self.current]
        rows = self._checked_items()
        self._assign_destinations(rows)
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
            verb = Label("ADD", color=OK_COLOR, height=7)
            self.notes.append((key, item, note))
            self.verbs[key] = verb
            words = Column(verb, note, gap=1)
            self.targets.add_child(
                Row(
                    Label(item_kind(item), width=THEME.text_width("TILEMAP")),
                    field,
                    Gap(4),
                    words,
                    align="center",
                    height=17,
                )
            )
        unit = "ITEM" if len(rows) == 1 else "ITEMS"
        self.all_items.enabled = len(rows) < len(source["items"])
        self.no_items.enabled = bool(rows)
        self.summary_prefix = f"{len(rows)} {unit}"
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
        names = file_labels([source["path"] for source in self.sources])
        # Distinguish files even in the shorter summary below the list.
        width = SUMMARY_WIDTH - THEME.text_width("999 ITEMS FROM ")
        self.source_names = fit_file_labels(names, THEME, width)
        if len(self.sources) > len(sample.SOURCES):
            menu = DropDown(
                list(range(len(self.sources))),
                value=self.current,
                format=self.source_names.__getitem__,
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
            for path in project_paths(paths):
                new.append(summarize(path))
        except (OSError, ValueError, RuntimeError) as err:
            self.app.file_error("IMPORT", err)
            return False
        if new:
            added = [self._add_source(source) for source in new]
            self.current = added[0]
            self._show_sources()
            self.show_source(self.current)
        return bool(new)

    # Adding a file again reads its latest contents and starts its choices over
    def _add_source(self, source):
        for k, old in enumerate(self.sources):
            if old["path"] == source["path"]:
                self.sources[k] = source
                for i in range(len(old["items"])):
                    self.checked.pop((k, i), None)
                    self.destinations.pop((k, i), None)
                    self.chosen.discard((k, i))
                return k
        self.sources.append(source)
        return len(self.sources) - 1

    def choose_file(self):
        self.app.files.open(self.app, self.add_files, multiple=True)

    def transfer(self):
        if not self.ok.enabled:
            return
        rows = self._selected_rows()
        if not rows:
            return
        try:
            replacements = import_resources(rows, len(self.display.colors))
        except (ValueError, IndexError, OverflowError) as err:
            self.show_message(str(err))
            return
        sources = {
            item["index"]: (item["data"].width, item["data"].height)
            for item in self.sources[self.current]["items"]
            if item["kind"] == "IMAGE"
        }
        originals = {
            dest: sources.get(item["imgsrc"])
            for item, dest in rows
            if item["kind"] == "TILEMAP"
        }
        losses = self._lost_tiles(replacements, originals)
        if not (losses or self.shared or self.replacements):
            self._transfer(replacements, originals)
            return
        dialog = self._confirmation(replacements, losses)
        dialog.bind(accept=lambda _: self._transfer(replacements, originals))
        dialog.open(self.app)

    def _confirmation(self, replacements, losses):
        lines = [Label(self.summary.text)]
        if self.replacements:
            title = (
                "REPLACE USED SLOT?"
                if len(self.replacements) == 1
                else "REPLACE USED SLOTS?"
            )
            for kind in banks():
                indices = sorted(i for k, i in self.replacements if k == kind)
                if indices:
                    name = kind.removesuffix("S")
                    lines.extend(number_labels(f"REPLACE {name}", indices))
            if self.next.visible:
                pages = sorted(set(self.replacements.values()))
                label = "PAGE" if len(pages) == 1 else "PAGES"
                lines.extend(number_labels(f"ON {label}", pages, color=THEME.ink))
        else:
            title = "IMPORT WITH MISSING TILES?" if losses else "SHARE DESTINATIONS?"
        for kind, indices in self.shared.items():
            user = "MAP" if kind == "IMAGE" else "MUSIC"
            name = kind.removesuffix("S")
            lines.extend(
                number_labels(f"IMPORTED {user} ALSO USES {name}", sorted(indices))
            )
        if losses:
            cells, maps = losses
            lines.append(
                Label(f"{cells} WILL LOSE ALL OR PART OF A TILE.", color=LOSS_COLOR)
            )
            lines.extend(number_labels("AFFECTED TILEMAPS:", maps))
        lines.extend(self._existing_users(replacements))
        lines.append(Label("CANCEL TO REVIEW THESE DESTINATIONS."))
        body = Column(*lines)
        # Keep the decision buttons in view even for expanded resource banks.
        if len(lines) > 12:
            row = THEME.control_height + THEME.row_gap
            body = ScrollView(
                body, bars="v", framed=False, height=12 * row - THEME.row_gap
            )
        return Dialog(title, body, ok="REPLACE" if self.replacements else "IMPORT")

    def _existing_users(self, replacements):
        # A same-size replacement can change other maps or songs without
        # removing any tiles or clips. Exclude users replaced in this import.
        project = banks()
        for kind, slot in sorted(self.replacements):
            if kind != "IMAGE":
                continue
            maps = [
                i
                for i, tilemap in enumerate(project["TILEMAP"])
                if tilemap.imgsrc == slot
                and ("TILEMAP", i) not in replacements
                and has_tilemap_data(tilemap)
            ]
            if maps:
                yield from number_labels(
                    f"IMAGE {slot} USED BY MAPS:", maps, color=THEME.ink
                )
        sounds = {i for k, i in self.replacements if k == "SOUNDS"}
        if sounds:
            songs = [
                i
                for i in range(len(project["MUSIC"]))
                if ("MUSIC", i) not in replacements
                and not sounds.isdisjoint(used_sounds(i))
            ]
            if songs:
                yield from number_labels(
                    "MUSIC USING REPLACED SOUNDS:", songs, color=THEME.ink
                )

    def _lost_tiles(self, replacements, originals):
        project = banks()
        losses = {}
        for i, tilemap in enumerate(project["TILEMAP"]):
            incoming = replacements.get(("TILEMAP", i))
            if incoming is not None:
                tilemap = incoming
                old = originals.get(i)
            elif ("IMAGE", tilemap.imgsrc) in replacements:
                image = project["IMAGE"][tilemap.imgsrc]
                old = image.width, image.height
            else:
                continue
            # A skipped image keeps its number, which may itself be
            # the destination of a different source image.
            src = tilemap.imgsrc
            new = replacements.get(("IMAGE", src), project["IMAGE"][src])
            if old and new.width >= old[0] and new.height >= old[1]:
                continue
            if not has_tilemap_data(tilemap):
                continue
            usage = (
                tile_counts(tilemap)
                if incoming is not None
                else self.app.screens["image"].tile_usage(i)
            )
            if count := clipped_cells(usage, new, old):
                losses[i] = count
        if not losses:
            return None
        total = sum(losses.values())
        unit = "CELL" if total == 1 else "CELLS"
        return f"{total} {unit}", sorted(losses)

    def history_label(self, redo):
        # An image and a map imported from different screens can be undone
        # independently, leaving the other side of the reference in place.
        stack = self._redo if redo else self._undo
        target, before, after, _ = stack[self.history_index(stack)]
        values, sizes, _, _ = after if redo else before
        losses = self._lost_tiles(dict(zip(self.edit_slots(target), values)), sizes)
        if losses:
            cells, maps = losses
            numbers = ", ".join(number_ranges(maps))
            return f"IMPORT  {cells} CLIPPED IN TILEMAPS: {numbers}"
        return "IMPORT"

    def _transfer(self, replacements, originals):
        project = banks()
        target = tuple(replacements)
        before = tuple(project[kind][i] for kind, i in target)
        # Track dimensions without keeping a copy of each referenced image.
        sizes = {}
        for kind, i in target:
            if kind == "TILEMAP":
                image = project["IMAGE"][project[kind][i].imgsrc]
                sizes[i] = image.width, image.height
        # Session flags follow the swapped maps without entering the resource.
        flags = {}
        since = next(self._change_ids)
        self.apply_edit(
            (self.app.before_import, target),
            (before, sizes, flags, since),
            (tuple(replacements.values()), originals, flags, since),
        )
        self.app.go_back_from_import(imported=True)
        slots = ", ".join(f"{kind.removesuffix('S')} {i}" for kind, i in target)
        if len(target) > 4:
            slots = f"{len(target)} SLOTS"
        self.show_message(
            f"IMPORTED {slots}. UNDO IN {self.app.current.upper()}", until_input=True
        )

    def restore_edit(self, target, state):
        resources, _, flags, since = state
        # A provisional clip must never restore its old banks over an import.
        music = self.app.screens["music"]
        if music.pending and not set(music.edit_slots(music.pending[0])).isdisjoint(
            self.edit_slots(target)
        ):
            music.cancel_pending()
        project = banks()
        for (kind, i), value in zip(self.edit_slots(target), resources):
            project[kind][i] = value
            if kind == "TILEMAP":
                self.tilemap.swap_import(i, flags, since)
        self.refresh_destinations()

    def edit_slots(self, target):
        return target[1]

    def history_place(self, redo):
        stack = self._redo if redo else self._undo
        return stack[self.history_index(stack)][0]

    def _next_import_index(self, stack):
        editor = self.app.screens[self.app.current]
        if editor is self:
            return -1 if stack else None
        for index in range(len(stack) - 1, -1, -1):
            (name, _), _, _, change = stack[index]
            if editor.includes_edit(self.app.screens[name], change):
                return index
        return None

    def next_import(self, redo):
        stack = self._redo if redo else self._undo
        index = self._next_import_index(stack)
        return stack[index][3] if index is not None else None

    def blocking_import(self, redo, change, slots):
        stack = self._redo if redo else self._undo
        affected = set(slots)
        for (name, other), _, _, number in reversed(stack):
            if not precedes(number, change, redo):
                break
            if not affected.isdisjoint(other):
                action = "REDO" if redo else "UNDO"
                return f"{action} IMPORT IN {name.upper()} FIRST"
        return ""

    # Say where to undo an import that changed a screen with no edits of its own
    def import_elsewhere(self, redo, kinds):
        for (name, slots), _, _, _ in reversed(self._redo if redo else self._undo):
            if any(kind in kinds for kind, _ in slots):
                return f"{'REDO' if redo else 'UNDO'} IMPORT IN {name.upper()}"
        return ""

    def history_index(self, stack):
        index = self._next_import_index(stack)
        if index is not None and not self.history_hint(stack is self._redo):
            return index
        return None

    def history_hint(self, redo):
        stack = self._redo if redo else self._undo
        index = self._next_import_index(stack)
        if index is None:
            return ""
        (_, slots), _, _, change = stack[index]
        if hint := self.blocking_import(redo, change, slots):
            return hint
        # Imports can cross editors. Keep a later edit recoverable even
        # when the user asks for Undo from the other side of the transfer.
        affected = set(slots)
        for name, screen in self.app.screens.items():
            if not isinstance(screen, BankScreen):
                continue
            entries = screen._redo if redo else screen._undo
            for target, _, after, number in reversed(entries):
                if not precedes(number, change, redo):
                    break
                if (
                    not redo
                    and screen is self.tilemap
                    and screen.flag_edit(target, after)
                ):
                    continue
                if not affected.isdisjoint(screen.edit_slots(target)):
                    action = "REDO" if redo else "UNDO"
                    return f"{action} IN {name.upper()} FIRST"
        return ""

    def discard_overlaps(self, slots, *, branch=None):
        editors = [s for s in self.app.screens.values() if isinstance(s, BankScreen)]
        discard_overlaps(slots, self, *editors, branch=branch)

    def clear_redo(self):
        self.discard_overlaps(self.edit_slots(self._undo[-1][0]))

    def view_fields(self):
        return tuple(self.slot_fields)

    def status(self):
        return f"IMPORT INTO {self.app.project_name}"

    # Helpers

    def _occupied(self, kind):
        slots = occupied_slots(kind)
        if kind == "TILEMAP":
            slots.update(self.tilemap.flags.layers)
        return slots

    def _checked_items(self):
        return [
            (i, item)
            for i, item in enumerate(self.sources[self.current]["items"])
            if self.checked.get((self.current, i), True)
        ]

    def _reserved_slots(self, items):
        # An unimported dependency still uses its original number. Avoid
        # filling that slot with another asset just because it looks empty.
        reserved = {"IMAGE": set(), "SOUNDS": set()}
        for _, item in items:
            if ref := references(item):
                kind, indices = ref
                reserved[kind].update(indices)
        for _, item in items:
            if item["kind"] in reserved:
                start = item["index"]
                reserved[item["kind"]].difference_update(
                    range(start, start + item["count"])
                )
        return reserved

    def _assign_destinations(self, items):
        k = self.current
        reserved = self._reserved_slots(items)
        taken = {}
        for i, item in items:
            if (k, i) in self.destinations:
                slot = self.destinations[k, i]
                taken.setdefault(item["kind"], set()).update(
                    range(slot, slot + item["count"])
                )
        # Only sounds travel in contiguous groups. Keep short groups out of
        # the only space where a long one fits, without moving manual choices.
        groups = [
            (i, item["count"])
            for i, item in items
            if item["kind"] == "SOUNDS" and (k, i) not in self.destinations
        ]
        occupied = {}
        if len(groups) > 1 and any(count > 1 for _, count in groups):
            used = occupied["SOUNDS"] = self._occupied("SOUNDS")
            blocked = used | reserved["SOUNDS"] | taken.get("SOUNDS", set())
            for i, slot in sound_slots(len(banks()["SOUNDS"]), groups, blocked).items():
                self.destinations[k, i] = slot
        for i, item in items:
            kind = item["kind"]
            if (k, i) in self.destinations:
                continue
            if kind not in occupied:
                occupied[kind] = self._occupied(kind)
            slots = taken.setdefault(kind, set())
            slot = free_slot(
                len(banks()[kind]),
                item["count"],
                slots,
                occupied[kind],
                reserved.get(kind, ()),
            )
            self.destinations[k, i] = slot
            slots.update(range(slot, slot + item["count"]))

    def _selected_rows(self):
        return [
            (item, self.destinations[self.current, i])
            for i, item in self._checked_items()
        ]

    def _reference_hint(self, reserved, targets):
        project = banks()
        local_sounds = []
        for kind, indices in reserved.items():
            for index in sorted(indices):
                if (kind, index) in targets or not 0 <= index < len(project[kind]):
                    continue
                local = project[kind][index]
                if kind == "IMAGE":
                    if any(bytes(local.data_ptr())):
                        continue
                    problem = f"LOCAL IMAGE {index} IS BLANK"
                else:
                    if local.total_sec():
                        local_sounds.append(index)
                        continue
                    problem = f"LOCAL SOUND {index} IS EMPTY"
                source = self.sources[self.current]["items"]
                match = source_item(source, kind, index)
                if match and match["count"] <= len(project[kind]):
                    return f"{problem}. INCLUDE {item_name(match)}"
                return problem
        if local_sounds:
            return "USES LOCAL " + sound_numbers(local_sounds)
        return ""

    def show_notes(self):
        self.replacements = {}
        source = self.sources[self.current]
        recolored = set()
        colors = self.display.colors
        rows = self._selected_rows()
        slots = source_slots(rows)
        reserved = self._reserved_slots(self._checked_items())
        self.shared = {}
        shared = set()
        targets = {}
        errors = {}
        missing = {}
        occupied = {}
        for i, item in enumerate(self.sources[self.current]["items"]):
            key = (self.current, i)
            if not self.checked.get(key, True):
                continue
            kind = item["kind"]
            if kind == "IMAGE" and "indices" in item:
                if max(item["indices"]) >= len(colors):
                    errors[key] = "MISSING COLORS"
                    continue
                if any(
                    i >= len(source["colors"]) or source["colors"][i] != colors[i]
                    for i in item["indices"]
                ):
                    recolored.add(key)
            start = self.destinations[key]
            if not 0 <= start <= len(banks()[kind]) - item["count"]:
                errors[key] = "OUT OF RANGE"
                continue
            if ref := missing_reference(item, slots):
                name, index = ref
                errors[key] = f"MISSING {name.removesuffix('S')} {index}"
                missing[key] = missing_hint(source["items"], name, index)
            if kind not in occupied:
                occupied[kind] = self._occupied(kind)
            for slot in range(start, start + item["count"]):
                if slot in occupied[kind]:
                    self.replacements[kind, slot] = i // ROWS + 1
                if slot in reserved.get(kind, ()):
                    self.shared.setdefault(kind, set()).add(slot)
                    shared.add(key)
                other = targets.setdefault((kind, slot), key)
                if other != key:
                    errors[other] = errors[key] = "SLOT CONFLICT"
        self.ok.enabled = bool(targets) and not errors
        self.references.text = self._reference_hint(reserved, targets)
        unit = "SLOT" if len(self.replacements) == 1 else "SLOTS"
        suffix = (
            f"  REPLACE {len(self.replacements)} USED {unit}"
            if self.replacements
            else " FROM " + self.source_names[self.current]
        )
        if shared:
            suffix = (suffix if self.replacements else "") + "  SHARED SLOTS"
        if errors:
            key = next(iter(errors))
            suffix = f"  {errors[key]} ON PAGE {key[1] // ROWS + 1}"
        elif recolored:
            suffix = (
                suffix if self.replacements or shared else ""
            ) + "  COLORS WILL CHANGE"
        if limit := capacity_warning(rows):
            suffix = "  " + limit
        self.summary.text = THEME.fit_text(
            self.summary_prefix + suffix, SUMMARY_WIDTH, middle=True
        )
        self.summary.color = (
            LOSS_COLOR
            if self.replacements or shared or errors or recolored
            else THEME.ink
        )
        for key, item, label in self.notes:
            slot = self.destinations[key]
            kind = item["kind"]
            if kind not in occupied:
                occupied[kind] = self._occupied(kind)
            replaces = not occupied[kind].isdisjoint(range(slot, slot + item["count"]))
            verb = self.verbs[key]
            verb.text = errors.get(key, "REPLACE" if replaces else "ADD")
            verb.color = LOSS_COLOR if replaces or key in errors else OK_COLOR
            if errors.get(key) == "MISSING COLORS":
                label.text = f"NEEDS COLOR {max(item['indices'])}"
            elif key in shared and key not in errors:
                verb.color = LOSS_COLOR
                verb.text = "REPLACE" if replaces else "SHARE"
                label.text = "USED BY IMPORTED " + (
                    "MAP" if kind == "IMAGE" else "MUSIC"
                )
            elif key in missing and errors[key].startswith("MISSING"):
                label.text = missing[key]
            elif kind == "TILEMAP":
                src = item["imgsrc"]
                image = ("IMAGE", src)
                if image in slots or image in targets:
                    label.text = f"TILES FROM IMAGE {slots.get(image, src)}"
                else:
                    label.text = f"USES LOCAL IMAGE {src}"
            elif kind == "MUSIC":
                label.text = sound_numbers(
                    [slots.get(("SOUNDS", i), i) for i in item["sounds"]]
                )
            elif key in recolored:
                label.text = "USES PROJECT COLORS"
            elif item["count"] == 1:
                label.text = "IN USE" if replaces else "EMPTY SLOT"
            else:
                label.text = f"INTO {slot}-{slot + item['count'] - 1}"

    # Event handlers

    def __on_visible_change(self, _, visible):
        if visible:
            self.refresh_destinations()

    # Leaving items out frees their slots. Reconsider only automatic
    # destinations of the affected kind, keeping manual choices intact.
    def _release_slots(self, kind=None):
        for i, item in enumerate(self.sources[self.current]["items"]):
            key = self.current, i
            if key not in self.chosen and (kind is None or item["kind"] == kind):
                self.destinations.pop(key, None)

    def _check_all(self, on):
        for i in range(len(self.sources[self.current]["items"])):
            self.checked[self.current, i] = on
        self._release_slots()
        self.show_page(self.page)

    def __on_check(self, key, on):
        previous = self._reserved_slots(self._checked_items())
        self.checked[key] = on
        item = self.sources[self.current]["items"][key[1]]
        self._release_slots(item["kind"])
        for kind, slots in self._reserved_slots(self._checked_items()).items():
            if slots != previous[kind]:
                self._release_slots(kind)
        self.show_targets()

    def __on_slot_change(self, key, slot):
        if slot == self.destinations[key]:
            return
        self.destinations[key] = slot
        self.chosen.add(key)
        kind = self.sources[self.current]["items"][key[1]]["kind"]
        self._release_slots(kind)
        self._assign_destinations(self._checked_items())
        # Keep the focused field and its stepper alive during reassignment.
        for field, (other, _, _) in zip(self.slot_fields, self.notes):
            if other not in self.chosen:
                field.value = self.destinations[other]
        self.show_notes()


def precedes(number, change, redo):
    return number < change if redo else number > change


def source_item(items, kind, index):
    for item in items:
        start = item["index"]
        if item["kind"] == kind and start <= index < start + item["count"]:
            return item
    return None


def missing_hint(items, kind, index):
    item = source_item(items, kind, index)
    if not item:
        return "NOT IN FILE OR PROJECT"
    if item["count"] > len(banks()[kind]):
        return "SOUND GROUP TOO LARGE"
    return f"INCLUDE {item_name(item)} OR SKIP"


# Changing destination numbers cannot fix an overfull selection.
def capacity_warning(rows):
    counts = Counter()
    for item, _ in rows:
        kind = item["kind"]
        counts[kind] += item["count"]
        if kind == "SOUNDS" and item["count"] > len(banks()[kind]):
            return f"{item_name(item)} WILL NOT FIT. SKIP THIS GROUP"
    for kind, count in counts.items():
        limit = len(banks()[kind])
        if count > limit:
            name = {
                "IMAGE": "IMAGES",
                "TILEMAP": "TILEMAPS",
                "SOUNDS": "SOUNDS",
                "MUSIC": "SONGS",
            }[kind]
            unit = "SLOT" if limit == 1 else "SLOTS"
            return f"{count} {name} FOR {limit} {unit}. SELECT FEWER {name}"
    return ""


def number_ranges(indices):
    parts = []
    first = last = indices[0]
    for i in indices[1:]:
        if i != last + 1:
            parts.append(str(first) if last == first else f"{first}-{last}")
            first = i
        last = i
    parts.append(str(first) if last == first else f"{first}-{last}")
    return parts


def number_labels(prefix, indices, *, color=LOSS_COLOR):
    # Never truncate a slot number, or split a contiguous group over two lines.
    parts = number_ranges(indices)
    line = f"{prefix} {parts[0]}"
    for part in parts[1:]:
        if THEME.text_width(f"{line}, {part}") > 292:
            yield Label(line, color=color)
            line = f"{prefix} {part}"
        else:
            line += f", {part}"
    yield Label(line, color=color)


def sound_numbers(indices):
    numbers = sorted(set(indices))
    if len(numbers) == 1:
        return f"SOUND {numbers[0]}"
    if numbers[-1] - numbers[0] + 1 == len(numbers):
        return f"SOUNDS {numbers[0]}-{numbers[-1]}"
    text = "SOUNDS " + ",".join(map(str, numbers))
    return text if THEME.text_width(text) <= 120 else f"{len(numbers)} SOUNDS"


def item_kind(item):
    if item["kind"] == "SOUNDS" and item["count"] == 1:
        return "SOUND"
    return item["kind"]


def item_name(item):
    first, count = item["index"], item["count"]
    return item_kind(item) + (
        f" {first}" if count == 1 else f" {first}-{first + count - 1}"
    )
