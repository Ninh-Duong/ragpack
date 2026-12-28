// Where packs are on disk: show the folder, open it, save a copy, delete it. The Storage card of Settings.
import { open } from "@tauri-apps/plugin-dialog";
import { run } from "./sidecar";
import { announce, confirmDialog, errorBox, esc, icon } from "./ui";

/** "Saved in" with path, size and actions. `copy` adds "Save a copy". */
export function mountLocation(host: HTMLElement, pack: string, options: { copy: boolean }): void {
  mountPath(host, "Saved in", pack, [pack], options.copy);
  const size = host.querySelector<HTMLElement>("[data-size]")!;
  size.style.minWidth = `${size.offsetWidth}px`;  // the buttons stay in place when the size arrives
  run<PackInfo>(["storage", pack]).then(
    (p) => (size.textContent = bytes(p.bytes)),
    (e) => (size.textContent = isGone(e) ? "Folder is missing" : ""),
  );
}

interface PackInfo { chats?: number; people?: number; pack: string; repo: string; bytes: number; documents: Record<string, number>; listed: boolean; unfinished: boolean; outside?: boolean; damaged?: boolean }
interface MissingPack { path: string; name: string; pack: string; exists?: boolean }
interface Storage { data_dir: string; bytes: number; packs: PackInfo[]; missing: MissingPack[] }
interface Copied { path: string; not_written: number; stale: number }

const FEEDBACK_MS = 2000;
const REPO_SAFE = "The repository itself is never changed.";
const KEEP_HINT = "You can delete it later in Settings, under Storage.";
const KEEP_OUTSIDE = "ragpack will no longer show this folder, so note where it is.";
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));
const isGone = (e: unknown) => /no pack found/i.test(reason(e));
const documents = (n: number) => `${n} document${n === 1 ? "" : "s"}`;

export function bytes(n: number): string {
  let value = n / 1024;
  let unit = 0;
  while (value >= 1023.95 && unit < 2) {  // 1023.95 would be rounded to 1024.0
    value /= 1024;
    unit++;
  }
  return `${value.toFixed(1)} ${["KB", "MB", "GB"][unit]}`;
}

/** Runs fn while the button shows `label` and ignores more clicks; it keeps the focus. */
async function busy(button: HTMLButtonElement, label: string, fn: () => Promise<void>): Promise<void> {
  if (button.getAttribute("aria-disabled") === "true") return;
  const before = button.innerHTML;
  button.setAttribute("aria-disabled", "true");
  button.textContent = label;
  announce(label);
  try {
    await fn();
  } finally {
    button.innerHTML = before;
    button.removeAttribute("aria-disabled");
  }
}

const openFolder = (button: HTMLButtonElement, args: string[]) =>
  busy(button, "Opening...", async () => void (await run(["open-folder", ...args])));

// ---- One folder: path, size, actions ----

function mountPath(host: HTMLElement, label: string, path: string, openArgs: string[], copy: boolean): void {
  host.innerHTML = `<div class="location"><span class="muted">${esc(label)}</span>
      <span class="location-path mono" title="${esc(path)}">${esc(path)}</span>
      <span class="muted num" data-size>Measuring...</span>
      <button type="button" data-copy-path>Copy path</button>
      <button type="button" data-open-folder>${icon("folder")}Open folder</button>
      ${copy ? `<button type="button" data-save-copy>Save a copy</button>` : ""}</div>
    <div data-msg></div>`;
  const $ = <T extends HTMLElement>(sel: string) => host.querySelector<T>(sel);
  const msg = $("[data-msg]")!;
  const copyPath = $<HTMLButtonElement>("[data-copy-path]")!;
  let timer = 0;
  copyPath.addEventListener("click", async () => {
    let text = "Copied";
    try {
      await navigator.clipboard.writeText(path);
    } catch {
      getSelection()?.selectAllChildren($(".location-path")!);
      text = "Press Ctrl+C";
    }
    msg.innerHTML = "";
    copyPath.textContent = text;
    announce(text === "Copied" ? "Path copied" : "The path is selected. Press Ctrl+C");
    window.clearTimeout(timer);
    timer = window.setTimeout(() => (copyPath.textContent = "Copy path"), FEEDBACK_MS);
  });
  const guarded = async (fn: () => Promise<void>) => {
    msg.innerHTML = "";
    await fn().catch((e) => (msg.innerHTML = errorBox(reason(e))));
  };
  const opener = $<HTMLButtonElement>("[data-open-folder]")!;
  opener.addEventListener("click", () => guarded(() => openFolder(opener, openArgs)));
  const save = $<HTMLButtonElement>("[data-save-copy]");
  save?.addEventListener("click", async () => {
    if (save.getAttribute("aria-disabled") === "true") return;
    await guarded(async () => {
      const target = await copyDialog();
      if (!target) return;
      await busy(save, "Saving a copy...", async () => {
        const r = await run<Copied>(["copy", path, target.folder, ...(target.docsOnly ? ["--docs-only"] : []), "--open"]);
        msg.innerHTML = `<p>Saved to <span class="mono">${esc(r.path)}</span>${esc(incomplete(r))}</p>`;
        announce(msg.textContent!);
      });
    });
  });
}

