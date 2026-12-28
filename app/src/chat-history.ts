// The earlier chats of a pack: open, continue, delete.
import { activeQuestion, Chat, openChat, showQuestion, Turn } from "./chat";
import { run } from "./sidecar";
import { announce, confirmDialog, errorBox, esc } from "./ui";

interface Summary { id: string; title: string; updated_at: string; turns: number; source: string; profile?: string; model: string; effort: string | null }
export interface History { load: () => Promise<Summary[]> }

const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

function rows(chats: Summary[], open?: string): string {
  if (!chats.length) return `<p class="muted">No earlier chats.</p>`;
  return `<ul class="chat-list">${chats.map((c) => `<li>
    <button type="button" class="quiet" data-open="${esc(c.id)}" ${c.id === open ? `aria-current="true"` : ""}><span>${esc(c.title)}</span></button>
    <span class="muted num">${esc(new Date(c.updated_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }))}, ${c.turns} question${c.turns === 1 ? "" : "s"}</span>
    <button type="button" class="quiet danger" data-delete="${esc(c.id)}" aria-label="Delete ${esc(c.title)}">Delete</button></li>`).join("")}</ul>
    <button type="button" class="danger" data-delete-all>Delete all chats</button>`;
}

/** Asks, then deletes one chat or, without `one`, all of the pack. False when the user cancelled. */
async function remove(pack: string, open: Chat, one?: Summary): Promise<boolean> {
  const busy = activeQuestion()?.chat;
  if (busy?.pack === pack && (!one || busy.id === one.id)) throw new Error("A question is running in this chat. Cancel it first.");
  const form = one ? await confirmDialog("Delete this chat?", `"${one.title}" and its ratings are deleted.`, "Delete")
    : await confirmDialog("Delete all chats?", "All chats about this repository and their ratings are deleted.", "Delete all");
  if (!form) return false;
  await run(["chats", pack, ...(one ? ["--delete", one.id] : ["--delete-all"])]);
  if (!one || one.id === open.id) openChat(pack, { turns: [] });
  return true;
}

/** `opened` is called when another chat, or a new one, became the open chat of the pack. */
export function mountHistory(host: HTMLElement, pack: string, opened: () => void): History {
  host.innerHTML = `<summary>Earlier chats <span class="num" data-count></span></summary><div data-msg></div><div data-list></div>`;
  const list = host.querySelector<HTMLElement>("[data-list]")!;
  const msg = host.querySelector<HTMLElement>("[data-msg]")!;
  let chats: Summary[] = [];
  const load = async () => {
    msg.innerHTML = "";
    try {
      chats = await run<Summary[]>(["chats", pack]);
      host.querySelector("[data-count]")!.textContent = `(${chats.length})`;
      list.innerHTML = rows(chats, openChat(pack).id);
    } catch (e) {
      msg.innerHTML = errorBox(`Could not load the chats: ${reason(e)}`);
    }
    return chats;
  };
  const act = async (button: HTMLButtonElement) => {
    const { open, delete: id } = button.dataset;
    if (open) {
      const { turns } = await run<{ turns: Turn[] }>(["chats", pack, "--show", open]);
      if (!host.isConnected) return;
      const asked = activeQuestion()?.chat;
      if (asked?.pack === pack && asked.id === open) showQuestion();
      else openChat(pack, { id: open, turns });
    } else {
      const i = chats.findIndex((c) => c.id === id);
      const before = openChat(pack);
      if (!(await remove(pack, before, chats[i]))) return;
      await load();
      announce(id ? "Chat deleted" : "All chats deleted");
      (list.querySelectorAll<HTMLElement>("[data-delete]")[Math.min(i, chats.length - 1)] ?? host.querySelector("summary")!).focus();
      if (openChat(pack) === before) return;
    }
    opened();
  };
  list.addEventListener("click", (e) => {
    const button = (e.target as HTMLElement).closest("button");
    if (!button) return;
    msg.innerHTML = "";
    act(button).catch((err) => (msg.innerHTML = errorBox(reason(err))));
  });
  return { load };
}
