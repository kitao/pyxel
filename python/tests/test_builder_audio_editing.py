from types import SimpleNamespace

import pytest
import pyxel
from pyxel.builder.parts.audio import seek_seconds
from pyxel.builder.screens.common import THEME
from pyxel.builder.screens.music import MusicScreen
from pyxel.builder.screens.sound import SoundScreen
from pyxel.builder.ui import ScrollView, Widget, raw_event


@pytest.fixture
def audio_editor():
    banks = pyxel.channels, pyxel.sounds, pyxel.musics, pyxel.tones
    saved = [list(bank) for bank in banks]
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(8)]
    pyxel.musics[:] = [pyxel.Music()]
    pyxel.tones[:] = [pyxel.Tone() for _ in range(8)]

    def build(cls):
        root = Widget(width=470, height=314, theme=THEME)
        app = SimpleNamespace(
            screens={},
            show_message=root.show_message,
        )
        screen = root.add_child(cls(app, width=470, height=314))
        root.update([])
        return root, screen

    try:
        yield build
    finally:
        pyxel.stop()
        for bank, values in zip(banks, saved):
            bank[:] = values


def test_mml_and_pcm_keep_their_duration_and_cursor_offset(
    audio_editor, monkeypatch, assets_dir
):
    music = pyxel.musics[0]
    mml, pcm = pyxel.sounds[:2]
    mml.mml("T120 C4 D4")
    pcm.pcm(str(assets_dir / "audio_bgm1.ogg"))
    music.set([0, 1, 2])
    _, sound = audio_editor(SoundScreen)
    sound.index.value = 0
    assert (
        "1.0 SEC" in sound.length.text and "EMPTY" not in sound.shelf.shelf.cell_hint(0)
    )
    _, page = audio_editor(MusicScreen)
    for i in (0, 1):
        page.lanes[0].selection = (i, i)
        page.edit_copy()
        assert not page.pending and list(music.seqs[0]) == [0, 1, 2]
    page.lanes[0].selection = None
    page.lanes[0].caret = 2
    calls = []
    monkeypatch.setattr(pyxel, "playm", lambda bank, **kw: calls.append((bank, kw)))
    page.act("playcur")
    assert len(calls) == 1
    bank, options = calls[0]
    assert bank == 0 and not options["loop"]
    offset = options["sec"] - (mml.total_sec() + pcm.total_sec())
    assert 0 <= offset < 1 / 22050
    mml.mml("[C]0")
    page.refresh_length()
    assert page.length.text == "NO FIXED END" and "NO FIXED END" in page.lanes[
        0
    ].hint_at(1, 0)
    page.act("playcur")
    assert len(calls) == 1 and "NO FIXED END" in page.status_text()


@pytest.mark.parametrize("screen", [SoundScreen, MusicScreen])
def test_sound_slots_stay_enabled_and_show_data_without_notes(audio_editor, screen):
    pyxel.sounds[1].tones[:] = [2]
    pyxel.sounds[2].mml("T120 C4 D4")
    root, page = audio_editor(screen)
    shelf = page.shelf.shelf
    frame = pyxel.Image(root.width, root.height)
    root.draw(frame)

    for index in (1, 2, 3):
        x, y = shelf.screen_origin
        x += index * shelf.cell_width
        border = THEME.muted if index == 3 else THEME.ink
        right, bottom = x + shelf.cell_width - 2, y + shelf.cell_height - 2
        for i in range(x + 1, right):
            assert frame.pget(i, y) == frame.pget(i, bottom) == border
        for j in range(y + 1, bottom):
            assert frame.pget(x, j) == frame.pget(right, j) == border
        assert any(frame.pget(x + i, y + 4) == THEME.ink for i in range(4, 11))
        dots = {
            (i, j)
            for i in range(14, 26)
            for j in range(1, 10)
            if frame.pget(x + i, y + j) != THEME.face
        }
        assert dots == (set() if index == 3 else {(17, 5), (19, 5), (21, 5)})

    root.update([raw_event("pointer_move", x + 8, y + 5)])
    root.draw(frame)
    assert frame.pget(x, y + 5) == THEME.ink
    assert frame.pget(x + 1, y + 5) == THEME.selection

    root.update(
        [
            raw_event("pointer_" + kind, x + 8, y + 5, button=pyxel.MOUSE_BUTTON_LEFT)
            for kind in ("down", "up")
        ]
    )
    if screen is SoundScreen:
        assert page.index.value == 3
    else:
        assert list(page.music().seqs[0]) == [3]
        root.update([raw_event("pointer_move", 0, 0)])
        root.draw(frame)
        assert frame.pget(x, y + 5) == THEME.muted
        assert frame.pget(x + 10, y + 5) == THEME.accent


