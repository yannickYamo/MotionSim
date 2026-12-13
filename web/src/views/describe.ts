// Describe it: a few sentences about the product, sent to the page's own chat as a
// request for a draft (app/chat.py `Chat.draft`), come back as the product and what it must do.
// Each figure is said with where it came from: "from your words" with the words it was read from,
// else "proposed". Build it takes the product and those figures to "What it must do".

import { api } from "../api";
import { startBox } from "../control/entry";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { ui } from "../store";
import type { DescribeDraft } from "../store";
import { provTag } from "./blockacts";
import { waiting } from "./html";

/** One requirement of the draft: its figure and unit where said, else proposed, with its tag. */
function row(r: DescribeDraft["requirements"][number]): string {
  const value = r.value === null ? "" : `<b>${escape(String(r.value))} ${escape(r.unit)}</b> `;
  const words = r.prov === "said" && r.words ? `<span class="quiet small">"${escape(r.words)}"</span>` : "";
  const outside = r.outside ? `<span class="quiet small">what you said is outside its range: proposed</span>` : "";
  return (
    `<li><span class="draft-label">${escape(r.label)}</span><span class="draft-value">${value}` +
    `${provTag(r.prov)}</span>${words}${outside}</li>`
  );
}

/** The draft that came back: the product, why, what it must do, and Build it. */
function draftCard(d: DescribeDraft): string {
  if (!d.product)
    return (
      `<div class="draft" role="status"><p>No product of ours was named. ` +
      `<button type="button" class="link" data-way="app">Choose an application${icon("arrow-right")}</button></p></div>`
    );
  return (
    `<section class="draft" aria-labelledby="draft-h"><h3 id="draft-h" tabindex="-1">` +
    `${escape(sentence(d.label ?? ""))}</h3>${d.why ? `<p class="quiet small">${escape(sentence(d.why))}.</p>` : ""}` +
    `<ul class="draft-rows">${d.requirements.map(row).join("")}</ul>` +
    `<div class="actions first-go"><span></span><button type="button" class="primary" data-draft-build>` +
    `Build it${icon("arrow-right")}</button></div></section>`
  );
}

/** Where the engine runs in the browser there is no model to ask: said in place of the box, with
 *  the one command that starts the same page on the user's computer. */
function hosted(): string {
  return (
    `<section class="path describe"><p class="fact">${icon("cpu")}<span>` +
    `<span class="tag">runs on your computer</span> A draft is written by a language model, asked with ` +
    `your own API key, which this page does not hold. One command starts the same page there, with ` +
    `Describe it:</span></p>${startBox()}</section>`
  );
}

/** Describe it's body: the box, the press that drafts, and the draft or why none came. */
export function describeBody(): string {
  if (api.mode() === "browser") return hosted();
  const busy = ui.drafting;
  const box =
    `<label class="sr" for="describe-box">What it must do, in a few sentences</label>` +
    `<textarea id="describe-box" data-describe rows="4" maxlength="4000" spellcheck="true" ` +
    `placeholder="A washing machine with an 8 kg drum that spins at 1400 rpm, on 230 V mains.">` +
    `${escape(ui.draftWords)}</textarea>`;
  const go =
    `<div class="actions describe-go"><span class="quiet small">Uses your API key, one short call.</span>` +
    `<button type="button" class="ghost" data-describe-go${busy ? ' disabled aria-busy="true"' : ""}>` +
    `${busy ? "Drafting" : "Draft it"}${icon("arrow-right")}</button></div>`;
  const said = ui.draftSaid ? `<p class="help" role="status">${escape(ui.draftSaid)}</p>` : "";
  const out = busy ? waiting("Drafting what it must do.") : ui.draft ? draftCard(ui.draft) : said;
  return `<section class="path describe">${box}${go}${out}</section>`;
}
