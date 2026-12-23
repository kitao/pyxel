# Builder draws controls in slots 0-15. Artwork indices stay in project order
# everywhere except when painted onto the screen.

from dataclasses import replace
from math import sqrt

import pyxel

ART = len(pyxel.DEFAULT_COLORS)
MAX_COLORS = 256

# Ink, face, fields and text get first choice. Decorative colors come last.
_INK, _FACE = 1, 7
_ROLES = (_INK, _FACE, 10, 5, 6, 8, 13, 12, 14, 9, 3, 0, 2, 4, 11, 15)


def _components(rgb):
    r, g, b = rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255
    # Estimate lightness with the sRGB luminance weights and a gamma of 2.
    # The two channel differences distinguish hues of similar lightness.
    light = sqrt(0.2126 * r * r + 0.7152 * g * g + 0.0722 * b * b)
    return light, r - g, b - g


def _closest(available, rgb, target, weight):
    _, red, blue = _components(rgb)

    def distance(color):
        light, r, b = available[color]
        return weight * (target - light) ** 2 + (red - r) ** 2 + (blue - b) ** 2

    return min(available, key=distance)


def _match_controls(ui, available):
    ink, face = _components(ui[_INK])[0], _components(ui[_FACE])[0]
    low, high = min(available.values())[0], max(available.values())[0]
    # Spend the first spare entry on whichever end of the ramp is missing.
    first = _INK if low - ink > face - high else _FACE
    for slot in (first, *_ROLES):
        if len(available) == MAX_COLORS:
            break
        rgb = ui[slot]
        available[rgb] = _components(rgb)

    low, high = min(available.values())[0], max(available.values())[0]
    span = high - low
    # Text, secondary labels, notes and status indicators need distinct ink
    # colors. When dark shades are scarce, share the dark background instead.
    reverse = sum(y < (low + high) / 2 for y, _, _ in available.values()) < 4
    # Weight lightness four times as strongly as either chroma component,
    # scaling even a narrow range to a full channel before comparing.
    weight = (4 * 255 / max(1, span)) ** 2
    for slot in _ROLES:
        rgb = ui[slot]
        if slot in (_INK, _FACE) and (reverse or span < face - ink):
            # A hue match can otherwise pull both ends towards the middle.
            extreme = min if (slot == _INK) != reverse else max
            best = extreme(available, key=lambda c: available[c][0])
        else:
            text, panel = _components(ui[_INK])[0], _components(ui[_FACE])[0]
            fraction = (_components(rgb)[0] - ink) / (face - ink)
            best = _closest(available, rgb, text + (panel - text) * fraction, weight)
        ui[slot] = best
        del available[best]


def _shared_palette(colors):
    ui = list(pyxel.DEFAULT_COLORS)
    available = {rgb: _components(rgb) for rgb in colors}
    if len(set(ui).union(available)) <= MAX_COLORS:
        for rgb in ui:
            available.pop(rgb, None)
    else:
        _match_controls(ui, available)
    screen = [*ui, *available]
    slots = {rgb: i for i, rgb in enumerate(screen)}
    return screen, [slots[rgb] for rgb in colors]


def control_theme(theme):
    # One light color among 255 dark ones may be the only usable background.
    # Reuse it for fields and selection instead of losing the text on them.
    light = [_components(c)[0] for c in pyxel.colors[:ART]]
    ink, face = light[theme.ink], light[theme.face]
    span = abs(face - ink)

    def background(slot):
        return slot if abs(light[slot] - ink) >= span / 2 else theme.face

    field = background(theme.field)
    selection = background(theme.selection)
    # A bimodal palette can have many entries but no useful midtones.
    # Use the outline selection when the fill would blend into the face.
    if abs(light[selection] - face) < span / 16:
        selection = theme.face
    active = background(theme.active)
    if abs(light[active] - face) < span / 16:
        active = selection
    accent = theme.accent if abs(light[theme.accent] - face) > span / 4 else theme.ink
    roles = {"field": field, "selection": selection, "active": active, "accent": accent}
    if all(getattr(theme, name) == slot for name, slot in roles.items()):
        return theme
    return replace(theme, **roles)


class DisplayPalette:
    def __init__(self, colors):
        self.colors = colors
        self.show(colors)

    def show(self, colors):
        if len(colors) <= MAX_COLORS - ART:
            screen = [*pyxel.DEFAULT_COLORS, *colors]
            self.slots = list(range(ART, len(screen)))
        else:
            screen, self.slots = _shared_palette(colors)
        pyxel.colors[:] = screen
        # The engine displays legacy indices past the palette as its last
        # color. Cover indices that would now land on an unrelated slot.
        end = len(screen) if screen[-1] == colors[-1] else MAX_COLORS
        mapped = self.slots + [self.slots[-1]] * (end - len(colors))
        self._mapping = [(i, slot) for i, slot in enumerate(mapped) if i != slot]

        # Keep the artwork recognizable behind a layer of colored marks.
        shades = (0, _INK, 5)
        muted = [shades[int(_components(c)[0] * len(shades) / 256)] for c in colors]
        muted.extend([muted[-1]] * (MAX_COLORS - len(muted)))
        self._muted = list(enumerate(muted))

    def apply(self, g, *, muted=False):
        for i, slot in self._muted if muted else self._mapping:
            g.pal(i, slot)
