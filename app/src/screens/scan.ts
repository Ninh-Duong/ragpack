import { open } from "@tauri-apps/plugin-dialog";
import { navigate, setCleanup } from "../main";
import { run, stream, Stream } from "../sidecar";
import { announce, errorBox, esc, icon, severityBadge } from "../ui";

interface Profile { max_files: number; max_bytes: number; checks: string[]; budget_seconds: number }
const STAGES: Record<string, string> = { list: "List files", security: "Security checks", redact: "Redact secrets", codemap: "Code map",
  index: "Search index", done: "Done", "write docs": "Write documents with your model" };

function profileCards(profiles: Record<string, Profile>): string {
  return Object.entries(profiles).map(([name, p]) => `<div class="radio-card">
    <input type="radio" name="profile" id="p-${name}" value="${name}" ${name === "standard" ? "checked" : ""}>
    <label class="card" for="p-${name}"><strong>${esc(name[0].toUpperCase() + name.slice(1))}</strong>
      <div class="muted">Up to ${p.max_files.toLocaleString()} files, ${Math.round(p.max_bytes / 1024 ** 2)} MB</div>
      <div class="muted">Checks: ${esc(p.checks.join(", "))}</div>
      <div>${icon("clock")} Budget ${p.budget_seconds >= 60 ? `${p.budget_seconds / 60} min` : `${p.budget_seconds} s`}</div>
    </label></div>`).join("");
}

function docsResult(docs?: { doc_id: string; ok: boolean; error?: string; citation_errors?: string[] }[]): string {
  if (!docs?.length) return "";
  const failed = docs.filter((d) => !d.ok);
  return `<p>Documents written by your model: ${docs.length - failed.length} of ${docs.length}.</p>` + (failed.length
    ? `<ul>${failed.map((d) => `<li>${icon("x")} ${esc(d.doc_id)}: ${esc(d.error ?? (d.citation_errors ?? []).join(", "))}</li>`).join("")}</ul>`
    : "");
}

function summaryCard(s: any): string {
  const sev = Object.entries(s.findings as Record<string, number>).filter(([, n]) => n > 0)
    .map(([k, n]) => `${severityBadge(k)} ${n}`).join(" ") || "No findings";
  return `<div class="card"><h2>Scan finished</h2>
    <p>${s.files} files scanned (${s.skipped_paths} skipped) in ${s.budget.used}s of ${s.budget.seconds}s.</p>
    <p>Findings: ${sev}</p>
    <p>Checks skipped: ${esc(s.skipped_checks.map((c: any) => `${c.check} (${c.reason})`).join(", ") || "none")}</p>
    ${docsResult(s.documents)}
    <p>Documents waiting for a model or agent: ${s.pending.length}.${s.pending.length ? ` Connect an agent on the Agents screen and ask it to
       write the pending documents, or configure your own model in Settings.` : ""}</p>
    <div class="row"><button class="primary" id="open-pack">Open pack</button><button id="agents">Agents</button></div></div>`;
}

export async function renderScan(main: HTMLElement, preset?: string): Promise<void> {
  const profiles = await run<Record<string, Profile>>(["profiles"]);
  main.innerHTML = `<h1>New scan</h1>
    <form id="form" class="card">
      <div class="field"><label for="folder">Repository folder</label>
        <div class="row"><input type="text" id="folder" class="mono" style="flex:1" value="${esc(preset ?? "")}" aria-describedby="folder-help folder-err" required>
        <button type="button" id="browse">${icon("folder")}Browse</button></div>
        <span class="help" id="folder-help">A local git repository. Nothing in it is changed.</span>
        <div id="folder-err"></div></div>
      <fieldset><legend>Scan profile</legend><div class="radio-cards">${profileCards(profiles)}</div></fieldset>
      <div class="row"><button class="primary" id="start" type="submit">${icon("scan")}Start scan</button>
        <button type="button" id="cancel" hidden>Cancel scan</button></div>
    </form>
    <div id="progress"></div>`;
  const $ = <T extends HTMLElement>(sel: string) => main.querySelector<T>(sel)!;
  $("#browse").addEventListener("click", async () => {
    const dir = await open({ directory: true, title: "Choose a repository folder" });
    if (typeof dir === "string") $<HTMLInputElement>("#folder").value = dir;
  });
  let running: Stream | undefined;
  setCleanup(() => running?.child.kill());
  $("#cancel").addEventListener("click", async () => {
    await running?.child.kill();
    running = undefined;
    $("#progress").insertAdjacentHTML("beforeend", `<p>Scan cancelled. Partial output is marked incomplete.</p>`);
    $("#cancel").hidden = true;
    $<HTMLButtonElement>("#start").disabled = false;
    announce("Scan cancelled");
  });
  $("#form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const folder = $<HTMLInputElement>("#folder").value.trim();
    const profile = (main.querySelector<HTMLInputElement>("input[name=profile]:checked"))!.value;
    $("#folder-err").innerHTML = "";
    $<HTMLButtonElement>("#start").disabled = true;
    $("#cancel").hidden = false;
    $("#progress").innerHTML = `<h2>Progress</h2><ul class="stages" id="stages"></ul>`;
    let summary: any;
    running = await stream(["scan", folder, "--profile", profile, "--progress"], (obj) => {
      if (obj.stage) {
        $("#stages").insertAdjacentHTML("beforeend", `<li>${icon(obj.status === "skipped" ? "x" : "check")}
          ${esc(STAGES[obj.stage] ?? obj.stage)} <span class="muted num">${obj.elapsed}s</span></li>`);
        announce(`${STAGES[obj.stage] ?? obj.stage}: ${obj.status}`);
      } else if (obj.error) {
        $("#folder-err").innerHTML = errorBox(obj.error);
      } else {
        summary = obj;
      }
    });
    const code = await running.done;
    running = undefined;
    $("#cancel").hidden = true;
    $<HTMLButtonElement>("#start").disabled = false;
    if (code === 0 && summary) {
      $("#progress").insertAdjacentHTML("beforeend", summaryCard(summary));
      $("#open-pack").addEventListener("click", () => navigate("pack", summary.pack));
      $("#agents").addEventListener("click", () => navigate("agents"));
      announce("Scan finished");
    } else if (!$("#folder-err").innerHTML) {
      $("#folder-err").innerHTML = errorBox("The scan failed. Check that the folder is a git repository.");
    }
  });
}
