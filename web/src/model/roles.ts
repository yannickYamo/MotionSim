// The parts each role puts on a board, from the design: the input and its filter, a stage's
// inlet, magnetics and switches as packaged, the link's capacitors as this board makes them, the
// control supplies, the controller, and the output. Each is drawn at its own origin; layout.ts
// sets it into its area.

import type { V3 } from "./build";
import type { CapStyle } from "./boardform";
import type { Item } from "./layout";
import { chip, electrolytic, header, qfp, soic, terminal, toroid, transformer } from "./parts";
import { switchGroup } from "./packages";
import type { PkgClass } from "./packages";

/** Two solder pads with their wires' stubs: a battery's leads or a motor's, soldered on. */
export function padsItem(group: string, n: number, name: string, words: string): Item {
  return (b, art) => {
    b.in(group, 0);
    for (let k = 0; k < n; k++) {
      b.box([k * 6, 0, 0], [4.5, 4, 0.4], false);
      b.cyl([k * 6 + 2.25, 2, 0.4], 1.1, 3, "z", false);
      art.pads.push({ x: k * 6 + 2.25, y: 2, r: 1.8 });
    }
    art.silk.push({ text: words, x: 0, y: 6.5 });
    return { anchors: { [name]: [n * 3, 2, 3] } };
  };
}

/** A screw terminal of `n` ways with its words. */
export function terminalItem(group: string, n: number, name: string, words: string): Item {
  return (b, art) => {
    b.in(group, 0);
    terminal(b, [0, 0, 0], n);
    art.silk.push({ text: words, x: 0, y: 10 });
    art.pads.push(...Array.from({ length: n }, (_, k) => ({ x: 2.5 + k * 5, y: 3, r: 1.4 })));
    return { anchors: { [name]: [n * 2.5, 4, 9] } };
  };
}

/** The input's fuse. */
export const fuseItem =
  (group: string): Item =>
  (b, art) => {
    b.in(group, 0);
    b.lod = 1;
    b.box([0, 0, 0], [10, 4, 4]);
    art.silk.push({ text: "F1", x: 0, y: 5.5 });
  };

/** The mains filter: a common-mode choke and its film capacitors. */
export const filterItems = (group: string): Item[] => [
  (b) => {
    b.in(group, 0);
    toroid(b, [9, 9, 0], 9, 10);
  },
  (b) => {
    b.in(group, 0);
    for (const k of [0, 1]) b.box([0, k * 9, 0], [14, 7, 11]);
  },
];

/** A stage's magnetics: a choke, a transformer, or the output filter's two chokes. */
export function magnetItem(group: string, m: "choke" | "transformer" | "filter", ref: number): Item {
  return (b, art) => {
    b.in(group, 0);
    if (m === "choke") toroid(b, [11, 11, 0], 11, 11);
    if (m === "transformer") transformer(b, [0, 0, 0], [26, 20, 18]);
    if (m === "filter") for (const k of [0, 1]) toroid(b, [7.5 + k * 16, 7.5 + k * 10, 0], 7.5, 9);
    art.silk.push({ text: m === "transformer" ? `T${ref}` : `L${ref}`, x: 0, y: -2 });
  };
}

/** The bridge rectifier of a front end. */
export const bridgeItem =
  (group: string): Item =>
  (b, art) => {
    b.in(group, 0);
    b.box([0, 0, 0], [10, 10, 4]);
    art.silk.push({ text: "BR1", x: 0, y: -2 });
  };

export interface SwitchSpec {
  n: number;
  pkg: PkgClass;
  positions: number;
  sink: boolean;
}

/** A leg's current shunt and its gate resistors, by its switches. */
export function shuntItem(group: string): Item {
  return (b, art) => {
    b.in(group, 0);
    b.box([0, 0, 0], [6.3, 3.2, 0.7], false);
    b.lod = 1;
    for (let k = 0; k < 3; k++) chip(b, [k * 2.6, 4.6, 0], 1.6, 0.8);
    art.pads.push({ x: 0.6, y: 1.6, r: 0.7 }, { x: 5.7, y: 1.6, r: 0.7 });
    art.pours.push({ x: -0.6, y: -0.6, w: 7.5, d: 4.4 });
  };
}

/** Small parts in a grid: the resistors and capacitors round a chip. */
export function passivesItem(group: string, n: number): Item {
  return (b) => {
    b.in(group, 1);
    const cols = Math.ceil(Math.sqrt(n * 2));
    for (let k = 0; k < n; k++) chip(b, [(k % cols) * 2.6, Math.floor(k / cols) * 1.9, 0], 1.6, 0.8);
  };
}

