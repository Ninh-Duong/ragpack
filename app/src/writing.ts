// Who writes the documents, and the one scan or write run of the app.
// The run lives here and not in a screen: leaving a screen never stops it. Only Cancel does, or closing
// the app (Tauri ends its child processes on exit). Screens show it with mountRun and watchRun.
import { navigate } from "./main";
import { run, stream, Stream } from "./sidecar";
import { mountLocation } from "./storage";
import { announce, errorBox, esc, icon, severityBadge, statusBadge } from "./ui";

// ---- Writers ----

export interface Writer { id: string; name: string; state: string; hint?: string }
interface WriterSettings { writer?: string; provider?: string; model?: string; ollama_url?: string }
export interface Choice { writers: Writer[]; settings: WriterSettings; error?: string }

const SCAN_ONLY: Writer = { id: "none", name: "Scan only", state: "ready" };

/** Writer states and the saved choice; without them only a scan is possible. */
export async function loadChoice(): Promise<Choice> {
  try {
    const [writers, settings] = await Promise.all([run<Writer[]>(["writers"]), run<WriterSettings>(["settings"])]);
    return { writers, settings };
  } catch (e) {
    return { writers: [SCAN_ONLY], settings: {}, error: `Could not check the writers: ${(e as Error).message}` };
  }
}

/** The writer chosen last time, when it can be used now. */
function savedWriter(c: Choice): Writer | undefined {
  return c.writers.find((w) => w.id === c.settings.writer && w.state === "ready");
}

/** Ollama on this computer; its cloud models (names ending in "cloud") still run on ollama.com. */
function staysLocal(s: WriterSettings): boolean {
  try {
    const host = new URL(s.ollama_url ?? "").hostname;
    return /^(localhost|127(\.\d+){3}|\[::1\])$/.test(host) && !/[:-]cloud$/.test(s.model ?? "");
  } catch {
    return false;
  }
}

function privacyNote(w: Writer, s: WriterSettings): string {
  if (w.id === "none") return "No code leaves this computer.";
  if (w.id === "claude-code") return "Redacted code is sent to the provider of Claude Code (normally Anthropic) and uses your plan.";
  if (w.id !== "own-model") return `Redacted code is sent to the provider of ${w.name} and uses your plan or key.`;
  if (s.provider === "claude") return "Redacted code is sent to Anthropic and is charged to your API key.";
  return staysLocal(s) ? "Redacted code goes to Ollama on this computer and does not leave it."
    : `Redacted code is sent to the provider behind Ollama at ${s.ollama_url ?? "the URL in Settings"} and uses your account there.`;
}

function about(w: Writer, s: WriterSettings): string {
  if (w.id === "none") return "Write no documents now. You can do it later from the pack.";
  if (w.id === "claude-code") return "The Claude Code installed on this computer writes every document.";
  if (w.id !== "own-model") return "";
  if (w.state !== "ready") return "Claude API or Ollama, as set in Settings.";
  return `${s.provider === "claude" ? "Claude API" : "Ollama"}, ${s.model || "default model"}.`;
}

function writerCard(w: Writer, s: WriterSettings, checked: boolean): string {
  const ready = w.state === "ready";
  return `<div class="radio-card">
    <input type="radio" name="writer" id="w-${esc(w.id)}" value="${esc(w.id)}" ${checked ? "checked" : ""} ${ready ? "" : "disabled"}>
    <label class="card" for="w-${esc(w.id)}"><strong>${esc(w.id === "none" ? SCAN_ONLY.name : w.name)}</strong>
      ${w.id === "claude-code" ? `<div><span class="tag">Recommended</span></div>` : ""}
      <div class="muted">${esc(about(w, s))}</div>
      ${w.id === "none" ? "" : `<div>${statusBadge(w.state)}</div>`}
      ${ready || !w.hint ? "" : `<div>${esc(w.hint)}</div>`}</label></div>`;
}

export interface Picker { value: () => Writer | undefined; focus: () => void }

