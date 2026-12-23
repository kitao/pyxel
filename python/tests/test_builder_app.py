import pytest
import pyxel
from pyxel.builder import app as builder_app
from pyxel.builder import sample
from pyxel.builder.ui import raw_event


@pytest.fixture
def app(monkeypatch):
    colors = list(pyxel.colors)
    monkeypatch.setattr(pyxel, "init", lambda *args, **kw: None)
    monkeypatch.setattr(sample, "load", lambda: None)
    app = builder_app.App()
    app.update([])
    yield app
    pyxel.colors[:] = colors


def test_run_gives_pyxel_separate_update_and_draw(app, monkeypatch):
    calls = []
    monkeypatch.setattr(
        pyxel.pyxel_binding,
        "_defer_builder_exit",
        lambda enabled: calls.append(enabled),
    )
    monkeypatch.setattr(pyxel, "run", lambda update, draw: calls.append((update, draw)))
    app.run()
    assert calls == [True, (app.update, app.draw)]


def test_window_bars_center_their_ink_and_preserve_the_editing_area(app):
    top, status = app.top_bar, app.status_bar
    frame = pyxel.Image(app.width, app.height)
    theme = app.theme

    def margins(left, right, start, stop):
        rows = [
            y
            for y in range(start, stop)
            if any(frame.pget(x, y) != theme.face for x in range(left, right))
        ]
        return rows[0] - start, stop - rows[-1] - 1

    app.show_message("HELP")
    status.screen_status = lambda: "SOUND 01"
    app.draw(frame)
    # Exclude the separator lines. Count the shadow as part of the raised button.
    x = top.open.screen_origin[0]
    assert margins(x, x + top.open.width, 0, top.height - 1) == (3, 3)
    right = app.width - theme.panel_gap
    assert margins(right - top.logo.width, right, 0, top.height - 1) == (3, 3)
    for left, end in ((theme.panel_gap, 100), (app.width - 100, right)):
        assert margins(left, end, status.y + 1, app.height) == (4, 4)

    status.screen_status = lambda: "音楽と画像のテスト.pyxres"
    app.draw(frame)
    assert margins(theme.panel_gap, 200, status.y + 1, app.height) == (1, 1)
    assert app.screens["image"].view.view.viewport.screen_rect[2:] == (256, 256)
    assert all(screen.height == 315 for screen in app.screens.values())


def test_status_bar_keeps_the_result_visible_beside_a_long_selection(app):
    status = app.status_bar
    result = "CLIPPED TO 20X20  TILE 15,12 OUTSIDE IMAGE 1  FLAGS CHANGED IN 400 CELLS"
    app.show_message(result)

    def draw(left):
        status.screen_status = lambda: left
        frame = pyxel.Image(app.width, app.height)
        app.draw(frame)
        return frame

    full = draw("TILEMAP 1   SELECTION 236,236  20X20 CELLS   TILE 15,12")
    short = draw("TILEMAP 1")
    start = app.width - app.theme.panel_gap - app.theme.text_width(result)
    for y in range(status.y, app.height):
        for x in range(start, app.width):
            assert full.pget(x, y) == short.pget(x, y)


def test_status_bar_drops_a_hint_that_would_be_cut_mid_sentence(app):
    app.show_message("SAVE (CTRL+S)  " + "A" * 60 + ".pyxres")
    full = pyxel.Image(app.width, app.height)
    short = pyxel.Image(app.width, app.height)
    app.status_bar.screen_status = lambda: (
        "TILEMAP 0   PICK A TILE ON THE RIGHT TO DRAW"
    )
    app.draw(full)
    app.status_bar.screen_status = lambda: "TILEMAP 0"
    app.draw(short)
    assert bytes(full.data_ptr()) == bytes(short.data_ptr())


def test_tabs_cycle_through_the_four_editors(app):
    order = ["image", "tilemap", "sound", "music"]
    assert [tab.tab_name for tab in app.top_bar.tabs.tabs] == order
    for name in order[1:] + order[:1]:
        key(app, pyxel.KEY_RIGHT, alt=True)
        assert app.current == name
    key(app, pyxel.KEY_LEFT, alt=True)
    assert app.current == "music"


def test_the_open_menu_reaches_import_from_the_keyboard(app):
    app.top_bar.open.request_focus()
    key(app, pyxel.KEY_DOWN)
    assert app.top_bar.open.menu.is_open
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_RETURN)
    assert app.current == "import"


def test_back_returns_from_the_sound_to_the_same_music_and_clip(app):
    app.switch("music")
    music = app.screens["music"]
    music.index.value = 1
    music.insert(7)
    music.lanes[0].selection = (0, 0)
    music.open_selected()
    assert app.current == "sound" and app.screens["sound"].index.value == 7
    app.top_bar.back.activate()
    assert app.current == "music" and music.index.value == 1
    assert music.selected() == (0, (0, 0)) and not app.top_bar.back.visible
    music.undo()


def test_tab_keys_from_import_step_from_the_screen_it_was_opened_on(app):
    app.switch("sound")
    app.top_bar.open.dispatch("select", "import")
    key(app, pyxel.KEY_RIGHT, alt=True)
    assert app.current == "music"


def test_import_returns_to_the_editor_it_was_opened_from(app):
    app.switch("tilemap")
    app.top_bar.open.dispatch("select", "import")
    assert app.current == "import"
    app.go_back_from_import()
    assert app.current == "tilemap"


@pytest.fixture
def canvases(app):
    images, maps = list(pyxel.images), list(pyxel.tilemaps)
    try:
        pyxel.images[:] = [pyxel.Image(32, 32), pyxel.Image(32, 32)]
        pyxel.tilemaps[:] = [pyxel.Tilemap(16, 16, 0)]
        app.update([])
        yield app
    finally:
        pyxel.images[:] = images
        pyxel.tilemaps[:] = maps


