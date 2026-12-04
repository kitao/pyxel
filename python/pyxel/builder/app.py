from importlib.resources import files
from pathlib import Path

import pyxel

from .canvas_page import CanvasPage, EditableCanvasPage
from .components import button, label
from .dialogs import ResizeDialog, counts_dialog
from .icons import CURSORS, ICONS
from .image_page import ImagePage
from .import_page import ImportPage
from .music_page import MusicPage
from .palette_page import PalettePage
from .sound_page import SoundPage
from .tilemap_page import TilemapPage
from .tone_page import TonePage
from .ui import BoxLayout, Dialog, Menu, SplitButton, TabBar, Widget

PAGE_TYPES = {
    "image": ImagePage,
    "tilemap": TilemapPage,
    "palette": PalettePage,
    "sound": SoundPage,
    "music": MusicPage,
    "tone": TonePage,
    "import": ImportPage,
}


class Desktop(Widget):
    def __init__(self, app):
        super().__init__(0, 0, 480, 360)
        self.app = app

    def on_draw(self, c):
        c.rect(0, 0, self.width, self.height, 6)
        c.rect(0, 0, self.width, 23, 7)
        c.line(0, 23, self.width - 1, 23, 1)
        c.rect(0, 347, self.width, 13, 7)
        c.line(0, 347, self.width - 1, 347, 1)

    def on_file_drop(self, e):
        self.app.import_files(e.data)
        return True

    def on_close_request(self, e):
        return self.app.request_exit(False)

    def on_restart_request(self, e):
        return self.app.request_exit(True)

    def on_key_down(self, e):
        app = self.app
        if e.control and e.key in (pyxel.KEY_S, pyxel.KEY_O, pyxel.KEY_Z, pyxel.KEY_Y):
            if e.key in (pyxel.KEY_Z, pyxel.KEY_Y):
                app.history_step(e.key == pyxel.KEY_Y or e.shift)
            elif e.key == pyxel.KEY_O:
                app.choose_file()
            elif self.router.finish_edits():
                app.message("SAVE PREVIEW")
            return True
        if e.alt and e.key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT):
            names = app.tabs()
            i = names.index(app.current) if app.current in names else 0
            app.switch(
                names[(i + (1 if e.key == pyxel.KEY_RIGHT else -1)) % len(names)]
            )
            return True
        handler = getattr(app.page, "shortcut_down", None)
        return handler(e) if handler else False

    def on_key_up(self, e):
        handler = getattr(self.app.page, "shortcut_up", None)
        return handler(e) if handler else False

    on_key_cancel = on_key_up


