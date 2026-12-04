from dataclasses import dataclass, replace
from types import MethodType
from weakref import WeakMethod


class Property:
    """An immutable default and an independent observable value on each instance."""

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return instance.__dict__.get(self.name, self.default)

    def __set__(self, instance, value):
        if self.__get__(instance) != value:
            instance.__dict__[self.name] = value
            instance._changed(self.name, value)


class EventDispatcher:
    events = ()

    def __init__(self):
        self._bindings = {}
        self._versions = {}

    def _check_name(self, name):
        if not isinstance(getattr(type(self), name, None), Property) and not any(
            name in cls.__dict__.get("events", ()) for cls in type(self).__mro__
        ):
            raise ValueError(f"Unknown event or property: {name}")

    def bind(self, **callbacks):
        for name, callback in callbacks.items():
            self._check_name(name)
            if not callable(callback):
                raise TypeError(f"Callback for {name} must be callable")
            listeners = self._bindings.setdefault(name, {})
            key = self._key(callback)
            if key not in listeners or listeners[key]() is None:
                if isinstance(callback, MethodType):
                    try:
                        listeners[key] = WeakMethod(callback)
                        continue
                    except TypeError:
                        pass
                listeners[key] = lambda callback=callback: callback

    @staticmethod
    def _key(callback):
        if isinstance(callback, MethodType):
            return id(callback.__self__), callback.__func__
        return id(callback)

    def unbind(self, **callbacks):
        for name, callback in callbacks.items():
            self._check_name(name)
            self._bindings.get(name, {}).pop(self._key(callback), None)

    def _changed(self, name, value):
        version = self._versions.get(name, 0) + 1
        self._versions[name] = version
        self._notify(name, (value,), version)

    def dispatch(self, name, *args):
        self._check_name(name)
        self._notify(name, args, None)

    def _notify(self, name, args, version):
        listeners = self._bindings.get(name, {})
        for key, reference in tuple(listeners.items()):
            if version is not None and self._versions[name] != version:
                break
            if listeners.get(key) is reference:
                callback = reference()
                if callback is None:
                    del listeners[key]
                else:
                    callback(self, *args)


@dataclass(frozen=True)
class InputEvent:
    kind: str
    pointer: object = 0
    device: str = "mouse"
    x: int = 0
    y: int = 0
    button: int = 0
    key: int = 0
    text: str = ""
    dx: int = 0
    dy: int = 0
    shift: bool = False
    control: bool = False
    alt: bool = False
    repeat: bool = False
    _router: object = None
    caret: int = 0
    data: object = None
    source: object = None
    clicks: int = 0
    time: float | None = None

    def local(self, widget, router):
        x, y = widget.origin
        return replace(self, x=self.x - x, y=self.y - y, _router=router)

    def grab(self, widget):
        self._router.grab(self.pointer, widget, self.button)

    def offer_drag(self, widget, data):
        self._router.drags.offer(widget, self, data)
