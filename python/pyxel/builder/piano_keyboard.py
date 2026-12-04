import pyxel

from .ui import Widget

BLACK_KEYS = (1, 3, 6, 8, 10)
WHITE_NOTES = tuple(n for n in range(12, 48) if n % 12 not in BLACK_KEYS)


class PianoKeyboard(Widget):
    """Keys alongside the sound roll, or a horizontal keyboard for auditioning a tone."""

    interactive = focusable = True
    allow_scroll = False

    def __init__(self, x, y, width, height, *, roll=None, test_note=None):
        super().__init__(x, y, width, height, name="Piano")
        self.roll = roll
        self.test_note = test_note
        self.tone = 0
        self.notes = {}
        self.voices = {}

    @property
    def top(self):
        return 59 - self.roll.scroll_y // 4

    def pitch(self, x, y):
        if self.roll is not None:
            lowest = max(0, self.top - self.height // 4 + 1)
            return max(lowest, min(self.top, self.top - y // 4))
        if 0 <= y < 16:
            for i, note in enumerate(WHITE_NOTES):
                left = (i + 1) * 12 - 3
                if (note + 1) % 12 in BLACK_KEYS and left <= x < left + 7:
                    return note + 1
        return WHITE_NOTES[max(0, min(len(WHITE_NOTES) - 1, x // 12))]

    def _press(self, event):
        note = self.pitch(event.x, event.y)
        if self.notes.get(event.pointer) != note:
            if self.roll is None:
                self.test_note = note
            self.play_note(event.pointer, note)

    def on_pointer_down(self, event):
        if event.device != "touch" and event.button != pyxel.MOUSE_BUTTON_LEFT:
            return False
        self.request_focus()
        event.grab(self)
        self._press(event)
        return True

    def on_pointer_move(self, event):
        if event.pointer not in self.notes:
            return False
        self._press(event)
        return True

    def on_pointer_up(self, event):
        self.silence(event.pointer)
        return True

    on_pointer_cancel = on_pointer_up

    def play_note(self, owner, note, *, loop=True, volume=4, speed=30):
        self.silence(owner)
        self.notes[owner] = note
        if note < 0:
            return
        for channel in range(len(pyxel.channels)):
            if channel not in self.voices.values():
                sound = pyxel.Sound()
                sound.notes[:] = [note]
                sound.tones[:] = [self.tone]
                sound.volumes[:] = [volume]
                sound.effects[:] = [0]
                sound.speed = speed
                pyxel.play(channel, sound, loop=loop)
                self.voices[owner] = channel
                break

    def silence(self, owner):
        self.notes.pop(owner, None)
        channel = self.voices.pop(owner, None)
        if channel is not None and channel < len(pyxel.channels):
            pyxel.stop(channel)

    def on_draw(self, c):
        lit = set(self.notes.values())
        if self.test_note is not None:
            lit.add(self.test_note)
        if self.roll is not None:
            c.rect(0, 0, 13, self.height, 7)
            for i in range(self.height // 4):
                note = self.top - i
                if note % 12 in BLACK_KEYS:
                    c.rect(0, i * 4, 8, 4, 1)
                if note % 12 == 0:
                    c.line(0, i * 4 + 3, 12, i * 4 + 3, 1)
                if note in lit:
                    c.rect(9, i * 4, 3, 4, 12)
            c.rectb(0, 0, 13, self.height, 1)
        else:
            for i, note in enumerate(WHITE_NOTES):
                c.frame(i * 12, 0, 13, 26, 12 if note in lit else 7)
            for i, note in enumerate(WHITE_NOTES):
                if (note + 1) % 12 in BLACK_KEYS:
                    c.rect((i + 1) * 12 - 3, 0, 7, 16, 12 if note + 1 in lit else 1)
