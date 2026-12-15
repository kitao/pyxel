import colorsys
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import pyxel
from _capture import (  # type: ignore[reportMissingImports]
    EDITOR_REFS_DIR,
    collect_editor_results,
    run_editor_subprocess,
)
from pyxel.editor.editor_base import EditorBase
from pyxel.editor.field_cursor import FieldCursor
from pyxel.editor.image_editor import ImageEditor
from pyxel.editor.image_viewer import ImageViewer
from pyxel.editor.music_editor import MusicEditor
from pyxel.editor.music_field import MusicField
from pyxel.editor.piano_roll import PianoRoll
from pyxel.editor.sound_editor import SoundEditor
from pyxel.editor.sound_field import SoundField
from pyxel.editor.tilemap_editor import TilemapEditor
from pyxel.editor.widgets import ColorPicker, NumberPicker, ScrollBar, Widget

RESOURCE_FILE = str(
    Path(__file__).parent.parent / "pyxel" / "examples" / "assets" / "sample.pyxres"
)

_EDITOR_PALETTE_PARAMS = [
    ("image", None),
    ("tilemap", None),
    ("sound", None),
    ("music", None),
    ("image", 16),
    ("image", 32),
    ("image", 64),
]


def _param_id(editor, palette_count):
    if palette_count is None:
        return editor
    return f"{editor}_{palette_count}colors"


