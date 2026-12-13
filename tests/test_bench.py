"""The bench in the twin: the equipment proposed and edited, the scope's view of a trace, the
procedure in order with its bands and stops, the tests the twin fails on a bench with their
fixes (one press clears each), and the run as a script held against a fake instrument."""

from __future__ import annotations

import socketserver
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
from test_control_bench import started, workspace

from motionsim.bench import equipment as eq
from motionsim.bench.scope import Chain, hidden_share, seen
from motionsim.errors import Refusal
from motionsim.service.routes import dispatch

KEY = "example-mosfet"
DRIVE_ORDER = [
    "double_pulse", "pwm_test", "current_loop", "no_load", "locked_rotor", "load_step", "efficiency_map", "thermal",
]  # fmt: skip


@pytest.fixture(scope="module")
def ws():
    return workspace()


@pytest.fixture(scope="module")
def design(ws) -> dict:
    return started(KEY, ws)


def planned(data: dict, ws) -> dict:
    status, body = dispatch("/api/bench/plan", data, ws)
    assert status == 200, body
    return body


@pytest.fixture(scope="module")
def drive(design, ws) -> dict:
    return planned(design, ws)


@pytest.fixture(scope="module")
def unit(ws) -> dict:
    return planned({"unit": {}}, ws)


# The scope's view, held to first principles.


def test_a_step_through_one_pole_rises_in_the_time_its_bandwidth_says() -> None:
    t = np.linspace(-50e-9, 200e-9, 5001).tolist()
    y = [0.0 if x < 0 else 1.0 for x in t]
    chain = Chain(probe_bw=100e6, scope_bw=1e12, delay=0.0, rate=1e11, record=1e7, bits=16)
    st, sy = seen(t, y, chain)
    a, b = np.interp(0.1, sy, st), np.interp(0.9, sy, st)
    # One pole: 10% to 90% in ln(9)/(2π·bw) = 0.35/bw.
    assert b - a == pytest.approx(np.log(9) / (2 * np.pi * 100e6), rel=0.03)


def test_the_delay_shifts_the_trace_and_the_bits_step_it() -> None:
    t = np.linspace(0, 1e-6, 1001).tolist()
    y = (np.sin(2 * np.pi * 2e6 * np.asarray(t))).tolist()
    st, sy = seen(t, y, Chain(1e12, 1e12, delay=50e-9, rate=1e9, record=1e6, bits=3))
    assert st[0] == pytest.approx(50e-9)
    assert len(set(np.round(sy, 9))) <= 2**3 + 1


def test_a_peak_between_two_samples_is_lost_as_a_scope_loses_it() -> None:
    t = np.linspace(0, 1e-6, 100001).tolist()
    y = [1.0 if 0.5003e-6 < x < 0.5006e-6 else 0.0 for x in t]  # 0.3 ns wide
    fast = seen(t, y, Chain(1e12, 1e12, 0.0, rate=1e11, record=1e7, bits=12))[1]
    slow = seen(t, y, Chain(1e12, 1e12, 0.0, rate=1e9, record=1e7, bits=12))[1]
    assert hidden_share(y, fast, 0.0) < 0.05 and hidden_share(y, slow, 0.0) > 0.9


# The equipment.


def test_the_proposal_is_in_round_ratings_over_the_designs_steady_point(drive) -> None:
    supply = next(i for i in drive["equipment"] if i["id"] == "supply")
    figures = {f["name"]: f["value"] for f in supply["figures"]}
    assert figures["v_max"] == 60.0 and figures["i_limit"] == 50.0  # 48 V and 33 A, a quarter over, rounded up
    assert {i["id"] for i in drive["equipment"]} == {"supply", "dyno", "vprobe", "iprobe", "scope"}
    assert eq.usual(41.3) == 50.0 and eq.usual(0.95) == 1.0 and eq.usual(120.0) == 120.0


