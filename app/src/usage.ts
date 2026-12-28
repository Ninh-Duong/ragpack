// What is left of an agent's plan, and the models it can list. Read on selection and on Refresh, never polled or stored.
import { run } from "./sidecar";
import { announce, esc, icon } from "./ui";

export interface Limit { name: string; left: number | null; resets_at: string | null }
export interface Model { id: string; name: string; description?: string; efforts: string[] }
export interface Usage { state: string; hint: string; read_at: string; limits: Limit[]; models: Model[] }

const KEEP_MS = 60_000;
const LOW = 20;
const kept = new Map<string, { at: number; usage: Promise<Usage> }>();

/** Usage and models of one profile, kept in memory for a minute. A failure is an unknown usage, never an error. */
export function readUsage(agent: string, profile: string, fresh = false): Promise<Usage> {
  const key = `${agent}\n${profile}`;
  const known = kept.get(key);
  if (known && !fresh && Date.now() - known.at < KEEP_MS) return known.usage;
  const usage = run<Usage>(["usage", agent, `--profile=${profile}`]).catch((e): Usage => {
    if (kept.get(key)?.usage === usage) kept.delete(key);
    return { state: "unknown", hint: e instanceof Error ? e.message : String(e), read_at: "", limits: [], models: [] };
  });
  kept.set(key, { at: Date.now(), usage });
  return usage;
}

function localTime(iso: string): string {
  const time = new Date(iso);
  if (Number.isNaN(time.getTime())) return "";
  const today = time.toDateString() === new Date().toDateString();
  return time.toLocaleString([], today ? { timeStyle: "short" } : { dateStyle: "medium", timeStyle: "short" });
}

function limitRow(l: Limit): string {
  const reset = l.resets_at ? localTime(l.resets_at) : "";
  const known = typeof l.left === "number";
  const left = known ? Math.min(100, Math.max(0, l.left!)) : 0;
  const warning = !known || left >= LOW ? "" : left > 0 ? "Low" : "Limit reached";
  return `<li><span class="usage-name" title="${esc(l.name)}">${esc(l.name)}</span>
    ${known ? `<progress class="${warning ? "low" : ""}" max="100" value="${left}" aria-hidden="true"></progress>` : "<span></span>"}
    <span class="num">${known ? `${left}% left` : "Unknown"}</span>
    <span class="num">${warning ? `<span class="usage-warning">${icon("alert")}${warning}</span> ` : ""}<span class="muted">${
      reset ? `resets ${esc(reset)}` : ""}</span></span></li>`;
}

function usageBody(u: Usage): string {
  if (u.limits.length) return `<ul>${u.limits.map(limitRow).join("")}</ul>${u.hint ? `<p class="muted">${esc(u.hint)}</p>` : ""}`;
  return `<p><strong>Unknown</strong></p><p class="muted">${esc(u.hint || "The agent did not report its usage.")}</p>`;
}

export interface UsagePanel { show: (profile: string) => void }

/** The panel keeps its height in every state, so loading never moves the page. `onRead` gets each answer that still counts. */
export function mountUsage(host: HTMLElement, agent: string, onRead: (u: Usage) => void): UsagePanel {
  host.innerHTML = `<div class="usage" role="group" aria-label="Remaining usage">
    <div class="row"><strong>Remaining usage</strong><span class="muted num" data-when></span><span class="spacer"></span>
      <button type="button" data-refresh>Refresh</button></div>
    <div class="usage-body" data-body></div></div>`;
  const body = host.querySelector<HTMLElement>("[data-body]")!;
  const when = host.querySelector<HTMLElement>("[data-when]")!;
  const refresh = host.querySelector<HTMLButtonElement>("[data-refresh]")!;
  let selected = "";
  let request = 0;
  const load = async (fresh: boolean) => {
    const mine = ++request;
    refresh.setAttribute("aria-disabled", "true");
    when.textContent = "Loading...";
    if (!fresh) body.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>`;
    const usage = await readUsage(agent, selected, fresh);
    if (mine !== request || !host.isConnected) return;  // another profile was selected meanwhile
    refresh.removeAttribute("aria-disabled");
    body.innerHTML = usageBody(usage);
    const time = localTime(usage.read_at);
    when.textContent = time ? `Updated ${time}` : "Not updated";
    const reached = usage.limits.filter((l) => l.left === 0).map((l) => `${l.name}: limit reached`);
    if (fresh || reached.length) announce(reached.join(". ") || (usage.limits.length ? "Usage updated" : "Usage unknown"));
    onRead(usage);
  };
  refresh.addEventListener("click", () => {
    if (!refresh.hasAttribute("aria-disabled")) load(true);
  });
  return {
    show: (profile) => {
      selected = profile;
      load(false);
    },
  };
}
