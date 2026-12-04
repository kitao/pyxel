from dataclasses import dataclass, replace

# Distances are in Pyxel screen pixels and times in seconds.
DRAG_DISTANCE = 4
DOUBLE_CLICK_TIME = 0.30


@dataclass
class Press:
    widget: object
    item: object
    event: object
    time: float
    count: int


def moved(first, second):
    return max(abs(first.x - second.x), abs(first.y - second.y)) >= DRAG_DISTANCE


class Clicks:
    """Recognize consecutive taps on one logical item across separate contacts."""

    def __init__(self):
        self.previous = None
        self.presses = {}

    def reset(self):
        self.previous = None
        self.presses.clear()

    def interrupt(self, pointer):
        self.previous = None
        self.presses[pointer] = None

    def invalidate(self, branch):
        if self.previous and branch in self.previous.widget.ancestors():
            self.previous = None
        for pointer, press in self.presses.items():
            if press and branch in press.widget.ancestors():
                self.presses[pointer] = None

    def down(self, event, target, now):
        previous, self.previous = self.previous, None
        if self.presses:
            # Overlapping contacts form a chord, even when each barely moves.
            self.presses = dict.fromkeys(self.presses)
            self.presses[event.pointer] = None
            return replace(event, clicks=0)
        item = target.click_target(event.x, event.y) if target else None
        count = 1
        if (
            item is not None
            and previous
            and previous.widget is target
            and previous.item == item
            and previous.event.device == event.device
            and previous.event.button == event.button
            and 0 <= now - previous.time <= DOUBLE_CLICK_TIME
            and not moved(previous.event, event)
        ):
            count = 2
        self.presses[event.pointer] = (
            Press(target, item, event, now, count) if item is not None else None
        )
        return replace(event, clicks=count if item is not None else 0)

    def track(self, event, target, now):
        press = self.presses.get(event.pointer)
        if event.kind == "pointer_move":
            if press and moved(press.event, event):
                self.presses[event.pointer] = None
            return event
        if press and event.kind == "pointer_up" and event.button != press.event.button:
            return replace(event, clicks=0)
        self.presses.pop(event.pointer, None)
        if (
            event.kind == "pointer_up"
            and press
            and target is press.widget
            and press.item == target.click_target(event.x, event.y)
            and 0 <= now - press.time <= DOUBLE_CLICK_TIME
            and not moved(press.event, event)
        ):
            if press.count == 1:
                self.previous = press
            return replace(event, clicks=press.count)
        return replace(event, clicks=0)
