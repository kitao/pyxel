import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pyxel

from ..parts.icons import ICONS
from ..ui import (
    Button,
    CellGrid,
    Column,
    Dialog,
    Fill,
    Gap,
    Label,
    Row,
    ScrollView,
    TextField,
)

ASSET_TYPES = (".png", ".bmp", ".gif", ".jpg", ".jpeg", ".webp", ".tmx")
FILE_ICONS = {
    **dict.fromkeys(ASSET_TYPES, "tab_image"),
    ".tmx": "tab_tilemap",
    ".pyxres": "file_project",
}


def project_paths(paths):
    resources = [p for p in paths if p.suffix.lower() == ".pyxres"]
    companions = {p.with_suffix("") for p in resources}
    if not resources or any(
        p.suffix.lower() != ".pyxres"
        and (p.suffix.lower() != ".pyxpal" or p.with_suffix("") not in companions)
        for p in paths
    ):
        raise ValueError("CHOOSE .PYXRES FILES WITH THEIR MATCHING PALETTES")
    return resources


def file_labels(paths):
    # Show just enough of the parent directory to distinguish equal names.
    # Browser uploads have temporary paths, so identify them by load order.
    labels = []
    for i, path in enumerate(paths):
        others = paths[:i] + paths[i + 1 :]
        label = path.name
        if sys.platform != "emscripten":
            for depth in range(1, len(path.parts) + 1):
                parts = path.parts[-depth:]
                if all(p.parts[-depth:] != parts for p in others):
                    label = str(Path(*parts))
                    break
            else:
                label = f"{i + 1}. {label}"
        elif any(p.name == label for p in others):
            label = f"{i + 1}. {label}"
        labels.append(label)
    return labels


def fit_file_labels(names, theme, width, *, font=None):
    labels = [theme.fit_text(name, width, middle=True, font=font) for name in names]
    # If shortening hid the difference, show the first differing part.
    groups = {}
    for i, label in enumerate(labels):
        groups.setdefault(label, []).append(i)
    for indices in groups.values():
        if len(indices) == 1:
            continue
        columns = zip(*(names[i] for i in indices))
        common = next((k for k, chars in enumerate(columns) if len(set(chars)) > 1), 0)
        start = max(0, common - 8)
        for i in indices:
            text = ("..." if start else "") + names[i][start:]
            labels[i] = theme.fit_text(text, width, font=font)
        if len({labels[i] for i in indices}) < len(indices):
            for i in indices:
                labels[i] = theme.fit_text(
                    f"{i + 1}. {names[i]}", width, middle=True, font=font
                )
    return labels


# Paths can be a single long word in a variable-width font.
def file_lines(text, width, measure):
    lines = []
    line = ""
    for char in text:
        if line and measure(line + char) > width:
            lines.append(line)
            line = ""
        line += char
    if line:
        lines.append(line)
    return lines


class PathLabel(Label):
    # Variables:
    #   text
    #   color
    #
    # Events:
    #   none

    def __init__(self, text, *, lines=None, **kw):
        super().__init__(text, **kw)
        self.lines = lines

    @classmethod
    def destination(cls, path, theme, width):
        width -= 2 * (1 + theme.pad_x)
        measure = theme.fallback_font.text_width
        text = str(path)
        if measure(text) <= width:
            return cls(text)
        # Only abbreviate the directory. Always show the whole file name.
        lines = [str(path.parent), *file_lines(path.name, width, measure)]
        return cls(
            text, lines=lines, height=(theme.fallback_height + 2) * len(lines) + 2
        )

    def on_draw(self, g):
        font = self.theme.fallback_font
        for row, text in enumerate(self.lines or [self.text]):
            if font.text_width(text) > self.width:
                tail = ""
                width = font.text_width("...")
                for char in reversed(text):
                    width += font.text_width(char)
                    if width > self.width:
                        break
                    tail = char + tail
                text = "..." + tail
            g.text(
                0, 2 + row * (self.theme.fallback_height + 2), text, g.theme.ink, font
            )


