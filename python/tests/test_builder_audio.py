from types import SimpleNamespace

import pyxel
from pyxel.builder.music_page import MusicPage
from pyxel.builder.sound_page import SoundPage
from pyxel.builder.tone_page import TonePage
from pyxel.builder.ui import InputEvent


def pointer(kind, position, *, finger=None):
    return InputEvent(
        kind,
        x=position[0],
        y=position[1],
        button=pyxel.MOUSE_BUTTON_LEFT,
        device="mouse" if finger is None else "touch",
        pointer=0 if finger is None else finger,
    )


def test_keyboard_uses_current_scroll_before_and_after_drawing(monkeypatch):
    played = []
    stopped = []
    monkeypatch.setattr(
        pyxel, "play", lambda ch, sound, *, loop: played.append((ch, sound.notes[0]))
    )
    monkeypatch.setattr(pyxel, "stop", stopped.append)
    page = SoundPage(SimpleNamespace())
    page.update([], dt=0)
    page.timeline.scroll_to(0, 40)
    x, y = page.keyboard.origin
    key = (x + 4, y + 1)
    page.update([pointer("pointer_down", key, finger=7)], dt=0)
    canvas = pyxel.Image(page.width, page.height)
    page.draw(canvas)
    page.draw(canvas)
    page.update(
        [pointer("pointer_down", key, finger=9), pointer("pointer_up", key, finger=7)],
        dt=0,
    )
    assert played == [(0, 49), (1, 49)]
    assert stopped == [0]
    page.update([pointer("pointer_cancel", key, finger=9)], dt=0)
    assert stopped == [0, 1]


def test_music_shelf_drop_edits_only_the_target_lane_once(monkeypatch):
    monkeypatch.setattr(pyxel, "musics", [pyxel.Music()])
    page = MusicPage(SimpleNamespace())
    page.sequences = [[4] for _ in pyxel.channels]
    page.update([], dt=0)
    sx, sy = page.shelf.view.origin
    source = (sx + 3 * 28 + 8, sy + 4)
    x, y = page.timeline.origin
    destination = (x + 1, y + 2)
    page.update(
        [
            pointer("pointer_down", source),
            pointer("pointer_move", destination),
            pointer("pointer_up", destination),
        ],
        dt=0,
    )
    assert page.sequences[0] == [3]
    assert page.sequences[1] == [4]

    destination = (x + 400, y + 2)
    page.update(
        [
            pointer("pointer_down", source),
            pointer("pointer_move", destination),
            pointer("pointer_up", destination),
        ],
        dt=0,
    )
    assert page.sequences[0] == [3, 3]
    assert page.sequences[1] == [4]


def test_double_clicking_a_music_clip_opens_its_sound():
    opened = []
    app = SimpleNamespace(
        jump=opened.append, page=SimpleNamespace(set_bank=opened.append)
    )
    page = MusicPage(app)
    page.sequences = [[4] for _ in pyxel.channels]
    page.update([], dt=0)
    x, y = page.timeline.origin
    pos = (x + 1, y + 2)
    click = [pointer("pointer_down", pos), pointer("pointer_up", pos)]
    page.update(click, dt=0)
    assert opened == []
    page.update(click, dt=0.1)
    assert opened == ["sound", 4]


def test_adjacent_music_clips_and_empty_space_are_separate_click_targets(monkeypatch):
    sounds = [SimpleNamespace(notes=[12], speed=120) for _ in range(8)]
    monkeypatch.setattr(pyxel, "sounds", sounds)
    banks = []
    app = SimpleNamespace(
        jump=lambda _: None, page=SimpleNamespace(set_bank=banks.append)
    )
    page = MusicPage(app)
    page.sequences[0] = [4, 5]
    page.update([], dt=0)
    x, y = page.timeline.origin

    def click(offset):
        pos = (x + offset, y + 3)
        page.update([pointer("pointer_down", pos), pointer("pointer_up", pos)], dt=0.03)

    # Both sides of the eight-pixel clip boundary are within double-click distance.
    click(7)
    click(9)
    assert banks == []
    click(9)
    assert banks == [5]
    click(17)
    click(17)
    assert banks == [5]


def test_tone_bank_changes_the_displayed_format_and_waveform_controls(monkeypatch):
    wave = SimpleNamespace(mode=0, sample_bits=1, wavetable=[0, 1], gain=0.3)
    noise = SimpleNamespace(mode=2, sample_bits=0, wavetable=[], gain=0.6)
    monkeypatch.setattr(pyxel, "tones", [wave, noise])
    page = TonePage(SimpleNamespace())
    assert page.curve.interactive
    assert page.settings["SAMPLES"].value == 2
    assert page.settings["BITS"].value == 1
    assert page.settings["GAIN"].value == 0.3
    page.set_bank(1)
    assert page.mode.value == 2
    assert not page.curve.interactive
    assert not any(control.enabled for control in page.wave_actions)
    assert page.settings["SAMPLES"].value == 0
    assert page.settings["BITS"].value == 0
    assert page.settings["GAIN"].value == 0.6


def test_music_playback_sees_shelf_edits_and_preserves_other_lanes(monkeypatch):
    music = pyxel.Music()
    music.set([1], [], [2], [], [7])
    monkeypatch.setattr(pyxel, "musics", [music])
    monkeypatch.setattr(
        pyxel, "sounds", [SimpleNamespace(notes=[12], speed=30) for _ in range(8)]
    )
    played = []

    def playm(bank, *, sec, loop):
        played.append(([list(seq) for seq in pyxel.musics[bank].seqs], sec, loop))

    monkeypatch.setattr(pyxel, "playm", playm)
    app = SimpleNamespace(modified=False)
    page = MusicPage(app)
    page.channel = 1
    page.use_sound(None, 3)
    page.loop = True
    page.play(from_cursor=True)
    page.play()
    assert played == [
        ([[1], [3], [2], [], [7]], 0.25, True),
        ([[1], [3], [2], [], [7]], 0.0, True),
    ]
    assert app.modified
