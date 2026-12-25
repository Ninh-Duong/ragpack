// The findings of a pack, grouped by file. Rows of a file are built when it is opened, so long lists stay fast.
import { run } from "./sidecar";
import { announce, errorBox, esc, severityBadge } from "./ui";

export interface Finding {
  id: string; tool: string; type: string; severity: string; path: string; line: number | null; end_line?: number | null;
  rule: string; message: string; fix: string; package?: string; version?: string; advisory?: string; test_file?: boolean;
}
interface Group { path: string; items: Finding[]; test: boolean }

const SEVERITIES = ["critical", "high", "medium", "low", "info"];
/** Names for the built-in secret rules (src/ragpack/redact.py). */
const RULES: Record<string, string> = {
  "generic-secret": "Password, key or token next to its name", "secret-flag": "Password, key or token in a command option or ENV line",
  "xml-secret": "Password, key or token in an XML element", "url-credentials": "User name and password inside a URL",
  "private-key": "Private key", "encoded-private-key": "Private key in Base64", "aws-access-key": "AWS access key",
  "github-token": "GitHub token", "slack-token": "Slack token", "anthropic-key": "Anthropic API key", "openai-key": "OpenAI API key",
  "stripe-key": "Stripe key", "google-api-key": "Google API key", "sendgrid-key": "SendGrid key", jwt: "Signed token (JWT)",
  "npm-token": "npm token", "azure-storage-key": "Azure storage key or signature", "docker-auth": "Docker registry login",
  "scanner-flagged": "Marked by a scanner",
};
const CHECKS: Record<string, string> = { gitleaks: "Gitleaks", semgrep: "Semgrep", "osv-scanner": "OSV-Scanner", sbom: "Package list (SBOM)",
  security: "Security checks", codemap: "Code map", "codemap-symbols": "Symbols of the code map", index: "Search index", redact: "Redact secrets" };
const TYPES: Record<string, string> = { secret: "Secrets", dependency: "Packages", code: "Code" };

const rank = (f: Finding) => (SEVERITIES.indexOf(f.severity) + 1 || SEVERITIES.length + 1);
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
const capital = (s: string) => s[0].toUpperCase() + s.slice(1);

/** Groups with the most severe first, then files that are not tests, then the most findings, then by path. */
function groupByFile(findings: Finding[]): Group[] {
  const groups = new Map<string, Group>();
  for (const f of findings) {
    const g = groups.get(f.path);
    if (g) g.items.push(f);
    else groups.set(f.path, { path: f.path, items: [f], test: !!f.test_file });
  }
  for (const g of groups.values()) g.items.sort((a, b) => rank(a) - rank(b) || (a.line ?? 0) - (b.line ?? 0));
  return [...groups.values()].sort((a, b) => rank(a.items[0]) - rank(b.items[0]) || Number(a.test) - Number(b.test)
    || b.items.length - a.items.length || (a.path < b.path ? -1 : 1));
}

function what(f: Finding): string {
  if (f.type === "dependency") {
    return `<strong>${esc(f.package)} ${esc(f.version)}</strong> <span class="mono">${esc(f.advisory ?? f.rule)}</span>
      <div class="muted">${esc(f.message)}</div>`;
  }
  if (f.type === "secret") {
    const label = Object.hasOwn(RULES, f.rule) ? esc(RULES[f.rule]) : `<span class="mono">${esc(f.rule)}</span>`;
    return label + (f.tool === "builtin" || !f.message ? "" : `<div class="muted">${esc(f.message)}</div>`);
  }
  return `${esc(f.message)}<div class="muted mono">${esc(f.rule)}</div>`;
}

function row(f: Finding, mixed: boolean): string {
  const lines = f.end_line && f.line && f.end_line > f.line ? `lines ${f.line} to ${f.end_line}` : `line ${f.line}`;
  const text = `<div>${mixed ? `${severityBadge(f.severity)} ` : ""}${what(f)}</div>`;
  if (!f.line) return `<li class="no-line">${text}</li>`;
  return `<li><span class="muted num">${lines}</span>${text}
    <button type="button" data-open="${esc(f.path)}:${f.line}" aria-label="Open ${esc(f.path)}, line ${f.line}">Open</button></li>`;
}

/** Rows of one file, then each advice once; findings without a line share one Open button. */
function groupBody(g: Group): string {
  const mixed = g.items[0].severity !== g.items[g.items.length - 1].severity;
  const fixes = new Map(g.items.filter((f) => f.fix).map((f) => [f.fix, f.type]));
  const several = new Set(fixes.values()).size > 1;
  const advice = [...fixes].map(([fix, type]) => `<p class="muted">${several ? `${esc(TYPES[type] ?? capital(type))}: ` : ""}${esc(fix)}</p>`).join("");
  const file = g.items.some((f) => !f.line)
    ? `<button type="button" data-open="${esc(g.path)}:1" aria-label="Open file ${esc(g.path)}">Open file</button>` : "";
  return `<ul class="finding-rows">${g.items.map((f) => row(f, mixed)).join("")}</ul>
    ${advice || file ? `<div class="finding-foot"><div>${advice}</div>${file}</div>` : ""}`;
}

