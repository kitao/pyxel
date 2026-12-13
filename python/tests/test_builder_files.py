from pathlib import Path
from stat import S_IMODE

import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.app import App
from pyxel.builder.ui import raw_event


@pytest.fixture
def app(monkeypatch, tmp_path):
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
    saved = [list(bank) for bank in banks]
    colors = list(pyxel.colors)
    monkeypatch.setattr(pyxel, "init", lambda *args, **kwargs: None)
    monkeypatch.setattr(sample, "load", sample.prepare_colors)
    try:
        app = App()
        app.files.directory = tmp_path
        app.new_project()
        app.update([])
        yield app
    finally:
        for bank, old in zip(banks, saved):
            bank[:] = old
        pyxel.colors[:] = colors


def popup(app):
    return app._state().layers[-1].popup


def shortcut(app, key, **mods):
    app.update(
        [
            raw_event("key_down", key=key, control=True, **mods),
            raw_event("key_up", key=key, control=True, **mods),
        ]
    )


def test_file_list_scrolls_in_whole_rows(app, tmp_path):
    for i in range(18):
        (tmp_path / f"{i:02d}.pyxres").touch()
    app.choose_project()
    app.update([])
    dialog = popup(app)
    view, row = dialog.view, dialog.listing.cell_height
    assert view.view_height % row == 0
    view.scroll_to(0, row + 3)
    assert view.scroll_y == row
    view.scroll_to(0, view.content_height)
    assert view.scroll_y + view.view_height == len(dialog.entries) * row


def test_new_save_as_open_and_save_follow_the_actual_project(app, tmp_path):
    folder = tmp_path / "音楽と画像"
    folder.mkdir()
    app.files.directory = folder
    name = "音のテスト" + "a" * 60
    path = folder / (name + ".pyxres")
    app.screens["palette"].set_rgb(0x123456)
    pyxel.images[0].pset(5, 7, 12)
    shortcut(app, pyxel.KEY_S)
    dialog = popup(app)
    app.update([raw_event("composition", text="音のテスト")])
    app.update([raw_event("key_down", key=pyxel.KEY_RETURN)])
    assert popup(app) is dialog and not path.exists()
    app.update([raw_event("text", text=name)])
    dialog.ok_button.activate()
    assert app.path == path and not app.dirty
    assert path.with_suffix(".pyxpal").read_text().splitlines()[12] == "123456"
    shortcut(app, pyxel.KEY_N)
    assert app.path is None and pyxel.images[0].pget(5, 7) == 0
    app.top_bar.open.dispatch("click")
    dialog = popup(app)
    dialog.listing.activate(dialog.entries.index(path))
    assert app.path == path and pyxel.images[0].pget(5, 7) == 12
    palette = app.screens["palette"]
    assert palette.colors[12] == 0x123456
    palette.set_rgb(0x432100)
    app.top_bar.save.dispatch("click")
    assert path.with_suffix(".pyxpal").read_text().splitlines()[12] == "432100"
    shortcut(app, pyxel.KEY_S, shift=True)
    app.update([raw_event("text", text="copy")])
    popup(app).ok_button.activate()
    assert app.path == folder / "copy.pyxres" and path.is_file()


def test_failed_save_and_cancelled_replacement_preserve_the_project(
    app, tmp_path, monkeypatch
):
    source = tmp_path / "before.pyxres"
    app._save_to(source, None)
    before = source.read_bytes()
    palette = app.screens["palette"]
    palette.set_rgb(0x765432)
    shortcut(app, pyxel.KEY_N)
    popup(app).cancel_button.activate()
    assert app.path == source and app.dirty and palette.can_undo
    replace = Path.replace

    def fail_resource(path, destination):
        if destination == source:
            raise OSError("cannot replace resource")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", fail_resource)
    shortcut(app, pyxel.KEY_S)
    assert app.save_error and app.dirty and app.path == source
    assert source.read_bytes() == before and not source.with_suffix(".pyxpal").exists()
    popup(app).ok_button.activate()
    monkeypatch.setattr(Path, "replace", replace)
    shortcut(app, pyxel.KEY_S)
    assert not app.save_error and not app.dirty and palette.can_undo


