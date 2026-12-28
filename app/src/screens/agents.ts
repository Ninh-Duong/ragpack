import { checkError, checkOf, recheck, watchHealth } from "../health";
import { navigate } from "../main";
import { Agent, AgentValues, loadAgents, mountAgentFields } from "../picker";
import { run } from "../sidecar";
import { announce, errorBox, esc, statusBadge } from "../ui";
import { readUsage } from "../usage";

const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

// ---- Writing defaults ----

const WRITERS: Record<string, [string, string]> = { "claude-code": ["Claude Code", "The agent on this computer writes the documents."],
  "own-model": ["Own model", "Claude API or Ollama, as set in Settings."], none: ["Scan only", "Write no documents."] };
const STEPS: Record<string, string> = { program: "Find the program", version: "Check the version", profile: "Find the default profile",
  "sign-in": "Check the sign-in", model: "Find the default model" };

/** Radio cards that save the default agent at once. */
function mountDefault(host: HTMLElement, chosen: string): void {
  host.innerHTML = `<fieldset aria-describedby="default-msg"><legend>Default agent</legend><div class="radio-cards">${
    Object.entries(WRITERS).map(([id, [name, about]]) => `<div class="radio-card">
      <input type="radio" name="default-agent" id="d-${id}" value="${id}" ${id === chosen ? "checked" : ""}>
      <label class="card" for="d-${id}"><strong>${name}</strong><div class="muted">${about}</div></label></div>`).join("")}</div>
    <div id="default-msg">${chosen ? "" : `<p class="muted">Not chosen yet.</p>`}</div></fieldset>`;
  const msg = host.querySelector<HTMLElement>("#default-msg")!;
  let saved = chosen;
  let queue = Promise.resolve();
  const save = async (id: string) => {
    const input = (value: string) => host.querySelector<HTMLInputElement>(`#d-${value}`);
    const isLast = () => input(id)!.checked;  // arrow keys select every card on the way
    if (!isLast()) return;
    try {
      await run(["settings", "set", "writer", id]);
      saved = id;
      if (!isLast()) return;
      msg.innerHTML = `<p class="muted">Saved. ${WRITERS[id][0]} is the default.</p>`;
      announce(`Default agent saved: ${WRITERS[id][0]}`);
      void recheck();
    } catch (e) {
      msg.innerHTML = errorBox(`The default agent was not saved: ${reason(e)}`);
      input(id)!.checked = false;
      if (saved) input(saved)!.checked = true;
    }
  };
  host.addEventListener("change", (e) => {
    const id = (e.target as HTMLInputElement).value;
    queue = queue.then(() => save(id));
  });
}

/** The error of a check as text, for the card and for "Copy log". */
function checkLog(id: string): { facts: [string, string][]; log: string } {
  const c = checkOf(id)!;
  const facts: [string, string][] = [["Failed step", STEPS[c.step] ?? c.step], ["Exit code", c.exit_code === null ? "" : String(c.exit_code)],
    ["Time", new Date(c.time).toLocaleString()], ["How to fix it", c.hint]];
  return { facts: facts.filter(([, text]) => text), log: (c.log ?? []).join("\n") };
}

