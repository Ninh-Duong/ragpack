// Who answers in the chat: source, account, model and effort.
import { Choice } from "./chat";
import { Agent, AgentFields, AgentValues, mountAgentFields } from "./picker";
import { loadSources, Source, sources, sourcesError, sourcesLoading, watchSources } from "./sources";
import { announce, errorBox, esc, statusBadge } from "./ui";

export interface Recent { source: string; profile?: string; model: string; effort: string | null }
export interface SourcePicker {
  value: () => Omit<Choice, "people"> | undefined;
  /** What is missing before a question can be sent, or "". */
  problem: () => string;
  /** The choice in a few words, for example "Claude Code, sonnet, low". */
  summary: () => string;
}
interface Picks { source?: string; agents: Record<string, Partial<AgentValues>> }
interface State { picks: Picks; shown?: string; fields?: AgentFields }

const picksByPack = new Map<string, Picks>();  // kept while the app runs
const ready = (s?: Source) => s?.state === "ready";

function card(s: Source, checked: boolean): string {
  const id = `source-${esc(s.id)}`;
  return `<div class="radio-card"><input type="radio" name="source" id="${id}" value="${esc(s.id)}" ${checked ? "checked" : ""} ${ready(s) ? "" : "disabled"}>
    <label class="card" for="${id}"><strong>${esc(s.name)}</strong><div>${statusBadge(ready(s) ? "connected" : s.state)}</div>
    ${[ready(s) ? "" : s.hint, s.note].filter(Boolean).map((text) => `<div class="muted">${esc(text)}</div>`).join("")}</label></div>`;
}

/** The source in the shape of the writing agents. The newest chat of the pack gives the first account, model and effort. */
function asAgent(s: Source, recent?: Recent): Agent {
  const usable = s.profiles.filter((p) => p.signed_in !== false);
  const first = !s.models.length || s.models.some((m) => !m.id || m.id === "default") ? "" : s.models[0].id;
  const last = recent?.source === s.id ? recent : undefined;
  return { id: s.id, name: s.name, provider: s.provider, single_account: !s.profiles.length, profiles: s.profiles,
    defaults: { profile: (usable.find((p) => p.path === last?.profile) ?? usable.find((p) => !p.path) ?? usable[0])?.path ?? "", model: last?.model || first, effort: last?.effort || "low" } };
}

/** The source of the newest chat, else the first one that is ready. */
function preselect(picks: Picks, recent?: Recent): void {
  const wanted = sources().find((s) => s.id === recent?.source);
  if (picks.source || (recent && !wanted && sourcesLoading())) return;
  picks.source = (ready(wanted) ? wanted : sources().find(ready))?.id;
}

function mountFields(host: HTMLElement, state: State, recent: Recent | undefined, onChange: () => void): void {
  const source = sources().find((s) => s.id === state.picks.source);
  if (source && source.id !== state.shown) {
    state.shown = source.id;
    state.fields = mountAgentFields(host, asAgent(source, recent), (state.picks.agents[source.id] ??= {}), onChange);
    if (!source.profiles.length) host.querySelector(".single-account")!.parentElement!.remove();
  }
  if (source) state.fields!.setModels(source.models);
}

function drawCards(host: HTMLElement, picks: Picks): void {
  const html = (sourcesError() ? errorBox(`Could not check the sources: ${sourcesError()}`) : "")
    + sources().map((s) => card(s, s.id === picks.source)).join("");
  if (host.dataset.html === html) return;  // keeps the focus
  const focused = host.contains(document.activeElement) ? document.activeElement!.id : "";
  host.innerHTML = host.dataset.html = html;
  if (focused) document.getElementById(focused)?.focus();
}

function pickerValue(state: State): SourcePicker {
  const source = () => sources().find((s) => s.id === state.picks.source);
  const problem = () => {
    const s = source();
    if (!s) return sourcesLoading() ? "Checking who can answer..." : "No source is ready. Open \"Who answers\" to see why.";
    return ready(s) ? state.fields!.problem() : `${s.name} is not ready. ${s.hint}`;
  };
  return {
    problem,
    summary: () => {
      const v = state.fields?.value();
      return source() && v ? [source()!.name, v.model || "default model", v.effort].filter(Boolean).join(", ") : "";
    },
    value: () => {
      if (problem()) return undefined;
      const { profile, model, effort } = state.fields!.value();
      return { source: source()!, profile: source()!.profiles.length ? profile : undefined, model, effort };
    },
  };
}

export function mountSources(host: HTMLElement, pack: string, recent: Recent | undefined, onChange: () => void): SourcePicker {
  if (!picksByPack.has(pack)) picksByPack.set(pack, { agents: {} });
  const state: State = { picks: picksByPack.get(pack)! };
  host.innerHTML = `<fieldset><legend class="sr-only">Who answers?</legend><div class="radio-cards" data-cards></div>
    <div class="row picker-foot"><span class="muted" data-state></span><span class="spacer"></span>
      <button type="button" data-check>Check again</button></div><div data-fields></div></fieldset>`;
  const $ = <T extends HTMLElement>(sel: string) => host.querySelector<T>(sel)!;
  const check = $<HTMLButtonElement>("[data-check]");
  const draw = () => {
    preselect(state.picks, recent);
    drawCards($("[data-cards]"), state.picks);
    mountFields($("[data-fields]"), state, recent, onChange);
    $("[data-state]").textContent = sourcesLoading() ? "Checking the sources..." : "No prompt is sent to check a source.";
    check.toggleAttribute("aria-disabled", false);
    if (sourcesLoading()) check.setAttribute("aria-disabled", "true");
    onChange();
  };
  $("[data-cards]").addEventListener("change", (e) => {
    state.picks.source = (e.target as HTMLInputElement).value;
    draw();
  });
  check.addEventListener("click", async () => {
    if (sourcesLoading()) return;
    announce("Checking the sources");
    await loadSources();
    announce(sourcesError() || sources().map((s) => `${s.name}: ${ready(s) ? "connected" : s.state.replace("-", " ")}`).join(", "));
  });
  const picker = pickerValue(state);
  watchSources(host, draw);
  return picker;
}