class FilenameField(TextField):
    # Variables:
    #   value
    #
    # Events:
    #   begin
    #   commit (value)

    events = ("begin",)

    def __init__(self, name):
        super().__init__(name, chars=255)
        self.composition = ""
        self.scroll_x = 0

    def begin_edit(self):
        if self.draft is None:
            self.dispatch("begin")
        super().begin_edit()

    def on_composition(self, e):
        self.composition = e.text
        return True

    def untouched(self):
        return not self.composition and super().untouched()

    def on_text(self, e):
        self.composition = ""
        return super().on_text(e)

    def on_blur(self):
        self.composition = ""
        super().on_blur()

    def on_key_down(self, e):
        return bool(self.composition) or super().on_key_down(e)

    def commit_edit(self):
        return not self.composition and super().commit_edit()

    def on_pointer_up(self, e):
        super().on_pointer_up(e)
        if self.draft is None or self.composition or not self.contains(e.x, e.y):
            return True
        self.fresh = e.double_click
        self.caret = len(self.draft)
        if not self.fresh:
            x = 3 - self.scroll_x
            for i, char in enumerate(self.draft):
                width = self.theme.fallback_font.text_width(char)
                if e.x < x + width / 2:
                    self.caret = i
                    break
                x += width
        self.blink = 0
        return True

    def on_draw(self, g):
        font, theme = self.theme.fallback_font, self.theme
        g.frame(0, 0, self.width, self.height, theme.ink, theme.field)
        g.clip(2, 1, self.width - 4, self.height - 2)
        editing = self.focused and self.draft is not None
        value = self.draft if editing else self.value
        pos = self.caret if editing else len(value)
        if editing and self.fresh and self.composition:
            value, pos = "", 0
        before = value[:pos]
        caret = font.text_width(before + self.composition)
        # Keep the text under the pointer when moving within a long name.
        text = before + self.composition + value[pos:]
        room = self.width - 8
        self.scroll_x = max(
            0, caret - room, min(self.scroll_x, caret, font.text_width(text) - room)
        )
        x = 3 - self.scroll_x
        selected = editing and self.fresh and not self.composition
        if selected:
            g.rect(x, 2, font.text_width(value), 11, theme.ink)
        g.text(
            x,
            2,
            text,
            theme.field if selected else theme.ink,
            font,
        )
        if self.composition:
            g.hline(
                x + font.text_width(before),
                12,
                font.text_width(self.composition),
                theme.ink,
            )
        elif editing and not selected and self.blink // theme.caret_frames % 2 == 0:
            g.vline(x + caret, 2, 10, theme.ink)


# The chosen row is filled, so the outline of the focus goes around the list.
class FileList(CellGrid):
    # Variables:
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    def focus_ring(self):
        return 0, 0, self.width, self.height


