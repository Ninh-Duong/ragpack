import { open } from "@tauri-apps/plugin-dialog";
import { run } from "../sidecar";
import { announce, errorBox, esc, icon } from "../ui";
import { forgetPicks, loadChoice, mountPicker, Picker, SCAN_ONLY, Selection } from "../picker";
import { DocPicks, Documents, mountDocuments } from "../write-form";
import { activeRun, folderError, markSeen, mountRun, openRun, startScan, watchRun } from "../writing";

interface Profile { max_files: number; max_bytes: number; checks: string[]; budget_seconds: number }

/** What was filled in; it stays while the app runs, also when the screen is left. */
const filled: { folder: string; profile: string; docs: DocPicks } = { folder: "", profile: "standard", docs: {} };
let started = "";  // the choice of the last scan in a few words

const capital = (name: string) => name[0].toUpperCase() + name.slice(1);
const busyNote = () => `ragpack is working on ${activeRun()!.name}. One run at a time.`;

function profileCards(profiles: Record<string, Profile>): string {
  return Object.entries(profiles).map(([name, p]) => `<div class="radio-card">
    <input type="radio" name="profile" id="p-${name}" value="${name}" ${name === filled.profile ? "checked" : ""}>
    <label class="card" for="p-${name}"><strong>${esc(capital(name))}</strong>
      <div class="muted">Up to ${p.max_files.toLocaleString()} files, ${Math.round(p.max_bytes / 1024 ** 2)} MB</div>
      <div class="muted">Checks: ${esc(p.checks.join(", "))}</div>
      <div>${icon("clock")} Budget ${p.budget_seconds >= 60 ? `${p.budget_seconds / 60} min` : `${p.budget_seconds} s`}</div>
    </label></div>`).join("");
}

