from types import SimpleNamespace

import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.colors import ART
from pyxel.builder.parts.audio import METERS, Ruler, numbered_bars
from pyxel.builder.parts.icons import CURSORS, ICONS
from pyxel.builder.screens import build_screens
from pyxel.builder.screens.arrangement import ArrangementDialog
from pyxel.builder.screens.common import THEME
from pyxel.builder.ui import ScrollBar, ToggleButton, Widget, raw_event
from pyxel.builder.ui.drawing import Painter, ink_box

LEFT, RIGHT = pyxel.MOUSE_BUTTON_LEFT, pyxel.MOUSE_BUTTON_RIGHT


@pytest.fixture(scope="module", autouse=True)
def sample_data(tmp_path_factory):
    saved = str(tmp_path_factory.mktemp("builder") / "before.pyxres")
    pyxel.save(saved)
    colors = list(pyxel.colors)
    sample.load()
    yield
    pyxel.load(saved)
    pyxel.colors[:] = colors
    sample.SUMMARIES.clear()


def make_tree():
    root = Widget(width=480, height=360, theme=THEME)
    app = SimpleNamespace(
        screens={},
        messages=[],
        jumps=[],
        project_name=sample.PROJECT,
    )
    app.jump = lambda name, label: app.jumps.append(name)
    app.go_back_from_import = lambda **kw: None
    for name, screen in build_screens(app, demo=True).items():
        screen.width, screen.height = 472, 315
        app.screens[name] = root.add_child(screen)
    return root, app


def show(app, name):
    for key, screen in app.screens.items():
        screen.visible = key == name
    return app.screens[name]


def walk(widget):
    yield widget
    for child in widget.children:
        yield from walk(child)


def with_hint(widget, hint):
    return next(w for w in walk(widget) if getattr(w, "hint", "") == hint)


def mouse(kind, x, y, button=LEFT):
    return raw_event(
        "pointer_" + kind, x, y, pointer_id=("mouse",), device="mouse", button=button
    )


def click(x, y, button=LEFT):
    return [mouse("down", x, y, button), mouse("up", x, y, button)]


# Every screen


def test_matching_tool_outlines_follow_the_same_pixel_steps():
    for name in ("pencil", "pick"):
        # The button points down-left, the cursor up-left.
        for rows in (ICONS[name][::-1], CURSORS[name]):
            assert all(len(line) == len(rows) for line in rows)
            assert rows == ["".join(column) for column in zip(*rows)]
    assert ICONS["fliph"] == ["".join(column) for column in zip(*ICONS["flipv"])]
    assert ICONS["down"] == ICONS["up"][::-1]
    assert ICONS["redo"] == [row[::-1] for row in ICONS["undo"]]


def test_command_icons_follow_the_button_ink():
    for name, rows in ICONS.items():
        if not name.startswith(("tab_", "file_")):
            assert set("".join(rows)) <= {".", "#"}, name


def test_arrange_icons_share_one_size_so_their_labels_line_up():
    _, app = make_tree()
    dialog = ArrangementDialog(show(app, "music"))
    assert {ink_box(tuple(b.icon)) for b in dialog.actions.values()} == {(0, 0, 13, 7)}
    assert len({tuple(b.icon) for b in dialog.actions.values()}) == len(dialog.actions)


def test_every_screen_lays_out_and_draws():
    root, app = make_tree()
    target = pyxel.Image(480, 360)
    for name in app.screens:
        screen = show(app, name)
        root.update([])
        root.draw(target)
        assert screen.status(), name


def test_switching_banks_and_selections_keeps_shared_controls_in_place():
    root, app = make_tree()
    banks, graphics, transport = set(), set(), set()
    for name in ("image", "tilemap", "sound", "music"):
        screen = show(app, name)
        root.update([])
        banks.add((screen.index.screen_rect, screen.bank_button.screen_rect))
        if name in ("image", "tilemap"):
            for selection in (None, (0, 0, 1, 1)):
                screen.view.selection = selection
                root.update([])
                assert screen.deselect_button.visible == bool(selection)
                assert screen.tool_label.visible != bool(selection)
                graphics.add(
                    tuple(action.screen_rect for action in screen.actions.values())
                )
        else:
            transport.add(
                (
                    screen.meter.screen_rect,
                    screen.transport.screen_rect,
                    screen.shelf.screen_rect,
                )
            )
    assert len(banks) == len(graphics) == len(transport) == 1


