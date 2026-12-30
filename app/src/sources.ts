// The sources of models that can answer in the chat: one shared result, kept in memory. Checking them sends no prompt.
import { watchable } from "./health";
import { Profile } from "./picker";
import { stream } from "./sidecar";
import { Model } from "./usage";

export interface Source { id: string; name: string; provider: string; state: string; hint: string; note: string;
  profiles: Profile[]; models: Model[] }

const views = watchable();
let results: Source[] = [];
let problem = "";
let running: Promise<void> | undefined;

/** Those that may be offered, in the order of their answers. */
export const sources = (): Source[] => results.filter((s) => s.state !== "hidden");
export const sourcesError = () => problem;
export const sourcesLoading = () => !!running;
/** Calls fn now and after every change, for as long as el is in the page. */
export const watchSources = views.watch;

function keep(source: Source): void {
  results = results.some((s) => s.id === source.id) ? results.map((s) => (s.id === source.id ? source : s)) : [...results, source];
}

async function load(only?: string): Promise<void> {
  let complete = false;
  problem = "";
  try {
    const s = await stream(["sources", ...(only ? ["--only", only] : []), "--progress"], (obj) => {
      complete ||= Array.isArray(obj.sources);
      if (obj.event === "source") {
        const { event: _, ...source } = obj;
        keep(source);
      } else if (complete) obj.sources.forEach(keep);
      else if (obj.error) problem = String(obj.error);
      views.changed();
    });
    await s.done;
    if (!complete) problem ||= "The check ended without a result.";
  } catch (e) {
    problem = e instanceof Error ? e.message : String(e);
  }
}

/** Checks all sources, or only one. One check at a time; a call during a check gets that one. */
export function loadSources(only?: string): Promise<void> {
  running ??= load(only).finally(() => {
    running = undefined;
    views.changed();
  });
  views.changed();
  return running;
}
