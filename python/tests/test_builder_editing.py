import wave
from itertools import pairwise, product

import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.app import App
from pyxel.builder.colors import ART
from pyxel.builder.parts.audio import (
    NOTE_COLOR,
    TICK_SECONDS,
    Ruler,
    in_air,
    seek_seconds,
)
from pyxel.builder.resources import summarize
from pyxel.builder.screens.common import THEME
from pyxel.builder.screens.import_data import occupied_slots
from pyxel.builder.ui import Dialog, Label, Menu, raw_event


@pytest.fixture
def app(monkeypatch):
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics, pyxel.tones)
    saved = [list(bank) for bank in banks]
    colors, sources = list(pyxel.colors), sample.SUMMARIES[:]
    monkeypatch.setattr(pyxel, "init", lambda *args, **kw: None)
    try:
        pyxel.tones[:] = [pyxel.Tone() for _ in saved[-1]]
        pyxel.tones[0].wavetable[:] = [0] * 32
        builder = App()
        builder.update([])
        yield builder
    finally:
        pyxel.stop()
        for bank, values in zip(banks, saved):
            bank[:] = values
        pyxel.colors[:] = colors
        sample.SUMMARIES[:] = sources


def point(app, widget, kind, x, y, contact=1):
    ox, oy = widget.screen_origin
    app.update(
        [
            raw_event(
                "pointer_" + kind,
                ox + x,
                oy + y,
                pointer_id=("touch", contact),
                device="touch",
                button=pyxel.MOUSE_BUTTON_LEFT,
            )
        ]
    )


def tap(app, widget, contact=1):
    for kind in ("down", "up"):
        point(app, widget, kind, 5, 4, contact=contact)


def key(app, code, *, repeats=0, **mods):
    app.update(
        [
            raw_event("key_down", key=code, **mods),
            *[
                raw_event("key_down", key=code, repeat=True, **mods)
                for _ in range(repeats)
            ],
            raw_event("key_up", key=code, **mods),
        ]
    )


@pytest.mark.parametrize("name", ["image", "tilemap", "sound", "music"])
def test_clicking_outside_a_number_returns_keys_to_the_editor(app, name):
    app.new_project()
    app.switch(name)
    app.update([])
    field = app.screens[name].index
    tap(app, field)
    app.update([raw_event("text", text="1")])
    assert "ENTER TO APPLY" in field.focus_hint()
    tap(app, app.status_bar)
    assert not field.focused and field.value == 1
    key(app, pyxel.KEY_C, control=True, shift=True)
    assert f"COPIED {name.upper()} 1" in app.status_text()


@pytest.mark.parametrize("name", ["image", "tilemap", "sound", "music"])
def test_held_cut_and_paste_only_act_once(app, name):
    app.new_project()
    pyxel.images[0].pset(0, 0, 5)
    pyxel.tilemaps[0].pset(0, 0, (5, 2))
    pyxel.sounds[0].notes[:] = [24, 26, 28]
    pyxel.musics[0].set([1, 2, 3])
    app.switch(name)
    page = app.screens[name]
    app.update([])
    if name in ("image", "tilemap"):
        page.view.selection = (0, 0, 1, 1)
        original = page.resource.pget(0, 0)
    else:
        part = page.roll if name == "sound" else page.lanes[0]
        part.selection = (0, 0)
        original = page.bank_data()
    key(app, pyxel.KEY_X, control=True, repeats=2)
    key(app, pyxel.KEY_V, control=True, repeats=2)
    if name in ("image", "tilemap"):
        assert page.resource.pget(0, 0) == original
    else:
        assert page.bank_data() == original
    app.step_history(False)
    app.step_history(False)
    assert not app.dirty


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_holding_paste_after_releasing_control_does_not_flip_the_selection(app, name):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    original = 5 if name == "image" else (5, 2)
    page.resource.pset(0, 0, original)
    page.view.selection = (0, 0, 2, 2)
    key(app, pyxel.KEY_C, control=True)
    app.update(
        [
            raw_event("key_down", key=pyxel.KEY_V, control=True),
            raw_event("key_down", key=pyxel.KEY_V, repeat=True),
            raw_event("key_up", key=pyxel.KEY_V),
        ]
    )
    assert page.resource.pget(0, 0) == original
    assert not app.dirty
    key(app, pyxel.KEY_V, repeats=1)
    assert page.resource.pget(0, 1) == original


def test_open_source_uses_the_tile_being_painted(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.resource.pset(0, 0, (5, 2))
    page.view.selection = (0, 0, 1, 1)
    page.set_stamp((7, 3, 1, 1))
    app.update([])
    point(app, page.view.view.viewport, "down", 4, 4)
    key(app, pyxel.KEY_RETURN)
    assert page.resource.pget(0, 0) == (7, 3)
    assert app.current == "image"
    assert app.screens["image"].view.selection == (56, 24, 8, 8)


@pytest.mark.parametrize("tab", range(4))
def test_switching_tabs_cancels_held_delete_and_commits_the_number_field(app, tab):
    app.new_project()
    pyxel.images[0].pset(0, 0, 5)
    pyxel.tilemaps[0].pset(0, 0, (5, 2))
    pyxel.sounds[0].notes[:] = [24, 26]
    pyxel.musics[0].set([0, 1])
    tabs = app.top_bar.tabs.tabs
    app.switch(tabs[tab].tab_name)
    app.update([])
    for name in ("image", "tilemap"):
        app.screens[name].view.selection = (0, 0, 1, 1)
    app.screens["sound"].roll.selection = (0, 0)
    app.screens["music"].lanes[0].selection = (0, 0)
    source = app.screens[app.current]
    app.update([raw_event("key_down", key=pyxel.KEY_DELETE)])
    assert source.modified
    tap(app, tabs[(tab + 1) % 4])
    dest = app.screens[app.current]
    assert source is not dest
    app.update(
        [
            raw_event("key_down", key=pyxel.KEY_DELETE, repeat=True),
            raw_event("key_up", key=pyxel.KEY_DELETE),
        ]
    )
    assert not dest.modified
    dest.index.request_focus()
    app.update([raw_event("text", text="1")])
    key(app, pyxel.KEY_LEFT, alt=True)
    assert dest.index.value == 1 and app.screens[app.current] is source


def test_escape_cancels_the_stroke_then_deselects_before_going_back(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    key(app, pyxel.KEY_RETURN)
    assert app.current == "image"
    app.top_bar.open.dispatch("select", "import")
    assert not app.top_bar.back.visible
    key(app, pyxel.KEY_ESCAPE)
    assert app.current == "image" and app.top_bar.back.visible
    image = app.screens["image"]
    view = image.view.view.viewport
    point(app, view, "down", 4, 4)
    key(app, pyxel.KEY_ESCAPE)
    point(app, view, "up", 4, 4)
    assert app.current == "image" and not app.dirty
    assert image.view.selection == (0, 0, 8, 8)
    key(app, pyxel.KEY_ESCAPE, repeats=2)
    assert app.current == "image" and image.view.selection is None
    assert "ESC TO RETURN" in app.status_text()
    key(app, pyxel.KEY_ESCAPE)
    assert app.current == "tilemap"
    key(app, pyxel.KEY_RETURN)
    point(app, view, "down", 4, 4)
    tap(app, app.top_bar.tabs.tabs[1], contact=2)
    point(app, view, "up", 4, 4)
    assert app.current == "tilemap" and image.modified
    image.undo()
    assert not app.dirty


def test_return_from_new_with_a_note_still_held_commits_the_note_and_placement(app):
    app.new_project()
    app.switch("music")
    music = app.screens["music"]
    music.edit_copy()
    app.update([])
    sound = app.screens["sound"]
    view = sound.roll_view.viewport
    point(app, view, "down", 2, 15)
    _, note = sound.roll.preview
    tap(app, app.top_bar.back, contact=2)
    point(app, view, "up", 2, 15)
    assert app.current == "music" and list(music.music().seqs[0]) == [0]
    assert list(pyxel.sounds[0].notes) == [note]
    app.step_history(False)
    app.step_history(False)
    assert not app.dirty and not any(music.music().seqs)


@pytest.mark.parametrize("field", ["note", "tone", "volume", "effect"])
def test_shift_click_and_arrows_extend_the_same_edge_and_cancel_restores_it(app, field):
    app.new_project()
    pyxel.sounds[0].set("c2" * 10, "t" * 10, "4" * 10, "n" * 10, 15)
    app.switch("sound")
    sound = app.screens["sound"]
    sound.roll.tool = "select"
    app.update([])
    part = sound.fields[field]
    area = sound.roll_view.viewport if field == "note" else part
    x, y = area.screen_origin

    def click(i, shift=False):
        app.update(
            [
                raw_event(
                    "pointer_" + kind,
                    x + i * part.pitch + 2,
                    y + 4,
                    button=pyxel.MOUSE_BUTTON_LEFT,
                    shift=shift,
                )
                for kind in ("down", "up")
            ]
        )

    part.caret = 0
    key(app, pyxel.KEY_END)
    click(12, True)
    assert part.selection is None and part.caret == 10
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RIGHT)
    key(app, pyxel.KEY_RIGHT)
    click(1, True)
    assert part.selection == (1, 1) and part.caret == 1
    key(app, pyxel.KEY_LEFT, shift=True)
    assert part.selection == (0, 1) and part.caret == 0

    click(1)
    click(3, True)
    click(5, True)
    assert part.selection == (1, 5)
    key(app, pyxel.KEY_RIGHT, shift=True)
    assert part.selection == (1, 6)
    click(0, True)
    assert part.selection == (0, 1) and part.caret == 0
    other = sound.rows["tone"] if field == "note" else sound.roll_view.viewport
    point(app, other, "down", 3, 4)
    app.update([raw_event("cancel")])
    assert sound.marked_part() is part and part.selection == (0, 1) and part.caret == 0
    assert not app.dirty


@pytest.mark.parametrize(
    "name", ["image", "tilemap", "note", "tone", "volume", "effect", "music"]
)
def test_holding_a_selection_at_an_edge_scrolls_until_release(app, name):
    app.new_project()
    pyxel.sounds[0].set("c2" * 144, "s" * 144, "4" * 144, "n" * 144, 10)
    pyxel.sounds[1].set("c2d2", "t", "6", "n", 30)
    pyxel.musics[0].set([1] * 96)
    app.switch(name if name in ("image", "tilemap", "music") else "sound")
    page = app.screens[app.current]
    if name in ("image", "tilemap"):
        part = page.view
        view = part.view
        part.tool = "select"
    elif name == "music":
        view, part = page.lanes_view, page.lanes[0]
        page.zoom.value = "8X"
    else:
        page.roll.tool = "select"
        view, part = page.roll_view, page.fields[name]
    app.update([])
    view.scroll_to(0, 0)
    x, y = view.viewport.screen_origin
    y = part.screen_origin[1] if name in ("tone", "volume", "effect") else y

    def move(kind, dx):
        app.update(
            [
                raw_event(
                    "pointer_" + kind, x + dx, y + 4, button=pyxel.MOUSE_BUTTON_LEFT
                )
            ]
        )

    original = part.selection, view.scroll_x
    move("down", 4)
    move("move", view.view_width + 12)
    for _ in range(12):
        app.update([])
    assert view.scroll_x > original[1]
    app.update([raw_event("cancel")])
    assert (part.selection, view.scroll_x) == original

    move("down", 4)
    move("move", view.view_width + 12)
    first = part.selection
    for _ in range(36):
        app.update([])
    assert (
        view.scroll_x > view.unit[0] and view.scroll_y == 0 and part.selection != first
    )
    move("up", view.view_width + 12)
    if name in ("note", "tone", "volume", "effect"):
        assert part.selection[1] == (view.scroll_x + view.view_width - 2) // part.pitch
    end = view.scroll_x, part.selection
    app.update([])
    assert (view.scroll_x, part.selection) == end and not app.dirty


@pytest.mark.parametrize("name", ["note", "tone", "volume", "effect", "music"])
def test_tapping_the_timeline_border_only_targets_the_last_visible_item(app, name):
    app.new_project()
    pyxel.sounds[0].set("c2" * 250, "t" * 250, "7" * 250, "n" * 250, 15)
    pyxel.sounds[1].set("d2", "t", "7", "n", 15)
    pyxel.musics[0].set([1] * 500)
    app.switch("music" if name == "music" else "sound")
    page = app.screens[app.current]
    if name == "music":
        view, part = page.lanes_view, page.lanes[0]
        page.zoom.value = "1X"
    else:
        view, part = page.roll_view, page.fields[name]
        page.roll.tool = "select"
    app.update([])
    view.scroll_to(0, 0)
    app.update([])
    x = view.view_width - 1
    last = part.clip_at(x - 1) if name == "music" else (x - 1) // part.pitch
    assert part.hint_at(x, 4) == part.hint_at(x - 1, 4)
    for kind in ("down", "up"):
        point(app, part, kind, x, 4)
    if name in ("note", "music"):
        assert part.selection == (last, last)
    else:
        assert part.selection is None and part.caret == last
    if name == "music":
        for _ in range(3):
            key(app, pyxel.KEY_RIGHT)
            assert view.scroll_x < part.focus_rect()[0] < view.scroll_x + x
    assert not app.dirty


def hold_song_clock(monkeypatch, count):
    # The device can render a buffer between a seek and play_pos(). Use the
    # same sequences on channels whose clocks stay at the seek point.
    channels = [pyxel.Channel() for _ in range(count)]

    def play_music(bank, *, sec, loop):
        for channel, seq in zip(channels, pyxel.musics[bank].seqs):
            channel.play(list(seq), sec=sec, loop=loop)

    monkeypatch.setattr(pyxel, "playm", play_music)
    monkeypatch.setattr(
        pyxel, "play_pos", lambda ch: channels[ch].play_pos() if ch < count else None
    )


@pytest.mark.parametrize(
    "samples, rest", [(1234, 0), (1234, 1321), (1234, 1330), (44100, 0)]
)
def test_play_from_clip_after_pcm(app, tmp_path, samples, rest, monkeypatch):
    app.new_project()
    path = tmp_path / "voice.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 22050, samples, "NONE", "not compressed"))
        file.writeframes(bytes(samples * 2))
    pyxel.sounds[0].set("r" * 16, "t", "7", "n", 15)
    pyxel.sounds[0].pcm(str(path))
    pyxel.sounds[1].set("c4d4e4", "t", "7", "n", 1)
    pyxel.sounds[2].set("r" * rest, "t", "7", "n", 15)
    prefix = [0, 2] if rest else [0, 1, 0]
    pyxel.musics[0].set(prefix + [1])
    hold_song_clock(monkeypatch, 1)
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_LEFT)
    key(app, pyxel.KEY_SPACE, shift=True)
    clip, elapsed = pyxel.play_pos(0)
    assert clip == len(prefix) and 0 <= elapsed < 0.0001
    key(app, pyxel.KEY_SPACE)
    key(app, pyxel.KEY_RETURN)
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RIGHT)
    key(app, pyxel.KEY_RETURN, control=True)
    assert app.screens["sound"].roll.playhead == 1
    key(app, pyxel.KEY_SPACE)


@pytest.mark.parametrize("count", [1, 11, 12])
def test_play_from_clip_keeps_a_one_tick_note_after_long_rests(app, count, monkeypatch):
    app.new_project()
    hold_song_clock(monkeypatch, 2)
    pyxel.sounds[0].set("r" * 128, "t", "6", "n", 15)
    pyxel.sounds[1].set("c4", "t", "7", "n", 1)
    pyxel.sounds[2].set("e4g4a4f4", "t", "7", "n", 1)
    pyxel.musics[0].set([0] * count + [1], [0] * count + [2])
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_LEFT)
    for route in ("music", "sound"):
        if route == "music":
            key(app, pyxel.KEY_SPACE, shift=True)
        else:
            key(app, pyxel.KEY_RETURN)
            key(app, pyxel.KEY_RETURN, control=True)
            sound = app.screens["sound"]
            assert sound.roll.playhead == 0 and "CH1: E4" in sound.shelf.caption.text
        for ch in (0, 1):
            clip, sec = pyxel.play_pos(ch)
            assert clip == count and 0 <= sec < 0.0001
        key(app, pyxel.KEY_SPACE)


def test_play_from_cursor_after_entering_notes_and_clips(app, monkeypatch):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.insert(24)
    sound.insert(26)
    assert sound.roll.caret == 2
    step = sound.sound().speed
    calls = []
    monkeypatch.setattr(pyxel, "play", lambda *a, **kw: calls.append(kw["sec"]))
    monkeypatch.setattr(pyxel, "playm", lambda *a, **kw: calls.append(kw["sec"]))
    assert "FROM STEP 0" in sound.transport.buttons["playcur"].hint_at(0, 0)
    key(app, pyxel.KEY_SPACE, shift=True)
    sound.act("stop")
    sound.roll.caret = 1
    sound.act("playcur")
    assert calls == [0, seek_seconds(step)]

    app.switch("music")
    music = app.screens["music"]
    music.insert(0)
    music.act("playcur")
    assert calls[-1] == 0
    music.lanes[1].caret = 0
    music.insert(0)
    music.insert(0)
    music.lanes[0].caret = 1
    music.act("playcur")
    assert calls[-1] == seek_seconds(2 * step)
    music.lanes[1].caret = 2
    assert "FROM START" in music.transport.buttons["playcur"].hint_at(0, 0)
    music.act("playcur")
    assert calls == [0, seek_seconds(step), 0, seek_seconds(2 * step), 0]


def test_music_keeps_the_selected_channel_in_view_over_a_short_loop(app, monkeypatch):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "6", "n", 15)
    pyxel.musics[0].set([0], [0] * 90)
    app.switch("music")
    page = app.screens["music"]
    page.zoom.value = "8X"
    app.update([])
    page.lanes[1].selection = (70, 70)
    page.looping = True
    monkeypatch.setattr(
        pyxel, "play_pos", lambda ch: ((0, 0), (70, 0))[ch] if ch < 2 else None
    )
    page.act("playcur")
    app.update([])
    view = page.lanes_view
    x = page.lanes[1].playhead_x()
    assert view.scroll_x < x < view.scroll_x + view.view_width - 1

    frame = pyxel.Image(480, 360)
    app.draw(frame)
    left, top = view.viewport.screen_origin
    for edge in (left, left + view.view_width - 1):
        assert frame.pget(edge, top + 4) == page.lanes[0].theme.ink


@pytest.mark.parametrize("name", ["sound", "music"])
def test_playhead_follows_long_sequences_until_the_user_scrolls(app, monkeypatch, name):
    app.new_project()
    pyxel.sounds[0].set("c2" * 200, "t", "6", "n", 10)
    pyxel.sounds[1].set("c2d2", "t", "6", "n", 30)
    pyxel.musics[0].set([], [1] * 96)
    app.switch(name)
    page = app.screens[name]
    if name == "music":
        page.zoom.value = "8X"
        view = page.lanes_view
        pos = (72, 0.25)
        x = 72 * 32 + 17
    else:
        view = page.roll_view
        pos = (0, 12.0)
        x = 144 * page.roll.pitch
    app.update([])
    monkeypatch.setattr(
        pyxel, "play_pos", lambda ch: pos if ch == (name == "music") else None
    )
    page.act("play")
    app.update([])
    assert view.scroll_x <= x < view.scroll_x + view.view_width
    view.scroll_to(0, 0)
    app.update([])
    assert view.scroll_x == 0
    page.act("stop")
    page.act("play")
    app.update([])
    assert view.scroll_x > 0
    pos = (0, 0.0)
    app.update([])
    assert view.scroll_x == 0 and not app.dirty
    app.switch("image")
    assert not page.playing and not page.transport.buttons["play"].latched


def test_a_hop_lands_within_its_step_and_fast_steps_stay_up():
    step = 30 * TICK_SECONDS
    assert in_air(0, step) and in_air(0.09, step)
    assert not in_air(0.11, step) and not in_air(step - 0.01, step)
    # The audio clock can round a seek just below the next step.
    assert in_air(step - 1e-7, step)
    fast = 5 * TICK_SECONDS
    assert all(in_air(i * fast / 8, fast) for i in range(16))


def _roll_while_playing(app, monkeypatch, notes, volumes, seconds, scroll=0):
    app.new_project()
    pyxel.sounds[0].set(notes, "t", volumes, "n", 30)
    app.switch("sound")
    page = app.screens["sound"]
    app.update([])
    page.roll_view.scroll_to(0, scroll)
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: None if ch else (0, seconds))
    page.act("play")
    app.update([])
    assert page.roll_view.scroll_y == scroll
    frame = pyxel.Image(480, 360)
    app.draw(frame)
    return page.roll, frame


# How far the first note is drawn above its own row
def _lift(roll, frame, note):
    ox, oy = roll.screen_origin
    x, y = ox + roll.pitch // 2, oy + 1 + (roll.top - note) * roll.row
    rows = [i for i in range(-4, roll.row) if frame.pget(x, y + i) == NOTE_COLOR]
    assert len(rows) in (0, roll.row)
    return -rows[0] if rows else None


