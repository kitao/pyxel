import subprocess
import sys

import pytest
import pyxel
from _assertions import raises_exact  # type: ignore[reportMissingImports]


@pytest.fixture(autouse=True)
def restore_dimensions():
    yield
    pyxel.resize(160, 120)


class TestResize:
    def test_updates_width_height(self):
        pyxel.resize(320, 240)
        assert pyxel.width == 320
        assert pyxel.height == 240

    def test_updates_screen_canvas(self):
        pyxel.resize(320, 240)
        assert pyxel.screen.width == 320
        assert pyxel.screen.height == 240

    def test_multiple_resizes(self):
        pyxel.resize(320, 240)
        assert (pyxel.width, pyxel.height) == (320, 240)
        pyxel.resize(64, 64)
        assert (pyxel.width, pyxel.height) == (64, 64)
        pyxel.resize(128, 96)
        assert (pyxel.width, pyxel.height) == (128, 96)

    def test_draw_at_new_bounds(self):
        pyxel.resize(320, 240)
        pyxel.pset(319, 239, 7)
        assert pyxel.pget(319, 239) == 7

        pyxel.resize(64, 48)
        pyxel.pset(63, 47, 7)
        assert pyxel.pget(63, 47) == 7

    def test_clears_screen_contents(self):
        pyxel.cls(7)
        assert pyxel.pget(0, 0) == 7

        pyxel.resize(80, 60)
        assert pyxel.pget(0, 0) == 0

    def test_resets_clip_rect(self):
        pyxel.cls(0)
        pyxel.clip(10, 10, 20, 20)
        pyxel.pset(0, 0, 7)
        assert pyxel.screen.data_ptr()[0] == 0
        pyxel.resize(80, 60)
        pyxel.pset(0, 0, 7)
        assert pyxel.pget(0, 0) == 7

    def test_resets_camera(self):
        pyxel.cls(0)
        pyxel.camera(50, 50)
        pyxel.pset(0, 0, 7)
        assert pyxel.pget(0, 0) == 0
        pyxel.resize(80, 60)
        pyxel.pset(0, 0, 7)
        assert pyxel.pget(0, 0) == 7

    def test_zero_width_raises(self):
        with raises_exact(ValueError, "width and height must be greater than 0"):
            pyxel.resize(0, 120)

    def test_zero_height_raises(self):
        with raises_exact(ValueError, "width and height must be greater than 0"):
            pyxel.resize(160, 0)

    def test_negative_raises_overflow(self):
        with raises_exact(OverflowError, "number too small to fit in target type"):
            pyxel.resize(-1, 120)
        with raises_exact(OverflowError, "number too small to fit in target type"):
            pyxel.resize(160, -1)


def test_resize_rejects_oversized_screen_without_changing_state():
    code = """
import pyxel

pyxel.init(8, 8, headless=True)
try:
    pyxel.resize(65536, 65536)
except ValueError as exc:
    assert str(exc) == "width and height are too large"
else:
    raise AssertionError("oversized resize succeeded")
assert pyxel.width == 8 and pyxel.height == 8
assert pyxel.screen.width == 8 and pyxel.screen.height == 8
"""

    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
