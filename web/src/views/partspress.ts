// The presses to a stage's parts, and the slot the drive's answer shows its front end's parts in.
// Kept light so that the answer's views load nothing of the Parts step until it is drawn.
import { escape } from "../format";
import { icon } from "../icons";

/** A press to a stage's chip on Parts, said with the stage's name for a reader. */
export const partsPress = (chip: string, of: string): string =>
  ` <button type="button" class="link to-path" data-parts-stage="${escape(chip)}">${icon("arrow-left")}Its part` +
  `<span class="sr-only">: ${escape(of)}</span></button>`;

/** The front end's parts under a fold on the drive's answer: filled in by the Parts views. */
export const answerFolds = { frontEnd: (): string => "" };