def test_the_playing_note_hops_and_lands_on_its_row(app, monkeypatch):
    for seconds, lift in ((0.02, 2), (0.2, 0)):
        roll, frame = _roll_while_playing(app, monkeypatch, "c2r", "7", seconds, 60)
        assert _lift(roll, frame, 24) == lift


def test_a_silent_step_does_not_hop(app, monkeypatch):
    roll, frame = _roll_while_playing(app, monkeypatch, "c2c2", "0", 0.02, 60)
    ox, oy = roll.screen_origin
    y = oy + 1 + (roll.top - 24) * roll.row
    # A muted note is only an outline, and stays on its own row.
    assert frame.pget(ox + 4, y) == frame.pget(ox + 4, y + roll.row - 1) == NOTE_COLOR
    assert frame.pget(ox + 4, y + 2) == THEME.active
    assert frame.pget(ox + 4, y - 2) != NOTE_COLOR


def test_only_the_playing_step_is_shaded_behind_its_notes(app, monkeypatch):
    roll, frame = _roll_while_playing(app, monkeypatch, "c2rc2", "7", 0.27, 60)
    assert roll.playhead == 1  # A rest marks its step too
    ox, oy = roll.screen_origin
    y = oy + roll.timeline.scroll_y + 7
    shaded = [i for i in range(24) if frame.pget(ox + i, y) == THEME.active]
    assert shaded == list(range(roll.pitch + 1, 2 * roll.pitch))


def test_a_hop_at_the_top_of_the_view_stays_below_its_frame(app, monkeypatch):
    note = 47
    scroll = (59 - note) * 5
    roll, up = _roll_while_playing(app, monkeypatch, "b3r", "7", 0.02, scroll)
    _, down = _roll_while_playing(app, monkeypatch, "b3r", "7", 0.2, scroll)
    x, y, w, _ = roll.timeline.viewport.screen_rect
    for frame in (up, down):
        assert all(frame.pget(i, y) == THEME.ink for i in range(x + 2, x + w - 2))
        assert all(
            frame.pget(x + 4, y + 1 + i) == frame.pget(x + 5, y + 1 + i) == NOTE_COLOR
            for i in range(roll.row)
        )


def _lanes_while_playing(app, monkeypatch, zoom, seconds):
    app.new_project()
    pyxel.sounds[0].set("c2e2", "t", "7", "n", 30)
    pyxel.sounds[1].set("r", "t", "7", "n", 60)
    pyxel.musics[0].set([0] * 4, [1, 1])
    app.switch("music")
    page = app.screens["music"]
    page.zoom.value = zoom
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: (1, seconds) if ch < 2 else None)
    page.act("play")
    app.update([])
    frame = pyxel.Image(480, 360)
    app.draw(frame)

    def row(lane, y):
        ox, oy = lane.screen_origin
        a, b = lane.edges[1], lane.edges[2]
        return [frame.pget(ox + x, oy + y) for x in range(a - 1, b + 3)]

    return page.lanes[:2], row


def test_the_playing_clip_keeps_its_outline_and_a_light_playhead(app, monkeypatch):
    for seconds in (0.0, 0.25, 0.4):
        lanes, row = _lanes_while_playing(app, monkeypatch, "4X", seconds)
        for lane in lanes:
            _, before, edge, *inside, last, after = row(lane, lane.height - 5)
            assert edge == last == THEME.ink
            assert THEME.ink not in (before, after)
            # Notes are red, so no line over them may be.
            at = lane.playhead_x() - lane.edges[1] - 2
            expected = [THEME.active] * len(inside)
            if seconds:
                expected[at] = THEME.face
            assert inside == expected


def test_a_clip_too_short_for_a_line_still_shows_that_it_plays(app, monkeypatch):
    lanes, row = _lanes_while_playing(app, monkeypatch, "1/2X", 0.0)
    for lane in lanes:
        assert lane.edges[2] - lane.edges[1] <= 4
        assert THEME.active in row(lane, 6)


def test_the_playhead_passes_behind_the_number_of_a_clip(app, monkeypatch):
    app.new_project()
    pyxel.sounds[0].set("c2e2", "t", "7", "n", 60)
    pyxel.musics[0].set([0])
    app.switch("music")
    page = app.screens["music"]
    page.zoom.value = "4X"
    lane = page.lanes[0]
    seconds = None
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: None if ch else (0, seconds))

    def digits():
        app.update([])
        frame = pyxel.Image(480, 360)
        app.draw(frame)
        ox, oy = lane.screen_origin
        return {
            (x, y)
            for x in range(4, 13)
            for y in range(6, 11)
            if frame.pget(ox + x, oy + y) == THEME.ink
        }

    app.update([])
    expected = digits()
    page.act("play")
    for i in range(1, 12):
        seconds = i / 32
        assert digits() == expected


@pytest.mark.parametrize("name", ["sound", "music"])
def test_playback_lights_its_sounds_and_tab_until_it_stops(app, monkeypatch, name):
    app.new_project()
    pyxel.sounds[3].set("c2e2g2c3", "t", "7", "n", 30)
    pyxel.sounds[5].set("c2e2g2c3", "t", "7", "n", 30)
    pyxel.musics[0].set([3], [5])
    app.switch("music")
    page = app.screens["music"]
    if name == "sound":
        page.open_sound(0, 0)
        page = app.screens["sound"]
    app.update([])
    seconds = 0.02
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: (0, seconds) if ch < 2 else None)
    page.act("song" if name == "sound" else "play")
    tab = next(tab for tab in app.top_bar.tabs.tabs if tab.tab_name == name)

    def step():
        app.update([])
        app.update([])
        return page.shelf.shelf.lit, tab.icon_lift

    lit, lift = step()
    assert set(lit) == {3, 5} and lift == 1
    frame = pyxel.Image(480, 360)
    app.draw(frame)
    shelf = page.shelf.shelf
    ox, oy = shelf.screen_origin

    def face(index):
        x, y, _, _ = shelf.cell_rect(index)
        return frame.pget(ox + x + 1, oy + y + 2)

    # The sound open for editing keeps its own mark.
    assert face(3) == (THEME.ink if name == "sound" else THEME.active)
    assert face(5) == THEME.active and face(4) == THEME.face
    # The tab hops on beats of four steps, not on every note.
    seconds = 0.27
    assert step()[1] == 0
    seconds = 1.01
    assert step()[1] == 1

    app.switch("image")
    app.update([])
    assert not any(tab.icon_lift for tab in app.top_bar.tabs.tabs)
    app.switch(name)
    lit, lift = step()
    assert not lit and not lift


@pytest.mark.parametrize("name", ["image", "tilemap", "sound", "music"])
def test_bank_menu_cut_twice_keeps_the_first_cut_and_undo_restores_the_mark(app, name):
    app.new_project()
    pyxel.images[0].pset(1, 1, 9)
    pyxel.tilemaps[0].pset(1, 1, (4, 5))
    pyxel.sounds[0].set("c2d2", "t", "64", "f", 12)
    pyxel.musics[0].set([0, 0], [], [], [], [9])
    app.switch(name)
    page = app.screens[name]
    app.update([])
    if name == "music":
        part = page.lanes[0]
        part.caret = 1
    elif name == "sound":
        part = page.rows["volume"]
        part.caret = 1
    else:
        part = page.view
    mark = (1, 1, 1, 1) if part is getattr(page, "view", None) else (0, 1)
    part.selection = mark

    def data():
        if name in ("image", "tilemap"):
            return page.resource.pget(1, 1)
        return page.bank_data()

    def menu():
        tap(app, page.bank_button)
        return app._state().layers[-1].popup

    original = data()
    items = menu().items
    target = f"{page.bank_name} {page.index.value}"
    assert [item.text for item in items] == [
        f"COPY {target}",
        f"CUT {target}",
        f"PASTE TO {target}",
    ]
    assert not items[-1].enabled
    tap(app, items[1])
    assert "CUT " in app._state().message_text and original != data()
    tap(app, menu().items[1])
    assert "NOTHING TO CUT" in app._state().message_text
    app.step_history(False)
    assert original == data() and part.selection == mark and not app.dirty
    if name == "sound":
        assert part.caret == 1
    page.index.value = 1
    before = data()
    tap(app, menu().items[2])
    assert data() == original and app.dirty
    app.step_history(False)
    assert data() == before and not app.dirty


def test_sound_bank_menu_includes_pending_note_and_ignores_playback_only_audio(app):
    app.new_project()
    app.switch("sound")
    app.update([])
    sound = app.screens["sound"]
    roll = sound.roll
    point(app, roll, "down", 3, sound.roll_view.scroll_y + 12)
    note = roll.preview[1]
    tap(app, sound.bank_button, contact=2)
    tap(app, app._state().layers[-1].popup.items[0], contact=2)
    point(app, roll, "up", 3, sound.roll_view.scroll_y + 12)
    assert list(sound.sound().notes) == [note]
    sound.index.value = 1
    sound.sound().mml("T120 C4 D4")
    duration = sound.sound().total_sec()
    sound.edit_bank("paste")
    assert not sound.sound().notes and sound.sound().total_sec() == duration
    sound.edit_bank("cut")
    sound.index.value = 2
    sound.edit_bank("paste")
    assert list(sound.sound().notes) == [note]


def test_touch_range_on_subpixel_clips(app):
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "5", "n", 1)
    pyxel.musics[0].set([0] * 8)
    app.switch("music")
    page = app.screens["music"]
    page.zoom.value = "1/2X"
    app.update([])
    for kind in ("down", "up"):
        point(app, page.lanes[0], kind, 1, 5)
    tap(app, page.extend)
    tap(app, page.previous)
    tap(app, page.previous)
    assert page.selected() == (0, (5, 7))
    tap(app, page.repeat)
    assert page.selected() == (0, (8, 10)) and len(page.clips(0)) == 11


def test_sound_touch_hand_and_rest_leave_attributes_in_place(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 80, "ts", "64", "f", 15)
    app.switch("sound")
    app.update([])
    sound = app.screens["sound"]
    sound.roll.tool = "hand"
    view = sound.roll_view
    for kind, x in (("down", 150), ("move", 70), ("up", 70)):
        point(app, view.viewport, kind, x, 30)
    assert view.scroll_x > 0 and not app.dirty
    sound.roll.tool = "pencil"
    sound.roll.selection = (30, 30)
    tap(app, sound.rest)
    assert sound.sound().notes[30] == -1 and len(sound.sound().notes) == 80
    assert list(sound.sound().tones) == [0, 1]
    app.step_history(False)
    assert sound.sound().notes[30] == 24 and not app.dirty


def test_palette_clipboard_and_before_preserve_black_and_history(app):
    app.switch("palette")
    page = app.screens["palette"]
    page.set_rgb(0)
    page.copy()
    page.select(6)
    previous = page.rgb()
    page.paste.activate()
    page.show_before(True)
    assert pyxel.colors[ART + 6] == page.originals[6]
    app.switch("sound")
    assert pyxel.colors[ART + 6] == 0
    app.switch("palette")
    app.top_bar.undo.activate()
    assert page.rgb() == previous


def test_temporary_flags_alone_require_a_choice_to_end_the_session(app, monkeypatch):
    exits = []
    monkeypatch.setattr(pyxel, "quit", lambda: exits.append(True))
    app.new_project()
    app.switch("tilemap")
    marks = pyxel.Image(1, 1)
    marks.pset(0, 0, 1)
    app.screens["tilemap"].flags.write((0, 0, 1, 1), marks)
    assert not app.dirty
    app.update([raw_event("close_request")])
    assert app._state().focus is app.changes_dialog.cancel_button
    app.changes_dialog.cancel_button.activate()
    assert not exits
    app.update([raw_event("close_request")])
    app.changes_dialog.ok_button.activate()
    assert exits == [True]


def test_note_edits_preserve_repeating_styles_and_update_music_duration(app):
    page, music = app.screens["sound"], app.screens["music"]
    app.switch("sound")
    page.index.value = 0
    sound = page.sound()
    sound.set("c2d2e2f2", "t", "76", "n", 30)
    music.music().set([0], [], [], [], [7])
    page.roll.dispatch("write", 1, [40])
    assert list(sound.notes) == [24, 40, 28, 29]
    assert list(sound.tones) == [0] and list(sound.volumes) == [7, 6]
    page.speed.value = 60
    page.speed.dispatch("commit", 60)
    assert music.length.text == "0:02"
    page.roll.selection = (0, 1)
    page.edit_steps("cut")
    assert list(sound.notes) == [28, 29]
    app.top_bar.undo.activate()
    assert list(sound.notes) == [24, 40, 28, 29]
    app.top_bar.undo.activate()
    assert sound.speed == 30 and music.length.text == "0:01"


def test_cutting_a_whole_sound_leaves_a_reusable_slot_and_preserves_speed_on_paste(app):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.sound().set("c2", "s", "7", "n", 15)
    original = sound.bank_data()
    key(app, pyxel.KEY_X, control=True, shift=True)
    assert app.screens["music"].can_write(0)
    sound.index.value = 1
    key(app, pyxel.KEY_V, control=True, shift=True)
    assert sound.bank_data() == original
    app.step_history(False)
    app.step_history(False)
    assert sound.index.value == 0 and sound.bank_data() == original


@pytest.mark.parametrize(
    "position,replace,speed",
    [(0, True, 15), (1, True, 12), (0, False, 15), (1, False, 15)],
)
def test_new_sound_follows_the_timing_of_its_clip(app, position, replace, speed):
    app.new_project()
    pyxel.sounds[0].set("c2", "s", "7", "n", 15)
    pyxel.sounds[1].set("d2", "s", "7", "n", 12)
    pyxel.musics[0].set([0, 1])
    app.switch("music")
    music = app.screens["music"]
    if replace:
        music.lanes[0].selection = (position, position)
    else:
        music.lanes[0].caret = position
    music.new_sound()
    assert app.screens["sound"].sound().speed == speed
    app.go_back()
    assert not app.dirty and music.bank_data()[0] == (0, 1)


def test_undo_sound_timing_stops_the_song_on_both_history_directions(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 8, "s", "7", "n", 15)
    pyxel.sounds[1].set("e2" * 8, "p", "6", "n", 15)
    pyxel.musics[0].set([0, 1], [1] * 4)
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (0, 0)
    music.open_selected()
    sound.speed.value = 30
    sound.speed.dispatch("commit", 30)
    app.go_back()
    music.lanes[0].selection = (1, 1)
    for redo, time in [(False, 120), (True, 240)]:
        music.act("playcur")
        assert music.playing
        app.step_history(redo)
        assert not music.playing and music.lanes[0].times[1] == time


def test_music_replace_paste_and_undo_preserve_unshown_channels(app):
    page = app.screens["music"]
    page.music().set([1, 2, 3], [], [], [], [6, 7])
    app.switch("music")
    page.lanes[0].selection = (0, 1)
    page.edit_clips("copy")
    page.shelf.shelf.activate(8)
    assert list(page.music().seqs[0]) == [8, 3]
    page.paste.activate()
    assert list(page.music().seqs[0]) == [8, 1, 2, 3]
    app.top_bar.undo.activate()
    assert [list(seq) for seq in page.music().seqs] == [[8, 3], [], [], [], [6, 7]]


def test_the_first_key_on_the_shelf_chooses_a_sound_before_using_it(app):
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "5", "n", 30)
    music, sound = app.screens["music"], app.screens["sound"]
    app.switch("music")
    app.update([])
    shelf = music.shelf.shelf
    app._state().set_focus(shelf)
    app._state().keyboard = True
    key(app, pyxel.KEY_RETURN)
    assert app.current == "music" and shelf.selected == 0
    assert not any(music.music().seqs)
    key(app, pyxel.KEY_RETURN)
    assert list(music.music().seqs[0]) == [0]

    app.switch("sound")
    sound.index.value = 40
    app.update([])
    app._state().set_focus(sound.shelf.shelf)
    app._state().keyboard = True
    key(app, pyxel.KEY_DOWN)
    assert sound.shelf.shelf.selected == 40 and sound.index.value == 40


def test_clipboard_messages_name_one_clip_or_a_range(app):
    app.new_project()
    pyxel.musics[0].set([0, 1, 2])
    app.switch("music")
    music = app.screens["music"]
    app.update([])
    for selection, text in (((1, 1), "CH0 CLIP 1"), ((0, 1), "CH0 CLIPS 0-1")):
        music.lanes[0].selection = selection
        key(app, pyxel.KEY_C, control=True)
        assert app.status_text() == f"COPIED {text}"


def test_repeat_dragged_range_keeps_tail_clipboard_and_other_channels(app):
    app.new_project()
    for i in range(4):
        pyxel.sounds[i].set("c2", "t", "5", "n", 30)
    pyxel.musics[0].set([0, 1, 2, 3], [], [], [], [7])
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "4X"
    app.update([])
    lane = music.lanes[0]
    point(app, lane, "down", 4, 4)
    point(app, lane, "up", 4, 4)
    music.edit_clips("copy")
    point(app, lane, "down", 20, 4)
    point(app, lane, "move", 12, 4)
    point(app, lane, "up", 12, 4)
    assert music.selected() == (0, (1, 2)) and lane.caret == 2
    assert not music.source.enabled and not music.create.enabled
    assert "SELECT ONE CLIP" in music.create.disabled_hint
    music.extend.value = True
    assert "EXTEND THE SELECTION" in lane.hint_at(12, 4)
    music.extend.value = False
    assert "DOUBLE-CLICK TO OPEN" in lane.hint_at(12, 4)
    music.repeat.activate()
    assert music.bank_data() == ((0, 1, 2, 1, 2, 3), (), (), (), (7,))
    assert music.selected() == (0, (3, 4))
    app.step_history(False)
    assert music.bank_data()[0] == (0, 1, 2, 3) and not app.dirty
    assert lane.selection == (1, 2) and lane.caret == 2
    app.step_history(True)
    music.insert_before()
    music.paste.activate()
    assert music.bank_data()[0] == (0, 1, 2, 0, 1, 2, 3)
    app.update([raw_event("key_down", key=pyxel.KEY_DELETE)])
    assert music.bank_data()[0] == (0, 1, 2, 0, 2, 3)
    app.step_history(False)
    assert lane.caret == 4 and lane.selection is None
    music.move_mark(pyxel.KEY_RIGHT, False)
    assert lane.selection == (4, 4)


def test_pan_and_cancel_keep_the_target_but_drag_from_selected_extends(app):
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "5", "n", 30)
    pyxel.musics[0].set([0] * 96, [0] * 96)
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "4X"
    app.update([])
    first, second = music.lanes[:2]
    point(app, first, "down", 12, 4)
    point(app, first, "up", 12, 4)
    point(app, first, "down", 12, 4)
    point(app, first, "move", 36, 4)
    point(app, first, "up", 36, 4)
    assert music.selected() == (0, (1, 4))
    origin = second.screen_origin
    point(app, second, "down", 110, 4)
    point(app, second, "move", 35, 4)
    point(app, second, "up", 110, 4)
    assert second.screen_origin[0] < origin[0]
    point(app, second, "down", 150, 4)
    point(app, second, "cancel", 150, 4)
    assert music.selected() == (0, (1, 4)) and not app.dirty


@pytest.mark.parametrize(
    ("action", "expected"),
    [("repeat", (0, 1, 2, 1, 2, 3)), ("trash", (0, 3)), ("before", (0, 1, 2, 3))],
)
def test_second_touch_acts_on_the_highlighted_range(app, action, expected):
    app.new_project()
    for i in range(4):
        pyxel.sounds[i].set("c2", "t", "5", "n", 30)
    pyxel.musics[0].set([0, 1, 2, 3])
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "4X"
    app.update([])
    lane = music.lanes[0]
    point(app, lane, "down", 12, 4)
    point(app, lane, "up", 12, 4)
    point(app, lane, "down", 12, 4)
    point(app, lane, "move", 20, 4)
    button = getattr(music, action)
    point(app, button, "down", 5, 5, contact=2)
    point(app, button, "up", 5, 5, contact=2)
    point(app, lane, "up", 20, 4)
    assert music.bank_data()[0] == expected
    if action == "before":
        assert lane.selection is None and lane.caret == 1


def test_tapping_blank_steps_appends_but_the_last_note_can_still_be_replaced(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 32, "t", "5", "n", 15)
    app.switch("sound")
    sound = app.screens["sound"]
    roll = sound.roll
    roll.tool = "select"
    app.update([])
    area = sound.roll_view.viewport
    x, y = area.screen_origin
    app.update([raw_event("pointer_move", x + 36 * roll.pitch, y + 5)])
    assert roll.hover[0] == 32 and "APPEND AT STEP 32" in app.status_text()
    for step, mark, expected in ((36, None, [24] * 32), (31, (31, 31), [24] * 31)):
        for kind in ("down", "up"):
            point(app, area, kind, step * roll.pitch + 2, 5)
        assert roll.selection == mark and roll.caret == 32
        tap(app, sound.rest)
        assert list(sound.sound().notes) == [*expected, -1]
        key(app, pyxel.KEY_Z, control=True)
        assert list(sound.sound().notes) == [24] * 32 and not app.dirty


