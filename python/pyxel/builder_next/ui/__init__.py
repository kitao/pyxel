"""A widget-tree UI for Pyxel tools.

The application builds a tree of widgets and calls update() and draw() on
its root every frame, as with Cube nodes. This package knows nothing of the
tools built with it.
"""

from .animation import Animation, Sprite
from .containers import (
    Dialog,
    DropDown,
    Menu,
    Panel,
    Popup,
    ScrollBar,
    ScrollView,
    SplitButton,
    Well,
)
from .controls import (
    Button,
    CheckBox,
    Chip,
    HoldButton,
    Label,
    Link,
    NumberField,
    Slider,
    TextField,
    TextToggle,
    ToggleButton,
)
from .events import Event, Pointer, raw_event
from .grid import CellGrid, CellState, ColorGrid, TabBar, ToolGroup, Tray
from .layout import Column, Fill, Gap, Overlay, Row
from .properties import EventDispatcher, Property, sync
from .theme import Theme
from .widget import Widget

__all__ = [
    "Animation",
    "Button",
    "CellGrid",
    "CellState",
    "CheckBox",
    "Chip",
    "ColorGrid",
    "Column",
    "Dialog",
    "DropDown",
    "Event",
    "EventDispatcher",
    "Fill",
    "Gap",
    "HoldButton",
    "Label",
    "Link",
    "Menu",
    "NumberField",
    "Overlay",
    "Panel",
    "Pointer",
    "Popup",
    "Property",
    "Row",
    "ScrollBar",
    "ScrollView",
    "Slider",
    "SplitButton",
    "Sprite",
    "TabBar",
    "TextField",
    "TextToggle",
    "Theme",
    "ToggleButton",
    "ToolGroup",
    "Tray",
    "Well",
    "Widget",
    "raw_event",
    "sync",
]
