from .common import Screen


# Each editor restores its own kind of change. History belongs to the screen,
# so switching banks keeps edits in the order in which the user made them.
class EditingScreen(Screen):
    # Variables:
    #   none
    #
    # Events:
    #   edited (target)

    events = ("edited",)

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self._undo = []
        self._redo = []
        self._changes_since_save = set()

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def modified(self):
        return bool(self._changes_since_save)

    def mark_saved(self):
        self._changes_since_save.clear()

    def next_change(self, redo=False):
        stack = self._redo if redo else self._undo
        return stack[-1][3] if stack else None

    def apply_edit(self, target, before, after):
        if before == after:
            return
        self.restore_edit(target, after)
        change = object()
        self._undo.append((target, before, after, change))
        self._redo.clear()
        self._changes_since_save.add(change)
        self.dispatch("edited", target)

    def undo(self):
        self.cancel_gesture()
        if self._undo:
            target, before, _, change = self._undo[-1]
            self.restore_edit(target, before)
            self._changes_since_save ^= {change}
            self._redo.append(self._undo.pop())
            self.dispatch("edited", target)

    def redo(self):
        self.cancel_gesture()
        if self._redo:
            target, _, after, change = self._redo[-1]
            self.restore_edit(target, after)
            self._changes_since_save ^= {change}
            self._undo.append(self._redo.pop())
            self.dispatch("edited", target)

    def discard_edits(self, matches):
        # Import can retire a bank's history while its edits still differ
        # from the saved file. Retiring an entry does not undo its change.
        self._undo[:] = [e for e in self._undo if not matches(e[0])]
        self._redo[:] = [e for e in self._redo if not matches(e[0])]

    def cancel_gesture(self):
        pass

    def restore_edit(self, target, state):
        raise NotImplementedError

    def shortcut(self, e):
        return False

    # Whether a key goes to shortcut() before the part in focus can take it
    def takes_key(self, e):
        return False

    def release_key(self, e):
        pass
