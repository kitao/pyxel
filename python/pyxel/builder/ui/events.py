from dataclasses import dataclass, field, replace


# One contact from press to release: a mouse button or a finger. The same
# object accompanies every event of the contact, so a widget can keep
# per-contact data in data.
@dataclass
class Pointer:
    id: object
    device: str
    button: int
    start_x: int
    start_y: int
    frame: int  # When it was pressed
    target: object  # What it was pressed on, whoever accepts it
    x: int = 0
    y: int = 0
    clicks: int = 1
    owner: object = None
    data: dict = field(default_factory=dict)
    cancelled: bool = False

    @property
    def moved(self):
        return self.x - self.start_x, self.y - self.start_y


# An input event, with x and y local to the widget receiving it. kind is one
# of pointer_down, pointer_move, pointer_up, pointer_cancel, pointer_enter,
# pointer_hover, pointer_leave, wheel, key_down, key_up, key_cancel, text,
# composition, file_drop, drag_over, drag_leave, drop, cancel, mouse_leave,
# close_request, or restart_request.
@dataclass(frozen=True)
class Event:
    kind: str
    x: int = 0
    y: int = 0
    screen_x: int = 0
    screen_y: int = 0
    pointer: Pointer | None = None
    pointer_id: object = 0
    device: str = "mouse"
    button: int = 0
    key: int = 0
    text: str = ""
    dx: int = 0
    dy: int = 0
    shift: bool = False
    control: bool = False
    alt: bool = False
    repeat: bool = False
    data: object = None
    source: object = None

    @property
    def clicks(self):
        return self.pointer.clicks if self.pointer else 0

    @property
    def double_click(self):
        # Each activation consumes a pair. The next press may already be
        # over new content, for example after entering a folder.
        return self.clicks > 0 and self.clicks % 2 == 0

    def at(self, widget):
        ox, oy = widget.screen_origin
        return replace(self, x=self.screen_x - ox, y=self.screen_y - oy)


# An event in screen coordinates, as an input source produces it.
def raw_event(kind, x=0, y=0, **values):
    return Event(kind, x, y, x, y, **values)
