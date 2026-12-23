# Pixel and tile operations in resource coordinates. A stroke draws on its own
# surface so its preview can be discarded without touching the edited bank.

import pyxel


def block_color(color, x, y, w, h):
    counts = {}
    for j in range(y, y + h):
        for i in range(x, x + w):
            c = color(i, j)
            if c:
                counts[c] = counts.get(c, 0) + 1
    return max(counts, key=counts.get) if counts else 0


# Each block keeps its most common nonzero color.
def reduced(color, w, h, d, img=None, area=None):
    if img is None:
        img = pyxel.Image((w + d - 1) // d, (h + d - 1) // d)
    left, top, width, height = (0, 0, w, h) if area is None else area
    for y in range(top // d, -(-(top + height) // d)):
        for x in range(left // d, -(-(left + width) // d)):
            u, v = x * d, y * d
            img.pset(x, y, block_color(color, u, v, min(d, w - u), min(d, h - v)))
    return img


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


# Rebuild the footprint from the original on every move. Reading from the
# preview would smear overlapping selections and leave a trail on reversal.
class SelectionMove:
    def __init__(self, source, selection, start, *, copy, flags_only, flags):
        self.source = source
        self.original = self.selection = selection
        self.start = start
        self.copy = copy
        # A flags-only drag must not stamp empty tiles over the map.
        self.preview = (
            None if flags_only else region(source, 0, 0, source.width, source.height)
        )
        self.flag_source = flags
        self.flags = region(flags, 0, 0, flags.width, flags.height) if flags else None

    @property
    def area(self):
        return union(self.original, self.selection)

    def move(self, unit):
        x, y, w, h = self.original
        u = max(0, min(x + unit[0] - self.start[0], self.source.width - w))
        v = max(0, min(y + unit[1] - self.start[1], self.source.height - h))
        if (u, v, w, h) == self.selection:
            return False
        if self.preview:
            self._place(self.source, self.preview, u, v)
        if self.flags:
            self._place(self.flag_source, self.flags, u, v)
        self.selection = u, v, w, h
        return True

    def _place(self, source, preview, u, v):
        old_x, old_y, w, h = self.selection
        preview.blt(old_x, old_y, source, old_x, old_y, w, h)
        if not self.copy:
            empty = (0, 0) if isinstance(source, pyxel.Tilemap) else 0
            preview.rect(*self.original, empty)
        preview.blt(u, v, source, *self.original)


SHAPES = {"rect": "rect", "rectb": "rectb", "circ": "elli", "circb": "ellib"}


# A drag has a fixed brush and origin, even when the pointer doubles back.
class Stroke:
    def __init__(
        self, source, tool, start, brush, *, constrain=False, mark=False, clip=None
    ):
        self.source, self.start = source, start
        self.tool = "line" if constrain and tool == "pencil" else tool
        self.square = constrain and tool in SHAPES
        self.preview = region(source, 0, 0, source.width, source.height)
        self.marks = pyxel.Image(source.width, source.height) if mark else None
        self.clip = clip
        if clip:
            self.preview.clip(*clip)
            if self.marks:
                self.marks.clip(*clip)
        self.last = self.area = None
        self.clipped_at_edge = False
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
        if end == self.last or (
            self.tool in ("bucket", "replace") and self.last is not None
        ):
            return
        if self.tool == "replace":
            self._replace()
            self.last = end
            return
        a = (self.last or self.start) if self.tool == "pencil" else self.start
        rect = bounds(a, end)
        if self.tool != "pencil" and self.area is not None:
            x, y, w, h = self.area
            self.preview.blt(x, y, self.source, x, y, w, h)
            if self.marks:
                self.marks.rect(x, y, w, h, 0)
        if self.tool == "bucket":
            rect = self.clip or (0, 0, self.source.width, self.source.height)
        if self.sw == self.sh == 1 and self.marks is None:
            self._draw(self.preview, a, end, rect, self.color)
            if self.tool == "bucket":
                rect = self._fill_bounds(rect)
        else:
            rect = self._paint_stamp(a, end, rect)
        self.area = (
            union(self.area, rect) if self.area and self.tool == "pencil" else rect
        )
        self.last = end

    def _replace(self):
        x, y, w, h = self.clip
        seed = self.source.pget(*self.start)
        for j in range(y, y + h):
            for i in range(x, x + w):
                if self.source.pget(i, j) != seed:
                    continue
                color = self.color
                if self.sw > 1 or self.sh > 1:
                    tx, ty = color
                    color = (
                        tx + (i - self.start[0]) % self.sw,
                        ty + (j - self.start[1]) % self.sh,
                    )
                self.preview.pset(i, j, color)
                if self.marks:
                    self.marks.pset(i, j, 1)
        self.area = self.clip

    def _fill_bounds(self, rect):
        # A small fill should leave the same usable tile and undo region
        # as a pencil stroke. Skip unchanged rows and scan only new edges.
        # A tile is a pair of unsigned 16-bit coordinates.
        fmt = "I" if isinstance(self.source, pyxel.Tilemap) else "B"
        source = memoryview(self.source.data_ptr()).cast("B").cast(fmt)
        result = memoryview(self.preview.data_ptr()).cast("B").cast(fmt)
        x, y, w, h = rect
        left, top = self.start
        right, bottom = left, top
        for j in range(y, y + h):
            offset = j * self.source.width + x
            a = source[offset : offset + w]
            b = result[offset : offset + w]
            if a == b:
                continue
            top, bottom = min(top, j), max(bottom, j)
            if left > x and a[: left - x] != b[: left - x]:
                left = x + next(i for i in range(w) if a[i] != b[i])
            end = right - x + 1
            if end < w and a[end:] != b[end:]:
                right = x + next(i for i in reversed(range(w)) if a[i] != b[i])
        return left, top, right - left + 1, bottom - top + 1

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
                    if self.source.pget(x + i, y + j) != seed:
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
            clipped = width < w + self.sw - 1 or height < h + self.sh - 1
            self.clipped_at_edge = clipped or (
                self.tool == "pencil" and self.clipped_at_edge
            )
            coverage = pyxel.Image(width, height)
            path = bytes(mask.data_ptr())
            for j in range(h):
                row = path[j * w : (j + 1) * w]
                first, last = row.find(b"\x01"), row.rfind(b"\x01")
                if first >= 0:
                    coverage.rect(first, j, last - first + self.sw, self.sh, 1)
            mask, w, h = coverage, width, height
        if self.marks:
            self.marks.blt(x, y, mask, 0, 0, w, h, 0)
        tx, ty = self.color
        pixels = bytes(mask.data_ptr())
        for j in range(h):
            tile_y = ty + (y + j - self.start[1]) % self.sh
            for i in range(w):
                if pixels[j * w + i] == 1:
                    tile_x = tx + (x + i - self.start[0]) % self.sw
                    self.preview.pset(x + i, y + j, (tile_x, tile_y))
        return x, y, w, h
