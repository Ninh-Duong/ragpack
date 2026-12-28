import { activeQuestion, ask, cancelQuestion, Chat, MAX_QUESTION, openChat, Question, showQuestion, watchChat } from "../chat";
import { mountHistory } from "../chat-history";
import { mountSources, SourcePicker } from "../chat-source";
import { addTurn, rate } from "../chat-turn";
import { navigate } from "../main";
import { run } from "../sidecar";
import { errorBox, esc, icon } from "../ui";
import { clock } from "../writing";

interface Repo { path: string; name: string; pack: string }

const COUNT_FROM = MAX_QUESTION * 0.9;
const NEAR_END = 120;
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));
let lastPack = "";

function shell(): string {
  return `<div class="sticky-error" data-error></div>
    <details class="card" data-who><summary>Who answers: <span data-choice></span></summary><div data-sources><div class="skeleton"></div></div></details>
    <details class="card" data-history></details>
    <div data-turns></div><section data-running aria-label="Question in progress"></section>
    <form class="ask"><div data-failed></div>
      <label for="question"><strong>Your question</strong> <span class="muted">Enter sends, Shift+Enter starts a new line.</span></label>
      <textarea id="question" rows="2" maxlength="${MAX_QUESTION}" aria-describedby="ask-note"></textarea>
      <div class="row"><label class="row"><input type="checkbox" data-people> Use data about people</label>
        <span class="muted num" data-length></span><span class="spacer"></span>
        <button type="button" data-cancel>Cancel</button><button type="submit" class="primary">Send</button></div>
      <p class="muted" id="ask-note"><span data-asked></span> <button type="button" data-show>Show it</button></p></form>`;
}

function runningHtml(q: Question): string {
  const steps = q.steps.map((s, i) => `<li>${icon(i === q.steps.length - 1 ? "clock" : "check")}<span>${esc(s)}</span></li>`);
  return `<article class="turn"><h2 class="question">${esc(q.text)}</h2>
    <ul class="stages">${steps.join("") || `<li>${icon("clock")}<span>Starting</span></li>`}</ul>
    <p class="muted num">${q.cancelled ? "Cancelling... " : ""}Elapsed <span data-elapsed>${clock(Date.now() - q.started)}</span></p></article>`;
}

/** Why no question can be sent now, or who gets it. */
function noteText(chat: Chat, picker: SourcePicker | undefined, people: boolean): string {
  const q = activeQuestion();
  if (q && q.chat !== chat) return "ragpack is answering a question in another chat. One question at a time.";
  const problem = picker?.problem() ?? "Loading the chats...";
  const source = q?.choice.source ?? picker?.value()?.source;
  if (!source) return problem;
  return `Your question and redacted code go to ${source.provider || source.name}${source.name !== source.provider ? ` through ${source.name}` : ""}.${
    people || q?.choice.people ? " Data about people goes there too." : ""}`;
}

/** Everything of one pack; a new chat or pack replaces what is shown, never the running question. */
class ChatView {
  private $ = <T extends HTMLElement>(sel: string) => this.body.querySelector<T>(sel)!;
  private shown?: Chat;
  private turns = 0;
  private running?: Question;
  private picker?: SourcePicker;
  private box: HTMLTextAreaElement;
  private people: HTMLInputElement;
  private history: ReturnType<typeof mountHistory>;

  constructor(private body: HTMLElement, private pack: string) {
    body.innerHTML = shell();
    this.box = this.$("#question");
    this.people = this.$("[data-people]");
    this.history = mountHistory(this.$("[data-history]"), pack, () => {
      this.opened();
      this.$<HTMLDetailsElement>("[data-history]").open = false;
    });
    this.listen();
    watchChat(body, () => this.draw());
    requestAnimationFrame(() => this.toEnd());  // after the focus went to the title
    void this.loadSources();
    const timer = window.setInterval(() => (body.isConnected ? this.tick() : window.clearInterval(timer)), 1000);
  }

  private async loadSources(): Promise<void> {
    const chats = await this.history.load();
    if (!this.body.isConnected) return;
    this.$<HTMLDetailsElement>("[data-who]").open = !chats.length && !activeQuestion();
    this.picker = mountSources(this.$("[data-sources]"), this.pack, chats[0], () => this.drawForm());
    this.drawForm();
  }

  private tick(): void {
    const el = this.body.querySelector("[data-elapsed]");
    if (el && this.running) el.textContent = clock(Date.now() - this.running.started);
  }

  /** Brings the running question or the last answer into view. */
  private toEnd(): void {
    const last = this.running ? this.$("[data-running] li:last-child") : this.$("[data-turns]").lastElementChild;
    last?.scrollIntoView({ block: this.running ? "nearest" : "start" });
  }

  /** Another chat is shown now; the switch for data about people is off again. */
  opened(): void {
    this.people.checked = false;
    this.draw();
    this.box.focus({ preventScroll: true });
    this.toEnd();
  }

  private send(): void {
    const value = this.picker?.value();
    const text = this.box.value.trim();
    if (!value || !text || activeQuestion()) return;
    this.$<HTMLDetailsElement>("[data-who]").open = false;
    void ask(openChat(this.pack), text, { ...value, people: this.people.checked });
    this.box.focus({ preventScroll: true });
    this.toEnd();
  }