@pytest.mark.parametrize("name", ["sound", "music", "tilemap"])
def test_folding_makes_room_for_the_editor_and_reverses_the_arrow(name):
    root, app = make_tree()
    screen = show(app, name)
    root.update([])
    if name == "tilemap":
        panel, work = screen.overview, screen.bank_view.view.viewport
    else:
        panel = screen.shelf
        work = screen.roll_view.viewport if name == "sound" else screen.lanes[0]
    button = panel.fold_button
    old_height = work.height

    def arrow_pixels():
        target = pyxel.Image(root.width, root.height)
        root.draw(target)
        x, y = button.screen_origin
        return {
            (i, j)
            for i in range(2, 18 if name == "sound" else button.width - 2)
            for j in range(2, button.height - 2)
            if target.pget(x + i, y + j) == THEME.ink
        }

    def check_frame(ink, face, shadow, dy=0):
        target = pyxel.Image(root.width, root.height)
        root.draw(target)
        x, y = button.screen_origin
        cx = x + button.width // 2
        assert target.pget(cx, y + dy) == ink
        assert target.pget(cx, y + dy + 1) == face
        assert target.pget(cx, y + button.height) == shadow

    button.enabled = False
    check_frame(THEME.muted, THEME.face, THEME.face)
    root.update(click(*(p + 7 for p in button.screen_origin)))
    assert not panel.folded
    button.enabled = True
    check_frame(THEME.ink, THEME.face, THEME.shadow)
    pixels = arrow_pixels()
    # One pixel per column, with the tip and wings mirrored about the center.
    if name == "sound":
        assert button.text == "ALL KEYS" and button.width == 55
    cx, cy = 11 if name == "sound" else button.width // 2, button.height // 2
    direction = -1 if name == "tilemap" else 1
    assert pixels == {(cx + dx, cy + direction * (2 - abs(dx))) for dx in range(-4, 5)}
    x, y = button.screen_origin
    icon = button.icon
    assert (icon[0].count("#") < icon[-1].count("#")) == (name == "tilemap")
    root.update([mouse("down", x + 7, y + 7)])
    check_frame(THEME.ink, THEME.ink, THEME.ink, dy=1)
    root.update([mouse("up", x + 7, y + 7)])
    assert panel.folded and not panel.body.visible and work.height > old_height
    assert button.icon == icon[::-1]
    if name == "sound":
        assert button.text == "BIG KEYS"
    for _ in range(THEME.flash_frames):
        root.update([])
    assert arrow_pixels() == {(i, button.height - 1 - j) for i, j in pixels}
    x, y = button.screen_origin
    root.update(click(x + 7, y + 7))
    assert not panel.folded and panel.body.visible and work.height == old_height


@pytest.mark.parametrize("meter", ["4/4", "3/4", "6/8", "6/4"])
@pytest.mark.parametrize("step", [0.25, 0.5, 1, 2])
def test_bar_marks_leave_two_pixels_around_the_bar_numbers(meter, step):
    ruler = Ruler(str, width=400, height=7, theme=THEME)
    ruler.pitch, ruler.beats = 1, (step, METERS[meter])
    frame = pyxel.Image(400, 7)
    frame.cls(THEME.face)
    ruler.draw(frame)
    for x, bar in numbered_bars(0, 340, step * METERS[meter][1]):
        assert frame.pget(x, 0) == THEME.muted
        for i in range(x + 1, x + 4 + THEME.text_width(str(bar))):
            assert all(frame.pget(i, y) != THEME.muted for y in range(7))


# The number at 384 is cut off by the right edge, then by the left one.
@pytest.mark.parametrize("scroll", [0, 387])
def test_bar_marks_stay_where_a_number_does_not_fit(scroll):
    ruler = Ruler(str, width=392, height=7, theme=THEME)
    ruler.scroll_x, ruler.pitch, ruler.beats = scroll, 1, (1, METERS["4/4"])
    frame = pyxel.Image(392, 7)
    frame.cls(THEME.face)
    ruler.draw(frame)
    assert frame.pget(388 - scroll, 6) == THEME.muted
    assert frame.pget(388 - scroll, 0) == THEME.face


