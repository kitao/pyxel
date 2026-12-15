import os
import subprocess
import sys

import pytest
import pyxel
from _assertions import raises_exact  # type: ignore[reportMissingImports]

_COLOR_NAMES = [
    "BLACK",
    "NAVY",
    "PURPLE",
    "GREEN",
    "BROWN",
    "DARK_BLUE",
    "LIGHT_BLUE",
    "WHITE",
    "RED",
    "ORANGE",
    "YELLOW",
    "LIME",
    "CYAN",
    "GRAY",
    "PINK",
    "PEACH",
]

_KEY_NAMES = [
    "KEY_UNKNOWN",
    "KEY_BACKSPACE",
    "KEY_TAB",
    "KEY_RETURN",
    "KEY_ESCAPE",
    "KEY_SPACE",
    "KEY_EXCLAIM",
    "KEY_QUOTEDBL",
    "KEY_HASH",
    "KEY_DOLLAR",
    "KEY_PERCENT",
    "KEY_AMPERSAND",
    "KEY_QUOTE",
    "KEY_LEFTPAREN",
    "KEY_RIGHTPAREN",
    "KEY_ASTERISK",
    "KEY_PLUS",
    "KEY_COMMA",
    "KEY_MINUS",
    "KEY_PERIOD",
    "KEY_SLASH",
    *[f"KEY_{n}" for n in range(10)],
    "KEY_COLON",
    "KEY_SEMICOLON",
    "KEY_LESS",
    "KEY_EQUALS",
    "KEY_GREATER",
    "KEY_QUESTION",
    "KEY_AT",
    "KEY_LEFTBRACKET",
    "KEY_BACKSLASH",
    "KEY_RIGHTBRACKET",
    "KEY_CARET",
    "KEY_UNDERSCORE",
    "KEY_BACKQUOTE",
    *[f"KEY_{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"],
    "KEY_DELETE",
    "KEY_CAPSLOCK",
    *[f"KEY_F{i}" for i in range(1, 13)],
    "KEY_PRINTSCREEN",
    "KEY_SCROLLLOCK",
    "KEY_PAUSE",
    "KEY_INSERT",
    "KEY_HOME",
    "KEY_PAGEUP",
    "KEY_END",
    "KEY_PAGEDOWN",
    "KEY_RIGHT",
    "KEY_LEFT",
    "KEY_DOWN",
    "KEY_UP",
    "KEY_NUMLOCKCLEAR",
    "KEY_KP_DIVIDE",
    "KEY_KP_MULTIPLY",
    "KEY_KP_MINUS",
    "KEY_KP_PLUS",
    "KEY_KP_ENTER",
    *[f"KEY_KP_{n}" for n in range(10)],
    "KEY_KP_PERIOD",
    "KEY_APPLICATION",
    "KEY_POWER",
    "KEY_KP_EQUALS",
    *[f"KEY_F{i}" for i in range(13, 25)],
    "KEY_EXECUTE",
    "KEY_HELP",
    "KEY_MENU",
    "KEY_SELECT",
    "KEY_STOP",
    "KEY_AGAIN",
    "KEY_UNDO",
    "KEY_CUT",
    "KEY_COPY",
    "KEY_PASTE",
    "KEY_FIND",
    "KEY_MUTE",
    "KEY_VOLUMEUP",
    "KEY_VOLUMEDOWN",
    "KEY_KP_COMMA",
    "KEY_KP_EQUALSAS400",
    "KEY_ALTERASE",
    "KEY_SYSREQ",
    "KEY_CANCEL",
    "KEY_CLEAR",
    "KEY_PRIOR",
    "KEY_RETURN2",
    "KEY_SEPARATOR",
    "KEY_OUT",
    "KEY_OPER",
    "KEY_CLEARAGAIN",
    "KEY_CRSEL",
    "KEY_EXSEL",
    "KEY_KP_00",
    "KEY_KP_000",
    "KEY_THOUSANDSSEPARATOR",
    "KEY_DECIMALSEPARATOR",
    "KEY_CURRENCYUNIT",
    "KEY_CURRENCYSUBUNIT",
    "KEY_KP_LEFTPAREN",
    "KEY_KP_RIGHTPAREN",
    "KEY_KP_LEFTBRACE",
    "KEY_KP_RIGHTBRACE",
    "KEY_KP_TAB",
    "KEY_KP_BACKSPACE",
    *[f"KEY_KP_{c}" for c in "ABCDEF"],
    "KEY_KP_XOR",
    "KEY_KP_POWER",
    "KEY_KP_PERCENT",
    "KEY_KP_LESS",
    "KEY_KP_GREATER",
    "KEY_KP_AMPERSAND",
    "KEY_KP_DBLAMPERSAND",
    "KEY_KP_VERTICALBAR",
    "KEY_KP_DBLVERTICALBAR",
    "KEY_KP_COLON",
    "KEY_KP_HASH",
    "KEY_KP_SPACE",
    "KEY_KP_AT",
    "KEY_KP_EXCLAM",
    "KEY_KP_MEMSTORE",
    "KEY_KP_MEMRECALL",
    "KEY_KP_MEMCLEAR",
    "KEY_KP_MEMADD",
    "KEY_KP_MEMSUBTRACT",
    "KEY_KP_MEMMULTIPLY",
    "KEY_KP_MEMDIVIDE",
    "KEY_KP_PLUSMINUS",
    "KEY_KP_CLEAR",
    "KEY_KP_CLEARENTRY",
    "KEY_KP_BINARY",
    "KEY_KP_OCTAL",
    "KEY_KP_DECIMAL",
    "KEY_KP_HEXADECIMAL",
    "KEY_LCTRL",
    "KEY_LSHIFT",
    "KEY_LALT",
    "KEY_LGUI",
    "KEY_RCTRL",
    "KEY_RSHIFT",
    "KEY_RALT",
    "KEY_RGUI",
    "KEY_NONE",
    "KEY_SHIFT",
    "KEY_CTRL",
    "KEY_ALT",
    "KEY_GUI",
]

