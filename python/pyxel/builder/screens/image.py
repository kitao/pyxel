import pyxel

from ..parts.chrome import InkWell, source_button
from ..parts.views import DrawingTools, PixelView, view_frame
from ..resources import image_thumbnail, tile_counts
from ..ui import Button, Column, Dialog, Fill, Label, Panel, Row, Widget
from .common import (
    LEFT_WIDTH,
    TOOLS,
    PalettePanel,
    ResourceThumbnail,
    canvas,
    grid_button,
    image_paint,
    invitation,
    overview_panel,
    sub_label,
    two_columns,
    zoom_choice,
)
from .graphics import GraphicsScreen


# Actual pixels around the center of the canvas, including the current stroke.
# A selection isolates a sprite from its neighbors.
class Preview(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, editor):
        super().__init__(hint="ACTUAL SIZE: SELECT A REGION TO SEE IT ALONE")
        self.editor = editor

    def on_draw(self, g):
        picture = self.editor.picture
        canvas = self.editor.view
        view = canvas.view
        area = canvas.preview_selection()
        if area:
            x, y, w, h = area
        else:
            x, y, w, h = 0, 0, picture.width, picture.height
        width, height = min(w, self.width - 2), min(h, self.height - 2)
        cx = (view.scroll_x + view.view_width // 2) // canvas.unit
        cy = (view.scroll_y + view.view_height // 2) // canvas.unit
        if not area and canvas.hover_unit:
            # Pan only where the visible canvas is larger than the preview.
            if view.view_width > width * canvas.unit:
                cx = canvas.hover_unit[0]
            if view.view_height > height * canvas.unit:
                cy = canvas.hover_unit[1]
        u = max(x, min(cx - width // 2, x + w - width))
        v = max(y, min(cy - height // 2, y + h - height))
        left, top = (self.width - width) // 2, (self.height - height) // 2
        g.frame(0, 0, self.width, self.height, g.theme.ink, g.theme.muted)
        if left >= 3 and top >= 3:
            g.rectb(left - 2, top - 2, width + 4, height + 4, g.theme.face)
        self.editor.display.apply(g)
        g.blt(left, top, picture, u, v, width, height)
        g.pal()


class ImageScreen(GraphicsScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    bank_name = "IMAGE"

    def __init__(self, app, display, **kw):
        self.display = display
        index = self.bank_number(pyxel.images)
        view = PixelView(
            self.image_size,
            image_paint(display, lambda: self.picture),
            zoom=8,
            tool="pencil",
            paint_brush=self.paint_brush,
        )
        super().__init__(app, index, view, **kw)
        self.color = min(8, len(self.display.colors) - 1)
        self.view.grid = True
        self.view.select_block = 8

        self.size_label = sub_label()
        zoom = zoom_choice([1, 2, 4, 8, 16], 8)
        self.view.bind_zoom(zoom)
        grid = grid_button(self.view)

        tools = DrawingTools(TOOLS, self.view)
        ink = InkWell(self.paint_ink, hint=lambda: f"DRAWING COLOR {self.color}")
        self._tile_usage = {}
        self._scope_key = None
        self.tile_hint = sub_label()
        self.tile_label = sub_label()
        self.select_tile = Button(
            "SELECT 8X8", hint="SELECT THE TILE YOU JUST DREW", visible=False
        )
        self.select_tile.bind(click=self.__on_select_tile)
        self.use_tile = source_button("USE TILE", self.stamp_hint)
        self.use_tile.disabled_hint = (
            "DRAW IN ONE TILE OR SELECT A REGION TO USE SEVERAL TILES"
        )
        self.use_tile.bind(click=lambda _: self.paint_in_map())
        self.tile = None
        self.bind(edited=self.__on_edit)
        footer = self.edit_footer(
            self.tile_label, self.use_tile, ink=ink, action=self.select_tile
        )

        self.panel = self.bank_panel(
            Row(
                tools,
                canvas(
                    self.view,
                    placeholder=invitation("image", "DRAW HERE", self.is_untouched),
                ),
            ),
            header=[
                self.size_label,
                Fill(),
                self.tile_hint,
                Fill(),
                grid,
                zoom,
            ],
            footer=footer,
            width=LEFT_WIDTH,
        )

        self.palette = PalettePanel(display, self.color)
        self.palette.bind(selected=lambda _, i: setattr(self, "color", i))
        # Share the usual 32 + 128 rows between swatches and overview.
        # Leave the 1x preview and the editing canvas at their full size.
        overview_height = 32 + 128 - self.palette.grid.measure()[1]
        self.overview = overview_panel(
            display,
            self.view,
            lambda: self.overview_source.pget,
            self.image_size,
            (158, overview_height),
            "PIXEL {x},{y}: CLICK OR DRAG TO MOVE THE EDITING AREA",
            lambda: self.index.value,
        )
        self.preview = Preview(self)
        preview = Panel(
            "PREVIEW", self.preview, header=[Fill(), sub_label("1X")], grow=1
        )
        self.add_child(two_columns(self.panel, self.palette, self.overview, preview))

        self.view.bind(pick=self.__on_view_pick)
        self.index.bind(value=lambda *_: self.refresh_bank())
        self.refresh_bank()

    empty_cell = 0

    @property
    def resource(self):
        return pyxel.images[self.index.value]

    @property
    def brush(self):
        return self.color

    # Public methods

    def shortcut(self, e):
        i = e.key - pyxel.KEY_1
        if not (e.control or e.alt) and 0 <= i < 8:
            index = i + (8 if e.shift else 0)
            if index < self.palette.grid.count:
                self.palette.grid.selected = index
            return True
        return super().shortcut(e)

    def status(self):
        text = f"IMAGE {self.index.value}"
        selection = self.active_selection()
        if selection and not self.view.pick_unit:
            x, y, w, h = selection
            tiles = self._stamp_label(self.stamp())
            return f"{text}   {self.selection_label()} {x},{y}  {w}X{h} PX   {tiles}"
        if point := self.view.pick_unit or self.view.hover_unit:
            x, y = point
            return f"{text}   PIXEL {x},{y}   COLOR {self.picture.pget(x, y)}"
        return text

    # Helpers

    def image_size(self):
        img = pyxel.images[self.index.value]
        return img.width, img.height

    def refresh_bank(self):
        w, h = self.image_size()
        self.size_label.text = f"{w}X{h} PX"
        self.tile = None

    @staticmethod
    def tiles_in(area):
        x, y, w, h = area
        u, v = x // 8, y // 8
        return u, v, (x + w + 7) // 8 - u, (y + h + 7) // 8 - v

    def stamp(self):
        if selection := self.active_selection():
            return self.tiles_in(selection)
        if self.tile:
            return (*self.tile, 1, 1)
        return None

    def stamp_hint(self):
        stamp = self.stamp()
        if stamp == (0, 0, 1, 1):
            return "TILE 0,0 FILLS NEW MAPS. SELECT OTHER TILES TO PLACE"
        if stamp and stamp[2:] == (1, 1):
            return "USE ONE TILE. SELECT A REGION TO USE SEVERAL"
        return "USE ALL TILES TOUCHED BY THE SELECTION"

    def preview_selection(self):
        return self.preview_stamp() or super().preview_selection()

    def preview_stamp(self):
        if not any(
            button.visible and (button.hovered or button.pressed)
            for button in (self.select_tile, self.use_tile)
        ):
            return None
        stamp = self.stamp()
        if not stamp:
            return None
        x, y, w, h = (v * 8 for v in stamp)
        return x, y, min(w, self.resource.width - x), min(h, self.resource.height - y)

    @staticmethod
    def _stamp_label(stamp):
        x, y, w, h = stamp
        return f"TILE {x},{y}" if w == h == 1 else f"{w}X{h} TILES"

    def invalidate_tiles(self, bank):
        self._tile_usage.pop(bank, None)
        self._scope_key = None

    def tile_usage(self, i):
        if i not in self._tile_usage:
            self._tile_usage[i] = tile_counts(pyxel.tilemaps[i])
        return self._tile_usage[i]

    def tile_scope(self, x, y, w=1, h=1, *, bank=None):
        if bank is None:
            bank = self.index.value
        uses = []
        for i, tm in enumerate(pyxel.tilemaps):
            if tm.imgsrc != bank:
                continue
            usage = self.tile_usage(i)
            if w == h == 1:
                count = usage[x, y]
            else:
                count = sum(
                    n
                    for (u, v), n in usage.items()
                    if x <= u < x + w and y <= v < y + h
                )
            if count:
                uses.append((i, count))
        if not uses:
            return f"TILE {x},{y}" if w == h == 1 else "NOT USED IN MAPS"
        cells = sum(count for _, count in uses)
        unit = "CELL" if cells == 1 else "CELLS"
        where = f"MAP {uses[0][0]}" if len(uses) == 1 else f"{len(uses)} MAPS"
        if x == y == 0:
            backgrounds = [i for i, _ in uses if self.tile_usage(i)[0, 0]]
            if backgrounds:
                if len(backgrounds) == 1:
                    return f"BACKGROUND IN MAP {backgrounds[0]}"
                return f"BACKGROUND IN {len(backgrounds)} MAPS"
        return f"{cells} {unit} IN {where}"

    def clipboard_source(self):
        return tuple(self.display.colors)

    def edit_bank(self, action):
        if action == "paste" and self._bank_clipboard is not None:
            self.root._state().finish_drags()
            image = self._bank_clipboard[0]
            if (image.width, image.height) == self.image_size():
                edit = super().edit_bank
                self._paste_colors(
                    image, self._bank_source, lambda: edit("paste"), whole=True
                )
                return
        super().edit_bank(action)

    def _paste_at(self, bounds, patch, flags):
        # The pointer can leave the canvas while confirming the palette.
        paste = super()._paste_at
        self._paste_colors(
            patch, self._clipboard_source, lambda: paste(bounds, patch, flags)
        )

    def _paste_colors(self, image, original, paste, *, whole=False):
        colors = self.display.colors
        pixels = bytes(image.data_ptr())
        indices = set(pixels)
        if any(i >= len(colors) for i in indices):
            self.show_message("THIS IMAGE USES COLORS OUTSIDE THE PROJECT PALETTE")
            return
        changed = [i for i in indices if i >= len(original) or colors[i] != original[i]]
        if not changed:
            paste()
            return
        message = (
            f"COLOR {changed[0]} IS DIFFERENT HERE."
            if len(changed) == 1
            else f"{len(changed)} COLORS ARE DIFFERENT HERE."
        )
        item = {"thumb": image_thumbnail(image, pixels), "indices": indices}
        target = (
            f"OVER IMAGE {self.index.value}"
            if whole
            else f"{image.width}X{image.height} PX"
        )
        dialog = Dialog(
            f"PASTE {target}?",
            Row(
                ResourceThumbnail(self.display, item),
                Column(
                    Label(message, height=7), Label("USE DESTINATION COLORS?", height=7)
                ),
                gap=self.theme.group_gap,
                align="center",
            ),
            ok="PASTE",
        )
        dialog.bind(accept=lambda _: paste())
        dialog.open(self.app)

    def paste_hint(self):
        hint = super().paste_hint()
        if self._clipboard and (bounds := self._paste_bounds()):
            x, y = bounds[:2]
            if x < 8 and y < 8:
                hint += "  " + self.tile_scope(0, 0)
        return hint

    def paint_in_map(self):
        self.root._state().finish_drags()
        stamp = self.stamp()
        if not stamp:
            return
        tilemap = self.app.screens["tilemap"]
        source = self.index.value
        x, y, w, h = stamp
        if x + w > 65536 or y + h > 65536:
            self.show_message("OUTSIDE TILEMAP TILE RANGE")
            return

        def paint():
            if self.app.back_stack:
                self.app.go_back()
            else:
                self.app.top_bar.tabs.value = "tilemap"
            if tilemap.imgsrc() != source:
                tilemap.change_source(source)
            tilemap.choose_stamp(stamp)
            tilemap.view.tool = "pencil"

        if tilemap.imgsrc() == source:
            paint()
            return
        body = Column(
            Label(f"USE IMAGE {source} INSTEAD OF IMAGE {tilemap.imgsrc()}?"),
            Label("THIS CHANGES THE ART FOR EVERY TILE ON THE MAP."),
        )
        if cells := tilemap.source_losses(source):
            body.add_child(
                Label(
                    f"{cells} WILL LOSE ALL OR PART OF A TILE.", color=self.theme.alert
                )
            )
        dialog = Dialog(
            f"CHANGE TILEMAP {tilemap.index.value}?",
            body,
            ok="CHANGE",
        )
        dialog.bind(accept=lambda _: paint())
        dialog.open(self.app)

    def stroke_finished(self, stroke, area, changed):
        # A completed stroke chooses the tile even if its color was unchanged.
        if not changed:
            self._remember_tile(*area)
        super().stroke_finished(stroke, area, changed)

    def _remember_tile(self, x, y, w, h):
        # A stroke covering several tiles needs an explicit selection.
        if x // 8 == (x + w - 1) // 8 and y // 8 == (y + h - 1) // 8:
            self.tile = x // 8, y // 8
        else:
            self.tile = None

    # Event handlers

    def __on_select_tile(self, _):
        self.root._state().finish_drags()
        if self.tile and not self.view.selection:
            x, y = self.tile
            self.view.tool = "select"
            self.view.selection = (x * 8, y * 8, 8, 8)
            self.view.reveal_units(*self.view.selection)

    def __on_edit(self, _, target):
        self._remember_tile(*target[1:])

    def on_update(self):
        stamp = self.stamp()
        # Opening a source can put a different tile under a stationary pointer.
        target = stamp
        if area := self.preview_selection():
            target = self.tiles_in(area)
        elif self.view.hover_unit:
            x, y = self.view.hover_unit
            target = (x // 8, y // 8, 1, 1)
        key = self.index.value, target
        if key != self._scope_key:
            self._scope_key = key
            if target:
                self.tile_hint.text = self.tile_scope(*target)
            else:
                self.tile_hint.text = (
                    "" if self.index.value else "TILE 0,0 FILLS NEW MAPS"
                )
        self.use_tile.enabled = bool(stamp)
        selected = self.deselect_button.visible
        self.select_tile.visible = bool(
            self.tile
            and not selected
            and (self.tile[0] + 1) * 8 <= self.resource.width
            and (self.tile[1] + 1) * 8 <= self.resource.height
        )
        self.tile_label.visible = not (selected or self.select_tile.visible)
        if stamp:
            self.tile_label.text = self._stamp_label(stamp)
        elif self.view.tool == "hand":
            self.tile_label.text = "DRAG TO PAN"
        else:
            self.tile_label.text = (
                "DRAG TO SELECT" if self.view.tool == "select" else "DRAW OR SELECT"
            )
        self.use_tile.text = (
            "USE TILES" if stamp and stamp[2:] != (1, 1) else "USE TILE"
        )

    def __on_view_pick(self, _, u, v):
        color = pyxel.images[self.index.value].pget(u, v)
        if color >= len(self.display.colors):
            self.show_message(f"COLOR {color} IS OUTSIDE THE PROJECT PALETTE")
            return
        self.palette.selected = color
        self.show_message(f"PICKED COLOR {color}", until_input=True)

    # Drawing

    def paint_brush(self, g, x, y, u, v):
        unit = self.view.unit
        g.rect(x, y, unit, unit, self.display.slots[self.color])
        view_frame(g, x, y, unit, unit)

    def paint_ink(self, g, x, y, w, h):
        theme = g.theme
        g.rect(x, y, 13, h, self.display.slots[self.color])
        g.vline(x + 13, y, h, theme.ink)
        label = str(self.color)
        g.text(
            x + 15 + (w - 15 - theme.text_width(label)) // 2, y + 4, label, theme.ink
        )
