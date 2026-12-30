// Router: sidebar navigation, focus to the screen heading after each change, theme.
import { getVersion } from "@tauri-apps/api/app";
import { Check, checkError, checks, coreError, coreVersion, defaultWriter, recheck, watchHealth } from "./health";
import { loadSources } from "./sources";
import { errorBox, esc, icon, statusBadge } from "./ui";
import { activeRun, openRun, shortTitle, watchRun } from "./writing";
import { renderRepos } from "./screens/repos";
import { renderScan } from "./screens/scan";
import { renderChat } from "./screens/chat";
import { renderPack } from "./screens/pack";
import { renderAgents } from "./screens/agents";
import { renderSettings, applyTheme } from "./screens/settings";

type Screen = (main: HTMLElement, arg?: string) => Promise<void> | void;

const SCREENS: Record<string, { label: string; icon: string; render: Screen; nav: boolean }> = {
  repos: { label: "Repositories", icon: "repos", render: renderRepos, nav: true },
  scan: { label: "New scan", icon: "scan", render: renderScan, nav: true },
  chat: { label: "Chat", icon: "chat", render: renderChat, nav: true },
  agents: { label: "AI Agents", icon: "agents", render: renderAgents, nav: true },
  settings: { label: "Settings", icon: "settings", render: renderSettings, nav: true },
  pack: { label: "Pack", icon: "repos", render: renderPack, nav: false },
};

let cleanup: (() => void) | undefined;

export function setCleanup(fn: () => void): void {
  cleanup = fn;
}