def test_touch_audition_uses_available_channel_and_its_own_finger(audio_editor):
    pyxel.channels[:] = [pyxel.Channel()]
    root, sound = audio_editor(SoundScreen)
    sound.sound().set("c2d2", "t", "6", "n", 60)
    x, y = sound.keys.screen_origin

    def touch(kind, finger, row):
        root.update(
            [
                raw_event(
                    "pointer_" + kind,
                    x + 13,
                    y + row,
                    pointer_id=("touch", finger),
                    device="touch",
                    button=pyxel.MOUSE_BUTTON_LEFT,
                )
            ]
        )

    touch("down", 1, 8)
    note = sound.keys.held
    touch("down", 2, 20)
    touch("up", 2, 20)
    assert sound.keys.held == note and pyxel.play_pos(0) is not None
    root.update([raw_event("cancel")])
    assert sound.keys.held is None and pyxel.play_pos(0) is None
    sound.act("play")
    touch("down", 1, 8)
    touch("up", 1, 8)
    assert pyxel.play_pos(0) is not None
    sound.index.value = 1
    assert pyxel.play_pos(0) is None and not sound.playing


def test_unsupported_attributes_survive_note_writes_and_undo(audio_editor):
    _, sound = audio_editor(SoundScreen)
    source = sound.sound()
    source.notes[:] = [36, 40]
    source.tones[:] = [6]
    source.volumes[:] = [10]
    source.effects[:] = [7]
    sound.write(2, [43])
    assert (
        list(source.tones) == [6]
        and list(source.volumes) == [10]
        and list(source.effects) == [7]
    )
    sound.undo()
    assert list(source.notes) == [36, 40]


def test_attribute_selection_sets_sound_play_cursor(audio_editor, monkeypatch):
    _, sound = audio_editor(SoundScreen)
    sound.sound().set("c2d2e2f2", "t", "7654", "n", 30)
    sound.rows["volume"].selection = (2, 3)
    calls = []
    monkeypatch.setattr(pyxel, "play", lambda ch, number, **kw: calls.append(kw))
    sound.act("playcur")
    assert calls == [{"sec": seek_seconds(60), "loop": False}]


def test_music_insertion_shows_the_default_target_and_follows_the_last_clip(
    audio_editor,
):
    pyxel.sounds[0].set("c2" * 32, "s", "7", "n", 30)
    root, page = audio_editor(MusicScreen)
    assert page.target.text == "CH0 CLIP 0"
    for _ in range(9):
        page.shelf.shelf.activate(0)
        root.update([])
    lane = page.lanes[0]
    view = next(w for w in lane.ancestors() if isinstance(w, ScrollView))
    assert list(page.music().seqs[0]) == [0] * 9
    assert lane.caret == 9 and page.target.text == "CH0 CLIP 9"
    x = lane.screen_origin[0] + 1 + 9 * 8 * lane.pitch  # Eight seconds per clip
    left, top = view.viewport.screen_origin
    assert left <= x < left + view.view_width - 1
    frame = pyxel.Image(root.width, root.height)
    root.draw(frame)
    assert frame.pget(x, top + 3) == root.theme.accent
    assert frame.pget(x + 4, top + 3) == root.theme.ink  # The flag's tip


def test_music_undo_restores_stored_channel_count_and_empty_tail(audio_editor):
    _, music = audio_editor(MusicScreen)
    music.music().seqs[:] = [[1]]
    music.lanes[2].caret = 0
    music.insert(3)
    assert [list(seq) for seq in music.music().seqs] == [[1], [], [3]]
    music.undo()
    assert [list(seq) for seq in music.music().seqs] == [[1]]
    music.music().seqs[:] = [[1], [], [], [], [5], []]
    music.insert(4)
    music.undo()
    assert [list(seq) for seq in music.music().seqs] == [[1], [], [], [], [5], []]


def test_short_clip_edges_and_rapid_taps_stay_on_the_chosen_sound(audio_editor):
    pyxel.musics[0].set([0, 1])
    root, page = audio_editor(MusicScreen)
    lane = page.lanes[0]
    x, y = lane.screen_origin
    for edge, index in ((3, 0), (4, 1), (6, 1)):
        assert lane.clip_at(edge) == index
    assert lane.clip_at(7) is None
    opened = []
    page.open_sound = lambda ch, k, *, offset: opened.append((ch, k))
    for dx in (3, 5, 5):
        root.update(
            [
                raw_event(
                    "pointer_" + kind, x + dx, y + 4, button=pyxel.MOUSE_BUTTON_LEFT
                )
                for kind in ("down", "up")
            ]
        )
    assert opened == [(0, 1)]
    page.insert(2)
    page.undo()
    assert page.selected() == (0, (1, 1))
    page.redo()
    page.insert(3)
    assert list(page.music().seqs[0]) == [0, 2, 3]


