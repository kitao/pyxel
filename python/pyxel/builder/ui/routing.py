from dataclasses import replace
from time import monotonic

import pyxel

from .clicks import DRAG_DISTANCE, Clicks
from .drag import DragDrop
from .events import InputEvent
from .widget import contains


class Router:
    """Input and time belong to one widget tree."""

    def __init__(self, root):
        self.root = root
        self._focus = None
        self.keyboard = False
        self.captures = {}
        self.pointer_events = {}
        self.drags = DragDrop(self)
        self.clicks = Clicks()
        self._elapsed = 0.0
        self.streams = {}
        self.keys = {}
        self.overlays = []
        self.animations = {}
        self.touches = {}
        self.hover = None
        self.mouse_position = None
        self._hover_path = ()
        self._generation = 0
        self._clock = monotonic()
        self._host = None
        self._unhandled = None

    @property
    def focus(self):
        return self._focus

    @focus.setter
    def focus(self, node):
        old = self._focus
        if old is node:
            return
        self._focus = node
        if self.clicks.previous and self.clicks.previous.widget is not node:
            self.clicks.previous = None
        if old:
            old._changed("focused", False)
        if node and self.focus is node:
            node._changed("focused", True)

    @property
    def scope(self):
        return self.overlays[-1][0] if self.overlays else self.root

    def active(self, node):
        if node is None:
            return False
        for ancestor in node.ancestors():
            if not ancestor.visible or not ancestor.enabled:
                return False
            if ancestor is self.scope:
                return True
        return False

    def set_focus(self, node):
        if node is self.focus:
            return True
        if node and (not node.focusable or not self.active(node)):
            return False
        old = self.focus
        if old and hasattr(old, "finish_edit") and not old.finish_edit():
            return False
        if node and not self.active(node):
            return False
        self.focus = node
        return True

    def grab(self, pointer, widget, button):
        if self.active(widget):
            self.captures[pointer] = (widget, button)

    def invalidate(self, branch):
        def within(node):
            return hasattr(node, "ancestors") and branch in node.ancestors()

        self.drags.invalidate(branch)
        self.clicks.invalidate(branch)
        if within(self.focus):
            old, self.focus = self.focus, None
            if hasattr(old, "cancel_edit"):
                old.cancel_edit()
        for pointer, (node, button) in tuple(self.captures.items()):
            if within(node):
                self.cancel_pointer(pointer)
        for key, node in tuple(self.keys.items()):
            if within(node):
                self.keys[key] = None
                self.call(node, InputEvent("key_cancel", key=key))
        for pair in tuple(self.animations):
            if within(pair[0]) and branch.root is not self.root:
                del self.animations[pair]
        for overlay, anchor, _ in tuple(reversed(self.overlays)):
            if within(anchor) and overlay in self.root.children:
                self.close(overlay)

    def cancel_pointer(self, pointer):
        pair = self.captures.pop(pointer, None)
        self.touches.pop(pointer, None)
        self.clicks.presses.pop(pointer, None)
        dragging = self.drags.cancel(pointer)
        last = self.pointer_events.pop(pointer, None)
        if last:
            event = replace(last, kind="pointer_cancel", clicks=0)
            if pair and not dragging:
                node, button = pair
                self.call(node, replace(event, button=button))
            elif self.streams.get(pointer) == "game" and self._unhandled:
                self._unhandled(event)
        self.streams[pointer] = "cancelled"

    def cancel_all(self):
        self.clicks.reset()
        for pointer in tuple(self.streams):
            self.cancel_pointer(pointer)
        for key, node in tuple(self.keys.items()):
            if node == "game":
                if self._unhandled:
                    self._unhandled(InputEvent("key_cancel", key=key))
            elif node is not None:
                self.call(node, InputEvent("key_cancel", key=key))
            self.keys[key] = None

    def open(self, overlay, anchor=None, *, validate=True):
        if (
            validate
            and self.focus
            and hasattr(self.focus, "finish_edit")
            and not self.focus.finish_edit()
        ):
            return False
        self.cancel_all()
        previous = self.focus
        self.root.add_widget(overlay)
        self.overlays.append((overlay, anchor, previous))
        self._generation += 1
        self.focus = next(iter(self.focus_order()), None)
        return True

    def close(self, overlay=None):
        if not self.overlays:
            return
        if overlay and all(item[0] is not overlay for item in self.overlays):
            return
        while self.overlays:
            top, _, previous = self.overlays.pop()
            self.cancel_all()
            self.root.remove_widget(top)
            self._generation += 1
            self.focus = (
                previous
                if self.active(previous)
                else next(iter(self.focus_order()), None)
            )
            if overlay is None or top is overlay:
                break

    def focus_order(self):
        def visit(node):
            if node.visible and node.enabled:
                if node.focusable:
                    yield node
                for child in node.children:
                    yield from visit(child)

        return visit(self.scope)

    def call(self, node, event, method=None):
        if (
            event.kind == "pointer_down"
            and event.device == "mouse"
            and event.button not in node.mouse_buttons
        ):
            return False
        callback = getattr(node, method or "on_" + event.kind, None)
        return callback(event.local(node, self)) if callback else False

    def route(self, node, event, preview=False):
        if node is None:
            return None
        path = []
        for ancestor in node.ancestors():
            path.append(ancestor)
            if ancestor is self.scope:
                break
        epoch = self._generation
        hooks = [(p, "on_key_preview") for p in reversed(path[1:])] if preview else []
        for part, method in hooks + [(p, None) for p in path]:
            if (
                not self.active(node)
                or epoch != self._generation
                or part not in node.ancestors()
            ):
                return self.scope
            if event.kind == "key_down" and not event.repeat:
                self.keys[event.key] = part
            handled = self.call(part, event, method)
            if handled or epoch != self._generation or not self.active(node):
                return part
        return None

    def pointer(self, e):
        pid = e.pointer
        capture = self.captures.get(pid)
        if (
            capture
            and e.kind in ("pointer_down", "pointer_up")
            and e.button != capture[1]
        ):
            self.clicks.interrupt(pid)
            return True
        if e.kind == "pointer_down" or pid in self.pointer_events:
            self.pointer_events[pid] = e
        try:
            return self.route_pointer(e)
        finally:
            if e.kind in ("pointer_up", "pointer_cancel"):
                self.pointer_events.pop(pid, None)

    def commit_focus(self, target):
        return (
            target is None
            or target is self.focus
            or getattr(target, "cancel_action", False)
            or not hasattr(self.focus, "finish_edit")
            or self.focus.finish_edit()
        )

    def route_pointer(self, e):
        pid = e.pointer
        when = self._elapsed if e.time is None else e.time
        target = self.scope.hit(e.x, e.y)
        if e.device == "mouse":
            self.mouse_position = (e.x, e.y)
            self.update_hover(target)
        if e.kind == "pointer_down":
            if pid in self.captures:
                self.clicks.interrupt(pid)
                return True
            self.keyboard = False
            if self.overlays and not contains(self.scope.bounds, e.x, e.y):
                if getattr(self.scope, "dismiss_outside", False):
                    self.close()
                self.clicks.previous = None
                self.streams[pid] = "cancelled"
                return True
            if target and not self.active(target):
                self.clicks.previous = None
                self.streams[pid] = "ui"
                return True
            if (
                e.device != "touch" or not getattr(target, "allow_scroll", True)
            ) and not self.commit_focus(target):
                self.clicks.previous = None
                self.streams[pid] = "cancelled"
                return True
            e = self.clicks.down(e, target, when)
            self.streams[pid] = "ui"
            if e.device == "touch" and target and getattr(target, "allow_scroll", True):
                views = tuple(
                    w
                    for w in target.ancestors()
                    if hasattr(w, "pan_by") and self.active(w)
                )
                if views:
                    self.touches[pid] = (views, e.x, e.y)
            owner = self.route(target, e)
            if owner or self.overlays:
                return True
            self.streams[pid] = "game"
            return False
        e = self.clicks.track(e, target, when)
        side = self.streams.get(pid)
        if side in ("game", "cancelled"):
            if e.kind in ("pointer_up", "pointer_cancel"):
                self.streams.pop(pid, None)
            return side == "cancelled"
        capture = self.captures.get(pid)
        if e.kind in ("pointer_move", "pointer_up") and self.begin_pan(e):
            return True
        if (
            e.kind == "pointer_up"
            and capture
            and target is capture[0]
            and not self.commit_focus(target)
        ):
            self.cancel_pointer(pid)
            self.streams.pop(pid, None)
            return True
        if e.kind == "pointer_move" and self.drags.move(e, target):
            return True
        if e.kind == "pointer_cancel" and pid in self.drags.pending:
            self.cancel_pointer(pid)
            self.streams.pop(pid, None)
            return True
        if (
            capture
            and e.kind == "pointer_up"
            and e.button == capture[1]
            and self.drags.finish(e, target)
        ):
            self.captures.pop(pid, None)
            self.streams.pop(pid, None)
            return True
        if capture:
            node, button = capture
            if e.kind == "pointer_up" and e.button != button:
                return True
            if e.kind in ("pointer_up", "pointer_cancel"):
                self.captures.pop(pid, None)
                self.streams.pop(pid, None)
                self.touches.pop(pid, None)
            self.call(node, e)
            return True
        if e.kind in ("pointer_up", "pointer_cancel"):
            self.streams.pop(pid, None)
            self.touches.pop(pid, None)
        return bool(self.route(target, e)) or side == "ui" or bool(self.overlays)

    def begin_pan(self, event):
        pid = event.pointer
        if pid not in self.touches:
            return False
        views, x, y = self.touches[pid]
        dx, dy = x - event.x, y - event.y
        if max(abs(dx), abs(dy)) < DRAG_DISTANCE:
            return False
        scroll = next((w for w in views if self.active(w) and w.can_pan(dx, dy)), None)
        if scroll is None:
            return False
        self.cancel_pointer(pid)
        scroll.pan_by(dx, dy)
        if event.kind == "pointer_move":
            self.pointer_events[pid] = event
            self.streams[pid] = "ui"
            self.grab(pid, scroll, event.button)
            scroll.start_pan(event.local(scroll, self))
        else:
            self.streams.pop(pid, None)
        return True

    def update_hover(self, target):
        path = tuple(w for w in target.ancestors() if self.active(w)) if target else ()
        previous = self._hover_path
        if previous == path:
            return
        self._hover_path = path
        self.hover = path[0] if path else None
        x, y = self.mouse_position
        for node in previous:
            if node not in path:
                self.call(node, InputEvent("pointer_leave", x=x, y=y))
        for node in reversed(path):
            if node not in previous and self.active(node):
                self.call(node, InputEvent("pointer_enter", x=x, y=y))

    def settle(self):
        self.root.arrange()
        for overlay, anchor, _ in tuple(reversed(self.overlays)):
            if anchor is not None and getattr(overlay, "dismiss_outside", False):
                _, _, w, h = anchor.visible_bounds
                if not w or not h or anchor.root is not self.root:
                    self.close(overlay)

    def finish_edits(self):
        def walk(node):
            if node.visible and node.enabled:
                if hasattr(node, "finish_edit"):
                    yield node
                for child in node.children:
                    yield from walk(child)

        editing = list(walk(self.scope))
        for node in editing:
            if hasattr(node, "validate_edit") and not node.validate_edit():
                node.request_focus()
                return False
        return all(node.finish_edit() for node in editing)

    def dispatch(self, e):
        if e.kind in ("close_request", "restart_request"):
            return bool(self.call(self.root, e))
        if e.kind in ("key_down", "wheel", "mouse_leave"):
            self.clicks.previous = None
        if e.kind == "key_down" and e.key == pyxel.KEY_ESCAPE and self.drags.pending:
            for pointer in tuple(self.drags.pending):
                self.cancel_pointer(pointer)
            self.keys[e.key] = None
            return True
        if e.kind in ("cancel", "mouse_leave"):
            self.update_hover(None)
            self.mouse_position = None
            if e.kind == "cancel":
                self.cancel_all()
            return True
        if e.kind.startswith("pointer_"):
            return self.pointer(e)
        if e.kind == "wheel":
            target = self.scope.hit(e.x, e.y)
            return bool(self.route(target, e)) or bool(self.overlays)
        if e.kind == "key_up" and e.key not in self.keys:
            return bool(self.overlays)
        if e.kind == "key_up" or (
            e.kind == "key_down" and e.repeat and e.key in self.keys
        ):
            owner = self.keys.get(e.key)
            if e.kind == "key_up":
                self.keys.pop(e.key, None)
            if owner == "game":
                return False
            if owner and self.active(owner):
                self.call(owner, e)
            return True
        if e.kind == "key_down":
            self.keyboard = True
            owner = self.route(self.focus or self.scope, e, True)
            if not owner and e.key == pyxel.KEY_TAB:
                order = list(self.focus_order())
                if order:
                    step = -1 if e.shift else 1
                    i = (
                        order.index(self.focus)
                        if self.focus in order
                        else (0 if e.shift else -1)
                    )
                    self.set_focus(order[(i + step) % len(order)])
                    owner = self.scope
            if not owner and self.overlays and e.key == pyxel.KEY_ESCAPE:
                owner = self.scope
                self.close()
            self.keys[e.key] = (
                (owner if owner and self.active(owner) else None)
                if owner or self.overlays
                else "game"
            )
            return self.keys[e.key] != "game"
        return bool(self.route(self.focus or self.scope, e)) or bool(self.overlays)

    def connect_input(self):
        if self._host is None:
            from .input import HostInput

            self._host = HostInput(self)

    def disconnect_input(self):
        if self._host:
            self.cancel_all()
            self._host.close()
            self._host = None

    def update(self, events, dt, on_unhandled):
        self._unhandled = on_unhandled
        if events is None:
            self.connect_input()
            events = self._host.read()
        now = monotonic()
        if dt is None:
            dt = max(0, now - self._clock)
        self._clock = now
        self.dt = dt
        self._elapsed += dt
        for e in events:
            self.settle()
            if not self.dispatch(e) and on_unhandled:
                on_unhandled(e)
        self.root.advance(dt)
        from .animation import Animation

        Animation.advance(self, dt)
        self.settle()
        if self.mouse_position is not None:
            self.update_hover(self.scope.hit(*self.mouse_position))
