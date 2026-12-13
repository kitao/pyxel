import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.app import App
from pyxel.builder.screens import build_screens
from pyxel.builder.ui import Link, ScrollView, raw_event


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
    assert target.pget(ox + u + 1, oy + u + 1) == sample.ART + 12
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


def test_source_jump_reveals_the_selected_map_cell_in_its_image(app):
    app.switch("tilemap")
    app.update([])
    page = app.screens["tilemap"]
    page.resource.pset(2, 3, (28, 30))
    page.view.selection = (2, 3, 1, 1)
    page.open_source()
    app.update([])
    image = app.screens["image"].view
    assert image.selection == (224, 240, 8, 8)
    view = image.view
    for start, size, scroll, shown in [
        (224, 8, view.scroll_x, view.view_width),
        (240, 8, view.scroll_y, view.view_height),
    ]:
        assert (
            scroll <= start * image.unit < (start + size) * image.unit <= scroll + shown
        )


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
    assert frame.pget(x + w // 2, y + h // 2) == sample.ART + page.color
    app.top_bar.undo.activate()
    app.draw(frame)
    assert page.resource.pget(0, 0) == 0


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
    assert (
        field.value == 255 and page.hex.value == pyxel.colors[sample.ART + 4] == preview
    )
    assert page.rgb() == original and not app.dirty
    app.update([raw_event("cancel")])
    assert page.hex.value == pyxel.colors[sample.ART + 4] == original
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
    assert pyxel.colors[sample.ART + old.color] == 0xFF0203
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
        pyxel.colors[sample.ART + old.color]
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
    assert pyxel.colors[sample.ART + 3] == original
    page.show_before(False)
    assert pyxel.colors[sample.ART + 3] == preview
    pointer(app, red, "up", red.width - 1, 2, touch=True, contact=1)
    red_only = 0xFF0000 | (original & 0xFFFF)
    assert page.rgb() == red_only
    assert page.hex.value == pyxel.colors[sample.ART + 3] == preview
    pointer(app, green, "up", green.width - 1, 2, touch=True, contact=2)
    assert page.rgb() == preview
    app.top_bar.undo.activate()
    assert page.rgb() == red_only