def point(app, kind, x, y, *, device="mouse"):
    view = app.screens[app.current].view
    ox, oy = view.screen_origin
    app.update(
        [
            raw_event(
                "pointer_" + kind,
                ox + x * view.unit + 1,
                oy + y * view.unit + 1,
                device=device,
                pointer_id=(device, 1),
                button=pyxel.MOUSE_BUTTON_LEFT,
            )
        ]
    )


def key(app, code, **mods):
    app.update(
        [raw_event("key_down", key=code, **mods), raw_event("key_up", key=code, **mods)]
    )


@pytest.mark.parametrize("name", ["sound", "music"])
def test_l_toggles_the_loop_as_its_hint_says(app, name):
    app.switch(name)
    screen = app.screens[name]
    looping = screen.looping
    key(app, pyxel.KEY_L)
    assert screen.looping is not looping
    assert screen.transport.buttons["loop"].latched == screen.looping


@pytest.fixture
def sound(app):
    original = list(pyxel.sounds)
    try:
        pyxel.sounds[0] = pyxel.Sound()
        pyxel.sounds[1] = pyxel.Sound()
        app.switch("sound")
        screen = app.screens["sound"]
        screen.index.value = 0
        app.update([])
        yield screen
    finally:
        pyxel.stop()
        pyxel.sounds[:] = original


def test_piano_keys_audition_until_enter_inserts_and_advances(app, sound):
    loop = sound.transport.buttons["loop"]
    loop.request_focus()
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    assert sound.keys.lit == 24 and pyxel.play_pos(3) is not None
    assert not app.dirty and not pyxel.sounds[0].notes

    key(app, pyxel.KEY_RETURN)
    assert not sound.looping and sound.roll.caret == 1
    app.update([raw_event("key_down", key=pyxel.KEY_A)])
    assert pyxel.play_pos(3) is None
    key(app, pyxel.KEY_KP_ENTER)
    app.update([raw_event("key_up", key=pyxel.KEY_A)])
    assert sound.keys.lit == 24
    key(app, pyxel.KEY_PAGEUP)
    assert sound.keys.lit == 36
    key(app, pyxel.KEY_RETURN)
    app.update([raw_event("cancel")])
    assert sound.keys.lit is None and pyxel.play_pos(3) is None
    key(app, pyxel.KEY_RETURN)
    assert list(pyxel.sounds[0].notes) == [24, -1, 36]
    assert sound.roll.caret == 3 and app.dirty


@pytest.mark.parametrize("folded", [False, True])
def test_piano_faces_seams_and_roll_cover_the_same_pitches(app, sound, folded):
    sound.shelf.folded = folded
    app.update([])
    keys, roll, view = sound.keys, sound.roll, sound.roll_view
    frame = pyxel.Image(app.width, app.height)
    x, y = keys.screen_origin
    x += 10  # Octave labels and gap
    assert keys.width == 29 and view.viewport.screen_origin[0] == x + 19 + 2
    rest_x, rest_y, rest_width, _ = sound.rest_label.screen_rect
    assert rest_x + rest_width // 2 == x + 9
    assert rest_y >= y + keys.height + 1
    row = roll.row
    assert (row, keys.height) == ((3, 180) if folded else (5, 120))

    # Each octave consists of two mirror-symmetric groups of white keys,
    # separated by the F/E seam. The last C ends on the frame itself.
    span = row * 12
    split = 21 if folded else 35
    for first in [0] if folded else [3, 2, 1, 0]:
        scroll = 0 if folded else (3 - first) * span
        view.scroll_to(0, scroll)
        app.update([])
        app.draw(frame)
        assert view.scroll_y == scroll
        assert roll.height >= scroll + view.view_height
        assert roll.at(2, scroll + keys.height + 1)[1] == -1
        # The time grid reaches the lower frame through the empty rest row.
        left, top, _, height = view.viewport.screen_rect
        divider = top + 1 + keys.height
        assert frame.pget(left + 2, divider) == app.theme.muted
        assert rest_y + app.theme.text_height // 2 == (divider + top + height - 1) // 2
        assert top + height - 1 - divider >= row + 3
        for step, color in ((4, app.theme.muted), (16, app.theme.secondary)):
            for dy in range(1, height - 1):
                assert frame.pget(left + step * roll.pitch, top + dy) == color
        for top in range(0, keys.height, span):
            lines = [
                [frame.pget(x + dx, y + top + dy) for dx in range(19)]
                for dy in range(span)
            ]
            for group in (lines[:split], lines[split + 1 : -1]):
                assert group == group[::-1]
            assert lines[split][1:18] == [app.theme.muted] * 17
            edge = app.theme.ink if top + span == keys.height else app.theme.muted
            assert lines[-1] == [app.theme.ink] + [edge] * 17 + [app.theme.ink]
            for dy, line in enumerate(lines):
                note = 59 - (scroll + top + dy) // row
                assert roll.at(2, scroll + top + dy + 1)[1] == note
                black = note % 12 in (1, 3, 6, 8, 10)
                offset = dy % row
                for dx in range(1, 18):
                    expected = note
                    if black:
                        if dx < 11:
                            assert line[dx] == app.theme.ink
                        else:
                            expected += 1 if offset <= row // 2 else -1
                            assert line[dx] == (
                                app.theme.muted
                                if offset == row // 2
                                else app.theme.face
                            )
                    elif dy not in (split, span - 1):
                        assert line[dx] == app.theme.face
                    assert keys.note_at(10 + dx, top + dy) == expected
        assert keys.note_at(13, keys.height - 1) == first * 12


