// Your own C against the design: the firmware's control law, chosen as its .c and .h files, run
// closed loop against the same plant as the lab's control, judged alike, the two runs drawn on
// one chart with where they first part marked (T22, D342). One press: choosing the files runs it.
// Only where the engine runs on this machine: the browser's own engine cannot build C.

import { useRef, useState } from "react";
import { api } from "../api";
import { Refused } from "../api/answers";
import { runRequest } from "./actions";
import { Chart } from "./chart";
import { control } from "./client";
import { timePlot } from "./plots";
import { lab } from "./store";
import { Icon } from "./ui";

type Series = { t: number[]; wires: Record<string, number[]> };
type Side = { level?: string; series?: Series; refused?: { refused: string } };

/** What /api/control/own answers. */
export type OwnC = {
  ours: Side;
  theirs: Side;
  first_difference: { wire: string | null; unit?: string; t: number; ours: number; theirs: number } | null;
  compared: string[];
  said: string;
};

/** The wire drawn: where they part, else the first compared that both runs give. */
function drawnWire(r: OwnC): string | undefined {
  const both = (w: string) => !!r.ours.series?.wires[w] && !!r.theirs.series?.wires[w];
  const first = r.first_difference?.wire;
  return first && both(first) ? first : r.compared.find(both);
}

export function Overlaid({ r }: { r: OwnC }) {
  const wire = drawnWire(r);
  const [a, b] = [r.ours.series, r.theirs.series];
  if (!wire || !a || !b) return null;
  const unit = r.first_difference?.unit;
  const f = r.first_difference;
  const plot = timePlot({
    title: `${wire}, the lab's control and yours`,
    yLabel: unit ? `${wire}, ${unit}` : wire,
    t: a.t,
    traces: [
      { name: "the lab's", values: a.wires[wire], cls: "s1" },
      { name: "yours", values: b.wires[wire], t: b.t, cls: "s2" },
    ],
    from: a.t[0],
    to: a.t[a.t.length - 1],
    mark: f?.wire ? { t: f.t, label: "they part" } : undefined,
  });
  return (
    <figure className="lab-plot">
      <Chart svg={plot.svg} title={`${wire}, the lab's control and yours`} time={plot.time} />
    </figure>
  );
}

async function texts(list: FileList): Promise<Record<string, string>> {
  const files: Record<string, string> = {};
  for (const f of Array.from(list)) files[f.name] = await f.text();
  return files;
}

/** The press under the C export: choose the files, and the two runs come back side by side. */
export function OwnCPress() {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [r, setR] = useState<OwnC | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  if (api.mode() !== "server") return null;
  const run = async (list: FileList | null) => {
    if (!list?.length || busy) return;
    setBusy(true);
    setR(null);
    setSaid("Building your C and running it against the design beside the lab's control…");
    try {
      const answer = await control.own<OwnC>({ ...(runRequest(lab.get()) as object), files: await texts(list) });
      setR(answer);
      setSaid(answer.said);
    } catch (e) {
      const why = e instanceof Refused && e.fix ? `${e.reason}. ${e.fix}` : String((e as Error)?.message ?? e);
      setSaid(`Your C was not run: ${why}.`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="lab-own-c" data-parted={r ? (r.first_difference ? "yes" : "no") : undefined}>
      <button
        type="button"
        className="ghost lab-own-c-go"
        aria-busy={busy || undefined}
        onClick={() => picker.current?.click()}
      >
        <Icon name="code" />
        Run your own C against this design
      </button>
      <input
        ref={picker}
        type="file"
        hidden
        accept=".c,.h"
        multiple
        onChange={(e) => void run(e.currentTarget.files)}
      />
      <p className="quiet small" role="status">
        {said}
      </p>
      {r ? <Overlaid r={r} /> : null}
    </div>
  );
}
