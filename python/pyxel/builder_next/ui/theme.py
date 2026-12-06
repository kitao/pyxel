from dataclasses import dataclass
from dataclasses import field as dataclass_field

# Words the widgets show, by key; a tool replaces them through Theme.texts
TEXTS = {
    "ok": "OK",
    "cancel": "Cancel",
    "cancel_hint": "Close without changes",
    "fold": "Fold",
    "unfold": "Unfold",
    "scroll": "Drag, click the rail, or use the wheel",
    "step": "{direction} by 1 (Shift: 10), hold to repeat",
    "up": "Up",
    "down": "Down",
    "invalid": "Enter {needed}, Esc to cancel",
    "invalid_text": "Esc to cancel",
    "hex": "{chars} hex digits",
    "between": "{min}-{max}",
    "at_least": "{min} or more",
    "at_most": "{max} or less",
    "number": "a number",
}


@dataclass
class Theme:
    """Palette roles, dimensions, and timing shared by every widget of a tree.

    Colors are palette indices read at drawing time. Dimensions are in screen
    pixels and times in frames. texts holds the words widgets show.
    """

    # Colors
    ink: int = 1
    face: int = 7
    muted: int = 13  # disabled ink, dividers, and the inside of wells
    field: int = 10
    selection: int = 6
    accent: int = 12
    alert: int = 8  # an entry that cannot be confirmed
    secondary: int = 5
    shadow: int = 13
    desktop: int = 6
    panel_shadow: int = 12

    # Text
    char_width: int = 4
    text_height: int = 5

    # Controls
    control_height: int = 15
    icon_width: int = 15
    wide_width: int = 31
    long_width: int = 47
    chip_width: int = 95
    step_width: int = 8
    track: int = 6  # scrollbar thickness
    scroll_gap: int = 2  # between a scrolled well and its scrollbar

    # Spacing, measured between visible edges with shadows counted as air
    icon_gap: int = 1
    gap: int = 2
    label_gap: int = 4
    group_gap: int = 8
    row_gap: int = 4
    panel_gap: int = 4
    pad: int = 3  # between a frame or divider and what is inside it
    pad_x: int = 5  # beside a panel's content
    header_height: int = 23

    # Input
    activate_on_press: bool = False
    drag_distance: int = 4
    wheel_pixels: int = 16

    # Timing in frames, as with pyxel.btnp, for Pyxel's default 30 fps
    double_click_frames: int = 9
    hold_frames: int = 8  # before a held button starts repeating
    repeat_frames: int = 2
    flash_frames: int = 3  # a quick tap keeps a button down this long, so it reads
    caret_frames: int = 8  # each half of the caret's blink
    message_frames: int = 75

    texts: dict = dataclass_field(default_factory=lambda: dict(TEXTS))

    def phrase(self, key, **values):
        """The words for key, with values filled in."""
        return self.texts[key].format(**values)

    def text_width(self, text):
        return len(text) * self.char_width - 1 if text else 0

    def gap_between(self, left, right):
        """The gap after a widget of kind left before one of kind right."""
        if "panel" in (left, right):
            return self.panel_gap
        if left == "label":
            return self.label_gap
        if left == "ink":
            return self.gap + 1  # no shadow below, so the same air reads wider
        if left == right == "icon":
            return self.icon_gap
        return self.gap
