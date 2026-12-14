import pyxel
from js import window  # type: ignore


class App:
    def __init__(self):
        pyxel.init(100, 20, title="Pyxel MML Studio", quit_key=pyxel.KEY_NONE)

        self.default_gain = pyxel.channels[0].gain
        self.loop_enabled = False

        # Play reloads the score. Loop and mixer changes keep the same MML.
        self.durations = []
        for i in range(pyxel.NUM_CHANNELS):
            sound = pyxel.sounds[i]
            sound.mml(_get_js_var(f"js_ch{i + 1}_mml", ""))
            self.durations.append(sound.total_sec())

        if _get_js_var("js_stop", False):
            window.js_stop = False
        elif _get_js_var("js_play", False):
            self.start_playback()

    def start_playback(self):
        self.loop_enabled = _get_js_var("js_loop", False)
        pyxel.stop()
        for i in range(pyxel.NUM_CHANNELS):
            pyxel.play(i, i, loop=self.loop_enabled)

    def update(self):
        if _get_js_var("js_stop", False):
            pyxel.stop()
            window.js_stop = False

        is_playing = any(
            pyxel.play_pos(i) is not None for i in range(pyxel.NUM_CHANNELS)
        )
        if is_playing and self.loop_enabled != _get_js_var("js_loop", False):
            self.start_playback()

        solo_enabled = any(
            _get_js_var(f"js_solo{i + 1}", False) for i in range(pyxel.NUM_CHANNELS)
        )
        for i in range(pyxel.NUM_CHANNELS):
            pyxel.channels[i].gain = (
                self.default_gain
                if not solo_enabled or _get_js_var(f"js_solo{i + 1}", False)
                else 0.0
            )

        for i in range(pyxel.NUM_CHANNELS):
            if _get_js_var(f"js_mute{i + 1}", False):
                pyxel.channels[i].gain = 0.0

    def draw(self):
        pyxel.cls(1)
        pyxel.rectb(0, -1, pyxel.width, pyxel.height + 2, 5)

        for i, total_sec in enumerate(self.durations):
            (_, play_sec) = pyxel.play_pos(i) or (None, None)
            if play_sec is None:
                continue

            if total_sec is None:
                # Show progress in a fixed window for open-ended playback.
                play_sec = play_sec % 5
                total_sec = 5
            elif total_sec == 0:
                continue

            x = pyxel.width * play_sec / total_sec
            y = i * 5 + 2
            if pyxel.channels[i].gain > 0:
                pyxel.circb(x, y, 2, i + 8)
            else:
                pyxel.rect(x - 1, y - 1, 3, 3, 5)


def _get_js_var(name, default):
    return getattr(window, name, default)


# Allow reset after a failed MML parse; the browser loop does not return.
try:
    app = App()
finally:
    window.js_startup_complete = True

pyxel.run(app.update, app.draw)