class App:
    def __init__(self, *, headless=False):
        pyxel.init(
            480,
            360,
            title="Pyxel Builder - sample.pyxres",
            fps=60,
            quit_key=pyxel.KEY_NONE,
            headless=headless,
        )
        assets = files("pyxel") / "examples" / "assets"
        pyxel.load(str(assets / "sample.pyxres"))
        pyxel.load(
            str(assets / "platformer.pyxres"),
            exclude_images=True,
            exclude_tilemaps=True,
        )
        from pyxel import pyxel_binding

        defer = getattr(pyxel_binding, "_defer_builder_exit", None)
        if defer:
            defer(True)
        self.headless = headless
        self.pointer_shape = None
        self.modified = False
        self.color_count = 16
        self.original = list(pyxel.colors)
        pyxel.colors[:] = self.original + self.original
        pyxel.mouse(True)
        self.original += self.make_extra_colors()
        self.art_colors = self.original.copy()
        self.overviews = {}
        self._usage = {}
        self.advanced = False
        self.history = []
        self.pages = {}
        self.current = None
        self.root = Desktop(self)
        self.content = self.root.add_widget(Widget(0, 28, 480, 317))
        self.toolbar = self.root.add_widget(Widget(0, 0, 480, 24))
        self.tab_bar = None
        self.status = self.root.add_widget(label_widget(4, 348, 465))
        self.status.color = 1
        self.hint = self.root.add_widget(label_widget(244, 348, 232))
        self.flash = ""
        self.flash_time = 0
        self.build_toolbar()
        self.switch("image")
        self.root.connect_input()

    @staticmethod
    def make_extra_colors():
        extra = [
            0x291814,
            0x111D35,
            0x422136,
            0x125359,
            0x742F29,
            0x49333B,
            0xA28879,
            0xF3EF7D,
            0xBE1250,
            0xFF6C24,
            0xA8E72E,
            0x00B543,
            0x065AB5,
            0x754665,
            0xFF6E59,
            0xFF9D81,
        ]
        import colorsys

        k = 0
        while len(extra) < 224:
            h = (k % 16) / 16
            v = 0.35 + 0.65 * ((k // 16) % 13) / 12
            r, g, b = colorsys.hsv_to_rgb(h, 0.65, v)
            extra.append((int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255))
            k += 1
        return extra

    @property
    def page(self):
        return self.pages[self.current]

    def tabs(self):
        return (
            ("palette", "image", "tilemap", "tone", "sound", "music")
            if self.advanced
            else ("image", "tilemap", "sound", "music")
        )

    def build_toolbar(self):
        t = self.toolbar
        for child in tuple(t.children):
            t.remove_widget(child)
        for x, icon, action in (
            (4, "open", self.choose_file),
            (37, "save", lambda: self.message("SAVE PREVIEW")),
        ):
            split = t.add_widget(
                SplitButton(
                    x,
                    4,
                    31,
                    15,
                    icon=ICONS[icon],
                    name=icon,
                    hint="Open (Ctrl+O)" if icon == "open" else "Save (Ctrl+S)",
                    menu_hint="New, recent files, import"
                    if icon == "open"
                    else "Save as, counts (ADV)"
                    if self.advanced
                    else "Save as",
                )
            )
            split.bind(
                on_release=lambda _, action=action: action(),
                on_menu=lambda anchor, k=icon: self.menu(anchor, k),
            )
        row = t.add_widget(BoxLayout(76, 4, 31, 16, spacing=1))
        button(row, 0, 0, lambda: self.history_step(False), icon="undo")
        button(row, 0, 0, lambda: self.history_step(True), icon="redo")
        names = self.tabs()
        width = len(names) * 32 + 6
        items = [
            (
                name,
                ICONS["tab_" + name],
                name.title(),
                i * 32 + (7 if i >= len(names) // 2 else 0),
            )
            for i, name in enumerate(names)
        ]
        self.tab_bar = t.add_widget(
            TabBar((480 - width) // 2, 4, width, 16, items=items, name="Pages")
        )
        self.tab_bar.value = self.current if self.current in self.tabs() else None
        self.tab_bar.bind(
            value=lambda _, v: (
                self.switch(v) if v in self.tabs() and v != self.current else None
            )
        )
        button(
            t, 465, 4, self.toggle_advanced, text="ADV", width=11, flat=True
        ).text_color = 12 if self.advanced else 13
        if self.history and self.current != "import":
            button(t, 397, 4, self.go_back, text="BACK", width=55)

    def menu(self, anchor, kind):
        items = (
            [
                ("new", "NEW"),
                *(
                    (n, n)
                    for n in (
                        "platformer.pyxres",
                        "jump_game.pyxres",
                        "offscreen.pyxres",
                    )
                ),
                ("import", "IMPORT..."),
            ]
            if kind == "open"
            else [("save", "SAVE AS...")]
            + ([("counts", "COUNTS...")] if self.advanced else [])
        )
        menu = Menu(items, name=kind + " menu")

        def select(_, value):
            if value == "import":
                self.jump("import")
            elif value == "counts":
                self.counts()
            elif value == "open":
                self.choose_file()
            else:
                self.message(value.upper() + " PREVIEW")

        menu.bind(on_select=select)
        menu.show(anchor)

    def toggle_advanced(self):
        self.advanced = not self.advanced
        if not self.advanced:
            self.history = [n for n in self.history if n in self.tabs()]
            if self.current in ("palette", "tone"):
                self.switch("image" if self.current == "palette" else "sound")
        self.build_toolbar()
        if isinstance(self.page, CanvasPage):
            self.page.refresh_mode()
        self.message("ADVANCED ON" if self.advanced else "ADVANCED OFF")

    def switch(self, name):
        if name == self.current:
            return
        if self.current is not None:
            self.root.router.cancel_all()
            self.page.visible = False
            if hasattr(self.page, "playing"):
                self.page.playing = False
            pyxel.stop()
        if name not in self.pages:
            if name not in PAGE_TYPES:
                raise ValueError(f"Unknown Builder page: {name}")
            self.pages[name] = self.content.add_widget(PAGE_TYPES[name](self))
        self.current = name
        self.page.visible = True
        self.tab_bar.value = name
        if isinstance(self.page, CanvasPage):
            self.page.refresh_counts()
            self.page.refresh_mode()
        self.message("")

    def jump(self, name):
        self.history.append(self.current)
        self.switch(name)
        self.build_toolbar()

    def go_back(self):
        self.switch(self.history.pop() if self.history else "image")
        self.build_toolbar()

    def message(self, text):
        self.flash = text
        self.flash_time = 2.5 if text else 0

    def history_step(self, redo):
        if self.root.router.finish_edits():
            if isinstance(self.page, EditableCanvasPage):
                self.page.undo(redo)
            else:
                self.message("REDO PREVIEW" if redo else "UNDO PREVIEW")

    def invalidate_art(self):
        self.modified = True
        self._usage.clear()
        self.overviews.clear()
        tilemap = self.pages.get("tilemap")
        if tilemap:
            tilemap.invalidate_overview()

    def usage(self, color):
        if color not in self._usage:
            self._usage[color] = [
                bytes(img.data_ptr()).count(color) for img in pyxel.images
            ]
        return self._usage[color]

    def counts(self):
        images = (
            max(
                (tm.imgsrc for tm in pyxel.tilemaps if isinstance(tm.imgsrc, int)),
                default=0,
            )
            + 1
        )
        sounds = (
            max((k for m in pyxel.musics for seq in m.seqs for k in seq), default=0) + 1
        )
        tones = max((t for s in pyxel.sounds for t in s.tones), default=0) + 1
        fields = [
            ("Colors", self.color_count, 1, 240),
            ("Images", len(pyxel.images), images, 16),
            ("Tilemaps", len(pyxel.tilemaps), 1, 16),
            ("Sounds", len(pyxel.sounds), sounds, 256),
            ("Musics", len(pyxel.musics), 1, 16),
            ("Channels", len(pyxel.channels), 1, 16),
            ("Tones", len(pyxel.tones), tones, 16),
        ]

        def apply(values):
            self.art_colors[: self.color_count] = list(pyxel.colors)[
                16 : 16 + self.color_count
            ]
            self.color_count = values[0]
            pyxel.colors[:] = self.original[:16] + self.art_colors[: self.color_count]
            self.modified = True
            for i, (bank, factory) in enumerate(
                (
                    (pyxel.images, lambda: pyxel.Image(256, 256)),
                    (pyxel.tilemaps, lambda: pyxel.Tilemap(256, 256, 0)),
                    (pyxel.sounds, pyxel.Sound),
                    (pyxel.musics, pyxel.Music),
                    (pyxel.channels, pyxel.Channel),
                    (pyxel.tones, pyxel.Tone),
                ),
                start=1,
            ):
                while len(bank) < values[i]:
                    bank.append(factory())
                while len(bank) > values[i]:
                    bank.pop()
            for page in self.pages.values():
                if isinstance(page, EditableCanvasPage):
                    page.prune_history()
                if hasattr(page, "refresh_counts"):
                    page.refresh_counts()
            self._usage.clear()
            self.overviews.clear()
            self.message("COUNTS APPLIED TO PREVIEW")

        return counts_dialog(self, fields, apply)

    def resize(self, page):
        return ResizeDialog(self, page)

    def request_exit(self, restart):
        router = self.root.router
        apply = pyxel.reset if restart else pyxel.quit
        if (
            not self.modified
            and not router.overlays
            and getattr(router.focus, "draft", None) is None
        ):
            apply()
            return True
        if router.scope.name == "Exit preview":
            return True
        d = Dialog(
            153,
            143,
            174,
            74,
            title="Restart preview?" if restart else "Close preview?",
            name="Exit preview",
        )
        label(d.body, 6, 2, "PREVIEW CHANGES ARE NOT SAVED", width=164)
        button(
            d.body,
            64,
            31,
            lambda: router.close(d),
            text="CANCEL",
            cancel=True,
            width=47,
        )
        button(d.body, 117, 31, apply, text="DISCARD", width=51)
        router.open(d, self.root, validate=False)
        return True

    def import_files(self, paths):
        if self.root.router.overlays or not self.root.router.finish_edits():
            return
        destination = self.page
        self.root.router.cancel_all()
        for filename in paths:
            path = Path(filename)
            suffix = path.suffix.lower()
            if suffix == ".pyxres":
                if self.current != "import":
                    self.jump("import")
                self.page.add(path)
            elif (suffix == ".png" and isinstance(destination, ImagePage)) or (
                suffix == ".tmx" and isinstance(destination, TilemapPage)
            ):
                try:
                    destination.import_art(path)
                except Exception as exc:  # noqa: BLE001 - Native loaders report file errors as plain exceptions.
                    self.message(f"COULD NOT IMPORT {path.name}: {exc}")
            else:
                self.message(f"UNSUPPORTED FILE FOR {destination.name}: {path.name}")

    def choose_file(self):
        router = self.root.router
        if router.overlays or not router.finish_edits():
            return
        if self.headless:
            self.message("DROP A FILE TO PREVIEW")
            return
        from .host import choose_resources

        page = self.page
        picker = Widget(0, 0, self.root.width, self.root.height, name="File picker")
        router.open(picker)

        def finish(paths=(), error=None):
            if router.scope is picker:
                router.close(picker)
                if error:
                    self.message(error)
                elif paths and self.page is page:
                    self.import_files(paths)

        close = choose_resources(finish, lambda error: finish(error=error))
        if close and router.scope is picker:

            def key_down(event):
                if event.key == pyxel.KEY_ESCAPE:
                    close()
                    finish()
                return True

            picker.on_key_down = key_down

    def update(self, events=None, *, dt=None):
        self.root.update(events, dt=dt)
        self.flash_time = max(
            0, self.flash_time - (dt if dt is not None else self.root.router.dt)
        )
        self.status.text = self.page.status()
        hot = self.root.router.hover
        hint = (
            self.flash
            if self.flash_time > 0
            else (hot.hint if hot and self.root.router.active(hot) else "")
        )
        room = max(0, (self.root.width - 16) // 4 - len(self.status.text))
        hint = hint.upper()
        if len(hint) > room:
            hint = hint[:room].rpartition(" ")[0].rstrip()
        self.hint.text = hint
        self.hint.width = len(hint) * 4
        self.hint.x = 477 - self.hint.width
        cursor = (
            getattr(hot, "cursor", "arrow")
            if hot and self.root.router.active(hot)
            else "arrow"
        )
        if self.pointer_shape != cursor:
            pyxel.cursor.set(0, 0, CURSORS[cursor])
            self.pointer_shape = cursor

    def draw(self):
        self.root.draw()
        for y, n in enumerate((4, 2, 1, 1)):
            for yy in (y, 359 - y):
                pyxel.line(0, yy, n - 1, yy, 0)
                pyxel.line(480 - n, yy, 479, yy, 0)

    def run(self):
        pyxel.run(self.update, self.draw)


def label_widget(x, y, w):
    from .ui import Label

    return Label(x, y, w, 12, color=5)
