// Router: sidebar navigation, focus to the screen heading after each change, theme.
import { getVersion } from "@tauri-apps/api/app";
import { run } from "./sidecar";
import { icon } from "./ui";
import { renderRepos } from "./screens/repos";
import { renderScan } from "./screens/scan";
import { renderPack } from "./screens/pack";
import { renderAgents } from "./screens/agents";
import { renderSettings, applyTheme } from "./screens/settings";

type Screen = (main: HTMLElement, arg?: string) => Promise<void> | void;

const SCREENS: Record<string, { label: string; icon: string; render: Screen; nav: boolean }> = {
  repos: { label: "Repositories", icon: "repos", render: renderRepos, nav: true },
  scan: { label: "New scan", icon: "scan", render: renderScan, nav: true },
  agents: { label: "Agents", icon: "agents", render: renderAgents, nav: true },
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
    .map(([key, s]) => `<li><a href="#${key}" data-screen="${key}">${icon(s.icon)}<span>${s.label}</span></a></li>`)
    .join("");
  nav.addEventListener("click", (e) => {
    const a = (e.target as HTMLElement).closest<HTMLAnchorElement>("a[data-screen]");
    if (!a) return;
    e.preventDefault();
    navigate(a.dataset.screen!);
  });
}

/** Show the app version; warn when the bundled sidecar is a different version (broken install). */
async function showVersion(): Promise<void> {
  const el = document.getElementById("version")!;
  try {
    const app = await getVersion();
    const { version: core } = await run<{ version: string }>(["version"]);
    el.textContent = `v${app}`;
    if (core !== app) {
      el.insertAdjacentHTML("afterend", `<div class="badge warn" role="alert">Core v${core} does not match the app; reinstall ragpack.</div>`);
    }
  } catch {
    el.textContent = "version unknown";
  }
}

buildNav();
applyTheme();
showVersion();
navigate("repos");
