# Implementation Plan: App polish after a design review

**Branch**: `012-app-polish` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Status**: Approved by the user on 2026-12-25

## Constitution Check

Constitution v1.1.0: app only; no change to core, privacy or pack format; no dependency.

## Design Decisions

1. **Tokens.** Dark `--danger` becomes `#f87171` (at least 4.83:1). New `--control` for the edges of buttons, fields and radio cards: `#7c8aa0` dark, `#64748b` light (at least 4.48:1). `--border` stays for separators and cards.
2. **Shared parts.** `.page-head` holds title, subtitle and main action. `button.quiet` has no edge until hover or focus; `button.quiet.danger` is used for Remove.
3. **New code in its own files.** `findings.ts` (010) and `storage.ts` (011), so the screens only call them.
4. **Document names.** The title in the document, else a name from its ID. Order: overview, architecture, usage, ops, extra pages, security, tree, then Modules.
5. **Refresh.** The list compares its new HTML with the old one before replacing it, then focuses the same button again.

## Shared interface

```ts
// storage.ts
export function mountLocation(host: HTMLElement, pack: string, options: { copy: boolean }): void;
// findings.ts
export function mountFindings(host: HTMLElement, pack: string, findings: Finding[], skipped: { check: string; reason: string }[]): void;
```

CSS classes shared by both: `page-head`, `quiet`, `location` (one wrapping row: label, path, size, actions), `location-path`, `choice` (radio with a text block in a dialog), `stack` (vertical gap), `tag` and `tag plain`.