@pytest.mark.parametrize("zoom,pitch", [("1X", 4), ("2X", 8), ("4X", 16)])
def test_chromatic_notes_fill_exactly_the_matching_key_rows(app, sound, zoom, pitch):
    keys, view = sound.keys, sound.roll_view
    frame = pyxel.Image(app.width, app.height)
    sound.zoom.value = zoom
    for folded, row, count in ((False, 5, 24), (True, 3, 60)):
        sound.shelf.folded = folded
        app.update([])
        x, y = view.viewport.screen_origin
        assert keys.screen_origin[1] == y + 1
        for first in [0] if folded else [36, 24, 12, 0]:
            for start in range(0, count, 24):
                notes = list(reversed(range(first, first + count)))[start : start + 24]
                sound.sound().notes[:] = notes
                view.scroll_to(0, (60 - first - count) * row)
                app.update([])
                app.draw(frame)
                for col, note in enumerate(notes):
                    center = x + col * pitch + pitch // 2
                    top = (start + col) * row
                    pixels = [
                        dy
                        for dy in range(keys.height)
                        if frame.pget(center, y + 1 + dy) == 8
                    ]
                    assert pixels == list(range(top, top + row))
                    width = {4: 3, 8: 5 if folded else 7, 16: 7 if folded else 9}[pitch]
                    inset = (pitch + 1 - width) // 2
                    ink = [
                        dx
                        for dx in range(1, pitch)
                        if frame.pget(x + col * pitch + dx, y + 1 + top) == 8
                    ]
                    assert ink == list(range(inset, inset + width))
                    for dy in pixels:
                        assert keys.note_at(13, dy) == note
                        assert sound.roll.at(
                            col * pitch + pitch // 2, view.scroll_y + 1 + dy
                        ) == (col, note)


@pytest.mark.parametrize("zoom", ["1X", "2X", "4X"])
def test_pitches_outside_the_roll_are_distinct_from_rests(app, sound, zoom):
    sound.sound().notes[:] = [24, 59, 0, -1]
    sound.zoom.value = zoom
    app.update([])
    roll, view = sound.roll, sound.roll_view
    view.scroll_to(0, 24 * roll.row)
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y = view.viewport.screen_origin
    for step, edge, direction, actual, target in (
        (1, 1, 1, "B4", "B2"),
        (2, roll.pitch_height, -1, "C0", "C1"),
    ):
        center = step * roll.pitch + roll.pitch // 2
        for depth, expected in enumerate(([], [0], [-1, 0, 1])):
            assert [
                dx
                for dx in (-1, 0, 1)
                if frame.pget(x + center + dx, y + edge + depth * direction)
                == roll.theme.secondary
            ] == expected
        roll.tool = "select"
        assert (
            roll.hint_at(center, view.scroll_y + edge)
            == f"STEP {step}  {actual}  DRAG TO SELECT"
        )
        roll.tool = "pencil"
        assert f"{actual} TO {target}" in roll.hint_at(center, view.scroll_y + edge)
        assert roll.at(center, view.scroll_y + edge) == (step, 35 if step == 1 else 12)
    roll.tool = "select"
    assert "REST" in roll.hint_at(3 * roll.pitch + 1, view.scroll_y + 1)


def test_disabled_write_explains_its_prerequisite_without_inserting(app, sound):
    x, y = sound.write_note.screen_origin
    app.update([raw_event("pointer_move", x + 3, y + 3)])
    assert not sound.write_note.enabled
    assert app.status_text() == "CLICK A PIANO KEY FIRST"
    for kind in ("pointer_down", "pointer_up"):
        app.update([raw_event(kind, x + 3, y + 3, button=pyxel.MOUSE_BUTTON_LEFT)])
    assert not sound.sound().notes and not app.dirty
    app.update([raw_event("pointer_move", 0, 0)])
    assert app.status_text() != "CLICK A PIANO KEY FIRST"


def test_right_scrollbar_and_keyboard_play_the_same_two_octaves(app, sound):
    keys, view = sound.keys, sound.roll_view
    x, y = view.vbar.screen_origin
    view.scroll_to(0, 0)
    app.update(
        [raw_event("pointer_down", x + 2, y + 3, button=pyxel.MOUSE_BUTTON_LEFT)]
    )
    for dy, low in [(0, 36), (26, 24), (52, 12), (78, 0)]:
        app.update([raw_event("pointer_move", x + 2, y + 3 + dy)])
        assert keys.note_at(13, 0) == low + 23
        assert keys.note_at(13, keys.height - 1) == low
        for offset, letter in enumerate("ZSXDCVGBHNJMQ2W3ER5T6Y7U"):
            code = getattr(pyxel, "KEY_" + letter)
            app.update([raw_event("key_down", key=code)])
            assert keys.lit == sound.held_note() == low + offset
            assert keys.note_at(13, (23 - offset) * 5 + 2) == low + offset
            app.update([raw_event("key_up", key=code)])
    app.update([raw_event("pointer_up", x + 2, y + 81, button=pyxel.MOUSE_BUTTON_LEFT)])
    assert not sound.sound().notes and not app.dirty


def test_scrolling_a_held_key_writes_the_pitch_now_under_the_pointer(app, sound):
    keys = sound.keys
    x, y = keys.screen_origin
    app.update(
        [raw_event("pointer_down", x + 13, y + 1, button=pyxel.MOUSE_BUTTON_LEFT)]
    )
    assert keys.held == 47
    app.update([raw_event("wheel", x + 13, y + 1, dy=-1)])
    assert keys.held == keys.lit == 35
    key(app, pyxel.KEY_RETURN)
    app.update([raw_event("pointer_up", x + 13, y + 1, button=pyxel.MOUSE_BUTTON_LEFT)])
    assert list(sound.sound().notes) == [35]
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    assert keys.lit == 12
    app.update([raw_event("wheel", x + 13, y + 1, dy=1)])
    assert keys.lit == 24
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])


