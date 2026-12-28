import { run } from "../sidecar";
import { mountStorage } from "../storage";
import { announce, errorBox, esc } from "../ui";

interface Settings { provider: string; model: string; ollama_url: string; api_key_set: boolean; github_token_set?: boolean; bitbucket_token_set?: boolean }

export function applyTheme(theme = localStorage.getItem("theme") ?? "system"): void {
  if (theme === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.dataset.theme = theme;
}

async function checkOllama(url: string): Promise<string | null> {
  try {
    const r = await fetch(`${url}/api/tags`);
    return r.ok ? null : `Ollama answered with HTTP ${r.status}.`;
  } catch {
    return `Ollama is not reachable at ${url}. Start Ollama, then check again.`;
  }
}

const PROVIDERS = { none: "None", claude: "Claude API", ollama: "Ollama (local)" };
const EXAMPLES: Record<string, string> = { claude: "claude-opus-5-6", ollama: "llama3.1" };

function modelForm(s: Settings): string {
  return `<h2>Own model</h2>
    <p class="muted">Optional. A model set here can write the documents: choose "Own model" on New scan or on a pack.
      Claude Code needs no setting here.</p>
    <fieldset><legend>Provider</legend>${Object.entries(PROVIDERS).map(([id, label]) =>
      `<label class="row"><input type="radio" name="provider" value="${id}" ${s.provider === id ? "checked" : ""}> ${label}</label>`).join("")}</fieldset>
    <div class="field" data-for="claude"><label for="key">Claude API key</label><input type="password" id="key" autocomplete="off" aria-describedby="key-help">
      <span class="help" id="key-help">Stored in Windows Credential Manager, never in a file.</span>
      <div><button type="button" id="remove-key" class="danger">Remove saved key</button></div></div>
    <div class="field" data-for="ollama"><label for="ollama">Ollama URL</label><input type="text" id="ollama" value="${esc(s.ollama_url)}">
      <div id="ollama-err"></div></div>
    <div class="field" data-for="claude ollama"><label for="model">Model</label><input type="text" id="model" value="${esc(s.model)}" aria-describedby="model-help">
      <span class="help" id="model-help">Leave empty for the default model of the provider.</span></div>
    <button class="primary" type="submit">Save</button><div id="save-msg"></div>`;
}

function mountModel(form: HTMLElement, s: Settings): void {
  form.innerHTML = modelForm(s);
  const $ = <T extends HTMLElement>(sel: string) => form.querySelector<T>(sel)!;
  const [key, model, ollama] = ["#key", "#model", "#ollama"].map((sel) => $<HTMLInputElement>(sel));
  const provider = () => form.querySelector<HTMLInputElement>("input[name=provider]:checked")?.value ?? "none";
  const keySaved = (saved: boolean) => {
    key.value = "";
    key.placeholder = saved ? "A key is saved" : "Paste a key";
    $("#remove-key").hidden = !saved;
  };
  const clear = () => ($("#ollama-err").innerHTML = $("#save-msg").innerHTML = "");
  const showFields = () => {
    form.querySelectorAll<HTMLElement>("[data-for]").forEach((f) => (f.hidden = !f.dataset.for!.split(" ").includes(provider())));
    model.placeholder = EXAMPLES[provider()] ?? "";
  };
  keySaved(s.api_key_set);
  showFields();
  form.addEventListener("change", (e) => {
    if ((e.target as HTMLInputElement).name !== "provider") return;
    clear();
    showFields();
  });
  $("#remove-key").addEventListener("click", async () => {
    clear();
    try {
      await run(["settings", "remove-key"]);
      keySaved(false);
      key.focus();
      announce("API key removed");
    } catch (err) {
      $("#save-msg").innerHTML = errorBox((err as Error).message);
    }
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clear();
    const chosen = provider();
    try {
      // Only the fields on screen are saved, so the values of the other provider stay.
      await run(["settings", "set", "provider", chosen]);
      if (chosen !== "none") await run(["settings", "set", "model", model.value.trim()]);
      let note = "";
      if (chosen === "claude" && key.value) {
        note = ` Key ending in ${(await run<{ last4: string }>(["settings", "set-key"], key.value)).last4} saved.`;
        keySaved(true);
      }
      if (chosen === "ollama") {
        const url = ollama.value.trim();
        await run(["settings", "set", "ollama_url", url]);
        const err = await checkOllama(url);
        if (err) $("#ollama-err").innerHTML = errorBox(err);
      }
      $("#save-msg").innerHTML = `<p>Saved.${esc(note)}</p>`;
      announce(`Settings saved.${note}`);
    } catch (err) {
      $("#save-msg").innerHTML = errorBox((err as Error).message);
    }
  });
}

const HOSTS = { github: "GitHub", bitbucket: "Bitbucket Cloud" };
type Host = keyof typeof HOSTS;

/** Tokens to read review comments. A saved token is never shown. */
function mountTokens(card: HTMLElement, s: Settings): void {
  card.innerHTML = `<h2>Review comments</h2><p class="muted">Optional. With a token, ragpack can read the review comments of a person
      you study on the People tab of a pack. A token that can only read is enough. It is stored in Windows Credential Manager, never in a file.</p>
    ${Object.entries(HOSTS).map(([id, name]) => `<form class="field" data-host="${id}"><label for="token-${id}">${name} token</label>
      <div class="row"><input type="password" id="token-${id}" autocomplete="off"><button type="submit" aria-label="Save ${name} token">Save</button>
      <button type="button" class="danger" aria-label="Remove ${name} token">Remove</button></div><div data-msg></div></form>`).join("")}`;
  card.querySelectorAll<HTMLFormElement>("form").forEach((form) => {
    const host = form.dataset.host as Host;
    const input = form.querySelector("input")!;
    const remove = form.querySelector<HTMLButtonElement>(".danger")!;
    const msg = form.querySelector<HTMLElement>("[data-msg]")!;
    const draw = (saved: boolean) => {
      input.value = "";
      input.placeholder = saved ? "A token is saved" : "Paste a token";
      remove.hidden = !saved;
    };
    const act = async (args: string[], done: string, token?: string) => {
      msg.innerHTML = "";
      try {
        draw((await run<{ set: boolean }>(["settings", ...args, host], token)).set);
        msg.innerHTML = `<p>${done}</p>`;
        announce(`${HOSTS[host]} token: ${done}`);
        input.focus();
      } catch (e) {
        msg.innerHTML = errorBox((e as Error).message);
      }
    };
    draw(!!s[`${host}_token_set`]);
    remove.addEventListener("click", () => act(["remove-token"], "Removed."));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (input.value.trim()) void act(["set-token"], "Saved.", input.value.trim());
    });
  });
}