def test_time_ruler_never_shows_a_partial_number_or_overlays_the_end_flag():
    ruler = Ruler(str, end=lambda: 513, width=425, height=7, theme=THEME)
    frame = pyxel.Image(425, 7)

    def draw_at(first):
        ruler.scroll_x = first * ruler.pitch
        frame.cls(THEME.face)
        ruler.draw(frame)

    draw_at(436)
    # The tick for 488 fits at the right edge, but "48" would be misleading.
    assert frame.pget(416, 0) == THEME.muted
    assert all(
        frame.pget(x, y) == THEME.face for x in range(417, 425) for y in range(5)
    )

    draw_at(481)
    # 480 is off the left edge, 488 fits and 512 would run into the flag.
    assert all(frame.pget(x, y) == THEME.face for x in range(56) for y in range(5))
    assert any(frame.pget(x, 0) == THEME.secondary for x in range(58, 69))
    assert frame.pget(248, 0) == THEME.muted
    assert all(
        frame.pget(x, y) == THEME.face for x in range(249, 256) for y in range(5)
    )
    assert all(frame.pget(x, 0) == THEME.ink for x in range(256, 261))


def test_horizontal_scrollbar_follows_all_sound_rows_and_moves_them_together():
    root, app = make_tree()
    sound = show(app, "sound")
    sound.zoom.value = "4X"
    root.update([])
    (bar,) = (
        w
        for w in walk(sound)
        if isinstance(w, ScrollBar) and w.visible and not w.vertical
    )
    (ruler,) = (w for w in walk(sound) if isinstance(w, Ruler))
    x, y, width, _ = bar.screen_rect
    for part in (ruler, sound.roll_view.viewport, *sound.rows.values()):
        left, top, w, h = part.screen_rect
        assert (left, w) == (x, width) and top + h <= y
    keys = sound.keys.screen_rect
    before = sound.roll.screen_origin
    root.update(
        [
            mouse("down", x + 5, y + 2),
            mouse("move", x + 80, y + 2),
            mouse("up", x + 80, y + 2),
        ]
    )
    dx = before[0] - sound.roll.screen_origin[0]
    assert dx > 0 and dx % sound.roll.pitch == 0
    assert all(w.scroll_x == dx for w in (ruler, *sound.rows.values()))
    assert sound.keys.screen_rect == keys and sound.roll.screen_origin[1] == before[1]


def test_events_reach_a_screen_through_the_tree():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    x, y = sound.roll_view.viewport.screen_origin
    root.update([raw_event("pointer_move", x + 3, y + 3, pointer_id=("mouse",))])
    assert sound.roll.hover is not None


# Graphics screens


@pytest.mark.parametrize("zoom,spacing", [(1, 64), (2, 32), (4, 16), (8, 8), (16, 8)])
def test_image_grid_follows_zoom(zoom, spacing):
    root, app = make_tree()
    image = show(app, "image")
    view = image.view
    view.zoom = zoom
    root.update([])
    button = next(
        w
        for w in walk(image.panel)
        if isinstance(w, ToggleButton)
        and w.hint_at(0, 0) == f"GRID: {spacing}X{spacing} PX"
    )
    x, y = view.screen_origin
    step = zoom * spacing
    target = pyxel.Image(480, 360)
    root.draw(target)
    assert all(target.pget(x + step, y + i) == THEME.secondary for i in range(8))
    assert all(target.pget(x + i, y + step) == THEME.secondary for i in range(8))

    bx, by = button.screen_origin
    root.update(click(bx + 2, by + 2))
    root.draw(target)
    assert not view.grid
    assert target.pget(x + step, y + 4) != THEME.secondary