def test_open_failure_and_save_point_survive_undo(app, tmp_path):
    app.screens["palette"].set_rgb(0x666666)
    app._save_to(tmp_path / "saved.pyxres", None)
    palette = app.screens["palette"]
    palette.set_rgb(0x111111)
    palette.undo()
    assert not app.dirty
    bad = tmp_path / "broken.pyxres"
    bad.write_bytes(b"broken")
    app.open_project(bad)
    assert app.screens["palette"] is palette and palette.rgb() == 0x666666
    popup(app).ok_button.activate()
    palette.redo()
    assert app.dirty and palette.rgb() == 0x111111


def test_saving_over_a_project_preserves_each_files_permissions(app, tmp_path):
    path = tmp_path / "private.pyxres"
    app.screens["palette"].set_rgb(0x123456)
    app._save_to(path, None)
    palette = path.with_suffix(".pyxpal")
    path.chmod(0o600)
    palette.chmod(0o640)
    modes = [S_IMODE(p.stat().st_mode) for p in (path, palette)]
    app.screens["palette"].set_rgb(0x654321)
    app.save()
    assert [S_IMODE(p.stat().st_mode) for p in (path, palette)] == modes
    assert "654321" in palette.read_text()


@pytest.mark.parametrize(
    ("event_kind", "action"),
    [("close_request", "quit"), ("restart_request", "reset")],
    ids=["quit", "reset"],
)
def test_leaving_with_a_draft_allows_cancel_save_or_discard(
    app, monkeypatch, tmp_path, event_kind, action
):
    # Pyxel's lifecycle calls normally end the process.
    results = []
    monkeypatch.setattr(pyxel, action, lambda: results.append(action))
    path = tmp_path / "draft.pyxres"
    app._save_to(path, None)
    app.switch("sound")
    field = app.screens["sound"].speed
    field.request_focus()
    app.update(
        [raw_event("text", text="0"), raw_event(event_kind), raw_event(event_kind)]
    )
    assert len(app._state().layers) == 1
    popup(app).cancel_button.activate()
    assert field.focused and field.draft == "0" and not results
    app.update([raw_event(event_kind)])
    popup(app).ok_button.activate()
    assert field.focused and field.draft == "0" and not results

    shortcut(app, pyxel.KEY_A)
    app.update([raw_event("text", text="42"), raw_event(event_kind)])
    popup(app).ok_button.activate()
    assert results == [action] and pyxel.sounds[0].speed == 42 and not app.dirty

    field.request_focus()
    shortcut(app, pyxel.KEY_A)
    app.update([raw_event("text", text="0"), raw_event(event_kind)])
    discard = next(
        w
        for w in popup(app).panel.footer.children
        if getattr(w, "text", None) == "DISCARD"
    )
    discard.activate()
    assert results == [action, action] and pyxel.sounds[0].speed == 42


def test_file_drop_commits_a_valid_entry_and_waits_for_an_invalid_one(app, tmp_path):
    path = tmp_path / "素材.pyxres"
    app._save_to(path, None)
    path.with_suffix(".pyxpal").write_text("123456\n")
    app.switch("sound")
    speed = app.screens["sound"].speed
    speed.request_focus()
    drop = raw_event("file_drop", data=(str(path), str(path.with_suffix(".pyxpal"))))
    app.update([raw_event("text", text="0"), drop])
    assert app.current == "sound" and speed.focused and not app.dirty
    shortcut(app, pyxel.KEY_A)
    app.update([raw_event("text", text="42"), drop])
    assert app.current == "import" and pyxel.sounds[0].speed == 42 and app.dirty


def test_quit_during_save_as_keeps_the_destination_and_ime(app, tmp_path, monkeypatch):
    path = tmp_path / "original.pyxres"
    app._save_to(path, None)
    before = path.read_bytes()
    app.screens["palette"].set_rgb(0x123456)
    monkeypatch.setattr(pyxel, "quit", lambda: pytest.fail("Quit during Save As"))
    shortcut(app, pyxel.KEY_S, shift=True)
    picker = popup(app)
    app.update([raw_event("composition", text="しらべ"), raw_event("close_request")])
    assert popup(app) is picker and picker.filename.composition == "しらべ"
    app.update([raw_event("text", text="調べ"), raw_event("restart_request")])
    assert popup(app) is picker and picker.filename.draft == "調べ"
    picker.ok_button.activate()
    assert app.path == tmp_path / "調べ.pyxres" and not app.dirty
    assert path.read_bytes() == before and not path.with_suffix(".pyxpal").exists()


