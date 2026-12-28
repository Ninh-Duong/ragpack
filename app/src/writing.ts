// The one scan or write run of the app.
// The run lives here and not in a screen: leaving a screen never stops it. Only Cancel does, or closing
// the app (Tauri ends its child processes on exit). Screens show it with mountRun and watchRun.
import { navigate } from "./main";
import { recheck, watchable } from "./health";
import { Selection, Writer } from "./picker";
import { logView, note, noteStep, RunLog, sentence, Step } from "./run-log";
import { run, stream, Stream } from "./sidecar";
import { mountLocation } from "./storage";
import { announce, errorBox, esc, icon, severityBadge } from "./ui";
import { mountWrite } from "./write-form";

// ---- The run ----

interface Doc { status: string; error?: string }
type Phase = "scan" | "write" | "index";
export interface WriteRun {
  kind: "scan" | "write"; name: string; writer: Writer; folder?: string; pack?: string;
  state: "running" | "cancelling" | "indexing" | "finished" | "cancelled" | "failed";
  percent: number; phase: Phase; started: number; ended: number; log: RunLog; working: Map<string, Step & { since: number }>;
  writing: boolean; docs: Map<string, Doc>; done: number; total: number;
  result?: any; error?: string; seen: boolean; stream?: Stream; giveUp?: (code: number) => void;
}

const PHASES: Record<Phase, string> = { scan: "Scan", write: "Write", index: "Index" };
const ORDER = Object.keys(PHASES);
const WAITING = ["sent", "correcting"];  // the steps in which a document waits for the model
const KILL_WAIT_MS = 5000;
const SAY_MS = 300;

let current: WriteRun | undefined;
const views = watchable();
const changed = views.changed;
/** Calls fn now and after every change of the run, for as long as el is in the page. */
export const watchRun = views.watch;

const cancelling = (r: WriteRun) => r.state === "cancelling";
const ended = (r: WriteRun) => ["finished", "cancelled", "failed"].includes(r.state);
const plural = (n: number) => `${n} document${n === 1 ? "" : "s"}`;
export const samePack = (a?: string, b?: string) => !!a && !!b && a.replace(/\\/g, "/").toLowerCase() === b.replace(/\\/g, "/").toLowerCase();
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

const unsaid: string[] = [];

/** Announces what happens at about the same time in one message, because a new message replaces the last one. */
function say(text: string): void {
  if (unsaid.push(text) > 1) return;
  window.setTimeout(() => announce(unsaid.splice(0).join(". ")), SAY_MS);
}

function onProgress(r: WriteRun, e: any): void {
  if (!ORDER.includes(e.stage)) return;
  if (ORDER.indexOf(e.stage) > ORDER.indexOf(r.phase)) r.phase = e.stage;
  noteStep(r.log, e);
  const key = `${e.stage}/${e.item}`;
  if (["ok", "reused", "written", "failed", "skipped"].includes(e.step)) r.working.delete(key);
  else if (sentence(e)) r.working.set(key, { ...e, since: r.working.get(key)?.step === e.step ? r.working.get(key)!.since : Date.now() });
  const before = r.percent;
  r.percent = Math.max(before, Math.min(Number(e.percent) || 0, 100));
  const quarter = Math.floor(r.percent / 25) * 25;
  // 100 is part of the sentence at the end of the run.
  if (quarter > before && quarter < 100) say(`${activity(r)}, ${quarter} percent`);
}

function onDocument(r: WriteRun, e: any): void {
  r.docs.delete(e.doc_id);  // keeps the list in order of completion
  r.docs.set(e.doc_id, { status: e.status, error: e.error });
  r.total = e.total ?? r.total;
  r.done = Math.max(r.done, e.done ?? 0);  // events of several documents overlap
  if (e.status === "running") return;
  r.working.delete(`write/${e.doc_id}`);
  noteStep(r.log, { stage: "write", item: e.doc_id, step: e.status });
  if (e.status === "failed") say(`${e.doc_id} failed`);  // skips come many at once; the end of the run counts them
}

