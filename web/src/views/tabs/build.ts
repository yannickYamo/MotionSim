import { notRefused } from "../../api";
import type { Candidate, Check, Cycle, Recommendation, Result } from "../../api";
import { atLeast, degrees, eng, escape, fig, num, sentence, watts } from "../../format";
import { icon } from "../../icons";
import { app, focused, res, verdictOf } from "../../store";
import { frontEndRipple, frontEndSection } from "../frontend";
import { recRow, whenAnswered } from "../html";
import { notReady } from "./ready";

/** The levels of a check, from the mildest to the worst. */
const LEVELS = ["ok", "caution", "undecided", "fail"];

/** One part of the inverter: its name, the figure to remember, and the lines behind it. */
function section(title: string, glyph: string, head: string, lines: string[]): string {
  return recRow(`rec-${title}`, `${icon(glyph)}${title}`, escape(head), lines.map(escape));
}

/** The worst of the checks on a protective trip, at the design point and over the motion. */
const worstTrip = (c: Candidate, motion: Cycle | null): Check | undefined =>
  [...c.checks, ...(motion?.checks ?? [])]
    .filter((x) => x.topic === "trip")
    .sort((a, b) => LEVELS.indexOf(b.level) - LEVELS.indexOf(a.level))[0];

/** The ripple current the link capacitor has to carry: the worse of the design point and the motion. */
const rippleRms = (c: Candidate, motion: Cycle | null): number =>
  Math.max(c.link?.capacitor_rms ?? 0, motion?.summary.capacitor_rms_worst ?? 0);

/** The voltage the link capacitor is rated above: the supply, the link when the motor brakes,
 *  and what a motor charges it to when the drive trips at speed. */
function voltageRating(braked: number | null, trip: Check | undefined): string {
  const braking = braked ? `, and above the ${num(braked)} V the link reaches when the motor brakes` : "";
  const tripped =
    trip && trip.level !== "ok" ? ", and above what a trip at speed charges it to (Protection, below)" : "";
  const rail = app.state.supply === "mains" ? "link" : "supply";
  return `Voltage rating above the ${num(app.state.conditions.v_dc)} V ${rail}${braking}${tripped}.`;
}

/** What charging the link capacitor stores, and the current it draws on the way. */
function chargingSaid(inrush: NonNullable<Cycle["inrush"]>): string {
  const peak =
    inrush.peak !== null
      ? `, with ${num(inrush.peak)} A peak through your precharge resistance`
      : "; limit the charging current with a precharge resistance";
  return `Charging it stores ${fig(inrush.energy)} J${peak}.`;
}

/** The ripple current the link capacitor is rated for: the larger of the design point's and
 *  the motion's, said where it is the motion's, with the front end's where there is one. */
function rippleRating(rms: number, s: Cycle["summary"] | undefined): string {
  const mean = s?.capacitor_rms
    ? ` (${num(s.capacitor_rms, 2)} A rms averaged over the motion, which is what heats it)`
    : "";
  const where = (s?.capacitor_rms_worst ?? 0) >= rms ? ", at the motion's hardest instant" : "";
  const at = num(app.state.conditions.f_khz);
  const rating = `Ripple-current rating of at least ${num(rms, 2)} A rms at ${at} kHz${where}${mean}.`;
  const front = frontEndRipple();
  if (front === null) return `${rating} The supply's own ripple comes on top.`;
  return `${rating} With the front end's, ${num(Math.hypot(rms, front), 2)} A rms in all.`;
}

/** What the capacitor on the link has to stand: ripple current, voltage, braking energy, charging. */
function capacitorLines(rms: number, motion: Cycle | null, trip: Check | undefined): string[] {
  const s = motion?.summary;
  const cap: string[] = [];
  if (rms > 0) cap.push(rippleRating(rms, s));
  cap.push(voltageRating(s?.v_link_peak ?? null, trip));
  // A battery takes the braking energy back: no capacitance is asked for it.
  if (s?.c_needed && app.state.supply !== "battery") {
    const needed = eng(s.c_needed, "F", 2);
    cap.push(`At least ${needed} to take the braking energy of this motion on a supply that cannot take it back.`);
  }
  if (motion?.inrush) cap.push(chargingSaid(motion.inrush));
  return cap;
}

/** The turn-off resistor and the dead time the motion was judged with, where they are above
 *  the design point's: one board runs both, and is fitted for the larger current. */
function forMotion(c: Candidate): { rg_off: number | null; t_dead: number | null } {
  const g = notRefused(res.cycle)?.gate;
  const design = c.gate.rg_off ?? c.gate.rg_on ?? 0;
  const more = c.gate.kind === "chosen" && !!g?.rg_off && g.rg_off > design;
  return { rg_off: more ? g.rg_off! : null, t_dead: more && g.t_dead ? g.t_dead : null };
}

const MOTION_GATE = "Sized for the motion's peak current, which is above the design point's.";