/** Radio cards for the writers. `scanOnly` adds and preselects "Scan only" unless a saved writer is ready. */
export function mountPicker(host: HTMLElement, scanOnly: boolean, choice: Promise<Choice>, onChange: () => void): Picker {
  host.innerHTML = `<fieldset><legend>Who writes the documents?</legend>
    <div class="radio-cards" data-cards><p class="muted">Checking which writers are ready...</p></div>
    <div class="row picker-foot"><span class="muted" data-note></span><span class="spacer"></span>
      <button type="button" data-check>Check again</button></div></fieldset>`;
  const cards = host.querySelector<HTMLElement>("[data-cards]")!;
  const check = host.querySelector<HTMLButtonElement>("[data-check]")!;
  let loaded: Choice | undefined;
  let picked: string | undefined;  // what the user selected here; it outlives "Check again"
  const value = () => {
    const id = cards.querySelector<HTMLInputElement>("input:checked")?.value;
    return loaded?.writers.find((w) => w.id === id);
  };
  const note = (): string => {
    const w = value();
    const last = loaded!.writers.find((x) => x.id === loaded!.settings.writer);
    const missed = last && last.state !== "ready" && !picked ? `${last.name} was used last time but is not ready. ` : "";
    return missed + (w ? privacyNote(w, loaded!.settings) : "Choose a writer to continue.");
  };
  const changed = () => {
    host.querySelector<HTMLElement>("[data-note]")!.textContent = note();
    onChange();
  };
  const load = async (next: Promise<Choice>) => {
    check.setAttribute("aria-disabled", "true");
    loaded = await next;
    const shown = loaded.writers.filter((w) => scanOnly || w.id !== "none");
    const usable = shown.filter((w) => w.state === "ready");
    const pick = usable.find((w) => w.id === picked) ?? usable.find((w) => w.id === loaded!.settings.writer)
      ?? usable.find((w) => w.id === "none");
    cards.innerHTML = (loaded.error ? errorBox(loaded.error) : "")
      + shown.map((w) => writerCard(w, loaded!.settings, w === pick)).join("");
    check.removeAttribute("aria-disabled");
    changed();
  };
  cards.addEventListener("change", () => {
    picked = value()?.id;
    changed();
    announce(note());
  });
  check.addEventListener("click", async () => {
    if (check.getAttribute("aria-disabled")) return;
    announce("Checking the writers");
    await load(loadChoice());
    announce(loaded!.error ?? loaded!.writers.filter((w) => w.id !== "none").map((w) => `${w.name}: ${w.state.replace("-", " ")}`).join(", "));
  });
  load(choice);
  return { value, focus: () => (cards.querySelector<HTMLElement>("input:checked, input:enabled") ?? check).focus() };
}

// ---- The run ----

interface Doc { status: string; error?: string }
export interface WriteRun {
  kind: "scan" | "write"; name: string; writer: Writer; folder?: string; pack?: string;
  state: "running" | "cancelling" | "indexing" | "finished" | "cancelled" | "failed";
  stages: { stage: string; status: string; elapsed: number }[];
  writing: boolean; docs: Map<string, Doc>; done: number; total: number;
  result?: any; error?: string; seen: boolean; stream?: Stream; giveUp?: (code: number) => void;
}

const STAGES: Record<string, string> = { list: "List files", security: "Security checks", redact: "Redact secrets",
  codemap: "Code map", index: "Search index", done: "Done" };
const KILL_WAIT_MS = 5000;

let current: WriteRun | undefined;
const watchers = new Set<{ el: HTMLElement; fn: () => void }>();

/** Calls fn now and after every change of the run, for as long as el is in the page. */
export function watchRun(el: HTMLElement, fn: () => void): void {
  watchers.add({ el, fn });
  fn();
}

function changed(): void {
  for (const w of watchers) {
    if (w.el.isConnected) w.fn();
    else watchers.delete(w);
  }
}

