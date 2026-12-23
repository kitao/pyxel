import errno
from pathlib import Path
from stat import S_IMODE

import pytest
import pyxel
from pyxel.builder import project, sample
from pyxel.builder.app import App
from pyxel.builder.colors import ART, control_theme
from pyxel.builder.parts.audio import NOTE_COLOR
from pyxel.builder.screens.common import THEME
from pyxel.builder.ui import raw_event


@pytest.fixture
def app(monkeypatch, tmp_path):
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
    saved = [list(bank) for bank in banks]
    colors = list(pyxel.colors)
    monkeypatch.setattr(pyxel, "init", lambda *args, **kwargs: None)
    monkeypatch.setattr(sample, "load", lambda: None)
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


def test_named_project_starts_empty_with_its_palette_and_saves_on_request(
    app, tmp_path, monkeypatch
):
    monkeypatch.setattr(sample, "load_sources", lambda: None)
    path = tmp_path / "新作.pyxres"
    palette = path.with_suffix(".pyxpal")
    colors = [i * 0x010101 for i in range(256)]
    palette.write_text("".join(f"{color:06X}\n" for color in colors))
    pyxel.images[0].pset(4, 5, 12)
    named = App(path)
    named.update([])
    assert named.path == path and named.files.directory == tmp_path
    assert named.project.colors == colors and not path.exists()
    assert not named.dirty and not any(bytes(pyxel.images[0].data_ptr()))
    named.screens["sound"].insert(28)
    pyxel.images[0].pset(4, 5, 255)
    shortcut(named, pyxel.KEY_S)
    assert path.is_file() and not named.dirty
    assert palette.read_text().endswith("FFFFFF\n")
    reopened = App(path)
    reopened.update([])
    assert reopened.project.colors == colors
    assert pyxel.images[0].pget(4, 5) == 255
    assert list(pyxel.sounds[0].notes) == [28]
    assert reopened.screens["sound"].index.value == 0


def test_focus_outlines_the_whole_file_list_and_fills_the_chosen_row(app, tmp_path):
    for name in "abc":
        (tmp_path / name).mkdir()
    shortcut(app, pyxel.KEY_O)
    dialog = popup(app)
    frame = pyxel.Image(app.width, app.height)
    assert dialog.listing.focused and dialog.listing.selected is None
    x, y = dialog.view.screen_origin
    _, _, width, height = dialog.view.well

    # The corners are rounded.
    def outline():
        app.draw(frame)
        columns, rows = range(1, width - 1), range(1, height - 1)
        return {frame.pget(x + i, y + e) for i in columns for e in (0, height - 1)} | {
            frame.pget(x + e, y + j) for j in rows for e in (0, width - 1)
        }

    row = dialog.listing.cell_height
    for index in (None, 0, 1):
        dialog.listing.select(index)
        assert outline() == {app.theme.accent}
        if index is not None:
            assert (
                frame.pget(x + width - 2, y + 1 + index * row + row // 2)
                == app.theme.selection
            )
    dialog.cancel_button.request_focus()
    assert outline() == {app.theme.ink}


@pytest.mark.parametrize("count,index", [(64, 0), (64, 37), (256, 133), (256, 255)])
def test_selection_ring_surrounds_a_small_swatch_without_covering_it(
    app, tmp_path, count, index
):
    path = tmp_path / "swatches.pyxres"
    colors = [i * 0x010101 for i in range(count)]
    path.with_suffix(".pyxpal").write_text("".join(f"{c:06x}\n" for c in colors))
    pyxel.save(str(path))
    app.open_project(path)
    grid = app.screens["image"].palette.grid
    grid.selected = index
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    ox, oy = grid.screen_origin
    x, y, w, h = grid.cell_rect(index)
    x, y = ox + x, oy + y
    for v in range(h):
        for u in range(w):
            assert pyxel.colors[frame.pget(x + u, y + v)] == colors[index]
    ring = [(u, v) for u in range(-1, w + 1) for v in (-1, h)]
    ring += [(u, v) for u in (-1, w) for v in range(h)]
    assert {frame.pget(x + u, y + v) for u, v in ring} == {app.theme.face}


def test_empty_list_area_offers_keys_only_while_the_list_has_focus(app, tmp_path):
    (tmp_path / "folder").mkdir()
    shortcut(app, pyxel.KEY_S, shift=True)
    dialog = popup(app)
    x, y = dialog.view.viewport.screen_origin
    blank = x + 150, y + 100
    app.update([raw_event("pointer_move", *blank, pointer_id=("mouse",))])
    assert dialog.filename.focused
    assert "UP OR DOWN" not in app.status_text()
    dialog.listing.request_focus()
    app.update([])
    assert "UP OR DOWN" in app.status_text()


def test_missing_recent_file_is_not_treated_as_a_new_project(app, tmp_path):
    path = tmp_path / "missing.pyxres"
    app._save_to(path, None)
    app.new_project()
    path.unlink()
    app.top_bar.open.dispatch("select", path)
    assert popup(app).panel.title == "OPEN FAILED"
    assert app.path is None and not path.exists()


@pytest.mark.parametrize("change", ["replace", "remove", "create"])
def test_conflicting_save_preserves_both_versions_and_history(
    app, tmp_path, change, monkeypatch
):
    path = tmp_path / "music.pyxres"
    if change == "create":
        monkeypatch.setattr(sample, "load_sources", lambda: None)
        app = App(path)
    else:
        app._save_to(path, None)
    if change == "remove":
        path.unlink()
    else:
        pyxel.images[0].pset(0, 0, 9)
        pyxel.save(str(path))
        external = path.read_bytes()
        pyxel.images[0].pset(0, 0, 0)

    app.switch("sound")
    app.screens["sound"].insert(30)
    app.new_project()
    popup(app).ok_button.activate()
    assert popup(app).panel.title == "PROJECT CHANGED ON DISK"
    assert app.dirty and app.save_error and app.path == path
    popup(app).cancel_button.activate()
    app.step_history(False)
    assert not pyxel.sounds[0].notes
    app.step_history(True)
    assert list(pyxel.sounds[0].notes) == [30]
    shortcut(app, pyxel.KEY_S)
    popup(app).ok_button.activate()
    popup(app).ok_button.activate()
    assert app.path == tmp_path / "music_copy.pyxres"
    assert not app.save_error and not app.dirty
    if change == "remove":
        assert not path.exists()
    else:
        assert path.read_bytes() == external
    app.screens["sound"].insert(26)
    app.save()
    app.open_project(app.path)
    assert sorted(pyxel.sounds[0].notes) == [26, 30]


def test_recent_project_controls_save_as_even_after_import_browsing(app, tmp_path):
    one, two = (tmp_path / folder / "same.pyxres" for folder in ("one", "two"))
    for path in (one, two):
        path.parent.mkdir()
        app._save_to(path, None)
    app.top_bar.open.dispatch("select", one)
    assert app.files.directory == one.parent
    app.files.directory = two.parent
    app.save(save_as=True)
    picker = popup(app)
    assert picker.directory == one.parent
    picker.ok_button.activate()
    assert popup(app).panel.body.children[0].text == str(one)


def test_save_as_distinguishes_opening_a_folder_from_saving_a_name(app, tmp_path):
    folder = tmp_path / "sprites"
    folder.mkdir()
    (tmp_path / "other.pyxres").touch()
    saved = []
    app.files.save_as(app, "art.pyxres", saved.append)
    app.update([])
    picker = popup(app)
    x, y = picker.listing.screen_origin
    app.update(
        [
            raw_event(kind, x + 3, y + 3, button=pyxel.MOUSE_BUTTON_LEFT)
            for kind in ("pointer_down", "pointer_up")
        ]
    )
    assert picker.listing.focused
    assert picker.ok_button.text == "OPEN"
    assert "ENTER TO OPEN FOLDER" in app.status_text()
    app.update([raw_event("pointer_move", x + 3, y + 3 + picker.listing.cell_height)])
    assert app.status_text() == "DOUBLE-CLICK TO SAVE AS"
    app.update([raw_event("key_down", key=pyxel.KEY_DOWN)])
    assert picker.ok_button.text == "SAVE" and "ENTER TO SAVE AS" in app.status_text()
    app.update([raw_event("key_down", key=pyxel.KEY_UP)])
    assert (
        picker.ok_button.text == "OPEN" and "ENTER TO OPEN FOLDER" in app.status_text()
    )
    picker.filename.request_focus()
    app.update([raw_event("text", text="new")])
    assert picker.ok_button.text == "SAVE"
    assert picker.listing.selected is None
    picker.listing.request_focus()
    picker.listing.select(0)
    picker.ok_button.activate()
    assert picker.directory == folder and not saved
    assert picker.ok_button.text == "SAVE"
    picker.ok_button.activate()
    assert saved == [folder / "new.pyxres"]


def test_a_folder_opens_by_double_click_right_after_an_error(
    app, tmp_path, monkeypatch
):
    for name in ("closed", "open"):
        (tmp_path / name).mkdir()
    listed = Path.iterdir

    def iterdir(path):
        if path.name == "closed":
            raise PermissionError(errno.EACCES, "Permission denied")
        return listed(path)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    app.files.directory = tmp_path
    app.choose_project()
    app.update([])
    picker = popup(app)
    place = picker.listing.screen_origin

    def double_click(name):
        x, y, _, _ = picker.listing.cell_rect(picker.entries.index(tmp_path / name))
        for kind in ("pointer_down", "pointer_up") * 2:
            app.update(
                [
                    raw_event(
                        kind,
                        place[0] + x + 40,
                        place[1] + y + 5,
                        button=pyxel.MOUSE_BUTTON_LEFT,
                    )
                ]
            )

    double_click("closed")
    assert picker.problem.visible and picker.problem.text == "PERMISSION DENIED"
    assert picker.directory == tmp_path and picker.listing.screen_origin == place
    for _ in range(picker.theme.double_click_frames + 1):
        app.update([])
    double_click("open")
    assert picker.directory == tmp_path / "open" and not picker.problem.visible


def test_save_in_nested_folders_accepts_arrows_then_a_name(app, tmp_path):
    folder = tmp_path / "game" / "maps"
    folder.mkdir(parents=True)
    hidden = tmp_path / ".cache"
    hidden.mkdir()
    visible = tmp_path / "art.pyxres"
    visible.touch()
    saved = []
    app.files.save_as(app, "untitled.pyxres", saved.append)
    app.update([])
    picker = popup(app)
    assert picker.entries == [folder.parent, visible, hidden]
    picker.listing.activate(0)
    for key in (pyxel.KEY_DOWN, pyxel.KEY_RETURN):
        app.update([raw_event("key_down", key=key), raw_event("key_up", key=key)])
    assert picker.directory == folder and not saved
    app.update(
        [raw_event("text", text="迷路"), raw_event("key_down", key=pyxel.KEY_RETURN)]
    )
    assert saved == [folder / "迷路.pyxres"]


@pytest.mark.parametrize("device", ["mouse", "touch"])
def test_opening_a_folder_does_not_activate_its_first_file_on_the_next_click(
    app, tmp_path, device
):
    folder = tmp_path / "sprites"
    folder.mkdir()
    path = folder / "hero.pyxres"
    path.touch()
    opened = []
    app.files.open(app, opened.append)
    app.update([])
    files = popup(app)
    x, y = files.listing.screen_origin
    for i in range(4):
        for kind in ("pointer_down", "pointer_up"):
            app.update(
                [
                    raw_event(
                        kind,
                        x + 5,
                        y + 5,
                        device=device,
                        button=pyxel.MOUSE_BUTTON_LEFT,
                    )
                ]
            )
        assert opened == ([path] if i == 3 else [])


@pytest.mark.parametrize("device", ["mouse", "touch"])
def test_save_as_can_insert_at_a_character_boundary(app, tmp_path, device):
    saved = []
    app.files.save_as(app, "冒険1.pyxres", saved.append)
    app.update([])
    files = popup(app)
    x, y = files.filename.screen_origin
    x += 3 + app.theme.fallback_font.text_width("冒険1")
    for kind in ("pointer_down", "pointer_up"):
        app.update(
            [raw_event(kind, x, y + 5, device=device, button=pyxel.MOUSE_BUTTON_LEFT)]
        )
    app.update([raw_event("text", text="_2")])
    files.ok_button.activate()
    assert saved == [tmp_path / "冒険1_2.pyxres"]


def test_keyboard_pages_keep_the_selected_file_in_view(app, tmp_path):
    for i in range(36):
        (tmp_path / f"{i:02}.pyxres").touch()
    app.choose_project()
    app.update([])
    files = popup(app)
    for key, index, first in [
        (pyxel.KEY_END, 35, 24),
        (pyxel.KEY_PAGEUP, 23, 12),
        (pyxel.KEY_HOME, 0, 0),
        (pyxel.KEY_PAGEDOWN, 12, 12),
    ]:
        app.update([raw_event("key_down", key=key), raw_event("key_up", key=key)])
        assert files.listing.selected == index
        assert files.view.scroll_y == first * files.listing.cell_height
    files.view.scroll_to(0, 24 * files.listing.cell_height)
    app.update([raw_event("key_down", key=pyxel.KEY_PAGEDOWN)])
    assert files.listing.selected == 35


def test_save_as_in_parent_keeps_the_name_ready_to_save(app, tmp_path):
    folder = tmp_path / "sprites"
    folder.mkdir()
    app.files.directory = folder
    saved = []
    app.files.save_as(app, "art.pyxres", saved.append)
    app.update([])
    picker = popup(app)
    picker.panel.body.children[0].children[0].activate()
    app.update([])
    assert picker.directory == tmp_path and picker.listing.selected is None
    assert picker.ok_button.text == "SAVE" and picker.filename.focused
    picker.ok_button.activate()
    assert saved == [tmp_path / "art.pyxres"]


def test_backspace_in_the_file_list_returns_to_the_previous_folder(app, tmp_path):
    for i in range(20):
        (tmp_path / f"{i:02}").mkdir()
    app.choose_project()
    app.update([])
    picker = popup(app)
    picker.listing.activate(18)
    assert picker.directory == tmp_path / "18"
    app.update([raw_event("key_down", key=pyxel.KEY_BACKSPACE)])
    app.update([])
    assert picker.directory == tmp_path and picker.listing.selected == 18
    assert picker.view.scroll_y > 0


def test_save_copy_takes_the_palette_and_blocks_the_original_name(app, tmp_path):
    path = tmp_path / "art.pyxres"
    app._save_to(path, None)
    companion = path.with_suffix(".pyxpal")
    companion.write_text("123456\n" * 16)
    app.open_project(path)
    app.screens["sound"].insert(28)
    path.write_bytes(b"external")
    app.save()
    assert popup(app).panel.body.children[0].text == str(path)
    assert "SAVED " not in app.status_text()
    popup(app).ok_button.activate()
    picker = popup(app)
    picker.listing.request_focus()
    picker.listing.activate(picker.entries.index(path))
    assert popup(app) is picker and picker.problem.visible
    assert app.dirty and path.read_bytes() == b"external"
    picker.filename.request_focus()
    app.update([raw_event("text", text="copy")])
    picker.ok_button.activate()
    assert app.path == tmp_path / "copy.pyxres" and not app.dirty
    assert app.path.with_suffix(".pyxpal").read_text() == companion.read_text()
    assert path.read_bytes() == b"external"


def test_save_as_names_both_files_before_replacing_them(app, tmp_path):
    path = tmp_path / "art.pyxres"
    palette = path.with_suffix(".pyxpal")
    path.write_bytes(b"original")
    palette.write_text("abcdef\n")
    app.save(save_as=True)
    picker = popup(app)
    picker.listing.request_focus()
    picker.listing.activate(picker.entries.index(path))
    dialog = popup(app)
    assert [label.text for label in dialog.panel.body.children] == [
        str(path),
        str(palette),
    ]
    dialog.cancel_button.activate()
    assert path.read_bytes() == b"original" and palette.read_text() == "abcdef\n"


@pytest.mark.parametrize(
    "resource, palette, changed",
    [
        (True, False, "palette"),
        (False, True, "resource"),
        (True, True, "palette"),
        (True, True, "resource"),
    ],
)
def test_save_as_rechecks_both_files_on_confirmation(
    app, tmp_path, resource, palette, changed
):
    path = tmp_path / "art.pyxres"
    companion = path.with_suffix(".pyxpal")
    if resource:
        path.write_bytes(b"original")
    if palette:
        companion.write_text("abcdef\n")
    app.screens["sound"].insert(28)
    app.save(save_as=True)
    picker = popup(app)
    picker.listing.request_focus()
    picker.filename.value = path.name
    picker.ok_button.activate()
    if changed == "palette":
        companion.write_text("fedcba\n")
    else:
        path.write_bytes(b"external")
    popup(app).ok_button.activate()
    assert popup(app) is picker and picker.problem.visible
    assert app.path is None and app.dirty
    assert path.read_bytes() == (b"external" if changed == "resource" else b"original")
    assert companion.read_text() == ("fedcba\n" if changed == "palette" else "abcdef\n")
    picker.ok_button.activate()
    assert len(popup(app).panel.body.children) == 2
    popup(app).ok_button.activate()
    assert app.path == path and not app.dirty


@pytest.mark.parametrize("suffix", [".pyxres", ".pyxpal"])
def test_save_as_leaves_files_created_during_serialization_alone(
    app, tmp_path, monkeypatch, suffix
):
    path = tmp_path / "art.pyxres"
    external = path.with_suffix(suffix)
    write = project.pyxel_binding._write_resource

    def concurrent_write(*args, **kwargs):
        write(*args, **kwargs)
        external.write_bytes(b"123456\n")

    monkeypatch.setattr(project.pyxel_binding, "_write_resource", concurrent_write)
    app.screens["sound"].insert(28)
    app._save_to(path, None)
    assert app.path is None and app.dirty and app.save_error
    assert list(tmp_path.iterdir()) == [external]
    assert external.read_bytes() == b"123456\n"


@pytest.mark.parametrize("bank", [False, True])
def test_cut_survives_saving_the_source_and_starting_another_project(
    app, tmp_path, bank
):
    path = tmp_path / "sprites.pyxres"
    pyxel.images[0].pset(1, 2, 8)
    app._save_to(path, None)
    app.screens["image"].view.selection = (1, 2, 1, 1)
    shortcut(app, pyxel.KEY_X, shift=bank)
    assert pyxel.images[0].pget(1, 2) == 0
    shortcut(app, pyxel.KEY_N)
    popup(app).ok_button.activate()
    assert app.path is None and not app.dirty
    page = app.screens["image"]
    page.view.selection = (9, 4, 1, 1)
    x, y = (1, 2) if bank else (9, 4)
    shortcut(app, pyxel.KEY_V, shift=bank)
    assert pyxel.images[0].pget(x, y) == 8 and app.dirty
    shortcut(app, pyxel.KEY_Z)
    assert pyxel.images[0].pget(x, y) == 0 and not app.dirty and not page.can_undo
    app.open_project(path)
    assert pyxel.images[0].pget(1, 2) == 0


@pytest.mark.parametrize("bank", [False, True])
def test_pasting_color_numbers_previews_only_a_changed_palette(app, tmp_path, bank):
    path = tmp_path / "night.pyxres"
    colors = list(pyxel.DEFAULT_COLORS)
    colors[8], colors[12] = colors[12], colors[8]
    write_palette(path, colors)
    pyxel.images[0].pset(0, 0, 8)
    app.screens["image"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_C, shift=bank)
    app.open_project(path)
    image = app.screens["image"]
    image.view.selection = (3, 2, 1, 1)
    shortcut(app, pyxel.KEY_V, shift=bank)
    assert popup(app).panel.title == (
        "PASTE OVER IMAGE 0?" if bank else "PASTE 1X1 PX?"
    )
    popup(app).dismiss()
    assert not app.dirty and not any(bytes(image.resource.data_ptr()))
    shortcut(app, pyxel.KEY_V, shift=bank)
    popup(app).accept()
    x, y = (0, 0) if bank else (3, 2)
    assert image.resource.pget(x, y) == 8
    assert app.project.colors == colors
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty


def test_clipped_paste_checks_only_pixels_inside_the_image(app, tmp_path):
    path = tmp_path / "small.pyxres"
    write_palette(path, list(pyxel.DEFAULT_COLORS[:8]))
    pyxel.images[0].set(0, 0, ["78"])
    app.screens["image"].view.selection = (0, 0, 2, 1)
    shortcut(app, pyxel.KEY_C)
    app.open_project(path)
    image = app.screens["image"]
    image.view.selection = (255, 0, 1, 1)
    shortcut(app, pyxel.KEY_V)
    assert image.resource.pget(255, 0) == 7 and "CLIPPED" in app.status_text()
    shortcut(app, pyxel.KEY_Z)
    image.view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_V)
    assert "PALETTE" in app.status_text() and not app.dirty