@pytest.mark.parametrize("note", [0, 59])
def test_reopening_the_shelf_keeps_the_written_note_playable(app, sound, note):
    sound.shelf.folded = True
    app.update([])
    x, y = sound.roll_view.viewport.screen_origin
    app.update(
        [
            raw_event(
                kind, x + 3, y + 2 + (59 - note) * 3, button=pyxel.MOUSE_BUTTON_LEFT
            )
            for kind in ("pointer_down", "pointer_up")
        ]
    )
    assert list(sound.sound().notes) == [note]
    sound.shelf.folded = False
    app.update([])
    code = pyxel.KEY_Z if note == 0 else pyxel.KEY_U
    app.update([raw_event("key_down", key=code)])
    assert sound.keys.lit == note
    assert sound.keys.note_at(13, sound.keys.height - 2 if note == 0 else 1) == note
    app.update([raw_event("key_up", key=code)])


@pytest.mark.parametrize("device", ["mouse", "touch"])
def test_slide_from_a_black_key_to_both_white_tips_and_write_the_held_note(
    app, sound, device
):
    keys = sound.keys
    sound.roll_view.scroll_to(0, 0)
    app.update([])
    x, y = keys.screen_origin
    frame = pyxel.Image(app.width, app.height)

    def point(kind, dx, dy):
        app.update(
            [
                raw_event(
                    "pointer_" + kind,
                    x + dx,
                    y + dy,
                    device=device,
                    button=pyxel.MOUSE_BUTTON_LEFT,
                )
            ]
        )

    # A#4 sits between B4 and A4. Its right edge leaves both white keys visible.
    row = keys.key_length
    for kind, dx, dy, note in (
        ("down", 13, row, 58),
        ("move", 25, row, 59),
        ("move", 25, 2 * row - 1, 57),
    ):
        point(kind, dx, dy)
        app.draw(frame)
        assert keys.held == keys.lit == note
        assert frame.pget(x + dx, y + dy) == app.theme.active
        assert not sound.sound().notes
    key(app, pyxel.KEY_RETURN)
    point("up", 25, 2 * row - 1)
    assert list(sound.sound().notes) == [57]
    assert keys.held is None and keys.lit is None


def test_folding_fits_every_pitch_and_rest_and_reopens_at_the_note(app, sound):
    view, roll = sound.roll_view, sound.roll
    before = view.scroll_y
    for _ in range(3):
        sound.shelf.fold_button.activate()
        app.update([])
        assert view.scroll_y == 0 and view.view_height >= 61 * roll.row
        key_top = sound.keys.screen_origin[1]
        roll_top = roll.screen_origin[1]
        for y in range(60 * roll.row):
            note = sound.keys.note_at(13, y)
            assert roll.at(1, key_top + y - roll_top)[1] == note == 59 - y // roll.row
        for y in range(1, roll.row + 1):
            assert roll.at(1, view.view_height - 1 - y)[1] == -1
        sound.shelf.fold_button.activate()
        app.update([])
        assert view.scroll_y == before
    sound.shelf.fold_button.activate()
    app.update([])
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    key(app, pyxel.KEY_RETURN)
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    sound.shelf.fold_button.activate()
    app.update([])
    assert 0 <= (59 - 24) * roll.row - view.scroll_y <= view.view_height - 2 * roll.row


def test_pressing_the_roll_previews_before_release_and_cancel_keeps_it_empty(
    app, sound
):
    x, y = sound.roll_view.viewport.screen_origin
    app.update(
        [raw_event("pointer_down", x + 2, y + 8, button=pyxel.MOUSE_BUTTON_LEFT)]
    )
    assert sound.keys.lit is not None and pyxel.play_pos(3) is not None
    assert not sound.sound().notes
    app.update([raw_event("cancel")])
    assert sound.keys.lit is None and not sound.sound().notes


def test_enter_in_a_field_and_bank_changes_do_not_write_held_notes(app, sound):
    app.update([raw_event("key_down", key=pyxel.KEY_C)])
    sound.speed.request_focus()
    app.update([raw_event("text", text="42")])
    key(app, pyxel.KEY_RETURN)
    assert pyxel.sounds[0].speed == 42 and not pyxel.sounds[0].notes

    sound.index.value = 1
    key(app, pyxel.KEY_RETURN)
    assert not pyxel.sounds[1].notes and pyxel.play_pos(3) is None
    app.update([raw_event("key_up", key=pyxel.KEY_C)])


def test_sound_keyboard_selection_follows_the_current_caret_and_undo(app, sound):
    source = pyxel.sounds[0]
    source.set("c1d1e1f1g1", "ts", "45", "n", 30)
    key(app, pyxel.KEY_RIGHT)
    key(app, pyxel.KEY_RIGHT, shift=True)
    key(app, pyxel.KEY_LEFT, shift=True)
    assert sound.roll.selection is None
    for _ in range(3):
        key(app, pyxel.KEY_RIGHT)
    key(app, pyxel.KEY_LEFT, shift=True)
    key(app, pyxel.KEY_LEFT, shift=True)
    assert sound.roll.selection == (1, 2)

    app.update([raw_event("key_down", key=pyxel.KEY_2)])
    key(app, pyxel.KEY_RETURN)
    app.update([raw_event("key_up", key=pyxel.KEY_2)])
    assert list(source.notes) == [12, 37, 37, 17, 19]
    assert list(source.volumes) == [4, 5] and list(source.tones) == [0, 1]
    assert sound.roll.caret == 3 and sound.roll.selection is None
    key(app, pyxel.KEY_Z, control=True)
    assert list(source.notes) == [12, 14, 16, 17, 19]
    assert list(source.volumes) == [4, 5] and not app.dirty

    key(app, pyxel.KEY_Y, control=True)
    key(app, pyxel.KEY_DELETE)
    key(app, pyxel.KEY_BACKSPACE)
    assert list(source.notes) == [12, 37, 19] and sound.roll.caret == 2


