// The People tab of a pack: who knows which module, and the handover and review skill of a person the user picks.
import { watchable } from "./health";
import { renderMarkdown } from "./markdown";
import { forgetPicks, loadChoice, mountPicker, Selection } from "./picker";
import { run, stream, Stream } from "./sidecar";
import { announce, confirmDialog, errorBox, esc, icon } from "./ui";
import { choiceArgs, samePack } from "./writing";

interface Part { name: string; share: number; last: string }
interface Person { id: string; name: string; ai_commits: number; last: string; modules: Part[]; studied: boolean; tokens: number; you: boolean }
interface PeopleMap { people: Person[]; host: { kind: string; owner: string; name: string } | null }
interface Profile { handover: string; skill: string | null; reason?: string }

const SHOWN = 5;
const KILL_WAIT_MS = 5000;
const HOSTS: Record<string, string> = { github: "GitHub", bitbucket: "Bitbucket" };
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

// ---- The one study that runs; leaving the tab does not stop it ----

interface Study { pack: string; id: string; name: string; cancelled: boolean; stream?: Stream; giveUp?: () => void }
interface Outcome { pack: string; id: string; error: string; reason: string }

let study: Study | undefined;
let outcome: Outcome | undefined;  // of the last study
const views = watchable();

async function startStudy(pack: string, p: Person, selection: Selection): Promise<void> {
  if (study) return;
  const s: Study = study = { pack, id: p.id, name: p.name, cancelled: false };
  views.changed();
  let result: { reason?: string } | undefined;
  let error = "";
  try {
    const gone = new Promise<void>((resolve) => (s.giveUp = resolve));
    s.stream = await stream(["person", "study", pack, p.id, ...(p.you ? [] : ["--consent"]), ...choiceArgs(selection)], (obj) => {
      if (obj.error) error = String(obj.error);
      else if (typeof obj.handover === "string") result = obj;
    });
    if (s.cancelled) killStudy(s);
    await Promise.race([s.stream.done, gone]);
  } catch (e) {
    error = reason(e);
  }
  study = undefined;
  outcome = { pack, id: p.id, reason: result?.reason ?? "", error: result || s.cancelled ? "" : error || "The study stopped without a result." };
  announce(result ? `The handover of ${p.name} is written` : s.cancelled ? "Cancelled" : "");  // an error is an alert
  views.changed();
}

function killStudy(s: Study): void {
  s.stream?.child.kill().catch(() => {});
  window.setTimeout(() => s.giveUp?.(), KILL_WAIT_MS);
}

function cancelStudy(): void {
  if (!study || study.cancelled) return;
  study.cancelled = true;
  if (study.stream) killStudy(study);
  views.changed();
}

window.addEventListener("pagehide", () => void study?.stream?.child.kill());

// ---- Who knows what ----

const date = (iso: string) => {
  const time = new Date(iso);
  return Number.isNaN(time.getTime()) ? "unknown" : time.toLocaleDateString([], { dateStyle: "medium" });
};
const percent = (share: number) => (share < 0.01 ? "under 1%" : `${Math.round(share * 100)}%`);
const has = (text: string, query: string) => text.toLowerCase().includes(query);

/** One row per module: its people by share. The filter keeps modules by name, or people by name. */
function moduleRows(people: Person[], query: string): string {
  const modules = new Map<string, { person: Person; part: Part }[]>();
  for (const person of people) {
    for (const part of person.modules) {
      if (has(part.name, query) || has(person.name, query)) modules.set(part.name, [...(modules.get(part.name) ?? []), { person, part }]);
    }
  }
  return [...modules].sort(([a], [b]) => a.localeCompare(b)).map(([name, all]) => {
    all.sort((a, b) => b.part.share - a.part.share);
    const more = all.length > SHOWN ? `<li class="muted">and ${all.length - SHOWN} more</li>` : "";
    return `<tr><th scope="row" class="mono">${esc(name)}</th><td><ul class="knows">${all.slice(0, SHOWN).map(({ person, part }) =>
      `<li><span>${esc(person.name)}</span><span class="num">${percent(part.share)}</span><span class="muted num">last change ${date(part.last)}</span></li>`).join("")}${more}</ul></td></tr>`;
  }).join("");
}

function personList(people: Person[], query: string, chosen?: string): string {
  const shown = people.filter((p) => has(p.name, query) || p.modules.some((m) => has(m.name, query)))
    .sort((a, b) => a.name.localeCompare(b.name));
  return shown.map((p) => `<li><button type="button" data-person="${esc(p.id)}" ${p.id === chosen ? `aria-current="true"` : ""}>
    <span>${esc(p.name)}${p.you ? ` <span class="muted">(you)</span>` : ""}</span>${p.studied ? `<span class="badge quiet">${icon("check")}Studied</span>` : ""}</button></li>`).join("");
}

// ---- One person ----

