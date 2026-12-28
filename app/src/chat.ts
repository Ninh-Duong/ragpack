// The open chat of each pack and the one question being answered. Both live here and not in the screen, so leaving
// the screen stops nothing. Only Cancel does, or closing the app.
import { watchable } from "./health";
import { stream, Stream } from "./sidecar";
import { loadSources, Source } from "./sources";
import { announce } from "./ui";

export interface Turn {
  question: string; text: string; sources: { path: string; start: number; end: number }[];
  problems: { claim: string; reason: string }[]; searched: string[]; found: boolean;
  source: string; provider: string; model: string; effort: string | null;
  tokens: { input: number; output: number } | null; seconds: number; rating: "right" | "wrong" | null;
}
/** A chat without an id has no answer yet. `draft` is the text of the question box. */
export interface Chat { pack: string; id?: string; turns: Turn[]; draft: string; error: string }
export interface Choice { source: Source; profile?: string; model: string; effort?: string; people: boolean }
export interface Question { chat: Chat; text: string; choice: Choice; steps: string[]; started: number; cancelled: boolean;
  stream?: Stream; giveUp?: () => void }

export const MAX_QUESTION = 4000;
const KILL_WAIT_MS = 5000;
const STEPS: Record<string, string> = { sent: "Question sent, waiting for the model", search: "Searching", related: "Looking up links of",
  read: "Reading", doc: "Reading the document", findings: "Reading the findings", people: "Reading who knows what",
  writing: "Writing the answer", checking: "Checking the sources", correcting: "Correcting the answer" };
const DETAILED = ["search", "related", "read", "doc"];

const open = new Map<string, Chat>();
let asking: Question | undefined;
const views = watchable();
/** Calls fn now and after every change of a question or its chat, for as long as el is in the page. */
export const watchChat = views.watch;
export const activeQuestion = () => asking;

export function openChat(pack: string, chat?: Pick<Chat, "id" | "turns">): Chat {
  if (chat || !open.has(pack)) open.set(pack, { pack, turns: [], draft: open.get(pack)?.draft ?? "", error: "", ...chat });
  return open.get(pack)!;
}

/** Makes the chat of the running question the open one of its pack, and returns that pack. */
export function showQuestion(): string | undefined {
  if (asking) open.set(asking.chat.pack, asking.chat);
  return asking?.chat.pack;
}

/** What the agent does, in words; undefined for a step this app does not know. */
function stepText(e: { kind: string; text?: string }): string | undefined {
  const label = STEPS[e.kind];
  return label && e.text && DETAILED.includes(e.kind) ? `${label}: ${e.text}` : label;
}

function args(chat: Chat, c: Choice): string[] {
  const options = { source: c.source.id, profile: c.profile, model: c.model || undefined, effort: c.effort, chat: chat.id };
  return ["chat", chat.pack, ...Object.entries(options).filter(([, v]) => v !== undefined).map(([k, v]) => `--${k}=${v}`),
    ...(c.people ? ["--people"] : [])];
}

/** ASCII only, so that the encoding of the console does not matter. */
const line = (question: string) => JSON.stringify({ question })
  .replace(/[\u0080-\uffff]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);

/** Runs the command to its end; the answer, or an error with the reason. */
async function answer(q: Question): Promise<any> {
  let result: any;
  let error = "";
  const gone = new Promise<void>((resolve) => (q.giveUp = resolve));
  q.stream = await stream(args(q.chat, q.choice), (obj) => {
    if (obj.event === "answer") result = obj;
    else if (obj.error) error = String(obj.error);
    else if (obj.event === "step") {
      const text = stepText(obj);
      if (text && text !== q.steps.at(-1)) q.steps.push(text);
      views.changed();
    }
  }, line(q.text));
  if (q.cancelled) kill(q);  // cancelled while it was starting
  await Promise.race([q.stream.done, gone]);
  if (!result) throw new Error(error || "The chat stopped without an answer.");
  return result;
}

export async function ask(chat: Chat, text: string, choice: Choice): Promise<void> {
  if (asking) return;
  const q: Question = asking = { chat, text, choice, steps: [], started: Date.now(), cancelled: false };
  Object.assign(chat, { draft: "", error: "" });
  views.changed();
  try {
    const { event: _, chat_id, turn, ...rest } = await answer(q);
    chat.id = chat_id;
    chat.turns[turn ?? chat.turns.length] = { ...rest, question: rest.question ?? text };
    announce(`${rest.found === false ? "Not in this repository. " : "Answer: "}${rest.text}`);
  } catch (e) {
    chat.draft = text;
    if (q.cancelled) announce("Cancelled. The question is back in the box.");
    else {
      chat.error = e instanceof Error ? e.message : String(e);
      void loadSources(choice.source.id);  // it may have signed out or reached its limit
    }
  }
  asking = undefined;
  views.changed();
}

function kill(q: Question): void {
  q.stream?.child.kill().catch(() => {});  // it may have ended already
  window.setTimeout(() => q.giveUp?.(), KILL_WAIT_MS);  // a leftover child process can delay the close event
}

export function cancelQuestion(): void {
  if (!asking || asking.cancelled) return;
  asking.cancelled = true;
  if (asking.stream) kill(asking);
  views.changed();
}

// A reloaded page forgets the question, so it must not leave the process behind.
window.addEventListener("pagehide", () => void asking?.stream?.child.kill());