def test_digit_keys_edit_volume_only_on_the_volume_row(app, sound):
    source = pyxel.sounds[0]
    source.set("c2d2e2", "s", "7", "n", 30)
    app.update([raw_event("key_down", key=pyxel.KEY_2)])
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_DOWN)
    app.update(
        [
            raw_event("key_down", key=pyxel.KEY_2, repeat=True),
            raw_event("key_up", key=pyxel.KEY_2),
        ]
    )
    assert list(source.volumes) == [7] and not app.dirty

    key(app, pyxel.KEY_RIGHT, shift=True)
    key(app, pyxel.KEY_RIGHT, shift=True)
    key(app, pyxel.KEY_2)
    assert list(source.volumes) == [2] and list(source.tones) == [1]
    assert "VOL" in sound.status() and "ENTER" not in sound.status()

    key(app, pyxel.KEY_UP)
    key(app, pyxel.KEY_UP)
    assert sound.roll.selection is None and sound.roll.caret == 1
    key(app, pyxel.KEY_BACKSPACE)
    assert list(source.notes) == [26, 28] and sound.roll.caret == 0
    assert list(source.volumes) == [2]


@pytest.mark.parametrize("pitch", [4, 8, 16])
def test_sound_rows_keep_the_same_step_and_frame_at_every_zoom(app, sound, pitch):
    data = sound.sound()
    data.notes[:] = [24] * 8
    data.tones[:] = [0, 1, 2, 3] * 2
    data.volumes[:] = list(range(8))
    data.effects[:] = [0, 1, 2, 3, 4, 5, 0, 1]
    sound.zoom.value = f"{pitch // 4}X"
    rows = list(sound.rows.values())
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, _ = sound.roll_view.viewport.screen_origin
    top = rows[0].screen_origin[1]
    for i, row in enumerate(rows):
        assert row.screen_origin == (x, top + 12 * i)
        assert row.height == 11
        expected = pyxel.Image(8 * pitch, 5)
        expected.cls(app.theme.face)
        for step, symbol in enumerate(("TSPNTSPN", "01234567", "NSVFHQNS")[i]):
            expected.text(step * pitch + pitch // 2 - 1, 0, symbol, app.theme.ink)
        assert frame.pget(x, top + 12 * i + 5) == app.theme.ink
        for dx in range(1, 8 * pitch):
            for dy in range(5):
                assert frame.pget(x + dx, top + 12 * i + 3 + dy) == expected.pget(
                    dx, dy
                )

    sound.roll.caret = 7
    for row, value in zip(rows, ("TONE NOISE", "VOLUME 7", "EFFECT SLIDE")):
        key(app, pyxel.KEY_DOWN)
        assert sound.marked_part() is row and row.caret == 7
        assert f"STEP 7  {value}" in sound.status()
        app.draw(frame)
        top = row.screen_origin[1]
        for other in rows:
            face = app.theme.field if other is row else app.theme.face
            assert frame.pget(x + 1, other.screen_origin[1] + 1) == face
        for dy in range(1, 10):
            assert frame.pget(x + 7 * pitch, top + dy) == app.theme.accent
            assert frame.pget(x + 8 * pitch, top + dy) != app.theme.accent
        row.selection = (7, 7)
        app.draw(frame)
        for dx in range(pitch + 1):
            for dy in range(1, 10):
                if dx in (0, pitch) or dy in (1, 9):
                    assert frame.pget(x + 7 * pitch + dx, top + dy) == app.theme.accent
        assert frame.pget(x + 8 * pitch + 1, top + 5) == app.theme.field
        row.selection = None
    key(app, pyxel.KEY_RIGHT)
    assert rows[2].caret == 8
    app.draw(frame)
    assert frame.pget(x + 8 * pitch, top + 5) == app.theme.accent
    assert frame.pget(x + 9 * pitch, top + 5) == app.theme.field


@pytest.mark.parametrize("step", [0, 6, 16, 32])
def test_the_insertion_mark_stands_out_without_hiding_letters(app, sound, step):
    source = sound.sound()
    source.notes[:] = [24] * 32
    source.tones[:] = [0] * 32
    app.update([])
    theme, pitch = app.theme, sound.roll.pitch
    plain, marked = (pyxel.Image(app.width, app.height) for _ in range(2))
    row = sound.rows["tone"]
    x, top = row.screen_origin
    sound.roll.caret = None
    app.draw(plain)

    # A flag tells the pole in the roll from the bar lines it may cover.
    sound.roll.caret = step
    app.draw(marked)
    left, roll_top = sound.roll_view.viewport.screen_origin
    pole = left + step * pitch
    for dy, width in ((1, 3), (2, 4), (3, 3)):
        colors = [marked.pget(pole + dx, roll_top + dy) for dx in range(6)]
        assert colors[: width + 1] == [theme.accent] + [theme.ink] * width
        assert theme.ink not in colors[width + 1 :]

    # The row marks the same boundary above and below its letters.
    sound.roll.caret, row.caret = None, step
    app.draw(marked)
    pole = x + step * pitch
    for dy, reach in ((1, 2), (2, 1), (8, 1), (9, 2)):
        assert marked.pget(pole, top + dy) == theme.accent
        assert marked.pget(pole + reach, top + dy) == theme.ink
        assert marked.pget(pole + reach + 1, top + dy) == theme.field
    for dx in range(1, 33 * pitch):
        for dy in range(3, 8):
            if x + dx != pole:
                assert (marked.pget(x + dx, top + dy) == theme.ink) == (
                    plain.pget(x + dx, top + dy) == theme.ink
                )


@pytest.mark.parametrize("scale", ["1X", "2X", "4X"])
def test_sound_step_boundaries_share_the_frame_at_every_zoom(app, sound, scale):
    source = sound.sound()
    source.tones[:] = [1] * 320
    sound.zoom.value = scale
    app.update([])
    view, pitch = sound.roll_view, sound.roll.pitch
    x, y, w, h = view.viewport.screen_rect
    frame = pyxel.Image(app.width, app.height)
    for length, first in ((0, 0), (192, 0), (192, 4), (192, 16), (192, 192)):
        source.notes[:] = [24] * length
        view.scroll_to(first * pitch, 0)
        app.update([])
        app.draw(frame)
        assert view.scroll_x == first * pitch
        for edge in (x, x + w - 1):
            assert all(
                frame.pget(edge, y + j) == app.theme.ink for j in range(1, h - 1)
            )
        assert frame.pget(x + 1, y + 1) == app.theme.face
        assert frame.pget(x + 4 * pitch, y + 1) == app.theme.muted
        for row in sound.rows.values():
            top = row.screen_origin[1]
            assert frame.pget(x + 1, top + 1) == app.theme.face
            assert frame.pget(x + 4 * pitch, top + 1) == app.theme.muted

    for column in (0, (w - 1) // pitch - 1):
        row = sound.rows["tone"]
        row.selection = None
        row.caret = first + column
        app.draw(frame)
        top = row.screen_origin[1]
        assert all(
            frame.pget(x + column * pitch, top + j) == app.theme.accent
            for j in range(1, 10)
        )
        end = (column + 1) * pitch
        expected = app.theme.ink if end == w - 1 else app.theme.field
        assert frame.pget(x + end, top + 5) == expected
        row.selection = (row.caret, row.caret)
        app.draw(frame)
        for dx in (column * pitch, (column + 1) * pitch):
            assert all(
                frame.pget(x + dx, top + j) == app.theme.accent for j in range(1, 10)
            )


def test_time_zoom_keeps_the_active_step_and_selection_in_view(app, sound):
    sound.sound().notes[:] = [24] * 211
    sound.sound().tones[:] = [1]
    sound.sound().volumes[:] = [6] * 240
    sound.roll.caret = 210
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_DOWN)
    row = sound.rows["volume"]
    view = sound.roll_view
    for scale in ("4X", "1X", "2X"):
        sound.zoom.value = scale
        app.update([])
        assert row.caret == 210 and row.pitch == sound.roll.pitch
        assert 0 <= 210 * row.pitch - view.scroll_x < view.view_width - row.pitch
        assert all(r.scroll_x == view.scroll_x for r in sound.rows.values())
    row.selection = (202, 209)
    sound.zoom.value = "4X"
    app.update([])
    assert view.scroll_x <= 202 * row.pitch
    assert 210 * row.pitch < view.scroll_x + view.view_width


def test_independent_sound_rows_accept_keys_before_the_first_note(app, sound):
    source = sound.sound()
    for name, symbols in (
        ("tone", "TSPN"),
        ("volume", "01234567"),
        ("effect", "NSVFHQ"),
    ):
        key(app, pyxel.KEY_DOWN)
        row = sound.rows[name]
        assert row.caret == 0
        for symbol in symbols:
            key(app, getattr(pyxel, f"KEY_{symbol}"))
        assert row.caret == len(symbols)
        assert list(row.values()) == list(range(len(symbols)))
    assert not source.notes and sound.keys.lit is None
    key(app, pyxel.KEY_Z, control=True)
    assert list(source.effects) == list(range(5))
    assert sound.rows["effect"].caret == 5
    key(app, pyxel.KEY_Y, control=True)
    assert list(source.effects) == list(range(6))
    assert sound.rows["effect"].caret == 6


def test_sound_fields_insert_delete_and_paste_only_in_their_own_row(app, sound):
    source = sound.sound()
    source.set("c1d1e1f1g1", "sp", "765", "nv", 30)
    sound.roll.caret = 1
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_N)
    assert list(source.tones) == [1, 3, 2]
    key(app, pyxel.KEY_LEFT, shift=True)
    key(app, pyxel.KEY_X, control=True)
    assert list(source.tones) == [1, 2]
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_V, control=True)
    assert list(source.volumes) == [7, 6, 5]
    key(app, pyxel.KEY_UP)
    key(app, pyxel.KEY_V, control=True)
    assert list(source.tones) == [1, 3, 2]
    key(app, pyxel.KEY_DELETE)
    assert list(source.tones) == [1, 3]
    key(app, pyxel.KEY_BACKSPACE)
    assert list(source.tones) == [1]
    assert list(source.notes) == [12, 14, 16, 17, 19]
    assert list(source.volumes) == [7, 6, 5] and list(source.effects) == [0, 2]