class FileDialog(Dialog):
    # Variables:
    #   ok_enabled
    #
    # Events:
    #   accept
    #   cancel
    #   close

    def __init__(
        self, picker, app, callback, *, name=None, multiple=False, asset=False
    ):
        self.picker, self.app, self.callback = picker, app, callback
        self.multiple = multiple
        self.extensions = ASSET_TYPES if asset else (".pyxres",)
        self.empty_text = (
            "NO PNG, BMP, GIF, JPG, JPEG, WEBP OR TMX FILES"
            if asset
            else "NO .PYXRES FILES"
        )
        if name is not None:
            self.empty_text = "ENTER A FILE NAME BELOW"
        self.directory = app.path.parent if name and app.path else picker.directory
        self.entries = []
        self.labels = []
        self.folders = set()
        self.marked = {}  # Keep files in the order they were marked across folders.
        self.location = PathLabel("", grow=1)
        self.filename = FilenameField(name) if name is not None else None
        self.listing = FileList(
            0,
            1,
            310,
            13,
            self._paint_row,
            cell_hint=self._file_hint,
            hint=self.list_hint,
        )
        self.listing.bind(selected=self.__on_select, activate=self.__on_activate)
        row = self.listing.cell_height
        self.view = ScrollView(
            self.listing,
            bars="v",
            height=12 * row + 2,
            unit=(1, row),
            face=app.theme.face,
            fit="xy",
        )
        up = Button(
            "UP",
            hint=lambda: (
                "PARENT FOLDER (BACKSPACE)" if self.listing.focused else "PARENT FOLDER"
            ),
        )
        home = Button("HOME")
        up.bind(click=lambda _: self._visit(self.directory.parent))
        home.bind(click=lambda _: self._visit(Path.home()))
        body = Column(Row(up, home, self.location), self.view)
        if multiple:
            self.mark = Button(
                "MARK",
                width=app.theme.long_width,
                hint="INCLUDE OR REMOVE THE SELECTED FILE",
            )
            self.mark.bind(click=lambda _: self._toggle_mark())
            self.mark_count = Label()
            body.add_child(Row(self.mark, Gap(), self.mark_count))
        if self.filename:
            self.filename.hint = "ENTER A NAME AND PRESS ENTER TO SAVE"
            self.filename.bind(begin=lambda _: setattr(self.listing, "selected", None))
            self.filename.grow = 1
            body.add_child(Row(Label("NAME"), self.filename))
        title = (
            "SAVE AS"
            if self.filename
            else ("IMPORT FILES (.PYXRES)" if multiple else "OPEN PROJECT (.PYXRES)")
        )
        if asset:
            title = "IMPORT IMAGE OR TILEMAP"
        super().__init__(title, body, width=332, ok="SAVE" if self.filename else "OPEN")
        # Beside the buttons it moves no row away from under a double click.
        self.problem = self.panel.footer.add_child(Label("", visible=False), 0)
        if not (self.filename or asset or multiple):
            self.panel.header.add_child(Fill())
            assets = Button("IMPORT IMAGE/TILEMAP", width=app.theme.chip_width)
            assets.bind(click=lambda _: self._choose_asset())
            self.panel.header.add_child(assets)
        self.ok_enabled = False
        self._visit(self.directory)

    def _choose_asset(self):
        self.picker.directory = self.directory
        self.close()
        self.app.choose_asset()

    def on_file_drop(self, e):
        paths = [Path(name) for name in e.data]
        if self.filename:
            self._problem("CHOOSE A NAME TO SAVE OR CANCEL BEFORE DROPPING FILES")
            return True
        if not all(path.is_file() for path in paths):
            self._problem("DROP FILES THAT ARE STILL AVAILABLE")
            return True
        if self.extensions == ASSET_TYPES:
            if len(paths) != 1 or paths[0].suffix.lower() not in ASSET_TYPES:
                self._problem("DROP ONE IMAGE OR TILEMAP")
                return True
        elif (
            not self.multiple
            and len(paths) == 1
            and paths[0].suffix.lower() in ASSET_TYPES
        ):
            self.close()
            self.app.choose_asset(paths[0])
            return True
        else:
            try:
                paths = project_paths(paths)
            except ValueError as err:
                self._problem(str(err))
                return True
        if self.multiple:
            self.marked.update(dict.fromkeys(paths))
            self._visit(self.directory)
        elif len(paths) == 1:
            self._finish(paths[0])
        else:
            self._problem("DROP ONE PROJECT AT A TIME")
        return True

    def initial_focus(self):
        return self.filename if self.filename else self.listing

    def _visit(self, directory):
        try:
            contents = list(directory.iterdir())
            folders = {p for p in contents if p.is_dir()}
            entries = sorted(
                (
                    p
                    for p in contents
                    if p in folders
                    or (p.suffix.lower() in self.extensions and p.is_file())
                ),
                key=lambda p: (
                    p.name.startswith("."),
                    p not in folders,
                    p.name.casefold(),
                ),
            )
        except OSError as err:
            self._problem((err.strerror or "CANNOT OPEN THIS FOLDER").upper())
            return
        if os.name == "nt" and directory == directory.parent:
            from ctypes import windll

            drives = windll.kernel32.GetLogicalDrives()
            roots = [Path(chr(65 + i) + ":/") for i in range(26) if drives & (1 << i)]
            entries[:0] = roots
            folders.update(roots)
        previous = self.directory
        self.directory = directory
        self.location.text = str(directory)
        self.entries = entries
        self.folders = folders
        names = [p.name or str(p) for p in entries]
        self.labels = fit_file_labels(
            names,
            self.app.theme,
            self.listing.cell_width - 16,
            font=self.app.theme.fallback_font,
        )

        self.listing.selected = None
        self.listing.count = len(entries)
        self.view.scroll_to(0, 0)
        self.problem.visible = False
        self.ok_enabled = self.filename is not None or bool(self.marked)
        if self.multiple:
            self._update_marks()
        if previous != directory and self.filename:
            # After entering a folder, typing names the file to save.
            self.filename.request_focus()
        elif previous != directory and previous in folders:
            self.listing.select(entries.index(previous))
            self.listing.scroll_into_view()

    def on_update(self):
        if self.problem.visible and self.filename and not self.filename.untouched():
            self.problem.visible = False

    def on_draw_over(self, g):
        if not self.entries and not self.problem.visible:
            x, y = self.view.screen_origin
            ox, oy = self.screen_origin
            g.text(
                x
                - ox
                + (self.view.width - self.theme.text_width(self.empty_text)) // 2,
                y - oy + (self.view.height - self.theme.text_height) // 2,
                self.empty_text,
                self.theme.secondary,
            )

    def on_key_down(self, e):
        if (
            self.filename
            and self.filename.focused
            and self.filename.untouched()
            and e.key in (pyxel.KEY_UP, pyxel.KEY_DOWN)
        ):
            return self.listing.on_key_down(e)
        if not self.listing.focused:
            return super().on_key_down(e)
        if e.key == pyxel.KEY_BACKSPACE:
            self._visit(self.directory.parent)
            return True
        if not self.entries or e.control:
            return super().on_key_down(e)

        last = len(self.entries) - 1
        if e.key == pyxel.KEY_HOME:
            index = 0
        elif e.key == pyxel.KEY_END:
            index = last
        elif e.key in (pyxel.KEY_PAGEUP, pyxel.KEY_PAGEDOWN):
            row = self.listing.cell_height
            first = self.view.scroll_y // row
            rows = self.view.view_height // row
            down = e.key == pyxel.KEY_PAGEDOWN
            index = self.listing.selected
            if index is None or not first <= index < first + rows:
                index = first + (rows - 1 if down else 0)
            else:
                step = rows if down else -rows
                index += step
                self.view.scroll_to(0, self.view.scroll_y + step * row)
        else:
            return super().on_key_down(e)
        self.listing.select(max(0, min(last, index)))
        self.listing.scroll_into_view()
        return True

    def list_hint(self):
        if not self.listing.focused:
            return ""
        if not self.entries:
            return "BACKSPACE TO OPEN THE PARENT FOLDER"
        if self.multiple:
            return "UP OR DOWN TO SELECT. ENTER TO OPEN A FOLDER OR MARK A FILE"
        if self.filename:
            return "UP OR DOWN TO SELECT. ENTER TO OPEN A FOLDER OR SAVE AS"
        return "USE UP OR DOWN TO SELECT, ENTER TO OPEN"

    def _file_hint(self, index):
        if self.filename and self.filename.focused and self.filename.draft is not None:
            return self.filename.hint
        if self.entries[index] in self.folders:
            action = "OPEN FOLDER"
        elif self.multiple:
            action = "UNMARK" if self.entries[index] in self.marked else "MARK"
        else:
            action = "SAVE AS" if self.filename else "OPEN"
        if self.listing.focused and self.listing.selected == index:
            return f"DOUBLE-CLICK OR ENTER TO {action}"
        return f"DOUBLE-CLICK TO {action}"

    def _update_marks(self):
        index = self.listing.selected
        path = self.entries[index] if index is not None else None
        self.mark.enabled = path is not None and path not in self.folders
        self.mark.text = "UNMARK" if path in self.marked else "MARK"
        count = len(self.marked)
        elsewhere = sum(p.parent != self.directory for p in self.marked)
        text = f"{count} MARKED"
        if elsewhere:
            text += f" ({elsewhere} IN OTHER FOLDERS)"
        if count and self.mark.enabled and path not in self.marked:
            text += "  SELECTED FILE NOT MARKED"
        self.mark_count.text = text
        self.ok_text = (
            f"OPEN {len(self.marked)}"
            if self.marked and path not in self.folders
            else "OPEN"
        )

    def _toggle_mark(self):
        path = self.entries[self.listing.selected]
        if path in self.marked:
            del self.marked[path]
        else:
            self.marked[path] = None
        self._update_marks()

    def _problem(self, message):
        theme = self.app.theme
        room = 320 - 2 * (theme.long_width + theme.gap) - theme.group_gap
        self.problem.text = theme.fit_text(message, room, middle=True)
        self.problem.visible = True

    def _paint_row(self, g, index, x, y, w, h, state):
        path = self.entries[index]
        if state.selected:
            g.rect(x, y, w, h, g.theme.selection)
        if path in self.marked:
            icon = "check"
        elif path in self.folders:
            icon = "file_folder"
        else:
            icon = FILE_ICONS[path.suffix.lower()]
        g.icon_in(x + 1, y, 13, h, ICONS[icon], g.theme.ink)
        g.text(x + 15, y + 1, self.labels[index], g.theme.ink, g.theme.fallback_font)

    def __on_select(self, _, index):
        self.problem.visible = False
        if self.filename:
            folder = index is not None and self.entries[index] in self.folders
            self.ok_text = "OPEN" if folder else "SAVE"
        if self.multiple:
            self._update_marks()
        if index is None:
            self.ok_enabled = bool(self.filename or self.marked)
            return
        self.listing.request_focus()
        path = self.entries[index]
        self.ok_enabled = True
        if self.filename and path not in self.folders:
            self.filename.value = path.name

    def __on_activate(self, _, index):
        self.listing.select(index)
        path = self.entries[index]
        if path in self.folders:
            self._visit(path)
        elif self.multiple:
            self._toggle_mark()
        else:
            self.accept()

    def accept(self):
        if not self.root._state().commit_focus():
            return
        index = self.listing.selected
        selected = self.entries[index] if index is not None else None
        if selected in self.folders:
            self._visit(selected)
            return
        if self.filename:
            try:
                path = self.directory / resource_name(self.filename.value)
                if path.is_dir():
                    raise ValueError("A FOLDER HAS THIS NAME")
                if self.app.project.conflict(path, self.app.path):
                    raise ValueError("FILE CHANGED ON DISK. CHOOSE A DIFFERENT NAME")
                targets = self.app.project.overwrite_targets(path, self.app.path)
            except (ValueError, OSError) as err:
                self.filename.request_focus()
                self._problem(str(err))
                return
            if targets:
                self._confirm_destination(path, targets)
            else:
                self._finish(path)
            return
        if self.multiple and self.marked:
            paths = list(self.marked)
        elif selected is not None:
            paths = [selected]
        else:
            return
        for index, path in enumerate(paths):
            if not path.is_file():
                self.marked.pop(path, None)
                self._visit(self.directory)
                self._problem(f"FILE NO LONGER AVAILABLE: {file_labels(paths)[index]}")
                return
        self._finish(paths if self.multiple else paths[0])

    def _confirm_destination(self, path, targets):
        def replace(_):
            # The resource or its companion can change while the dialog is open.
            try:
                if self.app.project.overwrite_targets(path, self.app.path) != targets:
                    raise ValueError("FILES CHANGED ON DISK. CHECK BEFORE SAVING")
            except (ValueError, OSError) as err:
                self.filename.request_focus()
                self._problem(str(err))
                return
            self._finish(path)

        dialog = Dialog(
            "REPLACE EXISTING FILE?" if len(targets) == 1 else "REPLACE BOTH FILES?",
            Column(*(PathLabel.destination(p, self.app.theme, 320) for p in targets)),
            ok="REPLACE",
            width=320,
        )
        dialog.bind(accept=replace, cancel=lambda _: self.filename.request_focus())
        dialog.open(self.app)

    def _finish(self, selection):
        self.picker.directory = self.directory
        self.close()
        self.callback(selection)


