import { Marked } from "marked";
import { Finding, mountFindings } from "../findings";
import { run } from "../sidecar";
import { mountLocation } from "../storage";
import { errorBox, esc, statusBadge } from "../ui";
import { mountWrite, WriteForm } from "../write-form";
import { activeRun, mountRun, watchRun } from "../writing";

interface Show { manifest: any; documents: Record<string, { status: string; meta?: any; body?: string }>; findings: Finding[]; eval: any }
/** What the screen shows; `data` is replaced while documents are being written. */
interface View { pack: string; data: Show; doc?: string; write?: WriteForm; show?: (id: string, quiet?: boolean) => Promise<void> }

const CITE = /\[([^\[\]\s:]+)(?::(\d+)(?:-(\d+))?)?\](?!\()/;
const CITE_HERE = new RegExp(`^${CITE.source}`);

function renderMarkdown(body: string, files: Record<string, string>): string {
  const markdown = new Marked({
    renderer: { html: ({ text, block }) => block ? `<p>${esc(text)}</p>` : esc(text) },  // raw HTML is shown, never used
    extensions: [{
      name: "cite", level: "inline",
      start: (src) => src.match(CITE)?.index,
      tokenizer(src) {
        const m = CITE_HERE.exec(src);
        return m && typeof files[m[1]] === "string" ? { type: "cite", raw: m[0], target: `${m[1]}:${m[2] ?? 1}` } : undefined;
      },
      renderer: (t) => `<a href="#" class="cite" data-cite="${esc(t.target)}">${esc(t.raw)}</a>`,
    }],
  });
  const html = markdown.parse(body, { async: false }) as string;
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
  return `<h2>${esc(docName(v.data, id))}</h2><p>${text}</p>`;
}

const docBadge = (status: string) => statusBadge(status, status === "written");

const NAMES: Record<string, string> = { overview: "Overview", architecture: "Architecture", usage: "Usage", ops: "Operations",
  security: "Security", tree: "Folder tree" };
const ORDER = ["overview", "architecture", "usage", "ops", "", "security", "tree"];  // "" stands for extra pages
const isModule = (id: string) => id.startsWith("modules/");

function docTitle(data: Show, id: string): string {
  const title = String(data.documents[id]?.meta?.title ?? "").trim();
  return title.length > 60 || /[\n\r]|\[REDACTED/.test(title) ? "" : title;
}

/** The title in the document, unless it is missing, unusable or used twice; else a name from the ID. */
function docName(data: Show, id: string): string {
  const title = docTitle(data, id);
  if (title && !Object.keys(data.documents).some((o) => o !== id && isModule(o) === isModule(id) && docTitle(data, o) === title)) return title;
  if (NAMES[id]) return NAMES[id];
  const name = id.slice(id.indexOf("/") + 1);
  if (isModule(id)) return name;
  const words = name.replace(/[-_]+/g, " ").trim() || id;
  return words[0].toUpperCase() + words.slice(1);
}

/** Overview first, extra pages before security and the tree, then the modules by ID. */
function docOrder(ids: string[]): string[] {
  const place = (id: string) => isModule(id) ? ORDER.length : ORDER.includes(id) ? ORDER.indexOf(id) : ORDER.indexOf("");
  return [...ids].sort((a, b) => place(a) - place(b) || a.localeCompare(b));
}

/** What a link in a document means: a web page, a scanned file, a document of this pack, or nothing. */
function linkTarget(v: View, href: string): { args?: string[]; doc?: string } {
  if (/^https?:\/\//i.test(href)) return { args: ["open-link", href] };
  if (/^([a-z][a-z\d+.-]*:|[#/\\])/i.test(href)) return {};
  let path: string;
  try {
    path = decodeURIComponent(href.replace(/[?#].*$/, "")).replace(/^(\.\/)+/, "");
  } catch {
    return {};
  }
  if (typeof v.data.manifest.files[path] === "string") {
    return { args: ["open-citation", v.pack, `${path}:${/#L(\d+)/.exec(href)?.[1] ?? 1}`] };
  }
  const id = path.replace(/^(\.\.\/)+/, "").replace(/^docs\//, "").replace(/\.md$/, "");
  return Object.keys(v.data.documents).includes(id) ? { doc: id } : {};
}

/** Links never leave the app: citations and files open in the editor, web pages in the browser.
    The last error stays in one place above the text. */
function openLinks(v: View, panel: HTMLElement): void {
  panel.insertAdjacentHTML("afterbegin", `<div class="sticky-error" data-error></div>`);
  const error = panel.querySelector<HTMLElement>("[data-error]")!;
  let request = 0;
  const follow = async (e: MouseEvent) => {
    const link = (e.target as Element).closest("a");
    if (!link) return;
    e.preventDefault();  // also for a middle click or Ctrl+click, which would open a window
    if (e.button > 1) return;
    const cite = link.getAttribute("data-cite");
    const href = link.getAttribute("href") ?? "";
    const { args, doc } = cite ? { args: ["open-citation", v.pack, cite], doc: undefined } : linkTarget(v, href);
    if (doc && panel.querySelector("#doc")) await v.show?.(doc);
    if (!args) return;
    const mine = ++request;
    error.innerHTML = "";
    try {
      await run(args);
    } catch (err) {
      const reason = err instanceof Error ? err.message : String(err);
      if (mine === request) error.innerHTML = errorBox(`Could not open ${cite ?? href}: ${reason}`);
    }
  };
  panel.addEventListener("click", follow);
  panel.addEventListener("auxclick", follow);
}

/** Rewrite for a document that a model wrote; the folder tree and the security page come from the scan. */
function drawRewrite(v: View, host: HTMLElement): void {
  const id = v.doc!;
  const active = activeRun();
  const canRewrite = ["written", "stale"].includes(v.data.documents[id]?.status) && !["tree", "security"].includes(id);
  const html = !canRewrite ? "" : `<button type="button" ${active ? "disabled" : ""} aria-describedby="rewrite-note">Rewrite</button>
    <span class="muted" id="rewrite-note">${active ? `ragpack is working on ${esc(active.name)}. One run at a time.` : ""}</span>`;
  if (host.dataset.html === html) return;  // keeps the focus
  host.innerHTML = host.dataset.html = html;
}

function documentsTab(v: View, panel: HTMLElement): void {
  const ids = docOrder(Object.keys(v.data.documents));
  const items = (some: string[]) => some.map((id) => `<li><button data-doc="${esc(id)}">
    <span data-name>${esc(docName(v.data, id))}</span><span data-badge>${docBadge(docStatus(v, id))}</span></button></li>`).join("");
  const modules = ids.filter(isModule);
  panel.innerHTML = `<div class="split"><nav aria-label="Documents"><ul class="doclist">${items(ids.filter((id) => !isModule(id)))}</ul>
    ${modules.length ? `<h2 class="list-title" id="modules-title">Modules</h2><ul class="doclist" aria-labelledby="modules-title">${items(modules)}</ul>` : ""}</nav>
    <div><div class="row rewrite" data-rewrite></div><article class="doc" id="doc" aria-live="polite"></article></div></div>`;
  openLinks(v, panel);
  const rewrite = panel.querySelector<HTMLElement>("[data-rewrite]")!;
  rewrite.addEventListener("click", (e) => {
    if (!(e.target as HTMLElement).closest("button")) return;
    v.write?.rewrite(v.doc!, docName(v.data, v.doc!), () => rewrite.querySelector("button")?.focus());
  });
  const show = v.show = async (id: string, quiet = false) => {
    v.doc = id;
    const d = v.data.documents[id];
    panel.querySelectorAll<HTMLElement>("button[data-doc]").forEach((b) => {
      if (b.dataset.doc === id) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    });
    drawRewrite(v, rewrite);
    if (!quiet) panel.querySelector("[data-error]")!.innerHTML = "";
    const doc = panel.querySelector<HTMLElement>("#doc")!;
    doc.setAttribute("aria-live", quiet ? "off" : "polite");  // a document loaded by the run is not read out
    doc.innerHTML = d.body ? renderMarkdown(d.body, v.data.manifest.files) : missingDoc(v, id);
    doc.dataset.text = d.body ? "" : missingDoc(v, id);
    await renderMermaid(doc);
  };
  panel.addEventListener("click", (e) => {
    const docBtn = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-doc]");
    if (docBtn) show(docBtn.dataset.doc!);
  });
  show(v.doc && v.data.documents[v.doc] ? v.doc : ids[0]);
  watchRun(rewrite, () => drawRewrite(v, rewrite));
}

const unwritten = (data: Show) => Object.values(data.documents).filter((d) => d.status === "pending" || d.status === "stale").length;

function mountWriter(v: View, host: HTMLElement): void {
  const written = Object.entries(v.data.documents).some(([id, d]) => d.status === "written" && !["tree", "security"].includes(id));
  v.write = mountWrite(host, v.pack, v.data.manifest.repo.name, unwritten(v.data), true, written);
}

/** Keeps the screen in step with a run of this pack: labels at once, documents as they are written. */
function followRun(v: View, main: HTMLElement, select: () => void): void {
  const write = main.querySelector<HTMLElement>("#write")!;
  let active = !!activeRun(v.pack);
  let written = 0;
  let request = 0;
  const labels = () => {
    main.querySelectorAll<HTMLElement>("button[data-doc]").forEach((b) => {
      const html = docBadge(docStatus(v, b.dataset.doc!));
      const name = docName(v.data, b.dataset.doc!);  // the title arrives with the document
      const label = b.querySelector<HTMLElement>("[data-name]")!;
      if (label.textContent !== name) label.textContent = name;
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
    if (!activeRun(v.pack) && !write.querySelector("form")) mountWriter(v, write);  // an open choice stays
    if (Object.keys(before.documents).join() !== Object.keys(next.documents).join()) return select();
    labels();
    const rewrite = main.querySelector<HTMLElement>("[data-rewrite]");
    if (rewrite && v.doc) drawRewrite(v, rewrite);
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

function evalTab(data: Show, panel: HTMLElement): void {
  const r = data.eval;
  panel.innerHTML = r ? `<p><strong>Score ${Math.round(r.score * 100)}%</strong>: ${r.supported} of ${r.total} questions supported.</p>
    <h3>Unsupported questions</h3><ul>${r.items.filter((i: any) => !(i.citation_match && i.judge === "supported"))
      .map((i: any) => `<li>${esc(i.question)}</li>`).join("") || "<li>None</li>"}</ul>`
    : `<p>No evaluation yet. Ask an agent to run ragpack's eval_check and eval_record, or use your own model.</p>`;
}

export async function renderPack(main: HTMLElement, pack?: string): Promise<void> {
  main.innerHTML = `<div class="page-head"><h1>Pack</h1></div><div class="skeleton"></div>`;
  let data: Show;
  try {
    data = await run<Show>(["show", pack ?? ""]);
  } catch (e) {
    main.innerHTML = `<div class="page-head"><h1>Pack</h1></div>${errorBox((e as Error).message)}`;
    return;
  }
  const tabs = { docs: "Documents", tree: "Folder tree", findings: "Findings", eval: "Evaluation" };
  main.innerHTML = `<div class="page-head"><div><h1>${esc(data.manifest.repo.name)}</h1>
    <p class="muted">Revision ${esc(String(data.manifest.revision.commit ?? "none").slice(0, 10))} · profile ${esc(data.manifest.profile)}</p>
    <div id="location"></div></div></div>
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
    else if (k === "tree") { fresh.innerHTML = `<article class="doc">${renderMarkdown(v.data.documents.tree?.body ?? "", v.data.manifest.files)}</article>`; openLinks(v, fresh); renderMermaid(fresh); }
    else if (k === "findings") mountFindings(fresh, v.pack, v.data.findings, v.data.manifest.skipped_checks ?? []);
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
  mountLocation(main.querySelector<HTMLElement>("#location")!, v.pack, { copy: true });
  select("docs");
  mountWriter(v, main.querySelector<HTMLElement>("#write")!);
  mountRun(main.querySelector<HTMLElement>("#run")!, "pack", v.pack);
  followRun(v, main, () => select(tabShown));
}
