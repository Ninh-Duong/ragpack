import { open } from "@tauri-apps/plugin-dialog";
import { run } from "../sidecar";
import { announce, errorBox, esc, icon } from "../ui";
import { activeRun, folderError, loadChoice, markSeen, mountPicker, mountRun, openRun, startScan, watchRun } from "../writing";

interface Profile { max_files: number; max_bytes: number; checks: string[]; budget_seconds: number }

function profileCards(profiles: Record<string, Profile>): string {
  return Object.entries(profiles).map(([name, p]) => `<div class="radio-card">
    <input type="radio" name="profile" id="p-${name}" value="${name}" ${name === "standard" ? "checked" : ""}>
    <label class="card" for="p-${name}"><strong>${esc(name[0].toUpperCase() + name.slice(1))}</strong>
      <div class="muted">Up to ${p.max_files.toLocaleString()} files, ${Math.round(p.max_bytes / 1024 ** 2)} MB</div>
      <div class="muted">Checks: ${esc(p.checks.join(", "))}</div>
      <div>${icon("clock")} Budget ${p.budget_seconds >= 60 ? `${p.budget_seconds / 60} min` : `${p.budget_seconds} s`}</div>
    </label></div>`).join("");
}

export async function renderScan(main: HTMLElement, preset?: string): Promise<void> {
  const preselected = preset ?? openRun()?.folder ?? "";  // read before mountRun marks an ended run as seen
  main.innerHTML = `<div class="page-head"><h1>New scan</h1></div><div id="body"></div><div id="progress"></div>`;
  const body = main.querySelector<HTMLElement>("#body")!;
  mountRun(main.querySelector<HTMLElement>("#progress")!, "scan");
  const load = async (): Promise<boolean> => {
    body.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`;
    try {
      const profiles = await run<Record<string, Profile>>(["profiles"]);
      mountForm(body, profiles, preselected);
      return true;
    } catch (e) {
      const reason = e instanceof Error ? e.message : String(e);
      body.innerHTML = `${errorBox(`Could not load the scan profiles: ${reason}`)}<button type="button" data-retry>Try again</button>`;
      body.querySelector("[data-retry]")!.addEventListener("click", async () => {
        announce("Loading the scan profiles");
        const ok = await load();
        if (document.activeElement === document.body) body.querySelector<HTMLElement>(ok ? "#folder" : "[data-retry]")?.focus();
      });
      return false;
    }
  };
  await load();
}

function mountForm(main: HTMLElement, profiles: Record<string, Profile>, preselected: string): void {
  const choice = loadChoice();
  main.innerHTML = `<form id="form" class="card">
      <div class="field"><label for="folder">Repository folder</label>
        <div class="row"><input type="text" id="folder" class="mono" style="flex:1" value="${esc(preselected)}" aria-describedby="folder-help folder-err" required>
        <button type="button" id="browse">${icon("folder")}Browse</button></div>
        <span class="help" id="folder-help">A local git repository. Nothing in it is changed.</span>
        <div id="folder-err"></div></div>
      <fieldset><legend>Scan profile</legend><div class="radio-cards">${profileCards(profiles)}</div></fieldset>
      <div id="writer"></div>
      <div class="row"><button class="primary" id="start" type="submit" aria-describedby="start-note" disabled>${icon("scan")}Start scan</button>
        <span class="muted" id="start-note"></span></div>
    </form>`;
  const $ = <T extends HTMLElement>(sel: string) => main.querySelector<T>(sel)!;
  const form = $("#form");
  const folder = $<HTMLInputElement>("#folder");
  const start = $<HTMLButtonElement>("#start");
  const note = $("#start-note");
  const error = $("#folder-err");
  $("#browse").addEventListener("click", async () => {
    const dir = await open({ directory: true, title: "Choose a repository folder" });
    if (typeof dir === "string") folder.value = dir;
  });
  const ready = () => {
    const active = activeRun();
    start.disabled = !!active || !picker?.value();
    note.textContent = active ? `ragpack is working on ${active.name}. One run at a time.` : "";
  };
  const picker = mountPicker($("#writer"), true, choice, () => ready());
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const writer = picker.value();
    if (!writer || activeRun()) return;
    error.innerHTML = "";
    startScan(folder.value.trim(), main.querySelector<HTMLInputElement>("input[name=profile]:checked")!.value, writer);
  });
  watchRun(form, () => {
    ready();
    const r = openRun();
    if (!r || !folderError(r)) return;
    error.innerHTML = errorBox(r.error!);
    if (document.activeElement === document.body) folder.focus();
    markSeen(r);
  });
}
