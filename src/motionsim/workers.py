"""Worker processes for work that is many independent pieces.

A motion followed is many instants, each solved as if it lasted, and what an instant gives
depends on nothing but what it asks of the stage. The server starts a few processes when it
starts; a follower hands them the instants it is about to reach and takes what they find. It
is the same function on the same inputs in another process, so the figures are the same to
the last bit, and the server's threads, which share one interpreter, are left free meanwhile.

With no pool (the command line, a test, the engine in the browser) or a pool that fails,
`each` gives None and the work is done where it is asked, as it always was. Nothing here
changes what is worked out: only where.
"""

from __future__ import annotations

import hashlib
import logging
import os
import pickle
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import BrokenExecutor, Executor, Future
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

MOST = 4  # processes at most: an answer is a second or two of work, and the machine has other uses
LEAST = 2  # and at least: one process only moves the work somewhere else, and adds the carrying
LEAST_EACH = 4  # pieces a process is worth starting on; fewer are done where they are asked
MOST_EACH = 32  # pieces handed over at a time: what is let go of, or gives way, does so within one
LOOK = 0.05  # s between looks at whether the caller should stop or give way while it waits
PRELOAD = ("motionsim.transient",)  # what a worker has imported before its first piece

_lock = threading.Lock()
_pool: Executor | None = None
_count = 0
_warming: list[Future] = []
_aside = 0  # pieces begun aside and not yet done: each holds a process for seconds


def usual() -> int:
    """How many processes a server starts: the machine's cores less two (the server's own
    thread and the person's browser), and MOST at most. MOTIONSIM_WORKERS says otherwise;
    0 is none."""
    said = os.environ.get("MOTIONSIM_WORKERS", "")
    wanted = min(int(said), 16) if said.strip().isdigit() else min(MOST, _cores() - 2)
    return wanted if wanted >= LEAST else 0


def _cores() -> int:
    """The cores this process may run on: fewer than the machine's where it is held to some."""
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def start(count: int | None = None) -> int:
    """Start the processes, each with the engine imported before any work reaches it. Returns
    how many there are: none where the machine cannot start them, which is not a fault."""
    global _pool, _count
    wanted = usual() if count is None else count
    with _lock:
        if _pool is not None or wanted < LEAST:
            return _count
        try:
            import multiprocessing
            from concurrent.futures import ProcessPoolExecutor

            # Never a plain fork of a server with threads running: a server that holds only the
            # imports forks the workers (POSIX), or each is started afresh (elsewhere).
            methods = multiprocessing.get_all_start_methods()
            context = multiprocessing.get_context("forkserver" if "forkserver" in methods else "spawn")
            if context.get_start_method() == "forkserver":
                context.set_forkserver_preload(list(PRELOAD))
            pool = ProcessPoolExecutor(max_workers=wanted, mp_context=context, initializer=_with_the_server)
            warming = [pool.submit(_warm) for _ in range(wanted)]  # not waited for: the server answers meanwhile
        except Exception as exc:  # no processes on this machine (a sandbox, the browser)
            log.info("no worker processes: %s", exc)
            return 0
        _pool, _count = pool, wanted
        _warming[:] = warming
        return _count


def ready(timeout: float | None = None) -> bool:
    """Wait until every process has the engine imported: True once they have. For whoever
    times a server that has long been running; a server itself never waits."""
    from concurrent.futures import wait

    return not wait(list(_warming), timeout).not_done


def stop() -> None:
    """Stop the processes: work not begun is dropped, and nothing is left running."""
    global _pool, _count
    with _lock:
        pool, _pool, _count = _pool, None, 0
        _warming.clear()
    if pool is not None:
        pool.shutdown(wait=True, cancel_futures=True)


@contextmanager
def running(count: int | None = None) -> Iterator[int]:
    """The processes for as long as a server runs: started with it, stopped with it, also
    where the server is told to end (SIGTERM), which by itself would stop nothing."""
    restore = _ending_on_term()
    try:
        yield start(count)
    finally:
        stop()
        restore()


def _ending_on_term() -> Callable[[], None]:
    """SIGTERM made an ordinary exit, where nothing else handles it and this is the main
    thread: what is being closed on the way out is then closed. Returns what puts it back."""
    import signal

    def end(*_: object) -> None:
        raise SystemExit(128 + signal.SIGTERM)

    try:
        if signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL:
            return lambda: None
        signal.signal(signal.SIGTERM, end)
    except ValueError:  # not the main thread: the signal is not this one's to take
        return lambda: None

    def restore() -> None:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)

    return restore


def _given_up(pool: Executor) -> None:
    """A pool whose processes have died is not asked again: from here the work is done in place."""
    global _pool, _count
    with _lock:
        if _pool is pool:
            _pool, _count = None, 0
    pool.shutdown(wait=False, cancel_futures=True)


