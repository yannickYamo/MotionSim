"""A power stage solved again with the same parts and conditions gives what it gave before: the
searches, a second ask and a part swapped elsewhere in the path ask the same stages at the same
points many times. The key is the stage's request, the one object its solve takes (its `key()`),
each part in it by a fingerprint of its content (a part is read fresh from its file on every ask), so nothing is kept by hand and
nothing goes stale: a changed part is another key. A refusal or a runaway is remembered as
what the stage gives too, and raised again.

A copy goes in and a copy comes out, as the service's own store of answers does
(service/remembered.py, which keeps whole answers to a request; this keeps the stages a
search or a swap asks for again inside them). The server answers on several threads, so the
store is held under a lock."""

from __future__ import annotations

import copy
import functools
import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any, TypeVar

from motionsim.device.schema import Device
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal

# Enough for the unit's answer and a few swaps beside it (each entry a solved stage, some kB).
MOST = 4096
F = TypeVar("F", bound=Callable[..., Any])
_kept: OrderedDict[tuple, tuple[bool, Any]] = OrderedDict()
_lock = threading.Lock()
counts = {"asked": 0, "found": 0}


def fingerprint(device: Device) -> str:
    return hashlib.blake2b(device.model_dump_json().encode(), digest_size=16).hexdigest()


class _Unkeyed(Exception):
    """An argument with no value to key on: the stage is solved, not remembered."""


def _value(v: Any) -> Hashable:
    if callable(getattr(v, "key", None)):  # a stage's request (DcDcOp, AcOutOp): its own key
        return (type(v).__name__, v.key())
    if isinstance(v, Device):
        return ("device", fingerprint(v))
    try:
        hash(v)
    except TypeError as exc:
        raise _Unkeyed from exc
    return v


def clear() -> None:
    with _lock:
        _kept.clear()
        counts.update(asked=0, found=0)


def remembered(fn: F) -> F:
    """The stage solve `fn`, remembered by the value of its arguments."""
    name = f"{fn.__module__}.{fn.__qualname__}"

    @functools.wraps(fn)
    def solve(*args: Any, **kwargs: Any) -> Any:
        try:
            key = (name, tuple(_value(a) for a in args), tuple(sorted((k, _value(v)) for k, v in kwargs.items())))
        except _Unkeyed:
            return fn(*args, **kwargs)
        with _lock:
            counts["asked"] += 1
            entry = _kept.get(key)
            if entry is not None:
                counts["found"] += 1
                _kept.move_to_end(key)
        if entry is not None:
            ok, found = entry
            if ok:
                return copy.deepcopy(found)
            raise copy.copy(found).with_traceback(None)
        try:
            found = fn(*args, **kwargs)
        except (Refusal, ThermalRunaway) as exc:
            _keep(key, (False, exc))
            raise
        _keep(key, (True, copy.deepcopy(found)))
        return found

    return solve  # type: ignore[return-value]


def _keep(key: tuple, entry: tuple[bool, Any]) -> None:
    with _lock:
        _kept[key] = entry
        _kept.move_to_end(key)
        while len(_kept) > MOST:
            _kept.popitem(last=False)
