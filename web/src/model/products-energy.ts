// The energy products, in millimetres, from the unit's own figures: the house with its array on
// the roof, its inverter and battery on the wall, its meter and the buried line to the grid; the site
// unit with its battery cabinets, its power cabinet and its chargers; the portable power station
// with its folding panel. Each box opens to its enclosure and its board.

import { Builder, placed } from "./build";
import type { V3 } from "./build";
import { caseOf, front, loop, slots } from "./product";
import type { ProductSpec } from "./product";
import { roundBox, spline, tubeAlong } from "./skin";
import { homeBatteryForm, powerStationForm, siteUnitForm, stringInverterForm } from "./forms-energy";
import { HOME_BATTERY as HOME } from "./assets/home-battery";
import { SOLAR_HOME as SOLAR } from "./assets/solar-home";
import { SITE_UNIT as SITE } from "./assets/site-unit";
import { POWER_STATION as STATION } from "./assets/power-station";

/** What the unit's file says that shapes its product. */
export interface EnergyInput {
  modules: number;
  kwh: number;
  chargers: number;
  solar: boolean;
  grid: boolean;
}

/** The array laid on a roof slope, from the eave (y0, z0) up towards the ridge (y1, z1). */
function array(b: Builder, n: number, x0: number, x1: number, eave: [number, number], ridge: [number, number]): void {
  b.in("solar_array", 0);
  const [y0, z0] = eave;
  const [y1, z1] = ridge;
  const L = Math.hypot(y1 - y0, z1 - z0);
  const at = (x: number, s: number, up = 60): V3 => {
    const k = s / L;
    return [x, y0 + (y1 - y0) * k + (up * (z1 - z0)) / L, z0 + (z1 - z0) * k + (up * (y0 - y1)) / L];
  };
  // As many rows as the slope holds, the modules narrowed to fit the roof's width: never over its edge.
  const rows = Math.max(1, Math.floor((L - 300) / 1750));
  const per = Math.max(1, Math.ceil(n / rows));
  const pitch = Math.min(1050, (x1 - x0) / per);
  const mw = pitch - 50;
  for (let i = 0; i < n; i++) {
    const x = x0 + (i % per) * pitch;
    const s = 300 + (Math.floor(i / per) % rows) * 1750;
    loop(b, [at(x, s), at(x + mw, s), at(x + mw, s + 1700), at(x, s + 1700)]);
    b.lod = 1;
    for (let c = 1; c < 6; c++) b.seg(at(x + (c * mw) / 6, s), at(x + (c * mw) / 6, s + 1700));
    b.lod = 2;
    for (let r = 1; r < 10; r++) b.seg(at(x, s + r * 170), at(x + mw, s + r * 170));
    b.lod = 0;
  }
}

/** A gable roof on walls W by D and 3 m high, its ridge 5 m up along x: its planes meet the walls'
 *  top edges, its eaves overhang the long walls by 300 on the same slope, and its gables stand
 *  flush on the end walls under the ridge. The six corners, round the outline. */
export function roofOf(W: number, D: number): V3[] {
  const eave = 3000 - (300 * 2000) / (D / 2);
  return [
    [0, -300, eave],
    [W, -300, eave],
    [W, D / 2, 5000],
    [W, D + 300, eave],
    [0, D + 300, eave],
    [0, D / 2, 5000],
  ];
}

function house(b: Builder, W: number, D: number): void {
  b.in("shell", 0);
  caseOf(b, [0, 0, 0], [W, D, 3000], true);
  const roof = roofOf(W, D);
  loop(b, roof);
  b.seg(roof[0], roof[4]);
  b.seg(roof[1], roof[3]);
  b.seg(roof[2], roof[5]);
  front(b, D, 900, 0, 1900, 2200);
  for (const x of [2600, 4600]) front(b, D, x, 1000, x + 1400, 2300);
  b.lod = 1;
  for (const x of [2600, 4600]) b.seg([x + 700, D, 1000], [x + 700, D, 2300]);
  b.lod = 0;
}