function groupHtml(g: Group, i: number, open: boolean): string {
  return `<details class="finding-group" data-i="${i}" ${open ? "open" : ""}><summary><span class="mono">${esc(g.path)}</span>
    ${g.test ? `<span class="tag plain">test file</span>` : ""}<span class="num">${g.items.length}<span class="sr-only">
    ${g.items.length === 1 ? "finding" : "findings"}, highest severity</span></span>${severityBadge(g.items[0].severity)}</summary>
    <div data-rows>${open ? groupBody(g) : ""}</div></details>`;
}

function reasonText(reason: string): string {
  return reason.replace(/^tool not installed$/, "not installed").replace(/^stopped at the profile time budget/, "stopped when the time limit of the scan profile was reached")
    .replace(/^profile time budget exceeded/, "the time limit of the scan profile was reached");
}

function skippedHtml(skipped: { check: string; reason: string }[]): string {
  if (!skipped.length) return "";
  const items = skipped.map((s) => ({ name: CHECKS[s.check] ?? s.check, reason: reasonText(s.reason) }));
  if (items.every((s) => s.reason.length <= 20)) {
    return `<p class="muted skipped-checks">Checks that did not run: ${esc(items.map((s) => `${s.name} (${s.reason})`).join(", "))}</p>`;
  }
  return `<div class="muted skipped-checks"><p>Checks that did not run or finish:</p>
    <ul>${items.map((s) => `<li>${esc(s.name)}: ${esc(s.reason)}</li>`).join("")}</ul></div>`;
}

export function mountFindings(host: HTMLElement, pack: string, findings: Finding[], skipped: { check: string; reason: string }[]): void {
  if (!findings.length) {
    host.innerHTML = `<p>No findings from the checks that ran.</p>${skippedHtml(skipped)}`;
    return;
  }
  const present = SEVERITIES.filter((s) => findings.some((f) => f.severity === s));
  const button = (key: string, label: string) =>
    `<button type="button" data-sev="${key}">${label} <span class="num" data-count></span></button>`;
  host.innerHTML = `${findings.some((f) => f.type === "secret")
    ? "<p>A secret finding is a suspicion to check. Its value stays hidden, here and from AI.</p>" : ""}
    <div class="row filters" role="group" aria-label="Filter findings">${button("all", "All")}${present.map((s) => button(s, capital(s))).join("")}
      <span class="spacer"></span>${findings.some((f) => f.test_file) ? `<label><input type="checkbox" data-tests> Hide test files</label>` : ""}</div>
    <div class="sticky-error" data-error></div><div data-list></div>${skippedHtml(skipped)}`;
  const list = host.querySelector<HTMLElement>("[data-list]")!;
  const error = host.querySelector<HTMLElement>("[data-error]")!;
  const tests = host.querySelector<HTMLInputElement>("[data-tests]");
  const buttons = [...host.querySelectorAll<HTMLButtonElement>("[data-sev]")];
  const opened = new Set<string>();  // paths; it outlives a filter
  let severity = "all";
  let groups: Group[] = groupByFile(findings);
  if (groups.length === 1) opened.add(groups[0].path);

  const draw = () => {
    const base = tests?.checked ? findings.filter((f) => !f.test_file) : findings;
    for (const b of buttons) {
      const key = b.dataset.sev!;
      const n = key === "all" ? base.length : base.filter((f) => f.severity === key).length;
      b.querySelector("[data-count]")!.textContent = String(n);
      b.setAttribute("aria-pressed", String(key === severity));
      b.hidden = !n && key !== "all" && key !== severity;
    }
    const shown = severity === "all" ? base : base.filter((f) => f.severity === severity);
    groups = groupByFile(shown);
    list.innerHTML = groups.map((g, i) => groupHtml(g, i, opened.has(g.path))).join("")
      || `<div class="card"><p>No finding matches this filter.</p><button type="button" data-reset>Show all findings</button></div>`;
    return shown.length ? `${plural(shown.length, "finding")} in ${plural(groups.length, "file")}` : "No finding matches this filter";
  };

  // "toggle" does not bubble; it also fires for groups that are drawn open.
  list.addEventListener("toggle", (e) => {
    const el = e.target as HTMLDetailsElement;
    if (!el.isConnected || el.dataset.i === undefined) return;
    const g = groups[Number(el.dataset.i)];
    if (!el.open) return void opened.delete(g.path);
    opened.add(g.path);
    const rows = el.querySelector<HTMLElement>("[data-rows]")!;
    if (!rows.firstChild) rows.innerHTML = groupBody(g);
  }, true);
  host.querySelector(".filters")!.addEventListener("click", (e) => {
    const b = (e.target as HTMLElement).closest<HTMLButtonElement>("[data-sev]");
    if (!b) return;
    severity = b.dataset.sev!;
    announce(draw());
  });
  tests?.addEventListener("change", () => announce(draw()));
  let request = 0;
  list.addEventListener("click", async (e) => {
    const t = e.target as HTMLElement;
    if (t.closest("[data-reset]")) {
      severity = "all";
      if (tests) tests.checked = false;
      announce(draw());
      buttons[0].focus();
      return;
    }
    const open = t.closest<HTMLElement>("[data-open]");
    if (!open) return;
    const mine = ++request;
    error.innerHTML = "";
    try {
      await run(["open-citation", pack, open.dataset.open!]);
    } catch (err) {
      const reason = err instanceof Error ? err.message : String(err);
      if (mine === request) error.innerHTML = errorBox(`Could not open ${open.dataset.open}: ${reason}`);
    }
  });
  draw();
}