def test_an_edit_names_an_item_and_a_figure_or_is_refused_in_words() -> None:
    items = [eq.supply(48.0, 30.0, "feeds the link")]
    edited = eq.edited(items, {"supply.i_limit": 70, "supply": {"r_out": 0.005}})
    assert edited[0]["i_limit"] == 70.0 and edited[0]["r_out"] == 0.005 and edited[0].given == {"i_limit", "r_out"}
    assert items[0]["i_limit"] == 40.0  # the proposal is left as it was
    for bad, field in (({"dyno.torque": 3}, "equipment"), ({"supply.amps": 3}, "equipment.supply"),
                       ({"supply.i_limit": -1}, "equipment.supply.i_limit")):  # fmt: skip
        with pytest.raises(Refusal) as refused:
            eq.edited(items, bad)
        assert refused.value.field == field


# The procedure.


def test_the_drives_tests_run_in_the_bring_ups_order_with_the_firmwares_modes(drive) -> None:
    from motionsim.control.codegen.fw_project import MODES

    assert [t["id"] for t in drive["tests"]] == DRIVE_ORDER
    modes = {m for m, _, _ in MODES}
    assert [t["mode"]["id"] for t in drive["tests"]][:3] == [None, "pwm_test", "current"]
    assert all(t["mode"]["id"] in modes | {None} for t in drive["tests"])
    for t in drive["tests"]:
        assert t["stops"] and t["setup"]["equipment"] and t["source"]["instrument"] == "supply"
        assert all(s["limit"] > 0 for s in t["stops"])


def test_a_test_the_scheme_cannot_be_given_stands_untwinned_and_the_rest_are_twinned(design, ws, monkeypatch) -> None:
    from motionsim.bench import drive as bench_drive

    def refused(*_):
        raise Refusal("the scheme reads no speed command", "take a speed scheme")

    monkeypatch.setattr(bench_drive, "load_step", refused)
    plan = planned(design, ws)
    assert [t["id"] for t in plan["tests"]] == DRIVE_ORDER
    step = plan["tests"][DRIVE_ORDER.index("load_step")]
    assert step["trace"] is None and not step["fails"] and step["mode"]["id"] == "full"
    assert step["setup"]["settings"] == ["not twinned: the scheme reads no speed command", "take a speed scheme"]
    assert plan["tests"][DRIVE_ORDER.index("no_load")]["trace"] is not None
    assert step["untwinned"] and "1 could not be twinned" in plan["lead"] and "day's 7 tests" in plan["lead"]
    # The script never drives a test without stops: it is named in its head and left out of its run.
    from motionsim.bench.scpi import script

    text = script(plan)
    assert "load_step: left out of this run, not twinned" in text and '"id": "load_step"' not in text


def test_every_simulation_of_the_day_is_begun_before_the_first_is_read(design, drive, ws, monkeypatch) -> None:
    from motionsim import workers

    said: list[tuple[str, str]] = []

    def aside(work, route: str, *rest):
        said.append(("begun", route))

        def read():
            said.append(("read", route))
            return work(route, *rest)

        return read

    monkeypatch.setattr(workers, "aside", aside)
    assert planned(design, ws) == drive
    first = next(k for k, (what, _) in enumerate(said) if what == "read")
    # The switching event, then the four control lab tests at the design and its two corners.
    assert [route for _, route in said[:first]] == ["/api/event"] + 12 * ["/api/control/run"]


def test_the_day_run_on_the_worker_processes_is_the_same_to_the_last_bit(design, drive, ws) -> None:
    from motionsim import workers

    assert workers.start(2) == 2
    try:
        assert planned(design, ws) == drive
    finally:
        workers.stop()


def test_each_trace_lies_in_its_band_and_the_scope_shows_it_beside_the_ideal(drive) -> None:
    for t in drive["tests"]:
        tr = t["trace"]
        if tr is None:
            assert t["points"], t["id"]
            continue
        low = np.interp(tr["t"], tr["low_t"], tr["low"])
        high = np.interp(tr["t"], tr["high_t"], tr["high"])
        span = max(tr["ideal"]) - min(tr["ideal"]) or 1.0
        assert np.all(low <= np.asarray(tr["ideal"]) + 1e-6 * span), t["id"]
        assert np.all(np.asarray(tr["ideal"]) <= high + 1e-6 * span), t["id"]
        assert len(tr["scope"]) == len(tr["scope_t"]) and len(tr["scope"]) <= 2000
    dp = drive["tests"][0]["trace"]
    assert dp["ideal_peak"] > 48.0 * 1.3 and dp["scope_peak"] <= dp["ideal_peak"] and not dp["hides"]


