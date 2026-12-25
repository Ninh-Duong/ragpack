# Feature Specification: App polish after a design review

**Feature Branch**: `012-app-polish`

**Created**: 2026-12-25

**Status**: Approved by the user on 2026-12-25

**Input**: User description: "Review the app with /ui-ux-pro-max and adjust it sensibly."

## Executive Summary

A review of every screen, with measured contrast, found text and borders below the accessibility limits the project set itself, two robustness problems, and places that confuse. This feature fixes them without changing how the app works. The new parts for findings and storage belong to features 010 and 011.

## Requirements

| ID | Screen | Found | Required |
|---|---|---|---|
| FR-001 | all | Red text on dark cards 3.55 to 4.16:1 | At least 4.5:1 for all text in both themes |
| FR-002 | all | Edges of buttons and fields 1.42 to 2.36:1 | At least 3:1 in both themes |
| FR-003 | Repositories | The list is redrawn every 30 seconds: keyboard focus is lost; errors pile up | Redrawn only when it changed, focus kept; one place for the error |
| FR-004 | New scan | Blank page when its first command fails | Title at once, then the form or a clear error |
| FR-005 | Pack | 25 documents by technical ID, `tree` first | Readable names, Overview first, modules in their own group, quiet "Written" |
| FR-006 | Agents | Several main buttons and two paragraphs; looks required | Marked optional, one short explanation, ordinary buttons |
| FR-007 | Settings | All model fields shown | Only the fields of the chosen provider; saving keeps the others |
| FR-008 | all | Uneven space under titles; Remove looks like Open | One title block; Remove quiet and set apart |

## Non-Functional Requirements

- **NFR-001**: Everything works with the keyboard; state never depends on color alone.
- **NFR-002**: Usable without horizontal scrolling at 960 x 640.
- **NFR-003**: No new dependency or permission.

## Non-Goals

- A new visual style, new screens or animation.
- Showing who wrote a document.

## Acceptance Criteria

- [x] AC-1: Measured contrast meets FR-001 and FR-002 on every screen in both themes.
- [x] AC-2: Focus survives a refresh of the list (FR-003).
- [x] AC-3: A failing first command shows an error on New scan (FR-004).
- [x] AC-4: FR-005 to FR-008 are visible in both themes at 960 x 640.
