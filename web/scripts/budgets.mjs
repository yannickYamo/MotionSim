// The page's budgets as a walk that fails the gate: still, readable and quick, on every state of
// the route of budgets-route.mjs (seven drives and the battery power unit, every station, the
// swaps), at 1440 and 390 px. Per state it records:
//   - the layout shift reaching it (shifts not caused by a press, since the state before): <= 0.05;
//   - axe-core, WCAG 2 A and AA: no violation;
//   - the timings of the budgets (any press's feedback, a first answer on opening an
//     application, a drive's answer after a change, a swap, the unit cold, the washing machine's
//     load margin).
// What misses today is listed in budgets.known.json, by state, check and width, each with its
// reason: a listed miss is reported NOT YET and passes; a new miss fails; a listed miss that no
// longer misses fails too, saying to take it off, unless it is marked "sometimes": a shift that
// depends on which of two answers lands first misses on one walk and not the next. The list
// only shrinks.
// A timing counts only where other work took no more than two cores through it: all the
// machine's processor time over the timing, less this walk's own (itself, its browser, its
// server), as perf/test_budgets.py counts it. Busier, it is not measured: neither passed nor
// failed, and said so. Layout shift and axe still count: they do not depend on the load.
//
//   npm run budgets -- [report.json] [--widths 1440,390] [--only "washing machine,unit"]
//                      [--url http://127.0.0.1:4310/] [--propose known.json] [--no-timings] [--unpinned]
// On a machine with fast and slow cores its own server is held to the fast ones, so that a
// timing does not depend on where the machine put it; --unpinned leaves it, for information.
// --no-timings is for a machine the budgets were not set on (CI's): the timings are taken and
// reported, and judged by nobody; layout shift and axe are judged as everywhere.
// With no --url it starts its own `motionsim serve` on a free port for each width, with
// MOTIONSIM_HOME in a fresh folder, and stops it after: a server that has answered one width
// remembers its answers, and the next width's first answers would not be first. The exit code
// is 1 on any failure.
//
// For proving that each guard bites (never for the gate):
//   MOTIONSIM_BUDGET_FORCE=1    measure the timings even on a busy machine;
//   MOTIONSIM_SLOW_MS=<ms>      delay one timed step by that much, the first of MOTIONSIM_SLOW_AT
//                               (a check: time:first-answer by default, or time:press, time:answer…);
//   MOTIONSIM_FAULT=shift:<state> or contrast:<state>   push the page down, or dim its heading,
//                               at the first state whose name contains <state>.
/* global performance, addEventListener, MutationObserver, clearTimeout */
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";
import { execSync, spawn } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { loadavg, tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { route } from "./budgets-route.mjs";
import { twoParts } from "./lib.mjs";

const REPO = fileURLToPath(new URL("../../", import.meta.url));
const KNOWN = fileURLToPath(new URL("./budgets.known.json", import.meta.url));

/** The budgets, in ms and in layout-shift score. */
export const BUDGETS = {
  cls: 0.05,
  // px: the farthest anything goes when the page moves it by itself (an answer landing, a
  // figure worked out again), as against under the press that asked for it. The shift score
  // above is a share of the screen, and passes a figure row that jumps 70 px in a panel.
  moved: 8,
  "time:press": 100,
  "time:answer": 1500,
  "time:swap": 2000,
  // A way taken from a unit's chart: another circuit, whose limits are all sought again, held
  // to the unit's cold budget (D336).
  "time:take": 5000,
  "time:unit-final": 5000,
  "time:unit-headline": 2000,
  "time:load-margin": 5000,
  "time:first-answer": 3000,
};
// The washing machine alone follows a whole programme at full accuracy, and has budgets of
// its own (D319): its answer after a change, its front-end swap, and its
// load search, which runs behind a final headline and is held to a ceiling that catches a
// regression.
const OWN = {
  "washing machine": { "time:answer": 2000, "time:swap": 3000, "time:load-margin": 20000 },
};
export const budgetOf = (state, check) => OWN[String(state).split(":")[0]]?.[check] ?? BUDGETS[check] ?? 0;
const SAYS = {
  cls: "layout shift reaching the state",
  moved: "the farthest anything moved by itself",
  "time:press": "a press's first feedback",
  "time:answer": "a drive's answer after a change",
  "time:swap": "a part swap, re-judged",
  "time:take": "a way taken from a chart, re-judged",
  "time:unit-final": "the unit cold, final",
  "time:unit-headline": "the unit cold, headline",
  "time:load-margin": "the load a part carries, searched",
  "time:first-answer": "a first answer on opening an application",
};
const BUSY_CORES = 1; // of other work, over a timing
const PRESS_WAIT_MS = 2000;
const SETTLE_MS = 30000;

// ---------- The arguments ----------

const args = process.argv.slice(2);
const flag = (name) => {
  const k = args.indexOf(name);
  return k >= 0 ? args.splice(k, 2)[1] : undefined;
};
const widths = (flag("--widths") ?? "1440,390").split(",").map(Number);
const only = flag("--only")
  ?.split(",")
  .map((s) => s.trim());
let url = flag("--url");
const propose = flag("--propose");
// --unpinned leaves the server where the machine puts it: for information, judged by nobody.
const UNPINNED = args.includes("--unpinned");
if (UNPINNED) args.splice(args.indexOf("--unpinned"), 1);
const TIMED = !args.includes("--no-timings") && !UNPINNED;
if (args.includes("--no-timings")) args.splice(args.indexOf("--no-timings"), 1);
const reportPath = args[0];

const env = process.env;
const FORCE = env.MOTIONSIM_BUDGET_FORCE === "1";
const SLOW_MS = Number(env.MOTIONSIM_SLOW_MS ?? 0);
const SLOW_AT = env.MOTIONSIM_SLOW_AT ?? "time:first-answer";
const [FAULT_KIND, FAULT_STATE] = (env.MOTIONSIM_FAULT ?? "").split(/:(.*)/s);
const MAX_MINUTES = Number(env.MOTIONSIM_BUDGETS_MAX_MIN ?? 90);

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

// ---------- How busy the machine is with other work ----------

const TICK = (() => {
  try {
    return Number(execSync("getconf CLK_TCK", { encoding: "utf8" })) || 100;
  } catch {
    return 100;
  }
})();

/** The processor time the whole machine has spent at work so far, s (Linux); null elsewhere. */
function machineSeconds() {
  try {
    const f = readFileSync("/proc/stat", "utf8").split("\n")[0].trim().split(/\s+/).slice(1).map(Number);
    return (f.slice(0, 8).reduce((a, b) => a + b, 0) - f[3] - f[4]) / TICK;
  } catch {
    return null;
  }
}

/** The processor time of this walk: itself and everything it started (the browser, the server),
 *  with what their finished children spent, s. */
function ownSeconds() {
  const spent = new Map();
  const children = new Map();
  for (const name of readdirSync("/proc")) {
    if (!/^\d+$/.test(name)) continue;
    try {
      const stat = readFileSync(`/proc/${name}/stat`, "utf8");
      const f = stat.slice(stat.lastIndexOf(")") + 2).split(" ");
      const parent = Number(f[1]);
      spent.set(Number(name), (Number(f[11]) + Number(f[12]) + Number(f[13]) + Number(f[14])) / TICK);
      children.set(parent, [...(children.get(parent) ?? []), Number(name)]);
    } catch {
      // gone between the listing and the read
    }
  }
  let total = 0;
  for (const queue = [process.pid]; queue.length;) {
    const pid = queue.pop();
    total += spent.get(pid) ?? 0;
    queue.push(...(children.get(pid) ?? []));
  }
  return total;
}

/** A mark to count other work from, and the cores' worth of other work since a mark. Without
 *  /proc the one-minute load average stands in, which errs towards busy. */
const mark = () => ({ at: Date.now(), machine: machineSeconds(), own: machineSeconds() === null ? 0 : ownSeconds() });
function otherWork(from) {
  const now = mark();
  if (from.machine === null || now.machine === null) return loadavg()[0];
  const lasted = Math.max((now.at - from.at) / 1000, 0.05);
  return Math.max(now.machine - from.machine - (now.own - from.own), 0) / lasted;
}

// ---------- The server ----------

/** The Python that runs this tree's engine: MOTIONSIM_PYTHON, else the nearest .venv up from the
 *  repository (a worktree finds its checkout's), else python3. The tree's own src comes first. */
function python() {
  if (env.MOTIONSIM_PYTHON) return env.MOTIONSIM_PYTHON;
  for (let at = REPO; at !== dirname(at); at = dirname(at)) {
    const venv = join(at, ".venv", "bin", "python");
    if (existsSync(venv)) return venv;
  }
  return "python3";
}

/** The machine's fast cores, where some are faster than others (by their highest frequency):
 *  null where all are alike or it cannot be told. */
function fastCores() {
  try {
    const at = (c) => Number(readFileSync(`/sys/devices/system/cpu/${c}/cpufreq/cpuinfo_max_freq`, "utf8"));
    const cores = readdirSync("/sys/devices/system/cpu").filter((d) => /^cpu\d+$/.test(d));
    const most = Math.max(...cores.map(at));
    const fast = cores.filter((c) => at(c) === most).map((c) => Number(c.slice(3)));
    return fast.length && fast.length < cores.length ? { fast, of: cores.length } : null;
  } catch {
    return null;
  }
}
const CORES = fastCores();
export const HELD =
  CORES && !UNPINNED ? `server held to ${CORES.fast.length} fast cores of ${CORES.of}` : "server not held to any cores";

/** Hold the server's own process, every thread of it, to the fast cores. Its worker processes
 *  are others, started before this, and stay where the machine puts them (D319: four of them
 *  on the two fast cores' threads would fight the server for them). */
async function hold(pid) {
  if (!CORES || UNPINNED) return;
  // The server says where it is before it starts its workers: wait for them (3 s at most, for
  // a server asked for none), or they would be started on the fast cores too, and fewer.
  const children = () => {
    try {
      return execSync(`ps -o pid= --ppid ${pid}`, { encoding: "utf8" }).trim().split("\n").filter(Boolean).length;
    } catch {
      return 0;
    }
  };
  for (let waited = 0; waited < 3000 && !children(); waited += 100) await sleep(100);
  await sleep(200);
  execSync(`taskset -a -p -c ${CORES.fast.join(",")} ${pid}`, { stdio: "ignore" });
}

async function startServer() {
  const home = mkdtempSync(join(tmpdir(), "motionsim-budgets-"));
  const child = spawn(python(), ["-m", "motionsim", "serve", "--port", "0", "--no-browser"], {
    env: { ...env, MOTIONSIM_HOME: home, PYTHONPATH: join(REPO, "src") },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let said = "";
  const at = await new Promise((done, fail) => {
    const timer = setTimeout(() => fail(new Error(`the server said nothing in 60 s: ${said.slice(-300)}`)), 60000);
    const hear = (chunk) => {
      said += chunk;
      const m = said.match(/is at (http:\/\/\S+?)\/?\s/);
      if (m) {
        clearTimeout(timer);
        done(`${m[1]}/`);
      }
    };
    child.stdout.on("data", hear);
    child.stderr.on("data", hear);
    child.on("exit", (code) => fail(new Error(`the server stopped (${code}): ${said.slice(-300)}`)));
  });
  await hold(child.pid);
  const stop = () => {
    if (child.exitCode === null) child.kill("SIGTERM");
    rmSync(home, { recursive: true, force: true });
  };
  return { url: at, stop };
}

// ---------- What the page is asked, inside it ----------

/** Installed before the page's own scripts: the layout shift since the last state, and the time
 *  from a press to the page's first answer to it (a change in the page, aria-busy or a working
 *  line set, or a control's own change). A fault can hold the main thread on a press. */
function watchers() {
  window.__shift = 0;
  window.__moved = { value: 0, what: "" };
  // The farthest a thing went more than OWN ms after the last press or key: by then it is the
  // page that moves it (an answer came), not the hand.
  window.__far = { px: 0, what: "" };
  window.__touched = -1e9;
  const OWN = 150;
  for (const kind of ["pointerdown", "keydown", "input", "change"])
    addEventListener(kind, (e) => e.isTrusted && (window.__touched = e.timeStamp), true);
  // Up or down: words that change in a line move what follows them sideways, and nobody loses their place.
  // A thing taken away, or one that was not there, went nowhere: its empty box is not a place.
  const there = (r) => r.width > 0 && r.height > 0;
  const farOf = (source) =>
    there(source.currentRect) && there(source.previousRect)
      ? Math.abs(source.currentRect.y - source.previousRect.y)
      : 0;
  // What moved, as a person would point at it: the element, and how far down or up it went.
  const named = (source) => {
    const node = source.node?.nodeType === 1 ? source.node : source.node?.parentElement;
    if (!node) return "";
    const classes = typeof node.className === "string" ? node.className.trim().split(/\s+/).slice(0, 2) : [];
    const bare = node.id ? `#${node.id}` : [node.tagName.toLowerCase(), ...classes].filter(Boolean).join(".");
    // Where it sits, when it has no id: the nearest ancestor with one ("p.place-lead in #lab-place").
    const home = node.id ? null : node.parentElement?.closest("[id]");
    const name = home ? `${bare} in #${home.id}` : bare;
    const by = Math.round(source.currentRect.y - source.previousRect.y);
    return `${name} ${by >= 0 ? "down" : "up"} ${Math.abs(by)} px`;
  };
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) {
        if (e.startTime - window.__touched > OWN)
          for (const source of e.sources) {
            const px = Math.round(farOf(source));
            if (px > window.__far.px && named(source))
              window.__far = {
                px,
                what: `${named(source)}, ${Math.round(e.startTime - window.__touched)} ms after the last press`,
              };
          }
        if (e.hadRecentInput) continue;
        window.__shift += e.value;
        if (e.value > window.__moved.value)
          window.__moved = { value: e.value, what: e.sources.slice(0, 3).map(named).filter(Boolean).join(", ") };
      }
    }).observe({ type: "layout-shift", buffered: true });
  } catch {
    // no layout-shift entries in this browser: the walk reports 0 and says nothing moved
  }
  window.__press = { t0: null, t1: null };
  const seen = () => {
    const p = window.__press;
    if (p.t0 !== null && p.t1 === null) p.t1 = performance.now();
  };
  addEventListener(
    "pointerdown",
    (e) => {
      if (!e.isTrusted) return;
      window.__press = { t0: e.timeStamp, t1: null };
      const hold = window.__slowPress;
      if (hold) {
        window.__slowPress = 0;
        const until = performance.now() + hold;
        while (performance.now() < until);
      }
    },
    true,
  );
  // A control's own change, and a popover or a fold opened (the top layer is not a mutation).
  for (const kind of ["change", "input", "toggle"]) addEventListener(kind, seen, true);
  new MutationObserver(seen).observe(document, {
    subtree: true,
    childList: true,
    attributes: true,
    characterData: true,
  });
}