function onLine(r: WriteRun, obj: any): void {
  if (obj.event === "progress") {
    onProgress(r, obj);
  } else if (obj.event === "document") {
    onDocument(r, obj);
  } else if (obj.stage === "write docs") {
    Object.assign(r, { writing: true, phase: "write", pack: obj.pack ?? r.pack, total: obj.total ?? 0 });
  } else if (obj.event || obj.stage) {
    return;  // the stages of a scan are part of its progress events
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
    Object.assign(r, { state: "indexing", phase: "index" });  // the stopped process did not get to it
    r.working.clear();
    note(r.log, "index", "Updating the search index");
    changed();
    await run(["index", r.pack]).catch((e) => (r.error = `The search index could not be updated: ${(e as Error).message}`));
  }
  Object.assign(r, { state, stream: undefined, ended: Date.now() });
  r.working.clear();
  note(r.log, r.phase, title(r), state === "failed");
  const percent = state === "finished" && r.percent === 100 ? ", 100 percent" : "";
  if (!folderError(r)) say(`${title(r)}${percent}. ${r.writing ? docsLine(r) : ""}`);  // that one is an alert
  changed();
  if (count(r, "skipped")) recheck();  // the agent stopped the run
}

/** One argument each, so that an empty value or one that starts with a dash stays a value. */
export function choiceArgs(sel: Selection): string[] {
  const agent = sel.writer.id === "claude-code"
    ? [["--agent-profile", sel.profile], ["--agent-model", sel.model], ["--effort", sel.effort], ["--light-model", sel.light]] : [];
  return ["--writer", sel.writer.id, ...agent.filter(([, value]) => value !== undefined).map(([name, value]) => `${name}=${value}`),
    ...(sel.docs?.length ? [`--docs=${sel.docs.join(",")}`] : [])];
}