@pytest.mark.parametrize("intro_rests", [1, 96])
def test_opening_a_song_shows_its_first_pitched_note_without_selecting_demo_clips(
    app, tmp_path, intro_rests
):
    pyxel.sounds[0].set("r " * intro_rests + "c1 d1", "s", "7", "n", 30)
    pyxel.musics[0].set([], [0, 0, 0, 0])
    path = tmp_path / "bass.pyxres"
    app._save_to(path, None)
    app.open_project(path)
    app.switch("sound")
    app.update([])
    sound = app.screens["sound"]
    roll, view = sound.roll, sound.roll_view
    x = intro_rests * roll.pitch
    y = (roll.top - 12) * roll.row
    assert view.scroll_x <= x <= view.scroll_x + view.view_width - roll.pitch
    if intro_rests == 1:
        assert view.scroll_x == 0
    assert view.scroll_y <= y < view.scroll_y + view.view_height - roll.row
    assert roll.selection is None
    assert all(lane.selection is None for lane in app.screens["music"].lanes)


def test_quit_during_a_new_project_question_says_why_it_waits(app, monkeypatch):
    monkeypatch.setattr(pyxel, "quit", lambda: pytest.fail("Quit while asking"))
    app.screens["palette"].set_rgb(0x123456)
    shortcut(app, pyxel.KEY_N)
    dialog = popup(app)
    app.update([raw_event("close_request")])
    assert popup(app) is dialog
    assert app._state().message_text == "FINISH OR CANCEL THE DIALOG FIRST"


def test_saving_keeps_read_only_files_and_links(app, tmp_path):
    locked = tmp_path / "locked.pyxres"
    app._save_to(locked, None)
    before = locked.read_bytes()
    locked.chmod(0o444)
    app.screens["palette"].set_rgb(0x123456)
    app.save()
    assert app.save_error and app.dirty and locked.read_bytes() == before
    popup(app).ok_button.activate()

    target = tmp_path / "real" / "game.pyxres"
    target.parent.mkdir()
    app._save_to(target, None)
    link = tmp_path / "game.pyxres"
    link.symlink_to(target)
    app.open_project(link)
    app.screens["palette"].set_rgb(0x654321)
    app.save()
    assert link.is_symlink() and not app.dirty
    assert "654321" in link.with_suffix(".pyxpal").read_text()


def test_import_reassigns_its_own_slot_choices_to_the_current_project(app, tmp_path):
    source = tmp_path / "art.pyxres"
    pyxel.images[0].pset(0, 0, 3)
    pyxel.save(str(source))
    pyxel.images[0].pset(0, 0, 0)
    page = app.screens["import"]
    app.update([raw_event("file_drop", data=(str(source),))])
    k = page.current
    i = next(
        i for i, item in enumerate(page.sources[k]["items"]) if item["kind"] == "IMAGE"
    )
    slot = page.destinations[k, i]
    app.top_bar.tabs.value = "image"
    pyxel.images[slot].pset(1, 1, 7)
    app.top_bar.open.dispatch("select", "import")
    assert page.destinations[k, i] != slot

    page.slot_fields[0].value = slot
    chosen = dict(page.destinations)
    app.top_bar.tabs.value = "image"
    app.top_bar.open.dispatch("select", "import")
    assert page.destinations[page.notes[0][0]] == chosen[page.notes[0][0]]


def test_leaving_with_only_a_bank_number_typed_asks_nothing(app, monkeypatch):
    results = []
    monkeypatch.setattr(pyxel, "quit", lambda: results.append(True))
    app.screens["image"].index.request_focus()
    app.update([raw_event("text", text="1"), raw_event("close_request")])
    assert results == [True]


def test_a_name_with_only_the_extension_is_not_a_file_name(app, tmp_path):
    shortcut(app, pyxel.KEY_S, shift=True)
    picker = popup(app)
    app.update([raw_event("text", text=".pyxres")])
    picker.ok_button.activate()
    assert popup(app) is picker and not list(tmp_path.iterdir())
