from types import SimpleNamespace

import pytest
import pyxel
from pyxel.builder import project
from pyxel.builder.screens.common import THEME
from pyxel.builder.screens.music import MusicScreen
from pyxel.builder.screens.sound import SoundScreen
from pyxel.builder.screens.tone import ToneScreen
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
            default_tones=project.tone_values(),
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
    page.lanes[0].caret = 2
    calls = []
    monkeypatch.setattr(pyxel, "playm", lambda bank, **kw: calls.append((bank, kw)))
    page.act("playcur")
    assert calls == [(0, {"sec": mml.total_sec() + pcm.total_sec(), "loop": False})]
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
        assert frame.pget(x + 4, y + 1) == THEME.ink
        assert any(frame.pget(x + i, y + 4) == THEME.ink for i in range(4, 11))
        preview = {
            frame.pget(x + i, y + j) for i in range(4, 24) for j in range(10, 16)
        }
        assert (preview == {THEME.face}) == (index == 3)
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
                    x + 2,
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
    _, tone = audio_editor(ToneScreen)
    tone.listen(24)
    assert pyxel.play_pos(0) is not None
    tone.index.value = 1
    assert pyxel.play_pos(0) is None and not tone.playing


def test_unsupported_attributes_survive_note_writes_and_undo(audio_editor):
    _, sound = audio_editor(SoundScreen)
    source = sound.sound()
    source.notes[:] = [36, 40]
    source.tones[:] = [6]
    source.volumes[:] = [10]
    source.effects[:] = [7]
    sound.write(2, 43)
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
    assert calls == [{"sec": 0.5, "loop": False}]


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
    x = lane.screen_origin[0] + 1 + 9 * 8 * 8  # Eight seconds per clip at 8 px/s
    left, top = view.viewport.screen_origin
    assert left <= x < left + view.view_width - 1
    frame = pyxel.Image(root.width, root.height)
    root.draw(frame)
    assert frame.pget(x, top + 3) == root.theme.accent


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
    page.open_sound = lambda ch, k: opened.append((ch, k))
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


def test_tone_usage_counts_only_pitched_steps_with_that_tone(audio_editor):
    pyxel.sounds[0].set("c2r", "ts", "7", "n", 30)
    pyxel.sounds[1].set("rc2", "ts", "7", "n", 30)
    pyxel.sounds[2].set("c2c2c2", "s", "7", "n", 30)
    _, tone = audio_editor(ToneScreen)
    tone.index.value = 1
    assert tone.users.children[0].text == "USED IN 2 SOUNDS"
    assert [link.text for link in tone.users.children[1].children] == [
        "SOUND 1",
        "SOUND 2",
    ]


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