/** A sensor at the shaft: the encoder's chip facing its magnet, or the three Hall sensors. */
export function sensorItems(kind: "encoder" | "hall"): Item[] {
  if (kind === "encoder")
    return [
      (b, art) => {
        b.in("control", 0);
        b.box([0, 0, 0], [4, 4, 0.9]);
        b.lod = 1;
        for (let k = 0; k < 4; k++) chip(b, [5.2, k * 1.4, 0], 1, 0.5);
        art.silk.push({ text: "U7", x: 0, y: -1.5 });
      },
    ];
  return [0, 1, 2].map((k): Item => (b, art) => {
    b.in("control", 0);
    b.box([0, 0, 0], [3, 3, 1.1]);
    art.silk.push({ text: `H${k + 1}`, x: 0, y: -1.2 });
  });
}

/** A small connector: its body and its pins' row. */
export function connectorItem(group: string, pins: number): Item {
  return (b) => {
    b.in(group, 0);
    const w = pins * 1.25 + 1.5;
    b.box([0, 0, 0], [w, 4, 4.5]);
    b.lod = 1;
    for (let k = 0; k < pins; k++) b.seg([1.4 + k * 1.25, 0, 0.6], [1.4 + k * 1.25, -0.8, 0]);
  };
}

/** A stage's switches as packaged, with their driver beside them. */
export function switchItem(group: string, s: SwitchSpec, ref: number): Item {
  return (b, art) => {
    b.in(group, 0);
    const dies = switchGroup(b, [0, 0, 0], s, art);
    art.silk.push({ text: `Q${ref}`, x: 0, y: -4 });
    return { dies };
  };
}

/** The gate driver of a stage, with its bootstrap parts. */
export function driverItem(group: string, n: number, ref: number): Item {
  return (b, art) => {
    b.in(group, 0);
    soic(b, [0, 0, 0], n > 2 ? 16 : 8);
    b.lod = 2;
    for (let k = 0; k < Math.min(n, 6); k++) chip(b, [k * 3.4, 7, 0], 1.6, 0.8);
    art.silk.push({ text: `U${ref + 1}`, x: 0, y: -2 });
  };
}

/** A stage's inlet: its terminal of `n` ways and its words (the array's strings, the chargers'). */
export const inletItem = (group: string, n: number, words: string): Item =>
  terminalItem(group, n, `inlet:${group}`, words);

/** The link's capacitors as this board makes them: cans, banks of chip capacitors, or a film block. */
export function capItems(n: number, style: CapStyle): Item[] {
  if (style.kind === "film") {
    return [
      (b, art) => {
        b.in("link", 0);
        b.box([0, 0, 0], [60, 24 + n * 18, style.h]);
        b.lod = 1;
        for (let k = 0; k < n; k++) b.seg([0, 12 + k * 18, style.h], [60, 12 + k * 18, style.h]);
        art.silk.push({ text: "C1", x: 0, y: -2 });
      },
    ];
  }
  return Array.from({ length: n }, (_, k): Item => {
    if (style.kind === "can")
      return (b, art) => {
        b.in("link", 0);
        electrolytic(b, [style.r, style.r, 0], style.r, style.h);
        art.silk.push({ text: `C${k + 1}`, x: 0, y: -2 });
      };
    return (b, art) => {
      b.in("link", 0);
      for (let j = 0; j < 4; j++) chip(b, [0, j * 2.4, 0], 3.2, 1.6);
      art.pads.push({ x: 1.6, y: 4, r: 0.6 });
    };
  });
}

/** The control supplies: a small transformer, its controller, a can and its parts. */
export const auxItems = (): Item[] => [
  passivesItem("aux", 8),
  (b, art) => {
    b.in("aux", 0);
    transformer(b, [0, 0, 0], [18, 14, 14]);
    art.silk.push({ text: "T9", x: 0, y: -2 });
  },
  (b) => {
    b.in("aux", 0);
    soic(b, [0, 0, 0], 8);
    electrolytic(b, [4, 12, 0], 3.2, 9);
    b.lod = 2;
    for (let k = 0; k < 4; k++) chip(b, [k * 3.6, 18, 0], 2, 1.2);
  },
];

/** The controller: its processor, crystal, programming header and the parts round it. */
export function controlItems(small: boolean): Item[] {
  const size = small ? 7 : 12;
  return [
    connectorItem("control", small ? 4 : 6),
    passivesItem("control", small ? 8 : 14),
    (b, art) => {
      b.in("control", 0);
      qfp(b, [1.2, 1.2, 0], size, small ? 8 : 12);
      b.lod = 2;
      for (let k = 0; k < 8; k++) chip(b, [(k % 4) * 3, size + 4 + Math.floor(k / 4) * 2.4, 0], 1.6, 0.8);
      art.silk.push({ text: "U4", x: 0, y: -2 });
      return { anchors: { control: [size / 2, size / 2, 1.4] as V3 } };
    },
    (b) => {
      b.in("control", 0);
      if (!small) header(b, [0, 0, 0], 5);
      b.box([0, small ? 0 : 5, 0], [5, 2.5, 1.2]);
    },
  ];
}