_MOUSE_NAMES = [
    "MOUSE_POS_X",
    "MOUSE_POS_Y",
    "MOUSE_WHEEL_X",
    "MOUSE_WHEEL_Y",
    "MOUSE_BUTTON_LEFT",
    "MOUSE_BUTTON_MIDDLE",
    "MOUSE_BUTTON_RIGHT",
    "MOUSE_BUTTON_X1",
    "MOUSE_BUTTON_X2",
]

_GAMEPAD_NAMES = [
    f"GAMEPAD{n}_{suffix}"
    for n in (1, 2, 3, 4)
    for suffix in (
        "AXIS_LEFTX",
        "AXIS_LEFTY",
        "AXIS_RIGHTX",
        "AXIS_RIGHTY",
        "AXIS_TRIGGERLEFT",
        "AXIS_TRIGGERRIGHT",
        "BUTTON_A",
        "BUTTON_B",
        "BUTTON_X",
        "BUTTON_Y",
        "BUTTON_BACK",
        "BUTTON_GUIDE",
        "BUTTON_START",
        "BUTTON_LEFTSTICK",
        "BUTTON_RIGHTSTICK",
        "BUTTON_LEFTSHOULDER",
        "BUTTON_RIGHTSHOULDER",
        "BUTTON_DPAD_UP",
        "BUTTON_DPAD_DOWN",
        "BUTTON_DPAD_LEFT",
        "BUTTON_DPAD_RIGHT",
    )
]


class TestSystemAttributes:
    def test_width(self):
        assert pyxel.width == 160

    def test_height(self):
        assert pyxel.height == 120

    def test_frame_count_is_int(self):
        assert isinstance(pyxel.frame_count, int)

    def test_frame_count_non_negative(self):
        assert pyxel.frame_count >= 0

    def test_mouse_wheel_is_int(self):
        assert isinstance(pyxel.mouse_wheel, int)

    def test_screen_is_image(self):
        assert isinstance(pyxel.screen, pyxel.Image)
        assert pyxel.screen.width == 160
        assert pyxel.screen.height == 120

    def test_cursor_is_image(self):
        assert isinstance(pyxel.cursor, pyxel.Image)
        assert pyxel.cursor.width > 0
        assert pyxel.cursor.height > 0

    def test_font_image_is_image(self):
        assert isinstance(pyxel.font, pyxel.Image)
        assert pyxel.font.width > 0
        assert pyxel.font.height > 0

    def test_cursor_writable(self):
        original = pyxel.cursor.pget(0, 0)
        try:
            pyxel.cursor.pset(0, 0, 7)
            assert pyxel.cursor.pget(0, 0) == 7
        finally:
            pyxel.cursor.pset(0, 0, original)

    def test_font_writable(self):
        original = pyxel.font.pget(0, 0)
        try:
            pyxel.font.pset(0, 0, 7)
            assert pyxel.font.pget(0, 0) == 7
        finally:
            pyxel.font.pset(0, 0, original)


