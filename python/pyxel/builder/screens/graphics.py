import pyxel

from ..canvas import SelectionMove, Stroke, region, union
from ..parts.chrome import edit_actions
from ..resources import artwork_bounds, is_blank
from ..ui import Button, Dialog, Fill, Gap, Label
from ..ui.widget import inside, intersect
from .editing import CLIPBOARD_KEYS, BankScreen

DIRECTIONS = {
    pyxel.KEY_LEFT: (-1, 0),
    pyxel.KEY_RIGHT: (1, 0),
    pyxel.KEY_UP: (0, -1),
    pyxel.KEY_DOWN: (0, 1),
}


# Image and Tilemap share the editing gestures and history. Each screen
# supplies its own resource, brush and painter.
class GraphicsScreen(BankScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    flags = None

    def __init__(self, app, index, view, **kw):
        super().__init__(app, **kw)
        self.index = index
        self.view = view
        self._stroke = None
        self._move = None
        self._move_key = None
        self.view.can_move_selection = self.can_move_selection
        self.view.preview_selection = self.preview_selection
        self._clipboard_source = self._bank_source = None
        self._copied_flags = None
        self._copied_flags_only = False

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
        if self._move:
            return self._move.preview or self.resource
        if self._stroke and not self._flag_pen:
            return self._stroke.preview
        return self.resource

    def preview_selection(self):
        paste = self.actions["paste"]
        if paste.enabled and (paste.hovered or paste.pressed):
            return self._paste_bounds() or self.active_selection()
        return self.active_selection()

    @property
    def overview_source(self):
        # The two whole-area previews are fixed until release or cancellation.
        if self._stroke and self._stroke.tool in ("bucket", "replace"):
            return self._stroke.preview
        return self.resource

    # A selection or a preview is something to look at in an empty bank too.
    def is_untouched(self):
        flags = self.flags and self.flags.visible
        return not flags and not self.preview_selection() and is_blank(self.picture)

    def active_selection(self):
        # A stroke started outside a selection releases it on commit.
        # Keep the original selection available for cancellation and undo.
        return self._stroke.clip if self._stroke else self.view.selection

    def selection_label(self):
        return "SELECTION" if self.view.selection_visible else "OFFSCREEN"

    def edit_footer(self, label, source, *, ink=None, action=None):
        items, self.actions = edit_actions()
        self.tool_label = label
        self.deselect_button = Button("DESELECT", hint="CLEAR SELECTION (ESC)")
        self.deselect_button.bind(click=lambda _: self.deselect())
        self.actions["paste"].hint = self.paste_hint
        for name, button in self.actions.items():
            button.bind(click=lambda _, name=name: self.edit_selection(name))
        self.view.bind(selection=lambda *_: self._update_actions())
        self._update_actions()
        return [
            *items,
            *([Gap(), ink] if ink else []),
            Fill(),
            label,
            *([action] if action else []),
            self.deselect_button,
            source,
        ]

    def view_fields(self):
        return (self.index,)

    def reveal_artwork(self):
        source = self.resource
        view, unit = self.view.view, self.view.unit
        left, top, right, bottom = artwork_bounds(source, source.data_ptr())
        if not right:
            return
        width, height = (right - left) * unit, (bottom - top) * unit
        if width > view.view_width or height > view.view_height:
            # For a large sheet keep the visible artwork, or find its first mark.
            x, y, w, h = self.view.visible_units()
            if w > 0 and h > 0 and any(bytes(region(source, x, y, w, h).data_ptr())):
                return
            first = next(
                x for x in range(left, right) if source.pget(x, top) != self.empty_cell
            )
            self.view.center_on(first + 0.5, top + 0.5)
            return
        if not (
            view.scroll_x <= left * unit
            and right * unit <= view.scroll_x + view.view_width
            and view.scroll_y <= top * unit
            and bottom * unit <= view.scroll_y + view.view_height
        ):
            self.view.center_on((left + right) / 2, (top + bottom) / 2)

    def deselect(self):
        self.view.finish_drag()
        if self.view.selection is None:
            return False
        self.view.selection = None
        return True

    def shortcut(self, e):
        if super().shortcut(e):
            return True
        if e.alt:
            return False
        if e.repeat and e.key not in DIRECTIONS:
            return False
        if not e.control and not e.shift and e.key in DIRECTIONS:
            dx, dy = DIRECTIONS[e.key]
            view = self.view.view
            step = 8 * self.view.zoom
            view.scroll_to(view.scroll_x + dx * step, view.scroll_y + dy * step)
            return True
        if e.control:
            if e.key == pyxel.KEY_A and not e.shift:
                self.view.finish_drag()
                self.view.selection = (0, 0, *self.view.source_size())
                return True
            actions = CLIPBOARD_KEYS
        else:
            tools = {
                pyxel.KEY_S: "select",
                pyxel.KEY_P: "pencil",
                pyxel.KEY_L: "line",
                pyxel.KEY_R: "rect" if e.shift else "rectb",
                pyxel.KEY_C: "circ" if e.shift else "circb",
                pyxel.KEY_B: "replace" if e.shift else "bucket",
                pyxel.KEY_I: "pick",
            }
            if e.key in tools:
                self.view.tool = tools[e.key]
                return True
            actions = {
                pyxel.KEY_DELETE: "delete",
                pyxel.KEY_BACKSPACE: "delete",
                pyxel.KEY_H: "fliph",
                pyxel.KEY_V: "flipv",
                pyxel.KEY_T: "rotate",
            }
        if e.key in actions:
            self.edit_selection(actions[e.key])
            return True
        return False

    # Helpers

    def _update_actions(self):
        self._move_key = None
        selection = self.active_selection()
        selected = selection is not None
        self.deselect_button.visible = selected
        self.tool_label.visible = not self.deselect_button.visible
        for name in ("copy", "cut", "delete"):
            self.actions[name].enabled = selected
        w, h = selection[2:] if selection else (0, 0)
        self.actions["fliph"].enabled = w > 1
        self.actions["flipv"].enabled = h > 1
        self.actions["rotate"].enabled = w > 1 or h > 1
        paste = self.actions["paste"]
        hidden = self._copied_flags_only and not self.flags.visible
        paste.enabled = self._clipboard is not None and not hidden
        paste.disabled_hint = self.paste_hint() if hidden else ""

    def can_move_selection(self):
        area = self.view.selection
        # Empty space starts a new selection. Do not let dragging it erase
        # artwork, or rescan a large selection on every cursor update.
        key = self.index.value, area, bool(self.flags and self.flags.visible)
        if self._move_key != key:
            self._move_key = key
            self._has_picture = any(bytes(region(self.resource, *area).data_ptr()))
            self._movable = self._has_picture
            if not self._movable and self.flags and self.flags.visible:
                self._movable = any(bytes(self.flags.read(area).data_ptr()))
        return self._movable

    def _finish_move(self, *, commit):
        move, self._move = self._move, None
        self.view.selection = move.original
        if move.flags:
            self.flags.preview = None
            self.flags.invalidate()
        if not commit or move.selection == move.original:
            return
        flags = region(move.flags, *move.area) if move.flags else None
        patch = region(move.preview, *move.area) if move.preview else None
        self._apply(*move.area[:2], patch, move.selection, flags=flags)

    # Event handlers

    def __on_stroke_cancel(self, _):
        if self._move:
            self._finish_move(commit=False)
            return
        stroke, self._stroke = self._stroke, None
        if stroke and stroke.tool in ("bucket", "replace"):
            self.overview.update_picture(stroke.area)
        self._update_actions()
        if self.flags:
            self.flags.end_preview(commit=False)

    def __on_visible_change(self, _, visible):
        if not visible:
            self.view.cancel_drag()

    def __on_bank_change(self, *_):
        self.view.cancel_drag()
        self.view.selection = None
        view = self.view.view
        unit = self.view.unit
        previous = self.switch_position(
            (self.view.zoom, view.scroll_x / unit, view.scroll_y / unit)
        )
        if previous is not None:
            zoom, x, y = previous
            self.view.zoom = zoom
            view.scroll_to(x * self.view.unit, y * self.view.unit)

    def __on_stroke_begin(self, _, tool, unit, shift=False):
        if tool == "move":
            self._move = SelectionMove(
                self.resource,
                self.view.selection,
                unit,
                copy=shift,
                flags_only=not self._has_picture,
                flags=self.flags.layer if self.flags and self.flags.visible else None,
            )
            return
        selection = self.view.selection
        clip = selection if selection and inside(selection, *unit) else None
        # A missed fill can replace the entire background in one click.
        if tool == "replace" and not clip:
            self.view.cancel_drag()
            self.show_message("CLICK INSIDE THE SELECTION TO REPLACE", until_input=True)
            return
        if tool == "bucket" and selection and not clip:
            self.view.cancel_drag()
            self.show_message(
                "DESELECT TO FILL OUTSIDE THE SELECTION", until_input=True
            )
            return
        self._flag_pen = tool == "flag"
        if self._flag_pen:
            mask = pyxel.Image(*self.view.source_size())
            self._stroke = Stroke(mask, "pencil", unit, 1, constrain=shift, clip=clip)
        else:
            self._stroke = Stroke(
                self.resource,
                tool,
                unit,
                self.brush,
                constrain=shift,
                clip=clip,
                mark=bool(self.flags and self.flags.visible and self.flags.brush),
            )
        if tool in ("bucket", "replace"):
            self.overview.update_picture(self._stroke.area)
        if self._flag_pen or self._stroke.marks:
            self.flags.begin_preview(self._stroke, self._flag_pen)
        if selection and not clip:
            self._update_actions()

    def __on_stroke_move(self, _, unit):
        if self._move:
            if self._move.move(unit):
                self.view.selection = self._move.selection
                if self._move.flags:
                    self.flags.preview = self._move.flags
                    self.flags.invalidate()
            return
        if self._stroke.last == unit:
            return
        self._stroke.move(unit)
        if self._flag_pen or self._stroke.marks:
            self.flags.update_preview(self._stroke)

    def __on_stroke_end(self, _):
        if self._move:
            self._finish_move(commit=True)
            return
        stroke, self._stroke = self._stroke, None
        selection = stroke.clip
        area = intersect(stroke.area, selection) if selection else stroke.area
        x, y, w, h = area
        flags = None
        if self._flag_pen or stroke.marks:
            flags = region(self.flags.preview, *area)
            self.flags.end_preview(commit=True)
        patch = None if self._flag_pen else region(stroke.preview, x, y, w, h)
        changed = self._apply(x, y, patch, selection, flags=flags)
        self.stroke_finished(stroke, area, changed)

    def stroke_finished(self, stroke, area, changed):
        if not changed:
            self.show_message("NO CHANGE", until_input=True)

    # Edit history

    def _apply(self, x, y, after, selection, *, whole_bank=False, flags=None):
        patch = after if after is not None else flags
        w, h = patch.width, patch.height
        area = (x, y, w, h)
        before = old_flags = None
        if after is not None:
            before = region(self.resource, *area)
            # Only whole-bank transfers change the tile source.
            tilemap = isinstance(before, pyxel.Tilemap)
            if tilemap and not whole_bank:
                after.imgsrc = before.imgsrc
            if (not tilemap or before.imgsrc == after.imgsrc) and bytes(
                before.data_ptr()
            ) == bytes(after.data_ptr()):
                before = after = None
        if flags is not None:
            old_flags = self.flags.read(area)
            if bytes(old_flags.data_ptr()) == bytes(flags.data_ptr()):
                old_flags = flags = None
        if after is None and flags is None:
            if not whole_bank:
                self.view.selection = selection
            return False
        self.apply_edit(
            (self.index.value, *area),
            (before, self.view.selection, old_flags),
            (after, selection, flags),
        )
        return True

    def cancel_gesture(self):
        self.view.cancel_drag()
        # A stationary brush must not paint over the result of Undo.
        self.view.brush_visible = False

    def restore_edit(self, target, state):
        self._move_key = None
        bank, x, y, w, h = target
        patch, selection, flags = state
        self.index.value = bank
        if isinstance(patch, pyxel.Tilemap) and self.resource.imgsrc != patch.imgsrc:
            self.resource.imgsrc = patch.imgsrc
            self.refresh_bank()
            self.overview.invalidate_picture(lambda key: key[0] == bank)
        if patch is not None:
            self.resource.blt(x, y, patch, 0, 0, w, h)
        if flags is not None:
            self.flags.write((x, y, w, h), flags)
        self.view.selection = selection
        self.view.reveal_units(x, y, w, h)
        # A moved selection belongs to the changed area. A selection
        # restored by undoing a stroke elsewhere must not hide that stroke.
        if (
            selection
            and selection != (x, y, w, h)
            and intersect(selection, (x, y, w, h)) == selection
        ):
            self.view.reveal_units(*selection)

    def place(self, bank, area, patch):
        self.index.value = bank
        self._apply(*area[:2], patch, area)
        self.view.reveal_units(*area)

    def _selection_flags(self, area):
        # Copy an empty visible layer too. None means tiles only, so a
        # paste cannot clear flags that were hidden at either end.
        return self.flags.read(area) if self.flags and self.flags.visible else None

    def inherit_clipboards(self, previous):
        super().inherit_clipboards(previous)
        self._clipboard_source = previous._clipboard_source
        self._bank_source = previous._bank_source
        self._copied_flags = previous._copied_flags
        self._copied_flags_only = previous._copied_flags_only
        self._update_actions()

    def edit_bank(self, action):
        previous = self._bank_clipboard
        super().edit_bank(action)
        if self._bank_clipboard is not previous:
            self._bank_source = self.clipboard_source()

    def bank_data(self):
        area = (0, 0, *self.view.source_size())
        return region(self.resource, *area), self._selection_flags(area)

    def clear_bank(self, data):
        # An empty cut must not replace either part of the clipboard.
        source, flags = data
        if not any(bytes(source.data_ptr())) and not (
            flags and any(bytes(flags.data_ptr()))
        ):
            return False
        w, h = source.width, source.height
        patch = (
            pyxel.Tilemap(w, h, source.imgsrc)
            if isinstance(source, pyxel.Tilemap)
            else pyxel.Image(w, h)
        )
        self._apply(
            0,
            0,
            patch,
            None,
            whole_bank=True,
            flags=pyxel.Image(w, h) if flags else None,
        )
        return True

    def paste_bank(self, data):
        patch, flags = data
        source = patch if patch is not None else flags
        if (source.width, source.height) != self.view.source_size():
            self.show_message("BANK SIZES DIFFER. COPY A SELECTION INSTEAD")
            return False
        if flags and not self.flags.visible:
            flags = None
        if not self._apply(0, 0, patch, None, whole_bank=True, flags=flags):
            self.show_message("NO CHANGE", until_input=True)
            return False
        return True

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
        flags = self._selection_flags(selection)
        has_flags = flags is not None and any(bytes(flags.data_ptr()))
        empty = not any(bytes(original.data_ptr()))
        if action in ("cut", "delete") and empty and not has_flags:
            self.show_message(f"NOTHING TO {action.upper()}", until_input=True)
            return
        if action in ("copy", "cut"):
            self._clipboard = original
            self._clipboard_source = self.clipboard_source()
            self._copied_flags = flags
            # Like a drag, transferring flags on empty cells leaves the
            # destination artwork alone.
            self._copied_flags_only = has_flags and empty
            self.view.tool = "select"
            self._update_actions()
            unit = "CELLS" if isinstance(original, pyxel.Tilemap) else "PX"
            if self._copied_flags_only:
                unit = "FLAGS ONLY"
            elif has_flags:
                unit += " WITH FLAGS"
            self.clipboard_message(action, f"{w}X{h} {unit}. {self._paste_help()}")
        if action in ("cut", "delete"):
            patch = region(self.resource, x, y, w, h)
            patch.cls(self.empty_cell)
            self._replace(
                action, x, y, patch, selection, pyxel.Image(w, h) if flags else None
            )
        elif action in ("fliph", "flipv"):

            def flip(source):
                patch = region(source, 0, 0, w, h)
                patch.blt(
                    0,
                    0,
                    source,
                    0,
                    0,
                    -w if action == "fliph" else w,
                    -h if action == "flipv" else h,
                )
                return patch

            self._replace(
                action, x, y, flip(original), selection, flip(flags) if flags else None
            )
        elif action == "rotate":
            self._rotate(original, selection, flags)

    def _paste_help(self):
        if self._clipboard.width == self._clipboard.height == self.view.select_block:
            return "DOUBLE-CLICK A TILE, THEN PASTE"
        return "SELECT A DESTINATION, THEN PASTE"

    def paste_hint(self):
        if self._clipboard is None:
            return "PASTE (CTRL+V)"
        bounds = self._paste_bounds()
        if bounds is None:
            return self._paste_help()
        x, y, w, h = bounds
        clipped = w < self._clipboard.width or h < self._clipboard.height
        action = "ONLY FITS" if clipped else "PASTE"
        return f"{action} {w}X{h} AT {x},{y} (CTRL+V)"

    def _paste_bounds(self):
        source = self._clipboard
        if self.view.selection:
            x, y = self.view.selection[:2]
        elif self.view.hover_unit:
            x, y = self.view.hover_unit
        else:
            return None
        x, y = min(x, self.resource.width - 1), min(y, self.resource.height - 1)
        w = min(source.width, self.resource.width - x)
        h = min(source.height, self.resource.height - y)
        return x, y, w, h

    def _paste(self):
        source = self._clipboard
        if self._copied_flags_only and not self.flags.visible:
            self.show_message(self.paste_hint(), until_input=True)
            return
        bounds = self._paste_bounds()
        if bounds is None:
            self.view.tool = "select"
            self.show_message(self._paste_help(), until_input=True)
            return
        w, h = bounds[2:]
        flags = None
        if self._copied_flags and self.flags.visible:
            flags = region(self._copied_flags, 0, 0, w, h)
        patch = None if self._copied_flags_only else region(source, 0, 0, w, h)
        self._paste_at(bounds, patch, flags)

    def _paste_at(self, bounds, patch, flags):
        x, y, w, h = bounds
        source = self._clipboard
        changed = self._apply(x, y, patch, bounds, flags=flags)
        self.view.tool = "select"
        self.view.dispatch("select", bounds)
        if w < source.width or h < source.height:
            self.show_message(f"CLIPPED AT EDGE TO {w}X{h}")
        elif not changed:
            self.show_message(
                f"NO CHANGE AT {x},{y}. SELECT (S) A NEW DESTINATION", until_input=True
            )

        if changed:
            self._report_transfer("paste")

    def _replace(self, action, x, y, patch, selection, flags):
        if self._apply(x, y, patch, selection, flags=flags):
            self._report_transfer(action)
        else:
            self.show_message("NO CHANGE", until_input=True)

    def _report_transfer(self, action):
        pass

    def _rotate(self, original, selection, flags):
        x, y, w, h = selection
        if x + h > self.resource.width or y + w > self.resource.height:
            self.show_message(f"ROTATION NEEDS {h}X{w} SPACE. SELECTION UNCHANGED")
            return
        rotated = (x, y, h, w)
        area = union(selection, rotated)
        patch = region(self.resource, *area)
        rotate_into(patch, original, self.empty_cell)
        if flags:
            combined = self.flags.read(area)
            rotate_into(combined, flags, 0)
            flags = combined

        def rotate():
            self._replace("rotate", x, y, patch, rotated, flags)

        # Even identical pixels would join the selection and be erased
        # by a second turn. Check the whole newly occupied strip.
        if w != h:
            extra = (x, y + h, h, w - h) if w > h else (x + w, y, h - w, w)
            if any(bytes(region(self.resource, *extra).data_ptr())) or (
                flags and any(bytes(self.flags.read(extra).data_ptr()))
            ):
                u, v, sw, sh = extra
                dialog = Dialog(
                    "ROTATE SELECTION?",
                    Label(f"REPLACE {sw}X{sh} OUTSIDE THE SELECTION AT {u},{v}?"),
                    ok="ROTATE",
                )
                dialog.bind(accept=lambda _: rotate())
                dialog.open(self.app)
                return
        rotate()


def rotate_into(patch, original, empty):
    w, h = original.width, original.height
    patch.rect(0, 0, w, h, empty)
    # A clockwise row is one source column read upwards. Copy tile
    # coordinate pairs together, just as an image copies whole pixels.
    cell = "I" if isinstance(original, pyxel.Tilemap) else "B"
    src = memoryview(original.data_ptr()).cast("B").cast(cell)
    dst = memoryview(patch.data_ptr()).cast("B").cast(cell)
    for j in range(w):
        offset = j * patch.width
        dst[offset : offset + h] = src[j::w][::-1]
