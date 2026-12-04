import sys

import pyxel

from .events import InputEvent


class HostInput:
    """Read the host once per update. Explicit event lists use the same router."""

    def __init__(self, router):
        self.position = None
        self.held = set()
        self.buttons = (
            pyxel.MOUSE_BUTTON_LEFT,
            pyxel.MOUSE_BUTTON_MIDDLE,
            pyxel.MOUSE_BUTTON_RIGHT,
        )
        from pyxel import pyxel_binding

        self.native = getattr(pyxel_binding, "_builder_events", None)
        self.web = None
        if self.native:
            self.native()
            if sys.platform == "emscripten":
                from .web_input import WebInput

                self.web = WebInput(router)

    def close(self):
        if self.web:
            self.web.close()

    def read(self):
        yield from self.read_events()
        if pyxel.dropped_files:
            yield InputEvent("file_drop", data=tuple(pyxel.dropped_files))

    def read_events(self):
        if self.native:
            for (
                kind,
                timestamp,
                pointer,
                device,
                (x, y),
                button,
                key,
                text,
                dx,
                dy,
                mods,
                repeat,
            ) in self.native():
                if self.web and device == "touch" and kind == "pointer_up":
                    kind = self.web.ending(pointer[1])
                yield InputEvent(
                    kind,
                    (device, *pointer),
                    device,
                    x,
                    y,
                    button,
                    key,
                    text,
                    dx,
                    dy,
                    bool(mods & 3),
                    bool(mods & 0x0CC0),
                    bool(mods & 0x0300),
                    repeat,
                    time=timestamp / 1000,
                )
            return
        x, y = pyxel.mouse_x, pyxel.mouse_y
        mod = {
            "shift": pyxel.btn(pyxel.KEY_SHIFT),
            "control": pyxel.btn(pyxel.KEY_CTRL) or pyxel.btn(pyxel.KEY_GUI),
            "alt": pyxel.btn(pyxel.KEY_ALT),
        }
        if self.position != (x, y):
            self.position = x, y
            yield InputEvent("pointer_move", x=x, y=y, **mod)
        for button in self.buttons:
            if pyxel.btnp(button):
                yield InputEvent("pointer_down", x=x, y=y, button=button, **mod)
            if pyxel.btnr(button):
                yield InputEvent("pointer_up", x=x, y=y, button=button, **mod)
        if pyxel.mouse_wheel:
            yield InputEvent("wheel", x=x, y=y, dy=pyxel.mouse_wheel, **mod)
        for key in pyxel.input_keys:
            if key not in self.buttons:
                self.held.add(key)
                yield InputEvent("key_down", key=key, **mod)
        for key in tuple(self.held):
            if pyxel.btnr(key) or not pyxel.btn(key):
                self.held.remove(key)
                yield InputEvent("key_up", key=key, **mod)
            elif key not in pyxel.input_keys and pyxel.btnp(key, 18, 3):
                yield InputEvent("key_down", key=key, repeat=True, **mod)
        if pyxel.input_text:
            yield InputEvent("text", text=pyxel.input_text)
