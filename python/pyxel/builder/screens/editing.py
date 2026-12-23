from bisect import insort
from heapq import merge
from itertools import count

import pyxel

from ..parts.chrome import icon_button
from ..ui import Gap, Menu, Panel
from .common import Screen, number

CLIPBOARD_KEYS = {pyxel.KEY_C: "copy", pyxel.KEY_X: "cut", pyxel.KEY_V: "paste"}


# A new edit forks Redo. Retire later changes that depend on any slot
# in a discarded transfer, including sound slots allocated by a song.
def discard_overlaps(slots, *screens, branch=None):
    def changes(screen):
        for target, _, _, change in reversed(screen._redo):
            owner = (
                screen
                if isinstance(screen, BankScreen)
                else screen.app.screens[target[0]]
            )
            fork = branch and branch.includes_edit(owner, change)
            yield change, screen.edit_slots(target), fork

    affected = set(slots)
    discarded = set()
    for change, touched, fork in merge(*(changes(screen) for screen in screens)):
        if fork or not affected.isdisjoint(touched):
            affected.update(touched)
            discarded.add(change)
    for screen in screens:
        screen._redo[:] = [entry for entry in screen._redo if entry[3] not in discarded]


# Each editor restores its own kind of change. History belongs to the screen,
# so switching banks keeps edits in the order in which the user made them.
class EditingScreen(Screen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    events = ("edited",)
    _change_ids = count()

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.partner = None
        self.partner_since = 0
        self._undo = []
        self._redo = []
        self._changes_since_save = set()

    @property
    def can_undo(self):
        return self.next_change() is not None

    @property
    def can_redo(self):
        return self.next_change(True) is not None

    @property
    def modified(self):
        return bool(self._changes_since_save)

    def mark_saved(self):
        self._changes_since_save.clear()

    def history_label(self, redo):
        return None

    def history_hint(self, redo):
        return ""

    def history_index(self, stack):
        return -1 if stack and not self.history_hint(stack is self._redo) else None

    def next_change(self, redo=False):
        stack = self._redo if redo else self._undo
        index = self.history_index(stack)
        return stack[index][3] if index is not None else None

    def includes_edit(self, editor, change):
        return editor is self or (
            editor is self.partner and change >= self.partner_since
        )

    def history_screen(self, redo):
        # Keep each import in the history of the editor it came from.
        screen = self
        stack = self._redo if redo else self._undo
        change = stack[-1][3] if stack else None
        importer = self.app.screens.get("import")
        for other in (self.partner, importer):
            if other is None or other is self:
                continue
            if other is importer:
                candidate = importer.next_import(redo)
            else:
                stack = other._redo if redo else other._undo
                candidate = stack[-1][3] if stack else None
                if candidate is not None and candidate < self.partner_since:
                    continue
            if candidate is not None and (
                change is None or (candidate < change if redo else candidate > change)
            ):
                screen, change = other, candidate
        return screen

    def apply_edit(self, target, before, after):
        if before == after:
            return
        self.restore_edit(target, after)
        self.record_edit(target, before, after)

    def record_edit(self, target, before, after):
        change = next(self._change_ids)
        self._undo.append((target, before, after, change))
        self.clear_redo()
        self._notify_edit(target, change, after)

    def discard_redo_since(self, since):
        if since:
            self._redo[:] = [entry for entry in self._redo if entry[3] < since]
        else:
            self._redo.clear()

    def clear_redo(self):
        self.discard_redo_since(0)
        importer = self.app.screens.get("import")
        if importer:
            importer.discard_overlaps((), branch=self)

    def _notify_edit(self, target, change, state):
        self._changes_since_save ^= {change}
        self.dispatch("edited", target)

    def undo(self):
        self._step(self._undo, self._redo, redo=False)

    def redo(self):
        self._step(self._redo, self._undo, redo=True)

    def _step(self, source, destination, *, redo):
        self.cancel_gesture()
        index = self.history_index(source)
        if index is None:
            return
        target, before, after, change = source[index]
        state = after if redo else before
        self.restore_edit(target, state)
        # Independent imports can move between stacks out of order.
        entry = source.pop(index)
        insort(destination, entry, key=lambda item: item[3] if redo else -item[3])
        self._notify_edit(target, change, state)

    def cancel_gesture(self):
        pass

    def deselect(self):
        return False

    def restore_edit(self, target, state):
        raise NotImplementedError

    def shortcut(self, e):
        return False

    # Whether a key goes to shortcut() before the part in focus can take it
    def takes_key(self, e):
        return False

    def release_key(self, e):
        pass


# Bank commands always address the numbered resource, independently of
# the selection clipboard and the focused editing field.
class BankScreen(EditingScreen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self._source_for = None
        self._bank_clipboard = None
        self._clipboard = None
        self.bank_button = icon_button(
            "more", f"COPY, CUT OR PASTE THE WHOLE {self.bank_name}"
        )
        self.bank_button.bind(click=self.__on_bank_menu)

    def inherit_clipboards(self, previous):
        self._bank_clipboard = previous._bank_clipboard
        self._clipboard = previous._clipboard

    def bank_number(self, bank, initial=0):
        last = len(bank) - 1
        self._current_bank = min(initial, last)
        self._positions = {}

        def hint():
            if self.index.focused:
                return f"{self.bank_name} NUMBER. ENTER TO APPLY. ESC TO CANCEL"
            return f"{self.bank_name} NUMBER. CTRL+SHIFT+C/X/V: COPY/CUT/PASTE BANK"

        return number(self._current_bank, last, hint)

    # A bank switch remembers where to resume, never a selection that
    # typing or painting could replace on return.
    def switch_position(self, position):
        self._positions[self._current_bank] = position
        self._current_bank = self.index.value
        return self._positions.pop(self._current_bank, None)

    def forget_positions(self, slots):
        for slot in slots:
            self._positions.pop(slot, None)

    def bank_panel(self, body, *, header, **kw):
        panel = Panel(
            self.bank_name,
            body,
            header=[self.index, self.bank_button, Gap(), *header],
            **kw,
        )
        # Keep the bank controls in the same column on all four screens.
        panel.caption.fixed_width = self.theme.text_width("TILEMAP")
        return panel

    def history_name(self, target, state):
        return self.bank_name

    def history_bank(self, redo):
        # Linked edits can affect a different bank from the one on screen.
        stack = self._redo if redo else self._undo
        if not stack:
            return None
        target = stack[-1][0]
        return target if isinstance(target, int) else target[0]

    def history_label(self, redo):
        target, _, after, _ = (self._redo if redo else self._undo)[-1]
        return f"{self.history_name(target, after)} {self.history_bank(redo)}"

    # Where the next Undo or Redo shows its change: a screen and its slots
    def history_place(self, redo):
        target = (self._redo if redo else self._undo)[-1][0]
        return self.bank_name.lower(), self.edit_slots(target)[:1]

    # Resources on display here, including those edited on another screen
    def shown_slots(self):
        return set(self.edit_slots((self.index.value,)))

    def show_slot(self, slots):
        if self.shown_slots().isdisjoint(slots):
            [(own, _)] = self.edit_slots((self.index.value,))
            banks = [bank for kind, bank in slots if kind == own]
            if banks:
                self.index.value = banks[0]

    # Edits stay in time order across a resource and its source. Each bank
    # keeps its edits on both sides of an import.

    def link_source(self, screen):
        if self.partner is not None:
            self.partner._source_for = None
        self.partner = screen
        if screen is not None:
            self.partner_since = next(self._change_ids)
            screen._source_for = self

    def edit_slots(self, target):
        return [(self.bank_name, target if isinstance(target, int) else target[0])]

    def history_hint(self, redo):
        stack = self._redo if redo else self._undo
        importer = self.app.screens.get("import")
        if importer is None:
            return ""
        if stack:
            target, _, _, change = stack[-1]
            return importer.blocking_import(redo, change, self.edit_slots(target))
        return importer.import_elsewhere(redo, {kind for kind, _ in self.shown_slots()})

    def record_edit(self, target, before, after):
        importer = self.app.screens.get("import")
        if importer:
            importer.discard_overlaps(self.edit_slots(target))
        super().record_edit(target, before, after)

    def clear_redo(self):
        importer = self.app.screens.get("import")
        if importer:
            importer.discard_overlaps((), branch=self)
            if self._source_for:
                importer.discard_overlaps((), branch=self._source_for)
            return
        super().clear_redo()
        # Editing the source branches the combined history, even though
        # Undo inside the source only walks its own edits.
        if self._source_for is not None:
            self._source_for.discard_redo_since(0)
        if self.partner is not None:
            # Earlier, independent drawings can be ahead of linked edits
            # on the redo stack when Undo crossed the start of the visit.
            self.partner.discard_redo_since(self.partner_since)

    def bank_actions(self):
        target = f"{self.bank_name} {self.index.value}"
        return [
            ("copy", f"COPY {target}", "CTRL+SHIFT+C"),
            ("cut", f"CUT {target}", "CTRL+SHIFT+X"),
            ("paste", f"PASTE TO {target}", "CTRL+SHIFT+V"),
        ]

    def __on_bank_menu(self, button):
        self.root._state().finish_drags()
        actions = self.bank_actions()
        menu = Menu([(name, text) for name, text, _ in actions])
        for item, (name, text, hint) in zip(menu.items, actions):
            item.hint = f"{text} ({hint})"
            if name == "paste":
                item.enabled = self._bank_clipboard is not None
        menu.bind(select=lambda _, action: self.edit_bank(action))
        menu.open(button)

    def shortcut(self, e):
        if e.control and not e.alt and e.key in CLIPBOARD_KEYS:
            if e.repeat:
                return True
            if e.shift:
                self.edit_bank(CLIPBOARD_KEYS[e.key])
                return True
        return super().shortcut(e)

    def clipboard_message(self, action, target):
        verb = {"cut": "CUT", "copy": "COPIED", "paste": "PASTED TO"}[action]
        self.show_message(f"{verb} {target}", until_input=True)

    def edit_bank(self, action):
        self.root._state().finish_drags()
        target = f"{self.bank_name} {self.index.value}"
        if action == "paste":
            if self._bank_clipboard is None:
                self.show_message(f"COPY A WHOLE {self.bank_name} FIRST")
            elif self.paste_bank(self._bank_clipboard):
                self.clipboard_message(action, target)
            return
        data = self.bank_data()
        if action == "cut" and not self.clear_bank(data):
            self.show_message(f"NOTHING TO CUT IN {target}")
            return
        self._bank_clipboard = data
        self.clipboard_message(action, target)
