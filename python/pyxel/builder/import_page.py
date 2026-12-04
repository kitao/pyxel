from importlib.resources import files
from pathlib import Path
from zipfile import BadZipFile

import pyxel

from .components import Surface, button, label, number, panel
from .resource_manifest import read_manifest
from .ui import CheckBox, ScrollBar, ScrollView, Widget


class ImportPage(Widget):
    paint_outset = (1, 1)
    overflow_shadow = True

    def __init__(self, app):
        super().__init__(0, 0, 480, 315, name="import")
        self.app = app
        assets = files("pyxel") / "examples" / "assets"
        self.sources = {
            str(assets / n): read_manifest(assets / n)
            for n in ("platformer.pyxres", "jump_game.pyxres", "offscreen.pyxres")
        }
        self.current = next(iter(self.sources))
        self.included = {}
        self.targets = {}
        self.panel = panel(self, 4, 0, 472, 315, "Import")
        self.form = None
        self.rebuild()

    def add(self, path):
        try:
            items = read_manifest(path)
        except (OSError, KeyError, ValueError, IndexError, TypeError, BadZipFile):
            self.app.message("COULD NOT READ " + Path(path).name)
            return
        self.sources[str(path)] = items
        self.select(str(path))

    def select(self, path):
        self.current = path
        self.rebuild()

    def used_slots(self):
        return {
            "IMAGE": {i for i, im in enumerate(pyxel.images) if any(im.data_ptr())},
            "TILEMAP": {i for i, tm in enumerate(pyxel.tilemaps) if any(tm.data_ptr())},
            "SOUNDS": {i for i, s in enumerate(pyxel.sounds) if s.notes},
            "MUSIC": {
                i for i, m in enumerate(pyxel.musics) if any(len(seq) for seq in m.seqs)
            },
        }

    def rebuild(self):
        p = self.panel.body
        previous = getattr(self, "list_view", None)
        scroll_y = previous.scroll_y if previous else 0
        if self.form:
            p.remove_widget(self.form)
        self.form = w = p.add_widget(Widget(0, 0, p.width, p.height))
        w.add_widget(
            Surface(186, 4, 1, 264, lambda c, n: c.rect(0, 0, 1, n.height, 13))
        )
        label(w, 6, -1, "FROM", color=5)
        label(w, 191, -1, "INTO sample.pyxres", color=5)
        paths = list(self.sources)
        items = self.sources[self.current]
        start = 18 + 17 * len(paths)
        view = self.list_view = w.add_widget(
            ScrollView(
                0, 14, 458, 253, content_height=max(253, start + 22 * len(items) - 14)
            )
        )
        view.scroll_to(0, scroll_y)
        if view.content_height > view.height:
            w.add_widget(ScrollBar(460, 14, 6, 253, view=view))
        listing = view.add_widget(Widget(0, -14, 458, view.content_height + 14))
        shown = paths
        for i, src in enumerate(shown):
            b = button(
                listing,
                6,
                14 + 17 * i,
                lambda src=src: self.select(src),
                text=Path(src).name[:22],
                width=95,
            )
            b.left_align = True
            b.latched = src == self.current
        button(
            listing,
            103,
            14,
            self.app.choose_file,
            icon="plus",
            hint="Add import source",
        )
        start = 18 + 17 * len(shown)
        y = 14
        count = 0
        self.rows = []
        self.used = self.used_slots()
        occupied = {kind: set(slots) for kind, slots in self.used.items()}
        self.bank_sizes = {
            "IMAGE": len(pyxel.images),
            "TILEMAP": len(pyxel.tilemaps),
            "SOUNDS": len(pyxel.sounds),
            "MUSIC": len(pyxel.musics),
        }
        for i, item in enumerate(items):
            key = self.current, i
            top = start + 22 * i
            box = listing.add_widget(CheckBox(6, top + 1, 9, 15, name=item.name))
            box.value = self.included.get(key, True)
            box.bind(value=lambda _, v, k=key: self.check(k, v))

            def thumbnail(c, _, item=item):
                c.frame(0, 0, 33, 17, 0)
                if item.thumb:
                    c.blt(1, 1, item.thumb, 0, 0, 31, 15)
                elif item.kind == "SOUNDS":
                    c.rect(1, 1, 31, 15, 7)
                    for j in range(5):
                        c.rect(4 + j * 5, 4 + j * 3 % 8, 3, 1, 3)
                else:
                    c.rect(1, 1, 31, 15, 10)
                    for j in range(3):
                        c.line(3, 4 + j * 4, 29, 4 + j * 4, 9)

            listing.add_widget(Surface(19, top, 33, 17, thumbnail))
            label(listing, 57, top - 3, item.name, color=1 if box.value else 13)
            label(
                listing,
                57,
                top + 5,
                item.needs or f"{item.count} ITEM" + ("S" if item.count > 1 else ""),
                color=5 if box.value else 13,
            )
            if box.value:
                label(listing, 191, y, item.name)
                label(listing, 242, y, "TO", color=5)
                limit = {"IMAGE": 16, "TILEMAP": 16, "SOUNDS": 256, "MUSIC": 16}[
                    item.kind
                ]
                slot = self.targets.setdefault(
                    key,
                    next(
                        (
                            k
                            for k in range(limit - item.count + 1)
                            if occupied[item.kind].isdisjoint(range(k, k + item.count))
                        ),
                        0,
                    ),
                )
                occupied[item.kind].update(range(slot, slot + item.count))
                number(
                    listing,
                    253,
                    y,
                    slot,
                    0,
                    max(0, limit - item.count),
                    lambda v, k=key: self.change_target(k, v),
                    name="Target",
                )
                action = label(listing, 280, y - 3, "", width=80)
                info = label(listing, 280, y + 4, "", width=140, color=5)
                self.rows.append((key, item, action, info))
                y += 22
                count += 1
        label(listing, 191, y - 1, "REFERENCES ARE RENUMBERED TO MATCH", color=5)
        self.summary = label(w, 6, 274, "", width=354)
        button(w, 370, 274, self.app.go_back, text="CANCEL", cancel=True, width=47)
        b = button(w, 419, 274, self.confirm, text="IMPORT", width=47, primary=True)
        self.import_button = b
        self.update_summary()

    def change_target(self, key, value):
        self.targets[key] = value
        self.update_summary()

    def update_summary(self):
        replaced = 0
        claimed = {}
        for key, item, _, _ in self.rows:
            for slot in range(self.targets[key], self.targets[key] + item.count):
                shared = (item.kind, slot)
                claimed[shared] = claimed.get(shared, 0) + 1
        conflicts = False
        for key, item, action, info in self.rows:
            slot = self.targets[key]
            hit = not self.used[item.kind].isdisjoint(range(slot, slot + item.count))
            replaced += hit
            action.text = "REPLACE" if hit else "ADD"
            action.color = 8 if hit else 3
            if any(claimed[item.kind, k] > 1 for k in range(slot, slot + item.count)):
                conflicts = True
                action.text, action.color, info.text = (
                    "CONFLICT",
                    8,
                    "DESTINATIONS OVERLAP",
                )
            elif hit:
                info.text = "SLOT IN USE"
            elif slot + item.count > self.bank_sizes[item.kind]:
                info.text = "EXTEND BANK"
            elif item.kind == "TILEMAP":
                source = next(
                    (
                        self.targets[k]
                        for k, target, _, _ in self.rows
                        if target.name == item.needs
                    ),
                    None,
                )
                info.text = (
                    f"TILES FROM IMAGE {source}"
                    if source is not None
                    else "SOURCE IMAGE EXCLUDED"
                )
            else:
                info.text = (
                    "EMPTY SLOT"
                    if item.count == 1
                    else f"INTO {slot}-{slot + item.count - 1}"
                )
        self.summary.text = f"{len(self.rows)} ITEMS FROM {Path(self.current).name}" + (
            f"   {replaced} REPLACE EXISTING DATA" if replaced else ""
        )
        self.summary.color = 8 if replaced or conflicts else 1
        self.import_button.enabled = bool(self.rows) and not conflicts

    def check(self, key, value):
        self.included[key] = value
        self.rebuild()

    def confirm(self):
        self.app.go_back()
        self.app.message("IMPORT PREVIEW COMPLETE")

    def status(self):
        return "IMPORT INTO sample.pyxres"