class TestConstants:
    def test_font_width(self):
        assert pyxel.FONT_WIDTH == 4

    def test_font_height(self):
        assert pyxel.FONT_HEIGHT == 6

    def test_num_colors(self):
        assert pyxel.NUM_COLORS == 16

    def test_num_images(self):
        assert pyxel.NUM_IMAGES == 3

    def test_num_tilemaps(self):
        assert pyxel.NUM_TILEMAPS == 8

    def test_num_sounds(self):
        assert pyxel.NUM_SOUNDS == 64

    def test_num_musics(self):
        assert pyxel.NUM_MUSICS == 8

    def test_num_channels(self):
        assert pyxel.NUM_CHANNELS == 4

    def test_num_tones(self):
        assert pyxel.NUM_TONES == 4

    def test_image_size(self):
        assert pyxel.IMAGE_SIZE == 256

    def test_tilemap_size(self):
        assert pyxel.TILEMAP_SIZE == 256

    def test_tile_size(self):
        assert pyxel.TILE_SIZE == 8

    def test_version_is_string(self):
        assert isinstance(pyxel.VERSION, str)
        assert len(pyxel.VERSION) > 0

    def test_base_dir(self):
        assert pyxel.BASE_DIR == ".pyxel"

    def test_window_state_env(self):
        assert pyxel.WINDOW_STATE_ENV == "PYXEL_WINDOW_STATE"

    def test_watch_state_file_env(self):
        assert pyxel.WATCH_STATE_FILE_ENV == "PYXEL_WATCH_STATE_FILE"

    def test_watch_reset_exit_code(self):
        assert pyxel.WATCH_RESET_EXIT_CODE == 82

    def test_app_startup_script_file(self):
        assert pyxel.APP_STARTUP_SCRIPT_FILE == ".pyxapp_startup_script"

    def test_color_constants(self):
        for i, name in enumerate(_COLOR_NAMES):
            assert getattr(pyxel, f"COLOR_{name}") == i

    def test_tone_constants(self):
        assert pyxel.TONE_TRIANGLE == 0
        assert pyxel.TONE_SQUARE == 1
        assert pyxel.TONE_PULSE == 2
        assert pyxel.TONE_NOISE == 3

    def test_effect_constants(self):
        assert pyxel.EFFECT_NONE == 0
        assert pyxel.EFFECT_SLIDE == 1
        assert pyxel.EFFECT_VIBRATO == 2
        assert pyxel.EFFECT_FADEOUT == 3
        assert pyxel.EFFECT_HALF_FADEOUT == 4
        assert pyxel.EFFECT_QUARTER_FADEOUT == 5

    def test_default_colors_is_list(self):
        assert isinstance(pyxel.DEFAULT_COLORS, list)
        assert len(pyxel.DEFAULT_COLORS) == 16
        assert all(isinstance(c, int) for c in pyxel.DEFAULT_COLORS)

    def test_all_key_constants_are_int(self):
        for name in _KEY_NAMES:
            assert isinstance(getattr(pyxel, name), int), name

    def test_all_mouse_constants_are_int(self):
        for name in _MOUSE_NAMES:
            assert isinstance(getattr(pyxel, name), int), name

    def test_all_gamepad_constants_are_int(self):
        for name in _GAMEPAD_NAMES:
            assert isinstance(getattr(pyxel, name), int), name

    def test_file_extension_constants(self):
        assert pyxel.APP_FILE_EXTENSION == ".pyxapp"
        assert pyxel.RESOURCE_FILE_EXTENSION == ".pyxres"
        assert pyxel.PALETTE_FILE_EXTENSION == ".pyxpal"