def test_sound_cursor_follows_the_end_of_a_short_row_and_undo_in_another_bank(
    app, sound
):
    source = sound.sound()
    source.notes[:] = [24] * 300
    source.tones[:] = [0, 1]
    source.effects[:] = [0] * 300
    view = sound.roll_view
    sound.roll.caret = 241
    sound.reveal_step(241)
    app.update([])
    assert view.scroll_x > 0
    x, y = sound.rows["tone"].screen_origin
    app.update(
        [
            raw_event("pointer_" + kind, x + 120, y + 5, button=pyxel.MOUSE_BUTTON_LEFT)
            for kind in ("down", "up")
        ]
    )
    assert sound.rows["tone"].caret == 2 and view.scroll_x <= 2 * sound.roll.pitch
    sound.rows["effect"].caret = 241
    key(app, pyxel.KEY_V)
    assert source.effects[241] == 2
    sound.index.value = 1
    app.update([])
    key(app, pyxel.KEY_Z, control=True)
    assert sound.index.value == 0 and source.effects[241] == 0
    assert sound.rows["effect"].caret == 241
    assert (
        0 <= 241 * sound.roll.pitch - view.scroll_x < view.view_width - sound.roll.pitch
    )


def test_preview_tone_does_not_set_the_tone_of_an_inserted_note(
    app, sound, monkeypatch
):
    played = []
    monkeypatch.setattr(pyxel, "play", lambda ch, s, **kw: played.append(list(s.tones)))
    key(app, pyxel.KEY_1)
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    key(app, pyxel.KEY_RETURN)
    key(app, pyxel.KEY_DOWN)
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    source = sound.sound()
    assert played == [[1]] and sound.keys.lit is None
    assert list(source.notes) == [24]
    assert not source.tones and not source.volumes and not source.effects


