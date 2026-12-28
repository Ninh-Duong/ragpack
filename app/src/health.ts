// The check of ragpack and the AI agents: one shared result for the start screen, the banner, the sidebar and the agent cards.
// It is kept in memory only, and nothing polls: the app start, "Check again", saved defaults and stopped runs ask for it.
import { run, stream } from "./sidecar";

export interface Check { id: string; name: string; state: string; default: boolean; profile: string; version: string;
  usage: string; step: string; hint: string; log: string[]; exit_code: number | null; time: string }

/** Views that are updated for as long as their element is in the page. */
export function watchable() {
  const watchers = new Set<{ el: HTMLElement; fn: () => void }>();
  return {
    watch(el: HTMLElement, fn: () => void): void {
      watchers.add({ el, fn });
      fn();
    },
    changed(): void {
      for (const w of watchers) {
        if (w.el.isConnected) w.fn();
        else watchers.delete(w);
      }
    },
  };
}

const views = watchable();
let results: Check[] = [];
let core: string | undefined;
let chosen: string | undefined;
let problem = "";
let dead = "";
let running: Promise<void> | undefined;
let queued: Promise<void> | undefined;

export const checks = (): Check[] => results;
export const checkOf = (id: string): Check | undefined => results.find((c) => c.id === id);
/** Calls fn now and after every change of the results, for as long as el is in the page. */
export const watchHealth = views.watch;

/** The version of the ragpack core, once it answered. */
export const coreVersion = () => core;
/** Why the ragpack core cannot run at all, or "". */
export const coreError = () => dead;
/** Why the last check itself failed, or "". Earlier results stay. */
export const checkError = () => problem;
/** The saved default writer: "" when there is none, undefined while it is not known. */
export const defaultWriter = () => chosen;

function onLine(obj: any): void {
  if (obj.event === "check") {
    const { event: _, ...check } = obj;
    results = results.some((c) => c.id === check.id) ? results.map((c) => (c.id === check.id ? check : c)) : [...results, check];
  } else if (obj.error) {
    problem = String(obj.error);
  } else if (Array.isArray(obj.checks)) {
    results = obj.checks;
    core = obj.version;
    chosen = obj.default ?? "";
  }
  views.changed();
}

async function check(): Promise<void> {
  let complete = false;
  problem = dead = "";
  try {
    const s = await stream(["health", "--progress"], (obj) => {
      complete ||= Array.isArray(obj.checks);
      onLine(obj);
    });
    await s.done;
    if (!complete) problem ||= "The check ended without a result.";
  } catch (e) {
    problem = e instanceof Error ? e.message : String(e);
  }
  // Only a core that does not even give its version is broken; a failed check is no reason to stop the app.
  if (!complete) {
    await run<{ version: string }>(["version"]).then((r) => (core = r.version),
      (e) => (dead = e instanceof Error ? e.message : String(e)));
  }
  views.changed();
}

/** One check at a time. A call during a check waits for it and checks again, because the settings may have changed. */
export function recheck(): Promise<void> {
  if (!running) return (running = check().finally(() => (running = undefined)));
  return (queued ??= running.then(() => {
    queued = undefined;
    return recheck();
  }));
}