@pytest.mark.parametrize("name", ["image", "tilemap"])
def test_grid_preserves_the_first_pixels_inside_the_scrolled_frame(name):
    root, app = make_tree()
    view = show(app, name).view
    view.zoom = 2
    root.update([])
    step = view.grid_spacing * view.unit
    view.view.scroll_to(step, step)
    root.update([])
    x, y = view.view.viewport.screen_origin
    assert view.screen_origin == (x - step, y - step)
    plain, grid = pyxel.Image(480, 360), pyxel.Image(480, 360)
    view.grid = False
    root.draw(plain)
    view.grid = True
    root.draw(grid)
    for i in range(step):
        assert grid.pget(x, y + i) == plain.pget(x, y + i)
        assert grid.pget(x + i, y) == plain.pget(x + i, y)
        assert grid.pget(x + step, y + i) == THEME.secondary
        assert grid.pget(x + i, y + step) == THEME.secondary


@pytest.mark.parametrize(
    "size,spacing", [((64, 64), 32), ((16, 32), 16), ((16, 16), 8)]
)
def test_small_image_grid_keeps_an_internal_boundary(size, spacing):
    _, app = make_tree()
    view = app.screens["image"].view
    view.zoom = 1
    view.source_size = lambda: size
    assert view.grid_spacing == spacing


