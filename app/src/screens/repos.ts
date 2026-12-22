import { open } from "@tauri-apps/plugin-dialog";
import { navigate, setCleanup } from "../main";
import { run } from "../sidecar";
import { announce, confirmDialog, errorBox, esc, icon, statusBadge } from "../ui";

interface Repo { path: string; name: string; pack: string; profile: string; last_scan: string; status: string }

function rows(repos: Repo[]): string {
  return repos.map((r, i) => `<tr>
    <td><strong>${esc(r.name)}</strong><div class="muted mono">${esc(r.path)}</div></td>
    <td>${statusBadge(r.status)}</td>
    <td class="num">${esc(new Date(r.last_scan).toLocaleString())}</td>
    <td>${esc(r.profile)}</td>
    <td class="actions">
      ${r.status === "missing"
        ? `<button data-act="locate" data-i="${i}">Locate</button>`
        : `<button data-act="open" data-i="${i}">Open</button><button data-act="rescan" data-i="${i}">Rescan</button>`}
      <button data-act="remove" data-i="${i}" aria-label="Remove ${esc(r.name)}">Remove</button>
    </td></tr>`).join("");
}

async function act(action: string, repo: Repo, refresh: () => Promise<void>): Promise<void> {
  if (action === "open") return navigate("pack", repo.pack);
  if (action === "rescan") return navigate("scan", repo.path);
  if (action === "locate") {
    const folder = await open({ directory: true, title: `Locate ${repo.name}` });
    if (typeof folder !== "string") return;
    await run(["repos", "--remove", repo.path]);
    return navigate("scan", folder);
  }
  const form = await confirmDialog(`Remove ${repo.name}?`, "It is removed from this list. The repository itself is never changed.",
    "Remove", `<p><label><input type="checkbox" name="delete_pack"> Also delete its pack</label></p>`);
  if (!form) return;
  await run(["repos", "--remove", repo.path, ...(form.get("delete_pack") ? ["--delete-pack"] : [])]);
  announce(`${repo.name} removed`);
  await refresh();
}

export async function renderRepos(main: HTMLElement): Promise<void> {
  main.innerHTML = `<div class="header"><h1>Repositories</h1><button class="primary" id="new">${icon("scan")}New scan</button></div>
    <div id="body"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>`;
  main.querySelector("#new")!.addEventListener("click", () => navigate("scan"));
  const body = main.querySelector<HTMLElement>("#body")!;
  let repos: Repo[] = [];
  const refresh = async () => {
    try {
      repos = await run<Repo[]>(["repos"]);
    } catch (e) {
      body.innerHTML = errorBox(`Could not load repositories: ${(e as Error).message}`);
      return;
    }
    body.innerHTML = repos.length
      ? `<table><caption class="sr-only">Scanned repositories</caption><thead><tr><th scope="col">Repository</th>
         <th scope="col">Status</th><th scope="col">Last scan</th><th scope="col">Profile</th><th scope="col">Actions</th></tr></thead>
         <tbody>${rows(repos)}</tbody></table>`
      : `<div class="card"><h2>No repositories yet</h2><p class="muted">Scan a local git repository to build its RAG Pack.</p>
         <button class="primary" id="empty-new">${icon("scan")}New scan</button></div>`;
    body.querySelector("#empty-new")?.addEventListener("click", () => navigate("scan"));
  };
  body.addEventListener("click", async (e) => {
    const btn = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-act]");
    if (!btn) return;
    try {
      await act(btn.dataset.act!, repos[Number(btn.dataset.i)], refresh);
    } catch (err) {
      body.insertAdjacentHTML("afterbegin", errorBox((err as Error).message));
    }
  });
  await refresh();
  const timer = window.setInterval(() => document.visibilityState === "visible" && refresh(), 30_000);
  setCleanup(() => window.clearInterval(timer));
}
