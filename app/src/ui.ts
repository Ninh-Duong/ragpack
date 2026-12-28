// Small DOM helpers shared by the screens.

const ICONS: Record<string, string> = {
  repos: '<path d="M3 7h18M3 12h18M3 17h18"/>',
  scan: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  agents: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 9h6v6H9z"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.7 1.7 0 0 0 3 15H3a2 2 0 1 1 0-4h.1A1.7 1.7 0 0 0 4.6 9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.7 1.7 0 0 0 9 4.6V4a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1A1.7 1.7 0 0 0 19.4 9H20a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 2z"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
};

/** Decorative Lucide-style icon; hidden from screen readers (text always accompanies it). */
export function icon(name: string): string {
  return `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] ?? ""}</svg>`;
}

export function esc(text: unknown): string {
  return String(text ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

export function announce(message: string): void {
  const status = document.getElementById("status")!;
  status.textContent = "";
  requestAnimationFrame(() => (status.textContent = message));
}

export function errorBox(message: string): string {
  return `<div class="alert" role="alert">${icon("alert")} ${esc(message)}</div>`;
}

const SEVERITY: Record<string, [string, string]> = {
  critical: ["bad", "alert"], high: ["bad", "alert"], medium: ["warn", "alert"], low: ["info", "check"], info: ["info", "check"],
};

export function severityBadge(sev: string): string {
  const [cls, ic] = SEVERITY[sev] ?? ["info", "check"];
  return `<span class="badge ${cls}">${icon(ic)}${esc(sev[0].toUpperCase() + sev.slice(1))}</span>`;
}

const STATUS: Record<string, [string, string, string]> = {
  "up-to-date": ["ok", "check", "Up to date"], changed: ["warn", "clock", "Changed"], missing: ["bad", "x", "Missing"],
  connected: ["ok", "check", "Connected"], "not-connected": ["info", "x", "Not connected"], "not-found": ["info", "x", "Not found"],
  written: ["ok", "check", "Written"], pending: ["warn", "clock", "Pending"], stale: ["warn", "clock", "Stale"],
  "not-written": ["info", "x", "Not written"], writing: ["info", "clock", "Writing"], failed: ["warn", "alert", "Failed"], skipped: ["info", "x", "Skipped"],
  ready: ["ok", "check", "Ready"], "not-configured": ["warn", "alert", "Not configured"], checking: ["info", "clock", "Checking"],
};

/** `quiet` drops the pill edge and the color, for a state that needs no attention. */
export function statusBadge(status: string, quiet = false): string {
  const [cls, ic, label] = STATUS[status] ?? ["info", "check", status];
  return `<span class="badge ${cls}${quiet ? " quiet" : ""}">${icon(ic)}${esc(label)}</span>`;
}

/** Confirmation dialog; resolves true on confirm. Escape and Cancel resolve false. */
export function confirmDialog(title: string, body: string, confirmLabel: string, extraHtml = ""): Promise<FormData | null> {
  const dlg = document.createElement("dialog");
  dlg.setAttribute("aria-labelledby", "dlg-title");
  dlg.innerHTML = `<form method="dialog"><h2 id="dlg-title">${esc(title)}</h2><p>${esc(body)}</p>${extraHtml}
    <div class="row"><span class="spacer"></span><button value="cancel">Cancel</button>
    <button value="ok" class="danger">${esc(confirmLabel)}</button></div></form>`;
  document.body.append(dlg);
  dlg.showModal();
  return new Promise((resolve) => dlg.addEventListener("close", () => {
    const data = dlg.returnValue === "ok" ? new FormData(dlg.querySelector("form")!) : null;
    dlg.remove();
    resolve(data);
  }));
}
