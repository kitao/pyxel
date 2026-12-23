import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.app import App
from pyxel.builder.colors import ART
from pyxel.builder.screens import build_screens
from pyxel.builder.ui import Link, ScrollView, ToolGroup, raw_event


@pytest.fixture
def app(monkeypatch):
    banks = (pyxel.images, pyxel.tilemaps, pyxel.sounds, pyxel.musics)
    saved = [list(bank) for bank in banks]
    colors, summaries = list(pyxel.colors), sample.SUMMARIES[:]
    monkeypatch.setattr(pyxel, "init", lambda *_args, **_kw: None)
    try:
        builder = App()
        builder.update([])
        yield builder
    finally:
        for bank, entries in zip(banks, saved):
            bank[:] = entries
        pyxel.colors[:] = colors
        sample.SUMMARIES[:] = summaries


def pointer(app, widget, kind, x, y, *, touch=False, shift=False, contact=1):
    ox, oy = widget.screen_origin
    device = "touch" if touch else "mouse"
    app.update(
        [
            raw_event(
                "pointer_" + kind,
                ox + x,
                oy + y,
                pointer_id=(device, contact),
                device=device,
                button=pyxel.MOUSE_BUTTON_LEFT,
                shift=shift,
            )
        ]
    )


def click(app, widget, x, y, *, touch=False):
    pointer(app, widget, "down", x, y, touch=touch)
    pointer(app, widget, "up", x, y, touch=touch)


def key(app, code, **mods):
    app.update(
        [raw_event("key_down", key=code, **mods), raw_event("key_up", key=code, **mods)]
    )


def descendants(widget):
    yield widget
    for child in widget.children:
        yield from descendants(child)


@pytest.mark.parametrize("size,tile", [((5, 7), (0, 0)), ((9, 9), (1, 1))])
def test_partial_source_tiles_can_be_selected_painted_saved_and_reopened(
    app, tmp_path, size, tile
):
    image = pyxel.Image(*size)
    image.pset(tile[0] * 8, tile[1] * 8, 12)
    pyxel.images[:] = [image, pyxel.Image(8, 8)]
    pyxel.tilemaps[:] = [pyxel.Tilemap(4, 4, 1), pyxel.Tilemap(4, 4, 1)]
    path = tmp_path / "small.pyxres"
    pyxel.save(str(path))
    app.open_project(path)
    app.switch("tilemap")
    app.update([])
    screen = app.screens["tilemap"]
    screen.source_index.value = 0
    screen.source_index.dispatch("commit", 0)
    assert screen.resource.imgsrc == 0
    screen.index.value = 1
    app.top_bar.undo.activate()
    assert (
        screen.index.value == 0
        and screen.source_index.value == screen.resource.imgsrc == 1
    )
    app.top_bar.redo.activate()
    assert screen.source_index.value == screen.resource.imgsrc == 0

    click(app, screen.bank_view, tile[0] * 8, tile[1] * 8)
    assert screen.stamp == (*tile, 1, 1)
    u = screen.view.unit
    click(app, screen.view, u + 1, u + 1)
    assert screen.resource.pget(1, 1) == tile
    target = pyxel.Image(app.width, app.height)
    app.draw(target)
    ox, oy = screen.view.screen_origin
    assert target.pget(ox + u + 1, oy + u + 1) == ART + 12
    key(app, pyxel.KEY_S)
    click(app, screen.view, u + 1, u + 1)
    screen.open_source()
    image_screen = app.screens["image"]
    assert app.current == "image"
    assert image_screen.view.selection == (
        tile[0] * 8,
        tile[1] * 8,
        size[0] - tile[0] * 8,
        size[1] - tile[1] * 8,
    )
    app.save()
    app.open_project(path)
    tm = pyxel.tilemaps[0]
    assert tm.imgsrc == 0 and tm.pget(1, 1) == tile
    assert pyxel.tilemaps[1].imgsrc == 1
    target = pyxel.Image(8, 8)
    target.bltm(0, 0, tm, 8, 8, 8, 8)
    assert target.pget(0, 0) == 12


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_zoom_follows_visible_selection_and_undo_shows_the_edited_cell(app, name):
    app.switch(name)
    app.update([])
    page = app.screens[name]
    canvas = page.view
    view = canvas.view
    view.scroll_to(0, 0)
    canvas.selection = (1, 1, 2, 2)
    canvas.zoom *= 2
    app.update([])
    unit = canvas.unit
    assert view.scroll_x <= unit and view.scroll_y <= unit

    view.scroll_to(48 * unit, 48 * unit)
    canvas.zoom /= 2
    app.update([])
    assert view.scroll_x > 3 * canvas.unit and view.scroll_y > 3 * canvas.unit
    canvas.tool = "pencil"
    position = view.scroll_x, view.scroll_y
    click(app, view.viewport, 5, 5, touch=True)
    assert canvas.selection is None
    key(app, pyxel.KEY_Z, control=True)
    assert canvas.selection == (1, 1, 2, 2)
    assert (view.scroll_x, view.scroll_y) == position
    assert "OFFSCREEN" in page.status()
    key(app, pyxel.KEY_Y, control=True)
    assert canvas.selection is None and (view.scroll_x, view.scroll_y) == position


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_drawing_stays_anchored_across_scroll_inputs(app, name):
    app.switch(name)
    app.update([])
    page = app.screens[name]
    view = page.view.view
    page.view.tool = "pencil"
    pointer(app, view.viewport, "down", 60, 60, touch=True)
    preview = bytes(page.picture.data_ptr())
    x, y = view.vbar.screen_origin
    app.update([raw_event("wheel", x + 2, y + 5, dy=-3)])
    key(app, pyxel.KEY_RIGHT)
    pointer(app, view.vbar, "down", 2, 160, touch=True, contact=2)
    pointer(app, view.vbar, "up", 2, 160, touch=True, contact=2)
    pointer(app, view.viewport, "up", 60, 60, touch=True)
    assert bytes(page.resource.data_ptr()) == preview


def test_undo_reveals_the_art_under_a_stationary_brush_even_after_scrolling(app):
    app.new_project()
    app.update([])
    canvas = app.screens["image"].view
    canvas.tool = "pencil"
    key(app, pyxel.KEY_RIGHT)
    view = canvas.view.viewport
    x, y = view.screen_origin
    app.update([raw_event("pointer_move", x + 251, y + 65)])
    click(app, view, 251, 65)
    key(app, pyxel.KEY_LEFT)
    key(app, pyxel.KEY_Z, control=True)
    assert canvas.hover_unit == (39, 8) and not canvas.brush_visible
    app.update([raw_event("pointer_move", x + 250, y + 65)])
    assert canvas.brush_visible


def test_retouch_selects_the_tile_without_creating_an_edit(app):
    app.new_project()
    page = app.screens["image"]
    app.update([])
    page.resource.pset(9, 2, page.color)
    unit = page.view.unit
    click(app, page.view, 17 * unit + 1, 2 * unit + 1)
    change = page.next_change()
    click(app, page.view, 9 * unit + 1, 2 * unit + 1, touch=True)
    assert page.next_change() == change
    click(app, page.use_tile, 4, 4, touch=True)
    assert app.screens["tilemap"].stamp == (1, 0, 1, 1)


def test_stamp_reports_selection_and_map_bounds_without_overwriting_neighbors(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    app.update([])
    page.view.selection = (0, 0, 1, 1)
    page.choose_stamp((1, 0, 2, 1))
    for _ in range(2):
        click(app, page.view, 3, 3)
        assert page.resource.pget(0, 0) == (1, 0)
        assert page.resource.pget(1, 0) == (0, 0)
        assert "DESELECT" in app.status_text()
    page.deselect()
    page.view.reveal_units(255, 0, 1, 1)
    app.update([])
    click(app, page.view, 255 * page.view.unit + 3, 3)
    assert page.resource.pget(255, 0) == (1, 0)
    assert "MAP EDGE" in app.status_text()
    page.view.selection = (255, 0, 1, 1)
    page.choose_stamp((1, 0, 2, 2))
    click(app, page.view, 255 * page.view.unit + 3, 3)
    assert "SELECTION AND MAP EDGE" in app.status_text()


def test_first_use_tile_reveals_the_stamp_in_the_source_panel(app):
    image, tilemap = app.screens["image"], app.screens["tilemap"]
    image.view.selection = (232, 232, 8, 8)
    app.update([])
    click(app, image.use_tile, 5, 5, touch=True)
    assert app.current == "tilemap" and tilemap.stamp == (29, 29, 1, 1)
    source = tilemap.bank_view
    view = source.view
    for flags in (False, True, False):
        if tilemap.flag_button.value != flags:
            click(app, tilemap.flag_button, 4, 4, touch=True)
        for scroll, size in (
            (view.scroll_x, view.view_width),
            (view.scroll_y, view.view_height),
        ):
            assert (
                scroll <= 29 * source.unit - 2 < 30 * source.unit + 2 <= scroll + size
            )


@pytest.mark.parametrize("size", [8, 16])
def test_a_whole_picture_can_be_dragged_off_tile_zero(app, size):
    app.new_project()
    pyxel.images[0].rect(0, 0, size, size, 9)
    app.switch("tilemap")
    page, image = app.screens["tilemap"], app.screens["image"]
    page.open_source()
    app.update([])
    assert (
        app.status_text() == "DRAG AROUND THE WHOLE PICTURE, THEN DRAG IT OFF TILE 0,0"
    )
    view = image.view
    unit = view.unit
    for start, end in (((0, 0), (size - 1, size - 1)), ((2, 2), (2, 18))):
        for kind, (x, y) in (("down", start), ("move", end), ("up", end)):
            pointer(app, view, kind, x * unit + 1, y * unit + 1, touch=True)
    assert view.selection == (0, 16, size, size)
    pixels = [image.resource.pget(3, y) for y in (3, 19)]
    assert pixels == [0, 9]


@pytest.mark.parametrize("tx, ty", [(12, 12), (28, 30)])
def test_source_jump_reveals_the_selected_map_cell_in_its_image(app, tx, ty):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(2, 3, (tx, ty))
    page.view.selection = (2, 3, 1, 1)
    page.open_source()
    app.update([])
    image = app.screens["image"].view
    assert image.selection == (tx * 8, ty * 8, 8, 8)
    view = image.view
    for start, size, scroll, shown in [
        (tx * 8, 8, view.scroll_x, view.view_width),
        (ty * 8, 8, view.scroll_y, view.view_height),
    ]:
        assert (
            scroll <= start * image.unit < (start + size) * image.unit <= scroll + shown
        )


@pytest.mark.parametrize("name, value", [("image", 8), ("tilemap", (1, 0))])
def test_copy_after_drawing_lets_a_tap_choose_the_destination(app, name, value):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    page.resource.pset(2, 2, value)
    view = page.view
    view.selection = (2, 2, 3, 3)
    view.tool = "pencil"
    point = 10 * view.unit + 1
    pointer(app, view, "down", point, point)
    assert view.preview_selection() is None and "SELECTION" not in page.status()
    key(app, pyxel.KEY_ESCAPE)
    assert view.selection == (2, 2, 3, 3)
    click(app, page.actions["copy"], 5, 5, touch=True)
    click(app, view, point, point, touch=True)
    assert page.resource.pget(10, 10) == page.empty_cell
    click(app, page.actions["paste"], 5, 5, touch=True)
    assert page.resource.pget(10, 10) == value
    assert view.selection == (10, 10, 3, 3)


@pytest.mark.parametrize("action", ["cut", "delete"])
def test_selection_reports_changes_to_both_tiles_and_flags(app, action):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(0, 0, (10, 6))
    click(app, page.flag_button, 6, 6)
    key(app, pyxel.KEY_S)
    click(app, page.view, 3, 4)
    click(app, page.flags.buttons[3], 6, 6)
    page.view.tool = "flag"
    app.update([])
    assert page.stamp_label.visible and page.stamp_label.text == "TILES+FLAGS"
    assert "TILES AND FLAGS" in page.actions[action].hint
    click(app, page.actions[action], 5, 5, touch=True)
    assert page.resource.pget(0, 0) == (0, 0) and not page.flags.value_at(0, 0)
    assert "TILES  FLAGS CLEARED IN 1 CELL" in app.status_text()
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(0, 0) == (10, 6) and page.flags.value_at(0, 0) == 8
    assert not app.dirty
    click(app, page.flag_button, 6, 6)
    assert "FLAGS" not in page.actions[action].hint
    key(app, pyxel.KEY_DELETE)
    assert page.resource.pget(0, 0) == (0, 0) and page.flags.value_at(0, 0) == 8


@pytest.mark.parametrize("copy", [False, True])
def test_selection_after_undo_opens_the_selected_tile_instead_of_the_stamp(app, copy):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(0, 0, (10, 6))
    key(app, pyxel.KEY_S)
    click(app, page.view, 3, 4)
    click(app, page.bank_view, 18, 10)
    click(app, page.view, 3, 4)
    assert page.resource.pget(0, 0) == (2, 1)
    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_C if copy else pyxel.KEY_S, control=copy)
    assert page.tray.selected is None
    assert page.source_stamp() == (10, 6, 1, 1)
    key(app, pyxel.KEY_RETURN)
    assert app.screens["image"].view.selection == (80, 48, 8, 8)


