// Who writes the documents, and with which account, model and effort: the choice that New scan and Write documents show
// before every run. A change here is for that run only; the defaults are saved on the AI Agents tab.
import { open } from "@tauri-apps/plugin-dialog";
import { run } from "./sidecar";
import { announce, errorBox, esc, icon, statusBadge } from "./ui";
import { Model, mountUsage } from "./usage";

// ---- Writers and agents ----

export interface Writer { id: string; name: string; state: string; hint?: string }
/** What a run is started with. An omitted value means the saved default. */
export interface Selection { writer: Writer; profile?: string; model?: string; effort?: string; light?: string; docs?: string[] }
interface WriterSettings { writer?: string; provider?: string; model?: string; ollama_url?: string }
export interface Profile { path: string; name: string; signed_in: boolean | null }
/** `light` is the model for module pages; "" means the same model. */
export interface AgentValues { profile: string; model: string; effort: string; light?: string }
export interface Agent { id: string; name: string; provider: string; single_account: boolean; profiles: Profile[]; defaults: AgentValues }
export interface Choice { writers: Writer[]; settings: WriterSettings; agents: Agent[]; error?: string }

export const SCAN_ONLY: Writer = { id: "none", name: "Scan only", state: "ready" };
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

export const loadAgents = async () => (await run<{ default: string; agents: Agent[] }>(["agents"])).agents;

/** Writer states, agents and the saved defaults; without the states only a scan is possible. */
export async function loadChoice(): Promise<Choice> {
  let error: string | undefined;
  const agents = loadAgents().catch((e): Agent[] => {
    error = `Could not load the agent profiles, so the saved defaults are used: ${reason(e)}`;
    return [];
  });
  try {
    const [writers, settings] = await Promise.all([run<Writer[]>(["writers"]), run<WriterSettings>(["settings"])]);
    return { writers, settings, agents: await agents, error };
  } catch (e) {
    return { writers: [SCAN_ONLY], settings: {}, agents: [], error: `Could not check the writers: ${reason(e)}` };
  }
}

/** Ready, or an agent whose default profile is the only problem: another profile can be chosen for the run. */
function usable(w: Writer, agents: Agent[]): boolean {
  const agent = agents.find((a) => a.id === w.id);
  return w.state === "ready" || (w.state === "not-configured" && !!agent
    && agent.profiles.some((p) => p.path !== agent.defaults.profile && p.signed_in !== false));
}

/** Ollama on this computer; its cloud models (names ending in "cloud") still run on ollama.com. */
function staysLocal(s: WriterSettings): boolean {
  try {
    const host = new URL(s.ollama_url ?? "").hostname;
    return /^(localhost|127(\.\d+){3}|\[::1\])$/.test(host) && !/[:-]cloud$/.test(s.model ?? "");
  } catch {
    return false;
  }
}

function privacyNote(w: Writer, c: Choice): string {
  const s = c.settings;
  if (w.id === "none") return "No code leaves this computer.";
  if (w.id !== "own-model") {
    const provider = c.agents.find((a) => a.id === w.id)?.provider ?? (w.id === "claude-code" ? "Anthropic" : "");
    return `Redacted code is sent to the provider of ${w.name}${provider ? ` (normally ${provider})` : ""} and uses your plan.`;
  }
  if (s.provider === "claude") return "Redacted code is sent to Anthropic and is charged to your API key.";
  return staysLocal(s) ? "Redacted code goes to Ollama on this computer and does not leave it."
    : `Redacted code is sent to the provider behind Ollama at ${s.ollama_url ?? "the URL in Settings"} and uses your account there.`;
}

function about(w: Writer, s: WriterSettings): string {
  if (w.id === "none") return "Write no documents now. You can do it later from the pack.";
  if (w.id === "claude-code") return "The Claude Code installed on this computer writes the documents.";
  if (w.id !== "own-model") return "";
  if (w.state !== "ready") return "Claude API or Ollama, as set in Settings.";
  return `${s.provider === "claude" ? "Claude API" : "Ollama"}, ${s.model || "default model"}.`;
}

// ---- Account profile, model and effort ----

