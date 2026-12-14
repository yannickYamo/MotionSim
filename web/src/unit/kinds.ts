// The kinds a power product's sources are chosen among, as the engine's setup lists them
// (service/unit/kinds.py): each kind of cell and each module, with the figures the model reads.

import { app } from "../store";

/** A kind of cell: its name, how a sentence says it, and a cell's own figures. */
export interface CellKind {
  id: string;
  name: string;
  said: string;
  trait: string;
  /** V a cell: nominal, full and at its cut-off. */
  v: number;
  v_full: number;
  v_cut: number;
  /** Ω·Ah at 25 °C. */
  ohm_ah: number;
  /** °C under which it takes no charge. */
  t_freeze: number;
  cycles: number;
}

/** A module: its name and its figures at standard test conditions. */
export interface ModuleKind {
  id: string;
  name: string;
  trait: string;
  w: number;
  v_oc: number;
  v_mp: number;
  i_sc: number;
  i_mp: number;
  /** 1/K, of the open-circuit voltage and of the maximum power. */
  beta_voc: number;
  gamma_pmax: number;
  noct: number;
}

export interface UnitKinds {
  cells: CellKind[];
  modules: ModuleKind[];
}

export const cellKinds = (): CellKind[] => app.setup?.unit_kinds?.cells ?? [];
export const moduleKinds = (): ModuleKind[] => app.setup?.unit_kinds?.modules ?? [];

/** The kind of cell a pack is made of, and the module an array is made of. */
export const cellOf = (id: unknown): CellKind | undefined => cellKinds().find((c) => c.id === id);
export const moduleOf = (id: unknown): ModuleKind | undefined => moduleKinds().find((m) => m.id === id);

/** A module's power at its best, W; 0 for one not known. */
export const moduleW = (id: unknown): number => moduleOf(id)?.w ?? 0;
