// The front end as a block of the design, on a drive fed from the mains: between the power budget
// and the power switch, where the power meets it. Its row says the circuit in force, its state
// with why, the mains it takes and the link it gives; its door says what it loses and why it is
// the one, then the four ways: its circuits against each other, its own figures, its own part.

import { frontEndNow } from "../actions/frontend";
import { Refused } from "../api";
import type { PathAnswer } from "../api";
import { num, sentence, watts } from "../format";
import { icon } from "../icons";
import { app } from "../store";
import { frontSwitches } from "../stageparts";
import { frontEndCard, frontEndPresses, frontEndSection, solved } from "./frontend";
import { short } from "./pathline";
import { stateOf } from "./doorsetup";
import { ACCEPTS, actsDoor, dropFor } from "./blockacts";
import type { BlockRow } from "./blocks";
import { driveWhy, withOwn } from "./whyfigures";

type Tone = NonNullable<BlockRow["tone"]>;
const RANK: Tone[] = ["ok", "undecided", "caution", "fail"];

/** The mains in a few words: 230 V, one phase. */
export function mainsSaid(): string {
  const c = app.state.conditions;
  return `${num(Number(c.mains_v) || 230)} V ${c.mains_phases === "3" ? "three-phase" : "one phase"} mains`;
}

/** The front end's state: the worst of its own checks and its inductor's on the path. */
function frontState(a: PathAnswer | null): Pick<BlockRow, "tone" | "why"> {
  const answer = frontEndNow();
  if (answer instanceof Refused) return { tone: "fail", why: sentence(answer.message) };
  const r = solved()?.result;
  const stage = a?.stages.find((s) => s.id === "front_end");
  const onPath = stage ? stateOf(stage) : null;
  const raised = (r?.checks ?? []).filter((x) => x.level !== "ok");
  const worst = [...raised].sort((x, y) => RANK.indexOf(y.level) - RANK.indexOf(x.level))[0];
  const own = worst ? { tone: worst.level as Tone, why: sentence(worst.message) } : null;
  if (!r) return onPath ? { tone: onPath.tone, why: onPath.why } : { tone: "" };
  const picked = [own, onPath && { tone: onPath.tone, why: onPath.why }]
    .filter((x): x is { tone: Tone; why: string } => !!x)
    .sort((x, y) => RANK.indexOf(y.tone) - RANK.indexOf(x.tone))[0];
  // Where it passes, what holds: its power factor, the link it holds, what it loses.
  const holds = `Power factor ${r.power_factor.toFixed(2)}, the link held at ${num(r.v_dc)} V, ${watts(r.loss)} lost.`;
  return !picked || picked.tone === "ok" ? { tone: "ok", why: holds } : picked;
}

/** The row: the circuit in force, its state, the mains it takes and the link it gives. */
export function frontEndRow(a: PathAnswer | null): BlockRow {
  const r = solved()?.result;
  const answer = frontEndNow();
  const name = r?.name ?? (answer === "asking" || !answer ? "Proposed for the mains" : "Not worked out");
  const link = Number(app.state.conditions.v_dc);
  const line = r ? `, ${short(r.i_line)} A` : "";
  return {
    said: r ? `${name} · ${watts(r.loss)} lost` : name,
    ...frontState(a),
    takes: [{ from: "budget", said: `${short(Number(app.state.conditions.mains_v) || 230)} V mains${line}` }],
    gives: [{ to: "switch", said: `${short(r?.v_dc ?? link)} V link` }],
  };
}

/** The door: what it is and why, in two lines (the engine's own reason, so the claim is the
 *  figures'), then Modify and Import. What it is built of stays folded under them; the link held
 *  lower is offered in Modify. */
export function frontEndDoor(path: PathAnswer | null): string {
  const a = solved();
  const why = a?.why ? sentence(a.why) : `${sentence(mainsSaid())} in, the DC link out.`;
  // The application's reason first, then the engine's own for this circuit over the others.
  const ours = {
    what: a ? `${a.result.name} · ${watts(a.result.loss)} lost` : "The stage proposed",
    why,
    soWhat: withOwn(driveWhy("front_end", path), a?.why ? why : ""),
  };
  const said = {
    modify: "Compare its circuits side by side with what each loses, then set its switching frequency and tie.",
    import: ACCEPTS.front_end.said,
  };
  const sheet = frontEndSection();
  const keep = sheet ? `<div class="recs">${sheet}</div>` : "";
  return actsDoor("front_end", ours, said, { keep, import: dropFor("front_end") });
}

/** Modify's panel: the stage, every circuit beside the others with their chart, its own figures,
 *  and its part where its circuit switches. Nothing folded. */
export function frontEndModify(): string {
  const part = frontSwitches()
    ? `<p class="small door-said"><button type="button" class="link" data-parts-stage="front_end">` +
      `Its part${icon("arrow-right")}</button></p>`
    : `<p class="small door-said">This circuit switches nothing of its own: its diodes are proposed by class.</p>`;
  return `${frontEndPresses(true)}${frontEndCard("said")}${frontEndCard("figures")}${part}`;
}