const OTHER = "*other";  // "*" is not possible in a folder name
const EFFORTS = ["low", "medium", "high", "xhigh", "max"];
const MODEL = /^[A-Za-z0-9][A-Za-z0-9._:/@[\]-]{0,199}$/;  // what the core accepts
const FALLBACK_MODELS = ["opus", "sonnet", "haiku", "fable"];
let mounted = 0;  // a scan form and a write form can be in the page together, so ids get a number

const folderName = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() ?? path;
const option = (value: string, label: string, title = value) => `<option value="${esc(value)}" title="${esc(title)}">${esc(label)}</option>`;

function profileOptions(agent: Agent, chosen: string): string {
  const signedIn = (p: Profile) => p.signed_in === null ? "sign-in unknown" : p.signed_in ? "signed in" : "not signed in";
  const known = agent.profiles.map((p) => option(p.path, `${p.path ? p.name : "Default account"} (${signedIn(p)})`));
  if (!agent.profiles.some((p) => p.path === "")) known.unshift(option("", "Default account"));
  if (chosen && !agent.profiles.some((p) => p.path === chosen)) known.push(option(chosen, `${folderName(chosen)} (not in the list)`));
  return known.join("") + option(OTHER, "Other folder...", "");
}

const isDefault = (m: Model) => !m.id || m.id === "default";

function modelOptions(agent: Agent, models: Model[], chosen: string, none = "Default"): string {
  const listed = models.filter((m) => !isDefault(m));
  const names = agent.id === "claude-code" ? FALLBACK_MODELS : [];
  const all = listed.length ? listed.map((m) => ({ id: m.id, name: m.name || m.id })) : names.map((id) => ({ id, name: id }));
  if (chosen && !all.some((m) => m.id === chosen)) all.push({ id: chosen, name: chosen });
  return option("", none) + all.map((m) => option(m.id, m.name)).join("") + option(OTHER, "Other...", "");
}

/** The efforts of a model; undefined when the agent did not list the model. */
function effortsOf(models: Model[], chosen: string): string[] | undefined {
  const model = models.find((m) => (chosen ? m.id === chosen : isDefault(m)));
  return model && EFFORTS.filter((e) => model.efforts.includes(e));
}

/** The efforts to choose from. Only Claude Code takes an effort for a model that it did not list. */
const offeredEfforts = (s: FieldsState, chosen: string) => effortsOf(s.models, chosen) ?? (s.agent.id === "claude-code" ? EFFORTS : []);

const modelProblem = (name: string) => !name ? "Type a model name" : MODEL.test(name) ? "" : "This is not a model name";

/** The wanted effort, or the nearest lower one of the model, or its lowest. */
const fitEffort = (wanted: string, efforts: string[]) =>
  EFFORTS.slice(0, EFFORTS.indexOf(wanted) + 1).reverse().find((e) => efforts.includes(e)) ?? efforts[0];

function fieldsHtml(id: string, single: boolean, light: boolean): string {
  const field = (key: string, label: string, typed: string) => `<div class="field"><label for="${id}-${key}">${label}</label>
    <select id="${id}-${key}" data-select="${key}" aria-describedby="${id}-${key}-note"></select>
    ${typed ? `<div class="row" data-other="${key}" hidden><input type="text" class="mono" data-typed="${key}" aria-label="${typed}"
      aria-describedby="${id}-${key}-note">${key === "profile" ? `<button type="button" data-browse>${icon("folder")}Browse</button>` : ""}</div>` : ""}
    <span class="help" id="${id}-${key}-note" data-note="${key}"></span></div>`;
  const account = single ? `<div class="field"><strong>Account profile</strong><span class="single-account">Current account</span></div>`
    : field("profile", "Account profile", "Folder of the account profile");
  return `<div class="agent-fields">${account}${field("model", "Model", "Model name")}${field("effort", "Effort", "")}${
    light ? field("light", "Model for module pages", "Model name for module pages") : ""}</div>`;
}

export interface AgentFields {
  /** `effort` is missing when the model does not use one. */
  value: () => { profile: string; model: string; effort?: string; light?: string };
  problem: () => string;
  setModels: (models: Model[]) => void;
  /** Shows a refusal of the chosen profile folder at its field; false when `message` is about something else. */
  refused: (message: string) => boolean;
}