async function loadForm(body: HTMLElement): Promise<void> {
  body.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`;
  try {
    mountForm(body, await run<Record<string, Profile>>(["profiles"]));
  } catch (e) {
    const reason = e instanceof Error ? e.message : String(e);
    body.innerHTML = `${errorBox(`Could not load the scan profiles: ${reason}`)}<button type="button" data-retry>Try again</button>`;
    body.querySelector("[data-retry]")!.addEventListener("click", async () => {
      announce("Loading the scan profiles");
      await loadForm(body);
      if (document.activeElement === document.body) body.querySelector<HTMLElement>("#folder, [data-retry]")?.focus();
    });
  }
}

/** The progress or the result is on top; meanwhile the form is one line, so the screen has one main action. */
export async function renderScan(main: HTMLElement, preset?: string): Promise<void> {
  if (preset !== undefined) filled.folder = preset;
  let last = preset === undefined ? openRun() : activeRun();  // read before mountRun marks an ended run as seen
  main.innerHTML = `<div class="page-head"><h1>New scan</h1></div><div id="progress"></div>
    <div id="again" class="card row"></div><div id="body"></div>`;
  const body = main.querySelector<HTMLElement>("#body")!;
  const again = main.querySelector<HTMLElement>("#again")!;
  const progress = main.querySelector<HTMLElement>("#progress")!;
  mountRun(progress, "scan");
  watchRun(again, () => {
    const active = activeRun();
    last = active ?? last;
    again.hidden = !active && last?.state !== "finished";
    body.hidden = !again.hidden;
    if (!body.hidden && !body.innerHTML) loadForm(body);
    if (again.hidden) return;
    const text = last!.kind === "scan" ? started : active ? busyNote() : "";
    again.innerHTML = `<span class="ellipsis" title="${esc(text)}">${esc(text)}</span>
      ${active ? "" : `<button type="button">New scan</button>`}`;
    again.querySelector("button")?.addEventListener("click", async () => {
      again.hidden = true;
      last = undefined;
      progress.innerHTML = "";  // the old result, with its own main button; the pack is in Repositories
      body.hidden = false;
      await loadForm(body);
      body.querySelector<HTMLElement>("#folder, [data-retry]")?.focus();
    });
  });
}

function formHtml(profiles: Record<string, Profile>): string {
  return `<form id="form" class="stack">
      <div class="card"><fieldset><legend>Repository</legend><div class="field"><label for="folder">Repository folder</label>
        <div class="row folder-row"><input type="text" id="folder" class="mono" value="${esc(filled.folder)}" aria-describedby="folder-help folder-err" required>
        <button type="button" id="browse">${icon("folder")}Browse</button></div>
        <span class="help" id="folder-help">A local git repository. Nothing in it is changed.</span>
        <div id="folder-err"></div></div></fieldset></div>
      <div class="card"><fieldset><legend>Scan profile</legend><div class="radio-cards">${profileCards(profiles)}</div></fieldset></div>
      <div class="card"><div id="writer"></div><div class="docs" id="docs"></div></div>
      <div class="start-bar"><div><div id="summary"></div><div class="muted" id="start-note"></div></div>
        <button class="primary" id="start" type="submit" aria-describedby="start-note" disabled>${icon("scan")}Start scan</button></div>
    </form>`;
}

/** The choice of the form; without any ticked document the run is a scan only. */
function selectionOf(picker: Picker, docs: Documents): Selection | undefined {
  const chosen = picker.value();
  if (!chosen || chosen.writer.id === "none" || !docs.touched()) return chosen;
  const ids = docs.value()!;
  return ids.length ? { ...chosen, docs: ids } : { writer: SCAN_ONLY };
}

/** The folder field: `changed` gets every edit and whether the folder is complete. */
function listenToFolder(main: HTMLElement, changed: (settled: boolean) => void): void {
  const folder = main.querySelector<HTMLInputElement>("#folder")!;
  const update = (settled: boolean) => {
    filled.folder = folder.value.trim();
    changed(settled);
  };
  folder.addEventListener("input", () => update(false));
  folder.addEventListener("change", () => update(true));
  main.querySelector("#browse")!.addEventListener("click", async () => {
    const dir = await open({ directory: true, title: "Choose a repository folder" });
    if (typeof dir !== "string") return;
    folder.value = dir;
    update(true);
  });
}

/** The choice in a few words, for the bar and for the line that stands for the form during a run. */
function summaryOf(picker: Picker, docs: Documents): string {
  const name = filled.folder.split(/[\\/]/).filter(Boolean).pop();
  const noDocs = selectionOf(picker, docs)?.writer.id === "none" && picker.value()?.writer.id !== "none";
  const writer = noDocs ? "Scan only, because no document is selected" : picker.summary();
  return [name, capital(filled.profile), writer].filter(Boolean).join(" · ");
}

function mountForm(main: HTMLElement, profiles: Record<string, Profile>): void {
  if (!profiles[filled.profile]) filled.profile = "standard";
  main.innerHTML = formHtml(profiles);
  const $ = <T extends HTMLElement>(sel: string) => main.querySelector<T>(sel)!;
  const [form, folder, error, docsHost] = [$("#form"), $<HTMLInputElement>("#folder"), $("#folder-err"), $("#docs")];
  const ready = () => {
    const reason = activeRun() ? busyNote() : !filled.folder ? "Choose a repository folder" : picker.problem();
    $<HTMLButtonElement>("#start").disabled = !!reason;
    $("#start-note").textContent = reason;
    $("#summary").textContent = summaryOf(picker, docs);
    const writer = picker.value()?.writer.id;
    docsHost.hidden = !writer || writer === "none";
  };
  const picker = mountPicker($("#writer"), "scan", true, loadChoice(), () => ready());
  const docs = mountDocuments(docsHost, { picks: filled.docs, unknown: "Token estimate: known after the scan.",
    hint: "The scan can find more changed documents.", onChange: () => ready() });
  listenToFolder(main, (settled) => {
    if (settled) docs.load(filled.folder);
    ready();
  });
  form.addEventListener("change", (e) => {
    const target = e.target as HTMLInputElement;
    if (target.name !== "profile") return;
    filled.profile = target.value;
    ready();
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const selection = selectionOf(picker, docs);
    if (!selection || !filled.folder || activeRun()) return;
    error.innerHTML = "";
    started = summaryOf(picker, docs);
    forgetPicks("scan");
    filled.docs = {};  // this form keeps its own for a second try
    startScan(filled.folder, filled.profile, selection);
  });
  docs.load(filled.folder);
  watchRun(form, () => {
    ready();
    const r = openRun();
    if (!r || !folderError(r)) return;
    if (!picker.refused(r.error!)) {
      error.innerHTML = errorBox(r.error!);
      if (document.activeElement === document.body) folder.focus();
    }
    markSeen(r);
  });
}