def test_sound_grid_navigation_and_long_keyboard_entry_keep_the_caret_visible(
    app, sound
):
    shelf = sound.shelf.shelf
    shelf.request_focus()
    key(app, pyxel.KEY_RIGHT)
    assert shelf.selected == 0
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    for _ in range(66):
        key(app, pyxel.KEY_RETURN)
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    key(app, pyxel.KEY_LEFT)
    assert sound.roll.caret == 65
    key(app, pyxel.KEY_RIGHT)
    view, roll = sound.roll_view, sound.roll
    x = 66 * roll.pitch - view.scroll_x
    assert 0 <= x <= view.view_width - roll.pitch
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    left, top = view.viewport.screen_origin
    assert frame.pget(left + x, top + 1) == app.theme.accent


def test_onscreen_piano_returns_from_volume_and_inserts_the_lit_note(app, sound):
    key(app, pyxel.KEY_DOWN)
    key(app, pyxel.KEY_DOWN)
    x, y = sound.keys.screen_origin
    app.update(
        [raw_event("pointer_down", x + 13, y + 8, button=pyxel.MOUSE_BUTTON_LEFT)]
    )
    note = sound.keys.held
    assert note is not None and sound.keys.lit == note
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    key(app, pyxel.KEY_RETURN)
    assert list(pyxel.sounds[0].notes) == [note]

    app.update([raw_event("pointer_up", x + 13, y + 8, button=pyxel.MOUSE_BUTTON_LEFT)])
    assert sound.keys.lit == 24
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    assert sound.keys.lit is None

    app.update(
        [raw_event("pointer_down", x + 13, y + 8, button=pyxel.MOUSE_BUTTON_LEFT)]
    )
    sound.index.value = 1
    key(app, pyxel.KEY_RETURN)
    assert not pyxel.sounds[1].notes and sound.keys.held is None


@pytest.mark.parametrize(
    "octave_key, note_key, pitch",
    [
        (None, pyxel.KEY_Z, 24),
        (pyxel.KEY_PAGEDOWN, pyxel.KEY_Z, 0),
        (pyxel.KEY_PAGEUP, pyxel.KEY_U, 59),
    ],
)
def test_keyboard_notes_appear_inside_the_roll_above_the_rest_row(
    app, sound, octave_key, note_key, pitch
):
    if octave_key is not None:
        for _ in range(3):
            key(app, octave_key)
    app.update([raw_event("key_down", key=note_key)])
    key(app, pyxel.KEY_RETURN)
    app.update([raw_event("key_up", key=note_key)])
    assert list(pyxel.sounds[0].notes) == [pitch]
    view, roll = sound.roll_view, sound.roll
    y = (roll.top - pitch) * roll.row - view.scroll_y
    assert 0 <= y <= view.view_height - 2 * roll.row


def test_canvas_status_distinguishes_the_resource_from_the_brush(canvases):
    app = canvases
    image = app.screens["image"]
    image.resource.pset(2, 3, 5)
    point(app, "move", 2, 3)
    assert image.color != 5 and "PIXEL 2,3   COLOR 5" in image.status()
    image.view.selection = (7, 0, 2, 8)
    app.update([])
    assert not image.tile_label.visible
    assert "2X8 PX   2X1 TILES" in image.status()

    app.switch("tilemap")
    app.update([])
    tilemap = app.screens["tilemap"]
    tilemap.resource.pset(2, 3, (3, 1))
    point(app, "move", 2, 3)
    assert "CELL 2,3   TILE 3,1" in tilemap.status()


def test_stroke_preview_cancel_and_history_follow_the_edited_bank(canvases):
    app = canvases
    image = app.screens["image"]
    key(app, pyxel.KEY_R, shift=True)
    point(app, "down", 1, 2)
    point(app, "move", 6, 5)
    assert image.picture.pget(5, 5) == image.color
    assert image.resource.pget(5, 5) == 0
    key(app, pyxel.KEY_ESCAPE)
    point(app, "up", 6, 5)
    assert not app.top_bar.undo.enabled and image.resource.pget(5, 5) == 0

    key(app, pyxel.KEY_P)
    point(app, "down", 1, 1, device="touch")
    point(app, "up", 7, 1, device="touch")
    assert all(image.resource.pget(x, 1) == image.color for x in range(1, 8))
    image.index.value = 1
    app.top_bar.undo.activate()
    assert image.index.value == 0 and image.resource.pget(4, 1) == 0
    image.color = 0
    point(app, "down", 3, 1)
    point(app, "up", 3, 1)
    assert app.top_bar.redo.enabled
    key(app, pyxel.KEY_Z, control=True, shift=True)
    assert image.resource.pget(4, 1) == 8