def test_swiping_the_sound_shelf_does_not_insert_a_clip(audio_editor):
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(96)]
    root, page = audio_editor(MusicScreen)
    shelf = page.shelf.shelf
    view = next(w for w in shelf.ancestors() if isinstance(w, ScrollView))
    x, y = shelf.screen_origin

    def touch(kind, dy):
        root.update(
            [
                raw_event(
                    "pointer_" + kind,
                    x + 5,
                    y + dy,
                    device="touch",
                    pointer_id=("touch", 1),
                    button=pyxel.MOUSE_BUTTON_LEFT,
                )
            ]
        )

    touch("down", view.view_height - 5)
    touch("move", 10)
    touch("up", 10)
    assert view.scroll_y > 0 and not any(page.music().seqs)
    index = shelf.cell_at(5, view.scroll_y + 10)
    touch("down", 10)
    touch("up", 10)
    assert list(page.music().seqs[0]) == [index]
    offset = view.scroll_y
    touch("down", 10)
    for _ in range(root.theme.hold_frames + root.theme.repeat_frames - 1):
        root.update([])
    assert list(page.music().seqs[0]) == [index] * 3
    touch("move", view.view_height - 5)
    touch("up", view.view_height - 5)
    assert view.scroll_y == offset and list(page.music().seqs[0]) == [index] * 3
    touch("down", 10)
    touch("move", view.view_height - 5)
    touch("up", view.view_height - 5)
    assert view.scroll_y < offset and list(page.music().seqs[0]) == [index] * 3