class TestEditor:
    def test_new_edit_after_undo_replaces_only_the_redo_branch(self):
        parent = Widget(None, 0, 0, 240, 180)
        parent.new_var("help_message_var", "")
        editor = EditorBase(parent)
        undone = []
        redone = []
        editor.add_event_listener("undo", undone.append)
        editor.add_event_listener("redo", redone.append)

        for edit in ("a", "b", "c"):
            editor.add_history(edit)
        editor.undo()
        editor.undo()
        editor.add_history("d")
        assert not editor.can_redo

        editor.undo()
        editor.undo()
        assert undone == ["c", "b", "d", "a"]
        assert not editor.can_undo
        editor.redo()
        editor.redo()
        assert redone == ["a", "d"]
        assert not editor.can_redo

    def test_direct_image_survives_tilemap_refresh_and_bank_switch(self, monkeypatch):
        original = pyxel.tilemaps[0]
        dimensions = pyxel.width, pyxel.height
        monkeypatch.setattr(pyxel, "num_user_colors", 0, raising=False)
        image = pyxel.Image(8, 8)
        image.cls(7)
        try:
            pyxel.resize(240, 180)
            pyxel.tilemaps[0] = pyxel.Tilemap(8, 8, image)
            parent = Widget(None, 0, 0, 240, 180)
            parent.new_var("help_message_var", "")
            editor = TilemapEditor(parent)
            editor.refresh_resource()
            editor.tilemap_index_var = 1
            editor.tilemap_index_var = 0
            editor.is_visible_var = True
            editor.update_all()
            editor.draw_all()
            y = pyxel.frame_count % 8 * 8
            assert editor._tilemap_viewer._tilemap_image.pget(0, y) == 7
            assert (
                pyxel.pget(editor._image_viewer.x + 4, editor._image_viewer.y + 4) == 7
            )
            assert (
                pyxel.pget(editor._canvas_panel.x + 4, editor._canvas_panel.y + 4) == 7
            )
            image.pset(0, 0, 11)
            assert pyxel.tilemaps[0].imgsrc.pget(0, 0) == 11

            editor._image_picker.inc_button.trigger_event("press")
            assert pyxel.tilemaps[0].imgsrc == 0
        finally:
            pyxel.tilemaps[0] = original
            pyxel.resize(*dimensions)

    @pytest.mark.parametrize(
        "editor_class,banks,limit",
        [(SoundEditor, "sounds", 48), (MusicEditor, "musics", 32)],
    )
    def test_audio_field_edits_preserve_data_beyond_grid(
        self, editor_class, banks, limit
    ):
        bank = getattr(pyxel, banks)
        original = bank[0]
        try:
            bank[0] = type(original)()
            parent = Widget(None, 0, 0, 240, 180)
            parent.new_var("help_message_var", "")
            editor = editor_class(parent)
            field = editor.get_field(0)
            values = list(range(limit + 3))
            field[:] = values
            cursor = editor.field_cursor
            cursor.move_to(0, 0, True)
            cursor.insert(7)
            assert list(field) == [7, *values[1:]]
            editor.undo()
            assert list(field) == values
            editor.redo()
            assert list(field) == [7, *values[1:]]

            cursor.move_to(limit - 1, 0, False)
            cursor.insert([8, 9])
            assert list(field) == [7, *values[1 : limit - 1], 8, *values[limit:]]
        finally:
            bank[0] = original

    @pytest.mark.parametrize(
        "editor_class,bank_name",
        [(SoundEditor, "sounds"), (MusicEditor, "musics")],
    )
    @pytest.mark.parametrize("field_index", range(4))
    def test_audio_undo_restores_deleted_tail_and_cursor(
        self, editor_class, bank_name, field_index
    ):
        banks = getattr(pyxel, bank_name)
        original = banks[0]
        try:
            banks[0] = type(original)()
            parent = Widget(None, 0, 0, 240, 180)
            parent.new_var("help_message_var", "")
            editor = editor_class(parent)
            field = editor.get_field(field_index)
            field[:] = [1, 2, 3]
            cursor = editor.field_cursor
            cursor.move_to(3, field_index, False)
            cursor.backspace()
            assert list(field) == [1, 2]
            assert (cursor.x, cursor.y) == (2, field_index)

            other_index = (field_index + 1) % 4
            other_values = list(editor.get_field(other_index))
            cursor.move_to(0, other_index, False)
            editor.undo()
            assert list(field) == [1, 2, 3]
            assert (cursor.x, cursor.y) == (3, field_index)
            assert list(editor.get_field(other_index)) == other_values

            editor.redo()
            assert list(field) == [1, 2]
            assert (cursor.x, cursor.y) == (2, field_index)
        finally:
            banks[0] = original

    @pytest.mark.parametrize("count", [240, 241, 256])
    @pytest.mark.parametrize("existing", [False, True])
    def test_palette_limit_on_startup(self, count, existing, tmp_path):
        path = tmp_path / "palette.pyxres"
        colors = list(pyxel.colors)
        try:
            pyxel.colors[:] = [0x010101 * i for i in range(count)]
            pyxel.save_pal(str(path))
            if existing:
                pyxel.save(str(path))
        finally:
            pyxel.colors[:] = colors

        code = """
import sys

import pyxel
from pyxel.editor.app import App

init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
app = App(sys.argv[1], "image")
app.draw_all()
pyxel.flip()
assert pyxel.num_user_colors == 240
"""
        result = subprocess.run(
            [sys.executable, "-c", code, str(path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if count == 240:
            assert result.returncode == 0, result.stderr
        else:
            assert result.returncode == 1
            assert "Pyxel Editor supports at most 240 colors" in result.stderr
            assert "16 colors are reserved for the editor" in result.stderr

    @pytest.mark.parametrize("component", ["piano", "music", "sound"])
    def test_audio_fields_draw_only_visible_data(self, component):
        limit = 32 if component == "music" else 48
        draw = {
            "piano": PianoRoll._PianoRoll__on_draw,
            "music": MusicField._MusicField__on_draw,
            "sound": SoundField._SoundField__on_draw,
        }[component]
        sound = pyxel.Sound()
        sound.notes[:] = [i % 60 for i in range(1000)]
        sound.tones[:] = [i % 6 for i in range(1000)]
        sound.volumes[:] = [i % 10 for i in range(1000)]
        sound.effects[:] = [i % 8 for i in range(1000)]
        music = pyxel.Music()
        music.seqs[:] = [[i % 64 for i in range(1000)]]
        fields = [sound.notes, sound.tones, sound.volumes, sound.effects]
        data = music.seqs[0]
        saved = [list(field) for field in fields] + [list(data)]

        class VisibleReads:
            def __init__(self, values):
                self.values = values

            def __len__(self):
                return len(self.values)

            def __getitem__(self, index):
                if isinstance(index, slice):
                    indices = range(*index.indices(len(self.values)))
                    assert all(i < limit for i in indices)
                else:
                    assert 0 <= index < limit
                return self.values[index]

            def __iter__(self):
                for index in range(len(self.values)):
                    yield self[index]

        dimensions = pyxel.width, pyxel.height
        try:
            pyxel.resize(240, 180)
            for cursor_x, cursor_width, selecting in [
                (0, 1, False),
                (limit - 1, 3, True),
                (limit, 1, False),
            ]:
                cursor = SimpleNamespace(
                    x=cursor_x,
                    y=1 if component == "sound" else 0,
                    width=cursor_width,
                    is_selecting=selecting,
                )
                widget = SimpleNamespace(
                    x=11 if component == "music" else 30,
                    y={"piano": 25, "music": 29, "sound": 149}[component],
                    width=218 if component == "music" else 193,
                    height={"piano": 123, "music": 21, "sound": 23}[component],
                    field_cursor=cursor,
                    is_playing_var=False,
                    play_index_var=None,
                    _ch=0,
                    draw_panel=lambda *args: None,
                )

                widget.data = data[:limit]
                widget.get_field = lambda i: fields[i][:limit]
                pyxel.clip()
                pyxel.cls(0)
                draw(widget)
                visible_pixels = bytes(pyxel.screen.data_ptr())

                widget.data = VisibleReads(data)
                widget.get_field = lambda i: VisibleReads(fields[i])
                pyxel.cls(0)
                draw(widget)
                assert bytes(pyxel.screen.data_ptr()) == visible_pixels
                assert [list(field) for field in fields] + [list(data)] == saved
        finally:
            pyxel.clip()
            pyxel.resize(*dimensions)

    def test_music_field_keeps_sound_numbers_inside_their_cells(self, monkeypatch):
        labels = []
        monkeypatch.setattr(pyxel, "text", lambda x, y, s, col: labels.append((x, s)))
        field = SimpleNamespace(
            x=0,
            y=0,
            width=218,
            height=21,
            field_cursor=SimpleNamespace(x=0, y=0, width=1, is_selecting=False),
            is_playing_var=False,
            _ch=0,
            draw_panel=lambda *args: None,
            data=[0, 99, 100, 1000, 12],
        )

        MusicField._MusicField__on_draw(field)

        assert labels[1:] == [
            (22, "00"),
            (34, "99"),
            (46, "??"),
            (58, "??"),
            (70, "12"),
        ]
        assert field.data == [0, 99, 100, 1000, 12]

    def test_editor_uses_loaded_bank_counts(self, tmp_path):
        pyxel.save(str(tmp_path / "full.pyxres"))
        pyxel.save(
            str(tmp_path / "skipped.pyxres"),
            exclude_images=True,
            exclude_tilemaps=True,
            exclude_sounds=True,
            exclude_musics=True,
        )
        banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
        original = [list(bank) for bank in banks]
        try:
            pyxel.images[:] = [*original[0], pyxel.Image(8, 8)]
            pyxel.tilemaps[:] = [pyxel.Tilemap(8, 8, 3)]
            pyxel.save(str(tmp_path / "extra.pyxres"))
            pyxel.images[:] = original[0][:1]
            pyxel.sounds[:] = original[2][:1]
            pyxel.save(
                str(tmp_path / "partial.pyxres"),
                exclude_tilemaps=True,
                exclude_musics=True,
            )
            pyxel.images[:] = original[0][:2]
            pyxel.tilemaps[:] = [pyxel.Tilemap(8, 8, 1)]
            pyxel.sounds[:] = [*original[2][:16], pyxel.Sound()]
            pyxel.sounds[16].speed = 123
            pyxel.musics[:] = [pyxel.Music()]
            pyxel.save(str(tmp_path / "small.pyxres"))
        finally:
            for bank, entries in zip(banks, original, strict=True):
                bank[:] = entries

        code = """
import sys
from pathlib import Path

import pyxel
from pyxel.editor.app import App

folder = Path(sys.argv[1])
small = str(folder / "small.pyxres")
full = str(folder / "full.pyxres")

init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
app = App(small, "music")
image, tilemap, sound, music = app._editors
pickers = (image._image_picker, tilemap._tilemap_picker, sound._sound_picker, music._music_picker)
selector = music._sound_selector

def drop(path):
    pyxel._dropped_files = [path]
    app.update_all()

def check_small():
    for panel, (picker, last) in enumerate(zip(pickers, (1, 0, 16, 0), strict=True)):
        app.editor_type_var = panel
        picker.value_var = last
        picker.inc_button.trigger_event("press")
        assert picker.value_var == last
        assert not picker.inc_button.is_enabled_var
        app.update_all()
        app.draw_all()
    assert tilemap.image_index_var == pyxel.tilemaps[0].imgsrc == 1
    assert sound.speed_var == pyxel.sounds[16].speed == 123

check_small()
drop(full)
for picker, size in zip(pickers, (3, 8, 64, 8), strict=True):
    picker.value_var = size - 2
    assert picker.inc_button.is_enabled_var
    picker.inc_button.trigger_event("press")
    assert picker.value_var == size - 1

last_x, last_y = selector.x + 6 + 15 * 13, selector.y + 5 + 3 * 9
pyxel.set_mouse_pos(last_x, last_y)
selector.trigger_event("update")
selector.trigger_event("mouse_down", pyxel.MOUSE_BUTTON_LEFT, last_x, last_y)
assert selector._last_preview_sound == selector._pressed_sound == 63

drop(small)
assert selector._last_preview_sound is None and selector._pressed_sound is None
assert [picker.value_var for picker in pickers] == [1, 0, 16, 0]
check_small()
drop(str(folder / "skipped.pyxres"))
check_small()

for index in (16, 17):
    x = selector.x + 6 + (index % 16) * 13
    y = selector.y + 5 + (index // 16) * 9
    selector.trigger_event("mouse_down", pyxel.MOUSE_BUTTON_LEFT, x, y)
    selector.trigger_event("mouse_up", pyxel.MOUSE_BUTTON_LEFT, x, y)
assert list(music.get_field(0)) == [16]
music.field_cursor.move_to(0, 0, False)
music.field_cursor.shift(1)
assert list(music.get_field(0)) == [16]

app._save_button.trigger_event("press")
pyxel.load(full)
pyxel.load(small)
assert [len(bank) for bank in (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)] == [2, 1, 17, 1]
assert list(pyxel.musics[0].seqs[0]) == [16]

app.editor_type_var = 1
drop(str(folder / "extra.pyxres"))
app.draw_all()
assert tilemap.image_index_var == pyxel.tilemaps[0].imgsrc == 3

pyxel.musics[0].seqs[:] = [[16]]
drop(str(folder / "partial.pyxres"))
app.draw_all()
assert len(pyxel.images) == 1
assert tilemap.image_index_var == pyxel.tilemaps[0].imgsrc == 3

previous_file = Path(small).read_bytes()
app._save_button.trigger_event("press")
assert app._save_failed
assert Path(small).read_bytes() == previous_file
assert pyxel.tilemaps[0].imgsrc == 3

tilemap._image_picker.dec_button.trigger_event("press")
assert tilemap.image_index_var == pyxel.tilemaps[0].imgsrc == 0
app._save_button.trigger_event("press")
assert not app._save_failed
pyxel.load(small)
assert len(pyxel.images) == 1 and pyxel.tilemaps[0].imgsrc == 0
app.draw_all()

app.editor_type_var = 3
app.update_all()
app.draw_all()
assert len(pyxel.sounds) == 1
assert selector._hit_sound_button(selector.x + 6, selector.y + 5) == 0
assert selector._hit_sound_button(selector.x + 19, selector.y + 5) is None
music.field_cursor.move_to(1, 0, False)
music._play(False)
music._play(True)
assert not music.is_playing_var and list(music.get_field(0)) == [16]
assert music._play_button.is_enabled_var
"""
        result = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_music_view_and_save_preserve_extra_channels(self, tmp_path):
        path = str(tmp_path / "six-channels.pyxres")
        music = pyxel.musics[0]
        seqs = [list(seq) for seq in music.seqs]
        try:
            music.seqs[:] = [[0], [1], [2], [3], [4, 5], [6, 7]]
            pyxel.save(path)
        finally:
            music.seqs[:] = seqs

        code = """
import sys

import pyxel
from pyxel.editor.app import App

path = sys.argv[1]
expected = [[0], [1], [2], [3], [4, 5], [6, 7]]
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None

app = App(path, "sound")
assert [list(seq) for seq in pyxel.musics[0].seqs] == expected

app.editor_type_var = 3
app.draw_all()
viewed = [list(seq) for seq in pyxel.musics[0].seqs]

app._save_button.trigger_event("press")
pyxel.load(path)
assert viewed == expected, viewed
assert [list(seq) for seq in pyxel.musics[0].seqs] == expected
"""

        result = subprocess.run(
            [sys.executable, "-c", code, path],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize(
        "tool,changed_cell,assist",
        [
            ("TOOL_PENCIL", (1, 1), False),
            ("TOOL_PENCIL", (1, 1), True),
            ("TOOL_RECTB", (1, 1), False),
            ("TOOL_RECT", (1, 1), False),
            ("TOOL_CIRCB", (2, 1), False),
            ("TOOL_CIRC", (2, 2), False),
            ("TOOL_BUCKET", (1, 1), False),
        ],
    )
    def test_tilemap_drawing_preserves_marker_valued_tile_and_history(
        self, tool, changed_cell, assist, tmp_path
    ):
        code = """
import sys

import pyxel
from pyxel.editor import settings
from pyxel.editor.app import App

path, tool_name, cx, cy, assist = (
    sys.argv[1],
    sys.argv[2],
    int(sys.argv[3]),
    int(sys.argv[4]),
    sys.argv[5] == "1",
)
tool = getattr(settings, tool_name)
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None

app = App(path, "tilemap")
editor = app._editor
canvas = editor.canvas_var
canvas.pset(15, 15, (255, 255))
pyxel.save(path)
pyxel.load(path)
canvas = editor.canvas_var
assert canvas.pget(15, 15) == (255, 255)

editor.tile_x_var, editor.tile_y_var = 2, 3
editor.tool_var = tool
panel = editor._canvas_panel
press = (panel.x + 9, panel.y + 9)
release = (panel.x + 25, panel.y + 25)
panel.trigger_event("mouse_down", pyxel.MOUSE_BUTTON_LEFT, *press)
panel._is_assist_mode = assist
if tool != settings.TOOL_BUCKET:
    panel.trigger_event("mouse_drag", pyxel.MOUSE_BUTTON_LEFT, *release, 16, 16)
    panel.trigger_event("mouse_up", pyxel.MOUSE_BUTTON_LEFT, *release)
assert canvas.pget(cx, cy) == (2, 3), (tool, canvas.pget(cx, cy))
assert canvas.pget(15, 15) == (255, 255)
assert editor.can_undo

editor.undo()
assert canvas.pget(cx, cy) == (0, 0)
assert canvas.pget(15, 15) == (255, 255)

editor.redo()
assert canvas.pget(cx, cy) == (2, 3)
assert canvas.pget(15, 15) == (255, 255)
"""
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                code,
                str(tmp_path / "drawing.pyxres"),
                tool,
                *map(str, changed_cell),
                "1" if assist else "0",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_failed_save_preserves_edits_and_allows_retry(self, tmp_path):
        code = """
import sys
from pathlib import Path

import pyxel
from pyxel.editor.app import App

path = Path(sys.argv[1])
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
app = App(str(path), "image")
editor = app._editor
old_canvas = pyxel.images[0].get_slice(0, 0, 16, 16)
pyxel.images[0].pset(0, 0, 7)
editor.add_history(
    {
        "image_index": 0,
        "focus_pos": (0, 0),
        "old_data": old_canvas,
        "new_data": pyxel.images[0].get_slice(0, 0, 16, 16),
    }
)

# A directory at the destination causes a real file-creation failure.
path.mkdir()
app._save_button.trigger_event("press")
assert app._editor is editor
assert pyxel.images[0].pget(0, 0) == 7

editor.undo()
assert pyxel.images[0].pget(0, 0) == old_canvas.pget(0, 0)
editor.redo()
assert pyxel.images[0].pget(0, 0) == 7

app.update_all()
messages = []
text = pyxel.text
pyxel.text = lambda x, y, message, color: messages.append(message)
app.draw_all()
assert "SAVE FAILED: SEE CONSOLE" in messages

path.rmdir()
app._save_button.trigger_event("press")
messages.clear()
app.draw_all()
assert "SAVE FAILED: SEE CONSOLE" not in messages
pyxel.text = text
pyxel.images[0].pset(0, 0, 0)
pyxel.load(str(path))
assert pyxel.images[0].pget(0, 0) == 7
"""
        result = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path / "retry.pyxres")],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.count("Failed to save resource:") == 1
        assert "Failed to create file" in result.stdout

    @pytest.mark.parametrize("case", ["music", "sound", "note-below", "note-above"])
    def test_audio_drawing_stays_inside_fields(self, tmp_path, case):
        code = """
import sys

import pyxel
from pyxel.editor.app import App

path, case = sys.argv[1:]
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
app = App(path, "music" if case == "music" else "sound")

sound = pyxel.sounds[0]
if case == "music":
    pyxel.musics[0].seqs[:] = [[], [], [], [0] * 32]
else:
    sound.set("c2" * 48, "p" * 48, "7" * 48, "n" * 48, 30)
app.draw_all()
before = [[pyxel.pget(x, y) for x in range(pyxel.width)] for y in range(pyxel.height)]

if case == "music":
    pyxel.musics[0].seqs[3].extend([0] * 16)
elif case == "sound":
    sound.set("c2" * 52, "p" * 52, "7" * 52, "n" * 52, 30)
else:
    sound.notes[:] = [-2 if case == "note-below" else 60]
    pyxel.play_pos = lambda ch: (0, 0.0)

fields = ("notes", "tones", "volumes", "effects")
expected = [list(getattr(sound, field)) for field in fields]
seqs = [list(seq) for seq in pyxel.musics[0].seqs]
app.draw_all()

for y in range(pyxel.height):
    for x in range(pyxel.width):
        if case.startswith("note-") and 17 <= x < 223 and 25 <= y < 148:
            continue
        assert pyxel.pget(x, y) == before[y][x], (case, x, y)
assert [list(getattr(sound, field)) for field in fields] == expected
assert [list(seq) for seq in pyxel.musics[0].seqs] == seqs

pyxel.save(path)
pyxel.sounds[0] = pyxel.Sound()
pyxel.musics[0].seqs[:] = []
pyxel.load(path)
assert [list(getattr(pyxel.sounds[0], field)) for field in fields] == expected
assert [list(seq) for seq in pyxel.musics[0].seqs] == seqs
"""

        result = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path / "audio.pyxres"), case],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize("editor_type", ["image", "tilemap"])
    @pytest.mark.parametrize(
        "action", ["right", "down", "tool", "save", "undo", "copy"]
    )
    def test_held_canvas_edit_finishes_before_command(
        self, editor_type, action, tmp_path
    ):
        code = """
import sys

import pyxel
from pyxel.editor.app import App
from pyxel.editor.settings import TOOL_PENCIL
from pyxel.editor.widgets import Widget

editor_type, action, path = sys.argv[1:]
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
app = App(path, editor_type)
editor = app._editor
panel = editor._canvas_panel
canvas = editor.canvas_var
is_tilemap = editor_type == "tilemap"
zero, old, ink = ((0, 0), (3, 3), (7, 7)) if is_tilemap else (0, 3, 7)
canvas.cls(zero)
canvas.rect(8, 8, 16, 16, old)
editor.focus_x_var = editor.focus_y_var = 1
editor.tool_var = TOOL_PENCIL
if is_tilemap:
    editor.tile_x_var = editor.tile_y_var = 7
else:
    editor.color_var = 7

pyxel.set_mouse_pos(panel.x + 5, panel.y + 5)
pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, True)
app.update_all()
assert Widget._mouse_capture_info.widget is panel
assert canvas.pget(8, 8) == old
assert not editor.can_undo
pyxel.flip()

key = {
    "right": pyxel.KEY_RIGHT, "down": pyxel.KEY_DOWN, "tool": pyxel.KEY_S,
    "save": pyxel.KEY_S, "undo": pyxel.KEY_Z, "copy": pyxel.KEY_C,
}[action]
pyxel.set_btn(key, True)
pyxel.set_btn(pyxel.KEY_CTRL, action in ("save", "undo", "copy"))
pyxel.set_btn(pyxel.KEY_SHIFT, action == "copy")
app.update_all()
expected = old if action == "undo" else ink
assert canvas.pget(8, 8) == expected
assert Widget._mouse_capture_info.widget is None
assert editor.can_redo if action == "undo" else editor.can_undo
if action == "copy":
    assert panel._bank_buffer["data"].pget(8, 8) == ink

# Releasing the original mouse gesture must not write into the new target.
for key in (key, pyxel.KEY_CTRL, pyxel.KEY_SHIFT, pyxel.MOUSE_BUTTON_LEFT):
    pyxel.set_btn(key, False)
pyxel.flip()
app.update_all()
assert canvas.pget(8, 8) == expected
assert canvas.pget(24, 8) == zero
assert canvas.pget(8, 24) == zero
if action == "save":
    pyxel.load(path)
    assert editor.canvas_var.pget(8, 8) == ink
"""
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                code,
                editor_type,
                action,
                str(tmp_path / "edit.pyxres"),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_new_editor_does_not_finish_previous_drag(self):
        code = """
from pathlib import Path

import pyxel
from pyxel.editor.app import App
from pyxel.editor.settings import TOOL_PENCIL
from pyxel.editor.widgets import Widget

init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
resource = Path(pyxel.__file__).parent / "examples/assets/sample.pyxres"
old_app = App(str(resource), "image")
old_editor = old_app._editors[0]
panel = old_editor._canvas_panel
initial = pyxel.images[0].pget(1, 1)
color = (initial + 1) % pyxel.num_user_colors
old_editor.tool_var = TOOL_PENCIL
old_editor.color_var = color

pyxel.set_btnv(pyxel.MOUSE_POS_X, panel.x + 13)
pyxel.set_btnv(pyxel.MOUSE_POS_Y, panel.y + 13)
pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, True)
old_app.update_all()
assert Widget._mouse_capture_info.widget is panel
assert panel._edit_canvas.pget(1, 1) == color
assert pyxel.images[0].pget(1, 1) == initial
assert not old_editor.can_undo

# Native initialization runs once; exercise the next App's construction,
# resource loading, and input handling without simulating the web reset API.
pyxel.init = lambda *args, **kwargs: None
pyxel.colors[:] = list(pyxel.colors)[: pyxel.NUM_COLORS]
pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, False)
pyxel.flip()
new_app = App(str(resource), "image")
new_app.update_all()
assert pyxel.images[0].pget(1, 1) == initial
assert not old_editor.can_undo
assert not new_app._editors[0].can_undo
assert Widget._mouse_capture_info.widget is None
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize("kind", ["pyxres", "PYXRES", "PyXrEs", "png", "tmx"])
    def test_drop_finishes_drawing_before_loading(self, kind, tmp_path):
        code = """
