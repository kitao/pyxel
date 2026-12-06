import pyxel
from pyxel import pyxel_binding

from .events import raw_event

# SDL modifier masks. Ctrl and Cmd both make shortcuts.
_SHIFT = 0x0003
_CONTROL = 0x00C0 | 0x0C00
_ALT = 0x0300


# Read the host's input once per update as a list of raw events. The native
# event queue keeps the order, touch contacts, and window interruptions; without
# it, input is polled from Pyxel's state. The mouse cursor is shown, since the
# widgets set its shape.
class HostInput:
    def __init__(self):
        pyxel.mouse(True)
        self.native = getattr(pyxel_binding, "_builder_events", None)
        self.position = None
        self.held = set()
        if self.native:
            self.native()  # Start recording

    def read(self):
        events = list(self._native() if self.native else self._polled())
        if pyxel.dropped_files:
            events.append(raw_event("file_drop", data=tuple(pyxel.dropped_files)))
        return events

    def _native(self):
        for (
            kind,
            _timestamp,
            contact,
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
            yield raw_event(
                kind,
                x,
                y,
                pointer_id=(device, *contact),
                device=device,
                button=button,
                key=key,
                text=text,
                dx=dx,
                dy=dy,
                shift=bool(mods & _SHIFT),
                control=bool(mods & _CONTROL),
                alt=bool(mods & _ALT),
                repeat=repeat,
            )

    def _polled(self):
        x, y = pyxel.mouse_x, pyxel.mouse_y
        mods = {
            "shift": pyxel.btn(pyxel.KEY_SHIFT),
            "control": pyxel.btn(pyxel.KEY_CTRL) or pyxel.btn(pyxel.KEY_GUI),
            "alt": pyxel.btn(pyxel.KEY_ALT),
        }
        buttons = (
            pyxel.MOUSE_BUTTON_LEFT,
            pyxel.MOUSE_BUTTON_MIDDLE,
            pyxel.MOUSE_BUTTON_RIGHT,
        )

        if self.position != (x, y):
            self.position = x, y
            yield raw_event("pointer_move", x, y, pointer_id=("mouse",), **mods)

        for button in buttons:
            for kind, pressed in (
                ("pointer_down", pyxel.btnp(button)),
                ("pointer_up", pyxel.btnr(button)),
            ):
                if pressed:
                    yield raw_event(
                        kind, x, y, pointer_id=("mouse",), button=button, **mods
                    )

        if pyxel.mouse_wheel:
            yield raw_event("wheel", x, y, dy=pyxel.mouse_wheel, **mods)

        for key in pyxel.input_keys:
            if key not in buttons:
                self.held.add(key)
                yield raw_event("key_down", key=key, **mods)
        for key in tuple(self.held):
            if not pyxel.btn(key):
                self.held.discard(key)
                yield raw_event("key_up", key=key, **mods)
            elif key not in pyxel.input_keys and pyxel.btnp(key, 18, 3):
                # Repeat like a held key at 60 fps: after 0.3 s, then every 0.05 s
                yield raw_event("key_down", key=key, repeat=True, **mods)

        if pyxel.input_text:
            yield raw_event("text", text=pyxel.input_text)
