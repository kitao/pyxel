from dataclasses import dataclass

from .properties import EventDispatcher
from .widget import Widget

_TRANSITIONS = {
    "linear": lambda t: t,
    "in_quad": lambda t: t * t,
    "out_quad": lambda t: 1 - (1 - t) ** 2,
    "in_out_quad": lambda t: 2 * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 2 / 2,
}


# Move numeric attributes of a widget to target values over frames. The
# widget's tree advances it in update(). Starting another animation of the same
# attribute replaces the earlier one for that attribute.
class Animation(EventDispatcher):
    # Variables:
    #   none
    #
    # Events:
    #   complete (widget)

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
        for run in state.animations:
            if run.widget is widget:
                for name in self.values:
                    run.starts.pop(name, None)
        state.animations[:] = [run for run in state.animations if run.starts]
        state.animations.append(_Run(widget, self, starts))
        return self

    def stop(self, widget):
        state = widget.root._state()
        state.animations = [
            run
            for run in state.animations
            if run.widget is not widget or run.animation is not self
        ]


# Play equal-size cells of an image in turn, interval frames each.
class Sprite(Widget):
    # Variables:
    #   none
    #
    # Events:
    #   complete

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


@dataclass(eq=False)
class _Run:
    widget: object
    animation: Animation
    starts: dict
    elapsed: int = 0


def advance(state):
    finished = []
    for run in tuple(state.animations):
        if not run.widget.shown:
            continue
        run.elapsed += 1
        animation = run.animation
        t = 1 if animation.duration == 0 else min(1, run.elapsed / animation.duration)
        eased = _TRANSITIONS[animation.transition](t)
        for name in tuple(run.starts):
            if name not in run.starts:
                continue
            start, end = run.starts[name], animation.values[name]
            value = start + (end - start) * eased
            setattr(run.widget, name, end if t >= 1 else value)
        if t >= 1:
            finished.append(run)

    for run in finished:
        if run in state.animations:
            state.animations.remove(run)
            run.animation.dispatch("complete", run.widget)
