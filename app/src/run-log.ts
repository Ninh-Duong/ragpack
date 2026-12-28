// The process log of a run: fixed sentences made from progress events, in memory only.
import { announce, esc, icon } from "./ui";

export interface Step { stage: string; item: string; step: string; done?: number | null; total?: number | null }
interface Line { key: string; step: string; time: string; stage: string; text: string; bad: boolean }
export type RunLog = Line[];

const MAX_LINES = 500;
const FEEDBACK_MS = 2000;
const STAGES: Record<string, string> = { scan: "Scan", write: "Write", index: "Index" };
const CHECKS = ["gitleaks", "osv-scanner", "semgrep"];
const CHECK_STEPS: Record<string, string> = { running: "running", ok: "done", skipped: "skipped",
  reused: "result of the last scan used" };
const DOC_STEPS: Record<string, string> = { preparing: "collecting the files", sent: "sent, waiting for the model",
  receiving: "receiving the text", checking: "checking the citations",
  correcting: "citations not accepted, waiting for a correction", written: "written", failed: "failed", skipped: "skipped" };

const counts = (e: Step) => (e.total ? ` ${Number(e.done ?? 0)} of ${Number(e.total)}` : "");

/** The sentence for a step, or undefined for one this app does not know: unknown text is never shown. */
export function sentence(e: Step): string | undefined {
  if (e.stage === "write" && e.step === "sent" && e.total) return `${e.item}: sent ${Number(e.total)} files, waiting for the model`;
  if (e.stage === "write") return DOC_STEPS[e.step] && `${e.item}: ${DOC_STEPS[e.step]}`;
  if (e.item === "files" && e.step === "reading") return `Reading files${counts(e)}`;
  if (e.item === "files" && e.step === "ok") return `Files read${e.total ? `: ${Number(e.total)}` : ""}`;
  if (e.item === "vectors" && e.step === "running") return `Preparing the search${counts(e)}`;
  if (e.item === "vectors" && e.step === "ok") return "Search ready";
  if (e.item === "vectors" && e.step === "skipped") return "Search not prepared: the time budget is used up";
  return CHECKS.includes(e.item) && CHECK_STEPS[e.step] ? `${e.item}: ${CHECK_STEPS[e.step]}${counts(e)}` : undefined;
}

export function note(log: RunLog, stage: string, text: string, bad = false, key = "", step = ""): void {
  log.push({ key, step, time: new Date().toTimeString().slice(0, 8), stage: STAGES[stage] ?? "", text, bad });
  if (log.length > MAX_LINES) log.shift();
}

/** Adds the step. A repeated step of an item, such as a file count, updates its line. */
export function noteStep(log: RunLog, e: Step): void {
  const text = sentence(e);
  if (!text) return;
  const key = `${e.stage}/${e.item}`;
  const last = log.filter((l) => l.key === key).at(-1);
  if (last?.step === e.step) last.text = text;
  else note(log, e.stage, text, e.step === "failed", key, e.step);
}

const plain = (l: Line) => `${l.time}  ${l.stage.padEnd(5)}  ${l.bad ? "Error: " : ""}${l.text}`;

async function copy(button: HTMLButtonElement, log: RunLog, list: HTMLElement): Promise<void> {
  let text = "Copied";
  try {
    await navigator.clipboard.writeText(log.map(plain).join("\n"));
  } catch {
    getSelection()?.selectAllChildren(list);
    text = "Press Ctrl+C";
  }
  button.textContent = text;
  announce(text === "Copied" ? "Process log copied" : "The process log is selected. Press Ctrl+C");
  window.setTimeout(() => (button.textContent = "Copy log"), FEEDBACK_MS);
}

function row(l: Line): HTMLElement {
  const li = document.createElement("li");
  li.className = l.bad ? "bad" : "";
  li.innerHTML = `<span>${l.time}</span><span>${esc(l.stage)}</span><span>${l.bad ? `${icon("alert")}Error: ` : ""}<span data-text>${esc(l.text)}</span></span>`;
  return li;
}

/** The log as one element that can move between views, and a function that brings it up to date. */
export function logView(log: RunLog): { el: HTMLDetailsElement; sync: () => void } {
  const el = document.createElement("details");
  el.open = true;
  el.className = "run-log";
  el.innerHTML = `<summary>Process log</summary><div class="log-box" tabindex="0" role="region" aria-label="Process log"><ol></ol></div>
    <button type="button">Copy log</button>`;
  const box = el.querySelector<HTMLElement>(".log-box")!;
  const list = el.querySelector("ol")!;
  const rows: { line: Line; li: HTMLElement; text: string }[] = [];
  let follow = true;
  const sync = () => {
    while (rows.length && rows[0].line !== log[0]) rows.shift()!.li.remove();
    for (const r of rows) {
      if (r.text !== r.line.text) r.li.querySelector("[data-text]")!.textContent = r.text = r.line.text;
    }
    for (const line of log.slice(rows.length)) {
      const li = row(line);
      list.append(li);
      rows.push({ line, li, text: line.text });
    }
    if (follow) box.scrollTop = box.scrollHeight;
  };
  // A closed log has no height and says nothing about where the user was.
  box.addEventListener("scroll", () => {
    if (box.clientHeight) follow = box.scrollHeight - box.scrollTop - box.clientHeight < 8;
  });
  el.addEventListener("toggle", sync);
  const button = el.querySelector("button")!;
  button.addEventListener("click", () => copy(button, log, list));
  return { el, sync };
}
