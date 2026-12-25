# Implementation Plan: Fewer false secret findings

**Branch**: `010-secret-false-positives` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Status**: Approved by the user on 2026-12-25

## Summary

The built-in rules in `redact.py` learn which values cannot be secrets. Everything that shows or sends text uses that one module, so all of them agree (FR-006). Findings get a `test_file` mark, the app groups them by file, and citations over lines that are no longer hidden keep their documents fresh.

## Technical Context

Python >= 3.11 and TypeScript 5, no new dependency. Changes in `redact.py`, `pack.py`, `freshness.py`, `security.py`, `exports.py` and a new `app/src/findings.ts`.

## Constitution Check

Constitution v1.1.0: I approved spec; II and III pass, because doubtful values stay hidden and no value is stored; IV pack format 1.5; V standard library only; VI findings stay JSON.

## Design Decisions

1. **The line decides.** Text is redacted again after line numbers were added and without its path, so a rule may use only the line. The path changes the severity, never what is hidden.
2. **Two kinds of names.** The full name before the value is read, for example `self.admin_token`. Names containing `pass`, `pwd` or `secret`, or ending in `credential(s)`, are *chosen by people*: their value can be a word or a sentence. Other names, with token or key, are *made by machines*.
3. **A value is readable** when no run of letters and digits mixes both, its camelCase parts have at least 3 letters on average, no part has more than 20 letters, and every part of 5 or more has a vowel. Letters of any language count.
4. **What is cleared**

   | Value | Names | Condition |
   |---|---|---|
   | Placeholder (FR-001) | all; also flags, XML, URLs | the whole value is one |
   | Quoted text (FR-004) | made by machines | readable, has a space and a word of 5 or more letters; or starts with a stand-in word such as `your_` |
   | Unquoted expression (FR-002, FR-003) | made by machines | readable; has a code character, or the name ends in `tokens`, or it is an attribute of `self`/`this`; and it contains token, key or credential, or no run of 8 letters and digits. Also a type name such as `ActivityCall,` |
   | Keyword argument (FR-003) | chosen by people | `name=value,` or `name=value)` without spaces; the value is an identifier naming a secret |
   | In backticks (FR-012) | all | as the same value without them |
   | URL (FR-005) | | user and password are both example words |

5. **Quick check first.** Most lines hold none of the words any rule needs. A substring test on the case-folded line skips them. On 122,359 lines the answers of today's rules stayed identical and the time fell from 2.62 s to 0.80 s. A test keeps the word list complete.
6. **Test files.** A strict check of its own (exact folder or file names and a source-code extension; `codemap.role` also matches `testnet/`) sets `test_file: true` on every finding there; severity becomes `low` only for the general rules. `security.md` says "(test file)".
7. **Pack format 1.5.** A scan of an older pack is a full scan, which refreshes code-map summaries too (FR-011). A later change of the rules must raise the format again.
8. **Fresh documents (FR-013).** Anchors are hashes of redacted text. When the format differs and a file is unchanged, an anchor over a line that was hidden and no longer is gets a new hash from the same lines, but only when the hash under the old rules matches, which proves that the lines are the same. It is never searched for elsewhere, because hidden lines look alike. Until the next scan, `ragpack check` applies the same proof.
9. **More on the line.** A line with a cleared value stays hidden when it also holds a run of 10 or more characters that mixes letters and digits.
10. **SBOM.** osv-scanner lists only vulnerable packages unless `--all-packages` is given.

## Trial before coding (in memory)

| Check | Result |
|---|---|
| Secret lines of the existing tests; harder cases | 25 of 25 and 21 of 21 still found |
| Random values in the weakest position (`token: X,`) | at most 0.06% missed (letters only); 0% with digits; quoted 0% |
| Repository of the spec | 122 High become 7 High (2 outside tests) and 38 Low |

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| A real secret becomes visible | Fixed set, random values and an independent attempt to get one through; when in doubt, hide |
| The quick check misses a rule | Test over every rule; comparison over all tracked files |