def test_map_paste_reports_clipping_source_and_flag_changes_together(app):
    app.new_project()
    pyxel.tilemaps[1].imgsrc = 1
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.rect(0, 0, 3, 1, (1, 0))
    click(app, page.flag_button, 5, 5)
    page.view.selection = (0, 0, 3, 1)
    click(app, page.flags.buttons[0], 5, 5)
    page.edit_selection("copy")
    page.index.value = 1
    page.view.selection = (255, 2, 1, 1)
    click(app, page.actions["paste"], 5, 5, touch=True)
    message = app.status_text()
    assert "CLIPPED TO 1X1" in message and "USING IMAGE 1" in message
    assert "FLAGS CHANGED IN 1 CELL" in message
    assert page.resource.pget(255, 2) == (1, 0) and page.flags.value_at(255, 2) == 1


def test_pasted_tiles_open_their_actual_source_and_report_a_missing_tile(app):
    app.new_project()
    pyxel.images[1] = pyxel.Image(8, 8)
    pyxel.tilemaps[1].imgsrc = 1
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(1, 1, (1, 0))
    page.view.selection = (1, 1, 1, 1)
    page.edit_selection("copy")
    page.view.selection = (3, 3, 1, 1)
    page.choose_stamp((2, 0, 1, 1))
    page.edit_selection("paste")
    assert page.source_stamp() == (1, 0, 1, 1)
    page.index.value = 1
    page.view.selection = (3, 3, 1, 1)
    page.edit_selection("paste")
    assert "OUTSIDE IMAGE 1" in app.status_text()
    assert page.resource.imgsrc == 1
    page.undo()
    assert page.resource.pget(3, 3) == (0, 0)


def test_narrower_source_reports_partial_tiles_on_switch_and_paste(app):
    app.new_project()
    pyxel.images[1] = pyxel.Image(12, 8)
    pyxel.tilemaps[0].pset(1, 1, (1, 0))
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.view.selection = (1, 1, 1, 1)
    page.edit_selection("copy")
    page.change_source(1)
    assert "1 CELL CLIPPED BY IMAGE 1" in app.status_text()
    page.view.selection = (2, 2, 1, 1)
    page.edit_selection("paste")
    assert "TILE 1,0 CLIPPED IN IMAGE 1" in app.status_text()
    page.undo()
    page.undo()
    assert not app.dirty and page.imgsrc() == 0


def test_image_zoom_aligns_odd_spans_with_the_cursor(app):
    app.new_project()
    image = app.screens["image"]
    image.resource.cls(11)
    image.resource.pset(0, 0, 8)
    image.view.grid = False
    frame = pyxel.Image(app.width, app.height)
    for unit in (2, 4, 8, 16):
        image.view.zoom = unit
        app.update([])
        image.view.view.scroll_to(0, 0)
        app.update([])
        app.draw(frame)
        x, y = image.view.screen_origin
        for i in range(unit + 1):
            for j in range(unit + 1):
                expected = 8 if i < unit and j < unit else 11
                assert frame.pget(x + i, y + j) == ART + expected


@pytest.mark.parametrize("name", ["image", "tilemap"])
@pytest.mark.parametrize("unit", [1, 2, 4])
def test_selection_keeps_small_cells_visible(app, name, unit):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    view = page.view
    view.zoom = unit / view.cell
    view.grid = False
    if name == "tilemap":
        page.bank().rect(8, 0, 8, 8, 8)
        page.resource.pset(5, 5, (1, 0))
    else:
        page.resource.pset(5, 5, 8)
    view.selection = (5, 5, 1, 1)
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y = view.screen_origin
    x += 5 * unit
    y += 5 * unit
    assert frame.pget(x, y) == ART + 8
    assert frame.pget(x - 1, y) in (app.theme.face, app.theme.ink)
    view.selection = (0, 0, 3, 3)
    app.draw(frame)
    x, y = view.screen_origin
    assert frame.pget(x, y) == ART
    assert frame.pget(x + 3 * unit, y) in (app.theme.face, app.theme.ink)


@pytest.mark.parametrize("size", [1, 2, 3, 4, 5])
def test_one_pixel_tiles_sample_the_same_color_before_and_after_painting(app, size):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.bank().pset(12, 4, 11)
    page.view.zoom = 1 / 8
    page.view.grid = False
    page.set_stamp((1, 0, size, size))
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin
    pointer(app, page.view, "move", 12, 12)
    app.draw(frame)
    assert frame.pget(x + 12, y + 12) == ART + 11
    click(app, page.view, 12, 12)
    pointer(app, page.view, "move", 32, 32)
    app.draw(frame)
    assert frame.pget(x + 12, y + 12) == ART + 11


def test_tile_source_only_exposes_whole_tiles(app):
    app.switch("tilemap")
    page = app.screens["tilemap"]
    source = page.bank_view
    view = source.view
    for zoom in (1, 2, 0.5):
        source.zoom = zoom
        for flags in (False, True, False):
            page.flag_button.value = flags
            app.update([])
            assert view.view_width % source.unit == view.view_height % source.unit == 0
            view.scroll_to(view.content_width, view.content_height)
            app.update([])
            click(app, source, source.width - 1, source.height - 1, touch=True)
            assert page.stamp == (31, 31, 1, 1)


