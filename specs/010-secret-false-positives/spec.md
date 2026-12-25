# Feature Specification: Fewer false secret findings

**Feature Branch**: `010-secret-false-positives`

**Created**: 2026-12-25

**Status**: Approved by the user on 2026-12-25, together with the plan

**Input**: User description: "The Findings tab lists example files and ordinary code as High secrets. Fix the false reports."

## Executive Summary

A deep scan of a real repository (697 files) reported 122 High findings, all of type secret. None was found to be a real secret: 70 are in the `tests` folder (judged by location; only a few were read one by one) and 52 elsewhere, all of them placeholders, ordinary code or text. Two things go wrong. Real secrets drown in the list, and every reported line is also hidden from the AI that writes the documents, so documents lose correct information.

The built-in rule looks at the name before a value, not at what the value is. This feature teaches it to recognise values that cannot be secrets, ranks what remains by how likely it is, and makes the list readable.

## What is reported wrongly today

| Group | Example | Why it is not a secret |
|---|---|---|
| Placeholder in quotes | `"api_key": "<SET_BY_USER>"` | Unquoted placeholders are already accepted, quoted ones are not |
| Token counts | `max_tokens=max_output_tokens` | A number of model tokens |
| A variable passed on | `admin_token=admin_token,` | The name of a variable, not its value |
| Text for people | `"credentialsRequired": "Credentials required"` | A token or credential never contains a sentence |
| Documentation of a format | `https://user:pass@host` | Example words for user and password |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Findings worth reading (Priority: P1)

A developer opens Findings and sees only values that could really be secrets.

**Why this priority**: A list that is almost entirely wrong is ignored, including its one true entry.

**Independent Test**: Scan a sample that holds every group above next to real-looking secrets. Only the secrets are reported.

**Acceptance Scenarios**:

1. **Given** a config example with quoted placeholders, **When** it is scanned, **Then** those lines are not reported.
2. **Given** code that passes token counts and variables, **When** it is scanned, **Then** those lines are not reported.
3. **Given** a real-looking password, key or token in the same files, **When** it is scanned, **Then** it is still reported and hidden.

---

### User Story 2 - Real secrets stay hidden (Priority: P1)

A developer trusts that ragpack never shows or sends a secret because of this change.

**Why this priority**: The same rule decides what is hidden from AI. A missed secret is worse than a false report.

**Independent Test**: A fixed set of secret lines in many forms is detected completely before and after the change.

**Acceptance Scenarios**:

1. **Given** the fixed set of secret lines, **When** the new rules run, **Then** every line detected today is still detected.
2. **Given** a line with a placeholder and a real secret, **When** it is read, **Then** the whole line is hidden.
3. **Given** a doubtful value, **When** no rule clearly clears it, **Then** it is reported and hidden.

---

### User Story 3 - A list that can be scanned by eye (Priority: P2)

Findings are grouped by file with a count, the most likely first, and tests are marked as such.

**Why this priority**: Even correct findings are hard to use as one row per line.

**Independent Test**: Open a pack with several findings in one file: one group with a count that opens to show the lines.

**Acceptance Scenarios**:

1. **Given** several findings in a file, **When** Findings opens, **Then** they are one group with its count and highest severity.
2. **Given** a finding by the general rule in a test file, **When** it is shown, **Then** it has low severity and the label "test file".
3. **Given** a key in a known format (for example a cloud access key) in a test file, **When** it is shown, **Then** it keeps high severity.

### Edge Cases

