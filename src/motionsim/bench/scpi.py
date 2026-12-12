"""The bench run as one script: the plan's sequence over SCPI, its stops read between steps.

The script is plain Python with no dependency past the standard library: raw sockets to each
instrument's SCPI port (5025 unless given), IEEE 488.2 common commands (*RST, *CLS, *IDN?,
*OPC?) and SCPI-99 subsystems (SOURce:VOLTage, SOURce:CURRent, CURRent:PROTection, OUTPut,
MEASure, TRIGger, INITiate). It names no instrument maker. `--dry-run` prints every command and
connects to nothing. An instrument left without an address is not driven, and its stops are the
operator's to watch, said so. A stop read past its limit turns every source and load off and
ends the run with status 2.
"""

from __future__ import annotations

import json

# The stops the script reads, by instrument and what is read: the SCPI query.
READS = {
    ("supply", "current"): "MEASure:CURRent?",
    ("supply", "voltage"): "MEASure:VOLTage?",
    ("battery", "current"): "MEASure:CURRent?",
    ("battery", "voltage"): "MEASure:VOLTage?",
    ("eload", "current"): "MEASure:CURRent?",
    ("scope", "peak"): "MEASure:VOLTage:MAXimum? CHANnel1",
}

BODY = r'''
import argparse
import socket
import sys
import time

READS = {tuple(k.split("/")): v for k, v in READ_TABLE.items()}
DRIVEN = ("supply", "battery", "eload")  # what is turned off when the run stops


class Stopped(Exception):
    pass


class Instrument:
    """One instrument over SCPI on a raw socket; in a dry run, its commands printed only."""

    def __init__(self, name, address, dry):
        self.name, self.dry, self.sock, self.buf = name, dry, None, b""
        if dry or not address:
            return
        host, _, port = address.partition(":")
        self.sock = socket.create_connection((host, int(port or 5025)), timeout=5.0)

    def write(self, command):
        print(f"  {self.name} <- {command}")
        if self.sock:
            self.sock.sendall((command + "\n").encode("ascii"))

    def query(self, command):
        self.write(command)
        if not self.sock:
            return None
        while b"\n" not in self.buf:
            got = self.sock.recv(4096)
            if not got:
                raise ConnectionError(f"{self.name} closed the connection")
            self.buf += got
        line, _, self.buf = self.buf.partition(b"\n")
        answer = line.decode("ascii").strip()
        print(f"  {self.name} -> {answer}")
        return answer


def used():
    """The instruments the plan drives or reads."""
    named = set()
    for test in PLAN:
        named |= {x["instrument"] for x in (test.get("source"), test.get("load")) if x}
        named |= {s["instrument"] for s in test["stops"] if (s["instrument"], s["measure"]) in READS}
    return [n for n in ("supply", "battery", "eload", "scope") if n in named]


def connect(args):
    bench = {}
    for name in used():
        address = getattr(args, name)
        if address or args.dry_run:
            bench[name] = Instrument(name, address, args.dry_run)
    for inst in bench.values():
        inst.write("*RST")
        inst.write("*CLS")
        inst.query("*IDN?")
    return bench


def configure(test, bench):
    src = test.get("source")
    if src and src["instrument"] in bench:
        inst = bench[src["instrument"]]
        inst.write(f"SOURce:VOLTage {src['voltage']:.6g}")
        inst.write(f"SOURce:CURRent {src['current']:.6g}")
        inst.write(f"CURRent:PROTection {src['current']:.6g}")
        inst.write("CURRent:PROTection:STATe ON")
        inst.write("OUTPut ON")
        inst.query("*OPC?")
    load = test.get("load")
    if load and load["instrument"] in bench:
        inst = bench[load["instrument"]]
        inst.write(f"SOURce:CURRent {load['current']:.6g}")
        inst.write("OUTPut ON")
    if "scope" in bench:
        peak = next((s["limit"] for s in test["stops"] if s["instrument"] == "scope"), None)
        bench["scope"].write("TRIGger:SOURce CHANnel1")
        if peak is not None:
            bench["scope"].write(f"TRIGger:LEVel {0.5 * peak:.6g}")
        bench["scope"].write("INITiate")


def check(test, bench, when):
    """Every stop of the test the bench can read: past its limit, the run stops."""
    for s in test["stops"]:
        query = READS.get((s["instrument"], s["measure"]))
        if query is None or s["instrument"] not in bench:
            continue
        answer = bench[s["instrument"]].query(query)
        if answer is None:
            continue
        value = abs(float(answer))
        if value > s["limit"]:
            raise Stopped(f"{test['title']}, {when}: {s['instrument']} {s['measure']} {value:.4g} {s['unit']} "
                          f"past {s['limit']:.4g} {s['unit']}: {s['said']}")


def safe(bench):
    for name in DRIVEN:
        if name in bench:
            try:
                bench[name].write("OUTPut OFF")
            except OSError as exc:
                print(f"  {name}: could not be turned off ({exc}): turn it off by hand", file=sys.stderr)


def watched(test, bench):
    """The stops the script cannot read: the operator's."""
    return [s for s in test["stops"] if (s["instrument"], s["measure"]) not in READS or s["instrument"] not in bench]


def run_test(n, test, bench, args):
    print(f"\n{n}. {test['title']}")
    print(f"   firmware: {test['mode']}")
    for line in test["setup"]:
        print(f"   set-up: {line}")
    for s in watched(test, bench):
        print(f"   watch: {s['said']}")
    if not args.yes and not args.dry_run:
        input("   press Enter when the set-up is made and the firmware is in its mode ")
    configure(test, bench)
    check(test, bench, "as set up")
    for _ in range(args.reads):
        time.sleep(args.interval)
        check(test, bench, "while it ran")
    for name in DRIVEN:
        if name in bench:
            bench[name].write("OUTPut OFF")


def main(argv=None):
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("supply", "battery", "eload", "scope"):
        ask.add_argument(f"--{name}", help=f"the {name}'s address, host[:port] (port 5025 unless given)")
    ask.add_argument("--dry-run", action="store_true", help="print the commands, connect to nothing")
    ask.add_argument("--yes", action="store_true", help="do not wait for the operator between tests")
    ask.add_argument("--only", help="run the test with this id alone")
    ask.add_argument("--reads", type=int, default=3, help="readings of the stops while a test runs")
    ask.add_argument("--interval", type=float, default=0.5, help="seconds between them")
    args = ask.parse_args(argv)
    tests = [t for t in PLAN if not args.only or t["id"] == args.only]
    bench = connect(args)
    try:
        for n, test in enumerate(tests, 1):
            run_test(n, test, bench, args)
    except Stopped as exc:
        safe(bench)
        print(f"\nSTOPPED: {exc}", file=sys.stderr)
        return 2
    except BaseException:
        safe(bench)
        raise
    safe(bench)
    print(f"\n{len(tests)} tests run within their stops.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def _test(t: dict) -> dict:
    setup = t["setup"]
    return {
        "id": t["id"],
        "title": t["title"],
        "mode": t["mode"]["id"] or t["mode"]["said"],
        "setup": list(setup["settings"]) + list(setup["connections"]),
        "source": t.get("source"),
        "load": t.get("load"),
        "stops": [{k: s[k] for k in ("instrument", "measure", "limit", "unit", "said")} for s in t["stops"]],
    }


def script(found: dict) -> str:
    """The plan's procedure as one runnable script."""
    # A test the twin could not run has no stops: the script never drives it.
    plan = [_test(t) for t in found["tests"] if not t.get("untwinned")]
    reads = {f"{a}/{b}": q for (a, b), q in READS.items()}
    fails = [f"#   {f['test']}: {f['said']}; {f['fix']}" for f in found["fails"]]
    fails += [
        f"#   {t['id']}: left out of this run, not twinned ({t['untwinned']}); run it by hand"
        for t in found["tests"]
        if t.get("untwinned")
    ]
    head = [
        "#!/usr/bin/env python3",
        '"""The bench run, in the order the twin planned it, its stops read between steps over SCPI.',
        "",
        "python bench_run.py --dry-run                       print every command, connect to nothing",
        "python bench_run.py --supply 192.0.2.10 --scope 192.0.2.11   run, the others watched by the operator",
        '"""',
        "",
        "# Written by MotionSim's bench plan. "
        + ("Every test passes on the equipment planned." if not fails else "Read these before the run:"),
        *fails,
        "",
        "import json",
        "",
        'PLAN = json.loads(r"""',
        json.dumps(plan, indent=1),
        '""")',
        f"READ_TABLE = {json.dumps(reads)}",
    ]
    return "\n".join(head) + "\n" + BODY
