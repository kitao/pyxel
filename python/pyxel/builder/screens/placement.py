# Place a single file in a bank. A preview is private to the dialog, so even
# moving a transparent image across existing artwork leaves no trail.
import pyxel
from pyxel import pyxel_binding

from ..canvas import region
from ..parts.views import PixelView
from ..resources import clipped_tile_mask
from ..ui import (
    Button,
    CheckBox,
    Column,
    Dialog,
    Fill,
    Gap,
    HoldButton,
    Label,
    NumberField,
    Row,
    ScrollView,
)
from ..ui.controls import ENTER_KEYS
from .common import CANVAS, THEME, image_paint, number, sub_label, zoom_choice
from .file_picker import PathLabel
from .graphics import DIRECTIONS

# Both preview sizes show whole tiles at every zoom.
COMPACT = 192
CONTROLS_WIDTH = 150


def place_asset(app, path, pointer=None):
    app._state().finish_drags()
    tilemap = path.suffix.lower() == ".tmx"
    page = app.screens["tilemap" if tilemap else "image"]
    try:
        if tilemap:
            source = pyxel.Tilemap.from_tmx(str(path), 0)
            alpha = b""
        else:
            source, alpha = pyxel_binding._load_image_for_builder(
                str(path), page.display.colors
            )
    except Exception as err:  # noqa: BLE001 - Native loaders raise plain Exception.
        app.file_error("IMPORT", err)
        return

    tiles = app.screens["tilemap"]
    # The visible tile source can differ from the last Image tab.
    in_tileset = tiles.shown and not tilemap
    bank = tiles.imgsrc() if in_tileset else page.index.value
    origin = None
    if pointer and (page.shown or tiles.shown):
        x, y = pointer
        view = tiles.bank_view if in_tileset else page.view
        viewport = view.view.viewport
        ox, oy = viewport.screen_origin
        if viewport.shown and viewport.contains(x - ox, y - oy):
            ox, oy = view.screen_origin
            origin = view.unit_at(x - ox, y - oy)
            if origin and in_tileset:
                origin = origin[0] * view.cell, origin[1] * view.cell
    if origin is None and in_tileset:
        tx, ty, _, _ = tiles.source_stamp()
        if tx * 8 < tiles.bank().width and ty * 8 < tiles.bank().height:
            origin = tx * 8, ty * 8
    elif origin is None and page.shown:
        if page.view.selection:
            origin = page.view.selection[:2]
        else:
            view = page.view.view
            origin = view.scroll_x // page.view.unit, view.scroll_y // page.view.unit
    dialog = Placement(page, path.name, source, alpha, bank, origin or (0, 0))
    if dialog.open(app):
        dialog.center_preview()