- `password = "changeme"`: still reported; default passwords are used for real.
- `passphrase = "correct horse battery staple"`: still reported; a passphrase can be a sentence.
- `token = "Bearer <long value>"`: still reported, although it contains a space.
- `DB_PASSWORD=my_password` in an environment file: still reported; it can be the real value.
- A placeholder with text around it (`"<TOKEN>abc123..."`): still reported; only a value that is nothing but a placeholder is cleared.
- Packs scanned before this feature: they keep their findings until the next scan.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A value that consists only of a placeholder or a variable (`<NAME>`, `${NAME}`, `$NAME` in capitals, `$(command)`, `{{ name }}`, or only `x`, `*`, `.`, `-` or `_` characters) MUST NOT be reported or hidden: in a quoted assignment, a command-line flag, an XML element or a URL.
- **FR-002**: A name ending in `tokens` with a value that is a number, a variable or an expression MUST NOT be reported. A quoted literal MUST still be.
- **FR-003**: An unquoted value that is only a variable name containing a secret word, followed by a comma or closing bracket, MUST NOT be reported. For passwords and secrets this holds only for a keyword argument without spaces (`password=db_password)`). For tokens and keys it also holds for other code expressions and for assignments to an attribute of `self` or `this`.
- **FR-004**: For names about tokens and keys, a quoted value of several plain words MUST NOT be reported. This MUST NOT apply to passwords, passphrases and secrets, or when any word looks like a random value. For the same names, a stand-in such as `your_dev_token` MUST NOT be reported. A name ending in `credential` or `credentials` is treated like a password, because it often holds a login; only a sentence of four or more words about credentials, without `:`, `=`, `/`, `|` or `@`, MUST NOT be reported.
- **FR-005**: A URL whose user and password are both common example words (such as `user:pass`) MUST NOT be reported.
- **FR-006**: The rules MUST give the same answer in a scan, in text shown to an agent, and in text sent to a model.
- **FR-007**: Every line of the fixed set of secret lines MUST be detected. The set MUST contain all secret forms covered by the current tests and those listed under Edge Cases.
- **FR-008**: Findings of the general rules (assignment, flag, XML element, URL credentials: they judge the name next to a value, not the format of the value) in test files MUST have low severity and say so. A test file is a source-code file in a folder `test`, `tests`, `__tests__` or `testdata`, or named `test_*`, `*_test.*`, `*.test.*` or `*.spec.*`. Their lines MUST still be hidden. Known key formats and scanner findings keep their severity.
- **FR-009**: The app MUST group findings by file, with a count, the highest severity and the lines on request.
- **FR-010**: The app MUST explain in one sentence that a secret finding is a suspicion to check, and that its value is hidden.
- **FR-011**: The next scan of an existing pack MUST apply the new rules to unchanged files too.
- **FR-012**: An unquoted value in backticks MUST be judged like the same value without them.
- **FR-013**: A document MUST NOT become stale, in a scan or in `ragpack check`, only because a cited line is no longer hidden. A document whose cited code changed MUST NOT become fresh by this.
- **FR-014**: The SBOM MUST list every package found, not only vulnerable ones.

### Key Entities

- **Secret finding**: location, rule, severity and, new, whether it is in a test file.
- **Fixed set of secret lines**: made-up secrets in every supported form, used to prove that nothing is lost.

## Non-Functional Requirements

- **NFR-001 (Security)**: When in doubt, report and hide.
- **NFR-002 (Local-first)**: No new dependency and no network.
- **NFR-003 (Performance)**: Scan time grows by at most 5% on the benchmark repository.

## Non-Goals

- Checking with a provider whether a key is valid.
- A list of ignored findings kept by the user.
- Changing the rules of gitleaks or other scanners.
- Adding Semgrep to the installer.

## Success Criteria *(mandatory)*

- **SC-001**: On the repository above, High findings outside tests drop from 52 to at most 3.
- **SC-002**: The fixed set of secret lines is detected completely.
- **SC-003**: No example configuration line of that repository is hidden in its documents because of a placeholder.

## Acceptance Criteria

- [x] AC-1: Each group of false reports is cleared (FR-001 to FR-005).
- [x] AC-2: The fixed set and the edge cases are detected (FR-007).
- [x] AC-3: Scan, agent and model see the same result (FR-006).
- [x] AC-4: Severity and label in test files (FR-008).
- [x] AC-5: Grouped list with explanation (FR-009, FR-010).
- [x] AC-6: A rescan updates unchanged files and keeps their documents fresh (FR-011, FR-013).
- [x] AC-7: The SBOM of a repository without vulnerabilities is not empty (FR-014).

## Assumptions

- The counts come from one repository. The rules are general, but other repositories may show other groups.