import sys
from pathlib import Path

import pyxel
from pyxel.editor.app import App
from pyxel.editor.settings import TOOL_PENCIL
from pyxel.editor.widgets import Widget

kind, folder = sys.argv[1], Path(sys.argv[2])
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
app = App(str(folder / "empty.pyxres"), "tilemap" if kind == "tmx" else "image")
editor = app._editors[int(kind == "tmx")]
panel = editor._canvas_panel

path = folder / f"dropped.{kind}"
colors = list(pyxel.colors)
pyxel.colors[:] = colors[pyxel.NUM_COLORS:]
if kind == "tmx":
    path.write_text(
        '<map tilewidth="8" tileheight="8"><tileset firstgid="1" columns="32"/>'
        '<layer width="2" height="2"><data encoding="csv">3,3,3,3</data></layer></map>'
    )
    expected = (2, 0)
    editor.tile_x_var, editor.tile_y_var = 1, 0
else:
    expected = 2
    editor.color_var = 1
    if kind == "png":
        image = pyxel.Image(2, 2)
        image.cls(2)
        image.save(str(path), 1)
    else:
        pyxel.images[0].pset(1, 1, 2)
        pyxel.save(str(path))
        pyxel.images[0].pset(1, 1, 0)
pyxel.colors[:] = colors