const FAULT_CSS = {
  shift: "body { padding-top: 240px !important; }",
  contrast: "#panel h2 { color: #3a372f !important; }",
};

// ---------- One width ----------

/** The text a failing element shows, as the known list names it. */
const nodeKey = (page, target) =>
  page
    .evaluate((sel) => {
      try {
        const el = document.querySelector(sel);
        return (el?.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 60) || el?.tagName?.toLowerCase() || sel;
      } catch {
        return sel;
      }
    }, String(target))
    .catch(() => String(target));

async function axeOf(page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const out = [];
  for (const v of result.violations) {
    const nodes = [];
    for (const n of v.nodes) {
      const data = n.any?.[0]?.data ?? {};
      // A contrast miss is named by its colours, which do not change with the figures shown; any
      // other by the words of the element.
      const text = await nodeKey(page, n.target[0]);
      const pair = data.contrastRatio ? `${data.fgColor} on ${data.bgColor}, ${data.contrastRatio}:1` : "";
      nodes.push({ key: pair || text, detail: `${n.target.join(" ")} "${text}"` });
    }
    // One element counted once, however many times axe names it.
    const unique = [...new Map(nodes.map((x) => [x.key, x])).values()];
    out.push({ rule: v.id, impact: v.impact, help: v.help, nodes: unique });
  }
  return out;
}

