import pytest
import pyxel
from pyxel.builder import app as builder_app
from pyxel.builder import sample


@pytest.fixture
def app(monkeypatch):
    colors = list(pyxel.colors)
    monkeypatch.setattr(pyxel, "init", lambda *args, **kw: None)
    monkeypatch.setattr(sample, "load", sample.prepare_colors)
    app = builder_app.App()
    app.update([])
    yield app
    pyxel.colors[:] = colors


def test_run_gives_pyxel_separate_update_and_draw(app, monkeypatch):
    calls = []
    monkeypatch.setattr(pyxel, "run", lambda update, draw: calls.append((update, draw)))
    app.run()
    assert calls == [(app.update, app.draw)]


def test_turning_advanced_off_leaves_tone_and_the_way_back_to_it(app):
    app.set_adv(True)
    app.switch("tone")
    app.screens["tone"].open_sound(0)
    assert app.current == "sound" and app.top_bar.back.visible
    app.set_adv(False)
    assert app.current == "sound" and not app.top_bar.back.visible
    app.go_back()
    assert app.current == "sound" and app.top_bar.tabs.value == "sound"


def test_turning_advanced_off_on_tone_returns_to_sound_without_a_way_back(app):
    app.set_adv(True)
    app.switch("sound")
    app.screens["sound"].open_tone()
    assert app.current == "tone" and app.top_bar.back.visible
    app.set_adv(False)
    assert app.current == "sound" and not app.top_bar.back.visible


def test_import_returns_to_images_after_advanced_is_turned_off(app):
    app.set_adv(True)
    app.switch("palette")
    app.top_bar.open.dispatch("select", "import")
    assert app.current == "import"
    app.set_adv(False)
    app.go_back_from_import()
    assert app.current == "image"
