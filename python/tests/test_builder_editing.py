import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.app import App
from pyxel.builder.screens.import_data import occupied_slots
from pyxel.builder.ui import raw_event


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


def test_wave_stroke_at_sixteen_bits_is_one_reversible_edit(app):
    app.switch("tone")
    app.update([])
    tone = app.screens["tone"]
    tone.bits.value = 16
    tone.bits.dispatch("commit", 16)
    bars = tone.bars
    original = list(tone.tone().wavetable)
    _, _, pitch, height = bars.metrics()
    point(app, bars, "down", 1, height - 1)
    point(app, bars, "up", 3 * pitch + 1, 0)
    assert list(tone.tone().wavetable)[:4] == [0, 21845, 43690, 65535]
    app.top_bar.undo.activate()
    assert list(tone.tone().wavetable) == original and tone.tone().sample_bits == 16
    app.top_bar.redo.activate()
    point(app, bars, "down", 1, 0)
    app.update([raw_event("cancel")])
    assert tone.tone().wavetable[0] == 0


def test_palette_clipboard_and_before_preserve_black_and_history(app):
    app.switch("palette")
    page = app.screens["palette"]
    page.set_rgb(0)
    page.copy()
    page.select(6)
    previous = page.rgb()
    page.paste.activate()
    page.show_before(True)
    assert pyxel.colors[sample.ART + 6] == page.originals[6]
    app.switch("sound")
    assert pyxel.colors[sample.ART + 6] == 0
    app.switch("palette")
    app.top_bar.undo.activate()
    assert page.rgb() == previous


def test_tone_only_changes_survive_new_and_require_a_choice_to_end_session(
    app, monkeypatch
):
    exits = []
    monkeypatch.setattr(pyxel, "quit", lambda: exits.append(True))
    app.switch("tone")
    tone = app.screens["tone"]
    tone.gain.value = 0.25
    tone.gain.dispatch("commit", 0.25)
    assert app.tone_dirty and not app.dirty
    app.new_project()
    assert pyxel.tones[0].gain == 0.25 and app.changes_dialog is None
    app.update([raw_event("close_request")])
    assert app._state().focus is app.changes_dialog.cancel_button
    app.changes_dialog.cancel_button.activate()
    assert not exits
    app.update([raw_event("close_request")])
    app.changes_dialog.ok_button.activate()
    assert exits == [True]


def test_a_tone_edited_before_new_still_reverts_to_the_session_start(app):
    app.switch("tone")
    tone = app.screens["tone"]
    original = list(tone.tone().wavetable)
    tone.shape("saw")
    app.new_project()
    tone = app.screens["tone"]
    assert tone.revert.enabled
    tone.revert.activate()
    assert list(tone.tone().wavetable) == original


def test_note_edits_preserve_repeating_styles_and_update_music_duration(app):
    page, music = app.screens["sound"], app.screens["music"]
    app.switch("sound")
    page.index.value = 0
    sound = page.sound()
    sound.set("c2d2e2f2", "t", "76", "n", 30)
    music.music().set([0], [], [], [], [7])
    page.roll.dispatch("write", 1, 40)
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
    items = sample.summarize(path)["items"]
    assert [
        (i["kind"], i["index"]) for i in items if i["kind"] in ("IMAGE", "TILEMAP")
    ] == [("IMAGE", 0), ("TILEMAP", 0)]
    assert 0 in occupied_slots("TILEMAP") and occupied_slots("IMAGE") == {0, 1}
    assert 63 in occupied_slots("SOUNDS")
    map_only = tmp_path / "map-only.pyxres"
    pyxel.save(
        str(map_only), exclude_images=True, exclude_sounds=True, exclude_musics=True
    )
    items = sample.summarize(map_only)["items"]
    assert [(i["kind"], i["imgsrc"]) for i in items] == [("TILEMAP", 1)]


def test_import_thumbnail_shows_art_in_the_last_source_pixel(app, tmp_path):
    image = pyxel.Image(257, 129)
    image.pset(256, 128, 14)
    pyxel.images[:] = [image]
    path = tmp_path / "art.pyxres"
    pyxel.save(
        str(path), exclude_tilemaps=True, exclude_sounds=True, exclude_musics=True
    )
    thumb = sample.summarize(path)["items"][0]["thumb"]
    assert thumb.pget(0, 0) == 0 and thumb.pget(thumb.width - 1, thumb.height - 1) == 14
