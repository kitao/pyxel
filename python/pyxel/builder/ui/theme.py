from dataclasses import dataclass
from dataclasses import field as dataclass_field

# Words the widgets show, by key; a tool replaces them through Theme.texts
TEXTS = {
    "ok": "OK",
    "cancel": "Cancel",
    "cancel_hint": "Close without changes",
    "fold": "Hide {title}",
    "unfold": "Show {title}",
    "scroll": "Drag, click the rail, or use the wheel",
    "step": "{direction} by {amount} (Shift: {large}), hold to repeat",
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


# Palette roles, dimensions, and timing shared by every widget of a tree.
# Colors are palette indices read at drawing time. Dimensions are in screen
# pixels and times in frames.
@dataclass
class Theme:
    # Colors
    ink: int = 1
    face: int = 7
    muted: int = 13  # Disabled ink, dividers, and the inside of wells
    field: int = 10
    field_line: int = 9  # Lines dividing a field, such as its steps
    selection: int = 6
    accent: int = 12
    alert: int = 8  # An entry that cannot be confirmed
    active: int = 14  # What is happening now, such as the note being played
    secondary: int = 5
    shadow: int = 13
    desktop: int = 6
    panel_shadow: int = 12

    # Text
    char_width: int = 4
    text_height: int = 5
    fallback_font: object = None
    fallback_height: int = 11

    # Controls
    control_height: int = 15
    icon_width: int = 15
    wide_width: int = 31
    long_width: int = 47
    chip_width: int = 95
    step_width: int = 8
    track: int = 6  # Scrollbar thickness
    scroll_gap: int = 2  # Between a scrolled well and its scrollbar

    # Spacing, measured between visible edges with shadows counted as air
    icon_gap: int = 1
    gap: int = 2
    label_gap: int = 4
    group_gap: int = 8
    row_gap: int = 4
    panel_gap: int = 4
    pad: int = 3  # Between a frame or divider and what is inside it
    pad_x: int = 5  # Beside a panel's content
    header_height: int = 23

    # Input
    activate_on_press: bool = False
    drag_distance: int = 4
    wheel_pixels: int = 16

    # Timing in frames, as with pyxel.btnp, for Pyxel's default 30 fps
    double_click_frames: int = 9
    hold_frames: int = 8  # Before a held button starts repeating
    repeat_frames: int = 2
    flash_frames: int = 3  # A quick tap keeps a button down this long, so it reads
    caret_frames: int = 8  # Each half of the caret's blink
    message_frames: int = 75

    texts: dict = dataclass_field(default_factory=lambda: dict(TEXTS))

    def phrase(self, key, **values):
        return self.texts[key].format(**values)

    def text_width(self, text):
        if self.fallback_font and not text.isascii():
            return self.fallback_font.text_width(text)
        return len(text) * self.char_width - 1 if text else 0

    def line_height(self, text):
        return (
            self.fallback_height
            if self.fallback_font and not text.isascii()
            else self.text_height
        )

    def fit_text(self, text, width, *, middle=False, font=None):
        measure = font.text_width if font else self.text_width
        if measure(text) <= width:
            return text
        if width < measure("..."):
            return ""

        def shortened(count):
            if middle:
                return text[: (count + 1) // 2] + "..." + text[len(text) - count // 2 :]
            return text[:count] + "..."

        low, high = 0, len(text)
        while low < high:
            end = (low + high + 1) // 2
            if measure(shortened(end)) <= width:
                low = end
            else:
                high = end - 1
        return shortened(low)

    # The gap after a widget of kind left before one of kind right
    def gap_between(self, left, right):
        if "panel" in (left, right):
            return self.panel_gap
        if left == "label":
            return self.label_gap
        if left == "ink":
            return self.gap + 1  # No shadow below, so the same air reads wider
        if left == right == "icon":
            return self.icon_gap
        return self.gap
