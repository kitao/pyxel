import sys
from pathlib import Path
from textwrap import wrap

import pyxel
from pyxel import pyxel_binding

from . import project, sample
from .colors import control_theme
from .parts.chrome import StatusBar, TopBar
from .parts.icons import ICONS
from .screens import build_screens
from .screens.common import FPS, THEME
from .screens.editing import BankScreen, EditingScreen
from .screens.file_picker import (
    ASSET_TYPES,
    FilePicker,
    file_labels,
    file_lines,
    fit_file_labels,
)
from .screens.placement import place_asset
from .ui import Button, Column, Dialog, Label, TextField, Widget
from .ui.controls import ACTIVATE_KEYS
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

    def __init__(self, path=None):
        self.files = FilePicker(path.parent if path else Path.cwd())
        self.project_name = path.name if path else sample.PROJECT
        pyxel.init(
            WIDTH,
            HEIGHT,
            title=f"Pyxel Builder - {self.project_name}",
            fps=FPS,
            quit_key=pyxel.KEY_NONE,
        )
        THEME.fallback_font = pyxel.Font(str(sample.ASSETS / "umplus_j10r.bdf"))
        self.path = None
        self.recent = []
        self.dirty = False
        self.save_error = False

        super().__init__(width=WIDTH, height=HEIGHT, theme=THEME)
        self.back_stack = []  # Label, screen, and bank of each return destination
        self.before_import = "image"
        self.current = None
        self.changes_dialog = None
        self.changes_end_session = False  # Whether changes_dialog asks before an exit
        self._unload_guard = None

        self.top_bar = self.add_child(TopBar(self.tab_groups(), width=WIDTH))
        self.top_bar.save.hint = self.save_hint
        self.status_bar = self.add_child(StatusBar(self.screen_status))
        self.screens = {}
        if path is not None:
            sample.load_sources()
            try:
                self._load_project(path, create=True)
            except (ValueError, OSError) as err:
                raise SystemExit(f"Cannot open '{path}': {err}") from err
        else:
            sample.load()
            self.project = project.Project()
            self._install_screens(
                build_screens(self, demo=True, artwork=self.project.colors)
            )
        self._wire_top_bar()

    def layout(self):
        top_bar = self.top_bar
        top_bar.x = top_bar.y = 0
        top_bar.width, top_bar.height = self.width, top_bar.measure()[1]

        bar = self.status_bar
        bar.width, bar.height = self.width, bar.measure()[1]
        bar.x, bar.y = 0, self.height - bar.height

        for screen in self.screens.values():
            screen.x, screen.y, screen.width, screen.height = self.dialog_area()

    def dialog_area(self):
        m = self.theme.panel_gap
        y = self.top_bar.height + m
        return m, y, self.width - 2 * m, self.status_bar.y - m - y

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
                    or self.screens["tilemap"].flags.layers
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
            state = self._state()
            state.finish_drags()
            state.cancel_keys()
            # Import is a temporary detour, like opening a file dialog.
            if name not in ("sound", "import"):
                self.screens["music"].cancel_pending()
                self.screens["sound"].song = None
            if name == "image" and not self.back_stack:
                self.screens["tilemap"].link_source(None)
            pyxel.stop()
        for key, screen in self.screens.items():
            screen.visible = key == name
        self.current = name
        if name == "music":
            self.screens[name].refresh_arrangement()
        self._update_history()
        self._show_back()
        self.top_bar.tabs.value = name if name in GRAPHICS + AUDIO else None

    # Open a source on another screen; Back returns to this place
    def jump(self, name, back_label):
        bank = self.screens[self.current].index.value
        self.back_stack.append((back_label, self.current, bank))
        self.switch(name)

    def update_back_label(self, label):
        if self.back_stack:
            _, name, bank = self.back_stack[-1]
            self.back_stack[-1] = label, name, bank
            self._show_back()

    def go_back(self):
        if self.back_stack:
            _, name, bank = self.back_stack.pop()
            self.screens[name].index.value = bank
            self.switch(name)

    def go_back_from_import(self, *, imported=False):
        self.switch(self.before_import)
        if imported:
            # Import starts a new branch in the editor it returns to.
            self.screens[self.current].clear_redo()
            self._update_history()

    def screen_status(self):
        modal = self._state().modal
        if isinstance(modal, Dialog):
            return f"PROJECT {self.project_name}"
        screen = self.screens.get(self.current)
        status = screen.status() if screen else ""
        return f"SAVE FAILED   {status}" if self.save_error else status

    # Project files

    def new_project(self):
        self._confirm_changes(lambda: self._replace_project(None))

    def open_project(self, path):
        self._confirm_changes(lambda: self._replace_project(path))

    def choose_project(self):
        self._state().finish_drags()
        self.files.open(self, self.open_project)

    def choose_asset(self, path=None):
        if path is None:
            self.files.open(self, self.choose_asset, asset=True)
        else:
            place_asset(self, path)

    def _replace_project(self, path):
        self._state().cancel_all()
        try:
            self._load_project(path)
        except Exception as err:  # noqa: BLE001 - Native loaders raise plain Exception.
            self.file_error("OPEN", err)
            return
        self._remember_file()

    def _load_project(self, path, *, create=False):
        with project.open_project(path, create=create) as opened:
            screens = build_screens(self, artwork=opened.colors)
        self.path = path
        self.project_name = path.name if path else "untitled.pyxres"
        self.project = opened
        self.show_message("")
        self.dirty = self.save_error = False
        self._install_screens(screens)
        self._project_title()

    def _install_screens(self, screens):
        pyxel.stop()
        self._state().cancel_all()
        for name, old in self.screens.items():
            if isinstance(old, BankScreen):
                screens[name].inherit_clipboards(old)
            self.remove_child(old)
        self.screens = screens
        self.theme = control_theme(THEME)
        for screen in screens.values():
            screen.visible = False
            self.add_child(screen)
            screen.bind(edited=self.__on_edit)
        self.back_stack.clear()
        self.before_import = "image"
        self.current = None
        self.switch("image")
        self.screens["import"].set_destination(self.project_name)

    def save_hint(self):
        state = "UNSAVED. " if self.dirty else ""
        return f"{state}SAVE (CTRL+S)  {self._file_label()}"

    def _file_label(self):
        if not self.path or sys.platform == "emscripten":
            return self.project_name
        paths = sorted(
            {self.path, *(p for p in self.recent if p.name == self.path.name)}
        )
        if len(paths) == 1:
            return self.theme.fit_text(str(self.path), 244, middle=True)
        labels = fit_file_labels(file_labels(paths), self.theme, 244)
        return labels[paths.index(self.path)]

    def _project_title(self):
        self.top_bar.unsaved = self.dirty
        mark = "*" if self.dirty else ""
        pyxel.title(f"Pyxel Builder - {self.project_name}{mark}")

    def _remember_file(self):
        if self.path and self.project.saved_resource is not None:
            if sys.platform != "emscripten":
                self.files.directory = self.path.parent
            if self.path in self.recent:
                self.recent.remove(self.path)
            self.recent.insert(0, self.path)
            del self.recent[8:]

        labels = fit_file_labels(file_labels(self.recent), THEME, 432)
        self.top_bar.open.items = [
            ("new", "NEW"),
            *zip(self.recent, labels),
            ("import", "IMPORT RESOURCES..."),
            ("asset", "IMPORT IMAGE OR TILEMAP..."),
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
        file_changes = self.dirty or field is not None
        has_flags = bool(self.screens["tilemap"].flags.layers)
        if not file_changes and not has_flags:
            action()
            return
        body = Column()
        if file_changes:
            body.add_child(Label("SAVE CHANGES BEFORE LEAVING THIS PROJECT?"))
        if has_flags:
            body.add_child(Label("TEMPORARY CELL FLAGS WILL BE LOST."))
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
        try:
            with self.screens["music"].saved_arrangement():
                project.save_project(path, self.project, current=self.path)
        except project.ResourceChangedError as err:
            self.save_error = True
            self.files.save_copy(
                self, err.path, lambda target: self._save_to(target, after)
            )
            return
        except Exception as err:  # noqa: BLE001 - Native savers raise plain Exception.
            self.save_error = True
            self.file_error("SAVE", err)
            return
        self.path, self.project_name = path, path.name
        self.dirty = self.save_error = False
        for screen in self.screens.values():
            screen.mark_saved()
        self._project_title()
        self._remember_file()
        self.screens["import"].set_destination(self.project_name)
        message = "DOWNLOAD STARTED: " if sys.platform == "emscripten" else "SAVED "
        excluded = []
        if self.screens["music"].pending:
            excluded.append("DRAFT CLIP")
        if self.screens["tilemap"].flags.layers:
            excluded.append("CELL FLAGS")
        if excluded:
            message += f"({', '.join(excluded)} NOT SAVED) "
        message += self._file_label()
        self.show_message(message, until_input=True)
        if after:
            after()

    def file_error(self, operation, error):
        lines = [
            line
            for chunk in wrap(str(error), 64)
            for line in file_lines(chunk, 320, self.theme.text_width)
        ] or ["UNKNOWN ERROR"]
        if len(lines) > 8:
            lines = [*lines[:4], "...", *lines[-3:]]
        dialog = Dialog(
            f"{operation} FAILED",
            Column(*(Label(line) for line in lines)),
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
        back.visible = self.current != "import" and bool(self.back_stack)
        if self.current != "sound" or not back.visible:
            self.top_bar.clips.visible = False
        if self.back_stack:
            back.text = self.back_stack[-1][0]
            back.hint = f"BACK TO {back.text} (ESC CLEARS SELECTION FIRST)"

    def step_history(self, redo):
        self._state().finish_drags()
        if self.current == "sound" and self.screens["music"].pending:
            if not redo:
                self.go_back()
                self.show_message("CANCELLED SOUND EDIT", until_input=True)
            return
        screen = self._history_screen(redo)
        if screen.next_change(redo) is None:
            if hint := screen.history_hint(redo):
                self.show_message(hint, until_input=True)
            return
        self._open_history(screen, redo)
        label = screen.history_label(redo)
        if redo:
            screen.redo()
        else:
            screen.undo()
        if label:
            self.show_message(f"{'REDO' if redo else 'UNDO'} {label}", until_input=True)

    # A linked screen's change can be out of sight here. Open the place that
    # shows it before Undo or Redo.
    def _open_history(self, screen, redo):
        here = self.screens[self.current]
        if screen is here:
            return
        name, slots = screen.history_place(redo)
        if name == self.current or not here.shown_slots().isdisjoint(slots):
            return
        if self.back_stack and self.back_stack[-1][1] == name:
            self.go_back()
        else:
            self.jump(name, f"{here.bank_name} {here.index.value}")
        self.screens[name].show_slot(slots)

    # The screen that takes shortcuts now, or None while text is being entered
    def _shortcut_screen(self):
        screen = self.screens[self.current]
        focus = self._state().focus
        if isinstance(screen, EditingScreen) and not (focus and focus.text_input):
            return screen
        return None

    def _history_screen(self, redo):
        return self.screens[self.current].history_screen(redo)

    def _update_history(self):
        for redo, button in enumerate((self.top_bar.undo, self.top_bar.redo)):
            screen = self._history_screen(redo)
            button.disabled_hint = screen.history_hint(redo)
            if self.current == "sound" and self.screens["music"].pending:
                button.enabled = not redo
                button.hint = "REDO" if redo else "CANCEL UNCHANGED SOUND (CTRL+Z)"
                continue
            button.enabled = screen.can_redo if redo else screen.can_undo
            action, key = ("REDO", "Y") if redo else ("UNDO", "Z")
            if button.enabled and isinstance(screen, BankScreen):
                label = screen.history_label(redo)
            else:
                label = next(k for k, v in self.screens.items() if v is screen).upper()
            button.hint = f"{action} {label} (CTRL+{key}), HOLD TO REPEAT"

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
        top_bar.previous.bind(click=lambda _: self.screens["music"].step_sound(-1))
        top_bar.next.bind(click=lambda _: self.screens["music"].step_sound(1))

    # Event handlers

    def on_update(self):
        bar = self.top_bar
        for tab in bar.tabs.tabs:
            if tab.tab_name in AUDIO:
                screen = self.screens[tab.tab_name]
                tab.icon_lift = int(screen.playing and screen.on_beat)
        if self.current != "sound" or not bar.back.visible:
            return
        sound, music = self.screens["sound"], self.screens["music"]
        if not sound.song_matches():
            bar.clips.visible = False
            return
        _, ch, k, _ = sound.song
        clips = music.clips(ch)
        bar.clips.visible = len(clips) > 1
        for button, index, edge in (
            (bar.previous, k - 1, "FIRST"),
            (bar.next, k + 1, "LAST"),
        ):
            button.enabled = not music.pending and 0 <= index < len(clips)
            if music.pending:
                button.disabled_hint = "EDIT THE SOUND OR GO BACK TO CANCEL"
            elif not button.enabled:
                button.disabled_hint = f"{edge} CLIP IN THIS CHANNEL"
            else:
                button.hint = (
                    f"OPEN CLIP {index} ON CH{ch}  SOUND {clips[index][0]:02d}"
                )

    def __on_edit(self, *_):
        self.dirty = any(s.modified for s in self.screens.values())
        self._project_title()
        self._update_history()

    def __on_tabs_value_change(self, _, name):
        if name is not None and name != self.current:
            if self.current == "import" and name == self.before_import:
                self.go_back_from_import()
            else:
                self.back_stack.clear()
                self.switch(name)

    def __on_open_select(self, _, value):
        if value == "import":
            if self.current != "import":
                self.before_import = self.current
            self.switch("import")
        elif value == "asset":
            self.choose_asset()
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
        if self._state().scope is not self:
            return True
        paths = [Path(name) for name in e.data]
        if any(path.suffix.lower() in ASSET_TYPES for path in paths):
            if len(paths) != 1:
                self.show_message("PLACE ONE IMAGE OR TILEMAP AT A TIME")
                return True
            place_asset(self, paths[0], (e.screen_x, e.screen_y))
        elif self.screens["import"].add_files(paths):
            if self.current != "import":
                self.before_import = self.current
            self.switch("import")
        return True

    def on_key_preview(self, e):
        if e.alt and e.key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT):
            return self.on_key_down(e)
        screen = self._shortcut_screen()
        if screen is None:
            return False
        # Only plain Space and Enter on a visible keyboard focus activate
        # a control. A previous Tab stop must never hijack an editor command.
        if e.key in ACTIVATE_KEYS and (
            not self._state().keyboard or e.shift or e.control or e.alt
        ):
            screen.shortcut(e)
            return True
        return screen.takes_key(e) and screen.shortcut(e)

    def on_key_up(self, e):
        screen = self.screens[self.current]
        if isinstance(screen, EditingScreen):
            screen.release_key(e)
        return False

    on_key_cancel = on_key_up

    def on_key_down(self, e):
        if e.alt and e.key in (pyxel.KEY_LEFT, pyxel.KEY_RIGHT):
            if e.repeat or not self._state().commit_focus():
                return True
            order = GRAPHICS + AUDIO
            here = self.before_import if self.current == "import" else self.current
            k = order.index(here) if here in order else 0
            step = 1 if e.key == pyxel.KEY_RIGHT else -1
            self.top_bar.tabs.value = order[(k + step) % len(order)]
            return True

        screen = self._shortcut_screen()
        if screen is not None:
            if e.key == pyxel.KEY_ESCAPE and not (e.alt or e.control):
                if e.repeat:
                    return True
                if self._state().pointers:
                    self._state().cancel_all()
                    return True
                if self.current == "import":
                    self.go_back_from_import()
                    return True
                if screen.deselect():
                    if self.back_stack:
                        self.show_message(
                            f"SELECTION CLEARED. ESC TO RETURN TO {self.top_bar.back.text}",
                            until_input=True,
                        )
                    return True
                if self.back_stack:
                    self.go_back()
                    return True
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

        return False

    # Drawing

    def on_draw(self, g):
        g.cls(self.theme.desktop)

    def on_draw_modal(self, g):
        # The status bar still gives hints for the active dialog.
        g.dither(0.5)
        g.rect(0, 0, self.width, self.status_bar.y, self.theme.secondary)
        g.dither(1)
        self._draw_corners(g)

    def on_draw_over(self, g):
        self._draw_corners(g)

    def _draw_corners(self, g):
        for j, k in enumerate(SCREEN_CORNER):
            for x0, x1 in ((0, k), (self.width - k, self.width)):
                for y in (j, self.height - 1 - j):
                    g.line(x0, y, x1 - 1, y, 0)
