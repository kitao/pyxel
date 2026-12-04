from dataclasses import dataclass
from functools import lru_cache

import pyxel

from .widget import intersection


@dataclass(frozen=True)
class Theme:
    ink: int = 1
    face: int = 7
    muted: int = 13
    field: int = 10
    selection: int = 6
    accent: int = 12
    error: int = 8
    secondary: int = 5


DEFAULT_THEME = Theme()


@lru_cache(maxsize=256)
def ink_bounds(pattern):
    pixels = [
        (x, y)
        for y, row in enumerate(pattern)
        for x, pixel in enumerate(row)
        if pixel != "."
    ]
    if not pixels:
        return 0, 0, 0, 0
    xs, ys = zip(*pixels)
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


class Canvas:
    """A widget draws in local pixels, clipped by its ancestors."""

    def __init__(self, image, theme):
        self.theme = theme
        self.image = image

    def __getattr__(self, name):
        return getattr(self.image, name)

    def frame(self, x, y, w, h, fill=7, edge=1, radius=1, square=None):
        if w <= 0 or h <= 0:
            return
        if not radius or w < 3 or h < 3:
            if fill is not None:
                self.image.rect(x, y, w, h, fill)
            self.image.rectb(x, y, w, h, edge)
            return
        left = square == "left"
        right = square == "right"
        r = min(2, radius)
        if fill is not None:
            self.image.rect(x + 1, y + 1, w - 2, h - 2, fill)
        self.image.line(
            x + (0 if left else r), y, x + w - 1 - (0 if right else r), y, edge
        )
        self.image.line(
            x + (0 if left else r),
            y + h - 1,
            x + w - 1 - (0 if right else r),
            y + h - 1,
            edge,
        )
        self.image.line(
            x, y + (1 if left else r), x, y + h - 1 - (1 if left else r), edge
        )
        self.image.line(
            x + w - 1,
            y + (1 if right else r),
            x + w - 1,
            y + h - 1 - (1 if right else r),
            edge,
        )
        if r == 2:
            for xx in ([] if left else [x + 1]) + ([] if right else [x + w - 2]):
                for yy in (y + 1, y + h - 2):
                    self.image.pset(xx, yy, edge)

    def arrow_down(self, x, y, ink):
        for i in range(3):
            self.image.line(x + i, y + i, x + 4 - i, y + i, ink)

    def shadow(self, w, h, color, d=1):
        # The shadow falls right and down, clear of the two leading corners.
        for i in range(d):
            self.image.line(w + i, 2 + i, w + i, h - 2 + i, color)
            self.image.line(2 + i, h + i, w - 2 + i, h + i, color)
            self.image.pset(w - 1 + i, h - 1 + i, color)
            self.image.pset(w + i, h - 1 + i, color)
            self.image.pset(w - 1 + i, h + i, color)

    def icon(self, x, y, w, h, pattern, ink=1, face=7):
        if not pattern:
            return
        bx, by, bw, bh = ink_bounds(tuple(pattern))
        left = x + (w - bw) // 2 - bx
        top = y + (h - bh) // 2 - by
        for j, row in enumerate(pattern):
            for i, pixel in enumerate(row):
                if pixel != ".":
                    color = (
                        ink
                        if pixel == "#"
                        else face
                        if pixel == "o"
                        else int(pixel, 16)
                    )
                    self.image.pset(left + i, top + j, color)


def draw_tree(root, target):
    # All camera and clip changes below belong to this root's private surface.
    if not root.visible or root.width <= 0 or root.height <= 0:
        return
    target = pyxel.screen if target is None else target
    surface = getattr(root, "_surface", None)
    if not surface or (surface.width, surface.height) != (root.width, root.height):
        surface = root._surface = pyxel.Image(root.width, root.height)
    rx, ry = root.origin
    surface.clip()
    surface.camera()
    surface.pal()
    surface.blt(0, 0, target, rx, ry, root.width, root.height)
    canvas = Canvas(surface, getattr(root, "theme", DEFAULT_THEME))

    def render(node, bounds):
        if not node.visible:
            return
        child_clip = intersection(bounds, node.bounds)
        x, y, w, h = node.bounds
        right, bottom = node.paint_outset
        clip = intersection(bounds, (x, y, w + right, h + bottom))
        if not clip[2] or not clip[3]:
            return
        x, y = node.origin
        surface.clip(clip[0] - rx, clip[1] - ry, clip[2], clip[3])
        surface.camera(rx - x, ry - y)
        node.on_draw(canvas)
        for child in node.children:
            render(
                child, clip if getattr(node, "overflow_shadow", False) else child_clip
            )
        if root._router and root.router.keyboard and node.focused:
            surface.clip(bounds[0] - rx, bounds[1] - ry, bounds[2], bounds[3])
            surface.camera(rx - x, ry - y)
            canvas.frame(
                -1, -1, node.width + 2, node.height + 2, None, canvas.theme.accent, 2
            )

    render(root, root.bounds)
    surface.camera()
    surface.clip()
    if hasattr(target, "_composite_ui"):
        target._composite_ui(rx, ry, surface)
    else:
        target.blt(rx, ry, surface, 0, 0, root.width, root.height)