/** Status of an agent and, after a failed check, its error log. It follows every new check. */
function mountStatus(card: HTMLElement, id: string): void {
  const host = card.querySelector<HTMLElement>("[data-status]")!;
  host.innerHTML = `<div data-state></div><div class="row" data-actions hidden><button type="button" data-copy>Copy log</button>
    <button type="button" data-check>Check again</button><span class="muted" data-copied></span></div>`;
  const $ = <T extends HTMLElement>(sel: string) => host.querySelector<T>(sel)!;
  const check = $<HTMLButtonElement>("[data-check]");
  $("[data-copy]").addEventListener("click", async () => {
    const { facts, log } = checkLog(id);
    const text = [...facts.map(([name, value]) => `${name}: ${value}`), log].filter(Boolean).join("\n");
    const said = await navigator.clipboard.writeText(text).then(() => "Copied", () => "Could not copy. Select the text instead.");
    $("[data-copied]").textContent = said;
    announce(said);
  });
  check.addEventListener("click", async () => {
    if (check.hasAttribute("aria-disabled")) return;
    check.setAttribute("aria-disabled", "true");
    announce("Checking the agents");
    await recheck();
    check.removeAttribute("aria-disabled");
    const failed = !$("[data-actions]").hidden;
    announce(checkError() || (failed ? "The check failed again" : "The agent is ready"));
    if (!failed && document.activeElement === document.body) card.querySelector<HTMLElement>("h3")!.focus();
  });
  watchHealth(host, () => {
    const c = checkOf(id);
    const failed = !!c && c.state !== "ready";
    const { facts, log } = failed ? checkLog(id) : { facts: [], log: "" };
    $("[data-copied]").textContent = "";
    $("[data-state]").innerHTML = `<div class="row">${statusBadge(c?.state ?? (checkError() ? "failed" : "checking"))}
      <span class="muted">${esc([c?.profile, c?.version && `version ${c.version}`].filter(Boolean).join(", "))}</span></div>
      ${!c && checkError() ? errorBox(checkError()) : ""}
      ${failed ? `<dl class="check-log">${facts.map(([name, text]) => `<dt>${name}</dt><dd>${esc(text)}</dd>`).join("")}</dl>
        ${log ? `<pre class="check-output" tabindex="0" aria-label="Error log">${esc(log)}</pre>` : ""}` : ""}`;
    $("[data-actions]").hidden = !failed && !(!c && checkError());
    $("[data-copy]").hidden = !failed;
  });
}

function mountAgentCard(card: HTMLElement, agent: Agent): void {
  card.innerHTML = `<h3 tabindex="-1">${esc(agent.name)}</h3><div data-status></div><form><div data-fields></div>
    <div class="row"><button type="submit" aria-describedby="save-${esc(agent.id)}">Save</button><span id="save-${esc(agent.id)}" data-msg></span></div></form>`;
  const msg = card.querySelector<HTMLElement>("[data-msg]")!;
  const save = card.querySelector<HTMLButtonElement>("[type=submit]")!;
  const picks: Partial<AgentValues> = {};
  let shown: string | undefined;
  const loadModels = async () => {
    const { profile } = fields.value();
    if (profile === shown || fields.problem()) return;
    shown = profile;
    const { models } = await readUsage(agent.id, profile);
    if (profile === shown && card.isConnected) fields.setModels(models);
  };
  const fields = mountAgentFields(card.querySelector<HTMLElement>("[data-fields]")!, agent, picks, (settled) => {
    if (!settled) return;
    msg.textContent = "";
    void loadModels();
  }, true);
  void loadModels();
  mountStatus(card, agent.id);
  card.querySelector("form")!.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (save.hasAttribute("aria-disabled")) return;
    msg.innerHTML = fields.problem() ? errorBox(fields.problem()) : "";
    if (fields.problem()) return;
    const v = fields.value();
    save.setAttribute("aria-disabled", "true");
    try {
      await run(["agents", "set", agent.id, `--profile=${v.profile}`, `--model=${v.model}`, `--light=${v.light ?? ""}`,
        ...(v.effort ? [`--effort=${v.effort}`] : [])]);
      msg.textContent = "Saved. New runs start with these values.";
      announce(`${agent.name}: defaults saved`);
      void recheck();
    } catch (err) {
      if (fields.refused(reason(err))) msg.textContent = "Not saved.";
      else msg.innerHTML = errorBox(`Not saved: ${reason(err)}`);
    } finally {
      save.removeAttribute("aria-disabled");
    }
  });
}

