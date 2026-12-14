// The symbols a power product's circuit is drawn in, each a path about a point: the sources (an
// array's module, a battery's plates, the AC point), what is inside a converter's box (the way it
// switches, so a boost, a bridge through a transformer and a three-phase bridge read apart), and
// the passives on the wires (a capacitor to the return, a wound inductor, a resistor).

/** A converter's box, 80 by 60 about its middle. */
export const BOX_W = 80;
export const BOX_H = 60;

const line = (d: string, cls = "sym"): string => `<path class="${cls}" d="${d}"/>`;

/** Four humps of a winding from (x, y), 40 long. */
const coil = (x: number, y: number): string => `M${x} ${y}` + [0, 1, 2, 3].map(() => "a5 5 0 0 1 10 0").join("");

/** A switch from (x, y) down 14: a gap bridged by a blade standing open. */
const sw = (x: number, y: number): string => `M${x} ${y}v3M${x} ${y + 14}v-3M${x} ${y + 11}l5 -7`;

/** A diode pointing right, about (x, y). */
const diode = (x: number, y: number): string => `M${x - 4} ${y - 4}v8l7 -4zM${x + 3} ${y - 4}v8`;

/** A boost: the inductor, the switch to the return and the diode onward. */
export const boostSym = (x: number, y: number): string =>
  line(`${coil(x - 30, y - 4)}h8M${x + 14} ${y - 4}` + `v4${sw(x + 14, y)}v6`) +
  line(`${diode(x + 24, y - 4)}M${x + 27} ${y - 4}h6M${x - 30} ${y + 20}h63`);

/** A bridge either side of a transformer; with the resonant capacitors where it is a CLLC. */
export function bridgedSym(x: number, y: number, resonant: boolean): string {
  const leg = (lx: number) => `${sw(lx, y - 16)}M${lx} ${y - 2}v4${sw(lx, y + 2)}`;
  const turns = (tx: number, side: number) =>
    `M${tx} ${y - 12}` + [0, 1, 2].map(() => `a4 4 0 0 ${side > 0 ? 1 : 0} 0 8`).join("");
  const plates = (px: number) => `M${px - 2} ${y - 16}v8M${px + 2} ${y - 16}v8`;
  return (
    line(`${leg(x - 30)}${leg(x - 20)}${leg(x + 20)}${leg(x + 30)}`) +
    line(`${turns(x - 5, -1)}${turns(x + 5, 1)}M${x - 1} ${y - 13}v26M${x + 1} ${y - 13}v26`) +
    (resonant ? line(plates(x - 12) + plates(x + 12)) : "")
  );
}

/** A three-phase bridge: three legs of two switches between the rails. */
export const bridgeSym = (x: number, y: number): string =>
  line(`M${x - 28} ${y - 20}h56M${x - 28} ${y + 20}h56`) +
  line([-18, 0, 18].map((dx) => `M${x + dx} ${y - 20}v2${sw(x + dx, y - 18)}v4${sw(x + dx, y)}v6`).join(""));

/** A rectifier: the diode bridge's diamond, with the AC and the DC it stands between. */
export const rectifierSym = (x: number, y: number): string =>
  line(`M${x} ${y - 16}l16 16l-16 16l-16 -16z${diode(x - 8, y - 8)}${diode(x + 8, y + 8)}`);

/** An isolated step down: a switch, a transformer and a diode. */
export const flybackSym = (x: number, y: number): string =>
  line(
    `M${x - 6} ${y - 12}a4 4 0 0 0 0 8a4 4 0 0 0 0 8a4 4 0 0 0 0 8M${x + 6} ${y - 12}` +
      `a4 4 0 0 1 0 8a4 4 0 0 1 0 8a4 4 0 0 1 0 8M${x - 1} ${y - 13}v26M${x + 1} ${y - 13}v26`,
  ) + line(`${sw(x - 22, y - 4)}${diode(x + 22, y - 12)}`);

/** A module of the array: its frame, its cells and the light onto it. */
export const moduleSym = (x: number, y: number): string =>
  line(`M${x - 24} ${y - 16}h48v32h-48zM${x - 8} ${y - 16}v32M${x + 8} ${y - 16}v32M${x - 24} ${y}h48`) +
  line(`M${x - 40} ${y - 34}l8 8m-5 0h5v-5M${x - 28} ${y - 38}l8 8m-5 0h5v-5`);

/** Three cells' plates on the wire, about (x, y): 14 either way. */
const plates = (x: number, y: number): string =>
  [0, 1, 2].map((i) => `M${x - 14 + 12 * i} ${y - 12}v24M${x - 9 + 12 * i} ${y - 6}v12`).join("");

/** A battery at a wire's start: its plates, closed to the return behind them. */
export const batterySym = (x: number, y: number): string =>
  line(`${plates(x, y)}M${x - 14} ${y}h-10`) + ground(x - 24, y);

/** A battery at a wire's end: its plates, closed to the return after them. */
export const batteryEndSym = (x: number, y: number): string =>
  line(`${plates(x, y)}M${x + 15} ${y}h10`) + ground(x + 25, y);

/** The return: three bars under a short drop from (x, y). */
export const ground = (x: number, y: number): string =>
  line(`M${x} ${y}v8M${x - 8} ${y + 8}h16M${x - 5} ${y + 12}h10M${x - 2} ${y + 16}h4`);

/** A capacitor from the wire at (x, y) down to the return. */
export const capSym = (x: number, y: number): string =>
  line(`M${x} ${y}v22M${x - 9} ${y + 22}h18M${x - 9} ${y + 28}h18M${x} ${y + 28}v10`) + ground(x, y + 38);

/** A switched resistor from the wire at (x, y) down to the return. */
export const resistorSym = (x: number, y: number): string =>
  line(`${sw(x, y)}M${x} ${y + 14}l4 2l-8 4l8 4l-8 4l8 4l-4 2v4`) + ground(x, y + 38);

/** A wound inductor along the wire from (x, y), 40 long. */
export const inductorSym = (x: number, y: number): string => line(coil(x, y));

/** An AC point: a circle with a wave, of radius 16. */
export const acSym = (x: number, y: number): string =>
  `<circle class="sym" cx="${x}" cy="${y}" r="16"/>` + line(`M${x - 9} ${y}q4.5 -8 9 0t9 0`);

/** An outlet: a circle with its two slots. */
export const outletSym = (x: number, y: number): string =>
  `<circle class="sym" cx="${x}" cy="${y}" r="16"/>` + line(`M${x - 5} ${y - 5}v10M${x + 5} ${y - 5}v10`);

/** A home beside the grid's point: its roof and walls. */
export const homeSym = (x: number, y: number): string =>
  line(`M${x - 14} ${y}l14 -12l14 12M${x - 10} ${y - 2}v14h20v-14`);

/** The controller: a chip with its pins. */
export const chipSym = (x: number, y: number): string =>
  `<rect class="sym" x="${x - 16}" y="${y - 12}" width="32" height="24" rx="2"/>` +
  line([-9, 0, 9].map((dx) => `M${x + dx} ${y - 12}v-5M${x + dx} ${y + 12}v5`).join(""));
