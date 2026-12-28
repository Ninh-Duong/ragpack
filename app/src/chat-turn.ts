// One question with its answer: text, check marks, model and rating. All of it is untrusted text.
import { Chat, Turn } from "./chat";
import { renderMarkdown, renderMermaid } from "./markdown";
import { run } from "./sidecar";
import { sources } from "./sources";
import { esc, icon } from "./ui";

function problemList(t: Turn): string {
  if (!t.problems?.length) return "";
  return `<div class="alert unconfirmed"><strong class="usage-warning">${icon("alert")}Not confirmed by the source</strong>
    <ul>${t.problems.map((p) => `<li>${esc(p.claim)}<div class="muted">${esc(p.reason)}</div></li>`).join("")}</ul></div>`;
}

function notFound(t: Turn): string {
  if (t.found !== false) return "";
  return `<p><span class="badge warn">${icon("x")}Not in this repository</span></p>
    <p class="muted">Searched: ${esc(t.searched?.join(", ") || "nothing")}</p>`;
}

function facts(t: Turn): string {
  const tokens = t.tokens ? `${t.tokens.input.toLocaleString()} input, ${t.tokens.output.toLocaleString()} output` : "Unknown";
  const name = sources().find((s) => s.id === t.source)?.name ?? t.source;
  return [name, t.model || "default model", t.effort && `effort ${t.effort}`, `tokens: ${tokens}`, `${Math.round(t.seconds)} s`]
    .filter(Boolean).join(" · ");
}

const RATINGS = { right: ["check", "Right"], wrong: ["x", "Wrong"] };

/** Adds the turn to the page. Diagrams need the element to be in the page already. */
export function addTurn(host: HTMLElement, t: Turn, index: number): HTMLElement {
  const el = document.createElement("article");
  el.className = "turn";
  el.setAttribute("aria-labelledby", `turn-${index}`);
  const files = Object.fromEntries((t.sources ?? []).map((s) => [s.path, ""]));
  el.innerHTML = `<h2 class="question" id="turn-${index}" tabindex="-1">${esc(t.question)}</h2>${notFound(t)}
    <div class="doc">${renderMarkdown(t.text ?? "", files, true)}</div>${problemList(t)}
    <div class="row turn-foot"><span class="muted num">${esc(facts(t))}</span><span class="row" role="group" aria-label="Rate this answer">${
      Object.entries(RATINGS).map(([id, [ic, label]]) =>
        `<button type="button" data-rate="${id}" data-turn="${index}" aria-pressed="${t.rating === id}">${icon(ic)}${label}</button>`).join("")}</span></div>`;
  host.append(el);
  void renderMermaid(el);
  return el;
}

/** Right or Wrong; a second click takes it back. The mark changes at once and returns when it could not be saved. */
export async function rate(chat: Chat, button: HTMLButtonElement): Promise<void> {
  const index = Number(button.dataset.turn);
  const turn = chat.turns[index];
  const before = turn.rating;
  const show = (rating: Turn["rating"]) => {
    turn.rating = rating;
    button.parentElement!.querySelectorAll<HTMLElement>("[data-rate]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.rate === rating)));
  };
  const next = button.dataset.rate as "right" | "wrong";
  show(before === next ? null : next);
  try {
    await run(["chats", chat.pack, "--rate", chat.id!, String(index), turn.rating ?? "none"]);
  } catch (e) {
    show(before);
    throw new Error(`The rating was not saved: ${e instanceof Error ? e.message : String(e)}`);
  }
}
