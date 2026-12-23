// In-memory store of short links with an expiry time.
import { makeCode } from "./slug";

interface Link {
  url: string;
  expiresAt: number;
}

export class LinkStore {
  private links = new Map<string, Link>();

  constructor(private ttlDays: number) {}

  create(url: string): string {
    if (!/^https?:\/\//.test(url)) {
      throw new Error("only http and https URLs can be shortened");
    }
    let code = makeCode();
    while (this.links.has(code)) {
      code = makeCode();
    }
    this.links.set(code, { url, expiresAt: Date.now() + this.ttlDays * 86_400_000 });
    return code;
  }

  resolve(code: string): string | undefined {
    const link = this.links.get(code);
    return link && link.expiresAt > Date.now() ? link.url : undefined;
  }

  purgeExpired(): number {
    let removed = 0;
    for (const [code, link] of this.links) {
      if (link.expiresAt <= Date.now()) {
        this.links.delete(code);
        removed++;
      }
    }
    return removed;
  }
}