@pytest.mark.parametrize("meter", ["3/4", "6/8"])
def test_music_selection_insertion_and_playback_share_fractional_times(app, meter):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2", "t", "5", "n", 50)
    pyxel.musics[0].set([0] * 32, [0])
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "8X"
    music.meter.value = meter
    music.grid_speed.value = 30
    app.update([])
    lane = music.lanes[0]

    def tap_time(row, seconds):
        x = round(row.pitch * seconds) + 1
        for kind in ("down", "up"):
            point(app, row, kind, x, 5)

    tap_time(lane, 1.25)
    assert "AT 0:01.25" in music.status()
    assert "FROM 0:01.25" in music.playback_hint()
    tap_time(music.lanes[1], 1.75)
    assert "CH1 INSERT AT 0:01.75" in music.status()
    assert music._playback_start() == 210

    tap_time(lane, 0.5)
    for action in (pyxel.KEY_ESCAPE, pyxel.KEY_INSERT, None):
        key(app, pyxel.KEY_END)
        assert music.lanes_view.scroll_x > 0
        key(app, pyxel.KEY_A, control=True)
        if action is None:
            tap(app, music.before)
        else:
            key(app, action)
        assert lane.selection is None and lane.caret == 0
        assert music.lanes_view.scroll_x == 0 and not app.dirty


@pytest.mark.parametrize("bank", [False, True])
def test_music_paste_asks_before_using_changed_sound_numbers(app, bank):
    app.new_project()
    pyxel.sounds[1].set("c2d2", "t", "5", "n", 30)
    pyxel.musics[0].set([1, 1])
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_A, control=True)
    key(app, pyxel.KEY_C, control=True, shift=bank)
    app.new_project()
    app.switch("music")
    app.update([])
    music = app.screens["music"]
    key(app, pyxel.KEY_V, control=True, shift=bank)
    assert app._state().modal and not app.dirty
    key(app, pyxel.KEY_ESCAPE)
    assert not music.clips(0) and not music.can_undo
    pyxel.sounds[1].set("e2", "t", "5", "n", 30)
    key(app, pyxel.KEY_V, control=True, shift=bank)
    app._state().modal.accept()
    assert music.bank_data()[0] == (1, 1)
    key(app, pyxel.KEY_Z, control=True)
    assert not music.clips(0) and not app.dirty
    pyxel.sounds[1].set("c2d2", "t", "5", "n", 30)
    key(app, pyxel.KEY_V, control=True, shift=bank)
    assert not app._state().modal and music.bank_data()[0] == (1, 1)


def test_separating_songs_copies_each_shared_sound_once_and_is_atomic(app):
    app.new_project()
    for i in range(3):
        pyxel.sounds[i].set("c2d2", "t", "64", "f", 120 + i)
    pyxel.musics[0].set([0, 1])
    pyxel.musics[1].set([0, 2, 0], [1, 0], [], [], [1])
    app.switch("music")
    music = app.screens["music"]
    music.index.value = 1
    app.update([])
    music.lanes[0].selection = (2, 2)
    original = music.bank_data()
    tap(app, music.bank_button)
    item = app._state().layers[-1].popup.items[-1]
    assert item.text == "SEPARATE SOUNDS"
    tap(app, item)
    separate = ((3, 2, 3), (4, 3), (), (), (4,))
    assert music.bank_data() == separate
    assert music.selected() == (0, (2, 2))
    assert pyxel.sounds[3].speed == 120 and pyxel.sounds[4].volumes[:] == [6, 4]
    assert pyxel.musics[0].seqs[0][:] == [0, 1]
    assert not music.shared_sounds()
    app.step_history(False)
    assert music.bank_data() == original and not app.dirty
    assert not pyxel.sounds[3].notes and not pyxel.sounds[4].notes
    app.step_history(True)
    assert music.bank_data() == separate and app.dirty
    app.step_history(False)
    for i in range(4, len(pyxel.sounds)):
        pyxel.sounds[i].notes[:] = [12]
    music.edit_bank("separate")
    assert music.bank_data() == original and not pyxel.sounds[3].notes
    assert not app.dirty and music.can_redo


def test_single_clip_can_keep_the_game_sound_and_edit_its_own_speed(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 125, "t", "5", "n", 120)
    pyxel.musics[0].set([0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (0, 0)
    music.open_selected()
    app.update([])
    assert sound.copy_button.visible and sound.copy_button.enabled
    controls = sound.entry_mode, sound.copy_button, sound.song_button
    positions = [w.screen_rect for w in controls]
    tap(app, sound.copy_button)
    assert music.pending and not sound.copy_button.enabled
    assert all(w.shown for w in controls)
    assert [w.screen_rect for w in controls] == positions
    field = sound.speed
    assert field.value == 120
    x, y, w, h = field.screen_rect
    app.update(
        [
            raw_event(
                "pointer_" + kind, x + w - 2, y + h - 3, button=pyxel.MOUSE_BUTTON_LEFT
            )
            for kind in ("down", "up")
        ]
    )
    assert pyxel.sounds[1].speed == 119 and not music.pending
    assert pyxel.sounds[0].speed == 120 and music.bank_data()[0] == (1,)
    assert sound.theme.text_width(sound.length.text) <= sound.length.width


def test_long_shared_sound_keeps_the_transport_and_escape_returns_in_stages(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 4097, "t", "5", "n", 41)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    app.update([])
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    assert sound.copy_button.visible
    assert sound.transport.screen_rect == music.transport.screen_rect
    assert sound.theme.text_width(sound.length.text) <= sound.length.width
    for part in sound.fields.values():
        part.selection = (0, 0)
        key(app, pyxel.KEY_ESCAPE, repeats=2)
        assert app.current == "sound" and part.selection is None and part.caret == 0
    key(app, pyxel.KEY_ESCAPE)
    assert app.current == "music" and music.selected() == (0, (1, 1))
    assert not app.dirty


def test_clip_buttons_reach_every_subpixel_sound_without_stretching_time(app):
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "5", "n", 1)
    pyxel.musics[0].set([0] * 8)
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "1/2X"
    app.update([])
    lane = music.lanes[0]
    assert lane.edges[-1] == 1 and lane.time_at(8) == pytest.approx(8)
    assert "8 MS" in lane.hint_at(1, 5)
    assert music.length.text == "67 MS"
    point(app, lane, "down", 1, 5)
    point(app, lane, "up", 1, 5)
    assert music.selected() == (0, (7, 7))
    assert "AT 58 MS" in music.status()
    assert "USE < >" in music.status()
    for button, steps in (
        (music.previous, range(6, -1, -1)),
        (music.next, range(1, 8)),
    ):
        for i in steps:
            button.activate()
            app.update([])
            assert music.selected() == (0, (i, i))
            assert lane.focus_rect()[2] == 1
    assert not app.dirty


@pytest.mark.parametrize("route", ["open", "copy", "open_then_copy"])
def test_first_clip_opens_on_the_pitches_played_by_the_keyboard(app, route):
    app.new_project()
    pyxel.sounds[0].set("c1d1e1f1g1a1b1c2", "t", "5", "n", 15)
    pyxel.musics[0].set([0, 0])
    sound = app.screens["sound"]
    sound.refresh_bank()
    app.screens["music"].refresh_bank()
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_HOME)
    if route == "open_then_copy":
        app.update(
            [
                raw_event(event, key=pyxel.KEY_RETURN, shift=shift)
                for shift in (False, True)
                for event in ("key_down", "key_up")
            ]
        )
    else:
        key(app, pyxel.KEY_RETURN, shift=route == "copy")
    assert app.current == "sound" and sound.index.value == int(route != "open")
    assert sound.first_octave == 1
    assert sound.roll_view.scroll_y == sound.keys.scroll_y == 24 * sound.roll.row
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    assert sound.held_note() == 12
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])


@pytest.mark.parametrize("command", ["play", "song", "copy"])
def test_sound_commands_use_the_notes_still_under_the_pointer(app, command):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "5", "n", 30)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RETURN)
    sound = app.screens["sound"]
    sound.entry_mode.value = "INSERT"
    view = sound.roll_view.viewport
    for kind, step in (("down", 1), ("move", 5)):
        point(app, view, kind, step * sound.roll.pitch + 2, 20)
    if command == "play":
        key(app, pyxel.KEY_SPACE)
    else:
        key(app, pyxel.KEY_RETURN, control=command == "song", shift=command == "copy")
    assert len(pyxel.sounds[0].notes) == 6
    point(app, view, "up", 5 * sound.roll.pitch + 2, 20)
    if command == "copy":
        assert sound.index.value != 0
        assert list(sound.sound().notes) == list(pyxel.sounds[0].notes)
    else:
        assert sound.playing and sound.in_song == (command == "song")
        assert pyxel.play_pos(3) is None