export async function renderSettings(main: HTMLElement): Promise<void> {
  const theme = localStorage.getItem("theme") ?? "system";
  main.innerHTML = `<div class="page-head"><div><h1>Settings</h1></div></div>
    <div class="stack"><form class="card" id="model-form"><div class="skeleton"></div></form>
    <div class="card" id="tokens" hidden></div>
    <div class="card"><h2>Appearance</h2><div class="field"><label for="theme">Theme</label>
      <select id="theme">${["system", "light", "dark"].map((t) =>
        `<option value="${t}" ${theme === t ? "selected" : ""}>${t[0].toUpperCase() + t.slice(1)}</option>`).join("")}</select></div></div>
    <div id="storage"></div></div>`;
  main.querySelector("#theme")!.addEventListener("change", (e) => {
    const next = (e.target as HTMLSelectElement).value;
    localStorage.setItem("theme", next);
    applyTheme(next);
  });
  const form = main.querySelector<HTMLElement>("#model-form")!;
  mountStorage(main.querySelector<HTMLElement>("#storage")!);
  try {
    const settings = await run<Settings>(["settings"]);
    mountModel(form, settings);
    const tokens = main.querySelector<HTMLElement>("#tokens")!;
    mountTokens(tokens, settings);
    tokens.hidden = false;
  } catch (e) {
    form.innerHTML = `<h2>Own model</h2>${errorBox((e as Error).message)}`;
  }
}