  private listen(): void {
    this.box.addEventListener("input", () => {
      openChat(this.pack).draft = this.box.value;
      this.drawForm();
    });
    this.box.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
      e.preventDefault();
      this.send();
    });
    this.people.addEventListener("change", () => this.drawForm());
    this.$("form.ask").addEventListener("submit", (e) => {
      e.preventDefault();
      this.send();
    });
    this.$("[data-cancel]").addEventListener("click", cancelQuestion);
    this.$("[data-show]").addEventListener("click", () => navigate("chat", showQuestion()));
    this.$("[data-turns]").addEventListener("click", (e) => this.act((e.target as HTMLElement).closest("button")));
  }

  /** A citation or a rating in an answer. */
  private async act(button: HTMLButtonElement | null): Promise<void> {
    if (!button) return;
    const error = this.$("[data-error]");
    error.innerHTML = "";
    const { cite } = button.dataset;
    try {
      if (cite) await run(["open-citation", this.pack, cite]).catch((e) => Promise.reject(new Error(`Could not open ${cite}: ${reason(e)}`)));
      else if (button.dataset.rate) await rate(openChat(this.pack), button);
    } catch (e) {
      error.innerHTML = errorBox(reason(e));
    }
  }

  private draw(): void {
    const chat = openChat(this.pack);
    const q = activeQuestion()?.chat === chat ? activeQuestion() : undefined;
    const host = this.$("[data-turns]");
    const answered = this.running && !q;
    if (chat !== this.shown) {
      host.innerHTML = this.$("[data-error]").innerHTML = "";
      Object.assign(this, { shown: chat, turns: 0 });
    }
    const added = chat.turns.slice(this.turns).map((t, i) => addTurn(host, t, this.turns + i));
    this.turns = chat.turns.length;
    this.running = q;
    const main = this.body.closest("main")!;
    const atEnd = main.scrollHeight - main.scrollTop - main.clientHeight < NEAR_END;
    this.$("[data-running]").innerHTML = q ? runningHtml(q) : "";
    if (q && atEnd) this.toEnd();  // follows the steps, unless the user scrolled up
    if (this.box.value !== chat.draft) this.box.value = chat.draft;
    this.drawForm();
    if (!answered) return;
    if (document.activeElement === document.body) this.box.focus();  // Cancel is gone
    if (added.length) {
      added[0].scrollIntoView({ block: "start" });
      void this.history.load();
    }
  }

  private drawForm(): void {
    const chat = openChat(this.pack);
    const active = activeQuestion();
    const own = active?.chat === chat;
    const length = this.box.value.length;
    this.box.readOnly = own;
    this.box.placeholder = own ? "Waiting for the answer" : "For example: Where is the sign-in checked?";
    this.people.disabled = own;
    this.$("[data-choice]").textContent = this.picker?.summary() || "not chosen yet";
    this.$("[data-length]").textContent = length < COUNT_FROM ? "" : `${length.toLocaleString()} of ${MAX_QUESTION.toLocaleString()} characters`;
    this.$("[data-asked]").textContent = noteText(chat, this.picker, this.people.checked);
    this.$("[data-show]").hidden = !active || own;
    const cancel = this.$("[data-cancel]");
    cancel.hidden = !own;
    cancel.setAttribute("aria-disabled", String(!!active?.cancelled));
    const send = this.$<HTMLButtonElement>("[type=submit]");
    send.hidden = own;
    send.disabled = !!active || !this.box.value.trim() || !this.picker?.value();
    const failed = this.$("[data-failed]");
    if (failed.dataset.text !== chat.error) failed.innerHTML = (failed.dataset.text = chat.error) ? errorBox(chat.error) : "";
  }
}

function packOptions(repos: Repo[], chosen: string): string {
  const twice = (r: Repo) => repos.some((o) => o !== r && o.name === r.name);
  return repos.map((r) => `<option value="${esc(r.pack)}" ${r.pack === chosen ? "selected" : ""}>${esc(twice(r) ? `${r.name} (${r.path})` : r.name)}</option>`).join("");
}

export async function renderChat(main: HTMLElement, preset?: string): Promise<void> {
  main.innerHTML = `<div class="page-head"><h1>Chat</h1></div><div class="skeleton"></div>`;
  const loading = main.lastElementChild!;
  let repos: Repo[];
  try {
    repos = await run<Repo[]>(["repos"]);
    if (!loading.isConnected) return;  // another screen was opened meanwhile
  } catch (e) {
    if (!loading.isConnected) return;
    main.innerHTML = `<div class="page-head"><h1>Chat</h1></div>${errorBox(`Could not load the repositories: ${reason(e)}`)}`;
    return;
  }
  if (!repos.length) {
    main.innerHTML = `<div class="page-head"><h1>Chat</h1></div><div class="card"><h2>No repositories yet</h2>
      <p class="muted">Scan a repository first. Then you can ask questions about it here.</p><button type="button" class="primary">New scan</button></div>`;
    main.querySelector("button")!.addEventListener("click", () => navigate("scan"));
    return;
  }
  const wanted = preset ?? showQuestion() ?? lastPack;
  lastPack = (repos.find((r) => r.pack === wanted) ?? repos[0]).pack;
  main.innerHTML = `<div class="page-head"><h1>Chat</h1><button type="button" data-new>New chat</button></div>
    <div class="row chat-pack"><label for="chat-pack">Repository</label><select id="chat-pack">${packOptions(repos, lastPack)}</select></div>
    <div class="stack" data-body></div>`;
  let view: ChatView;
  const mount = () => {
    const old = main.querySelector<HTMLElement>("[data-body]")!;
    const body = old.cloneNode(false) as HTMLElement;  // the old one stops watching
    old.replaceWith(body);
    view = new ChatView(body, lastPack);
  };
  main.querySelector("#chat-pack")!.addEventListener("change", (e) => {
    lastPack = (e.target as HTMLSelectElement).value;
    mount();
  });
  main.querySelector("[data-new]")!.addEventListener("click", () => {
    openChat(lastPack, { turns: [] });
    view.opened();
  });
  mount();
}