@pytest.mark.parametrize("bank", [False, True])
def test_map_from_another_project_explains_blank_tiles(app, tmp_path, bank):
    path = tmp_path / "other.pyxres"
    pyxel.images[0].pset(16, 0, 7)
    pyxel.save(str(path))
    pyxel.images[0].rect(8, 0, 8, 8, 9)
    pyxel.tilemaps[0].pset(0, 0, (1, 0))
    app.switch("tilemap")
    app.screens["tilemap"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_C, shift=bank)
    app.open_project(path)
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_V, shift=bank)
    app.update([raw_event("pointer_move", 60, 70)])
    assert "LOCAL IMAGE 0" in app.status_text()
    assert "IMPORT TILE ART" in app.status_text()
    assert page.resource.pget(0, 0) == (1, 0) and pyxel.images[0].pget(8, 0) == 0
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty


@pytest.mark.parametrize("bank", [False, True])
def test_a_smaller_palette_rejects_unavailable_colors_without_losing_the_copy(
    app, tmp_path, bank
):
    path = tmp_path / "mono.pyxres"
    pyxel.save(str(path))
    path.with_suffix(".pyxpal").write_text("000000\nffffff\n")
    pyxel.images[0].pset(0, 0, 8)
    app.screens["image"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_C, shift=bank)
    app.open_project(path)
    app.screens["image"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_V, shift=bank)
    assert "PALETTE" in app.status_text() and not app.dirty
    app.new_project()
    app.screens["image"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_V, shift=bank)
    assert pyxel.images[0].pget(0, 0) == 8


@pytest.mark.parametrize("bank", [False, True])
def test_pasting_a_map_warns_when_the_same_image_number_is_smaller(app, tmp_path, bank):
    path = tmp_path / "small.pyxres"
    pyxel.images[0] = pyxel.Image(8, 8)
    pyxel.save(str(path))
    app.new_project()
    app.switch("tilemap")
    pyxel.tilemaps[0].pset(0, 0, (4, 5))
    app.screens["tilemap"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_C, shift=bank)
    app.open_project(path)
    app.switch("tilemap")
    app.screens["tilemap"].view.selection = (0, 0, 1, 1)
    shortcut(app, pyxel.KEY_V, shift=bank)
    assert "TILE 4,5 OUTSIDE IMAGE 0" in app.status_text()
    shortcut(app, pyxel.KEY_Z)
    assert pyxel.tilemaps[0].pget(0, 0) == (0, 0) and not app.dirty


def test_save_copy_finishes_the_requested_new_project_only_after_saving(app, tmp_path):
    path = tmp_path / "original.pyxres"
    app._save_to(path, None)
    app.screens["sound"].insert(28)
    path.write_bytes(b"external")
    app.new_project()
    for _ in range(3):
        assert app.path == path and app.dirty
        popup(app).ok_button.activate()
    assert app.path is None and not app.dirty and not pyxel.sounds[0].notes
    assert path.read_bytes() == b"external"
    app.open_project(tmp_path / "original_copy.pyxres")
    assert list(pyxel.sounds[0].notes) == [28]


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
    app.project.colors[12] = 0x123456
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
    assert app.project.colors[12] == 0x123456
    app.screens["sound"].insert(28)
    app.top_bar.save.dispatch("click")
    assert not app.dirty
    shortcut(app, pyxel.KEY_S, shift=True)
    app.update([raw_event("text", text="copy")])
    popup(app).ok_button.activate()
    assert app.path == folder / "copy.pyxres" and path.is_file()
    copied = app.path.with_suffix(".pyxpal").read_text()
    assert copied == path.with_suffix(".pyxpal").read_text()