def count() -> int:
    """How many processes there are to hand work to: 0 where it is done in place."""
    return _count


def _with_the_server() -> None:
    """In a worker: end when the server that started it is gone, however it went. A server
    that is killed stops nothing itself, and a worker left behind would wait for ever."""
    import multiprocessing
    from multiprocessing.connection import wait

    server = multiprocessing.parent_process()
    if server is None:
        return

    def watch() -> None:
        wait([server.sentinel])
        os._exit(0)

    threading.Thread(target=watch, name="with-the-server", daemon=True).start()


def _warm() -> None:
    import importlib

    for name in PRELOAD:
        importlib.import_module(name)


@dataclass(frozen=True)
class Shared:
    """What every piece of one job needs, pickled once and known to the workers by its name."""

    token: str
    blob: bytes

    @classmethod
    def of(cls, value: object) -> Shared:
        blob = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
        return cls(hashlib.sha1(blob, usedforsecurity=False).hexdigest(), blob)


# In a worker: the job it worked on last, unpickled once.
_held: tuple[str, Any] | None = None


def _pieces(work: Callable[[Any, Any], Any], shared: Shared, items: list) -> list:
    global _held
    if _held is None or _held[0] != shared.token:
        _held = (shared.token, pickle.loads(shared.blob))
    return [work(_held[1], item) for item in items]


def _parts(items: list, processes: int) -> list[list]:
    """The items in runs of neighbours: a run a process where they are few, and no run longer
    than MOST_EACH or shorter than LEAST_EACH."""
    runs = max(1, min(processes, len(items) // LEAST_EACH))
    size = min(-(-len(items) // runs), MOST_EACH)
    return [items[k : k + size] for k in range(0, len(items), size)]


def each(
    work: Callable[[Any, Any], Any], shared: Shared, items: list, between: Callable[[], None] | None = None
) -> list | None:
    """`work(shared's value, item)` for every item, on the worker processes, in the items'
    order. None where it was not done there (no pool, too few items, a pool that failed):
    the caller then does the work in place, which gives the same. `between` is called every
    LOOK seconds while the caller waits, as it is between the pieces of work done in place: it
    may wait, to give way, or raise, to stop; what was handed over and not begun is then
    taken back. The processes a piece begun `aside` holds are not waited for: the items go to
    the others, and are done in place where fewer than LEAST are left."""
    pool = _pool
    free = _count - _aside
    if pool is None or len(items) < 2 * LEAST_EACH or free < LEAST:
        return None
    asked: list[Future] = []
    try:
        asked = [pool.submit(_pieces, work, shared, part) for part in _parts(items, free)]
        _waited(asked, between)
        return [found for future in asked for found in future.result()]
    except Exception as exc:
        # A process that died, or a piece that failed there: done again in place, where a
        # failure of the work itself is raised as it always was.
        _taken_back(asked)
        if isinstance(exc, BrokenExecutor):
            _given_up(pool)
        log.warning("the worker processes did not answer (%s): worked out in place", exc)
        return None
    except BaseException:
        _taken_back(asked)  # the caller was told to stop: nothing of its work is left waiting
        raise


def _one(work: Callable[..., Any], *args: Any) -> Any:
    return work(*args)


def aside(work: Callable[..., Any], *args: Any) -> Callable[[], Any]:
    """`work(*args)` begun on a worker process while the caller goes on; the callable returned
    gives its result, worked out in place where there is no pool or the process failed."""
    global _aside
    pool = _pool
    if pool is None:
        return lambda: work(*args)
    try:
        future = pool.submit(_one, work, *args)
    except Exception:  # a pool shut down meanwhile
        return lambda: work(*args)
    with _lock:
        _aside += 1
    future.add_done_callback(_no_longer_aside)

    def result() -> Any:
        try:
            return future.result()
        except BrokenExecutor:
            _given_up(pool)
        except Exception as exc:
            log.warning("the worker process did not answer (%s): worked out in place", exc)
        return work(*args)

    return result


def _no_longer_aside(_: Future) -> None:
    global _aside
    with _lock:
        _aside -= 1


def _waited(asked: list[Future], between: Callable[[], None] | None) -> None:
    from concurrent.futures import FIRST_EXCEPTION, wait

    waiting = set(asked)
    while waiting:
        done, waiting = wait(waiting, None if between is None else LOOK, return_when=FIRST_EXCEPTION)
        if any(future.exception() is not None for future in done):
            return  # raised where the results are read
        if between is not None and waiting:
            between()


def _taken_back(asked: list[Future]) -> None:
    for future in asked:
        future.cancel()