/** The meter on the wall fed from below: its conduit down the wall and out under the yard to the
 *  street's pedestal, no pole. */
function buriedLine(b: Builder, meter: V3): V3 {
  b.in("grid", 0);
  b.box(meter, [320, 160, 460]);
  const [x, y] = [meter[0] + 160, meter[1] + 80];
  b.poly([
    [x, y, meter[2]],
    [x, y, 0],
    [x, y + 1500, 0],
  ]);
  b.box([x - 160, y + 1500, 0], [320, 260, 800]);
  return [x, meter[1] + 160, meter[2] + 230];
}

/** The battery on the floor: its case, its modules stacked inside, its cabling cover. */
function batteryBox(b: Builder, at: V3, kwh: number): void {
  b.in("pack", 0);
  const h = Math.min(2000, 700 + kwh * 80);
  b.box(at, [900, 300, h]);
  b.lod = 1;
  const n = Math.max(2, Math.round(kwh / 5));
  for (let k = 1; k < n; k++)
    b.seg([at[0], at[1] + 300, at[2] + (h * k) / n], [at[0] + 900, at[1] + 300, at[2] + (h * k) / n]);
  b.lod = 0;
}

/** The array's feed on the wall: its isolator at `at` (the cable's end on its front), and the run
 *  up the wall towards the roof. */
function feed(b: Builder, at: V3, D: number, eave: number): void {
  b.in("solar_array", 0);
  b.box([at[0] - 85, D, at[2] - 125], [170, 110, 250]);
  b.seg([at[0], D + 55, at[2] + 125], [at[0], D + 55, eave]);
}

/** The house with its array, its battery and its hybrid inverter on the outside wall: a home
 *  battery's. */
export function homeEnergy(b: Builder, u: EnergyInput): ProductSpec {
  const [W, D] = [9000, 7000];
  house(b, W, D);
  const eave = roofOf(W, D)[3][2];
  if (u.solar) {
    array(b, u.modules, 600, W - 600, [D + 300, eave], [D / 2, 5000]);
    feed(b, HOME.solar_terminal, D, eave);
  }
  b.in("shell", 0);
  // The hybrid inverter and the battery tower at their size on the wall, beside each other.
  const size: V3 = [800, 260, 1000];
  const box = HOME.inverter_box;
  caseOf(b, box, size);
  b.lod = 1;
  slots(b, D + size[1], [box[0] + 60, box[2] + 60, box[0] + 740, box[2] + 200], 6);
  b.lod = 0;
  batteryBox(b, [6300, D, 0], u.kwh);
  const meter = buriedLine(b, [5800, D, 1300]);
  const cables: ProductSpec["cables"] = [
    { from: "input", to: HOME.battery_terminal, kind: "dc", door: "pack" },
    { from: "out", to: meter, kind: "ac", door: "inverter" },
  ];
  if (u.solar) cables.push({ from: "inlet:solar", to: HOME.solar_terminal, kind: "dc", door: "solar" });
  return {
    size: [W, D + 400, 5000],
    motors: [],
    board: homeBatteryForm(box, size),
    cables,
    doorOf: { solar_array: "solar", pack: "pack", inverter_sink: "inverter" },
    // The whole house with its meter; the pedestal its buried line comes from falls inside the frame.
    view: [
      [0, -300, 0],
      [W, D + 400, 5000],
    ],
    // Modelled in Blender (tools/model3d/home_battery.py) as the section of the wall the system
    // hangs on: each named part drawn as the group the design's blocks light. The lines above
    // stand in on the flat drawing.
    model: {
      id: "home-battery",
      groups: {
        wall: "shell",
        battery: "pack",
        battery_modules: "pack",
        meter: "grid",
        breaker_panel: "grid",
        solar_feed: "solar_array",
      },
      without: u.solar ? [] : ["solar_feed"],
      view: [HOME.view_low, HOME.view_high],
    },
  };
}

