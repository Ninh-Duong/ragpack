# Research: Harden the ragpack core

## R1. Whole-line vs value redaction
- **Decision**: keep whole-line redaction (`[REDACTED:<type>]`).
- **Rationale**: never leaves a partial value; line numbers stay valid for citations; same as feature 001.
- **Alternatives**: value-only replacement keeps more context for agents but needs exact value boundaries for every pattern; rejected for risk.

## R2. Secret patterns
- **Decision**: add patterns for URL credentials, Stripe (`sk_`/`rk_` live/test), Google API keys (`AIza` + 35), JWT (three base64url parts starting `eyJ`), npm (`npm_` + 36), Azure storage (`AccountKey=`), and unquoted assignments of ≥ 8 characters.
- **Rationale**: public vendor token formats, also used by gitleaks default rules; the built-in pass is the safety net when gitleaks is not installed.
- **Alternatives**: entropy detection; rejected as noisy for code and docs.

## R3. Reference values must stay readable
- **Decision**: exclude values starting with `$`, `{`, `%`, `<`, `(` and values containing `os.environ`, `os.getenv`, `process.env`, `getenv(`, `env(`, and any unquoted value containing `(` (a call, not a literal).
- **Rationale**: these are how code reads secrets correctly; redacting them hides useful configuration documentation.

## R4. Cross-process locking with the standard library
- **Decision**: a sibling `<file>.lock` locked with `msvcrt.locking(fd, LK_NBLCK, 1)` on Windows and `fcntl.flock(fd, LOCK_EX | LOCK_NB)` on POSIX, retried every 50 ms up to 10 s, plus a per-path `threading.Lock` (OS locks are per process on POSIX `flock`, per handle on Windows).
- **Rationale**: no dependency (Constitution II/V); MCP tools run on worker threads and the desktop app may run a scan while an agent writes.
- **Alternatives**: `filelock` package (new dependency); `O_EXCL` lock files (stale locks after a crash).

## R5. Atomic replace on Windows
- **Decision**: write `<name>.<pid>.<thread>.tmp`, `flush` + `os.fsync`, `os.replace`; retry `os.replace` up to 5 times on `PermissionError` (antivirus or a reader holding the file).
- **Rationale**: `os.replace` is atomic on NTFS and POSIX filesystems.

## R6. Claude streaming
- **Decision**: `client.beta.messages.stream(**same_params)` as a context manager, then `get_final_message()`; check `stop_reason` for `refusal` and `max_tokens`.
- **Rationale**: the claude-api guidance recommends streaming for large `max_tokens` (avoids HTTP timeouts); `beta.messages.stream` in anthropic 2.22 accepts `betas`, `fallbacks` and `output_config` (verified in the installed SDK source).

## R7. Ollama context window
- **Decision**: `num_ctx = min(32768, max(8192, ceil((len(prompt)/3 + 4096) / 1024) * 1024))`.
- **Rationale**: Ollama's default context is small (4,096 tokens per its FAQ) and silently truncates the prompt; ~3 characters per token is a conservative estimate for code.

## R8. Dependency lower bounds
- **Decision**: `mcp>=2.0` (`mcp.server.mcpserver.MCPServer` is v2 API), `tree-sitter-language-pack>=2.0` (`PackConfig`, `pack_with_config`, `process`), `numpy>=1.26` (imported directly), `anthropic>=2.22` (beta fallbacks parameter as used), dev `ruff>=0.8`.
- **Rationale**: locked versions are mcp 2.3.0, tslp 2.2.0, numpy 2.5.5, anthropic 2.22.0; bounds name the oldest major whose API the code calls.

## R9. Tests without the parser
- **Decision**: a shared `needs_python_parser` helper in `tests/conftest.py`; CI downloads the Python parser into the default cache before tests so the tests run there.
- **Rationale**: baseline showed 2 failures on a machine without parsers (37 passed, 2 skipped, 2 failed); after downloading the parser: 41 passed.