def test_a_command_during_a_drag_acts_on_what_was_dragged(canvases, tmp_path):
    app = canvases
    image = app.screens["image"]
    key(app, pyxel.KEY_P)
    point(app, "down", 1, 0)
    point(app, "move", 3, 0)
    key(app, pyxel.KEY_B)
    point(app, "up", 3, 0)
    assert image.resource.pget(3, 0) == image.color and app.top_bar.undo.enabled

    key(app, pyxel.KEY_S)
    point(app, "down", 0, 0)
    point(app, "move", 3, 0)
    key(app, pyxel.KEY_C, control=True)
    point(app, "up", 3, 0)
    assert image._clipboard.width == 4 and image.view.selection == (0, 0, 4, 1)

    path = tmp_path / "drawing.pyxres"
    app._save_to(path, None)
    key(app, pyxel.KEY_P)
    point(app, "down", 5, 5)
    key(app, pyxel.KEY_S, control=True)
    point(app, "up", 5, 5)
    assert not app.dirty
    pyxel.images[0].pset(5, 5, 0)
    pyxel.load(str(path))
    assert pyxel.images[0].pget(5, 5) == image.color


def test_overlapping_paste_and_rectangular_rotation_at_the_image_edge(canvases):
    app = canvases
    image = app.screens["image"]
    image.resource.set(29, 3, ["12", "34", "56"])
    key(app, pyxel.KEY_S)
    point(app, "down", 29, 3)
    point(app, "up", 30, 5)
    key(app, pyxel.KEY_C, control=True)
    point(app, "down", 30, 4)
    point(app, "up", 30, 4)
    assert image.view.selection == (30, 4, 1, 1)
    image.actions["paste"].activate()
    pasted = bytes(image.resource.data_ptr())
    key(app, pyxel.KEY_T)
    assert "ROTATION NEEDS 3X2" in app.status_text()
    assert bytes(image.resource.data_ptr()) == pasted
    assert image.view.selection == (30, 4, 2, 3)
    assert [[image.resource.pget(x, y) for x in (30, 31)] for y in (4, 5, 6)] == [
        [1, 2],
        [3, 4],
        [5, 6],
    ]
    key(app, pyxel.KEY_Z, control=True)
    assert image.view.selection == (30, 4, 1, 1)
    assert image.resource.pget(31, 6) == 0

    image.view.selection = (29, 3, 2, 3)
    key(app, pyxel.KEY_T)
    assert image.view.selection == (29, 3, 3, 2)
    assert [[image.resource.pget(x, y) for x in (29, 30, 31)] for y in (3, 4, 5)] == [
        [5, 3, 1],
        [6, 4, 2],
        [0, 0, 0],
    ]
    key(app, pyxel.KEY_Z, control=True)
    assert image.view.selection == (29, 3, 2, 3)
    assert image.resource.pget(30, 5) == 6


def test_multi_tile_stamp_fills_only_connected_cells_and_preserves_zero_tiles(canvases):
    app = canvases
    app.switch("tilemap")
    app.update([])
    screen = app.screens["tilemap"]
    screen.resource.line(3, 0, 3, 15, (9, 2))
    screen.set_stamp((0, 0, 2, 2))
    key(app, pyxel.KEY_B)
    point(app, "down", 0, 0)
    point(app, "up", 0, 0)
    assert [screen.resource.pget(x, 1) for x in range(5)] == [
        (0, 1),
        (1, 1),
        (0, 1),
        (9, 2),
        (0, 0),
    ]
    app.switch("image")
    assert not app.top_bar.undo.enabled
    app.switch("tilemap")
    app.top_bar.undo.activate()
    assert [screen.resource.pget(x, 1) for x in range(5)] == [
        (0, 0),
        (0, 0),
        (0, 0),
        (9, 2),
        (0, 0),
    ]


def test_import_undo_from_the_canvas_keeps_other_banks_unsaved(canvases, tmp_path):
    app = canvases
    project = tmp_path / "drawing.pyxres"
    app._save_to(project, None)
    image = app.screens["image"]
    key(app, pyxel.KEY_P)
    for bank, color in [(0, 5), (1, 8)]:
        image.index.value = bank
        image.color = color
        image.view.view.scroll_to(0, 0)
        app.update([])
        point(app, "down", 2, 3)
        point(app, "up", 2, 3)
        assert pyxel.images[bank].pget(2, 3) == color
    app.update([raw_event("file_drop", data=(str(project),))])
    page = app.screens["import"]
    for i, item in enumerate(page.sources[page.current]["items"]):
        page.checked[page.current, i] = item["kind"] == "IMAGE" and item["index"] == 1
        page.destinations[page.current, i] = 1
    page.show_targets()
    page.ok.activate()
    assert pyxel.images[1].pget(2, 3) == 8
    app._state().modal.ok_button.activate()
    assert app.current == "image" and pyxel.images[1].pget(2, 3) == 0
    key(app, pyxel.KEY_Z, control=True)
    assert pyxel.images[1].pget(2, 3) == 8
    app.top_bar.redo.activate()
    assert pyxel.images[1].pget(2, 3) == 0
    app.top_bar.undo.activate()
    assert pyxel.images[0].pget(2, 3) == 5 and pyxel.images[1].pget(2, 3) == 8
    # The stroke on the replaced bank is still the most recent drawing.
    app.top_bar.undo.activate()
    assert pyxel.images[0].pget(2, 3) == 5 and pyxel.images[1].pget(2, 3) == 0
    app.top_bar.undo.activate()
    assert pyxel.images[0].pget(2, 3) == 0 and pyxel.images[1].pget(2, 3) == 0
    assert not app.dirty
    app.top_bar.redo.activate()
    assert pyxel.images[0].pget(2, 3) == 5 and pyxel.images[1].pget(2, 3) == 0
    key(app, pyxel.KEY_N, control=True)
    assert app.changes_dialog.is_open and app.path == project
