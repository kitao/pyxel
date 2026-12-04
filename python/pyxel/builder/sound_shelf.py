import pyxel

from .components import Well, label
from .ui import Panel, ScrollBar, ScrollView, SelectionGrid

TONE_COLORS = (3, 2, 8, 4)


def contour(c, sound, x, y, w, h, selected=False):
    notes = list(sound.notes)
    pitched = [n for n in notes if n >= 0]
    if not pitched:
        if notes:
            c.line(x, y + h // 2, x + w - 1, y + h // 2, 13)
        return
    low, high = min(pitched), max(pitched)
    tones = list(sound.tones) or [0]
    for i, n in enumerate(notes):
        if n >= 0:
            u = x + i * w // len(notes)
            v = y + h - 1 - (n - low) * (h - 1) // max(1, high - low)
            c.rect(
                u,
                v,
                max(1, (i + 1) * w // len(notes) - i * w // len(notes)),
                1,
                7 if selected else TONE_COLORS[tones[i % len(tones)] % 4],
            )


class SoundShelf(Panel):
    def __init__(self, *, current, usage):
        super().__init__(
            0, 0, 472, 112, title="Sounds", collapsible=True, name="Sounds"
        )
        self.usage = usage
        self.highlight_selection = current is not None
        self.used = set()
        self.usage_label = label(self.header, 33, 4, "", width=150, color=5)
        well = self.body.add_widget(Well(11, 4, 450, 82))
        self.view = well.add_widget(ScrollView(1, 1, 448, 80))
        self.scrollbar = self.body.add_widget(ScrollBar(459, 4, 6, 82, view=self.view))
        self.grid = self.view.add_widget(
            SelectionGrid(
                0,
                0,
                448,
                80,
                items=range(len(pyxel.sounds)),
                columns=16,
                cell_width=28,
                cell_height=20,
                paint=self.sound_cell,
                name="Sound shelf",
            )
        )
        self.grid.value = current
        self.grid.bind(on_select=self.reveal)

    def set_used(self, sounds):
        self.used = sounds
        self.usage_label.text = f"{len(sounds)} USED IN {self.usage}"

    def refresh_counts(self):
        rows = (len(pyxel.sounds) + 15) // 16
        cell = 20 if rows <= 4 else 11
        shown = min(rows, 8)
        self.grid.items = tuple(range(len(pyxel.sounds)))
        if self.grid.value not in self.grid.items:
            self.grid.value = None
        self.grid.cell_height = cell
        self.grid.height = self.view.content_height = rows * cell
        self.view.height = shown * cell
        self.scrollbar.visible = rows > shown
        self.scrollbar.height = self.view.parent.height = shown * cell + 2
        self.view.parent.x = (self.width - 450 - (8 if rows > shown else 0)) // 2
        self.scrollbar.x = self.view.parent.x + 452
        self.expanded_height = shown * cell + 32
        self.view.scroll_to(0, self.view.scroll_y)

    def reveal(self, _, value):
        top = (value // 16) * self.grid.cell_height
        self.view.scroll_to(
            0,
            min(
                top,
                max(self.view.scroll_y, top + self.grid.cell_height - self.view.height),
            ),
        )

    def sound_cell(self, c, k, x, y, w, h, sel):
        sel = sel and self.highlight_selection
        snd = pyxel.sounds[k]
        empty = not snd.notes
        c.frame(
            x + 1, y + 1, w - 2, h - 2, 1 if sel else 7, 13 if empty and not sel else 1
        )
        c.text(x + 4, y + 4, f"{k:02d}", 7 if sel else 13 if empty else 1)
        if k in self.used:
            c.rect(x + w - 7, y + 4, 3, 3, 7 if sel else 12)
        if h == 20:
            contour(c, snd, x + 4, y + 10, w - 8, 6, sel)
