import { marked } from "marked";
import { run } from "../sidecar";
import { errorBox, esc, severityBadge, statusBadge } from "../ui";
import { activeRun, mountRun, mountWrite, watchRun } from "../writing";

interface Show { manifest: any; documents: Record<string, { status: string; meta?: any; body?: string }>; findings: any[]; eval: any }
/** What the screen shows; `data` is replaced while documents are being written. */
interface View { pack: string; data: Show; doc?: string; show?: (id: string, quiet?: boolean) => Promise<void> }

const CITE = /\[([^\[\]\s:]+)(?::(\d+)(?:-(\d+))?)?\](?!\()/g;

function renderMarkdown(body: string, files: Record<string, string>): string {
  const linked = body.replace(CITE, (m, path, start) => files[path]
    ? `<a href="#" class="cite" data-cite="${esc(path)}:${start ?? 1}">${esc(m)}</a>` : m);
  const html = marked.parse(linked, { async: false }) as string;
  return html.replace(/<(p|li)>\*?\(inferred\)\*?|<(p|li)><em>\(inferred\)<\/em>/g,
    (_m, a, b) => `<${a ?? b} class="inferred"><span class="inferred-label">Inferred</span> `);
}

async function renderMermaid(container: HTMLElement): Promise<void> {
  const blocks = container.querySelectorAll<HTMLElement>("code.language-mermaid");
  if (!blocks.length) return;
  const { default: mermaid } = await import("mermaid");
  const dark = getComputedStyle(document.documentElement).colorScheme !== "light";
  mermaid.initialize({ startOnLoad: false, theme: dark ? "dark" : "default", securityLevel: "strict" });
  for (const [i, code] of blocks.entries()) {
    const pre = code.parentElement!;
    try {
      const { svg } = await mermaid.render(`mmd-${Date.now()}-${i}`, code.textContent ?? "");
      pre.outerHTML = `<figure role="img" aria-label="Diagram">${svg}</figure>`;
    } catch (e) {
      pre.insertAdjacentHTML("afterend", `<p class="muted">Diagram could not be rendered: ${esc((e as Error).message)}</p>`);
    }
  }
}

/** The status in the pack, or what the run is doing with the document right now. */
function docStatus(v: View, id: string): string {
  const status = v.data.documents[id].status;
  const run = activeRun(v.pack);
  if (!run) return status === "pending" ? "not-written" : status;
  const now = run.docs.get(id)?.status;
  return now === "running" ? "writing" : now ?? status;
}

function missingDoc(v: View, id: string): string {
  const text = { writing: "This document is being written now.", pending: "This document waits for its turn.",
    written: "This document was just written. Loading it..." }[docStatus(v, id)]
    ?? (activeRun(v.pack) ? "This document was not written in this run; the reason is shown above."
      : "Not written yet. Use Write documents above.");
  return `<h2>${esc(id)}</h2><p>${text}</p>`;
}

function documentsTab(v: View, panel: HTMLElement): void {
  const ids = Object.keys(v.data.documents);
  panel.innerHTML = `<div class="split"><ul class="doclist">${ids.map((id) => `<li><button data-doc="${esc(id)}">
    <span>${esc(id)}</span><span data-badge>${statusBadge(docStatus(v, id))}</span></button></li>`).join("")}</ul>
    <article class="doc" id="doc" aria-live="polite"></article></div>`;
  const show = v.show = async (id: string, quiet = false) => {
    v.doc = id;
    const d = v.data.documents[id];
    const doc = panel.querySelector<HTMLElement>("#doc")!;
    doc.setAttribute("aria-live", quiet ? "off" : "polite");  // a document loaded by the run is not read out
    doc.innerHTML = d.body ? renderMarkdown(d.body, v.data.manifest.files) : missingDoc(v, id);
    doc.dataset.text = d.body ? "" : missingDoc(v, id);
    await renderMermaid(doc);
  };
  panel.addEventListener("click", async (e) => {
    const t = e.target as HTMLElement;
    const docBtn = t.closest<HTMLButtonElement>("button[data-doc]");
    if (docBtn) return show(docBtn.dataset.doc!);
    const cite = t.closest<HTMLAnchorElement>("a[data-cite]");
    if (cite) {
      e.preventDefault();
      await run(["open-citation", v.pack, cite.dataset.cite!]).catch((err) => panel.insertAdjacentHTML("afterbegin", errorBox(err.message)));
    }
  });
  show(v.doc && v.data.documents[v.doc] ? v.doc : ids.find((id) => v.data.documents[id].body && id === "overview") ?? ids[0]);
}

const unwritten = (data: Show) => Object.values(data.documents).filter((d) => d.status === "pending" || d.status === "stale").length;

/** Keeps the screen in step with a run of this pack: labels at once, documents as they are written. */
function followRun(v: View, main: HTMLElement, select: () => void): void {
  const write = main.querySelector<HTMLElement>("#write")!;
  let active = !!activeRun(v.pack);
  let written = 0;
  let request = 0;
  const labels = () => {
    main.querySelectorAll<HTMLElement>("button[data-doc]").forEach((b) => {
      const html = statusBadge(docStatus(v, b.dataset.doc!));
      const badge = b.querySelector<HTMLElement>("[data-badge]")!;
      if (badge.innerHTML !== html) badge.innerHTML = html;
    });
    const doc = main.querySelector<HTMLElement>("#doc");
    if (doc && v.doc && !v.data.documents[v.doc].body) {
      const html = missingDoc(v, v.doc);
      if (doc.dataset.text !== html) {
        doc.innerHTML = html;
        doc.dataset.text = html;
      }
    }
  };
  const reload = async () => {
    const mine = ++request;
    const next = await run<Show>(["show", v.pack]).catch(() => undefined);
    if (!next || mine !== request || !write.isConnected) return;
    const before = v.data;
    v.data = next;
    if (!activeRun(v.pack)) mountWrite(write, v.pack, next.manifest.repo.name, unwritten(next), true);
    if (Object.keys(before.documents).join() !== Object.keys(next.documents).join()) return select();
    labels();
    const id = v.doc;
    if (id && main.querySelector("#doc") && before.documents[id].body !== next.documents[id].body) await v.show!(id, true);
  };
  watchRun(write, () => {
    const r = activeRun(v.pack);
    const now = r ? [...r.docs.values()].filter((d) => d.status === "written").length : 0;
    if (r || active) labels();
    if ((active && !r) || now > written) reload();
    active = !!r;
    written = now;
  });
}

function findingsTab(data: Show, panel: HTMLElement): void {
  const f = data.findings;
  const skipped = data.manifest.skipped_checks as { check: string; reason: string }[];
  panel.innerHTML = `${skipped.length ? `<p class="muted">Skipped checks: ${esc(skipped.map((s) => `${s.check} (${s.reason})`).join(", "))}</p>` : ""}
    ${f.length ? `<table><thead><tr><th scope="col">Severity</th><th scope="col">Type</th><th scope="col">Location</th><th scope="col">Rule</th><th scope="col">Message</th></tr></thead>
    <tbody>${f.map((x) => `<tr><td>${severityBadge(x.severity)}</td><td>${esc(x.type)}</td>
      <td class="mono">${esc(x.path)}${x.line ? `:${x.line}` : ""}</td><td>${esc(x.rule)}${x.package ? ` ${esc(x.package)} ${esc(x.version)}` : ""}</td>
      <td>${esc(x.message)}</td></tr>`).join("")}</tbody></table>` : "<p>No findings from the checks that ran.</p>"}`;
}

function evalTab(data: Show, panel: HTMLElement): void {
  const r = data.eval;
  panel.innerHTML = r ? `<p><strong>Score ${Math.round(r.score * 100)}%</strong>: ${r.supported} of ${r.total} questions supported.</p>
    <h3>Unsupported questions</h3><ul>${r.items.filter((i: any) => !(i.citation_match && i.judge === "supported"))
      .map((i: any) => `<li>${esc(i.question)}</li>`).join("") || "<li>None</li>"}</ul>`
    : `<p>No evaluation yet. Ask an agent to run ragpack's eval_check and eval_record, or use your own model.</p>`;
}

export async function renderPack(main: HTMLElement, pack?: string): Promise<void> {
  main.innerHTML = `<h1>Pack</h1><div class="skeleton"></div>`;
  let data: Show;
  try {
    data = await run<Show>(["show", pack ?? ""]);
  } catch (e) {
    main.innerHTML = `<h1>Pack</h1>${errorBox((e as Error).message)}`;
    return;
  }
  const tabs = { docs: "Documents", tree: "Folder tree", findings: "Findings", eval: "Evaluation" };
  main.innerHTML = `<h1>${esc(data.manifest.repo.name)}</h1>
    <p class="muted">Revision ${esc(String(data.manifest.revision.commit ?? "none").slice(0, 10))} · profile ${esc(data.manifest.profile)}</p>
    <div id="write"></div><div id="run"></div>
    <div class="tabs" role="tablist">${Object.entries(tabs).map(([k, v], i) =>
      `<button role="tab" id="tab-${k}" aria-controls="panel" aria-selected="${i === 0}" data-tab="${k}">${v}</button>`).join("")}</div>
    <section id="panel" role="tabpanel"></section>`;
  const v: View = { pack: pack!, data };
  let tabShown = "docs";
  const select = (k: string) => {
    tabShown = k;
    main.querySelectorAll<HTMLElement>("[role=tab]").forEach((t) => {
      t.setAttribute("aria-selected", String(t.dataset.tab === k));
      t.tabIndex = t.dataset.tab === k ? 0 : -1;  // roving tabindex
    });
    const panel = main.querySelector<HTMLElement>("#panel")!;
    const fresh = panel.cloneNode(false) as HTMLElement;  // drop listeners from the previous tab
    fresh.setAttribute("aria-labelledby", `tab-${k}`);
    panel.replaceWith(fresh);
    if (k === "docs") documentsTab(v, fresh);
    else if (k === "tree") { fresh.innerHTML = `<article class="doc">${renderMarkdown(v.data.documents.tree?.body ?? "", v.data.manifest.files)}</article>`; renderMermaid(fresh); }
    else if (k === "findings") findingsTab(v.data, fresh);
    else evalTab(v.data, fresh);
  };
  const tablist = main.querySelector<HTMLElement>(".tabs")!;
  tablist.addEventListener("click", (e) => {
    const tab = (e.target as HTMLElement).closest<HTMLElement>("[data-tab]");
    if (tab) select(tab.dataset.tab!);
  });
  tablist.addEventListener("keydown", (e) => {  // WAI-ARIA tabs: arrows move and select
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const all = [...tablist.querySelectorAll<HTMLElement>("[role=tab]")];
    const next = all[(all.indexOf(document.activeElement as HTMLElement) + (e.key === "ArrowRight" ? 1 : -1) + all.length) % all.length];
    next.focus();
    select(next.dataset.tab!);
  });
  select("docs");
  mountWrite(main.querySelector<HTMLElement>("#write")!, v.pack, data.manifest.repo.name, unwritten(data), true);
  mountRun(main.querySelector<HTMLElement>("#run")!, "pack", v.pack);
  followRun(v, main, () => select(tabShown));
}