@pytest.mark.parametrize("companion", [False, True])
def test_failed_save_and_cancelled_replacement_preserve_the_project(
    app, tmp_path, monkeypatch, companion
):
    source, target = tmp_path / "before.pyxres", tmp_path / "target.pyxres"
    sound = app.screens["sound"]
    if companion:
        app.project.colors[12] = 0x123456
    app._save_to(source, None)
    target.write_bytes(b"other")
    if companion:
        target.with_suffix(".pyxpal").write_text("abcdef\n")
    files = {path: path.read_bytes() for path in tmp_path.iterdir()}
    assert len(files) == 2 * (1 + companion)
    sound.insert(28)
    shortcut(app, pyxel.KEY_N)
    popup(app).cancel_button.activate()
    assert app.path == source and app.dirty and sound.can_undo
    replace = Path.replace

    def fail_resource(path, destination):
        if destination == target:
            raise OSError("cannot replace resource")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", fail_resource)
    app._save_to(target, None)
    assert app.save_error and app.dirty and app.path == source
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == files
    popup(app).ok_button.activate()
    monkeypatch.setattr(Path, "replace", replace)
    app._save_to(target, None)
    assert app.path == target and not app.save_error and not app.dirty
    assert sound.can_undo
    if companion:
        assert "123456" in target.with_suffix(".pyxpal").read_text()


def test_open_failure_and_save_point_survive_undo(app, tmp_path):
    sound = app.screens["sound"]
    sound.insert(28)
    app._save_to(tmp_path / "saved.pyxres", None)
    sound.insert(31)
    sound.undo()
    assert not app.dirty
    bad = tmp_path / "broken.pyxres"
    bad.write_bytes(b"broken")
    app.open_project(bad)
    assert app.screens["sound"] is sound and list(pyxel.sounds[0].notes) == [28]
    popup(app).ok_button.activate()
    sound.redo()
    assert app.dirty and list(pyxel.sounds[0].notes) == [28, 31]


def test_saving_over_a_project_preserves_each_files_permissions(app, tmp_path):
    path = tmp_path / "private.pyxres"
    palette = path.with_suffix(".pyxpal")
    path.write_bytes(b"original")
    palette.write_text("abcdef\n")
    path.chmod(0o600)
    palette.chmod(0o640)
    modes = [S_IMODE(p.stat().st_mode) for p in (path, palette)]
    app.project.colors[12] = 0x654321
    app._save_to(path, None)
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
    app.screens["sound"].insert(28)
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
    app.screens["sound"].insert(28)
    shortcut(app, pyxel.KEY_N)
    dialog = popup(app)
    app.update([raw_event("close_request")])
    assert popup(app) is dialog
    assert app._state().message_text == "FINISH OR CANCEL THE DIALOG FIRST"


def test_a_folder_that_refuses_a_save_is_named_in_the_error(app, tmp_path, monkeypatch):
    def refuse(*, dir):
        raise PermissionError(errno.EACCES, "Permission denied", f"{dir}/tmp1234")

    monkeypatch.setattr(project, "TemporaryDirectory", refuse)
    with pytest.raises(PermissionError) as error:
        project.save_project(tmp_path / "game.pyxres", app.project, current=None)
    assert str(error.value) == f"PERMISSION DENIED: {tmp_path}"
    assert not list(tmp_path.iterdir())


def test_saving_keeps_read_only_files_and_links(app, tmp_path):
    locked = tmp_path / "locked.pyxres"
    app._save_to(locked, None)
    before = locked.read_bytes()
    locked.chmod(0o444)
    app.screens["sound"].insert(28)
    app.save()
    assert app.save_error and app.dirty and locked.read_bytes() == before
    popup(app).ok_button.activate()

    target = tmp_path / "real" / "game.pyxres"
    target.parent.mkdir()
    app._save_to(target, None)
    link = tmp_path / "game.pyxres"
    link.symlink_to(target)
    app.open_project(link)
    before = target.read_bytes()
    app.screens["sound"].insert(28)
    app.save()
    assert link.is_symlink() and not app.dirty and target.read_bytes() != before

    palette = target.with_suffix(".pyxpal")
    palette.write_text("abcdef\n")
    other = tmp_path / "other.pyxres"
    other.with_suffix(".pyxpal").symlink_to(palette)
    app.project.colors[12] = 0x654321
    app._save_to(other, None)
    assert other.with_suffix(".pyxpal").is_symlink()
    assert "654321" in palette.read_text()


def test_multiple_files_open_only_the_marked_entries(app, tmp_path):
    paths = [tmp_path / f"{k}.pyxres" for k in range(3)]
    for path in paths:
        path.touch()
    picked = []
    app.files.open(app, picked.extend, multiple=True)
    dialog = popup(app)
    app.update([])
    assert not dialog.mark.enabled
    assert (
        dialog.mark_count.x == dialog.mark.x + dialog.mark.width + app.theme.group_gap
    )
    for path in paths:
        dialog.listing.select(dialog.entries.index(path))
        dialog.mark.activate()
        assert dialog.mark.text == "UNMARK"
    frame = pyxel.Image(app.width, app.height)
    app.update([])
    app.draw(frame)
    x, y = dialog.listing.screen_origin
    h = dialog.listing.cell_height
    assert frame.pget(x + 2, y + h + 5) != app.theme.selection
    assert frame.pget(x + 2, y + 2 * h + 5) == app.theme.selection
    dialog.mark.activate()
    assert dialog.mark.text == "MARK" and dialog.ok_text == "OPEN 2"
    dialog.ok_button.activate()
    assert picked == paths[:2]


def test_import_distinguishes_long_sources_and_reveals_the_art_on_redo(app, tmp_path):
    paths = []
    for letter, color in (("A", 9), ("B", 12)):
        path = tmp_path / ("valley" * 7 + letter + "dungeon" * 6 + ".pyxres")
        pyxel.images[0].rect(192, 144, 16, 16, color)
        pyxel.save(str(path))
        paths.append(str(path))
    app.new_project()
    image = app.screens["image"]
    app.update([])
    image.view.zoom = 16
    image.resource.pset(0, 0, 4)
    app.show_message("SAVED", until_input=True)
    app.update([raw_event("file_drop", data=paths)])
    page = app.screens["import"]
    assert "SAVED" not in app.status_text()
    assert "A" in page.summary.text
    page.show_source(page.current + 1)
    assert "B" in page.summary.text
    page.ok.activate()
    for redo in (False, True):
        if redo:
            shortcut(app, pyxel.KEY_Z)
            assert not pyxel.images[1].pget(192, 144)
            image.index.value = 0
            shortcut(app, pyxel.KEY_Y)
        app.update([])
        assert image.index.value == 1 and image.resource.pget(192, 144) == 12
        assert pyxel.images[0].pget(0, 0) == 4
        assert image.view.visible_units() == (192, 144, 16, 16)


def test_import_reveals_the_full_tilemap_patch(app, tmp_path):
    path = tmp_path / "castle.pyxres"
    pyxel.tilemaps[0].pset(192, 144, (0, 1))
    pyxel.tilemaps[0].pset(207, 159, (2, 0))
    pyxel.save(str(path))
    app.new_project()
    app.top_bar.tabs.value = "tilemap"
    screen = app.screens["tilemap"]
    screen.view.zoom = 2
    app.update([])
    app.update([raw_event("file_drop", data=(str(path),))])
    app.screens["import"].ok.activate()
    app.update([])
    assert screen.view.visible_units() == (192, 144, 16, 16)


@pytest.mark.parametrize("with_art", [False, True])
def test_import_explains_empty_local_dependencies_without_inventing_choices(
    app, tmp_path, with_art
):
    path = tmp_path / "scene.pyxres"
    pyxel.tilemaps[0].pset(1, 2, (1, 0))
    pyxel.musics[0].set([5])
    if with_art:
        pyxel.images[0].pset(8, 0, 7)
        pyxel.sounds[5].set("c2", "t", "5", "n", 15)
    pyxel.save(str(path))
    app.new_project()
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    page.no_items.activate()
    for i, item in enumerate(page.sources[page.current]["items"]):
        if item["kind"] not in ("TILEMAP", "MUSIC"):
            continue
        check = page.items.children[i].children[0]
        check.value = True
        expected = "IMAGE 0" if item["kind"] == "TILEMAP" else "SOUND 5"
        assert f"LOCAL {expected}" in page.references.text
        assert ("INCLUDE" in page.references.text) == with_art
        assert page.ok.enabled
        check.value = False


def test_import_explains_capacity_and_resolves_an_unavailable_image(app, tmp_path):
    pyxel.images[:] = [pyxel.Image(32, 32) for _ in range(6)]
    pyxel.tilemaps[0] = pyxel.Tilemap(8, 8, 5)
    path = tmp_path / "large.pyxres"
    pyxel.save(str(path))
    app.new_project()
    app.top_bar.open.dispatch("select", "import")
    page = app.screens["import"]
    page.add_files([path])
    assert "6 IMAGES FOR 3 SLOTS" in page.summary.text and not page.ok.enabled
    page.no_items.activate()
    page.items.children[6].children[0].value = True
    assert not page.ok.enabled and "MISSING IMAGE 5" in page.summary.text
    assert not app.dirty and pyxel.tilemaps[0].imgsrc == 0
    page.items.children[5].children[0].value = True
    page.slot_fields[0].value = 2
    assert page.ok.enabled and page.notes[1][2].text == "TILES FROM IMAGE 2"
    page.ok.activate()
    assert pyxel.tilemaps[0].imgsrc == 2 and pyxel.images[2].width == 32
    app.step_history(False)
    assert pyxel.tilemaps[0].imgsrc == 0 and pyxel.images[2].width == 256


@pytest.mark.parametrize(
    "size,used,sequence",
    [(4, 2, [0, 2, 3]), (10, 4, [0, 1, 2, 4, 5, 7, 8, 10, 11])],
)
def test_import_fits_sound_groups_around_existing_notes(
    app, tmp_path, size, used, sequence
):
    path = tmp_path / "song.pyxres"
    for i in sequence:
        pyxel.sounds[i].notes[:] = [24 + i]
    pyxel.musics[0].set(sequence)
    pyxel.save(str(path))
    app.new_project()
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(size)]
    pyxel.sounds[used].notes[:] = [11]
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    assert page.ok.enabled and not page.replacements
    page.ok.activate()
    assert pyxel.sounds[used].notes[:] == [11]
    assert [pyxel.sounds[i].notes[0] for i in pyxel.musics[0].seqs[0]] == [
        24 + i for i in sequence
    ]
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty and pyxel.sounds[used].notes[:] == [11]


def test_import_names_the_maps_and_songs_still_using_replaced_data(app, tmp_path):
    path = tmp_path / "changes.pyxres"
    pyxel.images[0].pset(9, 0, 7)
    pyxel.sounds[0].notes[:] = [32]
    pyxel.save(str(path))
    app.new_project()
    pyxel.tilemaps[0].pset(2, 3, (1, 0))
    pyxel.tilemaps[1].imgsrc = 1
    pyxel.musics[3].seqs[:] = [[], [], [], [], [0]]
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    for field in page.slot_fields:
        field.value = 0
    page.ok.activate()
    dialog = popup(app)
    lines = [label.text for label in dialog.panel.body.children]
    assert "IMAGE 0 USED BY MAPS: 0" in lines  # Not the untouched maps
    assert "MUSIC USING REPLACED SOUNDS: 3" in lines
    dialog.cancel_button.activate()
    assert not app.dirty


def test_import_keeps_manual_slots_and_reviews_new_conflicts(app, tmp_path):
    path = tmp_path / "art.pyxres"
    for i in (0, 1):
        pyxel.images[i].pset(1, 1, 7 + i)
    pyxel.save(str(path))
    app.new_project()
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    first, second = page.slot_fields
    first.value = 1
    assert second.value == 0 and page.ok.enabled
    second.value = 1
    assert not page.ok.enabled
    second.value = 0
    page.ok.activate()
    assert pyxel.images[1].pget(1, 1) == 7
    pyxel.images[1].pset(1, 1, 14)
    app.top_bar.open.dispatch("select", "import")
    page.ok.activate()
    popup(app).cancel_button.activate()
    assert pyxel.images[1].pget(1, 1) == 14


def test_import_checks_missing_sounds_and_shows_actual_references(app, tmp_path):
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(81)]
    pyxel.sounds[80].notes[:] = [24]
    pyxel.musics[0].set([2, 80], [], [], [], [7])
    path = tmp_path / "song.pyxres"
    pyxel.save(str(path))
    app.new_project()
    app.top_bar.open.dispatch("select", "import")
    page = app.screens["import"]
    page.add_files([path])
    check = page.items.children[0].children[0]
    check.value = False
    assert not page.ok.enabled and "MISSING SOUND 80" in page.summary.text
    check.value = True
    page.slot_fields[0].value = 12
    assert page.ok.enabled and page.notes[1][2].text == "SOUNDS 2,7,12"
    page.ok.activate()
    assert [list(seq) for seq in pyxel.musics[0].seqs] == [[2, 12], [], [], [], [7]]
    assert list(pyxel.sounds[12].notes) == [24]


