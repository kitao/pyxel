import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("play,stop", [(True, False), (True, True), (False, False)])
def test_mml_studio_native_request_consumption(play, stop):
    code = """
import runpy
import sys
from types import SimpleNamespace

import pyxel

play, stop = sys.argv[2] == "1", sys.argv[3] == "1"
window = SimpleNamespace(js_play=play, js_stop=stop, js_loop=False)
# Keep playback active throughout the child timeout.
for i in range(1, 5):
    setattr(window, f"js_ch{i}_mml", "T10 L1 C")
sys.modules["js"] = SimpleNamespace(window=window)

init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
callbacks = []


def run(update, draw):
    assert window.js_startup_complete is True
    callbacks.append(update)


pyxel.run = run

runpy.run_path(sys.argv[1])
assert window.js_startup_complete is True
assert len(callbacks) == 1
expected = play and not stop
assert all((pyxel.play_pos(i) is not None) == expected for i in range(4))
assert window.js_stop is False

if expected:
    window.js_loop = True
    callbacks[0]()
    assert callbacks[0].__self__.loop_enabled is True

    window.js_solo2 = True
    window.js_mute2 = True
    callbacks[0]()
    assert all(pyxel.channels[i].gain == 0 for i in range(4))

window.js_stop = True
callbacks[0]()
assert window.js_stop is False
assert all(pyxel.play_pos(i) is None for i in range(4))
"""
    _run_studio(code, "1" if play else "0", "1" if stop else "0")


def test_mml_studio_draws_progress_for_the_current_score():
    code = """
import runpy
import sys
from types import SimpleNamespace

import pyxel

window = SimpleNamespace(js_ch1_mml="T60 C4", js_ch2_mml="[C]", js_ch4_mml="T60 C2")
sys.modules["js"] = SimpleNamespace(window=window)
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
studio = runpy.run_path(sys.argv[1])
app = studio["app"]

# At 60 BPM a quarter note lasts one second. An infinite part wraps every five.
pyxel.play_pos = lambda i: (0, (0.5, 6.5, 0, 0.5)[i])
window.js_mute4 = True
app.update()
app.draw()
assert pyxel.pget(52, 2) == 8
assert pyxel.pget(32, 7) == 9
assert all(pyxel.pget(x, 12) == 1 for x in range(1, 99))
assert pyxel.pget(25, 17) == 5

# On the next play, the same elapsed time is a quarter of a half note.
window.js_ch1_mml = "T60 C2"
pyxel.init = lambda *args, **kwargs: None
studio["App"]().draw()
assert pyxel.pget(27, 2) == 8
assert pyxel.pget(52, 2) == 1
"""
    _run_studio(code)


def test_mml_studio_signals_startup_completion_after_mml_error():
    code = """
import runpy
import sys
from types import SimpleNamespace

import pyxel

window = SimpleNamespace(js_play=True, js_ch1_mml="T0")
sys.modules["js"] = SimpleNamespace(window=window)
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
try:
    runpy.run_path(sys.argv[1])
except Exception as error:
    assert type(error) is Exception
    assert str(error) == "MML:2: 'T' is below minimum 1"
else:
    raise AssertionError("Invalid tempo must fail during initial startup")
assert window.js_startup_complete is True
"""
    _run_studio(code)


def _run_studio(code, *args):
    source = Path(__file__).parents[2] / "web" / "mml-studio" / "mml_studio.py"
    result = subprocess.run(
        [sys.executable, "-B", "-c", code, str(source), *args],
        env={**os.environ, "SDL_AUDIODRIVER": "dummy"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Failed to initialize audio device" not in result.stdout
