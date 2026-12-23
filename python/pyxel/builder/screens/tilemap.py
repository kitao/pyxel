import pyxel

from ..canvas import block_color, reduced
from ..parts.chrome import source_button
from ..parts.icons import ICONS
from ..parts.views import CanvasView, DrawingTools, PixelView, view_frame
from ..resources import clipped_cells, has_tilemap_data, tile_clipped
from ..ui import Column, Fill, Gap, Panel, Row, ToggleButton, Tray
from ..ui.controls import ENTER_KEYS
from ..ui.widget import inside, intersect
from .cell_flags import CellFlags
from .common import (
    LEFT_WIDTH,
    THEME,
    TOOLS,
    canvas,
    draw_scaled,
    grid_button,
    image_paint,
    invitation,
    number,
    overview_panel,
    sub_label,
    two_columns,
    zoom_choice,
)
from .graphics import DIRECTIONS, GraphicsScreen

SAMPLE_STAMPS = [
    (1, 12, 2, 2),
    (8, 1, 1, 1),
    (6, 13, 1, 1),
    (12, 13, 1, 1),
    (11, 14, 1, 1),
    (0, 12, 1, 3),
    (14, 0, 1, 1),
]


class TilemapScreen(GraphicsScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    bank_name = "TILEMAP"

    def __init__(self, app, display, *, sample_stamps=False, **kw):
        self.display = display
        index = self.bank_number(pyxel.tilemaps)
        view = PixelView(
            self.map_size,
            image_paint(
                display, lambda: self.picture, muted=lambda: self.flags.visible
            ),
            cell=8,
            zoom=2,
            tool="pencil",
            paint_brush=self.paint_brush,
        )
        super().__init__(app, index, view, **kw)
        self.recent = list(SAMPLE_STAMPS) if sample_stamps else [(0, 0, 1, 1)]
        self.stamp = self.recent[0]
        self._stamp_selection = None
        self._stamp_source = self.imgsrc()
        self._saved_stamps = {}
        self._stamp_previews = {}

        self.size_label = sub_label()
        zoom = zoom_choice([1 / 8, 1 / 4, 1 / 2, 1, 2, 4], 2)
        self.view.bind_zoom(zoom)
        grid = grid_button(self.view)
        self.flags = CellFlags(self)
        self.next_flags = sub_label()
        self.flag_button = ToggleButton(
            icon=ICONS["flag"], hint="CELL FLAGS: PREVIEW ONLY, NOT SAVED"
        )
        self.flag_button.bind(value=self.__on_flags)

        flag_tool = (
            "flag",
            ICONS["flag"],
            "FLAG PEN: DRAG TO SET OR CLEAR WITHOUT CHANGING TILES",
        )
        self.tool_group = DrawingTools([*TOOLS, flag_tool], self.view)
        self.tool_group.count = len(TOOLS)
        self.stamp_label = sub_label()
        self.source = source_button("IMAGE", self.source_hint)
        self.source.bind(click=lambda _: self.open_source())

        panel = self.bank_panel(
            Row(
                self.tool_group,
                canvas(
                    self.view,
                    placeholder=self._invitation,
                ),
            ),
            header=[
                self.size_label,
                Fill(),
                self.next_flags,
                self.flag_button,
                grid,
                zoom,
            ],
            footer=self.edit_footer(self.stamp_label, self.source),
            width=LEFT_WIDTH,
        )

        self.actions["fliph"].hint = "REVERSE TILE ORDER HORIZONTALLY (H)"
        self.actions["flipv"].hint = "REVERSE TILE ORDER VERTICALLY (V)"
        self.actions["rotate"].hint = "ROTATE TILE ARRANGEMENT 90 (T)"
        # Leave four complete rows of 2x tiles even with cell flags open.
        self.overview = overview_panel(
            display,
            self.view,
            self.overview_colors,
            self.map_size,
            (158, 86),
            "CELL {x},{y}: CLICK OR DRAG TO MOVE THE EDITING AREA",
            lambda: (self.index.value, self.imgsrc()),
            fold_direction="up",
        )
        self.add_child(
            two_columns(panel, self.overview, self.flags, self.make_bank_panel())
        )

        self.view.bind(
            pick=self.__on_view_pick,
            tool=self.__on_tool_change,
            selection=self.__on_target_change,
            select=self.__on_select,
        )
        self.index.bind(value=lambda *_: self.refresh_bank())
        self.refresh_bank()

    empty_cell = (0, 0)

    @property
    def resource(self):
        return pyxel.tilemaps[self.index.value]

    @property
    def brush(self):
        return self.stamp

    def history_hint(self, redo):
        image = self.app.screens.get("image")
        if (
            image
            and self.history_bank(redo) is None
            and image.history_bank(redo) == self.imgsrc()
            and image.next_change(redo) is not None
        ):
            return f"{'REDO' if redo else 'UNDO'} IN {image.history_label(redo)}"
        return super().history_hint(redo)

    def history_name(self, target, state):
        return "CELL FLAGS ON MAP" if self.flag_edit(target, state) else self.bank_name

    # Public methods

    def set_flags(self, area, patch):
        self._apply(*area[:2], None, area, flags=patch)

    def swap_import(self, bank, other, since):
        # Flags belong to a particular map. Undo from the Import screen
        # can swap them out while the temporary strokes are still applied.
        layer, undo = other.pop(bank, (None, []))
        current = self.flags.layers.pop(bank, None)
        strokes = [
            entry
            for entry in self._undo
            if entry[3] > since
            and self.flag_edit(entry[0], entry[2])
            and entry[0][0] == bank
        ]
        other[bank] = current, strokes
        if strokes:
            ids = {entry[3] for entry in strokes}
            self._undo[:] = [entry for entry in self._undo if entry[3] not in ids]
        if undo:
            self._undo.extend(undo)
            self._undo.sort(key=lambda entry: entry[3])
        if layer is not None:
            self.flags.layers[bank] = layer
        self.flags.invalidate()

    @staticmethod
    def flag_edit(target, state):
        return not isinstance(target, int) and state[0] is None

    def _notify_edit(self, target, change, state):
        # Preview-only edits share Undo with the map without dirtying the
        # project or invalidating an imported bank's history.
        if self.flag_edit(target, state):
            self.app._update_history()
            return
        super()._notify_edit(target, change, state)

    def clipboard_source(self):
        # An import can resize the source, and another project can have
        # different tiles at the very same image number and dimensions.
        bank = self.bank()
        return (bank.width, bank.height), self.display

    def paste_bank(self, data):
        tiles, flags = data
        if flags and any(bytes(flags.data_ptr())) and not any(bytes(tiles.data_ptr())):
            if not self.flags.visible:
                self.show_message("SHOW CELL FLAGS TO PASTE FLAGS", until_input=True)
                return False
            tiles = None
        source = tiles.imgsrc if tiles else None
        if isinstance(source, int) and not 0 <= source < len(pyxel.images):
            self.show_message(f"MISSING IMAGE {source}. COPY A SELECTION INSTEAD")
            return False
        return super().paste_bank((tiles, flags))

    def _paste_source(self, area):
        # A selection keeps the destination image. A whole map keeps its
        # image number, but that bank may now have a different size.
        if area:
            if self._copied_flags_only:
                return ""
            src = self._clipboard.imgsrc
            original, display = self._clipboard_source
        else:
            area = (0, 0, *self.map_size())
            src = self.imgsrc()
            original, display = self._bank_source
        bank = self.bank()
        message = ""
        if display is not self.display:
            message = f"USING LOCAL IMAGE {self.imgsrc()}. IMPORT TILE ART SEPARATELY"
        if src == self.imgsrc() and (bank.width, bank.height) == original:
            return message
        x, y, w, h = area
        size = bank.width, bank.height
        for j in range(y, y + h):
            for i in range(x, x + w):
                u, v = self.resource.pget(i, j)
                if u * 8 >= bank.width or v * 8 >= bank.height:
                    return f"TILE {u},{v} OUTSIDE IMAGE {self.imgsrc()}"
                if tile_clipped(u, v, size, original):
                    return f"TILE {u},{v} CLIPPED IN IMAGE {self.imgsrc()}"
        return message or (
            f"USING IMAGE {self.imgsrc()}" if src != self.imgsrc() else ""
        )

    def paste_hint(self):
        hint = super().paste_hint()
        if self._copied_flags_only:
            if not self.flags.visible:
                return "SHOW CELL FLAGS TO PASTE FLAGS"
            return hint + "  FLAGS ONLY"
        if self._clipboard is not None and self._clipboard.imgsrc != self.imgsrc():
            hint += f"  USES IMAGE {self.imgsrc()} INSTEAD OF {self._clipboard.imgsrc}"
        elif self._clipboard_source and self._clipboard_source[1] is not self.display:
            hint += f"  USES THIS PROJECT'S IMAGE {self.imgsrc()}"
        if self._copied_flags and self.flags.visible:
            hint += "  INCLUDES CELL FLAGS"
        elif self._clipboard is not None and (self.flags.layer or self._copied_flags):
            hint += "  TILES ONLY"
        return hint

    def edit_bank(self, action):
        self.root._state().finish_drags()
        previous = self.next_change()
        super().edit_bank(action)
        if self.next_change() != previous:
            self._report_transfer(action)

    def _report_transfer(self, action):
        _, before, after, _ = self._undo[-1]
        prefix = {"cut": "CUT", "paste": "PASTED"}.get(action, "")
        details = []
        warning = False
        if action == "paste" and after[0] is not None:
            if after[1]:
                w, h = after[1][2:]
                if (w, h) != (self._clipboard.width, self._clipboard.height):
                    prefix = f"CLIPPED TO {w}X{h}"
                    warning = True
            if source := self._paste_source(after[1]):
                details.append(source)
                warning = True
        if after[2] is not None:
            if after[0] is not None:
                prefix = {
                    "cut": "CUT TILES",
                    "delete": "DELETED TILES",
                    "fliph": "FLIPPED TILES",
                    "flipv": "FLIPPED TILES",
                    "rotate": "ROTATED TILES",
                }.get(action, prefix + " TILES")
            old = bytes(before[2].data_ptr())
            new = bytes(after[2].data_ptr())
            count = sum(a != b for a, b in zip(old, new))
            unit = "CELL" if count == 1 else "CELLS"
            verb = "CHANGED" if any(new) else "CLEARED"
            details.append(f"FLAGS {verb} IN {count} {unit}")
        if details:
            # Leave room for both results before offering a shortcut.
            if len(details) == 1:
                details.append("CTRL+Z TO UNDO")
            message = "  ".join([prefix, *details])
            self.show_message(message.strip(), until_input=not warning)

    def change_source(self, source):
        if source == self.resource.imgsrc:
            return
        self.cancel_gesture()
        count = self.source_losses(source)
        self.apply_edit(self.index.value, self.resource.imgsrc, source)
        if count:
            message = f"{count} CLIPPED BY IMAGE {source}"
        else:
            message = f"ALL TILES IN MAP {self.index.value} NOW USE IMAGE {source}"
        self.show_message(f"{message}  CTRL+Z TO UNDO", until_input=not count)

    def source_losses(self, source):
        old, new = self.bank(), pyxel.images[source]
        if (
            new.width >= old.width and new.height >= old.height
        ) or not has_tilemap_data(self.resource):
            return ""
        usage = self.app.screens["image"].tile_usage(self.index.value)
        count = clipped_cells(usage, new, (old.width, old.height))
        if not count:
            return ""
        return f"{count} CELL" if count == 1 else f"{count} CELLS"

    def stroke_finished(self, stroke, area, changed):
        clipped = (
            stroke.tool in ("pencil", "line")
            and (stroke.sw > 1 or stroke.sh > 1)
            and stroke.area != area
        )
        if clipped and stroke.clipped_at_edge:
            message = "STAMP CLIPPED BY SELECTION AND MAP EDGE"
        elif clipped:
            message = "STAMP CLIPPED TO SELECTION. DESELECT TO USE THE FULL STAMP"
        elif stroke.clipped_at_edge:
            message = "STAMP CLIPPED AT MAP EDGE"
        else:
            return super().stroke_finished(stroke, area, changed)
        self.show_message(message, until_input=True)

    def set_stamp(self, stamp):
        # The last choice supplies the source art. A map selection can
        # still bound drawing after a different stamp has been picked.
        self._stamp_selection = self.view.selection
        self.stamp = stamp
        self.bank_view.selection = stamp
        self.bank_view.reveal_units(*stamp)
        if stamp not in self.recent:
            self.recent.insert(0, stamp)
            if len(self.recent) > 8:
                self._stamp_previews.pop(self.recent.pop(), None)
            self.tray.count = len(self.recent)
        self.tray.selected = self._active_stamp()

    def _paints_tiles(self):
        return self.view.tool not in ("select", "hand", "pick", "flag")

    def _active_stamp(self):
        # Picking the same stamp again must also resume drawing and
        # make Open Source refer to the stamp instead of the selection.
        selection = self.view.selection
        if self.view.tool in ("select", "hand", "flag"):
            return None
        if selection and selection != self._stamp_selection:
            return None
        return self.recent.index(self.stamp)

    def choose_stamp(self, stamp):
        self.view.finish_drag()
        # The stamp changes the brush, never the drawing boundary.
        self.set_stamp(stamp)
        if not self._paints_tiles():
            self.view.tool = "pencil"

    def shortcut(self, e):
        if e.key in ENTER_KEYS and not (e.control or e.alt or e.shift):
            if not e.repeat:
                self.open_source()
            return True
        if e.shift and not (e.control or e.alt) and e.key in DIRECTIONS:
            dx, dy = DIRECTIONS[e.key]
            x, y, w, h = self.stamp
            bw, bh = self.bank_size()
            self.choose_stamp(
                (max(0, min(x + dx, bw - w)), max(0, min(y + dy, bh - h)), w, h)
            )
            return True
        i = e.key - pyxel.KEY_1
        if not (e.control or e.alt or e.shift) and 0 <= i < len(self.recent):
            self.choose_stamp(self.recent[i])
            return True
        return super().shortcut(e)

    def source_stamp(self):
        # Open the highlighted stamp, otherwise the selected map cell.
        if self.view.selection and self._active_stamp() is None:
            return (*self.resource.pget(*self.view.selection[:2]), 1, 1)
        return self.stamp

    def new_tile(self):
        self.root._state().finish_drags()
        image = self.app.screens["image"]
        bank = self.bank()
        # A tile can still be blank while a map is using it. Keep the
        # background and incomplete tiles at the image edges out of the search.
        counts = [
            image.tile_usage(i)
            for i, tm in enumerate(pyxel.tilemaps)
            if tm.imgsrc == self.imgsrc()
        ]
        pixels = bank.data_ptr()
        for y in range(min(bank.height // 8, 65536)):
            for x in range(min(bank.width // 8, 65536)):
                if (x, y) == (0, 0) or any((x, y) in usage for usage in counts):
                    continue
                top = (y * bank.width + x) * 8
                if any(
                    any(pixels[i : i + 8])
                    for i in range(top, top + 8 * bank.width, bank.width)
                ):
                    continue
                self.choose_stamp((x, y, 1, 1))
                self.view.tool = "pencil"
                self.open_source()
                self.show_message(
                    "DRAW INSIDE THE FRAME, THEN CHOOSE USE TILE", until_input=True
                )
                return
        self.show_message(f"NO UNUSED BLANK 8X8 TILE IN IMAGE {self.imgsrc()}")

    def source_hint(self):
        x, y, w, h = self.source_stamp()
        return f"OPEN {w}X{h} AT {x},{y} IN IMAGE {self.imgsrc()} (ENTER)"

    def open_source(self):
        self.root._state().finish_drags()
        image = self.app.screens["image"]
        tx, ty, sw, sh = self.source_stamp()
        x, y = tx * 8, ty * 8
        w = min(sw * 8, self.bank().width - x)
        h = min(sh * 8, self.bank().height - y)
        if w <= 0 or h <= 0:
            self.show_message(f"TILE {tx},{ty} IS OUTSIDE IMAGE {self.imgsrc()}")
            return
        # Include edits made on this visit to the source, never earlier
        # independent drawings from the Image tab.
        if self.partner is None:
            self.link_source(image)
        image.index.value = self.imgsrc()
        image.view.tool = "pencil"
        image.view.selection = (x, y, w, h)
        self.app.jump("image", f"TILEMAP {self.index.value}")
        image.view.center_on(x + w / 2, y + h / 2)
        if (tx, ty, w, h) == (0, 0, 8, 8):
            message = "TILE 0,0 FILLS NEW MAPS. DRAW IN ANOTHER TILE"
            if image.can_move_selection():
                # The picture may continue past this tile. Let the user outline it.
                image.view.selection = None
                image.view.tool = "select"
                message = "DRAG AROUND THE WHOLE PICTURE, THEN DRAG IT OFF TILE 0,0"
            self.show_message(message, until_input=True)

    def restore_edit(self, target, state):
        if isinstance(target, int):
            self.index.value = target
            self.resource.imgsrc = state
            self.refresh_bank()
        else:
            reveal = False
            if self.flag_edit(target, state):
                bank, *area = target
                self.index.value = bank
                self.flag_button.value = True
                reveal = self.flags.needs_all_flags(area, state[2])
            super().restore_edit(target, state)
            if reveal:
                self.flags.filter.value = None

    def status(self):
        text = f"TILEMAP {self.index.value}   "
        sel = self.active_selection()
        hover = self.view.pick_unit or self.view.hover_unit
        if sel and not self.view.pick_unit and not (self.flags.visible and hover):
            text += f"{self.selection_label()} {sel[0]},{sel[1]}  {sel[2]}X{sel[3]} CELLS   "
        elif hover:
            text += "CELL {},{}   ".format(*hover)
            if self.flags.visible:
                value = self.flags.preview_value(*hover)
                bits = "".join(str(i) if value & (1 << i) else "-" for i in range(8))
                return text + f"FLAGS {bits}  VALUE {value}"
            tx, ty = self.picture.pget(*hover)
            return text + f"TILE {tx},{ty}"
        if sel:
            tx, ty = self.picture.pget(*sel[:2])
            return text + f"TILE {tx},{ty}"
        if self.view.tool == "flag":
            return text + f"FLAG PEN {self.flags.pen}"
        if self._paints_tiles() and self.stamp[2:] == (1, 1):
            if self.stamp[:2] == (0, 0):
                if self._blank_tile():
                    return text + "PICK A TILE ON THE RIGHT OR DRAW A NEW TILE"
                return (
                    text
                    + f"TILE 0,0 IS THE BACKGROUND. OPEN IMAGE {self.imgsrc()} TO MOVE IT"
                )
            if self._blank_tile():
                x, y = self.stamp[:2]
                return text + f"BLANK TILE {x},{y}. DRAW IT IN IMAGE {self.imgsrc()}"
        return text.rstrip()

    # Helpers

    # Placing a blank tile would show nothing.
    def _invitation(self):
        blank = self.stamp[2:] == (1, 1) and self._blank_tile()
        text = "PICK A TILE FIRST" if blank else "PLACE TILES HERE"
        return invitation("tilemap", text, self.is_untouched)()

    def make_bank_panel(self):
        self.source_index = number(
            self.imgsrc(),
            len(pyxel.images) - 1,
            "CHANGE THE IMAGE USED BY ALL TILES IN THIS MAP",
        )
        self.source_index.bind(commit=lambda _, source: self.change_source(source))

        self.bank_view = PixelView(
            self.bank_size, self.paint_bank, cell=8, zoom=1, tool="select"
        )
        self.bank_view.selection_style = "frame"
        self.bank_view.selection = self.stamp
        self.bank_view.bind(select=self.__on_stamp_select)
        zoom = zoom_choice([1 / 2, 1, 2], 1, "ZOOM OF THE TILE SOURCE")
        self.bank_view.bind_zoom(zoom)
        view = CanvasView(
            self.bank_view,
            pan="right",
            grow=1,
            unit=(8, 8),
            fit_cells=True,
        )

        self.tray = Tray(
            8, 19, self.paint_recent, count=len(self.recent), mark=False, height=20
        )
        self.tray.cell_hint = lambda i: (
            f"RECENT STAMP {i + 1} (KEY {i + 1})"
            if i < len(self.recent)
            else "EMPTY: STAMPS YOU PICK APPEAR HERE"
        )
        self.tray.bind(selected=self.__on_recent)

        self.new_tile_button = source_button(
            "NEW TILE", "DRAW AN UNUSED 8X8 TILE IN THIS IMAGE"
        )
        self.new_tile_button.bind(click=lambda _: self.new_tile())
        return Panel(
            "IMAGE",
            Column(view, self.tray, align="center", gap=THEME.scroll_gap),
            header=[self.source_index, Fill(), self.new_tile_button, Gap(), zoom],
            grow=1,
        )

    def shown_slots(self):
        return super().shown_slots() | {("IMAGE", self.imgsrc())}

    def imgsrc(self):
        src = pyxel.tilemaps[self.index.value].imgsrc
        return src if isinstance(src, int) else 0

    def bank(self):
        return pyxel.images[self.imgsrc()]

    def map_size(self):
        tm = pyxel.tilemaps[self.index.value]
        return tm.width, tm.height

    def bank_size(self):
        bank = self.bank()
        # A tilemap stores each image tile coordinate in 16 bits.
        return min((bank.width + 7) // 8, 65536), min((bank.height + 7) // 8, 65536)

    def overview_colors(self):
        tile_at, bank = self.overview_source.pget, self.bank()
        colors = {}

        def color(x, y):
            tile = tile_at(x, y)
            if tile not in colors:
                tx, ty = tile[0] * 8, tile[1] * 8
                colors[tile] = (
                    block_color(
                        bank.pget,
                        tx,
                        ty,
                        min(8, bank.width - tx),
                        min(8, bank.height - ty),
                    )
                    if tx < bank.width and ty < bank.height
                    else 0
                )
            return colors[tile]

        return color

    def refresh_bank(self):
        w, h = self.map_size()
        self.size_label.text = f"{w}X{h} CELLS"
        self.source_index.value = self.imgsrc()
        self.refresh_tiles()

    def invalidate_stamps(self):
        self._stamp_previews.clear()
        self._checked_tile = None

    def _blank_tile(self):
        if self._checked_tile != self.stamp:
            x, y = self.stamp[:2]
            bank = self.bank()
            self._blank = not any(
                bank.pget(u, v)
                for v in range(y * 8, min(y * 8 + 8, bank.height))
                for u in range(x * 8, min(x * 8 + 8, bank.width))
            )
            self._checked_tile = self.stamp
        return self._blank

    def refresh_tiles(self):
        self.invalidate_stamps()
        self.bank_view.cancel_drag()
        source = self.imgsrc()
        self.source.text = f"IMAGE {source}"
        if source != self._stamp_source:
            self._saved_stamps[self._stamp_source] = self.stamp, self.recent
            self.stamp, self.recent = self._saved_stamps.get(source, ((0, 0, 1, 1), []))
            self._stamp_source = source
        w, h = self.bank_size()
        self.recent = [
            st for st in self.recent if st[0] + st[2] <= w and st[1] + st[3] <= h
        ] or [(0, 0, 1, 1)]
        if self.stamp not in self.recent:
            self.stamp = self.recent[0]
        self.bank_view.selection = self.stamp
        self.bank_view.reveal_units(*self.stamp)
        self.tray.count = len(self.recent)
        self.tray.selected = self._active_stamp()

    # Event handlers

    def on_update(self):
        # A selection shows its own flags. Keep the next stroke visible too.
        bits = [str(i) for i in range(8) if self.flags.brush & (1 << i)]
        pen = self.view.tool == "flag"
        self.next_flags.visible = (
            self.flags.visible
            and not self.view.pick_unit
            and (pen or (self._paints_tiles() and bool(bits)))
        )
        self.next_flags.text = (
            self.flags.pen_label() if pen else "ADD " + ",".join(bits)
        )
        x, y, w, h = self.stamp
        if self.deselect_button.visible:
            return
        if self.view.pick_unit:
            self.stamp_label.text = (
                "PICK TILE + FLAGS" if self.flags.visible else "PICK TILE"
            )
        elif pen:
            self.stamp_label.text = "FLAG PEN"
        elif self.stamp == (0, 0, 1, 1):
            self.stamp_label.text = "0,0 FILLS NEW MAPS"
        else:
            self.stamp_label.text = f"{w}X{h} AT {x},{y}"

    def _update_actions(self):
        super()._update_actions()
        # A selection acts on both layers even with the flag pen active.
        if self.flags.visible and self.deselect_button.visible:
            self.stamp_label.text = "TILES+FLAGS"
            self.stamp_label.visible = True

    def __on_flags(self, _, visible):
        self.view.finish_drag()
        self.flags.visible = visible
        scope = " TILES AND FLAGS" if visible else ""
        self.actions["cut"].hint = f"CUT{scope} (CTRL+X)"
        self.actions["delete"].hint = f"DELETE{scope} (DELETE)"
        self.view.paint_overlay = self.flags.paint if visible else None
        self._update_actions()
        self.tool_group.count = len(TOOLS) + int(visible)
        if visible:
            self._previous_tool = self.view.tool
            self.view.tool = "flag"
        elif self.view.tool == "flag":
            self.view.tool = self._previous_tool

    def __on_select(self, _, selection):
        # Only a committed gesture supersedes the chosen stamp. A cancelled
        # drag restores the original selection and its source together.
        self._stamp_selection = None
        self.__on_target_change()

    def __on_tool_change(self, _, tool):
        if tool == "flag" and self.view.selection:
            self.flags.choose_pen(self.flags.filter.value)
        self.__on_target_change()

    def __on_target_change(self, *_):
        if not self.view.selection:
            self._stamp_selection = None
        self.tray.selected = self._active_stamp()
        if self._paints_tiles() or self.view.tool == "flag":
            self.flags.follow_tool()

    def __on_recent(self, _, index):
        if index is not None and index != self._active_stamp():
            self.choose_stamp(self.recent[index])

    def __on_stamp_select(self, _, stamp):
        self.choose_stamp(stamp)

    def __on_view_pick(self, _, u, v):
        tx, ty = pyxel.tilemaps[self.index.value].pget(u, v)
        w, h = self.bank_size()
        if tx >= w or ty >= h:
            self.show_message(f"TILE {tx},{ty} IS OUTSIDE IMAGE {self.imgsrc()}")
            return
        self.flags.pick(u, v)
        self.set_stamp((tx, ty, 1, 1))
        message = f"PICKED TILE {tx},{ty}"
        if self.flags.visible:
            message += f"  FLAGS VALUE {self.flags.brush}"
        self.show_message(message, until_input=True)

    # Drawing

    def paint_brush(self, g, x, y, u, v):
        tx, ty, sw, sh = self.stamp
        w, h = min(sw, self.resource.width - u), min(sh, self.resource.height - v)
        selection = self.view.selection
        if selection and inside(selection, u, v):
            _, _, w, h = intersect(selection, (u, v, w, h))
        self.paint_bank(g, x, y, tx, ty, w, h, self.view.zoom, muted=self.flags.visible)
        view_frame(g, x, y, w * self.view.unit, h * self.view.unit)

    def paint_bank(self, g, x, y, u, v, w, h, zoom, *, muted=False):
        self.display.apply(g, muted=muted)
        draw_scaled(g, self.bank(), x, y, u * 8, v * 8, w * 8, h * 8, zoom)
        g.pal()

    def paint_recent(self, g, i, x, y, w, h, state):
        g.rect(x, y, w, h, 0)
        if i >= len(self.recent):
            return

        stamp = self.recent[i]
        tx, ty, sw, sh = stamp
        size = min(w, h) - 2
        span = 8 * max(sw, sh)
        if span <= size:
            zoom = size // span
            left = x + (w - sw * 8 * zoom) // 2
            top = y + (h - sh * 8 * zoom) // 2
            self.paint_bank(g, left, top, tx, ty, sw, sh, zoom)
        else:
            # Keep thin lines the same way the overview does. Only reduce
            # the source again when its pixels or the tile bank change.
            if stamp not in self._stamp_previews:
                bank = self.bank()
                self._stamp_previews[stamp] = reduced(
                    lambda u, v: bank.pget(tx * 8 + u, ty * 8 + v),
                    sw * 8,
                    sh * 8,
                    -(-span // size),
                )
            thumb = self._stamp_previews[stamp]
            left = x + (w - thumb.width) // 2
            top = y + (h - thumb.height) // 2
            self.display.apply(g)
            g.blt(left, top, thumb, 0, 0, thumb.width, thumb.height)
            g.pal()

        if state.selected:
            g.rectb(x, y, w, h, g.theme.face)