def test_large_sound_shelf_and_channel_list_scroll_with_labels(audio_editor):
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(256)]
    pyxel.channels[:] = [pyxel.Channel() for _ in range(16)]
    root, sound = audio_editor(SoundScreen)
    shelf = sound.shelf.shelf
    view = next(w for w in shelf.ancestors() if isinstance(w, ScrollView))
    assert sound.roll_view.view_height > 0 and view.view_width >= shelf.width
    assert view.view_height == 4 * shelf.cell_height
    view.scroll_to(0, shelf.cell_height + 3)
    assert view.scroll_y == shelf.cell_height
    view.scroll_to(0, view.content_height)
    root.update([])
    x, y = shelf.screen_origin
    cx, cy, cw, ch = shelf.cell_rect(255)
    pyxel.sounds[255].tones[:] = [2]
    frame = pyxel.Image(root.width, root.height)
    root.draw(frame)
    dots = [
        i for i in range(18, 26) if frame.pget(x + cx + i, y + cy + 5) != THEME.face
    ]
    assert dots == [19, 21, 23]
    pos = (x + cx + cw // 2, y + cy + ch // 2)
    root.update(
        [
            raw_event(
                "pointer_down",
                *pos,
                pointer_id=("mouse",),
                device="mouse",
                button=pyxel.MOUSE_BUTTON_LEFT,
            )
        ]
    )
    assert sound.index.value == 255
    root, page = audio_editor(MusicScreen)
    last = page.lanes[-1]
    view = next(w for w in last.ancestors() if isinstance(w, ScrollView))
    view.scroll_to(0, view.content_height)
    root.update([])
    pos = last.screen_origin
    label = next(w for w in walk(root) if getattr(w, "text", None) == "CH15")
    assert last.height >= 18 and label.screen_origin[1] == pos[1]
    assert view.screen_origin[1] <= pos[1] < view.screen_origin[1] + view.view_height
    root.update(
        [
            raw_event(
                "pointer_down",
                pos[0] + view.view_width - 5,
                pos[1] + 4,
                pointer_id=("mouse",),
                device="mouse",
                button=pyxel.MOUSE_BUTTON_LEFT,
            )
        ]
    )
    page.insert(255)
    assert list(page.music().seqs[15]) == [255] and not page.music().seqs[0]
    root.draw(pyxel.Image(470, 314))


def walk(widget):
    yield widget
    for child in widget.children:
        yield from walk(child)


def test_scrolled_roll_reads_only_visible_notes_and_ignores_tone_colors(
    audio_editor, monkeypatch
):
    root, page = audio_editor(SoundScreen)
    source = page.sound()
    source.notes[:] = [36, 38] * 2048
    source.tones[:] = [2, 0, 1]
    page.refresh_bank()
    root.update([])
    page.roll_view.scroll_to(17 * page.roll.pitch, 64)
    reads = []

    class Notes:
        def __len__(self):
            return len(source.notes)

        def __getitem__(self, index):
            reads.append(index)
            return source.notes[index]

    monkeypatch.setattr(page.roll, "values", Notes)
    frame = pyxel.Image(470, 314)
    root.draw(frame)
    assert len(reads) == 1
    span = reads[0]
    assert span.start == 17
    assert span.stop - span.start <= page.roll_view.view_width // page.roll.pitch + 1
    assert "TONE SQUARE" in page.describe_note(17)
    assert "TONE PULSE" in page.describe_note(18)
    source.tones[:] = [3]
    other = pyxel.Image(470, 314)
    root.draw(other)
    x, y, w, h = page.roll_view.viewport.screen_rect
    assert all(
        frame.pget(i, j) == other.pget(i, j)
        for i in range(x, x + w)
        for j in range(y, y + h)
    )


def test_disabled_duration_keeps_the_value_visible_without_the_input_fill(audio_editor):
    root, page = audio_editor(SoundScreen)
    field = page.note_length
    frame = pyxel.Image(root.width, root.height)
    for step in (1, 16, 1):
        page.advance.value = step
        root.update([])
        root.draw(frame)
        x, y = field.screen_origin
        assert field.enabled == (step > 1)
        assert frame.pget(x + 2, y + 2) == (
            THEME.field if field.enabled else THEME.face
        )
        ink = THEME.ink if field.enabled else THEME.secondary
        assert any(
            frame.pget(x + i, y + 7) == ink for i in range(2, field.field_width() - 1)
        )
        gap = field.x - (page.advance.x + page.advance.width)
        assert gap == THEME.group_gap + THEME.text_width("LEN") + THEME.label_gap


def test_repeated_clips_keep_their_labels_across_fractional_edges(audio_editor):
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 12)
    pyxel.musics[0].set([0] * 10)
    root, music = audio_editor(MusicScreen)
    lane = music.lanes[0]
    lane.pitch = 32
    assert {w for _, _, w in lane.spans()} == {12, 13}
    frame = pyxel.Image(root.width, root.height)
    root.draw(frame)
    x, y = lane.screen_origin
    for _, start, width in lane.spans():
        assert any(
            frame.pget(x + start + i, y + 6) == THEME.ink for i in range(3, width)
        )


def test_rest_caption_never_displaces_a_three_digit_sound_number(audio_editor):
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(101)]
    pyxel.sounds[100].set("r" * 11, "t", "6", "n", 12)
    pyxel.musics[0].set([100] * 5)
    root, music = audio_editor(MusicScreen)
    lane = music.lanes[0]
    lane.pitch = 32
    frame = pyxel.Image(root.width, root.height)
    root.draw(frame)
    x, y = lane.screen_origin
    for _, start, _ in lane.spans():
        assert any(frame.pget(x + start + i, y + 6) == THEME.ink for i in range(4, 16))


def test_adjacent_music_clips_share_one_divider_even_on_a_grid_line(audio_editor):
    pyxel.sounds[0].set("c2d2e2f2", "t", "6", "n", 30)
    pyxel.musics[0].set([0] * 6)
    root, music = audio_editor(MusicScreen)
    lane = music.lanes[0]
    lane.pitch = 32
    frame = pyxel.Image(root.width, root.height)
    for folded in (False, True):
        music.shelf.folded = folded
        root.update([])
        lane.selection = (1, 2)
        root.draw(frame)
        x, y = lane.screen_origin
        assert [frame.pget(x + i, y + 4) for i in range(3)] == [
            THEME.ink,
            THEME.face,
            THEME.muted,
        ]
        for i in range(1, 6):
            edge = x + 1 + i * 32
            assert [frame.pget(edge + dx, y + 4) for dx in (-1, 0, 1)] == [
                THEME.ink if i in (2, 3) else THEME.face,
                THEME.muted,
                THEME.ink if i in (1, 2) else THEME.face,
            ]


