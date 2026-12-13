# Pixel and tile operations in resource coordinates. A stroke draws on its own
# surface so its preview can be discarded without touching the edited bank.

import pyxel


def region(source, x, y, w, h):
    result = (
        pyxel.Tilemap(w, h, source.imgsrc)
        if isinstance(source, pyxel.Tilemap)
        else pyxel.Image(w, h)
    )
    result.blt(0, 0, source, x, y, w, h)
    return result


def bounds(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]) + 1, abs(a[1] - b[1]) + 1


def union(a, b):
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y


SHAPES = {"rect": "rect", "rectb": "rectb", "circ": "elli", "circb": "ellib"}


# A drag has a fixed brush and origin, even when the pointer doubles back.
class Stroke:
    def __init__(self, source, tool, start, brush, *, constrain=False):
        self.source, self.start = source, start
        self.tool = "line" if constrain and tool == "pencil" else tool
        self.square = constrain and tool in SHAPES
        self.preview = region(source, 0, 0, source.width, source.height)
        self.last = self.area = None
        if isinstance(source, pyxel.Tilemap):
            tx, ty, self.sw, self.sh = brush
            self.color = (tx, ty)
        else:
            self.color = brush
            self.sw = self.sh = 1
        self.move(start)

    def move(self, end):
        if self.square:
            x, y = self.start
            dx, dy = end[0] - x, end[1] - y
            length = min(
                max(abs(dx), abs(dy)),
                self.source.width - x - 1 if dx >= 0 else x,
                self.source.height - y - 1 if dy >= 0 else y,
            )
            end = (
                x + (length if dx >= 0 else -length),
                y + (length if dy >= 0 else -length),
            )
        if end == self.last or (self.tool == "bucket" and self.last is not None):
            return
        a = (self.last or self.start) if self.tool == "pencil" else self.start
        rect = bounds(a, end)
        if self.tool != "pencil" and self.area is not None:
            x, y, w, h = self.area
            self.preview.blt(x, y, self.source, x, y, w, h)
        if self.tool == "bucket":
            rect = (0, 0, self.source.width, self.source.height)
        if self.sw == self.sh == 1:
            self._draw(self.preview, a, end, rect, self.color)
        else:
            rect = self._paint_stamp(a, end, rect)
        self.area = (
            union(self.area, rect) if self.area and self.tool == "pencil" else rect
        )
        self.last = end

    def _draw(self, target, start, end, rect, color):
        if self.tool in ("pencil", "line"):
            target.line(*start, *end, color)
        elif self.tool == "bucket":
            target.fill(*start, color)
        else:
            getattr(target, SHAPES[self.tool])(*rect, color)

    def _paint_stamp(self, start, end, rect):
        x, y, w, h = rect
        mask = pyxel.Image(w, h)
        if self.tool == "bucket":
            # Every tile coordinate is usable artwork, including (0, 0).
            # Mark the fill boundaries on a separate image.
            seed = self.source.pget(*start)
            for j in range(h):
                for i in range(w):
                    if self.source.pget(i, j) != seed:
                        mask.pset(i, j, 2)
        self._draw(
            mask,
            (start[0] - x, start[1] - y),
            (end[0] - x, end[1] - y),
            (0, 0, w, h),
            1,
        )
        if self.tool in ("pencil", "line"):
            # Sweep the whole brush along the line. Merging runs keeps wide
            # stamps from rewriting their overlap for every point of a drag.
            width = min(self.source.width - x, w + self.sw - 1)
            height = min(self.source.height - y, h + self.sh - 1)
            coverage = pyxel.Image(width, height)
            path = bytes(mask.data_ptr())
            for j in range(h):
                row = path[j * w : (j + 1) * w]
                first, last = row.find(b"\x01"), row.rfind(b"\x01")
                if first >= 0:
                    coverage.rect(first, j, last - first + self.sw, self.sh, 1)
            mask, w, h = coverage, width, height
        tx, ty = self.color
        pixels = bytes(mask.data_ptr())
        for j in range(h):
            tile_y = ty + (y + j - self.start[1]) % self.sh
            for i in range(w):
                if pixels[j * w + i] == 1:
                    tile_x = tx + (x + i - self.start[0]) % self.sw
                    self.preview.pset(x + i, y + j, (tile_x, tile_y))
        return x, y, w, h