interface Context { pack: string; files: Record<string, string>; map: PeopleMap; reload: () => Promise<void> }

function studyNote(c: Context): string {
  const host = c.map.host;
  return `The commit messages of this person${host ? " and their review comments" : ""} are sent to the writer, without secrets and addresses. ${host
    ? `Review comments come from ${HOSTS[host.kind] ?? host.kind} (${host.owner}/${host.name}). This needs a token in Settings.`
    : "No GitHub or Bitbucket address was found, so there is no review skill."}`;
}

function mountStudyForm(host: HTMLElement, c: Context, p: Person): void {
  host.innerHTML = `<form class="card"><h3>${p.studied ? "Study again" : "Study"}</h3>
    <p>Writes a handover and, with 20 or more review comments, a review skill.</p><p class="muted">${esc(studyNote(c))}</p>
    <div data-writer></div><p class="num">Estimate: about ${Number(p.tokens ?? 0).toLocaleString()} input tokens.</p>
    ${p.you ? "" : `<p><label class="consent"><input type="checkbox" data-consent> <span>This person agreed that their commits and review comments are studied.</span></label></p>`}
    <div class="row"><button type="submit" class="primary" aria-describedby="study-reason" disabled>Study</button>
      <span class="muted" id="study-reason"></span></div></form>`;
  const submit = host.querySelector<HTMLButtonElement>("[type=submit]")!;
  const consent = host.querySelector<HTMLInputElement>("[data-consent]");
  const key = `study:${c.pack}`;
  const ready = () => {
    const missing = study ? `ragpack is studying ${study.name}. One person at a time.` : picker?.problem()
      || (consent && !consent.checked ? "Confirm first that this person agreed" : "");
    submit.disabled = !picker || !!missing;
    host.querySelector("#study-reason")!.textContent = missing ?? "";
  };
  const picker = mountPicker(host.querySelector<HTMLElement>("[data-writer]")!, key, false, loadChoice(), () => ready(), true);
  consent?.addEventListener("change", ready);
  host.querySelector("form")!.addEventListener("submit", (e) => {
    e.preventDefault();
    const selection = picker.value();
    if (!selection || submit.disabled) return;
    forgetPicks(key);
    void startStudy(c.pack, p, selection);
  });
  ready();
}

async function copySkill(host: HTMLElement, button: HTMLElement): Promise<void> {
  const skill = host.querySelector<HTMLElement>("[data-skill]")!;
  const copied = await navigator.clipboard.writeText(skill.textContent!).then(() => true, () => false);
  if (!copied) getSelection()?.selectAllChildren(skill);
  button.textContent = copied ? "Copied" : "Press Ctrl+C";
  announce(copied ? "SKILL.md copied" : "The text is selected. Press Ctrl+C");
  window.setTimeout(() => (button.textContent = "Copy"), 2000);
}

/** The handover and the skill of a studied person. */
async function mountProfile(host: HTMLElement, c: Context, p: Person): Promise<void> {
  host.innerHTML = `<div class="skeleton"></div>`;
  const last = outcome?.id === p.id && samePack(outcome.pack, c.pack) ? outcome.reason : "";
  let html: string;
  try {
    const r = await run<Profile>(["person", "show", c.pack, p.id]);
    html = `<div class="row"><button type="button" class="danger" data-delete>Delete handover${r.skill ? " and skill" : ""}</button></div>
      <h3>Handover</h3><div class="doc">${renderMarkdown(r.handover, c.files, true)}</div>
      <div class="row"><h3>Review skill (SKILL.md)</h3>${r.skill ? `<button type="button" data-copy>Copy</button>` : ""}</div>
      ${r.skill ? `<pre class="check-output" data-skill tabindex="0" aria-label="SKILL.md">${esc(r.skill)}</pre>`
        : `<p>There is no review skill. ${esc(r.reason || last || "It needs a token in Settings and at least 20 review comments.")}</p>`}`;
  } catch (e) {
    html = errorBox(`Could not read the handover: ${reason(e)}`);
  }
  if (!host.isConnected) return;
  host.innerHTML = `<div class="sticky-error" data-error></div>${html}`;
  const fail = (e: unknown) => (host.querySelector("[data-error]")!.innerHTML = errorBox(reason(e)));
  host.addEventListener("click", (e) => {
    const button = (e.target as HTMLElement).closest("button");
    if (!button) return;
    if (button.dataset.cite) run(["open-citation", c.pack, button.dataset.cite]).catch(fail);
    else if (button.dataset.copy !== undefined) void copySkill(host, button);
    else if (button.dataset.delete !== undefined) removeProfile(c, p).catch(fail);
  });
}

async function removeProfile(c: Context, p: Person): Promise<void> {
  if (!(await confirmDialog(`Delete what ragpack wrote about ${p.name}?`, "The handover and the review skill are deleted. The table of modules stays.", "Delete"))) return;
  await run(["person", "delete", c.pack, p.id]);
  announce("Deleted");
  await c.reload();
}

