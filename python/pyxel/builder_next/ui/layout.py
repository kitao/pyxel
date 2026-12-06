from .widget import Widget


class Gap(Widget):
    """Make the next gap in a Row or Column exactly size (default: a group gap)."""

    kind = "gap"

    def __init__(self, size=None, **kw):
        super().__init__(**kw)
        self.size = size


class Fill(Widget):
    """Take the space left in a Row or Column, so what follows sits at the end."""

    kind = "fill"

    def __init__(self, grow=1, **kw):
        super().__init__(grow=grow, **kw)


class _Box(Widget):
    """Children in a line, sized by measure() and spaced by the theme.

    align places children across the line (start, center, end, or stretch);
    a child's align_self overrides it. No child is larger than the box.
    """

    horizontal = True

    def __init__(self, *children, gap=None, align=None, **kw):
        super().__init__(*children, **kw)
        self.gap = gap
        self.align = align or ("start" if self.horizontal else "stretch")

    def _main(self, size):
        return size[0] if self.horizontal else size[1]

    def _cross(self, size):
        return size[1] if self.horizontal else size[0]

    def _spaced(self):
        """Pairs of (child, gap before it) for the visible children."""
        theme = self.theme
        result = []
        previous = None
        forced = None
        for child in self.children:
            if not child.visible:
                continue
            if isinstance(child, Gap):
                forced = theme.group_gap if child.size is None else child.size
                continue
            if previous is None:
                gap = forced or 0
            elif forced is not None:
                gap = forced
            elif isinstance(child, Fill) or isinstance(previous, Fill):
                gap = 0
            elif self.gap is not None:
                gap = self.gap
            else:
                gap = self.natural_gap(previous, child)
            result.append((child, gap))
            previous, forced = child, None
        return result

    def natural_gap(self, previous, child):
        return 0

    def preferred_size(self):
        main = cross = 0
        for child, gap in self._spaced():
            size = child.measure()
            main += gap + (0 if child.grow else self._main(size))
            cross = max(cross, self._cross(size))
        return (main, cross) if self.horizontal else (cross, main)

    def layout(self):
        spaced = self._spaced()
        sizes = [child.measure() for child, _ in spaced]
        length = self.width if self.horizontal else self.height
        depth = self.height if self.horizontal else self.width
        used = sum(gap for _, gap in spaced) + sum(
            0 if child.grow else self._main(size)
            for (child, _), size in zip(spaced, sizes)
        )
        weights = sum(child.grow for child, _ in spaced)
        extra = max(0, length - used)
        pos = 0
        for (child, gap), size in zip(spaced, sizes):
            pos += gap
            if child.grow:
                main = extra * child.grow // weights
                extra -= main
                weights -= child.grow
            else:
                main = self._main(size)
            align = child.align_self or self.align
            fixed_cross = child.fixed_height if self.horizontal else child.fixed_width
            if align == "stretch" and fixed_cross is None:
                cross = depth
            else:
                cross = min(depth, self._cross(size))
            offset = {"start": 0, "center": (depth - cross) // 2, "end": depth - cross}[
                "start" if align == "stretch" else align
            ]
            if self.horizontal:
                child.x, child.y, child.width, child.height = pos, offset, main, cross
            else:
                child.x, child.y, child.width, child.height = offset, pos, cross, main
            pos += main

    def air_below(self):
        bottoms = [
            child.y + child.height + child.air_below() for child in self.children
        ]
        return max([0, *(b - self.height for b in bottoms)])


class Row(_Box):
    """Children left to right. The gap between two neighbors depends on their
    kinds (see Theme.gap_between) unless gap is given."""

    horizontal = True

    def natural_gap(self, previous, child):
        return self.theme.gap_between(previous.kind, child.kind)


class Column(_Box):
    """Children top to bottom, row_gap apart plus any shadow the upper one
    casts; panels are panel_gap apart."""

    horizontal = False

    def natural_gap(self, previous, child):
        theme = self.theme
        if "panel" in (previous.kind, child.kind):
            return theme.panel_gap
        return theme.row_gap + previous.air_below()


class Overlay(Widget):
    """Children stacked on the same rectangle, later ones on top."""

    def preferred_size(self):
        sizes = [child.measure() for child in self.children if child.visible]
        return (
            max((s[0] for s in sizes), default=0),
            max((s[1] for s in sizes), default=0),
        )

    def layout(self):
        for child in self.children:
            child.x = child.y = 0
            child.width, child.height = self.width, self.height