function incomplete(r: Copied): string {
  const parts = [r.not_written ? `${documents(r.not_written)} not written yet` : "", r.stale ? `${documents(r.stale)} out of date` : ""];
  const text = parts.filter(Boolean).join(", ");
  return text ? `. In this pack: ${text}.` : "";
}

// ---- Dialogs ----

const choice = (value: string, title: string, text: string, checked = false) => `<label class="choice">
  <input type="radio" name="kind" value="${value}" ${checked ? "checked" : ""}>
  <span><strong data-title>${esc(title)}</strong><span class="muted">${text}</span></span></label>`;

/** Escape and Cancel close it; the browser returns the focus to the button that opened it. */
function showDialog(title: string, body: string, confirm: string): { dlg: HTMLDialogElement; ok: HTMLButtonElement; kind: () => string } {
  const dlg = document.createElement("dialog");
  dlg.setAttribute("aria-labelledby", "storage-dlg-title");
  dlg.innerHTML = `<form method="dialog"><h2 id="storage-dlg-title">${esc(title)}</h2>${body}
    <div class="row"><span class="spacer"></span><button type="button" data-cancel>Cancel</button>
    <button value="ok" data-ok>${esc(confirm)}</button></div></form>`;
  document.body.append(dlg);
  dlg.querySelector("[data-cancel]")!.addEventListener("click", () => dlg.close());
  dlg.addEventListener("close", () => dlg.remove());
  dlg.showModal();
  return { dlg, ok: dlg.querySelector<HTMLButtonElement>("[data-ok]")!,
    kind: () => dlg.querySelector<HTMLInputElement>("input[name=kind]:checked")!.value };
}

/** Asks for the kind of copy, then for the folder. A cancelled folder picker leads back to the dialog. */
function copyDialog(): Promise<{ folder: string; docsOnly: boolean } | null> {
  const { dlg, ok, kind } = showDialog("Save a copy", `<fieldset class="stack"><legend class="sr-only">What to copy</legend>
    ${choice("docs", "Documents only", "Markdown files and a start page, to read anywhere.", true)}
    ${choice("all", "Everything", "Also the search data and findings. ragpack can search this copy.")}</fieldset>`, "Choose folder");
  ok.classList.add("primary");
  return new Promise((resolve, reject) => {
    let result: { folder: string; docsOnly: boolean } | null = null;
    let picking = false;
    dlg.addEventListener("close", () => resolve(result));
    dlg.querySelector("form")!.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (picking) return;
      picking = true;
      try {
        const folder = await open({ directory: true, title: "Choose where to save the copy" });
        if (typeof folder !== "string" || !dlg.open) return;
        result = { folder, docsOnly: kind() === "docs" };
        dlg.close();
      } catch (err) {
        reject(err);
        dlg.close();
      } finally {
        picking = false;
      }
    });
  });
}

/** A checkbox for the chats and the data about people of a pack, which are kept outside of it; "" when there are none. */
function extrasChoice(p: PackInfo): string {
  const count = (n = 0, one: string, many: string) => (n ? `${n} ${n === 1 ? one : many}` : "");
  const text = [count(p.chats, "chat", "chats"), count(p.people, "person", "people")];
  if (!text.some(Boolean)) return "";
  const what = [text[0], text[1] && `the data about ${text[1]}`].filter(Boolean).join(" and ");
  return `<label class="row extras"><input type="checkbox" name="extras"> Also delete ${what}</label>`;
}

