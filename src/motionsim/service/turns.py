"""Whose turn it is on one server: an answer the person is waiting for goes first, and a
search asked beside it waits.

The server answers each request on a thread of its own, and the threads share one
interpreter: a search that works beside an answer makes the answer take twice as long. A
search that can wait (`waiting`) asks `give_way` between two instants of a motion it follows:
it stands still while an answer is being worked out (`answering`), goes on from the same
instant after, and so finds what it would have found alone.

What the page asks beside an answer and shows elsewhere (`beside`: the parts ranked for a
stage, what the control lab proposes, what the part can drive) is not begun while an answer
is being worked out, and gives way like a search once begun.

All stop there, with `Stopped`, once whoever asked has gone: a page that changed its design
has let the answer to the one before go, and following its motion to the end would only
take the processor from the answer it now waits for.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from motionsim.transient import BETWEEN

LOOK = 0.05  # s: how often a search looks whether it is still wanted, and a wait looks again


class Stopped(BaseException):
    """What is being worked out is no longer wanted: whoever asked has gone. Not a fault, and
    nothing the handling of faults on the way should catch."""


@dataclass
class _Asked:
    gone: Callable[[], bool]
    waits: bool  # a search, which gives way to answers
    looked: float = 0.0


BREATH = 0.05  # s a request beside an answer lets pass for that answer to be asked
_turn = threading.Condition()
_answers = 0  # answers being worked out now
_asked: ContextVar[_Asked | None] = ContextVar("asked", default=None)


@contextmanager
def _working(asked: _Asked) -> Iterator[None]:
    mine = _asked.set(asked)
    between = BETWEEN.set(give_way)
    try:
        yield
    finally:
        BETWEEN.reset(between)
        _asked.reset(mine)


@contextmanager
def answering(gone: Callable[[], bool] | None = None) -> Iterator[None]:
    """An answer is being worked out: searches that can wait do, until it is given. It is
    left where it is once `gone` says nobody waits for it."""
    global _answers
    with _turn:
        _answers += 1
    try:
        with _working(_Asked(gone or _never, waits=False)):
            yield
    finally:
        with _turn:
            _answers -= 1
            _turn.notify_all()


@contextmanager
def waiting(gone: Callable[[], bool] | None = None) -> Iterator[None]:
    """What is worked out here is a search that can wait: it gives way to answers between
    the instants of the motions it follows, and stops once `gone` says nobody reads it."""
    with _working(_Asked(gone or _never, waits=True)):
        yield


@contextmanager
def beside(gone: Callable[[], bool] | None = None) -> Iterator[None]:
    """What is worked out here is read beside an answer, not in it: it is begun once no answer
    is being worked out, gives way to one like a search, and stops once nobody reads it."""
    asked = _Asked(gone or _never, waits=True)
    with _working(asked):
        _stand(asked)
        yield


def _stand(asked: _Asked) -> None:
    """Still, while an answer is being worked out; Stopped once nobody waits for this. The page
    asks an answer and what goes beside it in one breath, in either order: this lets that
    breath pass first, so the answer asked a moment after is the one it stands for."""
    with _turn:
        _turn.wait_for(lambda: _answers > 0, timeout=BREATH)
    while True:
        if asked.gone():
            raise Stopped
        with _turn:
            if _turn.wait_for(lambda: not _answers, timeout=LOOK):
                return


def _never() -> bool:
    return False


def give_way() -> None:
    """Between two instants of a motion followed: on at once, unless this is a search and an
    answer is being worked out, which it waits for. Stopped where nobody waits for it any more
    (looked at every LOOK seconds, and all the while a search stands still)."""
    asked = _asked.get()
    if asked is None:
        return
    held = asked.waits and _answers
    if not held and time.monotonic() - asked.looked < LOOK:
        return
    while True:
        if asked.gone():
            raise Stopped
        if not asked.waits:
            break
        with _turn:
            if _turn.wait_for(lambda: not _answers, timeout=LOOK):
                break
    asked.looked = time.monotonic()