export async function navigate(name: string, arg?: string): Promise<void> {
  cleanup?.();
  cleanup = undefined;
  const screen = SCREENS[name] ?? SCREENS.repos;
  document.querySelectorAll<HTMLAnchorElement>("#nav a").forEach((a) => {
    if (a.dataset.screen === (screen.nav ? name : "repos")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  const main = document.getElementById("main")!;
  main.innerHTML = "";
  await screen.render(main, arg);
  main.querySelector<HTMLElement>("h1")?.setAttribute("tabindex", "-1");
  main.querySelector<HTMLElement>("h1")?.focus();
}

function buildNav(): void {
  const nav = document.getElementById("nav")!;
  nav.innerHTML = Object.entries(SCREENS)
    .filter(([, s]) => s.nav)
    .map(([key, s]) => `<li><a href="#${key}" data-screen="${key}">${icon(s.icon)}<span>${s.label}</span>${
      key === "agents" ? `<span data-warning hidden>${icon("alert")}<span class="sr-only">, needs attention</span></span>` : ""}</a></li>`)
    .join("");
  nav.addEventListener("click", (e) => {
    const a = (e.target as HTMLElement).closest<HTMLAnchorElement>("a[data-screen]");
    if (!a) return;
    e.preventDefault();
    navigate(a.dataset.screen!);
  });
  const warning = nav.querySelector<HTMLElement>("[data-warning]")!;
  watchHealth(warning, () => (warning.hidden = !brokenDefault()));
}

const brokenDefault = (): Check | undefined => checks().find((c) => c.default && c.state !== "ready");

/** Show the app version; warn when the bundled sidecar is a different version (broken install). */
async function showVersion(): Promise<void> {
  const app = await getVersion().catch(() => "");
  document.getElementById("version")!.textContent = app ? `v${app}` : "version unknown";
  const warning = document.getElementById("core-version")!;
  watchHealth(warning, () => {
    const core = coreVersion();
    warning.hidden = !app || !core || core === app;
    warning.textContent = warning.hidden ? "" : `Core v${core} does not match the app; reinstall ragpack.`;
  });
}

/** Warns about the default agent only; the other agents say it on their own card. */
function showBanner(): void {
  const banner = document.getElementById("banner")!;
  let dismissed = "";
  let shown = "";
  const show = (html: string) => {
    if (html === shown) return;
    if (banner.contains(document.activeElement)) document.getElementById("main")!.focus();
    banner.innerHTML = shown = html;
  };
  const html = () => {
    const broken = brokenDefault();
    const unknown = !broken && checkError() ? `The AI agents could not be checked: ${checkError()}` : "";
    if (!broken && !unknown && defaultWriter() !== "") return "";
    const text = broken ? (broken.hint.includes(broken.name) ? broken.hint : `${broken.name}: ${broken.hint || "not ready."}`)
      : unknown || "No default AI agent. Scans can still run without documents.";
    return `<div class="banner">${icon("alert")}<span>${esc(text)}</span>
      <button type="button" data-agents="${esc(broken?.id)}">${broken ? "View error" : unknown ? "Open AI Agents" : "Set up"}</button>
      <button type="button" class="quiet" data-dismiss>Dismiss</button></div>`;
  };
  banner.addEventListener("click", (e) => {
    const button = (e.target as HTMLElement).closest("button");
    if (button?.dataset.agents !== undefined) navigate("agents", button.dataset.agents);
    if (button?.dataset.dismiss === undefined) return;
    dismissed = shown;
    show("");
  });
  watchHealth(banner, () => {
    const next = html();
    if (!next) dismissed = "";  // a problem that comes back is shown again
    show(next === dismissed ? "" : next);
  });
}

/** The run goes on when its screen is left, so every screen has a way back to it. */
function showRun(): void {
  const link = document.createElement("button");
  link.className = "run-link";
  document.querySelector(".sidebar-foot")!.before(link);
  link.addEventListener("click", () => {
    const r = openRun();
    if (r) navigate(r.kind === "write" ? "pack" : "scan", r.kind === "write" ? r.pack : undefined);
  });
  watchRun(link, () => {
    const r = openRun();
    link.hidden = !r;
    if (r) link.innerHTML = `${icon("clock")}<span class="num">${shortTitle(r)}</span>`;
    const active = activeRun();
    document.title = active ? `${shortTitle(active)} - ragpack` : "ragpack";
  });
}

// ---- Start ----

const START_LIMIT_MS = 5000;
const QUICK_MS = 400;  // a check that is done by then shows no start screen

function startRows(): string {
  const row = (name: string, state: string, text: string) => `<li><strong>${esc(name)}</strong>${state}<span class="muted">${esc(text)}</span></li>`;
  const waiting = statusBadge("checking");
  const agents = checks().map((c) => row(c.name, statusBadge(c.state), c.state === "ready" ? c.profile : c.hint));
  // The version comes last, but an answer about an agent already shows that the core runs.
  return row("ragpack core", coreVersion() || agents.length ? statusBadge("ready") : waiting, coreVersion() ? `v${coreVersion()}` : "")
    + agents.join("") + row("AI agents", waiting, "");
}

function openApp(): void {
  const start = document.getElementById("start-screen");
  if (!start) return;  // already open
  start.remove();
  document.querySelector<HTMLElement>(".app")!.hidden = false;
  showBanner();
  void loadSources();  // after the check of the agents, so that it does not slow the start
  navigate("repos");
}

/** The core cannot run, so no screen would work. */
function showBroken(): void {
  document.getElementById("start-screen")?.remove();
  document.querySelector(".app")!.remove();
  document.body.insertAdjacentHTML("afterbegin", `<main class="start"><h1 tabindex="-1">ragpack cannot start</h1>
    ${errorBox(`The ragpack core does not run: ${coreError()}`)}
    <p>Install ragpack again. Your settings, repository list and packs are kept.</p>
    <button type="button" class="primary">Try again</button></main>`);
  document.querySelector(".start button")!.addEventListener("click", () => location.reload());
  document.querySelector<HTMLElement>(".start h1")!.focus();
}

/** Checks ragpack and the agents, then opens the app; only a broken core keeps it closed. */
async function startApp(): Promise<void> {
  const start = document.getElementById("start-screen")!;
  const list = start.querySelector<HTMLElement>("ul")!;
  start.querySelector("button")!.addEventListener("click", openApp);
  window.setTimeout(() => {
    start.hidden = false;
    start.querySelector<HTMLElement>("h1")!.focus();
  }, QUICK_MS);
  window.setTimeout(openApp, START_LIMIT_MS);
  const checked = recheck();
  watchHealth(list, () => (list.innerHTML = startRows()));
  await checked;
  if (coreError()) showBroken();
  else openApp();
}

buildNav();
showRun();
applyTheme();
showVersion();
startApp();