class Placement(Dialog):
    # Variables:
    #   ok_enabled
    #
    # Events:
    #   accept
    #   cancel
    #   close

    def __init__(self, page, filename, source, alpha, bank, origin):
        self.editor = page
        self.source = source
        self.alpha = alpha if alpha and min(alpha) < 128 else None
        self.tilemap = isinstance(source, pyxel.Tilemap)
        self.banks = pyxel.tilemaps if self.tilemap else pyxel.images
        self.bank = number(bank, len(self.banks) - 1, "DESTINATION BANK")
        self.preview = None
        self.drag = None
        self._unit = None
        self._last = None
        self.left = self._coordinate(source.width)
        self.top = self._coordinate(source.height)
        self.clear = CheckBox(
            "SKIP TRANSPARENT",
            value=bool(self.alpha),
            visible=bool(self.alpha),
            hint="KEEP THE BACKGROUND WHERE OPACITY IS BELOW 50%",
        )
        self.snap = CheckBox("SNAP TO 8X8", visible=not self.tilemap)
        self.info = sub_label()
        self.result = Label()
        # Keep the position fields still as the crop or destination changes.
        self.missing = Label(visible=self.tilemap, color=page.theme.alert)
        self.references = sub_label(visible=not self.tilemap)
        self.keeps_flags = sub_label(visible=self.tilemap)
        cell = page.view.cell
        options = [1 / 8, 1 / 4, 1 / 2, 1, 2, 4] if self.tilemap else [1, 2, 4, 8, 16]
        # Leave room around small sprites while showing a sheet at bank scale.
        extent = max(source.width, source.height) * cell
        initial = max((z for z in options if z * extent <= 160), default=options[0])
        zoom = zoom_choice(options, initial)
        before = HoldButton("BEFORE", hint="HOLD TO SEE THE ORIGINAL BANK")
        self.canvas = PixelView(
            self.size,
            image_paint(
                page.display,
                lambda: self.banks[self.bank.value] if before.pressed else self.preview,
            ),
            cell=cell,
            zoom=zoom.value,
            tool="place",
            hint="DRAG OR ARROWS TO MOVE. RIGHT-DRAG TO PAN. ENTER TO IMPORT",
        )
        side = CANVAS if max(source.width, source.height) > COMPACT else COMPACT
        well = side + 2 + THEME.scroll_gap + THEME.track
        self.scroll = ScrollView(
            self.canvas,
            width=well,
            height=well,
            pan="right",
            unit=(self.canvas.unit, self.canvas.unit),
        )
        self.canvas.bind(
            stroke_begin=self._begin,
            stroke_move=self._move,
            stroke_end=self._end,
            stroke_cancel=self._cancel,
        )
        self.canvas.bind_zoom(zoom)
        zoom.bind(value=lambda *_: self.center_preview())
        self.bank.bind(value=lambda *_: self._reset())
        self.clear.bind(value=lambda *_: self._refresh())
        self.snap.bind(
            value=lambda *_: self._reset_limits((self.left.value, self.top.value))
        )
        reset = Button("ORIGIN", hint="PLACE AT 0,0")
        reset.bind(click=lambda _: self._position(0, 0))
        units = "TILES" if self.tilemap else "PX"
        controls = Column(
            sub_label("FILE"),
            PathLabel(filename),
            Label(f"{source.width}X{source.height} {units}"),
            sub_label("LAYER 0" if self.tilemap else "USES PROJECT COLORS"),
            Fill(),
            sub_label("DESTINATION"),
            Row(Label(page.bank_name), self.bank, Gap(), self.info),
            Row(Label("X"), self.left, Gap(), Label("Y"), self.top, Gap(), reset),
            self.snap,
            self.clear,
            Fill(),
            self.keeps_flags,
            self.missing,
            self.references,
            self.result,
            grow=1,
        )
        super().__init__(
            "IMPORT " + page.bank_name,
            Row(self.scroll, Gap(), controls, align="stretch"),
            width=well + THEME.group_gap + CONTROLS_WIDTH + 2 * (1 + THEME.pad_x),
            ok="IMPORT",
        )
        for item in (Fill(), Label("ZOOM"), zoom, Gap(), before):
            self.panel.header.add_child(item)
        self.bind(accept=self._place)
        self._reset(origin)

    def center_preview(self):
        x, y, w, h = self.canvas.selection
        self.canvas.center_on(x + w / 2, y + h / 2)

    def initial_focus(self):
        return self.canvas

    def size(self):
        bank = self.banks[self.bank.value]
        return bank.width, bank.height

    def _coordinate(self, length):
        field = NumberField(0, min=1 - length, max=0, chars=5, stepper=True)
        field.bind(commit=lambda *_: self._position(self.left.value, self.top.value))
        return field

    def _reset(self, origin=None):
        bank = self.banks[self.bank.value]
        w, h = self.size()
        if self.tilemap:
            self.keeps_flags.text = (
                "EXISTING CELL FLAGS KEPT"
                if self.bank.value in self.editor.flags.layers
                else ""
            )
            self._clipped = clipped_tile_mask(self.source, pyxel.images[bank.imgsrc])
        self.preview = region(bank, 0, 0, w, h)
        self._last = None
        self.info.text = f"{w}X{h}" + (
            f"   IMAGE {bank.imgsrc}" if self.tilemap else ""
        )
        # Fit a new drop. A later bank change keeps even a deliberate crop.
        if origin is None:
            origin = self.left.value, self.top.value
        else:
            origin = (
                min(origin[0], max(0, w - self.source.width)),
                min(origin[1], max(0, h - self.source.height)),
            )
        self._reset_limits(origin)
        if self.scroll.view_width:
            self.center_preview()

    def _reset_limits(self, origin):
        for field, extent, length in (
            (self.left, self.size()[0], self.source.width),
            (self.top, self.size()[1], self.source.height),
        ):
            step = 8 if self.snap.value else 1
            field.step_size = step
            field.min = -((length - 1) // step) * step
            field.max = ((extent - 1) // step) * step
        self._position(*origin)

    def _position(self, x, y):
        self._locate(x, y)
        if self.scroll.view_width and self.scroll.view_height:
            self.canvas.reveal_units(*self.canvas.selection)

    def _locate(self, x, y):
        for field, value in ((self.left, x), (self.top, y)):
            value = round(value / field.step_size) * field.step_size
            field.value = max(field.min, min(field.max, value))
        self._refresh()

    def _refresh(self):
        source = self.source
        dest = self.banks[self.bank.value]
        if self._last:
            x, y, w, h = self._last
            self.preview.blt(x, y, dest, x, y, w, h)
        left, top = self.left.value, self.top.value
        x, y = max(0, left), max(0, top)
        u, v = x - left, y - top
        w, h = (
            min(source.width - u, dest.width - x),
            min(source.height - v, dest.height - y),
        )
        self.preview.blt(x, y, source, u, v, w, h)
        if self.clear.value:
            self._restore_clear(dest, x, y, u, v, w, h)
        self._last = self.canvas.selection = x, y, w, h
        clipped = (w, h) != (source.width, source.height)
        self.result.text = ("CROPPED TO " if clipped else "PLACE ") + f"{w}X{h}"
        self.result.color = self.editor.theme.alert if clipped else None
        if self.tilemap:
            count = 0
            for row in range(v, v + h):
                start = row * source.width + u
                count += self._clipped.count(1, start, start + w)
            unit = "CELL" if count == 1 else "CELLS"
            self.missing.text = (
                f"{count} {unit} CLIPPED BY IMAGE {dest.imgsrc}" if count else ""
            )
        else:
            scope = self.editor.tile_scope(
                *self.editor.tiles_in(self._last), bank=self.bank.value
            )
            self.references.text = f"AREA  {scope}"

    def _restore_clear(self, dest, x, y, u, v, w, h):
        original = dest.data_ptr()
        pixels = self.preview.data_ptr()
        for row in range(h):
            start = (v + row) * self.source.width + u
            offset = (y + row) * dest.width + x
            for i, alpha in enumerate(self.alpha[start : start + w]):
                if alpha < 128:
                    pixels[offset + i] = original[offset + i]

    def _begin(self, _, tool, unit, constrain):
        x, y = self.left.value, self.top.value
        self.drag = x, y
        if (
            x <= unit[0] < x + self.source.width
            and y <= unit[1] < y + self.source.height
        ):
            self.offset = unit[0] - x, unit[1] - y
        else:
            self.offset = 0, 0
        self._unit = None
        self._move(None, unit)

    # The view scrolls only at its edge. Scrolling to show the art would move
    # it again under a still pointer.
    def _move(self, _, unit):
        if unit != self._unit:
            self._unit = unit
            self._locate(unit[0] - self.offset[0], unit[1] - self.offset[1])

    def _end(self, _):
        self.drag = None

    def _cancel(self, _):
        self._position(*self.drag)
        self.drag = None

    def on_key_preview(self, e):
        # Review the new position (including any crop) before accepting it.
        state = self.root._state()
        if (
            e.key in ENTER_KEYS
            and state.focus in (self.bank, self.left, self.top)
            and not state.focus.untouched()
        ):
            if state.commit_focus():
                state.set_focus(self.canvas)
            return True
        return False

    def on_key_down(self, e):
        if e.key == pyxel.KEY_ESCAPE and self.canvas.cancel_drag():
            return True
        if e.key in DIRECTIONS and not (e.control or e.alt):
            dx, dy = DIRECTIONS[e.key]
            step = 8 if self.snap.value or e.shift else 1
            self._position(self.left.value + dx * step, self.top.value + dy * step)
            return True
        return super().on_key_down(e)

    def _place(self, _):
        page = self.editor
        page.app.top_bar.tabs.value = "tilemap" if self.tilemap else "image"
        area = self.canvas.selection
        page.place(self.bank.value, area, region(self.preview, *area))
