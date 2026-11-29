// The lab plan as the engine answers it.

/** One bench test of a lab plan: what it removes from the verdict's doubts and how to run it. */
export interface LabTest {
  id: string;
  title: string;
  why: string;
  /** The same in a word or two. */
  rank: string;
  removes: string[];
  points: string[];
  instrument: string;
  predicted: string | null;
  stop: string[];
  hazards: string[];
  then: string;
}
export interface LabPlan {
  device: string;
  tests: LabTest[];
  /** The test the verdict leans on most, wherever it stands in the order. */
  most: string | null;
  lead: string;
  note: string;
}