@pytest.mark.parametrize("size", [(8, 8), (320, 120), (48, 80), (80, 320), (152, 256)])
def test_tile_source_frame_ends_at_the_last_tile_of_a_small_bank(app, size):
    pyxel.images[0] = pyxel.Image(*size)
    app.switch("tilemap")
    page = app.screens["tilemap"]
    source = page.bank_view
    view = source.view
    for folded in (True, False):
        page.overview.folded = folded
        for zoom in (0.5, 1, 2):
            source.zoom = zoom
            app.update([])
            x, y, w, h = view.well
            assert w - 2 <= size[0] * zoom and h - 2 <= size[1] * zoom
            assert view.hbar.visible == (w - 2 < size[0] * zoom)
            assert view.vbar.visible == (h - 2 < size[1] * zoom)
            right, bottom = x + w, y + h
            if view.hbar.visible:
                assert (view.hbar.x, view.hbar.width) == (x, w)
                bottom = view.hbar.y + view.hbar.height
            if view.vbar.visible:
                assert (view.vbar.y, view.vbar.height) == (y, h)
                right = view.vbar.x + view.vbar.width
            assert 0 <= view.width - right - x <= 1
            assert 0 <= view.height - bottom - y <= 1
            view.scroll_to(source.width, source.height)
            app.update([])
            click(app, source, source.width - 1, source.height - 1)
            assert page.stamp == (size[0] // 8 - 1, size[1] // 8 - 1, 1, 1)


def test_tile_source_keeps_a_large_stamp_framed_when_panels_move(app, tmp_path):
    pyxel.tilemaps[0] = pyxel.Tilemap(240, 240, 0)
    pyxel.images[0].cls(7)
    path = tmp_path / "tiles.pyxres"
    pyxel.save(str(path))
    app.open_project(path)
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.bank_view.zoom = 2
    page.choose_stamp((0, 0, 32, 32))
    view = page.bank_view.view
    frame = pyxel.Image(app.width, app.height)
    for flags, folded in ((False, False), (True, False), (True, True), (True, False)):
        page.flag_button.value = flags
        page.overview.folded = folded
        app.update([])
        app.draw(frame)
        x, y, w, h = view.viewport.screen_rect
        assert h >= 4 * page.bank_view.unit
        for i, j, dx, dy in (
            (x, y + h // 2, -1, 0),
            (x + w - 1, y + h // 2, 1, 0),
            (x + w // 2, y, 0, -1),
            (x + w // 2, y + h - 1, 0, 1),
        ):
            assert [frame.pget(i + d * dx, j + d * dy) for d in range(4)] == [
                ART + 7,
                app.theme.ink,
                app.theme.face,
                app.theme.ink,
            ]
        assert view.vbar.screen_origin[0] - (x + w + 3) >= app.theme.scroll_gap
        assert view.hbar.screen_origin[1] - (y + h + 3) >= app.theme.scroll_gap


def test_recent_stamp_shows_both_ends_even_for_a_long_strip(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.bank().rect(0, 0, 8, 128, 8)
    page.bank().rect(0, 128, 8, 128, 11)
    page.set_stamp((0, 0, 1, 32))
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y, w, h = page.tray.cell_rect(0)
    ox, oy = page.tray.screen_origin
    colors = {frame.pget(ox + x + i, oy + y + j) for i in range(w) for j in range(h)}
    assert {ART + 8, ART + 11} <= colors


def test_recent_stamp_keeps_thin_lines_and_tracks_source_edits(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.bank().rect(0, 0, 32, 1, 8)
    page.set_stamp((0, 0, 4, 1))
    frame = pyxel.Image(app.width, app.height)

    def line():
        app.switch("tilemap")
        app.update([])
        app.draw(frame)
        x, y = page.tray.screen_origin
        return sum(
            frame.pget(x + i, y + j) == ART + 8 for i in range(20) for j in range(20)
        )

    assert line() == 16
    app.switch("image")
    image = app.screens["image"]
    image.view.selection = (0, 0, 32, 1)
    image.edit_selection("cut")
    assert line() == 0
    app.switch("image")
    image.undo()
    assert line() == 16


def test_whole_map_and_source_fit_and_the_last_tile_remains_selectable(app):
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = 1 / 8
    page.bank_view.zoom = 1 / 2
    app.update([])
    for view in (page.view, page.bank_view):
        assert (
            view.width <= view.view.view_width and view.height <= view.view.view_height
        )
    click(app, page.bank_view, 127, 127, touch=True)
    assert page.stamp == (31, 31, 1, 1)
    click(app, page.view, 255, 255)
    assert page.resource.pget(255, 255) == (31, 31)


def test_cell_flag_selection_is_temporary_and_restores_mixed_bits(app, tmp_path):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    flags = page.flags
    viewport = page.view.view.viewport.screen_rect
    click(app, page.flag_button, 6, 6, touch=True)
    assert flags.visible and not app.dirty and not page.can_undo
    assert page.view.view.viewport.screen_rect == viewport

    key(app, pyxel.KEY_S)
    click(app, page.view, 3, 4, touch=True)
    click(app, flags.buttons[7], 6, 6, touch=True)
    pointer(app, page.view, "down", 2, 3, touch=True)
    pointer(app, page.view, "move", 22, 5, touch=True)
    pointer(app, page.view, "up", 22, 5, touch=True)
    assert flags.buttons[7].mixed
    click(app, flags.buttons[0], 6, 6, touch=True)
    assert flags.buttons[0].latched and flags.buttons[7].mixed
    assert [flags.value_at(x, 0) for x in range(2)] == [129, 1]
    click(app, flags.buttons[7], 6, 6)
    assert [flags.value_at(x, 0) for x in range(2)] == [129, 129]
    click(app, flags.buttons[7], 6, 6)
    assert [flags.value_at(x, 0) for x in range(2)] == [1, 1]
    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_Z, control=True)
    assert [flags.value_at(x, 0) for x in range(2)] == [129, 1]
    assert flags.buttons[7].mixed and not app.dirty
    pointer(app, page.view, "move", 68, 36)
    assert "CELL 4,2   FLAGS --------  VALUE 0" in page.status()
    assert "MIXED" in flags.target.text
    click(app, page.deselect_button, 5, 6, touch=True)
    assert page.view.selection is None
    assert not any(bytes(page.resource.data_ptr()))

    path = tmp_path / "map.pyxres"
    app._save_to(path, None)
    assert "CELL FLAGS NOT SAVED" in app.status_text()
    assert flags.value_at(0, 0) == 129
    app.open_project(path)
    assert app.changes_dialog
    app.changes_dialog.ok_button.activate()
    assert not app.screens["tilemap"].flags.layers


@pytest.mark.parametrize("touch", [False, True])
def test_flag_pen_previews_one_reversible_stroke_without_replacing_tiles(app, touch):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.rect(0, 0, 4, 1, (1, 0))
    original = bytes(page.resource.data_ptr())
    flags = page.flags
    click(app, page.flag_button, 6, 6, touch=touch)
    click(app, flags.buttons[7], 6, 6, touch=touch)
    click(app, page.view, 19, 4, touch=touch)
    click(app, flags.buttons[0], 6, 6, touch=touch)

    def drag():
        pointer(app, page.view, "down", 3, 4, touch=touch)
        pointer(app, page.view, "move", 55, 4, touch=touch)
        pointer(app, page.view, "move", 19, 4, touch=touch)

    def values():
        return [flags.value_at(x, 0) for x in range(4)]

    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin
    drag()
    app.draw(frame)
    assert frame.pget(x + 40, y + 8) == flags.buttons[0].color
    assert values() == [0, 128, 0, 0]
    key(app, pyxel.KEY_ESCAPE)
    app.draw(frame)
    assert frame.pget(x + 40, y + 8) != flags.buttons[0].color
    assert values() == [0, 128, 0, 0]

    drag()
    pointer(app, page.view, "up", 19, 4, touch=touch)
    assert values() == [1, 129, 1, 1]
    drag()
    pointer(app, page.view, "up", 19, 4, touch=touch)
    assert values() == [0, 128, 0, 0]
    key(app, pyxel.KEY_Z, control=True)
    assert values() == [1, 129, 1, 1]
    key(app, pyxel.KEY_Z, control=True)
    assert values() == [0, 128, 0, 0]
    assert not app.dirty and bytes(page.resource.data_ptr()) == original

    click(app, page.flag_button, 6, 6, touch=touch)
    assert page.view.tool == "pencil"
    click(app, page.view, 19, 4, touch=touch)
    assert page.resource.pget(1, 0) == (0, 0) and flags.value_at(1, 0) == 128


@pytest.mark.parametrize("touch", [False, True])
def test_flag_preview_and_filter_follow_the_edit_and_cancel_together(app, touch):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    flags = page.flags
    click(app, page.flag_button, 6, 6, touch=touch)
    click(app, flags.buttons[2], 6, 6, touch=touch)
    flags.filter.value = 7
    page.view.selection = (0, 0, 1, 1)
    pointer(app, page.view, "down", 6, 6, touch=touch)
    assert flags.filter.value == 2 and flags.buttons[2].latched
    assert "VALUE 4" in flags.target.text and flags.value_at(0, 0) == 0
    if touch:
        pointer(app, page.view, "cancel", 6, 6, touch=True)
    else:
        key(app, pyxel.KEY_ESCAPE)
    assert flags.filter.value == 7 and not flags.buttons[2].latched
    assert "VALUE 0" in flags.target.text and not page.can_undo

    click(app, page.view, 6, 6, touch=touch)
    assert flags.filter.value == 2 and flags.value_at(0, 0) == 4
    key(app, pyxel.KEY_S)
    click(app, flags.buttons[7], 6, 6, touch=touch)
    assert flags.filter.value == 7 and flags.value_at(0, 0) == 132
    if touch:
        click(app, page.deselect_button, 6, 6, touch=True)
    else:
        key(app, pyxel.KEY_ESCAPE)
    assert flags.filter.value == 7 and flags.brush == 4
    click(app, flags.buttons[5], 6, 6, touch=touch)
    assert flags.filter.value is None and flags.brush == 36
    key(app, pyxel.KEY_Z, control=True)
    assert flags.value_at(0, 0) == 4 and not app.dirty


def test_flag_pen_shows_the_operation_before_and_during_a_stroke(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 6, 6)
    click(app, page.flags.buttons[3], 6, 6)
    view = page.view
    pointer(app, view, "move", 6, 6)
    assert page.next_flags.text == "SET FLAG 3"
    click(app, view, 6, 6)
    for x, action in [(6, "CLEAR"), (24, "SET"), (6, "CLEAR")]:
        pointer(app, view, "move", x, 6)
        assert page.next_flags.text == f"{action} FLAG 3"
    key(app, pyxel.KEY_RIGHT)
    assert page.next_flags.text == "SET FLAG 3"
    key(app, pyxel.KEY_LEFT)
    assert page.next_flags.text == "CLEAR FLAG 3"
    pointer(app, view, "down", 6, 6)
    pointer(app, view, "move", 24, 6)
    assert page.next_flags.text == "CLEAR FLAG 3"
    pointer(app, view, "up", 24, 6)
    assert not page.flags.layers
    assert page.next_flags.text == "SET FLAG 3"


@pytest.mark.parametrize("method", ["mouse", "touch", "key", "shift"])
def test_resume_stamping_after_flagging_and_open_the_chosen_source(app, method):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.set_stamp((1, 0, 1, 1))
    click(app, page.flag_button, 6, 6)
    click(app, page.flags.buttons[5], 6, 6)
    click(app, page.view, 6, 6)
    assert page.tray.selected is None
    if method == "key":
        key(app, pyxel.KEY_1)
    elif method == "shift":
        key(app, pyxel.KEY_RIGHT, shift=True)
    else:
        click(app, page.tray, 6, 6, touch=method == "touch")
    tx = 2 if method == "shift" else 1
    assert page.view.tool == "pencil" and page.next_flags.text == "ADD 5"
    click(app, page.view, 22, 6)
    assert page.resource.pget(1, 0) == (tx, 0) and page.flags.value_at(1, 0) == 32
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(1, 0) == (0, 0) and page.flags.value_at(1, 0) == 0
    assert page.flags.value_at(0, 0) == 32

    key(app, pyxel.KEY_A, control=True)
    click(app, page.tray, 6, 6, touch=True)
    assert page.view.selection == (0, 0, *page.map_size())
    key(app, pyxel.KEY_RETURN)
    assert app.current == "image"
    assert app.screens["image"].view.selection == (tx * 8, 0, 8, 8)


@pytest.mark.parametrize("action", ["copy", "cut"])
def test_pasting_flags_from_empty_cells_preserves_destination_tiles(app, action):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.rect(6, 2, 2, 1, (1, 0))
    click(app, page.flag_button, 5, 5)
    page.view.selection = (1, 2, 2, 1)
    click(app, page.flags.buttons[0], 5, 5)
    page.edit_selection(action)
    page.view.selection = (6, 2, 1, 1)
    for method, expected in [
        (lambda: page.edit_selection("paste"), 1),
        (page.undo, 0),
        (page.redo, 1),
    ]:
        method()
        for x in (6, 7):
            assert page.resource.pget(x, 2) == (1, 0)
            assert page.flags.value_at(x, 2) == expected
        assert not app.dirty
    page.undo()
    click(app, page.flag_button, 5, 5)
    assert not page.actions["paste"].enabled
    assert "SHOW CELL FLAGS" in page.actions["paste"].disabled_hint
    click(app, page.actions["paste"], 4, 4, touch=True)
    assert "SHOW CELL FLAGS" in app.status_text()
    page.edit_selection("paste")
    assert "SHOW CELL FLAGS" in app.status_text()
    assert page.resource.pget(6, 2) == (1, 0)
    assert page.flags.value_at(6, 2) == 0


def test_paste_includes_flags_only_when_visible_at_both_ends(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 6, 6)
    click(app, page.view, 19, 4)
    click(app, page.flag_button, 6, 6)
    for copy_flags, paste_flags in [
        (False, False),
        (False, True),
        (True, False),
        (True, True),
    ]:
        if page.flags.visible != copy_flags:
            click(app, page.flag_button, 6, 6)
        page.view.selection = (0, 0, 1, 1)
        key(app, pyxel.KEY_C, control=True)
        if page.flags.visible != paste_flags:
            click(app, page.flag_button, 6, 6)
        page.view.selection = (1, 0, 1, 1)
        assert ("INCLUDES CELL FLAGS" in page.paste_hint()) == (
            copy_flags and paste_flags
        )
        key(app, pyxel.KEY_V, control=True)
        if not (copy_flags and paste_flags):
            assert page.flags.value_at(1, 0) == 1 and not app.dirty
    assert "FLAGS CLEARED IN 1 CELL" in app.status_text()
    assert not page.flags.layer and not app.dirty
    key(app, pyxel.KEY_Z, control=True)
    assert page.flags.value_at(1, 0) == 1

    key(app, pyxel.KEY_C, control=True, shift=True)
    page.index.value = 1
    key(app, pyxel.KEY_V, control=True, shift=True)
    assert "FLAGS CHANGED IN 1 CELL" in app.status_text()
    assert page.flags.value_at(1, 0) == 1 and not app.dirty


def test_flag_filter_follows_picked_bits_and_reports_a_full_view(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    flags = page.flags
    click(app, page.flag_button, 6, 6)
    page.view.selection = (0, 0, 64, 64)
    click(app, flags.buttons[7], 6, 6)
    click(app, page.deselect_button, 6, 6)
    page.view.view.scroll_to(320, 320)
    flags.filter.value = 0
    app.update([])
    assert flags.view_status.text == "NONE IN VIEW"
    key(app, pyxel.KEY_I)
    click(app, page.view, 323, 324)
    assert flags.filter.value == 7 and flags.view_status.text == "ALL IN VIEW"

    page.view.selection = (20, 20, 1, 1)
    click(app, flags.buttons[0], 6, 6)
    assert flags.filter.value == 0
    click(app, page.view, 323, 324)
    assert flags.brush == 129 and flags.filter.value is None


def test_cell_flag_brush_and_history_follow_edits_across_banks(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    flags = page.flags
    click(app, page.flag_button, 6, 6)
    click(app, flags.buttons[2], 6, 6)
    click(app, page.bank_view, 10, 2)
    click(app, page.view, 4, 4)
    assert page.resource.pget(0, 0) == (1, 0) and flags.value_at(0, 0) == 4
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(0, 0) == (0, 0) and not flags.layers and not app.dirty
    key(app, pyxel.KEY_Y, control=True)
    assert page.resource.pget(0, 0) == (1, 0) and flags.value_at(0, 0) == 4
    page.view.selection = (0, 0, 2, 1)
    page.edit_selection("copy")
    page.edit_selection("rotate")
    page.edit_selection("flipv")
    assert flags.value_at(0, 1) == 4 and page.resource.pget(0, 1) == (1, 0)
    for _ in range(2):
        key(app, pyxel.KEY_X, control=True, shift=True)
    assert not flags.layers
    page.index.value = 1
    key(app, pyxel.KEY_V, control=True, shift=True)
    assert flags.value_at(0, 1) == 4 and page.resource.pget(0, 1) == (1, 0)
    page.view.selection = (3, 5, 1, 1)
    page.edit_selection("paste")
    assert flags.value_at(3, 5) == 4 and page.resource.pget(3, 5) == (1, 0)
    page.index.value = 0
    assert flags.layer is None


def test_flag_colors_are_reserved_on_every_default_color_pair(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = 1
    app.update([])
    click(app, page.flag_button, 6, 6)
    page.view.view.scroll_to(0, 0)
    # Rows set the flagged tile, columns set its unflagged neighbour.
    marks = pyxel.Image(32, 16)
    for row in range(16):
        page.bank().rect(row * 8, 0, 8, 8, row)
        for col in range(16):
            page.resource.pset(2 * col, row, (col, 0))
            page.resource.pset(2 * col + 1, row, (row, 0))
            marks.pset(2 * col + 1, row, 255)
    page.flags.write((0, 0, 32, 16), marks)
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin

    colors = {button.color for button in page.flags.buttons}
    assert len(colors) == 8
    for bit in (None, *range(8)):
        page.flags.filter.value = bit
        expected = 7 if bit is None else page.flags.buttons[bit].color
        app.draw(frame)
        for row in range(16):
            for col in range(16):
                i, j = x + col * 16, y + row * 8
                assert frame.pget(i + 12, j + 4) == expected
                for dx in (0, 4, 7, 8, 15):
                    assert frame.pget(i + dx, j + 4) not in colors | {7}


@pytest.mark.parametrize("grid", [False, True])
def test_flag_pen_and_menu_show_the_same_bit_on_a_mixed_cell(app, grid):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 6, 6)
    page.view.grid = grid
    flags = page.flags
    assert flags.filter.value == flags.pen == 0
    click(app, page.view, 6, 6)
    click(app, flags.buttons[3], 6, 6)
    click(app, page.view, 6, 6)
    assert flags.value_at(0, 0) == 9
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin
    for bit in (3, 0, 3):
        click(app, flags.filter, 6, 6)
        click(app, flags.filter.menu.items[bit + 1], 5, 4)
        app.draw(frame)
        assert flags.filter.value == flags.pen == bit
        assert flags.buttons[bit].latched
        assert frame.pget(x + 8, y + 8) == flags.buttons[bit].color
    click(app, page.view, 6, 6)
    assert flags.value_at(0, 0) == 1
    assert not app.dirty


@pytest.mark.parametrize("zoom", [4, 2, 1, 0.5, 0.25, 0.125])
def test_flag_mask_is_independent_of_art_grid_and_selection(app, zoom):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    view, flags = page.view, page.flags
    view.zoom = zoom
    view.grid = True
    app.update([])
    click(app, page.flag_button, 6, 6)
    view.view.scroll_to(0, 0)
    view.selection = (1, 1, 3, 3)
    marks = pyxel.Image(3, 3)
    marks.cls(129)
    marks.pset(1, 1, 1)
    flags.write(view.selection, marks)
    flags.filter.value = 7
    app.update([])
    assert flags.view_status.text == "HOLD MASK"
    frame = pyxel.Image(app.width, app.height)
    x, y = view.screen_origin
    unit = view.unit
    pointer(app, flags.show_mask, "down", 6, 6, touch=True)
    for color in (1, 7):
        page.bank().cls(color)
        app.draw(frame)
        for j in range(5 * unit):
            for i in range(5 * unit):
                on = flags.value_at(i // unit, j // unit) & 128
                assert frame.pget(x + i, y + j) == (7 if on else 1)
    pointer(app, flags.show_mask, "cancel", 6, 6, touch=True)
    app.draw(frame)
    assert not flags.show_mask.pressed
    restored = frame.pget(x + 5 * unit + 1, y + 1)
    assert pyxel.colors[restored] == pyxel.DEFAULT_COLORS[5]
    assert view.selection == (1, 1, 3, 3) and not app.dirty


@pytest.mark.parametrize("zoom", [4, 2, 1, 0.5, 0.25, 0.125])
def test_cell_flag_filter_marks_only_matching_cells_on_yellow(app, zoom):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.bank().cls(10)
    page.view.zoom = zoom
    app.update([])
    page.view.view.scroll_to(0, 0)
    click(app, page.flag_button, 6, 6)
    flags = page.flags
    page.view.selection = (0, 0, 2, 1)
    click(app, flags.buttons[0], 6, 6)
    page.view.selection = (1, 0, 1, 1)
    click(app, flags.buttons[1], 6, 6)
    page.view.selection = None
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin
    unit = page.view.unit
    for bit, count in [(0, 2), (1, 1), (2, 0)]:
        flags.filter.value = bit
        app.draw(frame)
        background = pyxel.DEFAULT_COLORS[5]
        for j in range(unit + 1):
            for i in range(2 * unit + 1):
                rgb = pyxel.colors[frame.pget(x + i, y + j)]
                if not ((2 - count) * unit <= i < 2 * unit and j < unit):
                    assert rgb == background
                else:
                    assert rgb in (
                        background,
                        pyxel.DEFAULT_COLORS[flags.buttons[bit].color],
                    )
        for col in range(2 - count, 2):
            center = frame.pget(x + col * unit + unit // 2, y + (unit - 1) // 2)
            assert center == flags.buttons[bit].color
    assert not app.dirty


@pytest.mark.parametrize("zoom", [4, 2, 1, 0.5, 0.25, 0.125])
def test_flag_fill_distinguishes_two_cells_from_a_two_cell_hole(app, zoom):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = zoom
    app.update([])
    click(app, page.flag_button, 6, 6)
    page.view.view.scroll_to(0, 0)
    page.bank().cls(1)
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin
    unit = page.view.unit
    marks = pyxel.Image(256, 256)

    for hole in (False, True):
        marks.cls(int(hole))
        marks.rect(3, 3, 2, 1, int(not hole))
        page.flags.write((0, 0, 256, 256), marks)
        app.update([])
        app.draw(frame)
        for row in range(8):
            for col in range(8):
                on = (row == 3 and col in (3, 4)) != hole
                center = frame.pget(
                    x + col * unit + unit // 2, y + row * unit + (unit - 1) // 2
                )
                assert (center == page.flags.buttons[0].color) == on
                if not on:
                    background = pyxel.DEFAULT_COLORS[0]
                    for j in range(row * unit, (row + 1) * unit):
                        for i in range(col * unit, (col + 1) * unit):
                            assert pyxel.colors[frame.pget(x + i, y + j)] == background


@pytest.mark.parametrize("zoom", [4, 2, 1, 0.5, 0.25, 0.125])
def test_flag_swatches_keep_their_color_even_on_matching_tiles(app, zoom):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = zoom
    app.update([])
    click(app, page.flag_button, 6, 6)
    page.view.view.scroll_to(0, 0)
    flags = page.flags
    marks = pyxel.Image(8, 1)
    for i in range(8):
        marks.pset(i, 0, 1 << i)
    flags.write((0, 0, 8, 1), marks)
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.screen_origin
    unit = page.view.unit
    for i, button in enumerate(flags.buttons):
        page.bank().cls(button.color)
        for bit in (None, i):
            flags.filter.value = bit
            app.draw(frame)
            cx = x + i * unit + unit // 2
            cy = y + (unit - 1) // 2
            assert frame.pget(cx, cy) == button.color
            # No other cell or guide can borrow the button color.
            assert frame.pget(cx, cy + unit) != button.color
            pointer(app, page.view, "move", cx - x, cy - y)
            app.draw(frame)
            assert frame.pget(cx, cy) == button.color
            pointer(app, page.view, "move", -5, -5)
    click(app, page.flag_button, 6, 6)
    app.draw(frame)
    assert pyxel.colors[frame.pget(x, y)] == pyxel.DEFAULT_COLORS[button.color]
    assert not app.dirty


@pytest.mark.parametrize("unit", [1, 2])
def test_full_flag_layer_keeps_selection_on_the_frame_and_overview(app, unit):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = unit / 8
    app.update([])
    click(app, page.flag_button, 6, 6)
    page.view.view.scroll_to(0, 0)
    marks = pyxel.Image(256, 256)
    marks.cls(1)
    page.flags.write((0, 0, 256, 256), marks)
    page.view.selection = (21, 33, 30, 24)
    for _ in app._state().focus_order():
        key(app, pyxel.KEY_TAB)
        if page.view.focused:
            break
    assert page.view.focused
    app.update([])
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y = page.view.screen_origin
    for i in range(128):
        assert (frame.pget(x + i, y - 1) == app.theme.selection) == (
            21 * unit <= i < 51 * unit
        )
        assert (frame.pget(x - 1, y + i) == app.theme.selection) == (
            33 * unit <= i < 57 * unit
        )
        assert frame.pget(x + i, y + 33 * unit) == page.flags.buttons[0].color
    overview = page.overview.body.children[0]
    x, y = overview.screen_origin
    d = overview.divisor()
    top = {frame.pget(x + 1 + i, y + 1 + 33 // d) for i in range(21 // d, 51 // d)}
    assert top == {app.theme.face, app.theme.ink}


def test_flag_marks_pan_with_the_map_at_the_viewport_edges(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = 0.25
    app.update([])
    click(app, page.flag_button, 6, 6)
    page.bank().cls(1)
    marks = pyxel.Image(256, 256)
    marks.cls(1)
    page.flags.write((0, 0, 256, 256), marks)
    frame = pyxel.Image(app.width, app.height)
    x, y = page.view.view.viewport.screen_origin

    def snapshot(dx, dy):
        page.view.view.scroll_to(dx, dy)
        app.update([])
        app.draw(frame)
        return bytes(frame.data_ptr())

    before = snapshot(0, 0)
    after = snapshot(2, 4)
    for j in range(252):
        start = (y + j) * frame.width + x
        old = start + 4 * frame.width + 2
        assert after[start : start + 254] == before[old : old + 254]


@pytest.mark.parametrize("zoom", [4, 2, 1, 0.5, 0.25, 0.125])
def test_flag_marks_survive_the_selection_pen_and_stamp_at_every_scale(app, zoom):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    view = page.view
    view.zoom = zoom
    app.update([])
    view.view.scroll_to(0, 0)
    click(app, page.flag_button, 6, 6)
    marks = pyxel.Image(8, 8)
    marks.cls(1)
    marks.rect(3, 3, 2, 1, 0)
    page.flags.write((0, 0, 8, 8), marks)
    view.selection = (2, 2, 4, 4)
    frame = pyxel.Image(app.width, app.height)
    x, y = view.screen_origin
    u = view.unit
    for outside, inside in [(1, 11), (11, 1), (1, 7), (7, 1), (10, 1), (1, 10)]:
        page.bank().rect(0, 0, 8, 8, outside)
        page.bank().rect(8, 0, 8, 8, inside)
        page.resource.rect(1, 1, 3, 3, (1, 0))
        for tool in ("flag", "pencil", "select"):
            view.tool = tool
            pointer(app, view, "move", 3 * u, 3 * u)
            app.draw(frame)
            for j in range(8):
                for i in range(8):
                    color = frame.pget(x + i * u + u // 2, y + j * u + (u - 1) // 2)
                    assert (color == page.flags.buttons[0].color) == bool(
                        marks.pget(i, j)
                    )


@pytest.mark.parametrize("tool", ["pencil", "line", "rect", "bucket"])
def test_brush_on_matching_art_preserves_the_target_and_shows_both_inks(app, tool):
    app.new_project()
    page = app.screens["image"]
    view = page.view
    view.grid = False
    view.tool = tool
    frame = pyxel.Image(app.width, app.height)
    for unit in (1, 2, 4, 8, 16):
        view.zoom = unit
        app.update([])
        view.view.scroll_to(0, 0)
        for color in (1, 7):
            page.resource.cls(color)
            page.color = color
            pointer(app, view, "move", 3 * unit, 3 * unit)
            app.draw(frame)
            x, y = view.screen_origin
            x, y = x + 3 * unit, y + 3 * unit
            assert frame.pget(x + unit // 2, y + unit // 2) == ART + color
            pixels = {
                frame.pget(x + i, y + j)
                for j in range(-2, unit + 2)
                for i in range(-2, unit + 2)
            }
            assert {app.theme.face, app.theme.ink} <= pixels
            app.draw()
            assert pyxel.screen.pget(x, y) == frame.pget(x, y)
    assert not app.dirty


@pytest.mark.parametrize("direct", [False, True])
def test_replacing_a_map_swaps_its_temporary_flags_with_import_history(
    app, tmp_path, direct
):
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 6, 6)
    page.view.selection = (1, 2, 1, 1)
    click(app, page.flags.buttons[3], 6, 6)
    assert page.flags.value_at(1, 2) == 8 and not app.dirty
    path = tmp_path / "other.pyxres"
    pyxel.save(str(path))
    app.update([raw_event("file_drop", data=(str(path),))])
    importer = app.screens["import"]
    source = importer.sources[importer.current]
    for i, item in enumerate(source["items"]):
        k = (importer.current, i)
        importer.checked[k] = item["kind"] == "TILEMAP" and item["index"] == 0
        if importer.checked[k]:
            importer.destinations[k] = 0
    importer.show_targets()
    importer.ok.activate()
    assert page.flags.value_at(1, 2) == 8
    app._state().modal.ok_button.activate()
    assert app.current == "tilemap" and page.flags.layer is None
    click(app, page.flags.buttons[0], 5, 5)
    click(app, page.view, 19, 35)
    assert page.flags.value_at(1, 2) == 1

    if direct:
        app.switch("import")
        key(app, pyxel.KEY_Z, control=True)
        assert page.flags.value_at(1, 2) == 8
        key(app, pyxel.KEY_Y, control=True)
        app.switch("tilemap")
        assert page.flags.value_at(1, 2) == 1
        key(app, pyxel.KEY_Z, control=True)
        assert page.flags.layer is None
        return

    key(app, pyxel.KEY_Z, control=True)
    assert page.flags.layer is None and app.dirty and app.top_bar.undo.enabled
    key(app, pyxel.KEY_Z, control=True)
    assert page.flags.value_at(1, 2) == 8 and not app.dirty
    key(app, pyxel.KEY_Y, control=True)
    assert page.flags.layer is None and app.dirty and app.top_bar.redo.enabled
    key(app, pyxel.KEY_Y, control=True)
    assert page.flags.value_at(1, 2) == 1 and app.current == "tilemap"

    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_Z, control=True)
    click(app, page.view, 19, 35)
    assert page.flags.value_at(1, 2) == 9
    assert not page.can_redo and not importer.can_redo


def test_first_press_draws_and_preview_isolates_the_selected_pixels(app):
    app.new_project()
    app.update([])
    page = app.screens["image"]
    click(app, page.view, 2, 2)
    assert page.resource.pget(0, 0) == page.color
    page.view.selection = (0, 0, 1, 1)
    x, y, w, h = page.preview.screen_rect
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    assert frame.pget(x + w // 2, y + h // 2) == ART + page.color
    app.top_bar.undo.activate()
    page.view.selection = (0, 0, 1, 1)
    app.draw(frame)
    assert page.resource.pget(0, 0) == 0
    cx, cy = x + (w - 1) // 2, y + (h - 1) // 2
    assert frame.pget(cx, cy) == ART
    assert frame.pget(cx + 1, cy) == app.theme.muted
    assert frame.pget(cx + 2, cy) == app.theme.face


def test_zoom_shortcuts_and_release_outside_the_canvas(app):
    image = app.screens["image"]
    view = image.view
    view.view.scroll_to(960, 960)
    width = view.view.view_width
    center = (view.view.scroll_x + width / 2) / view.unit
    view.zoom = 4
    assert abs((view.view.scroll_x + width / 2) / view.unit - center) <= 0.5
    key(app, pyxel.KEY_A, control=True)
    assert view.selection == (0, 0, image.resource.width, image.resource.height)
    key(app, pyxel.KEY_ESCAPE)
    key(app, pyxel.KEY_2, shift=True)
    assert image.color == image.palette.grid.selected == 9
    key(app, pyxel.KEY_P)
    image.resource.cls(0)
    view.view.scroll_to(0, 0)
    pointer(app, view, "down", 2, 2)
    pointer(app, view, "up", width + 48, 2)
    assert image.resource.pget((width - 1) // view.unit, 0) == 9
    assert image.resource.pget((width - 1) // view.unit + 1, 0) == 0


@pytest.mark.parametrize("tool", ["pencil", "rectb", "rect", "circb", "circ"])
def test_shift_drags_replace_the_preview_with_the_final_line_or_square(app, tool):
    image = app.screens["image"]
    image.resource.cls(0)
    view = image.view
    view.tool = tool
    original = bytes(image.resource.data_ptr())
    unit = view.unit
    pointer(app, view, "down", 2 * unit + 1, 2 * unit + 1, shift=True)
    pointer(app, view, "move", 2 * unit + 1, 9 * unit + 1, shift=True)
    assert bytes(image.resource.data_ptr()) == original
    pointer(app, view, "up", 6 * unit + 1, 4 * unit + 1, shift=True)
    expected = pyxel.Image(image.resource.width, image.resource.height)
    if tool == "pencil":
        expected.line(2, 2, 6, 4, image.color)
    else:
        name = {"rectb": "rectb", "rect": "rect", "circb": "ellib", "circ": "elli"}[
            tool
        ]
        getattr(expected, name)(2, 2, 5, 5, image.color)
    assert bytes(image.resource.data_ptr()) == bytes(expected.data_ptr())
    app.top_bar.undo.activate()
    assert bytes(image.resource.data_ptr()) == original


def test_touch_panning_does_not_pick_and_palette_sliders_preview_until_commit(app):
    app.switch("palette")
    app.update([])
    page = app.screens["palette"]
    view = page.view
    page.select(15)
    pyxel.images[0].cls(4)
    vp = view.view.viewport
    view.view.scroll_to(32, 32)
    pointer(app, vp, "down", 10, 10, touch=True)
    pointer(app, vp, "move", 42, 42, touch=True)
    pointer(app, vp, "move", 56, 56, touch=True)
    pointer(app, vp, "up", 56, 56, touch=True)
    assert page.color == 15 and view.view.scroll_x == 0
    click(app, vp, 10, 10, touch=True)
    assert page.color == 4

    field, slider = page.fields["R"]
    original = page.rgb()
    pointer(app, slider, "down", 2, 2)
    pointer(app, slider, "move", slider.width - 1, 2)
    preview = (original & 0xFFFF) | 0xFF0000
    assert field.value == 255 and page.hex.value == pyxel.colors[ART + 4] == preview
    assert page.rgb() == original and not app.dirty
    app.update([raw_event("cancel")])
    assert page.hex.value == pyxel.colors[ART + 4] == original
    click(app, slider, slider.width - 1, 2)
    assert page.rgb() == preview and app.dirty
    app.top_bar.undo.activate()
    assert page.rgb() == original and not app.dirty


def test_last_image_in_a_long_usage_list_can_be_reached_and_opened(app):
    pyxel.images[:] = [pyxel.Image(8, 8) for _ in range(16)]
    pyxel.images[-1].cls(6)
    app._install_screens(build_screens(app))
    app.switch("palette")
    app.update([])
    screen = app.screens["palette"]
    screen.select(6)
    last = next(
        w
        for w in descendants(screen.color_panel)
        if isinstance(w, Link) and w.text == "IMAGE 15"
    )
    scroll = next(w for w in last.ancestors() if isinstance(w, ScrollView))
    ox, oy = scroll.viewport.screen_origin
    app.update([raw_event("wheel", ox + 3, oy + 3, dy=-40)])
    assert oy <= last.screen_origin[1] < oy + scroll.view_height
    click(app, last, 2, 2)
    assert screen.preview_index.value == 15
    assert screen.used_label.text == "COLOR 6 IS USED BY 64 PX IN IMAGE 15"


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_overview_keeps_the_frame_for_a_single_hidden_column(app, name):
    if name == "image":
        pyxel.images[0] = pyxel.Image(257, 256)
    else:
        pyxel.tilemaps[0] = pyxel.Tilemap(257, 256, 0)
    app._install_screens(build_screens(app))
    app.switch(name)
    page = app.screens[name]
    page.view.zoom = 1 / page.view.cell
    app.update([])
    view = page.view.view
    overview = page.overview.body.children[0]
    x, y, w, h = overview.screen_rect
    frame = pyxel.Image(app.width, app.height)
    for left in (0, 1):
        view.scroll_to(left, 0)
        app.update([])
        app.draw(frame)
        assert view.scroll_x == left
        assert frame.pget(x + w // 2, y - 2) == app.theme.ink
        assert frame.pget(x + w // 2, y + h + 1) == app.theme.ink


def test_overview_keeps_hollow_tiles_and_the_last_visible_cell(app):
    app.new_project()
    pyxel.images[0].rectb(8, 0, 8, 8, 8)
    pyxel.tilemaps[0].pset(255, 255, (1, 0))
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = 4
    app.update([])
    overview = page.overview.body.children[0]
    click(app, overview, overview.width - 2, overview.height - 2)
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y = overview.screen_origin
    last = 255 // overview.divisor()
    assert overview.picture().pget(last, last) == 8
    assert frame.pget(x + 1 + last, y + 1 + last) == page.display.slots[8]


def test_flag_pen_and_panel_preview_the_same_selection_until_cancel(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 6, 6)
    page.view.selection = (1, 1, 2, 2)
    click(app, page.flags.buttons[4], 6, 6)
    assert page.flags.target.text == "SELECTED 2X2  VALUE 16"
    pointer(app, page.view, "down", 4, 4)
    assert page.preview_selection() is None and page.flags.buttons[4].latched
    assert page.flags.preview_value(0, 0) == 16
    assert not page.deselect_button.visible and not page.actions["copy"].enabled
    assert page.flags.target.text == "DRAG TO SET OR CLEAR"
    key(app, pyxel.KEY_ESCAPE)
    assert page.view.selection == (1, 1, 2, 2)
    assert page.deselect_button.visible and page.actions["copy"].enabled
    assert page.flags.target.text == "SELECTED 2X2  VALUE 16"


def test_single_pixel_updates_the_cached_overview_and_palette_on_undo(app):
    image = pyxel.Image(769, 513)
    pyxel.images[:] = [image]
    app._install_screens(build_screens(app))
    screen, palette = app.screens["image"], app.screens["palette"]
    app.update([])
    overview = screen.overview.body.children[0]
    size = overview.divisor()
    picture = overview.picture()
    last = (image.width - 1, image.height - 1)
    reduced = (last[0] // size, last[1] // size)
    view = screen.view
    view.center_on(*last)
    app.update([])
    view.tool = "pencil"
    palette.select(screen.color)
    assert palette.counts() == [0]
    click(app, view, last[0] * view.unit + 1, last[1] * view.unit + 1)
    assert image.pget(*last) == picture.pget(*reduced) == screen.color
    assert palette.counts() == [1]
    app.top_bar.undo.activate()
    assert image.pget(*last) == picture.pget(*reduced) == 0
    assert palette.counts() == [0]


def test_recent_stamps_belong_to_the_source_and_picking_keeps_the_tool(app):
    app.switch("tilemap")
    app.update([])
    screen = app.screens["tilemap"]
    screen.set_stamp((2, 7, 2, 2))
    stamp = screen.stamp
    screen.source_index.value = 2
    screen.source_index.dispatch("commit", 2)
    assert screen.recent == [(0, 0, 1, 1)]
    screen.set_stamp((3, 1, 1, 1))
    app.top_bar.undo.activate()
    assert screen.stamp == stamp == screen.bank_view.selection
    assert (3, 1, 1, 1) not in screen.recent
    screen.view.tool = "bucket"
    screen.resource.pset(1, 1, (5, 5))
    ox, oy = screen.view.screen_origin
    x, y = ox + screen.view.unit + 1, oy + screen.view.unit + 1
    for phase in ("down", "up"):
        app.update(
            [
                raw_event(
                    "pointer_" + phase,
                    x,
                    y,
                    pointer_id=("mouse", 1),
                    button=pyxel.MOUSE_BUTTON_RIGHT,
                )
            ]
        )
    assert screen.stamp == (5, 5, 1, 1) and screen.view.tool == "bucket"


def test_rotating_tile_coordinates_preserves_both_sixteen_bit_components(app):
    app.switch("tilemap")
    app.update([])
    screen = app.screens["tilemap"]
    tiles = [(0x100 + i, 0x800 + i) for i in range(6)]
    for i, tile in enumerate(tiles):
        screen.resource.pset(4 + i % 2, 4 + i // 2, tile)
    screen.view.selection = (4, 4, 2, 3)
    screen.actions["rotate"].activate()
    assert screen.view.selection == (4, 4, 3, 2)
    assert [screen.resource.pget(x, y) for y in (4, 5) for x in (4, 5, 6)] == [
        tiles[i] for i in (4, 2, 0, 5, 3, 1)
    ]
    app.top_bar.undo.activate()
    assert [screen.resource.pget(x, y) for y in (4, 5, 6) for x in (4, 5)] == tiles


def test_starting_a_new_project_while_previewing_a_saved_palette(app, tmp_path):
    app.switch("palette")
    app.update([])
    old = app.screens["palette"]
    old.set_rgb(0x010203)
    app._save_to(tmp_path / "old.pyxres", None)
    slider = old.fields["R"][1]
    pointer(app, slider, "down", slider.width - 1, 2, touch=True)
    assert pyxel.colors[ART + old.color] == 0xFF0203
    key(app, pyxel.KEY_N, control=True)
    assert old.rgb() == 0xFF0203  # New commits the drag before asking
    discard = next(
        w
        for w in app.changes_dialog.panel.footer.children
        if getattr(w, "text", None) == "DISCARD"
    )
    discard.activate()
    page = app.screens["palette"]
    assert app.project_name == "untitled.pyxres"
    assert (
        pyxel.colors[ART + old.color]
        == page.colors[old.color]
        == pyxel.DEFAULT_COLORS[old.color]
    )


def test_two_touches_preview_and_commit_each_palette_component(app):
    app.switch("palette")
    app.update([])
    page = app.screens["palette"]
    page.select(3)
    original = page.rgb()
    red, green = (page.fields[name][1] for name in "RG")
    for contact, slider in enumerate((red, green), start=1):
        pointer(app, slider, "down", slider.width - 1, 2, touch=True, contact=contact)
    preview = 0xFFFF00 | (original & 255)
    page.show_before(True)
    assert pyxel.colors[ART + 3] == original
    page.show_before(False)
    assert pyxel.colors[ART + 3] == preview
    pointer(app, red, "up", red.width - 1, 2, touch=True, contact=1)
    red_only = 0xFF0000 | (original & 0xFFFF)
    assert page.rgb() == red_only
    assert page.hex.value == pyxel.colors[ART + 3] == preview
    pointer(app, green, "up", green.width - 1, 2, touch=True, contact=2)
    assert page.rgb() == preview
    app.top_bar.undo.activate()
    assert page.rgb() == red_only


@pytest.mark.parametrize(("name", "value"), [("image", 13), ("tilemap", (4, 5))])
def test_paste_uses_the_latest_pointer_and_never_guesses_a_touch_target(
    app, name, value
):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    view = page.view
    page.resource.pset(0, 0, value)
    view.selection = (0, 0, 1, 1)
    key(app, pyxel.KEY_C, control=True)
    key(app, pyxel.KEY_V, control=True)
    assert "NO CHANGE AT 0,0" in app.status_text()
    view.selection = None
    pointer(app, view, "move", 35, 35)
    x, y = view.screen_origin
    app.update(
        [
            raw_event("pointer_move", x + 65, y + 65),
            raw_event("key_down", key=pyxel.KEY_V, control=True),
            raw_event("key_up", key=pyxel.KEY_V, control=True),
        ]
    )
    assert view.selection == (*view.unit_at(65, 65), 1, 1)
    assert page.resource.pget(*view.unit_at(35, 35)) == page.empty_cell

    view.selection = None
    pointer(app, view, "move", 97, 97)
    before = bytes(page.resource.data_ptr())
    click(app, page.actions["paste"], 5, 5, touch=True)
    assert view.tool == "select" and view.hover_unit is None
    assert "SELECT A DESTINATION" in app.status_text()
    assert bytes(page.resource.data_ptr()) == before
    click(app, view, 22, 6, touch=True)
    click(app, page.actions["paste"], 5, 5, touch=True)
    assert page.resource.pget(*view.unit_at(22, 6)) == value


@pytest.mark.parametrize(("name", "value"), [("image", 13), ("tilemap", (4, 5))])
def test_paste_follows_stationary_pointer_after_scroll(app, name, value):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    view = page.view
    page.resource.pset(0, 0, value)
    view.selection = (0, 0, 1, 1)
    page.edit_selection("copy")
    view.selection = None
    x, y = view.screen_origin
    x += 35
    y += 35
    app.update([raw_event("pointer_move", x, y)])
    old = view.hover_unit
    app.update([raw_event("wheel", x, y, dy=-5)])
    ox, oy = view.screen_origin
    expected = view.unit_at(x - ox, y - oy)
    assert old != expected
    page.edit_selection("paste")
    assert page.resource.pget(*expected) == value
    assert view.selection == (*expected, 1, 1)

    page.index.value = 1
    app.update([])
    key(app, pyxel.KEY_V, control=True)
    ox, oy = view.screen_origin
    assert view.selection == (*view.unit_at(x - ox, y - oy), 1, 1)


@pytest.mark.parametrize("kind, value", [("image", 7), ("tilemap", (7, 4))])
def test_bank_keys_keep_the_range_clipboard_and_transfer_the_tileset(
    app, tmp_path, kind, value
):
    app.new_project()
    app.switch(kind)
    page = app.screens[kind]
    if kind == "tilemap":
        page.resource.imgsrc = 2
        page.set_stamp((2, 4, 3, 2))
        key(app, pyxel.KEY_RIGHT, shift=True)
        assert page.stamp == (3, 4, 3, 2)
    app.update([])
    view = page.view.view
    view.scroll_to(0, 0)
    key(app, pyxel.KEY_RIGHT)
    assert view.scroll_x == 8 * page.view.zoom
    page.resource.pset(25, 25, value)
    page.view.selection = (25, 25, 1, 1)
    key(app, pyxel.KEY_C, control=True)
    key(app, pyxel.KEY_X, control=True, shift=True)
    assert page.resource.pget(25, 25) == page.empty_cell
    page.index.value = 1
    page.view.selection = (0, 0, 1, 1)
    key(app, pyxel.KEY_V, control=True, shift=True)
    assert page.resource.pget(25, 25) == value
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(25, 25) == page.empty_cell
    if kind == "tilemap":
        assert page.resource.imgsrc == 0
    key(app, pyxel.KEY_Z, control=True, shift=True)
    page.view.selection = (0, 0, 1, 1)
    key(app, pyxel.KEY_V, control=True)
    assert page.resource.pget(0, 0) == value
    path = tmp_path / "copy.pyxres"
    app._save_to(path, None)
    app.open_project(path)
    saved = (pyxel.images if kind == "image" else pyxel.tilemaps)[1]
    assert saved.pget(25, 25) == value
    if kind == "tilemap":
        assert saved.imgsrc == 2


@pytest.mark.parametrize("action", ["cut", "delete", "fliph", "rotate", "bank"])
def test_hidden_cell_flags_stay_at_their_coordinates(app, action):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 6, 6)
    click(app, page.view, 4, 4)
    click(app, page.flag_button, 6, 6)
    page.resource.pset(0, 0, (3, 2))
    page.view.selection = (0, 0, 2, 2)
    if action == "bank":
        page.edit_bank("cut")
    else:
        page.edit_selection(action)
    assert page.resource.pget(0, 0) == (0, 0)
    assert page.flags.value_at(0, 0) == 1
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(0, 0) == (3, 2)
    assert page.flags.value_at(0, 0) == 1


@pytest.mark.parametrize("name", ["image", "tilemap"])
@pytest.mark.parametrize("touch,copy", [(False, False), (True, False), (False, True)])
def test_drag_selection_previews_overlap_then_commits_one_edit(
    app, name, touch, copy, tmp_path
):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    view = page.view
    unit = view.unit

    def value(n):
        return n if name == "image" else (n, n)

    for i in range(4):
        page.resource.pset(i + 1, 1, value(i + 1))

    def row(resource):
        return [resource.pget(i, 1) for i in range(1, 5)]

    def point(kind, x):
        pointer(app, view, kind, x * unit + 2, unit + 2, touch=touch, shift=copy)

    key(app, pyxel.KEY_S)
    point("down", 1)
    point("up", 3)
    key(app, pyxel.KEY_C, control=True)
    original = (1, 1, 3, 1)
    moved = (2, 1, 3, 1)
    before = list(map(value, [1, 2, 3, 4]))
    after = list(map(value, [int(copy), 1, 2, 3]))
    assert view.selection == original
    for cancel in (True, False):
        point("down", 2)
        point("move", 5)
        point("move", 3)
        assert row(page.resource) == before and not app.dirty
        assert row(page.picture) == after and view.selection == moved
        assert page.picture.pget(6, 1) == value(0)
        if cancel:
            key(app, pyxel.KEY_ESCAPE)
            point("up", 3)
            assert row(page.picture) == before and view.selection == original
            assert not page.can_undo and not app.dirty
        else:
            point("up", 3)
    assert row(page.resource) == after and view.selection == moved
    key(app, pyxel.KEY_Z, control=True)
    assert row(page.resource) == before and view.selection == original
    assert not page.can_undo and not app.dirty
    key(app, pyxel.KEY_Y, control=True)
    assert row(page.resource) == after and view.selection == moved
    view.selection = (5, 1, 1, 1)
    key(app, pyxel.KEY_V, control=True)
    assert [page.resource.pget(i, 1) for i in range(5, 8)] == before[:3]
    path = tmp_path / "moved.pyxres"
    app._save_to(path, None)
    app.open_project(path)
    assert row(app.screens[name].resource) == after


@pytest.mark.parametrize("visible", [False, True])
def test_drag_map_moves_only_visible_cell_flags(app, visible):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(1, 0, (2, 3))
    view = page.view
    flags = page.flags
    data = pyxel.Image(4, 1)
    data.set(0, 0, ["0148"])
    flags.write((0, 0, 4, 1), data)
    if visible:
        click(app, page.flag_button, 5, 5)
    key(app, pyxel.KEY_S)
    view.selection = (1, 0, 2, 1)
    pointer(app, view, "down", view.unit + 3, 3)
    pointer(app, view, "move", view.unit * 2 + 3, 3)
    expected = [0, 0, 1, 4] if visible else [0, 1, 4, 8]
    assert [flags.preview_value(x, 0) for x in range(4)] == expected
    assert [flags.value_at(x, 0) for x in range(4)] == [0, 1, 4, 8]
    pointer(app, view, "up", view.unit * 2 + 3, 3)
    assert (
        flags.preview is None and [flags.value_at(x, 0) for x in range(4)] == expected
    )
    assert page.resource.pget(2, 0) == (2, 3)
    key(app, pyxel.KEY_Z, control=True)
    assert [flags.value_at(x, 0) for x in range(4)] == [0, 1, 4, 8]
    assert page.resource.pget(1, 0) == (2, 3) and not app.dirty
    key(app, pyxel.KEY_Y, control=True)
    assert [flags.value_at(x, 0) for x in range(4)] == expected


def test_selecting_from_empty_space_never_erases_pixels(app):
    app.new_project()
    image = app.screens["image"]
    image.resource.pset(3, 0, 7)
    key(app, pyxel.KEY_S)
    view = image.view
    view.selection = (0, 0, 2, 1)
    pointer(app, view, "down", 1, 1)
    pointer(app, view, "up", 3 * view.unit + 1, 1)
    assert view.selection == (0, 0, 4, 1)
    assert image.resource.pget(3, 0) == 7 and not app.dirty
    pointer(app, view, "down", 3 * view.unit + 1, 1)
    pointer(app, view, "up", 1, 1)
    assert view.selection == (0, 0, 4, 1)
    assert image.resource.pget(3, 0) == 7 and not app.dirty


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_move_resists_jitter_and_cancel_returns_to_the_original_view(app, name):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    view = page.view
    unit = view.unit
    key(app, pyxel.KEY_S)
    page.resource.pset(1, 1, 8 if name == "image" else (8, 0))
    before = bytes(page.resource.data_ptr())
    view.selection = (1, 1, 2, 2)
    pointer(app, view, "down", unit * 2 - 1, unit + 1)
    pointer(app, view, "up", unit * 2, unit + 1)
    assert not app.dirty and view.selection == (1, 1, 1, 1)
    view.selection = (1, 1, 2, 2)
    pointer(app, view, "down", unit + 1, unit + 1, shift=True)
    pointer(app, view, "move", view.view.view_width + 50, unit + 1)
    for _ in range(36):
        app.update([])
    assert view.view.scroll_x > 0 and "COPY 2X2 TO" in app.status_text()
    key(app, pyxel.KEY_ESCAPE)
    assert view.selection == (1, 1, 2, 2) and view.view.scroll_x == 0
    assert not app.dirty and bytes(page.resource.data_ptr()) == before


def test_moving_only_flags_preserves_art_at_the_destination(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.resource.pset(3, 0, (5, 6))
    app.update([])
    click(app, page.flag_button, 5, 5)
    data = pyxel.Image(2, 1)
    data.pset(0, 0, 128)
    page.flags.write((0, 0, 2, 1), data)
    key(app, pyxel.KEY_S)
    page.view.selection = (0, 0, 2, 1)
    pointer(app, page.view, "down", 3, 3)
    pointer(app, page.view, "move", 3 * page.view.unit + 3, 3)
    assert page.picture.pget(3, 0) == (5, 6)
    pointer(app, page.view, "up", 3 * page.view.unit + 3, 3)
    assert page.flags.value_at(3, 0) == 128 and page.flags.value_at(0, 0) == 0
    assert not app.dirty and page.resource.pget(3, 0) == (5, 6)
    key(app, pyxel.KEY_Z, control=True)
    assert page.flags.value_at(0, 0) == 128 and not app.dirty


@pytest.mark.parametrize("name", ["image", "tilemap"])
@pytest.mark.parametrize("tool", ["bucket", "pencil", "rect"])
def test_stroke_inside_selection_stays_inside_from_preview_to_redo(app, name, tool):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    view = page.view
    if name == "tilemap":
        page.set_stamp((4, 5, 1, 1))
    value = page.color if name == "image" else (4, 5)
    view.selection = (3, 2, 3, 3)
    view.tool = tool
    unit = view.unit
    x, y = 3 * unit + 1, 2 * unit + 1
    pointer(app, view, "down", x, y, touch=True)
    end_x, end_y = x + unit * 5, y + unit * 5
    pointer(app, view, "move", end_x, end_y, touch=True)
    if tool == "bucket":
        # A fill is a tap. Sliding away cancels it, keeping the clip.
        pointer(app, view, "up", end_x, end_y, touch=True)
        assert not app.dirty and view.selection == (3, 2, 3, 3)
        pointer(app, view, "down", x, y, touch=True)
        end_x, end_y = x, y
    assert page.picture.pget(5, 4) == value
    assert page.picture.pget(6, 5) == page.empty_cell
    assert page.resource.pget(3, 2) == page.empty_cell
    preview = bytes(page.picture.data_ptr())
    pointer(app, view, "up", end_x, end_y, touch=True)
    assert bytes(page.resource.data_ptr()) == preview
    assert view.selection == (3, 2, 3, 3)
    page.undo()
    assert not any(bytes(page.resource.data_ptr()))
    page.redo()
    assert bytes(page.resource.data_ptr()) == preview
    if tool == "bucket":
        click(app, view, x - 2, y)
        assert view.selection == (3, 2, 3, 3)
        assert bytes(page.resource.data_ptr()) == preview
        assert "DESELECT" in app.status_text()
        page.deselect()
    click(app, view, x + unit * 4, y + unit * 4)
    assert page.resource.pget(7, 6) == value and view.selection is None


@pytest.mark.parametrize("name", ["image", "tilemap"])
@pytest.mark.parametrize("touch", [False, True])
def test_replace_can_select_then_change_disconnected_matches(app, name, touch):
    app.new_project()
    app.switch(name)
    app.update([])
    page = app.screens[name]
    view = page.view
    if name == "tilemap":
        page.set_stamp((4, 5, 1, 1))
    value = page.color if name == "image" else (4, 5)
    sample = 3 if name == "image" else (1, 2)
    for x in (1, 3, 5):
        page.resource.pset(x, 1, sample)
    before = bytes(page.resource.data_ptr())
    view.tool = "replace"
    unit = view.unit
    x, y = unit + 1, unit + 1
    click(app, view, x, y, touch=touch)
    assert view.selection is None and "DRAG" in app.status_text()
    pointer(app, view, "down", 4 * unit, 2 * unit, touch=touch)
    pointer(app, view, "up", x, y, touch=touch)
    assert view.selection == (1, 1, 4, 2) and view.tool == "replace"
    click(app, view, 5 * unit, y, touch=touch)
    assert bytes(page.resource.data_ptr()) == before
    pointer(app, view, "down", x, y, touch=touch)
    assert page.picture.pget(3, 1) == value
    pointer(app, view, "up", 5 * unit, y, touch=touch)
    assert bytes(page.picture.data_ptr()) == before
    click(app, view, x, y, touch=touch)
    assert [page.resource.pget(i, 1) for i in range(1, 6)] == [
        value,
        page.empty_cell,
        value,
        page.empty_cell,
        sample,
    ]
    page.undo()
    assert bytes(page.resource.data_ptr()) == before
    assert view.selection == (1, 1, 4, 2)


def test_replace_ignores_touch_jitter_and_cancels_an_unconfirmed_preview(app):
    app.new_project()
    app.update([])
    page = app.screens["image"]
    view = page.view
    view.tool = "replace"
    pointer(app, view, "down", 31, 32, touch=True)
    pointer(app, view, "up", 32, 32, touch=True)
    assert view.selection is None
    view.selection = (0, 0, 8, 8)
    pointer(app, view, "down", 4, 4)
    assert page.picture.pget(7, 7) == page.color
    view.tool = "pencil"
    pointer(app, view, "up", 4, 4)
    assert not any(bytes(page.picture.data_ptr())) and not app.dirty


def test_tile_fill_with_flags_respects_the_selection_and_existing_cells(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 5, 5)
    click(app, page.flags.buttons[3], 5, 5)
    page.set_stamp((2, 3, 2, 1))
    page.view.tool = "bucket"
    page.resource.pset(4, 2, (9, 9))
    page.view.selection = (3, 2, 3, 2)
    click(app, page.view, 49, 33)
    assert page.resource.pget(4, 2) == (9, 9)
    assert page.resource.pget(4, 3) == (3, 3)
    assert page.resource.pget(5, 3) == (2, 3)
    assert sum(bytes(page.flags.layer.data_ptr())) == 5 * 8
    assert page.flags.value_at(4, 2) == 0
    assert page.resource.pget(6, 2) == (0, 0)
    page.undo()
    assert page.flags.layer is None and page.resource.pget(4, 2) == (9, 9)


def test_filling_a_small_sprite_keeps_use_tile_and_its_position(app):
    app.new_project()
    app.update([])
    image = app.screens["image"]
    image.resource.rectb(9, 1, 6, 6, 7)
    image.view.tool = "bucket"
    click(app, image.view, 11 * 8, 3 * 8)
    for action in (image.undo, image.redo):
        assert image.use_tile.enabled and image.stamp() == (1, 0, 1, 1)
        action()
        app.update([])
    pointer(app, image.use_tile, "down", 5, 5, touch=True)
    assert image.preview_stamp() == (8, 0, 8, 8)
    pointer(app, image.use_tile, "up", 5, 5, touch=True)
    assert app.screens["tilemap"].stamp == (1, 0, 1, 1)


def test_picked_tile_opens_its_own_source_ready_for_pixel_edits(app):
    app.new_project()
    image, page = app.screens["image"], app.screens["tilemap"]
    image.view.tool = "select"
    image.resource.rect(16, 0, 8, 8, 7)
    app.switch("tilemap")
    app.update([])
    page.resource.pset(0, 0, (1, 0))
    page.resource.pset(1, 0, (2, 0))
    page.view.selection = (0, 0, 1, 1)
    page.view.tool = "pick"
    click(app, page.view, 17, 3, touch=True)
    assert page.stamp == (2, 0, 1, 1) and page.view.selection == (0, 0, 1, 1)
    click(app, page.source, 5, 5, touch=True)
    assert image.view.selection == (16, 0, 8, 8)
    pointer(app, image.view, "down", 129, 1, touch=True)
    pointer(app, image.view, "up", 145, 1, touch=True)
    assert [image.resource.pget(i, 0) for i in range(16, 20)] == [image.color] * 3 + [7]
    assert image.resource.pget(24, 0) == 0


@pytest.mark.parametrize("source", ["pick", "bank", "tray"])
@pytest.mark.parametrize("tool", ["bucket", "replace"])
@pytest.mark.parametrize("flags", [False, True])
def test_changing_the_stamp_keeps_the_fill_boundary(app, source, tool, flags):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    if flags:
        click(app, page.flag_button, 5, 5)
    page.resource.pset(0, 0, (1, 0))
    page.set_stamp((1, 0, 1, 1))
    page.view.selection = (4, 5, 3, 3)
    page.view.tool = tool
    if source == "pick":
        page.view.dispatch("pick", 0, 0)
    elif source == "bank":
        click(app, page.bank_view, 10, 3)
    else:
        click(app, page.tray, 6, 6)
    assert page.stamp == (1, 0, 1, 1) and page.view.tool == tool
    click(app, page.view, 81, 97)
    assert page.resource.pget(4, 5) == page.resource.pget(6, 7) == (1, 0)
    assert page.resource.pget(7, 7) == (0, 0)
    assert page.view.selection == (4, 5, 3, 3)


def test_selecting_a_stamp_before_fill_keeps_the_boundary_and_flag_filter(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    app.update([])
    click(app, page.flag_button, 5, 5)
    click(app, page.flags.buttons[2], 5, 5)
    page.flags.filter.value = None
    key(app, pyxel.KEY_S)
    click(app, page.view, 2, 2)
    key(app, pyxel.KEY_ESCAPE)
    assert page.flags.filter.value is None

    page.view.selection = (4, 5, 3, 3)
    click(app, page.bank_view, 10, 3)
    key(app, pyxel.KEY_B)
    click(app, page.view, 81, 97)
    assert page.resource.pget(6, 7) == (1, 0) and page.flags.value_at(6, 7) == 4
    assert page.resource.pget(7, 7) == (0, 0) and page.flags.value_at(7, 7) == 0


def test_pasting_a_whole_bank_of_flags_never_clears_the_art(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    app.update([])
    click(app, page.flag_button, 5, 5)
    click(app, page.flags.buttons[2], 5, 5)
    click(app, page.view, 2, 2)
    page.edit_bank("cut")
    click(app, page.flag_button, 5, 5)
    page.index.value = 1
    page.resource.pset(0, 0, (3, 4))
    page.edit_bank("paste")
    assert "SHOW CELL FLAGS" in app.status_text()
    click(app, page.flag_button, 5, 5)
    page.edit_bank("paste")
    assert page.flags.value_at(0, 0) == 4 and not app.dirty
    assert page.resource.pget(0, 0) == (3, 4)
    page.undo()
    assert page.flags.value_at(0, 0) == 0 and page.resource.pget(0, 0) == (3, 4)


def test_use_tiles_previews_the_whole_stamp_without_changing_the_selection(app):
    app.new_project()
    app.update([])
    image = app.screens["image"]
    image.view.selection = (7, 9, 10, 7)
    app.update([])
    pointer(app, image.use_tile, "down", 5, 5, touch=True)
    frame = pyxel.Image(app.width, app.height)
    app.draw(frame)
    x, y = image.view.screen_origin
    unit = image.view.unit
    assert {frame.pget(x + i, y + 8 * unit) for i in range(24 * unit)} == {
        app.theme.face,
        app.theme.ink,
    }
    pointer(app, image.use_tile, "up", 5, 5, touch=True)
    assert image.view.selection == (7, 9, 10, 7)
    assert app.screens["tilemap"].stamp == (0, 1, 3, 1)
    assert not app.dirty


@pytest.mark.parametrize("cancel", ["escape", "pointer"])
def test_cancelled_map_selection_restores_the_chosen_source(app, cancel):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(2, 3, (1, 0))
    page.view.tool = "select"
    click(app, page.view, 34, 50)
    click(app, page.bank_view, 18, 2)
    page.view.tool = "select"
    assert page.source_stamp() == (1, 0, 1, 1)
    pointer(app, page.view, "down", 97, 81)
    pointer(app, page.view, "move", 145, 81)
    if cancel == "escape":
        key(app, pyxel.KEY_ESCAPE)
        pointer(app, page.view, "up", 145, 81)
    else:
        pointer(app, page.view, "cancel", 145, 81)
    assert page.view.selection == (2, 3, 1, 1)
    assert page.source_stamp() == (1, 0, 1, 1)
    page.view.tool = "pencil"
    assert page.tray.selected is not None
    click(app, page.source, 6, 5)
    image = app.screens["image"]
    assert image.view.selection == (16, 0, 8, 8)
    app.go_back()
    page.view.tool = "select"
    click(app, page.view, 34, 50)
    click(app, page.source, 6, 5)
    assert image.view.selection == (8, 0, 8, 8)


@pytest.mark.parametrize("name, value", [("image", 6), ("tilemap", (8, 4))])
def test_rotation_checks_occupied_neighbors_and_cancel_keeps_history(app, name, value):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    page.resource.pset(0, 1, value)
    page.view.selection = (0, 0, 2, 1)
    for accept in (False, True):
        page.edit_selection("rotate")
        dialog = app._state().modal
        assert dialog and not page.can_undo
        assert page.resource.pget(0, 1) == value
        if not accept:
            dialog.dismiss()
            assert not app.dirty and page.view.selection == (0, 0, 2, 1)
    dialog.accept()
    assert page.resource.pget(0, 1) == page.empty_cell
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(0, 1) == value
    page.resource.pset(1, 0, value)
    page.edit_selection("rotate")
    assert app._state().modal
    app._state().modal.dismiss()
    page.resource.pset(0, 1, page.empty_cell)
    page.edit_selection("rotate")
    assert not app._state().modal and page.view.selection == (0, 0, 1, 2)


def test_rotating_across_a_flagged_empty_cell_requires_confirmation(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.flag_button.activate()
    page.view.selection = (1, 0, 1, 1)
    page.flags.buttons[3].activate()
    page.view.selection = (0, 0, 1, 2)
    page.edit_selection("rotate")
    assert page.flags.value_at(1, 0) == 8
    app._state().modal.accept()
    assert not app.dirty and page.flags.value_at(1, 0) == 0
    assert "FLAGS CLEARED IN 1 CELL" in app.status_text()
    key(app, pyxel.KEY_Z, control=True)
    assert page.flags.value_at(1, 0) == 8


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_wheel_zoom_keeps_the_unit_under_the_pointer(app, name):
    app.switch(name)
    app.update([])
    canvas = app.screens[name].view
    view, unit = canvas.view, canvas.unit
    view.scroll_to(25 * unit, 37 * unit)
    x, y = view.viewport.screen_origin
    for dy, scale in [(1, 2), (-1, 1)]:
        app.update([raw_event("wheel", x + 123, y + 109, dy=dy, control=True)])
        assert canvas.unit == unit * scale
        assert canvas.unit_at(view.scroll_x + 123, view.scroll_y + 109) == (
            25 + 123 // unit,
            37 + 109 // unit,
        )


def test_touch_line_double_tap_tile_and_replace_disconnected_pixels(app):
    app.new_project()
    page = app.screens["image"]
    view = page.view
    key(app, pyxel.KEY_L)
    pointer(app, view, "down", 4, 4, touch=True)
    pointer(app, view, "move", 4, 44, touch=True)
    pointer(app, view, "up", 68, 4, touch=True)
    assert page.resource.pget(0, 5) == 0 and page.resource.pget(4, 0) == page.color
    page.resource.pset(2, 2, page.color)
    key(app, pyxel.KEY_S)
    for _ in range(2):
        click(app, view, 20, 20, touch=True)
    assert view.selection == (0, 0, 8, 8)
    before = page.color
    page.color = 12
    key(app, pyxel.KEY_B, shift=True)
    click(app, view, 20, 20, touch=True)
    assert [page.resource.pget(x, y) for x, y in [(2, 2), (7, 0), (8, 0)]] == [
        12,
        12,
        before,
    ]
    key(app, pyxel.KEY_Z, control=True)
    assert page.resource.pget(2, 2) == page.resource.pget(7, 0) == before


@pytest.mark.parametrize("touch", [False, True])
def test_dragging_picker_samples_once_then_hold_moves_single_tile(app, touch):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    screen = app.screens["tilemap"]
    screen.resource.pset(0, 0, (2, 3))
    view, group = screen.view, screen.tool_group
    index = next(i for i, t in enumerate(group.tools) if t[0] == "pick")
    pointer(app, group, "down", 5, index * group.cell_height + 5, touch=touch)
    for kind in ("move", "up"):
        pointer(app, view, kind, 5, 5, touch=touch)
    assert view.tool == "pencil" and screen.stamp == (2, 3, 1, 1)
    key(app, pyxel.KEY_S)
    click(app, view, 5, 5, touch=touch)
    pointer(app, view, "down", 5, 5, touch=touch)
    for _ in range(app.theme.hold_frames):
        app.update([])
    pointer(app, view, "up", 21, 5, touch=touch)
    assert view.selection == (1, 0, 1, 1)
    assert screen.resource.pget(0, 0) == (0, 0) and screen.resource.pget(1, 0) == (2, 3)


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_dragged_picker_shows_the_sample_instead_of_the_previous_brush(app, name):
    app.new_project()
    app.switch(name)
    page = app.screens[name]
    view = page.view
    group = next(w for w in descendants(page) if isinstance(w, ToolGroup))
    view.tool = "pencil"
    view.grid = False
    if name == "image":
        page.color = 8
        page.resource.pset(0, 0, 11)
    else:
        page.bank().rect(8, 0, 8, 8, 11)
        page.resource.pset(0, 0, (1, 0))
    app.update([])
    index = next(i for i, tool in enumerate(group.tools) if tool[0] == "pick")
    pointer(app, group, "down", 5, index * group.cell_height + 5)
    pointer(app, view, "move", 4, 4)
    app.draw()
    x, y = view.screen_origin
    assert pyxel.screen.pget(x + 4, y + 4) == ART + 11
    assert app._state().pointer_shape() == "pick"
    pointer(app, view, "up", 4, 4)
    assert view.tool == "pencil"
    assert app._state().pointer_shape() == "pencil"
    assert page.brush == (11 if name == "image" else (1, 0, 1, 1))
    pointer(app, view, "down", 4, 4)
    pointer(app, app, "move", app.width - 1, app.height - 1)
    assert app._state().pointer_shape() == "arrow"
    pointer(app, view, "up", 4, 4)
    if name == "tilemap":
        click(app, page.flag_button, 5, 5)
        click(app, view, 4, 4)
        pointer(app, group, "down", 5, index * group.cell_height + 5)
        pointer(app, view, "move", 4, 4)
        assert not page.next_flags.visible and page.flags.target.text == "PICK VALUE 1"
        pointer(app, view, "up", 4, 4)
        assert page.flags.value_at(0, 0) == 1 and page.next_flags.visible


def test_picker_keeps_its_tube_and_bulb_on_every_standard_color(app):
    app.new_project()
    page = app.screens["image"]
    view = page.view
    view.grid = False
    view.tool = "pick"
    view.zoom = 8
    app.update([])
    view.view.scroll_to(0, 0)
    pointer(app, view, "move", 8, 8)
    ox, oy = view.screen_origin
    x, y = ox + 8, oy + 8
    for color in range(16):
        page.resource.cls(color)
        app.draw()
        assert pyxel.screen.pget(x, y) == ART + color
        assert pyxel.screen.pget(x + 5, y + 5) == app.theme.face
        assert pyxel.screen.pget(x + 10, y + 10) == app.theme.selection
        click(app, view, 8, 8)
        assert page.color == color
    pointer(app, view, "move", 8, 8)
    app.update([raw_event("mouse_leave")])
    app.draw()
    assert pyxel.screen.pget(x + 5, y + 5) == ART + 15


def test_flag_selection_and_menu_keep_the_pen_and_history_visible(app):
    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    app.update([])
    click(app, page.flag_button, 5, 5)
    flags = page.flags
    click(app, flags.buttons[4], 5, 5)
    page.view.selection = (0, 0, 1, 1)
    click(app, flags.buttons[1], 5, 5)
    assert flags.filter.value == flags.pen == 1
    click(app, flags.filter, 5, 5)
    click(app, flags.filter.menu.items[2], 5, 5)
    click(app, page.view, 18, 5)
    assert flags.value_at(1, 0) == 2
    click(app, page.flag_button, 5, 5)
    assert not flags.visible
    key(app, pyxel.KEY_Z, control=True)
    assert flags.visible and flags.value_at(1, 0) == 0
    key(app, pyxel.KEY_Y, control=True)
    assert flags.visible and flags.value_at(1, 0) == 2
    page.view.selection = None
    click(app, flags.buttons[6], 5, 5)
    key(app, pyxel.KEY_Z, control=True)
    key(app, pyxel.KEY_Y, control=True)
    assert flags.value_at(1, 0) == 2 and flags.mask & 2 and flags.pen == 6
    assert not app.dirty


def test_switching_from_selection_to_flag_pen_uses_the_displayed_number(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    click(app, page.flag_button, 5, 5)
    click(app, page.flags.buttons[4], 5, 5)
    key(app, pyxel.KEY_S)
    click(app, page.view, 5, 5)
    click(app, page.flags.buttons[1], 5, 5)
    group = page.tool_group
    click(app, group, 5, (group.count - 1) * group.cell_height + 5)
    assert page.view.tool == "flag"
    assert page.flags.pen == page.flags.filter.value == 1
    click(app, page.view, 18, 5)
    assert page.flags.value_at(1, 0) == 2


@pytest.mark.parametrize("unit", [1, 2, 4, 8, 16, 32])
def test_flag_under_the_actual_cursor_remains_visible_across_the_cell(app, unit):
    from pyxel.builder.ui.icons import draw_cursor

    app.new_project()
    app.switch("tilemap")
    page = app.screens["tilemap"]
    page.view.zoom = unit / 8
    app.update([])
    click(app, page.flag_button, 5, 5)
    page.view.view.scroll_to(0, 0)
    page.bank().cls(10)
    patch = pyxel.Image(1, 1)
    patch.cls(1)
    page.flags.write((2, 2, 1, 1), patch)
    screen = pyxel.Image(app.width, app.height)
    tile = pyxel.Image(unit, unit)
    for tool in ("flag", "hand", "select", "pick", "bucket"):
        page.view.tool = tool
        pointer(app, page.view, "move", 2 * unit, 2 * unit)
        app.draw(screen)
        shape = app._state().pointer_shape()
        x, y = page.view.screen_origin
        color = page.flags.buttons[0].color
        tile.blt(0, 0, screen, x + 2 * unit, y + 2 * unit, unit, unit)
        mark = bytes(tile.data_ptr()).count(color)
        assert mark
        for dy in range(unit):
            for dx in range(unit):
                tile.blt(0, 0, screen, x + 2 * unit, y + 2 * unit, unit, unit)
                draw_cursor(tile, shape, dx, dy)
                assert 3 * bytes(tile.data_ptr()).count(color) >= mark


@pytest.mark.parametrize("touch", [False, True])
def test_fill_needs_a_release_on_the_seed_even_when_saving(app, tmp_path, touch):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.set_stamp((2, 3, 1, 1))
    page.view.tool = "bucket"
    path = tmp_path / "map.pyxres"
    app._save_to(path, None)
    for action in ("save", "move", "release"):
        pointer(app, page.view, "down", 4, 4, touch=touch)
        assert page.picture.pget(200, 200) == (2, 3)
        assert page.resource.pget(200, 200) == (0, 0)
        if action == "save":
            key(app, pyxel.KEY_S, control=True)
        if action == "move":
            pointer(app, page.view, "move", 60, 8, touch=touch)
        pointer(app, page.view, "up", 4, 4, touch=touch)
        assert app.dirty == (action == "release")
        assert page.picture.pget(200, 200) == ((2, 3) if app.dirty else (0, 0))
    page.undo()
    app.open_project(path)
    assert pyxel.tilemaps[0].pget(200, 200) == (0, 0)


def test_blank_stamp_shows_where_to_draw_it_until_the_source_changes(app):
    app.new_project()
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.choose_stamp((1, 0, 1, 1))
    assert "DRAW IT IN IMAGE 0" in page.status()
    page.open_source()
    app.update([])
    image = app.screens["image"]
    click(app, image.view, 8 * image.view.unit + 1, 1)
    app.go_back()
    app.update([raw_event("pointer_move", 0, 0)])
    assert pyxel.images[0].pget(8, 0) and "BLANK" not in page.status()
    app.step_history(False)
    assert "BLANK" in page.status()


def test_new_tile_skips_background_art_and_blanks_used_in_other_maps(app):
    app.new_project()
    pyxel.images[0].pset(15, 7, 9)
    pyxel.tilemaps[1].pset(1, 2, (2, 0))
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    image = app.screens["image"]
    click(app, page.new_tile_button, 5, 5, touch=True)
    assert app.current == "image" and image.view.selection == (24, 0, 8, 8)
    assert not app.dirty
    click(app, image.view, 24 * image.view.unit + 1, 1, touch=True)
    click(app, image.use_tile, 5, 5, touch=True)
    assert app.current == "tilemap"
    click(app, page.view, 3, 3, touch=True)
    assert page.resource.pget(0, 0) == (3, 0)
    assert page.resource.pget(1, 0) == (0, 0)
    assert pyxel.images[0].pget(24, 0) == image.color


def test_select_last_drawn_tile_without_tracing_its_edges(app):
    app.new_project()
    image = app.screens["image"]
    app.switch("image")
    app.update([])
    click(app, image.view, 9 * image.view.unit, 4)
    assert image.select_tile.visible
    click(app, image.select_tile, 4, 4)
    assert image.view.selection == (8, 0, 8, 8)
    assert image.deselect_button.visible and not image.select_tile.visible