def test_edit_copy_inside_sound_keeps_step_and_returns_to_the_same_clip(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2", "t", "5", "n", 15)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (1, 1)
    for commit in (False, True):
        music.open_selected()
        app.update([])
        assert sound.copy_button.visible
        sound.roll.caret = 2
        sound.copy_button.activate()
        app.update([])
        assert sound.song == (0, 0, 1, 1) and not sound.copy_button.enabled
        assert sound.roll.caret == 2 and sound.song_button.visible
        if commit:
            sound.write(2, [29])
        app.go_back()
        assert app.current == "music" and music.selected() == (0, (1, 1))
        assert list(pyxel.sounds[0].notes) == [24, 26, 28]
        assert app.dirty == commit
        if not commit:
            assert music.bank_data()[0] == (0, 0) and not pyxel.sounds[1].notes
    assert music.bank_data()[0] == (0, 1) and pyxel.sounds[1].notes[2] == 29
    app.step_history(False)
    app.step_history(False)
    assert music.bank_data()[0] == (0, 0) and not app.dirty


def test_shared_edit_scope_does_not_require_a_known_start_time(app):
    app.new_project()
    pyxel.sounds[0].mml("[C]0")
    pyxel.sounds[1].set("c2", "t", "5", "n", 15)
    pyxel.musics[0].set([0, 1, 1])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    app.update([])
    assert sound.copy_button.visible and sound.shelf.caption.text == "EDITING 2 CLIPS"


def test_music_and_sound_navigate_long_parts_without_losing_the_position(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 96, "t", "5", "n", 15)
    pyxel.musics[0].set([0, 0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.meter.value = "4/4"
    music.zoom.value = "8X"
    app.update([])
    lane = music.lanes[0]

    def press(key, shift=False):
        app.update(
            [raw_event("key_down", key=key, shift=shift), raw_event("key_up", key=key)]
        )
        app.update([])

    view = music.lanes_view
    assert lane.edges[1] > view.view_width
    press(pyxel.KEY_END)
    press(pyxel.KEY_HOME)
    assert view.scroll_x == 0
    press(pyxel.KEY_END, shift=True)
    assert lane.selection == (0, 2)
    assert view.scroll_x + view.view_width >= lane.edges[-1] + 1
    press(pyxel.KEY_END)
    press(pyxel.KEY_HOME, shift=True)
    assert lane.selection == (0, 2) and view.scroll_x == 0
    press(pyxel.KEY_END)
    assert lane.caret == 3 and lane.selection is None
    press(pyxel.KEY_LEFT)
    press(pyxel.KEY_RETURN)
    press(pyxel.KEY_END)
    assert sound.roll.caret == 96 and sound.roll_view.scroll_x > 0
    assert "EDITING 3 CLIPS" in sound.shelf.caption.text
    scroll = sound.roll_view.scroll_x
    sound.copy_button.activate()
    app.update([])
    assert sound.roll.caret == 96 and sound.roll_view.scroll_x == scroll
    assert "EDITING 1 CLIP" in sound.shelf.caption.text
    press(pyxel.KEY_HOME, shift=True)
    assert sound.roll.selection == (0, 95) and sound.roll_view.scroll_x == 0
    app.go_back()
    assert music.selected() == (0, (2, 2)) and not app.dirty
    press(pyxel.KEY_HOME)
    empty = music.lanes[1]
    point(app, empty, "down", 8, 5)
    point(app, empty, "up", 8, 5)
    assert empty.gap and music.previous.enabled
    music.previous.activate()
    assert not empty.gap and music._target() == (1, 0, 0)


def walk(widget):
    yield widget
    for child in widget.children:
        yield from walk(child)


def test_four_music_lanes_and_their_labels_have_one_height(app):
    app.new_project()
    app.switch("music")
    app.update([])
    music = app.screens["music"]
    assert len(music.lanes) == 4
    for folded in (False, True):
        music.shelf.folded = folded
        app.update([])
        assert len({lane.height for lane in music.lanes}) == 1
        for lane, label in zip(music.lanes, music.channels):
            assert (lane.y, lane.height) == (label.y, label.height)


@pytest.mark.parametrize("name", ["image", "tilemap", "sound", "music"])
@pytest.mark.parametrize("device", ["mouse", "touch"])
def test_an_empty_view_shows_a_card_until_the_pointer_or_content_arrives(
    app, name, device
):
    app.new_project()
    app.switch(name)
    app.update([])
    screen = app.screens[name]
    view = next(w for w in walk(screen) if getattr(w, "placeholder", None))
    x, y, w, h = view.viewport.screen_rect
    center = x + w // 2, y + h // 2
    outside = x + w // 2, app.height - 4

    def picture():
        frame = pyxel.Image(app.width, app.height)
        app.draw(frame)
        return bytes(frame.data_ptr())

    def event(kind, at):
        app.update([raw_event("pointer_" + kind, *at, device=device)])

    placeholder, view.placeholder = view.placeholder, None
    bare = picture()
    view.placeholder = placeholder
    assert picture() != bare
    if device == "mouse":
        event("move", center)
    else:
        event("down", center)
    covered = picture()
    view.placeholder = None
    assert picture() == covered
    view.placeholder = placeholder
    if device == "touch":
        event("cancel", center)
    else:
        event("move", outside)
    assert picture() == picture() != bare

    if name == "image":
        pyxel.images[0].pset(255, 255, 1)
    elif name == "tilemap":
        pyxel.tilemaps[0].pset(255, 255, (0, 1))
    elif name == "sound":
        pyxel.sounds[0].notes[:] = [24]
    else:
        pyxel.musics[0].set([], [0])
    assert view.placeholder() is None


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_the_card_leaves_a_selection_in_an_empty_bank_visible(app, name):
    app.new_project()
    app.switch(name)
    screen = app.screens[name]
    view = next(w for w in walk(screen) if getattr(w, "placeholder", None))
    assert view.placeholder()
    screen.view.selection = (15, 15, 2, 2)
    assert view.placeholder() is None
    screen.view.selection = None
    assert view.placeholder()


def test_the_card_hides_behind_a_dialog_but_not_a_menu(app):
    app.new_project()
    app.switch("image")
    app.update([])
    screen = app.screens["image"]
    view = next(w for w in walk(screen) if getattr(w, "placeholder", None))

    def picture():
        frame = pyxel.Image(app.width, app.height)
        app.draw(frame)
        return bytes(frame.data_ptr())

    def shows_card():
        shown = picture()
        placeholder, view.placeholder = view.placeholder, None
        bare = picture()
        view.placeholder = placeholder
        return shown != bare

    for popup, shown in (
        (Menu([("a", "A")]), True),
        (Dialog("A", Label("B")), False),
    ):
        assert shows_card()
        popup.open(app)
        popup.visible = False  # Look at what is under it
        assert shows_card() == shown
        popup.close()
    assert shows_card()


def test_the_card_asks_for_a_tile_until_one_can_be_seen(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    app.update([])
    view = next(w for w in walk(page) if getattr(w, "placeholder", None))
    assert view.placeholder()[1] == "PICK A TILE FIRST"
    pyxel.images[0].pset(9, 1, 7)
    app.switch("image")
    app.switch("tilemap")
    app.update([])
    page.choose_stamp((1, 0, 1, 1))
    assert view.placeholder()[1] == "PLACE TILES HERE"
    page.choose_stamp((2, 0, 1, 1))
    assert view.placeholder()[1] == "PICK A TILE FIRST"


@pytest.mark.parametrize("name", ["image", "tilemap", "sound", "music"])
def test_two_fingers_scroll_a_canvas_without_editing_it(app, name):
    app.new_project()
    pyxel.sounds[0].set("c2" * 100, "t", "5", "n", 30)
    pyxel.musics[0].set([0] * 8)
    app.switch(name)
    app.update([])
    page = app.screens[name]
    if name in ("image", "tilemap"):
        canvas, view = page.view, page.view.view
        canvas.zoom = 8 if name == "image" else 2
    elif name == "sound":
        canvas, view = page.roll, page.roll_view
    else:
        canvas, view = page.lanes[0], page.lanes_view
        page.zoom.value = "4X"
        canvas.selection = (0, 0)
    app.update([])
    view.scroll_to(0, view.scroll_y)
    app.update([])
    before = view.scroll_x, canvas.selection
    ox, oy = view.viewport.screen_rect[:2]

    def both(kind, dx):
        app.update(
            [
                raw_event(
                    "pointer_" + kind,
                    ox + x + dx,
                    oy + 20,
                    pointer_id=("touch", x),
                    device="touch",
                    button=pyxel.MOUSE_BUTTON_LEFT,
                )
                for x in (60, 140)
            ]
        )

    both("down", 0)
    both("move", -40)
    both("up", -40)
    # A tilemap scrolls by whole cells.
    assert abs(view.scroll_x - before[0] - 40) <= view.unit[0] / 2
    assert canvas.selection == before[1]
    assert not app.dirty and not page.can_undo


def test_the_card_never_covers_flags_on_an_empty_map(app):
    app.new_project()
    app.switch("tilemap")
    screen = app.screens["tilemap"]
    view = next(w for w in walk(screen) if getattr(w, "placeholder", None))
    assert view.placeholder()
    screen.flags.visible = True
    assert view.placeholder() is None


@pytest.mark.parametrize(
    "size, shown", [((4, 2), False), ((10, 7), True), ((40, 20), True)]
)
def test_the_card_points_inside_a_small_image(app, size, shown):
    app.new_project()
    pyxel.images[0] = pyxel.Image(*size)
    app.switch("tilemap")
    app.switch("image")
    app.update([])
    screen = app.screens["image"]
    view = next(w for w in walk(screen) if getattr(w, "placeholder", None))

    def picture():
        frame = pyxel.Image(app.width, app.height)
        app.draw(frame)
        return frame

    card = picture()
    view.placeholder = None
    bare = picture()
    x, y = screen.view.screen_origin
    w, h = (n * screen.view.unit for n in size)
    changed = {
        (i, j)
        for i in range(app.width)
        for j in range(app.height)
        if card.pget(i, j) != bare.pget(i, j)
    }
    assert bool(changed) == shown
    assert all(x <= i < x + w and y <= j < y + h for i, j in changed)


def test_music_full_height_guides_line_up_with_numbered_bars(app):
    app.new_project()
    app.switch("music")
    music = app.screens["music"]
    ruler = next(widget for widget in walk(music) if isinstance(widget, Ruler))
    # Bars last two seconds. Phrases of 8, 4, 2 and 1 bars all take 64 pixels.
    # The guides without a meter share that spacing with the time labels.
    interval = 64
    for meter, zoom in product(("4/4", "TIME"), ("1/2X", "1X", "2X", "4X")):
        music.meter.value = meter
        music.zoom.value = zoom
        app.update([])
        frame = pyxel.Image(app.width, app.height)
        app.draw(frame)
        lane = music.lanes[0]
        x, y = lane.screen_origin
        middle = y + lane.height // 2
        ruler_top = ruler.screen_origin[1]
        for offset in range(1, 400):
            guide = offset % interval == 0
            ink = app.theme.muted if meter == "TIME" else app.theme.secondary
            assert frame.pget(x + 1 + offset, middle) == (
                ink if guide else app.theme.face
            )
            tick = frame.pget(x + 1 + offset, ruler_top) == app.theme.muted
            assert tick == guide


def test_resource_drop_stages_then_imports_and_undoes_as_one_change(app, tmp_path):
    page = app.screens["import"]
    path = tmp_path / "copy.pyxres"
    pyxel.save(str(path))
    bad = tmp_path / "broken.pyxres"
    bad.write_bytes(b"broken")
    img = pyxel.images[0]
    img.pset(3, 3, 15)
    prior = bytes(img.data_ptr())
    colors = list(pyxel.colors)
    path.with_suffix(".pyxpal").write_text("abcdef\n")
    n = len(page.sources)
    app.update([raw_event("file_drop", data=(str(path), str(bad)))])
    assert app.current == "image" and len(page.sources) == n
    dialog = app._state().modal
    assert dialog.panel.title == "IMPORT FAILED"
    dialog.ok_button.activate()
    app.update([raw_event("file_drop", data=(str(path),))])
    assert app.current == "import" and len(page.sources) == n + 1
    assert bytes(pyxel.images[0].data_ptr()) == prior and list(pyxel.colors) == colors
    source = page.sources[page.current]
    for i, item in enumerate(source["items"]):
        page.checked[page.current, i] = item["kind"] == "IMAGE" and item["index"] == 0
        if page.checked[page.current, i]:
            page.destinations[page.current, i] = 0
    page.show_targets()
    page.ok.activate()
    assert bytes(pyxel.images[0].data_ptr()) == prior
    app._state().modal.ok_button.activate()
    assert app.current == "image" and bytes(pyxel.images[0].data_ptr()) != prior
    app.switch("import")
    app.top_bar.undo.activate()
    assert bytes(pyxel.images[0].data_ptr()) == prior and list(pyxel.colors) == colors


def test_import_preserves_authored_dimensions_references_and_blank_referenced_slots(
    app, tmp_path
):
    pyxel.images[:] = [pyxel.Image(1, 1), pyxel.Image(256, 256)]
    pyxel.tilemaps[:] = [pyxel.Tilemap(3, 5, 1)]
    pyxel.musics[0].set([63])
    pyxel.sounds[63] = pyxel.Sound()
    path = tmp_path / "map.pyxres"
    pyxel.save(str(path))
    items = summarize(path)["items"]
    assert [
        (i["kind"], i["index"]) for i in items if i["kind"] in ("IMAGE", "TILEMAP")
    ] == [("IMAGE", 0), ("TILEMAP", 0)]
    assert 0 in occupied_slots("TILEMAP") and occupied_slots("IMAGE") == {0, 1}
    assert 63 in occupied_slots("SOUNDS")
    map_only = tmp_path / "map-only.pyxres"
    pyxel.save(
        str(map_only), exclude_images=True, exclude_sounds=True, exclude_musics=True
    )
    items = summarize(map_only)["items"]
    assert [(i["kind"], i["imgsrc"]) for i in items] == [("TILEMAP", 1)]


def test_import_thumbnails_distinguish_small_sprites_without_moving_them(app, tmp_path):
    app.new_project()
    for i, image in enumerate(pyxel.images):
        image.rect(80, 96, 8, 8, 8)
        image.pset(81 + i, 97, 7)
    path = tmp_path / "sprites.pyxres"
    pyxel.save(str(path))
    items = summarize(path)["items"]
    assert len({bytes(item["thumb"].data_ptr()) for item in items}) == 3
    for i, item in enumerate(items):
        assert item["data"].pget(81 + i, 97) == 7


def test_import_thumbnail_shows_art_in_the_last_source_pixel(app, tmp_path):
    image = pyxel.Image(257, 129)
    image.pset(256, 128, 14)
    pyxel.images[:] = [image]
    path = tmp_path / "art.pyxres"
    pyxel.save(
        str(path), exclude_tilemaps=True, exclude_sounds=True, exclude_musics=True
    )
    thumb = summarize(path)["items"][0]["thumb"]
    assert thumb.pget(0, 0) == 0 and thumb.pget(thumb.width - 1, thumb.height - 1) == 14


def test_variation_and_back_keep_the_original_and_undo_in_order(app, monkeypatch):
    app.new_project()
    music, sound = app.screens["music"], app.screens["sound"]
    pyxel.sounds[0].set("c2d2", "sp", "7", "n", 15)
    pyxel.musics[0].set([0, 0], [], [], [], [1])
    app.switch("music")
    music.lanes[0].selection = (1, 1)
    music.edit_copy()
    assert app.current == "sound" and sound.index.value == 2
    assert list(music.music().seqs[0]) == [0, 2]
    assert sound.sound().speed == 15 and list(sound.sound().tones) == [1, 2]
    calls = []
    monkeypatch.setattr(
        pyxel, "playm", lambda bank, **kw: calls.append((bank, kw["sec"]))
    )
    sound.act("song")
    assert calls == [(0, seek_seconds(30))]
    sound.write(0, [26])
    app.go_back()
    assert list(pyxel.sounds[0].notes) == [24, 26]
    assert list(pyxel.sounds[2].notes) == [26, 26]
    app.step_history(False)
    assert list(pyxel.sounds[2].notes) == [24, 26]
    app.step_history(False)
    assert list(music.music().seqs[0]) == [0, 0] and not pyxel.sounds[2].notes
    app.step_history(True)
    app.step_history(True)
    assert list(music.music().seqs[0]) == [0, 2]
    assert list(pyxel.sounds[2].notes) == [26, 26]


def test_music_grid_and_undo_while_editing_a_new_part(app):
    app.new_project()
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.meter.value = "6/8"
    assert "80 BPM" in music.grid_label.text
    music.meter.value = "3/4"
    assert "120 BPM" in music.grid_label.text
    music.meter.value = "6/8"
    music.grid_speed.value = 18
    app.update([])
    assert "66.7 BPM" in music.grid_label.text
    assert music.lanes[0].beats == (18 / 120, (6, 12))
    assert not app.dirty
    music.edit_copy()
    assert app.current == "sound" and sound.song_button.visible
    assert sound.sound().speed == 18
    assert all(part.groups == (6, 12) for part in sound.fields.values())
    app.step_history(False)
    assert app.current == "music" and not any(music.music().seqs)
    assert not sound.song_button.visible and sound.song is None
    assert not app.dirty
    app.step_history(True)
    assert not any(music.music().seqs) and not music.can_redo


def test_music_late_entry_keeps_one_time_for_navigation_play_and_undo(
    app, monkeypatch, tmp_path
):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "5", "n", 15)
    pyxel.musics[0].set([0], [0, 0, 0, 0])
    app.switch("music")
    music = app.screens["music"]
    music.meter.value = "3/4"
    music.zoom.value = "4X"
    app.update([])
    lane = music.lanes[0]
    point(app, lane, "down", 49, 6)
    point(app, lane, "up", 49, 6)
    assert lane.gap == 8 and lane.focus_rect()[0] == 49
    calls = []
    monkeypatch.setattr(pyxel, "playm", lambda bank, **kw: calls.append(kw["sec"]))
    music.act("playcur")
    assert calls == [seek_seconds(180)]
    music.act("stop")

    def press(key, **mods):
        app.update(
            [
                raw_event("key_down", key=key, **mods),
                raw_event("key_up", key=key, **mods),
            ]
        )

    press(pyxel.KEY_DOWN)
    assert music.selected() == (1, (3, 3))
    press(pyxel.KEY_LEFT, shift=True)
    assert music.selected() == (1, (2, 3))
    press(pyxel.KEY_A, control=True)
    assert music.selected() == (1, (0, 3))
    press(pyxel.KEY_BACKSPACE)
    assert not music.music().seqs[1]
    app.step_history(False)
    assert music.bank_data()[1] == (0, 0, 0, 0)
    point(app, lane, "down", 49, 6)
    point(app, lane, "up", 49, 6)
    press(pyxel.KEY_RETURN)
    assert app.current == "sound" and not app.dirty
    assert "CH1: C2" in app.screens["sound"].shelf.caption.text
    assert "EDIT TO KEEP CLIP" in app.screens["sound"].shelf.caption.text
    path = tmp_path / "draft.pyxres"
    app._save_to(path, None)
    assert "DRAFT CLIP NOT SAVED" in app.status_text()
    app.go_back()
    assert music.bank_data()[0] == (0,) and lane.gap == 8 and music.can_redo
    music.insert(0)
    assert music.bank_data()[0] == (0, 1, 0)
    assert list(pyxel.sounds[1].notes) == [-1] * 8
    app.step_history(False)
    assert not pyxel.sounds[1].notes and lane.gap == 8
    app.open_project(path)
    assert list(pyxel.musics[0].seqs[0]) == [0]


def test_linked_bank_hint_tracks_the_next_undo_and_redo(app):
    app.new_project()
    app.switch("tilemap")
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    tilemap.choose_stamp((1, 0, 1, 1))
    tilemap.open_source()
    app.update([])
    for bank in (0, 1):
        image.index.value = bank
        app.update([])
        tap(app, image.view.view.viewport)
    app.go_back()
    app.update([])
    assert "UNDO IMAGE 1" in app.top_bar.undo.hint
    tap(app, app.top_bar.undo)
    assert app.status_text() == "UNDO IMAGE 1"
    assert "UNDO IMAGE 0" in app.top_bar.undo.hint
    assert "REDO IMAGE 1" in app.top_bar.redo.hint


def test_undo_and_redo_open_the_place_that_shows_the_change(app):
    app.new_project()
    music, sound = app.screens["music"], app.screens["sound"]
    app.switch("music")
    music.insert(0)
    music.index.value = 3
    music.insert(1)
    app.switch("sound")
    sound.index.value = 40
    sound.write(0, [30])

    def step(redo=False):
        app.step_history(redo)
        return app.current, app.screens[app.current].index.value

    assert [step() for _ in range(3)] == [("sound", 40), ("music", 3), ("music", 0)]
    assert app.top_bar.back.text == "SOUND 40" and not app.dirty
    assert [step(True) for _ in range(3)] == [("music", 0), ("music", 3), ("sound", 40)]
    assert not app.back_stack

    app.switch("music")
    assert step() == ("sound", 40) and app.status_text() == "UNDO SOUND 40"
    key(app, pyxel.KEY_ESCAPE)
    assert app.current == "music" and music.index.value == 3

    # Return past the song that opened the clip to the one that changes.
    music.index.value = 0
    music.lanes[0].selection = (0, 0)
    music.open_selected()
    assert "MUSIC 0" in app.top_bar.back.text
    assert step() == ("music", 3) and not app.back_stack
    assert not any(music.music().seqs)


def test_undo_from_a_map_opens_an_image_the_map_does_not_show(app):
    app.new_project()
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    pyxel.tilemaps[1].imgsrc = 1
    app.switch("tilemap")
    tilemap.choose_stamp((1, 0, 1, 1))
    tilemap.open_source()
    app.update([])
    tap(app, image.view.view.viewport)
    app.go_back()
    app.step_history(False)
    app.step_history(True)
    assert app.current == "tilemap" and app.dirty
    tilemap.index.value = 1
    app.step_history(False)
    assert app.current == "image" and image.index.value == 0 and not app.dirty
    app.step_history(True)
    assert app.dirty
    app.go_back()
    assert app.current == "tilemap" and tilemap.index.value == 1
    assert "UNDO IMAGE 0" in app.top_bar.undo.hint


def test_use_tile_and_return_from_the_source_undo_in_drawing_order(app):
    app.new_project()
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    app.update([])
    assert not image.use_tile.enabled
    for kind in ("down", "up"):
        point(app, image.view, kind, 74, 10)
    assert image.stamp() == (1, 0, 1, 1)
    tap(app, image.use_tile)
    assert app.current == "tilemap" and not app.back_stack
    assert tilemap.stamp == (1, 0, 1, 1) and tilemap.view.tool == "pencil"
    tap(app, tilemap.view)
    assert tilemap.resource.pget(0, 0) == (1, 0)
    tap(app, tilemap.source)
    assert image.view.selection == (8, 0, 8, 8)
    for x in (82, 90):
        for kind in ("down", "up"):
            point(app, image.view, kind, x, 10)
    tap(app, app.top_bar.back)
    assert app.current == "tilemap"
    for x in (11, 10):
        assert image.resource.pget(x, 1) == image.color
        tap(app, app.top_bar.undo)
        assert image.resource.pget(x, 1) == 0
        assert app.status_text() == "UNDO IMAGE 0"
        assert tilemap.resource.pget(0, 0) == (1, 0)
    tap(app, app.top_bar.undo)
    assert tilemap.resource.pget(0, 0) == (0, 0)
    assert app.status_text() == "UNDO TILEMAP 0"
    assert not app.top_bar.undo.enabled and image.resource.pget(9, 1) == image.color
    for _ in range(3):
        tap(app, app.top_bar.redo)
    assert tilemap.resource.pget(0, 0) == (1, 0)
    assert image.resource.pget(11, 1) == image.color
    assert app.status_text() == "REDO IMAGE 0"

    tap(app, tilemap.source)
    for kind in ("down", "up"):
        point(app, image.view, kind, 146, 10)
    assert not image.view.selection and image.stamp() == (2, 0, 1, 1)
    tap(app, app.top_bar.undo)
    assert image.view.selection == (8, 0, 8, 8)
    tap(app, app.top_bar.redo)
    tap(app, image.use_tile)
    assert tilemap.stamp == (2, 0, 1, 1) and not app.back_stack


def test_drawing_again_in_a_linked_source_retires_the_old_map_branch(app):
    app.new_project()
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    app.switch("tilemap")
    app.update([])
    tilemap.set_stamp((1, 0, 1, 1))
    for color in (8, 11):
        tap(app, tilemap.source)
        assert app.current == "image" and image.view.selection == (8, 0, 8, 8)
        image.color = color
        for kind in ("down", "up"):
            point(app, image.view, kind, 74, 10)
        tap(app, app.top_bar.back)
        assert image.resource.pget(9, 1) == color
        if color == 8:
            tap(app, tilemap.view)
            assert tilemap.resource.pget(0, 0) == (1, 0)
            for _ in range(2):
                tap(app, app.top_bar.undo)
            assert tilemap.can_redo and image.can_redo
    assert not app.top_bar.redo.enabled
    key(app, pyxel.KEY_Y, control=True)
    assert tilemap.resource.pget(0, 0) == (0, 0)
    tap(app, app.top_bar.undo)
    assert image.resource.pget(9, 1) == 0 and not app.dirty

    # Independent drawing from the Image tab leaves map history alone.
    tap(app, tilemap.view)
    tap(app, app.top_bar.undo)
    tap(app, app.top_bar.tabs.tabs[0])
    for kind in ("down", "up"):
        point(app, image.view, kind, 82, 10)
    assert tilemap.can_redo
    tap(app, app.top_bar.tabs.tabs[1])
    tap(app, app.top_bar.redo)
    assert tilemap.resource.pget(0, 0) == (1, 0)


def test_new_map_edit_retires_linked_redo_behind_an_independent_drawing(app):
    app.new_project()
    app.update([])
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    tap(app, image.view)
    tap(app, app.top_bar.tabs.tabs[1])
    tilemap.set_stamp((1, 0, 1, 1))
    tap(app, tilemap.source)
    for kind in ("down", "up"):
        point(app, image.view, kind, 74, 10)
    assert image.resource.pget(9, 1) == image.color
    for _ in range(2):
        tap(app, app.top_bar.undo)
    tap(app, app.top_bar.back)
    tap(app, tilemap.view)
    tap(app, tilemap.source)
    tap(app, app.top_bar.redo)
    assert image.resource.pget(0, 0) == image.color
    assert image.resource.pget(9, 1) == 0 and not image.can_redo


def test_image_selection_covers_whole_tiles_and_source_change_is_explicit(app):
    app.new_project()
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    image.index.value = 1
    image.view.selection = (7, 9, 10, 7)
    app.update([])
    tap(app, image.use_tile)
    tap(app, app._state().modal.cancel_button)
    assert app.current == "image" and not app.dirty and tilemap.imgsrc() == 0
    tap(app, image.use_tile)
    tap(app, app._state().modal.ok_button)
    assert app.current == "tilemap" and tilemap.imgsrc() == 1
    assert tilemap.stamp == (0, 1, 3, 1)
    tap(app, app.top_bar.undo)
    assert tilemap.imgsrc() == 0 and not app.dirty


@pytest.mark.parametrize("has_notes", [False, True])
def test_empty_music_guides_the_user_to_reopen_the_sound_list(app, has_notes):
    app.new_project()
    if has_notes:
        pyxel.sounds[0].set("c2", "t", "5", "n", 10)
    app.switch("music")
    app.update([])
    shelf = app.screens["music"].shelf
    prompt = shelf.caption.text
    assert "PICK A CHANNEL" in prompt
    music = app.screens["music"]
    music.meter.value = "4/4"
    app.update([])
    assert "PICK A START" in shelf.caption.text
    music.meter.value = "TIME"
    shelf.fold_button.activate()
    app.update([])
    assert "OPEN" in shelf.caption.text and "NEW SOUND" in shelf.caption.text
    shelf.fold_button.activate()
    app.update([])
    assert shelf.caption.text == prompt


def test_empty_sound_slot_keeps_number_and_cancel_preserves_redo(app):
    app.new_project()
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.meter.value = "4/4"
    app.update([])
    for kind in ("down", "up"):
        point(app, music.shelf.shelf, kind, music.shelf.shelf.cell_width * 3 + 4, 6)
    assert app.current == "sound" and sound.index.value == 3 and not app.dirty
    assert sound.sound().speed == 15
    sound.advance.value = 4
    sound.insert(28)
    tap(app, sound.rest)
    assert list(sound.sound().notes) == [28] + [-1] * 7
    assert sound.roll.caret == 8
    assert "EDIT TO KEEP CLIP" not in sound.shelf.caption.text
    tap(app, app.top_bar.back)
    tap(app, music.repeat)
    assert list(music.music().seqs[0]) == [3, 3]
    tap(app, app.top_bar.undo)
    tap(app, music.create)
    assert music.pending
    tap(app, app.top_bar.undo)
    assert app.current == "music" and not music.pending and music.can_redo
    tap(app, app.top_bar.redo)
    assert list(music.music().seqs[0]) == [3, 3]


def test_music_keeps_the_same_clip_visible_when_a_shared_sound_changes_length(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 16, "t", "7", "n", 15)
    pyxel.musics[0].set([0, 0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.zoom.value = "8X"
    app.update([])
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_LEFT)
    tap(app, music.source)
    sound.apply_edit((0, "speed"), 15, 30)
    tap(app, app.top_bar.back)
    view = music.lanes_view
    for speed in (30, 15, 30):
        if pyxel.sounds[0].speed != speed:
            tap(app, app.top_bar.undo if speed == 15 else app.top_bar.redo)
        assert pyxel.sounds[0].speed == speed
        assert music.selected() == (0, (2, 2))
        x, _, width, _ = music.lanes[0].focus_rect()
        assert view.scroll_x < x < x + width <= view.scroll_x + view.view_width

    view.scroll_to(0, 0)
    music.refresh_length()
    assert view.scroll_x == 0


def test_length_change_preserves_the_view_inside_a_long_music_clip(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 240, "t", "7", "n", 15)
    pyxel.musics[0].set([0, 0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.zoom.value = "8X"
    app.update([])
    key(app, pyxel.KEY_HOME)
    music.lanes_view.scroll_to(896, 0)
    tap(app, music.source)
    sound.entry_mode.value = "INSERT"
    key(app, pyxel.KEY_END)
    tap(app, sound.rest)
    tap(app, app.top_bar.back)
    assert len(pyxel.sounds[0].notes) == 241
    assert music.lanes_view.scroll_x == 896


def test_long_paste_shows_the_notes_at_the_visible_end_of_the_phrase(app):
    app.new_project()
    sound = app.screens["sound"]
    notes = [12] * 12 + [48] * 40
    sound.sound().notes[:] = notes
    app.switch("sound")
    sound.refresh_bank()
    sound.zoom.value = "4X"
    app.update([])
    key(app, pyxel.KEY_A, control=True)
    key(app, pyxel.KEY_C, control=True)
    sound.index.value = 1
    app.update([])
    for code in (pyxel.KEY_V, pyxel.KEY_Y):
        key(app, code, control=True)
        assert sound.sound().notes[:] == notes
        assert sound.roll_view.scroll_x >= 12 * sound.roll.pitch
        assert sound.first_octave == 3
        key(app, pyxel.KEY_Z, control=True)


@pytest.mark.parametrize(
    "notes, expected",
    [
        ([36] * 8 + [48] * 13 + [36] * 9 + [24, 36], 3),
        ([47, 42, 35, 32, 28, 23, 19, 16], 2),
        ([-1, 36, 24, 48, -1], 2),
        ([0, 47, 48, 59], 0),
        ([59, 2, 1, 0], 3),
    ],
)
def test_wide_phrase_keeps_the_first_pitch_and_favors_the_busier_octave(
    app, notes, expected
):
    app.new_project()
    sound = app.screens["sound"]
    sound.sound().notes[:] = notes
    sound.refresh_bank()
    app.switch("sound")
    app.update([])
    assert sound.first_octave == expected
    assert sound.sound().notes[:] == notes and not app.dirty


def test_opening_and_editing_a_phrase_across_octaves_keeps_its_notes_visible(app):
    app.new_project()
    sound = app.screens["sound"]
    sound.sound().notes[:] = [-1, 12, 19, 24, 33, 35]
    sound.refresh_bank()
    app.switch("sound")
    app.update([])
    assert sound.first_octave == 1
    sound.roll.caret = 5
    key(app, pyxel.KEY_U, control=True)
    assert sound.sound().notes[5] == 36 and sound.first_octave == 2
    key(app, pyxel.KEY_C, control=True)
    for _ in range(3):
        key(app, pyxel.KEY_PAGEDOWN)
    assert sound.first_octave == 0
    key(app, pyxel.KEY_V, control=True)
    assert sound.sound().notes[5:7] == [36, 36] and sound.first_octave == 2

    sound.shelf.folded = True
    app.update([])
    sound.write(5, [0])
    sound.shelf.folded = False
    app.update([])
    assert sound.first_octave == 0
    key(app, pyxel.KEY_Z, control=True)
    assert sound.sound().notes[5] == 36 and sound.first_octave == 2
    key(app, pyxel.KEY_Y, control=True)
    assert sound.sound().notes[5] == 0 and sound.first_octave == 0


def test_advance_keeps_attributes_independent_and_copy_keeps_pitch(app):
    app.new_project()
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.edit_copy()
    app.update([])
    top = sound.roll_view.scroll_y
    sound.advance.value = 3
    sound.insert(40)
    sound.insert(41)
    tap(app, sound.rows["volume"])
    sound.insert(6)
    assert list(sound.sound().volumes) == [6]
    assert list(sound.sound().notes) == [40, -1, -1, 41, -1, -1]
    tap(app, app.top_bar.back)
    tap(app, music.repeat)
    tap(app, music.create)
    assert sound.roll_view.scroll_y == top and sound.index.value == 1
    sound.write(0, [39])
    assert list(pyxel.sounds[0].notes) == [40, -1, -1, 41, -1, -1]
    assert list(sound.sound().notes) == [39, -1, -1, 41, -1, -1]


@pytest.mark.parametrize(
    "field,values",
    [
        ("note", [59, 58, -1, 55]),
        ("tone", [2, 3, 1]),
        ("volume", [7, 3, 1]),
        ("effect", [1, 5, 4]),
    ],
)
def test_shifting_a_range_keeps_intervals_and_rests(app, field, values):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    row = sound.fields[field]
    row.values()[:] = values
    sound.refresh_bank()
    row.selection = (0, len(values) - 1)
    app.update([])
    key(app, pyxel.KEY_U, control=True)
    assert list(row.values()) == values and not app.dirty
    assert "OUT OF RANGE" in app.status_text()
    key(app, pyxel.KEY_D, control=True)
    assert list(row.values()) == [x - 1 if x >= 0 else x for x in values]
    key(app, pyxel.KEY_Z, control=True)
    assert list(row.values()) == values and not app.dirty
    assert row.selection == (0, len(values) - 1)
    key(app, pyxel.KEY_U, control=True)
    assert sound.can_redo


def test_shift_does_not_normalize_unknown_values_or_missing_sounds(app):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.sound().volumes[:] = [8, 6]
    sound.rows["volume"].selection = (0, 1)
    key(app, pyxel.KEY_D, control=True)
    assert list(sound.sound().volumes) == [8, 6] and not app.dirty
    missing = len(pyxel.sounds)
    pyxel.musics[0].set([1, missing], [0, 2])
    app.switch("music")
    music = app.screens["music"]
    music.lanes[0].selection = (0, 1)
    key(app, pyxel.KEY_D, control=True)
    assert music.bank_data()[0] == (1, missing) and not app.dirty
    music.lanes[1].selection = (0, 1)
    key(app, pyxel.KEY_D, control=True)
    assert music.bank_data()[1] == (0, 2) and not app.dirty
    key(app, pyxel.KEY_U, control=True)
    assert music.bank_data()[1] == (1, 3) and "SOUND NUMBER" in app.status_text()


def test_shared_scope_includes_other_songs_and_stored_channels(app):
    app.new_project()
    pyxel.sounds[2].set("c2", "t", "7", "n", 15)
    pyxel.musics[0].set([2, 2])
    pyxel.musics[1].set([], [], [], [], [2])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    app.switch("sound")
    sound.index.value = 2
    app.update([])
    assert "3 CLIPS IN 2 SONGS" in sound.shelf.caption.text
    app.switch("music")
    music.lanes[0].selection = (1, 1)
    app.update([])
    assert "EDIT COPY: THIS CLIP ONLY" in music.shelf.caption.text
    assert "SOUND 02: ALL 3 CLIPS IN 2 SONGS" in music.shelf.caption.text
    music.open_selected()
    app.update([])
    assert "3 CLIPS IN 2 SONGS" in sound.shelf.caption.text
    tap(app, sound.copy_button)
    app.update([])
    assert "EDITING 1 CLIP" in sound.shelf.caption.text
    app.go_back()
    app.switch("sound")
    sound.index.value = 2
    app.update([])
    assert "3 CLIPS IN 2 SONGS" in sound.shelf.caption.text and not app.dirty
    app.switch("music")
    music.lanes[0].selection = (0, 1)
    music.edit_clips("delete")
    app.switch("sound")
    app.update([])
    assert "1 CLIP IN MUSIC 1" in sound.shelf.caption.text
    key(app, pyxel.KEY_Z, control=True)
    assert app.current == "music"
    app.go_back()
    app.update([])
    assert app.current == "sound" and "3 CLIPS IN 2 SONGS" in sound.shelf.caption.text


@pytest.mark.parametrize(
    "direction, remaining",
    [
        (pyxel.KEY_LEFT, [0, 2]),
        (pyxel.KEY_RIGHT, [0, 1]),
        (pyxel.KEY_HOME, [2]),
        (pyxel.KEY_END, [0, 1]),
    ],
)
def test_music_extends_from_the_correct_side_of_an_insertion(app, direction, remaining):
    app.new_project()
    pyxel.musics[0].set([0, 1, 2])
    app.switch("music")
    app.update([])
    lane = app.screens["music"].lanes[0]
    lane.caret, lane.selection = 2, None
    key(app, direction, shift=True)
    key(app, pyxel.KEY_DELETE)
    assert list(pyxel.musics[0].seqs[0]) == remaining
    key(app, pyxel.KEY_Z, control=True)
    assert list(pyxel.musics[0].seqs[0]) == [0, 1, 2]
    for index, outward in [(0, pyxel.KEY_LEFT), (3, pyxel.KEY_RIGHT)]:
        lane.caret, lane.selection = index, None
        key(app, outward, shift=True)
        assert lane.caret == index and lane.selection is None


def test_shift_click_selects_clips_from_either_side_of_the_insertion(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 4, "t", "6", "n", 30)
    pyxel.musics[0].set([0] * 5)
    app.switch("music")
    page = app.screens["music"]
    page.zoom.value = "4X"
    app.update([])
    lane = page.lanes[0]
    x, y = lane.screen_origin
    for i, expected in [(0, (0, 1)), (4, (2, 4))]:
        lane.caret, lane.selection = 2, None
        app.update(
            [
                raw_event(
                    kind,
                    x + lane.edges[i] + 2,
                    y + 4,
                    button=pyxel.MOUSE_BUTTON_LEFT,
                    shift=True,
                )
                for kind in ("pointer_down", "pointer_up")
            ]
        )
        assert lane.selection == expected


def test_moving_between_channels_preserves_a_shared_beat(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 4, "t", "6", "n", 10)
    pyxel.sounds[1].set("d2" * 8, "s", "6", "n", 15)
    pyxel.sounds[2].set("g2" * 4, "p", "6", "n", 15)
    pyxel.musics[0].set([0, 0, 0, 2], [1, 1])
    app.switch("music")
    page = app.screens["music"]
    for code in (pyxel.KEY_HOME, pyxel.KEY_DOWN, pyxel.KEY_RIGHT, pyxel.KEY_UP):
        key(app, code)
    assert page.lanes[0].selection == (3, 3)
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_RETURN)
    key(app, pyxel.KEY_HOME)
    assert "CH0: G2" in app.screens["sound"].shelf.caption.text


def test_song_playback_releases_solo_and_follows_each_channel_loop(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 15)
    pyxel.sounds[1].set("c1d1e1f1g1a1b1c2", "p", "5", "n", 15)
    pyxel.musics[0].set([], [1], [0])
    app.switch("music")
    app.update([])
    app.screens["music"].open_sound(1, 0)
    app.update([])
    sound = app.screens["sound"]
    sound.roll.selection = (6, 7)
    sound.act("loop")
    sound.act("playcur")
    assert pyxel.play_pos(0) is not None
    sound.act("song")
    app.update([])
    assert pyxel.play_pos(0) is None
    play = sound.transport.buttons["play"]
    stop = sound.transport.buttons["stop"]
    assert sound.song_button.latched and not play.latched
    assert play.hint == "PLAY" and stop.hint == "STOP (SPACE)"
    assert "CH2: E2" in sound.shelf.caption.text
    key(app, pyxel.KEY_DELETE)
    assert not sound.playing and not sound.in_song and sound.roll.playhead is None
    assert all(pyxel.play_pos(i) is None for i in range(3))
    for keycode in (pyxel.KEY_Z, pyxel.KEY_Y):
        sound.act("play")
        key(app, keycode, control=True)
        assert not sound.playing and pyxel.play_pos(0) is None


def test_write_and_enter_use_the_same_held_note(app):
    app.new_project()
    app.switch("sound")
    app.update([])
    page = app.screens["sound"]
    page.picked_note = 35
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    pitch = page.held_note()
    assert pitch != page.picked_note
    tap(app, page.write_note)
    key(app, pyxel.KEY_RETURN)
    assert page.sound().notes[:] == [pitch, pitch]
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    assert page.piano_note() == page.picked_note


def test_in_song_plays_from_selection_in_the_right_clip(app, monkeypatch):
    app.new_project()
    pyxel.sounds[0].set("c2" * 32, "t", "7", "n", 30)
    pyxel.sounds[1].set("d2" * 64, "s", "4", "n", 15)
    pyxel.musics[0].set([0, 1])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.open_sound(0, 1)
    calls = []
    monkeypatch.setattr(
        pyxel, "playm", lambda bank, **kw: calls.append((bank, kw["sec"]))
    )
    sound.act("song")
    sound.roll.caret = 51
    sound.act("song")
    sound.roll.selection = (48, 51)
    sound.act("song")
    sound.sound().volumes[:] = [5] * 66
    sound.rows["volume"].selection = (8, 11)
    sound.act("song")
    sound.rows["volume"].selection = (64, 65)
    for button in (sound.song_button, sound.transport.buttons["playcur"]):
        assert "PAST THE END" in button.hint_at(0, 0)
    sound.act("song")
    assert "PAST THE END" in app.status_text()
    assert not sound.in_song and not sound.transport.buttons["play"].latched
    assert (
        calls == [(0, seek_seconds(t)) for t in (960, 1725, 1680, 1080)]
        and not app.dirty
    )


def test_tile_counts_follow_the_source_map_edits_and_undo(app):
    app.new_project()
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    for i in (0, 1, 2):
        pyxel.tilemaps[i].pset(0, 0, (1, 0))
    pyxel.tilemaps[0].pset(2, 1, (1, 0))
    pyxel.tilemaps[2].imgsrc = 1
    pyxel.tilemaps[1].pset(4, 4, (2, 1))
    app.update([])
    image.view.selection = (8, 0, 16, 16)
    app.update([])
    assert image.tile_hint.text == "4 CELLS IN 2 MAPS"
    app.switch("tilemap")
    tilemap.view.selection = (0, 0, 1, 1)
    app.update([raw_event("pointer_move", 40, 70)])
    key(app, pyxel.KEY_RETURN)
    app.update([])
    assert image.view.hover_unit == (1, 2)
    assert image.tile_hint.text == "3 CELLS IN 2 MAPS"
    app.go_back()
    tilemap.edit_selection("delete")
    assert image.tile_scope(1, 0) == "2 CELLS IN 2 MAPS"
    tilemap.change_source(1)
    assert image.tile_scope(1, 0) == "1 CELL IN MAP 1"
    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_Z, control=True)
    assert image.tile_scope(1, 0) == "3 CELLS IN 2 MAPS"
    assert not app.dirty


@pytest.mark.parametrize("name, value", [("image", 6), ("tilemap", (257, 4))])
def test_paste_reports_clipping_without_trimming_the_clipboard(app, name, value):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    page.resource.rect(0, 0, 3, 2, value)
    page.view.selection = (0, 0, 3, 2)
    key(app, pyxel.KEY_C, control=True)
    assert "COPIED 3X2" in app.status_text()
    page.view.selection = (255, 255, 1, 1)
    assert "1X1 AT 255,255" in page.paste_hint()
    tap(app, page.actions["paste"])
    assert "CLIPPED" in app.status_text()
    assert page.resource.pget(255, 255) == value
    page.view.selection = (5, 6, 1, 1)
    key(app, pyxel.KEY_V, control=True)
    assert page.resource.pget(7, 7) == value
    assert page.view.selection == (5, 6, 3, 2)
    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_Z, control=True)
    assert not app.dirty


def test_double_clicking_a_link_to_a_sound_only_opens_it(app):
    app.new_project()
    pyxel.sounds[4].set("c2d2e2f2", "t", "7", "n", 30)
    pyxel.musics[0].set([4])
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_LEFT)
    x, y, w, h = app.screens["music"].source.screen_rect
    x, y = x + w // 2, y + h // 2
    for kind in ("pointer_down", "pointer_up") * 2:
        app.update([raw_event(kind, x, y, button=pyxel.MOUSE_BUTTON_LEFT)])
    assert app.current == "sound" and app.screens["sound"].index.value == 4
    assert list(pyxel.sounds[4].notes) == [24, 26, 28, 29] and not app.dirty


def test_shift_drag_with_the_pencil_selects_the_steps_it_crosses(app):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    for note in range(24, 32):
        sound.insert(note)
    app.update([])
    assert sound.roll.tool == "pencil" and sound.roll.caret == 8
    x, y = sound.roll_view.screen_origin

    def drag(first, last):
        for kind, step in (("down", first), ("move", last), ("up", last)):
            app.update(
                [
                    raw_event(
                        "pointer_" + kind,
                        x + step * sound.roll.pitch + 3,
                        y + 20,
                        button=pyxel.MOUSE_BUTTON_LEFT,
                        shift=True,
                    )
                ]
            )

    drag(1, 3)
    assert sound.roll.selection == (1, 3)
    drag(5, 4)
    assert sound.roll.selection == (4, 5)
    assert list(sound.sound().notes) == list(range(24, 32))


def test_note_paste_hint_matches_what_replace_can_do(app):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.sound().notes[:] = [24, 25, 26, 27, 28]
    sound.roll.request_focus()
    sound.roll.selection, sound.roll.caret = (0, 1), 2
    key(app, pyxel.KEY_C, control=True)
    sound.roll.selection, sound.roll.caret = None, 3
    assert sound.paste_hint() == "PASTE 2 NOTE STEPS AT 3 (CTRL+V)"
    sound.entry_mode.value = "REPLACE"
    app.update([])
    assert sound.paste_hint() == "PASTE 2 NOTE STEPS OVER 3-4 (CTRL+V)"
    key(app, pyxel.KEY_V, control=True)
    assert list(sound.sound().notes) == [24, 25, 26, 24, 25]
    for selection, caret in ((None, 4), ((0, 2), 3)):
        sound.roll.selection, sound.roll.caret = selection, caret
        problem = sound.paste_hint()
        key(app, pyxel.KEY_V, control=True)
        assert "CHOOSE INSERT" in problem and app.status_text() == problem
        assert list(sound.sound().notes) == [24, 25, 26, 24, 25]


@pytest.mark.parametrize("volumes, focused", [("5", "5"), ("35", "0")])
def test_note_menu_opens_at_the_value_the_selected_notes_share(app, volumes, focused):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.sound().set("c2rd2", "t", volumes, "n", 30)
    sound.sound().volumes[:] = [int(volumes[0]), 1, int(volumes[-1])]
    sound.roll.selection, sound.roll.caret = (0, 2), 3
    app.update([])
    tap(app, sound.note_actions.children[2])
    assert app._state().focus.text == focused


@pytest.mark.parametrize(
    "name, index, original, value, expected",
    [
        ("tone", 1, [2, 3], 0, [2, 0, 2, 0, 2, 3]),
        ("volume", 2, [], 5, [7, 5, 7, 5, 7, 7]),
        ("effect", 3, [1, 0, 4, 5, 2, 1, 3], 2, [1, 2, 4, 2, 2, 1, 3]),
    ],
)
def test_note_menu_changes_only_the_selected_notes(
    app, name, index, original, value, expected
):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.sound().notes[:] = [22, 23, -1, 24, 25, 26]
    row = sound.rows[name]
    row.values()[:] = original
    before = sound.bank_data()
    sound.roll.selection, sound.roll.caret = (1, 3), 4
    app.update([])
    button = sound.note_actions.children[index]
    tap(app, button)
    key(app, pyxel.KEY_ESCAPE)
    assert not app.dirty and sound.bank_data() == before
    tap(app, button)
    tap(app, app._state().scope.items[value])
    assert list(row.values()) == expected
    assert sound.roll.selection == (1, 3) and sound.roll.caret == 4
    key(app, pyxel.KEY_Z, control=True)
    assert not app.dirty and sound.bank_data() == before
    assert sound.roll.selection == (1, 3) and sound.roll.caret == 4
    key(app, pyxel.KEY_Y, control=True)
    assert list(row.values()) == expected and sound.active_field() == "note"


def test_unchanged_notes_and_rests_do_not_expand_the_pattern(app):
    app.new_project()
    app.switch("sound")
    sound = app.screens["sound"]
    sound.sound().set("c2rd2r", "s", "36", "n", 15)
    sound.roll.selection = (0, 3)
    sound.set_notes("volume", 3)
    sound.roll.selection = (1, 1)
    sound.set_notes("volume", 7)
    assert list(sound.sound().volumes) == [3, 6] and not app.dirty
    assert "ONLY RESTS" in app.status_text()


def test_replay_after_writing_a_note_starts_at_the_edit(app, monkeypatch):
    app.new_project()
    pyxel.sounds[0].set("c2" * 64, "s", "5", "n", 15)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    app.screens["music"].open_sound(0, 1)
    sound = app.screens["sound"]
    calls = []
    monkeypatch.setattr(pyxel, "playm", lambda bank, **kw: calls.append(kw["sec"]))
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: (1, 6.0) if ch == 0 else None)
    sound.roll.selection = (48, 51)
    key(app, pyxel.KEY_RETURN, control=True, repeats=2)
    assert sound.in_song and sound.keys.lit == 24
    assert sound.song_button.latched and not sound.transport.buttons["play"].latched
    sound.write(48, [26])
    assert sound.roll.selection is None
    key(app, pyxel.KEY_RETURN, control=True)
    assert calls == [seek_seconds(1680)] * 2 and sound.keys.lit == 26
    key(app, pyxel.KEY_SPACE)
    assert not sound.in_song and sound.keys.lit is None
    assert sound.transport.buttons["stop"].down
    for _ in range(app.theme.flash_frames):
        app.update([])
    assert not sound.transport.buttons["stop"].down


@pytest.mark.parametrize("name, value", [("image", 5), ("tilemap", (1, 0))])
def test_a_command_that_changes_nothing_says_so(app, name, value):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    page.resource.rect(0, 0, 4, 4, value)
    for selection, delete in (
        ((8, 8, 4, 4), "NOTHING TO DELETE"),
        ((0, 0, 4, 4), None),
    ):
        page.view.selection = selection
        app.update([])
        for action in ("fliph", "flipv", "rotate"):
            app._state().message("")
            tap(app, page.actions[action])
            assert app._state().message_text == "NO CHANGE" and not app.dirty
        if delete:
            tap(app, page.actions["delete"])
            assert app._state().message_text == delete and not app.dirty


@pytest.mark.parametrize("name, value", [("image", 5), ("tilemap", (0, 257))])
def test_an_empty_cut_keeps_the_last_region_but_copy_can_take_blank_cells(
    app, name, value
):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    page.resource.pset(2, 1, value)
    page.view.selection = (2, 1, 2, 2)
    key(app, pyxel.KEY_X, control=True)
    tap(app, page.actions["cut"])
    assert "NOTHING TO CUT" in app.status_text()
    page.view.selection = (7, 3, 1, 1)
    tap(app, page.actions["paste"])
    assert page.resource.pget(7, 3) == value
    page.view.selection = (2, 1, 2, 2)
    key(app, pyxel.KEY_C, control=True)
    page.view.selection = (7, 3, 1, 1)
    key(app, pyxel.KEY_V, control=True)
    assert page.resource.pget(7, 3) == page.empty_cell
    for _ in range(3):
        key(app, pyxel.KEY_Z, control=True)
    assert not app.dirty and page.resource.pget(2, 1) == value


def test_music_keeps_time_across_rulers_and_unequal_channels(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2", "t", "5", "n", 50)
    pyxel.sounds[1].set("c1" * 16, "n", "7", "n", 30)
    pyxel.musics[0].set([0] * 4, [0], [1])
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "8X"
    music.meter.value = "3/4"
    music.grid_speed.value = 30
    app.update([])
    lane = music.lanes[1]
    for kind in ("down", "up"):
        point(app, lane, kind, 113, 5)
    for meter in ("6/8", "TIME", "4/4"):
        music.meter.value = meter
        app.update([])
        key(app, pyxel.KEY_DOWN)
        key(app, pyxel.KEY_UP)
        assert lane.focus_rect()[0] == 113 and music._playback_start() == 210
        assert not app.dirty
    music.insert(0)
    assert lane.times == [0, 150, 210, 360]
    key(app, pyxel.KEY_Z, control=True)
    assert music._playback_start() == 210
    for kind in ("down", "up"):
        point(app, music.lanes[0], kind, 175, 5)
    for code in (pyxel.KEY_DOWN, pyxel.KEY_DOWN, pyxel.KEY_UP, pyxel.KEY_UP):
        key(app, code)
    assert music.selected() == (0, (2, 2)) and music._playback_start() == 300
    key(app, pyxel.KEY_DOWN)
    music.meter.value = "TIME"
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_UP)
    assert lane.gap == 5 and music._playback_start() == 300
    music.meter.value = "3/4"
    key(app, pyxel.KEY_LEFT)
    key(app, pyxel.KEY_UP)
    assert music.selected() == (0, (1, 1))
    for kind in ("down", "up"):
        point(app, lane, kind, 321, 5)
    music.grid_speed.value = 90
    app.update([])
    view = music.lanes_view
    assert lane.gap == 15 and 0 < lane.focus_rect()[0] - view.scroll_x < view.view_width


def test_touch_piano_writes_after_audition_and_preserves_clip_length(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "7531", "n", 30)
    pyxel.sounds[1].set("c1rc1r", "n", "7", "n", 30)
    pyxel.musics[0].set([0] * 4, [1] * 4)
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "8X"
    app.update([])
    tap(app, music.lanes[0])
    tap(app, music.source)
    s = app.screens["sound"]
    s.advance.value = 4
    s.roll.tool = "select"
    for kind in ("down", "up"):
        point(app, s.roll_view.viewport, kind, 2, 13)
    assert s.roll.selection == (0, 0) and not s.advance.enabled
    point(app, s.keys, "down", 2, 5)
    key(app, pyxel.KEY_ESCAPE)
    assert not s.write_note.enabled
    for kind in ("down", "up"):
        point(app, s.keys, kind, 13, 5)
    pitch = s.keys.note_at(13, 5)
    assert s.write_note.enabled and not app.dirty
    tap(app, s.write_note)
    assert list(s.sound().notes) == [pitch, 26, 28, 29]
    assert list(s.sound().volumes) == [7, 5, 3, 1]
    assert s.roll.caret == 1 and s.playback_step() == 0
    tap(app, app.top_bar.back)
    assert music.lanes[0].times == music.lanes[1].times == [0, 120, 240, 360, 480]
    tap(app, music.lanes[0])
    tap(app, music.source)
    assert not s.write_note.enabled


def test_long_note_readout_leaves_the_edit_actions_in_place(app):
    app.new_project()
    pyxel.sounds[0].set("r" * 10001, "t", "7", "q", 99)
    app.switch("sound")
    sound = app.screens["sound"]
    sound.refresh_bank()
    app.update([])
    paste = sound.paste.screen_rect
    for step in (0, 998, 10000):
        sound.roll.caret = step
        app.update([])
        assert sound.paste.screen_rect == paste
        assert sound.theme.text_width(sound.readout.text) <= sound.readout.width
        assert sound.readout.text.endswith("1/4 FADE")


def test_adjacent_song_clips_keep_their_own_playback_and_return_position(
    app, monkeypatch
):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    pyxel.sounds[1].set("c3e3", "s", "6", "v", 30)
    pyxel.musics[0].set([], [0, 0, 1, 0])
    music, sound = app.screens["music"], app.screens["sound"]
    bar = app.top_bar
    app.switch("sound")
    app.update([])
    assert not bar.clips.shown
    app.switch("music")
    music.lanes[1].selection = (0, 0)
    music.open_selected()
    app.update([])
    assert bar.clips.shown and not bar.previous.enabled and bar.next.enabled
    assert bar.tabs.x + bar.tabs.width < bar.clips.x
    assert bar.clips.x + bar.clips.width < bar.back.x
    played = []
    monkeypatch.setattr(
        pyxel, "playm", lambda bank, **kw: played.append((bank, kw["sec"]))
    )
    for index, number, seconds in [(1, 0, 0.25), (2, 1, 0.5), (3, 0, 1.0)]:
        tap(app, bar.next)
        assert app.current == "sound" and len(app.back_stack) == 1
        assert sound.song == (0, 1, index, number)
        assert music.selected() == (1, (index, index))
        assert bar.back.text == f"MUSIC 0 CH1 #{index}"
        tap(app, sound.song_button)
        assert played[-1] == (0, seek_seconds(seconds * 120))
    assert not bar.next.enabled and not app.dirty
    tap(app, bar.previous)
    assert sound.index.value == 1
    sound.write(0, [33])
    tap(app, bar.back)
    assert app.current == "music" and music.selected() == (1, (2, 2))
    assert not bar.clips.shown and not app.back_stack
    key(app, pyxel.KEY_Z, control=True)
    assert pyxel.sounds[1].notes[0] == 36 and not app.dirty


def test_clip_navigation_does_not_abandon_a_pending_copy(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    pyxel.musics[0].set([0, 0, 0])
    music, sound = app.screens["music"], app.screens["sound"]
    bar = app.top_bar
    app.switch("music")
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    tap(app, sound.copy_button)
    assert music.pending and not bar.previous.enabled and not bar.next.enabled
    tap(app, bar.next)
    assert music.pending and sound.song == (0, 0, 1, 1)
    sound.write(0, [26])
    app.update([])
    assert bar.next.enabled and bar.previous.enabled
    tap(app, bar.next)
    tap(app, bar.back)
    assert music.bank_data()[0] == (0, 1, 0) and music.selected() == (0, (2, 2))
    assert pyxel.sounds[1].notes[0] == 26 and pyxel.sounds[0].notes[0] == 24
    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_Z, control=True)
    assert music.bank_data()[0] == (0, 0, 0) and not app.dirty


@pytest.mark.parametrize("mode", ["sound", "music", "song"])
def test_loop_button_updates_live_playback_without_restarting(app, monkeypatch, mode):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    pyxel.musics[0].set([0], [0])
    app.switch("music" if mode == "song" else mode)
    if mode == "song":
        app.screens["music"].open_sound(0, 0)
    app.update([])
    page = app.screens[app.current]
    calls = []
    monkeypatch.setattr(
        pyxel.pyxel_binding,
        "_set_playback_loop",
        lambda enabled, ch: calls.append((enabled, ch)),
    )
    monkeypatch.setattr(pyxel, "play", lambda *args, **kw: calls.append("play"))
    monkeypatch.setattr(pyxel, "playm", lambda *args, **kw: calls.append("playm"))
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: (0, 0.1))
    was_looping = page.looping
    page.act("song" if mode == "song" else "play")
    app.update([])
    channel = 0 if mode == "sound" else None
    key(app, pyxel.KEY_L)
    tap(app, page.transport.buttons["loop"])
    assert calls == [
        "playm" if mode in ("song", "music") else "play",
        (not was_looping, channel),
        (was_looping, channel),
    ]
    assert page.looping == was_looping and page.playing
    page.act("stop")
    key(app, pyxel.KEY_L)
    assert len(calls) == 3 and page.looping != was_looping


