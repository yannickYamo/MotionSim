"""The machine a timing was taken on: its processor, its count of cores, the cores the timed
process is held to and the Python version, so that a baseline is only ever held against the
machine, and the cores, it was recorded on.

Where some cores are faster than others the same answer takes about twice as long on a slow
one, and a timing would say where the machine happened to put it. The timed process is held to
the fast cores (D319), found by each core's highest frequency."""

from __future__ import annotations

import os
import platform
from pathlib import Path


def _processor() -> str:
    info = Path("/proc/cpuinfo")
    if info.exists():
        for line in info.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def fast_cores() -> frozenset[int] | None:
    """The cores faster than the rest, of those this process may run on; None where all are
    alike or it cannot be told (not Linux, no frequencies given)."""
    try:
        cores = os.sched_getaffinity(0)
        most = {c: int(Path(f"/sys/devices/system/cpu/cpu{c}/cpufreq/cpuinfo_max_freq").read_text()) for c in cores}
    except (AttributeError, OSError, ValueError):
        return None
    fast = frozenset(c for c, f in most.items() if f == max(most.values()))
    return fast if len(fast) < len(most) else None


UNPINNED = "MOTIONSIM_PERF_UNPINNED"  # set: the timed process is left where the machine puts it


def hold_to_fast() -> None:
    """Hold this process, and every thread it starts from here on, to the fast cores. Worker
    processes already started stay where the machine puts them."""
    fast = fast_cores()
    if fast and not os.environ.get(UNPINNED):
        os.sched_setaffinity(0, fast)


def _cores() -> str:
    fast = fast_cores()
    return f"held to {len(fast)} fast cores of {os.cpu_count()}" if fast else f"{os.cpu_count()} cores"


def tag() -> str:
    return f"{_processor()} | {_cores()} | Python {platform.python_version()}"
