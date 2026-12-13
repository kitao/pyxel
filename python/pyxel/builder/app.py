import sys
from pathlib import Path
from textwrap import wrap

import pyxel
from pyxel import pyxel_binding

from . import project, sample
from .parts.chrome import StatusBar, TopBar
from .parts.icons import ICONS
from .screens import build_screens
from .screens.common import FPS, THEME
from .screens.editing import EditingScreen
from .screens.file_picker import FilePicker
from .ui import Button, Column, Dialog, Label, TextField, Widget
from .ui.input import HostInput

WIDTH, HEIGHT = 480, 360
GRAPHICS = ("image", "tilemap")
AUDIO = ("sound", "music")
TAB_HINTS = {
    "image": "IMAGE: PIXELS OF AN IMAGE",
    "tilemap": "TILEMAP: TILES PLACED FROM AN IMAGE",
    "sound": "SOUND: NOTES OF ONE SOUND",
    "music": "MUSIC: SOUNDS ARRANGED ON CHANNELS",
}
SCREEN_CORNER = (4, 2, 1, 1)  # Pixels cut from each row of the window's corners


class App(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self):
        self.files = FilePicker(Path.cwd())
        pyxel.init(
            WIDTH,
            HEIGHT,
            title=f"Pyxel Builder - {sample.PROJECT}",
            fps=FPS,
            quit_key=pyxel.KEY_NONE,
        )
        self.default_tones = project.tone_values()
        THEME.fallback_font = pyxel.Font(str(sample.ASSETS / "umplus_j10r.bdf"))
        sample.load()
        self.path = None
        self.project_name = sample.PROJECT
        self.original_palette = list(pyxel.DEFAULT_COLORS)
        self.has_palette_file = False
        self.recent = []
        self.dirty = self.tone_dirty = False
        self.save_error = False

        super().__init__(width=WIDTH, height=HEIGHT, theme=THEME)
        self.back_stack = []  # Label, screen, and bank of each return destination
        self.before_import = "image"
        self.current = None
        self.returned_import = None
        self.changes_dialog = None
        self.changes_end_session = False  # Whether changes_dialog asks before an exit
        self._unload_guard = None

        self.top_bar = self.add_child(TopBar(self.tab_groups(), width=WIDTH))
        self.status_bar = self.add_child(StatusBar(self.screen_status))
        self.screens = {}
        self._install_screens(build_screens(self, demo=True))
        self._wire_top_bar()

    def layout(self):
        theme = self.theme
        m = theme.panel_gap
        top_bar = self.top_bar
        top_bar.x = top_bar.y = 0
        top_bar.width, top_bar.height = self.width, top_bar.measure()[1]

        bar = self.status_bar
        bar.width, bar.height = self.width, bar.measure()[1]
        bar.x, bar.y = 0, self.height - bar.height

        y0 = top_bar.height + m
        for screen in self.screens.values():
            screen.x, screen.y = m, y0
            screen.width, screen.height = self.width - 2 * m, bar.y - m - y0

    # Public methods

    def run(self):
        self._state().host = HostInput()
        pyxel_binding._defer_builder_exit(True)
        if sys.platform == "emscripten":
            from js import window
            from pyodide.ffi import create_proxy

            def before_unload(event):
                if (
                    self.dirty
                    or self.tone_dirty
                    or self._pending_field()
                    or self.changes_dialog
                    or self.files.pending == "save"
                ):
                    event.preventDefault()
                    event.returnValue = True

            self._unload_guard = create_proxy(before_unload)
            window.addEventListener("beforeunload", self._unload_guard)
        pyxel.run(self.update, self.draw)

    def switch(self, name):
        if name != self.current:
            pyxel.stop()
            self.returned_import = None
        for key, screen in self.screens.items():
            screen.visible = key == name
        self.current = name
        self._update_history()
        self.top_bar.tabs.value = name if name in GRAPHICS + AUDIO else None

    # Open a source on another screen; Back returns to this place
    def jump(self, name, back_label):
        bank = self.screens[self.current].index.value
        self.back_stack.append((back_label, self.current, bank))
        self.switch(name)
        self._show_back()

    def go_back(self):
        if self.back_stack:
            _, name, bank = self.back_stack.pop()
            self.screens[name].index.value = bank
            self.switch(name)
        self._show_back()

    def go_back_from_import(self, *, imported=False):
        self.switch(self.before_import)
        if imported:
            self.returned_import = self.screens["import"].next_change()
            self._update_history()

    def screen_status(self):
        screen = self.screens.get(self.current)
        if self.save_error:
            return "SAVE FAILED"
        return screen.status() if screen else ""

    # Project files

    def new_project(self):
        self._confirm_changes(lambda: self._replace_project(None))

    def open_project(self, path):
        self._confirm_changes(lambda: self._replace_project(path))

    def choose_project(self):
        self._state().finish_drags()
        self.files.open(self, self.open_project)

    def _replace_project(self, path):
        self._state().cancel_all()
        try:
            with project.open_project(path) as palette:
                screens = build_screens(self)
        except Exception as err:  # noqa: BLE001 - Native loaders raise plain Exception.
            self.file_error("OPEN", err)
            return
        self.path = path
        self.project_name = path.name if path else "untitled.pyxres"
        self.original_palette = palette
        self.has_palette_file = bool(path and path.with_suffix(".pyxpal").is_file())
        self.dirty = self.save_error = False
        self._install_screens(screens)
        self._project_title()
        self._remember_file()

    def _install_screens(self, screens):
        pyxel.stop()
        self._state().cancel_all()
        for old in self.screens.values():
            self.remove_child(old)
        self.screens = screens
        for screen in screens.values():
            screen.visible = False
            self.add_child(screen)
            screen.bind(edited=self.__on_edit)
        self.back_stack.clear()
        self._show_back()
        self.before_import = "image"
        self.current = None
        self.switch("image")
        self.screens["import"].set_destination(self.project_name)

    def _project_title(self):
        mark = "*" if self.dirty else ""
        pyxel.title(f"Pyxel Builder - {self.project_name}{mark}")

    def _remember_file(self):
        if self.path:
            if self.path in self.recent:
                self.recent.remove(self.path)
            self.recent.insert(0, self.path)
            del self.recent[8:]
        self.top_bar.open.items = [
            ("new", "NEW"),
            *((path, path.name) for path in self.recent),
            ("import", "IMPORT..."),
        ]

    def _pending_field(self):
        field = self._state().focus
        if not isinstance(field, TextField) or field.untouched():
            return None
        return None if field in self.screens[self.current].view_fields() else field

    def _confirm_changes(self, action, *, ending=False):
        if self.changes_dialog is not None:
            return
        state = self._state()
        state.finish_drags()
        field = self._pending_field()
        tone_field = field is not None and self.screens["tone"] in field.ancestors()
        session_changes = ending and (self.tone_dirty or tone_field)
        file_changes = self.dirty or (field is not None and not tone_field)
        if not file_changes and not session_changes:
            if field is not None and not field.commit_edit():
                return
            action()
            return
        body = Column()
        if file_changes:
            body.add_child(Label("SAVE CHANGES BEFORE LEAVING THIS PROJECT?"))
        if session_changes:
            body.add_child(Label("TONE EDITS WILL BE LOST WHEN THIS SESSION ENDS."))
        dialog = Dialog(
            "UNSAVED CHANGES", body, ok="SAVE" if file_changes else "LEAVE", width=213
        )

        def discard_first(_):
            dialog.close()
            if field is not None:
                field.cancel_edit()
            action()

        if file_changes:

            def save_first(_):
                if state.commit_focus():
                    self.save(after=action)

            discard = Button("DISCARD", width=THEME.long_width)
            discard.bind(click=discard_first)
            dialog.panel.footer.add_child(discard, index=1)
            dialog.bind(accept=save_first)
        else:
            dialog.bind(accept=discard_first)
        dialog.bind(close=lambda _: setattr(self, "changes_dialog", None))
        self.changes_dialog, self.changes_end_session = dialog, ending
        dialog.open(self, preserve_edit=True)
        if not file_changes:
            state.set_focus(dialog.cancel_button)

    def save(self, *, save_as=False, after=None):
        self._state().finish_drags()
        if save_as or self.path is None:
            self.files.save_as(
                self, self.project_name, lambda path: self._save_to(path, after)
            )
        else:
            self._save_to(self.path, after)

    def _save_to(self, path, after):
        palette = self.screens["palette"]
        try:
            project.save_project(
                path,
                palette.colors,
                self.original_palette,
                with_palette=self.has_palette_file,
            )
        except Exception as err:  # noqa: BLE001 - Native savers raise plain Exception.
            self.save_error = True
            self.file_error("SAVE", err)
            return
        self.path, self.project_name = path, path.name
        self.has_palette_file = path.with_suffix(".pyxpal").exists()
        self.dirty = self.save_error = False
        for screen in self.screens.values():
            screen.mark_saved()
        self._project_title()
        self._remember_file()
        self.screens["import"].set_destination(self.project_name)
        palette.originals = palette.colors.copy()
        palette.select(palette.color)
        message = (
            "DOWNLOAD STARTED: " if sys.platform == "emscripten" else "SAVED "
        ) + path.name
        if self.tone_dirty:
            message += " (TONE SETTINGS ARE SESSION ONLY)"
        self.show_message(message)
        if after:
            after()

    def file_error(self, operation, error):
        lines = wrap(str(error), 64) or ["UNKNOWN ERROR"]
        dialog = Dialog(
            f"{operation} FAILED",
            Column(*(Label(line) for line in lines[:8])),
            ok="CLOSE",
        )
        dialog.cancel_button.visible = False
        dialog.open(self)

    # Helpers

    def tab_groups(self):
        return [
            [(name, ICONS["tab_" + name], TAB_HINTS[name]) for name in group]
            for group in (GRAPHICS, AUDIO)
        ]

    def _show_back(self):
        back = self.top_bar.back
        back.visible = bool(self.back_stack)
        if self.back_stack:
            back.text = self.back_stack[-1][0]
            back.hint = f"BACK TO {self.back_stack[-1][0]}"

    def step_history(self, redo):
        self._state().finish_drags()
        screen = self._history_screen(redo)
        if redo:
            screen.redo()
        else:
            screen.undo()

    # The screen that takes shortcuts now, or None while text is being entered
    def _shortcut_screen(self):
        screen = self.screens[self.current]
        if isinstance(screen, EditingScreen) and not isinstance(
            self._state().focus, TextField
        ):
            return screen
        return None

    def _history_screen(self, redo):
        importer = self.screens["import"]
        if (
            self.returned_import is not None
            and importer.next_change(redo) is self.returned_import
        ):
            return importer
        return self.screens[self.current]

    def _update_history(self):
        self.top_bar.undo.enabled = self._history_screen(False).can_undo
        self.top_bar.redo.enabled = self._history_screen(True).can_redo

    def _wire_top_bar(self):
        top_bar = self.top_bar
        self._remember_file()
        top_bar.open.bind(click=lambda _: self.choose_project())
        top_bar.open.bind(select=self.__on_open_select)
        top_bar.save.items = [("saveas", "SAVE AS...")]
        top_bar.save.bind(click=lambda _: self.save())
        top_bar.save.bind(select=lambda *_: self.save(save_as=True))
        top_bar.undo.bind(click=lambda _: self.step_history(False))
        top_bar.redo.bind(click=lambda _: self.step_history(True))
        top_bar.tabs.bind(value=self.__on_tabs_value_change)
        top_bar.back.bind(click=lambda _: self.go_back())

    # Event handlers

    def __on_edit(self, screen, _target):
        if screen is not self.screens["import"]:
            self.returned_import = None
        if screen is self.screens["tone"]:
            self.tone_dirty = project.tone_values() != self.default_tones
        else:
            self.dirty = any(
                s.modified for name, s in self.screens.items() if name != "tone"
            )
        self._project_title()
        self._update_history()

    def __on_tabs_value_change(self, _, name):
        if name is not None and name != self.current:
            self.back_stack.clear()
            self._show_back()
            self.switch(name)

    def __on_open_select(self, _, value):
        if value == "import":
            if self.current != "import":
                self.before_import = self.current
            self.switch("import")
        elif value == "new":
            self.new_project()
        else:
            self.open_project(value)

    def on_close_request(self, e):
        return self._request_exit(pyxel.quit)

    def on_restart_request(self, e):
        return self._request_exit(pyxel.reset)

    def _request_exit(self, action):
        scope = self._state().scope
        asking_to_end = scope is self.changes_dialog and self.changes_end_session
        if self.files.pending or (isinstance(scope, Dialog) and not asking_to_end):
            self.show_message("FINISH OR CANCEL THE DIALOG FIRST")
        else:
            self._confirm_changes(lambda: self._leave(action), ending=True)
        return True

    def _leave(self, action):
        if self._unload_guard is not None:
            from js import window

            window.removeEventListener("beforeunload", self._unload_guard)
            self._unload_guard.destroy()
            self._unload_guard = None
        action()

    def on_file_drop(self, e):
        if self.screens["import"].add_files(e.data):
            if self.current != "import":
                self.before_import = self.current
            self.switch("import")
        return True

    def on_key_preview(self, e):
        screen = self._shortcut_screen()
        return screen is not None and screen.takes_key(e) and screen.shortcut(e)

    def on_key_up(self, e):
        screen = self.screens[self.current]
        if isinstance(screen, EditingScreen):
            screen.release_key(e)
        return False

    on_key_cancel = on_key_up

    def on_key_down(self, e):
        screen = self._shortcut_screen()
        if screen is not None:
            if e.control and not e.alt and e.key in (pyxel.KEY_Z, pyxel.KEY_Y):
                self.step_history(e.key == pyxel.KEY_Y or e.shift)
                return True
            if screen.shortcut(e):
                return True
        if e.control and e.key in (pyxel.KEY_N, pyxel.KEY_O, pyxel.KEY_S):
            if e.repeat or not self._state().commit_focus():
                return True
            if e.key == pyxel.KEY_N:
                self.new_project()
            elif e.key == pyxel.KEY_O:
                self.choose_project()
            else:
                self.save(save_as=e.shift)
            return True

        if e.alt and e.key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT):
            order = GRAPHICS + AUDIO
            here = self.before_import if self.current == "import" else self.current
            k = order.index(here) if here in order else 0
            step = 1 if e.key == pyxel.KEY_RIGHT else -1
            self.top_bar.tabs.value = order[(k + step) % len(order)]
            return True
        return False

    # Drawing

    def on_draw(self, g):
        g.cls(self.theme.desktop)

    def on_draw_over(self, g):
        for j, k in enumerate(SCREEN_CORNER):
            for x0, x1 in ((0, k), (self.width - k, self.width)):
                for y in (j, self.height - 1 - j):
                    g.line(x0, y, x1 - 1, y, 0)
