// Which documents are written: the list with estimates, and "Write documents (n)" of a pack, which always asks first.
import { forgetPicks, loadChoice, mountPicker } from "./picker";
import { run } from "./sidecar";
import { esc, statusBadge } from "./ui";
import { activeRun, samePack, startWriting, watchRun } from "./writing";

// ---- Documents ----

interface Doc { id: string; status: string; tokens: number; selected: boolean }
/** What the user ticked for one repository or pack; it is kept while the app runs, until a run starts. */
export interface DocPicks { source?: string; ids?: Set<string> }
interface DocOptions { picks: DocPicks; unknown: string; hint?: string; onChange: () => void }
export interface Documents {
  /** The ticked documents; undefined when the list is not known. */
  value: () => string[] | undefined;
  /** The user changed the ticks. */
  touched: () => boolean;
  load: (source: string) => void;
}

const plural = (n: number) => `${n} document${n === 1 ? "" : "s"}`;

function docRow(d: Doc, checked: boolean): string {
  return `<li><label><input type="checkbox" value="${esc(d.id)}" ${checked ? "checked" : ""}><span class="mono">${esc(d.id)}</span>
    ${statusBadge(d.status === "pending" ? "not-written" : d.status, true)}
    <span class="muted num">about ${d.tokens.toLocaleString()} tokens</span></label></li>`;
}

function docList(docs: Doc[], checked: (d: Doc) => boolean): string {
  return `<details><summary>Documents to write: <span class="num" data-count></span></summary>
    <div class="row"><button type="button" data-all>Select all</button><button type="button" data-none>Select none</button></div>
    <ul class="doc-picks">${docs.map((d) => docRow(d, checked(d))).join("")}</ul></details>
    <p class="num" data-estimate></p>`;
}

const boxesIn = (host: HTMLElement) => [...host.querySelectorAll<HTMLInputElement>("input[type=checkbox]")];
const ticked = (host: HTMLElement) => boxesIn(host).filter((b) => b.checked).map((b) => b.value);

function showCount(host: HTMLElement, docs: Doc[], hint = ""): void {
  const ids = new Set(ticked(host));
  const tokens = docs.filter((d) => ids.has(d.id)).reduce((sum, d) => sum + d.tokens, 0);
  host.querySelector("[data-count]")!.textContent = `${ids.size} of ${docs.length}`;
  host.querySelector("[data-estimate]")!.textContent =
    `Estimate: about ${tokens.toLocaleString()} input tokens for ${plural(ids.size)}. ${hint}`;
}

/** The documents of a pack or a repository folder with a checkbox and an estimate each. */
export function mountDocuments(host: HTMLElement, o: DocOptions): Documents {
  let docs: Doc[] | undefined;
  let request = 0;
  const show = (list: Doc[] | undefined) => {
    docs = list?.length ? list : undefined;
    host.innerHTML = docs ? docList(docs, (d) => o.picks.ids?.has(d.id) ?? d.selected) : `<p class="muted">${esc(o.unknown)}</p>`;
    if (docs) showCount(host, docs, o.hint);
    o.onChange();
  };
  const picked = () => {
    o.picks.ids = new Set(ticked(host));
    showCount(host, docs!, o.hint);
    o.onChange();
  };
  host.addEventListener("change", picked);
  host.addEventListener("click", (e) => {
    const button = (e.target as HTMLElement).closest<HTMLElement>("[data-all], [data-none]");
    if (!button) return;
    boxesIn(host).forEach((b) => (b.checked = button.hasAttribute("data-all")));
    picked();
  });
  return {
    value: () => docs && ticked(host),
    touched: () => !!docs && !!o.picks.ids,
    load: async (source) => {
      const mine = ++request;
      if (o.picks.source !== source) Object.assign(o.picks, { source, ids: undefined });
      docs = undefined;
      if (!source) return show(undefined);
      host.innerHTML = `<p class="muted">Token estimate: reading the documents...</p>`;
      o.onChange();
      const list = await run<Doc[]>(["documents", source]).catch(() => undefined);
      if (mine === request && host.isConnected) show(list);
    },
  };
}

// ---- Write documents (n) ----

export interface WriteForm { rewrite: (id: string, name: string, back: () => void) => void }
interface Job { pack: string; name: string; n: number; rewrite?: { id: string; name: string } }

const picksByPack = new Map<string, DocPicks>();

