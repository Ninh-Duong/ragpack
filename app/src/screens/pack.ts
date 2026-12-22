import { marked } from "marked";
import { run } from "../sidecar";
import { errorBox, esc, severityBadge, statusBadge } from "../ui";

interface Show { manifest: any; documents: Record<string, { status: string; meta?: any; body?: string }>; findings: any[]; eval: any }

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

function documentsTab(data: Show, panel: HTMLElement, pack: string): void {
  const ids = Object.keys(data.documents);
  panel.innerHTML = `<div class="split"><ul class="doclist">${ids.map((id) => `<li><button data-doc="${esc(id)}">
    <span>${esc(id)}</span>${statusBadge(data.documents[id].status)}</button></li>`).join("")}</ul>
    <article class="doc" id="doc" aria-live="polite"></article></div>`;
  const show = async (id: string) => {
    const d = data.documents[id];
    const doc = panel.querySelector<HTMLElement>("#doc")!;
    doc.innerHTML = d.body ? renderMarkdown(d.body, data.manifest.files)
      : `<h2>${esc(id)}</h2><p>Waiting for a model or agent. Ask a connected agent: "Use ragpack to write the pending documents."</p>`;
    await renderMermaid(doc);
  };
  panel.addEventListener("click", async (e) => {
    const t = e.target as HTMLElement;
    const docBtn = t.closest<HTMLButtonElement>("button[data-doc]");
    if (docBtn) return show(docBtn.dataset.doc!);
    const cite = t.closest<HTMLAnchorElement>("a[data-cite]");
    if (cite) {
      e.preventDefault();
      await run(["open-citation", pack, cite.dataset.cite!]).catch((err) => panel.insertAdjacentHTML("afterbegin", errorBox(err.message)));
    }
  });
  show(ids.find((id) => data.documents[id].body && id === "overview") ?? ids[0]);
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
    <div class="tabs" role="tablist">${Object.entries(tabs).map(([k, v], i) =>
      `<button role="tab" id="tab-${k}" aria-controls="panel" aria-selected="${i === 0}" data-tab="${k}">${v}</button>`).join("")}</div>
    <section id="panel" role="tabpanel"></section>`;
  const select = (k: string) => {
    main.querySelectorAll<HTMLElement>("[role=tab]").forEach((t) => {
      t.setAttribute("aria-selected", String(t.dataset.tab === k));
      t.tabIndex = t.dataset.tab === k ? 0 : -1;  // roving tabindex
    });
    const panel = main.querySelector<HTMLElement>("#panel")!;
    const fresh = panel.cloneNode(false) as HTMLElement;  // drop listeners from the previous tab
    fresh.setAttribute("aria-labelledby", `tab-${k}`);
    panel.replaceWith(fresh);
    if (k === "docs") documentsTab(data, fresh, pack!);
    else if (k === "tree") { fresh.innerHTML = `<article class="doc">${renderMarkdown(data.documents.tree?.body ?? "", data.manifest.files)}</article>`; renderMermaid(fresh); }
    else if (k === "findings") findingsTab(data, fresh);
    else evalTab(data, fresh);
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
}