/** A single-pitch roof on walls W by D: high over the back wall (y = 0), low over the front, its
 *  plane meeting both walls' tops and overhanging each by 300 on the same slope. Its four corners
 *  round the outline. */
export function shedRoofOf(W: number, D: number, back = 4600, front = 3000): V3[] {
  const s = ((back - front) * 300) / D;
  return [
    [0, -300, back + s],
    [W, -300, back + s],
    [W, D + 300, front - s],
    [0, D + 300, front - s],
  ];
}

/** The low house with a single-pitch roof falling to its front, a garage door in that front:
 *  its walls (the side walls rising to the back), its roof, its door and a window. */
function shedHouse(b: Builder, W: number, D: number): void {
  b.in("shell", 0);
  b.glass([0, 0, 0], [W, D, 3000], true);
  const roof = shedRoofOf(W, D);
  const top = (x: number, y: number): V3 => [x, y, 4600 - (1600 * y) / D];
  for (const x of [0, W]) {
    loop(b, [[x, 0, 0], [x, D, 0], top(x, D), top(x, 0)]);
  }
  for (const y of [0, D]) b.seg([0, y, 0], [W, y, 0]);
  b.seg(top(0, D), top(W, D));
  b.seg(top(0, 0), top(W, 0));
  loop(b, roof);
  // The front door and a window by the street's corner; the garage door with its panels.
  front(b, D, 1300, 0, 2200, 2200);
  front(b, D, 400, 1200, 1000, 2300);
  front(b, D, 5100, 0, 7600, 2300);
  b.lod = 1;
  for (let k = 1; k < 5; k++) b.seg([5100, D, (2300 * k) / 5], [7600, D, (2300 * k) / 5]);
  b.lod = 0;
}

/** The solar inverter's house, drawn turned a quarter round so its front is seen from the other
 *  side: the single-pitch roof with its array, the inverter beside the garage door, the battery
 *  and the meter by the front door, fed from below by a buried line from the street's pedestal. */
export function solarHome(b: Builder, u: EnergyInput): ProductSpec {
  const [W, D] = [8000, 6500];
  const O: V3 = [0, W, 0];
  b.origin = O;
  b.facing = "quarter";
  shedHouse(b, W, D);
  const roof = shedRoofOf(W, D);
  // The points the model names stand in the product; the house is drawn in its own frame.
  const own = (p: V3): V3 => [W - p[1], p[0], p[2]];
  if (u.solar) {
    array(b, u.modules, 500, W - 500, [D + 300, roof[3][2]], [-300, roof[0][2]]);
    feed(b, own(SOLAR.solar_terminal), D, roof[3][2]);
  }
  b.in("shell", 0);
  const size: V3 = [800, 260, 1000];
  const box: V3 = [3900, D, 1000];
  caseOf(b, box, size);
  b.lod = 1;
  slots(b, D + size[1], [box[0] + 60, box[2] + 60, box[0] + 740, box[2] + 200], 6);
  b.lod = 0;
  batteryBox(b, [2700, D, 0], u.kwh);
  const meter = buriedLine(b, [2300, D, 1300]);
  b.origin = [0, 0, 0];
  b.facing = "up";
  const cables: ProductSpec["cables"] = [
    { from: "input", to: SOLAR.battery_terminal, kind: "dc", door: "pack" },
    { from: "out", to: placed(meter, O, 1, "quarter"), kind: "ac", door: "inverter" },
  ];
  if (u.solar) cables.push({ from: "inlet:solar", to: SOLAR.solar_terminal, kind: "dc", door: "solar" });
  return {
    size: [D + 400, W, 4800],
    motors: [],
    // The box on the wall, as the product holds it: its back plate on the wall, open towards +x.
    board: stringInverterForm(SOLAR.inverter_box, [size[1], size[0], size[2]], "+x"),
    cables,
    doorOf: { solar_array: "solar", pack: "pack", inverter_sink: "inverter" },
    // The whole house with its meter; the pedestal its buried line comes from falls inside the frame.
    view: [
      [-300, 0, 0],
      [D + 400, W, 4800],
    ],
    // Modelled in Blender (tools/model3d/solar_home.py) as the section of the front wall and the
    // roof over it: each named part drawn as the group the design's blocks light.
    model: {
      id: "solar-home",
      groups: {
        wall: "shell",
        roof: "shell",
        array: "solar_array",
        solar_feed: "solar_array",
        battery: "pack",
        meter: "grid",
      },
      without: u.solar ? [] : ["array", "solar_feed"],
      view: [SOLAR.view_low, SOLAR.view_high],
    },
  };
}

