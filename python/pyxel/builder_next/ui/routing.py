from dataclasses import dataclass, replace

import pyxel

from .drawing import Painter
from .events import Event, Pointer
from .widget import intersect


@dataclass
class Layer:
    popup: object
    anchor: object
    previous_focus: object


@dataclass
class Drag:
    source: object
    data: object
    paint: object
    active: bool = False
    target: object = None


@dataclass
class Click:
    widget: object
    item: object
    device: str
    button: int
    frame: int
    x: int
    y: int
    count: int


class RootState:
    """Input, focus, popups, and time of one widget tree.

    Every pointer contact belongs to the widget that accepted its press until
    the contact ends, even outside that widget. Keys go to the focused widget
    after its ancestors preview them, then bubble up. Keys reach only the top
    popup; pointers also reach the transient popups right below it, so a menu
    and its submenus act as one. Whenever a widget stops being shown or enabled, or is detached,
    whatever it owns is cancelled.
    """

    def __init__(self, root):
        self.root = root
        self.layers = []
        self.focus = None
        self.keyboard = False  # focus moved by keys, so the ring is shown
        self.pointers = {}
        self.ignored = set()  # contacts whose events reach nobody
        self.scrollers = {}
        self.drags = {}
        self.keys = {}
        self.hover_path = ()
        self.mouse = None
        self.last_click = None
        self.frame = 0
        self.animations = []
        self.message_text = ""
        self.message_until = 0
        self.cursor = None
        self.applied_cursor = None
        self.host = None

    # Scope and liveness

    @property
    def scope(self):
        """Where keys and focus stay: the top popup, or the tree."""
        return self.layers[-1].popup if self.layers else self.root

    @property
    def pointer_scopes(self):
        """Where pointers act, top first: the top popup and the transient
        popups directly below a transient one, or the tree."""
        if not self.layers:
            return [self.root]
        scopes = []
        for layer in reversed(self.layers):
            if scopes and not (scopes[-1].transient and layer.popup.transient):
                break
            scopes.append(layer.popup)
        return scopes

    def layer_of(self, widget):
        """The popup that holds the widget, or the tree's root."""
        popups = [layer.popup for layer in self.layers]
        for node in widget.ancestors():
            if node in popups:
                return node
        return self.root

    def attached(self, widget):
        return widget is not None and widget.root is self.root

    def alive(self, widget):
        """Whether the widget can take input now: shown, enabled, and in a
        popup or tree that pointers reach."""
        if widget is None or widget.root is not self.root:
            return False
        for node in widget.ancestors():
            if not node.visible or not node.enabled:
                return False
        return self.layer_of(widget) in self.pointer_scopes

    def hit(self, x, y):
        root = self.root
        full = (0, 0, pyxel.width, pyxel.height)
        if not self.layers:
            return root._hit(x, y, root.x, root.y, full)
        for popup in self.pointer_scopes:
            target = popup._hit(x, y, root.x + popup.x, root.y + popup.y, full)
            if target is not None:
                return target
        return None

    def arrange(self):
        self.root.arrange()
        for layer in self.layers:
            layer.popup.arrange()

    # Calls

    def call(self, widget, method, event):
        return bool(getattr(widget, method)(event.at(widget)))

    def bubble(self, widget, method, event, *, stop_at=None):
        """Offer the event from widget up to its layer; return the taker."""
        scope = self.layer_of(widget)
        for node in tuple(widget.ancestors()):
            if not self.alive(node):
                return None
            if self.call(node, method, event):
                return node
            if node is scope or node is stop_at:
                break
        return None

    # Focus

    def set_focus(self, widget):
        if widget is self.focus:
            return True
        if widget is not None and (not widget.focusable or not self.alive(widget)):
            return False
        old = self.focus
        if old is not None and self.attached(old) and not old.commit_edit():
            return False
        self._move_focus(widget)
        return True

    def _move_focus(self, widget):
        old, self.focus = self.focus, widget
        if old is not None:
            old.on_blur()
        if widget is not None:
            if self.keyboard:
                widget.scroll_into_view()
            widget.on_focus()

    def focus_order(self):
        def visit(node):
            if node.visible and node.enabled:
                if node.focusable:
                    yield node
                for child in node.children:
                    yield from visit(child)

        return list(visit(self.scope))

    def commit_focus(self, target=None):
        """Confirm the focused entry before input reaches another widget."""
        focus = self.focus
        if focus is None or target is focus:
            return True
        if target is not None and focus in target.ancestors():
            return True
        return focus.commit_edit()

    # Popups

    def open(self, popup, anchor=None):
        if not self.commit_focus():
            return False
        if popup.parent is not None:
            raise ValueError("Popup is already open or attached")
        self.cancel_all()
        popup.parent = self.root  # attached above the tree, not a child
        self.layers.append(Layer(popup, anchor, self.focus))
        self._move_focus(None)
        self.arrange()
        order = self.focus_order()
        if order:
            self._move_focus(popup.initial_focus() or order[0])
        return True

    def close(self, popup):
        if all(layer.popup is not popup for layer in self.layers):
            return
        while self.layers:
            layer = self.layers.pop()
            self.cancel_all()
            if self.focus is not None:
                self.focus.cancel_edit()
            self._move_focus(None)
            layer.popup.parent = None
            previous = layer.previous_focus
            if previous is not None and self.alive(previous):
                self._move_focus(previous)
            layer.popup.on_close()
            if layer.popup is popup:
                break

    # Cancellation

    def cancel_pointer(self, pid):
        pointer = self.pointers.pop(pid, None)
        self.scrollers.pop(pid, None)
        drag = self.drags.pop(pid, None)
        if drag and drag.target is not None:
            self._drag_event(drag, drag.target, "on_drag_leave", pointer)
        if pointer is None:
            return
        pointer.cancelled = True
        owner = pointer.owner
        if owner is not None and self.attached(owner):
            event = Event(
                "pointer_cancel",
                screen_x=pointer.x,
                screen_y=pointer.y,
                pointer=pointer,
                device=pointer.device,
                button=pointer.button,
            )
            self.call(owner, "on_pointer_cancel", event)
        self.ignored.add(pid)

    def cancel_keys(self):
        for key, owner in tuple(self.keys.items()):
            del self.keys[key]
            if owner is not None and self.attached(owner):
                self.call(owner, "on_key_cancel", Event("key_cancel", key=key))

    def cancel_all(self):
        self.last_click = None
        for pid in tuple(self.pointers):
            self.cancel_pointer(pid)
        self.cancel_keys()

    def validate(self):
        for pid, pointer in tuple(self.pointers.items()):
            if pointer.owner is not None and not self.alive(pointer.owner):
                self.cancel_pointer(pid)
        for pid, drag in tuple(self.drags.items()):
            if drag.target is not None and not self.alive(drag.target):
                old, drag.target = drag.target, None
                self._drag_event(drag, old, "on_drag_leave", self.pointers.get(pid))
        for key, owner in tuple(self.keys.items()):
            if owner is not None and not self.alive(owner):
                del self.keys[key]
                if self.attached(owner):
                    self.call(owner, "on_key_cancel", Event("key_cancel", key=key))
        if self.focus is not None and not self.alive(self.focus):
            focus = self.focus
            self._move_focus(None)
            if self.attached(focus):
                focus.cancel_edit()
        for layer in tuple(reversed(self.layers)):
            anchor = layer.anchor
            if anchor is not None and (not self.attached(anchor) or not anchor.shown):
                self.close(layer.popup)

    # Dispatch

    def dispatch(self, e):
        kind = e.kind
        if kind in ("pointer_down", "pointer_move", "pointer_up", "pointer_cancel"):
            self.arrange()
            getattr(self, kind)(e)
        elif kind == "wheel":
            self.arrange()
            self.wheel(e)
        elif kind == "key_down":
            self.key_down(e)
        elif kind == "key_up":
            self.key_up(e)
        elif kind in ("text", "composition"):
            if self.focus is not None and self.alive(self.focus):
                self.call(self.focus, "on_" + kind, e)
        elif kind == "file_drop":
            self.arrange()
            self.file_drop(e)
        elif kind == "cancel":
            self.cancel_all()
            self.update_hover(None)
        elif kind == "mouse_leave":
            self.mouse = None
            self.update_hover(None)
        elif kind in ("close_request", "restart_request"):
            handled = self.call(self.root, "on_" + kind, e)
            if kind == "close_request" and not handled:
                pyxel.quit()

    def pointer_down(self, e):
        pid = e.pointer_id
        if pid in self.pointers:
            return  # another mouse button during a press belongs to nobody
        self.ignored.discard(pid)
        self.keyboard = False
        if e.device == "mouse":
            self.mouse = (e.x, e.y)
        target = self.hit(e.x, e.y)
        pointer = Pointer(pid, e.device, e.button, e.x, e.y, e.x, e.y)
        if self.layers and target is None:
            scopes = self.pointer_scopes
            if scopes[-1].transient:
                self.close(scopes[-1])
            self.last_click = None
            self.ignored.add(pid)
            return
        if self.layers and target is not None:
            layer = self.layer_of(target)
            popups = [entry.popup for entry in self.layers]
            if layer is not popups[-1]:
                self.close(popups[popups.index(layer) + 1])  # back to that menu
        if not self.commit_focus(target):
            self.ignored.add(pid)
            return
        pointer.clicks = self._count_clicks(target, e)
        self.pointers[pid] = pointer
        e = replace(e, pointer=pointer)
        owner = None
        if target is not None and self.alive(target):
            scope = self.layer_of(target)
            for node in tuple(target.ancestors()):
                accepts = e.device != "mouse" or e.button in node.mouse_buttons
                if accepts and self.call(node, "on_pointer_down", e):
                    owner = node
                    break
                if node is scope or not self.alive(target):
                    break
        if self.pointers.get(pid) is not pointer:
            return  # the handler opened a popup or otherwise cancelled the press
        pointer.owner = owner
        drag = self.drags.get(pid)
        if drag is not None and drag.source is not owner:
            del self.drags[pid]
        if e.device == "touch" and (owner is None or owner.yields_to_scroll):
            views = [
                node
                for node in (target.ancestors() if target else ())
                if node is not owner and self.alive(node) and node.pannable
            ]
            if views:
                self.scrollers[pid] = views

    def pointer_move(self, e):
        pid = e.pointer_id
        if e.device == "mouse":
            self.mouse = (e.x, e.y)
        pointer = self.pointers.get(pid)
        if pointer is None:
            return
        pointer.x, pointer.y = e.x, e.y
        e = replace(e, pointer=pointer)
        if self._take_for_scroll(pointer):
            return
        drag = self.drags.get(pid)
        if drag is not None and self._move_drag(drag, pointer, e):
            return
        if pointer.owner is not None:
            self.call(pointer.owner, "on_pointer_move", e)

    def pointer_up(self, e):
        pid = e.pointer_id
        if e.device == "mouse":
            self.mouse = (e.x, e.y)
        pointer = self.pointers.get(pid)
        if pointer is None or (e.device == "mouse" and e.button != pointer.button):
            if pid in self.ignored and pointer is None:
                self.ignored.discard(pid)
            return
        pointer.x, pointer.y = e.x, e.y
        e = replace(e, pointer=pointer)
        if self._take_for_scroll(pointer):
            pointer = self.pointers.get(pid)
        del self.pointers[pid]
        self.scrollers.pop(pid, None)
        drag = self.drags.pop(pid, None)
        if drag is not None and drag.active:
            self._finish_drag(drag, pointer, e)
            return
        self._remember_click(pointer, e)
        if pointer.owner is not None and self.attached(pointer.owner):
            self.call(pointer.owner, "on_pointer_up", e)

    def pointer_cancel(self, e):
        self.cancel_pointer(e.pointer_id)
        self.ignored.discard(e.pointer_id)

    def wheel(self, e):
        target = self.hit(e.x, e.y)
        if target is None or not self.commit_focus(target):
            return
        self.bubble(target, "on_wheel", e)

    def key_down(self, e):
        if e.repeat and e.key in self.keys:
            owner = self.keys[e.key]
            if owner is not None and self.alive(owner):
                self.call(owner, "on_key_down", e)
            return
        if e.key == pyxel.KEY_ESCAPE and self.drags:
            for pid, drag in tuple(self.drags.items()):
                if drag.active:
                    self.cancel_pointer(pid)
            self.keys[e.key] = None
            return
        owner = self._route_key(e)
        if owner is None and e.key == pyxel.KEY_TAB and not e.control:
            self._tab(-1 if e.shift else 1)
            owner = self.scope
        if owner is None and e.key == pyxel.KEY_ESCAPE and self.layers:
            self.layers[-1].popup.dismiss()
            owner = self.root
        self.keys[e.key] = owner if owner is not None and self.alive(owner) else None

    def _route_key(self, e):
        scope = self.scope
        target = self.focus if self.alive(self.focus) else scope
        path = []
        for node in target.ancestors():
            path.append(node)
            if node is scope:
                break
        for node in reversed(path[1:]):
            if not self.alive(target):
                return None
            if self.call(node, "on_key_preview", e):
                return node
        for node in path:
            if not self.alive(node):
                return None
            if node is not self.focus and e.control and not self.commit_focus():
                return node  # an invalid entry keeps shortcuts from acting elsewhere
            if self.call(node, "on_key_down", e):
                if node is self.focus and e.key in _NAVIGATION_KEYS:
                    self.keyboard = True
                return node
        return None

    def key_up(self, e):
        if e.key not in self.keys:
            return
        owner = self.keys.pop(e.key)
        if owner is not None and self.alive(owner):
            self.call(owner, "on_key_up", e)

    def _tab(self, step):
        order = self.focus_order()
        if not order:
            return
        if self.focus in order:
            index = (order.index(self.focus) + step) % len(order)
        else:
            index = 0 if step > 0 else -1
        self.keyboard = True
        self.set_focus(order[index])

    def file_drop(self, e):
        x, y = self.mouse or (0, 0)
        target = self.hit(x, y) or self.scope
        e = replace(e, screen_x=x, screen_y=y)
        self.bubble(target, "on_file_drop", e)

    # Clicks

    def _count_clicks(self, target, e):
        last, self.last_click = self.last_click, None
        if self.pointers or target is None:
            return 1  # overlapping contacts form a chord, not a double tap
        ox, oy = target.screen_origin
        item = target.item_at(e.x - ox, e.y - oy)
        distance = self.root.theme.drag_distance
        if (
            last is not None
            and last.widget is target
            and last.item == item
            and last.device == e.device
            and last.button == e.button
            and self.frame - last.frame <= self.root.theme.double_click_frames
            and max(abs(last.x - e.x), abs(last.y - e.y)) < distance
        ):
            return last.count + 1
        return 1

    def _remember_click(self, pointer, e):
        distance = self.root.theme.drag_distance
        dx, dy = pointer.moved
        if pointer.cancelled or max(abs(dx), abs(dy)) >= distance:
            self.last_click = None
            return
        target = self.hit(e.x, e.y)
        if target is None:
            return
        ox, oy = target.screen_origin
        self.last_click = Click(
            target,
            target.item_at(e.x - ox, e.y - oy),
            pointer.device,
            pointer.button,
            self.frame,
            pointer.start_x,
            pointer.start_y,
            pointer.clicks,
        )

    # Touch scrolling

    def _take_for_scroll(self, pointer):
        views = self.scrollers.get(pointer.id)
        if not views:
            return False
        dx, dy = pointer.moved
        if max(abs(dx), abs(dy)) < self.root.theme.drag_distance:
            return False
        del self.scrollers[pointer.id]
        view = next((v for v in views if self.alive(v) and v.can_pan(-dx, -dy)), None)
        if view is None:
            return False
        owner = pointer.owner
        if owner is not None and self.attached(owner):
            event = Event(
                "pointer_cancel",
                screen_x=pointer.x,
                screen_y=pointer.y,
                pointer=pointer,
                device=pointer.device,
                button=pointer.button,
            )
            self.call(owner, "on_pointer_cancel", event)
        self.drags.pop(pointer.id, None)
        pointer.owner = view
        view.begin_pan(pointer)
        return True

    # Drag and drop

    def offer_drag(self, pointer, source, data, paint=None):
        # During the press the owner is not settled yet; pointer_down checks it
        if self.pointers.get(pointer.id) is pointer and pointer.owner in (None, source):
            self.drags[pointer.id] = Drag(source, data, paint)

    def _drag_event(self, drag, widget, method, pointer):
        x, y = (pointer.x, pointer.y) if pointer else (0, 0)
        event = Event(
            method[3:],
            screen_x=x,
            screen_y=y,
            pointer=pointer,
            data=drag.data,
            source=drag.source,
        )
        return self.call(widget, method, event)

    def _move_drag(self, drag, pointer, e):
        if not drag.active:
            ox, oy = drag.source.screen_origin
            dx, dy = pointer.moved
            if max(abs(dx), abs(dy)) < self.root.theme.drag_distance or (
                drag.source.contains(e.x - ox, e.y - oy)
            ):
                return False
            drag.active = True
            self.scrollers.pop(pointer.id, None)
            owner, pointer.owner = pointer.owner, None
            if owner is not None:
                self.call(owner, "on_pointer_cancel", replace(e, kind="pointer_cancel"))
        target = None
        hit = self.hit(e.x, e.y)
        for node in hit.ancestors() if hit else ():
            if not self.alive(node):
                break
            if self._drag_event(drag, node, "on_drag_over", pointer):
                target = node
                break
            if node is self.layer_of(hit):
                break
        if drag.target is not target:
            if drag.target is not None:
                self._drag_event(drag, drag.target, "on_drag_leave", pointer)
            drag.target = target
        return True

    def _finish_drag(self, drag, pointer, e):
        self._move_drag(drag, pointer, e)
        target = drag.target
        if target is not None:
            try:
                if self.alive(target):
                    self._drag_event(drag, target, "on_drop", pointer)
            finally:
                self._drag_event(drag, target, "on_drag_leave", pointer)

    # Hover, hints, and the pointer shape

    def update_hover(self, target):
        path = tuple(n for n in target.ancestors() if self.alive(n)) if target else ()
        old = self.hover_path
        if old == path:
            return
        self.hover_path = path
        x, y = self.mouse or (0, 0)
        for node in old:
            if node not in path and self.attached(node):
                self.call(
                    node,
                    "on_pointer_leave",
                    Event("pointer_leave", screen_x=x, screen_y=y),
                )
        for node in reversed(path):
            if node not in old:
                self.call(
                    node,
                    "on_pointer_enter",
                    Event("pointer_enter", screen_x=x, screen_y=y),
                )

    @property
    def hover(self):
        return self.hover_path[0] if self.hover_path else None

    def hint(self):
        """The status text: a focused entry's alert, a message, or the hover hint."""
        focus = self.focus
        if focus is not None and self.alive(focus):
            alert = focus.alert()
            if alert:
                return alert
        if self.message_text and self.frame < self.message_until:
            return self.message_text
        if self.mouse is None:
            return ""
        x, y = self.mouse
        for node in self.hover_path:
            ox, oy = node.screen_origin
            text = node.hint_at(x - ox, y - oy)
            if text:
                return text
        return ""

    def message(self, text, frames=None):
        self.message_text = text
        self.message_until = self.frame + (
            self.root.theme.message_frames if frames is None else frames
        )

    def pointer_shape(self):
        for pointer in self.pointers.values():
            if pointer.device == "mouse" and pointer.owner is not None:
                ox, oy = pointer.owner.screen_origin
                return pointer.owner.cursor_at(pointer.x - ox, pointer.y - oy)
        if self.mouse is None:
            return None
        x, y = self.mouse
        for node in self.hover_path:
            ox, oy = node.screen_origin
            shape = node.cursor_at(x - ox, y - oy)
            if shape:
                return shape
        return None

    # Frame

    def update(self, events):
        if events is None:
            if self.host is None:
                from .input import HostInput

                self.host = HostInput()
            events = self.host.read()
        self.frame += 1
        for e in events:
            self.validate()
            self.dispatch(e)
        self.root._advance()
        for layer in tuple(self.layers):
            layer.popup._advance()
        from .animation import advance

        advance(self)
        self.arrange()
        self.validate()
        self.update_hover(self.hit(*self.mouse) if self.mouse else None)

    def draw(self, target):
        self.arrange()
        root = self.root
        theme = root.theme
        g = Painter(target, theme)
        full = (0, 0, target.width, target.height)
        target.camera()
        root._paint(g, root.x, root.y, full, 1.0, theme)
        for layer in self.layers:
            popup = layer.popup
            popup._paint(g, root.x + popup.x, root.y + popup.y, full, 1.0, theme)
        focus = self.focus
        if self.keyboard and focus is not None and self.alive(focus):
            self._draw_focus_ring(g, focus)
        for pid, drag in self.drags.items():
            pointer = self.pointers.get(pid)
            if drag.active and drag.paint and pointer:
                g.begin(0, 0, full, 1.0, theme)
                drag.paint(g, pointer.x, pointer.y)
                g.end()
        target.clip()
        self._apply_cursor()

    def _draw_focus_ring(self, g, focus):
        clip = (0, 0, g.target.width, g.target.height)
        for node in reversed(tuple(focus.ancestors())):
            if node.clips_children and node is not focus:
                clip = intersect(clip, node.screen_rect)
        fx, fy, fw, fh = focus.focus_rect()
        ox, oy = focus.screen_origin
        theme = focus.theme
        g.begin(ox, oy, clip, 1.0, theme)
        g.frame(fx - 1, fy - 1, fw + 2, fh + 2, theme.accent, None, 2)
        g.end()

    def _apply_cursor(self):
        from .icons import CURSORS

        shape = self.pointer_shape() or "arrow"
        if shape != self.applied_cursor and shape in CURSORS:
            pyxel.cursor.set(0, 0, CURSORS[shape])
            self.applied_cursor = shape


_NAVIGATION_KEYS = (
    pyxel.KEY_UP,
    pyxel.KEY_DOWN,
    pyxel.KEY_LEFT,
    pyxel.KEY_RIGHT,
    pyxel.KEY_TAB,
)
