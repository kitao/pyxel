from types import SimpleNamespace

import pytest
import pyxel
from pyxel.builder_next import sample
from pyxel.builder_next.screens import build_screens
from pyxel.builder_next.screens.common import THEME
from pyxel.builder_next.ui import Widget, raw_event


@pytest.fixture(autouse=True)
def art_colors():
    original = list(pyxel.colors)
    sample.prepare_colors()
    yield
    pyxel.colors[:] = original


def make_tree():
    root = Widget(width=480, height=360, theme=THEME)
    app = SimpleNamespace(screens={}, messages=[])
    app.not_in_mock = app.messages.append
    app.jump = lambda name, label: None
    app.open_resize = lambda screen: None
    app.go_back_from_import = lambda: None
    for name, screen in build_screens(app).items():
        screen.width, screen.height = 472, 315
        app.screens[name] = root.add_child(screen)
    return root, app


def test_every_screen_lays_out_and_draws():
    root, app = make_tree()
    target = pyxel.Image(480, 360)
    for name, screen in app.screens.items():
        for other in app.screens.values():
            other.visible = other is screen
        root.update([])
        root.draw(target)
        assert screen.children[0].width == 472, name
        assert screen.status()


def test_screens_follow_advanced_mode():
    root, app = make_tree()
    image = app.screens["image"]
    root.update([])
    assert image.size_label.visible and not image.size_button.visible
    image.adv = True
    assert image.size_button.visible and image.source.visible


def test_a_tool_choice_reaches_the_canvas_and_back():
    root, app = make_tree()
    root.update([])
    image = app.screens["image"]
    group = next(w for w in walk(image) if type(w).__name__ == "ToolGroup")
    image.view.tool = "pick"
    assert group.value == "pick"
    group.value = "pencil"
    assert image.view.tool == "pencil"


def walk(widget):
    yield widget
    for child in widget.children:
        yield from walk(child)


def test_selection_enables_the_clipboard_buttons():
    root, app = make_tree()
    image = app.screens["image"]
    root.update([])
    copy = next(
        w for w in walk(image.panel) if getattr(w, "hint", "") == "COPY (CTRL+C)"
    )
    assert not copy.enabled
    image.view.selection = (0, 0, 8, 8)
    assert copy.enabled


def test_events_reach_a_screen_through_the_tree():
    root, app = make_tree()
    for name, screen in app.screens.items():
        screen.visible = name == "sound"
    root.update([])
    sound = app.screens["sound"]
    x, y = sound.roll.screen_origin
    root.update([raw_event("pointer_move", x + 3, y + 3, pointer_id=("mouse",))])
    assert sound.roll.hover is not None
