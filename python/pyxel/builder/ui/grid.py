from typing import NamedTuple

import pyxel

from .controls import ACTIVATE_KEYS, Button
from .layout import Gap, Row
from .properties import Property
from .widget import DEFAULT_THEME, Widget


class CellState(NamedTuple):
    selected: bool
    hot: bool  # Under the pointer
    enabled: bool


# Cells in rows of columns, each painted by paint(g, index, x, y, w, h, state).
# mode="select" picks: a press selects a cell and dragging across others
# selects them (a touch selects on release, so it can pan instead).
# mode="action" acts on mouse press, tap or hold. A touch may still
# become a pan until it starts repeating. Only cells inside
# the clip are painted, so a grid inside a ScrollView can be long.
class CellGrid(Widget):
    # Variables:
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    events = ("activate",)
    selected = Property(None)
    hot = Property(None)
    focusable = True

    def __init__(
        self,
        count,
        columns,
        cell_width,
        cell_height,
        paint,
        *,
        selected=None,
        mode="select",
        rows=None,
        cell_hint=None,
        **kw,
    ):
        super().__init__(**kw)
        self.count, self.columns = count, columns
        self.cell_width, self.cell_height = cell_width, cell_height
        self.paint, self.mode, self.rows = paint, mode, rows
        self.cell_hint = cell_hint
        self.selected = selected
        self._press = None
        self._held_frames = 0

    @property
    def row_count(self):
        if self.rows is not None:
            return self.rows
        return (self.count + self.columns - 1) // self.columns

    def preferred_size(self):
        return self.columns * self.cell_width, self.row_count * self.cell_height

    def cell_at(self, x, y):
        if not self.contains(x, y):
            return None
        column, row = x // self.cell_width, y // self.cell_height
        if column >= self.columns:
            return None
        index = row * self.columns + column
        return index if index < self.count else None

    def cell_rect(self, index):
        row, column = divmod(index, self.columns)
        return (
            column * self.cell_width,
            row * self.cell_height,
            self.cell_width,
            self.cell_height,
        )

    def item_at(self, x, y):
        return self.cell_at(x, y)

    def focus_hint(self):
        return self._hint_for(self.selected)

    def hint_at(self, x, y):
        return self._hint_for(self.cell_at(x, y))

    def _hint_for(self, index):
        if self.cell_hint and index is not None and 0 <= index < self.count:
            return self.cell_hint(index)
        return super().focus_hint()

    def focus_rect(self):
        if self.selected is None:
            return super().focus_rect()
        return self.cell_rect(self.selected)

    def select(self, index):
        if index is not None:
            self.selected = index

    # The cell that the first key press chooses
    def first_choice(self):
        return 0

    def activate(self, index):
        self.dispatch("activate", index)

    def stop_repeat(self):
        self._held_frames = -1

    # Event handlers

    def on_pointer_hover(self, e):
        self.hot = self.cell_at(e.x, e.y)

    def on_pointer_leave(self, e):
        self.hot = None

    def on_pointer_down(self, e):
        if self._press is not None:
            return True

        index = self.cell_at(e.x, e.y)
        self._press = (e.pointer.id, self.selected, index)
        self._held_frames = 0
        if e.device == "touch":
            return True
        if self.mode == "action":
            if index is not None:
                self.activate(index)
        else:
            self.select(index)
            if e.double_click and index is not None:
                self.activate(index)
        return True

    def on_pointer_move(self, e):
        if self._press and self._press[0] == e.pointer.id:
            index = self.cell_at(e.x, e.y)
            if self.mode == "select" and e.device != "touch":
                self.select(index)
            elif self.mode == "action" and index != self._press[2]:
                self.stop_repeat()
        return True

    def on_pointer_up(self, e):
        if self._press and self._press[0] == e.pointer.id:
            index = self.cell_at(e.x, e.y)
            if e.device == "touch" and index is not None and index == self._press[2]:
                if self.mode == "select":
                    self.select(index)
                    if e.double_click:
                        self.activate(index)
                elif 0 <= self._held_frames < self.theme.hold_frames:
                    self.activate(index)
            self._press = None
        return True

    def on_pointer_cancel(self, e):
        if self._press and self._press[0] == e.pointer.id:
            if self.mode == "select":
                self.selected = self._press[1]
            self._press = None
        return True

    def on_key_down(self, e):
        moves = {
            pyxel.KEY_LEFT: -1,
            pyxel.KEY_RIGHT: 1,
            pyxel.KEY_UP: -self.columns,
            pyxel.KEY_DOWN: self.columns,
        }
        if e.key in moves and self.count and not e.control:
            if self.selected is None:
                self.select(self.first_choice())
            else:
                target = self.selected + moves[e.key]
                last_row = (self.count - 1) // self.columns
                if self.selected // self.columns < last_row:
                    target = min(target, self.count - 1)
                if 0 <= target < self.count:
                    self.select(target)
            self.scroll_into_view()
            return True
        if e.key in ACTIVATE_KEYS and self.count and not e.control:
            if self.selected is not None:
                self.activate(self.selected)
                return True
            # Show which cell the next press will use.
            if self.mode == "action":
                self.select(self.first_choice())
                self.scroll_into_view()
                return True
        return False

    def on_update(self):
        if self.mode != "action" or self._press is None or self._held_frames < 0:
            return
        index = self._press[2]
        if index is None:
            return

        theme = self.theme
        self._held_frames += 1
        held = self._held_frames - theme.hold_frames
        if held == 0:
            self.root._state().prevent_pan(self._press[0])
        if held >= 0 and held % theme.repeat_frames == 0:
            self.activate(index)

    # Drawing

    def on_draw(self, g):
        _, clip_y, _, clip_h = g.clip_rect
        first_row = max(0, (clip_y - g.origin[1]) // self.cell_height)
        last_row = min(
            self.row_count, (clip_y + clip_h - g.origin[1]) // self.cell_height + 1
        )

        hot = self.hot
        for row in range(first_row, last_row):
            for column in range(self.columns):
                index = row * self.columns + column
                if self.rows is None and index >= self.count:
                    break
                x, y = column * self.cell_width, row * self.cell_height
                state = CellState(
                    index == self.selected and index < self.count,
                    index == hot,
                    self.enabled,
                )
                self.paint(g, index, x, y, self.cell_width, self.cell_height, state)


# Pick one tool from (name, icon, hint) triples; dragging across picks as it
# goes.
class ToolGroup(CellGrid):
    # Variables:
    #   value
    #
    # Events:
    #   activate (index)

    value = Property(None)
    outset = (0, 0, 0, 1)

    def __init__(self, tools, *, value=None, vertical=True, **kw):
        self.tools = list(tools)
        self.vertical = vertical
        names = [tool[0] for tool in self.tools]
        n = len(names)
        size = DEFAULT_THEME.control_height

        super().__init__(
            n,
            1 if vertical else n,
            size if vertical else size - 1,
            size - 1 if vertical else size,
            self._paint_tool,
            selected=names.index(value) if value in names else None,
            cell_hint=lambda i: self.tools[i][2],
            **kw,
        )

        self.value = value
        self.bind(
            selected=lambda _, i: setattr(
                self, "value", names[i] if i is not None else None
            )
        )
        self.bind(
            value=lambda _, v: setattr(
                self, "selected", names.index(v) if v in names else None
            )
        )

    def preferred_size(self):
        width, height = super().preferred_size()
        return (width, height + 1) if self.vertical else (width + 1, height)

    def _paint_tool(self, g, index, x, y, w, h, state):
        theme = self.theme
        size = w if self.vertical else h
        if index:
            if self.vertical:
                g.hline(1, y, self.width - 2, theme.muted)
            else:
                g.vline(x, 1, self.height - 2, theme.muted)
        icon = self.tools[index][1]
        if state.selected:
            g.rect(
                x + 1,
                y + 1,
                size - 2,
                size - 2,
                theme.ink if state.enabled else theme.muted,
            )
            g.icon_in(x + 1, y + 1, size - 2, size - 2, icon, theme.face, theme.ink)
        else:
            ink = theme.ink if state.enabled else theme.muted
            g.icon_in(x + 1, y + 1, size - 2, size - 2, icon, ink, theme.face)

    def on_draw(self, g):
        theme = self.theme
        if self.enabled:
            g.raised(0, 0, self.width, self.height, theme.face)
        else:
            g.frame(0, 0, self.width, self.height, theme.muted, theme.face, 2)
        super().on_draw(g)


# One framed row of n cells to choose what to draw with. paint(g, index, x, y,
# w, h, state) draws inside a cell; the selection mark is drawn over it unless
# mark=False. Only the first count cells can be chosen.
class Tray(CellGrid):
    # Variables:
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    outset = (0, 0, 0, 0)

    def __init__(
        self,
        n,
        cell,
        paint,
        *,
        count=None,
        mark=True,
        height=DEFAULT_THEME.control_height,
        **kw,
    ):
        self.inner_paint, self.mark = paint, mark
        super().__init__(
            n if count is None else count,
            n,
            cell,
            height,
            self._paint_cell,
            rows=1,
            **kw,
        )

    def preferred_size(self):
        return self.columns * self.cell_width + 1, self.cell_height

    # An empty cell has a hint too, such as what will appear there
    def hint_at(self, x, y):
        column = x // self.cell_width
        if self.cell_hint and self.contains(x, y) and column < self.columns:
            return self.cell_hint(column)
        return super().hint_at(x, y)

    def _paint_cell(self, g, index, x, y, w, h, state):
        theme = self.theme
        ink = theme.ink if state.enabled else theme.muted
        if index:
            g.vline(x, 1, h - 2, ink)
        if index < self.count:
            self.inner_paint(g, index, x + 1, y + 1, w - 1, h - 2, state)
        if self.mark and state.selected:
            g.rectb(x + 1, y + 1, w - 1, h - 2, theme.face)
            g.rectb(x + 2, y + 2, w - 3, h - 4, theme.ink)

    def on_draw(self, g):
        theme = self.theme
        ink = theme.ink if self.enabled else theme.muted
        g.frame(0, 0, self.width, self.height, ink, theme.face)
        super().on_draw(g)


class TabButton(Button):
    # Variables:
    #   text
    #   latched
    #
    # Events:
    #   click

    kind = "icon"

    def __init__(self, name, icon, hint, **kw):
        super().__init__(icon=icon, hint=hint, **kw)
        self.tab_name = name

    def preferred_size(self):
        theme = self.theme
        return (
            theme.long_width if self.text else theme.wide_width
        ), theme.control_height


# Icon tabs in groups of (name, icon, hint); value is the chosen name.
# set_tabs() replaces the tabs, keeping value when it is still offered.
class TabBar(Row):
    # Variables:
    #   value
    #
    # Events:
    #   none

    value = Property(None)

    def __init__(self, groups=(), *, value=None, **kw):
        super().__init__(**kw)
        self.bind(value=self.__on_value_change)
        self.set_tabs(groups)
        self.value = value

    @property
    def tabs(self):
        return [child for child in self.children if isinstance(child, TabButton)]

    def set_tabs(self, groups):
        self.clear_children()
        for index, group in enumerate(groups):
            if index:
                self.add_child(Gap())
            for name, icon, hint in group:
                tab = self.add_child(TabButton(name, icon, hint))
                tab.bind(click=self.__on_tab_click)

        if self.value not in [tab.tab_name for tab in self.tabs]:
            self.value = None
        self.__on_value_change(self, self.value)

    # Event handlers

    def __on_tab_click(self, tab):
        self.value = tab.tab_name

    def __on_value_change(self, _, value):
        for tab in self.tabs:
            tab.latched = tab.tab_name == value


# Color chips, columns to a row, pitch px apart; color(i) gives the palette
# index shown for color i. Put it in a Well for its frame.
class ColorGrid(CellGrid):
    # Variables:
    #   selected
    #   hot
    #
    # Events:
    #   activate (index)

    def __init__(self, count, columns, pitch, *, color=None, **kw):
        self.color = color or (lambda i: i)
        super().__init__(count, columns, pitch, pitch, self._paint_chip, **kw)

    def _paint_chip(self, g, index, x, y, w, h, state):
        theme = self.theme
        size = w * 4 // 5
        edge = (w - size) // 2
        ink = theme.ink if state.enabled else theme.muted
        g.frame(x + edge, y + edge, size, size, ink, self.color(index), 1)
        if state.selected:
            g.frame(x + edge - 2, y + edge - 2, size + 4, size + 4, ink, None, 2)
            g.frame(x + edge - 1, y + edge - 1, size + 2, size + 2, theme.face, None, 2)