@pytest.mark.parametrize("editor", ["image", "tilemap"])
def test_bank_returns_to_the_same_place_after_visiting_a_smaller_bank(app, editor):
    app.new_project()
    if editor == "image":
        pyxel.images[0] = pyxel.Image(1024, 640)
        pyxel.images[1] = pyxel.Image(16, 16)
    else:
        pyxel.tilemaps[0] = pyxel.Tilemap(521, 303, 0)
        pyxel.tilemaps[1] = pyxel.Tilemap(8, 8, 0)
    app.switch(editor)
    page = app.screens[editor]
    app.update([])
    view = page.view.view
    view.scroll_to(4096, 3072)
    page.view.selection = (0, 0, 2, 2)
    page.index.value = 1
    app.update([])
    assert (view.scroll_x, view.scroll_y) == (0, 0)
    page.index.value = 0
    app.update([])
    assert (view.scroll_x, view.scroll_y) == (4096, 3072)
    assert page.view.selection is None and not app.dirty


def test_resume_sound_at_end_without_restoring_a_replace_selection(app):
    app.new_project()
    pyxel.sounds[0].notes[:] = [24] * 129
    app.switch("sound")
    page = app.screens["sound"]
    key(app, pyxel.KEY_END)
    page.index.value = 1
    app.update([])
    page.zoom.value = "1X"
    page.index.value = 0
    app.update([])
    view = page.roll_view
    assert page.roll.caret == 129
    assert view.scroll_x < 129 * page.roll.pitch < view.scroll_x + view.view_width
    page.insert(28)
    assert list(pyxel.sounds[0].notes) == [24] * 129 + [28]
    key(app, pyxel.KEY_A, control=True)
    assert page.roll.selection == (0, 129)
    page.index.value = 1
    page.index.value = 0
    app.update([])
    assert page.roll.selection is None
    key(app, pyxel.KEY_Z, control=True)
    assert list(pyxel.sounds[0].notes) == [24] * 129 and not app.dirty