const cancelling = (r: WriteRun) => r.state === "cancelling";
const ended = (r: WriteRun) => ["finished", "cancelled", "failed"].includes(r.state);
const plural = (n: number) => `${n} document${n === 1 ? "" : "s"}`;
const samePack = (a?: string, b?: string) => !!a && !!b && a.replace(/\\/g, "/").toLowerCase() === b.replace(/\\/g, "/").toLowerCase();
const count = (r: WriteRun, status: string) => [...r.docs.values()].filter((d) => d.status === status).length;

/** The run in progress, or one that ended while no screen showed it. */
export function openRun(): WriteRun | undefined {
  return current && (!ended(current) || !current.seen) ? current : undefined;
}

export function activeRun(pack?: string): WriteRun | undefined {
  return current && !ended(current) && (pack === undefined || samePack(current.pack, pack)) ? current : undefined;
}

export function markSeen(r: WriteRun): void {
  if (r.seen) return;
  r.seen = true;
  queueMicrotask(changed);
}

function onDocument(r: WriteRun, e: any): void {
  r.docs.delete(e.doc_id);  // keeps the list in order of completion
  r.docs.set(e.doc_id, { status: e.status, error: e.error });
  r.total = e.total ?? r.total;
  r.done = Math.max(r.done, e.done ?? 0);  // events of several documents overlap
  // Starts and skips are not announced: up to three documents run at a time, and a stop skips many at once.
  if (e.status === "written" || e.status === "failed") announce(`${e.doc_id} ${e.status}, ${r.done} of ${r.total} done`);
}

function onLine(r: WriteRun, obj: any): void {
  if (obj.stage === "write docs") {
    Object.assign(r, { writing: true, pack: obj.pack ?? r.pack, total: obj.total ?? 0 });
    announce(`Writing ${plural(r.total)}`);
  } else if (obj.stage) {
    r.stages.push(obj);
    announce(`${STAGES[obj.stage] ?? obj.stage}: ${obj.status}`);
  } else if (obj.event) {
    if (obj.event === "document") onDocument(r, obj);
  } else if (obj.error) {
    r.error = obj.error;
  } else {
    r.result = obj;
  }
  changed();
}

/** The final result counts for documents whose last event is missing. */
function reconcile(r: WriteRun): void {
  for (const d of r.result?.documents ?? []) {
    const seen = r.docs.get(d.doc_id);
    if (d.ok) r.docs.set(d.doc_id, { status: "written" });
    else if (!seen || !["failed", "skipped"].includes(seen.status)) {
      r.docs.set(d.doc_id, { status: d.status ?? "failed", error: d.error ?? (d.citation_errors ?? []).join(", ") });
    }
  }
  for (const [id, d] of r.docs) if (d.status === "running") r.docs.delete(id);
  r.total = Math.max(r.total, r.docs.size);
  r.pack ??= r.result?.pack;
}

async function finish(r: WriteRun, code: number): Promise<void> {
  const state = r.result && (code === 0 || r.state === "cancelling") ? "finished" : r.state === "cancelling" ? "cancelled" : "failed";
  reconcile(r);
  if (state === "failed") {
    r.error ??= r.kind === "scan" && !r.writing ? "The scan failed. Check that the folder is a git repository."
      : "Writing stopped unexpectedly.";
  }
  if (r.pack && r.writing && (state === "cancelled" || (state === "failed" && count(r, "written")))) {
    r.state = "indexing";  // the stopped process did not get to it
    changed();
    await run(["index", r.pack]).catch((e) => (r.error = `The search index could not be updated: ${(e as Error).message}`));
  }
  r.state = state;
  r.stream = undefined;
  if (!folderError(r)) announce(`${title(r)}. ${r.writing ? docsLine(r) : ""}`);  // that one is an alert
  changed();
}

