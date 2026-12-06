import pyxel
from pyxel.builder_next.ui import (
    Animation,
    Button,
    Column,
    Dialog,
    Fill,
    Gap,
    Label,
    Menu,
    NumberField,
    Property,
    Row,
    ScrollView,
    TextField,
    Widget,
    raw_event,
    sync,
)
from pyxel.builder_next.ui.events import Event

LEFT = pyxel.MOUSE_BUTTON_LEFT
RIGHT = pyxel.MOUSE_BUTTON_RIGHT


def mouse(kind, x, y, button=LEFT, **values):
    return raw_event(
        "pointer_" + kind,
        x,
        y,
        pointer_id=("mouse",),
        device="mouse",
        button=button,
        **values,
    )


def touch(kind, x, y, finger=1):
    return raw_event(
        "pointer_" + kind,
        x,
        y,
        pointer_id=("touch", finger),
        device="touch",
        button=LEFT,
    )


def key(k, **values):
    return [
        raw_event("key_down", key=k, **values),
        raw_event("key_up", key=k, **values),
    ]


def click(x, y, button=LEFT):
    return [mouse("down", x, y, button), mouse("up", x, y, button)]


def tree(*children, width=160, height=120):
    root = Widget(*children, width=width, height=height)
    root.update([])
    return root


class Probe(Widget):
    """Records the events it receives and takes every press."""

    def __init__(self, *children, take=True, **kw):
        super().__init__(*children, **kw)
        self.log = []
        self.take = take

    def _record(self, e):
        self.log.append((e.kind, e.x, e.y, e.pointer.id if e.pointer else None))
        return self.take

    on_pointer_down = on_pointer_move = on_pointer_up = on_pointer_cancel = _record

    def kinds(self):
        return [entry[0] for entry in self.log]


# Layout


def test_row_spaces_neighbors_by_kind_and_fill_pushes_to_the_end():
    label = Label("NAME")
    field = NumberField(1, chars=2)
    icon = Button(icon=["#"])
    end = Button("OK")
    row = Row(label, field, Gap(), icon, Fill(), end, width=150)
    tree(row)
    theme = row.theme
    assert field.x == label.width + theme.label_gap
    assert icon.x == field.x + field.width + theme.group_gap
    assert end.x + end.width == 150


def test_column_counts_the_shadow_above_as_air():
    upper, lower = Button("A"), Button("B")
    column = Column(upper, lower)
    tree(column)
    assert lower.y == upper.height + upper.air_below() + column.theme.row_gap


def test_children_never_exceed_the_box_and_align_self_stretches_one():
    tall = Widget(width=10, height=300)
    grown = Widget(width=10, height=300, align_self="stretch")
    free = Widget(height=None, grow=1, align_self="stretch")
    row = Row(tall, free, width=100, height=40)
    tree(row, Row(grown, width=20, height=30))
    assert tall.height == 40
    assert free.height == 40 and free.width > 0
    assert grown.height == 30


# Pointer routing


def test_button_clicks_on_release_inside_and_keeps_the_press_outside():
    button = Button("OK")
    root = tree(button)
    clicks = []
    button.bind(click=clicks.append)
    root.update([mouse("down", 5, 5), mouse("move", 100, 100)])
    assert button.pressed is False and clicks == []
    root.update([mouse("move", 6, 6), mouse("up", 6, 6)])
    assert clicks == [button]
    root.update([mouse("down", 5, 5), mouse("up", 100, 100)])
    assert clicks == [button]


def test_hiding_the_owner_cancels_its_press():
    probe = Probe(width=20, height=20)
    root = tree(probe)
    root.update([mouse("down", 5, 5)])
    probe.visible = False
    root.update([mouse("up", 5, 5)])
    assert probe.kinds() == ["pointer_down", "pointer_cancel"]


def test_events_reach_each_widget_in_its_own_pixels():
    probe = Probe(width=20, height=20)
    probe.x, probe.y = 30, 40
    probe.offset_x = 2.4  # drawn and hit 2 px to the right
    root = tree(probe)
    root.update([mouse("down", 32, 41)])
    assert probe.log[-1][:3] == ("pointer_down", 0, 1)
    root.update([mouse("up", 32, 41), mouse("down", 31, 41)])
    assert probe.kinds()[-1] == "pointer_up"