/** A charger post at `at`: its body, its screen and its cable. */
function chargerPost(b: Builder, at: V3): void {
  b.in("charger_post", 0);
  b.box(at, [380, 260, 1600]);
  b.lod = 1;
  front(b, 2660, at[0] + 70, 1100, at[0] + 310, 1450);
  b.poly([
    [at[0] + 380, 2530, 1200],
    [at[0] + 520, 2600, 700],
    [at[0] + 420, 2560, 300],
  ]);
  b.lod = 0;
}

/** The model's charger posts, in their order along the row. */
const POSTS = [1, 2, 3, 4].map((k) => `charger_post_${k}`);

export function siteUnit(b: Builder, u: EnergyInput): ProductSpec {
  b.in("shell", 0);
  const cabinets = Math.max(1, Math.min(5, Math.ceil(u.kwh / 100)));
  b.box([-200, -200, -150], [cabinets * 1300 + 2200, 1500, 150], false);
  b.in("pack", 0);
  for (let k = 0; k < cabinets; k++) {
    const x = k * 1300;
    roundBox(b, [x, 0, 0], [1200, 1000, 2200], 0.1);
    // Its doors' shut line and their bar handle; its louvres closer.
    b.seg([x + 600, 1000, 120], [x + 600, 1000, 2080]);
    b.seg([x + 540, 1000, 1000], [x + 540, 1000, 1300]);
    b.lod = 1;
    for (let r = 1; r < 8; r++) b.seg([x + 40, 1000, r * 270], [x + 1160, 1000, r * 270]);
    b.lod = 0;
  }
  b.in("shell", 0);
  const px = cabinets * 1300;
  caseOf(b, [px, 0, 0], [1500, 1000, 2200]);
  b.lod = 1;
  slots(b, 1000, [px + 100, 200, px + 1400, 600], 8);
  b.lod = 0;
  b.in("grid", 0);
  b.box([px + 1700, 100, 0], [500, 700, 1300]);
  // The model stands from the power cabinet's corner: the points it names are told from there.
  const here = (p: V3): V3 => [px + p[0], p[1], p[2]];
  const posts = POSTS.slice(0, Math.min(4, u.chargers)).map((_, k) => here(SITE[`charger_terminal_${k + 1}`]));
  for (const end of posts) chargerPost(b, [end[0] - 190, 2400, 0]);
  const cables: ProductSpec["cables"] = [
    { from: "input", to: here(SITE.battery_terminal), kind: "dc", door: "pack" },
    { from: "out", to: here(SITE.grid_terminal), kind: "ac", door: "inverter" },
    ...posts.map((p) => ({ from: "inlet:charger" as const, to: p, kind: "ac" as const, door: "charger" })),
  ];
  return {
    size: [px + 2200, 2700, 2200],
    motors: [],
    board: siteUnitForm(px),
    cables,
    doorOf: { pack: "pack", charger_post: "charger" },
    // Modelled in Blender (tools/model3d/site_unit.py) from the power cabinet's corner: two battery
    // cabinets, the power cabinet, the grid's kiosk and as many charger posts as the unit has.
    model: {
      id: "site-unit",
      at: [px, 0, 0],
      groups: {
        pad: "shell",
        power_cabinet: "shell",
        battery_far: "pack",
        battery_near: "pack",
        racks: "pack",
        grid_box: "grid",
        ...Object.fromEntries(POSTS.map((name) => [name, "charger_post"])),
      },
      without: POSTS.slice(Math.min(4, u.chargers)),
    },
  };
}

