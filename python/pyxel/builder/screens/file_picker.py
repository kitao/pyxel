import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..ui import Button, CellGrid, Column, Dialog, Label, Row, ScrollView, TextField


class PathLabel(Label):
    def on_draw(self, g):
        font = self.theme.fallback_font
        text = self.text
        if font.text_width(text) > self.width:
            tail = ""
            width = font.text_width("...")
            for char in reversed(text):
                width += font.text_width(char)
                if width > self.width:
                    break
                tail = char + tail
            text = "..." + tail
        g.text(0, 2, text, g.theme.ink, font)


class FilenameField(TextField):
    def __init__(self, name):
        super().__init__(name, chars=255, width=316)
        self.composition = ""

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
        x = min(3, self.width - 5 - caret)
        selected = editing and self.fresh and not self.composition
        if selected:
            g.rect(x, 2, font.text_width(value), 11, theme.ink)
        g.text(
            x,
            2,
            before + self.composition + value[pos:],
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


class FileDialog(Dialog):
    def __init__(self, picker, app, callback, *, name=None, multiple=False):
        self.picker, self.app, self.callback = picker, app, callback
        self.multiple = multiple
        self.directory = picker.directory
        self.entries = []
        self.folders = set()
        self.marked = set()
        self.location = PathLabel("", grow=1)
        self.filename = FilenameField(name) if name is not None else None
        self.listing = CellGrid(0, 1, 308, 13, self._paint_row)
        self.listing.bind(selected=self.__on_select, activate=self.__on_activate)
        row = self.listing.cell_height
        self.view = ScrollView(
            self.listing, bars="v", height=12 * row + 2, unit=(1, row)
        )
        up, home = Button("UP"), Button("HOME")
        up.bind(click=lambda _: self._visit(self.directory.parent))
        home.bind(click=lambda _: self._visit(Path.home()))
        body = Column(Row(up, home, self.location), self.view)
        if multiple:
            body.add_child(Label("DOUBLE-CLICK FILES TO MARK SEVERAL"))
        if self.filename:
            self.filename.bind(
                commit=lambda *_: setattr(self.listing, "selected", None)
            )
            body.add_child(self.filename)
        title = (
            "SAVE AS"
            if self.filename
            else ("IMPORT FILES" if multiple else "OPEN PROJECT")
        )
        self.problem = Label("", visible=False)
        body.add_child(self.problem)
        super().__init__(title, body, width=332, ok="SAVE" if self.filename else "OPEN")
        self._visit(self.directory)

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
                    if p in folders or (p.suffix.lower() == ".pyxres" and p.is_file())
                ),
                key=lambda p: (p not in folders, p.name.casefold()),
            )
        except OSError as err:
            self._problem(str(err))
            return
        if os.name == "nt" and directory == directory.parent:
            from ctypes import windll

            drives = windll.kernel32.GetLogicalDrives()
            roots = [Path(chr(65 + i) + ":/") for i in range(26) if drives & (1 << i)]
            entries[:0] = roots
            folders.update(roots)
        self.directory = directory
        self.location.text = str(directory)
        self.entries = entries
        self.folders = folders
        self.marked.clear()
        self.listing.selected = None
        self.listing.count = len(entries)
        self.view.scroll_to(0, 0)
        self.problem.visible = False
        self.ok_enabled = self.filename is not None

    def _problem(self, message):
        self.problem.text = message
        self.problem.visible = True

    def _paint_row(self, g, index, x, y, w, h, state):
        path = self.entries[index]
        if state.selected or path in self.marked:
            g.rect(x, y, w, h, g.theme.selection)
        if self.multiple and path in self.marked:
            g.text(x + 1, y + 3, "+", g.theme.ink)
        label = path.name or str(path)
        if path in self.folders:
            label += "/"
        font = g.theme.fallback_font
        g.text(
            x + 7,
            y + 1,
            g.theme.fit_text(label, w - 8, middle=True, font=font),
            g.theme.ink,
            font,
        )

    def __on_select(self, _, index):
        if index is None:
            return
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
            if path in self.marked:
                self.marked.remove(path)
            else:
                self.marked.add(path)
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
                paths = [self.directory / resource_name(self.filename.value)]
            except ValueError as err:
                self._problem(str(err))
                return
        elif self.multiple and self.marked:
            paths = [p for p in self.entries if p in self.marked]
        elif selected is not None and selected.is_file():
            paths = [selected]
        else:
            return
        self.picker.directory = self.directory
        self.close()
        if self.filename:
            self.picker.confirm_destination(self.app, paths[0], self.callback)
        else:
            self.callback(paths if self.multiple else paths[0])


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

    def open(self, app, callback, *, multiple=False):
        if sys.platform == "emscripten":
            if not self.pending:
                self._web_open(app, callback, multiple)
        else:
            FileDialog(self, app, callback, multiple=multiple).open(app)

    def save_as(self, app, name, callback):
        if sys.platform != "emscripten":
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

    def confirm_destination(self, app, path, callback):
        if path.is_file() or path.with_suffix(".pyxpal").exists():
            dialog = Dialog(
                "REPLACE EXISTING FILE?",
                Column(
                    PathLabel(path.name),
                    Label("REPLACE THE PROJECT AND ITS COMPANION PALETTE?"),
                ),
                ok="REPLACE",
                width=320,
            )
            dialog.bind(accept=lambda _: callback(path))
            dialog.open(app)
        else:
            callback(path)

    def _project_path(self, app, name):
        for path in list(self.uploads):
            # An unsaved project may still need Save As before Open continues.
            if path != self.opening and path not in app.recent:
                self.uploads.pop(path).cleanup()
        folder = TemporaryDirectory()
        path = Path(folder.name) / name
        self.uploads[path] = folder
        return path

    def _web_open(self, app, callback, multiple):
        import asyncio

        from js import Uint8Array, document
        from pyodide.ffi import JsException, create_proxy

        picker = document.createElement("input")
        picker.type = "file"
        picker.accept = ".pyxres,.pyxpal"
        # A companion palette must be selected in the same browser gesture.
        picker.multiple = True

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
                            or path.suffix.lower() not in (".pyxres", ".pyxpal")
                        ):
                            raise ValueError(
                                "SELECT DISTINCT RESOURCE FILES AND THEIR PALETTES"
                            )
                        path.write_bytes(
                            Uint8Array.new(await file.arrayBuffer()).to_py()
                        )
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
                app.file_error("IMPORT" if multiple else "OPEN", err)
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