function mountPerson(host: HTMLElement, c: Context, p: Person): void {
  const mine = study?.id === p.id && samePack(study.pack, c.pack);
  const failed = outcome?.id === p.id && samePack(outcome.pack, c.pack) ? outcome.error : "";
  host.innerHTML = `<h2 tabindex="-1">${esc(p.name)}</h2><p class="muted">Last change ${date(p.last)}</p>${failed ? errorBox(failed) : ""}
    <div data-profile></div><div data-study></div>`;
  const form = host.querySelector<HTMLElement>("[data-study]")!;
  if (mine) {
    form.innerHTML = `<div class="card"><h3>${study!.cancelled ? "Cancelling..." : `Studying ${esc(p.name)}`}</h3><p>This can take a few minutes. You can use
      other screens meanwhile; closing ragpack stops it.</p><button type="button" ${study!.cancelled ? `aria-disabled="true"` : ""}>Cancel</button></div>`;
    form.querySelector("button")!.addEventListener("click", cancelStudy);
    return;
  }
  if (p.studied) void mountProfile(host.querySelector<HTMLElement>("[data-profile]")!, c, p);
  mountStudyForm(form, c, p);
}

// ---- The tab ----

function tabHtml(map: PeopleMap): string {
  const left = map.people.reduce((n, p) => n + (p.ai_commits || 0), 0);
  return `<p>Whom to ask about a module, from the Git history. This data stays on this computer, outside the pack.
      It says nothing about how much or how well somebody works.</p>
    ${left ? `<p class="muted num">${left.toLocaleString()} commits with signs of an AI author are left out.</p>` : ""}
    <div class="field"><label for="people-filter">Filter by module or person</label><input type="text" id="people-filter" autocomplete="off"></div>
    <div class="modules" data-modules tabindex="0" role="region" aria-label="Who knows which module"></div>
    <h2>Hand over</h2><p class="muted">Choose a person to write what they know: a handover, and what they check in a review.</p>
    <div class="split"><nav aria-label="People"><ul class="doclist" data-people></ul></nav><div data-person-panel><p class="muted">No person chosen.</p></div></div>`;
}

/** `files` holds the paths of the pack, which citations can open. */
export async function mountPeople(panel: HTMLElement, pack: string, files: Record<string, string>): Promise<void> {
  panel.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`;
  const read = () => run<PeopleMap>(["person", "list", pack]);
  const c: Context = { pack, files, map: { people: [], host: null }, reload: async () => {} };
  try {
    c.map = await read();
  } catch (e) {
    panel.innerHTML = errorBox(`Could not read who knows what: ${reason(e)}`);
    return;
  }
  if (!panel.isConnected) return;
  if (!c.map.people?.length) {
    panel.innerHTML = `<p>No data about people yet. Rescan the repository; it needs a Git history.</p>`;
    return;
  }
  mountTab(panel, c, read);
}

function mountTab(panel: HTMLElement, c: Context, read: () => Promise<PeopleMap>): void {
  panel.innerHTML = tabHtml(c.map);
  const $ = <T extends HTMLElement>(sel: string) => panel.querySelector<T>(sel)!;
  const filter = $<HTMLInputElement>("#people-filter");
  let chosen = study && samePack(study.pack, c.pack) ? study.id : undefined;
  const lists = () => {
    const query = filter.value.trim().toLowerCase();
    const rows = moduleRows(c.map.people, query);
    $("[data-modules]").innerHTML = rows ? `<table class="people"><caption class="sr-only">Who knows which module</caption><thead><tr>
      <th scope="col">Module</th><th scope="col">People, by share of its changes</th></tr></thead><tbody>${rows}</tbody></table>` : `<p>Nothing matches the filter.</p>`;
    $("[data-people]").innerHTML = personList(c.map.people, query, chosen);
  };
  const show = () => {
    lists();
    const person = c.map.people.find((p) => p.id === chosen);
    if (!person) return;
    mountPerson($("[data-person-panel]"), c, person);
    $("[data-person-panel] h2").focus();
  };
  c.reload = async () => {
    const map = await read().catch(() => undefined);
    if (map) c.map = map;
    if (panel.isConnected) show();
  };
  filter.addEventListener("input", lists);
  $("[data-people]").addEventListener("click", (e) => {
    const button = (e.target as HTMLElement).closest<HTMLElement>("[data-person]");
    if (!button) return;
    chosen = button.dataset.person;
    show();
  });
  let state = study?.cancelled;
  let running = study;
  lists();
  if (chosen) mountPerson($("[data-person-panel]"), c, c.map.people.find((p) => p.id === chosen)!);
  views.watch($("[data-people]"), () => {
    if (study === running && study?.cancelled === state) return;
    const ended = !!running && !study;
    [running, state] = [study, study?.cancelled];
    if (ended) void c.reload();
    else show();
  });
}