def test_double_click_counts_within_the_theme_frames():
    counts = []
    probe = Probe(width=20, height=20)
    probe.on_pointer_down = lambda e: counts.append(e.clicks) or True
    root = tree(probe)
    root.update(click(5, 5))
    root.update(click(5, 5))
    for _ in range(probe.theme.double_click_frames + 1):
        root.update([])
    root.update(click(5, 5))
    assert counts == [1, 2, 1]


def test_touch_drag_turns_into_a_scroll_and_cancels_the_button():
    button = Button("OK")
    content = Column(button, Widget(width=40, height=200))
    view = ScrollView(content, width=60, height=50)
    root = tree(view)
    clicks = []
    button.bind(click=clicks.append)
    x, y = button.screen_origin
    root.update([touch("down", x + 3, y + 3)])
    assert button.pressed
    root.update([touch("move", x + 3, y - 2)])
    assert not button.pressed and view.scroll_y == 0  # past the slop, no jump
    root.update([touch("move", x + 3, y - 12), touch("up", x + 3, y - 12)])
    assert view.scroll_y == 10
    assert clicks == []


def test_two_fingers_on_one_widget_both_reach_it():
    canvas = Probe(width=100, height=100)
    canvas.yields_to_scroll = False  # pinches and strokes are its own
    view = ScrollView(Column(canvas), width=80, height=80)
    root = tree(view)
    root.update([touch("down", 10, 10, 1), touch("down", 30, 30, 2)])
    root.update([touch("move", 5, 5, 1), touch("move", 40, 40, 2)])
    fingers = {entry[3] for entry in canvas.log if entry[0] == "pointer_move"}
    assert fingers == {("touch", 1), ("touch", 2)}
    assert view.scroll_x == view.scroll_y == 0


def test_mouse_buttons_choose_who_takes_the_press():
    context = []
    inner = Probe(width=20, height=20)
    outer = Probe(inner, width=40, height=40)
    outer.mouse_buttons = (LEFT, RIGHT)
    outer.on_pointer_down = lambda e: context.append(e.button) or True
    root = tree(outer)
    root.update(click(5, 5, RIGHT))
    root.update(click(5, 5))
    assert context == [RIGHT] and inner.kinds() == ["pointer_down", "pointer_up"]


# Keys and focus


def test_key_preview_runs_top_down_before_the_focus_and_keys_bubble_up():
    order = []
    field = TextField("AB", chars=4)
    panel = Probe(field, width=60, height=20)
    panel.on_key_preview = lambda e: order.append("preview") and False
    panel.on_key_down = lambda e: order.append("bubble") or True
    root = tree(panel)
    field.request_focus()
    root.update(key(pyxel.KEY_F1))
    assert order == ["preview", "bubble"]
    panel.on_key_preview = lambda e: True
    root.update(key(pyxel.KEY_F1))
    assert order == ["preview", "bubble"]


def test_tab_moves_focus_and_an_invalid_entry_keeps_it():
    first = NumberField(5, chars=2, min=0, max=9)
    second = NumberField(1, chars=2, min=0, max=9)
    root = tree(Row(first, second))
    first.request_focus()
    root.update(key(pyxel.KEY_TAB))
    assert second.focused
    root.update([raw_event("text", text="0")])
    assert second.focused
    second.draft = "99"
    root.update(key(pyxel.KEY_TAB))
    assert second.focused and second.value == 1


# Popups


def test_a_press_outside_a_transient_popup_closes_it_and_reaches_nothing():
    probe = Probe(width=160, height=120)
    anchor = Button("A")
    root = tree(probe, anchor)
    menu = Menu([(1, "ONE"), (2, "TWO")])
    menu.open(anchor)
    root.update(click(150, 110))
    assert not menu.is_open and probe.log == []


def test_modal_dialog_keeps_input_and_esc_dismisses_the_top_popup():
    anchor = Button("A")
    root = tree(anchor)
    dialog = Dialog("ASK", Label("SURE?"))
    dialog.open(anchor)
    root.update(click(1, 1))
    assert dialog.is_open
    root.update(key(pyxel.KEY_ESCAPE))
    assert not dialog.is_open


