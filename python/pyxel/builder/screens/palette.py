import pyxel

from .. import sample
from ..parts.chrome import InkWell, icon_button
from ..parts.icons import ICONS
from ..parts.views import PixelView
from ..ui import (
    Button,
    Column,
    Fill,
    Gap,
    HoldButton,
    Label,
    Link,
    NumberField,
    Panel,
    Row,
    Slider,
    ToolGroup,
    Widget,
)
from .common import (
    LEFT_WIDTH,
    THEME,
    Screen,
    canvas,
    image_paint,
    number,
    palette_panel,
    sub_label,
    two_columns,
    zoom_choice,
)

ARTWORK = slice(sample.ART, sample.ART + 16)


class Divider(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def preferred_size(self):
        return self.width, 1

    def on_draw(self, g):
        g.hline(0, 0, self.width, self.theme.muted)


# How many pixels of one image use a color, as a bar and a count.
class UsageBar(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   none

    def __init__(self, count, top, color, **kw):
        super().__init__(**kw)
        self.count, self.top, self.color = count, top, color

    def preferred_size(self):
        return self.width, self.theme.text_height

    def on_draw(self, g):
        theme = self.theme
        count = self.count()
        width = (self.width - 36) * count // max(1, self.top())
        if count:
            g.rect(0, 0, max(1, width), 5, self.color())
        g.text(width + 4 if count else 0, 0, f"{count} PX", theme.secondary)


class PaletteScreen(Screen):
    # Variables:
    #   adv
    #
    # Events:
    #   none

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.color = 12
        self.originals = list(pyxel.colors[ARTWORK])
        self.edited = self.originals
        self.usage = {}

        index = number(0, len(pyxel.images) - 1, "IMAGE TO PREVIEW")
        self.preview_index = index
        self.view = PixelView(
            self.image_size, image_paint(lambda: index.value), zoom=2, tool="pick"
        )
        zoom = zoom_choice([1, 2, 4], 2)
        zoom.bind(value=lambda _, z: setattr(self.view, "zoom", z))
        before = HoldButton("BEFORE", hint="HOLD TO SEE THE COLORS THE FILE HAD")
        before.bind(pressed=lambda _, down: self.show_before(down))

        tools = ToolGroup(
            [
                (
                    "pick",
                    ICONS["pick"],
                    "PICK A COLOR IN THE IMAGE TO EDIT IT, OR RIGHT-CLICK",
                ),
                ("hand", ICONS["hand"], "MOVE THE VIEW, OR RIGHT-DRAG"),
            ],
            value="pick",
        )
        tools.bind(value=lambda _, tool: setattr(self.view, "tool", tool))
        self.used_label = sub_label()
        preview = Panel(
            "PREVIEW",
            Row(tools, canvas(self.view)),
            header=[index, Fill(), before, zoom],
            footer=[self.used_label],
            width=LEFT_WIDTH,
        )

        self.palette = palette_panel(self.color)
        self.color_panel = self.make_color_panel()
        self.add_child(two_columns(preview, self.palette, self.color_panel))

        self.palette.grid.bind(selected=lambda _, i: self.select(i))
        self.view.bind(
            pick=lambda _, u, v: self.select(pyxel.images[index.value].pget(u, v))
        )
        self.select(self.color)

    # Public methods

    def select(self, color):
        self.color = color
        self.palette.grid.selected = color
        self.color_panel.title = f"COLOR {color}"
        pyxel.colors[sample.SPARE] = self.originals[color]
        self.show_rgb()

    def set_component(self, k, value):
        parts = [(self.rgb() >> 16) & 255, (self.rgb() >> 8) & 255, self.rgb() & 255]
        parts[k] = value
        self.set_rgb((parts[0] << 16) | (parts[1] << 8) | parts[2])

    def set_rgb(self, rgb):
        pyxel.colors[sample.ART + self.color] = rgb
        self.show_rgb()

    def show_before(self, down):
        if down:
            self.edited = list(pyxel.colors[ARTWORK])
            pyxel.colors[ARTWORK] = self.originals
        else:
            pyxel.colors[ARTWORK] = self.edited

    def status(self):
        a, b = self.originals[self.color], self.rgb()
        return f"PALETTE   COLOR {self.color}   {a:06X}" + (
            f" -> {b:06X}" if a != b else ""
        )

    # Helpers

    def make_color_panel(self):
        self.fields = {}
        rows = [
            Row(
                InkWell(
                    lambda g, x, y, w, h: g.rect(x, y, w, h, sample.SPARE),
                    hint="BEFORE",
                ),
                InkWell(
                    lambda g, x, y, w, h: g.rect(x, y, w, h, sample.ART + self.color),
                    hint="NOW",
                ),
                sub_label("BEFORE / NOW"),
            )
        ]

        for k, name in enumerate("RGB"):
            field = NumberField(
                0, chars=3, min=0, max=255, stepper=True, hint=f"{name}: 0-255"
            )
            slider = Slider(0, min=0, max=255, grow=1, hint=f"DRAG TO CHANGE {name}")
            field.bind(commit=lambda *_, k=k, f=field: self.set_component(k, f.value))
            slider.bind(commit=lambda *_, k=k, s=slider: self.set_component(k, s.value))
            self.fields[name] = (field, slider)
            rows.append(Row(Label(name, width=8), field, Gap(4), slider))
        self.hex = NumberField(0, chars=6, kind="hex", hint="SIX HEX DIGITS")
        self.hex.bind(commit=lambda *_: self.set_rgb(self.hex.value))
        rows.append(Row(Label("HEX"), self.hex))

        rows += [Divider(), Label("USED IN", height=THEME.text_height)]
        for k in range(len(pyxel.images)):
            link = Link(
                f"IMAGE {k}",
                color=THEME.secondary,
                hint=f"SHOW IMAGE {k}",
                width=30,
                height=THEME.text_height + 2,
            )
            link.bind(click=lambda _, k=k: setattr(self.preview_index, "value", k))
            bar = UsageBar(
                lambda k=k: self.counts()[k],
                lambda: max(self.counts()),
                lambda: sample.ART + self.color,
                grow=1,
            )
            rows.append(Row(link, Gap(4), bar, align="center"))

        self.revert = Button("REVERT", hint="BACK TO THE COLOR THE FILE HAD")
        self.revert.bind(click=lambda _: self.set_rgb(self.originals[self.color]))
        copy = icon_button("copy", "COPY THE COLOR")
        paste = icon_button("paste", "PASTE THE COLOR")
        for button in (copy, paste):
            button.bind(click=lambda b: self.not_in_mock(b.hint.split(" ")[0]))

        return Panel(
            f"COLOR {self.color}",
            Column(*rows, align="stretch"),
            footer=[copy, paste, Gap(), self.revert],
            foldable=True,
            grow=1,
        )

    def image_size(self):
        img = pyxel.images[self.preview_index.value]
        return img.width, img.height

    def counts(self):
        if self.color not in self.usage:
            self.usage[self.color] = [
                sum(
                    1
                    for y in range(img.height)
                    for x in range(img.width)
                    if img.pget(x, y) == self.color
                )
                for img in pyxel.images
            ]
        return self.usage[self.color]

    def rgb(self):
        return pyxel.colors[sample.ART + self.color]

    def show_rgb(self):
        rgb = self.rgb()
        for k, name in enumerate("RGB"):
            value = (rgb >> (16 - 8 * k)) & 255
            field, slider = self.fields[name]
            field.value = slider.value = value
        self.hex.value = rgb
        self.revert.enabled = rgb != self.originals[self.color]

    # Event handlers

    def on_update(self):
        counts = self.counts()
        index = self.preview_index.value
        self.used_label.text = (
            f"COLOR {self.color} IS USED BY {counts[index]} PX IN IMAGE {index}"
        )
