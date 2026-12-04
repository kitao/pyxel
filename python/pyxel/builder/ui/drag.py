from dataclasses import dataclass, replace

from .clicks import DRAG_DISTANCE
from .events import InputEvent


@dataclass
class Drag:
    source: object
    data: object
    start: tuple
    event: InputEvent
    target: object = None
    active: bool = False


class DragDrop:
    """One transfer per captured pointer. Only the accepting widget receives the drop."""

    def __init__(self, router):
        self.router = router
        self.pending = {}

    def offer(self, source, event, data):
        captured = self.router.captures.get(event.pointer)
        if captured and captured[0] is source and data is not None:
            ox, oy = source.origin
            x, y = ox + event.x, oy + event.y
            self.pending[event.pointer] = Drag(
                source, data, (x, y), replace(event, x=x, y=y)
            )

    def _notify(self, drag, widget, kind):
        event = replace(drag.event, kind=kind, source=drag.source, data=drag.data)
        return self.router.call(widget, event)

    def _target(self, drag, hit):
        for widget in hit.ancestors() if hit else ():
            if self.router.active(widget) and self._notify(drag, widget, "drag_over"):
                return widget

    def move(self, event, hit):
        drag = self.pending.get(event.pointer)
        if not drag:
            return False
        drag.event = event
        if not drag.active:
            # A list keeps its own selection/pan until the gesture leaves the source.
            ox, oy = drag.source.origin
            distance = max(abs(event.x - drag.start[0]), abs(event.y - drag.start[1]))
            if distance < DRAG_DISTANCE or drag.source.inside(
                event.x - ox, event.y - oy
            ):
                return False
            drag.active = True
            self.router.touches.pop(event.pointer, None)
            self._notify(drag, drag.source, "pointer_cancel")
        target = self._target(drag, hit)
        if self.pending.get(event.pointer) is not drag:
            return True
        if drag.target is not target:
            previous, drag.target = drag.target, None
            if previous:
                self._notify(drag, previous, "drag_leave")
            if self.pending.get(event.pointer) is drag and self.router.active(target):
                drag.target = target
                self._notify(drag, target, "drag_enter")
        return True

    def finish(self, event, hit):
        drag = self.pending.get(event.pointer)
        if not drag:
            return False
        self.move(event, hit)
        if not drag.active:
            self.pending.pop(event.pointer, None)
            return False
        if self.pending.pop(event.pointer, None) is drag and drag.target:
            try:
                if self.router.active(drag.source) and self.router.active(drag.target):
                    self._notify(drag, drag.target, "drop")
            finally:
                self._notify(drag, drag.target, "drag_leave")
        return True

    def cancel(self, pointer):
        drag = self.pending.pop(pointer, None)
        if drag and drag.target:
            self._notify(drag, drag.target, "drag_leave")
        return bool(drag and drag.active)

    def invalidate(self, branch):
        for pointer, drag in tuple(self.pending.items()):
            if drag.target and branch in drag.target.ancestors():
                old, drag.target = drag.target, None
                self._notify(drag, old, "drag_leave")
