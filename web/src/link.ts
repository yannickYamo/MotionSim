// The DC link's own parts as the user sets them on the power path: each in, out, or as common
// practice has it, with the figures that may be given for them. Kept with the design.

import { freshRailOwn, ownInDesign, STAGE_RAILS, stageAsked } from "./supplyown";
import type { RailOwn } from "./supplyown";
export type { RailOwn } from "./supplyown";
import { numberOr } from "./parse";

/** A part of the DC link set on or off by the user; empty: as common practice has it. */
export type LinkToggle = "" | "on" | "off";
export const LINK_PARTS = ["precharge", "contactor", "fuse", "sensing"] as const;
export type LinkPart = (typeof LINK_PARTS)[number];

/** The DC link's parts as the user set them, and their optional figures (empty: assumed). */
export type LinkChoices = Record<LinkPart, LinkToggle> & {
  precharge_time: string;
  contactor_a: string;
  fuse_a: string;
  /** The kind of its capacitors, where the user chose one; empty: the one proposed. */
  kind: string;
};

/** The DC link as a first visit finds it: every part as common practice has it, no figure given. */
export const freshLink = (): LinkChoices => ({
  precharge: "",
  contactor: "",
  fuse: "",
  sensing: "",
  precharge_time: "",
  contactor_a: "",
  fuse_a: "",
  kind: "",
});

/** The link's parts as the engine takes them: a part set on or off, and the figures given. */
export function linkRequest(link: LinkChoices): Record<string, boolean | number | string> {
  const out: Record<string, boolean | number | string> = {};
  if (/^[a-z_]{1,24}$/.test(link.kind)) out.kind = link.kind;
  for (const part of LINK_PARTS) if (link[part]) out[part] = link[part] === "on";
  for (const key of ["precharge_time", "contactor_a", "fuse_a"] as const) {
    const value = numberOr(link[key]);
    if (value !== null) out[key] = value;
  }
  return out;
}

/** The way each of the control supplies' rails is made where the user chose one: by the rail's
 *  name, the way's. A rail not named is made as common practice has it. */
export type RailWays = Record<string, string>;

/** The buck rails whose inductor and output capacitors can be entered, by the engine's names. */
export const BUCK_RAILS = ["gate_rail", "rail_5", "rail_coil"] as const;
/** A buck rail's entered values, as typed (µH, µF); empty is the proposed value. */
export type RailValues = Record<(typeof BUCK_RAILS)[number], { henry_uh: string; farad_uf: string }>;
export const freshRailValues = (): RailValues => ({
  gate_rail: { henry_uh: "", farad_uf: "" },
  rail_5: { henry_uh: "", farad_uf: "" },
  rail_coil: { henry_uh: "", farad_uf: "" },
});

/** The rails as a fresh page has them: no values entered, no supply of the user's own. */
export const freshRails = () => ({ rails: freshRailValues(), railOwn: freshRailOwn() });

/** A rail's value as typed (µH or µF), in henries or farads: nothing where the box is empty,
 *  not a number, or outside what the engine takes (1e-9 to 1). */
export function railValue(text: string): number | undefined {
  const micro = text.trim() === "" ? NaN : Number(text);
  return micro >= 1e-3 && micro <= 1e6 ? micro * 1e-6 : undefined;
}

interface RailAsked {
  way?: string;
  henry?: number;
  farad?: number;
  volts?: number;
  own?: Record<string, number>;
  build?: string;
  switch?: string | Record<string, number>;
  rectifier?: string | Record<string, number>;
}

/** The rails as the engine takes them: the way chosen and the values entered, or nothing where
 *  there are none. An entered value is held: the rest is worked out around it. */
export function suppliesInDesign(
  ways: RailWays,
  values?: RailValues,
  own?: RailOwn,
): { supplies?: Record<string, RailAsked> } {
  const asked: Record<string, RailAsked> = {};
  for (const [rail, way] of Object.entries(ways)) if (way) asked[rail] = { way };
  for (const rail of values ? BUCK_RAILS : []) {
    const henry = railValue(values![rail].henry_uh);
    const farad = railValue(values![rail].farad_uf);
    if (henry === undefined && farad === undefined) continue;
    asked[rail] = { ...asked[rail], ...(henry ? { henry } : {}), ...(farad ? { farad } : {}) };
  }
  // A power stage of parts chosen is the common circuit's: another circuit taken stands in its place.
  for (const rail of own ? STAGE_RAILS : []) {
    const stage = stageAsked(own!.parts[rail]);
    if (stage && !asked[rail]?.way) asked[rail] = { ...asked[rail], ...stage };
  }
  // A supply of the user's own stands in its rail's place: the rail's way and values are not ours to make.
  Object.assign(asked, ownInDesign(own));
  return Object.keys(asked).length ? { supplies: asked } : {};
}

/** The link as a design file carries it: only where the user set a part or gave a figure. */
export function linkInDesign(link: LinkChoices): { link?: Record<string, boolean | number | string> } {
  const asked = linkRequest(link);
  return Object.keys(asked).length ? { link: asked } : {};
}
