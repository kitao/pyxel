from types import SimpleNamespace

import pytest
import pyxel
from pyxel.builder import sample
from pyxel.builder.screens import build_screens
from pyxel.builder.screens.common import THEME
from pyxel.builder.screens.dialogs import ResizeDialog
from pyxel.builder.ui import Widget, raw_event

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
    app = SimpleNamespace(screens={}, messages=[], jumps=[])
    app.not_in_mock = app.messages.append
    app.jump = lambda name, label: app.jumps.append(name)
    app.open_resize = lambda screen: None
    app.go_back_from_import = lambda: None
    for name, screen in build_screens(app).items():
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


def test_every_screen_lays_out_and_draws():
    root, app = make_tree()
    target = pyxel.Image(480, 360)
    for name in app.screens:
        screen = show(app, name)
        root.update([])
        root.draw(target)
        assert screen.status(), name


def test_screens_follow_advanced_mode():
    root, app = make_tree()
    root.update([])
    image, tilemap, sound = (app.screens[k] for k in ("image", "tilemap", "sound"))
    assert not image.size_button.visible and not image.source.visible
    assert not tilemap.size_button.visible and not sound.source.visible
    for screen in app.screens.values():
        screen.adv = True
    assert image.size_button.visible and image.source.visible
    assert tilemap.size_button.visible and not tilemap.size_label.visible
    assert sound.source.visible


def test_events_reach_a_screen_through_the_tree():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    x, y = sound.roll.screen_origin
    root.update([raw_event("pointer_move", x + 3, y + 3, pointer_id=("mouse",))])
    assert sound.roll.hover is not None


# Graphics screens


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
    copy, cut, paste = (
        with_hint(image.panel, hint)
        for hint in ("COPY (CTRL+C)", "CUT (CTRL+X)", "PASTE (CTRL+V)")
    )
    assert not copy.enabled and not cut.enabled and not paste.enabled
    image.view.selection = (0, 0, 8, 8)
    assert copy.enabled and cut.enabled and not paste.enabled
    copy.activate()
    assert paste.enabled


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


def test_the_image_source_button_opens_the_color_in_the_palette():
    _, app = make_tree()
    image = app.screens["image"]
    image.palette.grid.selected = 5
    image.source.activate()
    assert app.messages == [] and app.jumps == ["palette"]
    assert app.screens["palette"].color == 5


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
    with_hint(tilemap, "OPEN THE SOURCE TILE IN IMAGE").activate()
    assert app.messages == [] and app.jumps == ["image"]


def test_resize_preview_puts_the_old_image_inside_the_new_frame():
    root, app = make_tree()
    image = show(app, "image")
    root.update([])
    dialog = ResizeDialog(image)
    dialog.keep.selected = 2  # Keep the right side
    dialog.width_field.value = 512
    dialog.open(image)
    root.update([])
    target = pyxel.Image(480, 360)
    root.draw(target)
    x, y = dialog.preview.screen_origin
    s = dialog.preview.SCALE
    assert target.pget(x, y + 5) == THEME.ink  # The new frame starts at the left
    assert target.pget(x + 256 // s, y + 5) == THEME.muted  # The old one, right


def test_the_palette_shows_the_colors_before_while_held():
    root, app = make_tree()
    palette = show(app, "palette")
    root.update([])
    slot = sample.ART + palette.color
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
    assert importer.summary.text.startswith(f"{total} ITEMS")
    checks[0].value = False
    assert importer.summary.text.startswith(f"{total - 1} ITEMS")
    assert len(importer.targets.children) == total - 1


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
    sound.rows["vol"].caret = 20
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
        x, y = sound.roll.screen_origin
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
    finally:
        data.notes[:] = notes


def test_the_sound_tools_choose_what_the_roll_does():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    group = next(w for w in walk(sound) if hasattr(w, "tools"))
    x, y = sound.roll.screen_origin
    pitch = sound.roll.pitch

    group.value = "select"
    assert sound.roll.tool == "select"
    root.update([mouse("down", x + 2 * pitch + 1, y + 20)])
    root.update([mouse("move", x + 5 * pitch + 1, y + 20)])
    root.update([mouse("up", x + 5 * pitch + 1, y + 20)])
    assert sound.roll.selection == (2, 5) and app.messages == []

    _, tones, volumes, effects = sample.steps(sound.sound())
    style = {"tone": tones[3], "vol": volumes[3], "fx": effects[3]}
    for picking in ("tool", "right click"):
        for name, tray in sound.trays.items():
            tray.selected = (style[name] + 1) % tray.count
        if picking == "tool":
            group.value = "pick"
            root.update(click(x + 3 * pitch + 1, y + 20))
        else:
            group.value = "pencil"
            root.update(click(x + 3 * pitch + 1, y + 20, RIGHT))
        assert {name: tray.selected for name, tray in sound.trays.items()} == style
    assert app.messages == []


def test_a_held_piano_key_sounds_until_it_is_let_go():
    root, app = make_tree()
    sound = show(app, "sound")
    root.update([])
    x, y = sound.keys.screen_origin
    root.update([mouse("down", x + 2, y + 20)])
    assert pyxel.play_pos(3) is not None
    root.update([mouse("up", x + 2, y + 20)])
    assert pyxel.play_pos(3) is None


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


def test_play_unlatches_when_the_music_stops():
    root, app = make_tree()
    music = show(app, "music")
    music.act("play")
    assert music.transport.buttons["play"].latched
    pyxel.stop()
    root.update([])
    assert not music.transport.buttons["play"].latched


def test_listening_to_a_tone_latches_play_until_it_stops():
    root, app = make_tree()
    tone = show(app, "tone")
    tone.listen(33)
    assert tone.transport.buttons["play"].latched
    pyxel.stop()
    root.update([])
    assert not tone.transport.buttons["play"].latched


def test_another_tone_starts_without_a_selection():
    _, app = make_tree()
    tone = app.screens["tone"]
    tone.index.value = 0
    tone.bars.selection = (len(pyxel.tones[0].wavetable) - 4,) * 2
    tone.index.value = min(
        range(len(pyxel.tones)), key=lambda k: len(pyxel.tones[k].wavetable)
    )
    assert tone.bars.selection is None
    assert tone.status()


def test_the_mode_shows_the_tone_without_changing_it():
    _, app = make_tree()
    tone = app.screens["tone"]
    for k in range(len(pyxel.tones)):
        tone.index.value = k
        assert tone.mode.value == pyxel.tones[k].mode
    assert tone.mode.format(len(tone.mode.options)) == "?"
    assert app.messages == []
