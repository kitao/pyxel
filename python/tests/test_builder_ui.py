from hashlib import sha256

import pyxel
from pyxel.builder.icons import ICONS
from pyxel.builder.ui import (
    Button,
    InputEvent,
    NumberInput,
    ScrollView,
    SplitButton,
    TextInput,
    Widget,
)


def test_compound_controls_match_the_reference_pixels():
    root = Widget(0, 0, 80, 48)
    root.add_widget(SplitButton(4, 4, 31, 15, icon=ICONS["open"]))
    root.add_widget(SplitButton(37, 4, 31, 15, icon=ICONS["save"]))
    root.add_widget(NumberInput(33, 32, 25, 15, value=0, min=0, max=7, stepper=True))
    target = pyxel.Image(root.width, root.height)
    target.cls(7)
    root.draw(target)

    def digest(left, top, right, bottom):
        pixels = b"".join(
            pyxel.colors[target.pget(x, y)].to_bytes(3, "big")
            for y in range(top, bottom)
            for x in range(left, right)
        )
        return sha256(pixels).hexdigest()

    assert (
        digest(4, 4, 68, 20)
        == "5b568e1e2270806167711b1a19f313c6e9da4788418e1afe5a4474341178223c"
    )
    assert (
        digest(33, 32, 58, 47)
        == "89adcee0e796dac4e7f22ac6416c9345e50c823db161209f86968db1aa834b73"
    )


def test_detach_during_press_cancels_just_that_touch():
    root = Widget(0, 0, 48, 20)
    first = root.add_widget(Button(0, 0, 15, 15))
    second = root.add_widget(Button(16, 0, 15, 15))
    released = []
    first.bind(pressed=lambda w, value: root.remove_widget(w) if value else None)
    second.bind(on_release=released.append)

    def touch(kind, p, x):
        return InputEvent(
            kind, pointer=p, device="touch", button=pyxel.MOUSE_BUTTON_LEFT, x=x, y=6
        )

    root.update([touch("pointer_down", 9, 20), touch("pointer_down", 8, 4)])
    assert not first.pressed and second.pressed
    root.update([touch("pointer_up", 8, 4), touch("pointer_up", 9, 20)])
    assert released == [second]
    assert not second.pressed


def test_stepper_holds_the_last_step_until_release():
    root = Widget(0, 0, 40, 20)
    field = root.add_widget(
        NumberInput(0, 0, 25, 15, value=1, min=0, max=20, stepper=True)
    )
    lower = field.arrows[1]
    point = {"x": 20, "y": 10, "button": pyxel.MOUSE_BUTTON_LEFT}
    root.update([InputEvent("pointer_down", **point)])
    assert field.value == 0 and lower.pressed
    root.update([InputEvent("pointer_up", **point)])
    assert not lower.pressed
    root.update([InputEvent("pointer_down", **point)])
    assert not lower.pressed
    root.update([InputEvent("pointer_up", **point)])
    root.update([InputEvent("wheel", x=4, y=4, dy=1, shift=True)])
    assert field.value == 10


def test_parent_can_suppress_activation():
    root = Widget(0, 0, 24, 20)
    button = root.add_widget(Button(0, 0, 15, 15))
    released = []
    button.bind(on_release=released.append)
    button.request_focus()
    root.on_key_preview = lambda e: e.key == pyxel.KEY_SPACE
    root.update(
        [
            InputEvent("key_down", key=pyxel.KEY_SPACE),
            InputEvent("key_up", key=pyxel.KEY_SPACE),
        ]
    )
    assert not released


def test_taps_use_event_time_and_exclude_chords_holds_and_travel():
    root = Widget(0, 0, 32, 24)
    target = root.add_widget(Widget(0, 0, 24, 16))
    target.interactive = True
    counts = []
    target.on_pointer_down = lambda e: e.grab(target) or True
    target.on_pointer_up = lambda e: counts.append(e.clicks)

    def touch(kind, time, finger=1, x=6):
        return InputEvent(
            "pointer_" + kind, pointer=finger, device="touch", x=x, y=4, time=time
        )

    # A slow frame can contain events from both sides of the double-click timeout.
    root.update(
        [
            touch("down", 1.00),
            touch("up", 1.02),
            touch("down", 1.50),
            touch("up", 1.52),
            touch("down", 1.60, 2),
            touch("up", 1.62, 2),
            touch("down", 2.0),
            touch("up", 3.0),
            touch("down", 3.1),
            touch("up", 3.2, x=18),
            touch("down", 4.0),
            touch("down", 4.01, 2),
            touch("up", 4.02),
            touch("up", 4.03, 2),
            touch("down", 4.1),
            touch("up", 4.11),
        ],
        dt=0,
    )
    assert counts == [1, 1, 2, 0, 0, 0, 0, 1]


