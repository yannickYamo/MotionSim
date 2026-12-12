// In the tests of the page, the power path is answered at once with a path whose every part
// holds: a page test has no engine behind it, and the verdict it reads is then the drive's own,
// as before the answer covered the path. The path's own tests turn `viaApi.on` and hand
// `api.path` their answers.
import { api } from "../src/api";
import type { PathAnswer } from "../src/api";

export const viaApi = { on: false };

const HOLDS: PathAnswer = {
  stages: [
    { id: "source", name: "Source", kind: "supply", said: "a supply" },
    { id: "link", name: "DC link", level: "ok", capacitance: 470e-6, said: "the usual parts", blocks: [] },
    { id: "inverter", name: "Inverter" },
    { id: "motor", name: "Motor" },
  ],
  drawn: { i_rms: 10, i_peak: 20, from: "the design point" },
  link_usual: { precharge: true, contactor: true, fuse: true, sensing: true },
  assumed: [],
  level: "ok",
};

export const askPath = (body: unknown): PathAnswer | Promise<PathAnswer> =>
  viaApi.on ? api.path(body) : structuredClone(HOLDS);
