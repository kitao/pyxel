from .properties import EventDispatcher
from .widget import Widget

_TRANSITIONS = {
    "linear": lambda t: t,
    "in_quad": lambda t: t * t,
    "out_quad": lambda t: 1 - (1 - t) ** 2,
    "in_out_quad": lambda t: 2 * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 2 / 2,
}


class Animation(EventDispatcher):
    """Move numeric attributes of a widget to target values over frames.

    The widget's tree advances it in update(). Starting another animation of
    the same attribute replaces the earlier one for that attribute.
    """

    events = ("complete",)

    def __init__(self, *, duration, transition="linear", **values):
        super().__init__()
        if duration < 0 or transition not in _TRANSITIONS:
            raise ValueError("Invalid animation duration or transition")
        if not values:
            raise ValueError("An animation needs at least one attribute")
        self.duration = duration
        self.transition = transition
        self.values = values

    def start(self, widget):
        starts = {}
        for name, end in self.values.items():
            start = getattr(widget, name)
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                raise TypeError(f"Animated attribute '{name}' must be numeric")
            starts[name] = start
        state = widget.root._state()
        state.animations = [
            a
            for a in state.animations
            if a[0] is not widget or not set(a[1].values) & set(self.values)
        ]
        state.animations.append([widget, self, starts, 0])
        return self

    def stop(self, widget):
        state = widget.root._state()
        state.animations = [
            a for a in state.animations if a[0] is not widget or a[1] is not self
        ]


def advance(state):
    finished = []
    for entry in tuple(state.animations):
        widget, animation, starts, elapsed = entry
        if not widget.shown:
            continue
        elapsed += 1
        entry[3] = elapsed
        t = 1 if animation.duration == 0 else min(1, elapsed / animation.duration)
        eased = _TRANSITIONS[animation.transition](t)
        for name, end in animation.values.items():
            start = starts[name]
            value = start + (end - start) * eased
            setattr(widget, name, end if t >= 1 else value)
        if t >= 1:
            finished.append(entry)
    for entry in finished:
        if entry in state.animations:
            state.animations.remove(entry)
            entry[1].dispatch("complete", entry[0])


class Sprite(Widget):
    """Play equal-size cells of an image in turn, interval frames each."""

    events = ("complete",)

    def __init__(self, image, frames, *, interval=4, loop=True, colkey=0, **kw):
        frames = tuple(frames)
        if not frames or interval <= 0:
            raise ValueError("A sprite needs frames and a positive interval")
        super().__init__(**kw)
        self.image, self.frames = image, frames
        self.interval, self.loop, self.colkey = interval, loop, colkey
        self.index = 0
        self.elapsed = 0
        self.playing = True

    def restart(self):
        self.index = 0
        self.elapsed = 0
        self.playing = True

    def on_update(self):
        if not self.playing:
            return
        self.elapsed += 1
        if self.elapsed < self.interval:
            return
        self.elapsed = 0
        index = self.index + 1
        if not self.loop and index >= len(self.frames):
            self.index = len(self.frames) - 1
            self.playing = False
            self.dispatch("complete")
        else:
            self.index = index % len(self.frames)

    def on_draw(self, g):
        u, v = self.frames[self.index]
        g.blt(0, 0, self.image, u, v, self.width, self.height, self.colkey)
