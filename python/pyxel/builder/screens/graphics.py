import pyxel

from ..canvas import Stroke, region, union
from ..parts.chrome import edit_actions
from ..ui import Gap
from .editing import EditingScreen


# Image and Tilemap share the editing gestures and history. Each screen
# supplies its own resource, brush and painter.
class GraphicsScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, index, view, **kw):
        super().__init__(app, **kw)
        self.index = index
        self.view = view
        self._stroke = None
        self._clipboard = None

        self.view.bind(
            stroke_begin=self.__on_stroke_begin,
            stroke_move=self.__on_stroke_move,
            stroke_end=self.__on_stroke_end,
            stroke_cancel=self.__on_stroke_cancel,
        )
        self.index.bind(value=self.__on_bank_change)
        self.bind(visible=self.__on_visible_change)

    # Public methods

    @property
    def picture(self):
        return self._stroke.preview if self._stroke else self.resource

    def edit_footer(self, lead=()):
        items, self.actions = edit_actions()
        for name, button in self.actions.items():
            button.bind(click=lambda _, name=name: self.edit_selection(name))
        self.view.bind(selection=lambda *_: self._update_actions())
        self._update_actions()
        return [*lead, *([Gap()] if lead else []), *items]

    def view_fields(self):
        return (self.index,)

    def shortcut(self, e):
        if e.alt:
            return False
        if e.key == pyxel.KEY_ESCAPE:
            if not self.view.cancel_drag():
                self.view.selection = None
            return True
        if e.control:
            if e.key == pyxel.KEY_A:
                self.view.finish_drag()
                self.view.selection = (0, 0, *self.view.source_size())
                return True
            actions = {pyxel.KEY_C: "copy", pyxel.KEY_X: "cut", pyxel.KEY_V: "paste"}
        else:
            tools = {
                pyxel.KEY_S: "select",
                pyxel.KEY_P: "pencil",
                pyxel.KEY_R: "rect" if e.shift else "rectb",
                pyxel.KEY_C: "circ" if e.shift else "circb",
                pyxel.KEY_B: "bucket",
                pyxel.KEY_I: "pick",
            }
            if e.key in tools:
                self.view.tool = tools[e.key]
                return True
            actions = {
                pyxel.KEY_H: "fliph",
                pyxel.KEY_V: "flipv",
                pyxel.KEY_T: "rotate",
            }
        if e.key in actions:
            self.edit_selection(actions[e.key])
            return True
        return super().shortcut(e)

    # Helpers

    def _update_actions(self):
        for name in ("copy", "cut", "fliph", "flipv", "rotate"):
            self.actions[name].enabled = self.view.selection is not None
        self.actions["paste"].enabled = self._clipboard is not None

    # Event handlers

    def __on_stroke_cancel(self, _):
        self._stroke = None

    def __on_visible_change(self, _, visible):
        if not visible:
            self.view.cancel_drag()

    def __on_bank_change(self, *_):
        self.view.cancel_drag()
        self.view.selection = None
        self.view.hover_unit = None

    def __on_stroke_begin(self, _, tool, unit, constrain=False):
        self._stroke = Stroke(
            self.resource, tool, unit, self.brush, constrain=constrain
        )

    def __on_stroke_move(self, _, unit):
        self._stroke.move(unit)

    def __on_stroke_end(self, _):
        stroke, self._stroke = self._stroke, None
        x, y, w, h = stroke.area
        self._apply(x, y, region(stroke.preview, x, y, w, h), self.view.selection)

    # Edit history

    def _apply(self, x, y, after, selection):
        w, h = after.width, after.height
        before = region(self.resource, x, y, w, h)
        old_selection = self.view.selection
        if bytes(before.data_ptr()) == bytes(after.data_ptr()):
            self.view.selection = selection
            return
        self.apply_edit(
            (self.index.value, x, y, w, h), (before, old_selection), (after, selection)
        )

    def cancel_gesture(self):
        self.view.cancel_drag()

    def restore_edit(self, target, state):
        bank, x, y, w, h = target
        patch, selection = state
        self.index.value = bank
        self.resource.blt(x, y, patch, 0, 0, w, h)
        self.view.selection = selection
        self.view.reveal_units(x, y, w, h)

    # Selection editing

    def edit_selection(self, action):
        self.view.finish_drag()
        selection = self.view.selection
        if action == "paste":
            if self._clipboard is not None:
                self._paste()
            return
        if selection is None:
            return
        x, y, w, h = selection
        original = region(self.resource, x, y, w, h)
        if action in ("copy", "cut"):
            self._clipboard = original
            self._update_actions()
            if action == "cut":
                empty = region(self.resource, x, y, w, h)
                empty.cls(self.empty_cell)
                self._apply(x, y, empty, selection)
        elif action in ("fliph", "flipv"):
            patch = region(original, 0, 0, w, h)
            patch.blt(
                0,
                0,
                original,
                0,
                0,
                -w if action == "fliph" else w,
                -h if action == "flipv" else h,
            )
            self._apply(x, y, patch, selection)
        elif action == "rotate":
            self._rotate(original, selection)

    def _paste(self):
        source = self._clipboard
        if self.view.selection:
            x, y = self.view.selection[:2]
        elif self.view.hover_unit:
            x, y = self.view.hover_unit
        else:
            view = self.view.view
            x, y = view.scroll_x // self.view.unit, view.scroll_y // self.view.unit
        x, y = min(x, self.resource.width - 1), min(y, self.resource.height - 1)
        w = min(source.width, self.resource.width - x)
        h = min(source.height, self.resource.height - y)
        self._apply(x, y, region(source, 0, 0, w, h), (x, y, w, h))

    def _rotate(self, original, selection):
        x, y, w, h = selection
        rw = min(h, self.resource.width - x)
        rh = min(w, self.resource.height - y)
        rotated = (x, y, rw, rh)
        patch = region(self.resource, *union(selection, rotated))
        patch.rect(0, 0, w, h, self.empty_cell)
        # A clockwise row is one source column read upwards. Copy tile
        # coordinate pairs together, just as an image copies whole pixels.
        cell = "I" if isinstance(original, pyxel.Tilemap) else "B"
        src = memoryview(original.data_ptr()).cast("B").cast(cell)
        dst = memoryview(patch.data_ptr()).cast("B").cast(cell)
        for j in range(rh):
            offset = j * patch.width
            dst[offset : offset + rw] = src[j::w][::-1][:rw]
        self._apply(x, y, patch, rotated)
