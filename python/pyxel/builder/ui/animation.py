from .events import EventDispatcher
from .widget import Widget


class Animation(EventDispatcher):
    """Interpolate numeric attributes in seconds on the target widget's clock."""

    events = ("on_complete",)

    def __init__(self, *, duration, transition="linear", **values):
        super().__init__()
        if duration < 0 or transition not in ("linear", "out_quad"):
            raise ValueError("Invalid animation duration or transition")
        if not values:
            raise ValueError("An animation needs at least one attribute")
        self.duration = duration
        self.transition = transition
        self.values = values

    def start(self, widget):
        router = widget.router
        for name, end in self.values.items():
            start = getattr(widget, name)
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                raise TypeError(f"Animation attribute {name} must be numeric")
        for name, end in self.values.items():
            router.animations[widget, name] = (self, getattr(widget, name), end, 0)
        return self

    def cancel(self, widget):
        animations = widget.router.animations
        for key, entry in tuple(animations.items()):
            if key[0] is widget and entry[0] is self:
                del animations[key]

    @staticmethod
    def advance(router, dt):
        complete = set()
        for key, entry in tuple(router.animations.items()):
            if router.animations.get(key) is not entry:
                continue
            widget, name = key
            if not all(w.visible for w in widget.ancestors()):
                continue
            animation, start, end, elapsed = entry
            elapsed += dt
            if elapsed >= animation.duration:
                del router.animations[key]
                setattr(widget, name, end)
                if widget.root is router.root:
                    complete.add((animation, widget))
            else:
                t = elapsed / animation.duration
                if animation.transition == "out_quad":
                    t = 1 - (1 - t) ** 2
                router.animations[key] = (animation, start, end, elapsed)
                setattr(widget, name, start + (end - start) * t)
        for animation, widget in complete:
            if widget.root is router.root and not any(
                w is widget and e[0] is animation
                for (w, _), e in router.animations.items()
            ):
                animation.dispatch("on_complete", widget)


class Sprite(Widget):
    """Draw equal-size sprite-sheet cells. Positions and delays are in pixels and seconds."""

    events = ("on_complete",)

    def __init__(self, *args, image, frames, interval=0.12, loop=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.frames = tuple(frames)
        if not self.frames or interval <= 0:
            raise ValueError("Sprite needs frames and a positive interval")
        self.image = image
        self.interval = interval
        self.loop = loop
        self.playing = True
        self.index = 0
        self.elapsed = 0

    def restart(self):
        self.index = 0
        self.elapsed = 0
        self.playing = True

    def on_update(self, dt):
        if not self.playing:
            return
        self.elapsed += dt
        steps = int(self.elapsed / self.interval)
        if not steps:
            return
        self.elapsed -= steps * self.interval
        index = self.index + steps
        if not self.loop and index >= len(self.frames):
            self.index = len(self.frames) - 1
            self.playing = False
            self.dispatch("on_complete")
        else:
            self.index = index % len(self.frames)

    def on_draw(self, c):
        u, v = self.frames[self.index]
        c.blt(0, 0, self.image, u, v, self.width, self.height, 0)