async function walkWidth(browser, width, run) {
  const phone = width < 600;
  const context = await browser.newContext({
    viewport: { width, height: phone ? 844 : 800 },
    deviceScaleFactor: 1,
    hasTouch: phone,
    isMobile: phone,
    bypassCSP: true,
  });
  await context.addInitScript(watchers);
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  const faults = [];
  page.on("pageerror", (e) => faults.push(e.message));
  await page.goto(url, { timeout: 60000 });
  await page.waitForSelector("#panel h2", { timeout: 120000 });

  const running = new Set();
  let timings = [];
  let presses = [];
  let last = "(the page as loaded)";
  let faultDone = false;
  let since = mark(); // the last state: a press is too short to count other work over

  const clock = (id) => {
    const c = { id, t0: Date.now(), paused: 0, from: mark(), other: 0, ms: null };
    running.add(c);
    c.slow = async () => {
      if (SLOW_MS && SLOW_AT === id && !run.slowUsed) {
        run.slowUsed = `${width} px, ${id} after "${last}"`;
        await sleep(SLOW_MS);
      }
    };
    c.drop = () => running.delete(c); // no sample: what it timed was given up
    c.stop = (ms = null) => {
      if (c.ms !== null) return;
      c.ms = ms ?? Date.now() - c.t0 - c.paused;
      c.other = otherWork(c.from);
      running.delete(c);
      timings.push(c);
    };
    return c;
  };

  // The search for the load a part carries, timed from the page's asking for it to its end.
  // The page lets a stream go once its answer is read, which the browser calls aborted, as it
  // does one the page gave up (the design changed under it): the search counts where its
  // figure stands on the answer when it ends, found and not being worked out again.
  const searches = new Map();
  const landed = () =>
    page
      .evaluate(() => {
        const r = [...document.querySelectorAll("#panel .readout")].find((x) =>
          x.querySelector("dt")?.textContent?.includes("Load margin"),
        );
        return !!r && r.getAttribute("aria-busy") !== "true" && !r.classList.contains("working");
      })
      .catch(() => false);
  const ended = async (r) => {
    const c = searches.get(r);
    if (!c) return;
    searches.delete(r);
    const ms = Date.now() - c.t0 - c.paused;
    await page.waitForTimeout(150).catch(() => undefined); // the figure is drawn after the last line
    if (await landed()) c.stop(ms);
    else c.drop();
  };
  if (process.env.MOTIONSIM_TRACE) {
    // Every request to the engine, as it is asked and as it ends, in seconds since the first.
    const asked = new Map();
    let first = 0;
    const at = () => ((Date.now() - (first ||= Date.now())) / 1000).toFixed(2);
    const route = (r) => r.url().split("/api/")[1];
    page.on("request", (r) => route(r) && (asked.set(r, Date.now()), console.log(`    ${at()}  asked  ${route(r)}`)));
    for (const end of ["requestfinished", "requestfailed"])
      page.on(end, (r) => {
        if (route(r)) console.log(`    ${at()}  ${end.slice(7)}  ${route(r)}  ${Date.now() - asked.get(r)} ms`);
      });
  }
  page.on("request", (r) => {
    if (r.url().endsWith("/load-proposal/stream")) searches.set(r, clock("time:load-margin"));
  });
  page.on("requestfinished", ended);
  page.on("requestfailed", ended);

  const press = async (locator, how = "click") => {
    if (SLOW_MS && SLOW_AT === "time:press" && !run.slowUsed) {
      run.slowUsed = `${width} px, a press after "${last}"`;
      await page.evaluate((ms) => (window.__slowPress = ms), SLOW_MS);
    }
    await page.evaluate(() => (window.__press = { t0: null, t1: null }));
    await locator[how]({ timeout: 60000 });
    // The page replaced by the press is its own feedback: no sample.
    const ms = await page
      .waitForFunction(() => !window.__press || window.__press.t0 === null || window.__press.t1 !== null, null, {
        timeout: PRESS_WAIT_MS,
        polling: 16,
      })
      .then(() =>
        page.evaluate(() =>
          window.__press && window.__press.t0 !== null ? window.__press.t1 - window.__press.t0 : null,
        ),
      )
      // No feedback in time is a miss; the page gone under the press (a reload) is no sample.
      .catch((e) => (/Timeout/i.test(e.message) ? Infinity : null));
    if (ms !== null)
      presses.push({
        ms,
        what: String(locator)
          .replace(/^locator\(/, "")
          .slice(0, 80),
      });
  };

  const check = async (name, { working = false } = {}) => {
    const from = Date.now();
    await page.waitForTimeout(300); // shifts still on their way are counted to this state
    // A state is judged as it rests: what is on its way (a figure dimmed while it is worked out
    // again) is waited for, bounded, unless the state is the working one itself. The dimmed
    // treatments are held by tests/contrast.test.ts, where they do not depend on timing.
    const unsettled = working
      ? null
      : await page
          .waitForFunction(
            () =>
              !document.body.hasAttribute("data-stale") &&
              !document.querySelector(
                '#panel .waiting, .is-stale, [aria-busy="true"], #panel :is(.verdict-line.working, .verdict-line.is-held)',
              ),
            null,
            { timeout: SETTLE_MS, polling: 100 },
          )
          .then(() => null)
          .catch(() => `not settled in ${SETTLE_MS / 1000} s`);
    if (FAULT_KIND && !faultDone && name.includes(FAULT_STATE)) {
      faultDone = true;
      run.faultAt = `${width} px, "${name}"`;
      await page.waitForTimeout(600); // past the press's half second, so the shift is not excused
      await page.addStyleTag({ content: FAULT_CSS[FAULT_KIND] ?? "" });
      await page.waitForTimeout(300);
    }
    const [cls, moved, far] = await page.evaluate(() => {
      const v = [window.__shift ?? 0, window.__moved?.what ?? "", window.__far ?? { px: 0, what: "" }];
      window.__shift = 0;
      window.__moved = { value: 0, what: "" };
      window.__far = { px: 0, what: "" };
      return v;
    });
    const axe = await axeOf(page).catch((e) => [
      { rule: "axe-run", impact: "n/a", help: "axe did not run", nodes: [{ key: String(e.message).split("\n")[0] }] },
    ]);
    const other = otherWork(since);
    const quiet = FORCE || other <= BUSY_CORES;
    run.busiest = Math.max(run.busiest, other);
    const state = {
      width,
      state: name,
      cls: Number(cls.toFixed(4)),
      moved, // the largest single shift on the way to the state
      far, // the farthest anything went by itself on the way to it
      axe,
      unsettled,
      other: Number(other.toFixed(1)),
      timings: timings.map((c) => ({
        id: c.id,
        ms: c.ms,
        other: Number(c.other.toFixed(1)),
        measured: FORCE || c.other <= BUSY_CORES,
      })),
      press: presses.length
        ? {
            ms: Math.max(...presses.map((p) => p.ms)),
            measured: quiet,
            slowest: [...presses].sort((a, b) => b.ms - a.ms)[0].what,
            samples: presses.length,
          }
        : null,
    };
    run.states.push(state);
    timings = [];
    presses = [];
    last = name;
    const spent = Date.now() - from;
    for (const c of running) c.paused += spent;
    since = mark();
    const marks = [`CLS ${state.cls.toFixed(3)}`, `axe ${axe.reduce((n, v) => n + v.nodes.length, 0)}`];
    for (const t of state.timings) marks.push(`${t.id.slice(5)} ${(t.ms / 1000).toFixed(2)} s`);
    if (state.press) marks.push(`press ${Math.round(state.press.ms)} ms`);
    if (unsettled) marks.push(`(${unsettled})`);
    console.log(`  ${width}  ${name.padEnd(46)} ${marks.join("  ")}`);
  };

  const stopped = (leg, error) => {
    // The first line, and what was waited for: a timeout says nothing without its locator.
    const lines = String(error?.message ?? error).split("\n");
    const waited = lines.find((l) => /waiting for/.test(l))?.trim() ?? "";
    const msg = [lines[0], waited].filter(Boolean).join(" ").slice(0, 300);
    run.stops.push({ width, leg, after: last, message: msg });
    console.log(`  ${width}  STOPPED in ${leg}, after "${last}": ${msg}`);
    timings = [];
    presses = [];
    for (const c of running) running.delete(c);
  };

  try {
    await route(page, { check, press, clock, stopped, ownPart: run.ownPart }, only);
  } finally {
    if (faults.length) run.pageErrors.push(...faults.map((f) => `${width} px: ${f.slice(0, 200)}`));
    await context.close().catch(() => undefined);
  }
}

// ---------- The judgement ----------

const keyOf = (x) => `${x.width}|${x.state}|${x.check}`;

/** Every check of every state as an item: what it measured, its budget and whether it misses. */
function itemsOf(run) {
  const items = [];
  for (const s of run.states) {
    const base = { width: s.width, state: s.state };
    items.push({
      ...base,
      check: "cls",
      value: s.cls,
      budget: BUDGETS.cls,
      miss: s.cls > BUDGETS.cls,
      measured: true,
      detail: s.moved ? `most: ${s.moved}` : "",
    });
    items.push({
      ...base,
      check: "moved",
      value: s.far?.px ?? 0,
      budget: BUDGETS.moved,
      miss: (s.far?.px ?? 0) > BUDGETS.moved,
      measured: true,
      detail: s.far?.what ?? "",
    });
    for (const v of s.axe)
      items.push({
        ...base,
        check: `axe:${v.rule}`,
        value: v.nodes.length,
        budget: 0,
        miss: true,
        measured: true,
        nodes: v.nodes,
        help: v.help,
      });
    for (const t of s.timings)
      items.push({
        ...base,
        check: t.id,
        value: t.ms,
        budget: budgetOf(s.state, t.id),
        miss: t.ms > budgetOf(s.state, t.id),
        measured: TIMED && t.measured,
      });
    if (s.press)
      items.push({
        ...base,
        check: "time:press",
        value: Number(s.press.ms.toFixed(1)),
        budget: BUDGETS["time:press"],
        miss: s.press.ms > BUDGETS["time:press"],
        measured: TIMED && s.press.measured,
        detail: `slowest of ${s.press.samples}: ${s.press.slowest}`,
      });
  }
  return items;
}

/** Each item judged against the known list, and each listed miss against what was measured. */
function judge(run, known) {
  const items = itemsOf(run);
  const byKey = new Map(items.map((x) => [keyOf(x), x]));
  const reached = new Set(run.states.map((s) => `${s.width}|${s.state}`));
  const listed = new Map(known.map((k) => [keyOf(k), k]));
  const verdicts = [];
  for (const x of items) {
    const k = listed.get(keyOf(x));
    if (!x.miss) x.status = "pass";
    else if (!x.measured) x.status = "not measured";
    else if (!k) x.status = "FAIL";
    else if (x.nodes && k.nodes) {
      const fresh = x.nodes.filter((n) => !k.nodes.includes(n.key));
      x.status = fresh.length ? "FAIL" : "NOT YET";
      if (fresh.length) x.why = `new: ${fresh.map((n) => `"${n.key}"`).join(", ")}`;
    } else x.status = "NOT YET";
    if (k && x.status === "NOT YET") x.reason = k.reason;
    if (x.status !== "pass") verdicts.push(x);
  }
  for (const k of known) {
    if (!reached.has(`${k.width}|${k.state}`)) continue; // not walked this time: nothing to say
    const x = byKey.get(keyOf(k));
    if ((x && !x.measured) || k.sometimes) continue;
    const gone =
      !x || !x.miss ? ["the whole miss"] : k.nodes ? k.nodes.filter((n) => !x.nodes.some((m) => m.key === n)) : [];
    if (gone.length)
      verdicts.push({
        width: k.width,
        state: k.state,
        check: k.check,
        status: "TAKE OFF",
        value: x?.value ?? null,
        budget: budgetOf(k.state, k.check),
        why: `listed in budgets.known.json but no longer misses (${gone.join(", ")}): take it off the list`,
      });
  }
  for (const s of run.stops)
    verdicts.push({
      width: s.width,
      state: s.after,
      check: "walk",
      status: "FAIL",
      why: `the walk stopped in ${s.leg} after this state: ${s.message}`,
    });
  return verdicts;
}

const shownValue = (x) =>
  x.value === null || x.value === undefined
    ? "–"
    : x.check === "cls"
      ? x.value.toFixed(3)
      : x.check === "moved"
        ? `${x.value} px`
        : x.check.startsWith("axe:")
          ? `${x.value} el.`
          : x.value === Infinity
            ? "none in 2 s"
            : x.value >= 1000
              ? `${(x.value / 1000).toFixed(2)} s`
              : `${Math.round(x.value)} ms`;
const shownBudget = (x) =>
  x.check === "cls"
    ? `≤ ${BUDGETS.cls}`
    : x.check === "moved"
      ? `≤ ${BUDGETS.moved} px`
      : x.check.startsWith("axe:")
        ? "none"
        : x.budget
          ? x.budget >= 1000
            ? `≤ ${x.budget / 1000} s`
            : `≤ ${x.budget} ms`
          : "";

function table(verdicts) {
  const rows = verdicts.map((x) => [
    x.status,
    String(x.width),
    x.state,
    SAYS[x.check] ?? x.check,
    shownValue(x),
    shownBudget(x),
    x.why ?? x.reason ?? (x.nodes ? x.nodes.map((n) => `"${n.key}"`).join(", ") : (x.detail ?? "")),
  ]);
  const head = ["", "width", "state", "check", "value", "budget", "why"];
  const w = head.map((h, k) => Math.min(48, Math.max(h.length, ...rows.map((r) => r[k].length))));
  const line = (r) =>
    r
      .map((c, k) => (k === r.length - 1 ? c.slice(0, 140) : c.slice(0, w[k]).padEnd(w[k])))
      .join("  ")
      .trimEnd();
  console.log(line(head));
  for (const r of rows) console.log(line(r));
}

// ---------- The run ----------

async function main() {
  const started = Date.now();
  const known = JSON.parse(readFileSync(KNOWN, "utf8")).misses;
  const run = {
    states: [],
    stops: [],
    pageErrors: [],
    busiest: 0,
    ownPart: twoParts().low.path,
  };
  const own = !url;
  let server = null;
  const quit = () => {
    server?.stop();
    server = null;
  };
  for (const signal of ["SIGINT", "SIGTERM"])
    process.on(signal, () => {
      quit();
      process.exit(130);
    });
  console.log(
    `Budgets walk on ${url ?? "a server of its own for each width"}, ${widths.join(" and ")} px${only ? `, only ${only.join(", ")}` : ""}. ` +
      `A timing counts where other work took no more than ${BUSY_CORES} core through it${FORCE ? " (forced: all count)" : ""}.`,
  );
  const browser = await chromium.launch();
  const watchdog = setTimeout(() => {
    run.stops.push({ width: "all", leg: "the walk", after: "?", message: `over ${MAX_MINUTES} min: stopped` });
    browser.close().catch(() => undefined);
  }, MAX_MINUTES * 60000);
  try {
    for (const width of widths) {
      try {
        if (own) {
          server = await startServer();
          url = server.url;
        }
        await walkWidth(browser, width, run);
      } catch (error) {
        run.stops.push({ width, leg: "the page", after: "(opening)", message: String(error.message).split("\n")[0] });
      } finally {
        if (own) quit();
      }
    }
  } finally {
    clearTimeout(watchdog);
    await browser.close().catch(() => undefined);
    quit();
  }

  const verdicts = judge(run, known);
  const seconds = Math.round((Date.now() - started) / 1000);
  const count = (s) => verdicts.filter((x) => x.status === s).length;
  const unmeasured = itemsOf(run).filter((x) => !x.measured).length;
  console.log("");
  if (verdicts.length) table(verdicts);
  console.log("");
  if (!TIMED)
    console.log(
      `Timings not judged (${UNPINNED ? "--unpinned, for information" : "--no-timings"}): layout shift and axe counted.`,
    );
  else if (unmeasured)
    console.log(
      `Timings not measured: machine busy (other work up to ${run.busiest.toFixed(1)} cores, over ${BUSY_CORES}): ` +
        `${unmeasured} timing(s) neither passed nor failed. Layout shift and axe counted.`,
    );
  if (run.slowUsed) console.log(`Fault: MOTIONSIM_SLOW_MS=${SLOW_MS} on ${run.slowUsed}.`);
  if (run.faultAt) console.log(`Fault: MOTIONSIM_FAULT=${FAULT_KIND} at ${run.faultAt}.`);
  if (run.pageErrors.length) console.log(`Page errors (not judged here): ${run.pageErrors.slice(0, 5).join(" | ")}`);
  const fails = count("FAIL") + count("TAKE OFF");
  console.log(
    `${run.states.length} states, ${seconds} s. ${count("FAIL")} failing, ${count("TAKE OFF")} to take off the list, ` +
      `${count("NOT YET")} known (NOT YET), ${unmeasured} not measured. ${fails ? "FAIL" : "PASS"}`,
  );

  const report = {
    url,
    widths,
    only: only ?? null,
    seconds,
    other_work_at_most: Number(run.busiest.toFixed(1)),
    timings_measured: unmeasured === 0,
    forced: FORCE,
    cores: HELD,
    budgets: BUDGETS,
    budgets_of_their_own: OWN,
    fault: { slow: run.slowUsed ?? null, css: run.faultAt ?? null },
    verdicts,
    states: run.states,
    stops: run.stops,
    page_errors: run.pageErrors,
    pass: fails === 0,
  };
  if (reportPath) writeFileSync(reportPath, JSON.stringify(report, null, 2));
  if (propose) {
    // The misses of this run in the known list's shape, reasons kept where listed: for review, never copied blind.
    const listed = new Map(known.map((k) => [keyOf(k), k]));
    const misses = itemsOf(run)
      .filter((x) => x.miss && x.measured)
      .map((x) => ({
        width: x.width,
        state: x.state,
        check: x.check,
        ...(x.nodes ? { nodes: x.nodes.map((n) => n.key) } : {}),
        measured: shownValue(x),
        ...(listed.get(keyOf(x))?.sometimes ? { sometimes: true } : {}),
        reason: listed.get(keyOf(x))?.reason ?? "?",
      }));
    writeFileSync(propose, JSON.stringify({ misses }, null, 2) + "\n");
  }
  process.exitCode = fails ? 1 : 0;
}

await main();