def test_hover_retargets_after_layout_and_cancel_keeps_last_contact():
    root = Widget(0, 0, 100, 64)
    first = root.add_widget(Widget(10, 10, 24, 24))
    second = root.add_widget(Widget(45, 10, 24, 24))
    events = []
    for child in (first, second):
        child.interactive = True
        child.on_pointer_down = lambda e, w=child: e.grab(w) or True
        child.on_pointer_enter = lambda e, w=child: events.append(("enter", w))
        child.on_pointer_leave = lambda e, w=child: events.append(("leave", w))
    root.update([InputEvent("pointer_move", x=12, y=17)])
    first.x, second.x = second.x, first.x
    root.update([])
    root.update([])
    assert events == [("enter", first), ("leave", first), ("enter", second)]

    cancelled = []
    second.on_pointer_cancel = lambda e: cancelled.append(
        (e.device, e.pointer, e.x, e.y)
    )
    root.update(
        [
            InputEvent("pointer_down", device="touch", pointer=9, x=13, y=11),
            InputEvent("pointer_move", device="touch", pointer=9, x=18, y=19),
        ]
    )
    root.router.open(Widget(0, 0, 30, 30))
    assert cancelled == [("touch", 9, 8, 9)]


def test_cancel_role_survives_caption_changes():
    root = Widget(0, 0, 100, 24)
    field = root.add_widget(NumberInput(0, 0, 25, 15, value=2, min=0, max=9))
    cancel = root.add_widget(Button(40, 0, 30, 15, text="Back", cancel=True))
    calls = []
    cancel.bind(on_release=calls.append)
    field.request_focus()
    field.begin()
    root.update([InputEvent("text", text="99")])
    root.update(
        [InputEvent("pointer_down", x=45, y=6), InputEvent("pointer_up", x=45, y=6)]
    )
    assert calls == [cancel]
    assert field.value == 2


def test_nested_scroll_uses_release_position_and_preserves_the_active_edit():
    root = Widget(0, 0, 150, 70)
    old = root.add_widget(TextInput(95, 0, 50, 25, value="a"))
    vertical = root.add_widget(ScrollView(0, 0, 85, 65, content_height=140))
    horizontal = vertical.add_widget(ScrollView(0, 0, 80, 50, content_width=140))
    new = horizontal.add_widget(TextInput(5, 2, 70, 42, value="b"))
    old.request_focus()
    root.update([InputEvent("text", text="draft")])
    root.update(
        [
            InputEvent("pointer_down", device="touch", pointer=1, x=20, y=30),
            InputEvent("pointer_up", device="touch", pointer=1, x=20, y=17),
        ]
    )
    assert (vertical.scroll_y, horizontal.scroll_x) == (13, 0)
    assert root.router.focus is old
    assert (old.value, old.draft, new.draft) == ("a", "draft", None)
    root.update(
        [
            InputEvent("pointer_down", device="touch", pointer=2, x=20, y=17),
            InputEvent("pointer_up", device="touch", pointer=2, x=20, y=17),
        ]
    )
    assert root.router.focus is new
    assert (old.value, new.draft) == ("draft", "b")


def test_wheeling_a_different_field_validates_the_current_edit_first():
    root = Widget(0, 0, 100, 24)
    editing = root.add_widget(NumberInput(0, 0, 25, 15, value=2, min=0, max=9))
    bank = root.add_widget(NumberInput(30, 0, 25, 15, value=0, stepper=True))
    values = []
    bank.bind(on_commit=lambda _, value: values.append((value, editing.value)))
    editing.request_focus()
    wheel = InputEvent("wheel", x=32, y=3, dy=1)
    root.update([InputEvent("text", text="99"), wheel])
    assert editing.invalid and bank.value == 0
    root.update([InputEvent("replace_text", text="6", caret=1), wheel])
    assert values == [(1, 6)]
