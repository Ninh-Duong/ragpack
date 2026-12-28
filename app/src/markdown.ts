// Markdown written by a model, rendered as HTML. The text is untrusted: raw HTML in it is shown, never used.
import { Marked, RendererObject } from "marked";
import { esc } from "./ui";

const CITE = /\[([^\[\]\n:]+)(?::(\d+)(?:-(\d+))?)?\](?!\()/;
const CITE_HERE = new RegExp(`^${CITE.source}`);

/** For the chat and handovers: links and pictures are shown as text, and headings stay below those of the screen. */
const PLAIN: RendererObject = {
  link({ href, tokens }) {
    const text = this.parser.parseInline(tokens);
    return text === esc(href) ? text : `${text} (${esc(href)})`;
  },
  image: ({ href, text }) => esc(`${text} (${href})`),
  heading({ tokens, depth }) {
    const tag = `h${Math.min(depth + 2, 6)}`;
    return `<${tag}>${this.parser.parseInline(tokens)}</${tag}>`;
  },
};

/** `files` holds the paths that a citation can open. Citations are links with data-cite, or buttons when `plain`. */
export function renderMarkdown(body: string, files: Record<string, string>, plain = false): string {
  const markdown = new Marked({
    renderer: { html: ({ text, block }) => block ? `<p>${esc(text)}</p>` : esc(text), ...(plain ? PLAIN : {}) },
    extensions: [{
      name: "cite", level: "inline",
      start: (src) => src.match(CITE)?.index,
      tokenizer(src) {
        const m = CITE_HERE.exec(src);
        return m && typeof files[m[1]] === "string" ? { type: "cite", raw: m[0], target: `${m[1]}:${m[2] ?? 1}` } : undefined;
      },
      renderer: (t) => plain ? `<button type="button" class="cite" data-cite="${esc(t.target)}">${esc(t.raw)}</button>`
        : `<a href="#" class="cite" data-cite="${esc(t.target)}">${esc(t.raw)}</a>`,
    }],
  });
  const html = markdown.parse(body, { async: false }) as string;
  return html.replace(/<(p|li)>\*?\(inferred\)\*?|<(p|li)><em>\(inferred\)<\/em>/g,
    (_m, a, b) => `<${a ?? b} class="inferred"><span class="inferred-label">Inferred</span> `);
}

export async function renderMermaid(container: HTMLElement): Promise<void> {
  const blocks = container.querySelectorAll<HTMLElement>("code.language-mermaid");
  if (!blocks.length) return;
  const { default: mermaid } = await import("mermaid");
  const dark = getComputedStyle(document.documentElement).colorScheme !== "light";
  mermaid.initialize({ startOnLoad: false, theme: dark ? "dark" : "default", securityLevel: "strict" });
  for (const [i, code] of blocks.entries()) {
    const pre = code.parentElement!;
    try {
      const { svg } = await mermaid.render(`mmd-${Date.now()}-${i}`, code.textContent ?? "");
      pre.outerHTML = `<figure role="img" aria-label="Diagram">${svg}</figure>`;
    } catch (e) {
      pre.insertAdjacentHTML("afterend", `<p class="muted">Diagram could not be rendered: ${esc((e as Error).message)}</p>`);
    }
  }
}