interface FieldsState { refusal: string; agent: Agent; picks: Partial<AgentValues>; light: boolean;
  typing: { profile: boolean; model: boolean; light: boolean }; models: Model[] }

const valuesOf = (s: FieldsState): AgentValues => ({ ...s.agent.defaults, ...s.picks });

function fieldsValue(s: FieldsState): ReturnType<AgentFields["value"]> {
  const v = valuesOf(s);
  const efforts = offeredEfforts(s, v.model);
  return { ...v, effort: efforts.length ? fitEffort(v.effort, efforts) : undefined, light: s.light ? v.light ?? "" : undefined };
}

function drawFields(host: HTMLElement, s: FieldsState): void {
  const v = valuesOf(s);
  const { effort } = fieldsValue(s);
  const fill = (key: keyof AgentValues, options: string, chosen: string) => {
    const select = host.querySelector<HTMLSelectElement>(`[data-select=${key}]`);
    if (!select) return;  // an agent with one account has no profile field
    if (select.dataset.options !== options) select.innerHTML = select.dataset.options = options;  // keeps an open list
    select.value = chosen;
  };
  const note = (key: keyof AgentValues, html: string) => {
    const el = host.querySelector(`[data-note=${key}]`);
    if (el) el.innerHTML = html;
  };
  fill("profile", profileOptions(s.agent, s.typing.profile ? "" : v.profile), s.typing.profile ? OTHER : v.profile);
  fill("model", modelOptions(s.agent, s.models, s.typing.model ? "" : v.model), s.typing.model ? OTHER : v.model);
  const light = v.light ?? "";
  fill("light", modelOptions(s.agent, s.models, s.typing.light ? "" : light, "Same as Model"), s.typing.light ? OTHER : light);
  const efforts = offeredEfforts(s, v.model);
  fill("effort", efforts.length ? efforts.map((e) => option(e, e)).join("") : option("", effortsOf(s.models, v.model) ? "Not used by this model" : "Default"), effort ?? "");
  host.querySelector<HTMLSelectElement>("[data-select=effort]")!.disabled = !efforts.length;
  for (const key of ["profile", "model", "light"] as const) host.querySelector(`[data-other=${key}]`)?.toggleAttribute("hidden", !s.typing[key]);
  const signedOut = s.agent.profiles.find((p) => p.path === v.profile)?.signed_in === false;
  note("profile", s.refusal ? errorBox(s.refusal) : s.typing.profile && !v.profile ? "Type the path of the profile folder or browse to it." : signedOut
    ? `<span class="usage-warning">${icon("alert")}Not signed in.</span> Choose another profile, or sign in to this one first.` : "");
  note("model", s.typing.model ? esc(modelProblem(v.model)) : "");
  note("light", s.typing.light ? esc(modelProblem(light)) : "A light model for these pages uses less of your plan.");
  note("effort", effort && effort !== v.effort ? esc(`This model has no effort "${v.effort}", so "${effort}" is used.`) : "");
}

/** Writes what the user changes to the picks; `changed` is told whether the value is complete. */
function listenToFields(box: HTMLElement, state: FieldsState, changed: (settled: boolean) => void): void {
  const { agent, picks } = state;
  const typed = (key: string) => box.querySelector<HTMLInputElement>(`[data-typed=${key}]`)!;
  box.addEventListener("change", (e) => {
    const target = e.target as HTMLSelectElement;
    const key = target.dataset.select as keyof AgentValues | undefined;
    if (key) {
      if (key !== "effort") state.typing[key] = target.value === OTHER;
      picks[key] = target.value === OTHER ? typed(key).value.trim() : target.value;
    }
    changed(true);
  });
  box.addEventListener("input", (e) => {  // at once: Start must not stay disabled until the field is left
    const key = (e.target as HTMLElement).dataset.typed as "profile" | "model" | "light" | undefined;
    if (!key) return;
    picks[key] = typed(key).value.trim();
    changed(false);
  });
  box.querySelector("[data-browse]")?.addEventListener("click", async () => {
    const dir = await open({ directory: true, title: `Choose a profile folder of ${agent.name}` });
    if (typeof dir !== "string") return;
    typed("profile").value = picks.profile = dir;
    changed(true);
  });
}

