from types import MethodType
from weakref import WeakMethod


class Property:
    """An observable attribute. Each instance keeps its own value."""

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return instance.__dict__.get(self.name, self.default)

    def __set__(self, instance, value):
        if instance.__dict__.get(self.name, self.default) != value:
            instance.__dict__[self.name] = value
            instance.dispatch(self.name, value)


class EventDispatcher:
    """Listeners bound by property or event name receive (source, *args).

    Bound methods are held weakly, so binding a widget to a longer-lived
    object does not keep the widget alive.
    """

    events = ()

    def __init__(self):
        self._listeners = {}

    def _check(self, name):
        if isinstance(getattr(type(self), name, None), Property):
            return
        if any(name in cls.__dict__.get("events", ()) for cls in type(self).__mro__):
            return
        raise ValueError(f"{type(self).__name__} has no event or property '{name}'")

    def bind(self, **callbacks):
        for name, callback in callbacks.items():
            self._check(name)
            if not callable(callback):
                raise TypeError(f"Listener for '{name}' must be callable")
            listeners = self._listeners.setdefault(name, {})
            key = _key(callback)
            if key in listeners and listeners[key]() is not None:
                continue
            if isinstance(callback, MethodType):
                listeners[key] = WeakMethod(callback)
            else:
                listeners[key] = lambda callback=callback: callback
        return self

    def unbind(self, **callbacks):
        for name, callback in callbacks.items():
            self._check(name)
            self._listeners.get(name, {}).pop(_key(callback), None)
        return self

    def dispatch(self, name, *args):
        listeners = self._listeners.get(name)
        if not listeners:
            return
        for key, reference in tuple(listeners.items()):
            # A listener may unbind another one during this dispatch.
            if listeners.get(key) is not reference:
                continue
            callback = reference()
            if callback is None:
                del listeners[key]
            else:
                callback(self, *args)


def _key(callback):
    if isinstance(callback, MethodType):
        return id(callback.__self__), callback.__func__
    return id(callback)


def sync(source, source_name, target, target_name):
    """Keep two properties equal, starting from the source value."""
    setattr(target, target_name, getattr(source, source_name))
    source.bind(**{source_name: lambda _, value: setattr(target, target_name, value)})
    target.bind(**{target_name: lambda _, value: setattr(source, source_name, value)})