def test_import_keeps_an_unassigned_sound_distinct_unless_manually_merged(
    app, tmp_path
):
    pyxel.sounds[1].notes[:] = [24]
    pyxel.musics[0].set([0, 1, 2])
    path = tmp_path / "rests.pyxres"
    pyxel.save(str(path))
    app.new_project()
    app.top_bar.open.dispatch("select", "import")
    page = app.screens["import"]
    page.add_files([path])
    assert page.slot_fields[0].value == 1
    assert page.notes[1][2].text == "SOUNDS 0-2"
    page.slot_fields[0].value = 0
    assert page.notes[1][2].text == "SOUNDS 0,2"
    page.ok.activate()
    popup(app).ok_button.activate()
    assert list(pyxel.musics[0].seqs[0]) == [0, 0, 2]


def test_import_releases_skipped_slots_and_keeps_manual_choices_across_pages(
    app, tmp_path
):
    paths = [tmp_path / d / "art.pyxres" for d in ("one", "two")]
    for i in range(2):
        pyxel.images[i].pset(0, 0, 7 + i)
    for i in range(12):
        pyxel.sounds[2 * i].notes[:] = [24]
    for path in paths:
        path.parent.mkdir()
        pyxel.save(str(path))
    app.new_project()
    pyxel.images[0].pset(0, 0, 1)
    app.update([raw_event("file_drop", data=tuple(map(str, paths)))])
    page = app.screens["import"]
    k = page.current
    assert page.source_names[k : k + 2] == [str(p.relative_to(tmp_path)) for p in paths]
    assert page.next.visible and page.destinations[k, 1] == 2
    page.items.children[0].children[0].value = False
    assert page.destinations[k, 1] == 1
    page.slot_fields[0].value = 2
    page.next.activate()
    page.no_items.activate()
    assert not page.ok.enabled and not page.slot_fields
    page.all_items.activate()
    assert page.destinations[k, 1] == 2 and page.destinations[k, 0] == 1
    page.no_items.activate()
    page.show_page(0)
    page.items.children[1].children[0].value = True
    assert page.summary.text.startswith("1 ITEM")
    page.ok.activate()
    assert [img.pget(0, 0) for img in pyxel.images] == [1, 0, 8]
    assert not any(s.notes for s in pyxel.sounds)
    app.step_history(False)
    assert [img.pget(0, 0) for img in pyxel.images] == [1, 0, 0]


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


@pytest.mark.parametrize("count", [8, 17, 33, 64, 70])
def test_sound_banks_keep_the_full_keyboard_in_reach(app, tmp_path, count):
    path = tmp_path / "bank.pyxres"
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(count)]
    pyxel.sounds[0].notes[:] = [59]
    pyxel.save(str(path))
    app.open_project(path)
    app.switch("sound")
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    sound = app.screens["sound"]
    assert len(pyxel.sounds) == count
    assert sound.keys.lit == sound.held_note() == 36
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])
    view = sound.roll_view
    view.scroll_to(0, 10000)
    assert view.scroll_y + view.view_height == view.content_height
    assert sound.keys.note_at(13, sound.keys.height - 2) == 0
    app.update([raw_event("key_down", key=pyxel.KEY_Z)])
    assert sound.keys.lit == sound.held_note() == 0
    app.update([raw_event("key_up", key=pyxel.KEY_Z)])


def test_editing_sound_only_resource_preserves_other_runtime_banks(app, tmp_path):
    path = tmp_path / "sound.pyxres"
    pyxel.sounds[0].notes[:] = [12]
    pyxel.save(
        str(path), exclude_images=True, exclude_tilemaps=True, exclude_musics=True
    )
    app.open_project(path)
    app.switch("sound")
    app.screens["sound"].insert(24)
    app.save()
    pyxel.images[0].pset(0, 0, 7)
    pyxel.tilemaps[0].pset(0, 0, (3, 4))
    pyxel.musics[0].set([1])
    pyxel.load(str(path))
    assert list(pyxel.sounds[0].notes) == [12, 24]
    assert pyxel.images[0].pget(0, 0) == 7
    assert pyxel.tilemaps[0].pget(0, 0) == (3, 4)
    assert list(pyxel.musics[0].seqs[0]) == [1]


def test_ordinary_save_leaves_external_palette_alone(app, tmp_path):
    path = tmp_path / "game.pyxres"
    app._save_to(path, None)
    companion = path.with_suffix(".pyxpal")
    for data in ("123456\nabcdef\n", "aa3300\nffcc55\n"):
        companion.write_text(data)
        app.screens["sound"].insert(24)
        app.save()
        assert companion.read_text() == data
        app.open_project(path)


@pytest.mark.parametrize("size", [64, 512])
def test_import_lists_every_used_sound_without_truncating_numbers(app, tmp_path, size):
    path = tmp_path / "all.pyxres"
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(size)]
    for sound in pyxel.sounds:
        sound.notes[:] = [24]
    pyxel.save(str(path))
    pyxel.sounds[:] = [pyxel.Sound() for _ in range(size)]
    for i in range(0, size, 2):
        pyxel.sounds[i].notes[:] = [11]
    app.update([raw_event("file_drop", data=(str(path),))])
    app.screens["import"].ok.activate()
    app.update([])
    dialog = popup(app)
    body = dialog.panel.body
    if size == 512:
        body.scroll_to(0, body.content_height)
        app.update([])
        assert body.scroll_y > 0
        body = body.content
    prefix = "REPLACE SOUND "
    rows = [w for w in body.children if w.text.startswith(prefix)]
    assert all(w.theme.text_width(w.text) <= w.width for w in rows)
    assert [int(n) for w in rows for n in w.text[len(prefix) :].split(", ")] == list(
        range(0, size, 2)
    )
    assert dialog.y >= 0 and dialog.y + dialog.height <= app.height
    dialog.cancel_button.activate()
    assert not app.dirty and pyxel.sounds[size - 2].notes[:] == [11]


def test_import_requires_review_of_replacements_on_other_pages(app, tmp_path):
    path = tmp_path / "more.pyxres"
    for i in range(11):
        pyxel.sounds[2 * i].notes[:] = [24]
    pyxel.save(str(path))
    app.new_project()
    for i in range(10, 64):
        pyxel.sounds[i].notes[:] = [26]
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    assert page.summary.text == "11 ITEMS  REPLACE 1 USED SLOT"
    page.ok.activate()
    lines = [label.text for label in popup(app).panel.body.children]
    assert "REPLACE SOUND 10" in lines and "ON PAGE 2" in lines
    assert list(pyxel.sounds[10].notes) == [26]
    assert app.current == "import"
    popup(app).cancel_button.activate()
    page.next.activate()
    assert "REPLACE" in [label.text for label in page.verbs.values()]
    page.ok.activate()
    popup(app).ok_button.activate()
    assert list(pyxel.sounds[10].notes) == [24]
    shortcut(app, pyxel.KEY_Z)
    assert list(pyxel.sounds[10].notes) == [26]


@pytest.mark.parametrize("count", [1, 2, 16, 17, 48, 240])
def test_palette_picking_and_saving_preserve_indices(app, tmp_path, count):
    path = tmp_path / "art.pyxres"
    colors = [i * 62711 for i in range(count)]
    palette = path.with_suffix(".pyxpal")
    data = "".join(f"{color:06x}\n" for color in colors)
    palette.write_text(data)
    pyxel.images[0].pset(1, 2, count - 1)
    pyxel.save(str(path))
    app.open_project(path)
    page = app.screens["image"]
    assert list(pyxel.colors) == [*pyxel.DEFAULT_COLORS, *colors]
    assert page.color == min(8, count - 1)
    page.view.dispatch("pick", 1, 2)
    assert page.color == count - 1
    grid = page.palette.grid
    assert grid.count == count and grid.selected == count - 1
    assert page.display.slots[grid.selected] == ART + count - 1
    if count < 16:
        assert grid.cell_at(120, 24) is None
        app.update([raw_event("key_down", key=pyxel.KEY_8, shift=True)])
        assert page.color == count - 1
    if count > 16:
        app.update([raw_event("key_down", key=pyxel.KEY_8, shift=True)])
        assert page.color == 15
    app.update([])
    app.draw()
    app.screens["sound"].insert(24)
    app.save()
    app.open_project(path)
    assert palette.read_text() == data and pyxel.images[0].pget(1, 2) == count - 1


def test_short_palette_keeps_legacy_pixels_without_offering_missing_colors(
    app, tmp_path
):
    path = tmp_path / "old.pyxres"
    path.with_suffix(".pyxpal").write_text("123456\n654321\n")
    pyxel.images[0].pset(0, 0, 8)
    pyxel.save(str(path))
    app.open_project(path)
    page = app.screens["image"]
    app.update([])
    app.draw()
    x, y = page.view.screen_origin
    assert pyxel.screen.pget(x + 3, y + 3) == ART + 1
    page.view.dispatch("pick", 0, 0)
    assert page.color == 1
    app.save()
    app.open_project(path)
    assert pyxel.images[0].pget(0, 0) == 8


def test_palette_too_large_leaves_current_project_intact(app, tmp_path):
    path = tmp_path / "full.pyxres"
    pyxel.save(str(path))
    path.with_suffix(".pyxpal").write_text("010203\n" * 257)
    pyxel.images[0].pset(3, 3, 8)
    old = app.screens
    app.open_project(path)
    assert app.screens is old and pyxel.images[0].pget(3, 3) == 8
    assert len(pyxel.colors) == 32


@pytest.mark.parametrize("index", [1, 16])
def test_import_warns_when_project_colors_differ_and_blocks_missing_indices(
    app, tmp_path, index
):
    path = tmp_path / "source.pyxres"
    path.with_suffix(".pyxpal").write_text("aabbcc\n" * 17)
    pyxel.images[0].pset(2, 3, index)
    pyxel.save(str(path))
    app.new_project()
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    assert page.ok.enabled == (index == 1)
    if index == 1:
        assert "COLORS WILL CHANGE" in page.summary.text
        page.ok.activate()
        assert pyxel.images[0].pget(2, 3) == 1
    else:
        assert "MISSING COLORS" in page.summary.text
        assert pyxel.images[0].pget(2, 3) == 0


@pytest.mark.parametrize("name", ["sound", "music"])
def test_import_undo_and_redo_after_return_to_audio(app, tmp_path, name):
    path = tmp_path / "music.pyxres"
    pyxel.sounds[0].notes[:] = [24]
    pyxel.save(str(path))
    app.new_project()
    app.switch(name)
    app.update([raw_event("file_drop", data=(str(path),))])
    app.screens["import"].ok.activate()
    assert app.current == name and list(pyxel.sounds[0].notes) == [24]
    shortcut(app, pyxel.KEY_Z)
    assert not pyxel.sounds[0].notes
    shortcut(app, pyxel.KEY_Z, shift=True)
    assert list(pyxel.sounds[0].notes) == [24]


def test_import_history_follows_the_originating_editor(app, tmp_path):
    path = tmp_path / "art.pyxres"
    pyxel.images[0].pset(0, 0, 9)
    pyxel.save(str(path))
    app.new_project()
    app.switch("tilemap")
    tiles = app.screens["tilemap"]
    patch = pyxel.Tilemap(1, 1, 0)
    patch.pset(0, 0, (1, 1))
    tiles.place(0, (2, 2, 1, 1), patch)
    app._save_to(tmp_path / "original.pyxres", None)
    app.update([raw_event("file_drop", data=(str(path),))])
    app.screens["import"].ok.activate()
    assert app.current == "tilemap" and pyxel.images[1].pget(0, 0) == 9
    shortcut(app, pyxel.KEY_Z)
    assert pyxel.images[1].pget(0, 0) == 0 and tiles.resource.pget(2, 2) == (1, 1)
    shortcut(app, pyxel.KEY_Z, shift=True)
    assert pyxel.images[1].pget(0, 0) == 9
    shortcut(app, pyxel.KEY_Z)
    tiles.place(0, (3, 3, 1, 1), patch)
    assert not app.screens["import"].can_redo