editor.tool_var = TOOL_PENCIL
pyxel.set_btnv(pyxel.MOUSE_POS_X, panel.x + 13)
pyxel.set_btnv(pyxel.MOUSE_POS_Y, panel.y + 13)
pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, True)
app.update_all()
assert Widget._mouse_capture_info.widget is panel
assert panel.canvas_var.pget(1, 1) != panel._edit_canvas.pget(1, 1)

pyxel.flip()
pyxel._dropped_files = [str(path)]
app.update_all()
assert panel.canvas_var.pget(1, 1) == expected
assert not panel._is_dragged
assert Widget._mouse_capture_info.widget is None

history = list(editor._history_list)
pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, False)
pyxel.flip()
app.update_all()
assert panel.canvas_var.pget(1, 1) == expected
assert editor._history_list == history

if kind in ("png", "tmx"):
    stroke = (1, 0) if kind == "tmx" else 1
    empty = (0, 0) if kind == "tmx" else 0
    editor.undo()
    assert panel.canvas_var.pget(1, 1) == stroke
    assert panel.canvas_var.pget(0, 0) == empty
    editor.undo()
    assert panel.canvas_var.pget(1, 1) == empty
    editor.redo()
    editor.redo()
    assert panel.canvas_var.pget(1, 1) == expected
    assert panel.canvas_var.pget(0, 0) == expected