class TestSystemSetters:
    def _capture_state(self):
        return (pyxel.width, pyxel.height, list(pyxel.colors), pyxel.frame_count)

    def test_screen_mode_rejects_unknown_mode(self):
        with raises_exact(ValueError, "scr must be between 0 and 2"):
            pyxel.screen_mode(3)

    @pytest.mark.parametrize(
        ("data", "scale", "message"),
        [
            ([], 1, "Invalid icon data: no rows"),
            (["  "], 1, "Invalid icon data at row 0: no pixels"),
            (
                ["0g"],
                1,
                (
                    "Invalid icon data at row 0, column 1: "
                    "expected hexadecimal digit, got 'g'"
                ),
            ),
            (["0"], 0, "scale must be greater than 0"),
            (["00"], 2**32 - 1, "icon dimensions overflow after scaling"),
        ],
    )
    def test_icon_rejects_invalid_input_without_changing_state(
        self, data, scale, message
    ):
        before = self._capture_state()
        with raises_exact(ValueError, message):
            pyxel.icon(data, scale)
        assert self._capture_state() == before

    def test_icon_rejects_color_outside_palette_without_changing_state(self):
        original_colors = list(pyxel.colors)
        pyxel.colors[:] = original_colors[:1]
        before = self._capture_state()
        try:
            with raises_exact(
                ValueError,
                "Invalid icon data at row 0, column 0: color 15 is out of range for palette size 1",
            ):
                pyxel.icon(["f"], 1)
            assert self._capture_state() == before
        finally:
            pyxel.colors[:] = original_colors


