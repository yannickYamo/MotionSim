// A block's file read on this machine, with no model call: a motor block or the motor's figures, or
// the control supplies' rails. What was read is shown field by field with where it came from before
// it is used; a figure not read is left to Modify, never refused.

import { escape } from "../format";
import { app } from "../store";
import { OWN_KEYS, OWN_RAILS } from "../supplyown";
import type { OwnRail } from "../supplyown";
import { provTag } from "./blockacts";
import type { Figure } from "./blockacts";

/** One figure read: the box it goes in, its name, its value as written, and whether it is used. */
export interface Read {
  key: string;
  label: string;
  value: string;
  used: boolean;
}

/** A file read and not yet used: its block, its name, what it gives. */
export const imported: { block: "motor" | "supply" | ""; file: string; rows: Read[]; kind: string; fault: string } = {
  block: "",
  file: "",
  rows: [],
  kind: "",
  fault: "",
};

/** The pairs of a flat file: a JSON object (or its `motor` section), the indented `motor:`
 *  section or top level of a YAML file of `key: value` lines, or `key,value` rows of a CSV. */
function pairsOf(name: string, text: string, section = "motor"): Record<string, string> {
  if (/\.json$/i.test(name)) return jsonPairs(text, section);
  if (/\.ya?ml$/i.test(name)) return yamlPairs(text, section);
  const out: Record<string, string> = {};
  for (const line of text.split(/\r?\n/)) {
    const [k, v] = line.split(/[,;\t]/).map((s) => s.trim());
    if (k && v !== undefined && v !== "" && !/^(key|name|field)$/i.test(k)) out[k] = v;
  }
  return out;
}

function jsonPairs(text: string, section: string): Record<string, string> {
  const data = JSON.parse(text) as Record<string, unknown>;
  const inner = (data[section] ?? data) as Record<string, unknown>;
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(inner)) if (typeof v === "number" || typeof v === "string") out[k] = String(v);
  return out;
}