async function start(r: WriteRun, args: string[]): Promise<void> {
  if (activeRun()) return;
  current = r;
  changed();
  try {
    r.stream = await stream([...args, "--progress"], (obj) => onLine(r, obj));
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
  return { state: "running", percent: 0, phase: "scan", started: Date.now(), ended: 0, log: [], working: new Map(),
    writing: false, docs: new Map(), done: 0, total: 0, seen: false, ...fields };
}

export function startScan(folder: string, profile: string, sel: Selection): void {
  const name = folder.split(/[\\/]/).filter(Boolean).pop() ?? folder;
  if (sel.docs && !sel.docs.length) sel = { writer: { id: "none", name: "Scan only", state: "ready" } };
  start(newRun({ kind: "scan", name, folder, writer: sel.writer }), ["scan", folder, "--profile", profile, ...choiceArgs(sel)]);
}

export function startWriting(pack: string, name: string, total: number, sel: Selection): void {
  if (sel.docs && !sel.docs.length) return;  // without a list the core would write its default selection
  start(newRun({ kind: "write", name, pack, total, writer: sel.writer, writing: true, phase: "write" }),
    ["generate", pack, ...choiceArgs(sel)]);
}

// A reloaded page forgets the run, so it must not leave the process behind.
window.addEventListener("pagehide", () => void current?.stream?.child.kill());

// ---- Views of the run ----

const activity = (r: WriteRun) => ({ scan: "Scanning", write: "Writing documents", index: "Updating the search index" })[r.phase];

export function title(r: WriteRun): string {
  if (!ended(r)) return activity(r);
  return `${r.kind === "write" || (r.writing && r.state !== "finished") ? "Writing" : "Scan"} ${r.state}`;
}

/** The run in a few words, for the sidebar and the page title. */
export function shortTitle(r: WriteRun): string {
  if (ended(r)) return title(r);
  return `${{ scan: "Scanning", write: "Writing", index: "Indexing" }[r.phase]} ${r.percent}%`;
}

export function clock(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  const two = (n: number) => String(n).padStart(2, "0");
  return `${s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}` : Math.floor(s / 60)}:${two(s % 60)}`;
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

/** The phases of this run with their state in words. */
function phaseRows(r: WriteRun): string {
  const phases = (r.kind === "write" ? ["write", "index"] : r.writer.id === "none" ? ["scan"] : ORDER) as Phase[];
  return phases.map((p) => {
    const place = ORDER.indexOf(p) - ORDER.indexOf(r.phase);
    const [ic, state] = place > 0 ? ["", "waiting"] : place === 0 ? ["clock", "in progress"]
      : p === "write" && r.state === "indexing" ? ["x", "stopped"] : ["check", "done"];
    return `<li class="${ic ? "" : "waiting"}">${icon(ic)}<span>${PHASES[p]} <span class="muted">${state}</span></span></li>`;
  }).join("");
}

function workingRows(r: WriteRun): string {
  const rows = [...r.working.values()].map((w) => `<li><span>${esc(sentence(w))}${WAITING.includes(w.step)
    ? ` <span class="num" data-since="${w.since}"></span>` : ""}</span></li>`);
  return rows.join("") || `<li class="muted">${r.state === "indexing" ? "Updating the search index, so finished documents can be found" : "Starting"}</li>`;
}

function activeShell(r: WriteRun): string {
  const writes = r.writer.id !== "none";
  return `<div class="run-head"><span class="run-percent num" data-percent></span>
      <div><h2 id="run-title" tabindex="-1"></h2><p class="muted">${esc(r.folder ?? r.name)}</p></div>
      <div class="run-cancel"><button type="button" data-cancel ${writes ? `aria-describedby="run-kept"` : ""}>Cancel</button>
        ${writes ? `<span class="muted" id="run-kept">Finished documents are kept.</span>` : ""}</div></div>
    <progress max="100" aria-labelledby="run-title"></progress>
    <p class="muted num">Elapsed <span data-since="${r.started}"></span><span data-docs></span></p>
    <ul class="stages run-phases" data-phases></ul>
    <h3>In progress</h3><ul class="stages" data-working></ul>
    <div data-problems></div>
    <p class="muted">${writes ? `${esc(r.writer.name)} writes the documents. A large one can take a few minutes. ` : ""}You can use
      other screens meanwhile; closing ragpack stops the run.</p><div data-log></div>`;
}

const drawn = new WeakMap<Element, string>();

/** Sets the content only when it changed, so that a selection or the focus in it survives. */
function put(el: Element, html: string): void {
  if (drawn.get(el) === html) return;
  drawn.set(el, html);
  el.innerHTML = html;
}

function tick(section: HTMLElement): void {
  section.querySelectorAll<HTMLElement>("[data-since]").forEach((el) => (el.textContent = clock(Date.now() - Number(el.dataset.since))));
}

function updateActive(r: WriteRun, section: HTMLElement): void {
  const $ = <T extends HTMLElement>(sel: string) => section.querySelector<T>(sel)!;
  put($("#run-title"), title(r));
  put($("[data-percent]"), `${r.percent}%`);
  $<HTMLProgressElement>("progress").value = r.percent;
  put($("[data-docs]"), r.writing ? ` · ${r.done} of ${plural(r.total)}` : "");
  put($("[data-phases]"), phaseRows(r));
  put($("[data-working]"), workingRows(r));
  put($("[data-problems]"), (r.error ? errorBox(r.error) : "") + docRows(r, ["failed", "skipped"]));
  const cancel = $("[data-cancel]");
  put(cancel, { running: "Cancel", cancelling: "Cancelling..." }[r.state as string] ?? "Finishing...");
  cancel.setAttribute("aria-disabled", String(r.state !== "running"));
  tick(section);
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

function tokensLine(r: WriteRun): string {
  const docs = (r.result?.documents ?? []) as { ok: boolean; tokens?: { input: number; output: number } | null }[];
  const known = docs.flatMap((d) => d.tokens ?? []);
  if (!known.length) return count(r, "written") ? "<p>Tokens used: Unknown</p>" : "";
  const sum = (key: "input" | "output") => known.reduce((n, t) => n + (t[key] ?? 0), 0).toLocaleString();
  const partly = docs.some((d) => d.ok && !d.tokens) ? "at least " : "";
  return `<p class="num">Tokens used: ${partly}${sum("input")} input, ${sum("output")} output</p>`;
}

function endedBody(r: WriteRun, where: "scan" | "pack"): string {
  const written = docRows(r, ["written"]);
  const docs = r.writing || r.docs.size
    ? `<p>${esc(r.writer.name)}: ${esc(docsLine(r))}</p>${tokensLine(r)}${docRows(r, ["failed", "skipped"])}
       ${written ? `<details><summary>Written documents</summary>${written}</details>` : ""}`
    : r.state === "cancelled" ? "<p>Partial output is marked incomplete.</p>"
      : remaining(r) ? `<p>${plural(remaining(r))} still to be written.</p>` : "";
  return `<h2 id="run-title" tabindex="-1">${title(r)}</h2><div class="card">${r.error ? errorBox(r.error) : ""}${docs}
    <p class="num">Duration ${clock(r.ended - r.started)}</p>
    ${r.kind === "scan" && r.state === "finished" ? scanFacts(r.result) : ""}
    ${where === "scan" && r.pack ? `<div class="stack"><div data-location></div>
      <div class="row"><button type="button" class="primary" data-open>Open pack</button></div></div>
      <div data-more></div>` : ""}<div data-log></div></div>`;
}

/** A scan that failed before any work is explained under the folder field of New scan, not in the panel. */
export const folderError = (r: WriteRun) => r.state === "failed" && r.kind === "scan" && !r.pack && !r.percent && r.log.length < 2;

type LogView = ReturnType<typeof logView>;

function buildActive(r: WriteRun, host: HTMLElement, log: LogView): void {
  host.innerHTML = `<section aria-labelledby="run-title">${activeShell(r)}</section>`;
  const section = host.firstElementChild as HTMLElement;
  section.querySelector("[data-log]")!.append(log.el);
  section.querySelector("[data-cancel]")!.addEventListener("click", cancelRun);
  const timer = window.setInterval(() => (section.isConnected ? tick(section) : window.clearInterval(timer)), 1000);
}

function buildEnded(r: WriteRun, host: HTMLElement, where: "scan" | "pack", log: LogView): void {
  const hadFocus = host.contains(document.activeElement);
  log.el.open = false;
  host.innerHTML = `<section aria-labelledby="run-title">${endedBody(r, where)}</section>`;
  host.querySelector("[data-log]")!.append(log.el);
  if (hadFocus) host.querySelector<HTMLElement>("#run-title")!.focus();
  host.querySelector("[data-open]")?.addEventListener("click", () => navigate("pack", r.pack));
  const location = host.querySelector<HTMLElement>("[data-location]");
  if (location) mountLocation(location, r.pack!, { copy: false });
  const more = host.querySelector<HTMLElement>("[data-more]");
  if (more) mountWrite(more, r.pack!, r.name, remaining(r), false);
}

/** Shows the run: progress with Cancel, then its result. On a pack screen only the run of that pack. */
export function mountRun(host: HTMLElement, where: "scan" | "pack", pack?: string): void {
  let shown: WriteRun | undefined;
  let done = false;
  let log: LogView;
  watchRun(host, () => {
    const r = current;
    if (!r || (where === "pack" && !samePack(r.pack, pack)) || (r !== shown && r !== openRun()) || folderError(r)) {
      host.innerHTML = "";
      shown = undefined;
      return;
    }
    const isNew = r !== shown;
    if (isNew) {
      shown = r;
      done = false;
      log = logView(r.log);
      if (!ended(r)) buildActive(r, host, log);
    }
    if (done) return;
    if (ended(r)) {
      done = true;
      buildEnded(r, host, where, log);
      markSeen(r);
      return;
    }
    updateActive(r, host.firstElementChild as HTMLElement);
    log.sync();
    if (isNew) host.querySelector<HTMLElement>("#run-title")!.focus();  // the button that started it is gone; after navigation the h1 takes over
  });
}