async function start(r: WriteRun, args: string[]): Promise<void> {
  if (activeRun()) return;
  current = r;
  changed();
  // Only the memory of the choice depends on this; the run itself gets the writer as an argument.
  await run(["settings", "set", "writer", r.writer.id]).catch(() => {});
  if (cancelling(r)) return finish(r, 1);
  try {
    r.stream = await stream([...args, "--writer", r.writer.id, "--progress"], (obj) => onLine(r, obj));
  } catch (e) {
    r.error = e instanceof Error ? e.message : String(e);
    return finish(r, 1);
  }
  const gone = new Promise<number>((resolve) => (r.giveUp = resolve));
  if (cancelling(r)) kill(r);  // cancelled while it was starting
  await finish(r, await Promise.race([r.stream.done, gone]));
}

async function kill(r: WriteRun): Promise<void> {
  try {
    await r.stream?.child.kill();
    // A leftover child process can hold the output open and delay the close event.
    window.setTimeout(() => r.giveUp?.(1), KILL_WAIT_MS);
  } catch (e) {
    if (r.state !== "cancelling") return;  // it had already ended
    r.state = "running";
    r.error = `Could not cancel: ${e instanceof Error ? e.message : String(e)}`;
    changed();
  }
}

async function cancelRun(): Promise<void> {
  if (current?.state !== "running") return;
  current.state = "cancelling";
  current.error = undefined;
  changed();
  if (current.stream) await kill(current);
}

function newRun(fields: Pick<WriteRun, "kind" | "name" | "writer"> & Partial<WriteRun>): WriteRun {
  return { state: "running", stages: [], writing: false, docs: new Map(), done: 0, total: 0, seen: false, ...fields };
}

export function startScan(folder: string, profile: string, writer: Writer): void {
  const name = folder.split(/[\\/]/).filter(Boolean).pop() ?? folder;
  start(newRun({ kind: "scan", name, folder, writer }), ["scan", folder, "--profile", profile]);
}

function startWriting(pack: string, name: string, total: number, writer: Writer): void {
  start(newRun({ kind: "write", name, pack, total, writer, writing: true }), ["generate", pack]);
}

// A reloaded page forgets the run, so it must not leave the process behind.
window.addEventListener("pagehide", () => void current?.stream?.child.kill());

// ---- Views of the run ----

export function title(r: WriteRun): string {
  if (r.state === "finished") return r.kind === "scan" ? "Scan finished" : "Writing finished";
  if (r.state === "cancelled") return r.writing ? "Writing cancelled" : "Scan cancelled";
  if (r.state === "failed") return r.writing ? "Writing failed" : "Scan failed";
  return r.writing ? `Writing documents ${r.done} of ${r.total}` : "Scanning";
}

function docsLine(r: WriteRun): string {
  const rest = ["failed", "skipped"].map((s) => [count(r, s), s]).filter(([n]) => n).map(([n, s]) => `, ${n} ${s}`).join("");
  return `${count(r, "written")} of ${plural(r.total)} written${rest}.${r.state === "cancelled" ? " Finished documents are kept." : ""}`;
}

/** One row per written or failed document; skipped ones share a row per reason. */
function docRows(r: WriteRun, statuses: string[]): string {
  const rows: string[] = [];
  const skipped = new Map<string, string[]>();
  for (const [id, d] of r.docs) {
    if (!statuses.includes(d.status)) continue;
    if (d.status === "skipped") skipped.set(d.error ?? "", [...(skipped.get(d.error ?? "") ?? []), id]);
    else rows.push(`<li>${icon(d.status === "written" ? "check" : "alert")}<span><span class="mono">${esc(id)}</span>
      <span class="muted">${esc(d.status)}</span>${d.error ? `: ${esc(d.error)}` : ""}</span></li>`);
  }
  for (const [reason, ids] of skipped) {
    rows.push(`<li>${icon("x")}<span>${ids.length} skipped${reason ? `: ${esc(reason)}` : ""}
      <span class="muted mono">${esc(ids.join(", "))}</span></span></li>`);
  }
  return rows.length ? `<ul class="stages">${rows.join("")}</ul>` : "";
}