/** The gate resistors and the drive voltage the result was worked out with, in one line. */
function gateUsed(c: Candidate): string {
  const g = c.gate;
  const motion = forMotion(c).rg_off;
  if (g.kind === "built in") return "Inside the module.";
  if (!g.rg_on) return "Start from the gate resistor of the datasheet's switching test.";
  const drive = g.v_drive ? `, ${num(g.v_drive, 2)} V drive` : "";
  const whose =
    g.kind === "chosen"
      ? ", chosen for the lowest loss within the limits"
      : g.kind === "datasheet"
        ? ", as the datasheet measured with"
        : ", yours";
  const fitted = motion ? ` ${MOTION_GATE}` : "";
  return `${num(g.rg_on, 2)} Ω on, ${num(motion ?? g.rg_off ?? g.rg_on, 2)} Ω off${drive}${whose}.${fitted}`;
}

/** The dead time to set: the rule's own, rounded up, or the motion's where that is longer. */
const deadTime = (c: Candidate, least: number): number => Math.max(atLeast(least), forMotion(c).t_dead ?? 0);

/** What the gate drive has to be: the resistors, what the device needs around it, the dead time. */
function gateLines(c: Candidate, dead: Recommendation | undefined): string[] {
  return [
    gateUsed(c),
    ...c.needs.slice(1).map((n) => `${sentence(n)}.`),
    ...(dead?.value.t_dead ? [`Dead time of at least ${eng(deadTime(c, dead.value.t_dead), "s", 2)}.`] : []),
  ];
}

/** What the protection has to catch: a trip, the current a switch turns off, a stalled motor. */
function protectionLines(c: Candidate, trip: Check | undefined): string[] {
  // The peak the checks hold against the ratings: with this device in the stage.
  const peak = c.i_peak ?? res.stage?.i_peak ?? null;
  const lines: string[] = [];
  if (trip) lines.push(`${sentence(trip.message)}.`);
  if (c.link?.ripple_pp) {
    const off = num((peak ?? 0) + c.link.ripple_pp / 2, 3);
    lines.push(
      `A switch turns off up to ${off} A: the current peak with half the ${num(c.link.ripple_pp, 2)} A ripple ` +
        "on top. Set the overcurrent trip above that and below the device's limit.",
    );
    // The motion can ask for more than the design point: a trip set on the point alone would stop it.
    const most = Math.max(0, ...(notRefused(res.cycle)?.i_peak ?? []).map((x) => x ?? 0));
    if (peak !== null && most > peak + c.link.ripple_pp / 2)
      lines.push(`Over the motion the current peaks at ${num(most, 3)} A: the trip has to be above that too.`);
  }
  if (c.stall_tj !== null) {
    lines.push(
      `Holding this torque at standstill, the hottest junction reaches ${degrees(c.stall_tj)}: ` +
        "a stalled motor needs a current limit that holds it there, or a time limit.",
    );
  }
  return lines;
}

/** The device itself: whether it passes, and what to look for when starting from scratch. */
function deviceSection(c: Candidate): string {
  const advice = res.advice;
  const passes = {
    ok: "It passes every check at this design point.",
    caution: "It can do this, with the cautions on the Verdict tab.",
    undecided: "Whether it can do this is not decided by the data: see the Verdict tab.",
    fail: "It does not pass: see the Verdict tab.",
  }[verdictOf(c).level === "fail" ? "fail" : c.level];
  const scratch = advice
    ? [
        `Starting from scratch you would look for at least a ${num(advice.v_minimum)} V part` +
          (advice.v_comfortable > advice.v_minimum ? `, ${num(advice.v_comfortable)} V for margin` : "") +
          `, for a peak current of ${num(c.i_peak ?? advice.i_peak, 3)} A.`,
      ]
    : [];
  const lines = [`${c.name}, ${c.technology}. ${passes}`, ...scratch];
  return section("Power device", "cpu", c.needs[0] ? sentence(c.needs[0]) : c.name, lines);
}

/** The heatsink: the heat to remove, and the engine's own lines on how large it has to be. */
function heatsinkSection(r: Result, motion: Cycle | null, sinkRec: Recommendation | undefined): string {
  const head = sinkRec?.value.rth_sink ? `${num(sinkRec.value.rth_sink, 2)} K/W or lower` : "See below";
  const mean = motion ? `, ${watts(motion.summary.mean_loss)} averaged over the motion` : "";
  const advised = sinkRec
    ? [...sinkRec.lines.slice(0, 2), ...sinkRec.lines.filter((l) => l.startsWith("With no heatsink"))].map(
        (l) => `${sentence(l)}.`,
      )
    : [];
  const lines = [`${watts(r.loss)} to remove at the design point${mean}.`, ...advised];
  return section("Heatsink", "temperature", head, lines);
}

/** The protection: what a trip does to the link, and the limits to set. */
function protectionSection(c: Candidate, trip: Check | undefined): string {
  const head = trip
    ? {
        ok: "A trip is harmless",
        caution: "A trip charges the link",
        undecided: "A trip may exceed the rating",
        fail: "A trip exceeds the rating",
      }[trip.level]
    : "Overcurrent and stall";
  const protect = protectionLines(c, trip);
  const lines = protect.length
    ? protect
    : ["Set an overcurrent trip above the peak current and below the device's limit."];
  return section("Protection", "alert-triangle", head, lines);
}

