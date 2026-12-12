"""Builders for linear devices, whose losses have closed-form solutions."""

from __future__ import annotations

import pytest

from motionsim.device import (
    Chip,
    ConductionModel,
    Curve,
    Device,
    FosterNetwork,
    Package,
    Ratings,
    Source,
    SwitchingEnergy,
    Topology,
)

SRC = Source(kind="synthetic")
I_MAX = 200.0
V_REF = 300.0


def line(tj: float, offset: float, slope: float) -> Curve:
    return Curve(tj=tj, current=[0.0, I_MAX], value=[offset, offset + slope * I_MAX])


def energy(slope: float) -> SwitchingEnergy:
    return SwitchingEnergy(curves=[line(25.0, 0.0, slope)], v_ref=V_REF, source=SRC)


def linear_device(
    *,
    sw_curves: list[Curve],
    d_curves: list[Curve],
    k_on: float = 0.0,
    k_off: float = 0.0,
    k_rr: float = 0.0,
    rth_sw: float = 1.0,
    rth_d: float = 1.0,
    rth_cs: float = 0.0,
    topology: Topology = Topology.discrete,
) -> Device:
    return Device(
        vendor="synthetic",
        part_number="LINEAR",
        technology="Si IGBT",
        ratings=Ratings(v_max=600, i_nominal=30, tj_max=150),
        package=Package(topology=topology, rth_case_sink=rth_cs, rth_mutual=0.0),
        switch=Chip(
            kind="igbt",
            conduction=ConductionModel(curves=sw_curves, source=SRC),
            e_on=energy(k_on),
            e_off=energy(k_off),
            thermal=FosterNetwork(r=[rth_sw], tau=[0.01], source=SRC),
        ),
        diode=Chip(
            kind="diode",
            conduction=ConductionModel(curves=d_curves, source=SRC),
            e_rr=energy(k_rr),
            thermal=FosterNetwork(r=[rth_d], tau=[0.01], source=SRC),
        ),
    )


# ---------- two made-up SiC modules for comparisons, and a pytest option ----------

SIC = """\
schema_version: 1
vendor: synthetic
part_number: {name}
technology: SiC MOSFET
ratings: {{v_max: 650, i_nominal: 30, tj_max: 175}}
package: {{topology: six_pack, rth_case_sink: 0.1}}
switch:
  kind: mosfet
  conduction:
    source: {{kind: synthetic}}
    curves:
      - {{tj: 25, current: [0, 60], value: [0.0, 3.0]}}
      - {{tj: 150, current: [0, 60], value: [0.0, 4.2]}}
  reverse:
    source: {{kind: synthetic}}
    curves:
      - {{tj: 25, current: [0, 60], value: [3.0, 4.5]}}
  e_on:
    v_ref: 400
    source: {{kind: synthetic}}
    curves:
      - {{tj: 25, current: [0, 60], value: [0, 0.30e-3]}}
      - {{tj: 150, current: [0, 60], value: [0, 0.33e-3]}}
  e_off:
    v_ref: 400
    source: {{kind: synthetic}}
    curves:
      - {{tj: 25, current: [0, 60], value: [0, 0.12e-3]}}
      - {{tj: 150, current: [0, 60], value: [0, 0.13e-3]}}
  e_rr:
    v_ref: 400
    source: {{kind: synthetic}}
    curves:
      - {{tj: 25, current: [0, 60], value: [0, 0.03e-3]}}
  thermal:
    source: {{kind: synthetic}}
    r: {r}
    tau: [0.001, 0.01, 0.1]
"""


def sic_files(folder) -> None:
    """A SiC module, and the same one with a poor thermal path, as device files in a folder."""
    (folder / "sic.device.yaml").write_text(SIC.format(name="SIC-650V-30A", r="[0.15, 0.4, 0.45]"), encoding="utf-8")
    (folder / "sic-hot.device.yaml").write_text(SIC.format(name="SIC-HOT", r="[0.6, 1.6, 1.8]"), encoding="utf-8")


def pytest_addoption(parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="rewrite the golden figures from the code as it is: only where a change in results is meant",
    )


def pytest_configure(config) -> None:
    """The evals are kept beside the package, not in it: tests reach them from the repository
    root. (The marker the reader's eval runs under, `reader_eval`, is named in pyproject.toml.)"""
    import sys
    from pathlib import Path

    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    # The package figures kept between runs go to a folder of the test run's own, never the
    # user's: every test, and every command a test starts, works them out afresh at first.
    import os
    import tempfile

    os.environ.setdefault("MOTIONSIM_CACHE", tempfile.mkdtemp(prefix="motionsim-cache-"))


def zth(network, t):
    """Thermal impedance of a Foster network at time t after a power step, K/W, written out
    here as the sum of its stages so that a test holds the engine to the formula."""
    import numpy as np

    if network.tau is None:
        raise ValueError("this thermal model has no time constants; only steady state is known")
    t = np.asarray(t, dtype=float)
    return (np.asarray(network.r) * (1 - np.exp(-t[..., None] / np.asarray(network.tau)))).sum(axis=-1)


def load_trajectory(path):
    """A trajectory file as the command line reads it."""
    from motionsim.files import read_text
    from motionsim.trajectory import parse_trajectory

    return parse_trajectory(read_text(path, "trajectory", "trajectory"))


@pytest.fixture(autouse=True)
def _no_model_from_the_shell(monkeypatch):
    """No test reads a language model's address, model or key from the shell it was started
    in: a test that wants one sets it."""
    from motionsim.observe import provider

    taken = {"ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL", "MOTIONSIM_LLM_MODEL", *provider.SETS_UP, *provider.KEYS_IN}
    for name in sorted(taken):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _nothing_kept_from_another_test():
    """Each test asks the engine afresh: an answer kept for another test, one that changed
    some part of the engine for its own sake, is never handed to this one."""
    from motionsim.power import solved
    from motionsim.power.system import edge
    from motionsim.service import remembered
    from motionsim.service.unit import meetings

    remembered.forget()
    solved.clear()  # nor a power stage solved for another test, or with a solver it patched
    edge.forget()  # and no search starts where another test's ended
    meetings._motor_started.cache_clear()  # nor a motor's start worked out for another
    yield