function activeBody(r: WriteRun): string {
  const stages = r.stages.map((s) => `<li>${icon(s.status === "skipped" ? "x" : "check")}
    ${esc(STAGES[s.stage] ?? s.stage)} <span class="muted num">${esc(s.elapsed)}s</span></li>`).join("");
  const running = [...r.docs].filter(([, d]) => d.status === "running").map(([id]) => id);
  const writing = `<progress max="${Math.max(r.total, 1)}" value="${r.done}" aria-label="Documents done"></progress>
    <p>In progress: <span class="mono">${esc(running.join(", ") || "starting")}</span></p>
    <p class="muted">${esc(r.writer.name)} writes them. A large document can take a few minutes. You can use other screens
      meanwhile; closing ragpack stops the run.</p>${docRows(r, ["written", "failed", "skipped"])}`;
  return `<p class="muted">${esc(r.folder ?? r.name)}</p>${r.error ? errorBox(r.error) : ""}
    ${r.state === "indexing" ? `<p>Updating the search index, so finished documents can be found...</p>` : ""}
    ${stages ? `<ul class="stages">${stages}</ul>` : ""}${r.writing ? writing : ""}`;
}

function scanFacts(s: any): string {
  const sev = Object.entries(s.findings as Record<string, number>).filter(([, n]) => n > 0)
    .map(([k, n]) => `${severityBadge(k)} ${n}`).join(" ") || "No findings";
  return `<p>${s.files} files scanned (${s.skipped_paths} skipped) in ${s.budget.used}s of ${s.budget.seconds}s.</p>
    <p>Findings: ${sev}</p>
    <p>Checks skipped: ${esc(s.skipped_checks.map((c: any) => `${c.check} (${c.reason})`).join(", ") || "none")}</p>`;
}

function remaining(r: WriteRun): number {
  return r.kind === "scan" && r.state === "finished" ? r.result.pending?.length ?? 0 : r.total - count(r, "written");
}

function endedBody(r: WriteRun, where: "scan" | "pack"): string {
  const written = docRows(r, ["written"]);
  const docs = r.writing || r.docs.size
    ? `<p>${esc(r.writer.name)}: ${esc(docsLine(r))}</p>${docRows(r, ["failed", "skipped"])}
       ${written ? `<details><summary>Written documents</summary>${written}</details>` : ""}`
    : r.state === "cancelled" ? "<p>Partial output is marked incomplete.</p>"
      : remaining(r) ? `<p>${plural(remaining(r))} still to be written.</p>` : "";
  return `<div class="card">${r.error ? errorBox(r.error) : ""}
    ${r.kind === "scan" && r.state === "finished" ? scanFacts(r.result) : ""}${docs}
    ${where === "scan" && r.pack ? `<div class="stack"><div data-location></div>
      <div class="row"><button type="button" class="primary" data-open>Open pack</button></div></div>
      <div data-more></div>` : ""}</div>`;
}

/** A failed scan without a pack is explained under the folder field of New scan, not in the panel. */
export const folderError = (r: WriteRun) => r.state === "failed" && r.kind === "scan" && !r.pack;

/** Shows the run: progress with Cancel, then its result. On a pack screen only the run of that pack. */
export function mountRun(host: HTMLElement, where: "scan" | "pack", pack?: string): void {
  let shown: WriteRun | undefined;
  let done = false;
  const build = (r: WriteRun) => {
    shown = r;
    done = false;
    host.innerHTML = `<section aria-labelledby="run-title"><div class="header"><h2 id="run-title" tabindex="-1"></h2>
      <button type="button" data-cancel>Cancel</button></div><div data-body></div></section>`;
    host.querySelector("[data-cancel]")!.addEventListener("click", cancelRun);
  };
  watchRun(host, () => {
    const r = current;
    if (!r || (where === "pack" && !samePack(r.pack, pack)) || (r !== shown && r !== openRun()) || folderError(r)) {
      host.innerHTML = "";
      shown = undefined;
      return;
    }
    const isNew = r !== shown;
    if (isNew) build(r);
    if (done) return;
    const heading = host.querySelector<HTMLElement>("#run-title")!;
    const cancel = host.querySelector<HTMLButtonElement>("[data-cancel]")!;
    const body = host.querySelector<HTMLElement>("[data-body]")!;
    heading.textContent = title(r);
    if (!ended(r)) {
      body.innerHTML = activeBody(r);
      cancel.textContent = { running: "Cancel", cancelling: "Cancelling..." }[r.state as string] ?? "Finishing...";
      cancel.setAttribute("aria-disabled", String(r.state !== "running"));
      if (isNew) heading.focus();  // the button that started it is gone; after navigation the h1 takes over
      return;
    }
    done = true;
    const hadFocus = document.activeElement === cancel;
    cancel.remove();
    if (hadFocus) heading.focus();
    body.innerHTML = endedBody(r, where);
    body.querySelector("[data-open]")?.addEventListener("click", () => navigate("pack", r.pack));
    const location = body.querySelector<HTMLElement>("[data-location]");
    if (location) mountLocation(location, r.pack!, { copy: false });
    const more = body.querySelector<HTMLElement>("[data-more]");
    if (more) mountWrite(more, r.pack!, r.name, remaining(r), false);
    markSeen(r);
  });
}