/** The fields, filled from `picks`, else from the saved defaults. What the user changes is written to `picks`.
    `settled` is false while a name is still being typed. `light` adds the model for module pages. */
export function mountAgentFields(host: HTMLElement, agent: Agent, picks: Partial<AgentValues>, onChange: (settled: boolean) => void,
  light = false): AgentFields {
  host.innerHTML = fieldsHtml(`agent-${++mounted}`, agent.single_account, light);
  const box = host.firstElementChild as HTMLElement;
  const state: FieldsState = { refusal: "", agent, picks, light, typing: { profile: false, model: false, light: false }, models: [] };
  const changed = (settled: boolean) => {
    if (settled) state.refusal = "";
    drawFields(box, state);
    onChange(settled);
  };
  listenToFields(box, state, changed);
  drawFields(box, state);
  return {
    value: () => fieldsValue(state),
    problem: () => {
      const v = valuesOf(state);
      return state.typing.profile && !v.profile ? "Choose the profile folder" : (state.typing.model && modelProblem(v.model))
        || (state.typing.light && modelProblem(v.light ?? "")) || "";
    },
    setModels: (models) => {
      state.models = models;
      changed(false);
    },
    refused: (message) => {
      if (!valuesOf(state).profile || !/^the profile (must|folder)/i.test(message)) return false;
      state.refusal = message;
      drawFields(box, state);
      box.querySelector<HTMLElement>(state.typing.profile ? "[data-typed=profile]" : "[data-select=profile]")?.focus();
      return true;
    },
  };
}

// ---- The choice before a run ----

interface Picks { writer?: string; agents: Record<string, Partial<AgentValues>> }
const session = new Map<string, Picks>();  // what the user picked per form; it outlives "Check again" and leaving the screen

/** After a start: a change applied to that run only, so the next form starts with the defaults. */
export const forgetPicks = (key: string) => void session.delete(key);

function picksOf(key: string): Picks {
  if (!session.has(key)) session.set(key, { agents: {} });
  return session.get(key)!;
}

function writerCard(id: string, w: Writer, c: Choice, checked: boolean): string {
  const enabled = usable(w, c.agents);
  const text = w.state === "ready" ? "" : enabled ? "The default profile cannot be used. Choose another one for this run." : w.hint ?? "";
  return `<div class="radio-card">
    <input type="radio" name="${id}" id="${id}-${esc(w.id)}" value="${esc(w.id)}" ${checked ? "checked" : ""} ${enabled ? "" : "disabled"}>
    <label class="card" for="${id}-${esc(w.id)}"><strong>${esc(w.id === "none" ? SCAN_ONLY.name : w.name)}</strong>
      ${w.id === "claude-code" ? `<div><span class="tag">Recommended</span></div>` : ""}
      <div class="muted">${esc(about(w, c.settings))}</div>
      ${w.id === "none" ? "" : `<div>${statusBadge(w.state)}</div>`}
      ${text ? `<div>${esc(text)}</div>` : ""}</label></div>`;
}

/** The fields and the usage of the selected agent. */
function mountAgent(host: HTMLElement, agent: Agent, picks: Picks, onChange: () => void, light: boolean): AgentFields {
  host.innerHTML = `<div></div><div></div>`;
  let shown: string | undefined;
  const fields = mountAgentFields(host.children[0] as HTMLElement, agent, (picks.agents[agent.id] ??= {}), (settled) => {
    if (settled) showUsage();
    onChange();
  }, light);
  const usage = mountUsage(host.children[1] as HTMLElement, agent.id, (u) => fields.setModels(u.models));
  const showUsage = () => {
    const { profile } = fields.value();
    if (profile === shown || fields.problem()) return;
    shown = profile;
    usage.show(profile);
  };
  showUsage();
  return fields;
}

/** The writer to start with: the user's pick, else the default when it is ready, else "Scan only". */
function preselect(c: Choice, shown: Writer[], picks: Picks): Writer | undefined {
  return shown.find((w) => w.id === picks.writer && usable(w, c.agents))
    ?? shown.find((w) => w.id === c.settings.writer && w.state === "ready") ?? shown.find((w) => w.id === "none");
}

