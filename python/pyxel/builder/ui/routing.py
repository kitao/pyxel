from dataclasses import dataclass, replace

import pyxel

from .drawing import Painter
from .events import Event, Pointer
from .icons import draw_cursor
from .input import HostInput

_NAVIGATION_KEYS = (
    pyxel.KEY_UP,
    pyxel.KEY_DOWN,
    pyxel.KEY_LEFT,
    pyxel.KEY_RIGHT,
    pyxel.KEY_TAB,
)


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


# Input, focus, popups, and time of one widget tree. Every pointer contact
# belongs to the widget that accepted its press until the contact ends, even
# outside that widget. Keys go to the focused widget after its ancestors
# preview them, then bubble up. Keys reach only the top popup; pointers also
# reach the transient popups right below it, so a menu and its submenus act as
# one. Whenever a widget stops being shown or enabled, or is detached, whatever
# it owns is cancelled.
class RootState:
    def __init__(self, root):
        self.root = root
        self.layers = []
        self.focus = None
        self.keyboard = False  # Focus moved by keys, so the ring is shown

        self.pointers = {}
        self.ignored = set()  # Contacts whose events reach nobody
        self.pans = {}
        self.drags = {}
        self.keys = {}

        self.hover_path = ()
        self.disabled_hint = ""
        self.hover_point = None
        self.mouse = None
        self.last_click = None

        self.frame = 0
        self.message_text = ""
        self.message_until = 0
        self.clear_on_input = False
        self.message_mouse = None
        self.host = None

    # Scope and liveness

    # Where keys and focus stay: the top popup, or the tree
    @property
    def scope(self):
        return self.layers[-1].popup if self.layers else self.root

    # Where pointers act, top first: the top popup and the transient popups
    # directly below a transient one, or the tree
    @property
    def pointer_scopes(self):
        if not self.layers:
            return [self.root]
        scopes = []
        for layer in reversed(self.layers):
            if scopes and not (scopes[-1].transient and layer.popup.transient):
                break
            scopes.append(layer.popup)
        return scopes

    @property
    def modal(self):
        for layer in reversed(self.layers):
            if not layer.popup.transient:
                return layer.popup
        return None

    def layer_of(self, widget):
        popups = [layer.popup for layer in self.layers]
        for node in widget.ancestors():
            if node in popups:
                return node
        return self.root

    def attached(self, widget):
        return widget is not None and widget.root is self.root

    def alive(self, widget):
        if widget is None or widget.root is not self.root or not widget.active:
            return False
        return self.layer_of(widget) in self.pointer_scopes

    def hit(self, x, y):
        root = self.root
        full = (root.x, root.y, root.width, root.height)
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

    # Offer the event from widget up to its layer; return the taker
    def bubble(self, widget, method, event):
        scope = self.layer_of(widget)
        for node in tuple(widget.ancestors()):
            if not self.alive(node):
                return None
            if self.call(node, method, event):
                return node
            if node is scope:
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

    # Confirm the focused entry before input reaches another widget
    def commit_focus(self, target=None):
        focus = self.focus
        if focus is None or target is focus:
            return True
        if target is not None and focus in target.ancestors():
            return True
        if focus.text_input:
            return self.set_focus(None)
        return focus.commit_edit()

    # Popups

    def open(self, popup, anchor=None, *, preserve_edit=False):
        if not preserve_edit and not self.commit_focus():
            return False
        if popup.parent is not None:
            raise ValueError("Popup is already open or attached")

        self.cancel_all()
        popup.parent = self.root  # Attached above the tree, not a child
        self.layers.append(Layer(popup, anchor, self.focus))
        if not popup.transient:
            self.message("")
        if preserve_edit:
            # Keep the draft and caret while the user decides whether to leave.
            self.focus = None
        else:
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
            self.detach(layer.popup)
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
        self.pans.pop(pid, None)
        drag = self.drags.pop(pid, None)
        if drag and drag.target is not None:
            self._drag_event(drag, drag.target, "on_drag_leave", pointer)
        if pointer is None:
            return

        pointer.cancelled = True
        self._cancel_owner(pointer)
        self.ignored.add(pid)

    def cancel_keys(self):
        for key, owner in tuple(self.keys.items()):
            del self.keys[key]
            if owner is not None and self.attached(owner):
                self.call(owner, "on_key_cancel", Event("key_cancel", key=key))

    def finish_drags(self):
        for pointer in tuple(self.pointers.values()):
            if pointer.owner is not None and self.attached(pointer.owner):
                pointer.owner.finish_drag()

    def cancel_all(self):
        for pid in tuple(self.pointers):
            self.cancel_pointer(pid)
        self.cancel_keys()

    def detach(self, subtree):
        def inside(widget):
            return widget is not None and subtree in widget.ancestors()

        for layer in tuple(reversed(self.layers)):
            if inside(layer.anchor):
                self.close(layer.popup)
        for pid, pointer in tuple(self.pointers.items()):
            if inside(pointer.owner):
                self.cancel_pointer(pid)
        for pid, drag in tuple(self.drags.items()):
            if inside(drag.target):
                old, drag.target = drag.target, None
                self._drag_event(drag, old, "on_drag_leave", self.pointers.get(pid))
        for key, owner in tuple(self.keys.items()):
            if inside(owner):
                del self.keys[key]
                self.call(owner, "on_key_cancel", Event("key_cancel", key=key))
        if inside(self.focus):
            self.focus.cancel_edit()
            self._move_focus(None)
        if self.hover_path and inside(self.hover_path[0]):
            self.update_hover(None)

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

    def _cancel_owner(self, pointer):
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

    # Dispatch

    def dispatch(self, e):
        kind = e.kind
        # Acknowledgements yield to the next action or a new control's hint.
        # Moving content under a stationary pointer does not dismiss them.
        if self.clear_on_input and (
            kind in ("pointer_down", "wheel", "file_drop")
            or (kind == "key_down" and not e.repeat)
        ):
            self.message("")
        if kind in ("pointer_down", "pointer_move", "pointer_up", "pointer_cancel"):
            self.arrange()
            getattr(self, kind)(e)
        elif kind == "wheel":
            self.last_click = None
            self.arrange()
            self.wheel(e)
        elif kind == "key_down":
            self.key_down(e)
        elif kind == "key_up":
            self.key_up(e)
        elif kind in ("text", "composition"):
            self.last_click = None
            if self.focus is not None and self.alive(self.focus):
                self.call(self.focus, "on_" + kind, e)
        elif kind == "file_drop":
            self.arrange()
            self.file_drop(e)
        elif kind == "cancel":
            self.last_click = None
            self.cancel_all()
            self.mouse = None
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
            return  # Another mouse button during a press belongs to nobody
        self.ignored.discard(pid)
        self.keyboard = False
        target = self.hit(e.x, e.y)
        # A touch must not act on a previous mouse hover.
        self.mouse = (e.x, e.y) if e.device == "mouse" else None
        self.update_hover(target if self.mouse else None)
        # A click can put another widget under the pointer. The second press
        # of a double click must not act on it.
        last = self.last_click
        if self._repeats(last, e) and last.widget is not target:
            last.frame = self.frame  # Ignore the rest of a rapid run too
            self.ignored.add(pid)
            return

        pointer = Pointer(
            pid, e.device, e.button, e.x, e.y, self.frame, target, e.x, e.y
        )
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
                self.close(popups[popups.index(layer) + 1])  # Back to that menu
        if not (target is not None and target.cancels_edit) and not self.commit_focus(
            target
        ):
            self.ignored.add(pid)
            return

        if (
            e.device == "touch"
            and target
            and not target.enabled
            and target.disabled_hint
        ):
            self.message(target.disabled_hint, until_input=True)
        pointer.clicks = self._count_clicks(target, e)
        self.pointers[pid] = pointer
        if e.device == "touch" and self._join_pan(pointer):
            return
        e = replace(e, pointer=pointer)
        owner = None
        if target is not None and self.alive(target):
            scope = self.layer_of(target)
            for node in tuple(target.ancestors()):
                accepts = e.device != "mouse" or e.button in node.mouse_buttons
                if accepts:
                    pointer.owner = node
                    if self.call(node, "on_pointer_down", e):
                        owner = node
                        break
                    pointer.owner = None
                if node is scope or not self.alive(target):
                    break

        if self.pointers.get(pid) is not pointer:
            return  # The handler opened a popup or otherwise cancelled the press
        pointer.owner = owner
        drag = self.drags.get(pid)
        if drag is not None and drag.source is not owner:
            del self.drags[pid]

        if e.device == "touch" and (owner is None or owner.yields_to_pan):
            views = [
                node
                for node in (target.ancestors() if target else ())
                if node is not owner and self.alive(node) and node.pannable
            ]
            if views:
                self.pans[pid] = views

    def pointer_move(self, e):
        pid = e.pointer_id
        if e.device == "mouse" and self.mouse != (e.x, e.y):
            self.keyboard = False
            self.mouse = (e.x, e.y)
        pointer = self.pointers.get(pid)
        if pointer is None:
            return

        pointer.x, pointer.y = e.x, e.y
        e = replace(e, pointer=pointer)
        self._take_for_pan(pointer)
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
        self._take_for_pan(pointer)
        del self.pointers[pid]
        self.pans.pop(pid, None)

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
        self.mouse = e.x, e.y
        self._refresh_hover()

    def key_down(self, e):
        self.last_click = None
        if e.repeat:
            # A key cancelled by a popup or screen change stays released.
            owner = self.keys.get(e.key)
            if owner is not None and self.alive(owner):
                self.call(owner, "on_key_down", e)
            return

        if e.key == pyxel.KEY_ESCAPE and self.drags:
            for pid, drag in tuple(self.drags.items()):
                if drag.active:
                    self.cancel_pointer(pid)
            self.keys[e.key] = None
            return

        # A shortcut can use a pointer that moved earlier in this frame.
        self._refresh_hover()

        # A command can change scope and cancel this very key.
        self.keys[e.key] = None
        scope = self.scope
        owner = self._route_key(e)
        if self.scope is not scope and self.layers:
            self.keyboard = True
        if owner is None and e.key == pyxel.KEY_TAB and not e.control:
            self._tab(-1 if e.shift else 1)
            owner = self.scope
        if owner is None and e.key == pyxel.KEY_ESCAPE and self.layers:
            self.layers[-1].popup.dismiss()
            owner = self.root
        if e.key in self.keys and owner is not None and self.alive(owner):
            self.keys[e.key] = owner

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
        if not self.commit_focus():
            return
        target = self.hit(x, y) or self.scope
        # A disabled control cannot take files, but its container still can.
        while target is not self.scope and not target.active:
            target = target.parent
        e = replace(e, screen_x=x, screen_y=y)
        self.bubble(target, "on_file_drop", e)

    # Clicks

    def _repeats(self, last, e):
        theme = self.root.theme
        return (
            last is not None
            and last.device == e.device
            and last.button == e.button
            and self.frame - last.frame <= theme.double_click_frames
            and max(abs(last.x - e.x), abs(last.y - e.y)) < theme.drag_distance
        )

    def _count_clicks(self, target, e):
        last, self.last_click = self.last_click, None
        if self.pointers or target is None:
            return 1  # Overlapping contacts form a chord, not a double tap

        ox, oy = target.screen_origin
        item = target.item_at(e.x - ox, e.y - oy)
        if self._repeats(last, e) and last.widget is target and last.item == item:
            return last.count + 1
        return 1

    def _remember_click(self, pointer, e):
        dx, dy = pointer.moved
        if pointer.cancelled or max(abs(dx), abs(dy)) >= self.root.theme.drag_distance:
            self.last_click = None
            return
        target = self.hit(e.x, e.y)
        if target is None:
            return

        ox, oy = target.screen_origin
        self.last_click = Click(
            widget=target,
            item=target.item_at(e.x - ox, e.y - oy),
            device=pointer.device,
            button=pointer.button,
            frame=self.frame,
            x=pointer.start_x,
            y=pointer.start_y,
            count=pointer.clicks,
        )

    # Touch panning

    # A hold can commit an action before the finger starts moving.
    def prevent_pan(self, pointer_id):
        self.pans.pop(pointer_id, None)

    def _take_for_pan(self, pointer):
        views = self.pans.get(pointer.id)
        if not views:
            return False
        dx, dy = pointer.moved
        if max(abs(dx), abs(dy)) < self.root.theme.drag_distance:
            return False
        del self.pans[pointer.id]
        view = next((v for v in views if self.alive(v) and v.can_pan(-dx, -dy)), None)
        if view is None:
            return False

        self._cancel_owner(pointer)
        self.drags.pop(pointer.id, None)
        pointer.owner = view
        view.begin_pan(pointer)
        return True

    # Two fingers landing together on a widget that keeps its own drags, such
    # as a canvas, move its view. A later one leaves the drag alone. While
    # fingers are moving a view, any other that lands in it joins them.
    def _join_pan(self, pointer):
        if pointer.target is None:
            return False
        for first in tuple(self.pointers.values()):
            if first is pointer or first.device != "touch" or first.target is None:
                continue
            view = first.owner
            if view is not None and view.pannable:
                if view not in pointer.target.ancestors():
                    continue
            else:
                if self.frame - first.frame >= self.root.theme.hold_frames:
                    continue
                view = self._shared_view(first.target, pointer.target)
                if view is None:
                    continue
                self._cancel_owner(first)
                self.pans.pop(first.id, None)
                self.drags.pop(first.id, None)
                first.owner = view
                view.begin_pan(first)
            pointer.owner = view
            view.begin_pan(pointer)
            return True
        return False

    # Either finger may land beside the widget.
    def _shared_view(self, a, b):
        for widget, other in ((a, b), (b, a)):
            if not widget.yields_to_pan:
                view = next((v for v in widget.ancestors() if v.pannable), None)
                if view is not None and other in (widget, view):
                    return view
        return None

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
            self.pans.pop(pointer.id, None)
            self._cancel_owner(pointer)
            pointer.owner = None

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

    # Hover, status text, and the pointer shape

    def _refresh_hover(self):
        if self.mouse:
            self.arrange()
            self.update_hover(self.hit(*self.mouse))

    # Tell the widgets under the mouse that it entered, moved over, or left them
    def update_hover(self, target):
        self.disabled_hint = (
            target.disabled_hint if target and not target.enabled else ""
        )
        path = tuple(n for n in target.ancestors() if self.alive(n)) if target else ()
        old = self.hover_path
        # Scrolling or zooming can move content under a stationary pointer.
        point = self.mouse, tuple(node.screen_rect for node in path)
        if old == path and self.hover_point == point:
            return
        if (
            self.clear_on_input
            and self.message_mouse != self.mouse
            and target is not self.hover
        ):
            self.message("")
        self.hover_path, self.hover_point = path, point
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
        for node in path:
            if self.attached(node):
                self.call(
                    node,
                    "on_pointer_hover",
                    Event("pointer_hover", screen_x=x, screen_y=y),
                )

    @property
    def hover(self):
        return self.hover_path[0] if self.hover_path else None

    def status_text(self):
        focus = self.focus
        if focus is not None and self.alive(focus):
            alert = focus.alert()
            if alert:
                return alert
        if self.message_text and self.frame < self.message_until:
            return self.message_text
        # A captured drag can scroll past the edge onto another control.
        for pointer in self.pointers.values():
            if pointer.owner is not None and (hint := pointer.owner.drag_hint(pointer)):
                return hint
        if self.keyboard and self.alive(focus):
            return focus.focus_hint()
        if self.mouse is None:
            return ""

        if self.disabled_hint:
            return self.disabled_hint
        x, y = self.mouse
        for node in self.hover_path:
            ox, oy = node.screen_origin
            text = node.hint_at(x - ox, y - oy)
            if text:
                return text
        return ""

    def message(self, text, frames=None, *, until_input=False):
        self.clear_on_input = until_input
        self.message_mouse = self.mouse
        self.message_text = text
        self.message_until = self.frame + (
            self.root.theme.message_frames if frames is None else frames
        )

    def pointer_shape(self):
        for pointer in self.pointers.values():
            if pointer.device == "mouse" and pointer.owner is not None:
                if pointer.owner not in self.hover_path:
                    return "arrow"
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
                self.host = HostInput()
            events = self.host.read()

        self.frame += 1
        for e in events:
            self.validate()
            self.dispatch(e)

        # Widgets read hover in on_update. Check again after layout in
        # case content moved under a stationary pointer.
        if events:
            self._refresh_hover()
        self.root._advance()
        for layer in tuple(self.layers):
            layer.popup._advance()

        self.arrange()
        self.validate()
        self.update_hover(self.hit(*self.mouse) if self.mouse else None)

    def draw(self, target):
        show_mouse = target is None and self.mouse is not None
        if target is None:
            target = pyxel.screen
        self.arrange()
        root = self.root
        theme = root.theme
        focus = self.focus if self.keyboard and self.alive(self.focus) else None
        g = Painter(target, theme, focus)
        full = (0, 0, target.width, target.height)
        target.camera()

        root._paint(g, root.x, root.y, full, 1.0, theme)
        modal = self.modal
        for layer in self.layers:
            popup = layer.popup
            if popup is modal:
                g.begin(root.x, root.y, full, 1.0, theme)
                root.on_draw_modal(g)
                g.end()
            popup._paint(g, root.x + popup.x, root.y + popup.y, full, 1.0, theme)

        for pid, drag in self.drags.items():
            pointer = self.pointers.get(pid)
            if drag.active and drag.paint and pointer:
                g.begin(0, 0, full, 1.0, theme)
                drag.paint(g, pointer.x, pointer.y)
                g.end()

        target.clip()
        if show_mouse:
            draw_cursor(target, self.pointer_shape() or "arrow", *self.mouse)
