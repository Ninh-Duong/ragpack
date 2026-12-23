import { test } from "node:test";
import assert from "node:assert";
import { LinkStore } from "../src/store";

test("resolves a fresh link", () => {
  const store = new LinkStore(1);
  const code = store.create("https://example.com/docs");
  assert.strictEqual(store.resolve(code), "https://example.com/docs");
});

test("rejects non-http URLs", () => {
  assert.throws(() => new LinkStore(1).create("ftp://example.com"));
});