"""
        result = subprocess.run(
            [sys.executable, "-c", code, kind, str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize("kind", ["png", "tmx"])
    def test_drop_history_restores_clipped_region_and_bank(
        self, kind, tmp_path, monkeypatch
    ):
        path = tmp_path / f"import.{kind}"
        colors = list(pyxel.colors)
        user_colors = [0, 0xFF0000, 0x0057AC]
        monkeypatch.setattr(pyxel, "num_user_colors", len(user_colors), raising=False)
        if kind == "png":
            banks, bank_var = pyxel.images, "image_index_var"
            canvas, editor_type = pyxel.Image(30, 27), ImageEditor
            empty, old, imported = 0, 1, 2
        else:
            banks, bank_var = pyxel.tilemaps, "tilemap_index_var"
            canvas, editor_type = pyxel.Tilemap(30, 27, 1), TilemapEditor
            empty, old, imported = (0, 0), (1, 0), (300, 513)
        original = banks[0]
        try:
            if kind == "png":
                pyxel.colors[:] = user_colors
                image = pyxel.Image(25, 22)
                image.cls(imported)
                image.save(str(path), 1)
            else:
                gid = 1 + imported[1] * 512 + imported[0]
                cells = ",".join([str(gid)] * (25 * 22))
                path.write_text(
                    '<map tilewidth="8" tileheight="8"><tileset firstgid="1" columns="512"/>'
                    f'<layer width="25" height="22"><data encoding="csv">{cells}</data></layer></map>'
                )
            pyxel.colors[:] = colors + user_colors
            banks[0] = canvas
            parent = Widget(None, 0, 0, 240, 180)
            parent.new_var("help_message_var", "")
            editor = editor_type(parent)
            editor.focus_x_var = editor.focus_y_var = 1
            canvas.pset(8, 8, old)
            editor.trigger_event("drop", str(path))
            assert canvas.pget(8, 8) == canvas.pget(29, 26) == imported
            assert canvas.pget(7, 8) == empty
            assert list(pyxel.colors) == colors + user_colors

            editor.trigger_event(
                "drop", str(path)
            )  # Importing identical data is a no-op.
            setattr(editor, bank_var, 1)
            editor.focus_x_var = editor.focus_y_var = 0
            editor.undo()
            assert getattr(editor, bank_var) == 0
            assert (editor.focus_x_var, editor.focus_y_var) == (1, 1)
            assert canvas.pget(8, 8) == old
            assert canvas.pget(29, 26) == empty
            assert not editor.can_undo

            editor.focus_x_var = editor.focus_y_var = 4
            editor.trigger_event("drop", str(path))  # Entirely outside this small bank.
            editor.trigger_event("drop", str(tmp_path / "missing"))
            assert list(pyxel.colors) == colors + user_colors
            setattr(editor, bank_var, 1)
            editor.redo()
            assert getattr(editor, bank_var) == 0
            assert (editor.focus_x_var, editor.focus_y_var) == (1, 1)
            assert canvas.pget(8, 8) == canvas.pget(29, 26) == imported
            if kind == "tmx":
                assert canvas.imgsrc == 1
        finally:
            banks[0] = original
            pyxel.colors[:] = colors

    def test_resource_drop_preserves_editor_palette(self, tmp_path):
        code = """
import sys
from pathlib import Path

import pyxel
from pyxel.editor.app import App

folder = Path(sys.argv[1])
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None

app = App(str(folder / "empty.pyxres"), "image")
system = list(pyxel.colors[: pyxel.NUM_COLORS])
editor = app._editors[0]
picker = editor._color_picker