/** The inverter this load asks for, on one sheet: the device, what cools it, the capacitor
 *  on the link, the gate drive and the protection. Every line is taken from a result worked
 *  out elsewhere on the page; nothing is worked out here. */
function buildSpec(): string {
  const c = focused();
  const r = c?.result;
  const advised = res.advised;
  if (!c || !r || !(advised instanceof Array)) return "";
  const parallel = app.state.conditions.parallel;
  const sinkRec = advised.find((x) => x.topic === "heatsink");
  const dead = advised.find((x) => x.topic === "dead time");
  const motion = notRefused(res.cycle);
  const trip = worstTrip(c, motion);
  const rms = rippleRms(c, motion);
  const perChannel = parallel > 1 ? `${parallel} gates a channel` : "One gate a channel";
  const gates = c.gate.kind === "built in" ? "Built in" : `${perChannel}`;
  const all = Math.hypot(rms, frontEndRipple() ?? 0);
  const ripple = all > 0 ? `${num(all, 2)} A rms ripple` : "See below";
  const about = `<p class="quiet">With ${escape(c.name)} as the switch. A starting point, not a finished design.</p>`;
  const parts = [
    about,
    deviceSection(c),
    heatsinkSection(r, motion, sinkRec),
    frontEndSection(),
    section("DC-link capacitor", "bolt", ripple, capacitorLines(rms, motion, trip)),
    section("Gate drive", "adjustments", gates, gateLines(c, dead)),
    protectionSection(c, trip),
  ];
  return parts.join("\n");
}

/** The name each starting value goes by on the page. */
const NAMES: Record<string, string> = {
  "gate resistors": "Gate resistors",
  "dead time": "Dead time",
  modulation: "Modulation",
  heatsink: "Heatsink",
  "d-axis current": "Field current",
};

/** The glyph beside each starting value. */
const ICONS: Record<string, string> = {
  "gate resistors": "adjustments",
  "dead time": "ruler-measure",
  modulation: "wave-sine",
  heatsink: "temperature",
  "d-axis current": "engine",
};

/** The gate resistors to start from: the rule's own, the turn-off one the motion's where that is
 *  larger; with no figure of its own, the ones the result was worked out with. */
function resistorsSaid(r: Recommendation, c: Candidate): string {
  const v = r.value;
  if (v.rg_on) return `${num(v.rg_on, 2)} Ω on, ${num(Math.max(v.rg_off, forMotion(c).rg_off ?? 0), 2)} Ω off`;
  if (c.gate.kind === "datasheet") return "As the datasheet measured with";
  return c.gate.kind === "built in" ? "Inside the module" : "Needs more from you";
}

/** A starting value as the figure to remember, or that it needs more from the user. */
function startingValue(r: Recommendation, c: Candidate): string {
  const v = r.value;
  if (r.topic === "gate resistors") return resistorsSaid(r, c);
  if (r.topic === "dead time" && v.t_dead) return eng(deadTime(c, v.t_dead), "s", 2);
  if (r.topic === "heatsink" && v.rth_sink) return `${num(v.rth_sink, 2)} K/W or lower`;
  if (r.topic === "modulation") return v.saving ? `${num(v.saving)} W to save` : "Keep the usual scheme";
  if (r.topic === "d-axis current") return v.saving ? `${num(v.saving)} W to save` : "Keep the least current";
  return "Needs more from you";
}

/** One starting value with the reasons under it; one without a figure is marked as an open question. */
function startingSection(r: Recommendation): string {
  // A topic the page has no name for is the engine's own word: shown as text, like any other.
  const name = Object.hasOwn(NAMES, r.topic) ? NAMES[r.topic] : escape(sentence(r.topic));
  const glyph = icon(Object.hasOwn(ICONS, r.topic) ? ICONS[r.topic] : "settings");
  const open = Object.keys(r.value).length ? "" : " open-question";
  const c = focused()!;
  const sized = ["gate resistors", "dead time"].includes(r.topic) && forMotion(c).rg_off ? [MOTION_GATE] : [];
  const lines = [...sized, ...r.lines.map((l) => escape(sentence(l)))];
  return recRow(`start-${r.topic}`, `${glyph}${name}`, escape(startingValue(r, c)), lines, open);
}

export function settingsTab(): string {
  if (!focused()?.result) return notReady();
  return whenAnswered("recommend", res.advised, "Working out starting values.", (advised) => {
    const about = '<p class="quiet">For a first prototype; settle them on the bench.</p>';
    const head = `${buildSpec()}<h4 class="sub-head">Starting values for ${escape(focused()!.name)}</h4>${about}`;
    // The heatsink is said once, above, with what to build.
    const values = advised.filter((r) => r.topic !== "heatsink");
    return `${head}\n${values.map(startingSection).join("")}`;
  });
}