def test_sound_shelf_returns_to_the_same_scale_and_meter(app):
    app.new_project()
    pyxel.sounds[0].notes[:] = [24] * 96
    app.switch("sound")
    page = app.screens["sound"]
    page.zoom.value = "1X"
    page.meter.value = "3/4"
    key(app, pyxel.KEY_END)
    page.index.value = 1
    page.zoom.value = "4X"
    page.meter.value = "4/4"
    page.index.value = 0
    app.update([])
    assert (page.zoom.value, page.meter.value) == ("1X", "3/4")
    assert page.roll.caret == 96 and page.roll_view.scroll_x == 0
    assert not app.dirty


@pytest.mark.parametrize("other_step", [2, 4])
def test_resume_sound_preserves_the_timing_of_the_next_entry(app, other_step):
    app.new_project()
    pyxel.sounds[0].set("c2" * 32, "s", "6", "n", 30)
    pyxel.musics[0].set([0, 0])
    app.switch("sound")
    page = app.screens["sound"]
    page.entry_mode.value = "REPLACE"
    page.advance.value = 4
    app.update([])
    page.note_length.step(2)
    page.ruler.dispatch("seek", 9)
    page.index.value = 1
    assert page.entry_mode.value == "INSERT"
    page.advance.value = other_step
    page.note_length.step(-3)
    page.index.value = 0
    app.update([])
    assert (page.entry_mode.value, page.advance.value, page.note_length.value) == (
        "REPLACE",
        4,
        3,
    )
    page.insert(28)
    assert list(page.sound().notes) == [24] * 9 + [28] * 3 + [-1] + [24] * 19
    assert app.screens["music"].duration == 1920


def test_resume_music_on_the_same_channel_and_recalculate_time(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "7", "n", 30)
    pyxel.musics[0].set([], [], [0] * 72)
    app.switch("music")
    page = app.screens["music"]
    page.lanes[2].caret = 61
    page.index.value = 1
    app.update([])
    pyxel.sounds[0].speed = 60
    page.index.value = 0
    app.update([])
    assert page.lanes[2].caret == 61 and page.selected() is None
    view = page.lanes_view
    assert view.scroll_x < 122 * page.lanes[2].pitch < view.scroll_x + view.view_width
    page.insert(1)
    assert page.bank_data()[:3] == ((), (), (0,) * 61 + (1,) + (0,) * 11)


def test_sound_shelf_keeps_the_column_through_a_short_tone_row(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 40, "t", "6" * 40, "n", 15)
    app.switch("sound")
    page = app.screens["sound"]
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_LEFT)
    key(app, pyxel.KEY_DOWN)
    assert page.rows["tone"].caret == 1
    page.index.value = 1
    page.index.value = 0
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_3)
    assert list(page.sound().volumes) == [6] * 39 + [3, 6]


def test_song_readout_does_not_follow_the_caret_into_the_next_clip(app, monkeypatch):
    app.new_project()
    pyxel.sounds[0].set("c2" * 32, "p", "6", "n", 30)
    pyxel.sounds[1].set("f1" * 32, "t", "6", "n", 30)
    pyxel.musics[0].set([0, 0], [0, 1])
    app.switch("music")
    app.update([])
    app.screens["music"].open_sound(0, 0)
    page = app.screens["sound"]
    app.update([])
    assert "STEP 0  REMAINING 32" in page.status()
    page.act("song")
    monkeypatch.setattr(pyxel, "play_pos", lambda ch: (clip, 0.25) if ch < 2 else None)
    clip = 0
    app.update([])
    assert "PLAYING STEP 1  CH1: C2" in page.shelf.caption.text
    clip = 1
    app.update([])
    assert "PLAYING  CH1: F1" in page.shelf.caption.text
    assert "STEP 0  REMAINING 32" in page.status()
    page.act("stop")


def test_opening_a_clip_keeps_its_entry_settings_but_seeks_in_the_song(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 32, "p", "6", "n", 15)
    pyxel.sounds[1].set("c1", "n", "5", "n", 15)
    pyxel.musics[0].set([0, 1, 0])
    app.switch("sound")
    page = app.screens["sound"]
    page.meter.value = "3/4"
    page.zoom.value = "1X"
    page.advance.value = 4
    page.note_length.step(2)
    key(app, pyxel.KEY_END)
    page.index.value = 1
    page.meter.value = "4/4"
    page.zoom.value = "4X"
    page.advance.value = 1
    app.switch("music")
    music = app.screens["music"]
    music.open_sound(0, 0, offset=90)
    app.update([])
    assert page.roll.caret == 6 and page.entry_mode.value == "REPLACE"
    assert (page.meter.value, page.zoom.value) == ("3/4", "1X")
    assert (page.advance.value, page.note_length.value) == (4, 3)
    tap(app, app.top_bar.back)
    music.meter.value = "6/8"
    music.open_sound(0, 1)
    music.step_sound(1)
    assert page.index.value == 0 and page.meter.value == "6/8"
    assert page.roll.caret == 0 and not app.dirty


def test_opening_the_same_sound_as_a_clip_drops_the_old_replace_target(app):
    app.new_project()
    pyxel.sounds[0].notes[:] = [24] * 140
    pyxel.musics[0].set([0, 0])
    app.switch("sound")
    page = app.screens["sound"]
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_LEFT, shift=True)
    assert page.roll.selection == (139, 139)
    app.switch("music")
    music = app.screens["music"]
    music.lanes[0].selection = (0, 0)
    music.open_selected()
    app.update([])
    assert page.roll.selection is None and page.roll_view.scroll_x == 0
    page.index.value = 1
    pyxel.sounds[1].notes[:] = [26] * 80
    key(app, pyxel.KEY_END)
    page.index.value = 2
    page.index.value = 1
    assert page.roll.caret == 80


def test_music_bank_retains_the_gap_and_its_grid(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 15)
    pyxel.musics[0].set([0] * 3, [0], [0] * 7)
    app.switch("music")
    page = app.screens["music"]
    page.meter.value = "3/4"
    page.grid_speed.value = 15
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_DOWN)
    assert page.lanes[1].gap == 8
    page.index.value = 1
    page.grid_speed.value = 30
    page.meter.value = "6/8"
    page.index.value = 0
    assert page.lanes[1].gap == 8
    assert (page.meter.value, page.grid_speed.value) == ("3/4", 15)
    key(app, pyxel.KEY_DOWN)
    assert page.selected() == (2, (3, 3))
    page.index.value = 1
    assert (page.meter.value, page.grid_speed.value) == ("6/8", 30)
    page.index.value = 0
    assert page.selected() is None
    page.insert(1)
    assert page.bank_data()[2] == (0, 0, 0, 1, 0, 0, 0, 0)


def test_held_clip_navigation_and_undo_stay_with_the_edited_occurrence(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    pyxel.musics[0].set([0] * 6)
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    bar = app.top_bar
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    sound.write(0, [30])
    point(app, bar.next, "down", 5, 5)
    for _ in range(app.theme.hold_frames + 5 * app.theme.repeat_frames):
        app.update([])
    point(app, bar.next, "up", 5, 5)
    assert sound.song == (0, 0, 5, 0)
    key(app, pyxel.KEY_Z, control=True)
    assert sound.song == (0, 0, 1, 0) and music.selected() == (0, (1, 1))
    assert not app.dirty
    bar.open.dispatch("select", "import")
    key(app, pyxel.KEY_ESCAPE)
    assert app.current == "sound" and bar.clips.shown and sound.song_button.shown
    bar.open.dispatch("select", "import")
    tap(app, bar.tabs.tabs[2])
    assert bar.back.shown and bar.clips.shown and sound.song_button.shown
    tap(app, bar.next)
    tap(app, bar.back)
    tap(app, music.source)
    key(app, pyxel.KEY_Y, control=True)
    assert sound.song == (0, 0, 2, 0) and music.selected() == (0, (2, 2))
    assert sound.sound().notes[0] == 30


def test_import_over_linked_music_returns_to_bank_without_stale_clip(app, tmp_path):
    app.new_project()
    pyxel.musics[0].set([0])
    path = tmp_path / "short.pyxres"
    pyxel.save(str(path))
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    pyxel.musics[0].set([0] * 4)
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (3, 3)
    music.open_selected()
    app.update([])
    app.update([raw_event("file_drop", data=(str(path),))])
    importer = app.screens["import"]
    importer.slot_fields[0].value = 0
    tap(app, importer.ok)
    app._state().modal.ok_button.activate()
    bar = app.top_bar
    for action, length in ((None, 1), (pyxel.KEY_Z, 4), (pyxel.KEY_Y, 1)):
        if action:
            key(app, action, control=True)
        app.update([])
        assert len(music.clips(0)) == length
        assert app.current == "sound" and sound.song is None
        assert bar.back.shown and bar.back.text == "MUSIC 0"
        assert not bar.clips.shown and not sound.song_button.shown
    tap(app, bar.back)
    assert app.current == "music" and music.selected() is None


@pytest.mark.parametrize("via_import", [False, True])
def test_discarded_draft_returns_to_music_without_a_phantom_clip(app, via_import):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    pyxel.musics[0].set([0, 0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_RETURN)
    assert music.pending and sound.song == (0, 0, 3, 1)
    if via_import:
        app.top_bar.open.dispatch("select", "import")
        key(app, pyxel.KEY_ESCAPE)
        assert music.pending and sound.song == (0, 0, 3, 1)
        assert not app.dirty
    sound.index.value = 0
    app.update([])
    assert app.current == "sound" and not music.pending and sound.song is None
    assert app.top_bar.back.text == "MUSIC 0" and not app.top_bar.clips.shown
    assert not sound.song_button.shown and not app.dirty
    tap(app, app.top_bar.back)
    assert app.current == "music" and music.bank_data()[0] == (0, 0, 0)


@pytest.mark.parametrize("action", ["copy", "cancel", "undo", "retarget"])
def test_return_through_short_tone_keeps_the_intended_volume_column(app, action):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "6666", "n", 15)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    for code in (pyxel.KEY_END, pyxel.KEY_LEFT, pyxel.KEY_DOWN):
        key(app, code)
    tone = sound.rows["tone"]
    assert tone.caret == 1
    if action == "copy":
        tap(app, sound.copy_button)
        assert sound.index.value == 1
    elif action == "cancel":
        point(app, sound.roll_view.viewport, "down", 3, 10)
        key(app, pyxel.KEY_ESCAPE)
        point(app, sound.roll_view.viewport, "up", 3, 10)
    elif action == "undo":
        key(app, pyxel.KEY_S)
        key(app, pyxel.KEY_Z, control=True)
    else:
        for kind in ("down", "up"):
            point(app, tone, kind, 14, 5)
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_3)
    values = list(sound.sound().volumes)
    assert values == ([6, 3, 6, 6, 6] if action == "retarget" else [6, 6, 6, 3, 6])
    if action == "copy":
        assert list(pyxel.sounds[0].volumes) == [6] * 4


def test_touch_can_try_a_key_then_write_it_only_to_the_copy(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 15)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    sound.roll.selection = (3, 3)
    for kind in ("down", "up"):
        point(app, sound.keys, kind, 13, 5)
    note = sound.picked_note
    assert note is not None and note != 29
    tap(app, sound.copy_button)
    assert sound.write_note.enabled and sound.roll.selection == (3, 3)
    tap(app, sound.write_note)
    assert list(pyxel.sounds[1].notes) == [24, 26, 28, note]
    assert list(pyxel.sounds[0].notes) == [24, 26, 28, 29]