async function mountDefaults(host: HTMLElement): Promise<void> {
  host.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`;
  try {
    const [{ writer }, agents] = await Promise.all([run<{ writer: string }>(["settings"]), loadAgents()]);
    host.innerHTML = `<div class="card" data-default></div>${agents.map((a) => `<div class="card agent-card" data-agent="${esc(a.id)}"></div>`).join("")}
      <div class="card agent-card"><h3>Own model</h3><p class="muted">Provider, model and key are in Settings.</p>
        <button type="button" data-settings>Open Settings</button></div>`;
    mountDefault(host.querySelector<HTMLElement>("[data-default]")!, writer);
    host.querySelectorAll<HTMLElement>("[data-agent]").forEach((card, i) => mountAgentCard(card, agents[i]));
    host.querySelector("[data-settings]")!.addEventListener("click", () => navigate("settings"));
  } catch (e) {
    host.innerHTML = `${errorBox(`Could not load the defaults: ${reason(e)}`)}<button type="button" data-retry>Try again</button>`;
    host.querySelector("[data-retry]")!.addEventListener("click", () => mountDefaults(host));
  }
}

// ---- Connect to an AI chat ----

interface Client { client: string; config_path: string; status: string; error?: string }
const NAMES: Record<string, string> = { "claude-code": "Claude Code", "claude-desktop": "Claude Desktop",
  codex: "Codex", antigravity: "Antigravity" };

function card(c: Client): string {
  const connected = c.status === "connected";
  const notFound = c.status === "not-found";
  return `<div class="card"><h3>${esc(NAMES[c.client] ?? c.client)}</h3>
    <p>${statusBadge(c.status)}</p>
    <p class="muted mono">${esc(c.config_path)}</p>
    ${c.error ? errorBox(c.error) : ""}
    <button data-client="${esc(c.client)}" data-action="${connected ? "disconnect" : "connect"}" ${notFound ? "disabled aria-describedby=\"nf-" + esc(c.client) + "\"" : ""}
      aria-label="${connected ? "Disconnect" : "Connect"} ${esc(NAMES[c.client] ?? c.client)}">${connected ? "Disconnect" : "Connect"}</button>
    ${notFound ? `<p class="muted" id="nf-${esc(c.client)}">Not installed on this computer.</p>` : ""}</div>`;
}

function connectHtml(): string {
  return `<div class="row"><h2>Connect to your AI chat</h2><span class="tag plain">Optional</span></div>
    <p class="muted">Let an AI client search your packs from its own chat; scanning and writing do not need this.
      Only the ragpack entry in the client's configuration changes, and a backup is kept. Restart the client afterwards.</p>
    <div id="msg"></div><div class="cards" id="cards"><div class="skeleton"></div><div class="skeleton"></div></div>`;
}

/** `agent` is the agent whose error is asked for. */
export async function renderAgents(main: HTMLElement, agent?: string): Promise<void> {
  main.innerHTML = `<div class="page-head"><h1>AI Agents</h1></div>
    <section><h2>Writing defaults</h2><p class="muted">New scan and Write documents start with these choices; you can change them for each run.</p>
      <div class="stack" id="defaults"></div></section>
    <section>${connectHtml()}</section>`;
  void mountDefaults(main.querySelector<HTMLElement>("#defaults")!).then(() => {
    if (agent) main.querySelector<HTMLElement>(`[data-agent="${CSS.escape(agent)}"] h3`)?.focus();
  });
  const cards = main.querySelector<HTMLElement>("#cards")!;
  const refresh = async () => {
    try {
      cards.innerHTML = (await run<Client[]>(["clients"])).map(card).join("");
    } catch (e) {
      cards.innerHTML = errorBox((e as Error).message);
    }
  };
  cards.addEventListener("click", async (e) => {
    const btn = (e.target as HTMLElement).closest<HTMLButtonElement>("button[data-client]");
    if (!btn) return;
    btn.disabled = true;
    const msg = main.querySelector<HTMLElement>("#msg")!;
    try {
      const r = await run<{ client: string; status: string }>([btn.dataset.action!, btn.dataset.client!]);
      const text = `${NAMES[r.client] ?? r.client} ${r.status === "connected" ? "connected" : "disconnected"}. Restart the client to apply.`;
      msg.innerHTML = `<div class="alert info">${esc(text)}</div>`;
      announce(text);
    } catch (err) {
      msg.innerHTML = errorBox((err as Error).message);
    }
    await refresh();
    // The cards are new, so the focus goes back to the button of the same client.
    if (document.activeElement === document.body) cards.querySelector<HTMLElement>(`[data-client="${btn.dataset.client}"]`)?.focus();
  });
  await refresh();
}