type Removal = { data: boolean; extras: boolean };

/** Remove from the list, or delete the data too. */
function removeDialog(name: string, pack: string): Promise<Removal | null> {
  const { dlg, ok, kind } = showDialog(`Remove ${name}?`, `<p>${REPO_SAFE}</p>
    <fieldset class="stack"><legend class="sr-only">What to remove</legend>
    ${choice("keep", "Remove from the list, keep the data", KEEP_HINT, true)}
    ${choice("delete", "Delete the data", `<span class="mono">${esc(pack)}</span><br>Written documents must be written again.`)}<div data-extras hidden></div></fieldset>`, "Remove");
  const radios = dlg.querySelectorAll<HTMLInputElement>("input[name=kind]");
  const update = () => {
    ok.textContent = kind() === "delete" ? "Delete" : "Remove";
    ok.classList.toggle("danger", kind() === "delete");
    dlg.querySelector("[data-extras]")?.toggleAttribute("hidden", kind() !== "delete");
  };
  dlg.addEventListener("change", update);
  run<PackInfo>(["storage", pack]).then((p) => {
    radios[1].closest("label")!.querySelector("[data-title]")!.textContent = `Delete the data (${bytes(p.bytes)})`;
    dlg.querySelector("[data-extras]")!.innerHTML = extrasChoice(p);
    if (p.outside) radios[0].closest("label")!.querySelector(".muted")!.textContent = KEEP_OUTSIDE;
  }, (e) => {
    if (!isGone(e) || !dlg.open) return;
    radios[0].checked = true;
    update();
    const had = dlg.querySelector("fieldset")!.contains(document.activeElement);
    dlg.querySelector("fieldset")!.outerHTML = `<p>ragpack cannot find or read its data, so only the list entry is removed.</p>
      <p class="mono">${esc(pack)}</p><input type="radio" name="kind" value="keep" checked hidden>`;
    if (had) ok.focus();
  });
  return new Promise((resolve) => dlg.addEventListener("close", () =>
    resolve(dlg.returnValue === "ok" ? { data: kind() === "delete",
      extras: !!dlg.querySelector<HTMLInputElement>("input[name=extras]")?.checked } : null)));
}

async function deletePack(pack: string, name: string, extras: boolean): Promise<string> {
  const r = await run<{ bytes: number; kept?: string[]; entry_kept?: boolean }>(["delete", pack, "--yes", ...(extras ? ["--with-chats"] : [])]);
  return `The data of ${name} is deleted, ${bytes(r.bytes)} freed.${r.kept?.length ? " The folder stays, because it holds other files." : ""}${
    r.entry_kept ? " Its list entry could not be removed; remove it again." : ""}`;
}

/** Asks, then removes a list entry with or without its data. Returns what was done; undefined when cancelled. */
export async function removeRepo(repo: { path: string; name: string; pack: string }, button: HTMLButtonElement): Promise<string | undefined> {
  const removal = await removeDialog(repo.name, repo.pack);
  let done: string | undefined;
  if (removal) {
    await busy(button, removal.data ? "Deleting..." : "Removing...", async () => {
      if (removal.data) done = await deletePack(repo.pack, repo.name, removal.extras);
      else {
        await run(["repos", "--remove", repo.path]);
        done = `${repo.name} is removed from the list.`;
      }
    });
  }
  return done;
}

// ---- The Storage card of Settings ----

function documentCounts(p: PackInfo): string {
  if (p.unfinished) return "Unfinished deletion";
  if (p.damaged) return "Incomplete or unreadable";
  const names: Record<string, string> = { pending: "not written", stale: "out of date" };
  return Object.entries(p.documents).filter(([, n]) => n).map(([s, n]) => `${n} ${names[s] ?? s}`).join(", ") || "None";
}

function forgottenTable(packs: PackInfo[]): string {
  return `<h3>Packs not in your list, or incomplete</h3><table><thead><tr><th scope="col">Pack</th><th scope="col">Size</th>
    <th scope="col">Documents</th><th scope="col">Actions</th></tr></thead><tbody>${packs.map((p, i) => `<tr>
    <td><strong>${esc(p.repo)}</strong><div class="muted mono">${esc(p.pack)}</div></td>
    <td class="num">${bytes(p.bytes)}</td><td>${esc(documentCounts(p))}</td>
    <td><div class="row"><button type="button" data-act="open" data-i="${i}" aria-label="Open folder of ${esc(p.repo)}">Open folder</button>
      <button type="button" class="quiet danger" data-act="delete" data-i="${i}" aria-label="Delete the data of ${esc(p.repo)}">Delete</button></div></td></tr>`).join("")}</tbody></table>`;
}