/** "Write documents (n)": starts at once with the saved writer when it is ready, else asks who writes. */
export function mountWrite(host: HTMLElement, pack: string, name: string, n: number, primary: boolean): void {
  host.innerHTML = "<div></div>";  // a new element, so an earlier mount stops watching
  const box = host.firstElementChild as HTMLElement;
  if (n < 1) return;
  let choice = loadChoice();
  let shown = "";
  const button = `<button type="button" data-write class="${primary ? "primary" : ""}">Write documents (${n})</button>`;

  const choose = () => {
    box.innerHTML = `<form class="card"><div></div><div class="row"><button class="primary" type="submit" disabled>Start writing (${n})</button>
      <button type="button" data-back>Back</button></div></form>`;
    const submit = box.querySelector<HTMLButtonElement>("[type=submit]")!;
    const picker = mountPicker(box.querySelector<HTMLElement>("form > div")!, false, choice, () => (submit.disabled = !picker?.value()));
    choice.then(() => picker.focus());
    box.querySelector("form")!.addEventListener("submit", (e) => {
      e.preventDefault();
      const writer = picker.value();
      if (writer) startWriting(pack, name, n, writer);
    });
    box.querySelector("[data-back]")!.addEventListener("click", () => {
      choice = loadChoice();  // "Check again" may have changed it
      idle();
      box.querySelector<HTMLElement>("[data-write]")!.focus();
    });
  };

  const idle = () => {
    box.innerHTML = `<div class="row write-row">${button}<span class="muted" data-who></span></div>`;
    const write = box.querySelector<HTMLButtonElement>("[data-write]")!;
    const usable = (c: Choice) => { const w = savedWriter(c); return w?.id === "none" ? undefined : w; };
    write.addEventListener("click", async () => {
      const writer = usable(await choice);
      if (!write.isConnected || activeRun()) return;
      if (writer) startWriting(pack, name, n, writer);
      else choose();
    });
    choice.then((c) => {
      const writer = usable(c);
      const who = box.querySelector<HTMLElement>("[data-who]");
      if (!who) return;
      who.textContent = writer ? `${writer.name} writes them. ${privacyNote(writer, c.settings)}` : "You choose who writes them next.";
      if (!writer) return;
      who.insertAdjacentHTML("afterend", `<button type="button">Change writer</button>`);
      who.nextElementSibling!.addEventListener("click", choose);
    });
  };

  watchRun(box, () => {
    const r = activeRun();
    const next = !r ? "idle" : samePack(r.pack, pack) ? "own" : "blocked";
    if (next === shown) return;  // keeps an open choice and the focus
    shown = next;
    if (next === "idle") idle();
    else if (next === "own") box.innerHTML = "";
    else {
      box.innerHTML = `<div class="row write-row"><button type="button" disabled>Write documents (${n})</button>
        <span class="muted">ragpack is working on ${esc(r!.name)}. One run at a time.</span></div>`;
    }
  });
}