export interface Picker {
  /** Without documents; undefined while something is missing, which `problem` names. */
  value: () => Selection | undefined;
  problem: () => string;
  /** The choice in a few words, for example "Claude Code, sonnet, low". */
  summary: () => string;
  /** See AgentFields. */
  refused: (message: string) => boolean;
  focus: () => void;
}

interface PickerState { loaded?: Choice; fields?: AgentFields; writer?: Writer }

function pickerValue(s: PickerState): Omit<Picker, "focus"> {
  const problem = () => !s.loaded ? "Checking which writers are ready..." : !s.writer ? "Choose a writer" : s.fields?.problem() ?? "";
  return {
    problem,
    refused: (message) => s.fields?.refused(message) ?? false,
    value: () => (problem() ? undefined : { writer: s.writer!, ...s.fields?.value() }),
    summary: () => {
      const v = s.fields?.value();
      return !s.writer ? "" : [s.writer.name, ...(v ? [v.model || "default model", v.effort ?? "", v.light && `${v.light} for modules`] : [])].filter(Boolean).join(", ");
    },
  };
}

function noteOf(s: PickerState, picks: Picks): string {
  const c = s.loaded!;
  const last = c.writers.find((w) => w.id === c.settings.writer);
  const missed = last && last.state !== "ready" && !picks.writer ? `${last.name} is your default but is not ready. ` : "";
  return missed + (s.writer ? privacyNote(s.writer, c) : "Choose a writer to continue.");
}

/** Radio cards for the writers, then the fields of the selected agent. `scanOnly` adds "Scan only".
    `key` names the form whose picks are remembered. `study` asks who studies a person, so there are no module pages. */
export function mountPicker(host: HTMLElement, key: string, scanOnly: boolean, choice: Promise<Choice>, onChange: () => void,
  study = false): Picker {
  const id = `writer-${++mounted}`;
  const picks = picksOf(key);
  const state: PickerState = {};
  host.innerHTML = `<fieldset><legend>${study ? "Who writes the handover?" : "Who writes the documents?"}</legend>
    <div class="radio-cards" data-cards><p class="muted">Checking which writers are ready...</p></div>
    <div class="row picker-foot"><span class="muted" data-note></span><span class="spacer"></span>
      <button type="button" data-check>Check again</button></div><div data-agent></div></fieldset>`;
  const $ = <T extends HTMLElement>(sel: string) => host.querySelector<T>(sel)!;
  const cards = $("[data-cards]");
  const check = $<HTMLButtonElement>("[data-check]");
  const select = (writer: Writer | undefined) => {
    state.writer = writer;
    state.fields = undefined;
    $("[data-agent]").innerHTML = "";
    const agent = state.loaded!.agents.find((a) => a.id === writer?.id);
    if (agent) state.fields = mountAgent($("[data-agent]"), agent, picks, onChange, !study);
    $("[data-note]").textContent = noteOf(state, picks);
    onChange();
  };
  const load = async (next: Promise<Choice>) => {
    check.setAttribute("aria-disabled", "true");
    const c = state.loaded = await next;
    const shown = c.writers.filter((w) => scanOnly || w.id !== "none");
    const pick = preselect(c, shown, picks);
    cards.innerHTML = (c.error ? errorBox(c.error) : "") + shown.map((w) => writerCard(id, w, c, w === pick)).join("");
    check.removeAttribute("aria-disabled");
    select(pick);
  };
  cards.addEventListener("change", (e) => {
    picks.writer = (e.target as HTMLInputElement).value;
    select(state.loaded!.writers.find((w) => w.id === picks.writer));
    announce(noteOf(state, picks));
  });
  check.addEventListener("click", async () => {
    if (check.hasAttribute("aria-disabled")) return;
    announce("Checking the writers");
    await load(loadChoice());
    const states = state.loaded!.writers.filter((w) => w.id !== "none").map((w) => `${w.name}: ${w.state.replace("-", " ")}`);
    announce(state.loaded!.error ?? states.join(", "));
  });
  load(choice);
  return { ...pickerValue(state), focus: () => (cards.querySelector<HTMLElement>("input:checked, input:enabled") ?? check).focus() };
}
