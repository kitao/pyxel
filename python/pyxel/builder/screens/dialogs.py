import pyxel

from .. import sample
from ..ui import CellGrid, Column, Dialog, Fill, Gap, Label, NumberField, Row, Widget
from .common import THEME, sub_label


class CountsDialog(Dialog):
    # Variables:
    #   ok_enabled
    #
    # Events:
    #   accept
    #   cancel
    #   close

    def __init__(self, app):
        self.app = app
        self.limits = resource_counts()
        self.fields = {}
        rows = []
        for kind, count, low, high in self.limits:
            field = NumberField(
                count,
                chars=3,
                min=low,
                max=high,
                stepper=True,
                hint=f"NUMBER OF {kind} ({low}-{high})",
            )
            field.bind(value=lambda *_: self.__on_field_change())
            self.fields[kind] = field
            rows.append(Row(Label(kind), Fill(), field))

        width = 2 * THEME.long_width + THEME.gap + 2 * (1 + THEME.pad_x)
        super().__init__("COUNTS", Column(*rows), ok="APPLY", width=width)
        self.ok_enabled = False
        self.bind(accept=lambda _: app.not_in_mock("CHANGING THE COUNTS"))

    def __on_field_change(self):
        self.ok_enabled = any(
            self.fields[kind].value != count for kind, count, _, _ in self.limits
        )


# The image at 1/4 with the old and new extents framed.
class ResizePreview(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    SCALE = 4

    def __init__(self, dialog, **kw):
        super().__init__(**kw)
        self.dialog = dialog

        # The image does not change while the modal dialog is open
        img = dialog.image()
        s = self.SCALE
        self.picture = pyxel.Image(max(1, img.width // s), max(1, img.height // s))
        for y in range(self.picture.height):
            for x in range(self.picture.width):
                self.picture.pset(x, y, img.pget(x * s, y * s))

    def on_draw(self, g):
        theme = self.theme
        d = self.dialog
        s = self.SCALE
        img = d.image()
        ow, oh = img.width, img.height
        w, h = d.new_size()
        ax, ay = d.keep.selected % 3, d.keep.selected // 3

        # Where the old image sits in the new one; the preview starts at
        # whichever of the two reaches further up and left
        offx, offy = (w - ow) * ax // 2, (h - oh) * ay // 2
        ox, oy = max(0, offx) // s, max(0, offy) // s
        nx, ny = max(0, -offx) // s, max(0, -offy) // s

        g.rect(0, 0, self.width, self.height, theme.face)
        sample.art_pal(g)
        g.blt(ox, oy, self.picture, 0, 0, self.picture.width, self.picture.height)
        g.pal()
        g.rectb(ox, oy, ow // s, oh // s, theme.muted)
        g.rectb(nx, ny, w // s, h // s, theme.ink)


class ResizeDialog(Dialog):
    # Variables:
    #   ok_enabled
    #
    # Events:
    #   accept
    #   cancel
    #   close

    def __init__(self, screen):
        self.screen = screen
        img = self.image()
        self.width_field = NumberField(
            img.width,
            chars=4,
            min=8,
            max=1024,
            stepper=True,
            hint="WIDTH IN PX (8-1024)",
        )
        self.height_field = NumberField(
            img.height,
            chars=4,
            min=8,
            max=1024,
            stepper=True,
            hint="HEIGHT IN PX (8-1024)",
        )
        self.keep = CellGrid(
            9,
            3,
            10,
            10,
            self._paint_anchor,
            selected=0,
            cell_hint=lambda i: "WHICH SIDE STAYS IN PLACE",
        )
        self.preview = ResizePreview(self, width=150, height=96)
        self.adds, self.cuts = Label(), sub_label()

        body = Column(
            Row(
                Label("WIDTH"),
                self.width_field,
                sub_label("PX"),
                Gap(),
                Label("HEIGHT"),
                self.height_field,
                sub_label("PX"),
            ),
            Row(
                Label("KEEP", height=THEME.text_height),
                Gap(10),
                self.keep,
                Gap(14),
                self.preview,
            ),
            self.adds,
            self.cuts,
            Label(tilemap_users(screen.index.value)),
        )
        super().__init__(
            f"RESIZE IMAGE {screen.index.value}", body, ok="RESIZE", width=249
        )

        for field in (self.width_field, self.height_field):
            field.bind(value=lambda *_: self.__on_size_change())
        self.bind(accept=lambda _: screen.not_in_mock("RESIZE"))
        self.__on_size_change()

    def image(self):
        return pyxel.images[self.screen.index.value]

    def new_size(self):
        return self.width_field.value, self.height_field.value

    # Event handlers

    def __on_size_change(self):
        img = self.image()
        w, h = self.new_size()
        aw, ah = max(0, w - img.width), max(0, h - img.height)
        cw, ch = max(0, img.width - w), max(0, img.height - h)
        self.adds.text = (
            f"ADDS {aw} PX ACROSS, {ah} PX DOWN" if aw or ah else "ADDS NOTHING"
        )
        self.cuts.text = (
            f"CUTS {cw} PX ACROSS, {ch} PX DOWN" if cw or ch else "CUTS NOTHING"
        )
        self.cuts.color = sample.LOSS_COLOR if cw or ch else THEME.secondary
        self.ok_enabled = (w, h) != (img.width, img.height)

    # Drawing

    def _paint_anchor(self, g, i, x, y, w, h, state):
        theme = g.theme
        g.frame(x, y, 9, 9, theme.ink, theme.ink if state.selected else theme.face)


def resource_counts():
    used_images = [tm.imgsrc for tm in pyxel.tilemaps if isinstance(tm.imgsrc, int)]
    used_sounds = sample.used_sounds()
    used_tones = [t for sound in pyxel.sounds for t in sound.tones]
    return [
        ("COLORS", 16, 1, 240),
        ("IMAGES", len(pyxel.images), max(used_images, default=0) + 1, 16),
        ("TILEMAPS", len(pyxel.tilemaps), 1, 16),
        ("SOUNDS", len(pyxel.sounds), max(used_sounds, default=0) + 1, 256),
        ("MUSICS", len(pyxel.musics), 1, 16),
        ("CHANNELS", len(pyxel.channels), 1, 16),
        ("TONES", len(pyxel.tones), max(used_tones, default=0) + 1, 16),
    ]


# Which tilemaps take their tiles from image index
def tilemap_users(index):
    users = [
        k
        for k, tm in enumerate(pyxel.tilemaps)
        if isinstance(tm.imgsrc, int) and tm.imgsrc == index
    ]
    if not users:
        return "NO TILEMAP USES TILES FROM THIS IMAGE"
    if len(users) == 1:
        return f"TILEMAP {users[0]} USES TILES FROM THIS IMAGE"
    if len(users) <= 4:
        names = ", ".join(str(k) for k in users)
        return f"TILEMAPS {names} USE TILES FROM THIS IMAGE"
    return f"{len(users)} TILEMAPS USE TILES FROM THIS IMAGE"
