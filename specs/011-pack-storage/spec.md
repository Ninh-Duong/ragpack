# Feature Specification: See, copy and delete pack data

**Feature Branch**: `011-pack-storage`

**Created**: 2026-12-25

**Status**: Approved by the user on 2026-12-25, together with the plan

**Input**: User description: "After a scan I need to know which folder holds the data, so that I can copy it to study, and delete it."

## Executive Summary

Packs are stored in a data folder in the user's profile, and the app never says where. A user who wants to read the documents elsewhere, copy them or free the space has to ask. Deleting is also misleading: **Remove** only takes the repository off the list unless a box is ticked, the pack then stays on disk without appearing anywhere, and a deletion that fails is reported as done.

This feature shows the location of every pack, opens it, saves a copy, and deletes it with an honest result.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Find the data (Priority: P1)

After a scan the user sees the folder of the pack, copies its path or opens it in the file manager.

**Why this priority**: Everything else starts with knowing where the data is.

**Independent Test**: Scan a sample; the path in the app exists, **Copy path** puts it on the clipboard, **Open folder** shows it.

**Acceptance Scenarios**:

1. **Given** a finished scan, **When** the result is shown, **Then** it names the folder and offers Copy path and Open folder.
2. **Given** a pack is open, **When** the user looks at its header, **Then** the same path and actions are there, with its size.
3. **Given** Settings is open, **When** the user looks at Storage, **Then** it shows the data folder, its total size and Open folder.

---

### User Story 2 - Save a copy to study (Priority: P1)

The user presses **Save a copy**, picks a folder and gets the documents there, ready to read or to move to another computer.

**Why this priority**: It is the stated purpose. Copying by hand also copies internal files, one of which holds the location of the repository on this computer.

**Independent Test**: Save both kinds of copy; the documents open in a Markdown viewer, no file holds a local path, and the original is unchanged.

**Acceptance Scenarios**:

1. **Given** a pack, **When** the user saves "Documents only", **Then** a new folder holds the Markdown documents and a start page that links to them.
2. **Given** a pack, **When** the user saves "Everything", **Then** the copy also holds the search data and findings, and ragpack can search it.
3. **Given** a folder of that name exists, **When** a copy is saved, **Then** a new name is used and nothing is overwritten.
4. **Given** some documents are unwritten or stale, **When** a copy is saved, **Then** the user is told how many.

---

### User Story 3 - Delete with an honest result (Priority: P1)

The user deletes a pack, sees what will be deleted before confirming, and learns whether it worked.

**Why this priority**: The user believes data is gone when it is not.

**Independent Test**: Delete a pack: its folder is gone. Repeat with a file of the pack held open: the app says it was not fully deleted and where the rest is.

**Acceptance Scenarios**:

1. **Given** a repository in the list, **When** the user chooses Remove, **Then** the dialog offers "Remove from the list, keep the data" and "Delete the data", with path and size.
2. **Given** the user deletes, **When** it succeeds, **Then** the folder is gone and the app says how much space was freed.
3. **Given** a file cannot be deleted, **When** the user deletes, **Then** the app reports it, and the pack stays in the list.
4. **Given** documents are being written for the pack, **When** the user deletes, **Then** it is refused with the reason.

---

### User Story 4 - Clean up forgotten packs (Priority: P2)

Settings lists packs whose repository is no longer in the list, with size, Open folder and Delete.

**Why this priority**: Such packs exist today and cannot be seen in the app.

**Independent Test**: Remove a repository and keep its data; it appears under Storage and can be deleted there.

**Acceptance Scenarios**:

1. **Given** a kept pack without a list entry, **When** Storage opens, **Then** it is listed with its size.
2. **Given** list entries whose pack no longer exists, **When** Storage opens, **Then** they are shown as missing data and can be removed.

### Edge Cases

- The pack was written to a folder of the user's choice (`--out`): its real location is shown; deletion works only on a folder that is a ragpack pack and removes only files ragpack writes there.
- The pack is a link to another folder: deletion is refused and nothing is touched.
- The copy destination is inside the pack, or is read-only or full: refused or reported, and an incomplete copy is removed.
- Very long paths: shown shortened, copied in full.
- The scanned repository itself is never deleted or changed.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The app MUST show the full path and size of a pack after a scan and on the pack screen, with Copy path and Open folder.
- **FR-002**: Settings MUST show the data folder, its total size and Open folder.
- **FR-003**: The app MUST save a copy of a pack to a folder the user picks: "Documents only" or "Everything".
- **FR-004**: A copy MUST NOT contain lock files or the location of the repository, and MUST pass the existing check for local paths.
- **FR-005**: Saving MUST create a new folder, MUST NOT overwrite anything, and MUST NOT leave an incomplete copy after an error.
- **FR-006**: Removing MUST offer keeping or deleting the data as separate choices, showing path and size.
- **FR-007**: Deleting MUST report success only when the folder is gone. Otherwise it MUST say what is left and keep the list entry.
- **FR-008**: Deleting MUST only touch a folder that is a ragpack pack, and MUST be refused during a scan or write run of that pack. Saving a copy is refused then too.
- **FR-009**: Settings MUST list packs without a list entry and list entries without a pack, and let the user delete or remove them.
- **FR-010**: All of this MUST be available from the command line. Agents connected through MCP MUST NOT get a tool that deletes.

### Key Entities

- **Pack location**: path, size, number of documents by status, repository name, listed or not.
- **Copy**: kind, destination, number of files.

## Non-Functional Requirements

- **NFR-001 (Safety)**: Deletion always needs a confirmation that names the path.
- **NFR-002 (Privacy)**: Copies go only to the folder the user picks.
- **NFR-003 (Performance)**: Sizes are computed without delaying the list; a pack of 100 MB copies in under 10 seconds on a local disk.
- **NFR-004 (Accessibility)**: All actions work with the keyboard and announce their result.

## Non-Goals

- Changing where packs are stored from the app (possible later; `RAGPACK_HOME` does it today).
- Opening a copied "Everything" pack from the app's list on another computer.
- PDF or Word export, cloud upload, automatic clean-up by age.

## Success Criteria *(mandatory)*

- **SC-001**: From a finished scan, the folder is open in one click.
- **SC-002**: A copy of the documents is saved in at most three clicks after opening the pack.
- **SC-003**: In every test where a file is locked, the app never reports a deletion as complete.

## Acceptance Criteria

- [x] AC-1: Path, size, Copy path and Open folder after a scan, on the pack and in Settings (FR-001, FR-002).
- [x] AC-2: Both kinds of copy, clean and never overwriting (FR-003 to FR-005).
- [x] AC-3: Remove and delete are separate and honest (FR-006 to FR-008).
- [x] AC-4: Forgotten packs can be seen and deleted (FR-009).
- [x] AC-5: The same from the command line (FR-010).

## Assumptions

- "Copy to study" means reading the documents outside the app, so Markdown files are enough.