class TestSystemFlow:
    def test_flip_advances_frame_count(self):
        before = pyxel.frame_count
        pyxel.flip()
        after = pyxel.frame_count
        assert after == before + 1

    @pytest.mark.parametrize("loop", ["run", "flip", "_advance_headless_frame"])
    def test_headless_frame_stepping_advances_sound_with_frames(self, loop):
        code = """
import sys
import time

import pyxel

pyxel.init(8, 8, fps=59, headless=True)
pyxel.sounds[0].set("c4", "t", "6", "n", 240)
pyxel.play(0, 0)
time.sleep(0.2)  # Wall time must not advance the sound.


def update():
    if pyxel.frame_count in (0, 1, 59):
        print(round(pyxel.play_pos(0)[1] * 22050), flush=True)
    if pyxel.frame_count == 1200:
        pyxel.quit()


if sys.argv[1] == "run":
    pyxel.run(update, lambda: pyxel.cls(0))
else:
    present = getattr(pyxel.pyxel_binding, sys.argv[1])
    while True:
        update()
        present()
"""
        result = subprocess.run(
            [sys.executable, "-c", code, loop],
            env={**os.environ, "PYXEL_HEADLESS_STEP": "1", "SDL_AUDIODRIVER": "dummy"},
            capture_output=True,
            text=True,
            timeout=10,  # 1200 real-time frames would take over 20 seconds.
            check=False,
        )
        assert result.returncode == 0, result.stderr
        # Fractional samples must carry over to exactly one second after 59 frames.
        assert list(map(int, result.stdout.splitlines())) == [0, 22050 // 59, 22050]

    def test_headless_presentation_with_realtime_audio(self):
        code = """
import time

import pyxel

advance = pyxel.pyxel_binding._advance_headless_frame
try:
    advance()
except RuntimeError as error:
    assert str(error) == "headless frame advancement requires headless initialization"
else:
    raise AssertionError("frame advancement before headless initialization succeeded")

pyxel.init(16, 16, fps=1, headless=True)
pyxel.sounds[0].set("c4" * 5, "t", "7", "n", 240)
pyxel.play(0, 0)
# The ordinary headless audio device advances even before the first frame.
while pyxel.play_pos(0)[1] == 0:
    time.sleep(0.01)

pyxel.perf_monitor(True)
pyxel.set_btn(pyxel.KEY_A, True)
assert pyxel.btnp(pyxel.KEY_A)
advance()
assert pyxel.frame_count == 1
assert pyxel.btn(pyxel.KEY_A) and not pyxel.btnp(pyxel.KEY_A)
assert any(pyxel.pget(x, y) == 9 for y in range(6) for x in range(16))

for _ in range(20):
    advance()
assert pyxel.frame_count == 21
# Rendering 21 seconds of frame-driven audio would have finished this 10-second sound.
assert pyxel.play_pos(0) is not None
"""
        env = {**os.environ, "SDL_AUDIODRIVER": "dummy"}
        env.pop("PYXEL_HEADLESS_STEP", None)
        result = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,  # Waiting for each presentation would take 20 seconds.
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_quit(self):
        # quit() exits the process, so run in a subprocess.
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    """
import atexit

import pyxel

atexit.register(print, "atexit completed", flush=True)
pyxel.init(64, 64, headless=True)
pyxel.quit()
raise AssertionError("quit() returned")
"""
                ),
            ],
            env={**os.environ, "SDL_AUDIODRIVER": "dummy"},
            capture_output=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr.decode()
        assert result.stdout == b"atexit completed\n"

    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            (
                """
import atexit

import pyxel


@atexit.register
def goodbye():
    print("exit hook entered", flush=True)
    pyxel.quit()


pyxel.init(64, 64, headless=True)
pyxel.quit()
raise AssertionError("quit() returned")
""",
                b"exit hook entered\n",
            ),
            (
                """
import subprocess

import pyxel


def restart_process(*args, **kwargs):
    pyxel.reset()
    print("reset hook completed", flush=True)


# Observe reset reentry without launching another process.
subprocess.Popen = restart_process
pyxel.init(64, 64, headless=True)
pyxel.reset()
raise AssertionError("reset() returned")
""",
                b"reset hook completed\n",
            ),
        ],
        ids=["quit", "reset"],
    )
    def test_lifecycle_callbacks_can_reenter(self, code, expected):
        env = {**os.environ, "SDL_AUDIODRIVER": "dummy"}
        env.pop(pyxel.WATCH_STATE_FILE_ENV, None)
        result = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr.decode()
        assert result.stdout == expected
        assert result.stderr == b""

    @pytest.mark.parametrize("watching", [False, True])
    def test_reset(self, watching):
        env = os.environ.copy()
        env["SDL_AUDIODRIVER"] = "dummy"
        env[pyxel.WINDOW_STATE_ENV] = "-4 6 320 240"
        env.pop("PYXEL_RESET_TEST_DONE", None)
        env.pop(pyxel.WATCH_STATE_FILE_ENV, None)
        if watching:
            env[pyxel.WATCH_STATE_FILE_ENV] = "watch-state"

        code = """
import os
import sys

if os.environ.pop("PYXEL_RESET_TEST_DONE", None) == "1":
    print(os.environ["PYXEL_WINDOW_STATE"], flush=True)
    sys.exit(0)

os.environ["PYXEL_RESET_TEST_DONE"] = "1"
# Import Pyxel only in the process that performs the reset.
import pyxel

pyxel.init(64, 64, headless=True)
pyxel.flip()
pyxel.reset()
raise AssertionError("reset() returned")
"""

        result = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            timeout=10,
            check=False,
        )

        if watching:
            assert result.returncode == pyxel.WATCH_RESET_EXIT_CODE, (
                result.stderr.decode()
            )
            assert result.stdout == b""
        else:
            assert result.returncode == 0, result.stderr.decode()
            assert result.stdout == b"-4 6 320 240\n"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ("0, 8, headless=True", "width and height must be greater than 0"),
        ("8, 0, headless=True", "width and height must be greater than 0"),
        ("8, 8, fps=0, headless=True", "fps must be greater than 0"),
        ("65536, 65536, headless=True", "width and height are too large"),
        ("65536, 65536", "width and height are too large"),
        (
            "8, 8, display_scale=2**32 - 1",
            "display_scale is too large for the window dimensions",
        ),
        ("2**31, 8", "width and height exceed platform window limits"),
        ("8, 2**31", "width and height exceed platform window limits"),
    ],
)
def test_invalid_init_does_not_consume_singleton_or_change_cwd(args, message, tmp_path):
    code = f"""
import os

import pyxel

before = os.getcwd()
try:
    pyxel.init({args})
except ValueError as exc:
    assert str(exc) == {message!r}
else:
    raise AssertionError("invalid init succeeded")
assert os.getcwd() == before
assert pyxel.width == 0 and pyxel.height == 0

pyxel.init(8, 8, headless=True)
assert pyxel.width == 8 and pyxel.height == 8
assert os.path.samefile(os.getcwd(), os.path.dirname(__file__))
"""

    # A -c command would initialize in the original directory even if chdir ran early.
    script = tmp_path / "init.py"
    script.write_text(code, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
