import pyxel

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
    ScrollView,
    Slider,
    ToolGroup,
    Widget,
)
from .common import (
    LEFT_WIDTH,
    THEME,
    PalettePanel,
    canvas,
    image_paint,
    number,
    sub_label,
    two_columns,
    zoom_choice,
)
from .editing import EditingScreen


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
        label = f"{count} PX"
        space = max(0, self.width - max(36, theme.text_width(label) + 4))
        width = space * count // max(1, self.top())
        if count:
            g.rect(0, 0, max(1, width), 5, self.color())
        g.text(width + 4 if count else 0, 0, label, theme.secondary)


class PaletteScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, display, **kw):
        super().__init__(app, **kw)
        self.display = display
        self.colors = display.colors
        self.originals = self.colors.copy()
        self.color = min(12, len(self.colors) - 1)
        self._before = False
        self._clipboard = None
        self.usage = {}

        index = number(0, len(pyxel.images) - 1, "IMAGE TO PREVIEW")
        self.preview_index = index
        self.view = PixelView(
            self.image_size,
            image_paint(display, lambda: pyxel.images[index.value]),
            zoom=2,
            tool="pick",
        )
        zoom = zoom_choice([1, 2, 4], 2)
        self.view.bind_zoom(zoom)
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

        self.palette = PalettePanel(display, self.color)
        self.color_panel = self.make_color_panel()
        self.add_child(two_columns(preview, self.palette, self.color_panel))

        self.palette.bind(selected=lambda _, i: self.select(i))
        self.view.bind(
            pick=lambda _, u, v: self.select(pyxel.images[index.value].pget(u, v))
        )
        self.bind(
            visible=lambda _, visible: (
                self.show_before(False) if self._before and not visible else None
            )
        )
        self.select(self.color)

    # Public methods

    def mark_saved(self):
        super().mark_saved()
        self.originals = self.colors.copy()
        self.select(self.color)

    def select(self, color):
        if not 0 <= color < len(self.colors):
            self.show_message(f"COLOR {color} IS OUTSIDE THE PROJECT PALETTE")
            return
        if color != self.color:
            self.cancel_gesture()
        self.color = color
        self.palette.selected = color
        self.color_panel.title = f"COLOR {color}"
        self.before_label.text = f"BEFORE #{self.originals[color]:06X}"
        self.show_rgb()

    def set_component(self, k, value):
        shift = 16 - 8 * k
        self.set_rgb((self.rgb() & ~(255 << shift)) | (value << shift))

    def set_rgb(self, rgb):
        self.apply_edit(self.color, self.colors[self.color], rgb)

    def restore_edit(self, color, rgb):
        self.colors[color] = rgb
        self.select(color)

    def cancel_gesture(self):
        for _, slider in self.fields.values():
            slider.cancel_drag()

    def show_before(self, down):
        self._before = down
        self.display.show(self.originals if down else self.colors)
        if not down:
            self.show_preview()

    def copy(self):
        self._clipboard = self.colors[self.color]
        self.paste.enabled = True

    def shortcut(self, e):
        if e.control and not e.alt:
            if e.key == pyxel.KEY_C:
                self.copy()
                return True
            if e.key == pyxel.KEY_V and self._clipboard is not None:
                self.set_rgb(self._clipboard)
                return True
        return super().shortcut(e)

    def view_fields(self):
        return (self.preview_index,)

    def status(self):
        a, b = self.originals[self.color], self.rgb()
        return f"PALETTE   COLOR {self.color}   {a:06X}" + (
            f" -> {b:06X}" if a != b else ""
        )

    # Helpers

    def make_color_panel(self):
        self.fields = {}
        self.before_label = sub_label()
        rows = [
            Row(
                self.before_label,
                InkWell(
                    lambda g, x, y, w, h: g.rect(
                        x, y, w, h, self.display.slots[self.color]
                    ),
                    hint="NOW",
                ),
                sub_label("NOW"),
            )
        ]

        for k, name in enumerate("RGB"):
            field = NumberField(
                0, chars=3, min=0, max=255, stepper=True, hint=f"{name}: 0-255"
            )
            slider = Slider(0, min=0, max=255, grow=1, hint=f"DRAG TO CHANGE {name}")
            field.bind(commit=lambda *_, k=k, f=field: self.set_component(k, f.value))
            slider.bind(
                value=lambda _, value, f=field: self.preview_rgb(f, value),
                commit=lambda _, value, k=k: self.set_component(k, value),
            )
            self.fields[name] = (field, slider)
            rows.append(Row(Label(name, width=8), field, Gap(4), slider))
        self.hex = NumberField(0, chars=6, kind="hex", hint="SIX HEX DIGITS")
        self.hex.bind(commit=lambda *_: self.set_rgb(self.hex.value))
        rows.append(Row(Label("HEX"), self.hex))

        rows += [Divider(), Label("USED IN", height=THEME.text_height)]
        usage_rows = []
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
                lambda: self.display.slots[self.color],
                grow=1,
            )
            usage_rows.append(Row(link, Gap(4), bar, align="center"))
        if len(usage_rows) > pyxel.NUM_IMAGES:
            rows.append(
                ScrollView(Column(*usage_rows), bars="v", framed=False, fit="x", grow=1)
            )
        else:
            rows.extend(usage_rows)

        self.revert = Button("REVERT", hint="BACK TO THE COLOR THE FILE HAD")
        self.revert.bind(click=lambda _: self.set_rgb(self.originals[self.color]))
        copy = icon_button("copy", "COPY THE COLOR")
        self.paste = icon_button("paste", "PASTE THE COLOR", enabled=False)
        copy.bind(click=lambda _: self.copy())
        self.paste.bind(click=lambda _: self.set_rgb(self._clipboard))

        return Panel(
            f"COLOR {self.color}",
            Column(*rows, gap=THEME.gap, align="stretch"),
            footer=[copy, self.paste, Gap(), self.revert],
            grow=1,
        )

    def image_size(self):
        img = pyxel.images[self.preview_index.value]
        return img.width, img.height

    def counts(self):
        if self.color not in self.usage:
            self.usage[self.color] = [
                bytes(img.data_ptr()).count(self.color) for img in pyxel.images
            ]
        return self.usage[self.color]

    def rgb(self):
        return self.colors[self.color]

    def preview_rgb(self, field, value):
        field.value = value
        self.show_preview()

    def show_preview(self):
        r, g, b = (slider.value for _, slider in self.fields.values())
        rgb = (r << 16) | (g << 8) | b
        self.hex.value = rgb
        if not self._before:
            colors = self.colors.copy()
            colors[self.color] = rgb
            self.display.show(colors)

    def show_rgb(self):
        rgb = self.rgb()
        for k, name in enumerate("RGB"):
            value = (rgb >> (16 - 8 * k)) & 255
            field, slider = self.fields[name]
            if not slider.dragging:
                field.value = slider.value = value
        self.show_preview()
        self.revert.enabled = rgb != self.originals[self.color]

    # Event handlers

    def on_update(self):
        counts = self.counts()
        index = self.preview_index.value
        self.used_label.text = (
            f"COLOR {self.color} IS USED BY {counts[index]} PX IN IMAGE {index}"
        )
