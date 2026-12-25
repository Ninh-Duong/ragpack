import { run } from "../sidecar";
import { announce, errorBox, esc, statusBadge } from "../ui";

interface Client { client: string; config_path: string; status: string; error?: string }
const NAMES: Record<string, string> = { "claude-code": "Claude Code", "claude-desktop": "Claude Desktop",
  codex: "Codex", antigravity: "Antigravity" };

function card(c: Client): string {
  const connected = c.status === "connected";
  const notFound = c.status === "not-found";
  return `<div class="card"><h2>${esc(NAMES[c.client] ?? c.client)}</h2>
    <p>${statusBadge(c.status)}</p>
    <p class="muted mono">${esc(c.config_path)}</p>
    ${c.error ? errorBox(c.error) : ""}
    <button data-client="${esc(c.client)}" data-action="${connected ? "disconnect" : "connect"}" ${notFound ? "disabled aria-describedby=\"nf-" + esc(c.client) + "\"" : ""}
      class="${connected ? "" : "primary"}">${connected ? "Disconnect" : "Connect"}</button>
    ${notFound ? `<p class="muted" id="nf-${esc(c.client)}">Not installed on this computer.</p>` : ""}</div>`;
}

export async function renderAgents(main: HTMLElement): Promise<void> {
  main.innerHTML = `<h1>Agents</h1>
    <p class="muted">Connect ragpack's MCP server to an AI client. Only the ragpack entry in its configuration is changed,
      and a backup is kept. Restart the client afterwards.</p>
    <p class="muted">Connect a client to let it search your packs from its own chat. ragpack does not need this to write documents:
      choose the writer on New scan, or use Write documents on a pack.</p><div id="msg"></div><div class="cards" id="cards"></div>`;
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
      msg.innerHTML = `<div class="card" role="status">${esc(NAMES[r.client])}: ${r.status === "connected" ? "connected" : "disconnected"}. Restart the client to apply.</div>`;
      announce(`${NAMES[r.client]} ${r.status}`);
    } catch (err) {
      msg.innerHTML = errorBox((err as Error).message);
    }
    await refresh();
  });
  await refresh();
}