/** The choice before a write. A run starts only with its submit button. */
function mountChoice(box: HTMLElement, job: Job, back: () => void): void {
  const { pack, name, n, rewrite } = job;
  box.innerHTML = `<form class="card" aria-label="${esc(rewrite ? `Rewrite ${rewrite.name}` : "Write documents")}">
    <h2 tabindex="-1">${rewrite ? `Rewrite ${esc(rewrite.name)}` : "Write documents"}</h2>${rewrite ? `<p>The current text stays until the new one passed its checks.</p>` : ""}
    <div data-writer></div><div class="docs" data-docs></div>
    <div class="row"><button class="primary" type="submit" aria-describedby="write-reason" disabled></button>
      <button type="button" data-back>Back</button><span class="muted" id="write-reason" data-reason></span></div></form>`;
  const $ = <T extends HTMLElement>(sel: string) => box.querySelector<T>(sel)!;
  const submit = $<HTMLButtonElement>("[type=submit]");
  const key = `write:${pack}`;
  if (!picksByPack.has(key)) picksByPack.set(key, {});
  const picks = rewrite ? { source: pack, ids: new Set([rewrite.id]) } : picksByPack.get(key)!;
  const ids = () => docs?.value() ?? (rewrite ? [rewrite.id] : undefined);
  const ready = () => {
    const chosen = ids();
    const reason = picker?.problem() || (chosen?.length === 0 ? "Choose at least one document" : "");
    submit.disabled = !picker || !!reason;
    submit.textContent = `Start writing (${chosen?.length ?? n})`;
    $("[data-reason]").textContent = reason;
  };
  const choice = loadChoice();
  const picker = mountPicker($("[data-writer]"), key, false, choice, () => ready());
  const docs = mountDocuments($("[data-docs]"), { picks, unknown: "Token estimate: not known.", onChange: () => ready() });
  docs.load(pack);
  $("h2").focus();  // the button that opened the form can be far below or gone
  choice.then(() => document.activeElement === box.querySelector("h2") && picker.focus());
  $("form").addEventListener("submit", (e) => {
    e.preventDefault();
    const selection = picker.value();
    if (!selection || submit.disabled || activeRun()) return;
    forgetPicks(key);
    picksByPack.delete(key);
    startWriting(pack, name, ids()?.length ?? n, { ...selection, docs: ids() });
  });
  $("[data-back]").addEventListener("click", back);
}

/** "Write documents (n)", or "Write remaining (n)" when some are written already. `written` unknown: the pack is asked. */
export function mountWrite(host: HTMLElement, pack: string, name: string, n: number, primary: boolean, written?: boolean): WriteForm {
  host.innerHTML = "<div></div>";  // a new element, so an earlier mount stops watching
  const box = host.firstElementChild as HTMLElement;
  let shown = "";
  let label = `${written ? "Write remaining" : "Write documents"} (${n})`;
  const idle = () => {
    box.innerHTML = n < 1 ? "" : `<div class="row write-row"><button type="button" data-write class="${primary ? "primary" : ""}">${label}</button>
      <span class="muted">You choose who writes them, and which ones, next.</span></div>`;
    box.querySelector("[data-write]")?.addEventListener("click", () => choose());
  };
  const choose = (rewrite?: Job["rewrite"], back?: () => void) => {
    if (activeRun()) return;
    mountChoice(box, { pack, name, n, rewrite }, () => {
      idle();
      if (back) back();
      else box.querySelector<HTMLElement>("[data-write]")?.focus();
    });
  };
  if (written === undefined && n > 0) {
    run<Doc[]>(["documents", pack]).then((docs) => {
      if (!docs.some((d) => d.status === "written")) return;
      label = `Write remaining (${n})`;
      const button = box.querySelector("[data-write]");
      if (button) button.textContent = label;
    }, () => {});  // the first label is right as well
  }
  watchRun(box, () => {
    const r = activeRun();
    const next = !r ? "idle" : samePack(r.pack, pack) ? "own" : "blocked";
    if (next === shown) return;  // keeps an open choice and the focus
    shown = next;
    if (next === "idle") idle();
    else if (next === "own" || n < 1) box.innerHTML = "";
    else {
      box.innerHTML = `<div class="row write-row"><button type="button" disabled>${label}</button>
        <span class="muted">ragpack is working on ${esc(r!.name)}. One run at a time.</span></div>`;
    }
  });
  return { rewrite: (id, title, back) => choose({ id, name: title }, back) };
}