function missingTable(missing: MissingPack[]): string {
  return `<h3>Data not found</h3><p class="muted">These repositories are in your list, but ragpack cannot find or read their data.</p>
    <table><thead><tr><th scope="col">Repository</th><th scope="col">Actions</th></tr></thead><tbody>${missing.map((m, i) => `<tr>
    <td><strong>${esc(m.name)}</strong><div class="muted mono">${esc(m.pack)}</div>${m.exists ? `<div class="muted">The folder is still there.</div>` : ""}</td>
    <td><button type="button" class="quiet danger" data-act="remove" data-i="${i}"
      aria-label="Remove ${esc(m.name)} from the list">Remove from list</button></td></tr>`).join("")}</tbody></table>`;
}

/** Fills host with the Storage card; the sizes arrive later. */
export function mountStorage(host: HTMLElement): void {
  host.innerHTML = `<section class="card" aria-labelledby="storage-title"><h2 id="storage-title" tabindex="-1">Storage</h2>
    <p class="muted">Scan results and written documents are kept in this folder on your computer.</p>
    <div data-notice></div><div data-body><div class="skeleton"></div></div></section>`;
  const notice = host.querySelector<HTMLElement>("[data-notice]")!;
  const body = host.querySelector<HTMLElement>("[data-body]")!;
  let forgotten: PackInfo[] = [];
  let missing: MissingPack[] = [];

  const load = async () => {
    const s = await run<Storage>(["storage"]);
    forgotten = s.packs.filter((p) => !p.listed || p.unfinished || p.damaged);
    missing = s.missing;
    body.innerHTML = `<div data-folder></div>${forgotten.length ? forgottenTable(forgotten) : ""}${missing.length ? missingTable(missing) : ""}`;
    mountPath(body.querySelector<HTMLElement>("[data-folder]")!, "Data folder", s.data_dir, [], false);
    body.querySelector("[data-size]")!.textContent = `${bytes(s.bytes)} in total`;
  };

  /** The same action of the next row, or the title of the card when there is none. */
  const focusRow = (action: string, i: number) => {
    const next = body.querySelectorAll<HTMLElement>(`button[data-act="${action}"]`);
    if (body.isConnected) (next[Math.min(i, next.length - 1)] ?? host.querySelector<HTMLElement>("#storage-title")!).focus();
  };

  const act = async (button: HTMLButtonElement, action: string, i: number): Promise<string | undefined> => {
    if (action === "remove") return removeRepo(missing[i], button);
    const p = forgotten[i];
    if (action === "open") return void (await openFolder(button, [p.pack]));
    const form = await confirmDialog(`Delete the data of ${p.repo}?`,
      `This folder is deleted (${bytes(p.bytes)}). Written documents must be written again. ${REPO_SAFE}`,
      "Delete", `<p class="mono">${esc(p.pack)}</p>${extrasChoice(p)}`);
    let done: string | undefined;
    if (form) await busy(button, "Deleting...", async () => void (done = await deletePack(p.pack, p.repo, form.has("extras"))));
    return done;
  };

  let working = false;  // rows are addressed by position, so one action at a time
  body.addEventListener("click", async (e) => {
    const button = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-act]");
    if (!button || working) return;
    working = true;
    const { act: action, i } = button.dataset;
    notice.innerHTML = "";
    try {
      const done = await act(button, action!, Number(i));
      if (!done) return;
      notice.innerHTML = `<p>${esc(done)}</p>`;
      announce(done);
      await load();
      focusRow(action!, Number(i));
    } catch (err) {
      notice.innerHTML = errorBox(reason(err));
      await load().catch(() => {});  // a failed deletion can leave a part behind
      focusRow(action!, Number(i));
    } finally {
      working = false;
    }
  });
  load().catch((e) => (body.innerHTML = errorBox(`Could not read the storage: ${reason(e)}`)));
}