for count in (64, 8, None):
    app.editor_type_var = int(count == 8)
    path = str(folder / f"colors-{count}.pyxres")
    pyxel.save(path)
    colors = list(pyxel.colors)
    expected = colors[pyxel.NUM_COLORS :]
    if count is not None:
        expected = [0x010101 * i for i in range(count)]
        pyxel.colors[:] = expected
        pyxel.save_pal(path)
        pyxel.colors[:] = colors

    previous = editor.color_var
    pyxel._dropped_files = [path]
    app.update_all()
    assert list(pyxel.colors) == system + expected
    assert pyxel.num_user_colors == len(expected)
    assert editor.color_var == min(previous, len(expected) - 1)

    cw = 4 if len(expected) > 16 else 8
    ch = 4 if len(expected) > 32 else 8
    last = len(expected) - 1
    assert (
        picker.check_value(
            picker.x + 1 + last % (64 // cw) * cw,
            picker.y + 1 + last // (64 // cw) * ch,
        )
        == last
    )

    editor.color_var = last
    app.draw_all()

pyxel._dropped_files = [str(folder / "missing.pyxres")]
app.update_all()
app.draw_all()
assert list(pyxel.colors) == system + expected
assert pyxel.num_user_colors == len(expected)

for count in (241, 256):
    path = str(folder / f"oversized-{count}.pyxres")
    pyxel.images[0].pset(0, 0, 2)
    pyxel.save(path)
    pyxel.images[0].pset(0, 0, 1)
    colors = list(pyxel.colors)
    pyxel.colors[:] = [0x010101 * i for i in range(count)]
    pyxel.save_pal(path)
    pyxel.colors[:] = colors
    editor.add_history({"marker": count})
    history = list(editor._history_list)

    pyxel._dropped_files = [path]
    app.update_all()
    app.draw_all()
    assert list(pyxel.colors) == colors
    assert pyxel.num_user_colors == len(expected)
    assert pyxel.images[0].pget(0, 0) == 1
    assert editor._history_list == history
"""

        result = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        missing = tmp_path / "missing.pyxres"
        assert result.stdout.splitlines()[-3:] == [
            f"Failed to load resource: Failed to open file '{missing}'",
            *[
                (
                    "Failed to load resource: Pyxel Editor supports at most 240 colors "
                    "(16 colors are reserved for the editor)"
                )
            ]
            * 2,
        ]

    def test_resource_drop_keeps_title_on_save_destination(self, tmp_path):
        code = """
import sys
from pathlib import Path

import pyxel
from pyxel.editor.app import App

folder = Path(sys.argv[1])
init = pyxel.init
pyxel.init = lambda *args, **kwargs: init(*args, **kwargs, headless=True)
pyxel.run = lambda update, draw: None
titles = []
title = pyxel.title
pyxel.title = lambda text: (titles.append(text), title(text))

resource = str(folder / "edited.pyxres")
dropped = str(folder / "dropped.pyxres")
app = App(resource, "image")
pyxel.save(dropped)
pyxel._dropped_files = [dropped]
app.update_all()
assert titles == [f"Pyxel Editor - {resource}"], titles
"""

        result = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize("editor_type", [ImageEditor, TilemapEditor])
    def test_failed_drop_reports_load_error(self, editor_type, tmp_path, capsys):
        state = Widget(None, 0, 0, 0, 0)
        state.image_index_var = state.tilemap_index_var = 0
        state.focus_x_var = state.focus_y_var = 0
        path = str(tmp_path / "missing.file")
        colors = list(pyxel.colors)
        handler = getattr(editor_type, f"_{editor_type.__name__}__on_drop")
        handler(state, path)
        kind = "image" if editor_type is ImageEditor else "tilemap"
        assert capsys.readouterr().out == (
            f"Failed to load {kind}: Failed to open file '{path}'\n"
        )
        assert list(pyxel.colors) == colors

    @pytest.mark.parametrize(
        "editor,palette_count",
        _EDITOR_PALETTE_PARAMS,
        ids=[_param_id(e, p) for e, p in _EDITOR_PALETTE_PARAMS],
    )
    def test_editor(self, editor, palette_count, tmp_path, compare_screenshots):
        if palette_count is None:
            resource = RESOURCE_FILE
            ref_name = f"editor_{editor}"
        else:
            pyxres = tmp_path / "test.pyxres"
            shutil.copy(RESOURCE_FILE, pyxres)
            pyxpal = tmp_path / "test.pyxpal"
            pyxpal.write_text(
                "\n".join(_hsv_pyxpal_lines(palette_count)) + "\n", encoding="utf-8"
            )
            resource = str(pyxres)
            ref_name = f"editor_{editor}_{palette_count}colors"

        run_editor_subprocess(editor, resource, tmp_path)
        results = collect_editor_results(tmp_path)
        compare_screenshots(ref_name, results, EDITOR_REFS_DIR)


class TestSoundEditor:
    @pytest.fixture
    def sound_editor(self):
        originals = [pyxel.sounds[i] for i in range(2)]
        try:
            for i in range(2):
                pyxel.sounds[i] = pyxel.Sound()

            parent = Widget(None, 0, 0, 240, 180)
            parent.new_var("help_message_var", "")
            yield SoundEditor(parent)
        finally:
            for i, sound in enumerate(originals):
                pyxel.sounds[i] = sound

    @pytest.mark.parametrize(
        "y,note", [(2, 59), (6, 57), (10, 55), (13, 53), (16, 52), (20, 50)]
    )
    def test_keyboard_click_matches_white_key_bottom(self, sound_editor, y, note):
        keyboard = sound_editor._piano_keyboard
        keyboard.trigger_event(
            "mouse_down", pyxel.MOUSE_BUTTON_LEFT, keyboard.x + 8, keyboard.y + y
        )
        assert keyboard._mouse_note == note

    @pytest.mark.parametrize(
        "sec,key_y,cursor_x", [(0.2499, 96, 31), (0.25, 89, 35), (0.45, 89, 35)]
    )
    def test_playback_highlights_the_current_note(
        self, sound_editor, monkeypatch, sec, key_y, cursor_x
    ):
        # At speed 30, C2 and E2 each last a quarter of a second.
        pyxel.sounds[0].set("c2e2", "s", "3", "n", 30)
        sound_editor.refresh_resource()
        channel = pyxel.Channel()
        channel.play(pyxel.sounds[0], sec=sec)
        monkeypatch.setattr(pyxel, "play_pos", lambda ch: channel.play_pos())

        sound_editor.is_visible_var = True
        sound_editor.draw_all()
        assert pyxel.pget(25, key_y) == 14
        assert pyxel.pget(cursor_x, 26) == 14

    def test_playback_and_edit_cursors_switch_together(self, sound_editor, monkeypatch):
        sound_editor.is_visible_var = True
        sound_editor.field_cursor.move_to(0, 1, False)
        positions = iter([(0, 0.0), None])
        monkeypatch.setattr(pyxel, "play_pos", lambda ch: next(positions, None))

        dimensions = pyxel.width, pyxel.height
        try:
            pyxel.resize(240, 180)
            sound_editor.draw_all()
            assert pyxel.pget(31, 26) == 14
            assert pyxel.pget(31, 149) == 10

            sound_editor.draw_all()
            assert pyxel.pget(31, 26) == 7
            assert pyxel.pget(31, 149) == 1
        finally:
            pyxel.resize(*dimensions)

    @pytest.mark.parametrize(
        "field,values,expected",
        [
            ("tones", [0, 1, 2, 3, 4, 9, 255], "TSPN???"),
            ("volumes", [0, 7, 8, 255], "07??"),
            ("effects", [0, 1, 2, 3, 4, 5, 6, 255], "NSVFHQ??"),
        ],
    )
    def test_draw_marks_unknown_values_without_changing_data(
        self, sound_editor, monkeypatch, field, values, expected
    ):
        sound = pyxel.sounds[0]
        sound.set("c2", "t", "7", "n", 30)
        getattr(sound, field)[:] = values
        drawn_text = []
        monkeypatch.setattr(
            pyxel, "text", lambda x, y, text, col: drawn_text.append(text)
        )

        sound_editor._sound_field.trigger_event("draw")
        assert expected in drawn_text
        assert list(getattr(sound, field)) == values

    @pytest.mark.parametrize(
        "speed,expected_text",
        [(1, " 1"), (99, "99"), (100, " ?"), (150, " ?"), (2**16 - 1, " ?")],
    )
    def test_view_and_bank_switch_preserve_speed(
        self, sound_editor, monkeypatch, speed, expected_text
    ):
        pyxel.sounds[0].speed = speed
        sound_editor.trigger_event("update")
        assert pyxel.sounds[0].speed == speed
        assert sound_editor.speed_var == speed

        pyxel.sounds[1].speed = speed
        sound_editor.sound_index_var = 1
        sound_editor.trigger_event("update")
        assert pyxel.sounds[1].speed == speed
        assert sound_editor.speed_var == speed

        drawn_text = []
        monkeypatch.setattr(
            pyxel, "text", lambda x, y, text, col: drawn_text.append(text)
        )
        sound_editor._speed_picker.trigger_event("draw")
        assert drawn_text == [expected_text]

    def test_speed_is_clamped_only_when_user_edits(self, sound_editor):
        sound_editor.speed_var = 150
        sound_editor.trigger_event("update")
        assert pyxel.sounds[0].speed == 150
        assert sound_editor.speed_var == 150

        sound_editor._speed_picker.dec_button.trigger_event("press")
        assert pyxel.sounds[0].speed == 99
        assert sound_editor.speed_var == 99

        sound_editor._speed_picker.dec_button.trigger_event("press")
        assert pyxel.sounds[0].speed == 98
        assert sound_editor.speed_var == 98


class TestWidget:
    @pytest.mark.parametrize(
        "button",
        [pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT, pyxel.MOUSE_BUTTON_MIDDLE],
    )
    def test_quick_click_releases_capture_for_the_next_widget(self, button):
        saved_pos = (pyxel.mouse_x, pyxel.mouse_y)
        root = Widget(None, 0, 0, 20, 10)
        widgets = [Widget(root, 0, 0, 10, 10), Widget(root, 10, 0, 10, 10)]
        events = []
        for widget in widgets:
            for name in ("mouse_down", "mouse_up", "mouse_click"):
                widget.add_event_listener(
                    name,
                    lambda *args, target=widget, event=name: events.append(
                        (target, event, args)
                    ),
                )

        try:
            for index, widget in enumerate(widgets):
                x = index * 10 + 2
                pyxel.set_mouse_pos(x, 2)
                pyxel.set_btn(button, True)
                pyxel.set_btn(button, False)
                assert pyxel.btnp(button) and pyxel.btnr(button)
                root.update_all()
                pyxel.flip()
                root.update_all()
                assert Widget._mouse_capture_info.widget is None
                assert events[index * 3 :] == [
                    (widget, "mouse_down", (button, x, 2)),
                    (widget, "mouse_up", (button, x, 2)),
                    (widget, "mouse_click", (button, x, 2)),
                ]

                pyxel.flip()
                root.update_all()
                assert len(events) == (index + 1) * 3
        finally:
            pyxel.set_btn(button, False)
            pyxel.set_mouse_pos(*saved_pos)
            pyxel.flip()
            root._end_capture()

    @pytest.mark.parametrize(
        "press_frame,release_frame,click",
        [
            (100, 101, True),
            (100, 105, True),
            (100, 106, False),
            (2**32 - 3, 2, True),
            (2**32 - 3, 3, False),
        ],
    )
    def test_held_button_releases_capture_and_checks_click_duration(
        self, monkeypatch, press_frame, release_frame, click
    ):
        saved_pos = (pyxel.mouse_x, pyxel.mouse_y)
        root = Widget(None, 0, 0, 10, 10)
        events = []
        for name in ("mouse_down", "mouse_up", "mouse_click"):
            root.add_event_listener(
                name, lambda *args, event=name: events.append(event)
            )

        try:
            pyxel.set_mouse_pos(2, 2)
            monkeypatch.setitem(vars(pyxel), "frame_count", press_frame)
            pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, True)
            root.update_all()
            pyxel.flip()
            root.update_all()
            assert Widget._mouse_capture_info.widget is root
            assert events == ["mouse_down"]

            monkeypatch.setitem(vars(pyxel), "frame_count", release_frame)
            pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, False)
            root.update_all()
            assert Widget._mouse_capture_info.widget is None
            expected = ["mouse_down", "mouse_up"]
            if click:
                expected.append("mouse_click")
            assert events == expected
            pyxel.flip()
            root.update_all()
            assert events == expected
        finally:
            pyxel.set_btn(pyxel.MOUSE_BUTTON_LEFT, False)
            pyxel.set_mouse_pos(*saved_pos)
            pyxel.flip()
            root._end_capture()


class TestColorPicker:
    @pytest.mark.parametrize(
        "count,color,x,y,expected_pixel",
        [
            (16, 15, 60, 12, 7),
            (64, 63, 62, 14, 7),
            (65, 64, 2, 18, 1),
            (240, 239, 62, 58, 1),
        ],
    )
    def test_cursor_stays_in_visible_cells(
        self, monkeypatch, count, color, x, y, expected_pixel
    ):
        original = list(pyxel.colors)
        monkeypatch.setattr(pyxel, "num_user_colors", count, raising=False)
        try:
            pyxel.colors[:] = original[: pyxel.NUM_COLORS] + [0] * count
            picker = ColorPicker(None, 0, 0, color)
            pyxel.cls(1)
            picker.draw_all()
            assert pyxel.pget(x, y) == expected_pixel
            assert picker.value_var == color
        finally:
            pyxel.colors[:] = original


class TestNumberPicker:
    def test_initial_buttons_reflect_range_bounds(self):
        picker = NumberPicker(None, 0, 0, min_value=0, max_value=3, value=0)
        assert not picker.dec_button.is_enabled_var
        assert picker.inc_button.is_enabled_var

        picker = NumberPicker(None, 0, 0, min_value=0, max_value=3, value=3)
        assert picker.dec_button.is_enabled_var
        assert not picker.inc_button.is_enabled_var

    def test_initial_value_is_clamped(self):
        picker = NumberPicker(None, 0, 0, min_value=0, max_value=3, value=99)
        assert picker.value_var == 3
        assert not picker.inc_button.is_enabled_var


class TestScrollBar:
    @pytest.mark.parametrize("slider_amount", [2, 8, 16, 32])
    @pytest.mark.parametrize("value", [-1, 0, 12, 32, 99])
    def test_initial_value_stays_within_the_viewport(self, slider_amount, value):
        bar = ScrollBar(
            None,
            0,
            0,
            width=66,
            scroll_amount=32,
            slider_amount=slider_amount,
            value=value,
        )
        assert bar.value_var == min(max(value, 0), 32 - slider_amount)

    @pytest.mark.parametrize("slider_amount", [2, 8, 16, 32])
    def test_assigned_value_uses_the_same_bounds_as_buttons(self, slider_amount):
        bar = ScrollBar(
            None, 0, 0, width=66, scroll_amount=32, slider_amount=slider_amount, value=0
        )
        bar.value_var = 99
        assert bar.value_var == 32 - slider_amount
        bar.inc_button.trigger_event("press")
        assert bar.value_var == 32 - slider_amount

        bar.value_var = -1
        assert bar.value_var == 0
        bar.dec_button.trigger_event("press")
        assert bar.value_var == 0


class TestImageViewer:
    @pytest.mark.parametrize("bank_view", [False, True])
    @pytest.mark.parametrize("split", [False, True])
    def test_right_drag_pans_by_whole_grid_steps(self, monkeypatch, bank_view, split):
        monkeypatch.setattr(pyxel, "num_user_colors", 16, raising=False)
        parent = Widget(None, 0, 0, 240, 180)
        parent.new_var("help_message_var", "")
        editor = ImageEditor(parent)
        if bank_view:
            view, grid = editor._image_viewer, 8
            view.viewport_x_var = view.viewport_y_var = 8
        else:
            view, grid = editor._canvas_panel, 16
            view.focus_x_var = view.focus_y_var = 8

        button = pyxel.MOUSE_BUTTON_RIGHT
        view.trigger_event("mouse_down", button, view.x + 24, view.y + 24)
        steps = [grid, 1] if split else [grid + 1]
        for direction, expected in [(1, 7), (-1, 8)]:
            for step in steps:
                delta = step * direction
                view.trigger_event(
                    "mouse_drag", button, view.x + 24, view.y + 24, delta, delta
                )
            if bank_view:
                assert (view.viewport_x_var, view.viewport_y_var) == (
                    expected,
                    expected,
                )
            else:
                assert (view.focus_x_var, view.focus_y_var) == (expected, expected)

        pos = (view.x + 24, view.y + 24)
        view.trigger_event("mouse_up", button, *pos)
        for delta in (grid - 1, 1):
            view.trigger_event("mouse_down", button, *pos)
            view.trigger_event("mouse_drag", button, *pos, delta, delta)
            view.trigger_event("mouse_up", button, *pos)
        if bank_view:
            assert (view.viewport_x_var, view.viewport_y_var) == (8, 8)
        else:
            assert (view.focus_x_var, view.focus_y_var) == (8, 8)

    @pytest.mark.parametrize("tilemap_mode", [False, True])
    def test_right_drag_keeps_the_viewport_inside_the_image(self, tilemap_mode):
        parent = Widget(None, 0, 0, 256, 192)
        parent.new_var("image_index_var", 0)
        parent.new_var("help_message_var", "")
        if tilemap_mode:
            parent.new_var("tilemap_index_var", 0)
        viewer = ImageViewer(parent)

        viewer.trigger_event("mouse_down", pyxel.MOUSE_BUTTON_RIGHT, viewer.x, viewer.y)
        viewer.trigger_event(
            "mouse_drag", pyxel.MOUSE_BUTTON_RIGHT, viewer.x, viewer.y, -1000, -1000
        )
        assert viewer.viewport_x_var == 24
        assert viewer.viewport_y_var == (24 if tilemap_mode else 16)

        viewer.trigger_event(
            "mouse_drag", pyxel.MOUSE_BUTTON_RIGHT, viewer.x, viewer.y, 1000, 1000
        )
        assert viewer.viewport_x_var == 0
        assert viewer.viewport_y_var == 0

    def test_tile_drag_selection_keeps_the_pressed_tile(self):
        parent = Widget(None, 0, 0, 256, 192)
        parent.new_var("image_index_var", 0)
        parent.new_var("help_message_var", "")
        parent.new_var("tilemap_index_var", 0)
        viewer = ImageViewer(parent)
        viewer.viewport_x_var = 8
        viewer.viewport_y_var = 8
        press_x = viewer.x + 1 + 7 * 8
        press_y = viewer.y + 1 + 7 * 8
        viewer.trigger_event("mouse_down", pyxel.MOUSE_BUTTON_LEFT, press_x, press_y)
        assert (viewer.focus_x_var, viewer.focus_y_var) == (15, 15)

        viewer.trigger_event(
            "mouse_drag", pyxel.MOUSE_BUTTON_LEFT, press_x - 1000, press_y - 1000, 0, 0
        )
        assert (viewer.focus_x_var, viewer.focus_y_var) == (8, 8)
        assert (viewer.focus_w_var, viewer.focus_h_var) == (8, 8)

        viewer.trigger_event(
            "mouse_drag", pyxel.MOUSE_BUTTON_LEFT, press_x + 1000, press_y + 1000, 0, 0
        )
        assert (viewer.focus_x_var, viewer.focus_y_var) == (15, 15)
        assert (viewer.focus_w_var, viewer.focus_h_var) == (8, 8)


class TestFieldCursor:
    @pytest.mark.parametrize("with_select_key", [False, True])
    @pytest.mark.parametrize(
        "maximum,wrap,length,x,y,direction,expected",
        [
            (32, 16, 32, 18, 0, "down", (2, 1)),
            (32, 16, 32, 2, 1, "up", (18, 0)),
            (32, 16, 64, 18, 0, "down", (2, 1)),
            (32, 16, 64, 2, 1, "up", (18, 0)),
            (48, 48, 48, 2, 0, "down", (2, 1)),
            (48, 48, 48, 2, 1, "up", (2, 0)),
            (48, 48, 64, 2, 0, "down", (2, 1)),
            (48, 48, 64, 2, 1, "up", (2, 0)),
        ],
    )
    def test_vertical_moves_follow_visible_rows(
        self, maximum, wrap, length, x, y, direction, expected, with_select_key
    ):
        fields = [[0] * length, [1] * 8]
        cursor = FieldCursor(
            None,
            max_field_length=maximum,
            field_wrap_length=wrap,
            max_field_values=[63, 63],
            get_field=fields.__getitem__,
            add_pre_history=lambda *args, **kwargs: None,
            add_post_history=lambda *args, **kwargs: None,
            enable_cross_field_copy=True,
        )
        cursor.move_to(x, y, False)

        getattr(cursor, "move_" + direction)(with_select_key)

        assert (cursor.x, cursor.y) == expected
        assert not cursor.is_selecting
        assert fields == [[0] * length, [1] * 8]

    @pytest.mark.parametrize("with_select_key", [False, True])
    def test_vertical_move_retains_partial_row_insertion(
        self, cursor_fields, with_select_key
    ):
        cursor, fields = cursor_fields
        fields[0] = [0] * 16
        cursor.move_to(2, 0, False)

        cursor.move_down(with_select_key)

        assert cursor.y == 0
        assert cursor.x == (2 if with_select_key else 16)
        assert cursor.width == (14 if with_select_key else 1)
        assert cursor.is_selecting == with_select_key
        assert fields[0] == [0] * 16

    @pytest.fixture
    def cursor_fields(self):
        fields = [[], [10, 11, 12, 13, 14, 15], [3]]
        cursor = FieldCursor(
            None,
            max_field_length=32,
            field_wrap_length=16,
            max_field_values=[63] * len(fields),
            get_field=fields.__getitem__,
            add_pre_history=lambda *args, **kwargs: None,
            add_post_history=lambda *args, **kwargs: None,
            enable_cross_field_copy=True,
        )
        return cursor, fields

    @pytest.mark.parametrize("with_select_key", [False, True])
    @pytest.mark.parametrize(
        "source,destination,x,expected_x", [(0, 1, 4, 4), (2, 1, 4, 4), (1, 2, 4, 1)]
    )
    def test_cross_field_move_uses_destination_length(
        self, cursor_fields, source, destination, x, expected_x, with_select_key
    ):
        cursor, _ = cursor_fields
        cursor.move_to(0, source, False)
        cursor.move_to(x, destination, with_select_key)
        assert (cursor.x, cursor.y) == (expected_x, destination)
        assert not cursor.is_selecting

    def test_shift_only_changes_existing_values(self, cursor_fields):
        cursor, fields = cursor_fields
        cursor.move_to(6, 1, False)
        cursor.shift(1)
        cursor.move_to(0, 0, False)
        cursor.shift(1)
        assert fields == [[], [10, 11, 12, 13, 14, 15], [3]]

        cursor.move_to(4, 1, False)
        cursor.move_to(5, 1, True)
        cursor.shift(1)
        assert fields[1] == [10, 11, 12, 13, 15, 16]

    def test_first_music_field_click_inserts_at_clicked_position(
        self, cursor_fields, monkeypatch
    ):
        cursor, fields = cursor_fields
        parent = Widget(None, 0, 0, 256, 192)
        parent.field_cursor = cursor
        parent.get_field = fields.__getitem__
        parent.new_var("is_playing_var", False)
        parent.new_var("help_message_var", "")
        field = MusicField(parent, 0, 0, 1)
        monkeypatch.setattr(pyxel, "btn", lambda key: False)

        field.trigger_event("mouse_down", pyxel.MOUSE_BUTTON_LEFT, 21 + 4 * 12, 2)
        cursor.insert(63)
        assert fields == [[], [10, 11, 12, 13, 63, 14, 15], [3]]


class TestUserPal:
    def test_user_pal_maps_all_user_colors(self):
        saved_colors = list(pyxel.colors)
        saved_num_user = getattr(pyxel, "num_user_colors", None)
        try:
            user_colors = [0x100000 + i for i in range(64)]
            pyxel.colors[:] = saved_colors + user_colors
            pyxel.num_user_colors = len(user_colors)  # type: ignore[attr-defined]
            pyxel.user_pal()  # type: ignore[attr-defined]
            try:
                for i in range(pyxel.num_user_colors):  # type: ignore[attr-defined]
                    pyxel.cls(0)
                    pyxel.rect(0, 0, 1, 1, i)
                    assert pyxel.pget(0, 0) == pyxel.NUM_COLORS + i
            finally:
                pyxel.pal()
        finally:
            pyxel.colors[:] = saved_colors
            if saved_num_user is None:
                if hasattr(pyxel, "num_user_colors"):
                    delattr(pyxel, "num_user_colors")
            else:
                pyxel.num_user_colors = saved_num_user  # type: ignore[attr-defined]


def _hsv_pyxpal_lines(count):
    lines = []
    for i in range(count):
        r, g, b = colorsys.hsv_to_rgb(i / count, 0.8, 1.0)
        lines.append(f"{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}")
    return lines