@pytest.mark.parametrize("action", ["visit", "cancel", "undo", "retime"])
def test_return_to_same_beat_across_a_long_clip(app, action):
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "7", "n", 30)
    pyxel.sounds[1].set("g2f2e2d2", "t", "5", "n", 30)
    pyxel.musics[0].set([0] * 4, [1])
    app.switch("music")
    music = app.screens["music"]
    key(app, pyxel.KEY_HOME)
    for _ in range(3):
        key(app, pyxel.KEY_RIGHT)
    key(app, pyxel.KEY_DOWN)
    assert music.selected() == (1, (0, 0))
    if action == "undo":
        tap(app, music.repeat)
        key(app, pyxel.KEY_Z, control=True)
    else:
        key(app, pyxel.KEY_RETURN, shift=action == "cancel")
        if action == "retime":
            speed = app.screens["sound"].speed
            speed.value = 15
            speed.dispatch("commit", 15)
        tap(app, app.top_bar.back)
    key(app, pyxel.KEY_UP)
    target = 0 if action == "retime" else 3
    assert music.selected() == (0, (target, target))


@pytest.mark.parametrize("speeds, expected", [([15], 15), ([15, 30], 30), ([145], 145)])
def test_starting_second_part_uses_an_unambiguous_speed(app, speeds, expected):
    app.new_project()
    for i, speed in enumerate(speeds):
        pyxel.sounds[i].set("c2d2e2f2", "t", "6", "n", speed)
    pyxel.musics[0].set(list(range(len(speeds))))
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    assert music.zoom.value == "4X" and music.lanes[0].pitch == 32
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_DOWN)
    tap(app, music.create)
    assert sound.sound().speed == expected
    tap(app, app.top_bar.back)
    music.meter.value = "6/8"
    music.grid_speed.value = 18
    tap(app, music.create)
    assert sound.sound().speed == 18


@pytest.mark.parametrize(
    "seconds, zoom",
    [(13, "4X"), (16, "2X"), (27, "2X"), (28, "1X"), (54, "1X"), (55, "1/2X")],
)
def test_initial_music_zoom_keeps_the_whole_song_in_view(app, tmp_path, seconds, zoom):
    app.new_project()
    pyxel.sounds[0].set("c2" * 8, "t", "7", "n", 15)
    pyxel.musics[0].set([0] * seconds)
    path = tmp_path / "song.pyxres"
    pyxel.save(str(path))
    app.open_project(path)
    app.switch("music")
    app.update([])
    music = app.screens["music"]
    assert music.zoom.value == zoom
    assert music.lanes[0].pitch * seconds <= music.lanes_view.view_width


def test_switching_songs_fits_each_once_and_keeps_new_parts_in_time(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 12, "t", "7", "n", 15)
    pyxel.sounds[1].set("c1" * 16, "p", "6", "n", 30)
    pyxel.musics[0].set([0] * 4)
    pyxel.musics[1].set([1] * 12)
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "8X"
    music.meter.value = "4/4"
    music.index.value = 1
    app.update([])
    assert (music.zoom.value, music.grid_speed.value) == ("1X", 30)
    assert music.lanes[0].edges[-1] < music.lanes_view.view_width
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_DOWN)
    tap(app, music.create)
    assert app.screens["sound"].sound().speed == 30
    tap(app, app.top_bar.back)
    music.zoom.value = "2X"
    music.grid_speed.value = 24
    music.index.value = 0
    assert (music.zoom.value, music.grid_speed.value) == ("8X", 15)
    music.index.value = 1
    assert (music.zoom.value, music.grid_speed.value) == ("2X", 24)
    assert not app.dirty


def test_whole_song_paste_and_undo_keep_the_correct_grid(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 16, "p", "6", "n", 30)
    pyxel.musics[0].set([0] * 12)
    app.switch("music")
    music = app.screens["music"]
    music.edit_bank("copy")
    music.index.value = 1
    music.zoom.value = "8X"
    music.meter.value = "3/4"
    music.grid_speed.value = 17
    music.edit_bank("paste")
    assert (music.zoom.value, music.grid_speed.value) == ("1X", 30)
    key(app, pyxel.KEY_Z, control=True)
    assert (music.zoom.value, music.grid_speed.value) == ("8X", 17)
    assert not app.dirty
    key(app, pyxel.KEY_Y, control=True)
    assert (music.zoom.value, music.grid_speed.value) == ("1X", 30)


def test_replacing_a_long_clip_recomputes_the_beat_on_redo(app):
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "7", "n", 30)
    pyxel.sounds[1].set("g2f2e2d2", "t", "5", "n", 30)
    pyxel.musics[0].set([0] * 4, [1])
    app.switch("music")
    music = app.screens["music"]
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_LEFT)
    key(app, pyxel.KEY_DOWN)
    for command, target in ((pyxel.KEY_D, 0), (pyxel.KEY_Z, 3), (pyxel.KEY_Y, 0)):
        key(app, command, control=True)
        key(app, pyxel.KEY_UP)
        assert music.selected() == (0, (target, target))


def test_undo_after_changing_the_grid_uses_the_visible_rest_duration(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 15)
    pyxel.musics[0].set([0] * 3, [0], [0] * 7)
    app.switch("music")
    music = app.screens["music"]
    music.meter.value = "3/4"
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_DOWN)
    assert music.lanes[1].gap == 8
    music.insert(0)
    music.grid_speed.value = 30
    key(app, pyxel.KEY_Z, control=True)
    assert music.lanes[1].cursor_time(1) == 300
    key(app, pyxel.KEY_DOWN)
    assert music.selected() == (2, (5, 5))


@pytest.mark.parametrize("folded", [False, True])
def test_drag_to_write_and_shorten_a_note_or_rest(app, folded):
    app.new_project()
    app.switch("sound")
    page = app.screens["sound"]
    page.shelf.folded = folded
    page.sound().tones[:] = [0, 2]
    app.update([])
    roll = page.roll
    view = page.roll_view.viewport
    y = (roll.top - 36) * roll.row + 2 - page.roll_view.scroll_y
    rest = view.height - 2
    assert (
        page.rest_label.screen_origin[1] > page.keys.screen_origin[1] + page.keys.height
    )
    point(app, view, "down", 2, y)
    point(app, view, "move", 7 * roll.pitch + 2, y + roll.row - 2)
    assert not page.sound().notes and not app.dirty
    assert "8 STEPS" in page.readout.text and page.length.text.startswith("8 STEPS")
    point(app, view, "move", 5 * roll.pitch + 2, y)
    point(app, view, "up", 5 * roll.pitch + 2, y)
    assert list(page.sound().notes) == [36] * 6
    point(app, view, "down", 4 * roll.pitch + 2, rest)
    point(app, view, "up", roll.pitch + 2, rest)
    assert list(page.sound().notes) == [36, -1, -1, -1, -1, 36]
    key(app, pyxel.KEY_Z, control=True)
    assert list(page.sound().notes) == [36] * 6
    key(app, pyxel.KEY_Z, control=True)
    assert not page.sound().notes and not app.dirty
    assert list(page.sound().tones) == [0, 2]


def test_stretch_at_edge_tracks_release_cancel_and_row_change(app):
    app.new_project()
    app.switch("sound")
    page = app.screens["sound"]
    page.zoom.value = "4X"
    app.update([])
    view = page.roll_view.viewport
    for cancel in (True, False):
        point(app, view, "down", 3, 22)
        point(app, view, "move", view.width + 4, 22)
        for _ in range(8):
            app.update([])
        count = page.roll.preview[0] + 1
        assert f"{count} STEPS" in page.readout.text
        assert page.roll_view.scroll_x > 0
        if cancel:
            app.update([raw_event("cancel")])
            assert not page.sound().notes and page.roll_view.scroll_x == 0
        else:
            key(app, pyxel.KEY_DOWN)
            point(app, view, "up", view.width + 4, 22)
            assert len(page.sound().notes) == count
            assert page.active_field() == "tone"


@pytest.mark.parametrize("moves", [1, 12])
def test_a_note_stroke_follows_the_pointer_at_any_speed(app, moves):
    app.new_project()
    app.switch("sound")
    page = app.screens["sound"]
    app.update([])
    roll, view = page.roll, page.roll_view

    def at(step, note):
        y = view.scroll_y + 1 + roll.pitch_height + 4
        if note >= 0:
            y = (roll.top - note) * roll.row + 1 + roll.row // 2
        return step * roll.pitch + roll.pitch // 2, y - view.scroll_y

    def stroke(*points):
        point(app, view.viewport, "down", *points[0])
        for (x0, y0), (x1, y1) in pairwise(points):
            for i in range(1, moves + 1):
                x, y = x0 + (x1 - x0) * i // moves, y0 + (y1 - y0) * i // moves
                point(app, view.viewport, "move", x, y)
        point(app, view.viewport, "up", *points[-1])
        return list(page.sound().notes)

    assert stroke(at(0, 30), at(3, 30)) == [30] * 4
    # A slow stroke may cross into the next pitch before leaving its first step.
    notes = stroke(at(0, 26), at(4, 34), at(7, 28))
    assert notes[0] in (26, 27) and notes[4] == 34 and notes[7] == 28
    assert notes[:5] == sorted(notes[:5]) and notes[4:] == sorted(notes[4:])[::-1]
    app.step_history(False)
    assert list(page.sound().notes) == [30] * 4

    # Going back before release leaves the steps outside the stroke alone.
    assert stroke(at(0, 30), at(3, 36), at(1, 30))[2:] == [30, 30]
    # No pitch below the visible keys sounds on the way to the rest row.
    notes = stroke(at(0, 28), at(5, -1))
    assert notes[-1] == -1
    lowest = roll.top - (view.scroll_y + roll.pitch_height - 1) // roll.row
    assert all(note == -1 or lowest <= note <= 28 for note in notes)


def test_step_and_length_space_notes_but_keep_corrections_in_time(app):
    app.new_project()
    app.switch("sound")
    page = app.screens["sound"]
    page.advance.value = 4
    app.update([])
    page.note_length.step(2)
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    key(app, pyxel.KEY_RETURN)
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    tap(app, page.rest)
    assert list(page.sound().notes) == [24] * 3 + [-1] * 5
    page.roll.selection = 2, 5
    tap(app, page.rest)
    assert list(page.sound().notes) == [24] * 2 + [-1] * 6
    page.advance.value = 2
    assert page.note_length.value == 2
    page.advance.value = 1
    page.advance.value = 4
    assert page.note_length.value == 3


def test_enter_exact_rest_before_first_clip_and_change_it_after_undo(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "7", "n", 15)
    app.switch("music")
    music = app.screens["music"]
    music.meter.value = "6/8"
    app.update([])
    tap(app, music.lanes[1])
    music.rest_steps.request_focus()
    app.update([raw_event("text", text="12")])
    key(app, pyxel.KEY_RETURN)
    assert music.lanes[1].gap == 12 and not app.dirty
    tap(app, music.shelf.shelf)
    assert music.lanes[1].times == [0, 180, 210]
    key(app, pyxel.KEY_Z, control=True)
    assert music.rest_steps.value == 12 and not app.dirty
    music.rest_steps.step(-12)
    tap(app, music.shelf.shelf)
    assert music.lanes[1].times == [0, 30] and not pyxel.sounds[1].notes


@pytest.mark.parametrize("name", ["sound", "music"])
def test_drag_to_listen_never_inserts_or_selects_and_stops_on_cancel(app, name):
    app.new_project()
    pyxel.sounds[0].mml("[C]0")
    pyxel.sounds[1].set("g2", "s", "5", "n", 15)
    app.switch(name)
    app.update([])
    screen = app.screens[name]
    shelf = screen.shelf.shelf
    point(app, screen.shelf.listen, "down", 5, 4)
    for index in (0, 1, 2, 0):
        point(app, shelf, "move", index * shelf.cell_width + 4, 4)
        assert (pyxel.play_pos(0) is not None) == (index != 2)
        assert ("RELEASE TO STOP" in app.status_text()) == (index != 2)
        if index:  # Sound 0 is open for editing on the Sound screen
            frame = pyxel.Image(480, 360)
            app.draw(frame)
            ox, oy = shelf.screen_origin
            face = frame.pget(ox + shelf.cell_rect(index)[0] + 1, oy + 2)
            assert face == (THEME.active if index == 1 else THEME.selection)
    app.update([raw_event("cancel")])
    assert pyxel.play_pos(0) is None
    assert screen.index.value == 0 and not app.dirty and not screen.can_undo
    assert not pyxel.musics[0].seqs


def test_piano_hints_follow_note_entry_and_never_suggest_writing_volume(app):
    app.switch("sound")
    app.update([])
    sound = app.screens["sound"]
    key(app, pyxel.KEY_HOME)
    assert "PREVIEW TONE" in sound.keys.hint_at(4, 4)
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_DOWN)
    assert sound.active_field() == "volume"
    assert "PREVIEW TONE" not in sound.keys.hint_at(4, 4)
    assert "ENTER" not in sound.keys.hint_at(4, 4)


def test_repeat_clip_then_edit_just_the_copy_from_the_keyboard(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "5", "n", 15)
    pyxel.musics[0].set([0])
    app.switch("music")
    music = app.screens["music"]
    music.lanes[0].selection = (0, 0)
    app.update([])
    key(app, pyxel.KEY_R, repeats=2)
    assert list(pyxel.musics[0].seqs[0]) == [0, 0]
    music.lanes[0].selection = (1, 1)
    music.open_selected()
    app.update([])
    key(app, pyxel.KEY_RETURN, shift=True)
    assert music.pending and app.screens["sound"].index.value == 1


@pytest.mark.parametrize("name", ["sound", "music"])
def test_shift_space_restarts_from_cursor_while_space_stops(app, name, monkeypatch):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "5", "n", 15)
    pyxel.musics[0].set([0, 0])
    app.switch(name)
    screen = app.screens[name]
    app.update([])
    screen.act("play")
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RIGHT)
    calls = []
    monkeypatch.setattr(
        pyxel,
        "play" if name == "sound" else "playm",
        lambda *a, **kw: calls.append(kw["sec"]),
    )
    key(app, pyxel.KEY_SPACE, shift=True)
    assert calls == [seek_seconds(15 if name == "sound" else 30)]
    assert screen.playing and not screen.shelf.listen.enabled
    key(app, pyxel.KEY_SPACE)
    assert not screen.playing


def test_repeating_in_the_selection_frame_and_checking_four_parts_during_copy(app):
    app.new_project()
    for k in range(4):
        pyxel.sounds[k].set("c#2f#2", "t", "5", "n", 15)
    pyxel.musics[0].set([0, 1], [1], [2], [3])
    app.switch("music")
    app.update([])
    app.update(
        [
            raw_event("key_" + kind, key=keycode)
            for keycode in (pyxel.KEY_HOME, pyxel.KEY_R)
            for kind in ("down", "up")
        ]
    )
    assert list(pyxel.musics[0].seqs[0]) == [0, 0, 1]
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RETURN, shift=True)
    panel = app.screens["sound"].shelf
    for folded in (False, True):
        panel.folded = folded
        app.update([])
        assert "CH3: C#2" in panel.caption.text
        assert panel.header.measure()[0] <= panel.header.width


@pytest.mark.parametrize("name", ["sound", "music"])
def test_wheel_zoom_preserves_beat_under_pointer(app, name):
    app.new_project()
    pyxel.sounds[0].set("c2" * 128, "t", "5", "n", 15)
    pyxel.musics[0].set([0] * 12)
    app.switch(name)
    app.update([])
    screen = app.screens[name]
    row = screen.roll if name == "sound" else screen.lanes[0]
    view = row.timeline
    view.scroll_to(96, 0)
    app.update([])
    x, y = view.viewport.screen_origin
    pitch = row.pitch
    for dy, factor in [(1, 2), (-1, 1)]:
        app.update([raw_event("wheel", x + 97, y + 3, dy=dy, control=True)])
        assert row.pitch == pitch * factor
        assert view.scroll_x == 192 * factor - 96
    assert not app.dirty


@pytest.mark.parametrize("name", ["sound", "music"])
@pytest.mark.parametrize("click_first", [False, True])
def test_play_after_leaving_keyboard_focus_never_deletes(app, name, click_first):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "5", "n", 30)
    pyxel.musics[0].set([0, 0])
    app.switch(name)
    page = app.screens[name]
    app.update([])
    key(app, pyxel.KEY_HOME)
    trash = page.trash if name == "music" else page.selection_actions[2]
    order = app._state().focus_order()
    for _ in order:
        key(app, pyxel.KEY_TAB, shift=True)
        if trash.focused:
            break
    assert trash.focused and app._state().keyboard
    before = page.bank_data()
    if click_first:
        if name == "music":
            tap(app, page.lanes[0])
        else:
            for kind in ("down", "up"):
                point(app, page.keys, kind, 15, 116)
    play = page.transport.buttons["play"]
    x, y = play.screen_origin
    app.update([raw_event("pointer_move", x + 4, y + 4)])
    assert "PLAY" in app.status_text()
    key(app, pyxel.KEY_SPACE)
    assert page.bank_data() == before and not page.can_undo
    assert page.playing
    key(app, pyxel.KEY_SPACE)
    assert not page.playing


def test_edit_copy_shortcut_cannot_activate_a_focused_delete_button(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "5", "n", 30)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    music = app.screens["music"]
    app.update([])
    key(app, pyxel.KEY_HOME)
    for _ in app._state().focus_order():
        key(app, pyxel.KEY_TAB, shift=True)
        if music.trash.focused:
            break
    assert music.trash.focused and app._state().keyboard
    key(app, pyxel.KEY_RETURN, shift=True)
    assert app.current == "sound" and music.pending
    assert music.bank_data()[0] == (1, 0)
    key(app, pyxel.KEY_Z, control=True)
    assert music.bank_data()[0] == (0, 0) and not app.dirty


def test_single_note_then_rest_and_variation_keep_input_order_and_pitch(app):
    app.new_project()
    app.switch("music")
    app.update([])
    music, sound = app.screens["music"], app.screens["sound"]
    assert not music.transport.buttons["play"].enabled
    key(app, pyxel.KEY_RETURN)
    assert not sound.song_button.enabled
    assert not sound.transport.buttons["playcur"].enabled
    key(app, pyxel.KEY_RETURN, control=True)
    assert "ADD NOTES" in app.status_text()
    assert not sound.playing
    view = sound.roll_view.viewport
    y = (sound.roll.top - 24) * sound.roll.row + 2 - sound.roll_view.scroll_y
    for kind in ("down", "up"):
        point(app, view, kind, 2, y)
    assert sound.song_button.enabled and sound.roll.caret == 1
    tap(app, sound.rest)
    assert list(sound.sound().notes) == [24, -1]
    key(app, pyxel.KEY_Z, control=True)
    assert list(sound.sound().notes) == [24] and sound.roll.caret == 1
    key(app, pyxel.KEY_Y, control=True)
    tap(app, app.top_bar.back)
    key(app, pyxel.KEY_R)
    key(app, pyxel.KEY_RETURN, shift=True)
    assert sound.first_octave == 2 and list(sound.sound().notes) == [24, -1]
    assert music.pending and not sound.transport.buttons["stop"].enabled


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_paste_previews_its_clipped_extent_without_changing_the_selection(app, name):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    if name == "tilemap":
        tap(app, page.flag_button)
    page.view.selection = (8, 0, 8, 8)
    page.edit_selection("copy")
    old = page.view.selection = (253, 0, 1, 1)
    app.update([])
    paste = page.actions["paste"]
    point(app, paste, "down", 4, 4)
    assert page.preview_selection() == (253, 0, 3, 8)
    assert page.view.selection == old and "1X1" in page.status()
    assert "ONLY FITS 3X8" in app.status_text()
    if name == "tilemap":
        assert page.flags.target.text.startswith("SELECTED 1X1")
    point(app, paste, "move", -4, 4)
    assert page.preview_selection() == old
    assert "ONLY FITS" not in app.status_text()
    point(app, paste, "up", -4, 4)
    assert not app.dirty


def test_play_in_song_needs_time_left_or_a_loop_for_an_empty_clip(app):
    app.new_project()
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_RETURN)
    sound = app.screens["sound"]
    sound.insert(24)
    tap(app, app.top_bar.back)
    key(app, pyxel.KEY_END)
    key(app, pyxel.KEY_RETURN)
    assert not sound.sound().notes and not sound.song_button.enabled
    key(app, pyxel.KEY_L)
    assert sound.song_button.enabled
    key(app, pyxel.KEY_RETURN, control=True)
    assert sound.in_song
    key(app, pyxel.KEY_SPACE)
    assert not sound.in_song


def test_paste_scope_includes_the_last_overwritten_tile_in_another_image(app):
    app.new_project()
    image = app.screens["image"]
    pyxel.tilemaps[0].imgsrc = 1
    pyxel.tilemaps[0].cls((2, 0))
    image.index.value = 1
    image.view.selection = (16, 0, 16, 8)
    image.edit_selection("copy")
    image.view.selection = (8, 0, 8, 8)
    app.update([])
    assert image.tile_hint.text == "TILE 1,0"
    point(app, image.actions["paste"], "down", 4, 4)
    assert image.tile_hint.text == "65536 CELLS IN MAP 0"
    point(app, image.actions["paste"], "up", -4, 4)
    assert image.tile_hint.text == "TILE 1,0" and not app.dirty