def test_submenu_chain_acts_as_one():
    anchor = Button("A")
    root = tree(anchor)
    menu = Menu([(1, "ONE"), (2, "TWO")])
    chosen = []
    menu.bind(select=lambda _, value: chosen.append(value))
    menu.open(anchor)
    root.update([])
    parent_item = menu.children[0]
    submenu = Menu([(3, "THREE")])
    submenu.open(parent_item, side="right")
    root.update([])
    px, py, pw, _ = parent_item.screen_rect
    assert submenu.x == px + pw and submenu.y == py
    # Hovering the parent menu still works while the submenu is open
    root.update([mouse("move", px + 2, menu.children[1].screen_rect[1] + 2)])
    assert menu.children[1].hovered
    # Pressing it closes only the submenu and chooses
    root.update(click(px + 2, menu.children[1].screen_rect[1] + 2))
    assert not submenu.is_open and chosen == [2]
    # A press outside the chain closes it all
    menu.open(anchor)
    root.update([])
    Menu([(3, "THREE")]).open(menu.children[0], side="right")
    root.update(click(150, 110))
    assert not menu.is_open and not root._state().layers


def test_context_menu_opens_at_a_point_and_stays_on_screen():
    area = Widget(width=160, height=120)
    root = tree(area)
    menu = Menu([(1, "CUT"), (2, "COPY")])
    menu.open(area, at=(150, 20))
    root.update([])
    assert menu.y == 21 and menu.x + menu.width <= 158


# Drag and drop


class Slot(Widget):
    def __init__(self, index, log, **kw):
        super().__init__(width=20, height=10, **kw)
        self.index, self.log = index, log

    def on_pointer_down(self, e):
        self.offer_drag(e, self.index)
        return True

    def on_drag_over(self, e):
        return e.source is not self

    def on_drop(self, e):
        self.log.append((e.data, self.index))
        return True


def test_dragging_one_item_onto_another_drops_its_data():
    log = []
    slots = [Slot(i, log) for i in range(3)]
    root = tree(Column(*slots, gap=0))
    root.update([mouse("down", 5, 2), mouse("move", 5, 6), mouse("move", 5, 25)])
    root.update([mouse("up", 5, 25)])
    assert log == [(0, 2)]


# Properties, animation, and drawing


def test_properties_notify_listeners_and_sync_keeps_two_equal():
    class Model(Widget):
        zoom = Property(1)

    a, b = Model(), Model()
    seen = []
    a.bind(zoom=lambda _, value: seen.append(value))
    sync(a, "zoom", b, "zoom")
    b.zoom = 4
    a.zoom = 2
    assert (a.zoom, b.zoom) == (2, 2) and seen == [4, 2]


def test_animation_moves_values_over_frames_and_completes():
    box = Widget(width=10, height=10)
    root = tree(box)
    done = []
    animation = Animation(duration=4, offset_x=8, opacity=0.0)
    animation.bind(complete=lambda _, widget: done.append(widget))
    animation.start(box)
    root.update([])
    root.update([])
    assert box.offset_x == 4 and done == []
    root.update([])
    root.update([])
    assert box.offset_x == 8 and box.opacity == 0 and done == [box]


def test_painter_draws_in_local_pixels_clipped_to_the_widget():
    class Dot(Widget):
        def on_draw(self, g):
            g.rect(-5, -5, 30, 30, 8)

    dot = Dot(width=4, height=3)
    dot.x, dot.y = 10, 20
    root = tree(dot, width=40, height=40)
    target = pyxel.Image(40, 40)
    target.cls(0)
    root.draw(target)
    lit = {(x, y) for y in range(40) for x in range(40) if target.pget(x, y) == 8}
    assert lit == {(x, y) for x in range(10, 14) for y in range(20, 23)}


def test_event_at_gives_local_coordinates():
    child = Widget(width=10, height=10)
    child.x, child.y = 7, 9
    tree(child)
    e = Event("pointer_down", screen_x=10, screen_y=10)
    assert (e.at(child).x, e.at(child).y) == (3, 1)