def test_short_drum_clips_have_separate_marks(audio_editor):
    pyxel.sounds[0].set("c2", "n", "6", "n", 15)
    pyxel.musics[0].set([0] * 16)
    root, music = audio_editor(MusicScreen)
    lane = music.lanes[0]
    frame = pyxel.Image(root.width, root.height)
    for pitch in (16, 32):
        lane.pitch = pitch
        root.draw(frame)
        x, y = lane.screen_origin
        for k, start, width in lane.spans():
            col = x + 1 + start
            row = y + lane.height // 2
            assert frame.pget(col, row) != frame.pget(col + 1, row)
            assert lane.clip_at(start + width) == k


def test_drum_clips_and_sustained_notes_share_one_time_axis(audio_editor):
    pyxel.sounds[0].set("c2", "n", "6", "n", 15)
    pyxel.sounds[1].set("c2" * 16, "t", "6", "n", 15)
    pyxel.musics[0].set([0] * 32, [1, 1])
    _, music = audio_editor(MusicScreen)
    for pitch in (4, 8, 16, 32, 64):
        for lane in music.lanes[:2]:
            lane.pitch = pitch
            assert sum(w for _, _, w in lane.spans()) == 4 * pitch
        assert music.lanes[0].clip_at(2 * pitch + 1) == 16
        assert music.lanes[1].clip_at(2 * pitch + 1) == 1


def test_bank_clipboard_preserves_speed_repeated_fields_and_hidden_channels(
    audio_editor,
):
    pyxel.sounds[0].set("c2d2e2f2", "sp", "765", "v", 15)
    pyxel.musics[0].set([0], [1], [], [], [3, 2])
    pyxel.musics.append(pyxel.Music())
    for screen in (SoundScreen, MusicScreen):
        _, page = audio_editor(screen)
        for key, index in ((pyxel.KEY_C, 0), (pyxel.KEY_V, 1)):
            page.index.value = index
            assert page.shortcut(
                raw_event("key_down", key=key, control=True, shift=True)
            )
        if screen is SoundScreen:
            sound = pyxel.sounds[1]
            assert sound.speed == 15 and list(sound.notes) == [24, 26, 28, 29]
            assert list(sound.tones) == [1, 2] and list(sound.volumes) == [7, 6, 5]
            assert list(sound.effects) == [2]
        else:
            assert [list(seq) for seq in page.music().seqs] == [
                [0],
                [1],
                [],
                [],
                [3, 2],
            ]
        page.undo()
        assert not pyxel.sounds[1].notes and not any(pyxel.musics[1].seqs)


def test_meter_marks_group_sixteenth_notes_without_scroll_drift():
    from pyxel.builder.parts.audio import METERS, bar_lines

    for meter, expected in {
        "3/4": [(4, False), (8, False), (12, True)],
        "6/8": [(6, False), (12, True)],
        "4/4": [(4, False), (8, False), (12, False), (16, True)],
        "6/4": [
            (4, False),
            (8, False),
            (12, False),
            (16, False),
            (20, False),
            (24, True),
        ],
    }.items():
        marks = [(step * 8, major) for step, major in expected]
        assert list(bar_lines(0, marks[-1][0] + 1, 8, METERS[meter])) == marks
        assert (
            list(bar_lines(marks[0][0], marks[-1][0] + 1, 8, METERS[meter]))
            == marks[1:]
        )


def test_music_actions_keep_their_size_and_position_during_entry(audio_editor):
    pyxel.sounds[0].set("r" * 128, "t", "7", "n", 15)
    root, music = audio_editor(MusicScreen)
    buttons = music.arrange_button, music.repeat, music.before, music.create
    positions = [w.screen_rect for w in buttons]
    music.insert(0)
    lane = music.lanes[0]
    lane.caret, lane.selection = 0, (0, 0)
    for step in (None, 0, 100):
        lane.rest_step = step
        root.update([])
        assert all(w.width == THEME.long_width for w in buttons)
        assert [w.screen_rect for w in buttons] == positions
        if step is not None:
            assert music.whole.width == music.create.width
            assert music.whole.x + music.whole.width < music.selection_actions[0].x


def test_sound_commands_and_choices_have_uniform_widths(audio_editor):
    root, sound = audio_editor(SoundScreen)
    assert sound.write_note.width == sound.rest.width == THEME.long_width
    sound.sound().notes[:] = [12, 13]
    sound.roll.selection = (0, 1)
    root.update([])
    assert sound.move.width == sound.rest.width
    assert {w.width for w in sound.note_actions.children[1:]} == {THEME.wide_width}
    for name, row in sound.rows.items():
        sound.move_to_row(row)
        root.update([])
        choices = sound.entry[name].children[1:]
        assert len({w.width for w in choices}) == 1
        assert (
            choices[-1].screen_origin[0] + choices[-1].width
            < sound.paste.screen_origin[0]
        )