def test_the_map_holds_its_points_with_their_bands(drive) -> None:
    points = next(t for t in drive["tests"] if t["id"] == "efficiency_map")["points"]
    assert len(points) >= 12
    assert all(p["low"] <= p["efficiency"] <= p["high"] < 1.0 for p in points)


# The twin fails first.


def test_the_twin_fails_what_the_bench_would_with_the_figure_and_the_fix(drive) -> None:
    fails = {(f["test"], f["item"], f["figure"]): f for f in drive["fails"]}
    assert set(fails) == {
        ("double_pulse", "iprobe", "delay"), ("current_loop", "dyno", "speed_bw"), ("no_load", "supply", "i_limit"),
    }  # fmt: skip
    start = fails[("no_load", "supply", "i_limit")]
    assert start["said"].startswith("the supply current-limits at the start") and start["needed"] > 50.0
    assert start["set"] == {"supply.i_limit": 60.0}
    dyno = fails[("current_loop", "dyno", "speed_bw")]
    assert (
        dyno["have"] == 20.0
        and dyno["needed"] == pytest.approx(255, rel=0.02)
        and dyno["set"] == {"dyno.speed_bw": 300.0}
    )
    assert drive["lead"].startswith("The rehearsal ran the bench day's 8 tests on this bench: 3 would fail there")


def test_each_fix_taken_clears_its_failure(design, drive, ws) -> None:
    taken = {k: v for f in drive["fails"] for k, v in f["set"].items()}
    again = planned({**design, "equipment": taken}, ws)
    assert again["fails"] == [] and "every one passes" in again["lead"]


def test_a_probe_too_slow_for_the_overshoot_is_failed_with_the_bandwidth_that_shows_it(design, drive, ws) -> None:
    taken = {k: v for f in drive["fails"] for k, v in f["set"].items()}
    slow = planned({**design, "equipment": taken | {"vprobe.bw": 20e6, "scope.bw": 50e6}}, ws)
    (fail,) = slow["fails"]
    trace = slow["tests"][0]["trace"]
    assert fail["item"] == "vprobe" and fail["figure"] == "bw" and trace["hides"]
    assert trace["scope_peak"] < trace["ideal_peak"] and "hide 11% of the 30.5 V overshoot" in fail["said"]
    assert fail["set"]["vprobe.bw"] >= 25e6
    shown = planned({**design, "equipment": taken | {"scope.bw": 50e6} | fail["set"]}, ws)
    assert shown["fails"] == []


def test_a_unit_is_planned_per_stage_and_then_together(unit) -> None:
    ids = [t["id"] for t in unit["tests"]]
    assert ids == [
        "bus.double_pulse", "bus.pwm_test", "inverter.double_pulse", "inverter.pwm_test", "bus.load_step",
        "inverter.load_step", "aux.load_step", "charger.start", "unit.together",
    ]  # fmt: skip
    kinds = {i["kind"] for i in unit["equipment"]}
    assert {"battery", "grid", "eload", "mains", "supply"} <= kinds
    fails = {(f["test"], f["item"], f["figure"]) for f in unit["fails"]}
    assert ("bus.load_step", "eload", "slew") in fails and ("charger.start", "mains", "va") in fails
    double = unit["tests"][0]["trace"]
    assert double["ideal_peak"] > 800.0 and double["ideal_peak"] < 1080.0  # over the bus, under the stop


def test_a_request_with_neither_a_design_nor_a_unit_is_refused(ws) -> None:
    status, body = dispatch("/api/bench/plan", {"equipment": {}}, ws)
    assert status == 422 and body["field"] == "design"


# The script.


