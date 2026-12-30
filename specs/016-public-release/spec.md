# Feature Specification: Ready for a public repository

**Feature Branch**: `016-public-release`

**Created**: 2026-12-30

**Status**: Approved by the user on 2026-12-30, together with the plan

**Input**: User description: "Scan the repository for security problems, check that it can be pushed to GitHub without personal data, and write a simple README: what it does, how to install it, how to use the features."

## Executive Summary

The repository becomes public under the MIT license. Its history must hold no personal data, ragpack must be safe to use on a repository from a stranger, and a newcomer must understand the README.

## Requirements *(mandatory)*

- **FR-001**: No settings, hook or filter of a scanned repository, or of its submodules, starts a program when ragpack runs git. Filters of the user keep working.
- **FR-002**: Git, scanners, agents and VS Code are never taken from the current folder.
- **FR-003**: Opening a citation starts no command, whatever the file is called, and never runs the file.
- **FR-004**: The README says what ragpack does, how to install it and how to use each feature, with commands that work from a fresh clone.
- **FR-005**: The repository has an MIT license, and the CI workflow has read access only.
- **FR-006**: No commit, file or message holds a private address, a local path or a secret.

## Success Criteria *(mandatory)*

- **SC-001**: Each problem of FR-001 to FR-003 was reproduced before the fix, and a test fails without it.
- **SC-002**: gitleaks over the whole history reports only the two known sample values.
- **SC-003**: After the history was rewritten, every branch has the same files and number of commits as before.

## Non-Goals

- A download of the installer, a signed installer, Semgrep in the installer.
- The open tasks of feature 015.
