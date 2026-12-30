# Implementation Plan: Ready for a public repository

**Branch**: `016-public-release` | **Date**: 2026-12-30 | **Spec**: [spec.md](spec.md)

## Design Decisions

1. **One module starts other programs.** `programs.py` finds programs (moved from `writers.py`) and runs git. No other module calls git by name.
2. **Git settings are overridden in the environment**, with `GIT_CONFIG_COUNT`. Scanners that call git get the same environment.
3. **Filters are replaced one by one.** Git has no switch for them, so ragpack reads which keys the repository sets and puts back the value of the user, or none. Only `status` and `diff` need this. This costs one more git start, but only when the settings mention a filter or include another file, or when they are not in `.git/config`.
4. **Submodules use `--ignore-submodules=dirty`**, because git reads their own settings. ragpack does not scan the files of a submodule anyway.
5. **VS Code is started as `Code.exe`.** `code.cmd` is a batch file, and Windows reads "&" in its arguments as a new command.

## Known and accepted

- pillow 13.0.0 (GHSA-rr9w-vmjp-9cg9, medium): no fixed version; comes with fastembed, and ragpack opens no images.
- katex 0.16.47 (GHSA-238p-pmpm-9mq7, low): comes with mermaid; needs another flaw that changes `Object.prototype`.
