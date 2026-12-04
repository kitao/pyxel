from .icons import ICONS
from .ui import (
    Button,
    DropDown,
    Label,
    NumberInput,
    Panel,
    ScrollBar,
    ScrollView,
    ToolGroup,
    Widget,
)


def label(parent, x, y, text, *, width=None, color=1, height=15):
    return parent.add_widget(
        Label(
            x,
            y,
            width if width is not None else max(1, len(text) * 4),
            height,
            text=text,
            color=color,
        )
    )


def button(
    parent,
    x,
    y,
    action,
    *,
    text="",
    icon=None,
    width=15,
    height=15,
    hint="",
    name="",
    primary=False,
    flat=False,
    cancel=False,
):
    b = parent.add_widget(
        Button(
            x,
            y,
            width,
            height,
            text=text,
            icon=ICONS[icon] if icon else None,
            name=name or icon or text,
            hint=hint,
            primary=primary,
            flat=flat,
            cancel=cancel,
        )
    )
    b.bind(on_release=lambda source: action())
    return b


def tool_group(parent, x, y, names, value, change, *, vertical=True):
    group = parent.add_widget(
        ToolGroup(x, y, [(k, ICONS[k]) for k in names], value=value, vertical=vertical)
    )
    group.bind(on_select=lambda _, k: change(k))
    return group


def number(
    parent,
    x,
    y,
    value,
    low,
    high,
    change,
    *,
    name="",
    width=17,
    base=10,
    step=True,
    decimals=0,
):
    n = parent.add_widget(
        NumberInput(
            x,
            y,
            width + (8 if step else 0),
            15,
            value=value,
            min=low,
            max=high,
            base=base,
            decimals=decimals,
            stepper=step,
            name=name,
        )
    )
    n.bind(on_commit=lambda _, v: change(v))
    return n


def choice(parent, x, y, values, current, change, *, width=31, name=""):
    dd = parent.add_widget(
        DropDown(x, y, width, 15, options=values, value=current, name=name, hint=name)
    )
    dd.bind(value=lambda _, v: change(v))
    return dd


class Surface(Widget):
    """A Builder-specific view supplies the content inside a standard widget."""

    def __init__(
        self, x, y, w, h, paint, *, action=None, finish=None, cancel=None, name=""
    ):
        super().__init__(x, y, w, h, name=name)
        self.paint = paint
        self.action, self.finish, self.cancel = action, finish, cancel
        self.interactive = self.focusable = bool(action)
        self.allow_scroll = not self.interactive
        self.pointer = None

    def on_draw(self, c):
        self.paint(c, self)

    def on_pointer_down(self, e):
        if self.action and self.pointer is None:
            self.request_focus()
            e.grab(self)
            self.pointer = e.pointer
            self.action(e, self)
            return True
        return False

    def on_pointer_move(self, e):
        if e.pointer == self.pointer:
            self.action(e, self)
            return True
        return False

    def on_pointer_up(self, e):
        if e.pointer == self.pointer:
            self.pointer = None
            if self.finish:
                self.finish(e, self)
        return True

    def on_pointer_cancel(self, e):
        if e.pointer != self.pointer:
            return
        self.pointer = None
        if self.cancel:
            self.cancel(e, self)


class Well(Widget):
    def on_draw(self, c):
        c.frame(0, 0, self.width, self.height, 13)


def viewport(
    parent,
    x,
    y,
    w,
    h,
    cw,
    ch,
    paint,
    action=None,
    *,
    name="",
    bars=True,
    finish=None,
    cancel=None,
):
    border = parent.add_widget(Well(x, y, w + 2, h + 2))
    view = border.add_widget(
        ScrollView(1, 1, w, h, content_width=cw, content_height=ch, name=name)
    )
    surface = view.add_widget(
        Surface(
            0,
            0,
            cw,
            ch,
            paint,
            action=action,
            finish=finish,
            cancel=cancel,
            name=name + ".content",
        )
    )
    if bars:
        parent.add_widget(ScrollBar(x + w + 4, y, 6, h + 2, view=view))
        parent.add_widget(ScrollBar(x, y + h + 4, w + 2, 6, view=view, vertical=False))
    return view, surface


class PanelColumn(Widget):
    paint_outset = (1, 1)
    overflow_shadow = True

    def layout(self):
        y = 0
        for panel in self.children:
            panel.y = y
            if panel.stretch and not panel.folded:
                panel.height = self.height - y
            y += panel.height + 4


def panel(parent, x, y, w, h, title, *, fold=False, fill=False):
    p = parent.add_widget(Panel(x, y, w, h, title=title, collapsible=fold, name=title))
    p.stretch = fill
    return p