class Fake(socketserver.StreamRequestHandler):
    """An instrument that keeps every command and answers each query with its own figure."""

    def handle(self) -> None:
        for raw in self.rfile:
            line = raw.decode().strip()
            self.server.heard.append(line)  # type: ignore[attr-defined]
            if line.endswith("?") or "? " in line:
                answer = self.server.answers.get(line.split(" ")[0], "1")  # type: ignore[attr-defined]
                self.wfile.write(f"{answer}\n".encode())


def fake(answers: dict) -> socketserver.ThreadingTCPServer:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Fake)
    server.daemon_threads = True
    server.heard, server.answers = [], answers  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def closed(*servers: socketserver.ThreadingTCPServer) -> None:
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def script(design, drive, ws, tmp_path_factory) -> Path:
    status, body = dispatch("/api/bench/script", design, ws)
    assert status == 200 and body["name"] == "bench_run.py" and len(body["fails"]) == len(drive["fails"])
    path = tmp_path_factory.mktemp("bench") / "bench_run.py"
    path.write_text(body["text"], encoding="utf-8")
    return path


def ran(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(script), "--yes", "--interval", "0", *args],
        capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip


def test_a_dry_run_prints_every_command_and_connects_to_nothing(script) -> None:
    got = ran(script, "--dry-run")
    assert got.returncode == 0, got.stderr
    assert "supply <- SOURce:VOLTage 48" in got.stdout and "supply <- CURRent:PROTection 50" in got.stdout
    assert "battery" not in got.stdout  # a drive's plan drives no battery emulator
    assert got.stdout.count("\n1. ") == 1 and "8 tests run within their stops" in got.stdout


def test_the_run_drives_the_instruments_and_reads_its_stops_between_steps(script) -> None:
    supply, scope = (
        fake({"MEASure:CURRent?": "1.2", "*IDN?": "fake,supply,0,1"}),
        fake({"MEASure:VOLTage:MAXimum?": "60"}),
    )
    try:
        got = ran(
            script,
            "--supply",
            f"127.0.0.1:{supply.server_address[1]}",
            "--scope",
            f"127.0.0.1:{scope.server_address[1]}",
        )
    finally:
        closed(supply, scope)
    assert got.returncode == 0, got.stdout + got.stderr
    heard = supply.heard  # type: ignore[attr-defined]
    assert heard[:3] == ["*RST", "*CLS", "*IDN?"] and "CURRent:PROTection:STATe ON" in heard
    assert heard.count("OUTPut ON") == 8 and heard[-1] == "OUTPut OFF"
    assert "MEASure:VOLTage:MAXimum? CHANnel1" in scope.heard  # type: ignore[attr-defined]


def test_a_stop_read_past_its_limit_turns_everything_off_and_ends_the_run(script) -> None:
    # 2 A: past the PWM test's 1.8 A, a leg conducting through.
    supply = fake({"MEASure:CURRent?": "2.0"})
    try:
        got = ran(script, "--supply", f"127.0.0.1:{supply.server_address[1]}")
    finally:
        closed(supply)
    assert got.returncode == 2 and "STOPPED: PWM test" in got.stderr and "more than 1.8 A" in got.stderr
    heard = supply.heard  # type: ignore[attr-defined]
    assert heard[-1] == "OUTPut OFF" and heard.count("OUTPut ON") == 2  # the second test never went on


# The command line.


def test_the_command_line_plans_says_what_fails_and_writes_the_script(tmp_path, capsys) -> None:
    from motionsim import cli

    design = tmp_path / "design.yaml"
    assert cli.main(["design", "init", "--device", KEY, "-o", str(design)]) == 0
    capsys.readouterr()
    assert cli.main(["bench", "plan", str(design), "--json"]) == 3
    import json

    found = json.loads(capsys.readouterr().out)
    levers = [f"{k}={v}" for f in found["fails"] for k, v in f["set"].items()]
    script = tmp_path / "run.py"
    sets = [x for lever in levers for x in ("--set", lever)]
    assert cli.main(["bench", "script", str(design), "-o", str(script), *sets]) == 0
    text = script.read_text(encoding="utf-8")
    assert "PLAN = json.loads" in text and "Every test passes on the equipment planned" in text
    assert cli.main(["bench", "plan", str(design), "--set", "supply=60"]) == 2
