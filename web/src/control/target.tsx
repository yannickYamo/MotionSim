// The law on a target (T9, T27; D343): in the loop through the lab's test, with the time each
// step takes there, and live, running free beside the twin while its gains are set, the gains
// as set taken back into the design in one press. Until a board is plugged in, the target is
// one emulated on this machine, and it says so. Only where the engine runs on this machine.

import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Refused } from "../api/answers";
import { runRequest, setParam } from "./actions";
import { Chart } from "./chart";
import { control } from "./client";
import { Overlaid, type OwnC } from "./ownc";
import { timePlot } from "./plots";
import { lab } from "./store";
import { Icon } from "./ui";

type Pil = OwnC & { step_time: { median_us: number; worst_us: number; share_median: number; share_worst: number } };
type Trace = { t: number[]; wires: Record<string, number[]> };
type Started = { wires: string[]; settable: { name: string; block: string; param: string }[]; twin: Trace };
type Edit = { block: string; param: string; value: number; was: number };
type Stopped = { said: string; write_back: { edits: Edit[] } };

const why = (e: unknown) =>
  e instanceof Refused && e.fix ? `${e.reason}. ${e.fix}` : String((e as Error)?.message ?? e);

/** In the loop: the lab's test with the law stepped on the target, judged alike, and its step time. */
function InTheLoop() {
  const [said, setSaid] = useState("");
  const [r, setR] = useState<Pil | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    setR(null);
    setSaid("Running the law on the target, a sample at a time through the lab's test…");
    try {
      const got = await control.pil<Pil>({ ...(runRequest(lab.get()) as object), target: "emulated" });
      setR(got);
      // the route says what the step time is: instructions on the emulated core, a least time
      setSaid(got.said);
    } catch (e) {
      setSaid(`It was not run on the target: ${why(e)}.`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" className="ghost" aria-busy={busy || undefined} onClick={() => void go()}>
        <Icon name="cpu" />
        Run it in the loop on the target
      </button>
      <p className="quiet small" role="status">
        {said}
      </p>
      {r ? <Overlaid r={r} /> : null}
    </>
  );
}

/** The live trace beside the twin's at the same samples, on one chart. */
function LiveChart({ live, twin, wire }: { live: Trace; twin: Trace; wire: string }) {
  if (!live.t.length) return null;
  const plot = timePlot({
    title: `${wire}, the board and the twin`,
    yLabel: wire,
    t: twin.t,
    traces: [
      { name: "the twin", values: twin.wires[wire] ?? [], cls: "s1" },
      { name: "the board", values: live.wires[wire] ?? [], t: live.t, cls: "s2" },
    ],
    from: twin.t[0] ?? 0,
    to: twin.t[twin.t.length - 1] ?? 0,
  });
  return (
    <figure className="lab-plot">
      <Chart svg={plot.svg} title={`${wire}, the board and the twin`} time={plot.time} />
    </figure>
  );
}

const joined = (a: Trace, b: Trace): Trace => ({
  t: [...a.t, ...b.t],
  wires: Object.fromEntries(Object.keys(b.wires).map((w) => [w, [...(a.wires[w] ?? []), ...b.wires[w]]])),
});

/** What the running board has streamed, read every quarter second while it runs. */
function useLiveRead(on: Started | null): [Trace, () => void] {
  const [live, setLive] = useState<Trace>({ t: [], wires: {} });
  const next = useRef(0);
  useEffect(() => {
    if (!on) return;
    const tick = setInterval(() => {
      void control.liveRead<Trace & { next: number }>({ since: next.current }).then(
        (got) => {
          next.current = got.next;
          setLive((was) => joined(was, got));
        },
        () => undefined,
      );
    }, 250);
    return () => clearInterval(tick);
  }, [on]);
  const reset = () => {
    next.current = 0;
    setLive({ t: [], wires: {} });
  };
  return [live, reset];
}

/** A figure of the running board, set to a value; and the press that stops it. */
function LiveForm({ on, said, stop }: { on: Started; said: (s: string) => void; stop: () => void }) {
  const [figure, setFigure] = useState(on.settable[0]?.name ?? "");
  const [value, setValue] = useState("");
  const set = async () => {
    try {
      const got = await control.liveSet<{ was: number; value: number }>({ name: figure, value: Number(value) });
      said(`${figure} set on the running board: ${got.was.toPrecision(4)} → ${got.value.toPrecision(4)}.`);
    } catch (e) {
      said(`It was not set: ${why(e)}.`);
    }
  };
  return (
    <form className="lab-live-set" onSubmit={(e) => (e.preventDefault(), void set())}>
      <select aria-label="Figure to set" value={figure} onChange={(e) => setFigure(e.currentTarget.value)}>
        {on.settable.map((x) => (
          <option key={x.name} value={x.name}>{`${x.block}.${x.param}`}</option>
        ))}
      </select>
      <input
        aria-label="Its value"
        inputMode="decimal"
        value={value}
        onChange={(e) => setValue(e.currentTarget.value)}
      />
      <button type="submit" className="ghost" disabled={!value || !Number.isFinite(Number(value))}>
        Set on the board
      </button>
      <button type="button" className="ghost" onClick={stop}>
        Stop
      </button>
    </form>
  );
}

/** Live: the board running free, read as it runs, a figure set on it, and the figures as set
 *  taken back into the design. */
function Live() {
  const [on, setOn] = useState<Started | null>(null);
  const [live, reset] = useLiveRead(on);
  const [said, setSaid] = useState("");
  const [done, setDone] = useState<Stopped | null>(null);
  const start = async () => {
    setDone(null);
    reset();
    try {
      setOn(await control.liveStart<Started>(runRequest(lab.get())));
      setSaid("The board (emulated on this machine) runs the test on its own time, beside the twin.");
    } catch (e) {
      setSaid(`The board did not start: ${why(e)}.`);
    }
  };
  const stop = async () => {
    try {
      const got = await control.liveStop<Stopped>({});
      setDone(got);
      setSaid(got.said);
    } catch (e) {
      setSaid(`The link did not stop cleanly: ${why(e)}.`);
    } finally {
      setOn(null);
    }
  };
  const edits = done?.write_back.edits ?? [];
  const take = () => edits.forEach((e) => setParam(e.block, e.param, e.value));
  return (
    <>
      {on ? (
        <LiveForm on={on} said={setSaid} stop={() => void stop()} />
      ) : (
        <button type="button" className="ghost" onClick={() => void start()}>
          <Icon name="plug" />
          Tune it live on the board
        </button>
      )}
      <p className="quiet small" role="status">
        {said}{" "}
        {edits.length ? (
          <button type="button" className="link" onClick={take}>
            Take {edits.length === 1 ? "this gain" : "these gains"} into the design
          </button>
        ) : null}
      </p>
      {on && on.wires[0] ? <LiveChart live={live} twin={on.twin} wire={on.wires[0]} /> : null}
    </>
  );
}

/** Both, under the C export. */
export function OnTarget() {
  if (api.mode() !== "server") return null;
  return (
    <div className="lab-on-target">
      <InTheLoop />
      <Live />
    </div>
  );
}
