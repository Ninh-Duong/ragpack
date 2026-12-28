import { open } from "@tauri-apps/plugin-dialog";
import { navigate, setCleanup } from "../main";
import { run } from "../sidecar";
import { removeRepo } from "../storage";
import { announce, errorBox, esc, icon, statusBadge } from "../ui";

interface Repo { path: string; name: string; pack: string; profile: string; last_scan: string; status: string }

function rows(repos: Repo[]): string {
  const button = (r: Repo, act: string, label: string, about = "") =>
    `<button type="button" data-act="${act}" data-path="${esc(r.path)}" aria-label="${label} ${esc(r.name)}"${about}>${label}</button>`;
  return repos.map((r) => `<tr>
    <td><strong>${esc(r.name)}</strong><div class="muted mono">${esc(r.path)}</div></td>
    <td>${statusBadge(r.status)}</td>
    <td class="num">${esc(new Date(r.last_scan).toLocaleString())}</td>
    <td>${esc(r.profile)}</td>
    <td><div class="row">
      ${r.status === "missing" ? button(r, "locate", "Locate") : button(r, "open", "Open") + button(r, "rescan", "Rescan")}
      <span class="spacer"></span>${button(r, "remove", "Remove", ` class="quiet danger"`)}
    </div></td></tr>`).join("");
}

function table(repos: Repo[]): string {
  return repos.length
    ? `<table><caption class="sr-only">Scanned repositories</caption><thead><tr><th scope="col">Repository</th>
       <th scope="col">Status</th><th scope="col">Last scan</th><th scope="col">Profile</th><th scope="col">Actions</th></tr></thead>
       <tbody>${rows(repos)}</tbody></table>`
    : `<div class="card"><h2>No repositories yet</h2><p class="muted">Scan a local git repository to build its RAG Pack.</p>
       <button type="button" class="primary" data-act="new">${icon("scan")}New scan</button></div>`;
}

/** Runs a row action; returns what was done when the list has to be read again. */
async function act(button: HTMLButtonElement, repo: Repo): Promise<string | undefined> {
  const action = button.dataset.act;
  if (action === "remove") return removeRepo(repo, button);
  if (action === "open") await navigate("pack", repo.pack);
  else if (action === "rescan") await navigate("scan", repo.path);
  else {
    const folder = await open({ directory: true, title: `Locate ${repo.name}` });
    if (typeof folder !== "string") return;
    const moved = await run<{ name: string; path: string }>(["repos", "--move", repo.path, folder]);
    return `Found ${moved.name} in ${moved.path}. Its documents were kept.`;
  }
}

export async function renderRepos(main: HTMLElement): Promise<void> {
  main.innerHTML = `<div class="page-head"><div><h1>Repositories</h1></div>
      <button type="button" class="primary" id="new">${icon("scan")}New scan</button></div>
    <div id="msg"></div>
    <div id="body"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>`;
  main.querySelector("#new")!.addEventListener("click", () => navigate("scan"));
  const title = main.querySelector<HTMLElement>("h1")!;
  const msg = main.querySelector<HTMLElement>("#msg")!;
  const body = main.querySelector<HTMLElement>("#body")!;
  let repos: Repo[] = [];
  let shown: string | undefined;  // the HTML in body, as it was written
  let loadError = "";  // shown in msg; the next good refresh clears it, but not the error of an action
  let acting = false;
  let request = 0;

  const buttons = () => [...body.querySelectorAll<HTMLButtonElement>("button[data-path]")];

  /** Replaces the list and puts the focus back on the same action of the same repository. */
  const draw = (html: string) => {
    if (html === shown) return;
    const active = document.activeElement as HTMLElement | null;
    const had = body.contains(active) ? active!.dataset : undefined;
    const row = had ? buttons().filter((b) => b.dataset.act === "remove").findIndex((b) => b.dataset.path === had.path) : -1;
    body.innerHTML = shown = html;
    if (!had) return;
    const same = buttons().filter((b) => b.dataset.path === had.path);
    const removes = buttons().filter((b) => b.dataset.act === "remove");
    (same.find((b) => b.dataset.act === had.act) ?? same[0] ?? removes[Math.min(Math.max(row, 0), removes.length - 1)] ?? title).focus();
  };

  const refresh = async () => {
    const mine = ++request;
    let error = "";
    let next: Repo[] = [];
    try {
      next = await run<Repo[]>(["repos"]);
    } catch (e) {
      error = `Could not load repositories: ${(e as Error).message}`;
    }
    if (mine !== request || !body.isConnected) return;
    if (error !== loadError) msg.innerHTML = error ? errorBox(error) : "";
    loadError = error;
    if (!error) {
      repos = next;
      draw(table(repos));
    } else if (shown === undefined) body.innerHTML = "";  // the skeleton; a list that was loaded stays
  };

  body.addEventListener("click", async (e) => {
    const button = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-act]");
    if (!button || acting) return;
    if (button.dataset.act === "new") return navigate("scan");
    const repo = repos.find((r) => r.path === button.dataset.path)!;
    acting = true;
    loadError = msg.innerHTML = "";
    request++;  // a refresh under way must not replace the row now
    try {
      const done = await act(button, repo);
      if (!done || !body.isConnected) return;
      msg.innerHTML = `<p>${esc(done)}</p>`;
      announce(done);
      await refresh();
    } catch (err) {
      msg.innerHTML = errorBox((err as Error).message ?? String(err));
    } finally {
      acting = false;
    }
  });
  const timer = window.setInterval(() => document.visibilityState === "visible" && !acting && refresh(), 30_000);
  setCleanup(() => window.clearInterval(timer));
  await refresh();
}