def test_recent_files_distinguish_equal_names_by_parent_directory(app, tmp_path):
    for folder in ("one", "two"):
        directory = tmp_path / folder / "data"
        directory.mkdir(parents=True)
        app._save_to(directory / "game.pyxres", None)
    assert [
        text for path, text in app.top_bar.open.items if isinstance(path, Path)
    ] == [str(Path(folder) / "data" / "game.pyxres") for folder in ("two", "one")]


def test_save_as_copies_all_colors_and_reopens_without_the_original(app, tmp_path):
    path = tmp_path / "source.pyxres"
    palette = path.with_suffix(".pyxpal")
    palette.write_text("abcdef\n" * 239 + "102030\n")
    pyxel.images[0].pset(3, 4, 239)
    pyxel.save(str(path))
    app.open_project(path)
    copy = tmp_path / "copy.pyxres"
    app._save_to(copy, None)
    assert copy.with_suffix(".pyxpal").read_bytes() == palette.read_bytes()
    app.new_project()
    app.open_project(copy)
    assert len(pyxel.colors) == 256 and pyxel.colors[255] == 0x102030
    assert pyxel.images[0].pget(3, 4) == 239


def write_palette(path, colors):
    data = "".join(f"{color:06X}\n" for color in colors)
    path.with_suffix(".pyxpal").write_text(data)
    pyxel.save(str(path))
    return data