@pytest.mark.parametrize(
    "name,flags", [("image", False), ("tilemap", False), ("tilemap", True)]
)
def test_tool_column_is_centered_between_frame_and_canvas_and_clicks_at_both_edges(
    name, flags
):
    root, app = make_tree()
    page = show(app, name)
    root.update([])
    if flags:
        page.flag_button.activate()
        root.update([])
    group = next(w for w in walk(page) if hasattr(w, "tools"))
    assert group.count == (12 if flags else 11)
    assert [name for name, _, _ in group.tools[: group.count]] == [
        "select",
        "pencil",
        "line",
        "rectb",
        "rect",
        "circb",
        "circ",
        "bucket",
        "replace",
        "pick",
        "hand",
        *(["flag"] if flags else []),
    ]
    x, y, width, _ = group.screen_rect
    left = x - page.screen_origin[0] - 1
    right = page.view.view.screen_origin[0] - (x + width)
    assert right <= left <= right + 1
    for i, (tool, _, _) in enumerate(group.tools[: group.count]):
        edge = x if i % 2 == 0 else x + width - 1
        root.update(click(edge, y + i * group.cell_height + group.cell_height // 2))
        assert page.view.tool == tool


def test_a_tool_choice_reaches_the_canvas_and_back():
    root, app = make_tree()
    root.update([])
    image = app.screens["image"]
    group = next(w for w in walk(image) if hasattr(w, "tools"))
    image.view.tool = "pick"
    assert group.value == "pick"
    group.value = "pencil"
    assert image.view.tool == "pencil"


def test_selection_enables_copy_and_cut_and_a_copy_enables_paste():
    root, app = make_tree()
    image = app.screens["image"]
    root.update([])
    copy, cut, paste = (image.actions[name] for name in ("copy", "cut", "paste"))
    assert paste.hint_at(0, 0) == "PASTE (CTRL+V)"
    assert not copy.enabled and not cut.enabled and not paste.enabled
    image.view.selection = (0, 0, 8, 8)
    assert copy.enabled and cut.enabled and not paste.enabled
    copy.activate()
    assert paste.enabled
    assert paste.hint_at(0, 0) == "PASTE 8X8 AT 0,0 (CTRL+V)  BACKGROUND IN 7 MAPS"


def test_a_left_click_with_the_hand_tool_picks_nothing():
    root, app = make_tree()
    image = show(app, "image")
    root.update([])
    image.view.tool = "hand"
    image.palette.grid.selected = 15
    x, y = image.view.screen_origin
    root.update(click(x + 20, y + 20))
    assert image.color == 15
    root.update(click(x + 20, y + 20, RIGHT))
    u, v = image.view.unit_at(20, 20)
    assert image.color == pyxel.images[image.index.value].pget(u, v)


def test_a_click_or_a_drag_in_the_tile_source_sets_the_stamp():
    root, app = make_tree()
    tilemap = show(app, "tilemap")
    root.update([])
    x, y = tilemap.bank_view.screen_origin
    root.update(click(x + 3 * 8 + 4, y + 2 * 8 + 4))
    assert tilemap.stamp == (3, 2, 1, 1) == tilemap.bank_view.selection
    root.update([mouse("down", x + 4 * 8 + 4, y + 4 * 8 + 4)])
    root.update([mouse("move", x + 6 * 8 + 4, y + 5 * 8 + 4)])
    root.update([mouse("up", x + 6 * 8 + 4, y + 5 * 8 + 4)])
    assert tilemap.stamp == (4, 4, 3, 2)


def test_image_chooses_colors_in_place():
    root, app = make_tree()
    image = show(app, "image")
    root.update([])
    image.palette.grid.selected = 5
    assert image.color == 5 and "source" not in image.actions
    assert not app.messages and not app.jumps


def test_an_empty_recent_stamp_cell_says_what_appears_there():
    root, app = make_tree()
    tilemap = show(app, "tilemap")
    root.update([])
    tray = tilemap.tray
    tray.count = 1
    x = tray.cell_rect(7)[0] + 2
    assert tray.hint_at(x, 3) == "EMPTY: STAMPS YOU PICK APPEAR HERE"


def test_the_tile_source_number_follows_the_tilemap():
    _, app = make_tree()
    tilemap = app.screens["tilemap"]
    old = pyxel.tilemaps[1].imgsrc
    pyxel.tilemaps[1].imgsrc = 2
    try:
        tilemap.index.value = 1
        assert tilemap.source_index.value == 2
    finally:
        pyxel.tilemaps[1].imgsrc = old
    assert app.messages == []


def test_the_tile_source_button_only_opens_the_image():
    _, app = make_tree()
    tilemap = app.screens["tilemap"]
    assert tilemap.source.hint() == "OPEN 2X2 AT 1,12 IN IMAGE 0 (ENTER)"
    tilemap.source.activate()
    assert app.messages == [] and app.jumps == ["image"]


def test_the_palette_shows_the_colors_before_while_held():
    root, app = make_tree()
    palette = show(app, "palette")
    root.update([])
    slot = ART + palette.color
    original = pyxel.colors[slot]
    palette.set_rgb(0x123456)
    x, y = with_hint(palette, "HOLD TO SEE THE COLORS THE FILE HAD").screen_origin
    root.update([mouse("down", x + 2, y + 2)])
    assert pyxel.colors[slot] == original
    root.update([mouse("up", x + 2, y + 2)])
    assert pyxel.colors[slot] == 0x123456
    palette.set_rgb(original)


def test_import_counts_the_checked_items():
    root, app = make_tree()
    importer = show(app, "import")
    root.update([])
    checks = [w for w in walk(importer.items) if hasattr(w, "value")]
    total = len(checks)
    positions = [check.screen_origin[1] for check in checks]
    assert [field.screen_origin[1] for field in importer.slot_fields] == positions
    assert importer.summary.text.startswith(f"{total} ITEMS")
    checks[0].value = False
    assert importer.summary.text.startswith(f"{total - 1} ITEMS")
    root.update([])
    assert [field.screen_origin[1] for field in importer.slot_fields] == positions[1:]


def test_import_gives_each_item_its_own_slot_and_keeps_edited_ones():
    root, app = make_tree()
    importer = show(app, "import")
    k = next(
        k
        for k, source in enumerate(sample.SUMMARIES)
        if [item["kind"] for item in source["items"]].count("TILEMAP") >= 2
    )
    importer.show_source(k)
    root.update([])
    items = sample.SUMMARIES[k]["items"]
    tilemaps = [i for i, item in enumerate(items) if item["kind"] == "TILEMAP"]
    slots = [importer.destinations[(k, i)] for i in tilemaps]
    assert len(set(slots)) == len(slots)

    # A tilemap names where its image goes
    images = {
        item["index"]: i for i, item in enumerate(items) if item["kind"] == "IMAGE"
    }
    user = next(i for i in tilemaps if items[i]["imgsrc"] in images)
    image = images[items[user]["imgsrc"]]
    importer.destinations[(k, image)] = 9
    importer.show_targets()
    notes = {key: label.text for key, _, label in importer.notes}
    assert notes[(k, user)] == "TILES FROM IMAGE 9"

    checks = [w for w in walk(importer.items) if hasattr(w, "value")]
    checks[-1].value = False
    assert importer.destinations[(k, image)] == 9


# Audio screens


def test_one_caret_or_selection_moves_between_the_roll_and_the_rows():
    _, app = make_tree()
    sound = app.screens["sound"]
    sound.roll.caret = 3
    sound.rows["tone"].caret = 5
    assert sound.roll.caret is None and sound.rows["tone"].caret == 5
    sound.roll.selection = (4, 7)
    assert sound.rows["tone"].caret is None


def test_another_sound_starts_without_carets_or_selections():
    _, app = make_tree()
    sound = app.screens["sound"]
    sound.rows["volume"].caret = 20
    sound.index.value = (sound.index.value + 1) % len(pyxel.sounds)
    parts = (sound.roll, *sound.rows.values())
    assert all(part.caret is None and part.selection is None for part in parts)


def test_shift_clicking_an_empty_sound_selects_nothing():
    root, app = make_tree()
    sound = show(app, "sound")
    data = pyxel.sounds[sound.index.value]
    notes = list(data.notes)
    data.notes[:] = []
    try:
        sound.roll.selection = None
        root.update([])
        x, y = sound.roll_view.viewport.screen_origin
        down = raw_event(
            "pointer_down",
            x + 3,
            y + 3,
            pointer_id=("mouse",),
            device="mouse",
            button=LEFT,
            shift=True,
        )
        root.update([down, mouse("up", x + 3, y + 3)])
        assert sound.roll.selection is None
        sound.roll.tool = "select"
        sound.rows["tone"].caret = 0
        root.update(click(x + 3, y + 3))
        assert sound.roll.caret == 0 and sound.entry["note"].visible
    finally:
        data.notes[:] = notes


def test_the_sound_tools_choose_what_the_roll_does():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    group = next(w for w in walk(sound) if hasattr(w, "tools"))
    x, y = sound.roll_view.viewport.screen_origin
    pitch = sound.roll.pitch

    group.value = "select"
    assert sound.roll.tool == "select"
    root.update([mouse("down", x + 2 * pitch + 1, y + 20)])
    root.update([mouse("move", x + 5 * pitch + 1, y + 20)])
    root.update([mouse("up", x + 5 * pitch + 1, y + 20)])
    assert sound.roll.selection == (2, 5) and app.messages == []

    group.value = "pencil"
    sound.sound().set("c1d1e1f1", "sp", "765", "nv", 30)
    root.update(click(x + 3 * pitch + 1, y + 20, RIGHT))
    assert "STEP 3  F1" in root.status_text()
    assert "TONE PULSE    VOLUME 7    EFFECT VIBRATO" in root.status_text()
    assert not sound.can_undo


def test_a_held_piano_key_sounds_until_it_is_let_go():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    x, y = sound.keys.screen_origin
    root.update([mouse("down", x + 13, y + 20)])
    assert pyxel.play_pos(3) is not None
    root.update([mouse("up", x + 13, y + 20)])
    assert pyxel.play_pos(3) is None


def test_row_buttons_insert_and_advance_without_latching_a_style():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    data = sound.sound()
    data.set("c2d2", "s", "7", "n", 30)
    for name, value in (("tone", 2), ("volume", 0), ("effect", 4)):
        row = sound.rows[name]
        x, y = row.screen_origin
        root.update(click(x + 2, y + 5))
        assert sound.entry[name].visible
        button = sound.entry[name].children[value + 1]
        bx, by = button.screen_origin
        root.update(click(bx + 4, by + 4))
        assert row.caret == 1 and not button.latched
    assert list(data.tones) == [2, 1] and list(data.volumes) == [0, 7]
    assert list(data.effects) == [4, 0] and list(data.notes) == [24, 26]

    x, y = sound.rows["effect"].screen_origin
    root.update(click(x + 2, y + 5))
    root.update(click(x + 2, y + 5))
    assert sound.prompts["effect"].text == "REPLACE"
    sound.entry["effect"].children[3].activate()
    assert list(data.effects) == [2, 0]
    sound.undo()
    assert list(data.effects) == [4, 0] and sound.rows["effect"].selection == (0, 0)


def test_piano_labels_are_note_names_in_both_views(monkeypatch):
    root, app = make_tree()
    sound = show(app, "sound")
    labels = []
    text = Painter.text

    def record(g, x, y, s, *args, **kw):
        if g.origin == sound.keys.screen_origin:
            labels.append(s)
        text(g, x, y, s, *args, **kw)

    monkeypatch.setattr(Painter, "text", record)
    for folded in (False, True):
        sound.shelf.folded = folded
        root.update([])
        labels.clear()
        root.draw(pyxel.Image(480, 360))
        first = 0 if folded else sound.first_octave
        assert labels == [f"C{i}" for i in range(first, first + (5 if folded else 2))]


def test_a_note_above_the_roll_shows_a_question_mark(monkeypatch):
    root, app = make_tree()
    sound = show(app, "sound")
    sound.sound().notes[0] = sound.roll.top + 1
    root.update([])
    sound.roll_view.scroll_to(0, 0)
    drawn = []
    text = Painter.text

    def record(g, x, y, s, *args, **kw):
        if g.origin == sound.roll.screen_origin:
            drawn.append((y, s))
        text(g, x, y, s, *args, **kw)

    monkeypatch.setattr(Painter, "text", record)
    root.draw(pyxel.Image(480, 360))
    assert (sound.keys.screen_origin[1] - sound.roll.screen_origin[1], "?") in drawn

    drawn.clear()
    sound.roll_view.scroll_to(0, sound.roll_view.unit[1])
    assert sound.roll_view.scroll_y > 0
    root.draw(pyxel.Image(480, 360))
    assert not any(text == "?" for _, text in drawn)


def test_steps_the_builder_does_not_offer_draw_without_failing():
    root, app = make_tree()
    sound = show(app, "sound")
    data = pyxel.sounds[sound.index.value]
    tones, volumes, effects = list(data.tones), list(data.volumes), list(data.effects)
    data.tones[:], data.volumes[:], data.effects[:] = [9], [12], [9]
    try:
        root.update([])
        root.draw(pyxel.Image(480, 360))
    finally:
        data.tones[:], data.volumes[:], data.effects[:] = tones, volumes, effects


def test_a_music_lane_caret_is_not_a_pointer_shape():
    root, app = make_tree()
    music = show(app, "music")
    root.update([])
    lane = music.lanes[1]
    end = sum(w for _, _, w in lane.spans())
    lane.parent.parent.parent.scroll_to(end, 0)
    root.update([])
    x, y = lane.screen_origin
    root.update(click(x + end + 4, y + 3))
    assert lane.caret == len(music.clips(1))
    root.update([mouse("move", x + 3, y + 3)])
    assert root._state().pointer_shape() is None


def test_one_selection_or_caret_across_the_music_lanes():
    root, app = make_tree()
    music = show(app, "music")
    root.update([])
    music.lanes[2].selection, music.lanes[2].caret = (4, 4), 4
    x, y = music.lanes[3].screen_origin
    root.update(click(x + 10, y + 5))
    marks = [(lane.selection, lane.caret) for lane in music.lanes]
    assert marks[:3] == [(None, None)] * 3 and marks[3][1] is not None


def test_undo_keeps_the_lane_where_clips_go_in():
    _, app = make_tree()
    music = show(app, "music")
    lane = music.lanes[2]
    lane.caret = 1
    music.insert(5)
    music.undo()
    caret, before = lane.caret, list(music.music().seqs[0])
    music.insert(6)
    assert (
        list(music.music().seqs[2])[caret] == 6
        and list(music.music().seqs[0]) == before
    )


def test_the_music_shelf_marks_only_the_sounds_of_this_music():
    root, app = make_tree()
    music = show(app, "music")
    music.index.value = next(
        k
        for k, m in enumerate(pyxel.musics)
        if not any(m.seqs[ch] for ch in range(len(m.seqs)))
    )
    root.update([])
    root.draw(pyxel.Image(480, 360))
    assert music.shelf.shelf._used == set()


def test_play_unlatches_when_the_music_stops():
    root, app = make_tree()
    music = show(app, "music")
    music.act("play")
    assert music.transport.buttons["play"].latched
    pyxel.stop()
    root.update([])
    assert not music.transport.buttons["play"].latched