/** One leaf of the folding panel, leaning on its kickstand beside the station: its frame, and its
 *  cells drawn at every distance, so it reads as a solar panel and not a bare sheet. */
function leaf(b: Builder, y: number): void {
  // Standing behind the station on its kickstand, leaning back: one frame, its cells in rows.
  const at = (u: number, v: number): V3 => [y + 180 * u, -150 - 90 * v, 330 * v];
  loop(b, [at(0, 0), at(1, 0), at(1, 1), at(0, 1)]);
  for (let r = 1; r < 4; r++) b.seg(at(0, r / 4), at(1, r / 4));
  b.seg(at(0.5, 0.6), [y + 90, -40, 0]);
}

export function powerStation(b: Builder, u: EnergyInput): ProductSpec {
  b.in("shell", 0);
  // An opaque case: its far faces and what is inside it are hidden but for the part lit.
  roundBox(b, [0, 0, 0], [320, 210, 240], 0.18);
  b.glass([10, 6, 7], [300, 198, 226], true);
  // The carrying handle: one round bar arched over the top, from post to post.
  const arch = spline([[48, 236], [50, 270], [70, 286], [250, 286], [270, 270], [272, 236]]); // prettier-ignore
  tubeAlong(b, (t) => [arch(t)[0], 105, arch(t)[1]], 9, { nu: 48, keep: (p) => p[2] > 242 }, [0, 1, 0]);
  front(b, 210, 30, 150, 140, 215);
  for (const x of [190, 260]) b.circle([x, 210, 180], 20, "y", 28);
  b.lod = 1;
  for (const x of [190, 260]) for (const dx of [-6, 6]) b.seg([x + dx, 210, 174], [x + dx, 210, 186]);
  for (let k = 0; k < 3; k++) front(b, 210, 40 + k * 26, 60, 56 + k * 26, 68);
  b.circle([250, 210, 70], 10, "y", 16);
  slots(b, 0, [40, 40, 280, 200], 10);
  b.lod = 0;
  b.in("pack", 0);
  b.box([20, 20, 12], [280, 90, 80]);
  b.lod = 1;
  for (let i = 0; i < 16; i++) b.circle([36 + (i % 8) * 35, 42 + Math.floor(i / 8) * 46, 92], 10, "z", 14);
  b.lod = 0;
  if (u.solar) {
    b.in("solar_array", 0);
    const n = Math.max(1, Math.min(4, u.modules));
    for (let k = 0; k < n; k++) leaf(b, 20 + k * 190 - (n > 2 ? 190 : 0));
  }
  const cables: ProductSpec["cables"] = [{ from: "input", to: STATION.pack_terminal, kind: "dc", door: "pack" }];
  if (u.solar) cables.push({ from: "inlet:solar", to: STATION.solar_terminal, kind: "dc", door: "solar" });
  return {
    size: [520, 760, 300],
    motors: [],
    board: powerStationForm(STATION.board_anchor),
    cables,
    doorOf: { pack: "pack", solar_array: "solar" },
    // Modelled in Blender (tools/model3d/power_station.py): each named part drawn as the group the
    // design's blocks light. The lines above stand in on the flat drawing.
    model: {
      id: "power-station",
      groups: { case: "shell", handle: "shell", cells: "pack", folding_panel: "solar_array" },
      without: u.solar ? [] : ["folding_panel"],
    },
  };
}
