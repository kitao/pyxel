import pytest
import pyxel
from pyxel.builder.ui import (
    Animation,
    Button,
    CellGrid,
    Column,
    Dialog,
    DropDown,
    Fill,
    Gap,
    Label,
    Menu,
    NumberField,
    Property,
    Row,
    ScrollView,
    Slider,
    Widget,
    raw_event,
    sync,
)
from pyxel.builder.ui.events import Event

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


# Records the pointer events it receives and takes every press
class Probe(Widget):
    def __init__(self, *children, **kw):
        super().__init__(*children, **kw)
        self.log = []

    def _record(self, e):
        self.log.append((e.kind, e.x, e.y, e.pointer.id if e.pointer else None))
        return True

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


def test_row_children_are_no_taller_than_the_row_and_align_self_stretches_one():
    tall = Widget(width=10, height=300)
    grown = Widget(width=10, height=300, align_self="stretch")
    free = Widget(height=None, grow=1, align_self="stretch")
    row = Row(tall, free, width=100, height=40)
    tree(row, Row(grown, width=20, height=30))
    assert tall.height == 40
    assert free.height == 40 and free.width > 0
    assert grown.height == 30


def test_a_hidden_child_casts_no_shadow_on_the_next_row():
    label, button = Label("A"), Button("B")
    below = Label("C")
    column = Column(Row(label, button), below)
    tree(column)
    with_button = below.y
    button.visible = False
    column.root.update([])
    assert below.y == with_button - button.air_below()


# Pointer routing


def test_event_at_gives_local_coordinates():
    child = Widget(width=10, height=10)
    child.x, child.y = 7, 9
    tree(child)
    e = Event("pointer_down", screen_x=10, screen_y=10)
    assert (e.at(child).x, e.at(child).y) == (3, 1)


def test_a_tree_larger_than_the_screen_takes_presses_anywhere_inside():
    button = Button("FAR")
    button.x, button.y = 300, 200
    clicks = []
    button.bind(click=clicks.append)
    root = tree(button, width=480, height=360)
    root.update(click(302, 202))
    assert clicks == [button]
    root.update(click(490, 202))
    assert clicks == [button]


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


def test_removing_a_pressed_subtree_releases_it_before_reuse():
    button = Button("OK")
    group = Column(button)
    root = tree(group)
    root.update([mouse("down", 3, 3)])
    assert button.pressed
    root.remove_child(group)
    assert not button.pressed
    clicked = []
    button.bind(click=clicked.append)
    root.add_child(group)
    root.update([mouse("up", 3, 3), *click(3, 3)])
    assert clicked == [button]
    with pytest.raises(ValueError):
        button.add_child(root)


def test_events_reach_each_widget_in_its_own_pixels():
    probe = Probe(width=20, height=20)
    probe.x, probe.y = 30, 40
    probe.offset_x = 2.4  # Drawn and hit 2 px to the right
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
    assert not button.pressed and view.scroll_y == 5 - view.theme.drag_distance
    root.update([touch("move", x + 3, y - 12), touch("up", x + 3, y - 12)])
    assert view.scroll_y == 15 - view.theme.drag_distance
    assert clicks == []


def test_two_fingers_on_one_widget_both_reach_it():
    canvas = Probe(width=100, height=100)
    canvas.yields_to_pan = False  # Pinches and strokes are its own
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


def test_hover_reaches_every_widget_under_the_mouse_as_it_moves():
    seen = []
    inner = Widget(width=20, height=20)
    outer = Widget(inner, width=40, height=40)
    inner.on_pointer_hover = lambda e: seen.append(("inner", e.x, e.y))
    outer.on_pointer_hover = lambda e: seen.append(("outer", e.x, e.y))
    inner.x = inner.y = 10
    root = tree(outer)
    root.update([mouse("move", 15, 12)])
    root.update([])
    root.update([mouse("move", 30, 30)])
    assert seen == [
        ("inner", 5, 2),
        ("outer", 15, 12),
        ("outer", 30, 30),
    ]


def test_grid_follows_the_mouse_from_cell_to_cell_without_a_press():
    grid = CellGrid(4, 4, 10, 10, lambda *args: None)
    root = tree(grid)
    hot = []
    for x in (5, 15, 25, 100):
        root.update([mouse("move", x, 5)])
        hot.append(grid.hot)
    assert hot == [0, 1, 2, None]


def test_a_second_touch_on_a_scrollbar_leaves_the_first_dragging():
    view = ScrollView(Widget(width=40, height=400), width=60, height=50)
    root = tree(view)
    bar = view.vbar
    bx, by = bar.screen_origin
    root.update([touch("down", bx + 2, by + 3, 1)])
    root.update([touch("down", bx + 2, by + 40, 2), touch("up", bx + 2, by + 40, 2)])
    root.update([touch("move", bx + 2, by + 13, 1)])
    assert view.scroll_y > 0


# Keys and focus


class KeyProbe(Widget):
    focusable = True

    def __init__(self, name, order, *children, **kw):
        super().__init__(*children, width=40, height=20, **kw)
        self.name, self.order = name, order
        self.previews = False

    def on_key_preview(self, e):
        self.order.append(("preview", self.name))
        return self.previews

    def on_key_down(self, e):
        self.order.append(("down", self.name))
        return False