@pytest.mark.parametrize("count", [241, 255, 256])
def test_large_palette_preserves_all_project_indices_across_screens(
    app, tmp_path, count
):
    path = tmp_path / "gray.pyxres"
    colors = [i * 0x010101 for i in range(count)]
    for i in range(count):
        pyxel.images[0].pset(i % 16, i // 16, i)
    data = write_palette(path, colors)
    app.open_project(path)
    page = app.screens["image"]
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    ox, oy = page.view.screen_origin
    for i, rgb in enumerate(colors):
        slot = frame.pget(ox + (i % 16) * 8 + 3, oy + (i // 16) * 8 + 3)
        assert pyxel.colors[slot] == rgb
    page.view.dispatch("pick", (count - 1) % 16, (count - 1) // 16)
    assert page.color == page.palette.grid.selected == count - 1
    assert page.palette.grid.count == count
    assert page.palette.color_hint(count - 1) == f"COLOR {count - 1}  #{colors[-1]:06X}"
    x, y = ox + 20 * 8 + 3, oy + 11
    app.update(
        [
            raw_event("pointer_" + kind, x, y, button=pyxel.MOUSE_BUTTON_LEFT)
            for kind in ("down", "up")
        ]
    )
    assert pyxel.images[0].pget(20, 1) == count - 1
    shortcut(app, pyxel.KEY_Z)
    assert pyxel.images[0].pget(20, 1) == 0
    shortcut(app, pyxel.KEY_Z, shift=True)
    app.save()
    assert path.with_suffix(".pyxpal").read_text() == data
    target = tmp_path / "copy.pyxres"
    app._save_to(target, None)
    app.new_project()
    assert list(pyxel.colors) == list(pyxel.DEFAULT_COLORS) * 2
    app.open_project(target)
    assert app.project.colors == colors
    assert pyxel.images[0].pget(20, 1) == count - 1
    assert [pyxel.images[0].pget(i % 16, i // 16) for i in range(count)] == list(
        range(count)
    )


@pytest.mark.parametrize("count", [4, 8, 16, 17, 32, 64, 128, 129, 241, 256])
def test_palette_shows_every_color_and_picks_across_rows(app, tmp_path, count):
    path = tmp_path / "swatches.pyxres"
    colors = [i * 0x010101 for i in range(count)]
    write_palette(path, colors)
    app.open_project(path)
    app.update([])
    page = app.screens["image"]
    grid = page.palette.grid
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    ox, oy = grid.screen_origin
    assert grid.height == grid.row_count * grid.cell_height
    assert page.preview.height >= 53
    assert page.view.view.viewport.screen_rect[2:] == (256, 256)

    def center(i):
        x, y, w, h = grid.cell_rect(i)
        return ox + x + w // 2, oy + y + h // 2

    for i, rgb in enumerate(colors):
        x, y = center(i)
        assert grid.cell_at(x - ox, y - oy) == i
        assert pyxel.colors[frame.pget(x, y)] == rgb
    if count % grid.columns:
        x, y = center(count)
        assert grid.cell_at(x - ox, y - oy) is None
    last = count - 1
    app.update([raw_event("pointer_move", *center(last))])
    assert page.color == min(8, last) and grid.hot == last
    assert app.status_bar.status_text() == page.palette.color_hint(last)
    app.draw(frame)
    x, y, w, h = page.palette.comparison.screen_rect
    assert pyxel.colors[frame.pget(x + 1, y + h // 2)] == colors[page.color]
    assert pyxel.colors[frame.pget(x + w - 2, y + h // 2)] == colors[last]
    button = pyxel.MOUSE_BUTTON_LEFT
    app.update([raw_event("pointer_down", *center(last), button=button)])
    assert page.color == last
    app.update([raw_event("pointer_move", *center(0), button=button)])
    assert page.color == 0
    app.update([raw_event("pointer_up", *center(0), button=button)])
    app.update(
        [
            raw_event("pointer_" + kind, *center(last), device="touch", button=button)
            for kind in ("down", "up")
        ]
    )
    assert grid.selected == page.color == last and not app.dirty


@pytest.mark.parametrize("shift", [0, 16])
def test_single_channel_palette_uses_full_range_for_text(app, tmp_path, shift):
    path = tmp_path / "ramp.pyxres"
    colors = [(i * 73 % 256) << shift for i in range(256)]
    write_palette(path, colors)
    app.open_project(path)
    assert pyxel.colors[app.theme.ink] == 0
    assert pyxel.colors[app.theme.face] == 255 << shift
    # Notes stay readable over the step being played.
    active, note = (pyxel.colors[i] >> shift for i in (app.theme.active, NOTE_COLOR))
    assert 255 - active > 15 and active - note > 63
    slots = app.screens["image"].display.slots
    assert [pyxel.colors[i] for i in slots] == colors


@pytest.mark.parametrize("rgb", [0x202020, 0xEEEEEE])
def test_playback_borrows_the_selection_color_when_its_own_is_unusable(app, rgb):
    assert control_theme(THEME).active == THEME.active
    pyxel.colors[THEME.active] = rgb
    assert control_theme(THEME).active == THEME.selection


@pytest.mark.parametrize("background", [0, 0xFFFFFF])
def test_only_contrasting_color_keeps_text_and_note_selection_visible(
    app, tmp_path, background
):
    path = tmp_path / "contrast.pyxres"
    colors = [background ^ 0xFFFFFF ^ i for i in range(255)] + [background]
    write_palette(path, colors)
    app.open_project(path)
    theme = app.theme
    assert pyxel.colors[theme.face] == pyxel.colors[theme.field] == background
    assert pyxel.colors[theme.ink] != background
    app.switch("sound")
    app.update([])
    sound = app.screens["sound"]
    sound.roll.selection = (2, 3)
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y = sound.roll_view.viewport.screen_origin
    for step in (2, 4):
        assert frame.pget(x + step * sound.roll.pitch, y + 3) == theme.ink

    # The playing step falls back to an outline too.
    assert theme.active == theme.face
    sound.roll.playhead = 9
    app.draw(frame)
    for step in (9, 10):
        assert frame.pget(x + step * sound.roll.pitch, y + 3) == theme.ink
    sound.roll.playhead = None

    # So does a line at any point of a playing clip, however short.
    pyxel.sounds[0].set("c2", "t", "7", "n", 30)
    pyxel.musics[0].set([0])
    app.switch("music")
    music = app.screens["music"]
    lane = music.lanes[0]
    for zoom in ("4X", "1/2X"):
        music.zoom.value = zoom
        app.update([])
        lane.playhead = 0, 0
        app.draw(frame)
        ox, oy = lane.screen_origin
        assert frame.pget(ox + lane.playhead_x(), oy + lane.height - 5) == theme.ink
    app.switch("sound")
    app.update([])

    sound.roll_view.scroll_to(0, 0)
    app.update([])
    x, y = sound.keys.screen_origin
    for scroll in (0, 60, 120, 180):
        sound.roll_view.scroll_to(0, scroll)
        assert sound.roll_view.scroll_y == scroll
        for dx, dy, mark in (
            (25, 3, theme.ink),
            (13, 7, theme.face),
            (25, 115, theme.ink),
        ):
            app.update([raw_event("pointer_move", x + dx, y + dy)])
            app.draw(frame)
            assert frame.pget(x + dx, y + dy) == mark

    app.new_project()
    assert app.theme.selection != app.theme.face


def test_repeated_rgb_keeps_independent_indices_and_last_color_for_old_pixels(
    app, tmp_path
):
    path = tmp_path / "repeated.pyxres"
    colors = [0x123456] * 239 + [0xFF00FF, 0x123456]
    for x, index in enumerate((0, 239, 240, 255)):
        pyxel.images[0].pset(x, 0, index)
    write_palette(path, colors)
    app.open_project(path)
    page = app.screens["image"]
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    ox, oy = page.view.screen_origin
    assert [pyxel.colors[frame.pget(ox + i * 8 + 3, oy + 3)] for i in range(4)] == [
        0x123456,
        0xFF00FF,
        0x123456,
        0x123456,
    ]
    assert list(pyxel.colors[:ART]) == list(pyxel.DEFAULT_COLORS)
    for i, index in enumerate((0, 239, 240)):
        page.view.dispatch("pick", i, 0)
        assert page.color == index
    app.save()
    app.open_project(path)
    assert [pyxel.images[0].pget(i, 0) for i in range(4)] == [0, 239, 240, 255]


def test_import_compares_project_colors_even_when_they_share_ui_slots(app, tmp_path):
    path = tmp_path / "art.pyxres"
    colors = [*range(240), *pyxel.DEFAULT_COLORS]
    pyxel.images[0].pset(3, 3, 255)
    write_palette(path, colors)
    app.open_project(path)
    assert list(pyxel.colors[:ART]) == list(pyxel.DEFAULT_COLORS)
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    assert page.ok.enabled and "COLORS WILL CHANGE" not in page.summary.text
    page.ok.activate()
    assert pyxel.images[1].pget(3, 3) == 255
    app.switch("tilemap")
    pyxel.tilemaps[0].imgsrc = 1
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    view = app.screens["tilemap"].view
    x, y = view.screen_origin
    assert (
        pyxel.colors[frame.pget(x + 3 * view.unit // 8, y + 3 * view.unit // 8)]
        == colors[255]
    )


def test_drop_and_picker_preview_project_colors_until_confirmed(app, tmp_path):
    logo = tmp_path / "画像.png"
    logo.write_bytes((sample.ASSETS / "pyxel_logo_38x16.png").read_bytes())
    colors = list(range(255)) + [0x2B335F]
    path = tmp_path / "custom.pyxres"
    pyxel.images[0].pset(0, 0, 93)
    write_palette(path, colors)
    app.open_project(path)
    app.update([raw_event("file_drop", data=(str(logo),))])
    dialog = popup(app)
    assert dialog.preview.pget(0, 0) == 93 and dialog.preview.pget(5, 5) == 255
    dialog.clear.activate()
    assert dialog.preview.pget(0, 0) == 0
    dialog.dismiss()
    assert not app.dirty and pyxel.images[0].pget(0, 0) == 93
    app.top_bar.open.dispatch("select", "asset")
    files = popup(app)
    assert path not in files.entries
    files.listing.activate(files.entries.index(logo))
    dialog = popup(app)
    dialog.snap.activate()
    dialog.left.step(1)
    assert dialog.canvas.selection == (8, 0, 38, 16)
    dialog.left.step(100)
    dialog.left.step(1)
    assert dialog.left.value == 248 and dialog.canvas.selection[2] == 8
    dialog.left.step(-100)
    assert dialog.left.value == -32
    dialog.left.step(4)
    dialog.ok_button.activate()
    assert pyxel.images[0].pget(0, 0) == 93 and pyxel.images[0].pget(5, 5) == 255
    assert app.dirty and list(app.project.colors) == colors
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty and pyxel.images[0].pget(5, 5) == 0
    shortcut(app, pyxel.KEY_Z, shift=True)
    assert pyxel.images[0].pget(5, 5) == 255


def test_tmx_preview_counts_partial_tiles_in_the_visible_crop(app, tmp_path):
    path = tmp_path / "edge.tmx"
    path.write_text(
        '<map tilewidth="8" tileheight="8"><tileset firstgid="1" columns="32"/>'
        '<layer width="2" height="1"><data encoding="csv">1,2</data></layer></map>'
    )
    pyxel.images[0] = pyxel.Image(12, 8)
    app.update([raw_event("file_drop", data=(str(path),))])
    dialog = popup(app)
    assert dialog.missing.visible and dialog.missing.text.startswith("1 CELL ")
    position = dialog.left.screen_origin
    dialog.left.step(255)
    app.update([])
    assert not dialog.missing.text and dialog.result.text == "CROPPED TO 1X1"
    assert dialog.left.screen_origin == position
    dialog.left.step(-256)
    assert dialog.missing.text.startswith("1 CELL ")
    pyxel.tilemaps[1].imgsrc = 1
    dialog.bank.step(1)
    assert not dialog.missing.text
    dialog.bank.step(-1)
    assert dialog.missing.text.startswith("1 CELL ")
    dialog.dismiss()
    assert not app.dirty


def test_tmx_drop_keeps_tileset_and_rejects_mixed_files(app, tmp_path):
    path = tmp_path / "maze.tmx"
    path.write_text(
        '<map tilewidth="8" tileheight="8"><tileset firstgid="1" columns="32"/>'
        '<layer width="2" height="2"><data encoding="csv">3,4,7,8</data></layer></map>'
    )
    pyxel.tilemaps[0].imgsrc = 2
    app.update([raw_event("file_drop", data=(str(path), "other.pyxres"))])
    assert not app._state().layers and not app.dirty
    app.update([raw_event("file_drop", data=(str(path),))])
    dialog = popup(app)
    assert app.current == "image" and dialog.canvas.unit >= 8
    dialog.top.step(4)
    dialog.ok_button.activate()
    assert app.current == "tilemap" and pyxel.tilemaps[0].imgsrc == 2
    assert pyxel.tilemaps[0].pget(1, 5) == (7, 0)
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty and pyxel.tilemaps[0].pget(1, 5) == (0, 0)


def test_save_as_can_correct_and_retry_a_name_after_cancelling_replace(app, tmp_path):
    path = tmp_path / "game.pyxres"
    path.write_bytes(b"old")
    app.screens["sound"].insert(24)
    app.new_project()
    popup(app).ok_button.activate()
    files = popup(app)
    app.update([raw_event("key_down", key=pyxel.KEY_BACKSPACE)])
    app.update([raw_event("key_down", key=pyxel.KEY_RETURN)])
    assert files.problem.visible and files.filename.focused
    app.update([raw_event("text", text="game")])
    assert not files.problem.visible
    files.ok_button.activate()
    popup(app).cancel_button.activate()
    assert (
        popup(app) is files
        and files.filename.focused
        and files.filename.value == "game"
    )
    assert app.dirty and path.read_bytes() == b"old"
    app.update([raw_event("text", text="ゲーム")])
    files.ok_button.activate()
    assert not app.dirty and not pyxel.sounds[0].notes
    app.open_project(tmp_path / "ゲーム.pyxres")
    assert list(pyxel.sounds[0].notes) == [24]


def test_open_does_not_suggest_saving_over_the_chosen_file(app, tmp_path):
    path = tmp_path / app.project_name
    pyxel.save(str(path))
    original = path.read_bytes()
    (tmp_path / "untitled_copy.pyxpal").write_text("ff0000")
    app.screens["sound"].insert(28)
    app.open_project(path)
    popup(app).ok_button.activate()
    picker = popup(app)
    assert picker.filename.value == "untitled_copy2.pyxres"
    picker.ok_button.activate()
    assert (
        app.path == path and not pyxel.sounds[0].notes and path.read_bytes() == original
    )
    app.open_project(tmp_path / "untitled_copy2.pyxres")
    assert list(pyxel.sounds[0].notes) == [28]


def test_long_names_keep_visible_differences_and_errors_inside_the_window(
    app, tmp_path
):
    names = [
        "新しいステージ" * 4 + version + "のコピー" * 10 + ".pyxres" for version in "12"
    ]
    for name in names:
        (tmp_path / name).touch()
    app.save(save_as=True)
    files = popup(app)
    assert len(set(files.labels)) == 2
    for i, name in enumerate(names):
        files.listing.activate(i)
        dialog = popup(app)
        label = dialog.panel.body.children[0]
        assert "".join(label.lines[1:]) == name
        assert all(
            app.theme.fallback_font.text_width(line) <= label.width
            for line in label.lines[1:]
        )
        dialog.cancel_button.activate()
    files.dismiss()
    app.file_error("OPEN", "エラー" * 300)
    dialog = popup(app)
    x, y, w, h = dialog.screen_rect
    assert 0 <= x < x + w <= app.width and 0 <= y < y + h <= app.height
    assert dialog.ok_button.shown


def test_open_refreshes_a_missing_file_and_keeps_marks_across_folders(app, tmp_path):
    folder = tmp_path / "maps"
    folder.mkdir()
    path = tmp_path / "hero.pyxres"
    other = folder / "world.pyxres"
    for file in (path, other):
        file.touch()
    app.choose_project()
    files = popup(app)
    files.listing.select(files.entries.index(path))
    path.unlink()
    files.ok_button.activate()
    assert popup(app) is files and files.problem.visible and path not in files.entries
    files.dismiss()
    path.touch()
    chosen = []
    app.files.open(app, chosen.extend, multiple=True)
    files = popup(app)
    files.listing.activate(files.entries.index(path))
    files.listing.activate(files.entries.index(folder))
    files.listing.activate(files.entries.index(other))
    assert files.ok_text == "OPEN 2"
    files.ok_button.activate()
    assert chosen == [path, other]


def test_import_undo_merges_consecutive_imports_and_independent_edits(app, tmp_path):
    source = tmp_path / "art.pyxres"
    pyxel.images[0].pset(0, 0, 12)
    pyxel.save(str(source))
    app.new_project()
    page = app.screens["image"]

    def paint(color):
        patch = pyxel.Image(1, 1)
        patch.pset(0, 0, color)
        page.place(0, (0, 0, 1, 1), patch)

    def pixels():
        return tuple(img.pget(0, 0) for img in pyxel.images)

    paint(8)
    saved = tmp_path / "drawing.pyxres"
    app._save_to(saved, None)
    paint(9)
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty and page.can_redo
    for _ in range(2):
        x, y = app.top_bar.undo.screen_origin
        app.update(
            [
                raw_event("pointer_move", x + 2, y + 2),
                raw_event("file_drop", data=(str(source),)),
            ]
        )
        app.screens["import"].ok.activate()
        assert app.current == "image"
    paint(10)
    states = [(0, 0, 0), (8, 0, 0), (8, 12, 0), (8, 12, 12), (10, 12, 12)]
    for code, steps in ((pyxel.KEY_Z, range(3, -1, -1)), (pyxel.KEY_Y, range(1, 5))):
        for step in steps:
            shortcut(app, code)
            assert pixels() == states[step]
            assert app.dirty == (step != 1)
    app.save()
    app.open_project(saved)
    assert pixels() == states[-1]


@pytest.mark.parametrize("name", ["image", "tilemap", "sound", "music"])
def test_file_drop_above_disabled_undo_reaches_the_project(app, tmp_path, name):
    path = tmp_path / "sfx.pyxres"
    pyxel.sounds[0].notes[:] = [29]
    pyxel.save(str(path))
    app.new_project()
    app.switch(name)
    app.update([])
    assert not app.top_bar.undo.enabled
    x, y = app.top_bar.undo.screen_origin
    app.update(
        [
            raw_event("pointer_move", x + 3, y + 3),
            raw_event("file_drop", data=(str(path),)),
        ]
    )
    assert app.current == "import"
    app.screens["import"].ok.activate()
    assert app.current == name and pyxel.sounds[0].notes[:] == [29]
    shortcut(app, pyxel.KEY_Z)
    assert app.status_text() == "UNDO IMPORT" and not app.dirty


def test_placing_an_image_from_a_song_does_not_leave_a_music_return_target(
    app, tmp_path
):
    path = tmp_path / "hero.png"
    image = pyxel.Image(8, 8)
    image.cls(8)
    image.save(str(path), 1)
    pyxel.sounds[0].notes[:] = [24]
    pyxel.musics[0].set([0])
    app.switch("music")
    app.update([])
    app.screens["music"].open_sound(0, 0)
    app.update([raw_event("file_drop", data=(str(path),))])
    popup(app).cancel_button.activate()
    assert app.current == "sound" and app.top_bar.back.visible
    app.update([raw_event("file_drop", data=(str(path),))])
    popup(app).ok_button.activate()
    app.update([])
    assert app.current == "image" and not app.top_bar.back.visible
    app.screens["image"].use_tile.activate()
    assert app.current == "tilemap" and not app.back_stack


@pytest.mark.parametrize("kind", ["sound", "music", "redo"])
def test_import_cannot_replay_partial_music_and_sound_snapshots(app, tmp_path, kind):
    source = tmp_path / "source.pyxres"
    if kind == "music":
        pyxel.musics[0].set([0, 0])
    else:
        pyxel.sounds[0].notes[:] = [29]
    pyxel.save(str(source))
    app.new_project()
    pyxel.sounds[0].set("c2", "t", "7", "n", 15)
    pyxel.musics[0].set([0])
    music, sound = app.screens["music"], app.screens["sound"]
    if kind == "music":
        pyxel.sounds[1].notes[:] = [32]
        app.switch("sound")
        sound.index.value = 1
        app.update([])
        shortcut(app, pyxel.KEY_X, shift=True)
    app.switch("music")
    app.update([])
    if kind == "sound":
        music.insert(0)
    app.update([raw_event("key_down", key=pyxel.KEY_END)])
    music.new_sound()
    sound.insert_note(35)
    app.go_back()
    assert music.bank_data()[0][-1] == 1 and pyxel.sounds[1].speed == 15
    if kind == "redo":
        music.edit_clips("repeat")
        for _ in range(3):
            shortcut(app, pyxel.KEY_Z)

    def snapshot():
        return music.bank_data(), pyxel.sounds[1].notes[:], pyxel.sounds[1].speed

    app._save_to(tmp_path / "song.pyxres", None)
    saved = snapshot()
    app.update([raw_event("file_drop", data=(str(source),))])
    page = app.screens["import"]
    page.slot_fields[0].value = 0 if kind == "music" else 1
    page.ok.activate()
    if kind != "redo":
        popup(app).ok_button.activate()
    assert app.current == "music" and app.dirty
    if kind == "redo":
        app.save()
        saved = snapshot()
        shortcut(app, pyxel.KEY_Y)
        assert snapshot() == saved and not app.dirty
    for code in [pyxel.KEY_Z] * 3 + [pyxel.KEY_Y] * 3:
        shortcut(app, code)
        if not app.dirty:
            assert snapshot() == saved
    assert snapshot()[0] == (saved[0] if kind != "music" else ((0, 0), (), (), ()))


@pytest.mark.parametrize("selection", [False, True])
@pytest.mark.parametrize("shorten", [False, True])
def test_joint_import_resets_the_music_cursor_before_refresh(
    app, tmp_path, shorten, selection
):
    source = tmp_path / "song.pyxres"
    pyxel.sounds[0].notes[:] = [12, 16, 19]
    pyxel.musics[0].set([0])
    pyxel.save(str(source))
    app.new_project()
    if shorten:
        pyxel.sounds[0].notes[:] = [12]
        pyxel.musics[0].set([0, 0, 0])
    app.switch("music")
    music = app.screens["music"]
    app.update([])
    before = music.bank_data()

    def move():
        if selection:
            shortcut(app, pyxel.KEY_A)
        else:
            app.update([raw_event("key_down", key=pyxel.KEY_END)])

    if shorten:
        move()
    app.update([raw_event("file_drop", data=(str(source),))])
    page = app.screens["import"]
    if shorten:
        page.slot_fields[1].value = 0
    page.ok.activate()
    if shorten:
        popup(app).ok_button.activate()
    assert music.bank_data()[0] == (int(shorten),)
    move()
    shortcut(app, pyxel.KEY_Z)
    assert music.bank_data() == before and not app.dirty
    shortcut(app, pyxel.KEY_Y)
    assert music.bank_data()[0] == (int(shorten),) and app.dirty


@pytest.mark.parametrize("from_source", [False, True])
def test_visiting_source_preserves_import_order(app, tmp_path, from_source):
    source = tmp_path / "sprite.pyxres"
    pyxel.images[0].pset(0, 0, 12)
    pyxel.save(str(source))
    app.new_project()
    pyxel.images[0].pset(0, 0, 8)
    app.switch("tilemap")
    tiles = app.screens["tilemap"]
    tiles.set_stamp((1, 1, 1, 1))
    app.update([])
    patch = pyxel.Tilemap(1, 1, 0)
    patch.pset(0, 0, (1, 1))
    tiles.place(0, (2, 2, 1, 1), patch)
    app._save_to(tmp_path / "map.pyxres", None)
    if from_source:
        tiles.open_source()
    app.update([raw_event("file_drop", data=(str(source),))])
    app.screens["import"].ok.activate()
    if not from_source:
        tiles.open_source()
    app.go_back()
    assert app.current == "tilemap" and pyxel.images[1].pget(0, 0) == 12
    shortcut(app, pyxel.KEY_Z)
    assert tiles.resource.pget(2, 2) == (1, 1)
    assert pyxel.images[1].pget(0, 0) == 0 and not app.dirty
    tiles.open_source()
    app.go_back()
    shortcut(app, pyxel.KEY_Y)
    assert pyxel.images[1].pget(0, 0) == 12 and app.dirty


def test_same_name_save_as_leaves_the_palette_out(app, tmp_path):
    path = tmp_path / "art.pyxres"
    palette = path.with_suffix(".pyxpal")
    app.project.colors[12] = 0x123456
    app._save_to(path, None)
    palette.write_text("abcdef\n")
    app.screens["sound"].insert(28)
    app.save(save_as=True)
    picker = popup(app)
    picker.ok_button.activate()
    dialog = popup(app)
    assert [label.text for label in dialog.panel.body.children] == [str(path)]
    dialog.cancel_button.activate()
    assert popup(app) is picker and app.dirty
    picker.ok_button.activate()
    popup(app).ok_button.activate()
    assert not app.dirty and palette.read_text() == "abcdef\n"


def test_save_as_catches_a_changed_project_through_an_alias(app, tmp_path):
    path = tmp_path / "art.pyxres"
    alias = tmp_path / "alias.pyxres"
    app._save_to(path, None)
    app.screens["sound"].insert(28)
    try:
        alias.symlink_to(path)
    except OSError:
        pytest.skip("symlinks unavailable")
    path.write_bytes(b"external")
    app.save(save_as=True)
    picker = popup(app)
    app.update([raw_event("text", text=alias.name)])
    picker.ok_button.activate()
    assert popup(app) is picker and picker.problem.visible
    assert app.dirty and path.read_bytes() == b"external"


@pytest.mark.parametrize("second", ["image", "sound"])
@pytest.mark.parametrize("overlap", [False, True])
def test_import_order_across_independent_editors(app, tmp_path, second, overlap):
    paths = []
    for color in (12, 9):
        path = tmp_path / f"{color}.pyxres"
        pyxel.images[0].pset(0, 0, color)
        pyxel.save(str(path))
        paths.append(path)
    app.new_project()
    app.switch("tilemap")
    tiles = app.screens["tilemap"]
    patch = pyxel.Tilemap(1, 1, 0)
    patch.pset(0, 0, (1, 1))
    tiles.place(0, (2, 2, 1, 1), patch)
    app._save_to(tmp_path / "map.pyxres", None)

    def transfer(path, slot):
        app.update([raw_event("file_drop", data=(str(path),))])
        page = app.screens["import"]
        page.slot_fields[0].value = slot
        page.ok.activate()
        if path == paths[1] and overlap:
            popup(app).ok_button.activate()
        app.update([])

    def pixels():
        assert tiles.resource.pget(2, 2) == (1, 1)
        return tuple(img.pget(0, 0) for img in pyxel.images)

    transfer(paths[0], 1)
    app.switch(second)
    transfer(paths[1], 1 if overlap else 2)
    app.switch("tilemap")
    assert app.top_bar.undo.enabled != overlap
    if overlap:
        x, y = app.top_bar.undo.screen_origin
        app.update([raw_event("pointer_move", x + 2, y + 2)])
        assert app.status_text() == f"UNDO IMPORT IN {second.upper()} FIRST"
    shortcut(app, pyxel.KEY_Z)
    assert pixels() == ((0, 9, 0) if overlap else (0, 0, 9))
    app.switch(second)
    shortcut(app, pyxel.KEY_Z)
    assert pixels() == ((0, 12, 0) if overlap else (0, 0, 0))
    app.switch("tilemap")
    if overlap:
        shortcut(app, pyxel.KEY_Z)
    assert not app.dirty
    app.switch(second)
    assert app.top_bar.redo.enabled != overlap
    shortcut(app, pyxel.KEY_Y)
    assert pixels() == ((0, 0, 0) if overlap else (0, 0, 9))
    app.switch("tilemap")
    shortcut(app, pyxel.KEY_Y)
    assert pixels() == ((0, 12, 0) if overlap else (0, 12, 9))
    if overlap:
        app.switch(second)
        shortcut(app, pyxel.KEY_Y)
        assert pixels() == (0, 9, 0)


def test_import_redo_survives_an_unrelated_branch(app, tmp_path):
    source = tmp_path / "sprite.pyxres"
    pyxel.images[0].pset(0, 0, 12)
    pyxel.save(str(source))
    app.new_project()

    def transfer(screen, slot):
        app.switch(screen)
        app.update([raw_event("file_drop", data=(str(source),))])
        page = app.screens["import"]
        page.slot_fields[0].value = slot
        page.ok.activate()

    transfer("tilemap", 0)
    transfer("image", 1)
    shortcut(app, pyxel.KEY_Z)
    app.switch("tilemap")
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty
    transfer("tilemap", 2)
    assert not app.top_bar.redo.enabled
    app.switch("image")
    shortcut(app, pyxel.KEY_Y)
    assert [image.pget(0, 0) for image in pyxel.images] == [0, 12, 12]
    app.switch("tilemap")
    shortcut(app, pyxel.KEY_Z)
    assert [image.pget(0, 0) for image in pyxel.images] == [0, 12, 0]


@pytest.mark.parametrize("drop", [False, True])
def test_import_from_tilemap_uses_the_stamp_and_keeps_the_crop_across_banks(
    app, tmp_path, drop
):
    path = tmp_path / "tile.png"
    tile = pyxel.Image(8, 8)
    tile.cls(11)
    tile.save(str(path), 1)
    app.screens["image"].index.value = 2
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.choose_stamp((2, 3, 1, 1))
    if drop:
        x, y = page.view.screen_origin
        app.update(
            [
                raw_event("pointer_move", x + 4, y + 5),
                raw_event("file_drop", data=(str(path),)),
            ]
        )
    else:
        app.choose_asset(path)
    dialog = popup(app)
    assert dialog.bank.value == 0 and dialog.canvas.selection == (16, 24, 8, 8)
    dialog.left.step(-19)
    for bank in (1, 0):
        dialog.bank.value = bank
        assert dialog.left.value == -3 and dialog.canvas.selection == (0, 24, 5, 8)
    dialog.ok_button.activate()
    assert pyxel.images[0].pget(4, 24) == 11 and pyxel.images[0].pget(5, 24) == 0
    assert pyxel.images[2].pget(0, 0) == 0
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty and pyxel.images[0].pget(4, 24) == 0


def test_drop_on_tile_source_uses_visible_image_and_scrolled_tile(app, tmp_path):
    path = tmp_path / "tile.png"
    tile = pyxel.Image(8, 8)
    tile.cls(11)
    tile.save(str(path), 1)
    app.screens["image"].index.value = 1
    app.switch("tilemap")
    app.update([])
    bank = app.screens["tilemap"].bank_view
    bank.view.scroll_to(32, 16)
    app.update([])
    x, y = bank.view.viewport.screen_origin
    app.update(
        [
            raw_event("pointer_move", x + 19, y + 3),
            raw_event("file_drop", data=(str(path),)),
        ]
    )
    dialog = popup(app)
    assert dialog.bank.value == 0 and dialog.canvas.selection == (48, 16, 8, 8)
    dialog.ok_button.activate()
    assert pyxel.images[0].pget(48, 16) == 11 and pyxel.images[1].pget(0, 0) == 0
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty


@pytest.mark.parametrize("width", [8, 12])
def test_smaller_image_warns_before_removing_tiles_from_an_existing_map(
    app, tmp_path, width
):
    path = tmp_path / "small.pyxres"
    pyxel.images[0] = pyxel.Image(width, 8)
    pyxel.images[0].cls(11)
    pyxel.save(str(path))
    app.new_project()
    pyxel.tilemaps[0].rect(0, 1, 3, 2, (1, 0))
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    page.slot_fields[0].value = 0
    page.ok.activate()
    assert app.current == "import" and pyxel.images[0].width == 256
    lines = [label.text for label in popup(app).panel.body.children]
    assert "REPLACE IMAGE 0" in lines and not any("PAGE" in text for text in lines)
    assert lines[2].startswith("6 CELLS")
    popup(app).dismiss()
    assert not app.dirty
    page.ok.activate()
    popup(app).ok_button.activate()
    assert pyxel.images[0].width == width
    shortcut(app, pyxel.KEY_Z)
    assert pyxel.images[0].width == 256 and not app.dirty


@pytest.mark.parametrize("editor", ["music", "sound"])
def test_importing_a_voice_and_undoing_during_song_playback(app, tmp_path, editor):
    path = tmp_path / "voice.pyxres"
    pyxel.sounds[0].set("g2" * 8, "s", "6", "n", 30)
    pyxel.save(str(path))
    pyxel.sounds[0].speed = 15
    pyxel.sounds[1].set("e2" * 8, "p", "6", "n", 15)
    pyxel.musics[0].set([0, 1], [1] * 4)
    app.switch("music")
    music, sound = app.screens["music"], app.screens["sound"]
    if editor == "sound":
        music.lanes[1].selection = (2, 2)
        music.open_selected()
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    page.slot_fields[0].value = 0
    page.ok.activate()
    popup(app).ok_button.activate()
    for redo, speed in [(False, 15), (True, 30)]:
        if editor == "sound":
            sound.act("song")
            assert sound.in_song
        else:
            music.act("play")
            assert music.playing
        app.step_history(redo)
        assert not music.playing and not sound.playing and not sound.in_song
        assert pyxel.sounds[0].speed == speed


def test_partial_tile_import_history_only_warns_about_new_clipping(app, tmp_path):
    path = tmp_path / "partial.pyxres"
    pyxel.images[0] = pyxel.Image(12, 8)
    pyxel.tilemaps[0].pset(1, 1, (1, 0))
    pyxel.save(str(path))
    app.new_project()
    pyxel.images[0] = pyxel.Image(8, 8)
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    page.slot_fields[0].value = 0
    page.items.children[1].children[0].value = False
    page.ok.activate()
    popup(app).ok_button.activate()
    assert pyxel.images[0].width == 12

    app.switch("tilemap")
    app.update([raw_event("file_drop", data=(str(path),))])
    page.items.children[0].children[0].value = False
    page.ok.activate()
    assert app.current == "tilemap" and pyxel.tilemaps[0].pget(1, 1) == (1, 0)
    shortcut(app, pyxel.KEY_Z)
    shortcut(app, pyxel.KEY_Y)
    assert app.status_text() == "REDO IMPORT"
    app.switch("image")
    shortcut(app, pyxel.KEY_Z)
    assert pyxel.images[0].width == 8 and "1 CELL CLIPPED" in app.status_text()
    shortcut(app, pyxel.KEY_Y)
    assert pyxel.images[0].width == 12 and app.status_text() == "REDO IMPORT"


def test_map_import_checks_the_image_that_will_supply_its_tiles(app, tmp_path):
    path = tmp_path / "tiles.pyxres"
    pyxel.images[0].rect(8, 0, 8, 8, 14)
    pyxel.tilemaps[0].rect(1, 1, 3, 2, (1, 0))
    pyxel.save(str(path))
    app.new_project()
    pyxel.images[0] = pyxel.Image(8, 8)
    app.update([raw_event("file_drop", data=(str(path),))])
    page = app.screens["import"]
    image = page.items.children[0].children[0]
    image.value = False
    page.ok.activate()
    assert app.current == "import" and not app.dirty
    assert popup(app).panel.body.children[1].text.startswith("6 CELLS")
    popup(app).dismiss()
    assert pyxel.tilemaps[0].pget(1, 1) == (0, 0)
    image.value = True
    page.slot_fields[0].value = 2
    page.ok.activate()
    assert app.current == "image" and pyxel.tilemaps[0].imgsrc == 2
    assert pyxel.images[2].pget(8, 0) == 14


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_import_survives_a_stroke_and_restores_the_original_undo_order(
    app, tmp_path, name
):
    path = tmp_path / "stage.pyxres"
    if name == "image":
        pyxel.images[0].pset(0, 0, 12)
    else:
        pyxel.tilemaps[0].pset(0, 0, (1, 0))
    pyxel.save(str(path))
    app.new_project()
    app.switch(name)
    page = app.screens[name]

    def place(value):
        patch = pyxel.Image(1, 1) if name == "image" else pyxel.Tilemap(1, 1, 0)
        patch.pset(0, 0, value if name == "image" else (value, 0))
        page.place(0, (0, 0, 1, 1), patch)

    def state():
        return bytes(page.resource.data_ptr())

    states = [state()]
    place(5)
    states.append(state())
    app.update([raw_event("file_drop", data=(str(path),))])
    importer = app.screens["import"]
    importer.slot_fields[0].value = 0
    importer.ok.activate()
    popup(app).ok_button.activate()
    states.append(state())
    place(7)
    states.append(state())
    assert len(set(states)) == 4
    for redo, sequence in ((False, (2, 1, 0)), (True, (1, 2, 3))):
        for i in sequence:
            app.step_history(redo)
            assert state() == states[i] and app.dirty == (i != 0)


def test_adding_a_file_again_reads_its_latest_contents(app, tmp_path):
    path = tmp_path / "art.pyxres"
    page = app.screens["import"]

    def add(color):
        pyxel.images[0].pset(0, 0, color)
        pyxel.save(str(path))
        pyxel.images[0].cls(0)
        app.update([raw_event("file_drop", data=(str(path),))])
        return page.sources[page.current]["items"][0]["data"].pget(0, 0)

    assert add(5) == 5
    count = len(page.sources)
    page.slot_fields[0].value = 2
    page.items.children[0].children[0].value = False
    app.go_back_from_import()
    assert add(6) == 6
    assert len(page.sources) == count and page.slot_fields[0].value == 0
    page.ok.activate()
    assert pyxel.images[0].pget(0, 0) == 6


def test_an_import_says_where_to_undo_it_and_opens_there_from_a_linked_screen(
    app, tmp_path
):
    path = tmp_path / "song.pyxres"
    pyxel.images[0].pset(8, 0, 9)
    pyxel.musics[0].set([5])
    pyxel.save(str(path))
    app.new_project()
    app.switch("music")
    app.update([raw_event("file_drop", data=(str(path),))])
    app.screens["import"].ok.activate()
    assert app.current == "music" and app.dirty
    music = app.screens["music"]
    music.index.value = 4
    for name in ("image", "tilemap"):
        app.switch(name)
        assert not app.top_bar.undo.enabled
        assert app.top_bar.undo.disabled_hint == "UNDO IMPORT IN MUSIC"
        shortcut(app, pyxel.KEY_Z)
        assert app.status_text() == "UNDO IMPORT IN MUSIC" and app.dirty
    app.switch("sound")
    shortcut(app, pyxel.KEY_Z)
    assert app.current == "music" and music.index.value == 0 and not app.dirty
    app.switch("image")
    assert app.top_bar.redo.disabled_hint == "REDO IMPORT IN MUSIC"


@pytest.mark.parametrize("editor", ["image", "tilemap"])
def test_edit_in_another_bank_forks_redo_even_while_the_import_is_undone(
    app, tmp_path, editor
):
    path = tmp_path / "level.pyxres"
    pyxel.images[0].pset(8, 0, 9)
    pyxel.tilemaps[0].pset(1, 1, (1, 0))
    pyxel.save(str(path))
    app.new_project()
    owner = "tilemap" if editor == "image" else "image"
    app.switch(owner)
    app.update([raw_event("file_drop", data=(str(path),))])
    app.screens["import"].ok.activate()
    app.switch(editor)
    page = app.screens[editor]
    if editor == "image":
        patch = pyxel.Image(1, 1)
        patch.pset(0, 0, 3)
    else:
        patch = pyxel.Tilemap(1, 1, 0)
        patch.pset(0, 0, (2, 0))
    page.place(0, (0, 0, 1, 1), patch)
    app.switch(owner)
    assert not app.top_bar.undo.enabled
    assert app.top_bar.undo.disabled_hint == f"UNDO IN {editor.upper()} FIRST"
    app.switch(editor)
    shortcut(app, pyxel.KEY_Z)
    app.switch(owner)
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty
    app.switch(editor)
    page.place(1, (0, 0, 1, 1), patch)
    app.switch(owner)
    shortcut(app, pyxel.KEY_Y)
    assert pyxel.images[0].pget(8, 0) == 9 and pyxel.tilemaps[0].pget(1, 1) == (1, 0)
    app.switch(editor)
    assert not app.top_bar.redo.enabled


def test_save_status_survives_tab_changes_and_clears_on_reedit(app, tmp_path):
    path = tmp_path / "sprites" / "stage.pyxres"
    path.parent.mkdir()
    app._save_to(path, None)
    assert not app.top_bar.unsaved and "SAVED" in app.status_text()
    x, y = app.screens["image"].view.screen_origin
    app.update(
        [
            raw_event("pointer_" + kind, x + 3, y + 3, button=pyxel.MOUSE_BUTTON_LEFT)
            for kind in ("down", "up")
        ]
    )
    app.switch("sound")
    app.update([])
    assert app.dirty and app.top_bar.unsaved
    assert not app.status_text().startswith("SAVED")
    assert "sprites/stage.pyxres" in app.top_bar.save.focus_hint()
    shortcut(app, pyxel.KEY_S)
    assert not app.top_bar.unsaved


def test_keyboard_file_dialog_ignores_an_idle_mouse_over_the_list(app, tmp_path):
    (tmp_path / "stage.pyxres").touch()
    app.update([raw_event("pointer_move", 145, 109)])
    shortcut(app, pyxel.KEY_O)
    assert "UP OR DOWN" in app.status_text()
    popup(app).dismiss()
    shortcut(app, pyxel.KEY_S, shift=True)
    app.update([raw_event("text", text="hero")])
    assert "ENTER TO SAVE" in app.status_text()


def test_long_save_paths_remain_distinct_and_file_hints_follow_the_action(
    app, tmp_path
):
    for folder in ("part-one", "part-two"):
        path = tmp_path / folder / "beta-stage" / "resources" / "shared-theme.pyxres"
        path.parent.mkdir(parents=True)
        app._save_to(path, None)
    assert "part-two" in app.top_bar.save.focus_hint()
    assert "part-two" in app.status_text()
    app.files.open(app, lambda _: None, multiple=True)
    picker = popup(app)
    assert "MARK" in picker.listing.focus_hint()
    empty = tmp_path / "empty"
    empty.mkdir()
    picker._visit(empty)
    assert "PARENT" in picker.listing.focus_hint()


def test_save_hint_uses_distinguishing_folders_even_when_recent_order_changes(
    app, tmp_path
):
    paths = []
    for name in "ABC":
        group = "art" if name == "C" else "sounds"
        path = (
            tmp_path
            / group
            / "current"
            / "examples"
            / "games"
            / "flying"
            / "second-edition"
            / "development"
            / name
            / "localized"
            / "assets"
            / "sample.pyxres"
        )
        path.parent.mkdir(parents=True)
        paths.append(path)
        app._save_to(path, None)
    for name, path in zip("BCA", [paths[1], paths[2], paths[0]]):
        app.open_project(path)
        assert f"{name}/localized/assets/sample.pyxres" in app.top_bar.save.focus_hint()


@pytest.mark.parametrize("device", ["mouse", "touch"])
def test_placing_a_map_accepts_the_visible_drag_and_escape_restores_only_position(
    app, tmp_path, device
):
    path = tmp_path / "stage.tmx"
    path.write_text(
        '<map tilewidth="8" tileheight="8"><tileset firstgid="1" columns="32"/>'
        '<layer width="2" height="1"><data encoding="csv">2,3</data></layer></map>'
    )
    app.update([raw_event("file_drop", data=(str(path),))])
    dialog = popup(app)
    view = dialog.canvas

    def point(widget, kind, x, y, contact):
        ox, oy = widget.screen_origin
        app.update(
            [
                raw_event(
                    "pointer_" + kind,
                    ox + x,
                    oy + y,
                    device=device,
                    pointer_id=(device, contact),
                    button=pyxel.MOUSE_BUTTON_LEFT,
                )
            ]
        )

    for cancel in (True, False):
        point(view, "down", 2, 2, 1)
        point(view, "move", 3 * view.unit + 2, 4 * view.unit + 2, 1)
        assert view.selection == (3, 4, 2, 1)
        if cancel:
            app.update(
                [
                    raw_event("key_down", key=pyxel.KEY_ESCAPE),
                    raw_event("key_up", key=pyxel.KEY_ESCAPE),
                ]
            )
            assert popup(app) is dialog and view.selection == (0, 0, 2, 1)
        elif device == "touch":
            for kind in ("down", "up"):
                point(dialog.ok_button, kind, 5, 4, 2)
        else:
            app.update([raw_event("key_down", key=pyxel.KEY_RETURN)])
        point(view, "up", 3 * view.unit + 2, 4 * view.unit + 2, 1)
    assert pyxel.tilemaps[0].pget(0, 0) == (0, 0)
    assert pyxel.tilemaps[0].pget(3, 4) == (1, 0)
    shortcut(app, pyxel.KEY_Z)
    assert not app.dirty


@pytest.mark.parametrize("asset", [False, True])
def test_the_file_list_draws_a_picture_for_each_kind(app, tmp_path, asset):
    (tmp_path / "folder").mkdir()
    names = ["art.png", "map.TMX"] if asset else ["game.PYXRES"]
    for name in names:
        (tmp_path / name).touch()
    app.choose_asset() if asset else app.choose_project()
    dialog = popup(app)
    assert dialog.labels == ["folder", *names]
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    listing = dialog.listing
    x, y = listing.screen_origin
    pictures = {
        tuple(
            frame.pget(x + i, y + row * listing.cell_height + j)
            for i in range(1, 14)
            for j in range(listing.cell_height)
        )
        for row in range(len(dialog.entries))
    }
    assert len(pictures) == len(dialog.entries)


def test_dragged_art_follows_the_pointer_to_the_edge_of_the_preview(app):
    path = sample.ASSETS / "pyxel_logo_38x16.png"
    app.update([raw_event("file_drop", data=(str(path),))])
    dialog = popup(app)
    view, scroll = dialog.canvas, dialog.scroll
    app.update([])
    x, y = view.screen_origin
    left, top = dialog.left.value, dialog.top.value
    start = x + (left + 1) * view.unit, y + (top + 1) * view.unit
    offset = scroll.scroll_x, scroll.scroll_y

    def point(kind, moved):
        app.update(
            [
                raw_event(
                    "pointer_" + kind,
                    start[0] + moved * view.unit,
                    start[1],
                    button=pyxel.MOUSE_BUTTON_LEFT,
                )
            ]
        )

    point("down", 0)
    inside = scroll.viewport.screen_rect[0] + scroll.view_width - start[0]
    for moved in range(1, inside // view.unit):
        point("move", moved)
        assert dialog.left.value == left + moved
        assert (scroll.scroll_x, scroll.scroll_y) == offset
    # Beyond the edge the view scrolls under the pointer.
    point("move", inside // view.unit + 2)
    before = scroll.scroll_x
    app.update([])
    assert scroll.scroll_x > before and dialog.left.value > left + moved


def test_dropping_art_into_open_and_entering_a_coordinate_previews_crop_first(app):
    app.choose_project()
    path = sample.ASSETS / "pyxel_logo_38x16.png"
    app.update([raw_event("file_drop", data=(str(path),))])
    dialog = popup(app)
    dialog.left.request_focus()
    enter = [
        raw_event("key_down", key=pyxel.KEY_RETURN),
        raw_event("key_up", key=pyxel.KEY_RETURN),
    ]
    app.update([raw_event("text", text="255"), *enter])
    assert popup(app) is dialog and not app.dirty
    assert dialog.result.text == "CROPPED TO 1X16"
    app.update(enter)
    assert not app._state().layers