@pytest.mark.parametrize("length", [1, 2])
def test_correcting_the_end_replays_the_change_and_keeps_typing_after_it(app, length):
    app.new_project()
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_RETURN)
    page = app.screens["sound"]
    page.insert(24)
    for _ in range(length):
        page.insert(26)
    for _ in range(length):
        key(app, pyxel.KEY_LEFT, shift=True)
    page.insert(28)
    assert page.playback_step() == 1
    assert page.roll.caret == 1 + length
    key(app, pyxel.KEY_SPACE, shift=True)
    assert page.roll.playhead == 1
    key(app, pyxel.KEY_SPACE)
    key(app, pyxel.KEY_RETURN, control=True)
    assert page.roll.playhead == 1
    key(app, pyxel.KEY_SPACE)
    tap(app, page.rest)
    assert list(page.sound().notes) == [24] + [28] * length + [-1]
    assert page.playback_step() == 0


def test_first_note_and_play_in_song_in_the_same_frame(app):
    app.new_project()
    app.switch("music")
    app.update([])
    key(app, pyxel.KEY_RETURN)
    app.update(
        [
            raw_event("key_down", key=pyxel.KEY_Z),
            raw_event("key_down", key=pyxel.KEY_RETURN),
            raw_event("key_up", key=pyxel.KEY_RETURN),
            raw_event("key_up", key=pyxel.KEY_Z),
            raw_event("key_down", key=pyxel.KEY_RETURN, control=True),
            raw_event("key_up", key=pyxel.KEY_RETURN, control=True),
        ]
    )
    assert app.screens["sound"].in_song
    key(app, pyxel.KEY_SPACE)


def test_paste_correction_and_redo_replay_the_same_step_until_explicit_seek(app):
    app.new_project()
    app.switch("sound")
    page = app.screens["sound"]
    page.insert(24)
    page.insert(26)
    page.roll.selection = (0, 0)
    key(app, pyxel.KEY_C, control=True)
    page.roll.selection = (1, 1)
    key(app, pyxel.KEY_V, control=True)
    assert page.playback_step() == 1 and page.roll.caret == 2
    key(app, pyxel.KEY_Z, control=True)
    assert list(page.sound().notes) == [24, 26]
    key(app, pyxel.KEY_Y, control=True)
    assert list(page.sound().notes) == [24, 24]
    assert page.playback_step() == 1 and page.roll.caret == 2
    key(app, pyxel.KEY_END)
    assert page.playback_step() == 0


@pytest.mark.parametrize("unchanged", [True, False])
def test_resume_music_inside_a_rest_only_if_it_is_still_there(app, unchanged):
    app.new_project()
    pyxel.sounds[0].notes[:] = [-1] * 32
    pyxel.sounds[0].speed = 30
    pyxel.sounds[1].set("c2" * 16, "s", "6", "n", 30)
    pyxel.musics[0].seqs[:] = [[1] * 4, [0, 1, 1], [0]]
    app.switch("music")
    music = app.screens["music"]
    music.zoom.value = "2X"
    app.update([])
    lane = music.lanes[1]
    for kind in ("down", "up"):
        point(app, lane, kind, 65, 6)
    assert lane.rest_step == 16
    music.index.value = 1
    if not unchanged:
        pyxel.sounds[0].notes[0] = 24
    music.index.value = 0
    app.update([])
    if not unchanged:
        assert lane.rest_step is None and lane.selection is None
        return
    assert music._playback_start() == 480 and music.rest_steps.value == 16
    music.insert(1)
    assert lane.times == [0, 480, 960, 1440, 1920]
    assert music.bank_data()[2] == (0,)
    music.undo()
    assert lane.rest_step == 16 and not app.dirty


def test_place_in_shared_rest_keeps_both_edges_and_reuses_detached_gaps(app):
    app.new_project()
    pyxel.sounds[0].notes[:] = [-1] * 16
    pyxel.sounds[0].speed = 15
    pyxel.sounds[1].set("c2" * 4, "t", "6", "n", 15)
    pyxel.musics[0].seqs[:] = [[0, 1], [0]]
    app.switch("music")
    app.update([])
    music = app.screens["music"]
    lane = music.lanes[0]
    music.zoom.value = "1X"
    app.update([])
    for _ in range(2):
        for kind in ("down", "up"):
            point(app, lane, kind, 5, 6)
        assert lane.rest_step == 4 and music._playback_start() == 60
        assert "NEW SOUND: HERE ONLY" in music.shelf.caption.text
        assert "SOUND 00: ALL 2 CLIPS" in music.shelf.caption.text
        previous = list(pyxel.sounds[2].notes)
        music.insert(1)
        assert music.bank_data() == ((2, 1, 3, 1), (0,))
        assert lane.times == [0, 60, 120, 240, 300]
        assert list(pyxel.sounds[0].notes) == [-1] * 16
        assert lane.rest_step == 0
        music.undo()
        assert lane.rest_step == 4 and list(pyxel.sounds[2].notes) == previous
        music.redo()
        lane.selection = (0, 2)
        music.insert(0)
        assert music.bank_data() == ((0, 1), (0,))
    for kind in ("down", "up"):
        point(app, lane, kind, 15, 6)
    music.insert(1)
    assert lane.rest_step == 14 and lane.times == [0, 240, 300]
    tap(app, music.whole)
    music.insert(1)
    assert music.bank_data() == ((1, 1), (0,))


def test_rest_caret_guides_scroll_playback_and_fixed_length_entry(app):
    app.new_project()
    pyxel.sounds[0].notes[:] = [-1] * 1000
    pyxel.sounds[0].speed = 15
    pyxel.sounds[1].set("d2", "s", "3", "n", 15)
    pyxel.musics[0].seqs[:] = [[0, 1]]
    app.switch("music")
    app.update([])
    music, sound = app.screens["music"], app.screens["sound"]
    music.zoom.value = "1X"
    lane = music.lanes[0]
    tap(app, lane)
    music.rest_steps.step(998 - lane.rest_step)
    app.update([])
    assert music._playback_start() == 998 * 15
    assert 0 < 999 - music.lanes_view.scroll_x < music.lanes_view.view_width
    tap(app, music.create)
    assert music.pending and sound.roll.caret == 0 and sound.roll.replace
    app.go_back()
    assert lane.rest_step == 998 and music.bank_data() == ((0, 1),)
    app.update([])
    tap(app, music.create)
    for pitch in [17, 18, 19]:
        sound.insert_note(pitch)
    assert list(sound.sound().notes) == [17, 18]
    tap(app, sound.roll)
    for kind in ("down", "up"):
        point(app, sound.roll, kind, 3 * sound.roll.pitch + 2, 5)
    assert len(sound.sound().notes) == 2
    sound.roll.selection = (0, 0)
    sound._clipboard = "note", [20, 21]
    sound.edit_steps("paste")
    assert len(sound.sound().notes) == 2
    app.go_back()
    assert lane.times[-2] == 15000


@pytest.mark.parametrize(
    "sequence, action, result",
    [([0, 1, 2], "MOVE RIGHT", (0, 2, 1)), ([0, 0, 0], "REPEAT", (0, 0, 0, 0))],
)
def test_arrange_opens_on_a_change_and_enter_applies_its_preview(
    app, sequence, action, result
):
    app.new_project()
    for i in range(3):
        pyxel.sounds[i].set("c2", "t", "5", "n", 15)
    pyxel.musics[0].set(sequence)
    app.switch("music")
    music = app.screens["music"]
    music.lanes[0].selection = (1, 1)
    app.update([])
    tap(app, music.arrange_button)
    dialog = app._state().modal
    assert dialog.actions[action].latched and dialog.ok_enabled
    assert dialog.after.text == " ".join(f"{i:02d}" for i in result)
    key(app, pyxel.KEY_RETURN)
    assert app._state().modal is None and music.bank_data()[0] == result


def test_multi_channel_arrangement_matches_time_and_undoes_together(app):
    app.new_project()
    for i, steps in enumerate((4, 2, 2, 3)):
        pyxel.sounds[i].set("c2" * steps, "t", "5", "n", 15)
    pyxel.musics[0].seqs[:] = [[0, 1], [2, 2, 1], [3, 3]]
    app.switch("music")
    key(app, pyxel.KEY_HOME)
    music = app.screens["music"]
    before = music.bank_data()
    tap(app, music.arrange_button)
    dialog = app._state().modal
    assert not dialog.actions["MOVE LEFT"].enabled
    assert dialog.actions["MOVE RIGHT"].latched
    assert (dialog.before.text, dialog.after.text) == ("00 01", "01 00")
    tap(app, dialog.actions["REPEAT"])
    assert dialog.after.text == "00 00 01" and music.bank_data() == before
    assert dialog.before.highlight is None and dialog.after.highlight == (3, 2)
    tap(app, dialog.actions["MOVE RIGHT"])
    tap(app, dialog.buttons[1])
    tap(app, dialog.buttons[2])
    assert not dialog.ok_enabled and "CH2" in dialog.summary.text
    tap(app, dialog.buttons[2])
    tap(app, dialog.ok_button)
    after = ((1, 0), (1, 2, 2), (3, 3))
    assert music.bank_data() == after
    key(app, pyxel.KEY_Z, control=True)
    assert music.bank_data() == before
    key(app, pyxel.KEY_Y, control=True)
    assert music.bank_data() == after


@pytest.mark.parametrize("action", ["REST TO END", "REPEAT TO END", "INSERT REST"])
def test_arrange_channels_preserves_stored_tail_and_undoes_rests(app, action):
    app.new_project()
    for i in range(3):
        pyxel.sounds[i].set("d2", "t", "5", "n", 15)
    pyxel.musics[0].seqs[:] = [[0, 1], [2], [2] * 4, [], [0]]
    app.switch("music")
    key(app, pyxel.KEY_HOME)
    music = app.screens["music"]
    before = music.bank_data()
    tap(app, music.arrange_button)
    dialog = app._state().modal
    tap(app, dialog.actions[action])
    tap(app, dialog.buttons[1])
    tap(app, dialog.ok_button)
    after = music.bank_data()
    assert after[2:] == before[2:]
    if action == "REPEAT TO END":
        assert after[:2] == ((0, 1, 0, 1), (2, 2, 2, 2))
    elif action == "REST TO END":
        assert after[:2] == ((0, 1, 3), (2, 4))
        assert list(pyxel.sounds[3].notes) == [-1] * 2
        assert list(pyxel.sounds[4].notes) == [-1] * 3
    else:
        assert after[:2] == ((3, 0, 1), (3, 2))
        assert list(pyxel.sounds[3].notes) == [-1] * 16
    music.undo()
    assert music.bank_data() == before and not pyxel.sounds[3].notes
    music.redo()
    assert music.bank_data() == after


def test_open_long_clip_at_time_and_inspect_looped_accompaniment(app):
    app.new_project()
    pyxel.sounds[0].set("c2" * 384, "s", "5", "n", 20)
    pyxel.sounds[1].set("f0a4", "n", "62", "f", 20)
    pyxel.musics[0].set([0], [1])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    music.zoom.value = "1/2X"
    music.act("loop")
    app.update([])
    for contact in (1, 2):
        for kind in ("down", "up"):
            point(app, music.lanes[0], kind, 193, 6, contact)
    app.update([])
    assert app.current == "sound" and sound.playback_step() == 288
    assert (
        0
        <= 288 * sound.roll.pitch - sound.roll_view.scroll_x
        < sound.roll_view.view_width
    )
    assert "CH1: F0" in sound.shelf.caption.text
    sound.act("loop")
    app.update([])
    assert "CH1: -" in sound.shelf.caption.text and not music.looping


@pytest.mark.parametrize("swap", [False, True])
def test_move_notes_carries_repeating_rows_and_retains_unused_values(app, swap):
    app.new_project()
    pyxel.sounds[0].set("f0ra4r", "nt", "662254", "f", 20)
    app.switch("sound")
    sound = app.screens["sound"]
    sound.roll.selection = (0, 0)
    before = sound.bank_data()
    sound.move_notes(2, swap=swap)
    assert sound.bank_data() == (
        20,
        (57, -1, 5, -1) if swap else (-1, 57, 5, -1),
        (3, 0) if swap else (0, 3, 3, 0),
        (2, 6, 6, 2, 5, 4) if swap else (6, 2, 6, 2, 5, 4),
        (3,),
    )
    assert sound.roll.selection == (2, 2)
    sound.undo()
    assert sound.bank_data() == before and sound.roll.selection == (0, 0)


def test_muted_note_explains_the_repeating_volume_without_changing_it(app):
    app.new_project()
    app.switch("sound")
    app.update([])
    page = app.screens["sound"]
    page.sound().volumes[:] = [7, 0]
    page.write(0, [24, 24])
    page.write(2, [-1])
    assert "VOLUME 0" not in app.status_text()
    page.write(3, [28])
    assert "VOLUME 0 AT STEP 3" in app.status_text()
    assert list(page.sound().volumes) == [7, 0]
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    roll = page.roll
    left, top = roll.screen_origin
    x = left + roll.pitch // 2
    y = top + 1 + (roll.top - 24) * roll.row + roll.row // 2
    assert frame.pget(x, y) == frame.pget(x + roll.pitch, y - roll.row // 2)
    assert frame.pget(x, y) != frame.pget(x + roll.pitch, y)
    page.roll.selection = (3, 3)
    page.set_notes("volume", 5)
    assert list(page.sound().volumes) == [7, 0, 7, 5]


def test_music_opens_existing_notes_for_correction_and_empty_clips_for_writing(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2", "t", "6", "n", 15)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    key(app, pyxel.KEY_HOME)
    tap(app, music.create)
    assert sound.roll.replace and sound.roll.caret == 0
    sound.insert_note(31)
    tap(app, app.top_bar.back)
    assert list(pyxel.sounds[0].notes) == [24, 26]
    assert list(pyxel.sounds[1].notes) == [31, 26]
    assert music.lanes[0].times == [0, 30, 60]
    key(app, pyxel.KEY_END)
    tap(app, music.create)
    assert not sound.roll.replace
    sound.insert_note(33)
    assert list(sound.sound().notes) == [33]


def test_edit_copy_keeps_replace_mode_and_the_next_clip_on_time(app):
    app.new_project()
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 20)
    pyxel.musics[0].set([0, 0])
    app.switch("music")
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RETURN)
    sound = app.screens["sound"]
    assert sound.roll.replace
    key(app, pyxel.KEY_HOME)
    key(app, pyxel.KEY_RIGHT)
    tap(app, sound.copy_button)
    sound.insert_note(31)
    assert list(sound.sound().notes) == [24, 31, 28, 29]
    assert list(pyxel.sounds[0].notes) == [24, 26, 28, 29]
    app.go_back()
    assert app.screens["music"].lanes[0].times == [0, 80, 160]


@pytest.mark.parametrize("action", ["cut", "delete", "backspace"])
def test_replacing_notes_keeps_following_parts_in_time(app, action):
    app.new_project()
    pyxel.sounds[0].set("r" * 8, "ts", "765", "nv", 15)
    pyxel.sounds[1].set("d2", "t", "7", "n", 15)
    pyxel.musics[0].set([0, 1], [0, 1])
    app.switch("music")
    app.update([])
    music, sound = app.screens["music"], app.screens["sound"]
    lane = music.lanes[0]
    for kind in ("down", "up"):
        point(app, lane, kind, 1 + lane.pitch // 2, 5)
    for code in (pyxel.KEY_DOWN, pyxel.KEY_UP):
        key(app, code)
        assert music._playback_start() == 60
    key(app, pyxel.KEY_RETURN)
    assert sound.roll.caret == 4 and sound.roll.replace
    app.go_back()
    music.new_sound()
    sound.insert_note(30)
    sound.insert_note(31)
    sound.roll.caret = 2 if action == "backspace" else 1
    sound.edit_steps(action)
    assert list(sound.sound().notes) == [30, -1, -1, -1]
    assert list(sound.sound().volumes) == [6, 5, 7]
    assert list(pyxel.sounds[0].notes) == [-1] * 8
    app.step_history(False)
    assert list(sound.sound().notes) == [30, 31, -1, -1]
    app.step_history(True)
    assert lane.times[-2] == music.lanes[1].times[-2] == 120


def test_hold_fills_only_the_remaining_rest_and_preserves_its_pattern(app):
    app.new_project()
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(5)]
    pyxel.sounds[0].set("r" * 8, "st", "765", "nv", 15)
    pyxel.sounds[1].set("d2", "t", "5", "n", 15)
    pyxel.musics[0].set([0, 1], [0, 1])
    app.switch("music")
    app.update([])
    music = app.screens["music"]
    lane = music.lanes[0]
    lane.caret, lane.selection, lane.rest_step = 0, (0, 0), 2
    grid = music.shelf.shelf
    x, y, _, _ = grid.cell_rect(1)
    point(app, grid, "down", x + 4, y + 4)
    for _ in range(app.theme.hold_frames + 8 * app.theme.repeat_frames):
        app.update([])
    point(app, grid, "up", x + 4, y + 4)
    assert lane.times[-2] == 120
    assert music.bank_data()[0][1:] == (1,) * 7
    music.undo()
    assert lane.rest_step == 0
    assert list(pyxel.sounds[music.bank_data()[0][-2]].volumes) == [6, 5, 7]
    music.insert(1)
    assert music.bank_data()[0][1:] == (1,) * 7


def test_undo_rest_creation_does_not_reassign_an_original_sound(app):
    app.new_project()
    pyxel.sounds[0].set("r" * 8, "", "", "", 15)
    pyxel.sounds[1].set("c2", "s", "6", "n", 15)
    pyxel.sounds[2].set("r" * 7, "", "", "", 15)
    pyxel.musics[0].set([0, 1])
    app.switch("sound")
    sound = app.screens["sound"]
    sound.index.value = 2
    sound.edit_bank("cut")
    app.switch("music")
    music = app.screens["music"]
    lane = music.lanes[0]
    lane.caret, lane.selection, lane.rest_step = 0, (0, 0), 0
    music.insert(1)
    assert music.bank_data()[0] == (1, 2, 1)
    app.step_history(False)
    app.step_history(False)
    assert not app.dirty
    app.switch("music")
    lane.caret, lane.selection, lane.rest_step = 0, (0, 0), 1
    music.insert(1)
    assert 2 not in music.bank_data()[0]
    assert list(pyxel.sounds[2].notes) == [-1] * 7


def test_repeat_only_the_tail_then_make_room_without_moving_the_next_clip(app):
    app.new_project()
    for i, length in enumerate((2, 1, 1, 2, 8)):
        pyxel.sounds[i].set("d2" * length, "s", "3", "n", 15)
    pyxel.musics[0].set([0, 1, 2], [0, 3], [4], [], [1])
    app.switch("music")
    app.update([])
    music = app.screens["music"]
    lane = music.lanes[0]
    lane.caret, lane.selection = 1, (1, 2)
    before = music.bank_data()
    for action in ("REPEAT TO END", "REPEAT"):
        tap(app, music.arrange_button)
        dialog = app._state().modal
        tap(app, dialog.actions[action])
        if action == "REPEAT":
            dialog.copies.step(1)
        else:
            assert dialog.scope.visible and dialog.scope.value == "SELECTION"
        tap(app, dialog.buttons[1])
        tap(app, dialog.ok_button)
        repeated = music.bank_data()
        assert repeated == ((0, 1, 2, 1, 2, 1, 2), (0, 3, 3, 3), (4,), (), (1,))
        music.undo()
        assert music.bank_data() == before
    music.redo()
    tap(app, music.arrange_button)
    dialog = app._state().modal
    tap(app, dialog.actions["MAKE REST"])
    tap(app, dialog.buttons[1])
    tap(app, dialog.ok_button)
    assert music.bank_data()[0][-2:] == (1, 2)
    assert lane.rest_step == 0
    assert lane.times[-1] == music.lanes[1].times[-1] == 120
    music.undo()
    assert music.bank_data() == repeated


def test_sound_ruler_and_paste_rows_preserve_notes_speed_and_cursor(app):
    app.new_project()
    pyxel.sounds[0].set("c2", "ps", "642", "nv", 12)
    pyxel.sounds[1].set("d2" * 128, "t", "3", "n", 20)
    app.switch("sound")
    sound = app.screens["sound"]
    sound.edit_bank("copy")
    sound.index.value = 1
    app.update([])
    key(app, pyxel.KEY_END)
    before = sound.bank_data()
    ruler = sound.ruler
    step = (ruler.scroll_x + 36) // ruler.pitch
    assert step > 0
    for kind in ("down", "up"):
        point(app, ruler, kind, 36, 3)
    assert sound.roll.caret == step and sound.bank_data() == before
    tap(app, sound.bank_button)
    tap(app, app._state().layers[-1].popup.items[-1])
    assert sound.bank_data() == before[:2] + ((2, 1), (6, 4, 2), (0, 2))
    assert sound.roll.caret == step
    app.step_history(False)
    assert sound.bank_data() == before and sound.roll.caret == step
