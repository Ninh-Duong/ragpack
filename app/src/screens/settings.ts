import { run, runWithInput } from "../sidecar";
import { announce, errorBox, esc } from "../ui";

interface Settings { provider: string; model: string; ollama_url: string; api_key_set: boolean; theme: string }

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

export async function renderSettings(main: HTMLElement): Promise<void> {
  let s: Settings;
  try {
    s = await run<Settings>(["settings"]);
  } catch (e) {
    main.innerHTML = `<h1>Settings</h1>${errorBox((e as Error).message)}`;
    return;
  }
  const radio = (v: string, label: string) => `<label class="row"><input type="radio" name="provider" value="${v}" ${s.provider === v ? "checked" : ""}> ${label}</label>`;
  main.innerHTML = `<h1>Settings</h1>
    <form class="card" id="model-form"><h2>Own model</h2>
      <p class="muted">Optional. By default the agent you connect writes the documents. Set a model here to write them without an agent.</p>
      <fieldset><legend>Provider</legend>${radio("none", "None (use a connected agent)")}${radio("claude", "Claude API")}${radio("ollama", "Ollama (local)")}</fieldset>
      <div class="field"><label for="model">Model</label><input type="text" id="model" value="${esc(s.model)}" placeholder="claude-opus-5-5 or llama3.1">
        <span class="help">Leave empty for the default model of the provider.</span></div>
      <div class="field"><label for="key">Claude API key</label><input type="password" id="key" autocomplete="off"
        placeholder="${s.api_key_set ? "A key is saved" : "Paste a key"}" aria-describedby="key-help">
        <span class="help" id="key-help">Stored in Windows Credential Manager, never in a file.</span>
        ${s.api_key_set ? `<button type="button" id="remove-key" class="danger">Remove saved key</button>` : ""}</div>
      <div class="field"><label for="ollama">Ollama URL</label><input type="text" id="ollama" value="${esc(s.ollama_url)}"><div id="ollama-err"></div></div>
      <button class="primary" type="submit">Save</button><div id="save-msg"></div></form>
    <div class="card" style="margin-top:16px"><h2>Appearance</h2><div class="field"><label for="theme">Theme</label>
      <select id="theme">${["system", "light", "dark"].map((t) => `<option value="${t}" ${(localStorage.getItem("theme") ?? "system") === t ? "selected" : ""}>${t[0].toUpperCase() + t.slice(1)}</option>`).join("")}</select></div></div>`;
  const $ = <T extends HTMLElement>(sel: string) => main.querySelector<T>(sel)!;
  $("#theme").addEventListener("change", (e) => {
    const theme = (e.target as HTMLSelectElement).value;
    localStorage.setItem("theme", theme);
    applyTheme(theme);
  });
  main.querySelector("#remove-key")?.addEventListener("click", async () => {
    await run(["settings", "remove-key"]);
    announce("API key removed");
    renderSettings(main);
  });
  $("#model-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const provider = main.querySelector<HTMLInputElement>("input[name=provider]:checked")!.value;
    try {
      await run(["settings", "set", "provider", provider]);
      await run(["settings", "set", "model", $<HTMLInputElement>("#model").value.trim()]);
      await run(["settings", "set", "ollama_url", $<HTMLInputElement>("#ollama").value.trim()]);
      const key = $<HTMLInputElement>("#key").value;
      let note = "";
      if (key) note = ` Key ending in ${(await runWithInput<{ last4: string }>(["settings", "set-key"], key)).last4} saved.`;
      $("#ollama-err").innerHTML = "";
      if (provider === "ollama") {
        const err = await checkOllama($<HTMLInputElement>("#ollama").value.trim());
        if (err) $("#ollama-err").innerHTML = errorBox(err);
      }
      $("#save-msg").innerHTML = `<p role="status">Saved.${esc(note)}</p>`;
      announce("Settings saved");
    } catch (err) {
      $("#save-msg").innerHTML = errorBox((err as Error).message);
    }
  });
}