function yamlPairs(text: string, section: string): Record<string, string> {
  const out: Record<string, string> = {};
  let inside = !new RegExp(`^${section}:\\s*$`, "m").test(text);
  for (const line of text.split(/\r?\n/)) {
    if (/^\S[^:]*:\s*$/.test(line)) inside = line.startsWith(`${section}:`);
    const m = /^\s*([A-Za-z_][\w]*):\s*(.+?)\s*(#.*)?$/.exec(line);
    if (inside && m) out[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
  return out;
}

/** A motor file's figures against the boxes its kind of motor has: each read, used or not. */
function readMotor(name: string, text: string): { kind: string; rows: Read[] } {
  const pairs = pairsOf(name, text);
  const kind = pairs.type && app.setup.motors[pairs.type] ? pairs.type : app.state.kind;
  const m = app.setup.motors[kind];
  const boxes = [...(m?.fields ?? []), ...(m?.optional ?? [])];
  const rows: Read[] = Object.entries(pairs)
    .filter(([k]) => k !== "type")
    .map(([k, v]) => {
      const box = boxes.find((f) => f.key === k);
      return { key: k, label: box?.label ?? k, value: v, used: !!box && Number.isFinite(Number(v)) };
    });
  return { kind, rows };
}

/** A supplies file: each rail's figures (CSV with a header row, or a JSON list), by its rail. */
function readSupply(name: string, text: string): Read[] {
  const list: Record<string, string>[] = /\.json$/i.test(name)
    ? (JSON.parse(text) as Record<string, unknown>[]).map((r) =>
        Object.fromEntries(Object.entries(r).map(([k, v]) => [k, String(v)])),
      )
    : csvRows(text);
  return list.flatMap((r) => {
    const rail = r.rail ?? "";
    const ok = (OWN_RAILS as readonly string[]).includes(rail);
    return OWN_KEYS.filter((k) => r[k] !== undefined && r[k] !== "").map((k) => ({
      key: `${rail}.${k}`,
      label: `${rail || "no rail"}: ${k}`,
      value: r[k],
      used: ok && Number.isFinite(Number(r[k])),
    }));
  });
}

function csvRows(text: string): Record<string, string>[] {
  const [head, ...rows] = text.split(/\r?\n/).filter((l) => l.trim());
  const keys = (head ?? "").split(/[,;\t]/).map((s) => s.trim());
  return rows.map((l) => Object.fromEntries(l.split(/[,;\t]/).map((v, i) => [keys[i], v.trim()])));
}

/** Read a block's file: what it gives is held for the door to show; nothing is used yet. */
export async function takeFile(block: "motor" | "supply", file: File): Promise<void> {
  Object.assign(imported, { block, file: file.name, rows: [], kind: "", fault: "" });
  try {
    const text = await file.text();
    if (block === "motor") Object.assign(imported, readMotor(file.name, text));
    else imported.rows = readSupply(file.name, text);
    if (!imported.rows.length) imported.fault = "No figures were found in it.";
  } catch (e) {
    imported.fault = `It could not be read: ${(e as Error).message}`;
  }
}

/** The figures a file read gives, from the file, and those the motor's kind needs that it did not
 *  give: the run goes on with ours for them, said as needed. */
export function figuresRead(): Figure[] {
  const out: Figure[] = imported.rows
    .filter((r) => r.used)
    .map((r) => ({ label: r.label, value: r.value, prov: "file" }));
  if (imported.block !== "motor") return out;
  const kind = imported.kind || app.state.kind;
  const given = new Set(imported.rows.filter((r) => r.used).map((r) => r.key));
  for (const f of app.setup.motors[kind]?.fields ?? []) {
    if (!given.has(f.key))
      out.push({ label: f.label, value: String(app.state.motors[kind]?.[f.key] ?? "—"), prov: "needed" });
  }
  return out;
}

/** What was read, field by field with its source, and the press that uses it. */
export function readTable(block: "motor" | "supply"): string {
  if (imported.block !== block) return "";
  if (imported.fault) return `<p class="small said-wrong" role="status">${escape(imported.fault)}</p>`;
  const from = `from ${imported.file}`;
  const rows = imported.rows
    .map(
      (r) =>
        `<tr${r.used ? "" : ' class="quiet"'}><th scope="row">${escape(r.label)}</th><td>${escape(r.value)}</td>` +
        `<td class="small">${r.used ? provTag("file") : "not used: set it in Modify"}</td></tr>`,
    )
    .join("");
  const needed = figuresRead()
    .filter((f) => f.prov === "needed")
    .map(
      (f) =>
        `<tr><th scope="row">${escape(f.label)}</th><td>${escape(f.value)}</td>` +
        `<td class="small">${provTag("needed")} ours is used until you set it</td></tr>`,
    )
    .join("");
  const kind = block === "motor" && imported.kind ? ` (${escape(app.setup.motors[imported.kind]?.label ?? "")})` : "";
  return (
    `<table class="read-table"><caption class="small">Read${kind}, ${escape(from)}</caption>` +
    `<tbody>${rows}${needed}</tbody></table>` +
    `<div class="actions"><span></span><button type="button" class="primary" data-block-import-use="${block}">` +
    `Use these</button></div>`
  );
}

/** The figures read put in: the motor's as the user's own, or each rail's supply taken as theirs. */
export function useRead(): "motor" | "supply" | "" {
  const { state } = app;
  const used = imported.rows.filter((r) => r.used);
  if (imported.block === "motor") {
    const kind = imported.kind || state.kind;
    state.kind = kind;
    state.kindPicked = true;
    for (const r of used) state.motors[kind][r.key] = r.value;
    state.motorOwn[kind] = [...new Set([...(state.motorOwn[kind] ?? []), ...used.map((r) => r.key)])];
  } else if (imported.block === "supply") {
    for (const r of used) {
      const [rail, k] = r.key.split(".") as [OwnRail, (typeof OWN_KEYS)[number]];
      Object.assign(state.railOwn.supply[rail], { [k]: r.value, use: true });
      state.railWays = { ...state.railWays, [rail]: "bring" };
    }
  }
  const block = imported.block;
  Object.assign(imported, { block: "", rows: [], file: "" });
  return block;
}
