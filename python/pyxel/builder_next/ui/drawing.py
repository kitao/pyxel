from functools import lru_cache

# Corner shapes by radius: the edge line's inset, then the outline pixels and
# where the face starts on each following row. Mirrored to all four corners.
_CORNERS = {
    1: (1, ()),
    2: (2, (((1,), 2),)),
}


@lru_cache(maxsize=512)
def ink_box(pattern):
    """Where an icon pattern actually draws: (x, y, w, h)."""
    points = [
        (x, y)
        for y, row in enumerate(pattern)
        for x, pixel in enumerate(row)
        if pixel != "."
    ]
    if not points:
        return 0, 0, 0, 0
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def _inside_shape(px, py, x, y, w, h, r):
    if not (x <= px < x + w and y <= py < y + h):
        return False
    edge, rows = _CORNERS[r]
    j = min(py - y, y + h - 1 - py)
    k = edge if j == 0 else (min(rows[j - 1][0]) if j <= len(rows) else 0)
    return x + k <= px < x + w - k


class Painter:
    """Drawing in one widget's local pixels, clipped to what it may cover.

    A widget receives it in on_draw(g) and passes it to its paint callbacks.
    The methods mirror Pyxel's drawing functions, plus the shapes widgets share.
    """

    def __init__(self, target, theme):
        self.target = target
        self.theme = theme
        self.origin = (0, 0)  # the widget's top left on the target
        self.clip_rect = (0, 0, target.width, target.height)
        self.alpha = 1.0

    def begin(self, ox, oy, clip, alpha, theme):
        self.origin, self.clip_rect, self.alpha, self.theme = (
            (ox, oy),
            clip,
            alpha,
            theme,
        )
        self.target.clip(*clip)
        self.target.dither(alpha)

    def end(self):
        self.target.pal()
        self.target.dither(1)

    # Pyxel primitives

    def cls(self, col):
        self.target.rect(*self.clip_rect, col)

    def pset(self, x, y, col):
        ox, oy = self.origin
        self.target.pset(x + ox, y + oy, col)

    def line(self, x1, y1, x2, y2, col):
        ox, oy = self.origin
        self.target.line(x1 + ox, y1 + oy, x2 + ox, y2 + oy, col)

    def rect(self, x, y, w, h, col):
        if w > 0 and h > 0:
            ox, oy = self.origin
            self.target.rect(x + ox, y + oy, w, h, col)

    def rectb(self, x, y, w, h, col):
        if w > 0 and h > 0:
            ox, oy = self.origin
            self.target.rectb(x + ox, y + oy, w, h, col)

    def circ(self, x, y, r, col):
        ox, oy = self.origin
        self.target.circ(x + ox, y + oy, r, col)

    def circb(self, x, y, r, col):
        ox, oy = self.origin
        self.target.circb(x + ox, y + oy, r, col)

    def text(self, x, y, s, col):
        ox, oy = self.origin
        self.target.text(x + ox, y + oy, s, col)

    def blt(self, x, y, img, u, v, w, h, colkey=None, rotate=None, scale=None):
        ox, oy = self.origin
        self.target.blt(x + ox, y + oy, img, u, v, w, h, colkey, rotate, scale)

    def bltm(self, x, y, tm, u, v, w, h, colkey=None, rotate=None, scale=None):
        ox, oy = self.origin
        self.target.bltm(x + ox, y + oy, tm, u, v, w, h, colkey, rotate, scale)

    def pal(self, col1=None, col2=None):
        if col1 is None:
            self.target.pal()
        else:
            self.target.pal(col1, col2)

    def dither(self, alpha):
        self.target.dither(alpha * self.alpha)

    def clip(self, x, y, w, h):
        """Narrow the clip for the rest of this widget's drawing."""
        ox, oy = self.origin
        cx, cy, cw, ch = self.clip_rect
        x0, y0 = max(cx, x + ox), max(cy, y + oy)
        x1 = min(cx + cw, x + ox + w)
        y1 = min(cy + ch, y + oy + h)
        self.clip_rect = (x0, y0, max(0, x1 - x0), max(0, y1 - y0))
        self.target.clip(*self.clip_rect)

    # Shared shapes

    def hline(self, x, y, w, col):
        if w > 0:
            self.line(x, y, x + w - 1, y, col)

    def vline(self, x, y, h, col):
        if h > 0:
            self.line(x, y, x, y + h - 1, col)

    def frame(self, x, y, w, h, col, face=None, r=1, square=None):
        """A 1 px outline with rounded corners of radius r (1 cuts one pixel).

        square="left" or "right" keeps that side square, for two frames that
        share a border line.
        """
        if w <= 0 or h <= 0:
            return
        edge, rows = _CORNERS[r]
        side = len(rows) + 1
        el = 0 if square == "left" else edge
        er = 0 if square == "right" else edge
        self.hline(x + el, y, w - el - er, col)
        self.hline(x + el, y + h - 1, w - el - er, col)
        for j, (pixels, fill) in enumerate(rows, start=1):
            for yy in (y + j, y + h - 1 - j):
                if face is not None:
                    fl = 1 if square == "left" else fill
                    fr = 1 if square == "right" else fill
                    self.hline(x + fl, yy, w - fl - fr, face)
                for px in pixels:
                    if square != "left":
                        self.pset(x + px, yy, col)
                    if square != "right":
                        self.pset(x + w - 1 - px, yy, col)
        if face is not None:
            self.rect(x + 1, y + side, w - 2, h - 2 * side, face)
        sl = 1 if square == "left" else side
        sr = 1 if square == "right" else side
        self.vline(x, y + sl, h - 2 * sl, col)
        self.vline(x + w - 1, y + sr, h - 2 * sr, col)

    def drop_shadow(self, x, y, w, h, r, col, d=1):
        """The rounded shape moved d px to the lower right, less the shape itself.

        Only what lies below the top corner and right of the left one is drawn,
        so no pixel sticks to those corners.
        """
        side = len(_CORNERS[r][1]) + 1
        points = [
            (px, py)
            for py in range(y + side + 1, y + h + d)
            for px in range(x + w - side, x + w + d)
        ]
        points += [
            (px, py)
            for py in range(y + h - side, y + h + d)
            for px in range(x + side + 1, x + w - side)
        ]
        for px, py in points:
            if _inside_shape(px, py, x + d, y + d, w, h, r) and not _inside_shape(
                px, py, x, y, w, h, r
            ):
                self.pset(px, py, col)

    def raised(self, x, y, w, h, face, *, latched=False, down=False, r=2):
        """A button body with a 1 px shadow below.

        latched (a toggle that is on) sits flat without the shadow; down also
        moves the body into the shadow's row. Callers move the content with it.
        """
        if down:
            y += 1
        elif not latched:
            self.hline(x + r, y + h, w - 2 * r, self.theme.shadow)
        self.frame(x, y, w, h, self.theme.ink, face, r)

    def icon(self, x, y, pattern, col, face=None):
        """Draw a pattern: '#' in col, 'o' in face, hex digits as palette indices."""
        for j, row in enumerate(pattern):
            for i, pixel in enumerate(row):
                if pixel == "#":
                    self.pset(x + i, y + j, col)
                elif pixel == "o":
                    if face is not None:
                        self.pset(x + i, y + j, face)
                elif pixel != ".":
                    self.pset(x + i, y + j, int(pixel, 16))

    def icon_in(self, x, y, w, h, pattern, col, face=None):
        """Draw a pattern with its drawn pixels centered in the box."""
        bx, by, bw, bh = ink_box(tuple(pattern))
        self.icon(x + (w - bw) // 2 - bx, y + (h - bh) // 2 - by, pattern, col, face)

    def arrow_down(self, x, y, col):
        for k in range(3):
            self.hline(x + k, y + k, 5 - 2 * k, col)

    def dashed_rect(self, x, y, w, h, col1, col2, phase=0):
        for i in range(w):
            col = col1 if (i + phase) // 2 % 2 == 0 else col2
            self.pset(x + i, y, col)
            self.pset(x + i, y + h - 1, col)
        for j in range(h):
            col = col1 if (j + phase) // 2 % 2 == 0 else col2
            self.pset(x, y + j, col)
            self.pset(x + w - 1, y + j, col)