def resource_name(name):
    stem = name[: -len(".pyxres")] if name.lower().endswith(".pyxres") else name
    if (
        not stem.strip()
        or Path(name).name != name
        or name in (".", "..")
        or any(c in name for c in ("/", "\\", "\0"))
    ):
        raise ValueError("ENTER A FILE NAME")
    return name if name.lower().endswith(".pyxres") else name + ".pyxres"


class FilePicker:
    def __init__(self, directory):
        self.directory = directory
        self.uploads = {}
        self.opening = None
        self.pending = None

    def open(self, app, callback, *, multiple=False, asset=False):
        if sys.platform == "emscripten":
            if not self.pending:
                self._web_open(app, callback, multiple, asset)
        else:
            FileDialog(self, app, callback, multiple=multiple, asset=asset).open(app)

    def save_as(self, app, name, callback):
        if sys.platform != "emscripten":
            # Opening a file may prompt a first save in that very directory.
            # Never suggest replacing the project the user just chose to open.
            if app.path is None:
                stem = Path(name).stem
                number = 1
                while (self.directory / name).exists() or (
                    self.directory / name
                ).with_suffix(".pyxpal").exists():
                    suffix = "_copy" if number == 1 else f"_copy{number}"
                    name = stem + suffix + ".pyxres"
                    number += 1
            FileDialog(self, app, callback, name=name).open(app)
            return
        # A browser text field receives IME composition and mobile keyboards.
        from js import document
        from pyodide.ffi import create_proxy

        if self.pending:
            return
        dialog = document.createElement("dialog")
        dialog.innerHTML = (
            '<form method="dialog"><label>Save as '
            '<input required maxlength="255"></label> '
            '<button value="save">Save</button> '
            '<button value="cancel" formnovalidate>Cancel</button></form>'
        )
        field = dialog.querySelector("input")
        field.value = name

        def close(_):
            self.pending = None
            dialog.remove()
            dialog.onclose = dialog.onkeydown = dialog.onkeyup = dialog.onkeypress = (
                None
            )
            for proxy in callbacks:
                proxy.destroy()
            if dialog.returnValue == "save":
                try:
                    path = self._project_path(app, resource_name(field.value))
                except ValueError as err:
                    app.file_error("SAVE", err)
                    return
                callback(path)

        callbacks = [create_proxy(close), create_proxy(lambda e: e.stopPropagation())]
        dialog.onclose = callbacks[0]
        dialog.onkeydown = dialog.onkeyup = dialog.onkeypress = callbacks[1]
        document.body.appendChild(dialog)
        dialog.showModal()
        self.pending = "save"
        field.select()

    def save_copy(self, app, path, callback):
        dialog = Dialog(
            "PROJECT CHANGED ON DISK",
            Column(
                PathLabel.destination(path, app.theme, 256),
                Label("FILE CHANGED OR REMOVED. SAVE YOUR EDITS AS A COPY?"),
            ),
            ok="SAVE AS",
            width=256,
        )
        dialog.bind(
            accept=lambda _: self.save_as(app, path.stem + "_copy.pyxres", callback)
        )
        dialog.open(app)

    def _project_path(self, app, name):
        for path in list(self.uploads):
            # An unsaved project may still need Save As before Open continues.
            if path != self.opening and path not in app.recent:
                self.uploads.pop(path).cleanup()
        folder = TemporaryDirectory()
        path = Path(folder.name) / name
        self.uploads[path] = folder
        return path

    def _web_open(self, app, callback, multiple, asset):
        import asyncio

        from js import Uint8Array, document
        from pyodide.ffi import JsException, create_proxy

        picker = document.createElement("input")
        picker.type = "file"
        extensions = ASSET_TYPES if asset else (".pyxres", ".pyxpal")
        picker.accept = ",".join(extensions)
        # A companion palette must be selected in the same browser gesture.
        picker.multiple = not asset

        def close(*_):
            self.pending = None
            picker.onchange = picker.oncancel = None
            picker.remove()
            for proxy in callbacks:
                proxy.destroy()

        async def read():
            try:
                with TemporaryDirectory() as temp:
                    directory = Path(temp)
                    paths = []
                    for i in range(picker.files.length):
                        file = picker.files.item(i)
                        name = str(file.name)
                        path = directory / name
                        if path.suffix.lower() == ".pyxpal":
                            path = path.with_suffix(".pyxpal")
                        if (
                            Path(name).name != name
                            or path.exists()
                            or path.suffix.lower() not in extensions
                        ):
                            if asset:
                                raise ValueError("SELECT AN IMAGE OR A TMX FILE")
                            raise ValueError(
                                "SELECT DISTINCT RESOURCE FILES AND THEIR PALETTES"
                            )
                        path.write_bytes(
                            Uint8Array.new(await file.arrayBuffer()).to_py()
                        )
                        if asset:
                            callback(path)
                            return
                        if path.suffix.lower() == ".pyxres":
                            paths.append(path)
                    if not paths or (not multiple and len(paths) != 1):
                        raise ValueError(
                            "SELECT A .PYXRES PROJECT AND OPTIONALLY ITS .PYXPAL"
                        )
                    companions = {p.with_suffix(".pyxpal") for p in paths}
                    if len(companions) != len(paths) or any(
                        p not in companions for p in directory.glob("*.pyxpal")
                    ):
                        raise ValueError(
                            "SELECT THE PROJECT WITH THE SAME NAME AS ITS PALETTE"
                        )
                    if multiple:
                        callback(paths)
                    else:
                        target = self._project_path(app, paths[0].name)
                        self.opening = target
                        for path in directory.iterdir():
                            path.replace(target.parent / path.name)
                        callback(target)
            except (OSError, ValueError, JsException) as err:
                app.file_error("IMPORT" if multiple or asset else "OPEN", err)
            finally:
                close()

        callbacks = [
            create_proxy(lambda *_: asyncio.ensure_future(read())),
            create_proxy(close),
        ]
        picker.onchange, picker.oncancel = callbacks
        picker.hidden = True
        document.body.appendChild(picker)
        self.pending = "open"
        picker.click()