def test_key_preview_runs_top_down_before_the_focus_and_keys_bubble_up():
    order = []
    leaf = KeyProbe("leaf", order)
    inner = KeyProbe("inner", order, leaf)
    outer = KeyProbe("outer", order, inner)
    root = tree(outer)
    leaf.request_focus()
    root.update(key(pyxel.KEY_F1))
    assert order == [
        ("preview", "outer"),
        ("preview", "inner"),
        ("down", "leaf"),
        ("down", "inner"),
        ("down", "outer"),
    ]

    order.clear()
    inner.previews = True
    root.update(key(pyxel.KEY_F1))
    assert order == [("preview", "outer"), ("preview", "inner")]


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


def test_a_number_out_of_range_shows_a_question_mark_and_stays_until_replaced():
    field = NumberField(300, chars=3, min=0, max=255)
    commits = []
    field.bind(commit=lambda _, value: commits.append(value))
    root = tree(field)
    assert field.format(field.value) == "?"
    field.request_focus()
    assert field.valid()
    root.update(key(pyxel.KEY_RETURN))
    assert not field.focused and field.value == 300 and commits == []
    field.request_focus()
    root.update([raw_event("text", text="12"), *key(pyxel.KEY_RETURN)])
    assert field.value == 12 and commits == [12]


def test_keys_keep_the_chosen_cell_in_view_inside_a_scroll_view():
    grid = CellGrid(100, 1, 10, 10, lambda *_: None, selected=0)
    view = ScrollView(grid, width=40, height=50)
    root = tree(view)
    grid.request_focus()
    for _ in range(10):
        root.update(key(pyxel.KEY_DOWN))
    top = grid.cell_rect(grid.selected)[1]
    assert view.scroll_y <= top and top + 10 <= view.scroll_y + view.view_height


def test_arrow_keys_start_from_the_first_cell_when_none_is_chosen():
    grid = CellGrid(9, 3, 10, 10, lambda *_: None)
    root = tree(grid)
    grid.request_focus()
    root.update(key(pyxel.KEY_DOWN))
    assert grid.selected == 0


def test_a_number_wider_than_its_field_shows_a_question_mark():
    assert NumberField(1234, chars=3).format(1234) == "?"
    assert NumberField(0x1FF, chars=2, kind="hex").format(0x1FF) == "?"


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
    clicks = []
    anchor.bind(click=clicks.append)
    root = tree(anchor)
    dialog = Dialog("ASK", Label("SURE?"))
    dialog.open(anchor)
    root.update(click(1, 1))
    assert dialog.is_open and clicks == []

    menu = Menu([(1, "ONE")])
    menu.open(dialog.ok_button)
    root.update(key(pyxel.KEY_ESCAPE))
    assert not menu.is_open and dialog.is_open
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


def test_long_menu_scrolls_to_its_selection_and_accepts_the_last_item():
    anchor = Button("FILES")
    root = tree(anchor)
    menu = Menu([(i, str(i)) for i in range(80)], selected=78)
    selected = []
    menu.bind(select=lambda _, value: selected.append(value))
    menu.open(anchor)
    root.update(key(pyxel.KEY_DOWN))
    item = menu.items[-1]
    x, y = item.screen_origin
    assert item.focused and 0 <= y < y + item.height <= root.height
    root.update(click(x + 2, y + 2))
    assert selected == [79]


def test_drop_down_commits_a_choice_that_changes_the_value():
    choice = DropDown([1, 2, 3], value=1)
    commits = []
    choice.bind(commit=lambda _, value: commits.append(value))
    root = tree(choice)
    choice.value = 2
    for value in (2, 3):
        root.update(click(2, 2))
        item = next(item for item in choice.menu.children if item.value == value)
        x, y = item.screen_origin
        root.update(click(x + 2, y + 2))
    assert choice.value == 3 and commits == [3]


def test_enter_accepts_a_dialog_whose_body_has_no_entry():
    anchor = Button("A")
    root = tree(anchor)
    results = []
    dialog = Dialog("ASK", Label("SURE?"))
    dialog.bind(
        accept=lambda _: results.append("accept"),
        cancel=lambda _: results.append("cancel"),
    )
    dialog.open(anchor)
    root.update(key(pyxel.KEY_RETURN))
    assert results == ["accept"]


def test_arrow_keys_in_an_empty_menu_do_nothing():
    anchor = Button("A")
    root = tree(anchor)
    menu = Menu([])
    menu.open(anchor)
    root.update(key(pyxel.KEY_DOWN))
    assert menu.is_open


# Controls


def test_pressing_the_slider_thumb_keeps_the_value_until_it_moves():
    slider = Slider(100, min=0, max=255, width=100)
    commits = []
    slider.bind(commit=lambda _, value: commits.append(value))
    root = tree(slider)
    thumb = int(95 * 100 / 255)
    for grip in range(5):
        root.update(click(thumb + grip, 7))
    assert slider.value == 100 and commits == []
    root.update(click(80, 7))
    assert slider.value == 209 and commits == [209]  # The thumb centered at 80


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


def test_replacing_one_animated_attribute_keeps_other_attributes_running():
    box = Widget()
    root = tree(box)
    Animation(duration=4, offset_x=8, offset_y=12).start(box)
    root.update([])
    Animation(duration=1, offset_x=20).start(box)
    for _ in range(3):
        root.update([])
    assert (box.offset_x, box.offset_y) == (20, 12)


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
