import pyxel
from pyxel import pyxel_binding

from .events import raw_event

# SDL modifier masks. Ctrl and Cmd both make shortcuts.
_SHIFT = 0x0003
_CONTROL = 0x00C0 | 0x0C00
_ALT = 0x0300


# Read the host's input once per update as a list of raw events. The native
# event queue keeps the order, touch contacts, and window interruptions.
class HostInput:
    def __init__(self):
        pyxel.mouse(False)  # The root draws the cursor at its own size.
        pyxel_binding._builder_events()  # Start recording

    def read(self):
        events = [
            raw_event(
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
            ) in pyxel_binding._builder_events()
        ]
        if pyxel.dropped_files:
            events.append(raw_event("file_drop", data=tuple(pyxel.dropped_files)))
        return events
