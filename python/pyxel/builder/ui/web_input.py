from collections import defaultdict, deque
from math import floor
from time import monotonic

from js import document, window
from pyodide.ffi import create_proxy

import pyxel

from .clicks import DOUBLE_CLICK_TIME, DRAG_DISTANCE
from .controls import NumberInput, TextInput
from .events import InputEvent


class WebInput:
    """Preserve DOM touch cancellation and let a touch open the system text keyboard."""

    def __init__(self, router):
        self.router = router
        self.canvas = document.getElementById("canvas")
        self.field = None
        self.endings = defaultdict(deque)
        self.starts = {}
        self.editor = document.createElement("input")
        self.editor.style.cssText = "position:fixed;opacity:0;width:1px;height:1px;padding:0;pointer-events:none;font-size:16px"
        self.editor.tabIndex = -1
        self.editor.autocomplete = "off"
        self.editor.enterKeyHint = "done"
        self.canvas.parentNode.appendChild(self.editor)
        self.listeners = []
        self.listen(self.canvas, "touchstart", self.touch_start)
        self.listen(self.canvas, "touchmove", self.touch_move)
        self.listen(window, "pagehide", self.close)
        for name in ("touchend", "touchcancel"):
            self.listen(self.canvas, name, self.touch_end)
        for name in ("input", "compositionend"):
            self.listen(self.editor, name, self.edit)
        for name in (
            "keydown",
            "keyup",
            "keypress",
            "compositionstart",
            "compositionupdate",
        ):
            self.listen(self.editor, name, self.key)
        self.listen(self.editor, "blur", self.blur)

    def listen(self, target, name, callback):
        proxy = create_proxy(callback)
        target.addEventListener(name, proxy)
        self.listeners.append((target, name, proxy))

    def close(self, _event=None):
        for target, name, proxy in self.listeners:
            target.removeEventListener(name, proxy)
            proxy.destroy()
        self.listeners.clear()
        self.editor.remove()

    def point(self, touch):
        rect = self.canvas.getBoundingClientRect()
        if not rect.width or not rect.height:
            return None
        scale = min(rect.width / pyxel.width, rect.height / pyxel.height)
        return (
            (touch.clientX - rect.left - (rect.width - pyxel.width * scale) / 2)
            / scale,
            (touch.clientY - rect.top - (rect.height - pyxel.height * scale) / 2)
            / scale,
        )

    def touch_start(self, event):
        if event.touches.length != 1 or event.changedTouches.length != 1:
            self.starts.clear()
            return
        touch = event.changedTouches.item(0)
        point = self.point(touch)
        if point is None:
            return
        scope = self.router.scope
        field = scope.hit(floor(point[0]), floor(point[1]))
        if isinstance(field, TextInput) and self.router.active(field):
            self.starts[int(touch.identifier)] = (point, scope, field, monotonic())

    def touch_move(self, event):
        for i in range(event.changedTouches.length):
            touch = event.changedTouches.item(i)
            finger = int(touch.identifier)
            start = self.starts.get(finger)
            if start:
                point = self.point(touch)
                if (
                    point is None
                    or max(abs(point[0] - start[0][0]), abs(point[1] - start[0][1]))
                    >= DRAG_DISTANCE
                ):
                    del self.starts[finger]

    def touch_end(self, event):
        cancelled = event.type == "touchcancel"
        self.touch_move(event)
        for i in range(event.changedTouches.length):
            touch = event.changedTouches.item(i)
            finger = int(touch.identifier)
            start = self.starts.pop(finger, None)
            self.endings[finger].append(cancelled)
        if (
            cancelled
            or event.touches.length
            or event.changedTouches.length != 1
            or not start
        ):
            return
        # A mobile browser can show its keyboard only within the touch activation.
        point = self.point(touch)
        _, scope, field, started = start
        if (
            point is None
            or monotonic() - started > DOUBLE_CLICK_TIME
            or self.router.scope is not scope
            or scope.hit(floor(point[0]), floor(point[1])) is not field
            or not field.request_focus()
        ):
            return
        field.begin()
        self.field = field
        self.editor.inputMode = (
            ("decimal" if field.decimals else "numeric")
            if isinstance(field, NumberInput) and field.base == 10
            else "text"
        )
        self.editor.style.left = f"{int(touch.clientX)}px"
        self.editor.style.top = f"{int(touch.clientY)}px"
        self.editor.value = field.draft
        self.editor.focus()
        self.editor.setSelectionRange(
            0 if field.selected else field.caret,
            len(field.draft) if field.selected else field.caret,
        )

    def ending(self, finger):
        events = self.endings.get(finger)
        if not events:
            return "pointer_up"
        cancelled = events.popleft()
        if not events:
            del self.endings[finger]
        return "pointer_cancel" if cancelled else "pointer_up"

    def edit(self, event):
        event.stopPropagation()
        if self.field is self.router.focus and self.field is not None:
            self.router.dispatch(
                InputEvent(
                    "replace_text",
                    text=str(self.editor.value),
                    caret=int(self.editor.selectionEnd),
                )
            )

    def key(self, event):
        event.stopPropagation()
        if event.type != "keydown" or event.isComposing or self.field is None:
            return
        if event.key in ("Enter", "Escape", "Tab"):
            event.preventDefault()
            key = {
                "Enter": pyxel.KEY_RETURN,
                "Escape": pyxel.KEY_ESCAPE,
                "Tab": pyxel.KEY_TAB,
            }[str(event.key)]
            self.router.dispatch(
                InputEvent("key_down", key=key, shift=bool(event.shiftKey))
            )
            self.router.dispatch(InputEvent("key_up", key=key))
            if self.field is not self.router.focus or self.field.draft is None:
                self.editor.blur()

    def blur(self, event):
        self.field = None
