"""What the agent's tools do, by tool group: the design (`design`), the control lab (`lab`), its
runs and sweeps (`runs`), the files exported (`files`) and the Design Pack (`packs`), each on
the one shared session (`core`). `Bench` is all of them together."""

from __future__ import annotations

from motionsim.app.bench.design import DesignTools
from motionsim.app.bench.packs import PackTools
from motionsim.app.bench.runs import RunTools

__all__ = ["Bench"]


class Bench(DesignTools, RunTools, PackTools):
    """What the tools do, on one workspace, one store and the shared session."""
